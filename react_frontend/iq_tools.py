"""IQ read-only library snapshot, run pinning, and issuer lookup tools."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from deploy_workflow import analysis_projection, docx_text, html_text, pptx_text
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.watchlists import Forbidden, WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import files, inputs, runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Cite, Label, Labelled, Pin
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.inputs import RunRef
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)

from . import admission, coverage, iq_topics

NOT_PINNED = "That run is not pinned to this chat."
NO_TEXT = "That file type cannot be read as text."
FILE_NOT_FOUND = "That file is not attached to this chat."
ALLOWED: Final[tuple[str, ...]] = (
    "find_issuer",
    "run_findings",
    "run_figures",
    "search_evidence",
    "topic_inputs",
    "my_watchlists",
    "read_attached_file",
)

_LOG = logging.getLogger(__name__)
_LIBRARY_UNAVAILABLE = "The library cannot be read right now."
_TOPIC_UNAVAILABLE = "Topic inputs cannot be read right now."
_WATCHLISTS_UNAVAILABLE = "Your account cannot read watchlists right now."
_FILES_UNAVAILABLE = "Attached files cannot be read right now."
_UTF8_TEXT_SUFFIXES = frozenset(
    {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".log"}
)
_SUPPORTED_SUFFIXES = _UTF8_TEXT_SUFFIXES | frozenset(
    {".docx", ".pptx", ".html", ".htm", ".xlsx", ".pdf"}
)
_IO_FILE_ERRORS = (files.DamagedFile, EOFError, OSError, UnicodeDecodeError, ValueError)
_PARSE_FILE_ERRORS = (RecursionError, RuntimeError, SyntaxError, zipfile.BadZipFile, zlib.error)
_UNREADABLE_FILE = _IO_FILE_ERRORS + _PARSE_FILE_ERRORS
_WATCHLIST_ERRORS = (Forbidden, ValueError, sqlite3.Error, OSError, OverflowError)


def _obj_schema(props: Mapping[str, Any], *required: str) -> dict[str, Any]:
    req: dict[str, Any] = {"required": list(required)} if required else {}
    return req | {"type": "object", "properties": dict(props), "additionalProperties": False}


_NO_ARGS = _obj_schema({})
_MAX_QUERY_LENGTH = 200
_EVIDENCE_LIMIT = 200
_EVIDENCE_SCAN_LIMIT = 1000
_EV_HEAD = ("date", "documentName", "documentType", "runAsOf", "runFolder")
_EV_TAIL = ("source", "usage", "readBy", "evidenceUrl", "sha256")
_EVIDENCE_FIELDS = _EV_HEAD + _EV_TAIL
_EVIDENCE_SEARCH_FIELDS = ("documentName", "documentType", "source", "runFolder")
_FACT_HEAD = ("period", "row", "unit", "heading", "direction")
_FACT_TAIL = ("quoteDate", "impact", "confidence", "mappedFrom")
_OPTIONAL_FACT_FIELDS = _FACT_HEAD + _FACT_TAIL
_FIND_ISSUER_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {
        "query": {
            "type": "string",
            "description": "Optional substring to match against an issuer name or key.",
        }
    },
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ToolDeps:
    """Dependencies handed to IQ read tools."""

    layout: Layout
    accounts: Path
    watchlists: WatchlistStore
    inputs: iq_store.Store
    chats: ChatStore
    files: Path
    host_private_dir: Path | None = None
    shared_catalog_dir: Path | None = None


def authority_outside(deps: ToolDeps) -> tuple[Path, ...]:
    """Return all configured store directories outside which the authority file must live."""
    return tuple(
        p
        for p in (deps.accounts, deps.layout.root, deps.host_private_dir, deps.shared_catalog_dir)
        if p is not None
    )


@dataclass(frozen=True)
class RunView:
    """One admitted run's metadata and payload from a single library snapshot."""

    ref: RunRef
    row: Mapping[str, Any]
    payload: Mapping[str, Any]
    admitted: tuple[RunRef, ...]


def _run_ref(row: Mapping[str, Any], *, checked: bool) -> RunRef:
    recorded = row["recorded_name"]
    name = row["issuer_name"] if recorded is None else recorded
    folder, digest = row["folder"], row["delivery_sha256"]
    if not isinstance(folder, str) or not isinstance(digest, str):
        raise library_store.LibraryStoreError("The published run is missing its folder or digest.")
    case_kind = row["case_kind"]
    return RunRef(
        folder=folder,
        issuer_id=row["issuer_id"],
        name=name or None,
        as_of=row["as_of"],
        published_at=row["published_at"],
        digest=digest,
        case_kind=case_kind,
        label=inputs.label_for(case_kind, checked=checked),
    )


def _read_admitted(
    db: sqlite3.Connection, admitted: admission.AdmissionFilter, meta: Mapping[str, str]
) -> tuple[RunRef, ...]:
    rows = library_store.list_runs(
        db,
        exclude_folders=admitted.unfinished,
        exclude_unreadable_stems=admitted.unreadable_stems,
    )
    marker = meta.get("case_kind_checked_by")
    checked = bool(marker) and marker == meta.get("publisher_code_digest")
    return tuple(_run_ref(row, checked=checked) for row in rows)


def _read_snapshot_admitted[T](
    layout: Layout,
    reader: Callable[[sqlite3.Connection, tuple[RunRef, ...], admission.AdmissionFilter], T | None],
) -> T | None:
    if not admission.has_library_db(layout):
        _LOG.warning("IQ library unavailable: absent")
        return None
    try:
        with closing(admission.open_library_ro(layout)) as db:
            db.execute("BEGIN")
            try:
                meta = library_store.read_meta(db)
                admitted = admission.admitted_filter(layout)
                if admitted.state_blocked:
                    _LOG.warning("IQ library unavailable: blocked")
                    return None
                refs = _read_admitted(db, admitted, meta)
                return reader(db, refs, admitted)
            finally:
                if db.in_transaction:
                    db.execute("ROLLBACK")
    except (library_store.LibraryStoreError, sqlite3.Error) as error:
        _LOG.warning("IQ library unavailable: unreadable (%s)", type(error).__name__)
        return None


def _read_snapshot[T](
    layout: Layout,
    reader: Callable[[sqlite3.Connection, tuple[RunRef, ...]], T | None],
) -> T | None:
    return _read_snapshot_admitted(layout, lambda db, refs, _admitted: reader(db, refs))


def view(layout: Layout, folder: str | None) -> RunView | None:
    """Read one admitted run's metadata and payload from a single library snapshot."""
    if not isinstance(folder, str) or not folder:
        return None

    def read_run(db: sqlite3.Connection, refs: tuple[RunRef, ...]) -> RunView | None:
        matched = next((ref for ref in refs if ref.folder == folder), None)
        if matched is None:
            return None
        row = library_store.get_run_row(db, folder)
        payload = library_store.get_run_payload(db, folder)
        if row is None or payload is None:
            return None
        return RunView(ref=matched, row=row, payload=payload, admitted=refs)

    return _read_snapshot(layout, read_run)


def pins_for(layout: Layout, keys: Sequence[str]) -> tuple[Pin, ...] | None:
    """Resolve issuer keys to pins on each issuer's latest admitted run in one snapshot."""
    if (
        isinstance(keys, (str, bytes, bytearray, memoryview))
        or not isinstance(keys, Sequence)
        or any(not isinstance(k, str) for k in keys)
    ):
        return None

    def build_pins(_db: sqlite3.Connection, refs: tuple[RunRef, ...]) -> tuple[Pin, ...] | None:
        groups = inputs.issuers(refs)
        latest = inputs.latest_runs(refs)
        by_folder = {ref.folder: ref for ref in refs}
        pins: list[Pin] = []
        for key in dict.fromkeys(keys):
            if key not in groups or key not in latest:
                return None
            ref = by_folder[latest[key]]
            pins.append(Pin(key=key, run=ref.folder, digest=ref.digest, label=ref.label))
        return tuple(pins)

    return _read_snapshot(layout, build_pins)


def _issuer_entry(issuer: inputs.Issuer, ref: RunRef) -> dict[str, str | None]:
    return {
        "key": issuer.key,
        "name": issuer.name,
        "folder": ref.folder,
        "as_of": ref.as_of,
    }


def _parse_query(args: Mapping[str, Any]) -> str | Labelled:
    if not isinstance(args, Mapping):
        return Labelled("Invalid arguments.", "public")
    raw_query = args.get("query")
    if raw_query is None:
        return ""
    if not isinstance(raw_query, str):
        return Labelled("Query must be a string.", "public")
    if len(raw_query) > _MAX_QUERY_LENGTH:
        return Labelled("Query is too long.", "public")
    if "\x00" in raw_query:
        return Labelled("Query is invalid.", "public")
    return raw_query.strip().casefold()


def _public_projection(all_issuer: inputs.Issuer) -> inputs.Issuer:
    pub_runs = tuple(run for run in all_issuer.runs if run.label == "public")
    names = Counter(run.name for run in pub_runs if run.name)
    name = (
        min(names, key=lambda value: (-names[value], value.casefold(), value))
        if names
        else pub_runs[0].folder
    )
    if all_issuer.key.startswith("run:"):
        key = all_issuer.key
    else:
        folded = {run.issuer_id.casefold() for run in pub_runs if run.issuer_id}
        key = f"id:{min(folded)}" if folded else f"name:{name}"
    return inputs.Issuer(key=key, name=name, runs=pub_runs)


def _visible_issuers(
    refs: tuple[RunRef, ...], *, include_private: bool
) -> list[tuple[inputs.Issuer, RunRef]]:
    all_groups = inputs.issuers(refs)
    visible: list[tuple[inputs.Issuer, RunRef]] = []
    for all_issuer in all_groups.values():
        ref = all_issuer.runs[0]
        if include_private:
            visible.append((all_issuer, ref))
            continue
        if ref.label != "public":
            continue
        # Each all_groups issuer with a public latest run projects to a unique key.
        visible.append((_public_projection(all_issuer), ref))
    visible.sort(key=lambda item: (item[0].name.casefold(), item[0].key))
    return visible


def _find_issuer_run(layout: Layout, args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
    query = _parse_query(args)
    if isinstance(query, Labelled):
        return query
    refs = _read_snapshot(layout, lambda _db, admitted: admitted)
    if refs is None:
        return Labelled(_LIBRARY_UNAVAILABLE, "public")
    entries: list[dict[str, str | None]] = []
    result_label: Label = "public"
    for issuer, ref in _visible_issuers(refs, include_private=ctx.label == "private"):
        if query and query not in issuer.name.casefold() and query not in issuer.key.casefold():
            continue
        if any(r.label != "public" for r in issuer.runs):
            result_label = "private"
        entries.append(_issuer_entry(issuer, ref))
    return Labelled(json.dumps({"issuers": entries}, ensure_ascii=True), result_label)


def lookup_tools(deps: ToolDeps) -> tuple[runner.Tool, ...]:
    """Return the read-only issuer lookup tools backed by the admitted library."""

    def run(args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
        return _find_issuer_run(deps.layout, args, ctx)

    return (
        runner.Tool(
            name="find_issuer",
            description=(
                "List admitted issuers and their latest run folder, optionally filtered by "
                "a case-insensitive substring of the issuer name or key."
            ),
            parameters=_FIND_ISSUER_PARAMETERS,
            inbound=True,
            run=run,
        ),
    )


def _pinned_folder(args: Mapping[str, Any], ctx: runner.ToolContext) -> str | None:
    folder = args.get("folder") if isinstance(args, Mapping) else None
    pins = {pin.run for pin in ctx.pinned}
    return folder if isinstance(folder, str) and folder and folder in pins else None


def _optional_filter(args: Mapping[str, Any], key: str) -> str | Labelled:
    raw = args.get(key)
    if raw is None:
        return ""
    if not isinstance(raw, str):
        return Labelled(f"{key} must be a string.", "public")
    if len(raw) > _MAX_QUERY_LENGTH:
        return Labelled(f"{key} is too long.", "public")
    if "\x00" in raw:
        return Labelled(f"{key} is invalid.", "public")
    return raw.strip()


def _extract_run_facts(
    row: Mapping[str, Any], payload: Mapping[str, Any]
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    raw_run = payload.get("run")
    if not isinstance(raw_run, Mapping):
        raise library_store.LibraryStoreError("The library run payload is missing its run.")
    key, run = str(row["run_key"]), dict(raw_run)
    library_store.overlay_run_summary(run, json.loads(row["run_summary_json"]), str(row["folder"]))
    workspace: dict[str, Any] = {
        "runs": {key: run},
        "outputs": dict(o) if isinstance(o := payload.get("outputs"), Mapping) else {},
        "handoffs": dict(h) if isinstance(h := payload.get("handoffs"), Mapping) else {},
    }
    return coverage._run_entry(workspace, key, run, json.loads(row["catalogue_json"]))[1]


def _fact_entry(field: Mapping[str, Any], fact: Mapping[str, Any]) -> tuple[dict[str, Any], str]:
    basis = fact.get("basis")
    entry: dict[str, Any] = {
        "module": field["module"],
        "group": field["group"],
        "label": field["label"],
        "text": fact["text"],
        "basis": basis,
        "line": fact["line"],
        "output": fact["output"],
        "digest": fact["sha256"],
        **{k: v for k in _OPTIONAL_FACT_FIELDS if (v := fact.get(k)) is not None},
    }
    fallback = f"{field['module']}:{fact['output']}:L{fact['line']}"
    source = basis if isinstance(basis, str) and basis.strip() else fallback
    return entry, source


def _run_result(
    matched: RunRef,
    key: str,
    items: Sequence[Mapping[str, Any]],
    cites: Sequence[Cite],
    *,
    hold: str | None = None,
) -> Labelled:
    body: dict[str, Any] = {
        "folder": matched.folder,
        "asOf": matched.as_of,
        "digest": matched.digest,
        key: items,
    }
    if hold is not None:
        body["dealHold"] = hold
    return Labelled(json.dumps(body, ensure_ascii=True), matched.label, tuple(cites))


def _with_pinned_run(
    layout: Layout,
    args: Mapping[str, Any],
    ctx: runner.ToolContext,
    reader: Callable[[sqlite3.Connection, RunRef, admission.AdmissionFilter], Labelled],
) -> Labelled:
    folder = _pinned_folder(args, ctx)
    if folder is None:
        return Labelled(NOT_PINNED, "public")

    def read(
        db: sqlite3.Connection, refs: tuple[RunRef, ...], admitted: admission.AdmissionFilter
    ) -> Labelled:
        matched = next((ref for ref in refs if ref.folder == folder), None)
        return Labelled(NOT_PINNED, "public") if matched is None else reader(db, matched, admitted)

    result = _read_snapshot_admitted(layout, read)
    return Labelled(_LIBRARY_UNAVAILABLE, "public") if result is None else result


def _run_facts_tool(
    layout: Layout, args: Mapping[str, Any], ctx: runner.ToolContext, *, figures: bool
) -> Labelled:
    def read_facts(
        db: sqlite3.Connection, matched: RunRef, _admitted: admission.AdmissionFilter
    ) -> Labelled:
        row = library_store.get_run_row(db, matched.folder)
        payload = library_store.get_run_payload(db, matched.folder)
        if row is None or payload is None:
            return Labelled(NOT_PINNED, "public")
        extracted = _extract_run_facts(row, payload)
        hold = analysis_projection.published_run_hold(payload["run"])
        selected = [
            _fact_entry(field, fact)
            for field, fact in extracted
            if (field.get("kind") == "number") == figures
        ]
        cites = [Cite(source=src, run=matched.folder, as_of=matched.as_of) for _, src in selected]
        items = [entry for entry, _ in selected]
        return _run_result(matched, "figures" if figures else "findings", items, cites, hold=hold)

    return _with_pinned_run(layout, args, ctx, read_facts)


def _evidence_matches(doc: Mapping[str, Any], query_cf: str) -> bool:
    return not query_cf or any(
        isinstance(value := doc.get(key), str) and query_cf in value.casefold()
        for key in _EVIDENCE_SEARCH_FIELDS
    )


def _search_evidence_run(
    layout: Layout, args: Mapping[str, Any], ctx: runner.ToolContext
) -> Labelled:
    if _pinned_folder(args, ctx) is None:
        return Labelled(NOT_PINNED, "public")
    filters: dict[str, str] = {}
    for key in ("query", "document_type", "source"):
        parsed = _optional_filter(args, key)
        if isinstance(parsed, Labelled):
            return parsed
        filters[key] = parsed

    def read_evidence(
        db: sqlite3.Connection, matched: RunRef, admitted: admission.AdmissionFilter
    ) -> Labelled:
        found = library_store.query_evidence(
            db,
            run_folder=matched.folder,
            q="",
            document_type=filters["document_type"],
            source=filters["source"],
            limit=_EVIDENCE_SCAN_LIMIT,
            exclude_folders=admitted.unfinished,
            exclude_unreadable_stems=admitted.unreadable_stems,
        )
        q_cf = filters["query"].casefold()
        documents = [
            {k: doc[k] for k in _EVIDENCE_FIELDS if k in doc}
            for doc in found["documents"]
            if doc.get("runFolder") == matched.folder and _evidence_matches(doc, q_cf)
        ][:_EVIDENCE_LIMIT]
        cites = [
            Cite(source=name, run=matched.folder, as_of=matched.as_of)
            for doc in documents
            if isinstance(name := doc.get("documentName"), str) and name
        ]
        return _run_result(matched, "documents", documents, cites)

    return _with_pinned_run(layout, args, ctx, read_evidence)


def _folder_schema(**extra: dict[str, str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {"folder": {"type": "string", "description": "Pinned run folder."}, **extra},
        "required": ["folder"],
        "additionalProperties": False,
    }


def run_tools(deps: ToolDeps) -> tuple[runner.Tool, ...]:
    """Return the read-only issuer lookup and pinned-run tools."""
    return (
        *lookup_tools(deps),
        runner.Tool(
            name="run_findings",
            description="Read the findings, bottom line, and limitations of one pinned run.",
            parameters=_folder_schema(),
            inbound=True,
            run=lambda args, ctx: _run_facts_tool(deps.layout, args, ctx, figures=False),
        ),
        runner.Tool(
            name="run_figures",
            description="Read the numeric figures and sources of one pinned run.",
            parameters=_folder_schema(),
            inbound=True,
            run=lambda args, ctx: _run_facts_tool(deps.layout, args, ctx, figures=True),
        ),
        runner.Tool(
            name="search_evidence",
            description="Search the evidence documents of one pinned run.",
            parameters=_folder_schema(
                query={"type": "string", "description": "Optional substring filter."},
                document_type={"type": "string", "description": "Optional document type filter."},
                source={"type": "string", "description": "Optional source filter."},
            ),
            inbound=True,
            run=lambda args, ctx: _search_evidence_run(deps.layout, args, ctx),
        ),
    )


def _topic_entry(row: iq_store.InputRow) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": row.id,
        "kind": row.kind,
        "body": row.text,
        "authorId": row.author_id,
        "committedAt": row.committed_at,
        "runId": row.run_id,
        "runAsOf": row.run_as_of,
        "rev": row.rev,
    }
    if (grade := getattr(row, "grade", None)) is not None:
        entry["grade"] = grade
    return entry


def _topic_inputs_run(
    store: iq_store.Store, args: Mapping[str, Any], _ctx: runner.ToolContext
) -> Labelled:
    if not isinstance(args, Mapping):
        return Labelled("Invalid arguments.", "public")
    raw_key = args.get("key")
    if (
        not isinstance(raw_key, str)
        or not (key := raw_key.strip())
        or len(raw_key) > _MAX_QUERY_LENGTH
        or "\x00" in raw_key
    ):
        return Labelled("Topic key is invalid.", "public")
    try:
        snap = store.snapshot(frozenset())
    except (iq_store.StoreRefused, sqlite3.Error, OSError) as error:
        _LOG.warning("IQ topic inputs unavailable (%s).", type(error).__name__)
        return Labelled(_TOPIC_UNAVAILABLE, "public")
    topic = inputs.topic_for(key, snap)
    if topic is None:
        return Labelled(json.dumps({"key": key, "inputs": []}, ensure_ascii=True), "public")
    pub = [
        r
        for r in snap.inputs
        if r.topic_id == topic.id and r.label == "public" and r.state == "published"
    ]
    pub.sort(key=lambda row: (row.committed_at, row.id), reverse=True)
    body = {"key": topic.key, "inputs": [_topic_entry(row) for row in pub]}
    return Labelled(json.dumps(body, ensure_ascii=True), "public")


def _watchlist_index(
    refs: tuple[RunRef, ...], *, include_private: bool
) -> tuple[dict[str, list[tuple[inputs.Issuer, RunRef]]], dict[str, list[inputs.Issuer]]]:
    pub_map: dict[str, list[tuple[inputs.Issuer, RunRef]]] = defaultdict(list)
    priv_map: dict[str, list[inputs.Issuer]] = defaultdict(list)
    for all_issuer in inputs.issuers(refs).values():
        ref = all_issuer.runs[0]
        if include_private or ref.label == "public":
            shown = all_issuer if include_private else _public_projection(all_issuer)
            for token in {shown.key, shown.name}:
                pub_map[token].append((shown, ref))
        else:
            for token in {all_issuer.key, all_issuer.name}:
                priv_map[token].append(all_issuer)
    return pub_map, priv_map


def _match_watchlist_item(
    raw_item: str,
    pub_map: Mapping[str, list[tuple[inputs.Issuer, RunRef]]],
    priv_map: Mapping[str, list[inputs.Issuer]],
) -> tuple[dict[str, Any] | None, bool]:
    pub_hits = pub_map.get(raw_item) or []
    priv_hits = priv_map.get(raw_item) or []
    if priv_hits:
        return None, True
    if len(pub_hits) == 1:
        issuer, ref = pub_hits[0]
        is_private = any(run.label != "public" for run in issuer.runs)
        info = {"key": issuer.key, "name": issuer.name, "folder": ref.folder, "asOf": ref.as_of}
        return {"text": raw_item, "issuer": info}, is_private
    return {"text": raw_item, "issuer": None}, False


def _read_active_account(accounts_dir: Path, account_id: int) -> account_store.Account | None:
    db_path = accounts_dir / "accounts.db"
    if not accounts_dir.is_absolute() or accounts_dir.is_symlink():
        return None
    if db_path.is_symlink() or not db_path.is_file():
        return None
    if account_store._IS_WINDOWS:
        account_store._check_windows_folder(accounts_dir)
    else:
        account_store._check_private(accounts_dir, "the account store's folder")
        account_store._check_no_acl(accounts_dir, "the account store's folder")
        account_store._check_private(db_path, "the account store")
        account_store._check_no_acl(db_path, "the account store")
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row

        def _verify() -> None:
            account_store._check_made_here(db, db_path)
            if account_store._made_by(db)[0] < len(account_store.MIGRATIONS):
                raise account_store.StoreError(f"the account store {db_path} is not migrated")

        account_store._retry_locked(_verify)
        return account_store.account_by_id(db, account_id)


def _active_watchlists(deps: ToolDeps, account_id: int) -> list[dict[str, Any]] | None:
    try:
        account = _read_active_account(deps.accounts, account_id)
        return None if account is None or account.disabled else deps.watchlists.list_for(account)
    except _WATCHLIST_ERRORS as error:
        _LOG.warning("IQ watchlists unavailable (%s).", type(error).__name__)
        return None


def neutral_lists(
    deps: ToolDeps, account_id: int, refs: tuple[RunRef, ...]
) -> list[dict[str, Any]]:
    try:
        account = _read_active_account(deps.accounts, account_id)
        if account is None or account.disabled:
            return []
        auth = read_authority(outside=authority_outside(deps))
        return iq_topics.neutral_watchlists(deps.watchlists, account, refs, auth)
    except (*_WATCHLIST_ERRORS, account_store.StoreError) as error:
        _LOG.warning("IQ watchlists unavailable (%s).", type(error).__name__)
        raise AuthorityUnavailableError(_LIBRARY_UNAVAILABLE) from None


def eligible_run_folders(deps: ToolDeps, actor: int) -> frozenset[str]:
    refs = _read_snapshot(deps.layout, lambda _db, admitted: admitted)
    if refs is None:
        return frozenset()
    if AUTHORITY_ENV not in os.environ:
        return frozenset(r.folder for r in refs)
    try:
        auth = read_authority(outside=authority_outside(deps))
    except AuthorityUnavailableError:
        return frozenset()
    issuers = iq_topics.entitled_issuers(refs, actor, auth)
    return frozenset(run.folder for issuer in issuers.values() for run in issuer.runs)


def eligible_pins(
    deps: ToolDeps, actor: int, pins: tuple[Pin, ...], *, strict: bool = False
) -> tuple[Pin, ...]:
    if not pins:
        return ()
    if AUTHORITY_ENV not in os.environ and not any(p.sourceKind == "selection" for p in pins):
        return pins
    refs = _read_snapshot(deps.layout, lambda _db, admitted: admitted)
    if refs is None:
        if strict:
            raise AuthorityUnavailableError(_LIBRARY_UNAVAILABLE)
        return ()
    try:
        auth = read_authority(outside=authority_outside(deps))
        lists = (
            neutral_lists(deps, actor, refs)
            if any(p.sourceKind == "watchlist" for p in pins)
            else []
        )
    except AuthorityUnavailableError:
        if strict:
            raise
        return ()
    allowed = iq_topics.entitled_issuers(refs, actor, auth)
    known = {(r.folder, r.digest) for r in refs}
    neutral = {(w["id"], w.get("revisionToken")): w["issuerKeys"] for w in lists}
    return tuple(
        p
        for p in pins
        if p.key in allowed
        and (p.run, p.digest) in known
        and (
            p.sourceKind in ("issuer", "selection")
            or (
                p.sourceKind == "watchlist"
                and p.key in neutral.get((p.sourceId, p.sourceRevision), ())
            )
        )
    )


def _project_watchlist_items(
    raw_items: Sequence[str],
    pub_map: Mapping[str, list[tuple[inputs.Issuer, RunRef]]],
    priv_map: Mapping[str, list[inputs.Issuer]],
    *,
    strict: bool,
) -> tuple[list[dict[str, Any]] | None, int, bool]:
    items: list[dict[str, Any]] = []
    omitted = 0
    is_private = False
    for raw_item in raw_items:
        entry, flag = _match_watchlist_item(raw_item, pub_map, priv_map)
        if strict:
            if entry is not None and entry["issuer"] is not None:
                is_private = is_private or flag
                items.append(entry)
        elif entry is None:
            omitted += 1
        else:
            is_private = is_private or flag
            items.append(entry)
    if strict and len(items) != len(raw_items):
        return None, 0, False
    return items, omitted, is_private


def _load_watchlists(
    deps: ToolDeps, account_id: int, *, strict: bool
) -> tuple[list[dict[str, Any]], tuple[RunRef, ...]] | Labelled:
    if strict:
        refs = _read_snapshot(deps.layout, lambda _db, admitted: admitted)
        if refs is None:
            return Labelled(_LIBRARY_UNAVAILABLE, "public")
        try:
            return neutral_lists(deps, account_id, refs), refs
        except AuthorityUnavailableError:
            return Labelled(_LIBRARY_UNAVAILABLE, "public")
    raw_lists = _active_watchlists(deps, account_id)
    if raw_lists is None:
        return Labelled(_WATCHLISTS_UNAVAILABLE, "public")
    refs = _read_snapshot(deps.layout, lambda _db, admitted: admitted)
    if refs is None:
        return Labelled(_LIBRARY_UNAVAILABLE, "public")
    return raw_lists, refs


def _my_watchlists_run(
    deps: ToolDeps, args: Mapping[str, Any], ctx: runner.ToolContext
) -> Labelled:
    if not isinstance(args, Mapping):
        return Labelled("Invalid arguments.", "public")
    strict_authority = AUTHORITY_ENV in os.environ
    loaded = _load_watchlists(deps, ctx.account_id, strict=strict_authority)
    if isinstance(loaded, Labelled):
        return loaded
    raw_lists, refs = loaded
    pub_map, priv_map = _watchlist_index(refs, include_private=ctx.label == "private")
    result_label: Label = "public"
    total_omitted = 0
    projected: list[dict[str, Any]] = []
    for w in raw_lists:
        items, omitted, is_private = _project_watchlist_items(
            w["items"], pub_map, priv_map, strict=strict_authority
        )
        if items is None:
            continue
        result_label = "private" if is_private else result_label
        total_omitted += omitted
        row = {"id": w["id"], "name": w["name"], "kind": w["kind"], "shared": bool(w["shared"])}
        projected.append({**row, "items": items, "omittedPrivate": omitted})
    payload = {"watchlists": projected, "omittedPrivate": total_omitted}
    return Labelled(json.dumps(payload, ensure_ascii=True), result_label)


def _extract_attached_text(suffix: str, raw: bytes) -> str:
    if suffix == ".xlsx":
        return files.extract_workbook_text(raw)
    if suffix == ".pdf":
        return files.extract_pdf_text(raw)
    if suffix == ".docx":
        return docx_text.docx_text(raw)
    if suffix == ".pptx":
        return pptx_text.pptx_text(raw)
    if suffix in {".html", ".htm"}:
        return html_text.convert_html(raw).text
    return raw.decode("utf-8")


def _read_attached_file_run(
    deps: ToolDeps, args: Mapping[str, Any], ctx: runner.ToolContext
) -> Labelled:
    if not isinstance(args, Mapping):
        return Labelled("Invalid arguments.", "public")
    raw_id = args.get("file_id")
    stored: files.StoredFile | None = None
    if type(raw_id) is int and raw_id >= 1:
        try:
            with deps.chats.read() as db:
                attached = files.files_of(db, ctx.session_id)
        except (account_store.StoreError, sqlite3.Error, OSError) as error:
            _LOG.warning("IQ attached files unavailable (%s).", type(error).__name__)
            return Labelled(_FILES_UNAVAILABLE, "public")
        stored = next((e for e in attached if e.id == raw_id and e.state == "attached"), None)
    if stored is None:
        return Labelled(FILE_NOT_FOUND, "public")
    mark: Label = "public" if stored.mark == "public" else "private"
    suffix = Path(stored.name).suffix.lower()
    if suffix not in _SUPPORTED_SUFFIXES:
        return Labelled(NO_TEXT, mark)
    try:
        text = _extract_attached_text(suffix, files.stored_bytes(deps.files, stored))
    except _UNREADABLE_FILE as error:
        _LOG.warning("IQ attached file unreadable (%s).", type(error).__name__)
        return Labelled(NO_TEXT, mark)
    return Labelled(text, mark, (Cite(stored.name, None, None, stored.id),))


def tools(deps: ToolDeps) -> tuple[runner.Tool, ...]:
    """Return all seven read-only IQ tools in ALLOWED order."""
    key_prop = {"type": "string", "description": "Issuer topic key."}
    file_prop = {"type": "integer", "minimum": 1, "description": "Attached file ID."}
    return (
        *run_tools(deps),
        runner.Tool(
            name="topic_inputs",
            description="Read published public analyst inputs for one issuer topic key.",
            parameters=_obj_schema({"key": key_prop}, "key"),
            inbound=True,
            run=lambda args, ctx: _topic_inputs_run(deps.inputs, args, ctx),
        ),
        runner.Tool(
            name="my_watchlists",
            description="Read the caller's own and shared watchlists against admitted issuers.",
            parameters=_NO_ARGS,
            inbound=True,
            run=lambda args, ctx: _my_watchlists_run(deps, args, ctx),
        ),
        runner.Tool(
            name="read_attached_file",
            description="Read extracted text from a supported file attached to this chat.",
            parameters=_obj_schema({"file_id": file_prop}, "file_id"),
            inbound=True,
            run=lambda args, ctx: _read_attached_file_run(deps, args, ctx),
        ),
    )
