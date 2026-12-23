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
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog

from ..admission import run_owner_lookup
from . import list_runs
from .registry import EvidenceToolDeps

_LOG = logging.getLogger(__name__)
_PUBLIC_SQL = """SELECT issuer_id, run_folder, run_digest, module, metric_key, period,
    value_exact, unit, currency, source_locator FROM public_lib_facts
    WHERE run_folder = ? AND run_digest = ? AND issuer_id = ? AND lifecycle = 'published'
      AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL')) ORDER BY id LIMIT 51"""
_PRIVATE_SQL = """SELECT issuer_id, run_folder, run_digest, module, metric_key, period,
    value_exact, unit, currency, source_locator FROM private_lib_facts
    WHERE run_folder = ? AND run_digest = ? AND issuer_id = ? AND lifecycle = 'published'
      AND (NOT ? OR module NOT IN ('CP-2G', 'CP-MODEL')) ORDER BY id LIMIT 51"""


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
    return [dict(fact) for fact in rows]


def _get_facts(deps: EvidenceToolDeps, folder: str, ctx: runner.ToolContext) -> Labelled:
    facts: list[dict[str, Any]] = []
    label: Label = "public"
    with closing(deps.open_library_ro(deps.layout)) as db:
        db.execute("BEGIN")
        row = live_projection_run(deps, db, folder)
        if row is None:
            return Labelled('{"facts": [], "truncated": false}', "public")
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
    truncated = len(facts) > 50
    facts = facts[:50]
    cites = tuple(Cite(f["source_locator"], folder, row["as_of"]) for f in facts)
    return Labelled(json.dumps({"facts": facts, "truncated": truncated}), label, cites)


def build_tool(deps: EvidenceToolDeps) -> runner.Tool:
    def run(args: Mapping[str, Any], ctx: runner.ToolContext) -> Labelled:
        folder = args.get("run_folder")
        if not isinstance(folder, str):
            return Labelled("Invalid fact arguments.", "public")
        try:
            return _get_facts(deps, folder, ctx)
        except list_runs.READ_ERRORS as error:
            _LOG.warning("IQ facts unavailable (%s).", type(error).__name__)
            return Labelled(list_runs.UNAVAILABLE, "public")

    return runner.Tool(
        "get_facts",
        "Read published facts and their source locators for a run.",
        {
            "type": "object",
            "properties": {"run_folder": {"type": "string"}},
            "required": ["run_folder"],
            "additionalProperties": False,
        },
        True,
        run,
    )
