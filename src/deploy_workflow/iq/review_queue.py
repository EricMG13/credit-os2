"""Project current review rights and record dispositions under the IQ write lock."""

import hmac
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack, closing
from dataclasses import dataclass, replace
from datetime import datetime
from functools import cache, partial
from pathlib import Path
from typing import Any

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import edition_rights, evidence_resolver, monitoring_schema, notes, thesis
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq.feeds import LIVE_FEEDS
from deploy_workflow.iq.monitoring_job import ChronologySync, _host_seq, story_digest_v1
from deploy_workflow.iq.publication_authority import canonical_json
from deploy_workflow.iq.publication_service import Edition, Refused, _digest
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.signal_carry import Carried, NoLongerPermitted, _sqlite_int, open_signal_ro
from deploy_workflow.signal import ai_ledger
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import issuer_grant_key, read_authority

_LOG = logging.getLogger(__name__)
_FALLBACK = "No external live market feeds configured — use What changed for manual comparison."
_LINKED = ("lineage_root_id", "origin_note_id", "current_note_id", "disposition_note_id")
type _Fields = Mapping[str, Any]
type _History = Sequence[_Fields]
type _Wire = dict[str, Any]
type _Access = Callable[[int | None], bool]
type _DB = sqlite3.Connection
type _Overlay = ProjectedOverlay | None
type _Op = tuple[str, int, str, str]


@dataclass(frozen=True)
class QueueContext:
    iq: sqlite3.Connection
    host: sqlite3.Connection
    evidence: evidence_resolver.EvidenceConfig
    signal_root: Path
    attachments_authorized: Callable[[int, int], bool]
    now: Callable[[], datetime]
    chronology_sync: ChronologySync | None = None
    allowed_event_ids: frozenset[str] | None = None


@dataclass(frozen=True)
class Viewer:
    actor_id: int
    is_admin: bool


@dataclass(frozen=True)
class DispositionInput:
    note_id: int
    event_id: str
    disposition: str
    expected_event_rev: int
    operation_id: str
    reason: str | None = None
    successor_note_id: int | None = None


type ProjectedOverlay = Mapping[str, tuple[_Fields, _History]]  # Event ID -> patch and history


def _verify_signal_event(database: Callable[[], _DB], event: _Fields) -> bool:
    saved = _evidence(event)
    story, digest, carried = map(saved.get, ("story_id", "story_digest_v1", "carried_sources"))
    if not (
        isinstance(digest, str)
        and re.fullmatch(r"[0-9a-f]{64}", digest)
        and _sqlite_int(story)
        and isinstance(carried, list)
        and carried
    ):
        return False
    try:
        sources = tuple(Carried(**row) for row in carried)
    except (TypeError, ValueError):
        return False
    db, store_id = database(), sources[0].store_id
    if any(source.store_id != store_id for source in sources):
        return False
    try:
        ai_ledger.verify_sources(db, store_id, tuple(source.admitted() for source in sources))
    except ai_ledger.SourceRevoked:
        return False
    sql = """SELECT 1 FROM sources WHERE id = ? AND shared_excerpt_permitted = 1
             AND excerpt_epoch = ?"""
    required = (src for src in sources if src.used_excerpt or src.source_kind == "vendor_email")
    epochs = ((src.source_id, src.excerpt_epoch) for src in required)
    if any(db.execute(sql, epoch).fetchone() is None for epoch in epochs):
        return False
    sql = """SELECT s.*, i.library_key FROM stories s
             JOIN issuer_stories x ON x.story_id = s.id JOIN issuers i ON i.id = x.issuer_id
             WHERE s.id = ? AND i.library_key IS NOT NULL"""
    carried_ids = {source.source_id for source in sources}
    issuer = event["issuer_id"]
    return any(
        row["source_id"] in carried_ids
        and isinstance(row["library_key"], str)
        and issuer_grant_key(row["library_key"]) == issuer
        and isinstance(current := story_digest_v1(store_id, issuer, row), str)
        and hmac.compare_digest(current, digest)
        for row in db.execute(sql, (story,))
    )


def _signal_access(ctx: QueueContext, events: Sequence[_Fields]) -> set[str] | None:
    try:
        with ExitStack() as stack:

            @cache
            def database() -> _DB:
                db = stack.enter_context(closing(open_signal_ro(ctx.signal_root)))
                stack.enter_context(read_transaction(db))
                return db

            spreads = (event for event in events if event["trigger_kind"] == "signal_spread")
            return {event["event_id"] for event in spreads if _verify_signal_event(database, event)}
    except (NoLongerPermitted, OSError, sqlite3.Error, TypeError, ValueError) as error:
        error_frames(_LOG, "Monitoring Signal verification", error)
        return None


def _evidence(event: _Fields) -> _Wire:
    try:
        saved = json.loads(event["evidence_json"])
    except (TypeError, ValueError, RecursionError):
        return {}
    return saved if isinstance(saved, dict) else {}


def _doc_access(ctx: QueueContext, actor: int, event: _Fields) -> bool:
    if event["trigger_kind"] != "executed_terms":
        return False
    sql = """SELECT * FROM doc_versions WHERE issuer_id = ? AND instrument_id = ? AND
             ((doc_id, stage, evidence_url) = (?, 'preliminary', ?)
             OR (doc_id, stage, evidence_url) = (?, 'executed', ?))"""
    pins = ("preliminary_doc_id", "preliminary_url", "executed_doc_id", "executed_url")
    args = (event["issuer_id"], event["instrument_id"], *map(_evidence(event).get, pins))
    try:
        docs = ctx.iq.execute(sql, args).fetchall()
        components = edition_rights._doc_components((ctx.host, ctx.evidence), docs, (actor,))
        return len(docs) == 2 and all(component["display"] for component in components)
    except (*edition_rights._READ_ERRORS, ValueError, LookupError, TypeError) as error:
        error_frames(_LOG, "Monitoring document verification", error)
        return False


def _can_read(ctx: QueueContext, viewer: Viewer, note_id: int | None) -> bool:
    iq, host, actor = ctx.iq, ctx.host, viewer.actor_id
    try:
        if note_id is None or not (note := notes._note(iq, note_id)):
            return False
        sql = """SELECT id, idea_id, n, text, issuers, created_at FROM thesis_versions
                 WHERE idea_id = ? ORDER BY n DESC LIMIT 1"""
        row = iq.execute(sql, (note_id,)).fetchone()
        if row is None or not isinstance(scope := json.loads(row[4]), list):
            return False
        idea = thesis.idea(iq, note_id)
        issuers = thesis._issuer_list(scope) if scope else ()
        version = thesis.ThesisVersion(row[0], row[1], row[2], row[3], issuers, row[5])
        edition = Edition(note, idea, version)
        op = notes.publication_operation(iq, note_id)
        reader = notes.PublicationReader(actor, ctx.evidence.outside, viewer.is_admin)
        if not (
            note.owner_id == idea.owner_id
            and note.status not in ("draft", "in_review")
            and notes.has_publication_receipt(host, note_id)
            and notes._can_read(host, note, edition.version, actor)
            and notes.publication_visible(host, note, issuers, reader, op)
        ):
            return False
        if op is None:
            authority = read_authority(outside=reader.outside)
            revoked = edition_rights._revoked(authority, actor, issuers)
            return not revoked and ctx.attachments_authorized(note_id, actor)
        rights = edition_rights.RightsContext(iq, host, ctx.evidence, ctx.attachments_authorized)
        source = edition_rights.source_rights(rights, edition, op, recipient_id=actor)
        return op["status"] != "delivery_withheld" and source["display"]
    except (*edition_rights._READ_ERRORS, ValueError, LookupError, TypeError):
        return False


def _fields(row: _Fields, keys: str) -> _Wire:
    return {
        re.sub(r"_([a-z])", lambda match: match[1].upper(), key): value
        for key in keys.split()
        if type(value := row.get(key)) in (str, int, type(None))
    }


def _event_visible(event: _Fields | sqlite3.Row, access: _Access) -> bool:
    keys = ("current_note_id",) if event["status"] == "open" else _LINKED[1:]
    return any(access(event[key]) for key in keys)


def _project(
    ctx: QueueContext, viewer: Viewer, event: _Fields, access: _Access, extra: _History
) -> _Wire:
    tip = lineage.effective_delivered_edition(ctx.iq, ctx.host, event["lineage_root_id"])
    current = bool(tip and access(tip.note_id))
    author = bool(tip and current and tip.owner_id == viewer.actor_id)
    sql = "SELECT * FROM review_event_history WHERE event_id = ? ORDER BY id"
    history = (*map(dict, ctx.iq.execute(sql, (event["event_id"],))), *extra)
    keys = "story_id published_at observation_date before_bps after_bps delta_bps source_ref"
    if event["trigger_kind"] == "executed_terms":
        keys = "replacement_id preliminary_doc_id executed_doc_id"
        keys += " bound_claim_id preliminary_url executed_url"
    public = "event_id event_rev trigger_kind issuer_id instrument_id scope_level status opened_at"
    links = {key: event[key] if access(event[key]) else None for key in _LINKED}
    closed = access(event["disposition_note_id"] or event["current_note_id"])
    return _fields(dict(event) | links, public + " reason_summary " + " ".join(_LINKED)) | {
        "evidence": _fields(_evidence(event), keys + " summary"),
        "closedAt": event["closed_at"] if closed else None,
        "closedByLabel": "You" if closed and event["closed_by"] == viewer.actor_id else None,
        "dispositionReason": event["disposition_reason"] if closed else None,
        "canNoChange": author or (current and viewer.is_admin),
        "canMarkRevised": author,
        "canRevise": author,
        "history": [
            _fields(row, "note_id from_status to_status recorded_at")
            for row in history
            if access(row["note_id"])
        ],
    }


def _read(ctx: QueueContext, viewer: Viewer, note: int | None, overlay: _Overlay) -> list[_Wire]:
    overlay = overlay or {}
    access = cache(partial(_can_read, ctx, viewer))
    if note is not None and not access(note):
        raise Refused(404, "not_found")
    if not monitoring_schema.has_monitoring_tables(ctx.iq):
        return []
    root = lineage.lineage_root(ctx.iq, note) if note is not None else None
    sql = """SELECT * FROM review_events WHERE (? IS NULL OR lineage_root_id = ?)
             ORDER BY opened_at DESC, event_id"""
    tip_for = cache(partial(lineage.effective_delivered_edition, ctx.iq, ctx.host))
    selected = []
    allowed = ctx.allowed_event_ids
    for row in ctx.iq.execute(sql, (root, root)):
        if allowed is not None and row["event_id"] not in allowed:
            continue
        event = {**dict(row), **overlay.get(row["event_id"], ({}, ()))[0]}
        if event["status"] == "open":
            tip = tip_for(event["lineage_root_id"])
            listed = tip and event["current_note_id"] == tip.note_id and note in (None, tip.note_id)
        else:
            listed = note is not None
        if listed and _event_visible(event, access):
            selected.append(event)
    signal = _signal_access(ctx, selected) or set()
    return [
        _project(ctx, viewer, event, access, overlay.get(event["event_id"], ({}, ()))[1])
        for event in selected
        if event["event_id"] in signal or _doc_access(ctx, viewer.actor_id, event)
    ]


def list_note_reviews(
    ctx: QueueContext, note_id: int, viewer: Viewer, *, projected_overlay: _Overlay = None
) -> _Wire:
    with read_transaction(ctx.iq):
        items = _read(ctx, viewer, note_id, projected_overlay)
    opened = [item for item in items if item["status"] == "open"]
    result = {"noteId": note_id, "openCount": len(opened), "openItems": opened}
    result["historyItems"] = [item for item in items if item["status"] != "open"]
    result |= {"feedsAllowlistEmpty": not LIVE_FEEDS, "manualFallback": _FALLBACK}
    return result | {"reviewStateToken": _digest(result)[:16]} if items else result


def list_review_queue(
    ctx: QueueContext,
    viewer: Viewer,
    *,
    limit: int = 50,
    offset: int = 0,
    projected_overlay: _Overlay = None,
) -> _Wire:
    with read_transaction(ctx.iq):
        items = _read(ctx, viewer, None, projected_overlay)
    count = len(items)
    result = {"items": items[offset : offset + limit], "openCount": count, "total": count}
    return result | {"feedsAllowlistEmpty": not LIVE_FEEDS}


def _guard(ctx: QueueContext, viewer: Viewer, event: _Fields, data: DispositionInput) -> None:
    try:
        tip = lineage.effective_delivered_edition(ctx.iq, ctx.host, event["lineage_root_id"])
        if tip is None or tip.note_id != data.note_id or tip.note_id != event["current_note_id"]:
            raise Refused(409, "revision_conflict")
        author = tip.owner_id == viewer.actor_id
        if data.disposition == "no_change":
            if not (author or viewer.is_admin):
                raise Refused(403, "forbidden")
            return
        if not author:
            raise Refused(403, "author_confirmation_required")
        saved = _evidence(event)
        bound_claim_id: str | None = saved.get("bound_claim_id")
        successor_id: int = data.successor_note_id or 0
        actor_id: int = viewer.actor_id
        check = lineage.RevisionCheck(
            origin_note_id=event["origin_note_id"],
            event_trigger=event["trigger_kind"],
            issuer_id=event["issuer_id"],
            instrument_id=event["instrument_id"],
            executed_doc_id=saved.get("executed_doc_id"),
            preliminary_doc_id=saved.get("preliminary_doc_id"),
            bound_claim_id=bound_claim_id,
            successor_id=successor_id,
            actor_id=actor_id,
        )
        ok, reason = lineage.is_eligible_revised_successor(ctx.iq, ctx.host, check)
        if not ok:
            status = 403 if reason == "author_confirmation_required" else 422
            raise Refused(status, reason or "invalid_successor")
    except lineage.MonitoringStorageUnavailable as error:
        raise Refused(503, "storage_unavailable") from error


def _close(ctx: QueueContext, event: _Fields, data: DispositionInput, op: _Op, at: str) -> _Wire:
    if event["status"] != "open":
        raise Refused(409, "already_resolved")
    if event["event_rev"] != data.expected_event_rev:
        raise Refused(409, "revision_conflict")
    note = data.successor_note_id if data.disposition == "revised" else data.note_id
    rev = event["event_rev"] + 1
    sql = """UPDATE review_events SET status = ?, event_rev = ?, closed_at = ?, closed_by = ?,
             disposition_note_id = ?, disposition_reason = ?, updated_at = ?
             WHERE event_id = ? RETURNING *"""
    args = (data.disposition, rev, at, op[1], note, data.reason, at, data.event_id)
    updated = dict(ctx.iq.execute(sql, args).fetchone())
    sql = "INSERT INTO review_disposition_ops VALUES (?, ?, ?, ?, ?, ?, ?)"
    ctx.iq.execute(sql, (*op, data.disposition, rev, at))
    seq = _host_seq(ctx.host, event["lineage_root_id"])
    detail = {"prev_rev": rev - 1, "new_rev": rev, "host_seq": seq}
    sql = """INSERT INTO review_event_history (event_id, from_status, to_status, note_id, actor_id,
             detail_json, recorded_at) VALUES (?, 'open', ?, ?, ?, ?, ?)"""
    ctx.iq.execute(sql, (data.event_id, data.disposition, note, op[1], canonical_json(detail), at))
    return updated


def record_disposition(ctx: QueueContext, viewer: Viewer, data: DispositionInput) -> _Wire:
    iq, host = ctx.iq, ctx.host
    access = partial(_can_read, ctx, viewer)
    with write_transaction(iq):
        if not lineage.monitoring_writes_enabled(host):
            raise Refused(503, "monitoring_writes_disabled")
        if not access(data.note_id):
            raise Refused(404, "not_found")
        sql = "SELECT * FROM review_events WHERE event_id = ? AND lineage_root_id = ?"
        root = lineage.lineage_root(iq, data.note_id)
        key = (data.event_id, root)
        if (row := iq.execute(sql, key).fetchone()) is None or not _event_visible(row, access):
            raise Refused(404, "not_found")
        if data.disposition not in ("no_change", "revised") or not data.operation_id.strip():
            raise Refused(400, "invalid_request")
        data = replace(data, reason=(data.reason or "").strip() or None)
        if data.disposition == "no_change" and data.reason is None:
            raise Refused(422, "reason_required")
        now = ctx.now()
        if ctx.chronology_sync is not None and not ctx.chronology_sync(iq, host, root, now):
            raise Refused(409, "lineage_reconciliation_required")
        if (row := iq.execute(sql, key).fetchone()) is None or not _event_visible(row, access):
            raise Refused(404, "not_found")
        event = dict(row)
        signal = _signal_access(ctx, [event])
        if signal is None:
            raise Refused(503, "signal_unavailable")
        if data.event_id not in signal and not _doc_access(ctx, viewer.actor_id, event):
            raise Refused(404, "not_found")
        digest = _digest((data.note_id, data.disposition, data.reason, data.successor_note_id))
        op = (data.event_id, viewer.actor_id, data.operation_id, digest)
        replay_sql = """SELECT payload_digest FROM review_disposition_ops
                        WHERE event_id = ? AND actor_id = ? AND operation_id = ?"""
        replay = iq.execute(replay_sql, op[:3]).fetchone()
        if replay is None:
            _guard(ctx, viewer, event, data)
            event = _close(ctx, event, data, op, utc_text(now))
        elif replay[0] != digest:
            raise Refused(409, "operation_conflict")
        return {"replayed": replay is not None, "event": _project(ctx, viewer, event, access, ())}
