"""Read the desk's RV book workbook as saved: issuer tables, sector averages, index statistics.

The workbook is opened read-only through `market_file` and each cell's saved value is read
(`reading(cached_formulas=True)`). Nothing is recalculated, refreshed or written. A missing value
is `RvValue(None)`, never zero; an error token or unreadable text keeps its text in `token`.
"""

from __future__ import annotations

import logging
import lzma
import re
import sys
from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from zipfile import BadZipFile
from zlib import error as CompressionError

from deploy_vii.inputs import portfolio_export as workbook
from deploy_workflow import market_file, sector_rv_refresh
from deploy_workflow.market_file import MarketFileError

logger = logging.getLogger(__name__)

BLOOMBERG_HEADERS: tuple[str, ...] = sector_rv_refresh.BLOOMBERG_HEADERS
SCHEMA_LEGACY_V1 = "legacy_multitab_v1"
SCHEMA_TWO_TAB_V2 = "two_tab_v2"
SCHEMA_LOANS_V3 = "loans_v3"
SCHEMA_VERSIONS = (SCHEMA_LEGACY_V1, SCHEMA_TWO_TAB_V2, SCHEMA_LOANS_V3)
TAB_KIND_LEGACY_ISSUER = "legacy_issuer"
TAB_KIND_LEGACY_PEER = "legacy_peer"
TAB_KIND_UNIVERSE = "universe"  # a stored label only: no reader produces it (R8)
TAB_KIND_LOANS = "loans"
TAB_KIND_INDEX = "index"
TAB_KIND_OTHER = "other"
_ROW_KINDS = (TAB_KIND_LEGACY_ISSUER, TAB_KIND_LEGACY_PEER, TAB_KIND_LOANS)
TAB_KINDS = (*_ROW_KINDS, TAB_KIND_UNIVERSE, TAB_KIND_INDEX, TAB_KIND_OTHER)
DATE_SOURCE_HEADER = "header"
DATE_SOURCE_READ_TIME = "read_time"
DATE_SOURCES = (DATE_SOURCE_HEADER, DATE_SOURCE_READ_TIME)
IDENTITY_FIGI = "figi"
IDENTITY_BLOOMBERG_ID = "bloomberg_id"
IDENTITY_ID_CONFLICT = "id_conflict"
IDENTITY_UNRESOLVED_EPHEMERAL = "unresolved_ephemeral"
_CONFLICT_NOTICE = "Conflicting "
PEER_REQUIRED_HEADERS = ("Group", "Company", "Bloomberg", "Ranking", "Rating", "Maturity")
LOANS_REQUIRED_HEADERS = (
    *("Company", "Borrower Name", "Bloomberg", "FIGI"),
    *("Ranking", "Rating", "Maturity"),
)
LOANS_SHEET = sector_rv_refresh.LOANS_SHEET
INDEX_SHEET = "index & sector rv"
UNIVERSE_REFUSAL = (
    "RV book uses the Universe layout, which is no longer read. Save it in the Loans layout."
)
GROUP_NOTICE = "Group Relative Value table not read: it depends on the sheet's filters"
CURRENCY_NOTICE = (
    "Currency: USD for every row (ruled for the whole book; the sheet has no Currency column)"
)
LOANS_CURRENCY = "USD"  # D401
PRICING_HEADERS = ("Bid", "Ask", "Mid YTM", "Mid 3Y DM", "YTW", "OAS", "Z-Spread")
INDEX_METRIC_HEADERS = ("Avg Price", "YTM", "3Y DM", "OAS", "Z-Spread")
INDEX_EXTRA_COLUMNS = ("Currency", "OAS", "Z-Spread", "Quote Date")

ISSUER_HEADERS: tuple[str, ...] = (
    "Company",
    "Borrower Name",
    "Core Business Description",
    "Sub-Sector",
    "Sub-Group",
    "Public/Private",
    "Bloomberg",
    "FIGI",
    "Loan Type",
    "Ranking",
    "Rating",
    "Size",
    "Margin",
    "Maturity",
    "Bid",
    "Ask",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "Δ3M",
    "Δ6M",
    "Δ1YR",
    "ΔYTD",
    "Mid YTM",
    "Mid 3Y DM",
)  # all required (default until O-13 is ruled)
BICS_HEADERS: tuple[str, ...] = ("BICS_LEVEL_1_SECTOR_NAME", "BICS_LEVEL_2_INDUSTRY_GROUP_NAME")
SECTOR_AVERAGE_COLUMNS: tuple[str, ...] = (
    "Rating",
    "# Issuers",
    "Size",
    "Margin",
    "Maturity",
    "Bid",
    "Ask",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "Δ3M",
    "Δ6M",
    "Δ1YR",
    "ΔYTD",
    "Mid YTM",
    "Mid 3Y DM",
)
INDEX_COLUMNS: tuple[str, ...] = (
    "Index",
    "Index ID",
    "Market Value ($Bn)",
    "Avg Price",
    "Δ1D",
    "Δ1W",
    "Δ1M",
    "Δ3M",
    "Δ6M",
    "Δ1YR",
    "ΔYTD",
    "YTM",
    "3Y DM",
)
NO_ISSUER_TABLE = "no issuer table"
PEER_LAYOUT = "peer layout: not read"
READ = "rows"
TAB_NOT_FOUND = "tab not found"
HEADER_CHANGED = "header changed: "

_SPANS = ("1D", "1W", "1M", "3M", "6M", "1YR", "YTD")
# Read only on a book with a `Loans` sheet (both of its sheets); a legacy tab never sees them.
_V4_ALIASES: Mapping[str, str] = {
    "Base Rate Index": "Base Rate",
    "Private / Public": "Public/Private",
    "Issue Px": "OID",
    "Bucket / Filter": "Bucket",
    "DM vs Peer (bp)": "DM vs Peer",
}
_V4_COLUMNS = (
    *("Loan Name", "Sponsor", "Domiciled", "Peer Basis", "RV Signal"),
    *("Issue Date", "Peer 3Y DM", "DM vs Peer"),
)
_RATING_HALVES = ("Moody's Rating", "S&P Rating")
_ALIASES: Mapping[str, str] = {
    **dict.fromkeys(sector_rv_refresh.BLOOMBERG_HEADERS, "Bloomberg"),
    "Ratings": "Rating",
    "Size ($Mn)": "Size",
    **{f"Δ {span}": f"Δ{span}" for span in _SPANS},
    "Desk Sector": "Desk Group",
    "Market Value $bn": "Market Value ($Bn)",
    **_V4_ALIASES,
}
_TABLE_NAMES = (*ISSUER_HEADERS, *BICS_HEADERS, *INDEX_EXTRA_COLUMNS, "Composite Rating", "Mid")
_DESK_COLUMNS = ("Group", "Industry", "Sector", "Desk Group", "Asset Class")
_OTHER_COLUMNS = (
    "Coupon",
    "Next Call Date",
    "YTW",
    "Base Rate",
    "Moody's Bucket",
    "BBG Key",
    "OID",
)
_INDEX_ONLY = ("Bucket", "Members")
_ROW_COLUMNS = (*_TABLE_NAMES, *_DESK_COLUMNS, *_OTHER_COLUMNS, *_V4_COLUMNS)
_READ_COLUMNS = (*_ROW_COLUMNS, *_RATING_HALVES)  # the halves become Rating after the read
_CANONICAL: Mapping[str, str] = {
    **{
        workbook.folded(name): name
        for name in (*_ROW_COLUMNS, *SECTOR_AVERAGE_COLUMNS, *INDEX_COLUMNS, *_INDEX_ONLY)
    },
    **{workbook.folded(form): name for form, name in _ALIASES.items()},
}
_V4_FORMS = {workbook.folded(form) for form in (*_V4_ALIASES, *_V4_COLUMNS, "Members")}
_LEGACY_NAMES: Mapping[str, str] = {k: n for k, n in _CANONICAL.items() if k not in _V4_FORMS}
_LOANS_NAMES: Mapping[str, str] = {
    **_CANONICAL,
    **{workbook.folded(half): half for half in _RATING_HALVES},
    "moody\u2019s rating": _RATING_HALVES[0],
}
_MIN_TABLE_HEADERS = 6
_NUMERIC = frozenset(
    {
        "Size",
        "Margin",
        "Coupon",
        "OID",
        "Mid",
        "Members",
        "Peer 3Y DM",
        "DM vs Peer",
        *PRICING_HEADERS,
        "# Issuers",
        "Market Value ($Bn)",
        "Avg Price",
        "YTM",
        "3Y DM",
        *(f"Δ{span}" for span in _SPANS),
    }
)
_ERROR_CODES = frozenset(
    {
        "#NULL!",
        "#DIV/0!",
        "#VALUE!",
        "#REF!",
        "#NAME?",
        "#NUM!",
        "#SPILL!",
        "#CALC!",
        "#GETTING_DATA",
        "#FIELD!",
        "#BLOCKED!",
        "#CONNECT!",
        "#BUSY!",
        "#UNKNOWN!",
        "#EXTERNAL!",
        "#PYTHON!",
    }
)
_NOT_AVAILABLE = re.compile(r"#N/?A(?: (?:N/A|[A-Za-z.]+))*", re.IGNORECASE)
_MAX_LEXEME = 40  # a longer numeric text is never read as a number or a date
# The bound a stored number must meet; the store's decoder imports these, so the two agree.
MAX_NUMBER_TEXT = 40  # longest `str(Decimal)` kept as a number
MAX_NUMBER_EXPONENT = 999  # largest |Decimal.adjusted()| kept as a number
_DECIMAL = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]{1,3})?")
_PARSE_ERRORS = (
    BadZipFile,
    CompressionError,
    SyntaxError,  # xml ParseError subclasses SyntaxError; importing xml here trips bandit B405
    OSError,
    KeyError,
    IndexError,
    ValueError,
    RuntimeError,
    TypeError,
    lzma.LZMAError,
)
_NOTICE_QUOTE = 20  # a Currency notice quotes this many characters of the cell, no more
_MAX_HEADER_TEXT = 64  # no header form is longer, however its spaces are written
_BLANK = workbook.Cell("")
_NO_LIMIT = sys.maxsize


@dataclass(frozen=True)
class RvValue:
    value: str | Decimal | date | None  # None: not supplied
    token: str | None = None  # the cell's text when it was an error token or unreadable

    @property
    def supplied(self) -> bool:
        return self.value is not None


def has_discount_margin_bp_basis(dm: RvValue | None) -> bool:
    """A supported non-percent discount margin with magnitude of at least one bp (D309)."""
    return (
        dm is not None
        and isinstance(dm.value, Decimal)
        and dm.token is None
        and dm.value.copy_abs() >= 1
    )


@dataclass(frozen=True)
class RvRow:
    tab: str
    line: int  # sheet row number, 1-based
    values: Mapping[str, RvValue]
    mid_3y_dm_non_percent: bool = False  # has an unambiguous basis for valuation


@dataclass(frozen=True)
class TrancheIdentity:
    key: str | None
    kind: str
    reason: str | None = None


@dataclass(frozen=True)
class Block:
    """A sector-average or an index-statistics block."""

    tab: str
    line: int  # its header row
    columns: tuple[str, ...]  # canonical names found, in sheet order
    headers: Mapping[str, str]  # canonical -> header text as written
    missing: tuple[str, ...]  # canonical names of its full list not found
    rows: tuple[Mapping[str, RvValue], ...]


@dataclass(frozen=True)
class TabRead:
    tab: str
    result: str
    rows: tuple[RvRow, ...]  # () unless READ, or kept from an earlier read
    headers: Mapping[str, str]  # the issuer table's canonical -> as written
    kept: bool  # the rows are from an earlier read (stale)
    rows_read_at: datetime | None  # the read the rows came from
    sector_averages: tuple[Block, ...]
    index_statistics: tuple[Block, ...]
    notes: tuple[str, ...] = ()
    tab_kind: str = TAB_KIND_LEGACY_ISSUER


@dataclass(frozen=True)
class RvBookRead:
    read_at: datetime
    tabs: tuple[TabRead, ...]  # workbook order
    schema_version: str = SCHEMA_LEGACY_V1
    workbook_as_of_date: date | None = None
    date_source: str = DATE_SOURCE_READ_TIME
    notices: tuple[str, ...] = ()

    def tab(self, name: str) -> TabRead:
        """The tab with this exact title; KeyError when there is none."""
        for found in self.tabs:
            if found.tab == name:
                return found
        raise KeyError(name)

    def rows(self) -> tuple[RvRow, ...]:
        return tuple(row for found in self.tabs for row in found.rows)

    def issuer_tabs(self) -> tuple[TabRead, ...]:
        """Tabs eligible for covered-issuer matching and status (excludes `legacy_peer`)."""
        return tuple(found for found in self.tabs if found.tab_kind != TAB_KIND_LEGACY_PEER)

    def issuer_rows(self) -> tuple[RvRow, ...]:
        """Rows from `issuer_tabs()`, excluding `legacy_peer` tabs."""
        return tuple(row for found in self.issuer_tabs() for row in found.rows)

    def header_changes(self) -> tuple[str, ...]:
        """One line per tab whose header changed, and per kept tab that lost its table."""
        lines: list[str] = []
        for found in self.tabs:
            if found.result.startswith(HEADER_CHANGED):
                lines.append(f"{HEADER_CHANGED}{found.tab}, {found.result[len(HEADER_CHANGED) :]}")
            elif found.kept and found.result in (TAB_NOT_FOUND, NO_ISSUER_TABLE, PEER_LAYOUT):
                lines.append(f"{HEADER_CHANGED}{found.tab}, {found.result}")
        return tuple(lines)


@dataclass(frozen=True)
class _Header:
    kind: str
    number: int
    start: int
    stop: int
    columns: tuple[tuple[int, str, str], ...]  # position, canonical name, as written
    limit: int = _NO_LIMIT  # the row of the next header over these columns


def _at(cells: Sequence[workbook.Cell], position: int) -> workbook.Cell:
    return cells[position] if position < len(cells) else _BLANK


def is_error(text: str) -> bool:
    """An error token as Excel or Bloomberg writes it ("#N/A N/A", "#DIV/0!"): the one rule for a
    cell that is not a value, here and in the rating reader."""
    spaced = " ".join(text.split())
    return spaced.upper() in _ERROR_CODES or _NOT_AVAILABLE.fullmatch(spaced) is not None


def _row_text(row: RvRow, name: str) -> str:
    cell = row.values.get(name, RvValue(None))
    if cell.token is None and isinstance(cell.value, str) and not is_error(cell.value):
        return cell.value.strip()
    return ""


def _notice_text(text: str) -> str:
    """Replace control or line-break characters so untrusted titles or IDs stay on one line."""
    return "".join(" " if not ch.isprintable() else ch for ch in text)


def _signature(row: RvRow) -> tuple[str, str, str]:
    entity = _row_text(row, "Borrower Name") or _row_text(row, "Company")
    maturity = row.values.get("Maturity", RvValue(None)).value
    day = maturity.isoformat() if isinstance(maturity, date) else _row_text(row, "Maturity")
    return workbook.folded(entity), workbook.folded(_row_text(row, "Ranking")), workbook.folded(day)


def assign_tranche_identities(rows: Sequence[RvRow]) -> tuple[TrancheIdentity, ...]:
    """Assign in input order, checking both identifier columns across the entire book."""
    signatures: dict[tuple[str, str], set[tuple[str, str, str]]] = defaultdict(set)
    occurrences: Counter[tuple[str, ...]] = Counter()
    candidates = []
    for row in rows:
        entity, ranking, day = signature = _signature(row)
        fields = (entity, workbook.folded(_row_text(row, "Loan Type")), ranking, day)
        occurrence = occurrences[fields]
        occurrences[fields] += 1
        ids = [
            (kind, value.upper())
            for column, kind in (("FIGI", IDENTITY_FIGI), ("Bloomberg", IDENTITY_BLOOMBERG_ID))
            if (value := _row_text(row, column))
        ]
        for kind, value in ids:
            signatures[kind, value].add(signature)
        if ids:
            candidates.append(ids[0])
        else:
            digest = sha256("\x1f".join((*fields, str(occurrence))).encode()).hexdigest()[:16]
            candidates.append((IDENTITY_UNRESOLVED_EPHEMERAL, f"ephemeral:{digest}"))
    return tuple(
        TrancheIdentity(
            None, IDENTITY_ID_CONFLICT, f"{_CONFLICT_NOTICE}{kind}: {_notice_text(key)}"
        )
        if len(signatures.get((kind, key), ())) > 1
        else TrancheIdentity(key, kind)
        for kind, key in candidates
    )


def tranche_identity(row: RvRow, book_rows: Sequence[RvRow] | None = None) -> TrancheIdentity:
    """Pass book_rows to check conflicts. For an O(N) book pass, use assign_tranche_identities."""
    rows = book_rows or ()
    index = next((i for i, candidate in enumerate(rows) if candidate is row), None)
    if index is None:
        index = rows.index(row) if row in rows else len(rows)
        if index == len(rows):
            rows = (*rows, row)
    return assign_tranche_identities(rows)[index]


def _bounded(text: str) -> bool:
    """A plain decimal short enough to read as a number or a date serial."""
    return len(text) <= _MAX_LEXEME and _DECIMAL.fullmatch(text) is not None


def number_in_bounds(number: Decimal) -> bool:
    """The one bound the reader and the store's decoder share: a finite value whose adjusted
    exponent is within +-`MAX_NUMBER_EXPONENT` and whose `str()` is at most `MAX_NUMBER_TEXT`."""
    return (
        number.is_finite()
        and abs(number.adjusted()) <= MAX_NUMBER_EXPONENT
        and len(str(number)) <= MAX_NUMBER_TEXT
    )


def _shown(cell: workbook.Cell) -> str:
    if (cell.date_format or cell.percent_format) and not _bounded(cell.text):
        return cell.text
    if cell.date_format:
        day = workbook.read_date(cell)
        return cell.text if day is None else day.isoformat()
    return workbook.percent_text(cell.text, None) if cell.percent_format else cell.text


def _number(cell: workbook.Cell) -> RvValue:
    if cell.date_format or not _bounded(cell.text):
        return RvValue(None, token=cell.text)
    if not cell.percent_format:
        return _within_bounds(cell.text, Decimal(cell.text))
    shown = workbook.percent_text(cell.text, None)
    if not shown.endswith("%"):  # outside a double's range: not a percentage as shown
        return RvValue(None, token=cell.text)
    number = Decimal(shown.removesuffix("%"))
    # Text would be the stored fraction, 100x off what the sheet shows: a missing value instead.
    return RvValue(number) if number_in_bounds(number) else RvValue(None, token=cell.text)


def _within_bounds(written: str, number: Decimal) -> RvValue:
    """The number, or the cell's text exactly as written when the store could not hold it."""
    return RvValue(number) if number_in_bounds(number) else RvValue(written)


_DESK_DM_NAMES = frozenset({"Mid 3Y DM", "Peer 3Y DM", "DM vs Peer"})


def _value(name: str, cell: workbook.Cell) -> RvValue:
    if not cell.text:
        return RvValue(None)
    if is_error(cell.text):
        return RvValue(None, token=cell.text)
    if name in _NUMERIC:
        if name in _DESK_DM_NAMES and cell.percent_format:
            return RvValue(None, token=_shown(cell))
        return _number(cell)
    if name in {"Maturity", "Next Call Date", "Quote Date", "Issue Date"}:
        bounded = len(cell.text) <= _MAX_LEXEME and (not cell.date_format or _bounded(cell.text))
        day = workbook.read_date(cell) if bounded else None
        return RvValue(None, token=cell.text) if day is None else RvValue(day)
    return RvValue(_shown(cell))


def _spans(cells: Sequence[workbook.Cell]) -> list[tuple[int, int]]:
    """Runs of cells with no blank cell between them, as (first, one past the last)."""
    spans: list[tuple[int, int]] = []
    start: int | None = None
    for position, cell in enumerate(cells):
        if cell.text and start is None:
            start = position
        elif not cell.text and start is not None:
            spans.append((start, position))
            start = None
    if start is not None:
        spans.append((start, len(cells)))
    return spans


def _fold(text: str) -> str:
    return workbook.folded(text) if len(text) <= _MAX_HEADER_TEXT else ""


def _classify(
    number: int,
    cells: Sequence[workbook.Cell],
    span: tuple[int, int],
    known: Mapping[str, str],
    *,
    loans: bool = False,
) -> _Header | None:
    start, stop = span
    columns = tuple(
        (position, known[key], cells[position].text)
        for position in range(start, stop)
        if (key := _fold(cells[position].text)) in known
    )
    names = {name for _, name, _ in columns}
    row_table = len(names.intersection(_ROW_COLUMNS)) >= _MIN_TABLE_HEADERS
    if {"Rating", "# Issuers"} <= names:
        kind = "sector"
    elif "Index" in names and ("Index ID" in names or names.intersection(INDEX_METRIC_HEADERS)):
        kind = TAB_KIND_INDEX
    elif loans and (row_table or set(LOANS_REQUIRED_HEADERS) <= names):
        kind = TAB_KIND_LOANS
    elif not loans and row_table and "Group" in names and "Borrower Name" not in names:
        kind = TAB_KIND_LEGACY_PEER
    elif not loans and len(names.intersection(ISSUER_HEADERS)) >= _MIN_TABLE_HEADERS:
        kind = TAB_KIND_LEGACY_ISSUER
    else:
        return None
    return _Header(kind, number, start, stop, columns)


def _headers(
    rows: workbook.Rows, *, loans: bool, known: Mapping[str, str] = _LEGACY_NAMES
) -> list[_Header]:
    found: list[_Header] = []
    for number, cells in rows:
        for start, stop in _spans(cells):
            header = _classify(number, cells, (start, stop), known, loans=loans)
            if header is not None:
                found.append(header)
    return found


def _row_line(row: tuple[int, list[workbook.Cell]]) -> int:
    return row[0]


def _limited(headers: list[_Header]) -> list[_Header]:
    """The headers, each with the row of the next header over any of its columns, in one pass
    from the bottom: `nearest` holds each column's nearest later header row."""
    nearest: dict[int, int] = {}
    limits = [_NO_LIMIT] * len(headers)
    end = len(headers)
    while end:
        start = end - 1
        while start and headers[start - 1].number == headers[end - 1].number:
            start -= 1
        for index in range(start, end):
            span = range(headers[index].start, headers[index].stop)
            limits[index] = min(
                (nearest.get(column, _NO_LIMIT) for column in span), default=_NO_LIMIT
            )
        for header in headers[start:end]:
            nearest.update(dict.fromkeys(range(header.start, header.stop), header.number))
        end = start
    return [replace(header, limit=limit) for header, limit in zip(headers, limits, strict=True)]


def _body(rows: workbook.Rows, header: _Header) -> list[tuple[int, list[workbook.Cell]]]:
    """The rows under a header: to the first blank row within its span, the next header row over
    its columns, or the sheet end."""
    found: list[tuple[int, list[workbook.Cell]]] = []
    expected = header.number + 1
    for index in range(bisect_right(rows, header.number, key=_row_line), len(rows)):
        number, cells = rows[index]
        if number >= header.limit or number != expected:
            break
        if not any(_at(cells, i).text for i in range(header.start, header.stop)):
            break
        found.append((number, cells))
        expected += 1
    return found


def _unread_note(rows: workbook.Rows, header: _Header) -> str | None:
    """A note when `_body` stopped at an empty line with rows carrying text in the header's
    columns left below it, before the header's limit; None otherwise."""
    body = _body(rows, header)
    stop = (body[-1][0] if body else header.number) + 1
    if stop >= header.limit:
        return None
    for index in range(bisect_right(rows, stop, key=_row_line), len(rows)):
        number, cells = rows[index]
        if number >= header.limit:
            break
        if any(_at(cells, i).text for i in range(header.start, header.stop)):
            return f"rows below empty line {stop} not read"
    return None


def _first_columns(header: _Header, names: Sequence[str]) -> list[tuple[int, str, str]]:
    seen: set[str] = set()
    kept: list[tuple[int, str, str]] = []
    for position, name, written in header.columns:
        if name in names and name not in seen:
            seen.add(name)
            kept.append((position, name, written))
    return kept


def _block(
    title: str,
    rows: workbook.Rows,
    header: _Header,
    names: Sequence[str],
    extras: Sequence[str] = (),
) -> Block:
    columns = _first_columns(header, (*names, *extras))
    body = tuple(
        MappingProxyType({name: _value(name, _at(cells, pos)) for pos, name, _ in columns})
        for _, cells in _body(rows, header)
    )
    found = tuple(name for _, name, _ in columns)
    return Block(
        title,
        header.number,
        found,
        MappingProxyType({name: written for _, name, written in columns}),
        tuple(name for name in names if name not in found),
        body,
    )


def _header_problem(header: _Header) -> str | None:
    legacy_issuer = header.kind == TAB_KIND_LEGACY_ISSUER
    names = Counter(
        name for _, name, _ in header.columns if not legacy_issuer or name in _TABLE_NAMES
    )
    repeated = [key for key in (_TABLE_NAMES if legacy_issuer else names) if names[key] > 1]
    if repeated:
        return f"{HEADER_CHANGED}repeated {', '.join(repeated)}"
    required = {
        TAB_KIND_LEGACY_ISSUER: ISSUER_HEADERS,
        TAB_KIND_LEGACY_PEER: PEER_REQUIRED_HEADERS,
        TAB_KIND_LOANS: LOANS_REQUIRED_HEADERS,
    }[header.kind]
    if names.keys() & set(_RATING_HALVES):
        if "Rating" in names:
            beside = " or ".join(_RATING_HALVES)
            return f"{HEADER_CHANGED}repeated Rating (a combined column beside {beside})"
        required = tuple(h for r in required for h in (_RATING_HALVES if r == "Rating" else (r,)))
    missing = [name for name in required if name not in names]
    if missing:
        return f"{HEADER_CHANGED}missing {', '.join(missing)}"
    if not legacy_issuer and not names.keys() & set(PRICING_HEADERS):
        return f"{HEADER_CHANGED}missing pricing column"
    return None


def _issuer_rows(title: str, rows: workbook.Rows, header: _Header) -> tuple[RvRow, ...]:
    names = _TABLE_NAMES if header.kind == TAB_KIND_LEGACY_ISSUER else _READ_COLUMNS
    columns = _first_columns(header, names)
    found = []
    for number, cells in _body(rows, header):
        values = {name: _value(name, _at(cells, pos)) for pos, name, _ in columns}
        bp_basis = has_discount_margin_bp_basis(values.get("Mid 3Y DM"))
        found.append(RvRow(title, number, MappingProxyType(values), bp_basis))
    return tuple(found)


def _tab(
    title: str, rows: workbook.Rows, read_at: datetime, headers: list[_Header] | None = None
) -> TabRead:
    headers = _limited(_headers(rows, loans=False)) if headers is None else headers
    averages = tuple(
        _block(title, rows, h, SECTOR_AVERAGE_COLUMNS) for h in headers if h.kind == "sector"
    )
    indexes = tuple(
        _block(title, rows, h, INDEX_COLUMNS, (*INDEX_EXTRA_COLUMNS, *_INDEX_ONLY))
        for h in headers
        if h.kind == TAB_KIND_INDEX
    )
    issuers = [h for h in headers if h.kind in _ROW_KINDS]
    notes = tuple(f"second issuer table at line {h.number} not read" for h in issuers[1:])
    result = NO_ISSUER_TABLE
    found: tuple[RvRow, ...] = ()
    shown: dict[str, str] = {}
    kind = TAB_KIND_INDEX if indexes else TAB_KIND_OTHER
    if issuers:
        first = issuers[0]
        kind = first.kind
        result = _header_problem(first) or READ
        if result == READ:
            names = _TABLE_NAMES if kind == TAB_KIND_LEGACY_ISSUER else _READ_COLUMNS
            found = _issuer_rows(title, rows, first)
            if (unread := _unread_note(rows, first)) is not None:
                notes = (unread, *notes)
            shown = {name: written for _, name, written in _first_columns(first, names)}
    stamp = read_at if result == READ else None
    return TabRead(
        title, result, found, MappingProxyType(shown), False, stamp, averages, indexes, notes, kind
    )


def _workbook_rows(raw: bytes) -> list[tuple[str, workbook.Rows]]:
    try:
        with workbook.reading(cached_formulas=True):
            titles = tuple(workbook.book(raw).sheets)
            return [(t, workbook.sheet_rows(raw, t, exact=True) or []) for t in titles]
    except _PARSE_ERRORS:
        raise MarketFileError("RV book could not be parsed.") from None


def _with_conflict_notices(book: RvBookRead) -> RvBookRead:
    notices = (note for note in book.notices if not note.startswith(_CONFLICT_NOTICE))
    conflicts = dict.fromkeys(i.reason for i in assign_tranche_identities(book.rows()) if i.reason)
    return replace(book, notices=(*notices, *conflicts))


def _v2_headers(headers: list[_Header], *, explicit_index: bool) -> list[_Header]:
    indexes = [header for header in headers if header.kind == TAB_KIND_INDEX]
    if explicit_index and not indexes:
        raise MarketFileError("RV book Index Statistics: no valid index table.")
    for header in indexes:
        counts = Counter(
            n for _, n, _ in header.columns if n in (*INDEX_COLUMNS, *INDEX_EXTRA_COLUMNS)
        )
        if repeated := [name for name, count in counts.items() if count > 1]:
            problem = f"{HEADER_CHANGED}repeated {', '.join(repeated)}"
            raise MarketFileError(f"RV book Index Statistics: {problem}.")
    return indexes if explicit_index else headers


def _titled(sheets: Sequence[tuple[str, workbook.Rows]], name: str) -> str | None:
    """The one sheet with this stripped, casefolded title; None when none; error when several."""
    found = [title for title, _ in sheets if title.strip().casefold() == name]
    if len(found) > 1:
        raise MarketFileError(f"RV book has more than one {found[0].strip()} tab.")
    return found[0] if found else None


def _with_usd(tab: TabRead, *, rows: bool) -> TabRead:
    """R10: `Currency` = USD on every row of a tab whose sheet has no Currency header."""
    usd = {"Currency": RvValue(LOANS_CURRENCY)}
    if rows:
        found = tuple(replace(r, values=MappingProxyType({**r.values, **usd})) for r in tab.rows)
        return replace(tab, rows=found)
    blocks = tuple(
        b
        if "Currency" in b.columns
        else replace(b, rows=tuple(MappingProxyType({**row, **usd}) for row in b.rows))
        for b in tab.index_statistics
    )
    return replace(tab, index_statistics=blocks)


def _label_notice(rows: workbook.Rows, header: int) -> list[str]:
    """R4: cell B2 as written, kept as a notice and used for nothing else. A sheet whose header
    is on row 2 or above has no label above it: B2 is then a data cell."""
    cell = _at(next((cells for number, cells in rows if number == 2), []), 1)
    shown = _notice_text(_shown(cell))
    return [f"Sheet label (Loans!B2): {shown}"] if header > 2 and cell.text.strip() else []


def _text(cell: RvValue) -> str | None:
    """The cell's text: its value, or its token for an error token or unreadable text."""
    return cell.value if isinstance(cell.value, str) else cell.token


def _dashed(values: Mapping[str, RvValue]) -> dict[str, RvValue]:
    """V4: a cell whose whole trimmed text is `-` is `RvValue(None, token="-")`."""
    return {
        name: RvValue(None, "-") if (text := _text(cell)) and text.strip() == "-" else cell
        for name, cell in values.items()
    }


def _rated(values: dict[str, RvValue]) -> dict[str, RvValue]:
    """V2: `Rating` from the two halves' trimmed text (a blank half as `-`), then V4."""
    texts = [(_text(values.pop(half, RvValue(None))) or "").strip() for half in _RATING_HALVES]
    if "Rating" not in values:
        text = " / ".join(t or "-" for t in texts)
        dashes = RvValue(None, "-" if any(texts) else None)
        values["Rating"] = RvValue(text) if any(t not in ("", "-") for t in texts) else dashes
    return _dashed(values)


def _listed(lead: str, items: list[str]) -> list[str]:
    """V9: one notice naming the first 5 rows in sheet order, then how many more."""
    more = f" and {len(items) - 5} more" if len(items) > 5 else ""
    return (
        [f"{lead}: Loans row{'s' * (len(items) > 1)} {', '.join(items[:5])}{more}"] if items else []
    )


def _loans_tab(tab: TabRead) -> tuple[TabRead, list[str]]:
    """V2, V4 and V9 on a `Loans` tab: the halves leave `values` and `headers` and `Rating` takes
    over. A row with no supplied Currency (blank or `-`) is read as USD and named; a Currency
    other than USD is kept as written and named; an error token is left as read, not named."""
    shown = dict(tab.headers)
    pair = [shown.pop(half, None) for half in _RATING_HALVES]
    if None not in pair:
        shown["Rating"] = " / ".join(str(written) for written in pair)
    other: list[str] = []
    blank: list[str] = []
    rows: list[RvRow] = []
    for row in tab.rows:
        values = _rated(dict(row.values))
        if cell := values.get("Currency"):
            text = cell.value.strip() if isinstance(cell.value, str) else None
            if text and text.upper() != LOANS_CURRENCY:
                other.append(f"{row.line} ({_notice_text(text[:_NOTICE_QUOTE])})")
            elif not text and cell.token in (None, "-"):
                blank.append(str(row.line))
                values["Currency"] = RvValue(LOANS_CURRENCY)
        rows.append(replace(row, values=MappingProxyType(values)))
    notices = _listed("Currency other than USD", other) + _listed(
        "Currency blank, read as USD", blank
    )
    return replace(tab, rows=tuple(rows), headers=MappingProxyType(shown)), notices


def _index_tab(
    rows: workbook.Rows, headers: list[_Header], tab: TabRead
) -> tuple[TabRead, list[str]]:
    """V4 and V7 on the index blocks (the body rows are those `_block` read, in the same order),
    and the sheet's notices."""
    zero: list[str] = []
    blocks: list[Block] = []
    for header, block in zip(
        (h for h in headers if h.kind == TAB_KIND_INDEX), tab.index_statistics, strict=True
    ):
        at = {name: pos for pos, name, _ in reversed(header.columns)}
        kept = []
        for (_, cells), values in zip(_body(rows, header), block.rows, strict=True):
            cut = at["Index"]
            rest = [
                _at(cells, i).text.strip() for i in range(header.start, header.stop) if i != cut
            ]
            if all(text in ("", "-") for text in rest):
                continue
            if values.get("Members", RvValue(None)).value == 0:
                zero.append(_notice_text(_shown(_at(cells, cut))))
            else:
                kept.append(MappingProxyType(_dashed(values)))
        blocks.append(replace(block, rows=tuple(kept)))
    lost = [f"Index rows not read (Members 0): {', '.join(zero)}"] if zero else []
    return replace(tab, index_statistics=tuple(blocks)), [GROUP_NOTICE, *lost]


def _lacks_currency(tab: TabRead) -> bool:
    if tab.tab_kind == TAB_KIND_LOANS:
        return "Currency" not in tab.headers
    return any("Currency" not in b.columns for b in tab.index_statistics)


def _read_sheet(
    title: str, rows: workbook.Rows, read_at: datetime, *, is_loans: bool
) -> tuple[TabRead, list[str]]:
    """One read sheet and its notices, before the Currency decision (V8, V9)."""
    known = _LOANS_NAMES if is_loans else _CANONICAL
    headers = _limited(_headers(rows, loans=is_loans, known=known))
    if not is_loans:
        headers = _v2_headers(headers, explicit_index=True)
    tab = _tab(title, rows, read_at, headers)
    if not is_loans:
        return _index_tab(rows, headers, tab)
    if tab.tab_kind != TAB_KIND_LOANS or tab.result != READ:
        raise MarketFileError(f"RV book Loans: {tab.result}.")
    tab, found = _loans_tab(tab)
    return tab, [
        *_label_notice(rows, next(h.number for h in headers if h.kind == TAB_KIND_LOANS)),
        *found,
    ]


def _parse_loans(
    sheets: Sequence[tuple[str, workbook.Rows]], loans: str, read_at: datetime
) -> RvBookRead:
    """R1-R6, R10, V1-V9: the `Loans` rows and the Index Statistics of `Index & Sector RV`; every
    other sheet is ignored with a notice. The book states no date (R4, D400)."""
    index_sheet = _titled(sheets, INDEX_SHEET)
    read = {
        title: _read_sheet(title, rows, read_at, is_loans=title == loans)
        for title, rows in sheets
        if title in (loans, index_sheet)
    }
    every = all(_lacks_currency(tab) for tab, _ in read.values())  # V8: today's one notice
    tabs: list[TabRead] = []
    notices: list[str] = []
    for title, _ in sheets:
        if title not in read:
            notices.append(f"Ignored tab: {_notice_text(title)}")
            continue
        tab, base = read[title]
        notices.extend(base)
        if _lacks_currency(tab):
            named = (
                f"Currency: USD for every row of {_notice_text(title)} "
                "(ruled for the whole book; that sheet has no Currency column)"
            )
            if not every:
                notices.append(named)
            elif CURRENCY_NOTICE not in notices:
                notices.append(CURRENCY_NOTICE)
            tab = _with_usd(tab, rows=tab.tab_kind == TAB_KIND_LOANS)
        tabs.append(tab)
    return RvBookRead(
        read_at, tuple(tabs), SCHEMA_LOANS_V3, None, DATE_SOURCE_READ_TIME, tuple(notices)
    )


def parse_rv_book(raw: bytes, *, read_at: datetime) -> RvBookRead:
    """Read saved values. A `Loans` book is the v3 layout; a book with `Universe` and no `Loans`
    is refused (R7, never a fall-through to the legacy reader); any other book is legacy (R9)."""
    sheets = _workbook_rows(raw)
    loans = _titled(sheets, LOANS_SHEET)
    if loans is None and any(title.strip().casefold() == "universe" for title, _ in sheets):
        raise MarketFileError(UNIVERSE_REFUSAL)
    if loans is not None:
        book = _parse_loans(sheets, loans, read_at)
    else:
        book = RvBookRead(read_at, tuple(_tab(title, rows, read_at) for title, rows in sheets))
    return _with_conflict_notices(book)


def read_rv_book(path: str | Path, *, read_at: datetime) -> RvBookRead:
    """Read the workbook at an absolute `.xlsx` path, read-only. Raises MarketFileError."""
    try:
        checked = market_file.validate_rv_book_path(path)
        raw = market_file._read_bytes(checked)
    except MarketFileError as error:
        raise error from None
    except OSError:
        raise MarketFileError("RV book could not be opened read-only.") from None
    return parse_rv_book(raw, read_at=read_at)


def _kept(current: TabRead, earlier: TabRead) -> TabRead:
    logger.warning("RV book tab %r kept its last good rows: %s", current.tab, current.result)
    return replace(
        current,
        rows=earlier.rows,
        headers=earlier.headers,
        kept=True,
        rows_read_at=earlier.rows_read_at,
        tab_kind=earlier.tab_kind,
    )


def merge_last_good(previous: RvBookRead | None, current: RvBookRead) -> RvBookRead:
    """Keep a tab's earlier rows when this read could not read them (documented fail-open: each
    kept tab logs one warning with its title and reason, never the path)."""
    if (
        previous is None
        or previous.schema_version != current.schema_version
        or current.schema_version != SCHEMA_LEGACY_V1
    ):
        return current
    earlier = {found.tab: found for found in previous.tabs if found.rows}
    tabs: list[TabRead] = []
    for found in current.tabs:
        old = earlier.get(found.tab)
        tabs.append(_kept(found, old) if found.result != READ and old is not None else found)
    present = {found.tab for found in current.tabs}
    for name, old in earlier.items():
        if name not in present:
            gone = TabRead(name, TAB_NOT_FOUND, (), {}, False, None, (), ())
            tabs.append(_kept(gone, old))
    return _with_conflict_notices(replace(current, tabs=tuple(tabs)))
