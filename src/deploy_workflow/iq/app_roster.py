"""Audited desk membership and checked publication of pinned app versions."""

import json
import os
import re
import unicodedata
from collections.abc import Iterator, Mapping
from collections.abc import Set as AbstractSet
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
from deploy_workflow.signal.feedview import read_transaction

_DESK = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_DISCLOSURE_ISSUER_LIMIT = 500
_PRIVATE_TERMS = """WITH private AS (
        SELECT connector_id, display_name, audience_json FROM connector_versions
        WHERE json_extract(audience_json, '$.scope') = 'private_issuer'
    )
    SELECT connector_id, 0 AS is_issuer FROM private
    UNION SELECT display_name, 0 FROM private
    UNION SELECT label, 0 FROM field_descriptors JOIN private USING (connector_id) WHERE ?
    UNION SELECT issuer_id, 1 FROM connector_observations JOIN private USING (connector_id)
    UNION SELECT raw_issuer, 1 FROM connector_observations JOIN private USING (connector_id)
    UNION SELECT j.value, 1 FROM private p, json_each(p.audience_json, '$.issuer_ids') j"""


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


def _authorize(scope: app_store._Scope) -> None:
    try:
        connectors._require_admin(scope["actor"])
    except connectors.ConnectorForbidden as error:
        raise app_store.AppForbidden() from error
    app_store._resolve_authority(scope)
    if scope["now"].utcoffset() is None:
        raise app_store.AppRefused("invalid_request")


def current_roster_rev(db: Connection) -> int:
    row = db.execute("SELECT value FROM schema_meta WHERE key='desk_roster_rev'").fetchone()
    value = row[0] if row is not None else None
    if type(value) is not str or not value.isascii() or not value.isdecimal():
        raise app_store.AppUnavailable()
    try:
        return int(value)
    except ValueError as error:
        raise app_store.AppUnavailable() from error


def _text(value: object) -> str:
    if type(value) is not str or "\x00" in value or not 0 < len(text := value.strip()) <= 200:
        raise app_store.AppRefused("invalid_request")
    return text


def _desk_id(value: object) -> str:
    if type(value) is not str or value != value.strip() or not _DESK.fullmatch(value):
        raise app_store.AppRefused("invalid_request")
    return value


def get_desk_roster(db: Connection, **scope: Unpack[app_store._Scope]) -> dict[str, object]:
    _authorize(scope)
    with read_transaction(db):
        rev = current_roster_rev(db)
        members = connectors._cursor(db, "SELECT * FROM desk_roster ORDER BY desk_id, account_id")
        audit = "SELECT * FROM desk_roster_audit ORDER BY audit_id DESC LIMIT 100"
        return {
            "rosterRev": rev,
            "members": [{**row} for row in members],
            "audit": [{**row} for row in connectors._cursor(db, audit)],
        }


def update_desk_roster(db: Connection, **req: Unpack[_RosterUpdate]) -> dict[str, object]:
    _authorize(req)
    desk, reason = _desk_id(req["desk_id"]), _text(req["reason"])
    account, action, expected = req["account_id"], req["action"], req["expected_roster_rev"]
    valid_account = type(account) is int and 0 < account <= app_store._MAX_INT
    valid_rev = type(expected) is int and expected >= 0
    if not valid_account or not valid_rev or action not in ("add", "remove"):
        raise app_store.AppRefused("invalid_request")
    status = "active" if action == "add" else "removed"
    admin, stamp = req["actor"].id, req["now"].isoformat()
    with write_transaction(db):
        cur = current_roster_rev(db)
        if expected != cur:
            raise app_store.AppConflict("stale_roster_rev")
        if cur >= app_store._MAX_INT:
            raise app_store.AppUnavailable()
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
    member = {"deskId": desk, "accountId": account, "action": action}
    return {**member, "status": status, "rosterRev": rev, "revokedShares": revoked}


def list_desk_defaults(db: Connection, **scope: Unpack[app_store._Scope]) -> dict[str, object]:
    _authorize(scope)
    with read_transaction(db):
        rev = current_roster_rev(db)
        rows = connectors._cursor(db, "SELECT * FROM app_desk_defaults ORDER BY desk_id, app_id")
        return {"rosterRev": rev, "defaults": [{**row} for row in rows]}


def _norm(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", app_validator._canonical(text))
    plain = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return " ".join(plain.casefold().split())


def _private_terms(
    db: Connection,
    *,
    entitled_issuers: AbstractSet[str] = frozenset(),
    include_labels: bool = False,
) -> set[str]:
    names = {
        _norm(raw)
        for raw, is_issuer in db.execute(_PRIVATE_TERMS, (include_labels,))
        if isinstance(raw, str)
        if not is_issuer or app_preview._issuer_key(raw) not in entitled_issuers
    }
    return names | {name.removeprefix("id:").removeprefix("name:").strip() for name in names}


def _disclosure_pattern(names: set[str]) -> re.Pattern[str] | None:
    terms = "|".join(map(re.escape, sorted(names - {""})))
    return re.compile(rf"(?<![a-z0-9])(?:{terms})(?![a-z0-9])") if terms else None


def _reject_disclosure(
    pattern: re.Pattern[str] | None, payload: object, *, scan_keys: bool = False
) -> None:
    if pattern is None:
        return
    for raw, key, _, _ in app_validator._walk(payload):
        if key and not scan_keys:
            continue
        try:
            if any(pattern.search(_norm(form)) for form in app_validator._decoded_forms(raw)):
                raise app_store.AppRefused("private_value_forbidden")
        except app_validator._Refused as error:
            raise app_store.AppRefused("private_value_forbidden") from error


def _copy_objects(data: dict[str, object], key: str) -> Iterator[dict[str, object]]:
    if isinstance(items := data.get(key), list):
        data[key] = copies = [obj.copy() if isinstance(obj, dict) else obj for obj in items]
        yield from (item for item in copies if isinstance(item, dict))


def _check_free_text(
    pattern: re.Pattern[str] | None, definition: dict[str, object], *, scan_keys: bool = False
) -> None:
    if pattern is None:
        return
    text = definition.copy()
    for key in ("subjectType", "defaultCutoffPolicy", "audienceRequest"):
        text.pop(key, None)
    for block in _copy_objects(text, "blocks"):
        for key in ("kind", "capabilityPin", "methodRef"):
            block.pop(key, None)
        if isinstance(pause := block.get("pauseRule"), dict):
            block["pauseRule"] = {k: v for k, v in pause.items() if k not in ("trigger", "mode")}
    for pause in _copy_objects(text, "pauseRules"):
        pause.pop("trigger", None)
        pause.pop("action", None)
    if isinstance(labels := text.get("statusTaxonomy"), dict):
        text["statusTaxonomy"] = labels = labels.copy()
        for key in ("notAttempted", "refused", "absentFullSearch", "unreadableEvidence"):
            _reject_disclosure(pattern, labels.pop(key, None), scan_keys=True)
    if isinstance(text.get("displaySettings"), dict):
        _reject_disclosure(pattern, text.pop("displaySettings"), scan_keys=True)
    _reject_disclosure(pattern, text, scan_keys=scan_keys)


def check_private_text_disclosure(db: Connection, definition: dict[str, object]) -> None:
    """Reject private source and issuer names in a template's free text."""
    _check_free_text(_disclosure_pattern(_private_terms(db)), definition, scan_keys=True)


def _strip_binding_echoes(block: dict[str, object]) -> None:
    for row in _copy_objects(block, "rows"):
        if row.pop("status", None) != "not_recorded":
            continue
        row.pop("issuerId", None)  # The unrecorded issuer comes from the preview bindings.
        if row.get("displayText") == "Not recorded":
            del row["displayText"]
    if isinstance(basis := block.get("calculationBasis"), dict):
        block["calculationBasis"] = basis = basis.copy()
        for exclusion in _copy_objects(basis, "exclusions"):
            if exclusion.get("reason") == "not_recorded":
                exclusion.pop("issuerId", None)


def _check_preview(pattern: re.Pattern[str] | None, preview: dict[str, object]) -> None:
    if pattern is None:
        return
    data = preview.copy()
    for key in ("completionStatus", "completionLabel", "liveStatus"):
        data.pop(key, None)
    for block in _copy_objects(data, "blocks"):
        block.pop("status", None)
        if block.get("message") == "Unavailable under current access.":
            del block["message"]
        _strip_binding_echoes(block)
    _reject_disclosure(pattern, data)


def _preview_issuers(db: Connection, definition: app_validator._Object) -> list[str]:
    # The owner definition has already passed schema and pin validation.
    connector_ids = {
        pin["connectorId"] for block in definition["blocks"] if (pin := block["capabilityPin"])
    }
    sql = """SELECT DISTINCT issuer_id FROM connector_observations
             WHERE connector_id=? ORDER BY issuer_id LIMIT ?"""
    issuers: set[str] = set()
    for connector in sorted(connector_ids):
        for (issuer,) in db.execute(sql, (connector, _DISCLOSURE_ISSUER_LIMIT + 1)):
            issuers.add(issuer)
            if len(issuers) > _DISCLOSURE_ISSUER_LIMIT:
                raise app_store.AppRefused("private_value_forbidden")
    return sorted(issuers)


def _check_recipient_preview(
    db: Connection,
    definition: app_validator._Object,
    pattern: re.Pattern[str] | None,
    **scope: Unpack[app_store._Scope],
) -> None:
    # Use one issuer per preview so another issuer's access cannot suppress its rows.
    for issuer in _preview_issuers(db, definition) or (None,):
        binding = {} if issuer is None else {app_preview._issuer_key(issuer): issuer}
        bound = app_preview._Bindings(binding, None, None)
        result = app_preview.preview_app(db, definition=definition, bindings=bound, **scope)
        _check_preview(pattern, result)


def member_account(account_id: int, now: datetime, *, accounts_dir: Path | None = None) -> Account:
    """Resolve a current account from the configured directory for a recipient preview."""
    folder = accounts_dir or Path(os.environ.get(ACCOUNTS_DIR_ENV, ""))
    path = folder / "accounts.db"
    try:
        if not folder.is_absolute() or folder.is_symlink() or path.is_symlink():
            raise app_store.AppRefused("recipient_unavailable")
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
    except (Error, OSError, TypeError, ValueError) as error:
        raise app_store.AppRefused("recipient_unavailable") from error
    if account is None or not connectors._enabled(account):
        raise app_store.AppRefused("recipient_unavailable")
    return account


def _check_activation(
    db: Connection,
    scope: _DefaultUpdate,
    rev: int,
    recipients: Mapping[int, Account],
    accounts_dir: Path | None,
) -> None:
    from deploy_workflow.iq import app_sharing

    sql = """SELECT account_id FROM desk_roster
        WHERE desk_id=? AND status='active' ORDER BY account_id"""
    if rev < 1 or not (members := db.execute(sql, (scope["desk_id"],)).fetchall()):
        raise app_store.AppConflict("roster_unavailable_or_stale")
    sql = """SELECT s.status, s.owner_id, d.definition_json FROM app_state s
        LEFT JOIN app_definitions d ON d.app_id=s.app_id AND d.version=? WHERE s.app_id=?"""
    saved = connectors._cursor(db, sql, scope["approved_version"], scope["app_id"]).fetchone()
    if saved is not None and saved["status"] != "private":
        raise app_store.AppConflict("app_archived")
    if saved is None or saved["definition_json"] is None:
        raise app_store.AppNotFound()
    authority, now = scope["authority"], scope["now"]
    definition = _validated_default(db, saved, scope, recipients, accounts_dir)
    for (member_id,) in members:
        recipient = recipients.get(member_id) or member_account(
            member_id, now, accounts_dir=accounts_dir
        )
        if not connectors._enabled(recipient) or recipient.id != member_id:
            raise app_store.AppRefused("recipient_unavailable")
        viewer = app_store._Scope(actor=recipient, authority=authority, now=now)
        pattern = app_sharing._viewer_pattern(db, load_app_catalogue(db, **viewer), viewer)
        _reject_disclosure(pattern, scope["app_id"])
        _check_free_text(pattern, definition)
        _check_recipient_preview(db, definition, pattern, **viewer)


def _validated_default(
    db: Connection,
    saved: Row,
    scope: _DefaultUpdate,
    recipients: Mapping[int, Account],
    accounts_dir: Path | None,
) -> app_validator._Object:
    authority, now, actor = scope["authority"], scope["now"], scope["actor"]
    owner_id = saved["owner_id"]
    owner = recipients.get(owner_id, actor if owner_id == actor.id else None)
    if owner is None and owner_id not in recipients:
        owner = member_account(owner_id, now, accounts_dir=accounts_dir)
    if owner is None or not connectors._enabled(owner) or owner.id != owner_id:
        raise app_store.AppRefused("recipient_unavailable")
    try:
        definition = json.loads(saved["definition_json"])
        if not isinstance(definition, dict):
            raise app_store.AppRefused("invalid_json")
        catalogue = load_app_catalogue(db, actor=owner, authority=authority, now=now)
        validation = app_validator.validate_app_definition(definition, catalogue)
    except (app_validator.InvalidAppJsonError, json.JSONDecodeError, RecursionError) as error:
        raise app_store.AppRefused("invalid_json") from error
    if not validation.valid:
        raise app_store.AppRefused(validation.refusals[0].code, validation)
    return definition


def set_desk_default(
    db: Connection,
    *,
    sharing_enabled: bool = False,
    recipients: Mapping[int, Account] | None = None,
    accounts_dir: Path | None = None,
    **req: Unpack[_DefaultUpdate],
) -> dict[str, object]:
    _authorize(req)
    status = req["status"]
    if status == "active" and sharing_enabled is not True:
        raise app_store.AppConflict("sharing_held_pending_d04a")
    if status not in ("active", "withdrawn"):
        raise app_store.AppRefused("invalid_request")
    desk, app_id, reason = _desk_id(req["desk_id"]), _text(req["app_id"]), _text(req["reason"])
    version = req["approved_version"]
    if type(version) is not int or not 1 <= version <= app_store._MAX_INT:
        raise app_store.AppRefused("invalid_request")
    req["app_id"] = app_id
    actor, now = req["actor"], req["now"]
    with write_transaction(db):
        rev = current_roster_rev(db)
        if status == "active":
            _check_activation(db, req, rev, recipients or {}, accounts_dir)
        else:
            sql = "SELECT 1 FROM app_definitions WHERE app_id=? AND version=?"
            if db.execute(sql, (app_id, version)).fetchone() is None:
                raise app_store.AppNotFound()
        upsert = """INSERT INTO app_desk_defaults VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(desk_id, app_id) DO UPDATE SET approved_version=excluded.approved_version,
            status=excluded.status, approved_by=excluded.approved_by, reason=excluded.reason,
            updated_at=excluded.updated_at"""
        db.execute(upsert, (desk, app_id, version, status, actor.id, reason, now.isoformat()))
    target = {"deskId": desk, "appId": app_id, "approvedVersion": version}
    return {**target, "status": status, "rosterRev": rev}
