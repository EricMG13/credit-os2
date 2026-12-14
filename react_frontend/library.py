"""Library completeness chips and shared Watchlist/Portfolio scoping."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import sys
from collections.abc import Iterator, Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from types import ModuleType
from typing import Any
from zipimport import zipimporter

from deploy_workflow import http_base
from deploy_workflow.accounts.store import PROFILE_TYPES
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer

from . import admission, market
from .coverage_engine import authz as authz_mod
from .coverage_engine import live_builder, live_market, profiles, service_projections, statements
from .coverage_engine.signal_projection import (
    CALLER_DEADLINE_SECONDS,
    ProjectionReadResult,
    SignalProjectionReader,
    projection_path,
)
from .library_cards import (
    _STORE_ERRORS,
    _blocked,
    _designated_output,
    calendar_payload,
    lead_summary,
    library_rv_with_pricing,
    run_secured_leverage,
)

_LOG = logging.getLogger(__name__)
_CP = re.compile(r"\bCP-(?:[0-8][A-Z]?|DR|L10|MODEL|MEMO)(?:-[A-Z0-9]+)*\b:?\s*", re.IGNORECASE)
_TIERS = {"deep_credit_assessment": 0, "credit_snapshot": 0}
_TIERS |= {"lite_credit_assessment": 1, "custom": 2}
_FULL = frozenset(_TIERS) - {"custom"}
_META_KIND = "library_meta"
_META_PACKAGES = ("deploy_vii", "deploy_workflow", "react_frontend")
_CARD_IDENTITY = ("folder", "issuerKey", "pathway")
_RUN_FIELDS = (
    *_CARD_IDENTITY,
    "asOf",
    "runId",
    "issuer",
    "issuerName",
    "issuerTerms",
    "forecastWithheld",
)
_ISSUER_FIELDS = ("issuerKey", "issuerName", "issuerTerms")
_PRIVATE_META = {"record", "hasCovenants"}


def _loaded_module_file(name: str, module: object) -> Path | None:
    if (
        isinstance(module, ModuleType)
        and getattr(module, "__name__", None) == name
        and (filename := getattr(module, "__file__", None))
    ):
        return Path(filename)
    return None


def _raise_walk_error(error: OSError) -> None:
    raise error


def _meta_source_paths(package: str, root: Path) -> Iterator[tuple[str, Path]]:
    for directory, subdirs, files in root.walk(on_error=_raise_walk_error):
        subdirs[:] = sorted(d for d in subdirs if d != "__pycache__" and not d.startswith("."))
        for filename in sorted(files):
            if filename.endswith(".py") and not filename.startswith("."):
                path = directory / filename
                relative = path.relative_to(root)
                parts = relative.with_suffix("").parts
                name = ".".join((package, *(parts[:-1] if filename == "__init__.py" else parts)))
                yield relative.as_posix(), _loaded_module_file(name, sys.modules.get(name)) or path


def _bundled_meta_paths(package: str) -> Iterator[tuple[str, Path]]:
    loader = sys.modules[package].__loader__
    if isinstance(loader, zipimporter):
        # Fingerprint unloaded dependencies as well as loaded modules in the archive.
        yield "archive", Path(loader.archive)
        return
    if getattr(sys, "frozen", False):
        yield "executable", Path(sys.executable)
    for name, module in sorted(sys.modules.copy().items()):
        if name != package and not name.startswith(f"{package}."):
            continue
        if (path := _loaded_module_file(name, module)) is not None and path.is_file():
            yield name, path


def _library_meta_version() -> str | None:
    digest = hashlib.sha256()
    try:
        for package in _META_PACKAGES:
            roots = map(Path, getattr(sys.modules[package], "__path__", ()))
            sources = [
                item
                for root in roots
                if root.is_dir()
                for item in _meta_source_paths(package, root)
            ] or list(_bundled_meta_paths(package))
            if not sources:
                raise OSError(f"no source or build files for {package}")
            for name, path in sources:
                digest.update(f"{package}/{name}\0".encode())
                digest.update(hashlib.sha256(path.read_bytes()).digest())
    except OSError as error:
        _LOG.warning("Library card caching disabled: source fingerprint unavailable (%s)", error)
        return None
    return digest.hexdigest()


LIBRARY_META_VERSION = _library_meta_version()


@dataclass(frozen=True)
class LibraryContext:
    """Server-scoped dependencies and caller context for Library summary reads."""

    market_desk: market.Desk | None = None
    signal_root: Path | None = None
    signal_reader: SignalProjectionReader | None = None
    watchlist_store: WatchlistStore | None = None
    principal: authz_mod.Principal | None = None
    preview: bool = False
    read_only: bool = False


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


def _covenant_chip(
    ws: dict[str, Any], rec: dict[str, Any], key: str, meta: Mapping[str, Any]
) -> dict[str, Any]:
    return _chip(meta["hasCovenants"] if "hasCovenants" in meta else _has_covenants(ws, rec, key))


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
        meta = run_meta.get(rkey, {})
        r_st = profiles.classify_run_state({**rec, **meta}, preview=preview).state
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
            "C": _covenant_chip(ws, rec, rkey, meta),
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
    reps, prev = _representative_runs(visible, run_meta), opts.preview or eff.mode == "preview"
    store = None if prev else opts.watchlist_store
    own = None if prev else admission.run_owner_lookup(layout)
    authz = authz_mod.CoverageAuthorizer(store, own)
    rows = [{"key": ikey, "tranches": tranches.get(ikey, [])} for ikey in reps]
    wls = store.list_for(eff.account) if store and eff.account else []
    watchlists = [
        {**w, "issuerKeys": [r["key"] for r in service_projections.watchlist_rows(rows, w)]}
        for w in wls
    ]
    return rv_reply, {
        "completeness": _completeness_map(visible, run_meta, reps, (priced, sig), prev),
        "portfolios": (
            [] if prev else _authorized_portfolios(layout, visible, reps, tranches, (eff, authz))
        ),
        "watchlists": watchlists,
        "signalState": sig.state if sig.state in {"ok", "empty"} else "unavailable",
    }


def _card_metadata(ws: dict[str, Any], record: dict[str, Any], key: str) -> dict[str, Any]:
    verified = record.get("publicationVerified") is True
    meta = {
        "publicationVerified": verified,
        "lead": lead_summary(ws, record, key) if verified else None,
        "assessmentScope": (record.get("assessmentScope") or "unverified")
        if verified
        else "unverified",
        "publishedAt": record.get("publishedAt") if verified else None,
        "calendar": calendar_payload(ws, key),
    }
    if (secured := run_secured_leverage(ws, record, key)) is not None:
        meta["securedLeverage"] = secured
    return meta


def _run_library_meta(db: sqlite3.Connection, folder: str, key: str) -> dict[str, Any]:
    payload = library_store.get_run_payload(db, folder)
    if payload is None:
        raise library_store.LibraryStoreError(f"Missing library payload for {folder}")
    record = payload["run"]
    ws = {"runs": {key: record}, "outputs": payload["outputs"], "handoffs": payload["handoffs"]}
    return {
        **_card_metadata(ws, record, key),
        "record": {field: record[field] for field in _RUN_FIELDS if field in record},
        "hasCovenants": _has_covenants(ws, record, key),
    }


def _read_run_cache(
    db: sqlite3.Connection, folder: str, keys: library_store.RunCacheKeys, version: str
) -> dict[str, Any] | None:
    try:
        cached = library_store.get_cached(
            db, folder, _META_KIND, extractor_version=version, expected_keys=keys
        )
        if cached is None or (isinstance(cached, dict) and isinstance(cached.get("record"), dict)):
            return cached
        raise library_store.LibraryStoreError("Invalid Library card cache entry")
    except library_store.LibraryStoreError as error:
        _LOG.warning("Library: recalculating card cache for %s (%s)", folder, error)
        return None


def _cached_library_meta(
    db: sqlite3.Connection, library_dir: Path, row: dict[str, Any], *, read_only: bool
) -> dict[str, Any]:
    folder = row["folder"]
    version = LIBRARY_META_VERSION
    if read_only or version is None:
        return _run_library_meta(db, folder, row["run_key"])
    keys = library_store.RunCacheKeys(*(row[key] for key in library_store.RunCacheKeys._fields))
    if (cached := _read_run_cache(db, folder, keys, version)) is not None:
        return cached
    result = _run_library_meta(db, folder, row["run_key"])
    library_store.put_cached(
        library_dir, folder, _META_KIND, extractor_version=version, keys=keys, payload=result
    )
    return result


def _listed_entry(run: Mapping[str, Any]) -> dict[str, Any]:
    return {field: value for field, value in run.items() if field != "files"}


def _card_identity(record: Mapping[str, Any]) -> dict[str, Any]:
    return {field: record[field] for field in _CARD_IDENTITY if field in record}


def _current_record(row: dict[str, Any], cached: dict[str, Any]) -> dict[str, Any]:
    summary = json.loads(row["run_summary_json"])
    record = {**cached, **{field: summary[field] for field in _ISSUER_FIELDS if field in summary}}
    if summary.get("issuerKey") == row["folder"] and cached.get("issuerKey") != row["folder"]:
        # The publisher uses the folder as a SQL grouping key for an unrecorded issuer.
        if "issuerKey" in cached:
            record["issuerKey"] = None
        else:
            record.pop("issuerKey", None)
    return record


def _order(meta: Mapping[str, str], key: str) -> dict[str, int]:
    return {identity: i for i, identity in enumerate(json.loads(meta.get(key, "[]")))}


def _sqlite_catalogue(
    listed: list[dict[str, Any]], meta: Mapping[str, str], flt: admission.AdmissionFilter
) -> list[dict[str, Any]]:
    listed.extend(
        entry
        for entry in json.loads(meta.get("unshown_catalogue_json", "[]"))
        if not flt.is_hidden(entry["id"])
    )
    if order := _order(meta, "catalogue_order_json"):
        listed.sort(key=lambda run: order.get(run["id"], len(order)))
    else:
        # Minimal publications can omit the publisher's explicit order.
        listed.sort(key=lambda run: run["id"])
        listed.sort(key=lambda run: run.get("date") or "", reverse=True)
        listed.sort(key=lambda run: run.get("name") or "")
    return listed


def _sqlite_library(
    layout: Layout, *, read_only: bool
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    flt = admission.admitted_filter(layout)
    records, run_meta, listed = {}, {}, []
    with closing(admission.open_library_ro(layout)) as db:
        # Keep models, summaries and cache misses on the same publication revision.
        db.execute("BEGIN")
        meta = library_store.read_meta(db)
        rows = (
            []
            if flt.state_blocked
            else library_store.list_runs(
                db, exclude_folders=flt.unfinished, exclude_unreadable_stems=flt.unreadable_stems
            )
        )
        if order := _order(meta, "run_order_json"):
            rows.sort(key=lambda row: order.get(row["run_key"], len(order)))
        for row in rows:
            key = row["run_key"]
            cached = _cached_library_meta(db, layout.engine / "library", row, read_only=read_only)
            records[key] = _current_record(row, cached["record"])
            run_meta[key] = cached
            listed.append(json.loads(row["catalogue_json"]))
    models = [
        model
        for model in json.loads(meta["models_json"]) or ()
        if not flt.is_hidden(model.get("runId")) and not flt.is_hidden(model.get("runFolder"))
    ]
    visible = {
        "catalogue": {"real": _sqlite_catalogue(listed, meta, flt)},
        "workspace": {"runs": records, "models": models},
        "preview": json.loads(meta["preview_json"]),
    }
    return visible, run_meta


def library_index_reply(
    layout: Layout,
    *,
    market_desk: market.Desk | None = None,
    signal_root: Path | None = None,
    library_ctx: LibraryContext | None = None,
) -> http_base.Reply:
    """Serve the Library catalogue and its dynamic desk and account fields."""
    ctx = library_ctx or LibraryContext(market_desk=market_desk, signal_root=signal_root)
    if ctx.principal is not None:
        check_principal(ctx.principal)
    if admission.has_library_db(layout):
        read_only = (
            ctx.read_only
            or ctx.preview
            or (ctx.principal is not None and ctx.principal.mode == "preview")
        )
        visible, run_meta = _sqlite_library(layout, read_only=read_only)
    else:
        snapshot = admission.published(layout)
        if snapshot is None:
            return http_base.Reply(200, None)
        visible = admission.admitted(snapshot, layout)
        ws = visible["workspace"]
        run_meta = {key: _card_metadata(ws, rec, key) for key, rec in ws.get("runs", {}).items()}
    records = visible["workspace"].get("runs", {})
    cards = {
        key: {
            **_card_identity(records[key]),
            **{field: val for field, val in meta.items() if field not in _PRIVATE_META},
        }
        for key, meta in run_meta.items()
    }
    rv, extended = build_library_extension(layout, visible, run_meta, ctx)
    return http_base.Reply(
        200,
        {
            "catalogue": {
                "real": [_listed_entry(run) for run in visible["catalogue"].get("real", [])]
            },
            "workspace": {"runs": cards},
            "preview": visible.get("preview"),
            "rv": rv,
            **extended,
        },
        {"Cache-Control": "no-store"},
    )
