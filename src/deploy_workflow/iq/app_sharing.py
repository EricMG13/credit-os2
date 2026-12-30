"""Roster-checked access to pinned app definitions and independent private copies."""

import json
import re
import secrets
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from sqlite3 import Connection, Row
from typing import NotRequired, Unpack, cast

from deploy_workflow.accounts.store import Account, write_transaction
from deploy_workflow.iq import app_preview, connectors
from deploy_workflow.iq import app_roster as roster
from deploy_workflow.iq import app_store as store
from deploy_workflow.iq import app_validator as validator
from deploy_workflow.iq.app_catalogue import load_app_catalogue
from deploy_workflow.iq.app_store import _Result, _Scope, _Write
from deploy_workflow.iq.app_validator import AppCatalogue, _Object
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import Authority

# Prefer ownership, then an explicit grant, then the first eligible desk by ID.
_ACCESS = """WITH candidates(app_id, version, role, priority, desk_id) AS (
    SELECT app_id, active_version, 'owner', 0, '' FROM app_state WHERE owner_id=?1
    UNION ALL SELECT a.app_id, a.granted_version, 'shared', 1, a.desk_id FROM app_shares a
    JOIN app_state s ON s.app_id=a.app_id AND s.owner_id=a.owner_id AND s.status='private'
    JOIN desk_roster o ON (o.desk_id,o.account_id,o.status)=(a.desk_id,a.owner_id,'active')
    JOIN desk_roster r ON (r.desk_id,r.account_id,r.status)=(a.desk_id,?1,'active')
    WHERE a.recipient_id=?1 AND a.status='active' AND ?2>=a.granted_roster_rev
    UNION ALL SELECT d.app_id, d.approved_version, 'desk_default', 2, d.desk_id
    FROM app_desk_defaults d JOIN app_state s USING (app_id)
    JOIN desk_roster r ON (r.desk_id,r.account_id,r.status)=(d.desk_id,?1,'active')
    WHERE d.status='active' AND s.status='private' AND ?2>=1
), ranked AS (SELECT *, ROW_NUMBER() OVER (PARTITION BY app_id ORDER BY priority, desk_id) AS rank
    FROM candidates WHERE ?3 IS NULL OR app_id=?3
) SELECT r.app_id AS appId, r.version, r.role AS accessRole, s.owner_id AS ownerId,
    s.rev, s.status, d.title,
    d.definition_json FROM ranked r JOIN app_state s USING (app_id)
JOIN app_definitions d ON (d.app_id,d.version)=(r.app_id,r.version) WHERE rank=1 ORDER BY appId"""
_SHARE = """SELECT share_id AS shareId, app_id AS appId, recipient_id AS recipientId,
    desk_id AS deskId, granted_version AS grantedVersion, granted_roster_rev AS grantedRosterRev,
    status, revoked_reason AS revokedReason FROM app_shares WHERE app_id=? AND owner_id=?"""


class _GrantScope(_Scope):
    expected_roster_rev: int
    recipients: NotRequired[Mapping[int, Account] | None]
    accounts_dir: NotRequired[Path | None]
    sharing_enabled: NotRequired[bool]


def _authorize(scope: _Scope, *, sharing_enabled: bool = True) -> None:
    store._resolve_authority(scope)
    if (now := scope["now"]).utcoffset() != timedelta(0):
        raise store.AppRefused("invalid_request")
    if sharing_enabled is not True:
        raise store.AppConflict("sharing_held_pending_d04a")
    if not connectors._enabled(scope["actor"]):
        raise store.AppNotFound()
    if isinstance(authority := scope["authority"], Authority):
        scope["now"] = max(now, authority.now)


def _roster_rev(db: Connection) -> int:
    try:
        return rev if (rev := roster.current_roster_rev(db)) <= store._MAX_INT else 0
    except store.AppUnavailable:
        return 0


def _owner_active(
    owner_id: int, scope: _Scope, accounts_dir: Path | None, owners: Mapping[int, Account] | None
) -> bool:
    owner: Account | None
    if accounts_dir is not None:
        try:
            owner = roster.member_account(owner_id, scope["now"], accounts_dir=accounts_dir)
        except store.AppRefused:
            return False
    else:
        owner = owners.get(owner_id) if owners is not None else None
    return owner is not None and connectors._enabled(owner) and owner.id == owner_id


def _grant_target(db: Connection, app_id: str, scope: _GrantScope) -> tuple[Row, int]:
    if type(expected := scope["expected_roster_rev"]) is not int or expected < 0:
        raise store.AppRefused("invalid_request")
    store._active(saved := cast("Row", store._owned(db, app_id, scope["actor"])))
    if not (rev := _roster_rev(db)) or expected != rev:
        raise store.AppConflict("roster_unavailable_or_stale")
    return saved, rev


def _load_definition(db: Connection, app_id: str, version: int) -> _Object:
    sql = "SELECT definition_json FROM app_definitions WHERE app_id=? AND version=?"
    valid = type(version) is int and 1 <= version <= store._MAX_INT
    if not valid or (row := db.execute(sql, (app_id, version)).fetchone()) is None:
        raise store.AppRefused("invalid_target_version")
    return cast("_Object", json.loads(row[0]))


def _restricted_pattern(
    db: Connection, catalogue: AppCatalogue, *, entitled_issuers: AbstractSet[str] = frozenset()
) -> re.Pattern[str] | None:
    norm = roster._norm
    terms = roster._private_terms(db, entitled_issuers=entitled_issuers, include_labels=True)
    caps = catalogue.capabilities.items()
    fields = {(c, f.active_version, k) for (c, k), f in caps if f.rights.display}
    sources = {c for c, _, _ in fields}
    fields.update(catalogue.historical)
    versions = {(c, v) for c, v, _ in fields}
    sql = """SELECT v.connector_id, v.version, v.display_name, f.field_id, f.label
        FROM connector_versions v LEFT JOIN field_descriptors f
        ON (v.connector_id, v.version)=(f.connector_id, f.descriptor_version)
        WHERE json_extract(v.audience_json, '$.scope') = 'named_accounts'"""
    for connector, version, name, field, label in db.execute(sql):
        if connector not in sources:
            terms.add(norm(connector))
        if name is not None and (connector, version) not in versions:
            terms.add(norm(name))
        if label is not None and (connector, version, field) not in fields:
            terms.add(norm(label))
    return roster._disclosure_pattern(terms)


def _viewer_pattern(
    db: Connection, catalogue: AppCatalogue, scope: _Scope
) -> re.Pattern[str] | None:
    access = app_preview._access(db, scope, restricted=False)
    return _restricted_pattern(db, catalogue, entitled_issuers=access.grants)


def _check_grant(
    db: Connection, app_id: str, version: int, recipient_key: tuple[str, int], scope: _GrantScope
) -> None:
    desk, recipient_id = recipient_key
    sql = "SELECT count(*) FROM desk_roster WHERE desk_id=? AND status=? AND account_id IN (?,?)"
    if db.execute(sql, (desk, "active", scope["actor"].id, recipient_id)).fetchone()[0] != 2:
        raise store.AppForbidden("cross_desk_forbidden")
    now, authority = scope["now"], scope["authority"]
    definition = _load_definition(db, app_id, version)
    account = (
        roster.member_account(recipient_id, now, accounts_dir=scope.get("accounts_dir"))
        if (recipients := scope.get("recipients")) is None
        else recipients.get(recipient_id)
    )
    if account is None or not connectors._enabled(account) or account.id != recipient_id:
        raise store.AppRefused("recipient_unavailable")
    viewer: _Scope = {"actor": account, "authority": authority, "now": now}
    pattern = _viewer_pattern(db, load_app_catalogue(db, **viewer), viewer)
    roster._check_free_text(pattern, definition)
    roster._reject_disclosure(pattern, app_id)
    catalogue = load_app_catalogue(db, actor=scope["actor"], authority=authority, now=now)
    if not (checked := validator.validate_app_definition(definition, catalogue)).valid:
        raise store.AppRefused(checked.refusals[0].code, checked)
    roster._check_recipient_preview(db, definition, pattern, **viewer)


def _share_row(db: Connection, key: str, owner: int, share: str) -> _Result:
    rows = connectors._cursor(db, _SHARE + " AND share_id=?", key, owner, share)
    if (row := rows.fetchone()) is None:
        raise store.AppNotFound()
    return {**row}


def share_app(
    db: Connection,
    app_id: str,
    *,
    recipient_id: int,
    desk_id: str,
    granted_version: int | None = None,
    **scope: Unpack[_GrantScope],
) -> _Result:
    _authorize(scope, sharing_enabled=scope.get("sharing_enabled", False))
    owner, recipient = scope["actor"].id, recipient_id
    if type(recipient) is not int or not 1 <= recipient <= store._MAX_INT or recipient == owner:
        raise store.AppRefused("invalid_request")
    desk = roster._desk_id(desk_id)
    if granted_version is not None and (type(granted_version) is not int or granted_version < 1):
        raise store.AppRefused("invalid_request")
    with write_transaction(db):
        saved, rev = _grant_target(db, app_id, scope)
        version = saved["active_version"] if granted_version is None else granted_version
        _check_grant(db, app_id, version, (desk, recipient), scope)
        share_id, stamp = f"shr-{secrets.token_hex(12)}", scope["now"].isoformat()
        sql = """INSERT INTO app_shares VALUES (?, ?, ?, ?, ?, ?, ?, 'active', NULL, ?, ?)
            ON CONFLICT(app_id, recipient_id) WHERE status='active' DO NOTHING"""
        args = share_id, app_id, owner, recipient, desk, rev, version, stamp, stamp
        if db.execute(sql, args).rowcount != 1:
            raise store.AppConflict("share_exists")
        receipt = _share_row(db, app_id, owner, share_id)
        return {key: value for key, value in receipt.items() if key != "revokedReason"}


def confirm_share_version(
    db: Connection, app_id: str, *, share_id: str, target_version: int, **scope: Unpack[_GrantScope]
) -> _Result:
    _authorize(scope, sharing_enabled=scope.get("sharing_enabled", False))
    with write_transaction(db):
        _, rev = _grant_target(db, app_id, scope)
        share = _share_row(db, app_id, scope["actor"].id, share_id)
        if share["status"] != "active":
            raise store.AppNotFound()
        _check_grant(db, app_id, target_version, (share["deskId"], share["recipientId"]), scope)
        sql = """UPDATE app_shares SET granted_version=?, granted_roster_rev=?, updated_at=?
            WHERE share_id=?"""
        db.execute(sql, (target_version, rev, scope["now"].isoformat(), share_id))
    return {**share, "grantedVersion": target_version, "grantedRosterRev": rev}


def revoke_app_share(
    db: Connection, app_id: str, *, share_id: str, **scope: Unpack[_Scope]
) -> _Result:
    _authorize(scope)
    actor = scope["actor"]
    with write_transaction(db):
        store._owned(db, app_id, actor)
        sql = """UPDATE app_shares SET status='revoked', revoked_reason='owner_revoked',
            updated_at=? WHERE share_id=? AND app_id=? AND owner_id=? AND status='active'"""
        db.execute(sql, (scope["now"].isoformat(), share_id, app_id, actor.id))
        return _share_row(db, app_id, actor.id, share_id)


def list_app_shares(db: Connection, app_id: str, **scope: Unpack[_Scope]) -> list[_Result]:
    _authorize(scope)
    with read_transaction(db):
        store._owned(db, app_id, scope["actor"])
        rows = connectors._cursor(db, _SHARE + " ORDER BY share_id", app_id, scope["actor"].id)
        return [{**row} for row in rows]


def sanitize_definition_for_recipient(definition: _Object, catalogue: AppCatalogue) -> _Object:
    result = deepcopy(definition)
    if not isinstance(blocks := result.get("blocks"), list):
        return result
    for block in blocks:
        if isinstance(block, dict) and isinstance(pin := block.get("capabilityPin"), dict):
            try:
                validator._pin(pin, "capabilityPin", catalogue, "optional")
            except validator._Refused as error:
                if not error.preview:
                    block["capabilityPin"] = {"unavailable": True}
    return result


def _recipient_definition(row: Row, pattern: re.Pattern[str] | None) -> _Object | None:
    definition: _Object = json.loads(row["definition_json"])
    try:
        roster._check_free_text(pattern, definition)
        roster._reject_disclosure(pattern, row["appId"])
    except store.AppRefused:
        return None
    return definition


def open_shared_or_owned_app(
    db: Connection,
    app_id: str,
    *,
    accounts_dir: Path | None = None,
    owners: Mapping[int, Account] | None = None,
    **scope: Unpack[_Scope],
) -> _Result:
    _authorize(scope)
    with read_transaction(db):
        row = connectors._cursor(db, _ACCESS, scope["actor"].id, _roster_rev(db), app_id).fetchone()
        if row is None or row["appId"] != app_id:
            raise store.AppNotFound()
        access = {"accessRole": row["accessRole"], "grantedVersion": row["version"]}
        if access["accessRole"] == "owner":
            return store.get_app(db, app_id, **scope) | access
        if not _owner_active(row["ownerId"], scope, accounts_dir, owners):
            raise store.AppNotFound()
        catalogue = load_app_catalogue(db, **scope)
        pattern = _viewer_pattern(db, catalogue, scope)
        if (definition := _recipient_definition(row, pattern)) is None:
            raise store.AppNotFound()
        checked = validator.validate_app_for_preview(definition, catalogue)
        result = {k: row[k] for k in ("appId", "version", "rev", "status")} | access
        redacted = sanitize_definition_for_recipient(definition, catalogue)
        result.update(definition=redacted, liveStatus="capability_unavailable")
        if any(r.code.startswith("method_") for r in checked.blocking_refusals):
            result["liveStatus"] = "unverified_migration_required"
        elif not checked.blocking_refusals and checked.migration_previews:
            result["liveStatus"] = "obsolete_capability_schema"
            result["migrationPreview"] = checked.migration_previews[0]
        elif not (checked.blocking_refusals or checked.unavailable_block_ids):
            result["liveStatus"] = "current"
        return result


def list_accessible_apps(
    db: Connection,
    *,
    accounts_dir: Path | None = None,
    owners: Mapping[int, Account] | None = None,
    **scope: Unpack[_Scope],
) -> list[_Result]:
    _authorize(scope)
    with read_transaction(db):
        rows = connectors._cursor(db, _ACCESS, scope["actor"].id, _roster_rev(db), None).fetchall()
        owner_ids = {row["ownerId"] for row in rows if row["accessRole"] != "owner"}
        active = {key for key in owner_ids if _owner_active(key, scope, accounts_dir, owners)}
        pattern = _viewer_pattern(db, load_app_catalogue(db, **scope), scope) if active else None
        results = []
        for row in rows:
            if row["accessRole"] != "owner" and (
                row["ownerId"] not in active or _recipient_definition(row, pattern) is None
            ):
                continue
            keys = ("appId", "version", "rev", "status", "title", "accessRole")
            app = {key: row[key] for key in keys} | {"grantedVersion": row["version"]}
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
    **access: Unpack[store._AccessScope],
) -> _Result:
    _authorize(access)
    with write_transaction(db):
        source = open_shared_or_owned_app(db, source_app_id, **access)
        definition = _load_definition(db, source_app_id, source["grantedVersion"])
        definition["audienceRequest"] = "private"
        scope = store._actor_scope(access)
        catalogue = load_app_catalogue(db, **scope)
        req: _Write = {**scope, "operation_id": operation_id, "expected_rev": 0}
        if not store._check_preview_pins(definition, catalogue):
            return store._create_app_in_tx(db, new_app_id, definition, req)
        redacted = sanitize_definition_for_recipient(definition, catalogue)
        return store._create_app_in_tx(db, new_app_id, redacted, req, redacted=catalogue)
