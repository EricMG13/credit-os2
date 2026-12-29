"""Library completeness chips and shared Watchlist/Portfolio scoping."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import zlib
from collections import OrderedDict
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from functools import cache, partial
from itertools import batched
from pathlib import Path
from stat import S_ISDIR, S_ISREG
from time import monotonic
from types import ModuleType
from typing import Any
from urllib.parse import quote
from zipimport import zipimporter

from deploy_workflow import confidence, credit_snapshot, http_base, library_index, recommendation
from deploy_workflow.accounts import entitlements, store
from deploy_workflow.accounts.store import PROFILE_TYPES
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.analysis_projection import ANALYSIS_APPLICABLE, UNVERIFIED_DEAL
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import edition_rights, install, note_assembly, notes
from deploy_workflow.iq.connector_observations import evaluate_note_connector_rights
from deploy_workflow.iq.workbench_schema import has_table
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import DelivRevisionDto, MnpiLabel, can_read_private
from deploy_workflow.valuation_engine import (
    CreditScoreSummaryDto,
    EvidenceAxisDto,
    GroundingAxisDto,
    ReadinessBlocker,
    ValuationResultDto,
)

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
_PROVED = object()
_PRIVATE_META = {"record", "hasCovenants", ANALYSIS_APPLICABLE, "_analysis_receipt"}
_PROJECTED_ANALYSIS = ("trust_strip", "tranche_proposals", "deal_hold")
_ANALYSIS_INPUTS = (*_PROJECTED_ANALYSIS, "trust_inputs", "valuation_inputs")
_MAX_CACHE_ENTRIES = 2048
_CACHE_LOCK = threading.Lock()
type _RowKey = tuple[bytes, str, bytes, bytes]
type _RunMap = dict[str, dict[str, Any]]
type _LoadedRows = tuple[_RunMap, _RunMap, list[dict[str, Any]]]
type _CacheMap = dict[str, Any]
_CACHE_MISS = object()


@dataclass(frozen=True, slots=True)
class _PersistItem:
    params: tuple[object, ...]
    digest: bytes
    meta_json: str
    row_key: _RowKey
    row_json: str


@dataclass(frozen=True, slots=True)
class _CacheBatch:
    db_file: str
    pre_inode: tuple[int, int] | None
    pending_meta: list[tuple[bytes, str]]
    pending_rows: list[tuple[_RowKey, str]]
    to_persist: list[_PersistItem]


_META_CACHE: OrderedDict[bytes, str] = OrderedDict()
_ROW_CACHE: OrderedDict[_RowKey, str] = OrderedDict()
_PERSIST_SQL = (
    "INSERT OR REPLACE INTO run_cache(folder,cache_kind,extractor_version,delivery_sha256,"
    "workflow_sha256,completion_sha256,run_fingerprint_sha256,payload_zlib) "
    "SELECT r.folder,?,?,r.delivery_sha256,r.workflow_sha256,r.completion_sha256,"
    "r.run_fingerprint_sha256,? FROM runs r JOIN run_payloads p ON p.folder=r.folder "
    "WHERE r.folder=? AND r.run_key=? AND r.delivery_sha256=? AND r.workflow_sha256=? "
    "AND r.completion_sha256=? AND r.run_fingerprint_sha256=? "
    "AND CASE WHEN typeof(p.payload_zlib)='blob' THEN library_payload_sha256(p.payload_zlib) END=?"
)


def clear_meta_cache() -> None:
    """Clear in-process Library card metadata and overlaid row caches."""
    with _CACHE_LOCK:
        _META_CACHE.clear()
        _ROW_CACHE.clear()


def _dump_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


def _lru_get[K](cache: OrderedDict[K, str], key: K) -> str | None:
    value = cache.get(key)
    if value is not None:
        cache.move_to_end(key)
    return value


def _lru_put[K](cache: OrderedDict[K, str], key: K, value: str) -> None:
    cache[key] = value
    cache.move_to_end(key)
    while len(cache) > _MAX_CACHE_ENTRIES:
        cache.popitem(last=False)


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
    host_private_dir: Path | None = None
    iq_db_path: Path | None = None
    accounts_dir: Path | None = None
    viewer_user_id: int | None = None
    viewer_is_admin: bool = False
    shared_catalog_dir: Path | None = None
    note_comparison_access: Callable[[int], note_assembly.ComparisonAccess] | None = None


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


def _analysis_rows(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("Structured analysis rows must be an array")
    return value


def _trust_strip(inputs: Mapping[str, object]) -> dict[str, object]:
    evidence = EvidenceAxisDto.from_dict(inputs["evidence"])
    grounding = [
        GroundingAxisDto.from_dict(row) for row in _analysis_rows(inputs["module_groundings"])
    ]
    blockers = [
        ReadinessBlocker.from_dict(row) for row in _analysis_rows(inputs["readiness_blockers"])
    ]
    return confidence.rollup_trust_strip(evidence, grounding, blockers).to_dict()


def _tranche_proposals(inputs: Mapping[str, object]) -> list[dict[str, object]]:
    score = CreditScoreSummaryDto.from_dict(inputs["credit_score"])
    valuations = (ValuationResultDto.from_dict(row) for row in _analysis_rows(inputs["valuations"]))
    return [
        recommendation.cohort_instrument_proposal(score, valuation).to_dict()
        for valuation in valuations
    ]


def run_analysis_fields(record: dict[str, Any]) -> dict[str, object]:
    """Consume the receipt proof before the report record is serialized."""
    if record.pop("_analysis_receipt", None) is not _PROVED:
        if any(field in record for field in _ANALYSIS_INPUTS):
            for field in _ANALYSIS_INPUTS:
                record.pop(field, None)
            return {"deal_hold": UNVERIFIED_DEAL}
        return {}
    if record.get("publicationVerified") is not True:
        return {}
    result: dict[str, object] = {}
    if reason := record.get("deal_hold"):
        result["deal_hold"] = reason
    trust = record.get("trust_inputs")
    if isinstance(projected := record.get("trust_strip"), Mapping):
        result["trust_strip"] = projected
    elif isinstance(trust, Mapping) and (
        {"evidence", "module_groundings", "readiness_blockers"} <= trust.keys()
    ):
        try:
            result["trust_strip"] = _trust_strip(trust)
        except (ValueError, TypeError) as error:
            _LOG.warning("Library: invalid Trust Strip inputs (%s)", type(error).__name__)
    treatment = record.get("actionTreatment")
    if isinstance(treatment, Mapping) and treatment.get("CP-3") is not None:
        return result
    valuation = record.get("valuation_inputs")
    if isinstance(proposals := record.get("tranche_proposals"), list):
        result["tranche_proposals"] = proposals
    elif isinstance(valuation, Mapping) and {"credit_score", "valuations"} <= valuation.keys():
        try:
            result["tranche_proposals"] = _tranche_proposals(valuation)
        except (ValueError, TypeError) as error:
            _LOG.warning("Library: invalid tranche proposal inputs (%s)", type(error).__name__)
    return result


def has_projected_analysis(record: Mapping[str, Any]) -> bool:
    return record.get(ANALYSIS_APPLICABLE) is True or any(
        field in record for field in _ANALYSIS_INPUTS
    )


def _stored_analysis_delivery(row: Mapping[str, Any]) -> Mapping[str, object] | None:
    summary = json.loads(row["run_summary_json"])
    publisher = summary.get("_publisher")
    delivery = publisher.get("delivery") if isinstance(publisher, dict) else None
    if isinstance(delivery, dict) and isinstance(delivery.get("delivery_sha256"), str):
        return delivery
    return None


def _plain_analysis_run(root: Path, folder: str) -> Path:
    if not folder or folder.startswith(".") or any(char in folder for char in "/\\:\0"):
        raise library_index.Refused("invalid published run folder")
    path = root / folder
    for directory in (root, path):
        info = directory.lstat()
        if not S_ISDIR(info.st_mode) or admission._is_link(info):
            raise library_index.Refused("the published run is not in a plain directory")
    return path


def refresh_run_analysis(root: Path, record: dict[str, Any], row: Mapping[str, Any]) -> None:
    """Replace receipt-bound display fields after cache lookup, using the admitted row's seal."""
    for field in (*_ANALYSIS_INPUTS, "_analysis_receipt"):
        record.pop(field, None)
    record["deal_hold"] = UNVERIFIED_DEAL
    stored = _stored_analysis_delivery(row)
    if stored is None or record.get("publicationVerified") is not True:
        return
    try:
        folder = _plain_analysis_run(root, row["folder"])
        analysis = credit_snapshot.published_delivery_analysis(folder, stored)
        record.pop("deal_hold")
        record.update(analysis)
        record["_analysis_receipt"] = _PROVED
    except (OSError, library_index.Refused, RecursionError) as error:
        _LOG.warning("Library: verified run analysis withheld (%s)", type(error).__name__)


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
        **run_analysis_fields(record.copy()),
    }
    if (secured := run_secured_leverage(ws, record, key)) is not None:
        meta["securedLeverage"] = secured
    if record.get(ANALYSIS_APPLICABLE) is True:
        meta[ANALYSIS_APPLICABLE] = True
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


def _validate_run_cache(cached: object) -> dict[str, Any]:
    if isinstance(cached, dict) and isinstance(cached.get("record"), dict):
        return cached
    raise library_store.LibraryStoreError("Invalid Library card cache entry")


def _unpack_run_cache(folder: str, payload: object) -> tuple[dict[str, Any], str] | None:
    try:
        cached = _validate_run_cache(library_store._unpack(payload))
        return cached, _dump_json(cached)
    except (library_store.LibraryStoreError, ValueError, TypeError) as error:
        _LOG.warning("Library: recalculating card cache for %s (%s)", folder, error)
        return None


def _read_run_cache(
    db: sqlite3.Connection, folder: str, keys: library_store.RunCacheKeys, version: str
) -> dict[str, Any] | None:
    try:
        cached = library_store.get_cached(
            db, folder, _META_KIND, extractor_version=version, expected_keys=keys
        )
        return None if cached is None else _validate_run_cache(cached)
    except library_store.LibraryStoreError as error:
        _LOG.warning("Library: recalculating card cache for %s (%s)", folder, error)
        return None


def _run_cache_keys(row: Mapping[str, Any]) -> library_store.RunCacheKeys:
    return library_store.RunCacheKeys(*(row[key] for key in library_store.RunCacheKeys._fields))


def _file_inode(path: Path | str) -> tuple[int, int] | None:
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return (st.st_dev, st.st_ino) if S_ISREG(st.st_mode) and not admission._is_link(st) else None


def _pre_open_inode(layout: Layout) -> tuple[int, int] | None:
    try:
        directory = library_store.validate_local_library_dir(layout.engine / "library")
    except library_store.LibraryStoreError:
        return None
    return _file_inode(library_store.db_path(directory))


def _db_file(db: sqlite3.Connection) -> str | None:
    for row in db.execute("PRAGMA database_list"):
        if row[1] == "main":
            val = str(row[2] or "")
            return None if not val or val == ":memory:" else val
    return None


def _row_key(meta_digest: bytes, row: Mapping[str, Any]) -> _RowKey:
    return (
        meta_digest,
        str(row["folder"]),
        hashlib.sha256(str(row["run_summary_json"]).encode("utf-8")).digest(),
        hashlib.sha256(str(row["catalogue_json"]).encode("utf-8")).digest(),
    )


def _bulk_run_cache(db: sqlite3.Connection, version: str, folders: Sequence[str]) -> dict[str, Any]:
    query = (
        "SELECT c.folder, CASE WHEN typeof(c.payload_zlib) = 'blob' "
        "THEN c.payload_zlib ELSE NULL END FROM run_cache c "
        "JOIN runs r ON r.folder = c.folder AND r.delivery_sha256 = c.delivery_sha256 "
        "AND r.workflow_sha256 = c.workflow_sha256 AND r.completion_sha256 = c.completion_sha256 "
        "AND r.run_fingerprint_sha256 = c.run_fingerprint_sha256 "
        "WHERE c.cache_kind = ? AND c.extractor_version = ? AND c.folder IN"
    )
    return {
        folder: blob
        for chunk in batched(folders, 500)
        for folder, blob in db.execute(
            f"{query} ({','.join('?' for _ in chunk)})", (_META_KIND, version, *chunk)
        )
    }


def _lookup_in_memory(
    meta_digests: list[bytes | None], row_keys: list[_RowKey | None]
) -> tuple[list[dict[str, Any] | None], list[list[dict[str, Any]] | None]]:
    with _CACHE_LOCK:
        m_raw = [None if d is None else _lru_get(_META_CACHE, d) for d in meta_digests]
        r_raw = [None if k is None else _lru_get(_ROW_CACHE, k) for k in row_keys]
    meta_hits = [None if raw is None else json.loads(raw) for raw in m_raw]
    row_hits = [None if raw is None else json.loads(raw) for raw in r_raw]
    return meta_hits, row_hits


def _store_in_memory(
    pending_meta: list[tuple[bytes, str]], pending_rows: list[tuple[_RowKey, str]]
) -> None:
    if not pending_meta and not pending_rows:
        return
    with _CACHE_LOCK:
        for meta_digest, meta_json in pending_meta:
            _lru_put(_META_CACHE, meta_digest, meta_json)
        for row_key, row_json in pending_rows:
            _lru_put(_ROW_CACHE, row_key, row_json)


def _resolve_meta_miss(
    db: sqlite3.Connection, row: Mapping[str, Any], cached_blob: object
) -> tuple[dict[str, Any], str | None]:
    folder = row["folder"]
    decoded = None if cached_blob is _CACHE_MISS else _unpack_run_cache(folder, cached_blob)
    return decoded if decoded is not None else (_run_library_meta(db, folder, row["run_key"]), None)


def _prepare_cache_lookups(
    db: sqlite3.Connection, rows: list[dict[str, Any]], version: str
) -> tuple[list[library_store.RunCacheKeys], list[bytes | None], list[_RowKey | None], _CacheMap]:
    bulk_blobs = _bulk_run_cache(db, version, [row["folder"] for row in rows])
    keys_list = [_run_cache_keys(row) for row in rows]
    blobs = (bulk_blobs.get(row["folder"]) for row in rows)
    digests = [hashlib.sha256(b).digest() if b is not None else None for b in blobs]
    rkeys = [None if d is None else _row_key(d, r) for d, r in zip(digests, rows, strict=True)]
    return keys_list, digests, rkeys, bulk_blobs


def _build_persist_item(
    db: sqlite3.Connection,
    row: Mapping[str, Any],
    keys: library_store.RunCacheKeys,
    version: str,
    meta: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], _PersistItem | None]:
    folder = str(row["folder"])
    raw = db.execute("SELECT payload_zlib FROM run_payloads WHERE folder=?", (folder,)).fetchone()
    overlaid = _current_record(row, meta["record"])
    entry: dict[str, Any] = json.loads(row["catalogue_json"])
    if raw is None or not isinstance(raw[0], (bytes, bytearray, memoryview)):
        return overlaid, entry, None
    meta_json = _dump_json(meta)
    packed = zlib.compress(meta_json.encode("utf-8"))
    digest = hashlib.sha256(packed).digest()
    # Keep the revision guard without holding the source blob until the reader closes.
    source_digest = hashlib.sha256(raw[0]).digest()
    params = (_META_KIND, version, packed, folder, row["run_key"], *keys, source_digest)
    row_json = _dump_json([overlaid, entry])
    item = _PersistItem(params, digest, meta_json, _row_key(digest, row), row_json)
    return overlaid, entry, item


def _load_cached_rows(
    db: sqlite3.Connection,
    rows: list[dict[str, Any]],
    version: str,
    *,
    pre_inode: tuple[int, int] | None = None,
) -> tuple[_RunMap, _RunMap, list[dict[str, Any]], _CacheBatch | None]:
    if not rows:
        return {}, {}, [], None
    if (db_file := _db_file(db)) is None:
        return (*_load_uncached_rows(db, rows), None)
    keys_list, meta_digests, row_keys, bulk_blobs = _prepare_cache_lookups(db, rows, version)
    meta_hits, row_hits = _lookup_in_memory(meta_digests, row_keys)
    records: _RunMap = {}
    run_meta: _RunMap = {}
    listed: list[dict[str, Any]] = []
    pending_meta: list[tuple[bytes, str]] = []
    pending_rows: list[tuple[_RowKey, str]] = []
    to_persist: list[_PersistItem] = []
    for row, keys, digest, rkey, cached_meta, cached_row in zip(
        rows, keys_list, meta_digests, row_keys, meta_hits, row_hits, strict=True
    ):
        if cached_meta is not None:
            resolved_meta, need_put = cached_meta, False
        else:
            resolved_meta, meta_json = _resolve_meta_miss(
                db, row, bulk_blobs.get(row["folder"], _CACHE_MISS)
            )
            need_put = meta_json is None
            if meta_json is not None and digest is not None:
                pending_meta.append((digest, meta_json))
        if need_put:
            overlaid, entry, item = _build_persist_item(db, row, keys, version, resolved_meta)
            if item is not None:
                to_persist.append(item)
        elif cached_row is not None:
            overlaid, entry = cached_row
        else:
            overlaid = _current_record(row, resolved_meta["record"])
            entry = json.loads(row["catalogue_json"])
            if rkey is not None:
                pending_rows.append((rkey, _dump_json([overlaid, entry])))
        key = row["run_key"]
        records[key], run_meta[key] = overlaid, resolved_meta
        listed.append(entry)
    batch = _CacheBatch(db_file, pre_inode, pending_meta, pending_rows, to_persist)
    return records, run_meta, listed, batch


def _persist_run_cache(db_dir: Path, items: list[_PersistItem]) -> list[_PersistItem]:
    if not items:
        return []
    written: list[_PersistItem] = []
    try:
        with closing(library_store.open_db(db_dir)) as db:
            db.create_function(
                "library_payload_sha256",
                1,
                lambda blob: hashlib.sha256(blob).digest(),
                deterministic=True,
            )
            db.execute("BEGIN IMMEDIATE")
            try:
                for item in items:
                    if db.execute(_PERSIST_SQL, item.params).rowcount == 1:
                        written.append(item)
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
    except (
        library_store.LibraryStoreError,
        sqlite3.IntegrityError,
        sqlite3.OperationalError,
    ) as exc:
        _LOG.warning("Could not store library run cache: %s", type(exc).__name__)
        return []
    return written


def _persist_and_cache(batch: _CacheBatch) -> None:
    path = Path(batch.db_file)
    if batch.to_persist and batch.pre_inode is not None and _file_inode(path) == batch.pre_inode:
        for item in _persist_run_cache(path.parent, batch.to_persist):
            batch.pending_meta.append((item.digest, item.meta_json))
            batch.pending_rows.append((item.row_key, item.row_json))
    _store_in_memory(batch.pending_meta, batch.pending_rows)


def _load_uncached_rows(db: sqlite3.Connection, rows: list[dict[str, Any]]) -> _LoadedRows:
    records: _RunMap = {}
    run_meta: _RunMap = {}
    listed: list[dict[str, Any]] = []
    for row in rows:
        key = row["run_key"]
        cached = _run_library_meta(db, row["folder"], key)
        records[key] = _current_record(row, cached["record"])
        run_meta[key] = cached
        listed.append(json.loads(row["catalogue_json"]))
    return records, run_meta, listed


def _listed_entry(run: Mapping[str, Any]) -> dict[str, Any]:
    return {field: value for field, value in run.items() if field != "files"}


def _card_identity(record: Mapping[str, Any]) -> dict[str, Any]:
    return {field: record[field] for field in _CARD_IDENTITY if field in record}


def _current_record(row: Mapping[str, Any], cached: dict[str, Any]) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(_dump_json(cached))
    library_store.overlay_run_summary(record, json.loads(row["run_summary_json"]), row["folder"])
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
    version = LIBRARY_META_VERSION
    pre_inode = None if read_only or version is None else _pre_open_inode(layout)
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
        if read_only or version is None:
            records, run_meta, listed = _load_uncached_rows(db, rows)
            cache_batch = None
        else:
            records, run_meta, listed, cache_batch = _load_cached_rows(
                db, rows, version, pre_inode=pre_inode
            )
    if cache_batch is not None:
        _persist_and_cache(cache_batch)
    # A cache hit is evidence about the publication row, not current source availability.
    for row in rows:
        card = run_meta[row["run_key"]]
        if has_projected_analysis(card):
            refresh_run_analysis(layout.runs, card, row)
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


@dataclass(frozen=True)
class _PublishedEdition:
    kind: str
    issuers: tuple[str, ...]
    author_id: int
    published_at: str
    version: int
    href: str


def _snapshot_editions(
    db: sqlite3.Connection, actor: int | None, folders: Mapping[str, str]
) -> Iterator[_PublishedEdition]:
    for row in db.execute("SELECT * FROM deliv_revisions WHERE state = 'published'"):
        try:
            revision = DelivRevisionDto(*row)
        except ValueError:
            _LOG.warning("Library: withholding a malformed Snapshot edition")
            continue
        if revision.mnpi_label == "public" or (
            actor is not None and entitlements.can_read_private(db, revision, actor)
        ):
            folder = revision.run_folder
            issuer = revision.issuer_id.removeprefix("id:")
            yield _PublishedEdition(
                "Credit Snapshot Edition",
                (revision.issuer_id,),
                revision.owner_id,
                revision.created_at,
                revision.version,
                f"/connected/deliverables/{quote(folder, safe='')}/credit-snapshot.html"
                if folders.get(folder) in (issuer, f"id:{issuer}")
                else "",
            )


def _may_read_edition(
    db: sqlite3.Connection,
    label: MnpiLabel,
    issuers: tuple[str, ...],
    owner: int,
    actor: int | None,
) -> bool:
    if label == "public":
        return True
    if actor is None:
        return False
    if actor == owner:
        return True
    if not issuers:
        return False
    return all(
        canonical is not None
        and can_read_private(
            mnpi_label=label,
            issuer_id=canonical,
            owner_id=owner,
            actor_id=actor,
            entitlement=entitlements.get_entitlement_for_issuer(db, canonical, actor),
        )
        for canonical in map(entitlements.canonical_issuer_id, issuers)
    )


def _note_editions(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    actor: int | None,
    *,
    outside: tuple[Path, ...] = (),
    source_check: notes.SourceCheck | None = None,
) -> Iterator[_PublishedEdition]:
    if not has_table(iq, "research_notes"):
        return
    reader = notes.PublicationReader(actor, outside, source_check=source_check)
    rows = iq.execute(
        """SELECT n.idea_id, n.owner_id, n.mnpi_label, n.updated_at, v.n, v.issuers
           FROM research_notes n JOIN ideas i ON i.id = n.idea_id AND i.owner_id = n.owner_id
           JOIN thesis_versions v ON v.id = (
               SELECT id FROM thesis_versions WHERE idea_id = n.idea_id ORDER BY n DESC LIMIT 1
           )
           WHERE n.status = 'published' AND i.state = 'published'"""
    )
    for note_id, owner, label, stamp, version, raw_issuers in rows:
        try:
            keys = json.loads(raw_issuers)
        except (ValueError, TypeError) as error:
            _LOG.warning(
                "Library: withholding a note with unreadable issuers (%s)", type(error).__name__
            )
            continue
        if (
            not isinstance(keys, list)
            or not keys
            or not all(isinstance(key, str) and key.strip() for key in keys)
        ):
            _LOG.warning("Library: withholding a published note with invalid issuer identities")
            continue
        issuers = tuple(keys)
        if not _may_read_edition(host, label, issuers, owner, actor):
            continue
        connector = evaluate_note_connector_rights(
            host, note_id, actor_id=actor, authority=partial(read_authority, outside=outside)
        )
        if not (connector.display and connector.retention):
            continue
        if (operation := notes.publication_operation(iq, note_id)) is not None:
            note = notes._note(iq, note_id)
            if note is None or not notes.publication_listed(
                (iq, host), note, issuers, reader, operation
            ):
                continue
        receipt = host.execute(
            "SELECT published_at FROM note_publications WHERE note_id = ?", (note_id,)
        ).fetchone()
        yield _PublishedEdition(
            "Published Research Note",
            issuers,
            owner,
            receipt[0] if receipt is not None else stamp,
            version,
            f"/research-notes?note={note_id}",
        )


def _desk_editions(
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    actor: int | None,
    folders: Mapping[str, str],
) -> Iterator[_PublishedEdition]:
    rows = iq.execute(
        """SELECT t.key, i.author_id, i.committed_at, i.rev, i.run_id, i.label, i.id
           FROM inputs i JOIN topics t ON t.id = i.topic_id
           WHERE i.kind = 'recommendation' AND i.state = 'published' AND t.kind = 'issuer'"""
    )
    for topic, author, stamp, version, folder, label, input_id in rows:
        if folders.get(folder) == topic:
            issuer = topic.removeprefix("id:")
            if _may_read_edition(host, label, (topic,), author, actor):
                yield _PublishedEdition(
                    "Desk View",
                    (issuer,),
                    author,
                    stamp,
                    version,
                    f"/report/{quote(folder, safe='')}?deskView={input_id}#overview",
                )


def _iq_editions(
    ctx: LibraryContext, host: sqlite3.Connection, folders: Mapping[str, str], shared_root: Path
) -> list[_PublishedEdition]:
    path = ctx.iq_db_path
    if path is None:
        return []
    if path.resolve().is_relative_to(shared_root.resolve()):
        raise StoreError("IQ publication store is inside the shared root")
    outside = tuple(
        root
        for root in (ctx.accounts_dir, path.parent, shared_root, ctx.host_private_dir)
        if root is not None
    )
    with install.connect(path, mode="ro", preserve_wal=True) as iq, iq:
        iq.execute("BEGIN")
        check = _note_source_check(ctx, iq, host, shared_root, outside)
        return [
            *_note_editions(iq, host, ctx.viewer_user_id, outside=outside, source_check=check),
            *_desk_editions(iq, host, ctx.viewer_user_id, folders),
        ]


def _note_source_check(
    ctx: LibraryContext,
    iq: sqlite3.Connection,
    host: sqlite3.Connection,
    shared_root: Path,
    outside: tuple[Path, ...],
) -> notes.SourceCheck:
    actor = ctx.viewer_user_id
    comparison = (
        cache(partial(ctx.note_comparison_access, actor))
        if actor is not None and ctx.note_comparison_access is not None
        else None
    )
    policy = note_assembly.AccessPolicy(comparison_access=comparison)
    rights = edition_rights.RightsContext(
        iq,
        host,
        admission.publication_evidence(Layout(shared_root), ctx.shared_catalog_dir, outside),
        partial(edition_rights.attachments_authorized, iq, host, policy=policy),
    )
    return partial(edition_rights.listed_source_display, rights, actor)


def _author_names(folder: Path | None) -> dict[int, str]:
    if folder is None:
        return {}
    try:
        with closing(store.open_db(folder, create=False)) as db:
            return {
                account.id: store.effective_analyst_name(account) or account.display_name
                for account in store.list_accounts(db)
            }
    except (store.StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Library: publication authors unavailable (%s)", type(error).__name__)
        return {}


def _published_items(
    layout: Layout, ctx: LibraryContext, records: Mapping[str, Any]
) -> dict[str, list[dict[str, object]]]:
    if ctx.host_private_dir is None:
        return {}
    names = _author_names(ctx.accounts_dir)
    folders: dict[str, str] = {}
    issuer_names: dict[str, str] = {}
    for record in records.values():
        if (folder := record.get("folder")) and (issuer := record.get("issuerKey")):
            folders[folder] = issuer
            if name := record.get("issuerName") or record.get("issuer"):
                issuer_names[issuer.removeprefix("id:")] = name
    try:
        with (
            closing(
                entitlements.open_host_private(
                    ctx.host_private_dir, shared_root=layout.root, read_only=True
                )
            ) as db,
            db,
        ):
            db.execute("BEGIN")
            # Deal access applies equally to Administrators and other signed-in readers.
            editions = [
                *_iq_editions(ctx, db, folders, layout.root),
                *_snapshot_editions(db, ctx.viewer_user_id, folders),
            ]
            items = [_shelf_item(db, edition, names, issuer_names) for edition in editions]
    except (StoreError, store.StoreError, sqlite3.DatabaseError, OSError) as error:
        _LOG.warning("Library: published shelf unavailable (%s)", type(error).__name__)
        return {}
    items.sort(key=lambda item: str(item["publishedAt"]), reverse=True)
    return {"publishedItems": items}


def _shelf_item(
    db: sqlite3.Connection,
    edition: _PublishedEdition,
    names: Mapping[int, str],
    issuers: Mapping[str, str],
) -> dict[str, object]:
    issuer_ids = (issuer.removeprefix("id:") for issuer in edition.issuers)
    owners = [entitlements.get_coverage_owner(db, issuer_id) for issuer_id in issuer_ids]
    return {
        "kind": edition.kind,
        "issuer": " · ".join(issuers.get(key.removeprefix("id:"), key) for key in edition.issuers),
        "author": names.get(edition.author_id, "Author not recorded"),
        "coverageOwner": all(
            owner is not None and owner.owner_user_id == edition.author_id for owner in owners
        ),
        "publishedAt": edition.published_at,
        "edition": f"Edition {edition.version}",
        "href": edition.href,
    }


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
            if ctx.host_private_dir is None:
                return http_base.Reply(200, None)
            visible = {"catalogue": {"real": []}, "workspace": {"runs": {}}}
        else:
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
    reply_body: dict[str, Any] = {
        "catalogue": {"real": [_listed_entry(run) for run in visible["catalogue"].get("real", [])]},
        "workspace": {"runs": cards},
        "preview": visible.get("preview"),
        "rv": rv,
        **extended,
        **_published_items(layout, ctx, records),
    }
    if AUTHORITY_ENV in os.environ:
        reply_body["saveAuthority"] = True
    return http_base.Reply(200, reply_body, {"Cache-Control": "no-store"})
