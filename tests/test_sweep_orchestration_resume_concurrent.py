"""Sweep ORCHESTRATION-Q-012: concurrent Resume of one digest is idempotent, not refused."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from test_run_fault_resume import _make_stopped_run

from deploy_workflow.inbox.runs import load_all
from deploy_workflow.owners import cpos_launch
from deploy_workflow.owners.cpos_launch import update_library_at
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]


def test_concurrent_resume_of_one_digest_replays_one_run(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    scheduler, old = _make_stopped_run(root, tmp_path, monkeypatch, fail_on="CP-1")
    digest = scheduler.issue_resume_preview(old.id, None)["digest"]
    outcomes: list[tuple[str, str]] = []

    def go() -> None:
        try:
            outcomes.append(
                ("ok", scheduler.resume(old.id, digest, actor=None, submitted_by="Alex M").id)
            )
        except submissions.Refused as error:  # the false refusal under test
            outcomes.append(("err", str(error)))

    threads = [threading.Thread(target=go) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    resumed = [r.id for r in load_all(scheduler.layout) if r.resumed_from == old.id]
    assert len(resumed) == 1
    assert sorted(outcomes) == [("ok", resumed[0])] * 4
