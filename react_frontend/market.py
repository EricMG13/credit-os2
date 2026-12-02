"""The live application's local market-file reader and its retained snapshots."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import KW_ONLY, asdict, dataclass, field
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

_STORE_VERSION = 2
_CONFIGURE_TRIES = 3
_DECODE_ERRORS = (ValueError, KeyError, TypeError, IndexError, AttributeError, InvalidOperation)
_STORE_TABLES = (
    """CREATE TABLE IF NOT EXISTS options (
        id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS reads (
        id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL, row_count INTEGER,
        error TEXT)""",
    """CREATE TABLE IF NOT EXISTS state (
        id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,
        read_requested INTEGER NOT NULL, openfigi INTEGER NOT NULL DEFAULT 0,
        book_path TEXT, book_read_at TEXT, catalog_version INTEGER NOT NULL DEFAULT 0)""",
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
def _transaction(db: sqlite3.Connection, begin: str = "BEGIN") -> Iterator[None]:
    db.execute(begin)
    try:
        yield
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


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


def _decode_value(item: list[str]) -> RvValue:
    kind = item[0]
    if kind == "x":
        return RvValue(None, item[1] if len(item) > 1 else None)
    token = item[2] if len(item) > 2 else None
    if kind == "n":
        return RvValue(Decimal(item[1]), token)
    if kind == "d":
        return RvValue(date.fromisoformat(item[1]), token)
    if kind == "s":
        return RvValue(item[1], token)
    raise ValueError("unknown stored value kind")


def _encode_cells(cells: Mapping[str, RvValue]) -> dict[str, list[str]]:
    return {name: _encode_value(item) for name, item in cells.items()}


def _decode_cells(cells: Mapping[str, list[str]]) -> Mapping[str, RvValue]:
    return MappingProxyType({name: _decode_value(item) for name, item in cells.items()})


def _encode_block(block: Block) -> dict[str, object]:
    return {
        "line": block.line,
        "columns": list(block.columns),
        "headers": dict(block.headers),
        "missing": list(block.missing),
        "rows": [_encode_cells(row) for row in block.rows],
    }


def _decode_block(tab: str, found: Mapping[str, Any]) -> Block:
    return Block(
        tab,
        found["line"],
        tuple(found["columns"]),
        MappingProxyType(dict(found["headers"])),
        tuple(found["missing"]),
        tuple(_decode_cells(row) for row in found["rows"]),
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
    title = row["tab"]
    rows = tuple(
        RvRow(title, found["line"], _decode_cells(found["values"]))
        for found in json.loads(row["rows_json"])
    )
    stamp = row["rows_read_at"]
    return TabRead(
        title,
        row["result"],
        rows,
        MappingProxyType(json.loads(row["headers_json"])),
        bool(row["kept"]),
        datetime.fromisoformat(stamp) if stamp else None,
        tuple(_decode_block(title, found) for found in json.loads(row["averages_json"])),
        tuple(_decode_block(title, found) for found in json.loads(row["index_json"])),
        tuple(json.loads(row["notes_json"])),
    )


def _decode_book(state: Mapping[str, Any], tabs: Sequence[Mapping[str, Any]]) -> RvBookRead | None:
    """The stored book; None before any read. Raises _BookUndecodable for a damaged value."""
    if state["book_read_at"] is None:
        return None
    try:
        return RvBookRead(
            datetime.fromisoformat(state["book_read_at"]), tuple(_decode_tab(row) for row in tabs)
        )
    except _DECODE_ERRORS:
        raise _BookUndecodable("The stored RV book could not be decoded.") from None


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
    """Every table a status or a snapshot needs, read in one transaction (invariant I7)."""

    options: Options
    state: dict[str, Any]
    last: dict[str, Any] | None  # the latest attempt, whatever its path
    reads: tuple[dict[str, Any], ...]  # every attempt, newest first (only when asked)
    tabs: tuple[dict[str, Any], ...]
    mapping: tuple[dict[str, Any], ...]
    aliases: tuple[dict[str, Any], ...]
    checks: tuple[str, ...]


def _all(db: sqlite3.Connection, sql: str) -> tuple[dict[str, Any], ...]:
    return tuple(dict(row) for row in db.execute(sql))


def _load(db: sqlite3.Connection, *, history: bool) -> _Stored:
    with _transaction(db):
        last = db.execute("SELECT * FROM reads ORDER BY id DESC LIMIT 1").fetchone()
        return _Stored(
            _read_options(db),
            dict(db.execute("SELECT * FROM state WHERE id = 1").fetchone()),
            None if last is None else dict(last),
            _all(db, "SELECT read_at, row_count, error FROM reads ORDER BY id DESC")
            if history
            else (),
            _all(db, "SELECT * FROM tabs ORDER BY position"),
            _all(db, "SELECT tab, l1, l2 FROM mapping ORDER BY position"),
            _all(db, "SELECT name, borrower_name FROM aliases ORDER BY position"),
            tuple(row[0] for row in db.execute("SELECT result_json FROM figi_checks")),
        )


def _file_stale(stored: _Stored, now: datetime) -> bool:
    read_at = stored.state["book_read_at"]
    if read_at is None:
        return False
    interval = timedelta(minutes=stored.options.interval_minutes)
    expired = now >= datetime.fromisoformat(read_at) + interval
    failed = bool(stored.last and stored.last["error"])
    return expired or failed or stored.state["book_path"] != stored.options.path


def _snapshot(stored: _Stored, now: datetime) -> Snapshot:
    """Decode what was read; any undecodable value is raised as a sqlite3.DatabaseError."""
    try:
        stale = _file_stale(stored, now)
        checks = [figi_result_from_json(text) for text in stored.checks]
        return Snapshot(
            stored.state["book_read_at"],
            stale,
            book=_decode_book(stored.state, stored.tabs),
            mapping=MappingProxyType(
                {row["tab"]: (row["l1"], row["l2"]) for row in stored.mapping}
            ),
            aliases=tuple(Alias(row["name"], row["borrower_name"]) for row in stored.aliases),
            checks=MappingProxyType({result.figi: result for result in checks}),
        )
    except _BookUndecodable:
        raise
    except _DECODE_ERRORS:
        raise _BookUndecodable("A stored market value could not be decoded.") from None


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


def _rv_admin_status(stored: _Stored | None, snapshot: Snapshot, reader: str) -> dict[str, object]:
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
        # Filled by the admin actions (T5a2): the mapping and alias lists, the match results and
        # the OpenFIGI section, in the form they have before any action.
        "mapping": [],
        "aliases": [],
        "unmatched": [],
        "unmatched_borrowers": [],
        "sector_notes": [],
        "openfigi": {
            "enabled": bool(stored and stored.state["openfigi"]),
            "state": "idle",
            "last_run": None,
            "checked_read_at": None,
            "failures": [],
            "skipped": [],
            "flags": [],
        },
    }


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
        self._reading = False  # a read is in flight in this desk (I5)

    def _connect(self) -> sqlite3.Connection:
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
        with self._lock:
            if not self._store.exists():
                return None
            with closing(self._connect()) as db:
                return _load(db, history=history)

    def _settings(self) -> tuple[Options, int]:
        """The saved options and revision; a store not yet made reads as its starting state."""
        stored = self._stored(history=False)
        return (Options(), 1) if stored is None else (stored.options, stored.state["revision"])

    def _save_options(self, options: Options, before: Options, revision: int) -> bool:
        """Store the options if nothing changed since `before` was read; True when stored."""
        changed = before.path != options.path
        enabling = options.enabled and not before.enabled
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            state = db.execute("SELECT revision, read_requested FROM state").fetchone()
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
        return Snapshot(None, False) if stored is None else _snapshot(stored, self._clock())

    def bands(self) -> dict[str, tuple[float, float]]:
        """The admin's current temperature bands; the defaults before any option is saved."""
        stored = self._stored(history=False)
        return dict(DEFAULT_BANDS) if stored is None else dict(stored.options.bands)

    def admin_status(self, issuers: Sequence[MarketIssuer] = ()) -> dict[str, object]:
        """The admin page's status. `issuers` feeds the matching sections (filled by T5a2)."""
        del issuers
        stored = self._stored(history=True)
        snapshot = Snapshot(None, False) if stored is None else _snapshot(stored, self._clock())
        worker = self._worker
        reader = "not started" if worker is None else "running" if worker.is_alive() else "stopped"
        return _rv_admin_status(stored, snapshot, reader)

    def _begin_read(self) -> tuple[str, int, datetime] | None:
        """Step 1: the path, revision and time of a read that is due, marked in flight."""
        with self._lock:
            if self._reading or not self._store.exists():
                return None
            with closing(self._connect()) as db, _transaction(db):
                options = _read_options(db)
                state = db.execute("SELECT revision, read_requested FROM state").fetchone()
                now = self._clock()
                last = db.execute(
                    "SELECT read_at FROM reads WHERE path = ? ORDER BY id DESC LIMIT 1",
                    (options.path,),
                ).fetchone()
            if not options.enabled:
                return None
            interval = timedelta(minutes=options.interval_minutes)
            due = (
                state["read_requested"]
                or last is None
                or now >= datetime.fromisoformat(last["read_at"]) + interval
            )
            if not due:
                return None
            self._reading = True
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

    def _previous(self, db: sqlite3.Connection, path: str) -> RvBookRead | None:
        """The stored book when it is of this path (I4); None when it cannot be decoded (P-13)."""
        state = dict(db.execute("SELECT * FROM state WHERE id = 1").fetchone())
        if state["book_path"] != path:
            return None
        try:
            return _decode_book(state, _all(db, "SELECT * FROM tabs ORDER BY position"))
        except _BookUndecodable:
            _LOGGER.warning("The stored RV book could not be decoded; it is not carried forward.")
            return None

    def _commit_read(
        self, path: str, revision: int, at: datetime, outcome: RvBookRead | str
    ) -> None:
        """Step 3: one transaction, only for the settings the read started with (I2)."""
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            if db.execute("SELECT revision FROM state").fetchone()[0] != revision:
                _LOGGER.info("An RV book read was superseded by a settings change; not stored.")
                return
            if isinstance(outcome, str):
                self._insert_read(db, at, path, None, outcome)
            else:
                merged = merge_last_good(self._previous(db, path), outcome)
                db.execute("DELETE FROM tabs")
                db.executemany(
                    "INSERT INTO tabs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [_tab_values(place, tab) for place, tab in enumerate(merged.tabs)],
                )
                db.execute(
                    "UPDATE state SET book_path = ?, book_read_at = ? WHERE id = 1",
                    (path, at.isoformat()),
                )
                self._insert_read(db, at, path, len(outcome.rows()), None)
            db.execute("UPDATE state SET read_requested = 0 WHERE id = 1")

    @staticmethod
    def _insert_read(
        db: sqlite3.Connection, at: datetime, path: str, count: int | None, error: str | None
    ) -> None:
        db.execute(
            "INSERT INTO reads (read_at, path, row_count, error) VALUES (?, ?, ?, ?)",
            (at.isoformat(), path, count, error),
        )

    def refresh_due(self) -> None:
        started = self._begin_read()
        if started is None:
            return
        path, revision, at = started
        try:
            self._commit_read(path, revision, at, self._read_book(path, at))
        finally:
            with self._lock:
                self._reading = False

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
