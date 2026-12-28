"""A CP-1 statement figure printed with a minus sign reads as an exact negative value.
Expected values are written by hand (AGENTS.md exact amounts, missing versus zero)."""

from decimal import Decimal

import pytest

from deploy_workflow.credit_os import cashflow


@pytest.mark.parametrize(
    ("printed", "expected"),
    [
        ("(1,234)", "-1234"),
        ("-1,234", "-1234"),
        ("−1,234", "-1234"),
        ("-5", "-5"),
        ("-0", "0"),
        ("(0)", "0"),
        ("1,234", "1234"),
        ("-1.50", "-1.50"),
    ],
)
def test_signed_cells_read_as_exact_values(printed: str, expected: str) -> None:
    cell = cashflow.source_cell(printed, "money")
    assert cell["status"] == "value"
    assert Decimal(str(cell["exact"])) == Decimal(expected)
    assert not str(cell["exact"]).startswith("-0")


@pytest.mark.parametrize(
    "printed", ["(1,234", "1,234)", "--5", "-", "-1,23", "(-5)", "-(5)", "- 5", "−-5"]
)
def test_malformed_cells_stay_unavailable(printed: str) -> None:
    cell = cashflow.source_cell(printed, "money")
    assert cell["status"] == "na"
    assert cell["exact"] is None
