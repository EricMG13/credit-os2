"""``tools/fast_tests.sh`` runs every shard of the fast tests, or the one the caller names."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Stands in for uv: records which shard it was asked to run and whether it started with SIGINT
# ignored, and fails the one named in FAIL. With HANG set it records its pid and stays up.
FAKE_UV = """#!/bin/sh
[ "$1" = sync ] && exit 0
echo "$PYTEST_SHARD_INDEX/$PYTEST_SHARD_TOTAL" >> "$SEEN"
"$PYTHON" -c 'import signal; print(signal.getsignal(signal.SIGINT) == signal.SIG_IGN)' >> "$IGNORED"
if [ -n "$HANG" ]; then
  echo $$ >> "$PIDS"
  exec sleep 30
fi
[ "$PYTEST_SHARD_INDEX" != "$FAIL" ] || exit 5
"""


def prepare(tmp_path, extra_env):
    repo = tmp_path / "repo"
    (repo / "tools").mkdir(parents=True)
    (repo / "tests").mkdir()
    shutil.copy(ROOT / "tools" / "fast_tests.sh", repo / "tools")
    (repo / "tests" / "known-failures.txt").write_text("")
    fake = tmp_path / "bin" / "uv"
    fake.parent.mkdir()
    fake.write_text(FAKE_UV)
    fake.chmod(0o755)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    git += ["-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "fixture"]):
        subprocess.run([*git, *args], cwd=repo, check=True)
    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
    # The caller's shard settings must not choose the script's mode here.
    for name in ("PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL", "FAST_TESTS_SHARDS"):
        env.pop(name, None)
    env |= {"SEEN": str(tmp_path / "seen"), "IGNORED": str(tmp_path / "ignored")}
    env |= {"PIDS": str(tmp_path / "pids"), "PYTHON": sys.executable, "HANG": "", **extra_env}
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    return repo, env, head


def run_script(tmp_path, extra_env):
    repo, env, head = prepare(tmp_path, extra_env)
    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return result, sorted((tmp_path / "seen").read_text().split()), head


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 1)])
def test_every_shard_runs_and_any_failure_fails_the_run(tmp_path, fail, code):
    result, seen, _ = run_script(tmp_path, {"FAST_TESTS_SHARDS": "3", "FAIL": fail})

    assert result.returncode == code, result.stdout + result.stderr
    assert seen == ["0/3", "1/3", "2/3"]
    assert ("fast_tests: passed at" in result.stdout) == (code == 0)


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 5)])
def test_a_caller_named_shard_runs_alone_and_returns_its_status(tmp_path, fail, code):
    env = {"PYTEST_SHARD_INDEX": "1", "PYTEST_SHARD_TOTAL": "3", "FAIL": fail}
    result, seen, head = run_script(tmp_path, env)

    assert result.returncode == code, result.stdout + result.stderr
    assert seen == ["1/3"]
    passed = f"fast_tests: passed at {head} (shard 1 of 3)"
    assert (passed in result.stdout.splitlines()) == (code == 0)


@pytest.mark.parametrize(
    ("env", "shards"),
    [({"FAST_TESTS_SHARDS": "3"}, 3), ({"PYTEST_SHARD_INDEX": "1", "PYTEST_SHARD_TOTAL": "3"}, 1)],
)
def test_no_shard_starts_with_sigint_ignored(tmp_path, env, shards):
    # A handled signal is reset to default in a child, whatever this run of pytest inherited.
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        result, _, _ = run_script(tmp_path, env)
    finally:
        signal.signal(signal.SIGINT, previous)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "ignored").read_text().split() == ["False"] * shards


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("stop", [signal.SIGINT, signal.SIGTERM])
def test_stopping_the_script_stops_every_shard(tmp_path, stop):
    repo, env, _ = prepare(tmp_path, {"FAST_TESTS_SHARDS": "3", "HANG": "1"})
    record = tmp_path / "pids"
    pids: list[int] = []
    previous = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        script = subprocess.Popen(["bash", "tools/fast_tests.sh"], cwd=repo, env=env)
    finally:
        signal.signal(signal.SIGINT, previous)
    try:
        deadline = time.monotonic() + 20
        while len(pids) < 3 and script.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
            pids = [int(pid) for pid in record.read_text().split()] if record.exists() else []
        assert len(pids) == 3, "not every shard started"
        script.send_signal(stop)
        assert script.wait(timeout=10) == 128 + stop
        deadline = time.monotonic() + 10
        while any(map(_alive, pids)) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not [pid for pid in pids if _alive(pid)], "a shard survived the stop"
    finally:
        if script.poll() is None:
            script.kill()
            script.wait(timeout=10)
        for pid in filter(_alive, pids):
            os.kill(pid, signal.SIGKILL)
