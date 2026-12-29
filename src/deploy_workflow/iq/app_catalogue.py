"""Load the caller's declarative app capabilities from host-private authority."""

import json
import re
from collections.abc import Iterable, Mapping
from contextlib import nullcontext
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from sqlite3 import Connection, Row
from typing import Any

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import app_validator, connectors
from deploy_workflow.iq.app_validator import (
    BLOCK_PORT_CONTRACT,
    AppCatalogue,
    CapabilityField,
    HistoricalCapability,
    MethodEntry,
)
from deploy_workflow.iq.connectors import AuthoritySource, ConnectorRights
from deploy_workflow.iq.notes import _read_snapshot
from deploy_workflow.iq.skills_catalog import SKILLS
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
)

_CONNECTORS = """SELECT s.connector_id, s.status, s.active_version, s.last_success_at,
    v.audience_json, v.rights_json, v.credential_binding_name, v.cutoff_policy, v.max_age_seconds
    FROM connector_state s JOIN connector_versions v
    ON (v.connector_id, v.version) = (s.connector_id, s.active_version)"""
_ATTESTED_FIELDS = """SELECT f.field_id, f.descriptor_version, f.value_kind, f.unit, f.scale,
    f.currency, f.period_kind, f.label, f.schema_sha256, f.rights_override_json,
    v.audience_json, v.rights_json FROM field_descriptors f JOIN connector_versions v
    ON (v.connector_id, v.version) = (f.connector_id, f.descriptor_version)
    WHERE f.connector_id = ? AND v.version <= ? AND EXISTS (
        SELECT 1 FROM connector_audit_ops op WHERE op.connector_id = v.connector_id
        AND op.action IN ('approve', 'apply_repair')
        AND json_type(op.result_json, '$.activeVersion') = 'integer'
        AND json_extract(op.result_json, '$.activeVersion') = v.version
    ) ORDER BY v.version DESC, f.field_id"""
_DIGEST = re.compile(r"[0-9a-f]{64}")
type _Fields = dict[tuple[str, str], CapabilityField]
type _History = dict[tuple[str, int, str], HistoricalCapability]


def _audience_grants(audience: object, account_id: int, grants: set[str]) -> set[str] | None:
    if not isinstance(audience, dict) or not connectors._audience(audience):
        return None
    if audience["scope"] != "private_issuer":
        return grants if connectors._permits(audience, account_id) else None
    account_ids = audience["account_ids"]
    if account_ids and account_id not in account_ids:
        return None
    keys = {key for raw in audience["issuer_ids"] if (key := issuer_grant_key(raw)).strip()}
    return grants.intersection(keys) or None


def _freshness(source: Row, now: datetime) -> str:
    if not (last_success := source["last_success_at"]):
        return "unavailable"
    age = (now - datetime.fromisoformat(last_success)).total_seconds()
    return "fresh" if 0 <= age <= source["max_age_seconds"] else "stale"


def _field_rights(row: Row, active: ConnectorRights, now: datetime) -> ConnectorRights:
    pinned = ConnectorRights.from_policy(json.loads(row["rights_json"]), now=now)
    raw = row["rights_override_json"]
    override = {} if raw is None else json.loads(raw)
    if not isinstance(override, dict):
        return ConnectorRights()
    return ConnectorRights(
        **{
            name: allowed and getattr(active, name) and override.get(name, True) is True
            for name, allowed in asdict(pinned).items()
        }
    )


def _safe_descriptor(values: tuple[object, ...], forbidden: re.Pattern[str]) -> bool:
    try:
        for value in values:
            if value is None:
                continue
            if not isinstance(value, str):
                return False
            for form in app_validator._decoded_forms(value):
                folded = app_validator._canonical(form).casefold()
                for candidate in (folded, folded.translate(app_validator._BROWSER_STRIP)):
                    if forbidden.search(" ".join(candidate.split())):
                        return False
    except app_validator._Refused:
        return False
    return True


def _load_fields(
    host: Connection, source: Row, account_id: int, grants: set[str], now: datetime
) -> tuple[_Fields, _History]:
    connector, version = source["connector_id"], source["active_version"]
    active = ConnectorRights.from_policy(json.loads(source["rights_json"]), now=now)
    current: _Fields = {}
    history: _History = {}
    if not active.display:
        return current, history
    sql = """SELECT DISTINCT v.credential_binding_name FROM connector_versions v
        WHERE v.connector_id = ? AND (v.version = ? OR EXISTS (
            SELECT 1 FROM connector_audit_ops op WHERE op.connector_id = v.connector_id
            AND op.action IN ('approve', 'apply_repair')
            AND json_type(op.result_json, '$.activeVersion') = 'integer'
            AND json_extract(op.result_json, '$.activeVersion') = v.version))"""
    bindings = connectors._cursor(host, sql, connector, version)
    forbidden = _metadata_filter(name for (name,) in bindings if isinstance(name, str))
    timing = source["cutoff_policy"], _freshness(source, now)
    for row in connectors._cursor(host, _ATTESTED_FIELDS, connector, version):
        field, pinned = row["field_id"], row["descriptor_version"]
        if pinned != version and (connector, field) not in current:
            continue
        audience = json.loads(row["audience_json"])
        if _audience_grants(audience, account_id, grants) is None:
            continue
        digest = row["schema_sha256"]
        if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
            continue
        rights = _field_rights(row, active, now)
        label, kind = row["label"], row["value_kind"]
        dimensions = kind, row["unit"], row["scale"], row["currency"], row["period_kind"]
        if not rights.display or not _safe_descriptor(
            (connector, field, label, *dimensions), forbidden
        ):
            continue
        descriptor = (*dimensions, digest)
        if pinned == version:
            current[connector, field] = CapabilityField(
                connector, version, field, label, *descriptor, *timing, rights
            )
        else:
            key = connector, pinned, field
            history[key] = HistoricalCapability(*key, *descriptor)
    return current, history


def _load_methods(host: Connection) -> dict[str, MethodEntry]:
    forbidden = _metadata_filter()
    sql = "SELECT method_id, method_version, verification_status FROM app_method_registry"
    overrides = {key: (version, status) for key, version, status in connectors._cursor(host, sql)}
    baseline = {skill.id: (skill.available, skill.unavailable_reason) for skill in SKILLS}
    baseline["ll-2-loan-grid"] = (False, "Loan grid is held.")
    methods = {}
    for key, (available, reason) in baseline.items():
        version, status = overrides.get(key, ("MV-1", "verified" if available else "held"))
        trimmed = version.strip() if isinstance(version, str) else ""
        if not trimmed or not _safe_descriptor((version,), forbidden):
            continue
        status = "held" if not available and status == "verified" else status
        methods[key] = MethodEntry(key, version, status, available, reason)
    return methods


def _metadata_filter(bindings: Iterable[str] = ()) -> re.Pattern[str]:
    secrets = {" ".join(app_validator._canonical(name).casefold().split()) for name in bindings}
    patterns = (
        app_validator._DESK.pattern,
        app_validator._PATH,
        app_validator._SECRET,
        app_validator._PRIVATE.pattern,
        app_validator._EXECUTABLE.pattern,
    )
    return re.compile("|".join((*patterns, *map(re.escape, sorted(secrets - {""})))))


def _load_capabilities(
    host: Connection, sources: list[Row], account_id: int, now: datetime, auth: Authority
) -> tuple[_Fields, _History, frozenset[str]]:
    sql = "SELECT issuer_id FROM deal_entitlements WHERE user_id = ?"
    grants = {
        key
        for (raw,) in connectors._cursor(host, sql, account_id)
        if (key := issuer_grant_key(raw)).strip()
    } - auth.revoked_issuers(account_id)
    fields: _Fields = {}
    history: _History = {}
    unavailable: set[str] = set()
    for source in sources:
        connector = source["connector_id"]
        audience = json.loads(source["audience_json"])
        allowed = _audience_grants(audience, account_id, grants)
        if allowed is None or app_validator._disabled(connector):
            continue
        status = source["status"]
        if status in {"registered", "validated"}:
            continue
        blocked = status in {"suspended", "retired"} or connector in auth.suspended_connectors
        if blocked and audience["scope"] == "private_issuer":
            continue
        active, prior = _load_fields(host, source, account_id, allowed, now)
        if blocked:
            # Give a distinct refusal only for a source the caller could otherwise discover.
            if active:
                unavailable.add(connector)
        else:
            fields.update(active)
            history.update(prior)
    return fields, history, frozenset(unavailable)


def load_app_catalogue(
    host: Connection, *, actor: Account, authority: AuthoritySource, now: datetime
) -> AppCatalogue:
    """Read a consistent snapshot, leaving any caller-owned transaction open."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    auth = authority() if callable(authority) else authority
    if auth is None:
        raise AuthorityUnavailableError("The library cannot be read right now.")
    if not connectors._enabled(actor):
        raise connectors.ConnectorNotFound()
    with nullcontext() if host.in_transaction else _read_snapshot(host):
        sources = connectors._cursor(host, _CONNECTORS).fetchall()
        bindings = frozenset(
            name for row in sources if isinstance(name := row["credential_binding_name"], str)
        )
        fields, history, unavailable = _load_capabilities(host, sources, actor.id, now, auth)
        methods = _load_methods(host)
    payload = json.dumps(
        _projection(fields, methods), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    digest = sha256(payload.encode()).hexdigest()
    return AppCatalogue(fields, history, unavailable, methods, bindings, digest)


def _projection(
    fields: Mapping[tuple[str, str], CapabilityField], methods: Mapping[str, MethodEntry]
) -> dict[str, Any]:
    capabilities: dict[str, dict[str, Any]] = {}
    for _, field in sorted(fields.items()):
        connector = capabilities.setdefault(
            field.connector_id,
            {
                "connectorId": field.connector_id,
                "activeVersion": field.active_version,
                "cutoffPolicy": field.cutoff_policy,
                "freshness": field.freshness,
                "fields": [],
            },
        )
        connector["fields"].append(
            {
                "fieldId": field.field_id,
                "label": field.label,
                "valueKind": field.value_kind,
                "unit": field.unit,
                "scale": field.scale,
                "currency": field.currency,
                "periodKind": field.period_kind,
                "schemaSha256": field.schema_sha256,
                "rights": asdict(field.rights),
            }
        )
    return {
        "capabilities": list(capabilities.values()),
        "methods": [
            {
                "methodId": method.method_id,
                "methodVersion": method.method_version,
                "verificationStatus": method.verification_status,
                "available": method.available,
                "unavailableReason": method.unavailable_reason,
            }
            for _, method in sorted(methods.items())
        ],
        "blockKinds": [
            {"kind": kind, "inputKinds": sorted(inputs), "outputKind": output, "capabilityPin": pin}
            for kind, (inputs, output, pin) in sorted(BLOCK_PORT_CONTRACT.items())
        ],
    }


def public_catalogue_projection(catalogue: AppCatalogue) -> dict[str, Any]:
    """Expose allowlisted catalogue metadata and the ten declarative block kinds."""
    return _projection(catalogue.capabilities, catalogue.methods)
