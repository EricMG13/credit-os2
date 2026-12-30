"""Read-only deterministic previews of authorized app observations."""

import json
import re
from collections.abc import Sequence
from datetime import datetime, timedelta
from decimal import Context, Decimal, localcontext
from sqlite3 import Connection, Row
from statistics import median
from typing import Any, NamedTuple, NotRequired, Unpack, cast

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import app_store, app_validator, cohort_compare, connectors
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq.app_catalogue import _audience_grants, load_app_catalogue
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import Authority, issuer_grant_key

type _Payload = dict[str, Any]
type _Pin = tuple[str, int, str]
_DIMENSIONS = ("period", "unit", "scale", "currency", "definition")
_CUTOFF = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,6})?)?(?:Z|\+00:00)", re.ASCII)
_POLICY = """SELECT p.audience_json, a.audience_json AS active_audience,
                    p.cutoff_policy AS pinned_cutoff_policy,
                    p.max_age_seconds AS pinned_max_age_seconds,
                    a.cutoff_policy, a.max_age_seconds, f.schema_sha256, f.value_kind
             FROM connector_state s
             JOIN connector_versions p ON p.connector_id=s.connector_id AND p.version=?
             JOIN connector_versions a ON a.connector_id=s.connector_id
                                      AND a.version=s.active_version
             JOIN field_descriptors f
               ON f.connector_id=p.connector_id AND f.descriptor_version=p.version AND f.field_id=?
             WHERE s.connector_id=? AND s.status='approved'"""


class _Bindings(NamedTuple):
    issuers: dict[str, str]
    period: str | None
    cutoff: datetime | None


class _PreviewRequest(app_store._AccessScope):
    simulate_restricted: NotRequired[bool]
    expected_version: NotRequired[int | None]
    expected_rev: NotRequired[int | None]


class _Access(NamedTuple):
    db: Connection
    actor: Account
    authority: Authority
    now: datetime
    grants: set[str]
    revoked: set[str]
    restricted: bool

    def permits(self, policy: Row, issuers: set[str], raw: str | None = None) -> bool:
        for name in ("audience_json", "active_audience"):
            audience = json.loads(policy[name])
            allowed = _audience_grants(audience, self.actor.id, self.grants)
            if allowed is None or (self.restricted and audience["scope"] != "all_analysts"):
                return False
            if audience["scope"] == "private_issuer" and (
                not issuers
                or not issuers <= allowed
                or (raw is not None and raw not in self.grants)
            ):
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
        return cast("Row", row)

    def can_preview(self, pin: _Pin, issuers: set[str]) -> bool:
        if pin[0] == app_store._REDACTED:
            return False
        try:
            self.policy(pin, issuers)
        except connectors.ConnectorNotFound:
            return False
        return True


def _issuer_key(issuer: str) -> str:
    return issuer_grant_key(issuer.strip()).strip()


def _bindings(raw: object) -> _Bindings:
    if not isinstance(raw, dict) or raw.keys() != {"issuers", "period", "cutoffDate"}:
        raise app_store.AppRefused("invalid_request")
    issuers, period, cutoff = (raw[key] for key in ("issuers", "period", "cutoffDate"))
    if (
        not isinstance(issuers, list)
        or not 1 <= len(issuers) <= 25
        or any(
            not isinstance(i, str) or not _issuer_key(i) or app_validator._BAD_TEXT.search(i)
            for i in issuers
        )
    ):
        raise app_store.AppRefused("invalid_request")
    if period is not None and not isinstance(period, str):
        raise app_store.AppRefused("invalid_request")
    if cutoff is not None and (not isinstance(cutoff, str) or not _CUTOFF.fullmatch(cutoff)):
        raise app_store.AppRefused("invalid_request")
    try:
        at = None if cutoff is None else datetime.fromisoformat(cutoff)
    except ValueError as error:
        raise app_store.AppRefused("invalid_request") from error
    return _Bindings({_issuer_key(i): i for i in issuers}, period, at)


def _source_rows(access: _Access, pin: _Pin, bound: _Bindings, column: str) -> list[_Payload]:
    policy = access.policy(pin, set(bound.issuers))
    if access.revoked & observations._grant_keys((*bound.issuers, *bound.issuers.values())):
        raise connectors.ConnectorNotFound()
    connector, _, field = pin
    sql = """SELECT DISTINCT observation_id, issuer_id FROM connector_observations
             WHERE connector_id=? AND field_id=?"""
    candidates = access.db.execute(sql, (connector, field))
    ids = {obs_id for obs_id, issuer in candidates if _issuer_key(issuer) in bound.issuers}
    rows = []
    for obs_id in sorted(ids):
        row = observations._latest(access.db, connector, obs_id, approved=True)
        if (
            row is None
            or row["field_id"] != field
            or _issuer_key(row["issuer_id"]) not in bound.issuers
            or (bound.period is not None and row["period"] != bound.period)
        ):
            continue
        try:
            times = {
                name: None if row[name] is None else datetime.fromisoformat(row[name])
                for name in observations._TIMES
            }
        except ValueError:
            continue
        if any(stamp is not None and stamp.utcoffset() is None for stamp in times.values()):
            continue
        stamp = times[column]
        if bound.cutoff is not None and (stamp is None or stamp > bound.cutoff):
            continue
        latest_any = observations._latest(access.db, connector, obs_id, approved=False)
        if latest_any is None or latest_any["status"] in observations._WITHHELD:
            raise connectors.ConnectorNotFound()
        rows.append(_project(access, row, times, pin, policy))
    recorded = {_issuer_key(row["issuerId"]) for row in rows}
    sparse = {"status": "not_recorded", "displayText": "Not recorded", "valueText": None}
    missing = (issuer for key, issuer in bound.issuers.items() if key not in recorded)
    rows.extend({"issuerId": issuer, **sparse} for issuer in missing)
    return rows


def _project(
    access: _Access, row: Row, times: dict[str, datetime | None], pin: _Pin, pinned_policy: Row
) -> _Payload:
    identities = row["issuer_id"], row["raw_issuer"]
    revoked = access.revoked and not access.revoked.isdisjoint(observations._grant_keys(identities))
    if revoked or row["status"] in observations._WITHHELD:
        raise connectors.ConnectorNotFound()
    issuer, raw = map(_issuer_key, identities)
    if not access.permits(pinned_policy, {issuer}, raw):
        raise connectors.ConnectorNotFound()
    actual = pin[0], row["descriptor_version"], pin[2]
    policy = pinned_policy if actual == pin else access.policy(actual, {issuer}, raw)
    status = row["status"]
    try:
        observations._check_field(access.db, row)
    except connectors.ConnectorRefused:
        status = "incompatible"
    if policy["schema_sha256"] != pinned_policy["schema_sha256"]:
        status = "incompatible"
    if status == "fresh" and not all(
        observations._is_fresh(times, p, access.now) for p in (policy, pinned_policy)
    ):
        status = "stale"
    clear = status in observations._NO_DISPLAY_VALUE or row["value_text"] is None
    result = {
        "issuerId": row["issuer_id"],
        "status": status,
        "valueText": None if clear else row["value_text"],
        "displayText": None if clear else row["display_text"],
        "_valueKind": policy["value_kind"],
        **{key: row[key] for key in _DIMENSIONS},
    }
    if limitations := row["limitations"]:
        result["limitations"] = limitations
    return result


def _median(values: list[Decimal]) -> str:
    lowest = min(int(v.as_tuple().exponent) for v in values)
    precision = max(v.adjusted() for v in values) - lowest + 3
    with localcontext(Context(prec=precision)):
        return str(median(values))


def _cohort_value(row: _Payload) -> Decimal | None:
    numeric = row.get("_valueKind") in app_validator._NUMERIC_VALUE_KINDS
    if not numeric or row["status"] in ("missing", "incompatible", "not_recorded"):
        return None
    try:
        return cohort_compare._exact(row.get("valueText"))
    except (TypeError, ValueError):
        return None


def _exclusion_reason(
    row: _Payload,
    chosen: tuple[str | None, ...] | None,
    included: dict[str, Decimal],
    cohort_count: int,
) -> str | None:
    status = row["status"]
    if status in ("not_recorded", "incompatible"):
        return "incompatible_schema" if status == "incompatible" else "not_recorded"
    if _cohort_value(row) is None:
        return "missing_value"
    if chosen is None:
        return (
            "ambiguous_multiple_cohorts" if cohort_count > 1 else "insufficient_comparable_cohort"
        )
    dimension = tuple(row.get(key) for key in _DIMENSIONS)
    if dimension == chosen:
        return None if _issuer_key(row["issuerId"]) in included else "conflicting_values"
    if dimension[0] == chosen[0]:
        return "dimension_mismatch"
    return "period_mismatch" if dimension[1:] == chosen[1:] else "period_and_dimension_mismatch"


def _cohort_analysis(rows: Sequence[_Payload]) -> tuple[str | None, _Payload, list[str]]:
    groups: dict[tuple[str | None, ...], dict[str, set[Decimal]]] = {}
    for row in rows:
        if (value := _cohort_value(row)) is not None:
            dimension = tuple(row.get(key) for key in _DIMENSIONS)
            issuer = _issuer_key(row["issuerId"])
            groups.setdefault(dimension, {}).setdefault(issuer, set()).add(value)
    comparable = []
    for dimension, group in groups.items():
        included = {
            issuer: next(iter(values)) for issuer, values in group.items() if len(values) == 1
        }
        if len(included) >= 3:
            comparable.append((dimension, included))
    total = len({_issuer_key(row["issuerId"]) for row in rows})
    cohort_count = len(comparable)
    chosen, included = comparable[0] if cohort_count == 1 else (None, {})
    exclusions: dict[tuple[str, str, str | None, tuple[str | None, ...], str], _Payload] = {}
    for row in rows:
        if (reason := _exclusion_reason(row, chosen, included, cohort_count)) is not None:
            observation = (
                _issuer_key(row["issuerId"]),
                row["status"],
                row.get("valueText"),
                tuple(row.get(key) for key in _DIMENSIONS),
                reason,
            )
            exclusion = {"issuerId": row["issuerId"], "period": row.get("period"), "reason": reason}
            exclusions.setdefault(observation, exclusion)
    count = len(exclusions)
    basis: _Payload = dict.fromkeys(_DIMENSIONS[:4])
    basis.update(
        totalIssuerCount=total,
        includedIssuerCount=len(included),
        excludedCount=count,
        exclusions=list(exclusions.values()),
    )
    if chosen is None:
        warnings = ["Cohort median requires at least 3 comparable issuers."]
        if comparable:
            warnings.append(
                "Multiple comparable period or dimension groups present; "
                "bind a period to calculate a single median."
            )
        return None, basis, warnings
    basis.update(zip(_DIMENSIONS[:4], chosen[:4], strict=True))
    midpoint = _median(list(included.values()))
    if not exclusions:
        return midpoint, basis, []
    reasons = ", ".join(sorted({item["reason"].replace("_", " ") for item in exclusions.values()}))
    period_label = f"period {chosen[0]}" if chosen[0] is not None else "period not recorded"
    observations_label = "observation" if count == 1 else "observations"
    warning = (
        f"Cohort median uses {len(included)} of {total} issuers ({period_label}); "
        f"excluded {count} {observations_label}: {reasons}."
    )
    return midpoint, basis, [warning]


def _comparison(rows: list[_Payload]) -> _Payload:
    midpoint, basis, warnings = _cohort_analysis(rows)
    result: _Payload = {"cohortMedian": midpoint, "calculationBasis": basis, "warnings": warnings}
    limits = dict.fromkeys(row["limitations"] for row in rows if "limitations" in row)
    if limits:
        result["limitations"] = list(limits)
    return result


def _public_blocks(blocks: list[_Payload]) -> list[_Payload]:
    for block in blocks:
        for row in block["rows"]:
            row.pop("_valueKind", None)
    return blocks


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
        blocked = any(parent["status"] == "unavailable" for parent in parents)
        try:
            if name in checked.unavailable_block_ids or blocked:
                raise connectors.ConnectorNotFound()
            rows = list({id(row): row for parent in parents for row in parent["rows"]}.values())
            if pin := block["capabilityPin"]:
                key = pin["connectorId"], pin["descriptorVersion"], pin["fieldId"]
                rows.extend(_source_rows(access, key, bound, column))
        except connectors.ConnectorNotFound:
            unavailable: _Payload = {"status": "unavailable", "rows": [], "warnings": []}
            unavailable["message"] = "Unavailable under current access."
            results[name] = unavailable
            continue
        status = "sparse" if any(row["status"] == "not_recorded" for row in rows) else "available"
        result: _Payload = {"blockId": name, "status": status, "rows": rows, "warnings": []}
        if block["kind"] == "comparison":
            result.update(_comparison(rows))
        results[name] = result
    incomplete = any(block["status"] == "unavailable" for block in results.values())
    return {
        "completionStatus": "incomplete" if incomplete else "complete",
        "completionLabel": "Not complete" if incomplete else "Complete",
        "blocks": _public_blocks(list(results.values())),
        "modelCalls": 0,
    }


def _access(db: Connection, scope: app_store._Scope, restricted: bool) -> _Access:
    actor, authority, now = scope["actor"], scope["authority"], scope["now"]
    if not isinstance(authority, Authority):
        raise app_store.AppUnavailable()
    if now.utcoffset() != timedelta(0):
        raise app_store.AppRefused("invalid_request")
    scope["now"] = now = max(now, authority.now)
    sql = "SELECT issuer_id FROM deal_entitlements WHERE user_id=?"
    revocations = (key for account_id, key in authority.revoked_grants if account_id == actor.id)
    revoked = observations._grant_keys(revocations)
    grants = {_issuer_key(raw) for (raw,) in db.execute(sql, (actor.id,))} - revoked - {""}
    return _Access(db, actor, authority, now, grants, revoked, restricted)


def _normalize_redactions(definition: object) -> object:
    if (
        isinstance(definition, dict)
        and isinstance(blocks := definition.get("blocks"), list)
        and app_store._redacted_blocks(blocks)
    ):
        return app_store._preview_definition(definition)
    return definition


def _evaluate_preview(
    definition: object,
    bound: _Bindings,
    access: _Access,
    scope: app_store._Scope,
    saved: app_store._Result | None,
) -> _Payload:
    from deploy_workflow.iq import app_roster, app_sharing

    definition = _normalize_redactions(definition)
    catalogue = load_app_catalogue(access.db, **scope)
    issuers = set(bound.issuers)
    checked = app_validator.validate_app_for_preview(
        definition,
        catalogue,
        permit=lambda pin: pin[0] != app_store._REDACTED and access.can_preview(pin, issuers),
    )
    refusals, migrations = checked.blocking_refusals, checked.migration_previews
    if not (refusals or migrations):
        result = _run(app_store._require_object(definition), checked, access, bound)
    elif saved is None:
        code = refusals[0].code if refusals else "obsolete_capability_schema"
        raise app_store.AppRefused(code)
    else:
        result = _unrun_preview(refusals, migrations)
    if saved is not None and saved["accessRole"] != "owner":
        grants = set[str]() if access.restricted else access.grants
        pattern = app_sharing._restricted_pattern(access.db, catalogue, entitled_issuers=grants)
        try:
            app_roster._check_preview(pattern, result)
        except app_store.AppRefused as error:
            raise app_store.AppNotFound() from error
    return result


def _unrun_preview(
    refusals: tuple[app_validator.ValidationRefusal, ...], migrations: tuple[_Payload, ...]
) -> _Payload:
    migration = next(iter(migrations), None)
    status = "obsolete_capability_schema" if migration else "capability_unavailable"
    if any(r.code in {"method_revoked", "method_unverified"} for r in refusals):
        status = "unverified_migration_required"
    return {
        "completionStatus": "not_run",
        "completionLabel": "Not run",
        "liveStatus": status,
        "migrationPreview": migration,
        "blocks": [],
        "modelCalls": 0,
    }


def preview_app(
    db: Connection,
    *,
    app_id: str | None = None,
    definition: object = None,
    bindings: object,
    **request: Unpack[_PreviewRequest],
) -> _Payload:
    """Evaluate an accessible saved version or the caller's current draft."""
    from deploy_workflow.iq import app_sharing

    scope = app_store._actor_scope(request)
    app_store._resolve_authority(scope)
    if (app_id is None) == (definition is None):
        raise app_store.AppRefused("invalid_request")
    bound = bindings if isinstance(bindings, _Bindings) else _bindings(bindings)
    actor = scope["actor"]
    if not connectors._enabled(actor):
        raise app_store.AppForbidden() if app_id is None else app_store.AppNotFound()
    expected_version, expected_rev = request.get("expected_version"), request.get("expected_rev")
    with read_transaction(db):
        saved = None
        if app_id is not None:
            saved = app_sharing.open_shared_or_owned_app(
                db,
                app_id,
                accounts_dir=request.get("accounts_dir"),
                owners=request.get("owners"),
                **scope,
            )
            if (expected_version is not None and saved["version"] != expected_version) or (
                expected_rev is not None and saved["rev"] != expected_rev
            ):
                raise app_store.AppConflict("stale_revision")
            definition = app_sharing._load_definition(db, app_id, saved["grantedVersion"])
        access = _access(db, scope, request.get("simulate_restricted", False))
        result = _evaluate_preview(definition, bound, access, scope, saved)
        if saved is not None and (expected_version is not None or expected_rev is not None):
            result.update(appVersion=saved["version"], appRev=saved["rev"])
        return result
