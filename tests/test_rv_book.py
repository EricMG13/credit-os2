"""The RV book reader: what the answer key (test_rv_book_answer_key.py) does not cover.

Workbooks are built at test time with openpyxl; nothing is committed and nothing under src/ writes
one."""

from __future__ import annotations

import hashlib
import logging
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook
from rv_book_workbook import build_rv_book

from deploy_workflow import market_file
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


def test_a_second_issuer_table_on_a_tab_becomes_a_note():
    rows = [*table(SAMPLE), [None], *table({**SAMPLE, "Company": "Other"})]
    tab = parse_rv_book(mini({"tab": rows}), read_at=ONE).tab("tab")
    assert tab.result == READ
    assert [row.line for row in tab.rows] == [2]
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
