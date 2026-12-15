"""Answer key for accounts/attempts.py, the counting half (slice B1b): keys, counts, pruning.

Known browsers and the minute limit are in test_known_browsers.py; this file uses neither.

Every clock is passed in; nothing sleeps. Threads are at most five, each on its own connection.
Rows are read straight from `sign_in_attempts` and `devices`, so a test fails for the stored
state and not for what the module says about itself.
"""

from __future__ import annotations

import dataclasses
import hashlib
import re
import sqlite3
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from deploy_workflow.accounts import attempts
from deploy_workflow.accounts.store import StoreError, open_db, write_transaction

T0 = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)
US = timedelta(microseconds=1)
HOUR = timedelta(hours=1)
MICRO_UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}\+00:00")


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


def row(db: sqlite3.Connection, bucket: str) -> sqlite3.Row | None:
    found: sqlite3.Row | None = db.execute(
        "SELECT * FROM sign_in_attempts WHERE bucket=?", (bucket,)
    ).fetchone()
    return found


def snap(db: sqlite3.Connection, bucket: str) -> tuple[object, ...] | None:
    found = row(db, bucket)
    return None if found is None else tuple(found)


def must(db: sqlite3.Connection, bucket: str) -> sqlite3.Row:
    found = row(db, bucket)
    assert found is not None
    return found


def fail(
    db: sqlite3.Connection, bucket: str, at: datetime, times: int = 1
) -> list[attempts.Receipt]:
    receipts = []
    for _ in range(times):
        receipt = attempts.count(db, bucket, now=at)
        assert receipt is not None
        receipts.append(receipt)
    return receipts


def take_back(db: sqlite3.Connection, receipt: attempts.Receipt) -> None:
    with write_transaction(db):
        attempts.take_back_in(db, receipt)


# ---- keys -------------------------------------------------------------------------------------


def test_bucket_keys() -> None:
    key = "someone@example.org"
    assert attempts.new_bucket(key) == f"p:new:{sha(key)}"
    assert attempts.invite_bucket(key) == f"i:{sha(key)}"
    assert (
        len({attempts.new_bucket(key), attempts.invite_bucket(key), attempts.new_bucket("b")}) == 3
    )


def test_constants_hold_todays_values() -> None:
    assert (attempts.LOCK_AFTER, attempts.WINDOW, attempts.LOCK_FOR) == (5, HOUR, HOUR)


def test_receipt_is_frozen_and_names_its_bucket(db: sqlite3.Connection) -> None:
    receipt = fail(db, "b", T0)[0]
    assert receipt.bucket == "b"
    with pytest.raises(dataclasses.FrozenInstanceError):
        type(receipt).__setattr__(receipt, "bucket", "x")


def test_receipt_carries_the_stored_first_failure_text(db: sqlite3.Connection) -> None:
    assert fail(db, "b", T0)[0].first_failure_at == text(T0)
    assert fail(db, "b", T0 + timedelta(minutes=1))[0].first_failure_at == text(T0)
    assert fail(db, "b", T0 + HOUR)[0].first_failure_at == text(T0 + HOUR)


# ---- K1b.1: counting, window, lock, stored text ---------------------------------------------


def test_first_failure_is_one_row_in_microsecond_utc_text(db: sqlite3.Connection) -> None:
    fail(db, "b", T0)
    r = must(db, "b")
    assert (r["failed_count"], r["first_failure_at"], r["locked_until"]) == (1, text(T0), None)
    assert MICRO_UTC.fullmatch(r["first_failure_at"])


def test_offset_clock_is_stored_in_utc(db: sqlite3.Connection) -> None:
    fail(db, "b", T0.astimezone(timezone(timedelta(hours=5))))
    assert must(db, "b")["first_failure_at"] == text(T0)


def test_fifth_failure_locks_for_an_hour_in_microsecond_text(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 4)
    assert must(db, "b")["locked_until"] is None
    fail(db, "b", T0 + 10 * US)
    r = must(db, "b")
    assert r["failed_count"] == 5
    assert r["locked_until"] == text(T0 + 10 * US + HOUR)
    assert MICRO_UTC.fullmatch(r["locked_until"])


def test_a_locked_bucket_is_refused_and_not_changed(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 5)
    before = tuple(must(db, "b"))
    assert attempts.count(db, "b", now=T0 + timedelta(minutes=5)) is None
    assert tuple(must(db, "b")) == before


def test_lock_ends_exactly_an_hour_after_the_fifth(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 5)
    assert attempts.count(db, "b", now=T0 + HOUR - US) is None
    receipt = attempts.count(db, "b", now=T0 + HOUR)
    assert receipt is not None
    r = must(db, "b")
    assert (r["failed_count"], r["first_failure_at"], r["locked_until"]) == (
        1,
        text(T0 + HOUR),
        None,
    )


def test_lock_outlives_the_window_that_started_it(db: sqlite3.Connection) -> None:
    fail(db, "b", T0)
    fail(db, "b", T0 + timedelta(minutes=30), 4)  # locked until T0 + 90 minutes
    assert attempts.count(db, "b", now=T0 + HOUR) is None  # the window has ended, the lock has not
    assert attempts.count(db, "b", now=T0 + timedelta(minutes=90) - US) is None
    assert attempts.count(db, "b", now=T0 + timedelta(minutes=90)) is not None
    assert must(db, "b")["failed_count"] == 1


def test_window_edge_is_exactly_an_hour_from_the_first_failure(db: sqlite3.Connection) -> None:
    fail(db, "in", T0, 4)
    fail(db, "in", T0 + HOUR - US)
    assert (must(db, "in")["failed_count"], must(db, "in")["locked_until"] is None) == (5, False)
    fail(db, "out", T0, 4)
    fail(db, "out", T0 + HOUR)
    r = must(db, "out")
    assert (r["failed_count"], r["first_failure_at"], r["locked_until"]) == (
        1,
        text(T0 + HOUR),
        None,
    )


def test_window_runs_from_the_first_failure_not_the_last(db: sqlite3.Connection) -> None:
    for minutes in (0, 40, 50, 55):
        fail(db, "b", T0 + timedelta(minutes=minutes))
    fail(db, "b", T0 + HOUR)
    assert must(db, "b")["failed_count"] == 1


def test_four_failures_then_one_at_61_minutes_restarts(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 4)
    fail(db, "b", T0 + timedelta(minutes=61))
    r = must(db, "b")
    assert (r["failed_count"], r["locked_until"]) == (1, None)


def test_buckets_are_independent(db: sqlite3.Connection) -> None:
    fail(db, "a", T0, 5)
    assert attempts.count(db, "b", now=T0) is not None
    assert must(db, "b")["failed_count"] == 1
    assert must(db, "a")["failed_count"] == 5


def test_take_back_leaves_the_count_as_before(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 2)
    before = tuple(must(db, "b"))
    receipt = fail(db, "b", T0 + timedelta(minutes=1))[0]
    take_back(db, receipt)
    assert tuple(must(db, "b")) == before


def test_take_back_of_the_only_attempt_deletes_the_row(db: sqlite3.Connection) -> None:
    receipt = fail(db, "b", T0)[0]
    take_back(db, receipt)
    assert row(db, "b") is None


def test_take_back_after_the_window_restarted_changes_nothing(db: sqlite3.Connection) -> None:
    old = fail(db, "b", T0, 2)[1]
    fail(db, "b", T0 + HOUR)  # restarts: new first_failure_at
    before = tuple(must(db, "b"))
    take_back(db, old)
    assert tuple(must(db, "b")) == before


def test_stale_take_back_leaves_a_new_locked_window_locked(db: sqlite3.Connection) -> None:
    old = fail(db, "b", T0, 2)[1]
    fail(db, "b", T0 + HOUR, 5)
    before = snap(db, "b")
    take_back(db, old)
    assert snap(db, "b") == before
    assert must(db, "b")["failed_count"] == 5


def test_take_back_touches_only_its_own_bucket(db: sqlite3.Connection) -> None:
    receipt = fail(db, "a", T0)[0]
    fail(db, "b", T0, 2)
    take_back(db, receipt)
    assert must(db, "b")["failed_count"] == 2


def test_count_in_needs_an_open_transaction(db: sqlite3.Connection) -> None:
    with pytest.raises(StoreError):
        attempts.count_in(db, "b", now=T0)
    assert row(db, "b") is None


def test_count_in_joins_the_callers_transaction(db: sqlite3.Connection) -> None:
    with write_transaction(db):
        receipt = attempts.count_in(db, "b", now=T0)
        assert receipt is not None and db.in_transaction
    assert must(db, "b")["failed_count"] == 1


@pytest.mark.parametrize("existing", [0, 2])
def test_an_exception_in_the_callers_transaction_leaves_the_bucket_as_it_was(
    db: sqlite3.Connection, existing: int
) -> None:
    if existing:
        fail(db, "b", T0, existing)
    before = snap(db, "b")
    with pytest.raises(ZeroDivisionError), write_transaction(db):
        attempts.count_in(db, "b", now=T0 + timedelta(minutes=1))
        raise ZeroDivisionError
    assert snap(db, "b") == before


def test_count_in_locks_at_the_fifth_and_refuses_without_ending_the_transaction(
    db: sqlite3.Connection,
) -> None:
    with write_transaction(db):
        got = [attempts.count_in(db, "b", now=T0 + i * US) for i in range(5)]
        assert all(g is not None for g in got)
        assert must(db, "b")["locked_until"] == text(T0 + 4 * US + HOUR)
        before = snap(db, "b")
        assert attempts.count_in(db, "b", now=T0 + 5 * US) is None
        assert db.in_transaction
        assert snap(db, "b") == before
    assert snap(db, "b") == before


def test_count_in_restarts_an_ended_window(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 4)
    with write_transaction(db):
        assert attempts.count_in(db, "b", now=T0 + HOUR) is not None
    r = must(db, "b")
    assert (r["failed_count"], r["first_failure_at"], r["locked_until"]) == (
        1,
        text(T0 + HOUR),
        None,
    )


@pytest.mark.parametrize("locked", [False, True])
def test_count_in_prunes_stale_rows_also_for_a_locked_bucket(
    db: sqlite3.Connection, locked: bool
) -> None:
    fail(db, "b", T0, 5 if locked else 1)
    seed(db, "stale", T0 - 3 * HOUR, None)
    with write_transaction(db):
        got = attempts.count_in(db, "b", now=T0 + timedelta(minutes=1))
    assert (got is None) is locked
    assert row(db, "stale") is None


def test_take_back_in_stays_in_the_callers_transaction_and_rolls_back(
    db: sqlite3.Connection,
) -> None:
    receipt = fail(db, "b", T0, 3)[2]
    before = snap(db, "b")
    with pytest.raises(ZeroDivisionError), write_transaction(db):
        attempts.take_back_in(db, receipt)
        assert db.in_transaction
        assert must(db, "b")["failed_count"] == 2
        raise ZeroDivisionError
    assert snap(db, "b") == before


# ---- K1b.2: pruning ------------------------------------------------------------------------------


def seed(db: sqlite3.Connection, bucket: str, first: datetime, locked: datetime | None) -> None:
    db.execute(
        "INSERT INTO sign_in_attempts(bucket, failed_count, first_failure_at, locked_until)"
        " VALUES (?, 3, ?, ?)",
        (bucket, text(first), text(locked) if locked else None),
    )
    db.commit()


def buckets(db: sqlite3.Connection) -> set[str]:
    return {r[0] for r in db.execute("SELECT bucket FROM sign_in_attempts")}


def test_pruning_edges_without_a_lock(db: sqlite3.Connection) -> None:
    now = T0 + timedelta(hours=5)
    seed(db, "two-hours", now - 2 * HOUR, None)
    seed(db, "just-under", now - 2 * HOUR + US, None)
    seed(db, "an-hour", now - HOUR, None)
    attempts.count(db, "probe", now=now)
    assert buckets(db) == {"just-under", "an-hour", "probe"}


def test_pruning_edges_of_an_ended_lock(db: sqlite3.Connection) -> None:
    now = T0 + timedelta(hours=5)
    for age, name in ((2 * HOUR, "two"), (3 * HOUR, "three")):
        seed(db, f"{name}-ended-long-ago", now - age, now - HOUR)
        seed(db, f"{name}-ended-just-now", now - age, now - US)
        seed(db, f"{name}-ends-now", now - age, now)
        seed(db, f"{name}-still-locked", now - age, now + US)
    seed(db, "young-lock-ended", now - 2 * HOUR + US, now - US)
    attempts.count(db, "probe", now=now)
    assert buckets(db) == {"two-still-locked", "three-still-locked", "young-lock-ended", "probe"}


def test_pruning_also_runs_when_the_asked_bucket_is_locked(db: sqlite3.Connection) -> None:
    fail(db, "locked", T0, 5)
    seed(db, "stale", T0 - 3 * HOUR, None)
    assert attempts.count(db, "locked", now=T0 + timedelta(minutes=1)) is None
    assert buckets(db) == {"locked"}


def test_pruning_edge_holds_for_rows_this_module_wrote(db: sqlite3.Connection) -> None:
    for name, delta in (("zero-us", timedelta(0)), ("one-us-newer", US)):
        fail(db, name, T0 + delta)
    attempts.count(db, "probe", now=T0 + 2 * HOUR - US)
    assert buckets(db) == {"zero-us", "one-us-newer", "probe"}
    attempts.count(db, "probe2", now=T0 + 2 * HOUR)
    assert buckets(db) == {"one-us-newer", "probe", "probe2"}


def test_stored_times_order_as_times_do(db: sqlite3.Connection) -> None:
    fail(db, "zero", T0)
    fail(db, "one", T0 + US)
    fail(db, "two", T0 + 2 * US)
    fail(db, "next-second", T0 + timedelta(seconds=1))
    by_text = [
        r[0] for r in db.execute("SELECT bucket FROM sign_in_attempts ORDER BY first_failure_at")
    ]
    assert by_text == ["zero", "one", "two", "next-second"]


def collide(folder: Path, names: list[str], calls_each: int) -> dict[str, list[bool]]:
    """Five threads, each on its own connection opened first, meet at a barrier per bucket."""
    barrier = threading.Barrier(5)
    outcomes: dict[str, list[bool]] = {n: [] for n in names}
    mutex = threading.Lock()

    def job() -> None:
        conn = open_db(folder)
        try:
            barrier.wait(timeout=30)
            for name in names:
                barrier.wait(timeout=30)
                for _ in range(calls_each):
                    got = attempts.count(conn, name, now=T0)
                    with mutex:
                        outcomes[name].append(got is not None)
        except BaseException:
            barrier.abort()
            raise
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=5) as pool:
        for future in [pool.submit(job) for _ in range(5)]:
            future.result(timeout=120)  # re-raises a failure from its thread
    return outcomes


@pytest.mark.parametrize("calls_each", [1, 2])
def test_five_threads_lose_no_count_and_none_gets_past_the_lock(
    folder: Path, db: sqlite3.Connection, calls_each: int
) -> None:
    names = [f"b{i}" for i in range(40)]
    outcomes = collide(folder, names, calls_each)
    for name in names:
        r = must(db, name)
        assert (r["failed_count"], r["locked_until"]) == (5, text(T0 + HOUR))
        assert outcomes[name].count(True) == 5
        assert outcomes[name].count(False) == 5 * calls_each - 5


# ---- K1b.5: a correct attempt is taken back before and after the lock ----------------------------


def test_take_back_after_the_lock_clears_it_when_fewer_than_five_remain(
    db: sqlite3.Connection,
) -> None:
    fail(db, "b", T0, 3)
    fourth = fail(db, "b", T0 + timedelta(seconds=1))[0]
    assert must(db, "b")["failed_count"] == 4
    fail(db, "b", T0 + timedelta(seconds=2))
    assert must(db, "b")["locked_until"] is not None
    take_back(db, fourth)
    r = must(db, "b")
    assert (r["failed_count"], r["locked_until"]) == (4, None)
    assert attempts.count(db, "b", now=T0 + timedelta(seconds=3)) is not None  # judged, not refused


def test_without_the_take_back_the_fifth_stays_locked(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 5)
    r = must(db, "b")
    assert (r["failed_count"], r["locked_until"]) == (5, text(T0 + HOUR))
    assert attempts.count(db, "b", now=T0 + timedelta(seconds=3)) is None


def test_take_back_before_the_lock_leaves_four_and_no_lock(db: sqlite3.Connection) -> None:
    fail(db, "b", T0, 3)
    fourth = fail(db, "b", T0 + timedelta(seconds=1))[0]
    take_back(db, fourth)
    assert must(db, "b")["failed_count"] == 3
    fail(db, "b", T0 + timedelta(seconds=2))
    r = must(db, "b")
    assert (r["failed_count"], r["locked_until"]) == (4, None)
