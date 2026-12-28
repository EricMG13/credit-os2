"""Low batch item 8: a zero written with an exponent beyond Decimal's range is accepted as the
zero the plain parse (`model_validate_json`, before V2-Q36) read, not refused; a non-zero amount
Decimal cannot hold is still refused. Answer key: the plain parse's own result, and probe
q36r2_rule (scratchpad), which must show no VERDICT difference for these literals."""

import pytest
from pydantic import ValidationError

from deploy_vii.contracts import Contract
from deploy_vii.financial_contracts import Number, validate_json_exact


class _Cell(Contract):
    amount: Number | None


ZEROS = [
    "0e1000000000000000000",
    "0E1000000000000000000",
    "0.000e1000000000000000000",
    "0e-1999999999999999998",
    "-0e99999999999999999999999",
    "-0.0e-99999999999999999999999",
]


@pytest.mark.parametrize("literal", ZEROS)
def test_a_zero_beyond_decimals_exponent_range_reads_as_the_plain_parse_read_it(
    literal: str,
) -> None:
    text = '{"amount":' + literal + "}"
    plain = _Cell.model_validate_json(text).amount
    exact = validate_json_exact(_Cell, text).amount
    assert exact is not None
    assert str(exact) == str(plain)
    assert exact.is_zero()


@pytest.mark.parametrize(
    "literal", ["1e1000000000000000000", "-1e-1999999999999999998", "0.1e1000000000000000000"]
)
def test_a_non_zero_amount_beyond_the_range_is_still_refused(literal: str) -> None:
    with pytest.raises(ValidationError):
        validate_json_exact(_Cell, '{"amount":' + literal + "}")
