"""Report publication, snapshots, deliverables and their source replies."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_vii.live.schema import payload_document
from deploy_workflow import analysis_projection, credit_snapshot_html, http_base, library_index
from deploy_workflow.accounts import entitlements, store
from deploy_workflow.analysis_projection import ANALYSIS_APPLICABLE
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import service
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto

from . import (
    admission,
    artifacts,
    auth_gate,
    coverage,
    deliverables,
    library,
    market,
    portfolio,
    sources,
)
from .library_cards import delivered_with_gaps_modules, lead_summary, not_assessable_modules

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies

REPORT_FOLDER = re.compile(r"[\w. -]+")
REPORT_PREFIX = "/connected/report/"
SNAPSHOT_INDEX = "/connected/deliverables/snapshot"
SNAPSHOT_REVISION = re.compile(r"/connected/deliverables/snapshot/([A-Za-z0-9_-]{1,128})")
SNAPSHOT_PUBLISH = re.compile(r"/connected/deliverables/snapshot/([A-Za-z0-9_-]{1,128})/publish")
_LOG = logging.getLogger(__name__)


def _snapshot_identity(handler: _SignalReplies) -> tuple[int, str]:
    token = auth_gate.session_token(
        handler.headers.get_all("Cookie") or [], name=auth_gate.session_cookie_name(handler)
    )
    if handler.account is None or handler.auth_routes is None or token is None:
        raise http_base.refuse(401, "sign in first")
    csrf = hmac.digest(token.encode("ascii"), b"credit-os:snapshot:csrf:v1", "sha256").hex()
    return handler.account.id, csrf


def _require_snapshot_csrf(handler: _SignalReplies, expected: str) -> None:
    # serve_request has already required a single Origin matching the validated Host for POST.
    tokens = handler.headers.get_all("X-CSRF-Token") or []
    if (
        handler.headers.get_all("Sec-Fetch-Site") != ["same-origin"]
        or len(tokens) != 1
        or not tokens[0].isascii()
        or not hmac.compare_digest(tokens[0], expected)
    ):
        raise http_base.refuse(403, "forbidden")


@contextmanager
def _snapshot_db(
    handler: _SignalReplies, routes: _AppRoutes, *, read_only: bool
) -> Iterator[tuple[Path, sqlite3.Connection]]:
    configured = handler._service.scheduler.settings.host_private_dir
    folder = routes.host_private_dir or configured or handler.accounts
    if folder is None:
        raise http_base.refuse(503, "snapshot_store_unavailable")
    try:
        with closing(
            entitlements.open_host_private(
                folder, shared_root=handler._layout.root, read_only=read_only
            )
        ) as db:
            yield folder, db
    except entitlements.VersionConflict:
        raise http_base.refuse(409, "version_conflict") from None
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError):
        raise
    except (StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Snapshot store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "snapshot_store_unavailable") from None


def _authorized_revision(
    db: sqlite3.Connection, revision_id: str, actor: int, *, write: bool = False
) -> DelivRevisionDto:
    revision = entitlements.get_revision(db, revision_id)
    check = entitlements.can_write_private if write else entitlements.can_read_private
    if revision is None or revision.state == "withdrawn" or not check(db, revision, actor):
        raise http_base.refuse(403, "forbidden")
    return revision


def _revision_payload(revision: DelivRevisionDto) -> dict[str, object]:
    # SQLite and the publication DTO use text keys; the connected client uses safe integers.
    key = revision.id or ""
    wire_id = int(key) if key.isascii() and key.isdecimal() and len(key) <= 16 else 0
    return {
        "id": wire_id if 0 < wire_id < 2**53 and str(wire_id) == key else key,
        "version": revision.version,
        "state": revision.state,
        "run_digest": revision.run_digest,
        "analyst_state": json.loads(revision.analyst_state_json),
        "html_sha256": revision.html_sha256,
    }


def _connected_shell_get(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if url.query or routes.preview or handler.auth_routes is None or handler.account is None:
        return
    match = deliverables.SNAPSHOT.fullmatch(url.path)
    if match is None:
        return
    private = routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
    if private is None:
        return
    actor, csrf = _snapshot_identity(handler)
    serving = deliverables.Serving(
        assets_dir=routes.dist / "snapshot-assets",
        account_id=actor,
        host_private_dir=private,
        accounts_dir=handler.accounts,
        csrf_token=csrf,
    )
    raise _deliverable_reply(match, handler._layout, serving)


def _snapshot_get(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    _connected_shell_get(handler, url, routes)
    match = SNAPSHOT_REVISION.fullmatch(url.path)
    if match is None and url.path != SNAPSHOT_INDEX:
        return
    actor, token = _snapshot_identity(handler)
    headers = {"X-CSRF-Token": token, "Cache-Control": "no-store"}
    if match is None:
        raise http_base.Reply(200, {}, headers)
    with _snapshot_db(handler, routes, read_only=True) as (_, db), db:
        db.execute("BEGIN")
        revision = _authorized_revision(db, match[1], actor)
    raise http_base.Reply(200, _revision_payload(revision), headers)


def _snapshot_body(handler: _SignalReplies) -> dict[str, Any]:
    raw = handler.sized_body(256 * 1024)
    try:
        body = payload_document(raw.decode("utf-8"), exact=False)
    except UnicodeDecodeError:
        body = None
    if body is None:
        raise http_base.refuse(400, "invalid_snapshot")
    return body


def _snapshot_base_version(body: Mapping[str, object]) -> int:
    base_version = body.get("base_version")
    if type(base_version) is not int or not 0 <= base_version < 2**63 - 1:
        raise http_base.refuse(400, "invalid_base_version")
    return base_version


def _snapshot_state(state: object) -> str:
    if not isinstance(state, dict):
        raise http_base.refuse(400, "invalid_analyst_state")
    overrides = state.get("manualOverrides")
    if overrides is not None and not isinstance(overrides, dict):
        raise http_base.refuse(400, "bad_request")
    try:
        return credit_snapshot_html.safe_json_for_script(state)
    except ValueError:
        raise http_base.refuse(400, "invalid_analyst_state") from None


def _new_snapshot(layout: Layout, actor: int, body: Mapping[str, object]) -> DelivRevisionDto:
    folder, digest = body.get("run_folder"), body.get("run_digest")
    if not isinstance(folder, str) or not _valid_report_folder(folder):
        raise http_base.refuse(400, "invalid_run_folder")
    if not isinstance(digest, str) or re.fullmatch("[0-9a-f]{64}", digest) is None:
        raise http_base.refuse(400, "invalid_run_digest")
    if admission.run_owner_lookup(layout)(folder) != actor:
        raise http_base.refuse(403, "forbidden")
    _admitted_scope(layout, folder)
    path = layout.runs / folder
    if not deliverables._plain_folder(path):
        raise http_base.refuse(409, "stale_run")
    try:
        completion = library_index.report_completion(path)
        if completion.get("delivery_sha256") != digest:
            raise http_base.refuse(409, "stale_run")
        manifest = library_index.verified_delivery(path, completion)["manifest"]
        run = manifest.get("run")
        if not isinstance(run, dict):
            raise http_base.refuse(409, "stale_run")
        identity = library_index.run_identity(run)
    except (library_index.Refused, OSError):
        raise http_base.refuse(409, "stale_run") from None
    if identity["run_id"] != folder:
        raise http_base.refuse(409, "stale_run")
    return DelivRevisionDto(
        id=None,
        issuer_id=identity["issuer_id"],
        run_folder=folder,
        run_digest=digest,
        owner_id=actor,
        mnpi_label="private",  # The revision API does not establish that a run is public.
        entitlement_scope="deal",
        state="draft",
        base_version=0,
        version=1,
        supersedes_id=None,
        analyst_state_json="{}",
        html_sha256="",
        created_at=datetime.now(UTC).isoformat(),
    )


def portable_snapshot_bytes(layout: Layout, revision: DelivRevisionDto, assets_dir: Path) -> bytes:
    """Verify that the revision still points to an admitted run before rendering."""
    folder = revision.run_folder
    if not _valid_report_folder(folder):
        raise http_base.refuse(409, "stale_run")
    _admitted_scope(layout, folder)
    path = layout.runs / folder
    if not deliverables._plain_folder(path):
        raise http_base.refuse(409, "stale_run")
    try:
        run = deliverables.load_snapshot_run(layout, folder, revision)
    except (library_index.Refused, OSError):
        raise http_base.refuse(409, "stale_run") from None
    try:
        return deliverables.portable_snapshot_bytes(
            run, assets_dir=assets_dir, publication=deliverables.snapshot_publication(revision)
        )
    except library_index.Refused:
        raise http_base.refuse(409, "stale_run") from None


def _require_snapshot_publisher(db: sqlite3.Connection, actor: int) -> None:
    if not entitlements.has_feature(db, actor, "deliverables_publish"):
        raise http_base.refuse(403, "forbidden")


def _change_snapshot(
    handler: _SignalReplies, routes: _AppRoutes, revision_id: str, actor: int, *, publish: bool
) -> DelivRevisionDto:
    with _snapshot_db(handler, routes, read_only=True) as (_, db), db:
        db.execute("BEGIN")
        revision = _authorized_revision(db, revision_id, actor, write=True)
        if publish:
            _require_snapshot_publisher(db, actor)
    body = _snapshot_body(handler)
    with _snapshot_db(handler, routes, read_only=False) as (_, db), store.write_transaction(db):
        live = _authorized_revision(db, revision_id, actor, write=True)
        if publish:
            _require_snapshot_publisher(db, actor)
        base = _snapshot_base_version(body)
        if live != revision:
            raise entitlements.VersionConflict("the revision changed")
        if not publish:
            analyst = _snapshot_state(body.get("analyst_state"))
            return entitlements.save_draft(db, live, base_version=base, analyst_state_json=analyst)
        entitlements.current_draft(db, live, base)

    # Rendering can wait on shared assets. Recheck the draft and grants when freezing the edition.
    data = portable_snapshot_bytes(handler._layout, live, routes.dist / "snapshot-assets")
    digest = hashlib.sha256(data).hexdigest()
    with (
        _snapshot_db(handler, routes, read_only=False) as (folder, db),
        store.write_transaction(db),
    ):
        current = _authorized_revision(db, revision_id, actor, write=True)
        _require_snapshot_publisher(db, actor)
        if current != live:
            raise entitlements.VersionConflict("the revision changed")
        edition = entitlements.publish(db, current, base_version=base, html_sha256=digest)
        deliverables.archive_snapshot_edition(folder, digest, data)
        return edition


def _snapshot_post(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    publish = SNAPSHOT_PUBLISH.fullmatch(url.path)
    match = publish or SNAPSHOT_REVISION.fullmatch(url.path)
    if match is None and url.path != SNAPSHOT_INDEX:
        return
    actor, token = _snapshot_identity(handler)
    _require_snapshot_csrf(handler, token)
    if routes.preview:
        raise http_base.refuse(405, "read-only retained preview")
    if match is None:
        draft = _new_snapshot(handler._layout, actor, _snapshot_body(handler))
        with (
            _snapshot_db(handler, routes, read_only=False) as (_, db),
            store.write_transaction(db),
        ):
            revision = entitlements.save_draft(db, draft, base_version=0, analyst_state_json="{}")
    else:
        revision = _change_snapshot(handler, routes, match[1], actor, publish=publish is not None)
    raise http_base.Reply(200 if publish else 201, _revision_payload(revision))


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


def _strip_history_scores(record: dict[str, Any]) -> None:
    changes = record.get("changes")
    if not isinstance(changes, dict) or not isinstance(pack := changes.get("pack"), dict):
        return
    history = pack.get("run_history")
    if not isinstance(history, list):
        return
    rows = [
        {key: value for key, value in row.items() if key not in {"scorecard_avg", "scorecard_gap"}}
        if isinstance(row, dict)
        else row
        for row in history
    ]
    record["changes"] = {**changes, "pack": {**pack, "run_history": rows}}


def _visible_publication(layout: Layout) -> tuple[bytes, dict[str, Any] | None]:
    return _visible_scope(layout, None)


def _visible_scope(
    layout: Layout,
    folder: str | None,
    desk: market.Desk | None = None,
    *,
    show_costs: bool = False,
) -> tuple[bytes, dict[str, Any] | None]:
    admitted = _admitted_scope(layout, folder, refresh_analysis=True)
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
        if not analysis_projection.RELEASE_PRIMARY_DEALS or record.get("deal_hold"):
            _strip_history_scores(record)
        record.pop("trust_inputs", None)
        record.pop("valuation_inputs", None)
        record.pop(ANALYSIS_APPLICABLE, None)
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
    layout: Layout,
    folder: str | None,
    *,
    state: admission.AdmissionFilter | None = None,
    refresh_analysis: bool = False,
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
            if refresh_analysis and admitted is not None:
                _refresh_report_analysis(layout, db, admitted["workspace"]["runs"])
    else:
        admitted = _legacy_scope(layout, state=state)
        if folder is not None and admitted is not None:
            admitted = sources.scoped(admitted, folder)
    if folder is not None and admitted is None:
        raise http_base.refuse(404, "unknown report")
    return admitted


def _refresh_report_analysis(
    layout: Layout, db: sqlite3.Connection, records: Mapping[str, dict[str, Any]]
) -> None:
    for key, record in records.items():
        if not library.has_projected_analysis(record):
            continue
        row = library_store.get_run_row(db, record["folder"])
        if row is not None and row["run_key"] == key:
            library.refresh_run_analysis(layout.runs, record, row)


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
        **library.run_analysis_fields(record),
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
    match: re.Match[str], layout: Layout, serving: deliverables.Serving
) -> http_base.Reply:
    snapshot = _run_publication(layout, match[1])
    if match.re is deliverables.REVIEW:
        return deliverables.review_reply(match, layout, REPORT_FOLDER, snapshot)
    return deliverables.reply(match, layout, REPORT_FOLDER, snapshot, serving)


def _connected_report_reply(
    layout: Layout,
    url: SplitResult,
    *,
    market_desk: market.Desk | None = None,
    signal_root: Path | None = None,
    snapshot_serving: deliverables.Serving | None = None,
) -> http_base.Reply | None:
    return _connected_report_get(
        layout,
        url,
        market_desk=market_desk,
        signal_root=signal_root,
        snapshot_serving=snapshot_serving,
    )


def _connected_report_get(
    layout: Layout,
    url: SplitResult,
    *,
    market_desk: market.Desk | None,
    signal_root: Path | None,
    snapshot_serving: deliverables.Serving | None,
) -> http_base.Reply | None:
    path = url.path
    if path == "/connected/coverage":  # Preview has no desk: the reply's market is null.
        body = coverage.coverage_for_layout(layout, desk=market_desk, signal_root=signal_root)
        return http_base.Reply(200, body, {"Cache-Control": "no-store"})
    if match := artifacts.GRAPH.fullmatch(path):
        snapshot = _run_publication(layout, match[1])
        return artifacts.reply(match, layout.engine / "runs", REPORT_FOLDER, snapshot)
    if match := deliverables.SNAPSHOT.fullmatch(path) or deliverables.REVIEW.fullmatch(path):
        serving = snapshot_serving or deliverables.Serving(query=url.query)
        return _deliverable_reply(match, layout, serving)
    if match := portfolio.PORTFOLIO.fullmatch(path):
        snapshot = _run_publication(layout, match[1], missing=None)
        basis = portfolio.attested(layout.runs, match[1], snapshot)
        return http_base.Reply(200, {"basis": basis}, {"Cache-Control": "no-store"})
    if path == "/connected/reports" or path.startswith(REPORT_PREFIX):
        return _reports_reply(layout, path)
    return None
