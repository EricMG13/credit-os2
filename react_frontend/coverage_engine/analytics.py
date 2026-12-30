"""Ruled Coverage calculations on comparable, exact observations."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from fractions import Fraction
from statistics import median, quantiles
from typing import Any, Literal

from deploy_workflow.prose_checks import ISO_4217
from deploy_workflow.rv_dimensions import finite, tranche_order
from deploy_workflow.valuation_engine import (
    InstrumentDto,
    PeerCohortDto,
    PrimaryTalkRangeDto,
    ValuationResultDto,
    build_peer_cohort,
    value_instrument,
)

type CohortKey = tuple[str | None, ...]
type Series = dict[str, list[Decimal | None]]
type Observation = tuple[str, Decimal | None, CohortKey | None]
type SeriesMode = Literal["raw", "indexed", "pct_change"]
type Scorecard = Mapping[str, int | str | None]
type FractionTrace = dict[str, str]


def _rounded(value: Fraction, places: int = 2) -> Decimal:
    magnitude = int(abs(value) * 10**places + Fraction(1, 2))
    return Decimal(f"{-magnitude if value < 0 else magnitude}e-{places}")


def _decimal(value: Fraction) -> Decimal:
    numerator = Decimal(value.numerator)
    # The denominator's bit length bounds the decimal scale for terminating fractions.
    precision = max(28, numerator.adjusted() + value.denominator.bit_length() + 2)
    return Context(prec=precision).divide(numerator, Decimal(value.denominator))


def _group_values[K, V](items: Iterable[tuple[K, V]]) -> dict[K, set[V]]:
    grouped: dict[K, set[V]] = {}
    for key, value in items:
        grouped.setdefault(key, set()).add(value)
    return grouped


@dataclass(frozen=True)
class CohortStats:
    count: int
    min: Decimal
    q1: Decimal
    median: Decimal
    q3: Decimal
    max: Decimal
    cohort_key: CohortKey
    excluded: tuple[tuple[str, str], ...]
    operands: tuple[dict[str, Any], ...]


type CohortEvaluation = tuple[CohortStats | None, int, tuple[tuple[str, str], ...]]


def cohort_quartiles(
    observations: Sequence[Observation], *, cohort_key: CohortKey, min_count: int = 3
) -> CohortStats | None:
    return evaluate_cohort(observations, cohort_key=cohort_key, min_count=min_count)[0]


def evaluate_cohort(
    observations: Sequence[Observation], *, cohort_key: CohortKey, min_count: int = 3
) -> CohortEvaluation:
    groups = _group_values(
        (issuer, value if finite(value) else None)
        for issuer, value, key in observations
        if key == cohort_key
    )
    valid: dict[str, Decimal] = {}
    excluded = {issuer: "Mismatched cohort" for issuer, _, key in observations if key != cohort_key}
    for issuer, values in groups.items():
        value = next(iter(values))
        if len(values) > 1:
            excluded[issuer] = "Conflicting issuer observations"
        elif value is None:
            excluded[issuer] = "Missing finite value"
        else:
            valid[issuer] = value
    n, gaps = len(valid), tuple(sorted((k, v) for k, v in excluded.items() if k not in valid))
    if n < max(3, min_count):
        return None, n, gaps
    ordered = sorted(map(Fraction, valid.values()))
    half = n // 2
    five = (
        ordered[0],
        median(ordered[:half]),
        median(ordered),
        median(ordered[-half:]),
        ordered[-1],
    )
    operands = tuple({"issuerKey": k, "value": v} for k, v in sorted(valid.items()))
    lo, q1, mid, q3, hi = map(_decimal, five)
    return CohortStats(n, lo, q1, mid, q3, hi, cohort_key, gaps, operands), n, gaps


@dataclass(frozen=True)
class FactorMean:
    factor: str
    value: Decimal | None
    scored: int
    total: int
    exact_fraction: FractionTrace | None = None


def _keyed_scorecard(
    row: Scorecard | tuple[str, Scorecard], index: int
) -> tuple[str | int, Scorecard]:
    if isinstance(row, tuple):
        return row
    key = row.get("issuer_key") or row.get("key")
    return (key if isinstance(key, str) else index), row


def scorecard_factor_means(
    issuer_scores: Sequence[Scorecard | tuple[str, Scorecard]],
    *,
    factor_keys: Sequence[str],
    min_count: int = 3,
) -> dict[str, FactorMean]:
    rows = [_keyed_scorecard(row, i) for i, row in enumerate(issuer_scores)]
    result = {}
    for factor in factor_keys:
        groups = _group_values(
            (key, v if type(v := row.get(factor)) is int and 1 <= v <= 5 else None)
            for key, row in rows
        )
        scores = [
            v for values in groups.values() if len(values) == 1 for v in values if v is not None
        ]
        n, total = len(scores), sum(scores)
        mean, trace = None, None
        if n >= max(3, min_count):
            mean = _rounded(Fraction(total, n))
            trace = exact_fraction_trace(Decimal(total), Decimal(n))
        result[factor] = FactorMean(factor, mean, n, len(groups), trace)
    return result


def exact_fraction_trace(numerator: Decimal, denominator: Decimal) -> FractionTrace:
    if not finite(numerator) or not finite(denominator) or denominator == 0:
        raise ValueError("Fraction requires bounded finite operands and a nonzero denominator")
    return _fraction_parts(Fraction(numerator) / Fraction(denominator))


def _fraction_parts(value: Fraction) -> FractionTrace:
    return {"exactNumerator": str(value.numerator), "exactDenominator": str(value.denominator)}


def bid_ask_spread(bid: Decimal | None, ask: Decimal | None) -> Decimal | None:
    return _rounded(Fraction(ask) - Fraction(bid)) if finite(bid) and finite(ask) else None


@dataclass(frozen=True)
class SeriesTransformResult:
    mode: str
    anchor_index: int | None
    series: Series
    excluded: dict[str, str]
    clipped_series: Series | None
    clip_bounds: tuple[Decimal, Decimal] | None
    exact_fractions: dict[str, list[FractionTrace | None]] = field(default_factory=dict)


class SeriesModeError(ValueError):
    """The requested series transform is unsupported."""


def transform_series(
    series_map: Mapping[str, Sequence[Decimal | None]],
    *,
    mode: SeriesMode = "raw",
    anchor_index: int | None = None,
    clip_p5_p95: bool = False,
) -> SeriesTransformResult:
    if mode not in ("raw", "indexed", "pct_change"):
        raise SeriesModeError(f"unsupported mode: {mode!r}")
    if anchor_index is True or anchor_index is False:
        raise ValueError("anchor_index cannot be a boolean")
    series: Series = {}
    excluded: dict[str, str] = {}
    traces: dict[str, list[FractionTrace | None]] = {}
    if mode != "raw" and anchor_index is None:
        periods = zip(*series_map.values(), strict=False)
        anchors = (i for i, row in enumerate(periods) if all(finite(v) and v > 0 for v in row))
        anchor_index = next(anchors, None)
    index = -1 if anchor_index is None else anchor_index
    for name, values in series_map.items():
        base = values[index] if 0 <= index < len(values) else None
        if mode == "raw":
            series[name] = [v if finite(v) else None for v in values]
        elif finite(base) and base > 0:
            start, places = (0, 1) if mode == "indexed" else (100, 2)
            scale = Fraction(100) / Fraction(base)
            points = [Fraction(v) * scale - start if finite(v) else None for v in values]
            series[name] = [_rounded(v, places) if v is not None else None for v in points]
            traces[name] = [_fraction_parts(v) if v is not None else None for v in points]
        else:
            reason = f"Missing or non-positive anchor at index {index}"
            excluded[name] = "No common positive anchor" if anchor_index is None else reason
    plotted = [v for line in series.values() for v in line if clip_p5_p95 and v is not None]
    if not plotted:
        return SeriesTransformResult(mode, anchor_index, series, excluded, None, None, traces)
    with localcontext(Context(prec=28, rounding=ROUND_HALF_UP)):
        cuts = quantiles(plotted, n=20, method="inclusive")
    low, high = cuts[0], cuts[-1]
    clipped = {
        name: [min(high, max(low, v)) if v is not None else None for v in line]
        for name, line in series.items()
    }
    return SeriesTransformResult(mode, anchor_index, series, excluded, clipped, (low, high), traces)


@dataclass(frozen=True)
class BenchmarkTranche:
    issuer_key: str
    tranche_id: str
    seniority_group: str
    tenor_bucket: str | None
    rating_bucket: str
    currency: str
    measure_id: str
    value: Decimal | None
    size: Decimal | None = None
    seniority_rank: int = 99
    size_currency: str | None = None


@dataclass(frozen=True)
class IndexBenchmark:
    index_name: str
    currency: str
    measure_id: str
    value: Decimal | None


@dataclass(frozen=True)
class DynamicBenchmarkResult:
    peer_issuer_count: int
    median: Decimal | None
    size_weighted_mean: Decimal | None
    differential_bps: Decimal | None
    index_differentials_bps: dict[str, Decimal]
    unit_conversion_note: str | None
    gap_reason: str | None
    operands: tuple[dict[str, Any], ...]
    size_weighted_mean_fraction: FractionTrace | None = None


_BPS = {"mid_ytm": 100, "ytw": 100, "mid_3y_dm": 1, "oas": 1, "z_spread": 1}


def _canonical_measure(measure_id: str) -> str:
    return "z_spread" if measure_id == "zSpread" else measure_id


def _grain(p: BenchmarkTranche) -> tuple[str | None, ...] | None:
    grain = (
        p.seniority_group,
        p.tenor_bucket,
        p.rating_bucket,
        p.currency,
        _canonical_measure(p.measure_id),
    )
    return grain if all(isinstance(part, str) and part.strip() for part in grain) else None


def _fraction_trace(value: Fraction) -> FractionTrace | None:
    return _fraction_parts(value) if value != _decimal(value) else None


def cohort_valuation(
    subject: InstrumentDto,
    universe: Sequence[InstrumentDto],
    talk: PrimaryTalkRangeDto | None = None,
) -> tuple[PeerCohortDto, ValuationResultDto]:
    """Return a per-tranche valuation with its issuer-balanced reference cohort."""
    cohort = build_peer_cohort(subject, universe)
    return cohort, value_instrument(subject, cohort, talk)


def dynamic_benchmark(
    target: BenchmarkTranche,
    peers: Sequence[BenchmarkTranche],
    *,
    index_benchmarks: Sequence[IndexBenchmark] = (),
) -> DynamicBenchmarkResult:
    grain = _grain(target)
    measure = _canonical_measure(target.measure_id)
    factor = _BPS.get(measure) if grain is not None else None
    if factor is None or target.currency not in ISO_4217 or not finite(target.value):
        gap = "Missing or invalid benchmark comparability dimensions or target value"
        return DynamicBenchmarkResult(0, None, None, None, {}, None, gap, ())
    note = "Yield differential converted from % to bps (x 100)." if factor == 100 else None
    reference = Fraction(target.value)
    indices = {
        idx.index_name: _rounded((reference - Fraction(idx.value)) * factor, 1)
        for idx in index_benchmarks
        if all(
            isinstance(part, str) and part.strip()
            for part in (idx.index_name, idx.currency, idx.measure_id)
        )
        if idx.currency == target.currency and _canonical_measure(idx.measure_id) == measure
        if finite(idx.value)
    }
    reps: dict[str, BenchmarkTranche] = {}
    for peer in sorted(peers, key=lambda p: tranche_order(p.size, p.seniority_rank, p.tranche_id)):
        if peer.issuer_key != target.issuer_key and _grain(peer) == grain and finite(peer.value):
            reps.setdefault(peer.issuer_key, peer)
    operands = tuple(asdict(peer) for peer in reps.values())
    count = len(reps)
    if count < 3:
        gap = "Fewer than three peer issuers"
        return DynamicBenchmarkResult(count, None, None, None, indices, note, gap, operands)
    middle = median(Fraction(peer.value) for peer in reps.values() if finite(peer.value))
    weighted = [
        (Fraction(peer.size), Fraction(peer.value))
        for peer in reps.values()
        if finite(peer.size) and peer.size > 0 and finite(peer.value)
        if peer.size_currency in (None, target.currency)
    ]
    mean, trace = None, None
    if len(weighted) == count:
        weight = sum((w for w, _ in weighted), Fraction())
        total = sum((w * v for w, v in weighted), Fraction())
        weighted_mean = total / weight
        mean, trace = _rounded(weighted_mean), _fraction_trace(weighted_mean)
    mid, diff = _decimal(middle), _rounded((reference - middle) * factor, 1)
    return DynamicBenchmarkResult(count, mid, mean, diff, indices, note, None, operands, trace)


@dataclass(frozen=True)
class OlsResult:
    eligible: bool
    count: int
    slope: Decimal | None
    intercept: Decimal | None
    r_squared: Decimal | None
    r_squared_display: str | None
    reason: str | None


def ols_fit(points: Sequence[tuple[str, Decimal, Decimal]], *, enabled: bool = False) -> OlsResult:
    if not enabled:
        return OlsResult(False, 0, None, None, None, None, "OLS disabled by default")
    groups = _group_values(
        (k, (Fraction(x), Fraction(y)) if finite(x) and finite(y) else None) for k, x, y in points
    )
    distinct = [pt for pts in groups.values() if len(pts) == 1 for pt in pts if pt is not None]
    n = len(distinct)
    if n < 5:
        return OlsResult(False, n, None, None, None, None, "Fewer than five distinct issuers")
    xs, ys = zip(*distinct, strict=True)
    x_bar, y_bar = sum(xs, Fraction()) / n, sum(ys, Fraction()) / n
    xx = sum((x - x_bar) ** 2 for x in xs)
    yy = sum((y - y_bar) ** 2 for y in ys)
    if not xx:
        return OlsResult(False, n, None, None, None, None, "Constant X")
    if not yy:
        return OlsResult(True, n, Decimal("0.00"), _decimal(y_bar), None, "N/A (constant Y)", None)
    xy = sum((x - x_bar) * (y - y_bar) for x, y in distinct)
    slope = xy / xx
    r2 = xy**2 / (xx * yy)
    shown = "<0.01" if 0 < r2 < Fraction(1, 200) else str(_rounded(r2))
    intercept = _decimal(y_bar - slope * x_bar)
    return OlsResult(True, n, _decimal(slope), intercept, _decimal(r2), shown, None)
