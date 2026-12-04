"""A figure the Credit Snapshot takes from a CP-1 statement row keeps that row's written unit.

SYNTHETIC: the invented "Northbridge" case (`tests/credit_snapshot_case.py`) with its unit text
replaced, and the retained TransDigm CP-1 (as of 2024-09-30) for the repeated line item. Scope: the
saved workbook, re-opened with openpyxl. Expected values are read by hand from the handoff lines:
CP-1.md line 15 `EBITDA (Reported)` (FY2025 312.4), line 16 `EBITDA (Adjusted)` (FY2025 351.2);
the TransDigm file lines 140 (cash flow: FY2024 -11, FY2023 12) and 190 (balance sheet: FY2024
323, FY2023 305) `Accounts payable`.
"""

from __future__ import annotations

import re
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


MILLIONS, THOUSANDS, BILLIONS = "USD millions", "USD thousands", "USD billions"


def payables(tmp_path, edit):
    """The figures and unit Model > Source financials draws on each `Accounts payable` row that
    holds a figure, as (row, column): (drawn text, handoff line)."""

    def edited(text):
        lines = text.split("\n")
        assert lines[139].startswith("| Accounts payable | -11 | 12 | USD millions |")
        assert lines[189].startswith("| Accounts payable | 323 | 305 | USD millions |")
        edit(lines)
        return "\n".join(lines)

    book, rows = saved(tmp_path, "tdg_cp1", edited)
    listed = [
        r
        for r in rows
        if (r["Sheet"], r["Block"]) == ("Model", "Source financials")
        and r["Row"].startswith("Accounts payable")
    ]
    holding = {r["Row"] for r in listed if r["Column"].startswith("FY")}
    return {
        (r["Row"], r["Column"]): (
            str(drawn(book, rows, "Model", "Source financials", r["Row"], r["Column"])),
            r["Line"],
        )
        for r in listed
        if r["Row"] in holding and (r["Column"] == "Unit" or r["Column"].startswith("FY"))
    }


def row_of(name, line, unit, **figures):
    cells = {(name, period): (value, line) for period, value in figures.items()}
    if unit is not None:
        cells[name, "Unit"] = (unit, line)
    return cells


def test_a_period_the_first_line_leaves_blank_is_not_filled_under_its_unit(tmp_path):
    def edit(lines):
        lines[139] = lines[139].replace("| -11 | 12 |", "| -11 |  |")
        lines[189] = lines[189].replace(MILLIONS, THOUSANDS)

    assert payables(tmp_path, edit) == {
        **row_of("Accounts payable", 140, MILLIONS, FY2024="-11"),
        **row_of("Accounts payable (323)", 190, THOUSANDS, FY2024="323"),
        **row_of("Accounts payable (305)", 190, THOUSANDS, FY2023="305"),
    }


def test_a_first_line_that_writes_no_unit_is_not_labelled_with_a_later_lines(tmp_path):
    def edit(lines):
        lines[139] = lines[139].replace(f"| {MILLIONS} |", "|  |")
        lines[189] = lines[189].replace(MILLIONS, THOUSANDS)

    assert payables(tmp_path, edit) == {
        **row_of("Accounts payable", 140, None, FY2024="-11", FY2023="12"),
        **row_of("Accounts payable (323)", 190, THOUSANDS, FY2024="323"),
        **row_of("Accounts payable (305)", 190, THOUSANDS, FY2023="305"),
    }


def test_a_set_apart_row_never_mixes_two_lines_in_different_units(tmp_path):
    def edit(lines):
        third = lines[189].replace(f"| 323 | 305 | {MILLIONS} |", f"| 7 | 323 | {BILLIONS} |")
        assert third != lines[189]
        lines.insert(190, third)

    assert payables(tmp_path, edit) == {
        **row_of("Accounts payable", 140, MILLIONS, FY2024="-11", FY2023="12"),
        **row_of("Accounts payable (323)", 190, MILLIONS, FY2024="323"),
        **row_of("Accounts payable (305)", 190, MILLIONS, FY2023="305"),
        **row_of("Accounts payable (7)", 191, BILLIONS, FY2024="7"),
        **row_of("Accounts payable (323) (2)", 191, BILLIONS, FY2023="323"),
    }


DEBT_NOTE = (
    "All money columns below are in the instrument's own currency unless the Reporting Currency "
    "Amount column says otherwise."
)
DEBT_COLUMNS = ("Principal", "Drawn")
DEBT_VIEWS = (("Snapshot", "Capital structure"), ("Model", "Debt instruments"))


def debt_headings(tmp_path, note, currency=None):
    """The headings drawn over Term Loan B's Principal and Drawn figures (CP-1.md line 50, both
    600.0), per view, with the T4.18 prose line (line 46) replaced by `note`; with `currency`, all
    five instruments stating it (as written they are USD, GBP and EUR, so no column has one)."""

    def edit(text):
        assert text.split("\n")[45] == DEBT_NOTE
        text = text.replace(DEBT_NOTE, note)
        if currency is not None:
            instruments = (
                r"(\| (?:Senior secured|Senior unsecured|Secured) \| )(?:USD|EUR|GBP)( \|)"
            )
            text, changed = re.subn(instruments, rf"\g<1>{currency}\g<2>", text)
            assert changed == 5
        return text

    book, rows = saved(tmp_path, "full", edit)
    found = {}
    for sheet, block in DEBT_VIEWS:
        for column in DEBT_COLUMNS:
            figure = book[sheet][source(rows, sheet, block, "Term Loan B", column)["Cell"]]
            assert float(drawn(book, rows, sheet, block, "Term Loan B", column)) == 600.0
            (heading,) = [
                r
                for r in rows
                if (r["Sheet"], r["Block"], r["Column"]) == (sheet, block, column)
                and r["Row"].startswith("(header")
            ]
            cell = book[sheet][heading["Cell"]]
            assert cell.column == figure.column and cell.row < figure.row
            found[sheet, column] = cell.value
    return found


@pytest.mark.parametrize(
    ("note", "unit"),
    [
        ("All money columns below are GBP thousands.", "GBP thousands"),
        ("All money columns below are USD millions at the annual end.", "USD millions"),
        ("All money columns below are EUR bn.", "EUR bn"),
    ],
)
def test_debt_principal_and_drawn_are_headed_with_the_unit_the_debt_table_writes(
    tmp_path, note, unit
):
    assert debt_headings(tmp_path, note, unit[:3]) == {
        (sheet, column): f"{column} ({unit})" for sheet, _ in DEBT_VIEWS for column in DEBT_COLUMNS
    }


@pytest.mark.parametrize(
    "note",
    [
        DEBT_NOTE,  # currency only, no scale
        "All money columns below are GBP.",
        "All money columns below are GBP thousands. Drawn is an exception and uses millions.",
        "",
    ],
)
def test_debt_principal_and_drawn_get_no_unit_where_the_table_writes_no_scale(tmp_path, note):
    assert debt_headings(tmp_path, note) == {
        (sheet, column): column for sheet, _ in DEBT_VIEWS for column in DEBT_COLUMNS
    }


NO_NET_DEBT_UNIT = "Net debt reporting unit unavailable"


def equity_unit(tmp_path, edit):
    """The workbook's Equity input unit cell, with what a cell its formula reads draws, and its
    address."""
    book, rows = saved(tmp_path, "full", edit)

    def at(block, row, column):
        cell = book["Snapshot"][source(rows, "Snapshot", block, row, column)["Cell"]]
        shown = drawn(book, rows, "Snapshot", block, row, column)
        return shown, f"Snapshot!${cell.column_letter}${cell.row}"

    return book["Snapshot"][
        source(rows, "Snapshot", "Equity value", "Equity input unit", "Value")["Cell"]
    ].value, at


def without_net_debt(text):
    head, heading, rest = text.partition("### Net debt data\n")
    assert heading
    return head + rest[rest.index("\n#") + 1 :]


@pytest.mark.parametrize("unit", ["GBP millions", "USD thousands"])
def test_an_enterprise_value_from_ebitda_alone_names_the_unit_ebitda_is_written_in(tmp_path, unit):
    value, at = equity_unit(tmp_path, lambda t: without_net_debt(t).replace("GBP millions", unit))
    written, ebitda_unit = at("Financials", "EBITDA (Reported)", "Unit")
    _, period = at("Equity value", "EV period", "Value")
    _, equity = at("Equity value", "Equity value", "Value")
    assert written == unit
    named = f'IF(ISNUMBER({equity}),"{NO_NET_DEBT_UNIT}","EBITDA (Reported) unit: "&{ebitda_unit})'
    assert value == (
        f'=IF({period}="FY2025",{named},IF({period}="FY2024",{named},"Select an EBITDA period"))'
    )


def test_only_a_period_without_net_debt_names_the_ebitda_unit(tmp_path):
    def edit(text):
        lines = text.split("\n")
        assert lines[78].startswith("| FY2024 / 2024-12-31 | 1,380.0 | 150.0 | 1,230.0 |")
        del lines[78]
        return "\n".join(lines)

    value, at = equity_unit(tmp_path, edit)
    _, ebitda_unit = at("Financials", "EBITDA (Reported)", "Unit")
    _, period = at("Equity value", "EV period", "Value")
    _, equity = at("Equity value", "Equity value", "Value")
    _, net_debt_unit = at("Capital structure totals", "Net debt", "Unit")
    named = f'IF(ISNUMBER({equity}),"{NO_NET_DEBT_UNIT}","EBITDA (Reported) unit: "&{ebitda_unit})'
    assert value == (
        f'=IF({period}="FY2025",{net_debt_unit},'
        f'IF({period}="FY2024",{named},"Select a net debt period"))'
    )


def test_an_enterprise_value_with_no_written_ebitda_unit_names_none(tmp_path):
    def edit(text):
        lines = without_net_debt(text).split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        lines[14] = lines[14].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    value, _ = equity_unit(tmp_path, edit)
    assert value == NO_NET_DEBT_UNIT
