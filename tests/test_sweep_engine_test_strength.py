"""Pins found by hand-mutation in the engine sweep (ENGINE-Q-006).

Expected values are worked by hand from the module docstrings, not computed by the code under test.
Scope: `portfolio_export.quantity`. Synthetic inputs only.
"""

from decimal import Decimal

import pytest

from deploy_vii.inputs.portfolio_export import quantity

# --- ENGINE-Q-006: multipliers -------------------------------------------------------------------
# half_unit = 5 x 10^-(places+1) x scale: "1.5bn" has one place, so 0.05 x 10^9 = 50,000,000.


@pytest.mark.parametrize(
    ("text", "value", "scale", "half_unit"),
    [
        ("2.5k", Decimal(2500), Decimal(1000), Decimal(50)),
        ("1.5bn", Decimal(1_500_000_000), Decimal(10**9), Decimal(50_000_000)),
        ("$4mm", Decimal(4_000_000), Decimal(10**6), Decimal(500_000)),
        ("3m", Decimal(3_000_000), Decimal(10**6), Decimal(500_000)),
    ],
)
def test_a_multiplier_suffix_scales_the_value_and_its_rounding(text, value, scale, half_unit):
    found = quantity(text)
    assert found is not None
    assert (found.value, found.scale, found.half_unit) == (value, scale, half_unit)
