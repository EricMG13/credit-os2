"""set-budget and set-deadline: caps never drop below committed spend; changes can repeat."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "tools" / "dev_ledger.py"


def call(db: Path, *args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db), *map(str, args)],
        capture_output=True,
        check=False,
        text=True,
    )


def setup(db: Path) -> None:
    """Runs A and B share a project cap of 1000; A holds 800 reserved."""
    assert call(db, "start", "A", "s", "p", 1000, 2).returncode == 0
    assert call(db, "start", "B", "s", "p", 1000, 2).returncode == 0
    assert call(db, "launch", "A", "a1", 1, 800, "s", "p", "--role", "builder").returncode == 0


def row(db: Path, sql: str) -> tuple[object, ...]:
    with sqlite3.connect(db) as con:
        return tuple(con.execute(sql).fetchone())


def project_cap(db: Path) -> object:
    return row(db, "SELECT cap FROM project_limits WHERE id=1")[0]


def test_project_cap_below_other_runs_committed_is_refused(tmp_path: Path) -> None:
    """Contract: a shared ceiling cannot be silently lowered past other runs (A holds 800)."""
    db = tmp_path / "l.sqlite"
    setup(db)
    result = call(db, "set-budget", "B", 100, 100)
    assert result.returncode != 0
    assert "800" in result.stderr and "100" in result.stderr
    assert project_cap(db) == 1000
    assert row(db, "SELECT cap FROM runs WHERE id='B'")[0] == 1000


def test_run_cap_below_own_committed_is_refused(tmp_path: Path) -> None:
    """A run cap below the run's own 800 committed would strand its reserved headroom."""
    db = tmp_path / "l.sqlite"
    setup(db)
    result = call(db, "set-budget", "A", 700, 1000)
    assert result.returncode != 0
    assert "800" in result.stderr and "700" in result.stderr
    assert row(db, "SELECT cap FROM runs WHERE id='A'")[0] == 1000


@pytest.mark.parametrize(
    ("settle", "cap", "ok"),
    [(None, 800, True), (None, 799, False), (300, 300, True), (300, 299, False)],
)
def test_cap_at_committed_is_allowed(
    tmp_path: Path, settle: int | None, cap: int, ok: bool
) -> None:
    """Committed is coalesce(settled, reserved): 800 reserved, or 300 once settled at 300."""
    db = tmp_path / "l.sqlite"
    setup(db)
    if settle is not None:
        assert call(db, "settle", "A", "a1", settle).returncode == 0
    assert (call(db, "set-budget", "A", cap, cap).returncode == 0) is ok


@pytest.mark.parametrize("args", [("B", 100, 100), ("A", 700, 1000)])
def test_refusal_leaves_no_open_transaction(tmp_path: Path, args: tuple[object, ...]) -> None:
    """A refused change must release the write lock (no BEGIN IMMEDIATE left open)."""
    db = tmp_path / "l.sqlite"
    setup(db)
    import importlib.util

    spec = importlib.util.spec_from_file_location("dev_ledger_t", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    con = mod.connect(db)
    ns = mod.argparse.Namespace(run=args[0], cap=args[1], project_cap=args[2])
    with pytest.raises(ValueError):
        mod.set_budget(con, ns)
    assert not con.in_transaction


def test_budget_changed_back_and_forth_applies_each_change(tmp_path: Path) -> None:
    """set_deadline "Set (or replace)"; a change unequal to state applies; A, B, A ends A."""
    db = tmp_path / "l.sqlite"
    assert call(db, "start", "r1", "s", "p", 1000, 1).returncode == 0
    for cap in (2000, 3000, 2000):
        assert call(db, "set-budget", "r1", cap, 5000).returncode == 0
        assert row(db, "SELECT cap FROM runs WHERE id='r1'")[0] == cap


def test_identical_budget_replay_writes_no_event(tmp_path: Path) -> None:
    """An equal request is a replay: same output, no new event."""
    db = tmp_path / "l.sqlite"
    assert call(db, "start", "r1", "s", "p", 1000, 1).returncode == 0
    first = call(db, "set-budget", "r1", 2000, 5000)
    again = call(db, "set-budget", "r1", 2000, 5000)
    assert again.returncode == 0 and json.loads(again.stdout) == json.loads(first.stdout)
    assert row(db, "SELECT count(*) FROM events WHERE kind='budget'")[0] == 1


def test_deadline_replaced_twice_keeps_latest_and_replay_is_quiet(tmp_path: Path) -> None:
    """set-deadline is documented as 'Set (or replace)'; an equal value is a replay."""
    db = tmp_path / "l.sqlite"
    assert call(db, "start", "r1", "s", "p", 1000, 1).returncode == 0
    t = int(time.time()) + 3600
    for value in (t, t + 60, t + 120, t + 120):
        assert call(db, "set-deadline", "r1", value).returncode == 0
    assert row(db, "SELECT expires FROM deadlines WHERE run='r1'")[0] == t + 120
    assert row(db, "SELECT count(*) FROM events WHERE kind='deadline'")[0] == 3
