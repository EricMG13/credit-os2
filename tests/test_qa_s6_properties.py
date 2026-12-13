"""S6a T2: property tests of the facility schedule and the cases built on it (money code).

Expected relations are sums and zeros stated here; no case compares the function under test with
a second call of itself, except P3's reference-equals-downside check beside its stated sum.
Forecast years run April to March, FY2026 to FY2028.
"""

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from deploy_workflow.owners import cp2g
from deploy_workflow.owners.cpos_facilities import Facility, schedule

D = Decimal
SPANS = [(date(2026 + i, 4, 1), date(2027 + i, 3, 31)) for i in range(3)]
ZERO = (D(0), D(0), D(0))
SETTINGS = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def _four_places(units: int) -> str:
    return format(D(units) / 10000, "f")


amounts = st.integers(min_value=0, max_value=9_999_999).map(_four_places)
rates = st.integers(min_value=0, max_value=300_000).map(_four_places)  # 0 to 30.0000 percent
maturities = st.integers(min_value=0, max_value=1700).map(
    lambda days: (SPANS[0][0] + timedelta(days=days)).isoformat()  # inside and after the horizon
)
facilities = st.builds(
    lambda i, bal, rate, amort, due, treatment: Facility(
        name=f"Facility {i}",
        balance=bal,
        fixed_rate_pct=rate,
        spread_pct=None,
        floor_pct=None,
        reference_rate=None,
        annual_amortisation=amort,
        maturity=None if treatment is None else due,
        treatment=treatment,
    ),
    st.just(0),
    amounts,
    rates,
    st.none() | amounts,
    maturities,
    st.sampled_from(["repaid", "refinanced", None]),
)
fixed_sets = st.lists(facilities, min_size=1, max_size=4).map(
    lambda fs: [f.model_copy(update={"name": f"Facility {i}"}) for i, f in enumerate(fs)]
)


def _maturity_year(due: str) -> int | None:
    """The first span ending on or after the date, written out; None past the horizon."""
    when = date.fromisoformat(due)
    for t, (_, end) in enumerate(SPANS):
        if when <= end:
            return t
    return None


@SETTINGS
@given(fixed_sets)
def test_p1_a_repaid_facility_is_zero_from_its_maturity_year(fs: list[Facility]) -> None:
    rows = schedule(fs, SPANS).rows
    for facility, years in zip(fs, rows, strict=True):
        due = None if facility.maturity is None else _maturity_year(facility.maturity)
        for t, year in enumerate(years):
            assert year.closing == year.opening - year.repaid >= 0
            if facility.treatment == "repaid" and due is not None:
                if t == due:
                    assert year.repaid == year.opening and year.closing == 0
                if t > due:
                    assert (year.opening, year.interest, year.repaid, year.closing) == (0,) * 4
            if t > 0:
                assert year.opening == years[t - 1].closing


def _reference(fs: list[Facility], remainder: Decimal, shock: tuple[Decimal, Decimal] | None):
    plan = schedule(fs, SPANS)
    base_debt = sum((D(f.balance) for f in fs), D(0)) + remainder
    operands = cp2g.Operands(
        **{
            key: cp2g.Val(D(amount))
            for key, amount in zip(
                cp2g.OPERAND_METRIC,
                ("1000", "300", "36", "20", "10", "40", "194", str(base_debt), "100", "50"),
                strict=True,
            )
        }
    )
    rate = D("0.06")
    drivers = cp2g.Drivers(
        revenue_growth=ZERO,
        ebitda_margin=(D("0.3"),) * 3,
        capex_pct_revenue=(D("0.04"),) * 3,
        tax_wc_pct_revenue=(D("0.1"),) * 3,
        interest_rate=(rate,) * 3,
        dividends=ZERO,
        debt_repayment=ZERO,
    )
    pairs = tuple((i + remainder * rate, repaid) for i, repaid in _pairs(plan))
    return plan, cp2g.forecast(operands=operands, drivers=drivers, shock=shock, schedule=pairs)


def _pairs(plan):
    return [
        (sum(r[t].interest for r in plan.rows), sum(r[t].repaid for r in plan.rows))
        for t in range(3)
    ]


@SETTINGS
@given(fixed_sets, st.sampled_from(["0", "0", "25.5", "1000.0001"]))
def test_p2_closing_debt_is_the_facility_closings_plus_the_remainder(
    fs: list[Facility], remainder: str
) -> None:
    plan, result = _reference(fs, D(remainder), None)
    for t, year in enumerate(result.years):
        expected = sum((row[t].closing for row in plan.rows), D(0)) + D(remainder)
        assert year.closing_debt.amount == expected


@SETTINGS
@given(fixed_sets, st.sampled_from(["0", "25.5"]))
def test_p3_a_zero_shock_adds_nothing_to_downside_interest(
    fs: list[Facility], remainder: str
) -> None:
    plan, reference = _reference(fs, D(remainder), None)
    _, downside = _reference(fs, D(remainder), (D(0), D(0)))
    for t in range(3):
        stated = sum((row[t].interest for row in plan.rows), D(0)) + D(remainder) * D("0.06")
        assert downside.years[t].interest.amount == stated
        assert downside.years[t].interest.amount == reference.years[t].interest.amount
