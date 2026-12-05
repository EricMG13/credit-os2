"""Credit Snapshot answer key, PR D: the Snapshot sheet's layout, mirrors, tiles, chart and print
(CS-1, CS-9 to CS-11, CS-R9, CS-R10, CS-R12, CS-R14, CS-R15, RC36, RC40, RC41).

Written from `docs/rulings/2026-12-03-credit-snapshot-redesign.md`, the approved Snapshot mock-up
(structure only) and `tests/fixtures/credit_snapshot/expected_layout.json`, never from the writer.
Geometry is relative to the grid (a `left` block ends at or before the midpoint column, a `right`
block starts after it, a `full` block spans the grid, reading order by top row), never an absolute
address. Every cell is found through the `Sources` sheet. The chart is read from the saved package
with `zipfile`, because openpyxl does not reload charts.

SYNTHETIC: the cases are the key's invented Northbridge runs and the retained TransDigm CP-1.
The file fails until D1 to D5 are built (the missing feature is named in each docstring).
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import logging
import re
import zipfile
from dataclasses import replace
from decimal import Decimal
from xml.etree import ElementTree

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

KEY = json.loads((cs.FIXTURES / "expected_layout.json").read_text(encoding="utf-8"))
SNAP = KEY["snapshot"]
INPUTS = KEY["inputs"]
ALL_CASES = {**cs.CASES, **cs.MODEL_CASES}
HALF = SNAP["grid"]["half"]
MIRROR = re.compile(r"^=Model!\$([A-Z]{1,3})\$([1-9][0-9]*)$")
# RC40 (display formats), written from the ruling text.
PERCENT = "0.0%;(0.0%)"
MULTIPLE = '0.00"x";(0.00"x")'
PERCENT_ROWS = {
    "Revenue YoY",
    "Gross profit YoY",
    "Gross profit margin",
    "Adj. EBITDA YoY",
    "Adj. EBITDA margin",
}
MULTIPLE_ROWS = {"Senior secured leverage", "Net leverage", "Interest cover"}
NS = {
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pkg": "http://schemas.openxmlformats.org/package/2006/relationships",
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
}


class Opened:
    """A built case: its workbook bytes, the loaded workbook and every Sources row."""

    def __init__(self, name: str, data: bytes):
        self.name = name
        self.data = data
        self.book = load_workbook(io.BytesIO(data))
        sheet = self.book["Sources"]
        header = [c.value for c in sheet[1]]
        self.rows = [
            dict(zip(header, (c.value for c in row), strict=True))
            for row in sheet.iter_rows(min_row=2)
            if any(c.value is not None for c in row)
        ]
        self._merged: dict[str, list] = {
            ws.title: list(ws.merged_cells.ranges) for ws in self.book.worksheets
        }

    def pick(self, sheet="Snapshot", block=None, row=None, column=None, kind=None) -> list[dict]:
        want = {"Sheet": sheet, "Block": block, "Row": row, "Column": column, "Kind": kind}
        return [r for r in self.rows if all(v is None or r[k] == v for k, v in want.items())]

    def one(self, **where) -> dict:
        found = self.pick(**where)
        assert len(found) == 1, (where, found)
        return found[0]

    def has(self, sheet, block) -> bool:
        return bool(self.pick(sheet=sheet, block=block))

    def box(self, sheet: str, address: str) -> tuple[int, int, int, int]:
        """(min_row, min_col, max_row, max_col) of the cell or the merged range it heads."""
        cell = self.book[sheet][address]
        for merged in self._merged[sheet]:
            if address in merged:
                return merged.min_row, merged.min_col, merged.max_row, merged.max_col
        return cell.row, cell.column, cell.row, cell.column

    def extent(self, sheet, block, rows=None):
        found = [
            r
            for r in self.pick(sheet=sheet, block=block)
            if rows is None or r["Row"] in rows or r["Row"] == "(title)"
        ]
        assert found, (sheet, block)
        boxes = [self.box(sheet, r["Cell"]) for r in found]
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def model_row(self, address: str) -> dict:
        """The Model Sources row of a figure cell (not a label or context row)."""
        found = [
            r
            for r in self.pick(sheet="Model")
            if r["Cell"] == address and r["Kind"] not in ("label", "context")
        ]
        assert len(found) == 1, (address, found)
        return found[0]


def _build(tmp_path_factory, name: str, case=None) -> Opened:
    built = cs.build_case(tmp_path_factory.mktemp(name), case or ALL_CASES[name])
    run = snap.load_run(built.folder, built.stores.both())
    return Opened(name, writer.workbook_bytes(snap.gather(run)))


@pytest.fixture(scope="module", params=sorted(ALL_CASES))
def opened(request, tmp_path_factory) -> Opened:
    return _build(tmp_path_factory, request.param)


@pytest.fixture(scope="module")
def full(tmp_path_factory) -> Opened:
    return _build(tmp_path_factory, "full")


@pytest.fixture(scope="module")
def interim(tmp_path_factory) -> Opened:
    return _build(tmp_path_factory, "interim")


def all_blocks() -> list[dict]:
    found = []
    for band in SNAP["bands"]:
        for key in ("blocks", "left", "right"):
            found += band.get(key, [])
        for stack in band.get("stack", []):
            found += stack["blocks"]
    return found


def spec_of(block: str) -> dict:
    (found,) = [b for b in all_blocks() if b["block"] == block]
    return found


def extent_of(o: Opened, block: str):
    spec = spec_of(block)
    return o.extent("Snapshot", block, spec.get("profile_rows"))


# --- CS-1: block sides, reading order, heads -----------------------------------------------------


def test_every_block_is_present_on_the_snapshot_in_every_case_unless_hidden(opened):
    """CS-1, plan D3: a block's place is fixed whatever its handoff's shape; only the blocks the
    answer keys list as absent (no context, no CP-2) have no Sources row at all. Fails until D3."""
    for spec in all_blocks():
        if spec["optional"]:
            continue
        assert opened.has("Snapshot", spec["block"]), (opened.name, spec["block"])


def test_each_block_sits_on_its_side_of_the_grid(opened):
    """CS-1: a `left` block ends at or before the midpoint column, a `right` block starts after
    it, a `full` block spans the grid. Fails until D3."""
    for spec in all_blocks():
        if not opened.has("Snapshot", spec["block"]):
            continue
        _, first, _, last = extent_of(opened, spec["block"])
        where = (opened.name, spec["block"], first, last)
        if spec["side"] == "left":
            assert last <= HALF, where
        elif spec["side"] == "right":
            assert first > HALF, where
        else:
            assert first == 1 and last == 2 * HALF, where  # columns 1 to 48


def present(o: Opened, names):
    return [n for n in names if o.has("Snapshot", n)]


def stack_tops(o: Opened, names):
    return [(n, extent_of(o, n)[0], extent_of(o, n)[2]) for n in present(o, names)]


def test_blocks_read_top_to_bottom_in_the_order_of_cs_1(opened):
    """CS-1: title band, profile beside recommendation, KPI strip, transaction, capital structure,
    two halves (each stack in its own order), then peers; no block overlaps the next. Fails until
    D3."""
    top_band = [
        extent_of(opened, n)
        for n in ("Header", "Shareholders", "Corporate ratings", "Recommendation")
        if opened.has("Snapshot", n)
    ]
    profile_bottom = max(b[2] for b in top_band)
    previous = profile_bottom
    for names in (
        ["Key figures"],
        ["Transaction summary", "New issue"],
        ["Capital structure"],
    ):
        for name, top, bottom in stack_tops(opened, names):
            assert top > previous, (opened.name, name)
            previous = bottom
    halves = next(b for b in SNAP["bands"] if b["name"] == "halves")
    bottoms = []
    for side in ("left", "right"):
        floor = previous
        for name, top, bottom in stack_tops(opened, [b["block"] for b in halves[side]]):
            assert top > floor, (opened.name, side, name)
            floor = bottom
        bottoms.append(floor)
    (peers,) = stack_tops(opened, ["Peers and relative value"])
    assert peers[1] > max(bottoms), opened.name


def test_the_profile_block_and_the_recommendation_block_start_on_the_same_row(opened):
    """CS-1: Company profile beside Recommendation. Fails until D3."""
    profile = opened.one(block="Header", row="(title)")
    rec = opened.one(block="Recommendation", row="(title)")
    assert opened.book["Snapshot"][profile["Cell"]].row == opened.book["Snapshot"][rec["Cell"]].row


def test_heads_say_what_cs_1_and_the_mock_say(opened):
    """CS-1, mock: each head is the text of the block's `(title)` row and is its first row. Fails
    until D3 (today's heads are the block names, 'Header' and 'Strengths and weaknesses')."""
    for spec in all_blocks():
        if spec["head"] is None or not opened.has("Snapshot", spec["block"]):
            continue
        title = opened.one(block=spec["block"], row="(title)")
        assert title["Handoff text"] == spec["head"], (opened.name, spec["block"])
        first = extent_of(opened, spec["block"])[0]
        assert opened.book["Snapshot"][title["Cell"]].row == first, (opened.name, spec["block"])


def test_catalysts_lists_events_then_triggers_and_adjustments_follow_cs_7_order(full):
    """CS-R10 and CS-7: events first, then the monitoring triggers; the adjustments are Reported
    EBITDA, each add-back in the handoff's order, Structuring EBITDA, the unrealised deduction and
    Adj. EBITDA; the issuer's own closing `Adjusted EBITDA` step is not drawn (it equals Structuring
    EBITDA). Fails until D3."""
    events = extent_of(full, "Near-term events")
    triggers = extent_of(full, "Monitoring triggers")
    assert events[2] < triggers[0]
    tops = []
    for label in SNAP["ebitda_adjustments_order"]:
        found = full.one(block="EBITDA bridge", row=label, column="Row label")
        tops.append(full.book["Snapshot"][found["Cell"]].row)
    assert tops == sorted(set(tops)), tops
    for label in SNAP["ebitda_adjustments_not_drawn"]:
        assert not full.pick(block="EBITDA bridge", row=label, column="Row label"), label


# --- CS-R10: the company profile -----------------------------------------------------------------


def test_the_profile_reads_company_sector_country_shareholders_ratings_figi(opened):
    """CS-R10: in that order, down the left half, ratings M / S / F in one row, left to right.
    Fails until D1 and D3."""
    sheet = opened.book["Snapshot"]
    rows = []
    for block, row in SNAP["profile_order"]:
        found = opened.pick(block=block, row=row, column="Value")
        if block == "Corporate ratings":
            found = opened.pick(block=block, row=row, column="Rating and outlook")
        if not found:  # a gap line stands in (a handoff the run lacks): the block's first row
            found = [r for r in opened.pick(block=block) if r["Kind"] != "label"][:1]
        assert found, (opened.name, block, row)
        rows.append(sheet[found[0]["Cell"]].row)
    assert rows == sorted(rows) and len(set(rows)) == len(rows), (opened.name, rows)
    cells = [
        opened.one(block="Corporate ratings", row=a, column="Rating and outlook")
        for a in SNAP["ratings_one_row"]
    ]
    placed = [sheet[c["Cell"]] for c in cells]
    assert len({c.row for c in placed}) == 1
    assert [c.column for c in placed] == sorted(c.column for c in placed)
    assert max(c.column for c in placed) <= HALF


def test_run_date_pathway_and_run_kind_sit_in_the_title_band(opened):
    """CS-1, mock: the sub-line of the title band holds the pathway and the run date. Fails until
    D3."""
    for row in SNAP["title_band_header_rows"]:
        found = opened.pick(block="Header", row=row, column="Value")
        assert found, row
        assert opened.book["Snapshot"][found[0]["Cell"]].row <= SNAP["title_band_rows"], row


# --- Title band: the issuer name sits beside the logo, left-aligned (parked item) ----------------


def column_widths(ws) -> dict[int, float]:
    widths: dict[int, float] = {}
    default = ws.sheet_format.defaultColWidth or 8.43
    for dim in ws.column_dimensions.values():
        if dim.width is not None:
            for index in range(dim.min or 1, (dim.max or dim.min or 1) + 1):
                widths[index] = dim.width
    return {i: widths.get(i, default) for i in range(1, ws.max_column + 2)}


def points(width: float) -> float:
    return (width * 7 + 5) * 0.75


def test_the_issuer_name_is_left_aligned_to_the_right_of_the_logo(opened):
    """CS-3, CS-R13, parked: the approved mock puts the issuer name left-aligned beside the logo,
    not centred across the band. The logo's anchor is read from the saved package; the name's left
    edge is at or beyond the logo's right edge (139 points wide). Fails until D3."""
    sheet = opened.book["Snapshot"]
    title = opened.one(block="Page", row="(title)")
    cell = sheet[title["Cell"]]
    assert cell.row == 1 and cell.alignment.horizontal == "left"
    assert (cell.font.name, cell.font.size, cell.font.bold) == ("Arial", 14, True)
    pkg = zipfile.ZipFile(io.BytesIO(opened.data))
    sheet_part = _sheet_parts(pkg)["Snapshot"]
    drawing = next(t for _, t, k in _rels(pkg, sheet_part) if k == "drawing")
    root = ElementTree.fromstring(pkg.read(drawing))
    anchor = next(a for a in root if a.find("xdr:pic", NS) is not None)
    start = anchor.find("xdr:from", NS)
    col = int(start.find("xdr:col", NS).text)
    offset = int(start.find("xdr:colOff", NS).text) / 12700
    widths = column_widths(sheet)
    logo_left = sum(points(widths[i]) for i in range(1, col + 1)) + offset
    name_left = sum(points(widths[i]) for i in range(1, cell.column))
    assert name_left >= logo_left + 139 - 1, (name_left, logo_left)


def _sheet_parts(pkg: zipfile.ZipFile) -> dict[str, str]:
    rels = {i: t for i, t, _ in _rels(pkg, "xl/workbook.xml")}
    root = ElementTree.fromstring(pkg.read("xl/workbook.xml"))
    key = f"{{{NS['r']}}}id"
    return {
        s.get("name", ""): rels[s.get(key, "")] for s in root.findall("main:sheets/main:sheet", NS)
    }


def _rels(pkg: zipfile.ZipFile, part: str) -> list[tuple[str, str, str]]:
    import posixpath

    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", f"{name}.rels")
    if path not in pkg.namelist():
        return []
    found = []
    for rel in ElementTree.fromstring(pkg.read(path)).findall("pkg:Relationship", NS):
        target = rel.get("Target", "")
        resolved = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(folder, target))
        )
        found.append((rel.get("Id", ""), resolved, rel.get("Type", "").rsplit("/", 1)[-1]))
    return found


# --- CS-9, CS-R10: capital structure -------------------------------------------------------------


def instrument_rows(name: str) -> list[str]:
    case = ALL_CASES[name]
    if name not in cs.CASES:
        return []
    expected = cs.expected_cells(case)
    seen: list[str] = []
    for e in expected["entries"]:
        # an instrument is a row with an `Instrument` cell; the fixed Total debt row's two `–`
        # multiples are keyed under the same block but name no instrument
        is_instrument = e["column"] == "Instrument"
        in_block = (e["sheet"], e["block"]) == ("Snapshot", "Capital structure")
        if in_block and is_instrument and e["row"] not in seen:
            seen.append(e["row"])
    return seen


def test_capital_structure_lists_the_instruments_then_the_fixed_rows(opened):
    """CS-R10: one row per debt instrument in the handoff's order, then Finance leases, Total debt,
    Cash, Equity (implied), Enterprise value (Finance leases once: an instrument already named so
    stands for it). Fails until D1 and D3."""
    if opened.name not in cs.CASES:
        pytest.skip("this case has no readable T4.18")
    sheet = opened.book["Snapshot"]
    names = instrument_rows(opened.name)
    tops = [
        sheet[opened.one(block="Capital structure", row=n, column="Instrument")["Cell"]].row
        for n in names
    ]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    fixed = [r for r in SNAP["capital_structure_fixed_rows"] if r not in names]
    fixed_tops = [
        sheet[opened.one(block="Capital structure", row=r, column="Row label")["Cell"]].row
        for r in fixed
    ]
    assert fixed_tops == sorted(fixed_tops) and fixed_tops[0] > tops[-1], opened.name
    assert len(opened.pick(block="Capital structure", column="Row label")) == len(fixed)


def test_capital_structure_header_texts(opened):
    """CS-R10: the principal column is headed `Outstanding`; FIGI, ratings, bid, ask and the two
    multiples are headed as the mock heads them. Fails until D3."""
    if opened.name not in cs.CASES:
        pytest.skip("this case has no readable T4.18")
    for column, text in SNAP["capital_structure_headers"].items():
        found = opened.one(block="Capital structure", row="(header)", column=column)
        expected = (
            f"{text} (USD millions)" if opened.name == "tdg_cp1" and column == "Principal" else text
        )
        assert found["Handoff text"] == expected, (opened.name, column)


def test_every_capital_structure_figi_slot_is_an_analyst_cell_with_the_placeholder(opened):
    """CS-9, CS-R10, CS-R11 (M11): the RV worksheet fixture joins no instrument to a usable FIGI
    (the one maturity it shares, Term Loan B's, reads `#N/A N/A`), and `no_scorecard` and
    `tdg_cp1` have no worksheet, so every slot is an analyst cell showing `FIGI`; facility rating,
    bid and ask are empty market cells; the two multiples on a facility row read `–` (Q4). Fails
    until D3."""
    if opened.name not in cs.CASES:
        pytest.skip("this case has no readable T4.18")
    sheet = opened.book["Snapshot"]
    for name in instrument_rows(opened.name):
        figi = opened.one(block="Capital structure", row=name, column="FIGI")
        assert figi["Kind"] == "analyst" and sheet[figi["Cell"]].value == "FIGI", name
        for column in ("Facility rating", "Bid", "Ask"):
            slot = opened.one(block="Capital structure", row=name, column=column)
            assert slot["Kind"] == "analyst" and sheet[slot["Cell"]].value is None, (name, column)
        for column in ("Structuring multiple", "Multiple"):
            gap = opened.one(block="Capital structure", row=name, column=column)
            assert gap["Kind"] == "gap" and sheet[gap["Cell"]].value == "–", (name, column)


def rv_variant(tmp_path, rows: list[dict]):
    """A case whose RV worksheet holds `rows` (header of the fixture's own, other cells empty)."""
    header = next(csv.reader((cs.FIXTURES / cs.RV_NAME).read_text("utf-8").splitlines()))
    path = tmp_path / "rv.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle)
        out.writerow(header)
        out.writerows([row.get(h, "") for h in header] for row in rows)
    return replace(cs.CASES["full"], sources=(("rv.csv", path),))


def test_a_joined_instrument_shows_the_worksheet_figi_as_a_copied_cell_and_the_rest_stay_analyst(
    tmp_path, tmp_path_factory
):
    """CS-9, CS-R10 (M11, the positive half): a worksheet whose one loan row shares the revolver's
    maturity (2029-06-30, a date no other instrument has) gives the Revolving Credit Facility row
    that FIGI as a copied cell traced to the worksheet line; every other row stays an analyst cell
    with the placeholder. Fails until D3."""
    row = {
        "Company": cs.ISSUER_NAME,
        "Borrower Name": "Holdco Ltd",
        "Bloomberg ID": "SYN1",
        "FIGI": "ABCDEFGHIJK1",
        "Loan Type": "B",
        "Ranking": "1L Gtd Sr. Secd",
        "Size ($Mn)": "150",
        "Margin": "250",
        "Maturity": "30-Jun-29",
    }
    case = rv_variant(tmp_path, [row])
    o = _build(tmp_path_factory, "rvjoin", case)
    sheet = o.book["Snapshot"]
    joined = o.one(block="Capital structure", row="Revolving Credit Facility", column="FIGI")
    assert joined["Kind"] == "copied" and sheet[joined["Cell"]].value == "ABCDEFGHIJK1"
    assert (joined["Module"], joined["Section"], joined["Line"]) == (cs.RV_MODULE, "rv.csv", 2)
    for name in ("Term Loan B", "4.50% Senior Notes 2030", "Receivables facility"):
        other = o.one(block="Capital structure", row=name, column="FIGI")
        assert other["Kind"] == "analyst" and sheet[other["Cell"]].value == "FIGI", name


def test_the_total_debt_row_mirrors_the_models_balance_sheet_and_the_two_multiples(opened):
    """CS-R9, CS-R10: Total debt and Cash show Outstanding as `=Model!` of the Model's Balance sheet
    row in the column that holds the facility
    balances (the latest balance date, RC23b); the Structuring multiple and Multiple on Total debt
    mirror the Model's two memo rows in the LTM column, or read `–` (a gap) when the Model has no
    LTM column. No Snapshot cell here is computed. CS-R9 names no mirror for the other three fixed
    rows: Equity (implied) and Enterprise value are formulas on the analyst's inputs (CS-R10) and
    Finance leases is an instrument row; their order is keyed in
    `test_capital_structure_lists_the_instruments_then_the_fixed_rows`. Fails until D2."""
    if opened.name not in cs.CASES:
        pytest.skip("this case has no readable T4.18")
    column = SNAP["outstanding_column"][opened.name]
    sheet = opened.book["Snapshot"]
    for row in ("Total debt", "Cash"):
        mirrored = opened.one(block="Capital structure", row=row, column="Principal")
        assert mirrored["Kind"] == "formula" and MIRROR.match(sheet[mirrored["Cell"]].value)
        target = opened.model_row(_address(sheet[mirrored["Cell"]].value))
        assert (target["Block"], target["Row"], target["Column"]) == (
            "Balance sheet",
            row,
            column,
        ), (opened.name, row)
    model_columns = {r["Column"] for r in opened.pick(sheet="Model", row="Period")}
    has_ltm = any(c.startswith("LTM") for c in model_columns)
    multiples = {k: v for k, v in SNAP["total_debt_multiples"].items() if k != "column"}
    for column_name, (block, model_row) in multiples.items():
        found = opened.one(block="Capital structure", row="Total debt", column=column_name)
        if has_ltm:
            target = opened.model_row(_address(sheet[found["Cell"]].value))
            assert (target["Block"], target["Row"]) == (block, model_row)
            assert target["Column"].startswith("LTM")
        else:
            assert found["Kind"] == "gap" and sheet[found["Cell"]].value == "–", opened.name


def _address(formula: str) -> str:
    match = MIRROR.match(formula)
    assert match, formula
    return f"{match.group(1)}{match.group(2)}"


# --- CS-9, CS-R10: the transaction rows ----------------------------------------------------------


def test_transaction_rows_carry_size_with_currency_the_talk_range_and_analyst_cells(full):
    """CS-R10: tranche size as entered with its currency code under `Tranche size, m`; Guidance and
    OID show the entered talk range as two adjacent entered cells under one header spanning both
    (so neither is an analyst cell and no `bps` or `px` is shown); Borrower, FIGI, Debt type,
    Expected ratings, Covenant score and Commit date are analyst cells, three of them with a
    placeholder. Fails until D1 and D3."""
    sheet = full.book["Snapshot"]
    spec = SNAP["new_issue"]
    sizes = {"Term Loan B 2031": "USD 600", "Senior Notes 2032": "EUR 400"}
    for term, size in sizes.items():
        cell = full.one(block="New issue", row=term, column="Tranche size, m")
        assert cell["Kind"] == "entered at run start" and sheet[cell["Cell"]].value == size
        for low, high in spec["adjacent_pairs"]:
            a = sheet[full.one(block="New issue", row=term, column=low)["Cell"]]
            b = sheet[full.one(block="New issue", row=term, column=high)["Cell"]]
            assert (a.row, b.column) == (b.row, a.column + 1), (term, low)
        for column in spec["analyst_columns"]:
            slot = full.one(block="New issue", row=term, column=column)
            assert slot["Kind"] == "analyst", (term, column)
            assert sheet[slot["Cell"]].value == spec["placeholders"].get(column), (term, column)
    heads = {
        word: full.one(block="New issue", row="(header)", column=word)["Cell"]
        for word in ("Guidance", "OID", "Tranche size, m")
    }
    for word, (low, high) in (
        ("Guidance", spec["adjacent_pairs"][0]),
        ("OID", spec["adjacent_pairs"][1]),
    ):
        _, first, _, last = full.box("Snapshot", heads[word])
        row = full.one(block="New issue", row="Term Loan B 2031", column=low)["Cell"]
        col = sheet[row].column
        assert first <= col and last >= col + 1, word
    shown = {c.value for r in sheet.iter_rows() for c in r if isinstance(c.value, str)}
    assert not {"bps", "px"} & {
        sheet[r["Cell"]].value for r in full.pick(block="New issue") if r["Kind"] != "label"
    }
    assert shown  # the sheet is not empty


def test_a_term_with_no_talk_shows_analyst_cells_with_bps_and_px(
    tmp_path, tmp_path_factory, monkeypatch
):
    """CS-R10, parked (latent): with no entered talk range Guidance and OID are analyst cells
    showing `bps` and `px`; with one entered they are entered cells and show no word. The context
    is the key's own with the second term's four talk fields blanked. Fails until D1 and D3."""
    original = cs.context_bytes

    def blanked(**kwargs):
        data = json.loads(original(**kwargs))
        for key in ("talk_spread_bps_low", "talk_spread_bps_high", "talk_oid_low", "talk_oid_high"):
            data["deal_terms"][1][key] = ""
        return json.dumps(data).encode("utf-8")

    monkeypatch.setattr(cs, "context_bytes", blanked)
    o = _build(tmp_path_factory, "notalk", cs.CASES["full"])
    sheet = o.book["Snapshot"]
    for column, word in (
        ("Talk spread low (bps)", "bps"),
        ("Talk spread high (bps)", "bps"),
        ("Talk OID low", "px"),
        ("Talk OID high", "px"),
    ):
        blank = o.one(block="New issue", row="Senior Notes 2032", column=column)
        assert blank["Kind"] == "analyst" and sheet[blank["Cell"]].value == word, column
        entered = o.one(block="New issue", row="Term Loan B 2031", column=column)
        assert entered["Kind"] == "entered at run start" and sheet[entered["Cell"]].value, column


# --- CS-R10: peers and relative value, CS-9 market cells -----------------------------------------


def test_peers_and_relative_value_is_one_table_with_fixed_columns(full):
    """CS-R10: header Name, FIGI, Ratings, Margin, Mid, 1M change, YTD change, 3Y DM, Net leverage,
    EBITDA margin, Position vs issuer, left to right; the Index row first, the issuer's instruments,
    then each named peer; a peer's name is the copied peer issuer; its FIGI, ratings and margin
    (the RV book has no row for it) are analyst cells, FIGI showing `FIGI`; Mid, 1M change, YTD
    change and 3Y DM are empty market cells; Net leverage, EBITDA margin and Position vs issuer
    read `–` (G9). The two old relative value blocks are gone. Fails until D3."""
    sheet = full.book["Snapshot"]
    block = "Peers and relative value"
    heads = [full.one(block=block, row="(header)", column=c) for c in SNAP["peers_columns"]]
    cols = [sheet[h["Cell"]].column for h in heads]
    assert cols == sorted(cols) and len(set(cols)) == len(cols)
    assert [h["Handoff text"] for h in heads] == SNAP["peers_columns"]
    for old in ("Relative value: loans", "Relative value: bonds"):
        assert not full.has("Snapshot", old)
    index_row = sheet[full.one(block=block, row="Index", column="Row label")["Cell"]].row
    peers = [f"Peer {n}" for n in range(1, 6)]
    peer_rows = []
    for number, peer in enumerate(peers):
        name = full.one(block="Peers", row=peer, column="Peer issuer")
        assert sheet[name["Cell"]].value == SNAP["peer_names_full"][number]
        assert sheet[name["Cell"]].column == cols[0]
        peer_rows.append(sheet[name["Cell"]].row)
        for column in ("FIGI", "Ratings", "Margin"):
            slot = full.one(block=block, row=peer, column=column)
            assert slot["Kind"] == "analyst", (peer, column)
            assert sheet[slot["Cell"]].value == ("FIGI" if column == "FIGI" else None)
        for column in SNAP["peers_market_columns"]:
            slot = full.one(block=block, row=peer, column=column)
            assert slot["Kind"] == "analyst" and sheet[slot["Cell"]].value is None, (peer, column)
        for column in ("Net leverage", "EBITDA margin", "Position vs issuer"):
            slot = full.one(block=block, row=peer, column=column)
            assert slot["Kind"] == "gap" and sheet[slot["Cell"]].value == "–", (peer, column)
    assert index_row < peer_rows[0] and peer_rows == sorted(peer_rows)
    instrument_tops = [
        sheet[r["Cell"]].row
        for r in full.pick(block=block, column="Row label")
        if r["Row"] not in ("Index", *peers)
    ]
    assert (
        instrument_tops and index_row < min(instrument_tops) and max(instrument_tops) < peer_rows[0]
    )


# --- CS-10, CS-R9: KPI tiles ---------------------------------------------------------------------


def test_the_kpi_strip_has_six_tiles_left_to_right(opened):
    """CS-1, CS-10: Credit Score, Valuation, Net leverage, Interest cover, Liquidity, Enterprise
    value; each a value cell. Fails until D3 (today's strip has five tiles)."""
    sheet = opened.book["Snapshot"]
    cells = [
        sheet[opened.one(block="Key figures", row="Value", column=t)["Cell"]]
        for t in SNAP["kpi_tiles"]
    ]
    cols = [c.column for c in cells]
    assert cols == sorted(cols) and len(set(cols)) == 6, opened.name
    assert len({c.row for c in cells}) == 1


def test_the_valuation_tile_is_the_score_only(opened):
    """CS-10: one value cell and no reading line: no Sources row for the tile's `Reading`, and the
    cell below the value is empty. Fails until D2."""
    sheet = opened.book["Snapshot"]
    assert not opened.pick(block="Key figures", row="Reading", column="Valuation")
    value = sheet[opened.one(block="Key figures", row="Value", column="Valuation")["Cell"]]
    assert sheet.cell(row=value.row + 1, column=value.column).value is None


def tile_target(opened: Opened, tile: str) -> dict:
    sheet = opened.book["Snapshot"]
    found = opened.one(block="Key figures", row="Value", column=tile)
    assert found["Kind"] == "formula", (opened.name, tile)
    return opened.model_row(_address(sheet[found["Cell"]].value))


def test_the_leverage_and_cover_tiles_mirror_the_models_ltm_column(opened):
    """CS-R9: Net leverage and Interest cover are `=Model!` of the Credit metrics rows in the LTM
    column; a Model with no LTM column (`full`, `no_scorecard`, `tdg_cp1`) gives the latest fiscal
    year column of the Snapshot's own selection (the key's ruling, workings 14.3). Fails until
    D2."""
    periods = SNAP["periods"][opened.name]
    expected = SNAP["ltm_column"].get(opened.name, periods[-1])
    for tile in ("Net leverage", "Interest cover"):
        target = tile_target(opened, tile)
        assert (target["Block"], target["Row"], target["Column"]) == (
            "Credit metrics",
            tile,
            expected,
        ), (opened.name, tile)


def test_the_credit_score_tile_second_line_is_the_factor_count_and_direction(opened):
    """CS-R15 (RD2): `Assessments: Credit direction` is the Credit Score tile's second line, `17
    factors · stable` (the count of the handoff's Levels, the direction lower-cased), one text cell
    kind `computed` that carries its handoff line; there is no arrow row and `Inputs` holds no
    Credit Direction. Fails until D1 and D3."""
    assert not opened.pick(block="Key figures", row="Direction")
    assert not opened.pick(sheet="Inputs", block="Assessments", row="Credit Direction")
    want = SNAP["credit_score_second_line"].get(opened.name)
    if want is None:
        pytest.skip("no CP-2 in this case: the key pins no second line")
    found = opened.one(block="Key figures", row="Reading", column="Credit Score")
    assert found["Kind"] == "computed", opened.name
    assert opened.book["Snapshot"][found["Cell"]].value == want, opened.name


def test_the_liquidity_tile_mirrors_the_models_liquidity_row_or_cash_and_says_which(opened):
    """CS-R9: Liquidity mirrors the Model's Liquidity memo row for the latest period; when that
    cell is `–` it mirrors the Cash row and its second line says `cash only`; either way the
    second line names the row it mirrors. Fails until D2."""
    sheet = opened.book["Snapshot"]
    target = tile_target(opened, "Liquidity")
    reading = sheet[
        opened.one(block="Key figures", row="Reading", column="Liquidity")["Cell"]
    ].value
    assert target["Block"] == "Balance sheet" and target["Row"] in ("Liquidity", "Cash")
    assert target["Row"].lower() in str(reading).lower(), (opened.name, reading)
    if opened.name in ("interim", "interim_adjusted", "interim_unclassified"):
        assert (target["Row"], target["Column"]) == ("Liquidity", "LTM FY2025")
    else:
        assert target["Row"] == "Cash" and "cash only" in str(reading).lower()
        assert target["Column"] == SNAP["periods"][opened.name][-1], opened.name  # latest period


# --- CS-R9: Financials and Balance sheet and credit metrics are mirrors --------------------------


def mirrored_blocks():
    return (
        ("Financials", SNAP["financials_rows"]),
        ("Balance sheet and credit metrics", SNAP["balance_rows"]),
    )


def test_the_snapshot_period_columns_are_the_models_selection(opened):
    """CS-R9: the latest three fiscal years, prior YTD, YTD, LTM, PF, in that order; a column the
    Model lacks is not drawn; the headers are the Model's own header row 2 labels (RC36). Fails
    until D3."""
    sheet = opened.book["Snapshot"]
    for block, _ in mirrored_blocks():
        heads = [
            r
            for r in opened.pick(block=block, row="(header)")
            if r["Kind"] == "label" and r["Column"] not in ("Row label",)
        ]
        heads.sort(key=lambda r: sheet[r["Cell"]].column)
        assert [h["Handoff text"] for h in heads] == SNAP["periods"][opened.name], (
            opened.name,
            block,
        )


def test_every_figure_of_the_two_mirrored_blocks_is_a_model_mirror_naming_its_row_and_period(
    opened,
):
    """CS-R9, H3: each figure cell is `=Model!$col$row`; the Model Sources row at that address names
    the template row and the period the layout key gives; the cell carries the Model cell's number
    format; no cell is anything but a label or a formula. The layout key's two row lists are
    first checked equal to the template file's (M5), so the key cannot drift from the mock-up
    transcription. Fails until D2 and D3."""
    template = json.loads((cs.FIXTURES / "model_template_rows.json").read_text(encoding="utf-8"))
    assert SNAP["financials_rows"] == template["snapshot_financials"]
    assert SNAP["balance_rows"] == template["snapshot_balance_and_credit_metrics"]
    sheet = opened.book["Snapshot"]
    model = opened.book["Model"]
    for block, rows in mirrored_blocks():
        for item in rows:
            mirrors = item["mirrors"]
            for period in SNAP["periods"][opened.name]:
                found = opened.one(block=block, row=mirrors["row"], column=period)
                cell = sheet[found["Cell"]]
                where = (opened.name, block, mirrors["row"], period)
                assert found["Kind"] == "formula" and cell.data_type == "f", where
                target = opened.model_row(_address(cell.value))
                assert found["Handoff text"] == cell.value, where
                written = SNAP["model_source_columns"].get(
                    f"{mirrors['section']}|{mirrors['row']}", {}
                )
                assert (target["Block"], target["Row"], target["Column"]) == (
                    mirrors["section"],
                    mirrors["row"],
                    written.get(opened.name, {}).get(period, period),
                ), where
                assert cell.number_format == model[target["Cell"]].number_format, where
    drawn = [
        r
        for block, _ in mirrored_blocks()
        for r in opened.pick(block=block)
        if r["Kind"] not in ("label", "formula")
    ]
    assert not drawn, drawn[:3]


def test_a_ratio_mirror_carries_the_models_rc40_format_where_the_model_computed_it(opened):
    """RC40, CS-R9: a mirror of a computed percent row shows `0.0%;(0.0%)`, of a leverage or cover
    row `0.00"x";(0.00"x")`; a mirror of a gap keeps the Model's format. Fails until D2."""
    sheet = opened.book["Snapshot"]
    checked = 0
    for block, rows in mirrored_blocks():
        for item in rows:
            row = item["mirrors"]["row"]
            for period in SNAP["periods"][opened.name]:
                found = opened.one(block=block, row=row, column=period)
                target = opened.model_row(_address(sheet[found["Cell"]].value))
                if target["Kind"] != "computed":
                    continue
                want = (
                    PERCENT if row in PERCENT_ROWS else MULTIPLE if row in MULTIPLE_ROWS else None
                )
                if want is not None:
                    assert sheet[found["Cell"]].number_format == want, (opened.name, row, period)
                    checked += 1
    if opened.name.startswith("interim"):
        assert checked > 0


def test_a_mirror_shows_the_figure_the_hand_key_says_in_the_full_case(full):
    """CS-R9 (values by hand from `handoffs/CP-1.md`, T4.4, T4.5, T4.6 and the net debt table): the
    mirrored Model cell holds Revenue 1,180.0 and 1,234.5, Gross profit `–` and 676.0, FFO 250.5
    and 280.0, Cash 150.0 and 174.3, Total debt 1,380.0 and 1,450.0, Net debt 1,230.0 and 1,275.7
    for FY2024 and FY2025. Fails until D2 and D3."""
    sheet, model = full.book["Snapshot"], full.book["Model"]
    wanted = {
        ("Financials", "Revenue"): ("1180.0", "1234.5"),
        ("Financials", "Gross profit"): ("–", "676.0"),
        ("Financials", "FFO"): ("250.5", "280.0"),
        ("Balance sheet and credit metrics", "Cash"): ("150.0", "174.3"),
        ("Balance sheet and credit metrics", "Total debt"): ("1380.0", "1450.0"),
        ("Balance sheet and credit metrics", "Net debt"): ("1230.0", "1275.7"),
    }
    for (block, row), figures in wanted.items():
        for period, text in zip(("FY2024", "FY2025"), figures, strict=True):
            found = full.one(block=block, row=row, column=period)
            value = model[full.model_row(_address(sheet[found["Cell"]].value))["Cell"]].value
            if text == "–":
                assert value == "–", (row, period)
            else:
                assert Decimal(str(value)) == Decimal(text), (row, period, value)


def test_no_snapshot_cell_is_computed_beyond_what_gather_computes_today(opened):
    """H3: the Snapshot sheet writes no arithmetic of its own: the only `computed` cells are the
    ones `gather` computes today (the Header's `Run kind` and the EBITDA bridge's classification
    figures); the answer key lists them for the cases it covers. A guard: it holds today and must
    keep holding once D2 mirrors the Model (it is not a missing-feature test)."""
    found = {(r["Block"], r["Row"], r["Column"]) for r in opened.pick(kind="computed")}
    # RD2: the one new text of the Snapshot is the Credit Score tile's second line, `17 factors ·
    # stable`, a count and a direction read from the handoff (a literal text cell, not Excel
    # arithmetic); it exists only where CP-2 ran.
    tile_line = {("Key figures", "Reading", "Credit Score")}
    assert {b for b, _, _ in found - tile_line} <= {"Header", "EBITDA bridge"}, opened.name
    found -= tile_line
    if opened.name in cs.CASES:
        key = cs.expected_cells(ALL_CASES[opened.name])
        undrawn = key.get("gather_only", [])  # gathered, not drawn (CS-R10): no cell to find

        def drawn(e) -> bool:
            return not any(
                u["block"] == e["block"]
                and (not u.get("rows") or e["row"] in u["rows"])
                and (u.get("columns") is None or e["column"] in u["columns"])
                for u in undrawn
            )

        expected = {
            (e["block"], e["row"], e["column"])
            for e in key["entries"]
            if e["sheet"] == "Snapshot" and e["kind"] == "computed" and drawn(e)
        }
        # the tile line is keyed (writer_only) and read by its own test; compare the rest
        assert found == expected - tile_line, opened.name


# --- RC41: growth declines in red, on the Snapshot side and on Inputs ----------------------------


def growth_cells(o: Opened, sheet_name: str):
    """(address, label) of every numeric growth cell of a sheet: a Snapshot mirror of a Model YoY
    row whose Model cell is a number, or an Inputs cell whose Sources row is a revenue growth."""
    sheet = o.book[sheet_name]
    found = []
    for r in o.pick(sheet=sheet_name):
        label = f"{r['Row']} {r['Column']}"
        if r["Kind"] in ("label", "context"):
            continue
        if sheet_name == "Snapshot" and r["Row"] in SNAP["growth_rows"] and r["Kind"] == "formula":
            target = o.model_row(_address(sheet[r["Cell"]].value))
            if isinstance(o.book["Model"][target["Cell"]].value, int | float):
                found.append((r["Cell"], label))
        elif sheet_name == "Inputs" and "growth" in str(r["Row"]).lower():
            if isinstance(sheet[r["Cell"]].value, int | float):
                found.append((r["Cell"], label))
    return found


def test_every_growth_cell_shows_a_decline_in_red_and_never_green(opened):
    """RC41 (owner, 2026-12-03): every Snapshot cell mirroring a Model YoY row carries a
    font-colour-only rule `AND(ISNUMBER(<cell>),<cell><0)` in `DC2626`; no green, no fill. The
    revenue-growth driver lives on the Model's Assumptions block (C0's key), not on `Inputs`, so
    `Inputs` holds no growth cell. Fails until D2 and D3 (the mirrors do not exist yet)."""
    sheet_name = "Snapshot"
    sheet = opened.book[sheet_name]
    # every growth row has a formula mirror in every period of the case, a number or a `–` alike,
    # so the loop below is never empty by accident
    for row in SNAP["growth_rows"]:
        for period in SNAP["periods"][opened.name]:
            found = opened.pick(block="Financials", row=row, column=period, kind="formula")
            assert len(found) == 1, (opened.name, row, period)
    assert growth_cells(opened, "Inputs") == [], opened.name
    cells = growth_cells(opened, sheet_name)
    for address, label in cells:
        rules = [
            rule
            for entry in sheet.conditional_formatting
            if address in entry.sqref
            for rule in entry.rules
        ]
        red = [r for r in rules if r.formula == [f"AND(ISNUMBER({address}),{address}<0)"]]
        assert len(red) == 1, (opened.name, label, address)
        assert red[0].dxf.font.color.rgb[-6:] == SNAP["growth_red"], (opened.name, label)
        assert red[0].dxf.fill is None, (opened.name, label)
        green = [
            r
            for r in rules
            if r.dxf is not None
            and r.dxf.font is not None
            and r.dxf.font.color is not None
            and str(r.dxf.font.color.rgb)[-6:] == "15803D"
        ]
        assert not green, (opened.name, label)


def test_a_negative_stored_figure_is_drawn_in_brackets_including_bridge_amounts(full):
    """Styling table, parked: a negative figure is a bracketed number format with the stored number
    negative; the EBITDA bridge's `Other adjustments` (-2.0) and the unrealised deduction were drawn
    without brackets. Fails until D3."""
    sheet = full.book["Snapshot"]
    seen = 0
    for r in full.pick():
        if r["Kind"] in ("label", "formula", "analyst"):
            continue
        cell = sheet[r["Cell"]]
        if isinstance(cell.value, int | float) and cell.value < 0:
            sections = cell.number_format.split(";")
            assert len(sections) >= 2 and sections[1].startswith("("), (r["Block"], r["Row"])
            seen += 1
    other = full.one(block="EBITDA bridge", row="Other adjustments", column="Amount")
    assert sheet[other["Cell"]].value == -2 and seen > 0


# --- CS-R10: the scorecard strip -----------------------------------------------------------------


def test_the_scorecard_strip_is_seventeen_cells_with_short_labels_and_a_basis_comment(full):
    """CS-R10, mock: 17 level cells in one row of the right half, each with its fixed short label
    in the first cell below its merge and the basis in a comment. Fails until D3."""
    sheet = full.book["Snapshot"]
    levels = [
        sheet[full.one(block="Scorecard", row=factor, column="Level")["Cell"]]
        if full.pick(block="Scorecard", row=factor, column="Level")
        else sheet[
            next(r for r in full.pick(block="Scorecard", row=factor) if r["Kind"] == "copied")[
                "Cell"
            ]
        ]
        for factor in SNAP["scorecard_factors"]
    ]
    assert len({c.row for c in levels}) == 1
    assert [c.column for c in levels] == sorted(c.column for c in levels)
    assert levels[0].column > HALF
    for cell, short in zip(levels, SNAP["short_labels"], strict=True):
        # RD39a, RD39b: a wrapped level row stands on merged rows; the short label is on the
        # first row below the level merge
        below = full.box("Snapshot", cell.coordinate)[2] + 1
        assert sheet.cell(row=below, column=cell.column).value == short
        assert cell.comment is not None and cell.comment.text.strip()


# --- CS-R15: Inputs ------------------------------------------------------------------------------


def test_inputs_holds_its_bands_then_equity_inputs_assessments_and_operating_model(opened):
    """CS-R15 (M10): on `Inputs` the existing bands come first, then Equity value (the equity value
    and EV multiple analyst cells), the assessments and the operating model; none of the three
    remains on the Snapshot, and neither does the capital structure totals block, the EBITDA
    measures block or the old relative value blocks. Fails until D1 and D3."""
    groups = INPUTS["order"]
    floor = 0
    for names in groups:
        boxes = [opened.extent("Inputs", n) for n in names if opened.has("Inputs", n)]
        if not boxes:
            assert names != ["Equity value"] and names != ["Operating model"], (opened.name, names)
            continue
        assert len({b[0] for b in boxes}) == 1 or len(names) == 1, (opened.name, names)
        assert min(b[0] for b in boxes) > floor, (opened.name, names)
        floor = max(b[2] for b in boxes)
    for gone in (
        "Equity value",
        "Assessments",
        "Operating model",
        "Capital structure totals",
        "EBITDA measures",
        "Relative value: loans",
        "Relative value: bonds",
    ):
        assert not opened.has("Snapshot", gone), (opened.name, gone)


def test_the_equity_inputs_stay_empty_analyst_cells_a_formula_reads(full):
    """CS-R11, CS-R15 (M10): the equity value and EV multiple are analyst cells on `Inputs`, empty
    (formulas read them), and the Snapshot's enterprise-value row reads them there. Fails until
    D1."""
    sheet = full.book["Inputs"]
    for block, row, column in INPUTS["equity_inputs_analyst"]:
        found = full.one(sheet="Inputs", block=block, row=row, column=column)
        assert found["Kind"] == "analyst" and sheet[found["Cell"]].value is None
    inputs_cells = {
        r["Cell"] for r in full.pick(sheet="Inputs", block="Equity value", kind="analyst")
    }
    text = "".join(
        str(c.value) for row in full.book["Snapshot"].iter_rows() for c in row if c.data_type == "f"
    )
    assert any(f"Inputs!${re.sub(r'([0-9]+)', r'$\1', c)}" in text for c in inputs_cells)


# --- CS-R12: the chart, read from the package ----------------------------------------------------


def chart_parts(o: Opened) -> dict[str, list[str]]:
    pkg = zipfile.ZipFile(io.BytesIO(o.data))
    found: dict[str, list[str]] = {}
    for name, part in _sheet_parts(pkg).items():
        found[name] = []
        for _, drawing, kind in _rels(pkg, part):
            if kind != "drawing":
                continue
            found[name] += [t for _, t, k in _rels(pkg, drawing) if k == "chart"]
    return found


def split_refs(text: str) -> list[tuple[str, str]]:
    """`(Model!$M$7:$P$7,Model!$R$7)` -> [(sheet, address), ...], every cell of every range."""
    cells = []
    for part in re.findall(
        r"(?:'?([A-Za-z ]+)'?!)?\$?([A-Z]{1,3})\$?([0-9]+)(?::\$?([A-Z]{1,3})\$?([0-9]+))?", text
    ):
        sheet, c1, r1, c2, r2 = part
        c2, r2 = c2 or c1, r2 or r1
        from openpyxl.utils import column_index_from_string as idx

        for col in range(idx(c1), idx(c2) + 1):
            for row in range(int(r1), int(r2) + 1):
                cells.append((sheet or "Snapshot", f"{get_column_letter(col)}{row}"))
    return cells


def test_one_chart_on_the_snapshot_reads_numeric_model_cells_only(opened):
    """CS-R12: exactly one chart, on the Snapshot, in the right half below the Balance sheet block
    and above Peers; two line series (Net leverage, Interest cover) over Model cells that hold
    numbers (never a `–`), colours `1D4ED8` and `8E8E96`, categories the Model's header labels of
    the same columns, blanks displayed as gaps. Fewer than two qualifying columns: no chart part
    and the block's one gap line. Fails until D4."""
    parts = chart_parts(opened)
    expected = SNAP["chart"]["expected"][opened.name]
    block = SNAP["chart"]["gap_line_block"]
    assert all(not v for k, v in parts.items() if k != "Snapshot"), parts
    if expected is None:
        assert not parts["Snapshot"], opened.name
        gap = [r for r in opened.pick(block=block) if r["Kind"] == "gap"]
        assert len(gap) == 1 and (gap[0]["Row"], gap[0]["Column"]) == ("Gap", "Text")
        return
    assert len(parts["Snapshot"]) == 1, opened.name
    pkg = zipfile.ZipFile(io.BytesIO(opened.data))
    root = ElementTree.fromstring(pkg.read(parts["Snapshot"][0]))
    assert root.find("c:chart/c:dispBlanksAs", NS).get("val") == "gap"
    series = root.findall(".//c:lineChart/c:ser", NS)
    assert len(series) == 2
    model = opened.book["Model"]
    for ser, spec in zip(series, SNAP["chart"]["series"], strict=True):
        colour = ser.find("c:spPr/a:ln/a:solidFill/a:srgbClr", NS).get("val")
        assert colour.upper() == spec["colour"]
        values = split_refs(ser.find("c:val//c:f", NS).text)
        cats = split_refs(ser.find("c:cat//c:f", NS).text)
        assert {s for s, _ in values + cats} == {"Model"}
        assert len(values) == len(cats) == len(expected)
        for (_, address), label in zip(values, expected, strict=True):
            row = opened.model_row(address)
            assert (row["Block"], row["Row"], row["Column"]) == (*spec["row"], label)
            assert isinstance(model[address].value, int | float)
        assert [model[a].value for _, a in cats] == expected
    below = opened.extent("Snapshot", "Balance sheet and credit metrics")[2]
    peers_top = opened.extent("Snapshot", "Peers and relative value")[0]
    drawing = next(t for _, t, k in _rels(pkg, _sheet_parts(pkg)["Snapshot"]) if k == "drawing")
    anchors = [
        a
        for a in ElementTree.fromstring(pkg.read(drawing))
        if a.find("xdr:graphicFrame", NS) is not None
    ]
    assert len(anchors) == 1
    start = anchors[0].find("xdr:from", NS)
    first_row, first_col = (
        int(start.find("xdr:row", NS).text) + 1,
        int(start.find("xdr:col", NS).text) + 1,
    )
    assert first_col > HALF and below < first_row < peers_top, (opened.name, first_row, first_col)


# --- CS-R14: print and scale ---------------------------------------------------------------------


def estimate(ws, first_row: int, last_row: int) -> float:
    """The plan's D5 estimate, written here from its text: width in points is the sum over columns
    of (width * 7 + 5) * 0.75, height the sum of the row heights in points, the printable A3
    landscape area with 0.25 in margins 1154.6 by 805.9 points, scale = min(width ratio, height
    ratio, 1)."""
    widths = column_widths(ws)
    width = sum(points(widths[i]) for i in range(1, 49))
    default = ws.sheet_format.defaultRowHeight or 15
    height = sum((ws.row_dimensions[r].height or default) for r in range(first_row, last_row + 1))
    printable_w, printable_h = SNAP["print"]["printable_points"]
    return min(printable_w / width, printable_h / height, 1.0)


def print_range(ws) -> tuple[int, int]:
    match = re.fullmatch(
        r"'?Snapshot'?!?\$?A\$?([0-9]+):\$?AV\$?([0-9]+)", ws.print_area.replace("'", "")
    )
    assert match, ws.print_area
    return int(match.group(1)), int(match.group(2))


def test_print_settings_and_the_print_area_cover_the_grid_to_the_last_block(opened):
    """CS-R14, L2: A3 landscape, 0.25 in margins, centred, one page wide, gridlines off, frozen
    title band repeated as print titles, and a print area A..AV (48 columns) from row 1 to a row at
    or below the Peers block. Fails until D5 (today's sheet is 17 columns and fits A4-style)."""
    ws = opened.book["Snapshot"]
    p = SNAP["print"]
    assert (
        ws.page_setup.paperSize == p["paper_size"] and ws.page_setup.orientation == p["orientation"]
    )
    margins = ws.page_margins
    assert (margins.left, margins.right, margins.top, margins.bottom) == (p["margins_in"],) * 4
    assert ws.print_options.horizontalCentered is p["centred"]
    assert ws.page_setup.fitToWidth == p["fit_width"] and ws.sheet_properties.pageSetUpPr.fitToPage
    assert ws.sheet_view.showGridLines is p["gridlines"] and ws.freeze_panes == p["freeze"]
    assert ws.print_title_rows == p["title_rows"]
    first, last = print_range(ws)
    assert first == 1 and last >= opened.extent("Snapshot", "Peers and relative value")[2]


def test_print_scale_one_page_tall_when_the_estimate_reaches_the_floor_else_width_only_with_breaks(
    opened,
):
    """CS-R14, L2: the estimate of the sheet as saved decides: at or above 0.60 fit to one page tall
    (`fitToHeight` 1, no row break); below it `fitToHeight` 0 with zero or more breaks: exactly the
    tops of the full-width blocks that would straddle a page (RD32, the key's own simulation)."""
    ws = opened.book["Snapshot"]
    first, last = print_range(ws)
    value = estimate(ws, first, last)
    floor = SNAP["print"]["scale_floor"]
    breaks = [b.id for b in ws.row_breaks.brk]
    if value >= floor:
        assert ws.page_setup.fitToHeight == 1 and not breaks, (opened.name, value)
    else:
        below_floor_breaks_are_the_literal_ones(opened)  # RD32: zero or more, each one straddles


def tall_case(tmp_path):
    """The key's CP-1 with 120 term-loan rows in T4.18: tall enough that the estimate falls below
    the floor whatever the row heights are (120 rows at the 15-point default alone are 1,800
    points; 805.9 / 0.6 = 1,343)."""
    text = (cs.HANDOFFS / "CP-1.md").read_text(encoding="utf-8")
    rows = "\n".join(
        f"| Term Loan {n} | Term loan | loan | 5.0 | 5.0 | 5.0 | Not applicable: term loan |"
        f" First lien |"
        f" Senior secured | USD | 4.0 | 0.8 | SOFR + 3.75% | floating | Term SOFR | 375 | 50 |"
        f" 2031-03-{1 + n % 28:02d} | 6.0 | NBG_annual_2025.pdf, page 80 |"
        for n in range(120)
    )
    start = text.index("| Term Loan B |")
    end = text.index("\n", text.index("| Receivables facility |"))
    path = tmp_path / "CP-1-tall.md"
    path.write_text(text[:start] + rows + text[end:], encoding="utf-8")
    return replace(cs.CASES["full"], handoffs={**cs.CASES["full"].handoffs, "CP-1": path})


def test_print_scale_a_tall_sheet_falls_back_to_width_with_one_logged_estimate_and_breaks(
    tmp_path, tmp_path_factory, caplog
):
    """CS-R14, plan D5 (the below-floor sheet, hand-made): with 120 instruments the estimate is
    under 0.60, so `fitToHeight` is 0, the breaks are exactly the key's simulation (RD32: each
    one before a full-width block that straddles; none when none does), and exactly one warning
    carries the estimate to two decimals."""
    with caplog.at_level(logging.WARNING):
        o = _build(tmp_path_factory, "tall", tall_case(tmp_path))
    ws = o.book["Snapshot"]
    first, last = print_range(ws)
    value = estimate(ws, first, last)
    assert value < SNAP["print"]["scale_floor"], value
    below_floor_breaks_are_the_literal_ones(o)  # RD32: zero or more, each one straddles
    warned = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and f"{value:.2f}" in r.getMessage()
    ]
    assert len(warned) == 1, [r.getMessage() for r in caplog.records]


def test_print_scale_a_short_sheet_fits_one_page_with_no_break(interim):
    """CS-R14, plan D5 (the above-floor sheet): the `interim` snapshot is short; it fits one page
    tall and carries no break. Fails until D5."""
    ws = interim.book["Snapshot"]
    first, last = print_range(ws)
    assert estimate(ws, first, last) >= SNAP["print"]["scale_floor"]
    assert ws.page_setup.fitToHeight == 1 and not ws.row_breaks.brk


# --- Visual review keys (rulings-D.md RD25, RD26, RD29, RD30): red until the visual fix round -----

VISUAL_CASES = ("full", "no_scorecard", "tdg_cp1", "interim")
PROSE_COLUMNS = {  # block -> the Column of its prose cells (RD26: the cards that hold sentences)
    "Business description": "Value",
    "Investment thesis": "Value",
    "Strengths and weaknesses": "Mechanism",
    "Historical performance": "Text",
    "Near-term events": ("Event", "Credit relevance"),
    "Monitoring triggers": ("Trigger", "Threshold / Signal"),
}
HEAD_WORDS = re.compile(r"^(Bottom line|Key findings) \d")


@pytest.fixture(scope="module", params=VISUAL_CASES)
def vis(request, tmp_path_factory) -> Opened:
    return _build(tmp_path_factory, request.param)


def test_rd25_the_scorecard_strip_has_no_full_name_row_and_each_score_comment_names_its_factor(vis):
    """RD25 (V4): no Snapshot row holds the 17 full factor names (the strip is the 17 score cells
    with the short label under each); each score cell's comment contains its full factor name.
    Today a row of full names sits above the scores and a comment does not name the factor."""
    short = set(SNAP["short_labels"])
    full_only = {f for f in SNAP["scorecard_factors"] if f not in short}
    assert len(full_only) >= 10
    for row in vis.book["Snapshot"].iter_rows():
        names = {c.value for c in row if isinstance(c.value, str) and c.value in full_only}
        assert len(names) < 5, (vis.name, row[0].row, sorted(names))
    scored = vis.pick(block="Scorecard", column="Level")
    assert len(scored) == (17 if vis.name == "full" else 0), (vis.name, len(scored))
    for r in scored:
        cell = vis.book["Snapshot"][r["Cell"]]
        assert cell.comment is not None and r["Row"] in cell.comment.text, (r["Row"], r["Cell"])


def test_rd26_every_row_below_the_kpi_strip_has_one_height_and_prose_cells_are_merges(vis):
    """RD26 (V5): below the KPI strip every Snapshot row has the one standard height (the most
    common height there); the title band and the tile rows are excepted. Each prose cell (Business
    description, Investment thesis, Credit summary, Historical performance, Catalysts text) is the
    top-left of a merge. A card's own height is not pinned (RD33 c). Today prose rows are taller."""
    ws = vis.book["Snapshot"]
    strip_bottom = max(
        ws[r["Cell"]].row for r in vis.pick(block="Key figures") if r["Kind"] != "context"
    )
    _, last = print_range(ws)
    default = ws.sheet_format.defaultRowHeight or 15
    heights = {
        row: ws.row_dimensions[row].height or default for row in range(strip_bottom + 1, last + 1)
    }
    standard = max(set(heights.values()), key=list(heights.values()).count)
    odd = {row: h for row, h in heights.items() if h != standard}
    assert not odd, (vis.name, standard, odd)
    prose = 0
    for block, column in PROSE_COLUMNS.items():
        columns = (column,) if isinstance(column, str) else column
        for r in vis.pick(block=block):
            if r["Column"] not in columns or r["Kind"] not in ("copied", "analyst"):
                continue
            top, left, bottom, right = vis.box("Snapshot", r["Cell"])
            cell = ws[r["Cell"]]
            where = (vis.name, block, r["Cell"])
            assert (top, left) == (cell.row, cell.column) and (bottom, right) != (top, left), where
            prose += 1
    assert prose >= (6 if vis.name == "full" else 0), (vis.name, prose)


def test_rd29_the_model_title_is_one_left_aligned_unwrapped_row_merged_across_the_periods(vis):
    """RD29 (V8): the Model title sits in row 1, left-aligned, not wrapped, merged over at least
    the label column and every period column (a column count, RD33 b). Today it wraps in a
    narrow cell."""
    ws = vis.book["Model"]
    issuer = ALL_CASES[vis.name].issuer_name
    title = next(c for c in ws[1] if isinstance(c.value, str) and issuer in c.value)
    assert title.row == 1 and title.alignment.horizontal == "left", (vis.name, title.coordinate)
    assert not title.alignment.wrap_text, (vis.name, "wrapped")
    periods = vis.pick(sheet="Model", block="Header", row="Period")
    assert periods, vis.name
    merge = next((m for m in ws.merged_cells.ranges if title.coordinate in m), None)
    assert merge is not None, (vis.name, "title is not merged")
    assert merge.max_col - merge.min_col + 1 >= 1 + len(periods), (vis.name, str(merge))


def test_rd30_historical_performance_is_one_merged_cell_bottom_line_then_key_findings(vis):
    """RD30 (V9): no `Bottom line n` or `Key findings n` head on the Snapshot; Historical
    performance is one merged prose cell holding each module-written passage exactly, bottom line
    first, then key findings, one passage per line. Today each passage has a numbered head."""
    ws = vis.book["Snapshot"]
    heads = [
        c.coordinate
        for row in ws.iter_rows()
        for c in row
        if isinstance(c.value, str) and HEAD_WORDS.match(c.value)
    ]
    assert not heads, (vis.name, heads)
    if vis.name not in cs.CASES:
        return
    entries = [
        e
        for e in cs.expected_cells(ALL_CASES[vis.name])["entries"]
        if e["block"] == "Historical performance"
    ]
    wanted = [e["value"] for e in entries if e["row"].startswith("Bottom line")] + [
        e["value"] for e in entries if e["row"].startswith("Key findings")
    ]
    holding = [
        c
        for row in ws.iter_rows()
        for c in row
        if isinstance(c.value, str) and wanted[:1] and wanted[0] in c.value
    ]
    if not wanted:
        return
    assert len(holding) == 1, (vis.name, [c.coordinate for c in holding])
    assert [p for p in holding[0].value.split("\n") if p.strip()] == wanted, vis.name
    top, left, bottom, right = vis.box("Snapshot", holding[0].coordinate)
    assert (top, left) == (holding[0].row, holding[0].column) and (bottom, right) != (top, left)


# --- Key fix 9 (RD32): the literal break rule -----------------------------------------------------


def page_starts(
    heights: dict[int, float], manual: set[int], page: float, title: float
) -> list[int]:
    """The first row of each printed page: a manual break starts one, a row that does not fit on the
    page (after something other than the repeated title) starts one; every page after the first
    repeats the title band, counted in its used height."""
    starts, used = [1], 0.0
    for row in sorted(heights):
        content = used if len(starts) == 1 else used - title
        if row != 1 and (row in manual or (used + heights[row] > page and content > 0)):
            starts.append(row)
            used = title
        used += heights[row]
    return starts


def literal_breaks(o: Opened) -> set[int]:
    """RD32, CS-R14, written from the rule: walking the full-width blocks top to bottom with the
    breaks placed so far, a break goes before a block (its top row) only when that block itself
    would straddle the page it starts on at the width-only scale and would fit on a fresh page."""
    ws = o.book["Snapshot"]
    _, last = print_range(ws)
    default = ws.sheet_format.defaultRowHeight or 15
    heights = {row: ws.row_dimensions[row].height or default for row in range(1, last + 1)}
    widths = column_widths(ws)
    sheet_width = sum(points(widths[i]) for i in range(1, 49))
    printable_w, printable_h = SNAP["print"]["printable_points"]
    page = printable_h / min(printable_w / sheet_width, 1.0)
    title_rows = [int(n) for n in re.findall(r"[0-9]+", SNAP["print"]["title_rows"])]
    title = sum(heights[row] for row in range(title_rows[0], title_rows[-1] + 1))
    blocks = sorted(
        (o.extent("Snapshot", b["block"])[0], o.extent("Snapshot", b["block"])[2])
        for b in all_blocks()
        if b["side"] == "full" and o.has("Snapshot", b["block"])
    )
    manual: set[int] = set()
    for top, bottom in blocks:
        start = max(s for s in page_starts(heights, manual, page, title) if s <= top)
        carried = title if start != 1 else 0
        reaches = carried + sum(heights[row] for row in range(start, bottom + 1))
        alone = title + sum(heights[row] for row in range(top, bottom + 1))
        if start != top and reaches > page and alone <= page:
            manual.add(top)
    return manual


def below_floor_breaks_are_the_literal_ones(o: Opened) -> None:
    ws = o.book["Snapshot"]
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0, o.name
    committed = {b.id + 1 for b in ws.row_breaks.brk}  # a break after row n starts row n + 1
    assert committed == literal_breaks(o), (o.name, sorted(committed), sorted(literal_breaks(o)))


# --- Key fix 16 (RD39): header and level text fits its rows ---------------------------------------

HEADER_CASES = ("full", "no_scorecard", "tdg_cp1", "interim", "interim_unclassified")


@pytest.fixture(scope="module", params=HEADER_CASES)
def headed(request, tmp_path_factory) -> Opened:
    return _build(tmp_path_factory, request.param)


def wrapped_lines(text: str, limit: float) -> int:
    """Lines of `text` at `limit` characters a line with greedy word wrap (a word longer than a
    line breaks across lines; a line break starts a new line). The key's own count, not the
    writer's `_lines`."""
    total = 0
    for paragraph in text.split("\n"):
        used, lines = 0, 1
        for word in paragraph.split():
            need = len(word) + (1 if used else 0)
            if used and used + need > limit:
                lines, used = lines + 1, 0
                need = len(word)
            while need > limit:  # a word longer than the line
                lines, need = lines + 1, need - int(limit)
            used += need
        total += lines
    return total


def test_rd39_header_and_level_text_stands_on_enough_standard_rows_to_hold_its_lines(headed):
    """RD39 (V-b review M1), RD26: every Snapshot string cell below the KPI strip that is not a
    formula and not shrunk to fit stands on merged rows whose summed height holds its estimated
    lines: `LINE_POINTS` x lines + 3 points (one line fits the one standard row), a line holding
    the merge's width in grid columns x `CHARS_PER_UNIT` characters. Today grid headers, part
    headers and the scorecard level row are one 15-point row whatever their text needs (full H25,
    AH25, AO25, AJ41)."""
    ws = headed.book["Snapshot"]
    strip = max(ws[r["Cell"]].row for r in headed.pick(block="Key figures"))
    default = ws.sheet_format.defaultRowHeight or 15
    widths = column_widths(ws)
    shapes = {(m.min_row, m.min_col): m for m in ws.merged_cells.ranges}
    short, unwrapped = [], []
    for row in ws.iter_rows(min_row=strip + 1):
        for cell in row:
            if not isinstance(cell.value, str) or cell.value.startswith("="):
                continue
            box = shapes.get((cell.row, cell.column))
            last_col = box.max_col if box else cell.column
            last_row = box.max_row if box else cell.row
            width = sum(widths[i] for i in range(cell.column, last_col + 1))
            have = sum(
                ws.row_dimensions[r].height or default for r in range(cell.row, last_row + 1)
            )
            lines = wrapped_lines(cell.value, width * writer.CHARS_PER_UNIT)
            need = writer.LINE_POINTS * lines + 3 if lines > 1 else 0  # one line: one standard row
            if need > have + 0.01:
                short.append((cell.coordinate, cell.value[:30], need, have))
            # RD50(f): a text cell that needs more than one line wraps onto its merged rows, and is
            # never shrunk to fit (the unit cells, RD24, included); otherwise it runs into its
            # neighbour
            if lines > 1 and not (cell.alignment.wrap_text and not cell.alignment.shrink_to_fit):
                unwrapped.append((cell.coordinate, cell.value[:30], lines))
    assert short == [], (headed.name, short)
    assert unwrapped == [], (headed.name, unwrapped)


def test_rd50f_a_model_row_label_wraps_within_its_own_row_and_the_row_holds_its_lines(headed):
    """RD50(f), RD51(d), V6, V7: every Model row label wraps (`wrap_text`) within its own row, not
    on merged rows (no merged rows on the Model); that row is at least `LINE_POINTS` x lines + 3
    points tall for the key's greedy line count at the label column's width x `CHARS_PER_UNIT`.
    The title (B1) is the one cell that stays on one line (RD29). Today a label does not wrap
    although its row is tall enough (tdg_cp1 A19, A20, A123)."""
    ws = headed.book["Model"]
    widths = column_widths(ws)
    default = ws.sheet_format.defaultRowHeight or 15
    labels = [r for r in headed.pick(sheet="Model", column="Row label") if r["Kind"] == "label"]
    assert labels, headed.name
    multi = 0
    for r in labels:
        cell = ws[r["Cell"]]
        where = (headed.name, cell.coordinate, str(cell.value)[:30])
        box = headed.box("Model", cell.coordinate)
        assert box[0] == box[2], (where, "merged rows on the Model", box)
        assert cell.alignment.wrap_text is True, where
        lines = wrapped_lines(str(cell.value), widths[cell.column] * writer.CHARS_PER_UNIT)
        have = ws.row_dimensions[cell.row].height or default
        if lines > 1:
            multi += 1
            assert have + 0.01 >= writer.LINE_POINTS * lines + 3, (where, lines, have)
    assert multi or headed.name != "tdg_cp1", headed.name


# --- Visual review 2 keys (rulings-D.md RD41 to RD46): red until the visual fix round 2 ----------

GAP_LINE = "Not available for this run."


def test_rd41_a_gap_line_is_a_wholly_absent_block_under_its_head_and_shareholders_is_a_row(vis):
    """RD41 (M2): `Not available for this run.` appears only for a block with no figure or text
    rows at all, with that block's head drawn in the cell directly above; a present block holds no
    such line (Model rows under Structuring EBITDA; full row 79). A missing profile Shareholders
    reads label `Shareholders` and value `–`, not a gap line."""
    for name in ("Snapshot", "Model"):
        ws = vis.book[name]
        for row in ws.iter_rows():
            for cell in row:
                if cell.value != GAP_LINE:
                    continue
                found = [r for r in vis.pick(sheet=name) if r["Cell"] == cell.coordinate]
                where = (vis.name, name, cell.coordinate, found[:1])
                assert found, where
                block = found[0]["Block"]
                others = [
                    r
                    for r in vis.pick(sheet=name)
                    if r["Block"] == block
                    and r["Kind"] not in ("gap", "label", "context", "reason")
                    and r["Row"] != "(title)"
                ]
                # a Model table's gap line stands under its own section head (RD41a)
                assert name == "Model" or others == [], (where, others[:2])
                above = vis.box(name, cell.coordinate)[0] - 1
                heads = [
                    r
                    for r in vis.pick(sheet=name)
                    if (r["Row"] == "(title)" or r["Kind"] in ("title", "head"))
                    and vis.box(name, r["Cell"])[2] == above
                ]
                assert heads, (where, "no block head directly above")
                if name == "Model":  # audit L2: the line stands under the head of the absent
                    # table, not under its present section's own head (the Sources Block keeps
                    # the present section), and a section head or a blank row follows it (RD41a)
                    top = vis.box(name, cell.coordinate)
                    head_text = ws.cell(row=top[0] - 1, column=top[1]).value
                    assert head_text != found[0]["Block"], (where, head_text)
                    after = ws.cell(row=top[2] + 1, column=top[1])
                    heads_after = [
                        r
                        for r in vis.pick(sheet=name)
                        if r["Cell"] == after.coordinate
                        and (r["Row"] == "(title)" or r["Kind"] in ("title", "head"))
                    ]
                    assert after.value is None or heads_after, (where, after.value)
    # RD47g: the row is found by its Sources Block `Shareholders` (a Sources row has no Block
    # `Company profile`); its value cell is the text, or `–` with its reason when it is missing
    sheet = vis.book["Snapshot"]
    value = vis.one(block="Shareholders", row="Shareholders", column="Value")
    cell = sheet[value["Cell"]]
    row = [c.value for c in sheet[cell.row] if c.value is not None]
    assert "Shareholders" in row, (vis.name, row)
    shown = [v for v in row if v != "Shareholders"]
    assert shown and GAP_LINE not in shown, (vis.name, shown)
    if value["Kind"] == "gap":
        assert cell.value == "–", (vis.name, cell.value)
        assert cell.comment is not None and cell.comment.text.strip(), (vis.name, cell.comment)
        reasons = vis.pick("Sources", block="Shareholders", row="Shareholders", column="Reason")
        assert reasons, (vis.name, "reason not on Sources")
    else:
        assert value["Kind"] == "copied" and cell.value, (vis.name, value)


def test_rd44_the_scorecard_strip_spans_the_right_half_without_overlap(full):
    """RD44 (M5), RD39, RD23: the 17 level cells run from the right half's first column to its
    last; no two merge boxes overlap; each short label fits its cell by the key's wrap estimate and
    stands on merged rows holding its lines. (The gap level is the next test, RD47h.)"""
    sheet = full.book["Snapshot"]
    widths = column_widths(sheet)
    default = sheet.sheet_format.defaultRowHeight or 15
    levels = []
    for factor in SNAP["scorecard_factors"]:
        found = full.pick(block="Scorecard", row=factor, column="Level") or [
            r for r in full.pick(block="Scorecard", row=factor) if r["Kind"] in ("copied", "gap")
        ]
        levels.append(full.box("Snapshot", found[0]["Cell"]))
    assert levels[0][1] == HALF + 1, levels[0]
    assert max(b[3] for b in levels) == SNAP["grid"]["columns"], levels[-1]
    for left, right in itertools.pairwise(levels):
        assert left[3] < right[1], (left, right)
    for box, short in zip(levels, SNAP["short_labels"], strict=True):
        label = sheet.cell(row=box[2] + 1, column=box[1])
        assert label.value == short
        width = sum(widths[i] for i in range(box[1], box[3] + 1))
        lines = wrapped_lines(short, width * writer.CHARS_PER_UNIT)
        # RD48(1): the label's height is its merged range's (a wrapped label stands on two merged
        # standard rows, RD39), never one taller row
        merged = next((m for m in sheet.merged_cells.ranges if label.coordinate in m), None)
        top, bottom = (merged.min_row, merged.max_row) if merged else (label.row, label.row)
        if merged is not None:
            assert (merged.min_col, merged.max_col) == (box[1], box[3]), (short, merged)
        have = sum(sheet.row_dimensions[r].height or default for r in range(top, bottom + 1))
        assert lines == 1 or writer.LINE_POINTS * lines + 3 <= have, (short, lines, have)
        if lines > 1:
            assert bottom - top + 1 >= 2, (short, lines, top, bottom)


def test_rd44_a_level_not_scored_is_a_dash_in_gap_look_with_its_reason_in_the_comment(full):
    """RD44 (M5), RD40, RD47h, RD23: the handoff's level `Not scored` stays a copied Sources row
    (its text unchanged); its cell is `–` in gap look (`52525B`, not italic) and the comment holds
    the reason the line gives. A level is a copied cell, never kind gap, so the key picks the cells
    whose handoff text is `Not scored` and fails when the case has none."""
    sheet = full.book["Snapshot"]
    cells = [
        r
        for r in full.pick(block="Scorecard", column="Level", kind="copied")
        if r["Handoff text"] == "Not scored"
    ]
    assert cells, "no case row has a level `Not scored`"
    for r in cells:
        cell = sheet[r["Cell"]]
        line = cs.physical_lines(cs.CASES["full"].handoffs[r["Module"]].read_text("utf-8"))
        reason = cs.pipe_cells(line[r["Line"] - 1])[-1]  # `Not supplied: no reliable ...`
        assert cell.value == "–", (r, cell.value)
        assert cell.comment is not None and reason in cell.comment.text.split("\n"), (r, reason)
        assert cell.font.color is not None and cell.font.color.rgb[-6:] == "52525B", r
        assert not cell.font.i, r


def test_rd45_snapshot_financials_and_balance_sheet_heads_carry_the_models_unit_text(vis):
    """RD45 (M6), CS-R9: the Snapshot heads of Financials and Balance sheet and credit metrics each
    hold the unit text the Model corner draws, exactly (full: `GBP millions`)."""
    unit = vis.book["Model"]["A3"].value
    assert isinstance(unit, str) and unit.strip(), vis.name
    for block in ("Financials", "Balance sheet and credit metrics"):
        titles = [
            r
            for r in vis.pick(block=block)
            if r["Row"] == "(title)" and r["Column"] in (None, "Head", "(title)")
        ] or [r for r in vis.pick(block=block) if r["Row"] == "(title)"]
        if not titles:
            continue
        head = vis.book["Snapshot"][titles[0]["Cell"]].value
        assert unit in head, (vis.name, block, head, unit)


def test_rd46_spread_and_the_date_are_separate_aligned_columns(vis):
    """RD46: in Capital structure, the Spread and the ISO date never share a cell, and each sits in
    its own column: every instrument's Spread cell starts at one column and its date cell at
    another, the two merge boxes disjoint."""
    iso = re.compile(r"\d{4}-\d{2}-\d{2}")
    spreads = {
        vis.box("Snapshot", r["Cell"])[1:4:2]
        for r in vis.pick(block="Capital structure", column="Spread (bps)")
        if r["Row"] != "(header)"
    }
    dates = {
        vis.box("Snapshot", r["Cell"])[1:4:2]
        for r in vis.pick(block="Capital structure", column="Maturity")
        if r["Row"] != "(header)"
    }
    assert len(spreads) <= 1 and len(dates) <= 1, (vis.name, spreads, dates)
    for r in vis.pick(block="Capital structure", column="Spread (bps)"):
        value = vis.book["Snapshot"][r["Cell"]].value
        assert not (isinstance(value, str) and iso.search(value)), (vis.name, r["Cell"], value)
    for r in vis.pick(block="Capital structure", column="Maturity"):
        value = vis.book["Snapshot"][r["Cell"]].value
        assert not (isinstance(value, (int, float)) and r["Row"] != "(header)"), (
            vis.name,
            r["Cell"],
        )
        if r["Row"] != "(header)":  # a left date after the right-aligned Spread figure: set apart
            align = vis.book["Snapshot"][r["Cell"]].alignment
            assert align.horizontal == "left" and (align.indent or 0) >= 1, (
                vis.name,
                r["Cell"],
                align.horizontal,
                align.indent,
            )
    # the same gap between Peers `EBITDA margin` (right) and the left `Position vs issuer` text
    for r in vis.pick(block="Peers and relative value", column="Position vs issuer"):
        if r["Row"] != "(header)":
            align = vis.book["Snapshot"][r["Cell"]].alignment
            assert align.horizontal == "left" and (align.indent or 0) >= 1, (
                vis.name,
                r["Cell"],
                align.horizontal,
                align.indent,
            )
