"""Project authorized Coverage rows and retain the arithmetic behind the display."""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isfinite
from statistics import median
from typing import Any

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
_HIDDEN = _PROPOSAL | set(_REC_MAPS) | {"rec"}
_REVERSE_ALIASES: dict[str, str] = {
    **{alias: key for key, alias in qe._ALIASES.items()},
    "net_leverage": "net_lev",
    "free_cash_flow": "fcf",
}
_LEGS = ("instruments", "tranches")
_MARKET = {name.lower() for name in qe._RV_NUMERIC} | {"z_spread"}
_RV_UNITS = {"rv.mid_3y_dm": "bps", "rv.Δ1M": "pts"}

type PortfolioKey = tuple[str, str, str]
type SeriesCells = Mapping[tuple[str, str], Mapping[str, Row]]


def json_safe(value: Any) -> Any:
    if type(value) in (str, int, bool) or value is None:
        return value
    if isinstance(value, Decimal):
        return str(value) if value.is_finite() else None
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, date):
        return value.isoformat()
    if type(value) is dict or (type(value) not in (list, tuple) and isinstance(value, Mapping)):
        return {key: json_safe(item) for key, item in value.items()}
    return [json_safe(item) for item in value] if isinstance(value, (tuple, list)) else value


def strings(value: object, key: str) -> Sequence[str]:
    scalar = isinstance(value, (str, bytes, bytearray, Mapping))
    if not scalar and isinstance(value, Sequence) and all(isinstance(v, str) for v in value):
        return value
    raise ValueError(f"invalid {key}")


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


def _outlook(row: Row) -> str | None:
    marks = {mark.strip().capitalize() for mark in row.get("ratingOutlookWatch") or ()}
    watches = {mark for mark in marks if mark == "Watch" or mark.startswith("Watch ")}
    chosen = watches or marks.intersection({"Positive", "Stable", "Negative", "Developing"})
    if len(chosen) > 1:
        return "Mixed watch" if watches else "Mixed outlook"
    return next(iter(chosen), None)


def _market_measure(row: Row, field: str, rec: Any = None) -> tuple[str, str, str] | None:
    expected = _RV_UNITS.get(field)
    rec = qe._field_record(row, field, None) if rec is None else rec
    fb = (row.get("units") or {}).get(field, row.get(f"{field}.unit", row.get("unit")))
    raw_u = rec.get("unit", fb) if type(rec) is dict or isinstance(rec, Mapping) else fb
    unit = (raw_u.strip() if isinstance(raw_u, str) else "") or (expected or "")
    if not unit or (expected and unit.casefold() != expected):
        return None
    if unit.casefold() == "pts":
        return ("pts", "", "")
    raw_ccy = _currency(row, field, rec, unit) or row.get("size_currency") or ""
    ccy = raw_ccy.strip().upper() if isinstance(raw_ccy, str) else ""
    kind, code, scale = statements._unit(unit, ccy)
    return None if kind == "incompatible" else (kind, code or "", scale or "")


def _market_median(rows: Sequence[Row], field: str) -> Decimal | None:
    items = []
    for row in rows:
        rec = qe._field_record(row, field, None)
        val = rec.get("value") if type(rec) is dict or isinstance(rec, Mapping) else rec
        if (v := qe._number(val.isoformat() if isinstance(val, date) else val)) is not None:
            items.append((v, _market_measure(row, field, rec)))
    if len(items) < 3 or len({m for _, m in items}) != 1 or items[0][1] is None:
        return None
    vals = sorted(v for v, _ in items)
    h = len(vals) // 2
    m = Fraction(vals[h])
    return analytics._decimal((m + Fraction(vals[h - 1])) / 2 if len(vals) % 2 == 0 else m)


def _monitor_summary(
    rows: Sequence[Row], rv_loaded: bool, *, include_unverified: bool = False
) -> Row:
    eligible = (
        rows
        if include_unverified
        else [r for r in rows if r.get("runState") not in {"Unverified", "Test preview"}]
    )
    rated = [r for r in eligible if type(rank := r.get("ratingRank")) is int and 1 <= rank <= 23]
    ranks = [r["ratingRank"] for r in rated]
    return {
        "rated": len(rated),
        "medianRank": int(median(ranks) + 0.5) if len(ranks) >= 3 else None,
        "outlooks": Counter(mark for r in rated if (mark := _outlook(r))),
        "runStates": Counter(r["runState"] for r in rows if "runState" in r),
        "recommendations": Counter(
            "N/A" if r.get("status") == "na" else r.get("finalRecommendation") or "Blank"
            for r in rows
        ),
        "cappedCount": sum(r.get("capped") is True for r in rows),
        "rvLoaded": rv_loaded,
        "medianDm": _market_median(eligible, "rv.mid_3y_dm"),
        "medianChange": _market_median(eligible, "rv.Δ1M"),
        "hasCovenants": any(r.get("covenants", {}).get("tests") for r in rows),
        "hasDownside": any(r.get("downside", {}).get("dumbbells") for r in rows),
    }


def monitor_context(
    entry: SnapshotEntry,
    scope: Row,
    scope_rows: Sequence[Row],
    matches: Sequence[Row],
    *,
    include_unverified: bool = False,
) -> Row:
    payload = entry.payload
    seen: dict[str, Row] = {}
    for row in matches:
        seen.setdefault(row.get("issuerKey") or row["key"], row)
    issuers, names = list(seen.values()), {r["key"]: r.get("name") for r in scope_rows}
    stories, kind = payload.get("signalStories", {}), scope["kind"]
    return {
        "portfolioSummary": (
            _reference(payload.get("portfolioSummaries"), _identity(scope, scope["portfolioScope"]))
            if kind == "portfolio"
            else None
        ),
        "signalState": payload.get("signalState"),
        "signalStories": {
            k: dict(stories[k], name=names.get(k, r.get("name")))
            for r in issuers
            for k in (r.get("issuerKey") or r["key"],)
            if k in stories
        },
        "monitor": _monitor_summary(
            issuers, payload.get("rvLoaded", False), include_unverified=include_unverified
        ),
    }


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
            projected[key] = [
                recommended(leg, ref, instruments) if isinstance(leg, Mapping) else leg
                for leg in legs
            ]
    if not instruments and isinstance(rv := projected.get("rv"), Mapping):
        projected["rv"] = {k: v for k, v in rv.items() if issuer_field(k)}
    return projected if instruments else {k: v for k, v in projected.items() if issuer_field(k)}


def instrument_mode(payload: Row) -> bool:
    mode: object = payload.get("mode", "issuers")
    if mode not in ("issuers", "instruments"):
        raise ValueError("invalid mode")
    return mode == "instruments"


def issuer_field(key: str) -> bool:
    return key.casefold().removeprefix("rv.") not in _IDENTIFIERS


def project_rows(rows: Iterable[Row], ref: Row, instruments: bool) -> Iterator[Row]:
    for source in rows:
        row = recommended(source, ref, instruments)
        legs = next((row[k] or () for k in _LEGS if k in row), None)
        if not instruments or legs is None:
            yield row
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
        if _listed(row, items):
            yield row
        else:
            nested = {
                k: [leg for leg in row[k] or () if _listed(leg, items)] for k in _LEGS if k in row
            }
            if any(nested.values()):
                yield dict(row, **nested)


def _series_keys(metric: str) -> tuple[str, ...]:
    key = metric.removeprefix("cp1.ratio.")
    return (metric, *qe._field_keys("cp1.ratio", key), _REVERSE_ALIASES.get(key, key))


def series_cells(row: Row, metric: str) -> dict[str, Row]:
    series = _mapping(_mapping(row.get("cp1")).get("series") or row.get("series"))
    points = next((series[name] for name in _series_keys(metric) if name in series), ())
    return {point["period"]: point for point in points}


def series_points(row: Row, metric: str) -> dict[str, Decimal | None]:
    return {p: qe._number(cell.get("value")) for p, cell in series_cells(row, metric).items()}


def series_periods(
    periods: Sequence[str],
    payload: Row,
    rows: Iterable[Row],
    metrics: Sequence[str],
) -> Sequence[str]:
    if "periods" not in payload:
        observed = {p for row in rows for m in metrics for p in series_cells(row, m)}
        periods = sorted(observed, key=lambda p: (p.partition(":")[2], p))
    if payload.get("includeForecast") is not True:
        periods = [p for p in periods if not (p.startswith("FY:") and p.endswith("E"))]
    if kind := payload.get("periodKind"):
        return sorted(p for p in periods if p.startswith(f"{kind}:"))[-40:]
    if len(periods) > 40:
        raise ValueError("series: at most 40 periods")
    return periods


def series_history(
    data: dict[str, Any],
    snapshot: Row,
    request: Row,
    selected: Mapping[str, Row],
    watchlist: Row | None,
) -> list[str]:
    if not isinstance(overlay := request.get("rvOverlay"), str):
        return []
    legs = None
    if watchlist and watchlist["kind"] == "instruments":
        members = set(watchlist["items"])
        available = project_rows(selected.values(), {"kind": "none"}, True)
        legs = {row["key"] for row in available if _listed(row, members)}
    items = [
        item
        for item in snapshot.get("rvHistory", {}).get(overlay, ())
        if not item["entity"]
        or (item["entity"] in selected and (legs is None or item.get("instrumentId") in legs))
    ]
    data["rvHistory"] = [item for item in items if "warning" not in item]
    return list(dict.fromkeys(item["warning"] for item in items if "warning" in item))


def _clip_series(
    plotted: analytics.Series, cells: SeriesCells, periods: Sequence[str]
) -> analytics.Series:
    buckets: dict[tuple[object, ...], list[tuple[str, int, Decimal]]] = defaultdict(list)
    for i, ((entity, metric), line) in enumerate(cells.items()):
        name = str(i)
        for j, value in enumerate(plotted.get(name, ())):
            if value is not None:
                cell = line[periods[j]]
                grain: Sequence[str | None] = cell.get("cohort_key") or ()
                currency = cell.get("currency") or (grain[4] if len(grain) == 5 else None)
                unit = statements._unit(cell.get("unit") or "", currency or "")
                kind, currency, scale = unit
                separate = entity if kind in {"unknown", "incompatible"} else None
                key = metric, cell.get("unit_kind") or kind, cell.get("unit"), currency
                buckets[*key, cell.get("scale") or scale, separate].append((name, j, value))
    display = {name: list(line) for name, line in plotted.items()}
    for points in buckets.values():
        raw = {"bucket": [value for _, _, value in points]}
        result = analytics.transform_series(raw, clip_p5_p95=True)
        values = (result.clipped_series or raw)["bucket"]
        for (name, j, _), value in zip(points, values, strict=True):
            display[name][j] = value
    return display


def transform(
    cells: SeriesCells,
    periods: Sequence[str],
    payload: Row,
    trace: Callable[[Row], str],
    trace_meta: Row | None = None,
) -> dict[str, Any]:
    requested = payload.get("transform", "raw")
    mode: analytics.SeriesMode = "indexed" if requested == "indexed_100" else requested
    anchor = payload.get("anchorPeriod")
    index = next((i for i, p in enumerate(periods) if p == anchor), -1)
    raw = {
        str(i): [qe._number(line.get(p, {}).get("value")) for p in periods]
        for i, line in enumerate(cells.values())
    }
    result = analytics.transform_series(
        raw, mode=mode, anchor_index=index if anchor is not None else None
    )
    clipping = payload.get("clip") is True or payload.get("clipOutliers") is True
    clipped = _clip_series(result.series, cells, periods) if clipping else result.series
    selected = result.anchor_index
    anchor = periods[selected] if selected is not None and 0 <= selected < len(periods) else None
    lines = []
    for i, ((entity, metric), records) in enumerate(cells.items()):
        name = str(i)
        plotted = result.series.get(name, [None] * len(periods))
        display = clipped.get(name, plotted)
        note = result.excluded.get(name)
        line: dict[str, Any] = {"entity": entity, "metric": metric, "rawValues": raw[name]}
        line.update(note=note, displayValues=display, excludedFromTransform=note is not None)
        line["transformedValues"] = plotted
        for field in ("unit", "origin"):
            line[field + "s"] = [records.get(p, {}).get(field) for p in periods]
        metadata = (trace_meta or {}).get(entity, {})
        series_meta: Row = next(
            (metadata[key] for key in _series_keys(metric) if key in metadata), {}
        )
        by_period = {
            p: dict(series_meta.get(p, {}) | records[p], period=p, metric=metric)
            for p in periods
            if p in records
        }
        operands = list(by_period.values())
        formula = "Published financial series"
        if fractions := result.exact_fractions.get(name):
            line["transformedValues"] = [_rounded_fraction(f) if f else None for f in fractions]
            operands = [
                dict(by_period[p], **f) for p, f in zip(periods, fractions, strict=True) if f
            ]
            line["exactFractions"], formula = fractions, mode
        if operands:
            line["traceId"] = trace({"formula": formula, "entity": entity, "operands": operands})
        lines.append(line)
    return {"periods": periods, "anchorPeriod": anchor, "series": lines}


def _rounded_fraction(parts: analytics.FractionTrace) -> str:
    exact = Fraction(int(parts["exactNumerator"]), int(parts["exactDenominator"]))
    return str(analytics._rounded(exact))


def _metric_fields(row: Row, period: str | None) -> dict[str, str]:
    cp1 = _mapping(row.get("cp1"))
    dated = _mapping(cp1.get("ratios")).get(period) if period else cp1.get("ratio")
    cells = _mapping(_mapping(row.get("ratios")).get(period, dated))
    fields = set(row) | {f"rv.{k}" for k in _mapping(row.get("rv"))}
    fields.update(f"cp1.ratio.{key}" for key in cells)
    fields.update(f"cp2.factor.{key}" for key in _mapping(row.get("factors")))
    fields.update(("rec.credit_score", "rec.valuation_score"))
    result = {"rating.rank": "rating.rank"}
    for field in sorted(fields, reverse=True):
        if qe._is_numeric_field(field) or field.startswith("rv.") and issuer_field(field):
            group, _, key = field.rpartition(".")
            key = _REVERSE_ALIASES.get(key, key)
            canonical = "rv.Size" if field == "rv.size" else f"{group}.{qe._ALIASES.get(key, key)}"
            result.setdefault(canonical, field)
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


def delta(row: Row, benchmark: Row, period: str | None) -> dict[str, Decimal]:
    deltas = {}
    row, benchmark = (
        dict(r, ratios=_mapping(r.get("ratios")), rv=_mapping(r.get("rv")))
        for r in (row, benchmark)
    )
    fields, bench_fields = _metric_fields(row, period), _metric_fields(benchmark, period)
    for field in fields.keys() & bench_fields.keys():
        own, other = fields[field], bench_fields[field]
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
            deltas[field] = value - base
        if field.startswith(("cp2.factor.", "rec.")):
            score = field.rsplit(".", 1)[1].removesuffix("_score")
            deltas[f"cp2.scores.{score}"] = deltas[field]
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
    if value is None and not issuer_field(field):
        return row.get(field[3:])
    if field not in qe._RV_SIZE_FIELDS or qe._number(value) is None:
        return value
    units = _mapping(row.get("units"))
    extra = str(units.get(field) or units.get("rv.Size") or units.get("rv.size") or "").strip()
    ccy = (qe.field_unit(row, field, period) or "").strip().upper()
    if not extra:
        return f"{value} {ccy} millions" if ccy else value
    kind, code, scale = statements._unit(extra, ccy)
    unit = f"{code} {scale or ''}".strip() if kind == "money" and code else extra
    return f"{value} {unit}"
