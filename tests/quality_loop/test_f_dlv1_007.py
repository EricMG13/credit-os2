"""Quality loop F-DLV1-007: the Credit Snapshot's market block and its Sources reasons.

Inputs are shaped as the producers write them: the RV sheet's header row is the synthetic fixture
`tests/fixtures/credit_snapshot/SYNTHETIC-rv-worksheet.csv` (the Sector RV columns), and the
refresh receipt is written by `sector_rv_refresh.receipt_json_bytes`, as the launcher writes it.
Synthetic issuer Northbridge Holdings plc; its Term Loan B matures 31-Mar-31 in the CP-1 fixture.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import credit_snapshot_case as cs
from openpyxl import Workbook
from test_credit_snapshot import LOAN_B, RV_HEADER, ids, rv_file, rv_row, where

from deploy_workflow import credit_snapshot as snap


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
