"""Round-6 answer keys: duplicate worksheet targets are refused before any worksheet part is
decompressed, and a sharedStrings part does not change the cell-count refusal."""

from __future__ import annotations

import io
import zipfile

import pytest

from deploy_vii import preparation
from deploy_vii.preparation import xlsx_content

MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
SHEET_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
DUPLICATE = "Worksheet part is referenced more than once"
PART = "xl/worksheets/sheet1.xml"
SST = f'<sst {MAIN} count="1" uniqueCount="1"><si><t>unused</t></si></sst>'


def inline_cells(count: int) -> str:
    cells = "".join(f'<c r="A{n}" t="inlineStr"><is><t>x</t></is></c>' for n in range(1, count + 1))
    return f'<worksheet {MAIN}><sheetData><row r="1">{cells}</row></sheetData></worksheet>'


def book(*, listings: list[str], targets: dict[str, str], cells: int, sst: bool) -> bytes:
    sheets = "".join(
        f'<sheet name="S{n}" sheetId="{n + 1}" r:id="{rid}"/>' for n, rid in enumerate(listings)
    )
    rels = "".join(
        f'<Relationship Id="{rid}" Type="{SHEET_TYPE}" Target="{target}"/>'
        for rid, target in targets.items()
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(
            "xl/workbook.xml", f"<workbook {MAIN} {REL}><sheets>{sheets}</sheets></workbook>"
        )
        z.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{rels}</Relationships>",
        )
        if sst:
            z.writestr("xl/sharedStrings.xml", SST)
        z.writestr(PART, inline_cells(cells))
    return out.getvalue()


def record_opens(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []
    real = zipfile.ZipFile.open

    def spy(self, name, *args, **kwargs):
        opened.append(name.filename if isinstance(name, zipfile.ZipInfo) else str(name))
        return real(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", spy)
    return opened


@pytest.mark.parametrize("sst", [False, True])
def test_fifty_listings_of_one_relationship_never_decompress_the_part(
    monkeypatch: pytest.MonkeyPatch, sst: bool
):
    raw = book(listings=["rId1"] * 50, targets={"rId1": "worksheets/sheet1.xml"}, cells=2, sst=sst)
    opened = record_opens(monkeypatch)
    with pytest.raises(ValueError) as caught:
        xlsx_content(raw)
    assert str(caught.value) == DUPLICATE
    assert opened.count(PART) == 0


@pytest.mark.parametrize("sst", [False, True])
def test_two_relationships_to_one_part_never_decompress_it(
    monkeypatch: pytest.MonkeyPatch, sst: bool
):
    raw = book(
        listings=["rId1", "rId2"],
        targets={"rId1": "worksheets/sheet1.xml", "rId2": "/xl/worksheets/sheet1.xml"},
        cells=2,
        sst=sst,
    )
    opened = record_opens(monkeypatch)
    with pytest.raises(ValueError) as caught:
        xlsx_content(raw)
    assert str(caught.value) == DUPLICATE
    assert opened.count(PART) == 0


@pytest.mark.parametrize("sst", [False, True])
def test_shared_strings_do_not_change_the_cell_refusal(monkeypatch: pytest.MonkeyPatch, sst: bool):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    built: list[object] = []
    real = preparation.Span
    monkeypatch.setattr(preparation, "Span", lambda **kw: built.append(kw) or real(**kw))
    raw = book(listings=["rId1"], targets={"rId1": "worksheets/sheet1.xml"}, cells=20, sst=sst)
    with pytest.raises(ValueError) as caught:
        xlsx_content(raw)
    assert (
        str(caught.value)
        == "Workbook cell count exceeds extraction limit: 6 cells counted, limit 5"
    )
    assert len(built) == 5


def test_a_duplicated_small_part_with_shared_strings_is_a_duplicate_refusal(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    raw = book(listings=["rId1"] * 3, targets={"rId1": "worksheets/sheet1.xml"}, cells=2, sst=True)
    with pytest.raises(ValueError) as caught:
        xlsx_content(raw)
    assert str(caught.value) == DUPLICATE
