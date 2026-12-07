"""Query an already authorized Coverage universe and retain complete cohort traces."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from operator import ge, gt, le, lt
from typing import Any, TypeGuard

from deploy_workflow.prose_checks import ISO_4217
from deploy_workflow.rv_book import PRICING_HEADERS, RvBookRead, RvRow, TabRead
from deploy_workflow.sector_taxonomy import MatchState, classify_row

from . import analytics as an
from .risk_extractors import _unit as _risk_unit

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
    "tranche.key": "key",
    "issuer.name": "name",
    "run.state": "runState",
    "run.sector": "runSector",
    "run.pathway": "pathway",
    "rating.rank": "ratingRank",
    "rating.bucket": "ratingBucket",
    "rating.outlook_watch": "ratingOutlookWatch",
    "rating.moodys": "ratingMoodys",
    "rating.sp": "ratingSp",
    "rating.fitch": "ratingFitch",
    "trend.direction": "trendDirection",
    "currency": "currency",
    "asset_class": "assetClass",
    "qualitative.text": "qualitativeText",
    "rec.final": "finalRecommendation",
    "rec.credit_score": "creditScore",
    "rec.valuation_score": "valuationScore",
    "clearance.status": "clearanceStatus",
    "posture.status": "postureStatus",
    "maturity": "maturity",
}
_HEADROOM = {"covenant.headroom_x": "x", "covenant.headroom_pct": "%"}
_NUMERIC_PREFIXES = ("cp1.ratio.", "cp2.factor.")
_PREFIXES = (*_NUMERIC_PREFIXES, "taxonomy.", "rv.", "completeness.")
_RV_PRICING = {name: name.lower().replace(" ", "_").replace("-", "_") for name in PRICING_HEADERS}
_RV_NUMERIC = (
    *_RV_PRICING.values(),
    "zSpread",
    "Size",
    "Margin",
    "Coupon",
    "Mid",
    "maturity_year",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "ΔYTD",
)
_RV_SIZE_FIELDS = ("rv.Size", "rv.size")
NUMERIC_FIELDS = {"rating.rank", "rec.credit_score", "rec.valuation_score", *_RV_SIZE_FIELDS} | {
    f"rv.{name}" for name in _RV_NUMERIC
}
NUMERIC_FIELDS.update(_HEADROOM)
_ORDERED = {"gte": ge, "lte": le, "gt": gt, "lt": lt}
_NUMERIC_OPS = {*_ORDERED, "between"}
_EQUALITY_OPS = ("eq", "in")
_MISSING = (None, "", "Unclassified", "NR", "–")
_ALIASES: dict[str, str] = {
    "deskGroup": "desk_group",
    "subGroup": "sub_group",
    "quote_date": "quoteDate",
    "zSpread": "z_spread",
    "net_lev": "net_debt_to_ebitda",
    "gross_lev": "total_debt_to_ebitda",
    "int_cov": "ebitda_to_cash_interest",
    "bloomberg": "Bloomberg",
    "figi": "FIGI",
}
_SIZE_CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "CHF": "CHF"}
_LEV = ("net_debt_to_ebitda", "net_leverage", "net_lev")
_ALERT_UNITS = {
    **dict.fromkeys(("rv.mid_3y_dm", "rv.oas", "rv.z_spread", "rv.zSpread"), "bps"),
    **dict.fromkeys(("rv.mid_ytm", "rv.ytw", "rv.Coupon", "rv.Margin"), "%"),
    **dict.fromkeys(("rv.bid", "rv.ask", "rv.Mid", "rv.Δ1D", "rv.Δ1W", "rv.Δ1M", "rv.ΔYTD"), "pts"),
    **dict.fromkeys(_RV_SIZE_FIELDS, "$m"),
    "rating.rank": "rank",
    **dict.fromkeys(("rec.credit_score", "rec.valuation_score"), "score"),
}


class QueryError(ValueError):
    def __init__(self, code: str, status: int = 400) -> None:
        super().__init__(code)
        self.code, self.status = code, status


def _page(offset: int, limit: int, maximum: int) -> None:
    if not all(type(i) is int and abs(i) <= MAX_SAFE_INT for i in (offset, limit)):
        raise QueryError("unsafe_integer")
    if offset < 0 or not 1 <= limit <= maximum:
        raise QueryError("invalid_page")


def _prefix(field: str) -> str:
    return next((prefix for prefix in _PREFIXES if field.startswith(prefix)), "")


def _allowed(field: object) -> TypeGuard[str]:
    if not isinstance(field, str) or not field or field != field.strip():
        return False
    if field in _HEADROOM:
        return True
    prefix = _prefix(field)
    suffix = field[len(prefix) :]
    return field in _FIELDS or bool(
        prefix and suffix and suffix == suffix.strip() and "." not in suffix
    )


def _is_numeric_field(field: str) -> bool:
    return field in NUMERIC_FIELDS or field.startswith(_NUMERIC_PREFIXES) or legacy_field(field)


def legacy_field(field: str) -> bool:
    return field.startswith("legacy:") or ("/" in field and not _allowed(field))


def _number(value: object) -> Decimal | None:
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if an.finite(number) else None


def _check_leaf(node: Mapping[str, Any], op: str, *, legacy: bool = False) -> None:
    field = node.get("field")
    if not isinstance(field, str) or not (_allowed(field) or legacy and legacy_field(field)):
        raise QueryError("invalid_field")
    if op not in _NUMERIC_OPS and op not in (*_EQUALITY_OPS, "contains_literal", "is_missing"):
        raise QueryError("unknown_operator")
    equality = op in _EQUALITY_OPS
    flags = equality and field.startswith("completeness.")
    numeric = (equality or op in _NUMERIC_OPS) and _is_numeric_field(field)
    for arg in _predicate_args(node, op, legacy=legacy and field.startswith("legacy:")):
        if not (numeric and equality and isinstance(arg, str) and arg in _MISSING):
            _check_bound(arg, flags=flags, numeric=numeric)


def _predicate_args(node: Row, op: str, *, legacy: bool) -> Sequence[object]:
    if op == "in":
        if not isinstance(values := node.get("values"), list):
            raise QueryError("invalid_predicate")
        return values
    if op == "between":
        lo, hi = node.get("min"), node.get("max")
        unit = node.get("unit", "")
        if not isinstance(unit, str) or (lo is hi is None and not (legacy and unit.strip())):
            raise QueryError("invalid_predicate")
        return lo, hi
    if op == "is_missing":
        return ()
    value = node.get("value")
    if "value" not in node or (op in _ORDERED and value is None):
        raise QueryError("invalid_predicate")
    if op == "contains_literal" and not isinstance(value, str):
        raise QueryError("invalid_predicate")
    return (value,)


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


def _field_keys(group: str, key: str) -> tuple[str, ...]:
    keys = (key, _ALIASES.get(key, key))
    return tuple(dict.fromkeys((*keys, *_LEV))) if group == "cp1.ratio" and key in _LEV else keys


def _headroom_values(row: Row, unit: str) -> list[Decimal]:
    tests = (row.get("covenants") or {}).get("tests") or ()
    return [
        headroom
        for test in tests
        if isinstance(test, Mapping)
        and test.get("applies") is True
        and isinstance(raw := test.get("unit"), str)
        and _risk_unit(raw) == (unit, "")
        and (headroom := _number(test.get("headroom"))) is not None
    ]


def _field_record(row: Row, field: str, period: object) -> Any:
    if not _allowed(field):
        return row.get(field) if legacy_field(field) else None
    if unit := _HEADROOM.get(field):
        return min(_headroom_values(row, unit), default=None)
    if prefix := _prefix(field):
        group, key = prefix[:-1], field[len(prefix) :]
    else:
        group, _, key = field.rpartition(".")
    data = row.get("factors" if group == "cp2.factor" else group)
    if group == "cp1.ratio":
        cp1 = row.get("cp1")
        ratios = row.get("ratios") or {}
        if period in ratios:
            data = ratios[period]
        elif not isinstance(cp1, Mapping):
            data = None
        elif period in (None, ""):
            data = cp1.get("ratio")
        else:
            periods = cp1.get("ratios")
            data = periods.get(period) if isinstance(periods, Mapping) else None
    alias = _ALIASES.get(key, key)
    if field in _RV_SIZE_FIELDS:
        key, alias = "Size", "size"
    nested = data.get(key, data.get(alias)) if isinstance(data, Mapping) else None
    if group == "cp1.ratio" and nested is None and key in _LEV and isinstance(data, Mapping):
        nested = next((data[k] for k in _field_keys(group, key) if data.get(k) is not None), None)
    if group == "cp1.ratio" and period not in (None, ""):
        return nested
    return row.get(_FIELDS.get(field, field), nested)


def _field_unit(row: Row, field: str, period: object) -> str | None:
    if unit := _HEADROOM.get(field):
        return unit if _headroom_values(row, unit) else None
    units = row.get("units") or {}
    if field in _RV_SIZE_FIELDS:
        rv = row.get("rv") or {}
        explicit = units.get(field) or units.get("rv.Size") or units.get("rv.size")
        currency = (
            explicit
            or rv.get("size_currency")
            or rv.get("sizeCurrency")
            or row.get("size_currency")
            or row.get("sizeCurrency")
            or row.get("currency")
        )
        return currency if isinstance(currency, str) and currency else None
    record = _field_record(row, field, period)
    if record is None and field.startswith("cp1.ratio.") and period not in (None, ""):
        return None
    prefix, _, suffix = field.rpartition(".")
    names = (f"{prefix}.{k}" for k in _field_keys(prefix, suffix)) if prefix else (field,)
    fb = row.get(f"{field}.unit", row.get("unit"))
    fallback = next((units[k] for k in names if units.get(k) is not None), fb)
    unit = record.get("unit", fallback) if isinstance(record, Mapping) else fallback
    return unit if isinstance(unit, str) and unit else None


def field_unit(row: Row, field: str, period: object = None) -> str | None:
    """Return the unit for a Coverage query field, if available."""
    return _field_unit(row, field, period)


def alert_unit(row: Row, field: str, period: str | None) -> str | None:
    """Unit of a level alert, including implicit units of live Coverage measures."""
    if field in _RV_SIZE_FIELDS:
        row = dict(row, currency=None)  # trading currency alone does not state the size unit
    default = "" if field.startswith("cp2.factor.") else _ALERT_UNITS.get(field)
    return field_unit(row, field, period) or default


def _field(row: Row, field: str, period: object) -> Any:
    if field == "issuer.key":
        return row.get("issuerKey") or row.get("key")
    value = _field_record(row, field, period)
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
    if field in _HEADROOM:
        return _matches_headroom(row, node, _HEADROOM[field])
    numeric = _is_numeric_field(field) and op != "contains_literal"
    value = _field(row, field, period)
    if numeric:
        value = _number(value)
    if (
        op == "between"
        and "unit" in node
        and not _is_missing(value)
        and node["unit"] != _field_unit(row, field, period)
    ):
        return False
    if field == "rating.outlook_watch" and isinstance(value, (list, tuple)):
        return any(_eval_leaf(node, op, item, numeric=False) for item in value or (None,))
    return _eval_leaf(node, op, value, numeric=numeric)


def _matches_headroom(row: Row, node: Row, unit: str) -> bool:
    op = node["op"]
    values = _headroom_values(row, unit)
    if values and op == "between" and node.get("unit", unit) != unit:
        return False
    return any(_eval_leaf(node, op, value, numeric=True) for value in values or (None,))


def _is_missing(value: object) -> bool:
    return value in _MISSING or (isinstance(value, Decimal) and not an.finite(value))


def _eval_leaf(node: Row, op: str, value: Any, *, numeric: bool) -> bool:
    if not numeric and isinstance(value, Decimal) and not an.finite(value):
        return op == "is_missing" or node.get("includeMissing") is True
    if op in _EQUALITY_OPS:
        return _eval_equality(node, op, value, numeric=numeric)
    if op == "is_missing":
        return value in _MISSING
    if value in _MISSING:
        return node.get("includeMissing") is True
    if op == "between":
        lo, hi = node.get("min"), node.get("max")
        above = lo is None or _compare("gte", value, lo)
        return above and (hi is None or _compare("lte", value, hi))
    return _compare(op, value, node.get("value"))


def _eval_equality(node: Row, op: str, value: Any, *, numeric: bool) -> bool:
    bounds = node["values"] if op == "in" else (node["value"],)
    if numeric:
        if value is None and node.get("includeMissing") is True:
            return True
        # Validation ensures only explicit missing sentinels normalize to None.
        return any(value == _number(bound) for bound in bounds)
    if value in _MISSING:
        return node.get("includeMissing") is True or value in bounds
    return any(_compare("eq", value, bound) for bound in bounds)


def _sort_key(value: Any, descending: bool, *, numeric: bool) -> tuple[bool, int, Any]:
    if numeric:
        value = _number(value)
    if type(value) is int or an.finite(value):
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
    rounding: str | None = None
    result: dict[str, Any] | None = None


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
    if len(key) != 5 or key[:2] != period:
        return None
    return key if all(isinstance(k, str) and k.strip() for k in key) else None


def _cohort(rows: Sequence[Row], spec: Row, counts: dict[str, int]) -> an.CohortEvaluation:
    period, metric = spec.get("periodKey"), spec.get("cohortMetric")
    if not isinstance(period, str) or not isinstance(metric, str):
        return None, 0, ()
    parts = tuple(period.split(":"))
    observations = []
    excluded_issuers: set[str] = set()
    for row in rows:
        key = row.get("issuerKey") or row["key"]
        state = {"Unverified": "unverified", "Test preview": "preview"}.get(row.get("runState", ""))
        if state and spec.get("includeUnverified") is not True:
            if key not in excluded_issuers:
                counts[state] += 1
                excluded_issuers.add(key)
            continue
        values = (row.get("ratios") or {}).get(period) or {}
        value, grain = values.get(metric), values.get("cohort_key")
        if isinstance(value, Mapping):
            grain, value = value.get("cohort_key", grain), value.get("value")
        # One observation per issuer: an instrument row carries its issuer's key as `issuerKey`.
        observations.append((key, value, _period_grain(grain, parts)))
    if (requested := spec.get("cohortKey")) is None:
        grains = {key for _, _, key in observations if key}
        keys = {key for _, value, key in observations if key and an.finite(value)} or grains
        requested = keys.pop() if len(keys) == 1 else None
    result = an.evaluate_cohort(observations, cohort_key=_period_grain(requested, parts) or ())
    counts["missing"] = len(result[2])
    return result


def evaluate_query(universe: Sequence[Row], spec: Row, *, unpaged: bool = False) -> QueryResult:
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
        names = {row["key"]: row["name"] for row in rows if row.get("name")}
        operands = tuple(
            {**op, "issuerName": names[op["issuerKey"]]} if op.get("issuerKey") in names else op
            for op in stats.operands
        )
        trace_id = sha256(repr((period, spec.get("cohortMetric"), stats)).encode()).hexdigest()
        traces[trace_id] = {"formula": "Tukey quartiles", "operands": operands}
    rows.sort(key=lambda row: row["key"])
    for item in reversed(spec.get("sort", ())):
        desc, field = item.get("dir") == "desc", item["field"]
        numeric = _is_numeric_field(field)
        rows.sort(
            key=lambda row: _sort_key(_field(row, field, period), desc, numeric=numeric),
            reverse=desc,
        )
    page = spec.get("page", {})
    offset, limit = page.get("offset", 0), page.get("limit", DEFAULT_PAGE_LIMIT)
    selected = tuple(map(dict, rows if unpaged else rows[offset : offset + limit]))
    return QueryResult(selected, len(rows), counts, stats, trace_id, traces, n, excluded)


def get_trace_page(
    traces: Mapping[str, Mapping[str, Any]], trace_id: str, *, offset: int = 0, limit: int = 50
) -> TracePage:
    _page(offset, limit, MAX_TRACE_LIMIT)
    if (trace := traces.get(trace_id)) is None:
        raise QueryError("trace_not_found", 404)
    operands = trace["operands"]
    page = tuple(operands[offset : offset + limit])
    return TracePage(
        trace_id,
        trace["formula"],
        len(operands),
        offset,
        limit,
        page,
        trace.get("rounding"),
        trace.get("result"),
    )


def build_meta(universe: Sequence[Row], *, rv_loaded: bool = True) -> dict[str, Any]:
    facets = ("runState", "runSector", "ratingBucket", "pathway")
    groups = ("l1", "l2", "l3", "subGroup", "deskGroup")
    return {
        "totalCount": len(universe),
        "rvLoaded": rv_loaded,
        **{f"{key}s": _strings(row.get(key) for row in universe) for key in facets},
        "currencies": _strings(row.get("currency") for row in universe),
        "taxonomy": {
            key: _strings(_field(row, f"taxonomy.{key}", None) for row in universe)
            for key in groups
        },
    }


def _strings(values: Iterable[object]) -> list[str]:
    return sorted({v for v in values if isinstance(v, str) and v.strip()})


def build_issuer_detail(universe: Sequence[Row], issuer_key: str) -> dict[str, Any] | None:
    return next((dict(row) for row in universe if row.get("key") == issuer_key), None)


def _size_currency(tab: TabRead, row: RvRow) -> str | None:
    _, _, hint = tab.headers.get("Size", "").strip().partition("(")
    if hint.endswith(")"):
        hint = hint[:-1].strip().upper()
        for prefix, code in _SIZE_CURRENCIES.items():
            if hint.startswith(prefix):
                return code
        tokens = hint.split(maxsplit=1)
        if tokens and tokens[0] in ISO_4217:
            return tokens[0]
    cell = row.values.get("Currency")
    code = cell.value.strip().upper() if cell and isinstance(cell.value, str) else ""
    return code if code in ISO_4217 else None


def rv_book_instruments(
    book: RvBookRead | None, *, mapping: Mapping[str, tuple[str, str]] | None = None
) -> list[dict[str, Any]]:
    if book is None:
        return []
    measures = _RV_PRICING | {"Quote Date": "quoteDate"}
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
