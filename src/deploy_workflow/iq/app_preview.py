"""Read-only deterministic previews of authorized app observations."""

import json
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from sqlite3 import Connection, Row
from statistics import median
from typing import Any, Unpack, cast

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import app_store, app_validator, cohort_compare, connectors
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq.app_catalogue import _audience_grants, load_app_catalogue
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import Authority, issuer_grant_key

type _Payload = dict[str, Any]
type _Pin = tuple[str, int, str]
_UNAVAILABLE = "Unavailable under current access."
_CUTOFF = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|\+00:00)"
)
_POLICY = """SELECT p.audience_json, a.audience_json AS active_audience, s.policy_epoch,
                    p.cutoff_policy AS pinned_cutoff_policy,
                    p.max_age_seconds AS pinned_max_age_seconds,
                    a.cutoff_policy, a.max_age_seconds, f.schema_sha256
             FROM connector_state s
             JOIN connector_versions p ON p.connector_id=s.connector_id AND p.version=?
             JOIN connector_versions a
               ON a.connector_id=s.connector_id AND a.version=s.active_version
             JOIN field_descriptors f
               ON f.connector_id=p.connector_id AND f.descriptor_version=p.version AND f.field_id=?
             WHERE s.connector_id=? AND s.status='approved'"""


@dataclass(frozen=True)
class _Bindings:
    issuers: dict[str, str]
    period: str | None
    cutoff: datetime | None


@dataclass(frozen=True)
class _Access:
    db: Connection
    actor: Account
    authority: Authority
    now: datetime
    grants: set[str]
    restricted: bool

    def permits(self, policy: Row, issuers: set[str], raw: str | None = None) -> bool:
        for name in ("audience_json", "active_audience"):
            audience = json.loads(policy[name])
            allowed = _audience_grants(audience, self.actor.id, self.grants)
            if allowed is None or (self.restricted and audience["scope"] != "all_analysts"):
                return False
            if audience["scope"] == "private_issuer":
                if not issuers <= allowed or (raw is not None and raw not in self.grants):
                    return False
        return True

    def policy(self, pin: _Pin, issuers: set[str], raw: str | None = None) -> Row:
        connector, version, field = pin
        row = connectors._cursor(self.db, _POLICY, version, field, connector).fetchone()
        if row is None or not self.permits(row, issuers, raw):
            raise connectors.ConnectorNotFound()
        rights = connectors.effective_connector_rights(
            self.db,
            connector_id=connector,
            descriptor_version=version,
            field_id=field,
            authority=self.authority,
            now=self.now,
        )
        if not rights.display:
            raise connectors.ConnectorNotFound()
        return cast(Row, row)

    def can_preview(self, pin: _Pin, issuers: set[str]) -> bool:
        try:
            self.policy(pin, issuers)
        except connectors.ConnectorNotFound:
            return False
        return True


def _bindings(raw: object) -> _Bindings:
    if not isinstance(raw, dict) or raw.keys() != {"issuers", "period", "cutoffDate"}:
        raise app_store.AppRefused("invalid_request")
    issuers, period, cutoff = (raw[key] for key in ("issuers", "period", "cutoffDate"))
    if not isinstance(issuers, list) or not 1 <= len(issuers) <= 25:
        raise app_store.AppRefused("invalid_request")
    if any(
        not isinstance(i, str) or not i.strip() or app_validator._BAD_TEXT.search(i)
        for i in issuers
    ):
        raise app_store.AppRefused("invalid_request")
    if period is not None and not isinstance(period, str):
        raise app_store.AppRefused("invalid_request")
    at = None
    if cutoff is not None:
        if not isinstance(cutoff, str) or _CUTOFF.fullmatch(cutoff) is None:
            raise app_store.AppRefused("invalid_request")
        try:
            at = datetime.fromisoformat(cutoff)
        except ValueError as error:
            raise app_store.AppRefused("invalid_request") from error
    return _Bindings({issuer_grant_key(i): i for i in issuers}, period, at)


def _saved_definition(db: Connection, app_id: str, actor: Account) -> object:
    if not connectors._enabled(actor):
        raise app_store.AppNotFound()
    row = app_store._owned(db, app_id, actor)
    assert row is not None
    sql = "SELECT definition_json FROM app_definitions WHERE app_id = ? AND version = ?"
    return json.loads(db.execute(sql, (app_id, row["active_version"])).fetchone()[0])


def _candidates(db: Connection, pin: _Pin, bound: _Bindings, column: str) -> Iterator[Row]:
    connector, _, field = pin
    sql = """SELECT DISTINCT observation_id, issuer_id FROM connector_observations
             WHERE connector_id=? AND field_id=?"""
    ids = {
        obs_id
        for obs_id, issuer in db.execute(sql, (connector, field))
        if issuer_grant_key(issuer) in bound.issuers
    }
    for obs_id in sorted(ids):
        row = observations._latest(db, connector, obs_id, approved=True)
        if row is None or row["field_id"] != field:
            continue
        if issuer_grant_key(row["issuer_id"]) not in bound.issuers:
            continue
        if bound.period is not None and row["period"] != bound.period:
            continue
        if bound.cutoff is not None:
            stamp = row[column]
            if stamp is None or datetime.fromisoformat(stamp) > bound.cutoff:
                continue
        yield row


def _project(access: _Access, row: Row, pin: _Pin, pinned_policy: Row) -> _Payload:
    if row["status"] in observations._WITHHELD:
        raise connectors.ConnectorNotFound()
    issuer, raw = (issuer_grant_key(row[key]) for key in ("issuer_id", "raw_issuer"))
    if not access.permits(pinned_policy, {issuer}, raw):
        raise connectors.ConnectorNotFound()
    actual = pin[0], row["descriptor_version"], pin[2]
    policy = pinned_policy if actual == pin else access.policy(actual, {issuer}, raw)
    obs = observations._observation(row, policy=policy, now=access.now)
    status = obs.status
    if policy["schema_sha256"] != pinned_policy["schema_sha256"]:
        status = "incompatible"
    if status == "fresh" and actual != pin:
        times = {key: getattr(obs, key) for key in observations._TIMES}
        if not observations._is_fresh(times, pinned_policy, access.now):
            status = "stale"
    clear = status in observations._NO_DISPLAY_VALUE or obs.value_text is None
    return {
        "issuerId": obs.issuer_id,
        "status": status,
        "period": obs.period,
        "valueText": None if clear else obs.value_text,
        "displayText": None if clear else obs.display_text,
        "unit": obs.unit,
        "scale": obs.scale,
        "currency": obs.currency,
        "definition": obs.definition,
    }


def _source_rows(access: _Access, pin: _Pin, bound: _Bindings, column: str) -> list[_Payload]:
    policy = access.policy(pin, set(bound.issuers))
    rows = [
        _project(access, row, pin, policy) for row in _candidates(access.db, pin, bound, column)
    ]
    recorded = {issuer_grant_key(row["issuerId"]) for row in rows}
    rows.extend(
        dict(issuerId=issuer, status="not_recorded", displayText="Not recorded", valueText=None)
        for key, issuer in bound.issuers.items()
        if key not in recorded
    )
    return rows


def _median(values: list[Decimal]) -> str:
    lowest = min(int(v.as_tuple().exponent) for v in values)
    precision = max(v.adjusted() for v in values) - lowest + 3
    with localcontext(Context(prec=precision)):
        return str(median(values))


def _cohort_median(rows: Sequence[_Payload]) -> str | None:
    groups: dict[tuple[str | None, ...], dict[str, set[Decimal]]] = {}
    for row in rows:
        try:
            value = cohort_compare._exact(row["valueText"])
        except ValueError:
            continue
        if value is not None:
            dimension = tuple(row[k] for k in ("unit", "scale", "currency", "period", "definition"))
            issuer = issuer_grant_key(row["issuerId"])
            groups.setdefault(dimension, {}).setdefault(issuer, set()).add(value)
    cohorts = [
        [next(iter(values)) for values in group.values() if len(values) == 1]
        for group in groups.values()
    ]
    comparable = [values for values in cohorts if len(values) >= 3]
    return _median(comparable[0]) if len(comparable) == 1 else None


def _unavailable() -> _Payload:
    return dict(status="unavailable", message=_UNAVAILABLE, rows=[], warnings=[])


def _render_block(
    block: _Payload, parents: list[_Payload], access: _Access, bound: _Bindings, column: str
) -> _Payload:
    if any(parent["status"] == "unavailable" for parent in parents):
        return _unavailable()
    rows = list({id(row): row for parent in parents for row in parent["rows"]}.values())
    if pin := block["capabilityPin"]:
        key = pin["connectorId"], pin["descriptorVersion"], pin["fieldId"]
        try:
            rows.extend(_source_rows(access, key, bound, column))
        except connectors.ConnectorNotFound:
            return _unavailable()
    sparse = any(row["status"] == "not_recorded" for row in rows)
    result: _Payload = dict(
        blockId=block["blockId"], status="sparse" if sparse else "available", rows=rows, warnings=[]
    )
    if block["kind"] == "comparison":
        result["cohortMedian"] = median = _cohort_median(rows)
        if median is None:
            result["warnings"] = ["Cohort median requires at least 3 comparable issuers."]
    return result


def _run(
    app: _Payload, checked: app_validator.PreviewValidationResult, access: _Access, bound: _Bindings
) -> _Payload:
    blocks = {block["blockId"]: block for block in app["blocks"]}
    column = observations._FRESHNESS_TIME[app["defaultCutoffPolicy"]]
    results: dict[str, _Payload] = {}
    for name in checked.execution_order:
        block = blocks[name]
        refs = [item["from"] for item in block["inputBindings"]]
        parents = [results[ref[6:]] for ref in refs if ref.startswith("block:")]
        results[name] = (
            _unavailable()
            if name in checked.unavailable_block_ids
            else _render_block(block, parents, access, bound, column)
        )
    incomplete = any(block["status"] == "unavailable" for block in results.values())
    return dict(
        completionStatus="incomplete" if incomplete else "complete",
        completionLabel="Not complete" if incomplete else "Complete",
        blocks=list(results.values()),
        modelCalls=0,
    )


def _not_run(checked: app_validator.PreviewValidationResult) -> _Payload:
    status, migration = "capability_unavailable", None
    if any(r.code in {"method_revoked", "method_unverified"} for r in checked.blocking_refusals):
        status = "unverified_migration_required"
    elif checked.migration_previews:
        status, migration = "obsolete_capability_schema", checked.migration_previews[0]
    return dict(
        completionStatus="not_run",
        completionLabel="Not run",
        liveStatus=status,
        migrationPreview=migration,
        blocks=[],
        modelCalls=0,
    )


def _access(db: Connection, scope: app_store._Scope, restricted: bool) -> _Access:
    actor, authority, now = scope["actor"], scope["authority"], scope["now"]
    if not isinstance(authority, Authority):
        raise app_store.AppUnavailable()
    if now.utcoffset() != timedelta(0):
        raise app_store.AppRefused("invalid_request")
    scope["now"] = now = max(now, authority.now)
    sql = "SELECT issuer_id FROM deal_entitlements WHERE user_id=?"
    grants = {issuer_grant_key(raw) for (raw,) in db.execute(sql, (actor.id,))}
    grants -= authority.revoked_issuers(actor.id) | {""}
    return _Access(db, actor, authority, now, grants, restricted)


def preview_app(
    db: Connection,
    *,
    app_id: str | None = None,
    definition: object = None,
    bindings: object,
    simulate_restricted: bool = False,
    **scope: Unpack[app_store._Scope],
) -> _Payload:
    """Load and evaluate an owner-scoped saved app or the caller's current draft."""
    if (app_id is None) == (definition is None):
        raise app_store.AppRefused("invalid_request")
    with read_transaction(db):
        if app_id is not None:
            definition = _saved_definition(db, app_id, scope["actor"])
        app_store._resolve_authority(scope)
        if not connectors._enabled(scope["actor"]):
            raise app_store.AppForbidden()
        bound = _bindings(bindings)
        access = _access(db, scope, simulate_restricted)
        catalogue = load_app_catalogue(db, **scope)
        issuers = set(bound.issuers)
        checked = app_validator.validate_app_for_preview(
            definition, catalogue, permit=lambda pin: access.can_preview(pin, issuers)
        )
        if checked.blocking_refusals or checked.migration_previews:
            if app_id is not None:
                return _not_run(checked)
            code = (
                checked.blocking_refusals[0].code
                if checked.blocking_refusals
                else "obsolete_capability_schema"
            )
            raise app_store.AppRefused(code)
        assert isinstance(definition, dict)
        return _run(definition, checked, access, bound)
