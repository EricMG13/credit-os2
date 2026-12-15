"""Wrong-attempt counting for sign-in: count before judging, take the count back on a match.

Every time in `sign_in_attempts` is UTC text with microseconds, so comparing the text compares
the instants and pruning is one `DELETE`.
"""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from deploy_workflow.accounts.store import StoreError, utc_text, write_transaction

LOCK_AFTER = 5
WINDOW = timedelta(hours=1)
LOCK_FOR = timedelta(hours=1)


@dataclass(frozen=True)
class Receipt:
    bucket: str
    first_failure_at: str


def _key(email_key: str) -> str:
    return hashlib.sha256(email_key.encode()).hexdigest()


def new_bucket(email_key: str) -> str:
    return f"p:new:{_key(email_key)}"


def invite_bucket(email_key: str) -> str:
    return f"i:{_key(email_key)}"


def _utc(at: datetime) -> datetime:
    """The instant in UTC; a clock without a time zone is refused."""
    utc_text(at)
    return at.astimezone(UTC)


def _stamp(at: datetime) -> str:
    """Stored text of a UTC instant, so comparing the text compares the instants."""
    return at.isoformat(timespec="microseconds")


def _need_transaction(db: sqlite3.Connection, what: str) -> None:
    if not db.in_transaction:
        raise StoreError(f"{what} needs an open write transaction")


def count(db: sqlite3.Connection, bucket: str, *, now: datetime) -> Receipt | None:
    """Count one attempt in its own transaction; None when the bucket is locked."""
    moment = _utc(now)
    with write_transaction(db):
        return count_in(db, bucket, now=moment)


def count_in(db: sqlite3.Connection, bucket: str, *, now: datetime) -> Receipt | None:
    """Count one attempt inside the caller's write transaction; None when locked."""
    _need_transaction(db, "counting an attempt")
    moment = _utc(now)
    at = _stamp(moment)
    # A row is dead once its window and any lock are over; two windows leaves a margin.
    db.execute(
        "DELETE FROM sign_in_attempts WHERE first_failure_at <= ?"
        " AND (locked_until IS NULL OR locked_until <= ?)",
        (_stamp(moment - 2 * WINDOW), at),
    )
    found = db.execute(
        "SELECT failed_count, first_failure_at, locked_until FROM sign_in_attempts WHERE bucket=?",
        (bucket,),
    ).fetchone()
    if found is not None and found["locked_until"] is not None:
        if found["locked_until"] > at:
            return None
        found = None  # the lock has ended: a new window
    if found is None or found["first_failure_at"] <= _stamp(moment - WINDOW):
        db.execute(
            "INSERT OR REPLACE INTO sign_in_attempts(bucket, failed_count, first_failure_at,"
            " locked_until) VALUES (?, 1, ?, NULL)",
            (bucket, at),
        )
        return Receipt(bucket, at)
    failed = int(found["failed_count"]) + 1
    locked = _stamp(moment + LOCK_FOR) if failed >= LOCK_AFTER else None
    db.execute(
        "UPDATE sign_in_attempts SET failed_count=?, locked_until=? WHERE bucket=?",
        (failed, locked, bucket),
    )
    return Receipt(bucket, found["first_failure_at"])


def take_back_in(db: sqlite3.Connection, receipt: Receipt) -> None:
    """Give back one counted attempt, in the caller's transaction, if its window still stands."""
    _need_transaction(db, "taking back an attempt")
    found = db.execute(
        "SELECT failed_count FROM sign_in_attempts WHERE bucket=? AND first_failure_at=?",
        (receipt.bucket, receipt.first_failure_at),
    ).fetchone()
    if found is None:
        return
    left = int(found["failed_count"]) - 1
    if left < 1:
        db.execute("DELETE FROM sign_in_attempts WHERE bucket=?", (receipt.bucket,))
        return
    db.execute(
        "UPDATE sign_in_attempts SET failed_count=?,"
        " locked_until=CASE WHEN ? < ? THEN NULL ELSE locked_until END WHERE bucket=?",
        (left, left, LOCK_AFTER, receipt.bucket),
    )
