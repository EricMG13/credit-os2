"""Session tokens: minted at sign-in, stored only as a SHA-256 hash, valid for 30 days."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from deploy_workflow.accounts.store import (
    Account,
    Missing,
    StoreError,
    _account,
    account_by_id,
    utc_text,
    write_transaction,
)

SESSION_LENGTH = timedelta(days=30)
REFRESH_AFTER = timedelta(hours=1)  # a session in use is extended at most once in this time
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)  # 32 random bytes, URL-safe base64
OPAQUE_SESSION_ID = re.compile(r"[0-9a-f]{32}")


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _mint_locked(db: sqlite3.Connection, account_id: int, *, now: datetime) -> str:
    """Insert a new session row while the caller holds the account store write lock."""
    utc_text(now)  # rejects a naive time
    start = now.astimezone(UTC)
    created = utc_text(start)
    expires = utc_text(start + SESSION_LENGTH)
    token = secrets.token_urlsafe(32)
    account = account_by_id(db, account_id)
    if account is None:
        raise Missing(f"no account {account_id}")
    if account.disabled:
        raise StoreError("a disabled account cannot sign in")
    db.execute(
        "INSERT INTO sessions(token_hash, account_id, created_at, last_used_at, expires_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (_hash(token), account_id, created, created, expires),
    )
    return token


def mint_session(db: sqlite3.Connection, account_id: int, *, now: datetime) -> str:
    """Start a session for an enabled account and return its token (never stored as is)."""
    utc_text(now)  # rejects a naive time
    with write_transaction(db):
        return _mint_locked(db, account_id, now=now)


def session_account(db: sqlite3.Connection, token: str, *, now: datetime) -> Account | None:
    """The enabled account a live token belongs to, else None. Writes nothing."""
    utc_text(now)  # rejects a naive time
    if not TOKEN.fullmatch(token):
        return None
    # Read the account and session from the same snapshot of the store.
    row = db.execute(
        "SELECT a.*, s.expires_at FROM sessions AS s JOIN accounts AS a ON a.id=s.account_id "
        "WHERE s.token_hash=? AND a.disabled=0 AND s.expires_at != s.created_at",
        (_hash(token),),
    ).fetchone()
    if row is None or now >= datetime.fromisoformat(str(row["expires_at"])):
        return None
    return _account(row)


def _is_due(last_used_at: object, now: datetime) -> bool:
    """The one rule: a session last used ``REFRESH_AFTER`` or more ago is due for a refresh."""
    return now - datetime.fromisoformat(str(last_used_at)) >= REFRESH_AFTER


def refresh_due(db: sqlite3.Connection, token: str, *, now: datetime) -> bool:
    """Whether ``token`` names a live session whose last use is ``REFRESH_AFTER`` or more ago. A
    read: it writes and locks nothing, and an unknown, revoked, expired or disabled-account session
    means not due. ``refresh`` decides for itself, under the write lock, whether the session may be
    extended."""
    utc_text(now)  # rejects a naive time
    if not TOKEN.fullmatch(token):
        return False
    row = db.execute(
        "SELECT s.last_used_at, s.expires_at FROM sessions AS s"
        " JOIN accounts AS a ON a.id=s.account_id"
        " WHERE s.token_hash=? AND a.disabled=0 AND s.expires_at != s.created_at",
        (_hash(token),),
    ).fetchone()
    if row is None or datetime.fromisoformat(str(row["expires_at"])) <= now:
        return False
    return _is_due(row["last_used_at"], now)


def refresh(db: sqlite3.Connection, token: str, *, now: datetime) -> bool:
    """Extend a live session that was last used ``REFRESH_AFTER`` or more ago; True when it wrote.

    The write lock is taken first and the row read under it, so a session revoked or an account
    disabled by another connection a moment before is not revived. A live session used more
    recently, an expired or revoked one, a disabled account and an unknown token write nothing.
    ``session_account`` stays read-only."""
    utc_text(now)  # rejects a naive time
    if not TOKEN.fullmatch(token):
        return False
    with write_transaction(db):
        row = db.execute(
            "SELECT s.created_at, s.last_used_at, s.expires_at FROM sessions AS s"
            " JOIN accounts AS a ON a.id=s.account_id WHERE s.token_hash=? AND a.disabled=0",
            (_hash(token),),
        ).fetchone()
        if row is None or row["expires_at"] == row["created_at"]:
            return False  # no session, a disabled account, or a revoked row
        if now >= datetime.fromisoformat(row["expires_at"]):
            return False
        if not _is_due(row["last_used_at"], now):
            return False
        start = now.astimezone(UTC)
        db.execute(
            "UPDATE sessions SET last_used_at=?, expires_at=? WHERE token_hash=?",
            (utc_text(start), utc_text(start + SESSION_LENGTH), _hash(token)),
        )
        return True


def _delete_locked(db: sqlite3.Connection, token: str) -> None:
    """Delete the token's session while the caller holds the account store write lock."""
    if not TOKEN.fullmatch(token):
        return
    db.execute("DELETE FROM sessions WHERE token_hash=?", (_hash(token),))


def end_session(db: sqlite3.Connection, token: str) -> None:
    """Delete the token's session, if there is one."""
    if not TOKEN.fullmatch(token):
        return
    with write_transaction(db):
        _delete_locked(db, token)


def _opaque_id(token_hash: str, key: bytes) -> str:
    return hmac.new(key, token_hash.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def list_active_sessions(
    db: sqlite3.Connection, *, hmac_key: bytes, now: datetime | None = None
) -> list[dict[str, object]]:
    """Project enabled accounts' live sessions without exposing their credential hashes."""
    if not hmac_key:
        raise ValueError("hmac_key must be non-empty")
    current = utc_text(datetime.now(UTC) if now is None else now)
    rows = db.execute(
        """SELECT s.token_hash, s.account_id, s.created_at, s.expires_at
           FROM sessions AS s JOIN accounts AS a ON a.id = s.account_id
           WHERE a.disabled = 0 AND s.expires_at > ? AND s.expires_at != s.created_at
           ORDER BY s.created_at DESC, s.account_id""",
        (current,),
    )
    return [
        {
            "id": _opaque_id(token_hash, hmac_key),
            "user_id": account_id,
            "created_at": created_at,
            "expires_at": expires_at,
        }
        for token_hash, account_id, created_at, expires_at in rows
    ]


def revoke_session_by_opaque_id(db: sqlite3.Connection, opaque_id: str, *, hmac_key: bytes) -> bool:
    """Resolve and delete one session under the account store's write lock."""
    if not hmac_key:
        raise ValueError("hmac_key must be non-empty")
    if OPAQUE_SESSION_ID.fullmatch(opaque_id) is None:
        return False
    with write_transaction(db):
        matched_hash: str | None = None
        with closing(db.execute("SELECT token_hash FROM sessions")) as rows:
            for (token_hash,) in rows:
                matches = hmac.compare_digest(_opaque_id(token_hash, hmac_key), opaque_id)
                if matches and matched_hash is None:
                    matched_hash = token_hash
        if matched_hash is None:
            return False
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (matched_hash,))
        return True
