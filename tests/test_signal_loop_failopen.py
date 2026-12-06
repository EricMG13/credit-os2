"""D: a failing `on_pass` is logged and the signal loop survives; the answer path reports the commit."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pytest
from signal_ai_fakes import off_setup

from deploy_workflow.signal.service import Loop
from react_frontend import signal_host


def test_on_pass_failure_is_logged_and_the_loop_keeps_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    loop = Loop(tmp_path, ai=off_setup(tmp_path))
    passes: list[int] = []
    third = threading.Event()
    monkeypatch.setattr(loop, "run_once", lambda now: None)

    def on_pass() -> None:
        passes.append(1)
        if len(passes) >= 3:
            third.set()
        if len(passes) == 1:
            raise AttributeError("projection bug")

    loop.on_pass = on_pass
    stop = threading.Event()
    thread = threading.Thread(target=loop.run_until, args=(stop, 0.01), daemon=True)
    with caplog.at_level(logging.ERROR):
        thread.start()
        survived = third.wait(20)
        alive = thread.is_alive()
        stop.set()
        thread.join(20)
    assert survived and alive
    assert any(r.exc_info and "projection bug" in str(r.exc_info[1]) for r in caplog.records)


def test_answer_path_projection_failure_is_logged_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    host = signal_host.SignalHost(tmp_path, environ={})

    def boom(library: object) -> int:
        raise AttributeError("publish bug")

    monkeypatch.setattr(host.publisher, "publish_from_store", boom)
    with caplog.at_level(logging.ERROR):
        assert host.publish_projection() is None
    assert any(r.exc_info for r in caplog.records)
