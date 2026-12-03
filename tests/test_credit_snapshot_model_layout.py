"""Layout keys for the Model sheet (plan row C4): derived from the ruling, not from the writer
(CS-6, CS-R14, the Styling table, CS-R2, RC1, RC2, RC9, RC12), on the synthetic interim cases.

Geometry is found by label, never by absolute address: the header rows through the `Header` /
`Period` Sources rows, the label column and the corner through the `Header` / `Unit` / `Corner` row,
a data cell through its `(Block, Row, Column)` Sources row (Block = the section's title, Row = the
template's row label, Column = the period label as written). Every test needs the new layout and
fails until C4 writes it. A cell's expected figure is `expected_model_*.json`'s, worked by hand.
"""

from __future__ import annotations

import io
import json
import re
from collections import defaultdict
from decimal import Decimal as D

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

ACCENT, FORECAST, PF, MEMO, GAP_INK = "1D4ED8", "F5F8FF", "F4F4F5", "6B6B74", "52525B"
GROUPS = ("Quarterly", "YTD", "Historic", "LTM", "PF", "Base", "Downside")
SECTIONS = ("Income statement", "Cash flow", "Balance sheet", "Credit metrics", "Assumptions")
TEMPLATE = json.loads((cs.FIXTURES / "model_template_rows.json").read_text("utf-8"))
STYLE = {  # (section, template row label) -> style: a label repeats across sections
    (s["section"], r["label"]): r["style"]
    for s in TEMPLATE["model"]["sections"]
    for r in s["rows"]
    if "label" in r
}
MARKER_STYLE = {
    r["issuer"]: r["style"]
    for s in TEMPLATE["model"]["sections"]
    for r in s["rows"]
    if "issuer" in r
}


def rgb(color):
    value = getattr(color, "rgb", None)
    return value[-6:].upper() if isinstance(value, str) else None


class Sheet:
    """One case's workbook: the Model sheet, its Sources rows by key, and the expected key."""

    def __init__(self, name, tmp_path):
        built = cs.build_case(
            tmp_path, cs.MODEL_CASES[name] if name in cs.MODEL_CASES else cs.CASES[name]
        )
        snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
        self.book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
        self.ws = self.book["Model"]
        header, *rows = list(self.book["Sources"].values)
        self.sources = defaultdict(list)
        for values in rows:
            row = dict(zip(header, values, strict=True))
            if row["Sheet"] == "Model":
                self.sources[row["Block"], row["Row"], row["Column"]].append(row)
        self.expected = (
            json.loads((cs.FIXTURES / cs.MODEL_CASES[name].expected).read_text("utf-8"))
            if name in cs.MODEL_CASES
            else None
        )

    def one(self, block, row, column):
        found = self.sources.get((block, row, column), [])
        assert len(found) == 1, (
            f"Sources holds {len(found)} Model rows for {block} > {row} > {column}"
        )
        return found[0]

    def cell(self, block, row, column):
        return self.ws[self.one(block, row, column)["Cell"]]

    # --- geometry by label
    @property
    def period_labels(self):
        return [c["label"] for c in self.expected["columns"]]

    def header2(self, label):
        """The header-row-2 cell of a period, through its `Header` / `Period` Sources row."""
        return self.ws[self.one("Header", "Period", label)["Cell"]]

    @property
    def header_row(self):  # row 2 of the header; row 1 holds the group heads
        rows = {self.header2(label).row for label in self.period_labels}
        assert len(rows) == 1, rows
        return rows.pop()

    @property
    def corner(self):
        return self.ws[self.one("Header", "Unit", "Corner")["Cell"]]

    def section_rows(self, block):
        return sorted(
            {int(re.sub(r"[A-Z]+", "", r["Cell"]))
             for (b, _, _), rows in self.sources.items() if b == block for r in rows}
        )  # fmt: skip


@pytest.fixture(scope="module", params=sorted(cs.MODEL_CASES))
def sheet(request, tmp_path_factory):
    return Sheet(request.param, tmp_path_factory.mktemp(request.param))


# --- CS-6 and the C4 row: header rows -------------------------------------------------------------


def test_header_row_one_holds_each_group_as_an_accent_ruled_head_over_its_columns(sheet):
    r1 = sheet.header_row - 1
    spans = defaultdict(list)
    for column in sheet.expected["columns"]:
        spans[column["group"]].append(sheet.header2(column["label"]).column)
    assert [g for g in GROUPS if g in spans] == list(spans)  # the template's group order
    heads = {
        c.value: c for c in sheet.ws[r1] if isinstance(c.value, str) and c.value.startswith(GROUPS)
    }
    for group, columns in spans.items():
        assert columns == list(range(columns[0], columns[0] + len(columns))), group  # contiguous
        head = next((c for name, c in heads.items() if name.startswith(group)), None)
        assert head is not None and head.column == columns[0], group
        if len(columns) > 1:
            merged = [r for r in sheet.ws.merged_cells.ranges if r.min_row == r.max_row == r1]
            assert any(r.min_col == columns[0] and r.max_col == columns[-1] for r in merged), (
                f"{group} head is not merged over its {len(columns)} columns"
            )
        assert rgb(head.border.bottom.color) == ACCENT and head.border.bottom.style, group


def test_a_group_with_no_column_is_not_drawn(tmp_path):
    """The `full` case has no interim, LTM, PF or forecast column: only the Historic head exists."""
    sheet = Sheet("full", tmp_path)
    labels = [k[2] for k in sheet.sources if k[:2] == ("Header", "Period")]
    assert labels and all(re.fullmatch(r"FY[0-9]{4}.*", label) for label in labels), labels
    r1 = sheet.header2(labels[0]).row - 1
    drawn = {c.value for c in sheet.ws[r1] if isinstance(c.value, str)}
    assert any(v.startswith("Historic") for v in drawn)
    assert not [v for v in drawn if v.startswith(tuple(g for g in GROUPS if g != "Historic"))]


def test_header_row_two_holds_compact_labels_and_sources_keeps_the_written_label_and_dates(sheet):
    """RC1, RC9: the header cell shows a label; Sources has a `Header` / `Period` row whose column
    is the label as written and whose handoff text is the period's dates as written."""
    dates = {}
    for line in (
        cs.MODEL_CASES[sheet.expected["case"]].handoffs["CP-1"].read_text("utf-8").splitlines()
    ):
        m = re.fullmatch(
            r"\| (Q[1-4] 20[0-9]{2}|9M 20[0-9]{2}|FY20[0-9]{2}) \| (\S+) \| (\S+) \|", line
        )
        if m:
            dates[m[1]] = f"{m[2]} to {m[3]}"
    assert len(dates) == 13
    for label in sheet.period_labels:
        cell = sheet.header2(label)
        assert isinstance(cell.value, str) and cell.value.strip(), label
        row = sheet.one("Header", "Period", label)
        if label in dates:
            assert row["Handoff text"] == dates[label], label
    assert sheet.one("Header", "Period", "LTM FY2025")["Handoff text"] == "2025-01-01 to 2025-12-31"
    assert (
        sheet.one("Header", "Period", "Base FY2026")["Handoff text"] == "2026-01-01 to 2026-12-31"
    )


def test_the_unit_sits_in_the_corner_cell_and_every_as_reported_row_has_its_own_unit(sheet):
    """RC2, RC9: one shared unit in the corner (the label column, header row 2); the corner's
    Sources row says `GBP millions`. An As-reported row always has its own `Unit` Sources row."""
    corner = sheet.corner
    assert corner.row == sheet.header_row
    assert corner.column < min(sheet.header2(label).column for label in sheet.period_labels)
    assert isinstance(corner.value, str) and corner.value.strip()
    assert sheet.one("Header", "Unit", "Corner")["Handoff text"] == "GBP millions"
    for row in ("SG&A", "Inventories", "Contract liabilities"):
        assert sheet.one("As reported", row, "Unit")["Handoff text"] == "GBP millions", row


# --- CS-R14: print and panes ----------------------------------------------------------------------


def test_model_print_setup_is_a3_landscape_one_page_wide_with_free_height(sheet):
    ws = sheet.ws
    assert ws.page_setup.paperSize == 8  # A3
    assert ws.page_setup.orientation == "landscape"
    assert ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert (ws.page_setup.fitToWidth, ws.page_setup.fitToHeight) == (1, 0)
    assert ws.sheet_view.showGridLines is False


def test_model_print_area_runs_from_the_title_band_to_the_last_assumptions_row(sheet):
    """CS-R14, C4: the area starts at row 1 and ends below the last Assumptions row (the legend row
    sits under the grid and prints), above the As reported block, which is outside it."""
    assert sheet.ws.print_area, "the Model sheet has no print area"
    first, last = (int(n) for n in re.findall(r"\$?[A-Z]+\$?([0-9]+)", str(sheet.ws.print_area)))
    assert first == 1
    assumptions = sheet.section_rows("Assumptions")
    as_reported = sheet.section_rows("As reported")
    assert assumptions and as_reported
    assert assumptions[-1] <= last < as_reported[0]
    assert as_reported[0] > assumptions[-1]
    assert any(  # a legend row under the grid, inside the print area
        any(isinstance(c.value, str) and c.value.strip() for c in sheet.ws[r])
        for r in range(assumptions[-1] + 1, last + 1)
    )


def test_model_print_titles_are_the_title_band_two_header_rows_and_the_label_column(sheet):
    assert sheet.ws.print_title_rows and sheet.ws.print_title_cols, "no print titles"
    r2, label_col = sheet.header_row, get_column_letter(sheet.corner.column)
    rows = re.findall(r"\$?([0-9]+)", str(sheet.ws.print_title_rows))
    cols = re.findall(r"\$?([A-Z]+)", str(sheet.ws.print_title_cols))
    assert (rows[0], rows[-1]) == ("1", str(r2))
    assert (cols[0], cols[-1]) == ("A", label_col)


def test_model_panes_freeze_below_the_two_header_rows_and_right_of_the_label_column(sheet):
    r2, label = sheet.header_row, sheet.corner.column
    assert sheet.ws.freeze_panes == f"{get_column_letter(label + 1)}{r2 + 1}"
    assert r2 - 1 <= 3  # the title band above the heads is at most two short rows


# --- the Styling table ----------------------------------------------------------------------------


def figure_cells(sheet, kinds=None):
    """(block, row, label, expected cell, workbook cell) for every template cell the key lists."""
    for row in sheet.expected["rows"]:
        if "cells" not in row:
            continue
        for label, want in row["cells"].items():
            if kinds is None or want["kind"] in kinds:
                yield (
                    row["block"],
                    row["row"],
                    label,
                    want,
                    sheet.cell(row["block"], row["row"], label),
                )


def test_forecast_and_pf_columns_are_tinted_and_the_other_columns_are_not(sheet):
    seen = defaultdict(set)
    for block, _, label, _, cell in figure_cells(sheet):
        group = next(c["group"] for c in sheet.expected["columns"] if c["label"] == label)
        fill = rgb(cell.fill.fgColor) if cell.fill.fill_type == "solid" else None
        seen[group].add(fill)
    assert seen["Base"] == seen["Downside"] == {FORECAST}
    assert seen["PF"] == {PF}
    for group in ("Quarterly", "YTD", "Historic", "LTM"):
        assert seen[group] <= {None}, group


@pytest.mark.parametrize("style", ["subtotal", "ratio", "memo", "plain"])
def test_row_fonts_follow_the_row_style(sheet, style):
    checked = 0
    for block, row, label, want, cell in figure_cells(sheet, kinds={snap.COPIED, snap.COMPUTED}):
        if label != "FY2025" or STYLE.get((block, row)) != style or want.get("value") is None:
            continue
        label_cell = sheet.ws.cell(cell.row, sheet.corner.column)
        for each in (cell, label_cell):
            assert each.font.name == "Arial" and each.font.sz == 9, (row, each.coordinate)
            assert bool(each.font.b) is (style == "subtotal"), (row, "bold")
            assert bool(each.font.i) is (style == "ratio"), (row, "italic")
            assert (rgb(each.font.color) == MEMO) is (style == "memo"), (row, "grey")
        checked += 1
    assert checked, style


def test_the_unrealised_tag_is_text_in_the_label_and_memo_rows_are_grey(sheet):
    rows = [r["row"] for r in sheet.expected["rows"] if r["block"] == "Income statement"]
    if "Run-rate synergies" not in rows:
        pytest.skip("no add-backs in this case")
    label = sheet.ws.cell(
        sheet.cell("Income statement", "Run-rate synergies", "FY2025").row, sheet.corner.column
    )
    assert "unrealised" in str(label.value).casefold()
    assert rgb(label.font.color) == MEMO


def test_a_gap_is_the_en_dash_in_the_gap_ink_and_no_figure_cell_holds_other_text(sheet):
    """CS-R2: a figure cell holds a number or `–`; the only other text is a copied non-number as
    written (the revolver margin). A copied or computed figure is the key's value."""
    for block, row, label, want, cell in figure_cells(sheet):
        where = (block, row, label)
        if want["kind"] == snap.GAP:
            assert cell.value == "–", where
            assert rgb(cell.font.color) == GAP_INK, where
        elif want.get("value") is not None:
            assert isinstance(cell.value, int | float) and not isinstance(cell.value, bool), where
            assert D(str(cell.value)) == D(want["value"]), where
        else:  # a copied text that is not a number
            assert cell.value == want["text"], where


def test_negative_figures_are_bracketed_by_number_format_and_stay_negative(sheet):
    negatives = [
        (row, cell)
        for _, row, _, want, cell in figure_cells(sheet, kinds={snap.COPIED})
        if want.get("value") and D(want["value"]) < 0
    ]
    assert negatives
    for row, cell in negatives:
        assert cell.value < 0, row
        assert re.search(r";\(.*\)", cell.number_format), (row, cell.number_format)


# --- RC1, RC2, RC9, RC12: Sources rows ------------------------------------------------------------


def test_facility_rows_carry_the_carrying_value_on_their_sources_row(sheet):
    """RC12, RC9, RC33: the Balance-sheet cell is the principal; the carrying value stays a Sources
    row on the same (block, row), column `Carrying Value`, as context; it is drawn only inside the
    As reported Debt instruments table, never on a Balance-sheet row."""
    block_of = {
        (r["Sheet"], r["Cell"]): r["Block"] for rows in sheet.sources.values() for r in rows
    }
    for row in sheet.expected["rows"]:
        if "context" not in row:
            continue
        figure = row["cells"].get("FY2025", {})
        if figure.get("kind") == "copied":
            principal = sheet.cell(row["block"], row["row"], "FY2025").value
            assert float(principal) == float(figure["value"]), row["row"]
        got = sheet.one(row["block"], row["row"], "Carrying Value")
        assert got["Handoff text"] == row["context"]["Carrying Value"], row["row"]
    drawn = [
        c
        for r in sheet.ws.iter_rows()
        for c in r
        if isinstance(c.value, str) and c.value == "Carrying Value"
    ]
    assert drawn, "RC33: the As reported Debt instruments table draws a Carrying Value column"
    assert {block_of.get(("Model", c.coordinate)) for c in drawn} <= {"As reported"}
