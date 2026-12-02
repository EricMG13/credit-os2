"""Cell-count and string-length caps of the shared workbook parser (`xlsx_content`).

Every probe is small: the cap constants are patched down so a tiny workbook crosses them, and
the string-length cases use the real 32,767-character Excel limit with a single cell.
"""

from __future__ import annotations

import zipfile
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

import pytest

from deploy_vii import preparation
from deploy_vii.inputs import portfolio_export, rv_quotes
from deploy_vii.preparation import SourceRequest, prepare_source, xlsx_content
from deploy_workflow import market_file, rv_book
from deploy_workflow.market_file import MarketFileError

MAIN = "xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'"
RELS = "xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LIMIT = 32_767
ONE = datetime(2026, 12, 2, tzinfo=UTC)


def workbook(rows: str, *, shared: list[str] | None = None, sheets: int = 1) -> bytes:
    """A minimal workbook whose every sheet holds `rows` (XML of `<row>` elements)."""
    names = "".join(
        f"<sheet name='S{n}' sheetId='{n}' r:id='rId{n}'/>" for n in range(1, sheets + 1)
    )
    rels = "".join(
        f"<Relationship Id='rId{n}' Type='ws' Target='worksheets/sheet{n}.xml'/>"
        for n in range(1, sheets + 1)
    )
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as parts:
        parts.writestr("[Content_Types].xml", "<Types/>")
        parts.writestr(
            "xl/workbook.xml", f"<workbook {MAIN} {RELS}><sheets>{names}</sheets></workbook>"
        )
        parts.writestr(
            "xl/_rels/workbook.xml.rels", f"<Relationships xmlns='{PACKAGE}'>{rels}</Relationships>"
        )
        for n in range(1, sheets + 1):
            parts.writestr(
                f"xl/worksheets/sheet{n}.xml",
                f"<worksheet {MAIN}><sheetData>{rows}</sheetData></worksheet>",
            )
        if shared is not None:
            items = "".join(f"<si><t>{text}</t></si>" for text in shared)
            parts.writestr("xl/sharedStrings.xml", f"<sst {MAIN}>{items}</sst>")
    return buffer.getvalue()


def inline(address: str, text: str) -> str:
    return f"<c r='{address}' t='inlineStr'><is><t>{text}</t></is></c>"


def row_of(cells: int) -> str:
    return "<row r='1'>" + "".join(inline(f"{chr(65 + n)}1", "x") for n in range(cells)) + "</row>"


def test_cells_over_the_count_cap_refuse_the_workbook(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(workbook(row_of(6)))


def test_cells_at_the_count_cap_are_read(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 6)
    assert len(xlsx_content(workbook(row_of(6))).spans) == 6


def test_the_cell_count_is_over_all_sheets(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    assert len(xlsx_content(workbook(row_of(3))).spans) == 3
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(workbook(row_of(3), sheets=2))


def test_empty_cells_count(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(workbook("<row r='1'>" + "<c/>" * 6 + "</row>"))


def test_the_count_stops_work_at_the_first_cell_over_the_cap(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    built: list[object] = []
    real = preparation.Span
    monkeypatch.setattr(preparation, "Span", lambda **kw: built.append(kw) or real(**kw))
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(workbook(row_of(20)))
    assert len(built) == 5


def test_an_inline_string_over_the_excel_limit_refuses_the_workbook():
    raw = workbook("<row r='1'>" + inline("A1", "a" * (LIMIT + 1)) + "</row>")
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(raw)


def test_an_inline_string_at_the_excel_limit_is_read():
    raw = workbook("<row r='1'>" + inline("A1", "a" * LIMIT) + "</row>")
    assert xlsx_content(raw).spans[0].text == "a" * LIMIT


def test_a_shared_string_over_the_excel_limit_refuses_even_when_unused():
    raw = workbook("<row r='1'><c r='A1' t='s'><v>0</v></c></row>", shared=["a" * (LIMIT + 1)])
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(raw)
    unused = workbook("<row r='1'/>", shared=["a" * (LIMIT + 1)])
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(unused)


def test_a_shared_string_at_the_excel_limit_is_read():
    raw = workbook("<row r='1'><c r='A1' t='s'><v>0</v></c></row>", shared=["a" * LIMIT])
    assert xlsx_content(raw).spans[0].text == "a" * LIMIT


def test_a_stored_value_over_the_excel_limit_refuses_the_workbook():
    raw = workbook(f"<row r='1'><c r='A1'><v>{'9' * (LIMIT + 1)}</v></c></row>")
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(raw)
    cached = workbook(f"<row r='1'><c r='A1'><f>1</f><v>{'9' * (LIMIT + 1)}</v></c></row>")
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(cached)


def test_a_comment_over_the_excel_limit_refuses_the_workbook():
    raw = workbook("<row r='1'/>")
    comments = (
        f"<comments {MAIN}><authors><author>a</author></authors><commentList>"
        f"<comment ref='A1'><text><t>{'a' * (LIMIT + 1)}</t></text></comment>"
        "</commentList></comments>"
    )
    buffer = BytesIO(raw)
    with zipfile.ZipFile(buffer, "a") as parts:
        parts.writestr("xl/comments1.xml", comments)
    with pytest.raises(ValueError, match="32,767"):
        xlsx_content(buffer.getvalue())


def test_total_cell_text_is_capped_so_a_reused_string_cannot_multiply(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(preparation, "MAX_TEXT_CHARS", 25)
    cells = "".join(f"<c r='{chr(65 + n)}1' t='s'><v>0</v></c>" for n in range(3))
    raw = workbook(f"<row r='1'>{cells}</row>", shared=["a" * 10])
    with pytest.raises(ValueError, match="text exceeds"):
        xlsx_content(raw)
    monkeypatch.setattr(preparation, "MAX_TEXT_CHARS", 30)
    assert len(xlsx_content(raw).spans) == 3


# --- every caller turns the refusal into its own ---------------------------------------------


def over_cap(monkeypatch: pytest.MonkeyPatch) -> bytes:
    monkeypatch.setattr(preparation, "MAX_CELLS", 2)
    return workbook(row_of(3))


def test_prepare_source_marks_the_source_unreadable(monkeypatch: pytest.MonkeyPatch):
    raw = over_cap(monkeypatch)
    source = prepare_source(SourceRequest(source_id="s", path="a.xlsx", media_type=MEDIA), raw)
    assert (source.status, source.extraction_status) == ("unreadable", "blocked")
    assert "cell count" in (source.limitation or "")
    assert "a.xlsx" not in (source.limitation or "")


def test_rv_quotes_reports_an_issue_not_an_exception(monkeypatch: pytest.MonkeyPatch):
    report = rv_quotes.validate_rv_bytes("quotes.xlsx", over_cap(monkeypatch))
    assert report.issues
    assert "cell count" in report.issues[0].problem


def test_portfolio_export_book_raises_the_value_error_its_callers_handle(
    monkeypatch: pytest.MonkeyPatch,
):
    raw = over_cap(monkeypatch)
    with pytest.raises(ValueError, match="cell count"):
        portfolio_export.book(raw)
    assert portfolio_export.workbook_sheets(raw) == ()


def test_rv_book_refuses_with_market_file_error(monkeypatch: pytest.MonkeyPatch):
    with pytest.raises(MarketFileError, match="could not be parsed"):
        rv_book.parse_rv_book(over_cap(monkeypatch), read_at=ONE)


def test_read_rv_book_refuses_with_market_file_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    path = tmp_path / "book.xlsx"
    path.write_bytes(over_cap(monkeypatch))
    with pytest.raises(MarketFileError, match="could not be parsed"):
        rv_book.read_rv_book(path, read_at=ONE)


def test_market_file_refuses_with_market_file_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    path = tmp_path / "market.xlsx"
    path.write_bytes(over_cap(monkeypatch))
    with pytest.raises(MarketFileError, match="could not be parsed"):
        market_file.read_market_file(path)
