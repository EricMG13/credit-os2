"""Read-only evaluation of the K12 store and restore integrity contract."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping
from collections.abc import Set as AbstractSet
from contextlib import ExitStack, closing, suppress
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, TypedDict, Unpack

from deploy_vii.platform_io import flags, regular_open

from . import _check_database_paths, _check_entry, _checked_local_folder
from . import host_private as host
from .external_authority import Authority, is_reconciliation_complete, issuer_grant_key
from .protocols import StoreError
from .shared_catalog import SHARED_CATALOG_FILE, SHARED_CATALOG_SCHEMA_VERSION

_Status = Literal["healthy", "degraded", "unhealthy"]
_HOST = host.HOST_PRIVATE_FILE
_CATALOG = SHARED_CATALOG_FILE
_LIBRARY, _MARKET = "library.db", "_engine/market.sqlite"
_Check = Callable[[sqlite3.Connection], bool]
_OpenStores = dict[str, sqlite3.Connection]
type _FileStamp = tuple[int, int, int, int]
type _PublicPassages = Mapping[str, tuple[str, str, str]]


@dataclass(frozen=True)
class HealthFinding:
    store: str
    code: str
    severity: Literal["degraded", "unhealthy"]
    detail: str = ""
    reads_closed: bool = False
    revision_id: str | None = None
    count: int | None = None


@dataclass(frozen=True)
class HealthReport:
    status: _Status
    reads_closed_stores: frozenset[str]
    findings: tuple[HealthFinding, ...]


@dataclass(frozen=True)
class GrantCheckResult:
    access_closed: bool
    revision_id: str
    detail: str = ""


# Pinned to 2d7899aac. The parity test initializes the same schemas through the store openers.
_ACCOUNTS_META = ("4", "b8435766e4aae816f700471a008a9dc30aab672dda7aa04effbfb654f41b56a1")
_SIGNAL_META = ("15", "5aaa8e34ebc82949a73c527ac381d5ab5925f8dcc236e1a9211f5ca9852b8408")
_IQ_META = ("2", "53c417d0328fee30cb62cdf3e1a9891659828b2e696845eeec8d5476b8d7be78")
_IQ_FAMILIES_DIGEST = "ef2dc2afdc62242b05e6bd124e7706dcf0f20869fa4bf3f65bf98572ab7e6eb7"
_IQ_CONNECTOR_DIGEST = "22c493fb2f9041b210bcd7d69f769e3785ecc94720fa758c6805e82254022310"
_MARKET_DEFINITION_DIGEST = "b00fb9cfbb58b4c52ce034d02a6e3420c7388edacc7c64c7099b5a27bbefbc5c"
_SQL_TOKEN = re.compile(r"""'(?:''|[^'])*'|"[A-Za-z_]\w*"|\w+|[^\s]""")
_META_SQL = "SELECT key, value FROM meta"
_SCHEMA_DIGESTS = {
    "accounts.db": "f814951a0036f914ae37bab675320e67001ea257cdffb6277103f5deaba7f696",
    "watchlists.db": "05126dbafb7c51e7330e6ed55f2d5a0eb1abf85cccc91816dc7845f3a547f46b",
    "screens.db": "e9f67eb5c67b7f7548540ed3a726957f81f39e8487ed9e7fcc47911e116b6129",
    "iq.db": "c0addc78b25f195f0d21cd06e5b7202fc32dd6ce627fbba8be990e69cd746415",
    _HOST: "c137be436e8732a59956250fd229bac0a5d24898f6627256588b2227b6d38ffd",
    _LIBRARY: "9a3609c4e6fa151e182a0e98fba2aa306a7dd0ebdd1dfffc53639945df73a7af",
    _MARKET: "5fd755eda7e3b642d9fe1e520664b5cea069daca197f1c1878c767e9515171d8",
    "signal.db": "eb9cdac5ffd144db13ff614eec54980bacc66fa6d03a048f12c2b39c49c9914c",
    _CATALOG: "be49c0f93babda653ea9e060b68b14b5e1cbd3d2e09bbb08011d3e1b07bf42b3",
}
_LIBRARY_META = {"made_by": "credit-os-library/1", "schema_version": "1"}
# The initializer applies these independent ALTERs in set iteration order.
_COVERAGE_ADDITION = re.compile(
    r", (?:origin_state TEXT CHECK\(origin_state IN \('neutral', 'derived'\)\)"
    r"|(?:origin_cause|revision_id|pending_marker|create_result) TEXT|restore_generation INTEGER)"
)
_MARKERS = (
    (
        "watchlists.db",
        "watchlists",
        "SELECT COUNT(*) FROM watchlists WHERE pending_marker IS NOT NULL",
    ),
    ("screens.db", "screens", "SELECT COUNT(*) FROM screens WHERE pending_marker IS NOT NULL"),
    (
        "iq.db",
        "pub_operations",
        "SELECT COUNT(*) FROM pub_operations WHERE status = 'committed_iq'",
    ),
    (
        "iq.db",
        "monitoring_publish_ops",
        "SELECT COUNT(*) FROM monitoring_publish_ops WHERE handover_completed = 0",
    ),
    (
        "iq.db",
        "scenario_transfers",
        "SELECT COUNT(*) FROM scenario_transfers WHERE status = 'checkpoint_only'",
    ),
    (
        _HOST,
        "app_screen_refs",
        "SELECT COUNT(*) FROM app_screen_refs WHERE projection_state IN ('pending', 'invalidated')",
    ),
)


def _schema_digest(db: sqlite3.Connection, *, market: bool = False) -> str:
    rows = []
    columns = "SELECT * FROM pragma_table_xinfo(?) ORDER BY cid"
    schema = """SELECT type,name,tbl_name,sql FROM sqlite_schema
                WHERE tbl_name NOT GLOB 'sqlite_*' ORDER BY type,name"""
    for kind, name, table, sql in db.execute(schema):
        if market:
            sql = [row[1:] for row in db.execute(columns, (name,))] if kind == "table" else None
        elif kind == "table" and name in {"watchlists", "screens"}:
            sql = _COVERAGE_ADDITION.sub("", sql) + "".join(sorted(_COVERAGE_ADDITION.findall(sql)))
        rows.append((kind, name, table, sql))
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def _schema_matches(db: sqlite3.Connection, store: str) -> bool:
    digest = _schema_digest(db, market=store == _MARKET)
    if store == _MARKET:
        return digest == _SCHEMA_DIGESTS[store] and _market_definitions_match(db)
    return digest == _SCHEMA_DIGESTS[store] or (store == "iq.db" and digest == _IQ_CONNECTOR_DIGEST)


def _ddl_tokens(sql: str) -> list[str]:
    # ADD COLUMN can quote column identifiers and change whitespace compared with CREATE TABLE.
    return [
        token if token.startswith("'") else token.strip('"').casefold()
        for token in _SQL_TOKEN.findall(sql)
    ]


def _market_indexes(db: sqlite3.Connection, name: str) -> list[tuple[object, ...]]:
    sql = 'SELECT name, "unique", origin, partial FROM pragma_index_list(?)'
    indexes = [
        (unique, origin, partial, _market_index_columns(db, index))
        for index, unique, origin, partial in db.execute(sql, (name,))
    ]
    return sorted(indexes, key=repr)


def _market_index_columns(db: sqlite3.Connection, index: str) -> list[str | None]:
    sql = "SELECT name FROM pragma_index_info(?) ORDER BY seqno"
    return [name for (name,) in db.execute(sql, (index,))]


def _market_definitions_match(db: sqlite3.Connection) -> bool:
    sql = "SELECT type,name,sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY type,name"
    definitions = [
        (name, _ddl_tokens(ddl), _market_indexes(db, name) if kind == "table" else [])
        for kind, name, ddl in db.execute(sql)
        if not name.startswith("sqlite_")
    ]
    return hashlib.sha256(json.dumps(definitions).encode()).hexdigest() == _MARKET_DEFINITION_DIGEST


def _meta_matches(db: sqlite3.Connection, version: tuple[str, str], *, iq: bool = False) -> bool:
    meta: dict[str, str] = dict(db.execute(_META_SQL))
    base_matches = (meta.get("schema_version"), meta.get("schema_hash")) == version
    if not base_matches or not iq:
        return base_matches
    if not all(isinstance(key, str) and isinstance(value, str) for key, value in meta.items()):
        return False
    suffixes = ("_schema_version", "_schema_sha256")
    rows = sorted((key, value) for key, value in meta.items() if key.endswith(suffixes))
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest() == _IQ_FAMILIES_DIGEST


def _version_matches(db: sqlite3.Connection, version: int) -> bool:
    current = db.execute("PRAGMA user_version").fetchone()
    query = "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    return bool(current == (version,) and db.execute(query).fetchone() == (str(version),))


STORE_SCHEMA_CHECKS: Mapping[str, tuple[str | None, _Check | None]] = {
    "accounts.db": ("wal", lambda db: _meta_matches(db, _ACCOUNTS_META)),
    "watchlists.db": ("wal", None),
    "screens.db": (None, None),
    "iq.db": ("delete", lambda db: _meta_matches(db, _IQ_META, iq=True)),
    _HOST: ("wal", lambda db: _version_matches(db, host.HOST_PRIVATE_SCHEMA_VERSION)),
    _LIBRARY: ("wal", lambda db: _LIBRARY_META.items() <= dict(db.execute(_META_SQL)).items()),
    _MARKET: (None, lambda db: bool(db.execute("PRAGMA user_version").fetchone() == (2,))),
    "signal.db": ("wal", lambda db: _meta_matches(db, _SIGNAL_META)),
    _CATALOG: ("wal", lambda db: _version_matches(db, SHARED_CATALOG_SCHEMA_VERSION)),
}


def _reconciled(db: sqlite3.Connection | None, authority: Authority | None) -> HealthFinding | None:
    unavailable = _closed(_HOST, "authority_unreconciled", "Restore authority unknown.")
    if db is None:
        return unavailable
    sql = "SELECT generation, authority_revision FROM main.host_restore_state WHERE singleton=1"
    try:
        pins = db.execute(sql).fetchone()
    except sqlite3.Error:
        return unavailable
    if pins is None:
        return unavailable
    gen, rev = pins
    if type(gen) is not int or gen < 0 or not isinstance(rev, str) or not rev.strip():
        return _closed(_HOST, "authority_pin_invalid", "Stored restore pins are invalid.")
    if not is_reconciliation_complete(authority, expected_generation=gen, expected_revision=rev):
        return unavailable
    return None


class _EditionTarget(TypedDict):
    actor_id: int
    issuer_id: str
    revision_id: str
    mnpi_label: Literal["public", "private"]


def _strip_id_prefix(issuer: str) -> str:
    return issuer[3:] if issuer[:3].casefold() == "id:" else issuer


def _grant_revoked(value: str, revoked: AbstractSet[str]) -> bool:
    keys = (issuer_grant_key(value), value, _strip_id_prefix(value))
    return any(key in revoked for key in keys)


def _edition_issuer_key(actor: int, issuer: str) -> str:
    if type(actor) is not int or actor <= 0:
        return ""
    if not isinstance(issuer, str) or issuer != issuer.strip():
        return ""
    return issuer_grant_key(issuer)


def _private_edition_allowed(
    db: sqlite3.Connection, actor: int, key: str, revoked: AbstractSet[str]
) -> bool:
    sql = """SELECT issuer_id FROM main.deal_entitlements WHERE user_id = ?
             AND clearance IN ('private_read', 'private_write', 'owner')"""
    return any(
        isinstance(value, str)
        and issuer_grant_key(value) == key
        and not _grant_revoked(value, revoked)
        for (value,) in db.execute(sql, (actor,))
    )


def check_edition_grant(
    host_db: sqlite3.Connection, authority: Authority | None, **target: Unpack[_EditionTarget]
) -> GrantCheckResult:
    """Bind access to the live restore pins and entitlement in one SQLite snapshot."""
    closed = GrantCheckResult(True, target["revision_id"], "Unavailable")
    try:
        with ExitStack() as snapshot:
            if not host_db.in_transaction:
                host_db.execute("BEGIN")
                snapshot.callback(host_db.execute, "ROLLBACK")
            if authority is None or _reconciled(host_db, authority) is not None:
                return closed
            actor, issuer = target["actor_id"], target["issuer_id"]
            if not (key := _edition_issuer_key(actor, issuer)):
                return closed
            revoked = authority.revoked_issuers(actor)
            if actor in authority.disabled_accounts or _grant_revoked(issuer, revoked):
                return closed
            label = target["mnpi_label"]
            allowed = label == "public"
            if label == "private":
                allowed = _private_edition_allowed(host_db, actor, key, revoked)
            return GrantCheckResult(False, closed.revision_id) if allowed else closed
    except (sqlite3.Error, OverflowError):
        return closed
    return closed


def _html_error(path: Path, digest: str, size: int) -> str | None:
    try:
        path = _checked_local_folder(path.parent) / path.name
        _check_entry(path)
        with os.fdopen(regular_open(path, os.O_RDONLY | flags("O_NONBLOCK")), "rb") as stream:
            info = os.fstat(stream.fileno())
            if info.st_nlink != 1 or not os.path.samestat(info, path.lstat()):
                return "Edition must be a regular file without links."
            if info.st_size != size:
                return "Edition size does not match."
            matches = hashlib.file_digest(stream, "sha256").hexdigest() == digest
            return None if matches else "Edition digest does not match."
    except FileNotFoundError:
        return "Edition file is missing."
    except (OSError, StoreError, ValueError):
        return "Edition could not be read safely as a regular file."


def _edition_findings(
    host: sqlite3.Connection | None, root: Path, expected: Mapping[str, tuple[str, int]]
) -> Iterator[HealthFinding]:
    for name, (digest, size) in expected.items():
        valid = re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.html", name) and ".." not in name
        reason = _html_error(root / name, digest, size) if valid else "Edition filename is invalid."
        if reason is None:
            continue
        sql = "SELECT id FROM deliv_revisions WHERE html_sha256=? ORDER BY id"
        try:
            ids = [row[0] for row in host.execute(sql, (digest,))] if host else []
        except sqlite3.Error:
            ids, reason = [], reason + " Edition revision lookup failed."
        code = "edition_integrity_failed"
        for rid in ids or [None]:
            yield HealthFinding(_HOST, code, "unhealthy", reason, revision_id=rid)


def _library_public_runs(db: sqlite3.Connection) -> dict[str, tuple[str, str]] | None:
    try:
        meta: dict[str, str] = dict(db.execute(_META_SQL))
        marker = meta.get("case_kind_checked_by")
        checked = bool(marker) and marker == meta.get("publisher_code_digest")
        eligible = """SELECT folder, manifest_sha256, COALESCE(NULLIF(issuer_id, ''), issuer_key)
                      FROM runs WHERE publication_verified = 1
                      AND (case_kind = 'public' OR (? AND case_kind IS NULL))"""
        runs: dict[str, tuple[str, str]] = {}
        for folder, digest, issuer in db.execute(eligible, (checked,)):
            if not all(isinstance(pin, str) and pin for pin in (folder, digest, issuer)):
                return None
            runs[folder] = (digest, issuer)
        return runs
    except sqlite3.Error:
        return None


class EvaluateOptions(TypedDict, total=False):
    editions_dir: Path | None
    expected_editions: Mapping[str, tuple[str, int]] | None
    check_fts: bool
    expected_public_runs: Mapping[str, str] | None
    expected_passage_ids: frozenset[str] | None
    expected_public_passages: _PublicPassages | None  # Passage ID -> (run folder, digest, issuer).
    expected_signal_items: Mapping[str, tuple[str, int, int]] | None
    library_is_public_authority: bool
    isolated_snapshot: bool
    allow_live_iq_wal: bool


def _public_search_matches(
    db: sqlite3.Connection,
    library_runs: Mapping[str, tuple[str, str]] | None,
    options: EvaluateOptions,
) -> bool:
    sql = "SELECT passage_id, run_folder, run_digest, issuer_id FROM fts_public_passages"
    passages: dict[str, tuple[str, str, str]] = {}
    for passage, folder, digest, issuer in db.execute(sql):
        if not all(isinstance(pin, str) and pin for pin in (passage, folder, digest, issuer)):
            return False
        if passage in passages:
            return False
        passages[passage] = (folder, digest, issuer)
    expected = options.get("expected_public_passages")
    runs = options.get("expected_public_runs")
    ids = options.get("expected_passage_ids")
    return (
        (expected is None or passages == expected)
        and (ids is None or passages.keys() == ids)
        and (runs is None or {(f, d) for f, d, _ in passages.values()} == set(runs.items()))
        and (
            library_runs is None
            or set(passages.values()) == {(f, *pins) for f, pins in library_runs.items()}
        )
    )


def _signal_search_matches(
    db: sqlite3.Connection, expected: Mapping[str, tuple[str, int, int]] | None
) -> bool:
    sql = "SELECT item_id, source_id, ai_epoch, excerpt_epoch FROM fts_signal"
    items: dict[str, tuple[str, int, int]] = {}
    for item, source, ai, excerpt in db.execute(sql):
        if not isinstance(item, str) or not item or item in items:
            return False
        items[item] = (source, ai, excerpt)
    return expected is None or items == expected


def _search_findings(
    db: sqlite3.Connection, library: sqlite3.Connection | None, options: EvaluateOptions
) -> Iterator[HealthFinding]:
    library_runs = _library_public_runs(library) if library is not None else None
    expected_passages = options.get("expected_public_passages")
    expected_runs = options.get("expected_public_runs")
    has_public_authority = any(
        value is not None for value in (expected_runs, expected_passages, library_runs)
    )
    missing_passage_authority = expected_passages is None and (
        (library_runs is not None and len(library_runs) > 1)
        or (expected_runs is not None and len(expected_runs) > 1)
    )
    signal = options.get("expected_signal_items")
    probes: tuple[tuple[str, bool, Callable[[], bool]], ...] = (
        ("public", has_public_authority, lambda: _public_search_matches(db, library_runs, options)),
        ("signal", signal is not None, lambda: _signal_search_matches(db, signal)),
    )
    for index, available, matches in probes:
        if not available:
            code = f"fts_{index}_authority_unavailable"
            yield HealthFinding(_CATALOG, code, "degraded", "Authority unavailable.")
        try:
            if matches():
                if index == "public" and missing_passage_authority:
                    yield HealthFinding(
                        _CATALOG,
                        "fts_public_authority_unavailable",
                        "degraded",
                        "Authoritative passage-to-run mapping unavailable.",
                    )
                continue
            detail = "Index membership or revisions are stale. Rebuild required."
        except sqlite3.Error:
            detail = "Index could not be read."
        yield _closed(_CATALOG, f"fts_{index}_lag", detail)


def _marker_findings(stores: Mapping[str, sqlite3.Connection]) -> Iterator[HealthFinding]:
    exists = "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?"
    for store, table, sql in _MARKERS:
        if (db := stores.get(store)) is None:
            continue
        try:
            if db.execute(exists, (table,)).fetchone() is None:
                yield HealthFinding(store, "pending_marker_table_missing", "degraded", table)
            elif count := db.execute(sql).fetchone()[0]:
                yield HealthFinding(store, f"pending_{table}", "degraded", count=count)
        except sqlite3.Error:
            yield HealthFinding(store, "pending_marker_check_failed", "degraded", table)


def _pragma_passes(db: sqlite3.Connection, pragma: str, expected: list[tuple[str, ...]]) -> bool:
    with suppress(sqlite3.Error):
        return db.execute(pragma).fetchmany(2) == expected
    return False


def _closed(store: str, code: str, detail: str) -> HealthFinding:
    return HealthFinding(store, code, "unhealthy", detail, True)


_HOT_JOURNAL = ("hot_journal_present", "Hot rollback journal requires recovery.")
_INTEGRITY_FAILED = ("integrity_check_failed", "Store failed SQLite integrity checks.")
_SNAPSHOT_CHANGED = ("snapshot_inconsistent", "Store or SQLite sidecars changed during open.")
_SQLITE_WAL_HEADER_BYTES = 32
_READ_ERRORS = {
    sqlite3.SQLITE_READONLY_ROLLBACK: _HOT_JOURNAL,
    sqlite3.SQLITE_BUSY: ("store_busy", "Store is locked by an active writer."),
}


def _read_sqlite_header(path: Path) -> bytes:
    fd = regular_open(path, os.O_RDONLY | flags("O_NONBLOCK"))
    with os.fdopen(fd, "rb", buffering=0) as stream:
        info = os.fstat(fd)
        if info.st_nlink != 1 or not os.path.samestat(info, path.lstat()):
            raise StoreError("The SQLite store path changed.")
        return stream.read(20)


def _journal_header_mode(path: Path, *, isolated: bool) -> str | None:
    if isolated or os.name != "posix":
        header = _read_sqlite_header(path)
        if header[:16] != b"SQLite format 3\x00":
            return None
        return {b"\x01\x01": "delete", b"\x02\x02": "wal"}.get(header[18:20])

    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise StoreError("The SQLite store path changed.")
    if info.st_size < 100:
        return None
    uri = path.as_uri() + "?mode=ro"
    # SQLite manages descriptor closure so existing POSIX locks stay in place.
    try:
        with closing(sqlite3.connect(uri + "&immutable=1", uri=True, timeout=0.0)) as db:
            db.execute("SELECT 1 FROM main.sqlite_schema LIMIT 1").fetchone()
    except sqlite3.Error:
        return None

    with closing(sqlite3.connect(uri + "&nolock=1", uri=True, timeout=0.0)) as db:
        try:
            return "delete" if db.execute("PRAGMA journal_mode").fetchone() == ("delete",) else None
        except sqlite3.OperationalError as error:
            if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_CANTOPEN:
                # The pager refuses WAL with locking disabled before opening any sidecars.
                return "wal"
            raise


def _file_stamp(path: Path) -> _FileStamp | None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise StoreError("The SQLite store path changed.")
    return info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size


def _snapshot_mode(
    store: str, path: Path, sidecars: tuple[_FileStamp | None, ...], *, isolated: bool
) -> str | HealthFinding:
    wal, shm, journal = sidecars
    wal_size = wal[-1] if wal is not None else 0
    if 0 < wal_size < _SQLITE_WAL_HEADER_BYTES:
        return _closed(store, "snapshot_inconsistent", "WAL header is truncated.")
    if not isolated and (wal_size or shm is not None):
        detail = "Active WAL requires an isolated quiesced snapshot."
        return _closed(store, "snapshot_inconsistent", detail)
    mode = _journal_header_mode(path, isolated=isolated)
    if mode is None:
        return _closed(store, *_INTEGRITY_FAILED)
    if mode == "wal" and journal is not None and journal[-1]:
        return _closed(store, *_HOT_JOURNAL)
    if wal is not None and mode != "wal":
        return _closed(store, "snapshot_inconsistent", "WAL sidecar does not match the store mode.")
    return mode


def _snapshot_uri(path: Path, mode: str, active_wal: bool, stack: ExitStack) -> str:
    if active_wal:
        scratch = Path(stack.enter_context(TemporaryDirectory()))
        wal = path.with_name(path.name + "-wal")
        shutil.copyfile(wal, scratch / wal.name)
        copy = scratch / path.name
        shutil.copyfile(path, copy)
        path = copy
    uri = path.as_uri() + "?mode=ro"
    if mode == "wal" and not active_wal:
        uri += "&immutable=1"
    return uri


def _open_ro(
    store: str, path: Path, stack: ExitStack, *, isolated: bool
) -> tuple[sqlite3.Connection, str] | HealthFinding:
    path = _checked_local_folder(path.parent) / path.name
    _check_database_paths(path)
    sidecars = tuple(path.with_name(path.name + s) for s in ("-wal", "-shm", "-journal"))
    inputs = (path, *sidecars)
    before = tuple(map(_file_stamp, inputs))
    if before[0] is None:
        return _closed(store, "store_missing", "Store file missing.")
    mode = _snapshot_mode(store, path, before[1:], isolated=isolated)
    if not isolated and before != tuple(map(_file_stamp, inputs)):
        return _closed(store, *_SNAPSHOT_CHANGED)
    if isinstance(mode, HealthFinding):
        return mode
    wal = before[1]
    with ExitStack() as pending:
        uri = _snapshot_uri(path, mode, wal is not None and wal[-1] > 0, pending)
        db = pending.enter_context(closing(sqlite3.connect(uri, uri=True, timeout=0.0)))
        db.execute("BEGIN")
        db.execute("SELECT 1 FROM main.sqlite_schema LIMIT 1").fetchone()
        if not isolated and before != tuple(map(_file_stamp, inputs)):
            return _closed(store, *_SNAPSHOT_CHANGED)
        stack.callback(pending.pop_all().close)
    return db, mode


def _store_findings(
    paths: Mapping[str, Path], stack: ExitStack, stores: _OpenStores, options: EvaluateOptions
) -> Iterator[HealthFinding]:
    isolated = options.get("isolated_snapshot") is True
    for store, (journal, check) in STORE_SCHEMA_CHECKS.items():
        if (path := paths.get(store)) is None:
            yield _closed(store, "store_missing", "Store path missing.")
            continue
        try:
            opened = _open_ro(store, path, stack, isolated=isolated)
            if isinstance(opened, HealthFinding):
                yield opened
                continue
            db, mode = opened
            if not _pragma_passes(db, "PRAGMA quick_check", [("ok",)]):
                yield _closed(store, "integrity_check_failed", "Quick check failed.")
                continue
            stores[store] = db
            if not _pragma_passes(db, "PRAGMA foreign_key_check", []):
                yield _closed(store, "foreign_key_violation", "Foreign key check failed.")
            if store == "iq.db" and options.get("allow_live_iq_wal", False):
                journal = None  # _open_ro has already limited mode to WAL or DELETE.
            if not (
                (journal is None or journal == mode)
                and _schema_matches(db, store)
                and (check is None or check(db))
            ):
                yield _closed(store, "schema_mismatch", "Required schema does not match.")
        except (sqlite3.Error, OSError, StoreError, TypeError, ValueError) as error:
            code = getattr(error, "sqlite_errorcode", 0)
            yield _closed(store, *_READ_ERRORS.get(code, _INTEGRITY_FAILED))


def _verify_editions(
    host: sqlite3.Connection | None, options: EvaluateOptions
) -> Iterator[HealthFinding]:
    expected = options.get("expected_editions") or {}
    if (folder := options.get("editions_dir")) is not None:
        yield from _edition_findings(host, folder, expected)
    elif expected:
        yield HealthFinding(
            _HOST, "edition_integrity_failed", "unhealthy", "Editions directory is missing."
        )


def evaluate_ops_health(
    store_paths: Mapping[str, Path],
    authority: Authority | None = None,
    **options: Unpack[EvaluateOptions],
) -> HealthReport:
    """Evaluate store health, with opt-in WAL for live IQ.

    Use isolated_snapshot only for quiesced copies of stores with active WAL sidecars.
    """
    stores: _OpenStores = {}
    with ExitStack() as stack:
        findings = list(_store_findings(store_paths, stack, stores, options))
        findings.extend(_marker_findings(stores))
        host = stores.get(_HOST)
        if (authority_finding := _reconciled(host, authority)) is not None:
            findings.append(authority_finding)
        findings.extend(_verify_editions(host, options))
        if not options.get("check_fts", True):
            for index in ("public", "signal"):
                findings.append(HealthFinding(_CATALOG, f"fts_{index}_unchecked", "degraded"))
        elif (db := stores.get(_CATALOG)) is not None:
            library_closed = any(f.store == _LIBRARY and f.reads_closed for f in findings)
            use_library = options.get("library_is_public_authority") is True and not library_closed
            library = stores.get(_LIBRARY) if use_library else None
            findings.extend(_search_findings(db, library, options))
    status: _Status = max((f.severity for f in findings), default="healthy")
    closed = frozenset(f.store for f in findings if f.reads_closed)
    return HealthReport(status, closed, tuple(findings))
