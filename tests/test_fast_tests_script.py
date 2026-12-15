"""``tools/fast_tests.sh`` runs every shard of the fast tests and fails when any shard fails."""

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
[ "$PYTEST_SHARD_INDEX" != "$FAIL" ]
"""


@pytest.mark.parametrize(("fail", "code"), [("none", 0), ("1", 1)])
def test_every_shard_runs_and_any_failure_fails_the_run(tmp_path, fail, code):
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
    env |= {"FAST_TESTS_SHARDS": "3", "SEEN": str(seen), "FAIL": fail}

    result = subprocess.run(
        ["bash", "tools/fast_tests.sh"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == code, result.stdout + result.stderr
    assert sorted(seen.read_text().split()) == ["0/3", "1/3", "2/3"]
    assert ("fast_tests: passed at" in result.stdout) == (code == 0)
