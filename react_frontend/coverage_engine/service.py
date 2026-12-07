"""Authorize and serve Coverage reads from retained caller snapshots."""

import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
from itertools import product
from threading import Lock
from typing import Any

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
type Trace = tuple[str, Row, Row, Row]
type SnapshotBuild = tuple[SnapshotKey, Callable[[], Mapping[str, Any]]]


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
    if isinstance(value, Mapping):
        return {k: _detach(v) for k, v in value.items()}
    if type(value) in (list, tuple):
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
    _last_stamp: datetime | None = field(default=None, init=False)
    _lock: Lock = field(default_factory=Lock, init=False)

    def _live(self, revision: str) -> SnapshotEntry | None:
        try:
            return self.ring.get(revision)
        except SnapshotExpired:
            return None

    def _prune(self) -> None:
        revisions = {r for r, _ in self._traces} | set(self._latest_by_principal.values())
        live = {r: e.created_at for r in revisions if (e := self._live(r)) is not None}
        for generation in list(self._traces):
            if live.get(generation[0]) != generation[1]:
                del self._traces[generation]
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
                entry = self.ring.get_or_build(key, build, created_at=now.isoformat())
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
        live = self._live(entry.revision)
        if live is None or live.created_at != entry.created_at:
            raise self._expired(entry.payload["_coveragePrincipal"], entry.revision)

    def _envelope(self, entry: SnapshotEntry, data: Any) -> Envelope:
        check_deadline()
        header = {"schemaVersion": 2, "snapshotRevision": entry.revision, "warnings": []}
        result = dict(header, generatedAt=self.clock().isoformat(), data=project.json_safe(data))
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
        bound = (owner, _detach(context[0]), _detach(context[1]), _detach(record))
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
        data.update(project.metadata(payload, principal, self.authorizer))
        data["unavailableFields"] = project.unavailable_fields(rows)
        store, account = self.watchlist_store, principal.account
        data["watchlists"] = (
            store.list_for(account) if store and account and principal.mode != "preview" else []
        )
        return self._envelope(entry, data)

    def query(self, principal: Principal, payload: Row) -> Envelope:
        context = self._authorize(principal, payload)
        scope, ref = context
        instruments = project.instrument_mode(payload)
        normalized = qe.validate_query_spec(payload)
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        owner = entry.payload["_coveragePrincipal"]
        watchlist = self._watchlist(principal, scope) if scope["kind"] == "watchlist" else None
        cache_input = (entry.created_at, watchlist and watchlist["revision"], normalized)
        key = json.dumps(cache_input, sort_keys=True, default=lambda v: {"decimal": str(v)})
        if (cached := self.ring.get_response(entry.revision, owner, "query", key)) is not None:
            return self._envelope(entry, cached)
        rows = tuple(self._rows(principal, entry, scope, watchlist=watchlist))
        projected = tuple(_checked(project.project_rows(rows, ref, instruments)))
        project.require_supplied(self._query_fields(normalized), projected)
        result = qe.evaluate_query(_checked(projected), normalized, unpaged=True)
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
        data["unavailableFields"] = project.unavailable_fields(projected)
        data.update(
            project.monitor_context(entry, scope, (rows, result.rows), normalized, register)
        )
        data.update(excludedCounts=result.excluded_counts, cohortTraceId=trace_id)
        # Issuer rows read the representative tranche (coverage_market._senior); say so.
        data["instrumentBasis"] = None if instruments else "representative_tranche"
        data["cohortQualifyingCount"] = result.cohort_qualifying_count
        data["cohortExcluded"] = result.cohort_excluded
        self.ring.put_response(entry.revision, owner, "query", key, data)
        return self._envelope(entry, data)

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
        page = qe.get_trace_page({trace_id: record}, trace_id, offset=offset, limit=limit)
        data = {key: value for key, value in vars(page).items() if value is not None}
        data["traceId"], data["totalOperands"] = data.pop("trace_id"), data.pop("total_operands")
        return self._envelope(entry, data)

    def series(self, principal: Principal, payload: Row) -> Envelope:
        context = self._authorize(principal, payload)
        entities, metrics, periods = (
            project.strings(payload.get(k, ()), k) for k in ("entities", "metrics", "periods")
        )
        if len(entities) > 20 or len(metrics) > 6:
            raise qe.QueryError("series: at most 20 entities and 6 metrics")
        for metric in metrics:
            project.require_supplied([project.metric_spec(metric).id])
        entry = self._resolve_entry(principal, payload.get("snapshotRevision"))
        rows = {row["key"]: row for row in self._rows(principal, entry, context[0])}
        selected = ((k, m) for k, m in product(entities, metrics) if k in rows)
        points = {(k, m): project.series_points(rows[k], m) for k, m in selected}
        carried = {period for line in points.values() for period in line}
        if "periods" not in payload:
            observed = dict.fromkeys(period for line in points.values() for period in line)
            known = [period for period in entry.payload.get("periods", ()) if period in observed]
            periods = project.default_periods([*known, *observed])
        else:
            periods = list(dict.fromkeys(project.series_period(p, carried) for p in periods))
        if len(periods) > 40:
            raise qe.QueryError("series: at most 40 periods")
        if not isinstance(anchor := payload.get("anchorPeriod"), (str, type(None))):
            raise qe.QueryError("invalid_period")
        if anchor:  # empty means absent, as `periodKey` does
            payload = dict(payload, anchorPeriod=project.series_period(anchor, carried))
        data = project.transform(points, periods, payload, partial(self._register, entry, context))
        return self._envelope(entry, data)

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
        if metric := spec.get("cohortMetric"):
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
