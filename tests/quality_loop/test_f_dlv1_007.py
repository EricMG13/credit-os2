"""Quality loop F-DLV1-007: desk RV book headers, multi-tab reading, refusals, and withheld gaps.

`Bloomberg` and `Bloomberg ID` are one header to all three readers of the book: Coverage
(`rv_book`), the Credit Snapshot and the Sector RV inspection (owner, D207). Inputs are shaped as
the producers write them: the RV sheet's header row is the synthetic fixture
`tests/fixtures/credit_snapshot/SYNTHETIC-rv-worksheet.csv` (the Sector RV columns), and the
refresh receipt is written by `sector_rv_refresh.receipt_json_bytes`, as the launcher writes it.
Synthetic issuer Northbridge Holdings plc; its Term Loan B matures 31-Mar-31 in the CP-1 fixture.
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from openpyxl import Workbook
from test_cpos_launch import issuer_folder
from test_credit_snapshot import LOAN_B, RV_HEADER, ids, rv_file, rv_row, where
from test_sector_rv_refresh import _context_file

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_payload as payload_mod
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


def _two_tab_book(path: Path) -> tuple[str, Path]:
    book = Workbook()
    first = book.active
    assert first is not None
    first.title = "Chemicals"
    second = book.create_sheet("Industrials")
    other = rv_row("SYN9", "ABCDEFGHIJK9", company="Cobalt Freight plc")
    mine = rv_row("SYN1", "ABCDEFGHIJK1")
    for sheet, row in ((first, other), (second, mine)):
        sheet.append(RV_HEADER)
        sheet.append([row.get(header, "") for header in RV_HEADER])
    book.save(path)
    return path.name, path


def test_second_rv_tab_rows_are_listed(tmp_path: Path) -> None:
    source = _two_tab_book(tmp_path / "rv.xlsx")
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=(source,)))
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    market = {(c.section, c.row, c.column): c.text for c in where(snapshot, "Market identifiers")}
    section = "rv.xlsx [worksheet Industrials]"
    assert market.get((section, "Row 2", "Bloomberg ID")) == "SYN1", market
    assert market.get((section, "Row 2", "FIGI")) == "ABCDEFGHIJK1"
    found = ids(snapshot, LOAN_B)
    assert [(found[k].text, found[k].section) for k in ("FIGI", "Bloomberg ID")] == [
        ("ABCDEFGHIJK1", section),
        ("SYN1", section),
    ]


def _failed_receipt(folder: Path, name: str, reason: str) -> None:
    """The receipt the launcher writes beside a run whose formula workbook failed to refresh (the
    workbook itself is withheld from the pinned sources)."""
    receipt = srv.RefreshReceipt(
        status="failed",
        source_name=name,
        original_sha256=hashlib.sha256(name.encode()).hexdigest(),
        reason=reason,
    )
    check = srv.SectorRvCheck(case_kind="private", refresh_configured=True, workbooks=(receipt,))
    (folder / srv.RECEIPT_FILENAME).write_bytes(srv.receipt_json_bytes(check))


def _leaves(tree: object) -> list[str]:
    """Every string leaf of a payload (or part of one), keys left out."""
    if isinstance(tree, str):
        return [tree]
    if isinstance(tree, dict):
        return [text for item in tree.values() for text in _leaves(item)]
    if isinstance(tree, list):
        return [text for item in tree for text in _leaves(item)]
    return []


def _texts(snapshot: snap.Snapshot) -> list[str]:
    return _leaves(payload_mod.build_payload(snapshot))


def test_market_gap_states_failed_refresh(tmp_path: Path) -> None:
    # No RV sheet among the sources: the failed workbook is withheld from them.
    built = cs.build_case(tmp_path, replace(cs.CASES["full"], sources=()))
    _failed_receipt(built.folder, "sector_rv.xlsx", "down")
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    (gap,) = where(snapshot, "Market identifiers")
    texts = _texts(snapshot)
    assert any("refresh failed" in text for text in texts), (gap.text, gap.written)
    assert "no market data sheet supplied" not in gap.text


def test_failed_book_disclosed_beside_other_sheet(tmp_path: Path) -> None:
    source = rv_file(tmp_path, [rv_row("SYN1", "ABCDEFGHIJK1")])
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=(source,)))
    _failed_receipt(built.folder, "formula_rv.xlsx", "down")
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    assert ids(snapshot, LOAN_B)["Bloomberg ID"].text == "SYN1"  # the CSV rows are listed
    said = [t for t in _texts(snapshot) if "formula_rv.xlsx" in t]
    assert said, "no cell of the workbook names the withheld workbook formula_rv.xlsx"
    assert any("fail" in t.lower() or "withheld" in t.lower() for t in said), said


def test_mixed_valid_and_refused_rv_tabs_surface_market_withheld(tmp_path: Path) -> None:
    book = Workbook()
    first = book.active
    assert first is not None
    first.title = "Chemicals"
    first.append(RV_HEADER)
    mine = rv_row("SYN1", "ABCDEFGHIJK1")
    first.append([mine.get(h, "") for h in RV_HEADER])
    second = book.create_sheet("Industrials")
    bad_head = [*RV_HEADER, "Bloomberg"]
    second.append(bad_head)
    second.append([mine.get(h, "") for h in bad_head])
    path = tmp_path / "rv.xlsx"
    book.save(path)

    built = cs.build_case(
        tmp_path / "case", replace(cs.CASES["full"], sources=(("rv.xlsx", path),))
    )
    run = snap.load_run(built.folder, built.stores.both())
    assert isinstance(run.market, tuple) and len(run.market) == 1
    assert run.market_withheld == snap.MarketGap(
        text=f"market data sheet supplied and not read: {REPEATED}",
        reason=f"rv.xlsx [worksheet Industrials]: {REPEATED}",
    )

    snapshot = snap.gather(run)
    assert ids(snapshot, LOAN_B)["Bloomberg ID"].text == "SYN1"
    (withheld_cell,) = where(snapshot, "Market data withheld")
    assert (withheld_cell.kind, withheld_cell.text) == (
        "gap",
        f"market data sheet supplied and not read: {REPEATED}",
    )
    assert withheld_cell.written == f"rv.xlsx [worksheet Industrials]: {REPEATED}"

    payload = payload_mod.build_payload(snapshot)
    trees_naming_refused = {
        name
        for name, tree in payload.items()
        if any("rv.xlsx" in t or "worksheet Industrials" in t for t in _leaves(tree))
    }
    assert trees_naming_refused == {"sources"}
    drawn = [t for name, tree in payload.items() if name != "sources" for t in _leaves(tree)]
    assert f"market data sheet supplied and not read: {REPEATED}" in drawn


def test_oversized_workbook_with_repeated_header_rv_sheet_is_still_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    raw = _desk_book(tmp_path, *HEADERS).read_bytes()
    monkeypatch.setattr(srv, "MAX_ZIP_MEMBERS", 3)
    with pytest.raises(ValueError, match="ZIP members"):
        srv.inspect_sources({"rv.xlsx": raw}, case_kind="private", refresh_configured=False)


def _raw_xml_sheet_name(sheet_name: str, header: list[str]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Placeholder"
    sheet.append(header)
    buf = io.BytesIO()
    book.save(buf)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "xl/workbook.xml":
                data = data.replace(b'name="Placeholder"', f'name="{sheet_name}"'.encode())
            zout.writestr(info, data)
    return out.getvalue()


def test_worksheet_title_control_characters_are_sanitized_in_refused_and_readiness(
    tmp_path: Path,
) -> None:
    raw = _raw_xml_sheet_name("Tab&#10;Injected", ["Company", "FIGI", *HEADERS])
    insp = srv.inspect_sources({"rv.xlsx": raw}, case_kind="private", refresh_configured=False)
    lines = srv.readiness_lines(insp.as_check())
    assert insp.refused == (f"rv.xlsx [worksheet Tab Injected]: {REPEATED}",)
    assert not any("\n" in entry or "\r" in entry for entry in (*insp.refused, *lines))

    path = tmp_path / "rv.xlsx"
    path.write_bytes(raw)
    built = cs.build_case(
        tmp_path / "case", replace(cs.CASES["full"], sources=(("rv.xlsx", path),))
    )
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    (cell,) = where(snapshot, "Market identifiers")
    assert cell.written == f"rv.xlsx [worksheet Tab Injected]: {REPEATED}"
    assert "\n" not in cell.written and "\r" not in cell.written


def test_failed_refresh_and_refused_sheet_without_readable_sheet_disclose_both(
    tmp_path: Path,
) -> None:
    book = _desk_book(tmp_path, *HEADERS)
    built = cs.build_case(
        tmp_path / "case", replace(cs.CASES["full"], sources=(("rv.xlsx", book),))
    )
    _failed_receipt(built.folder, "formula_rv.xlsx", "down")
    run = snap.load_run(built.folder, built.stores.both())
    assert run.market_withheld is None
    assert isinstance(run.market, snap.MarketGap)
    assert f"market data sheet supplied and not read: {REPEATED}" in run.market.text
    assert snap.REFRESH_FAILED in run.market.text
    assert "rv.xlsx" not in run.market.text and "formula_rv.xlsx" not in run.market.text
    assert f"rv.xlsx [worksheet Chemicals]: {REPEATED}" in run.market.reason
    assert "Sector RV Bloomberg refresh failed: formula_rv.xlsx: down" in run.market.reason
