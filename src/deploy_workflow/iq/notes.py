"""Own the Research Note lifecycle and authorize reads from its search index."""

import hmac
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any, TypedDict, Unpack

from deploy_workflow.accounts.store import utc_text, write_transaction
from deploy_workflow.iq import claims, claims_policy, evidence_resolver, thesis
from deploy_workflow.storage_core.external_authority import (
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.fts import sanitize_fts5_query
from deploy_workflow.storage_core.publications import (
    MnpiLabel,
    NoteKind,
    NoteStatus,
    ResearchNoteDto,
    derived_idea_state,
)

_LOG = logging.getLogger(__name__)
_DIGEST = re.compile(r"[0-9a-f]{64}")


class PublishRefused(Exception):
    status = 422

    def __init__(self, reasons: tuple[tuple[str, str], ...]) -> None:
        self.reasons = reasons
        super().__init__("The research note did not pass publication checks.")


class _DraftOptions(TypedDict, total=False):
    mnpi_label: MnpiLabel
    note_kind: NoteKind


class _PublishAction(TypedDict):
    actor_id: int
    now: datetime


type SourceCheck = Callable[[ResearchNoteDto, sqlite3.Row], bool]


class SourceLookup(TypedDict, total=False):
    outside: tuple[Path, ...]
    source_check: SourceCheck | None


@dataclass(frozen=True)
class PublicationReader:
    actor_id: int | None
    outside: tuple[Path, ...] = ()
    admin: bool = False
    source_check: SourceCheck | None = None


@dataclass(frozen=True)
class NoteHit:
    idea_id: int
    issuers: tuple[str, ...]
    mnpi_label: MnpiLabel
    title: str
    body: str


def _note(db: sqlite3.Connection, idea_id: int | str) -> ResearchNoteDto | None:
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    row = cursor.execute("SELECT * FROM research_notes WHERE idea_id = ?", (idea_id,)).fetchone()
    if row is None:
        return None
    return ResearchNoteDto.from_dict(dict(row) | {"cos_default": bool(row["cos_default"])})


def _owned_idea(db: sqlite3.Connection, idea_id: int, actor_id: int) -> thesis.Idea:
    idea = thesis.idea(db, idea_id)
    if type(actor_id) is not int or actor_id != idea.owner_id:
        raise thesis.Forbidden("Only the owner can change the research note.")
    return idea


def _owned_note(db: sqlite3.Connection, idea_id: int, actor_id: int) -> ResearchNoteDto:
    _owned_idea(db, idea_id, actor_id)
    note = _note(db, idea_id)
    if note is None:
        raise LookupError("Research note not found.")
    if note.owner_id != actor_id:
        raise thesis.Forbidden("Only the owner can change the research note.")
    return note


def create(
    iq_db: sqlite3.Connection,
    idea_id: int,
    *,
    actor_id: int,
    supersedes_id: int | None = None,
    now: datetime,
    **options: Unpack[_DraftOptions],
) -> ResearchNoteDto:
    """Register a draft idea, optionally linked to a previously released edition."""
    stamp = utc_text(now)
    label = options.get("mnpi_label", "public")
    with write_transaction(iq_db):
        idea = _owned_idea(iq_db, idea_id, actor_id)
        if idea.state != "draft":
            raise thesis.InvalidTransition("A research note needs a draft idea.")
        if supersedes_id is not None:
            predecessor = _owned_note(iq_db, supersedes_id, actor_id)
            if predecessor.status not in ("published", "withdrawn"):
                raise thesis.InvalidTransition("The preceding edition is no longer current.")
            if predecessor.mnpi_label == "private":
                label = "private"
        draft = ResearchNoteDto(
            idea_id=idea_id,
            note_kind=options.get("note_kind", "note"),
            mnpi_label=label,
            owner_id=actor_id,
            status="draft",
            supersedes_id=supersedes_id,
            cos_default=True,
            web_lock_reason=None,
            snapshot_revision_id=None,
            snapshot_html_sha256=None,
            created_at=stamp,
            updated_at=stamp,
        )
        iq_db.execute(
            """INSERT INTO research_notes (
                idea_id, note_kind, mnpi_label, owner_id, status,
                supersedes_id, cos_default, created_at, updated_at
            ) VALUES (
                :idea_id, :note_kind, :mnpi_label, :owner_id, :status,
                :supersedes_id, :cos_default, :created_at, :updated_at
            )""",
            draft.to_dict(),
        )
    return draft


def _set_status(db: sqlite3.Connection, idea_id: int, status: NoteStatus, stamp: str) -> None:
    db.execute(
        "UPDATE research_notes SET status = ?, updated_at = ? WHERE idea_id = ?",
        (status, stamp, idea_id),
    )
    db.execute(
        "UPDATE ideas SET state = ?, rev = rev + 1, updated_at = ? WHERE id = ?",
        (derived_idea_state(status), stamp, idea_id),
    )


def _supersede(db: sqlite3.Connection, note: ResearchNoteDto, stamp: str) -> None:
    if note.supersedes_id is None:
        return
    predecessor = _owned_note(db, note.supersedes_id, note.owner_id)
    if predecessor.mnpi_label == "private" and note.mnpi_label == "public":
        raise PublishRefused(((claims.MNPI_BREACH, "supersedes_id"),))
    if predecessor.status == "published":
        _set_status(db, predecessor.idea_id, "superseded", stamp)
        return
    successor = db.execute(
        """SELECT 1 FROM research_notes
           WHERE supersedes_id = ? AND status IN ('published', 'superseded', 'withdrawn')
           LIMIT 1""",
        (predecessor.idea_id,),
    ).fetchone()
    if predecessor.status != "withdrawn" or successor is not None:
        raise thesis.InvalidTransition("The preceding edition already has a successor.")


def _record_publication(
    host_db: sqlite3.Connection,
    note: ResearchNoteDto,
    idea: thesis.Idea,
    version: thesis.ThesisVersion,
    stamp: str,
) -> None:
    if has_publication_receipt(host_db, note.idea_id):
        return
    host_db.execute(
        "INSERT INTO note_publications (note_id, published_at) VALUES (?, ?)",
        (note.idea_id, stamp),
    )
    host_db.executemany(
        """INSERT INTO fts_notes (note_id, issuer_id, mnpi_label, owner_id, title, body)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            (str(note.idea_id), issuer, note.mnpi_label, note.owner_id, idea.title, version.text)
            for issuer in version.issuers
        ),
    )


@dataclass(frozen=True)
class PublicationReceiptInput:
    note: ResearchNoteDto
    idea: thesis.Idea
    version: thesis.ThesisVersion
    stamp: str
    lineage_root_id: int
    operation_id: str
    event_verdicts_json: str = "[]"


def _has_withdrawal_order(host_db: sqlite3.Connection, note_id: int) -> bool:
    sql = "SELECT 1 FROM note_lineage_order WHERE note_id = ? AND kind = 'withdrawal'"
    return host_db.execute(sql, (note_id,)).fetchone() is not None


def record_publication_receipt(
    host_db: sqlite3.Connection, receipt: PublicationReceiptInput
) -> None:
    note, stamp = receipt.note, receipt.stamp
    if note.status == "withdrawn" or _has_withdrawal_order(host_db, note.idea_id):
        raise thesis.InvalidTransition("A withdrawn note cannot receive publication.")
    if not has_publication_receipt(host_db, note.idea_id):
        if note.status == "superseded":
            raise thesis.InvalidTransition("A superseded note cannot receive publication.")
        _record_publication(host_db, note, receipt.idea, receipt.version, stamp)
        sql = """INSERT INTO note_lineage_order (lineage_root_id, note_id, kind, operation_id,
                 event_verdicts_json, recorded_at) VALUES (?, ?, 'receipt', ?, ?, ?)"""
        data = (receipt.lineage_root_id, note.idea_id, receipt.operation_id)
        host_db.execute(sql, (*data, receipt.event_verdicts_json, stamp))


def publish(
    iq_db: sqlite3.Connection,
    host_db: sqlite3.Connection,
    idea_id: int,
    verdict: claims_policy.PublishVerdict | claims.Refused,
    *,
    expected_digest: str | None = None,
    **action: Unpack[_PublishAction],
) -> None:
    """Publish after the caller verifies the edition's claims and audience."""
    if isinstance(verdict, claims.Refused):
        raise PublishRefused(verdict.reasons)
    if not isinstance(verdict, claims_policy.PublishVerdict):
        raise PublishRefused((("invalid_verdict", ""),))
    if not isinstance(verdict.digest, str) or _DIGEST.fullmatch(verdict.digest) is None:
        raise PublishRefused((("invalid_verdict", "digest"),))
    if expected_digest is not None and (
        not isinstance(expected_digest, str)
        or not expected_digest.isascii()
        or not hmac.compare_digest(verdict.digest, expected_digest)
    ):
        raise PublishRefused(((claims.PROVENANCE_MISMATCH, "digest"),))

    actor_id = action["actor_id"]
    stamp = utc_text(action["now"])
    # The host receipt and index become visible only after the IQ authority is durable.
    # If the host commit fails after that point, a retry projects the same edition and time.
    from deploy_workflow.iq import monitoring_lineage, publication_service

    with write_transaction(iq_db):
        note = _owned_note(iq_db, idea_id, actor_id)
        if note.status not in ("draft", "in_review", "published") or _has_withdrawal_order(
            host_db, idea_id
        ):
            raise thesis.InvalidTransition("Only a draft or in-review note can be published.")
        idea = thesis.idea(iq_db, idea_id)
        version = thesis.latest_version(iq_db, idea_id)
        if version is None:
            raise thesis.NoVersion("Publishing requires a thesis version.")
        root = monitoring_lineage.lineage_root(iq_db, idea_id)
        if not publication_service.repair_withdrawal_order(iq_db, host_db, root, check_only=True):
            raise PublishRefused((("lineage_reconciliation_required", ""),))
        if publication_service.publication_pins(iq_db, host_db, idea_id):
            raise PublishRefused((("monitored_publish_required", ""),))
        if note.status == "published":
            stamp = idea.updated_at
        else:
            _supersede(iq_db, note, stamp)
            _set_status(iq_db, idea_id, "published", stamp)
    with write_transaction(host_db):
        if not publication_service.repair_withdrawal_order(iq_db, host_db, root):
            raise PublishRefused((("lineage_reconciliation_required", ""),))
        note = _owned_note(iq_db, idea_id, actor_id)
        receipt = PublicationReceiptInput(note, idea, version, stamp, root, f"legacy:{idea_id}")
        record_publication_receipt(host_db, receipt)


def withdraw(iq_db: sqlite3.Connection, idea_id: int, *, actor_id: int, now: datetime) -> None:
    """Withdraw the live edition and leave projection cleanup to the reconciler."""
    with write_transaction(iq_db):
        note = _owned_note(iq_db, idea_id, actor_id)
        if note.status != "published":
            raise thesis.InvalidTransition("Only a published note can be withdrawn.")
        _set_status(iq_db, idea_id, "withdrawn", utc_text(now))


def _can_read(
    host_db: sqlite3.Connection, note: ResearchNoteDto, version: thesis.ThesisVersion, actor_id: int
) -> bool:
    if note.mnpi_label == "public" or actor_id == note.owner_id:
        return True
    return bool(version.issuers) and all(
        evidence_resolver.has_issuer_grant(host_db, issuer, actor_id) for issuer in version.issuers
    )


def publication_operation(
    iq_db: sqlite3.Connection,
    note_id: int | None = None,
    *,
    operation_id: str | None = None,
) -> sqlite3.Row | None:
    if (
        iq_db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='pub_operations'"
        ).fetchone()
        is None
    ):
        return None
    cursor = iq_db.cursor()
    cursor.row_factory = sqlite3.Row
    if operation_id is not None:
        row = cursor.execute(
            "SELECT * FROM pub_operations WHERE operation_id = ?", (operation_id,)
        ).fetchone()
    else:
        row = cursor.execute(
            "SELECT * FROM pub_operations WHERE note_id = ?", (note_id,)
        ).fetchone()
    return row if isinstance(row, sqlite3.Row) else None


def has_publication_receipt(host_db: sqlite3.Connection, note_id: int) -> bool:
    return (
        host_db.execute("SELECT 1 FROM note_publications WHERE note_id = ?", (note_id,)).fetchone()
        is not None
    )


def publication_delivery(host: sqlite3.Connection, note_id: int, operation: sqlite3.Row) -> str:
    if operation["status"] == "delivery_withheld":
        return "publication_recorded_delivery_withheld"
    if operation["status"] == "receipt_recorded" or has_publication_receipt(host, note_id):
        return "published"
    return "publication_recorded_delivery_pending"


def publication_visible(
    host: sqlite3.Connection,
    note: ResearchNoteDto,
    issuers: tuple[str, ...],
    reader: PublicationReader,
    operation: sqlite3.Row | None,
) -> bool:
    actor_id = reader.actor_id
    withdrawn_for_reader = (
        note.status == "withdrawn" and actor_id != note.owner_id and not reader.admin
    )
    if withdrawn_for_reader or operation is None or actor_id is None:
        return not withdrawn_for_reader and operation is None
    delivery = publication_delivery(host, note.idea_id, operation)
    # Only the author can access an edition before delivery, subject to live authority.
    if delivery != "published" and actor_id != note.owner_id:
        return False
    if actor_id != note.owner_id and actor_id not in json.loads(operation["audience_json"]):
        return False
    try:
        authority = read_authority(outside=reader.outside)
    except AuthorityUnavailableError:
        return False
    if actor_id == note.owner_id:
        issuers = _author_publication_issuers(note, issuers, operation)
    if note.mnpi_label == "public":
        revoked = authority.revoked_issuers(actor_id)
        return all(issuer_grant_key(issuer) not in revoked for issuer in issuers)
    return all(
        evidence_resolver.private_readers(host, authority, issuer, note.owner_id, (actor_id,))
        for issuer in issuers
    )


def _author_publication_issuers(
    note: ResearchNoteDto, issuers: tuple[str, ...], operation: sqlite3.Row
) -> tuple[str, ...]:
    projection = json.loads(operation["projection_json"]) if operation["eligible_rows_only"] else {}
    return _retained_publication_issuers(note, issuers, projection)


def _retained_publication_issuers(
    note: ResearchNoteDto, issuers: tuple[str, ...], projection: Mapping[str, Any]
) -> tuple[str, ...]:
    """Use retained comparison pins for the author when they are the edition's sole evidence."""
    if note.snapshot_revision_id is not None or not projection:
        return issuers
    entries = projection["entries"]
    if projection["claims"] or not entries:
        return issuers
    comparisons = [entry.get("typed_result") for entry in entries]
    if any(result is None or result["kind"] != "comparison" for result in comparisons):
        return issuers
    retained = tuple(
        pin["issuerKey"]
        for result in comparisons
        for pin in result["sourcePins"]
        if "issuerKey" in pin
    )
    return retained or issuers


def retained_connector_readable(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    note_id: int,
    reader: PublicationReader,
) -> bool:
    """Check connector retention and display for a current note read."""
    from deploy_workflow.iq import doc_versions

    rights = doc_versions.evaluate_connector_rights(
        stores,
        note_id,
        actor_id=reader.actor_id,
        authority=partial(read_authority, outside=reader.outside),
    )
    return rights.display and rights.retention


def publication_listed(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    note: ResearchNoteDto,
    issuers: tuple[str, ...],
    reader: PublicationReader,
    operation: sqlite3.Row | None,
) -> bool:
    from deploy_workflow.iq import edition_rights

    iq, host = stores
    try:
        if note.status != "published":
            return False
        if operation is not None and (
            publication_delivery(host, note.idea_id, operation) != "published"
            or not publication_visible(host, note, issuers, reader, operation)
        ):
            return False
        if not retained_connector_readable(stores, note.idea_id, reader):
            return False
        return operation is None or (
            reader.source_check(note, operation)
            if reader.source_check is not None
            else edition_rights.source_independent(iq, host, note, operation)
        )
    except (LookupError, TypeError, ValueError) as error:
        _LOG.warning("Invalid publication listing records (%s).", type(error).__name__)
        return False


def _live_hit(
    iq_db: sqlite3.Connection,
    host_db: sqlite3.Connection,
    indexed_id: str,
    reader: PublicationReader,
) -> NoteHit | None:
    actor_id = reader.actor_id
    note = _note(iq_db, indexed_id)
    if actor_id is None or note is None or note.status != "published":
        return None
    if str(note.idea_id) != indexed_id:
        return None
    idea = thesis.idea(iq_db, note.idea_id)
    if idea.state != "published" or idea.owner_id != note.owner_id:
        return None
    version = thesis.latest_version(iq_db, note.idea_id)
    if version is None or not _can_read(host_db, note, version, actor_id):
        return None
    stores = iq_db, host_db
    operation = publication_operation(iq_db, note.idea_id)
    if not publication_listed(stores, note, version.issuers, reader, operation):
        return None
    projection = json.loads(operation["projection_json"]) if operation is not None else {}
    return NoteHit(
        note.idea_id,
        version.issuers,
        note.mnpi_label,
        idea.title,
        projection.get("text", version.text),
    )


@contextmanager
def _read_snapshot(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN")
    try:
        yield
    finally:
        db.execute("ROLLBACK")


def search(
    iq_db: sqlite3.Connection,
    host_db: sqlite3.Connection,
    query: str,
    *,
    actor_id: int,
    **scope: Unpack[SourceLookup],
) -> tuple[NoteHit, ...]:
    """Retrieve authorized FTS hits. Supply a live source check when evidence is configured."""
    if type(actor_id) is not int or not 1 <= actor_id < 2**63:
        raise ValueError("A valid actor ID is required.")
    if iq_db.in_transaction or host_db.in_transaction:
        raise ValueError("Search requires connections outside a transaction.")
    match = sanitize_fts5_query(query)
    if not match:
        return ()
    reader = PublicationReader(
        actor_id, scope.get("outside", ()), source_check=scope.get("source_check")
    )
    try:
        with _read_snapshot(host_db), _read_snapshot(iq_db):
            candidates = host_db.execute(
                "SELECT DISTINCT note_id FROM fts_notes WHERE fts_notes MATCH ? ORDER BY note_id",
                (match,),
            ).fetchall()
            hits = []
            for (indexed_id,) in candidates:
                if not isinstance(indexed_id, str):
                    continue
                try:
                    hit = _live_hit(iq_db, host_db, indexed_id, reader)
                except (ValueError, LookupError) as error:
                    _LOG.warning("Skipping malformed research note (%s).", type(error).__name__)
                    continue
                if hit is not None:
                    hits.append(hit)
            return tuple(hits)
    except sqlite3.Error as error:
        _LOG.warning("Research note search unavailable (%s).", type(error).__name__)
        return ()
