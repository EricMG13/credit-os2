"""Build Coverage snapshots from admitted, locally published data."""

import json
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import Any

from deploy_workflow import http_base
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import admission, coverage, coverage_market, library_cards, market

from . import profiles, query_engine, risk_extractors, statements
from .authz import CoverageAuthorizer, Principal
from .service import CoverageService
from .signal_projection import ProjectionReadResult, SignalProjectionReader, projection_path
from .snapshot_store import SnapshotKey, SnapshotRing

type Row = dict[str, Any]


@dataclass(frozen=True)
class LiveDeps:
    layout: Layout
    market_desk: market.Desk | None = None
    signal_root: Path | None = None
    watchlist_store: WatchlistStore | None = None
    preview: bool = False
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)


def run_owner_lookup(layout: Layout) -> Callable[[str], int | None]:
    def lookup(run_folder: str) -> int | None:
        if not submissions._valid_run_id(run_folder):
            return None
        records, unreadable = runs.load_readable(layout)
        key = runs.name_key(run_folder)
        if any(runs.name_key(Path(name).stem) == key for name in unreadable):
            return None
        return next((record.account_id for record in records if record.id == run_folder), None)

    return lookup


def _publication(layout: Layout) -> Row:
    if (published := admission.published(layout)) is not None:
        return admission.admitted(published, layout)
    return {"catalogue": {"real": []}, "workspace": {"runs": {}}}


def _digest(value: object) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _signal(deps: LiveDeps, reader: SignalProjectionReader) -> ProjectionReadResult:
    root = deps.signal_root
    path = root if root and root.suffix == ".json" else projection_path(root or deps.layout.root)
    return reader.read(path, enabled=root is not None)


def _run_stores(layout: Layout, workspace: Row) -> Iterator[tuple[str, portfolios.Store]]:
    folders = {record["folder"] for record in workspace["runs"].values()}
    for folder in filter(submissions._valid_run_id, sorted(folders)):
        store = reference_portfolio.run_store(layout, folder)
        keys = store.keys()
        if reference_portfolio.KEY in keys:
            yield folder, store


def build_snapshot_key(
    deps: LiveDeps, principal: Principal, reader: SignalProjectionReader
) -> SnapshotKey:
    layout, desk = deps.layout, deps.market_desk
    library = http_base.read_regular(layout.engine / "library" / "data.js")
    snap = desk.snapshot() if desk is not None else None
    standing_revision = "none"
    if reference_portfolio.standing_root(layout).is_dir():
        standing_revision = _digest(standing_portfolios.listing(layout))
    signal = _signal(deps, reader)
    generation = signal.projection.generation if signal.projection else 0
    signal_revision = "disabled" if deps.signal_root is None else f"{signal.state}:{generation}"
    store, account = deps.watchlist_store, principal.account
    watchlist = "none"
    preview = deps.preview or principal.mode == "preview"
    if store is not None and account is not None and not preview:
        watchlist = _digest(store.list_for(account))
    filename = f"{reference_portfolio.KEY}.json"
    revisions = tuple(
        (folder, sha256(raw).hexdigest())
        for folder, store in _run_stores(layout, _publication(layout)["workspace"])
        if (raw := http_base.read_regular(store.root / filename)) is not None
    )
    return SnapshotKey(
        library_revision="none" if library is None else sha256(library).hexdigest(),
        market_read_at=snap.read_at if snap else None,
        market_catalog_version=snap.catalog_version if snap else 0,
        market_history_revision=desk.history_revision() if desk is not None else 0,
        standing_store_revision=standing_revision,
        run_portfolio_revisions=revisions,
        signal_store_revision=signal_revision,
        utc_hour=deps.clock().astimezone(UTC).strftime("%Y-%m-%dT%H"),
        caller_watchlist_revision=watchlist,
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
        if output is None or output.get("parseError"):
            continue
        digest = output["sha256"]
        if (content := handoffs.get(digest)) and not library_cards._blocked(output, content):
            sections[code] = content
            sources.append({"module": code, "output": output["id"], "sha256": digest})
    return sections, sources


def _financials(data: statements.StatementExtraction) -> Row:
    ratios: dict[str, Row] = {}
    series: dict[str, list[Row]] = {metric: [] for metric in statements._RATIOS}
    for period in sorted(data.periods.values(), key=lambda item: item.period_end):
        key = f"{period.period_kind}:{period.calendar_quarter}"
        values = ratios.setdefault(key, {})
        for metric, points in series.items():
            point = asdict(data.ratio(metric, period.label))
            values[metric] = point
            points.append(dict(point, period=key))
    return {"ratio": next(reversed(ratios.values()), {}), "ratios": ratios, "series": series}


def _risks(handoffs: dict[str, list[Row]], as_of: str | None) -> Row:
    covenant = "CP-4A" if "CP-4A" in handoffs else "CP-4"
    dated = date.fromisoformat(as_of) if as_of and "CP-1" in handoffs else None
    maturities = partial(risk_extractors.extract_maturities_and_liquidity, as_of=dated)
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


def _issuer_row(
    workspace: Row, item: tuple[str, Row, Row], names: tuple[str, str], *, preview: bool
) -> tuple[Row, Row]:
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
    cp1 = _financials(data)
    currencies = {cell.currency for cell in data.cells if cell.currency}
    forecast = statements.check_forecast_eligibility(
        run_record=run, models=workspace.get("models", ())
    )
    if forecast.suppress_handoff_tables:
        handoffs.pop("CP-2G", None)
    score = profiles.extract_scorecard(sections=handoffs.get("CP-2"))
    lead = run.get("lead") or coverage._published_lead(workspace, run, key)
    eligibility = profiles.classify_run_state(dict(run, lead=lead), preview=preview)
    passages = []
    for code, content in handoffs.items():
        view = profiles.extract_reader_projection(module_code=code, sections=content)
        passages += [view.bottom_line, *view.key_findings, *view.contrary_evidence]
        passages += [*view.limitations, *view.committee_challenge]
    row = dict(
        key=issuer,
        name=name,
        runFolder=run["folder"],
        runAsOf=as_of,
        pathway=run.get("pathway"),
        runState=eligibility.state,
        runSector=run.get("sector"),
        currency=run.get("currency") or (next(iter(currencies)) if len(currencies) == 1 else None),
        completeness={"report": bool(handoffs), "forecast": forecast.eligible},
        cp1=cp1,
        ratios=cp1["ratios"],
        factors=score.factors,
        assessments=score.assessments,
        clearanceStatus=profiles.extract_clearance(sections=handoffs.get("CP-5")),
        postureStatus=profiles.extract_posture(sections=handoffs.get("CP-6")),
        runChanges=profiles.extract_run_changes(sections=handoffs.get("CP-8")),
        qualitativeText="\n".join(text for text in passages if text),
        **_risks(handoffs, as_of),
    )
    return row, {
        "formula": "Published handoffs",
        "scope": {"kind": "all"},
        "recommendationReference": {"kind": "none"},
        "operands": sources + [asdict(cell) for cell in data.cells],
    }


def _market_fields(pub: Row, snap: market.Snapshot | None) -> dict[str, Row]:
    if snap is None or snap.book is None:
        return {}
    rows = query_engine.rv_book_instruments(snap.book, mapping=snap.mapping)
    instruments = {(row["tab"], row["line"]): row for row in rows}
    match = coverage_market._match(snap, market.issuer_identities(pub, None))
    tabs = {tab.tab: tab for tab in snap.book.issuer_tabs()}
    names = market.figi_borrower_names(snap.book.issuer_rows())
    fields = {}
    for key, found in match.issuers.items() if match else ():
        legs, rated = [], []
        for raw in found.rows:
            leg = instruments[raw.tab, raw.line]
            instrument, order = coverage_market._instrument(key, raw, tabs[raw.tab], snap, names)
            rating = instrument["composite"]
            leg["key"] = f"{key}:{raw.tab}:{raw.line}"
            leg["ratingBucket"] = instrument["compositeBucket"]
            leg["ratingRank"] = profiles.rating_rank("S&P", rating)
            legs.append(leg)
            rated.append((dict(leg, composite=rating), order))
        if legs:
            representative = coverage_market._senior(rated) or legs[0]
            excluded = {"key", "composite", "tab", "line", "tabKind"}
            fields[key] = {k: v for k, v in representative.items() if k not in excluded}
            fields[key]["tranches"] = legs
    return fields


def _portfolio_data(layout: Layout, workspace: Row, rows: list[Row]) -> Row:
    standing = portfolios.Store(reference_portfolio.standing_root(layout))
    listed = standing_portfolios.listing(layout)["portfolios"]
    entries = [(standing, dict(item, portfolioScope="standing")) for item in listed]
    for folder, store in _run_stores(layout, workspace):
        item = asdict(portfolios._summary(store, reference_portfolio.KEY, "run"))
        entries.append((store, dict(item, portfolioScope="run", runFolder=folder)))
    members: dict[tuple[str, str, str], list[str]] = {}
    for store, item in entries:
        key, scope, folder = item["key"], item["portfolioScope"], item.get("runFolder", "")
        claims: dict[int, set[str]] = {}
        # An unreadable set already has an error in its listing and confers no membership.
        with suppress(portfolios.StoreError):
            positions = store.load(key).positions
            for row in rows:
                codes = ("FIGI", "CUSIP", "ISIN", "SEDOL", "Identifier", "Bloomberg")
                ids = {leg["rv"].get(code) for leg in row["tranches"] for code in codes}
                for value in {item for item in ids if isinstance(item, str)} or {""}:
                    for match in portfolios._matches(positions, row["name"], value)[0]:
                        claims.setdefault(match.row, set()).add(row["key"])
        item["ambiguousPositions"] = sum(len(owners) > 1 for owners in claims.values())
        unique = {issuer for owners in claims.values() if len(owners) == 1 for issuer in owners}
        members[scope, folder, key] = sorted(unique)
    return {
        "portfolios": [item for _, item in entries],
        "recReferences": [dict(item, kind=item["portfolioScope"]) for _, item in entries],
        "portfolioMembers": members,
    }


def build_live_universe(
    deps: LiveDeps, principal: Principal, reader: SignalProjectionReader
) -> Row:
    pub = _publication(deps.layout)
    workspace = pub["workspace"]
    signal = _signal(deps, reader)
    projection = signal.projection
    stories = dict(projection.news_by_library_key) if projection else {}
    snap = deps.market_desk.snapshot() if deps.market_desk else None
    market_rows = _market_fields(pub, snap)
    newest = _latest(pub)
    raw = {k: entry.get("name") or run.get("issuer") or k for k, (_, run, entry) in newest.items()}
    drawn = profiles.drawn_display_names(list(raw.values()))
    rows, traces = [], {}
    preview = deps.preview or principal.mode == "preview"
    for key, item in newest.items():
        row, trace = _issuer_row(workspace, item, (key, drawn[raw[key]]), preview=preview)
        row["completeness"].update(
            market=key in market_rows,
            signal=bool(stories.get(key)),
            covenants=bool(row.get("covenants", {}).get("tests")),
        )
        row.update(traceId=f"issuer:{key}", **market_rows.get(key, {"tranches": []}))
        traces[row["traceId"]] = trace
        rows.append(row)
    return {
        "universe": rows,
        "rvLoaded": bool(snap and snap.book),
        "signalState": signal.state,
        "signalStories": stories,
        "signalGeneration": projection.generation if projection else 0,
        "periods": sorted({period for row in rows for period in row["ratios"]}),
        "traces": traces,
        **_portfolio_data(deps.layout, workspace, rows),
    }


def make_coverage_service(deps: LiveDeps) -> tuple[CoverageService, SignalProjectionReader]:
    reader = SignalProjectionReader()
    desk = deps.market_desk
    svc = CoverageService(
        ring=SnapshotRing(history_revision_fn=desk.history_revision if desk else (lambda: 0)),
        authorizer=CoverageAuthorizer(deps.watchlist_store, run_owner_lookup(deps.layout)),
        key_builder=partial(build_snapshot_key, deps, reader=reader),
        universe_builder=partial(build_live_universe, deps, reader=reader),
        watchlist_store=None if deps.preview else deps.watchlist_store,
        clock=deps.clock,
    )
    if desk is not None:

        def on_purge(revision: int) -> None:
            svc.on_market_history_purged(revision)

        desk.register_on_purge(on_purge)
    return svc, reader
