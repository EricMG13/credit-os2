"""Sweep ORCHESTRATION-Q-002: the resume preview lists analytical modules, never CP-5 audits."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from test_run_fault_resume import _make_stopped_run

from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import update_library_at
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]


def test_resume_preview_leaves_audit_ids_out_of_module_lists(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    real = submissions.inspect_resume

    def hybrid(*args, **kwargs):
        plan = real(*args, **kwargs)
        audit_done = (
            dataclasses.replace(plan.accepted[0], module_id="CP-5Q0") if plan.accepted else None
        )
        return dataclasses.replace(
            plan,
            accepted=(*plan.accepted, *([audit_done] if audit_done else [])),
            remaining=(*plan.remaining, "CP-5QL1", "CP-5Q2A"),
        )

    monkeypatch.setattr(submissions, "inspect_resume", hybrid)
    reply = submissions.resume_preview(scheduler.layout, old.id)
    assert reply["remaining_modules"]
    assert reply["accepted_modules"]
    assert all(not m.startswith("CP-5Q") for m in reply["remaining_modules"])
    assert all(not m.startswith("CP-5Q") for m in reply["accepted_modules"])
