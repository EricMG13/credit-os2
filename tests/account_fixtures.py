"""One place where tests build accounts.

`account` builds an `Account` value with no store behind it. `make_account` registers a new account
in a store; it refuses an email outside the spec's grammar and one already in the store.
`get_or_make_account` returns the account already holding the email, else makes it.

Optional fields are keywords: `tenant_id`, `object_id`, `given_name`, `family_name`. A test that
asserts on the identity pair passes both explicitly. `account` also takes `created_at`,
`disabled` and `analyst_name_override`.
"""

import re
import sqlite3
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from deploy_workflow.accounts import store

_EMAIL = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_EMAIL_LIMIT = 254
_NOW = datetime(2026, 1, 1, tzinfo=UTC)
_STORE_FIELDS = {"tenant_id", "object_id", "given_name", "family_name"}
_VALUE_FIELDS = _STORE_FIELDS | {"created_at", "disabled", "analyst_name_override"}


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


def _check_email(email: str) -> None:
    text = email.strip(" ")
    if not text.isascii() or len(text) > _EMAIL_LIMIT or _EMAIL.fullmatch(text) is None:
        raise ValueError("the email is outside the accepted grammar")


def _register(
    db: sqlite3.Connection,
    name: str,
    email: str,
    profile_type: str,
    fields: dict[str, Any],
) -> store.Account:
    _only(fields, _STORE_FIELDS | {"now"})
    created = store.register_reader(
        db,
        tenant_id=fields.get("tenant_id", "tenant"),
        object_id=fields.get("object_id") or uuid4().hex,
        name=name,
        email=email.strip(" "),
        given_name=fields.get("given_name"),
        family_name=fields.get("family_name"),
        now=fields["now"],
    )
    if created.email != email.strip(" "):
        raise ValueError("an account already holds that identity")
    if profile_type == "reader":
        return created
    store.set_profile_type(db, created.id, profile_type)
    raised = store.account_by_id(db, created.id)
    if raised is None:
        raise LookupError("the account just made cannot be read back")
    return raised


def make_account(
    db: sqlite3.Connection,
    name: str,
    email: str,
    profile_type: str = "reader",
    *,
    now: datetime,
    **fields: Any,
) -> store.Account:
    """Register a new account; refuse a bad email or one the store already holds."""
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
