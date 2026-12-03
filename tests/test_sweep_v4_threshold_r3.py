"""V4-Q-04 round 3 (F-V4-29): only what cannot join a threshold number may stand beside it."""

from decimal import Decimal

import pytest

from deploy_vii.cp4_legal import parse_threshold
from tests.test_cp4_legal_threshold import _row, _threshold_issues

LABELLED = [
    *(("FY25 4.50x", "4.50"), ("Test Date 1 4.50x", "4.50"), ("Year 1 4.50:1.00", "4.50")),
    *(("Year 2 4.25 to 1.00", "4.25"), ("Period 2 5.00x", "5.00"), ("Level 1 4.50x", "4.50")),
    *(("Step 3 4.00x", "4.00"), ("Tier 2 5.25x", "5.25"), ("7.10 4.50 to 1.00", "4.50")),
    *(("Total Net Leverage Ratio 1 4.50x", "4.50"), ("FY25 60%", "60")),
    ("Year 1 65 per cent", "65"),
]
REFUSED = [
    *("shall not exceed 4 . 50x", "12 . 5 per cent", "4 . 50 to 1.00", "4 ·50x", "4 ．50x"),
    *(f"4{point}50x" for point in "·⋅∙・･⸱‧﹒•"),
    "shall not be less than ·50x",
    *(f"shall not exceed 4{filler}.50 to 1.00" for filler in "ﾠᅠᅟ"),
    *("4.50 to 1 .50", "4.50:1 .50", "4.50 to 1 . 50", "Clause 21.2 4 .50 to 1.00"),
    *("Schedule 4 .50x", "Casino 4 .50x", "Item 12 .5%", "4, 50x", "1250 .5%", "2025 .50x"),
    *("1000 5x", "⁴ .50x", "4...50x"),
]


def _unit(text: str) -> str:
    return "percent" if text.endswith(("%", "cent")) else "multiple"


@pytest.mark.parametrize(("text", "expected"), LABELLED)
def test_a_grid_label_before_a_threshold_is_no_split(text: str, expected: str) -> None:
    assert parse_threshold(text, _unit(text)) == (Decimal(expected), None)


@pytest.mark.parametrize("text", REFUSED)
def test_a_number_its_neighbours_could_join_is_refused(text: str) -> None:
    value, reason = parse_threshold(text, _unit(text))
    assert value is None and reason is not None and "cannot be read" in reason


def test_the_reason_the_quote_cannot_be_read_is_reported() -> None:
    row = _row("shall not exceed 4.50x, tested at 1 5x", "4.50x", "4.50", "<=")
    assert any("split by a space" in issue for issue in _threshold_issues("c", row, []))
