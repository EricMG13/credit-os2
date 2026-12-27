"""Assemble bound drafts and retain IQ answers in one IQ transaction."""

import hashlib
import json
import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal, NamedTuple, TypedDict, cast

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import (
    chat,
    event_serializer,
    holds,
    inputs,
    notes,
    store,
    thesis,
    workbench_schema,
)
from deploy_workflow.storage_core.external_authority import (
    Authority,
    issuer_grant_key,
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
    text: str = ""
    mnpi_label: MnpiLabel = "private"


@dataclass(frozen=True)
class KeepAnswer:
    source_session_id: str
    source_message_id: int
    note_id: int | None = None
    expected_rev: int | None = None
    body: str | None = None
    title: str = "Research note"
    issuer_id: str | None = None
    mnpi_label: MnpiLabel = "private"


@dataclass(frozen=True)
class AccessPolicy:
    """Optional host checks can further narrow issuer access and the note audience."""

    admitted_runs: Callable[[], tuple[inputs.RunRef, ...]] | None = None
    authority_outside: tuple[Path, ...] = ()
    target_readers_can_read: Callable[[int, frozenset[str], Authority], bool] | None = None


_DEFAULT_POLICY = AccessPolicy()
_LOG = logging.getLogger(__name__)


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


class _Draft(NamedTuple):
    title: str
    text: str
    issuers: tuple[str, ...]
    label: MnpiLabel


class _Source(NamedTuple):
    body: str
    label: MnpiLabel
    pins: tuple[chat.Pin, ...]
    all_pins: tuple[chat.Pin, ...]


def read_binding(iq_db: sqlite3.Connection, note_id: int) -> str | None:
    """Read a binding, including on a store opened before v6."""
    if not workbench_schema.has_table(iq_db, "note_bindings"):
        return None
    row = iq_db.execute(
        "SELECT session_id FROM note_bindings WHERE note_id=?", (note_id,)
    ).fetchone()
    return str(row[0]) if row is not None else None


def read_entries(
    iq_db: sqlite3.Connection, note_id: int, *, retained_text: str | None = None
) -> list[dict[str, object]]:
    """Read kept passages in append order, optionally limited to the edition text."""
    cursor = iq_db.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(
        "SELECT id, author_id, source_session_id, source_message_id, source_label, "
        "verification_state, body, created_at FROM note_entries WHERE note_id=? ORDER BY id",
        (note_id,),
    )
    return [dict(row) for row in rows if retained_text is None or row["body"] in retained_text]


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


def _draft_issuer(issuer_id: str | None) -> str | None:
    if issuer_id is None:
        return None
    _valid_text(issuer_id, field="title")
    issuer = entitlements.canonical_issuer_id(issuer_id)
    if issuer is None:
        raise InvalidRequest
    return issuer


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


def _create_draft(db: sqlite3.Connection, op: Operation, draft: _Draft) -> int:
    stamp = utc_text(op.now)
    topics = []
    for issuer in draft.issuers:
        key = "id:" + issuer
        topic = store._topic_for(db, key, "issuer") or store._make_topic(db, key)
        topics.append(topic.id)
    topic_ids = tuple(topics)
    row = db.execute(
        "INSERT INTO ideas (owner_id, title, topic_ids, state, rev, created_at, updated_at) "
        "VALUES (?, ?, ?, 'draft', 1, ?, ?) RETURNING id",
        (op.actor_id, draft.title, json.dumps(topic_ids), stamp, stamp),
    ).fetchone()
    idea = thesis.Idea(row[0], op.actor_id, draft.title, topic_ids, "draft", 1, stamp, stamp)
    db.execute(
        "INSERT INTO research_notes (idea_id, note_kind, owner_id, status, mnpi_label, "
        "created_at, updated_at) VALUES (?, 'note', ?, 'draft', ?, ?, ?)",
        (idea.id, op.actor_id, draft.label, stamp, stamp),
    )
    _append_version(db, idea, draft.text, draft.issuers)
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


def start_bound_note(
    iq_db: sqlite3.Connection, op: Operation, request: BoundNote
) -> tuple[bool, Receipt]:
    """Create or bind a Luna conversation and return the durable draft receipt."""
    _valid_text(request.title, field="title")
    if request.text:
        _valid_text(request.text, field="text")
    issuer = _draft_issuer(request.issuer_id)
    fields: dict[str, object] = {
        "title": request.title,
        "issuer_id": issuer,
        "session_id": request.session_id,
    }
    if request.text:
        fields["text"] = request.text
    if request.mnpi_label != "private":
        fields["mnpi_label"] = request.mnpi_label
    digest = _digest("start_bound", fields)
    with write_transaction(iq_db):
        if (receipt := _replay(iq_db, op, digest)) is not None:
            return True, receipt
        if request.session_id is None:
            session = chat.new_session(
                iq_db,
                op.actor_id,
                holds.DEFAULT_MODEL,
                context_bytes=request.context_bytes,
                label=request.mnpi_label,
                now=op.now,
            )
        else:
            session = _owned_session(iq_db, request.session_id, op.actor_id)
            if session.model != holds.DEFAULT_MODEL or session.state != "open":
                raise InvalidRequest
        if session.label == "private" and request.mnpi_label == "public":
            raise AudienceRestriction
        draft = _Draft(request.title, request.text, (issuer,) if issuer else (), request.mnpi_label)
        note_id = _create_draft(iq_db, op, draft)
        _bind(iq_db, op, note_id, session.id)
        if draft.label == "private":
            chat.raise_label(iq_db, session.id, now=op.now)
        edition = _edition(iq_db, note_id, op.actor_id)
        return False, _record(iq_db, op, "start_bound", digest, edition)


def _private_issuers(
    host_db: sqlite3.Connection,
    op: Operation,
    pins: tuple[chat.Pin, ...],
    policy: AccessPolicy,
    *,
    note_id: int | None = None,
) -> frozenset[str]:
    if not pins:
        return frozenset()
    admitted = None
    if policy.admitted_runs is not None and any(pin.run and pin.digest for pin in pins):
        admitted = {
            (key, run.folder, run.digest)
            for key, group in inputs.issuers(policy.admitted_runs()).items()
            for run in group.runs
        }
    clock = None if policy.authority_outside else lambda: op.now
    authority = read_authority(clock=clock, outside=policy.authority_outside)
    revoked = authority.revoked_issuers(op.actor_id)
    issuers: set[str] = set()
    for pin in pins:
        issuer = entitlements.canonical_issuer_id(pin.key)
        if (
            issuer is None
            or issuer_grant_key(pin.key) in revoked
            or entitlements.get_entitlement_for_issuer(host_db, issuer, op.actor_id) is None
        ):
            raise NotFound
        if (
            pin.run
            and pin.digest
            and admitted is not None
            and (f"id:{issuer}", pin.run, pin.digest) not in admitted
        ):
            raise NotFound
        issuers.add(issuer)
    scope = frozenset(issuers)
    readers = policy.target_readers_can_read
    if note_id is not None and readers is not None and not readers(note_id, scope, authority):
        raise AudienceRestriction
    return scope


def _answer_row(db: sqlite3.Connection, sid: str, mid: int) -> sqlite3.Row:
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    row: sqlite3.Row | None = cursor.execute(
        "SELECT body, seq FROM messages WHERE id=? AND session_id=? AND role='assistant' "
        "AND kind='turn' AND state='complete'",
        (mid, sid),
    ).fetchone()
    if row is None:
        raise NotFound
    return row


def _context_pins(db: sqlite3.Connection, sid: str, mid: int, seq: int) -> tuple[chat.Pin, ...]:
    # A fork inherits up to its exclusive SDK event. A continuation carries
    # parent context only when it has an opening summary.
    rows = db.execute(
        """WITH RECURSIVE context(sid, max_seq, before_at, before_mid) AS (
            SELECT ?, ?, NULL, NULL
            UNION
            SELECT s.source_id, (
                SELECT MIN(m.seq) - 1 FROM fork_message_events e
                JOIN messages m ON m.id=e.message_id
                WHERE e.sdk_event_id=f.boundary_event_id AND m.session_id=s.source_id
            ), s.created_at, o.id
            FROM context c JOIN sessions s ON s.id=c.sid
            LEFT JOIN forks f ON f.target_session_id=s.id
            LEFT JOIN messages o ON o.session_id=s.id AND o.kind='opening'
            WHERE s.source_id IS NOT NULL AND (f.state='ready' OR o.id IS NOT NULL)
        )
        SELECT m.pins FROM messages m JOIN context c ON m.session_id=c.sid
        WHERE m.id<=? AND m.pins<>'[]' AND (c.max_seq IS NULL OR m.seq<=c.max_seq)
          AND (c.before_at IS NULL OR m.created_at<=c.before_at)
          AND (c.before_mid IS NULL OR m.id<c.before_mid)""",
        (sid, seq, mid),
    )
    return tuple(
        chat.Pin(**({"run": "", "digest": ""} | pin)) for row in rows for pin in json.loads(row[0])
    )


def _message_chain_issuers(db: sqlite3.Connection, sid: str, mid: int) -> set[str]:
    if not workbench_schema.has_table(db, "iq_chain_steps"):
        return set()
    rows = list(
        db.execute(
            """SELECT s.chain_id, s.topic_key FROM iq_chain_steps s
               JOIN iq_chains c ON c.id = s.chain_id
               WHERE c.session_id = ? AND s.message_id = ?""",
            (sid, mid),
        )
    )
    if workbench_schema.has_workbench_tables(db):
        rows.extend(
            db.execute(
                """SELECT s.chain_id, s.topic_key FROM turn_inputs t
                   JOIN messages m ON m.id = t.message_id
                   JOIN iq_chain_steps s ON t.chain_step_ref = s.chain_id || ':' || s.idx
                   JOIN iq_chains c ON c.id = s.chain_id AND c.session_id = m.session_id
                   WHERE c.session_id = ? AND t.message_id = ?""",
                (sid, mid),
            )
        )
    keys: set[str] = set()
    for chain_id, topic in rows:
        if topic and (topic[:3].casefold() == "id:" or topic[:5].casefold() == "name:"):
            keys.add(topic)
        bound = event_serializer.chain_binding_issuers(db, chain_id)
        if bound is None:
            raise NotFound("source answer not found")
        keys.update(bound)
    return keys


def _typed_pin_issuers(raw_pins: str) -> set[str]:
    try:
        pins = json.loads(raw_pins)
    except (ValueError, TypeError, RecursionError):
        raise NotFound("source answer not found") from None
    if not isinstance(pins, list):
        raise NotFound("source answer not found")
    keys: set[str] = set()
    for pin in pins:
        if not isinstance(pin, dict):
            raise NotFound("source answer not found")
        if "issuerKey" not in pin:
            continue
        key = pin["issuerKey"]
        if not isinstance(key, str):
            raise NotFound("source answer not found")
        keys.add(key)
    return keys


def _message_result_issuers(db: sqlite3.Connection, mid: int) -> set[str]:
    if not workbench_schema.has_table(db, "typed_results"):
        return set()
    keys: set[str] = set()
    for (raw_pins,) in db.execute(
        "SELECT source_pins_json FROM typed_results WHERE message_id = ?", (mid,)
    ):
        keys.update(_typed_pin_issuers(raw_pins))
    return keys


def _name_alias_keys(policy: AccessPolicy, names: set[str]) -> set[str]:
    if policy.admitted_runs is None:
        raise NotFound("source answer not found")
    try:
        runs: tuple[inputs.RunRef, ...] | None = policy.admitted_runs()
    except (OSError, sqlite3.Error, ValueError) as error:
        _LOG.warning("IQ note admitted runs unavailable (%s).", type(error).__name__)
        raise NotFound("source answer not found") from None
    if runs is None:
        raise NotFound("source answer not found")
    aliases: set[str] = set()
    for key, group in inputs.issuers(runs).items():
        if key[:3].casefold() != "id:":
            continue
        for run in group.runs:
            if run.name and run.name.casefold() in names:
                aliases.add(issuer_grant_key(key))
    return aliases


def _assert_source_not_withheld(
    iq_db: sqlite3.Connection,
    op: Operation,
    source_row: tuple[str, int, tuple[chat.Pin, ...]],
    policy: AccessPolicy,
) -> None:
    sid, mid, pins = source_row
    issuers = {pin.key for pin in pins}
    issuers.update(_message_chain_issuers(iq_db, sid, mid))
    issuers.update(_message_result_issuers(iq_db, mid))
    if not issuers:
        return
    clock = None if policy.authority_outside else lambda: op.now
    authority = read_authority(clock=clock, outside=policy.authority_outside)
    revoked = authority.revoked_issuers(op.actor_id)
    if any(issuer_grant_key(issuer) in revoked for issuer in issuers):
        raise NotFound("source answer not found")
    name_keys = {issuer[5:].casefold() for issuer in issuers if issuer[:5].casefold() == "name:"}
    if name_keys and revoked and (_name_alias_keys(policy, name_keys) & revoked):
        raise NotFound("source answer not found")


def _source(db: sqlite3.Connection, op: Operation, request: KeepAnswer) -> _Source:
    sid, mid = request.source_session_id, request.source_message_id
    session = _owned_session(db, sid, op.actor_id)
    row = _answer_row(db, sid, mid)
    all_pins = _context_pins(db, sid, mid, row["seq"])
    pins = tuple(pin for pin in all_pins if pin.label != "public")
    label: MnpiLabel = "private" if session.label == "private" or pins else "public"
    return _Source(str(row["body"]), label, pins, all_pins)


def _passage(answer: str, requested: str | None) -> str:
    body = answer if requested is None else requested
    _valid_text(body, field="text")
    if body not in answer:
        raise InvalidRequest
    return body


def _receipt_sources(
    db: sqlite3.Connection, op: Operation, receipt: Receipt
) -> list[tuple[str, int, tuple[chat.Pin, ...]]]:
    entries = cast(list[dict[str, object]], receipt["note"]["entries"])
    sources = {
        (cast(str, entry["source_session_id"]), cast(int, entry["source_message_id"]))
        for entry in entries
    }
    result: list[tuple[str, int, tuple[chat.Pin, ...]]] = []
    for sid, mid in sources:
        _owned_session(db, sid, op.actor_id)
        result.append((sid, mid, _context_pins(db, sid, mid, _answer_row(db, sid, mid)["seq"])))
    return result


def _verify_replay(
    iq_db: sqlite3.Connection,
    op: Operation,
    receipt: Receipt,
    policy: AccessPolicy,
) -> tuple[chat.Pin, ...]:
    sources = _receipt_sources(iq_db, op, receipt)
    pins: list[chat.Pin] = []
    for source_row in sources:
        _assert_source_not_withheld(iq_db, op, source_row, policy)
        pins.extend(pin for pin in source_row[2] if pin.label != "public")
    return tuple(pins)


def _check_append_scope(
    db: sqlite3.Connection,
    edition: _Edition,
    source_session: str,
    issuers: frozenset[str],
) -> None:
    scope = {entitlements.canonical_issuer_id(key) for key in edition.issuers}
    if (
        edition.note.mnpi_label == "public"
        or not issuers <= scope
        or (not issuers and (scope or read_binding(db, edition.idea.id) != source_session))
    ):
        raise AudienceRestriction


def _require_draft(edition: _Edition, expected_rev: int | None) -> None:
    if (
        expected_rev != edition.idea.rev
        or edition.note.status != "draft"
        or edition.idea.state != "draft"
    ):
        raise RevisionConflict(edition.idea.rev, edition.text)


def _append(db: sqlite3.Connection, op: Operation, edition: _Edition, body: str) -> None:
    text = edition.text + "\n\n" + body if edition.text else body
    _valid_text(text, field="text")
    updated = thesis._update(db, edition.idea, op.now)
    _append_version(db, updated, text, edition.issuers)
    db.execute(
        "UPDATE research_notes SET updated_at=? WHERE idea_id=?", (updated.updated_at, updated.id)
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
    digest = _keep_digest(kind, request)
    # Acquire locks IQ then host. Take the host lock after inserting the receipt
    # and retain it until the IQ commit has made the draft and receipt durable.
    with ExitStack() as locks, write_transaction(iq_db):
        if (receipt := _replay(iq_db, op, digest)) is not None:
            if pins := _verify_replay(iq_db, op, receipt, policy):
                locks.enter_context(write_transaction(host_db))
                _private_issuers(host_db, op, pins, policy)
            return True, receipt
        source = _source(iq_db, op, request)
        _assert_source_not_withheld(
            iq_db,
            op,
            (request.source_session_id, request.source_message_id, source.all_pins),
            policy,
        )
        issuers = _private_issuers(host_db, op, source.pins, policy)
        source = source._replace(body=_passage(source.body, request.body))
        if request.note_id is None:
            note_id = _keep_new(iq_db, op, request, source, issuers)
        else:
            note_id = request.note_id
            target = _edition(iq_db, note_id, op.actor_id)
            _require_draft(target, request.expected_rev)
            if source.label == "private":
                _check_append_scope(iq_db, target, request.source_session_id, issuers)
            _append(iq_db, op, target, source.body)
        edition = _edition(iq_db, note_id, op.actor_id)
        _record_entry(iq_db, op, request, edition, source)
        receipt = _record(iq_db, op, kind, digest, edition)
        if source.pins:
            locks.enter_context(write_transaction(host_db))
            _private_issuers(host_db, op, source.pins, policy, note_id=note_id)
        return False, receipt


def _keep_digest(kind: Kind, request: KeepAnswer) -> str:
    fields = asdict(request)
    # Keep the request identity of receipts created before these options existed.
    for key, default in (
        ("title", "Research note"),
        ("issuer_id", None),
        ("mnpi_label", "private"),
    ):
        if fields[key] == default:
            del fields[key]
    return _digest(kind, fields)


def _keep_new(
    db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    source: _Source,
    issuers: frozenset[str],
) -> int:
    _valid_text(request.title, field="title")
    issuer = _draft_issuer(request.issuer_id)
    if source.label == "private" and (request.mnpi_label == "public" or (issuer and not issuers)):
        raise AudienceRestriction
    scope = tuple(sorted(issuers | {issuer})) if issuer else tuple(sorted(issuers))
    return _create_draft(db, op, _Draft(request.title, source.body, scope, request.mnpi_label))


def _record_entry(
    db: sqlite3.Connection, op: Operation, request: KeepAnswer, edition: _Edition, source: _Source
) -> None:
    origin = (request.source_session_id, request.source_message_id, source.label)
    db.execute(
        "INSERT INTO note_entries (note_id, version_id, author_id, source_session_id, "
        "source_message_id, source_label, verification_state, body, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'unchecked', ?, ?)",
        (edition.idea.id, edition.version_id, op.actor_id, *origin, source.body, utc_text(op.now)),
    )
