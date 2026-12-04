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
