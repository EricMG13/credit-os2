"""D-MOD3-002 / T-MOD3-027-B02: a CP-3D spread written as a percentage is held to its place."""

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts_cp3d import _by_figure, _handoff


def test_percent_spread_tolerance() -> None:
    # SYNTHETIC. Par bond, coupon 6.00%, 5 years: yield 6.00%. Spread over 3.97% = 203 bps.
    # `2.0%` is 200 bps shown to one place of a percent (10 bps), so 203 is within it.
    doc = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| N1 | Alpha | EUR | 6.00% | 5y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| N1 | 100.00 | 6.00% | 2.0% | 4.2 | 3.97% | OBS-1 |"],
    )
    spread = _by_figure(ms.run("CP-3D", doc))["Spread"]
    assert spread.status == "agreed", (spread.status, spread.stated, spread.tolerance)
    assert not [issue for issue in ms.issues("CP-3D", doc) if "Spread" in issue]


def _spread(cell: str):
    doc = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| N1 | Alpha | EUR | 6.00% | 5y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=[f"| N1 | 100.00 | 6.00% | {cell} | 4.2 | 3.97% | OBS-1 |"],
    )
    return _by_figure(ms.run("CP-3D", doc))["Spread"]


def test_percent_spread_still_disagrees_beyond_its_place() -> None:
    # Hand: 203 bps. `1.8%` is 23 bps away at a 10 bps place; `2.15%` 12 bps at a 1 bps place.
    for cell, stated in (("1.8%", "1.8"), ("2.15%", "2.15")):
        spread = _spread(cell)
        assert (spread.status, spread.stated, spread.unit) == ("disagreed", stated, "%")
        assert abs(spread.recomputed - 2.03) < 0.001
    assert _spread("2.03%").status == "agreed"


def test_bps_spread_is_judged_in_bps_as_before() -> None:
    agreed, wrong = _spread("203 bps"), _spread("200 bps")
    assert (agreed.status, wrong.status, wrong.unit) == ("agreed", "disagreed", "bps")


def test_percent_spread_feeds_breakeven_in_bps() -> None:
    # No benchmark yield: T3E.5 takes the stated spread. Hand: 200 bps / (1 - 40%) = 3.33%.
    doc = _handoff(
        conventions="Day count: ACT/365F\nCompounding: semi-annual\nSettlement: coupon-date",
        t3e1_rows=["| N1 | Alpha | EUR | 6.00% | 5y | Senior | BBG | 2025-06-15 | mid | Fresh |"],
        t3e2_rows=["| N1 | 100.00 | 6.00% | 2.00% | 4.2 | Not supplied: none | OBS-1 |"],
        t3e5_rows=["| N1 | Static | 1y | 40% | T3E.2 | 3.33% annual | S1 | S2 |"],
    )
    found = [o for o in ms.run("CP-3D", doc) if o.register == "T3E.5"]
    assert [o.status for o in found] == ["agreed"], [(o.status, o.reason) for o in found]
