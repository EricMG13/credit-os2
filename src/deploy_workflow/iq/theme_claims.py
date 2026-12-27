"""Persist and read theme sheet claims and drawn-claim records (Task 3-6b)."""

import json
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal, TypedDict, cast

from deploy_workflow.iq import claims, theme_evidence, theme_sheet

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_SOURCED_KEYS = frozenset({"run", "address", "issuer", "metric", "period", "unit", "value"})
_V2_KEYS = frozenset({"currency", "period_kind", "run_folder", "display_text"})
_ROLES = ("value", "numerator", "denominator", "minuend", "subtrahend")
_PERIOD_KINDS = ("FY", "LTM", "Q", "YTD", "MRQ")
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
    if type(version_id) is not int or not 1 <= version_id < 2**63:
        raise ValueError("Invalid version id.")
    return version_id


def _exact_str(value: object) -> str | None:
    if not isinstance(value, str) or type(value) is not str:
        return None
    return None if any("\ud800" <= ch <= "\udfff" for ch in value) else value


def _exact_int(value: object) -> int | None:
    return value if isinstance(value, int) and type(value) is int else None


def _canonical_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _str_tuple(raw: object, *, list_only: bool, unique: bool = False) -> tuple[str, ...] | None:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes, bytearray)):
        return None
    if list_only and not isinstance(raw, list):
        return None
    items: list[str] = []
    for element in raw:
        text = _exact_str(element)
        if text is None:
            return None
        items.append(text)
    return None if unique and len(set(items)) != len(items) else tuple(items)


def _require_strs(values: Sequence[object]) -> bool:
    return all(_exact_str(item) is not None for item in values)


class _ClaimMetadata(TypedDict, total=False):
    currency: str
    period_kind: claims.PeriodKind
    run_folder: str
    display_text: str


def _metadata(payload: dict[str, object]) -> _ClaimMetadata:
    fields = {key: payload[key] for key in _V2_KEYS.intersection(payload)}
    if not all(_exact_str(value) for value in fields.values()):
        raise ValueError("Invalid v2 claim metadata.")
    if "period_kind" in fields and fields["period_kind"] not in _PERIOD_KINDS:
        raise ValueError("Invalid v2 claim period kind.")
    return cast(_ClaimMetadata, fields)


def _roles(raw: object) -> tuple[claims.OperandRole, ...]:
    values = _str_tuple(raw, list_only=False)
    if values is None or any(value not in _ROLES for value in values):
        raise ValueError("Invalid v2 claim operand roles.")
    return cast(tuple[claims.OperandRole, ...], values)


def _write_metadata(claim: claims.Sourced | claims.Derived) -> _ClaimMetadata:
    return _metadata({key: value for key in _V2_KEYS if (value := getattr(claim, key)) is not None})


def _serialize_sourced(claim: claims.Sourced) -> tuple[str, str, str]:
    if type(claim.run) is not claims.PinnedRun:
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
    hdr = (claim.id, claim.run.run_id, claim.run.digest)
    if not _require_strs(hdr) or not _require_strs([v for k, v in body.items() if k != "run"]):
        raise ValueError("Invalid sourced claim.")
    body.update(_write_metadata(claim))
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
    if not isinstance(claim.operand_roles, tuple):
        raise TypeError("Invalid v2 claim operand roles.")
    if claim.operand_roles:
        body["operand_roles"] = _roles(claim.operand_roles)
    body.update(_write_metadata(claim))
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


def _valid_claim_meta(
    claim: claims.Claim, metric: object, period_kind: object, period_end: object
) -> bool:
    bad_metric = metric is not None and _exact_str(metric) is None
    bad_kind = period_kind is not None and (
        _exact_str(period_kind) is None or period_kind not in theme_sheet.PERIOD_KINDS
    )
    if bad_metric or bad_kind or (period_end is not None and type(period_end) is not date):
        return False
    stated = period_kind is not None or period_end is not None
    if isinstance(claim, claims.Accepted):
        return bool(metric) and not stated
    if isinstance(claim, claims.Derived) and len(claim.periods) > 1 and stated:
        return False
    return metric is None


def _serialize_row(row: object) -> tuple[str, str, str, str, str | None, str | None, str | None]:
    if not isinstance(row, theme_evidence.ThemeClaim) or _exact_str(row.issuer_key) is None:
        raise ValueError("Invalid theme claim row.")
    claim_id, kind, body = _serialize_claim(row.claim)
    if not _valid_claim_meta(row.claim, row.metric, row.period_kind, row.period_end):
        raise ValueError("Invalid theme claim fields.")
    end_text = None if row.period_end is None else row.period_end.isoformat()
    return claim_id, kind, body, row.issuer_key, row.metric, row.period_kind, end_text


def _has_claim_sets_table(db: sqlite3.Connection) -> bool:
    return (
        db.execute(
            "SELECT 1 FROM main.sqlite_master"
            " WHERE type = 'table' AND LOWER(name) = 'theme_claim_sets'"
        ).fetchone()
        is not None
    )


def _record_empty_claim_set(db: sqlite3.Connection, version_id: int, *, has_table: bool) -> None:
    if not has_table:
        db.execute(
            "CREATE TABLE IF NOT EXISTS main.theme_claim_sets ("
            "version_id INTEGER PRIMARY KEY"
            " CHECK (typeof(version_id) = 'integer' AND version_id > 0)"
            ")"
        )
    db.execute("INSERT INTO main.theme_claim_sets (version_id) VALUES (?)", (version_id,))


def save(
    db: sqlite3.Connection,
    version_id: int,
    rows: Sequence[theme_evidence.ThemeClaim],
) -> None:
    """Insert a version's claim rows once in position order inside the caller's transaction."""
    _require_transaction(db)
    vid = _check_version_id(version_id)
    ok = isinstance(rows, Sequence) and not isinstance(rows, (str, bytes, bytearray))
    if not ok:
        raise ValueError("Invalid claim rows.")
    prepared = [_serialize_row(row) for row in rows]
    if len({item[0] for item in prepared}) != len(prepared):
        raise ValueError("Duplicate claim id.")
    db.execute("SAVEPOINT iq_theme_claims_save")
    try:
        has_sets = _has_claim_sets_table(db)
        in_claims = (
            db.execute(
                "SELECT 1 FROM main.theme_claims WHERE version_id = ? LIMIT 1", (vid,)
            ).fetchone()
            is not None
        )
        in_sets = (
            has_sets
            and db.execute(
                "SELECT 1 FROM main.theme_claim_sets WHERE version_id = ? LIMIT 1", (vid,)
            ).fetchone()
            is not None
        )
        if in_claims or in_sets:
            raise ValueError("Claims already saved for this version.")
        if prepared:
            db.executemany(
                "INSERT INTO main.theme_claims (version_id, position, claim_id, kind, body,"
                " issuer_key, metric, period_kind, period_end)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(vid, position, *fields) for position, fields in enumerate(prepared)],
            )
        else:
            _record_empty_claim_set(db, vid, has_table=has_sets)
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK TO SAVEPOINT iq_theme_claims_save")
            db.execute("RELEASE SAVEPOINT iq_theme_claims_save")
        raise
    db.execute("RELEASE SAVEPOINT iq_theme_claims_save")


def _reject_constant(value: str) -> object:
    raise ValueError(value)


def _no_dup_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    out: dict[str, object] = {}
    for key, val in pairs:
        if _exact_str(key) is None or key in out:
            raise ValueError("Duplicate or invalid JSON key.")
        out[key] = val
    return out


def _as_json_dict(raw: object) -> dict[str, object] | None:
    text = _exact_str(raw)
    if text is None:
        return None
    try:
        loaded: object = json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_no_dup_pairs
        )
    except (ValueError, RecursionError):
        return None
    return loaded if isinstance(loaded, dict) else None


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
    run_raw = payload.get("run")
    if set(payload) - _V2_KEYS != _SOURCED_KEYS or not isinstance(run_raw, dict):
        return None
    run_id, digest = _exact_str(run_raw.get("run_id")), _exact_str(run_raw.get("digest"))
    vals = _extract_strs(payload, ("address", "issuer", "metric", "period", "unit", "value"))
    if set(run_raw) != _RUN_KEYS or run_id is None or digest is None or vals is None:
        return None
    run = claims.PinnedRun(run_id, digest)
    try:
        metadata = _metadata(payload)
    except ValueError:
        return None
    address, issuer, metric, period, unit, value = vals
    return claims.Sourced(claim_id, run, address, issuer, metric, period, unit, value, **metadata)


def _deserialize_derived(claim_id: str, payload: dict[str, object]) -> claims.Derived | None:
    if set(payload) - _V2_KEYS - {"operand_roles"} != _DERIVED_KEYS:
        return None
    vals = _extract_strs(payload, ("operation", "issuer", "metric", "unit", "result"))
    operands = _str_tuple(payload["operands"], list_only=True)
    periods = _str_tuple(payload["periods"], list_only=True)
    if vals is None or operands is None or periods is None:
        return None
    try:
        metadata = _metadata(payload)
        raw_roles = payload.get("operand_roles", [])
        if not isinstance(raw_roles, list):
            return None
        roles = _roles(raw_roles)
    except ValueError:
        return None
    return claims.Derived(
        claim_id,
        vals[0],
        operands,
        vals[1],
        vals[2],
        periods,
        vals[3],
        vals[4],
        operand_roles=roles,
        **metadata,
    )


def _deserialize_accepted(claim_id: str, payload: dict[str, object]) -> claims.Accepted | None:
    statement = _exact_str(payload.get("statement"))
    if set(payload) != _ACCEPTED_KEYS or statement is None:
        return None
    raw_by = payload["accepted_by"]
    by = None if raw_by is None else _exact_int(raw_by)
    return None if raw_by is not None and by is None else claims.Accepted(claim_id, statement, by)


def _deserialize_claim(kind: str, claim_id: str, payload: dict[str, object]) -> claims.Claim | None:
    if kind == "sourced":
        return _deserialize_sourced(claim_id, payload)
    if kind == "derived":
        return _deserialize_derived(claim_id, payload)
    if kind == "accepted":
        return _deserialize_accepted(claim_id, payload)
    return None


def _decode_text(kind: object, raw: object, *, nullable: bool = False) -> tuple[bool, str | None]:
    if type(kind) is str and nullable and kind == "null":
        return True, None
    if type(kind) is not str or kind != "text" or not isinstance(raw, bytes):
        return False, None
    try:
        clean = _exact_str(raw.decode("utf-8"))
    except UnicodeDecodeError:
        return False, None
    return (False, None) if clean is None else (True, clean)


def _deserialize_row(row: tuple[object, ...], pos: int) -> theme_evidence.ThemeClaim | None:
    if len(row) != 16 or row[0] != "integer" or type(row[1]) is not int or row[1] != pos:
        return None
    cols = [_decode_text(row[i], row[i + 1], nullable=i > 8) for i in range(2, 16, 2)]
    if any(not ok for ok, _ in cols):
        return None
    claim_id, kind, body, issuer_key, metric, period_kind, end_raw = (v for _, v in cols)
    payload = _as_json_dict(body)
    if claim_id is None or kind is None or issuer_key is None or payload is None:
        return None
    claim = _deserialize_claim(kind, claim_id, payload)
    period_end = None if end_raw is None else _parse_iso_date(end_raw)
    if claim is None or (end_raw is not None and period_end is None):
        return None
    if not _valid_claim_meta(claim, metric, period_kind, period_end):
        return None
    return theme_evidence.ThemeClaim(claim, issuer_key, metric, period_kind, period_end)


def read(db: sqlite3.Connection, version_id: int) -> tuple[theme_evidence.ThemeClaim, ...]:
    """Read a thesis version's saved claims in position order; fail closed on corrupt rows."""
    vid = _check_version_id(version_id)
    rows = db.execute(
        "SELECT typeof(position), CASE WHEN typeof(position) = 'integer' THEN position END,"
        " typeof(claim_id), CAST(claim_id AS BLOB), typeof(kind), CAST(kind AS BLOB),"
        " typeof(body), CAST(body AS BLOB), typeof(issuer_key), CAST(issuer_key AS BLOB),"
        " typeof(metric), CAST(metric AS BLOB), typeof(period_kind), CAST(period_kind AS BLOB),"
        " typeof(period_end), CAST(period_end AS BLOB)"
        " FROM theme_claims WHERE version_id = ? ORDER BY position",
        (vid,),
    ).fetchall()
    result: list[theme_evidence.ThemeClaim] = []
    seen_ids: set[str] = set()
    for expected_pos, raw_row in enumerate(rows):
        item = _deserialize_row(tuple(raw_row), expected_pos)
        if item is None or item.claim.id in seen_ids:
            raise ValueError(str(vid)) from None
        seen_ids.add(item.claim.id)
        result.append(item)
    return tuple(result)


def _validate_criterion(item: object) -> list[str]:
    if (
        not isinstance(item, theme_sheet.Criterion)
        or not _require_strs((item.metric, item.unit, item.period_kind, item.direction))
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
    ok = isinstance(criteria, Sequence) and not isinstance(criteria, (str, bytes, bytearray))
    if not ok:
        raise ValueError("Invalid criteria.")
    if type(quarter) is not theme_sheet.Quarter:
        raise ValueError("Invalid quarter.")
    order_items = _str_tuple(order, list_only=False, unique=True)
    id_items = _str_tuple(claim_ids, list_only=False, unique=True)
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


def _deserialize_criterion(raw: object) -> theme_sheet.Criterion | None:
    vals = _str_tuple(raw, list_only=True)
    if vals is None or len(vals) != 4 or vals[2] not in theme_sheet.PERIOD_KINDS:
        return None
    if vals[3] not in ("higher_first", "lower_first"):
        return None
    direction: Literal["higher_first", "lower_first"] = (
        "higher_first" if vals[3] == "higher_first" else "lower_first"
    )
    return theme_sheet.Criterion(vals[0], vals[1], vals[2], direction)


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
    order = _str_tuple(payload["order"], list_only=True, unique=True)
    claim_ids = _str_tuple(payload["claim_ids"], list_only=True, unique=True)
    if year is None or quarter is None or not 1 <= quarter <= 4:
        return None
    if order is None or claim_ids is None or list(claim_ids) != sorted(claim_ids):
        return None
    valid_criteria = tuple(item for item in criteria if item is not None)
    return DrawnRecord(draft, valid_criteria, theme_sheet.Quarter(year, quarter), order, claim_ids)


def read_drawn(db: sqlite3.Connection, version_id: int) -> DrawnRecord | None:
    """Return the version's recorded draft snapshot, or None when unrecorded."""
    vid = _check_version_id(version_id)
    row = db.execute(
        "SELECT typeof(draft), CAST(draft AS BLOB), typeof(body), CAST(body AS BLOB)"
        " FROM theme_drawn WHERE version_id = ?",
        (vid,),
    ).fetchone()
    if row is None:
        return None
    raw = tuple(row)
    ok_d, draft = _decode_text(raw[0], raw[1])
    ok_b, body = _decode_text(raw[2], raw[3])
    record = _deserialize_drawn(draft, body) if ok_d and ok_b else None
    if record is None:
        raise ValueError(str(vid)) from None
    return record
