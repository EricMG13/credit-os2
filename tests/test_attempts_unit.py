"""Extra rows for accounts/attempts.py that the answer key leaves open (mutation survivors)."""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deploy_workflow.accounts import attempts
from deploy_workflow.accounts.store import StoreError, open_db, write_transaction

T0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = open_db(tmp_path / "store")
    yield conn
    conn.close()


@pytest.fixture
def other_zone() -> Iterator[None]:
    before = os.environ.get("TZ")
    os.environ["TZ"] = "Asia/Kolkata"
    time.tzset()
    yield
    if before is None:
        del os.environ["TZ"]
    else:
        os.environ["TZ"] = before
    time.tzset()


@pytest.mark.usefixtures("other_zone")
def test_stored_time_is_utc_whatever_the_machine_zone(db: sqlite3.Connection) -> None:
    receipt = attempts.count(db, "b", now=T0)
    assert receipt is not None
    assert receipt.first_failure_at == "2026-03-01T10:00:00.000000+00:00"


def test_count_in_without_a_transaction_says_why(db: sqlite3.Connection) -> None:
    with pytest.raises(StoreError, match="open write transaction"):
        attempts.count_in(db, "b", now=T0)


def test_take_back_leaving_one_keeps_the_row(db: sqlite3.Connection) -> None:
    first = attempts.count(db, "b", now=T0)
    second = attempts.count(db, "b", now=T0 + timedelta(seconds=1))
    assert first is not None and second is not None
    with write_transaction(db):
        attempts.take_back_in(db, second)
    kept = db.execute("SELECT failed_count FROM sign_in_attempts WHERE bucket='b'").fetchone()
    assert kept is not None and kept[0] == 1
