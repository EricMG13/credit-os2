"""The RV book reader: what the answer key (test_rv_book_answer_key.py) does not cover.

Workbooks are built at test time with openpyxl; nothing is committed and nothing under src/ writes
one."""

from __future__ import annotations

import hashlib
import logging
import os
import sys
import time
import traceback
import zipfile
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from rv_book_workbook import build_rv_book

from deploy_workflow import market_file, rv_book
from deploy_workflow.market_file import MarketFileError
from deploy_workflow.rv_book import (
    ISSUER_HEADERS,
    NO_ISSUER_TABLE,
    READ,
    RvValue,
    merge_last_good,
    parse_rv_book,
    read_rv_book,
)

ONE = datetime(2026, 6, 27, 9, 0)
TWO = datetime(2026, 6, 27, 10, 0)
THREE = datetime(2026, 6, 27, 11, 0)
WRITTEN = [
    "Bloomberg ID" if name == "Bloomberg" else "Ratings" if name == "Rating" else name
    for name in ISSUER_HEADERS
]
SAMPLE = {
    "Company": "Acme",
    "Borrower Name": "Acme Holdings Inc",
    "Bloomberg ID": "SYN1",
    "FIGI": "SYN01ABCDEFG",
    "Ratings": "B1 / B+",
    "Size": 1000,
    "Margin": 300,
    "Maturity": date(2029, 1, 31),
    "Bid": 99.5,
    "Ask": 100.5,
    "Mid YTM": 7.5,
    "Mid 3Y DM": 400,
}


def mini(sheets: dict[str, list[list[Any]]]) -> bytes:
    """A workbook of the given sheets (rows of cell values); a date gets a date format."""
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for r, row in enumerate(rows, 1):
            for c, value in enumerate(row, 1):
                if value is None:
                    continue
                cell = sheet.cell(row=r, column=c, value=value)
                if isinstance(value, date):
                    cell.number_format = "dd-mmm-yy"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def table(*rows: dict[str, Any], header: list[str] | None = None) -> list[list[Any]]:
    head = header or WRITTEN
    return [head, *([row.get(name) for name in head] for row in rows)]


def one_row(**changes: Any) -> bytes:
    return mini({"tab": table({**SAMPLE, **changes})})


@pytest.mark.parametrize("side", [True, False])
def test_loans_reads_sector_and_index_blocks(side: bool):
    head = ["Company", "Borrower Name", "Bloomberg", "FIGI", "Ranking", "Rating", "Maturity", "Bid"]
    row = ["Acme", "Acme Corp", "SYN1", "SYNF1", "1L", "B2", date(2030, 6, 15), 99.5]
    sector = [list(rv_book.SECTOR_AVERAGE_COLUMNS), ["B2", 4, *([None] * 14)]]
    index = [list(rv_book.INDEX_COLUMNS), ["US HY", "JNK"]]
    rows = [head, row]
    aligned = zip(rows, sector, index, strict=True)
    rows = [[*a, None, *b, None, *c] for a, b, c in aligned] if side else [*rows, *sector, *index]
    tab = parse_rv_book(_book(Loans=rows), read_at=ONE).tab("Loans")
    assert len(tab.rows) == len(tab.sector_averages) == len(tab.index_statistics) == 1
    with pytest.raises(MarketFileError, match="missing pricing column"):
        parse_rv_book(_book(Loans=[head[:-1]]), read_at=ONE)


@pytest.mark.parametrize(("column", "kind"), [("FIGI", "figi"), ("Bloomberg ID", "bloomberg_id")])
def test_legacy_merge_deduplicates_case_variant_conflicts(column: str, kind: str):
    first = table({**SAMPLE, "FIGI": None, column: "syn_dup"})
    second = table({**SAMPLE, "FIGI": None, column: "SYN_DUP", "Borrower Name": "Other"})
    current = parse_rv_book(_book(a=first), read_at=TWO)
    assert rv_book.tranche_identity(current.rows()[0]).key == "SYN_DUP"
    merged = merge_last_good(parse_rv_book(_book(b=second), read_at=ONE), current)
    assert merged.notices == (f"Conflicting {kind}: SYN_DUP",)


# --- values ------------------------------------------------------------------------------------


def test_a_percent_formatted_cell_reads_as_the_figure_shown():
    book = Workbook()
    sheet = book.active
    sheet.title = "tab"
    sheet.append(WRITTEN)
    sheet.append([SAMPLE.get(name) for name in WRITTEN])
    cell = sheet.cell(row=2, column=WRITTEN.index("Margin") + 1, value=0.0125)
    cell.number_format = "0.00%"
    buffer = BytesIO()
    book.save(buffer)
    row = parse_rv_book(buffer.getvalue(), read_at=ONE).tab("tab").rows[0]
    assert row.values["Margin"] == RvValue(Decimal("1.25"))


@pytest.mark.parametrize(
    ("written", "number_format", "display", "has_bp_basis"),
    [
        (0.035, "General", RvValue(Decimal("0.035")), False),
        (-0.035, "General", RvValue(Decimal("-0.035")), False),
        (0, "General", RvValue(Decimal(0)), False),
        (400, "General", RvValue(Decimal(400)), True),
        (1, "General", RvValue(Decimal(1)), True),
        (-1, "General", RvValue(Decimal(-1)), True),
        (0.04, "0.00%", RvValue(None, token="4%"), False),
    ],
)
def test_discount_margin_basis_at_one_bp(written, number_format, display, has_bp_basis):
    book = Workbook()
    sheet = book.active
    sheet.append(WRITTEN)
    sheet.append([written if name == "Mid 3Y DM" else SAMPLE.get(name) for name in WRITTEN])
    sheet.cell(row=2, column=WRITTEN.index("Mid 3Y DM") + 1).number_format = number_format
    buffer = BytesIO()
    book.save(buffer)
    (row,) = parse_rv_book(buffer.getvalue(), read_at=ONE).issuer_rows()
    assert row.values["Mid 3Y DM"] == display
    assert row.mid_3y_dm_non_percent is has_bp_basis


def test_text_in_a_numeric_column_is_not_supplied_and_keeps_its_text():
    row = parse_rv_book(one_row(Bid="n/a soon", Ask="1,000"), read_at=ONE).tab("tab").rows[0]
    assert row.values["Bid"] == RvValue(None, token="n/a soon")
    assert row.values["Ask"] == RvValue(None, token="1,000")
    assert not row.values["Bid"].supplied


def test_an_unread_maturity_is_not_supplied_and_keeps_its_text():
    for text in ("soon", "05/03/2025"):  # the second reads as 3 May or 5 March
        row = parse_rv_book(one_row(Maturity=text), read_at=ONE).tab("tab").rows[0]
        assert row.values["Maturity"] == RvValue(None, token=text)


def test_blank_and_formula_without_a_saved_value_are_not_supplied_never_zero():
    row = parse_rv_book(one_row(Bid=None, Ask="=1+1"), read_at=ONE).tab("tab").rows[0]
    assert row.values["Bid"] == RvValue(None)
    assert row.values["Ask"] == RvValue(None)


def test_a_stored_zero_and_the_stored_lexeme_stay_exact():
    row = parse_rv_book(one_row(Bid=0, Ask=100.1), read_at=ONE).tab("tab").rows[0]
    assert row.values["Bid"] == RvValue(Decimal(0))
    assert row.values["Ask"].value == Decimal("100.1")


# --- header results ----------------------------------------------------------------------------


def test_a_repeated_header_reads_repeated_and_no_rows():
    head = [*WRITTEN, "Bid"]
    book = mini({"tab": table({**SAMPLE}, header=head)})
    tab = parse_rv_book(book, read_at=ONE).tab("tab")
    assert tab.result == "header changed: repeated Bid"
    assert tab.rows == ()


@pytest.mark.parametrize(
    ("header", "error"),
    [
        (["Index", "Avg Price", "Avg Price"], "header changed: repeated Avg Price"),
        (["Index", "Currency", "Bid"], "no valid index table"),
        (["Index", "Index ID", "Δ 1D", "Δ1D"], "header changed: repeated Δ1D"),
    ],
)
def test_v2_rejects_invalid_index_headers(header: list[str], error: str) -> None:
    raw = mini({"Loans": table(SAMPLE), "Index & Sector RV": [header]})
    with pytest.raises(MarketFileError, match=f"RV book Index Statistics: {error}"):
        parse_rv_book(raw, read_at=ONE)


def test_v2_prefers_explicit_index_statistics() -> None:
    index = [["Index", "Index ID"]]
    raw = _book(Loans=table(SAMPLE), **{"index-statistics": index, "Index & Sector RV": index})
    book = parse_rv_book(raw, read_at=ONE)
    kinds = [(tab.tab, tab.tab_kind) for tab in book.tabs]
    assert kinds == [("Loans", "loans"), ("Index & Sector RV", "index")]
    assert book.notices == (
        rv_book.CURRENCY_NOTICE,
        "Ignored tab: index-statistics",
        rv_book.GROUP_NOTICE,
    )


def test_a_second_issuer_table_on_a_tab_becomes_a_note():
    rows = [*table(SAMPLE), [None], *table({**SAMPLE, "Company": "Other"})]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.result == READ
    assert [row.line for row in tab.rows] == [2]
    assert tab.notes == ("second issuer table at line 4 not read",)


def test_rows_below_an_empty_line_are_named_as_not_read():
    """R7a M1 (probe p1): the stop at an empty row stays, but says what it left unread."""
    rows = [
        *table(
            {**SAMPLE, "Company": "Alpha", "Borrower Name": "Alpha Holdings"},
            {**SAMPLE, "Company": "Beta", "Borrower Name": "Beta Holdings"},
        ),
        [None],
        *table({**SAMPLE, "Company": "Gamma", "Borrower Name": "Gamma Holdings"})[1:],
    ]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.result == READ
    assert [row.line for row in tab.rows] == [2, 3]
    assert tab.notes == ("rows below empty line 4 not read",)


def test_an_empty_line_with_nothing_below_it_adds_no_note():
    rows = [*table(SAMPLE), [None], [None]]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.result == READ
    assert tab.notes == ()


def test_a_second_table_below_an_empty_line_is_not_also_a_rows_note():
    rows = [*table(SAMPLE), [None], *table({**SAMPLE, "Company": "Other"})]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.notes == ("second issuer table at line 4 not read",)


def test_a_tab_without_a_table_is_no_issuer_table():
    tab = parse_rv_book(mini({"tab": [["just a note"]]}), read_at=ONE).tab("tab")
    assert (tab.result, tab.rows) == (NO_ISSUER_TABLE, ())


def test_a_sector_block_missing_columns_names_them():
    book = mini({"tab": [["Rating", "# Issuers", "Bid"], ["Ba2", 4, 99.5]]})
    block = parse_rv_book(book, read_at=ONE).tab("tab").sector_averages[0]
    assert block.columns == ("Rating", "# Issuers", "Bid")
    assert "Size" in block.missing and "Bid" not in block.missing
    assert block.rows[0]["# Issuers"] == RvValue(Decimal(4))


# --- the file ----------------------------------------------------------------------------------


def test_bytes_that_are_not_a_workbook_raise_market_file_error():
    with pytest.raises(MarketFileError):
        parse_rv_book(b"not a workbook", read_at=ONE)


def test_a_sheet_that_is_not_well_formed_xml_raises_market_file_error():
    source = one_row()
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(source)) as zin, zipfile.ZipFile(out, "w") as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data[: len(data) // 2] + b"<unclosed"
            zout.writestr(item, data)
    with pytest.raises(MarketFileError, match=r"RV book could not be parsed\."):
        parse_rv_book(out.getvalue(), read_at=ONE)


def test_rv_book_imports_nothing_from_xml():
    import ast

    tree = ast.parse(Path(rv_book.__file__).read_text(encoding="utf-8"))
    modules = [
        name
        for node in ast.walk(tree)
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    ]
    assert [m for m in modules if m.split(".")[0] == "xml"] == []


def test_a_file_that_cannot_be_parsed_raises_without_its_path(tmp_path: Path):
    path = tmp_path / "book.xlsx"
    path.write_bytes(b"PK\x03\x04 broken")
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(path, read_at=ONE)
    assert str(tmp_path) not in str(refused.value)


def test_the_size_cap_applies_through_read_rv_book(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    path = build_rv_book(tmp_path / "book.xlsx")
    monkeypatch.setattr(market_file, "MAX_BYTES", 100)
    with pytest.raises(MarketFileError, match="size limit"):
        read_rv_book(path, read_at=ONE)


def test_a_link_is_refused_through_read_rv_book(tmp_path: Path):
    real = build_rv_book(tmp_path / "real.xlsx")
    link = tmp_path / "link.xlsx"
    link.symlink_to(real)
    with pytest.raises(MarketFileError, match="links"):
        read_rv_book(link, read_at=ONE)


def test_a_missing_file_raises_market_file_error(tmp_path: Path):
    with pytest.raises(MarketFileError):
        read_rv_book(tmp_path / "absent.xlsx", read_at=ONE)


def test_a_read_leaves_the_files_bytes_and_times_unchanged(tmp_path: Path):
    path = build_rv_book(tmp_path / "book.xlsx")
    before = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
    read_rv_book(path, read_at=ONE)
    after = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
    assert after == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ["book.xlsx"]


# --- merge -------------------------------------------------------------------------------------


def _book(**sheets: list[list[Any]]) -> bytes:
    return mini(sheets)


def test_merge_without_a_previous_read_is_the_current_read():
    current = parse_rv_book(one_row(), read_at=ONE)
    assert merge_last_good(None, current) is current
    rows = table({**SAMPLE, "Ranking": "1L"})
    previous = parse_rv_book(_book(Loans=rows), read_at=ONE)
    current = parse_rv_book(_book(loans=rows), read_at=TWO)
    assert [tab.tab for tab in merge_last_good(previous, current).tabs] == ["loans"]


def test_a_tab_that_lost_its_table_or_the_sheet_keeps_rows_and_reports_why(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
):
    first = parse_rv_book(_book(a=table(SAMPLE), b=table(SAMPLE), c=table(SAMPLE)), read_at=ONE)
    second = parse_rv_book(_book(a=[["gone"]], c=table(SAMPLE), z=[["new"]]), read_at=TWO)
    with caplog.at_level(logging.WARNING):
        merged = merge_last_good(first, second)
    assert merged.header_changes() == (
        "header changed: a, no issuer table",
        "header changed: b, tab not found",
    )
    for name in "ab":
        assert merged.tab(name).kept and merged.tab(name).rows == first.tab(name).rows
        assert merged.tab(name).rows_read_at == ONE
    assert merged.tab("b").result == "tab not found"
    assert merged.tab("c").kept is False and merged.tab("c").rows_read_at == TWO
    assert merged.tab("z").rows == ()
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 2
    assert "'a'" in warnings[0] and "no issuer table" in warnings[0]
    assert "'b'" in warnings[1] and "tab not found" in warnings[1]
    assert all(str(tmp_path) not in text and ".xlsx" not in text for text in warnings)


def test_kept_rows_carry_their_own_read_time_across_merges():
    first = parse_rv_book(_book(a=table(SAMPLE)), read_at=ONE)
    broken = [["gone"]]
    second = merge_last_good(first, parse_rv_book(_book(a=broken), read_at=TWO))
    third = merge_last_good(second, parse_rv_book(_book(a=broken), read_at=THREE))
    assert third.tab("a").rows == first.tab("a").rows
    assert third.tab("a").rows_read_at == ONE
    assert third.read_at == THREE


def test_a_tab_that_never_had_rows_is_not_kept():
    first = parse_rv_book(_book(a=[["note"]]), read_at=ONE)
    second = parse_rv_book(_book(a=[["note"]]), read_at=TWO)
    merged = merge_last_good(first, second)
    assert merged.tab("a").kept is False and merged.header_changes() == ()


# --- fix round 1: hostile and unusual workbooks, built as raw parts -------------------------------

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
STYLES = (
    f"<styleSheet {NS}><cellXfs>"
    '<xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="10"/></cellXfs></styleSheet>'
)
HEADS = list(ISSUER_HEADERS)


def column(n: int) -> str:
    name = ""
    while n:
        n, rest = divmod(n - 1, 26)
        name = chr(65 + rest) + name
    return name


def text_cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def raw_row(number: int, texts: list[str]) -> str:
    cells = "".join(text_cell(f"{column(i + 1)}{number}", t) for i, t in enumerate(texts) if t)
    return f'<row r="{number}">{cells}</row>'


def raw_book(data: str, *, method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = BytesIO()
    sheets = '<sheets><sheet name="t" sheetId="1" r:id="rId1"/></sheets>'
    rel = '<Relationship Id="rId1" Type="ws" Target="worksheets/sheet1.xml"/>'
    with zipfile.ZipFile(buffer, "w", method) as parts:
        parts.writestr("[Content_Types].xml", "<Types/>")
        parts.writestr("xl/workbook.xml", f"<workbook {NS} {RNS}>{sheets}</workbook>")
        parts.writestr(
            "xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{PACKAGE}">{rel}</Relationships>'
        )
        parts.writestr(
            "xl/worksheets/sheet1.xml", f"<worksheet {NS}><sheetData>{data}</sheetData></worksheet>"
        )
        parts.writestr("xl/styles.xml", STYLES)
    return buffer.getvalue()


def styled_row(letter: str, lexeme: str, style: int) -> bytes:
    body = text_cell("B2", "Acme") + f'<c r="{letter}2" s="{style}"><v>{lexeme}</v></c>'
    return raw_book(raw_row(1, HEADS) + f'<row r="2">{body}</row>')


def first_row(raw: bytes) -> Any:
    return parse_rv_book(raw, read_at=ONE).tab("t").rows[0]


@pytest.mark.parametrize(
    ("letter", "style"), [("N", 1), ("A", 1), ("Q", 1), ("Q", 2), ("L", 2), ("A", 2)]
)
@pytest.mark.parametrize(
    "lexeme", ["1E+999999999999999999", "1E+1000000", "1E+9999999999999999999"]
)
def test_a_huge_exponent_in_a_date_or_percent_cell_is_not_supplied_and_fast(
    letter: str, style: int, lexeme: str
):
    started = time.perf_counter()
    row = first_row(styled_row(letter, lexeme, style))
    assert time.perf_counter() - started < 2
    expected = RvValue(lexeme) if letter == "A" else RvValue(None, token=lexeme)
    assert [v for v in row.values.values() if lexeme in (v.value, v.token)] == [expected]


def test_a_corrupted_lzma_member_raises_market_file_error():
    raw = raw_book(raw_row(1, HEADS), method=zipfile.ZIP_LZMA)
    info = zipfile.ZipFile(BytesIO(raw)).getinfo("xl/worksheets/sheet1.xml")
    at = info.header_offset
    start = at + 30 + int.from_bytes(raw[at + 26 : at + 28], "little")
    start += int.from_bytes(raw[at + 28 : at + 30], "little")
    bad = bytearray(raw)
    for i in range(4):
        bad[start + 9 + i] ^= 0xA5
    with pytest.raises(MarketFileError):
        parse_rv_book(bytes(bad), read_at=ONE)


def test_a_cell_reference_that_is_not_ascii_raises_market_file_error():
    raw = raw_book('<row r="1"><c r="ß1" t="inlineStr"><is><t>x</t></is></c></row>')
    with pytest.raises(MarketFileError):
        parse_rv_book(raw, read_at=ONE)


def test_many_header_rows_with_data_between_each_read_their_own_rows():
    rows = []
    for block in range(1000):
        top = block * 21 + 1
        rows.append(raw_row(top, ["Rating", "# Issuers", "Bid"]))
        rows.extend(raw_row(top + k, ["Ba2", "4", "99.5"]) for k in range(1, 21))
    raw = raw_book("".join(rows))
    tab = parse_rv_book(raw, read_at=ONE).tab("t")
    assert len(tab.sector_averages) == 1000
    assert all(len(block.rows) == 20 for block in tab.sector_averages)


def test_a_very_long_cell_is_not_case_folded_as_a_header_candidate(
    monkeypatch: pytest.MonkeyPatch,
):
    from deploy_vii.inputs import portfolio_export

    lengths: list[int] = []
    original = portfolio_export.folded

    def spy(text: str) -> str:
        lengths.append(len(text))
        return original(text)

    monkeypatch.setattr(portfolio_export, "folded", spy)
    long_cell = "x" * 32_767  # Excel's own limit; the parser refuses a longer cell
    parse_rv_book(raw_book(raw_row(1, [long_cell, "Bid"])), read_at=ONE)
    assert lengths and max(lengths) < 1000


def test_a_block_beside_the_table_does_not_cut_it_short():
    rows = [WRITTEN + [None] * 3]
    for k in range(10):
        rows.append([{**SAMPLE, "Company": f"C{k}"}.get(name) for name in WRITTEN] + [None] * 3)
    rows[5] = rows[5][:-3] + [None, "Index", "Index ID"]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.result == READ and len(tab.rows) == 10
    assert len(tab.index_statistics) == 1


def test_a_kept_tab_that_became_a_peer_layout_is_listed():
    first = parse_rv_book(_book(a=table(SAMPLE)), read_at=ONE)
    peers = [["Group", "Company", "Bloomberg ID", "Loan Type", "Ratings", "Size", "Bid"]]
    current = parse_rv_book(_book(a=peers), read_at=TWO)
    assert (current.tab("a").tab_kind, current.tab("a").rows) == ("legacy_peer", ())
    merged = merge_last_good(first, current)
    assert merged.header_changes() == ("header changed: a, missing Ranking, Maturity",)
    assert merged.tab("a").tab_kind == "legacy_issuer"


def test_a_not_available_token_may_carry_dots_but_not_a_slash():
    dotted = first_row(
        raw_book(
            raw_row(1, HEADS)
            + raw_row(2, ["", "", "", "", "", "", "", "", "", "", "#N/A Requesting Data..."])
        )
    )
    assert dotted.values["Rating"] == RvValue(None, token="#N/A Requesting Data...")
    slashed = one_row(Ratings="#N/A N/A / B-")
    assert parse_rv_book(slashed, read_at=ONE).tab("tab").rows[0].values["Rating"] == RvValue(
        "#N/A N/A / B-"
    )


def test_a_suffix_that_only_casefolds_to_xlsx_is_refused(tmp_path: Path):
    path = tmp_path / "book.xlſx"
    path.write_bytes(b"x")
    with pytest.raises(MarketFileError):
        market_file.validate_rv_book_path(path)


def test_a_hard_linked_workbook_is_refused(tmp_path: Path):
    real = build_rv_book(tmp_path / "real.xlsx")
    twin = tmp_path / "twin.xlsx"
    os.link(real, twin)
    with pytest.raises(MarketFileError, match="links") as refused:
        market_file.validate_rv_book_path(twin)
    assert str(tmp_path) not in str(refused.value)
    with pytest.raises(MarketFileError):
        read_rv_book(twin, read_at=ONE)


def test_a_failed_read_leaves_no_path_in_the_formatted_chain(tmp_path: Path):
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(tmp_path / "absent.xlsx", read_at=ONE)
    assert str(tmp_path) not in "".join(traceback.format_exception(refused.value))


# --- mutation survivors: kept-tab content and the path messages -----------------------------------


def test_a_kept_tab_carries_the_earlier_rows_headers_flag_and_read_time():
    first = parse_rv_book(_book(a=table(SAMPLE)), read_at=ONE)
    second = parse_rv_book(_book(a=[["gone"]]), read_at=TWO)
    kept = merge_last_good(first, second).tab("a")
    assert kept.headers == first.tab("a").headers
    assert dict(kept.headers) and kept.headers["Bloomberg"] == "Bloomberg ID"
    assert kept.rows == first.tab("a").rows and kept.kept is True
    assert kept.rows_read_at == ONE and kept.result == NO_ISSUER_TABLE


def test_the_kept_warning_names_the_tab_and_the_reason_and_no_path(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
):
    first = parse_rv_book(_book(a=table(SAMPLE)), read_at=ONE)
    second = parse_rv_book(_book(a=[["gone"]]), read_at=TWO)
    with caplog.at_level(logging.WARNING):
        merge_last_good(first, second)
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert messages == ["RV book tab 'a' kept its last good rows: no issuer table"]
    assert str(tmp_path) not in messages[0]


def test_the_path_messages_say_what_was_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    plain = tmp_path / "book.csv"
    plain.write_text("x", encoding="utf-8")
    with pytest.raises(MarketFileError) as suffix:
        market_file.validate_rv_book_path(plain)
    assert str(suffix.value) == "Use an XLSX workbook as the RV book."
    real = build_rv_book(tmp_path / "real.xlsx")
    twin = tmp_path / "twin.xlsx"
    os.link(real, twin)
    with pytest.raises(MarketFileError) as linked:
        market_file.validate_rv_book_path(twin)
    assert str(linked.value) == "Market file paths cannot use links."

    def refuse(self: Path) -> os.stat_result:
        raise PermissionError("denied")

    monkeypatch.setattr(market_file, "validate_path", lambda value: Path(value))
    monkeypatch.setattr(Path, "lstat", refuse)
    with pytest.raises(MarketFileError) as unreadable:
        market_file.validate_rv_book_path(real)
    assert str(unreadable.value) == "Market file path could not be read."
    assert unreadable.value.__cause__ is None and unreadable.value.__suppress_context__


# --- fix round 2 ---------------------------------------------------------------------------------


def test_a_million_digit_date_cell_is_not_read_as_a_number_or_a_date():
    from deploy_vii.inputs import portfolio_export

    text = "9" * 1_000_000
    cell = portfolio_export.Cell(text, numeric=True, date_format=True)
    started = time.perf_counter()
    assert rv_book._value("Maturity", cell) == RvValue(None, token=text)
    assert rv_book._value("Company", cell) == RvValue(text)
    assert rv_book._value("Bid", cell) == RvValue(None, token=text)
    assert time.perf_counter() - started < 1
    plain = portfolio_export.Cell(text, numeric=True)
    assert rv_book._value("Bid", plain) == RvValue(None, token=text)
    assert time.perf_counter() - started < 1


def test_a_cell_at_the_excel_text_limit_reads_without_a_number_or_a_date():
    # The parser refuses a longer cell (tests/test_preparation_caps.py); 1,000,000 digits are
    # still covered above through `Cell` directly.
    text = "9" * 32_767
    for letter, expected in (("N", RvValue(None, token=text)), ("A", RvValue(text))):
        row = first_row(styled_row(letter, text, 1))
        found = [v for v in row.values.values() if text in (v.value, v.token)]
        assert found == [expected]


@pytest.mark.parametrize("lexeme", ["1E+400", "1E-330"])
def test_a_percent_cell_outside_the_double_range_is_not_supplied(lexeme: str):
    row = first_row(styled_row("Q", lexeme, 2))
    assert row.values["Δ1D"] == RvValue(None, token=lexeme)


TEXT_COLUMNS = (
    "Company",
    "Borrower Name",
    "Core Business Description",
    "Sub-Sector",
    "Sub-Group",
    "Public/Private",
    "Bloomberg ID",
    "FIGI",
    "Loan Type",
    "Ranking",
    "Ratings",
)


@pytest.mark.parametrize("token", ["#N/A N/A", "#N/A Field Not Applicable", "#NA"])
def test_a_not_available_token_in_any_text_column_is_never_supplied(token: str):
    canonical = {"Bloomberg ID": "Bloomberg", "Ratings": "Rating"}
    for name in TEXT_COLUMNS:
        row = parse_rv_book(one_row(**{name: token}), read_at=ONE).tab("tab").rows[0]
        assert row.values[canonical.get(name, name)] == RvValue(None, token=token), name


@pytest.mark.parametrize("token", ["#N/A N/A", "#N/A Field Not Applicable"])
def test_a_not_available_token_in_a_bics_column_is_never_supplied(token: str):
    heads = [*WRITTEN, "BICS_LEVEL_1_SECTOR_NAME", "BICS_LEVEL_2_INDUSTRY_GROUP_NAME"]
    rows = table({**SAMPLE, heads[-1]: token, heads[-2]: token}, header=heads)
    row = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab").rows[0]
    assert row.values[heads[-1]] == RvValue(None, token=token)
    assert row.values[heads[-2]] == RvValue(None, token=token)


def test_a_slash_keeps_a_not_available_composite_as_text():
    for text in ("#N/A N/A / B-", "#N/A / B-"):
        row = parse_rv_book(one_row(Ratings=text), read_at=ONE).tab("tab").rows[0]
        assert row.values["Rating"] == RvValue(text)


class CountingRows(list):  # type: ignore[type-arg]
    """Rows that count the elements copied out by slicing."""

    copied = 0

    def __getitem__(self, index: Any) -> Any:
        found = super().__getitem__(index)
        if isinstance(index, slice):
            type(self).copied += len(found)
        return found


def header_rows(count: int, spans: int, *, data: int = 0) -> CountingRows:
    from deploy_vii.inputs.portfolio_export import Cell

    width = [Cell("Rating"), Cell("# Issuers"), Cell("")]
    rows = CountingRows()
    for number in range(1, count + 1):
        rows.append((number, [*(cell for _ in range(spans) for cell in width)]))
    for number in range(count + 1, count + data + 1):
        rows.append((number, [Cell("x")]))
    return rows


def work(rows: CountingRows) -> tuple[int, int]:
    """Line events run in rv_book's own code reading the tab, and the elements sliced."""
    lines = 0
    own = rv_book.__file__

    def local(frame: Any, event: str, arg: Any) -> Any:
        nonlocal lines
        lines += event == "line"
        return local

    def trace(frame: Any, event: str, arg: Any) -> Any:
        return local if frame.f_code.co_filename == own else None

    CountingRows.copied = 0
    sys.settrace(trace)
    try:
        rv_book._tab("t", rows, ONE)
    finally:
        sys.settrace(None)
    return lines, CountingRows.copied


@pytest.mark.parametrize(("rows", "spans"), [(200, 1), (20, 50)])
def test_the_header_scan_grows_linearly_with_the_headers_and_copies_no_rows(rows: int, spans: int):
    small, copied_small = work(header_rows(rows, spans))
    double_rows, copied_rows = work(header_rows(rows * 2, spans))
    double_spans, copied_spans = work(header_rows(rows, spans * 2))
    assert copied_small == copied_rows == copied_spans == 0
    assert double_rows < small * 2.5
    assert double_spans < small * 2.5


def test_no_numeric_text_over_the_bound_reaches_a_reader(monkeypatch: pytest.MonkeyPatch):
    from deploy_vii.inputs import portfolio_export

    calls: list[str] = []

    def record(name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> Any:
            calls.append(name)
            raise AssertionError(name)

        return call

    monkeypatch.setattr(portfolio_export, "read_date", record("read_date"))
    monkeypatch.setattr(portfolio_export, "percent_text", record("percent_text"))
    monkeypatch.setattr(rv_book, "Decimal", record("Decimal"))
    for length in (41, 1_000_000):
        text = "9" * length
        for cell in (
            portfolio_export.Cell(text, numeric=True, date_format=True),
            portfolio_export.Cell(text, numeric=True, percent_format=True),
            portfolio_export.Cell(text, numeric=True),
            portfolio_export.Cell(text),
        ):
            assert rv_book._value("Maturity", cell) == RvValue(None, token=text)
            assert rv_book._value("Bid", cell) == RvValue(None, token=text)
    assert calls == []


def test_a_maturity_text_over_the_bound_is_not_parsed_as_a_date(monkeypatch: pytest.MonkeyPatch):
    from deploy_vii.inputs import portfolio_export

    seen: list[str] = []
    monkeypatch.setattr(portfolio_export, "read_date", lambda cell: seen.append(cell.text))
    for length in (41, 1_000_000):
        text = "1" * length
        value = rv_book._value("Maturity", portfolio_export.Cell(text))
        assert value == RvValue(None, token=text)
    assert seen == []
    rv_book._value("Maturity", portfolio_export.Cell("14-Feb-28"))
    assert seen == ["14-Feb-28"]


def test_a_token_with_extra_spaces_is_still_a_token_and_is_kept_as_written():
    text = "#N/A Field  Not Applicable"
    row = parse_rv_book(one_row(Company=text), read_at=ONE).tab("tab").rows[0]
    assert row.values["Company"] == RvValue(None, token=text)


def test_loans_layout_ignores_legacy_tabs_with_broken_index_headers():
    uni_head = [
        "Company",
        "Borrower Name",
        "Bloomberg",
        "FIGI",
        "Ranking",
        "Rating",
        "Maturity",
        "Bid",
    ]
    uni_row = ["Acme", "Acme Corp", "SYN1", "SYNF1", "1L", "B2 / B", date(2030, 6, 15), 99.5]
    idx_head = ["Index", "Avg Price", "YTM"]
    idx_row = ["US HY", 98.5, 6.25]
    bad_index = ["Index", "Avg Price", "Avg Price"]

    # Case 1: lingering legacy index tab alongside Loans + Index & Sector RV
    book1 = parse_rv_book(
        mini(
            {
                "Loans": [uni_head, uni_row],
                "Index & Sector RV": [idx_head, idx_row],
                "old-index": [bad_index, ["Old HY", 99.0, 99.0]],
            }
        ),
        read_at=ONE,
    )
    assert [t.tab for t in book1.tabs] == ["Loans", "Index & Sector RV"]
    assert "Ignored tab: old-index" in book1.notices

    # Case 2: lingering legacy sector tab with broken inline Index block (with Index & Sector RV)
    sw_rows = [
        *table({**SAMPLE}),
        [],
        bad_index,
        ["Old HY", 99.0, 99.0],
    ]
    book2 = parse_rv_book(
        mini(
            {
                "Loans": [uni_head, uni_row],
                "Index & Sector RV": [idx_head, idx_row],
                "software": sw_rows,
            }
        ),
        read_at=ONE,
    )
    assert [t.tab for t in book2.tabs] == ["Loans", "Index & Sector RV"]
    assert "Ignored tab: software" in book2.notices

    # Case 3: lingering legacy sector tab with broken inline Index block (no Index & Sector RV)
    book3 = parse_rv_book(
        mini({"Loans": [uni_head, uni_row], "software": sw_rows}),
        read_at=ONE,
    )
    assert [t.tab for t in book3.tabs] == ["Loans"]
    assert "Ignored tab: software" in book3.notices


def test_book_notices_sanitize_control_characters(monkeypatch: pytest.MonkeyPatch):
    from deploy_vii.inputs import portfolio_export as wb_mod

    uni_head = [
        *("Company", "Borrower Name", "Bloomberg", "FIGI", "Currency"),
        *("Ranking", "Rating", "Maturity", "Bid"),
    ]
    dirty_id = "SYN_DUP\r\nFAKE: note\x85\u2028"
    book = parse_rv_book(
        mini(
            {
                "Loans": [
                    uni_head,
                    [
                        "Acme",
                        "Acme Corp",
                        dirty_id,
                        None,
                        "USD",
                        "1L",
                        "B2 / B",
                        date(2029, 1, 1),
                        99.0,
                    ],
                    [
                        "Beta",
                        "Beta Corp",
                        dirty_id,
                        None,
                        "USD",
                        "1L",
                        "B2 / B",
                        date(2031, 1, 1),
                        98.0,
                    ],
                ]
            }
        ),
        read_at=ONE,
    )
    assert len(book.notices) == 1
    assert all(ch.isprintable() for note in book.notices for ch in note)
    assert "\r" not in book.notices[0] and "\n" not in book.notices[0]

    dirty_title = "old\r\nFake\x1b[31m\x00tab"
    fake_sheets = [
        (
            "Loans",
            [
                (1, [wb_mod.Cell(h) for h in uni_head]),
                (
                    2,
                    [
                        wb_mod.Cell("Acme"),
                        wb_mod.Cell("Acme Corp"),
                        wb_mod.Cell("SYN1"),
                        wb_mod.Cell(""),
                        wb_mod.Cell("USD"),
                        wb_mod.Cell("1L"),
                        wb_mod.Cell("B2 / B"),
                        wb_mod.Cell("2029-01-01"),
                        wb_mod.Cell("99.0", numeric=True),
                    ],
                ),
            ],
        ),
        (dirty_title, [(1, [wb_mod.Cell("other")])]),
    ]
    monkeypatch.setattr(rv_book, "_workbook_rows", lambda _raw: fake_sheets)
    book2 = parse_rv_book(b"unused", read_at=ONE)
    assert len(book2.notices) == 1
    assert book2.notices[0].startswith("Ignored tab: ")
    assert all(ch.isprintable() for note in book2.notices for ch in note)
    assert "\r" not in book2.notices[0] and "\n" not in book2.notices[0]
