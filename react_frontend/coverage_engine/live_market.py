"""Connect admitted issuer identities to local market and portfolio data."""

import logging
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from deploy_vii.inputs.portfolio_export import Cell, read_date
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow import rv_book
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import coverage_market, coverage_portfolios, market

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
            desk.update_pinned_signal_identities(
                pins,
                generation=projection.generation,
                epoch=projection.epoch,
                file_stamp=projection.file_stamp,
                deadline_s=deadline_s,
            )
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


_IDENTITY_PREFIX = {rv_book.IDENTITY_FIGI: "figi", rv_book.IDENTITY_BLOOMBERG_ID: "bbg"}
_INDEX_FIELDS = {
    "Index": "indexName",
    "Index ID": "indexId",
    "Currency": "currency",
    "Avg Price": "avgPrice",
    "YTM": "ytm",
    "3Y DM": "dm3y",
    "OAS": "oas",
    "Z-Spread": "zSpread",
    "Δ1M": "delta1m",
}


def index_statistics(snapshot: market.Snapshot | None) -> list[Row]:
    if snapshot is None or snapshot.book is None:
        return []
    return [
        {
            field: cell.value
            for header, field in _INDEX_FIELDS.items()
            if (cell := row.get(header)) is not None and isinstance(cell.value, (str, Decimal))
        }
        for tab in snapshot.book.tabs
        for block in tab.index_statistics
        for row in block.rows
        if (name := row.get("Index")) is not None
        and isinstance(name.value, str)
        and name.value.strip()
    ]


def tranche_keys(
    rows: Sequence[rv_book.RvRow],
) -> dict[tuple[str, int], tuple[str, str, str | None]]:
    """Each book row's (key, identity kind, reason), never keyed by tab and line (spec 3.1.4).

    A unique FIGI or Bloomberg ID gives `figi:` / `bbg:`; an unresolved row keeps rv_book's
    `ephemeral:` key. A row whose ID conflicts, or repeats a durable key within the book, has no
    durable key: it is keyed `id_conflict:<n>` by its place in the book, which exists only to tell
    the row apart within this snapshot."""
    keyed = []
    for ordinal, (row, identity) in enumerate(
        zip(rows, rv_book.assign_tranche_identities(rows), strict=True)
    ):
        prefix = _IDENTITY_PREFIX.get(identity.kind)
        if identity.key is None:
            key = f"{identity.kind}:{ordinal}"
        else:
            key = f"{prefix}:{identity.key}" if prefix else identity.key
        keyed.append((row, key, identity))
    counts = Counter(key for _, key, _ in keyed)
    result: dict[tuple[str, int], tuple[str, str, str | None]] = {}
    for ordinal, (row, key, identity) in enumerate(keyed):
        if counts[key] > 1:
            # The same durable key on several rows would let one overwrite the others.
            result[row.tab, row.line] = (
                f"{rv_book.IDENTITY_ID_CONFLICT}:{ordinal}",
                rv_book.IDENTITY_ID_CONFLICT,
                f"The identifier {key} repeats within this snapshot; supply a unique identifier",
            )
        else:
            result[row.tab, row.line] = (key, identity.kind, identity.reason)
    return result


def agency_ratings(items: list[Row]) -> list[Row]:
    out = [{**r, "watch": r.get("watch")} for r in items]
    for r in out:
        r["symbol"] = r.pop("rating").strip().removesuffix(r["watch"] or "").strip()
    return out


def market_fields(
    pub: Row, snap: market.Snapshot | None, pins: tuple[MarketIssuer, ...]
) -> dict[str, Row]:
    if snap is None or snap.book is None:
        return {}
    rows = query_engine.rv_book_instruments(snap.book, mapping=snap.mapping)
    instruments = {(row["tab"], row["line"]): row for row in rows}
    identities = tranche_keys(snap.book.rows())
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
            leg["key"], leg["identity"], reason = identities[raw.tab, raw.line]
            if reason:
                leg["identityReason"] = reason
            leg["ratingBucket"] = instrument["compositeBucket"]
            leg["ratingRank"] = profiles.rating_rank("S&P", rating)
            leg["rv"]["tenor_bucket"] = instrument["tenor"]
            if (text := instrument["maturity"]["text"]) and (due := read_date(Cell(text.strip()))):
                leg["rv"]["maturity_year"] = due.year
            watches = {"*+": "Watch positive", "*-": "Watch negative", "*": "Watch"}
            if marks := tuple(
                watches[a["watch"]] for a in instrument["ratings"] if a.get("watch") in watches
            ):
                leg["ratingOutlookWatch"] = marks
            leg["maturity"] = instrument["maturity"]
            leg["currency"] = coverage_market._text_of(raw, "Currency").upper() or None
            leg["assetClass"] = coverage_market._text_of(raw, "Asset Class") or None
            leg["sizeUnit"] = (
                "USD millions" if instrument["size"].get("unit", "").casefold() == "$mn" else None
            )
            leg.update(composite=rating, ratings=agency_ratings(instrument["ratings"]))
            legs.append(leg)
            rated.append((leg, order))
        if legs:
            representative = coverage_market._senior(rated) or legs[0]
            excluded = {
                "key",
                "tab",
                "line",
                "tabKind",
                "identity",
                "identityReason",
                "currency",
                "assetClass",
            }
            if representative["ratingRank"] is None:
                excluded.update(("ratingBucket", "ratingRank", "composite", "ratings"))
            fields[key] = {k: v for k, v in representative.items() if k not in excluded}
            if representative["identity"] in _IDENTITY_PREFIX:
                fields[key]["_representativeTranche"] = representative["key"]
            fields[key]["tranches"] = legs
    return fields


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
