"""V4-Q-22 round 2: a letter beside a digit is a boundary, so these whole quotes are accepted."""

import pytest

from tests.test_cp4_legal_threshold import _step_issues

_CUT = "starts or ends inside a number"


@pytest.mark.parametrize(
    ("span", "quote", "value", "unit"),
    [
        ("The LTV shall not exceed 65 per cent.2 See note.", "65 per cent", "65", "percent"),
        ("The ratio shall not exceed 4.50x1 at any time.", "4.50x", "4.50", "multiple"),
        (
            "22.1Leverage. The ratio shall not exceed 4.50x.",
            "Leverage. The ratio shall not exceed 4.50x",
            "4.50",
            "multiple",
        ),
    ],
)
def test_letter_edge_beside_digit_is_not_a_cut(
    span: str, quote: str, value: str, unit: str
) -> None:
    issues = _step_issues(span, quote, quote, value, unit)
    assert not any(_CUT in issue for issue in issues)
