"""The Key figures "Liquidity" heading carries the unit the cash figure's own row writes
(owner D258, redesigned tile RD11).

SYNTHETIC: the invented "Northbridge" cases, with their T4.6 Cash & Equivalents lines replaced;
also the retained TransDigm CP-1 (as of 2024-09-30). Scope: the saved workbook, re-opened with
openpyxl. Expected headings are read by hand from the Balance sheet Cash lines.
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

# Balance sheet Cash & Equivalents row of the invented case: FY2025 is the latest period.
CASH_ROW = (
    "| Cash & Equivalents | 174.3 | 150.0 | GBP millions"
    " | Reported | NBG_annual_2025.pdf, page 38 |"
)
CASH_HDR = "| Line item | FY2025 | FY2024 | Unit | Basis | Source |\n|---|---|---|---|---|---|"


def _split_cash(fy25_unit: str, fy24_unit: str) -> str:
    return (
        f"| Cash & Equivalents | 174.3 |  | {fy25_unit}"
        " | Reported | NBG_annual_2025.pdf, page 38 |\n"
        f"| Cash & Equivalents |  | 150.0 | {fy24_unit}"
        " | Reported | NBG_annual_2025.pdf, page 38 |"
    )


def heading(tmp_path, name, edits=()):
    """The drawn Liquidity heading cell of case `name`, with `edits` `(old, new)` applied."""
    case = cs.CASES[name]
    files = dict(case.handoffs)
    if edits:
        text = files["CP-1"].read_text(encoding="utf-8")
        for old, new in edits:
            assert text.count(old) == 1
            text = text.replace(old, new)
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


# In the redesigned 3-column KPI tile (30 chars wide), "Liquidity (GBP millions)" and
# "Liquidity (USD millions)" fit on a single 15pt line (height >= 15) and never say "cash".
@pytest.mark.parametrize(("name", "unit"), [("full", "GBP millions"), ("tdg_cp1", "USD millions")])
def test_the_liquidity_heading_carries_the_written_unit_and_has_room(tmp_path, name, unit):
    cell = heading(tmp_path, name)
    assert cell.value == f"Liquidity ({unit})"
    assert cell.parent.row_dimensions[cell.row].height >= 15


@pytest.mark.parametrize(
    ("edits", "unit"),
    [
        (((CASH_ROW, _split_cash("GBP thousands", "GBP millions")),), "GBP thousands"),
        (((CASH_ROW, _split_cash("GBP millions", "GBP thousands")),), "GBP millions"),
    ],
)
def test_where_periods_differ_the_heading_takes_the_drawn_periods_own_unit(tmp_path, edits, unit):
    assert heading(tmp_path, "full", edits).value == f"Liquidity ({unit})"


@pytest.mark.parametrize("written", ["Not supplied: no unit stated", ""])
def test_a_row_that_writes_no_money_unit_leaves_the_heading_as_it_is(tmp_path, written):
    edits = ((CASH_ROW, CASH_ROW.replace("GBP millions", written)),)
    assert heading(tmp_path, "full", edits).value == "Liquidity"


def test_a_table_with_no_unit_column_leaves_the_heading_as_it_is(tmp_path):
    _, sep, t46_and_after = (
        cs.CASES["full"]
        .handoffs["CP-1"]
        .read_text(encoding="utf-8")
        .partition("### T4.6 Balance sheet")
    )
    assert sep
    t46, sep2, _ = t46_and_after.partition("\n### ")
    t46_no_unit = t46.replace(
        CASH_HDR, "| Line item | FY2025 | FY2024 | Basis | Source |\n|---|---|---|---|---|"
    ).replace(" GBP millions |", "")
    assert t46_no_unit != t46
    edits = ((f"{sep}{t46}{sep2}", f"{sep}{t46_no_unit}{sep2}"),)
    assert heading(tmp_path, "full", edits).value == "Liquidity"
