"""CP-2G break tests at the level: fcf and coverage hit at equality, liquidity does not,
leverage hits at equality."""

from decimal import Decimal as D

import pytest

from deploy_workflow.owners import cp2g


@pytest.mark.parametrize(
    ("kind", "below", "at", "above"),
    [
        ("fcf", True, True, False),  # value <= level
        ("coverage", True, True, False),  # value <= level
        ("liquidity", True, False, False),  # value < level
        ("total_leverage", False, True, True),  # value >= level
        ("net_leverage", False, True, True),  # value >= level
    ],
)
def test_hit_at_level_and_one_step_either_side(
    kind: cp2g.BreakKind, below: bool, at: bool, above: bool
) -> None:
    level = D("2.5")
    assert cp2g._hit(kind, level - D("0.01"), level) is below
    assert cp2g._hit(kind, level, level) is at
    assert cp2g._hit(kind, level + D("0.01"), level) is above
