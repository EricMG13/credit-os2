"""Read published facts with live admission, seal, and private-access checks."""

import json
import logging
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from typing import Any

from deploy_workflow import library_index
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import release, runner
from deploy_workflow.iq.chat import Cite, Label, Labelled
from deploy_workflow.storage_core.external_authority import issuer_grant_key
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

from ..admission import run_owner_lookup
from . import list_runs
from .registry import EvidenceToolDeps

_LOG = logging.getLogger(__name__)
_EMPTY = '{"facts": [], "truncated": false}'
_PUBLIC_SQL = """SELECT issuer_id, run_folder, run_digest, module, metric_key, period,
    value_exact, unit, currency, source_locator FROM public_lib_facts
    WHERE run_folder = ? AND run_digest = ? AND issuer_id = ? AND lifecycle = 'published'
      AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL')) ORDER BY id"""
_PRIVATE_SQL = """SELECT issuer_id, run_folder, run_digest, module, metric_key, period,
    value_exact, unit, currency, source_locator FROM private_lib_facts
    WHERE run_folder = ? AND run_digest = ? AND issuer_id = ? AND lifecycle = 'published'
      AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL')) ORDER BY id"""


def latest_pin_bindings(ctx: runner.ToolContext) -> dict[str, tuple[str, str]]:
    return {issuer_grant_key(pin.key): (pin.run, pin.digest) for pin in ctx.pinned}


def matches_issuer(
    row: Mapping[str, Any],
    issuer_key: str | None,
    pins: Mapping[str, tuple[str, str]],
) -> bool:
    issuer = issuer_grant_key(list_runs.issuer_key(row))
    if issuer_key is not None and issuer_grant_key(issuer_key) != issuer:
        return False
    if not pins:
        return True
    pinned = pins.get(issuer)
    if pinned is None:
        return False
    folder, digest = pinned
    digests = {
        d
        for d in (row.get("delivery_sha256"), row.get("manifest_sha256"))
        if isinstance(d, str) and d
    }
    return folder == row["folder"] and bool(digest) and digest in digests


def live_projection_run(
    deps: EvidenceToolDeps, db: sqlite3.Connection, folder: str
) -> dict[str, Any] | None:
    """Return the current sealed library row for the text-only runner."""
    path = deps.layout.runs / folder
    if (
        not folder
        or folder.startswith(".")
        or path.name != folder
        or any(c in folder for c in "/\\:\0")
        or deps.admitted_filter(deps.layout).is_hidden(folder)
        or path.is_symlink()
        or path.is_junction()
    ):
        return None
    row = library_store.get_run_row(db, folder)
    if row is None or row["publication_verified"] != 1:
        return None
    try:
        completion = library_index.report_completion(path)
        # The current runner cannot carry sources forward from a labelled text result.
        if (
            completion.get("delivery_manifest_sha256") != row["manifest_sha256"]
            or release.run_sources(path, row["manifest_sha256"])
            or not isinstance(summary := json.loads(row["run_summary_json"]), dict)
        ):
            return None
        row["forecast_withheld"] = bool(summary.get("forecastWithheld"))
        return row
    except (release.RunWithheld, ValueError, OSError) as error:
        _LOG.debug("IQ run projection withheld (%s).", type(error).__name__)
        return None


def _fact_rows(
    db: sqlite3.Connection, row: Mapping[str, Any], *, private: bool
) -> list[dict[str, Any]]:
    db.row_factory = sqlite3.Row
    issuer = list_runs.issuer_key(row)
    rows = db.execute(
        _PRIVATE_SQL if private else _PUBLIC_SQL,
        (row["folder"], row["manifest_sha256"], issuer, row["forecast_withheld"]),
    )
    scope = "private" if private else "public"
    return [dict(fact, source_scope=scope) for fact in rows]


def _get_facts(
    deps: EvidenceToolDeps,
    folder: str,
    ctx: runner.ToolContext,
    issuer_key: str | None,
    window: tuple[int, int],
) -> Labelled:
    revoked = list_runs.revoked_issuers(deps, ctx)
    facts: list[dict[str, Any]] = []
    label: Label = "public"
    with closing(deps.open_library_ro(deps.layout)) as db:
        db.execute("BEGIN")
        row = live_projection_run(deps, db, folder)
        if (
            row is None
            or issuer_grant_key(list_runs.issuer_key(row)) in revoked
            or not matches_issuer(row, issuer_key, latest_pin_bindings(ctx))
        ):
            return Labelled(_EMPTY, "public")
        is_public = list_runs.run_label(row, library_store.read_meta(db)) == "public"
        if deps.shared_catalog_dir is not None and is_public:
            with closing(open_shared_catalog(deps.shared_catalog_dir, read_only=True)) as catalog:
                facts = _fact_rows(catalog, row, private=False)
        with list_runs.private_reader(deps, ctx) as private:
            if (
                private is not None
                and (
                    run_owner_lookup(deps.layout)(folder) == ctx.account_id
                    or list_runs.private_allowed(private, ctx.account_id, list_runs.issuer_key(row))
                )
                and (extra := _fact_rows(private, row, private=True))
            ):
                facts.extend(extra)
                label = "private"
    keys = ("source_scope", "module", "metric_key", "period", "source_locator")
    facts.sort(
        key=lambda f: (*(f[k] for k in keys), f["value_exact"] is not None, f["value_exact"] or "")
    )
    offset, limit = window
    end = offset + limit
    truncated = len(facts) > end
    facts = facts[offset:end]
    cites = tuple(Cite(f["source_locator"], folder, row["as_of"]) for f in facts)
    body = {
        "facts": facts,
        "truncated": truncated,
        "offset": offset,
        "limit": limit,
        "next_offset": end if truncated else None,
    }
    return Labelled(json.dumps(body), label, cites)


def build_tool(deps: EvidenceToolDeps) -> runner.Tool:
    def run(args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
        folder = args.get("run_folder")
        issuer = args.get("issuer_key")
        offset, limit = args.get("offset", 0), args.get("limit", 50)
        if (
            not isinstance(folder, str)
            or ("issuer_key" in args and not isinstance(issuer, str))
            or type(offset) is not int
            or type(limit) is not int
            or offset < 0
            or not 1 <= limit <= 50
        ):
            return Labelled("Invalid fact arguments.", "public")
        try:
            return _get_facts(deps, folder, ctx, issuer, (offset, limit))
        except list_runs.READ_ERRORS as error:
            _LOG.warning("IQ facts unavailable (%s).", type(error).__name__)
            return Labelled(list_runs.UNAVAILABLE, "public")

    return runner.Tool(
        "get_facts",
        "Read published facts and their source locators for a run.",
        {
            "type": "object",
            "properties": {
                "run_folder": {"type": "string"},
                "issuer_key": {"type": "string"},
                "offset": {"type": "integer", "minimum": 0, "default": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 50},
            },
            "required": ["run_folder"],
            "additionalProperties": False,
        },
        True,
        run,
    )
