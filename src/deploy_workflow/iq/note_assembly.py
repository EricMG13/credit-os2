"""Assemble bound drafts and retain IQ answers in one IQ transaction."""

import hashlib
import json
import logging
import os
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Container, Iterator, Mapping
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from functools import cached_property, partial
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypedDict, Unpack, cast

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import _UNPRINTABLE, utc_text, write_transaction
from deploy_workflow.iq import (
    chat,
    cohort_compare,
    event_serializer,
    holds,
    inputs,
    notes,
    store,
    theme_claims,
    thesis,
    typed_results,
    workbench_schema,
)
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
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


class ProvenanceMismatch(ValueError):
    """The previous thesis version has unreadable claims."""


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
    source_message_id: int | None = None
    note_id: int | None = None
    expected_rev: int | None = None
    body: str | None = None
    title: str = "Research note"
    issuer_id: str | None = None
    mnpi_label: MnpiLabel = "private"
    source_result_id: str | None = None
    source_result_version: int | None = None


@dataclass(frozen=True)
class ComparisonAccess:
    entitled: Container[str] | None
    admitted: frozenset[str]

    @cached_property
    def admitted_ids(self) -> set[str]:
        # The library keys are case-folded. Stored pins keep their original spelling.
        return {
            canon.casefold()
            for key in self.admitted
            if (canon := entitlements.canonical_issuer_id(key)) is not None
        }

    def view(self, db: sqlite3.Connection, sid: str) -> event_serializer.SessionEntitlementView:
        return event_serializer.session_entitlement_view(
            db,
            sid,
            entitled_issuers=self.entitled,
            admitted_issuers=self.admitted,
            include_results=False,
        )

    def project(
        self,
        db: sqlite3.Connection,
        row: sqlite3.Row,
        view: event_serializer.SessionEntitlementView,
    ) -> dict[str, Any]:
        rid, mid = row["id"], row["message_id"]
        withheld = rid in view.withheld_result_ids or (
            mid is not None and mid in view.withheld_assistant_ids
        )
        projected = typed_results.project_for_actor(
            db,
            rid,
            entitled_issuers=self.entitled,
            admitted_issuers=self.admitted,
            expected_session_id=row["session_id"],
            force_withheld=withheld,
        )
        if not projected.get("available"):
            return {}
        projected["reviewReason"] = row["review_reason"]
        if row["kind"] == "comparison":
            pins = projected["sourcePins"]
            if not self.entitled or not self.admitted:
                return {}
            if pins and not _pins_authorized(pins, self):
                return {}
            projected.update(_comparison_fields(projected["payload"], row["step_id"]))
        return projected


def _comparison_fields(payload: dict[str, Any], step_id: str | None) -> dict[str, Any]:
    matrix: dict[str, Any] | None = None
    if payload.get("state") == "pending":
        variant = "pending"
    elif step_id == cohort_compare.JOINT_STEP and "parentResults" in payload:
        variant = "joint"
        nested = payload.get("comparison")
        if nested is not None:
            matrix = {**nested, "cohortMembers": payload["cohortMembers"]}
        payload = {**payload, "comparison": matrix}
    elif step_id is None and "rows" in payload:
        variant, matrix = "direct", payload
    else:
        variant = "legacy"
    return {"variant": variant, "payload": payload, "comparison": payload, "matrix": matrix}


def is_completed_comparison(result: Mapping[str, Any]) -> bool:
    return result.get("variant") in ("direct", "joint")


@dataclass(frozen=True)
class AccessPolicy:
    """Optional host checks can further narrow issuer access and the note audience."""

    admitted_runs: Callable[[], tuple[inputs.RunRef, ...]] | None = None
    authority_outside: tuple[Path, ...] = ()
    target_readers_can_read: Callable[[int, frozenset[str], Authority], bool] | None = None
    comparison_access: Callable[[], ComparisonAccess] | None = None
    require_authority: bool = False


_DEFAULT_POLICY = AccessPolicy()
_LOG = logging.getLogger(__name__)
_BOUND_USES = ("retention", "display")
_KEEP_USES = (*_BOUND_USES, "quote")


class _LiveChecks(TypedDict, total=False):
    policy: AccessPolicy
    clock: Callable[[], datetime] | None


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
    result: dict[str, Any] | None = None
    all_pins: tuple[chat.Pin, ...] = ()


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
        "verification_state, body, created_at FROM note_entries "
        "WHERE note_id=? AND body != '' ORDER BY id",
        (note_id,),
    )
    entries = [dict(row) for row in rows if retained_text is None or row["body"] in retained_text]
    if not entries or not workbench_schema.has_note_entry_result_table(iq_db):
        return entries
    attachments = {
        row["entry_id"]: _entry_result(row)
        for row in cursor.execute(
            "SELECT r.* FROM note_entry_results r JOIN note_entries e ON e.id=r.entry_id "
            "WHERE e.note_id=? AND e.body != ''",
            (note_id,),
        )
    }
    retained_copies: dict[str, int] = {}
    retained = []
    for entry in entries:
        entry_id, body = entry["id"], entry["body"]
        if entry_id in attachments:
            if retained_text is not None:
                # Identical summaries retain one attachment per occurrence, in append order.
                if body not in retained_copies:
                    retained_copies[body] = retained_text.count(body)
                if retained_copies[body] == 0:
                    continue
                retained_copies[body] -= 1
            entry["typed_result"] = attachments[entry_id]
        retained.append(entry)
    return retained


def _entry_result(row: sqlite3.Row) -> dict[str, object]:
    binding = json.loads(row["claim_binding_json"])
    fields = _comparison_fields(json.loads(row["structured_json"]), binding["stepId"])
    return {
        "resultId": row["result_id"],
        "resultVersion": row["result_version"],
        "kind": row["kind"],
        "stepId": binding["stepId"],
        "variant": fields["variant"],
        "structured": fields["payload"],
        "sourcePins": json.loads(row["source_pins_json"]),
        "claimBinding": binding,
    }


def prune_unretained_entries(db: sqlite3.Connection, note_id: int, retained_text: str) -> None:
    """Drop attachments and clear passage bodies while preserving their entry IDs."""
    if not workbench_schema.has_table(db, "note_entries"):
        return
    retained = read_entries(db, note_id, retained_text=retained_text)
    params = (note_id, json.dumps([entry["id"] for entry in retained]))
    if workbench_schema.has_note_entry_result_table(db):
        db.execute(
            """DELETE FROM note_entry_results WHERE entry_id IN (
                   SELECT id FROM note_entries
                   WHERE note_id=? AND body != '' AND id NOT IN (SELECT value FROM json_each(?))
               )""",
            params,
        )
    db.execute(
        "UPDATE note_entries SET body='' "
        "WHERE note_id=? AND body != '' AND id NOT IN (SELECT value FROM json_each(?))",
        params,
    )


def copy_retained_entries(
    db: sqlite3.Connection, prior_id: int, prior_text: str, note_id: int, version_id: int
) -> None:
    """Carry retained passages and their immutable results into the new edition."""
    if not workbench_schema.has_table(db, "note_entries"):
        return
    for entry in read_entries(db, prior_id, retained_text=prior_text):
        (entry_id,) = db.execute(
            """INSERT INTO note_entries (
                   note_id, version_id, author_id, source_session_id, source_message_id,
                   source_label, verification_state, body, created_at
               ) SELECT ?, ?, author_id, source_session_id, source_message_id, source_label,
                        verification_state, body, created_at
                 FROM note_entries WHERE id=? AND body != '' RETURNING id""",
            (note_id, version_id, entry["id"]),
        ).fetchone()
        if "typed_result" in entry:
            db.execute(
                """INSERT INTO note_entry_results
                   SELECT ?, result_id, result_version, kind, structured_json, source_pins_json,
                          claim_binding_json, created_at
                   FROM note_entry_results WHERE entry_id=?""",
                (entry_id, entry["id"]),
            )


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
) -> int:
    (version_id,) = db.execute(
        "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at) "
        "SELECT ?, COALESCE(MAX(n), 0) + 1, ?, ?, ? FROM thesis_versions WHERE idea_id=? "
        "RETURNING id",
        (idea.id, text, json.dumps(issuers), idea.updated_at, idea.id),
    ).fetchone()
    db.execute(
        "INSERT INTO thesis_version_topics (version_id, topic_ids) VALUES (?, ?)",
        (version_id, json.dumps(idea.topic_ids)),
    )
    return int(version_id)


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


def _connector_sources(
    stores: tuple[sqlite3.Connection, sqlite3.Connection | None],
    op: Operation,
    policy: AccessPolicy,
    links: tuple[str | None, int | None],
    uses: tuple[str, ...],
) -> tuple[int, ...]:
    from deploy_workflow.iq import connector_observations as observations
    from deploy_workflow.iq import doc_versions

    db, host = stores
    if host is None:
        return ()
    session, target = links
    linked = observations.resolve_session_pinned_note_ids(db, session) if session else ()
    outside = policy.authority_outside
    for note in dict.fromkeys(linked if target is None else (*linked, target)):
        doc_versions.connector_rights((db, host), note, op.actor_id, outside, op.now, *uses)
    return linked


def _connector_host_required(db: sqlite3.Connection) -> bool:
    meta = "SELECT 1 FROM meta WHERE key = 'connector_host_required' OR key GLOB ?"
    if (
        workbench_schema.has_table(db, "meta")
        and db.execute(meta, ("connector_pins_required:*",)).fetchone() is not None
    ):
        return True
    if not workbench_schema.has_table(db, "schema_meta"):
        return False
    # Connector-enabled chat creates this table. Authority alone also serves older stores.
    schema = "SELECT 1 FROM schema_meta WHERE key = 'connector_host_required'"
    return AUTHORITY_ENV in os.environ or db.execute(schema).fetchone() is not None


def _locked_operation(op: Operation, clock: Callable[[], datetime] | None) -> Operation:
    return replace(op, now=max(op.now, (clock or partial(datetime.now, UTC))()))


def _bound_session(db: sqlite3.Connection, op: Operation, request: BoundNote) -> chat.Session:
    if request.session_id is None:
        return chat.new_session(
            db,
            op.actor_id,
            holds.DEFAULT_MODEL,
            context_bytes=request.context_bytes,
            label=request.mnpi_label,
            now=op.now,
        )
    session = _owned_session(db, request.session_id, op.actor_id)
    if session.model != holds.DEFAULT_MODEL or session.state != "open":
        raise InvalidRequest
    return session


def start_bound_note(
    iq_db: sqlite3.Connection,
    op: Operation,
    request: BoundNote,
    *,
    host_db: sqlite3.Connection | None = None,
    **checks: Unpack[_LiveChecks],
) -> tuple[bool, Receipt]:
    """Create or bind a Luna conversation and return the durable draft receipt."""
    policy = checks.get("policy", _DEFAULT_POLICY)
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
    stores = iq_db, host_db
    with ExitStack() as host_lock, write_transaction(iq_db):
        if host_db is None and (policy is not _DEFAULT_POLICY or _connector_host_required(iq_db)):
            raise AudienceRestriction
        if host_db is not None:
            host_lock.enter_context(write_transaction(host_db))
            op = _locked_operation(op, checks.get("clock"))
        if (receipt := _replay(iq_db, op, digest)) is not None:
            links = request.session_id, cast(int, receipt["note"]["id"])
            _connector_sources(stores, op, policy, links, _BOUND_USES)
            return True, receipt
        session = _bound_session(iq_db, op, request)
        if session.label == "private" and request.mnpi_label == "public":
            raise AudienceRestriction
        sources = _connector_sources(stores, op, policy, (request.session_id, None), _BOUND_USES)
        draft = _Draft(request.title, request.text, (issuer,) if issuer else (), request.mnpi_label)
        note_id = _create_draft(iq_db, op, draft)
        _bind(iq_db, op, note_id, session.id)
        if draft.label == "private":
            chat.raise_label(iq_db, session.id, now=op.now)
        edition = _edition(iq_db, note_id, op.actor_id)
        if host_db is not None:
            iq_db.execute("INSERT OR IGNORE INTO meta VALUES ('connector_host_required', '1')")
            _copy_connector_pins((iq_db, host_db), note_id, sources)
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


def _keep_withheld_messages(
    db: sqlite3.Connection, sid: str, access: ComparisonAccess
) -> frozenset[int]:
    entitled = access.entitled
    hidden = event_serializer._withheld_notices(db, sid)
    hidden |= event_serializer._withheld_chain_messages(db, sid, (entitled, access.admitted))
    if entitled is not None:
        # Legacy message pins carry issuer keys without run or digest fields.
        hidden |= frozenset(
            mid
            for mid, raw in db.execute(
                "SELECT id, pins FROM messages WHERE session_id=? AND pins<>'[]'", (sid,)
            )
            if any(pin["key"] not in entitled for pin in json.loads(raw))
        )
    rows = typed_results.withheld_result_rows(
        db,
        sid,
        entitled_issuers=entitled,
        withheld_messages=hidden,
        admitted_issuers=access.admitted,
    )
    return hidden | frozenset(row["message_id"] for row in rows if row["message_id"] is not None)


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


def _prose_source(
    db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    policy: AccessPolicy,
    protected: bool,
) -> _Source:
    sid, mid = request.source_session_id, request.source_message_id
    if mid is None:
        raise InvalidRequest
    cohort_step = typed_results.is_cohort_step_message(db, mid) and (
        db.execute("SELECT 1 FROM messages WHERE id=? AND session_id=?", (mid, sid)).fetchone()
        is not None
    )
    if policy.require_authority and not (protected or cohort_step):
        read_authority(outside=policy.authority_outside)
    session = _owned_session(db, sid, op.actor_id)
    access = _read_comparison_access(policy)
    if cohort_step and (not access.entitled or not access.admitted):
        raise NotFound
    if mid in _keep_withheld_messages(db, sid, access):
        raise NotFound
    if cohort_step or request.source_result_version is not None:
        raise InvalidRequest
    row = _answer_row(db, sid, mid)
    all_pins = _context_pins(db, sid, mid, row["seq"])
    pins = tuple(pin for pin in all_pins if pin.label != "public")
    label: MnpiLabel = "private" if session.label == "private" or pins else "public"
    return _Source(str(row["body"]), label, pins, all_pins=all_pins)


def _keep_result(db: sqlite3.Connection, request: KeepAnswer) -> sqlite3.Row | None:
    rid, sid, mid = request.source_result_id, request.source_session_id, request.source_message_id
    row: sqlite3.Row | None = None
    if workbench_schema.has_typed_result_tables(db):
        if rid is not None:
            row = db.execute(
                "SELECT * FROM typed_results WHERE id=? AND session_id=?", (rid, sid)
            ).fetchone()
        elif mid is not None:
            row = db.execute(
                "SELECT * FROM typed_results WHERE session_id=? AND message_id=? "
                "AND kind='comparison' ORDER BY created_at DESC, id DESC LIMIT 1",
                (sid, mid),
            ).fetchone()
    if rid is not None and row is None:
        raise NotFound
    return row


def _comparison_basis_label(value: object) -> str:
    if not isinstance(value, str):
        return ""
    clean = "".join(
        ch for ch in value if ch.isspace() or unicodedata.category(ch) not in _UNPRINTABLE
    )
    return " ".join(clean.split())


def _comparison_body(result: Mapping[str, Any]) -> str:
    if result["variant"] == "joint":
        return "Kept joint cohort synthesis."
    basis = result["matrix"].get("basis") or {}
    metric = _comparison_basis_label(basis.get("metric"))
    period = _comparison_basis_label(basis.get("period"))
    fallback = "Kept cohort comparison."
    if "_" in metric and " " not in metric:
        metric = " ".join(metric.replace("_", " ").split()).capitalize()
    if not metric or not period:
        return fallback
    body = f"Kept cohort comparison: {metric} ({period})."
    if cohort_compare.contains_desk_text(body):
        return fallback
    try:
        _valid_text(body, field="text")
    except InvalidRequest:
        return fallback
    return body


def _comparison_source(
    db: sqlite3.Connection,
    request: KeepAnswer,
    session: chat.Session,
    row: sqlite3.Row,
    access: ComparisonAccess,
) -> _Source:
    projected = _project_keep_result(db, row, access)
    mid = row["message_id"]
    if (
        (request.source_message_id is not None and request.source_message_id != mid)
        or request.source_result_version not in (None, projected["resultVersion"])
        or not _neutral_comparison(projected)
        or not workbench_schema.has_note_entry_result_table(db)
    ):
        raise InvalidRequest
    history: tuple[chat.Pin, ...] = ()
    all_history: tuple[chat.Pin, ...] = ()
    if mid is not None:
        if row["step_id"] == cohort_compare.JOINT_STEP and typed_results.is_cohort_step_message(
            db, mid
        ):
            step = db.execute(
                "SELECT state FROM iq_chain_steps WHERE message_id=?", (mid,)
            ).fetchone()
            if step["state"] != "ready":
                raise InvalidRequest
        all_history = _context_pins(db, session.id, mid, _answer_row(db, session.id, mid)["seq"])
        history = tuple(pin for pin in all_history if pin.label != "public")
    private = row["label"] == "private" or session.label == "private" or bool(history)
    private_pins = _comparison_pins(projected["sourcePins"]) if private else ()
    label: MnpiLabel = "private" if private else "public"
    return _Source(
        _comparison_body(projected), label, (*private_pins, *history), projected, all_history
    )


def _project_keep_result(
    db: sqlite3.Connection, row: sqlite3.Row, access: ComparisonAccess
) -> dict[str, Any]:
    if not access.entitled or not access.admitted:
        raise NotFound
    projected = access.project(db, row, access.view(db, row["session_id"]))
    if not projected:
        raise NotFound
    if not is_completed_comparison(projected):
        raise InvalidRequest
    return projected


def _neutral_comparison(result: Mapping[str, Any]) -> bool:
    payload, matrix = result["payload"], result["matrix"]
    if cohort_compare.contains_desk_fields((payload, result["sourcePins"])):
        return False
    members = payload["cohortMembers"]
    if members != sorted(members):
        return False
    if result["variant"] == "joint":
        parents = payload["parentResults"]
        if parents != cohort_compare.ordered_joint_parent_payloads(parents):
            return False
    if matrix is None:
        return True
    subject = matrix["basis"]["subjectIssuerId"]
    keys = [row["issuerId"] for row in matrix["rows"]]
    return matrix["order"] == "neutral" and keys == sorted(
        keys, key=lambda key: (key != subject, key)
    )


def _comparison_pins(pins: list[dict[str, Any]]) -> tuple[chat.Pin, ...]:
    return tuple(
        chat.Pin(pin["issuerKey"], pin.get("folder") or "", pin.get("digest") or "", "private")
        for pin in pins
        if "issuerKey" in pin
    )


def _read_comparison_access(policy: AccessPolicy) -> ComparisonAccess:
    if policy.comparison_access is not None:
        return policy.comparison_access()
    return ComparisonAccess(None, frozenset())


def _source(
    db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    policy: AccessPolicy,
    protected: bool,
) -> _Source:
    row = _keep_result(db, request)
    if row is None:
        return _prose_source(db, op, request, policy, protected)
    session = _owned_session(db, request.source_session_id, op.actor_id)
    return _comparison_source(db, request, session, row, _read_comparison_access(policy))


def _passage(answer: str, requested: str | None) -> str:
    body = answer if requested is None else requested
    _valid_text(body, field="text")
    if body not in answer:
        raise InvalidRequest
    return body


def _linked_results(db: sqlite3.Connection, note_id: int) -> list[sqlite3.Row]:
    if not workbench_schema.has_typed_result_tables(db) or not workbench_schema.has_table(
        db, "note_entries"
    ):
        return []
    legacy = db.execute(
        """SELECT DISTINCT r.*, r.source_pins_json AS kept_pins, e.source_label AS kept_label,
                  e.source_session_id AS kept_session, e.source_message_id AS kept_message
           FROM note_entries e JOIN typed_results r
             ON r.session_id=e.source_session_id AND r.message_id=e.source_message_id
           WHERE e.note_id=? AND e.body != '' AND r.kind='comparison'""",
        (note_id,),
    ).fetchall()
    if not workbench_schema.has_note_entry_result_table(db):
        return legacy
    return (
        legacy
        + db.execute(
            """SELECT DISTINCT r.*, kept.source_pins_json AS kept_pins,
                  e.source_label AS kept_label, e.source_session_id AS kept_session,
                  e.source_message_id AS kept_message
           FROM note_entries e JOIN note_entry_results kept ON kept.entry_id=e.id
           LEFT JOIN typed_results r ON r.id=kept.result_id
           WHERE e.note_id=? AND e.body != ''""",
            (note_id,),
        ).fetchall()
    )


def _pins_authorized(pins: list[object], access: ComparisonAccess) -> bool:
    keys = [pin.get("issuerKey") for pin in pins if isinstance(pin, dict) and "issuerKey" in pin]
    entitled = access.entitled
    return bool(keys) and all(
        isinstance(key, str)
        and (canon := entitlements.canonical_issuer_id(key)) is not None
        and canon.casefold() in access.admitted_ids
        and (entitled is None or (key in entitled and canon in entitled))
        for key in keys
    )


def _require_private_attachment_grants(
    host_db: sqlite3.Connection, actor_id: int, pins: list[dict[str, Any]], label: str
) -> None:
    for pin in pins:
        # Attachment access always requires a grant, including for the note owner.
        if (
            "issuerKey" in pin
            and (label == "private" or pin.get("label") == "private")
            and entitlements.get_entitlement_for_issuer(host_db, pin["issuerKey"], actor_id) is None
        ):
            raise NotFound


def authorize_note_attachments(
    db: sqlite3.Connection,
    note_id: int,
    policy: AccessPolicy,
    *,
    host_db: sqlite3.Connection,
    actor_id: int,
) -> bool:
    """Require live access to every linked comparison, including pre-v8 message keeps."""
    return _authorize_comparisons(
        db, _linked_results(db, note_id), policy, host_db=host_db, actor_id=actor_id
    )


def _authorize_comparisons(
    db: sqlite3.Connection,
    rows: list[sqlite3.Row],
    policy: AccessPolicy,
    *,
    host_db: sqlite3.Connection,
    actor_id: int,
) -> bool:
    if not rows:
        return False
    access = _read_comparison_access(policy)
    if not access.entitled or not access.admitted:
        raise NotFound
    views: dict[str, event_serializer.SessionEntitlementView] = {}
    for row in rows:
        sid = row["session_id"]
        if (
            row["kind"] != "comparison"
            or sid != row["kept_session"]
            or row["message_id"] != row["kept_message"]
        ):
            raise NotFound
        if sid not in views:
            views[sid] = access.view(db, sid)
        projected = access.project(db, row, views[sid])
        kept_pins = json.loads(row["kept_pins"])
        if not projected or not _pins_authorized(kept_pins, access):
            raise NotFound
        current_pins = projected["sourcePins"]
        if not current_pins:
            raise NotFound
        _require_private_attachment_grants(host_db, actor_id, kept_pins, row["kept_label"])
        _require_private_attachment_grants(host_db, actor_id, current_pins, row["label"])
    return True


def _receipt_comparisons(db: sqlite3.Connection, receipt: Receipt) -> list[sqlite3.Row]:
    # A committed receipt can still contain entries that were removed from the draft.
    if not workbench_schema.has_typed_result_tables(db):
        return []
    return db.execute(
        """WITH kept AS (
               SELECT json_extract(value, '$.typed_result.resultId') AS rid,
                      json_extract(value, '$.typed_result.sourcePins') AS pins,
                      json_extract(value, '$.source_label') AS label,
                      json_extract(value, '$.source_session_id') AS sid,
                      json_extract(value, '$.source_message_id') AS mid
               FROM json_each(?)
           )
           SELECT DISTINCT r.*,
                  CASE WHEN kept.rid IS NULL THEN r.source_pins_json
                       ELSE COALESCE(kept.pins, '[]') END AS kept_pins,
                  kept.label AS kept_label, kept.sid AS kept_session, kept.mid AS kept_message
           FROM kept LEFT JOIN typed_results r ON r.id=kept.rid OR (
               kept.rid IS NULL AND r.session_id=kept.sid AND r.message_id=kept.mid
               AND r.kind='comparison'
           ) WHERE kept.rid IS NOT NULL OR r.id IS NOT NULL""",
        (json.dumps(receipt["note"]["entries"]),),
    ).fetchall()


def _receipt_pins(
    db: sqlite3.Connection,
    op: Operation,
    receipt: Receipt,
    access: ComparisonAccess,
    policy: AccessPolicy,
) -> tuple[chat.Pin, ...]:
    entries = cast(list[dict[str, object]], receipt["note"]["entries"])
    sources = {
        (cast(str, entry["source_session_id"]), cast(int, entry["source_message_id"]))
        for entry in entries
        if entry["source_message_id"] is not None
    }
    pins: set[chat.Pin] = set()
    withheld: dict[str, frozenset[int]] = {}
    for sid, mid in sources:
        if sid not in withheld:
            _owned_session(db, sid, op.actor_id)
            withheld[sid] = _keep_withheld_messages(db, sid, access)
        if mid in withheld[sid]:
            raise NotFound
        all_pins = _context_pins(db, sid, mid, _answer_row(db, sid, mid)["seq"])
        _assert_source_not_withheld(db, op, (sid, mid, all_pins), policy)
        pins.update(pin for pin in all_pins if pin.label != "public")
    for entry in entries:
        result = entry.get("typed_result")
        if isinstance(result, dict) and entry["source_label"] == "private":
            pins.update(_comparison_pins(result["sourcePins"]))
    return tuple(pins)


@contextmanager
def _keep_authority(protected: bool) -> Iterator[None]:
    try:
        yield
    except AuthorityUnavailableError:
        if protected:
            raise NotFound from None
        raise


def _authorize_replay(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    op: Operation,
    policy: AccessPolicy,
    receipt: Receipt,
    locks: ExitStack,
) -> None:
    iq_db, host_db = stores
    note_id = cast(int, receipt["note"]["id"])
    rows = _linked_results(iq_db, note_id) + _receipt_comparisons(iq_db, receipt)
    protected = bool(rows)
    if protected and not host_db.in_transaction:
        locks.enter_context(write_transaction(host_db))
    access = _read_comparison_access(policy)
    snapshot = replace(policy, comparison_access=lambda: access)
    _authorize_comparisons(iq_db, rows, snapshot, host_db=host_db, actor_id=op.actor_id)
    if policy.require_authority and not protected:
        read_authority(outside=policy.authority_outside)
    with _keep_authority(protected):
        pins = _receipt_pins(iq_db, op, receipt, access, policy)
        if pins and not host_db.in_transaction:
            locks.enter_context(write_transaction(host_db))
        if protected and pins:
            if not _pins_authorized([{"issuerKey": pin.key} for pin in pins], access):
                raise NotFound
            # Live issuer access governs replay of historical run pins.
            policy = replace(policy, admitted_runs=None)
        _private_issuers(host_db, op, pins, policy)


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


def _unique_comparison_body(body: str, text: str, bodies: set[str]) -> str:
    heading, separator, detail = body.removesuffix(".").partition(": ")
    candidate, ordinal = body, 2
    while candidate in text or candidate in bodies:
        candidate = f"{heading} ({ordinal}){separator}{detail}."
        ordinal += 1
    return candidate


def _append(db: sqlite3.Connection, op: Operation, edition: _Edition, source: _Source) -> _Source:
    try:
        saved = theme_claims.read(db, edition.version_id)
    except ValueError:
        raise ProvenanceMismatch from None
    prune_unretained_entries(db, edition.idea.id, edition.text)
    body = source.body
    if source.result is not None:
        rows = db.execute(
            "SELECT body FROM note_entries WHERE note_id=? AND body != ''", (edition.idea.id,)
        )
        bodies = {str(row[0]) for row in rows}
        body = _unique_comparison_body(body, edition.text, bodies)
    text = edition.text + "\n\n" + body if edition.text else body
    _valid_text(text, field="text")
    updated = thesis._update(db, edition.idea, op.now)
    version_id = _append_version(db, updated, text, edition.issuers)
    if saved:
        theme_claims.save(db, version_id, saved)
    db.execute(
        "UPDATE research_notes SET updated_at=? WHERE idea_id=?", (updated.updated_at, updated.id)
    )
    return source._replace(body=body)


def _verify_source_access(
    iq_db: sqlite3.Connection,
    op: Operation,
    request: KeepAnswer,
    source: _Source,
    policy: AccessPolicy,
) -> None:
    mid = (
        request.source_message_id
        if source.result is None
        else cast(int | None, source.result.get("messageId"))
    )
    if mid is not None:
        _assert_source_not_withheld(
            iq_db, op, (request.source_session_id, mid, source.all_pins), policy
        )


def _has_connector_pins(host: sqlite3.Connection, notes: tuple[int, ...]) -> bool:
    if not notes or not workbench_schema.has_table(host, "note_connector_pins"):
        return False
    sql = (
        "SELECT 1 FROM note_connector_pins "
        "WHERE note_id IN (SELECT value FROM json_each(?)) LIMIT 1"
    )
    return host.execute(sql, (json.dumps(notes),)).fetchone() is not None


def _copy_connector_pins(
    stores: tuple[sqlite3.Connection, sqlite3.Connection], target: int, sources: tuple[int, ...]
) -> None:
    from deploy_workflow.iq import doc_versions, publication_service
    from deploy_workflow.iq.connectors import ConnectorError

    _, host = stores
    if not _has_connector_pins(host, sources):
        return
    if not host.in_transaction:
        raise publication_service.Refused(409, "library_unavailable")
    try:
        doc_versions.copy_connector_pins(stores, target, *sources)
    except ConnectorError as error:
        raise publication_service.Refused(error.status, error.code) from None


def _lock_connector_host(
    locks: ExitStack,
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    links: tuple[str, int | None],
) -> None:
    from deploy_workflow.iq import connector_observations as observations

    iq_db, host_db = stores
    notes = observations.resolve_session_pinned_note_ids(iq_db, links[0])
    if links[1] is not None:
        notes = (*notes, links[1])
    if _has_connector_pins(host_db, notes):
        locks.enter_context(write_transaction(host_db))


def _prepare_kept_source(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    op: Operation,
    request: KeepAnswer,
    policy: AccessPolicy,
    protected: bool,
) -> tuple[_Source, frozenset[str], bool]:
    iq_db, host_db = stores
    source = _source(iq_db, op, request, policy, protected)
    protected = protected or source.result is not None
    with _keep_authority(protected):
        _verify_source_access(iq_db, op, request, source, policy)
        issuers = _private_issuers(host_db, op, source.pins, policy)
    if source.result is None:
        source = source._replace(body=_passage(source.body, request.body))
    return source, issuers, protected


def _append_to_draft(
    db: sqlite3.Connection,
    op: Operation,
    target: _Edition,
    request: KeepAnswer,
    content: tuple[_Source, frozenset[str]],
) -> _Source:
    source, issuers = content
    _require_draft(target, request.expected_rev)
    if source.label == "private":
        _check_append_scope(db, target, request.source_session_id, issuers)
    return _append(db, op, target, source)


def keep_answer(
    iq_db: sqlite3.Connection,
    host_db: sqlite3.Connection | None,
    op: Operation,
    request: KeepAnswer,
    **checks: Unpack[_LiveChecks],
) -> tuple[bool, Receipt]:
    """Keep an answer and its provenance under the same transaction as its receipt."""
    if host_db is None:
        raise AudienceRestriction
    policy = checks.get("policy", _DEFAULT_POLICY)
    _validate_keep(request)
    kind: Kind = "keep_new" if request.note_id is None else "keep_append"
    digest = _keep_digest(kind, request)
    stores, links = (iq_db, host_db), (request.source_session_id, request.note_id)
    with ExitStack() as locks, write_transaction(iq_db):
        receipt = _replay(iq_db, op, digest)
        if receipt is not None:
            links = links[0], cast(int, receipt["note"]["id"])
        _lock_connector_host(locks, stores, links)
        live_op = _locked_operation(op, checks.get("clock"))
        op = live_op if checks.get("clock") or policy.authority_outside else op
        if receipt is not None:
            _connector_sources(stores, live_op, policy, links, _KEEP_USES)
            _authorize_replay(stores, op, policy, receipt, locks)
            return True, receipt
        target = _edition(iq_db, request.note_id, op.actor_id) if request.note_id else None
        _owned_session(iq_db, request.source_session_id, op.actor_id)
        sources = _connector_sources(stores, live_op, policy, links, _KEEP_USES)
        protected = target is not None and authorize_note_attachments(
            iq_db, target.idea.id, policy, host_db=host_db, actor_id=op.actor_id
        )
        source, issuers, protected = _prepare_kept_source(stores, op, request, policy, protected)
        if target is None:
            note_id = _keep_new(iq_db, op, request, source, issuers)
        else:
            note_id = target.idea.id
            source = _append_to_draft(iq_db, op, target, request, (source, issuers))
        edition = _edition(iq_db, note_id, op.actor_id)
        _record_entry(iq_db, op, request, edition, source)
        receipt = _record(iq_db, op, kind, digest, edition)
        if source.pins or protected:
            # A revocation at receipt insertion must reach this final check.
            if not host_db.in_transaction:
                locks.enter_context(write_transaction(host_db))
            with _keep_authority(protected):
                _private_issuers(host_db, op, source.pins, policy, note_id=note_id)
        if protected:
            authorize_note_attachments(
                iq_db, note_id, policy, host_db=host_db, actor_id=op.actor_id
            )
        _copy_connector_pins(stores, note_id, sources)
        return False, receipt


def _validate_keep(request: KeepAnswer) -> None:
    mid, rid, version = (
        request.source_message_id,
        request.source_result_id,
        request.source_result_version,
    )
    if (mid is None and rid is None) or (mid is not None and not thesis._positive_id(mid)):
        raise InvalidRequest
    if version is not None and not thesis._positive_id(version):
        raise InvalidRequest
    if (request.note_id is not None or request.expected_rev is not None) and not (
        thesis._positive_id(request.note_id) and thesis._positive_id(request.expected_rev)
    ):
        raise InvalidRequest


def _keep_digest(kind: Kind, request: KeepAnswer) -> str:
    fields = asdict(request)
    # Keep the request identity of receipts created before these options existed.
    for key, default in (
        ("title", "Research note"),
        ("issuer_id", None),
        ("mnpi_label", "private"),
        ("source_result_id", None),
        ("source_result_version", None),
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
    if source.result is not None:
        issuers |= frozenset(
            pin["issuerKey"].removeprefix("id:")
            for pin in source.result["sourcePins"]
            if "issuerKey" in pin
        )
    scope = tuple(sorted(issuers | {issuer})) if issuer else tuple(sorted(issuers))
    return _create_draft(db, op, _Draft(request.title, source.body, scope, request.mnpi_label))


def _record_entry(
    db: sqlite3.Connection, op: Operation, request: KeepAnswer, edition: _Edition, source: _Source
) -> None:
    result = source.result
    mid = request.source_message_id if result is None else result["messageId"]
    origin = (request.source_session_id, mid, source.label)
    (entry_id,) = db.execute(
        "INSERT INTO note_entries (note_id, version_id, author_id, source_session_id, "
        "source_message_id, source_label, verification_state, body, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, 'unchecked', ?, ?) RETURNING id",
        (edition.idea.id, edition.version_id, op.actor_id, *origin, source.body, utc_text(op.now)),
    ).fetchone()
    if result is not None:
        db.execute(
            """INSERT INTO note_entry_results
               SELECT ?, id, result_version, kind, ?, source_pins_json, ?, ?
                 FROM typed_results WHERE id=?""",
            (
                entry_id,
                json.dumps(result["payload"]),
                json.dumps(_claim_binding(result)),
                utc_text(op.now),
                result["resultId"],
            ),
        )


_CLAIM_FIELDS = (
    "issuerId",
    "issuerName",
    "value",
    "display",
    "eligible",
    "exclusionReason",
    "flag",
    "sourceRef",
)


def _claim_binding(result: Mapping[str, Any]) -> dict[str, Any]:
    matrix, payload = result["matrix"] or {}, result["payload"]
    rows = matrix.get("rows", [])
    binding = {
        key: result[key]
        for key in ("resultId", "resultVersion", "kind", "stepId", "variant", "sourcePins")
    }
    binding.update(
        order="neutral",
        cohortMembers=payload["cohortMembers"],
        basis=matrix.get("basis"),
        subjectIncluded=matrix.get("subjectIncluded"),
        peersOnly=matrix.get("peersOnly"),
        rowCount=len(rows),
        claims=[{key: row[key] for key in _CLAIM_FIELDS} for row in rows],
    )
    if result["variant"] == "joint":
        binding.update(parentResults=payload["parentResults"], orderOfNames=payload["orderOfNames"])
    return binding
