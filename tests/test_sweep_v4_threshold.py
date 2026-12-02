"""V4-Q-04 (F-V4-29): a threshold split by format characters or spaces is never shifted."""

from decimal import Decimal

import pytest

from deploy_vii.cp4_legal import parse_threshold
from tests.test_cp4_legal_threshold import _row, _threshold_issues

ZW, BOM, WJ, SHY = "\u200b", "\ufeff", "\u2060", "\u00ad"


@pytest.mark.parametrize(
    ("text", "unit", "expected"),
    [
        (f"5{ZW}.0x", "multiple", Decimal("5.0")),
        (f"4{ZW}.50 to 1.00", "multiple", Decimal("4.50")),
        (f"12{ZW}.5%", "percent", Decimal("12.5")),
        (f"12{BOM}.5%", "percent", Decimal("12.5")),
        (f"5{WJ}.0x", "multiple", Decimal("5.0")),
        (f"5{SHY}.0x", "multiple", Decimal("5.0")),
        (f"1{ZW},500 x", "multiple", Decimal(1500)),
        ("5.00 to 1.00", "multiple", Decimal("5.00")),
        ("1,000x", "multiple", Decimal(1000)),
        ("5.00 . . . . 1.0x", "multiple", Decimal("1.0")),
    ],
)
def test_format_characters_are_removed_before_reading(
    text: str, unit: str, expected: Decimal
) -> None:
    assert parse_threshold(text, unit) == (expected, None)


@pytest.mark.parametrize(
    ("text", "unit"),
    [("5 .0x", "multiple"), ("12 .5%", "percent"), ("1 000x", "multiple")],
)
def test_a_number_split_by_a_space_is_refused_with_a_reason(text: str, unit: str) -> None:
    value, reason = parse_threshold(text, unit)
    assert value is None
    assert reason is not None and "split by a space" in reason


def test_validator_refuses_the_shifted_value_and_accepts_the_written_one() -> None:
    quote = f"Leverage not to exceed 4{ZW}.50 to 1.00"
    wrong = _row(quote, f"4{ZW}.50 to 1.00", "0.50", "<=")
    right = _row(quote, f"4{ZW}.50 to 1.00", "4.50", "<=")
    assert _threshold_issues("c", right, []) == []
    assert _threshold_issues("c", wrong, [])
