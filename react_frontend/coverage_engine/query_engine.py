"""Query an already authorized Coverage universe and retain complete cohort traces."""

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from operator import ge, gt, le, lt
from typing import Any, TypeGuard

from deploy_workflow.rv_book import PRICING_HEADERS, RvBookRead, RvRow, TabRead
from deploy_workflow.sector_taxonomy import MatchState, classify_row

from . import analytics as an

type Row = Mapping[str, Any]

MAX_AST_DEPTH = 4
MAX_PREDICATES = 32
MAX_SAFE_INT = (1 << 53) - 1
MAX_SEARCH_LEN = 200
MAX_PAGE_LIMIT = 200
DEFAULT_PAGE_LIMIT = 50
MAX_TRACE_LIMIT = 50

_FIELDS = {
    "issuer.key": "key",
    "issuer.name": "name",
    "run.state": "runState",
    "run.sector": "runSector",
    "rating.rank": "ratingRank",
    "rating.bucket": "ratingBucket",
    "qualitative.text": "qualitativeText",
    "rec.final": "finalRecommendation",
    "clearance.status": "clearanceStatus",
    "posture.status": "postureStatus",
    "maturity": "maturity",
}
_NUMERIC_PREFIXES = ("cp1.ratio.", "cp2.factor.")
_PREFIXES = (*_NUMERIC_PREFIXES, "taxonomy.", "rv.", "completeness.")
_RV_NUMERIC = ("mid_3y_dm", "oas", "z_spread", "mid_ytm", "ytw", "bid", "ask")
_NUMERIC = {"rating.rank", *(f"rv.{name}" for name in _RV_NUMERIC)}
_ORDERED = {"gte": ge, "lte": le, "gt": gt, "lt": lt}
_NUMERIC_OPS = {*_ORDERED, "between"}
_MISSING = (None, "", "Unclassified", "NR", "–")
_ALIASES = {"deskGroup": "desk_group", "subGroup": "sub_group", "quote_date": "quoteDate"}


class QueryError(ValueError):
    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def _page(offset: int, limit: int, maximum: int) -> None:
    if not all(type(i) is int and abs(i) <= MAX_SAFE_INT for i in (offset, limit)):
        raise QueryError("unsafe_integer")
    if offset < 0 or not 1 <= limit <= maximum:
        raise QueryError("invalid_page")


def _allowed(field: object) -> TypeGuard[str]:
    return isinstance(field, str) and (
        field in _FIELDS
        or any(field.startswith(prefix) and field[len(prefix) :].strip() for prefix in _PREFIXES)
    )


def _number(value: object) -> Decimal | None:
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if an.finite(number) else None


def _check_leaf(node: Mapping[str, Any], op: str) -> None:
    field = node.get("field")
    if not _allowed(field):
        raise QueryError("invalid_field")
    if op not in _ORDERED and op not in ("eq", "in", "between", "contains_literal", "is_missing"):
        raise QueryError("unknown_operator")
    args = node.get("values") if op == "in" else [node.get(k) for k in ("min", "max", "value")]
    if not isinstance(args, (list, tuple)):
        raise QueryError("invalid_predicate")
    flags = op in ("eq", "in") and field.startswith("completeness.")
    numeric = op in _NUMERIC_OPS and (field in _NUMERIC or field.startswith(_NUMERIC_PREFIXES))
    for arg in args:
        _check_bound(arg, flags=flags, numeric=numeric)


def _check_bound(arg: object, *, flags: bool, numeric: bool) -> None:
    if isinstance(arg, bool) and not flags or isinstance(arg, int) and abs(arg) > MAX_SAFE_INT:
        raise QueryError("unsafe_integer")
    if numeric and arg is not None:
        if (number := _number(arg)) is None:
            raise QueryError("invalid_predicate")
        if number.copy_abs() > MAX_SAFE_INT and number == number.to_integral_value():
            raise QueryError("unsafe_integer")
    elif not isinstance(arg, (type(None), str, int)) and not an.finite(arg):
        raise QueryError("invalid_predicate")


def _check_filter(node: object, depth: int, remaining: int) -> int:
    if depth > MAX_AST_DEPTH:
        raise QueryError("ast_depth_exceeded")
    if not isinstance(node, Mapping) or not isinstance(op := node.get("op"), str):
        raise QueryError("invalid_filter")
    if op in ("not", "and", "or"):
        children = (node.get("child"),) if op == "not" else node.get("children")
        if not isinstance(children, (list, tuple)) or not children:
            raise QueryError("invalid_filter")
        for child in children:
            remaining = _check_filter(child, depth + 1, remaining)
        return remaining
    if remaining == 0:
        raise QueryError("predicate_limit_exceeded")
    _check_leaf(node, op)
    return remaining - 1


def validate_query_spec(spec: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, Mapping):
        raise QueryError("invalid_spec")
    if not isinstance(search := spec.get("search", ""), str) or len(search) > MAX_SEARCH_LEN:
        raise QueryError("search_too_long")
    if (node := spec.get("filter")) is not None:
        _check_filter(node, 1, MAX_PREDICATES)
    sort = spec.get("sort", ())
    if not isinstance(sort, (list, tuple)) or not all(
        isinstance(s, Mapping) and _allowed(s.get("field")) and s.get("dir") in ("asc", "desc")
        for s in sort
    ):
        raise QueryError("invalid_sort")
    if not isinstance(page := spec.get("page", {}), Mapping):
        raise QueryError("invalid_page")
    _page(page.get("offset", 0), page.get("limit", DEFAULT_PAGE_LIMIT), MAX_PAGE_LIMIT)
    if not isinstance(spec.get("periodKey", ""), (str, type(None))):
        raise QueryError("invalid_period")
    return dict(spec)


def _field(row: Row, field: str, period: object) -> Any:
    if not _allowed(field):
        return None
    group, _, key = field.rpartition(".")
    data = row.get("factors" if group == "cp2.factor" else group)
    if group == "cp1.ratio":
        data = (row.get("ratios") or {}).get(period)
    nested = data.get(key, data.get(_ALIASES.get(key, key))) if isinstance(data, Mapping) else None
    value = row.get(_FIELDS.get(field, field), nested)
    value = value.get("value") if isinstance(value, Mapping) else value
    return value.isoformat() if isinstance(value, date) else value


def _compare(op: str, value: Any, bound: Any) -> bool:
    if type(value) in (int, Decimal):
        value, bound = Decimal(value), _number(bound)
    if type(value) is not type(bound):
        return False
    if op == "contains_literal":
        return isinstance(value, str) and bound.casefold() in value.casefold()
    return bool(value == bound) if op == "eq" else bool(_ORDERED[op](value, bound))


def _matches(row: Row, node: Mapping[str, Any], period: object) -> bool:
    op = node["op"]
    if op in ("and", "or"):
        matches = (_matches(row, child, period) for child in node["children"])
        return all(matches) if op == "and" else any(matches)
    if op == "not":
        return not _matches(row, node["child"], period)
    field = node["field"]
    return _eval_leaf(node, op, _field(row, field, period), field=field)


def _eval_leaf(node: Row, op: str, value: Any, *, field: str) -> bool:
    if op in _NUMERIC_OPS and (field in _NUMERIC or field.startswith(_NUMERIC_PREFIXES)):
        value = _number(value)
    if isinstance(value, Decimal) and not an.finite(value):
        return op == "is_missing" or node.get("includeMissing") is True
    missing = value in _MISSING
    if op in ("eq", "in"):
        bounds = node["values"] if op == "in" else (node.get("value"),)
        if missing:
            return node.get("includeMissing") is True or value in bounds
        return any(_compare("eq", value, b) for b in bounds)
    if op == "is_missing" or missing:
        return missing and (op == "is_missing" or node.get("includeMissing") is True)
    if op == "between":
        lo, hi = node.get("min"), node.get("max")
        above = lo is None or _compare("gte", value, lo)
        return above and (hi is None or _compare("lte", value, hi))
    return _compare(op, value, node.get("value"))


def _sort_key(value: Any, descending: bool) -> tuple[bool, int, Any]:
    if isinstance(value, int) or an.finite(value):
        return descending, 0, value
    if isinstance(value, str) and value not in _MISSING:
        return descending, 1, value.casefold()
    return not descending, 0, None


@dataclass(frozen=True)
class TracePage:
    trace_id: str
    formula: str
    total_operands: int
    offset: int
    limit: int
    operands: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class QueryResult:
    rows: tuple[dict[str, Any], ...]
    total_count: int
    excluded_counts: dict[str, int]
    cohort_stats: an.CohortStats | None
    cohort_trace_id: str | None
    traces: Mapping[str, dict[str, Any]]
    cohort_qualifying_count: int = 0
    cohort_excluded: tuple[tuple[str, str], ...] = ()


def _period_grain(grain: object, period: tuple[str, ...]) -> an.CohortKey | None:
    key = tuple(grain) if isinstance(grain, (list, tuple)) else ()
    if len(key) != 5 or key[:2] != period or not all(period):
        return None
    return key if all(k is None or isinstance(k, str) for k in key) else None


def _cohort(rows: Sequence[Row], spec: Row, counts: dict[str, int]) -> an.CohortEvaluation:
    period, metric = spec.get("periodKey"), spec.get("cohortMetric")
    if not isinstance(period, str) or not isinstance(metric, str):
        return None, 0, ()
    parts = tuple(period.split(":"))
    observations = []
    for row in rows:
        state = {"Unverified": "unverified", "Test preview": "preview"}.get(row.get("runState", ""))
        if state and spec.get("includeUnverified") is not True:
            counts[state] += 1
            continue
        values = (row.get("ratios") or {}).get(period) or {}
        value, grain = values.get(metric), values.get("cohort_key")
        if isinstance(value, Mapping):
            grain, value = value.get("cohort_key", grain), value.get("value")
        observations.append((row["key"], value, _period_grain(grain, parts)))
    if (requested := spec.get("cohortKey")) is None:
        grains = {key for _, _, key in observations if key}
        keys = {key for _, value, key in observations if key and an.finite(value)} or grains
        requested = keys.pop() if len(keys) == 1 else None
    result = an.evaluate_cohort(observations, cohort_key=_period_grain(requested, parts) or ())
    counts["missing"] = len(result[2])
    return result


def evaluate_query(universe: Sequence[Row], spec: Mapping[str, Any]) -> QueryResult:
    spec = validate_query_spec(spec)
    node, period = spec.get("filter"), spec.get("periodKey")
    terms = spec.get("search", "").casefold().split()
    rows = []
    for row in universe:
        fields = (row.get(k) or "" for k in ("qualitativeText", "name"))
        text = "\n".join(fields).casefold() if terms else ""
        if (node is None or _matches(row, node, period)) and all(t in text for t in terms):
            rows.append(row)
    counts = {"unverified": 0, "preview": 0, "missing": 0}
    stats, n, excluded = _cohort(rows, spec, counts)
    trace_id, traces = None, {}
    if stats:
        trace_id = sha256(repr((period, spec.get("cohortMetric"), stats)).encode()).hexdigest()
        traces[trace_id] = {"formula": "Tukey quartiles", "operands": stats.operands}
    rows.sort(key=lambda row: row["key"])
    for item in reversed(spec.get("sort", ())):
        desc, field = item.get("dir") == "desc", item["field"]
        rows.sort(key=lambda row: _sort_key(_field(row, field, period), desc), reverse=desc)
    page = spec.get("page", {})
    offset, limit = page.get("offset", 0), page.get("limit", DEFAULT_PAGE_LIMIT)
    selected = tuple(map(dict, rows[offset : offset + limit]))
    return QueryResult(selected, len(rows), counts, stats, trace_id, traces, n, excluded)


def get_trace_page(
    traces: Mapping[str, Mapping[str, Any]], trace_id: str, *, offset: int = 0, limit: int = 50
) -> TracePage:
    _page(offset, limit, MAX_TRACE_LIMIT)
    if (trace := traces.get(trace_id)) is None:
        raise QueryError("trace_not_found", 404)
    operands = trace["operands"]
    page = tuple(operands[offset : offset + limit])
    return TracePage(trace_id, trace["formula"], len(operands), offset, limit, page)


def build_meta(universe: Sequence[Row], *, rv_loaded: bool = True) -> dict[str, Any]:
    facets = {
        f"{key}s": sorted({row[key] for row in universe if row.get(key)})
        for key in ("runState", "runSector")
    }
    return {"totalCount": len(universe), "rvLoaded": rv_loaded, **facets}


def build_issuer_detail(universe: Sequence[Row], issuer_key: str) -> dict[str, Any] | None:
    return next((dict(row) for row in universe if row.get("key") == issuer_key), None)


def _size_currency(tab: TabRead, row: RvRow) -> str | None:
    if unit := tab.headers.get("Size", "Size").strip()[4:].strip(" ()"):
        return "USD" if unit.casefold() == "$mn" else unit.partition(" ")[0]
    cell = row.values.get("Currency")
    return cell.value if cell and isinstance(cell.value, str) else None


def rv_book_instruments(
    book: RvBookRead | None, *, mapping: Mapping[str, tuple[str, str]] | None = None
) -> list[dict[str, Any]]:
    if book is None:
        return []
    measures = {name: name.lower().replace(" ", "_").replace("-", "_") for name in PRICING_HEADERS}
    measures["Quote Date"] = "quoteDate"
    rules = mapping or {}
    return [
        {
            "tab": row.tab,
            "line": row.line,
            "tabKind": tab.tab_kind,
            "taxonomy": asdict(classify_row(row, rules, rv_snapshot_at=stamp, match_state=state)),
            "size_currency": _size_currency(tab, row),
            "rv": {measures.get(name, name): cell.value for name, cell in row.values.items()},
        }
        for tab in book.tabs
        for stamp, state in (_tab_provenance(book, tab),)
        for row in tab.rows
    ]


def _tab_provenance(book: RvBookRead, tab: TabRead) -> tuple[str, MatchState]:
    stamp = (tab.rows_read_at if tab.kept else None) or book.read_at
    return stamp.isoformat(), "stale" if tab.kept else "unique"
