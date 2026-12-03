"""V4-Q-04 out (D45): grid-row thresholds read as at base 930f567 (values from base output)."""

from decimal import Decimal

import pytest

from deploy_vii.cp4_legal import parse_threshold
from tests.test_cp4_legal_threshold import _step_issues


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("3/31/2026 4.50:1.00", Decimal("4.50")),
        ("Q4'25 5.00x", Decimal("5.00")),
        ("year 1 4.50x", Decimal("4.50")),
    ],
)
def test_grid_row_thresholds_are_read_as_at_base(text: str, expected: Decimal) -> None:
    assert parse_threshold(text, "multiple") == (expected, None)
    assert _step_issues(text, text, text, str(expected), "multiple") == []
