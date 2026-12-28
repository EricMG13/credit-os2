"""The market file module after the cut-over: the RV book's path rules and read-only open.

G-21 (the RV book replaces the flat file) removed the flat reader, so each flat-file intent that
this file pinned is now pinned where the RV book reads it:
- exact notation, blank against zero, the single identity column, an incomplete or repeated
  column layout and cached workbook cells: `tests/test_rv_book.py` (a repeated header reads as
  repeated, `test_a_repeated_header_reads_repeated_and_no_rows`; a read leaves the file's bytes and
  times unchanged, `test_a_read_leaves_the_files_bytes_and_times_unchanged`) and the answer key
  `tests/test_rv_book_answer_key.py`;
- CIK, ticker and name precedence (`match_market_rows`, removed, G-22): the RV matching, pinned by
  `tests/test_rv_matching_answer_key.py` (Borrower Name, Company and alias; no CIK or ticker).
What stays here is the path and the open."""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from rv_book_workbook import build_rv_book

from deploy_workflow.market_file import MarketFileError, validate_path, validate_rv_book_path
from deploy_workflow.rv_book import read_rv_book

READ_AT = datetime(2026, 12, 1, 10, tzinfo=UTC)
XLSX_ONLY = "Use an XLSX workbook as the RV book."


def test_a_damaged_workbook_is_refused_instead_of_publishing_a_partial_read(
    tmp_path: Path,
) -> None:
    # G-21: was a damaged CSV through read_market_file; now a damaged .xlsx through read_rv_book.
    path = build_rv_book((tmp_path / "book.xlsx").resolve())
    path.write_bytes(path.read_bytes()[:200])
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(path, read_at=READ_AT)
    assert str(refused.value) == "RV book could not be parsed."


def test_path_must_be_absolute_regular_xlsx_and_have_no_link_components(tmp_path: Path) -> None:
    # G-21: the names are .xlsx and links are refused through read_rv_book (was read_market_file).
    direct = tmp_path.resolve()
    written = build_rv_book(direct / "book.xlsx")
    linked = direct / "linked.xlsx"
    linked.symlink_to(written)
    elsewhere = direct / "another-directory"
    elsewhere.symlink_to(direct, target_is_directory=True)
    directory = direct / "folder.xlsx"
    directory.mkdir()
    with pytest.raises(MarketFileError, match="absolute"):
        validate_path("book.xlsx")
    with pytest.raises(MarketFileError, match="regular file"):
        validate_path(directory)
    for invalid in (linked, elsewhere / "book.xlsx"):
        with pytest.raises(MarketFileError, match="cannot use links"):
            read_rv_book(invalid, read_at=READ_AT)
    assert validate_path(written) == written


def test_a_hard_linked_workbook_is_refused_at_the_open_as_well_as_the_path(tmp_path: Path) -> None:
    # G-21: P-1 and A-R1b L2: the post-open check also refuses a second hard link.
    real = build_rv_book(tmp_path.resolve() / "book.xlsx")
    os.link(real, tmp_path.resolve() / "twin.xlsx")
    with pytest.raises(MarketFileError) as refused:
        read_rv_book(real, read_at=READ_AT)
    assert str(refused.value) == "Market file paths cannot use links."


@pytest.mark.parametrize("name", ["desk.csv", "DESK.CSV", "desk.txt"])
def test_an_existing_csv_or_other_file_is_refused_by_validate_path(
    tmp_path: Path, name: str
) -> None:
    # G-21: validate_path's .csv branch is gone; only an .xlsx workbook is a market file.
    flat = tmp_path.resolve() / name
    flat.write_text("Instrument\r\nTerm loan B\r\n", encoding="utf-8")
    for check in (validate_path, validate_rv_book_path):
        with pytest.raises(MarketFileError) as refused:
            check(flat)
        assert str(refused.value) == XLSX_ONLY


def test_one_xlsx_rule_serves_both_validators_and_checks_the_suffix_first(tmp_path: Path) -> None:
    # P-9 (one rule, one owner): a suffix that only casefolds to "xlsx" (a long s) is refused by
    # both validators with the same text, before any file is looked at (P-1's order).
    from deploy_workflow.market_file import MarketFileError, validate_path, validate_rv_book_path

    odd = tmp_path / "missing" / "book.xlſx"
    for check in (validate_path, validate_rv_book_path):
        with pytest.raises(MarketFileError) as refused:
            check(odd)
        assert str(refused.value) == "Use an XLSX workbook as the RV book."
