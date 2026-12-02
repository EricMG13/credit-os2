"""The live application's local market-file reader and its retained snapshots."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from math import isfinite
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts import store as account_store
from deploy_workflow.market_file import (
    MarketFileError,
    MarketIssuer,
    REQUIRED_COLUMNS,
    MarketRow,
    match_market_rows,
    read_market_file,
    validate_path,
)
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
    read_at: str | None
    stale: bool
    rows: tuple[MarketRow, ...] = ()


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
