"""Connect admitted issuer identities to local market and portfolio data."""

import logging
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection
from typing import Any

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow import rv_book
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import coverage_market, coverage_portfolios, market, market_history

from . import profiles, query_engine
from .signal_projection import ProjectionReadResult

type Row = dict[str, Any]
type IssuerRun = tuple[str, Row, Row]


def _has_symlink(path: Path, stop_at: Path) -> bool:
    return path != stop_at and (_has_symlink(path.parent, stop_at) or path.is_symlink())


def pinned_identities(
    signal: ProjectionReadResult, desk: market.Desk | None, deadline_s: float
) -> tuple[MarketIssuer, ...]:
    if signal.state in {"ok", "empty"} and (projection := signal.projection) is not None:
        identities = {
            (link.library_key, link.name, link.cik): MarketIssuer(
                link.library_key, link.name, link.cik, aliases=link.aliases
            )
            for link in projection.linked_identities
        }
        pins = tuple(identities[key] for key in sorted(identities))
        if desk is not None:
            desk.update_pinned_signal_identities(pins, generation=projection.generation)
            return desk.pinned_signal_identities(deadline_s=0.0)
        return pins
    return desk.pinned_signal_identities(deadline_s=deadline_s) if desk is not None else ()


def run_stores(layout: Layout, workspace: Row) -> Iterator[tuple[str, portfolios.Store]]:
    folders = {record["folder"] for record in workspace["runs"].values()}
    for folder in filter(submissions._valid_run_id, sorted(folders)):
        store = reference_portfolio.run_store(layout, folder)
        if _has_symlink(store.root, layout.root):
            continue
        keys = store.keys()
        if reference_portfolio.KEY in keys:
            yield folder, store


def agency_ratings(items: list[Row]) -> list[Row]:
    out = [{**r, "watch": r.get("watch")} for r in items]
    for r in out:
        r["symbol"] = r.pop("rating").strip().removesuffix(r["watch"] or "").strip()
    return out


def market_fields(
    pub: Row, snap: market.Snapshot | None, pins: tuple[MarketIssuer, ...]
) -> tuple[dict[str, Row], int]:
    if snap is None or snap.book is None:
        return {}, 0
    rows = query_engine.rv_book_instruments(snap.book, mapping=snap.mapping)
    instruments = {(row["tab"], row["line"]): row for row in rows}
    match = coverage_market._match(snap, market.issuer_identities(pub, None, pinned=pins))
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
            due = leg["rv"].get("Maturity")
            leg["rv"]["tenor_bucket"] = instrument["tenor"] if isinstance(due, date) else None
            instrument["maturity"]["value"] = due.isoformat() if isinstance(due, date) else None
            if isinstance(due, date):
                leg["rv"]["maturity_year"] = due.year
            if unit := instrument["size"].get("unit"):
                leg["rv"]["size_unit"] = unit
            watches = {"*+": "Watch positive", "*-": "Watch negative", "*": "Watch"}
            if marks := tuple(
                watches[a["watch"]] for a in instrument["ratings"] if a.get("watch") in watches
            ):
                leg["ratingOutlookWatch"] = marks
            for field in ("maturity", "assetClass"):
                if field in instrument:
                    leg[field] = instrument[field]
            leg.update(composite=rating, ratings=agency_ratings(instrument["ratings"]))
            legs.append(leg)
            rated.append((leg, order))
        if legs:
            representative = coverage_market._senior(rated) or legs[0]
            excluded = {"key", "tab", "line", "tabKind"}
            if representative["ratingRank"] is None:
                excluded.update(("ratingBucket", "ratingRank", "composite", "ratings"))
            fields[key] = {k: v for k, v in representative.items() if k not in excluded}
            fields[key]["tranches"] = legs
    return fields, len(match.unmatched_borrowers) if match else 0


def _portfolio_issuers(
    rows: list[Row], newest: dict[str, IssuerRun]
) -> list[tuple[str, list[str], list[str]]]:
    issuers = []
    for row in rows:
        key = row["key"]
        _, run, entry = newest[key]
        raw = entry.get("name") or run.get("issuerName") or run.get("issuer") or ""
        terms = run.get("issuerTerms")
        names = {raw, profiles.drawn_display_names([raw])[raw]}
        if isinstance(terms, (list, tuple)):
            names.update(term for term in terms if isinstance(term, str))
        codes = ("FIGI", "CUSIP", "ISIN", "SEDOL", "Identifier", "Bloomberg")
        ids = {leg["rv"].get(code) for leg in row["tranches"] for code in codes}
        ids.add(entry.get("ticker"))
        issuers.append((key, sorted(names), sorted(v for v in ids if isinstance(v, str))))
    return issuers


_LIMIT_WIRE_KEYS = {"current_exposure": "currentExposure", "observed_status": "observedStatus"}


def _summary_wire(summary: coverage_portfolios.PortfolioSummary) -> Row:
    return {
        "heldPositions": summary.held_positions,
        "matchedPositions": summary.matched_positions,
        "pricedPositions": summary.priced_positions,
        "weightedPositions": summary.weighted_positions,
        "partialWeight": summary.partial_weight,
        "mixedCurrency": summary.mixed_currency,
        "weightLabel": summary.weight_label,
        "complianceCounts": summary.compliance_counts,
        "limits": [
            {_LIMIT_WIRE_KEYS.get(key, key): value for key, value in asdict(limit).items()}
            for limit in summary.limits
        ],
        "uncoveredHoldings": [
            {"row": p.row, "borrower": p.borrower, "identifiers": p.identifiers, "weight": p.weight}
            for p in summary.uncovered_positions
        ],
    }


def portfolio_data(
    layout: Layout, workspace: Row, rows: list[Row], newest: dict[str, IssuerRun]
) -> Row:
    standing = portfolios.Store(reference_portfolio.standing_root(layout))
    listed = (
        []
        if _has_symlink(standing.root, layout.root)
        else standing_portfolios.listing(layout)["portfolios"]
    )
    entries = [(standing, dict(item, portfolioScope="standing")) for item in listed]
    for folder, store in run_stores(layout, workspace):
        item = asdict(portfolios._summary(store, reference_portfolio.KEY, "run"))
        entries.append((store, dict(item, portfolioScope="run", runFolder=folder)))
    members: dict[tuple[str, str, str], list[str]] = {}
    summaries: dict[tuple[str, str, str], Row] = {}
    issuers = _portfolio_issuers(rows, newest)
    for store, item in entries:
        key, scope, folder = item["key"], item["portfolioScope"], item.get("runFolder", "")
        identity = scope, folder, key
        members[identity] = []
        item["ambiguousPositions"] = 0
        if item["positions"] is None:
            continue
        try:
            portfolio = store.load(key)
        except portfolios.StoreError:
            logging.getLogger(__name__).warning(
                "Coverage portfolio became unreadable after listing."
            )
            item["error"] = "Stored portfolio could not be read."
            continue
        summary = coverage_portfolios.summarize_portfolio(
            portfolio, issuers, scope=scope, run_folder=folder or None
        )
        item["ambiguousPositions"] = len(summary.ambiguous_positions)
        members[identity] = sorted(summary.holdings)
        summaries[identity] = _summary_wire(summary)
    return {
        "portfolios": [item for _, item in entries],
        "recReferences": [dict(item, kind=item["portfolioScope"]) for _, item in entries],
        "portfolioMembers": members,
        "portfolioSummaries": summaries,
    }


_RV_MEASURES = {"Mid 3Y DM": "bps", "Mid YTM": "%", "OAS": "bps", "Z-Spread": "bps", "Bid": "pts"}
_INDEX_MEASURES = {"3Y DM": "bps", "YTM": "%", "Avg Price": "pts"}


type RvOwners = dict[str, tuple[str, str, str]]
_RV_WARNING = "Ambiguous RV instrument history rows were withheld."


def _stored_series(db: Connection, owners: RvOwners) -> dict[str, list[Row]]:
    db.execute("BEGIN")
    sql = "SELECT series_key, index_name FROM rv_history_indices ORDER BY workbook_as_of_date"
    labels = dict(db.execute(sql))
    counts: Counter[str] = Counter()
    for key, (entity, name, _) in sorted(owners.items()):
        counts[entity] += 1
        labels[key] = f"{name} · Tranche {counts[entity]}"

    def record(
        key: str, measure: str, unit: str, points: tuple[market_history.IndexPoint, ...]
    ) -> Row:
        entity, _, instrument = owners.get(key, ("", "", ""))
        label = f"{labels[key]} · {measure}"
        identity = sha256(key.encode()).hexdigest()[:24]
        dates = [
            {
                "date": p.as_of.isoformat(),
                "value": p.value,
                "dateSource": p.date_source,
                "currency": p.currency,
            }
            for p in points
        ]
        leg = {"entity": entity, "instrumentId": instrument}
        return dict(leg, id=f"{measure}:{identity}", label=label, unit=unit, points=dates)

    indices: list[Row] = []
    for measure, unit in _INDEX_MEASURES.items():
        index = market_history.index_series(db, measure=measure)
        indices.extend(record(key, measure, unit, points) for key, points in index.series.items())
        if index.conflicts:
            indices.append({"entity": "", "warning": "Ambiguous index history rows were withheld."})
    result = {"Index Statistics": indices}
    for measure, unit in _RV_MEASURES.items():
        conflicts: set[str] = set()
        series = market_history.instrument_series(
            db, measure=measure, tranche_keys=tuple(owners), conflicts=conflicts
        )
        result[measure] = [record(key, measure, unit, points) for key, points in series.items()]
        result[measure].extend(
            {"entity": owners[key][0], "instrumentId": owners[key][2], "warning": _RV_WARNING}
            for key in conflicts
        )
    return result


def retained_series(
    desk: market.Desk | None, snap: market.Snapshot | None, rows: list[Row]
) -> dict[str, list[Row]]:
    if desk is None or snap is None or snap.book is None:
        return {}
    book = snap.book.rows()
    prefixes = {rv_book.IDENTITY_FIGI: "figi", rv_book.IDENTITY_BLOOMBERG_ID: "bbg"}
    identities = {
        (row.tab, row.line): identity
        for row, identity in zip(book, rv_book.assign_tranche_identities(book), strict=True)
    }
    owners: RvOwners = {}
    conflicts = []
    legs = ((row, leg) for row in rows for leg in row["tranches"])
    for row, leg in legs:
        identity = identities[leg["tab"], leg["line"]]
        owner = row["key"], row["name"], leg["key"]
        if prefix := prefixes.get(identity.kind):
            owners[f"{prefix}:{identity.key}"] = owner
        elif identity.kind == rv_book.IDENTITY_ID_CONFLICT:
            conflicts.append({"entity": owner[0], "instrumentId": owner[2], "warning": _RV_WARNING})
    result = desk.query_history(lambda db: _stored_series(db, owners)) or {}
    for measure in _RV_MEASURES:
        result.setdefault(measure, []).extend(conflicts)
    return result
