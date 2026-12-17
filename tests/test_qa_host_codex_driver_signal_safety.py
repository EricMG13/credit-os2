"""Simulated signals at the concurrent driver's cleanup and wait boundaries."""

import inspect
import signal
import sys

import pytest
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver_blocks import launcher as driver_launcher
from test_qa_host_codex_driver_parallel import FIRST, SECOND, both_started, wait_until
from test_qa_host_codex_driver_parallel import batch as parallel_batch
from test_qa_host_codex_driver_parallel import codex_children as parallel_children

from tools import host_codex_driver as driver

case, launcher, batch, codex_children = (
    driver_case,
    driver_launcher,
    parallel_batch,
    parallel_children,
)
UNRELEASED = {FIRST: "unreleased", SECOND: "unreleased"}


def test_later_signals_cannot_skip_cleanup(case, batch, monkeypatch, codex_children):
    drive, first, second = batch
    lines, start = inspect.getsourcelines(driver.Driver.answer_batch)
    continue_lines = {
        number for number, line in enumerate(lines, start) if line.strip() == "continue"
    }
    assert continue_lines
    signals = []
    stops = []
    wait_batch = driver._wait_batch
    stop_batch = driver.Driver._stop_batch
    previous_trace = sys.gettrace()

    def signal_driver(where):
        signals.append(where)
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler)
        handler(signal.SIGINT, None)

    def trace_retry(frame, event, arg):
        if event == "line" and frame.f_lineno in continue_lines:
            signal_driver("retry continue")
        return trace_retry

    def interrupt_first_wait(futures):
        if signals:
            return wait_batch(futures)
        wait_until(lambda: both_started(case, codex_children), "both Codex children did not start")
        caller = sys._getframe(1)
        assert caller.f_code is driver.Driver.answer_batch.__code__
        caller.f_trace = trace_retry
        sys.settrace(lambda *args: None)
        signal_driver("batch wait")
        pytest.fail("the first signal returned without interrupting the driver")

    def observe_stop(state, futures):
        if not stops:
            stops.append("entered")
            signal_driver("cleanup entry")
        stop_batch(state, futures)
        stops.append("completed")

    monkeypatch.setattr(driver, "_wait_batch", interrupt_first_wait)
    monkeypatch.setattr(driver.Driver, "_stop_batch", observe_stop)
    try:
        code = drive(overlap=UNRELEASED)
    finally:
        sys.settrace(previous_trace)

    assert code == 130
    assert stops == ["entered", "completed"]
    assert signals == ["batch wait", "cleanup entry"]
    assert all(child.returncode is not None for child in codex_children.values())
    assert not first.exists() and not second.exists()


def test_signal_while_main_thread_holds_a_future_lock_leaves_none_held(
    case, batch, monkeypatch, codex_children
):
    drive, first, second = batch
    batch_futures = []
    fired = []
    leaked = []
    line_events = 0
    wait_batch = driver._wait_batch
    stop_batch = driver.Driver._stop_batch

    def trace_lock(frame, event, arg):
        nonlocal line_events
        if event == "line" and not fired:
            line_events += 1
            owned = any(future._condition._is_owned() for future in batch_futures)
            if owned or line_events >= 2_000:
                fired.append(owned)
                handler = signal.getsignal(signal.SIGTERM)
                assert callable(handler)
                handler(signal.SIGTERM, frame)
        return trace_lock

    def interrupt_first_wait(futures):
        if batch_futures:
            return wait_batch(futures)
        batch_futures.extend(futures)
        wait_until(lambda: both_started(case, codex_children), "both Codex children did not start")
        previous_trace = sys.gettrace()
        try:
            sys.settrace(trace_lock)
            return wait_batch(futures)
        finally:
            sys.settrace(previous_trace)

    def observe_stop(state, futures):
        for future in futures:
            while future._condition._is_owned():
                leaked.append(future)
                # Release a leaked lock so the failing regression can still drain its workers.
                future._condition.release()
        stop_batch(state, futures)

    monkeypatch.setattr(driver, "_wait_batch", interrupt_first_wait)
    monkeypatch.setattr(driver.Driver, "_stop_batch", observe_stop)
    code = drive(overlap=UNRELEASED)

    assert fired
    assert leaked == []
    assert code == 130
    assert all(child.returncode is not None for child in codex_children.values())
    assert not first.exists() and not second.exists()


def test_signal_during_handler_restore_still_restores_both(tmp_path, monkeypatch):
    state = driver.Driver(driver.CodexRoute("m", "high", "default", 5.0), tmp_path, set())
    previous_int = signal.getsignal(signal.SIGINT)
    previous_term = signal.getsignal(signal.SIGTERM)
    install_handler = signal.signal
    fired = []

    def interrupt_term_restore(signum, handler):
        if signum == signal.SIGTERM and handler == previous_term and not fired:
            fired.append(signum)
            current = signal.getsignal(signum)
            assert callable(current)
            current(signum, None)
        return install_handler(signum, handler)

    monkeypatch.setattr(signal, "signal", interrupt_term_restore)
    try:
        with pytest.raises(KeyboardInterrupt):
            with driver._driver_signals(state):
                pass
        assert fired == [signal.SIGTERM]
        assert signal.getsignal(signal.SIGINT) == previous_int
        assert signal.getsignal(signal.SIGTERM) == previous_term
        assert state._interrupted
    finally:
        install_handler(signal.SIGTERM, previous_term)
        install_handler(signal.SIGINT, previous_int)
