"""Pin the exact Decimal read of a SOURCE_NUMBER spelling (literal expectations)."""

from decimal import Decimal

import pytest

from deploy_workflow.handoff_delivery import source_decimal


@pytest.mark.parametrize(
    ("lexeme", "text"),
    [
        ("1,234.50", "1234.50"),
        ("(12)", "-12"),
        ("(0)", "0"),
        ("-0.0", "0.0"),
        ("1,880", "1880"),
    ],
)
def test_source_decimal_exact(lexeme: str, text: str) -> None:
    got = source_decimal(lexeme)
    assert got == Decimal(text)
    assert str(got) == text
