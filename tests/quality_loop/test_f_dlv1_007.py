"""Quality loop F-DLV1-007: the Credit Snapshot's market block and its Sources reasons.

Inputs are shaped as the producers write them: the RV sheet's header row is the synthetic fixture
`tests/fixtures/credit_snapshot/SYNTHETIC-rv-worksheet.csv` (the Sector RV columns), and the
refresh receipt is written by `sector_rv_refresh.receipt_json_bytes`, as the launcher writes it.
Synthetic issuer Northbridge Holdings plc; its Term Loan B matures 31-Mar-31 in the CP-1 fixture.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import replace
from pathlib import Path

import credit_snapshot_case as cs
from openpyxl import Workbook, load_workbook
from test_credit_snapshot import LOAN_B, RV_HEADER, ids, rv_file, rv_row, where

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow import sector_rv_refresh as srv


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


def _texts(snapshot: snap.Snapshot) -> list[str]:
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    return [str(v) for sheet in book.worksheets for row in sheet.values for v in row if v]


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
