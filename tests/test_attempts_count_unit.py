"""Fix round 1 for accounts/attempts.py counting: zones, ended locks, the guard, a busy store."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from account_fixtures import opened_store

from deploy_workflow.accounts import attempts
from deploy_workflow.accounts.store import StoreError, open_db, write_transaction

LONDON = ZoneInfo("Europe/London")
T0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "store"


@pytest.fixture
def db(folder: Path) -> Iterator[sqlite3.Connection]:
    yield from opened_store(folder)


def rows(db: sqlite3.Connection) -> list[tuple[str, int, str | None]]:
    return [
        (r["bucket"], r["failed_count"], r["locked_until"])
        for r in db.execute("SELECT * FROM sign_in_attempts")
    ]


def count_once(
    db: sqlite3.Connection, route: str, bucket: str, now: datetime
) -> attempts.Receipt | None:
    """Count through `count`, or through `count_in` inside the caller's own transaction."""
    if route == "count":
        return attempts.count(db, bucket, now=now)
    with write_transaction(db):
        return attempts.count_in(db, bucket, now=now)


ROUTES = pytest.mark.parametrize("route", ["count", "count_in"])


@ROUTES
def test_five_failures_after_the_spring_change_lock(db: sqlite3.Connection, route: str) -> None:
    start = datetime(2026, 3, 29, 2, 30, 0, tzinfo=LONDON)  # 01:30 UTC, just after the change
    for i in range(5):
        assert count_once(db, route, "b", start + timedelta(seconds=10 * i)) is not None
    assert count_once(db, route, "b", start + timedelta(seconds=50)) is None


@ROUTES
def test_a_lock_in_the_repeated_autumn_hour_lasts_one_real_hour(
    db: sqlite3.Connection, route: str
) -> None:
    start = datetime(2026, 10, 25, 1, 30, 0, tzinfo=LONDON)  # first 01:30, which is 00:30 UTC
    for i in range(5):
        assert count_once(db, route, "b", start + timedelta(seconds=i)) is not None
    stored = db.execute("SELECT locked_until FROM sign_in_attempts").fetchone()[0]
    assert stored == "2026-10-25T01:30:04.000000+00:00"
    after = datetime(2026, 10, 25, 1, 30, 5, tzinfo=UTC)
    assert count_once(db, route, "b", after) is not None


def test_a_clock_without_a_zone_leaves_no_row(db: sqlite3.Connection) -> None:
    naive = datetime(2026, 3, 1, 10, 0, 0)
    with pytest.raises(StoreError):
        attempts.count(db, "b", now=naive)
    with write_transaction(db), pytest.raises(StoreError):
        attempts.count_in(db, "b", now=naive)
    assert rows(db) == []


def test_an_ended_lock_restarts_the_count(db: sqlite3.Connection) -> None:
    assert attempts.count(db, "b", now=T0) is not None
    early = T0 - timedelta(milliseconds=20)
    for _ in range(4):
        assert attempts.count(db, "b", now=early) is not None
    assert attempts.count(db, "b", now=early) is None
    ended = early + attempts.LOCK_FOR + timedelta(milliseconds=1)
    receipt = attempts.count(db, "b", now=ended)
    assert receipt is not None
    assert rows(db) == [("b", 1, None)]
    with write_transaction(db):
        attempts.take_back_in(db, receipt)
    assert rows(db) == []


def test_take_back_in_without_a_transaction_says_why(db: sqlite3.Connection) -> None:
    receipt = attempts.count(db, "b", now=T0)
    assert receipt is not None
    with pytest.raises(StoreError, match="open write transaction"):
        attempts.take_back_in(db, receipt)
    assert rows(db) == [("b", 1, None)]


def test_a_busy_store_admits_and_stores_nothing(folder: Path, db: sqlite3.Connection) -> None:
    db.execute("PRAGMA busy_timeout=50")
    holder = open_db(folder)
    try:
        holder.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            attempts.count(db, "b", now=T0)
        holder.execute("ROLLBACK")
    finally:
        holder.close()
    assert not db.in_transaction
    assert rows(db) == []
