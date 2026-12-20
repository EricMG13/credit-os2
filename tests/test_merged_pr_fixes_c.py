"""Regression tests for merged-PR review findings 6 and 7 (group C)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from deploy_workflow.model import copilot_adapter
from deploy_workflow.owners import cpos


def test_replayed_authority_write_goes_through_the_revocation_barrier(tmp_path: Path) -> None:
    """#6: resealing a retained module's authority must be refused once the purge began."""

    def halted(write: Any, *args: Any) -> None:
        raise cpos.ModuleHalted("cpos_halted: revocation purge started")

    task = SimpleNamespace(retain=halted)
    ctx = cpos._AttemptCtx(retained=b"retained response", module_id="CP-1")
    authority = tmp_path / "1.signal_authority.json"
    with pytest.raises(cpos.ModuleHalted):
        cpos._existing_attempt_authority(authority, tmp_path / "1.review.json", ctx, task)  # type: ignore[arg-type]
    assert not authority.exists()


def test_a_drain_timeout_purges_idle_modules_and_keeps_the_held_one(tmp_path: Path) -> None:
    """#7: a stalled writer keeps only its own module's files; the rest is purged."""
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    held = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    for path in (idle, held):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")

    modules = SimpleNamespace(
        directory=tmp_path,
        stop_persistence=lambda: frozenset({"CP-1A"}),
        affected_modules_on_revocation=lambda: {"CP-1", "CP-1A"},
        purged_modules=set(),
        unpurged_modules=set(),
        _persistence_changed=threading.Condition(),
        changes=None,
    )
    retained = {"CP-1": b"idle input", "CP-1A": b"held input"}
    inputs = {m: tmp_path / "inputs" / cpos._sha(raw) for m, raw in retained.items()}
    inputs["CP-1"].parent.mkdir()
    for path in inputs.values():
        path.write_bytes(b"x")
    error = KeyboardInterrupt("stop")
    with pytest.raises(cpos._PersistenceDrainTimeout):
        cpos._purge_unpublished_on_revocation(modules, retained, {}, ())  # type: ignore[arg-type]
    assert not idle.exists()
    assert held.exists()
    assert not inputs["CP-1"].exists()
    assert inputs["CP-1A"].exists()
    assert modules.purged_modules == {"CP-1"}  # the held module stays due for a purge
    cpos._purge_after_stop(
        error,
        lambda: cpos._purge_unpublished_on_revocation(modules, retained, {}, ()),  # type: ignore[arg-type]
    )
    assert error.__notes__ == ["revocation purge incomplete: artifact writes did not drain"]


def test_persist_counts_writers_per_module() -> None:
    """#7: stop_persistence names the modules whose writers are still open."""
    loop = cpos._ModuleLoop.__new__(cpos._ModuleLoop)
    loop._persistence_changed = threading.Condition()
    loop._active_writers = 0
    loop._writers_by_module = {}
    loop._purging = False
    with loop._persist("CP-1A"):
        # shorten the drain wait: the writer never leaves inside this block
        original = loop._persistence_changed.wait_for
        loop._persistence_changed.wait_for = lambda pred, timeout: original(pred, 0.01)  # type: ignore[method-assign]
        assert loop.stop_persistence() == frozenset({"CP-1A"})
    assert loop._writers_by_module == {}


def test_unrelated_stalled_writer_does_not_raise_drain_timeout(tmp_path: Path) -> None:
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    unaffected = tmp_path / "requests" / "CP-0" / "fp" / "1.request.json"
    for path in (idle, unaffected):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")

    modules = SimpleNamespace(
        directory=tmp_path,
        stop_persistence=lambda: frozenset({"CP-0"}),
        affected_modules_on_revocation=lambda: {"CP-1"},
        purged_modules=set(),
        unpurged_modules=set(),
        _persistence_changed=threading.Condition(),
        changes=None,
    )
    cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not idle.exists()
    assert unaffected.exists()
    assert modules.purged_modules == {"CP-1"}
    assert modules.unpurged_modules == set()


def test_drain_timeout_names_only_unpurged_affected_modules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    modules = SimpleNamespace(
        directory=tmp_path,
        stop_persistence=lambda: frozenset({"CP-0", "CP-1A"}),
        affected_modules_on_revocation=lambda: {"CP-1", "CP-1A"},
        purged_modules=set(),
        unpurged_modules=set(),
        _persistence_changed=threading.Condition(),
        changes=None,
    )

    def run_purge() -> None:
        cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]

    with pytest.raises(cpos._PersistenceDrainTimeout) as raised:
        run_purge()
    assert raised.value.modules == frozenset({"CP-1A"})
    assert modules.unpurged_modules == {"CP-1A"}
    error = KeyboardInterrupt("stop")
    with caplog.at_level(logging.WARNING):
        cpos._purge_after_stop(error, run_purge)
    assert "CP-1A" in caplog.text
    assert "CP-0" not in caplog.text


def test_persist_notifies_all_drain_waiters() -> None:
    loop = cpos._ModuleLoop.__new__(cpos._ModuleLoop)
    loop._persistence_changed = threading.Condition()
    loop._active_writers = 0
    loop._writers_by_module = {}
    loop._purging = False
    entered, both_waiting, release = (threading.Event() for _ in range(3))
    results: list[frozenset[str]] = []
    waiting, notified = 0, 0
    real_wait_for = loop._persistence_changed.wait_for
    real_notify_all = loop._persistence_changed.notify_all

    def tracked_wait_for(pred: Any, timeout: float | None = None) -> bool:
        nonlocal waiting
        waiting += 1
        if waiting == 2:
            both_waiting.set()
        return real_wait_for(pred, timeout)

    def tracked_notify_all() -> None:
        nonlocal notified
        notified += 1
        real_notify_all()

    loop._persistence_changed.wait_for = tracked_wait_for  # type: ignore[method-assign]
    loop._persistence_changed.notify_all = tracked_notify_all  # type: ignore[method-assign]

    def writer() -> None:
        with loop._persist("CP-1A"):
            entered.set()
            assert release.wait(5)

    def drainer() -> None:
        results.append(loop.stop_persistence())

    w = threading.Thread(target=writer, daemon=True)
    w.start()
    assert entered.wait(5)
    drainers = [threading.Thread(target=drainer, daemon=True) for _ in range(2)]
    for d in drainers:
        d.start()
    assert both_waiting.wait(5)
    release.set()
    w.join(5)
    for d in drainers:
        d.join(5)
        assert not d.is_alive()
    assert notified == 1
    assert results == [frozenset(), frozenset()]


def test_late_revocation_retries_unpurged_module_after_writer_drains(tmp_path: Path) -> None:
    held_file = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    held_file.parent.mkdir(parents=True)
    held_file.write_bytes(b"{}")

    loop = cpos._ModuleLoop.__new__(cpos._ModuleLoop)
    loop.directory = tmp_path
    loop.ordered = ("CP-1A",)
    loop.producers = {"CP-1A": ()}
    loop.admitted_by_module = {}
    loop.in_flight_admitted = {}
    loop._admitted_lock = threading.Lock()
    loop._persistence_changed = threading.Condition()
    loop._active_writers = 0
    loop._writers_by_module = {}
    loop._purging = False
    loop.flights = {}
    loop.failures = {"CP-1A": cpos.SignalAuthorityRevoked("revoked")}
    loop.foreground_purge_done = threading.Event()
    loop.purged_modules = set()
    loop.unpurged_modules = set()
    loop.changes = None
    loop.signal_authority_verifier = None

    board = cpos._Board(loop.ordered, {})
    known = loop.reported_revocations()
    interrupt = KeyboardInterrupt("stop")

    def purge(mod: cpos._ModuleLoop) -> None:
        cpos._purge_unpublished_on_revocation(mod, {}, {}, ())

    original_wait_for = loop._persistence_changed.wait_for
    with loop._persist("CP-1A"):
        loop._persistence_changed.wait_for = (  # type: ignore[method-assign]
            lambda pred, timeout=None: original_wait_for(pred, 0.01)
        )
        cpos._purge_after_stop(interrupt, lambda: purge(loop))
        loop.foreground_purge_done.set()
        assert loop.unpurged_modules == {"CP-1A"}
        assert held_file.exists()
    loop._persistence_changed.wait_for = original_wait_for  # type: ignore[method-assign]
    loop._purge_late_revocation(board, interrupt, purge, known)
    assert not held_file.exists()
    assert loop.unpurged_modules == set()
    assert loop.purged_modules == {"CP-1A"}


def test_compaction_only_timeout_is_not_booked_as_a_known_zero_charge() -> None:
    """#8 (D1562): a timeout whose only usage is a compaction charge is unknown, not $0."""
    from tests.model._compaction import COMPLETE_CP8, START_CP8

    nano = {"totalNanoAiu": 5_000_000}
    used = {**COMPLETE_CP8["compactionTokensUsed"], "copilotUsage": nano}
    summary = {
        "model": "gpt-6.1-sol",
        "inputTokens": 100,
        "outputTokens": 10,
        "finishReason": "stop",
        "apiCallId": "summary",
        "copilotUsage": nano,
    }
    records = [
        {"type": "session.compaction_start", "data": START_CP8},
        {"type": "assistant.usage", "data": summary},
        {
            "type": "session.compaction_complete",
            "data": {**COMPLETE_CP8, "compactionTokensUsed": used},
        },
    ]
    assert copilot_adapter._timeout_usages(records, "gpt-6.1-sol", []) is None
