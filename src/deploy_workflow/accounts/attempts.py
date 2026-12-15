"""Wrong-attempt counting for sign-in: count before judging, take the count back on a match.

Every time in `sign_in_attempts` is UTC text with microseconds, so comparing the text compares
the instants and pruning is one `DELETE`.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import threading
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from deploy_workflow.accounts.store import StoreError, utc_text, write_transaction

LOCK_AFTER = 5
WINDOW = timedelta(hours=1)
LOCK_FOR = timedelta(hours=1)
KEPT_DEVICES = 10
_TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]{43}")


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


def _device_bucket(token_hash: str) -> str:
    return f"p:dev:{token_hash}"


def device_bucket(token: str) -> str:
    return _device_bucket(_key(token))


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


def clear_in(db: sqlite3.Connection, *buckets: str) -> None:
    """Delete the named buckets inside the caller's write transaction."""
    _need_transaction(db, "clearing attempts")
    for bucket in buckets:
        db.execute("DELETE FROM sign_in_attempts WHERE bucket=?", (bucket,))


def mint_device_in(db: sqlite3.Connection, account_id: int, *, now: datetime) -> str:
    """Remember a new browser for the account and return its token, once.

    Only the token's SHA-256 is stored. The account keeps this device and the nine newest others
    by instant; an evicted device's `p:dev` row is left to pruning.
    """
    _need_transaction(db, "remembering a browser")
    created = utc_text(now)
    token = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO devices(token_hash, account_id, created_at) VALUES (?, ?, ?)",
        (_key(token), account_id, created),
    )
    others = [
        (datetime.fromisoformat(r["created_at"]), r["token_hash"])
        for r in db.execute(
            "SELECT token_hash, created_at FROM devices WHERE account_id=? AND token_hash<>?",
            (account_id, _key(token)),
        )
    ]
    others.sort(reverse=True)
    for _, old in others[KEPT_DEVICES - 1 :]:
        db.execute("DELETE FROM devices WHERE token_hash=?", (old,))
    return token


def known_device(db: sqlite3.Connection, account_id: int, token: str) -> bool:
    if _TOKEN_SHAPE.fullmatch(token) is None:
        return False
    found = db.execute(
        "SELECT 1 FROM devices WHERE token_hash=? AND account_id=?", (_key(token), account_id)
    ).fetchone()
    return found is not None


def known_device_of(db: sqlite3.Connection, email_key: str, token: str) -> bool:
    """Whether `token` is a device of the account with this sign-in email key: one read."""
    if _TOKEN_SHAPE.fullmatch(token) is None:
        return False
    found = db.execute(
        "SELECT 1 FROM devices AS d JOIN accounts AS a ON a.id=d.account_id"
        " WHERE d.token_hash=? AND a.email_key=?",
        (_key(token), email_key),
    ).fetchone()
    return found is not None


def forget_in(db: sqlite3.Connection, account_id: int) -> None:
    """Drop the account's devices and their `p:dev` rows, inside the caller's transaction."""
    _need_transaction(db, "forgetting browsers")
    hashes = [
        r[0] for r in db.execute("SELECT token_hash FROM devices WHERE account_id=?", (account_id,))
    ]
    for token_hash in hashes:
        db.execute("DELETE FROM sign_in_attempts WHERE bucket=?", (_device_bucket(token_hash),))
    db.execute("DELETE FROM devices WHERE account_id=?", (account_id,))


class MinuteLimit:
    """A sliding minute: at most `limit` admissions in any 60 seconds, safe across threads."""

    def __init__(self, limit: int = 30) -> None:
        self._limit = limit
        self._seen: deque[datetime] = deque()
        self._lock = threading.Lock()

    def admit(self, now: datetime) -> bool:
        moment = _utc(now)
        with self._lock:
            while self._seen and moment - self._seen[0] >= timedelta(minutes=1):
                self._seen.popleft()
            if len(self._seen) >= self._limit:
                return False
            self._seen.append(moment)
            return True
