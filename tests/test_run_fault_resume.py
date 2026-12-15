"""Tests for fault-tolerant run resume: runs, submissions staging, scheduler wiring, e2e."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import threading
import zipfile
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from inbox_fixtures import HERE, layout, pump, settings, status
from test_cpos_launch import ISSUER, context_file, issuer_folder

import react_frontend
from deploy_vii.contracts import MODULE_ESTIMATE_USD, PATHWAY_CAP_USD
from deploy_vii.registry import dependencies
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.accounts import sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox import scheduler as scheduler_module
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.runs import RESUMABLE_STATUSES, Record, load_all, load_readable, save
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model import budget, run_lock
from deploy_workflow.owners import cpos_custom, cpos_launch
from deploy_workflow.owners.cpos_launch import update_library_at
from deploy_workflow.run_start import reference_portfolio, service, submissions
from react_frontend import run_activity
from react_frontend.auth_gate import COOKIE
from tools import synthetic_reference_portfolios as synthetic

pytest_plugins = ["inbox_fixtures"]

_LAUNCHER_BODY = """\
from __future__ import annotations

import json
import os
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest import mock

sys.path.insert(0, {tests_dir!r})
sys.path.insert(0, {fixtures_dir!r})
from canned_provider_launcher import cp8_answer
from canned_r07_tables import current_covenant_answer

from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.copilot_adapter import CopilotAdapter
from deploy_workflow.model.turn import ToolCall, Turn, Usage
from deploy_workflow.owners import cpos, cpos_launch


def main(argv: list[str]) -> int:
    plan = json.loads(os.environ.get("RESUME_TEST_PLAN", "{{}}"))
    out = Path(argv[argv.index("--out") + 1])
    calls_log = Path(plan["calls_log"]) if "calls_log" in plan else None
    fail_on = plan.get("fail_on")
    crash_delivery = bool(plan.get("crash_delivery", False))
    billed = Decimal(str(plan.get("billed_usd", "0.001")))

    def complete(adapter: CopilotAdapter, request: Any, **_: Any) -> AdapterReply:
        context = json.loads(request.messages[1].text)
        module_id = context["module_id"]
        if calls_log is not None:
            with calls_log.open("a", encoding="utf-8") as handle:
                handle.write(f"{{module_id}}\\n")
        if fail_on and module_id == fail_on:
            if searches := plan.get("searches_before_failure", 0):
                from test_s2_2c_resume_web_wiring import _search_tools

                tools = _search_tools(out / "live")
                for _ in range(searches):
                    assert tools.web_search("TransDigm issuer filing").startswith("<<<SEARCH ")
            if delay := plan.get("fail_delay", 0):
                import time

                time.sleep(delay)
            raise RuntimeError(f"simulated outage on {{module_id}}")
        manifest = cpos.HandoffPlan.model_validate_json((out / "workflow.json").read_bytes())
        routes = list(manifest.layout.routes)
        usage = Usage(
            input_tokens=10,
            cached_read_tokens=0,
            cache_write_tokens=0,
            output_tokens=5,
            reasoning_tokens=0,
        )
        text = (
            cp8_answer(context, out)
            if module_id == "CP-8"
            else current_covenant_answer(context, routes)
        )
        call = ToolCall("1", "write_handoff", {{"markdown": text}})
        turn = Turn("", (call,), usage, "tool_use", adapter._model.model, "fake", 200, billed)
        return AdapterReply(
            "ok", turn, None, 200, None, None, 1, 2, usage, billed_usd=turn.billed_usd
        )

    def fail_deliver(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("simulated crash before delivery")

    with mock.patch.object(CopilotAdapter, "complete", complete):
        if crash_delivery:
            with mock.patch.object(cpos, "deliver", fail_deliver):
                return cpos_launch.main(argv)
        return cpos_launch.main(argv)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
"""


def _write_test_launcher(root: Path) -> str:
    root.mkdir(parents=True, exist_ok=True)
    script = root / "_resume_test_launcher.py"
    script.write_text(
        _LAUNCHER_BODY.format(tests_dir=str(HERE), fixtures_dir=str(HERE / "fixtures")),
        encoding="utf-8",
    )
    return str(script)


def _snapshot_tree(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _upload_and_submit(
    scheduler: Scheduler,
    root: Path,
    tmp_path: Path,
    *,
    pathway: str = "credit_snapshot",
    **opts: Any,
) -> Record:
    lay = layout(root)
    sid = submissions.new(lay)
    source = issuer_folder(tmp_path / f"src-{sid}")
    for path in sorted(source.rglob("*")):
        if path.is_file():
            target = submissions.files_folder(lay, sid) / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(path, target)
    if portfolio_files := opts.get("portfolio_files"):
        for name, raw in portfolio_files.items():
            reference_portfolio.add_file(lay, sid, name, io.BytesIO(raw), len(raw))
        reference_portfolio.name_it(lay, sid, "Custom Peer Book", "bonds")
    ctx_dir = tmp_path / f"ctx-{sid}"
    ctx_dir.mkdir(parents=True, exist_ok=True)
    ctx_data = json.loads(context_file(ctx_dir, pathway).read_text())
    ctx_data["run"]["case_kind"] = opts.get("case_kind", "synthetic")
    ctx_data["identity"]["issuer_id"] = opts.get("issuer_id", "nbg")
    ctx_data["identity"]["issuer_name"] = opts.get("issuer_name", ISSUER)
    answers = submissions.validated(
        {
            "context": ctx_data,
            "modules": opts.get("modules") or [],
            "max_turns": 32,
            "level": opts.get("level", "basic"),
            "model": opts.get("model", "gpt"),
            "effort": opts.get("effort", "balanced"),
            "submitted_by": "Ana L",
        }
    )
    got = submissions.summary(lay, sid, answers)
    assert got["error"] == "", got["error"]
    return scheduler.submit(sid, answers, str(got["digest"]))


def _read_calls(calls_log: Path) -> list[str]:
    if not calls_log.exists():
        return []
    return [line for line in calls_log.read_text(encoding="utf-8").splitlines() if line]


def _minimal_xlsx_bytes(cell_xml: str) -> bytes:
    """Build a minimal OOXML .xlsx file for Sector RV inspection tests."""
    rels_ns = "http://schemas.openxmlformats.org/package/2006/relationships"
    od_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    ct_ns = "http://schemas.openxmlformats.org/package/2006/content-types"
    ss_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    main_ct = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
    ws_ct = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="{ct_ns}">'
            f'<Default Extension="rels" ContentType="{ct_ns}.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{main_ct}"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{ws_ct}"/>'
            "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{rels_ns}">'
            f'<Relationship Id="rId1" Type="{od_ns}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/workbook.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="{ss_ns}" '
            f'xmlns:r="{od_ns}">'
            '<sheets><sheet name="Sector RV" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="{rels_ns}">'
            f'<Relationship Id="rId1" Type="{od_ns}/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="{ss_ns}">'
            f"<sheetData>{cell_xml}</sheetData></worksheet>",
        )
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 1. runs.Record validation and round-trip
# ---------------------------------------------------------------------------


def test_record_resume_fields_round_trip_and_validation(root: Path) -> None:
    assert RESUMABLE_STATUSES == frozenset({"failed", "capped", "interrupted"})
    lay = ensure_layout(root)
    rec = Record(
        "20261129-000001-02",
        "credit_snapshot",
        "Example",
        "queued",
        "2026-11-29T00:00:00Z",
        resumed_from="20261129-000001-01",
        retained_modules=("CP-0", "CP-1", "CP-8"),
    )
    save(lay, rec)
    assert load_all(lay) == [rec]

    for bad_field, bad_val in (
        ("resumed_from", 123),
        ("resumed_from", None),
        ("retained_modules", "CP-0"),
        ("retained_modules", [1]),
    ):
        bad = asdict(rec)
        bad[bad_field] = bad_val
        (lay.state / "20261129-000001-99.json").write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError, match="unreadable run record"):
            load_all(lay)
        assert load_readable(lay)[1] == ["20261129-000001-99.json"]
        (lay.state / "20261129-000001-99.json").unlink()


@pytest.mark.parametrize(
    ("kwargs", "exc_type"),
    [
        ({"resumed_from": "../evil", "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": ".", "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": "..", "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": "20261129-000001-02", "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": "", "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": "20261129-000001-01", "retained_modules": ()}, ValueError),
        ({"resumed_from": "20261129-000001-01", "retained_modules": ("CP-MODEL",)}, ValueError),
        ({"resumed_from": "20261129-000001-01", "retained_modules": ("CP-3A",)}, ValueError),
        ({"resumed_from": "20261129-000001-01", "retained_modules": ("CP-0", "CP-0")}, ValueError),
        ({"resumed_from": 123, "retained_modules": ("CP-0",)}, ValueError),
        ({"resumed_from": "20261129-000001-01", "retained_modules": ["CP-0"]}, ValueError),
    ],
)
def test_check_options_rejects_invalid_resume_fields(
    kwargs: dict[str, Any], exc_type: type[Exception]
) -> None:
    rec = Record(
        "20261129-000001-02",
        "credit_snapshot",
        "Example",
        "queued",
        "2026-11-29T00:00:00Z",
        **kwargs,
    )
    with pytest.raises(exc_type):
        runs._check_options(rec)


# ---------------------------------------------------------------------------
# 2. End-to-end synthetic resume + library admission + chained resume
# ---------------------------------------------------------------------------


def test_end_to_end_resume_skips_accepted_modules_and_admits_library(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # They test resuming a run made one module at a time.
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1A"}),
    )

    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    old = _upload_and_submit(scheduler, root, tmp_path, pathway="credit_snapshot")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    assert old.status == "failed"
    assert _read_calls(calls_log) == ["CP-0", "CP-1", "CP-1A"]
    old_snapshot = _snapshot_tree(root / "_engine/runs" / old.id)
    assert submissions.can_resume_fast(layout(root), old)

    preview = scheduler.issue_resume_preview(old.id)
    assert preview["accepted_modules"] == ["CP-0", "CP-1"]
    ordered = preview["ordered_modules"]
    assert preview["remaining_modules"] == ordered[2:]
    assert preview["prior_choice"] == "none"
    assert Decimal(preview["cap"]) < Decimal(PATHWAY_CAP_USD["credit_snapshot"])
    assert preview["digest"]

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    assert resumed.resumed_from == old.id
    assert resumed.retained_modules == ("CP-0", "CP-1")
    assert resumed.submitted_by == "Alex M"

    pump(
        scheduler,
        lambda: all(r.status != "queued" and r.status != "running" for r in load_all(layout(root))),
        limit=120,
    )
    records = {r.id: r for r in load_all(layout(root))}
    finished = records[resumed.id]
    assert finished.status == "finished", finished.reason

    called = _read_calls(calls_log)
    assert "CP-0" not in called
    assert "CP-1" not in called
    assert called == ordered[2:]
    with closing(library_store.open_db(root / "_engine/library", immutable=True)) as db:
        assert library_store.get_run_row(db, finished.id) is not None
    assert _snapshot_tree(root / "_engine/runs" / old.id) == old_snapshot


def test_chained_resume_preserves_cap_ceiling_and_finishes(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # They test resuming a run made one module at a time.
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "chain_calls.log"
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))

    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1"})
    )
    r0 = _upload_and_submit(scheduler, root, tmp_path, pathway="lite_credit_assessment")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [r0] = load_all(layout(root))
    assert _read_calls(calls_log) == ["CP-0", "CP-1"]

    p1 = scheduler.issue_resume_preview(r0.id)
    assert p1["accepted_modules"] == ["CP-0"]
    calls_log.unlink()
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1A"})
    )
    r1 = scheduler.resume(r0.id, p1["digest"], submitted_by="Alex M")
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    r1 = {r.id: r for r in load_all(layout(root))}[r1.id]
    assert r1.status == "failed"
    assert _read_calls(calls_log) == ["CP-1", "CP-1A"]

    p2 = scheduler.issue_resume_preview(r1.id)
    assert p2["accepted_modules"] == ["CP-0", "CP-1"]
    assert Decimal(p2["cap"]) <= Decimal(p1["cap"]) <= Decimal(r0.cap)
    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    r2 = scheduler.resume(r1.id, p2["digest"], submitted_by="Alex M")
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    r2 = {r.id: r for r in load_all(layout(root))}[r2.id]
    assert r2.status == "finished", r2.reason
    assert Decimal(r2.cap) <= Decimal(r1.cap) <= Decimal(r0.cap)
    called = _read_calls(calls_log)
    assert "CP-0" not in called and "CP-1" not in called
    with closing(library_store.open_db(root / "_engine/library", immutable=True)) as db:
        assert library_store.get_run_row(db, r2.id) is not None


# ---------------------------------------------------------------------------
# 3. Cap & budget math, delivery-only, prior pinning
# ---------------------------------------------------------------------------


def test_budget_math_gpt_tight_cap_legacy_and_claude_and_custom(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # They test resuming a run made one module at a time.
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
    launcher = _write_test_launcher(root)
    calls_log = root / "budget_calls.log"
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))

    # Run stops at CP-DR so GPT preset tight cap < pathway ceiling (< 20)
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-DR"})
    )
    lite = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="lite1"
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    p_lite = scheduler.issue_resume_preview(lite.id)
    assert p_lite["remaining_modules"][0] == "CP-DR"
    expected_rem = sum(
        (
            (
                MODULE_ESTIMATE_USD[m].high
                if m in cpos_launch.BALANCED_HIGH_MODULES
                else MODULE_ESTIMATE_USD[m].medium
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for m in p_lite["remaining_modules"]
        ),
        Decimal("0.00"),
    )
    assert Decimal(p_lite["estimated_remaining"]) == expected_rem
    expected_cap = int((expected_rem + Decimal(p_lite["hold"])).to_integral_value(ROUND_CEILING))
    assert int(p_lite["cap"]) == expected_cap < int(PATHWAY_CAP_USD["lite_credit_assessment"])
    assert p_lite["estimate_note"] == ""

    # Legacy empty cap ("") caps ceiling at min(LEGACY_CAP=20, PATHWAY_CAP_USD)
    # Use credit_snapshot (pathway cap $30) to prove ceiling stays strictly < 30 at $20.
    lay = layout(root)
    calls_log.unlink(missing_ok=True)
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1A"})
    )
    snap = _upload_and_submit(
        scheduler, root, tmp_path, pathway="credit_snapshot", issuer_id="snapleg"
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(lay)),
        limit=120,
    )
    snap_loaded = {r.id: r for r in load_all(lay)}[snap.id]
    assert PATHWAY_CAP_USD["credit_snapshot"] == Decimal(30)
    save(lay, Record(**{**asdict(snap_loaded), "cap": ""}))
    plan_legacy = submissions.inspect_resume(lay, snap.id)
    assert plan_legacy.cap_ceiling == Decimal(20)
    assert plan_legacy.previous_cap == Decimal(20)
    assert plan_legacy.cap <= Decimal(20) < PATHWAY_CAP_USD["credit_snapshot"]

    # Non-GPT (claude) returns estimated_remaining is None + non-empty note + cap == cap_ceiling
    calls_log.unlink(missing_ok=True)
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1"})
    )
    claude_run = _upload_and_submit(
        scheduler,
        root,
        tmp_path,
        pathway="lite_credit_assessment",
        model="claude",
        effort="high",
        level="advanced",
        issuer_id="cl1",
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(lay)),
        limit=120,
    )
    claude_run = {r.id: r for r in load_all(lay)}[claude_run.id]
    p_claude = scheduler.issue_resume_preview(claude_run.id)
    assert p_claude["estimated_remaining"] is None
    assert p_claude["estimate_note"]
    assert p_claude["cap"] == str(PATHWAY_CAP_USD["lite_credit_assessment"])

    # Custom pathway preserves prepared.estimate.cap and refuses if > cap_ceiling
    calls_log.unlink(missing_ok=True)
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-2"})
    )
    custom = _upload_and_submit(
        scheduler,
        root,
        tmp_path,
        pathway="custom",
        modules=["CP-0", "CP-1", "CP-2"],
        level="advanced",
        issuer_id="cust1",
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(lay)),
        limit=120,
    )
    custom = {r.id: r for r in load_all(lay)}[custom.id]
    p_custom = scheduler.issue_resume_preview(custom.id)
    assert p_custom["cap"] == custom.cap
    assert "Custom selections" in p_custom["estimate_note"]
    # Lower old cap below prepared.estimate.cap -> fail closed
    save(lay, Record(**{**asdict(custom), "cap": "1"}))
    with pytest.raises(submissions.Refused, match="exceeds"):
        submissions.inspect_resume(lay, custom.id)


def test_delivery_only_resume_runs_zero_model_calls(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "delivery_only.log"
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))

    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"calls_log": str(calls_log), "crash_delivery": True}),
    )
    old = _upload_and_submit(scheduler, root, tmp_path, pathway="lite_credit_assessment")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    assert old.status == "failed"

    preview = scheduler.issue_resume_preview(old.id)
    assert preview["remaining_modules"] == []
    assert preview["estimated_remaining"] == "0.00"
    assert "Delivery only" in preview["estimate_note"]
    assert Decimal(preview["cap"]) >= Decimal(preview["hold"])

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    finished = {r.id: r for r in load_all(layout(root))}[resumed.id]
    assert finished.status == "finished", finished.reason
    assert _read_calls(calls_log) == []
    with closing(library_store.open_db(root / "_engine/library", immutable=True)) as db:
        assert library_store.get_run_row(db, finished.id) is not None


def test_prior_pinning_preserved_and_missing_prior_fails_closed(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "prior_calls.log"
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))

    # 1. Finish an earlier run so CP-8 is planned on the second run
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    prior_rec = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="pr1"
    )
    pump(scheduler, lambda: status(root) == ["finished"], limit=120)

    # 2. Second run fails on CP-8
    calls_log.unlink()
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-8"})
    )
    second = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="pr1"
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    second = {r.id: r for r in load_all(layout(root))}[second.id]
    assert second.status == "failed"

    preview = scheduler.issue_resume_preview(second.id)
    assert preview["prior_choice"].startswith("history:")
    assert preview["prior_history"][-1]["id"] == prior_rec.id
    assert preview["prior"] == {
        "id": prior_rec.id,
        "as_of": second.as_of,
        "pathway": "lite_credit_assessment",
    }
    assert preview["remaining_modules"] == ["CP-8"]

    # Check CP-8 estimate scaling matches independent calculation
    ordered = tuple(preview["ordered_modules"])
    fan_in = len(dependencies(ordered)["CP-8"])
    cp8_est = (
        MODULE_ESTIMATE_USD["CP-8"].medium * fan_in / cpos_custom.CP8_MEASURED_HANDOFFS
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    assert Decimal(preview["estimated_remaining"]) == cp8_est

    resumed = scheduler.resume(second.id, preview["digest"], submitted_by="Alex M")
    assert resumed.prior == preview["prior_choice"]
    argv = runs.command(
        layout(root),
        resumed,
        root / "_engine/drops" / resumed.id / "context.json",
        launcher=(sys.executable, launcher),
        ruling=scheduler.settings.ruling,
    )
    assert argv[argv.index("--approved-history") + 1] == preview["prior_choice"]

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    finished = {r.id: r for r in load_all(layout(root))}[resumed.id]
    assert finished.status == "finished", finished.reason
    assert set(_read_calls(calls_log)) == {"CP-8"}

    # If the prior run vanishes, inspect_resume on `second` fails closed
    shutil.rmtree(root / "_engine/runs" / prior_rec.id)
    with pytest.raises(submissions.Refused):
        submissions.inspect_resume(layout(root), second.id)


# ---------------------------------------------------------------------------
# 4. Fail-closed & security invariants
# ---------------------------------------------------------------------------


def _make_stopped_run(
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_on: str = "CP-1",
    width: int = 1,
) -> tuple[Scheduler, Record]:
    # One module at a time unless asked: with no limit the neighbours of the failed module are
    # often accepted too, and Resume reuses them.
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, str(width))
    launcher = _write_test_launcher(root)
    calls_log = root / "sec_calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": fail_on})
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    old = _upload_and_submit(scheduler, root, tmp_path, pathway="lite_credit_assessment")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    return scheduler, old


def test_fail_closed_zero_accepted_completed_status_and_modified_drop(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-0")
    lay = layout(root)
    assert not submissions.can_resume_fast(lay, old)
    with pytest.raises(submissions.Refused, match="No accepted modules"):
        submissions.inspect_resume(lay, old.id)

    _, old2 = _make_stopped_run(root / "sub2", tmp_path, monkeypatch, fail_on="CP-1")
    lay2 = layout(root / "sub2")
    assert submissions.can_resume_fast(lay2, old2)

    # completed-*.json present -> refused
    completed = lay2.runs / old2.id / "completed-1.json"
    completed.write_text("{}", encoding="utf-8")
    assert not submissions.can_resume_fast(lay2, old2)
    with pytest.raises(submissions.Refused, match="already completed"):
        submissions.inspect_resume(lay2, old2.id)
    completed.unlink()

    # Non-resumable status -> refused
    for bad_status in ("running", "finished", "rejected"):
        save(lay2, Record(**{**asdict(old2), "status": bad_status}))
        assert not submissions.can_resume_fast(
            lay2, Record(**{**asdict(old2), "status": bad_status})
        )
        with pytest.raises(submissions.Refused):
            submissions.inspect_resume(lay2, old2.id)
    save(lay2, old2)

    # Modified source file in drops/<old_id> -> refused
    (lay2.drops / old2.id / "annual.txt").write_text("Tampered sales 999.", encoding="utf-8")
    with pytest.raises(submissions.Refused, match="changed"):
        submissions.inspect_resume(lay2, old2.id)


def test_fail_closed_symlinks_sector_rv_and_active_locks(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)

    # Symlink in drops/<old_id>
    drop_link = lay.drops / old.id / "evil.txt"
    drop_link.symlink_to(lay.drops / old.id / "annual.txt")
    with pytest.raises(submissions.Refused, match="link"):
        submissions.inspect_resume(lay, old.id)
    drop_link.unlink()

    # Symlink in runs/<old_id>/requests
    req_dir = lay.runs / old.id / "requests"
    backup_req = lay.runs / old.id / "requests_bak"
    req_dir.rename(backup_req)
    req_dir.symlink_to(backup_req)
    with pytest.raises(submissions.Refused, match="link"):
        submissions.inspect_resume(lay, old.id)
    req_dir.unlink()
    backup_req.rename(req_dir)

    # Symlink in runs/<old_id>/live
    live_dir = lay.runs / old.id / "live"
    backup_live = lay.runs / old.id / "live_bak"
    live_dir.rename(backup_live)
    live_dir.symlink_to(backup_live)
    with pytest.raises(submissions.Refused, match="link"):
        submissions.inspect_resume(lay, old.id)
    live_dir.unlink()
    backup_live.rename(live_dir)

    # Sector RV receipt present -> refused
    receipt = lay.runs / old.id / srv.RECEIPT_FILENAME
    receipt.write_text("{}", encoding="utf-8")
    assert not submissions.can_resume_fast(lay, old)
    with pytest.raises(submissions.Refused, match="Sector RV"):
        submissions.inspect_resume(lay, old.id)
    receipt.unlink()

    # Formula-bearing Bloomberg .xlsx in drops/<old_id> -> refused
    bbg_xlsx = _minimal_xlsx_bytes(
        '<row r="1">'
        '<c r="A1" t="inlineStr"><is><t>Company</t></is></c>'
        '<c r="B1" t="inlineStr"><is><t>FIGI</t></is></c>'
        '<c r="C1" t="inlineStr"><is><t>Bloomberg ID</t></is></c>'
        '<c r="D1" t="inlineStr"><is><t>Z-Spread</t></is></c>'
        "</row>"
        '<row r="2">'
        '<c r="A2" t="inlineStr"><is><t>Peer</t></is></c>'
        '<c r="B2" t="inlineStr"><is><t>BBG000</t></is></c>'
        '<c r="C2" t="inlineStr"><is><t>AAPL US Equity</t></is></c>'
        '<c r="D2"><f>BDP("AAPL US Equity","PX_LAST")</f><v>100</v></c>'
        "</row>"
    )
    rv_file = lay.drops / old.id / "sector_rv.xlsx"
    rv_file.write_bytes(bbg_xlsx)
    with pytest.raises(submissions.Refused, match="Bloomberg-formula Sector RV"):
        submissions.inspect_resume(lay, old.id)
    rv_file.unlink()

    # Active _single_writer lock -> refused
    with (
        run_lock._single_writer(lay.runs / old.id),
        pytest.raises(submissions.Refused, match="still active"),
    ):
        submissions.inspect_resume(lay, old.id)

    # Alive PID -> refused
    with mock.patch.object(runs, "alive", return_value=True):
        save(lay, Record(**{**asdict(old), "pid": 999999}))
        with pytest.raises(submissions.Refused, match="still running"):
            submissions.inspect_resume(lay, old.id)


def test_tampered_staged_files_fail_before_launch_and_active_guard_and_idempotency(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)

    actor1 = submissions.RunActor(1, "Alice A")
    actor2 = submissions.RunActor(2, "Bob A")

    # Concurrent per-actor preview files do not overwrite each other
    p_local = scheduler.issue_resume_preview(old.id)
    p_a1 = scheduler.issue_resume_preview(old.id, actor=actor1)
    p_a2 = scheduler.issue_resume_preview(old.id, actor=actor2)
    assert (lay.state / f".resume-{old.id}-local.issued").is_file()
    assert (lay.state / f".resume-{old.id}-a1.issued").is_file()
    assert (lay.state / f".resume-{old.id}-a2.issued").is_file()
    assert p_local["digest"] == p_a1["digest"] == p_a2["digest"]

    # Resume with actor1
    resumed = scheduler.resume(old.id, p_a1["digest"], actor=actor1)
    assert resumed.account_id == 1

    # Active-resume guard refuses second resume while queued
    with pytest.raises(submissions.Refused, match="already"):
        scheduler.issue_resume_preview(old.id, actor=actor2)
    with pytest.raises(submissions.Refused, match="already"):
        scheduler.resume(old.id, p_a2["digest"], actor=actor2)

    # Tamper staged 1.response.md before launch -> fails with _CHANGED and spawns 0 processes
    resp_file = next((lay.runs / resumed.id / "requests/CP-0").glob("*/1.response.md"))
    resp_file.write_text("tampered response", encoding="utf-8")
    with mock.patch.object(runs, "start") as start_spy:
        scheduler.step()
        start_spy.assert_not_called()
    failed_resumed = {r.id: r for r in load_all(lay)}[resumed.id]
    assert failed_resumed.status == "failed"
    assert failed_resumed.reason == scheduler_module._CHANGED

    # Idempotent retry with same (run_id, digest) returns same record even after failure
    assert scheduler.resume(old.id, p_a1["digest"], actor=actor1).id == resumed.id
    # Different actor without a fresh preview gets refused on idempotent replay
    actor3 = submissions.RunActor(3, "Carol A")
    with pytest.raises(submissions.Refused, match="another account"):
        scheduler.resume(old.id, p_a1["digest"], actor=actor3)

    # Sweep cleans stale .resume-*.issued files
    old_file = lay.state / f".resume-{old.id}-a2.issued"
    stale_time = 1_000_000.0
    os.utime(old_file, (stale_time, stale_time))
    submissions.sweep(lay, stale_time + submissions.STALE_SECONDS + 1)
    assert not old_file.exists()


def test_tampered_staged_request_and_drop_fail_before_launch(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")

    req_file = next((lay.runs / resumed.id / "requests/CP-0").glob("*/1.request.json"))
    orig_req = req_file.read_bytes()
    req_file.write_bytes(orig_req + b" ")
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == "" or (
        scheduler._approval_digest(resumed, lay.drops / resumed.id) != resumed.digest
    )
    req_file.write_bytes(orig_req)
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == resumed.digest

    # Tamper drops/<new_id> file -> fails with _CHANGED before launch
    (lay.drops / resumed.id / "annual.txt").write_text("tampered", encoding="utf-8")
    with mock.patch.object(runs, "start") as start_spy:
        scheduler.step()
        start_spy.assert_not_called()
    assert {r.id: r for r in load_all(lay)}[resumed.id].reason == scheduler_module._CHANGED


def test_rollback_cleans_all_three_staged_trees_on_save_error(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = _write_test_launcher(root)
    calls_log = root / "rb_calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-2"})
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    csv_bytes = synthetic.pack_files()[synthetic.PACK_HOLDINGS]
    old = _upload_and_submit(
        scheduler,
        root,
        tmp_path,
        pathway="custom",
        modules=["CP-0", "CP-1", "CP-2"],
        level="advanced",
        portfolio_files={synthetic.PACK_HOLDINGS: csv_bytes},
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    lay = layout(root)
    ref_runs = lay.engine / "reference_portfolios/runs"
    assert (ref_runs / old.id).is_dir()

    p = scheduler.issue_resume_preview(old.id)
    with (
        mock.patch.object(runs, "save", side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        scheduler.resume(old.id, p["digest"], submitted_by="Alex M")

    assert list(lay.drops.iterdir()) == [lay.drops / old.id]
    assert {d.name for d in lay.runs.iterdir()} == {old.id}
    assert {d.name for d in ref_runs.iterdir()} == {old.id}


def test_custom_reference_portfolio_carryover_and_digest_binding(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = _write_test_launcher(root)
    calls_log = root / "ref_calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": "CP-2"})
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    old = _upload_and_submit(
        scheduler,
        root,
        tmp_path,
        pathway="custom",
        modules=["CP-0", "CP-1", "CP-2"],
        level="advanced",
        portfolio_files={synthetic.PACK_HOLDINGS: synthetic.pack_files()[synthetic.PACK_HOLDINGS]},
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    lay = layout(root)
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    ref_new = lay.engine / "reference_portfolios/runs" / resumed.id
    assert ref_new.is_dir()
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == resumed.digest
    # Tampering carried-over reference portfolio invalidates staged digest
    (ref_new / synthetic.PACK_HOLDINGS).write_text("tampered", encoding="utf-8")
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) != resumed.digest


def _seed_live_web(live_dir: Path) -> tuple[Path, bytes, bytes, str]:
    web_dir = live_dir / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    body = b"<html><body>Synthetic filing</body></html>"
    body_sha = hashlib.sha256(body).hexdigest()
    (web_dir / f"{body_sha}.html").write_bytes(body)
    row = {
        "source_id": f"web-{body_sha[:12]}",
        "url": "https://example.com/filing",
        "final_url": "https://example.com/filing",
        "fetched_at": "2026-11-09T00:00:00Z",
        "sha256": body_sha,
        "bytes": len(body),
        "content_type": "text/html",
        "page_date": "2024-11-01",
        "page_date_source": "header",
        "cutoff": "2024-11-08",
        "status": "usable",
        "tool": "fetch_page",
        "module": "CP-DR",
    }
    good_index = (json.dumps(row) + "\n").encode("utf-8")
    (web_dir / "index.jsonl").write_bytes(good_index)
    return web_dir, good_index, body, body_sha


def test_cpdr_live_web_carryover_and_loop_json_checks(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test CP-DR live/web retention verification, torn index.jsonl, bad body SHA, and loop.json."""
    launcher = _write_test_launcher(root)
    calls_log = root / "web_calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"calls_log": str(calls_log), "crash_delivery": True}),
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    old = _upload_and_submit(
        scheduler,
        root,
        tmp_path,
        pathway="lite_credit_assessment",
        case_kind="public",
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    lay = layout(root)
    live_dir = lay.runs / old.id / "live"

    loop_path = live_dir / "loop.json"
    orig_loop = loop_path.read_bytes()
    for key, bad_val, match in (
        ("config", "copilot-opus-high", "configuration"),
        ("web_lookup", False, "web lookup"),
    ):
        bad_loop = json.loads(orig_loop)
        bad_loop[key] = bad_val
        loop_path.write_text(json.dumps(bad_loop), encoding="utf-8")
        with pytest.raises(submissions.Refused, match=match):
            submissions.inspect_resume(lay, old.id)
    loop_path.write_bytes(orig_loop)

    web_dir, good_index, body, body_sha = _seed_live_web(live_dir)

    plan_good = submissions.inspect_resume(lay, old.id)
    assert "CP-DR" in [h.module_id for h in plan_good.accepted]
    assert dict(plan_good.live_web_files) == {
        f"{body_sha}.html": body_sha,
        "index.jsonl": hashlib.sha256(good_index).hexdigest(),
        "search_counts.json": hashlib.sha256(b'{"CP-DR": 0, "CP-NEWS": 0}\n').hexdigest(),
    }

    # Verify staging copies live/web files cleanly
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    staged_web = lay.runs / resumed.id / "live/web"
    assert (staged_web / "index.jsonl").read_bytes() == good_index
    assert (staged_web / f"{body_sha}.html").read_bytes() == body

    # A torn index cannot be staged with a resume.
    (web_dir / "index.jsonl").write_bytes(good_index.rstrip(b"\n"))
    with pytest.raises(submissions.Refused, match="web lookup artifacts"):
        submissions.inspect_resume(lay, old.id)
    (web_dir / "index.jsonl").write_bytes(good_index)

    # The resume also refuses a retained body whose bytes no longer match its hash.
    (web_dir / f"{body_sha}.html").write_bytes(b"corrupt")
    with pytest.raises(submissions.Refused, match="web lookup artifacts"):
        submissions.inspect_resume(lay, old.id)

    # Symlink in live/web -> Refused
    (web_dir / f"{body_sha}.html").unlink()
    (web_dir / f"{body_sha}.html").symlink_to(web_dir / "index.jsonl")
    with pytest.raises(submissions.Refused, match="symbolic link"):
        submissions.inspect_resume(lay, old.id)


# ---------------------------------------------------------------------------
# 5. Fix round 1 regression tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case",
    [
        ("lite_credit_assessment", {"issuer_id": "pr-preset"}, "CP-1A"),
        (
            "custom",
            {"modules": ["CP-0", "CP-1", "CP-2"], "level": "advanced", "issuer_id": "pr-custom"},
            "CP-2",
        ),
    ],
)
def test_prior_disappearance_between_resume_and_launch_fails_with_zero_calls(
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: tuple[str, dict[str, Any], str],
) -> None:
    pathway, extra_opts, fail_on = case
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "prior_disappear_calls.log"
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))

    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    prior_rec = _upload_and_submit(scheduler, root, tmp_path, pathway=pathway, **extra_opts)
    pump(scheduler, lambda: status(root) == ["finished"], limit=120)

    calls_log.unlink()
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": fail_on})
    )
    stopped = _upload_and_submit(scheduler, root, tmp_path, pathway=pathway, **extra_opts)
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    stopped = {r.id: r for r in load_all(layout(root))}[stopped.id]
    assert stopped.status == "failed"

    preview = scheduler.issue_resume_preview(stopped.id)
    assert preview["prior_choice"].startswith("history:")
    assert preview["prior_history"][-1]["id"] == prior_rec.id
    resumed = scheduler.resume(stopped.id, preview["digest"], submitted_by="Alex M")

    # Prior run disappears while resumed run is queued
    shutil.rmtree(root / "_engine/runs" / prior_rec.id)

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    resumed_final = {r.id: r for r in load_all(layout(root))}[resumed.id]
    assert resumed_final.status == "failed"
    assert resumed_final.reason == scheduler_module._CHANGED
    assert _read_calls(calls_log) == []


def test_tampered_cap_and_unknown_pathway_refused_and_can_resume_fast_false(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)

    for bad_fields in ({"cap": "999"}, {"pathway": "unknown_pathway"}):
        tampered = Record(**{**asdict(old), **bad_fields})
        save(lay, tampered)
        assert not submissions.can_resume_fast(lay, tampered)
        with pytest.raises(submissions.Refused):
            submissions.inspect_resume(lay, old.id)


def test_step3_toctou_symlink_drop_and_missing_old_run_dir_refused(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    preview = scheduler.issue_resume_preview(old.id)

    # 1. Symlinked drops/<old_id> during stage_resume_files raises Refused
    drop_dir = lay.drops / old.id
    real_drop = lay.drops / f"{old.id}_real"
    orig_stage = submissions.stage_resume_files

    def swap_drop_to_symlink(layout_arg: Any, plan: Any, new_id: str) -> Any:
        drop_dir.rename(real_drop)
        drop_dir.symlink_to(real_drop)
        return orig_stage(layout_arg, plan, new_id)

    with (
        mock.patch.object(submissions, "stage_resume_files", side_effect=swap_drop_to_symlink),
        pytest.raises(submissions.Refused),
    ):
        scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")

    drop_dir.unlink()
    real_drop.rename(drop_dir)

    # 2. Deleting runs/<old_id> between Step 2 (inspect_resume) and Step 3 raises Refused
    p2 = scheduler.issue_resume_preview(old.id)
    orig_inspect = submissions.inspect_resume

    def delete_old_run_after_inspect(*args: Any, **kwargs: Any) -> Any:
        res = orig_inspect(*args, **kwargs)
        shutil.rmtree(lay.runs / old.id)
        return res

    with (
        mock.patch.object(submissions, "inspect_resume", side_effect=delete_old_run_after_inspect),
        pytest.raises(submissions.Refused),
    ):
        scheduler.resume(old.id, p2["digest"], submitted_by="Alex M")


def test_can_resume_fast_with_manifest_checks_workflow_json(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    wf_path = lay.runs / old.id / "workflow.json"
    manifest = json.loads(wf_path.read_text(encoding="utf-8"))
    assert submissions.can_resume_fast(lay, old, manifest=manifest)

    # Symlinked workflow.json -> False even when manifest is supplied
    wf_bak = lay.runs / old.id / "workflow_bak.json"
    wf_path.rename(wf_bak)
    wf_path.symlink_to(wf_bak)
    assert not submissions.can_resume_fast(lay, old, manifest=manifest)

    # Missing workflow.json -> False even when manifest is supplied
    wf_path.unlink()
    assert not submissions.can_resume_fast(lay, old, manifest=manifest)


def test_unexpected_entries_in_staged_run_or_live_invalidate_digest(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-DR")
    lay = layout(root)
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")

    # Stray file directly under runs/<new_id>/ fails digest check
    stray_wf = lay.runs / resumed.id / "workflow.json"
    stray_wf.write_text("{}", encoding="utf-8")
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == ""
    stray_wf.unlink()

    # Empty live/ or non-web child under live/ fails digest check
    live_dir = lay.runs / resumed.id / "live"
    live_dir.mkdir(parents=True, exist_ok=True)
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == ""

    # Planting runs/<new_id>/live/loop.json fails run with _CHANGED and 0 launcher calls
    (live_dir / "loop.json").write_text(
        json.dumps({"config": resumed.config, "execution": "live-provider"}),
        encoding="utf-8",
    )
    assert scheduler._approval_digest(resumed, lay.drops / resumed.id) == ""
    with mock.patch.object(runs, "start") as start_spy:
        scheduler.step()
        start_spy.assert_not_called()
    failed = {r.id: r for r in load_all(lay)}[resumed.id]
    assert failed.status == "failed"
    assert failed.reason == scheduler_module._CHANGED


def test_reference_portfolio_collision_in_new_id_and_cleanup_protection(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    preview = scheduler.issue_resume_preview(old.id)

    candidate_id = scheduler._new_id()
    orphan = lay.engine / "reference_portfolios" / "runs" / candidate_id
    orphan.mkdir(parents=True)
    (orphan / "custom.json").write_text("{}", encoding="utf-8")

    # _new_id() skips the existing reference_portfolios/runs/<candidate_id>
    assert scheduler._new_id() != candidate_id

    # cleanup_staged_resume(..., include_ref=False) preserves orphan ref dir
    submissions.cleanup_staged_resume(lay, candidate_id, include_ref=False)
    assert orphan.is_dir()

    # Rollback on non-portfolio resume failure never deletes an existing ref dir
    with (
        mock.patch.object(scheduler, "_new_id", return_value=candidate_id),
        pytest.raises(submissions.Refused, match="already exists"),
    ):
        scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    assert orphan.is_dir()


# ---------------------------------------------------------------------------
# 6. HTTP resume endpoints, auth/read-only enforcement, and run_activity
# ---------------------------------------------------------------------------


def _raw_http_call(
    port: int,
    method: str,
    path: str,
    body: bytes | None = None,
    *,
    headers: list[tuple[str, str]] | None = None,
) -> tuple[int, dict[str, Any]]:
    host = f"127.0.0.1:{port}"
    conn = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host)
        if method != "GET":
            conn.putheader("Origin", f"http://{host}")
            conn.putheader("Content-Length", str(len(body or b"")))
            conn.putheader("Content-Type", "application/json")
        for key, value in headers or []:
            conn.putheader(key, value)
        conn.endheaders()
        if body:
            conn.send(body)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


def _http_call(
    port: int,
    method: str,
    path: str,
    body: dict[str, Any] | bytes | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, Any]]:
    raw = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body
    host = f"127.0.0.1:{port}"
    req_headers: dict[str, str] = {"Host": host}
    if method != "GET":
        req_headers["Origin"] = f"http://{host}"
        req_headers["Content-Length"] = str(len(raw or b""))
        if isinstance(body, dict):
            req_headers["Content-Type"] = "application/json"
    if headers:
        req_headers.update(headers)
    conn = HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=raw, headers=req_headers)
        resp = conn.getresponse()
        return resp.status, json.loads(resp.read())
    finally:
        conn.close()


@contextmanager
def _serve_thread(server: Any) -> Any:
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def _minimal_web(web: Path) -> Path:
    web.mkdir(parents=True, exist_ok=True)
    (web / "index.html").write_text(
        '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body>fixture</body></html>",
        encoding="utf-8",
    )
    return web


def _mint_account(
    accounts_dir: Path,
    *,
    object_id: str,
    given_name: str,
    family_name: str,
    profile_type: str,
) -> tuple[int, str]:
    db = store.open_db(accounts_dir)
    try:
        now = datetime.now(UTC)
        acct = store.register_reader(
            db,
            tenant_id="tenant-1",
            object_id=object_id,
            name=f"{given_name} {family_name}",
            email=f"{object_id}@example.com",
            given_name=given_name,
            family_name=family_name,
            now=now,
        )
        if profile_type != "reader":
            store.set_profile_type(db, acct.id, profile_type)
        token = sessions.mint_session(db, acct.id, now=now)
        return acct.id, token
    finally:
        db.close()


def test_service_http_resume_preview_validation_and_idempotency(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"fail_on": "CP-0"}))
    non_resumable = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="nr1"
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )

    with _serve_thread(service.make_server(scheduler, "127.0.0.1", 0)) as port:
        assert _http_call(port, "GET", "/api/runs/does-not-exist/resume")[0] == 404
        st_nr, nr_body = _http_call(port, "GET", f"/api/runs/{non_resumable.id}/resume")
        assert st_nr == 400 and isinstance(nr_body["error"], str) and nr_body["error"]

        st_get, preview = _http_call(port, "GET", f"/api/runs/{old.id}/resume")
        assert st_get == 200
        assert preview["accepted_modules"] == ["CP-0"]
        assert preview["remaining_modules"]
        assert preview["cap"]
        assert preview["hold"]
        assert preview["estimated_remaining"] is not None
        assert preview["previous_spent"] is not None
        assert preview["digest"]
        assert preview["actor_locked"] is False
        assert preview["submitted_by"] == "Ana L"

        cap = str(preview["cap"])
        digest = str(preview["digest"])
        path = f"/api/runs/{old.id}/resume"
        good_payload = {"approved": True, "digest": digest, "submitted_by": "Alex M"}

        # Missing or wrong X-Shown-Cap -> 400 out-of-date
        for hdrs in (None, {service.SHOWN_CAP_HEADER: "999"}):
            st, err = _http_call(port, "POST", path, good_payload, headers=hdrs)
            assert st == 400 and "out of date" in err["error"]

        cap_hdr = {service.SHOWN_CAP_HEADER: cap}
        for bad_payload in (
            {"approved": False, "digest": digest, "submitted_by": "Alex M"},
            {"approved": 1, "digest": digest, "submitted_by": "Alex M"},
            {"approved": True, "submitted_by": "Alex M"},
            {"approved": True, "digest": "0" * 64, "submitted_by": "Alex M"},
            {"approved": True, "digest": digest, "submitted_by": "invalid-name"},
        ):
            assert _http_call(port, "POST", path, bad_payload, headers=cap_hdr)[0] == 400

        st_ok, created = _http_call(port, "POST", path, good_payload, headers=cap_hdr)
        assert st_ok == 200
        assert created["status"] == "queued"
        assert created["resumed_from"] == old.id
        assert created["retained_modules"] == ["CP-0"]
        assert created["cap"] == cap
        new_id = created["run"]

        # Issued approval was cleared, yet idempotent repeat POST returns the same run ID
        assert not (layout(root).state / f".resume-{old.id}-local.issued").exists()
        st_rep1, rep1 = _http_call(port, "POST", path, good_payload, headers=cap_hdr)
        assert st_rep1 == 200 and rep1["run"] == new_id

        # Pump resumed run to completion; repeat POST after resumed run ends still returns same ID
        monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({}))
        pump(
            scheduler,
            lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
            limit=120,
        )
        assert {r.id: r for r in load_all(layout(root))}[new_id].status == "finished"
        st_rep2, rep2 = _http_call(port, "POST", path, good_payload, headers=cap_hdr)
        assert st_rep2 == 200 and rep2["run"] == new_id
        # Wrong X-Shown-Cap on idempotent replay -> 400
        assert (
            _http_call(port, "POST", path, good_payload, headers={service.SHOWN_CAP_HEADER: "999"})[
                0
            ]
            == 400
        )


def test_resume_preview_strips_server_paths_and_rejects_bad_cap_and_cross_site(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    secret_reason = (
        f"could not be filed: [Errno 13] Permission denied: '{root}/_engine/library/secret.json'"
    )
    updated = Record(**{**asdict(old), "reason": secret_reason})
    save(lay, updated)
    scheduler._records[old.id] = updated
    path = f"/api/runs/{old.id}/resume"

    with _serve_thread(service.make_server(scheduler, "127.0.0.1", 0)) as port:
        st_run, run_body = _http_call(port, "GET", f"/api/runs/{old.id}")
        st_prev, preview = _http_call(port, "GET", path)
        assert st_run == 200 and st_prev == 200
        assert str(root) not in preview["reason"]
        assert preview["reason"] == run_body["reason"]

        cap = str(preview["cap"])
        digest = str(preview["digest"])
        raw_good = json.dumps(
            {"approved": True, "digest": digest, "submitted_by": "Alex M"}
        ).encode("utf-8")
        for bad_hdrs in (
            [(service.SHOWN_CAP_HEADER, cap), (service.SHOWN_CAP_HEADER, cap)],
            [(service.SHOWN_CAP_HEADER, f"{cap} ")],
            [(service.SHOWN_CAP_HEADER, f"{cap}.00")],
        ):
            assert _raw_http_call(port, "POST", path, raw_good, headers=bad_hdrs)[0] == 400
        assert (
            _http_call(
                port,
                "POST",
                path,
                {"approved": "true", "digest": digest, "submitted_by": "Alex M"},
                headers={service.SHOWN_CAP_HEADER: cap},
            )[0]
            == 400
        )


def test_react_frontend_auth_and_readonly_resume(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    accounts_dir = tmp_path / "accounts"
    _, reader_tok = _mint_account(
        accounts_dir,
        object_id="oid-reader",
        given_name="Rita",
        family_name="Reader",
        profile_type="reader",
    )
    a1_id, a1_tok = _mint_account(
        accounts_dir,
        object_id="oid-a1",
        given_name="Alice",
        family_name="Analyst",
        profile_type="analyst",
    )
    _, a2_tok = _mint_account(
        accounts_dir,
        object_id="oid-a2",
        given_name="Bob",
        family_name="Analyst",
        profile_type="analyst",
    )
    web = _minimal_web(tmp_path / "web")
    path = f"/api/runs/{old.id}/resume"
    assert service.requires_preparer("GET", path) is True
    assert service.requires_preparer("POST", path) is True

    models = {"gpt-6.1-sol": frozenset({"medium", "high"})}
    with (
        react_frontend.make_server(
            root, web=web, sign_in=True, accounts_dir=accounts_dir, copilot_models=models
        ) as srv_auth,
        _serve_thread(srv_auth) as port,
    ):
        reader_hdr = {"Cookie": f"{COOKIE}={reader_tok}"}
        a1_hdr = {"Cookie": f"{COOKIE}={a1_tok}"}
        a2_hdr = {"Cookie": f"{COOKIE}={a2_tok}"}

        assert _http_call(port, "GET", path, headers=reader_hdr)[0] == 403
        assert _http_call(port, "POST", path, {"approved": True}, headers=reader_hdr)[0] == 403

        issued_a1 = layout(root).state / f".resume-{old.id}-a{a1_id}.issued"
        st_xsite, _ = _http_call(
            port,
            "GET",
            path,
            headers={
                **a1_hdr,
                "Sec-Fetch-Site": "cross-site",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Dest": "document",
            },
        )
        assert st_xsite == 403
        assert not issued_a1.exists()

        st_p, preview = _http_call(port, "GET", path, headers=a1_hdr)
        assert st_p == 200
        assert preview["actor_locked"] is True
        assert preview["submitted_by"] == "Alice A"

        payload = {"approved": True, "digest": preview["digest"], "submitted_by": "Forged Z"}
        assert "cap" not in preview  # a non-Admin is shown no figure and sends no X-Shown-Cap
        cap_hdr: dict[str, str] = {}

        # Second Analyst cannot reuse first Analyst's issued approval before or after submit
        assert _http_call(port, "POST", path, payload, headers={**a2_hdr, **cap_hdr})[0] == 400

        st_ok, created = _http_call(port, "POST", path, payload, headers={**a1_hdr, **cap_hdr})
        assert st_ok == 200
        rec = {r.id: r for r in load_all(layout(root))}[created["run"]]
        assert rec.account_id == a1_id and rec.submitted_by == "Alice A"

        assert _http_call(port, "POST", path, payload, headers={**a2_hdr, **cap_hdr})[0] == 400

    with (
        react_frontend.make_server(root, web=web, read_only=True) as srv_ro,
        _serve_thread(srv_ro) as ro_port,
    ):
        assert _http_call(ro_port, "POST", path, {"approved": True, "digest": "x"})[0] == 405


def test_run_activity_resume_fields(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"fail_on": "CP-0"}))
    zero_acc = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="za1"
    )
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    lay = layout(root)

    listing_before = run_activity.listing(lay).body
    ended_before = {item["id"]: item for item in listing_before["ended"]}
    assert ended_before[old.id]["resumable"] is True
    assert run_activity.reply(lay, old.id).body["resumable"] is True
    for omitted in ("active_resume", "resumed_from", "retained_modules"):
        assert omitted not in ended_before[old.id]
    for omitted in ("resumable", "active_resume", "resumed_from", "retained_modules"):
        assert omitted not in ended_before[zero_acc.id]
        assert omitted not in run_activity.reply(lay, zero_acc.id).body

    preview = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    listing_during = run_activity.listing(lay).body
    ended_during = {item["id"]: item for item in listing_during["ended"]}
    live_during = {item["id"]: item for item in listing_during["runs"]}
    assert ended_during[old.id]["active_resume"] == resumed.id
    assert "resumable" not in ended_during[old.id]
    assert live_during[resumed.id]["resumed_from"] == old.id

    old_reply = run_activity.reply(lay, old.id).body
    assert old_reply["active_resume"] == resumed.id and "resumable" not in old_reply
    new_reply = run_activity.reply(lay, resumed.id).body
    assert new_reply["resumed_from"] == old.id
    assert new_reply["retained_modules"] == list(resumed.retained_modules)


def test_run_activity_synthetic_origin_and_cycle_guard(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"crash_delivery": True}))
    deliv_parent = _upload_and_submit(
        scheduler, root, tmp_path, pathway="lite_credit_assessment", issuer_id="dp1"
    )
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    lay = layout(root)

    parent_calls = lay.runs / deliv_parent.id / "live" / "calls.jsonl"
    syn_lines = []
    for line in parent_calls.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        row["reported_model"] = "synthetic"
        row["request_id"] = "synthetic"
        syn_lines.append(json.dumps(row))
    parent_calls.write_text("\n".join(syn_lines) + "\n", encoding="utf-8")

    dp_preview = scheduler.issue_resume_preview(deliv_parent.id)
    deliv_child = scheduler.resume(deliv_parent.id, dp_preview["digest"], submitted_by="Alex M")
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({}))
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(lay)),
        limit=120,
    )
    assert not (lay.runs / deliv_child.id / "live" / "calls.jsonl").exists()
    assert run_activity.reply(lay, deliv_child.id).body["execution"] == "synthetic"

    # Mixed provenance: child also made live-provider calls after synthetic parent -> None
    child_calls = lay.runs / deliv_child.id / "live" / "calls.jsonl"
    child_calls.parent.mkdir(parents=True, exist_ok=True)
    first_row = json.loads(syn_lines[0])
    first_row["reported_model"] = "gpt-6.1-sol"
    first_row["request_id"] = "live-req-1"
    child_calls.write_text(json.dumps(first_row) + "\n", encoding="utf-8")
    assert run_activity.reply(lay, deliv_child.id).body["execution"] is None

    # Cyclic resumed_from metadata without calls.jsonl does not infinite-loop
    cyc_lay = ensure_layout(root / "cyc")
    for rid, parent_id in (("run-a", "run-b"), ("run-b", "run-a")):
        save(
            cyc_lay,
            Record(
                rid,
                "lite_credit_assessment",
                rid,
                "failed",
                "2026-11-29T00:00:00Z",
                resumed_from=parent_id,
                retained_modules=("CP-0",),
            ),
        )
        run_dir = cyc_lay.runs / rid
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "workflow.json").write_text(
            json.dumps({"execution": "live-provider"}), encoding="utf-8"
        )
    assert run_activity.reply(cyc_lay, "run-a").body["execution"] is None


def _seed_provenance_run(lay: Any, rid: str, *, resumed_from: str = "") -> Path:
    save(
        lay,
        Record(
            rid,
            "lite_credit_assessment",
            rid,
            "failed",
            "2026-11-29T00:00:00Z",
            issuer_id="iss1",
            issuer_name="Issuer 1",
            as_of="2026-11-01",
            model="gpt",
            effort="balanced",
            config="copilot-sol-medium",
            resumed_from=resumed_from,
            retained_modules=("CP-0",) if resumed_from else (),
        ),
    )
    run_dir = lay.runs / rid
    run_dir.mkdir(parents=True, exist_ok=True)
    ident = {
        "run_id": "iss1-2026-11-01-lite_credit_assessment-copilot-sol-medium",
        "issuer_id": "iss1",
        "issuer_name": "Issuer 1",
        "as_of": "2026-11-01",
        "pathway": "lite_credit_assessment",
    }
    (run_dir / "identity.json").write_text(json.dumps({"run": ident}), encoding="utf-8")
    (run_dir / "workflow.json").write_text(
        json.dumps({"execution": "live-provider", "run": ident, "instructions": {"CP-0": {}}}),
        encoding="utf-8",
    )
    return run_dir


def _write_provenance_calls(run_dir: Path, *, synthetic_call: bool) -> None:
    live = run_dir / "live"
    live.mkdir(parents=True, exist_ok=True)
    row = {
        "schema_version": "model-call/1",
        "run_id": "iss1-2026-11-01-lite_credit_assessment-copilot-sol-medium",
        "case_id": "iss1",
        "pathway": "lite_credit_assessment",
        "module_id": "CP-0",
        "step_id": "step-1",
        "attempt": 1,
        "call_index": 0,
        "config_id": "copilot-sol-medium",
        "provider": "copilot",
        "requested_model": "gpt-6.1-sol",
        "reported_model": "synthetic" if synthetic_call else "gpt-6.1-sol",
        "requested_effort": "medium",
        "invocation_digest": "0" * 64,
        "request_id": "synthetic" if synthetic_call else "live-req-1",
        "http_status": 200,
        "started_at": "2026-11-29T00:00:00Z",
        "first_byte_at": "2026-11-29T00:00:00Z",
        "finished_at": "2026-11-29T00:00:01Z",
        "input_tokens": 10,
        "cached_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 5,
        "reasoning_tokens": 0,
        "reserved_usd": "0.01",
        "settled_usd": "0.001",
        "cost_status": "computed",
        "tool_calls": [],
        "submit_sha256": None,
        "error_class": None,
        "error": None,
    }
    (live / "calls.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")


def test_run_activity_full_chain_provenance_and_symlinks(root: Path) -> None:
    # 1. 3-hop mixed chain: r0 synthetic -> r1 live -> r2 (delivery-only and own live calls)
    lay_mix = ensure_layout(root / "mix")
    _write_provenance_calls(_seed_provenance_run(lay_mix, "r0"), synthetic_call=True)
    _write_provenance_calls(
        _seed_provenance_run(lay_mix, "r1", resumed_from="r0"), synthetic_call=False
    )
    r2_dir = _seed_provenance_run(lay_mix, "r2", resumed_from="r1")
    assert run_activity.reply(lay_mix, "r2").body["execution"] is None
    _write_provenance_calls(r2_dir, synthetic_call=False)
    assert run_activity.reply(lay_mix, "r2").body["execution"] is None

    # 2. Symlinked ancestor runs/<parent> (both direct child and 3-hop intermediate)
    lay_pdir = ensure_layout(root / "pdir")
    _write_provenance_calls(_seed_provenance_run(lay_pdir, "gp"), synthetic_call=False)
    p_dir = _seed_provenance_run(lay_pdir, "p", resumed_from="gp")
    _write_provenance_calls(p_dir, synthetic_call=True)
    real_p = lay_pdir.runs / "p-real"
    p_dir.rename(real_p)
    p_dir.symlink_to(real_p)
    c_dir = _seed_provenance_run(lay_pdir, "c", resumed_from="p")
    assert run_activity.reply(lay_pdir, "c").body["execution"] is None
    _write_provenance_calls(c_dir, synthetic_call=False)
    assert run_activity.reply(lay_pdir, "c").body["execution"] is None

    # 3. Symlinked parent/live and symlinked parent/live/calls.jsonl
    lay_live = ensure_layout(root / "plive")
    p_live = _seed_provenance_run(lay_live, "p-live")
    real_live = p_live / "live_real"
    real_live.mkdir()
    (p_live / "live").symlink_to(real_live)
    c_live = _seed_provenance_run(lay_live, "c-live", resumed_from="p-live")
    _write_provenance_calls(c_live, synthetic_call=False)
    assert run_activity.reply(lay_live, "c-live").body["execution"] is None

    lay_calls = ensure_layout(root / "pcalls")
    _write_provenance_calls(_seed_provenance_run(lay_calls, "gp"), synthetic_call=False)
    p_calls = _seed_provenance_run(lay_calls, "p", resumed_from="gp")
    _write_provenance_calls(p_calls, synthetic_call=True)
    real_calls = p_calls / "live" / "real.jsonl"
    (p_calls / "live" / "calls.jsonl").rename(real_calls)
    (p_calls / "live" / "calls.jsonl").symlink_to(real_calls)
    c_mid = _seed_provenance_run(lay_calls, "c-mid", resumed_from="p")
    assert run_activity.reply(lay_calls, "c-mid").body["execution"] is None
    _write_provenance_calls(c_mid, synthetic_call=False)
    assert run_activity.reply(lay_calls, "c-mid").body["execution"] is None

    # 4. Hand-edited absolute parent.id escaping runs_root -> None
    lay_abs = ensure_layout(root / "abs")
    outside = root / "outside_run"
    outside.mkdir(parents=True)
    _write_provenance_calls(outside, synthetic_call=True)
    lay_abs.state.mkdir(parents=True, exist_ok=True)
    (lay_abs.state / "outside.json").write_text(
        json.dumps(
            {
                "id": str(outside),
                "pathway": "lite_credit_assessment",
                "folder": "outside",
                "status": "failed",
                "claimed_at": "2026-11-29T00:00:00Z",
                "issuer_id": "iss1",
                "issuer_name": "Issuer 1",
                "as_of": "2026-11-01",
                "model": "gpt",
                "effort": "balanced",
                "config": "copilot-sol-medium",
            }
        ),
        encoding="utf-8",
    )
    _seed_provenance_run(lay_abs, "c-abs", resumed_from=str(outside))
    assert run_activity.reply(lay_abs, "c-abs").body["execution"] is None


def test_resume_spend_counts_unknown_reservations_matching_run_activity(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    live_dir = lay.runs / old.id / "live"
    existing_snaps = budget.read_reservation_snapshot(live_dir)
    unknown_snaps = [m for m in existing_snaps if m.status == "unknown"]
    assert unknown_snaps
    unknown_hold = budget.exact_sum(m.usd for m in unknown_snaps)
    assert unknown_hold > 0
    settled = budget.exact_sum(
        m.settled_usd
        for m in existing_snaps
        if m.status in ("settled", "overrun") and m.settled_usd is not None
    )

    plan = submissions.inspect_resume(lay, old.id)
    assert plan.previous_unsettled == unknown_hold
    assert plan.previous_spent == budget.exact_sum((settled, unknown_hold))

    usage = run_activity._usage(lay.runs / old.id)
    assert usage["held"] is not None and Decimal(usage["held"]) == plan.previous_unsettled
    assert usage["spent"] is not None and Decimal(usage["spent"]) == plan.previous_spent

    preview = scheduler.issue_resume_preview(old.id)
    assert preview["previous_unsettled"] == f"{unknown_hold:.2f}"
    assert preview["previous_spent"] == f"{plan.previous_spent:.2f}"


def test_run_activity_intermediate_ancestor_manifest_validation(root: Path) -> None:
    lay = ensure_layout(root / "mid")
    _write_provenance_calls(_seed_provenance_run(lay, "r0"), synthetic_call=False)
    r1_dir = _seed_provenance_run(lay, "r1", resumed_from="r0")
    r2_dir = _seed_provenance_run(lay, "r2", resumed_from="r1")
    _write_provenance_calls(r2_dir, synthetic_call=False)
    assert run_activity.reply(lay, "r2").body["execution"] == "live-provider"

    # Missing workflow.json on intermediate ancestor without calls.jsonl -> None
    (r1_dir / "workflow.json").unlink()
    assert run_activity.reply(lay, "r2").body["execution"] is None

    # Synthetic workflow.json on intermediate ancestor without calls.jsonl -> mixed -> None
    (r1_dir / "workflow.json").write_text(
        json.dumps({"execution": "synthetic", "instructions": {"CP-0": {}}}),
        encoding="utf-8",
    )
    assert run_activity.reply(lay, "r2").body["execution"] is None


def _fail_staged_run_prelaunch(lay: Any, scheduler: Scheduler, run_id: str) -> None:
    resp_file = next((lay.runs / run_id / "requests/CP-0").glob("*/1.response.md"))
    resp_file.write_text(f"tampered {run_id}", encoding="utf-8")
    with mock.patch.object(runs, "start") as start_spy:
        scheduler.step()
        start_spy.assert_not_called()
    assert not (lay.runs / run_id / "workflow.json").exists()
    assert {r.id: r for r in load_all(lay)}[run_id].status == "failed"


def _post_resume_http(
    port: int, run_id: str, preview: dict[str, Any], submitted_by: str, hdr: dict[str, str]
) -> tuple[int, dict[str, Any]]:
    return _http_call(
        port,
        "POST",
        f"/api/runs/{run_id}/resume",
        {"approved": True, "digest": preview["digest"], "submitted_by": submitted_by},
        headers=hdr,  # a signed-in Analyst is shown no cap and sends no X-Shown-Cap
    )


def test_post_failure_resume_retry_and_idempotency(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    sched_init, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    sched_init.close()
    lay = layout(root)
    accounts_dir = tmp_path / "accounts_retry"
    a1_id, a1_tok = _mint_account(
        accounts_dir,
        object_id="oid-retry-a1",
        given_name="Alice",
        family_name="Analyst",
        profile_type="analyst",
    )
    a1_hdr = {"Cookie": f"{COOKIE}={a1_tok}"}
    web = _minimal_web(tmp_path / "web_retry")
    path = f"/api/runs/{old.id}/resume"
    models = {"gpt-6.1-sol": frozenset({"medium", "high"})}

    with (
        react_frontend.make_server(
            root, web=web, sign_in=True, accounts_dir=accounts_dir, copilot_models=models
        ) as srv,
        _serve_thread(srv) as port,
    ):
        assert srv.scheduler is not None
        st_p1, p1 = _http_call(port, "GET", path, headers=a1_hdr)
        assert st_p1 == 200
        st_r2, r2_body = _post_resume_http(port, old.id, p1, "Alice A", a1_hdr)
        assert st_r2 == 200
        r2_id = r2_body["run"]
        assert not (lay.state / f".resume-{old.id}-a1.issued").exists()

        _fail_staged_run_prelaunch(lay, srv.scheduler, r2_id)

        ended = {item["id"]: item for item in run_activity.listing(lay).body["ended"]}[old.id]
        detail = run_activity.reply(lay, old.id).body
        assert ended.get("resumable") is True and "active_resume" not in ended
        assert detail.get("resumable") is True and "active_resume" not in detail

        # Idempotent POST replay WITHOUT a new GET still returns dead R2
        st_rep, rep_body = _post_resume_http(port, old.id, p1, "Alice A", a1_hdr)
        assert st_rep == 200 and rep_body["run"] == r2_id and rep_body["status"] == "failed"

        # Same actor: fresh GET + POST queues brand-new R3 and clears .issued
        st_p2, p2 = _http_call(port, "GET", path, headers=a1_hdr)
        assert st_p2 == 200 and (lay.state / f".resume-{old.id}-a1.issued").is_file()
        st_r3, r3_body = _post_resume_http(port, old.id, p2, "Alice A", a1_hdr)
        assert st_r3 == 200
        r3_id = r3_body["run"]
        assert r3_id != r2_id and r3_body["status"] == "queued"
        assert {r.id: r for r in load_all(lay)}[r3_id].account_id == a1_id
        assert not (lay.state / f".resume-{old.id}-a1.issued").exists()

        # Subsequent idempotent POST replay returns R3 (latest), NOT dead R2
        st_rep3, rep3_body = _post_resume_http(port, old.id, p2, "Alice A", a1_hdr)
        assert st_rep3 == 200 and rep3_body["run"] == r3_id and rep3_body["status"] == "queued"


def test_post_failure_resume_different_analyst_after_failure(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    sched_init, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    sched_init.close()
    lay = layout(root)
    accounts_dir = tmp_path / "accounts_multi"
    _, a1_tok = _mint_account(
        accounts_dir,
        object_id="oid-multi-a1",
        given_name="Alice",
        family_name="Analyst",
        profile_type="analyst",
    )
    a2_id, a2_tok = _mint_account(
        accounts_dir,
        object_id="oid-multi-a2",
        given_name="Bob",
        family_name="Analyst",
        profile_type="analyst",
    )
    a1_hdr = {"Cookie": f"{COOKIE}={a1_tok}"}
    a2_hdr = {"Cookie": f"{COOKIE}={a2_tok}"}
    web = _minimal_web(tmp_path / "web_multi")
    path = f"/api/runs/{old.id}/resume"
    models = {"gpt-6.1-sol": frozenset({"medium", "high"})}

    with (
        react_frontend.make_server(
            root, web=web, sign_in=True, accounts_dir=accounts_dir, copilot_models=models
        ) as srv,
        _serve_thread(srv) as port,
    ):
        assert srv.scheduler is not None
        _, p1 = _http_call(port, "GET", path, headers=a1_hdr)
        st_r2, r2_body = _post_resume_http(port, old.id, p1, "Alice A", a1_hdr)
        assert st_r2 == 200
        r2_id = r2_body["run"]
        _fail_staged_run_prelaunch(lay, srv.scheduler, r2_id)

        # Unpreviewed second analyst replay is still refused
        st_unp, unp_body = _post_resume_http(port, old.id, p1, "Bob A", a2_hdr)
        assert st_unp == 400 and "another account" in unp_body["error"]

        # Different signed-in analyst: fresh GET + POST queues R3 under actor2's account_id
        st_pa2, pa2 = _http_call(port, "GET", path, headers=a2_hdr)
        assert st_pa2 == 200 and (lay.state / f".resume-{old.id}-a2.issued").is_file()
        st_r3, r3_body = _post_resume_http(port, old.id, pa2, "Bob A", a2_hdr)
        assert st_r3 == 200
        r3_id = r3_body["run"]
        assert r3_id != r2_id and r3_body["status"] == "queued"
        assert not (lay.state / f".resume-{old.id}-a2.issued").exists()
        assert {r.id: r for r in load_all(lay)}[r3_id].account_id == a2_id

        # Replay by actor2 returns R3 (latest); unpreviewed replay by actor1 hits R3 owner check
        st_rep, rep_body = _post_resume_http(port, old.id, pa2, "Bob A", a2_hdr)
        assert st_rep == 200 and rep_body["run"] == r3_id
        assert _post_resume_http(port, old.id, p1, "Alice A", a1_hdr)[0] == 400


def test_finished_resume_blocks_further_resume_but_preserves_idempotent_replay(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    actor1 = submissions.RunActor(1, "Alice A")
    actor2 = submissions.RunActor(2, "Bob A")

    # Actor2 previews while old is still resumable (leaves unused .issued on disk)
    p2 = scheduler.issue_resume_preview(old.id, actor=actor2)
    p1 = scheduler.issue_resume_preview(old.id, actor=actor1)
    r2 = scheduler.resume(old.id, p1["digest"], actor=actor1)

    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({}))
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(lay)),
        limit=120,
    )
    assert {r.id: r for r in load_all(lay)}[r2.id].status == "finished"

    # run_activity.listing and reply omit resumable on old
    ended = {item["id"]: item for item in run_activity.listing(lay).body["ended"]}[old.id]
    detail = run_activity.reply(lay, old.id).body
    assert "resumable" not in ended and "active_resume" not in ended
    assert "resumable" not in detail and "active_resume" not in detail

    with _serve_thread(service.make_server(scheduler, "127.0.0.1", 0)) as port:
        # Unauthenticated local GET refuses with 400 and writes no .issued file
        st_get, body_get = _http_call(port, "GET", f"/api/runs/{old.id}/resume")
        assert st_get == 400
        assert "already been resumed to a finished report" in body_get["error"]
        assert not (lay.state / f".resume-{old.id}-local.issued").exists()

    # Same check with signed-in actors via scheduler/HTTP rules:
    with pytest.raises(submissions.Refused, match="finished report"):
        scheduler.issue_resume_preview(old.id, actor=actor1)
    assert not (lay.state / f".resume-{old.id}-a1.issued").exists()

    # Unused pre-existing preview from actor2 is also refused once R2 is finished
    with pytest.raises(submissions.Refused, match="finished report"):
        scheduler.resume(old.id, p2["digest"], actor=actor2)

    # Idempotent replay of R2's original digest WITHOUT a new GET still returns R2 (finished)
    replayed = scheduler.resume(old.id, p1["digest"], actor=actor1)
    assert replayed.id == r2.id and replayed.status == "finished"

    # Also verify HTTP POST idempotent replay returns 200 when R2 is local (account_id=None)
    r2_local = Record(**{**asdict(replayed), "account_id": None})
    save(lay, r2_local)
    scheduler._records[r2_local.id] = r2_local
    with _serve_thread(service.make_server(scheduler, "127.0.0.1", 0)) as port:
        st_post, post_body = _http_call(
            port,
            "POST",
            f"/api/runs/{old.id}/resume",
            {"approved": True, "digest": p1["digest"], "submitted_by": "Alice A"},
            headers={service.SHOWN_CAP_HEADER: str(p1["cap"])},
        )
        assert st_post == 200
        assert post_body["run"] == r2.id and post_body["status"] == "finished"


def test_run_activity_truncated_or_missing_events_agrees_resumable(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    lay = layout(root)
    events_file = lay.runs / old.id / "events.jsonl"
    assert events_file.is_file()

    # Truncated events.jsonl (module_accepted missing)
    events_file.write_text('{"event": "module_started", "module": "CP-0"}\n', encoding="utf-8")
    ended_trunc = {item["id"]: item for item in run_activity.listing(lay).body["ended"]}[old.id]
    reply_trunc = run_activity.reply(lay, old.id).body
    assert ended_trunc.get("resumable") is True
    assert reply_trunc.get("resumable") is True

    # Missing events.jsonl
    events_file.unlink()
    ended_miss = {item["id"]: item for item in run_activity.listing(lay).body["ended"]}[old.id]
    reply_miss = run_activity.reply(lay, old.id).body
    assert ended_miss.get("resumable") is True
    assert reply_miss.get("resumable") is True


def _kept_origin(lay: Any, run_id: str) -> str:
    """A kept SEC origin for one of the run's drop files, as if it had been fetched (SYNTHETIC
    record: the file is the synthetic issuer pack's; the address and filing number are made up)."""
    from deploy_workflow import public_origin

    drop = lay.drops / run_id
    name = min(p.name for p in drop.iterdir() if p.is_file() and p.name != "context.json")
    origin = public_origin.Origin(
        name=name,
        sha256=hashlib.sha256((drop / name).read_bytes()).hexdigest(),
        provider=public_origin.PROVIDER_SEC,
        url="https://www.sec.gov/Archives/edgar/data/1/000000000126000001/a.htm",
        cik="0000000001",
        accession="0000000001-26-000001",
        form="10-K",
        filed="2025-03-01",
        document="a.htm",
        document_type="10-K",
        fetched_at="2026-11-30T09:15:00Z",
    )
    kept = public_origin.run_file(lay.engine, run_id)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(public_origin.dumps([origin]))
    return name


def test_a_resume_keeps_the_fetched_files_origins_and_a_rollback_removes_them(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Adversarial review M2: the real resume path (`stage_resume_files`) copies the kept origins
    to the new run id with its drop folder; a resume whose record cannot be saved leaves none."""
    from deploy_workflow import public_origin

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-2")
    lay = layout(root)
    name = _kept_origin(lay, old.id)
    p = scheduler.issue_resume_preview(old.id)
    with (
        mock.patch.object(runs, "save", side_effect=OSError("disk full")),
        pytest.raises(OSError, match="disk full"),
    ):
        scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert sorted(f.name for f in (lay.engine / public_origin.FOLDER).iterdir()) == [
        f"{old.id}.json"
    ]
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert [o.name for o in public_origin.read_run(lay.engine, resumed.id)] == [name]
    assert [o.name for o in public_origin.read_run(lay.engine, old.id)] == [name]


def _kept_written(lay: Any, run_id: str, *, second: bool = True) -> tuple[str, bytes]:
    """A kept written record for a drop file of the run (same bytes), with two answers (fixture
    CSVs; the second's bytes kept only when ``second``); the file's name and the record's bytes."""
    from deploy_workflow import public_origin

    market, drop = Path(__file__).parent / "fixtures" / "market-sources", lay.drops / run_id
    name = min(p.name for p in drop.iterdir() if p.is_file() and p.name != "context.json")
    csvs = [
        (market / f"{n}-2026-11-17_2026-12-01.csv").read_bytes() for n in ("nyfed-sofr", "ecb-estr")
    ]
    sha, at = (lambda b: hashlib.sha256(b).hexdigest()), "2026-12-02T04:00:00Z"
    answers = [
        {"url": f"https://markets.newyorkfed.org/{i}", "sha256": sha(c), "fetched_at": at}
        for i, c in enumerate(csvs)
    ]
    row = {
        "kind": "written",
        "name": name,
        "sha256": sha((drop / name).read_bytes()),
        "answers": answers,
        "provider": "Reference rates",
        "as_of": "2026-12-01",
        "fetched_at": at,
        "title": "Reference rates",
    }
    kept = public_origin.run_file(lay.engine, run_id)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(public_origin.dumps([public_origin.parse(row)]))  # type: ignore[list-item]
    folder = public_origin.answers_folder(lay.engine, run_id)
    folder.mkdir(parents=True)
    for body in csvs[: 1 + second]:
        (folder / sha(body)).write_bytes(body)
    return name, kept.read_bytes()


def test_a_resume_copies_a_written_record_byte_for_byte_with_its_answers(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import public_origin

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-2")
    lay = layout(root)
    name, record = _kept_written(lay, old.id)
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert public_origin.run_file(lay.engine, resumed.id).read_bytes() == record
    assert [r.name for r in public_origin.read_run(lay.engine, resumed.id)] == [name]
    assert sorted(
        f.name for f in public_origin.answers_folder(lay.engine, resumed.id).iterdir()
    ) == (sorted(f.name for f in public_origin.answers_folder(lay.engine, old.id).iterdir()))


def test_a_resume_is_refused_and_rolled_back_when_an_earlier_answer_is_gone(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import public_origin

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-2")
    lay = layout(root)
    _kept_written(lay, old.id, second=False)  # the first answer is copied before the second fails
    before = {p.name for p in lay.drops.iterdir()}
    p = scheduler.issue_resume_preview(old.id)
    with pytest.raises(submissions.Refused) as refused:
        scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert str(refused.value) == (
        "The earlier run's kept answers are missing or changed, so it cannot be resumed."
    )
    assert {p.name for p in lay.drops.iterdir()} == before  # no drop folder for the new id
    assert sorted(f.name for f in (lay.engine / public_origin.FOLDER).iterdir()) == [
        old.id,
        f"{old.id}.json",
    ]  # no run file or answers folder for the new id


def test_a_resume_whose_records_cannot_be_written_says_so_not_that_an_answer_is_gone(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deploy_workflow import public_origin

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-2")
    lay = layout(root)
    _kept_written(lay, old.id)
    real = public_origin.write_atomic

    def failing(path: Path, data: bytes) -> None:
        if path.suffix == ".json":
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(public_origin, "write_atomic", failing)
    p = scheduler.issue_resume_preview(old.id)
    with pytest.raises(submissions.Refused) as refused:
        scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert str(refused.value) == "The earlier run's origin records could not be copied; try again."


@pytest.mark.parametrize("cause", ["link", "unreadable"])
def test_a_resume_says_when_the_earlier_runs_record_file_cannot_be_read(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cause: str
) -> None:
    from deploy_workflow import public_origin

    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-2")
    lay = layout(root)
    _kept_written(lay, old.id)
    record = public_origin.run_file(lay.engine, old.id)
    if cause == "link":
        real = tmp_path / "real-record"
        record.rename(real)
        record.symlink_to(real)
    else:
        original = Path.read_bytes

        def read_bytes(self: Path) -> bytes:
            if self == record:
                raise OSError("input/output error")
            return original(self)

        monkeypatch.setattr(Path, "read_bytes", read_bytes)
    p = scheduler.issue_resume_preview(old.id)
    with pytest.raises(submissions.Refused) as refused:
        scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    assert str(refused.value) == (
        "The earlier run's origin records cannot be read, so it cannot be resumed."
    )


def test_resume_chains_follow_every_step_and_survive_a_gap_or_a_loop() -> None:
    def run(rid: str, parent: str = "") -> Record:
        return Record(rid, "lite_credit_assessment", rid, "failed", "t", resumed_from=parent)

    chains = runs.resume_chains(
        [run("c", "b"), run("b", "a"), run("a"), run("side", "a"), run("other")]
        + [run("orphan-1", "gone"), run("orphan-2", "gone")]
        + [run("y", "x"), run("x", "y"), run("z", "y")]
    )
    assert [chains[r] for r in ("a", "b", "c", "side", "other")] == ["a", "a", "a", "a", "other"]
    assert chains["orphan-1"] == chains["orphan-2"] == "gone"
    assert chains["x"] == chains["y"] == chains["z"] == "x"


@pytest.mark.parametrize(
    ("leaf", "refusal", "shown"),
    [
        ("finished", "resumed to a finished report", {}),
        ("running", "already being resumed", {"active_resume": "run-c"}),
        ("failed", "", {"resumable": True}),
    ],
)
def test_a_resume_two_steps_on_decides_the_whole_chain(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    leaf: runs.Status,
    refusal: str,
    shown: dict[str, object],
) -> None:
    # SYNTHETIC records: run-a stopped; run-b and the side branch run-s resumed it and failed;
    # run-c resumed run-b and stands as `leaf`.
    # These records hold no run folder worth resuming, so that separate check is answered yes here:
    # what is under test is what the chain alone allows.
    monkeypatch.setattr(submissions, "can_resume_fast", lambda *_, **__: True)
    lay = ensure_layout(root)
    rows: tuple[tuple[str, str, runs.Status], ...] = (
        ("run-a", "", "failed"),
        ("run-b", "run-a", "failed"),
        ("run-s", "run-a", "failed"),
        ("run-c", "run-b", leaf),
    )
    for rid, parent, state in rows:
        _seed_provenance_run(lay, rid, resumed_from=parent)
        [seeded] = [r for r in load_all(lay) if r.id == rid]
        save(lay, Record(**{**asdict(seeded), "status": state, "pid": 0}))
    ended = {item["id"]: item for item in run_activity.listing(lay).body["ended"]}
    scheduler = Scheduler.__new__(Scheduler)
    scheduler._records = {r.id: r for r in load_all(lay)}
    scheduler._children = {}
    scheduler.layout = lay
    for rid in ("run-a", "run-s"):
        detail = run_activity.reply(lay, rid).body
        for answer in (ended[rid], detail):
            assert {k: answer[k] for k in ("active_resume", "resumable") if k in answer} == shown
        if refusal:
            with pytest.raises(submissions.Refused, match=refusal):
                scheduler._check_resume_preconditions(rid, for_preview=True)
        else:
            assert scheduler._check_resume_preconditions(rid, for_preview=True).id == rid
