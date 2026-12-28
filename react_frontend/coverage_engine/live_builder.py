"""Build Coverage snapshots from admitted, locally published data."""

import json
import logging
import re
import sqlite3
import sys
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager, suppress
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from functools import cache, partial
from hashlib import sha256
from importlib import import_module
from inspect import getsource
from math import isfinite
from pathlib import Path
from threading import Lock
from time import monotonic
from types import ModuleType
from typing import Any, Protocol

from deploy_workflow import analysis_projection, http_base, recommendation
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.cp2_scorecard import Assessment, FactorScore, Scorecard, ScorecardError
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.evidence import run_downloads
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import (
    admission,
    artifacts,
    coverage,
    coverage_market,
    library_cards,
    market,
)

from ..coverage_periods import NOT_GROUPED
from . import live_market, profiles, query_engine, risk_extractors, statements
from .authz import CoverageAuthorizer, Principal
from .live_market import ListedPortfolio, Row, _has_symlink
from .service import CoverageService, SnapshotBuild
from .service_projections import chronological
from .signal_projection import ProjectionReadResult, SignalProjectionReader, projection_path
from .snapshot_store import SnapshotExpired, SnapshotKey, SnapshotRing

type StandingRead = tuple[str, tuple[ListedPortfolio, ...]]
type _CacheKey = tuple[str, str, str]

_PRO_FORMA = re.compile(r"(?<![A-Za-z])PF(?![A-Za-z])|pro[\s-]?forma", re.IGNORECASE)
_LIBRARY_LOCK = Lock()
_decoded_library: tuple[str, Row] | None = None
_INTRINSIC_LOCK = Lock()
_INTRINSIC_LIMIT = 512
# Single-flight extraction without holding the LRU lock during an adapter's disk I/O.
_RUN_LOCKS = tuple(Lock() for _ in range(32))
_DB_CACHE_KIND = "coverage_v2_issuer"
_MODEL_LINK_FIELDS = {"id", "issuerKey", "runId", "runFolder", "sources", "files", "download"}
_LOG = logging.getLogger(__name__)


class IntrinsicCache(Protocol):
    """Optional persistent storage scoped to the publishing workspace.

    Implementations bind both operations to the corresponding publication row and
    treat a payload for a different content key as a miss.
    """

    def get_cached(self, folder: str, content_key: str, extractor_version: str) -> Row | None: ...

    def put_cached(
        self, folder: str, content_key: str, extractor_version: str, payload: Row
    ) -> bool: ...


@dataclass(frozen=True)
class RunIntrinsic:
    fields: Row
    trace: Row
    trace_meta: Row
    lead: Row | None
    scorecard: Scorecard | None
    handoff_modules: tuple[str, ...]
    forecast: tuple[Row, Row] | None = None

    def to_json(self) -> Row:
        return {
            "fields": _encode_intrinsic(self.fields),
            "trace": _encode_intrinsic(self.trace),
            "trace_meta": _encode_intrinsic(self.trace_meta),
            "lead": _encode_intrinsic(self.lead),
            "scorecard": asdict(self.scorecard) if self.scorecard is not None else None,
            "handoff_modules": list(self.handoff_modules),
            "forecast": _encode_intrinsic(self.forecast),
        }

    @classmethod
    def from_json(cls, payload: Row) -> "RunIntrinsic":
        raw = payload["scorecard"]
        scorecard = (
            Scorecard(
                tuple(FactorScore(**row) for row in raw["factors"]),
                tuple(Assessment(**row) for row in raw["assessments"]),
            )
            if raw is not None
            else None
        )
        return cls(
            fields=_decode_intrinsic(payload["fields"]),
            trace=_decode_intrinsic(payload["trace"]),
            trace_meta=_decode_intrinsic(payload["trace_meta"]),
            lead=_decode_intrinsic(payload["lead"]),
            scorecard=scorecard,
            handoff_modules=tuple(payload["handoff_modules"]),
            forecast=_decode_intrinsic(payload["forecast"]),
        )


@dataclass(frozen=True)
class _IntrinsicEntry:
    value: RunIntrinsic
    persisted_to: IntrinsicCache | None = None


_intrinsic_cache: OrderedDict[_CacheKey, _IntrinsicEntry] = OrderedDict()
_DECODE_SCALARS: dict[str, Callable[[str], Any]] = {
    "decimal": Decimal,
    "date": date.fromisoformat,
    "float": float,
}


def _encode_intrinsic(value: Any) -> Any:
    if isinstance(value, datetime):
        raise TypeError("datetime is unsupported in run-intrinsic cache payloads")
    if isinstance(value, Decimal):
        return {"$type": "decimal", "value": str(value)}
    if isinstance(value, date):
        return {"$type": "date", "value": value.isoformat()}
    if isinstance(value, float) and not isfinite(value):
        return {"$type": "float", "value": repr(float(value))}
    if isinstance(value, (tuple, list)):
        items = [_encode_intrinsic(item) for item in value]
        return {"$type": "tuple", "value": items} if isinstance(value, tuple) else items
    if isinstance(value, dict):
        encoded = {key: _encode_intrinsic(item) for key, item in value.items()}
        return {"$type": "mapping", "value": encoded} if "$type" in encoded else encoded
    return value


def _decode_intrinsic(value: Any) -> Any:
    if isinstance(value, list):
        return [_decode_intrinsic(item) for item in value]
    if not isinstance(value, dict):
        return value
    tag = value.get("$type")
    if isinstance(tag, str) and (decode := _DECODE_SCALARS.get(tag)) is not None:
        return decode(value["value"])
    match tag:
        case "tuple":
            return tuple(_decode_intrinsic(item) for item in value["value"])
        case "mapping":
            value = value["value"]
    return {key: _decode_intrinsic(item) for key, item in value.items()}


def clear_intrinsic_cache() -> None:
    with _INTRINSIC_LOCK:
        _intrinsic_cache.clear()


def _source_digest(module: ModuleType) -> str:
    path = getattr(module, "__file__", None)
    if path and Path(path).suffix == ".py":
        with suppress(OSError):
            return sha256(Path(path).read_bytes()).hexdigest()
    try:
        source = getsource(module)
    except (OSError, TypeError):
        spec = module.__spec__
        source = repr(
            (module.__name__, spec.origin if spec else None, sys.implementation.cache_tag)
        )
    return sha256(source.encode()).hexdigest()


_EXTRACTOR_PACKAGES = ("deploy_vii", "deploy_workflow", "react_frontend")


def _file_digest(path: Path, module_name: str) -> str:
    try:
        source = path.read_bytes()
    except OSError:
        source = repr((module_name, str(path), sys.implementation.cache_tag)).encode()
    return sha256(source).hexdigest()


def _loaded_package_digests(package_name: str) -> dict[str, str]:
    prefix = f"{package_name}."
    return {
        name: _source_digest(module)
        for name, module in sys.modules.copy().items()
        if (name == package_name or name.startswith(prefix))
        and isinstance(module, ModuleType)
        and getattr(module, "__name__", None) == name
    }


def _package_digests(package_name: str) -> dict[str, str]:
    package = sys.modules.get(package_name) or import_module(package_name)
    digests: dict[str, str] = {}
    for location in getattr(package, "__path__", ()):
        root = Path(location)
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            parts = path.relative_to(root).with_suffix("").parts
            if any(part == "__pycache__" or part.startswith(".") for part in parts):
                continue
            if parts[-1] == "__init__":
                parts = parts[:-1]
            module_name = ".".join((package_name, *parts))
            loaded = sys.modules.get(module_name)
            # Compatibility shims may point to a different module in sys.modules.
            if isinstance(loaded, ModuleType) and getattr(loaded, "__name__", None) == module_name:
                digests[module_name] = _source_digest(loaded)
            else:
                digests[module_name] = _file_digest(path, module_name)
    return digests or _loaded_package_digests(package_name)


def _cache_version(run: Row) -> str:
    """The extractor version, plus the hold on the run: a held extraction never serves a released
    run or the reverse, even when only the release decision changed."""
    hold = analysis_projection.published_run_hold(run)
    return extractor_version() if hold is None else f"{extractor_version()}:{_digest(hold)[:8]}"


@cache
def extractor_version() -> str:
    digests = {
        name: digest
        for package in _EXTRACTOR_PACKAGES
        for name, digest in _package_digests(package).items()
    }
    return f"v1:{_digest(sorted(digests.items()))[:16]}"


@dataclass(frozen=True)
class LiveDeps:
    layout: Layout
    market_desk: market.Desk | None = None
    signal_root: Path | None = None
    watchlist_store: WatchlistStore | None = None
    preview: bool = False
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    intrinsic_cache: IntrinsicCache | None = None
    read_only: bool = False


@dataclass(frozen=True)
class _SignalInputs:
    read: ProjectionReadResult
    pins: tuple[MarketIssuer, ...]


@dataclass(frozen=True)
class _SnapshotInputs:
    signal: _SignalInputs
    market: live_market.MarketInputs
    standing: StandingRead
    bands: dict[str, object]


def run_owner_lookup(layout: Layout) -> Callable[[str], int | None]:
    def lookup(run_folder: str) -> int | None:
        if not submissions._valid_run_id(run_folder) or _has_symlink(layout.state, layout.root):
            return None
        key = runs.name_key(run_folder)
        files = [path for path in runs._record_files(layout) if runs.name_key(path.stem) == key]
        if len(files) != 1 or files[0].is_symlink():
            return None
        with suppress(ValueError):
            record = runs._load(files[0])
            if isinstance(record.id, str) and runs.name_key(record.id) == key:
                return record.account_id
        return None

    return lookup


def _library_file(layout: Layout) -> Path | None:
    path = layout.engine / "library" / "data.js"
    if _has_symlink(path, layout.root) or _has_symlink(layout.state, layout.root):
        return None
    # Admission must not read a linked scheduler record to establish a run's status.
    return None if any(p.is_symlink() for p in runs._record_files(layout)) else path


def _valid_output(output: object) -> bool:
    return isinstance(output, dict) and all(
        isinstance(output.get(key), str) and output[key] for key in ("id", "sha256")
    )


def _decode_library(raw: bytes, revision: str) -> Row:
    global _decoded_library
    with _LIBRARY_LOCK:
        if _decoded_library is None or _decoded_library[0] != revision:
            _decoded_library = revision, admission._decoded(raw)
        return _decoded_library[1]


def _read_library(layout: Layout) -> tuple[bytes | None, str]:
    path = _library_file(layout)
    raw = http_base.read_regular(path) if path is not None else None
    return raw, "none" if raw is None else sha256(raw).hexdigest()


def _empty_publication() -> Row:
    return {
        "catalogue": {"real": []},
        "workspace": {"runs": {}, "outputs": {}, "handoffs": {}, "models": []},
        "publicationLoaded": False,
    }


def _legacy_publication(
    layout: Layout, raw: bytes | None, revision: str, flt: admission.AdmissionFilter
) -> Row:
    if flt.state_blocked or raw is None:
        return _empty_publication()
    return _admitted_publication(layout, _decode_library(raw, revision), state=flt)


def _publication(layout: Layout, *, state: admission.AdmissionFilter | None = None) -> Row:
    flt = admission.admitted_filter(layout) if state is None else state
    if flt.state_blocked:
        return _empty_publication()
    raw, revision = _read_library(layout)
    return _legacy_publication(layout, raw, revision, flt)


def _admitted_publication(
    layout: Layout, snapshot: Row, *, state: admission.AdmissionFilter | None = None
) -> Row:
    flt = admission.admitted_filter(layout) if state is None else state
    if flt.state_blocked:
        return _empty_publication()
    workspace = snapshot["workspace"]
    outputs = {key: out for key, out in workspace.get("outputs", {}).items() if _valid_output(out)}
    workspace = dict(workspace, outputs=outputs, models=workspace.get("models") or ())
    return admission.admitted(
        dict(snapshot, workspace=workspace, publicationLoaded=True), layout, state=flt
    )


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _signal(deps: LiveDeps, reader: SignalProjectionReader) -> ProjectionReadResult:
    root = deps.signal_root
    path = root if root and root.suffix == ".json" else projection_path(root or deps.layout.root)
    return reader.read(path, enabled=root is not None)


def _signal_inputs(deps: LiveDeps, reader: SignalProjectionReader) -> _SignalInputs:
    started = monotonic()
    signal = _signal(deps, reader)
    budget = max(0.01, 0.22 - (monotonic() - started))
    pins = (
        live_market.pinned_identities(signal, deps.market_desk, budget) if deps.signal_root else ()
    )
    return _SignalInputs(signal, pins)


def _signal_revision(signal: ProjectionReadResult, pins: tuple[MarketIssuer, ...]) -> str:
    if signal.state == "disabled":
        return "disabled"
    projection = signal.projection
    epoch, generation = (projection.epoch, projection.generation) if projection else ("", 0)
    digest = _digest(sorted((p.key, p.name, p.cik, sorted(p.aliases)) for p in pins))[:16]
    return f"{signal.state}:{epoch}:{generation}:{digest}"


def _standing_read(layout: Layout, preview: bool) -> StandingRead:
    root = reference_portfolio.standing_root(layout)
    if preview or _has_symlink(root, layout.root):
        return "none", ()
    entries: list[ListedPortfolio] = []
    content = {}
    for item, portfolio, source in standing_portfolios.capture(layout):
        entries.append((item, portfolio))
        if source is not None:
            content[item["key"]] = sha256(source).hexdigest()
    listing = {"portfolios": [item for item, _ in entries]}
    revision = _digest((listing, content)) if content else _digest(listing)
    return revision, tuple(entries)


def read_portfolio_data(
    layout: Layout, workspace: Row, rows: list[Row], newest: dict[str, live_market.IssuerRun]
) -> Row:
    """Read portfolio membership for Library and Signal scope controls."""
    _, standing = _standing_read(layout, False)
    return live_market.portfolio_data(
        standing, live_market.run_stores(layout, workspace), rows, newest
    )


def _run_portfolio_revisions(
    layout: Layout, preview: bool, *, folders: Iterable[str] | None = None
) -> tuple[tuple[str, str], ...]:
    if (
        preview
        or folders == ()
        or _has_symlink(reference_portfolio.standing_root(layout), layout.root)
    ):
        return ()
    if folders is None:
        folders = _current_run_folders(layout)
    filename = f"{reference_portfolio.KEY}.json"
    return tuple(
        (folder, sha256(raw).hexdigest())
        for folder, store in live_market.run_stores_for_folders(layout, folders)
        if (raw := http_base.read_regular(store.root / filename)) is not None
    )


def _db_folders(db: sqlite3.Connection, flt: admission.AdmissionFilter) -> list[str]:
    if flt.state_blocked:
        return []
    return library_store.list_run_folders(
        db, exclude_folders=flt.unfinished, exclude_unreadable_stems=flt.unreadable_stems
    )


def _current_run_folders(layout: Layout) -> Iterable[str]:
    if (directory := coverage._library_db_dir(layout)) is not None:
        flt = admission.admitted_filter(layout)
        with coverage._open_publication(directory) as db:
            return _db_folders(db, flt)
    return (row["folder"] for row in _publication(layout)["workspace"]["runs"].values())


def _admitted_folders(
    layout: Layout,
    raw: bytes | None,
    revision: str,
    *,
    state: admission.AdmissionFilter | None = None,
) -> Iterable[str]:
    if raw is not None:
        workspace = _admitted_publication(layout, _decode_library(raw, revision), state=state)[
            "workspace"
        ]
        yield from (row["folder"] for row in workspace["runs"].values())


def _db_revision(db: sqlite3.Connection, flt: admission.AdmissionFilter) -> str:
    state = library_store.get_publication_state(db)
    return f"sqlite:{state.revision}:{state.digest}:{flt.digest}:{int(flt.state_blocked)}"


def _publication_key_inputs(layout: Layout, preview: bool) -> tuple[str, Iterable[str]]:
    if (directory := coverage._library_db_dir(layout)) is not None:
        flt = admission.admitted_filter(layout)
        portfolio_root = reference_portfolio.standing_root(layout) / "runs"
        have_portfolios = (
            not preview
            and portfolio_root.is_dir(follow_symlinks=False)
            and not _has_symlink(portfolio_root, layout.root)
        )
        with coverage._open_publication(directory) as db:
            return _db_revision(db, flt), _db_folders(db, flt) if have_portfolios else ()
    flt = admission.admitted_filter(layout)
    if flt.state_blocked:
        return "state-blocked", ()
    raw, revision = _read_library(layout)
    return revision, _admitted_folders(layout, raw, revision, state=flt)


def _band_fields(deps: LiveDeps, principal: Principal) -> dict[str, object]:
    desk = deps.market_desk
    if desk is None or deps.preview or principal.mode == "preview":
        return {"creditBands": None}
    # An inline revision hint can leave the client holding metadata with custom bands.
    return {
        "creditBands": coverage.credit_bands(desk).get("creditBands", dict(market.DEFAULT_BANDS))
    }


def build_snapshot_key(
    deps: LiveDeps,
    principal: Principal,
    reader: SignalProjectionReader,
    *,
    prepared: _SnapshotInputs | None = None,
) -> SnapshotKey:
    """Build a key from resolved request inputs, or inspect the current key inputs independently."""
    layout, desk = deps.layout, deps.market_desk
    if prepared is None:
        signal = _signal(deps, reader)
        pins = desk.pinned_signal_identities(deadline_s=0.0) if desk and deps.signal_root else ()
        signal_inputs = _SignalInputs(signal, pins)
    else:
        signal_inputs = prepared.signal
    inputs = prepared.market if prepared is not None else live_market.market_inputs(desk)
    snap = inputs.snapshot
    signal_revision = _signal_revision(signal_inputs.read, signal_inputs.pins)
    store, account = deps.watchlist_store, principal.account
    watchlist = "none"
    preview = deps.preview or principal.mode == "preview"
    library_revision, folders = _publication_key_inputs(layout, preview)
    if store is not None and account is not None and not preview and not principal.background:
        watchlist = _digest(store.list_for(account))
    standing_revision, _ = (
        prepared.standing if prepared is not None else _standing_read(layout, preview)
    )
    bands = (prepared.bands if prepared is not None else _band_fields(deps, principal))[
        "creditBands"
    ]
    return SnapshotKey(
        library_revision=library_revision,
        market_read_at=snap.read_at if snap else None,
        market_catalog_version=snap.catalog_version if snap else 0,
        market_history_revision=inputs.history_revision,
        market_history_state=inputs.history_state,
        market_book_version=inputs.book_version,
        standing_store_revision=standing_revision,
        run_portfolio_revisions=_run_portfolio_revisions(layout, preview, folders=folders),
        signal_store_revision=signal_revision,
        utc_hour=deps.clock().astimezone(UTC).strftime("%Y-%m-%dT%H"),
        caller_watchlist_revision=watchlist,
        credit_bands_revision=None if bands in (None, market.DEFAULT_BANDS) else _digest(bands),
        release_primary_deals=bool(analysis_projection.RELEASE_PRIMARY_DEALS),
    )


def _latest(pub: Row) -> dict[str, tuple[str, Row, Row]]:
    by_folder = {row["folder"]: (key, row) for key, row in pub["workspace"]["runs"].items()}
    newest: dict[str, tuple[str, Row, Row]] = {}
    for entry in pub["catalogue"]["real"]:
        if (pair := by_folder.get(entry["id"])) is None:
            continue
        key, run = pair
        issuer = run.get("issuerKey") or run["folder"]
        existing = newest.get(issuer)
        when = entry.get("date") or run.get("asOf") or ""
        if existing is None or when > (existing[2].get("date") or existing[1].get("asOf") or ""):
            newest[issuer] = key, run, entry
    return newest


def _handoffs(workspace: Row, run: Row, key: str) -> tuple[dict[str, list[Row]], list[Row]]:
    handoffs = workspace.get("handoffs", {})
    sections, sources = {}, []
    for code in run.get("modules", {}):
        output = library_cards._designated_output(workspace, run, key, code)
        if output is None or not _valid_output(output) or output.get("parseError"):
            continue
        digest, identifier = output.get("sha256"), output.get("id")
        if (content := handoffs.get(digest)) and not library_cards._blocked(output, content):
            sections[code] = content
            sources.append({"module": code, "output": identifier, "sha256": digest})
    return sections, sources


def _financials(data: statements.StatementExtraction, trace_meta: Row | None = None) -> Row:
    """Ratios by (kind, end quarter). A pro forma label is never grouped into the reported period
    and labels that share one period key are a conflict: both are listed in `periodGaps`."""
    ratios: dict[str, Row] = {}
    series: dict[str, list[Row]] = {
        metric: [] for metric in (*statements._RATIOS, "revenue", "fcf", "ebitda")
    }
    gaps: list[Row] = []
    labels: dict[str, list[str]] = {}
    # The Coverage axis order: oldest end quarter first, the longer duration first within one.
    ordered = sorted(
        data.periods.values(),
        key=lambda item: (
            chronological(f"{item.period_kind}:{item.calendar_quarter}"),
            item.period_end,
        ),
    )
    for period in ordered:
        if period.period_kind in NOT_GROUPED or _PRO_FORMA.search(period.label):
            kind = period.period_kind if period.period_kind in NOT_GROUPED else "Pro forma"
            gaps.append({"period": period.label, "reason": f"{kind} periods are not grouped"})
        else:
            key = f"{period.period_kind}:{period.calendar_quarter}"
            labels.setdefault(key, []).append(period.label)
    for key, names in labels.items():
        if len(names) > 1:
            reason = f"Conflicting periods share one kind and end quarter: {', '.join(names)}"
            gaps.append({"period": key, "labels": names, "reason": reason})
            continue
        values = ratios.setdefault(key, {})
        for metric, points in series.items():
            point, metadata = _financial_point(data, metric, data.periods[names[0]])
            values[metric] = point
            grain = point.get("cohort_key")
            points.append(
                {
                    "period": key,
                    "value": point["value"],
                    "unit": point["unit"],
                    "origin": point["origin"],
                    "currency": grain[4] if grain else metadata.get("currency"),
                }
            )
            if trace_meta is not None:
                trace_meta.setdefault(metric, {})[key] = metadata | point
        values["free_cash_flow"] = values["fcf"]
    latest = next(reversed(ratios.values()), {})
    return {"ratio": latest, "ratios": ratios, "series": series, "periodGaps": gaps}


def _financial_point(
    data: statements.StatementExtraction, metric: str, period: statements.ResolvedPeriod
) -> tuple[Row, Row]:
    if metric in statements._RATIOS:
        point = asdict(data.ratio(metric, period.label))
        return point, point.pop("physical_cell") or {}
    account = "ebitda_reported" if metric == "ebitda" else metric
    value = data.canonical(account, period.label)
    amount = statements._in_scale(value.value, value.scale, "millions")
    if amount is None or value.unit_kind != "money" or not value.currency:
        return {"value": None, "unit": None, "origin": "missing"}, {}
    cell = next(item for item in value.candidates if item.value_decimal is not None)
    unit = f"{value.currency} millions"
    kind, quarter = period.period_kind, period.calendar_quarter
    cohort = kind, quarter, cell.consolidation_basis, unit, value.currency
    point = {"value": amount, "unit": unit, "origin": "stated"}
    return dict(point, cohort_key=None if kind in NOT_GROUPED else cohort), asdict(cell)


def _as_date(value: str | None) -> date | None:
    if isinstance(value, str) and len(value) == 10:
        with suppress(ValueError):
            dated = date.fromisoformat(value)
            if dated.isoformat() == value:
                return dated
    return None


def _risks(handoffs: dict[str, list[Row]], as_of: str | None) -> Row:
    covenant = "CP-4A" if "CP-4A" in handoffs else "CP-4"
    maturities = partial(risk_extractors.extract_maturities_and_liquidity, as_of=_as_date(as_of))
    return {
        field: asdict(extract(sections=handoffs[code]))
        for field, code, extract in (
            ("covenants", covenant, risk_extractors.extract_covenants),
            ("recovery", "CP-4C", risk_extractors.extract_recovery),
            ("downside", "CP-2A", risk_extractors.extract_downside_stress),
            ("maturities", "CP-1", maturities),
        )
        if code in handoffs
    }


def _scorecard(sections: list[Row] | None) -> tuple[Row, Scorecard | None]:
    try:
        score = profiles.extract_scorecard(sections=sections)
    except ScorecardError:
        return {"factors": {}, "assessments": {}, "scorecardGap": "Malformed CP-2 scorecard."}, None
    credit = recommendation.credit_score(score.scorecard) if score.scorecard is not None else None
    fields = {
        "factors": score.factors,
        "_factorBases": score.bases,
        "assessments": score.assessments,
        "creditScore": credit.score if credit else None,
    }
    return fields, score.scorecard


def _run_ratings(entry: Row) -> Row:
    entered = coverage._run_start(entry)
    rated = coverage_market._issuer_rating([], entered)
    return {
        "composite": rated["composite"],
        "ratings": live_market.agency_ratings(rated["agencies"]),
        "ratingBucket": rated["bucket"],
        "ratingRank": profiles.rating_rank("S&P", rated["composite"]),
        "ratingOutlookWatch": tuple(
            item["outlook"].strip().capitalize()
            for item in entered
            if item["scope"] == "issuer" and item["outlook"].strip()
        ),
    }


def _cell_unit(cell: statements.PhysicalCell) -> str | None:
    if cell.unit_kind in ("percent", "multiple"):
        return "%" if cell.unit_kind == "percent" else "x"
    if cell.statement_kind in statements._RATIO_COLUMNS:
        metric = statements._ratio_metric(cell.written_heading)
        if metric and cell.value_decimal is not None and statements._RATIOS[metric][2] == "x":
            return "x"
        if metric or (cell.statement_kind == "T4.9" and cell.unit_kind == "money"):
            return ""
    return cell.unit_raw or None


def _handoff_trace(sources: list[Row], data: statements.StatementExtraction, risk: Row) -> Row:
    maturities = risk.get("maturities", {})
    ratio_group = "24M liquidity coverage operands"
    other_group = (
        "Other scheduled maturities not used in the ratio"
        if maturities.get("coverage_24m_status") == "computed"
        else "Other written liquidity and maturity amounts"
    )
    coverage_operands = maturities.pop("coverage_24m_operands", ())
    other_operands = maturities.pop("other_written_operands", ())
    for operand in coverage_operands:
        operand["group"] = ratio_group
    for operand in other_operands:
        operand["group"] = other_group
        if operand["metric"] == "Scheduled maturity":
            operand["metric"] = "Other scheduled maturity"
    operands = (*coverage_operands, *other_operands)
    fraction = maturities.pop("coverage_24m_fraction", None)
    cp1 = next((source for source in sources if source["module"] == "CP-1"), None)
    if cp1 is not None:
        for operand in operands:
            if not operand["source"]:
                operand["source"] = f"CP-1 · {cp1['output']} · {cp1['sha256']}"
    trace = {
        "formula": "Published handoffs",
        "scope": {"kind": "all"},
        "recommendationReference": {"kind": "none"},
        "operands": [
            *operands,
            *sources,
            *({**asdict(cell), "unit": _cell_unit(cell)} for cell in data.cells),
        ],
    }
    if fraction is not None:
        trace.update(
            result=dict(fraction, operandGroup=ratio_group),
            rounding="24M liquidity coverage rounded to 0.01×",
        )
    return trace


def _reader_fields(handoffs: dict[str, list[Row]]) -> Row:
    passages: list[str | None] = []
    events: list[dict[str, str]] = []
    withheld_events = 0
    excluded_sources = 0
    for code, content in handoffs.items():
        view = profiles.extract_reader_projection(module_code=code, sections=content)
        passages += [view.bottom_line, *view.key_findings, *view.contrary_evidence]
        passages += [*view.limitations, *view.committee_challenge]
        events.extend(map(dict, view.events))
        withheld_events += view.withheld_event_count
        excluded_sources += view.excluded_source_bearing_count
    return {
        "qualitativeText": "\n".join(text for text in passages if text),
        "events": events,
        "withheldEventCount": withheld_events,
        "excludedSourceBearingCount": excluded_sources,
    }


def extract_run_intrinsic(
    workspace: Row,
    item: live_market.IssuerRun,
    issuer: str,
    *,
    verified_forecast: tuple[bytes, str] | None = None,
) -> RunIntrinsic:
    """Extract fields owned by one run from its published handoffs."""
    key, run, entry = item
    handoffs, sources = _handoffs(workspace, run, key)
    as_of = entry.get("date") or run.get("asOf")
    data = statements.extract_statements(
        issuer_key=issuer,
        run_folder=run["folder"],
        run_as_of=as_of or "",
        sections=handoffs.get("CP-1"),
    )
    trace_meta: Row = {}
    cp1 = _financials(data, trace_meta)
    currencies = {cell.currency for cell in data.cells if cell.currency}
    # An explicit withholding is part of the run record. Ineligibility due to the
    # cross-run model budget alone leaves the CP-2G reader passages visible.
    if run.get("forecastWithheld"):
        handoffs.pop("CP-2G", None)
    hold = analysis_projection.published_run_hold(run)
    if hold is None:
        scorecard_fields, scorecard = _scorecard(handoffs.get("CP-2"))
    else:  # A held run's scorecard is never read, so no score or call can follow from it.
        scorecard_fields = {"factors": {}, "assessments": {}, "creditScore": None, "dealHold": hold}
        scorecard = None
    risk = _risks(handoffs, as_of)
    trace = _handoff_trace(sources, data, risk)
    fields = dict(
        runFolder=run["folder"],
        _monitorSources={source["module"]: source["output"] for source in sources},
        runAsOf=as_of,
        pathway=run.get("pathway"),
        runSector=None if run.get("sector") == "Unclassified" else run.get("sector"),
        currency=run.get("currency") or (next(iter(currencies)) if len(currencies) == 1 else None),
        cp1=cp1,
        **scorecard_fields,
        **_run_ratings(entry),
        clearanceStatus=profiles.extract_clearance(sections=handoffs.get("CP-5")),
        postureStatus=profiles.extract_posture(sections=handoffs.get("CP-6")),
        runChanges=profiles.extract_run_changes(sections=handoffs.get("CP-8")),
        **_reader_fields(handoffs),
        **risk,
    )
    lead = run.get("lead") or coverage._published_lead(workspace, run, key)
    forecast = None
    if verified_forecast is not None:
        raw, digest = verified_forecast
        # Defer data errors until the live model budget makes this forecast eligible.
        with suppress(
            ArithmeticError, AttributeError, KeyError, RecursionError, TypeError, ValueError
        ):
            forecast = _extract_forecast(raw, digest, fields["currency"] or "")
    return RunIntrinsic(fields, trace, trace_meta, lead, scorecard, tuple(handoffs), forecast)


def _issuer_row(
    workspace: Row,
    item: live_market.IssuerRun,
    names: tuple[str, str],
    *,
    preview: bool,
    intrinsic: RunIntrinsic | None = None,
) -> tuple[Row, Row, Scorecard | None]:
    issuer, name = names
    _, run, _ = item
    if intrinsic is None:
        intrinsic = extract_run_intrinsic(workspace, item, issuer)
    fields = intrinsic.fields.copy()
    forecast = statements.check_forecast_eligibility(run_record=run, models=workspace["models"])
    run_state = profiles.classify_run_state(dict(run, lead=intrinsic.lead), preview=preview)
    cp1 = fields.pop("cp1")
    row = dict(
        key=issuer,
        name=name,
        runFolder=fields.pop("runFolder"),
        _monitorSources=fields.pop("_monitorSources"),
        runAsOf=fields.pop("runAsOf"),
        pathway=fields.pop("pathway"),
        runState=run_state.state,
        runSector=fields.pop("runSector"),
        currency=fields.pop("currency"),
        completeness={
            "report": bool(intrinsic.handoff_modules),
            "forecast": forecast.eligible,
            "creditAssessment": "CP-2" in intrinsic.handoff_modules,
        },
        cp1=cp1,
        ratios=cp1["ratios"],
        **fields,
    )
    if forecast.eligible and intrinsic.forecast is not None:
        _append_forecast(row, intrinsic.trace_meta, intrinsic.forecast)
    return row, intrinsic.trace, intrinsic.scorecard


def _live_market_payload(
    deps: LiveDeps, inputs: live_market.MarketInputs, rows: list[Row], key: SnapshotKey | None
) -> Row:
    try:
        return live_market.capture_history(deps.market_desk, inputs, rows)
    except live_market.MarketGenerationChanged:
        raise SnapshotExpired("", key.revision_id() if key else "") from None


_FORECAST_RATIOS = {
    "net_leverage": ("net_debt_to_ebitda", "x"),
    "total_leverage": ("total_debt_to_ebitda", "x"),
    "coverage": ("ebitda_to_cash_interest", "x"),
    "fcf_to_debt": ("fcf_to_debt", "%"),
}


def _forecast_points(model: Row, currency: str, series: Row, trace_meta: Row, digest: str) -> None:
    written = model.get("written_forecast", {})
    reference = {
        y["year"]: y["lines"] for y in written.get("years", ()) if y["case"] == "REFERENCE"
    }
    units = model.get("units")
    _, reporting_currency, _ = statements._unit(units or written.get("unit") or "", "")
    reporting_currency = reporting_currency or currency or None
    for year in model.get("outputs", {}).get("REFERENCE", {}).get("years", ()):
        if not (end := _as_date(year.get("planning_end"))):
            continue
        period = f"FY:{end.year}-Q{(end.month + 2) // 3}E"
        stated = reference.get(year.get("year"), {})
        for key, cell in (year | stated).items():
            if not isinstance(cell, dict):
                continue
            value = query_engine._number(cell.get("amount"))
            is_written = key in stated
            if value is None and not is_written:
                continue
            origin = "stated" if is_written else "computed"
            metric, unit = _FORECAST_RATIOS.get(key, (key, units))
            if is_written:
                unit = written["unit"]
            elif key in statements._RATIOS:
                unit = statements._RATIOS[key][2]
            if value is not None and _FORECAST_RATIOS.get(key, ("", ""))[1] == "%":
                with localcontext() as ctx:
                    ctx.prec = len(value.as_tuple().digits) + 2
                    value *= 100
            point = {
                "period": period,
                "value": value,
                "origin": origin,
                "unit": unit,
                "currency": reporting_currency,
            }
            series.setdefault(metric, []).append(point)
            trace_meta.setdefault(metric, {})[period] = dict(cell, source=digest)


def _verified_forecast(layout: Layout, run: Row) -> tuple[bytes, str] | None:
    if run.get("forecastWithheld") or not run.get("evidence", {}).get("downloads"):
        return None
    for (_, name), file in artifacts.artifacts(run, layout.runs, run["folder"]).items():
        if name != "forecast_exact.json" or (raw := http_base.read_regular(file)) is None:
            continue
        digest = sha256(raw).hexdigest()
        if digest != artifacts.published_hash(file, name):
            continue
        return raw, digest
    return None


def _extract_forecast(raw: bytes, digest: str, currency: str) -> tuple[Row, Row]:
    series: Row = {}
    metadata: Row = {}
    _forecast_points(json.loads(raw), currency, series, metadata, digest)
    return series, metadata


def _append_forecast(row: Row, trace_meta: Row, forecast: tuple[Row, Row]) -> None:
    series, metadata = forecast
    for metric, points in series.items():
        row["cp1"]["series"].setdefault(metric, []).extend(points)
        trace_meta.setdefault(metric, {}).update(metadata[metric])


def _forecast_series(layout: Layout, run: Row, row: Row, trace_meta: Row) -> None:
    if row["completeness"]["forecast"] and (published := _verified_forecast(layout, run)):
        raw, digest = published
        _append_forecast(row, trace_meta, _extract_forecast(raw, digest, row.get("currency") or ""))


def _run_content_key(workspace: Row, item: live_market.IssuerRun, issuer: str, digest: str) -> str:
    key, run, entry = item
    handoffs = workspace.get("handoffs", {})
    outputs = []
    # The publication binds the section trees to their verified handoff byte digests. Capture
    # designated output order and status too, since both affect reader text and trace operands.
    for code in run.get("modules", {}):
        output = library_cards._designated_output(workspace, run, key, code)
        if output is not None:
            sha = output.get("sha256")
            outputs.append(
                (
                    code,
                    output.get("id"),
                    sha,
                    output.get("state"),
                    output.get("parseError"),
                    isinstance(sha, str) and bool(handoffs.get(sha)),
                )
            )
    fields = ("pathway", "sector", "currency", "lead", "publicationVerified", "requested")
    inputs = (
        issuer,
        entry.get("date") or run.get("asOf"),
        entry.get("ratings"),
        [run.get(field) for field in fields],
        bool(run.get("forecastWithheld")),
        tuple(run.get("modules", {})),
        outputs,
        digest,
    )
    return _digest(inputs)


def _run_intrinsic(
    layout: Layout,
    workspace: Row,
    item: live_market.IssuerRun,
    issuer: str,
    persistent: IntrinsicCache | None,
) -> RunIntrinsic:
    run = item[1]
    verified = _verified_forecast(layout, run)
    content_key = _run_content_key(workspace, item, issuer, verified[1] if verified else "")
    with _INTRINSIC_LOCK:
        key = run["folder"], content_key, _cache_version(run)
    with _RUN_LOCKS[hash(key) % len(_RUN_LOCKS)]:
        with _INTRINSIC_LOCK:
            entry = _intrinsic_cache.get(key)
        if entry is None:
            payload = persistent.get_cached(*key) if persistent is not None else None
            entry = (
                _IntrinsicEntry(RunIntrinsic.from_json(payload), persistent)
                if payload is not None
                else _IntrinsicEntry(
                    extract_run_intrinsic(workspace, item, issuer, verified_forecast=verified)
                )
            )
        value = entry.value
        if (
            persistent is not None
            and entry.persisted_to is not persistent
            and persistent.put_cached(*key, value.to_json())
        ):
            entry = _IntrinsicEntry(value, persistent)
        with _INTRINSIC_LOCK:
            _intrinsic_cache[key] = entry
            _intrinsic_cache.move_to_end(key)
            if len(_intrinsic_cache) > _INTRINSIC_LIMIT:
                _intrinsic_cache.popitem(last=False)
    # Verified bytes with no projection failed parsing. Replay that exact failure
    # only for an eligible forecast, outside the cache and its locks.
    if (
        verified is not None
        and value.forecast is None
        and statements.check_forecast_eligibility(
            run_record=run, models=workspace["models"]
        ).eligible
    ):
        raw, digest = verified
        points = _extract_forecast(raw, digest, value.fields.get("currency") or "")
        value = replace(value, forecast=points)
    # Snapshot assembly and callers can mutate these trees.
    return deepcopy(value)


def _db_publication(rows: list[Row], models: list[Row], *, loaded: bool = True) -> Row:
    return {
        "catalogue": {"real": [json.loads(row["catalogue_json"]) for row in rows]},
        "workspace": {
            "runs": {row["run_key"]: json.loads(row["run_summary_json"]) for row in rows},
            "models": models,
        },
        "publicationLoaded": loaded,
    }


def _bind_statement_issuer(value: RunIntrinsic, issuer: str) -> None:
    # Physical cell provenance carries the issuer assigned by the current publication.
    for cell in value.trace["operands"]:
        if "issuer_key" in cell:
            cell["issuer_key"] = issuer
    for periods in value.trace_meta.values():
        for cell in periods.values():
            if "issuer_key" in cell:
                cell["issuer_key"] = issuer


def _db_forecast(
    layout: Layout, item: live_market.IssuerRun, downloads: list[Row], published_models: list[Row]
) -> tuple[bytes, str] | None:
    key, run, _ = item
    # A publisher can change model links without changing any of the four run hashes.
    # Native models carry the file links. Older compact metadata uses the run's links.
    if published_models:
        issuer = run.get("issuerKey")
        # The publisher stores a folder fallback with a null heading for ungrouped runs.
        if issuer == run["folder"] and "issuerHeading" in run and run["issuerHeading"] is None:
            issuer = None
        downloads = run_downloads(dict(run, issuerKey=issuer), key, published_models)
    return _verified_forecast(layout, dict(run, evidence={"downloads": downloads}))


@dataclass(frozen=True)
class _DbIntrinsics:
    deps: LiveDeps
    directory: Path
    db: sqlite3.Connection
    rows_by_folder: dict[str, Row]
    models: list[Row]
    published_models: list[Row]
    preview: bool

    @property
    def cache_enabled(self) -> bool:
        return not (self.preview or self.deps.read_only)

    def _content_key(self, keys: library_store.RunCacheKeys) -> str:
        return _digest((str(self.directory), keys))

    def _read(
        self, folder: str, content_key: str, version: str, keys: library_store.RunCacheKeys
    ) -> tuple[Row | None, bool]:
        if (memory := self.deps.intrinsic_cache) is not None and (
            held := memory.get_cached(folder, content_key, version)
        ) is not None:
            return held, True
        payload = library_store.get_cached(
            self.db, folder, _DB_CACHE_KIND, extractor_version=version, expected_keys=keys
        )
        if payload is not None and not isinstance(payload, dict):
            raise library_store.LibraryStoreError("Coverage run cache must contain an object")
        return payload, False

    def _stored(
        self, folder: str, version: str, keys: library_store.RunCacheKeys
    ) -> tuple[RunIntrinsic, list[Row], str | None] | None:
        if not self.cache_enabled:
            return None
        content_key = self._content_key(keys)
        try:
            payload, from_memory = self._read(folder, content_key, version, keys)
            if payload is None:
                return None
            result = (
                RunIntrinsic.from_json(payload),
                payload.get("downloads", []),
                payload.get("forecast_digest"),
            )
            if not from_memory and (memory := self.deps.intrinsic_cache) is not None:
                memory.put_cached(folder, content_key, version, payload)
            return result
        except (ValueError, TypeError, KeyError, AttributeError, ArithmeticError, RecursionError):
            _LOG.warning("Re-extracting an unreadable Coverage cache entry for %s", folder)
        return None

    def _extract(
        self, item: live_market.IssuerRun, folder: str
    ) -> tuple[RunIntrinsic, list[Row], tuple[bytes, str] | None]:
        key, current, entry = item
        payload = coverage._db_run_payload(self.db, folder)
        run = payload["run"] | current
        downloads = [
            link
            for link in run.get("evidence", {}).get("downloads", [])
            if (link.get("href") or "").endswith("/forecast_exact.json")
        ]
        verified = _verified_forecast(self.deps.layout, run)
        workspace = {
            "outputs": {key: out for key, out in payload["outputs"].items() if _valid_output(out)},
            "handoffs": payload["handoffs"],
        }
        value = extract_run_intrinsic(
            workspace, (key, run, entry), folder, verified_forecast=verified
        )
        return value, downloads, verified

    def load(self, item: live_market.IssuerRun, issuer: str) -> RunIntrinsic:
        folder = item[1]["folder"]
        row = self.rows_by_folder[folder]
        keys = library_store.RunCacheKeys(
            row["delivery_sha256"],
            row["workflow_sha256"],
            row["completion_sha256"],
            row["run_fingerprint_sha256"],
        )
        version = _cache_version(item[1])
        eligible = statements.check_forecast_eligibility(
            run_record=item[1], models=self.models
        ).eligible
        stored = self._stored(folder, version, keys)
        if stored is None:
            value, downloads, verified = self._extract(item, folder)
            digest = verified[1] if verified else None
            if self.cache_enabled:
                payload = dict(value.to_json(), downloads=downloads, forecast_digest=digest)
                library_store.put_cached(
                    self.directory,
                    folder,
                    _DB_CACHE_KIND,
                    extractor_version=version,
                    keys=keys,
                    payload=payload,
                    read_only=not self.cache_enabled,
                )
                if (memory := self.deps.intrinsic_cache) is not None:
                    memory.put_cached(folder, self._content_key(keys), version, payload)
        else:
            value, downloads, digest = stored
            verified = None
        _bind_statement_issuer(value, issuer)
        if eligible:
            if stored is not None or self.published_models:
                verified = _db_forecast(self.deps.layout, item, downloads, self.published_models)
            return _current_forecast(value, verified, digest)
        return value


def _current_forecast(
    value: RunIntrinsic, verified: tuple[bytes, str] | None, digest: str | None
) -> RunIntrinsic:
    if verified is None:
        return replace(value, forecast=None)
    if verified[1] == digest and value.forecast is not None:
        return value
    # Surface parse errors only when the currently admitted model budget exposes the forecast.
    raw, current = verified
    return replace(value, forecast=_extract_forecast(raw, current, value.fields["currency"] or ""))


@dataclass(frozen=True)
class _IssuerRows:
    rows: list[Row]
    traces: dict[str, Row]
    trace_meta: dict[str, Row]
    scorecards: dict[str, Scorecard | None]


@dataclass(frozen=True)
class _CoveragePublication:
    pub: Row
    extract: Callable[[live_market.IssuerRun, str], RunIntrinsic]


def _drawn_names(newest: dict[str, live_market.IssuerRun]) -> dict[str, str]:
    raw = {
        k: next(
            (
                name
                for name in (entry.get("name"), run.get("issuerName"), run.get("issuer"))
                if profiles.has_display_name(name)
            ),
            None,
        )
        for k, (_, run, entry) in newest.items()
    }
    drawn = profiles.drawn_display_names(
        [name for name in raw.values() if name is not None],
        reserved={key for key, name in raw.items() if name is None},
    )
    return {key: drawn[name] if name is not None else key for key, name in raw.items()}


def _issuer_rows(
    publication: _CoveragePublication,
    newest: dict[str, live_market.IssuerRun],
    market_rows: dict[str, Row],
    stories: dict[str, Row],
    *,
    preview: bool,
) -> _IssuerRows:
    names = _drawn_names(newest)
    rows, traces, trace_meta = [], {}, {}
    scorecards = {}
    workspace = publication.pub["workspace"]
    for key, item in newest.items():
        intrinsic = publication.extract(item, key)
        row, trace, scorecard = _issuer_row(
            workspace, item, (key, names[key]), preview=preview, intrinsic=intrinsic
        )
        scorecards[key] = scorecard
        row["completeness"].update(
            market=key in market_rows,
            signal=bool(stories.get(key, {}).get("count7d")),
            covenants=bool(row.get("covenants", {}).get("tests")),
        )
        trace_id = f"issuer-{sha256(key.encode()).hexdigest()[:16]}"
        market_row = market_rows.get(key, {"tranches": []})
        outlooks = row["ratingOutlookWatch"]
        watches = market_row.get("ratingOutlookWatch", ())
        row.update(traceId=trace_id, **market_row)
        row["ratingOutlookWatch"] = tuple(dict.fromkeys((*outlooks, *watches)))
        trace_meta[key] = intrinsic.trace_meta
        traces[trace_id] = trace
        rows.append(row)
    return _IssuerRows(rows, traces, trace_meta, scorecards)


@contextmanager
def _coverage_publication(
    deps: LiveDeps, preview: bool, snapshot_key: SnapshotKey | None
) -> Iterator[_CoveragePublication]:
    layout = deps.layout
    if (directory := coverage._library_db_dir(layout)) is None:
        if snapshot_key is not None and snapshot_key.library_revision.startswith("sqlite:"):
            raise SnapshotExpired("", snapshot_key.revision_id())
        flt = admission.admitted_filter(layout)
        raw, effective_revision = (
            (None, "state-blocked") if flt.state_blocked else _read_library(layout)
        )
        if snapshot_key is not None and effective_revision != snapshot_key.library_revision:
            raise SnapshotExpired("", snapshot_key.revision_id())
        pub = _legacy_publication(layout, raw, effective_revision, flt)
        persistent = None if preview or deps.read_only else deps.intrinsic_cache
        extract = partial(_run_intrinsic, layout, pub["workspace"], persistent=persistent)
        yield _CoveragePublication(pub, extract)
        return
    flt = admission.admitted_filter(layout)
    with coverage._open_publication(directory) as db:
        if snapshot_key is not None and _db_revision(db, flt) != snapshot_key.library_revision:
            raise SnapshotExpired("", snapshot_key.revision_id())
        meta = library_store.read_meta(db)
        rows = coverage._db_run_rows(db, flt, meta)
        all_models = [] if flt.state_blocked else json.loads(meta["models_json"])
        models = coverage._admitted_models(all_models, flt)
        intrinsics = _DbIntrinsics(
            deps,
            directory,
            db,
            {row["folder"]: row for row in rows},
            models,
            [model for model in all_models if _MODEL_LINK_FIELDS <= model.keys()],
            preview,
        )
        yield _CoveragePublication(
            _db_publication(rows, models, loaded=not flt.state_blocked), intrinsics.load
        )


def build_live_universe(
    deps: LiveDeps,
    principal: Principal,
    reader: SignalProjectionReader,
    *,
    prepared: _SnapshotInputs | None = None,
    snapshot_key: SnapshotKey | None = None,
) -> Row:
    inputs = prepared.signal if prepared is not None else _signal_inputs(deps, reader)
    signal = inputs.read
    projection = signal.projection
    news = projection.news_by_library_key if projection else {}
    stories = {
        key: {
            "count7d": item.get("count7d", 0),
            "stories": item.get("recent", item.get("stories", ()))[:3],
        }
        for key, item in news.items()
    }
    market_inputs = (
        prepared.market if prepared is not None else live_market.market_inputs(deps.market_desk)
    )
    snap = market_inputs.snapshot
    preview = deps.preview or principal.mode == "preview"
    with _coverage_publication(deps, preview, snapshot_key) as publication:
        pub = publication.pub
        workspace = pub["workspace"]
        market_rows, market_only = live_market.market_fields(pub, snap, inputs.pins)
        newest = _latest(pub)
        result = _issuer_rows(publication, newest, market_rows, stories, preview=preview)
    rows = result.rows
    portfolio_data = {}
    if not preview:
        _, standing = (
            prepared.standing if prepared is not None else _standing_read(deps.layout, False)
        )
        portfolio_data = live_market.portfolio_data(
            standing,
            live_market.run_stores(deps.layout, workspace),
            rows,
            newest,
            result.scorecards,
        )
    history = _live_market_payload(deps, market_inputs, rows, snapshot_key)
    rv_history = history.pop("rvHistory", {})
    return {
        "universe": rows,
        "marketOnlyCount": market_only,
        "publicationLoaded": pub["publicationLoaded"],
        "rvLoaded": bool(snap and snap.book),
        "indexStatistics": live_market.index_statistics(snap),
        "marketHistory": history,
        "signalState": signal.state,
        "signalStories": stories,
        "signalGeneration": projection.generation if projection else 0,
        "periods": sorted({period for row in rows for period in row["ratios"]}, key=chronological),
        "traces": result.traces,
        "_trace_meta": result.trace_meta,
        "rvHistory": rv_history,
        **(prepared.bands if prepared is not None else _band_fields(deps, principal)),
        **portfolio_data,
    }


def make_coverage_service(deps: LiveDeps) -> tuple[CoverageService, SignalProjectionReader]:
    reader = SignalProjectionReader()
    desk = deps.market_desk

    def prepare(principal: Principal) -> SnapshotBuild:
        # This runs even when the snapshot ring already has the universe for these inputs.
        prepared = _SnapshotInputs(
            _signal_inputs(deps, reader),
            live_market.market_inputs(desk),
            _standing_read(deps.layout, deps.preview or principal.mode == "preview"),
            _band_fields(deps, principal),
        )
        key = build_snapshot_key(deps, principal, reader, prepared=prepared)
        return key, partial(
            build_live_universe,
            deps,
            principal,
            reader,
            prepared=prepared,
            snapshot_key=key,
        )

    watchlist = None if deps.preview else deps.watchlist_store
    owner = None if deps.preview else run_owner_lookup(deps.layout)
    svc = CoverageService(
        ring=SnapshotRing(history_revision_fn=desk.history_revision if desk else None),
        authorizer=CoverageAuthorizer(watchlist, owner),
        key_builder=prepare,
        watchlist_store=watchlist,
        clock=deps.clock,
    )
    if desk is not None:

        def on_purge(revision: int) -> None:
            svc.on_market_history_purged(revision)

        desk.register_on_purge(on_purge)
    return svc, reader
