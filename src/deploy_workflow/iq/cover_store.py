"""Name, end and use covers inside the caller's transaction (S5-D7 to S5-D9).

Writers require the caller's BEGIN IMMEDIATE and every cover row is read again inside it, so
a cover ended on another connection is refused. This module does not read `accounts.db`:
callers of `add_cover`, `end_cover`, `cover_inbox`, `cover_mark_seen` and `log_access` MUST load
`actor` (and `people` in `add_cover`) fresh from `accounts.db` immediately before opening the
`iq.db` transaction, never from a cached session. `alerts.authorising_covers` is the only
implementation of the authorisation rule; this module calls it. Every cover-facing read logs a
`cover_access` row before it releases anything: if the log cannot be written, the call raises
and returns nothing. Selectors write nothing and do not check who is asking (I11-4).
"""

import json
import sqlite3
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import values
from deploy_workflow.iq.alerts import (
    Alert,
    Missing,
    Receipt,
    RevisionConflict,
    _alert,
    _one,
    _parse_time,
    _positive_id,
    _receipt,
    _require_transaction,
    _rows,
    authorising_covers,
)
from deploy_workflow.iq.covers import (
    COVER_ROLES,
    Cover,
    NewCover,
    Person,
    check_cover,
    is_active,
    valid_person,
    valid_request,
)

PROMPT = "does_this_change_your_view"
_ACTIONS = ("list_alerts", "mark_seen", "view_thesis", "view_questions", "open_session", "own_view")
# Reject control, format, surrogate, and line/paragraph separators in log_access subjects.
_SUBJECT_DISALLOWED_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp")


@dataclass(frozen=True)
class ReturnEntry:
    cover: Cover
    window_end: datetime
    alerts: tuple[tuple[Alert, Receipt, Receipt | None], ...]
    access: tuple[tuple[str, str, datetime], ...]


def _stored_list(text: str) -> list[object]:
    try:
        stored = json.loads(text)
    except (ValueError, TypeError):
        raise values.InvalidValue("covers") from None
    if not isinstance(stored, list):
        raise values.InvalidValue("covers")
    return stored


def _topic_ids(text: str) -> tuple[int, ...]:
    topics: list[int] = []
    for topic in _stored_list(text):
        if not isinstance(topic, int) or isinstance(topic, bool):
            raise values.InvalidValue("covers")
        topics.append(topic)
    return tuple(topics)


def _issuer_keys(text: str) -> frozenset[str]:
    keys: list[str] = []
    for key in _stored_list(text):
        if not isinstance(key, str):
            raise values.InvalidValue("covers")
        keys.append(key)
    return frozenset(keys)


def _cover(row: sqlite3.Row) -> Cover:
    ended_at = row["ended_at"]
    state = row["state"]
    if state not in ("active", "ended"):
        raise values.InvalidValue("covers")
    return Cover(
        id=row["id"],
        owner_id=row["owner_id"],
        cover_id=row["cover_id"],
        topic_ids=_topic_ids(row["topic_ids"]),
        issuer_keys=_issuer_keys(row["issuer_keys"]),
        starts=_parse_time(row["starts"]),
        ends=_parse_time(row["ends"]),
        set_by=row["set_by"],
        reason=row["reason"],
        state=state,
        rev=row["rev"],
        ended_at=None if ended_at is None else _parse_time(ended_at),
    )


def _window_end(cover: Cover) -> datetime:
    if cover.ended_at is None:
        return cover.ends
    return min(cover.ended_at, cover.ends)


def _cover_by_id(db: sqlite3.Connection, cover_ref: int) -> Cover:
    return _cover(_one(_rows(db, "SELECT * FROM covers WHERE id = ?", (cover_ref,))))


def _append_access(
    db: sqlite3.Connection, cover_ref: int, actor_id: int, entry: tuple[str, str, datetime]
) -> None:
    action, subject, at = entry
    db.execute(
        """
        INSERT INTO cover_access (cover_ref, actor_id, action, subject, at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (cover_ref, actor_id, action, subject, utc_text(at)),
    )


def _receipts_for_named_cover(db: sqlite3.Connection, cover: Cover, now: datetime) -> None:
    """Give the new cover a receipt for each alert still new for the owner that it authorises."""
    query = """
        SELECT a.id FROM alerts AS a
        JOIN monitors AS m ON m.id = a.monitor_id
        JOIN receipts AS r ON r.alert_id = a.id AND r.recipient_id = m.owner_id
                          AND r.role = 'owner' AND r.state = 'new'
        WHERE m.owner_id = ?
          AND NOT EXISTS (
              SELECT 1 FROM receipts AS x WHERE x.alert_id = a.id AND x.recipient_id = ?
          )
        ORDER BY a.id
    """
    candidates = [row["id"] for row in _rows(db, query, (cover.owner_id, cover.cover_id))]
    created_at = utc_text(now)
    rows = []
    for alert_id in candidates:
        refs = [ref for ref, who in authorising_covers(db, alert_id, now) if who == cover.cover_id]
        if cover.id in refs:
            rows.append((alert_id, cover.cover_id, min(refs), created_at))
    db.executemany(
        """
        INSERT INTO receipts (alert_id, recipient_id, role, cover_ref, state, rev, created_at)
        VALUES (?, ?, 'cover', ?, 'new', 1, ?)
        """,
        rows,
    )


def add_cover(  # noqa: PLR0913 - plan Task 7 signature (seven arguments)
    db: sqlite3.Connection,
    new: NewCover,
    *,
    actor_id: int,
    people: Mapping[int, Person],
    issuer_topics: Mapping[int, str],
    owner_topics: frozenset[int],
    now: datetime,
) -> Cover:
    """Name a new active cover and copy new owner alerts to it inside the caller's transaction.

    Callers MUST load `people` (including `actor`) fresh from `accounts.db` immediately before
    opening the `iq.db` transaction (never from a cached session).
    """
    now = values.aware_utc(now, "now")
    _positive_id(actor_id, "actor_id")
    if not isinstance(people, Mapping):
        raise values.InvalidValue("people")
    starts, ends = valid_request(new)
    _require_transaction(db)
    actor, owner, cover = (people.get(ident) for ident in (actor_id, new.owner_id, new.cover_id))
    if actor is None or owner is None or cover is None:
        raise values.InvalidValue("people")
    if not isinstance(actor, Person) or type(actor.id) is not int or actor.id != actor_id:
        raise values.InvalidValue("people")
    keys = check_cover(
        new,
        actor=actor,
        owner=owner,
        cover=cover,
        issuer_topics=issuer_topics,
        owner_topics=owner_topics,
        now=now,
    )
    query = """
        INSERT INTO covers (owner_id, cover_id, topic_ids, issuer_keys, starts, ends, set_by,
                            set_at, reason, state, rev)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', 1)
        RETURNING *
    """
    arguments = (
        new.owner_id,
        new.cover_id,
        json.dumps(list(new.topic_ids)),
        json.dumps(sorted(keys)),
        utc_text(starts),
        utc_text(ends),
        actor_id,
        utc_text(now),
        new.reason,
    )
    named = _cover(_one(_rows(db, query, arguments)))
    _receipts_for_named_cover(db, named, now)
    return named


def end_cover(
    db: sqlite3.Connection, cover_ref: int, *, rev: int, actor: Person, now: datetime
) -> Cover:
    """End an active cover inside the caller's transaction.

    Callers MUST load `actor` fresh from `accounts.db` immediately before opening the `iq.db`
    transaction (never from a cached session).
    """
    _positive_id(cover_ref, "cover_ref")
    values.revision(rev)
    valid_person(actor)
    now = values.aware_utc(now, "now")
    _require_transaction(db)
    current = _cover_by_id(db, cover_ref)
    permitted = actor.id == current.owner_id or actor.profile_type == "admin"
    if actor.disabled or not permitted or actor.id == current.cover_id:
        raise Missing
    if current.rev != rev or current.state != "active":
        raise RevisionConflict(current.id, current.rev, current.state)
    updated = db.execute(
        """
        UPDATE covers SET state = 'ended', ended_by = ?, ended_at = ?, rev = rev + 1
        WHERE id = ? AND rev = ?
        """,
        (actor.id, utc_text(now), cover_ref, rev),
    )
    latest = _cover_by_id(db, cover_ref)
    if not updated.rowcount:
        raise RevisionConflict(latest.id, latest.rev, latest.state)
    return latest


def covers_of(db: sqlite3.Connection, owner_id: int) -> tuple[Cover, ...]:
    _positive_id(owner_id, "owner_id")
    query = "SELECT * FROM covers WHERE owner_id = ? ORDER BY id"
    return tuple(_cover(row) for row in _rows(db, query, (owner_id,)))


def _active_covers(db: sqlite3.Connection, actor_id: int, now: datetime) -> tuple[Cover, ...]:
    query = "SELECT * FROM covers WHERE cover_id = ? AND state = 'active' ORDER BY id"
    covers = (_cover(row) for row in _rows(db, query, (actor_id,)))
    return tuple(cover for cover in covers if is_active(cover, now))


def cover_inbox(
    db: sqlite3.Connection, *, actor: Person, now: datetime
) -> tuple[tuple[Alert, Receipt], ...]:
    """Return active cover alerts after logging access.

    Callers MUST load `actor` fresh from `accounts.db` immediately before opening the `iq.db`
    transaction (never from a cached session).
    """
    valid_person(actor)
    now = values.aware_utc(now, "now")
    _require_transaction(db)
    if actor.disabled or actor.profile_type not in COVER_ROLES:
        return ()
    actor_id = actor.id
    active = _active_covers(db, actor_id, now)
    if not active:
        return ()
    for cover in active:
        _append_access(db, cover.id, actor_id, ("list_alerts", "alerts", now))
    query = """
        SELECT a.*, r.id AS receipt_id, r.alert_id, r.recipient_id, r.role, r.cover_ref,
               r.state, r.rev, r.seen_at, r.decision, r.decided_at
        FROM receipts AS r JOIN alerts AS a ON a.id = r.alert_id
        WHERE r.recipient_id = ? AND r.role = 'cover'
        ORDER BY a.id DESC
    """
    return tuple(
        (_alert(row), _receipt(row))
        for row in _rows(db, query, (actor_id,))
        if authorising_covers(db, row["alert_id"], now, viewer_id=actor_id)
    )


def cover_mark_seen(
    db: sqlite3.Connection, receipt_id: int, *, rev: int, actor: Person, now: datetime
) -> Receipt:
    """Mark one cover receipt seen after logging access.

    Callers MUST load `actor` fresh from `accounts.db` immediately before opening the `iq.db`
    transaction (never from a cached session).
    """
    _positive_id(receipt_id, "receipt_id")
    valid_person(actor)
    values.revision(rev)
    now = values.aware_utc(now, "now")
    _require_transaction(db)
    if actor.disabled or actor.profile_type not in COVER_ROLES:
        raise Missing
    actor_id = actor.id
    query = """
        SELECT id AS receipt_id, * FROM receipts
        WHERE id = ? AND recipient_id = ? AND role = 'cover'
    """
    current = _receipt(_one(_rows(db, query, (receipt_id, actor_id))))
    authorising = authorising_covers(db, current.alert_id, now, viewer_id=actor_id)
    if not authorising:
        raise Missing
    if current.rev != rev or current.state != "new":
        raise RevisionConflict(current.id, current.rev, current.state)
    entry = ("mark_seen", f"alert:{current.alert_id}", now)
    _append_access(db, authorising[0][0], actor_id, entry)
    updated = db.execute(
        "UPDATE receipts SET state = 'seen', seen_at = ?, rev = rev + 1 WHERE id = ? AND rev = ?",
        (utc_text(now), receipt_id, rev),
    )
    latest = _receipt(_one(_rows(db, query, (receipt_id, actor_id))))
    if not updated.rowcount:
        raise RevisionConflict(latest.id, latest.rev, latest.state)
    return latest


def log_access(  # noqa: PLR0913 - plan Task 7 signature (six arguments)
    db: sqlite3.Connection,
    cover_ref: int,
    *,
    actor: Person,
    action: str,
    subject: str,
    now: datetime,
) -> None:
    """Append a `cover_access` entry for an active cover held by `actor`.

    Callers MUST load `actor` fresh from `accounts.db` immediately before opening the `iq.db`
    transaction (never from a cached session).
    """
    _positive_id(cover_ref, "cover_ref")
    valid_person(actor)
    if action not in _ACTIONS:
        raise values.InvalidValue("action")
    if (
        type(subject) is not str
        or not subject.strip()
        or any(unicodedata.category(ch) in _SUBJECT_DISALLOWED_CATEGORIES for ch in subject)
    ):
        raise values.InvalidValue("subject")
    now = values.aware_utc(now, "now")
    _require_transaction(db)
    if actor.disabled or actor.profile_type not in COVER_ROLES:
        raise Missing
    actor_id = actor.id
    cover = _cover_by_id(db, cover_ref)
    if cover.cover_id != actor_id or not is_active(cover, now):
        raise Missing
    _append_access(db, cover_ref, actor_id, (action, subject, now))


def _alerts_in_window(
    db: sqlite3.Connection, cover: Cover, window_end: datetime
) -> tuple[Alert, ...]:
    query = """
        SELECT a.*, m.issuer_key AS monitor_issuer FROM alerts AS a
        JOIN monitors AS m ON m.id = a.monitor_id
        WHERE m.owner_id = ?
        ORDER BY a.id
    """
    found = []
    for row in _rows(db, query, (cover.owner_id,)):
        alert = _alert(row)
        in_window = cover.starts <= alert.raised.raised_at < window_end
        if in_window and row["monitor_issuer"] in cover.issuer_keys:
            found.append(alert)
    return tuple(found)


def _receipt_of(db: sqlite3.Connection, alert_id: int, recipient_id: int) -> Receipt | None:
    query = "SELECT id AS receipt_id, * FROM receipts WHERE alert_id = ? AND recipient_id = ?"
    row = _rows(db, query, (alert_id, recipient_id)).fetchone()
    return None if row is None else _receipt(row)


def _entry(db: sqlite3.Connection, cover: Cover) -> ReturnEntry:
    window_end = _window_end(cover)
    alerts = []
    for alert in _alerts_in_window(db, cover, window_end):
        owner_receipt = _receipt_of(db, alert.id, cover.owner_id)
        if owner_receipt is None:
            raise values.InvalidValue("receipts")
        alerts.append((alert, owner_receipt, _receipt_of(db, alert.id, cover.cover_id)))
    query = "SELECT action, subject, at FROM cover_access WHERE cover_ref = ? ORDER BY id"
    rows = _rows(db, query, (cover.id,))
    access = tuple((row["action"], row["subject"], _parse_time(row["at"])) for row in rows)
    return ReturnEntry(cover, window_end, tuple(alerts), access)


def return_list(db: sqlite3.Connection, owner_id: int) -> tuple[ReturnEntry, ...]:
    return tuple(_entry(db, cover) for cover in covers_of(db, owner_id))
