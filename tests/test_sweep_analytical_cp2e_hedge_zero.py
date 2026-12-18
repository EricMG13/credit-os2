"""A missing hedge ratio leaves a known zero floating exposure at zero (ANALYTICAL-Q-034)."""

from decimal import Decimal as D

from deploy_workflow.owners import cp2e


def _sens(*, balance: D | None, rate_type: cp2e.RateType | None, hedge: D | None):
    ops = cp2e.Operands(
        total_debt=D(1000),
        ebitda=D(200),
        interest=D(50),
        fcf=D(80),
        facility_balance=balance,
        rate_type=rate_type,
    )
    return cp2e.derive_sensitivity(
        operands=ops, rate_shocks_bp=(D(100),), fx_shocks=(D("0.1"),), hedge_ratio=hedge
    )


def test_fixed_rate_zero_exposure_stays_zero_without_hedge_ratio() -> None:
    s = _sens(balance=D(600), rate_type="FIXED", hedge=None)
    assert (s.rate[0].gross.state, s.rate[0].gross.amount) == ("known", D(0))
    assert (s.rate[0].net.state, s.rate[0].net.amount) == ("known", D(0))
    assert (s.floating_after_hedge.state, s.floating_after_hedge.amount) == ("known", D(0))


def test_unknown_exposure_without_hedge_ratio_stays_missing() -> None:
    s = _sens(balance=None, rate_type=None, hedge=None)
    assert s.rate[0].net.state == "missing"
    assert s.floating_after_hedge.state == "missing"


def test_known_positive_exposure_without_hedge_ratio_stays_missing() -> None:
    s = _sens(balance=D(600), rate_type="FLOATING", hedge=None)
    assert s.rate[0].net.state == "missing"
    assert s.floating_after_hedge.state == "missing"
