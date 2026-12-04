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
from test_cpos_launch import issuer_folder
from test_credit_snapshot import LOAN_B, ids, rv_file, rv_row, where
from test_sector_rv_refresh import _context_file

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import rv_book
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.owners.cpos_launch import _readiness, _resume_sector_rv, prepare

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


# A refused sheet is stated as refused (review of D-DLV1-005, M2-1).
REPEATED = "its header row repeats Bloomberg ID (headed Bloomberg ID, Bloomberg)"


def _market(snapshot: snap.Snapshot) -> snap.SnapshotCell:
    (cell,) = where(snapshot, "Market identifiers")
    return cell


def test_the_snapshot_gap_says_a_supplied_sheet_was_refused_and_why(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cell = _market(_snapshot(tmp_path, _desk_book(tmp_path, *HEADERS)))
    assert (cell.kind, cell.text) == ("gap", f"market data sheet supplied and not read: {REPEATED}")
    assert cell.written == f"rv.xlsx [worksheet Chemicals]: {REPEATED}"  # drawn on Sources
    assert [
        r for r in caplog.records if r.levelname == "WARNING" and cell.written in r.getMessage()
    ]


def test_the_snapshot_gap_says_the_same_of_a_csv_repeating_another_column(tmp_path: Path) -> None:
    columns = {"Company": "Company", "Bloomberg ID": "Bloomberg ID", "FIGI": "FIGI", "x": "figi"}
    source = rv_file(tmp_path, [rv_row("SYN1", "ABCDEFGHIJK1")], header=columns)
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=(source,)))
    cell = _market(snap.gather(snap.load_run(built.folder, built.stores.both())))
    why = "its header row repeats FIGI (headed FIGI, figi)"
    assert cell.text == f"market data sheet supplied and not read: {why}"
    assert cell.written == f"rv.csv: {why}"


def test_the_snapshot_gap_is_unchanged_where_no_rv_sheet_was_supplied(tmp_path: Path) -> None:
    built = cs.build_case(tmp_path, replace(cs.CASES["full"], sources=()))
    cell = _market(snap.gather(snap.load_run(built.folder, built.stores.both())))
    assert (cell.text, cell.written) == (snap.NO_MARKET, None)


def test_the_inspection_states_the_refused_sheet_at_run_start(tmp_path: Path) -> None:
    sources = issuer_folder(tmp_path)
    _desk_book(sources, *HEADERS)
    context = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    prepared = prepare(context, sources, tmp_path / "out", config="sol-medium", cap="30")
    said = f"rv.xlsx [worksheet Chemicals]: {REPEATED}"
    assert f"SectorRV: not read as a Sector RV sheet: {said}" in _readiness(prepared, "sol-medium")
    (item,) = [i for i in prepared.expectations if i["id"] == "run:sector-rv-refused"]
    assert (item["outcome"], item["reason"]) == (
        "check",
        f"Supplied sheet not read as a Sector RV sheet: {said}.",
    )


def test_the_inspection_states_nothing_for_a_workbook_that_is_no_rv_sheet(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Company", "Revenue", "Revenue"])
    book.save(tmp_path / "other.xlsx")
    found = srv.inspect_sources(
        {"other.xlsx": (tmp_path / "other.xlsx").read_bytes()},
        case_kind="private",
        refresh_configured=False,
    )
    assert found.as_check() == srv.NOT_APPLICABLE
    assert srv.readiness_lines(found.as_check()) == ()


def test_a_refresh_launch_and_a_resume_carry_the_refused_sheet(tmp_path: Path) -> None:
    book = _desk_book(tmp_path, *HEADERS)
    files = {book.name: book.read_bytes()}
    inspection = srv.inspect_sources(files, case_kind="private", refresh_configured=False)
    refreshed = srv.prepare_sources(files, run_id="r", as_of="2025-03-31", case_kind="private")
    resumed = _resume_sector_rv(tmp_path, inspection, refresh_rv=True)
    assert refreshed.refused == resumed.refused == (f"rv.xlsx [worksheet Chemicals]: {REPEATED}",)
    assert refreshed.workbooks == resumed.workbooks == ()
