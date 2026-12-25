"""Exercise the Work PC command contract with numeric/string synthetic formula caches."""

from __future__ import annotations

import argparse
import io
import json
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from deploy_vii import preparation as xlsx
from deploy_workflow.sector_rv_refresh import bloomberg_formula_cells

_NS = "{" + xlsx.NS["s"] + "}"
_ROW = [_NS + tag for tag in ("worksheet", "sheetData", "row")]
_CELL = [*_ROW, _NS + "c"]
_VALUE = [*_CELL, _NS + "v"]
_COMMENT_OR_PI = rb"<!--.*?-->|<\?.*?\?>"
_CDATA = rb"<!\[CDATA\[(?P<cdata>.*?)\]\]>"
_ELEMENT_TAG = rb"""<(?P<closing>/)?(?P<name>[^\s/<>]+)(?:[^"'<>]+|"[^"]*"|'[^']*')*+>"""
_TAG = re.compile(rb"|".join((_COMMENT_OR_PI, _CDATA, _ELEMENT_TAG)), re.DOTALL)
_CACHE_TEXT = re.compile(_COMMENT_OR_PI + rb"|" + _CDATA + rb"|(?P<text>[^<]+)", re.DOTALL)


def _requested_rows(path: Path | None) -> dict[str, set[int]] | None:
    if path is None:
        return None
    document = json.loads(path.read_text(encoding="utf-8"))
    if (
        not isinstance(document, dict)
        or document.get("schema") != "sector-rv-rows/1"
        or document.get("scope") != "rows"
        or not isinstance(document.get("sheets"), list)
    ):
        raise ValueError("invalid sector-rv-rows/1 document")
    found: dict[str, set[int]] = {}
    for entry in document["sheets"]:
        if not isinstance(entry, dict):
            raise TypeError("row selection entries must be objects")
        sheet, rows = entry.get("sheet"), entry.get("rows")
        if (
            not isinstance(sheet, str)
            or sheet in found
            or not isinstance(rows, list)
            or not all(type(num) is int and 1 <= num <= 1_048_576 for num in rows)
        ):
            raise ValueError("invalid worksheet or row numbers")
        found[sheet] = set(rows)
    return found


def _tag_spans(raw: bytes) -> Iterator[tuple[bool, re.Match[bytes]]]:
    for tag in _TAG.finditer(raw):
        if tag["name"] is not None:
            yield tag["closing"] is None, tag
            if raw[tag.end() - 2 : tag.end()] == b"/>":
                yield False, tag  # An empty tag has both a start and an end event.


def _value_edit(
    raw: bytes, opening: re.Match[bytes], closing: re.Match[bytes], value: str | None
) -> tuple[int, int, bytes]:
    inner = opening.end()
    if opening is closing:
        return inner - 2, inner, b">9.25</" + opening["name"] + b">"
    replacement = b"9.50" if value == "9.25" else b"9.25"

    def replace_text(part: re.Match[bytes]) -> bytes:
        nonlocal replacement
        if part["text"] is None and part["cdata"] is None:
            return part[0]
        new_text, replacement = replacement, b""
        return b"<![CDATA[" + new_text + b"]]>" if part["cdata"] is not None else new_text

    text = _CACHE_TEXT.sub(replace_text, raw[inner : closing.start()])
    return inner, closing.start(), text + replacement


def _cache_edits(
    source: ZipFile, member: str, raw: bytes, targets: set[str]
) -> Iterator[tuple[int, int, bytes]]:
    # Match the reader's qualified XML elements to regex byte spans. This keeps prefixes,
    # comments and implicit addresses in scope without serializing the XML tree.
    elements = xlsx.xml_part(source, member, xlsx.WorkbookBudget()).iter()
    path: list[str] = []
    pending = targets.copy()
    row, column = 0, 0
    cell_start: re.Match[bytes] | None = None
    value_start: re.Match[bytes] | None = None
    value: str | None = None
    for is_start, tag in _tag_spans(raw):
        if is_start:
            element = next(elements, None)
            if element is None:
                raise ValueError("worksheet tags did not match its XML")
            path.append(element.tag)
            if path == _ROW:
                row = xlsx._row_number(element.get("r"), row)
                column = 0
            elif path == _CELL:
                address, column = xlsx._cell_address(element.get("r"), row, column)
                cell_start = tag if address in targets else None
                value_start = None
                if cell_start is not None:
                    pending.remove(address)
                    has_formula = element.find("s:f", xlsx.NS) is not None
                    cache_type = element.get("t", "n")
                    if not has_formula or cache_type not in {"n", "str"}:
                        raise ValueError("expected a numeric or string formula cache")
            elif cell_start is not None and path == _VALUE:
                if value_start is not None or len(element):
                    raise ValueError("synthetic refresh needs one text-only formula cache")
                value_start, value = tag, element.text
            continue
        if path == _VALUE and value_start is not None:
            yield _value_edit(raw, value_start, tag, value)
        elif path == _CELL and cell_start is not None and value_start is None:
            value_tag = cell_start["name"][:-1] + b"v"
            yield tag.start(), tag.start(), b"<" + value_tag + b">9.25</" + value_tag + b">"
        path.pop()
    if pending or path or next(elements, None) is not None:
        raise ValueError("worksheet did not contain exactly the selected formula cells")


def _patch_sheet(source: ZipFile, member: str, raw: bytes, targets: set[str]) -> bytes:
    chunks: list[bytes] = []
    previous = 0
    for left, right, replacement in _cache_edits(source, member, raw, targets):
        chunks.extend((raw[previous:left], replacement))
        previous = right
    return b"".join((*chunks, raw[previous:]))


def _worksheet_targets(archive: ZipFile, cells: dict[str, set[str]]) -> dict[str, set[str]]:
    budget = xlsx.WorkbookBudget()
    workbook = xlsx.xml_part(archive, "xl/workbook.xml", budget)
    rels = xlsx.xml_part(archive, "xl/_rels/workbook.xml.rels", budget)
    relationships = {item.attrib["Id"]: item for item in rels}
    return {
        xlsx._worksheet_path(relationships[sheet.attrib[xlsx.REL]]): cells[sheet.attrib["name"]]
        for sheet in workbook.findall("s:sheets/s:sheet", xlsx.NS)
        if sheet.attrib["name"] in cells
    }


def _refresh(source_path: Path, output_path: Path, rows_path: Path | None) -> int:
    with source_path.open("rb") as stream:
        raw = stream.read(xlsx.MAX_BYTES + 1)
    if len(raw) > xlsx.MAX_BYTES:
        raise ValueError("input exceeds workbook size limit")
    rows = _requested_rows(rows_path)
    cells: dict[str, set[str]] = {}
    for location in bloomberg_formula_cells(xlsx.xlsx_content(raw)):
        sheet, address = location.rsplit("!", 1)
        row = int(address.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"))
        if rows is None or row in rows.get(sheet, ()):
            cells.setdefault(sheet, set()).add(address)
    with ZipFile(io.BytesIO(raw)) as source:
        targets = _worksheet_targets(source, cells)
        with ZipFile(output_path, "x") as output:
            output.comment = source.comment
            for member in source.infolist():
                data = source.read(member)
                if member.filename in targets:
                    data = _patch_sheet(source, member.filename, data, targets[member.filename])
                output.writestr(member, data)
    return sum(map(len, targets.values()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--as-of", required=True)
    parser.add_argument("--run-id")
    parser.add_argument("--rows", type=Path)
    args = parser.parse_args()
    try:
        count = _refresh(args.input, args.output, args.rows)
    except (BadZipFile, OSError, ValueError, TypeError, KeyError, SyntaxError) as error:
        reason = f"synthetic refresh failed: {type(error).__name__}"
        print(json.dumps({"ok": False, "reason": reason}))
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "reset_confirmed": True,
                "refreshed_at": datetime.now(UTC).isoformat(),
                "bdp_cells_refreshed": count,
                "adapter_name": "synthetic-work-pc-refresher",
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
