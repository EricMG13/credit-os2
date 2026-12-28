"""Offline regressions for the combined parallel host driver's first review."""

import signal
from concurrent.futures import wait
from threading import Event

import pytest
from test_qa_host_codex_driver import case as driver_case
from test_qa_host_codex_driver_blocks import launcher as driver_launcher
from test_qa_host_codex_driver_blocks import readiness, request_block, waiting_step

from tools import host_codex_driver as driver

case = driver_case
launcher = driver_launcher


def test_no_answer_after_second_interrupt_at_stop_batch_entry(case, launcher, monkeypatch, capsys):
    module = "CP-1"
    block, answer = request_block(case.run, module)
    prefix = readiness(case.run, (module,))
    release = Event()
    futures = []
    cleanup_gate_states = []
    previous_handler = signal.getsignal(signal.SIGINT)
    stop_batch = driver.Driver._stop_batch
    wait_batch = driver._wait_batch

    def ctrl_c():
        handler = signal.getsignal(signal.SIGINT)
        if callable(handler) and handler != previous_handler:
            handler(signal.SIGINT, None)
        raise KeyboardInterrupt

    def finish_answer(self, request, limit, started, *, batch):
        started.set()
        assert release.wait(5), "the test did not release the pending answer"
        with self._lock:
            self._check_interrupted()
            request.answer.write_bytes(b"# Completed after interrupt\n")

    def first_interrupt(batch_futures):
        if not futures:
            futures.extend(batch_futures)
            ctrl_c()
        wait_batch(batch_futures)

    def interrupt_at_cleanup_entry(self, batch_futures):
        cleanup_gate_states.append(self._interrupted)
        if len(cleanup_gate_states) == 1:
            release.set()
            ctrl_c()
        stop_batch(self, batch_futures)

    monkeypatch.setattr(driver.Driver, "answer", finish_answer)
    monkeypatch.setattr(driver.Driver, "_stop_batch", interrupt_at_cleanup_entry)
    monkeypatch.setattr(driver, "_wait_batch", first_interrupt)
    try:
        code = launcher(waiting_step(prefix, block))
    finally:
        release.set()
        assert not wait(futures, timeout=5).not_done, "the answer worker did not finish"

    assert not answer.exists()
    assert cleanup_gate_states == [True, True]
    (worker,) = futures
    with pytest.raises(RuntimeError, match="Codex call interrupted"):
        worker.result(timeout=0)
    assert code == 130
    assert "host Codex driver: interrupted" in capsys.readouterr().err


def test_rejects_nonblank_output_between_request_blocks(tmp_path):
    directory = tmp_path.resolve()
    first, _ = request_block(directory, "CP-0")
    second, _ = request_block(directory, "CP-1")
    prefix = readiness(directory, ("CP-0", "CP-1"))
    _, output = waiting_step(prefix, first, "Unexpected launcher output", second)

    with pytest.raises(ValueError, match="unexpected launcher output between request blocks"):
        driver._requests(output.splitlines(), directory)
