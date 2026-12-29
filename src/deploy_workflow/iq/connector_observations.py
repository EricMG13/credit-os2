"""Immutable connector observations and live decisions for their durable consumers."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from sqlite3 import Connection, Row
from typing import Any, Literal, NotRequired, TypedDict, Unpack, cast

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.iq import evidence_resolver
from deploy_workflow.iq.connectors import (
    AuthoritySource,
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
RETAINED_READ = ("display", "retention")
_ALL = ConnectorRights(True, True, True, True, True, True)
_KEY = ("connector_id", "descriptor_version", "observation_id", "observation_version")
_EXACT = """SELECT * FROM connector_observations
            WHERE (connector_id, descriptor_version, observation_id, observation_version)
                = (?, ?, ?, ?)"""
_WITHHELD = ("withheld", "suspended", "unavailable")


class ObservationScope(TypedDict):
    connector_id: str
    observation_id: str
    actor: Account
    authority: AuthoritySource
    now: datetime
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
    rights: ConnectorRights = ConnectorRights()
    policy_epoch: int = 0


class _NotePin(TypedDict):
    note_id: int
    observation: ConnectorObservation
    actor: Account
    authority: AuthoritySource
    now: datetime
    role: NotRequired[PinRole]


class _Decision(TypedDict):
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


def _observation(
    row: Row, *, policy: Row | None = None, rights: ConnectorRights = ConnectorRights()
) -> ConnectorObservation:
    values: dict[str, Any] = {name: row[name] for name in row.keys() if name != "created_at"}
    for name in _TIMES:
        if values[name] is not None:
            values[name] = datetime.fromisoformat(values[name])
    if policy is not None:
        values["max_age_seconds"] = policy["max_age_seconds"]
        values["policy_epoch"] = policy["policy_epoch"]
    return ConnectorObservation(**values, rights=rights)


def record_observation(
    host: Connection, *, actor: Account, observation: ConnectorObservation, now: datetime
) -> ConnectorObservation:
    """Insert a UTC snapshot or return the existing exact version on retry."""
    _require_admin(actor)
    if observation.timezone != "UTC":
        raise ConnectorRefused("invalid_observation_timezone")
    data = asdict(observation)
    del data["max_age_seconds"], data["rights"], data["policy_epoch"], data["observation_version"]
    for name in _TIMES:
        if data[name] is not None:
            data[name] = utc_text(data[name])
    if observation.value_text is None and observation.status == "fresh":
        data["status"] = "missing"
    fingerprint = {key: value for key, value in data.items() if key != "ingestion_time"}
    data["observation_version"] = hashlib.sha256(canonical_json(fingerprint).encode()).hexdigest()
    stamp = utc_text(now)
    with write_transaction(host):
        key = tuple(data[name] for name in _KEY)
        if (saved := _cursor(host, _EXACT, *key).fetchone()) is not None:
            return _observation(saved)
        latest = _latest(host, observation.connector_id, observation.observation_id)
        if latest is not None and stamp <= latest["created_at"]:
            # Order corrections even when their arrival clocks are identical.
            previous = datetime.fromisoformat(latest["created_at"])
            stamp = utc_text(previous + timedelta(microseconds=1))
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
        return _observation(cursor.execute(sql, data).fetchone())


def _authority(source: AuthoritySource) -> Authority:
    try:
        return source() if callable(source) else source or read_authority()
    except AuthorityUnavailableError as error:
        raise ConnectorUnavailable() from error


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
    host: Connection, row: Row, actor: int, authority: Authority, now: datetime
) -> tuple[Row, ConnectorRights]:
    connector, issuer = row["connector_id"], row["issuer_id"]
    issuers = (issuer, row["raw_issuer"])
    canonical = tuple(map(entitlements.canonical_issuer_id, issuers))
    revoked = (key for revoked_actor, key in authority.revoked_grants if revoked_actor == actor)
    if connector in authority.suspended_connectors or _grant_keys(issuers) & _grant_keys(revoked):
        raise ConnectorNotFound()
    sql = """SELECT p.audience_json, a.audience_json AS active_audience, a.max_age_seconds,
                    s.policy_epoch FROM connector_state s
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
    return policy, effective_connector_rights(
        host,
        connector_id=connector,
        descriptor_version=row["descriptor_version"],
        field_id=row["field_id"],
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
        authority = _authority(lookup["authority"])
        row = _latest(host, lookup["connector_id"], lookup["observation_id"], approved=True)
        if row is None or row["status"] in _WITHHELD:
            raise ConnectorNotFound()
        policy, rights = _live_policy(host, row, actor.id, authority, lookup["now"])
        if lookup.get("expected_version") not in (None, row["observation_version"]):
            raise ConnectorNotFound()
        require_connector_rights(rights, ("display", requested_use))
        return _observation(row, policy=policy, rights=rights)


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


def pin_observation_to_note(
    iq: Connection, host: Connection, **pin: Unpack[_NotePin]
) -> ConnectorObservation:
    """Retain an exact stored observation on the actor's draft after checking live rights."""
    _lock_order(host, iq)
    actor, note_id = pin["actor"], pin["note_id"]
    with write_transaction(iq):
        sql = "SELECT 1 FROM research_notes WHERE idea_id=? AND owner_id=? AND status='draft'"
        if not _enabled(actor) or not iq.execute(sql, (note_id, actor.id)).fetchone():
            raise ConnectorNotFound()
        with write_transaction(host):
            key = tuple(getattr(pin["observation"], name) for name in _KEY)
            row = _cursor(host, _EXACT, *key).fetchone()
            if row is None or row["status"] in _WITHHELD:
                raise ConnectorNotFound()
            now, authority = pin["now"], _authority(pin["authority"])
            policy, rights = _live_policy(host, row, actor.id, authority, now)
            require_connector_rights(rights, RETAINED_READ)
            sql = """INSERT INTO note_connector_pins VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                     ON CONFLICT DO NOTHING"""
            role = pin.get("role", "current_basis")
            host.execute(sql, (note_id, *key, role, actor.id, utc_text(now)))
            return _observation(row, policy=policy, rights=rights)


def copy_note_connector_pins(host: Connection, source: int, target: int) -> bool:
    """Carry provenance inside the calling service's authorized write boundary."""
    if not has_table(host, "note_connector_pins"):
        return False
    sql = """INSERT INTO note_connector_pins
             SELECT ?, connector_id, descriptor_version, observation_id, observation_version,
                    role, pinned_by, pinned_at
             FROM note_connector_pins WHERE note_id=? ON CONFLICT DO NOTHING"""
    return host.execute(sql, (target, source)).rowcount > 0


def _evaluate(
    host: Connection,
    note_ids: tuple[int, ...],
    actor_id: int | None,
    authority: AuthoritySource = None,
    now: datetime | None = None,
) -> ConnectorRights:
    sql = """SELECT o.* FROM note_connector_pins
             LEFT JOIN connector_observations o
                 USING (connector_id, descriptor_version, observation_id, observation_version)
             WHERE note_id IN (SELECT value FROM json_each(?))"""
    with read_transaction(host):
        if not note_ids or not has_table(host, "note_connector_pins"):
            return _ALL
        pins = _cursor(host, sql, json.dumps(note_ids)).fetchall()
        if not pins:
            return _ALL
        if actor_id is None:
            return ConnectorRights()
        try:
            live = _authority(authority)
            at = live.now if now is None else now
            rights = asdict(_ALL)
            for row in pins:
                if row["connector_id"] is None or row["status"] in _WITHHELD:
                    return ConnectorRights()
                _, live_rights = _live_policy(host, row, actor_id, live, at)
                rights = {key: value and getattr(live_rights, key) for key, value in rights.items()}
            return ConnectorRights(**rights)
        except (ConnectorNotFound, ConnectorUnavailable):
            return ConnectorRights()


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
    _lock_order(host, iq)
    with read_transaction(iq):
        linked = resolve_session_pinned_note_ids(iq, session_id)
        return _evaluate(host, linked, **decision)
