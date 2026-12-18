"""A timed-out Codex call must not leave its descendants running (ORCHESTRATION-Q-016)."""

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from threading import Event

import pytest

from tools import host_codex_driver as d

_MARK = "sweep_q016_marker"
_SCRIPT = f"""
import json, subprocess, sys, time
sys.stdin.read()
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 1,
    "output_tokens": 1, "cached_input_tokens": 0}}}}), flush=True)
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(3)  # {_MARK}"])
time.sleep(30)
"""


def _alive() -> bool:
    found = subprocess.run(["pgrep", "-f", _MARK], capture_output=True, text=True, check=False)
    return bool(found.stdout.strip())


def test_timeout_kills_the_grandchild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = tmp_path / "fake.py"
    script.write_text(_SCRIPT)
    monkeypatch.setattr(
        d, "_codex_argv", lambda route, bundle, answer, log_dir=None: [sys.executable, str(script)]
    )
    logs = tmp_path / "logs"
    logs.mkdir()
    answer_dir = tmp_path / "run" / "requests" / "CP-1" / ("a" * 64)
    answer_dir.mkdir(parents=True)
    request = d.Request("CP-1", 1, answer_dir.resolve() / "1.response.md", [], [], {})
    driver = d.Driver(d.CodexRoute("m", "medium", "default", 1), logs.resolve(), set())
    try:
        with pytest.raises(Exception):  # noqa: B017 - any failure; the timeout type is not the point
            driver.call(request, retry=False, started=Event())
        time.sleep(0.3)
        assert not _alive()
    finally:
        subprocess.run(["pkill", "-f", _MARK], check=False)


def test_a_refused_group_kill_still_kills_the_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pidfile = tmp_path / "pid"
    script = tmp_path / "fake2.py"
    script.write_text(
        "import os, sys, time\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "sys.stdin.read()\ntime.sleep(30)\n"
    )
    monkeypatch.setattr(
        d, "_codex_argv", lambda route, bundle, answer, log_dir=None: [sys.executable, str(script)]
    )

    def refuse(pid: int, sig: int) -> None:
        raise PermissionError("group not signalable")

    monkeypatch.setattr(d.os, "killpg", refuse)
    logs = tmp_path / "logs"
    logs.mkdir()
    answer_dir = tmp_path / "run" / "requests" / "CP-1" / ("a" * 64)
    answer_dir.mkdir(parents=True)
    request = d.Request("CP-1", 1, answer_dir.resolve() / "1.response.md", [], [], {})
    driver = d.Driver(d.CodexRoute("m", "medium", "default", 1), logs.resolve(), set())
    try:
        with pytest.raises(Exception, match="(?i)timed out|timeout|expired"):
            driver.call(request, retry=False, started=Event())
        pid = int(pidfile.read_text())
        time.sleep(0.3)
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)  # reaped and gone: child.kill() ran despite the refused group kill
    finally:
        if pidfile.exists():
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pidfile.read_text()), signal.SIGKILL)
