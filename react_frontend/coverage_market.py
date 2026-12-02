"""Coverage's market read: instruments matched to issuers, tenor bucket, composite rating.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md sections 6.1 and 6.5; rulings A-5, A-6,
D-11, R15-4, R15-6, R15-9, R15-11, R15-17. Every value is sent as the file wrote it; a blank cell
is missing, never zero. Unmatched rows (unlisted or ambiguous issuers) are not sent. The file's
path and read history never enter the reply."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from deploy_vii.inputs.portfolio_export import Cell, read_date
from deploy_workflow.market_file import MarketIssuer, MarketRow, match_market_rows
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.rv_book import Block, RvValue
from deploy_workflow.rv_matching import SECTORS_DIFFER, IssuerMatch, match_issuers
from react_frontend.market import Snapshot, tab_sector, bound_figis, rv_issuers, tab_stale

NR = "NR"
RUN_START = "entered at run start"
NO_MATURITY = "maturity not stated"
UNREAD_MATURITY = "maturity not read"
NO_READ_TIME = "read time not stated"
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
# The agencies, the file's columns for each, and the written unit of each measure.
_AGENCIES = (
    ("Moody's", "moodys", "moodys_date"),
    ("S&P", "sp", "sp_date"),
    ("Fitch", "fitch", "fitch_date"),
)
_UNITS = {"yield": "%", "dm": "bps", "spread": "bps"}
_PLAIN = ("price", "size")
# One position is one notch; Moody's and S&P/Fitch share positions 1-21, so the S&P list names them.
_SYMBOL = {n: s for s, n in COMBINED_SCALE["S&P"].items()}
# R15-26: the written words that mean each seniority, whole text, case-insensitive.
_SENIORITY_WORDS = {
    "1L": ("1l", "1st lien", "first lien"),
    "2L": ("2l", "2nd lien", "second lien"),
    "secured": ("secured", "senior secured", "sr secured"),
    "unsecured": ("unsecured", "senior unsecured", "sr unsecured"),
}
_SENIORITY = {
    word: (rank, name)
    for rank, (name, words) in enumerate(_SENIORITY_WORDS.items())
    for word in words
}
_OTHER = 4
_WATCH = re.compile(r"(?P<symbol>\S+)\s+(?P<mark>\*[+-]?)")


def seniority_rank(written: str) -> int:
    """0 for 1L, 1 for 2L, 2 secured, 3 unsecured, 4 any other wording (R15-26)."""
    return _SENIORITY.get(written.strip().casefold(), (_OTHER, ""))[0]


def seniority_group(written: str) -> str:
    """The market-group label of a written seniority: 1L, 2L, secured or unsecured for the words
    that mean them, else the text as written (R15-26)."""
    return _SENIORITY.get(written.strip().casefold(), (_OTHER, written))[1]


def bucket(symbol: str) -> str:
    """The rating bucket of an S&P/Fitch symbol (R15-23): `BBB and above` (AAA to BBB-), `BB`,
    `B`, `CCC and below` (CCC+ to D, CC, C, SD, RD), else `NR`."""
    letters = symbol.rstrip("+-")
    if letters in ("BB", "B"):
        return letters
    if letters in ("CCC", "CC", "C", "SD", "RD", "D"):
        return "CCC and below"
    return "BBB and above" if letters in _INVESTMENT_GRADE else NR


_INVESTMENT_GRADE = frozenset({"AAA", "AA", "A", "BBB"})


def composite(ratings: Sequence[tuple[str, str]]) -> str:
    """The composite of (agency, rating) pairs on the S&P/Fitch scale: the middle of three, the
    lower of two, the one; none (or none on a scale) is `NR`. Callers pass only mapped pairs."""
    positions = sorted(COMBINED_SCALE[agency][rating] for agency, rating in ratings)
    if not positions:
        return NR
    chosen = positions[1] if len(positions) == 3 else positions[-1]
    return _SYMBOL[chosen]


def _mapped(
    written: Iterable[tuple[str, str, str | None]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str]:
    """Each (agency, rating, date) as written, the ones left out with a reason, the composite."""
    agencies: list[dict[str, Any]] = []
    unmapped: list[dict[str, Any]] = []
    mapped: list[tuple[str, str]] = []
    for agency, rating, at in written:
        entry: dict[str, Any] = {"agency": agency, "rating": rating, "date": at}
        symbol = rating
        if (marked := _WATCH.fullmatch(rating.strip())) is not None:
            symbol = marked["symbol"]  # R15-27: the marker is recorded, the symbol is mapped
            entry["watch"] = marked["mark"]
        agencies.append(entry)
        if symbol in COMBINED_SCALE.get(agency, {}):
            mapped.append((agency, symbol))
        else:
            unmapped.append({"agency": agency, "rating": rating, "reason": "not on the scale"})
    return agencies, unmapped, composite(mapped)


def _row_ratings(values: Mapping[str, str]) -> list[tuple[str, str, str | None]]:
    return [
        (agency, values[column], values.get(date_column) or None)
        for agency, column, date_column in _AGENCIES
        if values.get(column)
    ]


def _add_years(day: date, years: int) -> date | None:
    """The date `years` later, or None when it is past 9999-12-31 (every date is before it)."""
    if day.year + years > date.max.year:
        return None
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February in a year without one: the day before March.
        return day.replace(year=day.year + years, day=28)


def tenor(maturity: str, read_at: str | None) -> tuple[str | None, str | None]:
    """(bucket, reason). Under 3 years: maturity before read date + 3 calendar years; 3 to 5
    years: from that date to read date + 5 years inclusive; over 5 years: after (R15-9). The
    maturity is read by the repository's portfolio date reader (R15-25): empty is not stated, a
    date it cannot read unambiguously is not read."""
    if not maturity.strip():
        return None, NO_MATURITY
    due = read_date(Cell(maturity.strip()))
    if due is None:
        return None, UNREAD_MATURITY
    if not read_at or not _ISO.match(read_at):
        return None, NO_READ_TIME
    try:
        read = date.fromisoformat(read_at[:10])
    except ValueError:
        return None, NO_READ_TIME
    three, five = _add_years(read, 3), _add_years(read, 5)
    if three is None or due < three:
        return "under 3 years", None
    return ("3 to 5 years" if five is None or due <= five else "over 5 years"), None


def _measure(values: Mapping[str, str], key: str) -> dict[str, Any]:
    text = values.get(key, "")
    found: dict[str, Any] = {"text": text} if text else {"missing": True}
    if key in _UNITS:
        found["unit"] = _UNITS[key]
    return found


def _instrument(
    key: str, row: MarketRow, read_at: str | None
) -> tuple[dict[str, Any], tuple[int, Decimal | None]]:
    values = row.values
    agencies, unmapped, combined = _mapped(_row_ratings(values))
    bucket_, why = tenor(values.get("maturity", ""), read_at)
    maturity: dict[str, Any] = {"text": values.get("maturity", "") or None}
    item: dict[str, Any] = {
        "issuer": key,
        "line": row.line,
        "instrument": values["instrument"],
        "seniority": values.get("seniority", ""),
        "seniorityGroup": seniority_group(values.get("seniority", "")),
        "currency": values.get("currency", ""),
        "maturity": maturity,
        "tenor": bucket_,
        "ratings": agencies,
        "composite": combined,
        "compositeBucket": bucket(combined) if combined != NR else NR,
        "computed": True,
    }
    if why:
        maturity["reason"] = why
    if unmapped:
        item["unmapped"] = unmapped
    for name in (*_PLAIN, *_UNITS):
        item[name] = _measure(values, name)
    try:
        parsed = Decimal(values.get("size", "").replace(",", ""))
        size: Decimal | None = parsed if parsed.is_finite() else None
    except InvalidOperation:
        size = None
    return item, (seniority_rank(values.get("seniority", "")), size)


def _senior(
    found: list[tuple[dict[str, Any], tuple[int, Decimal | None]]],
) -> dict[str, Any] | None:
    """The most senior instrument with a mapped rating; a tie goes to the larger size, then the
    first file row (R15-6)."""
    rated = [(i, k) for i, k in found if i["composite"] != NR]
    if not rated:
        return None
    best = min(
        rated,
        key=lambda pair: (
            pair[1][0],
            -(pair[1][1] if pair[1][1] is not None else Decimal("-Infinity")),
            pair[0]["line"],
        ),
    )
    return best[0]


NOT_READ = "context not read"
NO_BOOK_READ = "no RV book read"
MARKET_OFF = "market data off"
_UNCLASSIFIED = "Unclassified"


def value_token(value: RvValue) -> dict[str, Any]:
    """One RV-book cell as the reply sends it: supplied `{text, kind}` (a number as an exact
    plain decimal, a date as ISO), else `{missing: true}` with the cell's error token if it held
    one. A supplied zero is `"0"`; no unit is added (section 3.5)."""
    found = value.value
    if found is None:
        return {"missing": True, "token": value.token} if value.token else {"missing": True}
    if isinstance(found, Decimal):
        return {"text": format(found, "f"), "kind": "number"}
    if isinstance(found, date):
        return {"text": found.isoformat(), "kind": "date"}
    return {"text": found, "kind": "text"}


def _unclassified(reason: str) -> dict[str, Any]:
    return {
        "l1": _UNCLASSIFIED,
        "l2": None,
        "l3": None,
        "subGroup": None,
        "source": "none",
        "reason": reason,
        "tab": None,
    }


def _rows_tab(match: IssuerMatch) -> str | None:
    """The sheet title of the tab holding the matched rows; None for no rows, two or more tabs,
    or an issuer left unclassified because its rows' sectors differ."""
    if match.reason == SECTORS_DIFFER:
        return None
    tabs = {row.tab for row in match.rows}
    return next(iter(tabs)) if len(tabs) == 1 else None


def issuer_sectors(
    snapshot: Snapshot | None, identities: Sequence[MarketIssuer]
) -> dict[str, dict[str, Any]]:
    """`market.sectors`: one entry per identity key, the same for Library and Coverage.

    No desk (`snapshot` None) is `Unclassified`, "market data off"; a desk that has read no book
    is "no RV book read"; otherwise the RV matching decides, with its own reason for an issuer
    left unmatched. The match uses the snapshot's aliases and tab mapping and, FIGI-first (O-14),
    the stored FIGIs it carries for issuers whose names are unchanged; nothing is written.
    A key whose text cannot be encoded is left out of matching and so
    out of the result (logged by `rv_issuers`)."""
    issuers = rv_issuers(identities)
    if snapshot is None:
        return {issuer.key: _unclassified(MARKET_OFF) for issuer in issuers}
    if snapshot.book is None:
        return {issuer.key: _unclassified(NO_BOOK_READ) for issuer in issuers}
    found = match_issuers(
        snapshot.book.rows(),
        issuers,
        snapshot.aliases,
        snapshot.mapping,
        bound_figis(snapshot, identities),
    )
    return {
        key: {
            "l1": match.sector.l1,
            "l2": match.sector.l2,
            "l3": match.sector.l3,
            "subGroup": match.sector.sub_group,
            "source": match.sector.source,
            "reason": match.reason,
            "tab": _rows_tab(match),
        }
        for key, match in found.issuers.items()
    }


def _block(block: Block) -> dict[str, Any]:
    return {
        "tab": block.tab,
        "line": block.line,
        "columns": list(block.columns),
        "headers": dict(block.headers),
        "missing": list(block.missing),
        "rows": [{name: value_token(cell) for name, cell in row.items()} for row in block.rows],
    }


def _tabs(snapshot: Snapshot) -> list[dict[str, Any]]:
    """The tabs holding rows, each with its own stale mark and read time."""
    held = () if snapshot.book is None else snapshot.book.tabs
    return [
        {
            "tab": tab.tab,
            "readAt": tab.rows_read_at.isoformat() if tab.rows_read_at else None,
            "stale": tab_stale(snapshot, tab.tab),
            "headers": dict(tab.headers),
            "sector": tab_sector(snapshot, tab.tab),
        }
        for tab in held
        if tab.rows
    ]


def _averages(snapshot: Snapshot) -> list[dict[str, Any]]:
    held = () if snapshot.book is None else snapshot.book.tabs
    return [
        {**_block(block), "sector": tab_sector(snapshot, block.tab)}
        for tab in held
        for block in tab.sector_averages
    ]


def _statistics(snapshot: Snapshot) -> list[dict[str, Any]]:
    held = () if snapshot.book is None else snapshot.book.tabs
    return [_block(block) for tab in held for block in tab.index_statistics]


def _issuer_rating(
    own: list[tuple[dict[str, Any], tuple[int, Decimal | None]]],
    entered: Sequence[Mapping[str, str]],
    unread: bool = False,
) -> dict[str, Any]:
    picked = _senior(own)
    if picked is not None:
        return {
            "composite": picked["composite"],
            "bucket": picked["compositeBucket"],
            "source": "market",
            "instrument": picked["instrument"],
            "agencies": picked["ratings"],
            "unmapped": picked.get("unmapped", []),
        }
    written = [
        (r["agency"], r["rating"], r.get("as_of") or None)
        for r in entered
        if r.get("scope") == "issuer" and r.get("rating")
    ]
    agencies, unmapped, combined = _mapped(written)
    out: dict[str, Any] = {
        "composite": combined,
        "bucket": bucket(combined),
        "source": RUN_START if combined != NR else None,
        "instrument": None,
        "agencies": agencies,
        "unmapped": unmapped,
    }
    if unread and combined == NR:
        out["reason"] = NOT_READ  # The run's context was refused, which is not "none entered".
    return out


def run_start_bucket(entered: Sequence[Mapping[str, str]]) -> str:
    """The rating bucket of a run's entered issuer ratings alone (NR when none map)."""
    return str(_issuer_rating([], entered)["bucket"])


def market_reply(
    snapshot: Any,
    bands: Mapping[str, Sequence[float]],
    identities: Sequence[MarketIssuer],
    run_start_ratings: Mapping[str, Sequence[Mapping[str, str]]],
    unread: Collection[str] = (),
) -> dict[str, Any]:
    """The reply's `market`: matched instruments, each issuer's rating, the temperature bands.

    `snapshot` is the desk's `Snapshot`; `identities` come from `market.issuer_identities`;
    `run_start_ratings` maps an issuer key to its newest run's context `ratings` (keys `agency`,
    `scope`, `rating`, `outlook`, `as_of`; R15-20); `unread` the issuer keys whose newest
    run's pinned context was refused; those with no rating say `reason: "context not read"`."""
    matched = match_market_rows(snapshot.rows, identities)
    held: dict[str, list[tuple[dict[str, Any], tuple[int, Decimal | None]]]] = {}
    flat: list[dict[str, Any]] = []  # file order
    for item in matched:
        if item.issuer is not None:
            made = _instrument(item.issuer, item.row, snapshot.read_at)
            held.setdefault(item.issuer, []).append(made)
            flat.append(made[0])
    return {
        "readAt": snapshot.read_at,
        "stale": snapshot.stale,
        "lastError": snapshot.last_error,
        "sectors": issuer_sectors(snapshot, identities),
        "tabs": _tabs(snapshot),
        "sectorAverages": _averages(snapshot),
        "indexStatistics": _statistics(snapshot),
        "bands": {key: list(value) for key, value in bands.items()},
        "instruments": flat,
        "issuers": {
            ident.key: _issuer_rating(
                held.get(ident.key, []), run_start_ratings.get(ident.key, ()), ident.key in unread
            )
            for ident in identities
        },
    }
