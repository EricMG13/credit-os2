"""Answer key for the Credit Snapshot preview tool (PR B, task B4): `tools/credit_snapshot_preview.py`
draws a saved workbook's own cells as HTML so a reviewer can look at the look without Excel.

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
import io
import re
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

import credit_snapshot_case as cs
import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import MergedCell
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


def test_a_fill_a_dotted_border_an_italic_font_and_a_colour_survive(book, pages):
    page = pages["Snapshot"]
    filled = next(
        c.coordinate
        for row in book["Snapshot"].iter_rows()
        for c in row
        if not isinstance(c, MergedCell)
        and c.fill.fill_type == "solid"
        and c.coordinate in page.cells
    )
    colour = book["Snapshot"][filled].fill.start_color.rgb[-6:].lower()
    assert colour in page.style(filled).get(
        "background-color", page.style(filled).get("background", "")
    )
    dotted = next(
        c.coordinate
        for row in book["Snapshot"].iter_rows()
        for c in row
        if not isinstance(c, MergedCell)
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


def test_a_negative_number_shown_in_brackets_stays_negative_in_the_file(book, pages):
    seen = 0
    for name in ("Model", "Snapshot"):
        for row in book[name].iter_rows():
            for cell in row:
                bracketed = isinstance(cell.value, int | float) and cell.value < 0
                if not (
                    bracketed and "(" in cell.number_format and cell.coordinate in pages[name].cells
                ):
                    continue
                text = pages[name].cells[cell.coordinate]["text"].strip()
                assert text.startswith("(") and ")" in text and "-" not in text, (
                    name,
                    cell.coordinate,
                    text,
                )
                seen += 1
    assert seen > 0, "the sample holds no bracketed negative; the key's case changed"


def test_a_mirror_formula_shows_the_model_cells_value(book, pages):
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
            there = pages["Model"].cells[target.coordinate]["text"].strip()
            here = pages["Snapshot"].cells[cell.coordinate]["text"].strip()
            assert here == there != "", (cell.coordinate, target.coordinate)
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
    _, data, _, _ = sample
    pkg = zipfile.ZipFile(io.BytesIO(data))
    (media,) = [n for n in pkg.namelist() if n.startswith("xl/media/") and n.endswith(".png")]
    digest = hashlib.sha256(pkg.read(media)).hexdigest()
    for name in ("Snapshot", "Model"):
        anchors = []
        for part in pkg.namelist():
            if part.startswith("xl/drawings/drawing") and part.endswith(".xml"):
                root = ElementTree.fromstring(pkg.read(part))
                for anchor in root:
                    start = anchor.find(f"{XDR}from")
                    if start is not None and anchor.find(f".//{XDR}pic") is not None:
                        col = int(start.findtext(f"{XDR}col")) + 1
                        row = int(start.findtext(f"{XDR}row")) + 1
                        anchors.append((col, row))
        assert anchors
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
        assert (column_index_from_string(letters[1]), int(letters[2])) in anchors, (
            name,
            found[0][0],
            anchors,
        )
