"""ANALYTICAL-Q-009-r2: a bare year after a currency code is a year, not an amount."""

from __future__ import annotations

import pytest

from deploy_workflow import method_scripts as ms
from deploy_workflow.method_scripts_cp2h import _figures
from deploy_workflow.method_scripts_cp4 import COVENANT_HEADROOM

TABLES = ms._loaded(COVENANT_HEADROOM).tables


@pytest.mark.parametrize(
    "cell", ["7.5x springing on USD 2028 notes", "7.5x on EUR 2026 TLB", "7.5x on GBP 2027 bonds"]
)
def test_year_after_currency_code_is_not_a_figure(cell):
    found = _figures(cell, TABLES)
    assert [(f.value, f.unit) for f in found] == [(7.5, "x")]


@pytest.mark.parametrize(
    ("cell", "value"),
    [
        ("USD 2,028m", 2028.0),
        ("USD 2028m", 2028.0),
        ("USD 2,028 million", 2028.0),
        ("USD 2028 million", 2028.0),
        ("$2028m", 2028.0),
    ],
)
def test_currency_amount_with_unit_is_a_figure(cell, value):
    assert [f.value for f in _figures(cell, TABLES)] == [value]
