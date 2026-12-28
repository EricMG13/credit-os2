"""D944 regressions for facility rate classification and row refusals."""

from decimal import Decimal

import pytest

from tests.test_qa_s6_facilities import MATURITY, _block, _cp1, _facility
from tests.test_qa_s6_facility_rows import (
    TERM_LOAN,
    _answer,
    _exact,
    _files,
    _floating,
    _register,
    _row_limits,
    _typed_register,
)


@pytest.mark.parametrize("rate_type", ["-", "–", "—", "n/a"])
@pytest.mark.parametrize(
    ("coupon", "answer"),
    [("4.00%", _answer()), ("+3.25%", _floating("3.25", None))],
    ids=["fixed", "spread"],
)
def test_unstated_rate_type_lets_the_coupon_settle_the_kind(rate_type, coupon, answer):
    row = f"| North Revolver | USD | 90 | 20 | 50 | {coupon} | - | - |"
    assert _row_limits(_exact(answer, _cp1() + _typed_register(row, rate_type))) == []


@pytest.mark.parametrize(
    ("answer", "term"),
    [(_answer(), "fixed rate"), (_floating("4.00", None), "spread")],
)
def test_variable_with_only_a_plain_coupon_leaves_a_rate_gap(answer, term):
    row = "| North Revolver | USD | 90 | 20 | 50 | 4.00% | - | - |"
    cp1 = _cp1() + _typed_register(row, "Variable")
    assert _row_limits(_exact(answer, cp1)) == [
        (
            f"North Revolver: Financial foundation's debt table gives no figure for its {term}, "
            "so it was not checked."
        )
    ]


@pytest.mark.parametrize("coupon", ["-5.25%", "−5.25%"])
def test_negative_coupon_does_not_confirm_a_positive_fixed_rate(coupon):
    row = f"| North Revolver | USD | 90 | 20 | 50 | {coupon} | - | - |"
    # A separate positive figure lets the printed-value check pass without settling the row.
    cp1 = _cp1() + _register(row) + "\nSouth Term Loan pays 5.25%.\n"
    assert _row_limits(_exact(_answer(rate="5.25"), cp1)) == [
        (
            "North Revolver: its fixed rate could not be checked against Financial foundation's "
            "debt table."
        )
    ]


@pytest.mark.parametrize(
    ("rates", "answer"),
    [("30% | - | -", _answer(rate="30")), ("- | 2000 | 1000", _floating("20", "10"))],
    ids=["fixed", "spread-and-floor"],
)
def test_rate_at_the_ceiling_is_accepted(rates, answer):
    cp1 = _cp1() + _register(f"| North Revolver | USD | 90 | 20 | 50 | {rates} |")
    exact = _exact(answer, cp1)
    assert _row_limits(exact) == []
    assert Decimal(exact["facility_schedule"][0]["years"][0]["rate"]) == Decimal("0.30")


def test_above_ceiling_floor_needs_a_spread_to_refuse_a_fixed_answer():
    row = "| North Revolver | USD | 90 | 20 | 50 | 4.00% | - | 1100 |"
    cp1 = _cp1() + _typed_register(row, "Floating")
    with pytest.raises(ValueError) as kind_refused:
        _files(_answer(), cp1)
    assert "exceeds 10%" not in str(kind_refused.value)
    assert "has a fixed rate but its CP-1 debt row is floating" in str(kind_refused.value)
    cp1 = _cp1() + _typed_register(row.replace("| - |", "| 325 |"), "Floating")
    with pytest.raises(ValueError) as refused:
        _files(_answer(), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver CP-1 debt row floor_pct 11.00% exceeds 10%: "
        "leave the facility out"
    )


def test_expiry_is_refused_even_when_only_half_a_million_is_drawn():
    cp1 = _cp1() + _register("| North Revolver | USD | 90 | 0.5 | 50.5 | 4.00% | - | - |")
    with pytest.raises(ValueError) as refused:
        _files(_answer(balance=0, undrawn=50, treatment="expires"), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver balance 0 disagrees with its CP-1 debt row: "
        "write balance as 0.5 and state `repaid` or `refinanced`: `expires` is only for a "
        "facility with nothing drawn"
    )


@pytest.mark.parametrize("floor", ["0", "-"])
def test_fixed_answer_gets_no_floor_advice_for_a_zero_or_missing_floor(floor):
    cp1 = _cp1() + _register(f"| North Revolver | USD | 90 | 20 | 50 | - | 325 | {floor} |")
    with pytest.raises(ValueError) as refused:
        _files(_answer(), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver has a fixed rate but its CP-1 debt row is floating: "
        "write spread_pct as 3.25% with reference_rate, and fixed_rate_pct as null"
    )


def test_two_rate_kind_refusals_share_one_message():
    north = "| North Revolver | USD | 90 | 20 | 50 | - | 325 | - |"
    cp1 = _cp1() + _register(north, TERM_LOAN)
    answer = _block(
        [
            _facility("North Revolver", 20, "4.00", MATURITY, treatment="repaid", undrawn=30),
            _facility("South Term Loan", 30, "7.00", MATURITY, treatment="repaid")
            | {"fixed_rate_pct": None, "spread_pct": "2.00", "reference_rate": ["0.04"] * 3},
        ]
    )
    with pytest.raises(ValueError) as refused:
        _files(answer, cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver has a fixed rate but its CP-1 debt row is floating: "
        "write spread_pct as 3.25% with reference_rate, and fixed_rate_pct as null; "
        "facility South Term Loan has a floating rate but its CP-1 debt row is fixed: "
        "write fixed_rate_pct as 7.00% and the other rate fields as null"
    )


@pytest.mark.parametrize(
    ("scale", "amounts", "amount"),
    [
        (1, "20.12345 | 50.12345", "20.12345"),
        (1000, "20,000.25 | 50,000.25", "20000.25"),
    ],
)
def test_unrepresentable_row_amount_gives_the_full_refusal(scale, amounts, amount):
    cp1 = _cp1(scale) + _register(f"| North Revolver | USD | 90 | {amounts} | 4.00% | - | - |")
    with pytest.raises(ValueError) as refused:
        _files(_answer(scale=scale), cp1)
    assert str(refused.value) == (
        f"CP-2G: facility North Revolver CP-1 debt row balance {amount} "
        "does not fit the facility amount format: leave the facility out"
    )


def test_millions_allow_two_decimal_places_in_a_row_amount():
    cp1 = _cp1() + _register("| North Revolver | USD | 90 | 20.25 | 50.25 | 4.00% | - | - |")
    exact = _exact(_answer(balance="20.25"), cp1)
    assert _row_limits(exact) == []
    assert exact["facilities"][0]["balance"] == "20.25"
