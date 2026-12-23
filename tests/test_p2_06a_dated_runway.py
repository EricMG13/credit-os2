"""Hand-calculated edge cases for the dated runway."""

from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext

import pytest

from deploy_workflow.owners.cpos_facilities import DatedRunwayInput, dated_runway

BASE_CASE: DatedRunwayInput = {
    "issuer_id": "runway-subject",
    "run_folder": "synthetic-runway",
    "currency": "USD",
    "unit": "millions",
    "case_name": "Baseline",
    "opening_cash": Decimal(60),
    "quarterly_fcf": ((date(2028, 6, 30), Decimal(2)), (date(2028, 3, 31), Decimal(5))),
    "dated_capex": ((date(2028, 3, 31), Decimal(8)),),
    "maturities": (
        (date(2028, 7, 1), Decimal(999)),
        (date(2028, 4, 10), Decimal(3)),
        (date(2028, 3, 31), Decimal(10)),
        (date(2028, 3, 21), Decimal(25)),
    ),
    "revolver_available": Decimal(50),
    "revolver_rate": Decimal("0.0365"),
    "minimum_cash": Decimal(30),
}


def test_same_day_capex_and_maturity_are_netted_before_the_fcf_sweep() -> None:
    runway = dated_runway(**BASE_CASE)

    march, june = runway.periods
    assert (march.period_end_date, june.period_end_date) == ("2028-03-31", "2028-06-30")
    first_draw, second_draw = runway.intraperiod_events
    assert first_draw.event_date == first_draw.quarter_end_date == "2028-03-31"
    assert "capex" in first_draw.description.lower()
    assert "maturity" in first_draw.description.lower()
    with localcontext(prec=1):
        assert first_draw.cash_before_draw == Decimal("17.0000")  # 60 - 25 - 8 - 10
    assert first_draw.draw_amount == Decimal("13.0000")
    assert "cash_before_draw" not in first_draw.to_dict()
    assert len(first_draw.to_dict()) == 7
    assert replace(first_draw, minimum_liquidity_threshold=None).cash_before_draw is None
    assert (march.cash_interest, march.revolver_drawn) == (Decimal("0.0000"), Decimal("8.0000"))
    assert second_draw.event_date == "2028-04-10"
    assert second_draw.draw_amount == Decimal("3.0000")
    # ACT/365: 8 x 0.0001 x 91 days plus 3 x 0.0001 x 81 days, even in a leap year.
    assert (june.cash_interest, june.revolver_drawn) == (Decimal("0.0971"), Decimal("9.0971"))
    assert (june.ending_cash, june.revolver_available) == (Decimal("30.0000"), Decimal("40.9029"))
    assert june.total_liquidity == Decimal("70.9029")


def test_capex_shortfall_draws_and_accrues_interest_from_payment_date() -> None:
    case: DatedRunwayInput = {
        **BASE_CASE,
        "opening_cash": Decimal(30),
        "quarterly_fcf": ((date(2028, 3, 31), Decimal(1)),),
        "dated_capex": ((date(2028, 3, 21), Decimal(10)),),
        "maturities": (),
        "revolver_available": Decimal(8),
    }

    runway = dated_runway(**case)

    (event,) = runway.intraperiod_events
    assert event.event_date == runway.first_breach_date == "2028-03-21"
    assert event.quarter_end_date == "2028-03-31"
    assert "capex" in event.description.lower()
    assert event.cash_before_draw == Decimal("20.0000")
    assert event.draw_amount == Decimal("10.0000")
    assert event.projected_available_liquidity == Decimal("-2.0000")
    assert event.breaches_minimum is True
    (march,) = runway.periods
    # Ten days of ACT/365 interest cost 0.01. The remaining 0.99 of FCF repays the draw.
    assert march.cash_interest == Decimal("0.0100")
    assert march.revolver_drawn == Decimal("9.0100")
    assert march.ending_cash == Decimal("30.0000")


def test_quarter_end_fcf_shortfall_draws_after_interest() -> None:
    case: DatedRunwayInput = {
        **BASE_CASE,
        "opening_cash": Decimal(30),
        "quarterly_fcf": ((date(2028, 3, 31), Decimal(-6)), (date(2028, 6, 30), Decimal(0))),
        "dated_capex": (),
        "maturities": (),
        "revolver_available": Decimal(5),
    }

    runway = dated_runway(**case)

    first, second = runway.intraperiod_events
    assert first.event_date == first.quarter_end_date == runway.first_breach_date == "2028-03-31"
    assert "quarter-end" in first.description.lower()
    assert first.cash_before_draw == Decimal("24.0000")
    assert first.draw_amount == Decimal("6.0000")
    assert first.projected_available_liquidity == Decimal("-1.0000")
    assert first.breaches_minimum is True
    march, june = runway.periods
    assert march.cash_interest == Decimal("0.0000")
    assert march.ending_cash == Decimal("30.0000")
    # The March draw accrues for 91 days. June FCF is zero, so only interest needs funding.
    assert second.event_date == second.quarter_end_date == "2028-06-30"
    assert second.draw_amount == june.cash_interest == Decimal("0.0546")
    assert june.revolver_drawn == Decimal("6.0546")
    assert june.ending_cash == Decimal("30.0000")


def test_first_breach_uses_cumulative_required_draws_in_date_order() -> None:
    case: DatedRunwayInput = {
        **BASE_CASE,
        "opening_cash": Decimal(30),
        "dated_capex": (),
        "quarterly_fcf": ((date(2028, 6, 30), Decimal(0)),),
        "maturities": (
            (date(2028, 4, 3), Decimal(3)),
            (date(2028, 4, 1), Decimal(5)),
            (date(2028, 4, 2), Decimal(1)),
        ),
        "revolver_available": Decimal(5),
        "revolver_rate": Decimal(0),
    }

    runway = dated_runway(**case)

    assert runway.first_breach_date == "2028-04-02"
    assert [event.projected_available_liquidity for event in runway.intraperiod_events] == [
        Decimal("0.0000"),
        Decimal("-1.0000"),
        Decimal("-4.0000"),
    ]
    assert [event.breaches_minimum for event in runway.intraperiod_events] == [False, True, True]
    (june,) = runway.periods
    assert (june.revolver_drawn, june.revolver_available) == (Decimal("9.0000"), Decimal("0.0000"))


def test_rounding_does_not_change_the_cash_carried_forward() -> None:
    case: DatedRunwayInput = {
        **BASE_CASE,
        "opening_cash": Decimal(0),
        "minimum_cash": Decimal(0),
        "dated_capex": (),
        "maturities": (),
        "quarterly_fcf": (
            (date(2028, 3, 31), Decimal("1.2344501")),
            (date(2028, 6, 30), Decimal("0.0000501")),
        ),
    }

    with localcontext(prec=5, rounding=ROUND_HALF_UP):
        runway = dated_runway(**case)

    # June adds 0.0000501 to 1.2344501. Carrying March's display would give 1.2346.
    assert [period.to_dict()["ending_cash"] for period in runway.periods] == ["1.2345", "1.2345"]


def test_duplicate_quarter_ends_cannot_apply_two_sweeps() -> None:
    case = BASE_CASE.copy()
    quarter_end = date(2028, 6, 30)
    case["quarterly_fcf"] = ((quarter_end, Decimal(1)), (quarter_end, Decimal(2)))

    with pytest.raises(ValueError, match="distinct quarter ends"):
        dated_runway(**case)
