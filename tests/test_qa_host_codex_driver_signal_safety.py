"""Simulated signals at the concurrent driver's cleanup and wait boundaries."""

import inspect
import signal
import sys
from concurrent.futures import Future
from threading import Condition, Event, current_thread, main_thread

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


@pytest.mark.parametrize("waiting_for_start", [False, True], ids=["future-done", "started-wait"])
def test_signal_during_condition_entry_defers_until_lock_is_released(
    case, batch, monkeypatch, codex_children, waiting_for_start
):
    drive, first, second = batch
    enter_condition = Condition.__enter__
    stop_batch = driver.Driver._stop_batch
    previous_trace = sys.gettrace()
    previous_int = signal.getsignal(signal.SIGINT)
    previous_term = signal.getsignal(signal.SIGTERM)
    install_handler = signal.signal
    target = Event.wait.__code__ if waiting_for_start else Future.done.__code__
    conditions = []
    handler_returned = []
    cleanup_gates = []
    leaked = []

    def interrupt_after_acquire(condition):
        if (
            conditions
            or current_thread() is not main_thread()
            or sys._getframe(1).f_code is not target
        ):
            return enter_condition(condition)
        if waiting_for_start and sys._getframe(2).f_code is not driver.Driver.answer_batch.__code__:
            return enter_condition(condition)  # Skip Thread.start's internal Event.wait.
        wait_until(lambda: both_started(case, codex_children), "both Codex children did not start")
        result = enter_condition(condition)
        conditions.append(condition)
        assert condition._is_owned()
        handler = signal.getsignal(signal.SIGTERM)
        assert callable(handler) and handler is not previous_term
        handler(signal.SIGTERM, None)
        handler_returned.append(True)
        return result

    def observe_cleanup(state, futures):
        cleanup_gates.append(state._interrupted)
        for condition in conditions:
            if condition._is_owned():
                leaked.append(condition)
                # Let the pre-fix driver reap its children before reporting the leaked lock.
                condition.release()
        stop_batch(state, futures)

    monkeypatch.setattr(Condition, "__enter__", interrupt_after_acquire)
    monkeypatch.setattr(driver.Driver, "_stop_batch", observe_cleanup)
    try:
        code = drive(overlap=UNRELEASED)
        assert signal.getsignal(signal.SIGINT) == previous_int
        assert signal.getsignal(signal.SIGTERM) == previous_term
    finally:
        sys.settrace(previous_trace)
        install_handler(signal.SIGINT, previous_int)
        install_handler(signal.SIGTERM, previous_term)

    assert len(conditions) == 1
    assert handler_returned == [True]
    assert leaked == []
    assert cleanup_gates == [True]
    assert code == 130
    assert set(codex_children) == {FIRST, SECOND}
    assert all(child.returncode is not None for child in codex_children.values())
    assert not first.exists() and not second.exists()


def test_restored_sigint_handler_can_interrupt_sigterm_restore(tmp_path, monkeypatch):
    state = driver.Driver(driver.CodexRoute("m", "high", "default", 5.0), tmp_path, set())
    previous_trace = sys.gettrace()
    previous_int = signal.getsignal(signal.SIGINT)
    previous_term = signal.getsignal(signal.SIGTERM)
    install_handler = signal.signal
    restores = []
    interrupted = False

    def interrupt_term_restore(signum, handler):
        if signum == signal.SIGINT and handler is signal.default_int_handler:
            restores.append(signum)
        elif signum == signal.SIGTERM and handler == signal.SIG_DFL:
            restores.append(signum)
            if restores == [signal.SIGINT, signal.SIGTERM]:
                current = signal.getsignal(signal.SIGINT)
                assert current is signal.default_int_handler
                current(signal.SIGINT, None)
        return install_handler(signum, handler)

    try:
        install_handler(signal.SIGINT, signal.default_int_handler)
        install_handler(signal.SIGTERM, signal.SIG_DFL)
        monkeypatch.setattr(signal, "signal", interrupt_term_restore)
        try:
            with driver._driver_signals(state):
                pass
        except KeyboardInterrupt:
            interrupted = True
        assert restores == [signal.SIGINT, signal.SIGTERM, signal.SIGTERM]
        assert interrupted
        assert signal.getsignal(signal.SIGINT) is signal.default_int_handler
        assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL
    finally:
        sys.settrace(previous_trace)
        install_handler(signal.SIGINT, previous_int)
        install_handler(signal.SIGTERM, previous_term)
