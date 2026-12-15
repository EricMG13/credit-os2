"""Extra rows for accounts/attempts.py that the answer key leaves open (mutation survivors)."""

from __future__ import annotations

import logging
import os
import secrets
import sqlite3
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from account_fixtures import make_account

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


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="time.tzset does not exist on Windows")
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


LONDON = ZoneInfo("Europe/London")


def test_minute_limit_refuses_a_clock_without_a_zone_and_stays_usable() -> None:
    limit = attempts.MinuteLimit(limit=1)
    with pytest.raises(StoreError):
        limit.admit(datetime(2026, 3, 1, 10, 0, 0))
    assert limit.admit(T0) is True
    assert limit.admit(T0) is False


def test_minute_limit_counts_real_seconds_across_the_autumn_change() -> None:
    limit = attempts.MinuteLimit(limit=30)
    first = datetime(2026, 10, 25, 1, 59, 30, tzinfo=LONDON)  # 00:59:30 UTC
    assert all(limit.admit(first) for _ in range(30))
    assert limit.admit(first) is False
    later = datetime(2026, 10, 25, 1, 0, 30, tzinfo=LONDON, fold=1)  # 01:00:30 UTC
    assert limit.admit(later) is True


def _account(db: sqlite3.Connection) -> int:
    made = make_account(db, secrets.token_hex(6), f"{secrets.token_hex(5)}@example.org", now=T0)
    return int(made.id)


def test_mint_without_a_transaction_is_refused_and_writes_nothing(db: sqlite3.Connection) -> None:
    acct = _account(db)
    with pytest.raises(StoreError, match="open write transaction"):
        attempts.mint_device_in(db, acct, now=T0)
    assert not db.in_transaction
    assert db.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 0


def test_forget_without_a_transaction_is_refused_and_writes_nothing(db: sqlite3.Connection) -> None:
    acct = _account(db)
    with write_transaction(db):
        attempts.mint_device_in(db, acct, now=T0)
    with pytest.raises(StoreError, match="open write transaction"):
        attempts.forget_in(db, acct)
    assert not db.in_transaction
    assert db.execute("SELECT COUNT(*) FROM devices").fetchone()[0] == 1


@pytest.mark.parametrize(
    "token",
    ["\ud800" * 43, "", "a" * 42, "a" * 44, "a" * 43 + "\n", "a" * 1_000_000, "é" * 43],
    ids=["surrogate", "empty", "42", "44", "newline", "megabyte", "non-ascii"],
)
def test_known_device_refuses_a_malformed_token_before_the_store(
    db: sqlite3.Connection, token: str
) -> None:
    acct = _account(db)
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    assert attempts.known_device(db, acct, token) is False
    assert seen == []


def test_the_token_comes_from_secrets_token_urlsafe_32(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[tuple[object, ...], str]] = []
    real = secrets.token_urlsafe

    def watch(*args: int) -> str:
        made = real(*args)
        calls.append((args, made))
        return made

    monkeypatch.setattr(secrets, "token_urlsafe", watch)
    acct = _account(db)
    calls.clear()
    with write_transaction(db):
        token = attempts.mint_device_in(db, acct, now=T0)
    assert calls == [((32,), token)]


def test_no_token_reaches_the_log(db: sqlite3.Connection, caplog: pytest.LogCaptureFixture) -> None:
    acct = _account(db)
    with caplog.at_level(logging.DEBUG):
        with write_transaction(db):
            token = attempts.mint_device_in(db, acct, now=T0)
        assert attempts.known_device(db, acct, token) is True
        with write_transaction(db):
            attempts.forget_in(db, acct)
    assert token not in caplog.text
    assert attempts._key(token) not in caplog.text
