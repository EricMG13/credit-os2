"""Validate verified identity claims and atomically apply account registration permissions."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime

from deploy_workflow.accounts import passcodes, sessions, store
from deploy_workflow.accounts.passcodes import Attempt

DENIAL = "this account cannot sign in here"
_OID = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}", re.ASCII)
_EMAIL = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", re.ASCII)


class RegistrationDenied(ValueError):
    """The verified identity is not usable for this configured application."""

    def __init__(self) -> None:
        super().__init__(DENIAL)


type IdentityClaims = Mapping[str, object]


def _text_claim(claims: IdentityClaims, key: str, *, required: bool = True) -> str | None:
    """A claim's text; control, format and surrogate characters are refused.

    An optional claim sent empty is absent."""
    value = claims.get(key)
    if isinstance(value, str) and not value.strip() and not required:
        return None  # an optional claim sent empty is absent, not a reason to deny
    if value is None and not required:
        return None
    if (
        not isinstance(value, str)
        or not value.strip()
        or any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in value)
    ):
        raise RegistrationDenied()
    return value


def _required_text(claims: IdentityClaims, key: str) -> str:
    value = _text_claim(claims, key)
    assert value is not None
    return value


def _identity_fields(
    claims: IdentityClaims, *, tenant_id: str, issuer: str, audience: str
) -> tuple[str, str, str, str | None, str | None]:
    claim_tenant = _required_text(claims, "tid")
    object_id = _required_text(claims, "oid")
    claim_issuer = _required_text(claims, "iss")
    claim_audience = _required_text(claims, "aud")
    name = _required_text(claims, "name")
    email = _required_text(claims, "preferred_username")
    given_name = _text_claim(claims, "given_name", required=False)
    family_name = _text_claim(claims, "family_name", required=False)
    if (
        claim_tenant != tenant_id
        or claim_issuer != issuer
        or claim_audience != audience
        or _OID.fullmatch(object_id) is None
        or _EMAIL.fullmatch(email) is None
        or not store._clean(name)
    ):
        raise RegistrationDenied()
    return object_id, name, email, given_name, family_name


def register_identity(  # noqa: PLR0913
    db: sqlite3.Connection,
    claims: IdentityClaims,
    *,
    tenant_id: str,
    issuer: str,
    audience: str,
    now: datetime,
) -> store.Account:
    """Register an enabled Reader from already verified MSAL ID token claims."""
    if not isinstance(claims, Mapping):
        raise RegistrationDenied()
    object_id, name, email, given_name, family_name = _identity_fields(
        claims, tenant_id=tenant_id, issuer=issuer, audience=audience
    )
    account = store.register_reader(
        db,
        tenant_id=tenant_id,
        object_id=object_id,
        name=name,
        email=email,
        given_name=given_name,
        family_name=family_name,
        now=now,
    )
    if account.disabled:
        raise RegistrationDenied()
    return account


def _lock_key(account: store.Account) -> str:
    """The shared-passcode lock's key: the object id of an Entra pair; an invited account's
    identity key is 32 hex characters, not a pair, and is its own key."""
    key = account.identity_key
    return str(json.loads(key)[1]) if key.startswith("[") else key


def _redeem_passcode(
    db: sqlite3.Connection,
    session_token: str | None,
    *,
    passcode: str,
    now: datetime,
    rotate: bool,
) -> tuple[Attempt | None, str | None]:
    store.utc_text(now)
    current = now.astimezone(UTC)
    if not isinstance(session_token, str):
        return None, None
    with store.write_transaction(db):
        account = sessions.session_account(db, session_token, now=current)
        if account is None:
            return None, None
        result = passcodes._try_passcode_locked(
            db, _lock_key(account), passcode=passcode, now=current
        )
        new_token: str | None = None
        if result in ("analyst", "admin"):
            prior_role = account.profile_type
            role = "admin" if result == "admin" or prior_role == "admin" else "analyst"
            if role != prior_role:
                db.execute(
                    "UPDATE accounts SET profile_type=? WHERE id=? AND disabled=0",
                    (role, account.id),
                )
            if rotate:
                sessions._delete_locked(db, session_token)
                new_token = sessions._mint_locked(db, account.id, now=current)
        return result, new_token


def redeem_passcode(
    db: sqlite3.Connection, session_token: str | None, *, passcode: str, now: datetime
) -> Attempt | None:
    """Count a passcode and raise profile only for a live session, under one write lock."""
    attempt, _ = _redeem_passcode(db, session_token, passcode=passcode, now=now, rotate=False)
    return attempt


def redeem_passcode_and_rotate(
    db: sqlite3.Connection, session_token: str | None, *, passcode: str, now: datetime
) -> tuple[Attempt | None, str | None]:
    """Redeem a passcode and atomically rotate the caller's session token on promotion."""
    return _redeem_passcode(db, session_token, passcode=passcode, now=now, rotate=True)
