"""Audited desk membership and checked publication of pinned app versions."""

import json
import os
import re
from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import datetime
from pathlib import Path
from sqlite3 import Connection, Error, Row, connect
from typing import Unpack

from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.office import ACCOUNTS_DIR_ENV
from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_preview, app_store, app_validator, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.app_store import (
    AppConflict,
    AppForbidden,
    AppNotFound,
    AppRefused,
    AppUnavailable,
)
from deploy_workflow.signal.feedview import read_transaction

_REVISION = "SELECT value FROM schema_meta WHERE key = 'desk_roster_rev'"
_PRIVATE_TERMS = """WITH private AS (
        SELECT DISTINCT connector_id FROM connector_versions
        WHERE json_extract(audience_json, '$.scope') = 'private_issuer'
    )
    SELECT connector_id FROM private
    UNION SELECT display_name FROM connector_versions JOIN private USING (connector_id)
    UNION SELECT issuer_id FROM connector_observations JOIN private USING (connector_id)
    UNION SELECT raw_issuer FROM connector_observations JOIN private USING (connector_id)
    UNION SELECT issuer_id FROM deal_entitlements
    UNION SELECT j.value FROM connector_versions v, json_each(v.audience_json, '$.issuer_ids') j
    WHERE json_extract(v.audience_json, '$.scope') = 'private_issuer'"""


class _RosterUpdate(app_store._Scope):
    desk_id: str
    account_id: int
    action: str
    expected_roster_rev: int
    reason: str


class _DefaultUpdate(app_store._Scope):
    desk_id: str
    app_id: str
    approved_version: int
    status: str
    reason: str


def _require_admin(actor: Account) -> None:
    try:
        connectors._require_admin(actor)
    except connectors.ConnectorForbidden as error:
        raise AppForbidden() from error


def _authorize(scope: app_store._Scope) -> None:
    _require_admin(scope["actor"])
    app_store._resolve_authority(scope)


def current_roster_rev(db: Connection) -> int:
    row = db.execute(_REVISION).fetchone()
    value = row[0] if row is not None else None
    if type(value) is not str or not value.isascii() or not value.isdecimal():
        raise AppUnavailable()
    try:
        return int(value)
    except ValueError as error:
        raise AppUnavailable() from error


def _text(value: object, *, limit: int = 200) -> str:
    if type(value) is not str or "\x00" in value or not 0 < len(text := value.strip()) <= limit:
        raise AppRefused("invalid_request")
    return text


def _desk_id(value: object) -> str:
    desk = _text(value, limit=64)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", desk):
        raise AppRefused("invalid_request")
    return desk


def get_desk_roster(db: Connection, **scope: Unpack[app_store._Scope]) -> dict[str, object]:
    _authorize(scope)
    with read_transaction(db):
        rev = current_roster_rev(db)
        members = connectors._cursor(db, "SELECT * FROM desk_roster ORDER BY desk_id, account_id")
        audit = connectors._cursor(
            db, "SELECT * FROM desk_roster_audit ORDER BY audit_id DESC LIMIT 100"
        )
        return {
            "rosterRev": rev,
            "members": [dict(r) for r in members],
            "audit": [dict(r) for r in audit],
        }


def update_desk_roster(db: Connection, **req: Unpack[_RosterUpdate]) -> dict[str, object]:
    _authorize(req)
    desk, reason = _desk_id(req["desk_id"]), _text(req["reason"])
    account, action, expected = req["account_id"], req["action"], req["expected_roster_rev"]
    if (
        type(account) is not int
        or not 0 < account <= app_store._MAX_INT
        or action not in ("add", "remove")
        or type(expected) is not int
        or expected < 0
    ):
        raise AppRefused("invalid_request")
    status = "active" if action == "add" else "removed"
    admin, stamp = req["actor"].id, req["now"].isoformat()
    with write_transaction(db):
        cur = current_roster_rev(db)
        if expected != cur:
            raise AppConflict("stale_roster_rev")
        if cur >= app_store._MAX_INT:
            raise AppUnavailable()
        rev = cur + 1
        db.execute("UPDATE schema_meta SET value=? WHERE key='desk_roster_rev'", (str(rev),))
        upsert = """INSERT INTO desk_roster VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(desk_id, account_id) DO UPDATE SET status=excluded.status,
            roster_rev=excluded.roster_rev, updated_by=excluded.updated_by,
            updated_at=excluded.updated_at"""
        db.execute(upsert, (desk, account, status, rev, admin, stamp))
        audit = """INSERT INTO desk_roster_audit
            (desk_id, account_id, action, roster_rev, reason, actor_id, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)"""
        db.execute(audit, (desk, account, action, rev, reason, admin, stamp))
        revoked = 0
        if action == "remove":
            sql = """UPDATE app_shares SET status='revoked', revoked_reason='roster_member_removed',
                updated_at=? WHERE desk_id=? AND status='active'
                AND (owner_id=? OR recipient_id=?)"""
            revoked = db.execute(sql, (stamp, desk, account, account)).rowcount
    return {
        "deskId": desk,
        "accountId": account,
        "action": action,
        "status": status,
        "rosterRev": rev,
        "revokedShares": revoked,
    }


def list_desk_defaults(db: Connection, **scope: Unpack[app_store._Scope]) -> dict[str, object]:
    _authorize(scope)
    with read_transaction(db):
        ordered = "SELECT * FROM app_desk_defaults ORDER BY desk_id, app_id"
        return {
            "rosterRev": current_roster_rev(db),
            "defaults": [dict(row) for row in connectors._cursor(db, ordered)],
        }


def _private_pattern(db: Connection) -> re.Pattern[str] | None:
    names = {
        app_validator._canonical(raw).strip().casefold()
        for (raw,) in db.execute(_PRIVATE_TERMS)
        if isinstance(raw, str)
    }
    names.update(name.removeprefix("id:").removeprefix("name:").strip() for name in tuple(names))
    names.discard("")
    return re.compile("|".join(map(re.escape, sorted(names)))) if names else None


def _reject_disclosure(
    pattern: re.Pattern[str] | None, payload: object, *, scan_keys: bool = False
) -> None:
    if pattern is None:
        return
    for raw, key, _ in app_validator._walk(payload):
        if (scan_keys or not key) and pattern.search(app_validator._canonical(raw).casefold()):
            raise AppRefused("private_value_forbidden")


def _check_free_text(pattern: re.Pattern[str] | None, definition: dict[str, object]) -> None:
    # Typed capability pins have their own entitlement check in the recipient preview.
    text = definition.copy()
    if isinstance(blocks := text.get("blocks"), list):
        text["blocks"] = [
            {key: value for key, value in block.items() if key != "capabilityPin"}
            if isinstance(block, dict)
            else block
            for block in blocks
        ]
    _reject_disclosure(pattern, text)


def check_private_text_disclosure(db: Connection, definition: dict[str, object]) -> None:
    """Reject private source and issuer names in a template's free text."""
    _check_free_text(_private_pattern(db), definition)


def member_account(account_id: int, now: datetime) -> Account:
    """Resolve a current account from the configured directory for a recipient preview."""
    folder = Path(os.environ.get(ACCOUNTS_DIR_ENV, ""))
    path = folder / "accounts.db"
    try:
        if not folder.is_absolute() or folder.is_symlink() or path.is_symlink():
            raise AppRefused("recipient_unavailable")
        if accounts._IS_WINDOWS:
            accounts._check_windows_folder(folder)
        else:
            for target in (folder, path):
                accounts._check_private(target, "the account store")
                accounts._check_no_acl(target, "the account store")
        with closing(connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = Row
            accounts._check_made_here(db, path)
            account = accounts.account_by_id(db, account_id)
    except (Error, OSError, accounts.StoreError) as error:
        raise AppRefused("recipient_unavailable") from error
    if account is None or not connectors._enabled(account):
        raise AppRefused("recipient_unavailable")
    return account


def _check_activation(
    db: Connection,
    saved: Row,
    members: Sequence[Row],
    recipients: Mapping[int, Account],
    scope: app_store._Scope,
) -> None:
    authority, now = scope["authority"], scope["now"]
    pattern = _private_pattern(db)
    try:
        definition = json.loads(saved["definition_json"])
        if not isinstance(definition, dict):
            raise AppRefused("invalid_json")
        _check_free_text(pattern, definition)
        owner_id = saved["owner_id"]
        owner = recipients.get(owner_id) or scope["actor"]
        if owner is not scope["actor"] and (not connectors._enabled(owner) or owner.id != owner_id):
            raise AppRefused("recipient_unavailable")
        catalogue = load_app_catalogue(db, actor=owner, authority=authority, now=now)
        validation = app_validator.validate_app_definition(definition, catalogue)
    except (app_validator.InvalidAppJsonError, json.JSONDecodeError, RecursionError) as error:
        raise AppRefused("invalid_json") from error
    if not validation.valid:
        raise AppRefused(validation.refusals[0].code, validation)
    bindings = {"issuers": ["__commit_check__"], "period": None, "cutoffDate": None}
    for (member_id,) in members:
        recipient = recipients.get(member_id) or member_account(member_id, now)
        if not connectors._enabled(recipient) or recipient.id != member_id:
            raise AppRefused("recipient_unavailable")
        preview = app_preview.preview_app(
            db,
            definition=definition,
            bindings=bindings,
            actor=recipient,
            authority=authority,
            now=now,
        )
        # The neutral binding has no private source or issuer metadata to publish.
        _reject_disclosure(pattern, preview, scan_keys=True)


def _default_definition(db: Connection, app_id: str, version: int) -> Row:
    sql = """SELECT s.status, s.owner_id, d.definition_json FROM app_state s
        LEFT JOIN app_definitions d ON d.app_id=s.app_id AND d.version=? WHERE s.app_id=?"""
    row: Row | None = connectors._cursor(db, sql, version, app_id).fetchone()
    if row is not None and row["status"] != "private":
        raise AppConflict("app_archived")
    if row is None or row["definition_json"] is None:
        raise AppNotFound()
    return row


def set_desk_default(
    db: Connection,
    *,
    sharing_enabled: bool = False,
    recipients: Mapping[int, Account] | None = None,
    **req: Unpack[_DefaultUpdate],
) -> dict[str, object]:
    _authorize(req)
    desk, app_id, reason = _desk_id(req["desk_id"]), _text(req["app_id"]), _text(req["reason"])
    version, status = req["approved_version"], req["status"]
    if (
        status not in ("active", "withdrawn")
        or type(version) is not int
        or not 1 <= version <= app_store._MAX_INT
    ):
        raise AppRefused("invalid_request")
    if status == "active" and not sharing_enabled:
        raise AppConflict("sharing_held_pending_d04a")
    actor, now = req["actor"], req["now"]
    with write_transaction(db):
        rev = current_roster_rev(db)
        sql = """SELECT account_id FROM desk_roster
            WHERE desk_id=? AND status='active' ORDER BY account_id"""
        members = connectors._cursor(db, sql, desk).fetchall()
        if rev < 1 or not members:
            raise AppConflict("roster_unavailable_or_stale")
        saved = _default_definition(db, app_id, version)
        if status == "active":
            scope: app_store._Scope = {"actor": actor, "authority": req["authority"], "now": now}
            _check_activation(db, saved, members, recipients or {}, scope)
        upsert = """INSERT INTO app_desk_defaults VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(desk_id, app_id) DO UPDATE SET approved_version=excluded.approved_version,
            status=excluded.status, approved_by=excluded.approved_by, reason=excluded.reason,
            updated_at=excluded.updated_at"""
        db.execute(upsert, (desk, app_id, version, status, actor.id, reason, now.isoformat()))
    return {
        "deskId": desk,
        "appId": app_id,
        "approvedVersion": version,
        "status": status,
        "rosterRev": rev,
    }
