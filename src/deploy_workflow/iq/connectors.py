"""Offline connector registry and live use policy."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from functools import partial
from typing import Any, NotRequired, TypedDict, Unpack, cast

from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq.edition_rights import Rights
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.iq.publication_authority import canonical_json

_RIGHTS = ("display", "model_processing", "retention", "quote", "export", "onward_distribution")
_REPAIRS = ("apply_repair", "suspend", "approve")


class ConnectorError(ValueError):
    def __init__(self, status: int, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.status, self.code, self.message = status, code, message or code


class ConnectorForbidden(ConnectorError):
    def __init__(self) -> None:
        super().__init__(403, "forbidden")


class ConnectorNotFound(ConnectorError):
    def __init__(self) -> None:
        super().__init__(404, "unavailable")


class ConnectorConflict(ConnectorError):
    """The revision or operation identity no longer matches."""


class ConnectorRefused(ConnectorError):
    def __init__(self, code: str) -> None:
        super().__init__(422, code)


class ConnectorUnavailable(ConnectorError):
    def __init__(self) -> None:
        super().__init__(503, "unavailable")


@dataclass(frozen=True)
class ConnectorRights:
    display: bool = False
    model_processing: bool = False
    retention: bool = False
    quote: bool = False
    export: bool = False
    onward_distribution: bool = False

    def __post_init__(self) -> None:
        for name in _RIGHTS:
            object.__setattr__(self, name, getattr(self, name) is True)

    @classmethod
    def from_policy(cls, policy: object) -> "ConnectorRights":
        return cls(*(isinstance(policy, Mapping) and policy.get(name) is True for name in _RIGHTS))

    def require(self, right: str) -> None:
        if right not in _RIGHTS or not getattr(self, right):
            raise ConnectorRefused(f"{right}_not_permitted")


class EditionConnectorRights(Rights):
    retention_allowed: bool


def _retained(right: bool, now: datetime, expires: datetime | None) -> bool:
    return right and (expires is None or now < expires)


def intersect_connector_and_edition_rights(
    connector_rights: ConnectorRights,
    edition_rights: Rights,
    *,
    now: datetime,
    retention_expires_at: datetime | None,
) -> EditionConnectorRights:
    return {
        "display": connector_rights.display and edition_rights["display"] is True,
        "process": connector_rights.model_processing and edition_rights["process"] is True,
        "quote": connector_rights.quote and edition_rights["quote"] is True,
        "export": connector_rights.export and edition_rights["export"] is True,
        "redistribute": connector_rights.onward_distribution
        and edition_rights["redistribute"] is True,
        "retention_allowed": _retained(connector_rights.retention, now, retention_expires_at),
    }


type ConnectorDefinition = dict[str, Any]
type ValidationCheck = dict[str, Any]


class _Request(TypedDict):
    expected_rev: int
    operation_id: str
    now: datetime
    definition: NotRequired[ConnectorDefinition]
    checks: NotRequired[tuple[ValidationCheck, ...]]
    action: NotRequired[str]
    reason: NotRequired[str]
    iq: NotRequired[sqlite3.Connection | None]


type ConnectorResult = dict[str, Any]


def _valid_id(value: object) -> bool:
    return type(value) is int and 0 < value < 2**63


def _enabled(account: Account) -> bool:
    return isinstance(account, Account) and account.disabled is False and _valid_id(account.id)


def _require_admin(account: Account) -> None:
    if (
        not _enabled(account)
        or type(account.profile_type) is not str
        or account.profile_type != "admin"
    ):
        raise ConnectorForbidden()


def _rows(db: sqlite3.Connection, sql: str, *params: object) -> sqlite3.Cursor:
    cursor = db.execute(sql, params)
    cursor.row_factory = sqlite3.Row
    return cursor


def _expiry(policy: object) -> datetime | None:
    raw = policy.get("retention_expires_at") if isinstance(policy, dict) else None
    if raw is None:
        return None
    try:
        if isinstance(raw, str):
            value = datetime.fromisoformat(raw)
            if value.utcoffset() == UTC.utcoffset(None):
                return value
    except ValueError:
        pass
    raise ConnectorRefused("invalid_retention_expiry")


def _audience(raw: object) -> bool:
    if not isinstance(raw, dict):
        return False
    scope, accounts, issuers = raw.get("scope"), raw.get("account_ids"), raw.get("issuer_ids")
    return (
        scope in ("all_analysts", "named_accounts", "private_issuer")
        and isinstance(accounts, list)
        and all(_valid_id(account) for account in accounts)
        and isinstance(issuers, list)
        and all(isinstance(issuer, str) and bool(issuer.strip()) for issuer in issuers)
        and (scope != "named_accounts" or bool(accounts))
        and (scope != "private_issuer" or bool(issuers))
    )


def _permits(audience: dict[str, object], account_id: object, issuer: str | None = None) -> bool:
    if not _valid_id(account_id) or not _audience(audience):
        return False
    scope, accounts = audience["scope"], cast(list[int], audience["account_ids"])
    if scope == "private_issuer":
        return issuer in cast(list[str], audience["issuer_ids"]) and (
            not accounts or account_id in accounts
        )
    return scope == "all_analysts" or account_id in accounts


def _check_override(rights: ConnectorRights, override: object) -> None:
    if override is None:
        return
    if not isinstance(override, dict) or any(
        name not in _RIGHTS or type(flag) is not bool or (flag and not getattr(rights, name))
        for name, flag in override.items()
    ):
        raise ConnectorRefused("invalid_rights_override")


_STATE = """SELECT s.*, v.version AS candidate, v.rights_json, v.audience_json,
                   a.rights_json AS active_rights,
                   EXISTS (SELECT 1 FROM connector_audit_ops op
                           WHERE op.connector_id = s.connector_id AND op.action = 'validate'
                             AND json_extract(op.result_json, '$.candidateVersion') = v.version)
                       AS verified
            FROM connector_state s JOIN connector_versions v USING (connector_id)
            JOIN connector_versions a ON a.connector_id = s.connector_id
                AND a.version = s.active_version
            WHERE s.connector_id = ? ORDER BY v.version DESC LIMIT 1"""


def _state(host: sqlite3.Connection, key: str) -> sqlite3.Row | None:
    return cast(sqlite3.Row | None, _rows(host, _STATE, key).fetchone())


def _policy(raw: str, now: datetime) -> ConnectorRights:
    policy = json.loads(raw)
    rights = ConnectorRights.from_policy(policy)
    return replace(rights, retention=_retained(rights.retention, now, _expiry(policy)))


_PIN_POLICY = """SELECT p.rights_json, a.rights_json AS active_rights, f.rights_override_json
           FROM connector_state s
           JOIN connector_versions a ON a.connector_id = s.connector_id
               AND a.version = s.active_version
           JOIN connector_versions p ON p.connector_id = s.connector_id
           JOIN field_descriptors f ON f.connector_id = p.connector_id
               AND f.descriptor_version = p.version
           WHERE s.connector_id = ? AND s.status = 'approved' AND p.version <= s.active_version
             AND p.version = ? AND f.field_id = ?"""


def effective_connector_rights(
    host: sqlite3.Connection,
    *,
    connector_id: str,
    descriptor_version: int,
    field_id: str,
    now: datetime,
) -> ConnectorRights:
    """Intersect the exact field pin and the live policy, including both expiry limits."""
    row = _rows(host, _PIN_POLICY, connector_id, descriptor_version, field_id).fetchone()
    if row is None:
        raise ConnectorNotFound()
    pinned = _policy(row["rights_json"], now)
    # An expired pin stays expired even if the descriptor explicitly permits retention.
    override = json.loads(row["rights_override_json"] or "{}") or {}
    current = _policy(row["active_rights"], now)
    allowed = {
        name: getattr(pinned, name) and getattr(current, name) and override.get(name, True) is True
        for name in _RIGHTS
    }
    return ConnectorRights(**allowed)


@dataclass(frozen=True)
class _Operation:
    key: str
    action: str
    request: _Request


def _save_definition(
    host: sqlite3.Connection, actor: Account, op: _Operation, state: sqlite3.Row | None, stamp: str
) -> int:
    data = op.request.get("definition", {})
    version = 1 if state is None else state["active_version"] + 1
    if state is not None and (
        state["status"] not in ("approved", "suspended") or state["candidate"] >= version
    ):
        raise ConnectorRefused("invalid_transition")
    if not _valid_id(data.get("version")) or data["version"] != version:
        raise ConnectorRefused("invalid_version")
    digest, binding = data["schema_sha256"], data.get("credential_binding_name")
    audience, policy = data["audience"], data["rights"]
    if binding is not None and (
        type(binding) is not str or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,63}", binding)
    ):
        raise ConnectorRefused("invalid_credential_binding")
    if type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ConnectorRefused("invalid_schema_digest")
    if not _audience(audience):
        raise ConnectorRefused("invalid_audience")
    if not isinstance(policy, dict) or any(type(policy.get(name)) is not bool for name in _RIGHTS):
        raise ConnectorRefused("invalid_rights")
    _expiry(policy)
    rights = ConnectorRights.from_policy(policy)
    dimensions = data["supported_dimensions"]
    if not isinstance(dimensions, (tuple, list)) or any(
        type(item) is not str for item in dimensions
    ):
        raise ConnectorRefused("invalid_dimensions")
    encoded = {
        name: canonical_json(data[name])
        for name in ("audience", "rights", "approved_endpoints", "supported_dimensions")
    }
    params = data | encoded | {"key": op.key, "actor": actor.id, "stamp": stamp, "binding": binding}
    host.execute(
        """INSERT INTO connector_versions VALUES
           (:key, :version, :display_name, :operator_name, :operator_contact, :source_class,
            :approved_endpoints, :binding, :schema_sha256, :audience, :supported_dimensions,
            :max_age_seconds, :cutoff_policy, :rights, :actor, :stamp)""",
        params,
    )
    for field in data.get("fields", ()):
        override = field.get("rights_override")
        _check_override(rights, override)
        if not re.fullmatch(r"[0-9a-f]{64}", field["schema_sha256"]):
            raise ConnectorRefused("invalid_descriptor_digest")
        encoded_override = canonical_json(override) if override is not None else None
        host.execute(
            """INSERT INTO field_descriptors VALUES
               (:key, :version, :field_id, :label, :unit, :scale, :currency, :period_kind,
                :definition, :limitations, :value_kind, :override_json, :schema_sha256)""",
            field | {"key": op.key, "version": version, "override_json": encoded_override},
        )
    return cast(int, version)


def _verify_checks(state: sqlite3.Row, checks: tuple[ValidationCheck, ...]) -> None:
    if state["status"] == "retired" or state["verified"]:
        raise ConnectorRefused("invalid_transition")
    audience = json.loads(state["audience_json"])
    rights = ConnectorRights.from_policy(json.loads(state["rights_json"]))
    outcomes: set[bool] = set()
    for check in checks:
        right = check.get("right")
        if right not in _RIGHTS:
            raise ConnectorRefused("invalid_validation_right")
        actual = _permits(audience, check.get("account_id"), check.get("issuer_id")) and bool(
            getattr(rights, right)
        )
        if check.get("permitted") is not actual:
            raise ConnectorRefused("validation_check_mismatch")
        outcomes.add(actual)
    if outcomes != {False, True}:
        raise ConnectorRefused("validation_checks_required")


def _target(state: sqlite3.Row, action: str) -> tuple[str, int]:
    status, active, candidate = state["status"], state["active_version"], state["candidate"]
    if status != "retired":
        if action == "retire":
            return "retired", active
        if action == "suspend" and status == "approved":
            return "suspended", active
        promotable = status in ("validated", "suspended") or candidate > active
        if action in ("approve", "apply_repair") and state["verified"]:
            if promotable or action == "apply_repair":
                return "approved", candidate
    raise ConnectorRefused("invalid_transition")


def _transition(
    host: sqlite3.Connection, actor: Account, op: _Operation, state: sqlite3.Row | None, stamp: str
) -> ConnectorResult:
    action, key = op.action, op.key
    status, active, candidate = (
        ("registered", 1, 1)
        if state is None
        else (state["status"], state["active_version"], state["candidate"])
    )
    if action == "register":
        try:
            candidate = _save_definition(host, actor, op, state, stamp)
        except (KeyError, sqlite3.IntegrityError, TypeError, UnicodeError) as error:
            raise ConnectorRefused("invalid_definition") from error
    elif state is None:
        raise ConnectorNotFound()
    elif action == "validate":
        _verify_checks(state, op.request.get("checks", ()))
        status = "validated" if status == "registered" else status
    else:
        status, active = _target(state, action)
    bump = int(action not in ("register", "validate"))
    receipt = {
        "connectorId": key,
        "activeVersion": active,
        "candidateVersion": candidate,
        "status": status,
        "rev": 1 if state is None else state["rev"] + 1,
        "policyEpoch": 1 if state is None else state["policy_epoch"] + bump,
        "invalidationSeq": 0 if state is None else state["invalidation_seq"] + bump,
        "replayed": False,
    }
    host.execute(
        """INSERT INTO connector_state
               (connector_id, active_version, status, rev, policy_epoch,
                invalidation_seq, updated_at)
           VALUES (:connectorId, :activeVersion, :status, :rev, :policyEpoch, :invalidationSeq, :at)
           ON CONFLICT(connector_id) DO UPDATE SET active_version = excluded.active_version,
               status = excluded.status, rev = excluded.rev, policy_epoch = excluded.policy_epoch,
               invalidation_seq = excluded.invalidation_seq, updated_at = excluded.updated_at""",
        receipt | {"at": stamp},
    )
    return receipt


def _record_operation(
    host: sqlite3.Connection, actor: Account, op: _Operation, stamp: str, digest: str
) -> ConnectorResult:
    expected = op.request["expected_rev"]
    identity = (op.key, actor.id, op.request["operation_id"])
    replay = host.execute(
        "SELECT payload_digest, result_json FROM connector_audit_ops"
        " WHERE connector_id = ? AND actor_id = ? AND operation_id = ?",
        identity,
    ).fetchone()
    if replay is not None:
        if replay[0] != digest:
            raise ConnectorConflict(409, "operation_conflict")
        return cast(ConnectorResult, json.loads(replay[1]) | {"replayed": True})
    state = _state(host, op.key)
    if state is None and op.action != "register":
        raise ConnectorNotFound()
    if expected != (0 if state is None else state["rev"]):
        raise ConnectorConflict(
            409, "stale_preview", "This source has changed. Review the latest impact."
        )
    result = _transition(host, actor, op, state, stamp)
    outcome = (result["rev"], result["status"], canonical_json(result))
    audit = (op.action, digest, expected, *outcome, stamp)
    host.execute(
        "INSERT INTO connector_audit_ops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", identity + audit
    )
    return result


def _lifecycle(
    action: str,
    /,
    host: sqlite3.Connection,
    *,
    connector_id: str,
    actor: Account,
    **request: Unpack[_Request],
) -> ConnectorResult:
    _require_admin(actor)
    iq = request.get("iq") if action == "repair" else None
    reason = request.get("reason")
    if action == "repair":
        action = request.get("action", "")
        _repair_action(action)
        if type(reason) is not str or not reason.strip():
            raise ConnectorRefused("reason_required")
    expected, operation_id = request["expected_rev"], request["operation_id"]
    if not all(type(value) is str and value.strip() for value in (connector_id, operation_id)):
        raise ConnectorRefused("invalid_operation")
    if type(expected) is not int or not 0 <= expected < 2**63:
        raise ConnectorRefused("invalid_revision")
    try:
        stamp = utc_text(request["now"])
        body = canonical_json(
            (action, expected, request.get("definition"), request.get("checks"), reason)
        )
    except (TypeError, ValueError) as error:
        raise ConnectorRefused("invalid_operation") from error
    op = _Operation(connector_id, action, request)
    digest = hashlib.sha256(body.encode()).hexdigest()
    with write_transaction(iq) if iq is not None else nullcontext(), write_transaction(host):
        return _record_operation(host, actor, op, stamp, digest)


register_connector = partial(_lifecycle, "register")
validate_connector = partial(_lifecycle, "validate")
approve_connector = partial(_lifecycle, "approve")
suspend_connector = partial(_lifecycle, "suspend")
retire_connector = partial(_lifecycle, "retire")
apply_connector_repair = partial(_lifecycle, "repair")


def _repair_action(action: str) -> None:
    if action not in _REPAIRS:
        raise ConnectorError(400, "invalid_action")


def _status_rights(status: str, policy: str, now: datetime) -> ConnectorRights:
    return _policy(policy, now) if status == "approved" else ConnectorRights()


def _impact_items(
    host: sqlite3.Connection, iq: sqlite3.Connection, key: str
) -> list[dict[str, object]]:
    pins = host.execute("SELECT note_id FROM note_connector_pins WHERE connector_id = ?", (key,))
    return [
        {"noteId": note, "status": status}
        for note, status in iq.execute(
            "SELECT idea_id, status FROM research_notes"
            " WHERE idea_id IN (SELECT value FROM json_each(?)) ORDER BY idea_id",
            (canonical_json([row[0] for row in pins]),),
        )
    ]


def preview_connector_impact(
    host: sqlite3.Connection,
    *,
    connector_id: str,
    action: str,
    iq: sqlite3.Connection | None = None,
) -> dict[str, object]:
    _repair_action(action)
    with _read_snapshot(iq) if iq is not None and not iq.in_transaction else nullcontext():
        # Establish the IQ snapshot before opening the host snapshot.
        notes_sql = "SELECT 1 FROM sqlite_schema WHERE name = 'research_notes' AND type = 'table'"
        if iq is not None and iq.execute(notes_sql).fetchone() is None:
            iq = None
        with _read_snapshot(host) if not host.in_transaction else nullcontext():
            state = _state(host, connector_id)
            if state is None:
                raise ConnectorNotFound()
            status, _ = _target(state, action)
            now = datetime.now(UTC)
            before = _status_rights(state["status"], state["active_rights"], now)
            after = _status_rights(status, state["rights_json"], now)
            items = _impact_items(host, iq, connector_id) if iq is not None else []
    drafts = sum(item["status"] in ("draft", "in_review") for item in items)
    return {
        "connectorId": connector_id,
        "currentRev": state["rev"],
        "currentStatus": state["status"],
        "proposedAction": action,
        "affectedDraftCount": drafts,
        "affectedEditionCount": len(items) - drafts,
        "affectedItems": items,
        "cacheInvalidationCount": 1,
        "permissionDelta": {
            name: {"before": getattr(before, name), "after": getattr(after, name)}
            for name in _RIGHTS
            if getattr(before, name) != getattr(after, name)
        },
    }


_REGISTRY = """SELECT s.*, v.display_name, v.source_class, v.audience_json, v.rights_json,
                      v.credential_binding_name AS credentialBindingName,
                      v.operator_contact, v.operator_name, v.cutoff_policy,
                      v.supported_dimensions_json, v.max_age_seconds,
                      (SELECT json_group_array(json_object(
                           'fieldId', field_id, 'label', label, 'unit', unit,
                           'limitations', limitations
                       ))
                       FROM field_descriptors f WHERE f.connector_id = s.connector_id
                         AND f.descriptor_version = s.active_version
                         AND coalesce(json_type(f.rights_override_json, '$.display'), 'true')
                             = 'true'
                      ) AS fields
               FROM connector_state s JOIN connector_versions v
                   ON v.connector_id = s.connector_id AND v.version = s.active_version
               ORDER BY s.connector_id"""


def list_connectors_admin(host: sqlite3.Connection, actor: Account) -> list[dict[str, object]]:
    _require_admin(actor)
    return [dict(row) for row in _rows(host, _REGISTRY)]


def list_connectors_analyst(host: sqlite3.Connection, actor: Account) -> list[dict[str, object]]:
    if not _enabled(actor):
        raise ConnectorNotFound()
    now = datetime.now(UTC)
    visible: list[dict[str, object]] = []
    for row in _rows(host, _REGISTRY):
        if row["status"] not in ("approved", "suspended"):
            continue
        rights = _policy(row["rights_json"], now)
        if not rights.display or not _permits(json.loads(row["audience_json"]), actor.id):
            continue
        approved = row["status"] == "approved"
        freshness = "unavailable"
        if approved and row["last_success_at"]:
            age = (now - datetime.fromisoformat(row["last_success_at"])).total_seconds()
            freshness = "fresh" if 0 <= age <= row["max_age_seconds"] else "stale"
        visible.append(
            {
                "connectorId": row["connector_id"],
                "displayName": row["display_name"],
                "sourceClass": row["source_class"],
                "cutoffPolicy": row["cutoff_policy"],
                "coverage": json.loads(row["supported_dimensions_json"]),
                "fields": json.loads(row["fields"]),
                "freshness": freshness,
                "rights": asdict(rights if approved else ConnectorRights()),
            }
        )
    return visible
