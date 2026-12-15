"""``tools/fast_tests.sh`` runs every shard of the fast tests, or the one the caller names."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# Stands in for uv: records which shard it was asked to run, and fails the one named in FAIL.
FAKE_UV = """#!/bin/sh
[ "$1" = sync ] && exit 0
echo "$PYTEST_SHARD_INDEX/$PYTEST_SHARD_TOTAL" >> "$SEEN"
[ "$PYTEST_SHARD_INDEX" != "$FAIL" ] || exit 5
"""


def run_script(tmp_path, extra_env):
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
    seen = tmp_path / "seen"
    env = {**os.environ, "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
    # The caller's shard settings must not choose the script's mode here.
    for name in ("PYTEST_SHARD_INDEX", "PYTEST_SHARD_TOTAL", "FAST_TESTS_SHARDS"):
        env.pop(name, None)
    env |= {"SEEN": str(seen), **extra_env}

    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    head = subprocess.check_output([*git, "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    return result, sorted(seen.read_text().split()), head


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
