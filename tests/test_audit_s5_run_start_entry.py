"""E-ST-07: `python -m deploy_workflow.run_start` starts the service, exits with main()."""

import os
import re
import selectors
import signal
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import IO

import pytest

_MODULE = [sys.executable, "-m", "deploy_workflow.run_start"]


def _env() -> dict[str, str]:
    env = dict(os.environ)
    src = str(Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
    return env


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        (["--port", "70000"], "--port must be from 0 to 65535"),
        (["--max-running", "0"], "at least 1"),
        (["--max-per-day", "0"], "at least 1"),
        (["--host", "10.1.2.3"], "Use the authenticated application for office access."),
        (["--host", "0.0.0.0"], "--host: pass this machine's own address, not 0.0.0.0"),
    ],
)
def test_documented_refusals_exit_2(tmp_path: Path, extra: list[str], message: str) -> None:
    done = subprocess.run(
        [*_MODULE, "--root", str(tmp_path / "r"), *extra],
        capture_output=True,
        text=True,
        env=_env(),
        timeout=120,
        check=False,
    )
    assert done.returncode == 2, done.stderr
    assert message in done.stderr
    assert done.stderr.strip()


def _read_line(stream: IO[str], seconds: float = 60) -> str:
    """One line from the child's stderr within `seconds`; a hung child fails, not hangs."""
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        if not selector.select(timeout=seconds):
            raise AssertionError(f"no line from the service within {seconds} s")
    return stream.readline()


def _start(root: Path) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [*_MODULE, "--root", str(root), "--port", "0"],
        stderr=subprocess.PIPE,
        text=True,
        env=_env(),
    )


def _stop(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=60)
    if proc.stderr:
        proc.stderr.close()


def test_starts_prints_serving_and_stops_cleanly() -> None:
    with tempfile.TemporaryDirectory() as folder:
        proc = _start(Path(folder) / "r")
        try:
            assert proc.stderr is not None
            line = _read_line(proc.stderr)
            assert re.fullmatch(r"serving http://127\.0\.0\.1:\d+/\n", line), line
            proc.send_signal(signal.SIGINT)
            assert proc.wait(timeout=60) == 0
        finally:
            _stop(proc)


def test_sigint_the_moment_the_line_is_read_exits_0_without_traceback() -> None:
    """A stop sent as soon as the serving line is out must not leave a traceback (10 tries)."""
    with tempfile.TemporaryDirectory() as folder:
        for attempt in range(10):
            proc = _start(Path(folder) / f"r{attempt}")
            try:
                assert proc.stderr is not None
                _read_line(proc.stderr)
                proc.send_signal(signal.SIGINT)
                code = proc.wait(timeout=60)
                rest = proc.stderr.read()
            finally:
                _stop(proc)
            assert "Traceback" not in rest, (attempt, rest)
            assert code == 0, (attempt, code, rest)
