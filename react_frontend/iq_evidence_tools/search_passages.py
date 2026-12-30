"""Search literal terms in the catalog and verify every returned passage."""

import json
import logging
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from typing import Any

from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import runner, signal_carry
from deploy_workflow.iq.chat import Cite, Label, Labelled
from deploy_workflow.signal import ai_ledger
from deploy_workflow.storage_core.external_authority import issuer_grant_key
from deploy_workflow.storage_core.fts import sanitize_fts5_query
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

from ..admission import run_owner_lookup
from . import list_runs
from .get_facts import latest_pin_bindings, live_projection_run, matches_issuer
from .registry import EvidenceToolDeps

_LOG = logging.getLogger(__name__)
_EMPTY = '{"passages": []}'
_SQL = """SELECT passage_id, issuer_id, run_folder, run_digest, source_name, page_ref,
    substr(body, 1, 1500) AS body FROM {table}
    WHERE {table} MATCH ? AND (run_folder, issuer_id, run_digest) IN (
        SELECT value ->> 0, value ->> 1, value ->> 2 FROM json_each(?)
    ) ORDER BY rank, rowid LIMIT 100"""


def _eligible_runs(
    library: sqlite3.Connection,
    issuer_key: str | None,
    ctx: runner.ToolContext,
    revoked: frozenset[str],
) -> str:
    pins = latest_pin_bindings(ctx)
    library.row_factory = sqlite3.Row
    rows = library.execute(
        "SELECT folder, issuer_id, issuer_key, delivery_sha256, manifest_sha256 "
        "FROM runs WHERE publication_verified = 1"
    )
    return json.dumps(
        [
            (row["folder"], list_runs.issuer_key(row), row["manifest_sha256"])
            for row in map(dict, rows)
            if issuer_grant_key(list_runs.issuer_key(row)) not in revoked
            and matches_issuer(row, issuer_key, pins)
        ]
    )


def _invalid_passage(hit: sqlite3.Row, row: dict[str, Any], revoked: frozenset[str]) -> bool:
    return (
        bool(row["forecast_withheld"])
        or issuer_grant_key(list_runs.issuer_key(row)) in revoked
        or (hit["run_digest"], hit["issuer_id"])
        != (row["manifest_sha256"], list_runs.issuer_key(row))
    )


def _passage_allowed(
    projection: sqlite3.Connection,
    row: dict[str, Any],
    meta: Mapping[str, str],
    owner: tuple[Any, int],
) -> bool:
    owner_of, account_id = owner
    if owner_of is None:
        return list_runs.run_label(row, meta) == "public"
    return bool(
        owner_of(row["folder"]) == account_id
        or list_runs.private_allowed(projection, account_id, list_runs.issuer_key(row))
    )


def _passages(
    deps: EvidenceToolDeps,
    library: sqlite3.Connection,
    projection: sqlite3.Connection,
    lookup: tuple[str, str | None, bool, frozenset[str]],
    ctx: runner.ToolContext,
) -> list[dict[str, Any]]:
    query, issuer_key, private, revoked = lookup
    projection.row_factory = sqlite3.Row
    table = "fts_private_passages" if private else "fts_public_passages"
    candidates = projection.execute(
        _SQL.format(table=table), (query, _eligible_runs(library, issuer_key, ctx, revoked))
    )
    meta = library_store.read_meta(library)
    owner = (run_owner_lookup(deps.layout) if private else None, ctx.account_id)
    checked: dict[str, dict[str, Any] | None] = {}
    passages = []
    for hit in candidates:
        folder = hit["run_folder"]
        if not isinstance(folder, str):
            continue
        if folder not in checked:
            checked[folder] = live_projection_run(deps, library, folder)
        row = checked[folder]
        if row is None or _invalid_passage(hit, row, revoked):
            continue
        if _passage_allowed(projection, row, meta, owner):
            passages.append(dict(hit, as_of=row["as_of"]))
        if len(passages) == 10:
            break
    return passages


def _search(
    deps: EvidenceToolDeps, query: str, ctx: runner.ToolContext, issuer_key: str | None
) -> Labelled:
    revoked = list_runs.revoked_issuers(deps, ctx)
    hits: list[dict[str, Any]] = []
    label: Label = "public"
    with closing(deps.open_library_ro(deps.layout)) as library:
        library.execute("BEGIN")
        if deps.shared_catalog_dir is not None:
            with closing(open_shared_catalog(deps.shared_catalog_dir, read_only=True)) as catalog:
                hits = _passages(deps, library, catalog, (query, issuer_key, False, revoked), ctx)
        with list_runs.private_reader(deps, ctx) as private:
            if private is not None:
                private_hits = _passages(
                    deps, library, private, (query, issuer_key, True, revoked), ctx
                )
                if private_hits:
                    hits.extend(private_hits)
                    label = "private"
    cites = tuple(Cite(h["source_name"], h["run_folder"], h["as_of"]) for h in hits)
    return Labelled(json.dumps({"passages": hits}), label, cites)


def _signal_source(
    hit: sqlite3.Row, live: sqlite3.Row | None, store_id: str
) -> signal_carry.Carried | None:
    if live is None or not ai_ledger.row_ai_ok(live):
        return None
    source_id, kind, url, excerpt_allowed, ai_epoch, ex_epoch = ai_ledger.story_policy_fields(live)
    pin = (hit["source_id"], hit["kind"], hit["ai_epoch"], hit["excerpt_epoch"])
    if pin != (source_id, kind, ai_epoch, ex_epoch):
        return None
    excerpt = hit["excerpt"]
    if hit["title"] != live["title"] or not isinstance(excerpt, str):
        return None
    if (kind == "vendor_email" and not excerpt_allowed) or (
        excerpt and (not excerpt_allowed or not live["summary"].startswith(excerpt))
    ):
        return None
    return signal_carry.Carried(source_id, kind, url, bool(excerpt), ai_epoch, ex_epoch, store_id)


def search_signal_passages(deps: EvidenceToolDeps, query: str) -> signal_carry.ToolResult:
    """Read Signal only for a caller that releases the result with its carried sources."""
    if not signal_carry.SG3_WITNESSED or deps.shared_catalog_dir is None:
        raise signal_carry.NoLongerPermitted(confirmed=False)
    match = sanitize_fts5_query(query)
    passages = []
    sources = []
    if match:
        with (
            closing(open_shared_catalog(deps.shared_catalog_dir, read_only=True)) as catalog,
            closing(signal_carry.open_signal_ro(deps.layout.root)) as live,
        ):
            catalog.row_factory = sqlite3.Row
            hits = catalog.execute(
                "SELECT * FROM fts_signal WHERE fts_signal MATCH ? ORDER BY rank, rowid LIMIT 20",
                (match,),
            ).fetchall()
            live.execute("BEGIN")
            store_id = ai_ledger.store_id(live)
            stories = ai_ledger.live_story_rows(live, [int(hit["item_id"]) for hit in hits])
            for hit in hits:
                source = _signal_source(hit, stories.get(int(hit["item_id"])), store_id)
                if source is not None:
                    sources.append(source)
                    passages.append({k: hit[k] for k in ("item_id", "title", "excerpt")})
    carried = tuple(dict.fromkeys(sources))
    signal_carry.before_send(deps.layout.root, carried)
    return signal_carry.ToolResult("private", json.dumps({"passages": passages}), carried, "host")


def build_tool(deps: EvidenceToolDeps) -> runner.Tool:
    def run(args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
        query = args.get("query")
        issuer = args.get("issuer_key")
        if not isinstance(query, str) or ("issuer_key" in args and not isinstance(issuer, str)):
            return Labelled("Invalid search query.", "public")
        try:
            match = sanitize_fts5_query(query)
        except ValueError:
            return Labelled("Invalid search query.", "public")
        try:
            return _search(deps, match, ctx, issuer) if match else Labelled(_EMPTY, "public")
        except list_runs.READ_ERRORS as error:
            _LOG.warning("IQ passage search unavailable (%s).", type(error).__name__)
            return Labelled(list_runs.UNAVAILABLE, "public")

    return runner.Tool(
        "search_passages",
        "Search sealed library passages for literal terms.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "maxLength": 512},
                "issuer_key": {"type": "string"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        True,
        run,
    )
