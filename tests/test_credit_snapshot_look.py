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
