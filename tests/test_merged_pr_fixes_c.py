"""Regression tests for merged-PR review findings 6 and 7 (group C)."""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest

from deploy_vii.contracts import Run
from deploy_workflow.owners import cpos


def _task(
    module_id: str,
    persistence: Callable[[], contextlib.AbstractContextManager[None]] = contextlib.nullcontext,
) -> cpos.HandoffTask:
    run = Run(
        run_id="r1",
        issuer_id="NBH",
        issuer_name="N",
        as_of=date(2025, 6, 30),
        case_kind="public",
        pathway="credit_snapshot",
    )
    return cpos.HandoffTask(run, module_id, b"", {}, {}, 1, (), persistence=persistence)


def test_replayed_authority_write_goes_through_the_revocation_barrier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#6: resealing a retained module's authority must be refused once the purge began."""
    loop = _loop_stub()
    loop.stop_persistence()
    retain_calls: list[tuple[Any, tuple[Any, ...]]] = []
    real_retain = cpos.HandoffTask.retain

    def tracked_retain(self: cpos.HandoffTask, write: Any, *args: Any, **kwargs: Any) -> Any:
        retain_calls.append((write, args))
        return real_retain(self, write, *args, **kwargs)

    monkeypatch.setattr(cpos.HandoffTask, "retain", tracked_retain)
    run_dir = tmp_path / "run"
    folder = run_dir / "requests" / "CP-1" / "fp"
    folder.mkdir(parents=True)
    authority = folder / "1.signal_authority.json"
    review = folder / "1.review.json"
    ctx = cpos._AttemptCtx(retained=b"retained response", module_id="CP-1")
    expected_auth = cpos.AdmittedSignalSet().to_bytes()
    task = _task("CP-1", partial(loop._persist, "CP-1"))
    with (
        patch.object(
            cpos, "_put_attempt_authority", wraps=cpos._put_attempt_authority
        ) as put_auth_spy,
        pytest.raises(cpos.ModuleHalted, match="revocation purge started"),
    ):
        cpos._existing_attempt_authority(authority, review, ctx, task)
    assert retain_calls == [(put_auth_spy, (run_dir, authority, expected_auth))]
    assert put_auth_spy.call_count == 0
    assert not authority.exists()


def test_replayed_authority_write_runs_put_attempt_authority_and_put_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """#6: allowed replay passes through current.retain and executes #1235's bounded put."""
    loop = _loop_stub()
    retain_calls: list[tuple[Any, tuple[Any, ...]]] = []
    real_retain = cpos.HandoffTask.retain

    def tracked_retain(self: cpos.HandoffTask, write: Any, *args: Any, **kwargs: Any) -> Any:
        retain_calls.append((write, args))
        return real_retain(self, write, *args, **kwargs)

    monkeypatch.setattr(cpos.HandoffTask, "retain", tracked_retain)
    run_dir = tmp_path / "run"
    folder = run_dir / "requests" / "CP-1" / "fp"
    folder.mkdir(parents=True)
    authority = folder / "1.signal_authority.json"
    review = folder / "1.review.json"
    ctx = cpos._AttemptCtx(retained=b"retained response", module_id="CP-1")
    expected_auth = cpos.AdmittedSignalSet().to_bytes()
    with (
        patch.object(loop, "_persist", wraps=loop._persist) as persist_spy,
        patch.object(
            cpos, "_put_attempt_authority", wraps=cpos._put_attempt_authority
        ) as put_auth_spy,
        patch.object(cpos, "_put_inside", wraps=cpos._put_inside) as put_inside_spy,
    ):
        task = _task("CP-1", partial(loop._persist, "CP-1"))
        result = cpos._existing_attempt_authority(authority, review, ctx, task)
    persist_spy.assert_called_once_with("CP-1")
    assert loop._writers_by_module == {}
    assert retain_calls == [(put_auth_spy, (run_dir, authority, expected_auth))]
    assert put_auth_spy.call_args.args == (run_dir, authority, expected_auth)
    assert put_inside_spy.call_args.args == (
        run_dir,
        "requests/CP-1/fp/1.signal_authority.json",
        expected_auth,
    )
    assert authority.read_bytes() == expected_auth
    assert result == (cpos.AdmittedSignalSet(), expected_auth, None)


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
        lambda: cpos._purge_unpublished_on_revocation(  # type: ignore[arg-type]
            modules, retained, {}, ()
        ),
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

        def _short_wait(pred: Callable[[], Any], _timeout: float | None = None) -> Any:
            return original(pred, 0.01)

        loop._persistence_changed.wait_for = _short_wait  # type: ignore[method-assign]
        assert loop.stop_persistence() == frozenset({"CP-1A"})
    assert loop._writers_by_module == {}


def _modules_stub(directory: Path, stalled: frozenset[str], affected: set[str]) -> SimpleNamespace:
    return SimpleNamespace(
        directory=directory,
        stop_persistence=lambda: stalled,
        affected_modules_on_revocation=lambda: affected,
        purged_modules=set(),
        unpurged_modules=set(),
        _persistence_changed=threading.Condition(),
        changes=None,
    )


def _loop_stub(tmp_path: Path | None = None) -> cpos._ModuleLoop:
    loop = cpos._ModuleLoop.__new__(cpos._ModuleLoop)
    loop._persistence_changed = threading.Condition()
    loop._active_writers, loop._writers_by_module, loop._purging = 0, {}, False
    if tmp_path is not None:
        loop.directory, loop.ordered, loop.producers = tmp_path, ("CP-1A",), {"CP-1A": set()}
        loop.admitted_by_module, loop.in_flight_admitted, loop.flights = {}, {}, {}
        loop._admitted_lock = threading.Lock()
        loop.failures = {"CP-1A": cpos.SignalAuthorityRevoked("revoked")}
        loop.foreground_purge_done = threading.Event()
        loop.purged_modules, loop.unpurged_modules = set(), set()
        loop.changes = loop.signal_authority_verifier = None
    return loop


def test_unrelated_stalled_writer_does_not_raise_drain_timeout(tmp_path: Path) -> None:
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    unaffected = tmp_path / "requests" / "CP-0" / "fp" / "1.request.json"
    for path in (idle, unaffected):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")
    modules = _modules_stub(tmp_path, frozenset({"CP-0"}), {"CP-1"})
    cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not idle.exists() and unaffected.exists()
    assert modules.purged_modules == {"CP-1"} and modules.unpurged_modules == set()


def test_drain_timeout_names_only_unpurged_affected_modules(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    modules = _modules_stub(tmp_path, frozenset({"CP-0", "CP-1A"}), {"CP-1", "CP-1A"})

    def run_purge() -> None:
        cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]

    with pytest.raises(cpos._PersistenceDrainTimeout) as raised:
        run_purge()
    assert raised.value.modules == frozenset({"CP-1A"})
    assert modules.unpurged_modules == {"CP-1A"}
    with caplog.at_level(logging.WARNING):
        cpos._purge_after_stop(KeyboardInterrupt("stop"), run_purge)
    assert "CP-1A" in caplog.text and "CP-0" not in caplog.text


def test_persist_notifies_all_drain_waiters() -> None:
    loop = _loop_stub()
    entered, both_waiting, release = (threading.Event() for _ in range(3))
    results: list[frozenset[str]] = []
    waiting = 0
    real_wait_for = loop._persistence_changed.wait_for

    def tracked_wait_for(pred: Callable[[], Any], timeout: float | None = None) -> Any:
        nonlocal waiting
        waiting += 1
        if waiting == 2:
            both_waiting.set()
        return real_wait_for(pred, timeout)

    def writer() -> None:
        with loop._persist("CP-1A"):
            entered.set()
            assert release.wait(5)

    loop._persistence_changed.wait_for = tracked_wait_for  # type: ignore[method-assign]
    with patch.object(
        loop._persistence_changed, "notify_all", wraps=loop._persistence_changed.notify_all
    ) as notify_spy:
        w = threading.Thread(target=writer, daemon=True)
        w.start()
        assert entered.wait(5)
        drainers = [
            threading.Thread(
                target=lambda: results.append(loop.stop_persistence()),
                daemon=True,
            )
            for _ in range(2)
        ]
        for d in drainers:
            d.start()
        assert both_waiting.wait(5)
        release.set()
        for t in (w, *drainers):
            t.join(5)
            assert not t.is_alive()
    assert notify_spy.call_count == 1 and results == [frozenset(), frozenset()]


def test_late_revocation_retries_unpurged_module_after_writer_drains(tmp_path: Path) -> None:
    held_file = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    held_file.parent.mkdir(parents=True)
    held_file.write_bytes(b"{}")
    loop = _loop_stub(tmp_path)
    board = cpos._Board(loop.ordered, {})
    known, interrupt = loop.reported_revocations(), KeyboardInterrupt("stop")

    def purge(mod: cpos._ModuleLoop) -> None:
        cpos._purge_unpublished_on_revocation(mod, {}, {}, ())

    original_wait_for = loop._persistence_changed.wait_for

    def _short_wait(pred: Callable[[], Any], _timeout: float | None = None) -> Any:
        return original_wait_for(pred, 0.01)

    with loop._persist("CP-1A"):
        loop._persistence_changed.wait_for = _short_wait  # type: ignore[method-assign]
        cpos._purge_after_stop(interrupt, lambda: purge(loop))
        loop.foreground_purge_done.set()
        assert loop.unpurged_modules == {"CP-1A"} and held_file.exists()
    loop._persistence_changed.wait_for = original_wait_for  # type: ignore[method-assign]
    loop._purge_late_revocation(board, interrupt, purge, known)
    assert not held_file.exists()
    assert loop.unpurged_modules == set() and loop.purged_modules == {"CP-1A"}


def test_failed_retry_purge_preserves_unpurged_modules_until_deletion_succeeds(
    tmp_path: Path,
) -> None:
    """F1: a failed retry purge must keep unpurged_modules intact until deletion succeeds."""
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    held = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    for path in (idle, held):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")
    modules = _modules_stub(tmp_path, frozenset({"CP-1A"}), {"CP-1", "CP-1A"})
    with pytest.raises(cpos._PersistenceDrainTimeout):
        cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not idle.exists() and held.exists()
    assert modules.purged_modules == {"CP-1"} and modules.unpurged_modules == {"CP-1A"}

    modules.stop_persistence = lambda: frozenset()
    error = KeyboardInterrupt("stop")
    with patch.object(cpos, "_purge_requests_modules", side_effect=OSError("disk busy")):
        cpos._purge_after_stop(
            error,
            lambda: cpos._purge_unpublished_on_revocation(  # type: ignore[arg-type]
                modules, {}, {}, ()
            ),
        )
    assert error.__notes__ == ["revocation purge failed: OSError"]
    assert modules.unpurged_modules == {"CP-1A"}
    assert "CP-1A" not in modules.purged_modules
    assert held.exists()

    cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not held.exists()
    assert modules.unpurged_modules == set()
    assert modules.purged_modules == {"CP-1", "CP-1A"}


def test_retry_purge_includes_prior_unpurged_even_when_no_longer_reported(
    tmp_path: Path,
) -> None:
    """F2: prior unpurged modules remain in scope even if no longer returned as affected."""
    live_idle = tmp_path / "live" / "modules" / "CP-1" / "out.md"
    live_held = tmp_path / "live" / "modules" / "CP-1A" / "out.md"
    req_idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    req_held = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    for path in (live_idle, live_held, req_idle, req_held):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")
    modules = _modules_stub(tmp_path, frozenset({"CP-1A"}), {"CP-1", "CP-1A"})
    with pytest.raises(cpos._PersistenceDrainTimeout):
        cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not live_idle.exists() and not req_idle.exists()
    assert live_held.exists() and req_held.exists()
    assert modules.purged_modules == {"CP-1"} and modules.unpurged_modules == {"CP-1A"}

    modules.stop_persistence = lambda: frozenset()
    modules.affected_modules_on_revocation = lambda: {"CP-1"}
    cpos._purge_unpublished_on_revocation(modules, {}, {}, ())  # type: ignore[arg-type]
    assert not live_held.exists() and not req_held.exists()
    assert modules.purged_modules == {"CP-1", "CP-1A"}
    assert modules.unpurged_modules == set()


def test_shared_retained_sha_kept_while_held_and_purged_after_drain(tmp_path: Path) -> None:
    """F3: shared retained SHA bytes survive while one module is held, then purge on drain."""
    shared_bytes = b"shared handoff bytes"
    shared_input = tmp_path / "inputs" / cpos._sha(shared_bytes)
    shared_input.parent.mkdir(parents=True)
    shared_input.write_bytes(shared_bytes)
    retained = {"CP-1": shared_bytes, "CP-1A": shared_bytes}
    modules = _modules_stub(tmp_path, frozenset({"CP-1A"}), {"CP-1", "CP-1A"})

    with pytest.raises(cpos._PersistenceDrainTimeout):
        cpos._purge_unpublished_on_revocation(modules, retained, {}, ())  # type: ignore[arg-type]
    assert modules.purged_modules == {"CP-1"} and modules.unpurged_modules == {"CP-1A"}
    assert shared_input.exists()

    modules.stop_persistence = lambda: frozenset()
    cpos._purge_unpublished_on_revocation(modules, retained, {}, ())  # type: ignore[arg-type]
    assert not shared_input.exists()
    assert modules.purged_modules == {"CP-1", "CP-1A"}
    assert modules.unpurged_modules == set()


def test_failed_first_purge_records_unpurged_held_for_late_retry(tmp_path: Path) -> None:
    """F1-R1: a failed Purge 1 still records unpurged_held so late drain triggers Purge 2."""
    idle = tmp_path / "requests" / "CP-1" / "fp" / "1.request.json"
    held = tmp_path / "requests" / "CP-1A" / "fp" / "1.request.json"
    for path in (idle, held):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"{}")
    loop = _loop_stub(tmp_path)
    loop.ordered = ("CP-1", "CP-1A")
    loop.producers = {"CP-1": set(), "CP-1A": {"CP-1"}}
    loop.failures = {"CP-1": cpos.SignalAuthorityRevoked("revoked")}
    board = cpos._Board(loop.ordered, {})
    known, interrupt = loop.reported_revocations(), KeyboardInterrupt("stop")

    def purge(mod: cpos._ModuleLoop) -> None:
        cpos._purge_unpublished_on_revocation(mod, {}, {}, ())

    original_wait_for = loop._persistence_changed.wait_for

    def _short_wait(pred: Callable[[], Any], _timeout: float | None = None) -> Any:
        return original_wait_for(pred, 0.01)

    with loop._persist("CP-1A"):
        loop._persistence_changed.wait_for = _short_wait  # type: ignore[method-assign]
        with patch.object(cpos, "_purge_requests_modules", side_effect=OSError("disk busy")):
            cpos._purge_after_stop(interrupt, lambda: purge(loop))
        loop.foreground_purge_done.set()
        assert loop.unpurged_modules == {"CP-1A"}
        assert "CP-1" not in loop.purged_modules
        assert "CP-1A" not in loop.purged_modules
        assert interrupt.__notes__ == ["revocation purge failed: OSError"]
    loop._persistence_changed.wait_for = original_wait_for  # type: ignore[method-assign]
    assert loop.reported_revocations() - known == set()
    loop._purge_late_revocation(board, interrupt, purge, known)
    assert not idle.exists() and not held.exists()
    assert loop.purged_modules == {"CP-1", "CP-1A"}
    assert loop.unpurged_modules == set()


def test_persist_cleans_writer_tracking_when_body_raises() -> None:
    """_persist must clear _writers_by_module and _active_writers if the body raises."""
    loop = _loop_stub()
    with pytest.raises(RuntimeError, match="boom"), loop._persist("CP-1A"):
        assert loop._active_writers == 1
        assert loop._writers_by_module == {"CP-1A": 1}
        raise RuntimeError("boom")
    assert loop._writers_by_module == {}
    assert loop._active_writers == 0
