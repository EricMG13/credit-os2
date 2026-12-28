"""A figure the Credit Snapshot takes from a CP-1 statement row keeps that row's written unit.

SYNTHETIC: the invented "Northbridge" case (`tests/credit_snapshot_case.py`) with its unit text
replaced, and the retained TransDigm CP-1 (as of 2024-09-30) for the repeated line item. Scope: the
interactive report's payload (`credit_snapshot_payload.build_payload`): its Model section rows
(`unit`, cell `display`), the trace behind each cell (`sources.traceById[...]["line"]`) and the
T4.18 debt unit on `capitalStructure`. Expected values are read by hand from the handoff lines:
CP-1.md line 15 `EBITDA (Reported)` (FY2025 312.4), line 16 `EBITDA (Adjusted)` (FY2025 351.2);
the TransDigm file lines 140 (cash flow: FY2024 -11, FY2023 12) and 190 (balance sheet: FY2024
323, FY2023 305) `Accounts payable`.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Any

import credit_snapshot_case as cs
import pytest

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod


def built_payload(tmp_path, case_name, edit):
    case = cs.CASES[case_name]
    files = dict(case.handoffs)
    text = files["CP-1"].read_text(encoding="utf-8")
    files["CP-1"] = tmp_path / "CP-1.md"
    files["CP-1"].write_text(edit(text), encoding="utf-8")
    built = cs.build_case(tmp_path / "case", replace(case, handoffs=files))
    return payload_mod.build_payload(snap.gather(snap.load_run(built.folder, built.stores.both())))


def model_rows(payload, title) -> dict[str, dict[str, Any]]:
    """The Model section `title`'s rows by drawn label."""
    (section,) = [s for s in payload["model"]["sections"] if s["title"] == title]
    rows = {row["label"]: row for row in section["rows"]}
    assert len(rows) == len(section["rows"])
    return rows


def drawn(row, period) -> str:
    """What the row's cell for the period (`FY2025`) shows."""
    (cell,) = [c for key, c in row["cells"].items() if key.startswith(f"{period} /")]
    return cell["display"]


def written_line(payload, row, period) -> int | None:
    """The handoff line the cell's trace records; None where the cell is blank."""
    (cell,) = [c for key, c in row["cells"].items() if key.startswith(f"{period} /")]
    if cell["traceId"] is None:
        return None
    return payload["sources"]["traceById"][cell["traceId"]]["line"]


@pytest.mark.parametrize("unit", ["USD thousands", "USD billions", "GBP millions"])
def test_each_ebitda_measure_shows_the_unit_its_statement_row_writes(tmp_path, unit):
    payload = built_payload(tmp_path, "full", lambda t: t.replace("GBP millions", unit))
    assert payload["model"]["unit"] == unit
    rows = model_rows(payload, "Income statement")
    for row, figure in (("EBITDA", "312.4"), ("Structuring EBITDA", "351.2")):
        assert drawn(rows[row], "FY2025") == figure
        assert rows[row]["label"] == row
        assert rows[row]["unit"] == unit


def test_a_measure_whose_row_writes_no_unit_shows_none_and_is_not_labelled_millions(tmp_path):
    def blanked(text):
        lines = text.split("\n")
        assert lines[15].startswith("| EBITDA (Adjusted) |")
        lines[15] = lines[15].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    rows = model_rows(built_payload(tmp_path, "full", blanked), "Income statement")
    assert rows["EBITDA"]["unit"] == "GBP millions"
    assert rows["Structuring EBITDA"]["label"] == "Structuring EBITDA"
    assert rows["Structuring EBITDA"]["unit"] is None


def test_two_lines_of_one_measure_in_different_units_each_show_their_own(tmp_path):
    def repeated(text):
        lines = text.split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        lines.insert(15, lines[14].replace("| GBP millions |", "| GBP thousands |"))
        return "\n".join(lines)

    payload = built_payload(tmp_path, "full", repeated)
    assert model_rows(payload, "Income statement")["EBITDA"]["unit"] == "GBP millions"
    assert model_rows(payload, "As reported")["EBITDA (Reported) (2)"]["unit"] == "GBP thousands"


def test_a_repeated_statement_line_item_keeps_its_own_unit_on_model(tmp_path):
    def mixed(text):
        lines = text.split("\n")
        assert lines[189].startswith("| Accounts payable | 323 | 305 |")
        lines[189] = lines[189].replace("USD millions", "USD thousands")
        return "\n".join(lines)

    for edit, unit in ((lambda t: t, "USD millions"), (mixed, "USD thousands")):
        folder = tmp_path / unit.replace(" ", "-")
        folder.mkdir()
        payload = built_payload(folder, "tdg_cp1", edit)
        rows = model_rows(payload, "As reported")
        for label, period in (
            ("Accounts payable (323)", "FY2024"),
            ("Accounts payable (305)", "FY2023"),
        ):
            assert drawn(rows[label], period) == label.split("(")[1].rstrip(")")
            assert rows[label]["unit"] == unit
            assert written_line(payload, rows[label], period) == 190


MILLIONS, THOUSANDS, BILLIONS = "USD millions", "USD thousands", "USD billions"


def payables(tmp_path, edit):
    """The figures and unit Model > As reported draws on each `Accounts payable` row that
    holds a figure, as (row, period): (drawn text, handoff line), and (row, "Unit"): unit."""

    def edited(text):
        lines = text.split("\n")
        assert lines[139].startswith("| Accounts payable | -11 | 12 | USD millions |")
        assert lines[189].startswith("| Accounts payable | 323 | 305 | USD millions |")
        edit(lines)
        return "\n".join(lines)

    payload = built_payload(tmp_path, "tdg_cp1", edited)
    found: dict[tuple[str, str], Any] = {}
    for label, row in model_rows(payload, "As reported").items():
        if not label.startswith("Accounts payable"):
            continue
        for key in row["cells"]:
            period = key.split(" /")[0]
            if (line := written_line(payload, row, period)) is not None:
                found[label, period] = (drawn(row, period), line)
                if row["unit"] is not None:
                    found[label, "Unit"] = row["unit"]
    return found


def row_of(name, line, unit, **figures):
    cells = {(name, period): (value, line) for period, value in figures.items()}
    if unit is not None:
        cells[name, "Unit"] = unit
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


def debt_unit(tmp_path, note, currency=None):
    """The unit the T4.18 debt table's money headings carry on `capitalStructure`, with Term Loan
    B's
    outstanding drawn (CP-1.md line 50, 600.0), the T4.18 prose line (line 46) replaced by `note`;
    with `currency`, all five instruments stating it (as written they are USD, GBP and EUR, so no
    column has one)."""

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

    structure = built_payload(tmp_path, "full", edit)["capitalStructure"]
    (term_loan,) = [i for i in structure["instruments"] if i["name"] == "Term Loan B"]
    assert term_loan["outstanding"] == "600.0"
    return structure["unit"]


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
    assert debt_unit(tmp_path, note, unit[:3]) == unit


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
    assert debt_unit(tmp_path, note) is None


def without_net_debt(text):
    head, heading, rest = text.partition("### Net debt data\n")
    assert heading
    return head + rest[rest.index("\n#") + 1 :]


@pytest.mark.parametrize("unit", ["GBP millions", "USD thousands"])
def test_an_enterprise_value_from_ebitda_alone_names_the_unit_ebitda_is_written_in(tmp_path, unit):
    payload = built_payload(
        tmp_path, "full", lambda t: without_net_debt(t).replace("GBP millions", unit)
    )
    assert payload["model"]["unit"] == unit
    assert model_rows(payload, "Income statement")["EBITDA"]["unit"] == unit


def test_only_a_period_without_net_debt_names_the_ebitda_unit(tmp_path):
    def edit(text):
        lines = text.split("\n")
        assert lines[78].startswith("| FY2024 / 2024-12-31 | 1,380.0 | 150.0 | 1,230.0 |")
        del lines[78]
        return "\n".join(lines)

    payload = built_payload(tmp_path, "full", edit)
    assert payload["model"]["unit"] == "GBP millions"
    assert model_rows(payload, "Income statement")["EBITDA"]["unit"] == "GBP millions"


def test_an_enterprise_value_with_no_written_ebitda_unit_names_none(tmp_path):
    def edit(text):
        lines = without_net_debt(text).split("\n")
        assert lines[14].startswith("| EBITDA (Reported) |")
        lines[14] = lines[14].replace("| GBP millions |", "|  |")
        return "\n".join(lines)

    rows = model_rows(built_payload(tmp_path, "full", edit), "Income statement")
    assert rows["EBITDA"]["unit"] is None
