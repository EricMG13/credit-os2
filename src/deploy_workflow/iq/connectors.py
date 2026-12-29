import hashlib
import json
import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from sqlite3 import Connection as Db
from sqlite3 import Cursor, IntegrityError, Row
from typing import Any, NotRequired, TypedDict, Unpack, cast
from urllib.parse import urlsplit

from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq.edition_rights import Rights
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.iq.publication_authority import canonical_json
from deploy_workflow.iq.thesis import _positive_id
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.research.webfetch import UrlRefused, check_url
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)

_RIGHTS = ("display", "model_processing", "retention", "quote", "export", "onward_distribution")
_ACTIONS = ("approve", "apply_repair", "suspend")
_SHA = re.compile("[0-9a-f]{64}")
_BINDING = re.compile("[A-Z][A-Z0-9_]{1,63}")
_AUDIENCE_KEYS = frozenset({"scope", "account_ids", "issuer_ids"})
_POLICY_KEYS = frozenset((*_RIGHTS, "retention_expires_at"))
_DEFINITION_TEXT = (
    "display_name",
    "operator_name",
    "operator_contact",
    "source_class",
    "schema_sha256",
    "cutoff_policy",
)
_FIELD_TEXT = (
    "field_id",
    "label",
    "unit",
    "scale",
    "period_kind",
    "definition",
    "limitations",
    "value_kind",
    "schema_sha256",
)
_FIELD_KEYS = frozenset((*_FIELD_TEXT, "currency", "rights_override"))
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
        if now is not None and isinstance(policy, Mapping) and (expiry := _expiry(policy)):
            flags["retention"] = flags["retention"] and now < expiry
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
    if (raw := policy.get("retention_expires_at")) is None:
        return None
    try:
        expiry = datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError as error:
        raise ConnectorRefused("invalid_retention_expiry") from error
    if expiry is None or expiry.utcoffset() != UTC.utcoffset(None):
        raise ConnectorRefused("invalid_retention_expiry")
    return expiry


class _AuthorityScope(TypedDict, total=False):
    authority: AuthoritySource
    outside: Sequence[Path]


class _Request(_AuthorityScope):
    connector_id: str
    actor: Account
    expected_rev: int
    operation_id: str
    now: datetime
    clock: NotRequired[Callable[[], datetime]]
    definition: NotRequired[dict[str, Any]]
    checks: NotRequired[tuple[dict[str, Any], ...]]
    action: NotRequired[str]
    reason: NotRequired[str]
    iq: NotRequired[Db | None]
    target_version: NotRequired[int | None]
    expected_impact_digest: NotRequired[str | None]


def _enabled(actor: Account) -> bool:
    return (
        isinstance(actor, Account)
        and actor.disabled is False
        and _positive_id(actor.id)
        and actor.profile_type in ("analyst", "admin")
    )


def _require_admin(actor: Account) -> None:
    if not _enabled(actor) or type(actor.profile_type) is not str or actor.profile_type != "admin":
        raise ConnectorForbidden()


def _cursor(db: Db, sql: str, *params: object) -> Cursor:
    cursor = db.cursor()
    cursor.row_factory = Row
    return cursor.execute(sql, params)


def _live_authority(source: AuthoritySource, outside: Sequence[Path]) -> Authority | None:
    try:
        if source is None:
            return read_authority(outside=outside)
        authority = source() if callable(source) else source
    except AuthorityUnavailableError as error:
        cause = error.__cause__
        missing_env = isinstance(cause, KeyError) and cause.args == (AUTHORITY_ENV,)
        if source is None and missing_env:
            # No configured authority is the offline case. A configured outage is a 503.
            return None
        raise ConnectorUnavailable() from error
    if not isinstance(authority, Authority):
        raise ConnectorUnavailable()
    return authority


def _effective_now(now: datetime, live: Authority | None) -> datetime:
    return max(now, live.now) if live is not None else now


def _audience(raw: object) -> bool:
    if not isinstance(raw, dict) or raw.keys() != _AUDIENCE_KEYS:
        return False
    scope, accounts, issuers = (raw.get(key) for key in ("scope", "account_ids", "issuer_ids"))
    if type(scope) is not str or not isinstance(accounts, list) or not isinstance(issuers, list):
        return False
    ids = all(map(_positive_id, accounts)) and all(type(i) is str and i.strip() for i in issuers)
    return (
        ids
        and scope in ("all_analysts", "named_accounts", "private_issuer")
        and (scope != "named_accounts" or bool(accounts))
        and (scope != "private_issuer" or bool(issuers))
    )


def _permits(audience: dict[str, Any], account: object, issuer: str | None = None) -> bool:
    if not _positive_id(account) or not _audience(audience):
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
    **scope: Unpack[_AuthorityScope],
) -> ConnectorRights:
    live = _live_authority(scope.get("authority"), scope.get("outside", ()))
    if live is not None and connector_id in live.suspended_connectors:
        return ConnectorRights()
    sql = """SELECT p.rights_json, a.rights_json, f.rights_override_json,
                    af.field_id, af.rights_override_json
        FROM connector_state s JOIN connector_versions a USING (connector_id)
        JOIN connector_versions p USING (connector_id) JOIN field_descriptors f USING (connector_id)
        LEFT JOIN field_descriptors af
          ON (af.connector_id, af.descriptor_version, af.field_id)
           = (s.connector_id, a.version, f.field_id)
        WHERE s.connector_id = ? AND s.status = 'approved' AND a.version = s.active_version
          AND p.version = ? AND f.descriptor_version = p.version AND f.field_id = ?
          AND EXISTS (SELECT 1 FROM connector_audit_ops op WHERE op.connector_id = s.connector_id
                      AND op.action IN ('approve', 'apply_repair')
                      AND json_extract(op.result_json, '$.activeVersion') = p.version)"""
    row = host.execute(sql, (connector_id, descriptor_version, field_id)).fetchone()
    if row is None:
        raise ConnectorNotFound()
    if row[3] is None:
        return ConnectorRights()
    decision_now = _effective_now(now, live)
    policies = (ConnectorRights.from_policy(json.loads(raw), now=decision_now) for raw in row[:2])
    pinned, active = policies
    old, current = _field_rights(pinned, row[2]), _field_rights(active, row[4])
    return ConnectorRights(**{r: old[r] and current[r] for r in _RIGHTS})


def _field_rights(policy: ConnectorRights, raw: str | None) -> dict[str, bool]:
    override = {} if raw is None else json.loads(raw)
    return {
        right: getattr(policy, right)
        and isinstance(override, dict)
        and override.get(right, True) is True
        for right in _RIGHTS
    }


def _approved_endpoint(url: object) -> bool:
    if type(url) is not str or "#" in url:
        return False
    try:
        check_url(url)
    except UrlRefused:
        return False
    return not urlsplit(url).query


def _text_columns(data: dict[str, Any], columns: Sequence[str]) -> bool:
    for key in columns:
        value = data.get(key)
        if type(value) is not str:
            return False
        try:
            value.encode()
        except UnicodeError:
            return False
    return True


def _validate_field(field: object, policy: dict[str, Any]) -> None:
    if (
        not isinstance(field, dict)
        or field.keys() - _FIELD_KEYS
        or not _text_columns(field, _FIELD_TEXT)
    ):
        raise ConnectorRefused("invalid_definition")
    currency = field.get("currency")
    if "currency" not in field:
        raise ConnectorRefused("invalid_definition")
    if currency is not None and not _text_columns(field, ("currency",)):
        raise ConnectorRefused("invalid_definition")
    if field["value_kind"] not in ("decimal", "text", "date", "ratio"):
        raise ConnectorRefused("invalid_definition")
    if not _SHA.fullmatch(field["schema_sha256"]):
        raise ConnectorRefused("invalid_descriptor_digest")
    override = field.get("rights_override")
    if override is not None and (
        not isinstance(override, dict)
        or any(
            right not in _RIGHTS or type(flag) is not bool or (flag and not policy[right])
            for right, flag in override.items()
        )
    ):
        raise ConnectorRefused("invalid_rights_override")


def _validate_policy(policy: dict[str, Any]) -> None:
    if policy.keys() - _POLICY_KEYS:
        raise ConnectorRefused("invalid_definition")
    if any(type(policy.get(name)) is not bool for name in _RIGHTS):
        raise ConnectorRefused("invalid_rights")
    _expiry(policy)


def _validate_definition(data: object) -> None:
    if not isinstance(data, dict) or not _text_columns(data, _DEFINITION_TEXT):
        raise ConnectorRefused("invalid_definition")
    age = data.get("max_age_seconds")
    if not _positive_id(data.get("version")):
        raise ConnectorRefused("invalid_definition")
    if type(age) is not int or not 0 <= age < 2**63:
        raise ConnectorRefused("invalid_definition")
    if (
        not _SHA.fullmatch(data["schema_sha256"])
        or data["source_class"]
        not in (
            "internal_documents",
            "coverage_rv",
            "portfolios",
            "sec_filings",
            "macro",
            "signal_vendor",
            "external_mcp",
        )
        or data["cutoff_policy"]
        not in (
            "as_of_date",
            "accepted_utc_inclusive",
            "release_vintage_inclusive",
        )
    ):
        raise ConnectorRefused("invalid_definition")
    endpoints = data.get("approved_endpoints")
    if not isinstance(endpoints, list) or not all(map(_approved_endpoint, endpoints)):
        raise ConnectorRefused("invalid_definition")
    _validate_definition_details(data)


def _validate_definition_details(data: dict[str, Any]) -> None:
    audience, policy = data.get("audience"), data.get("rights")
    if not _audience(audience) or not isinstance(policy, dict):
        raise ConnectorRefused("invalid_definition")
    _validate_policy(policy)
    binding = data.get("credential_binding_name")
    if binding is not None and (type(binding) is not str or not _BINDING.fullmatch(binding)):
        raise ConnectorRefused("invalid_credential_binding")
    dimensions = data.get("supported_dimensions")
    if not isinstance(dimensions, (tuple, list)) or not all(type(x) is str for x in dimensions):
        raise ConnectorRefused("invalid_definition")
    fields = data.get("fields", ())
    if not isinstance(fields, (list, tuple)):
        raise ConnectorRefused("invalid_definition")
    for field in fields:
        _validate_field(field, policy)


def _save_definition(host: Db, data: dict[str, Any], version: int) -> None:
    if data["version"] != version:
        raise ConnectorRefused("invalid_version")
    columns = ("audience", "rights", "approved_endpoints", "supported_dimensions")
    encoded = {name: canonical_json(data[name]) for name in columns}
    sql = """INSERT INTO connector_versions VALUES
        (:key, :version, :display_name, :operator_name, :operator_contact, :source_class,
         :approved_endpoints, :binding, :schema_sha256, :audience, :supported_dimensions,
         :max_age_seconds, :cutoff_policy, :rights, :actor, :stamp)"""
    host.execute(sql, data | encoded | {"binding": data.get("credential_binding_name")})
    sql = """INSERT INTO field_descriptors VALUES
        (:key, :version, :field_id, :label, :unit, :scale, :currency, :period_kind,
         :definition, :limitations, :value_kind, :override, :schema_sha256)"""
    for field in data.get("fields", ()):
        override = field.get("rights_override")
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
    if status == "retired" or (status == "suspended" and action == "approve"):
        raise ConnectorRefused("invalid_transition")
    if target is None and (action == "retire" or (action == "suspend" and status == "approved")):
        return ("retired" if action == "retire" else "suspended"), active
    if action in ("approve", "apply_repair") and (target is None or _positive_id(target)):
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
    elif row is None:
        raise ConnectorNotFound()
    elif action == "validate":
        if _verified(host, key, candidate) is not None:
            raise ConnectorRefused("invalid_transition")
        _verify_checks(row, req)
        status = "validated" if status == "registered" else status
    else:
        status, active = _target(host, row, action, req.get("target_version"))
    bump = int(action not in ("register", "validate"))
    sql = """INSERT INTO connector_state (connector_id, active_version, status, updated_at)
             VALUES (?, ?, ?, ?) ON CONFLICT(connector_id) DO UPDATE SET
                 active_version = excluded.active_version, status = excluded.status,
                 last_success_at = CASE WHEN active_version = excluded.active_version
                                       THEN last_success_at END,
                 last_error_at = CASE WHEN active_version = excluded.active_version
                                     THEN last_error_at END,
                 last_error_code = CASE WHEN active_version = excluded.active_version
                                       THEN last_error_code END,
                 updated_at = excluded.updated_at, rev = rev + 1,
                 policy_epoch = policy_epoch + ?, invalidation_seq = invalidation_seq + ?
             RETURNING connector_id AS connectorId, active_version AS activeVersion, status, rev,
                       policy_epoch AS policyEpoch, invalidation_seq AS invalidationSeq"""
    receipt = dict(_cursor(host, sql, key, active, status, at, bump, bump).fetchone())
    return receipt | {"candidateVersion": candidate, "replayed": False}


def _record(host: Db, action: str, req: _Request, digest: str) -> ConnectorResult:
    key, expected = req["connector_id"], req["expected_rev"]
    identity = (key, req["actor"].id, req["operation_id"])
    sql = """SELECT payload_digest, result_json FROM connector_audit_ops
             WHERE connector_id = ? AND actor_id = ? AND operation_id = ?"""
    if replay := host.execute(sql, identity).fetchone():
        if replay[0] != digest:
            raise ConnectorConflict(409, "operation_conflict")
        receipt: ConnectorResult = json.loads(replay[1])
        receipt.pop("reason", None)
        return receipt | {"replayed": True}
    if (state := _state(host, key)) is None and action != "register":
        raise ConnectorNotFound()
    if expected != (0 if state is None else state["rev"]):
        raise _stale_preview()
    if state is not None and state["status"] == "retired":
        raise ConnectorRefused("invalid_transition")
    now = req["now"]
    expected_impact = req.get("expected_impact_digest")
    if state is not None and expected_impact is not None:
        options: _PreviewOptions = {
            "target_version": req.get("target_version"),
            "now": now,
        }
        proposed = _impact(host, req.get("iq"), state, action, options)
        if proposed["impactDigest"] != expected_impact:
            raise _stale_preview()
    at = utc_text(now)
    result = _transition(host, action, req, state, at)
    audited = result | {"reason": req["reason"]} if "reason" in req else result
    result_json = canonical_json(audited)
    audit = (action, digest, expected, result["rev"], result["status"], result_json)
    sql = "INSERT INTO connector_audit_ops VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    host.execute(sql, (*identity, *audit, at))
    return result


def _stale_preview() -> ConnectorConflict:
    message = "This source has changed. Review the latest impact."
    return ConnectorConflict(409, "stale_preview", message)


def _permissions(
    host: Db, key: str, ver: int, status: str, now: datetime
) -> tuple[Projection, dict[str, dict[str, bool]]]:
    sql = """SELECT rights_json, audience_json FROM connector_versions
             WHERE connector_id = ? AND version = ?"""
    rights, audience = map(json.loads, host.execute(sql, (key, ver)).fetchone())
    flags = ConnectorRights.from_policy(rights if status == "approved" else None, now=now)
    rules = {f"audience.{name}": audience[name] for name in sorted(_AUDIENCE_KEYS)}
    expiry = rights.get("retention_expires_at")
    policy = asdict(flags) | rules | {"retention_expires_at": expiry}
    sql = """SELECT field_id, rights_override_json FROM field_descriptors
             WHERE connector_id = ? AND descriptor_version = ?"""
    rows = host.execute(sql, (key, ver))
    fields = {field: _field_rights(flags, raw) for field, raw in rows}
    return policy, fields


def _validate_checks(raw: object) -> None:
    if not isinstance(raw, (tuple, list)):
        raise ConnectorRefused("invalid_definition")
    for check in raw:
        if not isinstance(check, dict) or type(check.get("right")) is not str:
            raise ConnectorRefused("invalid_definition")
        account = check.get("account_id")
        if "account_id" not in check or (account is not None and not _positive_id(account)):
            raise ConnectorRefused("invalid_definition")
        issuer, permitted = check.get("issuer_id"), check.get("permitted")
        if type(permitted) is not bool or (issuer is not None and type(issuer) is not str):
            raise ConnectorRefused("invalid_definition")


def _verify_checks(state: Row, request: _Request) -> None:
    audience = json.loads(state["audience_json"])
    rights = ConnectorRights.from_policy(json.loads(state["rights_json"]), now=request["now"])
    outcomes = set()
    for check in request.get("checks", ()):
        if (right := check.get("right")) not in _RIGHTS:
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


def _repair_action(request: _Request) -> str:
    action, reason = request.get("action", ""), request.get("reason")
    if action not in _ACTIONS:
        raise ConnectorError(400, "invalid_action")
    if type(reason) is not str or not reason.strip():
        raise ConnectorRefused("reason_required")
    return action


def _request_digest(action: str, request: _Request, *, repair: bool) -> str:
    connector_id = request["connector_id"]
    identifiers = connector_id, request["operation_id"]
    if not all(type(value) is str and value.strip() for value in identifiers) or (
        action == "register" and connector_id != connector_id.strip()
    ):
        raise ConnectorRefused("invalid_operation")
    if type(expected := request["expected_rev"]) is not int or not 0 <= expected < 2**63:
        raise ConnectorRefused("invalid_revision")
    definition, checks = request.get("definition"), request.get("checks")
    if action == "register":
        _validate_definition(definition)
    if action == "validate":
        _validate_checks(request.get("checks", ()))
    target = request.get("target_version")
    impact = request.get("expected_impact_digest")
    reason = request.get("reason")
    payload: tuple[object, ...] = (action, expected, definition, checks, reason)
    if target is not None:
        payload = (*payload, target)
    if impact is not None:
        if not repair or type(impact) is not str or not _SHA.fullmatch(impact):
            raise ConnectorRefused("invalid_impact_digest")
        payload = (*payload, {"impactDigest": impact})
    try:
        return hashlib.sha256(canonical_json(payload).encode()).hexdigest()
    except (TypeError, ValueError) as error:
        raise ConnectorRefused("invalid_operation") from error


def _locked_lifecycle_time(action: str, request: _Request, *, repair: bool) -> datetime:
    clock = request.get("clock")
    if clock is None and repair:
        clock = partial(datetime.now, UTC)
    times = (request["now"],) if clock is None else (request["now"], clock())
    if any(at.utcoffset() is None for at in times):
        raise ConnectorRefused("invalid_operation")
    now = max(times)
    if action in ("approve", "apply_repair"):
        live = _live_authority(request.get("authority"), request.get("outside", ()))
        if live is not None and request["connector_id"] in live.suspended_connectors:
            raise ConnectorRefused("invalid_transition")
        now = _effective_now(now, live)
    return now


def _lifecycle(action: str, /, host: Db, **request: Unpack[_Request]) -> ConnectorResult:
    _require_admin(request["actor"])
    repair = action == "repair"
    iq = request.get("iq") if repair else None
    action = _repair_action(request) if repair else action
    digest = _request_digest(action, request, repair=repair)
    _lock_order(host, iq)
    with write_transaction(iq) if iq is not None else nullcontext(), write_transaction(host):
        request["now"] = _locked_lifecycle_time(action, request, repair=repair)
        return _record(host, action, request, digest)


register_connector = partial(_lifecycle, "register")
validate_connector = partial(_lifecycle, "validate")
approve_connector = partial(_lifecycle, "approve")
suspend_connector = partial(_lifecycle, "suspend")
retire_connector = partial(_lifecycle, "retire")
apply_connector_repair = partial(_lifecycle, "repair")


class _PreviewOptions(TypedDict, total=False):
    target_version: int | None
    now: datetime | None


def preview_connector_impact(
    host: Db,
    *,
    connector_id: str,
    actor: Account,
    action: str,
    iq: Db | None = None,
    **options: Unpack[_PreviewOptions],
) -> Projection:
    _require_admin(actor)
    if action not in _ACTIONS:
        raise ConnectorError(400, "invalid_action")
    _lock_order(host, iq)
    with _read_snapshot(iq) if iq is not None and not iq.in_transaction else nullcontext():
        # The first IQ read establishes the snapshot before host access.
        if iq is not None and not has_table(iq, "research_notes"):
            iq = None
        with _read_snapshot(host) if not host.in_transaction else nullcontext():
            if (state := _state(host, connector_id)) is None:
                raise ConnectorNotFound()
            return _impact(host, iq, state, action, options)


def _affected_notes(host: Db, iq: Db | None, key: str) -> list[ConnectorResult]:
    if iq is None or not has_table(iq, "research_notes"):
        return []
    sql = "SELECT json_group_array(note_id) FROM note_connector_pins WHERE connector_id = ?"
    pins = host.execute(sql, (key,)).fetchone()[0]
    sql = """SELECT idea_id AS noteId, status FROM research_notes
             WHERE idea_id IN (SELECT value FROM json_each(?)) ORDER BY idea_id"""
    return [dict(row) for row in _cursor(iq, sql, pins)]


def _permission_delta(
    before: tuple[Projection, dict[str, dict[str, bool]]],
    after: tuple[Projection, dict[str, dict[str, bool]]],
) -> Projection:
    old, old_fields = before
    new, new_fields = after
    delta: Projection = {
        key: {"before": old[key], "after": value} for key, value in new.items() if old[key] != value
    }
    fields = {
        field: {"before": old_fields.get(field), "after": new_fields.get(field)}
        for field in sorted(old_fields.keys() | new_fields.keys())
        if old_fields.get(field) != new_fields.get(field)
    }
    if fields:
        delta["fields"] = fields
    return delta


def _impact(
    host: Db, iq: Db | None, state: Row, action: str, options: _PreviewOptions
) -> Projection:
    key = state["connector_id"]
    status, version = _target(host, state, action, options.get("target_version"))
    now = options.get("now") or datetime.now(UTC)
    before = _permissions(host, key, state["active_version"], state["status"], now)
    after = _permissions(host, key, version, status, now)
    delta = _permission_delta(before, after)
    items = _affected_notes(host, iq, key)
    drafts = sum(item["status"] in ("draft", "in_review") for item in items)
    encoded = canonical_json((key, version, action, items, delta))
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    current = {"currentRev": state["rev"], "currentStatus": state["status"]}
    affected = {"affectedDraftCount": drafts, "affectedEditionCount": len(items) - drafts}
    proposal = {"connectorId": key, "proposedAction": action, "permissionDelta": delta}
    details: Projection = {
        "affectedItems": items,
        "cacheInvalidationCount": 1,
        "impactDigest": digest,
    }
    return current | affected | proposal | details


_REGISTRY = """SELECT s.*, v.display_name, v.source_class, v.audience_json, v.rights_json,
    v.credential_binding_name AS credentialBindingName, v.operator_contact, v.operator_name,
    v.cutoff_policy, v.supported_dimensions_json, v.max_age_seconds,
    (SELECT json_group_array(json_patch(
        json_object('fieldId', field_id, 'label', label, 'unit', unit, 'limitations', limitations),
        CASE WHEN ? THEN json_object('rightsOverride', f.rights_override_json) ELSE '{}' END
    )) FROM field_descriptors f
     WHERE (f.connector_id, f.descriptor_version) = (s.connector_id, s.active_version)
       AND coalesce(json_type(f.rights_override_json, '$.display'), 'true') = 'true') AS fields
    FROM connector_state s JOIN connector_versions v
      ON (v.connector_id, v.version) = (s.connector_id, s.active_version)
    WHERE (? IS NULL OR s.connector_id = ?) ORDER BY s.connector_id"""


def list_connectors_admin(host: Db, actor: Account) -> list[Projection]:
    _require_admin(actor)
    return [dict(row) for row in _cursor(host, _REGISTRY, False, None, None)]


class _AnalystScope(_AuthorityScope, total=False):
    issuer_id: str | None
    entitled_issuers: Collection[str] | None


class _Lookup(_AnalystScope):
    actor: Account
    connector_id: str
    now: NotRequired[datetime]


def _issuer_key(issuer: str) -> str:
    return issuer_grant_key(issuer.strip()).strip()


def _audience_access(
    audience: dict[str, Any],
    actor: Account,
    authority: Authority | None,
    scope: _AnalystScope,
) -> bool:
    issuer, entitled_issuers = scope.get("issuer_id"), scope.get("entitled_issuers")
    if not _permits(audience, actor.id, issuer):
        return False
    if audience["scope"] != "private_issuer":
        return True
    if issuer is None or entitled_issuers is None or isinstance(entitled_issuers, str):
        return False
    if issuer not in entitled_issuers:
        return False
    key = _issuer_key(issuer)
    return authority is None or not any(
        _issuer_key(revoked) == key for revoked in authority.revoked_issuers(actor.id)
    )


def _accessible(
    db: Db,
    actor: Account,
    live: Authority | None,
    key: str | None,
    scope: _AnalystScope,
) -> Iterator[Row]:
    if not _enabled(actor):
        raise ConnectorNotFound()
    denied = live.suspended_connectors if live is not None else frozenset()
    for row in _cursor(db, _REGISTRY, True, key, key):
        if row["status"] not in ("approved", "suspended") or row["connector_id"] in denied:
            continue
        audience = json.loads(row["audience_json"])
        eligible = _audience_access(audience, actor, live, scope)
        if eligible and (row["status"] == "approved" or audience["scope"] != "private_issuer"):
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
    flags = asdict(rights)
    fields: list[Projection] = json.loads(row["fields"])
    for field in fields:
        override = cast(str | None, field.pop("rightsOverride", None))
        if (effective := _field_rights(rights, override)) != flags:
            field["rights"] = effective
    return identity | source | scope | {"fields": fields, "rights": flags}


def list_connectors_analyst(
    host: Db, actor: Account, **scope: Unpack[_AnalystScope]
) -> list[Projection]:
    live = _live_authority(scope.get("authority"), scope.get("outside", ()))
    now = _effective_now(datetime.now(UTC), live)
    rows = _accessible(host, actor, live, None, scope)
    return [view for row in rows if (view := _project(row, now))]


def _approved_row(host: Db, scope: _Lookup, authority: Authority | None) -> Row:
    rows = _accessible(host, scope["actor"], authority, scope["connector_id"], scope)
    row = next(rows, None)
    if row is None or row["status"] != "approved":
        raise ConnectorNotFound()
    return row


def _lookup_with_decision_time(host: Db, **scope: Unpack[_Lookup]) -> tuple[Projection, datetime]:
    live = _live_authority(scope.get("authority"), scope.get("outside", ()))
    row = _approved_row(host, scope, live)
    now = _effective_now(scope.get("now") or datetime.now(UTC), live)
    if (view := _project(row, now)) is None:
        raise ConnectorNotFound()
    return view, now


def lookup_connector_analyst(host: Db, **scope: Unpack[_Lookup]) -> Projection:
    return _lookup_with_decision_time(host, **scope)[0]


def _model_field(
    host: Db, scope: _Lookup, version: int, field: str, authority: Authority | None
) -> str:
    sql = """SELECT f.label, v.audience_json FROM field_descriptors f
             JOIN connector_versions v
               ON (f.connector_id, f.descriptor_version) = (v.connector_id, v.version)
             WHERE (f.connector_id, f.descriptor_version, f.field_id) = (?, ?, ?)"""
    row = host.execute(sql, (scope["connector_id"], version, field)).fetchone()
    if row is None or not _audience_access(json.loads(row[1]), scope["actor"], authority, scope):
        raise ConnectorNotFound()
    return cast(str, row[0])


def project_connector_for_model(
    host: Db,
    *,
    payload: object,
    field_id: str | None = None,
    descriptor_version: int | None = None,
    **scope: Unpack[_Lookup],
) -> Projection:
    """Project the exact value and optional label for one verified field."""
    outside = scope.get("outside", ())
    live = _live_authority(scope.get("authority"), outside)
    with _read_snapshot(host) if not host.in_transaction else nullcontext():
        _approved_row(host, scope, live)
        if (
            type(field_id) is not str
            or not field_id
            or descriptor_version is None
            or not _positive_id(descriptor_version)
        ):
            raise ConnectorRefused("model_processing_not_permitted", status=403)
        label = _model_field(host, scope, descriptor_version, field_id, live)
        rights = effective_connector_rights(
            host,
            connector_id=scope["connector_id"],
            descriptor_version=descriptor_version,
            field_id=field_id,
            now=scope.get("now") or datetime.now(UTC),
            authority=live,
            outside=outside,
        )
    if not rights.model_processing or not rights.retention:
        raise ConnectorRefused("model_processing_not_permitted", status=403)
    return _model_payload(payload, label)


def _model_payload(payload: object, label: str) -> Projection:
    if not isinstance(payload, dict) or payload.keys() - {"value", "label"}:
        raise ConnectorRefused("invalid_model_payload", status=403)
    if "value" not in payload or payload.get("label", label) != label:
        raise ConnectorRefused("invalid_model_payload", status=403)
    value = payload["value"]
    if value is not None and type(value) is not str:
        raise ConnectorRefused("invalid_model_payload", status=403)
    return {"value": value, "label": label} if "label" in payload else {"value": value}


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
