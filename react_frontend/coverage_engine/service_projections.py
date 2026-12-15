"""Project authorized Coverage rows and retain the arithmetic behind the display."""

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from fractions import Fraction
from math import isfinite
from typing import Any, TypeGuard

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.cp2_scorecard import FACTORS
from deploy_workflow.http_base import check_deadline
from deploy_workflow.rv_dimensions import finite
from react_frontend import market_history

from . import analytics, statements
from . import query_engine as qe
from .authz import AuthzDenied, CoverageAuthorizer, Principal
from .profiles import _proposal_fields
from .query_engine import Row
from .snapshot_store import SnapshotEntry

_IDENTIFIERS = {"bloomberg", "figi", *(f[3:].casefold() for f in vocab.DESK_RV_FIELDS)}
_REC_MAPS = ("recommendations", "recByReference")
_REFERENCE = {"referenceScope", "referenceKey", "referenceContentSha256", "referenceAsOf"}
_PROPOSAL = (_proposal_fields().keys() - {"creditScore"}) | _REFERENCE | {"status", "statusReason"}
_HIDDEN = (
    _PROPOSAL
    | set(_REC_MAPS)
    | {
        "rec",
        "_recommendationLevelBp",
        "_representativeTranche",
        "_monitorSources",
        "_factorBases",
        "_marketSource",
    }
)
_LEGS = ("instruments", "tranches")
_MARKET = {name.lower() for name in qe._RV_NUMERIC} | {"z_spread"}
_RV_UNITS = {"rv.mid_3y_dm": "bps", "rv.Δ1M": "pts"}
_NO_GRAIN = object()
_MONITOR_MARKET_FIELDS = (("rv.mid_3y_dm", "bps"), ("rv.Δ1M", "pts"), ("rv.mid_ytm", "%"))
_MONITOR_RATIO_FIELDS = (
    ("cp1.ratio.net_debt_to_ebitda", "x"),
    ("cp1.ratio.ebitda_margin", "%"),
    ("cp1.ratio.total_debt_to_ebitda", "x"),
    ("cp1.ratio.ebitda_to_cash_interest", "x"),
)
_MONITOR_MARKET_SPECS = tuple(
    (field, unit, (spec.id, *spec.aliases), spec.row_keys)
    for field, unit in _MONITOR_MARKET_FIELDS
    for spec in (vocab.resolve(field),)
)
_MONITOR_RATIO_SPECS = tuple(
    (field, unit, (spec.id, *spec.aliases), spec.row_keys)
    for field, unit in _MONITOR_RATIO_FIELDS
    for spec in (vocab.resolve(field),)
)
_NON_MAPPINGS = (str, int, float, bool, Decimal, list, tuple, date)
_JSON_PASSTHROUGH = (str, int, bool, type(None))

type PortfolioKey = tuple[str, str, str]
type Register = Callable[[Row], str]
type SeriesCells = Mapping[tuple[str, str], Mapping[str, Row]]
type _MedianObservation = tuple[Row, str, Decimal, object]


@dataclass(frozen=True, slots=True)
class _MonitorExtract:
    records: dict[str, dict[int, object]]
    market_nums: dict[str, dict[int, Decimal | None]]
    ratio_obs: dict[str, dict[int, _MedianObservation | None]]


def _json_safe_slow(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value) if value.is_finite() else None
    if isinstance(value, float):
        return value if isfinite(value) else None
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_safe(item) for item in value]
    return value


def json_safe(value: Any) -> Any:
    kind = type(value)
    if kind in _JSON_PASSTHROUGH:
        return value
    if kind is dict:
        return {key: json_safe(item) for key, item in value.items()}
    if kind is Decimal:
        return str(value) if value.is_finite() else None
    if kind is list or kind is tuple:
        return [json_safe(item) for item in value]
    return _json_safe_slow(value)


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


def _is_mapping(value: object) -> TypeGuard[Mapping[Any, Any]]:
    kind = type(value)
    if kind is dict:
        return True
    if value is None or kind in _NON_MAPPINGS:
        return False
    return isinstance(value, Mapping)


def _mapping(value: object) -> Mapping[Any, Any]:
    return value if _is_mapping(value) else {}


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


def _market_measure(row: Row, record: Any, field: str, unit: str) -> tuple[str, str, str] | None:
    if unit.casefold() != _RV_UNITS[field]:
        return None
    if unit.casefold() == "pts":
        return ("pts", "", "")
    raw_ccy = _currency(row, field, record, unit) or row.get("size_currency") or ""
    ccy = raw_ccy.strip().upper() if isinstance(raw_ccy, str) else ""
    kind, code, scale = statements._unit(unit, ccy)
    return None if kind == "incompatible" else (kind, code or "", scale or "")


def _issuer_key(row: Row) -> str:
    return str(row.get("issuerKey") or row["key"])


def _format_operand(
    row: Row, field: str, value: Decimal, axis: tuple[str, str | None], raw_record: object
) -> Row:
    unit, period = axis
    record = _mapping(raw_record)
    rv = _mapping(row.get("rv"))
    source = record.get("source") or record.get("basis")
    if not source and field.startswith(("cp1.", "cp2.")) and row.get("runFolder"):
        module = field.split(".", 1)[0].upper().replace("CP", "CP-")
        identifier = _mapping(row.get("_monitorSources")).get(module)
        source = " · ".join(str(part) for part in (row["runFolder"], module, identifier) if part)
    market = _mapping(row.get("_marketSource"))
    is_market = field.startswith("rv.") or (field == "rating.rank" and market.get("rated"))
    if is_market:
        tab, line = row.get("tab") or market.get("tab"), row.get("line") or market.get("line")
        if tab and line:
            source = f"RV Book · {tab} · row {line}"
    elif field == "rating.rank" and row.get("runFolder"):
        source = f"{row['runFolder']} · Run start"
    return {
        "issuerKey": _issuer_key(row),
        "issuerName": row.get("name"),
        "metric": field.rsplit(".", 1)[-1],
        "period": period
        or record.get("period_label")
        or ((rv.get("quoteDate") or market.get("day")) if is_market else row.get("runAsOf")),
        "unit": unit,
        "value": value,
        "source": source,
        "note": record.get("note")
        or _mapping(row.get("_factorBases")).get(field.removeprefix("cp2.factor.")),
    }


def _operand(row: Row, field: str, value: Decimal, unit: str, period: str | None) -> Row:
    raw_record = qe._field_record(row, field, period)
    return _format_operand(row, field, value, (unit, period), raw_record)


def _median_cell(
    items: Sequence[_MedianObservation],
    unit: str,
    register: Register | None,
    period: str | None = None,
    records: Mapping[str, Mapping[int, object]] | None = None,
) -> Row:
    count = len(items)
    if count < 3:
        return {"count": count, "value": None}
    grains = {grain for _, _, _, grain in items}
    if len(grains) != 1 or None in grains:
        return {"count": count, "value": None}
    values = sorted(value for _, _, value, _ in items)
    left, right = Fraction(values[(count - 1) // 2]), Fraction(values[count // 2])
    cell = {"count": count, "value": analytics._decimal((left + right) / 2)}
    if register is None:
        return cell
    rounding = {
        "rank": "ROUND_HALF_UP to nearest notch",
        "bps": "ROUND_HALF_UP to whole basis points",
        "%": "ROUND_HALF_UP to 0.1 percentage points",
        "x": "ROUND_HALF_UP to 0.01x",
        "pts": "Exact price points",
    }[unit]
    field_records = records.get(items[0][1]) if records is not None else None
    operands = [
        _format_operand(row, field, value, (unit, period), field_records[id(row)])
        if field_records is not None and id(row) in field_records
        else _operand(row, field, value, unit, period)
        for row, field, value, _ in items
    ]
    trace_id = register(
        {
            "formula": "Median of one observation per issuer",
            "rounding": rounding,
            "operands": operands,
        }
    )
    return dict(cell, traceId=trace_id)


def _first_present(data: Mapping[Any, Any] | None, keys: tuple[str, ...]) -> object:
    if data is not None:
        for key in keys:
            if key in data:
                return data[key]
    return None


def _ratio_data_map(row: Row, period: str | None) -> Mapping[Any, Any] | None:
    ratios = row.get("ratios")
    if _is_mapping(ratios) and period in ratios:
        raw = ratios[period]
    else:
        cp1 = row.get("cp1")
        if not _is_mapping(cp1):
            return None
        if period in (None, ""):
            raw = cp1.get("ratio")
        else:
            periods = cp1.get("ratios")
            raw = periods.get(period) if _is_mapping(periods) else None
    return raw if _is_mapping(raw) else None


def _extract_market_record(
    row: Row, names: tuple[str, ...], row_keys: tuple[str, ...], rv_map: Mapping[Any, Any] | None
) -> object:
    for name in names:
        if name in row:
            return row[name]
    if rv_map is None:
        return None
    if len(row_keys) == 1:
        return rv_map.get(row_keys[0])
    return _first_present(rv_map, row_keys)


def _extract_ratio_record(
    row: Row,
    names_keys: tuple[tuple[str, ...], tuple[str, ...]],
    period: str | None,
    ratio_map: Mapping[Any, Any] | None,
) -> object:
    names, row_keys = names_keys
    nested = (
        ratio_map.get(row_keys[0])
        if ratio_map is not None and len(row_keys) == 1
        else _first_present(ratio_map, row_keys)
    )
    if period not in (None, ""):
        return nested
    for name in names:
        if name in row:
            return row[name]
    return nested


def _market_number(record: object, unit: str) -> Decimal | None:
    value = record.get("value") if _is_mapping(record) else record
    if unit == "%" and isinstance(value, str):
        value = value.strip().removesuffix("%")
    return qe._number(value)


def _parse_ratio_obs(
    row: Row,
    field_unit: tuple[str, str],
    raw_record: object,
    period_grain: tuple[str, ...] | None,
    validated_grains: dict[tuple[Any, ...], analytics.CohortKey],
) -> _MedianObservation | None:
    field, unit = field_unit
    record = _mapping(raw_record)
    raw_grain = record.get("cohort_key")
    grain = raw_grain if type(raw_grain) is tuple else tuple(raw_grain or ())
    if not grain or (raw := record.get("value")) is None:
        return None
    try:
        validated = validated_grains.get(grain)
    except TypeError:
        # A grain containing a list or mapping cannot be a string-only cohort key.
        return None
    if validated is None:
        if (validated := qe._period_grain(grain, period_grain or grain[:2])) is None:
            return None
        validated_grains[grain] = validated
    raw_unit = record.get("unit")
    stated = raw_unit if raw_unit in ("x", "%") else str(raw_unit or unit).strip().lower()
    if unit == "%" and isinstance(raw, str):
        raw = raw.strip().removesuffix("%")
    number = qe._number(raw)
    if number is not None and stated == "fraction" and unit == "%":
        number = analytics._decimal(Fraction(number) * 100)
        stated = "%"
    grain_out = validated if stated == unit else None
    return (row, field, number, grain_out) if number is not None else None


def _extract_monitor(eligible: Sequence[Row], period: str | None) -> _MonitorExtract:
    records: dict[str, dict[int, object]] = {
        field: {} for field, _, _, _ in (*_MONITOR_MARKET_SPECS, *_MONITOR_RATIO_SPECS)
    }
    records["rating.rank"] = {}
    market_nums: dict[str, dict[int, Decimal | None]] = {
        field: {} for field, _, _, _ in _MONITOR_MARKET_SPECS
    }
    ratio_obs: dict[str, dict[int, _MedianObservation | None]] = {
        field: {} for field, _, _, _ in _MONITOR_RATIO_SPECS
    }
    period_grain = tuple(period.split(":")) if period else None
    validated_grains: dict[tuple[Any, ...], analytics.CohortKey] = {}
    for row in eligible:
        rid = id(row)
        rv_raw = row.get("rv")
        rv_map = rv_raw if _is_mapping(rv_raw) else None
        for field, unit, names, row_keys in _MONITOR_MARKET_SPECS:
            record = _extract_market_record(row, names, row_keys, rv_map)
            records[field][rid] = record
            market_nums[field][rid] = _market_number(record, unit)
        rmap = _ratio_data_map(row, period)
        for field, unit, names, row_keys in _MONITOR_RATIO_SPECS:
            record = _extract_ratio_record(row, (names, row_keys), period, rmap)
            records[field][rid] = record
            ratio_obs[field][rid] = _parse_ratio_obs(
                row, (field, unit), record, period_grain, validated_grains
            )
        if type(rank := row.get("ratingRank")) is int and 1 <= rank <= 23:
            records["rating.rank"][rid] = rank
    return _MonitorExtract(records, market_nums, ratio_obs)


def _market_items(
    rows: Sequence[Row],
    field: str,
    unit: str,
    *,
    kpi: bool = False,
    extracted: _MonitorExtract | None = None,
) -> list[_MedianObservation]:
    out = []
    spec = vocab.resolve(field)
    grain: object = _NO_GRAIN
    field_records = extracted.records[field] if extracted is not None else None
    field_nums = extracted.market_nums[field] if extracted is not None else None
    for row in rows:
        if field_records is not None and field_nums is not None:
            rid = id(row)
            record = field_records[rid]
            number = field_nums[rid]
        else:
            record = vocab.row_record(row, spec, None)
            number = _market_number(record, unit)
        if number is not None:
            measure: object = None
            # A mixed grain withholds the median; the remaining points only affect its count.
            if grain is not None:
                written = qe._record_unit(row, field, spec, record) or unit
                if kpi:
                    measure = _market_measure(row, record, field, written.strip() or unit)
                elif written.strip().casefold() == unit:
                    measure = (unit, _currency(row, field, None, unit))
                grain = measure if grain is _NO_GRAIN or grain == measure else None
            out.append((row, field, number, measure))
    return out


def _market_median(rows: Sequence[Row], field: str) -> Decimal | None:
    unit = _RV_UNITS[field]
    items = _market_items(rows, field, unit, kpi=True)
    value: Decimal | None = _median_cell(items, unit, None)["value"]
    return value


def _ratio_items(
    rows: Sequence[Row], field: str, unit: str, period: str | None
) -> list[_MedianObservation]:
    out: list[_MedianObservation] = []
    period_grain = tuple(period.split(":")) if period else None
    spec = vocab.resolve(field)
    validated_grains: dict[tuple[Any, ...], analytics.CohortKey] = {}
    for row in rows:
        obs = _parse_ratio_obs(
            row,
            (field, unit),
            vocab.row_record(row, spec, period),
            period_grain,
            validated_grains,
        )
        if obs is not None:
            out.append(obs)
    return out


_NET = "cp1.ratio.net_debt_to_ebitda"
_SECTOR_METRICS = (
    ("net_lev", _NET, "x"),
    ("ebitda_margin", "cp1.ratio.ebitda_margin", "%"),
    ("market_1m", "rv.Δ1M", "pts"),
)
_BUCKET_METRICS = (
    ("netLev", _NET, "x"),
    ("grossLev", "cp1.ratio.total_debt_to_ebitda", "x"),
    ("interestCover", "cp1.ratio.ebitda_to_cash_interest", "x"),
    ("dm", "rv.mid_3y_dm", "bps"),
    ("ytm", "rv.mid_ytm", "%"),
)
_BUCKETS = ("BBB and above", "BB", "B", "CCC and below", "NR")


def _sector(row: Row, rv_loaded: bool) -> str:
    written = str(_mapping(row.get("taxonomy")).get("l1") or "").strip()
    return (written if rv_loaded and written != "Unclassified" else "") or (
        str(row.get("runSector") or "").strip() or "Unclassified"
    )


def _bucket(row: Row) -> str:
    written = str(row.get("ratingBucket") or "").strip()
    rank = row.get("ratingRank")
    index = (
        sum(rank > bound for bound in (10, 13, 16)) if type(rank) is int and 1 <= rank <= 23 else 4
    )
    return written if written in _BUCKETS else _BUCKETS[index]


def _medians(
    members: Sequence[Row],
    fields: Sequence[tuple[str, str, str]],
    period: str | None,
    register: Register,
    extracted: _MonitorExtract | None = None,
) -> Row:
    records = extracted.records if extracted is not None else None
    ratio_obs = extracted.ratio_obs if extracted is not None else None
    return {
        key: _median_cell(
            _market_items(members, field, unit, extracted=extracted)
            if field.startswith("rv.")
            else (
                [obs for row in members if (obs := ratio_obs[field].get(id(row))) is not None]
                if ratio_obs is not None
                else _ratio_items(members, field, unit, period)
            ),
            unit,
            register,
            None if field.startswith("rv.") else period,
            records,
        )
        for key, field, unit in fields
    }


def _factor_means(members: Sequence[Row], register: Register, classified: bool) -> list[Row]:
    if not any(row.get("factors") for row in members):
        return []
    scores = [(_issuer_key(row), _mapping(row.get("factors"))) for row in members]
    means = analytics.scorecard_factor_means(scores, factor_keys=FACTORS)
    result: list[Row] = []
    for key, mean in means.items():
        if not mean.scored:
            continue
        value = mean.value if classified else None
        cell = {"label": key, "count": mean.scored, "value": value}
        if value is not None:
            field = f"cp2.factor.{key}"
            operands = [
                _format_operand(
                    row,
                    field,
                    Decimal(score),
                    ("score", None),
                    row[field] if field in row else factors.get(key),
                )
                for row, (_, factors) in zip(members, scores, strict=True)
                if type(score := factors.get(key)) is int and 1 <= score <= 5
            ]
            cell["traceId"] = register(
                {
                    "formula": "Sum of issuer subfactor scores ÷ number of scored issuers",
                    "rounding": "ROUND_HALF_UP to 2 decimal places",
                    "result": mean.exact_fraction,
                    "operands": operands,
                }
            )
        result.append(cell)
    return result


def _grouped_monitor(
    rows: Sequence[Row],
    rv_loaded: bool,
    period: str | None,
    register: Register,
    extracted: _MonitorExtract | None = None,
) -> Row:
    sectors: dict[str, list[Row]] = {}
    buckets: dict[str, list[Row]] = {}
    for row in rows:
        sectors.setdefault(_sector(row, rv_loaded), []).append(row)
        buckets.setdefault(_bucket(row), []).append(row)
    return {
        "sectors": [
            {
                "sector": sector,
                "total": len(group),
                "factors": _factor_means(group, register, sector != "Unclassified"),
                "medians": _medians(
                    group,
                    _SECTOR_METRICS if rv_loaded else _SECTOR_METRICS[:2],
                    period,
                    register,
                    extracted,
                ),
            }
            for sector, group in sorted(sectors.items())
        ],
        "ratingBuckets": [
            {
                "bucket": bucket,
                "total": len(buckets[bucket]),
                "medians": _medians(buckets[bucket], _BUCKET_METRICS, period, register, extracted),
            }
            for bucket in _BUCKETS
            if bucket in buckets
        ],
    }


def _kpi_medians(
    rows: Sequence[Row],
    rated: Sequence[Row],
    register: Register,
    extracted: _MonitorExtract | None = None,
) -> Row:
    records = extracted.records if extracted is not None else None
    dm_items = _market_items(rows, "rv.mid_3y_dm", "bps", kpi=True, extracted=extracted)
    chg_items = _market_items(rows, "rv.Δ1M", "pts", kpi=True, extracted=extracted)
    rank_items: list[_MedianObservation] = [
        (row, "rating.rank", Decimal(row["ratingRank"]), "rank") for row in rated
    ]
    values: list[tuple[str, list[_MedianObservation], str]] = [
        ("medianDm", dm_items, "bps"),
        ("medianChange", chg_items, "pts"),
        ("medianRank", rank_items, "rank"),
    ]
    result: dict[str, Any] = {}
    for name, items, unit in values:
        cell = _median_cell(items, unit, register, records=records)
        value = cell["value"]
        result[name] = (
            int(value + Decimal("0.5")) if value is not None and unit == "rank" else value
        )
        if trace_id := cell.get("traceId"):
            result[f"{name}TraceId"] = trace_id
    return result


def _monitor_summary(
    rows: Sequence[Row],
    eligible: Sequence[Row],
    rv_loaded: bool,
    register: Register,
    extracted: _MonitorExtract | None = None,
) -> Row:
    rated = [r for r in eligible if type(rank := r.get("ratingRank")) is int and 1 <= rank <= 23]
    return {
        **_kpi_medians(eligible, rated, register, extracted),
        "rated": len(rated),
        "outlooks": Counter(mark for r in rated if (mark := _outlook(r))),
        "runStates": Counter(r["runState"] for r in rows if "runState" in r),
        "recommendations": Counter(
            "N/A" if r.get("status") == "na" else r.get("finalRecommendation") or "Blank"
            for r in rows
        ),
        "cappedCount": sum(r.get("capped") is True for r in rows),
        "rvLoaded": rv_loaded,
        "hasCovenants": any(r.get("covenants", {}).get("tests") for r in rows),
        "hasDownside": any(r.get("downside", {}).get("dumbbells") for r in rows),
    }


_HISTORY_MEASURES = {
    "dm1W": "Mid 3Y DM",
    "dm1M": "Mid 3Y DM",
    "oas1M": "OAS",
    "dmSinceAsOf": "Mid 3Y DM",
}


def stored_mover(row: dict[str, Any], deltas: Row, register: Register) -> dict[str, Any]:
    results = deltas.get(_issuer_key(row))
    if results is None:
        return row
    if not any(leg.get("key") == results["tranche"] for leg in row.get("tranches", ())):
        return row
    wire: dict[str, Any] = {}
    details: dict[str, Any] = {}
    for field, delta in results["values"].items():
        detail = {"gapReason": delta.gap_reason, "note": delta.note, "dateBadge": delta.date_badge}
        if delta.value is not None:
            operands = [
                {
                    "issuerKey": _issuer_key(row),
                    "issuerName": row.get("name"),
                    "metric": _HISTORY_MEASURES[field],
                    "period": day,
                    "value": value,
                    "unit": "bps",
                    "currency": delta.currency,
                    "source": f"Stored RV Book · {results['tranche']} · {day}",
                    "note": "Date inferred from read time" if source == "read_time" else None,
                    "quoteDate": quote,
                }
                for day, value, quote, source in (
                    (
                        delta.prior_date,
                        delta.prior_value,
                        delta.prior_quote_date,
                        delta.prior_date_source,
                    ),
                    (
                        delta.latest_date,
                        delta.latest_value,
                        delta.latest_quote_date,
                        delta.latest_date_source,
                    ),
                )
            ]
            wire[field] = analytics._rounded(Fraction(delta.value), 1)
            detail["traceId"] = register(
                {
                    "formula": "Latest stored spread − prior stored spread",
                    "rounding": "ROUND_HALF_UP to 0.1 bps",
                    "operands": operands,
                }
            )
        details[field] = detail
    return dict(row, storedDeltas=dict(wire, details=details))


def _rating_operands(ranks: Mapping[str, Row], rows: Mapping[str, Row]) -> list[Row]:
    return [
        {
            "issuerKey": issuer,
            "issuerName": rows[issuer].get("name"),
            "metric": "Composite rating",
            "period": point["workbook_as_of_date"],
            "value": point["composite_rank"],
            "unit": "rank",
            "source": f"Stored RV Book · {point['tranche_key']}",
            "note": "Date inferred from read time" if point["date_source"] == "read_time" else None,
            "quoteDate": point["quote_date"],
        }
        for issuer, point in sorted(ranks.items())
    ]


@dataclass(frozen=True)
class _RatingContext:
    rows: Mapping[str, Row]
    weights: Row
    portfolio: Row
    register: Register


def _weighted_rank(
    operands: Sequence[Row], context: _RatingContext
) -> tuple[int | None, str | None]:
    label = context.portfolio.get("weightLabel")
    if not label:
        return None, None
    weighted = [
        dict(op, weight=context.weights[op["issuerKey"]], weightLabel=label)
        for op in operands
        if op["issuerKey"] in context.weights
    ]
    if len(weighted) < 3:
        return None, None
    denominator = sum(Fraction(op["weight"]) for op in weighted)
    value = sum(Fraction(op["weight"]) * op["value"] for op in weighted) / denominator
    trace = context.register(
        {
            "formula": f"Sum of rank × weight ÷ sum of weights ({label})",
            "rounding": "ROUND_HALF_UP to nearest notch",
            "result": analytics._fraction_trace(value),
            "operands": weighted,
        }
    )
    return int(analytics._rounded(value, 0)), trace


def _trend_point(
    day: str,
    ranks: Mapping[str, Row],
    context: _RatingContext,
) -> Row:
    ops = _rating_operands(ranks, context.rows)
    rank = market_history.median_rank([op["value"] for op in ops])
    weighted, weighted_trace = _weighted_rank(ops, context)
    result: dict[str, Any] = {
        "date": day,
        "medianRank": rank,
        "weightedRank": weighted,
        "weightedTraceId": weighted_trace,
        "weightedCount": sum(op["issuerKey"] in context.weights for op in ops),
        "total": len(context.rows),
    }
    if rank is not None:
        result["traceId"] = context.register(
            {
                "formula": "Median of one composite rating per issuer",
                "rounding": "ROUND_HALF_UP to nearest notch",
                "operands": ops,
            }
        )
    return result


def _transition_window(
    prior: Mapping[str, Row],
    latest: Mapping[str, Row],
    context: _RatingContext,
    cutoff_gap: str | None,
) -> Row:
    matched = prior.keys() & latest.keys()
    moves = [latest[k]["composite_rank"] - prior[k]["composite_rank"] for k in matched]
    old, new = (
        market_history.median_rank([p["composite_rank"] for p in ranks.values()])
        for ranks in (prior, latest)
    )
    output: dict[str, Any] = {
        "upgrades": sum(x < 0 for x in moves),
        "downgrades": sum(x > 0 for x in moves),
        "unchanged": moves.count(0),
        "matched": len(matched),
        "total": len(latest),
        "priorMedianRank": old,
        "priorMedianLabel": market_history.rating_label(old),
        "latestMedianRank": new,
        "latestMedianLabel": market_history.rating_label(new),
        "gapReason": None if matched else cutoff_gap or "No eligible rating comparison in window",
        "hasComparison": bool(matched),
    }
    if not matched:
        return output
    before, after = (_rating_operands(points, context.rows) for points in (prior, latest))
    output["traceId"] = context.register(
        {
            "formula": "Compare matched issuer ranks; take the median rank on each date",
            "rounding": "ROUND_HALF_UP to nearest notch for medians; transition counts are exact",
            "operands": before + after,
        }
    )
    for key, operands in (("Prior", before), ("Latest", after)):
        rank, trace = _weighted_rank(operands, context)
        output[f"portfolioWeighted{key}Rank"] = rank
        output[f"portfolioWeighted{key}Label"] = market_history.rating_label(rank)
        output[f"portfolioWeighted{key}TraceId"] = trace
    return output


def _history_context(history: Row, eligible: Sequence[Row], context: _RatingContext) -> Row:
    ready = history.get("historyRetained")
    count = history.get("snapshotCount")
    state = {
        "historyRetained": ready,
        "snapshotCount": count,
        "historyAvailable": None if count is None else count >= 2,
        "window": "3M",
    }
    if (day := history.get("latestDate")) is None:
        return state
    allowed = {
        key
        for row in eligible
        for key in (
            [row["key"]]
            if row.get("issuerKey")
            else [leg["key"] for leg in row.get("tranches", ())]
        )
    }
    identities = {
        key: issuer
        for key, issuer in history["identities"].items()
        if issuer in context.rows and key in allowed
    }
    observations = [r for r in history["ratings"] if r["tranche_key"] in identities]
    by_date: dict[str, list[market_history.RatingObservation]] = {}
    for obs in observations:
        by_date.setdefault(obs["workbook_as_of_date"], []).append(obs)
    latest, latest_gap = market_history.scoped_ratings(
        by_date.get(day.isoformat(), []), identities, day, current=True
    )
    trend = [
        _trend_point(
            stamp,
            market_history.scoped_ratings(
                points, identities, date.fromisoformat(stamp), current=True
            )[0],
            context,
        )
        for stamp, points in sorted(by_date.items())
    ]
    windows = {}
    for label, target in history["targets"].items():
        prior, prior_gap = market_history.scoped_ratings(observations, identities, target)
        windows[label] = dict(
            _transition_window(prior, latest, context, latest_gap or prior_gap),
            window=label,
            trendPoints=[pt for pt in trend if pt["date"] >= target.isoformat()],
        )
    return dict(
        state,
        **{k: v for k, v in windows["3M"].items() if k not in {"window", "trendPoints"}},
        windows=windows,
        partialWeight=context.portfolio.get("partialWeight", False),
    )


def monitor_context(
    entry: SnapshotEntry,
    scope: Row,
    cohorts: tuple[Sequence[Row], Sequence[Row]],
    spec: Row,
    register: Register,
) -> Row:
    payload = entry.payload
    scope_rows, matches = cohorts
    include_unverified = spec.get("includeUnverified") is True
    scoped = {row["key"]: row for row in scope_rows}
    seen: dict[str, Row] = {}
    for row in matches:
        key = _issuer_key(row)
        if key not in seen:
            source = scoped.get(key, {})
            seen[key] = dict(
                row,
                _monitorSources=source.get("_monitorSources"),
                _factorBases=source.get("_factorBases"),
                _marketSource=source.get("_marketSource"),
            )
    if spec.get("mode") != "instruments":
        seen = dict(sorted(seen.items()))
    issuers = list(seen.values())
    eligible = (
        issuers
        if include_unverified
        else [row for row in issuers if row.get("runState") not in {"Unverified", "Test preview"}]
    )
    stories, kind = payload.get("signalStories", {}), scope["kind"]
    rv_loaded = payload.get("rvLoaded", False)
    portfolio_key = _identity(scope, scope["portfolioScope"]) if kind == "portfolio" else None
    portfolio = (
        _reference(payload.get("portfolioSummaries"), portfolio_key) if portfolio_key else None
    )
    weights = _reference(payload.get("portfolioWeights"), portfolio_key) if portfolio_key else None
    history = payload.get("marketHistory", {})
    rating_rows = {_issuer_key(row): row for row in eligible}
    rating_matches = [row for row in matches if _issuer_key(row) in rating_rows]
    rating_context = _RatingContext(rating_rows, weights or {}, portfolio or {}, register)
    extracted = _extract_monitor(eligible, spec.get("periodKey"))
    return {
        "portfolioSummary": portfolio,
        "signalState": payload.get("signalState"),
        "signalStories": {
            key: dict(stories[key], name=scoped.get(key, {}).get("name", row.get("name")))
            for key, row in seen.items()
            if key in stories
        },
        "monitor": dict(
            _monitor_summary(issuers, eligible, rv_loaded, register, extracted),
            **_grouped_monitor(eligible, rv_loaded, spec.get("periodKey"), register, extracted),
            indexStatistics=payload.get("indexStatistics", ()),
            excludedCount=len(issuers) - len(eligible),
            ratingTransitions=_history_context(history, rating_matches, rating_context),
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


def sector_values(scope: Row) -> Sequence[str]:
    return strings(scope.get("values", (scope.get("value", scope.get("sector")),)), "sector scope")


def row_sectors(row: Row) -> tuple[object, ...]:
    taxonomy = _mapping(row.get("taxonomy"))
    return (row.get("runSector"), *(taxonomy.get(k) for k in ("l1", "l2", "desk_group")))


def sector_matches(row: Row, scope: Row) -> bool:
    values = sector_values(scope)
    return any(sector in values for sector in row_sectors(row))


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
            market = _MARKET | {
                "rv",
                "size_currency",
                "sizecurrency",
                "sizeunit",
                "quote_date",
                "quotedate",
            }
            market |= {
                "tranchekey",
                "tab",
                "line",
                "tabkind",
                "ratingoutlookwatch",
                *_IDENTIFIERS,
                *_LEGS,
            }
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


_PERIOD_KEY = re.compile(r"([A-Z0-9]+):(\d{4})-Q([1-4])(E)?")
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


_SERIES_ONLY_METRICS = {"gross_profit", "fcf_to_debt"}


def _series_keys(metric: str) -> tuple[str, ...]:
    short = metric.removeprefix("cp1.ratio.")
    if (statement := qe._STATEMENT_METRICS.get(short)) is not None:
        return metric, statement
    if short in _SERIES_ONLY_METRICS:
        return metric, short
    spec = metric_spec(metric)
    return (metric, short, *spec.row_keys)


def require_series_metric(metric: str) -> None:
    short = metric.removeprefix("cp1.ratio.")
    if short not in qe._STATEMENT_METRICS and short not in _SERIES_ONLY_METRICS:
        require_supplied([metric_spec(metric).id])


def _series_source(row: Row) -> Mapping[Any, Any]:
    return _mapping(_mapping(row.get("cp1")).get("series") or row.get("series"))


def require_statement_series(metrics: Sequence[str], rows: Mapping[str, Row]) -> None:
    """Legacy snapshots without statement series retain the ratio-only metric contract."""
    for metric in metrics:
        if not rows or metric.removeprefix("cp1.ratio.") not in qe._STATEMENT_METRICS:
            continue
        keys = _series_keys(metric)
        if all(_series_source(row).keys().isdisjoint(keys) for row in rows.values()):
            raise qe.QueryError("unknown_field", detail=metric)


def series_cells(row: Row, metric: str) -> dict[str, Row]:
    series = _series_source(row)
    points = next((series[name] for name in _series_keys(metric) if name in series), ())
    return {point["period"]: point for point in points}


def series_points(row: Row, metric: str) -> dict[str, Decimal | None]:
    metric_spec(metric)
    return {p: qe._number(cell.get("value")) for p, cell in series_cells(row, metric).items()}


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


def _series_anchor(periods: Sequence[str], anchor: str | None, raw: analytics.Series) -> int | None:
    if anchor is not None:
        return next((i for i, period in enumerate(periods) if period == anchor), -1)
    ordered = sorted(range(len(periods)), key=lambda i: (chronological(periods[i]), periods[i]))
    return next(
        (
            i
            for i in ordered
            if raw and all(finite(v := line[i]) and v > 0 for line in raw.values())
        ),
        None,
    )


def _series_unit(cell: Row) -> tuple[str, str | None, str | None] | None:
    raw = (cell.get("unit") or "").strip()
    currency = (cell.get("currency") or "").strip().upper()
    kind, code, scale = statements._unit(raw, currency)
    explicit_scale = cell.get("scale")
    if scale and explicit_scale and scale != explicit_scale:
        return None
    if not raw or kind == "incompatible" or raw.casefold() in {"not supplied", "unknown", "n/a"}:
        return None
    if kind == "money" or raw.casefold() in statements._SCALE:
        scale = scale or explicit_scale
        return ("money", code, scale) if code and scale else None
    if cell.get("unit_kind") == "money":
        return None
    return kind, code, scale


def _implicit_ratio_unit(
    metric: str, cells: Sequence[Row], values: Sequence[Decimal | None]
) -> tuple[str, str | None, str | None] | None:
    metadata = ("unit", "currency", "scale", "unit_kind", "cohort_key")
    if any(
        any(str(cell.get(field) or "").strip() for field in metadata)
        for cell, value in zip(cells, values, strict=True)
        if finite(value)
    ):
        return None
    with suppress(vocab.UnknownField):
        unit = vocab.resolve_metric(metric).unit
        if unit in ("x", "%"):
            return statements._unit(unit, "")
    return None


def _comparable_series(
    raw: analytics.Series, cells: SeriesCells, periods: Sequence[str], index: int | None
) -> tuple[analytics.Series, dict[str, str]]:
    if index is None or index < 0:
        return raw, {}
    eligible, notes = {}, {}
    for i, ((_, metric), line) in enumerate(cells.items()):
        name = str(i)
        values = raw[name]
        observations = [line.get(period, {}) for period in periods]
        units = [_series_unit(cell) for cell in observations]
        if units[index] is None and (
            implicit := _implicit_ratio_unit(metric, observations, values)
        ):
            units = [implicit] * len(periods)
        base = units[index]
        eligible[name] = [
            v if base is not None and unit == base else None
            for v, unit in zip(values, units, strict=True)
        ]
        if not finite(anchor := values[index]) or anchor <= 0:
            continue
        if base is None:
            notes[name] = "Anchor reporting unit or currency is unavailable"
        elif any(v is not None and unit != base for v, unit in zip(values, units, strict=True)):
            notes[name] = "Mixed units or currencies. Incompatible observations are withheld."
    return eligible, notes


def _series_display(
    values: Sequence[Decimal | None], mode: analytics.SeriesMode
) -> list[str | None]:
    if mode == "raw":
        return [str(v) if v is not None else None for v in values]
    places = 1 if mode == "indexed" else 2
    return [
        format(analytics._rounded(Fraction(v), places), "f") if v is not None else None
        for v in values
    ]


def register_series_trace(register: Register, metadata: Row, record: Row) -> str:
    operands = record["operands"]
    entity_meta = metadata.get(record["entity"], {})
    if not entity_meta:
        return register(record)
    keys = _series_keys(operands[0]["metric"])
    series_meta: Row = next((entity_meta[key] for key in keys if key in entity_meta), {})
    return register(
        dict(record, operands=[series_meta.get(op["period"], {}) | op for op in operands])
    )


def transform(
    cells: SeriesCells,
    periods: Sequence[str],
    payload: Row,
    trace: Register,
    *,
    presentation: bool = False,
) -> dict[str, Any]:
    requested = payload.get("transform", "raw")
    mode: analytics.SeriesMode = "indexed" if requested == "indexed_100" else requested
    anchor = payload.get("anchorPeriod") or None  # "" is absent, as series() already treats it
    raw = {
        str(i): [qe._number(line.get(p, {}).get("value")) for p in periods]
        for i, line in enumerate(cells.values())
    }
    index = _series_anchor(periods, anchor, raw) if mode != "raw" or anchor is not None else None
    eligible, notes = _comparable_series(raw, cells, periods, index) if mode != "raw" else (raw, {})
    result = analytics.transform_series(eligible, mode=mode, anchor_index=index)
    clipping = payload.get("clip") is True or payload.get("clipOutliers") is True
    clipped = _clip_series(result.series, cells, periods) if clipping else result.series
    selected = result.anchor_index
    anchor = periods[selected] if selected is not None and 0 <= selected < len(periods) else None
    lines = []
    for i, ((entity, metric), records) in enumerate(cells.items()):
        name = str(i)
        plotted = result.series.get(name, [None] * len(periods))
        transformed = _series_display(plotted, mode)
        display = (
            _series_display(clipped[name], mode) if clipping and name in clipped else transformed
        )
        excluded = result.excluded.get(name)
        note = notes.get(name, excluded)
        line: dict[str, Any] = {"entity": entity, "metric": metric, "rawValues": raw[name]}
        line.update(note=note, displayValues=display, excludedFromTransform=excluded is not None)
        line["transformedValues"] = transformed
        for field in ("unit", "origin"):
            line[field + "s"] = [records.get(p, {}).get(field) for p in periods]
        by_period = {p: dict(records[p], period=p, metric=metric) for p in periods if p in records}
        operands = list(by_period.values())
        formula = "Published financial series"
        if fractions := result.exact_fractions.get(name):
            if not presentation:
                line["transformedValues"] = [_rounded_fraction(f) if f else None for f in fractions]
            operands = [
                dict(by_period[p], **(f or {}))
                for p, f in zip(periods, fractions, strict=True)
                if p in by_period
            ]
            line["exactFractions"], formula = fractions, mode
        if operands:
            line["traceId"] = trace({"formula": formula, "entity": entity, "operands": operands})
        lines.append(line)
    return {"periods": periods, "anchorPeriod": anchor, "series": lines}


def _rounded_fraction(parts: analytics.FractionTrace) -> str:
    exact = Fraction(int(parts["exactNumerator"]), int(parts["exactDenominator"]))
    return str(analytics._rounded(exact))


def _metric_fields(row: Row, period: str | None) -> dict[str, tuple[str, str]]:
    """Each comparable field the row carries: matching id -> (result key, field as spelt).

    The row's own keys are enumerated, so a ratio the vocabulary does not list is still compared.
    Rows are matched on the registry id, so `rv.zSpread` and `rv.z_spread` are one field.
    CP-1 ratio results use the stated metric key used in the Workbench rows."""
    cp1 = _mapping(row.get("cp1"))
    dated = _mapping(cp1.get("ratios")).get(period) if period else cp1.get("ratio")
    cells = _mapping(_mapping(row.get("ratios")).get(period, dated))
    fields = set(row) | {f"rv.{k}" for k in _mapping(row.get("rv"))}
    fields.update(f"cp1.ratio.{key}" for key in cells)
    fields.update(f"cp2.factor.{key}" for key in _mapping(row.get("factors")))
    fields.update(("rec.credit_score", "rec.valuation_score"))
    result = {"rating.rank": ("rating.rank", "rating.rank")}
    for field in sorted(fields, reverse=True):
        if issuer_field(field) and (qe._is_numeric_field(field) or field.startswith("rv.")):
            spec = qe._spec_of(field)
            matching = spec.id if spec is not None else field
            shown = (
                f"cp1.ratio.{spec.row_keys[0]}"
                if spec is not None and spec.row_path == "cp1.ratio"
                else matching
            )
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
        if shown.startswith(("cp2.factor.", "rec.")):
            score = shown.rsplit(".", 1)[1].removesuffix("_score")
            deltas[f"cp2.scores.{score}"] = deltas[shown]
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
    if value is None and not issuer_field(field):
        spec = qe._spec_of(field)
        keys = spec.row_keys if spec is not None else (field[3:],)
        return next((row[key] for key in keys if key in row), None)
    if field not in qe._RV_SIZE_FIELDS or qe._number(value) is None:
        return value
    if size_unit := row.get("sizeUnit"):
        return f"{value} {size_unit}"
    units = _mapping(row.get("units"))
    extra = str(units.get(field) or units.get("rv.Size") or units.get("rv.size") or "").strip()
    if not extra:
        return value
    ccy = (qe.field_unit(row, field, period) or "").strip().upper()
    kind, code, scale = statements._unit(extra, ccy)
    unit = f"{code} {scale or ''}".strip() if kind == "money" and code else extra
    return f"{value} {unit}"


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
