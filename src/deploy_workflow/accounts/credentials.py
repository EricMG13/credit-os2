"""Hashing, email and passcode rules for personal passcodes.

Standard library plus the account store. The scrypt and text helpers moved here from
`passcodes.py` unchanged. At most four hashes run at once in the process, through the one helper
`hash_passcode`; the place is given back whether the hash returns or raises. No passcode, hash or
salt is ever put in a message, log line or `repr` here.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import datetime

from deploy_workflow.accounts import attempts, sessions
from deploy_workflow.accounts.store import (
    Account,
    Missing,
    StoreError,
    account_by_id,
    utc_text,
    write_transaction,
)

MIN_LENGTH = 12
MAX_LENGTH = 1024
EMAIL_LIMIT = 254
HASH_PLACES = 4  # 4 x 16 MiB of scrypt memory, plus headroom: the spec's 64 MB

SALT_BYTES = 16
DUMMY_SALT = secrets.token_bytes(SALT_BYTES)  # judged against when there is nothing to check
DUMMY_HASH = bytes(64)
_SCRYPT = {"n": 2**14, "r": 8, "p": 5, "dklen": 64, "maxmem": 64 * 1024 * 1024}
_EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_places = threading.BoundedSemaphore(HASH_PLACES)


def normalise_email(text: str) -> str | None:
    """The sign-in key of an email: trimmed of spaces, lower-cased; None when it is outside the
    grammar (ASCII, at most 254 characters, `local@label(.label)+`)."""
    trimmed = text.strip(" ")
    if not trimmed.isascii() or len(trimmed) > EMAIL_LIMIT or _EMAIL.fullmatch(trimmed) is None:
        return None
    return trimmed.lower()


def is_text(passcode: str) -> bool:
    """False for a str that cannot be encoded as UTF-8 (a lone surrogate)."""
    try:
        passcode.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def hash_passcode(passcode: str, salt: bytes) -> bytes:
    """One scrypt, waiting for one of the four places; the place is released if it raises."""
    if not is_text(passcode):
        raise StoreError("a passcode must be valid text")
    with _places:
        return hashlib.scrypt(passcode.encode("utf-8"), salt=salt, **_SCRYPT)


def check_passcode(passcode: str, stored_hash: bytes, salt: bytes) -> bool:
    """Whether `passcode` hashes to `stored_hash` under `salt`, compared in constant time."""
    return hmac.compare_digest(hash_passcode(passcode, salt), stored_hash)


@dataclass(frozen=True)
class PasscodeHash:
    """A passcode's salt and scrypt hash, made by `prepare_passcode` and never shown."""

    digest: bytes = field(repr=False)
    salt: bytes = field(repr=False)


@dataclass(frozen=True)
class SignedIn:
    """A completed sign-in: the account, its new session token and the new device token, if any."""

    account: Account = field(repr=False)
    session: str = field(repr=False)
    device: str | None = field(repr=False)


def prepare_passcode(passcode: str) -> PasscodeHash:
    """Check the passcode rule, then make a fresh salt and the hash. Touches no store.

    StoreError for a passcode outside the rule. Call it before taking any write lock.
    """
    if len(passcode) < MIN_LENGTH:
        raise StoreError(f"a passcode needs at least {MIN_LENGTH} characters")
    if len(passcode) > MAX_LENGTH:
        raise StoreError(f"a passcode may have at most {MAX_LENGTH} characters")
    if not is_text(passcode):
        raise StoreError("a passcode must be valid text")
    salt = secrets.token_bytes(SALT_BYTES)
    return PasscodeHash(hash_passcode(passcode, salt), salt)


def write_passcode_in(
    db: sqlite3.Connection, account_id: int, prepared: PasscodeHash, *, now: datetime
) -> None:
    """Store a prepared passcode inside the caller's write transaction; Missing for no account.

    Sessions, invites and devices are not touched here.
    """
    if not db.in_transaction:
        raise StoreError("writing a passcode needs an open write transaction")
    cursor = db.execute(
        "UPDATE accounts SET passcode_hash=?, passcode_salt=?, passcode_set_at=? WHERE id=?",
        (prepared.digest, prepared.salt, utc_text(now), account_id),
    )
    if cursor.rowcount == 0:
        raise Missing(f"no account {account_id}")


def set_passcode(db: sqlite3.Connection, account_id: int, passcode: str, *, now: datetime) -> None:
    """Give an account a fresh salt and the hash of `passcode`.

    StoreError for a passcode outside the rule, Missing for an unknown account. The hash is made
    before the write lock is taken.
    """
    utc_text(now)  # a clock without a zone is refused before any hashing
    prepared = prepare_passcode(passcode)
    with write_transaction(db):
        write_passcode_in(db, account_id, prepared, now=now)


def start_session_in(
    db: sqlite3.Connection,
    account_id: int,
    *,
    now: datetime,
    old_session: str | None,
    device: str | None,
) -> SignedIn:
    """Sign an account in, inside the caller's write transaction.

    Deletes the session the browser held, makes a new one, and makes a new device unless
    `device` is already one of this account's (no device sent: `known_device` is not called).
    """
    if not db.in_transaction:
        raise StoreError("signing in needs an open write transaction")
    if old_session is not None:
        sessions._delete_locked(db, old_session)
    token = sessions._mint_locked(db, account_id, now=now)
    known = device is not None and attempts.known_device(db, account_id, device)
    new_device = None if known else attempts.mint_device_in(db, account_id, now=now)
    account = account_by_id(db, account_id)
    if account is None:
        raise Missing(f"no account {account_id}")
    return SignedIn(account, token, new_device)
