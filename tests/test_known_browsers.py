"""Answer key for accounts/attempts.py, the known-browser and minute-limit half (slice B1b).

Every clock is passed in; nothing sleeps. Threads are at most five. Devices are read straight from
the `devices` table, so a test fails for the stored state and not for what the module says.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import threading
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest
from account_fixtures import make_account

from deploy_workflow.accounts import attempts
from deploy_workflow.accounts.store import open_db, write_transaction

T0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)
US = timedelta(microseconds=1)
MINUTE = timedelta(minutes=1)
NOON = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)


def text(at: datetime) -> str:
    return at.isoformat(timespec="microseconds")


def sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "store"


@pytest.fixture
def db(folder: Path) -> Iterator[sqlite3.Connection]:
    conn = open_db(folder)
    yield conn
    conn.close()


def account_id(db: sqlite3.Connection) -> int:
    made = make_account(db, secrets.token_hex(6), f"{secrets.token_hex(5)}@example.org", now=T0)
    return int(made.id)


def devices(db: sqlite3.Connection, acct: int) -> set[str]:
    return {r[0] for r in db.execute("SELECT token_hash FROM devices WHERE account_id=?", (acct,))}


def bucket_row(db: sqlite3.Connection, bucket: str) -> tuple[object, ...] | None:
    found = db.execute("SELECT * FROM sign_in_attempts WHERE bucket=?", (bucket,)).fetchone()
    return None if found is None else tuple(found)


def tables(db: sqlite3.Connection) -> tuple[list[tuple[object, ...]], list[tuple[object, ...]]]:
    """Both tables, whole, in a fixed order."""
    return (
        [tuple(r) for r in db.execute("SELECT * FROM devices ORDER BY token_hash")],
        [tuple(r) for r in db.execute("SELECT * FROM sign_in_attempts ORDER BY bucket")],
    )


def mint(db: sqlite3.Connection, acct: int, at: datetime) -> str:
    with write_transaction(db):
        return attempts.mint_device_in(db, acct, now=at)


def seed_dev_row(db: sqlite3.Connection, token: str) -> None:
    db.execute(
        "INSERT INTO sign_in_attempts(bucket, failed_count, first_failure_at, locked_until)"
        " VALUES (?, 2, ?, NULL)",
        (attempts.device_bucket(token), text(T0)),
    )
    db.commit()


def run_threads(jobs: list[Callable[[], None]]) -> None:
    barrier = threading.Barrier(len(jobs))

    def go(job: Callable[[], None]) -> None:
        barrier.wait(timeout=30)
        job()

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        for future in [pool.submit(go, j) for j in jobs]:
            future.result(timeout=60)  # re-raises a failure from its thread


# ---- K1b.3: known browsers --------------------------------------------------------------------


def test_device_bucket_key() -> None:
    token = secrets.token_urlsafe(32)
    assert attempts.device_bucket(token) == f"p:dev:{sha(token)}"


def test_minted_token_is_43_characters_and_only_its_hash_is_stored(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    first, second = mint(db, acct, T0), mint(db, acct, T0 + timedelta(seconds=1))
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", first) and first != second
    assert devices(db, acct) == {sha(first), sha(second)}


def test_token_is_not_in_the_store_files(db: sqlite3.Connection, folder: Path) -> None:
    acct = account_id(db)
    token = mint(db, acct, T0)
    files = [folder / "accounts.db", folder / "accounts.db-wal", folder / "accounts.db-shm"]
    blob = b"".join(f.read_bytes() for f in files if f.exists())
    assert sha(token).encode() in blob  # positive control: the search can find what is stored
    assert token.encode() not in blob


def test_created_at_reads_back_as_the_utc_instant(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    ahead = timezone(timedelta(hours=5))
    mint(db, acct, (T0 + 3 * US).astimezone(ahead))
    stored = db.execute("SELECT created_at FROM devices WHERE account_id=?", (acct,)).fetchone()[0]
    parsed = datetime.fromisoformat(stored)
    assert parsed == T0 + 3 * US
    assert parsed.utcoffset() == timedelta(0)


def test_known_device_is_for_its_own_account_only(db: sqlite3.Connection) -> None:
    mine, other = account_id(db), account_id(db)
    token = mint(db, mine, T0)
    assert attempts.known_device(db, mine, token) is True
    assert attempts.known_device(db, other, token) is False
    assert attempts.known_device(db, mine, secrets.token_urlsafe(32)) is False
    assert attempts.known_device(db, mine, "") is False


def test_an_eleventh_mint_drops_the_oldest(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    tokens = [mint(db, acct, T0 + timedelta(minutes=i)) for i in range(11)]
    assert devices(db, acct) == {sha(t) for t in tokens[1:]}
    assert not attempts.known_device(db, acct, tokens[0])
    assert all(attempts.known_device(db, acct, t) for t in tokens[1:])


def test_the_oldest_by_time_is_dropped_not_the_first_row(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    order = [10, 1, 9, 8, 7, 6, 5, 4, 3, 2, 11]  # minute 1 is the oldest and the second row
    tokens = {m: mint(db, acct, T0 + timedelta(minutes=m)) for m in order}
    assert devices(db, acct) == {sha(t) for m, t in tokens.items() if m != 1}


def test_zero_and_one_microsecond_order_correctly(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    oldest = mint(db, acct, T0)
    rest = [mint(db, acct, T0 + i * US) for i in range(1, 11)]
    assert devices(db, acct) == {sha(t) for t in rest}
    assert not attempts.known_device(db, acct, oldest)


def test_another_offset_orders_by_the_instant(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    ahead = timezone(timedelta(hours=5))
    oldest = mint(db, acct, T0.astimezone(ahead))  # 15:00+05:00 sorts after 10:01Z as text
    rest = [mint(db, acct, T0 + i * MINUTE) for i in range(1, 11)]
    assert devices(db, acct) == {sha(t) for t in rest}
    assert not attempts.known_device(db, acct, oldest)


def test_the_newly_minted_device_stays_over_fifty_mints_at_one_instant(
    db: sqlite3.Connection,
) -> None:
    acct = account_id(db)
    for i in range(50):
        token = mint(db, acct, T0)
        assert attempts.known_device(db, acct, token)
        assert len(devices(db, acct)) == min(i + 1, 10)


def test_a_mint_behind_the_others_stays_and_the_oldest_other_goes(db: sqlite3.Connection) -> None:
    acct = account_id(db)
    others = [mint(db, acct, T0 + timedelta(minutes=10 + i)) for i in range(10)]
    behind = mint(db, acct, T0)
    assert devices(db, acct) == {sha(t) for t in [behind, *others[1:]]}


def test_minting_leaves_other_accounts_alone(db: sqlite3.Connection) -> None:
    mine, other = account_id(db), account_id(db)
    theirs = [mint(db, other, T0 - timedelta(days=1 + i)) for i in range(3)]
    theirs.append(mint(db, other, T0))  # minted at the very time mine's first is
    for token in theirs:
        seed_dev_row(db, token)
    for i in range(11):
        mint(db, mine, T0 + timedelta(minutes=i))
    assert devices(db, other) == {sha(t) for t in theirs}
    assert all(bucket_row(db, attempts.device_bucket(t)) is not None for t in theirs)


def test_forget_removes_every_device_and_its_dev_rows_only(db: sqlite3.Connection) -> None:
    mine, other = account_id(db), account_id(db)
    email = f"{secrets.token_hex(5)}@example.org"
    tokens = [mint(db, mine, T0 + timedelta(minutes=i)) for i in range(3)]
    kept = mint(db, other, T0)
    for token in (*tokens, kept):
        seed_dev_row(db, token)
    for bucket in (attempts.new_bucket(email), attempts.invite_bucket(email)):
        db.execute(
            "INSERT INTO sign_in_attempts VALUES (?, 1, ?, NULL)", (bucket, text(T0))
        )  # this account's own p:new and i: rows
    db.commit()
    with write_transaction(db):
        attempts.forget_in(db, mine)
    assert devices(db, mine) == set()
    assert not any(attempts.known_device(db, mine, t) for t in tokens)
    assert all(bucket_row(db, attempts.device_bucket(t)) is None for t in tokens)
    assert devices(db, other) == {sha(kept)}
    assert bucket_row(db, attempts.device_bucket(kept)) is not None
    assert bucket_row(db, attempts.new_bucket(email)) is not None
    assert bucket_row(db, attempts.invite_bucket(email)) is not None


def test_forget_on_an_account_with_no_devices_does_nothing(db: sqlite3.Connection) -> None:
    mine, other = account_id(db), account_id(db)
    kept = mint(db, other, T0)
    before = tables(db)
    with write_transaction(db):
        attempts.forget_in(db, mine)
    assert tables(db) == before
    assert attempts.known_device(db, other, kept)


# ---- K1b.3: the caller's transaction ----------------------------------------------------------


def test_mint_stays_in_the_callers_transaction_and_rolls_back_with_it(
    db: sqlite3.Connection,
) -> None:
    acct = account_id(db)
    for i in range(10):
        mint(db, acct, T0 + timedelta(minutes=i))
    before = tables(db)
    with pytest.raises(ZeroDivisionError), write_transaction(db):
        attempts.mint_device_in(db, acct, now=T0 + timedelta(hours=1))  # evicts one
        assert db.in_transaction
        assert tables(db) != before
        raise ZeroDivisionError
    assert tables(db) == before


def test_forget_stays_in_the_callers_transaction_and_rolls_back_with_it(
    db: sqlite3.Connection,
) -> None:
    acct = account_id(db)
    for i in range(3):
        seed_dev_row(db, mint(db, acct, T0 + timedelta(minutes=i)))
    before = tables(db)
    with pytest.raises(ZeroDivisionError), write_transaction(db):
        attempts.forget_in(db, acct)
        assert db.in_transaction
        assert tables(db) != before
        raise ZeroDivisionError
    assert tables(db) == before


# ---- K1b.4 and the 30-a-minute limit ----------------------------------------------------------


def test_minute_limit_serves_30_then_refuses_then_serves_the_next_minute() -> None:
    limit = attempts.MinuteLimit()
    assert [limit.admit(NOON) for _ in range(31)] == [True] * 30 + [False]
    assert limit.admit(NOON + timedelta(seconds=59, microseconds=999999)) is False
    assert [limit.admit(NOON + MINUTE) for _ in range(31)] == [True] * 30 + [False]


def test_minute_limit_is_a_sliding_minute() -> None:
    limit = attempts.MinuteLimit()
    late = NOON + timedelta(seconds=59)
    assert limit.admit(NOON) is True
    assert [limit.admit(late) for _ in range(29)] == [True] * 29
    assert limit.admit(late) is False
    assert [limit.admit(NOON + MINUTE) for _ in range(5)] == [True, False, False, False, False]


def test_thirty_late_calls_still_hold_at_the_next_minute() -> None:
    limit = attempts.MinuteLimit()
    late = NOON + timedelta(seconds=59)
    assert [limit.admit(late) for _ in range(30)] == [True] * 30
    assert limit.admit(NOON + MINUTE) is False


def test_minute_limit_takes_its_number_from_the_caller() -> None:
    limit = attempts.MinuteLimit(limit=3)
    assert [limit.admit(T0) for _ in range(4)] == [True, True, True, False]


def test_minute_limit_admits_exactly_30_of_31_from_five_threads() -> None:
    limit = attempts.MinuteLimit()
    admitted: list[bool] = []
    mutex = threading.Lock()

    def calls(n: int) -> Callable[[], None]:
        def job() -> None:
            for _ in range(n):
                got = limit.admit(T0)
                with mutex:
                    admitted.append(got)

        return job

    run_threads([calls(n) for n in (7, 6, 6, 6, 6)])
    assert len(admitted) == 31
    assert admitted.count(True) == 30
