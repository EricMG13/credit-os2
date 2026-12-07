"""Project authorized Coverage rows and retain the arithmetic behind the display."""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isfinite
from typing import Any

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.http_base import check_deadline

from . import analytics, statements
from . import query_engine as qe
from .authz import AuthzDenied, CoverageAuthorizer, Principal
from .profiles import _proposal_fields
from .query_engine import Row
from .snapshot_store import SnapshotEntry

_IDENTIFIERS = {"bloomberg", "figi"}
_REC_MAPS = ("recommendations", "recByReference")
_REFERENCE = {"referenceScope", "referenceKey", "referenceContentSha256", "referenceAsOf"}
_PROPOSAL = (_proposal_fields().keys() - {"creditScore"}) | _REFERENCE | {"status", "statusReason"}
_HIDDEN = _PROPOSAL | set(_REC_MAPS) | {"rec", "_recommendationLevelBp", "_representativeTranche"}
_LEGS = ("instruments", "tranches")
_MARKET = {name.lower() for name in qe._RV_NUMERIC} | {"z_spread"}

type PortfolioKey = tuple[str, str, str]
type Points = Mapping[tuple[str, str], Mapping[str, Decimal | None]]


def json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value) if value.is_finite() else None
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_safe(item) for item in value]
    return value


def strings(value: object, key: str) -> Sequence[str]:
    scalar = isinstance(value, (str, bytes, bytearray, Mapping))
    if not scalar and isinstance(value, Sequence) and all(isinstance(v, str) for v in value):
        return value
    raise qe.QueryError(f"invalid {key}")


def _identity(spec: Row, kind: str) -> PortfolioKey:
    key = spec.get("watchlistId" if kind == "watchlist" else "key")
    folder = spec.get("runFolder") if kind == "run" else ""
    if (
        kind not in ("standing", "run", "watchlist")
        or not isinstance(key, str)
        or not key
        or not isinstance(folder, str)
        or kind == "run"
        and not folder
    ):
        raise ValueError("invalid reference identity")
    return kind, folder, key


def _mapping(value: object) -> Mapping[Any, Any]:
    return value if isinstance(value, Mapping) else {}


def _reference(container: object, identity: PortfolioKey) -> Any:
    values = _mapping(container)
    kind, folder, key = identity
    group = _mapping(values.get(kind))
    if folder:
        group = _mapping(group.get(folder))
    if identity in values or key in group:
        return values.get(identity, group.get(key))
    flat = f"run:{folder}:{key}" if folder else f"{kind}:{key}"
    if flat in values and (not folder or ":" not in folder + key):
        return values[flat]
    if kind == "standing" and ":" not in key and key != "standing":
        namespaces = (
            k[0] if isinstance(k, tuple) and k else str(k).partition(":")[0] for k in values
        )
        return None if {"run", "watchlist"}.intersection(namespaces) else values.get(key)
    return None


def portfolio_rows(rows: Iterable[Row], entry: SnapshotEntry, scope: Row) -> Iterator[Row]:
    identity = _identity(scope, scope["portfolioScope"])
    holdings = _reference(entry.payload.get("portfolioMembers"), identity)
    if holdings is not None:
        members = set(holdings)
        return (row for row in rows if row["key"] in members)
    return (row for row in rows if _in_portfolio(row.get("portfolios") or (), identity))


def _in_portfolio(items: Sequence[Any], identity: PortfolioKey) -> bool:
    structured = (
        _identity(item, item.get("portfolioScope", item.get("scope")))
        for item in items
        if isinstance(item, Mapping)
    )
    kind, _, key = identity
    return identity in structured or (kind == "standing" and ":" not in key and key in items)


def sector_matches(row: Row, scope: Row) -> bool:
    values = strings(
        scope.get("values", (scope.get("value", scope.get("sector")),)), "sector scope"
    )
    taxonomy = _mapping(row.get("taxonomy"))
    sectors = (row.get("runSector"), *(taxonomy.get(k) for k in ("l1", "l2", "desk_group")))
    return any(sector in values for sector in sectors)


def recommended(row: Row, ref: Row, instruments: bool = False) -> dict[str, Any]:
    projected = {k: v for k, v in row.items() if k not in _HIDDEN and not k.startswith("rec.")}
    if ref["kind"] != "none":
        identity = _identity(ref, ref["kind"])
        for name in _REC_MAPS:
            if isinstance(proposal := _reference(row.get(name), identity), Mapping):
                projected.update(
                    {k: v for k, v in proposal.items() if k in _PROPOSAL or k == "creditScore"}
                )
                break
    for key in _LEGS:
        if isinstance(legs := projected.get(key), (list, tuple)):
            projected[key] = []
            for leg in legs:
                if instruments:
                    check_deadline()
                projected[key].append(
                    recommended(leg, ref, instruments) if isinstance(leg, Mapping) else leg
                )
    if not instruments and isinstance(rv := projected.get("rv"), Mapping):
        projected["rv"] = {k: v for k, v in rv.items() if issuer_field(k)}
    return projected if instruments else {k: v for k, v in projected.items() if issuer_field(k)}


def instrument_mode(payload: Row) -> bool:
    mode: object = payload.get("mode", "issuers")
    if mode not in ("issuers", "instruments"):
        raise qe.QueryError("invalid mode")
    return mode == "instruments"


def issuer_field(key: str) -> bool:
    return key.casefold().removeprefix("rv.") not in _IDENTIFIERS


def project_rows(rows: Iterable[Row], ref: Row, instruments: bool) -> Iterator[Row]:
    for source in rows:
        row = recommended(source, ref, instruments)
        legs = next((row[k] or () for k in _LEGS if k in row), None)
        if not instruments:
            yield row
        elif legs is None:
            # No legs: the issuer's own row, so its key is the issuer's (row_record stays strict).
            yield {"issuerKey": row["key"]} | row
        else:
            market = _MARKET | {"rv", "size_currency", "sizecurrency", "quote_date", "quotedate"}
            market |= {"tranchekey", "tab", "line", "tabkind", *_IDENTIFIERS, *_LEGS}
            parent = {
                k: v
                for k, v in row.items()
                if not k.lower().startswith("rv.") and k.lower() not in market
            }
            for idx, leg in enumerate(legs):
                kid = leg.get("key") or leg.get("trancheKey") or leg.get("id")
                yield dict(parent | leg, issuerKey=row["key"], key=kid or f"{row['key']}:{idx}")


def _listed(row: Row, items: set[str]) -> bool:
    fields = ("key", "trancheKey", "figi", "FIGI", "bloomberg", "Bloomberg")
    values = (*map(row.get, fields), *map(_mapping(row.get("rv")).get, fields))
    return any(v in items for v in values if isinstance(v, str))


def watchlist_rows(rows: Iterable[Row], watchlist: Row) -> Iterator[Row]:
    items = set(watchlist["items"])
    if watchlist["kind"] != "instruments":
        yield from (row for row in rows if row["key"] in items)
        return
    for row in rows:
        legs = [k for k in _LEGS if k in row]
        if not legs:
            if _listed(row, items):
                yield row
        elif row.get("key") in items:
            yield row
        else:
            # The parent's own identifiers are its representative tranche's, copied up: only a
            # tranche's own identifiers list it, so a listed FIGI gives that tranche alone.
            nested = {k: [leg for leg in row[k] or () if _listed(leg, items)] for k in legs}
            if any(nested.values()):
                yield dict(row, **nested)


_PERIOD_KEY = re.compile(r"([A-Z0-9]+):(\d{4})-Q([1-4])")
# Months a period of each kind spans, so the longer period of one end quarter can be preferred.
_DURATION = {"FQ": 3, "Q": 3, "H": 6, "9M": 9, "LTM": 12, "FY": 12}


def _months(period: str) -> int:
    found = _PERIOD_KEY.fullmatch(period)
    return _DURATION.get(found[1], 0) if found else 0


def chronological(period: str) -> tuple[int, int, str]:
    """Oldest end quarter first; within one end quarter, the longer duration first."""
    found = _PERIOD_KEY.fullmatch(period)
    if not found:
        return 0, 0, period
    return int(found[2]) * 4 + int(found[3]), -_months(period), found[1]


def default_periods(observed: Iterable[str]) -> list[str]:
    """Every observed period in chronological order, ratio series mixing FY and FQ (spec 2.1).

    Each key keeps its kind, and cohort statistics stay within a kind and end quarter. Keys that
    state no kind and end quarter keep their given order and cannot share an axis with keys that
    do."""
    unique = list(dict.fromkeys(observed))
    unparsed = [p for p in unique if _PERIOD_KEY.fullmatch(p) is None]
    if unparsed and len(unparsed) < len(unique):
        raise qe.QueryError("series: period keys without a kind and end quarter cannot be ordered")
    return unique if unparsed else sorted(unique, key=chronological)


def metric_spec(metric: str) -> vocab.FieldSpec:
    """The CP-1 ratio a series metric names, in any spelling; else `unknown_field` naming it."""
    try:
        return vocab.resolve_metric(metric)
    except vocab.UnknownField:
        raise qe.QueryError("unknown_field", detail=metric) from None


def series_points(row: Row, metric: str) -> dict[str, Decimal | None]:
    """The points of one ratio, found under the name asked for or any row key of its metric."""
    spec = metric_spec(metric)
    series = _mapping(_mapping(row.get("cp1")).get("series") or row.get("series"))
    short = spec.id.removeprefix("cp1.ratio.")
    names = (metric, metric.removeprefix("cp1.ratio."), short, *spec.row_keys)
    points = next((series[name] for name in names if name in series), ())
    return {point["period"]: qe._number(point.get("value")) for point in points}


def transform(
    points: Points, periods: Sequence[str], payload: Row, trace: Callable[[Row], str]
) -> dict[str, Any]:
    requested = payload.get("transform", "raw")
    mode: analytics.SeriesMode = "indexed" if requested == "indexed_100" else requested
    anchor = payload.get("anchorPeriod") or None  # "" is absent, as series() already treats it
    index = next((i for i, p in enumerate(periods) if p == anchor), -1)
    raw = {str(i): [line.get(p) for p in periods] for i, line in enumerate(points.values())}
    result = analytics.transform_series(
        raw,
        mode=mode,
        anchor_index=index if anchor is not None else None,
        clip_p5_p95=payload.get("clip") is True,
    )
    selected = result.anchor_index
    anchor = periods[selected] if selected is not None and 0 <= selected < len(periods) else None
    lines = []
    for i, (entity, metric) in enumerate(points):
        name = str(i)
        plotted = result.series.get(name, [None] * len(periods))
        display = (result.clipped_series or {}).get(name, plotted)
        note = result.excluded.get(name)
        line: dict[str, Any] = {"entity": entity, "metric": metric, "rawValues": raw[name]}
        line.update(note=note, displayValues=display, excludedFromTransform=note is not None)
        line["transformedValues"] = plotted
        if fractions := result.exact_fractions.get(name):
            line["transformedValues"] = [_rounded_fraction(f) if f else None for f in fractions]
            operands = [dict(f, period=p) for p, f in zip(periods, fractions, strict=True) if f]
            record = {"formula": mode, "entity": entity, "metric": metric, "operands": operands}
            line.update(exactFractions=fractions, traceId=trace(record))
        lines.append(line)
    return {"periods": periods, "anchorPeriod": anchor, "series": lines}


def _rounded_fraction(parts: analytics.FractionTrace) -> str:
    exact = Fraction(int(parts["exactNumerator"]), int(parts["exactDenominator"]))
    return str(analytics._rounded(exact))


def _metric_fields(row: Row, period: str | None) -> dict[str, tuple[str, str]]:
    """Each comparable field the row carries: matching id -> (result key, field as spelt).

    The row's own keys are enumerated, so a ratio the vocabulary does not list is still compared.
    Rows are matched on the registry id, so `rv.zSpread` and `rv.z_spread` are one field. A
    cp1 ratio keeps the row's own spelling as its result key (`cp1.ratio.net_leverage`)."""
    cp1 = _mapping(row.get("cp1"))
    dated = _mapping(cp1.get("ratios")).get(period) if period else cp1.get("ratio")
    cells = _mapping(_mapping(row.get("ratios")).get(period, dated))
    fields = set(row) | {f"rv.{k}" for k in _mapping(row.get("rv"))}
    fields.update(f"cp1.ratio.{key}" for key in cells)
    result = {"rating.rank": ("rating.rank", "rating.rank")}
    for field in sorted(fields, reverse=True):
        if qe._is_numeric_field(field) or field.startswith("rv.") and issuer_field(field):
            spec = qe._spec_of(field)
            matching = spec.id if spec is not None else field
            shown = field if spec is not None and spec.row_path == "cp1.ratio" else matching
            result.setdefault(matching, (shown, field))
    return result


def _currency(row: Row, field: str, record: Any, unit: str) -> str:
    if field in qe._RV_SIZE_FIELDS:
        return unit.upper()
    rv = _mapping(row.get("rv")) if field.startswith("rv.") else {}
    rec_ccy = _mapping(record).get("Currency") or _mapping(record).get("currency")
    raw = rec_ccy or rv.get("Currency") or rv.get("currency") or row.get("currency")
    return raw.strip().upper() if isinstance(raw, str) else ""


def _measure(row: Row, field: str, period: str | None) -> tuple[str, str, str] | None:
    source = dict(row, units={}) if field in qe._RV_SIZE_FIELDS else row
    unit = (qe.field_unit(source, field, period) or "").strip()
    if not unit:
        return None if field.startswith(("cp1.", "rv.")) else ("", "", "")
    stated = _currency(row, field, qe._field_record(row, field, period), unit)
    if field in qe._RV_SIZE_FIELDS:
        units = _mapping(row.get("units"))
        extra = units.get(field) or units.get("rv.Size") or units.get("rv.size")
        if isinstance(extra, str) and extra.strip():
            unit = extra.strip()
    if not field.startswith("rv.") and (kind0 := statements._unit(unit, "")[0]) in (
        "percent",
        "multiple",
    ):
        return (kind0, "", "")
    kind, code, scale = statements._unit(unit, stated)
    if kind == "incompatible":
        return None
    if kind != "money" and not field.startswith(("cp1.", "rv.")):
        return (kind, "", "")
    return (kind, code, scale or "") if code is not None else None


# Tie-break between kinds of equal duration at one end quarter: LTM over FY, then the shorter kinds.
_KIND_PREFERENCE = {"LTM": 3, "FY": 2, "9M": 1, "H": 1, "Q": 0, "FQ": 0}


def _delta_rank(period: str) -> tuple[int, int, int]:
    found = _PERIOD_KEY.fullmatch(period)
    kind = _KIND_PREFERENCE.get(found[1], 0) if found else 0
    return chronological(period)[0], _months(period), kind


def delta_period(row: Row, benchmark: Row, period: str | None) -> tuple[str | None, str | None]:
    """The period a delta compares and, when none is common, the reason there is no delta.

    A named period is used as given. Otherwise the latest period key (kind and end quarter) both
    issuers carry, never each issuer's own latest period of whatever kind. One end quarter shared
    by several kinds takes the longer duration, and at equal duration the kind order is fixed:
    LTM over FY over H over FQ (never the set's iteration order)."""
    if period:
        return period, None
    own, other = (
        {k for k, v in _mapping(r.get("ratios")).items() if isinstance(v, Mapping)}
        for r in (row, benchmark)
    )
    if not own or not other:
        return None, None
    if common := own & other:
        return max(common, key=_delta_rank), None
    return None, "No common period of the same kind and end quarter."


def delta(row: Row, benchmark: Row, period: str | None) -> dict[str, Decimal]:
    deltas = {}
    row, benchmark = (
        dict(r, ratios=_mapping(r.get("ratios")), rv=_mapping(r.get("rv")))
        for r in (row, benchmark)
    )
    period, gap = delta_period(row, benchmark, period)
    fields, bench_fields = _metric_fields(row, period), _metric_fields(benchmark, period)
    if gap:
        fields, bench_fields = (
            {k: v for k, v in f.items() if not k.startswith("cp1.ratio.")}
            for f in (fields, bench_fields)
        )
    for matching in fields.keys() & bench_fields.keys():
        shown, own = fields[matching]
        other = bench_fields[matching][1]
        value = qe._number(qe._field(row, own, period))
        base = qe._number(qe._field(benchmark, other, period))
        if value is None or base is None:
            continue
        measure = _measure(row, own, period)
        if measure is None or measure != _measure(benchmark, other, period):
            continue
        with localcontext() as ctx:
            scale = min(value.as_tuple().exponent, base.as_tuple().exponent)
            ctx.prec = max(1, max(value.adjusted(), base.adjusted()) - int(scale) + 2)
            deltas[shown] = value - base
    return deltas


def metadata(payload: Row, principal: Principal, auth: CoverageAuthorizer) -> dict[str, Any]:
    portfolios, refs = [], []
    for item in payload.get("portfolios", ()):
        scope = item.get("portfolioScope", item.get("scope"))
        with suppress(AuthzDenied):
            auth.authorize_scope(principal, dict(item, kind="portfolio", portfolioScope=scope))
            portfolios.append(item)
    for item in payload.get("recReferences", ()):
        with suppress(AuthzDenied):
            auth.authorize_recommendation_reference(principal, item)
            refs.append(item)
    return {"portfolios": portfolios, "recReferences": refs}


def csv_cell(row: Row, field: str, period: str | None) -> Any:
    value = qe._field(row, field, period)
    if field == "rec.final" and value is not None and row.get("status") == "proposed":
        return f"{value} (Proposed)"
    if value is not None or issuer_field(field):
        return value
    # An identifier a projected tranche carries on the leg itself, under any key the field reads.
    spec = qe._spec_of(field)
    keys = spec.row_keys if spec is not None else (field[3:],)
    return next((row[key] for key in keys if key in row), None)


def _available(spec: vocab.FieldSpec, rows: Sequence[Row]) -> bool:
    return spec.supply == vocab.LIVE or (
        spec.supply.startswith("gated:")
        and any(vocab.row_record(row, spec, None) is not None for row in rows)
    )


def unavailable_fields(rows: Sequence[Row] = ()) -> list[dict[str, str]]:
    """The fields unavailable before the caller selects a recommendation reference."""
    return [
        {"id": spec.id, "reason": spec.supply}
        for spec in vocab.fields()
        if not _available(spec, rows)
    ]


def require_supplied(fields: Iterable[str], rows: Sequence[Row] = ()) -> None:
    """Refuse fields missing from the authorized projection, naming the field and its gate."""
    for field in dict.fromkeys(fields):
        spec = vocab.resolve(field)
        if not _available(spec, rows):
            raise qe.QueryError("field_not_available", detail=f"{spec.id}: {spec.supply}")


def series_period(text: str, carried: set[str]) -> str:
    """A requested series period as the engine key; text in neither grammar must be carried."""
    try:
        return vocab.period_key(text)
    except vocab.UnknownPeriod:
        if text in carried:
            return text
        raise qe.QueryError("unknown_period", detail=text) from None
