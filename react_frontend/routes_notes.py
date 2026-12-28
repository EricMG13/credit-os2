"""Serve Research Notes, evidence checks, and the existing IQ HTTP routes."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import asdict, replace
from functools import cache, partial
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, NamedTuple, cast
from urllib.parse import SplitResult, parse_qs

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.http_base import Reply, refuse
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    claims,
    claims_policy,
    evidence,
    evidence_resolver,
    file_classifier,
    files,
    install,
    note_assembly,
    notes,
    publication_authority,
    publication_service,
    theme_claims,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.inputs import RunRef, issuers
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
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
    rf"{_NOTES}/([1-9][0-9]{{0,15}})(?:/(publish-preview|publish|withdraw|keep))?"
)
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


def _note_attachments_authorized(stores: NoteStores, note_id: int, actor_id: int) -> bool:
    try:
        note_assembly.authorize_note_attachments(
            stores.iq, note_id, stores.attachments, host_db=stores.host, actor_id=actor_id
        )
    except note_assembly.NotFound:
        return False
    return True


def _require_attachment_access(stores: NoteStores, note_id: int, actor_id: int) -> None:
    if not _note_attachments_authorized(stores, note_id, actor_id):
        raise refuse(404, "not_found")


class _Edition(NamedTuple):
    note: ResearchNoteDto
    idea: thesis.Idea
    version: thesis.ThesisVersion

    def dto(self, stores: NoteStores, *, actor_id: int) -> dict[str, object]:
        iq_db = stores.iq
        note, issuers = self.note, self.version.issuers
        key = note.snapshot_revision_id
        owner = note.owner_id == actor_id
        operation = notes.publication_operation(iq_db, note.idea_id)
        projection = _projection(operation)
        result: dict[str, object] = {
            "id": note.idea_id,
            "issuer_id": _issuer_id(issuers[0]) if len(issuers) == 1 else None,
            "author_id": note.owner_id,
            "session_id": note_assembly.read_binding(iq_db, note.idea_id) if owner else None,
            "rev": self.idea.rev,
            "status": note.status,
            "title": self.idea.title,
            "text": projection.get("text", self.version.text),
            "mnpi_label": note.mnpi_label,
            "supersedes_id": note.supersedes_id,
            "snapshot_revision_id": _path_id(key) if key is not None else None,
            "snapshot_html_sha256": note.snapshot_html_sha256,
            "entries": _edition_entries(iq_db, self, projection, owner=owner),
        }
        if operation is not None:
            result.update(
                publication_service.progress(
                    stores.host, publication_service.Edition(*self), operation
                )
            )
        return result


def _edition_entries(
    db: sqlite3.Connection,
    edition: _Edition,
    projection: dict[str, Any],
    *,
    owner: bool,
) -> list[dict[str, object]]:
    if projection:
        entries = cast(list[dict[str, object]], projection["entries"])
        if owner:
            return entries
        # The edition can carry its kept figures to named readers without exposing
        # the author's private conversation identity.
        return [entry | {"source_session_id": None, "source_message_id": None} for entry in entries]
    if not owner or not workbench_schema.has_table(db, "note_entries"):
        return []
    retained = None if edition.note.status == "draft" else edition.version.text
    return note_assembly.read_entries(db, edition.note.idea_id, retained_text=retained)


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


def _can_read(edition: _Edition, db: sqlite3.Connection, actor: int) -> bool:
    if edition.note.owner_id == actor:
        return True
    if edition.note.status in ("draft", "in_review"):
        return False
    if edition.note.mnpi_label == "public":
        return True
    return _has_scope_grants(db, actor, edition.version.issuers)


def _can_read_edition(edition: _Edition, stores: NoteStores, actor: int) -> bool:
    operation = notes.publication_operation(stores.iq, edition.note.idea_id)
    return _can_read(edition, stores.host, actor) and notes.publication_visible(
        stores.host,
        edition.note,
        edition.version.issuers,
        notes.PublicationReader(actor, stores.outside),
        operation,
    )


def _has_scope_grants(db: sqlite3.Connection, actor: int, issuers: tuple[str, ...]) -> bool:
    for key in issuers:
        canonical = entitlements.canonical_issuer_id(key)
        if canonical is None:
            return False
        grant = entitlements.get_entitlement_for_issuer(db, canonical, actor)
        if grant is None or grant.issuer_id != canonical:
            return False
    return bool(issuers)


def handle_notes_list_get(
    principal: Account | None, *, stores: NoteStores, issuer_id: str | None = None
) -> Result:
    actor = _actor(principal)
    issuer = _optional_text(issuer_id)
    issuer = _issuer_id(issuer) if issuer is not None else None
    if (lookup := stores.attachments.comparison_access) is not None:
        attachments = replace(stores.attachments, comparison_access=cache(lookup))
        stores = stores._replace(attachments=attachments)
    visible = []
    for (note_id,) in stores.iq.execute("SELECT idea_id FROM research_notes ORDER BY idea_id DESC"):
        try:
            edition = _read_edition(stores.iq, note_id)
            if issuer is not None and issuer not in map(_issuer_id, edition.version.issuers):
                continue
            if _can_read_edition(edition, stores, actor.id) and _note_attachments_authorized(
                stores, note_id, actor.id
            ):
                visible.append(edition.dto(stores, actor_id=actor.id))
        except (thesis.Forbidden, thesis.NoVersion, ValueError) as error:
            _LOG.warning("Skipping invalid Research Note (%s).", type(error).__name__)
    return 200, {"notes": visible}


def handle_note_get(principal: Account | None, note_id: int, *, stores: NoteStores) -> Result:
    actor = _actor(principal)
    edition = _read_edition(stores.iq, _id(note_id))
    if not _can_read_edition(edition, stores, actor.id):
        raise refuse(404, "not_found")
    _require_attachment_access(stores, note_id, actor.id)
    return 200, edition.dto(stores, actor_id=actor.id)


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
) -> _Edition | None:
    if predecessor is None:
        return None
    prior = _read_edition(stores.iq, _id(predecessor))
    if prior.note.owner_id != actor.id:
        raise refuse(404, "not_found")
    _require_attachment_access(stores, prior.note.idea_id, actor.id)
    return prior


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
    with write_transaction(stores.iq):
        predecessor = payload.get("supersedes_id")
        prior = _revision_predecessor(stores, predecessor, actor)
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
        if prior is not None:
            _copy_edition_entries(stores.iq, prior, note_id, version_id)
        return 201, _read_edition(stores.iq, note_id).dto(stores, actor_id=actor.id)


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
    with write_transaction(stores.iq):
        edition = _read_edition(stores.iq, _id(note_id))
        if edition.note.owner_id != actor.id:
            raise refuse(404, "not_found")
        _require_attachment_access(stores, note_id, actor.id)
        if _id(payload.get("rev")) != edition.idea.rev:
            raise _revision_conflict(edition.idea.rev, edition.version.text)
        if edition.note.status != "draft" or edition.idea.state != "draft":
            raise refuse(409, "revision_conflict")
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
        with write_transaction(stores.iq):
            edition = _read_edition(stores.iq, _id(note_id))
            if edition.note.owner_id != actor.id:
                raise refuse(404, "not_found")
            _require_attachment_access(stores, note_id, actor.id)
            status = edition.note.status
            # The original revision can retry a receipt after the IQ commit.
            expected = edition.idea.rev - 1 if status == "published" else edition.idea.rev
            if _id(payload.get("rev")) != expected or status in ("superseded", "withdrawn"):
                raise refuse(409, "revision_conflict")
            verdict = _verdict(stores, edition, policy)
            if isinstance(verdict, claims.Refused):
                raise notes.PublishRefused(verdict.reasons)
            if not isinstance(verdict, claims_policy.PublishVerdict) or (
                not isinstance(verdict.digest, str) or _DIGEST.fullmatch(verdict.digest) is None
            ):
                return 422, {"error": "invalid_verdict"}
            if status != "published":
                stamp = utc_text(iq_routes._now())
                notes._supersede(stores.iq, edition.note, stamp)
                notes._set_status(stores.iq, note_id, "published", stamp)
            published = _read_edition(stores.iq, note_id)
    except notes.PublishRefused as error:
        reason, _ = error.reasons[0]
        return 422, {"error": reason}
    if not _project_publication(stores, published, actor.id):
        return 409, {"error": "revision_conflict"}
    return 200, published.dto(stores, actor_id=actor.id)


def _project_publication(stores: NoteStores, edition: _Edition, actor_id: int) -> bool:
    note, idea, version = edition
    # Keep the committed edition current until the host receipt is durable.
    with write_transaction(stores.iq):
        _require_attachment_access(stores, note.idea_id, actor_id)
        if notes._note(stores.iq, note.idea_id) != note:
            _LOG.info("Research Note changed before its publication projection.")
            return False
        with write_transaction(stores.host):
            notes._record_publication(stores.host, note, idea, version, idea.updated_at)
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
        return _publication_action(principal, note_id, stores, payload, preview_only=True)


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
        evidence_unavailable = False
        if preview_only:
            evidence_unavailable = _preview_evidence_unavailable(stores.iq, note_id, venue)
        if isinstance(payload, str):
            payload = _preview_query_payload(payload)
        request = publication_service.Request.parse(payload, _id(payload.get("rev")))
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
        redacted_status = _redacted_publication_status(stores, note_id, replayed)
        if redacted_status is not None:
            return 200, {
                "id": note_id,
                "status": edition.note.status,
                "publicationStatus": redacted_status,
                "replayed": replayed,
            }
        _require_attachment_access(stores, note_id, actor.id)
        published = _read_edition(stores.iq, note_id).dto(stores, actor_id=actor.id)
        return 200, published | {"replayed": replayed}
    except publication_service.Refused as error:
        return error.status, error.body
    except notes.PublishRefused as error:
        return 422, {"error": error.reasons[0][0]}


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
    with write_transaction(stores.iq), write_transaction(stores.host):
        edition = _read_edition(stores.iq, _id(note_id))
        if edition.note.owner_id != actor.id and (
            actor.profile_type != "admin" or not _can_read_edition(edition, stores, actor.id)
        ):
            raise refuse(404, "not_found")
        _require_attachment_access(stores, note_id, actor.id)
        if _id(payload.get("rev")) != edition.idea.rev or edition.note.status != "published":
            raise refuse(409, "revision_conflict")
        notes._set_status(stores.iq, note_id, "withdrawn", utc_text(iq_routes._now()))
        return 200, _read_edition(stores.iq, note_id).dto(stores, actor_id=actor.id)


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
    private = iq_tools_s2._resolve_ref(refs, key, include_private=True)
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
    return iq_tools_s2._resolve_ref(refs, key, include_private=False)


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
        stores.iq, _assembly_operation(actor, payload), request
    )
    return (200 if replayed else 201), dict(receipt)


def _keep_readers(
    stores: NoteStores, note_id: int, issuers: frozenset[str], authority: Authority
) -> bool:
    edition = _read_edition(stores.iq, note_id)
    # The scope-subset check already implies grants for eligible readers. A
    # revocation outside host.db can still narrow their source access.
    return not any(
        reader != edition.note.owner_id
        and issuer in issuers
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
        admitted_runs=lambda: iq_routes._library(deps.layout).runs,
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
    if method != "POST":
        raise iq_routes._method_not_allowed("POST")
    body = _payload(handler)
    if action == "publish":
        return handle_note_publish_post(actor, note_id, stores=stores, payload=body)
    return handle_note_withdraw_post(actor, note_id, stores=stores, payload=body)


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
    deps = routes.iq_chat
    access = (
        partial(iq_chat_v2.comparison_access, deps, actor_id)
        if isinstance(deps, iq_chat.Deps)
        else None
    )
    return NoteStores(iq, host, note_assembly.AccessPolicy(comparison_access=access))


def _audience_names(account_dir: Path, ids: Sequence[int]) -> list[dict[str, object]]:
    names = {account.id: account.display_name for account in iq_chat._accounts_ro(account_dir)}
    return [
        {"id": account_id, "label": name if "@" not in name else "Named reader"}
        for account_id in sorted(ids)
        if (name := names.get(account_id)) is not None and name.strip()
    ]


def _initial_attachment_access(
    stores: NoteStores, layout: Layout, actor_id: int, note_id: int
) -> bool:
    linked = note_assembly._linked_results(stores.iq, note_id)
    if not any(row["kind"] == "comparison" for row in linked):
        return _note_attachments_authorized(stores, note_id, actor_id)
    try:
        read_authority(outside=stores.outside)
        if admission.has_library_db(layout):
            admitted = admission.admitted_filter(layout)
            if not admitted.state_blocked and admitted.unreadable_stems:
                with closing(admission.open_library_ro(layout)) as db, notes._read_snapshot(db):
                    if library_store.has_unreadable_runs(db, admitted.unreadable_stems):
                        raise publication_service.Refused(422, "resolver_unavailable")
    except _RECOVERY_READ_ERRORS as error:
        _LOG.warning("Initial publication evidence check unavailable (%s).", type(error).__name__)
    return _note_attachments_authorized(stores, note_id, actor_id)


def _recovery_library(layout: Layout, outside: tuple[Path, ...]) -> iq_routes.Library:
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
                if library_store.has_unreadable_runs(db, admitted.unreadable_stems):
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
    library = _recovery_library(layout, stores.outside)
    deps = routes.iq_chat
    if isinstance(deps, iq_chat.Deps):
        stores = stores._replace(
            attachments=replace(
                stores.attachments,
                comparison_access=partial(_recovery_comparison_access, deps, actor_id, library),
            )
        )
    return _note_attachments_authorized(stores, note_id, actor_id)


def _publication_venue(
    routes: _AppRoutes,
    deps: iq_routes.Deps,
    stores: NoteStores,
    actor_id: int,
) -> publication_service.Venue:
    config = evidence_resolver.EvidenceConfig(
        deps.layout,
        routes.shared_catalog_dir,
        stores.outside,
        partial(_publication_run_hidden, deps.layout),
        lambda folder: admission.run_owner_lookup(deps.layout)(folder),
    )
    return publication_service.Venue(
        routes.publication_config,
        config,
        partial(_audience_names, deps.accounts),
        iq_routes._now,
        lambda note_id: _note_attachments_authorized(stores, note_id, actor_id),
        partial(_recovery_attachment_access, stores, routes, deps.layout, actor_id),
        partial(_initial_attachment_access, stores, deps.layout, actor_id),
    )


def _publication_run_hidden(layout: Layout, folder: str) -> bool:
    state = admission.admitted_filter(layout)
    if state.state_blocked or runs.name_key(folder) in state.unreadable_stems:
        raise StoreError("Publication run admission is unavailable.")
    return state.is_hidden(folder)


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
            if action in ("publish", "publish-preview"):
                stores = stores._replace(
                    publication=_publication_venue(routes, routes.iq, stores, actor.id)
                )
            if assembly:
                raise Reply(*_assembly_route(handler, url.path, stores, routes, note_path))
            raise Reply(*_notes_route(handler, url, stores, note_path))
    except (thesis.InvalidTransition, thesis.RevisionConflict, thesis.NoVersion):
        raise refuse(409, "revision_conflict") from None
    except thesis.InvalidValue:
        raise refuse(400, "invalid_request") from None
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Research Notes store unavailable (%s).", type(error).__name__)
        raise refuse(503, "notes_unavailable") from None
