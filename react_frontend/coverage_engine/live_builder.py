"""Build Coverage snapshots from admitted, locally published data."""

import json
import re
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import localcontext
from functools import partial
from hashlib import sha256
from pathlib import Path
from time import monotonic

from deploy_workflow import http_base, recommendation
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.cp2_scorecard import Scorecard, ScorecardError
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import admission, artifacts, coverage, coverage_market, library_cards, market

from ..coverage_periods import NOT_GROUPED
from . import live_market, profiles, risk_extractors, statements
from .authz import CoverageAuthorizer, Principal
from .live_market import ListedPortfolio, Row, _has_symlink
from .query_engine import _number
from .service import CoverageService, SnapshotBuild
from .service_projections import chronological
from .signal_projection import ProjectionReadResult, SignalProjectionReader, projection_path
from .snapshot_store import SnapshotExpired, SnapshotKey, SnapshotRing

type StandingRead = tuple[str, tuple[ListedPortfolio, ...]]

_PRO_FORMA = re.compile(r"(?<![A-Za-z])PF(?![A-Za-z])|pro[\s-]?forma", re.IGNORECASE)


@dataclass(frozen=True)
class LiveDeps:
    layout: Layout
    market_desk: market.Desk | None = None
    signal_root: Path | None = None
    watchlist_store: WatchlistStore | None = None
    preview: bool = False
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)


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


def _publication(layout: Layout) -> Row:
    if _library_file(layout) is None or (published := admission.published(layout)) is None:
        return {"catalogue": {"real": []}, "workspace": {"runs": {}}, "publicationLoaded": False}
    workspace = published["workspace"]
    outputs = {key: out for key, out in workspace.get("outputs", {}).items() if _valid_output(out)}
    workspace = dict(workspace, outputs=outputs, models=workspace.get("models") or ())
    return admission.admitted(dict(published, workspace=workspace, publicationLoaded=True), layout)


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


def _run_portfolio_revisions(layout: Layout, preview: bool) -> tuple[tuple[str, str], ...]:
    if preview or _has_symlink(reference_portfolio.standing_root(layout), layout.root):
        return ()
    filename = f"{reference_portfolio.KEY}.json"
    return tuple(
        (folder, sha256(raw).hexdigest())
        for folder, store in live_market.run_stores(layout, _publication(layout)["workspace"])
        if (raw := http_base.read_regular(store.root / filename)) is not None
    )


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
    path = _library_file(layout)
    library = http_base.read_regular(path) if path is not None else None
    inputs = prepared.market if prepared is not None else live_market.market_inputs(desk)
    snap = inputs.snapshot
    signal_revision = _signal_revision(signal_inputs.read, signal_inputs.pins)
    store, account = deps.watchlist_store, principal.account
    watchlist = "none"
    preview = deps.preview or principal.mode == "preview"
    if store is not None and account is not None and not preview and not principal.background:
        watchlist = _digest(store.list_for(account))
    standing_revision, _ = (
        prepared.standing if prepared is not None else _standing_read(layout, preview)
    )
    bands = (prepared.bands if prepared is not None else _band_fields(deps, principal))[
        "creditBands"
    ]
    return SnapshotKey(
        library_revision="none" if library is None else sha256(library).hexdigest(),
        market_read_at=snap.read_at if snap else None,
        market_catalog_version=snap.catalog_version if snap else 0,
        market_history_revision=inputs.history_revision,
        market_history_state=inputs.history_state,
        market_book_version=inputs.book_version,
        standing_store_revision=standing_revision,
        run_portfolio_revisions=_run_portfolio_revisions(layout, preview),
        signal_store_revision=signal_revision,
        utc_hour=deps.clock().astimezone(UTC).strftime("%Y-%m-%dT%H"),
        caller_watchlist_revision=watchlist,
        credit_bands_revision=None if bands in (None, market.DEFAULT_BANDS) else _digest(bands),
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
    for period in sorted(data.periods.values(), key=lambda item: item.period_end):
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


def _issuer_row(
    workspace: Row,
    item: tuple[str, Row, Row],
    names: tuple[str, str],
    *,
    preview: bool,
    trace_meta: Row | None = None,
) -> tuple[Row, Row, Scorecard | None]:
    key, run, entry = item
    issuer, name = names
    handoffs, sources = _handoffs(workspace, run, key)
    as_of = entry.get("date") or run.get("asOf")
    data = statements.extract_statements(
        issuer_key=issuer,
        run_folder=run["folder"],
        run_as_of=as_of or "",
        sections=handoffs.get("CP-1"),
    )
    cp1 = _financials(data, trace_meta)
    currencies = {cell.currency for cell in data.cells if cell.currency}
    forecast = statements.check_forecast_eligibility(run_record=run, models=workspace["models"])
    if forecast.suppress_handoff_tables:
        handoffs.pop("CP-2G", None)
    lead = run.get("lead") or coverage._published_lead(workspace, run, key)
    eligibility = profiles.classify_run_state(dict(run, lead=lead), preview=preview)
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
    scorecard_fields, scorecard = _scorecard(handoffs.get("CP-2"))
    risk = _risks(handoffs, as_of)
    trace = _handoff_trace(sources, data, risk)
    row = dict(
        key=issuer,
        name=name,
        runFolder=run["folder"],
        _monitorSources={source["module"]: source["output"] for source in sources},
        runAsOf=as_of,
        pathway=run.get("pathway"),
        runState=eligibility.state,
        runSector=None if run.get("sector") == "Unclassified" else run.get("sector"),
        currency=run.get("currency") or (next(iter(currencies)) if len(currencies) == 1 else None),
        completeness={
            "report": bool(handoffs),
            "forecast": forecast.eligible,
            "creditAssessment": "CP-2" in handoffs,
        },
        cp1=cp1,
        ratios=cp1["ratios"],
        **scorecard_fields,
        **_run_ratings(entry),
        clearanceStatus=profiles.extract_clearance(sections=handoffs.get("CP-5")),
        postureStatus=profiles.extract_posture(sections=handoffs.get("CP-6")),
        runChanges=profiles.extract_run_changes(sections=handoffs.get("CP-8")),
        qualitativeText="\n".join(text for text in passages if text),
        events=events,
        withheldEventCount=withheld_events,
        excludedSourceBearingCount=excluded_sources,
        **risk,
    )
    return row, trace, scorecard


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
            value = _number(cell.get("amount"))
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


def _forecast_series(layout: Layout, run: Row, row: Row, trace_meta: Row) -> None:
    if not row["completeness"]["forecast"]:
        return
    for (_, name), file in artifacts.artifacts(run, layout.runs, run["folder"]).items():
        if name != "forecast_exact.json" or (raw := http_base.read_regular(file)) is None:
            continue
        digest = sha256(raw).hexdigest()
        if digest != artifacts.published_hash(file, name):
            continue
        _forecast_points(
            json.loads(raw), row.get("currency") or "", row["cp1"]["series"], trace_meta, digest
        )
        break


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
    pub = _publication(deps.layout)
    workspace = pub["workspace"]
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
    market_rows, market_only = live_market.market_fields(pub, snap, inputs.pins)
    newest = _latest(pub)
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
    rows, traces, trace_meta = [], {}, {}
    scorecards = {}
    preview = deps.preview or principal.mode == "preview"
    for key, item in newest.items():
        name = raw[key]
        metadata: Row = {}
        row, trace, scorecard = _issuer_row(
            workspace,
            item,
            (key, drawn[name] if name is not None else key),
            preview=preview,
            trace_meta=metadata,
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
        _forecast_series(deps.layout, item[1], row, metadata)
        trace_meta[key] = metadata
        traces[trace_id] = trace
        rows.append(row)
    portfolio_data = {}
    if not preview:
        _, standing = (
            prepared.standing if prepared is not None else _standing_read(deps.layout, False)
        )
        portfolio_data = live_market.portfolio_data(
            standing, live_market.run_stores(deps.layout, workspace), rows, newest, scorecards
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
        "traces": traces,
        "_trace_meta": trace_meta,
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
