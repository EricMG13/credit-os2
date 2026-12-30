"""Register verified document versions and bind them to draft Research Notes."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Unpack
from urllib.parse import quote
from uuid import uuid4

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chat, edition_rights, notes, theme_claims, thesis
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq.connectors import (
    ConnectorConflict,
    ConnectorError,
    ConnectorRefused,
    ConnectorRights,
)
from deploy_workflow.iq.evidence_resolver import EvidenceConfig, Run
from deploy_workflow.iq.monitoring_lineage import monitoring_writes_enabled
from deploy_workflow.iq.publication_service import _DIGEST, Refused, _digest
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.storage_core import external_authority as authority_store
from deploy_workflow.storage_core.protocols import StoreError

type Db = sqlite3.Connection
type Stores = tuple[Db, Db]
type Authorize = Callable[[], None] | None
type CheckDoc = Callable[[sqlite3.Row], None]
type VersionAuth = tuple[Callable[[], None], CheckDoc]


@dataclass(frozen=True)
class VersionInput:
    canonical_doc_key: str
    instrument_id: str
    stage: str
    release_at: str
    run_folder: str
    run_digest: str
    doc_sha256: str
    source_ref: str
    title: str
    actor_id: int
    now: datetime
    declared_mnpi_label: str | None = None


@dataclass(frozen=True)
class AliasInput:
    alias_ref: str
    doc_id: str
    doc_sha256: str
    actor_id: int
    now: datetime


@dataclass(frozen=True)
class ReplacementInput:
    preliminary_doc_id: str
    executed_doc_id: str
    summary: str
    actor_id: int
    now: datetime


@dataclass(frozen=True)
class PinInput:
    note_id: int
    doc_id: str
    role: str
    expected_rev: int
    operation_id: str
    actor_id: int
    now: datetime
    claim_id: str | None = None


def _writable_iq(stores: Stores) -> Db:
    if not monitoring_writes_enabled(stores[1]):
        raise Refused(503, "monitoring_writes_disabled")
    return stores[0]


@contextmanager
def _write_lock(stores: Stores, authorize: Authorize) -> Iterator[Db]:
    with ExitStack() as host_lock, write_transaction(stores[0]):
        if authorize is not None:
            host_lock.enter_context(write_transaction(stores[1]))
            authorize()
        yield _writable_iq(stores)


def _timestamp(value: str) -> str:
    try:
        return utc_text(datetime.fromisoformat(value))
    except (ValueError, StoreError, OverflowError) as error:
        raise Refused(422, "invalid_timestamp") from error


@contextmanager
def _verified_run(
    evidence: EvidenceConfig, folder: str, digest: str
) -> Iterator[tuple[sqlite3.Connection, Run]]:
    try:
        with edition_rights._library_snapshot(evidence) as db:
            run = edition_rights._live_doc_run(evidence, db, (folder, digest))
            if run is None:
                raise Refused(422, "unverified_source_pin")
            yield db, run
    except edition_rights._READ_ERRORS as error:
        raise Refused(503, "library_unavailable") from error


def _source_url(db: Db, data: VersionInput) -> str:
    sql = """SELECT id, document_name, sha256 FROM evidence_documents
             WHERE run_folder = ? AND document_name = ? LIMIT 2"""
    rows = db.execute(sql, (data.run_folder, data.source_ref)).fetchall()
    if len(rows) > 1:
        raise Refused(422, "ambiguous_document_ref")
    if not rows or str(rows[0][2] or "").lower() != data.doc_sha256:
        raise Refused(422, "unverified_document_ref")
    run = (library_store.get_run_payload(db, data.run_folder) or {}).get("run")
    if not isinstance(run, dict) or not isinstance(evidence := run.get("evidence"), dict):
        raise Refused(422, "unverified_document_ref")
    groups = [evidence.get(key, []) for key in ("sources", "unused", "unrecorded")]
    if not all(isinstance(group, list) for group in groups):
        raise Refused(422, "unverified_document_ref")
    matches = [
        i
        for i, item in enumerate(item for group in groups for item in group)
        if isinstance(item, dict)
        and item.get("name") == data.source_ref
        and str(item.get("sha256") or "").lower() == data.doc_sha256
    ]
    if len(matches) != 1:
        code = "ambiguous_document_ref" if matches else "unverified_document_ref"
        raise Refused(422, code)
    return f"/report/{quote(data.run_folder, safe='')}#evidence/sources/-/file-{matches[0]}"


def _save_alias(iq: Db, ref: str, doc_id: str | None, digest: str, stamp: str) -> bool:
    sql = "SELECT doc_id, doc_sha256 FROM doc_version_aliases WHERE alias_ref = ?"
    if (row := iq.execute(sql, (ref,)).fetchone()) is not None:
        if tuple(row) != (doc_id, digest):
            raise Refused(409, "alias_conflict")
        return True
    if doc_id is not None:
        iq.execute("INSERT INTO doc_version_aliases VALUES (?,?,?,?)", (ref, doc_id, digest, stamp))
    return False


def _save_version(
    iq: Db, data: VersionInput, release: str, source: tuple[Run, str], check_doc: CheckDoc | None
) -> dict[str, Any]:
    run, url = source
    issuer = authority_store.issuer_grant_key(run.issuer)
    fields = asdict(data) | {"issuer": issuer, "release_at": release}
    sql = """SELECT *, stage = :stage AND doc_sha256 = :doc_sha256
             AND release_at = :release_at AND run_folder = :run_folder AND run_digest = :run_digest
             AND source_ref = :source_ref AND title = :title AS identical FROM doc_versions
             WHERE issuer_id = :issuer AND instrument_id = :instrument_id
             AND canonical_doc_key = :canonical_doc_key"""
    if (row := iq.execute(sql, fields).fetchone()) is not None:
        if not row["identical"]:
            raise Refused(409, "doc_key_conflict")
        if check_doc is not None:
            check_doc(row)
        return {"doc_id": row["doc_id"], "evidence_url": row["evidence_url"], "replayed": True}
    alias = f"{issuer}|{data.instrument_id}|{data.stage}|{data.canonical_doc_key}"
    sql = """SELECT * FROM doc_versions
             WHERE issuer_id = ? AND instrument_id = ? AND stage = ? AND doc_sha256 = ?"""
    match = iq.execute(sql, (issuer, data.instrument_id, data.stage, data.doc_sha256)).fetchone()
    stamp = utc_text(data.now)
    if match is not None and check_doc is not None:
        check_doc(match)
    _save_alias(iq, alias, None if match is None else match["doc_id"], data.doc_sha256, stamp)
    if match is not None:
        return {
            "doc_id": match["doc_id"],
            "evidence_url": match["evidence_url"],
            "deduplicated": True,
        }
    doc_id = uuid4().hex
    fields.update(doc_id=doc_id, raw_issuer=run.issuer, url=url, owner=run.owner_id)
    fields.update(label="private" if run.private else "public", stamp=stamp)
    sql = """INSERT INTO doc_versions
             (doc_id, canonical_doc_key, issuer_id, raw_issuer, instrument_id, stage, release_at,
              run_folder, run_digest, doc_sha256, evidence_url, mnpi_label, owner_id, source_ref,
              title, verified_by, verified_at)
             VALUES (:doc_id, :canonical_doc_key, :issuer, :raw_issuer, :instrument_id,
                     :stage, :release_at, :run_folder, :run_digest, :doc_sha256, :url,
                     :label, :owner, :source_ref, :title, :actor_id, :stamp)"""
    iq.execute(sql, fields)
    return {"doc_id": doc_id, "evidence_url": url}


def register_version(
    stores: Stores, evidence: EvidenceConfig, data: VersionInput, checks: VersionAuth | None = None
) -> dict[str, Any]:
    _writable_iq(stores)
    required = (data.canonical_doc_key, data.instrument_id, data.source_ref, data.title)
    if data.stage not in ("preliminary", "executed") or not all(map(str.strip, required)):
        raise Refused(400, "invalid_request")
    release_at = _timestamp(data.release_at)
    if not _DIGEST.fullmatch(data.run_digest):
        raise Refused(422, "unverified_source_pin")
    if not _DIGEST.fullmatch(data.doc_sha256):
        raise Refused(422, "unverified_document_ref")
    with _verified_run(evidence, data.run_folder, data.run_digest) as (db, run):
        if data.declared_mnpi_label not in (None, "private" if run.private else "public"):
            raise Refused(422, "mnpi_label_mismatch")
        url = _source_url(db, data)
    authorize, check_doc = checks if checks is not None else (None, None)
    with _write_lock(stores, authorize) as iq:
        return _save_version(iq, data, release_at, (run, url), check_doc)


def _document(iq: Db, doc_id: str) -> sqlite3.Row:
    sql = "SELECT * FROM doc_versions WHERE doc_id = ?"
    row: sqlite3.Row | None = iq.execute(sql, (doc_id,)).fetchone()
    if row is None:
        raise Refused(404, "document_not_found")
    return row


def register_alias(
    stores: Stores, data: AliasInput, *, authorize: Authorize = None
) -> dict[str, Any]:
    with _write_lock(stores, authorize) as iq:
        if _document(iq, data.doc_id)["doc_sha256"] != data.doc_sha256:
            raise Refused(422, "unverified_document_ref")
        replayed = _save_alias(iq, data.alias_ref, data.doc_id, data.doc_sha256, utc_text(data.now))
        return {"doc_id": data.doc_id, "alias_ref": data.alias_ref, "replayed": replayed}


def register_replacement(
    stores: Stores, data: ReplacementInput, *, authorize: Authorize = None
) -> dict[str, Any]:
    with _write_lock(stores, authorize) as iq:
        pre = _document(iq, data.preliminary_doc_id)
        exe = _document(iq, data.executed_doc_id)
        scope = (pre["issuer_id"], pre["instrument_id"])
        if (
            data.preliminary_doc_id == data.executed_doc_id
            or (pre["stage"], exe["stage"]) != ("preliminary", "executed")
            or scope != (exe["issuer_id"], exe["instrument_id"])
            or not data.summary.strip()
        ):
            raise Refused(422, "invalid_replacement")
        if datetime.fromisoformat(exe["release_at"]) < datetime.fromisoformat(pre["release_at"]):
            raise Refused(422, "invalid_release_order")
        pair = (*scope, data.preliminary_doc_id, data.executed_doc_id)
        sql = """SELECT replacement_id FROM doc_replacements
                 WHERE issuer_id = ? AND instrument_id = ?
                 AND preliminary_doc_id = ? AND executed_doc_id = ?"""
        if (row := iq.execute(sql, pair).fetchone()) is not None:
            return {"replacement_id": row[0], "replayed": True}
        replacement_id = uuid4().hex
        sql = "INSERT INTO doc_replacements VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
        iq.execute(sql, (replacement_id, *pair, data.summary, data.actor_id, utc_text(data.now)))
        return {"replacement_id": replacement_id}


def _validate_binding(iq: Db, data: PinInput, doc: sqlite3.Row) -> None:
    try:
        version = thesis.latest_version(iq, data.note_id)
    except thesis.InvalidValue as error:
        raise Refused(422, "issuer_scope_mismatch") from error
    issuer_key = authority_store.issuer_grant_key
    if version is None or doc["issuer_id"] not in set(map(issuer_key, version.issuers)):
        raise Refused(422, "issuer_scope_mismatch")
    if data.claim_id is not None:
        try:
            saved = theme_claims.read(iq, version.id)
        except ValueError as error:
            raise Refused(422, "invalid_claim_binding") from error
        if not any(item.claim.id == data.claim_id for item in saved):
            raise Refused(422, "invalid_claim_binding")


def _pin_is_private(host: Db, evidence: EvidenceConfig, doc: sqlite3.Row, actor: int) -> bool:
    with _verified_run(evidence, doc["run_folder"], doc["run_digest"]) as (_, run):
        private = doc["mnpi_label"] == "private" or run.private
    try:
        authority = authority_store.read_authority(outside=evidence.outside)
    except authority_store.AuthorityUnavailableError as error:
        raise Refused(503, "authority_unavailable") from error
    if not edition_rights._doc_access((host, evidence), authority, doc, (actor,), private):
        raise Refused(403, "source_access_denied")
    return private


def _save_pin(iq: Db, data: PinInput, doc: sqlite3.Row, *, promote: bool) -> None:
    scope = (doc["issuer_id"], doc["instrument_id"])
    if data.role == "current_basis":
        sql = """DELETE FROM note_doc_pins WHERE note_id = ? AND issuer_id = ?
                 AND instrument_id = ? AND role = 'current_basis'"""
        iq.execute(sql, (data.note_id, *scope))
    sql = """INSERT INTO note_doc_pins VALUES (?, ?, ?, ?, ?, ?, ?)
             ON CONFLICT(note_id, doc_id) DO UPDATE SET role = excluded.role,
                 issuer_id = excluded.issuer_id, instrument_id = excluded.instrument_id,
                 claim_id = excluded.claim_id, pinned_at = excluded.pinned_at"""
    stamp = utc_text(data.now)
    iq.execute(sql, (data.note_id, data.doc_id, *scope, data.role, data.claim_id, stamp))
    if promote:
        sql = "SELECT id FROM sessions WHERE idea_id = ? LIMIT 1"
        if (row := iq.execute(sql, (data.note_id,)).fetchone()) is not None:
            chat.raise_label(iq, row[0], now=data.now)
        else:
            sql = "UPDATE research_notes SET mnpi_label = 'private' WHERE idea_id = ?"
            iq.execute(sql, (data.note_id,))


def pin_note_document(
    stores: Stores,
    evidence: EvidenceConfig,
    data: PinInput,
    *,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    with ExitStack() as locks, write_transaction(stores[0]):
        iq = _writable_iq(stores)
        note = notes._note(iq, data.note_id)
        if note is None or note.owner_id != data.actor_id:
            raise Refused(404, "not_found")
        locks.enter_context(write_transaction(stores[1]))
        data = replace(data, now=max(data.now, (clock or partial(datetime.now, UTC))()))
        scope = stores, data.note_id, data.actor_id, evidence.outside, data.now
        connector_rights(*scope, "retention", "display")
        idea = thesis.idea(iq, data.note_id)
        op = (data.note_id, data.actor_id, data.operation_id)
        digest = _digest((data.doc_id, data.role, data.claim_id))
        sql = """SELECT payload_digest, result_rev FROM note_doc_pin_ops
                 WHERE note_id = ? AND actor_id = ? AND operation_id = ?"""
        if (row := iq.execute(sql, op).fetchone()) is not None:
            if row[0] != digest:
                raise Refused(409, "operation_conflict")
            return {"replayed": True, "rev": row[1], "doc_id": data.doc_id}
        if note.status != "draft":
            raise Refused(422, "note_not_draft")
        if idea.rev != data.expected_rev:
            raise Refused(409, "revision_conflict")
        if data.role not in ("current_basis", "historical_comparison"):
            raise Refused(400, "invalid_request")
        doc = _document(iq, data.doc_id)
        _validate_binding(iq, data, doc)
        private = _pin_is_private(stores[1], evidence, doc, data.actor_id)
        _save_pin(iq, data, doc, promote=private and note.mnpi_label != "private")
        rev = idea.rev + 1
        iq.execute("UPDATE ideas SET rev = ? WHERE id = ?", (rev, data.note_id))
        sql = "INSERT INTO note_doc_pin_ops VALUES (?, ?, ?, ?, ?, ?)"
        iq.execute(sql, (*op, digest, rev, utc_text(data.now)))
        return {"replayed": False, "rev": rev, "doc_id": data.doc_id}


type _PinRef = tuple[str, str]


def _pin_refs(host: Db, note_id: int) -> set[_PinRef]:
    sql = "SELECT observation_version, role FROM note_connector_pins WHERE note_id = ?"
    return {(version, role) for version, role in host.execute(sql, (note_id,))}


def _parse_required_pins(raw: str) -> tuple[set[str], set[_PinRef]]:
    legacy: set[str] = set()
    exact: set[_PinRef] = set()
    if raw == "1":
        return legacy, exact
    try:
        entries: object = json.loads(raw)
    except (TypeError, ValueError, RecursionError) as error:
        raise ConnectorRefused("invalid_observation_pin") from error
    if not isinstance(entries, list):
        raise ConnectorRefused("invalid_observation_pin")
    for entry in entries:
        match entry:
            case str() as version:
                legacy.add(version)
            case [str() as version, ("current_basis" | "historical_comparison") as role]:
                exact.add((version, role))
            case _:
                raise ConnectorRefused("invalid_observation_pin")
    return legacy, exact


def _pin_marker(note_id: int) -> str:
    return f"connector_pins_required:{note_id}"


def _required_pins(iq: Db, note_id: int) -> tuple[set[str], set[_PinRef]] | None:
    if not has_table(iq, "meta"):
        return None
    row = iq.execute("SELECT value FROM meta WHERE key = ?", (_pin_marker(note_id),)).fetchone()
    return _parse_required_pins(row[0]) if row and row[0] else None


def require_connector_pin_role(iq: Db, note_id: int, version: str, role: str) -> None:
    """Reject changing the role of a pin that IQ already requires."""
    required = _required_pins(iq, note_id)
    if required is not None and any(
        pinned == version and required_role != role for pinned, required_role in required[1]
    ):
        raise ConnectorConflict(409, "pin_role_conflict")


def remember_connector_pins(stores: Stores, note_id: int) -> None:
    """Record the host pins in IQ while the caller holds both write locks."""
    iq, host = stores
    legacy, required = _required_pins(iq, note_id) or (set(), set())
    pins = _pin_refs(host, note_id) | required
    versions = {version for version, _ in pins}
    if len(pins) != len(versions):
        raise ConnectorConflict(409, "pin_role_conflict")
    entries = [*sorted(legacy - versions), *sorted(pins)]
    # The IQ requirement survives a failed host commit.
    iq.execute("REPLACE INTO meta VALUES (?, ?)", (_pin_marker(note_id), json.dumps(entries)))


def copy_connector_pins(stores: Stores, target: int, *sources: int) -> None:
    _, host = stores
    copied = [observations.copy_note_connector_pins(host, src, target) for src in sources]
    if any(copied):
        remember_connector_pins(stores, target)


def missing_required_connector_pins(iq: Db, host: Db, note_id: int) -> bool:
    """Check that host pins satisfy the durable IQ requirements for a note."""
    try:
        required = _required_pins(iq, note_id)
    except ConnectorRefused:
        return True
    if required is None:
        return False
    if not has_table(host, "note_connector_pins"):
        return True
    legacy, exact = required
    pins = _pin_refs(host, note_id)
    return not pins or not exact <= pins or not legacy <= {version for version, _ in pins}


def evaluate_connector_rights(
    stores: Stores, note_id: int, **decision: Unpack[observations._Decision]
) -> ConnectorRights:
    iq, host = stores
    if missing_required_connector_pins(iq, host, note_id):
        return ConnectorRights()
    return observations.evaluate_note_connector_rights(host, note_id, **decision)


def connector_rights(
    stores: Stores, note: int, actor: int, outside: tuple[Path, ...], now: datetime, *uses: str
) -> ConnectorRights:
    authority = partial(authority_store.read_authority, outside=outside)
    rights = evaluate_connector_rights(stores, note, actor_id=actor, now=now, authority=authority)
    try:
        observations.require_connector_rights(rights, uses)
    except ConnectorError as error:
        raise Refused(error.status, "not_found" if error.status == 404 else error.code) from None
    return rights
