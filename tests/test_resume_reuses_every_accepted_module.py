"""Resume reuses every reusable accepted module, not only the leading ones (D1085).

A stopped Lite credit assessment (``pathway="lite_credit_assessment"``) is made offline by the
simulated launcher of ``test_run_fault_resume`` (one module at a time, failing on CP-2A, so every
module before CP-2A is accepted), then its request folders are edited the way a stop with several
modules in flight leaves them: some accepted answers are removed or altered.

The Lite plan's reads (``deploy_vii.registry.dependencies``), each module with what it reads:
CP-0 none; CP-1 CP-0; CP-1A CP-0; CP-1B CP-0 CP-1; CP-DR CP-0 CP-1; CP-NEWS CP-0 CP-1;
CP-1C CP-0 CP-1 CP-DR; CP-1D CP-0 CP-1 CP-1B; CP-2 CP-0 CP-1 CP-1A CP-1B CP-1C CP-1D CP-DR CP-NEWS;
CP-2A CP-0 CP-1 CP-1B CP-2.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import layout, pump, settings, status
from test_run_fault_resume import _read_calls, _write_test_launcher
from test_run_fault_resume import _upload_and_submit as _submit

from deploy_vii.contracts import MODULE_ESTIMATE_USD
from deploy_workflow.handoff_contract import (
    AdmittedSignalItem,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)
from deploy_workflow.inbox.runs import Record, load_all
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos_launch import BALANCED_HIGH_MODULES, update_library_at
from deploy_workflow.run_start import submissions

pytest_plugins = ["inbox_fixtures"]

ORDERED = ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A"]
# CP-1 failed, CP-0 and CP-1A accepted: everything else is left to run.
REMAINING_WITHOUT_CP1 = ["CP-1", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2", "CP-2A"]


def _stopped(
    root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fail_on: str,
    pathway: str = "lite_credit_assessment",
) -> tuple[Scheduler, Record, Path]:
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log), "fail_on": fail_on})
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    _submit(scheduler, root, tmp_path, pathway=pathway)
    pump(scheduler, lambda: status(root) == ["failed"], limit=120)
    [old] = load_all(layout(root))
    return scheduler, old, calls_log


def _fp_dir(root: Path, old: Record, module: str) -> Path:
    (folder,) = (root / "_engine/runs" / old.id / "requests" / module).iterdir()
    return folder


def _remove(root: Path, old: Record, *modules: str) -> None:
    """A module whose answer was never accepted leaves no accepted request folder."""
    for module in modules:
        shutil.rmtree(root / "_engine/runs" / old.id / "requests" / module)


def _alter(root: Path, old: Record, module: str) -> None:
    """Change the answer of an accepted module after acceptance."""
    answer = _fp_dir(root, old, module) / "1.response.md"
    answer.write_bytes(answer.read_bytes() + b"\nAltered after acceptance.\n")


def _estimate(remaining: list[str]) -> Decimal:
    """The measured estimate of ``remaining`` for a balanced GPT run, from the table alone."""
    total = Decimal("0.00")
    for module in remaining:
        figures = MODULE_ESTIMATE_USD[module]
        figure = figures.high if module in BALANCED_HIGH_MODULES else figures.medium
        total += figure.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return total


def test_rk1_cp0_and_cp1a_accepted_cp1_failed_resume_reuses_both(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, calls_log = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    _remove(root, old, "CP-1", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D", "CP-2")
    preview = scheduler.issue_resume_preview(old.id)
    assert preview["ordered_modules"] == ORDERED
    assert preview["accepted_modules"] == ["CP-0", "CP-1A"]
    assert preview["remaining_modules"] == REMAINING_WITHOUT_CP1
    # Cap as the current code issues it (all reviewers accept it as correct).
    assert preview["cap"] == "12"

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    assert resumed.retained_modules == ("CP-0", "CP-1A")
    # RK-5: the staged run, read before it starts, gives the digest the analyst approved.
    staged = submissions.staged_resume_approval(
        layout(root), resumed, layout(root).drops / resumed.id
    )
    assert staged.digest == preview["digest"]
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    finished = {r.id: r for r in load_all(layout(root))}[resumed.id]
    assert finished.status == "finished", finished.reason
    assert _read_calls(calls_log) == REMAINING_WITHOUT_CP1

    # RK-5: the estimate is for the remaining modules only.
    assert preview["estimated_remaining"] == f"{_estimate(REMAINING_WITHOUT_CP1):.2f}"
    assert preview["estimated_remaining"] != f"{_estimate(ORDERED[2:]):.2f}"


def test_rk2_an_altered_answer_leaves_it_and_its_readers_but_not_the_rest(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    _alter(root, old, "CP-1")
    preview = scheduler.issue_resume_preview(old.id)
    # CP-1A reads only CP-0; every other module reads CP-1 directly or through one that does.
    assert preview["accepted_modules"] == ["CP-0", "CP-1A"]
    assert preview["remaining_modules"] == REMAINING_WITHOUT_CP1


def test_rk2_an_accepted_module_two_steps_from_the_altered_one_is_left_too(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The credit snapshot plan, stopped on CP-2E, so every module before it (CP-4 among them) is
    # accepted on disk. Reads (``registry.dependencies``): CP-1B reads CP-0 CP-1; CP-1D reads CP-0
    # CP-1 CP-1B; CP-4 reads CP-0 CP-1 CP-1A CP-1D (so CP-4 reaches CP-1B only through CP-1D);
    # CP-1C and CP-DR do not read CP-1B; CP-2 and CP-2A read CP-1B directly.
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2E", "credit_snapshot")
    before = scheduler.issue_resume_preview(old.id)
    assert "CP-4" in before["accepted_modules"]
    assert before["remaining_modules"] == [
        "CP-2E", "CP-2D", "CP-2G", "CP-3C", "CP-3", "CP-5", "CP-6"
    ]  # fmt: skip
    _alter(root, old, "CP-1B")
    preview = scheduler.issue_resume_preview(old.id)
    assert preview["accepted_modules"] == ["CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS", "CP-1C"]
    assert preview["remaining_modules"] == [
        "CP-1B", "CP-1D", "CP-2", "CP-4", "CP-2A", "CP-2E", "CP-2D", "CP-2G", "CP-3C", "CP-3",
        "CP-5", "CP-6",
    ]  # fmt: skip


def test_rk3_one_module_at_a_time_stopped_at_cp1a_is_unchanged(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-1A")
    bound: list[submissions._ResumeDigestInput] = []
    real = submissions._resume_digest

    def record(data: submissions._ResumeDigestInput) -> str:
        bound.append(data)
        return real(data)

    monkeypatch.setattr(submissions, "_resume_digest", record)
    preview = scheduler.issue_resume_preview(old.id)
    # Values captured from the unchanged code at b01df2a7a.
    assert preview["accepted_modules"] == ["CP-0", "CP-1"]
    assert preview["remaining_modules"] == [
        "CP-1A",
        "CP-1B",
        "CP-DR",
        "CP-NEWS",
        "CP-1C",
        "CP-1D",
        "CP-2",
        "CP-2A",
    ]
    assert preview["cap"] == "12"
    assert preview["estimated_remaining"] == "4.67"
    # The digest itself differs between runs of the fixture (the run id carries the clock), so
    # what it binds is checked against the files on disk instead.
    (data,) = bound
    assert [item[0] for item in data.accepted_tuples] == ["CP-0", "CP-1"]
    for item in data.accepted_tuples:
        folder = _fp_dir(root, old, item[0])
        assert item[1] == folder.name
        for sha, name in zip(
            item[2:5], ("1.request.json", "1.response.md", "1.review.json"), strict=True
        ):
            assert sha == hashlib.sha256((folder / name).read_bytes()).hexdigest()
    assert data.cap == "12"


def test_rk4_cp0_not_reusable_is_still_refused(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    _remove(root, old, "CP-0")
    # CP-1 and the rest are accepted, but each reads CP-0, which is not reused.
    with pytest.raises(
        submissions.Refused, match="^No accepted modules from this run can be reused"
    ):
        scheduler.issue_resume_preview(old.id)


def test_rk6_a_revoked_signal_item_after_a_gap_is_still_refused(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    _alter(root, old, "CP-1")  # the gap: CP-1A comes after it
    item = AdmittedSignalItem(1, "news", "https://example.test/a", False, 1, 1)
    read = submissions._read_accepted_fp

    def carrying(*args: Any, **kwargs: Any) -> Any:
        loaded = read(*args, **kwargs)
        if loaded is None or kwargs.get("module_id") != "CP-1A":
            return loaded
        return (*loaded[:-1], AdmittedSignalSet("store-a", (item,)))

    def revoked(_admitted: AdmittedSignalSet) -> None:
        raise SignalAuthorityRevoked("signal_ai_revoked")

    monkeypatch.setattr(submissions, "_read_accepted_fp", carrying)
    monkeypatch.setattr(cpos, "make_signal_authority_verifier", lambda _root: revoked)
    with pytest.raises(submissions.Refused, match="^signal_ai_revoked$"):
        scheduler.issue_resume_preview(old.id)
