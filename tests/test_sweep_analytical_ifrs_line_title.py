"""ANALYTICAL-Q-022: a line source locates the IFRS income statement title "Statement(s) of
Profit or (Loss)" as an income-statement unit, as the page path does (CP1H-R23)."""

from types import SimpleNamespace

import pytest

from deploy_workflow import financial_workflow as fw

BS = ["Consolidated Statement of Financial Position", "| Item | 2024 | 2023 |", "| Cash | 10 | 9 |"]
CF = ["Consolidated Statement of Cash Flows", "| CFO | 5 | 4 |"]
# Lines 1-3 balance sheet, 4-5 income statement, 6-7 cash flow.
EXPECTED = [(1, 3, "BS"), (4, 5, "IS"), (6, 7, "CFS")]


def _ranges(title: str) -> list[tuple[int, int, str | None]]:
    lines = [*BS, title, "| Revenue | 100 | 90 |", *CF]
    return fw._line_unit_ranges({i + 1: line for i, line in enumerate(lines)})


@pytest.mark.parametrize(
    "title",
    [
        "Consolidated Statements of Operations",
        "Consolidated Statement of Profit or Loss",
        "Consolidated Statements of Profit or (Loss)",
        "Consolidated Statement of Profit or Loss and Other Comprehensive Income",
    ],
)
def test_line_units_for_income_title(title: str) -> None:
    assert _ranges(title) == EXPECTED


def test_revenue_row_resolves_to_income_statement() -> None:
    lines = [*BS, "Consolidated Statement of Profit or Loss", "| Revenue | 100 | 90 |", *CF]
    spans = [SimpleNamespace(locator=f"line:{i + 1}", text=t) for i, t in enumerate(lines)]
    units = fw._statement_units(spans)
    kinds = fw._statement_kinds(spans)
    assert kinds["line:4-5"] == "IS"
    assert fw._statement(None, units["line:4-5"], kinds["line:4-5"]) == "IS"
