"""P09-Q15: a numeric chip quote matches a whole page number, not part of another."""

import pytest

from deploy_workflow.credit_os_chips import quote_span

CASES = [
    ("1", "issued 1,880 notes", None),
    ("1,880", "issued 1,880 notes", (7, 12)),
    ("1880", "issued 1,880 notes", (7, 12)),
    ("12", "margin 3.12x", None),
    ("3.12", "margin 3.12x", (7, 11)),
    ("12", "ratio 12.5x", None),
    ("1", "items 1,2 and 3", (6, 7)),
    ("1,880", "total 1,880,000", None),
    ("-5", "loss (5) in Q1", (5, 8)),
    ("2024", "2023-2024", (5, 9)),
]


@pytest.mark.parametrize(("quote", "text", "span"), CASES)
def test_quote_span_whole_number(quote: str, text: str, span: tuple[int, int] | None) -> None:
    assert quote_span(quote, text) == span
