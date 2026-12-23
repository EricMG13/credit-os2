"""Report publication, snapshots, deliverables and their source replies."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_workflow import http_base
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import service

from . import admission, artifacts, coverage, deliverables, market, portfolio, sources
from .library_cards import delivered_with_gaps_modules, lead_summary, not_assessable_modules

REPORT_FOLDER = re.compile(r"[\w. -]+")
REPORT_PREFIX = "/connected/report/"


def _valid_report_folder(folder: str) -> bool:
    return folder not in {".", ".."} and REPORT_FOLDER.fullmatch(folder) is not None


def _calls_without_costs(calls: list[Any]) -> list[Any]:
    return [
        {key: value for key, value in call.items() if key != "settled_usd"}
        if isinstance(call, dict)
        else call
        for call in calls
    ]


def _strip_snapshot_costs(runs: Mapping[str, Any]) -> None:
    """Replace the shared execution record and scrub cost figures in each run mapping."""
    for record in runs.values():
        if not isinstance(record, dict):
            continue
        changes = record.get("changes")
        if isinstance(changes, dict) and isinstance(changes.get("note"), str):
            record["changes"] = {
                **changes,
                "note": service.visible_changes_note(changes["note"]),
            }
        evidence = record.get("evidence")
        if not isinstance(evidence, dict):
            continue
        run_record = evidence.get("record")
        if not isinstance(run_record, dict):
            continue
        visible = dict(run_record)
        visible.pop("cap", None)
        calls = visible.get("calls")
        if isinstance(calls, list):
            visible["calls"] = _calls_without_costs(calls)
        evidence["record"] = visible


def _visible_publication(layout: Layout) -> tuple[bytes, dict[str, Any] | None]:
    return _visible_scope(layout, None)


def _visible_scope(
    layout: Layout,
    folder: str | None,
    desk: market.Desk | None = None,
    *,
    show_costs: bool = False,
) -> tuple[bytes, dict[str, Any] | None]:
    admitted = _admitted_scope(layout, folder)
    if admitted is None:
        return b"null", None
    visible = sources.enrich(admitted, layout.runs)
    # This identity belongs to the HTTP projection, not the stored publication.
    visible.pop("reportFolder", None)
    if folder is not None:
        visible["reportFolder"] = folder
    workspace = visible["workspace"]
    if folder is None and "inputs" in workspace:
        # The legacy publication can retain inputs for runs removed by admission.
        workspace["inputs"] = sources.inputs_for_runs(workspace, workspace["runs"])
    for key, record in workspace["runs"].items():
        record.update(_report_metadata(workspace, record, key))
        if not record["publicationVerified"]:
            record.pop("actionTreatment", None)
    if not show_costs:
        _strip_snapshot_costs(workspace["runs"])
    visible["catalogue"] = _without_workspace(visible["catalogue"])
    visible.update(coverage.credit_bands(desk))
    return json.dumps(visible, ensure_ascii=False).encode("utf-8"), visible


def _without_workspace(catalogue: dict[str, Any]) -> dict[str, Any]:
    """The catalogue without ``workspace``: an older build wrote the service's folder there, and
    nothing reads it. Every reply that sends the catalogue drops it here."""
    return {key: value for key, value in catalogue.items() if key != "workspace"}


def _library_db_dir(layout: Layout) -> Path | None:
    library_dir = layout.engine / "library"
    return library_dir if os.path.lexists(library_store.db_path(library_dir)) else None


@contextmanager
def _publication_db(library_dir: Path) -> Iterator[sqlite3.Connection]:
    with closing(library_store.open_db(library_dir, read_only=True)) as db:
        # Pin all rows, blobs and metadata to the same publication during a writer commit.
        db.execute("BEGIN")
        yield db


def _legacy_scope(
    layout: Layout, *, state: admission.AdmissionFilter | None = None
) -> dict[str, Any] | None:
    snapshot = admission.published(layout)
    return None if snapshot is None else admission.admitted(snapshot, layout, state=state)


def _admitted_scope(
    layout: Layout, folder: str | None, *, state: admission.AdmissionFilter | None = None
) -> dict[str, Any] | None:
    library_dir = _library_db_dir(layout)
    if library_dir is not None:
        flt = admission.admitted_filter(layout) if state is None else state
        if folder is not None and (not _valid_report_folder(folder) or flt.is_hidden(folder)):
            raise http_base.refuse(404, "unknown report")
        with _publication_db(library_dir) as db:
            admitted = (
                sources.db_publication(db, flt)
                if folder is None
                else sources.db_scoped(db, flt, folder)
            )
    else:
        admitted = _legacy_scope(layout, state=state)
        if folder is not None and admitted is not None:
            admitted = sources.scoped(admitted, folder)
    if folder is not None and admitted is None:
        raise http_base.refuse(404, "unknown report")
    return admitted


def _run_publication(
    layout: Layout, encoded_folder: str, *, missing: str | None = "unknown report"
) -> dict[str, Any] | None:
    library_dir = _library_db_dir(layout)
    if library_dir is None:
        return _legacy_scope(layout)
    flt = admission.admitted_filter(layout)
    folder = unquote(encoded_folder)
    if not _valid_report_folder(folder) or flt.is_hidden(folder):
        if missing is not None:
            raise http_base.refuse(404, missing)
        return None
    with _publication_db(library_dir) as db:
        snapshot = sources.db_run(db, folder)
    if snapshot is None and missing is not None:
        raise http_base.refuse(404, missing)
    return snapshot


def _report_metadata(workspace: dict[str, Any], record: dict[str, Any], key: str) -> dict[str, Any]:
    verified = record.get("publicationVerified") is True
    return {
        "publicationVerified": verified,
        "lead": lead_summary(workspace, record, key) if verified else None,
        "assessmentScope": (record.get("assessmentScope") or "unverified")
        if verified
        else "unverified",
        "publishedAt": record.get("publishedAt") if verified else None,
    }


def _scope_query(query: str) -> str | None:
    if not query:
        return None
    if re.search(r"%(?![0-9A-Fa-f]{2})", query):
        raise http_base.refuse(400, "invalid report query")
    try:
        values = parse_qs(
            query, keep_blank_values=True, strict_parsing=True, encoding="utf-8", errors="strict"
        )
    except (UnicodeDecodeError, ValueError) as error:
        raise http_base.refuse(400, "invalid report query") from error
    if set(values) != {"run"} or len(values["run"]) != 1:
        raise http_base.refuse(400, "invalid report query")
    folder = values["run"][0]
    if not folder:
        raise http_base.refuse(400, "invalid report query")
    if not _valid_report_folder(folder):
        raise http_base.refuse(404, "unknown report")
    return folder


def _report_entries(snapshot: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    if snapshot is None:
        return {}
    workspace = snapshot["workspace"]
    workspace_runs = {run["folder"]: (key, run) for key, run in workspace["runs"].items()}
    entries = {}
    for run in snapshot["catalogue"]["real"]:
        run_id = run["id"]
        if not _valid_report_folder(run_id) or run_id not in workspace_runs:
            continue
        key, record = workspace_runs[run_id]
        entry: dict[str, Any] = {
            "id": run_id,
            "issuer": run["name"],
            "asOf": run["date"] or "",
            "pathway": record["pathway"] or "",
        }
        blocked = not_assessable_modules(workspace, record, key)
        if blocked:
            entry["not_assessable"] = blocked
        gaps = delivered_with_gaps_modules(workspace, record, key)
        if gaps:
            entry["delivered_with_gaps"] = gaps
        entries[run_id] = entry
    return entries


def _report_request(path: str) -> tuple[bool, str]:
    return _report_get_request(path)


def _report_get_request(path: str) -> tuple[bool, str]:
    listing = path == "/connected/reports"
    run_id = unquote(path.removeprefix(REPORT_PREFIX))
    if not listing and not _valid_report_folder(run_id):
        raise http_base.refuse(404, "unknown report")
    return listing, run_id


def _report_response(
    entries: dict[str, dict[str, Any]], listing: bool, run_id: str
) -> http_base.Reply:
    if listing:
        return http_base.Reply(200, {"reports": list(entries.values())})
    if run_id not in entries:
        return http_base.refuse(404, "unknown report")
    return http_base.Reply(200, entries[run_id])


def _db_report_entry(row: Mapping[str, Any]) -> dict[str, Any]:
    catalogue = json.loads(row["catalogue_json"])
    entry = {
        "id": row["folder"],
        "issuer": catalogue["name"],
        "asOf": catalogue["date"] or "",
        "pathway": row["pathway"] or "",
    }
    for field in ("not_assessable", "delivered_with_gaps"):
        if modules := json.loads(row[f"{field}_json"]):
            entry[field] = modules
    return entry


def _db_report_entries(
    db: sqlite3.Connection, flt: admission.AdmissionFilter, listing: bool, run_id: str
) -> dict[str, dict[str, Any]]:
    if flt.state_blocked:
        return {}
    if not listing:
        row = None if flt.is_hidden(run_id) else library_store.get_run_row(db, run_id)
        return {run_id: _db_report_entry(row)} if row is not None else {}
    rows = db.execute(
        """SELECT folder, issuer_name, as_of, pathway, catalogue_json,
                  not_assessable_json, delivered_with_gaps_json FROM runs
           ORDER BY coalesce(json_extract(catalogue_json, '$.name'), ''),
                    coalesce(json_extract(catalogue_json, '$.date'), '') DESC, folder"""
    )
    return {
        row["folder"]: _db_report_entry(row)
        for row in rows
        if _valid_report_folder(row["folder"]) and not flt.is_hidden(row["folder"])
    }


def _reports_reply(layout: Layout, path: str) -> http_base.Reply:
    listing, run_id = _report_request(path)
    library_dir = _library_db_dir(layout)
    if library_dir is None:
        entries = _report_entries(_legacy_scope(layout))
    else:
        flt = admission.admitted_filter(layout)
        with _publication_db(library_dir) as db:
            entries = _db_report_entries(db, flt, listing, run_id)
    return _report_response(entries, listing, run_id)


def _source_reply(layout: Layout, url: SplitResult) -> http_base.Reply:
    return _source_get_reply(layout, url)


def _source_get_reply(layout: Layout, url: SplitResult) -> http_base.Reply:
    match = sources.ADDRESS.fullmatch(url.path)
    if match is None:
        raise http_base.refuse(404, "source unavailable")
    snapshot = _run_publication(layout, match[1], missing="source unavailable")
    return sources.reply(url, layout.runs, snapshot)


def _deliverable_reply(
    match: re.Match[str], layout: Layout, query: str, assets_dir: Path | None
) -> http_base.Reply:
    snapshot = _run_publication(layout, match[1])
    if match.re is deliverables.REVIEW:
        return deliverables.review_reply(match, layout, REPORT_FOLDER, snapshot)
    serving = deliverables.Serving(query=query, assets_dir=assets_dir)
    return deliverables.reply(match, layout, REPORT_FOLDER, snapshot, serving)


def _connected_report_reply(
    layout: Layout,
    url: SplitResult,
    *,
    market_desk: market.Desk | None = None,
    signal_root: Path | None = None,
    snapshot_assets_dir: Path | None = None,
) -> http_base.Reply | None:
    return _connected_report_get(
        layout,
        url,
        market_desk=market_desk,
        signal_root=signal_root,
        snapshot_assets_dir=snapshot_assets_dir,
    )


def _connected_report_get(
    layout: Layout,
    url: SplitResult,
    *,
    market_desk: market.Desk | None,
    signal_root: Path | None,
    snapshot_assets_dir: Path | None,
) -> http_base.Reply | None:
    path = url.path
    if path == "/connected/coverage":  # Preview has no desk: the reply's market is null.
        body = coverage.coverage_for_layout(layout, desk=market_desk, signal_root=signal_root)
        return http_base.Reply(200, body, {"Cache-Control": "no-store"})
    if match := artifacts.GRAPH.fullmatch(path):
        snapshot = _run_publication(layout, match[1])
        return artifacts.reply(match, layout.engine / "runs", REPORT_FOLDER, snapshot)
    if match := deliverables.SNAPSHOT.fullmatch(path) or deliverables.REVIEW.fullmatch(path):
        return _deliverable_reply(match, layout, url.query, snapshot_assets_dir)
    if match := portfolio.PORTFOLIO.fullmatch(path):
        snapshot = _run_publication(layout, match[1], missing=None)
        basis = portfolio.attested(layout.runs, match[1], snapshot)
        return http_base.Reply(200, {"basis": basis}, {"Cache-Control": "no-store"})
    if path == "/connected/reports" or path.startswith(REPORT_PREFIX):
        return _reports_reply(layout, path)
    return None
