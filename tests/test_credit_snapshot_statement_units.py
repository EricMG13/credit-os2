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


def gathered_run(tmp_path, case_name, edit):
    case = cs.CASES[case_name]
    files = dict(case.handoffs)
    text = files["CP-1"].read_text(encoding="utf-8")
    files["CP-1"] = tmp_path / "CP-1.md"
    files["CP-1"].write_text(edit(text), encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


def saved(tmp_path, case_name, edit):
    gathered = gathered_run(tmp_path, case_name, edit)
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
    entry = source(rows, *where)
    value = book[where[0]][entry["Cell"]].value
    if where[0] == "Model" and where[1] == "As reported" and where[3] == "Unit":
        return entry["Handoff text"]
    while isinstance(value, str) and value.startswith("="):
        there, _, address = value[1:].partition("!")
        value = book[there.strip("'")][address.replace("$", "")].value
    return value


def model_unit_for(rows, block, row):
    """The written unit provenance recorded for `(Model, block, row)` on Sources, or None."""
    found = [
        r["Handoff text"]
        for r in rows
        if (r["Sheet"], r["Block"], r["Row"], r["Column"]) == ("Model", block, row, "Unit")
    ]
    assert len(found) <= 1
    return found[0] if found else None


def measure_caption(book, rows, row):
    """The row name drawn on the Model sheet row for `row`."""
    label = source(rows, "Model", "Income statement", row, "Row label")["Cell"]
    return book["Model"][label].value


@pytest.mark.parametrize("unit", ["USD thousands", "USD billions", "GBP millions"])
def test_each_ebitda_measure_shows_the_unit_its_statement_row_writes(tmp_path, unit):
    book, rows = saved(tmp_path, "full", lambda t: t.replace("GBP millions", unit))
    corner = source(rows, "Model", "Header", "Unit", "Corner")["Cell"]
    assert book["Model"][corner].value == unit
    for row, figure in (("EBITDA", 312.4), ("Structuring EBITDA", 351.2)):
        assert drawn(book, rows, "Model", "Income statement", row, "FY2025") == figure
        assert measure_caption(book, rows, row) == row


def test_a_measure_whose_row_writes_no_unit_shows_none_and_is_not_labelled_millions(tmp_path):
    def blanked(text):
        lines = text.split("\n")
        assert lines[15].startswith("| EBITDA (Adjusted) |")
        lines[15] = lines[15].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    gathered = gathered_run(tmp_path, "full", blanked)
    blocks = writer._blocks(gathered)
    legacy = {key: block for key, block in blocks.items() if key[0] == "Model"}
    model = writer._model_sheet(gathered, legacy, writer._model_periods(blocks))
    assert model.units[("Income statement", "EBITDA")].text == "GBP millions"
    assert ("Income statement", "Structuring EBITDA") not in model.units
    book = load_workbook(BytesIO(writer.workbook_bytes(gathered)))
    values = iter(book["Sources"].values)
    heads = next(values)
    rows = [dict(zip(heads, row, strict=True)) for row in values]
    assert measure_caption(book, rows, "Structuring EBITDA") == "Structuring EBITDA"
    assert model_unit_for(rows, "Income statement", "Structuring EBITDA") is None


def test_two_lines_of_one_measure_in_different_units_each_show_their_own(tmp_path):
    def repeated(text):
        lines = text.split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        lines.insert(15, lines[14].replace("| GBP millions |", "| GBP thousands |"))
        return "\n".join(lines)

    gathered = gathered_run(tmp_path, "full", repeated)
    blocks = writer._blocks(gathered)
    legacy = {key: block for key, block in blocks.items() if key[0] == "Model"}
    model = writer._model_sheet(gathered, legacy, writer._model_periods(blocks))
    assert model.units[("Income statement", "EBITDA")].text == "GBP millions"
    book = load_workbook(BytesIO(writer.workbook_bytes(gathered)))
    values = iter(book["Sources"].values)
    heads = next(values)
    rows = [dict(zip(heads, row, strict=True)) for row in values]
    assert model_unit_for(rows, "As reported", "EBITDA (Reported) (2)") == "GBP thousands"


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
            where = ("Model", "As reported", row)
            assert str(drawn(book, rows, *where, period)) == row.split("(")[1].rstrip(")")
            assert drawn(book, rows, *where, "Unit") == unit
            assert source(rows, *where, "Unit")["Line"] == 190


MILLIONS, THOUSANDS, BILLIONS = "USD millions", "USD thousands", "USD billions"


def payables(tmp_path, edit):
    """The figures and unit Model > As reported draws on each `Accounts payable` row that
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
        if (r["Sheet"], r["Block"]) == ("Model", "As reported")
        and r["Row"].startswith("Accounts payable")
    ]
    holding = {
        r["Row"] for r in listed if r["Column"] in ("FY2023", "FY2024") and r["Line"] is not None
    }
    return {
        (r["Row"], r["Column"]): (
            str(drawn(book, rows, "Model", "As reported", r["Row"], r["Column"])),
            r["Line"],
        )
        for r in listed
        if r["Row"] in holding
        and (
            r["Column"] == "Unit" or (r["Column"] in ("FY2023", "FY2024") and r["Line"] is not None)
        )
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
DEBT_VIEWS = (
    ("Snapshot", "Capital structure", ("Principal",)),
    ("Model", "As reported", ("Principal", "Drawn")),
)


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
    for sheet, block, columns in DEBT_VIEWS:
        for column in columns:
            figure = book[sheet][source(rows, sheet, block, "Term Loan B", column)["Cell"]]
            assert float(drawn(book, rows, sheet, block, "Term Loan B", column)) == 600.0
            (heading,) = [
                r
                for r in rows
                if (r["Sheet"], r["Block"], r["Column"]) == (sheet, block, column)
                and (r["Row"].startswith("(header") or r["Row"] == "(Debt instruments header)")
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
        ("Snapshot", "Principal"): f"Outstanding ({unit})",
        ("Model", "Principal"): f"Principal ({unit})",
        ("Model", "Drawn"): f"Drawn ({unit})",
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
        ("Snapshot", "Principal"): "Outstanding",
        ("Model", "Principal"): "Principal",
        ("Model", "Drawn"): "Drawn",
    }


NO_NET_DEBT_UNIT = "Net debt reporting unit unavailable"


def equity_unit(tmp_path, edit):
    """The workbook's Equity input unit cell on Inputs, with what a cell its formula reads draws,
    and its address."""
    book, rows = saved(tmp_path, "full", edit)

    def at(sheet, block, row, column):
        cell = book[sheet][source(rows, sheet, block, row, column)["Cell"]]
        shown = drawn(book, rows, sheet, block, row, column)
        return shown, f"{sheet}!${cell.column_letter}${cell.row}"

    return book["Inputs"][
        source(rows, "Inputs", "Equity value", "Equity input unit", "Value")["Cell"]
    ].value, at


def without_net_debt(text):
    head, heading, rest = text.partition("### Net debt data\n")
    assert heading
    return head + rest[rest.index("\n#") + 1 :]


@pytest.mark.parametrize("unit", ["GBP millions", "USD thousands"])
def test_an_enterprise_value_from_ebitda_alone_names_the_unit_ebitda_is_written_in(tmp_path, unit):
    value, at = equity_unit(tmp_path, lambda t: without_net_debt(t).replace("GBP millions", unit))
    written, ebitda_unit = at("Model", "Header", "Unit", "Corner")
    _, period = at("Inputs", "Equity value", "EV period", "Value")
    _, equity = at("Inputs", "Equity value", "Equity value", "Value")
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
    _, corner_unit = at("Model", "Header", "Unit", "Corner")
    _, period = at("Inputs", "Equity value", "EV period", "Value")
    _, equity = at("Inputs", "Equity value", "Equity value", "Value")
    named = f'IF(ISNUMBER({equity}),"{NO_NET_DEBT_UNIT}","EBITDA (Reported) unit: "&{corner_unit})'
    assert value == (
        f'=IF({period}="FY2025",{corner_unit},'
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
