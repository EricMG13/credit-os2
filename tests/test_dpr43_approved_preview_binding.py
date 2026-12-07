"""Retained oracle for default module lists shown by run-start previews."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_vii.contracts import _PRESETS
from deploy_workflow.inbox import activity, runs
from deploy_workflow.inbox.runs import Record
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import LaunchRefused, _verify_approved_preset_plan
from deploy_workflow.run_start import submissions
from proof.admission import AGREEMENT, FILING, PORTFOLIO
from proof.test_launcher import open_offline_scheduler, upload_case

BEFORE = (
    "CP-0",
    "CP-1",
    "CP-MODEL",
    "CP-1A",
    "CP-1B",
    "CP-1D",
    "CP-DR",
    "CP-2E",
    "CP-5",
)
ROLLOUT = (
    "CP-0",
    "CP-1",
    "CP-MODEL",
    "CP-1A",
    "CP-1B",
    "CP-1D",
    "CP-DR",
    "CP-NEWS",
    "CP-2E",
    "CP-5",
)
OLDER_PIN = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-DR",
    "CP-4",
    "CP-2",
    "CP-2A",
    "CP-2E",
    "CP-2D",
    "CP-2G",
    "CP-3C",
    "CP-3",
    "CP-5",
    "CP-6",
)
OLDER_ORDER = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-DR",
    "CP-4",
    "CP-2",
    "CP-2A",
    "CP-2E",
    "CP-2D",
    "CP-2G",
    "CP-3C",
    "CP-3",
    "CP-5",
    "CP-6",
)
APPROVED_ORDER = (
    "CP-0",
    "CP-1",
    "CP-MODEL",
    "CP-1A",
    "CP-1B",
    "CP-DR",
    "CP-NEWS",
    "CP-1C",
    "CP-1D",
    "CP-2",
    "CP-2A",
)
ORDER_WITH_CP8 = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-1B",
    "CP-DR",
    "CP-NEWS",
    "CP-1C",
    "CP-1D",
    "CP-2",
    "CP-2A",
    "CP-8",
)
REORDERED_WITH_CP8 = (
    "CP-0",
    "CP-1",
    "CP-1A",
    "CP-1B",
    "CP-NEWS",
    "CP-DR",
    "CP-1C",
    "CP-1D",
    "CP-2",
    "CP-2A",
    "CP-8",
)


def test_default_preview_binds_the_visible_modules(monkeypatch):
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING, PORTFOLIO, AGREEMENT)
        context = json.loads(Path("cases/context/research-minimal.json").read_text())
        context["run"].update(
            pathway="earnings_update",
            as_of="2025-03-31",
            cutoff="2025-03-31",
            case_kind="synthetic",
        )
        context["identity"].update(
            issuer_name="Northbridge Synthetic Group",
            issuer_id="northbridge-synthetic-group",
        )
        context["attachments"].update(legal_documents="executed", portfolio_workbook=True)
        answers = submissions.validated(
            {
                "context": context,
                "modules": [],
                "max_turns": 32,
                "level": "basic",
                "model": "gpt",
                "effort": "balanced",
                "submitted_by": "Ana L",
            }
        )

        monkeypatch.setitem(_PRESETS, "earnings_update", BEFORE)
        before = submissions.summary(scheduler.layout, sid, answers)
        assert before.get("error") == ""

        monkeypatch.setitem(_PRESETS, "earnings_update", ROLLOUT)
        rollout = submissions.summary(scheduler.layout, sid, answers)
        assert rollout.get("error") == ""

        before_modules = tuple(before["modules"])
        rollout_modules = tuple(rollout["modules"])
        assert before_modules != rollout_modules
        assert rollout_modules == (
            before_modules[: before_modules.index("CP-2E")]
            + ("CP-NEWS",)
            + before_modules[before_modules.index("CP-2E") :]
        )
        assert before["digest"] != rollout["digest"]
        pinned = tuple(rollout["preset_modules"])
        assert tuple(m for m in pinned if m != "CP-MODEL") == rollout_modules
        assert "CP-MODEL" in pinned
        assert "CP-NEWS" in pinned
        assert "CP-8" not in pinned
        approval = submissions.issued_approval(scheduler.layout, sid)
        assert approval.preset_modules == pinned


def test_default_resume_reuses_the_approved_preset_identity():
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING, PORTFOLIO, AGREEMENT)
        context = json.loads(Path("cases/context/research-minimal.json").read_text())
        context["run"].update(
            pathway="credit_snapshot",
            as_of="2025-03-31",
            cutoff="2025-03-31",
            case_kind="synthetic",
        )
        context["identity"].update(
            issuer_name="Northbridge Synthetic Group",
            issuer_id="northbridge-synthetic-group",
        )
        context["attachments"].update(legal_documents="executed", portfolio_workbook=True)
        answers = submissions.validated(
            {
                "context": context,
                "modules": [],
                "max_turns": 32,
                "level": "basic",
                "model": "gpt",
                "effort": "balanced",
                "submitted_by": "Ana L",
            }
        )
        summary = scheduler.issue_summary(sid, answers)
        assert summary.get("error") == ""
        record = scheduler.submit(sid, answers, summary["digest"])
        drop = scheduler.layout.drops / record.id
        args = cpos_launch._parser().parse_args(
            runs.command(
                scheduler.layout,
                record,
                drop / "context.json",
                launcher=(),
                ruling=None,
            )
        )
        original = cpos_launch.prepare(
            args.context,
            args.sources,
            args.out,
            config=args.config,
            cap=args.cap,
            modules=args.modules,
            approved_preset_modules=args.approved_preset_modules,
            workspace=scheduler.layout.engine,
            approved_history=args.approved_history,
        )
        resumed, *_ = submissions._prepare_resume_candidate(
            scheduler.layout, scheduler.layout.root / "resume-preview", drop, record
        )
        assert resumed.plan.run == original.plan.run
        assert resumed.ordered == tuple(summary["modules"])


def test_default_resume_without_a_preset_pin_directs_analyst_to_start_a_new_run(tmp_path):
    with open_offline_scheduler() as scheduler:
        layout = scheduler.layout
        record = Record(
            "legacy", "credit_snapshot", "Acme", "failed", "t", modules=(), preset_modules=None
        )
        with pytest.raises(submissions.Refused) as refusal:
            submissions._prepare_resume_candidate(
                layout, tmp_path, layout.drops / record.id, record
            )
        assert str(refusal.value) == (
            "This default module approval cannot be verified. "
            "To continue, start a new run from these files instead."
        )


def test_activity_uses_the_stored_ordered_preset_roster():
    with open_offline_scheduler() as scheduler:
        layout = scheduler.layout
        run_id = "20261207-000001-01"
        (layout.runs / run_id).mkdir(parents=True)
        record = Record(
            id=run_id,
            pathway="credit_snapshot",
            folder="Northbridge Synthetic Group",
            status="queued",
            claimed_at="2026-12-07T00:00:00Z",
            issuer_id="northbridge-synthetic-group",
            issuer_name="Northbridge Synthetic Group",
            as_of="2025-03-31",
            preset_modules=OLDER_PIN,
        )
        runs.save(layout, record)
        [stored] = runs.load_all(layout)
        snapshot = activity.snapshot(layout, [stored], now=datetime(2026, 12, 7, tzinfo=UTC))
        [entry] = snapshot["runs"]
        roster = tuple(module for module, _ in entry["modules"] if module != "Report")
    assert roster == OLDER_ORDER


def test_approved_plan_keeps_order_with_optional_cp8_and_model_marker():
    assert sorted(m for m in APPROVED_ORDER if m not in {"CP-MODEL", "CP-8"}) == sorted(
        m for m in ORDER_WITH_CP8 if m != "CP-8"
    )
    _verify_approved_preset_plan(APPROVED_ORDER, ORDER_WITH_CP8)
    with pytest.raises(LaunchRefused, match="approved default module plan has changed"):
        _verify_approved_preset_plan(APPROVED_ORDER, REORDERED_WITH_CP8)


def test_explicit_module_selection_keeps_its_existing_digest_and_command():
    with open_offline_scheduler() as scheduler:
        sid = upload_case(scheduler, FILING, PORTFOLIO, AGREEMENT)
        context = json.loads(Path("cases/context/research-minimal.json").read_text())
        context["run"].update(
            pathway="earnings_update",
            as_of="2025-03-31",
            cutoff="2025-03-31",
            case_kind="synthetic",
        )
        context["identity"].update(
            issuer_name="Northbridge Synthetic Group",
            issuer_id="northbridge-synthetic-group",
        )
        context["attachments"].update(legal_documents="executed", portfolio_workbook=True)
        answers = submissions.validated(
            {
                "context": context,
                "modules": ["CP-0", "CP-1"],
                "max_turns": 32,
                "level": "basic",
                "model": "gpt",
                "effort": "balanced",
                "submitted_by": "Ana L",
            }
        )
        preview = submissions.summary(scheduler.layout, sid, answers)
        assert preview.get("error") == ""
        assert "preset_modules" not in preview
        approval = submissions.issued_approval(scheduler.layout, sid)
        assert approval.preset_modules is None
        assert preview["digest"] == approval.digest


def test_legacy_issued_approval_has_no_frozen_default_selection():
    approval = submissions._parse_issued_lines(["a" * 64, "none", "cap=20"])
    assert approval.preset_modules is None
