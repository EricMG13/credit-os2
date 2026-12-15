"""What ``sessions.session_account`` returns and what ``sessions.refresh_due`` reads."""

import hashlib
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from test_session_refresh import new_session

from deploy_workflow.accounts import sessions, store


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = store.open_db(tmp_path / "accounts")
    yield connection
    connection.close()


def test_session_account_returns_a_plain_account(db: sqlite3.Connection) -> None:
    now = datetime.now(UTC)
    token = new_session(db, now)
    assert type(sessions.session_account(db, token, now=now)) is store.Account


@pytest.mark.parametrize(
    ("age", "due"),
    [(timedelta(minutes=59), False), (timedelta(hours=1), True), (timedelta(minutes=61), True)],
)
def test_the_read_says_whether_a_refresh_is_due_and_writes_nothing(
    db: sqlite3.Connection, age: timedelta, due: bool
) -> None:
    created = datetime(2026, 3, 1, 12, tzinfo=UTC)
    token = new_session(db, created)
    before = db.total_changes
    assert sessions.refresh_due(db, token, now=created + age) is due
    assert sessions.refresh_due(db, "x" * 43, now=created + age) is False  # no session
    assert sessions.refresh_due(db, "short", now=created + age) is False
    assert db.total_changes == before


def test_a_refresh_stores_utc_whatever_zone_the_clock_is_in(db: sqlite3.Connection) -> None:
    created = datetime(2026, 3, 1, 12, tzinfo=UTC)
    token = new_session(db, created)
    now = (created + timedelta(minutes=61)).astimezone(timezone(timedelta(hours=9)))
    assert sessions.refresh(db, token, now=now) is True
    used, expires = db.execute(
        "SELECT last_used_at, expires_at FROM sessions WHERE token_hash=?",
        (hashlib.sha256(token.encode()).hexdigest(),),
    ).fetchone()
    assert used == "2026-03-01T13:01:00+00:00"
    assert expires == (created + timedelta(minutes=61) + sessions.SESSION_LENGTH).isoformat()
    assert expires.endswith("+00:00")
