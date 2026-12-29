"""Roster-checked access to pinned app definitions and independent private copies."""

import json
import re
import secrets
from collections.abc import Mapping
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from sqlite3 import Connection, Cursor, Row
from typing import NotRequired, Unpack

from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_preview, app_roster, app_store, app_validator, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import Authority

# Prefer ownership, then an explicit grant, then the first eligible desk by ID.
_ACCESS = """WITH candidates(app_id, version, role, priority, desk_id) AS (
    SELECT app_id, active_version, 'owner', 0, '' FROM app_state
    WHERE owner_id=?1 AND (?3 IS NULL OR app_id=?3)
    UNION ALL
    SELECT a.app_id, a.granted_version, 'shared', 1, a.desk_id
    FROM app_shares a JOIN app_state s ON s.app_id=a.app_id AND s.owner_id=a.owner_id
    JOIN desk_roster o ON o.desk_id=a.desk_id AND o.account_id=a.owner_id AND o.status='active'
    JOIN desk_roster r ON r.desk_id=a.desk_id AND r.account_id=a.recipient_id AND r.status='active'
    WHERE a.recipient_id=?1 AND a.status='active' AND s.status='private'
      AND ?2>=a.granted_roster_rev AND (?3 IS NULL OR a.app_id=?3)
    UNION ALL
    SELECT d.app_id, d.approved_version, 'desk_default', 2, d.desk_id
    FROM app_desk_defaults d JOIN app_state s ON s.app_id=d.app_id
    JOIN desk_roster r ON r.desk_id=d.desk_id AND r.account_id=?1 AND r.status='active'
    WHERE d.status='active' AND s.status='private' AND ?2>=1 AND (?3 IS NULL OR d.app_id=?3)
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY app_id ORDER BY priority, desk_id) AS rank
    FROM candidates
)
SELECT s.app_id AS appId, r.version, r.role AS accessRole, s.rev, s.status, d.title,
       d.definition_json
FROM ranked r JOIN app_state s ON s.app_id=r.app_id
JOIN app_definitions d ON (d.app_id, d.version)=(r.app_id, r.version)
WHERE r.rank=1 ORDER BY s.app_id"""
_SHARE = """SELECT share_id AS shareId, app_id AS appId, recipient_id AS recipientId,
    desk_id AS deskId, granted_version AS grantedVersion, granted_roster_rev AS grantedRosterRev,
    status, revoked_reason AS revokedReason FROM app_shares WHERE app_id=? AND owner_id=?"""


class _GrantScope(app_store._Scope):
    expected_roster_rev: int
    recipients: NotRequired[Mapping[int, Account] | None]
    accounts_dir: NotRequired[Path | None]


class _ShareRequest(_GrantScope):
    recipient_id: int
    desk_id: str


class _ConfirmRequest(_GrantScope):
    share_id: str
    target_version: int


def _authorize(scope: app_store._Scope, *, sharing_enabled: bool = True) -> None:
    app_store._resolve_authority(scope)
    now, authority = scope["now"], scope["authority"]
    if now.utcoffset() != timedelta(0):
        raise app_store.AppRefused("invalid_request")
    if sharing_enabled is not True:
        raise app_store.AppConflict("sharing_held_pending_d04a")
    if not connectors._enabled(scope["actor"]):
        raise app_store.AppNotFound()
    if isinstance(authority, Authority):
        scope["now"] = max(now, authority.now)


def _roster_rev(db: Connection) -> int:
    try:
        rev = app_roster.current_roster_rev(db)
    except app_store.AppUnavailable:
        # Unreadable roster metadata grants no shared or desk access.
        return 0
    return rev if rev <= app_store._MAX_INT else 0


def _grant_target(db: Connection, app_id: str, scope: _GrantScope) -> tuple[Row, int]:
    expected = scope["expected_roster_rev"]
    if type(expected) is not int or expected < 0:
        raise app_store.AppRefused("invalid_request")
    saved = app_store._owned(db, app_id, scope["actor"])
    assert saved is not None
    app_store._active(saved)
    rev = _roster_rev(db)
    if rev == 0 or expected != rev:
        raise app_store.AppConflict("roster_unavailable_or_stale")
    return saved, rev


def _same_desk(db: Connection, desk: str, owner: int, recipient: int) -> None:
    sql = """SELECT COUNT(*) FROM desk_roster
        WHERE desk_id=? AND account_id IN (?, ?) AND status='active'"""
    if db.execute(sql, (desk, owner, recipient)).fetchone()[0] != 2:
        raise app_store.AppForbidden("cross_desk_forbidden")


def _load_definition(db: Connection, app_id: str, version: int) -> dict[str, object]:
    if type(version) is not int or not 1 <= version <= app_store._MAX_INT:
        raise app_store.AppRefused("invalid_target_version")
    sql = "SELECT definition_json FROM app_definitions WHERE app_id=? AND version=?"
    row = db.execute(sql, (app_id, version)).fetchone()
    if row is None:
        raise app_store.AppRefused("invalid_target_version")
    definition: dict[str, object] = json.loads(row[0])
    return definition


def _check_grant(
    db: Connection, app_id: str, version: int, recipient_id: int, scope: _GrantScope
) -> None:
    now, authority = scope["now"], scope["authority"]
    definition = _load_definition(db, app_id, version)
    catalogue = load_app_catalogue(db, actor=scope["actor"], authority=authority, now=now)
    checked = app_validator.validate_app_definition(definition, catalogue)
    if not checked.valid:
        raise app_store.AppRefused(checked.refusals[0].code, checked)
    pattern = app_roster._private_pattern(db)
    app_roster._check_free_text(pattern, definition)
    app_roster._reject_disclosure(pattern, app_id)
    recipients = scope.get("recipients")
    recipient = (
        recipients.get(recipient_id)
        if recipients is not None
        else app_roster.member_account(recipient_id, now, accounts_dir=scope.get("accounts_dir"))
    )
    if recipient is None or not connectors._enabled(recipient) or recipient.id != recipient_id:
        raise app_store.AppRefused("recipient_unavailable")
    bindings = {"issuers": ["__commit_check__"], "period": None, "cutoffDate": None}
    preview = app_preview.preview_app(
        db, definition=definition, bindings=bindings, actor=recipient, authority=authority, now=now
    )
    app_roster._reject_disclosure(pattern, preview, scan_keys=False)


def _share_row(db: Connection, app_id: str, owner_id: int, share_id: str) -> Row:
    row: Row | None = connectors._cursor(
        db, _SHARE + " AND share_id=?", app_id, owner_id, share_id
    ).fetchone()
    if row is None:
        raise app_store.AppNotFound()
    return row


def share_app(
    db: Connection,
    app_id: str,
    *,
    granted_version: int | None = None,
    sharing_enabled: bool = False,
    **scope: Unpack[_ShareRequest],
) -> app_store._Result:
    _authorize(scope, sharing_enabled=sharing_enabled)
    owner, recipient = scope["actor"].id, scope["recipient_id"]
    if type(recipient) is not int or not 1 <= recipient <= app_store._MAX_INT or recipient == owner:
        raise app_store.AppRefused("invalid_request")
    desk = app_roster._desk_id(scope["desk_id"])
    if granted_version is not None and (type(granted_version) is not int or granted_version < 1):
        raise app_store.AppRefused("invalid_request")
    with write_transaction(db):
        saved, rev = _grant_target(db, app_id, scope)
        _same_desk(db, desk, owner, recipient)
        version = saved["active_version"] if granted_version is None else granted_version
        _check_grant(db, app_id, version, recipient, scope)
        sql = "SELECT 1 FROM app_shares WHERE app_id=? AND recipient_id=? AND status='active'"
        if db.execute(sql, (app_id, recipient)).fetchone() is not None:
            raise app_store.AppConflict("share_exists")
        share_id, stamp = f"shr-{secrets.token_hex(12)}", scope["now"].isoformat()
        sql = "INSERT INTO app_shares VALUES (?, ?, ?, ?, ?, ?, ?, 'active', NULL, ?, ?)"
        db.execute(sql, (share_id, app_id, owner, recipient, desk, rev, version, stamp, stamp))
    return {
        "shareId": share_id,
        "appId": app_id,
        "recipientId": recipient,
        "deskId": desk,
        "grantedVersion": version,
        "grantedRosterRev": rev,
        "status": "active",
    }


def confirm_share_version(
    db: Connection,
    app_id: str,
    *,
    sharing_enabled: bool = False,
    **scope: Unpack[_ConfirmRequest],
) -> app_store._Result:
    _authorize(scope, sharing_enabled=sharing_enabled)
    owner, share_id = scope["actor"].id, scope["share_id"]
    with write_transaction(db):
        _, rev = _grant_target(db, app_id, scope)
        share = _share_row(db, app_id, owner, share_id)
        if share["status"] != "active":
            raise app_store.AppNotFound()
        recipient = share["recipientId"]
        _same_desk(db, share["deskId"], owner, recipient)
        version = scope["target_version"]
        _check_grant(db, app_id, version, recipient, scope)
        sql = """UPDATE app_shares SET granted_version=?, granted_roster_rev=?, updated_at=?
            WHERE share_id=?"""
        db.execute(sql, (version, rev, scope["now"].isoformat(), share_id))
    return {**share, "grantedVersion": version, "grantedRosterRev": rev}


def revoke_app_share(
    db: Connection, app_id: str, *, share_id: str, **scope: Unpack[app_store._Scope]
) -> app_store._Result:
    _authorize(scope)
    actor = scope["actor"]
    with write_transaction(db):
        app_store._owned(db, app_id, actor)
        sql = """UPDATE app_shares SET status='revoked', revoked_reason='owner_revoked',
            updated_at=? WHERE share_id=? AND app_id=? AND owner_id=? AND status='active'"""
        db.execute(sql, (scope["now"].isoformat(), share_id, app_id, actor.id))
        return {**_share_row(db, app_id, actor.id, share_id)}


def list_app_shares(
    db: Connection, app_id: str, **scope: Unpack[app_store._Scope]
) -> list[app_store._Result]:
    _authorize(scope)
    actor = scope["actor"]
    with read_transaction(db):
        app_store._owned(db, app_id, actor)
        rows = connectors._cursor(db, _SHARE + " ORDER BY share_id", app_id, actor.id)
        return [{**row} for row in rows]


def _entitled(pin: Mapping[str, object], catalogue: app_validator.AppCatalogue) -> bool:
    connector, field = pin.get("connectorId"), pin.get("fieldId")
    version, digest = pin.get("descriptorVersion"), pin.get("schemaSha256")
    if not isinstance(connector, str) or not isinstance(field, str) or type(version) is not int:
        return False
    active = catalogue.capabilities.get((connector, field))
    if active is None or not active.rights.display:
        return False
    if version == active.active_version:
        return digest == active.schema_sha256
    history = catalogue.historical.get((connector, version, field))
    return (
        version < active.active_version and history is not None and digest == history.schema_sha256
    )


def sanitize_definition_for_recipient(
    definition: dict[str, object], catalogue: app_validator.AppCatalogue
) -> dict[str, object]:
    result = deepcopy(definition)
    blocks = result.get("blocks")
    if not isinstance(blocks, list):
        return result
    for block in blocks:
        pin = block.get("capabilityPin") if isinstance(block, dict) else None
        if isinstance(pin, dict) and not _entitled(pin, catalogue):
            block["capabilityPin"] = {"unavailable": True}
    return result


def _accessible(db: Connection, actor: Account, app_id: str | None = None) -> Cursor:
    return connectors._cursor(db, _ACCESS, actor.id, _roster_rev(db), app_id)


def _recipient_definition(row: Row, pattern: re.Pattern[str] | None) -> dict[str, object]:
    definition: dict[str, object] = json.loads(row["definition_json"])
    # Recheck free text when, for example, a source became private after publication.
    try:
        app_roster._check_free_text(pattern, definition)
        app_roster._reject_disclosure(pattern, row["appId"])
    except app_store.AppRefused as error:
        raise app_store.AppNotFound() from error
    return definition


def open_shared_or_owned_app(
    db: Connection, app_id: str, **scope: Unpack[app_store._Scope]
) -> app_store._Result:
    _authorize(scope)
    with read_transaction(db):
        row = _accessible(db, scope["actor"], app_id).fetchone()
        if row is None or row["appId"] != app_id:
            raise app_store.AppNotFound()
        access = {"accessRole": row["accessRole"], "grantedVersion": row["version"]}
        if row["accessRole"] == "owner":
            return app_store.get_app(db, app_id, **scope) | access
        definition = _recipient_definition(row, app_roster._private_pattern(db))
        catalogue = load_app_catalogue(db, **scope)
        redacted = sanitize_definition_for_recipient(definition, catalogue)
        # The validator applies the same entitlement rules to raw pins and emits migrations
        # only for entitled history. Redaction markers are deliberately not declarative pins.
        checked = app_validator.validate_app_for_preview(definition, catalogue)
        result: app_store._Result = {k: row[k] for k in ("appId", "version", "rev", "status")}
        result.update(access, definition=redacted, liveStatus="current")
        if checked.blocking_refusals:
            method = any(r.code.startswith("method_") for r in checked.blocking_refusals)
            result["liveStatus"] = (
                "unverified_migration_required" if method else "capability_unavailable"
            )
        elif checked.migration_previews:
            result.update(
                liveStatus="obsolete_capability_schema",
                migrationPreview=checked.migration_previews[0],
            )
        elif checked.unavailable_block_ids:
            result["liveStatus"] = "capability_unavailable"
        return result


def list_accessible_apps(
    db: Connection, **scope: Unpack[app_store._Scope]
) -> list[app_store._Result]:
    _authorize(scope)
    with read_transaction(db):
        rows = _accessible(db, scope["actor"]).fetchall()
        shared = any(row["accessRole"] != "owner" for row in rows)
        pattern = app_roster._private_pattern(db) if shared else None
        results = []
        for row in rows:
            if row["accessRole"] != "owner":
                try:
                    _recipient_definition(row, pattern)
                except app_store.AppNotFound:
                    continue
            app = {
                key: row[key]
                for key in ("appId", "version", "rev", "status", "title", "accessRole")
            }
            app["grantedVersion"] = row["version"]
            if row["accessRole"] == "desk_default":
                app["approvedVersion"] = row["version"]
            results.append(app)
        return results


def clone_app(
    db: Connection,
    source_app_id: str,
    *,
    new_app_id: str,
    operation_id: str,
    **scope: Unpack[app_store._Scope],
) -> app_store._Result:
    _authorize(scope)
    with write_transaction(db):
        source = open_shared_or_owned_app(db, source_app_id, **scope)
        definition = _load_definition(db, source_app_id, source["grantedVersion"])
        definition["audienceRequest"] = "private"
        return app_store._create_app_in_tx(
            db, new_app_id, definition, {**scope, "operation_id": operation_id, "expected_rev": 0}
        )
