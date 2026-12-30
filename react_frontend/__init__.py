"""Serve the React build through this checkout's run-start HTTP service."""

from __future__ import annotations

import gzip
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import sys
import threading
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager, nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any, Literal, NamedTuple, Unpack
from urllib.parse import SplitResult, parse_qs, unquote, urlsplit

from deploy_vii.bics import BICS
from deploy_vii.contracts import PathwayId
from deploy_workflow import (
    http_base,
    reference_fetch,
    reference_portfolios,
    sector_rv_refresh,
    update_library,
)
from deploy_workflow.accounts import screens as screen_store
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.cost_visibility import (
    may_hold_working_route_spend,
    may_see_costs,
    strip_working_route_spend,
    without_costs,
)
from deploy_workflow.accounts.office import (
    ACCOUNTS_DIR_ENV,
    PUBLIC_ORIGIN_ENV,
    configured_https_origin,
)
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox import teams
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.iq import chat as iq_chat_model
from deploy_workflow.iq import (
    connectors,
    install,
    monitoring_job,
    monitoring_schema,
    notes_schema,
    outbound_policy,
    publication_service,
    publications_schema,
    scenarios_schema,
    schema_1b,
    step_holds_schema,
    workbench_schema,
    workflows_schema,
)
from deploy_workflow.iq import forks as iq_forks
from deploy_workflow.iq import holds as iq_holds
from deploy_workflow.iq import queue_schema as iq_queue_schema
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import spend as iq_spend
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq import thesis as iq_thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.publication_authority import PublicationConfig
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
from deploy_workflow.storage_core import _is_macos_system_link
from deploy_workflow.storage_core import external_authority as auth
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE, open_shared_catalog

from . import (
    admission,
    auth_gate,
    auth_routes,
    coverage,
    iq_1b,
    iq_admission,
    iq_chat,
    iq_chat_v2,
    iq_selections,
    iq_tools,
    iq_tools_s2,
    market,
    market_match,
    pathway_profile,
    routes_admin,
    routes_admin_ops,
    routes_admin_users,
    routes_apps,
    routes_data_sources,
    runtime_diagnostics,
    screens,
    signal_host,
    sources,
)
from . import deliverables as deliverables
from . import iq as iq_routes
from . import run_activity as run_activity
from .coverage_engine import http_routes, live_builder, screens_v2_eval, watchlist_routes
from .coverage_engine.authz import CoverageAuthorizer, Principal, ScreenAccessPolicy
from .coverage_engine.live_builder import run_owner_lookup
from .coverage_engine.service import CoverageService
from .coverage_engine.signal_projection import SignalProjectionReader, projection_path
from .library import library_index_reply as _library_index
from .passcode_routes import front_assets, read_front_page, with_renewal

# Keep the package-level route names used by callers and test patches.
from .routes_admin import _ACTIVITY_SUFFIXES as _ACTIVITY_SUFFIXES
from .routes_admin import _RUN_ACTIVITY_JS as _RUN_ACTIVITY_JS
from .routes_admin import _SAFE_ACTIVITY_REASONS as _SAFE_ACTIVITY_REASONS
from .routes_admin import _activity_reply as _activity_reply
from .routes_admin import _auth_me as _auth_me
from .routes_admin import _only_get as _only_get
from .routes_admin import _reject_json_constant as _reject_json_constant
from .routes_admin import _run_access as _run_access
from .routes_admin import _sanitize_activity_row as _sanitize_activity_row
from .routes_admin import _sanitized_activity_js as _sanitized_activity_js
from .routes_admin import _sanitized_rows as _sanitized_rows
from .routes_admin import _strip_activity_js_payload as _strip_activity_js_payload
from .routes_coverage import _coverage_v2_request as _coverage_v2_request
from .routes_coverage import _db_issuer_scope as _db_issuer_scope
from .routes_coverage import _issuer_scope as _issuer_scope
from .routes_coverage import _library_issuers as _library_issuers
from .routes_coverage import _library_principal as _library_principal
from .routes_coverage import _library_request as _library_request
from .routes_coverage import _market_request as _market_request
from .routes_coverage import _screens_request as _screens_request
from .routes_coverage import _signal_companions_request as _signal_companions_request
from .routes_coverage import _watchlists_request as _watchlists_request
from .routes_deliverables import REPORT_FOLDER as REPORT_FOLDER
from .routes_deliverables import REPORT_PREFIX as REPORT_PREFIX
from .routes_deliverables import _admitted_scope as _admitted_scope
from .routes_deliverables import _calls_without_costs as _calls_without_costs
from .routes_deliverables import _connected_report_reply as _connected_report_reply
from .routes_deliverables import _db_report_entries as _db_report_entries
from .routes_deliverables import _db_report_entry as _db_report_entry
from .routes_deliverables import _deliverable_reply as _deliverable_reply
from .routes_deliverables import _legacy_scope as _legacy_scope
from .routes_deliverables import _library_db_dir as _library_db_dir
from .routes_deliverables import _publication_db as _publication_db
from .routes_deliverables import _report_entries as _report_entries
from .routes_deliverables import _report_metadata as _report_metadata
from .routes_deliverables import _report_request as _report_request
from .routes_deliverables import _report_response as _report_response
from .routes_deliverables import _reports_reply as _reports_reply
from .routes_deliverables import _run_publication as _run_publication
from .routes_deliverables import _scope_query as _scope_query
from .routes_deliverables import _snapshot_get as _snapshot_get
from .routes_deliverables import _snapshot_identity
from .routes_deliverables import _snapshot_post as _snapshot_post
from .routes_deliverables import _source_reply as _source_reply
from .routes_deliverables import _strip_snapshot_costs as _strip_snapshot_costs
from .routes_deliverables import _valid_report_folder as _valid_report_folder
from .routes_deliverables import _visible_publication as _visible_publication
from .routes_deliverables import _visible_scope as _visible_scope
from .routes_deliverables import _without_workspace as _without_workspace
from .routes_notes import _MONITOR_PATH as _MONITOR_PATH
from .routes_notes import _iq_1b_request as _iq_1b_request
from .routes_notes import _iq_chat_any_request as _iq_chat_any_request
from .routes_notes import _iq_chat_request as _iq_chat_request
from .routes_notes import _iq_chat_v2_request as _iq_chat_v2_request
from .routes_notes import _iq_request as _iq_request
from .routes_scenarios import is_path as _scenario_path
from .routes_scenarios import scenario_request as _scenario_request

PROJECT = Path(__file__).resolve().parent.parent
RUN_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z._-]{0,79}")
RUN_PAGE = re.compile(rf"/run/{RUN_ID.pattern}/?")
IQ_SESSION_PAGE = re.compile(r"/(?:iq|research-notes)/s/[0-9a-f]{32}/?")
ADMIN_PAGE = re.compile(r"/admin/(?:overview|spend|analytics|users|data|maintenance)/?")
RUN_ACTIVITY = re.compile(rf"/connected/activity(?:/({RUN_ID.pattern}))?")
REPORT_PAGE = re.compile(r"/report/([^/]+)/?")
STATIC_FILES = {"/data.js", "/symbol.svg", "/THIRD-PARTY-NOTICES.md"}
STATIC_DIRS = ("/assets/", "/connected-assets/", "/fonts/")
STABLE_NAME_CACHE = "public, max-age=86400"


def _report_page(path: str) -> bool:
    """Match a retained library folder without extending the scheduler's run ID grammar."""
    found = REPORT_PAGE.fullmatch(path)
    folder = unquote(found[1]) if found else ""
    return _valid_report_folder(folder)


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


_IQ_PAGES = frozenset({"/iq", "/iq/admin", "/iq/memory", "/research-notes"})


def _iq_page(path: str) -> bool:
    return path.removesuffix("/") in _IQ_PAGES or bool(IQ_SESSION_PAGE.fullmatch(path))


def _app_page(path: str, *, signal: bool = False, sign_in: bool = False) -> bool:
    """Whether ``path`` is a page of the app; ``/signal`` only where Signal is hosted."""
    return bool(
        path in {"/", "/index.html"}
        or path.removesuffix("/")
        in {"/start", "/runs", "/coverage", "/landing", "/admin", "/settings", "/help"}
        or ADMIN_PAGE.fullmatch(path)
        or (sign_in and (path in {"/workspace", "/workspace/"} or _iq_page(path)))
        or (signal and path in signal_host.PAGE_PATHS)
        or RUN_PAGE.fullmatch(path)
        or _report_page(path)
    )


def _require_writable(read_only: bool) -> None:
    if read_only:
        raise http_base.refuse(405, "read-only retained preview")


def _connected_reply(  # noqa: PLR0913 - the market inputs are keyword-only additions
    layout: Layout,
    url: SplitResult,
    context: dict[str, Any],
    caps: Mapping[PathwayId, str] | None,
    run_access: dict[str, Any] | None = None,
    *,
    market_desk: market.Desk | None = None,
    signal_root: Path | None = None,
    show_costs: bool = False,
    snapshot_assets_dir: Path | None = None,
    snapshot_serving: deliverables.Serving | None = None,
) -> http_base.Reply | None:
    path = url.path
    if path == "/connected/context":
        answer = {
            "copilot_models": {},
            **context,
            "pathway_profiles": pathway_profile.profiles(layout),
            "bics": {"l1": list(BICS), "l2ByL1": {k: list(v) for k, v in BICS.items()}},
        }
        if caps is not None:
            answer["submission_caps_usd"] = caps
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
    serving = snapshot_serving or deliverables.Serving(
        query=url.query, assets_dir=snapshot_assets_dir
    )
    return _connected_report_reply(
        layout,
        url,
        market_desk=market_desk,
        signal_root=signal_root,
        snapshot_serving=serving,
    )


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


_ADMIN_API = "/admin/api"
_AUTH_SESSIONS, _AUTH_REVOKE = "/auth/sessions", "/auth/sessions/revoke"
_SESSION_API = {_AUTH_SESSIONS, _AUTH_REVOKE}


def _account_api(path: str) -> bool:
    return path == _ADMIN_API or path.startswith(_ADMIN_API + "/") or path in _SESSION_API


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
    deferred_renewal_token: str | None = None
    _routes: _AppRoutes | None = None

    def parse_request(self) -> bool:
        self.renewed = None  # one request's state: a kept-alive connection starts the next clean
        self.deferred_renewal_token = None
        self.account = None
        parsed = super().parse_request()
        routes = self._routes
        path = self._safe_request_target(self.path) if parsed else ""
        guarded = (
            _account_api(path) or _MONITOR_PATH.fullmatch(path) or routes_apps.allow_header(path)
        )
        if guarded and routes is not None and not hasattr(self, f"do_{self.command}"):
            _other_method(self, routes.signal, routes)
            return False
        return parsed

    def draft_actor(self) -> DraftActor | None:
        preparer = _draft_preparer(self.accounts, self.account)
        return None if preparer is None else DraftActor(preparer.id)

    def run_actor(self) -> RunActor | None:
        return _run_actor(self.accounts, self.account)

    def check_origin(self) -> None:
        super().check_origin()
        path = self._safe_request_target(self.path)
        routes_apps.check_method(path, self.command)
        if _account_api(path) and (self.auth_routes is None or self.local_user_id is not None):
            raise http_base.refuse(403, "auth_required")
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
            defer = routes_apps.defer_session_renewal(path, self.command) or (
                path == _DESK_DEFAULTS and self.command == "POST"
            )
            self.account, token, self.renewed = auth_gate.check_and_renew(
                self,
                router.accounts,
                lambda path: _app_page(path, signal=self.hosted is not None, sign_in=True),
                is_open=router.is_open,
                renew_session=not (
                    defer
                    or routes_apps.skip_session_renewal(path, self.command)
                    or routes_data_sources.skip_session_renewal(path, self.command)
                ),
            )
            self.deferred_renewal_token = token if defer else None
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
    caps: Mapping[PathwayId, str] | None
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
    host_private_dir: Path | None = None
    shared_catalog_dir: Path | None = None
    session_hmac_key: bytes = b""
    publication_config: PublicationConfig = PublicationConfig("", "unconfigured")


def _diagnostics_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    if url.path != runtime_diagnostics.PATH:
        return
    account = handler.account
    authorized = (
        not routes.preview
        and handler.accounts is not None
        and account is not None
        and not account.disabled
        and account.profile_type == "admin"
        and (handler.local_user_id is not None or handler.auth_routes is not None)
    )
    snapshot = None
    if authorized and handler.command == "GET":
        snapshot = getattr(handler.server, "runtime_diagnostics", None)
    raise runtime_diagnostics.reply(handler.command, authorized=authorized, snapshot=snapshot)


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


_ADMIN_OVERVIEW = "/admin/api/overview"
_ADMIN_ANALYTICS = "/admin/api/analytics"
_ADMIN_UNMATCHED = "/admin/api/data/unmatched"
_ADMIN_APPROVE = "/admin/api/data/batch-approve-figi"
_ADMIN_STATUS = "/admin/api/maintenance/status"
_ADMIN_JOBS = "/admin/api/maintenance/jobs"
_ADMIN_DOCTOR = "/admin/api/maintenance/doctor"
_ADMIN_AUDIT = "/admin/api/users/audit-log"
_ADMIN_MAINTENANCE = re.compile(
    r"/admin/api/maintenance/(backup|integrity-check|restore-drill|wal-checkpoint|gc)"
)
_ADMIN_SETTLE = re.compile(r"/admin/api/spend/iq-step-holds/([^/]+)/settle")
_ADMIN_TEMPLATE_WITHDRAWAL = re.compile(r"/admin/api/app-templates/([^/]+)/withdrawal")
_DESK_ROSTER = "/admin/api/desk-roster"
_DESK_DEFAULTS = "/admin/api/desk-defaults"
_ADMIN_DESK = {_DESK_ROSTER, _DESK_DEFAULTS}
_ADMIN_GOVERNANCE = {
    "/admin/api/users/feature-grants": (
        routes_admin_users.handle_feature_grants_get,
        routes_admin_users.handle_feature_grants_post,
    ),
    "/admin/api/users/coverage-owners": (
        routes_admin_users.handle_coverage_owners_get,
        routes_admin_users.handle_coverage_owners_post,
    ),
    "/admin/api/users/deal-entitlements": (
        routes_admin_users.handle_deal_entitlements_get,
        routes_admin_users.handle_deal_entitlements_post,
    ),
}
_STORE_READS = {_ADMIN_ANALYTICS, _ADMIN_UNMATCHED}
_ADMIN_READS = (
    _STORE_READS
    | {_ADMIN_OVERVIEW, _ADMIN_STATUS, _ADMIN_JOBS, _ADMIN_DOCTOR}
    | {routes_admin.SPEND_PATH, _ADMIN_AUDIT, _AUTH_SESSIONS}
)


def _allow_method(handler: _SignalReplies, allow: str) -> None:
    if handler.command not in allow.split(", "):
        raise http_base.Reply(
            405, {"error": "method_not_allowed"}, {"Allow": allow, "Cache-Control": "no-store"}
        )


def _admin_principal(handler: _SignalReplies) -> Principal:
    if handler.auth_routes is None or handler.local_user_id is not None:
        raise http_base.refuse(403, "auth_required")
    background = getattr(handler, "background", False)
    principal = Principal(handler.account, "account", background=background)
    routes_admin_ops._require_admin(principal)
    return principal


def _iq_db_path(routes: _AppRoutes) -> Path | None:
    return routes.iq.accounts / iq_store.FILE if isinstance(routes.iq, iq_routes.Deps) else None


def _admin_zones(handler: _SignalReplies, routes: _AppRoutes) -> dict[str, Path | None]:
    accounts = handler.accounts
    private, catalog = routes.host_private_dir, routes.shared_catalog_dir
    engine = handler._layout.engine
    return {
        "accounts.db": accounts / "accounts.db" if accounts is not None else None,
        "watchlists.db": accounts / "watchlists.db" if accounts is not None else None,
        "screens.db": accounts / "screens.db" if accounts is not None else None,
        "iq.db": _iq_db_path(routes),
        HOST_PRIVATE_FILE: private / HOST_PRIVATE_FILE if private is not None else None,
        "library.db": engine / "library" / "library.db",
        "market.sqlite": engine / "market.sqlite",
        "signal.db": routes.signal.loop.root / "signal" / "signal.db" if routes.signal else None,
        SHARED_CATALOG_FILE: catalog / SHARED_CATALOG_FILE if catalog is not None else None,
    }


def _admin_json_object(handler: _SignalReplies) -> dict[str, object]:
    try:
        raw = handler.sized_body(16 * 1024).decode("utf-8")
        payload = json.loads(raw, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError):
        raise http_base.refuse(400, "invalid_request") from None
    if not isinstance(payload, dict):
        raise http_base.refuse(400, "invalid_request")
    return payload


def _admin_reply(result: tuple[int, dict[str, object]]) -> http_base.Reply:
    return http_base.Reply(result[0], result[1], {"Cache-Control": "no-store"})


def _auth_sessions_request(
    handler: _SignalReplies, routes: _AppRoutes, principal: Principal
) -> None:
    if handler.accounts is None or not routes.session_hmac_key:
        raise http_base.refuse(503, "accounts_unavailable")
    db = handler.accounts / "accounts.db"
    key = routes.session_hmac_key
    if handler.command == "GET":
        result = routes_admin_users.handle_auth_sessions_get(
            principal, accounts_db_path=db, hmac_key=key
        )
    else:
        result = routes_admin_users.handle_auth_sessions_revoke_post(
            principal, accounts_db_path=db, payload=_admin_json_object(handler), hmac_key=key
        )
    raise _admin_reply(result)


def _admin_users_request(
    handler: _SignalReplies, path: str, routes: _AppRoutes, principal: Principal
) -> None:
    if routes.host_private_dir is None:
        raise http_base.refuse(503, "admin_settings_unavailable")
    db = routes.host_private_dir / HOST_PRIVATE_FILE
    if path == _ADMIN_AUDIT:
        result = routes_admin_users.handle_audit_log_get(
            principal, host_private_db_path=db, iq_db_path=_iq_db_path(routes)
        )
    else:
        get, post = _ADMIN_GOVERNANCE[path]
        result = (
            get(principal, host_private_db_path=db)
            if handler.command == "GET"
            else post(principal, host_private_db_path=db, payload=_admin_json_object(handler))
        )
    raise _admin_reply(result)


def _release_commit() -> str:
    try:
        commit = (PROJECT / "SOURCE-COMMIT.txt").read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return ""  # A source checkout has no bundle release stamp.
    except (OSError, UnicodeError):
        logging.getLogger(__name__).warning("Could not read the release commit")
        return ""
    return commit if re.fullmatch(r"[0-9a-f]{40}", commit) else ""


def _admin_store_probe(path: Path) -> bool:
    return routes_admin_ops._run_sqlite_operation(path, "doctor") is True


def _admin_store_request(
    handler: _SignalReplies, url: SplitResult, routes: _AppRoutes, principal: Principal
) -> None:
    path, private, catalog = url.path, routes.host_private_dir, routes.shared_catalog_dir
    if path == _ADMIN_ANALYTICS:
        since = parse_qs(url.query, keep_blank_values=True).get("since", [])
        if len(since) > 1:
            raise http_base.refuse(400, "invalid_since")
        if private is None:
            raise http_base.refuse(503, "admin_settings_unavailable")
        raise routes_admin_ops.handle_admin_analytics_get(
            principal,
            open_private=partial(
                open_host_private, private, shared_root=handler._layout.root, read_only=True
            ),
            since=since[0] if since else None,
        )
    if catalog is None:
        raise http_base.refuse(503, "shared_catalog_unavailable")
    if path == _ADMIN_UNMATCHED:
        raise routes_admin_ops.handle_admin_match_queue_get(
            principal, open_catalog=partial(open_shared_catalog, catalog, read_only=True)
        )
    if private is None:
        raise http_base.refuse(503, "admin_settings_unavailable")
    raise routes_admin_ops.handle_admin_match_batch_approve_post(
        principal,
        handler.json_body,
        open_catalog=partial(open_shared_catalog, catalog),
        open_private=partial(open_host_private, private, shared_root=handler._layout.root),
    )


def _admin_ops_authority(handler: _SignalReplies, routes: _AppRoutes) -> auth.Authority | None:
    outside = routes_data_sources.authority_outside(
        handler.accounts, handler._layout.root, routes.host_private_dir, routes.shared_catalog_dir
    )
    try:
        return read_authority(outside=outside) if os.getenv(AUTHORITY_ENV) else None
    except auth.AuthorityUnavailableError:
        logging.getLogger(__name__).warning("Admin Ops authority unavailable")
        return None


def _admin_maintenance_request(
    handler: _SignalReplies, path: str, routes: _AppRoutes, principal: Principal
) -> None:
    private = routes.host_private_dir
    zones = _admin_zones(handler, routes)
    if path == _ADMIN_STATUS:
        probes = {name: partial(_admin_store_probe, db) for name, db in zones.items() if db}
        raise routes_admin_ops.handle_admin_maintenance_status_get(
            principal,
            store_probes=probes,
            backup_dir=private / "backups" if private is not None else None,
            host_private_dir=private,
            authority=_admin_ops_authority(handler, routes),
        )
    if path == _ADMIN_OVERVIEW:
        authority = _admin_ops_authority(handler, routes)
        iq = routes.iq
        refused_stores = {"iq.db": iq.reason} if isinstance(iq, iq_routes.Off) else {}
        report = routes_admin_ops.evaluate_live_k12_health(
            zones, authority=authority, refused_stores=refused_stores
        )
        result = routes_admin_ops.handle_admin_overview_get(
            principal,
            store_statuses=routes_admin_ops.overview_store_statuses(
                zones, report, refused_stores=refused_stores
            ),
            release_commit=_release_commit(),
            release_profile="preview" if routes.preview else "live",
            k12_health=routes_admin_ops.project_k12_health(report, authority=authority),
        )
    elif path == _ADMIN_JOBS:
        result = routes_admin_ops.handle_admin_maintenance_jobs_get(
            principal, host_private_dir=private
        )
    elif path == _ADMIN_DOCTOR:
        result = routes_admin_ops.handle_admin_maintenance_doctor_get(principal, zones=zones)
    else:
        action = path.rsplit("/", 1)[-1]
        backup_dir = private / "backups" if private is not None else None
        read_payload = action == "restore-drill" and handler.content_length()
        payload = _admin_json_object(handler) if read_payload else None
        result = routes_admin_ops.handle_admin_maintenance_action_post(
            principal, action=action, zones=zones, backup_dir=backup_dir, payload=payload
        )
    raise _admin_reply(result)


def _admin_allow(path: str) -> str:
    if methods := routes_data_sources.admin_allow(path):
        return methods
    if path in _ADMIN_READS:
        return "GET"
    if path in _ADMIN_GOVERNANCE or path in _ADMIN_DESK:
        return "GET, POST"
    if path.startswith(routes_admin.CAP_PREFIX):
        return "PUT"
    if path in {_ADMIN_APPROVE, _AUTH_REVOKE} or _ADMIN_MAINTENANCE.fullmatch(path):
        return "POST"
    if _ADMIN_SETTLE.fullmatch(path) or _ADMIN_TEMPLATE_WITHDRAWAL.fullmatch(path):
        return "POST"
    raise http_base.refuse(404, "not found")


def _admin_connector_reply(
    handler: _SignalReplies, url: SplitResult, routes: _AppRoutes, principal: Principal
) -> http_base.Reply:
    iq_state = routes.iq_chat
    iq_path = iq_state if isinstance(iq_state, iq_routes.Off) else _iq_db_path(routes)
    host = routes_admin._host_private_dir(handler, routes.host_private_dir)
    outside = routes_data_sources.authority_outside(
        handler.accounts, handler._layout.root, host, routes.shared_catalog_dir
    )
    paths = host, iq_path
    if handler.command != "POST":
        return routes_data_sources.admin_reply(url, principal, paths, None, outside=outside)
    payload = _admin_json_object(handler)
    with routes_admin._live_admin_mutation(handler, principal) as live:
        return routes_data_sources.admin_reply(url, live, paths, payload, outside=outside)


def _admin_desk_reply(
    handler: _SignalReplies, path: str, routes: _AppRoutes, principal: Principal
) -> http_base.Reply:
    payload = _admin_json_object(handler) if handler.command == "POST" else None
    host = routes_admin._host_private_dir(handler, routes.host_private_dir)
    if host is None:
        raise http_base.refuse(503, "admin_store_unavailable")
    db, root = host / HOST_PRIVATE_FILE, handler._layout.root
    outside = routes_data_sources.authority_outside(
        handler.accounts, root, host, routes.shared_catalog_dir
    )
    if payload is None:
        authority = read_authority(outside=outside)
        read = (
            routes_admin_users.handle_desk_roster_get
            if path == _DESK_ROSTER
            else routes_admin_users.handle_desk_defaults_get
        )
        return _admin_reply(
            read(principal, host_private_db_path=db, shared_root=root, authority=authority)
        )
    with routes_admin._live_admin_mutation(handler, principal) as live:
        post = (
            routes_admin_users.handle_desk_roster_post
            if path == _DESK_ROSTER
            else routes_admin_users.handle_desk_defaults_post
        )
        return _admin_reply(
            post(
                live,
                host_private_db_path=db,
                shared_root=root,
                authority=read_authority(outside=outside),
                payload=payload,
                accounts_dir=handler.accounts,
            )
        )


def _admin_template_withdrawal_reply(
    handler: _SignalReplies, routes: _AppRoutes, principal: Principal, segment: str
) -> http_base.Reply:
    payload = _admin_json_object(handler)
    host = routes_admin._host_private_dir(handler, routes.host_private_dir)
    if host is None:
        raise http_base.refuse(503, "admin_store_unavailable")
    root = handler._layout.root
    outside = routes_data_sources.authority_outside(
        handler.accounts, root, host, routes.shared_catalog_dir
    )
    with routes_admin._live_admin_mutation(handler, principal) as live:
        try:
            template_id = routes_data_sources._segment(segment)
        except connectors.ConnectorNotFound:
            raise http_base.refuse(400, "invalid_request") from None
        authority = read_authority(outside=outside)
        return _admin_reply(
            routes_admin_users.handle_template_withdrawal_post(
                live,
                host_private_db_path=host / HOST_PRIVATE_FILE,
                shared_root=root,
                authority=authority,
                template_id=template_id,
                payload=payload,
            )
        )


def _admin_api_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    path = url.path
    if not _account_api(path):
        return
    _allow_method(handler, _admin_allow(path))
    principal = _admin_principal(handler)
    if routes.preview and handler.command == "POST":
        raise http_base.refuse(403, "forbidden")
    if routes_data_sources.admin_allow(path):
        raise _admin_connector_reply(handler, url, routes, principal)
    if path == routes_admin.SPEND_PATH:
        chats = routes.iq_chat.store if isinstance(routes.iq_chat, iq_chat.Deps) else None
        signal_root = routes.signal.loop.root if routes.signal is not None else None
        raise routes_admin.spend_request(
            handler, chats, signal_root, host_private_dir=routes.host_private_dir
        )
    if path.startswith(routes_admin.CAP_PREFIX):
        raise routes_admin.cap_request(
            handler, url, read_only=routes.preview, host_private_dir=routes.host_private_dir
        )
    if settle := _ADMIN_SETTLE.fullmatch(path):
        result = routes_admin.handle_admin_step_hold_settle_post(
            principal,
            iq_db_path=_iq_db_path(routes),
            step_hold_id=settle[1],
            payload=_admin_json_object(handler),
        )
        raise _admin_reply(result)
    withdrawal = _ADMIN_TEMPLATE_WITHDRAWAL.fullmatch(path)
    try:
        if path in _SESSION_API:
            _auth_sessions_request(handler, routes, principal)
        elif withdrawal or path in _ADMIN_DESK:
            raise (
                _admin_template_withdrawal_reply(handler, routes, principal, withdrawal[1])
                if withdrawal
                else _admin_desk_reply(handler, path, routes, principal)
            )
        elif path in _ADMIN_GOVERNANCE or path == _ADMIN_AUDIT:
            _admin_users_request(handler, path, routes, principal)
        elif path in _STORE_READS or path == _ADMIN_APPROVE:
            _admin_store_request(handler, url, routes, principal)
        else:
            _admin_maintenance_request(handler, path, routes, principal)
    except (StoreError, account_store.StoreError, sqlite3.Error, OSError) as error:
        logging.getLogger(__name__).warning("Admin store unavailable (%s)", type(error).__name__)
        raise http_base.refuse(503, "admin_store_unavailable") from None


def _other_method(
    handler: _SignalReplies, signal: signal_host.SignalHost | None, routes: _AppRoutes
) -> None:
    """Run the gate before the connected routes check the method."""
    path = urlsplit(handler.path).path
    if path == runtime_diagnostics.PATH:
        handler.serve_request(lambda url: _diagnostics_request(handler, url, routes))
    elif _account_api(path):
        handler.serve_request(lambda url: _admin_api_request(handler, url, routes))
    elif watchlist_routes.is_watchlist_path(path):
        handler.serve_request(lambda url: _watchlists_request(handler, url, routes))
    elif _scenario_path(path):
        handler.serve_request(lambda url: _scenario_request(handler, url, routes))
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
    if path.startswith(screens.PREFIX + "/"):
        handler.serve_request(lambda url: _screens_request(handler, url, routes))
    else:
        _other_method(handler, routes.signal, routes)


def _app_get(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
    path = url.path
    handler._auth_get(url)
    _snapshot_get(handler, url, routes)
    _scenario_request(handler, url, routes)
    _admin_api_request(handler, url, routes)
    _diagnostics_request(handler, url, routes)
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
    _auth_me(
        handler.accounts,
        url,
        handler.account,
        local=handler.local_user_id is not None,
        host_private_dir=routes_admin._host_private_dir(handler, routes.host_private_dir),
    )
    run_access = _run_access(handler.accounts, handler.account)
    account_id, csrf = (
        _snapshot_identity(handler)
        if handler.auth_routes is not None and handler.account is not None
        else (None, None)
    )
    reply = _connected_reply(
        handler._layout,
        url,
        routes.context,
        routes.caps,
        run_access,
        market_desk=routes.market_desk,
        signal_root=routes.signal.loop.root if routes.signal is not None else None,
        show_costs=may_see_costs(handler.accounts, handler.account),
        snapshot_serving=deliverables.Serving(
            query=url.query,
            assets_dir=routes.dist / "snapshot-assets",
            account_id=account_id,
            host_private_dir=(
                routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
            ),
            accounts_dir=handler.accounts,
            csrf_token=csrf,
        ),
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


def _working_json_reply(reply: http_base.Reply, *, path: str = "") -> http_base.Reply:
    if not isinstance(reply.body, bytes):
        clean = strip_working_route_spend(reply.body)
        if reply.status == 200 and path == "/connected/iq/apps/validate":
            clean["dependencyHashes"] = reply.body["dependencyHashes"]
        return http_base.Reply(reply.status, clean, reply.headers, cookies=reply.cookies)
    content_type = next(
        (value for key, value in reply.headers.items() if key.lower() == "content-type"), ""
    )
    # Coverage bodies are encoded by the server itself (always valid UTF-8 JSON), so a byte
    # search is exact there; other encoded replies may come from files and are parsed in full.
    if content_type.split(";", 1)[0].strip().lower() != "application/json" or (
        http_routes.is_coverage_v2_path(path) and not may_hold_working_route_spend(reply.body)
    ):
        return reply
    try:
        value = json.loads(reply.body, parse_constant=routes_admin._reject_json_constant)
        clean = strip_working_route_spend(value)
        if clean == value:
            return reply
        body = json.dumps(clean, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, RecursionError) as error:
        # A library file may be downloaded for inspection even if it cannot be parsed.
        if path.startswith(service._DOWNLOADS) and isinstance(
            error, (json.JSONDecodeError, UnicodeDecodeError)
        ):
            return reply
        logging.getLogger(__name__).warning("Could not sanitize an encoded working JSON reply")
        return http_base.Reply(500, {"error": http_base.FAILED}, cookies=reply.cookies)
    return http_base.Reply(reply.status, body, reply.headers, cookies=reply.cookies)


def _prepare_reply(handler: _SignalReplies, reply: http_base.Reply) -> http_base.Reply:
    path = handler._safe_request_target(handler.path)
    spend = handler.command == "GET" and path == routes_admin.SPEND_PATH
    settlement = handler.command == "POST" and _ADMIN_SETTLE.fullmatch(path)
    if not (spend or settlement):
        reply = _working_json_reply(reply, path=path)
    renewed, handler.renewed = handler.renewed, None  # taken once: an error reply never renews
    deferred, handler.deferred_renewal_token = handler.deferred_renewal_token, None
    if (
        renewed is None
        and deferred is not None
        and handler.accounts is not None
        and 200 <= reply.status < 300
    ):
        renewed = auth_gate.renew(handler, handler.accounts, deferred)
    if renewed is not None and handler.accounts is not None and reply.status < 500:
        reply = with_renewal(handler, reply, renewed, handler.accounts)
    return reply


def _handler(
    routes: _AppRoutes,
    *,
    read_only: bool = False,
) -> type[_SignalReplies]:
    routes = routes._replace(preview=True) if read_only else routes
    signal = routes.signal

    class Handler(_SignalReplies):
        hosted = signal
        _routes = routes

        def may_see_costs(self) -> bool:
            return may_see_costs(self.accounts, self.account)

        def send_reply(self, reply: http_base.Reply) -> None:
            reply = _prepare_reply(self, reply)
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
            _admin_api_request(self, url, routes)
            _snapshot_post(self, url, routes)
            _scenario_request(self, url, routes)
            _diagnostics_request(self, url, routes)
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
            _admin_api_request(self, url, routes)
            _scenario_request(self, url, routes)
            _diagnostics_request(self, url, routes)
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
    runtime_diagnostics: runtime_diagnostics.Snapshot | None = None
    unnamed_local_user: str | None = None  # the local user's name when it yields no analyst name

    def __init__(
        self,
        address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        listener: socket.socket | None = None,
    ) -> None:
        self._listener = listener
        super().__init__(address, handler)

    def start_runtime_ocr(self, environment: Mapping[str, str]) -> None:
        snapshot = self.runtime_diagnostics
        if snapshot is None:
            return

        def probe() -> None:
            ocr = runtime_diagnostics.observe_ocr(environment)
            runtime = replace(snapshot.runtime, ocr=ocr)
            self.runtime_diagnostics = replace(snapshot, runtime=runtime)

        threading.Thread(target=probe, name="runtime-ocr", daemon=True).start()

    def server_bind(self) -> None:
        if self._listener is None:
            super().server_bind()
            return
        self.socket.close()
        self.socket = self._listener
        if self.socket.family != socket.AF_INET:
            raise ValueError("listener must be IPv4")
        host, port = self.socket.getsockname()[:2]
        if host != self.server_address[0] or self.server_address[1] not in (0, port):
            raise ValueError("listener does not match the requested bind")
        self.server_address, self.server_port = (host, port), port
        self.server_name = socket.getfqdn(str(host))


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


def _check_accounts_folder(root: Path, accounts_dir: Path | None) -> Path | None:
    """Resolve the selected account folder and check its location without opening a store."""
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
    _reject_link(accounts_dir)
    return folder


def _accounts_folder(root: Path, accounts_dir: Path | None) -> Path | None:
    """Resolve and open the selected account store, preserving its startup refusals."""
    folder = _check_accounts_folder(root, accounts_dir)
    if folder is not None:
        account_store.open_db(folder).close()
    return folder


def _folders_overlap(first: Path, second: Path) -> bool:
    for canonicalize in (Path.absolute, Path.resolve):
        left, right = canonicalize(first), canonicalize(second)
        for child, parent in ((left, right), (right, left)):
            if child.is_relative_to(parent) or (parent.exists() and _is_inside(child, parent)):
                return True
    return False


def _reject_link(folder: Path) -> None:
    absolute = folder.absolute()
    if any(
        (p.is_symlink() or p.is_junction()) and (p == absolute or not _is_macos_system_link(p))
        for p in (absolute, *absolute.parents)
    ):
        raise ValueError("Store folders and their parents must not be links")


def _configure_host_stores(
    root: Path, private: Path | None, catalog: Path | None, accounts: Path | None, *, preview: bool
) -> Path | None:
    if private is not None and not root.exists():
        raise ValueError("host_private_dir needs the shared folder to exist")
    for folder in (private, catalog):
        if folder is not None:
            _reject_link(folder)
    if private is not None and _folders_overlap(private, root):
        raise ValueError("host_private_dir must be outside the shared folder")
    if catalog is not None and any(
        _folders_overlap(folder, catalog) for folder in (private, accounts) if folder is not None
    ):
        raise ValueError("shared_catalog_dir must be outside the private folders")
    account_folder = None if preview else _accounts_folder(root, accounts)
    if not preview and private is not None:
        open_host_private(private, shared_root=root).close()
    if not preview and catalog is not None:
        open_shared_catalog(catalog).close()
    return account_folder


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
    parsed = urlsplit(https_origin)
    host, port = parsed.netloc, parsed.port
    server.allowed_hosts = frozenset((host, f"{host}:443") if port is None else (host,))
    server.advertised_port = 443 if port is None else port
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


def _connected_scheduler(  # noqa: PLR0913 - preserve the launcher arguments and add storage zones
    root: Path,
    launcher: tuple[str, ...] | None,
    copilot_models: Mapping[str, frozenset[str]] | None,
    *,
    host_private_dir: Path | None = None,
    shared_catalog_dir: Path | None = None,
    accounts_dir: Path | None = None,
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
                host_private_dir=host_private_dir,
                shared_catalog_dir=shared_catalog_dir,
                accounts_dir=accounts_dir,
            )
        )
    return Scheduler(
        Settings(
            root,
            teams=teams.config_from_environment(teams.CONNECTED_PAGES),
            copilot_models=copilot_models or {},
            publish_on_start=False,
            host_private_dir=host_private_dir,
            shared_catalog_dir=shared_catalog_dir,
            accounts_dir=accounts_dir,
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
    def monitor() -> None:
        if accounts is None or (private := scheduler.settings.host_private_dir) is None:
            return
        root, iq_path = scheduler.layout.root, accounts / iq_store.FILE
        if not iq_path.is_file() or not (private / HOST_PRIVATE_FILE).is_file():
            return
        with (
            install.connect(iq_path) as iq,
            closing(open_host_private(private, shared_root=root)) as db,
        ):
            sync = publication_service.reconcile_lineage_chronology
            context = monitoring_job.MonitoringContext(
                iq, db, root, iq_routes._now, chronology_sync=sync
            )
            monitoring_job.on_signal_updated(context)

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
        on_pass_hook=monitor,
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
    accounts: Path | None,
    layout: Layout,
    desk: market.Desk | None,
    *,
    host_private_dir: Path | None = None,
) -> tuple[iq_routes.Deps | iq_routes.Off | None, ChatStore | None]:
    if accounts is None:
        return None, None
    try:
        store = iq_store.Store(accounts)
        chat_store = ChatStore(accounts)
        install.ensure(accounts, schema_1b.FAMILY)
        install.ensure(accounts, iq_forks.FAMILY)
        install.ensure(accounts, iq_queue_schema.ACTIVE_FAMILY)
        install.ensure(accounts, iq_thesis.FAMILY)
        install.ensure(accounts, workflows_schema.FAMILY)
        install.ensure(accounts, workbench_schema.FAMILY)
        install.ensure(accounts, step_holds_schema.FAMILY)
        install.ensure(accounts, notes_schema.FAMILY)
        install.ensure(accounts, publications_schema.FAMILY)
        install.ensure(accounts, monitoring_schema.FAMILY)
        install.ensure(accounts, scenarios_schema.FAMILY)
        deps = iq_routes.Deps(store, layout, accounts, desk, host_private_dir=host_private_dir)
        return deps, chat_store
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


def _iq_chat_deps(  # noqa: PLR0913 - preserve the original positional dependencies
    resources: ExitStack,
    iq_deps: iq_routes.Deps | iq_routes.Off | None,
    chat_store: ChatStore | None,
    watchlists: WatchlistStore | None,
    runtime_cfg: tuple[iq_runtime.ClientFactory, Mapping[str, str], Path | None],
    *,
    host_private_dir: Path | None = None,
    shared_catalog_dir: Path | None = None,
    screens: screen_store.Store | None = None,
) -> iq_chat.Deps | iq_routes.Off | None:
    if not isinstance(iq_deps, iq_routes.Deps):
        return iq_deps
    if chat_store is None:
        return None
    factory, environment, signal_root = runtime_cfg
    luna_only = host_private_dir is not None or AUTHORITY_ENV in os.environ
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
        host_private_dir=host_private_dir,
        shared_catalog_dir=shared_catalog_dir,
    )
    s2_tool_deps = iq_tools_s2.Slice2ToolDeps(
        iq_deps.layout, chat_store, iq_chat._now, iq_tools.authority_outside(tool_deps)
    )
    runner = iq_runner.Runner(
        chat_store,
        rt,
        spend,
        waiters,
        system=iq_chat.SYSTEM,
        clock=iq_chat._now,
        tools=(
            *iq_tools.tools(tool_deps),
            *iq_tools_s2.tools(s2_tool_deps),
            *iq_chat_v2.build_p4_extra_tools(
                layout=iq_deps.layout,
                open_library_ro=admission.open_library_ro,
                admitted_filter=admission.admitted_filter,
                shared_catalog_dir=shared_catalog_dir,
                host_private_dir=host_private_dir,
                iq_db_path=iq_deps.accounts / iq_store.FILE,
                authority_outside=iq_tools.authority_outside(tool_deps),
            ),
        ),
        files=iq_deps.accounts,
        hook_policy_for=outbound_policy.policy_for,
        admit_model=iq_holds.require_admitted_model if luna_only else iq_holds._require_model,
        protect_history=luna_only,
    )
    if runner.hook_policy_for is None:
        raise RuntimeError("IQ requires the outbound policy")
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
        web_search_enabled=partial(iq_chat_v2.web_search_enabled, iq_deps.layout, host_private_dir),
        host_private_dir=host_private_dir,
        shared_catalog_dir=shared_catalog_dir,
        screens=screens,
        luna_only=luna_only,
    )

    runner.filter_pins = partial(iq_tools.eligible_pins, tool_deps)
    runner.check_pins = partial(iq_tools.eligible_pins, tool_deps, strict=True)
    runner.valid_binding = partial(iq_selections.valid_turn, chat_deps)
    runner.recover()
    iq_forks.fail_pending(chat_store, now=iq_chat._now())
    runner.on_complete = partial(iq_admission.drain_next, chat_deps)
    runner.on_auto_advance = partial(iq_chat_v2.auto_advance_after_step, chat_deps)
    return chat_deps


def _publication_config(dist: Path) -> PublicationConfig:
    manifest = dist / "connected-assets" / "source-provenance.json"
    try:
        provenance = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        provenance = None
    commit = provenance.get("git_commit") if isinstance(provenance, dict) else None
    sha = commit if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit) else ""
    return PublicationConfig(sha, "unconfigured")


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
    host_private_dir: Path | None = None,
    shared_catalog_dir: Path | None = None,
    local_user: str | None = None,
    iq_client_factory: iq_runtime.ClientFactory = iq_runtime.real_client,
    publication_config: PublicationConfig | None = None,
    _front_build: tuple[bytes, dict[str, Path]] | None = None,
    listener: socket.socket | None = None,
    runtime_snapshot: runtime_diagnostics.Snapshot | None = None,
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
    accounts = _configure_host_stores(
        root, host_private_dir, shared_catalog_dir, selected_accounts_dir, preview=preview
    )
    dist = (web or PROJECT / "web" / "dist").resolve()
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
    scheduler = _connected_scheduler(
        root,
        launcher,
        copilot_models,
        host_private_dir=host_private_dir,
        shared_catalog_dir=shared_catalog_dir,
        accounts_dir=accounts,
    )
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
        if host_private_dir is None:
            iq_deps, chat_store = _open_iq(accounts, scheduler.layout, market_desk)
        else:
            iq_deps, chat_store = _open_iq(
                accounts, scheduler.layout, market_desk, host_private_dir=host_private_dir
            )
        cfg = (iq_client_factory, environment, None if preview else scheduler.layout.root)
        iq_chat_deps = _iq_chat_deps(
            resources,
            iq_deps,
            chat_store,
            watchlist_store,
            cfg,
            host_private_dir=host_private_dir,
            shared_catalog_dir=shared_catalog_dir,
            screens=screen_db,
        )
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
        if runtime_snapshot is not None and not preview:
            page = page.replace(b"<head>", b'<head><meta name="credit-os-runtime" content="on">', 1)
        handler = _handler(
            _AppRoutes(
                dist,
                page,
                dict(
                    context,
                    copilot_models=scheduler.model_choices,
                    iq_inputs=isinstance(iq_deps, iq_routes.Deps),
                ),
                None,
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
                host_private_dir=host_private_dir,
                shared_catalog_dir=shared_catalog_dir,
                session_hmac_key=secrets.token_bytes(32),
                publication_config=publication_config or _publication_config(dist),
            ),
            read_only=read_only,
        )
        handler.accounts = accounts
        handler.local_user_id = local_account.id if local_account is not None else None
        handler.auth_routes = auth
        with Server(("127.0.0.1", port), handler, listener) as server:
            _apply_https_origin(server, https_origin)
            server.scheduler, server.signal, server.accounts = scheduler, hosted, accounts
            server.runtime_diagnostics = runtime_snapshot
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


def _env_sign_in_only(
    accounts_dir: Path | None,
    sign_in: bool,
    local_user: str | None,
    environment: Mapping[str, str],
) -> bool:
    """Whether sign-in came solely from ``CREDIT_OS_ACCOUNTS_DIR`` in ``environment``."""
    return (
        accounts_dir is None
        and not sign_in
        and local_user is None
        and bool(environment.get(ACCOUNTS_DIR_ENV))
    )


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
    host_private_dir: Path | None = None,
    shared_catalog_dir: Path | None = None,
    local_user: str | None = None,
    offline_start: bool = False,
    listener: socket.socket | None = None,
    runtime_snapshot: runtime_diagnostics.Snapshot | None = None,
) -> None:
    """Serve until interrupted: the HTTP server, the scheduler loop and, where Signal is hosted,
    its loop (started once the server is bound, stopped and joined on the way out). OSError
    when Signal's store cannot be opened. Offline startup recovers Signal without running its loop.
    The caller owns the listener until the server adopts it, including refusals before adoption."""
    environment = os.environ if environ is None else environ
    folder, https_origin = _server_settings(
        environment, accounts_dir, local_user, preview=synthetic, sign_in=sign_in
    )
    front_build = None
    if folder is not None and local_user is None:
        dist = (web or PROJECT / "web" / "dist").resolve()
        front_page, assets = read_front_page(dist), front_assets(dist)
        if front_page is None or not assets:
            reason = (
                f" (sign-in is on because {ACCOUNTS_DIR_ENV} is set)"
                if _env_sign_in_only(accounts_dir, sign_in, local_user, environment)
                else ""
            )
            raise ValueError(f"the front page is not built{reason}: run npm --prefix web run build")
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
            host_private_dir=host_private_dir,
            shared_catalog_dir=shared_catalog_dir,
            local_user=local_user,
            _front_build=front_build,
            listener=listener,
            runtime_snapshot=runtime_snapshot,
        ) as server,
        signal_host.running(server.signal, idle=offline_start),
    ):
        if not synthetic and server.accounts is None:
            print("sign-in is off", file=sys.stderr, flush=True)
        elif server.accounts is not None and _env_sign_in_only(
            accounts_dir, sign_in, local_user, environment
        ):
            print(
                f"sign-in is on because {ACCOUNTS_DIR_ENV} is set",
                file=sys.stderr,
                flush=True,
            )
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
            server.start_runtime_ocr(environment)
            address = https_origin or f"http://127.0.0.1:{server.server_address[1]}"
            print(f"{address}/", flush=True)
            service._loop(server.scheduler)
        finally:
            server.shutdown()
            worker.join()
