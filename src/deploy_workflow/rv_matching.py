"""Matching RV book rows to the app's issuers (ruling G-22).

An RV book issuer is a distinct Borrower Name. Per app issuer the first step that finds rows wins:
(0) a stored FIGI identifies the issuer's Borrower Name (ruling O-14, C-S4-H1): the rows whose FIGI,
compared as written, is one of the issuer's stored FIGIs give one Borrower Name and the issuer
matches every row of it, blank, `#N/A` and new-tranche FIGIs included, except a row whose FIGI is
stored for another issuer; two Borrower Names, or one FIGI stored under two issuers, is "matches
two issuers"; with no stored-FIGI row in the book the issuer goes through the name steps, as an
unbound issuer does (no fall-through to names once a stored-FIGI row is read), (1) rows whose
Borrower Name equals one of the issuer's names, (2) rows whose Company equals one, (3) the
issuer's aliases, read as the Borrower Name they stand for. Names are compared with
`market_file._name` (strip and casefold); there is no fuzzy match.
One rule for every step (C-S4-H1a): the match is the full row set of the single Borrower Name the
identifying rows carry, with the rows holding any FIGI written on them (each widened in turn), so a
first read and a read with the FIGIs stored give one answer. When no identifying row has a Borrower
Name the match starts as those rows plus the rows sharing their FIGIs; a sharing row that has a
Borrower Name widens it to that whole name, and the widening repeats until nothing is added.
Identifying rows carrying
two Borrower Names are "matches two issuers". A row
whose Borrower Name (steps 1 and 3) or Company (step 2) is not supplied never matches at that step.
A match spanning two RV book issuers, two issuers holding one name, or rows that two given
issuers both reach (at any step), is left unmatched and says why.
Claims: a FIGI stored for a given issuer and written in the book is that issuer's claim whether
or not the issuer matched this pass, so an issuer left unmatched still holds its FIGIs against a
name match. A name, company or alias match is refused when the rows holding any FIGI written on
its rows span two Borrower Names (the closure above).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from .bics_sectors import UNCLASSIFIED, Sector, TabMapping, sector_of
from .market_file import _name
from .rv_book import RvRow, RvValue

MatchedBy = Literal["figi", "borrower name", "company", "alias"]

NO_ROW = "no RV book row"
TWO_RV_ISSUERS = "matches two issuers"
SHARED_NAME = "two issuers share this name"
SECTORS_DIFFER = "sectors differ"


@dataclass(frozen=True)
class RvIssuer:
    key: str
    names: tuple[str, ...]  # every name the app holds for it (catalogue, Signal link)


@dataclass(frozen=True)
class Alias:
    name: str  # the issuer's name as the app holds it
    borrower_name: str  # the RV book Borrower Name it stands for


@dataclass(frozen=True)
class IssuerMatch:
    issuer: str  # RvIssuer.key
    matched_by: MatchedBy | None  # None: unmatched
    rows: tuple[RvRow, ...]  # tab then line order
    identifiers: tuple[tuple[RvValue, RvValue], ...]  # (Bloomberg, FIGI) per row, as read
    sector: Sector  # UNCLASSIFIED when unmatched or sectors differ
    reason: str | None


@dataclass(frozen=True)
class MatchResult:
    issuers: Mapping[str, IssuerMatch]  # every issuer given, by key
    unmatched: tuple[str, ...]  # issuer keys, input order
    unmatched_borrowers: tuple[str, ...]  # Borrower Names (as written, first seen) matching none


_NO_SECTOR = Sector(UNCLASSIFIED, None, None, None, "none")
_NOT_SUPPLIED = RvValue(None)


def _text(row: RvRow, header: str) -> str | None:
    cell = row.values.get(header)
    if cell is None or not isinstance(cell.value, str) or not cell.value.strip():
        return None
    return cell.value


def _index(rows: Sequence[RvRow], header: str) -> dict[str, list[RvRow]]:
    found: dict[str, list[RvRow]] = defaultdict(list)
    for row in rows:
        text = _text(row, header)
        if text is not None:
            found[_name(text)].append(row)
    return found


def _rows_for(
    index: Mapping[str, list[RvRow]], order: Mapping[int, int], names: set[str]
) -> list[RvRow]:
    """Rows under any of the names, each once, in the order the book gave them."""
    picked = {id(row): row for name in names for row in index.get(name, ())}
    return _in_order(picked.values(), order)


def _in_order(rows: Iterable[RvRow], order: Mapping[int, int]) -> list[RvRow]:
    """The rows in the order the book gave them."""
    return sorted(rows, key=lambda row: order[id(row)])


def _borrower_key(row: RvRow) -> str | None:
    text = _text(row, "Borrower Name")
    return None if text is None else _name(text)


def _unmatched(issuer: str, reason: str) -> IssuerMatch:
    return IssuerMatch(issuer, None, (), (), _NO_SECTOR, reason)


def _sector(rows: Sequence[RvRow], mapping: TabMapping) -> tuple[Sector, str | None]:
    """The rows' common L1 and L2; UNCLASSIFIED with a reason when they differ."""
    sectors = [sector_of(row, mapping) for row in rows]
    first = sectors[0]
    if any((s.l1, s.l2) != (first.l1, first.l2) for s in sectors[1:]):
        return _NO_SECTOR, SECTORS_DIFFER
    l3 = first.l3 if all(s.l3 == first.l3 for s in sectors) else None
    sub_group = first.sub_group if all(s.sub_group == first.sub_group for s in sectors) else None
    return replace(first, l3=l3, sub_group=sub_group), None


def _matched(issuer: str, by: MatchedBy, rows: list[RvRow], mapping: TabMapping) -> IssuerMatch:
    sector, reason = _sector(rows, mapping)
    identifiers = tuple(
        (row.values.get("Bloomberg", _NOT_SUPPLIED), row.values.get("FIGI", _NOT_SUPPLIED))
        for row in rows
    )
    return IssuerMatch(issuer, by, tuple(rows), identifiers, sector, reason)


class _Book:
    def __init__(
        self,
        rows: Sequence[RvRow],
        aliases: Sequence[Alias],
        stored: Mapping[str, frozenset[str]],
    ) -> None:
        self.stored = stored
        self.figi_holders: dict[str, set[str]] = defaultdict(set)
        for key, figis in stored.items():
            for figi in figis:
                self.figi_holders[figi].add(key)
        self.by_figi: dict[str, list[RvRow]] = defaultdict(list)
        for row in rows:
            written = _text(row, "FIGI")
            if written is not None:
                self.by_figi[written].append(row)
        self.order = {id(row): position for position, row in enumerate(rows)}
        self.by_borrower = _index(rows, "Borrower Name")
        self.by_company = _index(rows, "Company")
        self.aliases: dict[str, set[str]] = defaultdict(set)
        for alias in aliases:
            self.aliases[_name(alias.name)].add(_name(alias.borrower_name))

    def whole_name(
        self, carrying: Sequence[RvRow], key: str | None
    ) -> tuple[list[RvRow], str | None]:
        """The rows `carrying` identify, widened to every row of the one Borrower Name they carry
        (blank, `#N/A` and new-tranche FIGIs included), less an added row whose FIGI is stored for
        an issuer other than `key`; and, as a FIGI written on a row is read with every row that
        holds it, those rows too, each added row widened in turn until nothing is added. That
        closed set is what a later read, identifying the rows by their stored FIGIs, reaches
        again. Carrying rows with no Borrower Name stay as they are (no name to widen to); two
        Borrower Names are "matches two issuers"."""
        picked = {id(row): row for row in carrying}
        widened: set[str] = set()
        while True:
            names = {k for row in picked.values() if (k := _borrower_key(row)) is not None}
            if len(names) > 1:
                return _in_order(picked.values(), self.order), TWO_RV_ISSUERS
            before = len(picked)
            for name in names - widened:
                widened.add(name)
                for row in self.by_borrower[name]:
                    written = _text(row, "FIGI")
                    if written is None or self.figi_holders.get(written, {key}) <= {key}:
                        picked[id(row)] = row
            for row in list(picked.values()):
                written = _text(row, "FIGI")
                if written is not None:
                    picked.update({id(held): held for held in self.by_figi[written]})
            if len(picked) == before:
                return _in_order(picked.values(), self.order), None

    def find_figi(self, key: str) -> tuple[list[RvRow], str | None] | None:
        """The issuer's Borrower Name as its stored FIGIs identify it (C-S4-H1): every row of
        that name, blank, `#N/A` and new-tranche FIGIs included, less a row whose FIGI is stored
        for another issuer. The reason when the FIGIs span two issuers or two Borrower Names.
        When no row carrying a stored FIGI has a Borrower Name the match is exactly those rows."""
        figis = [f for f in self.stored.get(key, ()) if f in self.by_figi]
        if not figis:
            return None
        carrying = {id(row): row for f in figis for row in self.by_figi[f]}
        if any(len(self.figi_holders[f]) > 1 for f in figis):
            return _in_order(carrying.values(), self.order), TWO_RV_ISSUERS
        return self.whole_name(list(carrying.values()), key)

    def find(self, key: str, names: set[str]) -> tuple[MatchedBy, list[RvRow], str | None] | None:
        """The first step that finds rows: (step, rows, reason). The rows are the whole of the one
        Borrower Name they carry (`whole_name`), so a stored FIGI later gives the same rows."""
        by_name = _rows_for(self.by_borrower, self.order, names)
        if by_name:
            return "borrower name", *self.whole_name(by_name, key)
        by_company = _rows_for(self.by_company, self.order, names)
        if by_company:
            return "company", *self.whole_name(by_company, key)
        borrowers = {b for name in names for b in self.aliases.get(name, ())}
        by_alias = _rows_for(self.by_borrower, self.order, borrowers)
        if by_alias:
            return "alias", *self.whole_name(by_alias, key)
        return None


def _shared_names(issuers: Sequence[RvIssuer]) -> set[str]:
    """Names held by two distinct issuer keys."""
    holders: dict[str, set[str]] = defaultdict(set)
    for issuer in issuers:
        for name in issuer.names:
            holders[_name(name)].add(issuer.key)
    return {name for name, keys in holders.items() if len(keys) > 1}


def _match_one(issuer: RvIssuer, shared: set[str], book: _Book, mapping: TabMapping) -> IssuerMatch:
    by_figi = book.find_figi(issuer.key)
    if by_figi is not None:
        rows, reason = by_figi
        if reason is not None:
            return _unmatched(issuer.key, reason)
        return _matched(issuer.key, "figi", rows, mapping)
    names = {_name(name) for name in issuer.names}
    if names & shared:
        return _unmatched(issuer.key, SHARED_NAME)
    found = book.find(issuer.key, names)
    if found is None:
        return _unmatched(issuer.key, NO_ROW)
    by, rows, reason = found
    if reason is not None:
        return _unmatched(issuer.key, reason)
    return _matched(issuer.key, by, rows, mapping)


def _unmatched_borrowers(rows: Sequence[RvRow], matches: Sequence[IssuerMatch]) -> tuple[str, ...]:
    used = {id(row) for match in matches for row in match.rows}
    seen: dict[str, str] = {}
    for row in rows:
        written = _text(row, "Borrower Name")
        if written is not None and id(row) not in used:
            seen.setdefault(_name(written), written)
    return tuple(seen.values())


def _unshared(matches: list[IssuerMatch], book: _Book) -> list[IssuerMatch]:
    """Rows claimed by two given issuers, at whatever step, belong to neither: both say so.
    A FIGI stored for an issuer and written in the book is its claim even if it matched nothing."""
    claimants: dict[object, set[str]] = defaultdict(set)
    for key, figis in book.stored.items():
        for figi in figis:
            if figi in book.by_figi:
                claimants[("figi", figi)].add(key)
    for match in matches:
        for row in match.rows:
            claimants[id(row)].add(match.issuer)
            written = _text(row, "FIGI")
            if written is not None:
                claimants[("figi", written)].add(match.issuer)  # one FIGI is one claim
    shared = {key for keys in claimants.values() if len(keys) > 1 for key in keys}
    return [_unmatched(m.issuer, TWO_RV_ISSUERS) if m.issuer in shared else m for m in matches]


def match_issuers(
    rows: Sequence[RvRow],
    issuers: Sequence[RvIssuer],
    aliases: Sequence[Alias],
    mapping: TabMapping,
    stored: Mapping[str, frozenset[str]] | None = None,
) -> MatchResult:
    """Match every issuer to its RV book rows; nothing is guessed."""
    given = {issuer.key for issuer in issuers}
    held = {key: figis for key, figis in (stored or {}).items() if key in given}
    book = _Book(rows, aliases, held)
    shared = _shared_names(issuers)
    matches = _unshared([_match_one(issuer, shared, book, mapping) for issuer in issuers], book)
    return MatchResult(
        issuers={match.issuer: match for match in matches},
        unmatched=tuple(match.issuer for match in matches if match.matched_by is None),
        unmatched_borrowers=_unmatched_borrowers(rows, matches),
    )
