"""Sweep orchestration: a dash or n.a. is a missing CP-3 cell (ORCHESTRATION-Q-010). Offline."""

from __future__ import annotations

from pathlib import Path

import pytest

from deploy_workflow.owners.cpos_launch_tables import split_cell_issues

HANDOFF = Path(__file__).resolve().parents[1] / "proof/handoffs/CP-3.md"
TEXT = HANDOFF.read_text()
ROW = next(
    line
    for line in TEXT.splitlines()
    if line.startswith("| Synthetic term loan |") and "T3" not in line and line.count("|") > 20
)
CELLS = [cell.strip() for cell in ROW.strip().strip("|").split("|")]
COLUMNS = {"Margin index": 5, "Price basis": 10, "Basis": 26}


def _issues(index: int, value: str) -> tuple[str, ...]:
    cells = list(CELLS)
    cells[index] = value
    return split_cell_issues("CP-3", TEXT.replace(ROW, "| " + " | ".join(cells) + " |", 1))


def test_unmutated_row_is_clean():
    assert split_cell_issues("CP-3", TEXT) == ()


@pytest.mark.parametrize("value", ["—", "-", "–", "n.a.", "N.A.", "n/a"])
@pytest.mark.parametrize("column", COLUMNS)
def test_a_dash_or_not_applicable_cell_is_refused(column, value):
    issues = _issues(COLUMNS[column], value)
    assert any(f"{column} needs a value or a reasoned gap" in issue for issue in issues)
