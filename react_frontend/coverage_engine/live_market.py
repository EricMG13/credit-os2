"""Connect admitted issuer identities to local market and portfolio data."""

from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import suppress
from dataclasses import asdict
from itertools import zip_longest
from pathlib import Path
from typing import Any

from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow import rv_book
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, standing_portfolios, submissions
from react_frontend import coverage_market, market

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
            for field in ("maturity", "assetClass"):
                if field in instrument:
                    leg[field] = instrument[field]
            legs.append(leg)
            rated.append((dict(leg, composite=rating), order))
        if legs:
            representative = coverage_market._senior(rated) or legs[0]
            excluded = {"key", "composite", "tab", "line", "tabKind", "identity", "identityReason"}
            fields[key] = {k: v for k, v in representative.items() if k not in excluded}
            if representative["identity"] in _IDENTITY_PREFIX:
                fields[key]["_representativeTranche"] = representative["key"]
            fields[key]["tranches"] = legs
    return fields


def _claims(
    positions: tuple[portfolios.Position, ...], rows: list[Row], newest: dict[str, IssuerRun]
) -> dict[int, set[str]]:
    claims: dict[int, set[str]] = {}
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
        pairs = zip_longest(
            (v for v in names if isinstance(v, str)),
            (v for v in ids if isinstance(v, str)),
            fillvalue="",
        )
        for name, identifier in pairs:
            for match in portfolios._matches(positions, name, identifier)[0]:
                claims.setdefault(match.row, set()).add(key)
    return claims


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
    for store, item in entries:
        key, scope, folder = item["key"], item["portfolioScope"], item.get("runFolder", "")
        claims: dict[int, set[str]] = {}
        # An unreadable set already has an error in its listing and confers no membership.
        with suppress(portfolios.StoreError):
            claims = _claims(store.load(key).positions, rows, newest)
        item["ambiguousPositions"] = sum(len(owners) > 1 for owners in claims.values())
        unique = {issuer for owners in claims.values() if len(owners) == 1 for issuer in owners}
        members[scope, folder, key] = sorted(unique)
    return {
        "portfolios": [item for _, item in entries],
        "recReferences": [dict(item, kind=item["portfolioScope"]) for _, item in entries],
        "portfolioMembers": members,
    }
