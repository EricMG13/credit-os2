"""Invite codes: an Admin makes an account and gets a code shown once; the person redeems it.

Redemption is three steps so that no scrypt runs under the write lock: `begin` counts the attempt
and reads what to check, `judge` hashes what was typed, `finish` (only after a match) does all the
writing in one transaction. No code, hash, salt, token or email is put in a message, log line or
`repr` here.
"""

from __future__ import annotations

import hmac
import secrets
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from deploy_workflow.accounts import attempts, credentials, store

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LENGTH = 12
VALID_FOR = timedelta(days=7)
_READ_AS = str.maketrans({"O": "0", "I": "1", "L": "1"})
_NOT_A_CODE = "!" * CODE_LENGTH  # hashed in place of a malformed code; never a match
_DUMMY_SALT = credentials.DUMMY_SALT
_DUMMY_HASH = credentials.DUMMY_HASH


class InvalidName(store.StoreError):
    """The name is empty or longer than a display name may be."""


class InvalidEmail(store.StoreError):
    """The email is outside the sign-in grammar."""


class EmailInUse(store.StoreError):
    """An account, enabled or not, already holds this email."""


class ResetYourself(store.StoreError):
    """An Admin may not reset their own passcode."""


class AccountDisabled(store.StoreError):
    """A disabled account cannot be reset."""


class EmailUnusable(store.StoreError):
    """The account has no usable sign-in email, so there is nothing to invite."""


@dataclass(frozen=True)
class Invite:
    """A new invite: the printed code, shown once, and when it stops working.

    `expires_at` is a `datetime`; the account list's `invite_expires_at` is the stored text of the
    same moment.
    """

    code: str = field(repr=False)
    expires_at: datetime


@dataclass(frozen=True)
class _NewInvite:
    """A made invite: the code to show once, its salt and hash and its two times."""

    code: str = field(repr=False)
    salt: bytes = field(repr=False)
    code_hash: bytes = field(repr=False)
    created: str
    expires: datetime


@dataclass
class PendingInvite:
    """What `begin` read: the account (None when there is nothing to check), the invite's hash and
    salt (the dummy ones then) and the receipt for taking this attempt's count back. `matched` is
    None until `judge` judges it (once), then True or False; `finish` needs True and sets it False
    again once its transaction has completed.

    `account_id` tells whether the email exists: a caller never logs it, sends it or branches on it.
    """

    account_id: int | None = field(repr=False)
    code_hash: bytes = field(repr=False)
    code_salt: bytes = field(repr=False)
    receipt: attempts.Receipt = field(repr=False)
    matched: bool | None = field(default=None, init=False, repr=False)
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False, compare=False
    )


def normalise_code(text: str) -> str | None:
    """The 12 characters a typed code stands for, or None when it is not a code."""
    if not text.isascii():
        return None
    squeezed = text.upper().replace(" ", "").replace("-", "").translate(_READ_AS)
    if len(squeezed) != CODE_LENGTH or any(ch not in ALPHABET for ch in squeezed):
        return None
    return squeezed


def print_code(code: str) -> str:
    return "-".join(code[i : i + 4] for i in range(0, CODE_LENGTH, 4))


def _check_name(name: str) -> str:
    cleaned = store._clean(name)
    if not cleaned or len(cleaned) > store.MAX_DISPLAY_NAME:
        raise InvalidName(f"a name needs 1 to {store.MAX_DISPLAY_NAME} printable characters")
    return cleaned


def _make_account(  # noqa: PLR0913 - one keyword per account field, as the interface fixes
    db: sqlite3.Connection,
    actor_id: int | None,
    *,
    name: str,
    email: str,
    profile_type: str,
    now: datetime,
    with_summary: bool = False,
) -> tuple[store.Account, Invite, dict[str, object] | None]:
    created = store.utc_text(now)
    cleaned = _check_name(name)
    shown = email.strip(" ")
    email_key = credentials.normalise_email(email)
    if email_key is None:
        raise InvalidEmail("the email is not a usable sign-in address")
    if profile_type not in store.PROFILE_TYPES:
        raise store.StoreError("unknown profile type")
    made = _make_invite(now)  # hashed before the write lock
    words = cleaned.split()
    with store.write_transaction(db):
        if actor_id is not None:
            store._require_enabled_admin(db, actor_id)
        if db.execute("SELECT 1 FROM accounts WHERE email_key=?", (email_key,)).fetchone():
            raise EmailInUse("an account already holds this email")
        cursor = db.execute(
            "INSERT INTO accounts(identity_key, display_name, email, email_key, given_name,"
            " family_name, profile_type, created_at, disabled) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)",
            (
                secrets.token_hex(16),
                store._display_name(db, cleaned, shown),
                shown,
                email_key,
                words[0] if len(words) >= 2 else None,
                words[-1] if len(words) >= 2 else None,
                profile_type,
                created,
            ),
        )
        account = store.account_by_id(db, _row_id(cursor))
        if account is None:
            raise store.StoreError("the new account could not be read back")
        _store_invite(db, account.id, made)
        attempts.clear_in(db, attempts.invite_bucket(email_key), attempts.new_bucket(email_key))
        summary: dict[str, object] | None = None
        if with_summary:
            summary = store.account_summary(db, account.id, states_at=now)
            if summary is None:
                raise store.StoreError("the new account could not be read back")
    return account, Invite(print_code(made.code), made.expires), summary


def _make_invite(now: datetime) -> _NewInvite:
    """A fresh code with its salt and hash, made outside any transaction."""
    created = store.utc_text(now)  # a clock without a zone is refused before any hashing
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    salt = secrets.token_bytes(credentials.SALT_BYTES)
    return _NewInvite(
        code,
        salt,
        credentials.hash_passcode(code, salt),
        created,
        now.astimezone(UTC) + VALID_FOR,
    )


def _store_invite(db: sqlite3.Connection, account_id: int, made: _NewInvite) -> None:
    db.execute(
        "INSERT INTO invites(account_id, code_hash, code_salt, created_at, expires_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (account_id, made.code_hash, made.salt, made.created, store.utc_text(made.expires)),
    )


def _row_id(cursor: sqlite3.Cursor) -> int:
    if cursor.lastrowid is None:
        raise store.StoreError("the new account has no row id")
    return cursor.lastrowid


def create_account(
    db: sqlite3.Connection, *, name: str, email: str, profile_type: str, now: datetime
) -> tuple[store.Account, Invite]:
    """Make an invited account and its code, shown once. InvalidName, InvalidEmail, EmailInUse."""
    account, invite, _ = _make_account(
        db, None, name=name, email=email, profile_type=profile_type, now=now
    )
    return account, invite


def create_account_as_admin(  # noqa: PLR0913 - the interface is fixed: one keyword per field
    db: sqlite3.Connection,
    actor_id: int,
    *,
    name: str,
    email: str,
    profile_type: str,
    now: datetime,
) -> tuple[store.Account, Invite]:
    """`create_account` with the actor rechecked as an enabled Admin inside the transaction."""
    account, invite, _ = _make_account(
        db, actor_id, name=name, email=email, profile_type=profile_type, now=now
    )
    return account, invite


def create_account_summary_as_admin(  # noqa: PLR0913 - one keyword per field, matching above
    db: sqlite3.Connection,
    actor_id: int,
    *,
    name: str,
    email: str,
    profile_type: str,
    now: datetime,
) -> tuple[dict[str, object], Invite]:
    """`create_account_as_admin`, returning the Admin summary computed in the same transaction."""
    _, invite, summary = _make_account(
        db,
        actor_id,
        name=name,
        email=email,
        profile_type=profile_type,
        now=now,
        with_summary=True,
    )
    if summary is None:
        raise store.StoreError("the new account could not be read back")
    return summary, invite


def _reset_locked(db: sqlite3.Connection, account_id: int, made: _NewInvite) -> store.Account:
    """Inside the write lock: end everything the old passcode held and write the new invite."""
    account = store.account_by_id(db, account_id)
    if account is None:
        raise store.Missing(f"no account {account_id}")
    if account.disabled:
        raise AccountDisabled("a disabled account cannot be reset")
    if account.email_key is None:
        raise EmailUnusable("the account has no sign-in email")
    db.execute("DELETE FROM invites WHERE account_id=?", (account_id,))
    db.execute(
        "UPDATE accounts SET passcode_hash=NULL, passcode_salt=NULL, passcode_set_at=NULL"
        " WHERE id=?",
        (account_id,),
    )
    store._revoke_sessions(db, account_id)
    attempts.forget_in(db, account_id)
    attempts.clear_in(
        db, attempts.invite_bucket(account.email_key), attempts.new_bucket(account.email_key)
    )
    _store_invite(db, account_id, made)
    reset_account = store.account_by_id(db, account_id)
    if reset_account is None:
        raise store.Missing(f"no account {account_id}")
    return reset_account


def reset(
    db: sqlite3.Connection, account_id: int, *, now: datetime
) -> tuple[store.Account, Invite]:
    """Reset an account's passcode and give it a new invite. Missing, AccountDisabled,
    EmailUnusable; one transaction, so a failure changes nothing."""
    made = _make_invite(now)  # hashed before the write lock
    with store.write_transaction(db):
        account = _reset_locked(db, account_id, made)
    return account, Invite(print_code(made.code), made.expires)


def _reset_as_admin(
    db: sqlite3.Connection, actor_id: int, account_id: int, *, now: datetime
) -> tuple[store.Account, Invite, dict[str, object]]:
    made = _make_invite(now)
    with store.write_transaction(db):
        store._require_enabled_admin(db, actor_id)
        if actor_id == account_id:
            raise ResetYourself("an Admin may not reset their own passcode")
        account = _reset_locked(db, account_id, made)
        summary = store.account_summary(db, account.id, states_at=now)
        if summary is None:
            raise store.Missing(f"no account {account_id}")
    return account, Invite(print_code(made.code), made.expires), summary


def reset_as_admin(
    db: sqlite3.Connection, actor_id: int, account_id: int, *, now: datetime
) -> tuple[store.Account, Invite]:
    """`reset` with the actor rechecked as an enabled Admin inside the transaction; ResetYourself
    for the actor's own account, checked right after the actor."""
    account, invite, _ = _reset_as_admin(db, actor_id, account_id, now=now)
    return account, invite


def reset_summary_as_admin(
    db: sqlite3.Connection, actor_id: int, account_id: int, *, now: datetime
) -> tuple[dict[str, object], Invite]:
    """`reset_as_admin`, returning the Admin summary computed in the same transaction."""
    _, invite, summary = _reset_as_admin(db, actor_id, account_id, now=now)
    return summary, invite


def begin(db: sqlite3.Connection, email_key: str, *, now: datetime) -> PendingInvite | None:
    """Step 1: count one attempt in its own transaction, then read the invite to check.

    None only when the bucket is locked. With nothing to check (unknown email, disabled account,
    no invite, expired) the answer is still a `PendingInvite`, judged against a dummy salt.
    """
    with store.write_transaction(db):
        receipt = attempts.count_in(db, attempts.invite_bucket(email_key), now=now)
        if receipt is None:
            return None
        row = db.execute(
            "SELECT a.id, i.code_hash, i.code_salt, i.expires_at FROM accounts AS a"
            " JOIN invites AS i ON i.account_id=a.id WHERE a.email_key=? AND a.disabled=0",
            (email_key,),
        ).fetchone()
    if row is None or now >= datetime.fromisoformat(row["expires_at"]):
        return PendingInvite(None, _DUMMY_HASH, _DUMMY_SALT, receipt)
    return PendingInvite(int(row["id"]), row["code_hash"], row["code_salt"], receipt)


def judge(pending: PendingInvite, typed_code: str) -> bool:
    """Step 2: exactly one scrypt, whatever was typed; no transaction. True only for a match.

    A `pending` is judged once: StoreError for a second judge. It is set to not matched before
    anything that can raise, so a judge that raises leaves it unable to finish.
    """
    with pending._lock:
        if pending.matched is not None:
            raise store.StoreError("this invite was already judged")
        pending.matched = False
        code = normalise_code(typed_code)
        digest = credentials.hash_passcode(_NOT_A_CODE if code is None else code, pending.code_salt)
        same = hmac.compare_digest(digest, pending.code_hash)
        verdict = same and code is not None and pending.account_id is not None
        pending.matched = verdict
        return verdict


def finish(  # noqa: PLR0913 - the interface is fixed by the brief
    db: sqlite3.Connection,
    pending: PendingInvite,
    passcode_hash: credentials.PasscodeHash,
    *,
    now: datetime,
    old_session: str | None = None,
    device: str | None = None,
) -> credentials.SignedIn | None:
    """Step 3, only after `judge` said True: redeem in one transaction.

    None, with nothing written, when the account is gone or disabled or the invite is no longer
    the one judged or has expired. An exception rolls everything back and leaves `pending` as it
    was, so a retry works; once the transaction has completed, with a result or with None, the
    `pending` can never finish again. `now` is read just before this call, never reused from
    `begin`. StoreError when `judge` did not say True for this `pending`, or it already finished.
    """
    store.utc_text(now)
    with pending._lock:
        if pending.matched is not True or pending.account_id is None:
            raise store.StoreError("redeeming needs an invite code that matched")
        account_id = pending.account_id
        pending.matched = False
    committed = False
    try:
        with store.write_transaction(db):
            signed: credentials.SignedIn | None = None
            account = _take_invite(db, pending, account_id, now)
            if account is not None:
                credentials.write_passcode_in(db, account.id, passcode_hash, now=now)
                attempts.take_back_in(db, pending.receipt)
                signed = credentials.start_session_in(
                    db, account.id, now=now, old_session=old_session, device=device
                )
        committed = True
    finally:
        if not committed:
            with pending._lock:
                pending.matched = True
    return signed


def _take_invite(
    db: sqlite3.Connection, pending: PendingInvite, account_id: int, now: datetime
) -> store.Account | None:
    """Inside the write lock: delete the judged invite and return its enabled account, or None
    when the account is gone or disabled, or the invite is no longer the one judged or expired."""
    account = store.account_by_id(db, account_id)
    if account is None or account.disabled:
        return None
    row = db.execute(
        "SELECT code_hash, expires_at FROM invites WHERE account_id=?", (account.id,)
    ).fetchone()
    if (
        row is None
        or not hmac.compare_digest(row["code_hash"], pending.code_hash)
        or now >= datetime.fromisoformat(row["expires_at"])
    ):
        return None
    deleted = db.execute(
        "DELETE FROM invites WHERE account_id=? AND code_hash=?", (account.id, pending.code_hash)
    )
    return account if deleted.rowcount == 1 else None
