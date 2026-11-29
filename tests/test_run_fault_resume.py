"""Tests for fault-tolerant run resume: runs, submissions staging, scheduler wiring, e2e."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import zipfile
from dataclasses import asdict
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from unittest import mock

import pytest
from inbox_fixtures import HERE, layout, pump, settings, status
from test_cpos_launch import ISSUER, context_file, issuer_folder

from deploy_vii.contracts import MODULE_ESTIMATE_USD, PATHWAY_CAP_USD
from deploy_vii.registry import dependencies
from deploy_workflow import sector_rv_refresh as srv
from deploy_workflow.inbox import runs
from deploy_workflow.inbox import scheduler as scheduler_module
from deploy_workflow.inbox.layout import ensure_layout
from deploy_workflow.inbox.runs import RESUMABLE_STATUSES, Record, load_all, load_readable, save
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.model import run_lock
from deploy_workflow.owners import cpos_custom, cpos_launch
from deploy_workflow.owners.cpos_launch import update_library_at
from deploy_workflow.run_start import reference_portfolio, submissions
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
from test_cpos_launch import covenant_answer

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
        text = cp8_answer(context, out) if module_id == "CP-8" else covenant_answer(context, routes)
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
    assert f'"{finished.id}"' in (root / "_engine/library/data.js").read_text(encoding="utf-8")
    assert _snapshot_tree(root / "_engine/runs" / old.id) == old_snapshot


def test_chained_resume_preserves_cap_ceiling_and_finishes(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    assert f'"{r2.id}"' in (root / "_engine/library/data.js").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 3. Cap & budget math, delivery-only, prior pinning
# ---------------------------------------------------------------------------


def test_budget_math_gpt_tight_cap_legacy_and_claude_and_custom(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
    assert f'"{finished.id}"' in (root / "_engine/library/data.js").read_text(encoding="utf-8")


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
    assert preview["prior_choice"] == prior_rec.id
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
    assert resumed.prior == prior_rec.id
    argv = runs.command(
        layout(root),
        resumed,
        root / "_engine/drops" / resumed.id / "context.json",
        launcher=(sys.executable, launcher),
        ruling=scheduler.settings.ruling,
    )
    assert "--prior" in argv and argv[argv.index("--prior") + 1] == prior_rec.id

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
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_on: str = "CP-1"
) -> tuple[Scheduler, Record]:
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
    # Different actor with same (run_id, digest) gets refused
    with pytest.raises(submissions.Refused, match="another account"):
        scheduler.resume(old.id, p_a1["digest"], actor=actor2)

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
    }

    # Verify staging copies live/web files cleanly
    p = scheduler.issue_resume_preview(old.id)
    resumed = scheduler.resume(old.id, p["digest"], submitted_by="Alex M")
    staged_web = lay.runs / resumed.id / "live/web"
    assert (staged_web / "index.jsonl").read_bytes() == good_index
    assert (staged_web / f"{body_sha}.html").read_bytes() == body

    # Torn index.jsonl (missing trailing \n) stops prefix before CP-DR
    (web_dir / "index.jsonl").write_bytes(good_index.rstrip(b"\n"))
    plan_torn = submissions.inspect_resume(lay, old.id)
    assert "CP-DR" not in [h.module_id for h in plan_torn.accepted]
    assert plan_torn.remaining[0] == "CP-DR"
    (web_dir / "index.jsonl").write_bytes(good_index)

    # Mismatched body SHA-256 stops prefix before CP-DR
    (web_dir / f"{body_sha}.html").write_bytes(b"corrupt")
    plan_bad_body = submissions.inspect_resume(lay, old.id)
    assert "CP-DR" not in [h.module_id for h in plan_bad_body.accepted]
    assert plan_bad_body.remaining[0] == "CP-DR"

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
    assert preview["prior_choice"] == prior_rec.id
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
