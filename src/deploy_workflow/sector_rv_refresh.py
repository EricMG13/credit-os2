"""Per-run Sector RV Bloomberg refresh adapter (Slice 3 / D-07).

Engine-layer module (`.importlinter`): imports only stdlib and `deploy_vii.*`. Never imports
`openpyxl` or writes `.xlsx` files; only inspects OOXML bytes and orchestrates an external
Work PC command or injected test double.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import subprocess
import tempfile
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import islice
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, Protocol
from urllib.parse import unquote
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from deploy_vii.contracts import Span
from deploy_vii.inputs import portfolio_export as pe
from deploy_vii.platform_io import flags, regular_open
from deploy_vii.preparation import MAX_BYTES, Extraction, xlsx_content

_LOG = logging.getLogger(__name__)

REFRESH_CMD_ENV = "CREDIT_OS_SECTOR_RV_REFRESH_CMD"
RECEIPT_FILENAME = "sector-rv-refresh.json"
SCHEMA_VERSION = "sector-rv-refresh/1"
MAX_ZIP_MEMBERS = 2_000
DEFAULT_TIMEOUT_S = 180.0
CLOCK_SKEW_SECONDS = 60
MAX_NOTE_CHARS = 240
MAX_LISTED_UNRESOLVED = 20
TOLD = ("CP-0", "CP-3", "CP-6")

MARKET_COLUMNS = (
    "Company",
    "Borrower Name",
    "Bloomberg ID",
    "FIGI",
    "Loan Type",
    "Ranking",
    "Size ($Mn)",
    "Margin",
    "Maturity",
)
# One header, written either way, for all three readers of a desk RV book (Coverage, the Credit
# Snapshot, this inspection; owner decision D207): a tab holding both repeats it. `rv_book` takes
# its alias from here, the lowest layer all three can import (`.importlinter`).
BLOOMBERG_HEADERS = ("Bloomberg ID", "Bloomberg")
DATE_COLUMN_NAMES = frozenset(
    {"as of", "as of date", "date", "observation date", "market date", "pricing date"}
)
META_SHEET_NAMES = frozenset({"scope", "metadata"})

_QUOTED_STR_RX = re.compile(r'"(?:""|[^"])*"')
BLOOMBERG_FORMULA_RX = re.compile(
    r"(?:^|[^A-Za-z0-9_])(?:_xlfn\.)?(?:BDP|BDH|BDS|BQL)\s*\(",
    re.IGNORECASE,
)

_FATAL_EXACT = frozenset(
    {
        "#getting_data",
        "#name?",
        "#value!",
        "#ref!",
        "#calc!",
        "#spill!",
        "#error!",
        "#div/0!",
        "#num!",
        "#null!",
        "#connect!",
        "#field!",
        "#busy!",
        "#blocked!",
    }
)
_FATAL_PREFIXES = (
    "#n/a requesting data",
    "#n/a connection",
    "#n/a authorization",
    "#n/a real time",
    "#n/a limit",
    "#n/a daily capacity",
)
_BENIGN_GAPS = frozenset(
    {
        "#n/a n/a",
        "#n/a field not applicable",
        "#n/a invalid security",
        "#n/a review",
        "#n/a unknown",
    }
)

_UNC_PATH_RX = re.compile(r"\\\\[^\s,;:'\"()\[\]{}]+(?:\\[^\s,;:'\"()\[\]{}]+)*")
_WIN_PATH_RX = re.compile(r"[A-Za-z]:[\\/][^\s,;:'\"()\[\]{}]*")
_PATH_LEAD = r"(?:^|(?<=[\s'\"(=:,\[{]))"
_POSIX_ROOT_RX = re.compile(
    rf"{_PATH_LEAD}/(?:Users|home|private|tmp|var|opt|etc|mnt|Volumes|root|usr)\b[^\s,;:'\"()\[\]{{}}]*"
)
_POSIX_MULTI_RX = re.compile(rf"{_PATH_LEAD}/[A-Za-z0-9._-]+(?:/[^\s,;:'\"()\[\]{{}}]+)+")
_HOME_PATH_RX = re.compile(rf"{_PATH_LEAD}~/[^\s,;:'\"()\[\]{{}}]*")
_SHA_RX = re.compile(r"^[0-9a-f]{64}$")
_VALID_STATUS = frozenset({"refreshed", "failed", "replay_fixture", "not_applicable"})


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _format_utc(dt: datetime) -> str:
    aware = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return aware.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc_iso(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        return None
    return parsed


def sanitize_text(text: str, *, limit: int = MAX_NOTE_CHARS) -> str:
    """Strip local Windows/POSIX paths and control characters, and cap length."""
    cleaned = "".join(" " if ord(ch) < 32 or 127 <= ord(ch) <= 159 else ch for ch in text)
    for rx in (_UNC_PATH_RX, _WIN_PATH_RX, _POSIX_ROOT_RX, _POSIX_MULTI_RX, _HOME_PATH_RX):
        cleaned = rx.sub("[path]", cleaned)
    collapsed = " ".join(cleaned.split())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: limit - 3].rstrip() + "..."


LOANS_SHEET = "loans"
MAX_PEER_ROWS = 30


# --- Data contracts -------------------------------------------------------------------------------


@dataclass(frozen=True)
class RefreshRequest:
    run_id: str
    source_name: str
    source_path: Path
    source_sha256: str
    as_of: str
    requested_at: str
    rows: Mapping[str, tuple[int, ...]] | None = None
    bdp_cells: int | None = None


@dataclass(frozen=True)
class RefresherReply:
    ok: bool
    reset_confirmed: bool
    refreshed_at: str | None = None
    reason: str = ""
    adapter_name: str = ""
    bdp_cells_refreshed: int | None = None


@dataclass(frozen=True)
class RefreshReceipt:
    status: Literal["refreshed", "failed", "replay_fixture", "not_applicable"]
    source_name: str
    original_sha256: str
    snapshot_sha256: str | None = None
    refreshed_at: str | None = None
    observation_dates: tuple[str, ...] = ()
    unresolved_cells: tuple[tuple[str, str], ...] = ()
    reason: str = ""
    adapter_name: str = ""
    row_selective: bool = False


@dataclass(frozen=True)
class SectorRvCheck:
    workbooks: tuple[RefreshReceipt, ...] = ()
    snapshots: Mapping[str, bytes] = field(default_factory=lambda: MappingProxyType({}))
    case_kind: str = ""
    refresh_configured: bool = False
    refused: tuple[str, ...] = ()  # the inspection's sheets not read; not in the receipt


NOT_APPLICABLE = SectorRvCheck(
    workbooks=(),
    snapshots=MappingProxyType({}),
    case_kind="",
    refresh_configured=False,
)


@dataclass(frozen=True)
class InspectedWorkbook:
    source_name: str
    original_sha256: str
    rv_sheets: tuple[str, ...]
    has_bloomberg_formulas: bool
    formula_cells: tuple[str, ...]
    observation_dates: tuple[str, ...]
    classification: Literal["formula_bearing", "replay_fixture"]
    loans_sheets: tuple[str, ...] = ()


@dataclass(frozen=True)
class _RowRefresh:
    original: bytes
    rows: Mapping[str, tuple[int, ...]]
    bdp_cells: int


@dataclass(frozen=True)
class _RefreshSource:
    name: str
    sha256: str
    requested_at: str


@dataclass(frozen=True)
class SectorRvInspection:
    workbooks: tuple[InspectedWorkbook, ...]
    case_kind: str
    refresh_configured: bool
    refused: tuple[str, ...] = ()  # "<file> [worksheet <tab>]: <why>" per sheet not read

    def as_check(self) -> SectorRvCheck:
        if not self.workbooks and not self.refused:
            return NOT_APPLICABLE
        receipts = tuple(
            RefreshReceipt(
                status="replay_fixture" if not book.has_bloomberg_formulas else "not_applicable",
                source_name=book.source_name,
                original_sha256=book.original_sha256,
                observation_dates=book.observation_dates,
                reason=(
                    "static development replay workbook without Bloomberg formulas"
                    if not book.has_bloomberg_formulas
                    else "formula-bearing Sector RV workbook pending live Bloomberg refresh"
                ),
            )
            for book in self.workbooks
        )
        return SectorRvCheck(
            workbooks=receipts,
            snapshots=MappingProxyType({}),
            case_kind=self.case_kind,
            refresh_configured=self.refresh_configured,
            refused=self.refused,
        )


# --- Refresher protocol and Work PC subprocess adapter --------------------------------------------


class SectorRvRefresher(Protocol):
    def refresh(self, request: RefreshRequest, output_path: Path) -> RefresherReply: ...


@dataclass(frozen=True)
class _UnconfiguredRefresher:
    reason: str
    adapter_name: str = "work-pc-unconfigured"

    def refresh(self, request: RefreshRequest, output_path: Path) -> RefresherReply:
        return RefresherReply(
            ok=False,
            reset_confirmed=False,
            refreshed_at=None,
            reason=sanitize_text(self.reason),
            adapter_name=self.adapter_name,
        )


class WorkPcCommandRefresher:
    """Execute the Work PC Bloomberg refresh command (`shell=False`, bounded timeout)."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        adapter_name: str = "work-pc-cmd",
    ) -> None:
        if not argv or any(
            not isinstance(part, str) or not part or "\x00" in part for part in argv
        ):
            raise ValueError("Work PC command argv must be non-empty strings without NUL bytes")
        self.argv = tuple(argv)
        self.timeout_s = timeout_s
        self.adapter_name = adapter_name

    def refresh(self, request: RefreshRequest, output_path: Path) -> RefresherReply:
        cmd = [
            *self.argv,
            "--input",
            str(request.source_path),
            "--output",
            str(output_path),
            "--run-id",
            request.run_id,
            "--as-of",
            request.as_of,
        ]
        try:
            with _row_command_args(request) as row_args:
                done = subprocess.run(
                    [*cmd, *row_args],
                    shell=False,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=self.timeout_s,
                    check=False,
                )
        except subprocess.TimeoutExpired:
            return RefresherReply(
                ok=False,
                reset_confirmed=False,
                reason=f"Work PC Bloomberg refresh timed out after {self.timeout_s:g}s",
                adapter_name=self.adapter_name,
            )
        except (OSError, UnicodeDecodeError) as error:
            _LOG.warning("Work PC Bloomberg refresh failed to start: %s", error)
            return RefresherReply(
                ok=False,
                reset_confirmed=False,
                # The kind only: `sanitize_text` leaves part of a path that holds a space.
                reason=f"Work PC Bloomberg refresh failed to start: {type(error).__name__}",
                adapter_name=self.adapter_name,
            )
        return _parse_command_output(done, self.adapter_name)


@contextmanager
def _row_command_args(request: RefreshRequest) -> Iterator[tuple[str, ...]]:
    if request.rows is None:
        yield ()
        return
    payload = {
        "schema": "sector-rv-rows/1",
        "scope": "rows",
        "sheets": [{"sheet": sheet, "rows": list(nums)} for sheet, nums in request.rows.items()],
        "bdp_cells": request.bdp_cells,
    }
    with tempfile.TemporaryDirectory(
        prefix="sector-rv-rows-", dir=request.source_path.parent
    ) as temp:
        row_list = Path(temp) / "rows.json"
        row_list.write_text(json.dumps(payload), encoding="utf-8")
        yield ("--rows", str(row_list))


def _parse_command_output(
    done: subprocess.CompletedProcess[str], adapter_name: str
) -> RefresherReply:
    payload: dict[str, Any] | None = None
    if done.stdout.strip():
        try:
            loaded = json.loads(done.stdout)
            if isinstance(loaded, dict):
                payload = loaded
        except ValueError:
            payload = None
    if done.returncode != 0:
        detail = ""
        if payload is not None:
            raw_msg = payload.get("reason") or payload.get("note") or ""
            detail = str(raw_msg) if isinstance(raw_msg, str) else ""
        if not detail:
            detail = done.stderr.strip() or done.stdout.strip() or f"exit code {done.returncode}"
        return RefresherReply(
            ok=False,
            reset_confirmed=False,
            reason=sanitize_text(detail),
            adapter_name=adapter_name,
        )
    if payload is None:
        return RefresherReply(
            ok=False,
            reset_confirmed=False,
            reason="Work PC Bloomberg refresh returned malformed JSON",
            adapter_name=adapter_name,
        )
    ok = payload.get("ok") is True
    reset_confirmed = payload.get("reset_confirmed") is True
    raw_ts = payload.get("refreshed_at")
    refreshed_at = raw_ts if isinstance(raw_ts, str) else None
    raw_reason = payload.get("reason") if payload.get("reason") is not None else payload.get("note")
    reason = sanitize_text(raw_reason) if isinstance(raw_reason, str) else ""
    count = payload.get("bdp_cells_refreshed")
    if "bdp_cells_refreshed" in payload and not _valid_cell_count(count):
        return RefresherReply(
            ok=False,
            reset_confirmed=False,
            reason="refresher reported an invalid Bloomberg cell count",
            adapter_name=adapter_name,
        )
    return RefresherReply(
        ok=ok,
        reset_confirmed=reset_confirmed,
        refreshed_at=refreshed_at,
        reason=reason,
        adapter_name=adapter_name,
        bdp_cells_refreshed=count,
    )


def _valid_cell_count(value: object) -> bool:
    return type(value) is int and value >= 0


def _parse_cmd_env(environ: Mapping[str, str]) -> tuple[tuple[str, ...] | None, str]:
    raw = environ.get(REFRESH_CMD_ENV, "").strip()
    if not raw:
        return (
            None,
            (
                f"Work PC Bloomberg refresh adapter is not configured (set {REFRESH_CMD_ENV} "
                "on the Work PC)"
            ),
        )
    if "\x00" in raw:
        return None, f"{REFRESH_CMD_ENV} contains NUL bytes"
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
        except ValueError as error:
            return None, sanitize_text(f"{REFRESH_CMD_ENV} is malformed JSON: {error}")
        if (
            not isinstance(parsed, list)
            or not parsed
            or not all(
                isinstance(item, str) and item.strip() and "\x00" not in item for item in parsed
            )
        ):
            return None, f"{REFRESH_CMD_ENV} must be a non-empty JSON array of strings"
        return tuple(parsed), ""
    return (raw,), ""


def is_refresh_configured(environ: Mapping[str, str]) -> bool:
    argv, _ = _parse_cmd_env(environ)
    return argv is not None


def is_unconfigured(refresher: SectorRvRefresher | None) -> bool:
    return isinstance(refresher, _UnconfiguredRefresher)


def default_refresher(environ: Mapping[str, str]) -> SectorRvRefresher:
    argv, problem = _parse_cmd_env(environ)
    if argv is None:
        return _UnconfiguredRefresher(reason=problem)
    return WorkPcCommandRefresher(argv)


# --- Bounded OOXML inspection ---------------------------------------------------------------------


class _OverLimit(ValueError):
    """A size or member-count limit exceeded: its message is a fixed text built from our own
    constants (no workbook content), so it may reach the reason."""


def _validate_xlsx_bounds(raw: bytes) -> None:
    if len(raw) > MAX_BYTES:
        raise _OverLimit(f"workbook exceeds {MAX_BYTES // (1024 * 1024)} MB limit")
    if not raw.startswith(b"PK\x03\x04"):
        raise ValueError("not an OOXML workbook archive")
    try:
        with ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
    except (BadZipFile, OSError, ValueError) as error:
        raise ValueError(f"invalid OOXML ZIP archive: {error}") from error
    if len(infos) > MAX_ZIP_MEMBERS:
        raise _OverLimit(f"workbook exceeds {MAX_ZIP_MEMBERS:,} ZIP members")


def _column_hits(head: Sequence[pe.Cell]) -> dict[str, list[int]]:
    """Each RV column's positions in a header row."""
    heads = [_fold(cell.text) for cell in head]
    hits: dict[str, list[int]] = {}
    for column in MARKET_COLUMNS:
        forms = BLOOMBERG_HEADERS if column in BLOOMBERG_HEADERS else (column,)
        folded = {_fold(form) for form in forms}
        hits[column] = [i for i, name in enumerate(heads) if name in folded]
    return hits


def _holds_required(hits: Mapping[str, list[int]]) -> bool:
    named = hits["Company"] or hits["Borrower Name"]
    return bool(hits["FIGI"] and hits["Bloomberg ID"] and named)


def market_index(head: Sequence[pe.Cell]) -> dict[str, int] | None:
    """Index RV columns, or return None for missing required or repeated recognized headers."""
    hits = _column_hits(head)
    if any(len(found) > 1 for found in hits.values()) or not _holds_required(hits):
        return None
    return {column: found[0] for column, found in hits.items() if found}


def repeat_refusal(head: Sequence[pe.Cell]) -> str | None:
    """Why a header holding every required RV column is refused: each column it repeats, with the
    cells as headed. None for a header that is read, and for one lacking a required column, which
    is not told apart from a sheet that is no RV sheet."""
    hits = _column_hits(head)
    if not _holds_required(hits):
        return None
    repeated = [
        f"{column} (headed {', '.join(sanitize_text(head[i].text) for i in found)})"
        for column, found in hits.items()
        if len(found) > 1
    ]
    return f"its header row repeats {'; '.join(repeated)}" if repeated else None


# ponytail: ceiling on rows searched per sheet for the RV header (the desk's sits near the top)
HEADER_SEARCH_ROWS = 50


def header_row(
    rows: Iterable[tuple[int, Sequence[pe.Cell]]],
) -> tuple[int, Sequence[pe.Cell]] | None:
    """The first of a sheet's first `HEADER_SEARCH_ROWS` rows, in sheet order, whose cells
    `market_index` accepts or `repeat_refusal` refuses as the RV header: its 1-based number and
    cells. None when no row is."""
    return next(
        (
            (num, cells)
            for num, cells in islice(rows, HEADER_SEARCH_ROWS)
            if market_index(cells) is not None or repeat_refusal(cells) is not None
        ),
        None,
    )


def header_rows(raw: bytes) -> list[tuple[str, int, Sequence[pe.Cell]]]:
    """Each sheet's RV header row (`header_row`): sheet title, 1-based row number, cells."""
    found: list[tuple[str, int, Sequence[pe.Cell]]] = []
    with pe.reading(cached_formulas=True):
        for name in pe.workbook_sheets(raw):
            head = header_row(pe.sheet_rows(raw, name, exact=True) or ())
            if head is not None:
                found.append((name, *head))
    return found


def _rv_header_rows(raw: bytes) -> dict[str, int]:
    """Map RV sheet title -> 1-based header row number."""
    return {name: num for name, num, cells in header_rows(raw) if market_index(cells) is not None}


def _refused_sheets(source_name: str, raw: bytes) -> list[str]:
    """The workbook's sheets refused for a repeated RV column, each named with why, and logged."""
    safe_source = sanitize_text(source_name)
    found = [
        f"{safe_source} [worksheet {sanitize_text(name)}]: {why}"
        for name, _, cells in header_rows(raw)
        if (why := repeat_refusal(cells)) is not None
    ]
    for said in found:
        _LOG.warning("sector rv: sheet not read as a Sector RV sheet: %s", said)
    return found


def _matches_bloomberg_formula(expr: str) -> bool:
    stripped = _QUOTED_STR_RX.sub('""', expr)
    return bool(BLOOMBERG_FORMULA_RX.search(stripped))


def _parse_formula_tag(text: str) -> tuple[str, str, str | None] | None:
    try:
        node = ET.fromstring(text)
    except ET.ParseError:
        return None
    return (node.text or "").strip(), node.attrib.get("t", ""), node.attrib.get("si")


def _collect_shared_bloomberg(spans: Sequence[Span]) -> dict[str, str]:
    shared_bbg: dict[str, str] = {}
    for span in spans:
        if span.data_type == "metadata" or span.formula is None:
            continue
        text = span.formula.strip()
        if not text.startswith("<"):
            continue
        parsed = _parse_formula_tag(text)
        if parsed is None:
            continue
        expr, kind, si = parsed
        if kind == "shared" and si is not None and expr and _matches_bloomberg_formula(expr):
            sheet_part, _, _ = span.locator.partition("!")
            shared_bbg[f"{sheet_part}:{si}"] = expr
    return shared_bbg


def _bloomberg_expression(span: Span, sheet_part: str, shared_bbg: Mapping[str, str]) -> str | None:
    if span.formula is None:
        return None
    text = span.formula.strip()
    if text.startswith("<"):
        parsed = _parse_formula_tag(text)
        if parsed is None:
            return None
        expr, kind, si = parsed
        if expr:
            return expr if _matches_bloomberg_formula(expr) else None
        return shared_bbg.get(f"{sheet_part}:{si}") if kind == "shared" else None
    return text if _matches_bloomberg_formula(text) else None


def _span_locator(span: Span) -> tuple[str, str, int]:
    sheet_part, _, address = span.locator.partition("!")
    sheet_name = unquote(sheet_part.removeprefix("sheet:"))
    return sheet_name, address, _address_row(address)


def _address_row(address: str) -> int:
    digits = address.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")
    return int(digits) if digits.isascii() and digits.isdigit() else 0


def _is_fatal_token(value: str) -> bool:
    folded = _fold(value)
    return folded in _FATAL_EXACT or any(folded.startswith(prefix) for prefix in _FATAL_PREFIXES)


def _is_benign_gap(value: str) -> bool:
    return _fold(value) in _BENIGN_GAPS


def _extract_observation_dates(raw: bytes, rv_headers: Mapping[str, int]) -> tuple[str, ...]:
    dates: set[str] = set()
    with pe.reading(cached_formulas=True):
        for name in pe.workbook_sheets(raw):
            rows = pe.sheet_rows(raw, name, exact=True)
            if not rows:
                continue
            if name in rv_headers:
                _collect_rv_dates(rows, rv_headers[name], dates)
            elif _fold(name) in META_SHEET_NAMES:
                _collect_meta_dates(rows, dates)
    return tuple(sorted(dates))


def _collect_rv_dates(
    rows: Sequence[tuple[int, Sequence[pe.Cell]]], header_row: int, dates: set[str]
) -> None:
    head = next((cells for num, cells in rows if num == header_row), None)
    if head is None:
        return
    date_cols = [i for i, cell in enumerate(head) if _fold(cell.text) in DATE_COLUMN_NAMES]
    for num, cells in rows:
        if num <= header_row:
            continue
        for idx in date_cols:
            if idx < len(cells) and (parsed := pe.read_date(cells[idx])) is not None:
                dates.add(parsed.isoformat())


def _collect_meta_dates(rows: Sequence[tuple[int, Sequence[pe.Cell]]], dates: set[str]) -> None:
    for _, cells in rows:
        for cell in cells:
            if (parsed := pe.read_date(cell)) is not None:
                dates.add(parsed.isoformat())


def _bloomberg_spans(extraction: Extraction) -> Iterable[tuple[Span, str]]:
    shared_bbg = _collect_shared_bloomberg(extraction.spans)
    for span in extraction.spans:
        sheet_part = span.locator.partition("!")[0]
        if (expression := _bloomberg_expression(span, sheet_part, shared_bbg)) is not None:
            yield span, expression


def bloomberg_formula_cells(extraction: Extraction) -> tuple[str, ...]:
    return tuple("!".join(_span_locator(span)[:2]) for span, _ in _bloomberg_spans(extraction))


def _known_not_rv(raw: bytes) -> bool:
    """Whether a file `_validate_xlsx_bounds` refuses is known not to be an RV workbook: it has no
    ZIP signature, so it is no OOXML workbook, or the reader opens it and no sheet has the RV
    headers (including refused repeated headers). A file the reader refuses stays unknown."""
    if not raw.startswith(b"PK\x03\x04"):
        return True
    with pe.reading(cached_formulas=True):
        if not pe.workbook_sheets(raw):
            return False
        return not header_rows(raw)


def inspect_sources(
    files: Mapping[str, bytes], *, case_kind: str, refresh_configured: bool
) -> SectorRvInspection:
    """Pure offline inspection of `.xlsx` sources (zero disk writes or subprocesses). The bounds
    refuse an RV workbook, or a file that cannot be told from one; any other is not ours."""
    books: list[InspectedWorkbook] = []
    refused: list[str] = []
    for name in sorted(files):
        if not name.lower().endswith(".xlsx"):
            continue
        raw = files[name]
        try:
            _validate_xlsx_bounds(raw)
        except ValueError as error:
            if not _known_not_rv(raw):
                raise
            _LOG.info("Sector RV inspection leaves out %s, not an RV workbook: %s", name, error)
            continue
        extraction = xlsx_content(raw)
        with pe.reading(cached_formulas=True):  # one parse for both looks at the headers
            refused += _refused_sheets(name, raw)
            rv_headers = _rv_header_rows(raw)
            loans_sheets = tuple(
                title for title in pe.workbook_sheets(raw) if _fold(title) == LOANS_SHEET
            )
        if not rv_headers:
            continue
        formula_cells = bloomberg_formula_cells(extraction)
        has_bbg = bool(formula_cells)
        obs_dates = _extract_observation_dates(raw, rv_headers)
        books.append(
            InspectedWorkbook(
                source_name=name,
                original_sha256=_sha256(raw),
                rv_sheets=tuple(rv_headers),
                has_bloomberg_formulas=has_bbg,
                formula_cells=formula_cells,
                observation_dates=obs_dates,
                classification="formula_bearing" if has_bbg else "replay_fixture",
                loans_sheets=loans_sheets,
            )
        )
    return SectorRvInspection(
        workbooks=tuple(books),
        case_kind=case_kind,
        refresh_configured=refresh_configured,
        refused=tuple(refused),
    )


# --- Post-refresh verification & refresh execution ------------------------------------------------


def _read_regular_output(output_path: Path) -> tuple[bytes | None, str]:
    try:
        if output_path.is_symlink():
            return None, "refresher output must not be a symlink"
        if not output_path.exists():
            return None, "refresher did not write output workbook"
        fd = regular_open(output_path, os.O_RDONLY | flags("O_NOFOLLOW"))
        with os.fdopen(fd, "rb") as stream:
            if os.fstat(stream.fileno()).st_size > MAX_BYTES:
                return None, f"refreshed workbook exceeds {MAX_BYTES // (1024 * 1024)} MB limit"
            raw = stream.read(MAX_BYTES + 1)
    except OSError as error:
        _LOG.warning("refreshed workbook %s could not be read: %s", output_path, error)
        return None, f"refreshed workbook could not be read safely: {type(error).__name__}"
    if len(raw) > MAX_BYTES:
        return None, f"refreshed workbook exceeds {MAX_BYTES // (1024 * 1024)} MB limit"
    return raw, ""


def _scan_refreshed_spans(
    extraction: Extraction,
    rv_headers: Mapping[str, int],
    rows: Mapping[str, tuple[int, ...]] | None = None,
) -> tuple[str | None, tuple[tuple[str, str], ...], int]:
    """Return `(fatal_error, unresolved_cells, resolved_non_gap_count)`."""
    shared_bbg = _collect_shared_bloomberg(extraction.spans)
    requested = {sheet: set(nums) for sheet, nums in (rows or {}).items()}
    unresolved: list[tuple[str, str]] = []
    resolved = 0
    for span in extraction.spans:
        if span.data_type == "metadata":
            continue
        sheet_part, _, _ = span.locator.partition("!")
        sheet_name, address, row_num = _span_locator(span)
        selected = rows is None or row_num in requested.get(sheet_name, ())
        if not selected and row_num != rv_headers.get(sheet_name):
            continue
        loc = f"{sheet_name}!{address}"
        is_bbg = _bloomberg_expression(span, sheet_part, shared_bbg) is not None
        if is_bbg and not selected:
            continue
        is_rv = sheet_name in rv_headers
        has_formula = span.formula is not None
        if (is_bbg or is_rv) and has_formula and span.cached_value is None:
            kind = "Bloomberg" if is_bbg else "Sector RV"
            return f"{kind} formula at {loc} has no cached value", (), 0
        raw_val = (span.cached_value if has_formula else span.text) or ""
        val = raw_val.strip()
        is_typed_err = span.data_type == "e" and not _is_benign_gap(val)
        if (is_bbg or is_rv) and (_is_fatal_token(val) or is_typed_err):
            reason = (
                f"Bloomberg formula at {loc} returned fatal token {val}"
                if is_bbg
                else f"Sector RV cell {loc} holds fatal token {val}"
            )
            return reason, (), 0
        if is_rv and row_num > rv_headers[sheet_name] and val:
            if _is_benign_gap(val):
                unresolved.append((sanitize_text(loc), sanitize_text(val)))
            elif rows is None or is_bbg:
                resolved += 1
    return None, tuple(unresolved), resolved


def _verify_row_output(scope: _RowRefresh, refreshed: Extraction) -> str | None:
    requested = {sheet: set(nums) for sheet, nums in scope.rows.items()}

    def signatures(
        extraction: Extraction,
    ) -> tuple[Counter[tuple[str, str | None, str, str | None, str | None]], Counter[str]]:
        outside: Counter[tuple[str, str | None, str, str | None, str | None]] = Counter()
        inside: Counter[str] = Counter()
        for span, expression in _bloomberg_spans(extraction):
            sheet, _, row = _span_locator(span)
            if row in requested.get(sheet, ()):
                inside[span.locator] += 1
            else:
                signature = (
                    span.locator,
                    span.formula,
                    expression,
                    span.cached_value,
                    span.data_type,
                )
                outside[signature] += 1
        return outside, inside

    before, original_cells = signatures(xlsx_content(scope.original))
    after, refreshed_cells = signatures(refreshed)
    if before != after:
        return "refresher changed Bloomberg cells outside the request"
    if original_cells != refreshed_cells:
        return "refresher changed which Bloomberg cells were present inside the request"
    return None


def _failed_receipt(
    source_name: str, original_sha256: str, reason: str, adapter_name: str
) -> tuple[RefreshReceipt, None]:
    return (
        RefreshReceipt(
            status="failed",
            source_name=source_name,
            original_sha256=original_sha256,
            reason=sanitize_text(reason),
            adapter_name=sanitize_text(adapter_name, limit=80),
        ),
        None,
    )


def _check_reply_metadata(reply: RefresherReply, requested_at: str) -> tuple[str | None, str]:
    reply_reason = sanitize_text(reply.reason)
    if not reply.ok:
        return None, reply_reason or "Work PC Bloomberg refresh failed"
    if not reply.reset_confirmed:
        return None, reply_reason or "refresher did not confirm Bloomberg reset/refresh"
    ref_dt = _parse_utc_iso(reply.refreshed_at)
    req_dt = _parse_utc_iso(requested_at)
    if ref_dt is None or req_dt is None or ref_dt < req_dt - timedelta(seconds=CLOCK_SKEW_SECONDS):
        return None, "refresher returned invalid or stale refreshed_at UTC timestamp"
    return _format_utc(ref_dt), ""


def _verify_output_content(
    output_bytes: bytes,
    original_sha256: str,
    scope: _RowRefresh | None = None,
) -> tuple[str | None, str | None, tuple[str, ...], tuple[tuple[str, str], ...]]:
    """Return `(snapshot_sha256, error, observation_dates, unresolved_cells)`."""
    snapshot_sha256 = _sha256(output_bytes)
    if snapshot_sha256 == original_sha256:
        return None, "refresher returned the unrefreshed input workbook unchanged", (), ()
    try:
        _validate_xlsx_bounds(output_bytes)
        extraction = xlsx_content(output_bytes)
        rv_headers = _rv_header_rows(output_bytes)
        if scope is not None and (scope_err := _verify_row_output(scope, extraction)) is not None:
            return None, scope_err, (), ()
    except (
        ValueError,
        BadZipFile,
        ET.ParseError,
        KeyError,
        UnicodeDecodeError,
        zlib.error,
        EOFError,
        RuntimeError,
    ) as error:
        reason = "refreshed workbook failed OOXML inspection"
        if isinstance(error, _OverLimit):
            reason = f"{reason}: {error}"
        else:
            _LOG.warning("Refreshed workbook failed OOXML inspection: %s", error, exc_info=error)
        return None, reason, (), ()
    if not rv_headers:
        return None, "refreshed workbook has no Sector RV sheet", (), ()
    fatal, unresolved, resolved = _scan_refreshed_spans(
        extraction, rv_headers, None if scope is None else scope.rows
    )
    if fatal is None and resolved == 0:
        fatal = "no market data values resolved on refreshed Sector RV sheet"
    if fatal is not None:
        return None, fatal, (), ()
    return snapshot_sha256, None, _extract_observation_dates(output_bytes, rv_headers), unresolved


def verify_refreshed_workbook(
    source_name: str,
    original_sha256: str,
    requested_at: str,
    output_path: Path,
    reply: RefresherReply,
) -> tuple[RefreshReceipt, bytes | None]:
    """Validate refresher reply, file safety, OOXML bounds, caches, and error tokens."""
    return _verify_refreshed_workbook(
        _RefreshSource(source_name, original_sha256, requested_at), output_path, reply
    )


def _verify_refreshed_workbook(
    source: _RefreshSource,
    output_path: Path,
    reply: RefresherReply,
    scope: _RowRefresh | None = None,
) -> tuple[RefreshReceipt, bytes | None]:
    adapter = sanitize_text(reply.adapter_name, limit=80)
    refreshed_at, meta_err = _check_reply_metadata(reply, source.requested_at)
    if refreshed_at is None:
        return _failed_receipt(source.name, source.sha256, meta_err, adapter)
    output_bytes, io_err = _read_regular_output(output_path)
    if output_bytes is None:
        return _failed_receipt(source.name, source.sha256, io_err, adapter)
    snapshot_sha256, content_err, obs_dates, unresolved = _verify_output_content(
        output_bytes, source.sha256, scope
    )
    if snapshot_sha256 is None or content_err is not None:
        return _failed_receipt(
            source.name,
            source.sha256,
            content_err or "refreshed workbook failed verification",
            adapter,
        )
    count = reply.bdp_cells_refreshed
    if (
        scope is not None
        and count is not None
        and (not _valid_cell_count(count) or count != scope.bdp_cells)
    ):
        return _failed_receipt(
            source.name,
            source.sha256,
            "refresher reported a different Bloomberg cell count",
            adapter,
        )
    return (
        RefreshReceipt(
            status="refreshed",
            source_name=source.name,
            original_sha256=source.sha256,
            snapshot_sha256=snapshot_sha256,
            refreshed_at=refreshed_at,
            observation_dates=obs_dates,
            unresolved_cells=unresolved,
            reason=sanitize_text(reply.reason),
            adapter_name=adapter,
            row_selective=scope is not None,
        ),
        output_bytes,
    )


def refresh_workbook(  # noqa: PLR0913 - explicit workbook metadata and test clock injection
    source_name: str,
    raw: bytes,
    *,
    run_id: str,
    as_of: str,
    refresher: SectorRvRefresher,
    clock: Callable[[], datetime] | None = None,
    row_scope: _RowRefresh | None = None,
) -> tuple[RefreshReceipt, bytes | None]:
    """Stage a read-only copy of `raw`, invoke `refresher`, and strictly verify output."""
    original_sha256 = _sha256(raw)
    requested_at = _format_utc((clock or _utc_now)())
    with tempfile.TemporaryDirectory(prefix="sector-rv-") as tmp_dir:
        tmp = Path(tmp_dir)
        staged_in = tmp / "staged_in.xlsx"
        staged_out = tmp / "staged_out.xlsx"
        staged_in.write_bytes(raw)
        os.chmod(staged_in, 0o444)
        try:
            request = RefreshRequest(
                run_id=run_id,
                source_name=source_name,
                source_path=staged_in,
                source_sha256=original_sha256,
                as_of=as_of,
                requested_at=requested_at,
                rows=row_scope.rows if row_scope else None,
                bdp_cells=row_scope.bdp_cells if row_scope else None,
            )
            reply = refresher.refresh(request, staged_out)
            return _verify_refreshed_workbook(
                _RefreshSource(source_name, original_sha256, requested_at),
                staged_out,
                reply,
                row_scope,
            )
        finally:
            if staged_in.exists():
                os.chmod(staged_in, 0o600)


class _LoanSelectionError(ValueError):
    """A Loans workbook with no safe per-run refresh scope."""


def _loans_refresh_scope(
    book: InspectedWorkbook, raw: bytes, issuer_name: str | None
) -> _RowRefresh | None:
    if not book.loans_sheets:
        return None
    issuer = _fold(issuer_name or "")
    if len(book.loans_sheets) != 1 or not issuer:
        raise _LoanSelectionError("Loans refresh needs one Loans sheet and an issuer name")
    [sheet] = book.loans_sheets
    with pe.reading(cached_formulas=True):
        rows = pe.sheet_rows(raw, sheet, exact=True) or []
        header = header_row(rows)
    if header is None or sheet not in book.rv_sheets:
        raise _LoanSelectionError("Loans refresh needs a readable RV header")
    head_num, head = header
    name_columns = [
        index for index, cell in enumerate(head) if _fold(cell.text) in {"company", "borrower name"}
    ]
    issuer_rows: list[int] = []
    peers: list[int] = []
    for num, cells in rows:
        if not head_num < num <= 1_048_576:
            continue
        names = {_fold(cells[i].text) for i in name_columns if i < len(cells)} - {""}
        if issuer in names:
            issuer_rows.append(num)
        elif names and len(peers) < MAX_PEER_ROWS:
            peers.append(num)
    if not issuer_rows:
        raise _LoanSelectionError("Loans refresh found no rows matching the issuer")
    selected = set(issuer_rows + peers)
    count = sum(
        title == sheet and _address_row(address) in selected
        for title, address in (cell.rsplit("!", 1) for cell in book.formula_cells)
    )
    if not count:
        raise _LoanSelectionError("Loans refresh found no Bloomberg formulas in the selected rows")
    return _RowRefresh(raw, MappingProxyType({sheet: tuple(sorted(selected))}), count)


def prepare_sources(  # noqa: PLR0913 - explicit run metadata and test clock injection
    files: Mapping[str, bytes],
    *,
    run_id: str,
    as_of: str,
    case_kind: str,
    refresher: SectorRvRefresher | None = None,
    clock: Callable[[], datetime] | None = None,
    issuer_name: str | None = None,
) -> SectorRvCheck:
    """Inspect `.xlsx` sources and execute per-run refresh for formula-bearing RV books."""
    active_refresher = default_refresher(os.environ) if refresher is None else refresher
    configured = not is_unconfigured(active_refresher)
    inspection = inspect_sources(files, case_kind=case_kind, refresh_configured=configured)
    if not inspection.workbooks:
        return inspection.as_check()
    receipts: list[RefreshReceipt] = []
    snapshots: dict[str, bytes] = {}
    for book in inspection.workbooks:
        if not book.has_bloomberg_formulas:
            receipts.append(
                RefreshReceipt(
                    status="replay_fixture",
                    source_name=book.source_name,
                    original_sha256=book.original_sha256,
                    observation_dates=book.observation_dates,
                    reason="static development replay workbook without Bloomberg formulas",
                )
            )
            continue
        raw = files[book.source_name]
        try:
            scope = _loans_refresh_scope(book, raw, issuer_name)
        except _LoanSelectionError as error:
            receipt, _ = _failed_receipt(book.source_name, book.original_sha256, str(error), "")
            receipts.append(receipt)
            continue
        receipt, refreshed_bytes = refresh_workbook(
            book.source_name,
            raw,
            run_id=run_id,
            as_of=as_of,
            refresher=active_refresher,
            clock=clock,
            row_scope=scope,
        )
        receipts.append(receipt)
        if receipt.status == "refreshed" and refreshed_bytes is not None:
            snapshots[book.source_name] = refreshed_bytes
    return SectorRvCheck(
        workbooks=tuple(receipts),
        snapshots=MappingProxyType(snapshots),
        case_kind=case_kind,
        refresh_configured=configured,
        refused=inspection.refused,
    )


# --- Instructions, readiness, and receipt JSON persistence ----------------------------------------


def _refreshed_instruction(item: RefreshReceipt) -> str:
    dates = (
        ", ".join(item.observation_dates) if item.observation_dates else "not stated in workbook"
    )
    lines = [
        (
            f"Sector RV workbook `{item.source_name}` was refreshed via the Work PC Bloomberg "
            f"adapter (refreshed_at: {item.refreshed_at}; pinned snapshot sha256: "
            f"`{item.snapshot_sha256}`; observation dates in workbook: {dates}). Keep "
            "`refreshed_at` separate from market observation dates."
        )
    ]
    if item.row_selective:
        lines.append(
            "Only the selected issuer and peer rows on Loans were refreshed. Bloomberg caches "
            "outside those rows are unchanged and may be stale."
        )
    if item.unresolved_cells:
        listed = [
            f"`{sanitize_text(loc)}` ({sanitize_text(tok)})"
            for loc, tok in item.unresolved_cells[:MAX_LISTED_UNRESOLVED]
        ]
        extra = len(item.unresolved_cells) - MAX_LISTED_UNRESOLVED
        suffix = f"; plus {extra} more in `{RECEIPT_FILENAME}`" if extra > 0 else ""
        lines.append(
            "Per-security vendor gaps remain in the refreshed workbook and must be recorded as "
            f"explicit gaps under `## Gaps` (never interpolated): {', '.join(listed)}{suffix}."
        )
    return "\n".join(lines) + "\n\n"


def _failed_instruction(item: RefreshReceipt) -> str:
    detail = item.reason or "Work PC Bloomberg refresh failed"
    return (
        f"Sector RV workbook `{item.source_name}` failed Bloomberg refresh ({detail}) and was "
        "withheld from this run's pinned sources so stale cached values are not treated as fresh. "
        "Record dependent market and relative-value items under `## Gaps` and proceed with "
        "independent analysis.\n\n"
    )


def _replay_instruction(item: RefreshReceipt) -> str:
    dates = ", ".join(item.observation_dates) if item.observation_dates else "not stated"
    return (
        f"Sector RV workbook `{item.source_name}` is a static development replay without Bloomberg "
        f"formulas (observation dates: {dates}; no live Bloomberg refresh ran). Note this scope "
        "limitation under `## Sources` / `## Gaps`.\n\n"
    )


def instructions(check: SectorRvCheck, module: str) -> str:
    """Module instructions for `CP-0`, `CP-3`, and `CP-6`; `""` when no RV workbook exists."""
    if not check.workbooks or module not in TOLD:
        return ""
    parts: list[str] = []
    for item in check.workbooks:
        if item.status == "refreshed":
            parts.append(_refreshed_instruction(item))
        elif item.status == "failed":
            parts.append(_failed_instruction(item))
        elif item.status == "replay_fixture" and check.case_kind != "synthetic":
            parts.append(_replay_instruction(item))
    return "".join(parts)


def readiness_lines(check: SectorRvCheck) -> tuple[str, ...]:
    lines = [f"SectorRV: not read as a Sector RV sheet: {said}" for said in check.refused]
    for item in check.workbooks:
        if item.status == "refreshed":
            obs = ", ".join(item.observation_dates) if item.observation_dates else "none stated"
            gaps = len(item.unresolved_cells)
            scope = "selected Loans rows refreshed" if item.row_selective else "refreshed"
            lines.append(
                f"SectorRV: {item.source_name}: {scope} at {item.refreshed_at} "
                f"(obs: {obs}; snapshot: {item.snapshot_sha256}; vendor gaps: {gaps})"
            )
        elif item.status == "failed":
            lines.append(
                f"SectorRV: {item.source_name}: FAILED ({item.reason}); stale workbook withheld"
            )
        elif item.status == "replay_fixture":
            lines.append(f"SectorRV: {item.source_name}: static replay fixture (no formulas)")
        else:
            state = "configured" if check.refresh_configured else "not configured"
            lines.append(
                f"SectorRV: {item.source_name}: formula-bearing, pending live refresh "
                f"(adapter {state})"
            )
    return tuple(lines)


def receipt_payload(check: SectorRvCheck) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "case_kind": check.case_kind,
        "refresh_configured": check.refresh_configured,
        "workbooks": [
            {
                "status": item.status,
                "source_name": item.source_name,
                "original_sha256": item.original_sha256,
                "snapshot_sha256": item.snapshot_sha256,
                "refreshed_at": item.refreshed_at,
                "observation_dates": list(item.observation_dates),
                "unresolved_cells": [[loc, tok] for loc, tok in item.unresolved_cells],
                "reason": item.reason,
                "adapter_name": item.adapter_name,
                **({"row_selective": True} if item.row_selective else {}),
            }
            for item in check.workbooks
        ],
    }


def receipt_json_bytes(check: SectorRvCheck) -> bytes:
    return (json.dumps(receipt_payload(check), indent=2) + "\n").encode("utf-8")


def _parse_receipt_entry(entry: object) -> RefreshReceipt:
    if not isinstance(entry, dict):
        raise TypeError("receipt entry must be a JSON object")
    status = entry.get("status")
    source_name = entry.get("source_name")
    original_sha = entry.get("original_sha256")
    snapshot_sha = entry.get("snapshot_sha256")
    refreshed_at = entry.get("refreshed_at")
    obs_raw = entry.get("observation_dates", [])
    unresolved_raw = entry.get("unresolved_cells", [])
    reason = entry.get("reason", "")
    adapter_name = entry.get("adapter_name", "")
    row_selective = entry.get("row_selective", False)
    if status not in _VALID_STATUS:
        raise ValueError(f"invalid receipt status: {status!r}")
    if not isinstance(source_name, str) or not source_name:
        raise ValueError("receipt source_name must be a non-empty string")
    if not isinstance(original_sha, str) or not _SHA_RX.fullmatch(original_sha):
        raise ValueError("receipt original_sha256 must be a 64-hex sha256")
    if snapshot_sha is not None and (
        not isinstance(snapshot_sha, str) or not _SHA_RX.fullmatch(snapshot_sha)
    ):
        raise ValueError("receipt snapshot_sha256 must be None or 64-hex sha256")
    if refreshed_at is not None and _parse_utc_iso(refreshed_at) is None:
        raise ValueError("receipt refreshed_at must be None or UTC ISO-8601")
    if not isinstance(obs_raw, list) or not all(isinstance(d, str) for d in obs_raw):
        raise ValueError("receipt observation_dates must be a list of strings")
    if not isinstance(unresolved_raw, list) or not all(
        isinstance(pair, list) and len(pair) == 2 and all(isinstance(part, str) for part in pair)
        for pair in unresolved_raw
    ):
        raise ValueError("receipt unresolved_cells must be a list of [locator, token] pairs")
    if not isinstance(reason, str) or not isinstance(adapter_name, str):
        raise TypeError("receipt reason and adapter_name must be strings")
    if not isinstance(row_selective, bool):
        raise TypeError("receipt row_selective must be a boolean")
    return RefreshReceipt(
        status=status,
        source_name=source_name,
        original_sha256=original_sha,
        snapshot_sha256=snapshot_sha,
        refreshed_at=refreshed_at,
        observation_dates=tuple(obs_raw),
        unresolved_cells=tuple(
            (sanitize_text(pair[0]), sanitize_text(pair[1])) for pair in unresolved_raw
        ),
        reason=sanitize_text(reason),
        adapter_name=sanitize_text(adapter_name, limit=80),
        row_selective=row_selective,
    )


def load_receipt_document(path: Path) -> tuple[str, bool, tuple[RefreshReceipt, ...]]:
    """Load `(case_kind, refresh_configured, receipts)` from `<run_dir>/sector-rv-refresh.json`."""
    if path.is_symlink():
        raise ValueError("sector-rv-refresh.json must not be a symlink")
    try:
        payload = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        # Published as a gap's reason: an OSError's own text holds the server's path.
        why = type(error).__name__ if isinstance(error, OSError) else error
        raise ValueError(f"cannot read {RECEIPT_FILENAME}: {why}") from error
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"invalid {RECEIPT_FILENAME} schema_version")
    case_kind = payload.get("case_kind", "")
    refresh_configured = payload.get("refresh_configured", False)
    raw_books = payload.get("workbooks")
    if (
        not isinstance(case_kind, str)
        or not isinstance(refresh_configured, bool)
        or not isinstance(raw_books, list)
    ):
        raise TypeError(f"malformed {RECEIPT_FILENAME} header fields")
    return case_kind, refresh_configured, tuple(_parse_receipt_entry(item) for item in raw_books)


def load_receipt(path: Path) -> tuple[RefreshReceipt, ...]:
    """Load `RefreshReceipt` entries from `<run_dir>/sector-rv-refresh.json`."""
    return load_receipt_document(path)[2]
