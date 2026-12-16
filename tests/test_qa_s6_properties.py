"""S6a T2: property tests of the facility schedule and the cases built on it (money code).

The independent roll-forward uses exact fractions and the facility terms. Forecast years run
April to March, FY2026 to FY2028.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import NamedTuple

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deploy_workflow.owners import cp2g
from deploy_workflow.owners.cpos_facilities import Facility, schedule

D = Decimal
SPANS = [(date(2026 + i, 4, 1), date(2027 + i, 3, 31)) for i in range(3)]
ZERO = (D(0), D(0), D(0))
REMAINDER_RATE = D("0.06")
SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _four_places(units: int) -> str:
    return format(D(units) / 10000, "f")


amounts = st.integers(min_value=0, max_value=9_999_999).map(_four_places)
positive_amounts = st.integers(min_value=1, max_value=9_999_999).map(_four_places)
maturities = st.integers(min_value=0, max_value=1700).map(
    lambda days: (SPANS[0][0] + timedelta(days=days)).isoformat()  # inside and after the horizon
)
reference_rates = st.integers(min_value=0, max_value=1000).map(_four_places)


@st.composite
def facilities(draw: st.DrawFn) -> Facility:
    treatment = draw(st.sampled_from(["repaid", "refinanced", "expires", None]))
    floating = draw(st.booleans())
    return Facility(
        name="Facility",
        balance="0" if treatment == "expires" else draw(amounts),
        fixed_rate_pct=None if floating else draw(st.integers(0, 300_000).map(_four_places)),
        spread_pct=draw(st.integers(0, 200_000).map(_four_places)) if floating else None,
        floor_pct=draw(st.integers(0, 100_000).map(_four_places)) if floating else None,
        reference_rate=draw(st.tuples(reference_rates, reference_rates, reference_rates))
        if floating
        else None,
        annual_amortisation=draw(st.none() | amounts),
        maturity=draw(st.none() | maturities if treatment is None else maturities),
        treatment=treatment,
        undrawn=draw(positive_amounts if treatment == "expires" else st.none() | amounts),
    )


facility_sets = st.lists(facilities(), min_size=1, max_size=4).map(
    lambda fs: [f.model_copy(update={"name": f"Facility {i}"}) for i, f in enumerate(fs)]
)


class ExpectedYear(NamedTuple):
    opening: Fraction
    repaid: Fraction
    closing: Fraction
    interest: Fraction


def _roll_forward(facility: Facility) -> Iterator[ExpectedYear]:
    balance = Fraction(facility.balance)
    amortisation = Fraction(facility.annual_amortisation or 0)
    due = date.fromisoformat(facility.maturity) if facility.maturity else None
    if facility.reference_rate is None:
        rates = [Fraction(facility.fixed_rate_pct or 0) / 100] * len(SPANS)
    else:
        floor = Fraction(facility.floor_pct or 0) / 100
        spread = Fraction(facility.spread_pct or 0) / 100
        rates = [max(Fraction(reference), floor) + spread for reference in facility.reference_rate]

    for (start, end), rate in zip(SPANS, rates, strict=True):
        repaid = min(amortisation, balance)
        if facility.treatment == "repaid" and due is not None and start <= due <= end:
            repaid = balance
        yield ExpectedYear(balance, repaid, balance - repaid, balance * rate)
        balance -= repaid


@SETTINGS
@given(facility_sets)
def test_p1_the_facility_schedule_matches_the_roll_forward(fs: list[Facility]) -> None:
    plan = schedule(fs, SPANS)
    for facility, years in zip(fs, plan.rows, strict=True):
        for year, expected in zip(years, _roll_forward(facility), strict=True):
            assert (year.opening, year.repaid, year.closing, year.interest) == expected

    removals = [
        (date.fromisoformat(f.maturity), Fraction(f.undrawn or 0))
        for f in fs
        if f.treatment in ("expires", "repaid") and f.maturity is not None
    ]
    assert plan.removed_undrawn == tuple(
        sum(amount for due, amount in removals if due <= end) for _, end in SPANS
    )


def _forecast(
    fs: list[Facility],
    remainder: Decimal,
    shock: tuple[Decimal, Decimal] | None,
    base_undrawn: str = "50",
) -> cp2g.CaseForecast:
    base_debt = sum((D(f.balance) for f in fs), D(0)) + remainder
    operands = cp2g.Operands(
        **{
            key: cp2g.Val(D(amount))
            for key, amount in zip(
                cp2g.OPERAND_METRIC,
                (
                    "1000",
                    "300",
                    "36",
                    "20",
                    "10",
                    "40",
                    "194",
                    str(base_debt),
                    "100",
                    base_undrawn,
                ),
                strict=True,
            )
        }
    )
    drivers = cp2g.Drivers(
        revenue_growth=ZERO,
        ebitda_margin=(D("0.3"),) * 3,
        capex_pct_revenue=(D("0.04"),) * 3,
        tax_wc_pct_revenue=(D("0.1"),) * 3,
        interest_rate=(REMAINDER_RATE,) * 3,
        dividends=ZERO,
        debt_repayment=ZERO,
    )
    plan = schedule(fs, SPANS)
    pairs = tuple(
        (interest + remainder * REMAINDER_RATE, repaid) for interest, repaid in plan.totals()
    )
    return cp2g.forecast(
        operands=operands,
        drivers=drivers,
        shock=shock,
        schedule=pairs,
        undrawn_removed=plan.removed_undrawn,
    )


@SETTINGS
@given(facility_sets, st.sampled_from(["0", "25.5", "1000.0001"]))
def test_p2_closing_debt_is_the_facility_closings_plus_the_remainder(
    fs: list[Facility], remainder: str
) -> None:
    result = _forecast(fs, D(remainder), None)
    expected_years = zip(*(_roll_forward(facility) for facility in fs), strict=True)
    for year, facilities_in_year in zip(result.years, expected_years, strict=True):
        expected = sum(facility.closing for facility in facilities_in_year) + Fraction(remainder)
        assert year.closing_debt.amount == expected


@SETTINGS
@given(facility_sets, st.sampled_from(["0", "25.5"]))
def test_p3_a_zero_shock_adds_nothing_to_downside_interest(
    fs: list[Facility], remainder: str
) -> None:
    reference = _forecast(fs, D(remainder), None)
    downside = _forecast(fs, D(remainder), (D(0), D(0)))
    remainder_interest = Fraction(remainder) * Fraction(REMAINDER_RATE)
    expected_years = zip(*(_roll_forward(facility) for facility in fs), strict=True)
    for base, stressed, facilities_in_year in zip(
        reference.years, downside.years, expected_years, strict=True
    ):
        expected = sum(facility.interest for facility in facilities_in_year) + remainder_interest
        assert base.interest.amount == stressed.interest.amount == expected


@SETTINGS
@given(facility_sets, st.sampled_from(["0", "25.5"]), st.sampled_from(["0", "50", "5000"]))
def test_p4_undrawn_and_liquidity_reflect_removed_undrawn(
    fs: list[Facility], remainder: str, base_undrawn: str
) -> None:
    result = _forecast(fs, D(remainder), None, base_undrawn=base_undrawn)
    removals = [
        (date.fromisoformat(f.maturity), Fraction(f.undrawn or 0))
        for f in fs
        if f.treatment in ("expires", "repaid") and f.maturity is not None
    ]
    base = Fraction(base_undrawn)
    prior_undrawn = base
    for year, (_, end) in zip(result.years, SPANS, strict=True):
        removed = sum(amount for due, amount in removals if due <= end)
        expected_undrawn = max(base - removed, Fraction(0))
        assert year.undrawn.amount is not None
        assert year.undrawn.amount == expected_undrawn
        assert D(0) <= year.undrawn.amount <= prior_undrawn
        assert year.closing_cash.amount is not None
        assert year.liquidity.amount == Fraction(year.closing_cash.amount) + expected_undrawn
        prior_undrawn = expected_undrawn
