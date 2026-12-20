"""IQ read-only library snapshot, run pinning, and issuer lookup tools."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import inputs, runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Label, Labelled, Pin
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.inputs import RunRef

from . import admission

NOT_PINNED = "That run is not pinned to this chat."

_LOG = logging.getLogger(__name__)
_LIBRARY_UNAVAILABLE = "The library cannot be read right now."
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
        raise library_store.LibraryStoreError(
            "The published run is missing its folder or digest."
        )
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
    db: sqlite3.Connection, admitted: admission.AdmissionFilter
) -> tuple[RunRef, ...]:
    rows = library_store.list_runs(
        db,
        exclude_folders=admitted.unfinished,
        exclude_unreadable_stems=admitted.unreadable_stems,
    )
    meta = library_store.read_meta(db)
    marker = meta.get("case_kind_checked_by")
    checked = bool(marker) and marker == meta.get("publisher_code_digest")
    return tuple(_run_ref(row, checked=checked) for row in rows)


def _read_snapshot[T](
    layout: Layout,
    reader: Callable[[sqlite3.Connection, tuple[RunRef, ...]], T | None],
) -> T | None:
    if not admission.has_library_db(layout):
        _LOG.warning("IQ library unavailable: absent")
        return None
    try:
        admitted = admission.admitted_filter(layout)
        if admitted.state_blocked:
            _LOG.warning("IQ library unavailable: blocked")
            return None
        with closing(admission.open_library_ro(layout)) as db:
            db.execute("BEGIN")
            try:
                refs = _read_admitted(db, admitted)
                return reader(db, refs)
            finally:
                if db.in_transaction:
                    db.execute("ROLLBACK")
    except (library_store.LibraryStoreError, sqlite3.Error) as error:
        _LOG.warning("IQ library unavailable: unreadable (%s)", type(error).__name__)
        return None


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


def _find_issuer_run(layout: Layout, args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
    raw_query = args.get("query")
    if raw_query is not None and not isinstance(raw_query, str):
        return Labelled("Query must be a string.", "public")
    query = raw_query.strip().casefold() if isinstance(raw_query, str) else ""
    refs = _read_snapshot(layout, lambda _db, admitted: admitted)
    if refs is None:
        return Labelled(_LIBRARY_UNAVAILABLE, "public")
    groups = inputs.issuers(refs)
    latest = inputs.latest_runs(refs)
    by_folder = {ref.folder: ref for ref in refs}
    include_private = ctx.label == "private"
    entries: list[dict[str, str | None]] = []
    result_label: Label = "public"
    for key in sorted(groups, key=lambda item: (groups[item].name.casefold(), item)):
        issuer = groups[key]
        ref = by_folder[latest[key]]
        if not include_private and ref.label != "public":
            continue
        if query and query not in issuer.name.casefold() and query not in issuer.key.casefold():
            continue
        if ref.label != "public":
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
