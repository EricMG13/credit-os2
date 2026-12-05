"""Answer key for the Credit Snapshot preview tool (PR B, task B4):
`tools/credit_snapshot_preview.py` draws a saved workbook's own cells as HTML so a
reviewer can look at the look without Excel.

SYNTHETIC: the sample is the key's invented "Northbridge" run, built through `workbook_bytes`
(`tests/credit_snapshot_case.py`); the expected values are read back from the saved file with
openpyxl and `zipfile` in this test, not from the tool.

The contract these tests pin (plan section 8; the key adds only the two hooks a test needs):
- command line: `python tools/credit_snapshot_preview.py <workbook> <out-dir>` writes
  `Snapshot.html`, `Model.html` and `Inputs.html` and exits 0; an unknown number format exits
  non-zero and names the format on stderr; no HTML is written for it;
- every drawn cell is a `td` carrying `data-cell="<A1 address>"`; a merged range is one `td` with
  `colspan` and `rowspan`; the look is in the `td`'s inline `style` (CSS declarations);
- a mirror `=Model!$C$7` shows the Model cell's text; any other formula shows exactly `ƒ`;
- the logo is an `img` with a `data:image/png;base64,` source inside the `td` at its anchor cell;
- the page says "Preview of stored cells; not rendered by Excel".
"""

from __future__ import annotations

import base64
import hashlib
import html
import io
import re
import subprocess
import sys
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import credit_snapshot_case as cs
import pytest
import test_credit_snapshot_look as look
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import column_index_from_string

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer

TOOL = Path(__file__).resolve().parents[1] / "tools" / "credit_snapshot_preview.py"
PAGES = ("Snapshot", "Model", "Inputs")
BANNER = "Preview of stored cells; not rendered by Excel"
MIRROR = re.compile(r"^=Model!\$([A-Z]{1,3})\$(\d+)$")
XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"


class Page(HTMLParser):
    """The tds of one preview page: attributes, text, and any img inside; plus the whole text."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.cells: dict[str, dict] = {}
        self.full = ""
        self._open: dict | None = None
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-cell" in attrs:
            self._open = {"attrs": attrs, "text": "", "img": []}
            self.cells[attrs["data-cell"]] = self._open
        elif tag == "img" and self._open is not None:
            self._open["img"].append(attrs)

    def handle_endtag(self, tag):
        if tag == "td":
            self._open = None

    def handle_data(self, data):
        self.full += data
        if self._open is not None:
            self._open["text"] += data

    def style(self, address: str) -> dict[str, str]:
        raw = self.cells[address]["attrs"].get("style", "")
        pairs = (part.split(":", 1) for part in raw.split(";") if ":" in part)
        return {k.strip().lower(): v.strip().lower() for k, v in pairs}


def run_tool(workbook: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(TOOL), str(workbook), str(out)],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    root = tmp_path_factory.mktemp("preview")
    built = cs.build_case(root / "case", cs.CASES["full"])
    data = writer.workbook_bytes(snap.gather(snap.load_run(built.folder, built.stores.both())))
    path = root / "sample.xlsx"
    path.write_bytes(data)
    done = run_tool(path, root / "out")
    return path, data, done, root / "out"


@pytest.fixture(scope="module")
def pages(sample):
    _, _, done, out = sample
    assert done.returncode == 0, done.stderr
    return {name: Page((out / f"{name}.html").read_text(encoding="utf-8")) for name in PAGES}


@pytest.fixture(scope="module")
def book(sample):
    return load_workbook(io.BytesIO(sample[1]))


def test_the_tool_exists():
    assert TOOL.is_file(), "tools/credit_snapshot_preview.py is not written yet (B4)"


def test_it_writes_one_page_per_reader_sheet_and_says_it_is_not_excel(sample, pages):
    _, _, done, out = sample
    assert done.returncode == 0, done.stderr
    assert sorted(p.name for p in out.glob("*.html")) == [f"{n}.html" for n in sorted(PAGES)]
    for page in pages.values():
        assert BANNER in " ".join(page.full.split())


def test_a_merged_range_is_one_cell_with_colspan_and_rowspan(book, pages):
    for name in PAGES:
        merged = list(book[name].merged_cells.ranges)
        assert merged or name == "Inputs", name
        for box in merged[:40]:
            top = box.coord.split(":")[0]
            attrs = pages[name].cells[top]["attrs"]
            assert int(attrs.get("colspan", 1)) == box.max_col - box.min_col + 1, (name, box)
            assert int(attrs.get("rowspan", 1)) == box.max_row - box.min_row + 1, (name, box)
            covered = {
                f"{c.coordinate}"
                for row in book[name][box.coord]
                for c in row
                if c.coordinate != top
            }
            assert not covered & set(pages[name].cells), (name, box)


def scratch(tmp_path, build) -> tuple[Path, Page, str]:
    """A hand-built three-sheet workbook (`build` edits it), drawn by the tool: the Snapshot page
    and its whole text. Each takes well under a second."""
    wb = Workbook()
    wb.active.title = "Snapshot"
    wb.create_sheet("Model")
    wb.create_sheet("Inputs")
    build(wb)
    path = tmp_path / "scratch.xlsx"
    wb.save(path)
    done = run_tool(path, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    raw = (tmp_path / "out" / "Snapshot.html").read_text(encoding="utf-8")
    return path, Page(raw), raw


def test_a_solid_fill_on_a_hand_built_cell_is_drawn(tmp_path):
    def build(wb):
        wb["Snapshot"]["B2"] = "tint"
        wb["Snapshot"]["B2"].fill = PatternFill("solid", "F5F8FF", "F5F8FF")

    _, page, _ = scratch(tmp_path, build)
    style = page.style("B2")
    assert "f5f8ff" in style.get("background-color", style.get("background", ""))


def test_a_dotted_border_an_italic_font_and_a_colour_survive_on_real_cells(book, pages):
    page = pages["Snapshot"]
    dotted = next(
        c.coordinate
        for row in book["Snapshot"].iter_rows()
        for c in row
        if not isinstance(c, MergedCell)
        and c.border.bottom is not None
        and c.border.bottom.style == "dotted"
        and c.coordinate in page.cells
    )
    bottom = page.style(dotted).get("border-bottom", "")
    assert "dotted" in bottom and "1d4ed8" in bottom
    italic = next(
        c.coordinate
        for row in book["Snapshot"].iter_rows()
        for c in row
        if not isinstance(c, MergedCell)
        and c.font.italic
        and c.value is not None
        and c.coordinate in page.cells
    )
    assert page.style(italic).get("font-style") == "italic"
    ink = book["Snapshot"][italic].font.color.rgb[-6:].lower()
    assert ink in page.style(italic).get("color", "")


def test_a_conditional_format_is_listed_below_the_table_and_not_applied(tmp_path):
    def build(wb):
        sheet = wb["Snapshot"]
        sheet["B2"] = 5
        sheet.conditional_formatting.add(
            "B2:B4",
            FormulaRule(formula=["B2>0"], fill=PatternFill("solid", "DCFCE7", "DCFCE7")),
        )

    _, page, raw = scratch(tmp_path, build)
    below = raw[raw.rindex("</table>") :]
    below = html.unescape(below)
    assert "B2:B4" in below and "B2>0" in below and "not applied" in below
    assert "dcfce7" not in page.style("B2").get("background-color", "")


def test_a_chart_is_a_box_listing_its_series_reference_and_stored_values(tmp_path):
    def build(wb):
        sheet = wb["Model"]
        for n, value in enumerate((3, 5, 8), start=1):
            sheet.cell(row=n, column=2, value=value)
        chart = LineChart()
        chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3))
        wb["Snapshot"].add_chart(chart, "D5")

    _, _, raw = scratch(tmp_path, build)
    text = html.unescape(raw)
    hit = re.search(r"'?Model'?!\$B\$1:\$B\$3", text)
    assert hit, "the series reference is not listed"
    assert "3, 5, 8" in text
    assert text.index("</table>") < hit.start()


FORMAT = re.compile(r"(?P<comma>#,##)?0(?:\.(?P<dec>0+))?(?P<pct>%)?")


def shown(cell) -> str:
    """What Excel shows for a stored cell, worked from its number format, for the few formats the
    writer uses: `0`, `0.0` ... `0.0000`, `#,##0.0`, `0.0%`, each with an optional second section
    that wraps a negative in brackets, and General. Anything else is a failure of this key."""
    value = cell.value
    if isinstance(value, str):
        return value
    first, *rest = cell.number_format.split(";")
    exact = Decimal(str(value))
    if first == "General":
        return format(exact.normalize(), "f")
    hit = FORMAT.fullmatch(first)
    assert hit, f"{cell.coordinate}: the key does not know the format {cell.number_format!r}"
    places = len(hit["dec"] or "")
    magnitude = abs(exact) * (100 if hit["pct"] else 1)
    rounded = magnitude.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    body = f"{rounded:,f}" if hit["comma"] else f"{rounded:f}"
    body += "%" if hit["pct"] else ""
    if exact >= 0:
        return body
    return f"({body})" if rest and "(" in rest[0] else f"-{body}"


def test_the_key_formatter_is_worked_by_hand():
    """The formatter below is right on four cells worked by hand."""
    wb = Workbook()
    sheet = wb.active
    for address, value, fmt, text in (
        ("A1", -102.5, "0.0;(0.0)", "(102.5)"),
        ("A2", 1234.5, "#,##0.0;(#,##0.0)", "1,234.5"),
        ("A3", 0.125, "0.0%", "12.5%"),
        ("A4", -0.005, "0.00;(0.00)", "(0.01)"),
    ):
        sheet[address] = value
        sheet[address].number_format = fmt
        assert shown(sheet[address]) == text, address


def test_a_negative_number_shown_in_brackets_is_the_stored_number_in_brackets(book, pages):
    """The stored number stays negative; its digits are its magnitude per its own format."""
    seen = 0
    for name in ("Model", "Snapshot"):
        for row in book[name].iter_rows():
            for cell in row:
                negative = isinstance(cell.value, int | float) and cell.value < 0
                if not (negative and "(" in cell.number_format):
                    continue
                if cell.coordinate not in pages[name].cells:
                    continue
                text = pages[name].cells[cell.coordinate]["text"].strip()
                assert text == shown(cell), (name, cell.coordinate, text, cell.value)
                assert text.startswith("(") and text.endswith(")")
                seen += 1
    assert seen > 0, "the sample holds no bracketed negative; the key's case changed"


def test_the_stored_minus_102_5_in_grouped_brackets_shows_102_5_in_brackets(book, pages):
    """By hand: -102.5 under `#,##0.0;(#,##0.0)` is `(102.5)`."""
    cells = [
        cell
        for name in ("Model",)
        for row in book[name].iter_rows()
        for cell in row
        if cell.value == -102.5 and cell.number_format == "#,##0.0;(#,##0.0)"
    ]
    assert cells, "the sample holds no -102.5 in that format; the key's case changed"
    for cell in cells:
        assert pages["Model"].cells[cell.coordinate]["text"].strip() == "(102.5)"


def test_a_mirror_formula_shows_the_model_cells_stored_value(book, pages):
    """The text equals the Model cell's stored value formatted by that cell's own format, read
    through openpyxl, not the Model page's drawing."""
    checked = 0
    for row in book["Snapshot"].iter_rows():
        for cell in row:
            hit = MIRROR.match(cell.value) if isinstance(cell.value, str) else None
            if hit is None:
                continue
            target = book["Model"][f"{hit[1]}{hit[2]}"]
            if target.value is None or (
                isinstance(target.value, str) and target.value.startswith("=")
            ):
                continue
            here = pages["Snapshot"].cells[cell.coordinate]["text"].strip()
            assert here == shown(target), (cell.coordinate, target.coordinate, target.value)
            checked += 1
    assert checked > 5


def test_any_other_formula_shows_the_marker_and_never_a_guessed_value(book, pages):
    checked = 0
    for name in PAGES:
        for row in book[name].iter_rows():
            for cell in row:
                if not (isinstance(cell.value, str) and cell.value.startswith("=")):
                    continue
                if MIRROR.match(cell.value) or cell.coordinate not in pages[name].cells:
                    continue
                assert pages[name].cells[cell.coordinate]["text"].strip() == "ƒ", (
                    name,
                    cell.coordinate,
                    cell.value,
                )
                checked += 1
    assert checked > 5


def test_an_unknown_number_format_raises_and_writes_nothing(tmp_path):
    odd = '[>=1000]0.0,"k";[<=-1000]-0.0,"k";0.00@@'
    wb = Workbook()
    wb.active.title = "Snapshot"
    wb.create_sheet("Model")
    wb.create_sheet("Inputs")
    wb["Snapshot"]["A1"] = 1234.5
    wb["Snapshot"]["A1"].number_format = odd
    path = tmp_path / "odd.xlsx"
    wb.save(path)
    done = run_tool(path, tmp_path / "out")
    assert done.returncode != 0
    assert odd in done.stderr
    assert not list((tmp_path / "out").glob("*.html"))


def test_the_logo_is_taken_from_the_package_and_placed_at_its_anchor(sample, pages):
    """Each page's logo is its own sheet's drawing's picture (one media part per drawing), at the
    cell its own drawing anchors it to."""
    _, data, _, _ = sample
    pkg = zipfile.ZipFile(io.BytesIO(data))
    drawn = look.drawings_with_images(pkg)
    for name in ("Snapshot", "Model"):
        assert len(drawn[name]) == 1, f"{name}: drawings with an image: {drawn[name]}"
        drawing, media = drawn[name][0]
        digest = hashlib.sha256(pkg.read(media)).hexdigest()
        anchors = []
        root = ElementTree.fromstring(pkg.read(drawing))
        for anchor in root:
            start = anchor.find(f"{XDR}from")
            if start is not None and anchor.find(f".//{XDR}pic") is not None:
                anchors.append(
                    (int(start.findtext(f"{XDR}col")) + 1, int(start.findtext(f"{XDR}row")) + 1)
                )
        assert len(anchors) == 1, f"{name}: picture anchors in {drawing}: {anchors}"
        found = []
        for cell in pages[name].cells.values():
            for img in cell["img"]:
                source = img.get("src", "")
                assert source.startswith("data:image/png;base64,"), name
                found.append(
                    (
                        cell["attrs"]["data-cell"],
                        hashlib.sha256(base64.b64decode(source.split(",", 1)[1])).hexdigest(),
                    )
                )
        assert len(found) == 1, (name, found)
        assert found[0][1] == digest
        letters = re.match(r"([A-Z]+)(\d+)", found[0][0])
        assert (column_index_from_string(letters[1]), int(letters[2])) == anchors[0], (
            name,
            found[0][0],
            anchors,
        )


def css_pixels(img: dict, name: str) -> float:
    """The width or height an `img` is drawn at: its attribute or its inline style, in px."""
    parts = (part.split(":", 1) for part in img.get("style", "").split(";") if ":" in part)
    style = {k.strip().lower(): v.strip().lower() for k, v in parts}
    raw = img.get(name) or style.get(name)
    assert raw, f"the logo img has no {name}"
    return float(raw.removesuffix("px"))


@pytest.mark.parametrize("name", ["Snapshot", "Model"])
def test_the_logo_is_drawn_at_its_drawings_extent(sample, pages, name):
    """Plan section 8: the logo is drawn as stored, at the drawing's `xdr:ext` (139 by 21 points,
    1765300 by 266700 EMU), which is EMU / 9525 CSS pixels, not at the PNG's own 463 by 69."""
    _, data, _, _ = sample
    pkg = zipfile.ZipFile(io.BytesIO(data))
    drawn = look.drawings_with_images(pkg)[name]
    assert len(drawn) == 1, f"{name}: drawings with an image: {drawn}"
    root = ElementTree.fromstring(pkg.read(drawn[0][0]))
    (extent,) = [e for e in root.iter(f"{XDR}ext") if e.get("cx") and e.get("cy")][:1]
    want = (int(extent.get("cx")) / 9525, int(extent.get("cy")) / 9525)
    imgs = [img for cell in pages[name].cells.values() for img in cell["img"]]
    assert len(imgs) == 1, (name, len(imgs))
    got = (css_pixels(imgs[0], "width"), css_pixels(imgs[0], "height"))
    assert abs(got[0] - want[0]) <= 1 and abs(got[1] - want[1]) <= 1, (name, got, want)


def test_a_mirror_of_an_empty_model_cell_shows_zero_in_the_mirrors_own_format(tmp_path):
    """Excel shows `=Model!$C$9` over an empty C9 as 0, formatted by the mirroring cell: by hand,
    `0.0` gives `0.0`, `0.0%` gives `0.0%`, and General gives `0`."""
    wb = Workbook()
    wb.active.title = "Snapshot"
    wb.create_sheet("Model")
    wb.create_sheet("Inputs")
    for address, fmt, text in (
        ("A1", "0.0", "0.0"),
        ("A2", "0.0%", "0.0%"),
        ("A3", "General", "0"),
    ):
        wb["Snapshot"][address] = "=Model!$C$9"
        wb["Snapshot"][address].number_format = fmt
    path = tmp_path / "empty.xlsx"
    wb.save(path)
    done = run_tool(path, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    page = Page((tmp_path / "out" / "Snapshot.html").read_text(encoding="utf-8"))
    assert [page.cells[a]["text"].strip() for a in ("A1", "A2", "A3")] == ["0.0", "0.0%", "0"]


@pytest.mark.parametrize("name", ["Snapshot", "Model"])
def test_the_logo_is_left_and_top_aligned_in_its_anchor_cell(pages, name):
    """Excel draws a oneCellAnchor picture from the anchor cell's top-left corner, so the cell
    holding the img is not centred even when the stored cell is."""
    holders = [c["attrs"]["data-cell"] for c in pages[name].cells.values() if c["img"]]
    assert len(holders) == 1, (name, holders)
    style = pages[name].style(holders[0])
    assert style.get("text-align", "left") == "left", (name, style)
    assert style.get("vertical-align") == "top", (name, style)


def test_preview_sanitizes_font_keeps_literal_eq_strings_and_reads_union_chart_refs(tmp_path):
    """Causal tests for preview CSS injection, literal `=` text cells, and union chart refs."""
    from tools import credit_snapshot_preview as preview

    wb = Workbook()
    ws = wb.active
    ws.title = "Snapshot"
    ws["A1"] = "styled"
    ws["A1"].font = Font(name="Arial; background-image: url(https://evil.example/x)")
    ws["A2"] = "=Model!$C$7"
    ws["A2"].data_type = "s"
    ws["A3"] = "=SUM(A1)"
    ws["A3"].data_type = "s"
    model = wb.create_sheet("Model")
    model["C7"] = 999
    model["B10"] = 10
    model["D10"] = 20
    wb.create_sheet("Inputs")["A1"] = "I"
    path = tmp_path / "safe.xlsx"
    wb.save(path)

    rendered = preview.render(path)["Snapshot"]
    assert "background-image" not in rendered
    assert "font-family: Arial, sans-serif" in rendered
    page = Page(rendered)
    assert page.cells["A2"]["text"] == "=Model!$C$7"
    assert page.cells["A3"]["text"] == "=SUM(A1)"
    book = load_workbook(path, data_only=True)
    assert preview.reference_values(book, "(Model!$B$10,Model!$D$10)") == ["10", "20"]


def test_preview_rejects_entity_expansion_oversized_zip_sparse_grid_and_symlinks(tmp_path):
    """Causal tests for XML entity defense, ZIP member/sparse grid caps, and symlink refusal."""
    from tools import credit_snapshot_preview as preview

    wb = Workbook()
    ws = wb.active
    ws.title = "Snapshot"
    ws["A1"] = "Hello"
    wb.create_sheet("Model")["A1"] = "M"
    wb.create_sheet("Inputs")["A1"] = "I"

    sparse = tmp_path / "sparse.xlsx"
    wb.save(sparse)
    with zipfile.ZipFile(sparse, "r") as zin:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "xl/worksheets/sheet1.xml":
                    ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                    data = data.replace(
                        b"<worksheet ",
                        f'<worksheet xmlns:r="{ns}" '.encode(),
                    ).replace(b"</worksheet>", b'<drawing r:id="rId1"/></worksheet>')
                zout.writestr(item, data)
            rels_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
            draw_type = (
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing"
            )
            zout.writestr(
                "xl/worksheets/_rels/sheet1.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                f'<Relationships xmlns="{rels_ns}">'
                f'<Relationship Id="rId1" Type="{draw_type}" '
                'Target="../drawings/drawing1.xml"/></Relationships>',
            )
            zout.writestr(
                "xl/drawings/drawing1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<!DOCTYPE wsDr [<!ENTITY a "A">]>'
                '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"/>',
            )
    entity_path = tmp_path / "entity.xlsx"
    entity_path.write_bytes(buf.getvalue())
    with pytest.raises(preview.PreviewError, match="unsafe or unreadable XML"):
        preview.render(entity_path)

    bomb = tmp_path / "bomb.xlsx"
    with (
        zipfile.ZipFile(sparse, "r") as zin,
        zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zout,
    ):
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        zout.writestr("xl/media/huge.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * (6 * 1024 * 1024))
    with pytest.raises(preview.PreviewError, match="exceeds"):
        preview.render(bomb)

    ws.cell(row=400, column=400, value="end")
    huge_grid = tmp_path / "grid.xlsx"
    wb.save(huge_grid)
    with pytest.raises(preview.PreviewError, match="cell limit"):
        preview.render(huge_grid)

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    real = tmp_path / "real.txt"
    real.write_text("keep", encoding="utf-8")
    (out_dir / "Snapshot.html").symlink_to(real)
    assert preview.main([str(sparse), str(out_dir)]) == 2
    assert real.read_text(encoding="utf-8") == "keep"
