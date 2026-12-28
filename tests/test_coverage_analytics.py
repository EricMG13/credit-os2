from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from deploy_workflow.rv_dimensions import finite
from react_frontend.coverage_engine import analytics as an

USD = ("FY", "2024-Q4", "consolidated", "percent", "USD")


def test_decimal_bounds_on_raw_series_and_traces() -> None:
    numbers = ["1e1000", "1e10000", "1e-10000", "NaN", "Infinity", "sNaN"]
    for value in (True, *map(Decimal, numbers)):
        assert not finite(value)
        result = an.transform_series({"a": [Decimal(1), value]}, clip_p5_p95=True)
        assert result.series == result.clipped_series == {"a": [Decimal(1), None]}
        with pytest.raises(ValueError):
            an.exact_fraction_trace(value, Decimal(1))
        with pytest.raises(ValueError):
            an.exact_fraction_trace(Decimal(1), value)
    with pytest.raises(ValueError):
        an.exact_fraction_trace(Decimal(1), Decimal(0))


def test_cohort_quartiles_preserve_midpoints_and_exclude_conflicts() -> None:
    data = ["1.01", "1.02", "1.03", "1.04"]
    rows = [(str(i), Decimal(v), USD) for i, v in enumerate(data)]
    rows += [("x", Decimal(100), USD), ("x", None, USD)]
    for observations in (rows, rows[::-1]):
        stats = an.cohort_quartiles(observations, cohort_key=USD)
        assert stats and stats.count == 4
        assert stats.excluded == (("x", "Conflicting issuer observations"),)
        actual = (stats.min, stats.q1, stats.median, stats.q3, stats.max)
        assert actual == tuple(map(Decimal, ("1.01", "1.015", "1.025", "1.035", "1.04")))
    odd = [(str(n), Decimal(n), USD) for n in (1, 2, 3, 20, 30)]
    stats = an.cohort_quartiles(odd, cohort_key=USD)
    assert stats and (stats.q1, stats.median, stats.q3) == (Decimal("1.50"), 3, 25)


def test_ols_exact_coefficients_and_order_independent_deduplication() -> None:
    points = [(str(i), Decimal(i), Decimal(f"0.00{i + 1}")) for i in range(5)]
    fit = an.ols_fit([*points, points[0]], enabled=True)
    assert fit.count == 5 and fit.slope == fit.intercept == Decimal(".001")
    assert fit.r_squared == Decimal(1) and fit.r_squared_display == "1.00"
    for y in (Decimal("NaN"), Decimal(2)):
        conflicting = [*points, ("0", Decimal(0), y)]
        for rows in (conflicting, conflicting[::-1]):
            fit = an.ols_fit(rows, enabled=True)
            assert not fit.eligible and fit.count == 4


@pytest.mark.parametrize(
    ("ys", "expected", "display"),
    [
        (("-16", "2", "3", "11", "0"), "0", "0.00"),
        (("-11", "2", "3", "11", "0"), "0.005", "0.01"),
    ],
)
def test_ols_r_squared_preserves_zero_and_half_up_boundary(
    ys: tuple[str, ...], expected: str, display: str
) -> None:
    points = [(str(i), Decimal(i == 4), Decimal(y)) for i, y in enumerate(ys)]
    fit = an.ols_fit(points, enabled=True)
    assert fit.r_squared == Decimal(expected)
    assert fit.r_squared_display == display


def test_ols_r_squared_keeps_calculation_precision_separate_from_display() -> None:
    above = [(str(i), Decimal(i), Decimal(y)) for i, y in enumerate((-3, 0, 0, 0, 2))]
    fit = an.ols_fit(above, enabled=True)
    assert fit.r_squared == Decimal("0.78125") and fit.r_squared_display == "0.78"


def test_ols_r_squared_displays_positive_values_that_round_to_zero() -> None:
    ys = ("100", "200", "100", "200", "100.1")
    below = [(str(i), Decimal(i), Decimal(y)) for i, y in enumerate(ys)]
    fit = an.ols_fit(below, enabled=True)
    assert fit.r_squared is not None and 0 < fit.r_squared < Decimal("0.005")
    assert fit.r_squared_display == "<0.01"


def _fraction(n: str, d: str) -> dict[str, str]:
    return {"exactNumerator": n, "exactDenominator": d}


def test_factor_means_and_transforms_retain_exact_fractions() -> None:
    scores = [("i", {"a": 2, "b": 2})] * 3
    assert an.scorecard_factor_means(scores, factor_keys=("a",))["a"].scored == 1
    scores += [("i", {"b": 4, "a": 2}), ("j", {"a": 1, "b": 1}), ("k", {"a": 1, "b": 2})]
    means = an.scorecard_factor_means(scores, factor_keys=("a", "b"))
    assert (means["a"].value, means["a"].scored, means["a"].total) == (Decimal("1.33"), 3, 3)
    assert means["a"].exact_fraction == _fraction("4", "3")
    assert means["b"].scored == 2 and means["b"].exact_fraction is None
    legacy = an.scorecard_factor_means([{"a": i} for i in (1, 2, 4)], factor_keys=("a",))
    assert legacy["a"].value == Decimal("2.33")
    series = {"a": [Decimal(3), Decimal(1), None]}
    indexed = an.transform_series(series, mode="indexed")
    changed = an.transform_series(series, mode="pct_change")
    assert indexed.exact_fractions["a"] == [_fraction("100", "1"), _fraction("100", "3"), None]
    assert changed.exact_fractions["a"] == [_fraction("0", "1"), _fraction("-200", "3"), None]
    assert changed.series["a"] == [Decimal(0), Decimal("-66.67"), None]


def test_d13_requires_comparable_grain_and_size_currency() -> None:
    target = an.BenchmarkTranche("self", "t", "1L", "3-5Y", "B", "EUR", "oas", Decimal(350))
    peers = [replace(target, issuer_key=k, size=Decimal(10)) for k in ("a", "b", "c")]
    fields = ("seniority_group", "tenor_bucket", "rating_bucket", "measure_id", "currency")
    for field in fields:
        invalid = "Unknown" if field == "currency" else " "
        edits = {field: invalid}
        index = an.IndexBenchmark("index", edits.get("currency", "EUR"), "oas", Decimal(300))
        result = an.dynamic_benchmark(
            replace(target, **edits), [replace(p, **edits) for p in peers], index_benchmarks=[index]
        )
        assert result.median is None and not result.index_differentials_bps
    result = an.dynamic_benchmark(target, [*peers[:2], replace(peers[2], size_currency="USD")])
    assert result.median == 350 and result.size_weighted_mean is None
    missing = replace(peers[0], tranche_id="z", size=None)
    negative = replace(missing, tranche_id="a", size=Decimal("-.5"))
    result = an.dynamic_benchmark(target, [negative, missing, *peers[1:]])
    assert any(o["issuer_key"] == "a" and o["tranche_id"] == "z" for o in result.operands)


def test_d13_withholds_benchmark_when_tenor_is_unstated() -> None:
    target = an.BenchmarkTranche("self", "t", "1L", None, "B", "EUR", "oas", Decimal(350))
    result = an.dynamic_benchmark(target, [])
    assert result.median is None and result.gap_reason


@pytest.mark.parametrize(
    ("measure", "target_value", "peer_values", "median", "diff_bps"),
    [
        ("oas", "300.615", ("300.12", "300.13", "301.00", "302.00"), "300.565", "0.1"),
        ("mid_ytm", "6.13", ("6.12", "6.13", "6.20", "6.30"), "6.165", "-3.5"),
        ("mid_ytm", "6.13", ("6.12", "6.13", "6.12", "6.30"), "6.125", "0.5"),
    ],
)
def test_d13_median_and_differential_use_the_exact_midpoint(
    measure: str, target_value: str, peer_values: tuple[str, ...], median: str, diff_bps: str
) -> None:
    target = an.BenchmarkTranche(
        "self", "t", "1L", "3-5Y", "B", "USD", measure, Decimal(target_value)
    )
    peers = [
        replace(target, issuer_key=str(i), value=Decimal(v)) for i, v in enumerate(peer_values)
    ]
    result = an.dynamic_benchmark(target, peers)
    assert result.median == Decimal(median)
    assert result.differential_bps == Decimal(diff_bps)


def test_transform_series_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="unsupported mode: 'percent'"):
        an.transform_series({"a": [Decimal(1)]}, mode="percent")


@pytest.mark.parametrize("anchor_index", [False, True])
def test_transform_series_rejects_boolean_anchor(anchor_index: bool) -> None:
    with pytest.raises(ValueError, match="anchor_index"):
        an.transform_series(
            {"a": [Decimal(1), Decimal(2)]}, mode="indexed", anchor_index=anchor_index
        )


@pytest.mark.parametrize(
    ("target_measure", "alias"), [("z_spread", "zSpread"), ("zSpread", "z_spread")]
)
def test_d13_matches_z_spread_alias_but_excludes_oas(target_measure: str, alias: str) -> None:
    target = an.BenchmarkTranche(
        "self", "t", "1L", "3-5Y", "B", "USD", target_measure, Decimal(350)
    )
    peers = [
        replace(target, issuer_key=str(i), measure_id=measure, value=Decimal(value))
        for i, (measure, value) in enumerate(
            ((target_measure, 300), (alias, 320), (alias, 330), ("oas", 200))
        )
    ]
    indices = [
        an.IndexBenchmark("Z", "USD", alias, Decimal(300)),
        an.IndexBenchmark("OAS", "USD", "oas", Decimal(200)),
    ]
    result = an.dynamic_benchmark(target, peers, index_benchmarks=indices)
    assert result.peer_issuer_count == 3 and result.median == Decimal(320)
    assert result.index_differentials_bps == {"Z": Decimal("50.0")}
    assert {operand["measure_id"] for operand in result.operands} == {target_measure, alias}


def test_d13_size_weighted_mean_retains_a_repeating_fraction() -> None:
    target = an.BenchmarkTranche("self", "t", "1L", "3-5Y", "B", "USD", "oas", Decimal(350))
    peers = [
        replace(target, issuer_key=str(i), value=Decimal(value), size=Decimal(100))
        for i, value in enumerate((300, 300, 301))
    ]
    result = an.dynamic_benchmark(target, peers)
    assert result.size_weighted_mean == Decimal("300.33")
    assert result.size_weighted_mean_fraction == _fraction("901", "3")

    terminating = an.dynamic_benchmark(target, [*peers[:2], replace(peers[2], size=Decimal(120))])
    assert terminating.size_weighted_mean == Decimal("300.38")
    assert terminating.size_weighted_mean_fraction is None
    missing = an.dynamic_benchmark(target, [*peers[:2], replace(peers[2], size=None)])
    assert missing.size_weighted_mean is missing.size_weighted_mean_fraction is None
