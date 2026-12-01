"""Answer key, brief item 13: the RV book path must be a workbook.

A path ending `.csv` in any letter case is refused before anything is read; the same sheets built
into `.xlsx` or `.XLSX` read as item 1 says. Production modules are imported inside the tests so
`-k validate` collects before `rv_book` exists.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest
from rv_book_workbook import build_rv_book

READ_AT = datetime(2026, 6, 27, 9, 0)
COUNTS = {"entertainment": 16, "telecoms": 40, "it-services": 35, "software": 80}


@pytest.mark.parametrize("name", ["book.csv", "book.CSV", "book.Csv"])
def test_validate_refuses_a_csv_path_in_any_case(tmp_path: Path, name: str):
    from deploy_workflow.market_file import MarketFileError, validate_rv_book_path

    path = tmp_path / name
    path.write_text("Company,Borrower Name\nA,B\n", encoding="utf-8")
    with pytest.raises(MarketFileError) as refused:
        validate_rv_book_path(path)
    assert str(tmp_path) not in str(refused.value)


@pytest.mark.parametrize("name", ["book.csv", "book.CSV", "book.Csv"])
def test_read_refuses_a_csv_path_and_reads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
):
    from deploy_workflow.rv_book import read_rv_book

    from deploy_workflow import market_file

    def fail(*args: object, **kwargs: object) -> bytes:
        raise AssertionError("the file was read")

    monkeypatch.setattr(market_file, "_read_bytes", fail)
    path = tmp_path / name
    path.write_text("Company,Borrower Name\nA,B\n", encoding="utf-8")
    with pytest.raises(market_file.MarketFileError):
        read_rv_book(path, read_at=READ_AT)


@pytest.mark.parametrize("name", ["book.xlsx", "book.XLSX"])
def test_validate_accepts_the_workbook_suffix_in_any_case(tmp_path: Path, name: str):
    from deploy_workflow.market_file import validate_rv_book_path

    path = build_rv_book(tmp_path / name)
    assert validate_rv_book_path(path) == path


@pytest.mark.parametrize("name", ["book.xlsx", "book.XLSX"])
def test_the_same_sheets_as_a_workbook_read_as_item_one_says(tmp_path: Path, name: str):
    from deploy_workflow.rv_book import read_rv_book

    read = read_rv_book(build_rv_book(tmp_path / name), read_at=READ_AT)
    assert {tab: len(read.tab(tab).rows) for tab in COUNTS} == COUNTS
    assert len(read.rows()) == 171
