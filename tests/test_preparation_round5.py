"""Round-5 answer keys for the workbook budget: the cell cap and work budget, malformed XML
staying a ParseError, and exact-cap books of three shapes accepted at proportional scale."""

from __future__ import annotations

import io
import zipfile
from xml.etree import ElementTree as ET

import pytest

from deploy_vii import preparation
from deploy_vii.preparation import xlsx_content
from tests.test_preparation_caps import workbook

CAP = 15_000
COLS = 10
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
CT = (
    '<?xml version="1.0" encoding="UTF-8"?><Types '
    'xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/></Types>'
)
SHEET_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"


def _shared_cell(ref: str, index: int) -> str:
    return f'<c r="{ref}" t="s"><v>{index}</v></c>'


def _formula_cell(ref: str, row: int, column: int) -> str:
    formula = f'BDP("XS{row + 1:010d} Corp","YAS_ISPREAD_TO_GOVT","YAS_BOND_PX",100)'
    return f'<c r="{ref}"><f>{formula}</f><v>{row * 1.37 + column:.4f}</v></c>'


def book(kind: str, tab_cells: tuple[int, ...]) -> bytes:
    """A workbook with one tab per entry of `tab_cells`, rows of 10 cells (last row partial)."""
    total = sum(tab_cells)
    sheets = "".join(
        f'<sheet name="Sector RV {t}" sheetId="{t + 1}" r:id="rId{t + 1}"/>'
        for t in range(len(tab_cells))
    )
    rels = "".join(
        f'<Relationship Id="rId{t + 1}" Type="{SHEET_TYPE}" Target="worksheets/sheet{t + 1}.xml"/>'
        for t in range(len(tab_cells))
    )
    tail = ""
    if kind == "sst":
        tail = " Sr Unsecured"
    elif kind == "long":
        tail = " Senior Unsecured Notes due 2031, guaranteed by the parent and its subsidiaries"
    strings = ""
    if kind in ("sst", "long"):
        strings = "".join(
            f"<si><t>XS{i:010d} Issuer {i % 997}{tail}</t></si>" for i in range(total)
        )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", CT)
        z.writestr(
            "xl/workbook.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><workbook {MAIN} {REL}>'
            f"<sheets>{sheets}</sheets></workbook>",
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?><Relationships '
            f'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}'
            "</Relationships>",
        )
        z.writestr(
            "xl/sharedStrings.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><sst {MAIN} count="{total}" '
            f'uniqueCount="{total}">{strings}</sst>',
        )
        offset = 0
        for t, cells in enumerate(tab_cells):
            rows = []
            for start in range(0, cells, COLS):
                row = start // COLS
                parts = []
                for column in range(min(COLS, cells - start)):
                    ref = f"{chr(65 + column)}{row + 1}"
                    if kind == "formula":
                        parts.append(_formula_cell(ref, row, column))
                    else:
                        parts.append(_shared_cell(ref, offset + start + column))
                rows.append(f'<row r="{row + 1}">{"".join(parts)}</row>')
            offset += cells
            z.writestr(
                f"xl/worksheets/sheet{t + 1}.xml",
                f'<?xml version="1.0" encoding="UTF-8"?><worksheet {MAIN}>'
                f"<sheetData>{''.join(rows)}</sheetData></worksheet>",
            )
    return out.getvalue()


def scale(monkeypatch: pytest.MonkeyPatch, cap: int) -> None:
    """Cap and budget cut together, the module's derived format counts by its own rule."""
    monkeypatch.setattr(preparation, "MAX_CELLS", cap)
    monkeypatch.setattr(preparation, "MAX_ELEMENTS", 8 * cap)
    monkeypatch.setattr(preparation, "MAX_ATTRIBUTES", 6 * cap)
    monkeypatch.setattr(preparation, "MAX_WORK_BYTES", 768 * 1024 * 1024 // 10)


def test_the_limits_are_the_ruled_constants():
    assert preparation.MAX_CELLS == 150_000
    assert preparation.MAX_WORK_BYTES == 768 * 1024 * 1024


def test_malformed_sheet_xml_stays_a_parse_error():
    raw = workbook("<row r='1'><c r='A1' t='inlineStr'><is><t>Issuer XX</t></is></c>")
    with pytest.raises(ET.ParseError):
        xlsx_content(raw)


@pytest.mark.parametrize("kind", ["sst", "long", "formula"])
def test_a_book_of_exactly_the_cell_cap_is_accepted(monkeypatch, kind):
    scale(monkeypatch, CAP)
    extraction = xlsx_content(book(kind, (CAP,)))
    assert len(extraction.spans) == CAP


@pytest.mark.parametrize("kind", ["sst", "long", "formula"])
def test_a_book_one_cell_over_the_cap_is_refused_for_its_cells(monkeypatch, kind):
    scale(monkeypatch, CAP)
    with pytest.raises(ValueError) as caught:
        xlsx_content(book(kind, (CAP + 1,)))
    assert str(caught.value) == (
        "Workbook cell count exceeds extraction limit: 15,001 cells counted, limit 15,000"
    )


def test_a_two_tab_book_over_the_cap_in_total_is_refused_for_its_cells(monkeypatch):
    scale(monkeypatch, 20_000)
    with pytest.raises(ValueError, match="memory limit|cell count") as caught:
        xlsx_content(book("formula", (19_000, 6_000)))
    assert "25,000 cells counted" in str(caught.value)
    assert "memory" not in str(caught.value)
