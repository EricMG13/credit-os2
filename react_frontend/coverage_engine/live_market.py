"""Connect admitted issuer identities to local market and portfolio data."""

import sqlite3
from calendar import monthrange
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from deploy_vii.inputs.portfolio_export import EXACT, Cell, read_date
from deploy_workflow import http_base, recommendation, rv_book
from deploy_workflow import reference_portfolios as portfolios
from deploy_workflow.coverage_vocabulary import DURABLE_TRANCHE_PREFIXES
from deploy_workflow.cp2_scorecard import Scorecard
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.run_start import reference_portfolio, submissions
from react_frontend import coverage_market, coverage_portfolios, market, market_history

from . import profiles, query_engine
from .signal_projection import ProjectionReadResult
from .snapshot_store import SnapshotExpired

type Row = dict[str, Any]
type IssuerRun = tuple[str, Row, Row]
type ListedPortfolio = tuple[Row, portfolios.Portfolio | None]


type HistoryState = tuple[bool, int, str | None, str | None]
type MarketHeader = tuple[str | None, int, int, int, HistoryState]


class MarketGenerationChanged(Exception):
    pass


@dataclass(frozen=True)
class MarketInputs:
    snapshot: market.Snapshot | None
    header: MarketHeader | None

    @property
    def book_version(self) -> int:
        return self.header[2] if self.header else 0

    @property
    def history_revision(self) -> int:
        return self.header[3] if self.header else 0

    @property
    def history_state(self) -> HistoryState | None:
        return self.header[4] if self.header else None


def _history_header(db: sqlite3.Connection) -> MarketHeader:
    # The connection is read-only. Keep subsequent history reads in this same transaction.
    db.execute("BEGIN")
    active = db.execute(
        "SELECT book_read_at, catalog_version, book_version FROM state WHERE id=1"
    ).fetchone()
    if active is None:
        raise sqlite3.DatabaseError("The market store active generation is missing.")
    status = market_history.history_status(db)
    state: HistoryState = (
        status["retain"],
        status["snapshot_count"],
        status["earliest_date"],
        status["latest_date"],
    )
    return active[0], active[1], active[2], status["revision"], state


def market_inputs(desk: market.Desk | None) -> MarketInputs:
    if desk is None:
        return MarketInputs(None, None)
    for _ in range(3):
        http_base.check_deadline()
        before = desk.query_history(_history_header, timeout=0.25)
        snapshot = desk.snapshot()
        after = desk.query_history(_history_header, timeout=0.25)
        if before == after and (
            not after or after[:2] == (snapshot.read_at, snapshot.catalog_version)
        ):
            return MarketInputs(snapshot, after)
    raise SnapshotExpired("", "")


def _previous_month(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _stored_deltas(db: sqlite3.Connection, day: date, key: str, as_of: date | None) -> Row:
    options: tuple[tuple[str, str, date | None, int, Literal["rolling", "run_as_of"]], ...] = (
        ("dm1W", "Mid 3Y DM", day - timedelta(days=7), 4, "rolling"),
        ("dm1M", "Mid 3Y DM", _previous_month(day, 1), 7, "rolling"),
        ("oas1M", "OAS", _previous_month(day, 1), 7, "rolling"),
        ("dmSinceAsOf", "Mid 3Y DM", as_of, 7, "run_as_of"),
    )
    return {
        name: market_history.stored_delta(
            db,
            tranche_key=key,
            measure=measure,
            latest_date=day,
            target_date=target,
            window_days=width,
            purpose=purpose,
        )
        for name, measure, target, width, purpose in options
        if target is not None and target <= day
    }


def _history_rows(db: sqlite3.Connection, rows: list[Row], day: date) -> Row:
    claims: dict[str, set[str]] = {}
    for row in rows:
        for leg in row.get("tranches", ()):
            if leg.get("identity") in DURABLE_TRANCHE_PREFIXES:
                claims.setdefault(leg["key"], set()).add(row["key"])
    identities = {key: next(iter(owners)) for key, owners in claims.items() if len(owners) == 1}
    deltas = {}
    for row in rows:
        http_base.check_deadline()
        key = row.get("_representativeTranche")
        if key and identities.get(key) == row["key"]:
            raw = row.get("runAsOf")
            try:
                as_of = date.fromisoformat(raw) if isinstance(raw, str) else None
            except ValueError:
                as_of = None
            deltas[row["key"]] = {"tranche": key, "values": _stored_deltas(db, day, key, as_of)}
    targets = {
        label: _previous_month(day, months)
        for label, months in (("1M", 1), ("3M", 3), ("6M", 6), ("1Y", 12))
    }
    earliest = targets["1Y"] - timedelta(days=7)
    return {
        "latestDate": day,
        "targets": targets,
        "identities": identities,
        "deltas": deltas,
        "ratings": market_history.rating_observations(db, tuple(identities), earliest, day),
    }


def capture_history(desk: market.Desk | None, inputs: MarketInputs, rows: list[Row]) -> Row:
    if desk is None:
        return {}
    state, snap = inputs.history_state, inputs.snapshot

    def read(db: sqlite3.Connection) -> Row:
        if _history_header(db) != inputs.header:
            raise MarketGenerationChanged
        if state is None:
            return {}
        retain, count, _, _ = state
        day = (
            (snap.book.workbook_as_of_date or snap.book.read_at.astimezone(UTC).date())
            if snap and snap.book
            else None
        )
        result: Row = {"historyRetained": retain, "snapshotCount": count}
        if retain and day is not None and snap is not None and snap.book is not None:
            if count >= 2:
                result.update(_history_rows(db, rows, day))
            if count:
                result["rvHistory"] = retained_series(db, snap.book, rows)
        return result

    data = desk.query_history(read, timeout=0.25)
    if data is None and state is not None:
        raise MarketGenerationChanged
    return data or {}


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
    yield from run_stores_for_folders(layout, (row["folder"] for row in workspace["runs"].values()))


def run_stores_for_folders(
    layout: Layout, folders: Iterable[str]
) -> Iterator[tuple[str, portfolios.Store]]:
    runs_root = reference_portfolio.standing_root(layout) / "runs"
    runs_root_ok: bool | None = None
    for folder in filter(submissions._valid_run_id, sorted(set(folders))):
        store = reference_portfolio.run_store(layout, folder)
        if store.root.parent == runs_root:
            if runs_root_ok is None:
                runs_root_ok = runs_root.is_dir(follow_symlinks=False) and not _has_symlink(
                    runs_root, layout.root
                )
            if not runs_root_ok or store.root.is_symlink():
                continue
        elif _has_symlink(store.root, layout.root):
            continue
        keys = store.keys()
        if reference_portfolio.KEY in keys:
            yield folder, store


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
        prefix = DURABLE_TRANCHE_PREFIXES.get(identity.kind)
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
) -> tuple[dict[str, Row], int]:
    if snap is None or snap.book is None:
        return {}, 0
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
            dm = raw.values.get("Mid 3Y DM")
            if raw.mid_3y_dm_non_percent and dm is not None:
                leg["_recommendationLevelBp"] = dm.value
            if instrument["tenor"] is not None:
                leg["rv"]["tenor_bucket"] = instrument["tenor"]
            due = leg["rv"].get("Maturity")
            instrument["maturity"]["value"] = due.isoformat() if isinstance(due, date) else None
            if (text := instrument["maturity"]["text"]) and (
                dated := read_date(Cell(text.strip()))
            ):
                leg["rv"]["maturity_year"] = dated.year
            if unit := instrument["size"].get("unit"):
                leg["rv"]["size_unit"] = unit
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
                "_recommendationLevelBp",
            }
            if representative["ratingRank"] is None:
                excluded.update(("ratingBucket", "ratingRank", "composite", "ratings"))
            fields[key] = {k: v for k, v in representative.items() if k not in excluded}
            fields[key]["_marketSource"] = {
                "tab": representative["tab"],
                "line": representative["line"],
                "day": (snap.book.workbook_as_of_date or snap.book.read_at.astimezone(UTC).date()),
                "rated": representative["ratingRank"] is not None,
            }
            if representative["identity"] in DURABLE_TRANCHE_PREFIXES:
                fields[key]["_representativeTranche"] = representative["key"]
            fields[key]["tranches"] = legs
    return fields, len(match.unmatched_borrowers) if match else 0


def _portfolio_issuers(
    rows: list[Row], newest: dict[str, IssuerRun]
) -> list[tuple[str, list[str], list[str]]]:
    issuers = []
    for row in rows:
        key = row["key"]
        _, run, entry = newest[key]
        raw = next(
            (
                name
                for name in (entry.get("name"), run.get("issuerName"), run.get("issuer"))
                if profiles.has_display_name(name)
            ),
            None,
        )
        terms = run.get("issuerTerms")
        names = {raw, profiles.drawn_display_names([raw])[raw]} if raw is not None else set()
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


def _price(values: Row) -> Decimal | None:
    if (mid := query_engine._number(values.get("Mid"))) is not None:
        return mid
    bid = query_engine._number(values.get("bid"))
    ask = query_engine._number(values.get("ask"))
    return (
        EXACT.divide(EXACT.add(bid, ask), Decimal(2))
        if bid is not None and ask is not None
        else None
    )


_LOAN_TYPE_TABS = (rv_book.TAB_KIND_LEGACY_ISSUER, rv_book.TAB_KIND_LOANS)


def _recommendation_instrument(
    leg: Row, *, allow_direct_bond_spread: bool = True
) -> recommendation.Instrument | None:
    values = leg["rv"]
    asset = str(values.get("Asset Class") or "").strip().casefold()
    loan_type, loan_name = values.get("Loan Type"), values.get("Loan Name")
    kinds = _LOAN_TYPE_TABS if loan_type else (rv_book.TAB_KIND_LOANS,)
    if not asset and leg["tabKind"] in kinds:
        asset = "loan"  # Loans tab: every row; legacy tab: a Loan Type identifies one (R10).
    bucket = leg["ratingBucket"]
    if asset not in ("loan", "bond") or bucket not in portfolios.BUCKET_NAMES:
        return None
    kind: portfolios.AssetType = "loan" if asset == "loan" else "bond"
    level = None
    if kind == "loan":
        # The workbook reader has established a basis for the loan's Mid 3Y DM.
        level = query_engine._number(leg.get("_recommendationLevelBp"))
    elif allow_direct_bond_spread:
        level = query_engine._number(values.get("oas"))
        if level is None:
            level = query_engine._number(values.get("z_spread"))
    borrower = values.get("Borrower Name")
    names = (loan_name, loan_type, borrower)
    name = next((value for value in names if profiles.has_display_name(value)), leg["key"])
    ranking_name = str(loan_name or loan_type or borrower or leg["key"])
    return recommendation.Instrument(
        name,
        kind,
        bucket,
        level,
        _price(values),
        key=leg["key"],
        ranking_name=ranking_name if ranking_name != name else None,
    )


def _standing_proposals(
    portfolio: portfolios.Portfolio, rows: list[Row], scorecards: Mapping[str, Scorecard | None]
) -> None:
    digest = coverage_portfolios.portfolio_content_sha256(portfolio)
    as_of = portfolio.as_of.isoformat() if portfolio.as_of else None
    for row in rows:
        # Legacy portfolios carry generic bond spreads without OAS or Z-spread provenance.
        instruments = [
            item
            for leg in row["tranches"]
            if (item := _recommendation_instrument(leg, allow_direct_bond_spread=False)) is not None
        ]
        result = profiles.evaluate_portfolio_recommendation(
            scorecard=scorecards[row["key"]],
            instruments=instruments,
            portfolio=portfolio,
            ref_scope="standing",
            ref_key=portfolio.key,
            ref_content_sha256=digest,
            ref_as_of=as_of,
            sector=row["runSector"],
        )
        if hold := row.get("dealHold"):  # No scorecard was read; say why, not "none supplied".
            result = dict(result, statusReason=hold)
        row.setdefault("recommendations", {})["standing", "", portfolio.key] = result


def portfolio_data(
    standing: Sequence[ListedPortfolio],
    runs: Iterator[tuple[str, portfolios.Store]],
    rows: list[Row],
    newest: dict[str, IssuerRun],
    scorecards: Mapping[str, Scorecard | None] | None = None,
) -> Row:
    """Project holdings and limits, adding proposals for callers with Coverage scorecards."""
    entries = [(dict(item, portfolioScope="standing"), portfolio) for item, portfolio in standing]
    for folder, store in runs:
        listing, portfolio, _ = portfolios._listed_set(store, reference_portfolio.KEY, "run")
        entries.append((dict(asdict(listing), portfolioScope="run", runFolder=folder), portfolio))
    members: dict[tuple[str, str, str], list[str]] = {}
    summaries: dict[tuple[str, str, str], Row] = {}
    weights: dict[tuple[str, str, str], Row] = {}
    issuers = _portfolio_issuers(rows, newest)
    for item, portfolio in entries:
        key, scope, folder = item["key"], item["portfolioScope"], item.get("runFolder", "")
        identity = scope, folder, key
        members[identity] = []
        item["ambiguousPositions"] = 0
        if portfolio is None:
            continue
        if scope == "standing" and scorecards is not None:
            _standing_proposals(portfolio, rows, scorecards)
        summary = coverage_portfolios.summarize_portfolio(
            portfolio, issuers, scope=scope, run_folder=folder or None
        )
        item["ambiguousPositions"] = len(summary.ambiguous_positions)
        members[identity] = sorted(summary.holdings)
        summaries[identity] = _summary_wire(summary)
        if summary.weight_label and not summary.mixed_currency:
            weights[identity] = {
                k: holding.weight
                for k, holding in summary.holdings.items()
                if holding.weight is not None and holding.weight > 0
            }
    return {
        "portfolios": [item for item, _ in entries],
        "recReferences": [dict(item, kind=item["portfolioScope"]) for item, _ in entries],
        "portfolioMembers": members,
        "portfolioSummaries": summaries,
        "portfolioWeights": weights,
    }


_RV_MEASURES = {"Mid 3Y DM": "bps", "Mid YTM": "%", "OAS": "bps", "Z-Spread": "bps", "Bid": "pts"}
_INDEX_MEASURES = {"3Y DM": "bps", "YTM": "%", "Avg Price": "pts"}


type RvOwners = dict[str, tuple[str, str, str]]
_RV_WARNING = "Ambiguous RV instrument history rows were withheld."


def _stored_series(db: sqlite3.Connection, owners: RvOwners) -> dict[str, list[Row]]:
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
    db: sqlite3.Connection, rv_book_read: rv_book.RvBookRead, rows: list[Row]
) -> dict[str, list[Row]]:
    book = rv_book_read.rows()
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
    result = _stored_series(db, owners)
    for measure in _RV_MEASURES:
        result.setdefault(measure, []).extend(conflicts)
    return result
