"""E-ST-07: `python -m deploy_workflow.run_start` starts the service, exits with main()."""

import os
import re
import signal
import subprocess
import sys
from pathlib import Path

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
        (["--host", "10.1.2.3"], ""),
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


def test_starts_prints_serving_and_stops_cleanly(tmp_path: Path) -> None:
    root = tmp_path / "r"
    proc = subprocess.Popen(
        [*_MODULE, "--root", str(root), "--port", "0"],
        stderr=subprocess.PIPE,
        text=True,
        env=_env(),
    )
    try:
        assert proc.stderr is not None
        line = proc.stderr.readline()
        assert re.fullmatch(r"serving http://127\.0\.0\.1:\d+/\n", line), line
        proc.send_signal(signal.SIGINT)
        assert proc.wait(timeout=60) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if proc.stderr:
            proc.stderr.close()
