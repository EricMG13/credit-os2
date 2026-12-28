"""D-RUN-006 / T-RUN-012-E10: a stopped run whose resume chain finished is not resumed again."""

import json
import sys
from pathlib import Path

import pytest
from inbox_fixtures import layout, pump, settings, status
from test_run_fault_resume import _upload_and_submit, _write_test_launcher

from deploy_workflow.inbox.runs import Record, load_all
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import update_library_at
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]


def _ended(scheduler: Scheduler, root: Path, run: Record) -> Record:
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    return next(r for r in load_all(layout(root)) if r.id == run.id)


def test_chain_finished_refused(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SYNTHETIC runs through the canned test launcher of tests/test_run_fault_resume.py.
    # These runs are made one module at a time: with no limit CP-1A is often accepted beside CP-1.
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler = Scheduler(settings(root, launcher=(sys.executable, _write_test_launcher(root))))
    plan = {"calls_log": str(root / "calls.log")}
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps(plan | {"fail_on": "CP-1"}))
    a = _upload_and_submit(scheduler, root, tmp_path, pathway="lite_credit_assessment")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps(plan | {"fail_on": "CP-1A"}))
    b = _ended(
        scheduler,
        root,
        scheduler.resume(a.id, scheduler.issue_resume_preview(a.id)["digest"], submitted_by="Al M"),
    )
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps(plan))
    c = _ended(
        scheduler,
        root,
        scheduler.resume(b.id, scheduler.issue_resume_preview(b.id)["digest"], submitted_by="Al M"),
    )
    assert (b.resumed_from, b.status, c.resumed_from, c.status) == (
        a.id,
        "failed",
        b.id,
        "finished",
    )
    try:
        preview = scheduler.issue_resume_preview(a.id)
    except submissions.Refused as refused:
        assert "finished" in str(refused), str(refused)
    else:
        approved = submissions.issued_resume_approval(layout(root), a.id, None).digest
        pytest.fail(
            f"run A previews again as a new paid run: cap {preview['cap']}, remaining "
            f"{preview['remaining_modules']}, approval issued: {approved == preview['digest']}"
        )
