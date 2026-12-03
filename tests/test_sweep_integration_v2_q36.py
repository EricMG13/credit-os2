"""V2-Q36: a Decimal amount in model text must not pass through binary float.

Answer key: the amount's own digits (`Decimal(literal)`), and a refusal for a value `Number` cannot
hold; never a float's nearest value or a known zero. For an amount a float holds exactly the
result is what `model_validate_json` returned before.
"""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from deploy_vii.contracts import Contract
from deploy_vii.cp1_workflow import FinancialSubmission
from deploy_vii.financial_contracts import (
    ExactDecimals,
    Number,
    Observation,
    validate_json_exact,
)


class _Cell(Contract):
    amount: Number | None


def _parse(literal: str) -> Decimal | None:
    return validate_json_exact(_Cell, '{"amount":' + literal + "}").amount


def test_binary_float_loses_the_digits_the_model_wrote() -> None:
    """The cause: the plain parse rounds 1234567.8912345678 to a different Decimal."""
    plain = _Cell.model_validate_json('{"amount":1234567.8912345678}').amount
    assert plain != Decimal("1234567.8912345678")


@pytest.mark.parametrize(
    "literal",
    ["1234567.8912345678", "12345678.1234567891", "99999999.0000000001"],
)
def test_sixteen_plus_digit_amount_keeps_every_digit(literal: str) -> None:
    assert _parse(literal) == Decimal(literal)


@pytest.mark.parametrize(
    "literal",
    [
        "1e-400",
        "4e-30",
        "-1e-400",
        "0.00000000001",
        "0.1000000000000000055",
        "1e-999999999999999999999",
    ],
)
def test_tiny_amount_is_refused_not_read_as_zero(literal: str) -> None:
    with pytest.raises(ValidationError):
        validate_json_exact(_Cell, '{"amount":' + literal + "}")


@pytest.mark.parametrize(
    "literal",
    ["0.1", "1.10", "100.00", "1234567.891", "0.3", "1e-7", "-2.5", "7", "0"],
)
def test_amount_a_float_holds_is_exactly_what_the_plain_parse_gave(literal: str) -> None:
    text = '{"amount":' + literal + "}"
    plain = _Cell.model_validate_json(text)
    got = validate_json_exact(_Cell, text)
    assert got == plain
    assert got.model_dump_json() == plain.model_dump_json()


def test_a_value_number_cannot_hold_is_refused_as_before() -> None:
    """0.30000000000000004 has 17 decimal places: refused by both parses, never rounded to 0.3."""
    with pytest.raises(ValidationError):
        _Cell.model_validate_json('{"amount":0.30000000000000004}')
    with pytest.raises(ValidationError):
        validate_json_exact(_Cell, '{"amount":0.30000000000000004}')


def test_zero_point_one_plus_point_two_is_the_decimal_sum() -> None:
    total = _parse("0.1") + _parse("0.2")  # type: ignore[operator]
    assert total == Decimal("0.3")


def test_null_and_a_string_amount_still_parse() -> None:
    assert _parse("null") is None
    assert _parse('"1.10"') == Decimal("1.10")


def test_a_float_in_a_text_field_is_still_refused() -> None:
    class _Named(Contract):
        name: str
        amount: Number

    with pytest.raises(ValidationError):
        validate_json_exact(_Named, '{"name":1.5,"amount":1}')


def test_shape_error_is_the_plain_parse_error() -> None:
    with pytest.raises(ValidationError) as plain:
        _Cell.model_validate_json('{"amount":[1],"extra":1}')
    with pytest.raises(ValidationError) as exact:
        validate_json_exact(_Cell, '{"amount":[1],"extra":1}')
    assert exact.value.errors() == plain.value.errors()


def test_real_observation_keeps_its_digits() -> None:
    text = (
        '{"observation_id":"o1","status":"known","amount":1234567.8912345678,'
        '"citations":[{"source_id":"s1","source_sha256":"' + "a" * 64 + '",'
        '"locator":"p1","quote":"1,234,567.8912345678"}]}'
    )
    assert validate_json_exact(Observation, text).amount == Decimal("1234567.8912345678")


class _Exact(ExactDecimals, Contract):
    amount: Number


def test_exact_decimals_class_parses_through_its_own_classmethod() -> None:
    assert _Exact.model_validate_json('{"amount":1234567.8912345678}').amount == Decimal(
        "1234567.8912345678"
    )
    assert _Exact.model_validate_json(b'{"amount":1.10}').amount == Decimal("1.1")
    with pytest.raises(ValidationError):
        _Exact.model_validate_json('{"amount":1e-400}')


def test_the_cp1_financial_submission_reads_its_amounts_exactly() -> None:
    assert issubclass(FinancialSubmission, ExactDecimals)
    assert (
        FinancialSubmission.model_validate_json.__func__
        is ExactDecimals.model_validate_json.__func__
    )  # type: ignore[attr-defined]
