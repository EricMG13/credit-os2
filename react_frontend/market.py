"""The live application's local market-file reader and its retained snapshots."""

from __future__ import annotations

import functools
import json
import logging
import sqlite3
import stat
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import KW_ONLY, asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast
from urllib.parse import SplitResult

from deploy_vii.inputs.portfolio_export import folded as folded_title
from deploy_workflow import http_base, rv_book
from deploy_workflow.accounts import store as account_store
from deploy_workflow.bics_sectors import BICS
from deploy_workflow.market_file import (
    MarketFileError,
    MarketIssuer,
    REQUIRED_COLUMNS,
    MarketRow,
    match_market_rows,
    read_market_file,
    validate_path,
    validate_rv_book_path,
)
from deploy_workflow.openfigi_check import FigiResult
from deploy_workflow.rv_book import Block, RvBookRead, RvRow, RvValue, TabRead, merge_last_good
from deploy_workflow.rv_matching import Alias, RvIssuer
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store

_LOGGER = logging.getLogger(__name__)

ADMIN_PATH = "/connected/admin/market"
_MAX_SETTINGS_BYTES = 8192

DEFAULT_BANDS: Mapping[str, tuple[float, float]] = MappingProxyType(
    {
        "leverage": (5.5, 7.0),
        "cover": (2.5, 2.0),
        "fcf_debt": (5.0, 0.0),
        "liquidity": (1.5, 1.0),
        "covenant_headroom": (15.0, 5.0),
    }
)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS options (id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reads (
    id INTEGER PRIMARY KEY,
    read_at TEXT NOT NULL,
    path TEXT NOT NULL,
    row_count INTEGER,
    error TEXT
);
CREATE TABLE IF NOT EXISTS retained (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    path TEXT NOT NULL,
    read_at TEXT NOT NULL,
    rows_json TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Options:
    path: str = ""
    interval_minutes: int = 60
    enabled: bool = False
    bands: dict[str, tuple[float, float]] = field(default_factory=lambda: dict(DEFAULT_BANDS))


@dataclass(frozen=True)
class Snapshot:
    """What the desk holds. `rows` is the old flat file's (removed at the cut-over); the other
    fields are the RV desk's, passed by keyword. `repr` never holds the workbook's path."""

    read_at: str | None  # the stored book's read time; None before any successful read
    stale: bool  # file level (invariant I6)
    rows: tuple[MarketRow, ...] = ()
    _: KW_ONLY
    book: RvBookRead | None = None  # the stored book: last good rows per tab
    mapping: Mapping[str, tuple[str, str]] = MappingProxyType({})  # tab title -> (L1, L2)
    aliases: tuple[Alias, ...] = ()
    checks: Mapping[str, FigiResult] = MappingProxyType({})  # OpenFIGI result per FIGI


def _band(key: str, value: object) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise MarketFileError(f"Two temperature boundaries are required for {key}.")
    warm, hot = value
    if type(warm) not in {int, float} or type(hot) not in {int, float}:
        raise MarketFileError(f"Temperature boundaries for {key} must be numbers.")
    try:
        finite = isfinite(warm) and isfinite(hot)
    except OverflowError:
        finite = False
    ordered = warm < hot if key == "leverage" else warm > hot
    if not finite or not ordered:
        raise MarketFileError(f"Temperature boundaries for {key} must be finite and ordered.")
    return float(warm), float(hot)


def parse_options(value: object) -> Options:
    if not isinstance(value, dict) or value.keys() != {
        "path",
        "interval_minutes",
        "enabled",
        "bands",
    }:
        raise MarketFileError(
            "Supply the market path, interval, enabled state and temperature bands."
        )
    path, interval, enabled, bands = (
        value[key] for key in ("path", "interval_minutes", "enabled", "bands")
    )
    if not isinstance(path, str) or len(path) > 4096:
        raise MarketFileError("Invalid market file path.")
    if type(interval) is not int or not 15 <= interval <= 1440:
        raise MarketFileError("Read interval must be 15 to 1,440 minutes.")
    if type(enabled) is not bool or (enabled and not path):
        raise MarketFileError("Select a market file before enabling reads.")
    if not isinstance(bands, dict) or bands.keys() != DEFAULT_BANDS.keys():
        raise MarketFileError("Supply all five credit temperature bands.")
    return Options(path, interval, enabled, {key: _band(key, bands[key]) for key in DEFAULT_BANDS})


class MarketStoreCorrupt(Exception):
    """A stored market row (options or retained read) is malformed. Any malformed part makes the
    whole read an outage, never a partial one; the parse error is chained as the cause."""


def _read_options(db: sqlite3.Connection) -> Options:
    found = db.execute("SELECT value FROM options WHERE id = 1").fetchone()
    if found is None:
        return Options()
    try:
        return parse_options(json.loads(found["value"]))
    except (ValueError, TypeError, MarketFileError) as error:  # MarketFileError is a ValueError
        raise MarketStoreCorrupt("The stored market options are malformed.") from error


def _stored_rows(rows_json: str) -> tuple[MarketRow, ...]:
    entries = json.loads(rows_json)
    if not isinstance(entries, list):
        raise TypeError("the stored rows are not a list")
    rows: list[MarketRow] = []
    for position, entry in enumerate(entries):
        if not isinstance(entry, dict) or type(entry.get("line")) is not int:
            raise ValueError(f"stored row {position} has no integer line")
        values = entry.get("values")
        if (
            not isinstance(values, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in values.items())
            or not REQUIRED_COLUMNS <= values.keys()
        ):
            raise ValueError(f"stored row {position} has no complete string values")
        rows.append(MarketRow(entry["line"], MappingProxyType(values)))
    return tuple(rows)


def _retained(
    db: sqlite3.Connection, options: Options, previous: sqlite3.Row | None, now: datetime
) -> Snapshot:
    found = db.execute("SELECT path, read_at, rows_json FROM retained WHERE id = 1").fetchone()
    if found is None:
        return Snapshot(None, False)
    try:
        read_at = datetime.fromisoformat(found["read_at"])
        if read_at.tzinfo is None:
            raise ValueError("the stored read time has no time zone")
        rows = _stored_rows(found["rows_json"])
    except (ValueError, TypeError) as error:
        raise MarketStoreCorrupt("The stored market read is malformed.") from error
    expired = now >= read_at + timedelta(minutes=options.interval_minutes)
    stale = expired or found["path"] != options.path or bool(previous and previous["error"])
    return Snapshot(found["read_at"], stale, rows)


def _last_read(db: sqlite3.Connection) -> sqlite3.Row | None:
    return cast(
        "sqlite3.Row | None",
        db.execute(
            "SELECT read_at, path, row_count, error FROM reads ORDER BY id DESC LIMIT 1"
        ).fetchone(),
    )


def _store_result(db: sqlite3.Connection, path: str, at: str) -> None:
    try:
        rows = read_market_file(path)
    except MarketFileError as error:
        db.execute(
            "INSERT INTO reads (read_at, path, error) VALUES (?, ?, ?)", (at, path, str(error))
        )
    else:
        payload = json.dumps([{"line": row.line, "values": dict(row.values)} for row in rows])
        db.execute(
            "INSERT OR REPLACE INTO retained (id, path, read_at, rows_json) VALUES (1, ?, ?, ?)",
            (path, at, payload),
        )
        db.execute(
            "INSERT INTO reads (read_at, path, row_count) VALUES (?, ?, ?)", (at, path, len(rows))
        )


class Desk:
    """One worker per live application. Failures keep the last committed instrument table."""

    def __init__(
        self, root: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store = root / "_engine" / "market.sqlite"
        self._clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._worker: threading.Thread | None = None
        self._refresh_now = False

    def _connect(self) -> sqlite3.Connection:
        self._store.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self._store)
        try:
            db.row_factory = sqlite3.Row
            db.executescript(_SCHEMA)
        except BaseException:
            db.close()
            raise
        return db

    def configure(self, options: Options) -> None:
        with self._lock:
            with closing(self._connect()) as db, db:
                before = _read_options(db)
                changed = before.path != options.path
                enabling = options.enabled and not before.enabled
                if options.path and (changed or enabling):
                    validate_path(options.path)
                db.execute(
                    "INSERT OR REPLACE INTO options (id, value) VALUES (1, ?)",
                    (json.dumps(asdict(options)),),
                )
            self._refresh_now |= options.enabled and (changed or enabling)
        self._wake.set()

    def snapshot(self) -> Snapshot:
        with self._lock:
            if not self._store.exists():
                return Snapshot(None, False)
            with closing(self._connect()) as db:
                return _retained(db, _read_options(db), _last_read(db), self._clock())

    def bands(self) -> dict[str, tuple[float, float]]:
        """The admin's current temperature bands; the defaults before any option is saved."""
        with self._lock:
            if not self._store.exists():
                return dict(DEFAULT_BANDS)
            with closing(self._connect()) as db:
                return dict(_read_options(db).bands)

    def admin_status(self, issuers: Sequence[MarketIssuer] = ()) -> dict[str, object]:
        with self._lock:
            if not self._store.exists():
                return _admin_status(Options(), Snapshot(None, False), [], issuers)
            with closing(self._connect()) as db:
                options = _read_options(db)
                snapshot = _retained(db, options, _last_read(db), self._clock())
                reads = [
                    dict(row)
                    for row in db.execute(
                        "SELECT read_at, row_count, error FROM reads ORDER BY id DESC"
                    )
                ]
        return _admin_status(options, snapshot, reads, issuers)

    def refresh_due(self) -> None:
        with self._lock:
            if not self._store.exists():
                return
            with closing(self._connect()) as db, db:
                options = _read_options(db)
                if not options.enabled:
                    return
                now = self._clock()
                previous = _last_read(db)
                if previous and previous["path"] == options.path and not self._refresh_now:
                    due = datetime.fromisoformat(previous["read_at"]) + timedelta(
                        minutes=options.interval_minutes
                    )
                    if now < due:
                        return
                _store_result(db, options.path, now.isoformat())
            self._refresh_now = False

    def _run(self) -> None:
        while not self._stopped.is_set():
            self._wake.clear()
            try:
                self.refresh_due()
            except (OSError, sqlite3.Error):
                _LOGGER.warning("Market reader could not update its local state.")
            self._wake.wait(10)

    def start(self) -> None:
        self._worker = threading.Thread(target=self._run, daemon=True, name="market-file-reader")
        self._worker.start()

    def close(self) -> None:
        self._stopped.set()
        self._wake.set()
        if self._worker is not None:
            self._worker.join(timeout=1)


@contextmanager
def running_desk(root: Path, *, live: bool) -> Iterator[Desk | None]:
    if not live:
        yield None
        return
    desk = Desk(root)
    desk.start()
    try:
        yield desk
    finally:
        desk.close()


def _admin_status(
    options: Options,
    snapshot: Snapshot,
    reads: list[dict[str, object]],
    issuers: Sequence[MarketIssuer],
) -> dict[str, object]:
    return {
        "options": asdict(options),
        "last_read": snapshot.read_at,
        "last_error": reads[0]["error"] if reads else None,
        "row_count": len(snapshot.rows) if snapshot.read_at else None,
        "stale": snapshot.stale,
        "history": reads,
        "unmatched": [
            {
                "line": item.row.line,
                "issuer": item.row.values["issuer"],
                "ticker": item.row.values.get("ticker", ""),
                "cik": item.row.values.get("cik", ""),
                "instrument": item.row.values["instrument"],
            }
            for item in match_market_rows(snapshot.rows, issuers)
            if item.issuer is None
        ],
    }


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def issuer_identities(
    publication: dict[str, Any] | None, signal_root: Path | None
) -> tuple[MarketIssuer, ...]:
    """Use the Library identities plus the explicit Admin links only (R17-15); no automatic
    link is made, and where both name an identifier the Library identifier wins."""
    if publication is None:
        return ()
    run_index = publication["workspace"]["runs"].values()
    by_folder = {row["folder"]: row for row in run_index}
    found: dict[str, list[MarketIssuer]] = {}
    for entry in publication["catalogue"]["real"]:
        record = by_folder.get(entry["id"])
        if record is None:
            continue
        key = record.get("issuerKey") or record["folder"]
        name = _text(entry.get("name")) or _text(record.get("issuer"))
        terms = record.get("issuerTerms")
        aliases = (
            tuple(text for text in terms if isinstance(text, str))
            if isinstance(terms, (list, tuple))
            else ()
        )
        found.setdefault(key, []).append(
            MarketIssuer(key, name, _text(entry.get("cik")), _text(entry.get("ticker")), aliases)
        )
    if signal_root and (signal_root / "signal" / "signal.db").is_file():
        library = {key: tuple(held) for key, held in found.items()}  # before any Signal identity
        with closing(signal_store.open_db(signal_root)) as db:
            for linked in signal_issuers.every(db):
                key = linked.library_key
                if key in found:  # explicit links only; None and UNLINKED are not keys (R17-15)
                    found[key].append(_signal_identity(key, linked, library))
    return tuple(issuer for listed in found.values() for issuer in listed)


def _folded(text: str) -> str:
    return text.strip().casefold()


def _plain_cik(text: str) -> str:
    return text.lstrip("0") if text.isascii() and text.isdigit() and len(text) <= 10 else ""


def _signal_identity(
    key: str, linked: signal_issuers.Issuer, found: Mapping[str, Sequence[MarketIssuer]]
) -> MarketIssuer:
    """A Signal issuer's identifiers for its explicit Library key, leaving out any CIK, name or
    alias that is another Library issuer's own identifier: the Library's identities win (R17-15)."""
    ciks: set[str] = set()
    texts: set[str] = set()
    for other, held in found.items():
        if other != key:
            for one in held:
                ciks.add(_plain_cik(one.cik))
                texts.update(_folded(t) for t in (one.name, one.ticker, *one.aliases))
    cik = linked.cik or ""
    return MarketIssuer(
        key,
        "" if _folded(linked.name) in texts else linked.name,
        "" if _plain_cik(cik) in ciks else cik,
        aliases=tuple(a for a in linked.aliases if _folded(a) not in texts),
    )


def admin_reply(
    handler: http_base.Handler,
    url: SplitResult,
    desk: Desk | None,
    account: account_store.Account | None,
    identities: Callable[[], Sequence[MarketIssuer]],
) -> http_base.Reply | None:
    if url.path != ADMIN_PATH:
        return None
    if desk is None:
        raise http_base.refuse(404, "Market file settings are unavailable here.")
    if account is None or account.disabled:
        raise http_base.refuse(401, "Sign in first.")
    if account.profile_type != "admin":
        raise http_base.refuse(403, "Only an Admin can manage the market file.")
    if url.query or url.fragment:
        raise http_base.refuse(400, "Invalid market settings request.")
    if handler.command not in {"GET", "POST"}:
        raise http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": "GET, POST"})
    if handler.command == "POST":
        try:
            desk.configure(parse_options(handler.json_body(_MAX_SETTINGS_BYTES)))
        except MarketFileError as error:
            raise http_base.refuse(400, str(error)) from None
    return http_base.Reply(200, desk.admin_status(identities()))


# --- The RV desk: store version 2, the read protocol, `configure` ------------------------------
# One owner per rule (phase-b-plan P-9): `rv_issuers` and `tab_stale` are defined here and used by
# the reply serialisers. `RvDesk` is not constructed by anything until the cut-over.
# Every commit that rewrites the stored book raises `state.book_version`; a desk caches its decoded
# book by (book_path, book_read_at, book_version), read in the same transaction as the rest.

_STORE_VERSION = 2
_CONFIGURE_TRIES = 3
_COMMIT_TRIES = 3
_MAX_NUMBER_TEXT = 40
_MAX_EXPONENT = 999  # the reader never keeps a number above 3 exponent digits
_DECODE_ERRORS = (
    ValueError,
    KeyError,
    TypeError,
    IndexError,
    AttributeError,
    InvalidOperation,
    RecursionError,
    OverflowError,
)
_STORE_TABLES = (
    """CREATE TABLE IF NOT EXISTS options (
        id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS reads (
        id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL, row_count INTEGER,
        error TEXT)""",
    """CREATE TABLE IF NOT EXISTS state (
        id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,
        read_requested INTEGER NOT NULL, openfigi INTEGER NOT NULL DEFAULT 0,
        book_path TEXT, book_read_at TEXT, catalog_version INTEGER NOT NULL DEFAULT 0,
        book_version INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS tabs (
        position INTEGER PRIMARY KEY, tab TEXT NOT NULL UNIQUE, result TEXT NOT NULL,
        kept INTEGER NOT NULL, rows_read_at TEXT, headers_json TEXT NOT NULL,
        rows_json TEXT NOT NULL, averages_json TEXT NOT NULL, index_json TEXT NOT NULL,
        notes_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS mapping (
        position INTEGER PRIMARY KEY, tab TEXT NOT NULL, folded TEXT NOT NULL UNIQUE,
        l1 TEXT NOT NULL, l2 TEXT NOT NULL)""",
    # name_key and borrower_key are the two names trimmed and case-folded (the writer fills them)
    """CREATE TABLE IF NOT EXISTS aliases (
        position INTEGER PRIMARY KEY, name TEXT NOT NULL, borrower_name TEXT NOT NULL,
        name_key TEXT NOT NULL, borrower_key TEXT NOT NULL, UNIQUE (name_key, borrower_key))""",
    """CREATE TABLE IF NOT EXISTS identifiers (
        issuer TEXT NOT NULL, tab TEXT NOT NULL, line INTEGER NOT NULL, bloomberg TEXT,
        figi TEXT, stored_at TEXT NOT NULL, PRIMARY KEY (issuer, tab, line))""",
    "CREATE TABLE IF NOT EXISTS figi_checks (figi TEXT PRIMARY KEY, result_json TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS check_runs (
        id INTEGER PRIMARY KEY CHECK (id = 1), ran_at TEXT NOT NULL, book_read_at TEXT,
        failures_json TEXT NOT NULL)""",
)


class _BookUndecodable(sqlite3.DatabaseError):
    """A stored value the desk cannot decode (it is a DatabaseError so `coverage._market` logs
    "market data unavailable" for it, R15-28)."""


@contextmanager
def _decoding(what: str) -> Iterator[None]:
    """Any stored value that cannot be decoded is raised as a sqlite3.DatabaseError (§3.1)."""
    try:
        yield
    except _BookUndecodable:
        raise
    except _DECODE_ERRORS:
        raise _BookUndecodable(f"{what} could not be decoded.") from None


@contextmanager
def _transaction(db: sqlite3.Connection, begin: str = "BEGIN") -> Iterator[None]:
    db.execute(begin)
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


@functools.cache
def _expected_columns() -> dict[str, tuple[tuple[str, str], ...]]:
    """Each version 2 table's (column, type) list, from a scratch database."""
    with closing(sqlite3.connect(":memory:")) as scratch:
        for statement in _STORE_TABLES:
            scratch.execute(statement)
        names = [row[0] for row in scratch.execute("SELECT name FROM sqlite_master")]
        return {
            name: tuple((row[1], row[2]) for row in scratch.execute(f'PRAGMA table_info("{name}")'))
            for name in names
            if not name.startswith("sqlite_")
        }


def _check_existing_tables(db: sqlite3.Connection) -> None:
    """A table already there under a version 2 name must have its columns (no silent adoption)."""
    for name, expected in _expected_columns().items():
        found = tuple((row[1], row[2]) for row in db.execute(f'PRAGMA table_info("{name}")'))
        if found and found != expected:
            raise sqlite3.DatabaseError("The market store has a table of another shape.")


def _migrate(db: sqlite3.Connection) -> None:
    """Bring a store to version 2. The version is read again inside BEGIN IMMEDIATE, so two desks
    opening one old store migrate it once; no `executescript` (it would end the transaction)."""
    if db.execute("PRAGMA user_version").fetchone()[0] == _STORE_VERSION:
        return
    with _transaction(db, "BEGIN IMMEDIATE"):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == _STORE_VERSION:
            return
        if version != 0:
            raise sqlite3.DatabaseError("The market store is of a newer version.")
        _check_existing_tables(db)
        old = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'options'").fetchone()
        for statement in _STORE_TABLES:
            db.execute(statement)
        db.execute("DROP TABLE IF EXISTS retained")  # flat rows cannot be drawn as RV rows (G-21)
        db.execute(
            "INSERT OR IGNORE INTO state (id, revision, read_requested) VALUES (1, 1, ?)",
            (1 if old else 0,),
        )
        db.execute(f"PRAGMA user_version = {_STORE_VERSION}")


def _encode_value(item: RvValue) -> list[str]:
    value = item.value
    if value is None:
        found = ["x"]
    elif isinstance(value, Decimal):
        found = ["n", str(value)]
    elif isinstance(value, date):
        found = ["d", value.isoformat()]
    else:
        found = ["s", value]
    return found if item.token is None else [*found, item.token]


def _operand(item: list[Any], place: int) -> str:
    value = item[place]
    if type(value) is not str:
        raise ValueError("a stored operand is not text")
    return value


def _stored_number(text: str) -> Decimal:
    if len(text) > _MAX_NUMBER_TEXT:
        raise ValueError("a stored number is longer than any the reader keeps")
    number = Decimal(text)
    if not number.is_finite():
        raise ValueError("a stored number is not finite")
    if abs(number.adjusted()) > _MAX_EXPONENT:
        raise ValueError("a stored number is out of range")
    return number


def _decode_value(item: list[Any]) -> RvValue:
    """Strict: operands and tokens are text, numbers finite and short, dates `YYYY-MM-DD`."""
    if type(item) is not list or not item or type(item[0]) is not str:
        raise ValueError("a stored value is not a list")
    kind = item[0]
    if kind == "x":
        if len(item) > 2:
            raise ValueError("a stored value has too many parts")
        return RvValue(None, _operand(item, 1) if len(item) > 1 else None)
    if len(item) not in {2, 3}:
        raise ValueError("a stored value has the wrong number of parts")
    token = _operand(item, 2) if len(item) == 3 else None
    text = _operand(item, 1)
    if kind == "n":
        return RvValue(_stored_number(text), token)
    if kind == "d":
        day = date.fromisoformat(text)
        if day.isoformat() != text:
            raise ValueError("a stored date is not YYYY-MM-DD")
        return RvValue(day, token)
    if kind == "s":
        return RvValue(text, token)
    raise ValueError("unknown stored value kind")


def _encode_cells(cells: Mapping[str, RvValue]) -> dict[str, list[str]]:
    return {name: _encode_value(item) for name, item in cells.items()}


def _stored_text(value: object) -> str:
    if type(value) is not str:
        raise ValueError("a stored field is not text")
    return value


def _whole(value: object) -> int:
    if type(value) is not int:
        raise ValueError("a stored field is not a whole number")
    return value


def _texts(value: object) -> tuple[str, ...]:
    if type(value) is not list:
        raise ValueError("a stored field is not a list")
    return tuple(_stored_text(item) for item in value)


def _text_map(value: object) -> Mapping[str, str]:
    if type(value) is not dict:
        raise ValueError("a stored field is not a map")
    return MappingProxyType(
        {_stored_text(name): _stored_text(item) for name, item in value.items()}
    )


def _stamp(value: object) -> datetime | None:
    """A stored time: None, or ISO-8601 text with its UTC offset."""
    if value is None:
        return None
    found = datetime.fromisoformat(_stored_text(value))
    if found.tzinfo is None:
        raise ValueError("a stored time has no offset")
    return found


def _decode_cells(cells: object) -> Mapping[str, RvValue]:
    if type(cells) is not dict:
        raise ValueError("stored cells are not a map")
    return MappingProxyType(
        {_stored_text(name): _decode_value(item) for name, item in cells.items()}
    )


def _encode_block(block: Block) -> dict[str, object]:
    return {
        "line": block.line,
        "columns": list(block.columns),
        "headers": dict(block.headers),
        "missing": list(block.missing),
        "rows": [_encode_cells(row) for row in block.rows],
    }


def _list_of(value: object) -> list[Any]:
    if type(value) is not list:
        raise ValueError("a stored field is not a list")
    return value


def _decode_block(tab: str, found: Mapping[str, Any]) -> Block:
    return Block(
        tab,
        _whole(found["line"]),
        _texts(found["columns"]),
        _text_map(found["headers"]),
        _texts(found["missing"]),
        tuple(_decode_cells(row) for row in _list_of(found["rows"])),
    )


def _tab_values(position: int, tab: TabRead) -> tuple[object, ...]:
    rows = [{"line": row.line, "values": _encode_cells(row.values)} for row in tab.rows]
    return (
        position,
        tab.tab,
        tab.result,
        int(tab.kept),
        tab.rows_read_at.isoformat() if tab.rows_read_at else None,
        json.dumps(dict(tab.headers)),
        json.dumps(rows),
        json.dumps([_encode_block(block) for block in tab.sector_averages]),
        json.dumps([_encode_block(block) for block in tab.index_statistics]),
        json.dumps(list(tab.notes)),
    )


def _decode_tab(row: Mapping[str, Any]) -> TabRead:
    """Strict: every structural field has the type the encoder wrote, or it is a ValueError."""
    title = _stored_text(row["tab"])
    if row["kept"] not in {0, 1} or type(row["kept"]) is not int:
        raise ValueError("a stored kept mark is not 0 or 1")
    rows = tuple(
        RvRow(title, _whole(found["line"]), _decode_cells(found["values"]))
        for found in _list_of(json.loads(row["rows_json"]))
    )
    return TabRead(
        title,
        _stored_text(row["result"]),
        rows,
        _text_map(json.loads(row["headers_json"])),
        bool(row["kept"]),
        _stamp(row["rows_read_at"]),
        tuple(_decode_block(title, found) for found in _list_of(json.loads(row["averages_json"]))),
        tuple(_decode_block(title, found) for found in _list_of(json.loads(row["index_json"]))),
        _texts(json.loads(row["notes_json"])),
    )


def _decode_book(state: Mapping[str, Any], tabs: Sequence[Mapping[str, Any]]) -> RvBookRead | None:
    """The stored book; None before any read. Raises _BookUndecodable for a damaged value."""
    if state["book_read_at"] is None:
        return None
    with _decoding("The stored RV book"):
        return RvBookRead(
            datetime.fromisoformat(state["book_read_at"]), tuple(_decode_tab(row) for row in tabs)
        )


def figi_result_json(result: FigiResult) -> str:
    return json.dumps(
        {
            "figi": result.figi,
            "checked_names": list(result.checked_names),
            "flags": list(result.flags),
            "returned_name": result.returned_name,
            "market_sector": result.market_sector,
            "security_type": result.security_type,
            "failure": result.failure,
        }
    )


def figi_result_from_json(text: str) -> FigiResult:
    found = json.loads(text)
    return FigiResult(
        found["figi"],
        tuple(found["checked_names"]),
        tuple(found["flags"]),
        found["returned_name"],
        found["market_sector"],
        found["security_type"],
        found["failure"],
    )


@dataclass(frozen=True)
class _Stored:
    """Every table a status or a snapshot needs, read in one transaction (invariant I7). `tabs` is
    None when the desk's cached decoded book has this state's key (then `book` holds it)."""

    options: Options
    state: dict[str, Any]
    last: dict[str, Any] | None  # the latest attempt, whatever its path
    reads: tuple[dict[str, Any], ...]  # every attempt, newest first (only when asked)
    tabs: tuple[dict[str, Any], ...] | None
    mapping: tuple[dict[str, Any], ...]
    aliases: tuple[dict[str, Any], ...]
    checks: tuple[str, ...]
    book: RvBookRead | None = None


def _all(db: sqlite3.Connection, sql: str) -> tuple[dict[str, Any], ...]:
    return tuple(dict(row) for row in db.execute(sql))


def _state(db: sqlite3.Connection) -> dict[str, Any]:
    row = db.execute("SELECT * FROM state WHERE id = 1").fetchone()
    if row is None:
        raise ValueError("the store has no state row")
    return dict(row)


def _book_key(state: Mapping[str, Any]) -> tuple[object, object, object]:
    return state["book_path"], state["book_read_at"], state["book_version"]


def _load(db: sqlite3.Connection, *, history: bool, cached: object) -> _Stored:
    with _transaction(db), _decoding("The market store"):
        last = db.execute("SELECT * FROM reads ORDER BY read_at DESC, id DESC LIMIT 1").fetchone()
        state = _state(db)
        return _Stored(
            _read_options(db),
            state,
            None if last is None else dict(last),
            _all(db, "SELECT read_at, row_count, error FROM reads ORDER BY read_at DESC, id DESC")
            if history
            else (),
            None
            if _book_key(state) == cached
            else _all(db, "SELECT * FROM tabs ORDER BY position"),
            _all(db, "SELECT tab, l1, l2 FROM mapping ORDER BY position"),
            _all(db, "SELECT name, borrower_name FROM aliases ORDER BY position"),
            tuple(row[0] for row in db.execute("SELECT result_json FROM figi_checks")),
        )


def _file_stale(stored: _Stored, now: datetime) -> bool:
    """I6, and a book stamped later than the clock (a clock set back) is stale."""
    read_at = stored.state["book_read_at"]
    if read_at is None:
        return False
    start = datetime.fromisoformat(read_at)
    expired = start > now or now >= start + timedelta(minutes=stored.options.interval_minutes)
    failed = bool(stored.last and stored.last["error"])
    return expired or failed or stored.state["book_path"] != stored.options.path


def _snapshot(stored: _Stored, now: datetime) -> Snapshot:
    """Decode what was read; any undecodable value is raised as a sqlite3.DatabaseError."""
    with _decoding("A stored market value"):
        stale = _file_stale(stored, now)
        checks = [figi_result_from_json(text) for text in stored.checks]
        book = stored.book if stored.tabs is None else _decode_book(stored.state, stored.tabs)
        return Snapshot(
            stored.state["book_read_at"],
            stale,
            book=book,
            mapping=MappingProxyType(
                {row["tab"]: (row["l1"], row["l2"]) for row in stored.mapping}
            ),
            aliases=tuple(Alias(row["name"], row["borrower_name"]) for row in stored.aliases),
            checks=MappingProxyType({result.figi: result for result in checks}),
        )


def rv_issuers(identities: Sequence[MarketIssuer]) -> tuple[RvIssuer, ...]:
    """The issuers for matching: each key's non-empty names and aliases, first seen, one per
    folded form. A CIK and a ticker are not names (G-22)."""
    names: dict[str, dict[str, str]] = {}
    for one in identities:
        held = names.setdefault(one.key, {})
        for text in (one.name, *one.aliases):
            if _folded(text):
                held.setdefault(_folded(text), text)
    return tuple(RvIssuer(key, tuple(held.values())) for key, held in names.items())


def tab_stale(snapshot: Snapshot, tab: str) -> bool:
    """File stale, or this tab's rows are kept from an earlier read (I6). A title the book does
    not hold has no rows of its own, so only the file mark applies."""
    if snapshot.book is None:
        return snapshot.stale
    try:
        kept = snapshot.book.tab(tab).kept
    except KeyError:
        kept = False
    return snapshot.stale or kept


def _tab_sector(snapshot: Snapshot, title: str) -> dict[str, str] | None:
    wanted = folded_title(title)
    for name, (l1, l2) in snapshot.mapping.items():
        if folded_title(name) == wanted:
            return {"l1": l1, "l2": l2}
    return None


def _rv_admin_status(
    stored: _Stored | None, snapshot: Snapshot, reader: str, in_flight_since: datetime | None
) -> dict[str, object]:
    """The status of what is stored. The sections that need matching or the OpenFIGI check
    (`unmatched`, `unmatched_borrowers`, `sector_notes`, `openfigi`) are not drawn here: the admin
    actions add them computed, and no empty value stands in for them."""
    options = Options() if stored is None else stored.options
    reads = [] if stored is None else [dict(row) for row in stored.reads]
    book = snapshot.book
    held = () if book is None else book.tabs
    return {
        "options": asdict(options),
        "last_read": snapshot.read_at,
        "last_error": reads[0]["error"] if reads else None,
        "row_count": sum(len(tab.rows) for tab in held) if snapshot.read_at else None,
        "stale": snapshot.stale,
        "history": reads,
        "reader": reader,
        "in_flight_since": None if in_flight_since is None else in_flight_since.isoformat(),
        "tabs": [
            {
                "tab": tab.tab,
                "result": tab.result,
                "rows": len(tab.rows),
                "kept": tab.kept,
                "rows_read_at": tab.rows_read_at.isoformat() if tab.rows_read_at else None,
                "notes": list(tab.notes),
                "sector": _tab_sector(snapshot, tab.tab),
            }
            for tab in held
        ],
        "header_changes": [] if book is None else list(book.header_changes()),
        "bics": {l1: list(groups) for l1, groups in BICS.items()},
        "mapping": [{"tab": tab, "l1": l1, "l2": l2} for tab, (l1, l2) in snapshot.mapping.items()],
        "aliases": [
            {"name": alias.name, "borrower_name": alias.borrower_name} for alias in snapshot.aliases
        ],
    }


def _refuse_links(store: Path) -> None:
    """The store directory and file are ours: neither may be a link."""
    for item in (store.parent, store):
        try:
            linked = stat.S_ISLNK(item.lstat().st_mode)
        except FileNotFoundError:
            continue
        if linked:
            raise sqlite3.DatabaseError("The market store path cannot use links.")


def _due(now: datetime, interval: timedelta, requested: bool, latest: str | None) -> bool:
    """A read is due when asked for, when the path has no attempt stamped at or before the clock
    (none yet, or the clock was set back past all of them), or one interval after the latest
    such attempt. A book stamped later than the clock is stale, but it does not force reads."""
    if requested or latest is None:
        return True
    return now >= datetime.fromisoformat(latest) + interval


class RvDesk:
    """One worker per live application. The stored book is the last good rows of each RV book tab
    (invariants I1 to I12 of the Phase B plan: the lock is held only around sqlite work, a read
    commits only for the settings it started with, last good never crosses files)."""

    def __init__(
        self, root: Path, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._store = root / "_engine" / "market.sqlite"
        self._clock = clock
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._worker: threading.Thread | None = None
        self._reading_since: datetime | None = None  # a read is in flight in this desk (I5)
        self._failed: tuple[int, datetime] | None = None  # (revision, time) of a failed commit
        self._cache: tuple[object, RvBookRead | None] = (None, None)  # (book key, decoded book)
        self._fill = threading.Lock()  # one decode per key (not the store lock)

    def _connect(self) -> sqlite3.Connection:
        _refuse_links(self._store)
        self._store.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self._store, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            _migrate(db)
        except BaseException:
            db.close()
            raise
        return db

    def _stored(self, *, history: bool) -> _Stored | None:
        cache = self._cache
        with self._lock:
            if not self._store.exists():
                return None
            with closing(self._connect()) as db:
                stored = _load(db, history=history, cached=cache[0])
        return replace(stored, book=cache[1])

    def _snapshot_of(self, stored: _Stored) -> Snapshot:
        """Decode, once per book key however many callers ask at once (never under the store
        lock): the others wait on `_fill` and then use the cached book."""
        if stored.tabs is None:
            return _snapshot(stored, self._clock())
        key = _book_key(stored.state)
        with self._fill:
            if self._cache[0] == key:
                stored = replace(stored, tabs=None, book=self._cache[1])
            snapshot = _snapshot(stored, self._clock())
            if stored.tabs is not None:
                self._cache = (key, snapshot.book)
        return snapshot

    def _settings(self) -> tuple[Options, int]:
        """The saved options and revision; a store not yet made reads as its starting state."""
        stored = self._stored(history=False)
        return (Options(), 1) if stored is None else (stored.options, stored.state["revision"])

    def _save_options(self, options: Options, before: Options, revision: int) -> bool:
        """Store the options if nothing changed since `before` was read; True when stored."""
        changed = before.path != options.path
        enabling = options.enabled and not before.enabled
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            with _decoding("The market store"):
                state = _state(db)
                if (_read_options(db), state["revision"]) != (before, revision):
                    return False
            db.execute(
                "INSERT OR REPLACE INTO options (id, value) VALUES (1, ?)",
                (json.dumps(asdict(options)),),
            )
            raised = changed or options.enabled != before.enabled
            db.execute(
                "UPDATE state SET revision = revision + ?, read_requested = ? WHERE id = 1",
                (int(raised), int(bool(state["read_requested"]) or changed or enabling)),
            )
        return True

    def configure(self, options: Options) -> None:
        """Store new options. The file-system check of the path runs with no lock held; the
        store then re-checks that nobody else saved meanwhile (a few tries, then it asks again)."""
        for _ in range(_CONFIGURE_TRIES):
            before, revision = self._settings()
            changed = before.path != options.path
            enabling = options.enabled and not before.enabled
            if options.path and (changed or enabling):
                validate_rv_book_path(options.path)
            if self._save_options(options, before, revision):
                self._wake.set()
                return
        raise MarketFileError("The settings changed while saving; save them again.")

    def snapshot(self) -> Snapshot:
        stored = self._stored(history=False)
        return Snapshot(None, False) if stored is None else self._snapshot_of(stored)

    def bands(self) -> dict[str, tuple[float, float]]:
        """The admin's current temperature bands; the defaults before any option is saved."""
        stored = self._stored(history=False)
        return dict(DEFAULT_BANDS) if stored is None else dict(stored.options.bands)

    def admin_status(self, issuers: Sequence[MarketIssuer] = ()) -> dict[str, object]:
        """The admin page's status. `issuers` feeds the matching sections (added by T5a2)."""
        del issuers
        stored = self._stored(history=True)
        snapshot = Snapshot(None, False) if stored is None else self._snapshot_of(stored)
        worker = self._worker
        reader = "not started" if worker is None else "running" if worker.is_alive() else "stopped"
        return _rv_admin_status(stored, snapshot, reader, self._reading_since)

    def _begin_read(self) -> tuple[str, int, datetime] | None:
        """Step 1: the path, revision and time of a read that is due, marked in flight."""
        with self._lock:
            if self._reading_since is not None or not self._store.exists():
                return None
            with closing(self._connect()) as db, _transaction(db), _decoding("The market store"):
                options = _read_options(db)
                state = _state(db)
                now = self._clock()
                attempts = db.execute(
                    "SELECT read_at FROM reads WHERE path = ? ORDER BY read_at DESC, id DESC",
                    (options.path,),
                )
                latest = next(
                    (
                        row["read_at"]
                        for row in attempts
                        if datetime.fromisoformat(row["read_at"]) <= now
                    ),
                    None,
                )
                interval = timedelta(minutes=options.interval_minutes)
                due = _due(now, interval, bool(state["read_requested"]), latest)
                failed = self._failed
                waiting = (
                    failed is not None
                    and failed[0] == state["revision"]
                    and failed[1] <= now < failed[1] + interval
                )
            if not options.enabled or not due or waiting:
                return None
            self._reading_since = now
            return options.path, state["revision"], now

    def _read_book(self, path: str, at: datetime) -> RvBookRead | str:
        """Step 2, no lock held: the book, or the error text to record for this attempt.

        Documented fail-open (P-3, A-R1b): any exception from the reader is logged with its
        traceback and recorded as the attempt's error; the stored book is kept and the loop goes
        on. The file layer's own messages never hold the path."""
        try:
            return rv_book.read_rv_book(path, read_at=at)
        except MarketFileError as error:
            _LOGGER.warning("RV book read refused: %s", error)
            return str(error)
        except Exception as error:  # the documented fail-open above: recorded and logged
            _LOGGER.exception("RV book read raised %s.", type(error).__name__)
            return f"RV book could not be read: {type(error).__name__}."

    def _previous(self, path: str) -> tuple[object, RvBookRead | None]:
        """The stored book's key, and the book itself when it is of this path (I4). The rows are
        fetched under the lock and decoded after it; a book that cannot be decoded, however
        damaged or deep, is None with a logged warning (P-13)."""
        cache = self._cache
        with self._lock, closing(self._connect()) as db, _transaction(db), _decoding("The store"):
            state = _state(db)
            key = _book_key(state)
            fetch = state["book_path"] == path and state["book_read_at"] is not None
            tabs = (
                _all(db, "SELECT * FROM tabs ORDER BY position")
                if fetch and key != cache[0]
                else ()
            )
        if not fetch:
            return key, None
        if key == cache[0]:
            return key, cache[1]
        with self._fill:
            if self._cache[0] == key:
                return key, self._cache[1]
            try:
                book = _decode_book(state, tabs)
            except _BookUndecodable:
                _LOGGER.warning(
                    "The stored RV book could not be decoded; it is not carried forward."
                )
                return key, None
            self._cache = (key, book)
        return key, book

    def _commit_read(
        self,
        path: str,
        revision: int,
        at: datetime,
        outcome: RvBookRead | str,
        prepared: tuple[object, list[tuple[object, ...]]] | None,
    ) -> bool:
        """Step 3: one transaction, only for the settings the read started with (I2). False when
        the stored book changed since `prepared` was made (the caller prepares again)."""
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            with _decoding("The market store"):
                state = _state(db)
                if state["revision"] != revision:
                    _LOGGER.info("An RV book read was superseded by a settings change; not stored.")
                    return True
                if prepared is not None and _book_key(state) != prepared[0]:
                    return False
                newer = (
                    prepared is not None
                    and state["book_path"] == path
                    and datetime.fromisoformat(state["book_read_at"]) > at
                )
            if prepared is None:
                self._insert_read(db, at, path, None, str(outcome))
            else:
                self._insert_read(db, at, path, len(cast("RvBookRead", outcome).rows()), None)
                if newer:
                    _LOGGER.info("An RV book read was older than the stored book; not stored.")
                else:
                    self._replace_book(db, path, at, prepared[1])
            db.execute("UPDATE state SET read_requested = 0 WHERE id = 1")
        return True

    @staticmethod
    def _replace_book(
        db: sqlite3.Connection, path: str, at: datetime, values: list[tuple[object, ...]]
    ) -> None:
        db.execute("DELETE FROM tabs")
        db.executemany("INSERT INTO tabs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values)
        db.execute(
            "UPDATE state SET book_path = ?, book_read_at = ?, book_version = book_version + 1"
            " WHERE id = 1",
            (path, at.isoformat()),
        )

    @staticmethod
    def _insert_read(
        db: sqlite3.Connection, at: datetime, path: str, count: int | None, error: str | None
    ) -> None:
        db.execute(
            "INSERT INTO reads (read_at, path, row_count, error) VALUES (?, ?, ?, ?)",
            (at.isoformat(), path, count, error),
        )

    def _store_outcome(
        self, path: str, revision: int, at: datetime, outcome: RvBookRead | str
    ) -> None:
        """Merge with the last good rows and encode with no lock held, then commit."""
        if isinstance(outcome, str):
            self._commit_read(path, revision, at, outcome, None)
            return
        for _ in range(_COMMIT_TRIES):
            key, previous = self._previous(path)
            merged = merge_last_good(previous, outcome)
            values = [_tab_values(place, tab) for place, tab in enumerate(merged.tabs)]
            if self._commit_read(path, revision, at, outcome, (key, values)):
                return
        _LOGGER.warning("An RV book read was not stored: the stored book kept changing.")

    def refresh_due(self) -> None:
        started = self._begin_read()
        if started is None:
            return
        path, revision, at = started
        try:
            self._store_outcome(path, revision, at, self._read_book(path, at))
            self._failed = None
        except Exception as error:
            # Not swallowed: logged with the class, remembered so the next read waits one
            # interval, and raised to the worker loop.
            _LOGGER.warning("RV book commit failed: %s.", type(error).__name__, exc_info=True)
            self._failed = (revision, at)
            raise
        finally:
            with self._lock:
                self._reading_since = None

    def _run(self) -> None:
        while not self._stopped.is_set():
            self._wake.clear()
            try:
                self.refresh_due()
            except (OSError, sqlite3.Error) as error:
                _LOGGER.warning(
                    "Market reader could not update its local state: %s.",
                    type(error).__name__,
                    exc_info=True,
                )
            self._wake.wait(10)

    def start(self) -> None:
        self._worker = threading.Thread(target=self._run, daemon=True, name="market-file-reader")
        self._worker.start()

    def close(self) -> None:
        self._stopped.set()
        self._wake.set()
        if self._worker is not None:
            self._worker.join(timeout=1)
