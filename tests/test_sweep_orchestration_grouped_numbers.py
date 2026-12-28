"""Sweep orchestration: a grouped number's first group is 1-3 digits, not led by 0
(ORCHESTRATION-Q-011). One cell means one number. Offline."""

from __future__ import annotations

from decimal import Decimal

import pytest

from deploy_workflow.handoff_schemas import PLAIN_NUMBER
from deploy_workflow.owners.cpos_cp1_check import _NUMBER
from deploy_workflow.owners.cpos_forecast import _signed

BAD = ["0,500", "1234,567", "12345,678.9", "-0,500", "01,234", "1,23", "1,2345"]
GOOD = ["0", "0.5", "1,234", "-1,234.5", "12,345,678", "999,999", "1234", "500", "0.001"]


@pytest.mark.parametrize("cell", BAD)
def test_misgrouped_number_is_not_plain(cell):
    assert PLAIN_NUMBER.fullmatch(cell) is None
    assert _NUMBER.fullmatch(cell) is None


@pytest.mark.parametrize("cell", GOOD)
def test_valid_forms_stay_plain(cell):
    assert PLAIN_NUMBER.fullmatch(cell) is not None
    assert _NUMBER.fullmatch(cell) is not None


@pytest.mark.parametrize("cell", ["0,500", "1234,567", "(1234,567)", "+0,500", "-1234,567"])
def test_forecast_signed_refuses_misgrouped(cell):
    assert _signed(cell) is None


@pytest.mark.parametrize(
    ("cell", "value"),
    [
        ("0", "0"),
        ("0.5", "0.5"),
        ("1,234", "1234"),
        ("(1,234.5)", "-1234.5"),
        ("-1,234", "-1234"),
        ("+1,234", "1234"),
        ("\u22121,234", "-1234"),
        ("1234", "1234"),
    ],
)
def test_forecast_signed_keeps_valid_forms(cell, value):
    assert _signed(cell) == Decimal(value)
