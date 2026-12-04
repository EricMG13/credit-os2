"""Edges of the Credit Snapshot quality-loop fixes (D-DLV1-003, 004, 007, 011, 012): what must
stay as it was beside each repaired case. Synthetic inputs; size bounds are patched low."""

from __future__ import annotations

import hashlib
import io
import sys
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import credit_snapshot_case as cs
import pytest
from openpyxl import Workbook, load_workbook
from test_credit_snapshot import RV_HEADER, rv_file, rv_row, where

from deploy_workflow import credit_snapshot as snap
from deploy_workflow import credit_snapshot_workbook as writer
from deploy_workflow import portfolio_workbook as pw
from deploy_workflow import reference_portfolios as rp
from deploy_workflow import sector_rv_refresh as srv
from tools import synthetic_portfolio_workbooks as synth


def _receipt(folder: Path, name: str) -> None:
    receipt = srv.RefreshReceipt(
        status="failed",
        source_name=name,
        original_sha256=hashlib.sha256(name.encode()).hexdigest(),
        reason="down",
    )
    check = srv.SectorRvCheck(case_kind="private", refresh_configured=True, workbooks=(receipt,))
    (folder / srv.RECEIPT_FILENAME).write_bytes(srv.receipt_json_bytes(check))


@pytest.mark.parametrize("beside", [True, False])
def test_failed_refresh_names_the_file_on_sources_only(tmp_path: Path, beside: bool) -> None:
    sources = (rv_file(tmp_path, [rv_row("SYN1", "ABCDEFGHIJK1")]),) if beside else ()
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=sources))
    _receipt(built.folder, "formula_rv.xlsx")
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    said = {
        sheet.title
        for sheet in book.worksheets
        for row in sheet.values
        for value in row
        if value and "formula_rv.xlsx" in str(value)
    }
    assert said == {"Sources"}
    inputs = [str(v) for row in book["Inputs"].values for v in row if v]
    assert sum("Bloomberg refresh failed" in text for text in inputs) == 1


def test_an_unreadable_receipt_is_stated_without_the_run_folder(tmp_path: Path) -> None:
    """An OSError's own text holds the server's path: it must not reach the workbook."""
    built = cs.build_case(tmp_path, replace(cs.CASES["full"], sources=()))
    (built.folder / srv.RECEIPT_FILENAME).mkdir()  # reading a directory raises an OSError
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    texts = [str(v) for sheet in book.worksheets for row in sheet.values for v in row if v]
    assert any("receipt unreadable" in text for text in texts)
    assert not [text for text in texts if str(tmp_path) in text]


def _workbook_after_adapter_failure(tmp_path: Path, stderr: str) -> list[str]:
    """Every text of the workbook of a run whose Sector RV refresh command, run as the launcher
    runs it, exited 1 saying `stderr`."""
    script = tmp_path / "adapter.py"
    script.write_text(f"import sys\nsys.stderr.write({stderr!r})\nsys.exit(1)\n", "utf-8")
    receipt, _ = srv.refresh_workbook(
        "formula_rv.xlsx",
        b"synthetic",
        run_id="r",
        as_of="2026-03-31",
        refresher=srv.WorkPcCommandRefresher((sys.executable, str(script))),
    )
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=()))
    check = srv.SectorRvCheck(case_kind="private", refresh_configured=True, workbooks=(receipt,))
    (built.folder / srv.RECEIPT_FILENAME).write_bytes(srv.receipt_json_bytes(check))
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    return [str(v) for sheet in book.worksheets for row in sheet.values for v in row if v]


@pytest.mark.parametrize(
    ("stderr", "private"),
    [
        ("cannot load /Users/Jane Doe/Bloomberg Add-in/blp.xll", ("Doe", "Add-in", "blp")),
        ("cannot load C:\\Users\\Jane Doe\\AppData\\blp.xll", ("Doe", "AppData", "blp")),
        ("cannot open /Users/jdoe/Quarterly Zzqxbook.xlsx", ("jdoe", "Zzqxbook")),
        ("cannot open file:///Users/jdoe/blp.xll", ("jdoe", "blp")),
    ],
)
def test_an_adapter_message_with_a_path_keeps_every_part_of_it_off_the_workbook(
    tmp_path: Path, stderr: str, private: tuple[str, ...]
) -> None:
    texts = _workbook_after_adapter_failure(tmp_path, stderr)
    assert any("formula_rv.xlsx: refresh failed" in text for text in texts)
    assert not [text for text in texts for part in private if part in text]


@pytest.mark.parametrize("stderr", ["bbg offline", "cell RV!C2 holds fatal token #N/A Review"])
def test_an_adapter_message_without_a_path_is_still_given_on_sources(
    tmp_path: Path, stderr: str
) -> None:
    texts = _workbook_after_adapter_failure(tmp_path, stderr)
    assert any(f"formula_rv.xlsx: {stderr}" in text for text in texts)


def test_no_failed_refresh_draws_no_withheld_block(tmp_path: Path) -> None:
    source = rv_file(tmp_path, [rv_row("SYN1", "ABCDEFGHIJK1")])
    built = cs.build_case(tmp_path / "case", replace(cs.CASES["full"], sources=(source,)))
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    assert where(snapshot, "Market data withheld") == []
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    assert "Market data withheld" not in [v for row in book["Inputs"].values for v in row]


def _xlsx(head: list[str]) -> bytes:
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(head)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _inspect(raw: bytes) -> srv.SectorRvInspection:
    return srv.inspect_sources({"a.xlsx": raw}, case_kind="private", refresh_configured=False)


def test_an_rv_workbook_over_a_bound_is_still_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(srv, "MAX_ZIP_MEMBERS", 3)
    with pytest.raises(ValueError, match="ZIP members"):
        _inspect(_xlsx(list(RV_HEADER)))


def test_a_text_file_named_xlsx_is_not_refused_but_a_damaged_archive_is() -> None:
    assert _inspect(b"Date,Note\n2025-03-31,a schedule\n").workbooks == ()
    with pytest.raises(ValueError, match="invalid OOXML ZIP archive"):
        _inspect(b"PK\x03\x04 damaged")


def test_a_checked_template_beside_an_unreadable_xlsx_is_described_apart() -> None:
    found = pw.check(
        {"fund.xlsx": synth.workbook_bytes(synth.clean()), "prices.xlsx": b"not a zip"},
        pathway="credit_snapshot",
        declared=True,
        run_date=date(2025, 3, 31),
    )
    text = pw.instructions(found, "CP-6", date(2025, 3, 31))
    assert "source `fund.xlsx` is a workbook in the layout of the portfolio template" in text
    assert "source `prices.xlsx` is a workbook" not in text
    assert "Source `prices.xlsx` cannot be read" in text
    assert "more than one portfolio workbook" not in text


@pytest.mark.parametrize(("declared", "eligible"), [(None, ("loan", "bond")), ("bond", ("bond",))])
def test_custom_set_eligibility_follows_what_was_declared(
    tmp_path: Path, declared: rp.AssetType | None, eligible: tuple[str, ...]
) -> None:
    built = cs.build_case(tmp_path, cs.CASES["full"])
    stored = rp.read_portfolio_files(
        {"holdings.csv": b"Borrower,Par,Market Value\nBasil Fictional Ltd,1000000,990000\n"},
        reference=rp.custom("Desk", asset_type=declared),
        stored_at=datetime(2026, 3, 22, 9, 0, tzinfo=UTC),
    )
    built.stores.run.save(stored)
    snapshot = snap.gather(snap.load_run(built.folder, built.stores.both()))
    (view,) = [v for v in snapshot.references if v.key == "custom"]
    assert view.eligible == eligible
    # The Matrix `Type n` cells the eligibility formula counts an instrument's type in.
    book = load_workbook(io.BytesIO(writer.workbook_bytes(snapshot)))
    header = [c.value for c in book["Sources"][1]]
    rows = [
        dict(zip(header, (c.value for c in row), strict=True))
        for row in book["Sources"].iter_rows(min_row=2)
    ]
    mine = [r for r in rows if (r["Block"], r["Row"]) == ("Eligible types", "Desk")]
    types = [book[r["Sheet"]][r["Cell"]].value for r in mine if r["Column"].startswith("Type ")]
    assert types == list(eligible)
    # The only other cell of that block row is the row's own name.
    assert [book[r["Sheet"]][r["Cell"]].value for r in mine if r["Column"][:5] != "Type "] == [
        "Desk"
    ]
