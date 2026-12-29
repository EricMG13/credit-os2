"""Immutable connector observations and live decisions for their durable consumers."""

import hashlib
import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from sqlite3 import Connection, IntegrityError, Row
from typing import Any, Literal, NotRequired, TypedDict, Unpack, cast

from deploy_workflow.accounts import entitlements, store
from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import evidence_resolver
from deploy_workflow.iq.connectors import (
    AuthoritySource,
    ConnectorConflict,
    ConnectorNotFound,
    ConnectorRefused,
    ConnectorRights,
    ConnectorUnavailable,
    _cursor,
    _enabled,
    _lock_order,
    _permits,
    _require_admin,
    effective_connector_rights,
    evaluate_value_compatibility,
)
from deploy_workflow.iq.publication_authority import canonical_json
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)

type ObservationStatus = Literal[
    "fresh", "stale", "partial", "missing", "incompatible", "withheld", "suspended", "unavailable"
]
type PinRole = Literal["current_basis", "historical_comparison"]

_TIMES = ("observation_time", "publication_time", "release_vintage", "ingestion_time")
_FRESHNESS_TIME = {
    "as_of_date": "observation_time",
    "accepted_utc_inclusive": "publication_time",
    "release_vintage_inclusive": "release_vintage",
}
RETAINED_READ = ("display", "retention")
_ALL = ConnectorRights(True, True, True, True, True, True)
_NO_RIGHTS = ConnectorRights()
_KEY = ("connector_id", "descriptor_version", "observation_id", "observation_version")
_EXACT = """SELECT * FROM connector_observations
            WHERE (connector_id, descriptor_version, observation_id, observation_version)
                = (?, ?, ?, ?)"""
_WITHHELD = ("withheld", "suspended", "unavailable")
_NO_DISPLAY_VALUE = ("missing", "incompatible")
_LOG = logging.getLogger(__name__)


class _AuthorityBoundary(TypedDict, total=False):
    outside: Sequence[Path]


class ObservationAccess(_AuthorityBoundary):
    actor: Account
    authority: AuthoritySource
    now: datetime


class ObservationScope(ObservationAccess):
    connector_id: str
    observation_id: str
    expected_version: NotRequired[str | None]


@dataclass(frozen=True, kw_only=True)
class ConnectorObservation:
    connector_id: str
    descriptor_version: int
    observation_id: str
    field_id: str
    issuer_id: str
    raw_issuer: str
    perimeter: str
    instrument_id: str | None = None
    period: str
    source_locator: str
    value_text: str | None
    display_text: str | None
    unit: str
    scale: str
    currency: str | None
    definition: str
    limitations: str
    observation_time: datetime
    publication_time: datetime | None
    release_vintage: datetime | None
    ingestion_time: datetime
    timezone: Literal["UTC"] = "UTC"
    status: ObservationStatus = "fresh"
    observation_version: str = ""
    max_age_seconds: int = 0
    rights: ConnectorRights = _NO_RIGHTS
    policy_epoch: int = 0


class _NotePin(_AuthorityBoundary):
    note_id: int
    observation: ConnectorObservation
    actor: Account
    authority: NotRequired[AuthoritySource]
    now: datetime
    role: NotRequired[PinRole]


class _Decision(_AuthorityBoundary):
    actor_id: int | None
    authority: NotRequired[AuthoritySource]
    now: NotRequired[datetime | None]


def _latest(host: Connection, connector: str, obs_id: str, *, approved: bool = False) -> Row | None:
    sql = """SELECT o.* FROM connector_observations o
             LEFT JOIN connector_state s USING (connector_id)
             WHERE o.connector_id=? AND o.observation_id=? AND (NOT ? OR (
                 s.status='approved' AND o.descriptor_version<=s.active_version
                 AND (o.descriptor_version=s.active_version OR EXISTS (
                     SELECT 1 FROM connector_audit_ops op WHERE op.connector_id=o.connector_id
                     AND op.action IN ('approve', 'apply_repair')
                     AND json_extract(op.result_json, '$.activeVersion')=o.descriptor_version
                 ))
             )) ORDER BY o.created_at DESC LIMIT 1"""
    return cast(Row | None, _cursor(host, sql, connector, obs_id, approved).fetchone())


def _is_fresh(values: Mapping[str, Any], policy: Row, now: datetime) -> bool:
    limits = (
        (policy["cutoff_policy"], policy["max_age_seconds"]),
        (policy["pinned_cutoff_policy"], policy["pinned_max_age_seconds"]),
    )
    for cutoff, max_age in limits:
        basis = values[_FRESHNESS_TIME[cutoff]]
        if basis is None or not 0 <= (now - basis).total_seconds() <= max_age:
            return False
    return True


def _clear_unusable_value(values: dict[str, Any]) -> None:
    if values["value_text"] is None or values["status"] in _NO_DISPLAY_VALUE:
        values["value_text"] = None
        values["display_text"] = None


def _observation(
    row: Row,
    *,
    policy: Row | None = None,
    rights: ConnectorRights = _NO_RIGHTS,
    now: datetime | None = None,
) -> ConnectorObservation:
    values: dict[str, Any] = dict(row)
    del values["created_at"]
    _clear_unusable_value(values)
    for name in _TIMES:
        if values[name] is not None:
            values[name] = datetime.fromisoformat(values[name])
    if policy is not None:
        values["max_age_seconds"] = policy["max_age_seconds"]
        values["policy_epoch"] = policy["policy_epoch"]
        if now is not None and values["status"] == "fresh" and not _is_fresh(values, policy, now):
            values["status"] = "stale"
    return ConnectorObservation(**values, rights=rights)


def _utc_stamp(at: datetime) -> str:
    try:
        return store.utc_text(at)
    except store.StoreError as error:
        raise ConnectorRefused("invalid_observation_time") from error


def _check_field(host: Connection, data: Mapping[str, Any] | Row) -> None:
    sql = """SELECT unit, scale, currency, definition FROM field_descriptors
             WHERE (connector_id, descriptor_version, field_id) = (?, ?, ?)"""
    field = _cursor(
        host, sql, data["connector_id"], data["descriptor_version"], data["field_id"]
    ).fetchone()
    if field is None:
        raise ConnectorRefused("invalid_observation_field")
    unit, scale, currency, definition = field
    reported = data["currency"], data["definition"]
    value = data["value_text"]
    compatibility = evaluate_value_compatibility(
        value_text=value,
        expected_currency=currency,
        expected_definition=definition,
        actual_currency=data["currency"],
        actual_definition=data["definition"],
    )
    if (
        compatibility["status"] == "incompatible"
        or (value is None and reported != (currency, definition))
        or (data["unit"], data["scale"]) != (unit, scale)
    ):
        raise ConnectorRefused("incompatible_observation")


def record_observation(
    host: Connection, *, actor: Account, observation: ConnectorObservation, now: datetime
) -> ConnectorObservation:
    """Insert a UTC snapshot or return the current exact version on retry."""
    _require_admin(actor)
    if observation.timezone != "UTC":
        raise ConnectorRefused("invalid_observation_timezone")
    data = asdict(observation)
    del data["max_age_seconds"], data["rights"], data["policy_epoch"], data["observation_version"]
    for name in _TIMES:
        if data[name] is not None:
            data[name] = _utc_stamp(data[name])
    if observation.value_text is None and observation.status == "fresh":
        data["status"] = "missing"
    _clear_unusable_value(data)
    fingerprint = {key: value for key, value in data.items() if key != "ingestion_time"}
    data["observation_version"] = hashlib.sha256(canonical_json(fingerprint).encode()).hexdigest()
    stamp = _utc_stamp(now)
    with store.write_transaction(host):
        _check_field(host, data)
        connector, obs_id = observation.connector_id, observation.observation_id
        latest = _latest(host, connector, obs_id)
        key = tuple(data[name] for name in _KEY)
        if (saved := _cursor(host, _EXACT, *key).fetchone()) is not None:
            # A staged record leaves the current approved correction eligible for retry.
            if saved != latest and saved != _latest(host, connector, obs_id, approved=True):
                raise ConnectorConflict(409, "observation_version_conflict")
            return _observation(saved)
        if latest is not None and stamp <= latest["created_at"]:
            # Order corrections even when their arrival clocks are identical.
            previous = datetime.fromisoformat(latest["created_at"])
            stamp = _utc_stamp(previous + timedelta(microseconds=1))
        data["created_at"] = stamp
        sql = """INSERT INTO connector_observations VALUES (
                     :connector_id, :descriptor_version, :observation_id, :observation_version,
                     :field_id, :issuer_id, :raw_issuer, :perimeter, :instrument_id, :period,
                     :source_locator, :value_text, :display_text, :unit, :scale, :currency,
                     :definition, :limitations, :observation_time, :publication_time,
                     :release_vintage, :ingestion_time, :timezone, :status, :created_at
                 ) RETURNING *"""
        cursor = host.cursor()
        cursor.row_factory = Row
        try:
            return _observation(cursor.execute(sql, data).fetchone())
        except IntegrityError as error:
            raise ConnectorRefused("invalid_observation") from error


def _authority(source: AuthoritySource, outside: Sequence[Path] = ()) -> Authority:
    try:
        if source is None:
            return read_authority(outside=outside)
        authority = source() if callable(source) else source
    except AuthorityUnavailableError as error:
        raise ConnectorUnavailable() from error
    if not isinstance(authority, Authority):
        raise ConnectorUnavailable()
    return authority


def _decision_time(authority: Authority, *bounds: datetime | None) -> datetime:
    times = (authority.now, *(at for at in bounds if at is not None))
    if any(at.utcoffset() is None for at in times):
        raise ConnectorRefused("invalid_observation_time")
    return max(times)


def _require_visible(host: Connection, row: Row | None) -> Row:
    if row is None or row["connector_id"] is None or row["status"] in _WITHHELD:
        raise ConnectorNotFound()
    connector, obs_id = row["connector_id"], row["observation_id"]
    for approved in (True, False):
        latest = _latest(host, connector, obs_id, approved=approved)
        if latest is None or latest["status"] in _WITHHELD:
            raise ConnectorNotFound()
    return row


def _grant_keys(issuers: Iterable[str]) -> set[str]:
    keys: set[str] = set()
    pending = {issuer.strip() for issuer in issuers} - {""}
    while pending:
        key = pending.pop()
        keys.add(key)
        variants = (entitlements.canonical_issuer_id(key), issuer_grant_key(key).strip())
        pending.update(value for value in variants if value and value not in keys)
    return keys


def _live_policy(
    host: Connection,
    row: Row,
    actor: int,
    authority: Authority,
    now: datetime,
    **boundary: Unpack[_AuthorityBoundary],
) -> tuple[Row, ConnectorRights]:
    connector, issuer = row["connector_id"], row["issuer_id"]
    issuers = (issuer, row["raw_issuer"])
    canonical = tuple(map(entitlements.canonical_issuer_id, issuers))
    revoked = (key for revoked_actor, key in authority.revoked_grants if revoked_actor == actor)
    if connector in authority.suspended_connectors or _grant_keys(issuers) & _grant_keys(revoked):
        raise ConnectorNotFound()
    sql = """SELECT p.audience_json, a.audience_json AS active_audience,
                    a.cutoff_policy, a.max_age_seconds, p.cutoff_policy AS pinned_cutoff_policy,
                    p.max_age_seconds AS pinned_max_age_seconds, s.policy_epoch
             FROM connector_state s
             JOIN connector_versions p ON p.connector_id=s.connector_id AND p.version=?
             JOIN connector_versions a
               ON a.connector_id=s.connector_id AND a.version=s.active_version
             WHERE s.connector_id=? AND s.status='approved'"""
    policy = _cursor(host, sql, row["descriptor_version"], connector).fetchone()
    if policy is None:
        raise ConnectorNotFound()
    for raw in (policy["audience_json"], policy["active_audience"]):
        audience = json.loads(raw)
        if not _permits(audience, actor, issuer) or (
            audience["scope"] == "private_issuer"
            and (None in canonical or not evidence_resolver.has_issuer_grant(host, issuer, actor))
        ):
            raise ConnectorNotFound()
    _check_field(host, row)
    return policy, effective_connector_rights(
        host,
        connector_id=connector,
        descriptor_version=row["descriptor_version"],
        field_id=row["field_id"],
        authority=authority,
        outside=boundary.get("outside", ()),
        now=now,
    )


def resolve_observation(
    host: Connection, *, requested_use: str, **lookup: Unpack[ObservationScope]
) -> ConnectorObservation:
    """Authorize a current projection and reject stale expected versions as unavailable."""
    actor = lookup["actor"]
    if not _enabled(actor):
        raise ConnectorNotFound()
    with read_transaction(host):
        outside = lookup.get("outside", ())
        live = _authority(lookup["authority"], outside)
        now = _decision_time(live, lookup["now"])
        row = _latest(host, lookup["connector_id"], lookup["observation_id"], approved=True)
        row = _require_visible(host, row)
        if lookup.get("expected_version") not in (None, row["observation_version"]):
            raise ConnectorNotFound()
        policy, rights = _live_policy(host, row, actor.id, live, now, outside=outside)
        require_connector_rights(rights, ("display", requested_use))
        return _observation(row, policy=policy, rights=rights, now=now)


def project_coverage_observation(
    host: Connection, **scope: Unpack[ObservationScope]
) -> ConnectorObservation:
    """Use the shared display decision and observation fields for Coverage."""
    return resolve_observation(host, requested_use="display", **scope)


def require_connector_rights(rights: ConnectorRights, uses: Iterable[str]) -> None:
    for use in uses:
        if use == "display" and not rights.display:
            raise ConnectorNotFound()
        if use == "onward_distribution" and not rights.onward_distribution:
            raise ConnectorRefused("distribution_not_permitted")
        rights.require(use)


def _save_pin(host: Connection, row: Row, pin: _NotePin, at: datetime, role: PinRole) -> None:
    key = (pin["note_id"], *(row[name] for name in _KEY))
    sql = """SELECT role FROM note_connector_pins
             WHERE (note_id, connector_id, descriptor_version, observation_id,
                    observation_version) = (?, ?, ?, ?, ?)"""
    existing = _cursor(host, sql, *key).fetchone()
    if existing is not None and existing["role"] != role:
        raise ConnectorConflict(409, "pin_role_conflict")
    if role == "current_basis":
        connector_id, observation_id = row["connector_id"], row["observation_id"]
        latest = _latest(host, connector_id, observation_id, approved=True)
        if row != latest:
            raise ConnectorConflict(409, "observation_superseded")
    if existing is None:
        sql = "INSERT INTO note_connector_pins VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        try:
            host.execute(sql, (*key, role, pin["actor"].id, _utc_stamp(at)))
        except IntegrityError as error:
            raise ConnectorRefused("invalid_observation_pin") from error


def pin_observation_to_note(
    iq: Connection,
    host: Connection,
    *,
    clock: Callable[[], datetime] | None = None,
    **pin: Unpack[_NotePin],
) -> ConnectorObservation:
    """Retain an exact stored observation on the actor's draft after checking live rights."""
    from deploy_workflow.iq import doc_versions

    _lock_order(host, iq)
    actor, note_id = pin["actor"], pin["note_id"]
    # Acquire IQ first and commit its pin requirement before releasing the host lock.
    with ExitStack() as host_lock, store.write_transaction(iq):
        sql = "SELECT 1 FROM research_notes WHERE idea_id=? AND owner_id=? AND status='draft'"
        if not _enabled(actor) or not iq.execute(sql, (note_id, actor.id)).fetchone():
            raise ConnectorNotFound()
        host_lock.enter_context(store.write_transaction(host))
        key = tuple(getattr(pin["observation"], name) for name in _KEY)
        row = _require_visible(host, _cursor(host, _EXACT, *key).fetchone())
        roots = pin.get("outside", ())
        source = pin.get("authority")
        if clock is None:
            clock = partial(datetime.now, UTC)
        post_lock_now = clock()
        live = _authority(source, roots)
        now = _decision_time(live, pin["now"], post_lock_now)
        policy, rights = _live_policy(host, row, actor.id, live, now, outside=roots)
        require_connector_rights(rights, RETAINED_READ)
        role = pin.get("role", "current_basis")
        if role not in ("current_basis", "historical_comparison"):
            raise ConnectorRefused("invalid_observation_pin")
        doc_versions.require_connector_pin_role(iq, note_id, row["observation_version"], role)
        _save_pin(host, row, pin, now, role)
        doc_versions.remember_connector_pins((iq, host), note_id)
        return _observation(row, policy=policy, rights=rights, now=now)


def copy_note_connector_pins(host: Connection, source: int, target: int) -> bool:
    """Carry provenance inside the calling service's authorized write boundary."""
    if not has_table(host, "note_connector_pins"):
        return False
    conflict = """SELECT 1 FROM note_connector_pins incoming
                  JOIN note_connector_pins existing
                    USING (connector_id, descriptor_version, observation_id, observation_version)
                  WHERE incoming.note_id=? AND existing.note_id=?
                    AND incoming.role<>existing.role LIMIT 1"""
    if host.execute(conflict, (source, target)).fetchone() is not None:
        raise ConnectorConflict(409, "pin_role_conflict")
    sql = """INSERT INTO note_connector_pins
             SELECT ?, connector_id, descriptor_version, observation_id, observation_version,
                    role, pinned_by, pinned_at
             FROM note_connector_pins WHERE note_id=? ON CONFLICT DO NOTHING"""
    return host.execute(sql, (target, source)).rowcount > 0


def _pre_connector_schema(host: Connection) -> bool:
    if host.execute("PRAGMA main.user_version").fetchone()[0] >= 4:
        return False
    if has_table(host, "schema_meta"):
        sql = "SELECT value FROM main.schema_meta WHERE key='schema_version'"
        row = host.execute(sql).fetchone()
        if row is None or row[0] not in ("1", "2", "3"):
            return False
    sql = """SELECT 1 FROM main.sqlite_schema
             WHERE name GLOB 'connector_*' OR name GLOB 'field_descriptors*'
                OR name GLOB 'note_connector_pins*' LIMIT 1"""
    return host.execute(sql).fetchone() is None


def _evaluate(
    host: Connection, note_ids: tuple[int, ...], **decision: Unpack[_Decision]
) -> ConnectorRights:
    sql = """SELECT o.* FROM note_connector_pins
             LEFT JOIN connector_observations o
                 USING (connector_id, descriptor_version, observation_id, observation_version)
             WHERE note_id IN (SELECT value FROM json_each(?))"""
    with read_transaction(host):
        if not note_ids:
            return _ALL
        if not has_table(host, "note_connector_pins"):
            return _ALL if _pre_connector_schema(host) else _NO_RIGHTS
        pins = _cursor(host, sql, json.dumps(note_ids)).fetchall()
        if not pins:
            return _ALL
        actor_id = decision["actor_id"]
        if actor_id is None:
            return _NO_RIGHTS
        try:
            roots = decision.get("outside", ())
            now = decision.get("now")
            live = _authority(decision.get("authority"), roots)
            at = _decision_time(live, now)
            rights = asdict(_ALL)
            for row in pins:
                _require_visible(host, row)
                _, current = _live_policy(host, row, actor_id, live, at, outside=roots)
                for key in rights:
                    rights[key] = rights[key] and getattr(current, key)
            return ConnectorRights(**rights)
        except ConnectorUnavailable as error:
            _LOG.warning("Connector authority unavailable (%s)", type(error).__name__)
        except (ConnectorNotFound, ConnectorRefused):
            # Missing or refused pins grant no rights.
            pass
        return _NO_RIGHTS


def evaluate_note_connector_rights(
    host: Connection, note_id: int, **decision: Unpack[_Decision]
) -> ConnectorRights:
    return _evaluate(host, (note_id,), **decision)


def resolve_session_pinned_note_ids(iq: Connection, session_id: str) -> tuple[int, ...]:
    sql = """WITH RECURSIVE ancestry(id, idea_id, source_id) AS (
                 SELECT id, idea_id, source_id FROM sessions WHERE id=?
                 UNION SELECT s.id, s.idea_id, s.source_id FROM sessions s
                       JOIN ancestry a ON s.id=a.source_id
             )
             SELECT id, idea_id FROM ancestry"""
    with read_transaction(iq):
        ancestors = iq.execute(sql, (session_id,)).fetchall()
        notes = {note_id for _, note_id in ancestors if note_id is not None}
        if ancestors and has_table(iq, "note_bindings"):
            ids = json.dumps([sid for sid, _ in ancestors])
            sql = """SELECT note_id FROM note_bindings
                     WHERE session_id IN (SELECT value FROM json_each(?))"""
            bindings = iq.execute(sql, (ids,))
            notes.update(note_id for (note_id,) in bindings)
    return tuple(sorted(notes))


def evaluate_session_connector_rights(
    iq: Connection, host: Connection, session_id: str, **decision: Unpack[_Decision]
) -> ConnectorRights:
    from deploy_workflow.iq import doc_versions

    _lock_order(host, iq)
    with read_transaction(iq):
        linked = resolve_session_pinned_note_ids(iq, session_id)
        # Check the required roles and evaluate the installed pins in the same host snapshot.
        with read_transaction(host):
            if any(doc_versions.missing_required_connector_pins(iq, host, note) for note in linked):
                return _NO_RIGHTS
            return _evaluate(host, linked, **decision)
