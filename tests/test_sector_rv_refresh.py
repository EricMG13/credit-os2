"""Slice 3 (D-07): Per-run Sector RV Bloomberg refresh adapter tests.

All .xlsx fixtures are synthetic and generated programmatically in tmp_path via openpyxl.
No private workbooks, real issuer data, or screenshot-derived fixtures are committed.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import tempfile
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from canned_r07_tables import current_answer
from openpyxl import Workbook
from rv_book_workbook import loan_row, v3_book
from test_cpos_launch import (
    INSTRUCTION_BUDGET,
    context_file,
    issuer_folder,
)

from deploy_vii.contracts import PATHWAY_MODULES as PRESETS
from deploy_workflow import credit_snapshot as snap
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos import run_handoffs
from deploy_workflow.owners.cpos_launch import LaunchRefused, _readiness, checker, prepare
from deploy_workflow.run_start.submissions import add_file, new, summary


def _context_file(
    tmp_path: Path, pathway: str = "credit_snapshot", *, case_kind: str = "private"
) -> Path:
    path = context_file(tmp_path, pathway)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["run"]["case_kind"] = case_kind
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


RV_HEADERS = [
    "Company",
    "Borrower Name",
    "Bloomberg ID",
    "FIGI",
    "Loan Type",
    "Ranking",
    "Size ($Mn)",
    "Margin",
    "Maturity",
    "As Of",
]


def _save_book(book: Workbook) -> bytes:
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def _formula_rv_bytes(
    *,
    company: str = "Synthetic Credit Co",
    bbg_formula: str = '=BDP("SYN1 Loan", "ID_BB_UNIQUE")',
    margin_formula: str = '=BDH("SYN1 Loan", "PX_LAST", "2025-03-31", "2025-03-31")',
    as_of_cell: str | None = "2025-03-31",
    scope_date: str | None = None,
) -> bytes:
    book = Workbook()
    ws = book.active
    assert ws is not None
    ws.title = "RV"
    ws.append(RV_HEADERS)
    ws.append(
        [
            company,
            company,
            bbg_formula,
            "BBG000SYN001",
            "Term Loan B",
            "First Lien",
            500,
            margin_formula,
            "2030-06-30",
            as_of_cell or "",
        ]
    )
    if scope_date is not None:
        meta = book.create_sheet("Scope")
        meta.append(["Field", "Value"])
        meta.append(["Observation Date", scope_date])
    return _save_book(book)


def _refreshed_rv_bytes(  # noqa: PLR0913 - test fixture builder
    *,
    company: str = "Synthetic Credit Co",
    bbg_id: str = "SYN1_BBG_1",
    figi: str = "BBG000SYN001",
    margin: object = 425,
    as_of_cell: str | None = "2025-03-31",
    scope_date: str | None = None,
    keep_formula_with_cache: tuple[str, str] | None = None,
    extra_rows: list[list[object]] | None = None,
) -> bytes:
    """Build a synthetic refreshed .xlsx (values or OOXML cached formulas)."""
    book = Workbook()
    ws = book.active
    assert ws is not None
    ws.title = "RV"
    ws.append(RV_HEADERS)
    ws.append(
        [
            company,
            company,
            bbg_id,
            figi,
            "Term Loan B",
            "First Lien",
            500,
            margin,
            "2030-06-30",
            as_of_cell or "",
        ]
    )
    for row in extra_rows or ():
        ws.append(row)
    if scope_date is not None:
        meta = book.create_sheet("Metadata")
        meta.append(["Key", "Value"])
        meta.append(["Pricing Date", scope_date])
    raw = _save_book(book)
    if keep_formula_with_cache is None:
        return raw
    formula_expr, cached_val = keep_formula_with_cache
    return _inject_formula_cache(raw, "xl/worksheets/sheet1.xml", "C2", formula_expr, cached_val)


def _rewrite_sheet_cell(
    raw: bytes,
    sheet_xml: str,
    cell_ref: str,
    *,
    cell_type: str,
    value_pair: tuple[str | None, str | None],
) -> bytes:
    """Test helper: replace an OOXML cell's type, optional `<f>`, and optional `<v>`."""
    import xml.etree.ElementTree as ET

    formula_expr, cached_val = value_pair
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ET.register_namespace("", ns)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == sheet_xml:
                root = ET.fromstring(data)
                for c in root.findall(f".//{{{ns}}}c"):
                    if c.get("r") == cell_ref:
                        for child in list(c):
                            c.remove(child)
                        c.set("t", cell_type)
                        if formula_expr is not None:
                            f_el = ET.SubElement(c, f"{{{ns}}}f")
                            f_el.text = formula_expr.lstrip("=")
                        if cached_val is not None:
                            v_el = ET.SubElement(c, f"{{{ns}}}v")
                            v_el.text = cached_val
                        break
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(info, data)
    return out.getvalue()


def _inject_formula_cache(
    raw: bytes, sheet_xml: str, cell_ref: str, formula_expr: str, cached_val: str | None
) -> bytes:
    """Test helper: place a formula + optional cached `<v>` into an OOXML worksheet cell."""
    cell_type = "e" if (cached_val or "").startswith("#NAME") else "str"
    return _rewrite_sheet_cell(
        raw, sheet_xml, cell_ref, cell_type=cell_type, value_pair=(formula_expr, cached_val)
    )


def _inject_error_cell(raw: bytes, cell_ref: str, error_token: str) -> bytes:
    """Test helper: place a typed Excel `t="e"` error cell into sheet1."""
    return _rewrite_sheet_cell(
        raw,
        "xl/worksheets/sheet1.xml",
        cell_ref,
        cell_type="e",
        value_pair=(None, error_token),
    )


def _non_rv_xlsx_bytes() -> bytes:
    book = Workbook()
    ws = book.active
    assert ws is not None
    ws.title = "Summary"
    ws.append(["Metric", "FY2024"])
    ws.append(["Revenue", 1000])
    return _save_book(book)


class _RecordingRefresher:
    def __init__(self, handler) -> None:
        self.calls: list[tuple[srv.RefreshRequest, Path]] = []
        self._handler = handler

    def refresh(self, request: srv.RefreshRequest, output_path: Path) -> srv.RefresherReply:
        self.calls.append((request, output_path))
        return self._handler(request, output_path, len(self.calls))


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# ---------------------------------------------------------------------------
# 1. Two consecutive runs each invoke the independent refresher once
# ---------------------------------------------------------------------------


def test_two_consecutive_runs_each_call_refresher_and_pin_distinct_snapshots(tmp_path: Path):
    src = issuer_folder(tmp_path)
    rv_bytes = _formula_rv_bytes()
    (src / "sector_rv.xlsx").write_bytes(rv_bytes)
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    base_now = datetime.now(UTC)
    timestamps = [
        (base_now + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        (base_now + timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ"),
    ]

    def handler(request: srv.RefreshRequest, output_path: Path, call_no: int) -> srv.RefresherReply:
        assert request.source_path.read_bytes() == rv_bytes
        refreshed = _refreshed_rv_bytes(margin=400 + call_no * 25)
        output_path.write_bytes(refreshed)
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=timestamps[call_no - 1],
            reason=f"refreshed run {call_no}",
            adapter_name="test-work-pc",
        )

    refresher = _RecordingRefresher(handler)

    p1 = prepare(
        ctx,
        src,
        tmp_path / "run-1",
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=refresher,
    )
    p2 = prepare(
        ctx,
        src,
        tmp_path / "run-2",
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=refresher,
    )

    assert len(refresher.calls) == 2
    req1, _ = refresher.calls[0]
    req2, _ = refresher.calls[1]
    assert req1.source_sha256 == req2.source_sha256 == _sha(rv_bytes)
    assert req1.as_of == "2025-03-31"
    assert p1.plan.sources["sector_rv.xlsx"].sha256 != p2.plan.sources["sector_rv.xlsx"].sha256
    assert p1.plan.sources["sector_rv.xlsx"].path.startswith("inputs/")
    assert p2.plan.sources["sector_rv.xlsx"].path.startswith("inputs/")
    assert (tmp_path / "run-1" / p1.plan.sources["sector_rv.xlsx"].path).is_file()
    assert (tmp_path / "run-2" / p2.plan.sources["sector_rv.xlsx"].path).is_file()
    r1 = srv.load_receipt(tmp_path / "run-1" / "sector-rv-refresh.json")
    r2 = srv.load_receipt(tmp_path / "run-2" / "sector-rv-refresh.json")
    assert r1[0].refreshed_at == timestamps[0]
    assert r2[0].refreshed_at == timestamps[1]
    assert r1[0].snapshot_sha256 != r2[0].snapshot_sha256


# ---------------------------------------------------------------------------
# 2. Failed refresh withholds stale workbook, surfaces gap, & completes run
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "failure_mode",
    [
        "reply_false",
        "reset_unconfirmed",
        "missing_output",
        "identical_bytes",
        "stale_timestamp",
        "fatal_requesting_data",
        "missing_formula_cache",
        "fatal_name_error",
    ],
)
def test_failed_refresh_withholds_stale_workbook_under_all_failure_modes(
    tmp_path: Path, failure_mode: str
):
    src = issuer_folder(tmp_path)
    rv_bytes = _formula_rv_bytes()
    (src / "sector_rv.xlsx").write_bytes(rv_bytes)
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def handler(  # noqa: PLR0911 - parameterized failure fixture builder
        request: srv.RefreshRequest, output_path: Path, _n: int
    ) -> srv.RefresherReply:
        now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        if failure_mode == "reply_false":
            return srv.RefresherReply(
                ok=False, reset_confirmed=False, refreshed_at=None, reason="Excel crashed"
            )
        if failure_mode == "reset_unconfirmed":
            output_path.write_bytes(_refreshed_rv_bytes())
            return srv.RefresherReply(
                ok=True, reset_confirmed=False, refreshed_at=now_iso, reason="no reset"
            )
        if failure_mode == "missing_output":
            return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=now_iso)
        if failure_mode == "identical_bytes":
            output_path.write_bytes(rv_bytes)
            return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=now_iso)
        if failure_mode == "stale_timestamp":
            output_path.write_bytes(_refreshed_rv_bytes())
            stale = (datetime.now(UTC) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
            return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=stale)
        if failure_mode == "fatal_requesting_data":
            output_path.write_bytes(_refreshed_rv_bytes(bbg_id="#N/A Requesting Data..."))
            return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=now_iso)
        if failure_mode == "missing_formula_cache":
            output_path.write_bytes(
                _refreshed_rv_bytes(
                    keep_formula_with_cache=('BDP("SYN1 Loan", "ID_BB_UNIQUE")', None)
                )
            )
            return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=now_iso)
        output_path.write_bytes(
            _refreshed_rv_bytes(
                keep_formula_with_cache=('BDP("SYN1 Loan", "ID_BB_UNIQUE")', "#NAME?")
            )
        )
        return srv.RefresherReply(ok=True, reset_confirmed=True, refreshed_at=now_iso)

    out = tmp_path / "out"
    prepared = prepare(
        ctx,
        src,
        out,
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=_RecordingRefresher(handler),
    )

    assert "sector_rv.xlsx" not in prepared.plan.sources
    assert all(doc["source"] != "sector_rv.xlsx" for doc in prepared.documents)
    receipts = srv.load_receipt(out / "sector-rv-refresh.json")
    assert len(receipts) == 1
    assert receipts[0].status == "failed"
    assert receipts[0].snapshot_sha256 is None

    for mod in ("CP-0", "CP-3", "CP-6"):
        text = (out / "instructions" / f"{mod}.md").read_text(encoding="utf-8")
        assert "withheld" in text.lower()
        assert "## Gaps" in text

    # credit_snapshot._market_sheets sees failed sector-rv-refresh.json and returns MarketGap
    pin_dict = {k: {"path": v.path, "sha256": v.sha256} for k, v in prepared.plan.sources.items()}
    market = snap._market_sheets(out, pin_dict)
    assert isinstance(market, snap.MarketGap)
    assert "Sector RV Bloomberg refresh failed:" in market.reason
    assert any(i["id"] == "run:sector-rv-failed" for i in prepared.expectations)
    assert "FAILED" in _readiness(prepared, "sol-medium")


def test_failed_refresh_refuses_when_no_other_issuer_source_remains(tmp_path: Path):
    src = tmp_path / "only_rv"
    src.mkdir()
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def handler(_req, _out, _n):
        return srv.RefresherReply(ok=False, reset_confirmed=False, refreshed_at=None, reason="down")

    with pytest.raises(LaunchRefused, match="Sector RV Bloomberg refresh failed"):
        prepare(
            ctx,
            src,
            tmp_path / "out",
            config="sol-medium",
            cap="30",
            refresh_rv=True,
            rv_refresher=_RecordingRefresher(handler),
        )


def test_failed_refresh_allows_end_to_end_cpos_run_handoffs_to_complete(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "lite_credit_assessment", case_kind="private")
    out = tmp_path / "out"

    def handler(_req, _out, _n):
        return srv.RefresherReply(
            ok=False, reset_confirmed=False, refreshed_at=None, reason="Bloomberg timeout"
        )

    prepared = prepare(
        ctx,
        src,
        out,
        config="sol-medium",
        cap="20",
        refresh_rv=True,
        rv_refresher=_RecordingRefresher(handler),
    )
    assert "sector_rv.xlsx" not in prepared.plan.sources
    cp0_text = (out / "instructions" / "CP-0.md").read_text(encoding="utf-8")
    assert "Bloomberg timeout" in cp0_text

    plan = json.loads((out / "workflow.json").read_text(encoding="utf-8"))
    plan["execution"] = "synthetic"
    plan["provider_cap_usd"] = "0"
    syn_manifest = out / "synthetic.json"
    syn_manifest.write_text(json.dumps(plan), encoding="utf-8")
    routes = list(prepared.plan.layout.routes)

    def execute(task) -> bytes:
        ctx_dict = {
            "module_id": task.module_id,
            "run": {"pathway": prepared.plan.run.pathway},
            "sources": {n: _sha(raw) for n, raw in task.sources.items()},
            "handoffs": {m: {"sha256": _sha(raw)} for m, raw in task.handoffs.items()},
        }
        return current_answer(ctx_dict, routes).encode("utf-8")

    delivered = run_handoffs(
        syn_manifest,
        out,
        execute=execute,
        check=checker(prepared.layout),
    )
    assert delivered.is_file()


# ---------------------------------------------------------------------------
# 3. Partial per-security gaps (#N/A N/A etc.) + observation date separation
# ---------------------------------------------------------------------------


def test_partial_benign_vendor_gaps_pin_snapshot_and_separate_dates(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "out"
    fixed_now = datetime(2026, 11, 28, 12, 30, 0, tzinfo=UTC)

    def handler(request: srv.RefreshRequest, output_path: Path, _n: int) -> srv.RefresherReply:
        # Workbook explicitly has NO As Of / Scope date; observation_dates must stay empty,
        # NEVER substituted with refreshed_at!
        raw = _refreshed_rv_bytes(
            margin="#N/A N/A",
            as_of_cell=None,
            extra_rows=[
                [
                    "Peer Two",
                    "Peer Two",
                    "SYN2_BBG",
                    "BBG000SYN002",
                    "Term Loan B",
                    "First Lien",
                    300,
                    "#N/A Field Not Applicable",
                    "2031-01-15",
                    "",
                ]
            ],
        )
        output_path.write_bytes(raw)
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=fixed_now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            reason="ok",
            adapter_name="work-pc",
        )

    # First verify direct prepare_sources with injected clock and no date cells
    check = srv.prepare_sources(
        {"sector_rv.xlsx": _formula_rv_bytes()},
        run_id="run-1",
        as_of="2025-03-31",
        case_kind="private",
        refresher=_RecordingRefresher(handler),
        clock=lambda: fixed_now,
    )
    receipt = check.workbooks[0]
    assert receipt.status == "refreshed"
    assert receipt.refreshed_at == "2026-11-28T12:30:00Z"
    assert receipt.observation_dates == ()
    assert ("RV!H2", "#N/A N/A") in receipt.unresolved_cells
    assert ("RV!H3", "#N/A Field Not Applicable") in receipt.unresolved_cells

    # Now verify with an explicit Scope/As Of date + cpos_launch wiring
    def dated_handler(
        request: srv.RefreshRequest, output_path: Path, _n: int
    ) -> srv.RefresherReply:
        raw = _refreshed_rv_bytes(
            margin="#N/A N/A",
            as_of_cell="2025-03-28",
            scope_date="2025-03-27",
        )
        output_path.write_bytes(raw)
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            reason="ok",
        )

    prepared = prepare(
        ctx,
        src,
        out,
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=_RecordingRefresher(dated_handler),
    )
    assert "sector_rv.xlsx" in prepared.plan.sources
    loaded = srv.load_receipt(out / "sector-rv-refresh.json")
    assert loaded[0].observation_dates == ("2025-03-27", "2025-03-28")
    assert loaded[0].refreshed_at not in loaded[0].observation_dates
    assert ("RV!H2", "#N/A N/A") in loaded[0].unresolved_cells
    for mod in ("CP-0", "CP-3"):
        text = (out / "instructions" / f"{mod}.md").read_text(encoding="utf-8")
        assert "RV!H2" in text
        assert "#N/A N/A" in text
        assert "2025-03-27" in text
    assert any(i["id"] == "run:sector-rv-refreshed" for i in prepared.expectations)
    assert "refreshed at" in _readiness(prepared, "sol-medium")


def test_all_gap_cells_with_zero_resolved_values_fails_closed(tmp_path: Path):
    now = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)

    def all_gaps(_req, output_path: Path, _n: int) -> srv.RefresherReply:
        book = Workbook()
        ws = book.active
        assert ws is not None
        ws.title = "RV"
        ws.append(RV_HEADERS)
        ws.append(["#N/A N/A"] * len(RV_HEADERS))
        output_path.write_bytes(_save_book(book))
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    check = srv.prepare_sources(
        {"sector_rv.xlsx": _formula_rv_bytes()},
        run_id="r",
        as_of="2025-03-31",
        case_kind="private",
        refresher=_RecordingRefresher(all_gaps),
        clock=lambda: now,
    )
    assert check.workbooks[0].status == "failed"
    assert "sector_rv.xlsx" not in check.snapshots


# ---------------------------------------------------------------------------
# 4. Resume reuses pinned snapshot & receipt without calling refresher again
# ---------------------------------------------------------------------------


def test_resume_reuses_snapshot_without_calling_refresher_and_detects_tampering(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "out"

    def handler(_req, output_path: Path, _n: int) -> srv.RefresherReply:
        output_path.write_bytes(_refreshed_rv_bytes(margin=415))
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            reason="ok",
        )

    refresher = _RecordingRefresher(handler)
    first = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )
    assert len(refresher.calls) == 1

    second = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )
    assert len(refresher.calls) == 1  # Never called a second time on resume!
    assert second.plan.sources["sector_rv.xlsx"] == first.plan.sources["sector_rv.xlsx"]

    # Tamper with pinned snapshot -> LaunchRefused
    snap_path = out / first.plan.sources["sector_rv.xlsx"].path
    snap_path.write_bytes(b"tampered")
    with pytest.raises(LaunchRefused, match="tampered|missing"):
        prepare(
            ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
        )


def test_offline_prepared_folder_refuses_live_resume_without_refresh(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "out"

    prepare(ctx, src, out, config="sol-medium", cap="30", refresh_rv=False)
    with pytest.raises(LaunchRefused, match="offline"):
        prepare(ctx, src, out, config="sol-medium", cap="30", refresh_rv=True)


# ---------------------------------------------------------------------------
# 5. Offline prepare & run_start/submissions.py NEVER trigger refresher
# ---------------------------------------------------------------------------


def test_offline_prepare_and_submissions_summary_never_trigger_refresher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    def boom(*_args, **_kwargs):
        raise AssertionError("WorkPcCommandRefresher must NEVER run offline or during summary")

    monkeypatch.setattr(srv.WorkPcCommandRefresher, "refresh", boom)
    monkeypatch.setenv(srv.REFRESH_CMD_ENV, json.dumps([sys.executable, "-c", "pass"]))

    # 5a. Offline prepare with formula-bearing RV workbook
    src = issuer_folder(tmp_path)
    formula_rv = _formula_rv_bytes()
    (src / "sector_rv.xlsx").write_bytes(formula_rv)
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    prepared = prepare(ctx, src, tmp_path / "offline-out", config="sol-medium", cap="30")
    assert any(i["id"] == "run:sector-rv-pending-refresh" for i in prepared.expectations)
    pending_item = next(
        i for i in prepared.expectations if i["id"] == "run:sector-rv-pending-refresh"
    )
    assert "configured" in pending_item["reason"].lower()

    # 5b. submissions.summary with formula-bearing workbook (unconfigured vs configured)
    with tempfile.TemporaryDirectory(prefix="ib", dir="/tmp") as short_root:
        layout = ensure_layout(Path(short_root))
        sid = new(layout)
        for path in sorted(src.rglob("*")):
            if path.is_file():
                raw = path.read_bytes()
                add_file(layout, sid, path.name, io.BytesIO(raw), len(raw))
        answers = {
            "context": json.loads(ctx.read_text(encoding="utf-8")),
            "modules": [],
            "max_turns": 32,
            "level": "basic",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Ana L",
        }
        monkeypatch.delenv(srv.REFRESH_CMD_ENV, raising=False)
        got_unconfigured = summary(layout, sid, answers)
        assert got_unconfigured["error"] == ""
        assert any(
            i["id"] == "run:sector-rv-pending-refresh" and "not configured" in i["reason"].lower()
            for i in got_unconfigured["items"]
        )

        # 5c. submissions.summary with values-only replay fixture on live (non-synthetic) case
        sid2 = new(layout)
        for path in sorted(issuer_folder(tmp_path / "replay").rglob("*")):
            if path.is_file():
                raw = path.read_bytes()
                add_file(layout, sid2, path.name, io.BytesIO(raw), len(raw))
        replay = _refreshed_rv_bytes()
        add_file(layout, sid2, "replay_rv.xlsx", io.BytesIO(replay), len(replay))
        got_replay = summary(layout, sid2, answers)
        assert got_replay["error"] == ""
        assert any(i["id"] == "run:sector-rv-replay-fixture" for i in got_replay["items"])


# ---------------------------------------------------------------------------
# 6. Prepare refusal writes nothing
# ---------------------------------------------------------------------------


def test_prepare_refusal_writes_nothing(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "refused-out"

    def handler(_req, output_path: Path, _n: int) -> srv.RefresherReply:
        output_path.write_bytes(_refreshed_rv_bytes())
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    with pytest.raises(LaunchRefused, match="--cap"):
        prepare(
            ctx,
            src,
            out,
            config="sol-medium",
            cap="0.01",
            refresh_rv=True,
            rv_refresher=_RecordingRefresher(handler),
        )

    assert not out.exists()


# ---------------------------------------------------------------------------
# 7. WorkPcCommandRefresher security, subprocess flags, timeout, & sanitization
# ---------------------------------------------------------------------------


def test_work_pc_command_refresher_executes_and_enforces_security_guards(tmp_path: Path):
    script = tmp_path / "fake_work_pc.py"
    script.write_text(
        """
import argparse, datetime, json, os, pathlib, stat, sys
p = argparse.ArgumentParser()
p.add_argument("--input", required=True)
p.add_argument("--output", required=True)
p.add_argument("--run-id", required=True)
p.add_argument("--as-of", required=True)
p.add_argument("--mode", default="ok")
args = p.parse_args()
now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
if args.mode == "sleep":
    import time; time.sleep(5)
if args.mode == "nonzero":
    sys.stderr.write(r"Failed at C:\\Users\\Alice\\Desktop\\rv.xlsx\\n")
    sys.exit(2)
if args.mode == "nonutf8":
    sys.stderr.buffer.write(b"\\x93bad\\x94\\n")
    sys.exit(2)
if args.mode == "badjson":
    print("not-json")
    sys.exit(0)
if args.mode == "symlink":
    target = pathlib.Path(args.input)
    pathlib.Path(args.output).symlink_to(target)
    print(json.dumps({"ok": True, "reset_confirmed": True, "refreshed_at": now_iso}))
    sys.exit(0)
if args.mode == "manyzip":
    import zipfile
    with zipfile.ZipFile(args.output, "w") as zf:
        for i in range(2005):
            zf.writestr(f"xl/extra_{i}.xml", "<x/>")
    print(json.dumps({"ok": True, "reset_confirmed": True, "refreshed_at": now_iso}))
    sys.exit(0)
# Normal ok mode: verify input is read-only and copy payload provided in env
mode = stat.S_IMODE(os.stat(args.input).st_mode)
if mode & 0o222 != 0:
    sys.stderr.write(f"staged input must be read-only, got {oct(mode)}\\n")
    sys.exit(3)
data = pathlib.Path(os.environ["GOOD_XLSX"]).read_bytes()
pathlib.Path(args.output).write_bytes(data)
print(json.dumps({
    "ok": True,
    "reset_confirmed": True,
    "refreshed_at": now_iso,
    "note": r"Refreshed from \\\\fileserver\\credit\\rv.xlsx and /Users/alice/rv.xlsx" + "\\x07",
}))
""",
        encoding="utf-8",
    )
    good_file = tmp_path / "good.xlsx"
    good_file.write_bytes(_refreshed_rv_bytes())
    os.environ["GOOD_XLSX"] = str(good_file)
    try:
        # 7a. Valid command via default_refresher JSON array
        cmd_json = json.dumps([sys.executable, str(script)])
        refresher = srv.default_refresher({srv.REFRESH_CMD_ENV: cmd_json})
        assert isinstance(refresher, srv.WorkPcCommandRefresher)
        check = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r1",
            as_of="2025-03-31",
            case_kind="private",
            refresher=refresher,
        )
        r = check.workbooks[0]
        assert r.status == "refreshed"
        assert "fileserver" not in r.reason
        assert "/Users/alice" not in r.reason
        assert "\x07" not in r.reason
        assert len(r.reason) <= 240

        # 7b. Timeout
        timed = srv.WorkPcCommandRefresher(
            [sys.executable, str(script), "--mode", "sleep"], timeout_s=0.2
        )
        c_timeout = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r2",
            as_of="2025-03-31",
            case_kind="private",
            refresher=timed,
        )
        assert c_timeout.workbooks[0].status == "failed"
        assert "timed out" in c_timeout.workbooks[0].reason.lower()

        # 7c. Non-zero exit scrubs local Windows paths
        nonzero = srv.WorkPcCommandRefresher([sys.executable, str(script), "--mode", "nonzero"])
        c_nz = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r3",
            as_of="2025-03-31",
            case_kind="private",
            refresher=nonzero,
        )
        assert c_nz.workbooks[0].status == "failed"
        assert "Alice" not in c_nz.workbooks[0].reason

        # 7d. Malformed JSON fails closed
        badjson = srv.WorkPcCommandRefresher([sys.executable, str(script), "--mode", "badjson"])
        c_bj = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r4",
            as_of="2025-03-31",
            case_kind="private",
            refresher=badjson,
        )
        assert c_bj.workbooks[0].status == "failed"

        # 7e. Symlink output rejected
        symlink_ref = srv.WorkPcCommandRefresher([sys.executable, str(script), "--mode", "symlink"])
        c_sym = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r5",
            as_of="2025-03-31",
            case_kind="private",
            refresher=symlink_ref,
        )
        assert c_sym.workbooks[0].status == "failed"
        assert "symlink" in c_sym.workbooks[0].reason.lower()

        # 7f. Too many ZIP members (> 2,000) rejected BEFORE xlsx_content
        manyzip = srv.WorkPcCommandRefresher([sys.executable, str(script), "--mode", "manyzip"])
        c_mz = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r6",
            as_of="2025-03-31",
            case_kind="private",
            refresher=manyzip,
        )
        assert c_mz.workbooks[0].status == "failed"
        assert "2,000" in c_mz.workbooks[0].reason or "2000" in c_mz.workbooks[0].reason

        # 7g. Non-UTF-8 stderr never crashes prepare_sources
        nonutf8 = srv.WorkPcCommandRefresher([sys.executable, str(script), "--mode", "nonutf8"])
        c_nu = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r7",
            as_of="2025-03-31",
            case_kind="private",
            refresher=nonutf8,
        )
        assert c_nu.workbooks[0].status == "failed"
        assert "bad" in c_nu.workbooks[0].reason
    finally:
        os.environ.pop("GOOD_XLSX", None)


def test_default_refresher_fails_closed_when_unset_or_malformed():
    unset = srv.default_refresher({})
    bad_json = srv.default_refresher({srv.REFRESH_CMD_ENV: '["unterminated'})
    empty_list = srv.default_refresher({srv.REFRESH_CMD_ENV: "[]"})
    for refresher in (unset, bad_json, empty_list):
        check = srv.prepare_sources(
            {"sector_rv.xlsx": _formula_rv_bytes()},
            run_id="r",
            as_of="2025-03-31",
            case_kind="private",
            refresher=refresher,
        )
        assert check.workbooks[0].status == "failed"


def test_verify_refreshed_workbook_rejects_oversized_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(srv, "MAX_BYTES", 128)
    big = tmp_path / "big.xlsx"
    big.write_bytes(b"PK\x03\x04" + b"x" * 256)
    now = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)
    receipt, data = srv.verify_refreshed_workbook(
        source_name="rv.xlsx",
        original_sha256="0" * 64,
        requested_at=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        output_path=big,
        reply=srv.RefresherReply(
            ok=True, reset_confirmed=True, refreshed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ")
        ),
    )
    assert receipt.status == "failed"
    assert data is None
    assert "limit" in receipt.reason.lower() or "size" in receipt.reason.lower()


# ---------------------------------------------------------------------------
# 8. Pure offline inspection & INSTRUCTION_BUDGET unaffected
# ---------------------------------------------------------------------------


def test_inspect_sources_classifies_formula_vs_replay_and_skips_non_rv():
    inspection = srv.inspect_sources(
        {
            "formula_rv.xlsx": _formula_rv_bytes(bbg_formula='=_xlfn.BQL("X", "Y")'),
            "replay_rv.xlsx": _refreshed_rv_bytes(),
            "other.xlsx": _non_rv_xlsx_bytes(),
            "notes.txt": b"plain text",
        },
        case_kind="private",
        refresh_configured=False,
    )
    by_name = {b.source_name: b for b in inspection.workbooks}
    assert set(by_name) == {"formula_rv.xlsx", "replay_rv.xlsx"}
    assert by_name["formula_rv.xlsx"].has_bloomberg_formulas is True
    assert by_name["formula_rv.xlsx"].classification == "formula_bearing"
    assert by_name["replay_rv.xlsx"].has_bloomberg_formulas is False
    assert by_name["replay_rv.xlsx"].classification == "replay_fixture"


def _banner_rv_bytes(header_row: int) -> bytes:
    """An RV sheet with headers on `header_row`, under a `Date` banner on row 2 (row 1 blank)."""
    book = Workbook()
    ws = book.active
    assert ws is not None
    ws.title = "RV"
    if header_row > 1:
        ws.cell(row=2, column=1, value="Date")
        ws.cell(row=2, column=2, value="2025-03-31")
    for col, head in enumerate(RV_HEADERS, 1):
        ws.cell(row=header_row, column=col, value=head)
    ws.cell(row=header_row + 1, column=1, value="Synthetic Credit Co")
    ws.cell(row=header_row + 1, column=2, value="Synthetic Credit Co")
    return _save_book(book)


def test_ak_f9_the_rv_header_is_found_by_search_not_taken_from_the_first_row():
    """AK-F9: a `Date` banner on row 2 and the RV header on row 5 gives header row 5; a row-1
    header still gives 1. Credit Snapshot reads the same sheet from the same row."""
    banner, plain = _banner_rv_bytes(5), _banner_rv_bytes(1)
    assert srv._rv_header_rows(banner) == {"RV": 5}
    assert srv._rv_header_rows(plain) == {"RV": 1}
    inspected = srv.inspect_sources(
        {"banner.xlsx": banner}, case_kind="private", refresh_configured=False
    )
    assert [b.rv_sheets for b in inspected.workbooks] == [("RV",)]
    tabs = snap._source_rows(banner)
    assert [tab for tab, _ in tabs] == ["RV"]
    sheet = snap.market_sheet("banner.xlsx", "0" * 64, tabs[0][1], tab="RV")
    assert sheet is not None
    assert len(sheet.rows) == 1


def test_instruction_budget_unaffected_without_rv_workbook(tmp_path: Path):
    assert srv.instructions(srv.NOT_APPLICABLE, "CP-0") == ""
    assert srv.instructions(srv.NOT_APPLICABLE, "CP-3") == ""
    assert srv.instructions(srv.NOT_APPLICABLE, "CP-6") == ""
    assert set(INSTRUCTION_BUDGET) == set(PRESETS)
    # Spot check a pathway with CP-0, CP-3, CP-6
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="synthetic")
    prepared = prepare(
        ctx, issuer_folder(tmp_path), tmp_path / "out", config="sol-medium", cap="30"
    )
    assert prepared.sector_rv == srv.NOT_APPLICABLE
    total = sum(
        (tmp_path / "out" / "instructions" / f"{m}.md").stat().st_size
        for m in prepared.ordered
        if m != "CP-8"
    )
    # The shared ceiling is in characters. On this fixture its 1,684,055 characters occupy
    # 1,689,869 UTF-8 bytes with D997, D954 and the S4 carry paragraph (measured 2026-12-14).
    # S10 brackets and wording: 1,690,459 characters, 1,696,273 bytes (was 1,689,869).
    # 2026-12-15 (number style wording: the voice and CP-8 wording and the CP-4C example (E5)):
    # from the lead branch tip (31c4562ef), 1,705,147 to 1,704,731 characters (-416), 1,711,033
    # to 1,710,655 bytes (-378).
    # 2026-12-15 (CF-1, year-earlier sentence in the CP-1 check text), merged with number style:
    # measured 1,705,034 characters (+303), 1,710,958 bytes (was 1,710,655, +303).
    # QA root cause S6a (#660): +334 characters and +334 bytes (ASCII text) on main's totals above:
    # 1,705,368 characters, 1,711,292 bytes.
    # QA root cause S6d (#676): -5 characters and -5 bytes (characters measured): 1,705,363
    # characters, 1,711,287 bytes.
    # QA root cause S6b (#662, on #661 and #676): +1,710 characters and +1,710 bytes: 1,707,073
    # characters, 1,712,997 bytes.
    # 2026-12-24 (D1620, CP-2G separate cash tax and working capital): +1,805 characters and
    # +1,805 bytes (ASCII text, counted with len() on TAX_WC_RULE): 1,708,878 characters,
    # 1,714,802 bytes.
    # 2026-12-30 main merge (Slice 3 + Slice 6 on D1620): 1,714,802 to 1,719,812 bytes (+5,010).
    assert total <= 1_719_812


def test_cpos_launch_main_passes_refresh_rv_only_when_live(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "lite_credit_assessment", case_kind="private")

    called: list[bool] = []
    real_prepare = cpos_launch.prepare

    def spy_prepare(*args: Any, **kwargs: Any):
        called.append(bool(kwargs.get("refresh_rv")))
        return real_prepare(*args, **kwargs)

    monkeypatch.setattr(cpos_launch, "prepare", spy_prepare)
    rc_offline = cpos_launch.main(
        [
            "--context",
            str(ctx),
            "--sources",
            str(src),
            "--config",
            "sol-medium",
            "--out",
            str(tmp_path / "cli-out"),
        ]
    )
    assert rc_offline == 0

    monkeypatch.setattr(cpos_launch, "_check_cli_route", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        cpos_launch,
        "run_live_handoffs",
        lambda *_args, **_kwargs: tmp_path / "cli-live" / "delivery.md",
    )
    monkeypatch.delenv(srv.REFRESH_CMD_ENV, raising=False)
    rc_live = cpos_launch.main(
        [
            "--context",
            str(ctx),
            "--sources",
            str(src),
            "--config",
            "sol-medium",
            "--out",
            str(tmp_path / "cli-live"),
            "--live",
            "--no-library",
        ]
    )
    assert rc_live == 0
    assert called == [False, True]


# ---------------------------------------------------------------------------
# 9. Invariants & hardening regressions (Slice 3 audit fixes)
# ---------------------------------------------------------------------------


def test_wrapped_bbg_formulas_classified_and_uncached_rv_formulas_rejected():
    wrapped = _formula_rv_bytes(
        bbg_formula='=IFERROR(BDP("SYN1 Loan", "ID_BB_UNIQUE"), "STALE")',
        margin_formula='=ROUND(BDH("SYN1 Loan", "PX_LAST", "2025-03-31", "2025-03-31"), 2)',
    )
    literal_only = _formula_rv_bytes(
        bbg_formula='="BDP(\\"SYN1\\", \\"ID_BB_UNIQUE\\")"',
        margin_formula='=SUM(1, 2) & " BDH("',
    )
    inspection = srv.inspect_sources(
        {"wrapped.xlsx": wrapped, "literal.xlsx": literal_only},
        case_kind="private",
        refresh_configured=False,
    )
    by_name = {b.source_name: b for b in inspection.workbooks}
    assert by_name["wrapped.xlsx"].has_bloomberg_formulas is True
    assert by_name["wrapped.xlsx"].classification == "formula_bearing"
    assert by_name["literal.xlsx"].has_bloomberg_formulas is False
    assert by_name["literal.xlsx"].classification == "replay_fixture"

    now = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)
    for expr in ('IFERROR(BDP("SYN1", "PX_LAST"), "STALE")', "SUM(G2:G2)"):
        uncached = _inject_formula_cache(
            _refreshed_rv_bytes(), "xl/worksheets/sheet1.xml", "H2", expr, None
        )

        def _handler(_req, output_path: Path, _n: int, payload: bytes = uncached):
            output_path.write_bytes(payload)
            return srv.RefresherReply(
                ok=True, reset_confirmed=True, refreshed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ")
            )

        check = srv.prepare_sources(
            {"sector_rv.xlsx": wrapped},
            run_id="r",
            as_of="2025-03-31",
            case_kind="private",
            refresher=_RecordingRefresher(_handler),
            clock=lambda: now,
        )
        assert check.workbooks[0].status == "failed"
        assert "cached value" in check.workbooks[0].reason.lower()


@pytest.mark.parametrize(
    "error_token",
    ["#N/A", "#CONNECT!", "#N/A Daily Capacity", "#FIELD!", "#BUSY!", "#BLOCKED!"],
)
def test_excel_typed_error_cells_fail_closed(error_token: str):
    now = datetime(2026, 11, 28, 12, 0, 0, tzinfo=UTC)
    bad = _inject_error_cell(_refreshed_rv_bytes(), "H2", error_token)

    def _handler(_req, output_path: Path, _n: int):
        output_path.write_bytes(bad)
        return srv.RefresherReply(
            ok=True, reset_confirmed=True, refreshed_at=now.strftime("%Y-%m-%dT%H:%M:%SZ")
        )

    check = srv.prepare_sources(
        {"sector_rv.xlsx": _formula_rv_bytes()},
        run_id="r",
        as_of="2025-03-31",
        case_kind="private",
        refresher=_RecordingRefresher(_handler),
        clock=lambda: now,
    )
    assert check.workbooks[0].status == "failed"
    assert "sector_rv.xlsx" not in check.snapshots


def test_corrupt_deflate_zip_fails_closed_without_crashing_prepare(tmp_path: Path):
    base = _refreshed_rv_bytes()
    buf = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(base), "r") as zin,
        zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zout,
    ):
        for info in zin.infolist():
            zout.writestr(info.filename, zin.read(info.filename))
    raw_zip = bytearray(buf.getvalue())
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as check_zf:
        sheet_info = check_zf.getinfo("xl/worksheets/sheet1.xml")
        hdr_off = sheet_info.header_offset
        fn_len = int.from_bytes(raw_zip[hdr_off + 26 : hdr_off + 28], "little")
        ex_len = int.from_bytes(raw_zip[hdr_off + 28 : hdr_off + 30], "little")
        data_off = hdr_off + 30 + fn_len + ex_len
        assert sheet_info.compress_size > 8
        raw_zip[data_off : data_off + 6] = b"\xff\xff\xff\xff\xff\xff"
    corrupt_bytes = bytes(raw_zip)

    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def _handler(_req, output_path: Path, _n: int):
        output_path.write_bytes(corrupt_bytes)
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    prepared = prepare(
        ctx,
        src,
        tmp_path / "out",
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=_RecordingRefresher(_handler),
    )
    assert "sector_rv.xlsx" not in prepared.plan.sources
    receipts = srv.load_receipt(tmp_path / "out" / "sector-rv-refresh.json")
    assert receipts[0].status == "failed"


def test_failed_rv_gap_handles_unreadable_receipt_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    broken = tmp_path / srv.RECEIPT_FILENAME
    broken.symlink_to(tmp_path / "missing-target.json")
    gap = snap._failed_rv_gap(tmp_path)
    assert isinstance(gap, snap.MarketGap)
    assert "unreadable" in gap.reason.lower()

    real_dir = tmp_path / "oserror-dir"
    real_dir.mkdir()
    (real_dir / srv.RECEIPT_FILENAME).write_text("{}", encoding="utf-8")

    def _raise_oserror(_path: Path) -> tuple[srv.RefreshReceipt, ...]:
        raise OSError("disk read failed")

    monkeypatch.setattr(srv, "load_receipt", _raise_oserror)
    gap2 = snap._failed_rv_gap(real_dir)
    assert isinstance(gap2, snap.MarketGap)
    assert "disk read failed" in gap2.reason


def test_synthetic_case_with_refresh_rv_and_no_refresher_resumes_cleanly(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="synthetic")
    out = tmp_path / "syn-out"

    first = prepare(ctx, src, out, config="sol-medium", cap="30", refresh_rv=True)
    second = prepare(ctx, src, out, config="sol-medium", cap="30", refresh_rv=True)
    assert first.sector_rv.workbooks[0].status == "not_applicable"
    assert second.sector_rv.workbooks[0].status == "not_applicable"


def test_sanitize_text_scrubs_delimited_paths_c1_and_newlines_in_unresolved_cells(tmp_path: Path):
    raw = (
        "No such file: '/Users/alice/secret/rv.xlsx'; "
        'home="~/Desktop/bbg.xlsx"; '
        "dir=(/private/tmp/x); "
        "env path=/var/folders/y/z\x9b!"
    )
    cleaned = srv.sanitize_text(raw, limit=500)
    assert "/Users/alice" not in cleaned
    assert "~/Desktop" not in cleaned
    assert "/private/tmp" not in cleaned
    assert "/var/folders" not in cleaned
    assert "\x9b" not in cleaned
    assert cleaned.count("[path]") == 4

    # Benign gap containing newline must be collapsed to single line in receipt & instructions
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "out"

    def _handler(_req, output_path: Path, _n: int):
        output_path.write_bytes(_refreshed_rv_bytes(margin="#N/A\nN/A"))
        return srv.RefresherReply(
            ok=True,
            reset_confirmed=True,
            refreshed_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )

    prepare(
        ctx,
        src,
        out,
        config="sol-medium",
        cap="30",
        refresh_rv=True,
        rv_refresher=_RecordingRefresher(_handler),
    )
    receipt = srv.load_receipt(out / srv.RECEIPT_FILENAME)[0]
    assert receipt.unresolved_cells == (("RV!H2", "#N/A N/A"),)
    cp0_text = (out / "instructions" / "CP-0.md").read_text(encoding="utf-8")
    assert "#N/A\nN/A" not in cp0_text
    assert "`RV!H2` (#N/A N/A)" in cp0_text


def test_out_of_order_shared_bloomberg_formula_detected():
    import xml.etree.ElementTree as ET

    base = _refreshed_rv_bytes()
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ET.register_namespace("", ns)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base), "r") as zin, zipfile.ZipFile(out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "xl/worksheets/sheet1.xml":
                root = ET.fromstring(data)
                sheet_data = root.find(f"{{{ns}}}sheetData")
                assert sheet_data is not None
                row2 = sheet_data.findall(f"{{{ns}}}row")[1]
                # Child cell C2 appears BEFORE master cell H2 with shared index si="7"
                c2 = next(c for c in row2.findall(f"{{{ns}}}c") if c.get("r") == "C2")
                h2 = next(c for c in row2.findall(f"{{{ns}}}c") if c.get("r") == "H2")
                for cell in (c2, h2):
                    for child in list(cell):
                        cell.remove(child)
                    cell.set("t", "str")
                f_child = ET.SubElement(c2, f"{{{ns}}}f", {"t": "shared", "si": "7"})
                f_child.text = None
                ET.SubElement(c2, f"{{{ns}}}v").text = "SYN1_BBG_1"
                f_master = ET.SubElement(
                    h2, f"{{{ns}}}f", {"t": "shared", "ref": "H2:C2", "si": "7"}
                )
                f_master.text = 'BDP("SYN1 Loan", "PX_LAST")'
                ET.SubElement(h2, f"{{{ns}}}v").text = "425"
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            zout.writestr(info, data)
    ooo_bytes = out.getvalue()

    inspection = srv.inspect_sources(
        {"ooo.xlsx": ooo_bytes}, case_kind="private", refresh_configured=False
    )
    assert inspection.workbooks[0].has_bloomberg_formulas is True
    assert "RV!C2" in inspection.workbooks[0].formula_cells
    assert "RV!H2" in inspection.workbooks[0].formula_cells


def test_resume_failed_folder_and_reject_source_modification_on_resume(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    out = tmp_path / "failed-resume"

    def _fail(_req, _out, _n):
        return srv.RefresherReply(ok=False, reset_confirmed=False, reason="bbg offline")

    refresher = _RecordingRefresher(_fail)
    first = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )
    assert len(refresher.calls) == 1
    assert "sector_rv.xlsx" not in first.plan.sources

    resumed = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )
    assert len(refresher.calls) == 1
    assert "sector_rv.xlsx" not in resumed.plan.sources
    assert resumed.sector_rv.workbooks[0].status == "failed"

    # Modify source sector_rv.xlsx on disk -> LaunchRefused on resume
    (src / "sector_rv.xlsx").write_bytes(_formula_rv_bytes(company="Modified Issuer"))
    with pytest.raises(LaunchRefused, match="changed since this run started"):
        prepare(
            ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
        )


def test_a_failed_ooxml_inspection_keeps_the_error_text_out_of_the_reason(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "private-path-/Users/analyst/book.xlsx"

    def refuse(_output: bytes) -> None:
        raise ValueError(secret)

    monkeypatch.setattr(srv, "_validate_xlsx_bounds", refuse)
    with caplog.at_level("WARNING", logger=srv.__name__):
        _, reason, _, _ = srv._verify_output_content(b"changed bytes", "0" * 64)
    assert reason == "refreshed workbook failed OOXML inspection"
    assert secret not in (reason or "")
    assert secret in caplog.text


def _formula_loans_book(path: Path) -> bytes:
    loans = [loan_row(i, **{"Mid YTM": '=BDP("SYN Loan", "YLD_YTM_MID")'}) for i in range(3)]
    return v3_book(path, loans).read_bytes()


def test_d437_a_loans_book_without_an_issuer_match_is_withheld(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "desk_rv.xlsx").write_bytes(_formula_loans_book(tmp_path / "built.xlsx"))
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def handler(_req, _out, _n):
        raise AssertionError("the refresher must not run without an issuer match")

    refresher = _RecordingRefresher(handler)
    out = tmp_path / "out"
    prepared = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )

    assert refresher.calls == []
    assert "desk_rv.xlsx" not in prepared.plan.sources
    receipts = srv.load_receipt(out / "sector-rv-refresh.json")
    assert [(r.status, r.reason) for r in receipts] == [
        ("failed", "Loans refresh found no rows matching the issuer")
    ]


def test_d437_a_static_loans_book_is_a_replay_fixture_and_is_not_refreshed(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "desk_rv.xlsx").write_bytes(v3_book(tmp_path / "built.xlsx").read_bytes())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def handler(_req, _out, _n):
        raise AssertionError("the refresher must not run for a static book")

    refresher = _RecordingRefresher(handler)
    out = tmp_path / "out"
    prepared = prepare(
        ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher
    )

    assert refresher.calls == []
    assert "desk_rv.xlsx" in prepared.plan.sources
    receipts = srv.load_receipt(out / "sector-rv-refresh.json")
    assert [r.status for r in receipts] == ["replay_fixture"]
    assert [r.reason for r in receipts if r.status == "failed"] == []


def test_d437_a_formula_loans_book_with_a_padded_upper_case_title_is_scoped(tmp_path: Path):
    from io import BytesIO

    from openpyxl import load_workbook

    book = load_workbook(BytesIO(_formula_loans_book(tmp_path / "built.xlsx")))
    book["Loans"].title = " LOANS "
    book[" LOANS "]["B6"] = " northbridge   synthetic group "
    buffer = BytesIO()
    book.save(buffer)
    src = issuer_folder(tmp_path)
    (src / "desk_rv.xlsx").write_bytes(buffer.getvalue())
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")

    def handler(req, _out, _n):
        assert req.rows == {" LOANS ": (6, 7, 8)}
        assert req.bdp_cells == 3
        return srv.RefresherReply(False, False, reason="adapter unavailable")

    refresher = _RecordingRefresher(handler)
    out = tmp_path / "out"
    prepare(ctx, src, out, config="sol-medium", cap="30", refresh_rv=True, rv_refresher=refresher)

    assert len(refresher.calls) == 1
    receipts = srv.load_receipt(out / "sector-rv-refresh.json")
    assert [(r.status, r.reason) for r in receipts] == [("failed", "adapter unavailable")]


def test_d437_with_the_refresh_off_a_formula_loans_book_is_read_as_saved(tmp_path: Path):
    src = issuer_folder(tmp_path)
    (src / "desk_rv.xlsx").write_bytes(_formula_loans_book(tmp_path / "built.xlsx"))
    ctx = _context_file(tmp_path, "credit_snapshot", case_kind="private")
    prepared = prepare(ctx, src, tmp_path / "out", config="sol-medium", cap="30", refresh_rv=False)
    assert "desk_rv.xlsx" in prepared.plan.sources
    assert [r.status for r in prepared.sector_rv.workbooks] == ["not_applicable"]
