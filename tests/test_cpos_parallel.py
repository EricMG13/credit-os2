"""CP-OS running independent modules at once: synthetic and offline, no provider is called.

Scope: the synthetic proof case (`proof/launcher.py`, canned handoffs, no model latency). These
tests show the schedule, the cap and the byte-identity of what a run retains and publishes; they
are not a measurement of a live run's time.
"""

import errno
import faulthandler
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import warnings
from contextlib import closing
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Self

import pytest

from deploy_vii.registry import dependencies
from deploy_workflow.credit_os import library_store
from deploy_workflow.model.adapter import AdapterReply
from deploy_workflow.model.budget import Budget, BudgetExhausted, RunStopped
from deploy_workflow.model.handoff import HandoffExecutor, LedgerStop
from deploy_workflow.model.run_lock import RunDirBusy, _single_writer
from deploy_workflow.model.turn import Compaction, ToolCall, Turn, Usage
from deploy_workflow.owners import cpos, cpos_launch
from deploy_workflow.owners.cpos import (
    MAX_MODULE_WIDTH,
    HandoffTask,
    ModuleHalted,
    run_handoffs,
)
from deploy_workflow.run_events import EVENTS, append_event, progress, read_events, stop_reason
from proof import DUMMY_KEY, launcher
from proof.launcher import FILING, canned_handoff
from react_frontend import admission, sources

PROJECT = Path(__file__).resolve().parents[1]
RULING = PROJECT / "docs/rulings/2026-11-11-run-start-submit.md"
CONFIG = "copilot-sol-medium"
WAIT = 30  # seconds a test waits for another thread before it fails
RUN = 90  # seconds a launch with modules in flight may take before the test fails
HARD = 240  # seconds any one test may take before the whole run is ended with a stack dump


@pytest.fixture(autouse=True)
def _never_stalls(monkeypatch):
    """These tests start threads that wait for each other. A defect that leaves one waiting must
    fail here, not stall the suite or the tests after it.

    A launch is bounded by ``_bounded`` and fails its test when it has not ended. Whatever
    module threads it left waiting are then stopped here: every board made during the test is
    halted, which refuses the next call of each module thread, and the test fails if a module
    thread is still alive after that. The module threads are daemon threads, so even one stuck
    elsewhere cannot keep the process from exiting. Last, after ``HARD`` seconds in one test
    every thread's stack is written and the process exits."""
    from deploy_workflow.owners import cpos

    boards = []
    made = cpos._Board.__init__

    def recorded(self, ordered, handoffs):
        made(self, ordered, handoffs)
        boards.append(self)

    monkeypatch.setattr(cpos._Board, "__init__", recorded)
    faulthandler.dump_traceback_later(HARD, exit=True)
    yield
    faulthandler.cancel_dump_traceback_later()
    for board in boards:
        board.halt("the launch was stopped before its next call")
    deadline = time.monotonic() + 10
    while _module_threads() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not _module_threads(), "module threads were left running by this test"


def _module_threads() -> list[str]:
    return [t.name for t in threading.enumerate() if t.name.startswith("cpos-module")]


def _bounded(launch, limit: float = RUN):
    """``launch()`` on a thread of its own, its result returned or its exception raised here; an
    assertion failure when it has not ended after ``limit`` seconds."""
    done: list = []

    def run() -> None:
        try:
            done.append((launch(), None))
        except BaseException as error:  # noqa: BLE001 -- raised again below, interrupts included
            done.append((None, error))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(limit)
    assert done, f"the launch had not ended after {limit} s"
    result, error = done[0]
    if error is not None:
        raise error
    return result


# ---------------------------------------------------------------- the synthetic case


def workspace(root: Path) -> tuple[Path, Path]:
    """The proof's context and upload under ``root``: (context file, sources folder)."""
    data = json.loads((PROJECT / "cases/context/research-minimal.json").read_text())
    data["run"].update(
        pathway="credit_snapshot", as_of="2025-04-30", cutoff="", case_kind="synthetic"
    )
    data["identity"].update(issuer_name="Example Synthetic Group", issuer_id="example")
    data["attachments"]["legal_documents"] = "none"
    drop = root / "drop"
    drop.mkdir(parents=True)
    shutil.copy(FILING, drop / FILING.name)
    context = root / "context.json"
    context.write_text(json.dumps(data))
    return context, drop


class Case:
    """The synthetic plan as a provider-free manifest, and the canned answer of each module."""

    def __init__(self, root: Path, modules: tuple[str, ...] | None = None) -> None:
        context, drop = workspace(root)
        prepared = cpos_launch.prepare(
            context, drop, root / "prepared", config=CONFIG, cap="25", prior="none", modules=modules
        )
        plan = json.loads(prepared.manifest.read_text())
        plan["execution"], plan["provider_cap_usd"] = "synthetic", "0"
        self.manifest = prepared.directory / "synthetic.json"
        self.manifest.write_text(json.dumps(plan))
        self.ordered = tuple(prepared.ordered)
        self.check = cpos_launch.checker(prepared.layout)
        self.case = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
        self.root = root

    def answer(self, task: HandoffTask) -> bytes:
        context = {
            "module_id": task.module_id,
            "sources": {n: hashlib.sha256(raw).hexdigest() for n, raw in task.sources.items()},
            "handoffs": {
                m: {"sha256": hashlib.sha256(raw).hexdigest()} for m, raw in task.handoffs.items()
            },
        }
        return canned_handoff(context, self.case, gated=True).encode()

    def run(self, name: str, execute, width: int | None, check=None, manifest=None, **more) -> Path:
        """One launch into ``self.root / name``. With modules in flight it is bounded
        (``_bounded``); one at a time it runs on the calling thread, as the loop does."""
        out = self.root / name

        def launch() -> Path:
            return run_handoffs(
                manifest or self.manifest,
                out,
                execute=execute,
                check=check or self.check,
                events=out,
                width=width,
                **more,
            )

        return launch() if width == 1 else _bounded(launch)

    def revised(self, name: str, *modules: str) -> Path:
        """A copy of the manifest in which each of ``modules`` has a changed instruction: the
        documented repair of a module whose request was sent and not answered."""
        plan = json.loads(self.manifest.read_text())
        for module_id in modules:
            old = self.manifest.parent / plan["instructions"][module_id]["path"]
            new = old.with_name(f"{name}-{module_id}.md")
            new.write_bytes(old.read_bytes() + b"\nState every figure with its period.\n")
            plan["instructions"][module_id] = {
                "path": str(new.relative_to(self.manifest.parent)),
                "sha256": hashlib.sha256(new.read_bytes()).hexdigest(),
            }
        manifest = self.manifest.with_name(f"{name}.json")
        manifest.write_text(json.dumps(plan))
        return manifest

    def events(self, name: str, kind: str) -> list[str]:
        found = read_events(self.root / name / EVENTS)
        return [e["module"] for e in found if e["event"] == kind]


@pytest.fixture(scope="module")
def case(tmp_path_factory) -> Case:
    return Case(tmp_path_factory.mktemp("case"))


def _until(condition, what: str) -> None:
    """Wait for ``condition`` (a state another thread reaches), failing after ``WAIT`` seconds."""
    deadline = time.monotonic() + WAIT
    while not condition():
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        time.sleep(0.005)


def _tree(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


# ---------------------------------------------------------------- the schedule


def test_two_independent_modules_are_in_flight_at_once(case, tmp_path_factory):
    """CP-1 and CP-1A each need CP-0 only. Each answer waits until the other has started: with one
    module at a time the second never starts, and the wait fails."""
    together = threading.Barrier(2, timeout=WAIT)
    threads = {}

    def execute(task: HandoffTask) -> bytes:
        threads[task.module_id] = threading.current_thread().name
        if task.module_id in ("CP-1", "CP-1A"):
            together.wait()
        return case.answer(task)

    assert case.run("overlap", execute, 2).is_file()
    assert threads["CP-1"] != threads["CP-1A"]
    assert sorted(case.events("overlap", "module_accepted")) == sorted(case.ordered)

    alone = threading.Barrier(2, timeout=0.5)

    def serial(task: HandoffTask) -> bytes:
        if task.module_id in ("CP-1", "CP-1A"):
            alone.wait()
        return case.answer(task)

    with pytest.raises(threading.BrokenBarrierError):
        case.run("no-overlap", serial, 1)


@pytest.mark.parametrize("width", [2, MAX_MODULE_WIDTH])
def test_the_width_is_never_exceeded_and_a_module_starts_only_after_its_producers(case, width):
    lock = threading.Lock()
    flying: set[str] = set()
    most = 0
    done: list[str] = []
    seen: dict[str, set[str]] = {}

    def execute(task: HandoffTask) -> bytes:
        nonlocal most
        with lock:
            flying.add(task.module_id)
            most = max(most, len(flying))
            seen[task.module_id] = set(done)
        time.sleep(0.02)  # long enough for every free slot to be filled
        with lock:
            flying.discard(task.module_id)
            done.append(task.module_id)
        return case.answer(task)

    case.run(f"width-{width}", execute, width)
    assert 2 <= most <= width
    producers = dependencies(case.ordered)
    for module_id in case.ordered:
        assert producers[module_id] <= seen[module_id], module_id
    assert case.ordered[-1] == "CP-6" and seen["CP-6"] == set(case.ordered) - {"CP-6"}


def test_a_module_that_finishes_while_others_are_started_is_still_accepted(case, monkeypatch):
    """A module can finish between the scheduler's starts and its wait. The modules after it can
    only be accepted after it, so the scheduler must not wait for them alone: here the scheduler
    is held after it started CP-1 and CP-1A until CP-1 has finished, unlanded."""
    from concurrent.futures import wait

    from deploy_workflow.owners import cpos

    take_off = cpos._ModuleLoop._take_off

    def held_take_off(self, board, pool, width):
        take_off(self, board, pool, width)
        if "CP-1A" in self.flights and "CP-1" not in self.selected:
            wait([self.flights["CP-1"][1]], timeout=WAIT)  # CP-1 has finished, unlanded

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", held_take_off)
    done: list[Path | Exception] = []

    def run() -> None:
        try:
            done.append(case.run("lost-finish", case.answer, 2))
        except Exception as error:  # noqa: BLE001 -- asserted below
            done.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    thread.join(60)
    assert not thread.is_alive(), "the scheduler waits for a module that waits for a finished one"
    assert isinstance(done[0], Path) and done[0].is_file(), done


def test_a_module_that_finishes_while_land_runs_is_still_waited_for(case, monkeypatch):
    """CP-1 fails, so nothing more starts, and CP-1A is held. While a round's landing runs, after
    it has passed CP-1A, CP-1A finishes. The round's wait must still cover it (``flying`` is read
    before landing): read after, nothing would be left to wait for and the launch would end with
    CP-1A unaccepted."""
    from concurrent.futures import wait

    land, done = cpos._ModuleLoop._land, []

    def landing(self, board):
        land(self, board)
        if "CP-1A" in self.flights and self.flights["CP-1"][1].done() and not done:
            done.append(True)
            held.open()
            wait([self.flights["CP-1A"][1]], timeout=WAIT)

    monkeypatch.setattr(cpos._ModuleLoop, "_land", landing)
    failing = {"CP-1": RuntimeError("cpos_live_stopped: CP-1")}
    with _Held(case, "CP-1A", raises=failing) as held, pytest.raises(RuntimeError, match="CP-1"):
        _launch(case, "finish-in-land", held, 2)()
    assert case.events("finish-in-land", A) == ["CP-0", "CP-1A"]


def test_ak16_one_at_a_time_runs_on_the_calling_thread_in_plan_order(case):
    """Width 1 is the loop as it was: no worker thread, plan order, each module started then
    accepted before the next starts; each check is given the handoffs of its module's upstream
    chain (R3), as at every width."""
    calls: list[tuple[str, str]] = []
    given: dict[str, tuple[str, ...]] = {}

    def execute(task: HandoffTask) -> bytes:
        calls.append((task.module_id, threading.current_thread().name))
        assert type(task.accepted).__name__ == "mappingproxy"  # the snapshot, not a waiting view
        return case.answer(task)

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        given[task.module_id] = tuple(task.accepted)
        return case.check(task, raw)

    case.run("serial", execute, 1, check)
    here = threading.current_thread().name
    log = read_events(case.root / "serial" / EVENTS)
    assert [(e["event"], e["module"]) for e in log if e["event"] in (S, A)] == [
        (kind, m) for m in case.ordered for kind in (S, A)
    ]
    assert calls == [(m, here) for m in case.ordered]
    assert given["CP-0"] == ()
    assert {m: given[m] for m in UPSTREAM_CHAIN} == UPSTREAM_CHAIN


# R3 (D1034): what each module's check reads, written out as literals and not computed from the
# registry, so a change to the rule shows here.
UPSTREAM_CHAIN = {
    "CP-1A": ("CP-0",),
    "CP-NEWS": ("CP-0", "CP-1"),
    "CP-1C": ("CP-0", "CP-1", "CP-DR"),
    "CP-1D": ("CP-0", "CP-1", "CP-1B"),
    "CP-4": ("CP-0", "CP-1", "CP-1A", "CP-1B", "CP-1D"),
}


def test_ak7_a_check_reads_its_upstream_chain_at_every_width(case):
    """R3: a module's check is handed the handoffs of the modules it reads from, and of those they
    read from, in plan order, at width 1 as well as beside others. Later modules answer first
    here, and the keys are the same at every width."""
    recorded: dict[int | None, dict[str, tuple[str, ...]]] = {}
    lock = threading.Lock()

    for width in (1, 2, 4, None):
        recorded[width] = {}
        answered: dict[str, str] = {}  # each module's answer in this run, as the run accepts it
        read: dict[str, dict[str, str]] = {}  # the sha256 of each handoff a check was handed

        def execute(task: HandoffTask, answered=answered) -> bytes:
            time.sleep(0.01 * (len(case.ordered) - case.ordered.index(task.module_id)))
            raw = case.answer(task)
            with lock:
                answered[task.module_id] = hashlib.sha256(raw).hexdigest()
            return raw

        def check(task: HandoffTask, raw: bytes, width=width, read=read) -> tuple[str, ...]:
            assert (
                type(task.accepted).__name__ == "mappingproxy"
            )  # a snapshot, never a waiting view
            with lock:
                recorded[width][task.module_id] = tuple(task.accepted)
                read[task.module_id] = {
                    m: hashlib.sha256(handed).hexdigest() for m, handed in task.accepted.items()
                }
            return case.check(task, raw)

        case.run(f"chain-{width}", execute, width, check)
        assert sorted(case.events(f"chain-{width}", "module_accepted")) == sorted(case.ordered)
        for module_id, keys in UPSTREAM_CHAIN.items():
            assert recorded[width][module_id] == keys, (width, module_id)
        for module_id, shas in read.items():  # the bytes are the accepted handoff of that module
            assert shas == {m: answered[m] for m in recorded[width][module_id]}, (width, module_id)
    assert set(recorded[1]) == set(case.ordered)
    assert recorded[1] == recorded[2] == recorded[4] == recorded[None]


def test_check_reads_raises_when_a_chain_member_has_no_accepted_handoff():
    """A chain member with no accepted handoff is a scheduler fault: it raises, never skipped."""
    ordered = ("A", "B", "C")
    producers = {"A": set(), "B": {"A"}, "C": {"B"}}
    with pytest.raises(KeyError):
        cpos.check_reads(ordered, producers, {"B": b"b"}, "C")
    complete = cpos.check_reads(ordered, producers, {"A": b"a", "B": b"b"}, "C")
    assert tuple(complete) == ("A", "B")
    assert dict(complete) == {"A": b"a", "B": b"b"}
    with pytest.raises(TypeError):
        complete["A"] = b"x"  # type: ignore[index]


SHARED_LIMITATION = (
    "### Limitations\n\n- Lead: The evidence is one synthetic filing\n"
    "  Only one filing was supplied, so no view rests on a second source.\n"
)


def _with_limitation(raw: bytes) -> bytes:
    """``raw`` with its `### Limitations` item replaced by the shared one (added after its bottom
    line where it has none)."""
    text = raw.decode()
    if "### Limitations\n" in text:
        head, _, rest = text.partition("### Limitations\n")
        _, _, tail = rest.partition("\n###")
        return f"{head}{SHARED_LIMITATION}\n###{tail}".encode()
    head, bottom, tail = text.partition("### Bottom line\n")
    body, _, after = tail.partition("\n###")
    return f"{head}{bottom}{body}\n{SHARED_LIMITATION}\n###{after}".encode()


@pytest.mark.parametrize("width", [1, 2])
def test_an_unrelated_module_may_repeat_a_limitation_and_a_reader_may_not(case, width):
    """CP-1A reads nothing but CP-0, so a limitation of CP-1 repeated in it is not a repeat of
    anything it reads (check 7 raises no issue). CP-1B reads CP-1 and the same line there is one."""
    seen: dict[str, list[str]] = {}
    lock = threading.Lock()

    def execute(task: HandoffTask) -> bytes:
        raw = case.answer(task)
        return _with_limitation(raw) if task.module_id in ("CP-1", "CP-1A", "CP-1B") else raw

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        issues = list(case.check(task, raw))  # the full list: nothing is filtered out
        with lock:
            seen[task.module_id] = issues
        return ()  # the issues are asserted below, not raised, so every module is checked

    case.run(f"repeat-{width}", execute, width, check)
    assert seen["CP-1A"] == []
    assert seen["CP-1"] == []
    assert len(seen["CP-1B"]) == 1
    assert seen["CP-1B"][0].startswith("Prose check 7 ")
    assert "no limitation repeated within the run" in seen["CP-1B"][0]


def test_ak6_serial_and_parallel_runs_retain_and_deliver_the_same_bytes(case):
    """Provider-free route: every file of the run folder, the completion record's name included,
    is the same at width 1, 2, 4 and no limit with the earlier modules slowest, except the event
    log, whose times and order record what happened."""

    def slow_first(task: HandoffTask) -> bytes:
        time.sleep(0.01 * (len(case.ordered) - case.ordered.index(task.module_id)))
        return case.answer(task)

    trees = {}
    for width in (1, 2, MAX_MODULE_WIDTH, None):
        case.run(f"bytes-{width}", slow_first, width)
        trees[width] = _tree(case.root / f"bytes-{width}")
        assert any(name.startswith("deliveries/") for name in trees[width])
        del trees[width][EVENTS]
    assert trees[1] == trees[2] == trees[MAX_MODULE_WIDTH] == trees[None]


def test_a_module_already_halted_makes_no_further_call(case):
    """`proceed` is what the executor asks before each paid exchange: it raises for any module
    in flight as soon as a revocation is reported (a plain failure halts nobody), not only at
    the module's check."""
    both = threading.Barrier(2, timeout=WAIT)
    outcome = []

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            both.wait()
            raise cpos.SignalAuthorityRevoked("signal_ai_revoked")
        if task.module_id == "CP-1A":
            both.wait()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                try:
                    task.proceed()
                except ModuleHalted as error:
                    outcome.append(str(error))
                    raise
                time.sleep(0.01)
            raise AssertionError("CP-1A was not halted after CP-1's revocation")
        return case.answer(task)

    with pytest.raises(cpos.SignalAuthorityRevoked):
        case.run("halted", execute, 2)
    assert outcome == ["cpos_halted: CP-1A: a Signal authority revocation was reported"]


def test_a_failed_module_stops_new_starts_and_halts_nobody(case, monkeypatch):
    """R5: CP-1 fails while CP-1A is in flight beside it. Nothing else starts; CP-1A is not halted
    (a plain failure sets no halt), finishes and is accepted; the failure raised is CP-1's."""
    both, reported = threading.Barrier(2, timeout=WAIT), _failed_once_reported(monkeypatch)

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            both.wait()
            raise RuntimeError("cpos_live_stopped: the provider stopped CP-1")
        if task.module_id == "CP-1A":
            both.wait()
            assert reported.wait(WAIT)  # CP-1's failure has reached the board
            task.proceed()  # raises ModuleHalted if the failure had halted it
        return case.answer(task)

    with pytest.raises(RuntimeError, match="the provider stopped CP-1"):
        case.run("failed", execute, 2)
    assert case.events("failed", "module_started") == ["CP-0", "CP-1", "CP-1A"]
    assert case.events("failed", "module_accepted") == ["CP-0", "CP-1A"]


def _failed_once_reported(monkeypatch) -> threading.Event:
    """Set after a module's failure has reached the board, not when its call raises: a module
    before it can be accepted in between, and the scheduler may then start the next one
    (docs/rulings/2026-11-18-parallel-modules.md)."""
    from deploy_workflow.owners import cpos

    report = cpos._ModuleLoop._report
    reported = threading.Event()

    def watched_report(board, module_id, error):
        report(board, module_id, error)
        reported.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watched_report))
    return reported


def test_a_module_before_the_failed_one_still_finishes_and_is_accepted(case, monkeypatch):
    """CP-1A fails first; CP-1, before it in the plan and already in flight, is accepted; then
    the run stops with CP-1A's failure and starts nothing more. A relaunch reuses the accepted
    answers without a call and stops at the module that was cut short, as a serial run does."""
    failed = _failed_once_reported(monkeypatch)
    calls = []

    def execute(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        if task.module_id == "CP-1A":
            raise RuntimeError("cpos_live_stopped: the provider stopped CP-1A")
        if task.module_id == "CP-1":
            assert failed.wait(WAIT)
            task.proceed()  # a module before the failed one is not halted
        return case.answer(task)

    with pytest.raises(RuntimeError, match="the provider stopped CP-1A"):
        case.run("later-failed", execute, 2)
    assert case.events("later-failed", "module_accepted") == ["CP-0", "CP-1"]
    assert sorted(calls) == ["CP-0", "CP-1", "CP-1A"]

    calls.clear()
    with pytest.raises(ValueError, match="cpos_interrupted: response not retained for CP-1A"):
        case.run("later-failed", execute, 2)
    assert calls == []  # CP-0 and CP-1 were reused; CP-DR was not started after the stop


def _the_scheduler_took_the_stop(monkeypatch) -> threading.Event:
    """Set once the scheduler has taken in a failure (an observer's stop is one)."""
    from deploy_workflow.owners import cpos

    land = cpos._ModuleLoop._land
    taken = threading.Event()

    def watched_land(self, board):
        land(self, board)
        if self.failures:
            taken.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_land", watched_land)
    return taken


@pytest.mark.parametrize("width", [1, 2, None])
def test_ak12b1_a_run_an_observer_stopped_is_resumable(case, monkeypatch, width):
    """`run_handoffs`: the observer "may stop for evidence review; resume rechecks the bytes".
    The observer stops the run when CP-1 is accepted. At width 2 CP-1A has a call out then: it
    is not cut off from it, the answer that call brings is accepted and retained, nothing is
    announced or started after the stop, and the relaunch reuses all three answers and delivers,
    as it does one at a time."""
    stopped = _the_scheduler_took_the_stop(monkeypatch)
    calls = []

    def execute(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        if task.module_id == "CP-1A" and width != 1 and calls.count("CP-1A") == 1:
            assert stopped.wait(WAIT)  # its call is still out after the run was stopped
        return case.answer(task)

    def stop_at_cp1(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-1":
            raise RuntimeError("evidence review")

    name = f"observer-{width}"
    with pytest.raises(RuntimeError, match="evidence review"):
        case.run(name, execute, width, on_handoff=stop_at_cp1)
    assert case.events(name, "module_accepted") == ["CP-0", "CP-1"]
    started = ["CP-0", "CP-1"] if width == 1 else ["CP-0", "CP-1", "CP-1A"]
    assert case.events(name, "module_started") == started and sorted(calls) == started

    calls.clear()
    assert case.run(name, execute, width).is_file()
    assert set(calls) == set(case.ordered) - set(started)  # each started module's answer reused
    assert sorted(case.events(name, "module_accepted")[2:]) == sorted(case.ordered)


def test_a_folder_written_before_the_change_resumes_without_a_call(case, monkeypatch):
    """R3 changes what a check reads, not what a run folder holds: a finished folder and a
    part-finished one resume with no call for a module already accepted (the finished one is
    refused: it holds its delivery, and its bytes stay as they were; the part one ends with the
    same delivery bytes). Both folders are built here under the EARLIER rule, patched in for the
    build only: every earlier module's handoff in plan order is what a check reads, so a retained
    file or fingerprint that came to depend on ``task.accepted`` would not resume under the real
    ``check_reads`` used for the relaunch."""
    seen: dict[str, tuple[str, ...]] = {}

    def earlier_rule(ordered, producers, handoffs, module_id):
        before = ordered[: ordered.index(module_id)]
        seen[module_id] = tuple(before)
        return MappingProxyType({m: handoffs[m] for m in before})

    first_calls: list[str] = []

    def record(task: HandoffTask) -> bytes:
        first_calls.append(task.module_id)
        return case.answer(task)

    def stop_at_cp1a(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-1A":
            raise RuntimeError("evidence review")

    with monkeypatch.context() as m:
        m.setattr(cpos, "check_reads", earlier_rule)
        assert case.run("old-finished", record, 1).is_file()
        with pytest.raises(RuntimeError, match="evidence review"):
            case.run("old-part", record, 1, on_handoff=stop_at_cp1a)
    assert seen.get("CP-1A") == ("CP-0", "CP-1")  # the earlier rule was the one in force
    assert first_calls[: len(case.ordered)] == list(case.ordered)
    assert case.events("old-part", "module_accepted") == ["CP-0", "CP-1", "CP-1A"]
    before = _tree(case.root / "old-finished")
    del before[EVENTS]

    resumed: list[str] = []

    def again(task: HandoffTask) -> bytes:
        resumed.append(task.module_id)
        return case.answer(task)

    with pytest.raises(ValueError, match="cpos_delivered: the folder already holds its delivery"):
        case.run("old-finished", again, 1)
    assert resumed == []
    after = _tree(case.root / "old-finished")
    del after[EVENTS]
    assert after == before  # the delivery, and every file the run kept, are the same bytes

    case.run("old-part", again, 1)
    assert resumed == [m for m in case.ordered if m not in ("CP-0", "CP-1", "CP-1A")]

    def deliveries(name: str) -> dict[str, str]:
        return {k: v for k, v in _tree(case.root / name).items() if k.startswith("deliveries/")}

    delivered = deliveries("old-finished")
    resumed_delivery = deliveries("old-part")
    assert delivered and resumed_delivery == delivered  # the resumed run's delivery, byte for byte
    assert case.events("old-part", "module_accepted")[3:] == list(case.ordered)  # each replayed


def _held_until_the_scheduler_saw(monkeypatch, failed_module: str) -> threading.Event:
    """Set once the scheduler has run a round of starts with ``failed_module``'s failed call
    already finished: what it would start beside a known failure, it has started by then."""
    from deploy_workflow.owners import cpos

    take_off = cpos._ModuleLoop._take_off
    seen = threading.Event()

    def watched(self, board, pool, width):
        known = failed_module in self.flights and self.flights[failed_module][1].done()
        take_off(self, board, pool, width)
        if known:
            seen.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", watched)
    return seen


def test_nothing_starts_once_a_module_in_flight_has_failed(case, monkeypatch):
    """CP-2A and CP-2E are in flight; CP-2E, the later one, fails while CP-2A is still running.
    The failure is acted on then, not when CP-2A is accepted: CP-2D, next in the plan with its
    producers accepted and a slot free, is never started, so width 2 starts (and pays for)
    exactly the modules width 1 does in the same failure."""

    def started(width: int) -> list[str]:
        seen = _held_until_the_scheduler_saw(monkeypatch, "CP-2E")
        calls = []

        def execute(task: HandoffTask) -> bytes:
            calls.append(task.module_id)
            if task.module_id == "CP-2E":
                raise RuntimeError("cpos_live_stopped: the provider refused CP-2E")
            if task.module_id == "CP-2A" and width > 1:
                assert seen.wait(WAIT)  # still in flight after the failure
            return case.answer(task)

        name = f"known-failure-{width}"
        with pytest.raises(RuntimeError, match="the provider refused CP-2E"):
            case.run(name, execute, width)
        monkeypatch.undo()
        assert sorted(calls) == sorted(case.events(name, "module_started"))
        assert case.events(name, "module_accepted")[-1] == "CP-2A"
        return case.events(name, "module_started")

    one, two = started(1), started(2)
    # R1: the same modules start; their order at width 2 is not fixed
    assert sorted(two) == sorted(one)
    assert one[-2:] == ["CP-2A", "CP-2E"] and "CP-2D" not in two


def test_a_failure_of_the_later_module_is_raised_when_the_earlier_one_is_accepted(
    case, monkeypatch
):
    """CP-1A fails; CP-1 then finishes and is accepted. The failure found while CP-1 was still in
    flight is the one raised, with nothing else started."""
    failed = _failed_once_reported(monkeypatch)

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1A":
            raise ValueError("cpos_module_failed: CP-1A: the checker refused it")
        if task.module_id == "CP-1":
            assert failed.wait(WAIT)
        return case.answer(task)

    with pytest.raises(ValueError, match="cpos_module_failed: CP-1A") as raised:
        case.run("late-failure", execute, 2)
    assert stop_reason(raised.value) == "checker"
    assert case.events("late-failure", "module_started") == ["CP-0", "CP-1", "CP-1A"]


def test_an_interrupt_halts_the_modules_in_flight_and_waits_for_their_threads(case):
    """The scheduling thread is interrupted (here at CP-1's acceptance) while CP-1A is in
    flight. CP-1A makes no further call, and the interrupt propagates only when CP-1A's thread
    has ended: no module thread is left running behind it."""
    outcome = []

    def execute(task: HandoffTask) -> bytes:
        if task.module_id != "CP-1A":
            return case.answer(task)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            try:
                task.proceed()  # what the executor asks before each paid exchange
            except ModuleHalted as error:
                outcome.append(str(error))
                raise
            time.sleep(0.005)
        outcome.append("went on")
        return case.answer(task)

    def interrupt(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-1":
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        case.run("interrupted", execute, 2, on_handoff=interrupt)
    # already there: the launch waited for the thread. No module failed, and it is not told so.
    assert outcome == ["cpos_halted: CP-1A: the launch was stopped before its next call"]
    assert not _module_threads()


def test_a_halt_has_one_reason_and_a_plain_failure_sets_none():
    """Only the launch's end, an interrupt, an observer's stop, a budget stop and a revocation
    halt the modules in flight, each with its reason, the first kept. A plain failure halts
    nobody: a module that reads the failed one never starts, and the others finish and are
    accepted (R5)."""
    from deploy_workflow.owners.cpos import _Board

    ordered = ("CP-0", "CP-1", "CP-1A", "CP-2A")
    board = _Board(ordered, {})
    board.report("CP-1", RuntimeError("cpos_live_stopped: CP-1"))
    for module_id in ordered:
        board.proceed(module_id)  # no halt reason
    board.report("CP-1A", cpos.SignalAuthorityRevoked("signal_ai_revoked"))
    board.halt("the launch was stopped before its next call")  # a second reason is not kept
    for module_id in ordered:
        with pytest.raises(ModuleHalted) as raised:
            board.proceed(module_id)
        assert str(raised.value) == (
            f"cpos_halted: {module_id}: a Signal authority revocation was reported"
        )


@pytest.mark.parametrize("native_started", [False, True], ids=["before-launch", "during-bootstrap"])
def test_a_startup_interrupt_joins_the_workers_that_started(case, monkeypatch, native_started):
    interrupt = KeyboardInterrupt("module startup interrupted")
    bootstrap_waiting = threading.Event()
    release_bootstrap = threading.Event()
    bootstrap_ended = threading.Event()
    join_entered = threading.Event()
    start_thread = threading.Thread.start
    start_native = threading._start_joinable_thread

    def start(thread):
        if not native_started and thread.name == "cpos-module-CP-0":
            raise interrupt
        start_thread(thread)

    def start_with_paused_bootstrap(function, *, handle, daemon):
        if function.__self__.name != "cpos-module-CP-0":
            return start_native(function, handle=handle, daemon=daemon)

        def bootstrap():
            bootstrap_waiting.set()
            assert release_bootstrap.wait(WAIT)
            function()
            bootstrap_ended.set()

        class ObservedHandle:
            def __getattr__(self, name):
                return getattr(handle, name)

            def join(self):
                join_entered.set()
                release_bootstrap.set()
                handle.join()

        start_native(bootstrap, handle=handle, daemon=daemon)
        assert bootstrap_waiting.wait(WAIT)
        # Keep bootstrap parked until scheduler cleanup reaches the real native join.
        function.__self__._handle = ObservedHandle()
        raise interrupt

    monkeypatch.setattr(threading.Thread, "start", start)
    monkeypatch.setattr(threading, "_start_joinable_thread", start_with_paused_bootstrap)
    try:
        with pytest.raises(KeyboardInterrupt) as raised:
            case.run(f"startup-interrupt-{native_started}", case.answer, 2)
        assert raised.value is interrupt
        assert join_entered.is_set() is native_started
        assert bootstrap_ended.is_set() is native_started
    finally:
        release_bootstrap.set()


INTERRUPTED_CHILD = """
import sys, threading, time
from pathlib import Path
sys.path.insert(0, "tests")
from test_cpos_parallel import Case
from deploy_workflow.owners.cpos import ModuleHalted, run_handoffs

case = Case(Path(sys.argv[1]))

def execute(task):
    if task.module_id != "CP-1A":
        return case.answer(task)
    while True:  # in flight when the launch is interrupted
        try:
            task.proceed()
        except ModuleHalted:
            break
        time.sleep(0.005)
    time.sleep(0.3)  # the launching thread has left, if it does not wait for this one
    import dataclasses  # as a module's thread goes on: a lazy import that defines a dataclass
    dataclasses.make_dataclass("Late", ["field"])
    raise ModuleHalted("halted")

def interrupt(task, raw):
    if task.module_id == "CP-1":
        raise KeyboardInterrupt

out = case.root / "run"
run_handoffs(case.manifest, out, execute=execute, check=case.check, on_handoff=interrupt,
             events=out, width=2)
"""


TWICE_INTERRUPTED_CHILD = """
import sys, time
from pathlib import Path
sys.path.insert(0, "tests")
from test_cpos_parallel import Case
from deploy_workflow.owners.cpos import ModuleHalted, run_handoffs

case = Case(Path(sys.argv[1]))

def execute(task):
    if task.module_id not in ("CP-1", "CP-1A"):
        return case.answer(task)
    sys.stdout.write("INFLIGHT\\n")  # one write: two threads print at once
    sys.stdout.flush()
    while True:  # until the first interrupt halts the modules in flight
        try:
            task.proceed()
        except ModuleHalted:
            break
        time.sleep(0.005)
    if task.module_id == "CP-1A":
        print("HALTED", flush=True)
        time.sleep(300)  # a call that stays out: the launch is waiting for this thread
    raise ModuleHalted("halted")

out = case.root / "run"
run_handoffs(case.manifest, out, execute=execute, check=case.check, events=out, width=2)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="signals and their exit status are POSIX's")
def test_a_second_interrupt_exits_without_waiting_for_the_calls_still_out(tmp_path):
    """The first interrupt halts the modules in flight and waits for the call one of them still
    has out. The second ends the wait: the process exits at once, as an interrupted process, and
    leaves that call behind (its thread is a daemon thread)."""
    import os
    import signal
    import subprocess
    import threading

    env = dict(os.environ, PYTHONPATH=os.pathsep.join(("src", "apps/issuer-library", ".")))
    child = subprocess.Popen(
        [sys.executable, "-B", "-c", TWICE_INTERRUPTED_CHILD, str(tmp_path / "case")],
        cwd=PROJECT,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        # pytest may itself have been started with SIGINT ignored, which the child would inherit
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),  # noqa: PLW1509
    )
    # a read that never returns fails (the pipe closes when the child is killed) instead of hanging
    watchdog = threading.Timer(RUN, child.kill)
    watchdog.daemon = True
    try:
        watchdog.start()
        assert [child.stdout.readline().strip() for _ in range(2)] == ["INFLIGHT", "INFLIGHT"]
        child.send_signal(signal.SIGINT)
        assert child.stdout.readline().strip() == "HALTED"  # the first interrupt was taken
        with pytest.raises(subprocess.TimeoutExpired):
            child.wait(1)  # and the launch waits for the call still out
        child.send_signal(signal.SIGINT)
        assert child.wait(20) == -signal.SIGINT
        assert "KeyboardInterrupt" in child.stderr.read()
    finally:
        watchdog.cancel()
        child.kill()
        child.wait()


@pytest.mark.skipif(sys.platform == "win32", reason="the exit status of an interrupt is POSIX's")
def test_an_interrupted_launch_exits_with_the_interrupts_status(tmp_path):
    """A process whose launch is interrupted with a module in flight ends as an interrupted
    process does (killed by SIGINT), every time. When the interrupt left a module's thread
    running, code that thread compiled and ran during interpreter shutdown (a dataclass being
    defined does) turned the exit status into 1."""
    import os
    import signal
    import subprocess

    env = dict(os.environ, PYTHONPATH=os.pathsep.join(("src", "apps/issuer-library", ".")))
    child = subprocess.run(
        [sys.executable, "-B", "-c", INTERRUPTED_CHILD, str(tmp_path / "case")],
        cwd=PROJECT,
        env=env,
        capture_output=True,
        text=True,
        timeout=RUN,
        check=False,
    )
    assert "KeyboardInterrupt" in child.stderr
    assert child.returncode == -signal.SIGINT, child.stderr[-2000:]


@pytest.mark.parametrize("width", [2, None])
def test_ak15_a_plan_with_retained_handoffs_runs_one_at_a_time_whatever_width_is_asked(case, width):
    """A retained module is refused before any call once an accepted module contradicts its pin;
    that order holds only one at a time, so such a plan is not run in parallel."""
    from deploy_workflow.owners.cpos import HandoffInput, HandoffPlan, RetainedHandoff

    done = case.root / f"to-retain-{width}"
    case.run(f"to-retain-{width}", case.answer, 1)
    pins = {}
    for record in sorted((done / "requests").glob("*/*/1.request.json")):
        asked = json.loads(record.read_text())
        copies = {}
        for suffix in ("response.md", "request.json", "review.json", "signal_authority.json"):
            raw = record.with_name(f"1.{suffix}").read_bytes()
            kept = case.manifest.parent / "retained" / f"{asked['module_id']}.{suffix}"
            kept.parent.mkdir(exist_ok=True)
            kept.write_bytes(raw)
            copies[suffix] = HandoffInput(
                path=f"retained/{kept.name}", sha256=hashlib.sha256(raw).hexdigest()
            )
        pins[asked["module_id"]] = RetainedHandoff(
            path=copies["response.md"].path,
            sha256=copies["response.md"].sha256,
            source_hashes=asked["sources"],
            upstream=asked["handoffs"],
            origin_request=copies["request.json"],
            review=copies["review.json"],
            signal_authority=copies["signal_authority.json"],
            provenance_schema="signal_authority/1",
        )
    plan = HandoffPlan.model_validate_json(case.manifest.read_bytes())
    manifest = case.manifest.with_name("retained.json")
    manifest.write_text(plan.model_copy(update={"retained_handoffs": pins}).model_dump_json())
    threads = set()

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        threads.add(threading.current_thread().name)
        return case.check(task, raw)

    out = case.root / f"retained-run-{width}"
    receipt = case.run(
        f"retained-run-{width}",
        lambda task: pytest.fail("a retained answer was asked for again"),
        width,
        check,
        manifest,
    )
    assert receipt.is_file()
    assert len(threads) == 1 and not any(t.startswith("cpos-module") for t in threads)
    assert read_events(out / EVENTS)[0]["modules_at_once"] == 1


def _unreadable_pack(self, sources, supplied):
    raise ValueError("a handoff text the comparison pack cannot read")


def _lite_run_with_cp8(tmp_path, width, fail_open=False):
    """A lite run with an earlier lite run listed plans CP-8 last. Returns the receipt, the run
    folder and what was in flight and accepted when CP-8 was called. With ``fail_open`` the
    comparison pack cannot be built. Synthetic answers: this proves the wiring, not analysis."""
    from canned_r07_tables import current_answer
    from library_fixtures import make_run
    from test_changes import PRIOR_TABLES, cp8_answer
    from test_cpos_launch import LITE_MODULES, context_file, issuer_folder

    root = tmp_path / "ws"
    make_run(
        root,
        "prior-1",
        as_of="2024-12-31",
        pathway="lite_credit_assessment",
        cp1_extra=PRIOR_TABLES,
    )
    prepared = cpos_launch.prepare(
        context_file(tmp_path, "lite_credit_assessment"),
        issuer_folder(tmp_path),
        root / "runs/cur",
        config="sol-medium",
        cap="15",
    )
    assert prepared.ordered == (*LITE_MODULES, "CP-8")
    plan = json.loads(prepared.manifest.read_text())
    plan["execution"], plan["provider_cap_usd"] = "synthetic", "0"
    manifest = prepared.directory / "synthetic.json"
    manifest.write_text(json.dumps(plan))
    routes = list(prepared.plan.layout.routes)
    out = tmp_path / "out"
    together = threading.Barrier(2, timeout=WAIT) if width != 1 else None
    lock = threading.Lock()
    flying: set[str] = set()
    at_cp8 = {}

    def execute(task: HandoffTask) -> bytes:
        with lock:
            flying.add(task.module_id)
        if together is not None and task.module_id in ("CP-1", "CP-1A"):
            together.wait()
        if task.module_id == "CP-8":
            accepted = [
                e["module"] for e in read_events(out / EVENTS) if e["event"] == "module_accepted"
            ]
            at_cp8.update(flying=set(flying), accepted=accepted)
        context = {
            "module_id": task.module_id,
            "run": {"pathway": task.run.pathway},  # cp8_answer scopes its trajectory by it
            "sources": {n: hashlib.sha256(raw).hexdigest() for n, raw in task.sources.items()},
            "handoffs": {
                m: {"sha256": hashlib.sha256(raw).hexdigest(), "markdown": raw.decode()}
                for m, raw in task.handoffs.items()
            },
        }
        if task.module_id == "CP-8":
            text = cp8_answer(context, out)
        else:
            text = current_answer(context, routes)
        with lock:
            flying.discard(task.module_id)
        return text.encode()

    with pytest.MonkeyPatch.context() as patch:
        if fail_open:  # the one fail-open of CP-8: a handoff text its comparison pack cannot read
            patch.setattr(cpos.HandoffPlan, "comparison_pack", _unreadable_pack)
        receipt = _bounded(
            lambda: run_handoffs(
                manifest,
                out,
                execute=execute,
                check=cpos_launch.checker(prepared.layout),
                events=out,
                width=width,
            )
        )
    return receipt, out, at_cp8


@pytest.mark.parametrize("width", [2, None])
def test_ak13_cp8_runs_last_and_alone(tmp_path, width):
    """CP-1 and CP-1A are in flight together, and CP-8 starts only when every other module is
    accepted, with nothing else in flight, and is delivered."""
    from test_cpos_launch import LITE_MODULES

    receipt, out, at_cp8 = _lite_run_with_cp8(tmp_path, width)
    assert at_cp8["flying"] == {"CP-8"} and sorted(at_cp8["accepted"]) == sorted(LITE_MODULES)
    assert (receipt.parent / "CP-8.md").is_file() and (receipt.parent / "changes.json").is_file()
    names = [(e["event"], e.get("module")) for e in read_events(out / EVENTS)]
    accepted = [m for e, m in names if e == "module_accepted"]
    assert sorted(accepted[:-1]) == sorted(LITE_MODULES) and accepted[-1] == "CP-8"
    assert names[0] == ("launch_started", None) and "changes_not_produced" not in dict(names)
    assert names.index((S, "CP-8")) > max(names.index((A, m)) for m in LITE_MODULES)


def test_ak13_the_fail_open_of_cp8_is_the_same_at_no_limit_as_one_at_a_time(tmp_path):
    runs = {}
    for width in (1, None):
        (tmp_path / f"w{width}").mkdir()
        _, out, _ = _lite_run_with_cp8(tmp_path / f"w{width}", width, fail_open=True)
        log = read_events(out / EVENTS)
        tree = _tree(out)
        del tree[EVENTS]
        runs[width] = ([e["reason"] for e in log if e["event"] == "changes_not_produced"], tree)
    assert runs[None] == runs[1] and len(runs[1][0]) == 1


def test_a_width_outside_the_bound_is_refused(case):
    for width in (0, MAX_MODULE_WIDTH + 1):
        with pytest.raises(ValueError, match="cpos_width"):
            case.run("refused", case.answer, width)
    assert not (case.root / "refused").exists()


# ---------------------------------------------------------------- the event log


S, A, LAUNCH = "module_started", "module_accepted", ("launch_started", None)


def _log(*pairs: tuple[str, str | None]) -> list[dict[str, str]]:
    return [{"event": event, **({"module": module} if module else {})} for event, module in pairs]


def test_progress_reads_two_running_modules():
    started = (LAUNCH, (S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-1A"))
    assert dict(progress(_log(*started)).modules) == {
        "CP-0": "done",
        "CP-1": "running",
        "CP-1A": "running",
    }
    assert dict(progress(_log(*started, (A, "CP-1A"))).modules) == {
        "CP-0": "done",
        "CP-1": "running",
        "CP-1A": "done",
    }
    stopped = progress([*_log(*started), {"event": "stopped", "reason": "provider"}])
    assert dict(stopped.modules) == {"CP-0": "done", "CP-1": "stopped", "CP-1A": "stopped"}
    assert stopped.stop == "provider"


@pytest.mark.parametrize("start", ["launch_started", "module_started", "delivery_started"])
def test_ak9_a_relaunch_clears_the_previous_causal_module(start):
    stop = {"event": "stopped", "reason": "checker", "module": "CP-1"}
    assert progress([stop]).stopped_module == "CP-1"
    relaunched = progress([stop, {"event": start, "module": "CP-1A"}])
    assert relaunched.stop is None
    assert relaunched.stopped_module is None
    assert not relaunched.stopped_module_recorded


def test_what_a_killed_launch_left_running_ends_at_the_next_launch_not_at_a_repeated_module():
    """A killed launch writes no `stopped`. The relaunch's `launch_started` ends the two modules
    it left running; the relaunch then starts modules the log already has, CP-1 and CP-1A both
    in flight, and neither start ends the other."""
    killed = (LAUNCH, (S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-1A"))
    assert dict(progress(_log(*killed, LAUNCH)).modules) == {
        "CP-0": "done",
        "CP-1": "stopped",
        "CP-1A": "stopped",
    }
    relaunched = _log(*killed, LAUNCH, (S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-1A"))
    assert dict(progress(relaunched).modules) == {
        "CP-0": "done",
        "CP-1": "running",
        "CP-1A": "running",
    }
    killed_in_delivery = [*_log(LAUNCH, (S, "CP-0"), (A, "CP-0")), {"event": "delivery_started"}]
    assert progress(killed_in_delivery).report == "running"
    assert progress([*killed_in_delivery, *_log(LAUNCH)]).report == "stopped"


def test_a_log_written_before_launches_were_recorded_reads_as_it_always_did():
    """No `launch_started`: the one-at-a-time loop wrote the log, and every start ends the module
    running before it (a launch killed mid-module and relaunched; CP-8 not produced)."""
    assert dict(progress(_log((S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-0"))).modules) == {
        "CP-0": "running",
        "CP-1": "stopped",
    }
    assert dict(progress(_log((S, "CP-0"), (S, "CP-1"))).modules) == {
        "CP-0": "stopped",
        "CP-1": "running",
    }
    # an old log continued by a launch that records itself: the old rule up to it, the new after
    mixed = _log((S, "CP-0"), (A, "CP-0"), (S, "CP-1"), LAUNCH, (S, "CP-0"), (A, "CP-0"))
    mixed += _log((S, "CP-1"), (S, "CP-1A"))
    assert dict(progress(mixed).modules) == {"CP-0": "done", "CP-1": "running", "CP-1A": "running"}


def test_each_launch_records_its_start_and_a_relaunch_at_width_two_shows_both_modules_running(case):
    """End to end on the log `run_handoffs` writes: an earlier launch was killed with CP-1 and
    CP-1A running. While both are in flight again in the relaunch at width 2, the activity page's
    reading shows both running (it showed CP-1 stopped when a repeated start ended the others)."""
    from deploy_workflow.inbox.activity import module_states

    out = case.root / "relaunched"
    for event, module in ((S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-1A")):
        append_event(out, event, module=module)  # the killed launch: no `stopped`
    together = threading.Barrier(2, timeout=WAIT)
    read = {}

    def execute(task: HandoffTask) -> bytes:
        if task.module_id in ("CP-1", "CP-1A"):
            together.wait()
            states = dict(module_states("credit_snapshot", read_events(out / EVENTS)))
            read[task.module_id] = (states["CP-0"], states["CP-1"], states["CP-1A"])
        return case.answer(task)

    assert case.run("relaunched", execute, 2).is_file()
    assert read == {m: ("done", "running", "running") for m in ("CP-1", "CP-1A")}
    events = read_events(out / EVENTS)
    assert events[4] == {"at": events[4]["at"], "event": "launch_started", "modules_at_once": 2}
    assert [e["event"] for e in events].count("launch_started") == 1
    final = dict(module_states("credit_snapshot", events))
    assert set(final.values()) == {"done"}


def test_a_failed_event_write_does_not_cut_another_threads_line(tmp_path, monkeypatch):
    """Two modules in flight both write events. A write that fails is cut back to the size the
    file had before it; another thread's line appended meanwhile must not be cut with it. Here
    thread A's write is held at its sync until thread B has either reached the append lock or
    finished its append, and then fails."""
    from deploy_workflow import run_events

    append_event(tmp_path, "first")
    lock = run_events._APPENDING
    progressed = threading.Event()
    first = threading.current_thread()

    class Watched:
        def __enter__(self):
            if threading.current_thread() is not first:
                progressed.set()  # B is at the lock, behind A
            return lock.__enter__()

        def __exit__(self, *exc):
            return lock.__exit__(*exc)

    def second() -> None:
        append_event(tmp_path, "second")
        progressed.set()  # B finished: nothing held it

    other = threading.Thread(target=second, daemon=True)
    sync = run_events.os.fsync

    def failing_sync(fd: int) -> None:
        if threading.current_thread() is not first:
            return sync(fd)
        other.start()
        assert progressed.wait(WAIT)
        raise OSError("disk full")

    monkeypatch.setattr(run_events, "_APPENDING", Watched())
    monkeypatch.setattr(run_events.os, "fsync", failing_sync)
    with pytest.warns(RuntimeWarning, match="run event not recorded: lost"):
        append_event(tmp_path, "lost")
    other.join(WAIT)
    assert [e["event"] for e in read_events(tmp_path / EVENTS)] == ["first", "second"]


def test_the_activity_page_states_show_both_running_modules():
    from deploy_workflow.inbox.activity import module_states

    events = _log(LAUNCH, (S, "CP-0"), (A, "CP-0"), (S, "CP-1"), (S, "CP-1A"))
    states = dict(module_states("credit_snapshot", events))
    assert (states["CP-0"], states["CP-1"], states["CP-1A"]) == ("done", "running", "running")
    assert states["CP-DR"] == "waiting" and states["Report"] == "waiting"


# ---------------------------------------------------------------- the cap


def _committed(budget: Budget) -> Decimal:
    with budget._lock:  # one consistent reading of spend plus open holds
        return budget._reserved() + budget._spent()


def _in_thread(function) -> tuple[threading.Thread, list]:
    result: list = []

    def run() -> None:
        try:
            result.append(function())
        except Exception as error:  # noqa: BLE001 -- the caller asserts on it
            result.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, result


def _waiting(budget: Budget) -> threading.Event:
    """Set when a reserve on ``budget`` starts to wait for another thread's hold. The reserve
    holds the budget's lock until it waits, so whoever sees the event and then settles or
    releases does so after the wait began."""
    began = threading.Event()
    wait = budget._changed.wait

    def waiting(timeout: float | None = None) -> bool:
        began.set()
        return wait(timeout)

    budget._changed.wait = waiting
    return began


@pytest.fixture
def no_owner_check(monkeypatch):
    """A waiting reserve is woken only by being told (a settlement, a release, `abandon`, a
    stop), not by its periodic look at whether the other thread is alive."""
    from deploy_workflow.model import budget as budget_module

    monkeypatch.setattr(budget_module, "_OWNER_CHECK_S", 600.0)


def test_a_reserve_blocked_only_by_another_modules_hold_waits_for_its_settlement(
    tmp_path, no_owner_check
):
    budget = Budget(Decimal(10), tmp_path)
    budget.reserve("first", Decimal(6), config_id=CONFIG)
    waiting = _waiting(budget)
    thread, result = _in_thread(lambda: budget.reserve("second", Decimal(6), config_id=CONFIG))
    assert waiting.wait(WAIT) and not result  # waiting: neither refused nor held
    assert budget.reserved == Decimal(6)
    assert not (tmp_path / "owner-run-audit/reservations/second").exists()
    budget.settle("first", Decimal(1))
    thread.join(10)
    assert result == [None], "the settlement did not wake the waiting reserve"
    assert (budget.spent, budget.reserved) == (Decimal(1), Decimal(6))


def test_spend_plus_holds_never_passes_the_cap_under_concurrent_reserves(tmp_path):
    """Eight threads each make 25 calls that hold 4 and settle at 0.01 against a cap of 10: at
    most two holds fit at once, so the others wait for a settlement, and none is refused."""
    budget = Budget(Decimal(10), tmp_path)
    worst = Decimal(0)
    errors = []

    def calls(thread: int) -> None:
        nonlocal worst
        try:
            for index in range(25):
                call_id = f"call-{thread}-{index}"
                budget.reserve(call_id, Decimal(4), config_id=CONFIG)
                worst = max(worst, _committed(budget))
                budget.settle(call_id, Decimal("0.01"))
        except Exception as error:  # noqa: BLE001 -- reported below
            errors.append(error)

    threads = [threading.Thread(target=calls, args=(n,), daemon=True) for n in range(8)]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + WAIT
    for thread in threads:
        thread.join(max(0, deadline - time.monotonic()))
    assert not errors and not any(thread.is_alive() for thread in threads)
    assert Decimal(4) <= worst <= Decimal(10)
    assert budget.spent == Decimal(2) and budget.reserved == 0
    markers = sorted(p.name for p in (tmp_path / "owner-run-audit/reservations").iterdir())
    assert len(markers) == 400  # every reservation and settlement journaled once
    assert json.loads((tmp_path / "owner-run-audit/reservations/call-0-0").read_text()) == {
        "config_id": CONFIG,
        "retry_of": None,
        "usd": "4",
    }


def test_a_reserve_that_passes_the_cap_on_settled_spend_is_refused_at_once(tmp_path):
    """Spend 5 is settled and another thread holds 4. A hold of 6 would pass the cap of 10 even
    with that hold gone, so it is refused as it always was, without waiting."""
    budget = Budget(Decimal(10), tmp_path)
    budget.reserve("spent", Decimal(5), config_id=CONFIG)
    budget.settle("spent", Decimal(5))
    budget.reserve("open", Decimal(4), config_id=CONFIG)
    thread, result = _in_thread(lambda: budget.reserve("late", Decimal(6), config_id=CONFIG))
    thread.join(WAIT)
    assert not thread.is_alive()
    assert isinstance(result[0], BudgetExhausted) and "passes the cap" in str(result[0])
    assert budget.unsettled == ("open",)


def test_a_thread_never_waits_for_its_own_hold(tmp_path):
    budget = Budget(Decimal(10), tmp_path)
    budget.reserve("mine", Decimal(6), config_id=CONFIG)
    with pytest.raises(BudgetExhausted):
        budget.reserve("mine-too", Decimal(6), config_id=CONFIG)


@pytest.mark.parametrize("ending", ["unknown", "abandoned", "overrun", "marker fault"])
def test_a_waiting_reserve_stops_when_the_hold_it_waits_for_stops_the_run(
    tmp_path, monkeypatch, no_owner_check, ending
):
    from deploy_workflow.model import budget as budget_module

    budget = Budget(Decimal(10), tmp_path)
    budget.reserve("first", Decimal(6), config_id=CONFIG)
    waiting = _waiting(budget)
    thread, result = _in_thread(lambda: budget.reserve("second", Decimal(6), config_id=CONFIG))
    assert waiting.wait(WAIT)
    if ending == "unknown":
        budget.settle("first", None)
    elif ending == "abandoned":
        budget.abandon()  # this thread's module ended without settling its hold
    elif ending == "overrun":
        with pytest.raises(RunStopped):
            budget.settle("first", Decimal(7))
    else:  # the settlement's marker cannot be written: the budget's state is unknown, it stops

        def no_write(path: Path, payload: dict[str, object]) -> None:
            raise OSError("disk full")

        monkeypatch.setattr(budget_module, "_write_once", no_write)
        with pytest.raises(OSError, match="disk full"):
            budget.settle("first", Decimal(1))
    thread.join(5)
    assert not thread.is_alive(), "the waiting reserve was not told the run stopped"
    assert isinstance(result[0], RunStopped) and not isinstance(result[0], BudgetExhausted)
    assert not (tmp_path / "owner-run-audit/reservations/second").exists()
    if ending == "abandoned":
        assert budget.stop_kind == "crash_left"
        assert Budget(Decimal(10), tmp_path).stop_kind == "crash_left"  # as a reload reads it
    if ending == "marker fault":
        assert "a marker write failed" in str(result[0])


def test_a_reserve_never_waits_for_a_hold_whose_thread_has_ended(tmp_path, monkeypatch):
    """A thread that reserved and ended without settling or `abandon` (the executor always
    abandons; this is anything else) will never settle its hold. The hold is left as a crash
    leaves one: a later reserve stops with the run at once, and one already waiting stops at its
    next look, instead of waiting for ever."""
    from deploy_workflow.model import budget as budget_module

    monkeypatch.setattr(budget_module, "_OWNER_CHECK_S", 0.05)
    budget = Budget(Decimal(10), tmp_path)
    gone = threading.Thread(target=lambda: budget.reserve("gone", Decimal(6), config_id=CONFIG))
    gone.start()
    gone.join(WAIT)
    thread, result = _in_thread(lambda: budget.reserve("after", Decimal(6), config_id=CONFIG))
    thread.join(10)
    assert not thread.is_alive(), "the reserve waits for a dead thread's hold"
    assert isinstance(result[0], RunStopped) and "left unsettled by a crash" in str(result[0])
    assert budget.stop_kind == "crash_left" and budget.unsettled == ("gone",)

    budget = Budget(Decimal(10), tmp_path / "second")
    leave = threading.Event()

    def holds_then_ends() -> None:
        budget.reserve("held", Decimal(6), config_id=CONFIG)
        assert leave.wait(WAIT)

    owner = threading.Thread(target=holds_then_ends, daemon=True)
    owner.start()
    _until(lambda: budget.unsettled == ("held",), "the first hold")
    waiting = _waiting(budget)
    thread, result = _in_thread(lambda: budget.reserve("waiter", Decimal(6), config_id=CONFIG))
    assert waiting.wait(WAIT)
    leave.set()  # the owner ends; nobody settles, releases or abandons its hold
    thread.join(10)
    assert not thread.is_alive(), "the reserve still waits for a dead thread's hold"
    assert isinstance(result[0], RunStopped) and "left unsettled by a crash" in str(result[0])
    assert not (tmp_path / "second/owner-run-audit/reservations/waiter").exists()


# ---------------------------------------------------------------- the executor


GOOD = (
    b"## Request\nx\n## Sources\nx\n## Findings\nx\n## Calculations\nx\n## Gaps\nx\n"
    b"## Next module\nx\n"
)


def _task(module_id: str, proceed=None) -> HandoffTask:
    from datetime import date

    from deploy_vii.contracts import Run

    run = Run(
        run_id="parallel-test",
        issuer_id="TDG",
        issuer_name="TransDigm Group Incorporated",
        as_of=date(2024, 9, 30),
        case_kind="synthetic",
        pathway="credit_snapshot",
        requested_modules=("CP-1", "CP-1A"),
    )
    extra = {} if proceed is None else {"proceed": proceed}
    return HandoffTask(run, module_id, b"Write.", {"S1.txt": b"Revenue 100"}, {}, 1, (), **extra)


def _reply(compactions=()) -> AdapterReply:
    usage = Usage(input_tokens=100, output_tokens=50)
    call = ToolCall("w", "write_handoff", {"markdown": GOOD.decode()})
    turn = Turn("", (call,), usage, "tool_use", "gpt-6.1-sol", "test", 200)
    return AdapterReply("ok", turn, None, 200, None, None, 1, 2, usage, compactions=compactions)


class TogetherAdapter:
    """Each module's call waits until both modules are inside a call, holding their reservations."""

    config_id = "sol-medium"
    ruling = None

    def __init__(self, compacted: str) -> None:
        self.together = threading.Barrier(2, timeout=WAIT)
        self.compacted = compacted
        self.digests: dict[str, str] = {}

    def complete(self, request, *, invocation_digest, **_identity):
        module_id = json.loads(request.messages[1].text)["module_id"]
        self.digests[module_id] = invocation_digest
        self.together.wait()
        found = (
            (Compaction("complete", "attempt-1", 9, 4, 20, True, usd=Decimal(0)),)
            if module_id == self.compacted
            else ()
        )
        return _reply(found)


def test_two_module_runs_share_one_executor_one_lock_and_one_budget(tmp_path):
    """Both calls are in flight at once through one executor: neither is refused as a second
    writer, both holds are in the one budget, each run's compaction flag is its own thread's, and
    a second process is still excluded while they run."""
    adapter = TogetherAdapter(compacted="CP-1A")
    executor = HandoffExecutor(
        tmp_path, adapter=adapter, cap_usd=Decimal(20), check=lambda task, raw: ()
    )
    budgets, flags, busy = [], {}, []
    wait = adapter.together.wait

    def both_inside() -> None:
        wait()
        budgets.append((executor.budget, executor.budget.reserved))
        try:
            with _single_writer(tmp_path):
                busy.append(False)
        except RunDirBusy:
            busy.append(True)

    adapter.together.wait = both_inside

    def run(module_id: str) -> bytes:
        raw = executor(_task(module_id))
        flags[module_id] = executor.written_after_compaction
        return raw

    first, one = _in_thread(lambda: run("CP-1"))
    second, two = _in_thread(lambda: run("CP-1A"))
    first.join(WAIT)
    second.join(WAIT)
    assert one == [GOOD] and two == [GOOD]
    assert busy == [True, True]
    (budget_a, held_a), (budget_b, held_b) = budgets
    assert budget_a is budget_b is executor.budget
    hold = Decimal(executor.log.records()[0]["reserved_usd"])
    assert max(held_a, held_b) == 2 * hold  # both holds open at once, in the one budget
    assert flags["CP-1"] is None and flags["CP-1A"].attempt_id == "attempt-1"
    assert executor.written_after_compaction is None  # this thread ran no module
    assert executor.budget.reserved == 0 and len(executor.budget.settled_calls) == 2
    with _single_writer(tmp_path):  # the last run out let the lock go
        pass
    assert len({s.digest for s in executor._sessions}) == 2


def test_two_modules_under_a_cap_that_fits_one_hold_take_turns_and_both_finish(tmp_path):
    """The cap fits one call's hold, not two. CP-1's call is held open until CP-1A's reserve is
    waiting for it: CP-1A is neither refused at the cap nor sent while CP-1's hold is open, and
    both modules finish."""
    second: list = []

    class OneAtATime:
        config_id = "sol-medium"
        ruling = None
        inside = 0
        most = 0
        gate = threading.Lock()

        def complete(self, request, **_identity):
            with self.gate:
                self.inside += 1
                self.most = max(self.most, self.inside)
            if not second:  # CP-1's call: start CP-1A and wait until its reserve waits
                waiting = _waiting(executor.budget)
                second.extend(_in_thread(lambda: executor(_task("CP-1A"))))
                assert waiting.wait(WAIT)
                assert len(executor.budget.unsettled) == 1  # CP-1A holds nothing while it waits
            with self.gate:
                self.inside -= 1
            return _reply()

    adapter = OneAtATime()
    executor = HandoffExecutor(
        tmp_path, adapter=adapter, cap_usd=Decimal(8), check=lambda task, raw: ()
    )
    assert executor(_task("CP-1")) == GOOD
    thread, result = second
    thread.join(WAIT)
    assert result == [GOOD]
    hold = Decimal(executor.log.records()[0]["reserved_usd"])
    assert hold <= Decimal(8) < 2 * hold  # the premise: one hold fits, two do not
    assert adapter.most == 1
    assert executor.budget.reserved == 0 and executor.budget.spent < Decimal(1)


def test_a_module_that_ends_with_its_hold_open_stops_the_module_waiting_for_it(
    tmp_path, monkeypatch
):
    """A fault between CP-1's reserve and its call leaves its hold open (here the turn event
    raises). CP-1A is waiting in reserve for that hold. The executor leaves the hold as a crash
    leaves one when CP-1 ends, so CP-1A stops with the run instead of waiting for ever."""
    from deploy_workflow.model import handoff

    record = handoff.append_event
    second: list = []

    def faulty(directory: Path, event: str, **fields: str | int) -> None:
        if event == "turn" and fields.get("module") == "CP-1":
            waiting = _waiting(executor.budget)
            second.extend(_in_thread(lambda: executor(_task("CP-1A"))))
            assert waiting.wait(WAIT)
            raise RuntimeError("fault after the reserve, before the call")
        record(directory, event, **fields)

    class Unused:
        config_id = "sol-medium"
        ruling = None

        def complete(self, request, **_identity):
            pytest.fail("no call is sent: CP-1 faulted before it and CP-1A is stopped")

    monkeypatch.setattr(handoff, "append_event", faulty)
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=Unused(),
        cap_usd=Decimal(8),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    with pytest.raises(RuntimeError, match="fault after the reserve"):
        executor(_task("CP-1"))
    thread, result = second
    thread.join(5)
    assert not thread.is_alive(), "CP-1A still waits for a hold nobody will settle"
    assert isinstance(result[0], RunStopped), result
    assert "left unsettled by a crash" in str(result[0])
    assert executor.budget.stop_kind == "crash_left" and len(executor.budget.unsettled) == 1


class Priced:
    """A fake Copilot adapter whose charges the test sets: each call is billed ``usd`` against
    the configuration's flat hold. ``hook(adapter, module, call index, canned answer)`` may
    return another reply or raise."""

    config_id = CONFIG
    ruling = Path("fake-ruling")  # not None: the reply's billed amount is the charge

    def __init__(self, case: Case, hook=None) -> None:
        self.case, self.hook = case, hook
        self.executor: HandoffExecutor | None = None
        self.digests: dict[str, str] = {}
        self.calls: list[tuple[str, int]] = []

    @staticmethod
    def reply(markdown: str | None, usd: str = "0.10") -> AdapterReply:
        usage = Usage(input_tokens=100, output_tokens=50)
        calls = (
            () if markdown is None else (ToolCall("w", "write_handoff", {"markdown": markdown}),)
        )
        kind = "tool_use" if calls else "end"
        turn = Turn("thinking" if markdown is None else "", calls, usage, kind, "m", "test", 200)
        return AdapterReply("ok", turn, None, 200, None, None, 1, 2, usage, Decimal(usd))

    def complete(self, request, *, call_index, invocation_digest, **_identity):
        context = json.loads(request.messages[1].text)
        self.digests[context["module_id"]] = invocation_digest
        self.calls.append((context["module_id"], call_index))
        good = canned_handoff(context, self.case.case, gated=True)
        found = (
            None if self.hook is None else self.hook(self, context["module_id"], call_index, good)
        )
        return self.reply(good) if found is None else found


def _priced_run(case: Case, name: str, width: int, hook, cap: str = "40", **more):
    """The synthetic plan through the real executor and budget; a stop is recorded in the event
    log as `run_live_handoffs` records it. Returns the folder, the executor and the failure."""
    out = case.root / name
    adapter = more.pop("kind", Priced)(case, hook)  # `kind`: another adapter class or factory
    executor = adapter.executor = HandoffExecutor(
        out / "live",
        adapter=adapter,
        cap_usd=Decimal(cap),
        check=case.check,
        events=out,
        max_turns=2,
    )
    try:
        case.run(name, executor, width, **more)
    except Exception as error:  # noqa: BLE001 -- returned to the test
        append_event(out, "stopped", reason=stop_reason(error))
        return out, executor, error
    return out, executor, None


def _status(case: Case, name: str) -> tuple[str, str]:
    """The run start service's status for the run, from its event log (`inbox.runs.outcome`)."""
    from types import SimpleNamespace

    from deploy_workflow.inbox.runs import outcome

    return outcome(SimpleNamespace(runs=case.root), SimpleNamespace(id=name), 1)


@pytest.mark.parametrize("width", [1, 2])
def test_an_overrun_is_reported_as_the_stop_whichever_module_meets_it_first(
    case, monkeypatch, width
):
    """CP-1A's call overruns its hold. At width 2 CP-1, before it in the plan, is between two
    calls when the overrun is reported, and is halted at its next call (R6): it has not failed,
    and the budget's refusal of its reserve is never met. The run's reason is the overrun
    (`budget`, status `capped`) at both widths.

    The accepted sets differ, unavoidably: one at a time CP-1 had finished before CP-1A started;
    at width 2 CP-1 still needed a call the halted run does not make."""
    name = f"overrun-{width}"
    reported, cp1_out = _failed_once_reported(monkeypatch), threading.Event()

    def hook(adapter: Priced, module: str, index: int, good: str):
        if module == "CP-1A":
            if width > 1:  # CP-1's first call is out before the stop: only its second meets it
                assert cp1_out.wait(WAIT)
            return Priced.reply(good, usd="8.00")  # above the USD 7.17 hold
        if module == "CP-1" and index == 0:
            if width > 1:  # the board's halt, not the ledger's stop, decides CP-1's next call
                cp1_out.set()
                assert reported.wait(WAIT)
            return Priced.reply(None)  # no tool call: the loop asks again, a second call follows
        return None

    out, _, error = _priced_run(case, name, width, hook)
    assert str(error).startswith("cpos_live_stopped") and "overrun=True" in str(error)
    assert stop_reason(error) == "budget"
    assert progress(read_events(out / EVENTS)).stop == "budget"
    assert _status(case, name) == ("capped", "stopped at the cap")
    accepted = case.events(name, "module_accepted")
    assert accepted == (["CP-0", "CP-1"] if width == 1 else ["CP-0"])
    assert not getattr(error, "__notes__", [])


@pytest.mark.parametrize(
    ("kind", "reason", "reported"),
    [
        ("unknown", "has an unknown charge", "provider"),
        ("overrun", "overran its reservation", "budget"),
    ],
)
def test_a_stopped_budget_releases_a_reserved_unsent_call(
    case, monkeypatch, kind, reason, reported
):
    from deploy_workflow.model import handoff
    from deploy_workflow.model.budget import read_reservation_snapshot

    reserved = threading.Event()
    adapter = Priced(case)
    append = handoff.append_event

    def delay_at_turn(directory, event, **fields):
        # CP-1 holds its reservation here, past the look after its reserve: only the last look,
        # after this event, is left before its call would be sent
        append(directory, event, **fields)
        if event == "turn" and fields["module"] == "CP-1":
            reserved.set()
            _until(lambda: adapter.executor.budget.stop_kind == kind, f"CP-1A's {kind} settlement")

    def hook(_adapter, module, _index, good):
        if module == "CP-1A":
            assert reserved.wait(WAIT), "CP-1 did not reach its final check with a hold"
            if kind == "overrun":
                return Priced.reply(good, usd="8.00")
            return AdapterReply("sent_unknown", None, None, None, "ConnectionLost", None, 1, 2)
        return None

    adapter.hook = hook
    monkeypatch.setattr(handoff, "append_event", delay_at_turn)
    name = f"reserved-unsent-{kind}"
    out, executor, error = _priced_run(case, name, 2, hook, kind=lambda *_: adapter)
    assert adapter.calls == [("CP-0", 0), ("CP-1A", 0)]
    unsent = [(e["module"], e["turn"]) for e in _events(out, "turn_not_sent")]
    assert unsent == [("CP-1", 1)]  # its first turn was logged, then not sent
    assert executor.budget.unsettled == ()
    markers = {marker.status: marker for marker in read_reservation_snapshot(out / "live")}
    assert markers.keys() == {"settled", "released", kind}
    assert markers["released"].settled_usd == Decimal(0)
    assert str(error).startswith("cpos_live_stopped:") and stop_reason(error) == reported
    (note,) = error.__notes__
    assert note == f"CP-1 also stopped: the run is stopped: {markers[kind].call_id!r} {reason}"


@pytest.mark.parametrize("width", [1, 2])
def test_a_cap_stop_is_capped_at_every_width(case, width):
    """Each call is billed 0.10 and holds 7.17 against a cap of 7.40: CP-0, CP-1 and CP-1A fit
    (0.20 spent + 7.17), CP-DR does not (0.30 + 7.17). At width 2 there is room
    for one open hold at a time. Both runs stop as `capped`. CP-0, CP-1 and CP-1A are the modules
    accepted at width 1 only: with the cost gate gone, which modules are accepted before the cap
    depends on how the two modules' reservations interleave."""
    name = f"capped-{width}"
    out, executor, error = _priced_run(case, name, width, None, cap="7.40")
    assert isinstance(error, BudgetExhausted) and stop_reason(error) == "budget"
    assert _status(case, name) == ("capped", "stopped at the cap")
    if width == 1:
        assert case.events(name, "module_accepted") == ["CP-0", "CP-1", "CP-1A"]
    assert executor.budget.spent == Decimal("0.30") and executor.budget.reserved == 0
    assert len((out / "live" / "calls.jsonl").read_text().splitlines()) == 3  # none past the cap


@pytest.mark.parametrize("width", [1, 2])
def test_a_second_turn_that_no_longer_fits_stops_the_run_at_the_cap(case, monkeypatch, width):
    """Width 1 runs CP-1's two turns before CP-1A, so all three modules are accepted. At width 2
    CP-1A settles first and CP-1's second turn no longer fits, so the run stops at the cap with
    fewer modules accepted, as D1046 (SW-8) accepts; the cap is never passed."""
    from deploy_workflow.owners import cpos

    name = f"second-turn-{width}"
    decided = threading.Event()
    overlapping = False
    committed = []
    take_off = cpos._ModuleLoop._take_off

    def after_starts(loop, board, pool, count):
        nonlocal overlapping
        take_off(loop, board, pool, count)
        if "CP-1" in loop.flights and not decided.is_set():
            overlapping = "CP-1A" in loop.flights
            decided.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", after_starts)

    def hook(adapter, module, index, good):
        budget = adapter.executor.budget
        with budget._lock:  # one hold, so spent and reserved are read together
            committed.append(budget._spent() + budget._reserved())
        if module == "CP-1" and index == 0:
            if width == 2:
                assert decided.wait(WAIT)
                assert overlapping  # the cost gate is gone: CP-1A flies beside CP-1
                _until(lambda: adapter.executor.budget.spent >= 7, "CP-1A's settlement")
            return Priced.reply(None, "1.00")
        return Priced.reply(good, "7.00" if module == "CP-1A" else "0.10")

    _, executor, error = _priced_run(case, name, width, hook, cap="15")
    assert isinstance(error, BudgetExhausted)
    assert all(amount <= 15 for amount in committed)
    assert executor.budget.spent + executor.budget.reserved <= 15
    if width == 1:
        assert case.events(name, "module_accepted") == ["CP-0", "CP-1", "CP-1A"]
        assert executor.budget.spent == Decimal("8.20")
        assert executor.adapter.calls == [("CP-0", 0), ("CP-1", 0), ("CP-1", 1), ("CP-1A", 0)]
    else:
        assert stop_reason(error) == "budget"
        # R2: CP-1A is accepted when its own checks pass, though CP-1 before it is not
        assert case.events(name, "module_accepted") == ["CP-0", "CP-1A"]
        assert executor.budget.spent == Decimal("8.10") and executor.budget.reserved == 0
        assert sorted(executor.adapter.calls) == [("CP-0", 0), ("CP-1", 0), ("CP-1A", 0)]


def test_admission_and_every_worker_share_the_budget_reloaded_before_dispatch(case, monkeypatch):
    from deploy_workflow.owners import cpos

    name = "reload-before-dispatch"
    adapter = Priced(case)
    directory = case.root / name / "live"
    executor = HandoffExecutor(
        directory, adapter=adapter, cap_usd=Decimal(25), max_turns=1, check=case.check
    )
    with _single_writer(directory):
        prior = Budget(Decimal(25), directory)
        prior.reserve("prior", Decimal(12), config_id=CONFIG)
        prior.settle("prior", Decimal(12))
    first = []
    dispatched = cpos._ModuleLoop._dispatch

    def capture(loop, *args):
        if not first:
            first.append((executor.budget, executor.budget.spent))
            with pytest.raises(RunDirBusy), _single_writer(directory):
                pass
        return dispatched(loop, *args)

    monkeypatch.setattr(cpos._ModuleLoop, "_dispatch", capture)
    case.run(name, executor, 2)
    assert first == [(executor.budget, Decimal(12))]
    events = [(e["event"], e.get("module")) for e in read_events(case.root / name / EVENTS)]
    assert events.index(("module_started", "CP-1A")) < events.index(("module_accepted", "CP-1"))


@pytest.mark.parametrize("config", ["copilot-sol-medium", "copilot-opus-medium"])
def test_a_second_module_starts_whatever_the_route_would_cost(case, config):
    """AK-4, rule R4: the cost gate is gone. Under a cap of USD 25 and 32 turns a module's whole
    bound exceeds the cap on Sol and has no context ceiling on Opus, and CP-1A still starts
    while CP-1 is unfinished: each call reserves under the cap on its own."""
    assert not hasattr(HandoffExecutor, "can_overlap")
    name = f"no-cost-gate-{config}"
    both_open = threading.Barrier(2, timeout=WAIT)

    def hook(adapter, module, index, good):
        if module in {"CP-1", "CP-1A"} and index == 0:
            both_open.wait()  # fails unless both calls are open together

    adapter = Priced(case, hook)
    adapter.config_id = config
    out = case.root / name
    executor = adapter.executor = HandoffExecutor(
        out / "live",
        adapter=adapter,
        cap_usd=Decimal(25),
        check=case.check,
        events=out,
        max_turns=32,
    )
    case.run(name, executor, 2)
    events = [(e["event"], e.get("module")) for e in read_events(out / EVENTS)]
    assert events.index(("module_started", "CP-1A")) < events.index(("module_accepted", "CP-1"))


NOT_SENT = AdapterReply("not_sent", None, None, None, "RateLimited", None, 1, 2, message="429")


class Draining(Priced):
    """As the Copilot adapter: the executor drains a module's session when its run ends. The
    drain of the module whose call failed is held until the test lets it go."""

    def __init__(self, case: Case, hook=None) -> None:
        super().__init__(case, hook)
        self.failed = ""  # the module whose drain is held
        self.draining, self.release = threading.Event(), threading.Event()

    def drain_compactions(self, invocation_digest: str) -> tuple[()]:
        if invocation_digest == self.digests.get(self.failed):
            self.draining.set()
            assert self.release.wait(WAIT)
        return ()


def _a_round_of_starts_after(monkeypatch, accepted: str, then) -> None:
    """Call ``then`` once the scheduler has run a round of starts with ``accepted`` accepted."""
    from deploy_workflow.owners import cpos

    take_off = cpos._ModuleLoop._take_off

    def watched(self, board, pool, width):
        take_off(self, board, pool, width)
        if accepted in self.selected:
            then()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", watched)


def test_nothing_starts_while_a_failed_module_is_still_draining_its_session(case, monkeypatch):
    """CP-1A's call fails. Its thread then drains its session, which can take seconds, and only
    after that is its failure visible as a finished module. CP-1 is accepted meanwhile and CP-DR
    is next, its producers accepted and a slot free. The failure was told when it was raised:
    CP-DR is not started and makes no call, as one module at a time never starts it."""

    def started(width: int) -> list[str]:
        made: list[Draining] = []

        def kind(case_: Case, hook_) -> Draining:
            made.append(Draining(case_, hook_))
            made[-1].failed = "CP-1A"
            if width == 1:
                made[-1].release.set()  # nothing is in flight beside CP-1A: no one to wait for
            return made[-1]

        def hook(adapter: Draining, module: str, index: int, good: str):
            if module == "CP-1A":
                return NOT_SENT
            if module == "CP-1" and width > 1:
                assert adapter.draining.wait(WAIT)  # answered while CP-1A drains
            return None

        _a_round_of_starts_after(monkeypatch, "CP-1", lambda: made[-1].release.set())
        name = f"draining-{width}"
        _, _, error = _priced_run(case, name, width, hook, kind=kind)
        monkeypatch.undo()
        assert str(error).startswith("cpos_live_stopped: not_sent"), error
        assert {m for m, _ in made[-1].calls} == set(case.events(name, "module_started"))
        return case.events(name, "module_started")

    assert started(2) == started(1) == ["CP-0", "CP-1", "CP-1A"]


def test_nothing_starts_while_a_failed_call_is_still_being_settled_and_logged(case, monkeypatch):
    """CP-1A's call comes back refused. Before its thread raises, it settles the call and writes
    the call log and the response, which takes time on a slow disk; here the call log's append is
    held. CP-1 is accepted meanwhile and CP-DR is next. The failure was told when the reply was
    known bad: CP-DR is not started, as one module at a time never starts it."""

    def started(width: int) -> list[str]:
        logging, release = threading.Event(), threading.Event()
        calls = []

        def hook(adapter: Priced, module: str, index: int, good: str):
            calls.append(module)
            if module == "CP-1A":
                append = adapter.executor.log.append

                def held(record) -> None:
                    if record.module_id == "CP-1A":
                        logging.set()
                        assert width == 1 or release.wait(WAIT)
                    append(record)

                adapter.executor.log.append = held
                return NOT_SENT
            if module == "CP-1" and width > 1:
                assert logging.wait(WAIT)  # answered while CP-1A's failed call is being logged
            return None

        _a_round_of_starts_after(monkeypatch, "CP-1", release.set)
        name = f"logging-{width}"
        _, _, error = _priced_run(case, name, width, hook)
        monkeypatch.undo()
        assert str(error) == "cpos_live_stopped: not_sent; charge=0; overrun=False", error
        assert sorted(set(calls)) == sorted(case.events(name, "module_started"))
        return case.events(name, "module_started")

    assert started(2) == started(1) == ["CP-0", "CP-1", "CP-1A"]


def test_a_reported_failure_halts_the_later_modules_without_the_scheduler(case, monkeypatch):
    """CP-2A, CP-2E and CP-2D are in flight. The scheduling thread is busy (in the observer of
    CP-2A's acceptance) when CP-2E reports a revocation (a plain failure halts nobody). CP-2D is
    refused its next call from the report itself, not from the scheduler's next look."""
    from deploy_workflow.owners import cpos

    report = cpos._Board.report
    observing, reported, asked = threading.Event(), threading.Event(), threading.Event()
    outcome = []

    def watched_report(self, module_id, error):
        report(self, module_id, error)
        reported.set()

    monkeypatch.setattr(cpos._Board, "report", watched_report)

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-2E":
            assert observing.wait(WAIT)
            raise cpos.SignalAuthorityRevoked("signal_ai_revoked")
        if task.module_id == "CP-2D":
            assert reported.wait(WAIT)
            try:
                task.proceed()  # what the executor asks before each paid exchange
                outcome.append("went on")
            except ModuleHalted:
                outcome.append("halted")
                raise
            finally:
                asked.set()
        return case.answer(task)

    def busy(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-2A":
            observing.set()
            assert asked.wait(WAIT)  # the scheduler does nothing until CP-2D has asked

    with pytest.raises(cpos.SignalAuthorityRevoked):
        case.run("report-halts", execute, 3, on_handoff=busy)
    assert outcome == ["halted"]


def test_a_start_is_decided_with_the_board_held(case, monkeypatch):
    """While the scheduler decides and makes a start, no module thread can report a failure in
    between: the board is held from the last look at the failures to the start itself."""
    from deploy_workflow.owners import cpos

    start, dispatch = cpos._ModuleLoop._start, cpos._ModuleLoop._dispatch
    boards, free = [], []

    def watched_start(self, board, pool, width):
        boards.append(board)
        start(self, board, pool, width)

    def probe() -> None:
        taken = boards[-1]._changed.acquire(blocking=False)
        free.append(taken)
        if taken:
            boards[-1]._changed.release()

    def watched_dispatch(self, module_id, accepted, proceed):
        if boards:  # a start with modules in flight: can another thread take the board now?
            other = threading.Thread(target=probe)
            other.start()
            other.join(WAIT)
        return dispatch(self, module_id, accepted, proceed)

    monkeypatch.setattr(cpos._ModuleLoop, "_start", watched_start)
    monkeypatch.setattr(cpos._ModuleLoop, "_dispatch", watched_dispatch)
    assert case.run("board-held", case.answer, 2).is_file()
    assert free == [False] * len(case.ordered)


@pytest.mark.parametrize("width", [3, 4])
def test_an_observer_stop_ends_with_a_halted_module_between_two_in_flight(case, monkeypatch, width):
    """The observer stops the run at CP-2A's acceptance with CP-2E and CP-2D in flight. CP-2E
    needs another call and is halted for the review. CP-2D's call returns its handoff, and its
    check, which reads its upstream chain and waits for nothing (R3), passes; CP-2D is not
    accepted, since CP-2E before it is not, and the launch ends."""
    stopped = _the_scheduler_took_the_stop(monkeypatch)
    halted = threading.Event()
    outcome = []

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-2E":
            assert stopped.wait(WAIT)
            try:
                task.proceed()  # its next call: refused, the run is stopped for review
            finally:
                halted.set()
        if task.module_id == "CP-2D":
            assert halted.wait(WAIT)
            assert "CP-2E" not in task.accepted  # its check reads its chain, which omits CP-2E
            outcome.append("checked")
        return case.answer(task)

    def stop_at_cp2a(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-2A":
            raise RuntimeError("evidence review")

    name = f"observer-three-{width}"
    with pytest.raises(RuntimeError, match="evidence review") as raised:
        case.run(name, execute, width, on_handoff=stop_at_cp2a)
    assert outcome == ["checked"] and not getattr(raised.value, "__notes__", [])
    assert case.events(name, "module_started")[-3:] == ["CP-2A", "CP-2E", "CP-2D"]
    assert case.events(name, "module_accepted")[-1] == "CP-2A"  # neither CP-2E nor CP-2D after it


def test_nothing_starts_while_a_module_that_was_not_accepted_drains_its_session(case, monkeypatch):
    """CP-1A is not accepted within its bounds: every draft it writes is refused, and its run
    ends with no bad reply at all. Its thread then drains its session, held here. CP-1 is
    accepted meanwhile and CP-DR is next. The executor told the failure when the run raised it,
    before the drain: CP-DR is not started."""
    made: list[Draining] = []

    def kind(case_: Case, hook_) -> Draining:
        made.append(Draining(case_, hook_))
        made[-1].failed = "CP-1A"
        return made[-1]

    def hook(adapter: Draining, module: str, index: int, good: str):
        if module == "CP-1A":
            return Priced.reply("# CP-1A\n\nnot a handoff\n")
        if module == "CP-1":
            assert adapter.draining.wait(WAIT)  # answered while CP-1A drains
        return None

    _a_round_of_starts_after(monkeypatch, "CP-1", lambda: made[-1].release.set())
    _, _, error = _priced_run(case, "refused-draining", 2, hook, kind=kind)
    assert str(error).startswith("cpos_live_not_accepted: CP-1A"), error
    assert case.events("refused-draining", "module_started") == ["CP-0", "CP-1", "CP-1A"]
    assert "CP-DR" not in {m for m, _ in made[-1].calls}


def test_a_failure_reported_between_landing_and_a_start_stops_the_start(case, monkeypatch):
    """The scheduler has accepted CP-1 and is about to start CP-DR when CP-1A's failure is
    reported. The failures are read again, with the board held, before each start: CP-DR is not
    started."""
    from deploy_workflow.owners import cpos

    land, report = cpos._ModuleLoop._land, cpos._ModuleLoop._report
    accepted, reported = threading.Event(), threading.Event()

    def watched_land(self, board):
        land(self, board)
        if "CP-1" in self.selected and not self.failures:
            accepted.set()
            assert reported.wait(WAIT)  # held here, past the landing's own look at the failures

    def watched_report(board, module_id, error):
        report(board, module_id, error)
        reported.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_land", watched_land)
    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(watched_report))

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1A":
            assert accepted.wait(WAIT)
            raise RuntimeError("cpos_live_stopped: the provider stopped CP-1A")
        return case.answer(task)

    with pytest.raises(RuntimeError, match="the provider stopped CP-1A"):
        case.run("between", execute, 2)
    assert case.events("between", "module_started") == ["CP-0", "CP-1", "CP-1A"]


def test_the_failure_of_the_last_module_is_the_one_raised(case):
    """Nothing is left to start when the last module fails, so only the landing reads it."""

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == case.ordered[-1]:
            raise RuntimeError("cpos_live_stopped: the provider stopped the last module")
        return case.answer(task)

    with pytest.raises(RuntimeError, match="the provider stopped the last module"):
        case.run("last-fails", execute, 2)
    assert sorted(case.events("last-fails", "module_accepted")) == sorted(case.ordered[:-1])


def test_a_module_in_flight_beside_a_failed_one_is_accepted_and_not_stranded(case, monkeypatch):
    """R5 (this was the known stranding of a module halted in flight): CP-1 fails while CP-1A is
    in flight; CP-1A is not halted, finishes and is accepted. Repairing CP-1 alone (a revised
    instruction: a new request) is enough: CP-1A's answer is reused and the run delivers."""
    both, reported = threading.Barrier(2, timeout=WAIT), _failed_once_reported(monkeypatch)
    calls = []

    def first(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            both.wait()
            raise RuntimeError("cpos_live_stopped: not_sent; the provider refused CP-1")
        if task.module_id == "CP-1A":
            both.wait()
            assert reported.wait(WAIT)  # CP-1's failure has reached the board
            task.proceed()  # not halted
        return case.answer(task)

    def later(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        return case.answer(task)

    with pytest.raises(RuntimeError, match="the provider refused CP-1"):
        case.run("stranded", first, 2)
    assert case.events("stranded", "module_accepted") == ["CP-0", "CP-1A"]
    assert case.run("stranded", later, 1, manifest=case.revised("stranded-a", "CP-1")).is_file()
    assert calls == [m for m in case.ordered[1:] if m != "CP-1A"]  # CP-0 and CP-1A are reused


def test_after_an_observer_stop_a_module_in_flight_sends_no_new_call(case, monkeypatch):
    """The observer stops the run at CP-1 while CP-1A's first call is out. That call returns
    without a handoff, so CP-1A would need another call: it is not sent. CP-1A ends halted, like
    a module halted by a failure, and the run's failure is the observer's stop alone."""
    stopped = _the_scheduler_took_the_stop(monkeypatch)

    def hook(adapter: Priced, module: str, index: int, good: str):
        if module == "CP-1A":
            assert stopped.wait(WAIT)
            return Priced.reply(None)  # no handoff yet: the loop would ask again
        return None

    def stop_at_cp1(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-1":
            raise RuntimeError("evidence review")

    _, executor, error = _priced_run(case, "observer-bound", 2, hook, on_handoff=stop_at_cp1)
    assert str(error) == "evidence review" and not getattr(error, "__notes__", [])
    assert executor.adapter.calls.count(("CP-1A", 0)) == 1
    assert ("CP-1A", 1) not in executor.adapter.calls
    assert executor.budget.reserved == 0 and executor.budget.stop_reason is None
    assert executor.budget.spent == Decimal("0.30")  # CP-0, CP-1 and the one call of CP-1A
    assert case.events("observer-bound", "module_accepted") == ["CP-0", "CP-1"]


def test_a_halted_module_reserves_nothing_and_sends_nothing(tmp_path):
    class Refusing:
        config_id = "sol-medium"
        ruling = None

        def complete(self, request, **_identity):
            pytest.fail("a halted module made a call")

    def halted() -> None:
        raise ModuleHalted("cpos_halted: CP-1A")

    executor = HandoffExecutor(
        tmp_path, adapter=Refusing(), cap_usd=Decimal(20), check=lambda task, raw: ()
    )
    with pytest.raises(ModuleHalted):
        executor(_task("CP-1A", halted))
    assert list((tmp_path / "owner-run-audit/reservations").iterdir()) == []
    assert executor.budget.stop_reason is None


@pytest.mark.parametrize("ask", [2, 3])
def test_a_module_halted_while_it_waited_for_the_cap_releases_its_hold_unsent(tmp_path, ask):
    """The executor asks three times for each exchange: before the hold, after it (the reserve
    may have waited), and immediately before the call is handed to the adapter (the turn event
    was written since). Halted at the second or the third, the hold is released and nothing is
    sent."""
    asked = []

    def halted_second_time() -> None:
        asked.append(1)
        if len(asked) >= ask:
            raise ModuleHalted("cpos_halted: CP-1A")

    class Refusing:
        config_id = "sol-medium"
        ruling = None

        def complete(self, request, **_identity):
            pytest.fail("a halted module made a call")

    executor = HandoffExecutor(
        tmp_path, adapter=Refusing(), cap_usd=Decimal(20), check=lambda task, raw: ()
    )
    with pytest.raises(ModuleHalted):
        executor(_task("CP-1A", halted_second_time))
    assert len(asked) == ask
    snapshot = executor.budget
    assert (snapshot.spent, snapshot.reserved, snapshot.stop_reason) == (0, 0, None)
    settled = list((tmp_path / "owner-run-audit/reservations").glob("*.settled"))
    assert [json.loads(p.read_text())["status"] for p in settled] == ["released"]


class _NeverCalled:
    config_id = "sol-medium"
    ruling = None

    def complete(self, request, **_identity):
        pytest.fail("a refused call was sent")


def _events(folder: Path, name: str) -> list[dict]:
    log = folder / EVENTS
    return [e for e in read_events(log) if e["event"] == name] if log.exists() else []


def _turns(folder: Path) -> list[tuple[str, str, int]]:
    """The `turn` and `turn_not_sent` events of the log, in order: (event, module, turn)."""
    log = folder / EVENTS
    return [
        (e["event"], e["module"], e["turn"])
        for e in (read_events(log) if log.exists() else [])
        if e["event"] in {"turn", "turn_not_sent"}
    ]


def _peer_unknown_charge(budget: Budget) -> None:
    """Another module's call, on its own thread, settles with an unknown charge: the shared
    ledger is stopped."""

    def peer() -> None:
        budget.reserve("call-peer", Decimal(1), config_id="sol-medium")
        budget.settle("call-peer", None)

    thread, result = _in_thread(peer)
    thread.join(WAIT)
    assert result == [None]


HALTED = "cpos_halted: CP-1A: halted for the test"
# what the module raises, by the way its call is stopped: its own halt, or the peer's stop
REFUSED = {"halt": (ModuleHalted, HALTED), "ledger": (RunStopped, "'call-peer' has an unknown")}


def _released_unsent(executor: HandoffExecutor, folder: Path, stop: str) -> None:
    """The hold of the module's one call was released, and the ledger holds nothing else of it."""
    from deploy_workflow.model.budget import read_reservation_snapshot

    markers = {m.call_id: m for m in read_reservation_snapshot(folder)}
    (mine,) = markers.keys() - {"call-peer"}
    assert (markers[mine].status, markers[mine].settled_usd) == ("released", Decimal(0))
    assert executor.budget.reserved == 0 and executor.budget.unsettled == ()
    if stop == "halt":
        assert markers.keys() == {mine} and executor.budget.stop_reason is None
    else:
        assert markers["call-peer"].status == "unknown"


@pytest.mark.parametrize("stop", ["halt", "ledger"])
def test_a_stop_that_arrives_while_the_turn_event_is_written_stops_the_call(
    tmp_path, monkeypatch, stop
):
    """The `turn` event is written after the reserve and the look that follows it, and the write
    takes time (a process-wide lock and an fsync). A halt of the module, or a stop of the shared
    ledger by another module's unknown charge, that arrives during that write still stops the
    call: nothing is sent, the hold is released, a `turn_not_sent` event follows the `turn`
    event, and the module raises the refusal with its own reason."""
    from deploy_workflow.model import handoff

    halted = threading.Event()
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=_NeverCalled(),
        cap_usd=Decimal(20),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    append = handoff.append_event

    def stopped_while_written(directory, event, **fields):
        append(directory, event, **fields)
        if event == "turn":
            if stop == "halt":
                halted.set()
            else:
                _peer_unknown_charge(executor.budget)  # the ledger this run of the module loaded

    def proceed() -> None:
        if halted.is_set():
            raise ModuleHalted(HALTED)

    monkeypatch.setattr(handoff, "append_event", stopped_while_written)
    kind, reason = REFUSED[stop]
    with pytest.raises(kind, match=reason) as raised:
        executor(_task("CP-1A", proceed))
    assert type(raised.value) is kind and not getattr(raised.value, "__notes__", [])
    logged = [
        (e["event"], e["module"], e["turn"])
        for e in read_events(tmp_path / EVENTS)
        if e["event"] in {"turn", "turn_not_sent"}
    ]
    assert logged == [("turn", "CP-1A", 1), ("turn_not_sent", "CP-1A", 1)]
    _released_unsent(executor, tmp_path / "live", stop)


@pytest.mark.parametrize(
    ("look", "logged"), [(1, []), (2, [("turn", "CP-1A", 1), ("turn_not_sent", "CP-1A", 1)])]
)
def test_a_halt_reported_while_the_ledger_check_waits_for_its_lock_stops_the_call(
    tmp_path, monkeypatch, look, logged
):
    """Each look before a call checks the shared ledger, which takes the ledger's lock (another
    module may hold it across a marker write and its fsyncs), and the module. A halt reported
    while the ledger check waits, with no stop in the ledger, still stops the call: the module's
    check, which takes no lock, comes last. At the look after the reserve no `turn` event is
    written; at the look before dispatch a `turn_not_sent` event follows the `turn`. Nothing is
    sent, the hold is released, and the module raises its own halt."""
    halted = threading.Event()
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=_NeverCalled(),
        cap_usd=Decimal(20),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    check_running, asked = Budget.check_running, []

    def halted_while_it_waits(budget: Budget) -> None:
        asked.append(1)
        if len(asked) == look:
            halted.set()  # CP-OS takes a peer's failure report meanwhile
        check_running(budget)  # and the ledger has no stop

    def proceed() -> None:
        if halted.is_set():
            raise ModuleHalted(HALTED)

    monkeypatch.setattr(Budget, "check_running", halted_while_it_waits)
    with pytest.raises(ModuleHalted, match=HALTED) as raised:
        executor(_task("CP-1A", proceed))
    assert type(raised.value) is ModuleHalted and not getattr(raised.value, "__notes__", [])
    assert len(asked) == look
    assert _turns(tmp_path) == logged
    _released_unsent(executor, tmp_path / "live", "halt")


@pytest.mark.parametrize("own_revoked", [False, True])
def test_peer_halt_during_dispatch_authority_check(tmp_path, monkeypatch, own_revoked):
    from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet

    entered, halted = threading.Event(), threading.Event()
    admitted = AdmittedSignalSet(
        "store", (AdmittedSignalItem(1, "news", "https://n.test/story", False, 1, 1),)
    )

    def verify(found):
        if own_revoked and halted.is_set() and found == admitted:
            raise cpos.SignalAuthorityRevoked("signal_ai_revoked")

    executor = HandoffExecutor(
        tmp_path,
        adapter=_NeverCalled(),
        check=lambda _task, _raw: (),
        cap_usd=Decimal(20),
        events=tmp_path,
        admitted_signal=admitted,
        signal_authority_verifier=verify,
    )
    board = cpos._Board(("CP-1", "CP-1A"), {})
    task = _task("CP-1", lambda: board.proceed("CP-1"))
    original_verify, original_release = executor._verify_signal_authority, Budget.release
    released = []

    def slow_verify(task, *args):
        if not args:
            entered.set()
            assert halted.wait(WAIT)
        original_verify(task, *args)

    def release(budget, call_id):
        released.append(call_id)
        return original_release(budget, call_id)

    monkeypatch.setattr(executor, "_verify_signal_authority", slow_verify)
    monkeypatch.setattr(Budget, "release", release)
    worker, result = _in_thread(lambda: executor(task))
    assert entered.wait(WAIT)
    board.report("CP-1A", LedgerStop("peer stopped"))
    halted.set()
    worker.join(WAIT)
    (error,) = result
    assert type(error) is (cpos.SignalAuthorityRevoked if own_revoked else ModuleHalted)
    assert _turns(tmp_path).count(("turn_not_sent", "CP-1", 1)) == 1
    assert len(released) == 1
    _released_unsent(executor, tmp_path, "halt")


class _NotSent:
    """The adapter reports the exchange was never sent (a rate limit before the request left)."""

    config_id = "sol-medium"
    ruling = None

    def complete(self, request, **_identity):
        return NOT_SENT


def test_a_reply_the_adapter_did_not_send_is_logged_as_a_turn_not_sent(tmp_path):
    """The `turn` event is written before the call is handed to the adapter. When the adapter
    replies `not_sent`, its hold is released and a `turn_not_sent` event follows that `turn`, as
    when a look refuses the call; the module still stops as before and its call is recorded once,
    unpriced and charged nothing."""
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=_NotSent(),
        cap_usd=Decimal(20),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    with pytest.raises(RuntimeError, match="cpos_live_stopped: not_sent; charge=0; ") as raised:
        executor(_task("CP-1A"))
    assert type(raised.value) is RuntimeError and not getattr(raised.value, "__notes__", [])
    assert _turns(tmp_path) == [("turn", "CP-1A", 1), ("turn_not_sent", "CP-1A", 1)]
    (row,) = [json.loads(n) for n in (tmp_path / "live/calls.jsonl").read_text().splitlines()]
    assert (row["settled_usd"], row["error_class"]) == ("0", "RateLimited")
    _released_unsent(executor, tmp_path / "live", "halt")


class _DiskFull:
    """`os` as `run_events` sees it: once `full` is set, the fsync of an event write fails as a
    full disk does (`append_event` then cuts the line back and skips it)."""

    full = False

    def __getattr__(self, name: str):
        return getattr(os, name)

    def fsync(self, descriptor: int) -> None:
        if self.full:
            raise OSError(errno.ENOSPC, "No space left on device")
        os.fsync(descriptor)


def _halted_with_the_disk_full(tmp_path: Path, monkeypatch) -> pytest.ExceptionInfo:
    """The module is halted while its `turn` event is written, and the disk is full from then on,
    so the real `append_event` cannot write the `turn_not_sent` event."""
    from deploy_workflow import run_events
    from deploy_workflow.model import handoff

    halted, disk = threading.Event(), _DiskFull()
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=_NeverCalled(),
        cap_usd=Decimal(20),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    append = handoff.append_event

    def full_after_the_turn(directory, event, **fields):
        append(directory, event, **fields)
        if event == "turn":
            disk.full = True
            halted.set()

    def proceed() -> None:
        if halted.is_set():
            raise ModuleHalted(HALTED)

    monkeypatch.setattr(run_events, "os", disk)
    monkeypatch.setattr(handoff, "append_event", full_after_the_turn)
    with pytest.raises(ModuleHalted, match=HALTED) as raised:
        executor(_task("CP-1A", proceed))
    assert [e["module"] for e in _events(tmp_path, "turn")] == ["CP-1A"]
    assert _events(tmp_path, "turn_not_sent") == []  # the log is still readable, line by line
    _released_unsent(executor, tmp_path / "live", "halt")
    return raised


def test_a_turn_not_sent_the_full_disk_refuses_is_missing_and_the_refusal_is_unchanged(
    tmp_path, monkeypatch
):
    """`append_event` is fail-open: the disk refusing the `turn_not_sent` write (an OSError in
    the write) only emits a RuntimeWarning. The event is missing, the hold is released, and the
    module raises its halt unchanged, with nothing noted on it."""
    with pytest.warns(RuntimeWarning, match="run event not recorded: turn_not_sent: .*No space"):
        raised = _halted_with_the_disk_full(tmp_path, monkeypatch)
    assert type(raised.value) is ModuleHalted and not getattr(raised.value, "__notes__", [])


def test_a_turn_not_sent_whose_warning_is_made_an_error_never_replaces_the_refusal(
    tmp_path, monkeypatch
):
    """Where a warnings filter makes that RuntimeWarning an error (`-W error`), `append_event`
    raises it. It is noted on the module's halt, which is still what the module raises, and the
    hold is released."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        raised = _halted_with_the_disk_full(tmp_path, monkeypatch)
    assert type(raised.value) is ModuleHalted
    (note,) = raised.value.__notes__
    assert note.startswith(
        "its turn_not_sent event was not written: RuntimeWarning: "
        "run event not recorded: turn_not_sent: [Errno 28] No space left on device"
    )


@pytest.mark.parametrize("stop", ["halt", "ledger"])
def test_a_call_refused_before_its_turn_event_leaves_none(tmp_path, monkeypatch, stop):
    """A module halted, or the shared ledger stopped, once its hold is reserved (the reserve may
    have waited for another module's settlement) is refused before the `turn` event is written:
    the log shows no turn for it, sent or not, and its hold is released."""
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=_NeverCalled(),
        cap_usd=Decimal(20),
        check=lambda task, raw: (),
        events=tmp_path,
    )
    reserve = Budget.reserve

    def reserved_then_stopped(budget: Budget, call_id: str, *more, **named) -> None:
        reserve(budget, call_id, *more, **named)
        if stop == "ledger" and call_id != "call-peer":
            _peer_unknown_charge(budget)  # before this module's look

    def proceed() -> None:
        if stop == "halt" and executor.budget.reserved > 0:  # not when asked before the reserve
            raise ModuleHalted(HALTED)

    monkeypatch.setattr(Budget, "reserve", reserved_then_stopped)
    kind, reason = REFUSED[stop]
    with pytest.raises(kind, match=reason) as raised:
        executor(_task("CP-1A", proceed))
    assert type(raised.value) is kind and not getattr(raised.value, "__notes__", [])
    assert _events(tmp_path, "turn") == [] and _events(tmp_path, "turn_not_sent") == []
    _released_unsent(executor, tmp_path / "live", stop)


def test_a_release_that_fails_does_not_replace_the_refusal(tmp_path, monkeypatch):
    """The ledger faults after this module reserved (a peer's marker write failed), so its call
    is refused with `RunStopped`, and the release of its hold cannot be written either. The
    module still raises that `RunStopped`, the failed release noted on it: CP-OS reads it as a
    bystander of the stop, not as the run's cause. The hold stays open, as a crash leaves one."""
    from deploy_workflow.model import budget as ledger
    from deploy_workflow.owners.cpos import _stopped_by_another

    executor = HandoffExecutor(
        tmp_path, adapter=_NeverCalled(), cap_usd=Decimal(20), check=lambda task, raw: ()
    )
    asked = []

    def unwritable(path: Path, payload: dict[str, object]) -> None:
        raise OSError("disk full")

    def a_peers_write_fails() -> None:
        asked.append(1)
        if len(asked) == 2:  # after the reserve
            monkeypatch.setattr(ledger, "_write_once", unwritable)
            with executor.budget._lock:
                executor.budget._faulted = True

    with pytest.raises(RunStopped, match="a marker write failed") as raised:
        executor(_task("CP-1A", a_peers_write_fails))
    assert _stopped_by_another(raised.value)
    (note,) = raised.value.__notes__
    assert note == "its hold was not released: OSError: disk full"
    assert list((tmp_path / "owner-run-audit/reservations").glob("*.settled")) == []
    assert executor.budget.stop_kind == "faulted"


def test_a_halted_modules_unreleased_hold_is_noted_on_the_launchs_failure(case, monkeypatch):
    """The observer stops the run at CP-1 while CP-1A's first `turn` event is being written, its
    hold reserved. CP-1A is halted at the last look before its call is sent, and the release of
    its hold cannot be written (the disk is full). A halted module is not a failure and CP-OS does
    not report it, but the hold it left open is part of the run's record: the launch's failure,
    still the observer's stop, carries a note naming CP-1A and the hold."""
    from deploy_workflow.model import budget as ledger
    from deploy_workflow.model import handoff

    stopped = _the_scheduler_took_the_stop(monkeypatch)
    disk_full = threading.Event()
    append, write_once = handoff.append_event, ledger._write_once

    def stop_taken_while_written(directory, event, **fields):
        append(directory, event, **fields)
        if event == "turn" and fields["module"] == "CP-1A":
            assert stopped.wait(WAIT), "the observer's stop was not taken"
            disk_full.set()  # CP-0 and CP-1 are settled; nothing else starts

    def full(path: Path, payload: dict[str, object]) -> None:
        if disk_full.is_set() and path.name.endswith(".settled"):
            raise OSError("disk full")
        write_once(path, payload)

    def stop_at_cp1(task: HandoffTask, raw: bytes) -> None:
        if task.module_id == "CP-1":
            raise RuntimeError("evidence review")

    monkeypatch.setattr(handoff, "append_event", stop_taken_while_written)
    monkeypatch.setattr(ledger, "_write_once", full)
    out, executor, error = _priced_run(case, "halt-noted", 2, None, on_handoff=stop_at_cp1)
    assert str(error) == "evidence review"  # still the cause: CP-1A only halted
    (note,) = error.__notes__
    assert note == (
        "CP-1A halted: cpos_halted: CP-1A: the run was stopped for review before its next call; "
        "its hold was not released: OSError: disk full"
    )
    assert ("CP-1A", 0) not in executor.adapter.calls
    assert [(e["module"], e["turn"]) for e in _events(out, "turn_not_sent")] == [("CP-1A", 1)]
    assert len(executor.budget.unsettled) == 1 and executor.budget.stop_kind == "faulted"
    assert case.events("halt-noted", "module_accepted") == ["CP-0", "CP-1"]


# ---------------------------------------------------------------- the launcher's setting


def test_the_default_is_one_at_a_time_and_parallel_is_opted_in():
    """Unset, a live run keeps one module at a time (REM-D4); the flag or variable asks for
    parallel execution (2..4) or no limit (``run_live_handoffs(..., module_width=None)``)."""
    import inspect

    from deploy_workflow.owners import cpos

    width = cpos_launch.module_width
    assert cpos.MODULE_WIDTH == 1
    assert width(None, {}) == 1
    assert inspect.signature(cpos.run_handoffs).parameters["width"].default == 1
    assert inspect.signature(cpos.run_live_handoffs).parameters["module_width"].default == 1
    assert width(None, {cpos_launch.PARALLEL_VARIABLE: "1"}) == 1
    assert width(None, {cpos_launch.PARALLEL_VARIABLE: "2"}) == 2
    assert width(3, {cpos_launch.PARALLEL_VARIABLE: "1"}) == 3
    for bad in ("", " ", "   ", "0", "5", "two", "-1", "1.5"):
        with pytest.raises(cpos_launch.LaunchRefused, match="whole number from 1 to 4"):
            width(None, {cpos_launch.PARALLEL_VARIABLE: bad})
    for bad_asked in (True, False, 0, 5):
        with pytest.raises(cpos_launch.LaunchRefused, match="--parallel-modules"):
            width(bad_asked, {})  # type: ignore[arg-type]
    for bad_width in (True, False):
        with pytest.raises(ValueError, match="cpos_width"):
            cpos._check_width(bad_width)
    parser = cpos_launch._parser()
    base = ["--context", "c", "--sources", "s", "--config", CONFIG]
    assert parser.parse_args(base).parallel_modules is None
    assert parser.parse_args([*base, "--parallel-modules", "2"]).parallel_modules == 2
    with pytest.raises(SystemExit):
        parser.parse_args([*base, "--parallel-modules", "5"])
    assert "no limit" in cpos_launch.parallel_line(None, False)
    assert "default 1 (one at a time)" in parser.format_help()
    assert "None" not in cpos_launch.parallel_line(None, False)
    assert "None" not in cpos_launch.parallel_line(None, True)
    [action] = [a for a in parser._actions if "--parallel-modules" in a.option_strings]
    assert "default 1 (one at a time)" in (action.help or "")
    assert "None" not in (action.help or "")
    assert list(action.choices or ()) == [1, 2, 3, 4]


# ---------------------------------------------------------------- end to end, synthetic


_TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|\+00:00)")
_BUILT = re.compile(r'"built_at": "[^"]*"')
_CALL = re.compile(r"call-[0-9a-f]{32}")
_CALLS = re.compile(r'"calls": \[(\{[^\[\]]*\})\]')  # the library's copy of the call log
_ROWS = re.compile(r'(?:\{"module": "[^"]*", "started": "time", "accepted": "time"\}(?:, )?)+')


def _sorted_rows(rows: str) -> str:
    """``{a}, {b}, ...`` with each whole row (its own braces kept) in sorted order."""
    whole = [f"{{{part.removeprefix('{').removesuffix('}')}}}" for part in rows.split("}, {")]
    return ", ".join(sorted(whole))


def _library_data(text: str) -> str:
    """The library's data with its times left out and its call rows, which it lists in the call
    log's order, and its module rows, which it lists in the order they started, sorted."""
    text = _BUILT.sub("built", _TIME.sub("time", text))
    text = _ROWS.sub(lambda rows: "rows:" + _sorted_rows(rows[0]), text)
    return _CALLS.sub(lambda rows: "calls:" + _sorted_rows(rows[1]), text)


def _launched(root: Path, width: str | None, monkeypatch) -> dict[str, str]:
    """Launch the synthetic proof through the real launcher and loop (canned Copilot replies),
    rebuild the library, and return the workspace tree. Left out of the comparison, and nothing
    else: the times in the event log, the call log and the library's run record, and the time
    the library was built (`built_at`); the random
    call ids (the reservation markers' names and each response's `reservation_id`); and the order
    of the event and call log lines, and of the library's copy of the call log, which is the
    order things happened in; and the event log's `launch_started` line, which states the width."""
    context, drop = workspace(root)
    out = root / "runs" / "example-run"
    argv = [
        *("--context", str(context), "--sources", str(drop), "--config", CONFIG, "--cap", "25"),
        *("--out", str(out), "--no-library", "--prior", "none", "--live", "--ruling", str(RULING)),
        "--max-turns",
        "1",
        *(() if width is None else ("--parallel-modules", width)),
    ]
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", DUMMY_KEY)
    monkeypatch.setenv("COPILOT_CLI_PATH", str(Path(__file__)))
    assert launcher.run_engine(argv) == 0
    cpos_launch.update_library_at(root)
    tree = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        text = path.read_bytes()
        if name.endswith((EVENTS, "live/calls.jsonl")):
            lines = _CALL.sub("call-id", _TIME.sub("time", text.decode())).splitlines()
            lines = [line for line in lines if '"launch_started"' not in line]  # states the width
            text = "\n".join(sorted(lines)).encode()
        elif name == "library/library.db":
            with closing(library_store.open_db(path.parent, immutable=True)) as db:
                publication = sources.db_publication(db, admission._EMPTY_ADMISSION)
            logical = json.dumps(publication, ensure_ascii=False)
            assert _CALLS.search(logical)
            text = _library_data(logical).encode()
        elif "/live/modules/" in name and name.endswith(".response.json"):
            text = _CALL.sub("call-id", text.decode()).encode()
        elif "/owner-run-audit/reservations/" in name:
            name = _CALL.sub("call-id", name)
            tree[name] = tree.get(name, "") + hashlib.sha256(text).hexdigest()
            continue
        tree[name] = hashlib.sha256(text).hexdigest()
    return tree


RETAINED_LINE = "Parallel: one module at a time: the plan has retained handoffs"


@pytest.mark.parametrize(
    "asked_retained_said",
    [
        ("2", False, "Parallel: up to 2 at once, as asked"),
        ("3", True, RETAINED_LINE),
        ("1", False, "Parallel: up to 1 at once, as asked"),
        ("1", True, RETAINED_LINE),
        (None, True, RETAINED_LINE),
        (None, False, "Parallel: up to 1 at once, as asked"),
    ],
)
def test_the_launcher_states_the_width_the_run_uses(
    tmp_path, monkeypatch, capsys, asked_retained_said
):
    """The launcher's `Parallel` line, up to the hand-over to the loop (replaced here: nothing
    runs). Every live run gets the line: no limit unless fewer is asked for. A plan with retained
    handoffs is run one module at a time whatever width is asked
    (`test_a_plan_with_retained_handoffs_runs_one_at_a_time_whatever_width_is_asked`), and the
    launcher says that instead of the width asked."""
    import dataclasses

    from deploy_workflow.owners.cpos import RetainedHandoff

    asked, retained, said = asked_retained_said
    prepare = cpos_launch.prepare

    def prepared_with_retained(*args, **kwargs):
        prepared = prepare(*args, **kwargs)
        pin = RetainedHandoff(
            path="retained/CP-0.md", sha256="0" * 64, source_hashes={}, upstream={}
        )
        plan = prepared.plan.model_copy(update={"retained_handoffs": {"CP-0": pin}})
        return dataclasses.replace(prepared, plan=plan)

    def not_run(*args, **kwargs):
        raise RuntimeError("the loop is not part of this test")

    if retained:
        monkeypatch.setattr(cpos_launch, "prepare", prepared_with_retained)
    monkeypatch.setattr(cpos_launch, "run_live_handoffs", not_run)
    monkeypatch.delenv(cpos_launch.PARALLEL_VARIABLE, raising=False)
    monkeypatch.setenv("COPILOT_GITHUB_TOKEN", DUMMY_KEY)
    monkeypatch.setenv("COPILOT_CLI_PATH", str(Path(__file__)))
    context, drop = workspace(tmp_path)
    argv = [
        *("--context", str(context), "--sources", str(drop), "--config", CONFIG, "--cap", "25"),
        *("--out", str(tmp_path / "out"), "--no-library", "--prior", "none"),
        *("--live", "--ruling", str(RULING)),
        *(() if asked is None else ("--parallel-modules", asked)),
    ]
    assert cpos_launch.main(argv) == 1
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("Parallel")]
    assert lines == [said]
    assert "None" not in said


def test_deep_layer_audits_share_slots_without_blocking_the_next_layer(tmp_path, monkeypatch):
    from test_cpos_launch import all_instructions
    from test_qa_s9_hybrid import LAYER_ANSWER

    from deploy_vii import registry

    pathway = "deep_credit_assessment"
    monkeypatch.setattr(registry, "CP5_HYBRID_PATHWAYS", frozenset({pathway}))
    prepared, _ = all_instructions(tmp_path, pathway)
    layer1 = {"CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS", "CP-1C", "CP-1D"}
    layers = {"CP-5QL1", "CP-5QL2", "CP-5QL3", "CP-5QL4"}
    assert prepared.plan.cp5_hybrid_mode == "layer"
    manifest = prepared.manifest.with_name("synthetic.json")
    manifest.write_text(
        prepared.plan.model_copy(
            update={"execution": "synthetic", "provider_cap_usd": Decimal(0)}
        ).model_dump_json()
    )
    overlap, cp2_started = threading.Barrier(2, timeout=WAIT), threading.Event()
    accepted = []

    def execute(task: HandoffTask) -> bytes:
        module = task.module_id
        if module in ("CP-1", "CP-1A"):
            overlap.wait()
        if module == "CP-2":
            cp2_started.set()
        if module == "CP-5QL1":
            assert set(task.handoffs) == layer1 <= set(accepted)
            assert cp2_started.wait(WAIT)
        if module == "CP-5":
            assert set(task.handoffs) == (set(prepared.ordered) - {"CP-5", "CP-6"}) | layers
            assert set(task.handoffs) <= set(accepted)
        if module in layers:
            return LAYER_ANSWER
        return ("\n\n".join(f"## {h}\nObserved." for h in cpos.HEADINGS) + "\n").encode()

    def stop(task: HandoffTask, _: bytes) -> None:
        accepted.append(task.module_id)
        if task.module_id == "CP-5":
            raise RuntimeError("CP-5 accepted")

    out = tmp_path / "run"

    def launch():
        return run_handoffs(
            manifest,
            out,
            execute=execute,
            check=lambda *_: (),
            on_handoff=stop,
            events=out,
            width=4,
        )

    with pytest.raises(RuntimeError, match="CP-5 accepted"):
        _bounded(launch)
    assert all(accepted.count(aid) == 1 for aid in layers)
    assert read_events(out / EVENTS)[0]["modules_at_once"] == 4
    assert "one module at a time" in cpos_launch.parallel_line(4, False, host=True)


def test_the_synthetic_run_is_the_same_tree_one_at_a_time_and_in_parallel(tmp_path, monkeypatch):
    """Scope: the synthetic proof case through the launcher, `HandoffExecutor`, the budget, the
    delivery and the library build, with canned replies (no model, no latency). The earlier a
    module is in the plan, the longer its canned reply takes here, so modules after it finish
    their model work first and must wait for it."""
    # Freeze publication time so the content-addressed completion records can be compared.
    monkeypatch.setattr(
        cpos, "datetime", SimpleNamespace(now=lambda tz: datetime(2026, 1, 29, tzinfo=tz))
    )
    reply = canned_handoff
    order = Case(tmp_path / "plan").ordered

    def slow_first(context, case, *, gated=False):
        time.sleep(0.01 * (len(order) - order.index(context["module_id"])))
        return reply(context, case, gated=gated)

    monkeypatch.setattr(launcher, "canned_handoff", slow_first)
    monkeypatch.delenv(cpos_launch.PARALLEL_VARIABLE, raising=False)
    serial = _launched(tmp_path / "serial", "1", monkeypatch)
    default = _launched(tmp_path / "default", None, monkeypatch)
    two = _launched(tmp_path / "two", "2", monkeypatch)
    widest = _launched(tmp_path / "widest", str(MAX_MODULE_WIDTH), monkeypatch)
    assert any(name.startswith("runs/example-run/deliveries/") for name in serial)
    assert "library/library.db" in serial and len(serial) > 200
    assert serial == default
    assert serial == two
    assert serial == widest

    def named(run: str) -> list[tuple[str, str | None]]:
        events = read_events(tmp_path / run / "runs" / "example-run" / EVENTS)
        return [(e["event"], e.get("module")) for e in events]

    # width-1 and default runs execute one at a time: each module is accepted before the next starts
    expected_marks = [(e, m) for m in order for e in ("module_started", "module_accepted")]
    for run in ("serial", "default"):
        marks = [n for n in named(run) if n[0] in ("module_started", "module_accepted")]
        assert marks == expected_marks
    widths = {
        run: read_events(tmp_path / run / "runs" / "example-run" / EVENTS)[0]
        for run in ("serial", "two", "default")
    }
    assert [widths[run]["modules_at_once"] for run in ("serial", "two", "default")] == [1, 2, 1]
    assert widths["default"]["event"] == "launch_started"
    # and the width-2 and widest runs did overlap: CP-1A started before CP-1 was accepted
    events = read_events(tmp_path / "two" / "runs" / "example-run" / EVENTS)
    names = named("two")
    assert names.index(("module_started", "CP-1A")) < names.index(("module_accepted", "CP-1"))
    widest_names = named("widest")
    assert widest_names.index(("module_started", "CP-1A")) < widest_names.index(
        ("module_accepted", "CP-1")
    )
    assert sorted(m for e, m in names if e == "module_accepted") == sorted(order)
    states = progress(events)
    assert set(states.modules.values()) == {"done"} and states.delivered


def _prepare_h02(tmp_path):
    return cpos_launch.prepare(
        *workspace(tmp_path), tmp_path / "prepared", config=CONFIG, cap="25", prior="none"
    )


def test_h02_m07_run_live_handoffs_held_folder_raises_run_dir_busy_without_events_or_loop_json(
    tmp_path,
):
    prepared, run_dir = _prepare_h02(tmp_path), tmp_path / "run"
    run_dir.mkdir()
    append_event(run_dir, "module_started", module="CP-0")
    before = read_events(run_dir / EVENTS)
    kw = {"ruling": RULING, "check": cpos_launch.checker(prepared.layout), "config": CONFIG}
    with _single_writer(run_dir):
        for width in (0, 1):
            with pytest.raises(RunDirBusy):
                cpos.run_live_handoffs(prepared.manifest, run_dir, module_width=width, **kw)
    assert read_events(run_dir / EVENTS) == before and not (run_dir / "live/loop.json").exists()
    with pytest.raises(ValueError, match="cpos_width"):
        cpos.run_live_handoffs(prepared.manifest, run_dir, module_width=0, **kw)
    assert read_events(run_dir / EVENTS) == before and not (run_dir / "live/loop.json").exists()


def test_h02_run_live_handoffs_completes_without_self_deadlock(tmp_path, monkeypatch):
    from deploy_workflow.model.copilot_adapter import CopilotAdapter
    from deploy_workflow.model.turn import ModelSpec

    prepared = _prepare_h02(tmp_path)
    case_text = f"{prepared.plan.run.issuer_name} as of {prepared.plan.run.as_of}."
    env = {"COPILOT_GITHUB_TOKEN": DUMMY_KEY, "COPILOT_CLI_PATH": __file__}
    spec = ModelSpec(CONFIG, "copilot", "gpt-6.1-sol", "medium")

    class CannedLiveAdapter(CopilotAdapter):
        def __init__(self) -> None:
            super().__init__(spec, RULING, environ=env)

        def complete(self, request, **_identity):
            if any(m.role == "tool" for m in request.messages):
                return Priced.reply(None)
            ctx = json.loads(request.messages[1].text)
            return Priced.reply(canned_handoff(ctx, case_text, gated=True))

    monkeypatch.setattr(cpos, "live_adapter_for", lambda *a, **k: CannedLiveAdapter())
    run_dir, check = tmp_path / "live-run", cpos_launch.checker(prepared.layout)
    receipt = _bounded(
        lambda: cpos.run_live_handoffs(
            prepared.manifest, run_dir, ruling=RULING, check=check, config=CONFIG, module_width=2
        )
    )
    assert receipt.is_file() and progress(read_events(run_dir / EVENTS)).delivered


def test_ak9_the_live_stop_names_the_earlier_cause_without_a_draft(tmp_path, monkeypatch):
    from deploy_workflow.model.copilot_adapter import CopilotAdapter

    prepared, run_dir = _prepare_h02(tmp_path), tmp_path / "live-run"

    def complete(self, request, **_identity):
        context = json.loads(request.messages[1].text)
        module = context["module_id"]
        if module == "CP-1A":
            return Priced.reply("# CP-1A\n\nnot a handoff\n")
        if module == "CP-1":
            _until(lambda: _events(run_dir, "draft_rejected"), "CP-1A's draft rejection")
            return Priced.reply(None)
        return Priced.reply(canned_handoff(context, case_text, gated=True))

    run = prepared.plan.run
    case_text = f"{run.issuer_name} as of {run.as_of}."
    monkeypatch.setattr(CopilotAdapter, "complete", complete)
    with pytest.raises(RuntimeError, match="cpos_live_not_accepted: CP-1 not accepted"):
        _bounded(
            lambda: cpos.run_live_handoffs(
                prepared.manifest,
                run_dir,
                ruling=RULING,
                check=cpos_launch.checker(prepared.layout),
                config=CONFIG,
                module_width=2,
                environ={},
            )
        )
    assert {item["module"] for item in _events(run_dir, "draft_rejected")} == {"CP-1A"}
    [stop] = _events(run_dir, "stopped")
    assert (stop.get("reason"), stop.get("module")) == ("checker", "CP-1")


def test_a_whole_event_missing_only_its_newline_is_kept_when_appended_to(tmp_path: Path) -> None:
    (tmp_path / EVENTS).write_bytes(b'{"event": "first"}')
    append_event(tmp_path, "second")
    assert [e["event"] for e in read_events(tmp_path / EVENTS)] == ["first", "second"]


def test_a_torn_only_line_is_cut_with_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / EVENTS).write_bytes(b'{"event": "fi')
    append_event(tmp_path, "second")
    assert [e["event"] for e in read_events(tmp_path / EVENTS)] == ["second"]
    assert "torn line; 13 bytes dropped" in caplog.text


# ---------------------------------------------------------------- start when ready (S2)
# A module starts when every module it reads from is accepted, and is accepted when its own
# checks pass, whatever else is running. The simulated provider here holds a module open with an
# event the test sets (never a sleep), and "proceeds" only where it calls `task.proceed()`.

SELECTED = ("CP-0", "CP-1", "CP-1A", "CP-3D", "CP-DR", "CP-NEWS", "CP-1D", "CP-2A", "CP-1C", "CP-5")
LAUNCH_HALT = "cpos_halted: {}: the launch was stopped before its next call"


class _Held:
    """A module named in ``held`` answers only once the test releases it (``proceed``: after
    asking ``task.proceed()``, its outcome kept); a module in ``raises`` raises that at once; each
    start is recorded. Leaving the block releases everything, so a failed assertion leaves no
    module waiting."""

    def __init__(self, case: Case, *held: str, proceed: bool = False, raises=None) -> None:
        self.case, self.proceed, self.raises = case, proceed, raises or {}
        self.gate = {m: threading.Event() for m in held}
        self.outcome: dict[str, str] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.open()

    def open(self) -> None:
        for gate in self.gate.values():
            gate.set()

    def __call__(self, task: HandoffTask) -> bytes:
        if (error := self.raises.get(task.module_id)) is not None:
            raise error
        if (gate := self.gate.get(task.module_id)) is not None:
            assert gate.wait(WAIT), f"{task.module_id} was never released"
            if self.proceed:
                try:
                    task.proceed()
                    self.outcome[task.module_id] = "went on"
                except ModuleHalted as halted:
                    self.outcome[task.module_id] = str(halted)
                    raise
        return self.case.answer(task)


def _launch(case: Case, name: str, execute, width: int | None, **more):
    """A launch on a thread of its own, so the test can release held modules. The function it
    returns joins the thread and gives the launch's result or raises what it raised."""
    box: list = []
    manifest, check = more.pop("manifest", case.manifest), more.pop("check", case.check)
    out = case.root / name

    def go() -> None:
        try:
            box.append(
                run_handoffs(
                    manifest, out, execute=execute, check=check, events=out, width=width, **more
                )
            )
        except BaseException as error:  # noqa: BLE001 -- raised again by ``end``
            box.append(error)

    thread = threading.Thread(target=go, daemon=True)
    thread.start()

    def end():
        thread.join(RUN)
        assert box, f"the launch had not ended after {RUN} s"
        if isinstance(box[0], BaseException):
            raise box[0]
        return box[0]

    return end


def _first_round_after(monkeypatch, module: str) -> tuple[threading.Event, list[str]]:
    """Set, with the modules started so far in order, after the first round of starts that
    follows ``module``'s acceptance."""
    take_off = cpos._ModuleLoop._take_off
    done, seen = threading.Event(), []

    def watched(self, board, pool, width):
        take_off(self, board, pool, width)
        if module in self.selected and not done.is_set():
            seen.extend(self.flights)
            done.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", watched)
    return done, seen


@pytest.fixture(scope="module")
def narrow(tmp_path_factory) -> Case:
    return Case(tmp_path_factory.mktemp("narrow"), SELECTED)


@pytest.mark.parametrize(
    ("width", "flying"),
    [
        (None, {"CP-1A", "CP-3D", "CP-DR", "CP-NEWS", "CP-1D", "CP-2A"}),
        (4, {"CP-1A", "CP-3D", "CP-DR", "CP-NEWS"}),
    ],
)
def test_ak1a_a_module_starts_when_its_producers_are_accepted(narrow, monkeypatch, width, flying):
    reads = dependencies(narrow.ordered)
    assert narrow.ordered == SELECTED
    assert reads["CP-1C"] == {"CP-0", "CP-1", "CP-DR"} and reads["CP-3D"] == {"CP-0"}
    assert reads["CP-1D"] == reads["CP-DR"] == {"CP-0", "CP-1"}
    done, seen = _first_round_after(monkeypatch, "CP-1")
    with _Held(narrow, *SELECTED[2:]) as held:
        end = _launch(narrow, f"ak1a-{width}", held, width)
        assert done.wait(WAIT)
        assert set(seen) - {"CP-0", "CP-1"} == flying
        held.open()
        end()


@pytest.mark.parametrize("width", [4, None])
def test_ak1b_a_held_module_does_not_hold_back_the_modules_that_do_not_read_it(
    case, monkeypatch, width
):
    done, seen = _first_round_after(monkeypatch, "CP-1")
    with _Held(case, "CP-1A", "CP-1B", "CP-DR", "CP-NEWS") as held:
        end = _launch(case, f"ak1b-{width}", held, width)
        assert done.wait(WAIT)
        assert set(seen) == {"CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS"}
        held.open()
        end()


@pytest.mark.parametrize("width", [4, None])
def test_ak2_a_module_starts_beside_an_unready_one_earlier_in_the_plan(case, monkeypatch, width):
    """CP-1C reads CP-DR, held; CP-1D reads CP-1B, accepted: CP-1D starts and CP-1C does not."""
    done, seen = _first_round_after(monkeypatch, "CP-1B")
    with _Held(case, "CP-DR") as held:
        end = _launch(case, f"ak2-{width}", held, width)
        assert done.wait(WAIT)
        assert "CP-1D" in seen and "CP-1C" not in seen
        held.open()
        end()


@pytest.mark.parametrize("width", [4, None])
def test_ak3_a_module_is_accepted_the_moment_its_own_checks_pass(case, width):
    name = f"ak3-{width}"
    with _Held(case, "CP-1A") as held:
        end = _launch(case, name, held, width)
        events = case.root / name / EVENTS
        _until(
            lambda: events.is_file() and "CP-1D" in case.events(name, S),
            "CP-1D to start beside the held CP-1A",
        )
        held.open()
        end()
    log = [
        (e["event"], e["module"]) for e in read_events(case.root / name / EVENTS) if "module" in e
    ]
    assert log.index((A, "CP-1B")) < log.index((A, "CP-1A"))
    assert log.index((S, "CP-1D")) < log.index((A, "CP-1A"))


def test_ak5_a_no_limit_run_under_a_cap_that_fits_one_hold_finishes(case):
    """Spend plus holds never pass the cap at a call, no more than one hold is open, and every
    module finishes. (Eight threads reserving at once: the tests that were here, unchanged.)"""
    seen = []

    def hook(adapter: Priced, module: str, index: int, good: str):
        budget = adapter.executor.budget
        seen.append((_committed(budget), len(budget.unsettled)))

    _, _, error = _priced_run(case, "ak5", None, hook, cap="9")
    assert error is None and sorted(case.events("ak5", A)) == sorted(case.ordered)
    assert seen and all(c <= Decimal(9) and open_ <= 1 for c, open_ in seen)


def _refused_run(case: Case, monkeypatch, name: str) -> _Held:
    """CP-1A, CP-DR and CP-NEWS are held beside CP-1B, which its checks refuse. They are
    released only once CP-1B's failure is reported and its thread has ended, and each proceeds
    before it answers."""
    reported = _failed_once_reported(monkeypatch)
    bad = b"# CP-1B\n\nnot a handoff\n"

    with _Held(case, "CP-1A", "CP-DR", "CP-NEWS", proceed=True) as held:
        end = _launch(case, name, lambda t: bad if t.module_id == "CP-1B" else held(t), None)
        assert reported.wait(WAIT)
        _until(lambda: "cpos-module-CP-1B" not in _module_threads(), "CP-1B's thread to end")
        for module in ("CP-1A", "CP-DR", "CP-NEWS"):  # one at a time, each accepted before the next
            held.gate[module].set()
            _until(lambda module=module: module in case.events(name, A), f"{module} to be accepted")
        with pytest.raises(Exception, match="cpos_module_failed: CP-1B"):
            end()
    return held


def test_ak10_after_a_plain_failure_the_modules_in_flight_finish_and_are_accepted(
    case, monkeypatch
):
    held = _refused_run(case, monkeypatch, "ak10")
    assert held.outcome == dict.fromkeys(("CP-1A", "CP-DR", "CP-NEWS"), "went on")
    assert case.events("ak10", A) == ["CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS"]
    assert case.events("ak10", S) == ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS"]


def test_ak11_the_folder_of_a_plain_failure_resumes_after_the_repair(case, monkeypatch):
    _refused_run(case, monkeypatch, "ak11")
    calls: list[str] = []

    def execute(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        return case.answer(task)

    repaired = case.revised("ak11-fix", "CP-1B")
    assert case.run("ak11", execute, None, manifest=repaired).is_file()  # no cpos_interrupted
    assert not {"CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS"} & set(calls)
    accepted = {"CP-0", "CP-1", "CP-1A", "CP-DR", "CP-NEWS"}
    assert len(calls) == len(set(calls)) and set(calls) == set(case.ordered) - accepted


@pytest.mark.parametrize("width", [4, None])
def test_ak12a_an_interrupt_halts_every_module_in_flight(case, monkeypatch, width):
    """The scheduling thread is interrupted with four modules in flight: none makes another
    call, every thread is joined, and the interrupt propagates."""
    take_off, halt = cpos._ModuleLoop._take_off, cpos._Board.halt
    raised, halted = threading.Event(), threading.Event()
    four = {"CP-1A", "CP-1B", "CP-DR", "CP-NEWS"}

    def halting(self, reason):
        halt(self, reason)
        halted.set()  # the reason is set: a module released now is halted at its next call

    monkeypatch.setattr(cpos._Board, "halt", halting)

    def interrupted(self, board, pool, count):
        take_off(self, board, pool, count)
        if four <= self.flights.keys() and not raised.is_set():
            raised.set()
            raise KeyboardInterrupt

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", interrupted)
    with _Held(case, *four, proceed=True) as held:
        end = _launch(case, f"ak12a-{width}", held, width)
        assert raised.wait(WAIT) and halted.wait(WAIT)
        held.open()
        with pytest.raises(KeyboardInterrupt):
            end()
    assert held.outcome == {m: LAUNCH_HALT.format(m) for m in four}
    assert not _module_threads()


def test_ak12b2_an_observer_stop_leaves_a_later_answer_retained_but_not_announced(
    case, monkeypatch
):
    """The observer stops the run at CP-1A while CP-1, before it in the plan, is still in
    flight. CP-1's answer is then retained, not announced to the observer, and not sent again."""
    stopped = _the_scheduler_took_the_stop(monkeypatch)
    calls, observed = [], []

    def execute(task: HandoffTask) -> bytes:
        calls.append(task.module_id)
        if task.module_id == "CP-1":
            assert stopped.wait(WAIT)
        return case.answer(task)

    def observer(task: HandoffTask, raw: bytes) -> None:
        observed.append(task.module_id)
        if task.module_id == "CP-1A":
            raise RuntimeError("evidence review")

    with pytest.raises(RuntimeError, match="evidence review"):
        case.run("ak12b2", execute, None, on_handoff=observer)
    assert case.events("ak12b2", A) == ["CP-0", "CP-1A"] and observed == ["CP-0", "CP-1A"]
    calls.clear()
    assert case.run("ak12b2", execute, None).is_file()
    assert set(calls) == set(case.ordered) - {"CP-0", "CP-1", "CP-1A"}


_STOPS = {
    "overrun": (lambda good: Priced.reply(good, usd="8.00"), "budget"),
    "unknown": (
        lambda good: AdapterReply("sent_unknown", None, None, None, "ConnectionLost", None, 1, 2),
        "provider",
    ),
}


@pytest.mark.parametrize("width", [2, 4, None])
@pytest.mark.parametrize("kind", ["overrun", "unknown"])
def test_ak12c1_the_recorded_reason_is_the_stop_itself(case, kind, width):
    """CP-1A's call overruns or has an unknown charge while CP-1, before it in the plan, is
    between two calls: its next reserve is refused because the run is stopped."""
    stop, reason = _STOPS[kind]

    def hook(adapter: Priced, module: str, index: int, good: str):
        if module == "CP-1A":
            return stop(good)
        if module == "CP-1" and index == 0:
            _until(lambda: adapter.executor.budget.stop_kind == kind, f"CP-1A's {kind}")
            return Priced.reply(None)  # no tool call: the loop asks again, and is refused
        return None

    name = f"ak12c1-{kind}-{width}"
    out, _, error = _priced_run(case, name, width, hook)
    assert str(error).startswith("cpos_live_stopped") and stop_reason(error) == reason
    assert progress(read_events(out / EVENTS)).stop == reason


@pytest.mark.parametrize("width", [2, None])
@pytest.mark.parametrize("kind", ["overrun", "unknown", "known"])  # c2, c3, c4
def test_ak12c_a_call_that_stopped_the_ledger_is_the_failure_raised(case, monkeypatch, kind, width):
    """CP-1 is refused by its checks, then CP-1A's call stops the ledger (an overrun or an unknown
    charge): that stop is raised, CP-1's noted. A provider error whose charge is known stops no
    ledger: CP-1, the earliest, is raised."""
    raised, reason, also = {
        "overrun": ("cpos_live_stopped", "budget", "CP-1 also stopped"),
        "unknown": ("cpos_live_stopped", "provider", "CP-1 also stopped"),
        "known": ("cpos_module_failed: CP-1", "checker", "CP-1A also stopped"),
    }[kind]
    failed = _failed_once_reported(monkeypatch)
    stop = {
        **{k: v[0] for k, v in _STOPS.items()},
        "known": lambda good: AdapterReply(
            "sent_known", None, None, 500, "ServerError", None, 1, 2
        ),
    }[kind]

    def hook(adapter: Priced, module: str, index: int, good: str):
        if module == "CP-1A":
            assert failed.wait(WAIT)  # CP-1 has failed first
            return stop(good)
        return None

    def check(task: HandoffTask, raw: bytes) -> tuple[str, ...]:
        return (
            ("the test's check refuses CP-1",)
            if task.module_id == "CP-1"
            else case.check(task, raw)
        )

    name = f"ak12c-{kind}-{width}"
    _, _, error = _priced_run(case, name, width, hook, check=check)
    assert str(error).startswith(raised) and stop_reason(error) == reason
    assert error.__notes__[0].startswith(also)


@pytest.mark.parametrize("width", [2, None])
def test_ak12f_a_reported_ledger_stop_halts_every_module_in_flight_at_its_next_call(
    case, monkeypatch, width
):
    """CP-1A's call has an unknown charge: its stop is certain the moment it is reported. While
    CP-1A is held after that report and before its settle, CP-1, before it in the plan, asks to
    make its next call: it is halted, and sends nothing (R6). The failure raised is CP-1A's own
    stop, the run's reason the budget's."""
    held, settling, ended = threading.Event(), threading.Event(), threading.Event()
    outcome: list[str] = []
    proceed = cpos._Board.proceed

    def proceed_noted(board, module_id):
        try:
            proceed(board, module_id)
        except ModuleHalted:
            if module_id == "CP-1":
                outcome.append("refused")
                ended.set()
            raise

    monkeypatch.setattr(cpos._Board, "proceed", proceed_noted)

    def hook(adapter: Priced, module: str, index: int, good: str):
        budget = adapter.executor.budget
        if module == "CP-1A":
            settle = budget.settle

            def settle_later(call_id, actual):
                if actual is None:  # CP-1A's call, reported but not yet settled
                    settling.set()
                    assert ended.wait(WAIT), "CP-1 was neither refused nor sent"
                return settle(call_id, actual)

            monkeypatch.setattr(budget, "settle", settle_later)
            held.set()
            return AdapterReply("sent_unknown", None, None, None, "ConnectionLost", None, 1, 2)
        if module == "CP-1" and index == 0:
            assert held.wait(WAIT) and settling.wait(WAIT)
            return Priced.reply(None)  # no tool call: the loop asks for its next call
        if module == "CP-1" and index == 1:
            outcome.append("sent")
            ended.set()
        return None

    name = f"ak12f-{width}"
    out, _, error = _priced_run(case, name, width, hook)
    assert outcome == ["refused"], outcome  # CP-1 sent no second call
    assert isinstance(error, LedgerStop) and str(error).startswith("cpos_live_stopped")
    assert stop_reason(error) == "provider"  # the key's reason for an unknown charge (AK-12c1)
    assert progress(read_events(out / EVENTS)).stop == stop_reason(error)


# AK-14: a Signal revocation. A revoked item is simulated: the verifier refuses every set that
# holds it, and the executor's admitted set of a module is the one item the test names for it.


def _signal(monkeypatch, items: dict[str, int]):
    from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet

    revoked: set[int] = set()

    def admitted(_execute) -> AdmittedSignalSet:
        n = items.get(threading.current_thread().name.removeprefix("cpos-module-"))
        extra = [] if n is None else [AdmittedSignalItem(n, "news", "https://n/1", False, 1, 1)]
        return AdmittedSignalSet("store").with_items(extra, signal_store_id="store")

    def verify(found: AdmittedSignalSet) -> None:
        if any(item.source_id in revoked for item in found.items):
            raise cpos.SignalAuthorityRevoked("signal_ai_revoked")

    monkeypatch.setattr(cpos, "_executor_admitted_signal", admitted)
    return revoked, verify


REVOKED = cpos.SignalAuthorityRevoked("signal_ai_revoked")


def _revoked_in_flight(case, monkeypatch, name, proceed, **more):
    """CP-DR reports a revocation beside the held CP-1A, CP-1B and CP-NEWS, which are released
    once it is reported. Returns the modules held and the revocation the launch raised."""
    reported = _failed_once_reported(monkeypatch)
    with _Held(
        case, "CP-1A", "CP-1B", "CP-NEWS", proceed=proceed, raises={"CP-DR": REVOKED}
    ) as held:
        end = _launch(case, name, held, None, **more)
        assert reported.wait(WAIT)
        held.open()
        with pytest.raises(cpos.SignalAuthorityRevoked) as error:
            end()
    return held, error.value


def test_ak14a_a_revocation_halts_every_module_in_flight_at_its_next_call(case, monkeypatch):
    held, error = _revoked_in_flight(case, monkeypatch, "ak14a", True)
    assert set(held.outcome) == {"CP-1A", "CP-1B", "CP-NEWS"} and error is REVOKED
    assert all(v.startswith("cpos_halted") for v in held.outcome.values())
    assert case.events("ak14a", S) == ["CP-0", "CP-1", "CP-1A", "CP-1B", "CP-DR", "CP-NEWS"]


def test_ak14d1_nothing_is_accepted_or_announced_once_a_revocation_is_reported(case, monkeypatch):
    observed = []
    _revoked_in_flight(
        case, monkeypatch, "ak14d1", False, on_handoff=lambda t, _raw: observed.append(t.module_id)
    )
    assert case.events("ak14d1", A) == ["CP-0", "CP-1"] and observed == ["CP-0", "CP-1"]


def test_ak14d2_a_revocation_reported_while_the_observer_runs_stops_the_next_acceptance(
    case, monkeypatch
):
    """CP-1A and CP-1B have both finished when the revocation is reported, while the observer
    handles CP-1A: CP-1B is neither accepted nor announced."""
    reported = _failed_once_reported(monkeypatch)
    observing, observed = threading.Event(), []
    held = _Held(case, "CP-1A", "CP-1B", "CP-NEWS", raises={"CP-DR": REVOKED})

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-DR":
            held.gate["CP-1A"].set()  # CP-1 is accepted: CP-1A may now finish
            assert observing.wait(WAIT)
        return held(task)

    def observer(task: HandoffTask, raw: bytes) -> None:
        observed.append(task.module_id)
        if task.module_id == "CP-1A":
            observing.set()
            held.gate["CP-1B"].set()
            held.gate["CP-NEWS"].set()
            assert reported.wait(WAIT)
            # CP-1B's thread has ended, so its answer is there to be landed when this returns
            _until(lambda: "cpos-module-CP-1B" not in _module_threads(), "CP-1B's thread to end")

    with pytest.raises(cpos.SignalAuthorityRevoked):
        case.run("ak14d2", execute, None, on_handoff=observer)
    assert case.events("ak14d2", A) == ["CP-0", "CP-1", "CP-1A"]
    assert observed == ["CP-0", "CP-1", "CP-1A"]


def test_a_revocation_reported_between_the_check_and_the_acceptance_leaves_the_module_unaccepted(
    case, monkeypatch
):
    """CP-1 is in flight when CP-1A is landed. The revocation is reported on the scheduler's
    own thread at the one point the acceptance can still be stopped, as the answer is read: the
    failures are read, the revocation looked for and the module accepted in one hold of the
    board, so a report there is seen by that look. CP-1A is neither accepted nor announced."""
    submit, observed = cpos._Threads.submit, []

    def submitted(self, work, board, task):
        future = submit(self, work, board, task)
        if task.module_id == "CP-1A":
            result = future.result

            def reporting(*args, **more):
                board.report("CP-1", REVOKED)
                held.open()  # CP-1 is halted at its next call, not left waiting
                return result(*args, **more)

            future.result = reporting
        return future

    monkeypatch.setattr(cpos._Threads, "submit", submitted)
    with pytest.raises(cpos.SignalAuthorityRevoked), _Held(case, "CP-1", proceed=True) as held:
        case.run(
            "between-check-and-accept",
            held,
            None,
            on_handoff=lambda t, _raw: observed.append(t.module_id),
        )
    assert "CP-1A" not in case.events("between-check-and-accept", A)
    assert "CP-1A" not in observed


def test_the_failures_are_read_and_the_module_accepted_in_one_hold_of_the_board(case, monkeypatch):
    """``_land`` reads the failures and accepts the module in a single hold of the board, so a
    module's thread cannot report in between. The board's lock is the only thing a report needs
    to get in, so the order of what the scheduler does with it is the proof: the last failures
    read before CP-1A's acceptance is made with the lock held by the scheduler, and the lock
    is not released before the acceptance (a log of the scheduler's own calls, no timing)."""
    log: list[tuple] = []
    note, accept, leave = (
        cpos._ModuleLoop._note_failures,
        cpos._Board.accept,
        cpos._Board.__exit__,
    )

    def noted(self, board):
        log.append(("note", board._changed._is_owned()))
        return note(self, board)

    def accepted(self, module_id, raw):
        log.append(("accept", module_id, self._changed._is_owned()))
        return accept(self, module_id, raw)

    def left(self, *exc):
        log.append(("release",))
        return leave(self, *exc)

    monkeypatch.setattr(cpos._ModuleLoop, "_note_failures", noted)
    monkeypatch.setattr(cpos._Board, "accept", accepted)
    monkeypatch.setattr(cpos._Board, "__exit__", left)
    with _Held(case, "CP-1") as held:
        case.run(
            "one-hold",
            held,
            None,
            on_handoff=lambda t, _raw: held.open() if t.module_id == "CP-1A" else None,
        )
    at = log.index(("accept", "CP-1A", True))
    assert log[at - 1] == ("note", True)


def test_a_module_that_reports_a_plain_error_and_then_the_stop_of_the_ledger_is_the_stop(case):
    """CP-1A reports a plain error, then a call that stopped the ledger, and its teardown then
    raises another fault: the stop is the failure raised (R7), with CP-1's plain failure noted."""
    both = threading.Barrier(2, timeout=WAIT)

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            both.wait()
            raise RuntimeError("cpos_live_stopped: the provider refused CP-1")
        if task.module_id == "CP-1A":
            both.wait()
            task.failed(RuntimeError("a plain error of CP-1A"))
            task.failed(LedgerStop("cpos_live_stopped: CP-1A's call left a stop on the ledger"))
            raise OSError("teardown of CP-1A")
        return case.answer(task)

    with pytest.raises(LedgerStop) as raised:
        case.run("plain-then-stop", execute, None)
    assert any("CP-1 also stopped" in note for note in raised.value.__notes__)


def test_a_graver_failure_kept_as_the_cause_carries_the_later_exception_and_its_notes(case):
    """CP-1A reports a stop of the ledger, then its future ends with a plain verification error
    that has a teardown note: the stop stays the cause, and the later error and its note are
    on it."""

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1A":
            task.failed(LedgerStop("cpos_live_stopped: CP-1A's call left a stop on the ledger"))
            later = ValueError("verification of CP-1A failed")
            later.add_note("its hold was not released: OSError: disk")
            raise later
        return case.answer(task)

    with pytest.raises(LedgerStop) as raised:
        case.run("graver-kept", execute, None)
    notes = "\n".join(getattr(raised.value, "__notes__", []))
    assert "verification of CP-1A failed" in notes
    assert "its hold was not released: OSError: disk" in notes


def test_a_revocation_re_raised_with_a_note_keeps_the_note(case):
    """CP-1A reports the revocation, and its teardown raises it again with a note (a hold whose
    release failed): the launch raises that one, the note on it."""

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1A":
            task.failed(cpos.SignalAuthorityRevoked("signal_ai_revoked"))
            again = cpos.SignalAuthorityRevoked("signal_ai_revoked")
            again.add_note("its hold was not released: OSError: disk")
            raise again
        return case.answer(task)

    with pytest.raises(cpos.SignalAuthorityRevoked) as raised:
        case.run("revoked-with-a-note", execute, None)
    assert "its hold was not released: OSError: disk" in getattr(raised.value, "__notes__", [])


def test_ak14e_a_revocation_reported_after_a_plain_error_still_stops_acceptance(case, monkeypatch):
    """CP-1 reports a plain error and then, from the same call, a revocation (as the executor
    does when the post-dispatch verification fails after a bad reply). CP-1A finishes with an
    answer afterwards: it is neither accepted nor announced, and the revocation is raised."""
    reports, report = [], cpos._ModuleLoop._report

    def counting(board, module_id, error):
        report(board, module_id, error)
        reports.append(module_id)

    monkeypatch.setattr(cpos._ModuleLoop, "_report", staticmethod(counting))
    observed = []

    def execute(task: HandoffTask) -> bytes:
        if task.module_id == "CP-1":
            task.failed(RuntimeError("cpos_live_stopped: sent_unknown"))
            task.failed(REVOKED)
            raise REVOKED
        return held(task)

    with _Held(case, "CP-1A") as held:
        end = _launch(
            case,
            "ak14e",
            execute,
            None,
            on_handoff=lambda t, _raw: observed.append(t.module_id),
        )
        _until(lambda: reports.count("CP-1") >= 2, "both reports of CP-1")
        _until(lambda: "cpos-module-CP-1" not in _module_threads(), "CP-1's thread to end")
        held.open()
        with pytest.raises(cpos.SignalAuthorityRevoked):
            end()
    assert case.events("ak14e", A) == ["CP-0"] and observed == ["CP-0"]


def test_ak14b_a_refusal_at_dispatch_halts_the_modules_in_flight(case, monkeypatch):
    """CP-1C's upstream set (CP-DR's) is refused at its dispatch while CP-1A is in flight, which
    then proceeds: it is halted, CP-1C never starts, and the revocation is raised."""
    revoked, verify = _signal(monkeypatch, {"CP-DR": 1})
    take_off, taken = cpos._ModuleLoop._take_off, threading.Event()

    def watched(self, board, pool, width):
        take_off(self, board, pool, width)
        if self.failures:
            taken.set()

    monkeypatch.setattr(cpos._ModuleLoop, "_take_off", watched)
    with _Held(case, "CP-1A", proceed=True) as held:
        end = _launch(
            case,
            "ak14b",
            held,
            None,
            signal_authority_verifier=verify,
            on_handoff=lambda t, _raw: revoked.add(1) if t.module_id == "CP-DR" else None,
        )
        assert taken.wait(WAIT)
        held.open()
        with pytest.raises(cpos.SignalAuthorityRevoked, match="signal_ai_revoked"):
            end()
    assert held.outcome["CP-1A"].startswith("cpos_halted: CP-1A")
    assert "CP-1C" not in case.events("ak14b", S)


def test_ak17_the_launch_records_how_many_modules_it_may_run_at_once(case):
    for width, expected in ((2, 2), (3, 3), (4, 4), (None, len(case.ordered))):
        name = f"ak17-{width}"
        case.run(name, case.answer, width)
        assert read_events(case.root / name / EVENTS)[0]["modules_at_once"] == expected
