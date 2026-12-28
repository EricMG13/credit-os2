"""ANALYTICAL-Q-012: growth, share and decline patterns accept ASCII digits only."""

from __future__ import annotations

import re

import pytest

from deploy_workflow.owners import cp2a, cp2g

PATTERNS = [cp2g.GROWTH_PATTERN, cp2g.FRACTION_PATTERN, cp2a.DECLINE_PATTERN]


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("value", ["0.\u0665", "0.\uff15", "0.5\u0665"])
def test_non_ascii_digits_are_refused(pattern, value):
    assert re.search(pattern, value) is None


@pytest.mark.parametrize("pattern", PATTERNS)
@pytest.mark.parametrize("value", ["0", "1", "0.05", "0.1234", "1.00"])
def test_ascii_values_are_accepted(pattern, value):
    assert re.search(pattern, value) is not None
