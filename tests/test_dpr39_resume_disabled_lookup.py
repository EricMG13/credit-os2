"""Resume a stopped synthetic run that cites a known URL from its local filing."""

import json
import sys
from pathlib import Path

import pytest
from inbox_fixtures import layout, pump, settings, status
from test_run_fault_resume import _upload_and_submit, _write_test_launcher, issuer_folder

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.scheduler import Scheduler

pytest_plugins = ["inbox_fixtures"]
SOURCE_URL = "https://www.fca.org.uk/filings/annual"


def test_resume_keeps_accepted_handoff_when_web_lookup_was_off(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def local_filing(base: Path) -> Path:
        folder = issuer_folder(base)
        with (folder / "annual.txt").open("a", encoding="utf-8") as filing:
            filing.write(f"\nFiled at {SOURCE_URL}.\n")
        return folder

    monkeypatch.setattr("test_run_fault_resume.issuer_folder", local_filing)
    launcher = Path(_write_test_launcher(root))
    original = launcher.read_text()
    original_call = '        call = ToolCall("1", "write_handoff", {"markdown": text})'
    assert original_call in original
    sources = (
        "| Source | Original publication location |\n"
        "| --- | --- |\n"
        f"| annual.txt | {SOURCE_URL} |\n\n"
    )
    replacement = (
        '        if module_id == "CP-DR":\n'
        f'            text = text.replace("## Findings", {sources!r} + "## Findings", 1)\n'
        + original_call
    )
    launcher.write_text(original.replace(original_call, replacement))
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"fail_on": "CP-2", "billed_usd": "0"}))
    scheduler = Scheduler(settings(root, launcher=(sys.executable, str(launcher))))
    _upload_and_submit(scheduler, root, tmp_path, pathway="lite_credit_assessment")
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    lay = layout(root)
    [old] = runs.load_all(lay)
    old_run = lay.runs / old.id
    assert not json.loads((old_run / "live/loop.json").read_text()).get("web_lookup")
    [retained] = (old_run / "requests/CP-DR").glob("*/1.response.md")
    assert SOURCE_URL in retained.read_text()
    [review] = (old_run / "requests/CP-DR").glob("*/1.review.json")
    assert json.loads(review.read_text())["issues"] == []
    preview = scheduler.issue_resume_preview(old.id)
    assert "CP-DR" in preview["accepted_modules"], (
        preview["accepted_modules"],
        preview["remaining_modules"],
    )
