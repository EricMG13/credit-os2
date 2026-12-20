"""Tests for per-session mutual-exclusion locks and reference-counted cleanup."""

from __future__ import annotations

import threading
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest

from deploy_workflow.iq import session_locks
from deploy_workflow.iq.session_locks import SessionLocks

_TIMEOUT = 5.0
_OVERLAP_WAIT = 0.05


class _StrSubclass(str):
    pass


def _start(fn: Callable[[], None], errors: list[Exception]) -> threading.Thread:
    def run() -> None:
        try:
            fn()
        except Exception as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def _join(*threads: threading.Thread | None) -> None:
    for thread in threads:
        if thread is not None:
            thread.join(_TIMEOUT)
            assert not thread.is_alive()


def _wait_for_count(locks: SessionLocks, session_id: str, expected: int) -> None:
    tick = threading.Event()
    for _ in range(200):
        with locks._guard:
            entry = locks._entries.get(session_id)
            if entry is not None and entry.count == expected:
                return
        tick.wait(0.005)
    raise AssertionError(f"timed out waiting for count={expected} on {session_id}")


def test_same_session_serializes_and_distinct_sessions_overlap() -> None:
    locks = SessionLocks()
    session_a, session_b = "a" * 32, "b" * 32
    entered_1, release_1, entered_2 = threading.Event(), threading.Event(), threading.Event()
    events: list[str] = []
    errors: list[Exception] = []

    def holder_1() -> None:
        with locks.hold(session_a):
            events.append("enter-1")
            entered_1.set()
            assert release_1.wait(_TIMEOUT)
            events.append("exit-1")

    def holder_2() -> None:
        with locks.hold(session_a):
            events.append("enter-2")
            entered_2.set()
            events.append("exit-2")

    t1 = _start(holder_1, errors)
    t2: threading.Thread | None = None
    try:
        assert entered_1.wait(_TIMEOUT)
        t2 = _start(holder_2, errors)
        _wait_for_count(locks, session_a, 2)
        assert not entered_2.wait(_OVERLAP_WAIT)
    finally:
        release_1.set()
    _join(t1, t2)
    assert errors == [] and entered_2.is_set()
    assert events == ["enter-1", "exit-1", "enter-2", "exit-2"]
    assert locks._entries == {}

    barrier = threading.Barrier(2, timeout=_TIMEOUT)
    overlap_errors: list[Exception] = []

    def worker(session_id: str) -> None:
        with locks.hold(session_id):
            barrier.wait()

    ta = _start(lambda: worker(session_a), overlap_errors)
    tb = _start(lambda: worker(session_b), overlap_errors)
    _join(ta, tb)
    assert overlap_errors == [] and locks._entries == {}


def _assert_concurrent_waiter_cleanup(locks: SessionLocks, session_id: str) -> None:
    entered_1, release_1 = threading.Event(), threading.Event()
    entered_2, release_2 = threading.Event(), threading.Event()
    errors_1: list[Exception] = []
    errors_2: list[Exception] = []
    seen_by_2: list[object] = []

    def first() -> None:
        with locks.hold(session_id):
            entered_1.set()
            assert release_1.wait(_TIMEOUT)
            raise RuntimeError("holder failure")

    def second() -> None:
        with locks.hold(session_id):
            seen_by_2.append(locks._entries.get(session_id))
            entered_2.set()
            assert release_2.wait(_TIMEOUT)

    t1 = _start(first, errors_1)
    t2: threading.Thread | None = None
    try:
        assert entered_1.wait(_TIMEOUT)
        t2 = _start(second, errors_2)
        _wait_for_count(locks, session_id, 2)
        shared_entry = locks._entries[session_id]
        assert shared_entry.count == 2
    finally:
        release_1.set()
    try:
        assert entered_2.wait(_TIMEOUT)
        _join(t1)
        _wait_for_count(locks, session_id, 1)
        with locks._guard:
            current_entry = locks._entries.get(session_id)
            current_count = shared_entry.count
        assert seen_by_2 == [shared_entry] and current_entry is shared_entry
        assert current_count == 1
    finally:
        release_2.set()
    _join(t1, t2)
    assert len(errors_1) == 1 and isinstance(errors_1[0], RuntimeError)
    assert str(errors_1[0]) == "holder failure" and errors_2 == []
    assert shared_entry.count == 0 and locks._entries == {}


def test_refcount_cleans_up_idle_locks(monkeypatch: pytest.MonkeyPatch) -> None:
    locks = SessionLocks()
    session_id = "c" * 32

    with pytest.raises(RuntimeError, match="boom"):
        with locks.hold(session_id):
            assert locks._entries[session_id].count == 1
            raise RuntimeError("boom")
    assert locks._entries == {}

    _assert_concurrent_waiter_cleanup(locks, session_id)

    for idx in range(100):
        sid = f"{idx:032x}"
        if idx % 2 == 0:
            with locks.hold(sid):
                assert locks._entries[sid].count == 1
        else:
            with pytest.raises(ValueError, match="expected"):
                with locks.hold(sid):
                    assert locks._entries[sid].count == 1
                    raise ValueError("expected")
    assert locks._entries == {}

    class _FailingLock:
        def acquire(self) -> bool:
            raise RuntimeError("acquire failed")

        def release(self) -> None:
            raise AssertionError("release must not be called when acquire fails")

    monkeypatch.setattr(session_locks, "threading", SimpleNamespace(Lock=_FailingLock))
    with pytest.raises(RuntimeError, match="acquire failed"):
        with locks.hold(session_id):
            pass
    assert locks._entries == {}


def test_invalid_session_id_is_refused() -> None:
    locks = SessionLocks()
    valid = "0" * 32
    invalid_values: tuple[Any, ...] = (
        "",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        "../" + "a" * 29,
        "a" * 31 + "/",
        "a" * 31 + "\\",
        "a" * 32 + "\n",
        "a" * 31 + "\x00",
        None,
        123,
        b"a" * 32,
        _StrSubclass(valid),
    )

    for bad in invalid_values:
        with pytest.raises(ValueError):
            locks.hold(bad)
        assert locks._entries == {}
        with pytest.raises(ValueError):
            with locks.hold(bad):
                pass
        assert locks._entries == {}

    with locks.hold(valid):
        existing = locks._entries[valid]
        for bad in invalid_values:
            with pytest.raises(ValueError):
                locks.hold(bad)
        assert list(locks._entries) == [valid]
        assert locks._entries[valid] is existing and existing.count == 1
    assert locks._entries == {}
