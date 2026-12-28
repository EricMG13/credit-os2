"""30D frozen dated-liquidity examples. Expected amounts come from FX-10, Rev 5."""

from datetime import date
from decimal import Decimal

from deploy_workflow.owners import cp2g
from deploy_workflow.owners.cpos_facilities import (
    DatedLiquidityInput,
    DatedLiquidityResult,
    UndatedReceipt,
    evaluate_dated_liquidity,
)

JUNE = "2027-06-30"
MATURITY = "2027-09-15"
SEPTEMBER = "2027-09-30"
JUNE_CAPEX = (date.fromisoformat(JUNE), Decimal(10))
SEPTEMBER_CAPEX = (date(2027, 9, 1), Decimal(10))

BASE: DatedLiquidityInput = {
    "currency": "USD",
    "unit": "millions",
    "opening_cash": Decimal(120),
    "revolver_available": Decimal(50),
    "revolver_rate": Decimal("0.06"),
    "minimum_cash": Decimal(30),
    "quarterly_fcf": (
        (date(2027, 3, 31), Decimal(15)),
        (date.fromisoformat(JUNE), Decimal(10)),
        (date.fromisoformat(SEPTEMBER), Decimal(5)),
    ),
    "maturities": ((date.fromisoformat(MATURITY), Decimal(150)),),
    "dated_capex": (),
}

STRESS: DatedLiquidityInput = {**BASE, "dated_capex": (JUNE_CAPEX, SEPTEMBER_CAPEX)}


def _trough(result: DatedLiquidityResult) -> tuple[str, ...]:
    event = result.dated_minimum
    assert event is not None
    assert event.event_date == MATURITY
    return (
        str(result.periods[1].ending_cash),
        str(event.cash_before_draw),
        str(event.draw_amount),
        str(event.projected_available_liquidity),
    )


def test_iq_30d_stress_and_baseline_exact_parity() -> None:
    """EX-K4-01/02/05/25."""
    stress = evaluate_dated_liquidity(**STRESS)
    assert _trough(stress) == ("135.0000", "-25.0000", "55.0000", "-5.0000")
    assert stress.first_breach_date == MATURITY
    assert str(stress.shortfall_amount) == "5.0000"
    assert stress.events[0].breaches_minimum is True
    base = evaluate_dated_liquidity(**BASE)
    assert _trough(base) == ("145.0000", "-5.0000", "35.0000", "15.0000")
    assert base.shortfall_amount is None
    assert base.first_breach_date is None
    assert base.events[0].breaches_minimum is False


def test_iq_30d_later_recovery_keeps_the_dated_shortfall() -> None:
    """EX-K4-03/04."""
    recovered: DatedLiquidityInput = {
        **STRESS,
        "quarterly_fcf": (*BASE["quarterly_fcf"][:2], (date.fromisoformat(SEPTEMBER), Decimal(80))),
    }
    result = evaluate_dated_liquidity(**recovered)
    assert result.first_breach_date == MATURITY
    assert str(result.shortfall_amount) == "5.0000"
    assert result.periods[-1].period_end_date == SEPTEMBER
    assert Decimal("54.86") <= result.periods[-1].ending_cash <= Decimal("54.88")


def test_iq_30d_missing_maturity_day_withholds_the_dated_projection() -> None:
    """EX-K4-06."""
    undated: DatedLiquidityInput = {**STRESS, "maturities": ((None, Decimal(150)),)}
    result = evaluate_dated_liquidity(**undated)
    assert result.timing_status == "missing_timing"
    assert result.first_breach_date is None
    assert result.shortfall_amount is None
    assert result.events == result.periods == ()
    assert "Timing is missing" in result.disclosures[0]


def test_iq_30d_undated_receipt_stays_outside_dated_cash() -> None:
    """EX-K4-07."""
    result = evaluate_dated_liquidity(
        **STRESS, undated_receipts=(UndatedReceipt("Unscheduled receipt", Decimal(80)),)
    )
    assert _trough(result) == ("135.0000", "-25.0000", "55.0000", "-5.0000")
    assert result.first_breach_date == MATURITY
    assert str(result.shortfall_amount) == "5.0000"
    (receipt,) = result.undated_receipts
    assert (receipt.label, str(receipt.amount), receipt.dated, receipt.date) == (
        "Unscheduled receipt",
        "80.0000",
        False,
        None,
    )


def test_iq_30d_missing_availability_preserves_draw_and_withholds_shortfall() -> None:
    """EX-K4-08."""
    unknown: DatedLiquidityInput = {**STRESS, "revolver_available": None}
    result = evaluate_dated_liquidity(**unknown)
    (event,) = result.events
    assert event.event_date == MATURITY
    assert str(event.draw_amount) == "55.0000"
    assert event.projected_available_liquidity is None
    assert event.shortfall_amount is None
    assert event.breaches_minimum is None
    assert result.revolver_availability_status == "missing"
    assert "Revolver availability is missing" in result.disclosures[0]


def test_iq_30d_exact_rounding_does_not_round_the_tie_twice() -> None:
    """EX-K4-26."""
    assert str(cp2g.quantize_4dp(Decimal("1.2344501"))) == "1.2345"
