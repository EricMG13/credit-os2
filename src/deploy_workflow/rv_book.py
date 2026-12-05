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
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from zipfile import BadZipFile
from zlib import error as CompressionError

from deploy_vii.inputs import portfolio_export as workbook
from deploy_workflow import market_file, sector_rv_refresh
from deploy_workflow.market_file import MarketFileError

logger = logging.getLogger(__name__)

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
_ALIASES: Mapping[str, str] = {
    **dict.fromkeys(sector_rv_refresh.BLOOMBERG_HEADERS, "Bloomberg"),
    "Ratings": "Rating",
    "Size ($Mn)": "Size",
    **{f"Δ {span}": f"Δ{span}" for span in _SPANS},
}
_CANONICAL: Mapping[str, str] = {
    **{
        workbook.folded(name): name
        for name in (*ISSUER_HEADERS, *BICS_HEADERS, *SECTOR_AVERAGE_COLUMNS, *INDEX_COLUMNS)
    },
    **{workbook.folded(form): name for form, name in _ALIASES.items()},
}
_TABLE_NAMES = (*ISSUER_HEADERS, *BICS_HEADERS)
_MIN_TABLE_HEADERS = 6
_NUMERIC = frozenset(
    {
        "Size",
        "Margin",
        "Bid",
        "Ask",
        "Mid YTM",
        "Mid 3Y DM",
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


@dataclass(frozen=True)
class RvRow:
    tab: str
    line: int  # sheet row number, 1-based
    values: Mapping[str, RvValue]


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


@dataclass(frozen=True)
class RvBookRead:
    read_at: datetime
    tabs: tuple[TabRead, ...]  # workbook order

    def tab(self, name: str) -> TabRead:
        """The tab with this exact title; KeyError when there is none."""
        for found in self.tabs:
            if found.tab == name:
                return found
        raise KeyError(name)

    def rows(self) -> tuple[RvRow, ...]:
        return tuple(row for found in self.tabs for row in found.rows)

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
    kind: str  # "issuer" | "sector" | "index"
    number: int
    start: int
    stop: int
    columns: tuple[tuple[int, str, str], ...]  # position, canonical name, as written
    texts: frozenset[str]  # folded text of every cell in the span
    limit: int = _NO_LIMIT  # the row of the next header over these columns


def _at(cells: Sequence[workbook.Cell], position: int) -> workbook.Cell:
    return cells[position] if position < len(cells) else _BLANK


def is_error(text: str) -> bool:
    """An error token as Excel or Bloomberg writes it ("#N/A N/A", "#DIV/0!"): the one rule for a
    cell that is not a value, here and in the rating reader."""
    spaced = " ".join(text.split())
    return spaced.upper() in _ERROR_CODES or _NOT_AVAILABLE.fullmatch(spaced) is not None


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


def _value(name: str, cell: workbook.Cell) -> RvValue:
    if not cell.text:
        return RvValue(None)
    if is_error(cell.text):
        return RvValue(None, token=cell.text)
    if name in _NUMERIC:
        return _number(cell)
    if name == "Maturity":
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


def _classify(number: int, cells: Sequence[workbook.Cell], start: int, stop: int) -> _Header | None:
    columns = tuple(
        (position, _CANONICAL[key], cells[position].text)
        for position in range(start, stop)
        if (key := _fold(cells[position].text)) in _CANONICAL
    )
    names = {name for _, name, _ in columns}
    if {"Rating", "# Issuers"} <= names:
        kind = "sector"
    elif {"Index", "Index ID"} <= names:
        kind = "index"
    elif len(names & set(ISSUER_HEADERS)) >= _MIN_TABLE_HEADERS:
        kind = "issuer"
    else:
        return None
    texts = frozenset(_fold(cells[i].text) for i in range(start, stop))
    return _Header(kind, number, start, stop, columns, texts)


def _headers(rows: workbook.Rows) -> list[_Header]:
    found: list[_Header] = []
    for number, cells in rows:
        for start, stop in _spans(cells):
            header = _classify(number, cells, start, stop)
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
) -> Block:
    columns = _first_columns(header, names)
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
    names = [name for _, name, _ in header.columns if name in _TABLE_NAMES]
    repeated = [name for name in _TABLE_NAMES if names.count(name) > 1]
    if repeated:
        return f"{HEADER_CHANGED}repeated {', '.join(repeated)}"
    missing = [name for name in ISSUER_HEADERS if name not in names]
    if missing:
        return f"{HEADER_CHANGED}missing {', '.join(missing)}"
    return None


def _issuer_rows(title: str, rows: workbook.Rows, header: _Header) -> tuple[RvRow, ...]:
    columns = _first_columns(header, _TABLE_NAMES)
    return tuple(
        RvRow(
            title,
            number,
            MappingProxyType({name: _value(name, _at(cells, pos)) for pos, name, _ in columns}),
        )
        for number, cells in _body(rows, header)
    )


def _tab(title: str, rows: workbook.Rows, read_at: datetime) -> TabRead:
    headers = _limited(_headers(rows))
    averages = tuple(
        _block(title, rows, h, SECTOR_AVERAGE_COLUMNS) for h in headers if h.kind == "sector"
    )
    indexes = tuple(_block(title, rows, h, INDEX_COLUMNS) for h in headers if h.kind == "index")
    issuers = [h for h in headers if h.kind == "issuer"]
    notes = tuple(f"second issuer table at line {h.number} not read" for h in issuers[1:])
    result = NO_ISSUER_TABLE
    found: tuple[RvRow, ...] = ()
    shown: dict[str, str] = {}
    if issuers:
        first = issuers[0]
        names = {name for _, name, _ in first.columns}
        problem = _header_problem(first)
        if "group" in first.texts and "Borrower Name" not in names:
            result = PEER_LAYOUT
        elif problem is not None:
            result = problem
        else:
            result = READ
            found = _issuer_rows(title, rows, first)
            if (unread := _unread_note(rows, first)) is not None:
                notes = (unread, *notes)
            shown = {name: written for _, name, written in _first_columns(first, _TABLE_NAMES)}
    stamp = read_at if result == READ else None
    return TabRead(
        title, result, found, MappingProxyType(shown), False, stamp, averages, indexes, notes
    )


def _workbook_rows(raw: bytes) -> list[tuple[str, workbook.Rows]]:
    try:
        with workbook.reading(cached_formulas=True):
            titles = tuple(workbook.book(raw).sheets)
            return [(t, workbook.sheet_rows(raw, t, exact=True) or []) for t in titles]
    except _PARSE_ERRORS:
        raise MarketFileError("RV book could not be parsed.") from None


def parse_rv_book(raw: bytes, *, read_at: datetime) -> RvBookRead:
    """Read every tab of the workbook bytes; one tab failing does not fail the file."""
    tabs = tuple(_tab(title, rows, read_at) for title, rows in _workbook_rows(raw))
    return RvBookRead(read_at, tabs)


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
    )


def merge_last_good(previous: RvBookRead | None, current: RvBookRead) -> RvBookRead:
    """Keep a tab's earlier rows when this read could not read them (documented fail-open: each
    kept tab logs one warning with its title and reason, never the path)."""
    if previous is None:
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
    return RvBookRead(current.read_at, tuple(tabs))
