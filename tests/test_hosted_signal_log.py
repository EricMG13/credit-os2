"""The live Signal loop writes timestamped diagnostics to the deployed root."""

import logging
import re
import threading

from react_frontend import signal_host


def test_hosted_loop_logs_background_messages_and_detaches_after_stop(tmp_path, monkeypatch):
    host = signal_host.SignalHost(tmp_path, environ={})
    package = logging.getLogger("deploy_workflow.signal.service")
    wrote = threading.Event()

    def pass_once(stop, tick):
        package.info("test feed pass")
        package.warning("test feed refused")
        wrote.set()

    monkeypatch.setattr(host.loop, "run_until", pass_once)
    with signal_host.running(host):
        assert wrote.wait(2)
    path = tmp_path / "_engine" / "logs" / "signal.log"
    recorded = path.read_text(encoding="utf-8")
    assert re.search(r"^\d{4}-\d{2}-\d{2} .* INFO .* test feed pass$", recorded, re.MULTILINE)
    assert "WARNING deploy_workflow.signal.service test feed refused" in recorded
    package.warning("after shutdown")
    assert path.read_text(encoding="utf-8") == recorded


def test_no_signal_log_without_a_host(tmp_path):
    with signal_host.running(None):
        pass
    assert list(tmp_path.iterdir()) == []
