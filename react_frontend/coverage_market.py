"""Coverage's market read: instruments matched to issuers, tenor bucket, composite rating.

Docs: docs/superpowers/specs/2026-11-30-redo-redesign.md sections 6.1 and 6.5; rulings A-5, A-6,
D-11, R15-4, R15-6, R15-9, R15-11, R15-17. Every value is sent as the file wrote it; a blank cell
is missing, never zero. Unmatched rows (unlisted or ambiguous issuers) are not sent. The file's
path and read history never enter the reply."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

from deploy_vii.inputs.portfolio_export import Cell, read_date
from deploy_workflow import rv_book
from deploy_workflow.market_file import MarketIssuer
from deploy_workflow.owners.cp2h import COMBINED_SCALE
from deploy_workflow.rv_book import Block, RvRow, RvValue, TabRead, is_error
from deploy_workflow.rv_matching import SECTORS_DIFFER, IssuerMatch, MatchResult, match_issuers
from react_frontend.market import (
    Snapshot,
    bound_figis,
    figi_borrower_names,
    figi_current,
    rv_issuers,
    tab_sector,
    tab_stale,
)

NR = "NR"
RUN_START = "entered at run start"
NO_MATURITY = "maturity not stated"
UNREAD_MATURITY = "maturity not read"
NO_READ_TIME = "read time not stated"
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")
# The RV book's Rating cell is "<Moody's> / <S&P>", in that order (B-O1); no dates, no Fitch.
_RATING_SEPARATOR = " / "
_RATING_AGENCIES = ("Moody's", "S&P")
_UNITS = {"yield": "%", "dm": "bps", "spread": "bps"}
_UNIT_IN_HEADER = re.compile(r"\(([^()]*)\)")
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
# B-O2 (owner, 2026-12-02): the RV book writes "1L Gtd Sr. Secd", "2L Gtd Sr. Secd", "1L SuperP
# Sr. Secd" and the like. The leading lien token decides the group; R15-26's whole-text words above
# are tried first and keep their groups. Any other word keeps its own text as its group (C-B-O2a).
_LIEN_TOKENS = {"1l": (0, "1L"), "2l": (1, "2L")}
_OTHER = 4
_WATCH = re.compile(r"(?P<symbol>\S+)\s+(?P<mark>\*[+-]?)")


def _seniority_of(written: str) -> tuple[int, str]:
    """(rank, group): R15-26's whole-text words, else the leading lien token (B-O2), else rank 4
    and the text as written."""
    folded = written.strip().casefold()
    known = _SENIORITY.get(folded)
    if known is not None:
        return known
    first = folded.split(maxsplit=1)[0] if folded else ""
    return _LIEN_TOKENS.get(first, (_OTHER, written))


def seniority_rank(written: str) -> int:
    """0 for 1L, 1 for 2L, 2 secured, 3 unsecured, 4 any other wording (R15-26, B-O2)."""
    return _seniority_of(written)[0]


def seniority_group(written: str) -> str:
    """The market-group label of a written seniority: 1L, 2L, secured or unsecured for the words
    that mean them (R15-26) and for a Ranking led by a lien token (B-O2), else the text as
    written."""
    return _seniority_of(written)[1]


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


def _is_error_text(text: str) -> bool:
    """Trimmed Rating text (a whole cell or one half of it) that is empty or an error token by
    `rv_book.is_error`: not supplied."""
    return not text or is_error(text)


def _row_ratings(cell: RvValue) -> list[tuple[str, str, str | None]]:
    """The Rating cell split on its one " / ": Moody's, then S&P, `date` None. A cell that is not
    text, or has no or more than one separator, gives no ratings; an error-token half is left
    out."""
    if not isinstance(cell.value, str):
        return []
    halves = [half.strip() for half in cell.value.split(_RATING_SEPARATOR)]
    if len(halves) != len(_RATING_AGENCIES):
        return []
    return [
        (agency, half, None)
        for agency, half in zip(_RATING_AGENCIES, halves, strict=True)
        if not _is_error_text(half)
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


def _text_of(row: RvRow, header: str) -> str:
    """A text cell as written, "" when it is not supplied."""
    cell = row.values.get(header)
    return cell.value.strip() if cell is not None and isinstance(cell.value, str) else ""


def _measure(row: RvRow, header: str, unit: str | None) -> dict[str, Any]:
    """A figure as `{text}` or `{missing: true}`, with the unit when one is given. Only a number
    cell is a figure: text kept as written (an out-of-bound lexeme) or a date is sent missing; the
    cell itself stays as written in `rv`."""
    cell = row.values.get(header)
    token = {"missing": True} if cell is None else value_token(cell)
    found: dict[str, Any] = (
        {"text": token["text"]} if token.get("kind") == "number" else {"missing": True}
    )
    if unit:
        found["unit"] = unit
    return found


def _size_measure(row: RvRow, unit: str | None) -> dict[str, Any]:
    """The size as written, with the header's own unit only when a size is given (P-6)."""
    found = _measure(row, "Size", None)
    if unit and "text" in found:
        found["unit"] = unit
    return found


def _header_unit(headers: Mapping[str, str], name: str) -> str | None:
    """The unit a header writes in brackets ("Size ($Mn)" gives "$Mn"), else None."""
    found = _UNIT_IN_HEADER.search(headers.get(name, ""))
    return found[1].strip() or None if found else None


def _maturity(row: RvRow, read_at: str | None) -> tuple[dict[str, Any], str | None]:
    """The reply's maturity and its tenor bucket (R15-9 unchanged)."""
    cell = row.values.get("Maturity")
    token: dict[str, Any] = {"missing": True} if cell is None else value_token(cell)
    text = str(token.get("text") or token.get("token") or "")
    bucket_, why = tenor(text, read_at)
    maturity: dict[str, Any] = {"text": text or None}
    if why:
        maturity["reason"] = why
    return maturity, bucket_


def _size(row: RvRow) -> Decimal | None:
    cell = row.values.get("Size")
    return cell.value if cell is not None and isinstance(cell.value, Decimal) else None


def _figi_flags(
    row: RvRow, snapshot: Snapshot, names: Mapping[str, tuple[str, ...]]
) -> dict[str, Any] | None:
    """The stored OpenFIGI result of the row's FIGI while it describes the FIGI's current Borrower
    Names (I9); None when the FIGI was not checked."""
    figi = _text_of(row, "FIGI")
    result = snapshot.checks.get(figi) if figi else None
    if result is None or not figi_current(result, names.get(figi, ())):
        return None
    return {"flags": list(result.flags), "failure": result.failure}


def _instrument(
    key: str,
    row: RvRow,
    tab: TabRead,
    snapshot: Snapshot,
    names: Mapping[str, tuple[str, ...]],
) -> tuple[dict[str, Any], tuple[int, Decimal | None]]:
    """One matched RV row as the reply's instrument (phase-b-plan 3.5, B-L2): nothing is computed
    that is not ruled; a field the book lacks is sent in the reply's missing form."""
    read_at = tab.rows_read_at.isoformat() if tab.rows_read_at else None
    agencies, unmapped, combined = _mapped(_row_ratings(row.values.get("Rating", RvValue(None))))
    maturity, bucket_ = _maturity(row, read_at)
    ranking = _text_of(row, "Ranking")
    item: dict[str, Any] = {
        "issuer": key,
        "line": row.line,
        "tab": row.tab,
        "instrument": _text_of(row, "Loan Type"),
        "seniority": ranking,
        "seniorityGroup": seniority_group(ranking),
        "currency": None,
        "maturity": maturity,
        "tenor": bucket_,
        "ratings": agencies,
        "composite": combined,
        "compositeBucket": bucket(combined) if combined != NR else NR,
        "computed": True,
        "size": _size_measure(row, _header_unit(tab.headers, "Size")),
        "yield": _measure(row, "Mid YTM", _UNITS["yield"]),
        "dm": _measure(row, "Mid 3Y DM", _UNITS["dm"]),
        "price": {"missing": True},
        "spread": {"missing": True, "unit": _UNITS["spread"]},
        "rv": {name: value_token(cell) for name, cell in row.values.items()},
        "figi": _figi_flags(row, snapshot, names),
    }
    if unmapped:
        item["unmapped"] = unmapped
    return item, (seniority_rank(ranking), _size(row))


def _senior(
    found: list[tuple[dict[str, Any], tuple[int, Decimal | None]]],
) -> dict[str, Any] | None:
    """The most senior instrument with a mapped rating; a tie goes to the larger size, then the
    first file row (R15-6)."""
    rated = [(place, i, k) for place, (i, k) in enumerate(found) if i["composite"] != NR]
    if not rated:
        return None
    best = min(
        rated,
        key=lambda held: (
            held[2][0],
            -(held[2][1] if held[2][1] is not None else Decimal("-Infinity")),
            held[0],  # the earlier book row: instruments are held in book order (tab, line)
        ),
    )
    return best[1]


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


def _coverage_tabs(book: rv_book.RvBookRead) -> tuple[TabRead, ...]:
    """Exclude peer tabs from v1 Coverage so the v2 workbench can consume them directly."""
    return tuple(tab for tab in book.tabs if tab.tab_kind != rv_book.TAB_KIND_LEGACY_PEER)


def _coverage_rows(book: rv_book.RvBookRead) -> tuple[RvRow, ...]:
    return tuple(row for tab in _coverage_tabs(book) for row in tab.rows)


def _match(snapshot: Snapshot, identities: Sequence[MarketIssuer]) -> MatchResult | None:
    """The RV matching of the stored book to the app issuers; None when no book was read. Uses the
    snapshot's aliases and tab mapping and, FIGI-first (O-14), the stored FIGIs it carries for
    issuers whose names are unchanged; nothing is written."""
    if snapshot.book is None:
        return None
    return match_issuers(
        _coverage_rows(snapshot.book),
        rv_issuers(identities),
        snapshot.aliases,
        snapshot.mapping,
        bound_figis(snapshot, identities),
    )


def issuer_sectors(
    snapshot: Snapshot | None, identities: Sequence[MarketIssuer]
) -> dict[str, dict[str, Any]]:
    """`market.sectors`: one entry per identity key, the same for Library and Coverage.

    No desk (`snapshot` None) is `Unclassified`, "market data off"; a desk that has read no book
    is "no RV book read"; otherwise the RV matching decides, with its own reason for an issuer
    left unmatched. A key whose text cannot be encoded is left out of matching and so
    out of the result (logged by `rv_issuers`)."""
    if snapshot is None:
        return {issuer.key: _unclassified(MARKET_OFF) for issuer in rv_issuers(identities)}
    return _sectors(identities, _match(snapshot, identities))


def _sectors(
    identities: Sequence[MarketIssuer], found: MatchResult | None
) -> dict[str, dict[str, Any]]:
    """`issuer_sectors` over a match already made (`market_reply` matches once per reply)."""
    if found is None:
        return {issuer.key: _unclassified(NO_BOOK_READ) for issuer in rv_issuers(identities)}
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


RATINGS_DIFFER = "instruments rated differently"


def _supplied_rating(row: RvRow) -> str | None:
    """The trimmed Rating text a row supplies, else None. The reader (`rv_book._value`) always
    reads a Rating cell as its shown text, so a typed number or date arrives as text and becomes
    the `indexRating` as written. The non-text branch is defensive only, for an `RvValue` built in
    code. A blank or all-spaces cell and an error token supply nothing."""
    cell = row.values.get("Rating")
    if cell is None or not isinstance(cell.value, str):
        return None
    text = cell.value.strip()
    return None if _is_error_text(text) else text


def issuer_index_ratings(
    snapshot: Snapshot | None, identities: Sequence[MarketIssuer]
) -> dict[str, dict[str, str]]:
    """One entry per identity key, the keys of `issuer_sectors`, matched once per call with the same
    rules as `issuer_sectors`: `{"indexRating": text}` when every matched row that supplies a
    Rating text gives the same text (compared after trimming, case-sensitive; the first row's in
    book order), `{"ratingReason": "instruments rated differently"}` when they differ, else `{}`
    (no text, unmatched issuer, no desk, no book read). No composite and no scale mapping; nothing
    is written."""
    return _index_ratings(identities, None if snapshot is None else _match(snapshot, identities))


def _index_ratings(
    identities: Sequence[MarketIssuer], found: MatchResult | None
) -> dict[str, dict[str, str]]:
    """`issuer_index_ratings` over a match already made, the twin of `_sectors`. Each public
    reader matches once per call; a caller that already holds a match can reuse it here."""
    if found is None:
        return {issuer.key: {} for issuer in rv_issuers(identities)}
    return {key: _index_rating(match) for key, match in found.issuers.items()}


def _index_rating(match: IssuerMatch) -> dict[str, str]:
    texts = [text for row in match.rows if (text := _supplied_rating(row)) is not None]
    if not texts:
        return {}
    if any(text != texts[0] for text in texts):
        return {"ratingReason": RATINGS_DIFFER}
    return {"indexRating": texts[0]}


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
    held = () if snapshot.book is None else _coverage_tabs(snapshot.book)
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
    held: dict[str, list[tuple[dict[str, Any], tuple[int, Decimal | None]]]] = {}
    flat: list[dict[str, Any]] = []
    found = _match(snapshot, identities)
    if found is not None and snapshot.book is not None:
        owners = {
            (row.tab, row.line): match.issuer
            for match in found.issuers.values()
            if match.matched_by is not None
            for row in match.rows
        }
        rows = _coverage_rows(snapshot.book)
        names = figi_borrower_names(rows)
        tabs = {tab.tab: tab for tab in snapshot.book.tabs}
        for row in rows:  # book order: tab, then line
            owner = owners.get((row.tab, row.line))
            if owner is not None:
                made = _instrument(owner, row, tabs[row.tab], snapshot, names)
                held.setdefault(owner, []).append(made)
                flat.append(made[0])
    return {
        "readAt": snapshot.read_at,
        "stale": snapshot.stale,
        "lastError": snapshot.last_error,
        "sectors": _sectors(identities, found),
        # The issuers the book matched: their market inputs are known (P-7, screens' per-issuer
        # reset); an issuer not listed is unmatched, which is unknown, not out.
        "matched": sorted(
            key
            for key, match in (found.issuers if found else {}).items()
            if match.matched_by is not None
        ),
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
