"""ENGINE-Q-015: a negative-zero outflow stays an unsigned zero."""

from decimal import Decimal

import pytest

from deploy_vii.statement_validation import outflow_amount


@pytest.mark.parametrize("text", ["-0", "-0.00", "0", "0.00"])
def test_zero_outflow_is_unsigned(text: str) -> None:
    assert str(outflow_amount(Decimal(text))) == text.lstrip("-")


@pytest.mark.parametrize("text", ["12.5", "-12.5"])
def test_nonzero_outflow_is_negative(text: str) -> None:
    assert str(outflow_amount(Decimal(text))) == "-12.5"
