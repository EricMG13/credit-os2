"""Guards for harness-ops branches no other test pins (HARNESS-Q-017)."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from pathlib import Path

from tests.test_dev_ledger import call
from tests.test_pr_cleanup import Fx, assert_intact, fx, git, manifest, run_clean  # noqa: F401

LAUNCH = ("launch", "run-a", "a", "1", "10", "spec-v1", "plan-v1", "--role", "builder")


def rows(db: Path, sql: str) -> int:
    with closing(sqlite3.connect(db)) as conn:
        return int(conn.execute(sql).fetchone()[0])


def test_cleanup_refuses_worktree_tip_ahead_of_merged_head(
    fx: Fx,  # noqa: F811
    run_clean,  # noqa: F811
) -> None:
    manifest(fx)
    (fx.wt / "extra.txt").write_text("unmerged work\n")
    git(fx.env, fx.wt, "add", "extra.txt")
    git(fx.env, fx.wt, "commit", "-m", "extra")
    tip = git(fx.env, fx.wt, "rev-parse", "HEAD").strip()
    assert tip != fx.head
    done = run_clean()
    assert done.returncode != 0
    assert "not contained in the merged head" in done.stdout, done.stdout
    assert_intact(fx)
    assert (fx.wt / "extra.txt").is_file()
    assert git(fx.env, fx.primary, "rev-parse", "pr-branch").strip() == tip
    assert git(fx.env, fx.primary, "cat-file", "-t", tip).strip() == "commit"


def test_launch_refused_after_deadline_and_writes_nothing(tmp_path: Path) -> None:
    db = tmp_path / "expired.sqlite"
    assert call(db, "start", "run-a", "spec-v1", "plan-v1", "100", "2").returncode == 0
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO deadlines VALUES('run-a', ?)", (int(time.time()) - 5,))
    attempts = rows(db, "SELECT count(*) FROM attempts")
    launches = rows(db, "SELECT count(*) FROM events WHERE kind='launch'")
    refused = call(db, *LAUNCH)
    assert refused.returncode == 2
    assert "deadline has elapsed" in refused.stdout + refused.stderr
    assert rows(db, "SELECT count(*) FROM attempts") == attempts == 0
    assert rows(db, "SELECT count(*) FROM events WHERE kind='launch'") == launches == 0


def test_launch_allowed_before_deadline(tmp_path: Path) -> None:
    db = tmp_path / "future.sqlite"
    future = str(int(time.time()) + 3600)
    assert call(db, "start", "run-a", "spec-v1", "plan-v1", "100", "2").returncode == 0
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute("INSERT INTO deadlines VALUES('run-a', ?)", (int(future),))
    ok = call(db, *LAUNCH)
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert rows(db, "SELECT count(*) FROM attempts") == 1


def test_start_refuses_runs_above_project_limits(tmp_path: Path) -> None:
    db = tmp_path / "limits.sqlite"
    assert call(db, "start", "run-a", "s", "p", "100", "2").returncode == 0
    more_workers = call(db, "start", "run-b", "s", "p", "100", "3")
    assert more_workers.returncode == 2
    assert "project-wide limits" in more_workers.stdout + more_workers.stderr
    more_cap = call(db, "start", "run-c", "s", "p", "101", "2")
    assert more_cap.returncode == 2
    assert "project-wide limits" in more_cap.stdout + more_cap.stderr
    assert rows(db, "SELECT count(*) FROM runs") == 1
    assert call(db, "start", "run-d", "s", "p", "100", "2").returncode == 0


def test_reconcile_refuses_actual_equal_to_reservation(tmp_path: Path) -> None:
    db = tmp_path / "recon.sqlite"
    assert call(db, "start", "run-a", "spec-v1", "plan-v1", "100", "2").returncode == 0
    launch = ("launch", "run-a", "a", "1", "5", "spec-v1", "plan-v1", "--role", "builder")
    assert call(db, *launch).returncode == 0
    assert call(db, "settle", "run-a", "a", "5").returncode == 0
    refused = call(db, "reconcile", "run-a", "a", "5", "owner reason")
    assert refused.returncode == 2
    assert "exact settled overrun" in refused.stdout + refused.stderr
    assert rows(db, "SELECT count(*) FROM reconciliations") == 0
