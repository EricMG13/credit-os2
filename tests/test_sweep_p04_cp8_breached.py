"""CP-8 `breached`: strictly beyond the recorded level; equal is not a breach."""

from decimal import Decimal as D

import pytest

from deploy_workflow.owners.cp8 import RecordedSize, breached


@pytest.mark.parametrize(
    ("comparator", "value", "expected"),
    [
        ("above", "6.00", False),
        ("above", "6.01", True),
        ("above", "5.99", False),
        ("below", "2.00", False),
        ("below", "1.99", True),
        ("below", "2.01", False),
    ],
)
def test_breach_is_strict(comparator: str, value: str, expected: bool) -> None:
    level = D("6.00") if comparator == "above" else D("2.00")
    assert breached(RecordedSize(comparator, level), D(value)) is expected


def test_no_size_or_no_value_is_none() -> None:
    assert breached(None, D("6.00")) is None
    assert breached(RecordedSize("above", D("6.00")), None) is None
