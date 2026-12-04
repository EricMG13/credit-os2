"""Quality loop F-DLV1-007: a desk RV book's identifier column, headed either way.

`Bloomberg` and `Bloomberg ID` are one header to all three readers of the book: Coverage
(`rv_book`), the Credit Snapshot and the Sector RV inspection (owner, D207). Synthetic issuer
Northbridge Holdings plc; its Term Loan B matures 31-Mar-31 in the CP-1 fixture.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from openpyxl import Workbook
from test_credit_snapshot import LOAN_B, ids, rv_row, where

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import rv_book
from deploy_workflow import sector_rv_refresh as srv

HEADERS = ("Bloomberg ID", "Bloomberg")


def _desk_book(directory: Path, *identifier_headers: str) -> Path:
    """One tab holding every issuer header Coverage requires, the identifier column headed as
    given (once per header)."""
    head: list[str] = []
    for name in rv_book.ISSUER_HEADERS:
        if name == "Bloomberg":
            head.extend(identifier_headers)
        else:
            head.append("Size ($Mn)" if name == "Size" else name)
    row = rv_row("SYN1", "ABCDEFGHIJK1")
    row["Bloomberg"] = row["Bloomberg ID"]
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Chemicals"
    sheet.append(head)
    sheet.append([row.get(name, "") for name in head])
    path = directory / "rv.xlsx"
    book.save(path)
    return path


def _snapshot(directory: Path, book: Path) -> snap.Snapshot:
    case = replace(cs.CASES["full"], sources=((book.name, book),))
    built = cs.build_case(directory / "case", case)
    return snap.gather(snap.load_run(built.folder, built.stores.both()))


def _coverage(book: Path) -> rv_book.TabRead:
    return rv_book.parse_rv_book(book.read_bytes(), read_at=datetime(2026, 6, 27)).tab("Chemicals")


def _inspected(book: Path) -> list[tuple[str, tuple[str, ...]]]:
    found = srv.inspect_sources(
        {book.name: book.read_bytes()}, case_kind="private", refresh_configured=False
    )
    return [(each.source_name, each.rv_sheets) for each in found.workbooks]


@pytest.mark.parametrize("header", HEADERS)
def test_bloomberg_header_alias_read_by_snapshot(tmp_path: Path, header: str) -> None:
    book = _desk_book(tmp_path, header)
    (row,) = _coverage(book).rows
    assert row.values["Bloomberg"].value == "SYN1"
    snapshot = _snapshot(tmp_path, book)
    assert ids(snapshot, LOAN_B)["Bloomberg ID"].text == "SYN1"
    market = {(c.row, c.column): c.text for c in where(snapshot, "Market identifiers")}
    assert market.get(("Row 2", "Bloomberg ID")) == "SYN1", market


@pytest.mark.parametrize("header", HEADERS)
def test_bloomberg_header_alias_read_by_sector_rv_inspection(tmp_path: Path, header: str) -> None:
    assert _inspected(_desk_book(tmp_path, header)) == [("rv.xlsx", ("Chemicals",))]


def test_a_tab_with_both_bloomberg_headers_repeats_one_header_for_every_reader(
    tmp_path: Path,
) -> None:
    book = _desk_book(tmp_path, *HEADERS)
    tab = _coverage(book)
    assert (tab.result, tab.rows) == ("header changed: repeated Bloomberg", ())
    assert _inspected(book) == []
    assert "SYN1" not in {c.text for c in where(_snapshot(tmp_path, book), "Market identifiers")}
