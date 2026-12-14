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
import os
import shutil
import sys
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest
from inbox_fixtures import layout, pump, settings, status
from test_run_fault_resume import _read_calls, _write_test_launcher
from test_run_fault_resume import _upload_and_submit as _submit

from deploy_vii import registry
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
from deploy_workflow.run_events import read_events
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
    *,
    fail_delay: int = 0,
    **opts: Any,
) -> tuple[Scheduler, Record, Path]:
    # One module at a time unless asked: with no limit CP-1A is often accepted beside a failed CP-1.
    width: int | None = opts.pop("width", 1)  # None: unset, the default of no limit
    if width is None:
        monkeypatch.delenv("CREDIT_OS_PARALLEL_MODULES", raising=False)
    else:
        monkeypatch.setenv("CREDIT_OS_PARALLEL_MODULES", str(width))
    opts.setdefault("pathway", "lite_credit_assessment")
    monkeypatch.setattr(cpos_launch, "update_library_at", update_library_at)
    launcher = _write_test_launcher(root)
    calls_log = root / "calls.log"
    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"calls_log": str(calls_log), "fail_on": fail_on, "fail_delay": fail_delay}),
    )
    scheduler = Scheduler(settings(root, launcher=(sys.executable, launcher)))
    _submit(scheduler, root, tmp_path, **opts)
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
    # Cap: the remaining estimate (4.43) plus the one-call hold (7.17) is 11.60, which
    # `_compute_resume_budget` rounds up to the whole dollar (ROUND_CEILING), 12, under the ceiling.
    assert Decimal(preview["hold"]) + _estimate(REMAINING_WITHOUT_CP1) == Decimal("11.60")
    assert (Decimal(preview["hold"]) + _estimate(REMAINING_WITHOUT_CP1)).to_integral_value(
        ROUND_CEILING
    ) == Decimal(12)
    assert Decimal(preview["cap_ceiling"]) >= 12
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
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2E", pathway="credit_snapshot")
    before = scheduler.issue_resume_preview(old.id)
    reads = registry.dependencies(tuple(before["ordered_modules"]))
    assert "CP-1B" not in reads["CP-4"]
    assert "CP-1D" in reads["CP-4"]
    assert "CP-1B" in reads["CP-1D"]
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


def test_rk6_a_revoked_signal_item_after_a_gap_is_refused(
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

    def revoked(admitted: AdmittedSignalSet) -> None:
        assert item in admitted.items
        raise SignalAuthorityRevoked("signal_ai_revoked")

    monkeypatch.setattr(submissions, "_read_accepted_fp", carrying)
    monkeypatch.setattr(cpos, "make_signal_authority_verifier", lambda _root: revoked)
    with pytest.raises(submissions.Refused, match="^signal_ai_revoked$"):
        scheduler.issue_resume_preview(old.id)


# The reads of the Lite plan, written out from the docstring (not from production code).
LITE_READS = {
    "CP-0": [],
    "CP-1": ["CP-0"],
    "CP-1A": ["CP-0"],
    "CP-1B": ["CP-0", "CP-1"],
    "CP-DR": ["CP-0", "CP-1"],
    "CP-NEWS": ["CP-0", "CP-1"],
    "CP-1C": ["CP-0", "CP-1", "CP-DR"],
    "CP-1D": ["CP-0", "CP-1", "CP-1B"],
    "CP-2": ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1C", "CP-1D", "CP-DR", "CP-NEWS"],
    "CP-2A": ["CP-0", "CP-1", "CP-1B", "CP-2"],
}


def _accepted_on_disk(root: Path, run_id: str) -> set[str]:
    """Modules whose request folder holds a request, an answer and its review."""
    found: set[str] = set()
    for module in ORDERED:
        folder = root / "_engine/runs" / run_id / "requests" / module
        if folder.is_dir() and any(
            (fp / "1.request.json").is_file()
            and (fp / "1.response.md").is_file()
            and (fp / "1.review.json").is_file()
            for fp in folder.iterdir()
        ):
            found.add(module)
    return found


def _expected_reuse(on_disk: set[str]) -> tuple[list[str], list[str]]:
    reused: list[str] = []
    for module in ORDERED:
        if module in on_disk and all(read in reused for read in LITE_READS[module]):
            reused.append(module)
    return reused, [m for m in ORDERED if m not in reused]


def _finish(scheduler: Scheduler, root: Path, run_id: str) -> Record:
    pump(
        scheduler,
        lambda: all(r.status not in ("queued", "running") for r in load_all(layout(root))),
        limit=120,
    )
    return {r.id: r for r in load_all(layout(root))}[run_id]


def test_a_stop_made_with_modules_in_flight_is_resumed_twice_and_finishes(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, calls_log = _stopped(root, tmp_path, monkeypatch, "CP-1", fail_delay=3, width=4)
    first = scheduler.issue_resume_preview(old.id)
    # From the plan's reads alone: CP-0 and CP-1A do not read CP-1; the other eight do or follow it.
    assert first["accepted_modules"] == ["CP-0", "CP-1A"]
    assert first["remaining_modules"] == REMAINING_WITHOUT_CP1
    assert first["estimated_remaining"] == f"{_estimate(REMAINING_WITHOUT_CP1):.2f}"

    calls_log.unlink()
    monkeypatch.setenv(
        "RESUME_TEST_PLAN",
        json.dumps({"calls_log": str(calls_log), "fail_on": "CP-1B", "fail_delay": 3}),
    )
    r1 = scheduler.resume(old.id, first["digest"], submitted_by="Alex M")
    stopped = _finish(scheduler, root, r1.id)
    assert stopped.status == "failed"
    calls = _read_calls(calls_log)
    assert "CP-0" not in calls
    assert "CP-1A" not in calls
    assert len(calls) == len(set(calls))

    second = scheduler.issue_resume_preview(r1.id)
    on_disk = _accepted_on_disk(root, r1.id)
    reused, rest = _expected_reuse(on_disk)
    assert second["accepted_modules"] == reused
    assert second["remaining_modules"] == rest
    assert {"CP-0", "CP-1A", "CP-1"} <= set(reused)
    assert "CP-1B" in rest

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    r2 = scheduler.resume(r1.id, second["digest"], submitted_by="Alex M")
    staged = submissions.staged_resume_approval(layout(root), r2, layout(root).drops / r2.id)
    assert staged.digest == second["digest"]
    finished = _finish(scheduler, root, r2.id)
    assert finished.status == "finished", finished.reason
    final_calls = _read_calls(calls_log)
    assert sorted(final_calls) == sorted(rest)
    assert len(final_calls) == len(set(final_calls))


def test_at_the_default_no_limit_resume_reuses_what_the_reads_and_the_disk_allow(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The variable is unset, so the first run has no limit and the resumed run has none either.
    scheduler, old, calls_log = _stopped(
        root, tmp_path, monkeypatch, "CP-1B", fail_delay=3, width=None
    )
    assert "CREDIT_OS_PARALLEL_MODULES" not in os.environ
    on_disk = _accepted_on_disk(root, old.id)
    # Worked out here from LITE_READS and the disk: accepted, and everything it reads reused.
    reused: set[str] = set()
    for module in ORDERED:
        if module in on_disk and all(read in reused for read in LITE_READS[module]):
            reused.add(module)
    rest = [m for m in ORDERED if m not in reused]
    assert {"CP-0", "CP-1"} <= reused
    assert "CP-1B" in rest
    assert "CP-1D" in rest  # reads CP-1B, which failed

    preview = scheduler.issue_resume_preview(old.id)
    assert set(preview["accepted_modules"]) == reused
    assert preview["accepted_modules"] == [m for m in ORDERED if m in reused]
    assert preview["remaining_modules"] == rest
    # The stopped run really started with no limit: its launch recorded every module at once.
    widths = [
        event["modules_at_once"]
        for log in sorted((root / "_engine/runs" / old.id).rglob("events.jsonl"))
        for event in read_events(log)
        if event["event"] == "launch_started"
    ]
    assert widths == [len(ORDERED)]

    calls_log.unlink()
    monkeypatch.setenv("RESUME_TEST_PLAN", json.dumps({"calls_log": str(calls_log)}))
    resumed = scheduler.resume(old.id, preview["digest"], submitted_by="Alex M")
    finished = _finish(scheduler, root, resumed.id)
    assert finished.status == "finished", finished.reason
    calls = _read_calls(calls_log)
    assert sorted(calls) == sorted(rest)
    assert len(calls) == len(set(calls))


def test_a_saved_answer_that_no_longer_passes_its_checks_is_skipped_with_its_readers(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    real = cpos._checked_handoff

    def failing_for_cp1(task: Any, response: bytes, check: Any) -> Any:
        if task.module_id == "CP-1":
            return ["simulated: no longer passes"]
        return real(task, response, check)

    monkeypatch.setattr(cpos, "_checked_handoff", failing_for_cp1)
    preview = scheduler.issue_resume_preview(old.id)
    assert preview["accepted_modules"] == ["CP-0", "CP-1A"]
    assert preview["remaining_modules"] == REMAINING_WITHOUT_CP1


def test_a_module_whose_inputs_cannot_be_built_is_skipped_with_its_readers(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A")
    real = submissions._module_task_inputs_with_signal

    def none_for_cp1(prepared: Any, module_id: str, *args: Any, **kwargs: Any) -> Any:
        return None if module_id == "CP-1" else real(prepared, module_id, *args, **kwargs)

    monkeypatch.setattr(submissions, "_module_task_inputs_with_signal", none_for_cp1)
    preview = scheduler.issue_resume_preview(old.id)
    assert preview["accepted_modules"] == ["CP-0", "CP-1A"]
    assert preview["remaining_modules"] == REMAINING_WITHOUT_CP1


def test_a_module_whose_web_citations_fail_is_skipped_with_its_readers(
    root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scheduler, old, _ = _stopped(root, tmp_path, monkeypatch, "CP-2A", case_kind="public")
    real = submissions._verify_module_web_citations

    def refuse_cp_dr(live_dir: Path, module_id: str, resp: bytes, **kwargs: Any) -> bool:
        return False if module_id == "CP-DR" else real(live_dir, module_id, resp, **kwargs)

    monkeypatch.setattr(submissions, "_verify_module_web_citations", refuse_cp_dr)
    preview = scheduler.issue_resume_preview(old.id)
    # CP-DR fails its check; CP-1C and (through it) CP-2 and CP-2A read CP-DR; CP-NEWS does not.
    assert preview["accepted_modules"] == ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-NEWS", "CP-1D"]
    assert preview["remaining_modules"] == ["CP-DR", "CP-1C", "CP-2", "CP-2A"]
