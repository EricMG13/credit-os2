"""Independent frozen answer key for PR 2C-2a: Ruled Decimal Analytics."""

from __future__ import annotations

from decimal import Decimal

from react_frontend.coverage_engine import analytics as an


def test_spec7_6_indexed_anchor_repeating_fraction_and_p5_p95_clip() -> None:
    series = {
        "s1": [Decimal(0), Decimal(5), Decimal(10)],
        "s2": [Decimal(2), Decimal(4), Decimal(6)],
    }
    explicit = an.transform_series(series, mode="indexed", anchor_index=0)
    assert explicit.excluded.get("s1")
    assert explicit.series["s2"] == [Decimal("100.0"), Decimal("200.0"), Decimal("300.0")]
    auto = an.transform_series(series, mode="indexed")
    assert auto.anchor_index == 1
    assert auto.series["s1"] == [Decimal("0.0"), Decimal("100.0"), Decimal("200.0")]
    assert an.exact_fraction_trace(Decimal(1), Decimal(3)) == {
        "exactNumerator": "1",
        "exactDenominator": "3",
    }
    assert an.bid_ask_spread(Decimal("98.25"), Decimal("99.00")) == Decimal("0.75")
    clip_in = {"a": [Decimal(str(x)) for x in [1, 10, 11, 12, 13, 14, 15, 16, 17, 1000]]}
    clipped = an.transform_series(clip_in, mode="raw", clip_p5_p95=True)
    assert clipped.series["a"][-1] == Decimal(1000)
    assert clipped.clipped_series is not None and clipped.clipped_series["a"][-1] < Decimal(1000)


def test_d13_dynamic_benchmark_and_d9_ols() -> None:
    target = an.BenchmarkTranche(
        "self", "t0", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("6.50"), Decimal(500), 1
    )
    peers = [
        an.BenchmarkTranche(
            "self", "t0b", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("9.00"), Decimal(900), 1
        ),
        an.BenchmarkTranche(
            "p1", "p1a", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("5.00"), Decimal(200), 1
        ),
        an.BenchmarkTranche(
            "p1", "p1b", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("6.00"), Decimal(600), 1
        ),
        an.BenchmarkTranche(
            "p2", "p2a", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("6.00"), Decimal(400), 1
        ),
        an.BenchmarkTranche(
            "p3", "p3a", "1L", "3-5Y", "B", "USD", "mid_ytm", Decimal("6.00"), Decimal(500), 1
        ),
        an.BenchmarkTranche(
            "p4", "p4a", "1L", "3-5Y", "B", "USD", "oas", Decimal(300), Decimal(500), 1
        ),
    ]
    idx_bad = an.IndexBenchmark("US HY", "", "mid_ytm", Decimal("6.10"))
    idx_ok = an.IndexBenchmark("US HY USD", "USD", "mid_ytm", Decimal("6.00"))
    res = an.dynamic_benchmark(target, peers, index_benchmarks=(idx_bad, idx_ok))
    assert res.peer_issuer_count == 3 and res.median == Decimal("6.00")
    assert res.differential_bps == Decimal("50.0")
    assert res.size_weighted_mean == Decimal("6.00")
    assert "US HY" not in res.index_differentials_bps
    assert res.index_differentials_bps["US HY USD"] == Decimal("50.0")

    pts4 = [(f"i{k}", Decimal(k), Decimal(k * 2)) for k in range(1, 5)]
    pts5_const = [(f"i{k}", Decimal(k), Decimal(5)) for k in range(1, 6)]
    pts5_lin = [(f"i{k}", Decimal(k), Decimal(2 * k + 1)) for k in range(1, 6)]
    assert an.ols_fit(pts5_lin, enabled=False).eligible is False
    assert an.ols_fit(pts4, enabled=True).eligible is False
    const_fit = an.ols_fit(pts5_const, enabled=True)
    assert const_fit.eligible is True and const_fit.r_squared_display == "N/A (constant Y)"
    lin_fit = an.ols_fit(pts5_lin, enabled=True)
    assert (
        lin_fit.eligible is True
        and lin_fit.slope == Decimal("2.00")
        and lin_fit.r_squared == Decimal("1.00")
    )
