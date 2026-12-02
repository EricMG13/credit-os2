"""Read the admin's desk market file without refreshing or modifying it."""

from __future__ import annotations

import csv
import io
import os
import stat
from collections.abc import Mapping, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile
from zlib import error as CompressionError

from deploy_vii.inputs import portfolio_export as workbook
from deploy_vii.inputs.csv_text import decode_csv_text
from deploy_vii.platform_io import flags, regular_open
from deploy_vii.preparation import MAX_BYTES


class MarketFileError(ValueError):
    """A rejected market input. Messages can be displayed without its path."""


@dataclass(frozen=True)
class MarketRow:
    line: int
    values: Mapping[str, str]


_HEADER_LABELS: Mapping[str, str] = {
    "Issuer name": "issuer",
    "Ticker": "ticker",
    "CIK": "cik",
    "Instrument": "instrument",
    "Seniority": "seniority",
    "Currency": "currency",
    "Maturity": "maturity",
    "Size": "size",
    "Price": "price",
    "Yield": "yield",
    "DM": "dm",
    "Spread": "spread",
    "Moody's": "moodys",
    "S&P": "sp",
    "Fitch": "fitch",
    "Moody's date": "moodys_date",
    "S&P date": "sp_date",
    "Fitch date": "fitch_date",
}
_COLUMNS = {label.casefold(): key for label, key in _HEADER_LABELS.items()}
_TITLES = {key: label for label, key in _HEADER_LABELS.items()}
_IDENTITY = {"ticker", "cik"}
_REQUIRED = set(_COLUMNS.values()) - _IDENTITY
REQUIRED_COLUMNS: frozenset[str] = frozenset(_REQUIRED)  # a stored row carries every one
_READ_FLAGS = os.O_RDONLY | flags("O_NOFOLLOW", "O_NONBLOCK", "O_CLOEXEC", "O_BINARY")


def _linked(status: os.stat_result) -> bool:
    return stat.S_ISLNK(status.st_mode) or bool(
        getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def validate_path(value: str | Path) -> Path:
    """Require an absolute, direct path to a regular CSV or XLSX file."""
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise MarketFileError("Use an absolute market file path without parent traversal.")
    if path.suffix.casefold() not in {".csv", ".xlsx"}:
        raise MarketFileError("Use a CSV or XLSX market file.")
    try:
        for item in (*reversed(path.parents), path):
            status = item.lstat()
            if _linked(status):
                raise MarketFileError("Market file paths cannot use links.")
    except FileNotFoundError as error:
        raise MarketFileError("Market file was not found.") from error
    except MarketFileError:
        raise
    except (OSError, ValueError) as error:
        raise MarketFileError("Market file path could not be read.") from error
    if not stat.S_ISREG(status.st_mode):
        raise MarketFileError("Market file must be a regular file.")
    return path


def validate_rv_book_path(value: str | Path) -> Path:
    """Apply validate_path's checks; the RV book must also be an .xlsx workbook."""
    try:
        str(value).encode("utf-8")  # the path is stored and logged as text
    except UnicodeEncodeError:
        raise MarketFileError("Market file path could not be read.") from None
    suffix = Path(value).suffix
    if not suffix.isascii() or suffix.lower() != ".xlsx":
        raise MarketFileError("Use an XLSX workbook as the RV book.")
    path = validate_path(value)
    try:
        links = path.lstat().st_nlink
    except OSError:
        raise MarketFileError("Market file path could not be read.") from None
    if links != 1:
        raise MarketFileError("Market file paths cannot use links.")
    return path


def _open_direct(path: Path) -> int:
    if os.open not in os.supports_dir_fd or not flags("O_NOFOLLOW"):
        return regular_open(path, _READ_FLAGS)
    # Keep every lookup relative to an opened directory so no changed path component
    # can turn into a followed link between validation and the final open.
    directory_flags = _READ_FLAGS | flags("O_DIRECTORY")
    with ExitStack() as stack:
        parent = os.open(path.anchor, directory_flags)
        stack.callback(os.close, parent)
        for name in path.parts[1:-1]:
            parent = os.open(name, directory_flags, dir_fd=parent)
            stack.callback(os.close, parent)
        return os.open(path.name, _READ_FLAGS, dir_fd=parent)


def _read_bytes(path: Path) -> bytes:
    with os.fdopen(_open_direct(path), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode):
            raise MarketFileError("Market file must be a regular file.")
        if opened.st_nlink != 1:
            raise MarketFileError("Market file paths cannot use links.")
        if os.name == "nt" and not os.path.samestat(opened, validate_path(path).lstat()):
            raise MarketFileError("Market file changed during the read.")
        if opened.st_size > MAX_BYTES:
            raise MarketFileError("Market file exceeds the input size limit.")
        raw = stream.read(MAX_BYTES + 1)
        finished = os.fstat(stream.fileno())
    if (opened.st_size, opened.st_mtime_ns) != (finished.st_size, finished.st_mtime_ns):
        raise MarketFileError("Market file changed during the read.")
    if len(raw) > MAX_BYTES:
        raise MarketFileError("Market file exceeds the input size limit.")
    return raw


def _column_name(text: str) -> str:
    heading = workbook.folded(text.replace("’", "'"))
    return heading.replace(" rating date", " date").removesuffix(" rating")


def _column_indices(head: Sequence[str]) -> dict[str, int]:
    columns: dict[str, int] = {}
    for position, name in enumerate(head):
        key = _COLUMNS.get(_column_name(name))
        if key is None:
            continue
        if key in columns:
            raise MarketFileError(f"Repeated market column: {_TITLES[key]}.")
        columns[key] = position
    missing = _REQUIRED - columns.keys()
    if not _IDENTITY & columns.keys():
        missing.add("ticker or cik")
    if missing:
        absent = ", ".join(
            sorted((_TITLES.get(key, "Ticker or CIK") for key in missing), key=str.casefold)
        )
        raise MarketFileError(f"Missing market columns: {absent}.")
    return columns


def _records(
    rows: Sequence[tuple[int, Sequence[str]]], columns: Mapping[str, int]
) -> tuple[MarketRow, ...]:
    found: list[MarketRow] = []
    for line, cells in rows:
        if not any(cells):
            continue
        values = {key: cells[index] if index < len(cells) else "" for key, index in columns.items()}
        if not values["instrument"]:
            raise MarketFileError(f"Market row {line} has no instrument.")
        found.append(MarketRow(line, MappingProxyType(values)))
    return tuple(found)


def _csv_records(raw: bytes) -> tuple[MarketRow, ...]:
    text = decode_csv_text(raw).removeprefix("\ufeff")
    if "\0" in text:
        raise MarketFileError("Market CSV contains a NUL character.")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    rows: list[tuple[int, list[str]]] = []
    while True:
        start = reader.line_num + 1
        cells = next(reader, None)
        if cells is None:
            break
        stripped = [cell.strip() for cell in cells]
        if any(stripped):
            rows.append((start, stripped))
    if not rows:
        raise MarketFileError("Market CSV does not contain a header.")
    return _records(rows[1:], _column_indices(rows[0][1]))


def _workbook_text(cell: workbook.Cell) -> str:
    if cell.date_format:
        day = workbook.read_date(cell)
        return cell.text if day is None else day.isoformat()
    return workbook.percent_text(cell.text, None) if cell.percent_format else cell.text


def _xlsx_records(raw: bytes) -> tuple[MarketRow, ...]:
    tables: list[tuple[workbook.Rows, dict[str, int]]] = []
    last_error: MarketFileError | None = None
    with workbook.reading(cached_formulas=True):
        for title in workbook.book(raw).sheets:
            rows = workbook.sheet_rows(raw, title, exact=True) or []
            first = next(
                (i for i, (_, cells) in enumerate(rows) if any(c.text for c in cells)), None
            )
            if first is None:
                continue
            try:
                columns = _column_indices([cell.text for cell in rows[first][1]])
            except MarketFileError as error:
                last_error = error
                continue
            tables.append((rows[first + 1 :], columns))
    if not tables:
        raise last_error or MarketFileError("Market workbook does not contain a header.")
    if len(tables) != 1:
        raise MarketFileError("Market workbook must contain one instrument table.")
    rows, columns = tables[0]
    return _records(
        [(line, [_workbook_text(cell) for cell in cells]) for line, cells in rows], columns
    )


def read_market_file(value: str | Path) -> tuple[MarketRow, ...]:
    """Read one snapshot. Blank cells stay blank and stored zeroes stay zeroes."""
    path = validate_path(value)
    try:
        raw = _read_bytes(path)
    except OSError as error:
        raise MarketFileError("Market file could not be opened read-only.") from error
    parse = _csv_records if path.suffix.casefold() == ".csv" else _xlsx_records
    try:
        return parse(raw)
    except MarketFileError:
        raise
    except (
        BadZipFile,
        CompressionError,
        ParseError,
        OSError,
        KeyError,
        IndexError,
        ValueError,
        RuntimeError,
        csv.Error,
    ) as error:
        raise MarketFileError("Market file could not be parsed.") from error


@dataclass(frozen=True)
class MarketIssuer:
    """A Library issuer and the identifiers held for it."""

    key: str
    name: str
    cik: str = ""
    ticker: str = ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class MatchedMarketRow:
    row: MarketRow
    issuer: str | None


def _cik(text: str) -> str:
    return text.lstrip("0") if text.isascii() and text.isdigit() and len(text) <= 10 else ""


def _name(text: str) -> str:
    return text.strip().casefold()


def _add_identity(index: dict[str, set[str]], value: str, key: str) -> None:
    if value:
        index.setdefault(value, set()).add(key)


def _row_issuer(indices: Sequence[tuple[Mapping[str, set[str]], str]]) -> str | None:
    for index, value in indices:
        hits = index.get(value)
        if hits:
            return next(iter(hits)) if len(hits) == 1 else None
    return None


def match_market_rows(
    rows: Sequence[MarketRow], issuers: Sequence[MarketIssuer]
) -> tuple[MatchedMarketRow, ...]:
    """Join by CIK, then ticker, then exact name or alias. Ambiguity stays unmatched."""
    cik: dict[str, set[str]] = {}
    ticker: dict[str, set[str]] = {}
    name: dict[str, set[str]] = {}
    for issuer in issuers:
        _add_identity(cik, _cik(issuer.cik), issuer.key)
        _add_identity(ticker, _name(issuer.ticker), issuer.key)
        for text in (issuer.name, *issuer.aliases):
            _add_identity(name, _name(text), issuer.key)
    return tuple(
        MatchedMarketRow(
            row,
            _row_issuer(
                (
                    (cik, _cik(row.values.get("cik", ""))),
                    (ticker, _name(row.values.get("ticker", ""))),
                    (name, _name(row.values["issuer"])),
                ),
            ),
        )
        for row in rows
    )
