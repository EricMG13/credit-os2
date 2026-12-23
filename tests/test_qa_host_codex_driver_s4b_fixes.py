"""Causal regressions for the concurrent driver at 4cf202a74."""

import io
import os
import subprocess
import sys
from concurrent.futures import wait
from threading import Event, Lock, current_thread, main_thread

import pytest
from test_qa_host_codex_driver import jsonl

from tools import host_codex_driver as driver


@pytest.fixture
def pending(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    folder = tmp_path.resolve() / "run" / "requests" / "CP-1" / ("0" * 64)
    folder.mkdir(parents=True)
    request = driver.Request("CP-1", 1, folder / "1.response.md", [], [], {})
    return driver.Driver(driver.CodexRoute("m", "high", "default", 5.0), logs, set()), request


def drain(futures):
    _, pending = wait(futures, timeout=5)
    assert not pending


def test_interrupt_drains_through_wait_batch_before_shutdown(pending, monkeypatch):
    d, _ = pending
    operations = []
    pool = driver.ThreadPoolExecutor

    class ObservedPool(pool):
        def shutdown(self, wait=True, *, cancel_futures=False):
            operations.append(("shutdown", wait))
            super().shutdown(wait=wait, cancel_futures=cancel_futures)

    def interrupt_first_wait(futures):
        operations.append("wait")
        if len(operations) == 1:
            raise KeyboardInterrupt
        drain(futures)

    monkeypatch.setattr(driver, "ThreadPoolExecutor", ObservedPool)
    monkeypatch.setattr(driver, "_wait_batch", interrupt_first_wait)

    with pytest.raises(KeyboardInterrupt):
        d.answer_batch([], 3, 1)

    assert operations == ["wait", "wait", ("shutdown", False)]


def test_interrupt_during_submit_cannot_start_an_untracked_call(pending, monkeypatch):
    d, request = pending
    called = Event()
    pool = driver.ThreadPoolExecutor
    submitted = []

    class InterruptedSubmission(pool):
        def submit(self, fn, /, *args, **kwargs):
            submitted.append(super().submit(fn, *args, **kwargs))
            raise KeyboardInterrupt

    def fake_answer(*args, **kwargs):
        called.set()

    monkeypatch.setattr(driver, "ThreadPoolExecutor", InterruptedSubmission)
    monkeypatch.setattr(d, "answer", fake_answer)

    with pytest.raises(KeyboardInterrupt):
        d.answer_batch([request], 3, 1)

    (future,) = submitted
    future.result(timeout=5)
    assert not called.is_set()


def test_stdin_failure_kills_child_before_context_reaps_it(pending, monkeypatch):
    d, request = pending
    operations = []

    class FailingStdin(io.BytesIO):
        def write(self, data):
            raise OSError("stdin write failed")

    class Child:
        returncode = None
        stdin = FailingStdin()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            operations.append("reap")

        def communicate(self, prompt, *, timeout):
            self.stdin.write(prompt)

        def kill(self):
            operations.append("kill")

    monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: Child())

    with pytest.raises(OSError, match="stdin write failed"):
        d.call(request, retry=False, started=Event())

    assert operations == ["kill", "reap"]
    (row,) = jsonl(d.logs / "driver-log.jsonl")
    assert row["error"] == "OSError: stdin write failed"
    assert not request.answer.exists()


@pytest.mark.parametrize("during_kill", [False, True])
def test_second_interrupt_during_stop_still_stops_and_drains(pending, monkeypatch, during_kill):
    d, request = pending
    release = Event()
    worker_finished = Event()
    stop_attempts = []
    wait_attempts = []

    class Child:
        returncode = None

        def kill(self):
            if during_kill and len(stop_attempts) == 1:
                raise KeyboardInterrupt
            release.set()

    stop_children = d._interrupt

    def interrupt_stop_once():
        stop_attempts.append(d._interrupted)
        if not during_kill and len(stop_attempts) == 1:
            raise KeyboardInterrupt
        stop_children()

    def fake_answer(request, limit, started, *, batch):
        started.set()
        try:
            assert release.wait(5)
            with d._lock:
                d._check_interrupted()
                request.answer.write_bytes(b"answer placed")
        finally:
            worker_finished.set()

    def interrupt_first_wait(futures):
        wait_attempts.append(True)
        if len(wait_attempts) == 1:
            raise KeyboardInterrupt
        drain(futures)

    d._children.add(Child())
    monkeypatch.setattr(d, "answer", fake_answer)
    monkeypatch.setattr(d, "_interrupt", interrupt_stop_once)
    monkeypatch.setattr(driver, "_wait_batch", interrupt_first_wait)
    try:
        with pytest.raises(KeyboardInterrupt):
            d.answer_batch([request], 3, 1)
        assert stop_attempts == [True, True]
        assert len(wait_attempts) == 2
        assert worker_finished.is_set()
        assert not request.answer.exists()
    finally:
        release.set()
        assert worker_finished.wait(5)


def test_interrupt_cannot_signal_pid_between_reap_and_returncode(pending, monkeypatch):
    d, request = pending
    reaped = Event()
    release_reap = Event()
    lock = Lock()
    signalled = []
    popen = subprocess.Popen

    class ObservedLock:
        def __enter__(self):
            if lock.acquire(blocking=False):
                return
            if current_thread() is main_thread() and reaped.is_set():
                release_reap.set()
            assert lock.acquire(timeout=5)

        def __exit__(self, *exc):
            lock.release()

    class Child(popen):
        def __init__(self, argv, **kwargs):
            super().__init__(
                [sys.executable, "-c", "import sys; sys.stdin.buffer.read()"], **kwargs
            )

        def _handle_exitstatus(self, status):
            # Both communicate and poll reach this after waitpid, before setting returncode.
            reaped.set()
            assert release_reap.wait(5)
            super()._handle_exitstatus(status)

    def record_signal(pid, sig):
        signalled.append(pid)
        release_reap.set()

    def interrupt_in_reap_window(futures):
        if release_reap.is_set():
            drain(futures)
            return
        assert reaped.wait(5)
        raise KeyboardInterrupt

    d._lock = ObservedLock()
    monkeypatch.setattr(subprocess, "Popen", Child)
    monkeypatch.setattr(os, "kill", record_signal)
    monkeypatch.setattr(driver, "_wait_batch", interrupt_in_reap_window)

    try:
        with pytest.raises(KeyboardInterrupt):
            d.answer_batch([request], 3, 1)
    finally:
        release_reap.set()

    assert reaped.is_set()
    assert signalled == []


def test_interrupted_before_start_is_logged_as_not_called(pending):
    d, request = pending
    d._interrupted = True

    with pytest.raises(RuntimeError, match="interrupted"):
        d.call(request, retry=False, started=Event())

    (row,) = jsonl(d.logs / "driver-log.jsonl")
    assert row["error"]
    assert row["started_at_seconds"] is None
    assert row["observed_route_source"] == "unknown: codex not called"
    assert row["events_file"] is None
    assert not list(d.logs.glob("CP-1-1*.events.jsonl"))
    assert not list(d.logs.glob("CP-1-1*.stderr.log"))
    assert not request.answer.exists()


def test_unlisted_error_has_type_and_message_in_log_and_stderr(pending, monkeypatch, capsys):
    d, request = pending

    def broken_bundle(*args, **kwargs):
        raise LookupError("bundle index missing")

    monkeypatch.setattr(driver, "_build_bundle", broken_bundle)

    assert d.answer_batch([request], 3, 1) is True
    (row,) = jsonl(d.logs / "driver-log.jsonl")
    assert row["error"] == "LookupError: bundle index missing"
    assert capsys.readouterr().err == "host Codex driver: CP-1: LookupError: bundle index missing\n"


def test_direct_call_at_batch_cap_starts_no_codex(pending, monkeypatch):
    d, request = pending
    calls = []

    def fake_codex(*args):
        calls.append(True)
        return b"answer"

    monkeypatch.setattr(driver, "call_codex", fake_codex)
    assert d.answer_batch([request], 1, 1) is False

    with pytest.raises(ValueError, match=r"^max calls \(1\) reached$"):
        d.call(request, retry=False, started=None)

    assert calls == [True]
    assert d.calls == 1
