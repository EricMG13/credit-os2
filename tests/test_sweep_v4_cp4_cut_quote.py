"""V4-Q-22: a threshold quote cut from inside a longer number is refused (F-V4-29)."""

import pytest

from tests.test_cp4_legal_threshold import _step_issues

_CUT = "starts or ends inside a number"


@pytest.mark.parametrize(
    ("span", "quote", "value", "unit"),
    [
        ("The Borrower shall not exceed 4.50x.", "50x", "50", "multiple"),
        ("The Borrower shall not exceed 12.5 per cent.", "5 per cent", "5", "percent"),
        ("The ratio shall not exceed 14.50 to 1.00.", "4.50 to 1.00", "4.50", "multiple"),
    ],
)
def test_cut_quote_is_refused(span: str, quote: str, value: str, unit: str) -> None:
    issues = _step_issues(span, quote, quote, value, unit)
    assert any(_CUT in issue for issue in issues)


@pytest.mark.parametrize(
    ("span", "quote", "value", "unit"),
    [
        ("The Borrower shall not exceed 4.50x.", "4.50x", "4.50", "multiple"),
        ("The Borrower shall not exceed 4.50x.", "shall not exceed 4.50x", "4.50", "multiple"),
        ("The Borrower shall not exceed 65 per cent.", "65 per cent", "65", "percent"),
        (
            "The ratio shall not exceed 4.50 to 1.00 on any Test Date.",
            "4.50 to 1.00",
            "4.50",
            "multiple",
        ),
    ],
)
def test_whole_quote_is_accepted(span: str, quote: str, value: str, unit: str) -> None:
    text = "4.50x" if quote.endswith("4.50x") else quote
    assert _step_issues(span, quote, text, value, unit) == []
