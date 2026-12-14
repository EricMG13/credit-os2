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
from datetime import datetime

from deploy_workflow.accounts.store import Missing, StoreError, utc_text, write_transaction

MIN_LENGTH = 12
MAX_LENGTH = 1024
EMAIL_LIMIT = 254
HASH_PLACES = 4  # 4 x 16 MiB of scrypt memory, plus headroom: the spec's 64 MB

SALT_BYTES = 16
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


def set_passcode(db: sqlite3.Connection, account_id: int, passcode: str, *, now: datetime) -> None:
    """Give an account a fresh salt and the hash of `passcode`.

    StoreError for a passcode outside the rule, Missing for an unknown account. The hash is made
    before the write lock is taken. Sessions, invites and devices are not touched here.
    """
    if len(passcode) < MIN_LENGTH:
        raise StoreError(f"a passcode needs at least {MIN_LENGTH} characters")
    if len(passcode) > MAX_LENGTH:
        raise StoreError(f"a passcode may have at most {MAX_LENGTH} characters")
    if not is_text(passcode):
        raise StoreError("a passcode must be valid text")
    set_at = utc_text(now)
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hash_passcode(passcode, salt)
    with write_transaction(db):
        cursor = db.execute(
            "UPDATE accounts SET passcode_hash=?, passcode_salt=?, passcode_set_at=? WHERE id=?",
            (digest, salt, set_at, account_id),
        )
        if cursor.rowcount == 0:
            raise Missing(f"no account {account_id}")
