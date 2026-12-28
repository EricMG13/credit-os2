"""Resolve immutable note editions and evaluate current rights for each recipient."""

import json
import logging
import sqlite3
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict, cast

from deploy_workflow.accounts import entitlements
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import (
    claims,
    evidence_resolver,
    inputs,
    note_assembly,
    notes,
    signal_carry,
    theme_claims,
    thesis,
)
from deploy_workflow.iq.publication_service import Edition, Refused, _entry_rows
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto, ResearchNoteDto

_LOG = logging.getLogger(__name__)
_LICENCE_FIELDS = (
    "ai_allowed",
    "share_excerpts",
    "redistribute_allowed",
    "export_allowed",
    "login_only",
)
_READ_ERRORS = (StoreError, sqlite3.Error, OSError, library_store.LibraryStoreError)


class Rights(TypedDict):
    display: bool
    process: bool
    quote: bool
    redistribute: bool
    export: bool


class Component(Rights):
    componentId: str
    kind: str
    reasons: list[str]


class ComponentRights(Rights):
    components: list[Component]


class EditionContent(TypedDict):
    text: str
    claims: list[dict[str, Any]]
    entries: list[dict[str, Any]]
    authorLabel: str
    pins: list[dict[str, str]]
    omittedOperations: list[dict[str, str]]


@dataclass(frozen=True)
class RightsContext:
    iq: sqlite3.Connection
    host: sqlite3.Connection
    evidence: evidence_resolver.EvidenceConfig
    attachments_authorized: Callable[[int, int], bool]


def attachments_authorized(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    note_id: int,
    actor_id: int,
    *,
    policy: note_assembly.AccessPolicy,
) -> bool:
    try:
        note_assembly.authorize_note_attachments(
            iq, note_id, policy, host_db=host, actor_id=actor_id
        )
    except note_assembly.NotFound:
        return False
    return True


def _edition_material(
    iq: sqlite3.Connection, edition: Edition, operation: sqlite3.Row
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    if operation["eligible_rows_only"]:
        projection = json.loads(operation["projection_json"])
        return projection["text"], projection["claims"], projection["entries"]
    claims_data = [
        claims._claim_body_v2(saved.claim) for saved in theme_claims.read(iq, edition.version.id)
    ]
    return edition.version.text, claims_data, _entry_rows(iq, edition)


def edition_content(
    iq: sqlite3.Connection, edition: Edition, operation: sqlite3.Row, author_label: str
) -> EditionContent:
    text, claims_data, entries = _edition_material(iq, edition, operation)
    return {
        "text": text,
        "claims": claims_data,
        "entries": entries,
        "authorLabel": author_label,
        "pins": json.loads(operation["pins_json"]),
        "omittedOperations": json.loads(operation["omissions_json"]),
    }


def frozen_author_label(iq: sqlite3.Connection, note_id: int) -> str | None:
    row = iq.execute("SELECT author_label FROM pub_edition_meta WHERE note_id=?", (note_id,))
    saved = row.fetchone()
    return str(saved[0]) if saved is not None else None


def _component(
    component_id: str, kind: str, reason: str | None = None, *, private: bool = False
) -> Component:
    allowed = reason is None
    return {
        "componentId": component_id,
        "kind": kind,
        "display": allowed,
        "process": allowed,
        "quote": allowed,
        "redistribute": allowed and not private,
        "export": allowed and not private,
        "reasons": [reason] if reason else ["private_mnpi_restriction"] if private else [],
    }


def _aggregate(components: list[Component]) -> ComponentRights:
    return {
        "display": all(item["display"] for item in components),
        "process": all(item["process"] for item in components),
        "quote": all(item["quote"] for item in components),
        "redistribute": all(item["redistribute"] for item in components),
        "export": all(item["export"] for item in components),
        "components": components,
    }


def _denied(reason: str) -> ComponentRights:
    return _aggregate([_component("edition", "note", reason)])


def _registry(host: sqlite3.Connection) -> dict[str, Any] | None:
    row = host.execute(
        "SELECT value_json FROM adm_settings WHERE key = 'iq_source_licences'"
    ).fetchone()
    if row is None:
        return {}
    try:
        result = json.loads(row[0])
    except (ValueError, TypeError):
        return None
    return result if isinstance(result, dict) else None


def _licence_rights(component: Component, entry: object) -> Component:
    if _is_revoked(entry):
        return _component(component["componentId"], component["kind"], "source_access_revoked")
    if not isinstance(entry, dict) or any(
        type(entry.get(key)) is not bool for key in _LICENCE_FIELDS
    ):
        component.update({"process": False, "quote": False, "redistribute": False, "export": False})
        component["reasons"].append("unknown_source_licence")
        return component

    quote = entry["share_excerpts"] and not entry["login_only"]
    flags = {
        "process": entry["ai_allowed"],
        "quote": quote,
        "redistribute": entry["redistribute_allowed"],
        "export": entry["export_allowed"] and quote,
    }
    component["process"] &= flags["process"]
    component["quote"] &= flags["quote"]
    component["redistribute"] &= flags["redistribute"]
    component["export"] &= flags["export"]
    component["reasons"].extend(
        f"source_licence_no_{key}" for key, value in flags.items() if not value
    )
    return component


def _run_components(
    ctx: RightsContext, operation: sqlite3.Row
) -> dict[str, evidence_resolver.Run | None]:
    pins = json.loads(operation["pins_json"])
    if not pins:
        return {}
    config = ctx.evidence
    try:
        with (
            closing(library_store.open_db(config.layout.engine / "library", read_only=True)) as db,
            notes._read_snapshot(db),
        ):
            return {
                pin["run_id"]: evidence_resolver._live_run(
                    config, db, claims.PinnedRun(pin["run_id"], pin["digest"])
                )
                for pin in pins
            }
    except _READ_ERRORS as error:
        _LOG.warning("Edition run seal unavailable (%s).", type(error).__name__)
        return {pin["run_id"]: None for pin in pins}


def _operation_entries(
    iq: sqlite3.Connection, edition: Edition, operation: sqlite3.Row
) -> list[dict[str, Any]]:
    if operation["eligible_rows_only"]:
        return cast(list[dict[str, Any]], json.loads(operation["projection_json"])["entries"])
    return _entry_rows(iq, edition)


def _retained_signal(
    iq: sqlite3.Connection, note_id: int, entries: Sequence[dict[str, Any]]
) -> tuple[signal_carry.Carried, ...]:
    holders: set[signal_carry.Holder] = set()
    if (bound := note_assembly.read_binding(iq, note_id)) is not None:
        holders.add(signal_carry.Holder("session", bound))
    for entry in entries:
        if isinstance(sid := entry.get("source_session_id"), str):
            holders.add(signal_carry.Holder("session", sid))
        if type(mid := entry.get("source_message_id")) is int:
            holders.add(signal_carry.Holder("message", mid))
    return signal_carry.carried(iq, holders)


def _signal_withhold(
    config: evidence_resolver.EvidenceConfig,
    sources: tuple[signal_carry.Carried, ...],
    *,
    require_store: bool = False,
) -> signal_carry.Withhold | None:
    if not sources:
        return None
    root = config.layout.root
    if not require_store:
        try:
            (root / "signal" / "signal.db").lstat()
        except FileNotFoundError:
            return None
        except OSError as error:
            _LOG.warning("Edition Signal store unavailable (%s).", type(error).__name__)
            return signal_carry.Withhold(signal_carry.CAUSE, confirmed=False)
    outcome = signal_carry.before_release(root, sources)
    return outcome if isinstance(outcome, signal_carry.Withhold) else None


def _is_revoked(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get("revoked") is True


def _signal_licence(registry: dict[str, Any], source: signal_carry.Carried) -> object:
    default = registry.get(f"signal:{source.source_kind}")
    specific = registry.get(f"signal_id:{source.source_id}", default)
    return default if _is_revoked(default) else specific


def publication_sources_available(
    context: tuple[sqlite3.Connection, sqlite3.Connection, evidence_resolver.EvidenceConfig | None],
    note_id: int,
    entries: Sequence[dict[str, Any]],
    folders: Collection[str],
    *,
    recovery: bool = False,
) -> bool:
    """Check live sources, or admit only source-independent editions without evidence."""
    iq, host, evidence = context
    try:
        registry = _registry(host) or {}
        if any(_is_revoked(registry.get(f"run:{folder}")) for folder in folders):
            return False
        sources = _retained_signal(iq, note_id, entries)
        if any(_is_revoked(_signal_licence(registry, source)) for source in sources):
            return False
        if evidence is None:
            return not folders and not sources
        outcome = _signal_withhold(evidence, sources, require_store=recovery)
        if outcome is not None:
            if recovery and not outcome.confirmed:
                raise Refused(422, "resolver_unavailable")
            return False
        return True
    except _READ_ERRORS as error:
        _LOG.warning("Publication source access unavailable (%s).", type(error).__name__)
        if recovery:
            raise Refused(422, "resolver_unavailable") from error
        return False


def committed_sources_available(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    edition: Edition,
    operation: sqlite3.Row,
    *,
    evidence: evidence_resolver.EvidenceConfig,
) -> bool:
    return publication_sources_available(
        (iq, host, evidence),
        edition.note.idea_id,
        _operation_entries(iq, edition, operation),
        tuple(pin["run_id"] for pin in json.loads(operation["pins_json"])),
        recovery=True,
    )


def _listed_edition(iq: sqlite3.Connection, note: ResearchNoteDto) -> Edition | None:
    version = thesis.latest_version(iq, note.idea_id)
    if version is None:
        return None
    idea = thesis.idea(iq, note.idea_id)
    return Edition(note, idea, version) if idea.owner_id == note.owner_id else None


def listed_source_display(
    ctx: RightsContext, recipient_id: int | None, note: ResearchNoteDto, operation: sqlite3.Row
) -> bool:
    edition = _listed_edition(ctx.iq, note)
    if recipient_id is None or edition is None:
        return False
    return source_rights(ctx, edition, operation, recipient_id=recipient_id)["display"]


def source_independent(
    iq: sqlite3.Connection, host: sqlite3.Connection, note: ResearchNoteDto, operation: sqlite3.Row
) -> bool:
    try:
        if note.snapshot_revision_id is not None or json.loads(operation["pins_json"]) != []:
            return False
        edition = _listed_edition(iq, note)
        return edition is not None and publication_sources_available(
            (iq, host, None), note.idea_id, _operation_entries(iq, edition, operation), ()
        )
    except (ValueError, LookupError, TypeError) as error:
        _LOG.warning("Invalid edition sources (%s).", type(error).__name__)
        return False


def _linked_snapshot(host: sqlite3.Connection, note: ResearchNoteDto) -> DelivRevisionDto | None:
    if note.snapshot_revision_id is None:
        return None
    revision = entitlements.get_revision(host, note.snapshot_revision_id)
    if (
        revision is not None
        and revision.state == "published"
        and revision.html_sha256 == note.snapshot_html_sha256
    ):
        return revision
    return None


def snapshot_access_allowed(
    host: sqlite3.Connection, note: ResearchNoteDto, recipient_id: int, *, outside: tuple[Path, ...]
) -> bool:
    if note.snapshot_revision_id is None:
        return True
    try:
        revision = _linked_snapshot(host, note)
        if revision is None:
            return False
        if revision.mnpi_label != "private":
            return True
        authority = read_authority(outside=outside)
        return evidence_resolver.private_readers(
            host, authority, revision.issuer_id, revision.owner_id, (recipient_id,)
        )
    except (*_READ_ERRORS, ValueError) as error:
        _LOG.warning("Edition Snapshot access unavailable (%s).", type(error).__name__)
        return False


def _claim_run_folder(claim: Mapping[str, Any]) -> str | None:
    run = claim.get("run")
    folder = run.get("run_id") if isinstance(run, dict) else None
    folder = folder or claim.get("run_id") or claim.get("source_run")
    return folder if isinstance(folder, str) and folder else None


def _persisted_comparison_pins(entries: list[dict[str, Any]]) -> Iterable[tuple[str | None, str]]:
    for entry in entries:
        if not isinstance(entry, dict):
            raise TypeError("Invalid edition entry.")
        result = entry.get("typed_result")
        if result is None or result["kind"] != "comparison":
            continue
        for pin in result["sourcePins"]:
            if not isinstance(pin, dict):
                raise TypeError("Invalid comparison run pin.")
            folder, issuer = pin.get("folder"), pin["issuerKey"]
            if folder is not None and not isinstance(folder, str):
                raise ValueError("Invalid comparison run folder.")
            if not isinstance(issuer, str) or not issuer:
                raise ValueError("Invalid comparison issuer.")
            yield folder, issuer


def _persisted_issuer_scope(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    edition: Edition,
    operation: sqlite3.Row,
    recipient_id: int,
) -> tuple[set[str], dict[str, set[str]]]:
    _, claims_data, entries = _edition_material(iq, edition, operation)
    if not isinstance(claims_data, list) or not isinstance(entries, list):
        raise TypeError("Invalid edition evidence.")
    issuers: set[str] = set()
    run_issuers: dict[str, set[str]] = {}
    for claim in claims_data:
        if not isinstance(claim, dict):
            raise TypeError("Invalid edition claim.")
        if isinstance(issuer := claim.get("issuer_id") or claim.get("issuer"), str) and issuer:
            issuers.add(issuer)
            if claim_folder := _claim_run_folder(claim):
                run_issuers.setdefault(claim_folder, set()).add(issuer)
    for folder, issuer in _persisted_comparison_pins(entries):
        issuers.add(issuer)
        if folder:
            run_issuers.setdefault(folder, set()).add(issuer)
    if edition.note.snapshot_revision_id is not None:
        revision = _linked_snapshot(host, edition.note)
        if revision is None:
            raise ValueError("Linked snapshot unavailable.")
        issuers.add(revision.issuer_id)
        if revision.run_folder:
            run_issuers.setdefault(revision.run_folder, set()).add(revision.issuer_id)
    scope = edition.version.issuers
    if edition.note.mnpi_label != "public" and recipient_id == edition.note.owner_id:
        scope = notes._author_publication_issuers(edition.note, scope, operation)
    return issuers.union(scope), run_issuers


def _governance_pins(operation: sqlite3.Row) -> list[tuple[str, str]]:
    raw = json.loads(operation["pins_json"])
    if not isinstance(raw, list):
        raise TypeError("Invalid edition run pins.")
    pins = []
    for pin in raw:
        folder, digest = pin["run_id"], pin["digest"]
        if not isinstance(folder, str) or not folder or not isinstance(digest, str) or not digest:
            raise ValueError("Invalid edition run pin.")
        pins.append((folder, digest))
    return pins


def _indexed_pin_issuers(
    evidence: evidence_resolver.EvidenceConfig, pins: Sequence[tuple[str, str]]
) -> dict[tuple[str, str], str | None]:
    """Return digest-matched pins, with None for verified public runs."""
    indexed: dict[tuple[str, str], str | None] = {}
    directory = evidence.layout.engine / "library"
    try:
        with (
            closing(library_store.open_db(directory, read_only=True)) as db,
            notes._read_snapshot(db),
        ):
            meta = library_store.read_meta(db)
            marker = meta.get("case_kind_checked_by")
            checked = bool(marker) and marker == meta.get("publisher_code_digest")
            for folder, digest in pins:
                record = library_store.get_run_row(db, folder)
                if record is None or record["manifest_sha256"] != digest:
                    continue
                private = inputs.label_for(record["case_kind"], checked=checked) == "private"
                indexed[folder, digest] = (
                    str(record["issuer_id"] or record["issuer_key"]) if private else None
                )
    except _READ_ERRORS as error:
        _LOG.warning("Edition library index unavailable for governance (%s).", type(error).__name__)
        return {}
    return indexed


def private_runs_access_allowed(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    edition: Edition,
    operation: sqlite3.Row | None,
    evidence: evidence_resolver.EvidenceConfig | None,
    recipient_id: int,
) -> bool:
    """Check governance access independently of release seals and source licences."""
    if operation is None:
        return True
    try:
        pins = _governance_pins(operation)
        if evidence is None:
            return False
        iq, host = stores
        authority = read_authority(outside=evidence.outside)
        if edition.note.mnpi_label == "public":
            persisted, _ = _persisted_issuer_scope(iq, host, edition, operation, recipient_id)
            return not _revoked(authority, recipient_id, persisted)
        indexed = _indexed_pin_issuers(evidence, pins) if pins else {}
        checks = {
            (issuer, evidence.owner_of(folder))
            for (folder, _), issuer in indexed.items()
            if issuer is not None
        }
        if missing := set(pins).difference(indexed):
            persisted, run_issuers = _persisted_issuer_scope(
                iq, host, edition, operation, recipient_id
            )
            if not persisted:
                return False
            for folder, _ in missing:
                owner = evidence.owner_of(folder)
                checks.update((issuer, owner) for issuer in run_issuers.get(folder, persisted))
        return all(
            evidence_resolver.private_readers(host, authority, issuer, owner, (recipient_id,))
            for issuer, owner in checks
        )
    except (*_READ_ERRORS, ValueError, KeyError, TypeError) as error:
        _LOG.warning("Edition pinned-run access unavailable (%s).", type(error).__name__)
        return False


def _private_scope(
    ctx: RightsContext, edition: Edition, operation: sqlite3.Row, recipient_id: int
) -> dict[str, list[tuple[str, int | None]]] | None:
    note = edition.note
    scope: dict[str, list[tuple[str, int | None]]] = {}
    if note.mnpi_label == "private":
        issuers = edition.version.issuers
        if recipient_id == note.owner_id:
            issuers = notes._author_publication_issuers(note, issuers, operation)
        scope["edition"] = [(issuer, note.owner_id) for issuer in issuers]
    if note.snapshot_revision_id is not None:
        revision = _linked_snapshot(ctx.host, note)
        if revision is None:
            return None
        if revision.mnpi_label == "private":
            scope.setdefault("edition", []).append((revision.issuer_id, revision.owner_id))
    return scope


def _private_denied(
    ctx: RightsContext,
    authority: Authority,
    recipient_id: int,
    scope: dict[str, list[tuple[str, int | None]]],
    edition: Edition,
) -> bool:
    if scope and not any(scope.values()) and recipient_id != edition.note.owner_id:
        return True
    return any(
        not evidence_resolver.private_readers(ctx.host, authority, issuer, owner, (recipient_id,))
        for issuers in scope.values()
        for issuer, owner in issuers
    )


def _components(
    runs: dict[str, evidence_resolver.Run],
    sources: tuple[signal_carry.Carried, ...],
    registry: dict[str, Any] | None,
    private: bool,
) -> list[Component]:
    result: list[Component] = []
    for folder, run in runs.items():
        key = f"run:{folder}"
        component = _component(key, "pinned_run", private=private or run.private)
        if registry is None or key in registry:
            component = _licence_rights(component, None if registry is None else registry[key])
        result.append(component)
    for source in sources:
        key = f"signal_id:{source.source_id}"
        entry = None if registry is None else _signal_licence(registry, source)
        result.append(_licence_rights(_component(key, "signal_source", private=private), entry))
    if not result:
        result.append(_component("edition", "note", private=private))
    return result


def _run_rights(
    ctx: RightsContext,
    edition: Edition,
    operation: sqlite3.Row,
    authority: Authority,
    recipient_id: int,
) -> ComponentRights:
    indexed = _run_components(ctx, operation)
    unavailable = [
        _component(f"run:{folder}", "pinned_run", "source_seal_unavailable")
        for folder, run in indexed.items()
        if run is None
    ]
    if unavailable:
        return _aggregate(unavailable)
    runs = cast(dict[str, evidence_resolver.Run], indexed)
    if _revoked(authority, recipient_id, tuple(run.issuer for run in runs.values())):
        return _denied("authority_revoked")
    scope = _private_scope(ctx, edition, operation, recipient_id)
    if scope is None:
        return _denied("source_access_revoked")
    scope.update(
        (folder, [(run.issuer, run.owner_id)]) for folder, run in runs.items() if run.private
    )
    if _private_denied(ctx, authority, recipient_id, scope, edition):
        return _denied("private_entitlement_missing")
    entries = _operation_entries(ctx.iq, edition, operation)
    sources = _retained_signal(ctx.iq, edition.note.idea_id, entries)
    if _signal_withhold(ctx.evidence, sources) is not None:
        return _denied("source_access_revoked")
    return _aggregate(_components(runs, sources, _registry(ctx.host), bool(scope)))


def _revoked(authority: Authority, recipient_id: int, issuers: Iterable[str]) -> bool:
    revoked = authority.revoked_issuers(recipient_id)
    return any(issuer_grant_key(issuer) in revoked for issuer in issuers)


def author_source_revoked(
    edition: Edition, projection: Mapping[str, Any], resolver: evidence_resolver.Resolver
) -> bool:
    retained = notes._retained_publication_issuers(
        edition.note, edition.version.issuers, projection
    )
    pinned = (run.issuer for run in resolver.runs.values() if run is not None)
    issuers = (*retained, *pinned)
    if not issuers:
        return False
    authority = read_authority(outside=resolver.config.outside)
    return _revoked(authority, edition.note.owner_id, issuers)


def source_rights(
    ctx: RightsContext, edition: Edition, operation: sqlite3.Row, *, recipient_id: int
) -> ComponentRights:
    """Check source access for both live and historical editions."""
    try:
        authority = read_authority(outside=ctx.evidence.outside)
    except AuthorityUnavailableError:
        return _denied("authority_unavailable")
    try:
        issuers = edition.version.issuers
        if recipient_id == edition.note.owner_id:
            issuers = notes._author_publication_issuers(edition.note, issuers, operation)
        if _revoked(authority, recipient_id, issuers):
            return _denied("authority_revoked")
        # A failed seal has its own reason even when the attachment projection fails too.
        rights = _run_rights(ctx, edition, operation, authority, recipient_id)
        if not rights["display"] or ctx.attachments_authorized(edition.note.idea_id, recipient_id):
            return rights
    except (*_READ_ERRORS, ValueError, KeyError, TypeError) as error:
        _LOG.warning("Edition source access unavailable (%s).", type(error).__name__)
    return _denied("source_access_revoked")


def evaluate_rights(
    ctx: RightsContext, edition: Edition, operation: sqlite3.Row, *, recipient_id: int
) -> ComponentRights:
    note = edition.note
    if note.status != "published" or (
        notes.publication_delivery(ctx.host, note.idea_id, operation) != "published"
    ):
        return _denied("edition_not_live")
    if recipient_id != note.owner_id and recipient_id not in json.loads(operation["audience_json"]):
        return _denied("recipient_not_in_audience")
    return source_rights(ctx, edition, operation, recipient_id=recipient_id)
