"""Ledger settle must keep metered holds and accounted spend (T1-Q01).

Oracle: dev-coordinator spec #metered-api-routes ("Settle once against attributable billed
usage and retain the reservation until reconciled") and #authority-time-and-recovery
("Expired or interrupted calls retain a conservative reservation until reconciled").
"""

from __future__ import annotations

import argparse
import io
import sqlite3
from collections.abc import Iterator
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from tools import dev_ledger as ledger
from tools.dev_meter import reserve, settle_request


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "dev.sqlite"
    with redirect_stdout(io.StringIO()):
        conn = ledger.connect(path)
        ledger.start_run(conn, argparse.Namespace(run="R", spec="s", plan="p", cap=5000, workers=1))
        launch = argparse.Namespace(
            run="R", id="a", expected_revision=1, reserve=3000, spec="s", plan="p", role="builder"
        )
        ledger.launch_run(conn, launch)
        reserve(conn, "R", "a", "ok", max_cost=1000)
        settle_request(conn, "R", "a", "ok", 900)
    yield conn
    conn.close()


def settle(db: sqlite3.Connection, actual: int) -> None:
    with redirect_stdout(io.StringIO()):
        ledger.settle_run(db, argparse.Namespace(run="R", id="a", actual=actual))


def committed(db: sqlite3.Connection) -> int:
    return int(db.execute("SELECT sum(coalesce(settled, reserved)) FROM attempts").fetchone()[0])


def test_unaccounted_request_blocks_settle_and_keeps_reservation(
    db: sqlite3.Connection,
) -> None:
    """Spec: unknown-usage calls retain a conservative reservation until reconciled."""
    reserve(db, "R", "a", "failed-upstream", max_cost=1000)
    with pytest.raises(ValueError, match="1 unaccounted metered requests"):
        settle(db, 0)
    state = db.execute("SELECT state FROM attempts WHERE id='a'").fetchone()[0]
    assert state == "active"
    assert committed(db) == 3000  # hand-written: the 3000 reservation is still counted


@pytest.mark.parametrize(
    ("actual", "message"),
    [(0, "900"), (899, "900")],
)
def test_actual_below_accounted_spend_is_refused(
    db: sqlite3.Connection, actual: int, message: str
) -> None:
    """Spec: settle against attributable billed usage; accounted spend is 900."""
    with pytest.raises(ValueError, match=message):
        settle(db, actual)
    assert db.execute("SELECT state FROM attempts WHERE id='a'").fetchone()[0] == "active"


@pytest.mark.parametrize("actual", [900, 950])
def test_actual_at_or_above_accounted_spend_settles(db: sqlite3.Connection, actual: int) -> None:
    """Guard contract: actual >= accounted total is allowed (overrun goes to reconcile)."""
    settle(db, actual)
    assert db.execute("SELECT settled FROM attempts WHERE id='a'").fetchone()[0] == actual


def test_unmetered_attempt_settles_at_zero(db: sqlite3.Connection) -> None:
    """Guard contract: attempts without metered rows behave as before."""
    with redirect_stdout(io.StringIO()):
        launch = argparse.Namespace(
            run="R", id="b", expected_revision=1, reserve=0, spec="s", plan="p", role="builder"
        )
        db.execute("UPDATE attempts SET state='settled', settled=900 WHERE id='a'")
        db.commit()
        ledger.launch_run(db, launch)
        ledger.settle_run(db, argparse.Namespace(run="R", id="b", actual=0))
    assert db.execute("SELECT settled FROM attempts WHERE id='b'").fetchone()[0] == 0


def test_refusal_leaves_no_open_transaction(db: sqlite3.Connection, tmp_path: Path) -> None:
    """Guard contract: a refusal rolls back, so another connection can BEGIN IMMEDIATE."""
    with pytest.raises(ValueError):
        settle(db, 0)
    other = sqlite3.connect(tmp_path / "dev.sqlite", timeout=0.2)
    try:
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
    finally:
        other.close()


def test_recover_lists_attempt_with_unaccounted_request_as_awaiting(
    db: sqlite3.Connection,
) -> None:
    """Spec: expired or interrupted calls retain a conservative reservation until reconciled."""
    db.execute("INSERT INTO dispatch_policies VALUES('R', '{\"unmetered\": true}')")
    db.execute("UPDATE attempts SET state='settled', settled=900 WHERE id='a'")
    db.execute("INSERT INTO events VALUES('R','observed:b','worker-result','{\"returncode\":0}',0)")
    args = argparse.Namespace(
        run="R", id="b", expected_revision=1, reserve=0, spec="s", plan="p", role="builder"
    )
    ledger.launch_run(db, args)
    reserve(db, "R", "b", "z", max_cost=0)
    out = io.StringIO()
    with redirect_stdout(out):
        ledger.recover_run(db, argparse.Namespace(run="R"))
    assert out.getvalue().strip() == '{"awaiting_terminal_evidence": ["b"], "settled": []}'
    assert db.execute("SELECT state FROM attempts WHERE id='b'").fetchone()[0] == "active"
