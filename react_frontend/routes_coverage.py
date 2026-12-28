"""Dispatch Coverage, Library, market and Signal companion requests."""

from __future__ import annotations

import json
import sqlite3
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import store as iq_store

from . import (
    admission,
    library,
    library_evidence,
    market,
    market_match,
    screens,
    signal_companions,
    sources,
)
from . import iq as iq_routes
from .coverage_engine import http_routes, watchlist_routes
from .coverage_engine.authz import Principal
from .library import library_index_reply as _library_index
from .routes_deliverables import _legacy_scope, _library_db_dir, _publication_db

if TYPE_CHECKING:
    from . import _AppRoutes, _SignalReplies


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
    _library_get_request(handler, url, routes)


def _library_get_request(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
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
    from .routes_notes import note_comparison_policy

    sig_root = routes.signal.loop.root if routes.signal is not None else None
    iq, viewer = routes.iq, principal.account
    ctx = library.LibraryContext(
        routes.market_desk,
        sig_root,
        routes.signal_reader,
        routes.watchlists,
        principal,
        routes.preview,
        read_only=routes.preview,
        host_private_dir=(
            routes.host_private_dir or handler._service.scheduler.settings.host_private_dir
        ),
        iq_db_path=iq.accounts / iq_store.FILE if isinstance(iq, iq_routes.Deps) else None,
        accounts_dir=handler.accounts,
        viewer_user_id=viewer.id if viewer is not None else None,
        viewer_is_admin=viewer is not None and viewer.profile_type == "admin",
        shared_catalog_dir=routes.shared_catalog_dir,
        note_comparison_access=note_comparison_policy(routes),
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
