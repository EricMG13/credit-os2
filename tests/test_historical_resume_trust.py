"""Historical authority instructions survive the real scheduler and live launcher."""

import json
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
import test_run_fault_resume as resume_fixture
from inbox_fixtures import layout, pump, settings, status
from test_cpos_launch import context_file

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch_prompts import GROUNDING_REVIEW_BLOCK
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]


def _primary_context(folder: Path, pathway: str) -> Path:
    context = context_file(folder, pathway)
    data = json.loads(context.read_bytes())
    data["run"].update(run_type="primary", deal_stage="marketed")
    context.write_text(json.dumps(data), encoding="utf-8")
    return context


def _write_historical_launcher(root: Path) -> Path:
    resume_fixture._write_test_launcher(root)
    launcher = root / "historical_resume.py"
    launcher.write_text(
        """\
import json
import os
import sys

from _resume_test_launcher import main
from deploy_workflow.owners import cpos_launch

if json.loads(os.environ['RESUME_TEST_PLAN']).get('historical'):
    prepare = cpos_launch.prepare

    def historical_prepare(*args, **kwargs):
        return prepare(*args, **(kwargs | {'resume_trust': ()}))

    cpos_launch.prepare = historical_prepare

raise SystemExit(main(sys.argv[1:]))
""",
        encoding="utf-8",
    )
    return launcher


def _change_cp5_scope(directory: Path, workflow: dict) -> None:
    pin = workflow["instructions"]["CP-5"]
    path = directory / pin["path"]
    instructions = path.read_bytes() + GROUNDING_REVIEW_BLOCK.encode()
    path.write_bytes(instructions)
    pin["sha256"] = sha256(instructions).hexdigest()
    (directory / "workflow.json").write_text(json.dumps(workflow), encoding="utf-8")


@pytest.mark.parametrize("approval", ["current", "legacy", "changed"])
def test_scheduled_resume_keeps_historical_authority_and_reuses_cp0(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, approval: str
) -> None:
    launcher = _write_historical_launcher(root)
    monkeypatch.setattr(resume_fixture, "context_file", _primary_context)
    monkeypatch.setenv(cpos_launch.PARALLEL_VARIABLE, "1")
    calls = root / "provider-attempts.log"
    plan = {"calls_log": str(calls), "fail_on": "CP-1"}
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps(plan | {"historical": True}))
    scheduler = Scheduler(settings(root, launcher=(sys.executable, str(launcher))))
    old = resume_fixture._upload_and_submit(scheduler, root, tmp_path)
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    assert resume_fixture._read_calls(calls) == ["CP-0", "CP-1"]

    old_dir = layout(root).runs / old.id
    old_workflow = json.loads((old_dir / "workflow.json").read_bytes())
    for module, field in (("CP-0", b"`document_coverage`"), ("CP-5", b"`grounding_review`")):
        assert field not in (old_dir / old_workflow["instructions"][module]["path"]).read_bytes()
    (old_request,) = (old_dir / "requests/CP-0").glob("*/1.request.json")
    with monkeypatch.context() as legacy:
        if approval == "legacy":
            digest = submissions._resume_digest
            legacy.setattr(
                submissions, "_resume_digest", lambda data: digest(replace(data, resume_trust=None))
            )
        preview = scheduler.issue_resume_preview(old.id)
        assert preview["accepted_modules"] == ["CP-0"]
        resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")

    calls.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps(plan))
    if approval == "changed":
        # CP-5 was never reached. Changing its pinned prompt leaves the staged CP-0 bytes intact.
        _change_cp5_scope(old_dir, old_workflow)
    pump(scheduler, lambda: status(root) == ["failed", "failed"], limit=120)
    resumed_dir = layout(root).runs / resumed.id
    if approval == "changed":
        [_, rejected] = runs.load_all(layout(root))
        assert rejected.id == resumed.id
        assert "changed before the run could start" in rejected.reason
        assert not (resumed_dir / "workflow.json").exists()
        assert resume_fixture._read_calls(calls) == []
        return

    resumed_workflow = json.loads((resumed_dir / "workflow.json").read_bytes())
    assert resumed_workflow["instructions"] == old_workflow["instructions"]
    assert resume_fixture._read_calls(calls) == ["CP-1"]
    (resumed_request,) = (resumed_dir / "requests/CP-0").glob("*/1.request.json")
    assert resumed_request.parent.name == old_request.parent.name
    assert resumed_request.read_bytes() == old_request.read_bytes()
