"""The live application's local market-file reader and its retained snapshots."""

from __future__ import annotations

import enum
import functools
import json
import logging
import os
import sqlite3
import stat
import threading
import time
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import KW_ONLY, asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from time import monotonic
from types import MappingProxyType
from typing import Any, cast
from urllib.parse import SplitResult

from deploy_vii.bics import BICS
from deploy_vii.inputs.portfolio_export import folded as folded_title
from deploy_workflow import http_base, openfigi_check, rv_book
from deploy_workflow.accounts import store as account_store
from deploy_workflow.bics_sectors import admin_notes, check_tab_mapping
from deploy_workflow.market_file import (
    MarketFileError,
    MarketIssuer,
    validate_rv_book_path,
)
from deploy_workflow.openfigi_check import CheckOptions, CheckResult, FigiEntry, FigiResult
from deploy_workflow.rv_book import (
    MAX_NUMBER_TEXT,
    Block,
    RvBookRead,
    RvRow,
    RvValue,
    TabRead,
    merge_last_good,
    number_in_bounds,
)
from deploy_workflow.rv_matching import (
    TWO_RV_ISSUERS,
    Alias,
    MatchResult,
    RvIssuer,
    match_issuers,
)
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store

from . import market_history

_LOGGER = logging.getLogger(__name__)

ADMIN_PATH = "/connected/admin/market"
_MAX_BODY_BYTES = 1_048_576  # P-13: an admin action's body (an alias list can be long)

DEFAULT_BANDS: Mapping[str, tuple[float, float]] = MappingProxyType(
    {
        "leverage": (5.5, 7.0),
        "cover": (2.5, 2.0),
        "fcf_debt": (5.0, 0.0),
        "liquidity": (1.5, 1.0),
        "covenant_headroom": (15.0, 5.0),
    }
)


@dataclass(frozen=True)
class Options:
    path: str = ""
    interval_minutes: int = 60
    enabled: bool = False
    bands: dict[str, tuple[float, float]] = field(default_factory=lambda: dict(DEFAULT_BANDS))


@dataclass(frozen=True)
class BoundFigis:
    """One issuer's stored FIGIs (the `identifiers` table) and the name inputs they were written
    from (`name_inputs`; None: no inputs row). Read only: a snapshot carries it, nothing writes."""

    figis: frozenset[str]
    inputs: tuple[str, ...] | None


@dataclass(frozen=True)
class Snapshot:
    """What the desk holds: the stored RV book and what is matched against it. `repr` never holds
    the workbook's path."""

    read_at: str | None  # the stored book's read time; None before any successful read
    stale: bool  # file level (invariant I6)
    _: KW_ONLY
    book: RvBookRead | None = None  # the stored book: last good rows per tab
    mapping: Mapping[str, tuple[str, str]] = MappingProxyType({})  # tab title -> (L1, L2)
    aliases: tuple[Alias, ...] = ()
    checks: Mapping[str, FigiResult] = MappingProxyType({})  # OpenFIGI result per FIGI
    last_error: str | None = None  # the latest attempt's error text (path-free), else None
    bound: Mapping[str, BoundFigis] = MappingProxyType({})  # stored FIGIs per issuer key (O-14)
    # raised by set_mapping, set_aliases and clear_binding only; `_write_identifiers` does not
    catalog_version: int = 0  # (read-only)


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


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def issuer_identities(
    publication: Mapping[str, Any] | None,
    signal_root: Path | None,
    pinned: Sequence[MarketIssuer] = (),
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
    elif pinned:
        library = {key: tuple(held) for key, held in found.items()}
        for issuer in pinned:
            if issuer.key in found:
                found[issuer.key].append(_signal_identity(issuer.key, issuer, library))
    return tuple(issuer for listed in found.values() for issuer in listed)


def _folded(text: str) -> str:
    return text.strip().casefold()


def _plain_cik(text: str) -> str:
    return text.lstrip("0") if text.isascii() and text.isdigit() and len(text) <= 10 else ""


def _signal_identity(
    key: str,
    linked: signal_issuers.Issuer | MarketIssuer,
    found: Mapping[str, Sequence[MarketIssuer]],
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


def _action_body(body: object, keys: frozenset[str]) -> dict[str, Any]:
    if not isinstance(body, dict) or body.keys() != keys:
        raise MarketFileError("Send exactly the keys of one market action.")
    return body


def _act(desk: Desk, body: object, identities: Callable[[], Sequence[MarketIssuer]]) -> None:
    """Run the one admin action a POST body names (section 3.4); a refusal is a MarketFileError."""
    if not (isinstance(body, dict) and "action" in body):
        desk.configure(parse_options(body))  # today's four-key settings body
        return
    action = body["action"]
    if action == "mapping":
        desk.set_mapping(_action_body(body, frozenset({"action", "mapping"}))["mapping"])
    elif action == "aliases":
        desk.set_aliases(_action_body(body, frozenset({"action", "aliases"}))["aliases"])
    elif action == "openfigi":
        desk.set_openfigi(_action_body(body, frozenset({"action", "enabled"}))["enabled"])
    elif action == "check":
        _action_body(body, frozenset({"action"}))
        desk.start_check(identities())
    elif action == "clear_binding":
        desk.clear_binding(_action_body(body, frozenset({"action", "issuer"}))["issuer"])
    elif action == "retain_history":
        desk.set_retain_history(_action_body(body, frozenset({"action", "enabled"}))["enabled"])
    elif action == "purge_history":
        _action_body(body, frozenset({"action"}))
        desk.purge_history()
    else:
        raise MarketFileError("Unknown market action.")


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
        body = handler.json_body(_MAX_BODY_BYTES)
        try:
            _act(desk, body, identities)
        except CheckRunning as error:
            raise http_base.refuse(409, str(error)) from None
        except MarketFileError as error:
            raise http_base.refuse(400, str(error)) from None
        # A cleared binding is shown cleared: this reply does not run the pass that rebinds it
        # from the current names; the next GET does. Reply contract for `clear_binding`:
        # (a) `bindings` is the stored state just after the clear; the other sections
        # (`unmatched`, `openfigi.flags[].issuer`, ...) show the current match, computed without
        # the cleared issuer's stored FIGIs, which is the state the next GET stores. A cleared
        # issuer that still matches by name is shown matched and owning its rows while `bindings`
        # no longer lists it.
        # (b) If the store holds a corrupt identifiers row of another given issuer, the clear and
        # its version raise are committed but the reply's strict decode raises `DatabaseError`,
        # so the client gets the fixed 500 text; a GET or any other action heals the row through
        # the rewrite.
        rematch = not (isinstance(body, dict) and body.get("action") == "clear_binding")
        return http_base.Reply(200, desk.admin_status(identities(), rematch=rematch))
    return http_base.Reply(200, desk.admin_status(identities()))


# --- The RV desk: store version 2, the read protocol, `configure` ------------------------------
# One owner per rule (phase-b-plan P-9): `rv_issuers` and `tab_stale` are defined here and used by
# the reply serialisers. `Desk` is the desk (`RvDesk` is its other name, for the answer keys).
# Every commit that rewrites the stored book raises `state.book_version`; a desk caches its decoded
# book by (book_path, book_read_at, book_version), read in the same transaction as the rest.

_STORE_VERSION = 2
_UNMIGRATED = ("no such table: state", "no such column: pinned_signal_generation")
_PINS_SQL = "SELECT * FROM pinned_signal_identities ORDER BY library_key, name, cik"
_PINS_GENERATION_SQL = """SELECT MAX(s.generation,
    (SELECT COALESCE(MAX(generation), 0) FROM pinned_signal_identities),
    COALESCE((SELECT pinned_signal_generation FROM state WHERE id = 1), 0)), s.epoch,
    f.generation, f.epoch, f.stamp_ns, f.restored
    FROM pinned_signal_state s LEFT JOIN pinned_signal_file f ON f.id = s.id WHERE s.id = 1"""


def _pin_file(row: Sequence[Any]) -> tuple[int, str, FileStamp, bool]:
    """(generation, epoch, stamp, restored) of a `_PINS_GENERATION_SQL` row. The side row counts
    only while it describes the stored generation and epoch: a pin write by a build that does not
    keep `pinned_signal_file` leaves it describing other pins, so the stamp is unknown."""
    gen, epoch, f_gen, f_epoch, f_stamp, f_restored = row
    if (f_gen, f_epoch) != (gen, epoch):
        return gen, epoch, (0, 0), False
    return gen, epoch, (int(f_stamp), 0), bool(f_restored)


def _put_pin_file(
    db: sqlite3.Connection, gen: int, epoch: str, stamp: FileStamp, restored: bool
) -> None:
    db.execute(
        "INSERT OR REPLACE INTO pinned_signal_file (id, generation, epoch, stamp_ns, restored)"
        " VALUES (1, ?, ?, ?, ?)",
        (gen, epoch, _int64(stamp[0]), int(restored)),
    )


def mint_epoch() -> str:
    """A new projection epoch. The desk never orders epochs: a different epoch resets its pins."""
    return uuid.uuid4().hex


# (stamp time ns, inode) of an open projection file. Only the time is stored (`stamp_ns`) and
# compared; the inode, which may exceed SQLite's 64 bits, is kept in memory and never persisted.
type FileStamp = tuple[int, int]


def stamp_time_ns(status: os.stat_result | Any, os_name: str | None = None) -> int:
    """The time of a file stamp. On POSIX it is `st_ctime_ns`, the inode change time, which no
    tool can set: a restore that keeps a future modification time (`cp -p`, `rsync -a`, tar)
    cannot make the stamp future and freeze later pins. On Windows `st_ctime` is the creation
    time, so a copied restore (new creation time, kept modification time) would look old; there
    the later of creation and modification time is used."""
    if (os_name or os.name) == "nt":
        return _int64(max(status.st_ctime_ns, status.st_mtime_ns))
    return _int64(status.st_ctime_ns)


def _int64(value: int) -> int:
    """`value` clamped to SQLite's INTEGER range, so a far-future time cannot fail a pin write."""
    return max(-(2**63), min(2**63 - 1, int(value)))


_StoredPins = tuple[int, str, FileStamp, bool, dict[tuple[str, str, str], str], list[sqlite3.Row]]


def fresher_file(new: FileStamp | None, stored: FileStamp) -> bool:
    """Whether a file stamped `new` was written strictly after the one stamped `stored`, by
    change time. A stamp of (0, 0) (none) is unknown, never fresher. Equal change times are a tie
    on different files (a restore in the same clock tick as the file it replaced looks exactly
    like a stale late result), so they are not fresher either: the caller falls back to the
    generation (higher wins). The trade-off: a same-tick restore of a lower generation is then
    taken for a stale result and does not replace the pins until the next newer file."""
    return new is not None and new != (0, 0) and stored != (0, 0) and new[0] > stored[0]


def older_file(new: FileStamp | None, stored: FileStamp) -> bool:
    """Whether a file stamped `new` is strictly older than the one stamped `stored` (both
    stamped): a late result from a file the stored pins have already moved past."""
    return new is not None and new != (0, 0) and stored != (0, 0) and new[0] < stored[0]


def stale_same_epoch(
    generation: int,
    stamp: FileStamp | None,
    stored_generation: int,
    stored: FileStamp,
    restored: bool = False,
) -> bool:
    """Within one epoch: whether a projection is a stale late result and must not replace the
    stored pins. Publishing is ordered by generation, so a wall-clock step cannot freeze it. The
    file stamps decide only two cases: (a) a LOWER generation is a restore, and is accepted, when
    its file is fresher than the one the stored pins came from; (b) while the stored pins came
    from a restore (`restored`), a generation that is not lower is a stale result of the
    pre-restore file when its file is older. With a stamp missing or a tie the generation decides
    (a lower one is stale).

    Accepted trade-off: once a newer generation is accepted after a restore the flag clears, so a
    late result from the pre-restore file with a not-lower generation can win until the next
    fresh read. It is bounded by the caller's deadline, and the reader's tickets stop in-process
    late reads."""
    if generation < stored_generation:
        return not fresher_file(stamp, stored)
    return restored and older_file(stamp, stored)


def _newer_stamp(new: FileStamp | None, stored: FileStamp) -> bool:
    """Whether an unchanged read carries a stamp worth recording: a stamp over none, or a
    fresher file. An equal stamp (or a tie) records nothing, so a re-read costs no write."""
    return new is not None and new != (0, 0) and (stored == (0, 0) or fresher_file(new, stored))


class _PinWriteTimeout(Exception):
    """The pin write could not start within its deadline; the stored pins are unchanged."""


_CONFIGURE_TRIES = 3
_COMMIT_TRIES = 3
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
_COMPACT_RETRY = timedelta(minutes=15)
_COMPACT_BUSY_MS = 5000  # the busy wait of the short bookkeeping transactions (T0, T2)
_VACUUM_BUSY_MS = 50  # the VACUUM's own busy wait: PENDING refuses new readers while it waits
_VACUUM_ATTEMPTS = 10  # tries while the file is busy; with the pause, at most about 1 s
_VACUUM_PAUSE_S = 0.05  # slept with no lock held between tries
_COUNTER_TRIES = 3  # reads of the stamp and counter before a moving counter counts as owed
_COMPACT_ALERT_AFTER = 3  # consecutive failed compactions before the admin page says so
_STORE_TABLES = (
    """CREATE TABLE IF NOT EXISTS options (
        id INTEGER PRIMARY KEY CHECK (id = 1), value TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS reads (
        id INTEGER PRIMARY KEY, read_at TEXT NOT NULL, path TEXT NOT NULL, row_count INTEGER,
        error TEXT, seq INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS state (
        id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL,
        read_requested INTEGER NOT NULL, openfigi INTEGER NOT NULL DEFAULT 0,
        book_path TEXT, book_read_at TEXT, catalog_version INTEGER NOT NULL DEFAULT 0,
        book_version INTEGER NOT NULL DEFAULT 0, attempt_seq INTEGER NOT NULL DEFAULT 0,
        book_seq INTEGER NOT NULL DEFAULT 0, check_started TEXT, check_seen TEXT,
        schema_version TEXT NOT NULL DEFAULT 'legacy_multitab_v1', workbook_as_of_date TEXT,
        date_source TEXT NOT NULL DEFAULT 'read_time',
        book_notices_json TEXT NOT NULL DEFAULT '[]',
        pinned_signal_generation INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS tabs (
        position INTEGER PRIMARY KEY, tab TEXT NOT NULL UNIQUE, result TEXT NOT NULL,
        kept INTEGER NOT NULL, rows_read_at TEXT, headers_json TEXT NOT NULL,
        rows_json TEXT NOT NULL, averages_json TEXT NOT NULL, index_json TEXT NOT NULL,
        notes_json TEXT NOT NULL, tab_kind TEXT NOT NULL DEFAULT 'legacy_issuer')""",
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
    # the names an issuer was matched from, as of the last identifiers write (fix round 1, item 2)
    """CREATE TABLE IF NOT EXISTS name_inputs (
        issuer TEXT PRIMARY KEY, inputs_json TEXT NOT NULL)""",
    "CREATE TABLE IF NOT EXISTS figi_checks (figi TEXT PRIMARY KEY, result_json TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS check_runs (
        id INTEGER PRIMARY KEY CHECK (id = 1), ran_at TEXT NOT NULL, book_read_at TEXT,
        failures_json TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS pinned_signal_identities (
        library_key TEXT NOT NULL, name TEXT NOT NULL, cik TEXT NOT NULL,
        aliases_json TEXT NOT NULL, updated_at TEXT NOT NULL, generation INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (library_key, name, cik))""",
    # A side table holds the projection epoch; `state` keeps main's columns, including
    # `pinned_signal_generation`, which is written in step with `generation` here, so main can
    # reopen this store (it ignores extra tables) and keep its generation. `epoch` names the
    # projection file's lifetime: a different epoch is a reset. Main's tables keep main's exact
    # columns (its `_bring_to_shape` refuses a table with extra ones); what only this build keeps
    # lives in side tables main ignores. `pinned_signal_file` stamps the file the pins came from
    # (`stamp_ns`, `stamp_time_ns`) so a restored older file can be told from a stale late result,
    # and `restored` is set when they came from such a restore. Its row counts only while its
    # generation and epoch are the stored ones: a pin write by a build that does not keep it
    # voids it.
    """CREATE TABLE IF NOT EXISTS pinned_signal_state (
        id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL DEFAULT 0,
        epoch TEXT NOT NULL DEFAULT '')""",
    """CREATE TABLE IF NOT EXISTS pinned_signal_file (
        id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL,
        epoch TEXT NOT NULL, stamp_ns INTEGER NOT NULL DEFAULT 0,
        restored INTEGER NOT NULL DEFAULT 0)""",
    # The owed-compaction flag is a side table, not a column of `rv_history_meta`: main's
    # `_bring_to_shape` refuses a table with extra columns, so a column there would break a
    # downgrade, while main ignores extra tables.
    # `store_compaction_mark` (a side table main ignores) holds the mark generation and the change
    # counter stamp of `_stamp_commit` / `_compact`.
    """CREATE TABLE IF NOT EXISTS store_compaction (
        id INTEGER PRIMARY KEY CHECK (id = 1), pending INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS store_compaction_mark (
        id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL DEFAULT 0,
        stamp INTEGER NOT NULL DEFAULT -1)""",
    *market_history.HISTORY_TABLES,
)


class _Compaction(enum.Enum):
    """What `Desk._compact` did: cleared the owed flag, left the store still owed, or failed."""

    DONE = "done"
    OWED = "owed"
    FAILED = "failed"


def _owed_mark(db: sqlite3.Connection) -> tuple[int, int | None]:
    """T0 of `_compact`: the owed generation and the change counter, read under the write lock
    (so no writer commits between the two reads). It ends in ROLLBACK, not COMMIT: committing a
    BEGIN IMMEDIATE transaction waits for every reader's lock to clear, holding PENDING (which
    refuses new readers) while it waits."""
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("SELECT generation FROM store_compaction_mark WHERE id = 1").fetchone()
        return int(row[0]), _change_counter(db)
    finally:
        db.execute("ROLLBACK")


def _is_busy(error: sqlite3.OperationalError) -> bool:
    text = str(error)
    return "locked" in text or "busy" in text


def _vacuum_unless_busy(db: sqlite3.Connection) -> bool:
    """Run the VACUUM with a short busy wait, retrying a bounded number of times with a pause
    that holds no lock. While VACUUM waits for EXCLUSIVE it holds SQLite's PENDING lock, which
    refuses every new reader, so a long busy wait would stall readers behind a VACUUM that has
    not started. False when the file stayed busy (the store stays owed; not a failure). Once
    VACUUM holds EXCLUSIVE it still blocks readers for its duration: an in-place VACUUM cannot
    avoid that, and `VACUUM INTO` plus a rename over a live store is unsafe, so it is not used."""
    db.execute(f"PRAGMA busy_timeout = {_VACUUM_BUSY_MS}")
    try:
        for attempt in range(_VACUUM_ATTEMPTS):
            try:
                db.execute("VACUUM")
                return True
            except sqlite3.OperationalError as error:
                if not _is_busy(error):
                    raise
            if attempt + 1 < _VACUUM_ATTEMPTS:
                time.sleep(_VACUUM_PAUSE_S)
    finally:
        db.execute(f"PRAGMA busy_timeout = {_COMPACT_BUSY_MS}")
    _LOGGER.info("RV history compaction deferred: the store file stayed busy.")
    return False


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
    except MarketStoreCorrupt as error:  # the shared options reader's outage, as this store's
        raise _BookUndecodable(f"{what} could not be decoded.") from error
    except _DECODE_ERRORS as error:  # chained (C-S4 / #318); the message stays fixed and path-free
        raise _BookUndecodable(f"{what} could not be decoded.") from error


_COUNTER_MASK = 0xFFFFFFFF
_COUNTER_FDS: dict[str, int] = {}
_COUNTER_LOCK = threading.Lock()
_COUNTER_WARNED: set[str] = set()


def _main_file(db: sqlite3.Connection) -> str:
    """The path of the connection's main database file ('' for a memory or temporary one)."""
    for _seq, name, file in db.execute("PRAGMA database_list"):
        if name == "main":
            return str(file)
    return ""


def _counter_fd(path: str) -> int:
    """A read-only descriptor on the store file, opened once per file and never closed. POSIX
    record locks belong to the process and the file, and closing ANY descriptor on the file
    drops every lock the process holds on it (this transaction's RESERVED lock and other
    threads' locks), so production code never opens and closes `market.sqlite` to read it. If
    the file was replaced (another inode) a new descriptor is opened and the old one stays open:
    the leak is one descriptor per replaced store file for the life of the process. On Windows
    the never-closed handle may block deleting or renaming the store file while the app runs
    (not verified there)."""
    resolved = str(Path(path).resolve())
    wanted = os.stat(resolved)
    with _COUNTER_LOCK:
        fd = _COUNTER_FDS.get(resolved)
        if fd is not None:
            held = os.fstat(fd)
            if (held.st_ino, held.st_dev) == (wanted.st_ino, wanted.st_dev):
                return fd
        fd = os.open(resolved, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        _COUNTER_FDS[resolved] = fd
        return fd


def _read_header_counter(fd: int) -> bytes:
    """The four counter bytes at offset 24. `os.pread` is Unix-only; without it the registry lock
    keeps the seek and the read together, so two threads cannot interleave on the shared fd."""
    if hasattr(os, "pread"):
        return os.pread(fd, 4, 24)
    with _COUNTER_LOCK:
        os.lseek(fd, 24, os.SEEK_SET)
        return os.read(fd, 4)


def _release_counter_fds(prefix: Path) -> None:
    """For tests only (production never calls it): close the registry's descriptors on store files
    under `prefix`. Only safe when no connection to those stores is open, because closing any
    descriptor on a file drops the process's POSIX locks on it."""
    root = str(prefix.resolve())
    with _COUNTER_LOCK:
        for path in [p for p in _COUNTER_FDS if p == root or p.startswith(root + os.sep)]:
            os.close(_COUNTER_FDS.pop(path))
        _COUNTER_WARNED.difference_update({p for p in _COUNTER_WARNED if p.startswith(root)})


def _change_counter(db: sqlite3.Connection) -> int | None:
    """SQLite's file change counter (database header bytes 24..27, big-endian), or None when it
    cannot be read. In rollback-journal mode every committing write transaction raises it; read
    inside a transaction that holds a lock it is the last committed value."""
    path = _main_file(db)
    try:
        data = _read_header_counter(_counter_fd(path))
    except OSError as error:
        if path not in _COUNTER_WARNED:
            _COUNTER_WARNED.add(path)
            _LOGGER.warning(
                "The market store's change counter cannot be read (%s); a write by another"
                " version cannot be detected while it stays unreadable; compaction follows the"
                " flag alone.",
                type(error).__name__,
            )
        return None
    if not data:  # a database not yet written has no header: its counter is 0
        return 0
    return int.from_bytes(data, "big") if len(data) == 4 else None


def _watching(db: sqlite3.Connection) -> bool:
    """True when the change counter can detect a foreign writer: a file database in rollback-
    journal mode. In WAL mode the counter does not move per transaction, so the stamp cannot
    detect an older writer there (nothing sets WAL today) and is not used, which keeps every
    write from marking the store owed."""
    return bool(_main_file(db)) and db.execute("PRAGMA journal_mode").fetchone()[0] != "wal"


def _stamp_commit(db: sqlite3.Connection, before: int | None, *, changed: bool = True) -> None:
    """Inside a BEGIN IMMEDIATE transaction, before COMMIT: `before` is the change counter read
    right after BEGIN IMMEDIATE (the last committed value; None if unreadable). The version
    before this one has no `secure_delete` and cannot write a stamp, so a store stamped with a
    counter other than `before` was written by someone else since our last commit: it is marked
    owed (`pending = 1`, `generation + 1`). Then the stamp becomes `before + 1`, the counter our
    own commit will leave. A stamp of -1 (a new row, or one added by a migration) never marks
    owed. Over-detection (an unreadable header, a counter step we did not count) only costs an
    extra compaction, never a missed one. A store with no `store_compaction` yet is skipped. A
    transaction that changed nothing (`changed` False) over a stamp already equal to `before`
    writes nothing, so an idle tick leaves the file, and the change counter, alone."""
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'store_compaction_mark'"
    ).fetchone():
        return
    row = db.execute("SELECT stamp FROM store_compaction_mark WHERE id = 1").fetchone()
    if row is None:
        return
    if before is None:
        return  # cannot watch: the stamp is left alone and nothing is marked (flag-only)
    if not changed and row[0] == before:
        return
    _mark(db, int(row[0] not in (-1, before)), (before + 1) & _COUNTER_MASK)


def _mark(db: sqlite3.Connection, owed: int, stamp: int) -> None:
    if owed:
        db.execute("UPDATE store_compaction SET pending = 1 WHERE id = 1")
    db.execute(
        "UPDATE store_compaction_mark SET generation = generation + ?, stamp = ? WHERE id = 1",
        (owed, stamp),
    )


def _schema_version(db: sqlite3.Connection) -> int:
    """Raised by every schema change, which `total_changes` does not count."""
    return int(db.execute("PRAGMA schema_version").fetchone()[0])


@contextmanager
def _transaction(
    db: sqlite3.Connection, begin: str = "BEGIN", *, stamp: bool = True
) -> Iterator[None]:
    """A transaction. `BEGIN IMMEDIATE` ones (every write) also stamp the store with the file
    change counter (`_stamp_commit`); `stamp=False` leaves that to the caller."""
    db.execute(begin)
    try:
        stamping = stamp and begin == "BEGIN IMMEDIATE" and _watching(db)
        before = _change_counter(db) if stamping else None
        marks = (db.total_changes, _schema_version(db)) if stamping else None
        yield
        if stamping:
            _stamp_commit(db, before, changed=marks != (db.total_changes, _schema_version(db)))
    except BaseException:
        if db.in_transaction:  # SQLite rolls back by itself on some errors (disk I/O, full)
            db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


@functools.cache
def _expected_info() -> dict[str, tuple[tuple[Any, ...], ...]]:
    """Each version 2 table's PRAGMA table_info rows, from a scratch database."""
    with closing(sqlite3.connect(":memory:")) as scratch:
        for statement in _STORE_TABLES:
            scratch.execute(statement)
        names = [row[0] for row in scratch.execute("SELECT name FROM sqlite_master")]
        return {
            name: tuple(scratch.execute(f'PRAGMA table_info("{name}")').fetchall())
            for name in names
            if not name.startswith("sqlite_")
        }


def _expected_columns() -> dict[str, tuple[tuple[Any, ...], ...]]:
    """Each version 2 table's (column, type, not null, default, key) list."""
    return {name: tuple(row[1:6] for row in rows) for name, rows in _expected_info().items()}


def _found_columns(db: sqlite3.Connection, name: str) -> tuple[tuple[Any, ...], ...]:
    return tuple(tuple(row[1:6]) for row in db.execute(f'PRAGMA table_info("{name}")'))


def _shape_current(db: sqlite3.Connection) -> bool:
    """Every version 2 table is there with exactly its columns (reads only, no write lock)."""
    return all(_found_columns(db, name) == want for name, want in _expected_columns().items())


def _bring_to_shape(db: sqlite3.Connection) -> None:
    """Inside a write transaction: create the missing tables and add the columns an older shape
    lacks. A table already there must hold a leading run of its columns (the older shapes of
    this store grew only at the end); any other table is refused (no silent adoption). A `state`
    that lacks `pinned_signal_generation` gets it; the side table starts from it."""
    expected = _expected_columns()
    before = {name: _found_columns(db, name) for name in expected}
    for name, found in before.items():
        if found != expected[name][: len(found)]:
            raise sqlite3.DatabaseError("The market store has a table of another shape.")
    for statement in _STORE_TABLES:
        db.execute(statement)
    added: set[tuple[str, str]] = set()
    for name, found in before.items():
        if not found:
            continue
        for _cid, column, kind, notnull, default, _pk in _expected_info()[name][len(found) :]:
            clause = (" NOT NULL" if notnull else "") + (
                "" if default is None else f" DEFAULT {default}"
            )
            db.execute(f'ALTER TABLE "{name}" ADD COLUMN "{column}" {kind}{clause}')
            added.add((name, column))
    # the old attempts keep the order they had; the next attempt follows the last of them.
    # book_version and book_seq keep their default 0: a desk's cache starts empty, and a stored
    # book then never counts as newer than a read in flight. check_started / check_seen stay
    # NULL (no check running).
    if ("reads", "seq") in added:
        db.execute("UPDATE reads SET seq = id")
    if ("state", "attempt_seq") in added:
        db.execute("UPDATE state SET attempt_seq = (SELECT COALESCE(MAX(seq), 0) FROM reads)")
    market_history.ensure_history_schema(db)
    # a store that existed before this table may hold freed RV bytes written without
    # secure_delete, so it owes one compaction; a new store owes none.
    legacy = any(found for name, found in before.items() if name != "store_compaction")
    db.execute("INSERT OR IGNORE INTO store_compaction (id, pending) VALUES (1, ?)", (int(legacy),))
    if legacy and not before["store_compaction_mark"]:
        db.execute("UPDATE store_compaction SET pending = 1")
    db.execute("INSERT OR IGNORE INTO store_compaction_mark (id) VALUES (1)")
    db.execute("INSERT OR IGNORE INTO pinned_signal_state (id) VALUES (1)")
    db.execute(
        "UPDATE pinned_signal_state SET generation = MAX(generation,"
        " COALESCE((SELECT pinned_signal_generation FROM state WHERE id = 1), 0))"
    )


def _migrate(db: sqlite3.Connection) -> None:
    """Bring a store to version 2. The version and shape are read again inside BEGIN IMMEDIATE, so
    two desks opening one old store migrate or repair it once; a current store takes no write
    lock; no `executescript` (it would end the transaction)."""
    if db.execute("PRAGMA user_version").fetchone()[0] == _STORE_VERSION and _shape_current(db):
        return
    with _transaction(db, "BEGIN IMMEDIATE"):
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == _STORE_VERSION:
            _bring_to_shape(db)  # a version 2 store of an older shape (the version stays 2)
            return
        if version != 0:
            raise sqlite3.DatabaseError("The market store is of a newer version.")
        old = db.execute("SELECT 1 FROM sqlite_master WHERE name = 'options'").fetchone()
        _bring_to_shape(db)
        db.execute("DROP TABLE IF EXISTS retained")  # flat rows cannot be drawn as RV rows (G-21)
        db.execute(
            "INSERT OR IGNORE INTO state (id, revision, read_requested, attempt_seq)"
            " VALUES (1, 1, ?, (SELECT COALESCE(MAX(seq), 0) FROM reads))",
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
    if len(text) > MAX_NUMBER_TEXT:
        raise ValueError("a stored number is longer than any the reader keeps")
    number = Decimal(text)
    if not number.is_finite():
        raise ValueError("a stored number is not finite")
    if not number_in_bounds(number):  # the reader's own bound, so it never stores what this refuses
        raise ValueError("a stored number is out of range")
    return number


def _stored_date(text: str) -> date:
    day = date.fromisoformat(text)
    if day.isoformat() != text:
        raise ValueError("a stored date is not YYYY-MM-DD")
    return day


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
    if kind in {"n", "bp"}:
        return RvValue(_stored_number(text), token)
    if kind == "d":
        return RvValue(_stored_date(text), token)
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
    rows = []
    for row in tab.rows:
        found: dict[str, object] = {"line": row.line, "values": _encode_cells(row.values)}
        if row.mid_3y_dm_non_percent:
            found["mid_3y_dm_non_percent"] = True
        rows.append(found)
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
        tab.tab_kind,
    )


def _stored_label(value: object, allowed: tuple[str, ...]) -> str:
    label = _stored_text(value)
    if label not in allowed:
        raise ValueError("unknown stored label")
    return label


def _decode_row(title: str, found: Mapping[str, Any]) -> RvRow:
    encoded = found["values"]
    values = _decode_cells(encoded)
    dm = values.get("Mid 3Y DM")
    accepted = dm is not None and isinstance(dm.value, Decimal) and dm.token is None
    # Earlier writers used 'bp' only for accepted, non-percent DM cells.
    legacy_marker = accepted and encoded["Mid 3Y DM"][0] == "bp"
    marker = found.get("mid_3y_dm_non_percent", legacy_marker)
    if not isinstance(marker, bool) or (marker and not accepted):
        raise ValueError("a stored discount margin format marker is invalid")
    # Earlier writers could mark a sub-bp figure. Keep the cell and apply D309 to its basis.
    return RvRow(
        title, _whole(found["line"]), values, marker and rv_book.has_discount_margin_bp_basis(dm)
    )


def _decode_tab(row: Mapping[str, Any]) -> TabRead:
    """Strict: every structural field has the type the encoder wrote, or it is a ValueError."""
    title = _stored_text(row["tab"])
    if row["kept"] not in {0, 1} or type(row["kept"]) is not int:
        raise ValueError("a stored kept mark is not 0 or 1")
    rows = tuple(_decode_row(title, found) for found in _list_of(json.loads(row["rows_json"])))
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
        _stored_label(row["tab_kind"], rv_book.TAB_KINDS),
    )


def _decode_book(state: Mapping[str, Any], tabs: Sequence[Mapping[str, Any]]) -> RvBookRead | None:
    """The stored book; None before any read. Raises _BookUndecodable for a damaged value."""
    if state["book_read_at"] is None:
        return None
    with _decoding("The stored RV book"):
        day = state["workbook_as_of_date"]
        return RvBookRead(
            datetime.fromisoformat(state["book_read_at"]),
            tuple(_decode_tab(row) for row in tabs),
            _stored_label(state["schema_version"], rv_book.SCHEMA_VERSIONS),
            None if day is None else _stored_date(_stored_text(day)),
            _stored_label(state["date_source"], rv_book.DATE_SOURCES),
            _texts(json.loads(_stored_text(state["book_notices_json"]))),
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


def _optional_text(value: object) -> str | None:
    return None if value is None else _stored_text(value)


def figi_result_from_json(text: str) -> FigiResult:
    """Strict: the fields are the types `figi_result_json` writes, or it is a ValueError."""
    found = json.loads(text)
    if type(found) is not dict:
        raise ValueError("a stored check result is not a map")
    return FigiResult(
        _stored_text(found["figi"]),
        _texts(found["checked_names"]),
        _texts(found["flags"]),
        _optional_text(found["returned_name"]),
        _optional_text(found["market_sector"]),
        _optional_text(found["security_type"]),
        _optional_text(found["failure"]),
    )


@dataclass(frozen=True)
class _Started:
    """A read that has begun: its settings, its time and its place in the attempt sequence."""

    path: str
    revision: int
    at: datetime
    seq: int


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
    rv_history: dict[str, Any]
    book: RvBookRead | None = None
    identifiers: tuple[dict[str, Any], ...] = ()
    inputs: tuple[dict[str, Any], ...] = ()
    last_check: dict[str, Any] | None = None  # the last finished check (only when asked)


def _all(db: sqlite3.Connection, sql: str) -> tuple[dict[str, Any], ...]:
    return tuple(dict(row) for row in db.execute(sql))


def _state(db: sqlite3.Connection) -> dict[str, Any]:
    row = db.execute("SELECT * FROM state WHERE id = 1").fetchone()
    if row is None:
        raise ValueError("the store has no state row")
    return dict(row)


def _book_key(state: Mapping[str, Any]) -> tuple[object, object, object]:
    return state["book_path"], state["book_read_at"], state["book_version"]


def _load(
    db: sqlite3.Connection, *, history: bool, cached: object, matching: bool = False
) -> _Stored:
    """Everything in one transaction, the stored FIGIs and name inputs included (a snapshot
    carries them). `matching` also reads the last check."""
    with _transaction(db), _decoding("The market store"):
        last = db.execute("SELECT * FROM reads ORDER BY seq DESC, id DESC LIMIT 1").fetchone()
        state = _state(db)
        ran = db.execute("SELECT * FROM check_runs WHERE id = 1").fetchone() if matching else None
        return _Stored(
            _read_options(db),
            state,
            None if last is None else dict(last),
            _all(db, "SELECT read_at, row_count, error FROM reads ORDER BY seq DESC, id DESC")
            if history
            else (),
            None
            if _book_key(state) == cached
            else _all(db, "SELECT * FROM tabs ORDER BY position"),
            _all(db, "SELECT tab, l1, l2 FROM mapping ORDER BY position"),
            _all(db, "SELECT name, borrower_name FROM aliases ORDER BY position"),
            tuple(row[0] for row in db.execute("SELECT result_json FROM figi_checks")),
            market_history.history_status(db),
            identifiers=_all(db, "SELECT * FROM identifiers ORDER BY issuer, tab, line"),
            last_check=None if ran is None else dict(ran),
            inputs=_all(db, "SELECT * FROM name_inputs ORDER BY issuer"),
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
                {
                    _stored_text(row["tab"]): (_stored_text(row["l1"]), _stored_text(row["l2"]))
                    for row in stored.mapping
                }
            ),
            aliases=tuple(
                Alias(_stored_text(row["name"]), _stored_text(row["borrower_name"]))
                for row in stored.aliases
            ),
            checks=MappingProxyType({result.figi: result for result in checks}),
            last_error=_optional_text(stored.last["error"]) if stored.last else None,
            bound=_bound_of(stored.identifiers, stored.inputs),
            catalog_version=int(stored.state["catalog_version"]),
        )


def _encodes(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def rv_issuers(identities: Sequence[MarketIssuer]) -> tuple[RvIssuer, ...]:
    """The issuers for matching: each key's non-empty names and aliases, first seen, one per
    folded form. A CIK and a ticker are not names (G-22)."""
    names: dict[str, dict[str, str]] = {}
    for one in identities:
        if not _encodes(one.key):
            _LOGGER.warning("An issuer whose key is not valid text was left out of matching.")
            continue
        held = names.setdefault(one.key, {})
        for text in (one.name, *one.aliases):
            if not _encodes(text):
                _LOGGER.warning("An issuer name that is not valid text was left out of matching.")
            elif _folded(text):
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


def tab_sector(snapshot: Snapshot, title: str) -> dict[str, str] | None:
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
        "schema_version": None if book is None else book.schema_version,
        "workbook_as_of_date": (
            book.workbook_as_of_date.isoformat() if book and book.workbook_as_of_date else None
        ),
        "date_source": None if book is None else book.date_source,
        "notices": [] if book is None else list(book.notices),
        "stale": snapshot.stale,
        "history": reads,
        "rv_history": stored.rv_history if stored else market_history.EMPTY_STATUS.copy(),
        "reader": reader,
        "in_flight_since": None if in_flight_since is None else in_flight_since.isoformat(),
        "tabs": [
            {
                "tab": tab.tab,
                "tab_kind": tab.tab_kind,
                "result": tab.result,
                "rows": len(tab.rows),
                "kept": tab.kept,
                "rows_read_at": tab.rows_read_at.isoformat() if tab.rows_read_at else None,
                "notes": list(tab.notes),
                "sector": tab_sector(snapshot, tab.tab),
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


# --- The admin edits, the matching sections and the OpenFIGI check (T5a2) ----------------------

_MAX_MAPPING = 200
_MAX_ALIASES = 500
_MAX_TEXT = 200
_CATALOG_STATEMENTS = {
    "mapping": ("DELETE FROM mapping", "INSERT INTO mapping VALUES (?, ?, ?, ?, ?)"),
    "aliases": ("DELETE FROM aliases", "INSERT INTO aliases VALUES (?, ?, ?, ?, ?)"),
}
_MATCH_TRIES = 3  # versioned matching (P-4, I13)
NO_BORROWER = "no Borrower Name"
# A running check stamps `state.check_seen` before each request. A mark not seen for this long is
# a dead check's (its process went away, or its mark could not be cleared) and no longer blocks a
# new check. It is above one request (30 s timeout), one Retry-After wait (60 s) and the pacing.
_CHECK_EXPIRY = timedelta(minutes=5)


class CheckRunning(MarketFileError):
    """A check is already running (the HTTP layer answers 409)."""


_RAISE_CATALOG_VERSION = "UPDATE state SET catalog_version = catalog_version + 1 WHERE id = 1"


def _raise_catalog_version(db: sqlite3.Connection) -> None:
    """Raise `catalog_version`; a store without its one state row cannot, so the write that was
    to be overtaken-proof is refused (the caller's transaction rolls back)."""
    if db.execute(_RAISE_CATALOG_VERSION).rowcount != 1:
        raise sqlite3.DatabaseError("The market store has no state row to raise the version on.")


def _stored_key(value: object) -> str:
    """The key `clear_binding` names, exactly as stored (keys are never trimmed on write): text
    that encodes as UTF-8, is not empty and is its own `.strip()`. No length cap. The refusal
    names neither the key nor a path."""
    if type(value) is not str:
        raise MarketFileError("The issuer key must be text.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise MarketFileError("The issuer key must be valid text.") from None
    if not value or value != value.strip():
        raise MarketFileError("The issuer key must be the stored key, not empty or padded.")
    return value


def _entry_text(value: object, what: str) -> str:
    if type(value) is not str:
        raise MarketFileError(f"Each {what} must be text.")
    text = value.strip()
    if not 1 <= len(text) <= _MAX_TEXT:
        raise MarketFileError(f"Each {what} must be 1 to {_MAX_TEXT} characters.")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise MarketFileError(f"Each {what} must be valid text.") from None
    return text


def _entries(rows: object, keys: tuple[str, ...], limit: int, what: str) -> list[dict[str, str]]:
    """The rows of one admin table: a list of at most `limit` maps with exactly `keys`."""
    if type(rows) is not list:
        raise MarketFileError(f"Supply the {what} as a list.")
    if len(rows) > limit:
        raise MarketFileError(f"Supply at most {limit} {what} rows.")
    found: list[dict[str, str]] = []
    for row in rows:
        if type(row) is not dict or row.keys() != set(keys):
            raise MarketFileError(f"Each {what} row needs {', '.join(keys)}.")
        found.append({key: _entry_text(row[key], key.replace("_", " ")) for key in keys})
    return found


def _bics_spelling(l1: str, l2: str) -> tuple[str, str]:
    """The BICS list's own spelling of a pair `check_tab_mapping` has accepted."""
    for known, groups in BICS.items():
        if folded_title(known) == folded_title(l1):
            for group in groups:
                if folded_title(group) == folded_title(l2):
                    return known, group
    raise MarketFileError("The sector is not in the BICS list.")


def _mapping_rows(rows: object) -> list[tuple[object, ...]]:
    entries = _entries(rows, ("tab", "l1", "l2"), _MAX_MAPPING, "mapping")
    folded_titles = [folded_title(entry["tab"]) for entry in entries]
    if len(set(folded_titles)) != len(folded_titles):
        raise MarketFileError("Two tab titles are the same once case and spacing are ignored.")
    try:
        check_tab_mapping({entry["tab"]: (entry["l1"], entry["l2"]) for entry in entries})
    except ValueError as error:
        raise MarketFileError(str(error)) from None
    return [
        (place, entry["tab"], title, *_bics_spelling(entry["l1"], entry["l2"]))
        for place, (entry, title) in enumerate(zip(entries, folded_titles, strict=True))
    ]


def _alias_rows(rows: object) -> list[tuple[object, ...]]:
    entries = _entries(rows, ("name", "borrower_name"), _MAX_ALIASES, "alias")
    keys = [(_folded(entry["name"]), _folded(entry["borrower_name"])) for entry in entries]
    if len(set(keys)) != len(keys):
        raise MarketFileError("The same alias is listed twice.")
    return [
        (place, entry["name"], entry["borrower_name"], *key)
        for place, (entry, key) in enumerate(zip(entries, keys, strict=True))
    ]


def figi_current(result: FigiResult, names: Iterable[str]) -> bool:
    """A stored check result describes a FIGI only while the Borrower Names it was checked with
    are that FIGI's current ones (I9)."""
    return result.checked_names == tuple(sorted(set(names)))


@dataclass(frozen=True)
class _FigiRow:
    """A stored row that supplies a FIGI, and the Borrower Name beside it (None: not supplied)."""

    row: RvRow
    figi: str
    borrower: str | None


def _written(row: RvRow, header: str) -> str | None:
    cell = row.values.get(header)
    if cell is None or not isinstance(cell.value, str) or not cell.value.strip():
        return None
    return cell.value


def _figi_rows(rows: Sequence[RvRow]) -> list[_FigiRow]:
    found: list[_FigiRow] = []
    for row in rows:
        figi = _written(row, "FIGI")
        if figi is not None:
            found.append(_FigiRow(row, figi, _written(row, "Borrower Name")))
    return found


def _figi_names(held: Sequence[_FigiRow]) -> dict[str, tuple[str, ...]]:
    """Each FIGI's distinct Borrower Names, sorted: what a check compares and stores."""
    names: dict[str, set[str]] = {}
    for item in held:
        if item.borrower is not None:
            names.setdefault(item.figi, set()).add(item.borrower)
    return {figi: tuple(sorted(found)) for figi, found in names.items()}


def figi_borrower_names(rows: Sequence[RvRow]) -> dict[str, tuple[str, ...]]:
    """Each stored FIGI's distinct Borrower Names, sorted: what `figi_current` compares."""
    return _figi_names(_figi_rows(rows))


def _owners(match: MatchResult | None) -> dict[tuple[str, int], str]:
    """(tab, line) -> the app issuer key whose match holds that row."""
    if match is None:
        return {}
    return {
        (row.tab, row.line): found.issuer
        for found in match.issuers.values()
        if found.matched_by is not None
        for row in found.rows
    }


def _identifier_text(value: RvValue) -> str | None:
    if value.value is None:
        return None
    return value.value if isinstance(value.value, str) else str(value.value)


def _identifier_rows(match: MatchResult) -> set[tuple[str, str, int, str | None, str | None]]:
    return {
        (found.issuer, row.tab, row.line, _identifier_text(bloomberg), _identifier_text(figi))
        for found in match.issuers.values()
        if found.matched_by is not None
        for row, (bloomberg, figi) in zip(found.rows, found.identifiers, strict=True)
    }


def _held_tuple(row: Mapping[str, Any]) -> tuple[Any, ...]:
    return (row["issuer"], row["tab"], row["line"], row["bloomberg"], row["figi"])


def _held_identifiers(rows: Sequence[Mapping[str, Any]]) -> set[tuple[Any, ...]]:
    return {_held_tuple(row) for row in rows}


def _figis_by_issuer(pairs: Iterable[tuple[Any, Any]]) -> dict[str, set[str]]:
    """Issuer key -> its distinct FIGIs, from (issuer, figi) pairs; a pair with no FIGI adds none
    and an issuer with none is absent. A stored value that is not text is a DatabaseError."""
    found: dict[str, set[str]] = {}
    with _decoding("The stored identifiers"):
        for issuer, figi in pairs:
            if figi is not None:
                found.setdefault(_stored_text(issuer), set()).add(_stored_text(figi))
    return found


def _stored_figis(rows: Sequence[Mapping[str, Any]]) -> dict[str, frozenset[str]]:
    """Issuer key -> the FIGIs stored for it (the `identifiers` table, O-14)."""
    found = _figis_by_issuer((row["issuer"], row["figi"]) for row in rows)
    return {key: frozenset(figis) for key, figis in found.items()}


def _bound_of(
    identifiers: Sequence[Mapping[str, Any]], inputs: Sequence[Mapping[str, Any]]
) -> Mapping[str, BoundFigis]:
    """Per issuer key, its stored FIGIs and the inputs they were written from."""
    held = _held_inputs(inputs)
    return MappingProxyType(
        {key: BoundFigis(figis, held.get(key)) for key, figis in _stored_figis(identifiers).items()}
    )


def _changed_inputs(
    current: Mapping[str, tuple[str, ...]], held: Mapping[str, tuple[str, ...]]
) -> set[str]:
    """The issuers whose names or alias targets differ from those their stored FIGIs were written
    from; an issuer with no stored inputs has not changed. One rule for `_matched` and
    `bound_figis`."""
    return {key for key, found in current.items() if key in held and held[key] != found}


def bound_figis(snapshot: Snapshot, issuers: Sequence[MarketIssuer]) -> dict[str, frozenset[str]]:
    """The stored FIGIs `_matched` keeps for these issuers, read from the snapshot, no write: an
    issuer's FIGIs count only while its current inputs equal the stored ones (O-14)."""
    current = _inputs_of(issuers, snapshot.aliases)
    held = {key: b.inputs for key, b in snapshot.bound.items() if b.inputs is not None}
    changed = _changed_inputs(current, held)
    return {key: b.figis for key, b in snapshot.bound.items() if key not in changed}


def _versions(state: Mapping[str, Any]) -> tuple[object, ...]:
    """What a match was made from: the stored book and the catalogue (mapping, aliases)."""
    return (*_book_key(state), state["catalog_version"])


def _match_of(
    snapshot: Snapshot, issuers: Sequence[MarketIssuer], stored: Sequence[Mapping[str, Any]]
) -> MatchResult:
    rows = () if snapshot.book is None else snapshot.book.issuer_rows()
    return match_issuers(
        rows, rv_issuers(issuers), snapshot.aliases, snapshot.mapping, _stored_figis(stored)
    )


def _check_active(state: Mapping[str, Any], now: datetime) -> bool:
    """A check is marked running in the store, and the mark has not expired. The distance is
    absolute on purpose: a dead mark stamped ahead of a clock that was set back would otherwise
    block checks for as long as the step. A run whose mark was taken over stops by its own fence
    (`_switch_on`, `_store_check`), not by this test."""
    started = state["check_started"]
    if started is None:
        return False
    seen = state["check_seen"] if state["check_seen"] is not None else started
    with _decoding("The check marker"):
        return abs(now - datetime.fromisoformat(_stored_text(seen))) < _CHECK_EXPIRY


def _inputs_of(
    issuers: Sequence[MarketIssuer], aliases: Sequence[Alias]
) -> dict[str, tuple[str, ...]]:
    """Per issuer key, the folded names and alias targets its name and alias steps work from."""
    found: dict[str, tuple[str, ...]] = {}
    for issuer in rv_issuers(issuers):
        names = {_folded(name) for name in issuer.names}
        targets = {_folded(a.borrower_name) for a in aliases if _folded(a.name) in names}
        found[issuer.key] = tuple(sorted(names | targets))
    return found


def _held_inputs(rows: Sequence[Mapping[str, Any]]) -> dict[str, tuple[str, ...]]:
    with _decoding("The name inputs"):
        return {_stored_text(row["issuer"]): _texts(json.loads(row["inputs_json"])) for row in rows}


def _unmatched_issuers(match: MatchResult | None, issuers: Sequence[MarketIssuer]) -> list[Any]:
    if match is None:
        return []
    names = {one.key: one.names[0] if one.names else None for one in rv_issuers(issuers)}
    return [
        {"issuer": key, "name": names[key], "reason": match.issuers[key].reason}
        for key in match.unmatched
    ]


def _last_check(ran: Mapping[str, Any] | None) -> tuple[str | None, str | None, list[str]]:
    """When the last finished check ran, the read it used, and its failure lines."""
    if ran is None:
        return None, None, []
    with _decoding("The last check"):
        failures = json.loads(ran["failures_json"])
        return (
            _stored_text(ran["ran_at"]),
            _optional_text(ran["book_read_at"]),
            list(_texts(failures)),
        )


def _figi_flags(
    held: Sequence[_FigiRow], snapshot: Snapshot, owners: Mapping[tuple[str, int], str]
) -> list[dict[str, object]]:
    names = _figi_names(held)
    flags: list[dict[str, object]] = []
    for item in held:
        result = snapshot.checks.get(item.figi)
        if item.borrower is None or result is None or not figi_current(result, names[item.figi]):
            continue
        if result.flags or result.failure:
            flags.append(
                {
                    "figi": item.figi,
                    "tab": item.row.tab,
                    "line": item.row.line,
                    "borrower_name": item.borrower,
                    "issuer": owners.get((item.row.tab, item.row.line)),
                    "flags": list(result.flags),
                    "failure": result.failure,
                    "returned_name": result.returned_name,
                    "market_sector": result.market_sector,
                    "security_type": result.security_type,
                }
            )
    return flags


@dataclass(frozen=True)
class _Matched:
    """What one admin status or check start worked from."""

    stored: _Stored | None
    snapshot: Snapshot
    match: MatchResult | None
    inputs: Mapping[str, tuple[str, ...]] = MappingProxyType({})
    kept: frozenset[tuple[Any, ...]] = frozenset()  # held rows of issuers left unmatched by sharing
    written: bool = False  # `identifiers` was rewritten (or found equal) from `match`


def _openfigi_status(matched: _Matched, running: bool, did_not_finish: bool) -> dict[str, object]:
    snapshot = matched.snapshot
    held = _figi_rows(() if snapshot.book is None else snapshot.book.issuer_rows())
    ran_at, checked_read_at, failures = _last_check(
        None if matched.stored is None else matched.stored.last_check
    )
    return {
        "enabled": matched.stored is not None and bool(matched.stored.state["openfigi"]),
        "state": "running" if running else "idle",
        "last_run": ran_at,
        "checked_read_at": checked_read_at,
        "failures": (["check did not finish"] if did_not_finish else []) + failures,
        "skipped": [
            {"tab": item.row.tab, "line": item.row.line, "reason": NO_BORROWER}
            for item in held
            if item.borrower is None
        ],
        "flags": _figi_flags(held, snapshot, _owners(matched.match)),
    }


def _held_rows(matched: _Matched) -> list[tuple[Any, ...]]:
    """The (issuer, tab, line, bloomberg, figi) rows the store holds once this status is made:
    the rewritten ones when the match was written, else the ones read in its transaction."""
    stored, match = matched.stored, matched.match
    if stored is None:
        return []
    if matched.written and match is not None:
        return sorted(_identifier_rows(match) | matched.kept, key=lambda r: (r[0], r[1], r[2]))
    return [_held_tuple(r) for r in stored.identifiers]


def _bindings(matched: _Matched, issuers: Sequence[MarketIssuer]) -> list[dict[str, object]]:
    """One entry per given issuer that holds at least one stored FIGI: its FIGIs (sorted,
    distinct) and the book rows they sit on, in book order; by display name, then key. A stored
    value that is not what it must be is a DatabaseError (strict decode)."""
    book = matched.snapshot.book
    order = {} if book is None else {found.tab: at for at, found in enumerate(book.tabs)}
    names = {one.key: one.names[0] if one.names else "" for one in rv_issuers(issuers)}
    held = _held_rows(matched)
    figis = _figis_by_issuer((issuer, figi) for issuer, _tab, _line, _bloomberg, figi in held)
    found: dict[str, list[tuple[str, int]]] = {}
    with _decoding("The stored identifiers"):
        for issuer, tab, line, _bloomberg, _figi in held:
            key = _stored_text(issuer)
            if key in names and key in figis:
                found.setdefault(key, []).append((_stored_text(tab), _whole(line)))
    return [
        {
            "issuer": key,
            "name": names[key],
            "figis": sorted(figis[key]),
            "rows": [
                {"tab": tab, "line": line}
                for tab, line in sorted(found[key], key=lambda r: (order.get(r[0], len(order)), *r))
            ],
        }
        for key in sorted(found, key=lambda k: (names[k], k))
    ]


def _computed_sections(
    matched: _Matched, issuers: Sequence[MarketIssuer], running: bool, did_not_finish: bool
) -> dict[str, object]:
    """The status sections that are computed when asked: matching, sector notes, the check."""
    book = matched.snapshot.book
    match = matched.match
    return {
        "unmatched": _unmatched_issuers(match, issuers),
        "unmatched_borrowers": [] if match is None else list(match.unmatched_borrowers),
        "sector_notes": [
            {"tab": n.tab, "line": n.line, "l1": n.l1, "l2": n.l2, "reason": n.reason}
            for n in admin_notes(() if book is None else book.issuer_rows())
        ],
        "openfigi": _openfigi_status(matched, running, did_not_finish),
    }


def _pinned_issuers(rows: Sequence[sqlite3.Row]) -> tuple[MarketIssuer, ...]:
    with _decoding("The stored pinned Signal identities"):
        items = []
        for r in rows:
            k, n, c = _stored_text(r[0]), _stored_text(r[1]), _stored_text(r[2])
            items.append(MarketIssuer(k, n, c, aliases=_texts(json.loads(_stored_text(r[3])))))
        return tuple(items)


class Desk:
    """One worker per live application. The stored book is the last good rows of each RV book tab
    (invariants I1 to I12 of the Phase B plan: the lock is held only around sqlite work, a read
    commits only for the settings it started with, last good never crosses files)."""

    def __init__(
        self,
        root: Path,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        on_purge: Callable[[int], None] | None = None,
    ) -> None:
        self._store = root / "_engine" / "market.sqlite"
        self._clock = clock
        self._lock = threading.Lock()
        self._purge_hooks = [on_purge] if on_purge is not None else []
        self._pinned_snapshot: tuple[MarketIssuer, ...] = ()
        self._pinned_loaded: bool = False
        self._pin_epoch = 0
        self._compact_retry_at: float | None = None  # a `monotonic()` time
        # consecutive failed compactions and the last error, kept in memory because a full or
        # read-only disk cannot record them in the store; a restart resets them, and another
        # process on the store shows only its own
        self._compact_failures = 0
        self._compact_last_error = ""
        self._compact_busy = 0  # consecutive deferrals because the file stayed busy
        self._pin_inflight: threading.Event | None = None
        self._pin_thread: threading.Thread | None = None
        self._pin_lock = threading.Lock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._worker: threading.Thread | None = None
        self._reading_since: datetime | None = None  # a read is in flight in this desk (I5)
        self._failed: tuple[int, datetime] | None = None  # (revision, time) of a failed commit
        self._cache: tuple[object, RvBookRead | None] = (None, None)  # (book key, decoded book)
        self._fill = threading.Lock()  # one decode per key (not the store lock)
        self._check_running = False  # guarded by `_lock` (I5: at most one check)
        self._check_died = False  # the last check ended without a result
        self._check_stop: threading.Event | None = None  # the running check's own stop event
        self._check_marker: str | None = None  # the stamp this desk put in `state.check_started`
        self._check_thread: threading.Thread | None = None

    def _connect(self, *, busy_wait: float = 5.0) -> sqlite3.Connection:
        """Open the store and migrate it; `busy_wait` bounds SQLite's lock wait from the first
        statement, so a caller with a deadline also bounds the migration."""
        _refuse_links(self._store)
        self._store.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self._store, isolation_level=None, timeout=busy_wait)
        try:
            db.row_factory = sqlite3.Row
            # freed pages are zeroed on every write path (book rewrite, same-day snapshot
            # replacement, purge), not left readable in the file
            db.execute("PRAGMA secure_delete = ON")
            _migrate(db)
        except BaseException:
            db.close()
            raise
        return db

    def _stored(self, *, history: bool, matching: bool = False) -> _Stored | None:
        cache = self._cache
        with self._lock:
            if not self._store.exists():
                return None
            with closing(self._connect()) as db:
                stored = _load(db, history=history, cached=cache[0], matching=matching)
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

    def set_retain_history(self, enabled: object) -> None:
        if not isinstance(enabled, bool):
            raise MarketFileError("Retain RV history must be on or off.")
        sql = "UPDATE rv_history_meta SET retain_history = ? WHERE id = 1 RETURNING id"
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            market_history.require_meta(db.execute(sql, (enabled,)).fetchone())

    def purge_history(self) -> int:
        """Delete the stored RV history. Once committed (and the hooks have run) the purge is a
        success: a compaction that fails is logged and stays owed in the store (`store_compaction`),
        retried by the worker, not an error."""
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            revision = market_history.purge_history_rows(db, self._clock())
            db.execute("UPDATE store_compaction SET pending = 1 WHERE id = 1")
            db.execute("UPDATE store_compaction_mark SET generation = generation + 1 WHERE id = 1")
            hooks = tuple(self._purge_hooks)
        _LOGGER.warning("RV history purged (revision %s).", revision)
        for hook in hooks:  # eviction never waits for the compaction
            hook(revision)
        self._compact()  # at once; if it fails the store still owes it
        return revision

    def _compact(self) -> _Compaction:
        """VACUUM on its own connection with `_lock` released (it takes SQLite's own exclusive
        lock), so other desk calls are not held for the whole compaction. It also drops bytes
        freed earlier. The protocol (the VACUUM must not clear a mark made after it started):
        T0 reads the owed generation and the change counter; the VACUUM runs; T2 clears the flag
        only if the counter moved by exactly the VACUUM's own step (nobody wrote between) and
        the generation is the one T0 read, and in either case re-stamps the store. Returns DONE
        when cleared, OWED when the store is still owed (a write or mark landed meanwhile; with
        the counter unreadable only the generation check applies), FAILED when the VACUUM or its
        bookkeeping raised (logged at WARNING; the flag stays set so a restart or another desk
        still sees it)."""
        try:
            _refuse_links(self._store)
            wait = _COMPACT_BUSY_MS / 1000
            with closing(sqlite3.connect(self._store, isolation_level=None, timeout=wait)) as db:
                db.execute("PRAGMA secure_delete = ON")
                generation, before = _owed_mark(db)
                if not _vacuum_unless_busy(db):
                    self._count_busy()
                    return _Compaction.OWED
                with _transaction(db, "BEGIN IMMEDIATE", stamp=False):
                    cleared = self._clear_if_unchanged(db, generation, before)
        except (sqlite3.Error, OSError) as error:
            if isinstance(error, sqlite3.OperationalError) and _is_busy(error):
                # Another writer holds the file past T0's or T2's wait: owed, not failed.
                _LOGGER.info("RV history compaction deferred: the store file was busy.")
                self._count_busy()
                return _Compaction.OWED
            _LOGGER.warning(
                "RV history compaction failed and is pending (%s: %s).", type(error).__name__, error
            )
            with self._lock:
                self._compact_failures += 1
                self._compact_last_error = f"{type(error).__name__}: {error}"
            return _Compaction.FAILED
        with self._lock:
            self._compact_failures, self._compact_last_error = 0, ""
            if cleared:
                self._compact_busy = 0
        return _Compaction.DONE if cleared else _Compaction.OWED

    def _reset_compact_counts(self) -> None:
        """The store is not owed: the consecutive busy and failure counts of an earlier episode
        must not carry into the next one."""
        with self._lock:
            self._compact_busy = 0
            self._compact_failures, self._compact_last_error = 0, ""

    def _count_busy(self) -> None:
        with self._lock:
            self._compact_busy += 1

    @staticmethod
    def _clear_if_unchanged(db: sqlite3.Connection, generation: int, before: int | None) -> bool:
        """T2 of `_compact`: clear the flag if nothing but our VACUUM changed the file."""
        after = _change_counter(db)
        watching = _watching(db)
        # An unreadable counter at T0 or T2 cannot be compared: the generation check alone clears.
        if before is None or after is None:
            quiet = True
        else:
            quiet = after == (before + 1) & _COUNTER_MASK
        quiet = quiet or not watching
        cleared = (
            quiet
            and db.execute(
                "UPDATE store_compaction SET pending = 0 WHERE id = 1"
                " AND (SELECT generation FROM store_compaction_mark WHERE id = 1) = ?",
                (generation,),
            ).rowcount
            == 1
        )
        if watching:
            # A write that landed between the VACUUM and here (its counter step is not ours) may
            # have freed bytes the VACUUM did not see: re-stamping alone would hide it, so the
            # store is marked owed again. An unreadable counter is not treated as a write.
            mark = int(not quiet)
            stamp = -1 if after is None else (after + 1) & _COUNTER_MASK
            _mark(db, mark, stamp)
        return bool(cleared)

    def _compaction_owed(self) -> bool:
        """Owed when the flag is set, or when the stamp no longer matches the file change counter
        (a write by a version that cannot stamp). The stamp and the counter are read without a
        transaction: the counter is read before and after the stamp and the pair is used only
        if it did not move (a few tries; a counter that keeps moving counts as owed, which only
        costs an extra compaction)."""
        if not self._store.exists():
            return False
        with self._lock, closing(self._connect()) as db:
            if not _watching(db):
                row = db.execute("SELECT pending FROM store_compaction WHERE id = 1").fetchone()
                return row is not None and bool(row[0])
            for _ in range(_COUNTER_TRIES):
                first = _change_counter(db)
                row = db.execute(
                    "SELECT c.pending, COALESCE(m.stamp, -1) FROM store_compaction c"
                    " LEFT JOIN store_compaction_mark m ON m.id = c.id WHERE c.id = 1"
                ).fetchone()
                if row is None:
                    return False
                if bool(row[0]) or first is None or row[1] == -1:
                    return bool(row[0])
                if _change_counter(db) == first:
                    return bool(row[1] != first)
        return True

    def _compact_if_owed(self) -> None:
        """The worker's retry of an owed compaction, at most once per `_COMPACT_RETRY` after a
        failure. VACUUM runs with `_lock` released."""
        retry_at = self._compact_retry_at
        if retry_at is not None and monotonic() < retry_at:
            return
        if not self._compaction_owed():
            self._reset_compact_counts()
            return
        if self._compact() is not _Compaction.DONE:
            self._compact_retry_at = monotonic() + _COMPACT_RETRY.total_seconds()

    def register_on_purge(self, cb: Callable[[int], None]) -> None:
        with self._lock:
            self._purge_hooks.append(cb)

    def query_history[T](
        self, fn: Callable[[sqlite3.Connection], T], *, timeout: float = 5.0
    ) -> T | None:
        _refuse_links(self._store)
        if not self._store.exists():
            return None
        try:
            db = sqlite3.connect(
                f"{self._store.absolute().as_uri()}?mode=ro", uri=True, timeout=timeout
            )
        except sqlite3.OperationalError:
            if self._store.exists():
                raise
            return None
        with closing(db):
            db.row_factory = sqlite3.Row
            missing = (
                "no such table: pinned_signal_identities",
                "no such table: pinned_signal_state",
                "no such table: pinned_signal_file",
            )
            try:
                return fn(db)
            except sqlite3.OperationalError as error:
                if str(error) not in missing and not str(error).startswith("no such table: rv_"):
                    raise
        return None

    def history_revision(self) -> int:
        with self._lock:
            if self._store.exists():
                with closing(self._connect()) as db:
                    return int(market_history.history_status(db)["revision"])
        return 0

    def _refresh_pins(self, epoch: int, *, timeout: float) -> tuple[MarketIssuer, ...]:
        rows = self.query_history(lambda db: db.execute(_PINS_SQL).fetchall(), timeout=timeout)
        issuers = _pinned_issuers(rows) if rows is not None else ()
        with self._pin_lock:
            if self._pin_epoch == epoch:
                self._pinned_snapshot, self._pinned_loaded = issuers, rows is not None
            return self._pinned_snapshot

    def _warm_pins(self, epoch: int, done: threading.Event) -> None:
        try:
            self._refresh_pins(epoch, timeout=0.0)
        except (OSError, sqlite3.Error) as error:
            _LOGGER.warning("Pinned Signal identity read failed (%s).", type(error).__name__)
        finally:
            done.set()
            with self._pin_lock:
                if self._pin_inflight is done:
                    self._pin_inflight = None

    def pinned_signal_identities(
        self, *, deadline_s: float | None = None
    ) -> tuple[MarketIssuer, ...]:
        """Return committed pins, bypassing disk for a warm snapshot on the deadline path."""
        t0 = monotonic()
        expires = None if deadline_s is None else t0 + deadline_s
        if deadline_s is None:
            _refuse_links(self._store)
            exists = self._store.exists()
        else:
            exists = False
        with self._pin_lock:
            warm = self._pinned_loaded
            if warm and deadline_s is not None:
                return self._pinned_snapshot
        # Link refusal and existence checks stay outside the lock; the re-check settles the race.
        if warm and exists:
            with self._pin_lock:
                if self._pinned_loaded:
                    return self._pinned_snapshot
        with self._pin_lock:
            epoch = self._pin_epoch
            if self._pinned_loaded and (deadline_s is not None or exists):
                return self._pinned_snapshot
            if deadline_s is None:
                done = None
            elif deadline_s <= 0 or self._stopped.is_set():
                return self._pinned_snapshot
            elif (done := self._pin_inflight) is None:
                done = threading.Event()
                worker = threading.Thread(
                    target=self._warm_pins, args=(epoch, done), name="pin-read", daemon=True
                )
                worker.start()
                self._pin_inflight, self._pin_thread = done, worker
        if done is not None:
            remaining = 0.0 if expires is None else max(0.0, expires - monotonic())
            done.wait(remaining)
            with self._pin_lock:
                return self._pinned_snapshot
        return self._refresh_pins(epoch, timeout=5.0)

    def update_pinned_signal_identities(
        self,
        identities: Sequence[MarketIssuer],
        *,
        generation: int | None = None,
        epoch: str | None = None,
        file_stamp: FileStamp | None = None,
        deadline_s: float | None = None,
    ) -> None:
        """Store the Signal projection's pins. It writes only when the identities, generation or
        epoch differ from what is stored, found first without the write lock. A projection of a
        different epoch (its file was lost, republished or restored) replaces the pins whatever
        its generation, so the pins can never stay fixed to an epoch; a stale call that lands
        late is put right by the next fresh read. An empty epoch is not given. Within one epoch
        (`stale_same_epoch`) publishing is ordered by generation: a higher one replaces the pins
        and a lower one is stale. A lower generation from a fresher file (stamp time per
        `stamp_time_ns`) is a restore and replaces them, setting the restored flag; while the
        pins are restored, a higher generation from an older file is a stale result of the
        pre-restore file and is refused. A missing stamp or a tie falls back to the generation.
        A same-generation read of a fresher file records its stamp.
        With `deadline_s`, the
        desk lock and SQLite's busy wait are bounded by what remains of it: on timeout the stored
        pins stay as they are, one warning is logged and the caller keeps its cached pins."""
        epoch = epoch or None
        t0 = monotonic()

        def left() -> float | None:
            return None if deadline_s is None else max(0.0, deadline_s - (monotonic() - t0))

        pins = {(i.key, i.name, i.cik): replace(i, ticker="") for i in identities}
        _refuse_links(self._store)
        exists = self._store.exists()
        if generation is None and not pins and not exists:
            return
        try:
            with self._pin_lock:
                pin_epoch = self._pin_epoch
            read_wait = left()
            stored = (
                self._compare_stored_pins(5.0 if read_wait is None else read_wait)
                if exists
                else None
            )
            if (found := self._unchanged(stored, pins, generation, epoch, file_stamp)) is not None:
                with self._pin_lock:
                    if self._pin_epoch == pin_epoch:  # a concurrent write has published newer pins
                        self._pin_epoch += 1
                        self._pinned_snapshot, self._pinned_loaded = found, True
                return
            self._write_pins(pins, generation, epoch, file_stamp, left)
        except _PinWriteTimeout as error:
            _LOGGER.warning("Pinned Signal identities were not updated: %s", error)

    def _compare_stored_pins(self, wait: float) -> _StoredPins | None:
        """The stored pins without the write lock. A store that another connection holds locked
        past `wait` is a `_PinWriteTimeout`, as for the write (the caller logs one warning and
        keeps its pins). A store not yet migrated (no `state` table, or a `state` table before the
        pin generation column) has nothing to compare, so the write path migrates it.
        Any other error is raised."""
        try:
            return self.query_history(self._stored_pins, timeout=wait)
        except sqlite3.OperationalError as error:
            text = str(error)
            if "locked" in text or "busy" in text:
                raise _PinWriteTimeout("the store is locked") from error
            if text in _UNMIGRATED:
                return None
            raise

    @staticmethod
    def _stored_pins(db: sqlite3.Connection) -> _StoredPins | None:
        if (row := db.execute(_PINS_GENERATION_SQL).fetchone()) is None:
            return None
        found = db.execute(_PINS_SQL).fetchall()
        return (*_pin_file(row), {r[:3]: r[3] for r in found}, found)

    @staticmethod
    def _unchanged(
        stored: _StoredPins | None,
        pins: dict[tuple[str, str, str], MarketIssuer],
        generation: int | None,
        epoch: str | None,
        file_stamp: FileStamp | None = None,
    ) -> tuple[MarketIssuer, ...] | None:
        """The pins to publish when no write is needed, else None."""
        if stored is None:
            return None
        gen, stored_epoch, stored_stamp, restored, rows, raw = stored
        if epoch is not None and epoch != stored_epoch:
            return None  # a different epoch (the projection file was replaced) resets the pins
        if generation is not None and stale_same_epoch(
            generation, file_stamp, gen, stored_stamp, restored
        ):
            return _pinned_issuers(raw)  # a stale projection leaves the stored pins as they are
        wanted = {key: json.dumps(issuer.aliases) for key, issuer in pins.items()}
        same = generation is None or generation == gen
        if same and wanted == rows and not _newer_stamp(file_stamp, stored_stamp):
            return tuple(pins[key] for key in sorted(pins))
        return None

    def _write_pins(
        self,
        pins: dict[tuple[str, str, str], MarketIssuer],
        generation: int | None,
        epoch: str | None,
        file_stamp: FileStamp | None,
        left: Callable[[], float | None],
    ) -> None:
        remaining = left()
        if not self._lock.acquire(timeout=-1 if remaining is None else remaining):
            raise _PinWriteTimeout("the desk is busy")
        try:
            snapshot = self._write_pins_locked(pins, generation, epoch, file_stamp, left())
            with self._pin_lock:
                # Publish after commit while the writer lock still orders updates on this desk.
                self._pin_epoch += 1
                self._pinned_snapshot, self._pinned_loaded = snapshot, True
        finally:
            self._lock.release()

    def _write_pins_locked(
        self,
        pins: dict[tuple[str, str, str], MarketIssuer],
        generation: int | None,
        epoch: str | None,
        file_stamp: FileStamp | None,
        timeout: float | None,
    ) -> tuple[MarketIssuer, ...]:
        try:
            with (
                closing(self._connect(busy_wait=5.0 if timeout is None else timeout)) as db,
                _transaction(db, "BEGIN IMMEDIATE"),
            ):
                return self._replace_pins(db, pins, generation, epoch, file_stamp)
        except sqlite3.OperationalError as error:
            if timeout is not None and ("locked" in str(error) or "busy" in str(error)):
                raise _PinWriteTimeout("the store is write-locked") from error
            raise

    def _replace_pins(
        self,
        db: sqlite3.Connection,
        pins: dict[tuple[str, str, str], MarketIssuer],
        generation: int | None,
        epoch: str | None,
        file_stamp: FileStamp | None = None,
    ) -> tuple[MarketIssuer, ...]:
        if (row := db.execute(_PINS_GENERATION_SQL).fetchone()) is None:
            raise sqlite3.DatabaseError("The market store has no pinned signal state row.")
        stored, stored_epoch, known, was_restored = _pin_file(row)
        reset = epoch is not None and epoch != stored_epoch
        gen = stored if generation is None else generation
        if not reset and stale_same_epoch(gen, file_stamp, stored, known, bool(was_restored)):
            return _pinned_issuers(db.execute(_PINS_SQL).fetchall())
        rows = {key: json.dumps(issuer.aliases) for key, issuer in pins.items()}
        same = rows == {r[:3]: r[3] for r in db.execute(_PINS_SQL)}
        if file_stamp and same and gen == stored and not reset and _newer_stamp(file_stamp, known):
            # nothing else changed: record the fresher file, so a later stale result meets a stamp
            _put_pin_file(db, stored, stored_epoch, file_stamp, was_restored)
        if gen != stored or reset or not same:
            # The generation survives a projection with no explicit links.
            up = "UPDATE pinned_signal_state SET generation = ?, epoch = ? WHERE id = 1"
            ins = "INSERT INTO pinned_signal_identities VALUES (?, ?, ?, ?, ?, ?)"
            at = self._clock().isoformat()
            stamp = known if file_stamp is None else file_stamp
            restored = False if reset else gen < stored or (was_restored and gen == stored)
            new_epoch = stored_epoch if epoch is None else epoch
            db.execute(up, (gen, new_epoch))
            _put_pin_file(db, gen, new_epoch, stamp, restored)
            db.execute("UPDATE state SET pinned_signal_generation = ? WHERE id = 1", (gen,))
            db.execute("DELETE FROM pinned_signal_identities")
            db.executemany(ins, ((*k, a, at, gen) for k, a in rows.items()))
        return tuple(pins[key] for key in sorted(pins))

    def _write_catalog(self, table: str, rows: list[tuple[object, ...]]) -> None:
        """Replace one admin table whole and raise `catalog_version`, in one transaction."""
        delete, insert = _CATALOG_STATEMENTS[table]
        # P-12: an explicit admin write may create the store; reads, polls and status never do.
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            db.execute(delete)
            db.executemany(insert, rows)
            _raise_catalog_version(db)

    def clear_binding(self, issuer: object) -> None:
        """Forget one issuer's stored binding (its `identifiers` rows and name inputs) and raise
        `catalog_version`, in one transaction, so a match computed before the clear is overtaken
        (P-4) and the next page matches the issuer again from its current names. An issuer with
        nothing stored only raises the version. The key is matched exactly (`_stored_key`); a
        refused key, or a store with no state row, changes nothing."""
        key = _stored_key(issuer)
        # P-12: an explicit admin write may create the store; reads, polls and status never do.
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            db.execute("DELETE FROM identifiers WHERE issuer = ?", (key,))
            db.execute("DELETE FROM name_inputs WHERE issuer = ?", (key,))
            _raise_catalog_version(db)

    def set_mapping(self, rows: object) -> None:
        """Replace the tab -> BICS table. A refused table leaves the stored one as it was."""
        self._write_catalog("mapping", _mapping_rows(rows))

    def set_aliases(self, rows: object) -> None:
        """Replace the alias list. A refused list leaves the stored one as it was."""
        self._write_catalog("aliases", _alias_rows(rows))

    def set_openfigi(self, enabled: object) -> None:
        """The OpenFIGI switch. Turning it off stops a running check before its next request."""
        if type(enabled) is not bool:
            raise MarketFileError("The OpenFIGI switch must be true or false.")
        with self._lock:
            # P-12: an explicit admin write may create the store; reads, polls and status never do.
            with closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
                db.execute("UPDATE state SET openfigi = ? WHERE id = 1", (int(enabled),))
            if not enabled and self._check_stop is not None:
                self._check_stop.set()

    def _write_identifiers(self, matched: _Matched) -> bool:
        """Rewrite `identifiers` (and the name inputs they were made from) from the match, if
        what it was made from is unchanged (P-4). True when written or already equal; False when
        the store changed meanwhile."""
        stored, match = matched.stored, matched.match
        if stored is None or match is None:
            return True
        rows = _identifier_rows(match) | matched.kept
        held_rows = _held_identifiers(stored.identifiers)
        held_inputs = _held_inputs(stored.inputs)
        if rows == held_rows and dict(matched.inputs) == held_inputs:
            return True
        now = self._clock().isoformat()
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            with _decoding("The market store"):
                unchanged = (
                    _versions(_state(db)) == _versions(stored.state)
                    and _held_identifiers(_all(db, "SELECT * FROM identifiers")) == held_rows
                    and _held_inputs(_all(db, "SELECT * FROM name_inputs")) == held_inputs
                )
            if not unchanged:
                return False
            db.execute("DELETE FROM identifiers")
            db.execute("DELETE FROM name_inputs")
            db.executemany(
                "INSERT INTO identifiers VALUES (?, ?, ?, ?, ?, ?)",
                [(*row, now) for row in sorted(rows, key=lambda row: (row[0], row[1], row[2]))],
            )
            db.executemany(
                "INSERT INTO name_inputs VALUES (?, ?)",
                [(key, json.dumps(list(found))) for key, found in matched.inputs.items()],
            )
        return True

    def _matched(
        self, issuers: Sequence[MarketIssuer], *, history: bool, rematch: bool = True
    ) -> _Matched:
        """Match with no lock held and, when issuers are given, rewrite `identifiers` from the
        match if nothing changed meanwhile: a few tries, then log and leave them as they were.

        FIGI-first (O-14) uses the stored identifiers, except those of an issuer whose names or
        alias targets changed since they were written: an edit that changes how an issuer is
        named undoes the binding the old names made (fix round 1, item 2).

        The kept rows are also what keeps an issuer's claim alive: a FIGI stored for an issuer and
        written in the book stays its claim in `match_issuers` whether or not the issuer matched
        this pass, so an issuer left unmatched still holds its FIGIs against another issuer's
        name match."""
        matched = _Matched(None, Snapshot(None, False), None)
        for _ in range(_MATCH_TRIES):
            stored = self._stored(history=history, matching=True)
            if stored is None:
                empty = Snapshot(None, False)
                return _Matched(None, empty, _match_of(empty, issuers, ()))
            snapshot = self._snapshot_of(stored)
            inputs = _inputs_of(issuers, snapshot.aliases)
            held = _held_inputs(stored.inputs)
            changed = _changed_inputs(inputs, held)
            kept = [row for row in stored.identifiers if row["issuer"] not in changed]
            match = _match_of(snapshot, issuers, kept)
            shared = {
                key
                for key, found in match.issuers.items()
                if found.matched_by is None and found.reason == TWO_RV_ISSUERS
            }
            held_rows = _held_identifiers([r for r in kept if r["issuer"] in shared])
            matched = _Matched(stored, snapshot, match, inputs, frozenset(held_rows))
            if not issuers or not rematch:
                return matched
            if self._write_identifiers(matched):
                return replace(matched, written=True)
        _LOGGER.warning("The RV identifiers were not rewritten: the store kept changing.")
        return matched

    def admin_status(
        self, issuers: Sequence[MarketIssuer] = (), *, rematch: bool = True
    ) -> dict[str, object]:
        """The admin page's status. Given issuers, it also rewrites `identifiers` from the match,
        unless `rematch` is false (the reply to a cleared binding: it shows what is stored)."""
        matched = self._matched(issuers, history=True, rematch=rematch)
        worker = self._worker
        reader = "not started" if worker is None else "running" if worker.is_alive() else "stopped"
        status = _rv_admin_status(matched.stored, matched.snapshot, reader, self._reading_since)
        with self._lock:
            running, died = self._check_running, self._check_died
        if matched.stored is not None:  # a check another desk on this store has marked running
            running = running or _check_active(matched.stored.state, self._clock())
        status.update(_computed_sections(matched, issuers, running, died))
        status["bindings"] = _bindings(matched, issuers)
        if self._compaction_owed():
            status["compactionPending"] = True
            status["compactionNote"] = self._compaction_note(status)
        else:
            self._reset_compact_counts()
        return status

    def _compaction_note(self, status: dict[str, Any]) -> str:
        """The admin note for an owed compaction; after `_COMPACT_ALERT_AFTER` consecutive failures
        it names them and the last error (and `status` gets `compactionFailed`)."""
        with self._lock:
            failures, error = self._compact_failures, self._compact_last_error
            busy = self._compact_busy
        if failures < _COMPACT_ALERT_AFTER and busy >= _COMPACT_ALERT_AFTER:
            status["compactionFailed"] = True
            return (
                f"The market store file could not be compacted after {busy} attempts because"
                " the file stayed in use. The desk keeps retrying every 15 minutes; if this"
                " persists, restart the desk when it is idle."
            )
        if failures < _COMPACT_ALERT_AFTER:
            return (
                "The market store file is waiting to be compacted."
                " The desk retries automatically every 15 minutes; no action is needed."
            )
        status["compactionFailed"] = True
        status["compactionFailures"] = failures
        return (
            f"The market store file could not be compacted after {failures} attempts ({error})."
            " Check that the disk has free space and the store file is writable;"
            " the desk keeps retrying every 15 minutes."
        )

    def _begin_check(self, matched: _Matched) -> threading.Event:
        """Mark a check running (in the store, so for every desk on it) if the desk is open, the
        switch is on, a book is stored and no check is running."""
        stored = matched.stored
        if stored is None or not stored.state["openfigi"]:
            raise MarketFileError("Turn the OpenFIGI check on first.")
        if stored.state["book_read_at"] is None:
            raise MarketFileError("Read an RV book before running the check.")
        with self._lock:
            if self._stopped.is_set():
                raise MarketFileError("The market desk is closed.")
            if self._check_running:
                raise CheckRunning("A check is already running.")
            now = self._clock()
            with closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
                with _decoding("The market store"):
                    state = _state(db)
                    active = _check_active(state, now)
                if not state["openfigi"]:
                    raise MarketFileError("Turn the OpenFIGI check on first.")
                if active:
                    raise CheckRunning("A check is already running.")
                if state["check_started"] is not None:
                    # Lock recovery (ruling L2): the earlier check was not seen for the expiry.
                    _LOGGER.warning("A check mark expired unseen; a new check takes it over.")
                db.execute(
                    "UPDATE state SET check_started = ?, check_seen = ? WHERE id = 1",
                    (now.isoformat(), now.isoformat()),
                )
            self._check_running, self._check_died = True, False
            self._check_marker = now.isoformat()
            self._check_stop = threading.Event()
            return self._check_stop

    def _end_check(self) -> None:
        """Clear this desk's running mark. A mark that cannot be cleared is logged and left: it
        expires after `_CHECK_EXPIRY` (a documented, logged fail-open)."""
        with self._lock:
            self._check_running = False
            try:
                with closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
                    db.execute(
                        "UPDATE state SET check_started = NULL, check_seen = NULL"
                        " WHERE check_started = ?",
                        (self._check_marker,),
                    )
            except (OSError, sqlite3.Error) as error:
                _LOGGER.warning(
                    "The check's running mark was not cleared (%s); it expires.",
                    type(error).__name__,
                )

    def _switch_on(self, marker: str) -> bool:
        """The stored switch, read fresh (another desk may have turned it off), and false once
        this check's mark is gone (taken over after `_CHECK_EXPIRY`, or cleared). The same
        transaction stamps the mark as seen: its heartbeat."""
        with (
            self._lock,
            closing(self._connect()) as db,
            _transaction(db, "BEGIN IMMEDIATE"),
            _decoding("The store"),
        ):
            seen = db.execute(
                "UPDATE state SET check_seen = ? WHERE check_started = ?",
                (self._clock().isoformat(), marker),
            )
            return seen.rowcount == 1 and bool(_state(db)["openfigi"])

    def _figi_entries(self, matched: _Matched) -> list[FigiEntry]:
        book = matched.snapshot.book
        held = _figi_rows(() if book is None else book.issuer_rows())
        owners = _owners(matched.match)
        return [
            FigiEntry(
                item.figi, item.borrower, owners.get((item.row.tab, item.row.line), item.borrower)
            )
            for item in held
            if item.borrower is not None
        ]

    def start_check(self, issuers: Sequence[MarketIssuer]) -> None:
        """Start the OpenFIGI check on its own thread; it returns at once. Refused (a
        MarketFileError) when the switch is off, no book is stored or the desk is closed, and
        `CheckRunning` when a check is running (on any desk on this store). The key is read by
        `run_check` from the environment, never held here."""
        stored = self._stored(history=False)
        if stored is None or not stored.state["openfigi"]:
            raise MarketFileError("Turn the OpenFIGI check on first.")
        if self._check_running:
            raise CheckRunning("A check is already running.")
        matched = self._matched(issuers, history=False)
        entries = self._figi_entries(matched)  # built before the check is marked running
        previous = dict(matched.snapshot.checks)
        stop = self._begin_check(matched)
        marker = self._check_marker or ""  # set by `_begin_check`; "" matches no mark
        try:
            thread = threading.Thread(
                target=self._run_check,
                args=(entries, previous, matched.snapshot.read_at, stop, marker),
                daemon=True,
                name="openfigi-check",
            )
            thread.start()
        except BaseException:
            self._end_check()
            raise
        self._check_thread = thread

    def _run_check(
        self,
        entries: list[FigiEntry],
        previous: Mapping[str, FigiResult],
        book_read_at: str | None,
        stop: threading.Event,
        marker: str,
    ) -> None:
        """The check thread: no lock while it runs; one transaction to store the result."""

        def pause(seconds: float) -> None:
            stop.wait(seconds)

        try:
            options = CheckOptions(
                sleep=pause, stop=lambda: stop.is_set() or not self._switch_on(marker)
            )
            result = openfigi_check.run_check(
                entries, enabled=True, previous=previous, options=options
            )
            self._store_check(result, book_read_at, marker)
        except BaseException:
            # Not swallowed: logged with its traceback, shown as "check did not finish", re-raised.
            _LOGGER.exception("The OpenFIGI check did not finish.")
            with self._lock:
                self._check_died = True
            raise
        finally:
            self._end_check()

    def _store_check(self, result: CheckResult, book_read_at: str | None, marker: str) -> None:
        """Replace `figi_checks` and `check_runs` in one transaction (I8: nothing else), only
        while this check still holds its mark: a check whose mark was taken over or cleared
        stores nothing and says so."""
        rows = [(figi, figi_result_json(found)) for figi, found in result.results.items()]
        with self._lock, closing(self._connect()) as db, _transaction(db, "BEGIN IMMEDIATE"):
            with _decoding("The market store"):
                held = _state(db)["check_started"] == marker
            if not held:
                _LOGGER.warning("The check lost its running mark; its result is not stored.")
                return
            db.execute("DELETE FROM figi_checks")
            db.executemany("INSERT INTO figi_checks VALUES (?, ?)", rows)
            db.execute(
                "INSERT OR REPLACE INTO check_runs VALUES (1, ?, ?, ?)",
                (self._clock().isoformat(), book_read_at, json.dumps(list(result.failures))),
            )

    def _begin_read(self) -> _Started | None:
        """Step 1: the settings and time of a read that is due, marked in flight. The attempt's
        sequence number is taken here under BEGIN IMMEDIATE, so attempts are ordered by when they
        started, whatever each desk's clock says (L1)."""
        with self._lock:
            if self._reading_since is not None or not self._store.exists():
                return None
            with (
                closing(self._connect()) as db,
                _transaction(db, "BEGIN IMMEDIATE"),
                _decoding("The market store"),
            ):
                started = self._due_read(db)
                if started is not None:
                    db.execute("UPDATE state SET attempt_seq = ? WHERE id = 1", (started.seq,))
            if started is not None:
                self._reading_since = started.at
            return started

    def _due_read(self, db: sqlite3.Connection) -> _Started | None:
        options = _read_options(db)
        state = _state(db)
        now = self._clock()
        attempts = db.execute(
            "SELECT read_at FROM reads WHERE path = ? ORDER BY seq DESC, id DESC",
            (options.path,),
        )
        latest = next(
            (row["read_at"] for row in attempts if datetime.fromisoformat(row["read_at"]) <= now),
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
        return _Started(options.path, state["revision"], now, _whole(state["attempt_seq"]) + 1)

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
        started: _Started,
        outcome: RvBookRead | str,
        prepared: tuple[object, list[tuple[object, ...]], RvBookRead] | None,
    ) -> bool:
        """Step 3: one transaction, only for the settings the read started with (I2). False when
        the stored book changed since `prepared` was made (the caller prepares again)."""
        path, revision = started.path, started.revision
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
                    and _whole(state["book_seq"]) > started.seq
                )
            if prepared is None:
                self._insert_read(db, started, None, str(outcome))
            else:
                self._insert_read(db, started, len(cast("RvBookRead", outcome).rows()), None)
                if newer:
                    _LOGGER.info("An RV book read was older than the stored book; not stored.")
                else:
                    self._replace_book(db, started, prepared[1], prepared[2])
            db.execute("UPDATE state SET read_requested = 0 WHERE id = 1")
        return True

    @staticmethod
    def _replace_book(
        db: sqlite3.Connection,
        started: _Started,
        values: list[tuple[object, ...]],
        book: RvBookRead,
    ) -> None:
        db.execute("DELETE FROM tabs")
        db.executemany("INSERT INTO tabs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", values)
        day = book.workbook_as_of_date.isoformat() if book.workbook_as_of_date else None
        stamp = (started.path, started.at.isoformat(), started.seq)
        db.execute(
            "UPDATE state SET book_path = ?, book_read_at = ?, book_version = book_version + 1,"
            " book_seq = ?, schema_version = ?, workbook_as_of_date = ?, date_source = ?,"
            " book_notices_json = ? WHERE id = 1",
            (*stamp, book.schema_version, day, book.date_source, json.dumps(book.notices)),
        )
        row = db.execute("SELECT retain_history FROM rv_history_meta WHERE id = 1").fetchone()
        if market_history.require_meta(row)[0]:
            market_history.record_snapshot(db, book)

    @staticmethod
    def _insert_read(
        db: sqlite3.Connection, started: _Started, count: int | None, error: str | None
    ) -> None:
        db.execute(
            "INSERT INTO reads (read_at, path, row_count, error, seq) VALUES (?, ?, ?, ?, ?)",
            (started.at.isoformat(), started.path, count, error, started.seq),
        )

    def _store_outcome(self, started: _Started, outcome: RvBookRead | str) -> None:
        """Merge with the last good rows and encode with no lock held, then commit."""
        if isinstance(outcome, str):
            self._commit_read(started, outcome, None)
            return
        for _ in range(_COMMIT_TRIES):
            key, previous = self._previous(started.path)
            merged = merge_last_good(previous, outcome)
            values = [_tab_values(place, tab) for place, tab in enumerate(merged.tabs)]
            if self._commit_read(started, outcome, (key, values, merged)):
                return
        _LOGGER.warning("An RV book read was not stored: the stored book kept changing.")

    def refresh_due(self) -> None:
        started = self._begin_read()
        if started is None:
            return
        try:
            self._store_outcome(started, self._read_book(started.path, started.at))
            self._failed = None
        except Exception as error:
            # Not swallowed: logged with the class, remembered so the next read waits one
            # interval, and raised to the worker loop.
            _LOGGER.warning("RV book commit failed: %s.", type(error).__name__, exc_info=True)
            self._failed = (started.revision, started.at)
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
            try:
                self._compact_if_owed()
            except (OSError, sqlite3.Error) as error:
                _LOGGER.warning(
                    "Market reader could not compact the store: %s.",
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
        with self._lock:
            stop, checking = self._check_stop, self._check_thread
        with self._pin_lock:
            pin_thread, waiters = self._pin_thread, self._pin_inflight
        if waiters is not None:
            waiters.set()  # wake readers waiting on the pin worker
        if stop is not None:
            stop.set()
        for thread in (self._worker, checking):
            if thread is not None:
                thread.join(timeout=1)
        if pin_thread is not None:
            pin_thread.join(timeout=0.1)


RvDesk = Desk  # the answer keys import the desk under this name; one class, two names
