"""Answer key for the Model sheet's trailing arithmetic (CS-R5, CS-R7; plan row C0, tested by C1).

SYNTHETIC: every figure is invented ("Northbridge"). Every expected value below is worked by hand
in `tests/fixtures/credit_snapshot/expected_workings.md` section 13; none comes from running the
production module, which does not exist yet: this file fails on import until C1 writes it.

The API these tests import, from `deploy_workflow.credit_snapshot_trailing` (pure, `Decimal` only,
no workbook code, never `float`, never raises on data):

    REASONS: tuple[str, ...]        the closed tuple of the trailing and computed reasons below, no
                                    others (RC14: a Model gap may also carry one of the existing
                                    reader's four bridge reasons, copied verbatim; not listed here)
    NOT_IN_HANDOFF       = "not in handoff"
    NO_ROW               = "no row of this name"
    QUARTER_MISSING      = "a quarter of the four is missing"
    NOT_CONSECUTIVE      = "the four quarters are not consecutive"
    UNITS                = "the figures are in different units"
    NOT_EXACT            = "the figures cannot be added exactly"
    DENOMINATOR          = "the denominator is zero or negative"
    NEEDS_SPLIT          = "needs the add-back split for this period"
    STATED_TWICE         = "stated twice"
    NO_YEAR_EARLIER      = "the year-earlier column is not on the sheet"
    NO_ADD_BACKS         = "no add-back rows"
    NO_MODEL             = "the app's model holds no figure for this period"
    LATEST_ONLY          = "the instrument table gives the latest balance only"
    LTM_ONLY             = "shown in the LTM column only"
    NO_DEFINITION        = "no definition is ruled for this row"
    PERIOD_UNREADABLE    = "the period could not be read"  (RC30)

    class Quarter(NamedTuple):      end: date; value: Decimal | None; unit: str
    window(quarters: Sequence[Quarter], end: date) -> tuple[Quarter, ...] | str
        the four quarters of `quarters` (any order) with the latest end dates not after `end`,
        ascending; the last must end on `end` (else QUARTER_MISSING); fewer than four give
        QUARTER_MISSING; four whose end dates are not consecutive give NOT_CONSECUTIVE
        (RC20: each end falls 3 calendar months after the previous one, within 7 days; two
        quarters with one end date give STATED_TWICE).
        A quarter whose value is None is still returned (see trailing_sum).
    trailing_sum(four: Sequence[Quarter]) -> Decimal | str
        exact sum; QUARTER_MISSING when not four quarters or any value is None; UNITS when the
        units differ; NOT_EXACT when the sum does not fit 38 digits. Never annualises or scales.
    ratio(numerator, denominator) -> Decimal | str
    magnitude(value) -> Decimal | str
    change(figure, year_earlier) -> Decimal | str      figure / year_earlier - 1
    days(balance, flow) -> Decimal | str                balance * 365 / flow
        An operand is a Decimal, a reason string from REASONS (carried to the result, the first
        operand's winning) or None (NOT_IN_HANDOFF; for `change`'s year_earlier, NO_YEAR_EARLIER).
        A zero or negative denominator (the flow of `days`, the year-earlier figure of `change`)
        gives DENOMINATOR. A result is the division at 38 digits, half-even, quantized to six
        decimals (`Decimal("0.000001")`): its exponent is -6. `magnitude` is `abs` and carries
        a reason. A result is a Decimal or a reason, never a float.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal as D
from fractions import Fraction

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow import credit_snapshot_trailing as tr

GBP = "GBP millions"
ENDS = (
    *(date(2024, m, d) for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))),
    *(date(2025, m, d) for m, d in ((3, 31), (6, 30), (9, 30), (12, 31))),
)


def quarters(values, unit=GBP):
    return [tr.Quarter(end, None if v is None else D(v), unit) for end, v in zip(ENDS, values)]


EBITDA = quarters(["70.0", "72.0", "74.0", "76.0", "74.0", "76.0", "78.0", "80.0"])
INTEREST = quarters(["15.0", "15.0", None, "16.0", "16.0", "16.0", "17.0", "17.0"])
REVENUE = quarters(["280.0", "290.0", "300.0", "310.0", "300.0", "310.0", "320.0", "330.0"])


def is_reason(x):
    return isinstance(x, str) and x in tr.REASONS


# --- the closed reasons ----------------------------------------------------------------------


def test_reasons_are_a_closed_tuple_of_reader_words():
    assert isinstance(tr.REASONS, tuple)
    assert set(tr.REASONS) == {
        "not in handoff",
        "no row of this name",
        "a quarter of the four is missing",
        "the four quarters are not consecutive",
        "the figures are in different units",
        "the figures cannot be added exactly",
        "the denominator is zero or negative",
        "needs the add-back split for this period",
        "stated twice",
        "the year-earlier column is not on the sheet",
        "no add-back rows",
        "the app's model holds no figure for this period",
        "the instrument table gives the latest balance only",
        "shown in the LTM column only",
        "no definition is ruled for this row",
        "the period could not be read",  # RC30
    }
    assert len(set(tr.REASONS)) == len(tr.REASONS)
    assert tr.QUARTER_MISSING == "a quarter of the four is missing"
    assert tr.PERIOD_UNREADABLE == "the period could not be read"  # RC30
    assert tr.NEEDS_SPLIT == "needs the add-back split for this period"


# --- the window and the trailing sum (CS-R5) -------------------------------------------------


def test_window_is_the_four_quarters_ending_on_the_column_end():
    four = tr.window(EBITDA, date(2025, 12, 31))
    assert [q.end for q in four] == list(ENDS[4:])
    assert [q.value for q in four] == [D("74.0"), D("76.0"), D("78.0"), D("80.0")]
    assert [q.end for q in tr.window(EBITDA, date(2024, 12, 31))] == list(ENDS[:4])


def test_window_of_the_nine_month_column_ends_where_the_third_quarter_ends():
    four = tr.window(EBITDA, date(2025, 9, 30))  # Q4 2024 to Q3 2025
    assert [q.end for q in four] == list(ENDS[3:7])


@pytest.mark.parametrize("end", ENDS[:3])
def test_window_refuses_when_fewer_than_four_quarters_end_by_then(end):
    # Q1 to Q3 2024 have one, two and three quarters on the sheet: never shrunk
    assert tr.window(EBITDA, end) == tr.QUARTER_MISSING


def test_window_refuses_an_end_date_no_quarter_has():
    assert tr.window(EBITDA, date(2025, 11, 30)) == tr.QUARTER_MISSING


def test_window_refuses_four_quarters_that_are_not_consecutive():
    skipped = [q for q in EBITDA if q.end != date(2024, 9, 30)]  # Q3 2024 not on the sheet
    assert tr.window(skipped, date(2025, 3, 31)) == tr.NOT_CONSECUTIVE


def test_trailing_sum_is_the_exact_sum_of_the_four():
    # 74.0 + 76.0 + 78.0 + 80.0 = 308.0 (the fiscal year 2025); 70.0 + 72.0 + 74.0 + 76.0 = 292.0
    assert tr.trailing_sum(tr.window(EBITDA, date(2025, 12, 31))) == D("308.0")
    assert tr.trailing_sum(tr.window(EBITDA, date(2024, 12, 31))) == D("292.0")
    # 76.0 + 74.0 + 76.0 + 78.0 = 304.0 (the nine months to Q3 2025 as a window)
    assert tr.trailing_sum(tr.window(EBITDA, date(2025, 9, 30))) == D("304.0")


def test_trailing_sum_of_a_window_with_a_gap_is_refused_and_every_window_with_it_is():
    # Cash interest of Q3 2024 is written `–`: the four windows that hold it end Q3 2024, Q4 2024,
    # Q1 2025 and Q2 2025 (the first is also short of quarters); none is summed
    windows = [tr.window(INTEREST, end) for end in ENDS[2:]]
    results = [w if isinstance(w, str) else tr.trailing_sum(w) for w in windows]
    assert results[:4] == [tr.QUARTER_MISSING] * 4
    # Q3 2025 (Q4 2024 to Q3 2025): 16.0 + 16.0 + 16.0 + 17.0 = 65.0
    # Q4 2025 (Q1 to Q4 2025): 16.0 + 16.0 + 17.0 + 17.0 = 66.0
    assert results[4:] == [D("65.0"), D("66.0")]


def test_trailing_sum_refuses_mixed_units():
    mixed = quarters(["74.0", "76.0", "78.0", "80.0"])
    mixed[2] = mixed[2]._replace(unit="USD millions")
    assert tr.trailing_sum(mixed) == tr.UNITS


def test_trailing_sum_refuses_a_set_that_is_not_four():
    assert tr.trailing_sum(EBITDA[:3]) == tr.QUARTER_MISSING
    assert tr.trailing_sum(EBITDA[:5]) == tr.QUARTER_MISSING


def test_trailing_sum_refuses_a_sum_that_does_not_fit_38_digits():
    big = D("9" * 38)  # 38 nines; adding 1.5 needs 40 digits and drops a non-zero digit
    four = quarters(["0", "0", "0", "0"])
    four[0] = four[0]._replace(value=big)
    four[1] = four[1]._replace(value=D("1.5"))
    assert tr.trailing_sum(four) == tr.NOT_EXACT


# --- ratios: hand figures --------------------------------------------------------------------


def test_leverage_and_cover_by_hand():
    # Total leverage Q4 2024: 1,380.0 / 292.0 = 4.7260274 -> 4.726027
    assert tr.ratio(D("1380.0"), D("292.0")) == D("4.726027")
    # Interest cover Q4 2025: 308.0 / 66.0 = 4.6666667 -> 4.666667
    assert tr.ratio(D("308.0"), D("66.0")) == D("4.666667")
    # Net leverage FY2025: (1,450.0 - 174.3) / 308.0 = 1,275.7 / 308.0 = 4.1418831 -> 4.141883
    assert tr.ratio(D("1450.0") - D("174.3"), D("308.0")) == D("4.141883")
    # FCF to debt keeps the written sign of a negative cash flow: -20.0 / 1,000.0 = -0.02
    assert tr.ratio(D("-20.0"), D("1000.0")) == D("-0.020000")


def test_a_ratio_is_written_at_six_decimals_half_even():
    assert tr.ratio(D(1), D(3)).as_tuple().exponent == -6
    assert tr.ratio(D(1), D(2000000)) == D(0)  # 0.0000005 ties to the even 0.000000
    assert tr.ratio(D(3), D(2000000)) == D("0.000002")  # 0.0000015 ties to the even 0.000002


def test_a_zero_or_negative_denominator_is_refused():
    assert tr.ratio(D(1), D(0)) == tr.DENOMINATOR
    assert tr.ratio(D(1), D(-2)) == tr.DENOMINATOR


def test_a_reason_or_a_missing_operand_is_carried_not_computed():
    assert tr.ratio(tr.NEEDS_SPLIT, D(2)) == tr.NEEDS_SPLIT
    assert tr.ratio(D(2), tr.QUARTER_MISSING) == tr.QUARTER_MISSING
    assert tr.ratio(tr.NO_ROW, tr.QUARTER_MISSING) == tr.NO_ROW  # the first operand's reason wins
    assert tr.ratio(None, D(2)) == tr.NOT_IN_HANDOFF
    assert tr.ratio(D(2), None) == tr.NOT_IN_HANDOFF


def test_change_on_the_year_earlier_by_hand():
    # Revenue Q1 2025 / Q1 2024 - 1: 300.0 / 280.0 - 1 = 0.0714286 -> 0.071429
    assert tr.change(D("300.0"), D("280.0")) == D("0.071429")
    # Downside FY2026 against FY2025: 1,240.0 / 1,260.0 - 1 = -0.0158730 -> -0.015873
    assert tr.change(D("1240.0"), D("1260.0")) == D("-0.015873")
    assert tr.change(D(1), D(0)) == tr.DENOMINATOR
    assert tr.change(D(1), D(-5)) == tr.DENOMINATOR
    assert tr.change(D(1), None) == tr.NO_YEAR_EARLIER
    assert tr.change(None, D(1)) == tr.NOT_IN_HANDOFF
    assert tr.change(tr.NEEDS_SPLIT, D(1)) == tr.NEEDS_SPLIT


def test_days_use_the_period_end_balance_over_the_window_flow():
    # DSO Q4 2025: 220.0 x 365 / (300.0 + 310.0 + 320.0 + 330.0 = 1,260.0) = 80,300 / 1,260
    flow = tr.trailing_sum(tr.window(REVENUE, date(2025, 12, 31)))
    assert flow == D("1260.0")
    assert tr.days(D("220.0"), flow) == D("63.730159")
    # DPO Q4 2025: 114.0 x 365 / 550.0 = 41,610 / 550 = 75.654545 (cost of sales by magnitude)
    assert tr.days(D("114.0"), tr.magnitude(D("-550.0"))) == D("75.654545")
    assert tr.days(D(1), D(0)) == tr.DENOMINATOR


# --- signs: a ratio defined by magnitude does not care how the outflow was written (H2) ------


def test_magnitude():
    assert tr.magnitude(D("-64.0")) == D("64.0")
    assert tr.magnitude(D("64.0")) == D("64.0")
    assert tr.magnitude(tr.NO_ROW) == tr.NO_ROW
    assert tr.magnitude(None) == tr.NOT_IN_HANDOFF


@pytest.mark.parametrize("written", ["-66.0", "66.0"])
def test_interest_cover_is_the_same_whichever_sign_the_interest_was_written(written):
    assert tr.ratio(D("308.0"), tr.magnitude(D(written))) == D("4.666667")


@pytest.mark.parametrize("written", ["-65.0", "65.0"])
def test_capex_to_revenue_is_the_same_whichever_sign_capex_was_written(written):
    # |capex| / revenue = 65.0 / 1,260.0 = 0.0515873 -> 0.051587
    assert tr.ratio(tr.magnitude(D(written)), D("1260.0")) == D("0.051587")


# --- properties (hypothesis) -----------------------------------------------------------------

amounts = st.decimals(min_value=-(10**6), max_value=10**6, places=2, allow_nan=False)
positive = st.decimals(min_value=D("0.01"), max_value=10**6, places=2, allow_nan=False)
KEYS = settings(max_examples=100, deadline=None)  # scoped to these tests, no global profile


@KEYS
@given(st.lists(amounts, min_size=4, max_size=4))
def test_four_quarters_of_a_year_sum_to_that_year(values):
    four = [tr.Quarter(end, v, GBP) for end, v in zip(ENDS[4:], values, strict=True)]
    year = sum((Fraction(v) for v in values), Fraction(0))  # exact, independent of Decimal
    got = tr.trailing_sum(tr.window(four, date(2025, 12, 31)))
    assert isinstance(got, D) and Fraction(got) == year


@KEYS
@given(st.lists(amounts, min_size=4, max_size=4), st.permutations(range(4)))
def test_permuting_a_window_does_not_change_the_sum(values, order):
    four = [tr.Quarter(end, v, GBP) for end, v in zip(ENDS[4:], values, strict=True)]
    permuted = [four[i] for i in order]
    got, want = tr.trailing_sum(permuted), tr.trailing_sum(four)
    assert isinstance(got, D) and isinstance(want, D)  # a figure, not a reason
    assert got == want


@KEYS
@given(amounts, amounts.filter(lambda x: x != 0))
def test_flipping_the_sign_of_an_outflow_does_not_change_a_ratio_by_magnitude(top, outflow):
    for fn in (tr.ratio, tr.days):
        got, flipped = fn(top, tr.magnitude(outflow)), fn(top, tr.magnitude(-outflow))
        assert isinstance(got, D) and isinstance(flipped, D)  # a figure, not a reason
        assert got == flipped


@KEYS
@given(amounts, amounts, positive)
def test_no_input_yields_a_float(a, b, c):
    four = [tr.Quarter(end, v, GBP) for end, v in zip(ENDS[4:], (a, b, c, a), strict=True)]
    results = [
        tr.trailing_sum(four),
        tr.ratio(a, b),
        tr.ratio(a, c),
        tr.change(a, b),
        tr.change(a, c),
        tr.days(a, c),
        tr.days(a, b),
        tr.magnitude(a),
    ]
    for result in results:
        assert not isinstance(result, float)
        assert isinstance(result, D) or is_reason(result)
    for result in results:
        if isinstance(result, D) and result is not results[-1] and result is not results[0]:
            assert result.as_tuple().exponent == -6


MISSING = st.one_of(st.none(), st.sampled_from(tr.REASONS))


@KEYS
@given(MISSING, amounts)
def test_any_missing_input_yields_a_reason_never_a_number(missing, other):
    for result in (
        tr.ratio(missing, other),
        tr.ratio(other, missing),
        tr.change(missing, other),
        tr.change(other, missing),
        tr.days(missing, other),
        tr.days(other, missing),
        tr.magnitude(missing),
    ):
        assert is_reason(result)


@KEYS
@given(st.integers(min_value=0, max_value=3), amounts)
def test_a_window_with_a_missing_quarter_is_never_a_partial_sum(position, value):
    values = [value] * 4
    four = [tr.Quarter(end, v, GBP) for end, v in zip(ENDS[4:], values, strict=True)]
    four[position] = four[position]._replace(value=None)
    assert tr.trailing_sum(four) == tr.QUARTER_MISSING


# --- RC20: consecutive means three calendar months apart, within seven days -----------------------


def q(end, value):
    return tr.Quarter(end, D(value), GBP)


def total(series, end):
    """The trailing sum over the window ending `end`, or the reason the window or sum gave."""
    four = tr.window(series, end)
    return four if isinstance(four, str) else tr.trailing_sum(four)


def test_a_31_january_fiscal_year_is_four_consecutive_quarters():
    # ends 2024-04-30, 2024-07-31, 2024-10-31, 2025-01-31 (steps of 92, 92 and 92 days)
    # 10.5 + 11.5 + 12.5 + 13.5 = 48.0
    series = [
        q(date(2024, 4, 30), "10.5"),
        q(date(2024, 7, 31), "11.5"),
        q(date(2024, 10, 31), "12.5"),
        q(date(2025, 1, 31), "13.5"),
    ]
    assert total(series, date(2025, 1, 31)) == D("48.0")


def test_a_31_august_fiscal_year_is_four_consecutive_quarters():
    # ends 2024-11-30, 2025-02-28 (3 months after Nov 30 clamps to Feb 28), 2025-05-31, 2025-08-31
    # 20.0 + 21.0 + 22.0 + 23.0 = 86.0
    series = [
        q(date(2024, 11, 30), "20.0"),
        q(date(2025, 2, 28), "21.0"),
        q(date(2025, 5, 31), "22.0"),
        q(date(2025, 8, 31), "23.0"),
    ]
    assert total(series, date(2025, 8, 31)) == D("86.0")


def test_thirteen_week_quarter_ends_as_the_transdigm_handoff_dates_them_are_consecutive():
    # 2024-03-30, 2024-06-29, 2024-09-28, 2024-12-28: each one day short of three months after
    # the one before (91 days apart; 2024-03-30 + 3 months = 2024-06-30, and so on)
    # 100.0 + 110.0 + 120.0 + 130.0 = 460.0
    series = [
        q(date(2024, 3, 30), "100.0"),
        q(date(2024, 6, 29), "110.0"),
        q(date(2024, 9, 28), "120.0"),
        q(date(2024, 12, 28), "130.0"),
    ]
    assert total(series, date(2024, 12, 28)) == D("460.0")


@pytest.mark.parametrize(("days_off", "accepted"), [(-7, True), (7, True), (-8, False), (8, False)])
def test_a_step_seven_days_off_three_months_is_accepted_and_eight_is_refused(days_off, accepted):
    # 2025-09-30 + 3 months = 2025-12-30; the last end is that date moved by `days_off`
    # accepted: 1.0 + 2.0 + 3.0 + 4.0 = 10.0
    last = date(2025, 12, 30) + timedelta(days=days_off)
    series = [
        q(date(2025, 3, 31), "1.0"),
        q(date(2025, 6, 30), "2.0"),
        q(date(2025, 9, 30), "3.0"),
        q(last, "4.0"),
    ]
    got = total(series, last)
    assert got == (D("10.0") if accepted else tr.NOT_CONSECUTIVE)


# --- a duplicate end date is stated twice, wherever it falls and in whatever order ----------------

BASE = [
    q(date(2024, 12, 31), "70.0"),
    q(date(2025, 3, 31), "74.0"),
    q(date(2025, 6, 30), "76.0"),
    q(date(2025, 9, 30), "78.0"),
    q(date(2025, 12, 31), "80.0"),
]
E = date(2025, 12, 31)


@pytest.mark.parametrize("position", [4, 3, 2, 1])  # E, E-3m, E-6m, E-9m
@pytest.mark.parametrize("restated_first", [False, True])
def test_two_quarters_with_the_same_end_date_are_stated_twice(position, restated_first):
    restated = BASE[position]._replace(value=BASE[position].value + D("10.0"))
    series = [restated, *BASE] if restated_first else [*BASE, restated]
    assert tr.window(series, E) == tr.STATED_TWICE


@KEYS
@given(st.permutations(range(6)), st.sampled_from([1, 2, 3, 4, None]))
def test_shuffling_the_input_never_changes_the_window(order, duplicate):
    series = list(BASE)
    if duplicate is not None:
        series.append(BASE[duplicate]._replace(value=BASE[duplicate].value + D("10.0")))
    series = [series[i] for i in order if i < len(series)]
    want = tr.window(BASE, E) if duplicate is None else tr.STATED_TWICE
    assert tr.window(series, E) == want


# --- lows -----------------------------------------------------------------------------------------


def test_magnitude_of_a_forty_digit_value_is_exact():
    digits = "1234567890123456789012345678901234567890"
    got = tr.magnitude(D("-" + digits))
    assert isinstance(got, D) and got.as_tuple().digits == tuple(map(int, digits))
    assert not got.is_signed()


def test_a_ratio_whose_quotient_overflows_is_not_exact_and_never_raises():
    # 1E+40 / 1E-10 = 1E+50, which needs 57 digits at six decimals
    assert tr.ratio(D("1E+40"), D("1E-10")) == tr.NOT_EXACT


@pytest.mark.parametrize("top", ["-0", "-0.0000001"])
def test_a_negative_zero_result_is_returned_as_positive_zero(top):
    got = tr.ratio(D(top), D(5))
    assert isinstance(got, D) and got == 0 and not got.is_signed()
