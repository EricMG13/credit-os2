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


class PasscodeTooShort(StoreError):
    """The passcode has fewer than `MIN_LENGTH` characters."""


class PasscodeTooLong(StoreError):
    """The passcode has more than `MAX_LENGTH` characters."""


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

    PasscodeTooShort, PasscodeTooLong, or a plain StoreError for text that is not valid. Call it
    before taking any write lock.
    """
    if len(passcode) < MIN_LENGTH:
        raise PasscodeTooShort(f"a passcode needs at least {MIN_LENGTH} characters")
    if len(passcode) > MAX_LENGTH:
        raise PasscodeTooLong(f"a passcode may have at most {MAX_LENGTH} characters")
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
    """Give an account a fresh salt and the hash of `passcode`, and end any invite it still has.

    StoreError for a passcode outside the rule, Missing for an unknown account. The hash is made
    before the write lock is taken.
    """
    utc_text(now)  # a clock without a zone is refused before any hashing
    prepared = prepare_passcode(passcode)
    with write_transaction(db):
        write_passcode_in(db, account_id, prepared, now=now)
        db.execute("DELETE FROM invites WHERE account_id=?", (account_id,))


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


_NOT_A_PASSCODE = "!" * (MIN_LENGTH - 1)  # one short of the rule, so no real passcode is this text


@dataclass
class PendingSignIn:
    """What `begin_sign_in` read: the account (None when there is nothing to check), the stored
    hash and salt (the dummy ones then) and the receipt for taking this attempt's count back.
    `matched` is None until `judge_sign_in` judges it (once), then True or False; `finish_sign_in`
    needs True and sets it False again once its transaction has completed.

    `account_id` tells whether the email exists: a caller never logs it, sends it or branches on it.
    """

    account_id: int | None = field(repr=False)
    passcode_hash: bytes = field(repr=False)
    passcode_salt: bytes = field(repr=False)
    receipt: attempts.Receipt = field(repr=False)
    matched: bool | None = field(default=None, init=False, repr=False)
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )


def knows_browser(db: sqlite3.Connection, email_key: str, device: str) -> bool:
    """Whether `device` belongs to the account with this email key. One read; writes nothing."""
    return attempts.known_device_of(db, email_key, device)


def begin_sign_in(
    db: sqlite3.Connection, email_key: str, *, device: str | None = None, now: datetime
) -> PendingSignIn | None:
    """Step 1: count one attempt in its own transaction, then say what to check.

    The count goes to this browser's bucket when `device` is one of the account's, else to the
    new-browser bucket of the email. None only when that bucket is locked. With nothing to check
    (unknown email, disabled account, no passcode) the answer is still a `PendingSignIn`, judged
    against a dummy salt and never True.
    """
    with write_transaction(db):
        row = db.execute(
            "SELECT id, disabled, passcode_hash, passcode_salt FROM accounts WHERE email_key=?",
            (email_key,),
        ).fetchone()
        account_id = 0 if row is None else int(row["id"])
        known = device is not None and attempts.known_device(db, account_id, device)
        bucket = (
            attempts.device_bucket(device) if known and device else attempts.new_bucket(email_key)
        )
        receipt = attempts.count_in(db, bucket, now=now)
    if receipt is None:
        return None
    if row is None or bool(row["disabled"]) or row["passcode_hash"] is None:
        return PendingSignIn(None, DUMMY_HASH, DUMMY_SALT, receipt)
    return PendingSignIn(account_id, row["passcode_hash"], row["passcode_salt"], receipt)


def judge_sign_in(pending: PendingSignIn, typed: str) -> bool:
    """Step 2: exactly one scrypt, whatever was typed; no transaction. True only for a match.

    Text outside the passcode rule (too short or long, a lone surrogate) is a wrong passcode. A
    `pending` is judged once: StoreError for a second judge. It is set to not matched before
    anything that can raise, so a judge that raises leaves it unable to finish.
    """
    with pending._lock:
        if pending.matched is not None:
            raise StoreError("this sign-in was already judged")
        pending.matched = False
        in_rule = MIN_LENGTH <= len(typed) <= MAX_LENGTH and is_text(typed)
        digest = hash_passcode(typed if in_rule else _NOT_A_PASSCODE, pending.passcode_salt)
        same = hmac.compare_digest(digest, pending.passcode_hash)
        verdict = same and in_rule and pending.account_id is not None
        pending.matched = verdict
        return verdict


def finish_sign_in(
    db: sqlite3.Connection,
    pending: PendingSignIn,
    *,
    now: datetime,
    old_session: str | None = None,
    device: str | None = None,
) -> SignedIn | None:
    """Step 3, only after `judge_sign_in` said True: sign in, in one transaction.

    None, with nothing written and the count kept, when the account is gone or disabled or no
    longer holds the hash and salt that were judged. An exception rolls everything back.

    `now` is read just before this call. Call it once, only after `judge_sign_in` said True; retry
    it only after it raised. Once the transaction has completed, with a result or with None, the
    `pending` can never finish again. StoreError when `judge_sign_in` did not say True for this
    `pending`, or when it has already finished.
    """
    utc_text(now)  # a clock without a zone is refused before anything is read or written
    with pending._lock:
        if pending.matched is not True or pending.account_id is None:
            raise StoreError("a sign-in needs a passcode that matched")
        account_id = pending.account_id
        pending.matched = False
    committed = False
    try:
        with write_transaction(db):
            signed: SignedIn | None = None
            if _still_signable(db, pending, account_id):
                attempts.take_back_in(db, pending.receipt)
                signed = start_session_in(
                    db, account_id, now=now, old_session=old_session, device=device
                )
        committed = True
    finally:
        if not committed:
            with pending._lock:
                pending.matched = True
    return signed


def _still_signable(db: sqlite3.Connection, pending: PendingSignIn, account_id: int) -> bool:
    """Inside the write lock: the account is enabled and holds the judged hash and salt."""
    row = db.execute(
        "SELECT disabled, passcode_hash, passcode_salt FROM accounts WHERE id=?", (account_id,)
    ).fetchone()
    return not (
        row is None
        or bool(row["disabled"])
        or row["passcode_hash"] is None
        or not hmac.compare_digest(row["passcode_hash"], pending.passcode_hash)
        or not hmac.compare_digest(row["passcode_salt"], pending.passcode_salt)
    )
