"""A figure the Credit Snapshot takes from a CP-1 statement row keeps that row's written unit.

SYNTHETIC: the invented "Northbridge" case (`tests/credit_snapshot_case.py`) with its unit text
replaced, and the retained TransDigm CP-1 (as of 2024-09-30) for the repeated line item. Scope: the
saved workbook, re-opened with openpyxl. Expected values are read by hand from the handoff lines:
CP-1.md line 15 `EBITDA (Reported)` (FY2025 312.4), line 16 `EBITDA (Adjusted)` (FY2025 351.2);
the TransDigm file lines 140 (cash flow) and 190 (balance sheet) `Accounts payable`.
"""

from __future__ import annotations

from dataclasses import replace
from io import BytesIO

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer


def saved(tmp_path, case_name, edit):
    case = cs.CASES[case_name]
    files = dict(case.handoffs)
    text = files["CP-1"].read_text(encoding="utf-8")
    files["CP-1"] = tmp_path / "CP-1.md"
    files["CP-1"].write_text(edit(text), encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    gathered = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = load_workbook(BytesIO(writer.workbook_bytes(gathered)))
    values = iter(book["Sources"].values)
    headings = next(values)
    return book, [dict(zip(headings, row, strict=True)) for row in values]


def source(rows, sheet, block, row, column):
    (found,) = [
        r
        for r in rows
        if (r["Sheet"], r["Block"], r["Row"], r["Column"]) == (sheet, block, row, column)
    ]
    return found


def drawn(book, rows, *where):
    """What the cell at (sheet, block, row, column) shows, following a mirror formula."""
    value = book[where[0]][source(rows, *where)["Cell"]].value
    while isinstance(value, str) and value.startswith("="):
        there, _, address = value[1:].partition("!")
        value = book[there.strip("'")][address.replace("$", "")].value
    return value


def measure_caption(book, rows, row):
    """The row name drawn on the same sheet row as the measure's FY2025 figure."""
    figure = source(rows, "Snapshot", "EBITDA measures", row, "FY2025")["Cell"]
    label = source(rows, "Snapshot", "EBITDA measures", row, "Row label")["Cell"]
    assert book["Snapshot"][label].row == book["Snapshot"][figure].row
    return book["Snapshot"][label].value


@pytest.mark.parametrize("unit", ["USD thousands", "USD billions", "GBP millions"])
def test_each_ebitda_measure_shows_the_unit_its_statement_row_writes(tmp_path, unit):
    book, rows = saved(tmp_path, "full", lambda t: t.replace("GBP millions", unit))
    for row, figure in (("EBITDA (Reported)", 312.4), ("EBITDA (Adjusted)", 351.2)):
        assert drawn(book, rows, "Snapshot", "EBITDA measures", row, "FY2025") == figure
        assert measure_caption(book, rows, row) == f"{row} ({unit})"


def test_a_measure_whose_row_writes_no_unit_shows_none_and_is_not_labelled_millions(tmp_path):
    def blanked(text):
        lines = text.split("\n")
        assert lines[15].startswith("| EBITDA (Adjusted) |")
        lines[15] = lines[15].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    book, rows = saved(tmp_path, "full", blanked)
    assert measure_caption(book, rows, "EBITDA (Adjusted)") == "EBITDA (Adjusted)"
    assert measure_caption(book, rows, "EBITDA (Reported)") == "EBITDA (Reported) (GBP millions)"


def test_two_lines_of_one_measure_in_different_units_each_show_their_own(tmp_path):
    def repeated(text):
        lines = text.split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        lines.insert(15, lines[14].replace("| GBP millions |", "| GBP thousands |"))
        return "\n".join(lines)

    book, rows = saved(tmp_path, "full", repeated)
    assert measure_caption(book, rows, "EBITDA (Reported)") == "EBITDA (Reported) (GBP millions)"
    second = "EBITDA (Reported) (2)"
    assert measure_caption(book, rows, second) == f"{second} (GBP thousands)"


def test_a_repeated_statement_line_item_keeps_its_own_unit_on_model(tmp_path):
    def mixed(text):
        lines = text.split("\n")
        assert lines[189].startswith("| Accounts payable | 323 | 305 |")
        lines[189] = lines[189].replace("USD millions", "USD thousands")
        return "\n".join(lines)

    for edit, unit in ((lambda t: t, "USD millions"), (mixed, "USD thousands")):
        folder = tmp_path / unit.replace(" ", "-")
        folder.mkdir()
        book, rows = saved(folder, "tdg_cp1", edit)
        for row, period in (
            ("Accounts payable (323)", "FY2024"),
            ("Accounts payable (305)", "FY2023"),
        ):
            where = ("Model", "Source financials", row)
            assert str(drawn(book, rows, *where, period)) == row.split("(")[1].rstrip(")")
            assert drawn(book, rows, *where, "Unit") == unit
            assert source(rows, *where, "Unit")["Line"] == 190
