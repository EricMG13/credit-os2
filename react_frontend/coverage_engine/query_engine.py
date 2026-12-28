"""Query an already authorized Coverage universe and retain complete cohort traces."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from hashlib import sha256
from operator import ge, gt, le, lt
from typing import Any, TypeGuard

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.prose_checks import ISO_4217
from deploy_workflow.rv_book import PRICING_HEADERS, RvBookRead, RvRow, TabRead, number_in_bounds
from deploy_workflow.rv_dimensions import finite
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
_ORDERED = {"gte": ge, "lte": le, "gt": gt, "lt": lt}
_NUMERIC_OPS = {*_ORDERED, "between"}
_EQUALITY_OPS = ("eq", "in")
_OUTLOOK_WATCH = "rating.outlook_watch"
_OUTLOOK_NEGATIONS = {"neq": "eq", "not_in": "in"}
_MISSING = (None, "", "Unclassified", "NR", "–")
_SIZE_CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "CHF": "CHF"}
_ALERT_UNITS = {
    "rv.Coupon": "%",
    "rv.Margin": "%",
    **dict.fromkeys(_RV_SIZE_FIELDS, "$m"),
    "rating.rank": "rank",
    **dict.fromkeys(("rec.credit_score", "rec.valuation_score"), "score"),
}


def _shown(value: object) -> str:
    """A value as text for an error's `detail`, at most 120 characters."""
    return str(value)[:120]


class QueryError(ValueError):
    """A refused request: `code` is the whole message; `detail` names the value that caused it."""

    def __init__(self, code: str, status: int = 400, detail: str = "") -> None:
        super().__init__(code)
        self.code, self.status, self.detail = code, status, detail[:120]


def _page(offset: int, limit: int, maximum: int) -> None:
    if not all(type(i) is int and abs(i) <= MAX_SAFE_INT for i in (offset, limit)):
        raise QueryError("unsafe_integer")
    if offset < 0 or not 1 <= limit <= maximum:
        raise QueryError("invalid_page")


def _prefix(field: str) -> str:
    return next((prefix for prefix in _PREFIXES if field.startswith(prefix)), "")


def _allowed(field: object) -> TypeGuard[str]:
    """Whether `field` is well formed: a registered id, `legacy:<text>` or a known group's id.

    Well formed is not registered: `cp1.ratio.nope` passes here and is refused as `unknown_field`.
    """
    if not isinstance(field, str) or not field or field != field.strip():
        return False
    if field.startswith(vocab.LEGACY):
        rest = field.removeprefix(vocab.LEGACY)
        return bool(rest) and rest == rest.strip()
    if prefix := _prefix(field):
        suffix = field[len(prefix) :]
        return bool(suffix) and suffix == suffix.strip() and "." not in suffix
    return _registered(field) is not None


def _registered(field: str) -> vocab.FieldSpec | None:
    try:
        return vocab.resolve(field)
    except vocab.UnknownField:
        return None


def _adhoc(field: str) -> vocab.FieldSpec | None:
    """A row's own enumerated key under a registered group, for `service_projections.delta`.

    Delta compares the keys two rows carry, including ratios the vocabulary does not list. Such a
    spec is never produced for a request: `validate_query_spec` refuses an unregistered id first.
    """
    prefix = _prefix(field)
    if prefix not in ("cp1.ratio.", "cp2.factor.", "rv.") or not _allowed(field):
        return None
    key = field[len(prefix) :]
    group = {"cp1.ratio.": "cp1.ratio", "cp2.factor.": "factors", "rv.": "rv"}[prefix]
    kind = vocab.STRING if prefix == "rv." else vocab.NUMBER
    return vocab.FieldSpec(
        field, kind, row_path=group, row_keys=(key,), periodic=group == "cp1.ratio"
    )


@lru_cache(maxsize=256)
def _string_spec(field: str) -> vocab.FieldSpec | None:
    return _uncached_spec(field)


def _spec_of(field: object) -> vocab.FieldSpec | None:
    return _string_spec(field) if type(field) is str else _uncached_spec(field)


def _uncached_spec(field: object) -> vocab.FieldSpec | None:
    if not _allowed(field):
        return None
    return _registered(field) or _adhoc(field)


def _is_numeric_field(field: str) -> bool:
    spec = _spec_of(field)
    return spec is not None and spec.kind in (vocab.NUMBER, vocab.INTEGER)


def legacy_field(field: str) -> bool:
    """Whether a stored screen takes this field from the legacy Coverage reply."""
    return field.startswith(vocab.LEGACY) or ("/" in field and not _allowed(field))


def _number(value: object) -> Decimal | None:
    if type(value) is Decimal:
        return value if number_in_bounds(value) else None
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        return None
    try:
        number = Decimal(value)
    except InvalidOperation:
        return None
    return number if finite(number) else None


@dataclass
class _Scope:
    """What validation needs to know about the request, and what it learned from its leaves."""

    instruments: bool
    tranche_bound: str = ""  # the first filter field read from one tranche, if any


def _resolved(field: object, scope: _Scope, malformed: str) -> vocab.FieldSpec:
    """The registered spec for a well-formed id usable in the request's mode, else a 400."""
    if not _allowed(field):
        raise QueryError(malformed, detail=_shown(field))
    if (spec := _registered(field)) is None:
        raise QueryError("unknown_field", detail=field)
    if not scope.instruments and "issuers" not in spec.modes:
        raise QueryError("field_requires_instruments_mode", detail=field)
    return spec


def _check_leaf(
    node: Mapping[str, Any], op: str, scope: _Scope, *, legacy: bool = False
) -> dict[str, Any]:
    field = node.get("field")
    if field == _OUTLOOK_WATCH:
        op = _OUTLOOK_NEGATIONS.get(op, op)
    if op not in _NUMERIC_OPS and op not in (*_EQUALITY_OPS, "contains_literal", "is_missing"):
        raise QueryError("unknown_operator", detail=op)
    if legacy and isinstance(field, str) and legacy_field(field):
        field_id, is_numeric = field, True
        unit_only = field.startswith(vocab.LEGACY)
    else:
        spec = _resolved(field, scope, "invalid_field")
        if spec.tranche_bound and not scope.tranche_bound:
            scope.tranche_bound = spec.id
        field_id, is_numeric = spec.id, spec.kind in (vocab.NUMBER, vocab.INTEGER)
        unit_only = False
    equality = op in _EQUALITY_OPS
    flags = equality and field_id.startswith("completeness.")
    numeric = (equality or op in _NUMERIC_OPS) and is_numeric
    for arg in _predicate_args(node, op, unit_only=unit_only):
        if not (numeric and equality and isinstance(arg, str) and arg in _MISSING):
            _check_bound(arg, flags=flags, numeric=numeric)
    return {**node, "field": field_id}


def _predicate_args(node: Row, op: str, *, unit_only: bool) -> Sequence[object]:
    if op == "in":
        if not isinstance(values := node.get("values"), list):
            raise QueryError("invalid_predicate")
        return values
    if op == "between":
        lo, hi = node.get("min"), node.get("max")
        unit = node.get("unit", "")
        if not isinstance(unit, str) or (lo is hi is None and not (unit_only and unit.strip())):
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
    elif not isinstance(arg, (type(None), str, int)) and not finite(arg):
        raise QueryError("invalid_predicate")


def _check_filter(
    node: object, depth: int, remaining: int, scope: _Scope
) -> tuple[dict[str, Any], int]:
    """The validated node with canonical field ids, and how many predicates are still allowed."""
    if depth > MAX_AST_DEPTH:
        raise QueryError("ast_depth_exceeded")
    if not isinstance(node, Mapping) or not isinstance(op := node.get("op"), str):
        raise QueryError("invalid_filter")
    if op in ("not", "and", "or"):
        children = (node.get("child"),) if op == "not" else node.get("children")
        if depth == 1 and op == "and" and isinstance(children, (list, tuple)) and not children:
            return {"op": "and", "children": []}, remaining  # an unfiltered screen: match all
        if (
            not isinstance(children, (list, tuple))
            or not children
            or not all(isinstance(child, Mapping) for child in children)
        ):
            raise QueryError("invalid_filter", detail=op)
        checked = []
        for child in children:
            done, remaining = _check_filter(child, depth + 1, remaining, scope)
            checked.append(done)
        # Only the keys the operator owns survive, so no key can carry an unchecked field.
        return {"op": op, **({"child": checked[0]} if op == "not" else {"children": checked})}, (
            remaining
        )
    if remaining == 0:
        raise QueryError("predicate_limit_exceeded")
    return _check_leaf(node, op, scope), remaining - 1


def _first_bad_sort(sort: object) -> str:
    if not isinstance(sort, (list, tuple)):
        return _shown(sort)
    for entry in sort:
        if not isinstance(entry, Mapping):
            return _shown(entry)
        if not _allowed(entry.get("field")):
            return _shown(entry.get("field"))
        if entry.get("dir") not in ("asc", "desc"):
            return _shown(entry.get("dir"))
    return ""


def _check_sort(sort: object, scope: _Scope) -> list[dict[str, Any]]:
    if not isinstance(sort, (list, tuple)) or not all(
        isinstance(s, Mapping) and _allowed(s.get("field")) and s.get("dir") in ("asc", "desc")
        for s in sort
    ):
        raise QueryError("invalid_sort", detail=_first_bad_sort(sort))
    return [{**s, "field": _resolved(s["field"], scope, "invalid_sort").id} for s in sort]


def _check_period(period: object) -> str | None:
    """An engine key for a non-empty period of either grammar; empty means latest."""
    if not isinstance(period, (str, type(None))):
        raise QueryError("invalid_period")
    if not period:
        return period
    try:
        return vocab.period_key(period)
    except vocab.UnknownPeriod:
        raise QueryError("unknown_period", detail=period) from None


_STATEMENT_METRICS = {
    "revenue": "revenue",
    "ebitda": "ebitda",
    "fcf": "fcf",
    "free_cash_flow": "fcf",
}


def _check_metric(metric: object) -> object:
    """The canonical ratio id for a cohort metric in any spelling; None and "" are absent."""
    if metric is None or metric == "":
        return metric
    if not isinstance(metric, str):
        raise QueryError("unknown_field", detail=_shown(metric))
    if field := _STATEMENT_METRICS.get(metric.removeprefix("cp1.ratio.")):
        return f"cp1.ratio.{field}"
    try:
        return vocab.resolve_metric(metric).id
    except vocab.UnknownField:
        raise QueryError("unknown_field", detail=_shown(metric)) from None


def _check_refusals(spec: Mapping[str, Any], scope: _Scope) -> None:
    """The two settings that are named but not yet ruled or built (spec 3.4)."""
    if spec.get("trend") is not None:
        raise QueryError("trend_not_supported", detail="trend")
    if (match := spec.get("instrumentMatchMode")) is not None:
        if match not in ("same_tranche", "any_tranche"):
            raise QueryError("invalid_spec", detail=_shown(match))
        if scope.tranche_bound and not scope.instruments:
            raise QueryError("instrument_match_mode_unruled", detail=scope.tranche_bound)


def validate_query_spec(spec: Mapping[str, Any]) -> dict[str, Any]:
    """The spec as a new dict with canonical field ids, engine period key and cohort metric."""
    if not isinstance(spec, Mapping):
        raise QueryError("invalid_spec", detail=type(spec).__name__)
    if not isinstance(search := spec.get("search", ""), str) or len(search) > MAX_SEARCH_LEN:
        raise QueryError("search_too_long")
    scope = _Scope(instruments=spec.get("mode") == "instruments")
    out = dict(spec)
    if (node := spec.get("filter")) is not None:
        out["filter"], _ = _check_filter(node, 1, MAX_PREDICATES, scope)
    if "sort" in spec:
        out["sort"] = _check_sort(spec["sort"], scope)
    if not isinstance(page := spec.get("page", {}), Mapping):
        raise QueryError("invalid_page")
    _page(page.get("offset", 0), page.get("limit", DEFAULT_PAGE_LIMIT), MAX_PAGE_LIMIT)
    if "periodKey" in spec:
        out["periodKey"] = _check_period(spec["periodKey"])
    if "cohortMetric" in spec:
        out["cohortMetric"] = _check_metric(spec["cohortMetric"])
    _check_refusals(spec, scope)
    return out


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


def _node_fields(node: Mapping[str, Any]) -> Iterator[str]:
    op = node["op"]
    if op == "not":
        yield from _node_fields(node["child"])
    elif op in ("and", "or"):
        for child in node["children"]:
            yield from _node_fields(child)
    else:
        yield node["field"]


def spec_fields(spec: Mapping[str, Any]) -> list[str]:
    """The field ids a validated spec names in its filter leaves and sort, in order."""
    found = list(_node_fields(spec["filter"])) if spec.get("filter") is not None else []
    found.extend(item["field"] for item in spec.get("sort", ()))
    return found


def _field_record(row: Row, field: str, period: object, *, instruments: bool = False) -> Any:
    if unit := _HEADROOM.get(field):
        return min(_headroom_values(row, unit), default=None)
    if (spec := _spec_of(field)) is None:
        return None
    return vocab.row_record(row, spec, period, instruments=instruments)


def _unit_names(field: str, spec: vocab.FieldSpec | None) -> tuple[str, ...]:
    """The ids a row's `units` map may state a unit under: as asked, canonical, aliases, keys."""
    if spec is None:
        return (field,)
    group = spec.id.rpartition(".")[0]
    return (field, spec.id, *spec.aliases, *(f"{group}.{key}" for key in spec.row_keys))


def _field_unit(row: Row, field: str, period: object) -> str | None:
    if unit := _HEADROOM.get(field):
        return unit if _headroom_values(row, unit) else None
    spec = _spec_of(field)
    if spec is not None and spec.id == "rv.Size":
        units = row.get("units") or {}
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
    if record is None and spec is not None and spec.periodic and period not in (None, ""):
        return None
    return _record_unit(row, field, spec, record)


def _record_unit(row: Row, field: str, spec: vocab.FieldSpec | None, record: Any) -> str | None:
    units = row.get("units") or {}
    stated = next(
        (units[name] for name in _unit_names(field, spec) if units.get(name) is not None), None
    )
    fallback = stated if stated is not None else row.get(f"{field}.unit", row.get("unit"))
    unit = record.get("unit", fallback) if isinstance(record, Mapping) else fallback
    if not (isinstance(unit, str) and unit) and spec is not None and spec.row_path == "rv":
        unit = spec.unit  # the registry's unit stands in for a market figure that states none
    return unit if isinstance(unit, str) and unit else None


def field_unit(row: Row, field: str, period: object = None) -> str | None:
    """Return the unit for a Coverage query field, if available."""
    return _field_unit(row, field, period)


def alert_unit(row: Row, field: str, period: str | None) -> str | None:
    """Unit for a level alert, including the level's implicit units."""
    if field in _RV_SIZE_FIELDS:
        row = dict(row, currency=None)  # trading currency alone does not state the size unit
    default = "" if field.startswith("cp2.factor.") else _ALERT_UNITS.get(field)
    return field_unit(row, field, period) or default


def _field(row: Row, field: str, period: object, instruments: bool = False) -> Any:
    value = _field_record(row, field, period, instruments=instruments)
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


def _matches(
    row: Row,
    node: Mapping[str, Any],
    period: object,
    instruments: bool,
    *,
    legacy_cells: Row | None = None,
) -> bool:
    op = node["op"]
    if op in ("and", "or"):
        matches = (
            _matches(row, child, period, instruments, legacy_cells=legacy_cells)
            for child in node["children"]
        )
        return all(matches) if op == "and" else any(matches)
    if op == "not":
        return not _matches(row, node["child"], period, instruments, legacy_cells=legacy_cells)
    field = node["field"]
    if field in _HEADROOM:
        return _matches_headroom(row, node, _HEADROOM[field])
    cell = legacy_cells.get(field, {}) if legacy_cells is not None and legacy_field(field) else None
    numeric = op != "contains_literal" and (cell is not None or _is_numeric_field(field))
    value = cell.get("value") if cell is not None else _field(row, field, period, instruments)
    if numeric:
        value = _number(value)
    if (
        op == "between"
        and "unit" in node
        and not _is_missing(value)
        and node["unit"]
        != (cell.get("unit") if cell is not None else _field_unit(row, field, period))
    ):
        return False
    if field == _OUTLOOK_WATCH:
        marks = value if isinstance(value, (list, tuple)) else (value,)
        positive = _OUTLOOK_NEGATIONS.get(op, op)
        matched = any(
            _eval_leaf(node, positive, mark, numeric=numeric) for mark in marks or (None,)
        )
        return not matched if op in _OUTLOOK_NEGATIONS else matched
    return _eval_leaf(node, op, value, numeric=numeric)


def _matches_headroom(row: Row, node: Row, unit: str) -> bool:
    if node.get("unit", unit) != unit:
        return False
    op = node["op"]
    values = _headroom_values(row, unit)
    return any(_eval_leaf(node, op, value, numeric=True) for value in values or (None,))


def _is_missing(value: object) -> bool:
    return value in _MISSING or (isinstance(value, Decimal) and not finite(value))


def _eval_leaf(node: Row, op: str, value: Any, *, numeric: bool) -> bool:
    if not numeric and isinstance(value, Decimal) and not finite(value):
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
    if type(value) is int or finite(value):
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
    if not isinstance(period, str) or not isinstance(metric, str) or not metric:
        return None, 0, ()
    parts = tuple(period.split(":"))
    statement = _STATEMENT_METRICS.get(metric.removeprefix("cp1.ratio."))
    metric_keys = (statement,) if statement else vocab.resolve_metric(metric).row_keys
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
        ratios = row.get("ratios")
        values = (ratios.get(period) if isinstance(ratios, Mapping) else None) or {}
        value = next((values[key] for key in metric_keys if key in values), None)
        grain = values.get("cohort_key")
        if isinstance(value, Mapping):
            grain, value = value.get("cohort_key", grain), value.get("value")
        # One observation per issuer: an instrument row carries its issuer's key as `issuerKey`.
        observations.append((key, value, _period_grain(grain, parts)))
    if (requested := spec.get("cohortKey")) is None:
        grains = {key for _, _, key in observations if key}
        keys = {key for _, value, key in observations if key and finite(value)} or grains
        requested = keys.pop() if len(keys) == 1 else None
    result = an.evaluate_cohort(observations, cohort_key=_period_grain(requested, parts) or ())
    counts["missing"] = len(result[2])
    return result


def evaluate_query(universe: Iterable[Row], spec: Row, *, unpaged: bool = False) -> QueryResult:
    spec = validate_query_spec(spec)
    node, period = spec.get("filter"), spec.get("periodKey")
    instruments = spec.get("mode") == "instruments"
    terms = spec.get("search", "").casefold().split()
    rows = []
    for row in universe:
        fields = (row.get(k) or "" for k in ("qualitativeText", "name"))
        text = "\n".join(fields).casefold() if terms else ""
        if (node is None or _matches(row, node, period, instruments)) and all(
            t in text for t in terms
        ):
            rows.append(row)
    counts = {"unverified": 0, "preview": 0, "missing": 0}
    stats, n, excluded = _cohort(rows, spec, counts)
    trace_id, traces = None, {}
    if stats:
        names = {row.get("issuerKey") or row["key"]: row["name"] for row in rows if row.get("name")}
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
            key=lambda row: _sort_key(
                _field(row, field, period, instruments), desc, numeric=numeric
            ),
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
