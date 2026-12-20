"""IQ read-only library snapshot, run pinning, and issuer lookup tools."""

from __future__ import annotations

import json
import logging
import sqlite3
from collections import Counter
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
_MAX_QUERY_LENGTH = 200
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


def _read_snapshot[T](
    layout: Layout,
    reader: Callable[[sqlite3.Connection, tuple[RunRef, ...]], T | None],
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
