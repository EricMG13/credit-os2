"""AE-7 sealed answer key: the dated Q3 2027 liquidity trough and exact 38-digit parity.

Every expected figure is worked by hand from the frozen AE-7 case (USD millions, four places) and
hardcoded; no production formula supplies one.

    opening     cash 120.0000, RCF 50.0000 available at 6.00%, minimum cash 30.0000
    2027-03-31  +15.0000 FCF -> 135.0000
    2027-06-30  +10.0000 FCF -> 145.0000, the cash that opens Q3
    2027-09-15  -150.0000 maturity -> -5.0000; draw 35.0000 back to 30.0000; headroom 15.0000
    2027-09-30  +5.0000 FCF - 0.0863 interest (35 x 6% x 15 / 365) -> 4.9137 swept: RCF 30.0863
    stressed    10.0000 capex in each of Q2 and Q3 before the maturity -> the draw needed is
                55.0000, 5.0000 more than the RCF

The C5 DTO tests pass today. Each other test is a strict xfail until its slice lands; the slice
removes the marker and leaves the figures alone. The names those tests pin:

    P2-06a  cpos_facilities.dated_runway(...) -> ForecastRunwayDto (call: `_dated_runway` below);
            IntraperiodLiquidityEventDto.cash_before_draw, a derived read-only @property,
            NOT a dataclass field, so to_dict() keeps its exact 7 wire keys. On an event that
            draws it is minimum_liquidity_threshold - draw_amount: 30.0000 - 35.0000 = -5.0000
    P2-06b  cp2g.quantize_4dp(value); Drivers.cash_tax_pct_revenue and
            Drivers.working_capital_pct_revenue; Year.cash_tax and Year.working_capital;
            cp2g.fy_periods and cp2g.fy_span_period dated from the basis's own fiscal year end
    P2-07   a {coef: bigint, exp} module and one parity vector file in web/src/snapshot/engines
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.owners import cp2g, cpos_facilities
from deploy_workflow.owners.period_basis import DEFAULT_CURRENCY, _basis
from deploy_workflow.valuation_engine.dtos import (
    SCHEMA_VERSION,
    ForecastPeriodDto,
    ForecastRunwayDto,
    IntraperiodLiquidityEventDto,
)

DatedAmounts = tuple[tuple[date, Decimal], ...]

# Typed Any: the names pinned above do not exist until their slice lands.
CP2G: Any = cp2g
FACILITIES: Any = cpos_facilities
WEB_ENGINES = Path(__file__).resolve().parents[1] / "web" / "src" / "snapshot" / "engines"

# --- C5: the AE-7 figures in the landed forecast DTOs (passing) ----------------------------------

Q2_END = ForecastPeriodDto(
    period_label="FY2027 Q4",
    period_end_date="2027-06-30",
    ebitda=None,
    cash_interest=Decimal("0.0000"),
    cash_tax=None,
    working_capital=None,
    tax_wc_legacy=None,
    capex=None,
    fcf=Decimal("10.0000"),
    ending_cash=Decimal("145.0000"),
    revolver_drawn=Decimal("0.0000"),
    revolver_available=Decimal("50.0000"),
    total_liquidity=Decimal("195.0000"),
    net_leverage=None,
)
Q3_END = replace(
    Q2_END,
    period_label="FY2028 Q1",
    period_end_date="2027-09-30",
    cash_interest=Decimal("0.0863"),
    fcf=Decimal("5.0000"),
    ending_cash=Decimal("30.0000"),
    revolver_drawn=Decimal("30.0863"),
    revolver_available=Decimal("19.9137"),
    total_liquidity=Decimal("49.9137"),
)
# The DTO has no field for the maturity amount or the cash before the draw, so its text states both.
MATURITY = IntraperiodLiquidityEventDto(
    event_date="2027-09-15",
    quarter_end_date="2027-09-30",
    description="USD 150.0000m contractual maturity; cash before RCF draw USD -5.0000m",
    draw_amount=Decimal("35.0000"),
    projected_available_liquidity=Decimal("15.0000"),
    breaches_minimum=False,
)
BASELINE = ForecastRunwayDto(
    schema_version=SCHEMA_VERSION,
    issuer_id="ae7-subject",
    run_folder="synthetic-ae7",
    currency="USD",
    unit="millions",
    case_name="Baseline",
    periods=(Q2_END, Q3_END),
    intraperiod_events=(MATURITY,),
    minimum_liquidity=Decimal("30.0000"),
)


def _wire(
    dto: ForecastPeriodDto | ForecastRunwayDto | IntraperiodLiquidityEventDto,
) -> dict[str, Any]:
    wire: dict[str, Any] = json.loads(json.dumps(dto.to_dict(), allow_nan=False))
    return wire


def test_c5_runway_round_trips_the_ae7_quarters() -> None:
    wire = _wire(BASELINE)
    q2, q3 = wire["periods"]
    assert (q2["period_end_date"], q2["ending_cash"]) == ("2027-06-30", "145.0000")
    assert (q3["period_end_date"], q3["ending_cash"]) == ("2027-09-30", "30.0000")
    assert (q3["cash_interest"], q3["revolver_drawn"]) == ("0.0863", "30.0863")
    decoded = ForecastRunwayDto.from_dict(wire)
    assert decoded == BASELINE
    assert decoded.periods[1].revolver_drawn == Decimal("30.0863")
    assert decoded.first_breach_date is None


def test_c5_event_round_trips_the_dated_maturity() -> None:
    wire = _wire(MATURITY)
    assert wire == {
        "event_date": "2027-09-15",
        "quarter_end_date": "2027-09-30",
        "description": "USD 150.0000m contractual maturity; cash before RCF draw USD -5.0000m",
        "draw_amount": "35.0000",
        "projected_available_liquidity": "15.0000",
        "breaches_minimum": False,
        "minimum_liquidity_threshold": None,
    }
    decoded = IntraperiodLiquidityEventDto.from_dict(wire)
    assert decoded == MATURITY
    assert decoded.draw_amount == Decimal(35)
    assert decoded.projected_available_liquidity == Decimal(15)


def test_c5_event_keeps_a_negative_headroom_as_the_stressed_breach() -> None:
    stressed = replace(
        MATURITY,
        description="USD 150.0000m contractual maturity; cash before RCF draw USD -25.0000m",
        draw_amount=Decimal("55.0000"),
        projected_available_liquidity=Decimal("-5.0000"),
        breaches_minimum=True,
    )
    runway = replace(BASELINE, intraperiod_events=(stressed,), first_breach_date="2027-09-15")
    decoded = ForecastRunwayDto.from_dict(_wire(runway))
    assert decoded == runway
    assert decoded.first_breach_date == "2027-09-15"
    assert decoded.intraperiod_events[0].projected_available_liquidity == Decimal(-5)


def test_c5_missing_rcf_availability_is_not_zero() -> None:
    missing_wire = _wire(replace(Q3_END, revolver_available=None))
    zero_wire = _wire(replace(Q3_END, revolver_available=Decimal("0.0000")))
    assert missing_wire["revolver_available"] is None
    assert zero_wire["revolver_available"] == "0.0000"
    missing = ForecastPeriodDto.from_dict(missing_wire)
    zero = ForecastPeriodDto.from_dict(zero_wire)
    assert missing.revolver_available is None
    assert zero.revolver_available == Decimal(0)
    assert missing != zero


# --- P2-06a: the dated quarterly runway and its facilities ---------------------------------------

QUARTERLY_FCF: DatedAmounts = (  # before debt, received on the quarter end
    (date(2027, 3, 31), Decimal(15)),
    (date(2027, 6, 30), Decimal(10)),
    (date(2027, 9, 30), Decimal(5)),
    (date(2027, 12, 31), Decimal(80)),
)
STRESSED_CAPEX: DatedAmounts = (  # Q2 to Q4; the Q3 payment falls before the 15 September maturity
    (date(2027, 6, 30), Decimal(10)),
    (date(2027, 9, 1), Decimal(10)),
    (date(2027, 12, 1), Decimal(10)),
)


def _dated_runway(case_name: str, dated_capex: DatedAmounts = ()) -> ForecastRunwayDto:
    """The AE-7 case through the P2-06a engine: inputs only, no expected figure.

    `dated_runway` may accept these 12 keyword arguments as `**case: Unpack[...]` over a
    TypedDict: one parameter, inside PLR0913's limit of 5.
    """
    runway = FACILITIES.dated_runway(
        issuer_id="ae7-subject",
        run_folder="synthetic-ae7",
        currency="USD",
        unit="millions",
        case_name=case_name,
        opening_cash=Decimal(120),
        quarterly_fcf=QUARTERLY_FCF,
        dated_capex=dated_capex,
        maturities=((date(2027, 9, 15), Decimal(150)),),
        revolver_available=Decimal(50),
        revolver_rate=Decimal("0.06"),
        minimum_cash=Decimal(30),
    )
    assert isinstance(runway, ForecastRunwayDto)
    return runway


def _one(items: Iterable[Any], field: str, wanted: str) -> Any:
    (found,) = [item for item in items if getattr(item, field) == wanted]
    return found


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06a")
def test_baseline_maturity_draws_the_rcf_inside_the_quarter() -> None:
    runway = _dated_runway("Baseline")
    q2 = _one(runway.periods, "period_end_date", "2027-06-30")
    assert q2.ending_cash == Decimal("145.0000")  # the cash that opens Q3
    maturity = _one(runway.intraperiod_events, "event_date", "2027-09-15")
    assert maturity.quarter_end_date == "2027-09-30"
    assert maturity.cash_before_draw == Decimal("-5.0000")
    assert maturity.draw_amount == Decimal("35.0000")
    assert maturity.projected_available_liquidity == Decimal("15.0000")
    assert maturity.breaches_minimum is False
    assert runway.first_breach_date is None


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06a")
def test_baseline_q3_end_pays_fifteen_days_of_interest_then_sweeps() -> None:
    q3 = _one(_dated_runway("Baseline").periods, "period_end_date", "2027-09-30")
    assert q3.cash_interest == Decimal("0.0863")
    assert q3.revolver_drawn == Decimal("30.0863")
    assert q3.ending_cash == Decimal("30.0000")


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06a")
def test_stressed_capex_needs_five_more_than_the_rcf() -> None:
    runway = _dated_runway("Stressed", STRESSED_CAPEX)
    maturity = _one(runway.intraperiod_events, "event_date", "2027-09-15")
    assert maturity.draw_amount == Decimal("55.0000")  # the draw required, not capped at the RCF
    assert maturity.projected_available_liquidity == Decimal("-5.0000")
    assert maturity.breaches_minimum is True
    assert runway.first_breach_date == "2027-09-15"


# --- P2-06b: one half-even rounding, a July-June fiscal year, separate tax and working capital ----

# Built here, not inside the xfail tests, so a broken input fails collection instead of hiding.
JULY_JUNE = _basis(
    DEFAULT_CURRENCY, 2026, date(2025, 7, 1), date(2026, 6, 30), date(2026, 4, 1), "q4-2026"
)
OPERANDS = cp2g.Operands(  # revenue, EBITDA, interest, taxes, WC, capex, FCF, debt, cash, undrawn
    *(cp2g.Val(Decimal(n)) for n in (1000, 250, 36, 30, -10, 100, 94, 600, 120, 50))
)
COMBINED_DRIVERS = cp2g.Drivers(  # revenue runs 1100, 1210, 1149.5
    revenue_growth=(Decimal("0.10"), Decimal("0.10"), Decimal("-0.05")),
    ebitda_margin=(Decimal("0.25"),) * 3,
    capex_pct_revenue=(Decimal("0.10"),) * 3,
    tax_wc_pct_revenue=(Decimal("0.02"),) * 3,
    interest_rate=(Decimal("0.06"),) * 3,
    dividends=(Decimal(0),) * 3,
    debt_repayment=(Decimal(0),) * 3,
)
SEPARATE_SHARES: dict[str, Any] = {  # 3% tax paid less a 1% working-capital release: 2% combined
    "cash_tax_pct_revenue": (Decimal("0.03"),) * 3,
    "working_capital_pct_revenue": (Decimal("-0.01"),) * 3,
}


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06b")
@pytest.mark.parametrize(
    ("written", "rounded"),
    [
        pytest.param("1.2344501", "1.2345", id="above-the-tie"),  # via 1.234450 it would be 1.2344
        pytest.param("1.23445", "1.2344", id="tie-to-even-down"),  # half-up would be 1.2345
        pytest.param("1.23455", "1.2346", id="tie-to-even-up"),
        pytest.param(
            "123456789012345678901234567890123.12345",
            "123456789012345678901234567890123.1234",
            id="38-digits",
        ),
    ],
)
def test_four_places_are_one_half_even_rounding_at_38_digits(written: str, rounded: str) -> None:
    with localcontext(prec=6, rounding=ROUND_HALF_UP):  # the caller's context must not matter
        actual = CP2G.quantize_4dp(Decimal(written))
    assert str(actual) == rounded


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06b")
def test_july_june_fiscal_year_is_accepted_and_dated() -> None:
    guard = getattr(cp2g, "require_calendar", None)  # P2-06b may relax the refusal or remove it
    if guard is not None:
        guard(JULY_JUNE)
    assert cp2g.fy_periods(JULY_JUNE) == (
        "FY2027: 2026-07-01 to 2027-06-30",
        "FY2028: 2027-07-01 to 2028-06-30",
        "FY2029: 2028-07-01 to 2029-06-30",
    )
    assert cp2g.fy_span_period(JULY_JUNE) == "FY2027-FY2029: 2026-07-01 to 2029-06-30"


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-06b")
def test_separate_tax_and_working_capital_sum_to_the_legacy_line() -> None:
    drivers = replace(COMBINED_DRIVERS, **SEPARATE_SHARES)
    years = cp2g.forecast(operands=OPERANDS, drivers=drivers, shock=None).years
    lines = ("cash_tax", "working_capital", "tax_wc")
    assert [tuple(getattr(year, line).amount for line in lines) for year in years] == [
        (Decimal(33), Decimal(-11), Decimal(22)),
        (Decimal("36.3"), Decimal("-12.1"), Decimal("24.2")),
        (Decimal("34.485"), Decimal("-11.495"), Decimal("22.99")),
    ]


# --- P2-07: the browser's BigInt decimal and its exported parity vector --------------------------

PARITY_VECTOR = (
    "145.0000",
    "-5.0000",
    "35.0000",
    "15.0000",
    "0.0863",
    "30.0863",
    "30.0000",
    "55.0000",
    "5.0000",
    "1.2344501",
    "1.2345",
)


@pytest.mark.xfail(strict=True, reason="AE-7 awaits P2-07")
def test_browser_bigint_decimal_and_parity_vector_are_exported() -> None:
    """Static contract only: vitest runs the browser arithmetic in P2-07's web tests."""
    sources = {
        path.relative_to(WEB_ENGINES).as_posix(): path.read_text(encoding="utf-8")
        for path in WEB_ENGINES.rglob("*")
        if path.suffix in {".ts", ".json"}
    }
    decimal_modules = [
        name
        for name, text in sources.items()
        if ".test." not in name
        and re.search(r"\bcoef\s*:\s*bigint\b", text)
        and re.search(r"\bexp\s*:\s*(?:number|bigint)\b", text)
    ]
    assert decimal_modules, "no engine module declares a {coef: bigint, exp} decimal"
    vectors = [
        text for text in sources.values() if all(f'"{figure}"' in text for figure in PARITY_VECTOR)
    ]
    assert vectors, "no engine file states the whole AE-7 parity vector as exact strings"
    assert not any("toBeCloseTo" in text for text in vectors), "parity is exact, to 0.0000"
