"""CP-2H: an oversized percent threshold is a `Trigger terms not found` SourceIssue, not a
decimal.InvalidOperation in `_Test.headroom` (P04 Q28)."""

from decimal import Decimal

import pytest

from deploy_workflow.owners import cp2h as h


def _pages(row: str) -> list[str]:
    reg = "\nAlder Ratings  Senior  A  Stable  2025-01-01"
    return [
        f"Published January 5, 2025.\n{h.REGISTER_HEADER}{reg}",
        f"{h.SCALE_HEADER}\n1  A  A\n2  BBB  BBB",
        f"Published January 5, 2025.\n{h.TERMS_HEADER}\nAlder Ratings  Downgrade  {row}",
    ]


@pytest.mark.parametrize("digits", [36, 45])
def test_oversized_percent_threshold_is_a_source_issue(digits: int) -> None:
    with pytest.raises(h.SourceIssue, match="^Trigger terms not found$"):
        h.parse_ratings(_pages(f"Free cash flow to total debt  Below  {'9' * digits}.0%"))


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("Total debt to EBITDA  Above  5.50x", "5.5"),
        ("Free cash flow to total debt  Below  15.0%", "0.15"),
    ],
)
def test_realistic_threshold_parses_exactly(row: str, expected: str) -> None:
    assert h.parse_ratings(_pages(row)).triggers[0].threshold == Decimal(expected)
