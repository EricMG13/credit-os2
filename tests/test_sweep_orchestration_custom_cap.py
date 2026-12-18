"""Sweep orchestration: the custom cap is the sum plus the hold rounded up to the whole dollar,
at most USD 50 (AGENTS.md; ORCHESTRATION-Q-013). Expected caps are literals from that rule. Offline."""

from __future__ import annotations

from decimal import Decimal

import pytest
from test_custom_estimate import _owned

from deploy_workflow.owners import cpos_custom

FIFTY = Decimal(50)


def _done():
    return cpos_custom.complete(["CP-4"], owned=_owned())


def _total() -> Decimal:
    return cpos_custom.estimate(_done(), compared=False, high=frozenset(), hold=Decimal(0)).total


def _cap(sum_with_hold: Decimal) -> int:
    hold = sum_with_hold - _total()
    return cpos_custom.estimate(_done(), compared=False, high=frozenset(), hold=hold).cap


@pytest.mark.parametrize(
    ("sum_with_hold", "cap"),
    [
        ("60", 50),  # over the ceiling
        ("50.01", 50),  # rounds up to 51, held at 50
        ("50.00", 50),
        ("49.01", 50),  # rounds up to 50
        ("49.00", 49),  # a whole dollar stays
        ("48.99", 49),
    ],
)
def test_cap_rounds_up_and_is_held_at_fifty(sum_with_hold, cap):
    assert _total() < FIFTY
    assert _cap(Decimal(sum_with_hold)) == cap


def test_a_large_hold_is_held_at_fifty():
    est = cpos_custom.estimate(_done(), compared=False, high=frozenset(), hold=Decimal("60"))
    assert est.cap == 50
