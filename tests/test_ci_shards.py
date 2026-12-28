"""The fast-tests shards (``PYTEST_SHARD_*``, hook in ``tests/conftest.py``) partition the run.

The answer key is the unsharded collection of two small test files: the node ids of the three
shards must be pairwise disjoint, none empty, and their union must equal it, also when ``-m`` and
``--deselect`` narrow the run first (the hook runs after both).
"""

from __future__ import annotations

import itertools
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["tests/test_repo_rules.py", "tests/test_brand_tokens.py"]
TOTAL = 3


def _collect(extra: list[str], shard: int | None) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_SHARD_")}
    if shard is not None:
        env["PYTEST_SHARD_TOTAL"] = str(TOTAL)
        env["PYTEST_SHARD_INDEX"] = str(shard)
    cmd = [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"]
    return subprocess.run(
        [*cmd, *extra, *FILES], cwd=ROOT, env=env, capture_output=True, text=True, check=False
    )


def _ids(result: subprocess.CompletedProcess[str]) -> set[str]:
    assert result.returncode == 0, result.stdout + result.stderr
    return {line for line in result.stdout.splitlines() if "::" in line}


def _assert_partition(extra: list[str]) -> set[str]:
    whole = _ids(_collect(extra, None))
    shards = [_ids(_collect(extra, k)) for k in range(TOTAL)]
    assert len(whole) >= 10
    assert all(shards), "a shard is empty"
    for a, b in itertools.combinations(shards, 2):
        assert not a & b
    assert set().union(*shards) == whole
    return whole


def test_shards_partition_the_unsharded_collection():
    _assert_partition([])


def test_shards_partition_after_marker_and_deselect():
    whole = _ids(_collect([], None))
    dropped = min(whole)
    kept = _assert_partition(
        ["-m", "not live and not browser and not slow", f"--deselect={dropped}"]
    )
    assert dropped not in kept
    assert kept == whole - {dropped}


def test_out_of_range_index_exits_nonzero():
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_SHARD_")}
    env.update(PYTEST_SHARD_TOTAL=str(TOTAL), PYTEST_SHARD_INDEX=str(TOTAL))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", *FILES],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "outside 0..2" in result.stdout + result.stderr


def _passed(out: str) -> int:
    match = re.search(r"(\d+) passed", out)
    return int(match.group(1)) if match else 0


def test_a_test_that_runs_an_inner_pytest_is_not_re_sharded():
    """Surface: the signal-adapter probes launch their own pytest. Run in six shards, their passes
    must add up to the unsharded count and no shard may fail (exit 5 = it holds none of them)."""
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        "tests/test_signal_ai_adapter.py",
        "-k",
        "background_thread",
    ]
    base = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_SHARD_")}
    whole = subprocess.run(cmd, cwd=ROOT, env=base, capture_output=True, text=True, check=False)
    assert whole.returncode == 0, whole.stdout + whole.stderr
    expected = _passed(whole.stdout)
    assert expected >= 4
    total = 0
    for k in range(6):
        env = {**base, "PYTEST_SHARD_TOTAL": "6", "PYTEST_SHARD_INDEX": str(k)}
        run = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, check=False)
        assert run.returncode in (0, 5), f"shard {k}: {run.stdout}{run.stderr}"
        total += _passed(run.stdout)
    assert total == expected
