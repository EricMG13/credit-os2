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
from deploy_vii.inputs import portfolio, portfolio_export, rv_quotes
from deploy_vii.preparation import SourceRequest, prepare_source, xlsx_content
from deploy_workflow import rv_book
from deploy_workflow.market_file import MarketFileError

MAIN = "xmlns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'"
RELS = "xmlns:r='http://schemas.openxmlformats.org/officeDocument/2006/relationships'"
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LIMIT = 32_767
ONE = datetime(2026, 12, 2, tzinfo=UTC)


def workbook(  # noqa: PLR0913 - one builder for every probe
    rows: str,
    *,
    shared: list[str] | None = None,
    sheets: int = 1,
    name: str = "S",
    head: str = "",
    tail: str = "",
    styles: str | None = None,
    same_part: bool = False,
) -> bytes:
    """A minimal workbook whose every sheet holds `rows` (XML of `<row>` elements)."""
    names = "".join(
        f"<sheet name='{name}{n}' sheetId='{n}' r:id='rId{n}'/>" for n in range(1, sheets + 1)
    )
    rels = "".join(
        f"<Relationship Id='rId{n}' Type='ws' "
        f"Target='worksheets/sheet{1 if same_part else n}.xml'/>"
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
                f"<worksheet {MAIN}>{head}<sheetData>{rows}</sheetData>{tail}</worksheet>",
            )
        if shared is not None:
            items = "".join(f"<si><t>{text}</t></si>" for text in shared)
            parts.writestr("xl/sharedStrings.xml", f"<sst {MAIN}>{items}</sst>")
        if styles is not None:
            parts.writestr("xl/styles.xml", f"<styleSheet {MAIN}>{styles}</styleSheet>")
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
    # C-S4-T9 (coordinator): the RV problem names the typed reason
    assert report.issues[0].problem.endswith("it is over the cell limit (3 cells counted, limit 2)")


def test_portfolio_validator_names_the_cell_limit_too(monkeypatch: pytest.MonkeyPatch):
    # C-S4-T9 (coordinator): the portfolio problem names the typed reason
    report = portfolio.validate_portfolio_bytes("book.xlsx", over_cap(monkeypatch))
    assert report.issues[0].problem.endswith("it is over the cell limit (3 cells counted, limit 2)")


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


# G-21: `test_market_file_refuses_with_market_file_error` is removed with the flat reader
# (`market_file.read_market_file`); the RV book's read is `test_read_rv_book_refuses_...` above.


# --- review round 1 ----------------------------------------------------------------------------


@pytest.mark.parametrize("empty", ["<v/>", "<v></v>"])
def test_an_empty_value_element_is_an_absent_cache(empty: str):
    raw = workbook(f"<row r='1'><c r='A1'><f>BDP(B1)</f>{empty}</c></row>")
    span = xlsx_content(raw).spans[0]
    assert span.cached_value is None
    assert span.text == "Formula: BDP(B1)\nStored cache: [absent]"


def test_the_refresh_check_still_refuses_a_formula_with_an_empty_value_element():
    from deploy_workflow import sector_rv_refresh as srv

    def text(ref: str, value: str) -> str:
        return inline(ref, value)

    head = "<row r='1'>" + "".join(
        text(f"{c}1", v) for c, v in zip("ABCD", ("Company", "Bloomberg ID", "FIGI", "Bid"))
    )
    body = (
        "</row><row r='2'>"
        + text("A2", "Aster Co")
        + text("B2", "AST 5 01/01/30 Corp")
        + text("C2", "BBG000000001")
        + "<c r='D2'><f>BDP(B2,\"PX_BID\")</f><v/></c></row>"
    )
    sha, error, _, _ = srv._verify_output_content(workbook(head + body, name="RV"), "0" * 64)
    assert sha is None
    assert error is not None and "has no cached value" in error


def test_elements_are_counted_before_a_part_is_parsed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_ELEMENTS", 40)
    parsed: list[str] = []
    real = preparation.ET.fromstring
    monkeypatch.setattr(preparation.ET, "fromstring", lambda t: parsed.append(t) or real(t))
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook("<row r='1'/>" * 60))
    assert all("<row" not in text for text in parsed)


def test_elements_outside_the_cells_count_too(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_ELEMENTS", 40)
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook("", tail="<mergeCells>" + "<x/>" * 60 + "</mergeCells>"))


def test_the_shared_string_count_is_capped(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 3)
    with pytest.raises(ValueError, match="shared strings"):
        xlsx_content(workbook("<row r='1'/>", shared=["a"] * 4))
    assert xlsx_content(workbook("<row r='1'/>", shared=["a"] * 3)).spans == ()


def test_merged_ranges_count_as_cells(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    merged = "<mergeCells>" + "<mergeCell ref='A1'/>" * 6 + "</mergeCells>"
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(workbook("<row r='1'/>", tail=merged))


def test_comments_count_as_cells_and_their_text_as_characters(monkeypatch: pytest.MonkeyPatch):
    def part(count: int, text: str) -> bytes:
        items = "".join(
            f"<comment ref='A{n}'><text><t>{text}</t></text></comment>" for n in range(1, count + 1)
        )
        body = f"<comments {MAIN}><authors/><commentList>{items}</commentList></comments>"
        buffer = BytesIO(workbook("<row r='1'/>"))
        with zipfile.ZipFile(buffer, "a") as parts:
            parts.writestr("xl/comments1.xml", body)
        return buffer.getvalue()

    monkeypatch.setattr(preparation, "MAX_CELLS", 5)
    with pytest.raises(ValueError, match="cell count"):
        xlsx_content(part(6, "x"))
    monkeypatch.setattr(preparation, "MAX_CELLS", 100)
    monkeypatch.setattr(preparation, "MAX_TEXT_CHARS", 10)
    with pytest.raises(ValueError, match="text exceeds"):
        xlsx_content(part(3, "xxxx"))


def test_a_sheet_name_over_excels_limit_is_refused():
    assert len(xlsx_content(workbook("<row r='1'/>", name="a" * 30)).coverage) == 1
    with pytest.raises(ValueError, match="sheet name"):
        xlsx_content(workbook("<row r='1'/>", name="a" * 31))


def test_a_number_format_code_over_255_characters_is_refused():
    def styles(code: str) -> str:
        return f"<numFmts><numFmt numFmtId='164' formatCode='{code}'/></numFmts>"

    xlsx_content(workbook("<row r='1'/>", styles=styles("0" * 255)))
    with pytest.raises(ValueError, match="255"):
        xlsx_content(workbook("<row r='1'/>", styles=styles("0" * 256)))


def test_a_comment_author_over_255_characters_is_refused():
    def part(author: str) -> bytes:
        body = (
            f"<comments {MAIN}><authors><author>{author}</author></authors><commentList>"
            "<comment ref='A1'><text><t>x</t></text></comment></commentList></comments>"
        )
        buffer = BytesIO(workbook("<row r='1'/>"))
        with zipfile.ZipFile(buffer, "a") as parts:
            parts.writestr("xl/comments1.xml", body)
        return buffer.getvalue()

    assert xlsx_content(part("a" * 255)).spans[0].note == "a" * 255
    with pytest.raises(ValueError, match="255"):
        xlsx_content(part("a" * 256))


def test_more_columns_than_excel_has_are_refused():
    cols = "<cols>" + "<col min='1' max='1'/>" * 16_385 + "</cols>"
    with pytest.raises(ValueError, match="column"):
        xlsx_content(workbook("<row r='1'/>", head=cols))


def test_hidden_columns_are_found_from_ranges_built_once():
    cols = (
        "<cols><col min='2' max='3' hidden='1'/><col min='5' max='5' hidden='true'/>"
        "<col min='7' max='7'/><col min='3' max='4' hidden='1'/></cols>"
    )
    cells = "".join(f"<c r='{c}1'/>" for c in "ABCDEFG")
    spans = xlsx_content(workbook(f"<row r='1'>{cells}</row>", head=cols)).spans
    assert [span.hidden for span in spans] == [False, True, True, True, True, False, False]


@pytest.mark.parametrize("stated", ["A" * 4 + "1", "A1" + "1" * 7, "A", "1", "A1:B2", "A-1", "ß1"])
def test_a_malformed_cell_reference_is_refused(stated: str):
    with pytest.raises(ValueError, match="cell reference"):
        xlsx_content(workbook(f"<row r='1'><c r='{stated}'/></row>"))


@pytest.mark.parametrize("stated", ["x", "-1", "12345678", pytest.param("1" * 5000, id="long")])
def test_a_malformed_row_number_is_refused(stated: str):
    with pytest.raises(ValueError, match="row number"):
        xlsx_content(workbook(f"<row r='{stated}'><c/></row>"))


def test_well_formed_references_are_read():
    raw = workbook("<row r='9999999'><c r='XFD9999999'/><c r='a1'/></row>")
    assert [s.locator for s in xlsx_content(raw).spans] == ["sheet:S1!XFD9999999", "sheet:S1!a1"]


def test_a_worksheet_part_referenced_twice_is_refused():
    with pytest.raises(ValueError, match="more than once"):
        xlsx_content(workbook("<row r='1'/>", sheets=2, same_part=True))


# --- review round 2 ----------------------------------------------------------------------------


def test_attributes_are_counted_before_a_part_is_parsed(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_ATTRIBUTES", 40)
    parsed: list[str] = []
    real = preparation.ET.fromstring
    monkeypatch.setattr(preparation.ET, "fromstring", lambda t: parsed.append(t) or real(t))
    many = "<row r='1' " + " ".join(f"a{n}='v'" for n in range(60)) + "/>"
    with pytest.raises(ValueError, match="structure exceeds"):
        xlsx_content(workbook(many))
    assert all("<row" not in text for text in parsed)


def test_attributes_within_the_cap_are_read(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(preparation, "MAX_ATTRIBUTES", 40)
    assert len(xlsx_content(workbook(row_of(3))).spans) == 3


def test_a_zip_member_name_over_255_characters_is_refused():
    def book(member: str) -> bytes:
        buffer = BytesIO(workbook("<row r='1'/>"))
        with zipfile.ZipFile(buffer, "a") as parts:
            parts.writestr(member, "<x/>")
        return buffer.getvalue()

    xlsx_content(book("xl/" + "a" * 252))
    with pytest.raises(ValueError, match="member name"):
        xlsx_content(book("xl/comments/" + "a" * 250 + ".xml"))


def test_formula_text_is_charged_to_the_text_budget(monkeypatch: pytest.MonkeyPatch):
    cells = "".join(f"<c r='{c}1'><f>1</f><v>1</v></c>" for c in "ABCD")
    raw = workbook(f"<row r='1'>{cells}</row>")
    # each cell's label is 26 characters; its serialized formula (with the namespace) is ~90
    monkeypatch.setattr(preparation, "MAX_TEXT_CHARS", 150)
    with pytest.raises(ValueError, match="text exceeds"):
        xlsx_content(raw)
    monkeypatch.setattr(preparation, "MAX_TEXT_CHARS", 1000)
    assert len(xlsx_content(raw).spans) == 4


def test_a_number_format_id_naming_no_format_is_capped():
    def styles(number_id: str) -> str:
        return f"<cellXfs><xf numFmtId='{number_id}'/></cellXfs>"

    assert xlsx_content(workbook("<row r='1'/>", styles=styles("14"))).spans == ()
    with pytest.raises(ValueError, match="255"):
        xlsx_content(workbook("<row r='1'/>", styles=styles("9" * 300)))
