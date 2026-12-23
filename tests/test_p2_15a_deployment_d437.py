"""D437 row selection, isolated command input, and verification at the cache boundary."""

from __future__ import annotations

import io
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

import pytest
from rv_book_workbook import Formula, _patch, loan_row, v3_book

from deploy_workflow import sector_rv_refresh as srv

_REFRESHER = Path(__file__).resolve().parents[1] / "tools" / "synthetic_work_pc_refresher.py"
_LOANS_PART = "xl/worksheets/sheet1.xml"
_SELECTED = (*range(6, 37), 43)
_FORMULA = 'BDP("SYN Loan","YLD_YTM_MID")'


@pytest.fixture
def book(tmp_path: Path) -> Path:
    loans = [loan_row(row) for row in range(6, 46)]
    loans[0] = loan_row(6, Company="Northbridge Group")
    loans[37] = loan_row(43, **{"Borrower Name": "northbridge  group"})
    path = v3_book(tmp_path / "book.xlsx", loans)
    formulas = {f"T{row}": Formula(_FORMULA, 7.0) for row in range(6, 46)}
    formulas["U6"] = Formula('BDH("SYN Loan","PX_LAST")', 8.0)
    _patch(path, {1: formulas, 2: {"F2": Formula('BDS("SYN Loan","X")', 6.0)}})
    return path


def _prepare(book: Path, refresher: srv.SectorRvRefresher) -> srv.SectorRvCheck:
    return srv.prepare_sources(
        {book.name: book.read_bytes()},
        run_id="synthetic",
        as_of="2026-12-04",
        case_kind="synthetic",
        refresher=refresher,
        issuer_name=" Northbridge Group ",
    )


def test_synthetic_refresh_preserves_all_unrequested_xml(book: Path) -> None:
    check = _prepare(book, srv.WorkPcCommandRefresher([sys.executable, str(_REFRESHER)]))
    [receipt] = check.workbooks
    assert receipt.status == "refreshed", receipt.reason
    assert receipt.row_selective
    assert "outside those rows are unchanged" in srv.instructions(check, "CP-3")
    with ZipFile(book) as original, ZipFile(io.BytesIO(check.snapshots[book.name])) as updated:
        assert original.namelist() == updated.namelist()
        for name in original.namelist():
            before, after = original.read(name), updated.read(name)
            if name != _LOANS_PART:
                assert before == after
                continue
            selected = {f"T{row}".encode() for row in _SELECTED} | {b"U6"}
            expected = before
            for address in selected:
                pattern = rb'(<c r="' + address + rb'"[^>]*><f>[^<]+</f><v>)[78]\.0'
                expected, count = re.subn(pattern, rb"\g<1>9.25", expected)
                assert count == 1, address
            assert after == expected


@pytest.mark.parametrize("change", ["formula", "replaced", "other-sheet", "count"])
def test_scoped_verification_withholds_changed_workbook(book: Path, change: str) -> None:
    class Refresher:
        def refresh(self, request: srv.RefreshRequest, output_path: Path) -> srv.RefresherReply:
            assert request.rows == {"Loans": _SELECTED}
            assert request.bdp_cells == 33
            patches = {1: {f"T{row}": Formula(_FORMULA, 9.25) for row in _SELECTED}}
            if change == "formula":
                patches[1]["T45"] = Formula('BDP("OTHER Loan","YLD_YTM_MID")', 7.0)
            if change == "replaced":
                patches[1]["T45"] = Formula("3+4", 7.0)
            if change == "other-sheet":
                patches[2] = {"F2": Formula('BDS("SYN Loan","X")', 5.0)}
            output_path.write_bytes(book.read_bytes())
            _patch(output_path, patches)
            return srv.RefresherReply(
                True,
                True,
                datetime.now(UTC).isoformat(),
                bdp_cells_refreshed=32 if change == "count" else 33,
            )

    check = _prepare(book, Refresher())
    [receipt] = check.workbooks
    assert receipt.status == "failed"
    assert check.snapshots == {}
    expected = "different Bloomberg cell count" if change == "count" else "outside the request"
    assert expected in receipt.reason


def test_workbook_rows_travel_in_temporary_json(book: Path) -> None:
    title = " LOANS "
    request = srv.RefreshRequest(
        "synthetic",
        book.name,
        book,
        "0" * 64,
        "2026-12-04",
        "2026-12-04T09:00:00Z",
        rows={title: (6, 8)},
        bdp_cells=3,
    )
    with srv._row_command_args(request) as (flag, arg):
        assert flag == "--rows"
        assert title not in arg
        row_file = Path(arg)
        assert json.loads(row_file.read_text(encoding="utf-8")) == {
            "schema": "sector-rv-rows/1",
            "scope": "rows",
            "sheets": [{"sheet": title, "rows": [6, 8]}],
            "bdp_cells": 3,
        }
    assert not row_file.exists()
