"""Draw a saved Credit Snapshot workbook's own cells as HTML, one page per sheet.

    uv run python tools/credit_snapshot_preview.py <workbook> <out-dir>

Writes `Snapshot.html`, `Model.html` and `Inputs.html`. The pages show the stored cells (column
widths, row heights, merged ranges, fonts, fills, borders, alignment, number formats); they are
not what Excel renders. A `=Model!$C$7` mirror shows that Model cell's stored value; any other
formula shows `ƒ` (openpyxl does not evaluate, and a guessed value would mislead). The logo is
taken from the package at its drawing anchor; a chart is a labelled box listing its series
references and the stored values they resolve to; conditional formats are listed, not applied.
A number format the tool does not know raises, naming it, and nothing is written.

Approach after Apkawa/xlsx2html (MIT): walk the sheet's rows, emit a `td` per cell with inline
fill, font and border, `rowspan`/`colspan` from the merged ranges, widths from the column
dimensions. Written here in stdlib and openpyxl only; no code is copied.
"""

from __future__ import annotations

import argparse
import base64
import html
import importlib
import posixpath
import re
import sys
import zipfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

ElementTree = importlib.import_module("defusedxml.ElementTree")
DefusedXmlException = importlib.import_module("defusedxml.common").DefusedXmlException

# openpyxl ships no type information and the repository allows no stub dependency, so the
# worksheet, cell and workbook objects are `Any`, as in `credit_snapshot_workbook.py`.
load_workbook = importlib.import_module("openpyxl").load_workbook
MergedCell = importlib.import_module("openpyxl.cell.cell").MergedCell
get_column_letter = importlib.import_module("openpyxl.utils").get_column_letter
Worksheet = Any

PAGES = ("Snapshot", "Model", "Inputs")
BANNER = "Preview of stored cells; not rendered by Excel"
MARKER = "ƒ"
MIRROR = re.compile(r"^=Model!\$([A-Z]{1,3})\$(\d+)$")
SECTION = re.compile(
    r"(?P<pre>(?:\"[^\"]*\"|\\.|[()\-+$ ])*)"
    r"(?P<comma>#,##)?0(?:\.(?P<dec>0+))?(?P<pct>%)?"
    r"(?P<suf>(?:\"[^\"]*\"|\\.|[()\-+$ ])*)"
)
LITERAL = re.compile(r"\"([^\"]*)\"|\\(.)|(.)")
NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pkg": "http://schemas.openxmlformats.org/package/2006/relationships",
    "xdr": "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}
RID = f"{{{NS['rel']}}}id"
EMBED = f"{{{NS['rel']}}}embed"
EMU_PER_PX = 9525
BORDER_CSS = {
    "thin": "1px solid",
    "hair": "1px solid",
    "medium": "2px solid",
    "thick": "3px solid",
    "dotted": "1px dotted",
    "dashed": "1px dashed",
    "mediumDashed": "2px dashed",
    "double": "3px double",
}
HORIZONTAL = {"left": "left", "center": "center", "right": "right", "justify": "justify"}
VERTICAL = {"top": "top", "center": "middle", "bottom": "bottom"}
MAX_ZIP_MEMBER_BYTES = 5 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 20 * 1024 * 1024
MAX_GRID_CELLS = 50_000
SAFE_FONT = re.compile(r"[A-Za-z0-9 _-]+")


class PreviewError(ValueError):
    """A stored thing the preview cannot draw faithfully; the message names it."""


# --- number formats -------------------------------------------------------------------------


def _literal(text: str, format_code: str) -> str:
    """The text a format's literal run stands for (quoted text, escaped character, brackets)."""
    return "".join(a or b or c for a, b, c in LITERAL.findall(text)) if text else ""


def _section(code: str, format_code: str) -> re.Match[str]:
    hit = SECTION.fullmatch(code)
    if hit is None:
        raise PreviewError(f"unknown number format {format_code!r}")
    return hit


def _digits(magnitude: Decimal, hit: re.Match[str]) -> str:
    places = len(hit["dec"] or "")
    scaled = magnitude * 100 if hit["pct"] else magnitude
    rounded = scaled.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    body = f"{rounded:,f}" if hit["comma"] else f"{rounded:f}"
    return body + ("%" if hit["pct"] else "")


def check_format(format_code: str) -> None:
    """Raise `PreviewError` naming the format unless every section of it is one the tool draws."""
    if format_code == "General":
        return
    sections = format_code.split(";")
    if len(sections) > 3:
        raise PreviewError(f"unknown number format {format_code!r}")
    for code in sections:
        _section(code, format_code)


def show_number(value: float, format_code: str) -> str:
    """A stored number as its own number format draws it."""
    exact = Decimal(str(value))
    if format_code == "General":
        return format(exact.normalize(), "f")
    check_format(format_code)
    sections = format_code.split(";")
    if exact < 0 and len(sections) > 1:
        code, plain_sign = sections[1], False
    elif exact == 0 and len(sections) > 2:
        code, plain_sign = sections[2], False
    else:
        code, plain_sign = sections[0], exact < 0
    hit = _section(code, format_code)
    sign = "-" if plain_sign else ""
    return (
        sign
        + _literal(hit["pre"], format_code)
        + _digits(abs(exact), hit)
        + _literal(hit["suf"], format_code)
    )


def show_value(value: object, format_code: str, address: str) -> str:
    """A stored, non-formula value as text."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float):
        return show_number(value, format_code)
    if isinstance(value, str):
        return value
    raise PreviewError(f"{address}: a {type(value).__name__} value is not drawn by the preview")


# --- package parts --------------------------------------------------------------------------


def _check_zip_budget(pkg: zipfile.ZipFile) -> None:
    total = 0
    for info in pkg.infolist():
        if info.file_size > MAX_ZIP_MEMBER_BYTES:
            raise PreviewError(
                f"{info.filename}: archive entry {info.file_size} bytes "
                f"exceeds {MAX_ZIP_MEMBER_BYTES}"
            )
        total += info.file_size
        if total > MAX_ZIP_TOTAL_BYTES:
            raise PreviewError(f"workbook archive exceeds {MAX_ZIP_TOTAL_BYTES} uncompressed bytes")


def _read_zip_member(pkg: zipfile.ZipFile, part: str, remaining: list[int] | None = None) -> bytes:
    budget = remaining if remaining is not None else [MAX_ZIP_TOTAL_BYTES]
    try:
        info = pkg.getinfo(part)
    except KeyError as error:
        raise PreviewError(f"{part}: missing from workbook archive") from error
    cap = min(MAX_ZIP_MEMBER_BYTES, budget[0])
    if info.file_size > cap:
        raise PreviewError(f"{part}: entry size {info.file_size} exceeds archive budget")
    with pkg.open(info) as stream:
        data = stream.read(cap + 1)
    if len(data) > cap:
        raise PreviewError(f"{part}: expanded entry exceeds archive budget")
    budget[0] -= len(data)
    return data


def _xml_root(raw: bytes, part: str) -> Any:
    try:
        return ElementTree.fromstring(raw)
    except (ElementTree.ParseError, DefusedXmlException) as error:
        raise PreviewError(f"{part}: unsafe or unreadable XML ({error})") from error


def relationships(
    pkg: zipfile.ZipFile, part: str, remaining: list[int] | None = None
) -> dict[str, tuple[str, str]]:
    """Id -> (type suffix, resolved target part) of a part's relationships file."""
    folder, name = posixpath.split(part)
    path = posixpath.join(folder, "_rels", f"{name}.rels")
    if path not in pkg.namelist():
        return {}
    found = {}
    root = _xml_root(_read_zip_member(pkg, path, remaining), path)
    for rel in root.findall("pkg:Relationship", NS):
        target = rel.get("Target", "")
        resolved = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(folder, target))
        )
        found[rel.get("Id", "")] = (rel.get("Type", "").rsplit("/", 1)[-1], resolved)
    return found


def sheet_parts(pkg: zipfile.ZipFile, remaining: list[int] | None = None) -> dict[str, str]:
    rels = relationships(pkg, "xl/workbook.xml", remaining)
    root = _xml_root(_read_zip_member(pkg, "xl/workbook.xml", remaining), "xl/workbook.xml")
    found: dict[str, str] = {}
    for sheet in root.findall("main:sheets/main:sheet", NS):
        rid = sheet.get(RID, "")
        target = rels.get(rid)
        if target is None:
            raise PreviewError(f"xl/workbook.xml: missing relationship {rid!r}")
        found[sheet.get("name", "")] = target[1]
    return found


class Picture:
    def __init__(self, column: int, row: int, png: bytes, size: tuple[int, int] | None) -> None:
        self.column, self.row, self.png, self.size = column, row, png, size


class Chart:
    def __init__(self, column: int, row: int, part: str, root: Any) -> None:
        self.column, self.row, self.part, self.root = column, row, part, root


def _read_picture(
    pkg: zipfile.ZipFile,
    drawing: str,
    anchor: Any,
    targets: dict[str, tuple[str, str]],
    remaining: list[int] | None,
) -> Picture | None:
    blip = anchor.find(".//a:blip", NS)
    if blip is None:
        return None
    start = anchor.find("xdr:from", NS)
    if start is None:
        raise PreviewError(f"{drawing}: an anchor with no starting cell")
    column = int(start.findtext("xdr:col", namespaces=NS) or "0") + 1
    row = int(start.findtext("xdr:row", namespaces=NS) or "0") + 1
    embed = blip.get(EMBED, "")
    target = targets.get(embed)
    if target is None:
        raise PreviewError(f"{drawing}: missing image relationship {embed!r}")
    part = target[1]
    png = _read_zip_member(pkg, part, remaining)
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise PreviewError(f"{part}: the preview draws PNG pictures only")
    ext = anchor.find("xdr:ext", NS)
    if ext is None:
        ext = anchor.find(".//xdr:pic/xdr:spPr/a:xfrm/a:ext", NS)
    size = None
    if ext is not None:
        size = (
            round(int(ext.get("cx", "0")) / EMU_PER_PX),
            round(int(ext.get("cy", "0")) / EMU_PER_PX),
        )
    return Picture(column, row, png, size)


def drawing_items(
    pkg: zipfile.ZipFile, sheet_part: str, remaining: list[int] | None = None
) -> tuple[list[Picture], list[Chart]]:
    """The pictures and charts the sheet's drawings anchor, each with its anchor cell."""
    pictures: list[Picture] = []
    charts: list[Chart] = []
    for kind, drawing in relationships(pkg, sheet_part, remaining).values():
        if kind != "drawing":
            continue
        targets = relationships(pkg, drawing, remaining)
        root = _xml_root(_read_zip_member(pkg, drawing, remaining), drawing)
        for anchor in root:
            start = anchor.find("xdr:from", NS)
            if start is None:
                raise PreviewError(f"{drawing}: an anchor with no starting cell")
            pic = _read_picture(pkg, drawing, anchor, targets, remaining)
            if pic is not None:
                pictures.append(pic)
                continue
            chart = anchor.find(".//c:chart", NS)
            if chart is not None:
                rid = chart.get(RID, "")
                target = targets.get(rid)
                if target is None:
                    raise PreviewError(f"{drawing}: missing chart relationship {rid!r}")
                part = target[1]
                column = int(start.findtext("xdr:col", namespaces=NS) or "0") + 1
                row = int(start.findtext("xdr:row", namespaces=NS) or "0") + 1
                charts.append(
                    Chart(
                        column, row, part, _xml_root(_read_zip_member(pkg, part, remaining), part)
                    )
                )
    return pictures, charts


# --- drawing --------------------------------------------------------------------------------


def colour(value: object) -> str | None:
    """`#rrggbb` for a stored RGB colour; None for a theme or indexed colour (not drawn)."""
    rgb = getattr(value, "rgb", None)
    if isinstance(rgb, str) and re.fullmatch(r"[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}", rgb):
        return "#" + rgb[-6:].lower()
    return None


def edge_css(side: object, name: str) -> str | None:
    style = getattr(side, "style", None)
    if style is None:
        return None
    if style not in BORDER_CSS:
        raise PreviewError(f"unknown border style {style!r}")
    return f"border-{name}: {BORDER_CSS[style]} {colour(getattr(side, 'color', None)) or '#000000'}"


def _safe_font(name: object) -> str:
    clean = name.strip() if isinstance(name, str) else ""
    return clean if clean and SAFE_FONT.fullmatch(clean) else "Arial"


def _is_formula(cell: Any) -> bool:
    return cell.data_type == "f" and isinstance(cell.value, str) and cell.value.startswith("=")


def cell_style(
    ws: Worksheet, cell: Any, box: tuple[int, int, int, int], *, holds_picture: bool = False
) -> str:
    """Inline CSS for a cell; a merged range takes its edges from the cells on those edges."""
    min_col, min_row, max_col, max_row = box
    font, fill, align = cell.font, cell.fill, cell.alignment
    parts = [f"font-family: {_safe_font(font.name)}, sans-serif"]
    if font.sz:
        parts.append(f"font-size: {font.sz}pt")
    if font.b:
        parts.append("font-weight: bold")
    parts.append(f"font-style: {'italic' if font.i else 'normal'}")
    ink = colour(font.color)
    parts.append(f"color: {ink or '#000000'}")
    if fill.fill_type == "solid":
        paint = colour(fill.start_color)
        if paint:
            parts.append(f"background-color: {paint}")
    edges = {
        "top": cell.border.top,
        "left": cell.border.left,
        "bottom": ws.cell(max_row, min_col).border.bottom,
        "right": ws.cell(min_row, max_col).border.right,
    }
    for name, side in edges.items():
        css = edge_css(side, name)
        if css:
            parts.append(css)
    # Excel draws a picture from its anchor cell's top-left corner whatever the cell's alignment.
    horizontal = "left" if holds_picture else HORIZONTAL.get(align.horizontal)
    if horizontal:
        parts.append(f"text-align: {horizontal}")
    vertical = "top" if holds_picture else VERTICAL.get(align.vertical or "bottom", "bottom")
    parts.append(f"vertical-align: {vertical}")
    parts.append("white-space: pre-wrap" if align.wrap_text else "white-space: nowrap")
    if align.indent:
        parts.append(f"padding-left: {int(align.indent) * 9}px")
    return "; ".join(parts)


def text_of(model: Worksheet, ws: Worksheet, cell: Any) -> str:
    value = cell.value
    address = cell.coordinate
    if _is_formula(cell) and isinstance(value, str):
        hit = MIRROR.match(value)
        if hit is None:
            return MARKER
        target = model[f"{hit[1]}{hit[2]}"]
        if target.value is None:
            # Excel shows an empty mirrored cell as 0, in the mirroring cell's own format.
            return show_number(0, cell.number_format)
        if _is_formula(target):
            return MARKER
        return show_value(target.value, target.number_format, target.coordinate)
    return show_value(value, cell.number_format, address)


def column_widths(ws: Worksheet, last: int) -> list[float]:
    """Width in pixels of each column 1..last, from the stored dimensions (Excel default 8.43)."""
    widths = [8.43] * last
    for dim in ws.column_dimensions.values():
        if dim.width is None:
            continue
        low = dim.min or 0
        high = dim.max or low
        if not low:
            continue
        for index in range(low, min(high, last) + 1):
            widths[index - 1] = dim.width
    return [round(w * 7 + 5) for w in widths]


def place_pictures(
    ws: Worksheet,
    pictures: list[Picture],
    spans: dict[tuple[int, int], tuple[int, int, int, int]],
    covered: set[tuple[int, int]],
) -> dict[tuple[int, int], list[Picture]]:
    """Pictures keyed by the (row, column) of the drawn cell that holds them."""
    placed: dict[tuple[int, int], list[Picture]] = {}
    for picture in pictures:
        key = (picture.row, picture.column)
        if key in covered:
            key = next(
                (b[1], b[0])
                for b in spans.values()
                if b[1] <= picture.row <= b[3] and b[0] <= picture.column <= b[2]
            )
        if not (1 <= picture.row <= max(ws.max_row, 1) and 1 <= picture.column <= ws.max_column):
            raise PreviewError(f"{ws.title}: a picture anchored outside the stored cells")
        placed.setdefault(key, []).append(picture)
    return placed


def picture_tag(picture: Picture) -> str:
    data = base64.b64encode(picture.png).decode("ascii")
    dims = f' width="{picture.size[0]}" height="{picture.size[1]}"' if picture.size else ""
    return f'<img src="data:image/png;base64,{data}" alt="logo"{dims}>'


def draw_sheet(
    ws: Worksheet,
    model: Worksheet,
    pictures: list[Picture],
    charts: list[Chart],
    book: Any,
) -> str:
    last_col = max(ws.max_column, 1)
    last_row = max(ws.max_row, 1)
    if last_row * last_col > MAX_GRID_CELLS:
        raise PreviewError(
            f"{ws.title}: sheet grid {last_row}x{last_col} exceeds {MAX_GRID_CELLS} cell limit"
        )
    spans: dict[tuple[int, int], tuple[int, int, int, int]] = {}
    covered: set[tuple[int, int]] = set()
    for box in ws.merged_cells.ranges:
        spans[(box.min_row, box.min_col)] = (box.min_col, box.min_row, box.max_col, box.max_row)
        for row in range(box.min_row, box.max_row + 1):
            for col in range(box.min_col, box.max_col + 1):
                if (row, col) != (box.min_row, box.min_col):
                    covered.add((row, col))
    placed = place_pictures(ws, pictures, spans, covered)

    widths = column_widths(ws, last_col)
    out = [
        f'<table style="border-collapse: collapse; table-layout: fixed; width: {sum(widths)}px">',
        "<colgroup>" + "".join(f'<col style="width: {w}px">' for w in widths) + "</colgroup>",
    ]
    for row in range(1, last_row + 1):
        height = ws.row_dimensions[row].height if row in ws.row_dimensions else None
        out.append(f'<tr style="height: {height}pt">' if height else "<tr>")
        for col in range(1, last_col + 1):
            if (row, col) in covered:
                continue
            cell = ws.cell(row, col)
            box = spans.get((row, col), (col, row, col, row))
            attrs = f'data-cell="{cell.coordinate}"'
            if box[2] > box[0]:
                attrs += f' colspan="{box[2] - box[0] + 1}"'
            if box[3] > box[1]:
                attrs += f' rowspan="{box[3] - box[1] + 1}"'
            inner = "" if isinstance(cell, MergedCell) else html.escape(text_of(model, ws, cell))
            inner += "".join(picture_tag(p) for p in placed.get((row, col), []))
            style = html.escape(
                cell_style(ws, cell, box, holds_picture=bool(placed.get((row, col)))), quote=True
            )
            out.append(f'<td {attrs} style="{style}">{inner}</td>')
        out.append("</tr>")
    out.append("</table>")
    out.extend(chart_box(chart, book) for chart in charts)
    out.append(conditional_list(ws))
    return "\n".join(out)


def _split_union(reference: str) -> list[str]:
    stripped = reference.strip()
    if stripped.startswith("(") and stripped.endswith(")"):
        stripped = stripped[1:-1]
    parts: list[str] = []
    current: list[str] = []
    quoted = False
    for ch in stripped:
        if ch == "'":
            quoted = not quoted
        if ch == "," and not quoted:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        parts.append("".join(current).strip())
    return [part for part in parts if part]


def reference_values(book: Any, reference: str) -> list[str]:
    """The stored values a series reference such as `Model!$C$7:$H$7` resolves to."""
    found: list[str] = []
    last_sheet: str | None = None
    for part in _split_union(reference):
        if "!" in part:
            sheet, _, cells = part.rpartition("!")
            name = sheet.strip("'").replace("''", "'")
            last_sheet = name
        elif last_sheet is not None:
            name, cells = last_sheet, part
        else:
            raise PreviewError(f"a chart reference names a sheet that is not stored: {reference}")
        if name not in book.sheetnames:
            raise PreviewError(f"a chart reference names a sheet that is not stored: {reference}")
        target = book[name]
        block = target[cells.replace("$", "")]
        rows = block if isinstance(block, tuple) else ((block,),)
        for row in rows:
            for cell in row if isinstance(row, tuple) else (row,):
                if _is_formula(cell):
                    found.append(MARKER)
                else:
                    found.append(
                        show_value(cell.value, cell.number_format, cell.coordinate) or "(blank)"
                    )
    return found


def chart_box(chart: Chart, book: Any) -> str:
    rows = []
    for series in chart.root.iter(f"{{{NS['c']}}}ser"):
        for label, path in (("name", "c:tx"), ("categories", "c:cat"), ("values", "c:val")):
            ref = series.find(f"{path}//c:f", NS)
            if ref is None or not ref.text:
                continue
            values = ", ".join(reference_values(book, ref.text))
            rows.append(
                f"<li>{html.escape(label)} {html.escape(ref.text)}: {html.escape(values)}</li>"
            )
    where = f"{get_column_letter(chart.column)}{chart.row}"
    return (
        '<div style="border: 1px dashed #64748b; margin: 8px 0; padding: 8px; '
        'font: 12px Arial, sans-serif">'
        f"<strong>Chart anchored at {where} (series references, not a rendered chart)</strong>"
        f"<ul>{''.join(rows)}</ul></div>"
    )


def conditional_list(ws: Worksheet) -> str:
    items = []
    for sqref, rules in ws.conditional_formatting._cf_rules.items():
        for rule in rules:
            formula = " ".join(rule.formula or [])
            items.append(
                f"<li>{html.escape(str(sqref.sqref))}: {html.escape(str(rule.type))} "
                f"{html.escape(formula)} (not applied)</li>"
            )
    if not items:
        return "<p>Conditional formats: none</p>"
    return "<p>Conditional formats (listed, not applied):</p><ul>" + "".join(items) + "</ul>"


def page(title: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f"<title>{html.escape(title)}</title></head>"
        f'<body style="margin: 12px"><p style="font: bold 14px Arial, sans-serif">{BANNER}</p>\n'
        f"{body}\n</body></html>\n"
    )


def check_all_formats(book: Any) -> None:
    """Fail on the first unknown number format before anything is drawn or written."""
    for name in PAGES:
        for row in book[name].iter_rows():
            for cell in row:
                if isinstance(cell.value, int | float) and not isinstance(cell.value, bool):
                    check_format(cell.number_format)


def render(workbook: Path) -> dict[str, str]:
    with zipfile.ZipFile(workbook) as pkg:
        _check_zip_budget(pkg)
        remaining = [MAX_ZIP_TOTAL_BYTES]
        parts = sheet_parts(pkg, remaining)
        missing_parts = [n for n in PAGES if n not in parts]
        if missing_parts:
            raise PreviewError(f"the workbook has no sheet named {', '.join(missing_parts)}")
        items = {name: drawing_items(pkg, parts[name], remaining) for name in PAGES}
    book = load_workbook(workbook)
    missing = [n for n in PAGES if n not in book.sheetnames]
    if missing:
        raise PreviewError(f"the workbook has no sheet named {', '.join(missing)}")
    check_all_formats(book)
    return {
        name: page(name, draw_sheet(book[name], book["Model"], *items[name], book))
        for name in PAGES
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("workbook", type=Path)
    parser.add_argument("out_dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.out_dir.is_symlink():
            raise PreviewError(f"{args.out_dir}: refusing to write through symlink output dir")
        pages = render(args.workbook)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        for name, text in pages.items():
            target = args.out_dir / f"{name}.html"
            if target.is_symlink():
                raise PreviewError(f"{target}: refusing to overwrite symlink target")
        for name, text in pages.items():
            (args.out_dir / f"{name}.html").write_text(text, encoding="utf-8")
    except PreviewError as error:
        print(f"credit_snapshot_preview: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
