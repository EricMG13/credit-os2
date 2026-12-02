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
    assert call(db, "launch", "A", "a1", 1, 800, "s", "p").returncode == 0


def row(db: Path, sql: str) -> tuple[object, ...]:
    with sqlite3.connect(db) as con:
        return tuple(con.execute(sql).fetchone())


def project_cap(db: Path) -> object:
    return row(db, "SELECT cap FROM project_limits WHERE id=1")[0]


def test_project_cap_below_other_runs_committed_is_refused(tmp_path: Path) -> None:
    """Docstring contract: a shared ceiling cannot be silently lowered past other runs (800 held by A)."""
    db = tmp_path / "l.sqlite"
    setup(db)
    result = call(db, "set-budget", "B", 100, 100)
    assert result.returncode != 0
    assert "800" in result.stderr and "100" in result.stderr
    assert project_cap(db) == 1000
    assert row(db, "SELECT cap FROM runs WHERE id='B'")[0] == 1000


def test_run_cap_below_own_committed_is_refused(tmp_path: Path) -> None:
    """A run cap below the run's own 800 committed would make its reserved headroom unreachable."""
    db = tmp_path / "l.sqlite"
    setup(db)
    result = call(db, "set-budget", "A", 700, 1000)
    assert result.returncode != 0
    assert "800" in result.stderr and "700" in result.stderr
    assert row(db, "SELECT cap FROM runs WHERE id='A'")[0] == 1000


@pytest.mark.parametrize(
    ("settle", "cap", "ok"), [(None, 800, True), (None, 799, False), (300, 300, True), (300, 299, False)]
)
def test_cap_at_committed_is_allowed(tmp_path: Path, settle: int | None, cap: int, ok: bool) -> None:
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
