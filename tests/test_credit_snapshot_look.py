"""Credit Snapshot answer key, the look (PR B): the rules of
`docs/rulings/2026-12-03-credit-snapshot-redesign.md` that are about how a cell looks and what the
logo is, read from the saved bytes. Every expected value is written here from the ruling's CS-2,
CS-3, CS-R11, CS-R13 and Styling table, never from the writer.

SYNTHETIC: the workbook is the key's invented "Northbridge" run (`tests/credit_snapshot_case.py`).
The case builds in about a second, so this file is fast. The layout is not asserted here (PR C and
D move cells); every test finds its cells through the `Sources` sheet or by their look.
"""

from __future__ import annotations

import hashlib
import io
import json
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import credit_snapshot_case as cs
import pytest
from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.worksheet.cell_range import CellRange

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

READER_SHEETS = ("Snapshot", "Model", "Inputs", "Matrix")
ALL_SHEETS = (*READER_SHEETS, "Sources")
ACCENT, MARKET_TEXT, PLACEHOLDER_TEXT = "1D4ED8", "1E40AF", "8E8E96"
# CS-R11: the words an analyst cell may show in grey italic.
PLACEHOLDERS = frozenset({"FIGI", "bps", "px", "score", "date", "name", "S&P", "Fitch"})
# CS-R11, data gap G14: the columns a terminal fills (PR D's table: `1M change`, `YTD change`).
MARKET_COLUMNS = frozenset(
    {
        *("Facility rating", "Bid", "Ask", "Mid", "3Y DM"),
        *("1M move", "YTD move", "1M change", "YTD change"),
    }
)
REQUIRED_MARKET = frozenset({"Facility rating", "Bid", "Ask"})
# the peers table of the `full` case holds the other four as empty market cells (D0 key)
REQUIRED_MARKET_PEERS = frozenset({"Mid", "3Y DM", "1M change", "YTD change"})
# CS-R10, CS-R11: (block, column) of a blank analyst cell no formula reads -> the placeholder word.
# Guidance and OID are not here: with an entered talk range they are entered cells (parked
# item), and with none they show `bps` and `px` (`test_credit_snapshot_layout.py` pins both).
PLACEHOLDER_AT = {
    ("New issue", "FIGI"): "FIGI",
    ("New issue", "Commit date"): "date",
    ("New issue", "Covenant score"): "score",
    ("Capital structure", "FIGI"): "FIGI",
    ("Peers and relative value", "FIGI"): "FIGI",
}
# the same by (block, row, column): the issuer FIGI, the two agencies with a word, the analyst's
# name and date. Moody's has no word in the ruling's list, so it stays empty.
PLACEHOLDER_AT_ROW = {
    ("Header", "Issuer FIGI", "Value"): "FIGI",
    ("Corporate ratings", "S&P", "Rating and outlook"): "S&P",
    ("Corporate ratings", "Fitch", "Rating and outlook"): "Fitch",
    ("Recommendation", "Analyst", "Name"): "name",
    ("Recommendation", "Analyst", "Date"): "date",
}
# CS-R13: the owner-supplied asset, hashed by hand from the file the owner supplied.
LOGO_SHA256 = "2f981a69a476462d7a414b809a4cc559bfef4880ac7d0e24821573e843f8b2ee"
LOGO_NAME = "ssim-logo-blue.png"
LOGO_PIXELS = (463, 69)
EMU_PER_POINT = 12700
LOGO_EMU = (139 * EMU_PER_POINT, 21 * EMU_PER_POINT)  # CS-R13: 139 by 21 points
BRAND = Path(__file__).resolve().parents[1] / "src" / "deploy_vii" / "assets" / "brand"

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pkg": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}


@pytest.fixture(scope="module", params=sorted(cs.CASES))
def case(request):
    """Every case the key builds (each takes a second or two): the look holds for all of them."""
    return request.param


@pytest.fixture(scope="module")
def data(tmp_path_factory, case):
    built = cs.build_case(tmp_path_factory.mktemp("look"), cs.CASES[case])
    return writer.workbook_bytes(snap.gather(snap.load_run(built.folder, built.stores.both())))


@pytest.fixture(scope="module")
def book(data):
    return load_workbook(io.BytesIO(data))


@pytest.fixture(scope="module")
def sources(book):
    return _sources_of(book)


def analyst_cells(book, sources):
    """(Sources row, cell) for every analyst cell on a reader sheet."""
    return [
        (row, book[row["Sheet"]][row["Cell"]])
        for row in sources
        if row["Kind"] == "analyst" and row["Sheet"] in READER_SHEETS
    ]


def rgb6(color) -> str | None:
    value = getattr(color, "rgb", None)
    return value[-6:].upper() if isinstance(value, str) else None


# --- No yellow (CS-2) -----------------------------------------------------------------------------


def yellow_rgb(rgb) -> bool:
    """Yellow by hue (L3): hue 40 to 70 degrees with some saturation (0.15) and brightness, so a
    pale yellow (`FFF2CC`), a strong one (`FFFF00`) and a darker one (`FFC000`, `FBBF24`) all count
    while the palette's orange heat (`FDBA74`, hue 31) and blues, greys, red and green do not."""
    import colorsys

    if not isinstance(rgb, str) or len(rgb) not in (6, 8):
        return False
    red, green, blue = (int(rgb[-6:][i : i + 2], 16) / 255 for i in (0, 2, 4))
    hue, saturation, value = colorsys.rgb_to_hsv(red, green, blue)
    return 40 <= hue * 360 <= 70 and saturation >= 0.15 and value >= 0.6


def conditional_colours(sheet) -> list:
    found = []
    for item in sheet.conditional_formatting:
        for rule in item.rules:
            scale = rule.colorScale
            found += [c.rgb for c in scale.color] if scale is not None else []
            fill = rule.dxf.fill if rule.dxf is not None else None
            found += [c.rgb for c in (fill.bgColor, fill.fgColor)] if fill is not None else []
            found += [rule.dataBar.color.rgb] if rule.dataBar is not None else []
    return found


def test_the_yellow_judge_knows_yellow():
    """The judge below is not vacuous: it names the template's yellow and the old analyst fill."""
    assert yellow_rgb("FFF2CC") and yellow_rgb("FFFFFF00") and yellow_rgb("FFFF99")
    assert all(yellow_rgb(c) for c in ("FFC000", "FBBF24", "FFD966", "F4B400", "E6C200"))
    palette = ("EFF6FF", "F5F8FF", "F4F4F5", "FED7AA", "FDBA74", "BFDBFE", "E4E4E7", "DC2626")
    assert not any(yellow_rgb(c) for c in (*palette, "15803D", "1D4ED8", "EA580C", "8E8E96"))


def test_no_cell_fill_on_any_sheet_is_yellow(book):
    """CS-2."""
    for name in ALL_SHEETS:
        seen = [
            cell.coordinate
            for row in book[name].iter_rows()
            for cell in row
            if not isinstance(cell, MergedCell)
            and cell.fill.fill_type == "solid"
            and yellow_rgb(cell.fill.start_color.rgb)
        ]
        assert not seen, (name, seen[:5])


def test_no_conditional_format_colour_on_any_sheet_is_yellow(book):
    """CS-2, CS-R11."""
    for name in ALL_SHEETS:
        assert not [c for c in conditional_colours(book[name]) if yellow_rgb(c)], name


# --- Analyst, market and placeholder cells (CS-2, CS-R11) -----------------------------------------


def test_every_analyst_cell_has_no_fill_and_a_dotted_blue_bottom_border(book, sources):
    """CS-2, CS-R11."""
    found = analyst_cells(book, sources)
    assert len(found) > 10
    for row, cell in found:
        where = (row["Sheet"], row["Cell"], row["Block"], row["Row"], row["Column"])
        assert cell.fill.fill_type is None, where
        assert cell.border.bottom.style == "dotted", where
        assert rgb6(cell.border.bottom.color) == ACCENT, where


def test_a_market_cell_is_empty_and_its_text_is_dark_blue(book, sources, case):
    """CS-R11 (market cell): no fill, the dotted border, text `1E40AF`, empty until the Bloomberg
    formulas are added; no cached or static market value is written."""
    market = [
        (row, cell) for row, cell in analyst_cells(book, sources) if row["Column"] in MARKET_COLUMNS
    ]
    assert {row["Column"] for row, _ in market} >= REQUIRED_MARKET
    if case == "full":
        assert {row["Column"] for row, _ in market} >= REQUIRED_MARKET_PEERS
    for row, cell in market:
        where = (row["Sheet"], row["Cell"], row["Column"])
        assert cell.value is None, where
        assert rgb6(cell.font.color) == MARKET_TEXT, where
        assert cell.fill.fill_type is None and cell.border.bottom.style == "dotted", where


def formula_targets(book) -> set[tuple[str, str]]:
    """Every (sheet, address) a formula in the workbook names, ranges expanded; a quoted string is
    not a reference."""
    pattern = re.compile(
        r"(?:(?P<sheet>[A-Za-z_]\w*)!)?\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)"
        r"(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?"
    )
    found = set()
    for sheet in book.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if not (isinstance(cell.value, str) and cell.value.startswith("=")):
                    continue
                text = re.sub(r'"[^"]*"', "", cell.value)
                for hit in pattern.finditer(text):
                    if hit["sheet"] is not None and hit["sheet"] not in book.sheetnames:
                        continue
                    where = hit["sheet"] or sheet.title
                    last = f"{hit['c2']}{hit['r2']}" if hit["c2"] else f"{hit['c1']}{hit['r1']}"
                    box = CellRange(f"{hit['c1']}{hit['r1']}:{last}")
                    found |= {(where, f"{col}{r}") for r, col in _cells(box)}
    return found


def _cells(box: CellRange):
    from openpyxl.utils import get_column_letter

    for r in range(box.min_row, box.max_row + 1):
        for c in range(box.min_col, box.max_col + 1):
            yield r, get_column_letter(c)


def test_the_formula_reader_sees_the_workbooks_own_references(book):
    """Guards the next tests: the reader finds the cells the mirror and enterprise-value formulas
    name, so 'no formula reads it' is not vacuous."""
    assert len(formula_targets(book)) > 50


def test_a_placeholder_word_is_only_in_an_analyst_cell_in_grey_italic(book, sources):
    """CS-R11: a placeholder word (`FIGI`, `bps`, `px`, `score`, `date`, `name`, `S&P`, `Fitch`) is
    written only in an analyst cell, in grey italic `8E8E96`; and at least one is shown."""
    analyst = {(row["Sheet"], row["Cell"]) for row, _ in analyst_cells(book, sources)}
    shown = []
    for name in READER_SHEETS:
        for row in book[name].iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value in PLACEHOLDERS:
                    shown.append((name, cell.coordinate))
    in_analyst = [where for where in shown if where in analyst]
    if any(row["Block"] == "New issue" for row, _ in analyst_cells(book, sources)):
        assert in_analyst, "no placeholder word is shown in any analyst cell"
    for name, address in in_analyst:
        cell = book[name][address]
        assert cell.font.italic is True, (name, address)
        assert rgb6(cell.font.color) == PLACEHOLDER_TEXT, (name, address)


def test_no_label_or_value_cell_other_than_an_analyst_cell_holds_a_placeholder_word(book, sources):
    """CS-R11. A column header may be named `FIGI`; that is a label, not a placeholder, so only
    cells the Sources sheet lists as copied, computed, gap or entered are judged."""
    analyst = {(row["Sheet"], row["Cell"]) for row, _ in analyst_cells(book, sources)}
    for row in sources:
        if row["Sheet"] not in READER_SHEETS or row["Kind"] in ("analyst", "label", "rule"):
            continue
        value = book[row["Sheet"]][row["Cell"]].value
        assert value not in PLACEHOLDERS or (row["Sheet"], row["Cell"]) in analyst, row


def test_no_formula_reads_a_cell_that_holds_a_placeholder_word(book):
    """CS-R11: the plan pins that no formula references a placeholder cell."""
    holding = {
        (name, cell.coordinate)
        for name in READER_SHEETS
        for row in book[name].iter_rows()
        for cell in row
        if isinstance(cell.value, str) and cell.value in PLACEHOLDERS
    }
    labels = {
        (row["Sheet"], row["Cell"]) for row in _sources_of(book) if row["Kind"] in ("label", "rule")
    }
    assert not ((holding - labels) & formula_targets(book))


def test_an_analyst_cell_a_formula_reads_is_empty(book, sources):
    """CS-R11: equity value, EV multiple, the `Inputs` levels and prices, the confirm cells stay
    empty, because a formula reads them."""
    read = formula_targets(book)
    cells = [
        (row, cell)
        for row, cell in analyst_cells(book, sources)
        if (row["Sheet"], row["Cell"]) in read
    ]
    assert cells
    for row, cell in cells:
        assert cell.value is None, (row["Sheet"], row["Cell"], row["Block"], row["Column"])


def _sources_of(book) -> list[dict]:
    sheet = book["Sources"]
    header = [c.value for c in sheet[1]]
    return [
        dict(zip(header, (c.value for c in row), strict=True))
        for row in sheet.iter_rows(min_row=2)
        if any(c.value is not None for c in row)
    ]


def test_the_1m_and_ytd_change_rules_colour_the_text_and_fill_nothing(book, sources):
    """Styling table: green and red text for positive and negative; no fill."""
    moves = {
        (row["Sheet"], row["Cell"])
        for row in sources
        if row["Column"] in ("1M move", "YTD move", "1M change", "YTD change")
    }
    assert moves
    seen = 0
    for name in READER_SHEETS:
        for item in book[name].conditional_formatting:
            if not any((name, str(ref)) in moves for ref in str(item.sqref).split()):
                continue
            for rule in item.rules:
                seen += 1
                assert rule.dxf.fill is None, (name, str(item.sqref))
                assert rule.dxf.font is not None and rule.dxf.font.color is not None
    assert seen


# --- Type and title band (Styling) ----------------------------------------------------------------


def test_every_cell_with_a_value_on_a_reader_sheet_is_set_in_arial_9_and_the_title_in_14(
    book, case
):
    """Styling table: Arial 9 (title 14, section heads 9 bold). The title is the issuer name's cell
    in the title band; every other valued cell is size 9."""
    issuer = cs.CASES[case].issuer_name
    for name in READER_SHEETS:
        fonts = {
            (
                cell.font.name,
                cell.font.size,
                issuer in cell.value if isinstance(cell.value, str) else False,
            )
            for row in book[name].iter_rows()
            for cell in row
            if not isinstance(cell, MergedCell) and cell.value is not None
        }
        names = {n for n, _, _ in fonts}
        assert names == {"Arial"}, (name, names)
        for _, size, _ in fonts:
            assert size in (9, 14), (name, size)
    for name in ("Snapshot", "Model"):
        title = issuer_cell(book, name, issuer)
        assert title is not None and title.font.size == 14, name
        assert title.font.bold is True, name


@pytest.mark.parametrize("name", ["Snapshot", "Model"])
def test_the_title_band_has_no_fill(book, name):
    """Styling table: accent title rule only, no filled band. The band is the first two rows."""
    for row in book[name].iter_rows(min_row=1, max_row=2):
        for cell in row:
            if not isinstance(cell, MergedCell):
                assert cell.fill.fill_type is None, (name, cell.coordinate)


# --- The logo (CS-3, CS-R13), read from the saved bytes, not through load_workbook ----------------


def provenance_entry() -> dict:
    entries = json.loads((BRAND / "provenance.json").read_text(encoding="utf-8"))
    (entry,) = [e for e in entries if e["file"] == LOGO_NAME]
    return entry


def test_the_logo_asset_is_recorded_in_the_brand_provenance():
    """CS-R13: owner-supplied brand asset under D37, with the asset's own hash and size."""
    entry = provenance_entry()
    assert entry["sha256"] == LOGO_SHA256
    assert entry["bytes"] == 7495
    assert hashlib.sha256((BRAND / LOGO_NAME).read_bytes()).hexdigest() == LOGO_SHA256
    assert "D37" in entry["licence"]


def package(data: bytes) -> zipfile.ZipFile:
    return zipfile.ZipFile(io.BytesIO(data))


def relationships(pkg: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """Id -> (type suffix, resolved target part) of a part's relationships file."""
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", f"{name}.rels")
    if path not in pkg.namelist():
        return {}
    found = {}
    for rel in ElementTree.fromstring(pkg.read(path)).findall("pkg:Relationship", NS):
        target = rel.get("Target", "")
        resolved = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(folder, target))
        )
        found[rel.get("Id", "")] = (rel.get("Type", "").rsplit("/", 1)[-1], resolved)
    return found


def sheet_parts(pkg: zipfile.ZipFile) -> dict[str, str]:
    """Sheet name -> its part, through workbook.xml and its relationships."""
    rels = relationships(pkg, "xl/workbook.xml")
    root = ElementTree.fromstring(pkg.read("xl/workbook.xml"))
    key = f"{{{NS['rel']}}}id"
    return {
        s.get("name", ""): rels[s.get(key, "")][1]
        for s in root.findall("main:sheets/main:sheet", NS)
    }


def drawings_with_images(pkg: zipfile.ZipFile) -> dict[str, list[tuple[str, str]]]:
    """Sheet name -> [(drawing part, image part)] for every image its drawings point to."""
    found: dict[str, list[tuple[str, str]]] = {}
    for name, part in sheet_parts(pkg).items():
        found[name] = []
        for kind, drawing in relationships(pkg, part).values():
            if kind != "drawing":
                continue
            for image_kind, image in relationships(pkg, drawing).values():
                if image_kind == "image":
                    found[name].append((drawing, image))
    return found


def test_each_drawing_has_its_own_media_part_and_each_is_the_asset(data):
    """CS-3, CS-R13: openpyxl 3.1.5 writes one media part per drawing, so exactly two (Snapshot
    and Model), each byte for byte the owner's asset (463 by 69 pixels); no part is missing."""
    pkg = package(data)
    media = sorted(n for n in pkg.namelist() if n.startswith("xl/media/"))
    assert len(media) == 2, media
    assert len(set(pkg.namelist())) == len(pkg.namelist()), "duplicate part names in the package"
    for part in media:
        png = pkg.read(part)
        assert hashlib.sha256(png).hexdigest() == provenance_entry()["sha256"] == LOGO_SHA256, part
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        size = (int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big"))
        assert size == LOGO_PIXELS, part


def test_the_snapshot_and_the_model_draw_the_logo_and_no_other_sheet_draws_an_image(data):
    """CS-3: the firm's logo on the Snapshot and the Model only; each drawing's relationship file
    points to an existing media part, and the two drawings point to different parts."""
    pkg = package(data)
    media = {n for n in pkg.namelist() if n.startswith("xl/media/")}
    drawn = drawings_with_images(pkg)
    for name in ("Snapshot", "Model"):
        assert len(drawn[name]) == 1, (name, drawn[name])
        assert drawn[name][0][1] in media, (name, drawn[name][0][1], sorted(media))
    assert drawn["Snapshot"][0][1] != drawn["Model"][0][1]
    assert {n: d for n, d in drawn.items() if d and n not in ("Snapshot", "Model")} == {}


def issuer_cell(book, name: str, issuer: str):
    """The cell in the sheet's first two rows that holds the issuer's name."""
    for row in book[name].iter_rows(min_row=1, max_row=2):
        for cell in row:
            if isinstance(cell.value, str) and issuer in cell.value:
                return cell
    return None


@pytest.mark.parametrize("name", ["Snapshot", "Model"])
def test_the_logo_is_anchored_in_the_title_band_left_of_the_issuer_name(data, book, name, case):
    """CS-3, CS-R13: left of the issuer name, 139 by 21 points."""
    pkg = package(data)
    own = drawings_with_images(pkg)[name]
    assert own, f"{name}: no drawing with an image"
    (drawing, _) = own[0]
    root = ElementTree.fromstring(pkg.read(drawing))
    pics = root.findall(".//xdr:pic", NS)
    assert len(pics) == 1, f"{name}: {len(pics)} pictures in {drawing}"
    pic = pics[0]
    anchor = next(a for a in root if pic in list(a.iter()))
    start = anchor.find("xdr:from", NS)
    col = int(start.findtext("xdr:col", namespaces=NS))
    row = int(start.findtext("xdr:row", namespaces=NS))
    issuer = issuer_cell(book, name, cs.CASES[case].issuer_name)
    assert issuer is not None, f"{name}: the issuer name is not in the title band"
    assert row + 1 <= 2
    assert (col + 1) < issuer.column
    extent = anchor.find("xdr:ext", NS)
    if extent is None:
        extent = pic.find("xdr:spPr/a:xfrm/a:ext", NS)
    assert (int(extent.get("cx")), int(extent.get("cy"))) == LOGO_EMU


def test_the_logo_is_the_only_picture_in_each_drawing(data):
    """CS-3: issuer logos are still not drawn."""
    pkg = package(data)
    for name, items in drawings_with_images(pkg).items():
        for drawing, _ in items:
            root = ElementTree.fromstring(pkg.read(drawing))
            assert len(root.findall(".//xdr:pic", NS)) == 1, (name, drawing)


# --- The reverse of the analyst look, the placeholder mapping, the title rule ---------------------


def test_no_cell_that_is_not_an_analyst_cell_has_the_dotted_blue_border(book, sources):
    """CS-R11, the reverse: the dotted `1D4ED8` bottom border marks an analyst cell and nothing
    else, on every sheet."""
    analyst = {(row["Sheet"], row["Cell"]) for row in sources if row["Kind"] == "analyst"}
    for name in ALL_SHEETS:
        stray = [
            cell.coordinate
            for row in book[name].iter_rows()
            for cell in row
            if not isinstance(cell, MergedCell)
            and cell.border.bottom is not None
            and cell.border.bottom.style == "dotted"
            and rgb6(cell.border.bottom.color) == ACCENT
            and (name, cell.coordinate) not in analyst
        ]
        assert not stray, (name, stray[:5])


def test_the_placeholder_mapping_of_the_new_layout(book, sources, case):
    """CS-R10, CS-R11, CS-9 (M11): a FIGI slot shows `FIGI` (issuer, transaction row, capital
    structure row, peer row), a commit date `date`, a covenant score `score`, an agency not entered
    `S&P` or `Fitch`, the analyst's name and date `name` and `date`; each is an analyst cell on the
    Snapshot that no formula reads. Fails until D3."""
    pinned = [
        r
        for r in sources
        if r["Sheet"] == "Snapshot"
        and r["Kind"] == "analyst"
        and (
            (r["Block"], r["Column"]) in PLACEHOLDER_AT
            or (r["Block"], r["Row"], r["Column"]) in PLACEHOLDER_AT_ROW
        )
    ]
    assert pinned, case
    for row in pinned:
        word = PLACEHOLDER_AT_ROW.get((row["Block"], row["Row"], row["Column"]))
        word = word or PLACEHOLDER_AT[row["Block"], row["Column"]]
        assert book["Snapshot"][row["Cell"]].value == word, row
    # the issuer FIGI, the analyst and an unentered agency have an analyst cell in every case
    wanted = {
        ("Header", "Issuer FIGI"),
        ("Recommendation", "Analyst"),
        ("Corporate ratings", "Fitch"),
    }
    assert wanted <= {(r["Block"], r["Row"]) for r in pinned}, case


def test_a_placeholder_cell_is_listed_on_sources_as_analyst_with_no_handoff_text(book, sources):
    """CS-R11: the analyst cell is blank on `Sources` (kind `analyst`), even with a word."""
    holding = {
        (name, cell.coordinate)
        for name in READER_SHEETS
        for row in book[name].iter_rows()
        for cell in row
        if isinstance(cell.value, str) and cell.value in PLACEHOLDERS
    }
    listed = {(r["Sheet"], r["Cell"]): r for r in sources}
    for where in holding:
        row = listed.get(where)
        if row is None or row["Kind"] in ("label", "rule"):
            continue
        assert row["Kind"] == "analyst", (where, row["Kind"])
        assert row["Handoff text"] in (None, ""), (where, row["Handoff text"])


@pytest.mark.parametrize("name", ["Snapshot", "Model"])
def test_the_title_band_carries_the_accent_rule_under_it(book, name):
    """Styling table: the title rule is accent `1D4ED8` (solid, not the analyst's dotted)."""
    rules = [
        cell
        for row in book[name].iter_rows(min_row=1, max_row=2)
        for cell in row
        if not isinstance(cell, MergedCell)
        and cell.border.bottom is not None
        and cell.border.bottom.style not in (None, "dotted")
        and rgb6(cell.border.bottom.color) == ACCENT
    ]
    assert rules, f"{name}: no accent bottom rule in the title band"


# --- Visual review keys (rulings-D.md RD21 to RD31): red until the visual fix round ---------------
# Written from the rulings and the fixtures, never from the writer. The cases are the three
# Snapshot cases and the interim Model case (the one with LTM, PF, Base and Downside columns).

VISUAL_CASES = ("full", "no_scorecard", "tdg_cp1", "interim")
INK, QUIET, GAP_INK, TINT = "0A0A0A", "6B6B74", "52525B", "EFF6FF"
BLUE_INKS = frozenset({"1E3A8A", "1D4ED8", "1E40AF"})
MODEL_REF = re.compile(r"^=Model!\$?([A-Z]{1,3})\$?([1-9][0-9]*)$")
TEMPLATE = json.loads((cs.FIXTURES / "model_template_rows.json").read_text(encoding="utf-8"))
SECTIONS = tuple(s["section"] for s in TEMPLATE["model"]["sections"])
ROW_STYLE = {
    (s["section"], r["label"]): r["style"]
    for s in TEMPLATE["model"]["sections"]
    for r in s["rows"]
    if "label" in r
}
# RC40's row families (test_credit_snapshot_model_fix.py), copied here as the key's own reader
PERCENT_ROW = re.compile(r"YoY$|margin$| to revenue$|^FCF to debt$|^Cash tax rate$")
MULTIPLE_ROW = re.compile(r"leverage|^Interest cover|multiple$|^Total-debt Multiple$")
DAYS_ROW = re.compile(r"^(DSO|DSI|DPO)$")
BANNED_WORDS = ("could not be read", "not in handoff", "needs add-back ids", "handoff", "module")
BANNED_TABLE = re.compile(r"\btable\b")  # RD23, audit L1: a reader sheet never says `table`
PEERS = "Peers and relative value"
# RD50(b): a figure written as text in a Model figure row (a unit suffix allowed), and a Model
# column that names a year, LTM or PF (the As reported status and limitations columns hold words)
MODEL_TEXT_FIGURE = re.compile(r"^\(?-?[0-9][0-9,]*(\.[0-9]+)?\)?(%|x|m|bn|k)?$")
MODEL_PERIOD_COLUMN = re.compile(r"(^|[^0-9])(19|20)[0-9]{2}([^0-9]|$)|^(LTM|PF)\b")


def is_model_period_column(column: str) -> bool:
    return bool(MODEL_PERIOD_COLUMN.search(column)) and not column.endswith(
        ("status", "limitations")
    )


NOT_AVAILABLE = "Not available for this run."
CHART_GAP_LINE = (  # RD18
    "Chart not drawn: fewer than two periods report both net leverage and interest cover."
)
TARGET_GAP = "mirror of a Model gap"
GAP_LINE_COLUMNS = ("Text", "Bridge")  # the Column of a wholly absent block's one gap line


class Visual:
    """One built case: the saved workbook, every Sources row and the case itself."""

    def __init__(self, case: cs.Case, data: bytes):
        self.case = case
        self.book = load_workbook(io.BytesIO(data))
        self.rows = _sources_of(self.book)

    def on(self, sheet: str, **want) -> list[dict]:
        return [
            r for r in self.rows if r["Sheet"] == sheet and all(r[k] == v for k, v in want.items())
        ]


@pytest.fixture(scope="module", params=VISUAL_CASES)
def vis(request, tmp_path_factory):
    case = {**cs.CASES, **cs.MODEL_CASES}[request.param]
    built = cs.build_case(tmp_path_factory.mktemp("visual"), case)
    data = writer.workbook_bytes(snap.gather(snap.load_run(built.folder, built.stores.both())))
    return Visual(case, data)


def is_number(value) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


MEMO_SLOT_SUFFIX = " (unclassified)"  # RC10: the template's `unrealised add-back` slot row `when`
MARKER_STYLE = {
    r["issuer"]: r["style"]
    for s in TEMPLATE["model"]["sections"]
    for r in s["rows"]
    if "issuer" in r
}


def model_style(block: str, row: str) -> str | None:
    """The CS-6 style of a Model row: the template's; a YoY row is a ratio; an add-back the
    bridge classifies neither way (its label suffixed `(unclassified)`, RC10) sits in the template's
    `unrealised add-back` slot, a memo row (RD36); any other row the template does not name (a
    segment, realised add-back or facility row) is an indented plain row. The case list holds no
    unrealised add-back row, which would also be memo."""
    if block not in SECTIONS:
        return None
    if row.endswith(MEMO_SLOT_SUFFIX):
        return MARKER_STYLE["unrealised add-back"]
    return ROW_STYLE.get((block, row)) or ("ratio" if row.endswith(" YoY") else "indent")


def figure_cells(v: Visual):
    """(Sources row, cell, Model style or None) for every numeric or `=Model!` figure cell of the
    Snapshot and the Model. A Snapshot mirror takes the style of the Model row it points at."""
    model = {r["Cell"]: r for r in v.on("Model") if r["Kind"] in ("copied", "computed")}
    model_gaps = {r["Cell"] for r in v.on("Model", Kind="gap")}
    found = []
    for r in v.on("Model"):
        cell = v.book["Model"][r["Cell"]]
        if r["Kind"] in ("copied", "computed") and is_number(cell.value):
            found.append((r, cell, model_style(r["Block"], r["Row"])))
    for r in v.on("Snapshot"):
        cell = v.book["Snapshot"][r["Cell"]]
        mirror = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
        if r["Kind"] not in ("copied", "computed", "formula"):
            continue
        if mirror is None and not is_number(cell.value):
            continue
        style = None
        if mirror:
            at = mirror[1] + mirror[2]
            target = v.book["Model"][at].value
            if at in model_gaps:  # RD50(j): only a target whose Sources kind is `gap` is a gap
                style = TARGET_GAP
            elif at in model and (
                is_number(target) or (isinstance(target, str) and MODEL_TEXT_FIGURE.match(target))
            ):  # a number or a text figure (`212.0m`) takes its Model row's style
                style = model_style(model[at]["Block"], model[at]["Row"])
            else:  # RD50(j): a unit-text or label mirror (`=Model!$A$3`) is not a figure
                continue
        found.append((r, cell, style))
    return found


def is_tile_value(r: dict) -> bool:
    return r["Sheet"] == "Snapshot" and r["Block"] == "Key figures" and r["Row"] == "Value"


def test_rd21_every_figure_cell_is_ink_right_aligned_bold_only_on_a_subtotal_italic_on_a_ratio(vis):
    """RD21 (V1): on the Snapshot and the Model a numeric or `=Model!` figure cell is ink `0A0A0A`
    (or the default), never blue; right-aligned; bold iff its Model row is a subtotal and italic
    iff a ratio row (CS-6); a memo row's quiet grey stays (C4 key). Today they are bold dark blue
    `1E3A8A` and centred."""
    cells = figure_cells(vis)
    assert len(cells) > 20, (vis.case.name, len(cells))
    for r, cell, style in cells:
        where = (vis.case.name, r["Sheet"], r["Cell"], r["Block"], r["Row"], r["Column"])
        colour = rgb6(cell.font.color)
        assert colour not in BLUE_INKS, (where, colour)
        quiet = [QUIET] if style == "memo" and not is_tile_value(r) else []
        quiet += [GAP_INK] if style == TARGET_GAP else []  # a gap tile: RD38a
        quiet += [QUIET] if style == TARGET_GAP and not is_tile_value(r) else []
        assert colour in (None, INK, *quiet), (where, colour)
        if style == "memo" and r["Sheet"] == "Model":  # RD36, RD34b: a memo row is quiet, not ink
            assert colour == QUIET, (where, colour)
        if (r["Sheet"], r["Block"], r["Column"]) == ("Snapshot", "Scorecard", "Level"):
            # RD50(g), CS-R10: a strip level cell is centred over its label, not right
            assert cell.alignment.horizontal == "center", (where, cell.alignment.horizontal)
            continue
        assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
        if r["Block"] == PEERS:  # RD50(e): on the issuer row RD31 beats RD21 (bold, upright)
            continue
        if style not in (None, TARGET_GAP) and not is_tile_value(r):
            assert bool(cell.font.b) is (style == "subtotal"), (where, style, "bold")
            assert bool(cell.font.i) is (style == "ratio"), (where, style, "italic")


def test_rd21_a_tile_value_is_bold_14_in_ink_and_right_aligned(vis):
    """RD21, RD35a, RD38a: tile values stay bold 14 and turn from dark blue to ink; a gap tile (`–`,
    or a mirror of a Model gap) is gap ink `52525B`, still bold 14 and right."""
    tiles = [r for r in vis.on("Snapshot") if is_tile_value(r)]
    model_gaps = {r["Cell"] for r in vis.on("Model", Kind="gap")}
    assert len(tiles) >= 5, (vis.case.name, len(tiles))
    for r in tiles:
        font = vis.book["Snapshot"][r["Cell"]].font
        where = (vis.case.name, r["Cell"], r["Column"])
        assert (bool(font.b), font.sz) == (True, 14), where
        value = vis.book["Snapshot"][r["Cell"]].value
        mirror = MODEL_REF.match(value) if isinstance(value, str) else None
        # RD38a: a tile whose `=Model!` target is a Model gap (a Sources `gap` row) is a gap tile
        gap = (
            r["Kind"] == "gap"
            or value == "–"
            or (mirror is not None and mirror[1] + mirror[2] in model_gaps)
        )
        # RD35a: a gap tile (`–`) is gap ink, bold 14, right-aligned (RD22: a gap reads as a gap)
        assert rgb6(font.color) in ((GAP_INK,) if gap else (None, INK)), (where, rgb6(font.color))
        assert vis.book["Snapshot"][r["Cell"]].alignment.horizontal == "right", where


def is_figure(cell) -> bool:
    """A figure cell for RD22's figure-column test (RD35c): a number, a `=Model!` mirror, or a
    formula the sheet formats as a number (a Snapshot formula of a figure row)."""
    value = cell.value
    if is_number(value):
        return True
    if isinstance(value, str) and value.startswith("="):
        return bool(MODEL_REF.match(value)) or cell.number_format not in ("General", "@")
    return False


def issuer_rows(v: Visual) -> list[str]:
    """The issuer's instrument rows of Peers and relative value: every row but the Index row and
    the named peers."""
    names = {r["Row"] for r in v.on("Snapshot", Block=PEERS, Column="Row label")}
    return sorted(names - {"Index"} - {f"Peer {n}" for n in range(1, 10)})


def issuer_grid(v: Visual, instrument: str) -> list[tuple]:
    """(top-left cell, set of its Sources kinds) for every grid cell across the issuer row's span,
    from column A to the end of the last header's merge (RD50(j) M4: the row's Sources rows alone
    hold its label and analyst cells, so a blank cell was never walked)."""
    sheet = v.book["Snapshot"]
    (label,) = v.on("Snapshot", Block=PEERS, Row=instrument, Column="Row label")
    row = sheet[label["Cell"]].row
    heads = v.on("Snapshot", Block=PEERS, Row="(header)")
    head_ends = []
    for h in heads:
        box = [m for m in sheet.merged_cells.ranges if h["Cell"] in m]
        head_ends.append(box[0].max_col if box else sheet[h["Cell"]].column)
    kinds: dict[str, set] = {}
    for r in v.on("Snapshot"):
        kinds.setdefault(r["Cell"], set()).add(r["Kind"])
    cells = []
    for column in range(1, max(head_ends) + 1):
        cell = sheet.cell(row=row, column=column)
        if not isinstance(cell, MergedCell):
            cells.append((cell, kinds.get(cell.coordinate, set())))
    assert cells, (v.case.name, instrument)
    return cells


def mirrors_a_model_gap(v: Visual, cell) -> bool:
    mirror = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
    return bool(mirror) and v.book["Model"][mirror[1] + mirror[2]].value == "–"


def borders(cell):
    return (cell.border.left, cell.border.right, cell.border.top, cell.border.bottom)


def assert_text_mirrors_are_left(vis: Visual) -> None:
    """RD50(j), M2: a mirror of unit text (Capital structure Currency) is a text column: left, as
    the copied Currency cells beside it are, and not quiet grey as a gap."""
    texts = 0
    for r in vis.on("Snapshot"):
        cell = vis.book["Snapshot"][r["Cell"]]
        mirror = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
        if mirror is None:
            continue
        target = vis.book["Model"][mirror[1] + mirror[2]].value
        if isinstance(target, str) and not MODEL_TEXT_FIGURE.match(target) and target != "–":
            assert cell.alignment.horizontal in (None, "general", "left"), (
                vis.case.name,
                cell.coordinate,
                cell.alignment.horizontal,
            )
            assert rgb6(cell.font.color) != GAP_INK, (vis.case.name, cell.coordinate)
            texts += 1
    assert texts or vis.case.name in ("interim",), vis.case.name


def test_rd22_no_cell_has_a_dashed_border_and_a_gap_is_a_quiet_dash(vis):
    """RD22 (V2): on the Snapshot and the Model no cell has a dashed border (the dashed box stays
    on `Inputs` and `Matrix`); a gap in a table is `52525B`, not italic, right-aligned in a figure
    column (RD42: the block's figure columns by name) and left in a text column. Today the gap box
    is dashed and italic."""
    for name in ("Snapshot", "Model"):
        for row in vis.book[name].iter_rows():
            for cell in row:
                if isinstance(cell, MergedCell):
                    continue
                assert not [s for s in borders(cell) if s is not None and s.style == "dashed"], (
                    vis.case.name,
                    name,
                    cell.coordinate,
                )
    for name in ("Snapshot", "Model"):
        rows = vis.on(name)
        numeric = {
            (r["Block"], r["Column"])
            for r in rows
            if r["Kind"] != "gap" and is_figure(vis.book[name][r["Cell"]])
        }
        gaps = [r for r in rows if r["Kind"] == "gap" and r["Column"] not in GAP_LINE_COLUMNS]
        for r in gaps:
            cell = vis.book[name][r["Cell"]]
            where = (vis.case.name, name, r["Cell"], r["Block"], r["Row"], r["Column"])
            assert rgb6(cell.font.color) == GAP_INK, where
            assert not cell.font.i, (where, "italic")
            if r["Block"] == "Key figures":  # the RD21 tile test owns tile alignment (RD35a, RD37)
                continue
            if (
                (r["Block"], r["Column"]) in numeric
                or r["Column"] in FIGURE_COLUMNS.get(r["Block"], ())
                or (name == "Model" and is_model_period_column(r["Column"]))
            ):  # RD42, RD47d, RD50(b): a figure column is the block's own, by name; a Model gap in
                # a period column (a year, LTM, PF, Base, Downside) is right too
                assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
            else:
                assert cell.alignment.horizontal in (None, "general", "left"), where
    for r, cell, style in figure_cells(vis):  # RD35c: a mirror of a Model gap reads as a gap
        mirror = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
        if style == TARGET_GAP and vis.book["Model"][mirror[1] + mirror[2]].value == "–":
            where = (vis.case.name, r["Cell"], r["Block"], r["Row"], r["Column"])
            assert not cell.font.i, (where, "italic")
            if r["Block"] != "Key figures":  # tiles: RD21 tile test (RD37)
                assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
    assert_text_mirrors_are_left(vis)


def reader_text(v: Visual):
    """(sheet, cell, text) of every string on the Snapshot and the Model that is not copied
    handoff text (a copied passage is the module's own words and may hold any word)."""
    copied = {(r["Sheet"], r["Cell"]) for r in v.rows if r["Kind"] == "copied"}
    for name in ("Snapshot", "Model"):
        for row in v.book[name].iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and (name, cell.coordinate) not in copied:
                    yield name, cell.coordinate, cell.value


def test_rd23_no_reader_cell_names_the_handoff_the_module_or_an_unreadable_table(vis):
    """RD23 (V3): no Snapshot or Model cell says `could not be read`, `not in handoff`,
    `needs add-back ids`, `handoff` or `module`. Today gap cells and gap lines say all of them."""
    for name, cell, text in reader_text(vis):
        low = text.casefold()
        assert not [w for w in BANNED_WORDS if w in low], (vis.case.name, name, cell, text)
        assert not BANNED_TABLE.search(low), (vis.case.name, name, cell, text)  # audit L1


def test_rd23_a_wholly_absent_blocks_one_line_is_the_plain_sentence_except_the_charts(vis):
    """RD23, RD18: a block that is wholly absent draws one gap line, `Not available for this run.`;
    the chart block's line keeps its RD18 text. Today each line is its own sentence."""
    chart_block = json.loads((cs.FIXTURES / "expected_layout.json").read_text("utf-8"))["snapshot"][
        "chart"
    ]["gap_line_block"]
    lines = [
        r
        for name in ("Snapshot", "Model")
        for r in vis.on(name, Kind="gap")
        if r["Column"] in GAP_LINE_COLUMNS
    ]
    assert lines, vis.case.name  # audit L8: the interim case holds gap lines too
    for r in lines:
        text = vis.book[r["Sheet"]][r["Cell"]].value
        want = CHART_GAP_LINE if (r["Sheet"], r["Block"]) == ("Snapshot", chart_block) else None
        assert text == (want or NOT_AVAILABLE), (vis.case.name, r["Sheet"], r["Block"], text)


def test_rd23_a_cell_gap_shows_a_dash_and_its_reason_is_on_sources_and_in_the_comment(vis):
    """RD23, CS-R2: every cell-level gap the key changed (`gather_text` holds its reason) shows
    `–` on the face; its reason is a `Reason` row on `Sources` for the same block and row and is in
    the cell comment. Every Model gap cell has a `Reason` row on `Sources`. Today the reason is the
    face text and nothing is on the comment."""
    if vis.case.name in cs.CASES:
        entries = [
            e
            for e in cs.expected_cells(vis.case)["entries"]
            if e["sheet"] == "Snapshot" and "gather_text" in e and e["row"] != "Gap"
        ]
        for e in entries:
            cells = vis.on(
                "Snapshot", Block=e["block"], Row=e["row"], Column=e["column"], Kind="gap"
            )
            if not cells:  # gathered and kept on the Model, not drawn on the Snapshot (CS-R15)
                continue
            where = (vis.case.name, e["block"], e["row"], e["column"])
            cell = vis.book["Snapshot"][cells[0]["Cell"]]
            assert cell.value == "–", (where, cell.value)
            reasons = [
                r
                for r in vis.on("Sources", Block=e["block"], Row=e["row"], Column="Reason")
                if r["Handoff text"] == e["gather_text"]
            ]
            assert reasons, (where, e["gather_text"])
            assert cell.comment and e["gather_text"] in cell.comment.text, where
    reasons = {(r["Block"], r["Row"]) for r in vis.on("Sources", Column="Reason")}
    for r in vis.on("Model", Kind="gap"):
        if r["Column"] not in GAP_LINE_COLUMNS and r["Row"] != "Gap":
            assert (r["Block"], r["Row"]) in reasons, (vis.case.name, r["Block"], r["Row"])


def test_rd24_the_unit_cells_are_quiet_regular_and_on_one_line(vis):
    """RD24, RD50(f): the capital-structure Currency cells and the bridge's Reporting unit cells are
    `6B6B74`, regular and wrap onto their merged standard rows; they are never shrunk to fit (RD39:
    a unit text that needs two lines wraps; shrinking runs it below the type scale)."""
    seen = 0
    for block, column in (("Capital structure", "Currency"), ("EBITDA bridge", "Reporting unit")):
        for r in vis.on("Snapshot", Block=block, Column=column):
            if r["Kind"] == "gap" or r["Row"] in ("(header)", "(title)"):  # a gap: RD22's ink
                continue
            cell = vis.book["Snapshot"][r["Cell"]]
            where = (vis.case.name, block, r["Row"], r["Cell"])
            assert rgb6(cell.font.color) == QUIET, (where, rgb6(cell.font.color))
            assert not cell.font.b, where
            assert not cell.alignment.shrink_to_fit, where
            assert cell.alignment.wrap_text is True, where
            seen += 1
    assert seen or vis.case.name == "interim", vis.case.name


def test_rd27_the_recommendation_value_cells_have_the_selected_tint(vis):
    """RD27 (V6): each recommendation value cell has the solid fill `EFF6FF` (Styling table:
    recommendation tiles). Today they have no fill."""
    cells = vis.on("Snapshot", Block="Recommendation", Column="Recommendation", Kind="formula")
    assert cells or vis.case.name != "full", vis.case.name
    for r in cells:
        fill = vis.book["Snapshot"][r["Cell"]].fill
        assert (fill.fill_type, rgb6(fill.fgColor)) == ("solid", TINT), (vis.case.name, r["Cell"])


def decimals(number_format: str) -> int:
    found = re.search(r"0\.(0+)", number_format.split(";")[0])
    return len(found[1]) if found else 0


def assert_as_reported_formats(vis: Visual) -> None:
    """RD50(a), RD51(e), RD28, RD43 (M1, H2, V3): on the Model's As reported rows a period row
    (columns naming a year, LTM, PF, Base or Downside) has one format across its numeric cells; a
    ratio row (a label naming a multiple of EBITDA or of cash interest, or a row whose written
    cells carry `x`) has `0.00"x"`; every other numeric cell takes thousands grouping at its own
    decimals (the number rule's, from the handoff text), a debt-table cell too; a percent cell is
    exempt from the separator."""
    by_row: dict[str, list] = {}
    for r in vis.on("Model", Block="As reported"):
        if r["Kind"] in ("copied", "computed"):
            by_row.setdefault(r["Row"], []).append((r, vis.book["Model"][r["Cell"]]))
    checked = 0
    for label, shown in by_row.items():
        written_x = any(isinstance(c.value, str) and c.value.endswith("x") for _, c in shown)
        ratio = written_x or bool(RATIO_LABEL.search(label))
        periods: dict[str, list[str]] = {}
        for r, cell in shown:
            if not is_number(cell.value):
                continue
            where = (vis.case.name, label, r["Column"], r["Cell"], cell.number_format)
            if is_model_period_column(r["Column"]):
                periods.setdefault(cell.number_format, []).append(r["Column"])
            if ratio:
                assert cell.number_format == '0.00"x"', where
            elif "%" not in cell.number_format:
                assert "#,##0" in cell.number_format, where
                figure = snap.figure(r["Handoff text"] or "")
                if figure is not None:  # the number rule's decimals stay
                    assert decimals(cell.number_format) == decimals(figure.number_format), where
            checked += 1
        assert len(periods) <= 1, (vis.case.name, label, periods)
    assert checked, vis.case.name


def test_rd28_a_model_row_has_one_number_format_money_with_a_separator_multiples_with_x(vis):
    """RD28 (V7): every numeric cell of a Model row carries the row's one format, written or
    computed, in every period column (LTM, PF, Base and Downside included); a money row has the
    thousands separator `#,##0`, a multiple row the `x`, a percent row the `%`. Today the format
    follows the cell's origin and the periods disagree."""
    rows: dict[tuple[str, str], dict[str, list[str]]] = {}
    for r in vis.on("Model"):
        cell = vis.book["Model"][r["Cell"]]
        if r["Kind"] in ("copied", "computed") and is_number(cell.value) and r["Block"] in SECTIONS:
            rows.setdefault((r["Block"], r["Row"]), {}).setdefault(cell.number_format, []).append(
                r["Column"]
            )
    assert rows
    for (block, row), formats in rows.items():
        where = (vis.case.name, block, row, formats)
        assert len(formats) == 1, where
        (shown,) = formats
        if block == "Credit metrics" and MULTIPLE_ROW.search(row):
            assert "x" in shown, where
        elif PERCENT_ROW.search(row):
            assert "%" in shown, where
        elif (block in SECTIONS[:3] or row.startswith("LTM ")) and not DAYS_ROW.search(row):
            assert "#,##0" in shown, where
    assert_as_reported_formats(vis)
    for r in vis.on("Snapshot"):
        cell = vis.book["Snapshot"][r["Cell"]]
        mirror = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
        if mirror:
            target = vis.book["Model"][mirror[1] + mirror[2]]
            assert cell.number_format == target.number_format, (
                vis.case.name,
                cell.coordinate,
                cell.number_format,
                target.number_format,
            )


def test_rd31_v10_the_issuers_instrument_rows_in_peers_are_bold_ink_and_tinted(vis):
    """RD31 V10, RD50(e), RD50(j) M4, L6: every grid cell across the issuer's instrument rows in
    Peers and relative value but an analyst cell is bold, upright, tinted `EFF6FF` and in ink, or in
    gap ink where it is a `–` or a mirror of a Model gap; on this row RD31 beats RD21 (a mirrored
    figure is bold although its Model row is a ratio row). Analyst cells keep their own look
    (CS-2, RD22)."""
    instruments = issuer_rows(vis)
    assert instruments or vis.case.name != "full", vis.case.name
    for instrument in instruments:
        for cell, kinds in issuer_grid(vis, instrument):
            if "analyst" in kinds:
                continue
            where = (vis.case.name, instrument, cell.coordinate, kinds)
            gap = "gap" in kinds or cell.value == "–" or mirrors_a_model_gap(vis, cell)
            assert cell.font.b or "gap" in kinds, where  # a gap dash keeps the gap look (RD22)
            assert not cell.font.i, (where, "upright")
            allowed = (GAP_INK,) if gap else (None, INK)
            assert rgb6(cell.font.color) in allowed, (where, rgb6(cell.font.color))
            assert (cell.fill.fill_type, rgb6(cell.fill.fgColor)) == ("solid", TINT), where


# --- Visual review 2 keys (rulings-D.md RD40 to RD46): red until the visual fix round 2 -----------

GAP_MARKER = re.compile(
    r"^(Not supplied|Not applicable|Not calculable)|^(–|n\.a\.)$|source dash", re.IGNORECASE
)  # RD50(i): case-insensitive, delivery writes `not applicable` in lower case
# RD42: a block's figure columns by name, from `expected_layout.json` (the Capital structure
# headers and `peers_columns`: every column but the names, FIGI, ratings and the text verdict)
FIGURE_COLUMNS = {
    "Capital structure": {"Principal", "Spread (bps)", "% EV", "Structuring multiple", "Multiple"}
    | {"Bid", "Ask"},
    "Peers and relative value": {"Margin", "Mid", "1M change", "YTD change", "3Y DM"}
    | {"Net leverage", "EBITDA margin"},
}
TEXT_FIGURE = re.compile(r"^\(?-?[0-9][0-9,]*(\.[0-9]+)?\)?(%|x)?$")
# RD50(c): every label naming a multiple of EBITDA or of cash interest is a ratio row, a trailing
# bracket included: `Total leverage (debt / EBITDA)`
RATIO_LABEL = re.compile(
    r"/ (adjusted )?EBITDA\)?$|/ cash interest\)?$|interest cover", re.IGNORECASE
)


def handoff_cells(case: cs.Case, module: str, line: int) -> list[str]:
    raw = cs.physical_lines(case.handoffs[module].read_text(encoding="utf-8"))[line - 1]
    return cs.pipe_cells(raw) if raw.lstrip().startswith("|") else [raw]


def test_rd40_a_module_written_gap_marker_is_a_dash_with_the_text_in_the_comment(vis):
    """RD40 (M1): a copied cell whose handoff text is a gap marker (`Not supplied`, `Not
    applicable`, `Not calculable`, `–`, `n.a.`, `source dash`) shows `–` in gap ink, not italic;
    its comment holds the module's text exactly; its Sources row stays kind copied with the
    handoff's own text. Today the marker text is the face (Capital structure Outstanding, Spread;
    Model Debt instruments and As reported)."""
    seen = 0
    for name in ("Snapshot", "Model"):
        for r in [*vis.on(name, Kind="copied"), *vis.on(name, Kind="computed")]:
            text = r["Handoff text"]
            if not (isinstance(text, str) and GAP_MARKER.search(text)):
                continue
            if r["Kind"] == "copied":
                if r["Module"] not in vis.case.handoffs or r["Line"] is None:
                    continue
                assert text in handoff_cells(vis.case, r["Module"], int(r["Line"])), r
            # RD51(a): a delivery-written marker (kind computed, e.g. `not applicable`) is a dash
            # in gap look with its text in the comment, like a module-written one
            cell = vis.book[name][r["Cell"]]
            where = (vis.case.name, name, r["Cell"], r["Block"], r["Row"], r["Column"])
            assert cell.value == "–", (where, cell.value)
            assert rgb6(cell.font.color) == GAP_INK and not cell.font.i, where
            assert cell.comment is not None and text in cell.comment.text, where
            if (name == "Model" and is_model_period_column(r["Column"])) or r[
                "Column"
            ] in FIGURE_COLUMNS.get(r["Block"], ()):  # RD50(b), RD42: a marker in a figure column
                assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
            seen += 1
    assert seen, vis.case.name  # audit L8: the interim case holds six markers


def test_rd42_a_gap_in_a_blocks_figure_column_is_right_aligned(vis):
    """RD42 (M3): a gap `–` in a column the block defines as a figure column (by name) is
    right-aligned whether or not the run holds a number there: Capital structure Structuring
    multiple and Multiple, Peers Net leverage and EBITDA margin. Tiles keep RD37's exemption."""
    seen = 0
    for block, columns in FIGURE_COLUMNS.items():
        for r in vis.on("Snapshot", Block=block):
            cell = vis.book["Snapshot"][r["Cell"]]
            if r["Column"] in columns and r["Row"] != "(header)" and cell.value == "–":
                where = (vis.case.name, block, r["Row"], r["Column"], r["Cell"])
                assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
                seen += 1
    assert seen or vis.case.name == "interim", vis.case.name


def test_rd43_every_as_reported_figure_is_right_aligned_ink_and_a_multiple_row_has_the_x(vis):
    """RD43 (M4), RD21, RD28: on the Model's As reported rows every figure cell, a number or a
    figure written as text (`(40.0)`, `11.9%`, `3.73x`), is right-aligned in ink; a numeric cell in
    a row whose written cells carry `x`, or whose label is a multiple, has a format with `x`.
    Today written text figures are left and a written multiple has no `x`."""
    rows = {}
    for r in vis.on("Model", Block="As reported"):
        if r["Kind"] in ("copied", "computed") and r["Column"] not in ("Type", "Unit", "Security"):
            rows.setdefault(r["Row"], []).append(r)
    assert rows, vis.case.name
    for label, cells in rows.items():
        shown = [(r, vis.book["Model"][r["Cell"]]) for r in cells]
        written_x = any(isinstance(c.value, str) and c.value.endswith("x") for _, c in shown)
        for r, cell in shown:
            value = cell.value
            figure = is_number(value) or (isinstance(value, str) and TEXT_FIGURE.match(value))
            if not figure:
                continue
            where = (vis.case.name, label, r["Column"], r["Cell"], value)
            assert cell.alignment.horizontal == "right", (where, cell.alignment.horizontal)
            assert rgb6(cell.font.color) in (None, INK), (where, rgb6(cell.font.color))
            if is_number(value) and (written_x or RATIO_LABEL.search(label)):
                assert cell.number_format == '0.00"x"', (where, cell.number_format)  # RD48(5), L4


def test_rd46_peers_rows_are_tinted_whole_labels_bold_and_figures_have_a_separator(vis):
    """RD46 (Lows), RD31, CS-6, RD28: every cell of the issuer's Peers row but an analyst-input
    cell is tinted `EFF6FF` (RD48: an analyst cell keeps no fill and its dotted blue underline);
    the Capital structure `Total debt` and `Enterprise value` labels are bold ink; Capital
    structure Outstanding and the EBITDA bridge Amount figures carry `#,##0`."""
    for instrument in issuer_rows(vis):
        for cell, kinds in issuer_grid(vis, instrument):  # RD50(j) M4: every grid cell of the row
            where = (vis.case.name, instrument, cell.coordinate, kinds)
            if "analyst" in kinds:  # RD48(4): an analyst-input cell keeps the analyst look
                assert cell.fill.fill_type is None, where
                assert cell.border.bottom.style == "dotted", where
                assert rgb6(cell.border.bottom.color) == ACCENT, where
                continue
            assert (cell.fill.fill_type, rgb6(cell.fill.fgColor)) == ("solid", TINT), where
    for r in vis.on("Snapshot", Block="Capital structure", Column="Row label"):
        if r["Row"] in ("Total debt", "Enterprise value"):
            cell = vis.book["Snapshot"][r["Cell"]]
            where = (vis.case.name, r["Row"], r["Cell"])
            assert cell.font.b and rgb6(cell.font.color) in (None, INK), where
    grouped_columns = (  # RD50(h): the bridge's fixed rows (Structuring, Less unrealised, Adj.)
        ("Capital structure", "Principal"),
        ("EBITDA bridge", "Amount"),
        ("EBITDA bridge", "Value"),
    )
    for block, column in grouped_columns:
        for r in vis.on("Snapshot", Block=block, Column=column):
            cell = vis.book["Snapshot"][r["Cell"]]
            if r["Row"] != "(header)" and is_figure(cell):
                where = (vis.case.name, block, r["Row"], r["Cell"], cell.number_format)
                assert "#,##0" in cell.number_format, where


def model_cell_at(v: Visual, block: str, row: str, column_letter: str) -> dict | None:
    """The Model Sources row of `row` in `block` whose cell is in `column_letter` (the period)."""
    found = [
        r
        for r in v.on("Model", Block=block, Row=row)
        if re.fullmatch(rf"{column_letter}[0-9]+", r["Cell"]) and r["Column"] != "Row label"
    ]
    return found[0] if found else None


def test_rd50e_the_issuer_peers_row_mirrors_the_models_tile_period_net_leverage_and_margin(vis):
    """RD50(e), RD51(c), V5, L6: each issuer instrument row's Net leverage cell is `=Model!` of the
    Model's `Credit metrics` `Net leverage` cell in the tile period (the column the Net leverage
    tile mirrors), its EBITDA margin cell is `=Model!` of `Income statement` `Adj. EBITDA margin`
    in that column, each even where the Model cell is a gap (RD51(c), as RD7 does for the tile);
    where the Model has no such cell the cell is `–` in gap look with its reason. Position vs
    issuer reads `This issuer`. Today these three cells are tinted blanks."""
    tile = vis.on("Snapshot", Block="Key figures", Row="Value", Column="Net leverage")
    assert len(tile) == 1, vis.case.name
    shown = vis.book["Snapshot"][tile[0]["Cell"]].value
    mirror = MODEL_REF.match(shown) if isinstance(shown, str) else None
    assert mirror is not None, (vis.case.name, shown)  # every visual case has a tile period
    instruments = issuer_rows(vis)
    letter = mirror[1]
    want = {
        "Net leverage": ("Credit metrics", "Net leverage"),
        "EBITDA margin": ("Income statement", "Adj. EBITDA margin"),
    }
    assert instruments or vis.case.name == "interim", vis.case.name
    for instrument in instruments:
        for column, (block, row) in want.items():
            found = vis.on("Snapshot", Block=PEERS, Row=instrument, Column=column)
            assert len(found) == 1, (vis.case.name, instrument, column, found)
            cell = vis.book["Snapshot"][found[0]["Cell"]]
            where = (vis.case.name, instrument, column, cell.coordinate, cell.value)
            target = model_cell_at(vis, block, row, letter)
            if target is None:  # the Model has no such cell: a gap with its reason
                assert found[0]["Kind"] == "gap" and cell.value == "–", where
                assert cell.comment is not None, where
            else:
                at = MODEL_REF.match(cell.value) if isinstance(cell.value, str) else None
                assert at is not None and at[1] + at[2] == target["Cell"], (where, target["Cell"])
                assert found[0]["Kind"] == "formula", where
                assert cell.alignment.horizontal == "right", where
                assert cell.font.b and not cell.font.i, where  # RD31 beats RD21 on this row
                assert cell.number_format == vis.book["Model"][target["Cell"]].number_format, where
                if mirrors_a_model_gap(vis, cell):
                    assert rgb6(cell.font.color) == GAP_INK, where
                else:
                    assert rgb6(cell.font.color) in (None, INK), where
        position = vis.on("Snapshot", Block=PEERS, Row=instrument, Column="Position vs issuer")
        assert len(position) == 1, (vis.case.name, instrument)
        face = vis.book["Snapshot"][position[0]["Cell"]]
        assert face.value == "This issuer", (vis.case.name, instrument, face.value)
        assert face.font.b and rgb6(face.font.color) in (None, INK), (vis.case.name, instrument)


def test_rd51b_an_absent_rating_stays_an_empty_analyst_cell_with_the_not_entered_comment(vis):
    """RD51(b), CS-R15, RD8, V4: a Corporate ratings agency the run does not supply is an analyst
    cell (analyst look, never a `–` gap) whose comment is exactly `Not entered at run start`; an
    entered rating keeps its text and has no such comment."""
    seen = 0
    for r in vis.on("Snapshot", Block="Corporate ratings", Column="Rating and outlook"):
        cell = vis.book["Snapshot"][r["Cell"]]
        where = (vis.case.name, r["Row"], r["Cell"], r["Kind"])
        assert cell.value != "–", where
        if r["Kind"] == "analyst":
            assert cell.fill.fill_type is None and cell.border.bottom.style == "dotted", where
            assert cell.comment is not None and cell.comment.text == "Not entered at run start", (
                where,
                cell.comment and cell.comment.text,
            )
            seen += 1
        else:
            assert r["Kind"] == "entered at run start", where
            assert cell.comment is None or cell.comment.text != "Not entered at run start", where
    assert seen, vis.case.name


# --- Key fix 26 (RD52, owner D199): a drawn Model row's period cells are never blank ---

ALL_MODEL_CASES = tuple(sorted({**cs.CASES, **cs.MODEL_CASES}))
MODEL_DEBT_HEAD = "Debt instruments"  # RD52 covers the period grid above its own column head


@pytest.fixture(scope="module", params=ALL_MODEL_CASES)
def any_case(request, tmp_path_factory):
    case = {**cs.CASES, **cs.MODEL_CASES}[request.param]
    built = cs.build_case(tmp_path_factory.mktemp("rd52"), case)
    data = writer.workbook_bytes(snap.gather(snap.load_run(built.folder, built.stores.both())))
    return Visual(case, data)


def test_rd52_every_period_cell_of_a_drawn_model_row_is_a_figure_or_a_commented_dash(any_case):
    """RD52 (owner D199), RD22, RD23, RD50(b): on the Model every period cell (a column the head
    row names: years, LTM, PF, interim periods, Base, Downside) of a row that draws a label holds
    a value (a number, a formula or written text) or `–` in gap look with its reason in the
    comment. A blank cell, or any other text, fails. Section heads, gap lines, the legend and the
    Debt instruments table (its own column head) are not period rows."""
    sheet = any_case.book["Model"]
    head_row = 3
    periods = [
        cell.column for cell in sheet[head_row] if cell.column > 1 and cell.value not in (None, "")
    ]
    assert periods, any_case.case.name
    not_rows = {r["Block"] for r in any_case.on("Model")} | set(SECTIONS) | {MODEL_DEBT_HEAD}
    legend_rows = {
        int(re.sub(r"[A-Z]+", "", r["Cell"]))
        for r in any_case.on("Model")
        if r["Column"] in ("Legend", "Title", *GAP_LINE_COLUMNS)
    }
    stop = next(
        (
            row
            for row in range(head_row + 1, sheet.max_row + 1)
            if sheet.cell(row, 1).value == MODEL_DEBT_HEAD
        ),
        sheet.max_row + 1,
    )
    drawn = [
        row
        for row in range(head_row + 1, stop)
        if isinstance(sheet.cell(row, 1).value, str)
        and sheet.cell(row, 1).value.strip()
        and sheet.cell(row, 1).value not in not_rows
        and sheet.cell(row, 1).value != NOT_AVAILABLE
        and row not in legend_rows
    ]
    assert drawn, any_case.case.name
    bad = []
    for row in drawn:
        label = sheet.cell(row, 1).value
        for column in periods:
            cell = sheet.cell(row, column)
            where = (any_case.case.name, cell.coordinate, label)
            value = cell.value
            if value is None or value == "":
                bad.append((*where, "blank"))
            elif value == "–":
                text = cell.comment.text if cell.comment else ""
                if not text.strip():
                    bad.append((*where, "dash without a comment"))
                if rgb6(cell.font.color) != GAP_INK or cell.font.i:
                    bad.append((*where, "dash not in gap look"))
    assert not bad, "\n".join(map(str, bad))
