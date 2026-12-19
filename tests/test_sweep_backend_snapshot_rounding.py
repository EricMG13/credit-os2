"""BACKEND-Q-020: display rounding of a negative figure in the Credit Snapshot payload.

Oracle: docs/rulings/2026-11-30-redo-review.md (A-1 a negative is in parentheses; A-2 half-up on the
written decimal; display rounding only). A negative that rounds to zero is drawn as plain zero, not
as a parenthesised zero.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from deploy_workflow import credit_snapshot_payload as payload


@pytest.mark.parametrize(
    ("value", "places", "drawn"),
    [
        ("-0.04", "0.1", "0.0"),  # rounds to zero: no parentheses
        ("-0.05", "0.1", "(0.1)"),  # half-up on the magnitude
        ("-0.049", "0.1", "0.0"),
        ("-1234.5", "1", "(1,235)"),
        ("0.04", "0.1", "0.0"),
        ("0.05", "0.1", "0.1"),
    ],
)
def test_a_negative_is_parenthesised_only_when_its_drawn_figure_is_not_zero(
    value: str, places: str, drawn: str
) -> None:
    assert payload._rounded(Decimal(value), places) == drawn


def test_a_negative_percent_that_rounds_to_zero_has_no_parentheses() -> None:
    assert payload._as_percent("-0.0004") == "0.0%"
    assert payload._as_percent("-0.0005") == "(0.1%)"
