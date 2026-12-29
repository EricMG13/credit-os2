"""Serve Research Notes, evidence checks, and the existing IQ HTTP routes."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack, closing
from dataclasses import asdict, replace
from datetime import datetime
from functools import cache, partial
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple, cast
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.http_base import Reply, refuse
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    claims,
    claims_policy,
    doc_versions,
    edition_distribution,
    edition_rights,
    evidence,
    evidence_resolver,
    file_classifier,
    files,
    install,
    monitoring_job,
    monitoring_lineage,
    note_assembly,
    notes,
    publication_authority,
    publication_service,
    review_queue,
    theme_claims,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.connectors import (
    ConnectorError,
    ConnectorRights,
    intersect_connector_and_edition_rights,
)
from deploy_workflow.iq.inputs import RunRef, issuers
from deploy_workflow.signal.feedview import read_transaction
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto, MnpiLabel, ResearchNoteDto

from . import admission, iq_1b, iq_chat, iq_chat_v2, iq_selections, iq_tools_s2
from . import iq as iq_routes

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies

_NOTES = iq_routes.PREFIX + "/notes"
_EVIDENCE = iq_routes.PREFIX + "/evidence"
_BOUND, _KEEP = _NOTES + "/bound", _NOTES + "/keep"
_NOTE_PATH = re.compile(
    rf"{_NOTES}/([1-9][0-9]{{0,15}})(?:/(publish-preview|publish|withdraw|keep"
    r"|deliver|deliveries|export))?"
)
_MONITOR_PATH = re.compile(
    rf"{iq_routes.PREFIX}/(?:(doc-versions(?:/aliases)?|doc-replacements|review-queue|"
    r"admin/monitoring/status)|notes/([1-9][0-9]{0,15})/"
    r"(doc-pins(?=$)|reviews)(?:/((?:[\w.!~*'():/-]|%[0-9A-Fa-f]{2})+)/disposition)?)"
)
_MONITOR_ADMIN = "admin/monitoring/status"
_ACTIVATION = iq_routes.PREFIX + "/admin/publication-activation"
_REVOKE = _ACTIVATION + "/revoke"
_DIGEST = re.compile(r"[0-9a-f]{64}")
_LOG = logging.getLogger(__name__)
_RECOVERY_READ_ERRORS = (StoreError, OSError, library_store.LibraryStoreError, sqlite3.Error)
_ASSEMBLY_ERRORS = {
    note_assembly.OperationConflict: (409, "operation_conflict"),
    note_assembly.AudienceRestriction: (422, "audience_restriction"),
    note_assembly.NotFound: (404, "not_found"),
    note_assembly.InvalidRequest: (400, "invalid_request"),
    note_assembly.ProvenanceMismatch: (422, "provenance_mismatch"),
}

type Result = tuple[int, dict[str, object]]


def _iq_1b_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_1b.is_1b_path(url.path):
        reply = iq_1b.reply(handler, url, routes.iq_1b, handler.account)
        if reply is not None:
            raise reply


def _iq_chat_any_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    _iq_chat_v2_request(handler, url, routes)
    _iq_chat_request(handler, url, routes)


def _iq_chat_v2_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_chat_v2.is_v2_path(url.path):
        reply = iq_chat_v2.reply(handler, url, routes.iq_chat_v2, handler.account)
        if reply is not None:
            raise reply


def _iq_chat_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if iq_chat.is_chat_path(url.path):
        reply = iq_chat.reply(handler, url, routes.iq_chat, handler.account)
        if reply is not None:
            raise reply


def _iq_request(
    handler: _SignalReplies,
    url: SplitResult,
    routes: _AppRoutes,
) -> None:
    if url.path in (_ACTIVATION, _REVOKE):
        _publication_admin(handler, url.path, routes)
    if monitor := _MONITOR_PATH.fullmatch(url.path):
        actor = _actor(handler.account)
        action = monitor[1] or monitor[3]
        allow = "GET" if action in {"review-queue", "reviews"} and not monitor[4] else "POST"
        if action in {"doc-pins", _MONITOR_ADMIN}:
            allow = "GET, POST"
        if handler.command not in allow.split(", "):
            raise iq_routes._method_not_allowed(allow)
        if action not in {"review-queue", "reviews", "doc-pins"} and actor.profile_type != "admin":
            raise refuse(403, "forbidden")
        _note_request(handler, url, routes, monitor)
    note_path = _NOTE_PATH.fullmatch(url.path)
    if note_path is not None or url.path in (_NOTES, _EVIDENCE, _BOUND, _KEEP):
        _note_request(handler, url, routes, note_path)
    if url.path.startswith(iq_routes.PREFIX + "/"):
        reply = iq_routes.reply(handler, url, routes.iq, handler.account)
        if reply is not None:
            raise reply


class NoteStores(NamedTuple):
    iq: sqlite3.Connection
    host: sqlite3.Connection
    attachments: note_assembly.AccessPolicy = note_assembly.AccessPolicy()
    publication: publication_service.Venue | None = None
    outside: tuple[Path, ...] = ()
    recipient_policy: Callable[[int], note_assembly.ComparisonAccess] | None = None
    backfill_author: edition_distribution.AuthorBackfill | None = None


def _connector_rights(
    stores: NoteStores, note: int, actor: int, *, now: datetime | None = None
) -> ConnectorRights:
    return observations.evaluate_note_connector_rights(
        stores.host,
        note,
        actor_id=actor,
        authority=partial(read_authority, outside=stores.outside),
        now=now or iq_routes._now(),
    )


def _require_connector(
    stores: NoteStores, note: int, actor: int, *uses: str, now: datetime | None = None
) -> None:
    try:
        observations.require_connector_rights(_connector_rights(stores, note, actor, now=now), uses)
    except ConnectorError as error:
        raise publication_service.Refused(
            error.status, "not_found" if error.status == 404 else error.code
        ) from None


_PUBLISH_USES = ("retention", "display", "onward_distribution")


def _note_attachments_authorized(stores: NoteStores, note_id: int, actor_id: int) -> bool:
    policy = stores.attachments
    if stores.recipient_policy is not None:
        policy = replace(policy, comparison_access=partial(stores.recipient_policy, actor_id))
    return edition_rights.attachments_authorized(
        stores.iq, stores.host, note_id, actor_id, policy=policy
    )


def _require_attachment_access(stores: NoteStores, note_id: int, actor_id: int) -> None:
    if not _note_attachments_authorized(stores, note_id, actor_id):
        raise refuse(404, "not_found")


class _Edition(NamedTuple):
    note: ResearchNoteDto
    idea: thesis.Idea
    version: thesis.ThesisVersion

    def dto(
        self,
        stores: NoteStores,
        *,
        actor_id: int,
        admin: bool = False,
        rights: edition_rights.ComponentRights | None = None,
    ) -> dict[str, object]:
        iq_db = stores.iq
        note, issuers = self.note, self.version.issuers
        key = note.snapshot_revision_id
        owner = note.owner_id == actor_id
        operation = notes.publication_operation(iq_db, note.idea_id)
        result: dict[str, object] = {
            "id": note.idea_id,
            "issuer_id": _issuer_id(issuers[0]) if len(issuers) == 1 else None,
            "author_id": note.owner_id,
            "session_id": note_assembly.read_binding(iq_db, note.idea_id) if owner else None,
            "rev": self.idea.rev,
            "status": note.status,
            "title": self.idea.title,
            "text": self.version.text,
            "mnpi_label": note.mnpi_label,
            "supersedes_id": note.supersedes_id,
            "snapshot_revision_id": _path_id(key) if key is not None else None,
            "snapshot_html_sha256": note.snapshot_html_sha256,
            "entries": _edition_entries(iq_db, self, owner=owner) if operation is None else [],
        }
        if operation is not None:
            result.update(
                _edition_body(stores, self, operation, owner=owner, manager=owner or admin)
            )
        _edition_governance(
            result, self, stores, notes.PublicationReader(actor_id, stores.outside, admin)
        )
        if rights is not None:
            result["rights"] = rights
        return result


def _edition_entries(
    db: sqlite3.Connection,
    edition: _Edition,
    *,
    owner: bool,
) -> list[dict[str, object]]:
    if not owner or not workbench_schema.has_table(db, "note_entries"):
        return []
    retained = None if edition.note.status == "draft" else edition.version.text
    return note_assembly.read_entries(db, edition.note.idea_id, retained_text=retained)


def _edition_body(
    stores: NoteStores, edition: _Edition, operation: sqlite3.Row, *, owner: bool, manager: bool
) -> dict[str, object]:
    published = publication_service.Edition(*edition)
    label = _edition_author(stores, published, operation)
    content = edition_rights.edition_content(stores.iq, published, operation, label)
    entries = content["entries"]
    if not owner and not operation["eligible_rows_only"]:
        entries = []
    elif not owner:
        entries = [
            entry | {"source_session_id": None, "source_message_id": None} for entry in entries
        ]
    return _publication_progress(stores, published, operation, manager=manager) | {
        "text": content["text"],
        "claims": content["claims"],
        "entries": entries,
        "authorLabel": label,
    }


def _publication_progress(
    stores: NoteStores,
    edition: publication_service.Edition,
    operation: sqlite3.Row,
    *,
    manager: bool,
) -> dict[str, object]:
    provenance: dict[str, str] = {}
    if workbench_schema.has_table(stores.iq, "pub_edition_meta"):
        row = stores.iq.execute(
            "SELECT build_sha, venue FROM pub_edition_meta WHERE note_id=?", (edition.note.idea_id,)
        ).fetchone()
        if row is not None:
            provenance = {key: value for key, value in zip(("buildSha", "venue"), row) if value}
    venue = stores.publication
    audience_labels = None
    if (
        manager
        and venue is not None
        and notes.publication_delivery(stores.host, edition.note.idea_id, operation) == "published"
    ):
        audience_labels = venue.label_accounts(json.loads(operation["audience_json"]))
    return publication_service.progress(
        stores.host, edition, operation, provenance=provenance, audience_labels=audience_labels
    )


def _edition_author(
    stores: NoteStores, edition: publication_service.Edition, operation: sqlite3.Row
) -> str:
    venue = stores.publication
    if venue is None or not workbench_schema.has_table(stores.iq, "pub_edition_meta"):
        return "Author"
    return edition_distribution.author_label(
        stores.iq, edition, operation, venue, backfill=stores.backfill_author
    )


def _edition_governance(
    result: dict[str, object],
    edition: _Edition,
    stores: NoteStores,
    reader: notes.PublicationReader,
) -> None:
    note = edition.note
    actor = cast(int, reader.actor_id)
    if stores.publication and note.status in ("published", "superseded", "withdrawn"):
        result["canCreateReplacement"] = bool(_replacement_allowed(stores, edition, actor))
        ctx, reviewer = _queue_context(stores), review_queue.Viewer(actor, reader.admin)
        try:
            reviews = _review_result(ctx, reviewer, note.idea_id)
        except publication_service.Refused as error:
            if error.status not in (404, 409):
                raise
        else:
            result["openReviewCount"] = reviews["openCount"]
            if token := reviews.get("reviewStateToken"):
                result["reviewStateToken"] = token
    if note.status in ("draft", "in_review") and note.supersedes_id is None:
        return
    withdrawal = (
        edition_distribution.withdrawal_row(stores.iq, note.idea_id)
        if note.status == "withdrawn" and workbench_schema.has_table(stores.iq, "pub_withdrawals")
        else None
    )
    viewer = partial(viewer_can_read_edition, stores, reader=reader)
    lineage = edition_distribution.edition_lineage(
        stores.iq, publication_service.Edition(*edition), viewer, withdrawal
    )
    result["supersedes_id"] = lineage["priorEditionId"]
    if note.status not in ("draft", "in_review") or lineage["priorEditionId"] is not None:
        result["lineage"] = lineage
    if withdrawal is not None:
        result["withdrawal"] = {
            "actorId": withdrawal["actor_id"],
            "reason": withdrawal["reason"],
            "successorNoteId": (
                lineage["successorEditionId"] if withdrawal["successor_note_id"] else None
            ),
            "withdrawnAt": withdrawal["withdrawn_at"],
        }


def _projection(operation: sqlite3.Row | None) -> dict[str, Any]:
    if operation is None:
        return {}
    return cast(dict[str, Any], json.loads(operation["projection_json"]))


def _actor(principal: Account | None) -> Account:
    if principal is None or principal.disabled:
        raise refuse(401, "unauthorized")
    return principal


def _require_grant(actor: Account, db: sqlite3.Connection) -> None:
    if actor.profile_type == "admin" or entitlements.has_feature(db, actor.id, "iq_research_notes"):
        return
    raise refuse(403, "forbidden")


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = iq_routes._text(value, 200)
    if text is None or "\n" in text:
        raise refuse(400, "invalid_request")
    return text


def _id(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**53:
        raise refuse(400, "invalid_request")
    return value


def _path_id(key: str) -> int | None:
    if re.fullmatch(r"[1-9][0-9]{0,15}", key) and (value := int(key)) < 2**53:
        return value
    return None


def _label(value: object) -> MnpiLabel:
    if value is not None and value not in ("private", "public"):
        raise refuse(400, "invalid_request")
    return "private" if value == "private" else "public"


def _draft_text(payload: Mapping[str, object], key: str, limit: int) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise refuse(400, "invalid_request")
    thesis._check_text(value, key, limit, allow_line_feed=key == "text")
    return value


def _issuer_id(key: str) -> str:
    return key.removeprefix("id:")


def _read_edition(db: sqlite3.Connection, note_id: int) -> _Edition:
    note = notes._note(db, note_id)
    if note is None:
        raise refuse(404, "not_found")
    idea = thesis.idea(db, note_id)
    if idea.owner_id != note.owner_id:
        raise thesis.Forbidden("The note and its idea have different owners.")
    row = db.execute(
        "SELECT id, n, text, issuers, created_at FROM thesis_versions "
        "WHERE idea_id = ? ORDER BY n DESC LIMIT 1",
        (note_id,),
    ).fetchone()
    if row is None:
        raise thesis.NoVersion("A Research Note needs a version.")
    raw = json.loads(row[3])
    if not isinstance(raw, list) or any(not isinstance(key, str) or not key for key in raw):
        raise ValueError("Invalid Research Note issuer scope.")
    version = thesis.ThesisVersion(row[0], note_id, row[1], row[2], tuple(raw), row[4])
    return _Edition(note, idea, version)


def _can_read(edition: _Edition, db: sqlite3.Connection, actor: int, *, admin: bool) -> bool:
    if edition.note.owner_id == actor:
        return True
    if edition.note.status in ("draft", "in_review"):
        return False
    if edition.note.status == "withdrawn" and not admin:
        return False
    if edition.note.mnpi_label == "public":
        return True
    return _has_scope_grants(db, actor, edition.version.issuers)


def _rights_context(stores: NoteStores) -> edition_rights.RightsContext:
    venue = stores.publication
    if venue is None:
        raise refuse(503, "notes_unavailable")
    return edition_rights.RightsContext(
        stores.iq, stores.host, venue.evidence, partial(_note_attachments_authorized, stores)
    )


def _viewer_access(
    stores: NoteStores,
    edition: _Edition,
    reader: notes.PublicationReader,
    *,
    governance: bool = False,
    withdrawal: bool = False,
) -> tuple[bool, edition_rights.ComponentRights | None]:
    note = edition.note
    actor_id = reader.actor_id
    operation = notes.publication_operation(stores.iq, note.idea_id)
    if (
        actor_id is None
        or not _can_read(edition, stores.host, actor_id, admin=reader.admin)
        or not notes.publication_visible(
            stores.host, note, edition.version.issuers, reader, operation
        )
    ):
        return False, None
    connector = None if withdrawal else _connector_rights(stores, note.idea_id, actor_id)
    if connector is not None and not (connector.display and connector.retention):
        return False, None
    if governance or operation is None:
        venue = stores.publication
        evidence_config = None if venue is None else venue.evidence
        source_access = not governance or (
            edition_rights.snapshot_access_allowed(
                stores.host, note, actor_id, outside=reader.outside
            )
            and edition_rights.private_runs_access_allowed(
                (stores.iq, stores.host),
                publication_service.Edition(*edition),
                operation,
                evidence_config,
                actor_id,
            )
        )
        allowed = source_access and _note_attachments_authorized(stores, note.idea_id, actor_id)
        return allowed, None
    if stores.publication is None:
        allowed = edition_rights.source_independent(stores.iq, stores.host, note, operation)
        return allowed and _note_attachments_authorized(stores, note.idea_id, actor_id), None
    ctx = _rights_context(stores)
    published = publication_service.Edition(*edition)
    if note.status == "published" and (
        notes.publication_delivery(stores.host, note.idea_id, operation) == "published"
    ):
        rights = edition_rights.evaluate_rights(ctx, published, operation, recipient_id=actor_id)
        if connector is not None:
            live = intersect_connector_and_edition_rights(
                connector, rights, now=iq_routes._now(), retention_expires_at=None
            )
            rights.update(
                {
                    "display": live["display"],
                    "process": live["process"],
                    "quote": live["quote"],
                    "redistribute": live["redistribute"],
                    "export": live["export"],
                }
            )
        return rights["display"], rights
    rights = edition_rights.source_rights(ctx, published, operation, recipient_id=actor_id)
    return rights["display"], None


def viewer_can_read_edition(
    stores: NoteStores, note_id: int, *, reader: notes.PublicationReader, historical: bool = True
) -> publication_service.Edition | None:
    if notes._note(stores.iq, note_id) is None:
        return None
    try:
        edition = _read_edition(stores.iq, note_id)
        governance = historical and _governance(edition, reader)
        if _viewer_access(stores, edition, reader, governance=governance)[0]:
            return publication_service.Edition(*edition)
    except (thesis.Forbidden, thesis.NoVersion, ValueError) as error:
        _LOG.warning("Invalid linked Research Note (%s).", type(error).__name__)
    return None


def _governance(edition: _Edition, reader: notes.PublicationReader) -> bool:
    return edition.note.status in ("superseded", "withdrawn") and (
        reader.admin or reader.actor_id == edition.note.owner_id
    )


def _reader(stores: NoteStores, actor: Account) -> notes.PublicationReader:
    return notes.PublicationReader(actor.id, stores.outside, actor.profile_type == "admin")


def _has_scope_grants(db: sqlite3.Connection, actor: int, issuers: tuple[str, ...]) -> bool:
    return bool(issuers) and all(
        evidence_resolver.has_issuer_grant(db, key, actor) for key in issuers
    )


def handle_notes_list_get(
    principal: Account | None, *, stores: NoteStores, issuer_id: str | None = None
) -> Result:
    actor = _actor(principal)
    issuer = _optional_text(issuer_id)
    issuer = _issuer_id(issuer) if issuer is not None else None
    if stores.recipient_policy is not None:
        stores = stores._replace(recipient_policy=cache(stores.recipient_policy))
    reader = _reader(stores, actor)
    visible = []
    for (note_id,) in stores.iq.execute("SELECT idea_id FROM research_notes ORDER BY idea_id DESC"):
        try:
            edition = _read_edition(stores.iq, note_id)
            if issuer is not None and issuer not in map(_issuer_id, edition.version.issuers):
                continue
            allowed, rights = _viewer_access(
                stores, edition, reader, governance=_governance(edition, reader)
            )
            if allowed:
                visible.append(
                    edition.dto(stores, actor_id=actor.id, admin=reader.admin, rights=rights)
                )
        except (thesis.Forbidden, thesis.NoVersion, ValueError) as error:
            _LOG.warning("Skipping invalid Research Note (%s).", type(error).__name__)
    return 200, {"notes": visible}


def handle_note_get(principal: Account | None, note_id: int, *, stores: NoteStores) -> Result:
    actor = _actor(principal)
    edition = _read_edition(stores.iq, _id(note_id))
    reader = _reader(stores, actor)
    allowed, rights = _viewer_access(
        stores, edition, reader, governance=_governance(edition, reader)
    )
    if not allowed:
        raise refuse(404, "not_found")
    return 200, edition.dto(stores, actor_id=actor.id, admin=reader.admin, rights=rights)


def _snapshot_link(
    db: sqlite3.Connection, key: int | str | None, digest: object, actor: int
) -> DelivRevisionDto | None:
    if key is None and digest is None:
        return None
    if key is None or not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
        raise refuse(400, "invalid_request")
    revision = entitlements.get_revision(db, str(key))
    if revision is None or not entitlements.can_read_private(db, revision, actor):
        raise refuse(403, "forbidden")
    if revision.state != "published" or revision.html_sha256 != digest:
        raise refuse(422, "provenance_mismatch")
    return revision


def _scope(
    prior: _Edition | None, issuer: str | None, link: DelivRevisionDto | None
) -> tuple[str, ...]:
    if prior is not None and prior.note.status not in ("published", "withdrawn"):
        raise refuse(409, "revision_conflict")
    issuers = prior.version.issuers if prior else ()
    if issuer is not None and issuers and _issuer_id(issuer) not in map(_issuer_id, issuers):
        raise refuse(422, "provenance_mismatch")
    issuers = issuers or ((_issuer_id(issuer),) if issuer is not None else ())
    if link is not None and issuers and link.issuer_id not in map(_issuer_id, issuers):
        raise refuse(422, "provenance_mismatch")
    return (link.issuer_id,) if link is not None and not issuers else issuers


def _topic_ids(db: sqlite3.Connection, issuers: tuple[str, ...]) -> tuple[int, ...]:
    ids = []
    for issuer in issuers:
        key = issuer if issuer.startswith(("id:", "name:", "run:")) else "id:" + issuer
        topic = iq_store._topic_for(db, key, "issuer") or iq_store._make_topic(db, key)
        ids.append(topic.id)
    return tuple(ids)


def _append_version(
    db: sqlite3.Connection, idea: thesis.Idea, text: str, issuers: tuple[str, ...]
) -> int:
    row = db.execute(
        "INSERT INTO thesis_versions (idea_id, n, text, issuers, created_at) "
        "SELECT ?, COALESCE(MAX(n), 0) + 1, ?, ?, ? FROM thesis_versions WHERE idea_id = ? "
        "RETURNING id",
        (idea.id, text, json.dumps(issuers), idea.updated_at, idea.id),
    ).fetchone()
    db.execute(
        "INSERT INTO thesis_version_topics (version_id, topic_ids) VALUES (?, ?)",
        (row[0], json.dumps(idea.topic_ids)),
    )
    return int(row[0])


def _revision_predecessor(
    stores: NoteStores, predecessor: object, actor: Account
) -> tuple[_Edition | None, bool]:
    if predecessor is None:
        return None, False
    prior = _read_edition(stores.iq, _id(predecessor))
    if prior.note.owner_id != actor.id:
        raise refuse(404, "not_found")
    clean = _replacement_allowed(stores, prior, actor.id)
    allowed = (
        clean if clean is not None else _viewer_access(stores, prior, _reader(stores, actor))[0]
    )
    if not allowed:
        raise refuse(404, "not_found")
    if not clean:
        _require_connector(stores, prior.note.idea_id, actor.id, "retention", "display", "quote")
    return prior, bool(clean)


def _replacement_allowed(stores: NoteStores, prior: _Edition, actor: int) -> bool | None:
    operation = notes.publication_operation(stores.iq, prior.note.idea_id)
    withheld = operation is not None and operation["status"] == "delivery_withheld"
    if prior.note.status != "withdrawn" and not withheld:
        return None
    sql = "SELECT 1 FROM research_notes WHERE supersedes_id = ? AND status != 'draft'"
    if prior.note.owner_id != actor or stores.iq.execute(sql, (prior.note.idea_id,)).fetchone():
        return False
    reader = notes.PublicationReader(actor, stores.outside)
    if not notes.publication_visible(
        stores.host, prior.note, prior.version.issuers, reader, operation
    ):
        return False
    dbs = (stores.iq, stores.host)
    edition = publication_service.Edition(*prior)
    evidence = venue.evidence if (venue := stores.publication) else None
    return edition_rights.private_runs_access_allowed(dbs, edition, operation, evidence, actor)


def _copy_basis(stores: NoteStores, prior: _Edition, note: int, version: int, stamp: str) -> None:
    iq = stores.iq
    operation = notes.publication_operation(iq, prior.note.idea_id)
    saved = theme_claims.read(iq, prior.version.id)
    if operation and operation["eligible_rows_only"]:
        encode = publication_authority.canonical_json
        bodies = {encode(claim) for claim in _projection(operation)["claims"]}
        saved = tuple(row for row in saved if encode(claims._claim_body_v2(row.claim)) in bodies)
    if saved:
        theme_claims.save(iq, version, saved)
    if not workbench_schema.has_table(iq, "monitoring_publish_ops"):
        return
    if not monitoring_lineage.monitoring_writes_enabled(stores.host):
        return
    sql = "SELECT doc_pins_json FROM monitoring_publish_ops WHERE note_id = ?"
    (raw,) = next(iq.execute(sql, (prior.note.idea_id,)), ("[]",))
    claim_ids: set[str | None] = {None, *(item.claim.id for item in saved)}
    sql = "INSERT INTO note_doc_pins VALUES (?, ?, ?, ?, ?, ?, ?)"
    for pin in monitoring_lineage.parse_frozen_doc_pins(raw) or ():
        doc = doc_versions._document(iq, pin.doc_id)
        if pin.claim_id in claim_ids and _document_allowed(stores, doc, prior.note.owner_id):
            iq.execute(sql, (note, *pin, stamp))


def handle_notes_create_post(
    principal: Account | None, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    label = _label(payload.get("mnpi_label"))
    title, text = _draft_text(payload, "title", 200), _draft_text(payload, "text", 20_000)
    issuer = _optional_text(payload.get("issuer_id"))
    snapshot = payload.get("snapshot_revision_id")
    stamp = utc_text(iq_routes._now())
    with ExitStack() as host_lock, write_transaction(stores.iq):
        predecessor = payload.get("supersedes_id")
        if predecessor is not None:
            host_lock.enter_context(write_transaction(stores.host))
        prior, clean = _revision_predecessor(stores, predecessor, actor)
        link = _snapshot_link(
            stores.host,
            _id(snapshot) if snapshot is not None else None,
            payload.get("snapshot_html_sha256"),
            actor.id,
        )
        issuers = _scope(prior, issuer, link)
        inherited_private = prior is not None and prior.note.mnpi_label == "private"
        if inherited_private or (link and link.mnpi_label == "private"):
            label = "private"
        topics = _topic_ids(stores.iq, issuers)
        row = stores.iq.execute(
            "INSERT INTO ideas (owner_id, title, topic_ids, state, rev, created_at, updated_at) "
            "VALUES (?, ?, ?, 'draft', 1, ?, ?) RETURNING id",
            (actor.id, title, json.dumps(topics), stamp, stamp),
        ).fetchone()
        note_id = int(row[0])
        link_id, digest = (link.id, link.html_sha256) if link else (None, None)
        stores.iq.execute(
            "INSERT INTO research_notes (idea_id, note_kind, owner_id, status, mnpi_label, "
            "supersedes_id, snapshot_revision_id, snapshot_html_sha256, created_at, updated_at) "
            "SELECT id, 'note', owner_id, 'draft', ?, ?, ?, ?, created_at, updated_at "
            "FROM ideas WHERE id = ?",
            (label, predecessor, link_id, digest, note_id),
        )
        version_id = _append_version(stores.iq, thesis.idea(stores.iq, note_id), text, issuers)
        if prior is not None and not clean:
            _copy_edition_entries(stores.iq, prior, note_id, version_id)
            _copy_basis(stores, prior, note_id, version_id, stamp)
        response = _read_edition(stores.iq, note_id).dto(stores, actor_id=actor.id)
        if prior is not None and not clean and observations.copy_note_connector_pins(
            stores.host, prior.note.idea_id, note_id
        ):
            # Publish copied provenance before readers can see the copied IQ content.
            host_lock.close()
        return 201, response


def _copy_edition_entries(
    db: sqlite3.Connection,
    prior: _Edition,
    note_id: int,
    version_id: int,
) -> None:
    projection = _projection(notes.publication_operation(db, prior.note.idea_id))
    if not projection:
        note_assembly.copy_retained_entries(
            db, prior.note.idea_id, prior.version.text, note_id, version_id
        )
        return
    for entry in projection["entries"]:
        inserted = db.execute(
            """INSERT INTO note_entries
               (note_id, version_id, author_id, source_session_id, source_message_id,
                source_label, verification_state, body, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
            (
                note_id,
                version_id,
                entry["author_id"],
                entry["source_session_id"],
                entry["source_message_id"],
                entry["source_label"],
                entry["verification_state"],
                entry["body"],
                entry["created_at"],
            ),
        ).fetchone()
        if (typed := entry.get("typed_result")) is not None:
            db.execute(
                """INSERT INTO note_entry_results
                   (entry_id, result_id, result_version, kind, structured_json, source_pins_json,
                    claim_binding_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    inserted[0],
                    typed["resultId"],
                    typed["resultVersion"],
                    typed["kind"],
                    publication_authority.canonical_json(typed["structured"]),
                    publication_authority.canonical_json(typed["sourcePins"]),
                    publication_authority.canonical_json(typed["claimBinding"]),
                    entry["created_at"],
                ),
            )


def _revision_conflict(rev: int, text: str) -> Reply:
    return Reply(409, {"error": "revision_conflict", "current_rev": rev, "current_text": text})


def handle_note_patch(
    principal: Account | None, note_id: int, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    now = iq_routes._now()
    with ExitStack() as host_lock, write_transaction(stores.iq):
        edition = _read_edition(stores.iq, _id(note_id))
        host_lock.enter_context(write_transaction(stores.host))
        _authorize_patch(stores, edition, actor)
        if edition.note.status != "draft" or edition.idea.state != "draft":
            raise refuse(409, "revision_conflict")
        if _id(payload.get("rev")) != edition.idea.rev:
            raise _revision_conflict(edition.idea.rev, edition.version.text)
        title = _draft_text(payload, "title", 200) if "title" in payload else edition.idea.title
        text = _draft_text(payload, "text", 20_000) if "text" in payload else edition.version.text
        label = _label(payload.get("mnpi_label", edition.note.mnpi_label))
        if edition.note.mnpi_label == "private" and label != "private":
            raise refuse(422, "mnpi_breach")
        idea = thesis.set_title(
            stores.iq, note_id, rev=edition.idea.rev, actor_id=actor.id, title=title, now=now
        )
        # Keep the same version (and its provenance) if only title or access changed.
        if text != edition.version.text:
            try:
                saved = theme_claims.read(stores.iq, edition.version.id)
            except ValueError:
                raise refuse(422, "provenance_mismatch") from None
            version_id = _append_version(stores.iq, idea, text, edition.version.issuers)
            if saved:
                theme_claims.save(stores.iq, version_id, saved)
            note_assembly.prune_unretained_entries(stores.iq, note_id, text)
        if label == "private" and edition.note.mnpi_label == "public":
            sql = "SELECT id FROM sessions WHERE idea_id = ? LIMIT 1"
            if (row := stores.iq.execute(sql, (note_id,)).fetchone()) is not None:
                chat.raise_label(stores.iq, row[0], now=now)
            else:
                sql = "UPDATE research_notes SET mnpi_label = 'private' WHERE idea_id = ?"
                stores.iq.execute(sql, (note_id,))
        stores.iq.execute(
            "UPDATE research_notes SET updated_at = ? WHERE idea_id = ?", (idea.updated_at, note_id)
        )
        return 200, _read_edition(stores.iq, note_id).dto(stores, actor_id=actor.id)


def _authorize_patch(stores: NoteStores, edition: _Edition, actor: Account) -> None:
    if edition.note.owner_id != actor.id:
        raise refuse(404, "not_found")
    _require_connector(stores, edition.note.idea_id, actor.id, "retention", "display")
    if not _viewer_access(stores, edition, _reader(stores, actor))[0]:
        raise refuse(404, "not_found")


class PublicationPolicy(NamedTuple):
    # Explicit policy for direct domain calls. HTTP always uses the venue.
    policy: claims_policy.PolicyV2 = claims_policy.SHIPPED_V2
    rows: Mapping[tuple[claims.PinnedRun, str], claims.SourceRow] = MappingProxyType({})

    def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        return self.rows.get((run, address))


def _verdict(
    stores: NoteStores, edition: _Edition, publication: PublicationPolicy
) -> claims_policy.PublishVerdict | claims.Refused:
    note, idea, version = edition
    link = _snapshot_link(
        stores.host, note.snapshot_revision_id, note.snapshot_html_sha256, note.owner_id
    )
    text = f"{idea.title}\n{version.text}".encode()
    if note.mnpi_label == "public" and (
        (link is not None and link.mnpi_label == "private")
        or files._note_scan_lock(stores.iq, note.idea_id) is not None
        or file_classifier.classify_bytes("note.txt", text)[0] == "marker_hit"
    ):
        return claims.Refused(((claims.MNPI_BREACH, ""),), ())
    saved = tuple(item.claim for item in theme_claims.read(stores.iq, version.id))
    pins = tuple(dict.fromkeys(run for run, _ in publication.rows))
    sheet = claims.Sheet(None, (idea.title, version.text), saved, "", pinned_runs=pins)
    return claims_policy.check_publish(sheet, publication.policy, note.owner_id, publication)


def _legacy_publish(
    principal: Account | None,
    note_id: int,
    *,
    stores: NoteStores,
    payload: Mapping[str, object],
    policy: PublicationPolicy,
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    try:
        with ExitStack() as host_lock, ExitStack() as iq_lock:
            iq_lock.enter_context(write_transaction(stores.iq))
            host_lock.enter_context(write_transaction(stores.host))
            edition = _read_edition(stores.iq, _id(note_id))
            if edition.note.owner_id != actor.id:
                raise refuse(404, "not_found")
            _require_connector(stores, note_id, actor.id, *_PUBLISH_USES)
            _require_attachment_access(stores, note_id, actor.id)
            status = edition.note.status
            # The original revision can retry a receipt after the IQ commit.
            expected = edition.idea.rev - 1 if status == "published" else edition.idea.rev
            if _id(payload.get("rev")) != expected or status in ("superseded", "withdrawn"):
                raise refuse(409, "revision_conflict")
            addressed = bool(payload.get("addressed_event_ids"))
            if addressed and not monitoring_lineage.monitoring_writes_enabled(stores.host):
                raise refuse(503, "monitoring_writes_disabled")
            verdict = _verdict(stores, edition, policy)
            if isinstance(verdict, claims.Refused):
                raise notes.PublishRefused(verdict.reasons)
            if not isinstance(verdict, claims_policy.PublishVerdict) or (
                not isinstance(verdict.digest, str) or _DIGEST.fullmatch(verdict.digest) is None
            ):
                return 422, {"error": "invalid_verdict"}
            root = monitoring_lineage.lineage_root(stores.iq, note_id)
            if not publication_service.repair_withdrawal_order(stores.iq, stores.host, root):
                raise refuse(409, "lineage_reconciliation_required")
            if addressed or publication_service.publication_pins(stores.iq, stores.host, note_id):
                raise refuse(422, "monitored_publish_required")
            if notes._has_withdrawal_order(stores.host, note_id):
                raise refuse(409, "revision_conflict")
            if status != "published":
                stamp = utc_text(iq_routes._now())
                notes._supersede(stores.iq, edition.note, stamp)
                notes._set_status(stores.iq, note_id, "published", stamp)
            published = _read_edition(stores.iq, note_id)
            iq_lock.close()
            if not _project_publication(stores, published, actor.id):
                return 409, {"error": "revision_conflict"}
    except notes.PublishRefused as error:
        reason, _ = error.reasons[0]
        return 422, {"error": reason}
    return 200, published.dto(stores, actor_id=actor.id)


def _project_publication(stores: NoteStores, edition: _Edition, actor_id: int) -> bool:
    note, idea, version = edition
    # The caller holds the host lock after the IQ commit.
    with read_transaction(stores.iq):
        _require_connector(stores, note.idea_id, actor_id, *_PUBLISH_USES)
        _require_attachment_access(stores, note.idea_id, actor_id)
        if notes._note(stores.iq, note.idea_id) != note:
            _LOG.info("Research Note changed before its publication projection.")
            return False
        root = monitoring_lineage.lineage_root(stores.iq, note.idea_id)
        identity = (root, f"legacy:{note.idea_id}")
        receipt = notes.PublicationReceiptInput(note, idea, version, idea.updated_at, *identity)
        notes.record_publication_receipt(stores.host, receipt)
    return True


def _publication_load(
    stores: NoteStores, note_id: int, actor: Account
) -> publication_service.Edition:
    edition = _read_edition(stores.iq, note_id)
    if edition.note.owner_id != actor.id:
        raise refuse(404, "not_found")
    return publication_service.Edition(*edition)


def handle_note_publish_post(
    principal: Account | None,
    note_id: int,
    *,
    stores: NoteStores,
    payload: Mapping[str, object],
    policy: PublicationPolicy | None = None,
) -> Result:
    if stores.publication is None and policy is not None:
        return _legacy_publish(principal, note_id, stores=stores, payload=payload, policy=policy)
    return _publication_action(principal, note_id, stores, payload, preview_only=False)


def handle_note_publish_preview(
    principal: Account | None,
    note_id: int,
    *,
    stores: NoteStores,
    payload: Mapping[str, object] | str,
) -> Result:
    with notes._read_snapshot(stores.iq), notes._read_snapshot(stores.host):
        status, body = _publication_action(principal, note_id, stores, payload, preview_only=True)
        if isinstance(payload, str) and body.get("error") in (
            "retention_not_permitted",
            "distribution_not_permitted",
        ):
            return 404, {"error": "not_found"}
        return status, body


def _preview_query_payload(query: str) -> dict[str, object]:
    fields = parse_qs(query, keep_blank_values=True)
    revs = fields.get("rev", [])
    eligible = fields.get("eligible_rows_only", ["false"])
    flags = {"0": False, "false": False, "1": True, "true": True}
    if len(revs) != 1 or len(eligible) != 1 or eligible[0] not in flags:
        raise refuse(400, "invalid_request")
    payload: dict[str, object] = {
        "rev": _id(_path_id(revs[0].lstrip("0"))),
        "eligible_rows_only": flags[eligible[0]],
    }
    if "intended_audience" in fields:
        payload["intended_audience"] = [
            _path_id(value.strip().lstrip("0"))
            for param in fields["intended_audience"]
            for value in param.split(",")
        ]
    return payload


def _preview_evidence_unavailable(
    iq: sqlite3.Connection, note_id: int, venue: publication_service.Venue
) -> bool:
    publication_service.validate_linked_payloads(iq, note_id)
    try:
        authorized = venue.initial_attachment_access(note_id)
    except publication_service.Refused as error:
        if error.status == 422 and error.body.get("error") == "resolver_unavailable":
            return True
        raise
    if not authorized:
        raise refuse(404, "not_found")
    return False


def _redacted_publication_status(stores: NoteStores, note_id: int, replayed: bool) -> str | None:
    operation = notes.publication_operation(stores.iq, note_id)
    if operation is None:
        return None
    if operation["status"] == "delivery_withheld":
        return "publication_recorded_delivery_withheld"
    if replayed and operation["status"] == "receipt_recorded":
        try:
            publication_service.validate_linked_payloads(stores.iq, note_id)
        except publication_service.Refused:
            # A damaged attachment cannot be rendered, but the receipt is already durable.
            return "published"
    return None


def _publication_response(
    stores: NoteStores, note_id: int, actor: Account, replayed: bool
) -> Result:
    _require_connector(stores, note_id, actor.id, *_PUBLISH_USES)
    redacted = _redacted_publication_status(stores, note_id, replayed)
    if redacted is None:
        current = _read_edition(stores.iq, note_id)
        allowed, rights = _viewer_access(stores, current, _reader(stores, actor))
        if allowed:
            edition = current.dto(stores, actor_id=actor.id, rights=rights)
            return 200, edition | {"replayed": replayed}
        operation = notes.publication_operation(stores.iq, note_id)
        if operation is None:
            raise refuse(404, "not_found")
        status = notes.publication_delivery(stores.host, note_id, operation)
        redacted = (
            "published" if status == "published" else "publication_recorded_delivery_withheld"
        )
    note = notes._note(stores.iq, note_id)
    if note is None:
        raise refuse(404, "not_found")
    return 200, {
        "id": note_id,
        "status": note.status,
        "publicationStatus": redacted,
        "replayed": replayed,
    }


def _publication_action(
    principal: Account | None,
    note_id: int,
    stores: NoteStores,
    payload: Mapping[str, object] | str,
    *,
    preview_only: bool,
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    venue = stores.publication
    if venue is None:
        raise refuse(503, "notes_unavailable")
    load = partial(_publication_load, stores, note_id, actor)
    edition = load()
    try:
        _require_connector(stores, note_id, actor.id, *_PUBLISH_USES)
        evidence_unavailable = False
        if preview_only:
            evidence_unavailable = _preview_evidence_unavailable(stores.iq, note_id, venue)
        if isinstance(payload, str):
            payload = _preview_query_payload(payload)
        request = publication_service.Request.parse(payload, _id(payload.get("rev")))
        venue = _connector_publication_venue(stores, edition, request, venue)
        ids = request.addressed_event_ids
        if "addressed_event_ids" in payload and (ids is None or len(set(ids)) != len(ids)):
            raise refuse(400, "invalid_request")
        if preview_only:
            check = publication_service.preview(
                (stores.iq, stores.host),
                edition,
                request,
                venue,
                evidence_unavailable=evidence_unavailable,
            )
            return 200, check.body
        replayed = publication_service.publish(stores.iq, stores.host, request, venue, load)
        return _publication_response(stores, note_id, actor, replayed)
    except publication_service.Refused as error:
        return error.status, error.body
    except notes.PublishRefused as error:
        return 422, {"error": error.reasons[0][0]}


def _connector_publication_venue(
    stores: NoteStores,
    edition: publication_service.Edition,
    request: publication_service.Request,
    venue: publication_service.Venue,
) -> publication_service.Venue:
    def clock() -> datetime:
        now = venue.clock()
        # Preview and publication evaluate policy under a host snapshot or lock.
        # The final chronology update calls the clock after that lock is released.
        if not stores.host.in_transaction:
            return now
        existing = publication_service._existing_operation(stores.iq, edition, request)
        if existing is None:
            grant = publication_authority.active_grant(stores.host, config=venue.config, now=now)
            audience, _ = publication_service._audience(grant, edition, request)
        else:
            audience = tuple(json.loads(existing["audience_json"]))
        for recipient in dict.fromkeys((edition.note.owner_id, *audience)):
            _require_connector(stores, edition.note.idea_id, recipient, *_PUBLISH_USES, now=now)
        return now

    return replace(venue, clock=clock)


def _publication_admin(handler: _SignalReplies, path: str, routes: _AppRoutes) -> None:
    if handler.command != "POST":
        raise iq_routes._method_not_allowed("POST")
    actor = _actor(handler.account)
    if actor.profile_type != "admin" or routes.preview:
        raise refuse(403, "forbidden")
    directory = routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
    if directory is None:
        raise refuse(503, "notes_unavailable")
    try:
        with closing(
            entitlements.open_host_private(directory, shared_root=handler._layout.root)
        ) as db:
            now = iq_routes._now()
            if path == _REVOKE:
                publication_authority.revoke_activation(db, actor_id=actor.id, now=now)
                raise Reply(200, {"revoked": True})
            publication_authority.record_activation(
                db, _payload(handler), actor_id=actor.id, config=routes.publication_config, now=now
            )
            raise Reply(200, {"authorityState": publication_authority.CONTROLLED_PROOF})
    except publication_authority.ActivationRefused as error:
        raise refuse(422, str(error)) from None
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Publication authority store unavailable (%s).", type(error).__name__)
        raise refuse(503, "notes_unavailable") from None


def handle_note_withdraw_post(
    principal: Account | None, note_id: int, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    reader = _reader(stores, actor)

    def load() -> publication_service.Edition:
        edition = _read_edition(stores.iq, _id(note_id))
        if (edition.note.owner_id != actor.id and not reader.admin) or not _viewer_access(
            stores, edition, reader, governance=True, withdrawal=True
        )[0]:
            raise refuse(404, "not_found")
        if edition.note.status not in ("published", "superseded", "withdrawn") or (
            _id(payload.get("rev")) != edition.idea.rev - int(edition.note.status == "withdrawn")
        ):
            raise refuse(409, "revision_conflict")
        return publication_service.Edition(*edition)

    _record_withdrawal(stores, load, payload, actor, reader)
    edition = _read_edition(stores.iq, note_id)
    if not _viewer_access(stores, edition, reader)[0]:
        return 200, {"status": edition.note.status}
    return 200, edition.dto(stores, actor_id=actor.id, admin=reader.admin)


def _record_withdrawal(
    stores: NoteStores,
    load: Callable[[], publication_service.Edition],
    payload: Mapping[str, object],
    actor: Account,
    reader: notes.PublicationReader,
) -> None:
    reason = payload.get("reason", "Withdrawn by author.")
    if not isinstance(reason, str) or not reason.strip():
        raise refuse(400, "invalid_request")
    value = payload.get("successor_note_id")
    successor = _id(value) if value is not None else None
    stamp = utc_text(iq_routes._now())
    if stores.publication is None and not workbench_schema.has_table(stores.iq, "pub_withdrawals"):
        with write_transaction(stores.iq):
            note = load().note
            if note.status != "withdrawn":
                notes._set_status(stores.iq, note.idea_id, "withdrawn", stamp)
        return
    request = edition_distribution.Withdrawal(actor.id, reason.strip(), successor, stamp)
    viewer = partial(_view_withdrawal_successor, stores, reader=reader)
    edition_distribution.withdraw_edition((stores.iq, stores.host), request, load, viewer)


def _view_withdrawal_successor(
    stores: NoteStores, note_id: int, *, reader: notes.PublicationReader
) -> publication_service.Edition | None:
    operation = notes.publication_operation(stores.iq, note_id)
    if operation is not None and (
        notes.publication_delivery(stores.host, note_id, operation) != "published"
    ):
        return None
    return viewer_can_read_edition(stores, note_id, reader=reader)


def _evidence_run(db: sqlite3.Connection, ref: RunRef | None) -> evidence.EvidenceRun | None:
    if ref is None:
        return None
    payload = library_store.get_run_payload(db, ref.folder)
    run = payload.get("run") if payload else None
    if not isinstance(run, dict):
        return None
    txt = iq_tools_s2._txt
    raw = run.get("instruments")
    instrument_rows = raw if isinstance(raw, (tuple, list)) else ()
    instruments = tuple(value for value in instrument_rows if txt(value)) or None
    return evidence.EvidenceRun(
        ref.folder,
        ref.digest,
        ref.as_of or "",
        txt(run.get("period")),
        instruments,
        txt(run.get("terms_version")) or txt(run.get("termsVersion")),
        ref.label,
        scope=txt(run.get("scope")) or txt(run.get("assessmentScope")),
        event_id=txt(run.get("event_id")) or txt(run.get("eventId")),
        event_date=txt(run.get("event_date")) or txt(run.get("eventDate")),
    )


def _evidence_ref(
    refs: tuple[RunRef, ...], key: str, actor: int, layout: Layout, host: Path | None
) -> RunRef | None:
    private = iq_tools_s2._resolve_ref(refs, key, include_private=True, pins=())
    if private is not None and private.label == "private":
        if admission.run_owner_lookup(layout)(private.folder) == actor:
            return private
        canonical = entitlements.canonical_issuer_id(private.issuer_id or "")
        if host is not None and canonical is not None:
            try:
                db = entitlements.open_host_private(host, shared_root=layout.root, read_only=True)
                with closing(db):
                    grant = entitlements.get_entitlement_for_issuer(db, canonical, actor)
                    if grant is not None and grant.issuer_id == canonical:
                        return private
            except (StoreError, sqlite3.DatabaseError, OSError) as error:
                _LOG.warning("Evidence entitlement unavailable (%s).", type(error).__name__)
    return iq_tools_s2._resolve_ref(refs, key, include_private=False, pins=())


def handle_evidence_check_post(
    principal: Account | None,
    *,
    layout: Layout,
    host_private_dir: Path | None,
    payload: Mapping[str, object],
) -> Result:
    actor = _actor(principal)
    key = _optional_text(payload.get("issuerKey"))
    if key is None:
        raise refuse(400, "invalid_request")
    query = evidence.EvidenceQuery(
        scope=_optional_text(payload.get("scope")),
        event_id=_optional_text(payload.get("event_id")),
        event_date=_optional_text(payload.get("event_date")),
        period=_optional_text(payload.get("period")),
        instrument=_optional_text(payload.get("instrument")),
        terms_version=_optional_text(payload.get("terms_version")),
    )
    with iq_routes._library_session(layout) as (library, db):
        if library.status in ("blocked", "unreadable"):
            raise refuse(409, "library_unavailable")
        run = None
        if db is not None:
            ref = _evidence_ref(library.runs, key, actor.id, layout, host_private_dir)
            run = _evidence_run(db, ref)
    result = evidence.check_evidence(query, run, ())
    return 200, {
        "outcome": result.outcome,
        "label": result.label,
        "offers": list(result.offers),
        "gaps": [asdict(gap) for gap in result.gaps],
        "runFolder": result.run_folder,
        "dimensions": result.dimensions,
    }


def _payload(handler: _SignalReplies) -> dict[str, object]:
    return iq_chat._parse_json_object(handler.sized_body(256 * 1024))


def _assembly_text(value: object) -> str:
    if not isinstance(value, str):
        raise note_assembly.InvalidRequest
    return value


def _assembly_operation(actor: Account, payload: Mapping[str, object]) -> note_assembly.Operation:
    return note_assembly.Operation(
        actor.id, _assembly_text(payload.get("operation_id")), iq_routes._now()
    )


def _assembly_label(payload: Mapping[str, object]) -> MnpiLabel:
    label = payload.get("mnpi_label")
    return "private" if label is None else _label(label)


def handle_notes_bound_post(
    actor: Account, stores: NoteStores, deps: iq_chat.Deps, payload: Mapping[str, object]
) -> Result:
    if payload.keys() - {"operation_id", "title", "issuer_id", "session_id", "text", "mnpi_label"}:
        raise note_assembly.InvalidRequest
    session_id = payload.get("session_id")
    request = note_assembly.BoundNote(
        deps.runner.base_bytes,
        title=_assembly_text(payload.get("title", "Untitled note")),
        issuer_id=_optional_text(payload.get("issuer_id")),
        session_id=_assembly_text(session_id) if session_id is not None else None,
        text=_assembly_text(payload.get("text", "")),
        mnpi_label=_assembly_label(payload),
    )
    replayed, receipt = note_assembly.start_bound_note(
        stores.iq,
        _assembly_operation(actor, payload),
        request,
        host_db=stores.host,
        policy=replace(stores.attachments, authority_outside=stores.outside),
    )
    return (200 if replayed else 201), dict(receipt)


def _keep_readers(
    stores: NoteStores, note_id: int, issuers: frozenset[str], authority: Authority
) -> bool:
    edition = _read_edition(stores.iq, note_id)
    # The scope-subset check already implies grants for eligible readers. A
    # revocation outside host.db can still narrow their source access.
    normalized = {issuer_grant_key(issuer) for issuer in issuers}
    return not any(
        reader != edition.note.owner_id
        and issuer_grant_key(issuer) in normalized
        and _has_scope_grants(stores.host, reader, edition.version.issuers)
        for reader, issuer in authority.revoked_grants
    )


_KEEP_DRAFT_FIELDS = {"title", "issuer_id", "mnpi_label"}


def _keep_arguments(
    payload: Mapping[str, object], target_note_id: int | None
) -> note_assembly.KeepAnswer:
    expected, body = payload.get("expected_rev"), payload.get("body", payload.get("text"))
    mid, rid, version = (
        payload.get("source_message_id"),
        payload.get("source_result_id"),
        payload.get("source_result_version"),
    )
    return note_assembly.KeepAnswer(
        _assembly_text(payload.get("source_session_id")),
        _id(mid) if mid is not None else None,
        target_note_id,
        _id(expected) if expected is not None else None,
        _assembly_text(body) if body is not None else None,
        title=_assembly_text(payload.get("title", "Research note")),
        issuer_id=_optional_text(payload.get("issuer_id")),
        mnpi_label=_assembly_label(payload),
        source_result_id=_assembly_text(rid) if rid is not None else None,
        source_result_version=_id(version) if version is not None else None,
    )


def _admitted_runs(layout: Layout) -> tuple[RunRef, ...]:
    library = iq_routes._library(layout)
    if library.status != "ready":
        raise AuthorityUnavailableError("The library cannot be read right now.")
    return library.runs


def handle_notes_keep_post(
    actor: Account,
    stores: NoteStores,
    deps: iq_routes.Deps,
    payload: Mapping[str, object],
    target_note_id: int | None = None,
) -> Result:
    fields = {
        "operation_id",
        "source_session_id",
        "source_message_id",
        "source_result_id",
        "source_result_version",
        "target_note_id",
        "expected_rev",
        "body",
        "text",
    }
    if payload.keys() - (fields | _KEEP_DRAFT_FIELDS):
        raise note_assembly.InvalidRequest
    supplied = payload.get("target_note_id")
    if supplied is not None:
        supplied_id = _id(supplied)
        if target_note_id is not None and target_note_id != supplied_id:
            raise note_assembly.InvalidRequest
        target_note_id = supplied_id
    if target_note_id is not None and payload.keys() & _KEEP_DRAFT_FIELDS:
        raise note_assembly.InvalidRequest
    if "body" in payload and "text" in payload:
        raise note_assembly.InvalidRequest
    request = _keep_arguments(payload, target_note_id)
    policy = replace(
        stores.attachments,
        admitted_runs=partial(_admitted_runs, deps.layout),
        authority_outside=(deps.accounts, deps.layout.root),
        target_readers_can_read=partial(_keep_readers, stores),
        require_authority=True,
    )
    replayed, receipt = note_assembly.keep_answer(
        stores.iq, stores.host, _assembly_operation(actor, payload), request, policy=policy
    )
    return (200 if replayed or target_note_id is not None else 201), dict(receipt)


def _assembly_route(
    handler: _SignalReplies,
    path: str,
    stores: NoteStores,
    routes: _AppRoutes,
    note_path: re.Match[str] | None,
) -> Result:
    if handler.command != "POST":
        raise iq_routes._method_not_allowed("POST")
    actor = _actor(handler.account)
    _require_grant(actor, stores.host)
    if not iq_selections.note_writes_enabled(stores.host):
        raise refuse(409, "library_unavailable")
    if not isinstance(routes.iq, iq_routes.Deps):
        raise refuse(409, "iq_unavailable")
    try:
        payload = _payload(handler)
        if path == _BOUND or not payload:
            read_authority(outside=(routes.iq.accounts, routes.iq.layout.root))
        if path == _BOUND:
            if not isinstance(routes.iq_chat, iq_chat.Deps):
                raise refuse(409, "iq_unavailable")
            return handle_notes_bound_post(actor, stores, routes.iq_chat, payload)
        note_id = _path_id(note_path[1]) if note_path is not None else None
        if note_path is not None and note_id is None:
            raise refuse(404, "not_found")
        return handle_notes_keep_post(actor, stores, routes.iq, payload, note_id)
    except AuthorityUnavailableError:
        raise refuse(409, "library_unavailable") from None
    except note_assembly.RevisionConflict as error:
        raise _revision_conflict(error.current_rev, error.current_text) from None
    except tuple(_ASSEMBLY_ERRORS) as error:
        raise refuse(*_ASSEMBLY_ERRORS[type(error)]) from None


def _note_action_route(
    handler: _SignalReplies, url: SplitResult, stores: NoteStores, note_id: int, action: str
) -> Result:
    actor, method = handler.account, handler.command
    if action == "publish-preview":
        if method not in ("GET", "POST"):
            raise iq_routes._method_not_allowed("GET, POST")
        payload = url.query if method == "GET" else _payload(handler)
        return handle_note_publish_preview(actor, note_id, stores=stores, payload=payload)
    if action in ("deliver", "deliveries", "export"):
        return _distribution_route(handler, stores, note_id, action)
    if method != "POST":
        raise iq_routes._method_not_allowed("POST")
    body = _payload(handler)
    if action == "publish":
        return handle_note_publish_post(actor, note_id, stores=stores, payload=body)
    if action == "withdraw":
        return handle_note_withdraw_post(actor, note_id, stores=stores, payload=body)
    raise refuse(404, "not_found")


def _distribution_route(
    handler: _SignalReplies, stores: NoteStores, note_id: int, action: str
) -> Result:
    method = "GET" if action == "deliveries" else "POST"
    if handler.command != method:
        raise iq_routes._method_not_allowed(method)
    actor = _actor(handler.account)
    venue = stores.publication
    if venue is None:
        raise refuse(503, "notes_unavailable")
    reader = _reader(stores, actor)
    ctx = edition_distribution.Distribution(
        _rights_context(stores),
        venue,
        actor.id,
        partial(viewer_can_read_edition, stores, reader=reader),
        reader.admin,
    )
    if action == "deliveries":
        return 200, edition_distribution.list_deliveries(ctx, note_id)
    body = _payload(handler)
    if action == "deliver":
        return 200, edition_distribution.deliver_edition(ctx, note_id, body)
    return 200, edition_distribution.export_edition(ctx, note_id, body)


def _notes_route(
    handler: _SignalReplies,
    url: SplitResult,
    stores: NoteStores,
    note_path: re.Match[str] | None,
) -> Result:
    actor, method = handler.account, handler.command
    if note_path is None:
        if method == "GET":
            issuers = parse_qs(url.query, keep_blank_values=True).get("issuer_id", [])
            if len(issuers) > 1:
                raise refuse(400, "invalid_request")
            return handle_notes_list_get(actor, stores=stores, issuer_id=next(iter(issuers), None))
        if method == "POST":
            return handle_notes_create_post(actor, stores=stores, payload=_payload(handler))
        raise iq_routes._method_not_allowed("GET, POST")
    note_id = _path_id(note_path[1])
    if note_id is None:
        raise refuse(404, "not_found")
    if action := note_path[2]:
        return _note_action_route(handler, url, stores, note_id, action)
    if method == "GET":
        return handle_note_get(actor, note_id, stores=stores)
    if method == "PATCH":
        return handle_note_patch(actor, note_id, stores=stores, payload=_payload(handler))
    raise iq_routes._method_not_allowed("GET, PATCH")


def _unconfigured_notes_reply(
    handler: _SignalReplies, url: SplitResult, note_path: re.Match[str] | None
) -> Reply:
    if (
        handler.command == "GET"
        and note_path is None
        and url.path == _NOTES
        and url.query == "optional=1"
    ):
        return Reply(200, {"available": False})
    return refuse(503, "notes_unavailable")


def _note_stores(
    iq: sqlite3.Connection, host: sqlite3.Connection, routes: _AppRoutes, actor_id: int
) -> NoteStores:
    access = note_comparison_policy(routes)
    owner_access = partial(access, actor_id) if access is not None else None
    return NoteStores(
        iq,
        host,
        note_assembly.AccessPolicy(comparison_access=owner_access),
        recipient_policy=access,
    )


def note_comparison_policy(
    routes: _AppRoutes,
) -> Callable[[int], note_assembly.ComparisonAccess] | None:
    deps = routes.iq_chat
    return partial(iq_chat_v2.comparison_access, deps) if isinstance(deps, iq_chat.Deps) else None


def _audience_names(
    account_names: Callable[[], dict[int, str]], ids: Sequence[int]
) -> list[dict[str, object]]:
    names = account_names()
    return [
        {"id": account_id, "label": name if "@" not in name else "Named reader"}
        for account_id in sorted(ids)
        if (name := names.get(account_id)) is not None and name.strip()
    ]


def _comparison_scope(
    linked: Sequence[sqlite3.Row],
) -> tuple[set[str], set[str]]:
    folders: set[str] = set()
    keys: set[str] = set()
    for row in linked:
        payload = json.loads(row["payload_json"]) if row["payload_json"] is not None else {}
        records = [json.loads(row["kept_pins"])]
        for node in (payload, payload.get("comparison")):
            if isinstance(node, dict):
                records.extend(node.get(field) for field in ("sourcePins", "cohortMembers"))
        for collection in records:
            if isinstance(collection, list):
                for item in collection:
                    _add_comparison_scope(item, folders, keys)
    return folders, keys


def _add_comparison_scope(item: object, folders: set[str], keys: set[str]) -> None:
    issuer = item
    if isinstance(item, dict):
        issuer = item.get("issuerKey")
        if isinstance(folder := item.get("folder"), str) and folder:
            folders.add(folder)
    if isinstance(issuer, str) and issuer:
        keys.add(issuer_grant_key(issuer))


def _initial_attachment_access(
    stores: NoteStores, layout: Layout, actor_id: int, note_id: int
) -> bool:
    linked = note_assembly._linked_results(stores.iq, note_id)
    if not any(row["kind"] == "comparison" for row in linked):
        return _note_attachments_authorized(stores, note_id, actor_id)
    try:
        read_authority(outside=stores.outside)
    except AuthorityUnavailableError:
        return _note_attachments_authorized(stores, note_id, actor_id)
    folders, issuer_keys = _comparison_scope(linked)
    try:
        admitted = admission.admitted_filter(layout)
        if admitted.state_blocked or not admission.has_library_db(layout):
            raise publication_service.Refused(422, "resolver_unavailable")
        with closing(admission.open_library_ro(layout)) as db, notes._read_snapshot(db):
            if library_store.has_unreadable_runs(
                db, admitted.unreadable_stems, folders=folders, issuer_keys=issuer_keys
            ):
                raise publication_service.Refused(422, "resolver_unavailable")
    except _RECOVERY_READ_ERRORS as error:
        _LOG.warning("Initial publication evidence check unavailable (%s).", type(error).__name__)
        raise publication_service.Refused(422, "resolver_unavailable") from None
    return _note_attachments_authorized(stores, note_id, actor_id)


def _recovery_library(
    layout: Layout,
    outside: tuple[Path, ...],
    *,
    folders: set[str],
    issuer_keys: set[str],
) -> iq_routes.Library:
    try:
        read_authority(outside=outside)
        if not admission.has_library_db(layout):
            raise publication_service.Refused(422, "resolver_unavailable")
        admitted = admission.admitted_filter(layout)
        if admitted.state_blocked:
            raise publication_service.Refused(422, "resolver_unavailable")
        db = admission.open_library_ro(layout)
        with closing(db):
            try:
                library = iq_routes._begin_library(db, admitted)
                if library.status != "ready":
                    raise publication_service.Refused(422, "resolver_unavailable")
                if library_store.has_unreadable_runs(
                    db, admitted.unreadable_stems, folders=folders, issuer_keys=issuer_keys
                ):
                    raise publication_service.Refused(422, "resolver_unavailable")
                return library
            finally:
                if db.in_transaction:
                    try:
                        db.execute("ROLLBACK")
                    except sqlite3.Error as error:
                        _LOG.warning("IQ library rollback failed (%s).", type(error).__name__)
    except _RECOVERY_READ_ERRORS as error:
        _LOG.warning("Publication recovery evidence unavailable (%s).", type(error).__name__)
        raise publication_service.Refused(422, "resolver_unavailable") from None


def _recovery_comparison_access(
    deps: iq_chat.Deps, actor_id: int, library: iq_routes.Library
) -> note_assembly.ComparisonAccess:
    # Publication recovery needs the error that the ordinary read path turns into an empty set.
    try:
        entitled = iq_chat._entitled_issuers(deps, actor_id, library=library)
    except Reply as error:
        if (
            error.status != 409
            or not isinstance(error.body, dict)
            or error.body.get("error") != "library_unavailable"
        ):
            raise
        raise publication_service.Refused(422, "resolver_unavailable") from None
    except _RECOVERY_READ_ERRORS as error:
        _LOG.warning("Publication recovery entitlements unavailable (%s).", type(error).__name__)
        raise publication_service.Refused(422, "resolver_unavailable") from None
    if entitled is None:
        raise publication_service.Refused(422, "resolver_unavailable")
    admitted = frozenset(key for key in issuers(library.runs) if key.startswith("id:"))
    return note_assembly.ComparisonAccess(entitled, admitted)


def _recovery_attachment_access(
    stores: NoteStores, routes: _AppRoutes, layout: Layout, actor_id: int, note_id: int
) -> bool:
    folders, issuer_keys = _comparison_scope(note_assembly._linked_results(stores.iq, note_id))
    library = _recovery_library(layout, stores.outside, folders=folders, issuer_keys=issuer_keys)
    deps = routes.iq_chat
    if isinstance(deps, iq_chat.Deps):
        stores = stores._replace(
            attachments=replace(
                stores.attachments,
                comparison_access=partial(_recovery_comparison_access, deps, actor_id, library),
            ),
            recipient_policy=None,
        )
    return _note_attachments_authorized(stores, note_id, actor_id)


def _publication_venue(
    routes: _AppRoutes,
    deps: iq_routes.Deps,
    stores: NoteStores,
    actor_id: int,
) -> publication_service.Venue:
    config = admission.publication_evidence(deps.layout, routes.shared_catalog_dir, stores.outside)

    @cache
    def account_names() -> dict[int, str]:
        return {account.id: account.display_name for account in iq_chat._accounts_ro(deps.accounts)}

    return publication_service.Venue(
        routes.publication_config,
        config,
        partial(_audience_names, account_names),
        iq_routes._now,
        lambda note_id: _note_attachments_authorized(stores, note_id, actor_id),
        partial(_recovery_attachment_access, stores, routes, deps.layout, actor_id),
        partial(_initial_attachment_access, stores, deps.layout, actor_id),
    )


def _evidence_reply(handler: _SignalReplies, actor: Account, configured: Path | None) -> Reply:
    if handler.command != "POST":
        raise iq_routes._method_not_allowed("POST")
    if handler.local_user_id is not None and configured is None:
        raise refuse(503, "notes_unavailable")
    return Reply(
        *handle_evidence_check_post(
            actor, layout=handler._layout, host_private_dir=configured, payload=_payload(handler)
        )
    )


def _backfill_author(path: Path, note_id: int, label: str, stamp: str) -> str:
    with install.connect(path, "rw") as iq, write_transaction(iq):
        return edition_distribution.freeze_author_label(iq, note_id, label, stamp)


def _with_publication(
    stores: NoteStores, routes: _AppRoutes, deps: iq_routes.Deps, actor_id: int, *, ro: bool
) -> NoteStores:
    backfill = partial(_backfill_author, deps.accounts / iq_store.FILE) if ro else None
    return stores._replace(
        publication=_publication_venue(routes, deps, stores, actor_id), backfill_author=backfill
    )


def _queue_context(stores: NoteStores) -> review_queue.QueueContext:
    evidence = _rights_context(stores).evidence
    dbs = (stores.iq, stores.host)

    def access(note: int, actor: int) -> bool:
        connector = _connector_rights(stores, note, actor)
        return connector.display and connector.retention and _note_attachments_authorized(
            stores, note, actor
        )

    clock = (iq_routes._now, publication_service.reconcile_lineage_chronology)
    return review_queue.QueueContext(*dbs, evidence, evidence.layout.root, access, *clock)


def _record_disposition(
    stores: NoteStores, viewer: review_queue.Viewer, data: review_queue.DispositionInput
) -> dict[str, Any]:
    with ExitStack() as locks:
        def reconcile(
            iq: sqlite3.Connection, host: sqlite3.Connection, root: int, now: datetime
        ) -> bool:
            # This callback runs under the review service's IQ write lock.
            locks.enter_context(write_transaction(host))
            _require_connector(
                stores, data.note_id, viewer.actor_id, "retention", "display", now=now
            )
            if (target := data.successor_note_id) is not None and data.disposition == "revised":
                reader = notes.PublicationReader(viewer.actor_id, stores.outside, viewer.is_admin)
                if viewer_can_read_edition(stores, target, reader=reader) is None:
                    raise refuse(404, "not_found")
            return publication_service.reconcile_lineage_chronology(iq, host, root, now)

        ctx = replace(_queue_context(stores), chronology_sync=reconcile)
        return review_queue.record_disposition(ctx, viewer, data)


def _review_result(
    ctx: review_queue.QueueContext, viewer: review_queue.Viewer, note: int | None
) -> dict[str, Any]:
    iq, host = ctx.iq, ctx.host
    with read_transaction(iq), read_transaction(host):
        if note is not None and not review_queue._can_read(ctx, viewer, note):
            raise publication_service.Refused(404, "not_found")
        target = monitoring_lineage.lineage_root(iq, note) if note is not None else None
        sql = """SELECT DISTINCT lineage_root_id FROM review_events
                 WHERE lineage_root_id = ? OR (? IS NULL AND status = 'open')"""
        overlay: dict[str, Any] = {}
        for (root,) in iq.execute(sql, (target, target)):
            try:
                if note is None:
                    tip = monitoring_lineage.effective_delivered_edition(iq, host, root)
                    if tip is None or not review_queue._can_read(ctx, viewer, tip.note_id):
                        continue
                overlay.update(publication_service.project_lineage_chronology(iq, host, root))
            except (KeyError, TypeError, ValueError) as error:
                if note is not None:
                    code = "lineage_reconciliation_required"
                    raise publication_service.Refused(409, code) from error
                _LOG.warning("Skipping unresolved review lineage (%s).", type(error).__name__)
        if note is not None:
            return review_queue.list_note_reviews(ctx, note, viewer, projected_overlay=overlay)
        scoped = replace(ctx, allowed_event_ids=frozenset(overlay))
        return review_queue.list_review_queue(
            scoped, viewer, limit=len(overlay), projected_overlay=overlay
        )


def _document_allowed(stores: NoteStores, document: sqlite3.Row, actor: int) -> bool:
    source = (stores.host, _rights_context(stores).evidence)
    components = edition_rights._doc_components(source, (document,), (actor,))
    return all(component["display"] for component in components)


def _doc_pin_list(stores: NoteStores, actor: Account, note: int) -> dict[str, object]:
    edition = viewer_can_read_edition(stores, note, reader=_reader(stores, actor))
    if edition is None or edition.note.owner_id != actor.id:
        raise refuse(404, "not_found")
    scope = set(map(issuer_grant_key, edition.version.issuers))
    sql = "SELECT * FROM doc_versions ORDER BY issuer_id, instrument_id, release_at, doc_id"
    keys = ("doc_id", "issuer_id", "instrument_id", "stage", "title", "evidence_url")
    wire = ("docId", "issuerId", "instrumentId", "stage", "title", "evidenceUrl")
    docs = {
        doc["doc_id"]: {name: doc[key] for name, key in zip(wire, keys, strict=True)}
        for doc in stores.iq.execute(sql)
        if doc["issuer_id"] in scope and _document_allowed(stores, doc, actor.id)
    }
    sql = "SELECT doc_id, role, claim_id FROM note_doc_pins WHERE note_id=?"
    pins = []
    for doc_id, role, claim_id in stores.iq.execute(sql, (note,)):
        if doc_id in docs:
            pins.append(docs[doc_id] | {"role": role, "claimId": claim_id})
    return {"noteId": note, "pins": pins, "availableDocuments": list(docs.values())}


def _register_document(
    stores: NoteStores, actor: int, action: str, body: Mapping[str, object]
) -> dict[str, object]:
    dbs = (stores.iq, stores.host)
    evidence = _rights_context(stores).evidence
    now, field = iq_routes._now(), partial(_draft_text, body, limit=2000)

    def check_doc(doc: sqlite3.Row) -> None:
        granted = evidence_resolver.has_issuer_grant(stores.host, doc["raw_issuer"], actor)
        if not granted or not _document_allowed(stores, doc, actor):
            raise refuse(404, "not_found")

    if action == "doc-versions":
        instrument = (field("canonical_doc_key"), field("instrument_id"), field("stage"))
        source = (field("run_folder"), field("run_digest"))
        document = (field("doc_sha256"), field("source_ref"), field("title"))
        metadata = (*instrument, field("release_at"), *source, *document)
        label = _optional_text(body.get("declared_mnpi_label", body.get("mnpi_label")))
        data = doc_versions.VersionInput(*metadata, actor, now, label)

        def authorize_version() -> None:
            with doc_versions._verified_run(evidence, *source) as (_, run):
                authority = read_authority(outside=evidence.outside)
                registry = edition_rights._registry(stores.host) or {}
                if not evidence_resolver.private_readers(
                    stores.host, authority, run.issuer, None, (actor,)
                ) or edition_rights._is_revoked(registry.get(f"run:{data.run_folder}")):
                    raise refuse(404, "not_found")

        return doc_versions.register_version(dbs, evidence, data, (authorize_version, check_doc))
    aliasing = action == "doc-versions/aliases"
    keys = ("doc_id",) if aliasing else ("preliminary_doc_id", "executed_doc_id")

    def authorize_documents() -> None:
        for doc_id in map(field, keys):
            check_doc(doc_versions._document(stores.iq, doc_id))

    if aliasing:
        alias = (field("alias_ref"), field("doc_id"), field("doc_sha256"))
        record = doc_versions.AliasInput(*alias, actor, now)
        return doc_versions.register_alias(dbs, record, authorize=authorize_documents)
    pair = (field("preliminary_doc_id"), field("executed_doc_id"))
    replacement = doc_versions.ReplacementInput(*pair, field("summary"), actor, now)
    result = doc_versions.register_replacement(dbs, replacement, authorize=authorize_documents)
    ctx = _job_context(stores)
    monitoring_job.evaluate_executed_terms(ctx, replacement_id=result["replacement_id"])
    return result


def _job_context(stores: NoteStores) -> monitoring_job.MonitoringContext:
    root = _rights_context(stores).evidence.layout.root
    clock = (iq_routes._now, publication_service.reconcile_lineage_chronology)
    return monitoring_job.MonitoringContext(stores.iq, stores.host, root, *clock)


def _job_action(ctx: monitoring_job.MonitoringContext, body: Mapping[str, object]) -> None:
    action, job = body.get("action"), body.get("job_name")
    if job not in ("signal_spread", "executed_terms") or action not in ("run", "pause", "resume"):
        raise refuse(400, "invalid_request")
    if action != "run":
        change = monitoring_job.pause_job if action == "pause" else monitoring_job.resume_job
        change(ctx, str(job))
    elif job == "signal_spread":
        monitoring_job.run_signal_spread_scan(ctx)
    else:
        monitoring_job.evaluate_executed_terms(ctx)


def _monitor_route(
    handler: _SignalReplies, stores: NoteStores, path: re.Match[str], actor: Account
) -> Result:
    action, note, event = path[1] or path[3], _path_id(path[2] or ""), path[4]
    if path[2] and note is None:
        raise refuse(404, "not_found")
    if action == _MONITOR_ADMIN:
        if handler.command == "POST":
            _job_action(_job_context(stores), _payload(handler))
        return 200, {"jobs": list(map(dict, monitoring_job.job_status(stores.iq)))}
    viewer = review_queue.Viewer(actor.id, actor.profile_type == "admin")
    if handler.command == "GET":
        if action == "doc-pins" and note is not None:
            return 200, _doc_pin_list(stores, actor, note)
        return 200, _review_result(_queue_context(stores), viewer, note)
    body = _payload(handler)
    field = partial(_draft_text, body, limit=2000)
    if note is None:
        return 200, _register_document(stores, actor.id, action, body)
    if action == "doc-pins":
        basis = (field("doc_id"), field("role"))
        operation = (_id(body.get("expected_rev")), field("operation_id"))
        claim = _optional_text(body.get("claim_id"))
        data = doc_versions.PinInput(note, *basis, *operation, actor.id, iq_routes._now(), claim)
        evidence = _rights_context(stores).evidence
        return 200, doc_versions.pin_note_document((stores.iq, stores.host), evidence, data)
    target = body.get("successor_note_id")
    outcome = (_optional_text(body.get("reason")), _id(target) if target is not None else None)
    operation = (_id(body.get("expected_event_rev")), field("operation_id"))
    event = unquote(event or "", errors="surrogateescape")
    if not event.isprintable() or "\\" in event or {"", ".", ".."}.intersection(event.split("/")):
        raise refuse(404, "not_found")
    selection = (note, event, field("disposition"))
    disposition = review_queue.DispositionInput(*selection, *operation, *outcome)
    return 200, _record_disposition(stores, viewer, disposition)


def _note_request(
    handler: _SignalReplies,
    url: SplitResult,
    routes: _AppRoutes,
    note_path: re.Match[str] | None,
) -> None:
    authenticated = handler.auth_routes is not None or handler.local_user_id is not None
    actor = _actor(handler.account if authenticated else None)
    configured = routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
    action = note_path[2] if note_path is not None else None
    assembly = url.path in (_BOUND, _KEEP) or action == "keep"
    if url.path == _EVIDENCE:
        raise _evidence_reply(handler, actor, configured)
    if handler.command != "GET" and routes.preview:
        raise refuse(403, "forbidden")
    if not isinstance(routes.iq, iq_routes.Deps):
        raise refuse(409, "iq_unavailable")
    if configured is None:
        if assembly:
            raise refuse(409, "library_unavailable")
        raise _unconfigured_notes_reply(handler, url, note_path)
    ro = handler.command == "GET" or action == "publish-preview"
    root = handler._layout.root
    try:
        with (
            install.connect(routes.iq.accounts / iq_store.FILE, "ro" if ro else "rw") as iq,
            closing(
                entitlements.open_host_private(configured, shared_root=root, read_only=ro)
            ) as db,
        ):
            if ro and action != "publish-preview":
                iq.execute("BEGIN")
            stores = _note_stores(iq, db, routes, actor.id)._replace(
                outside=(routes.iq.accounts, root, configured)
            )
            if assembly:
                raise Reply(*_assembly_route(handler, url.path, stores, routes, note_path))
            stores = _with_publication(stores, routes, routes.iq, actor.id, ro=ro)
            if note_path and note_path.re is _MONITOR_PATH:
                raise Reply(*_monitor_route(handler, stores, note_path, actor))
            raise Reply(*_notes_route(handler, url, stores, note_path))
    except publication_service.Refused as error:
        raise Reply(error.status, error.body) from None
    except ConnectorError as error:
        raise refuse(error.status, "not_found" if error.status == 404 else error.code) from None
    except (thesis.InvalidTransition, thesis.RevisionConflict, thesis.NoVersion):
        raise refuse(409, "revision_conflict") from None
    except thesis.InvalidValue:
        raise refuse(400, "invalid_request") from None
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Research Notes store unavailable (%s).", type(error).__name__)
        raise refuse(503, "notes_unavailable") from None
