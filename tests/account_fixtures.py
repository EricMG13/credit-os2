"""One place where tests build accounts.

`account` builds an `Account` value with no store behind it. `make_account` makes a new account
through the invite path (`invites.create_account`); it refuses an email outside the sign-in grammar
and one or an identity already in the store. By default the account can sign in with `PASSCODE`
(one real hash, made at import) and holds no invite; `invited=True` leaves the invite
unredeemed and no passcode. `get_or_make_account` returns the account already holding the email,
else makes it.

Every default account shares one salt and hash of `PASSCODE`; that is declined as a risk here
because they are test accounts only.

Optional fields are keywords: `tenant_id`, `object_id`, `given_name`, `family_name`. A test that
asserts on the identity pair passes both explicitly. `account` also takes `created_at`,
`disabled` and `analyst_name_override`.
"""

import hashlib
import secrets
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from deploy_workflow.accounts import credentials, invites, store

PASSCODE = secrets.token_urlsafe(12)  # the passcode every default account signs in with
PASSCODE_HASH = credentials.prepare_passcode(PASSCODE)  # one real scrypt (about 0.16 s), at import
_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_STORE_FIELDS = {"tenant_id", "object_id", "given_name", "family_name", "invited"}
_VALUE_FIELDS = (_STORE_FIELDS - {"invited"}) | {"created_at", "disabled", "analyst_name_override"}


def legacy_account(
    db: sqlite3.Connection,
    *,
    identity: tuple[str, str],
    name: str,
    email: str,
    now: datetime,
) -> store.Account:
    """Insert a historical identity without a sign-in email or passcode."""
    with store.write_transaction(db):
        cursor = db.execute(
            "INSERT INTO accounts(identity_key, display_name, email, profile_type, created_at,"
            " disabled) VALUES (?, ?, ?, 'reader', ?, 0)",
            (store.pair_identity_key(*identity), name, email, store.utc_text(now)),
        )
        if cursor.lastrowid is None:
            raise LookupError("the historical account has no row id")
        saved = store.account_by_id(db, cursor.lastrowid)
        if saved is None:
            raise LookupError("the historical account cannot be read back")
    return saved


def _only(fields: dict[str, Any], allowed: set[str]) -> None:
    unknown = set(fields) - allowed
    if unknown:
        raise TypeError(f"unknown account field: {', '.join(sorted(unknown))}")


def account(
    account_id: int, name: str, email: str, profile_type: str = "reader", **fields: Any
) -> store.Account:
    """An Account value that is in no store."""
    _only(fields, _VALUE_FIELDS)
    return store.Account(
        account_id,
        store.pair_identity_key(
            fields.get("tenant_id", "tenant"), fields.get("object_id", f"oid-{account_id}")
        ),
        name,
        email,
        fields.get("given_name"),
        fields.get("family_name"),
        profile_type,
        fields.get("created_at", _NOW),
        fields.get("disabled", False),
        fields.get("analyst_name_override"),
    )


def _email_holder(db: sqlite3.Connection, email: str) -> store.Account | None:
    wanted = email.strip(" ").lower()
    for existing in store.list_accounts(db):
        if existing.email.strip(" ").lower() == wanted:
            return existing
    return None


def _register(
    db: sqlite3.Connection,
    name: str,
    email: str,
    profile_type: str,
    fields: dict[str, Any],
) -> store.Account:
    _only(fields, _STORE_FIELDS | {"now"})
    now = fields["now"]
    tenant, object_id = fields.get("tenant_id"), fields.get("object_id")
    identity = None
    if tenant is not None or object_id is not None:
        identity = store.pair_identity_key(
            tenant if tenant is not None else "tenant", object_id or uuid4().hex
        )
        if db.execute("SELECT 1 FROM accounts WHERE identity_key=?", (identity,)).fetchone():
            raise ValueError("an account already holds that identity")
    made, _ = invites.create_account(
        db, name=name, email=email.strip(" "), profile_type=profile_type, now=now
    )
    with store.write_transaction(db):
        if not fields.get("invited", False):
            credentials.write_passcode_in(db, made.id, PASSCODE_HASH, now=now)
            db.execute("DELETE FROM invites WHERE account_id=?", (made.id,))
        db.execute(
            "UPDATE accounts SET given_name=?, family_name=? WHERE id=?",
            (fields.get("given_name"), fields.get("family_name"), made.id),
        )
        if identity is not None:
            db.execute("UPDATE accounts SET identity_key=? WHERE id=?", (identity, made.id))
    written = store.account_by_id(db, made.id)
    if written is None:
        raise LookupError("the account just made cannot be read back")
    return written


def _check_email(email: str) -> None:
    if credentials.normalise_email(email) is None:
        raise ValueError("the email is outside the accepted grammar")


def make_account(
    db: sqlite3.Connection,
    name: str,
    email: str,
    profile_type: str = "reader",
    *,
    now: datetime,
    **fields: Any,
) -> store.Account:
    """Make a new account; refuse a bad email, or an email or identity the store already holds."""
    _only(fields, _STORE_FIELDS)
    _check_email(email)
    if _email_holder(db, email) is not None:
        raise ValueError("an account already holds that email")
    return _register(db, name, email, profile_type, {**fields, "now": now})


def get_or_make_account(
    db: sqlite3.Connection,
    name: str,
    email: str,
    profile_type: str = "reader",
    *,
    now: datetime,
    **fields: Any,
) -> store.Account:
    """The account already holding the email, else a new one."""
    _only(fields, _STORE_FIELDS)
    _check_email(email)
    existing = _email_holder(db, email)
    if existing is not None:
        return existing
    return _register(db, name, email, profile_type, {**fields, "now": now})


def text(at: datetime) -> str:
    """A timestamp as the account store writes it."""
    return at.isoformat(timespec="microseconds")


def sha(value: str) -> str:
    """The SHA-256 hex digest the attempts buckets are keyed by."""
    return hashlib.sha256(value.encode()).hexdigest()


def opened_store(folder: Path) -> Iterator[sqlite3.Connection]:
    """An open account store in `folder`, closed on exit; the body of the `db` fixtures."""
    conn = store.open_db(folder)
    yield conn
    conn.close()
