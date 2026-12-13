"""S6a T2: assertions that kill the mutmut survivors of the facility schedule, written by hand.

Spans are FY2026 to FY2028, April to March. Expected values are stated here, not computed.
"""

from datetime import date
from decimal import Decimal, localcontext

import pytest
from pydantic import ValidationError

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cp2g, cpos_forecast
from deploy_workflow.owners.cpos_facilities import Facility, schedule, year_index
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.test_qa_s6_facilities import (
    BEFORE_FORECAST,
    MARKER,
    MATURITY,
    _block,
    _cp1,
    _exact,
    _facilities,
    _old_facilities,
    _reference,
    _task,
    _with,
)
from tests.test_qa_s6_facilities import (
    _facility as _row,
)

D = Decimal
SPANS = [(date(2026 + i, 4, 1), date(2027 + i, 3, 31)) for i in range(3)]


def _facility(**changes: object) -> Facility:
    terms: dict[str, object] = {
        "name": "Notes",
        "balance": "100",
        "fixed_rate_pct": "5",
        "spread_pct": None,
        "floor_pct": None,
        "reference_rate": None,
        "annual_amortisation": None,
        "maturity": "2027-09-30",
        "treatment": "repaid",
        "undrawn": None,
    }
    return Facility(**{**terms, **changes})


@pytest.mark.parametrize("undrawn", [None, "0"])
def test_an_expiring_facility_requires_positive_undrawn_in_full_words(undrawn: str | None) -> None:
    with pytest.raises(ValidationError) as error:
        _facility(treatment="expires", balance="0", undrawn=undrawn)
    (issue,) = error.value.errors()
    assert issue["msg"] == (
        "Value error, facility Notes expires and must state an undrawn commitment above 0"
    )


def test_an_expiring_facility_can_remove_one_unit_of_undrawn() -> None:
    expiring = _facility(treatment="expires", balance="0", undrawn="1")
    assert schedule([expiring], SPANS).removed_undrawn == (D(0), D(1), D(1))


def test_a_treatment_without_a_maturity_says_where_the_debt_stays() -> None:
    with pytest.raises(ValidationError) as error:
        _facility(maturity=None)
    (issue,) = error.value.errors()
    assert issue["msg"] == (
        "Value error, facility Notes states treatment repaid but no maturity. "
        "Leave it out of `facilities` so its debt stays in base debt."
    )


def test_an_expiring_facility_with_a_drawn_balance_is_refused_in_full_words() -> None:
    with pytest.raises(
        ValueError,
        match="drawn balance 5: a drawn facility states repaid or refinanced \\[type=value_error",
    ):
        _facility(treatment="expires", balance="5", undrawn="10")


def test_a_treatment_without_spans_is_refused_naming_the_facility() -> None:
    with pytest.raises(ValueError, match="Notes states a treatment: the schedule needs the years"):
        schedule([_facility()])


@pytest.mark.parametrize(
    ("balance", "undrawn", "affected"),
    [
        ("100", "0", "`base.debt`"),
        ("1", "1", "`base.debt` or `base.undrawn`"),
        ("0", "20", "`base.undrawn`"),
        ("0", None, "`base.debt`"),
    ],
)
def test_a_repaid_maturity_before_the_forecast_is_refused_in_full_words(
    balance: str, undrawn: str | None, affected: str
) -> None:
    with pytest.raises(ValueError) as error:
        schedule([_facility(maturity="2026-03-31", balance=balance, undrawn=undrawn)], SPANS)
    assert str(error.value) == (
        "CP-2G: facility Notes states `repaid` at maturity 2026-03-31, before the first forecast "
        "year. "
        f"Leave it out of `facilities`; if {affected} still counts it, state that operand as "
        "missing, with that reason."
    )


def test_year_index_places_the_last_day_of_a_span_in_that_span() -> None:
    assert [year_index(date(2027, 3, 31), SPANS), year_index(date(2028, 3, 31), SPANS)] == [0, 1]
    assert year_index(date(2029, 3, 31), SPANS) == 2
    assert year_index(date(2029, 4, 1), SPANS) is None


def test_a_repaid_facility_maturing_on_a_year_end_is_repaid_in_that_year() -> None:
    years = schedule([_facility(maturity="2027-03-31")], SPANS).rows[0]
    assert [(y.repaid, y.closing) for y in years] == [(D(100), D(0)), (D(0), D(0)), (D(0), D(0))]


def test_schedule_and_totals_keep_precision_under_a_low_precision_caller() -> None:
    facility = _facility(balance="123.45", maturity="2027-03-31")
    with localcontext() as caller:
        caller.prec = 3
        totals = schedule([facility], SPANS).totals()
    assert totals == ((D("6.1725"), D("123.45")), (D(0), D(0)), (D(0), D(0)))


def test_an_empty_schedule_has_decimal_zero_totals_and_removals() -> None:
    plan = schedule([], SPANS)
    zeros = [x for pair in plan.totals() for x in pair] + list(plan.removed_undrawn)
    assert all(isinstance(x, Decimal) and x == 0 for x in zeros)


def test_a_facility_with_nothing_removed_has_decimal_zero_removals() -> None:
    plan = schedule([_facility(treatment="refinanced", undrawn="30")], SPANS)
    assert all(isinstance(x, Decimal) for x in plan.removed_undrawn)
    assert plan.removed_undrawn == (D(0), D(0), D(0))


def test_an_expiry_in_the_third_year_removes_undrawn_from_that_year_only() -> None:
    expiring = _facility(treatment="expires", balance="0", undrawn="30", maturity="2029-01-15")
    assert schedule([expiring], SPANS).removed_undrawn == (D(0), D(0), D(30))


def test_removals_add_across_facilities_and_years() -> None:
    first = _facility(
        name="A", treatment="expires", balance="0", undrawn="30", maturity="2026-09-30"
    )
    second = _facility(name="B", treatment="repaid", undrawn="12", maturity="2027-09-30")
    assert schedule([first, second], SPANS).removed_undrawn == (D(30), D(42), D(42))


def _forecast(revenue: str, shock: tuple[D, D] | None, **kwargs: object) -> cp2g.CaseForecast:
    base = ("1000", "300", "36", "20", "10", "40", "194", "600", "100", "50")
    amounts = {key: cp2g.Val(D(v)) for key, v in zip(cp2g.OPERAND_METRIC, base, strict=True)}
    amounts["revenue"] = cp2g.Val(D(revenue))
    zero = (D(0),) * 3
    drivers = cp2g.Drivers(
        revenue_growth=(D("0.1"),) * 3,
        ebitda_margin=(D("0.3"),) * 3,
        capex_pct_revenue=(D("0.04"),) * 3,
        tax_wc_pct_revenue=(D("0.1"),) * 3,
        interest_rate=(D("0.06"),) * 3,
        dividends=zero,
        debt_repayment=zero,
    )
    return cp2g.forecast(operands=cp2g.Operands(**amounts), drivers=drivers, shock=shock, **kwargs)


def test_a_schedule_of_two_years_is_refused_in_full_words() -> None:
    pair = (D(1), D(0))
    with pytest.raises(
        ValueError, match=r"^a schedule states exactly three \(interest, repayment\) pairs$"
    ):
        _forecast("1000", None, schedule=(pair, pair))


@pytest.mark.parametrize(
    ("shock", "case"),
    [(None, "the base case forecast"), ((D(0), D(0)), "the downside case forecast")],
)
def test_a_product_beyond_38_digits_names_its_case(shock: tuple[D, D] | None, case: str) -> None:
    with pytest.raises(ValueError, match=f"^CP-2G: {case} needs more than 38 significant digits$"):
        _forecast("1" * 38, shock)


def _issues(tmp_path: object, instructions: str, untreated: tuple[int, ...]) -> list[str]:
    facilities = _facilities()
    for index in untreated:
        del facilities[index]["treatment"]
    task = _task(tmp_path, instructions)  # type: ignore[arg-type]
    return [i for i in _forecast_issues(task, _block(facilities)) if "without a `treatment`" in i]


def test_the_treatment_issue_names_every_facility_in_block_order_in_full_words(
    tmp_path: object,
) -> None:
    issues = _issues(tmp_path, f"intro\n\n{MARKER}. ask.\n\n{METHOD_MARK}m", (0, 1))
    assert issues == [
        (
            "Forecast inputs: facilities without a `treatment`: Term Loan A, Senior Notes. "
            "State `repaid`, `refinanced` or `expires` for each, with its date in `maturity`. "
            "Leave out a facility whose maturity date CP-1 does not print: its debt stays "
            "in base debt."
        )
    ]


def test_a_marker_after_the_method_text_asks_nothing(tmp_path: object) -> None:
    text = f"intro\n\n{METHOD_MARK}a\n\n{MARKER}. ask.\n\n{METHOD_MARK}b"
    assert _issues(tmp_path, text, (1,)) == []


def test_slots_name_every_amount_slot_the_document_allows() -> None:
    document = {
        "base": {"revenue": {"amount": "1"}, "ebitda": {"reason": "x"}, "debt": "text"},
        "base_drivers": None,
        "upside_drivers": {"dividends": {"values": ["1", "2"]}, "debt_repayment": None},
        "downside_drivers": {
            "dividends": {"values": None},
            "debt_repayment": {"values": ["3"]},
        },
        "facilities": [{"annual_amortisation": "4", "other": "5"}, None, {"undrawn": "6"}],
    }
    names = [name for name, _, _ in cpos_forecast._slots(document)]
    assert names == [
        "base revenue",
        "upside_drivers dividends year 1",
        "upside_drivers dividends year 2",
        "downside_drivers debt_repayment year 1",
        "facility 1 annual_amortisation",
        "facility 3 undrawn",
    ]


def test_an_undrawn_not_printed_in_cp1_is_refused_naming_it() -> None:
    message = "^CP-2G: facility Revolving Credit Facility undrawn 70 is not printed in CP-1$"
    with pytest.raises(ValueError, match=message):
        _exact(_with(2, undrawn="70"))


@pytest.mark.parametrize(
    ("scale", "expires", "other", "total", "divided"),
    [
        (1, 50, 10, 60, ""),
        (1000, 50, 10, 60, ", in USD millions after dividing by scale 1000"),
        (1, 1, 50, 51, ""),
    ],
)
def test_total_facility_undrawn_above_the_base_names_its_amounts_at_each_scale(
    scale: int, expires: int, other: int, total: int, divided: str
) -> None:
    facilities = _facilities(scale)
    facilities[1]["undrawn"] = str(other * scale)
    facilities[2]["undrawn"] = str(expires * scale)
    with pytest.raises(ValueError) as error:
        _exact(facilities, k=scale, cp1=_cp1(scale, extra=(expires, other)))
    assert str(error.value) == (
        f"CP-2G: stated facility undrawn amounts total {total}, more than base undrawn 50"
        f"{divided}. State each facility's own amount, or null for one that base undrawn "
        "does not count."
    )


def test_no_undrawn_removal_keeps_a_legacy_negative_base() -> None:
    cp1 = _cp1().replace("| undrawn | 50 |", "| undrawn | -10 |")
    exact = _exact(
        _old_facilities(),
        cp1=cp1,
        undrawn={"amount": "-10", "reason": None, "row": "undrawn", "period": "FY2025"},
    )
    assert _reference(exact, "undrawn") == [D(-10), D(-10), D(-10)]


def test_facility_balance_cap_uses_exact_arithmetic_under_a_low_precision_caller() -> None:
    facilities = _with(0, balance="450.01")
    cp1 = _cp1().replace("| Term Loan A | 300 |", "| Term Loan A | 450.01 |")
    with localcontext() as caller:
        caller.prec = 3
        with pytest.raises(ValueError) as error:
            _exact(facilities, cp1=cp1)
    assert str(error.value) == (
        "CP-2G: facility balances total 750.01, more than 1.25 times base debt 600; check the unit"
    )


def _published(facilities: list[dict[str, object]], cp1: str) -> dict[str, object]:
    return _exact(facilities, cp1=cp1)


def test_a_tiny_interest_is_published_in_plain_digits_and_the_overhang_is_a_limit() -> None:
    cp1 = _cp1().replace(
        "| Revolving Credit Facility | 0 | 4.000% |", "| Tiny | 0.0001 | 0.0001% |"
    )
    tiny = {**_row("Tiny", 0, "0.0001", None), "balance": "0.0001"}
    exact = _published([*_old_facilities()[:2], tiny], cp1)
    (entry,) = (e for e in exact["facility_schedule"] if e["name"] == "Tiny")  # type: ignore[attr-defined]
    assert entry["years"][0]["interest"] == "0.0000000001"
    overhang = "Stated facility balances exceed base debt by 0.0001; interest is computed on "
    assert overhang + "the stated balances." in exact["scope_limits"]  # type: ignore[operator]


def test_debt_outside_the_facilities_below_one_is_still_a_scope_limit() -> None:
    cp1 = _cp1().replace("| Senior Notes | 300 |", "| Senior Notes | 299.5 |")
    notes = {**_old_facilities()[1], "balance": "299.5"}
    exact = _published([_old_facilities()[0], notes, _old_facilities()[2]], cp1)
    assert (
        "Debt of 0.5 is not in a stated facility; it bears interest at the analyst's assumed rate "
        "and is not repaid in this forecast."
    ) in exact["scope_limits"]  # type: ignore[operator]


def test_facility_detail_keeps_a_fractional_overhang_under_a_low_precision_caller() -> None:
    cp1 = _cp1().replace("| Senior Notes | 300 |", "| Senior Notes | 300.0001 |")
    inputs = cpos_forecast.parse(_block(_with(1, balance="300.0001")), cp1)
    assert inputs.facilities is not None
    plan = schedule(inputs.facilities, cpos_forecast._spans(inputs))
    with localcontext() as caller:
        caller.prec = 3
        detail, limits = cpos_forecast._facility_detail(inputs, inputs.facilities, plan)
    assert detail["unallocated_debt"] == {"amount": "-0.0001", "reason": None}
    assert (
        "Stated facility balances exceed base debt by 0.0001; interest is computed on "
        "the stated balances."
    ) in limits


def test_published_facilities_carry_a_floating_reference_rate_as_a_list() -> None:
    cp1 = _cp1().replace("| Term Loan A | 300 | 5.000% |", "| Term Loan A | 300 | 2.000% |")
    floating = {
        **_old_facilities()[0],
        "fixed_rate_pct": None,
        "spread_pct": "2.000",
        "reference_rate": ["0.04", "0.04", "0.04"],
    }
    inputs = cpos_forecast.parse(_block([floating, *_old_facilities()[1:]]), cp1)
    assert inputs.facilities is not None
    plan = schedule(inputs.facilities, cpos_forecast._spans(inputs))
    detail, _ = cpos_forecast._facility_detail(inputs, inputs.facilities, plan)
    assert detail["facilities"][0]["reference_rate"] == ["0.04", "0.04", "0.04"]  # type: ignore[index]
    assert isinstance(detail["facilities"][0]["reference_rate"], list)  # type: ignore[index]


def _limit(facilities: list[dict[str, object]], name: str) -> list[str]:
    return [x for x in _exact(facilities)["scope_limits"] if name in x]  # type: ignore[attr-defined]


def test_a_refinanced_facility_limit_is_exact_inside_and_before_the_forecast() -> None:
    carried = "and is refinanced, as the forward credit model states; its balance is carried."
    assert _limit(_with(1, treatment="refinanced"), "Senior Notes") == [
        f"Senior Notes matures in FY2027 {carried}",
        (
            "Senior Notes: Financial foundation's debt table has no row of that name, so its "
            "balance and fixed rate were not checked."
        ),
    ]
    before = _with(1, treatment="refinanced", maturity=BEFORE_FORECAST)
    assert _limit(before, "Senior Notes") == [
        f"Senior Notes has a stated maturity of {BEFORE_FORECAST}, before the forecast {carried}",
        (
            "Senior Notes: Financial foundation's debt table has no row of that name, so its "
            "balance and fixed rate were not checked."
        ),
    ]


@pytest.mark.parametrize(
    ("undrawn", "suffix", "unchecked"),
    [
        (
            None,
            (
                " No undrawn commitment is stated for it, so none is removed from accessible "
                "liquidity."
            ),
            (
                "Term Loan A: Financial foundation's debt table has no row of that name, so its "
                "balance and fixed rate were not checked."
            ),
        ),
        (
            "0",
            "",
            (
                "Term Loan A: Financial foundation's debt table has no row of that name, so its "
                "balance, undrawn amount and fixed rate were not checked."
            ),
        ),
        (
            "20",
            " Its undrawn 20 leaves accessible liquidity from the end of FY2027.",
            (
                "Term Loan A: Financial foundation's debt table has no row of that name, so its "
                "balance, undrawn amount and fixed rate were not checked."
            ),
        ),
    ],
)
def test_a_repaid_facility_limit_states_interest_and_the_undrawn_treatment(
    undrawn: str | None, suffix: str, unchecked: str
) -> None:
    facilities = _with(0, undrawn=undrawn)
    facilities[2].update(treatment="refinanced", undrawn="30")
    limits = _exact(facilities, cp1=_cp1(extra=(20, 30)))["scope_limits"]
    assert [limit for limit in limits if "Term Loan A" in limit] == [
        (
            "Term Loan A is repaid at maturity 2027-09-30 (FY2027), as the forward credit model "
            f"states; that year bears a full year's interest.{suffix}"
        ),
        unchecked,
    ]


def test_an_expiring_facility_limit_names_undrawn_and_year_end() -> None:
    assert _limit(_facilities(), "Revolving") == [
        (
            "Revolving Credit Facility expires on 2027-09-30; its undrawn 50 leaves accessible "
            "liquidity from the end of FY2027."
        ),
        (
            "Revolving Credit Facility: Financial foundation's debt table has no row of that name, "
            "so its balance, undrawn amount and fixed rate were not checked."
        ),
    ]


def test_an_expiry_before_the_forecast_is_refused_in_full_words() -> None:
    with pytest.raises(ValueError) as error:
        _exact(_with(2, maturity=BEFORE_FORECAST))
    assert str(error.value) == (
        "CP-2G: facility Revolving Credit Facility states `expires` at maturity 2026-03-31, "
        "before the first forecast year. Leave it out of `facilities`; if `base.undrawn` "
        "still counts it, state that operand as missing, with that reason."
    )


def test_a_facility_without_a_maturity_or_past_the_horizon_does_not_hide_the_next_limit() -> None:
    later = _row("Later Notes", 0, "5.000", "2031-01-01", treatment="refinanced")
    undated = _row("Undated", 0, "5.000", None)
    notes = _row("Dated Notes", 0, "5.000", MATURITY, treatment="refinanced")
    limits = _exact([undated, later, notes])["scope_limits"]
    assert [x for x in limits if "Notes" in x] == [
        (
            "Dated Notes matures in FY2027 and is refinanced, as the forward credit model states; "
            "its balance is carried."
        ),
        (
            "Later Notes: Financial foundation's debt table has no row of that name, so its "
            "balance and fixed rate were not checked."
        ),
        (
            "Dated Notes: Financial foundation's debt table has no row of that name, so its "
            "balance and fixed rate were not checked."
        ),
    ]
