"""P10 Q-07: a linked `live/` or `requests/<module>/` folder is refused, nothing outside is read."""

import os
from pathlib import Path

from deploy_workflow.credit_os import evidence


def test_linked_live_folder_is_refused_and_named(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "calls.jsonl").write_text('{"module_id": "OUTSIDE-MODULE"}\n')
    run = tmp_path / "runs" / "run-1"
    run.mkdir(parents=True)
    os.symlink(outside, run / "live", target_is_directory=True)
    issues: list[str] = []
    assert evidence.run_calls(run, "run-1", issues) == []
    assert len(issues) == 1
    assert issues[0].startswith("run-1: live/calls.jsonl could not be read")


def test_linked_request_module_folder_is_refused_and_named(tmp_path: Path) -> None:
    out = tmp_path / "out-req" / "r1"
    out.mkdir(parents=True)
    (out / "1.method-checks.json").write_text('{"checks": [{"status": "agreed"}]}')
    run = tmp_path / "runs" / "run-1"
    (run / "requests").mkdir(parents=True)
    os.symlink(tmp_path / "out-req", run / "requests" / "CP-1", target_is_directory=True)
    assert evidence.check_files(run / "requests" / "CP-1") == {}
    issues: list[str] = []
    found = evidence.run_script_checks(
        run, {"modules": {"CP-1": {"outputs": []}}, "folder": "run-1"}, {}, issues
    )
    assert found == []
    assert len(issues) == 1
    assert "requests/CP-1" in issues[0]
