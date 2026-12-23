"""Serve Research Notes, evidence checks, and the existing IQ HTTP routes."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import SplitResult, parse_qs

from deploy_workflow import http_base
from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import Account, utc_text, write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, claims, claims_policy, evidence, file_classifier, files
from deploy_workflow.iq import install, notes, theme_claims, thesis
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto, MnpiLabel, ResearchNoteDto

from . import admission
from . import iq as iq_routes
from . import iq_1b, iq_chat, iq_chat_v2, iq_tools_s2

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies

_NOTES = iq_routes.PREFIX + "/notes"
_EVIDENCE = iq_routes.PREFIX + "/evidence"
_NOTE_PATH = re.compile(rf"{_NOTES}/([1-9][0-9]{{0,15}})(?:/(publish|withdraw))?")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_LOG = logging.getLogger(__name__)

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


def _iq_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    note_path = _NOTE_PATH.fullmatch(url.path)
    if note_path is not None or url.path in (_NOTES, _EVIDENCE):
        _note_request(handler, url, routes, note_path)
    if url.path.startswith(iq_routes.PREFIX + "/"):
        reply = iq_routes.reply(handler, url, routes.iq, handler.account)
        if reply is not None:
            raise reply


class NoteStores(NamedTuple):
    iq: sqlite3.Connection
    host: sqlite3.Connection


class _Edition(NamedTuple):
    note: ResearchNoteDto
    idea: thesis.Idea
    version: thesis.ThesisVersion

    def dto(self) -> dict[str, object]:
        note = self.note
        key = note.snapshot_revision_id
        return {
            "id": note.idea_id,
            "rev": self.idea.rev,
            "status": note.status,
            "title": self.idea.title,
            "text": self.version.text,
            "mnpi_label": note.mnpi_label,
            "supersedes_id": note.supersedes_id,
            "snapshot_revision_id": _path_id(key) if key is not None else None,
            "snapshot_html_sha256": note.snapshot_html_sha256,
        }


def _error(status: int, code: str) -> http_base.Reply:
    return http_base.Reply(status, {"error": code})


def _actor(principal: Account | None) -> Account:
    if principal is None or principal.disabled:
        raise _error(401, "unauthorized")
    return principal


def _require_grant(actor: Account, db: sqlite3.Connection) -> None:
    if actor.profile_type != "admin" and not entitlements.has_feature(
        db, actor.id, "iq_research_notes"
    ):
        raise _error(403, "forbidden")


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    text = iq_routes._text(value, 200)
    if text is None or "\n" in text:
        raise _error(400, "invalid_request")
    return text


def _id(value: object) -> int:
    if type(value) is not int or not 0 < value < 2**53:
        raise _error(400, "invalid_request")
    return value


def _path_id(key: str) -> int | None:
    if re.fullmatch(r"[1-9][0-9]{0,15}", key) is None:
        return None
    value = int(key)
    return value if value < 2**53 else None


def _label(value: object) -> MnpiLabel:
    if value is not None and value not in ("private", "public"):
        raise _error(400, "invalid_request")
    return "private" if value == "private" else "public"


def _draft_text(payload: Mapping[str, object], key: str, limit: int) -> str:
    value = payload.get(key)
    if not isinstance(value, str):
        raise _error(400, "invalid_request")
    thesis._check_text(value, key, limit, allow_line_feed=key == "text")
    return value


def _issuer_id(key: str) -> str:
    return key.removeprefix("id:")


def _read_edition(db: sqlite3.Connection, note_id: int) -> _Edition:
    note = notes._note(db, note_id)
    if note is None:
        raise _error(404, "not_found")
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


def _issuer_access(db: sqlite3.Connection, issuer: str, actor: int, owner: int | None) -> bool:
    grant = entitlements.get_entitlement(db, issuer, actor)
    if owner is None:
        return grant is not None
    return entitlements.allows_read(
        mnpi_label="private",
        issuer_id=issuer,
        owner_id=owner,
        actor_id=actor,
        entitlement=grant,
    )


def _can_read(edition: _Edition, db: sqlite3.Connection, actor: int) -> bool:
    if edition.note.mnpi_label == "public" or edition.note.owner_id == actor:
        return True
    issuers = edition.version.issuers
    return bool(issuers) and all(
        _issuer_access(db, _issuer_id(key), actor, edition.note.owner_id) for key in issuers
    )


def handle_notes_list_get(
    principal: Account | None, *, stores: NoteStores, issuer_id: str | None = None
) -> Result:
    actor = _actor(principal)
    issuer = _optional_text(issuer_id)
    issuer = _issuer_id(issuer) if issuer is not None else None
    visible = []
    for (note_id,) in stores.iq.execute("SELECT idea_id FROM research_notes ORDER BY idea_id DESC"):
        edition = _read_edition(stores.iq, note_id)
        if issuer is not None and issuer not in map(_issuer_id, edition.version.issuers):
            continue
        if _can_read(edition, stores.host, actor.id):
            visible.append(edition.dto())
    return 200, {"notes": visible}


def handle_note_get(
    principal: Account | None, note_id: int, *, stores: NoteStores
) -> Result:
    actor = _actor(principal)
    edition = _read_edition(stores.iq, _id(note_id))
    if not _can_read(edition, stores.host, actor.id):
        raise _error(403, "forbidden")
    return 200, edition.dto()


def _snapshot_link(
    db: sqlite3.Connection, key: int | str | None, digest: object, actor: int
) -> DelivRevisionDto | None:
    if key is None and digest is None:
        return None
    if key is None or not isinstance(digest, str) or _DIGEST.fullmatch(digest) is None:
        raise _error(400, "invalid_request")
    revision = entitlements.get_revision(db, str(key))
    if revision is None or not entitlements.can_read_private(db, revision, actor):
        raise _error(403, "forbidden")
    if revision.state != "published" or revision.html_sha256 != digest:
        raise _error(422, "provenance_mismatch")
    return revision


def _scope(
    prior: _Edition | None, issuer: str | None, link: DelivRevisionDto | None, actor: int
) -> tuple[str, ...]:
    if prior is not None:
        if prior.note.owner_id != actor:
            raise _error(403, "forbidden")
        if prior.note.status not in ("published", "withdrawn"):
            raise _error(409, "revision_conflict")
    issuers = prior.version.issuers if prior else ()
    keys = tuple(map(_issuer_id, issuers))
    if issuer is not None and keys and _issuer_id(issuer) not in keys:
        raise _error(422, "provenance_mismatch")
    issuers = issuers or ((_issuer_id(issuer),) if issuer is not None else ())
    if link is not None and issuers and link.issuer_id not in map(_issuer_id, issuers):
        raise _error(422, "provenance_mismatch")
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
) -> None:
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


def handle_notes_create_post(
    principal: Account | None, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    label = _label(payload.get("mnpi_label"))
    title, text = _draft_text(payload, "title", 200), _draft_text(payload, "text", 20_000)
    issuer = _optional_text(payload.get("issuer_id"))
    snapshot = payload.get("snapshot_revision_id")
    link = _snapshot_link(
        stores.host,
        _id(snapshot) if snapshot is not None else None,
        payload.get("snapshot_html_sha256"),
        actor.id,
    )
    stamp = utc_text(iq_routes._now())
    with write_transaction(stores.iq):
        predecessor = payload.get("supersedes_id")
        prior = _read_edition(stores.iq, _id(predecessor)) if predecessor is not None else None
        issuers = _scope(prior, issuer, link, actor.id)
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
        _append_version(stores.iq, thesis.idea(stores.iq, note_id), text, issuers)
        return 201, _read_edition(stores.iq, note_id).dto()


def _require_revision(edition: _Edition, payload: Mapping[str, object]) -> None:
    if edition.idea.rev != _id(payload.get("rev")):
        raise _error(409, "revision_conflict")


def _raise_label(db: sqlite3.Connection, note_id: int, now: datetime) -> None:
    row = db.execute("SELECT id FROM sessions WHERE idea_id = ? LIMIT 1", (note_id,)).fetchone()
    if row is not None:
        chat.raise_label(db, row[0], now=now)
    else:
        db.execute("UPDATE research_notes SET mnpi_label = 'private' WHERE idea_id = ?", (note_id,))


def handle_note_patch(
    principal: Account | None, note_id: int, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    now = iq_routes._now()
    with write_transaction(stores.iq):
        edition = _read_edition(stores.iq, _id(note_id))
        if edition.note.owner_id != actor.id:
            raise _error(403, "forbidden")
        _require_revision(edition, payload)
        if edition.note.status != "draft" or edition.idea.state != "draft":
            raise _error(409, "revision_conflict")
        title = _draft_text(payload, "title", 200) if "title" in payload else edition.idea.title
        text = _draft_text(payload, "text", 20_000) if "text" in payload else edition.version.text
        label = _label(payload.get("mnpi_label", edition.note.mnpi_label))
        if edition.note.mnpi_label == "private" and label != "private":
            raise _error(422, "mnpi_breach")
        idea = thesis.set_title(
            stores.iq, note_id, rev=edition.idea.rev, actor_id=actor.id, title=title, now=now
        )
        # Keep the same version (and its provenance) if only title or access changed.
        if text != edition.version.text:
            _append_version(stores.iq, idea, text, edition.version.issuers)
        if label == "private" and edition.note.mnpi_label == "public":
            _raise_label(stores.iq, note_id, now)
        stores.iq.execute(
            "UPDATE research_notes SET updated_at = ? WHERE idea_id = ?", (idea.updated_at, note_id)
        )
        return 200, _read_edition(stores.iq, note_id).dto()


class PublicationPolicy(NamedTuple):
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


def _require_publish_revision(edition: _Edition, payload: Mapping[str, object]) -> None:
    # Retry a committed publication if writing the host receipt failed after the IQ commit.
    rev = _id(payload.get("rev"))
    expected = edition.idea.rev - 1 if edition.note.status == "published" else edition.idea.rev
    if rev != expected or edition.note.status not in ("draft", "in_review", "published"):
        raise _error(409, "revision_conflict")


def handle_note_publish_post(
    principal: Account | None,
    note_id: int,
    *,
    stores: NoteStores,
    payload: Mapping[str, object],
    publication: PublicationPolicy = PublicationPolicy(),
) -> Result:
    actor = _actor(principal)
    _require_grant(actor, stores.host)
    now = iq_routes._now()
    try:
        with write_transaction(stores.iq):
            edition = _read_edition(stores.iq, _id(note_id))
            if edition.note.owner_id != actor.id:
                raise _error(403, "forbidden")
            _require_publish_revision(edition, payload)
            verdict = _verdict(stores, edition, publication)
            if isinstance(verdict, claims.Refused):
                raise notes.PublishRefused(verdict.reasons)
            if edition.note.status != "published":
                stamp = utc_text(now)
                notes._supersede(stores.iq, edition.note, stamp)
                notes._set_status(stores.iq, note_id, "published", stamp)
            published = _read_edition(stores.iq, note_id)
        _project_publication(stores, published, verdict, now)
    except notes.PublishRefused as error:
        reason, _ = error.reasons[0]
        return 422, {"error": reason}
    return 200, published.dto()


def _project_publication(
    stores: NoteStores, edition: _Edition, verdict: claims_policy.PublishVerdict, now: datetime
) -> None:
    note, idea, version = edition
    if version.issuers:
        try:
            notes.publish(
                stores.iq, stores.host, note.idea_id, verdict, actor_id=note.owner_id, now=now
            )
            return
        except thesis.InvalidTransition:
            _LOG.info("Research Note retired before its publication projection.")
    with write_transaction(stores.host):
        notes._record_publication(stores.host, note, idea, version, idea.updated_at)


def handle_note_withdraw_post(
    principal: Account | None, note_id: int, *, stores: NoteStores, payload: Mapping[str, object]
) -> Result:
    actor = _actor(principal)
    with write_transaction(stores.iq):
        edition = _read_edition(stores.iq, _id(note_id))
        if (edition.note.owner_id != actor.id and actor.profile_type != "admin") or not _can_read(
            edition, stores.host, actor.id
        ):
            raise _error(403, "forbidden")
        _require_revision(edition, payload)
        if edition.note.status != "published":
            raise _error(409, "revision_conflict")
        notes._set_status(stores.iq, note_id, "withdrawn", utc_text(iq_routes._now()))
        return 200, _read_edition(stores.iq, note_id).dto()


def _evidence_run(db: sqlite3.Connection, ref: RunRef | None) -> evidence.EvidenceRun | None:
    if ref is None:
        return None
    payload = library_store.get_run_payload(db, ref.folder)
    run = payload.get("run") if payload else None
    if not isinstance(run, dict):
        return None
    raw = run.get("instruments")
    instruments = (
        tuple(value for value in raw if iq_tools_s2._txt(value)) or None
        if isinstance(raw, (tuple, list))
        else None
    )
    txt = iq_tools_s2._txt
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
        if host is not None and private.issuer_id:
            try:
                with closing(
                    entitlements.open_host_private(host, shared_root=layout.root, read_only=True)
                ) as db:
                    if _issuer_access(db, private.issuer_id, actor, None):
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
        raise _error(400, "invalid_request")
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
            raise _error(409, "library_unavailable")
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


def _notes_route(
    handler: _SignalReplies, url: SplitResult, stores: NoteStores, note_path: re.Match[str] | None
) -> Result:
    actor, method = handler.account, handler.command
    if note_path is None:
        if method == "GET":
            issuers = parse_qs(url.query, keep_blank_values=True).get("issuer_id", [])
            if len(issuers) > 1:
                raise _error(400, "invalid_request")
            return handle_notes_list_get(actor, stores=stores, issuer_id=next(iter(issuers), None))
        if method == "POST":
            return handle_notes_create_post(actor, stores=stores, payload=_payload(handler))
        raise iq_routes._method_not_allowed("GET, POST")
    note_id = _path_id(note_path[1])
    if note_id is None:
        raise _error(404, "not_found")
    action = note_path[2]
    if action:
        if method != "POST":
            raise iq_routes._method_not_allowed("POST")
        write = handle_note_publish_post if action == "publish" else handle_note_withdraw_post
        return write(actor, note_id, stores=stores, payload=_payload(handler))
    if method == "GET":
        return handle_note_get(actor, note_id, stores=stores)
    if method == "PATCH":
        return handle_note_patch(actor, note_id, stores=stores, payload=_payload(handler))
    raise iq_routes._method_not_allowed("GET, PATCH")


def _note_request(
    handler: _SignalReplies, url: SplitResult, routes: _AppRoutes, note_path: re.Match[str] | None
) -> None:
    actor = _actor(handler.account if handler.auth_routes is not None else None)
    configured = routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
    if url.path == _EVIDENCE:
        if handler.command != "POST":
            raise iq_routes._method_not_allowed("POST")
        raise http_base.Reply(
            *handle_evidence_check_post(
                actor,
                layout=handler._layout,
                host_private_dir=configured,
                payload=_payload(handler),
            )
        )
    if handler.command != "GET" and routes.preview:
        raise _error(403, "forbidden")
    if not isinstance(routes.iq, iq_routes.Deps):
        raise _error(409, "iq_unavailable")
    host = configured or routes.iq.accounts
    read_only = handler.command == "GET"
    try:
        with (
            install.connect(routes.iq.accounts / iq_store.FILE, "ro" if read_only else "rw") as iq,
            closing(
                entitlements.open_host_private(
                    host, shared_root=handler._layout.root, read_only=read_only
                )
            ) as db,
        ):
            if read_only:
                iq.execute("BEGIN")
            raise http_base.Reply(*_notes_route(handler, url, NoteStores(iq, db), note_path))
    except (thesis.InvalidTransition, thesis.RevisionConflict, thesis.NoVersion):
        raise _error(409, "revision_conflict") from None
    except thesis.InvalidValue:
        raise _error(400, "invalid_request") from None
    except (StoreError, sqlite3.OperationalError, OSError) as error:
        _LOG.warning("Research Notes store unavailable (%s).", type(error).__name__)
        raise _error(503, "notes_unavailable") from None
