import hashlib
import json
import re
from collections.abc import Callable, Iterator, Mapping
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import partial
from sqlite3 import Connection as Db
from sqlite3 import Cursor, IntegrityError, Row
from typing import Any, NotRequired, TypedDict, Unpack, cast

from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq.edition_rights import Rights
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.iq.publication_authority import canonical_json
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.storage_core.external_authority import Authority, AuthorityUnavailableError

_RIGHTS = ("display", "model_processing", "retention", "quote", "export", "onward_distribution")
_ACTIONS = ("approve", "apply_repair", "suspend")
_SHA = re.compile("[0-9a-f]{64}")
_BINDING = re.compile("[A-Z][A-Z0-9_]{1,63}")
type ConnectorResult = dict[str, Any]
type Projection = dict[str, object]
type AuthoritySource = Authority | Callable[[], Authority] | None


class ConnectorError(ValueError):
    def __init__(self, status: int, code: str, message: str | None = None) -> None:
        self.status, self.code, self.message = status, code, message or code
        super().__init__(self.message)


class ConnectorForbidden(ConnectorError):
    def __init__(self) -> None:
        super().__init__(403, "forbidden")


class ConnectorNotFound(ConnectorError):
    def __init__(self) -> None:
        super().__init__(404, "unavailable")


class ConnectorConflict(ConnectorError):
    pass


class ConnectorRefused(ConnectorError):
    def __init__(self, code: str, *, status: int = 422) -> None:
        super().__init__(status, code)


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
    def from_policy(cls, policy: object, *, now: datetime | None = None) -> "ConnectorRights":
        flags = {name: isinstance(policy, Mapping) and policy.get(name) is True for name in _RIGHTS}
        if now is not None and isinstance(policy, Mapping):
            expiry = _expiry(policy)
            flags["retention"] = flags["retention"] and (expiry is None or now < expiry)
        return cls(**flags)

    def require(self, right: str) -> None:
        if right not in _RIGHTS or not getattr(self, right):
            raise ConnectorRefused(f"{right}_not_permitted")


class EditionConnectorRights(Rights):
    retention_allowed: bool


def intersect_connector_and_edition_rights(
    connector_rights: ConnectorRights,
    edition_rights: Rights,
    *,
    now: datetime,
    retention_expires_at: datetime | None,
) -> EditionConnectorRights:
    survives = retention_expires_at is None or now < retention_expires_at
    redistributes = edition_rights["redistribute"] is True
    return {
        "display": connector_rights.display and edition_rights["display"] is True,
        "process": connector_rights.model_processing and edition_rights["process"] is True,
        "quote": connector_rights.quote and edition_rights["quote"] is True,
        "export": connector_rights.export and edition_rights["export"] is True,
        "redistribute": connector_rights.onward_distribution and redistributes,
        "retention_allowed": connector_rights.retention and survives,
    }


def _expiry(policy: Mapping[str, object]) -> datetime | None:
    raw = policy.get("retention_expires_at")
    if raw is None:
        return None
    try:
        expiry = datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError as error:
        raise ConnectorRefused("invalid_retention_expiry") from error
    if expiry is None or expiry.utcoffset() != UTC.utcoffset(None):
        raise ConnectorRefused("invalid_retention_expiry")
    return expiry


class _Request(TypedDict):
    connector_id: str
    actor: Account
    expected_rev: int
    operation_id: str
    now: datetime
    definition: NotRequired[dict[str, Any]]
    checks: NotRequired[tuple[dict[str, Any], ...]]
    action: NotRequired[str]
    reason: NotRequired[str]
    iq: NotRequired[Db | None]
    target_version: NotRequired[int | None]


def _valid_id(value: object) -> bool:
    return type(value) is int and 0 < value < 2**63


def _enabled(actor: Account) -> bool:
    return isinstance(actor, Account) and actor.disabled is False and _valid_id(actor.id)


def _require_admin(actor: Account) -> None:
    if not _enabled(actor) or type(actor.profile_type) is not str or actor.profile_type != "admin":
        raise ConnectorForbidden()


def _cursor(db: Db, sql: str, *params: object) -> Cursor:
    cursor = db.cursor()
    cursor.row_factory = Row
    return cursor.execute(sql, params)


def _audience(raw: object) -> bool:
    if not isinstance(raw, dict):
        return False
    scope, accounts, issuers = (raw.get(key) for key in ("scope", "account_ids", "issuer_ids"))
    if type(scope) is not str or not isinstance(accounts, list) or not isinstance(issuers, list):
        return False
    ids = all(map(_valid_id, accounts)) and all(type(i) is str and i.strip() for i in issuers)
    valid_scopes = ("all_analysts", "named_accounts", "private_issuer")
    return (
        ids
        and scope in valid_scopes
        and (scope != "named_accounts" or bool(accounts))
        and (scope != "private_issuer" or bool(issuers))
    )


def _permits(audience: dict[str, Any], account: object, issuer: str | None = None) -> bool:
    if not _valid_id(account) or not _audience(audience):
        return False
    scope, accounts = audience["scope"], audience["account_ids"]
    if scope != "private_issuer":
        return bool(scope == "all_analysts" or account in accounts)
    return issuer in audience["issuer_ids"] and (not accounts or account in accounts)


def effective_connector_rights(
    host: Db,
    *,
    connector_id: str,
    descriptor_version: int,
    field_id: str,
    now: datetime,
) -> ConnectorRights:
    sql = """SELECT p.rights_json, a.rights_json, f.rights_override_json
        FROM connector_state s JOIN connector_versions a USING (connector_id)
        JOIN connector_versions p USING (connector_id) JOIN field_descriptors f USING (connector_id)
        WHERE s.connector_id = ? AND s.status = 'approved' AND a.version = s.active_version
          AND p.version = ? AND f.descriptor_version = p.version AND f.field_id = ?
          AND EXISTS (SELECT 1 FROM connector_audit_ops op WHERE op.connector_id = s.connector_id
                      AND op.action IN ('approve', 'apply_repair')
                      AND json_extract(op.result_json, '$.activeVersion') = p.version)"""
    row = host.execute(sql, (connector_id, descriptor_version, field_id)).fetchone()
    if row is None:
        raise ConnectorNotFound()
    pinned, active, override = map(json.loads, (row[0], row[1], row[2] or "{}"))
    old, live = (asdict(ConnectorRights.from_policy(p, now=now)) for p in (pinned, active))
    field = override or {}
    return ConnectorRights(
        **{r: old[r] and live[r] and field.get(r, True) is True for r in _RIGHTS}
    )


def _save_definition(host: Db, data: dict[str, Any], version: int) -> None:
    if not _valid_id(data.get("version")) or data["version"] != version:
        raise ConnectorRefused("invalid_version")
    binding = data.get("credential_binding_name")
    if binding is not None and (type(binding) is not str or not _BINDING.fullmatch(binding)):
        raise ConnectorRefused("invalid_credential_binding")
    policy, dimensions = data["rights"], data["supported_dimensions"]
    if not _audience(data["audience"]):
        raise ConnectorRefused("invalid_audience")
    if not isinstance(policy, dict) or any(type(policy.get(name)) is not bool for name in _RIGHTS):
        raise ConnectorRefused("invalid_rights")
    if not isinstance(dimensions, (tuple, list)) or not all(type(x) is str for x in dimensions):
        raise ConnectorRefused("invalid_dimensions")
    _expiry(policy)
    columns = ("audience", "rights", "approved_endpoints", "supported_dimensions")
    encoded = {name: canonical_json(data[name]) for name in columns}
    sql = """INSERT INTO connector_versions VALUES
        (:key, :version, :display_name, :operator_name, :operator_contact, :source_class,
         :approved_endpoints, :binding, :schema_sha256, :audience, :supported_dimensions,
         :max_age_seconds, :cutoff_policy, :rights, :actor, :stamp)"""
    host.execute(sql, data | encoded | {"binding": binding})
    sql = """INSERT INTO field_descriptors VALUES
        (:key, :version, :field_id, :label, :unit, :scale, :currency, :period_kind,
         :definition, :limitations, :value_kind, :override, :schema_sha256)"""
    for field in data.get("fields", ()):
        override = field.get("rights_override")
        flags = override if isinstance(override, dict) else {}
        narrows = all(r in _RIGHTS and type(v) is bool and v <= policy[r] for r, v in flags.items())
        if override is not None and (not isinstance(override, dict) or not narrows):
            raise ConnectorRefused("invalid_rights_override")
        if not _SHA.fullmatch(field["schema_sha256"]):
            raise ConnectorRefused("invalid_descriptor_digest")
        params = {"override": None if override is None else canonical_json(override)}
        host.execute(sql, field | params | {"key": data["key"], "version": version})


def _state(host: Db, key: str) -> Row | None:
    sql = """SELECT s.*, v.version AS candidate, v.rights_json, v.audience_json
             FROM connector_state s JOIN connector_versions v USING (connector_id)
             WHERE s.connector_id = ? ORDER BY v.version DESC LIMIT 1"""
    return cast(Row | None, _cursor(host, sql, key).fetchone())


def _verified(host: Db, key: str, target: int | None) -> int | None:
    sql = """SELECT max(json_extract(result_json, '$.candidateVersion')) AS version
        FROM connector_audit_ops WHERE connector_id = ? AND action = 'validate'
          AND (? IS NULL OR json_extract(result_json, '$.candidateVersion') = ?)"""
    return cast(int | None, host.execute(sql, (key, target, target)).fetchone()[0])


def _target(host: Db, state: Row, action: str, target: int | None) -> tuple[str, int]:
    status, active = state["status"], int(state["active_version"])
    if status == "retired":
        raise ConnectorRefused("invalid_transition")
    if target is None and (action == "retire" or (action == "suspend" and status == "approved")):
        return ("retired" if action == "retire" else "suspended"), active
    if action in ("approve", "apply_repair") and (target is None or _valid_id(target)):
        version = _verified(host, state["connector_id"], target)
        restoring = status in ("validated", "suspended") or action == "apply_repair"
        if version is not None and (version > active or (version == active and restoring)):
            return "approved", version
    raise ConnectorRefused("invalid_transition")


def _transition(host: Db, action: str, req: _Request, row: Row | None, at: str) -> Projection:
    key = req["connector_id"]
    status = row["status"] if row is not None else "registered"
    candidate, active = (row["candidate"], row["active_version"]) if row is not None else (0, 1)
    if action == "register":
        candidate += 1
        params = {"key": key, "actor": req["actor"].id, "stamp": at}
        try:
            _save_definition(host, req.get("definition", {}) | params, candidate)
        except (KeyError, IntegrityError, TypeError, UnicodeError) as error:
            raise ConnectorRefused("invalid_definition") from error
    elif action == "validate":
        assert row is not None
        if _verified(host, key, candidate) is not None:
            raise ConnectorRefused("invalid_transition")
        _verify_checks(row, req)
        status = "validated" if status == "registered" else status
    else:
        assert row is not None
        status, active = _target(host, row, action, req.get("target_version"))
    bump = int(action not in ("register", "validate"))
    sql = """INSERT INTO connector_state (connector_id, active_version, status, updated_at)
             VALUES (?, ?, ?, ?) ON CONFLICT(connector_id) DO UPDATE SET
                 active_version = excluded.active_version, status = excluded.status,
                 updated_at = excluded.updated_at, rev = rev + 1,
                 policy_epoch = policy_epoch + ?, invalidation_seq = invalidation_seq + ?
             RETURNING connector_id AS connectorId, active_version AS activeVersion, status, rev,
                       policy_epoch AS policyEpoch, invalidation_seq AS invalidationSeq"""
    receipt = dict(_cursor(host, sql, key, active, status, at, bump, bump).fetchone())
    return receipt | {"candidateVersion": candidate, "replayed": False}


def _record(host: Db, action: str, req: _Request, at: str, digest: str) -> ConnectorResult:
    key, expected = req["connector_id"], req["expected_rev"]
    identity = (key, req["actor"].id, req["operation_id"])
    sql = """SELECT payload_digest, result_json FROM connector_audit_ops
             WHERE connector_id = ? AND actor_id = ? AND operation_id = ?"""
    if replay := host.execute(sql, identity).fetchone():
        if replay[0] != digest:
            raise ConnectorConflict(409, "operation_conflict")
        return cast(ConnectorResult, json.loads(replay[1]) | {"replayed": True})
    state = _state(host, key)
    if state is None and action != "register":
        raise ConnectorNotFound()
    if expected != (0 if state is None else state["rev"]):
        message = "This source has changed. Review the latest impact."
        raise ConnectorConflict(409, "stale_preview", message)
    if state is not None and state["status"] == "retired":
        raise ConnectorRefused("invalid_transition")
    result = _transition(host, action, req, state, at)
    outcome = (result["rev"], result["status"], canonical_json(result))
    audit = (action, digest, expected, *outcome, at)
    sql = "INSERT INTO connector_audit_ops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    host.execute(sql, identity + audit)
    return result


def _permissions(host: Db, key: str, ver: int, status: str, now: datetime) -> Projection:
    sql = """SELECT rights_json, audience_json FROM connector_versions
             WHERE connector_id = ? AND version = ?"""
    rights, audience = map(json.loads, host.execute(sql, (key, ver)).fetchone())
    flags = ConnectorRights.from_policy(rights if status == "approved" else None, now=now)
    audience = {f"audience.{key}": audience[key] for key in ("scope", "account_ids", "issuer_ids")}
    return asdict(flags) | audience | {"retention_expires_at": rights.get("retention_expires_at")}


def _impact_items(host: Db, iq: Db, key: str) -> list[dict[str, object]]:
    pins_sql = "SELECT json_group_array(note_id) FROM note_connector_pins WHERE connector_id = ?"
    pins = host.execute(pins_sql, (key,)).fetchone()[0]
    sql = """SELECT idea_id, status FROM research_notes
             WHERE idea_id IN (SELECT value FROM json_each(?)) ORDER BY idea_id"""
    return [{"noteId": note, "status": status} for note, status in iq.execute(sql, (pins,))]


def _verify_checks(state: Row, request: _Request) -> None:
    audience = json.loads(state["audience_json"])
    rights = ConnectorRights.from_policy(json.loads(state["rights_json"]), now=request["now"])
    outcomes = set()
    for check in request.get("checks", ()):
        right = check.get("right")
        if right not in _RIGHTS:
            raise ConnectorRefused("invalid_validation_right")
        eligible = _permits(audience, check.get("account_id"), check.get("issuer_id"))
        allowed = eligible and getattr(rights, right) is True
        if check.get("permitted") is not allowed:
            raise ConnectorRefused("validation_check_mismatch")
        outcomes.add(allowed)
    if outcomes != {False, True}:
        raise ConnectorRefused("validation_checks_required")


def _lock_order(host: Db, iq: Db | None) -> None:
    if iq is not None and (host.in_transaction or iq is host):
        raise ValueError("Acquire IQ before host.")


def _lifecycle(action: str, /, host: Db, **request: Unpack[_Request]) -> ConnectorResult:
    _require_admin(request["actor"])
    iq = request.get("iq") if action == "repair" else None
    reason, target = request.get("reason"), request.get("target_version")
    if action == "repair":
        action = request.get("action", "")
        if action not in _ACTIONS:
            raise ConnectorError(400, "invalid_action")
        if type(reason) is not str or not reason.strip():
            raise ConnectorRefused("reason_required")
    identifiers = request["connector_id"], request["operation_id"]
    if not all(type(value) is str and value.strip() for value in identifiers):
        raise ConnectorRefused("invalid_operation")
    expected = request["expected_rev"]
    if type(expected) is not int or not 0 <= expected < 2**63:
        raise ConnectorRefused("invalid_revision")
    payload = (action, expected, request.get("definition"), request.get("checks"), reason)
    try:
        at = utc_text(request["now"])
        encoded = canonical_json(payload if target is None else (*payload, target))
    except (TypeError, ValueError) as error:
        raise ConnectorRefused("invalid_operation") from error
    _lock_order(host, iq)
    with write_transaction(iq) if iq is not None else nullcontext(), write_transaction(host):
        return _record(host, action, request, at, hashlib.sha256(encoded.encode()).hexdigest())


register_connector = partial(_lifecycle, "register")
validate_connector = partial(_lifecycle, "validate")
approve_connector = partial(_lifecycle, "approve")
suspend_connector = partial(_lifecycle, "suspend")
retire_connector = partial(_lifecycle, "retire")
apply_connector_repair = partial(_lifecycle, "repair")


def preview_connector_impact(
    host: Db,
    *,
    connector_id: str,
    action: str,
    iq: Db | None = None,
    target_version: int | None = None,
) -> Projection:
    if action not in _ACTIONS:
        raise ConnectorError(400, "invalid_action")
    _lock_order(host, iq)
    with _read_snapshot(iq) if iq is not None and not iq.in_transaction else nullcontext():
        # The first IQ read establishes the snapshot before host access.
        if iq is not None and not has_table(iq, "research_notes"):
            iq = None
        with _read_snapshot(host) if not host.in_transaction else nullcontext():
            state = _state(host, connector_id)
            if state is None:
                raise ConnectorNotFound()
            status, version = _target(host, state, action, target_version)
            now = datetime.now(UTC)
            before = _permissions(host, connector_id, state["active_version"], state["status"], now)
            after = _permissions(host, connector_id, version, status, now)
            items = _impact_items(host, iq, connector_id) if iq is not None else []
    drafts = sum(item["status"] in ("draft", "in_review") for item in items)
    changed = (key for key in after if before[key] != after[key])
    delta = {key: {"before": before[key], "after": after[key]} for key in changed}
    current = {"currentRev": state["rev"], "currentStatus": state["status"]}
    affected = {"affectedDraftCount": drafts, "affectedEditionCount": len(items) - drafts}
    proposal = {"connectorId": connector_id, "proposedAction": action, "permissionDelta": delta}
    return current | proposal | affected | {"affectedItems": items, "cacheInvalidationCount": 1}


_REGISTRY = """SELECT s.*, v.display_name, v.source_class, v.audience_json, v.rights_json,
    v.credential_binding_name AS credentialBindingName, v.operator_contact, v.operator_name,
    v.cutoff_policy, v.supported_dimensions_json, v.max_age_seconds,
    (SELECT json_group_array(json_object('fieldId', field_id, 'label', label, 'unit', unit,
                'limitations', limitations)) FROM field_descriptors f
     WHERE (f.connector_id, f.descriptor_version) = (s.connector_id, s.active_version)
       AND coalesce(json_type(f.rights_override_json, '$.display'), 'true') = 'true') AS fields
    FROM connector_state s JOIN connector_versions v
      ON (v.connector_id, v.version) = (s.connector_id, s.active_version)
    WHERE (? IS NULL OR s.connector_id = ?) ORDER BY s.connector_id"""


def list_connectors_admin(host: Db, actor: Account) -> list[Projection]:
    _require_admin(actor)
    return [dict(row) for row in _cursor(host, _REGISTRY, None, None)]


class _Lookup(TypedDict):
    actor: Account
    connector_id: str
    authority: NotRequired[AuthoritySource]
    now: NotRequired[datetime]


def _accessible(db: Db, actor: Account, auth: AuthoritySource, key: str | None) -> Iterator[Row]:
    if not _enabled(actor):
        raise ConnectorNotFound()
    try:
        live = auth() if callable(auth) else auth
    except AuthorityUnavailableError as error:
        raise ConnectorUnavailable() from error
    denied = live.suspended_connectors if live is not None else frozenset()
    for row in _cursor(db, _REGISTRY, key, key):
        if row["status"] not in ("approved", "suspended") or row["connector_id"] in denied:
            continue
        if _permits(json.loads(row["audience_json"]), actor.id):
            yield row


def _project(row: Row, now: datetime) -> Projection | None:
    rights = ConnectorRights.from_policy(json.loads(row["rights_json"]), now=now)
    if not rights.display:
        return None
    freshness = "unavailable"
    if row["status"] != "approved":
        rights = ConnectorRights()
    elif row["last_success_at"]:
        age = (now - datetime.fromisoformat(row["last_success_at"])).total_seconds()
        freshness = "fresh" if 0 <= age <= row["max_age_seconds"] else "stale"
    identity = {"connectorId": row["connector_id"], "displayName": row["display_name"]}
    source = {"sourceClass": row["source_class"], "cutoffPolicy": row["cutoff_policy"]}
    scope = {"coverage": json.loads(row["supported_dimensions_json"]), "freshness": freshness}
    fields = {"fields": json.loads(row["fields"]), "rights": asdict(rights)}
    return identity | source | scope | fields


def list_connectors_analyst(host: Db, actor: Account) -> list[Projection]:
    now = datetime.now(UTC)
    return [view for row in _accessible(host, actor, None, None) if (view := _project(row, now))]


def lookup_connector_analyst(host: Db, **scope: Unpack[_Lookup]) -> Projection:
    rows = _accessible(host, scope["actor"], scope.get("authority"), scope["connector_id"])
    row = next(rows, None)
    if row is not None and (view := _project(row, scope.get("now") or datetime.now(UTC))):
        return view
    raise ConnectorNotFound()


def project_connector_for_model[T](host: Db, *, payload: T, **scope: Unpack[_Lookup]) -> T:
    rows = _accessible(host, scope["actor"], scope.get("authority"), scope["connector_id"])
    row = next(rows, None)
    if row is None:
        raise ConnectorNotFound()
    policy = ConnectorRights.from_policy(json.loads(row["rights_json"]))
    if row["status"] == "approved" and policy.model_processing:
        return payload
    raise ConnectorRefused("model_processing_not_permitted", status=403)


def evaluate_value_compatibility(
    *,
    value_text: str | None,
    expected_currency: str | None,
    actual_currency: str | None,
    expected_definition: str,
    actual_definition: str,
) -> dict[str, str | None]:
    expected = expected_currency, expected_definition
    if value_text is not None and expected != (actual_currency, actual_definition):
        return {"status": "incompatible", "value_text": None}
    return {"status": "missing" if value_text is None else "fresh", "value_text": value_text}
