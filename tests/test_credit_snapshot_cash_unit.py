"""The Key figures "Liquidity (cash)" heading carries the unit the cash figure's own row writes
(owner D258).

SYNTHETIC: the invented "Northbridge" cases, with their Net debt data lines replaced; also the
retained TransDigm CP-1 (as of 2024-09-30). Scope: the saved workbook, re-opened with openpyxl.
Expected headings are read by hand from the Net debt data lines.
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

# Net debt data of the invented case: FY2025 is the latest period.
LATEST = "| FY2025 / 2025-12-31 | 1,450.0 | 174.3 | 1,275.7 | GBP millions |"
PRIOR = "| FY2024 / 2024-12-31 | 1,380.0 | 150.0 | 1,230.0 | GBP millions |"


def heading(tmp_path, name, edits=()):
    """The drawn Liquidity heading cell of case `name`, with `edits` (line, new unit) applied."""
    case = cs.CASES[name]
    files = dict(case.handoffs)
    if edits:
        text = files["CP-1"].read_text(encoding="utf-8")
        for line, unit in edits:
            assert text.count(line) == 1
            text = text.replace(line, line.replace("GBP millions", unit))
        files["CP-1"] = tmp_path / "CP-1.md"
        files["CP-1"].write_text(text, encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    gathered = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = load_workbook(BytesIO(writer.workbook_bytes(gathered)))
    values = iter(book["Sources"].values)
    heads = next(values)
    (found,) = [
        row
        for row in (dict(zip(heads, v, strict=True)) for v in values)
        if (row["Block"], row["Column"]) == ("Key figures", "Liquidity")
        and str(row["Row"]).startswith("(header")
    ]
    return book[found["Sheet"]][found["Cell"]]


# The tile is one grid column, 10 wide: 11 characters a line at the writer's 1.15 per unit. By hand,
# "Liquidity / (cash) (GBP / millions)" and "Liquidity / (cash) / (US$m)" are each three lines of
# 12 points, plus 3.
@pytest.mark.parametrize(("name", "unit"), [("full", "GBP millions"), ("tdg_cp1", "US$m")])
def test_the_liquidity_heading_carries_the_written_unit_and_has_room(tmp_path, name, unit):
    cell = heading(tmp_path, name)
    assert cell.value == f"Liquidity (cash) ({unit})"
    assert cell.parent.row_dimensions[cell.row].height >= 39


@pytest.mark.parametrize(
    ("edits", "unit"),
    [
        (((LATEST, "GBP thousands"),), "GBP thousands"),
        (((PRIOR, "GBP thousands"),), "GBP millions"),
    ],
)
def test_where_periods_differ_the_heading_takes_the_drawn_periods_own_unit(tmp_path, edits, unit):
    assert heading(tmp_path, "full", edits).value == f"Liquidity (cash) ({unit})"


@pytest.mark.parametrize("written", ["Not supplied: no unit stated", ""])
def test_a_row_that_writes_no_money_unit_leaves_the_heading_as_it_is(tmp_path, written):
    edits = ((LATEST, written), (PRIOR, written))
    assert heading(tmp_path, "full", edits).value == "Liquidity (cash)"


def test_a_table_with_no_unit_column_leaves_the_heading_as_it_is(tmp_path):
    assert heading(tmp_path, "no_scorecard").value == "Liquidity (cash)"
