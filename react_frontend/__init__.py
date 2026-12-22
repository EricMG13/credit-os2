"""Serve the React build through this checkout's run-start HTTP service."""

from __future__ import annotations

import gzip
import ipaddress
import json
import logging
import os
import re
import sqlite3
import sys
import threading
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager, nullcontext
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, Literal, NamedTuple, Unpack
from urllib.parse import SplitResult, parse_qs, unquote, urlsplit

from deploy_vii.bics import BICS
from deploy_vii.contracts import PATHWAY_CAP_USD, PathwayId
from deploy_vii.live.schema import too_deep
from deploy_workflow import (
    http_base,
    reference_fetch,
    reference_portfolios,
    sector_rv_refresh,
    update_library,
)
from deploy_workflow.accounts import screens as screen_store
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.cost_visibility import may_see_costs, without_costs
from deploy_workflow.accounts.office import (
    ACCOUNTS_DIR_ENV,
    PUBLIC_ORIGIN_ENV,
    configured_https_origin,
)
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox import teams
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.iq import chat as iq_chat_model
from deploy_workflow.iq import forks as iq_forks
from deploy_workflow.iq import holds as iq_holds
from deploy_workflow.iq import install, schema_1b, workbench_schema, workflows_schema
from deploy_workflow.iq import queue_schema as iq_queue_schema
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import spend as iq_spend
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq import thesis as iq_thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.platform_io import runtime_asset_path
from deploy_workflow.run_start import (
    public_sources,
    reference_portfolio,
    service,
    standing_portfolios,
)
from deploy_workflow.run_start.submissions import DraftActor, RunActor
from deploy_workflow.signal import ai_briefing, briefings
from deploy_workflow.signal import fetch as signal_fetch

from . import (
    admission,
    artifacts,
    auth_gate,
    auth_routes,
    coverage,
    deliverables,
    iq_1b,
    iq_admission,
    iq_chat,
    iq_chat_v2,
    iq_tools,
    iq_tools_s2,
    library,
    library_evidence,
    market,
    market_match,
    pathway_profile,
    portfolio,
    run_activity,
    screens,
    signal_companions,
    signal_host,
    sources,
)
from . import iq as iq_routes
from .coverage_engine import http_routes, live_builder, screens_v2_eval, watchlist_routes
from .coverage_engine.authz import CoverageAuthorizer, Principal, ScreenAccessPolicy
from .coverage_engine.live_builder import run_owner_lookup
from .coverage_engine.service import CoverageService
from .coverage_engine.signal_projection import SignalProjectionReader, projection_path
from .library import library_index_reply as _library_index
from .library_cards import (
    delivered_with_gaps_modules,
    lead_summary,
    not_assessable_modules,
)
from .passcode_routes import front_assets, read_front_page, with_renewal

PROJECT = Path(__file__).resolve().parent.parent
RUN_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}")
RUN_PAGE = re.compile(rf"/run/{RUN_ID.pattern}/?")
IQ_SESSION_PAGE = re.compile(r"/iq/s/[0-9a-f]{32}/?")
RUN_ACTIVITY = re.compile(rf"/connected/activity(?:/({RUN_ID.pattern}))?")
REPORT_PAGE = re.compile(r"/report/([^/]+)/?")
REPORT_FOLDER = re.compile(r"[\w. -]+")
REPORT_PREFIX = "/connected/report/"
STATIC_FILES = {"/data.js", "/symbol.svg", "/THIRD-PARTY-NOTICES.md"}
STATIC_DIRS = ("/assets/", "/connected-assets/", "/fonts/")
STABLE_NAME_CACHE = "public, max-age=86400"


def _valid_report_folder(folder: str) -> bool:
    return folder not in {".", ".."} and REPORT_FOLDER.fullmatch(folder) is not None


def _report_page(path: str) -> bool:
    """Match a retained library folder without extending the scheduler's run ID grammar."""
    found = REPORT_PAGE.fullmatch(path)
    folder = unquote(found[1]) if found else ""
    return _valid_report_folder(folder)


_RUN_ACTIVITY_JS = "window.RUN_ACTIVITY="
_ACTIVITY_SUFFIXES = frozenset({";window.onRunActivity&&window.onRunActivity();", ";", ""})
_SAFE_ACTIVITY_REASONS = frozenset({run_activity._CAPPED, *run_activity._STOPS.values()})


def _reject_json_constant(constant: str) -> Any:
    raise ValueError(f"invalid JSON constant {constant}")


def _sanitize_activity_row(row: Any) -> dict[str, Any] | None:
    """The row without cost keys and cap reasons; ``None`` for a row that is not an object, which
    fails closed (the caller drops it) because nothing in it can be checked."""
    if not isinstance(row, dict):
        logging.getLogger(__name__).warning("non-object activity row dropped fail-closed")
        return None
    clean = without_costs(row)
    reason = clean.get("reason")
    if isinstance(reason, str) and reason not in _SAFE_ACTIVITY_REASONS:
        clean["reason"] = service.visible_cost_error(reason)
    return clean


def _sanitized_rows(rows: Any) -> list[dict[str, Any]]:
    """The rows, cleaned; anything but a list gives none, and non-object rows are dropped."""
    if not isinstance(rows, list):
        logging.getLogger(__name__).warning("non-list activity rows dropped fail-closed")
        return []
    return [row for row in map(_sanitize_activity_row, rows) if row is not None]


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


def _strip_activity_js_payload(raw: bytes) -> bytes | None:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        logging.getLogger(__name__).warning("activity.js decode failed: %s", error)
        return None
    if not text.startswith(_RUN_ACTIVITY_JS) or too_deep(text):
        return None
    try:
        payload, end = json.JSONDecoder(parse_constant=_reject_json_constant).raw_decode(
            text, len(_RUN_ACTIVITY_JS)
        )
    except (ValueError, RecursionError) as error:
        logging.getLogger(__name__).warning("activity.js JSON parse failed: %s", error)
        return None
    suffix = text[end:]
    if not isinstance(payload, dict) or suffix.rstrip() not in _ACTIVITY_SUFFIXES:
        return None
    clean = without_costs(payload)
    if isinstance(payload.get("held"), str):
        clean["held"] = payload["held"]
    if "runs" in clean:
        rows = clean["runs"]
        if not isinstance(rows, list):
            logging.getLogger(__name__).warning("non-list activity.js runs emptied fail-closed")
            rows = []
        clean["runs"] = [row for row in map(_sanitize_activity_row, rows) if row is not None]
    try:
        encoded = json.dumps(clean, ensure_ascii=True, allow_nan=False).replace("<", "\\u003c")
    except (ValueError, RecursionError) as error:
        logging.getLogger(__name__).warning("activity.js JSON encode failed: %s", error)
        return None
    return f"{_RUN_ACTIVITY_JS}{encoded}{suffix}".encode()


def _sanitized_activity_js(reply: http_base.Reply) -> http_base.Reply:
    """Serve /activity.js with cost keys stripped, failing closed on non-standard payloads."""
    body = _strip_activity_js_payload(reply.body) if isinstance(reply.body, bytes) else None
    if body is None:
        logging.getLogger(__name__).warning("non-standard activity.js sanitized fail-closed")
        body = b'window.RUN_ACTIVITY={"runs":[]};\n'
    return http_base.Reply(reply.status, body, reply.headers)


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


def _vary(headers: dict[str, str]) -> None:
    name = next((key for key in headers if key.lower() == "vary"), "Vary")
    values = {value.strip().lower() for value in headers.get(name, "").split(",") if value.strip()}
    if "*" not in values and "accept-encoding" not in values:
        headers[name] = ", ".join((*headers.get(name, "").split(", "), "Accept-Encoding")).lstrip(
            ", "
        )


def _gzip_quality(header: str) -> float:
    """Read gzip's quality value; malformed or duplicated gzip directives fail closed."""
    direct: list[float] = []
    wildcard: list[float] = []
    for item in header.split(","):
        pieces = [piece.strip() for piece in item.split(";")]
        encoding = pieces[0].lower()
        q = 1.0
        malformed = False
        seen_q = False
        for parameter in pieces[1:]:
            if parameter.lower().startswith("q="):
                if seen_q:
                    malformed = True
                    continue
                seen_q = True
                text = parameter[2:].strip()
                if re.fullmatch(r"(?:0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)", text) is None:
                    malformed = True
                else:
                    q = float(text)
        if malformed:
            q = 0.0
        if encoding == "gzip":
            direct.append(q)
        elif encoding == "*":
            wildcard.append(q)
    if direct:
        return direct[0] if len(direct) == 1 else 0.0
    return wildcard[0] if len(wildcard) == 1 else 0.0


def _compressible(reply: http_base.Reply, path: str) -> bool:
    if path.startswith(sources.PREFIX) or not isinstance(reply.body, (bytes, bytearray)):
        return False
    media = next(
        (value.lower() for key, value in reply.headers.items() if key.lower() == "content-type"), ""
    )
    media = media.partition(";")[0].strip()
    return media.startswith("text/") or media in {
        "application/json",
        "application/javascript",
        "application/xml",
        "image/svg+xml",
    }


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


def _read_page(
    dist: Path, *, synthetic: bool, signal: bool, read_only: bool = False, sign_in: bool = False
) -> bytes:
    connected = dist / "connected.html"
    page = (connected if connected.is_file() else dist / "index.html").read_bytes()
    if b"<head>" not in page or page.count(b"connect-src 'none'") != 1:
        raise ValueError("the React build must include its offline index policy")
    mode = "preview" if read_only else "synthetic" if synthetic else "live"
    metadata = (
        '<meta name="credit-os-backend" content="legacy">'
        f'<meta name="credit-os-mode" content="{mode}">'
    )
    if signal:  # exactly where Signal is hosted: the page shows its screens
        metadata += '<meta name="credit-os-signal" content="on">'
    if sign_in:  # exactly where the live application asks for a session
        metadata += '<meta name="credit-os-sign-in" content="on">'
    page = page.replace(b"connect-src 'none'", b"connect-src 'self'", 1)
    page = page.replace(b"<head>", b"<head>" + metadata.encode("ascii"), 1)
    return page.replace(b'src="./', b'src="/').replace(b'href="./', b'href="/')


def _asset_path(dist: Path, path: str) -> tuple[Path, str, bool] | None:
    if path in STATIC_FILES:
        return dist, path, True
    for prefix in STATIC_DIRS:
        if path.startswith(prefix):
            return dist / prefix.strip("/"), path.removeprefix(prefix), False
    return None


def _static_cache(path: str, relative: str, *, sign_in: bool = False) -> str | None:
    """The Cache-Control of a static file: a hash-named build file never changes; a font or the
    symbol keeps its name across releases, so it is fresh for a day only; any other gets none
    (or no-store when sign-in is enabled)."""
    if path.startswith(("/assets/", "/connected-assets/")) and re.search(
        r"-[A-Za-z0-9_-]{8,}\.", relative
    ):
        scope = "private" if sign_in else "public"
        return f"{scope}, max-age=31536000, immutable"
    if path in auth_gate.SIGN_IN_ASSETS:
        return STABLE_NAME_CACHE
    if path.startswith("/fonts/") and relative.endswith(".woff2"):
        return "private, max-age=86400" if sign_in else STABLE_NAME_CACHE
    return "no-store" if sign_in else None


_IQ_PAGES = frozenset({"/iq", "/iq/admin", "/iq/memory"})


def _iq_page(path: str) -> bool:
    return path.removesuffix("/") in _IQ_PAGES or bool(IQ_SESSION_PAGE.fullmatch(path))


def _app_page(path: str, *, signal: bool = False, sign_in: bool = False) -> bool:
    """Whether ``path`` is a page of the app; ``/signal`` only where Signal is hosted."""
    return bool(
        path in {"/", "/index.html"}
        or path.removesuffix("/")
        in {"/start", "/runs", "/coverage", "/landing", "/admin", "/settings", "/help"}
        or (sign_in and (path in {"/workspace", "/workspace/"} or _iq_page(path)))
        or (signal and path in signal_host.PAGE_PATHS)
        or RUN_PAGE.fullmatch(path)
        or _report_page(path)
    )


def _report_request(path: str) -> tuple[bool, str]:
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
    match = sources.ADDRESS.fullmatch(url.path)
    if match is None:
        raise http_base.refuse(404, "source unavailable")
    snapshot = _run_publication(layout, match[1], missing="source unavailable")
    return sources.reply(url, layout.runs, snapshot)


def _require_writable(read_only: bool) -> None:
    if read_only:
        raise http_base.refuse(405, "read-only retained preview")


def _activity_reply(layout: Layout, run_id: str | None, show_costs: bool) -> http_base.Reply:
    """One run by its ID, or the runs in progress; replies strip cost figures and cap reasons."""
    if not run_id:
        listed = run_activity.listing(layout)
        if show_costs:
            return listed
        if not isinstance(listed.body, dict):
            logging.getLogger(__name__).warning("non-object activity listing emptied fail-closed")
            return http_base.Reply(listed.status, {"runs": [], "ended": []}, listed.headers)
        body = {
            **listed.body,
            "runs": _sanitized_rows(listed.body.get("runs", [])),
            "ended": _sanitized_rows(listed.body.get("ended", [])),
        }
        return http_base.Reply(listed.status, body, listed.headers)
    one = run_activity.reply(layout, run_id)
    if show_costs:
        return one
    return http_base.Reply(one.status, _sanitize_activity_row(one.body) or {}, one.headers)


def _connected_reply(  # noqa: PLR0913 - the market inputs are keyword-only additions
    layout: Layout,
    url: SplitResult,
    context: dict[str, Any],
    caps: Mapping[PathwayId, str],
    run_access: dict[str, Any] | None = None,
    *,
    market_desk: market.Desk | None = None,
    signal_root: Path | None = None,
    show_costs: bool = False,
    snapshot_assets_dir: Path | None = None,
) -> http_base.Reply | None:
    path = url.path
    if path == "/connected/context":
        answer = {
            "copilot_models": {},
            **context,
            "submission_caps_usd": caps,
            "pathway_profiles": pathway_profile.profiles(layout),
            "bics": {"l1": list(BICS), "l2ByL1": {k: list(v) for k, v in BICS.items()}},
        }
        if not show_costs:
            answer = without_costs(answer)
        if run_access is not None:
            answer["run_access"] = run_access
        return http_base.Reply(200, answer)
    if match := RUN_ACTIVITY.fullmatch(path):  # one run by its ID, or the runs in progress
        return _activity_reply(layout, match[1], show_costs)
    if path == "/connected/library":
        return _library_index(layout, market_desk=market_desk, signal_root=signal_root)
    if path == "/connected/snapshot":
        folder = _scope_query(url.query)
        payload, _ = _visible_scope(layout, folder, market_desk, show_costs=show_costs)
        return http_base.Reply(
            200, payload, {"Content-Type": http_base.JSON, "Cache-Control": "no-store"}
        )
    if path.startswith(sources.PREFIX):
        return _source_reply(layout, url)
    return _connected_report_reply(
        layout,
        url,
        market_desk=market_desk,
        signal_root=signal_root,
        snapshot_assets_dir=snapshot_assets_dir,
    )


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


def _form_template(*, synthetic: bool) -> dict[str, Any]:
    """The context the start form opens from: the example case's settings, without its issuer.

    The issuer is the analyst's to name, so its name and ID reach the form empty and the form
    shows an example only as a placeholder (audit J2-002)."""
    source = runtime_asset_path("cases/context/research-minimal.json", root=PROJECT)
    template: dict[str, Any] = json.loads(source.read_bytes())
    template["identity"].update(issuer_name="", issuer_id="")
    # Neither asked nor defaulted: docs/rulings/2026-11-16-reporting-currency-from-sources.md
    template["run"].pop("reporting_currency", None)
    if synthetic:
        template["run"]["case_kind"] = "synthetic"
        # The canned handoffs carry April 2025 periods; the form must open on a date a Full
        # walkthrough admits (proof.admission.FULL_DATES), not the example case's own date.
        template["run"]["as_of"] = "2025-04-30"
    return template


class _SignalReplies(service.Handler):
    """The run start handler whose replies under ``/signal/api/`` carry Signal's headers where
    `hosted` is a host (``signal_host.reply_headers``)."""

    hosted: signal_host.SignalHost | None = None
    raw_requestline: bytes  # set by http.server before any reply; its stubs do not list it
    accounts: Path | None = None  # the resolved account store folder where sign-in is on
    account: account_store.Account | None = None  # who the gate found (None without a session)
    auth_routes: auth_routes.AuthRoutes | None = None
    local_user_id: int | None = None
    renewed: str | None = None  # the session token the gate extended in this request, if any

    def parse_request(self) -> bool:
        self.renewed = None  # one request's state: a kept-alive connection starts the next clean
        self.account = None
        return super().parse_request()

    def draft_actor(self) -> DraftActor | None:
        preparer = _draft_preparer(self.accounts, self.account)
        return None if preparer is None else DraftActor(preparer.id)

    def check_origin(self) -> None:
        super().check_origin()
        if self.local_user_id is not None and self.accounts is not None:
            if getattr(self.server, "origin_scheme", "http") != "http" or not _is_loopback_peer(
                self.client_address[0]
            ):
                raise http_base.refuse(403, "local-user mode requires loopback HTTP")
            db = account_store.open_db(self.accounts, create=False)
            try:
                account = account_store.account_by_id(db, self.local_user_id)
            finally:
                db.close()
            if account is None or account.disabled:
                # "mode" lets the page choose Reload: local mode has no sign-in page to link to.
                raise http_base.Reply(401, {"error": "sign in first", "mode": "local"})
            self.account = account
            return
        router = self.auth_routes
        if router is not None:
            self.account, _token, self.renewed = auth_gate.check_and_renew(
                self,
                router.accounts,
                lambda path: _app_page(path, signal=self.hosted is not None, sign_in=True),
                is_open=router.is_open,
            )
        elif self.accounts is not None:
            # A store with no sign-in routes cannot read a session: refuse, do not serve unchecked.
            logging.getLogger(__name__).warning(
                "account store has no sign-in routes; request refused"
            )
            policy = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
            raise http_base.Reply(401, {"error": "sign in first"}, policy)

    def end_headers(self) -> None:
        # Here, as the base's own: every reply passes, those http.server writes itself included.
        for name, value in signal_host.reply_headers(self.hosted, self.raw_requestline).items():
            self.send_header(name, value)
        super().end_headers()

    def _auth_get(self, url: SplitResult) -> None:
        router = self.auth_routes
        if router is not None:
            reply = router.get(self, url, self.account)
            if reply is not None:
                raise reply

    def _auth_post(self, url: SplitResult) -> None:
        router = self.auth_routes
        if router is not None:
            reply = router.post(self, url, self.account)
            if reply is not None:
                raise reply


def _auth_me(
    accounts: Path | None,
    url: SplitResult,
    account: account_store.Account | None,
    *,
    local: bool = False,
) -> None:
    """Where sign-in is on, answer ``GET /auth/me``: the signed-in account, or none."""
    if accounts is None or url.path != "/auth/me":
        return
    headers = {} if local else {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
    if not local and (url.query or url.fragment):
        raise http_base.Reply(400, {"error": "invalid account request"}, headers)
    shown: dict[str, Any] | None = None
    if account is not None:
        shown = {
            "id": account.id,
            "display_name": account.display_name,
            "profile_type": account.profile_type,
        }
        if local:
            shown["local"] = True
    raise http_base.Reply(200, {"account": shown}, headers)


def _only_get(accounts: Path | None, path: str) -> None:
    """``/auth/me`` answers GET only (reached with a session; the gate refused the rest)."""
    if accounts is not None and path == "/auth/me":
        raise http_base.Reply(405, {"error": "method not allowed"}, {"Allow": "GET"})


def _run_access(
    accounts: Path | None, account: account_store.Account | None
) -> dict[str, Any] | None:
    """The per-request runner role and display name, only when account sign-in is enabled."""
    if accounts is None:
        return None
    can_prepare = account is not None and account.profile_type in service.PREPARERS
    name = account_store.effective_analyst_name(account) if can_prepare and account else None
    return {"can_prepare": can_prepare, "analyst_name": name}


def _draft_preparer(
    accounts: Path | None, account: account_store.Account | None
) -> account_store.Account | None:
    if accounts is None:
        return None
    if account is None or account.profile_type not in service.PREPARERS:
        raise http_base.refuse(403, service.PREPARATION_DENIAL)
    return account


def _run_actor(accounts: Path | None, account: account_store.Account | None) -> RunActor | None:
    """Build the trusted actor only for an enabled Analyst/Admin with a canonical name."""
    preparer = _draft_preparer(accounts, account)
    if preparer is None:
        return None
    name = account_store.effective_analyst_name(preparer)
    if name is None:
        raise http_base.refuse(400, "an Admin must set your analyst name")
    return RunActor(preparer.id, name)


def _require_run_preparer(handler: _SignalReplies, method: str, path: str) -> None:
    """Refuse a signed-in Reader before the run-start handler reads a body or touches a draft."""
    if handler.accounts is None or not service.requires_preparer(method, path):
        return
    if handler.account is None or handler.account.profile_type not in service.PREPARERS:
        raise http_base.refuse(403, service.PREPARATION_DENIAL)


class _AppRoutes(NamedTuple):
    dist: Path
    page: bytes
    context: dict[str, Any]
    caps: Mapping[PathwayId, str]
    signal: signal_host.SignalHost | None
    rv_configured: bool | None
    market_desk: market.Desk | None
    screens: screen_store.Store | None = None
    watchlists: WatchlistStore | None = None
    coverage_v2: CoverageService | None = None
    preview: bool = False
    coverage_gate: http_base.AdmissionGate | None = None
    signal_reader: SignalProjectionReader | None = None
    iq: iq_routes.Deps | iq_routes.Off | None = None
    iq_chat: iq_chat.Deps | iq_routes.Off | None = None
    iq_1b: iq_1b.Deps | iq_routes.Off | None = None
    iq_chat_v2: iq_chat_v2.Deps | iq_routes.Off | None = None


def _db_issuer_scope(db: sqlite3.Connection, flt: admission.AdmissionFilter) -> dict[str, Any]:
    catalogue, records = [], {}
    for row in db.execute("SELECT folder, run_key, catalogue_json, run_summary_json FROM runs"):
        if not flt.is_hidden(row["folder"]):
            catalogue.append(json.loads(row["catalogue_json"]))
            records[row["run_key"]] = json.loads(row["run_summary_json"])
    sources.order_catalogue(catalogue)
    return {
        "catalogue": {"real": catalogue},
        "workspace": {"runs": records},
    }


def _issuer_scope(layout: Layout) -> dict[str, Any] | None:
    library_dir = _library_db_dir(layout)
    if library_dir is None:
        return _legacy_scope(layout)
    flt = admission.admitted_filter(layout)
    if flt.state_blocked:
        return None
    with _publication_db(library_dir) as db:
        return _db_issuer_scope(db, flt)


def _library_issuers(layout: Layout) -> list[Any]:
    scope = _issuer_scope(layout)
    if scope is None:
        return []
    # signal_root is None on purpose: these are the Library's own identities, the target Signal's
    # automatic link (issuers.link_key) matches against, never matched with the RV book. Adding
    # Signal-linked names would make a link justify itself and break _unlink's "would an automatic
    # link remain" test.
    return screens.library_issuers(
        market.issuer_identities(scope, None),
        screens.library_details(scope),
        screens.library_runs(scope),
    )


def _screens_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    signal_root = routes.signal.loop.root if routes.signal is not None else None
    reply = screens.reply(handler, url, routes.screens, handler.account)
    if reply is None:
        reply = screens.links_reply(
            handler,
            url,
            handler.account,
            signal_root,
            lambda: _library_issuers(handler._layout),
            on_link_change=routes.signal.publish_projection if routes.signal is not None else None,
        )
    if reply is not None:
        raise reply


def _market_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    reply = market.admin_reply(
        handler,
        url,
        routes.market_desk,
        handler.account,
        lambda: market.issuer_identities(
            _issuer_scope(handler._layout),
            routes.signal.loop.root if routes.signal is not None else None,
        ),
    )
    if reply is None:
        reply = market_match.match_reply(
            handler, url, routes.market_desk, handler.accounts, handler.account
        )
    if reply is not None:
        raise reply


def _watchlists_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    reply = watchlist_routes.reply(handler, url, routes.watchlists, handler.account)
    if reply is not None:
        raise reply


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
    if url.path.startswith(iq_routes.PREFIX + "/"):
        reply = iq_routes.reply(handler, url, routes.iq, handler.account)
        if reply is not None:
            raise reply


def _coverage_v2_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if not http_routes.is_coverage_v2_path(url.path):
        return
    if not routes.preview and handler.account is None:
        body = {"error": "unauthorized", "message": "Sign in or configure --local-user."}
        raise http_base.Reply(401, body, {"Cache-Control": "no-store"})
    mode: Literal["preview", "local_user", "account"] = "preview"
    if not routes.preview:
        mode = "local_user" if handler.local_user_id is not None else "account"
    reply = http_routes.reply(
        handler, url, routes.coverage_v2, Principal(handler.account, mode), routes.coverage_gate
    )
    if reply is not None:
        raise reply


def _library_principal(handler: _SignalReplies, *, preview: bool) -> Principal:
    if preview:
        return Principal(handler.account, "preview")
    local = handler.local_user_id is not None or handler.accounts is None
    return Principal(handler.account, "local_user" if local else "account")


def _library_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if url.path not in {"/connected/library", "/connected/library/evidence"}:
        return
    if handler.command != "GET":
        raise http_base.Reply(
            405,
            {"error": "method_not_allowed", "message": "Method not allowed."},
            {"Allow": "GET", "Cache-Control": "no-store"},
        )
    principal = _library_principal(handler, preview=routes.preview)
    library.check_principal(principal)
    if url.path == "/connected/library/evidence":
        raise library_evidence.evidence_reply_for_layout(handler._layout, url, principal)
    sig_root = routes.signal.loop.root if routes.signal is not None else None
    ctx = library.LibraryContext(
        routes.market_desk,
        sig_root,
        routes.signal_reader,
        routes.watchlists,
        principal,
        routes.preview,
    )
    raise _library_index(handler._layout, library_ctx=ctx)


def _signal_companions_request(
    handler: _SignalReplies, url: SplitResult, routes: _AppRoutes
) -> None:
    if not signal_companions.is_signal_companion_path(url.path):
        return
    if routes.preview or routes.signal is None:
        raise http_base.refuse(404, "Signal companions are unavailable here.")
    if handler.account is None:
        body = {"error": "unauthorized", "message": "Sign in or configure --local-user."}
        raise http_base.Reply(401, body, {"Cache-Control": "no-store"})
    mode: Literal["local_user", "account"] = (
        "local_user" if handler.local_user_id is not None else "account"
    )
    principal = Principal(handler.account, mode)
    reply = signal_companions.reply(
        handler,
        url,
        principal,
        signal_companions.CompanionDeps(
            handler._layout, watchlists=routes.watchlists, market_desk=routes.market_desk
        ),
    )
    if reply is not None:
        raise reply


_PAGE_HEADERS = {
    "Content-Type": "text/html; charset=utf-8",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}
_NOT_ADDRESSES = ("/connected/", "/api/", "/signal/api/", "/auth/", "/library/", *STATIC_DIRS)
_NOT_ADDRESS_PATHS = frozenset({"/signal/api", "/activity.js", "/sign-in", *STATIC_FILES})


def _is_browser_address(path: str, accept: str) -> bool:
    """Whether an unanswered GET is a page address a browser asked for (not an API or file path)."""
    return (
        "text/html" in accept.lower()
        and path not in _NOT_ADDRESS_PATHS
        and not path.startswith(_NOT_ADDRESSES)
    )


def _other_method(
    handler: _SignalReplies, signal: signal_host.SignalHost | None, routes: _AppRoutes
) -> None:
    """Run the gate before the connected routes check the method."""
    path = urlsplit(handler.path).path
    if watchlist_routes.is_watchlist_path(path):
        handler.serve_request(lambda url: _watchlists_request(handler, url, routes))
    elif iq_1b.is_1b_path(path):
        handler.serve_request(lambda url: _iq_1b_request(handler, url, routes))
    elif iq_chat_v2.is_v2_path(path) or iq_chat.is_chat_path(path):
        handler.serve_request(lambda url: _iq_chat_any_request(handler, url, routes))
    elif iq_routes.is_iq_path(path):
        handler.serve_request(lambda url: _iq_request(handler, url, routes))
    elif http_routes.is_coverage_v2_path(path):
        handler.serve_request(lambda url: _coverage_v2_request(handler, url, routes))
    elif path in {market.ADMIN_PATH, market_match.MATCH_PATH}:
        handler.serve_request(lambda url: _market_request(handler, url, routes))
    else:
        signal_host.other_method(handler, signal)


def _app_put(handler: _SignalReplies, routes: _AppRoutes) -> None:
    path = urlsplit(handler.path).path
    if watchlist_routes.is_watchlist_path(path):
        handler.serve_request(lambda url: _watchlists_request(handler, url, routes))
    elif iq_1b.is_1b_path(path):
        handler.serve_request(lambda url: _iq_1b_request(handler, url, routes))
    elif iq_chat_v2.is_v2_path(path):
        handler.serve_request(lambda url: _iq_chat_v2_request(handler, url, routes))
    elif iq_chat.is_chat_path(path):
        handler.serve_request(lambda url: _iq_chat_request(handler, url, routes))
    elif path.startswith(screens.PREFIX + "/"):
        handler.serve_request(lambda url: _screens_request(handler, url, routes))
    else:
        _other_method(handler, routes.signal, routes)


def _app_get(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    path = url.path
    handler._auth_get(url)
    _watchlists_request(handler, url, routes)
    _iq_1b_request(handler, url, routes)
    _iq_chat_v2_request(handler, url, routes)
    _iq_chat_request(handler, url, routes)
    _iq_request(handler, url, routes)
    _coverage_v2_request(handler, url, routes)
    _library_request(handler, url, routes)
    _market_request(handler, url, routes)
    _screens_request(handler, url, routes)
    _signal_companions_request(handler, url, routes)
    if path == "/connected/sector-rv/status":
        if routes.rv_configured is None:
            raise http_base.refuse(404, "Bloomberg runner status is unavailable")
        raise http_base.Reply(200, {"configured": routes.rv_configured})
    if path in auth_gate.LIBRARY_PATHS:
        raise http_base.Reply(308, b"", {"Location": "/"})
    if _app_page(path, signal=routes.signal is not None, sign_in=handler.accounts is not None):
        raise http_base.Reply(200, routes.page, _PAGE_HEADERS)
    signal_host.divert(routes.signal, handler, url)
    _auth_me(handler.accounts, url, handler.account, local=handler.local_user_id is not None)
    run_access = _run_access(handler.accounts, handler.account)
    reply = _connected_reply(
        handler._layout,
        url,
        routes.context,
        routes.caps,
        run_access,
        market_desk=routes.market_desk,
        signal_root=routes.signal.loop.root if routes.signal is not None else None,
        show_costs=may_see_costs(handler.accounts, handler.account),
        snapshot_assets_dir=routes.dist / "snapshot-assets",
    )
    if reply is not None:
        raise reply
    if asset := _asset_path(routes.dist, path):
        base, relative, direct = asset
        cache = _static_cache(path, relative, sign_in=handler.accounts is not None)
        raise handler._file(base, relative, direct=direct, cache_control=cache)
    if path == "/activity.js":
        file_reply = handler._file(handler._layout.engine, "activity.js", direct=True)
        if may_see_costs(handler.accounts, handler.account):
            raise file_reply
        raise _sanitized_activity_js(file_reply)
    _require_run_preparer(handler, "GET", path)
    service.Handler._get(handler, url)
    if _is_browser_address(path, handler.headers.get("Accept", "")):
        # An unknown address typed in a browser: the app's own "Page not found" screen, still 404.
        raise http_base.Reply(404, routes.page, _PAGE_HEADERS)


def _handler(
    routes: _AppRoutes,
    *,
    read_only: bool = False,
) -> type[_SignalReplies]:
    routes = routes._replace(preview=True) if read_only else routes
    signal = routes.signal

    class Handler(_SignalReplies):
        hosted = signal

        def run_actor(self) -> RunActor | None:
            return _run_actor(self.accounts, self.account)

        def may_see_costs(self) -> bool:
            return may_see_costs(self.accounts, self.account)

        def send_reply(self, reply: http_base.Reply) -> None:
            renewed, self.renewed = self.renewed, None  # taken once: an error reply never renews
            if renewed is not None and self.accounts is not None and reply.status < 500:
                reply = with_renewal(self, reply, renewed, self.accounts)
            if isinstance(reply.body, bytes):
                body, headers = reply.body, dict(reply.headers)
            else:
                body = json.dumps(reply.body, ensure_ascii=False).encode("utf-8")
                headers = {
                    "Content-Type": http_base.JSON,
                    **{k: v for k, v in reply.headers.items() if k.lower() != "cache-control"},
                    "Cache-Control": "no-store",
                }
            cookies = reply.cookies
            response = http_base.Reply(reply.status, body, headers, cookies=cookies)
            if _compressible(response, self.path):
                _vary(headers)
                quality = _gzip_quality(self.headers.get("Accept-Encoding", ""))
                if quality > 0:
                    compressed = gzip.compress(body, mtime=0)
                    if len(body) >= 256 and len(compressed) < len(body):
                        headers["Content-Encoding"] = "gzip"
                        response = http_base.Reply(
                            reply.status, compressed, headers, cookies=cookies
                        )
                    else:
                        response = http_base.Reply(reply.status, body, headers, cookies=cookies)
                else:
                    response = http_base.Reply(reply.status, body, headers, cookies=cookies)
            super().send_reply(response)

        def _post(self, url: SplitResult) -> None:
            self._auth_post(url)
            _watchlists_request(self, url, routes)
            _iq_1b_request(self, url, routes)
            _iq_chat_v2_request(self, url, routes)
            _iq_chat_request(self, url, routes)
            _iq_request(self, url, routes)
            _coverage_v2_request(self, url, routes)
            _library_request(self, url, routes)
            _market_request(self, url, routes)
            _screens_request(self, url, routes)
            _signal_companions_request(self, url, routes)
            _only_get(self.accounts, url.path)
            _require_run_preparer(self, "POST", url.path)
            signal_host.divert(signal, self, url)
            _require_writable(read_only)
            super()._post(url)

        def _delete(self, url: SplitResult) -> None:
            _watchlists_request(self, url, routes)
            _iq_1b_request(self, url, routes)
            _iq_chat_v2_request(self, url, routes)
            _iq_chat_request(self, url, routes)
            _iq_request(self, url, routes)
            _coverage_v2_request(self, url, routes)
            _library_request(self, url, routes)
            _market_request(self, url, routes)
            _screens_request(self, url, routes)
            _signal_companions_request(self, url, routes)
            _only_get(self.accounts, url.path)
            _require_run_preparer(self, "DELETE", url.path)
            signal_host.divert(signal, self, url)
            _require_writable(read_only)
            super()._delete(url)

        def _other_method(self) -> None:
            _other_method(self, signal, routes)

        do_PATCH = do_HEAD = do_OPTIONS = _other_method

        def do_PUT(self) -> None:
            _app_put(self, routes)

        def _get(self, url: SplitResult) -> None:
            _app_get(self, url, routes)

        def _publication(self, folder: str | None = None) -> tuple[bytes, dict[str, Any] | None]:
            return _visible_scope(self._layout, folder, show_costs=self.may_see_costs())

    return Handler


class Server(service._Server):
    """The application's server: the run start service's, and the Signal it hosts (None in the
    read-only preview and in synthetic mode)."""

    signal: signal_host.SignalHost | None = None
    market_desk: market.Desk | None = None
    coverage_v2: CoverageService | None = None
    accounts: Path | None = None
    unnamed_local_user: str | None = None  # the local user's name when it yields no analyst name


def _is_inside(folder: Path, root: Path) -> bool:
    """Whether ``folder`` is ``root`` or under it by file identity (a case variant or an alias of
    the volume names the same folder): ``folder`` itself or any ancestor that exists is the same
    file as ``root``. Creates nothing. ``root`` is stat-ed first, and again by each comparison: if
    it is gone the check has nothing to compare with. Raises ``ValueError`` then (see
    ``_same_file``)."""
    try:
        os.stat(root)
    except FileNotFoundError:
        raise ValueError("sign-in needs the shared folder to exist") from None
    return any(_same_file(p, root) for p in (folder, *folder.parents))


def _same_file(path: Path, root: Path) -> bool:
    """Whether the two paths are the same file. False for a path that does not exist. Raises
    ``ValueError`` when the shared folder itself (``root``) is gone."""
    try:
        return os.path.samefile(path, root)
    except FileNotFoundError:
        # A path that does not exist, or vanished during the check, is not the shared folder;
        # the shared folder itself going away leaves nothing to compare with.
        if not root.exists():
            raise ValueError("sign-in needs the shared folder to exist") from None
        return False


def _accounts_folder(root: Path, accounts_dir: Path | None) -> Path | None:
    """Resolve and open the selected account store, preserving its startup refusals."""
    if accounts_dir is None:
        return None
    if not accounts_dir.is_absolute():  # before resolving: the store's own refusal, first
        raise account_store.StoreError(account_store.RELATIVE_FOLDER)
    if not root.exists():  # so the identity check below always has a root to compare with
        raise ValueError("sign-in needs the shared folder to exist")
    folder = accounts_dir.resolve()
    if (
        folder.is_relative_to(root.resolve())
        or _is_inside(accounts_dir, root)
        or _is_inside(folder, root)
    ):
        raise ValueError("the account store's folder must not be inside the shared folder")
    account_store.open_db(folder).close()
    return folder


def _offline_resolve(host: str) -> Iterator[str]:
    """The ruled synthetic-mode behaviour (not a stand-in): a synthetic run fetches nothing, so no
    lookup or connection is made. Each fetchable standing key records this refusal as its failure
    in the run root, which stops later automatic fetches there, so the root must be throwaway
    (``proof/serve.py`` enforces an empty one)."""
    raise signal_fetch.FetchRefused("a synthetic run fetches nothing")


def _server_settings(
    environment: Mapping[str, str],
    accounts_dir: Path | None,
    local_user: str | None,
    *,
    preview: bool = False,
    sign_in: bool = False,
) -> tuple[Path | None, str | None]:
    """Validate live settings and select the store before opening it."""
    if not preview and any(
        key in environment for key in ("CREDIT_OS_ENTRA_TENANT", "CREDIT_OS_ENTRA_CLIENT")
    ):
        raise ValueError(
            "CREDIT_OS_ENTRA_TENANT and CREDIT_OS_ENTRA_CLIENT are no longer used: "
            "Credit OS signs people in with invite codes and passcodes. "
            "Remove them and start again."
        )
    _check_local_user(local_user, environment, preview=preview, sign_in=sign_in)
    if preview:
        if sign_in:
            raise ValueError("sign-in is for the live application only")
        return None, None

    env_dir = environment.get(ACCOUNTS_DIR_ENV)
    folder = accounts_dir if accounts_dir is not None else (Path(env_dir) if env_dir else None)
    if folder is None and PUBLIC_ORIGIN_ENV in environment:
        raise ValueError(
            "the office address needs the account store's folder (--accounts-dir or "
            "CREDIT_OS_ACCOUNTS_DIR)"
        )
    if folder is None and (sign_in or local_user is not None):
        raise ValueError("sign-in needs the account store's folder")
    return folder, configured_https_origin(environment)


def _apply_https_origin(server: Server, https_origin: str | None) -> None:
    if https_origin is None:
        return
    host = urlsplit(https_origin).netloc
    server.allowed_hosts = frozenset((host, f"{host}:443"))
    server.advertised_port = 443
    server.origin_scheme = "https"


def _is_loopback_peer(peer: object) -> bool:
    try:
        return ipaddress.ip_address(str(peer).partition("%")[0]).is_loopback
    except ValueError:
        return False


def _check_local_user(
    local_user: str | None,
    environment: Mapping[str, str],
    *,
    preview: bool,
    sign_in: bool,
) -> None:
    if local_user is None:
        return
    if preview:
        raise ValueError("local-user mode is for the live application only")
    if sign_in:
        raise ValueError("local-user mode cannot be combined with sign-in mode")
    if PUBLIC_ORIGIN_ENV in environment:
        raise ValueError("local-user mode cannot be combined with the HTTPS origin")
    account_store.validate_local_name(local_user)


def _unnamed(account: account_store.Account | None) -> str | None:
    """The account's display name when it yields no analyst name, else None."""
    if account is None or account_store.effective_analyst_name(account) is not None:
        return None
    return account.display_name


def _screen_store(
    accounts: Path, layout: Layout, local: account_store.Account | None, *, preview: bool
) -> screen_store.Store:
    """The saved-screen store, judging sharing and background alerts with the Coverage access
    matrix under each screen owner's principal (spec 4.2). Preview reads no watchlist or run."""

    def account(account_id: int) -> account_store.Account | None:
        with closing(account_store.open_db(accounts, create=False)) as db:
            return account_store.account_by_id(db, account_id)

    authorizer = CoverageAuthorizer(
        None if preview else WatchlistStore(accounts),
        # Screen checks outlive a single request and must see newly recorded run owners.
        None if preview else run_owner_lookup(layout),
    )
    local_id = local.id if local is not None else None
    return screen_store.Store(accounts, ScreenAccessPolicy(authorizer, account, local_id))


def _ensure_local_account(accounts: Path, local_user: str) -> account_store.Account:
    db = account_store.open_db(accounts)
    try:
        return account_store.ensure_local_admin(db, local_user, now=datetime.now(UTC))
    finally:
        db.close()


def _connected_scheduler(
    root: Path,
    launcher: tuple[str, ...] | None,
    copilot_models: Mapping[str, frozenset[str]] | None,
) -> Scheduler:
    if launcher is not None:
        from proof import launcher_command
        from proof.admission import submission_blocker

        return Scheduler(
            Settings(
                root,
                launcher=launcher,
                poll_seconds=0.2,
                copilot_models=None,
                submission_blocker=submission_blocker if launcher == launcher_command() else None,
                publish_on_start=False,
            )
        )
    return Scheduler(
        Settings(
            root,
            teams=teams.config_from_environment(teams.CONNECTED_PAGES),
            copilot_models=copilot_models or {},
            publish_on_start=False,
        )
    )


@contextmanager
def _screen_notifications(
    store: screen_store.Store | None,
    layout: Layout,
    desk: market.Desk | None,
    hosted: signal_host.SignalHost | None,
    **options: Unpack[screens_v2_eval.Options],
) -> Iterator[None]:
    """Run the notification evaluator beside the live application (never in the read-only
    preview or synthetic mode, which have no market desk)."""
    if store is None or desk is None:
        yield
        return
    signal_root = hosted.loop.root if hosted is not None else None
    service = options.get("v2_service")

    def _scope() -> dict[str, Any] | None:
        flt = admission.admitted_filter(layout)
        return None if flt.state_blocked else _admitted_scope(layout, None, state=flt)

    sources = screens.Sources(
        scope=_scope,
        library=lambda: _library_issuers(layout),
        coverage=coverage.coverage,
        desk=desk,
        read_at=lambda: desk.snapshot().read_at,
        signal_root=signal_root,
        publication=layout.engine / "library" / "data.js",
        watchlists=service.watchlist_store if service else None,
        portfolios=lambda: (
            live_builder._standing_read(layout, False)[0],
            live_builder._run_portfolio_revisions(layout, False),
        ),
        signal_projection_path=projection_path(signal_root) if signal_root else None,
        admitted_folders=lambda: admission.admitted_run_folders(layout),
    )
    with screens.notifications(store, sources, **options):
        yield


def _account_lookup(accounts: Path | None, account_id: int) -> account_store.Account | None:
    if accounts is None:
        return None
    with closing(account_store.open_db(accounts, create=False)) as db:
        return account_store.account_by_id(db, account_id)


def _coverage_resources(
    resources: ExitStack,
    layout: Layout,
    accounts: Path | None,
    preview: bool,
) -> tuple[
    market.Desk | None,
    WatchlistStore | None,
    CoverageService,
    http_base.AdmissionGate,
    SignalProjectionReader,
]:
    desk = resources.enter_context(market.running_desk(layout.root, live=not preview))
    watchlists = WatchlistStore(accounts) if accounts is not None else None
    root = None if preview else layout.root
    deps = live_builder.LiveDeps(layout, desk, root, watchlists, preview)
    cov, reader = live_builder.make_coverage_service(deps)
    resources.callback(reader.close)
    gate = resources.enter_context(closing(http_base.AdmissionGate()))
    return desk, watchlists, cov, gate, reader


_BRIEFING_ROLES = {"reader": "reader", "analyst": "writer", "admin": "owner"}


def _principal_lookup(
    accounts: Path | None, local_account: account_store.Account | None
) -> ai_briefing.PrincipalLookup | None:
    if accounts is None:
        return None

    def lookup(reference: str) -> briefings.ScopePrincipal | None:
        with closing(account_store.open_db(accounts, create=False)) as db:
            matches = [
                account
                for account in account_store.list_accounts(db)
                if reference in (account.display_name, briefings.account_key(account))
            ]
            if len(matches) != 1:
                return None
            acct = matches[0]
            if acct.disabled or acct.profile_type not in account_store.PROFILE_TYPES:
                return None
            mode: Literal["account", "local_user"] = (
                "local_user"
                if local_account is not None and acct.id == local_account.id
                else "account"
            )
            return briefings.ScopePrincipal(
                acct.display_name, _BRIEFING_ROLES[acct.profile_type], account=acct, mode=mode
            )

    return lookup


@contextmanager
def _hosted_signal(
    environment: Mapping[str, str],
    accounts: Path | None,
    scheduler: Scheduler,
    local_account: account_store.Account | None,
    coverage_service: CoverageService,
) -> Iterator[signal_host.SignalHost | None]:
    portfolio_store = reference_portfolios.Store(
        reference_portfolio.standing_root(scheduler.layout)
    )
    host = signal_host.SignalHost(
        scheduler.layout.root,
        environ=environment,
        library=lambda: _library_issuers(scheduler.layout),
        watchlist_store=coverage_service.watchlist_store,
        watchlist_issuers=coverage_service.watchlist_issuers,
        portfolio_store=portfolio_store,
        run_owner_lookup=scheduler.run_account_id,
        principal_lookup=_principal_lookup(accounts, local_account),
        local_user_id=local_account.id if local_account is not None else None,
    )
    with nullcontext() if host is None else closing(host):
        yield host


def _has_bootstrap_runs(runs_dir: Path) -> bool:
    """True when runs_dir exists and is a link/non-dir or holds any non-dot entry."""
    if not os.path.lexists(runs_dir):
        return False
    if runs_dir.is_symlink() or runs_dir.is_junction() or not runs_dir.is_dir():
        return True
    with os.scandir(runs_dir) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                if (
                    entry.is_symlink()
                    or Path(entry.path).is_junction()
                    or entry.is_dir(follow_symlinks=False)
                ):
                    return True
            except FileNotFoundError:
                continue
    return False


def _bootstrap_library(layout: Layout, *, preview: bool) -> None:
    """Publish once on live startup when SQLite is missing or was built from other inputs."""
    if preview:
        return
    try:
        if admission.has_library_db(layout):
            if update_library.published_by_current_inputs(layout.engine):
                return
        elif not (
            os.path.lexists(layout.engine / "library" / "data.js")
            or _has_bootstrap_runs(layout.runs)
        ):
            return
        update_library.update_library(layout.engine)
    except Exception:
        # Documented fail-open, as for the scheduler's rebuild: the publication is display, so the
        # server starts on what was published before and the log keeps the traceback.
        logging.getLogger(__name__).exception("Could not bootstrap the library publication")


def _open_iq(
    accounts: Path | None, layout: Layout, desk: market.Desk | None
) -> tuple[iq_routes.Deps | iq_routes.Off | None, ChatStore | None]:
    if accounts is None:
        return None, None
    try:
        store = iq_store.Store(accounts)
        chat_store = ChatStore(accounts)
        install.ensure(accounts, schema_1b.FAMILY)
        install.ensure(accounts, iq_forks.FAMILY)
        install.ensure(accounts, iq_queue_schema.FAMILY)
        install.ensure(accounts, iq_thesis.FAMILY)
        install.ensure(accounts, workflows_schema.FAMILY)
        install.ensure(accounts, workbench_schema.FAMILY)
        return iq_routes.Deps(store, layout, accounts, desk), chat_store
    except iq_store.StoreRefused as error:
        logging.getLogger(__name__).error("IQ store refused: %s", error)
        return iq_routes.Off(error.reason), None


def _iq_1b_deps(
    iq_deps: iq_routes.Deps | iq_routes.Off | None,
    chat_deps: iq_chat.Deps | iq_routes.Off | None,
) -> iq_1b.Deps | iq_routes.Off | None:
    if isinstance(iq_deps, iq_routes.Off):
        return iq_deps
    if iq_deps is None or not isinstance(chat_deps, iq_chat.Deps):
        return None
    fork_deps = iq_forks.ForkDeps(
        store=chat_deps.store,
        runtime=chat_deps.runtime,
        locks=chat_deps.runner.locks,
        system=iq_chat.SYSTEM,
        files_root=iq_deps.accounts,
        base_bytes=chat_deps.runner.base_bytes,
    )
    return iq_1b.Deps(
        accounts=iq_deps.accounts,
        chats=chat_deps.store,
        locks=chat_deps.runner.locks,
        clock=iq_chat._now,
        chat_deps=chat_deps,
        forks=fork_deps,
    )


def _iq_chat_deps(
    resources: ExitStack,
    iq_deps: iq_routes.Deps | iq_routes.Off | None,
    chat_store: ChatStore | None,
    watchlists: WatchlistStore | None,
    runtime_cfg: tuple[iq_runtime.ClientFactory, Mapping[str, str], Path | None],
) -> iq_chat.Deps | iq_routes.Off | None:
    if not isinstance(iq_deps, iq_routes.Deps):
        return iq_deps
    if chat_store is None:
        return None
    factory, environment, signal_root = runtime_cfg
    rt = resources.enter_context(
        closing(iq_runtime.Runtime(factory, iq_deps.accounts, environment))
    )
    spend = iq_spend.Spend(call=iq_holds.worst_case_call)
    waiters = iq_chat_model.Waiters()
    tool_deps = iq_tools.ToolDeps(
        layout=iq_deps.layout,
        accounts=iq_deps.accounts,
        watchlists=watchlists or WatchlistStore(iq_deps.accounts),
        inputs=iq_deps.store,
        chats=chat_store,
        files=iq_deps.accounts,
    )
    s2_tool_deps = iq_tools_s2.Slice2ToolDeps(iq_deps.layout, chat_store, iq_chat._now)
    runner = iq_runner.Runner(
        chat_store,
        rt,
        spend,
        waiters,
        system=iq_chat.SYSTEM,
        clock=iq_chat._now,
        tools=(*iq_tools.tools(tool_deps), *iq_tools_s2.tools(s2_tool_deps)),
        files=iq_deps.accounts,
    )
    runner.recover()
    iq_forks.fail_pending(chat_store, now=iq_chat._now())
    chat_deps = iq_chat.Deps(
        store=chat_store,
        spend=spend,
        runner=runner,
        runtime=rt,
        waiters=waiters,
        tools=tool_deps,
        files=iq_deps.accounts,
        clock=iq_chat._now,
        desk=iq_deps.desk,
        signal_root=signal_root,
    )

    runner.on_complete = partial(iq_admission.drain_next, chat_deps)
    return chat_deps


@contextmanager
def make_server(  # noqa: PLR0913 - explicit launcher, mode and server options
    root: Path,
    *,
    web: Path | None = None,
    port: int = 0,
    launcher: tuple[str, ...] | None = None,
    synthetic: bool = False,
    read_only: bool = False,
    copilot_models: Mapping[str, frozenset[str]] | None = None,
    environ: Mapping[str, str] | None = None,
    sign_in: bool = False,
    accounts_dir: Path | None = None,
    local_user: str | None = None,
    iq_client_factory: iq_runtime.ClientFactory = iq_runtime.real_client,
    _front_build: tuple[bytes, dict[str, Path]] | None = None,
) -> Iterator[Server]:
    """Hold the upstream scheduler for the lifetime of the React HTTP server.

    Signal is hosted in live mode only: its routes are answered here, and ``server.signal`` is its
    host. No thread is started for it (``serve`` runs its loop). `environ` is the launching
    environment (the process's own when left out), read only for whether Signal's AI gate may see
    it (``signal_host.ai_environ``)."""
    if (synthetic and not launcher) or (not synthetic and launcher is not None):
        raise ValueError("an explicit launcher is required in synthetic mode only")
    if not 0 <= port <= 65535:
        raise ValueError("--port must be from 0 to 65535")
    environment = os.environ if environ is None else environ
    preview = read_only or synthetic
    selected_accounts_dir, https_origin = _server_settings(
        environment, accounts_dir, local_user, preview=preview, sign_in=sign_in
    )
    dist = (web or PROJECT / "web" / "dist").resolve()
    accounts = _accounts_folder(root, selected_accounts_dir)
    local_account = (
        _ensure_local_account(accounts, local_user)
        if local_user is not None and accounts is not None
        else None
    )
    context = _form_template(synthetic=synthetic)
    auth = None
    if accounts is not None and local_account is None:
        front_page, assets = _front_build or (read_front_page(dist), front_assets(dist))
        auth = auth_routes.AuthRoutes(accounts, front_page, assets)
    scheduler = _connected_scheduler(root, launcher, copilot_models)
    screen_db = (
        _screen_store(accounts, scheduler.layout, local_account, preview=preview)
        if accounts is not None
        else None
    )
    with closing(scheduler), ExitStack() as resources:
        _bootstrap_library(scheduler.layout, preview=preview)
        market_desk, watchlist_store, cov_service, gate, signal_reader = _coverage_resources(
            resources, scheduler.layout, accounts, preview
        )
        iq_deps, chat_store = _open_iq(accounts, scheduler.layout, market_desk)
        cfg = (iq_client_factory, environment, None if preview else scheduler.layout.root)
        iq_chat_deps = _iq_chat_deps(resources, iq_deps, chat_store, watchlist_store, cfg)
        iq_1b_deps = _iq_1b_deps(iq_deps, iq_chat_deps)
        # A proof run and the read-only preview open no feed store and run no background loop.
        hosted = (
            None
            if preview
            else resources.enter_context(
                _hosted_signal(environment, accounts, scheduler, local_account, cov_service)
            )
        )
        page = _read_page(
            dist,
            synthetic=synthetic,
            signal=hosted is not None,
            read_only=read_only,
            sign_in=accounts is not None,
        )
        handler = _handler(
            _AppRoutes(
                dist,
                page,
                dict(
                    context,
                    copilot_models=scheduler.model_choices,
                    iq_inputs=isinstance(iq_deps, iq_routes.Deps),
                ),
                {pathway: str(amount) for pathway, amount in PATHWAY_CAP_USD.items()},
                hosted,
                None if preview else sector_rv_refresh.is_refresh_configured(environment),
                market_desk,
                screen_db,
                watchlist_store,
                cov_service,
                preview,
                gate,
                signal_reader,
                iq_deps,
                iq_chat_deps,
                iq_1b_deps,
                iq_chat_deps,
            ),
            read_only=read_only,
        )
        handler.accounts = accounts
        handler.local_user_id = local_account.id if local_account is not None else None
        handler.auth_routes = auth
        with Server(("127.0.0.1", port), handler) as server:
            _apply_https_origin(server, https_origin)
            server.scheduler, server.signal, server.accounts = scheduler, hosted, accounts
            server.standing = standing_portfolios.Desk(
                reference_fetch.Wiring(resolve=_offline_resolve) if synthetic else None
            )
            # SEC filings are fetched with Signal's contact and pacing: only where it is hosted.
            server.public = None if hosted is None else public_sources.Desk(root)
            server.coverage_v2 = cov_service
            server.market_desk, server.unnamed_local_user = market_desk, _unnamed(local_account)
            with _screen_notifications(
                screen_db,
                scheduler.layout,
                market_desk,
                hosted,
                v2_service=cov_service,
                local_user_id=handler.local_user_id,
                account_lookup=lambda account_id: _account_lookup(accounts, account_id),
            ):
                yield server


def serve(  # noqa: PLR0913 - match the server options
    root: Path,
    *,
    web: Path | None = None,
    port: int = 0,
    launcher: tuple[str, ...] | None = None,
    synthetic: bool = False,
    copilot_models: Mapping[str, frozenset[str]] | None = None,
    environ: Mapping[str, str] | None = None,
    sign_in: bool = False,
    accounts_dir: Path | None = None,
    local_user: str | None = None,
) -> None:
    """Serve until interrupted: the HTTP server, the scheduler loop and, where Signal is hosted,
    its loop (started once the server is bound, stopped and joined on the way out). OSError
    when Signal's store cannot be opened."""
    environment = os.environ if environ is None else environ
    folder, _ = _server_settings(
        environment, accounts_dir, local_user, preview=synthetic, sign_in=sign_in
    )
    front_build = None
    if folder is not None and local_user is None:
        dist = (web or PROJECT / "web" / "dist").resolve()
        front_page, assets = read_front_page(dist), front_assets(dist)
        if front_page is None or not assets:
            raise ValueError("the front page is not built: run npm --prefix web run build")
        front_build = (front_page, assets)
    with (
        make_server(
            root,
            web=web,
            port=port,
            launcher=launcher,
            synthetic=synthetic,
            copilot_models=copilot_models,
            environ=environment,
            sign_in=sign_in,
            accounts_dir=accounts_dir,
            local_user=local_user,
            _front_build=front_build,
        ) as server,
        signal_host.running(server.signal),
    ):
        if not synthetic and server.accounts is None:
            print("sign-in is off", file=sys.stderr, flush=True)
        if server.unnamed_local_user is not None:
            print(
                f"Local user {server.unnamed_local_user} has no analyst name: runs cannot "
                "be prepared. Use a first and last name.",
                file=sys.stderr,
                flush=True,
            )
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
            service._loop(server.scheduler)
        finally:
            server.shutdown()
            worker.join()
