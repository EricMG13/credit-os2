"""Persist and read theme sheet claims and drawn-claim records (Task 3-6b)."""

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from deploy_workflow.iq import claims, theme_evidence, theme_sheet

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SOURCED_KEYS = frozenset({"run", "address", "issuer", "metric", "period", "unit", "value"})
_RUN_KEYS = frozenset({"run_id", "digest"})
_DERIVED_KEYS = frozenset(
    {"operation", "operands", "issuer", "metric", "periods", "unit", "result"}
)
_ACCEPTED_KEYS = frozenset({"statement", "accepted_by"})
_DRAWN_KEYS = frozenset({"criteria", "quarter", "order", "claim_ids"})


@dataclass(frozen=True)
class DrawnRecord:
    """Recorded draft parameters and sorted drawn claim ids for a thesis version."""

    draft: str
    criteria: tuple[theme_sheet.Criterion, ...]
    quarter: theme_sheet.Quarter
    order: tuple[str, ...]
    claim_ids: tuple[str, ...]


def _require_transaction(db: sqlite3.Connection) -> None:
    if not db.in_transaction:
        raise ValueError("A write transaction is required.")


def _check_version_id(version_id: int) -> int:
    if (
        not isinstance(version_id, int)
        or isinstance(version_id, bool)
        or not 1 <= version_id < 2**63
    ):
        raise ValueError("Invalid version id.")
    return version_id


def _exact_str(value: object) -> str | None:
    return value if isinstance(value, str) and type(value) is str else None


def _exact_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _canonical_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _str_tuple(raw: object, *, list_only: bool) -> tuple[str, ...] | None:
    ok_container = isinstance(raw, list) if list_only else (
        isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray))
    )
    if not ok_container or not isinstance(raw, Sequence):
        return None
    items: list[str] = []
    for element in raw:
        text = _exact_str(element)
        if text is None:
            return None
        items.append(text)
    return tuple(items)


def _require_strs(values: Sequence[object]) -> bool:
    return all(_exact_str(item) is not None for item in values)


def _serialize_sourced(claim: claims.Sourced) -> tuple[str, str, str]:
    fields = (
        claim.id,
        claim.address,
        claim.issuer,
        claim.metric,
        claim.period,
        claim.unit,
        claim.value,
    )
    if (
        not isinstance(claim.run, claims.PinnedRun)
        or not _require_strs((claim.run.run_id, claim.run.digest, *fields))
    ):
        raise ValueError("Invalid sourced claim.")
    body: dict[str, object] = {
        "run": {"run_id": claim.run.run_id, "digest": claim.run.digest},
        "address": claim.address,
        "issuer": claim.issuer,
        "metric": claim.metric,
        "period": claim.period,
        "unit": claim.unit,
        "value": claim.value,
    }
    return claim.id, "sourced", _canonical_json(body)


def _serialize_derived(claim: claims.Derived) -> tuple[str, str, str]:
    fields = (claim.id, claim.operation, claim.issuer, claim.metric, claim.unit, claim.result)
    operands = _str_tuple(claim.operands, list_only=False)
    periods = _str_tuple(claim.periods, list_only=False)
    if not _require_strs(fields) or operands is None or periods is None:
        raise ValueError("Invalid derived claim.")
    body: dict[str, object] = {
        "operation": claim.operation,
        "operands": list(operands),
        "issuer": claim.issuer,
        "metric": claim.metric,
        "periods": list(periods),
        "unit": claim.unit,
        "result": claim.result,
    }
    return claim.id, "derived", _canonical_json(body)


def _serialize_claim(claim: object) -> tuple[str, str, str]:
    if isinstance(claim, claims.Sourced):
        return _serialize_sourced(claim)
    if isinstance(claim, claims.Derived):
        return _serialize_derived(claim)
    if isinstance(claim, claims.Accepted):
        if not _require_strs((claim.id, claim.statement)):
            raise ValueError("Invalid accepted claim.")
        if claim.accepted_by is not None and _exact_int(claim.accepted_by) is None:
            raise ValueError("Invalid accepted_by.")
        body: dict[str, object] = {"statement": claim.statement, "accepted_by": claim.accepted_by}
        return claim.id, "accepted", _canonical_json(body)
    raise ValueError("Unsupported claim type.")


def _serialize_row(row: object) -> tuple[str, str, str, str, str | None, str | None, str | None]:
    if not isinstance(row, theme_evidence.ThemeClaim) or _exact_str(row.issuer_key) is None:
        raise ValueError("Invalid theme claim row.")
    if row.metric is not None and _exact_str(row.metric) is None:
        raise ValueError("Invalid metric.")
    if row.period_kind is not None and (
        _exact_str(row.period_kind) is None or row.period_kind not in theme_sheet.PERIOD_KINDS
    ):
        raise ValueError("Invalid period kind.")
    if row.period_end is not None and type(row.period_end) is not date:
        raise ValueError("Invalid period end.")
    claim_id, kind, body = _serialize_claim(row.claim)
    end_text = None if row.period_end is None else row.period_end.isoformat()
    return claim_id, kind, body, row.issuer_key, row.metric, row.period_kind, end_text


def save(
    db: sqlite3.Connection,
    version_id: int,
    rows: Sequence[theme_evidence.ThemeClaim],
) -> None:
    """Insert a version's claim rows once in position order inside the caller's transaction."""
    _require_transaction(db)
    vid = _check_version_id(version_id)
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes, bytearray)):
        raise ValueError("Invalid claim rows.")
    prepared = [_serialize_row(row) for row in rows]
    if len({item[0] for item in prepared}) != len(prepared):
        raise ValueError("Duplicate claim id.")
    if db.execute("SELECT 1 FROM theme_claims WHERE version_id = ? LIMIT 1", (vid,)).fetchone():
        raise ValueError("Claims already saved for this version.")
    db.executemany(
        "INSERT INTO theme_claims"
        " (version_id, position, claim_id, kind, body, issuer_key, metric,"
        " period_kind, period_end)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(vid, position, *fields) for position, fields in enumerate(prepared)],
    )


def _as_json_dict(raw: object) -> dict[str, object] | None:
    text = _exact_str(raw)
    if text is None:
        return None
    try:
        loaded: object = json.loads(text)
    except ValueError:
        return None
    if not isinstance(loaded, dict):
        return None
    result: dict[str, object] = {}
    for key, value in loaded.items():
        if not isinstance(key, str) or type(key) is not str:
            return None
        result[key] = value
    return result


def _extract_strs(payload: dict[str, object], keys: tuple[str, ...]) -> list[str] | None:
    values: list[str] = []
    for key in keys:
        text = _exact_str(payload.get(key))
        if text is None:
            return None
        values.append(text)
    return values


def _parse_iso_date(raw: object) -> date | None:
    text = _exact_str(raw)
    if text is None or _ISO_DATE.fullmatch(text) is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _deserialize_sourced(claim_id: str, payload: dict[str, object]) -> claims.Sourced | None:
    if set(payload) != _SOURCED_KEYS:
        return None
    run_raw = payload["run"]
    if not isinstance(run_raw, dict) or set(run_raw) != _RUN_KEYS:
        return None
    run_id, digest = _exact_str(run_raw["run_id"]), _exact_str(run_raw["digest"])
    vals = _extract_strs(payload, ("address", "issuer", "metric", "period", "unit", "value"))
    if run_id is None or digest is None or vals is None:
        return None
    address, issuer, metric, period, unit, value = vals
    return claims.Sourced(
        claim_id, claims.PinnedRun(run_id, digest), address, issuer, metric, period, unit, value
    )


def _deserialize_derived(claim_id: str, payload: dict[str, object]) -> claims.Derived | None:
    if set(payload) != _DERIVED_KEYS:
        return None
    vals = _extract_strs(payload, ("operation", "issuer", "metric", "unit", "result"))
    operands = _str_tuple(payload["operands"], list_only=True)
    periods = _str_tuple(payload["periods"], list_only=True)
    if vals is None or operands is None or periods is None:
        return None
    operation, issuer, metric, unit, result = vals
    return claims.Derived(claim_id, operation, operands, issuer, metric, periods, unit, result)


def _deserialize_accepted(claim_id: str, payload: dict[str, object]) -> claims.Accepted | None:
    if set(payload) != _ACCEPTED_KEYS:
        return None
    statement = _exact_str(payload["statement"])
    if statement is None:
        return None
    raw_by = payload["accepted_by"]
    if raw_by is None:
        return claims.Accepted(claim_id, statement, None)
    accepted_by = _exact_int(raw_by)
    return None if accepted_by is None else claims.Accepted(claim_id, statement, accepted_by)


def _deserialize_claim(kind: str, claim_id: str, payload: dict[str, object]) -> claims.Claim | None:
    if kind == "sourced":
        return _deserialize_sourced(claim_id, payload)
    if kind == "derived":
        return _deserialize_derived(claim_id, payload)
    if kind == "accepted":
        return _deserialize_accepted(claim_id, payload)
    return None


def _deserialize_row(row: tuple[object, ...]) -> theme_evidence.ThemeClaim | None:
    if len(row) != 7:
        return None
    claim_id, kind = _exact_str(row[0]), _exact_str(row[1])
    payload, issuer_key = _as_json_dict(row[2]), _exact_str(row[3])
    if claim_id is None or kind is None or payload is None or issuer_key is None:
        return None
    claim = _deserialize_claim(kind, claim_id, payload)
    metric = None if row[4] is None else _exact_str(row[4])
    period_kind = None if row[5] is None else _exact_str(row[5])
    period_end = None if row[6] is None else _parse_iso_date(row[6])
    bad_kind = row[5] is not None and (
        period_kind is None or period_kind not in theme_sheet.PERIOD_KINDS
    )
    bad_meta = (
        (row[4] is not None and metric is None)
        or bad_kind
        or (row[6] is not None and period_end is None)
    )
    if claim is None or bad_meta:
        return None
    return theme_evidence.ThemeClaim(claim, issuer_key, metric, period_kind, period_end)


def read(db: sqlite3.Connection, version_id: int) -> tuple[theme_evidence.ThemeClaim, ...]:
    """Read a thesis version's saved claims in position order; fail closed on corrupt rows."""
    vid = _check_version_id(version_id)
    rows = db.execute(
        "SELECT claim_id, kind, body, issuer_key, metric, period_kind, period_end"
        " FROM theme_claims WHERE version_id = ? ORDER BY position",
        (vid,),
    ).fetchall()
    result: list[theme_evidence.ThemeClaim] = []
    for raw_row in rows:
        item = _deserialize_row(tuple(raw_row))
        if item is None:
            raise ValueError(str(vid)) from None
        result.append(item)
    return tuple(result)


def _validate_criterion(item: object) -> list[str]:
    if (
        not isinstance(item, theme_sheet.Criterion)
        or not _require_strs((item.metric, item.unit))
        or item.period_kind not in theme_sheet.PERIOD_KINDS
        or item.direction not in ("higher_first", "lower_first")
    ):
        raise ValueError("Invalid criterion.")
    return [item.metric, item.unit, item.period_kind, item.direction]


def record_drawn(  # noqa: PLR0913 - signature fixed by plan Task 6
    db: sqlite3.Connection,
    version_id: int,
    draft: str,
    criteria: Sequence[theme_sheet.Criterion],
    quarter: theme_sheet.Quarter,
    order: Sequence[str],
    claim_ids: Sequence[str],
) -> None:
    """Record or replace the single drawn-claim snapshot for a thesis version."""
    _require_transaction(db)
    vid = _check_version_id(version_id)
    if not _exact_str(draft):
        raise ValueError("Invalid draft digest.")
    if not isinstance(criteria, Sequence) or isinstance(criteria, (str, bytes, bytearray)):
        raise ValueError("Invalid criteria.")
    if not isinstance(quarter, theme_sheet.Quarter):
        raise ValueError("Invalid quarter.")
    order_items = _str_tuple(order, list_only=False)
    id_items = _str_tuple(claim_ids, list_only=False)
    if order_items is None or id_items is None:
        raise ValueError("Invalid order or claim_ids.")
    payload: dict[str, object] = {
        "criteria": [_validate_criterion(item) for item in criteria],
        "quarter": [quarter.year, quarter.quarter],
        "order": list(order_items),
        "claim_ids": sorted(id_items),
    }
    db.execute(
        "INSERT OR REPLACE INTO theme_drawn (version_id, draft, body) VALUES (?, ?, ?)",
        (vid, draft, _canonical_json(payload)),
    )


def _criterion_direction(raw: object) -> Literal["higher_first", "lower_first"] | None:
    if raw == "higher_first":
        return "higher_first"
    if raw == "lower_first":
        return "lower_first"
    return None


def _deserialize_criterion(raw: object) -> theme_sheet.Criterion | None:
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    metric, unit, period_kind = _exact_str(raw[0]), _exact_str(raw[1]), _exact_str(raw[2])
    direction = _criterion_direction(raw[3])
    if (
        metric is None
        or unit is None
        or period_kind is None
        or period_kind not in theme_sheet.PERIOD_KINDS
        or direction is None
    ):
        return None
    return theme_sheet.Criterion(metric, unit, period_kind, direction)


def _deserialize_drawn(draft_raw: object, body_raw: object) -> DrawnRecord | None:
    draft = _exact_str(draft_raw)
    payload = _as_json_dict(body_raw)
    if not draft or payload is None or set(payload) != _DRAWN_KEYS:
        return None
    raw_criteria, raw_quarter = payload["criteria"], payload["quarter"]
    if not isinstance(raw_criteria, list) or not isinstance(raw_quarter, list):
        return None
    criteria = tuple(_deserialize_criterion(item) for item in raw_criteria)
    if len(raw_quarter) != 2 or any(item is None for item in criteria):
        return None
    year, quarter = _exact_int(raw_quarter[0]), _exact_int(raw_quarter[1])
    order = _str_tuple(payload["order"], list_only=True)
    claim_ids = _str_tuple(payload["claim_ids"], list_only=True)
    if (
        year is None
        or quarter is None
        or not 1 <= quarter <= 4
        or order is None
        or claim_ids is None
    ):
        return None
    if list(claim_ids) != sorted(claim_ids):
        return None
    valid_criteria = tuple(item for item in criteria if item is not None)
    return DrawnRecord(draft, valid_criteria, theme_sheet.Quarter(year, quarter), order, claim_ids)


def read_drawn(db: sqlite3.Connection, version_id: int) -> DrawnRecord | None:
    """Return the version's recorded draft snapshot, or None when unrecorded."""
    vid = _check_version_id(version_id)
    row = db.execute(
        "SELECT draft, body FROM theme_drawn WHERE version_id = ?",
        (vid,),
    ).fetchone()
    if row is None:
        return None
    record = _deserialize_drawn(row[0], row[1])
    if record is None:
        raise ValueError(str(vid)) from None
    return record
