"""Retain IQ monitor evaluations and per-recipient receipts in caller transactions.

Writers require the caller's BEGIN IMMEDIATE. The caller commits on success
or rolls back on error. Selectors leave the connection and its rows alone.

Read order (D1414): an evaluator reads `state_of` and `known_values` inside the same
BEGIN IMMEDIATE transaction in which it calls `record_evaluation`. Reads made outside it can
be stale, and `record_evaluation` then refuses the evaluation as a RevisionConflict.
"""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import values
from deploy_workflow.iq.feeds import (
    LIVE_FEEDS,
    Feed,
    Observation,
    ReadFailed,
    ReadOk,
    SeriesId,
    Unmonitorable,
)
from deploy_workflow.iq.monitors import (
    Evaluation,
    Monitor,
    MonitorState,
    NewAlert,
    evaluate,
    initial_state,
)


class Missing(LookupError):
    """The row is absent or the caller has no permission to change it."""


class RevisionConflict(ValueError):
    def __init__(self, id: int, rev: int, state: str) -> None:
        self.id = id
        self.rev = rev
        self.state = state
        super().__init__("The row changed")


@dataclass(frozen=True)
class NewMonitor:
    owner_id: int
    sheet_id: int
    idea_id: int
    version_n: int
    issuer_key: str
    claim_id: str
    series: SeriesId
    op: str
    threshold: str


@dataclass(frozen=True)
class Alert:
    id: int
    monitor_id: int
    raised: NewAlert


@dataclass(frozen=True)
class Receipt:
    id: int
    alert_id: int
    recipient_id: int
    role: str
    cover_ref: int | None
    state: str
    rev: int
    seen_at: datetime | None
    decision: str | None
    decided_at: datetime | None


type _SqlValue = str | int | None
type _ObservationRow = tuple[str, str, str]
type _AlertRow = dict[str, _SqlValue]


def _positive_id(value: object, field: str) -> int:
    number = values.revision(value, field)
    if not 0 < number <= 2**63 - 1:
        raise values.InvalidValue(field)
    return number


def _require_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value:
        raise values.InvalidValue(field)


def _time_text(at: datetime | None, field: str) -> str | None:
    return None if at is None else utc_text(values.aware_utc(at, field))


def _date_text(day: date | None, field: str) -> str | None:
    return None if day is None else values.plain_date(day, field).isoformat()


def _parse_time(text: str) -> datetime:
    return values.aware_utc(datetime.fromisoformat(text), "stored_time")


def _optional_time(text: str | None) -> datetime | None:
    return None if text is None else _parse_time(text)


def _optional_date(text: str | None) -> date | None:
    return None if text is None else date.fromisoformat(text)


def _optional_value(value: str | None, field: str) -> str | None:
    return None if value is None else values.decimal_text(value, field)


def _require_transaction(db: sqlite3.Connection) -> None:
    if not db.in_transaction:
        raise values.InvalidValue("transaction")


def _rows(
    db: sqlite3.Connection, query: str, arguments: tuple[_SqlValue, ...] | _AlertRow = ()
) -> sqlite3.Cursor:
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    return cursor.execute(query, arguments)


def _one(cursor: sqlite3.Cursor) -> sqlite3.Row:
    row: sqlite3.Row | None = cursor.fetchone()
    if row is None:
        raise Missing
    return row


def _series(row: sqlite3.Row) -> SeriesId:
    return SeriesId(row["feed_id"], row["instrument"], row["measure"], row["unit"], row["currency"])


def _monitor(row: sqlite3.Row) -> Monitor:
    return Monitor(
        id=row["id"],
        owner_id=row["owner_id"],
        sheet_id=row["sheet_id"],
        idea_id=row["idea_id"],
        version_n=row["version_n"],
        issuer_key=row["issuer_key"],
        claim_id=row["claim_id"],
        series=_series(row),
        op=row["op"],
        threshold=row["threshold"],
        set_at=_parse_time(row["set_at"]),
        state=row["state"],
        rev=row["rev"],
    )


def _monitor_state(row: sqlite3.Row) -> MonitorState:
    return MonitorState(
        rev=row["rev"],
        last_attempt_at=_optional_time(row["last_attempt_at"]),
        last_attempt_failed=row["last_attempt_failed"],
        last_success_at=_optional_time(row["last_success_at"]),
        last_data_date=_optional_date(row["last_data_date"]),
        last_value=row["last_value"],
        last_condition=None if row["last_condition"] is None else bool(row["last_condition"]),
        next_data_from=_optional_date(row["next_data_from"]),
        next_expected_at=_optional_time(row["next_expected_at"]),
        open_gap=_optional_time(row["open_gap"]),
        monitor_id=row["monitor_id"],
    )


def _state_values(state: MonitorState) -> tuple[_SqlValue, ...]:
    failure = state.last_attempt_failed
    if failure is not None and not isinstance(failure, str):
        raise values.InvalidValue("last_attempt_failed")
    return (
        _time_text(state.last_attempt_at, "last_attempt_at"),
        failure,
        _time_text(state.last_success_at, "last_success_at"),
        _date_text(state.last_data_date, "last_data_date"),
        _optional_value(state.last_value, "last_value"),
        state.last_condition,
        _date_text(state.next_data_from, "next_data_from"),
        _time_text(state.next_expected_at, "next_expected_at"),
        _time_text(state.open_gap, "open_gap"),
    )


def _alert_values(alert: NewAlert) -> _AlertRow:
    if not isinstance(alert, NewAlert):
        raise values.InvalidValue("alert")
    if alert.breached is not None and not isinstance(alert.breached, bool):
        raise values.InvalidValue("breached")
    if not isinstance(alert.stale, bool):
        raise values.InvalidValue("stale")
    if alert.read_failure is not None and not isinstance(alert.read_failure, str):
        raise values.InvalidValue("read_failure")
    _require_text(alert.kind, "kind")
    _require_text(alert.freshness, "freshness")
    return {
        "kind": alert.kind,
        "observation_as_of": _date_text(alert.observation_as_of, "observation_as_of"),
        "value": _optional_value(alert.value, "value"),
        "previous_value": _optional_value(alert.previous_value, "previous_value"),
        "breached": alert.breached,
        "gap_expected_at": _time_text(alert.gap_expected_at, "gap_expected_at"),
        "last_data_date": _date_text(alert.last_data_date, "last_data_date"),
        "last_value": _optional_value(alert.last_value, "last_value"),
        "last_success_at": _time_text(alert.last_success_at, "last_success_at"),
        "read_failure": alert.read_failure,
        "freshness": alert.freshness,
        "stale": alert.stale,
        "raised_at": utc_text(values.aware_utc(alert.raised_at, "raised_at")),
    }


def _alert(row: sqlite3.Row) -> Alert:
    raised = NewAlert(
        kind=row["kind"],
        observation_as_of=_optional_date(row["observation_as_of"]),
        value=row["value"],
        previous_value=row["previous_value"],
        breached=None if row["breached"] is None else bool(row["breached"]),
        gap_expected_at=_optional_time(row["gap_expected_at"]),
        last_data_date=_optional_date(row["last_data_date"]),
        last_value=row["last_value"],
        last_success_at=_optional_time(row["last_success_at"]),
        read_failure=row["read_failure"],
        freshness=row["freshness"],
        stale=bool(row["stale"]),
        raised_at=_parse_time(row["raised_at"]),
    )
    return Alert(row["id"], row["monitor_id"], raised)


def _receipt(row: sqlite3.Row) -> Receipt:
    return Receipt(
        id=row["receipt_id"],
        alert_id=row["alert_id"],
        recipient_id=row["recipient_id"],
        role=row["role"],
        cover_ref=row["cover_ref"],
        state=row["state"],
        rev=row["rev"],
        seen_at=_optional_time(row["seen_at"]),
        decision=row["decision"],
        decided_at=_optional_time(row["decided_at"]),
    )


def _observation_values(point: Observation, recorded_at: str) -> _ObservationRow:
    if not isinstance(point, Observation):
        raise values.InvalidValue("observation")
    return (
        values.plain_date(point.as_of, "as_of").isoformat(),
        values.decimal_text(point.value, "value"),
        recorded_at,
    )


def _evaluation_rows(
    evaluation: Evaluation,
) -> tuple[tuple[_ObservationRow, ...], tuple[_AlertRow, ...]]:
    if not isinstance(evaluation, Evaluation) or not isinstance(evaluation.state, MonitorState):
        raise values.InvalidValue("evaluation")
    if not isinstance(evaluation.alerts, tuple) or not isinstance(evaluation.recorded, tuple):
        raise values.InvalidValue("evaluation")
    if evaluation.monitor_id is not None:
        _positive_id(evaluation.monitor_id, "monitor_id")
    if evaluation.state.monitor_id is not None:
        _positive_id(evaluation.state.monitor_id, "monitor_id")
    alerts = tuple(_alert_values(alert) for alert in evaluation.alerts)
    if not evaluation.recorded:
        return (), alerts
    attempt = values.aware_utc(evaluation.state.last_attempt_at, "last_attempt_at")
    recorded_at = utc_text(attempt)
    return tuple(_observation_values(point, recorded_at) for point in evaluation.recorded), alerts


def active_monitors(db: sqlite3.Connection) -> tuple[Monitor, ...]:
    query = "SELECT * FROM monitors WHERE state = 'active' ORDER BY id"
    return tuple(_monitor(row) for row in _rows(db, query))


def state_of(db: sqlite3.Connection, monitor_id: int) -> MonitorState:
    """Read the monitor's state inside the BEGIN IMMEDIATE that will record the evaluation."""
    _positive_id(monitor_id, "monitor_id")
    query = "SELECT * FROM monitor_state WHERE monitor_id = ?"
    return _monitor_state(_one(_rows(db, query, (monitor_id,))))


def known_values(db: sqlite3.Connection, monitor_id: int) -> Mapping[date, str]:
    """Read the known values inside the BEGIN IMMEDIATE that will record the evaluation."""
    _positive_id(monitor_id, "monitor_id")
    query = "SELECT as_of, value FROM observations WHERE monitor_id = ? ORDER BY id"
    return {
        date.fromisoformat(row["as_of"]): row["value"] for row in _rows(db, query, (monitor_id,))
    }


def _cover_terms(row: sqlite3.Row) -> tuple[datetime, datetime, list[str]]:
    """Parse a stored cover: a JSON list of strings and an aware UTC start and end.

    Task 7 writes `issuer_keys` as a JSON list of strings. Anything else is refused without
    quoting the stored text.
    """
    try:
        starts, ends = _parse_time(row["starts"]), _parse_time(row["ends"])
        issuer_keys = json.loads(row["issuer_keys"])
    except (ValueError, TypeError):
        raise values.InvalidValue("covers") from None
    if not isinstance(issuer_keys, list) or any(not isinstance(key, str) for key in issuer_keys):
        raise values.InvalidValue("covers") from None
    return starts, ends, issuer_keys


def _cover_includes(row: sqlite3.Row, at: datetime) -> bool:
    starts, ends, issuer_keys = _cover_terms(row)
    if not starts <= at < ends:
        return False
    if not starts <= _parse_time(row["raised_at"]) < ends:
        return False
    return row["issuer_key"] in issuer_keys


def authorising_covers(
    db: sqlite3.Connection, alert_id: int, at: datetime, *, viewer_id: int | None = None
) -> tuple[tuple[int, int], ...]:
    _positive_id(alert_id, "alert_id")
    at = values.aware_utc(at, "at")
    if viewer_id is not None:
        _positive_id(viewer_id, "viewer_id")
    # Ended covers cannot satisfy A5, so A4 uses ends for every eligible row.
    query = """
        SELECT c.id, c.cover_id, c.issuer_keys, c.starts, c.ends, a.raised_at, m.issuer_key
        FROM alerts AS a
        JOIN monitors AS m ON m.id = a.monitor_id
        JOIN covers AS c ON c.owner_id = m.owner_id
        WHERE a.id = ? AND c.state = 'active' AND (? IS NULL OR c.cover_id = ?)
        ORDER BY c.id
    """
    return tuple(
        (row["id"], row["cover_id"])
        for row in _rows(db, query, (alert_id, viewer_id, viewer_id))
        if _cover_includes(row, at)
    )


def inbox(db: sqlite3.Connection, viewer_id: int) -> tuple[tuple[Alert, Receipt], ...]:
    _positive_id(viewer_id, "viewer_id")
    query = """
        SELECT a.*, r.id AS receipt_id, r.alert_id, r.recipient_id, r.role, r.cover_ref,
               r.state, r.rev, r.seen_at, r.decision, r.decided_at
        FROM receipts AS r JOIN alerts AS a ON a.id = r.alert_id
        WHERE r.recipient_id = ? AND r.role = 'owner'
        ORDER BY a.id DESC
    """
    return tuple((_alert(row), _receipt(row)) for row in _rows(db, query, (viewer_id,)))


def _append_receipts(db: sqlite3.Connection, alert: Alert, owner_id: int) -> None:
    raised_at = alert.raised.raised_at
    created_at = utc_text(raised_at)
    covers: dict[int, int] = {}
    for cover_ref, recipient in authorising_covers(db, alert.id, raised_at):
        covers.setdefault(recipient, cover_ref)
    rows: list[tuple[_SqlValue, ...]] = [(alert.id, owner_id, "owner", None, created_at)]
    for recipient, cover_ref in covers.items():
        rows.append((alert.id, recipient, "cover", cover_ref, created_at))
    db.executemany(
        """
        INSERT INTO receipts (alert_id, recipient_id, role, cover_ref, state, rev, created_at)
        VALUES (?, ?, ?, ?, 'new', 1, ?)
        """,
        rows,
    )


def _append_alert(db: sqlite3.Connection, monitor_id: int, params: _AlertRow) -> Alert:
    query = """
        INSERT INTO alerts (monitor_id, kind, observation_as_of, value, previous_value, breached,
                            gap_expected_at, last_data_date, last_value, last_success_at,
                            read_failure, freshness, stale, raised_at)
        VALUES (:monitor_id, :kind, :observation_as_of, :value, :previous_value, :breached,
                :gap_expected_at, :last_data_date, :last_value, :last_success_at,
                :read_failure, :freshness, :stale, :raised_at)
        RETURNING *
    """
    return _alert(_one(_rows(db, query, {**params, "monitor_id": monitor_id})))


def _append_evaluation(
    db: sqlite3.Connection,
    monitor_id: int,
    owner_id: int,
    rows: tuple[tuple[_ObservationRow, ...], tuple[_AlertRow, ...]],
) -> tuple[Alert, ...]:
    observations, pending_alerts = rows
    if observations:
        db.executemany(
            "INSERT INTO observations (monitor_id, as_of, value, recorded_at) VALUES (?, ?, ?, ?)",
            ((monitor_id, *params) for params in observations),
        )
    alerts = []
    for params in pending_alerts:
        alert = _append_alert(db, monitor_id, params)
        _append_receipts(db, alert, owner_id)
        alerts.append(alert)
    return tuple(alerts)


def _validate_monitor(new: NewMonitor) -> None:
    if not isinstance(new, NewMonitor):
        raise values.InvalidValue("monitor")
    for field, value in (
        ("owner_id", new.owner_id),
        ("sheet_id", new.sheet_id),
        ("idea_id", new.idea_id),
        ("version_n", new.version_n),
    ):
        _positive_id(value, field)
    _require_text(new.issuer_key, "issuer_key")
    _require_text(new.claim_id, "claim_id")
    values.decimal_text(new.threshold, "threshold")
    if not isinstance(new.series, SeriesId):
        raise values.InvalidValue("series")
    if new.op not in ("above", "below"):
        raise values.InvalidValue("op")


def _insert_monitor(db: sqlite3.Connection, new: NewMonitor, now: datetime) -> Monitor:
    series = new.series
    query = """
        INSERT INTO monitors (owner_id, sheet_id, idea_id, version_n, issuer_key, claim_id, feed_id,
                              instrument, measure, unit, currency, op, threshold, set_at,
                              state, rev)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 1)
        RETURNING *
    """
    arguments = (
        new.owner_id,
        new.sheet_id,
        new.idea_id,
        new.version_n,
        new.issuer_key,
        new.claim_id,
        series.feed_id,
        series.instrument,
        series.measure,
        series.unit,
        series.currency,
        new.op,
        new.threshold,
        utc_text(now),
    )
    return _monitor(_one(_rows(db, query, arguments)))


def _validate_reading(reading: ReadOk | ReadFailed, now: datetime) -> None:
    if isinstance(reading, ReadOk):
        read_at = values.aware_utc(reading.read_at, "reading")
        points = reading.observations
        if not isinstance(points, tuple):
            raise values.InvalidValue("observations")
        if any(not isinstance(point, Observation) for point in points):
            raise values.InvalidValue("observations")
    elif isinstance(reading, ReadFailed):
        read_at = values.aware_utc(reading.at, "reading")
        if not isinstance(reading.code, str):
            raise values.InvalidValue("code")
    else:
        raise values.InvalidValue("reading")
    if read_at > now:
        raise values.InvalidValue("reading")


def add_monitor(  # noqa: PLR0913 - plan Task 6 signature (six arguments)
    db: sqlite3.Connection,
    new: NewMonitor,
    feed: Feed,
    reading: ReadOk | ReadFailed,
    *,
    now: datetime,
    live: frozenset[str] = LIVE_FEEDS,
) -> tuple[Monitor, tuple[Alert, ...]]:
    now = values.aware_utc(now, "now")
    _validate_monitor(new)
    _validate_reading(reading, now)
    if not isinstance(feed, Feed) or feed.id != new.series.feed_id:
        raise values.InvalidValue("feed")
    _require_transaction(db)
    if feed.id not in live:
        raise Unmonitorable("not_live")
    # Assign the monitor's real id before running the evaluation in this transaction.
    monitor = _insert_monitor(db, new, now)
    evaluation = evaluate(monitor, initial_state(monitor, feed), {}, reading, feed, now, live=live)
    _require_series(evaluation, new.series)
    db.execute(
        """
        INSERT INTO monitor_state (monitor_id, rev, last_attempt_at, last_attempt_failed,
                                   last_success_at, last_data_date, last_value, last_condition,
                                   next_data_from, next_expected_at, open_gap)
        VALUES (?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (monitor.id, *_state_values(evaluation.state)),
    )
    alerts = _append_evaluation(db, monitor.id, monitor.owner_id, _evaluation_rows(evaluation))
    return monitor, alerts


def _owned_monitor(db: sqlite3.Connection, monitor_id: int, actor_id: int) -> Monitor:
    query = "SELECT * FROM monitors WHERE id = ? AND owner_id = ?"
    return _monitor(_one(_rows(db, query, (monitor_id, actor_id))))


def end_monitor(
    db: sqlite3.Connection, monitor_id: int, *, rev: int, actor_id: int, now: datetime
) -> Monitor:
    _positive_id(monitor_id, "monitor_id")
    _positive_id(actor_id, "actor_id")
    values.revision(rev)
    now = values.aware_utc(now, "now")
    _require_transaction(db)
    current = _owned_monitor(db, monitor_id, actor_id)
    if current.rev != rev or current.state != "active":
        raise RevisionConflict(current.id, current.rev, current.state)
    updated = db.execute(
        """
        UPDATE monitors SET state = 'ended', ended_by = ?, ended_at = ?, rev = rev + 1
        WHERE id = ? AND rev = ?
        """,
        (actor_id, utc_text(now), monitor_id, rev),
    )
    if not updated.rowcount:
        current = _owned_monitor(db, monitor_id, actor_id)
        raise RevisionConflict(current.id, current.rev, current.state)
    return replace(current, rev=rev + 1, state="ended")


def _require_series(evaluation: Evaluation, series: SeriesId) -> None:
    if any(point.series != series for point in evaluation.recorded):
        raise values.InvalidValue("observations")


def _evaluation_target(db: sqlite3.Connection, monitor_id: int) -> sqlite3.Row:
    query = """
        SELECT m.owner_id, m.state, m.feed_id, m.instrument, m.measure, m.unit, m.currency,
               s.rev FROM monitors AS m
        JOIN monitor_state AS s ON s.monitor_id = m.id
        WHERE m.id = ?
    """
    return _one(_rows(db, query, (monitor_id,)))


def record_evaluation(
    db: sqlite3.Connection, monitor_id: int, expected_rev: int, evaluation: Evaluation
) -> tuple[Alert, ...]:
    """Record an evaluation the caller computed in this same BEGIN IMMEDIATE transaction.

    The caller reads `state_of` and `known_values` inside that transaction. An evaluation whose
    state revision is not `expected_rev` was computed from older reads and is refused.
    """
    _positive_id(monitor_id, "monitor_id")
    values.revision(expected_rev)
    rows = _evaluation_rows(evaluation)
    state_values = _state_values(evaluation.state)
    _require_transaction(db)
    current = _evaluation_target(db, monitor_id)
    if (
        current["rev"] != expected_rev
        or current["state"] != "active"
        or evaluation.state.rev != expected_rev
    ):
        raise RevisionConflict(monitor_id, current["rev"], current["state"])
    _require_series(evaluation, _series(current))
    if (evaluation.monitor_id is not None and evaluation.monitor_id != monitor_id) or (
        evaluation.state.monitor_id is not None and evaluation.state.monitor_id != monitor_id
    ):
        raise values.InvalidValue("monitor")
    updated = db.execute(
        """
        UPDATE monitor_state SET last_attempt_at = ?, last_attempt_failed = ?, last_success_at = ?,
                                 last_data_date = ?, last_value = ?, last_condition = ?,
                                 next_data_from = ?, next_expected_at = ?, open_gap = ?,
                                 rev = rev + 1
        WHERE monitor_id = ? AND rev = ?
        """,
        (*state_values, monitor_id, expected_rev),
    )
    if not updated.rowcount:
        current = _evaluation_target(db, monitor_id)
        raise RevisionConflict(monitor_id, current["rev"], current["state"])
    return _append_evaluation(db, monitor_id, current["owner_id"], rows)


def _owner_receipt(db: sqlite3.Connection, receipt_id: int, actor_id: int) -> Receipt:
    query = """
        SELECT id AS receipt_id, * FROM receipts
        WHERE id = ? AND recipient_id = ? AND role = 'owner'
    """
    return _receipt(_one(_rows(db, query, (receipt_id, actor_id))))


def _receipt_for_write(
    db: sqlite3.Connection, receipt_id: int, rev: int, actor_id: int, now: datetime
) -> tuple[Receipt, str]:
    _positive_id(receipt_id, "receipt_id")
    _positive_id(actor_id, "actor_id")
    values.revision(rev)
    at = utc_text(values.aware_utc(now, "now"))
    _require_transaction(db)
    current = _owner_receipt(db, receipt_id, actor_id)
    if current.rev != rev:
        raise RevisionConflict(current.id, current.rev, current.state)
    return current, at


def _save_receipt(
    db: sqlite3.Connection, receipt: Receipt, at: str, decision: str | None
) -> Receipt:
    updated = db.execute(
        """
        UPDATE receipts SET state = 'seen', seen_at = coalesce(seen_at, ?), rev = rev + 1,
                            decision = ?, decided_at = ?
        WHERE id = ? AND rev = ?
        """,
        (at, decision, at if decision is not None else None, receipt.id, receipt.rev),
    )
    current = _owner_receipt(db, receipt.id, receipt.recipient_id)
    if not updated.rowcount:
        raise RevisionConflict(current.id, current.rev, current.state)
    return current


def mark_seen(
    db: sqlite3.Connection, receipt_id: int, *, rev: int, actor_id: int, now: datetime
) -> Receipt:
    current, at = _receipt_for_write(db, receipt_id, rev, actor_id, now)
    if current.state != "new":
        raise RevisionConflict(current.id, current.rev, current.state)
    return _save_receipt(db, current, at, None)


def decide(  # noqa: PLR0913 - plan Task 6 signature (six arguments)
    db: sqlite3.Connection,
    receipt_id: int,
    *,
    rev: int,
    actor_id: int,
    decision: str,
    now: datetime,
) -> Receipt:
    if decision not in ("no_change", "revise", "watch"):
        raise values.InvalidValue("decision")
    current, at = _receipt_for_write(db, receipt_id, rev, actor_id, now)
    if current.decision is not None:
        raise RevisionConflict(current.id, current.rev, current.state)
    return _save_receipt(db, current, at, decision)
