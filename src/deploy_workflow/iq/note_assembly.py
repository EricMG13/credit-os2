"""Assemble bound drafts and retain IQ answers in one IQ transaction."""

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Literal, NamedTuple, TypedDict, cast

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import chat, holds, notes, store, thesis, workbench_schema
from deploy_workflow.storage_core.external_authority import (
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.publications import MnpiLabel, ResearchNoteDto

type Kind = Literal["start_bound", "keep_new", "keep_append"]


class OperationConflict(ValueError):
    """The actor already used the operation ID for a different request."""


class RevisionConflict(ValueError):
    """The draft no longer accepts changes at the requested revision."""

    def __init__(self, current_rev: int, current_text: str) -> None:
        self.current_rev = current_rev
        self.current_text = current_text
        super().__init__("Research Note revision conflict.")


class AudienceRestriction(ValueError):
    """The answer is private to a narrower audience than the destination."""


class NotFound(LookupError):
    """The requested note, answer, or conversation is unavailable to the actor."""


class InvalidRequest(ValueError):
    """The request cannot be used to assemble a note."""


@dataclass(frozen=True)
class Operation:
    actor_id: int
    operation_id: str
    now: datetime

    def __post_init__(self) -> None:
        if not thesis._positive_id(self.actor_id) or not re.fullmatch(
            r"[A-Za-z0-9._:-]{1,120}", self.operation_id
        ):
            raise InvalidRequest


@dataclass(frozen=True)
class BoundNote:
    context_bytes: int
    title: str = "Untitled note"
    issuer_id: str | None = None
    session_id: str | None = None


@dataclass(frozen=True)
class KeepAnswer:
    source_session_id: str
    source_message_id: int
    note_id: int | None = None
    expected_rev: int | None = None
    body: str | None = None


@dataclass(frozen=True)
class AccessPolicy:
    """Optional host checks can further narrow issuer access and the note audience."""

    check_access: Callable[[int, str], bool] | None = None
    target_readers_can_read: Callable[[int, frozenset[str]], bool] | None = None


_DEFAULT_POLICY = AccessPolicy()


class Receipt(TypedDict):
    operation_id: str
    replayed: bool
    note: dict[str, object]


class _Edition(NamedTuple):
    note: ResearchNoteDto
    idea: thesis.Idea
    version_id: int
    text: str
    issuers: tuple[str, ...]


def read_binding(iq_db: sqlite3.Connection, note_id: int) -> str | None:
    """Read a binding, including on a store opened before v6."""
    if not workbench_schema.has_table(iq_db, "note_bindings"):
        return None
    row = iq_db.execute(
        "SELECT session_id FROM note_bindings WHERE note_id=?", (note_id,)
    ).fetchone()
    return str(row[0]) if row is not None else None


def read_entries(iq_db: sqlite3.Connection, note_id: int) -> list[dict[str, object]]:
    """Read kept passages in append order across thesis versions."""
    cursor = iq_db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(
        "SELECT id, author_id, source_session_id, source_message_id, source_label, "
        "verification_state, body, created_at FROM note_entries WHERE note_id=? ORDER BY id",
        (note_id,),
    )
    return [dict(row) for row in rows]


def _edition(db: sqlite3.Connection, note_id: int, actor_id: int) -> _Edition:
    try:
        note = notes._owned_note(db, note_id, actor_id)
    except (LookupError, thesis.Forbidden):
        raise NotFound from None
    row = db.execute(
        "SELECT id, text, issuers FROM thesis_versions WHERE idea_id=? ORDER BY n DESC LIMIT 1",
        (note_id,),
    ).fetchone()
    if row is None:
        raise NotFound
    issuers = json.loads(row[2])
    if not isinstance(issuers, list) or any(not isinstance(key, str) or not key for key in issuers):
        raise InvalidRequest
    return _Edition(note, thesis.idea(db, note_id), row[0], row[1], tuple(issuers))


def _note_dto(db: sqlite3.Connection, edition: _Edition) -> dict[str, object]:
    note, idea, issuers = edition.note, edition.idea, edition.issuers
    key = note.snapshot_revision_id
    snapshot_id = int(key) if key and re.fullmatch(r"[1-9][0-9]{0,15}", key) else 0
    return {
        "id": idea.id,
        "issuer_id": issuers[0].removeprefix("id:") if len(issuers) == 1 else None,
        "author_id": note.owner_id,
        "session_id": read_binding(db, idea.id),
        "rev": idea.rev,
        "status": note.status,
        "title": idea.title,
        "text": edition.text,
        "mnpi_label": note.mnpi_label,
        "supersedes_id": note.supersedes_id,
        "snapshot_revision_id": snapshot_id if 0 < snapshot_id < 2**53 else None,
        "snapshot_html_sha256": note.snapshot_html_sha256,
        "entries": read_entries(db, idea.id),
    }


def _digest(kind: Kind, fields: dict[str, object]) -> str:
    encoded = json.dumps({"kind": kind, **fields}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _replay(db: sqlite3.Connection, op: Operation, digest: str) -> Receipt | None:
    row = db.execute(
        "SELECT request_digest, response_json FROM note_operations "
        "WHERE actor_id=? AND operation_id=?",
        (op.actor_id, op.operation_id),
    ).fetchone()
    if row is None:
        return None
    if row[0] != digest:
        raise OperationConflict
    receipt = cast(Receipt, json.loads(row[1]))
    receipt["replayed"] = True
    return receipt


def _record(
    db: sqlite3.Connection, op: Operation, kind: Kind, digest: str, edition: _Edition
) -> Receipt:
    note = _note_dto(db, edition)
    receipt: Receipt = {"operation_id": op.operation_id, "replayed": False, "note": note}
    identity = (op.actor_id, op.operation_id, kind, digest, edition.idea.id)
    result = (note["session_id"], edition.idea.rev, json.dumps(receipt), utc_text(op.now))
    db.execute(
        "INSERT INTO note_operations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (*identity, *result),
    )
    return receipt


def _valid_text(text: str, *, field: Literal["title", "text"]) -> None:
    try:
        thesis._check_text(
            text, field, 200 if field == "title" else 20_000, allow_line_feed=field == "text"
        )
    except thesis.InvalidValue:
        raise InvalidRequest from None


def _append_version(
    db: sqlite3.Connection, idea: thesis.Idea, text: str, issuers: tuple[str, ...]
) -> None:
    row = db.execute(
        "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at) "
        "SELECT ?, COALESCE(MAX(n), 0) + 1, ?, ?, ? FROM thesis_versions WHERE idea_id=? "
        "RETURNING id",
        (idea.id, text, json.dumps(issuers), idea.updated_at, idea.id),
    ).fetchone()
    db.execute(
        "INSERT INTO thesis_version_topics (version_id, topic_ids) VALUES (?, ?)",
        (row[0], json.dumps(idea.topic_ids)),
    )


def _create_draft(
    db: sqlite3.Connection, op: Operation, title: str, text: str, issuers: tuple[str, ...]
) -> int:
    stamp = utc_text(op.now)
    topics = []
    for issuer in issuers:
        key = "id:" + issuer
        topic = store._topic_for(db, key, "issuer") or store._make_topic(db, key)
        topics.append(topic.id)
    topic_ids = tuple(topics)
    row = db.execute(
        "INSERT INTO ideas (owner_id, title, topic_ids, state, rev, created_at, updated_at) "
        "VALUES (?, ?, ?, 'draft', 1, ?, ?) RETURNING id",
        (op.actor_id, title, json.dumps(topic_ids), stamp, stamp),
    ).fetchone()
    idea = thesis.Idea(row[0], op.actor_id, title, topic_ids, "draft", 1, stamp, stamp)
    db.execute(
        "INSERT INTO research_notes (idea_id, note_kind, owner_id, status, mnpi_label, "
        "created_at, updated_at) VALUES (?, 'note', ?, 'draft', 'private', ?, ?)",
        (idea.id, op.actor_id, stamp, stamp),
    )
    _append_version(db, idea, text, issuers)
    return idea.id


def _owned_session(db: sqlite3.Connection, sid: str, actor_id: int) -> chat.Session:
    if not re.fullmatch(r"[0-9a-f]{32}", sid):
        raise InvalidRequest
    try:
        session = chat.session(db, sid)
    except chat.Missing:
        raise NotFound from None
    if session.owner_id != actor_id:
        raise NotFound
    return session


def _bind(db: sqlite3.Connection, op: Operation, note_id: int, sid: str) -> None:
    changed = db.execute(
        "UPDATE sessions SET idea_id=? WHERE id=? AND idea_id IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM note_bindings WHERE session_id=?)",
        (note_id, sid, sid),
    )
    if changed.rowcount != 1:
        raise InvalidRequest
    db.execute(
        "INSERT INTO note_bindings VALUES (?, ?, ?, ?)",
        (note_id, sid, op.actor_id, utc_text(op.now)),
    )
    chat.raise_label(db, sid, now=op.now)


def start_bound_note(
    iq_db: sqlite3.Connection, op: Operation, request: BoundNote
) -> tuple[bool, Receipt]:
    """Create or bind a Luna conversation and return the durable draft receipt."""
    _valid_text(request.title, field="title")
    issuer = None
    if request.issuer_id is not None:
        _valid_text(request.issuer_id, field="title")
        issuer = entitlements.canonical_issuer_id(request.issuer_id)
        if issuer is None:
            raise InvalidRequest
    digest = _digest(
        "start_bound",
        {"title": request.title, "issuer_id": issuer, "session_id": request.session_id},
    )
    with write_transaction(iq_db):
        if (receipt := _replay(iq_db, op, digest)) is not None:
            return True, receipt
        if request.session_id is None:
            session = chat.new_session(
                iq_db,
                op.actor_id,
                holds.DEFAULT_MODEL,
                context_bytes=request.context_bytes,
                label="private",
                now=op.now,
            )
        else:
            session = _owned_session(iq_db, request.session_id, op.actor_id)
            if session.model != holds.DEFAULT_MODEL or session.state != "open":
                raise InvalidRequest
        note_id = _create_draft(iq_db, op, request.title, "", (issuer,) if issuer else ())
        _bind(iq_db, op, note_id, session.id)
        edition = _edition(iq_db, note_id, op.actor_id)
        return False, _record(iq_db, op, "start_bound", digest, edition)


def _private_issuers(
    host_db: sqlite3.Connection, op: Operation, pins: tuple[chat.Pin, ...], policy: AccessPolicy
) -> frozenset[str]:
    keys = {pin.key for pin in pins if pin.label != "public"}
    if not keys:
        return frozenset()
    try:
        authority = read_authority(clock=lambda: op.now)
    except AuthorityUnavailableError:
        raise NotFound from None
    issuers: set[str] = set()
    for key in keys:
        issuer = entitlements.canonical_issuer_id(key)
        if (
            issuer is None
            or (op.actor_id, issuer) in authority.revoked_grants
            or entitlements.get_entitlement_for_issuer(host_db, issuer, op.actor_id) is None
            or (policy.check_access is not None and not policy.check_access(op.actor_id, issuer))
        ):
            raise NotFound
        issuers.add(issuer)
    return frozenset(issuers)


def _source(
    db: sqlite3.Connection,
    host_db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    policy: AccessPolicy,
) -> tuple[str, MnpiLabel, frozenset[str]]:
    session = _owned_session(db, request.source_session_id, op.actor_id)
    row = db.execute(
        "SELECT body FROM messages WHERE id=? AND session_id=? AND role='assistant' "
        "AND kind='turn' AND state='complete'",
        (request.source_message_id, session.id),
    ).fetchone()
    if row is None:
        raise NotFound
    issuers = _private_issuers(host_db, op, chat.ancestor_pins(db, session.id), policy)
    answer = str(row[0])
    body = answer if request.body is None else request.body
    _valid_text(body, field="text")
    if body not in answer:
        raise InvalidRequest
    label: MnpiLabel = "private" if session.label == "private" or issuers else "public"
    return body, label, issuers


def _append(
    db: sqlite3.Connection,
    op: Operation,
    edition: _Edition,
    source: tuple[str, MnpiLabel, frozenset[str]],
    policy: AccessPolicy,
) -> None:
    idea, note = edition.idea, edition.note
    body, label, issuers = source
    scope = {entitlements.canonical_issuer_id(key) for key in edition.issuers}
    readers = policy.target_readers_can_read
    if label == "private" and (
        note.mnpi_label == "public"
        or not issuers <= scope
        or (readers is not None and not readers(idea.id, issuers))
    ):
        raise AudienceRestriction
    text = edition.text + "\n\n" + body if edition.text else body
    _valid_text(text, field="text")
    updated = thesis._update(db, idea, op.now)
    _append_version(db, updated, text, edition.issuers)
    db.execute(
        "UPDATE research_notes SET updated_at=? WHERE idea_id=?", (updated.updated_at, idea.id)
    )


def keep_answer(
    iq_db: sqlite3.Connection,
    host_db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    *,
    policy: AccessPolicy = _DEFAULT_POLICY,
) -> tuple[bool, Receipt]:
    """Keep retained prose in a new or existing draft with its original provenance."""
    kind: Kind = "keep_new" if request.note_id is None else "keep_append"
    if not thesis._positive_id(request.source_message_id) or (
        (request.note_id is not None or request.expected_rev is not None)
        and not (thesis._positive_id(request.note_id) and thesis._positive_id(request.expected_rev))
    ):
        raise InvalidRequest
    digest = _digest(kind, asdict(request))
    with write_transaction(iq_db):
        if (receipt := _replay(iq_db, op, digest)) is not None:
            return True, receipt
        source = _source(iq_db, host_db, op, request, policy)
        body, label, issuers = source
        if request.note_id is None:
            note_id = _create_draft(iq_db, op, "Research note", body, tuple(sorted(issuers)))
        else:
            note_id = request.note_id
            target = _edition(iq_db, note_id, op.actor_id)
            if (
                request.expected_rev != target.idea.rev
                or target.note.status != "draft"
                or target.idea.state != "draft"
            ):
                raise RevisionConflict(target.idea.rev, target.text)
            _append(iq_db, op, target, source, policy)
        edition = _edition(iq_db, note_id, op.actor_id)
        origin = (request.source_session_id, request.source_message_id, label)
        iq_db.execute(
            "INSERT INTO note_entries (note_id, version_id, author_id, source_session_id, "
            "source_message_id, source_label, verification_state, body, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'unchecked', ?, ?)",
            (note_id, edition.version_id, op.actor_id, *origin, body, utc_text(op.now)),
        )
        return False, _record(iq_db, op, kind, digest, edition)
