"""Authorize and serve Coverage reads from retained caller snapshots."""

import json
from collections import Counter, OrderedDict
from collections.abc import Callable, Hashable, Iterable, Mapping
from contextlib import suppress
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from hashlib import sha256
from itertools import product
from threading import Lock
from typing import Any, cast

from deploy_workflow import coverage_vocabulary as vocab
from deploy_workflow.accounts.watchlists import Missing, WatchlistStore
from deploy_workflow.http_base import check_deadline

from . import csv_export
from . import query_engine as qe
from . import service_projections as project
from .authz import AuthzDenied, CoverageAuthorizer, Principal
from .query_engine import Row
from .snapshot_store import SnapshotEntry, SnapshotExpired, SnapshotKey, SnapshotRing

type Envelope = dict[str, Any]
type Context = tuple[Row, Row]
type Trace = tuple[str, Row, Row, Row | bytes]
type SnapshotBuild = tuple[SnapshotKey, Callable[[], Mapping[str, Any]]]
type _EncFn = Callable[[Any, int], bytes | None]
_MONITOR_CACHE_LIMIT = 128


def _json_key_default(value: object) -> object:
    return {"decimal": str(value)} if isinstance(value, Decimal) else str(value)


def _clone_monitor(value: Any) -> Any:
    kind = type(value)
    if kind in (str, int, float, bool, Decimal, date, datetime, type(None)):
        return value
    if kind is dict:
        return {k: _clone_monitor(v) for k, v in value.items()}
    if kind is Counter:
        return Counter({k: _clone_monitor(v) for k, v in value.items()})
    if kind is list:
        return [_clone_monitor(v) for v in value]
    if kind is tuple:
        return tuple(_clone_monitor(v) for v in value)
    return deepcopy(value)


@dataclass(frozen=True)
class _ScopedRows:
    source: tuple[Row, ...]
    projected: tuple[Row, ...]
    unavailable: tuple[tuple[str, str], ...]
    duplicate_keys: frozenset[tuple[str, str]] = frozenset()
    duplicate_issuers: bool = False


def _checked[T](items: Iterable[T]) -> Iterable[T]:
    check_deadline()
    for item in items:
        check_deadline()
        yield item
        check_deadline()


def _principal_key(principal: Principal) -> str:
    mode, account = principal.mode, principal.account
    return f"{mode}:{account.id}:{account.profile_type}" if account is not None else f"{mode}:anon"


def _detach(value: Any) -> Any:
    kind = type(value)
    if kind in (str, int, bool, Decimal, type(None)):
        return value
    if kind is dict or isinstance(value, Mapping):
        return {k: _detach(v) for k, v in value.items()}
    if kind in (list, tuple):
        return tuple(_detach(v) for v in value)
    return value


def _resident(owner: str, record: Row) -> Trace:
    scope, ref = record.get("scope"), record.get("recommendationReference")
    if record.keys().isdisjoint(("scope", "recommendationReference")) and not record.get("private"):
        return owner, {"kind": "all"}, {"kind": "none"}, _detach(record)
    if isinstance(scope, Mapping) and isinstance(ref, Mapping):
        return owner, _detach(scope), _detach(ref), _detach(record)
    raise AuthzDenied(403, "Trace authorization context required.")


@dataclass(frozen=True, kw_only=True)
class CoverageService:
    ring: SnapshotRing
    authorizer: CoverageAuthorizer
    key_builder: Callable[[Principal], SnapshotKey | SnapshotBuild]
    universe_builder: Callable[[Principal], Mapping[str, Any]] | None = None
    watchlist_store: WatchlistStore | None = None
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    _latest_by_principal: dict[str, str] = field(default_factory=dict, init=False)
    _traces: dict[tuple[str, str], dict[str, Trace]] = field(default_factory=dict, init=False)
    # Scope projections and the sector index share a cap independent of encoded rows.
    _row_json: dict[tuple[str, str], dict[Any, Any]] = field(default_factory=dict, init=False)
    _row_bytes: dict[tuple[str, str], dict[Any, bytes]] = field(default_factory=dict, init=False)
    _monitor_cache: dict[tuple[str, str], OrderedDict[tuple[Any, ...], Row]] = field(
        default_factory=dict, init=False
    )
    _last_stamp: datetime | None = field(default=None, init=False)
    _lock: Lock = field(default_factory=Lock, init=False)

    def _live(self, revision: str) -> SnapshotEntry | None:
        try:
            return self.ring.get(revision, copy=False)
        except SnapshotExpired:
            return None

    def _prune(self) -> None:
        gens = (
            set(self._traces)
            | set(self._row_json)
            | set(self._row_bytes)
            | set(self._monitor_cache)
        )
        revs = {r for r, _ in gens}.union(self._latest_by_principal.values())
        live = {r: e.created_at for r in revs if (e := self._live(r)) is not None}
        for generation in gens:
            if live.get(generation[0]) != generation[1]:
                self._traces.pop(generation, None)
                self._row_json.pop(generation, None)
                self._row_bytes.pop(generation, None)
                self._monitor_cache.pop(generation, None)
        for owner, rev in list(self._latest_by_principal.items()):
            if rev not in live:
                del self._latest_by_principal[owner]

    def _expired(self, owner: str, revision: str) -> SnapshotExpired:
        with self._lock:
            self._prune()
            return SnapshotExpired(self._latest_by_principal.get(owner, ""), revision)

    def _prepare_snapshot(self, principal: Principal) -> SnapshotBuild:
        prepared = self.key_builder(principal)
        if isinstance(prepared, tuple):
            return prepared
        if self.universe_builder is None:
            raise TypeError("A snapshot key must supply a universe builder.")
        return prepared, partial(self.universe_builder, principal)

    def _resolve_entry(self, principal: Principal, revision: str | None) -> SnapshotEntry:
        owner = _principal_key(principal)
        if revision is not None:
            if not isinstance(revision, str) or not revision:
                raise qe.QueryError("invalid snapshotRevision")
            if (entry := self._live(revision)) and entry.payload.get("_coveragePrincipal") == owner:
                return entry
            raise self._expired(owner, revision)
        key, build_universe = self._prepare_snapshot(principal)
        key = replace(key, caller_watchlist_revision=f"{owner}:{key.caller_watchlist_revision}")
        resident: dict[str, Trace] = {}

        def build() -> Row:
            check_deadline()
            payload = dict(build_universe(), _coveragePrincipal=owner)
            traces = payload.pop("traces", None) or {}
            resident.update((tid, _resident(owner, rec)) for tid, rec in traces.items())
            return payload

        try:
            with self._lock:
                now, previous = self.clock(), self._last_stamp
                now = max(now, previous + timedelta(microseconds=1)) if previous else now
                entry = self.ring.get_or_build(
                    key, build, created_at=now.isoformat(), copy=False, adopt=True
                )
                generation = entry.revision, entry.created_at
                if generation not in self._traces:
                    object.__setattr__(self, "_last_stamp", now)
                    self._traces[generation] = resident
                    self._prune()
                self._latest_by_principal[owner] = entry.revision
        except SnapshotExpired as error:
            raise self._expired(owner, error.requested_revision) from None
        # Publish the completed snapshot with its traces before refusing a late caller.
        check_deadline()
        return entry

    def _check_live(self, entry: SnapshotEntry) -> None:
        check_deadline()
        if not self.ring.is_live(entry.revision, entry.created_at):
            raise self._expired(entry.payload["_coveragePrincipal"], entry.revision)

    def _envelope(self, entry: SnapshotEntry, data: Any, *, safe: bool = False) -> Envelope:
        check_deadline()
        header = {"schemaVersion": 2, "snapshotRevision": entry.revision, "warnings": []}
        body = data if safe else project.json_safe(data)
        result = dict(header, generatedAt=self.clock().isoformat(), data=body)
        self._check_live(entry)
        return result

    def _authorize(self, principal: Principal, payload: Row) -> Context:
        if isinstance(payload, Mapping):
            scope, ref = payload.get("scope"), payload.get("recommendationReference")
            scope = {"kind": "all"} if scope is None else scope
            ref = {"kind": "none"} if ref is None else ref
            self.authorizer.authorize_query_request(principal, scope, ref)
            return dict(scope), dict(ref)
        raise qe.QueryError("invalid request payload")

    def _watchlist(self, principal: Principal, scope: Row) -> Row:
        if self.watchlist_store is not None and principal.account is not None:
            with suppress(Missing):
                return self.watchlist_store.get(principal.account, scope["watchlistId"])
        raise AuthzDenied(404, "Watchlist not found.")

    def watchlist_issuers(self, principal: Principal, watchlist: Row) -> tuple[str, ...]:
        """Resolve an authorized watchlist against the caller's Coverage universe."""
        entry = self._resolve_entry(principal, None)
        rows = project.watchlist_rows(entry.payload.get("universe", ()), watchlist)
        return tuple(dict.fromkeys(str(row.get("name") or row["key"]) for row in rows))

    def _rows(
        self, p: Principal, entry: SnapshotEntry, scope: Row, watchlist: Row | None = None
    ) -> Iterable[Row]:
        rows: Iterable[Row] = _checked(entry.payload.get("universe", ()))
        kind = scope["kind"]
        if kind == "sector":
            project.sector_matches({}, scope)
            return (row for row in rows if project.sector_matches(row, scope))
        if kind == "watchlist":
            return project.watchlist_rows(rows, watchlist or self._watchlist(p, scope))
        return project.portfolio_rows(rows, entry, scope) if kind == "portfolio" else rows

    def _register(self, entry: SnapshotEntry, context: Context, record: Row) -> str:
        check_deadline()
        auth = json.dumps(context, sort_keys=True, default=str)
        generation = entry.revision, entry.created_at
        owner = entry.payload["_coveragePrincipal"]
        trace_id = sha256(repr((generation, owner, auth, record)).encode()).hexdigest()
        with self._lock:
            traces = self._traces.get(generation)
            if traces is None or trace_id in traces:
                return trace_id
        # Retain generated operands in their output representation for this generation.
        encoded = json.dumps(project.json_safe(record), separators=(",", ":")).encode()
        bound = (owner, _detach(context[0]), _detach(context[1]), encoded)
        with self._lock:
            self._traces.get(generation, {}).setdefault(trace_id, bound)
        return trace_id

    def meta(self, principal: Principal, *, requested_revision: str | None = None) -> Envelope:
        self._authorize(principal, {})
        entry = self._resolve_entry(principal, requested_revision)
        payload = entry.payload
        rows = payload.get("universe", ())
        data = qe.build_meta(rows, rv_loaded=payload.get("rvLoaded", False))
        instruments = project.project_rows(_checked(rows), {"kind": "none"}, instruments=True)
        data["instrumentCurrencies"] = qe._strings(
            row.get("currency") for row in _checked(instruments)
        )
        data.update(signalState=payload.get("signalState"), periods=payload.get("periods", []))
        data["creditBands"] = payload.get("creditBands")
        data.update(project.metadata(payload, principal, self.authorizer))
        data["unavailableFields"] = project.unavailable_fields(rows)
        store, account = self.watchlist_store, principal.account
        data["watchlists"] = (
            store.list_for(account) if store and account and principal.mode != "preview" else []
        )
        return self._envelope(entry, data)

    def _sector_index(self, entry: SnapshotEntry) -> frozenset[str]:
        gen = entry.revision, entry.created_at
        key = ("sector-index",)
        with self._lock:
            if (cached := self._row_json.get(gen, {}).get(key)) is not None:
                return cast(frozenset[str], cached)
        sectors = frozenset(
            value
            for row in _checked(entry.payload.get("universe", ()))
            for value in project.row_sectors(row)
            if isinstance(value, str)
        )
        with self._lock:
            if self.ring.is_live(*gen) and len(cache := self._row_json.setdefault(gen, {})) < 4096:
                cache[key] = sectors
        return sectors

    def _projection_scope(self, entry: SnapshotEntry, scope: Row) -> Row:
        kind = scope["kind"]
        if kind == "sector":
            values = project.sector_values(scope)
            return {"kind": kind, "values": sorted(self._sector_index(entry).intersection(values))}
        if kind == "portfolio":
            result = {"kind": kind, "portfolioScope": scope["portfolioScope"], "key": scope["key"]}
            if scope["portfolioScope"] == "run":
                result["runFolder"] = scope["runFolder"]
            return result
        return {"kind": "all"} if kind == "all" else scope

    def _scope_rows(
        self, principal: Principal, entry: SnapshotEntry, ctx: Context, wl: Row | None, inst: bool
    ) -> _ScopedRows:
        if wl is not None:
            rows = tuple(project.watchlist_rows(_checked(entry.payload.get("universe", ())), wl))
            return self._project_scope(rows, ctx[1], inst)
        key = ("p", json.dumps(ctx[0], sort_keys=True), json.dumps(ctx[1], sort_keys=True), inst)
        gen = entry.revision, entry.created_at
        with self._lock:
            if (hit := self._row_json.get(gen, {}).get(key)) is not None:
                return cast(_ScopedRows, hit)
        scoped = self._project_scope(tuple(self._rows(principal, entry, ctx[0])), ctx[1], inst)
        with self._lock:
            if self.ring.is_live(*gen) and len(c := self._row_json.setdefault(gen, {})) < 4096:
                c[key] = scoped
        return scoped

    @staticmethod
    def _project_scope(rows: tuple[Row, ...], ref: Row, instruments: bool) -> _ScopedRows:
        projected = tuple(_checked(project.project_rows(rows, ref, instruments)))
        unavailable = tuple((f["id"], f["reason"]) for f in project.unavailable_fields(projected))
        keys = ((str(r.get("issuerKey") or ""), r.get("key")) for r in projected)
        counts = Counter((owner, key) for owner, key in keys if isinstance(key, str))
        duplicate_keys = frozenset(k for k, n in counts.items() if n > 1)
        issuer_keys = {str(r.get("issuerKey") or r.get("key") or "") for r in projected}
        duplicate_issuers = not instruments and len(issuer_keys) < len(projected)
        return _ScopedRows(rows, projected, unavailable, duplicate_keys, duplicate_issuers)

    @staticmethod
    def _monitor_key(
        owner: str,
        watchlist: Row | None,
        context: Context,
        normalized: Row,
        flags: tuple[bool, bool],
    ) -> tuple[Any, ...]:
        instruments, include_sort = flags
        watchlist_revision = watchlist["revision"] if watchlist is not None else None
        projection_scope_key = json.dumps(context[0], sort_keys=True, default=_json_key_default)
        recommendation_ref_key = json.dumps(context[1], sort_keys=True, default=_json_key_default)
        sort_key = (
            json.dumps(normalized.get("sort") or [], sort_keys=True, default=_json_key_default)
            if include_sort
            else None
        )
        cohort_spec = {
            "filter": normalized.get("filter"),
            "search": normalized.get("search") or "",
            "periodKey": normalized.get("periodKey") or None,
            "includeUnverified": normalized.get("includeUnverified") is True,
        }
        cohort_spec_key = json.dumps(cohort_spec, sort_keys=True, default=_json_key_default)
        return (
            owner,
            watchlist_revision,
            projection_scope_key,
            recommendation_ref_key,
            instruments,
            sort_key,
            cohort_spec_key,
        )

    def _get_or_build_monitor(
        self,
        entry: SnapshotEntry,
        context: Context,
        key: tuple[Any, ...],
        build: Callable[[project.Register], Row],
    ) -> Row:
        generation = entry.revision, entry.created_at
        owner = entry.payload["_coveragePrincipal"]
        cached: Row | None = None
        with self._lock:
            if (
                generation in self._traces
                and (gen_cache := self._monitor_cache.get(generation)) is not None
                and (hit := gen_cache.get(key)) is not None
            ):
                if not self.ring.is_live(*generation):
                    self._prune()
                    raise SnapshotExpired(self._latest_by_principal.get(owner, ""), entry.revision)
                gen_cache.move_to_end(key)
                cached = hit
        if cached is not None:
            return cast(Row, _clone_monitor(cached))
        register = partial(self._register, entry, context)
        built = build(register)
        stored = cast(Row, _clone_monitor(built))
        with self._lock:
            if self.ring.is_live(*generation) and generation in self._traces:
                gen_cache = self._monitor_cache.setdefault(generation, OrderedDict())
                gen_cache[key] = stored
                gen_cache.move_to_end(key)
                while len(gen_cache) > _MONITOR_CACHE_LIMIT:
                    gen_cache.popitem(last=False)
        return cast(Row, _clone_monitor(built))

    def _query_impl(
        self, principal: Principal, payload: Row
    ) -> tuple[SnapshotEntry, str, str, Row | bytes]:
        scope = (context := self._authorize(principal, payload))[0]
        instruments = project.instrument_mode(payload)
        normalized = qe.validate_query_spec(payload)
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        owner = entry.payload["_coveragePrincipal"]
        watchlist = self._watchlist(principal, scope) if scope["kind"] == "watchlist" else None
        cache_input = (entry.created_at, watchlist and watchlist["revision"], normalized)
        key = json.dumps(cache_input, sort_keys=True, default=lambda v: {"decimal": str(v)})
        if (cached := self.ring.get_response(entry.revision, owner, "query", key)) is not None:
            return entry, owner, key, cached
        context = self._projection_scope(entry, scope), context[1]
        scoped = self._scope_rows(principal, entry, context, watchlist, instruments)
        project.require_supplied(self._query_fields(normalized), scoped.projected)
        result = qe.evaluate_query(scoped.projected, normalized, unpaged=True)
        check_deadline()
        page = normalized.get("page", {})
        offset, limit = page.get("offset", 0), page.get("limit", qe.DEFAULT_PAGE_LIMIT)
        tid = result.cohort_trace_id
        trace_id = self._register(entry, context, result.traces[tid]) if tid else None
        stats = dict(vars(result.cohort_stats)) if result.cohort_stats else {}
        stats.pop("operands", None)
        register = partial(self._register, entry, context)
        page_rows = result.rows[offset : offset + limit]
        deltas = entry.payload.get("marketHistory", {}).get("deltas", {})
        if not instruments and deltas:
            page_rows = tuple(project.stored_mover(row, deltas, register) for row in page_rows)
        data = {"rows": page_rows, "totalCount": result.total_count}
        data["cohortStats"] = stats or None
        data["unavailableFields"] = [
            {"id": field, "reason": reason} for field, reason in scoped.unavailable
        ]
        include_sort = instruments or bool(scoped.duplicate_keys) or scoped.duplicate_issuers
        monitor_key = self._monitor_key(
            owner, watchlist, context, normalized, (instruments, include_sort)
        )
        build_monitor = partial(
            project.monitor_context, entry, scope, (scoped.source, result.rows), normalized
        )
        data.update(self._get_or_build_monitor(entry, context, monitor_key, build_monitor))
        if scope["kind"] == "all":
            result.excluded_counts["marketOnly"] = entry.payload.get("marketOnlyCount", 0)
        data.update(excludedCounts=result.excluded_counts, cohortTraceId=trace_id)
        # Issuer rows read the representative tranche (coverage_market._senior); say so.
        data["instrumentBasis"] = None if instruments else "representative_tranche"
        data["cohortQualifyingCount"] = result.cohort_qualifying_count
        data["cohortExcluded"] = result.cohort_excluded
        data["creditBands"] = entry.payload.get("creditBands")
        return entry, owner, key, data

    def query(self, principal: Principal, payload: Row) -> Envelope:
        entry, owner, key, data = self._query_impl(principal, payload)
        if isinstance(data, bytes):
            return self._envelope(entry, json.loads(data), safe=True)
        safe_data = project.json_safe(data)
        encoded = json.dumps(safe_data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.ring.put_response(entry.revision, owner, "query", key, encoded)
        return self._envelope(entry, safe_data, safe=True)

    def _encode_query(
        self, entry: SnapshotEntry, payload: Row, data: Row, encode_fn: _EncFn, limit: int
    ) -> bytes | None:
        if (payload.get("scope") or {}).get("kind") == "watchlist" or not isinstance(
            encode_fn, Hashable
        ):
            return encode_fn(data, limit)
        inst, jd = project.instrument_mode(payload), partial(json.dumps, sort_keys=True)
        sc = jd(self._projection_scope(entry, dict(payload.get("scope") or {"kind": "all"})))
        rf = jd(dict(payload.get("recommendationReference") or {"kind": "none"}))
        gen = (entry.revision, entry.created_at)
        with self._lock:
            scoped = self._row_json.get(gen, {}).get(("p", sc, rf, inst))
            cache = self._row_bytes.get(gen, {}).copy() if scoped is not None else None
        if scoped is None or cache is None:
            return encode_fn(data, limit)
        shell = encode_fn({k: v for k, v in data.items() if k != "rows"}, limit)
        if shell is None or (rem := limit - len(shell) - 12) < 0:
            return None
        ctx, dups, parts, pending = (encode_fn, inst, sc, rf), scoped.duplicate_keys, [], []
        for idx, row in enumerate(data["rows"]):
            ikey, rid = str(row.get("issuerKey") or ""), row.get("key")
            rk = ("r", ctx, ikey, rid) if isinstance(rid, str) and (ikey, rid) not in dups else None
            need = rem - (2 if idx else 0)
            if (rb := cache.get(rk) if rk is not None else None) is None:
                if (rb := encode_fn(row, need)) is None:
                    return None
                if rk is not None:
                    pending.append((rk, rb))
            elif len(rb) > need:
                return None
            parts.append(rb)
            rem -= len(rb) + (2 if idx else 0)
        if pending:
            with self._lock:
                if self.ring.is_live(*gen):
                    c = self._row_bytes.setdefault(gen, {})
                    c.update(pending[: max(0, 4096 - len(c))])
        return shell[:-1] + b', "rows": [' + b", ".join(parts) + b"]}"

    def _fit_query_page(
        self, entry: SnapshotEntry, payload: Row, data: Row, encode_fn: _EncFn, limit: int
    ) -> bytes | None:
        rows = data["rows"]
        while len(rows) > 1:
            check_deadline()
            rows = rows[: len(rows) // 2]
            encoded = self._encode_query(entry, payload, dict(data, rows=rows), encode_fn, limit)
            if encoded is not None:
                return encoded
        return None

    def query_json(
        self, principal: Principal, payload: Row, encode_fn: _EncFn, max_bytes: int = 4_194_304
    ) -> bytes | None:
        entry, owner, key, data = self._query_impl(principal, payload)
        hdr = {"schemaVersion": 2, "snapshotRevision": entry.revision, "warnings": []}
        prefix = json.dumps(hdr | {"generatedAt": self.clock().isoformat()}).encode("utf-8")[:-1]
        if (data_limit := max_bytes - len(prefix) - 11) < 2:
            return None
        encoded = (
            data
            if isinstance(data, bytes)
            else self._encode_query(entry, payload, data, encode_fn, data_limit)
        )
        if encoded is not None and len(encoded) <= data_limit:
            if not isinstance(data, bytes):
                self.ring.put_response(entry.revision, owner, "query", key, encoded)
        else:
            full = json.loads(data) if isinstance(data, bytes) else data
            encoded = self._fit_query_page(entry, payload, full, encode_fn, data_limit)
            if encoded is None:
                return None
        self._check_live(entry)
        return prefix + b', "data": ' + encoded + b"}"

    def issuer(
        self,
        principal: Principal,
        issuer_key: str,
        *,
        scope: Row | None = None,
        rec_ref: Row | None = None,
        requested_revision: str | None = None,
    ) -> Envelope | None:
        options = {"scope": scope, "recommendationReference": rec_ref}
        scope, ref = self._authorize(principal, options)
        entry = self._resolve_entry(principal, requested_revision)
        rows = self._rows(principal, entry, scope)
        if (row := next((r for r in rows if r.get("key") == issuer_key), None)) is not None:
            return self._envelope(entry, project.recommended(row, ref))
        self._check_live(entry)
        return None

    def trace(
        self,
        principal: Principal,
        trace_id: str,
        *,
        requested_revision: str,
        offset: int = 0,
        limit: int = 50,
    ) -> Envelope | None:
        self._authorize(principal, {})
        entry = self._resolve_entry(principal, requested_revision or "")
        with self._lock:
            bound = self._traces.get((entry.revision, entry.created_at), {}).get(trace_id)
        if bound is None:
            self._check_live(entry)
            return None
        owner, scope, ref, record = bound
        if owner != _principal_key(principal):
            raise AuthzDenied(403, "Trace owner mismatch.")
        self.authorizer.authorize_query_request(principal, scope, ref)
        if isinstance(record, bytes):
            record = json.loads(record)
        page = qe.get_trace_page({trace_id: record}, trace_id, offset=offset, limit=limit)
        data = {key: value for key, value in vars(page).items() if value is not None}
        data["traceId"], data["totalOperands"] = data.pop("trace_id"), data.pop("total_operands")
        return self._envelope(entry, data)

    def series(self, principal: Principal, payload: Row, *, presentation: bool = False) -> Envelope:
        context = self._authorize(principal, payload)
        entities, metrics, periods = (
            project.strings(payload.get(k, ()), k) for k in ("entities", "metrics", "periods")
        )
        if len(entities) > 20 or len(metrics) > 6:
            raise qe.QueryError("series: at most 20 entities and 6 metrics")
        if len(periods) > 40:
            raise qe.QueryError("series: at most 40 periods")
        for metric in metrics:
            project.require_series_metric(metric)
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        scope = context[0]
        watchlist = self._watchlist(principal, scope) if scope["kind"] == "watchlist" else None
        rows = {row["key"]: row for row in self._rows(principal, entry, scope, watchlist)}
        if payload.get("includeForecast") is not True:
            project.require_statement_series(metrics, rows)
        selected = ((k, m) for k, m in product(entities, metrics) if k in rows)
        points = {(k, m): project.series_cells(rows[k], m) for k, m in selected}
        carried = {period for line in points.values() for period in line}
        if "periods" not in payload:
            observed = dict.fromkeys(
                period
                for row in _checked(rows.values())
                for metric in metrics
                for period in project.series_cells(row, metric)
            )
            known = [period for period in entry.payload.get("periods", ()) if period in observed]
            periods = project.default_periods([*known, *observed])
        else:
            periods = list(dict.fromkeys(project.series_period(p, carried) for p in periods))
        if payload.get("includeForecast") is not True:
            periods = [p for p in periods if not (p.startswith("FY:") and p.endswith("E"))]
        if kind := payload.get("periodKind"):
            periods = [p for p in periods if p.startswith(f"{kind}:")][-40:]
        if len(periods) > 40:
            raise qe.QueryError("series: at most 40 periods")
        if not isinstance(anchor := payload.get("anchorPeriod"), (str, type(None))):
            raise qe.QueryError("invalid_period")
        if anchor:  # empty means absent, as `periodKey` does
            payload = dict(payload, anchorPeriod=project.series_period(anchor, carried))
        register = partial(self._register, entry, context)
        trace = partial(
            project.register_series_trace, register, entry.payload.get("_trace_meta") or {}
        )
        data = project.transform(points, periods, payload, trace, presentation=presentation)
        warnings = project.series_history(
            data, entry.payload, payload, {k: rows[k] for k in entities if k in rows}, watchlist
        )
        return dict(self._envelope(entry, data), warnings=warnings)

    def compare(self, principal: Principal, payload: Row) -> Envelope:
        scope, ref = self._authorize(principal, payload)
        instruments = project.instrument_mode(payload)
        ids = project.strings(payload.get("ids", ()), "ids")
        if not 1 <= len(ids) <= 6:
            raise qe.QueryError("compare: expected 1 to 6 columns")
        period, benchmark_id = payload.get("periodKey"), payload.get("benchmarkId")
        if any(v is not None and not isinstance(v, str) for v in (benchmark_id, period)):
            raise qe.QueryError("invalid benchmarkId or periodKey")
        period = qe._check_period(period)
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        projected = list(
            project.project_rows(self._rows(principal, entry, scope), ref, instruments)
        )
        wanted = {*ids, benchmark_id}
        counts = Counter(row["key"] for row in projected if row["key"] in wanted)
        if repeated := sorted(key for key, count in counts.items() if count > 1):
            raise qe.QueryError(f"compare: key {repeated[0]} is not unique in this snapshot")
        rows = {row["key"]: row for row in projected}
        benchmark = rows.get(benchmark_id)
        columns = []
        for row in (rows[key] for key in ids if key in rows):
            deltas = project.delta(row, benchmark, period) if benchmark is not None else {}
            used, gap = project.delta_period(row, benchmark or {}, period)
            column = dict(row, isBenchmark=row is benchmark, deltaVsBenchmark=deltas)
            columns.append(column | {"deltaPeriod": used, "deltaGap": gap})
        data = {"columns": columns, "benchmarkId": benchmark and benchmark["key"]}
        return self._envelope(entry, data)

    @staticmethod
    def _query_fields(spec: Row) -> list[str]:
        fields = qe.spec_fields(spec)
        if (metric := spec.get("cohortMetric")) and (
            metric.removeprefix("cp1.ratio.") not in qe._STATEMENT_METRICS
        ):
            fields.append(metric)
        return fields

    @staticmethod
    def _export_columns(payload: Row, *, instruments: bool) -> list[str]:
        """The requested columns the export may carry, as requested.

        Drop malformed ids, unavailable legacy ids, and fields that are not exportable in
        the requested mode. An unknown canonical id is refused by name."""
        columns = []
        for name in project.strings(payload.get("columns", ("issuer.name",)), "columns"):
            if not qe._allowed(name):
                continue
            legacy = name.startswith(vocab.LEGACY)
            if (spec := qe._registered(name)) is None:
                if legacy:
                    continue  # a v1 column with no v2 counterpart is dropped, as before
                raise qe.QueryError("unknown_field", detail=name)
            if legacy and spec.supply != vocab.LIVE:
                continue  # a v1 column live rows do not carry is dropped, as before
            if spec.export and (instruments or "issuers" in spec.modes):
                columns.append(name)
        return columns

    def export_csv(self, principal: Principal, payload: Row) -> tuple[bytes, str]:
        scope, ref = self._authorize(principal, payload)
        instruments = project.instrument_mode(payload)
        columns = self._export_columns(payload, instruments=instruments)
        if not columns:
            raise qe.QueryError("export: at least one permitted column is required")
        spec = qe.validate_query_spec(dict(payload, page={}))
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        rows = tuple(project.project_rows(self._rows(principal, entry, scope), ref, instruments))
        project.require_supplied([*self._query_fields(spec), *columns], rows)
        result = qe.evaluate_query(rows, spec, unpaged=True)
        period = spec.get("periodKey")
        cells = (tuple(project.csv_cell(row, f, period) for f in columns) for row in result.rows)
        numeric = {i for i, f in enumerate(columns) if qe._is_numeric_field(f)}
        data = csv_export.build_csv_bytes(columns, cells, numeric_columns=numeric)
        self._check_live(entry)
        return data, f"coverage-{'instruments' if instruments else 'issuers'}.csv"

    def on_market_history_purged(self, new_revision: int) -> int:
        with self._lock:
            evicted = self.ring.on_market_history_purged(new_revision)
            self._prune()
            return evicted
