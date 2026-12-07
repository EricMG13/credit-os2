"""Library completeness chips and shared Watchlist/Portfolio scoping."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Any

from deploy_workflow import http_base
from deploy_workflow.accounts.store import PROFILE_TYPES
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer

from . import market
from .coverage_engine import authz as authz_mod
from .coverage_engine import live_builder, live_market, profiles, service_projections, statements
from .coverage_engine.signal_projection import (
    CALLER_DEADLINE_SECONDS,
    ProjectionReadResult,
    SignalProjectionReader,
    projection_path,
)
from .library_cards import _STORE_ERRORS, _blocked, _designated_output, library_rv_with_pricing

_LOG = logging.getLogger(__name__)
_CP = re.compile(r"\bCP-(?:[0-8][A-Z]?|DR|L10|MODEL|MEMO)(?:-[A-Z0-9]+)*\b:?\s*", re.IGNORECASE)
_TIERS = {"deep_credit_assessment": 0, "credit_snapshot": 0}
_TIERS |= {"lite_credit_assessment": 1, "custom": 2}
_FULL = frozenset(_TIERS) - {"custom"}


@dataclass(frozen=True)
class LibraryContext:
    """Server-scoped dependencies and caller context for Library summary reads."""

    market_desk: market.Desk | None = None
    signal_root: Path | None = None
    signal_reader: SignalProjectionReader | None = None
    watchlist_store: WatchlistStore | None = None
    principal: authz_mod.Principal | None = None
    preview: bool = False


def check_principal(principal: authz_mod.Principal) -> None:
    """Enforce active session/role checks on Library endpoints."""
    acct = principal.account
    if acct is not None and acct.disabled:
        raise http_base.refuse(403, "Account is disabled.")
    if principal.mode == "account" and (acct is None or acct.profile_type not in PROFILE_TYPES):
        raise http_base.refuse(403, "Account required.")


def _chip(ok: bool, state: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"available": ok, "state": state or ("available" if ok else "absent"), **extra}


def _read_signal(
    sig_root: Path | None, reader: SignalProjectionReader | None
) -> ProjectionReadResult:
    if sig_root is None:
        return ProjectionReadResult("disabled", None, 0.0, "disabled")
    path = sig_root if sig_root.suffix == ".json" else projection_path(sig_root)
    rdr = reader or SignalProjectionReader()
    try:
        return rdr.read(path, enabled=True, deadline_s=CALLER_DEADLINE_SECONDS)
    finally:
        if reader is None:
            rdr.close()


def _pinned_identities(
    sig: ProjectionReadResult, opts: LibraryContext, t0: float
) -> tuple[MarketIssuer, ...]:
    if opts.signal_reader is None or opts.signal_root is None:
        return ()
    budget = max(0.01, CALLER_DEADLINE_SECONDS - (monotonic() - t0) - 0.025)
    try:
        return live_market.pinned_identities(sig, opts.market_desk, budget)
    except _STORE_ERRORS as err:
        _LOG.warning("Library: pinned Signal identity read failed (%s).", type(err).__name__)
        return ()


def catalogue_by_folder(visible: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Index admitted catalogue entries by run folder ID."""
    entries = visible.get("catalogue", {}).get("real", [])
    return {e["id"]: e for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)}


def _representative_runs(
    visible: Mapping[str, Any], run_meta: Mapping[str, Mapping[str, Any]]
) -> dict[str, tuple[str, dict[str, Any], dict[str, Any] | None]]:
    by_fld = catalogue_by_folder(visible)
    chosen: dict[str, tuple[tuple[int, int, str, str, str], str, dict[str, Any]]] = {}
    for key, rec in visible.get("workspace", {}).get("runs", {}).items():
        fld = str(rec.get("folder") or "")
        if not (ikey := str(rec.get("issuerKey") or fld)):
            continue
        meta, entry = run_meta.get(key, {}), by_fld.get(fld)
        lead, pw = meta.get("lead"), str(rec.get("pathway") or "")
        c_ok = pw == "custom" and isinstance(lead, Mapping) and lead.get("module") == "CP-2"
        ver = meta.get("publicationVerified") is True
        ok_l = (pw in _FULL and bool(lead)) or c_ok
        std = ver and meta.get("assessmentScope") == "standard" and ok_l
        dt = str((entry or {}).get("date") or rec.get("asOf") or "")
        tier, pub = -(_TIERS.get(pw, 9) if std else 9), str(meta.get("publishedAt") or "")
        score = (1 if std else 0, tier, dt, pub, fld)
        if ikey not in chosen or score > chosen[ikey][0]:
            chosen[ikey] = (score, key, rec)
    return {k: (rk, r, by_fld.get(str(r.get("folder") or ""))) for k, (_, rk, r) in chosen.items()}


def _has_covenants(ws: dict[str, Any], rec: dict[str, Any], key: str) -> bool:
    handoffs = ws.get("handoffs", {})
    return any(
        (out := _designated_output(ws, rec, key, code))
        and not out.get("parseError")
        and isinstance(sha := out.get("sha256"), str)
        and (sec := handoffs.get(sha))
        and not _blocked(out, sec)
        for code in ("CP-4A", "CP-4")
    )


def _completeness_map(
    visible: Mapping[str, Any],
    run_meta: Mapping[str, Mapping[str, Any]],
    reps: Mapping[str, tuple[str, dict[str, Any], dict[str, Any] | None]],
    market_sig: tuple[set[str] | None, ProjectionReadResult],
    preview: bool,
) -> dict[str, dict[str, Any]]:
    ws, (priced, sig), out = visible.get("workspace", {}), market_sig, {}
    models = ws.get("models") or ()
    sig_ok = sig.state in {"ok", "empty"} and sig.projection is not None
    news = sig.projection.news_by_library_key if sig.projection else {}
    for ikey, (rkey, rec, _) in reps.items():
        r_st = profiles.classify_run_state({**rec, **run_meta.get(rkey, {})}, preview=preview).state
        rr = rec if "runId" in rec else {**rec, "runId": rkey}
        fc = statements.check_forecast_eligibility(run_record=rr, models=models)
        supp = fc.suppress_handoff_tables
        raw = _CP.sub("", fc.reason).strip(" :-") if fc.reason else ""
        ent = news.get(ikey)
        cnt = int(ent.get("count7d") or 0) if sig_ok and isinstance(ent, Mapping) else 0
        f_ex = {"withheld": supp, **({"reason": raw or "Forecast withheld"} if supp else {})}
        out[ikey] = {
            "R": _chip(r_st in {"Delivered", "Partial"}, r_st, pathway=rec.get("pathway") or ""),
            "F": _chip(fc.eligible, "withheld" if supp else None, **f_ex),
            "C": _chip(_has_covenants(ws, rec, rkey)),
            "M": _chip(False, "unavailable") if priced is None else _chip(ikey in priced),
            "S": _chip(cnt > 0, count7d=cnt) if sig_ok else _chip(False, "unavailable"),
        }
    return out


def _authorized_portfolios(
    layout: Layout,
    visible: Mapping[str, Any],
    reps: Mapping[str, tuple[str, dict[str, Any], dict[str, Any] | None]],
    tranches: Mapping[str, list[dict[str, Any]]],
    auth: tuple[authz_mod.Principal, authz_mod.CoverageAuthorizer],
) -> list[dict[str, Any]]:
    principal, authorizer = auth
    if principal.mode == "preview":
        return []
    rows = [{"key": ikey, "tranches": tranches.get(ikey, [])} for ikey in reps]
    newest = {ikey: (rkey, rec, ent or {}) for ikey, (rkey, rec, ent) in reps.items()}
    pdata = live_builder.read_portfolio_data(layout, visible.get("workspace", {}), rows, newest)
    members, js, out = pdata.get("portfolioMembers", {}), service_projections.json_safe, []
    for i in service_projections.metadata(pdata, principal, authorizer)["portfolios"]:
        sc, fld, k = i["portfolioScope"], i.get("runFolder"), i["key"]
        p = {"key": k, "name": i["name"], "kind": i["kind"], "portfolioScope": sc}
        p |= {"asOf": js(i.get("as_of")), "storedAt": js(i.get("stored_at"))}
        p |= {"positions": i.get("positions"), "issuerKeys": members.get((sc, fld or "", k), [])}
        p |= ({"runFolder": fld} if fld else {}) | ({"error": i["error"]} if i.get("error") else {})
        out.append(p)
    return out


def build_library_extension(
    layout: Layout,
    visible: dict[str, Any],
    run_meta: Mapping[str, Mapping[str, Any]],
    ctx: LibraryContext | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compute `rv`, completeness chips, authorized portfolios, watchlists, and signal state."""
    opts = ctx or LibraryContext()
    eff = opts.principal or authz_mod.Principal(None, "preview" if opts.preview else "local_user")
    check_principal(eff)
    t0 = monotonic()
    sig = _read_signal(opts.signal_root, opts.signal_reader)
    pinned = _pinned_identities(sig, opts, t0)
    rv_sig = None if opts.signal_reader is not None else opts.signal_root
    rv_reply, priced, tranches = library_rv_with_pricing(
        opts.market_desk, visible, rv_sig, pinned=pinned
    )
    reps, prev = _representative_runs(visible, run_meta), eff.mode == "preview"
    store = None if prev else opts.watchlist_store
    own = None if prev else live_builder.run_owner_lookup(layout)
    authz = authz_mod.CoverageAuthorizer(store, own)
    rows = [{"key": ikey, "tranches": tranches.get(ikey, [])} for ikey in reps]
    wls = store.list_for(eff.account) if store and eff.account else []
    watchlists = [
        {**w, "issuerKeys": [r["key"] for r in service_projections.watchlist_rows(rows, w)]}
        for w in wls
    ]
    return rv_reply, {
        "completeness": _completeness_map(visible, run_meta, reps, (priced, sig), opts.preview),
        "portfolios": _authorized_portfolios(layout, visible, reps, tranches, (eff, authz)),
        "watchlists": watchlists,
        "signalState": sig.state if sig.state in {"ok", "empty"} else "unavailable",
    }
