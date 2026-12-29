"""Roster-checked access to pinned app definitions and independent private copies."""

import json
import re
import secrets
from collections.abc import Mapping
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection, Row
from typing import NotRequired, Unpack, cast

from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_preview, app_roster, app_store, app_validator, connectors
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.app_store import _Result, _Scope, _Write
from deploy_workflow.iq.app_validator import AppCatalogue, _Object
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import Authority

# Prefer ownership, then an explicit grant, then the first eligible desk by ID.
_ACCESS = """WITH candidates(app_id, version, role, priority, desk_id) AS (
    SELECT app_id, active_version, 'owner', 0, '' FROM app_state
    WHERE owner_id=?1 AND (?3 IS NULL OR app_id=?3)
    UNION ALL SELECT a.app_id, a.granted_version, 'shared', 1, a.desk_id
    FROM app_shares a JOIN app_state s ON s.app_id=a.app_id AND s.owner_id=a.owner_id
    JOIN desk_roster o ON o.desk_id=a.desk_id AND o.account_id=a.owner_id AND o.status='active'
    JOIN desk_roster r ON r.desk_id=a.desk_id AND r.account_id=a.recipient_id AND r.status='active'
    WHERE a.recipient_id=?1 AND a.status='active' AND s.status='private'
      AND ?2>=a.granted_roster_rev AND (?3 IS NULL OR a.app_id=?3)
    UNION ALL SELECT d.app_id, d.approved_version, 'desk_default', 2, d.desk_id
    FROM app_desk_defaults d JOIN app_state s ON s.app_id=d.app_id
    JOIN desk_roster r ON r.desk_id=d.desk_id AND r.account_id=?1 AND r.status='active'
    WHERE d.status='active' AND s.status='private' AND ?2>=1 AND (?3 IS NULL OR d.app_id=?3)
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY app_id ORDER BY priority, desk_id) AS rank
    FROM candidates
) SELECT r.app_id AS appId, r.version, r.role AS accessRole, s.rev, s.status, d.title,
    d.definition_json
FROM ranked r JOIN app_state s ON s.app_id=r.app_id
JOIN app_definitions d ON (d.app_id, d.version)=(r.app_id, r.version)
WHERE r.rank=1 ORDER BY s.app_id"""
_SHARE = """SELECT share_id AS shareId, app_id AS appId, recipient_id AS recipientId,
    desk_id AS deskId, granted_version AS grantedVersion, granted_roster_rev AS grantedRosterRev,
    status, revoked_reason AS revokedReason FROM app_shares WHERE app_id=? AND owner_id=?"""


class _GrantScope(_Scope):
    expected_roster_rev: int
    recipients: NotRequired[Mapping[int, Account] | None]
    accounts_dir: NotRequired[Path | None]


class _ShareRequest(_GrantScope):
    recipient_id: int
    desk_id: str


class _ConfirmRequest(_GrantScope):
    share_id: str
    target_version: int


def _authorize(scope: _Scope, *, sharing_enabled: bool = True) -> None:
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
        return rev if rev <= app_store._MAX_INT else 0
    except app_store.AppUnavailable:
        return 0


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


def _load_definition(db: Connection, app_id: str, version: int) -> _Object:
    if type(version) is not int or not 1 <= version <= app_store._MAX_INT:
        raise app_store.AppRefused("invalid_target_version")
    sql = "SELECT definition_json FROM app_definitions WHERE app_id=? AND version=?"
    row = db.execute(sql, (app_id, version)).fetchone()
    if row is None:
        raise app_store.AppRefused("invalid_target_version")
    return cast("_Object", json.loads(row[0]))


def _restricted_pattern(db: Connection, catalogue: AppCatalogue) -> re.Pattern[str] | None:
    private = (
        app_roster._PRIVATE_TERMS
        + """
        UNION SELECT label FROM field_descriptors JOIN private USING (connector_id)"""
    )
    terms = {app_roster._norm(raw) for (raw,) in db.execute(private) if isinstance(raw, str)}
    terms |= {name.removeprefix("id:").removeprefix("name:").strip() for name in terms}
    visible = {key for key, field in catalogue.capabilities.items() if field.rights.display}
    sources = {connector for connector, _ in visible}
    named = """SELECT v.connector_id, v.display_name, f.field_id, f.label
        FROM connector_versions v LEFT JOIN field_descriptors f
        ON (v.connector_id, v.version)=(f.connector_id, f.descriptor_version)
        WHERE json_extract(v.audience_json, '$.scope')='named_accounts'"""
    for connector, name, field, label in db.execute(named):
        if connector not in sources:
            terms.update(map(app_roster._norm, (connector, name)))
        if label is not None and (connector, field) not in visible:
            terms.add(app_roster._norm(label))
    escaped = "|".join(map(re.escape, sorted(terms - {""})))
    return re.compile(rf"(?<![a-z0-9])(?:{escaped})(?![a-z0-9])") if escaped else None


def _check_grant(
    db: Connection, app_id: str, version: int, recipient_id: int, scope: _GrantScope
) -> None:
    now, authority = scope["now"], scope["authority"]
    definition = _load_definition(db, app_id, version)
    catalogue = load_app_catalogue(db, actor=scope["actor"], authority=authority, now=now)
    checked = app_validator.validate_app_definition(definition, catalogue)
    if not checked.valid:
        raise app_store.AppRefused(checked.refusals[0].code, checked)
    recipients = scope.get("recipients")
    recipient = (
        recipients.get(recipient_id)
        if recipients is not None
        else app_roster.member_account(recipient_id, now, accounts_dir=scope.get("accounts_dir"))
    )
    if recipient is None or not connectors._enabled(recipient) or recipient.id != recipient_id:
        raise app_store.AppRefused("recipient_unavailable")
    catalogue = load_app_catalogue(db, actor=recipient, authority=authority, now=now)
    pattern = _restricted_pattern(db, catalogue)
    app_roster._check_free_text(pattern, definition)
    app_roster._reject_disclosure(pattern, app_id, scan_keys=False)
    bindings = {"issuers": ["__commit_check__"], "period": None, "cutoffDate": None}
    preview = app_preview.preview_app(
        db, definition=definition, bindings=bindings, actor=recipient, authority=authority, now=now
    )
    app_roster._check_preview(pattern, preview)


def _share_row(db: Connection, app_id: str, owner_id: int, share_id: str) -> Row:
    sql = _SHARE + " AND share_id=?"
    row: Row | None = connectors._cursor(db, sql, app_id, owner_id, share_id).fetchone()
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
) -> _Result:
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
        receipt = {**_share_row(db, app_id, owner, share_id)}
        del receipt["revokedReason"]
        return receipt


def confirm_share_version(
    db: Connection, app_id: str, *, sharing_enabled: bool = False, **scope: Unpack[_ConfirmRequest]
) -> _Result:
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
    db: Connection, app_id: str, *, share_id: str, **scope: Unpack[_Scope]
) -> _Result:
    _authorize(scope)
    actor = scope["actor"]
    with write_transaction(db):
        app_store._owned(db, app_id, actor)
        sql = """UPDATE app_shares SET status='revoked', revoked_reason='owner_revoked',
            updated_at=? WHERE share_id=? AND app_id=? AND owner_id=? AND status='active'"""
        db.execute(sql, (scope["now"].isoformat(), share_id, app_id, actor.id))
        return {**_share_row(db, app_id, actor.id, share_id)}


def list_app_shares(db: Connection, app_id: str, **scope: Unpack[_Scope]) -> list[_Result]:
    _authorize(scope)
    actor = scope["actor"]
    with read_transaction(db):
        app_store._owned(db, app_id, actor)
        rows = connectors._cursor(db, _SHARE + " ORDER BY share_id", app_id, actor.id)
        return [{**row} for row in rows]


def sanitize_definition_for_recipient(definition: _Object, catalogue: AppCatalogue) -> _Object:
    result = deepcopy(definition)
    if not isinstance(blocks := result.get("blocks"), list):
        return result
    for block in blocks:
        pin = block.get("capabilityPin") if isinstance(block, dict) else None
        if not isinstance(pin, dict):
            continue
        try:
            app_validator._pin(pin, "capabilityPin", catalogue, "optional")
        except app_validator._Refused as error:
            if not error.preview:
                block["capabilityPin"] = {"unavailable": True}
    return result


def _recipient_definition(row: Row, pattern: re.Pattern[str] | None) -> _Object:
    definition: _Object = json.loads(row["definition_json"])
    try:
        app_roster._check_free_text(pattern, definition)
        app_roster._reject_disclosure(pattern, row["appId"])
    except app_store.AppRefused as error:
        raise app_store.AppNotFound() from error
    return definition


def open_shared_or_owned_app(db: Connection, app_id: str, **scope: Unpack[_Scope]) -> _Result:
    _authorize(scope)
    with read_transaction(db):
        row = connectors._cursor(db, _ACCESS, scope["actor"].id, _roster_rev(db), app_id).fetchone()
        if row is None or row["appId"] != app_id:
            raise app_store.AppNotFound()
        access = {"accessRole": row["accessRole"], "grantedVersion": row["version"]}
        if row["accessRole"] == "owner":
            return app_store.get_app(db, app_id, **scope) | access
        catalogue = load_app_catalogue(db, **scope)
        definition = _recipient_definition(row, _restricted_pattern(db, catalogue))
        redacted = sanitize_definition_for_recipient(definition, catalogue)
        checked = app_validator.validate_app_for_preview(definition, catalogue)
        result: _Result = {k: row[k] for k in ("appId", "version", "rev", "status")}
        result.update(access, definition=redacted, liveStatus="capability_unavailable")
        if any(r.code.startswith("method_") for r in checked.blocking_refusals):
            result["liveStatus"] = "unverified_migration_required"
        elif not checked.blocking_refusals and checked.migration_previews:
            result["migrationPreview"] = checked.migration_previews[0]
            result["liveStatus"] = "obsolete_capability_schema"
        elif not (checked.blocking_refusals or checked.unavailable_block_ids):
            result["liveStatus"] = "current"
        return result


def list_accessible_apps(db: Connection, **scope: Unpack[_Scope]) -> list[_Result]:
    _authorize(scope)
    with read_transaction(db):
        rows = connectors._cursor(db, _ACCESS, scope["actor"].id, _roster_rev(db), None).fetchall()
        shared = any(row["accessRole"] != "owner" for row in rows)
        pattern = _restricted_pattern(db, load_app_catalogue(db, **scope)) if shared else None
        results = []
        for row in rows:
            if row["accessRole"] != "owner":
                try:
                    _recipient_definition(row, pattern)
                except app_store.AppNotFound:
                    continue
            keys = ("appId", "version", "rev", "status", "title", "accessRole")
            app = {key: row[key] for key in keys}
            app["grantedVersion"] = row["version"]
            if row["accessRole"] == "desk_default":
                app["approvedVersion"] = row["version"]
            results.append(app)
        return results


def _create_redacted(
    db: Connection, key: str, definition: _Object, catalogue: AppCatalogue, req: _Write
) -> _Result:
    owner = req["actor"].id
    row = app_store._owned(db, key, req["actor"], creating=True)
    if key in {"validate", "preview", "trial-grid"} or not app_validator._ID.fullmatch(key):
        raise app_store.AppRefused("invalid_app_id")
    digest, replay = app_store._operation(db, key, "create", definition, req)
    if replay is not None:
        return replay
    if row is not None:
        raise app_store.AppConflict("app_exists")
    if req["expected_rev"] != 0:
        raise app_store.AppConflict("stale_revision")
    body, stamp = app_store._json(definition), req["now"].isoformat()
    pins = [
        pin for b in definition["blocks"] if (pin := b["capabilityPin"]) and "connectorId" in pin
    ]
    columns = ("title", "purpose", "subjectType", "defaultCutoffPolicy", "audienceRequest")
    sql = "INSERT INTO app_definitions VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    content = body, app_store._json(pins), sha256(body.encode()).hexdigest()
    values = key, definition["schemaVersion"], owner, *(definition[name] for name in columns)
    db.execute(sql, (*values, *content, catalogue.catalogue_digest, owner, stamp))
    sql = """INSERT INTO app_state (app_id, owner_id, active_version, status, updated_at)
        VALUES (?, ?, 1, 'private', ?)"""
    db.execute(sql, (key, owner, stamp))
    return app_store._record(db, "create", digest, app_store._receipt(key, 1, 1), req)


def clone_app(
    db: Connection,
    source_app_id: str,
    *,
    new_app_id: str,
    operation_id: str,
    **scope: Unpack[_Scope],
) -> _Result:
    _authorize(scope)
    with write_transaction(db):
        source = open_shared_or_owned_app(db, source_app_id, **scope)
        definition = _load_definition(db, source_app_id, source["grantedVersion"])
        definition["audienceRequest"] = "private"
        catalogue = load_app_catalogue(db, **scope)
        preview = app_preview._preview_definition(definition)
        checked = app_validator.validate_app_for_preview(
            preview, catalogue, permit=lambda pin: pin[0] != app_preview._REDACTED
        )
        if refusals := checked.blocking_refusals:
            raise app_store.AppRefused(refusals[0].code)
        if checked.migration_previews:
            raise app_store.AppRefused("obsolete_capability_schema")
        req: _Write = {**scope, "operation_id": operation_id, "expected_rev": 0}
        if not checked.unavailable_block_ids:
            return app_store._create_app_in_tx(db, new_app_id, definition, req)
        redacted = sanitize_definition_for_recipient(definition, catalogue)
        return _create_redacted(db, new_app_id, redacted, catalogue, req)
