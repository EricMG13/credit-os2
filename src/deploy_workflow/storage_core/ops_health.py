"""Read-only evaluation of the K12 store and restore integrity contract."""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal, TypedDict, Unpack

from . import _check_database_paths, _checked_local_folder
from . import host_private as host
from .external_authority import Authority, is_reconciliation_complete, issuer_grant_key
from .protocols import StoreError
from .shared_catalog import SHARED_CATALOG_FILE, SHARED_CATALOG_SCHEMA_VERSION

_Status = Literal["healthy", "degraded", "unhealthy"]
_HOST = host.HOST_PRIVATE_FILE
_CATALOG = SHARED_CATALOG_FILE
_LIBRARY, _MARKET = "library.db", "_engine/market.sqlite"
_Check = Callable[[sqlite3.Connection], bool]
_IndexAuthority = Mapping[str, str | tuple[str, int, int]]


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
_SCHEMA_DIGESTS = {
    "accounts.db": "f814951a0036f914ae37bab675320e67001ea257cdffb6277103f5deaba7f696",
    "watchlists.db": "05126dbafb7c51e7330e6ed55f2d5a0eb1abf85cccc91816dc7845f3a547f46b",
    "screens.db": "e9f67eb5c67b7f7548540ed3a726957f81f39e8487ed9e7fcc47911e116b6129",
    "iq.db": "c0addc78b25f195f0d21cd06e5b7202fc32dd6ce627fbba8be990e69cd746415",
    _HOST: "c137be436e8732a59956250fd229bac0a5d24898f6627256588b2227b6d38ffd",
    _LIBRARY: "9a3609c4e6fa151e182a0e98fba2aa306a7dd0ebdd1dfffc53639945df73a7af",
    _MARKET: "2f84066336638dda4636ced4930bdbc627bf81fb92d4b9f240cb8ec79de2322b",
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
    ("watchlists.db", "watchlists", "pending_marker IS NOT NULL"),
    ("screens.db", "screens", "pending_marker IS NOT NULL"),
    ("iq.db", "pub_operations", "status = 'committed_iq'"),
    ("iq.db", "monitoring_publish_ops", "handover_completed = 0"),
    ("iq.db", "scenario_transfers", "status = 'checkpoint_only'"),
    (_HOST, "app_screen_refs", "projection_state IN ('pending', 'invalidated')"),
)


def _meta(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT key, value FROM meta"))


def _schema_digest(db: sqlite3.Connection, *, market: bool = False) -> str:
    rows = []
    # Include generated columns in the same metadata shape as table_info.
    columns = "SELECT name,type,[notnull],dflt_value,pk FROM pragma_table_xinfo(?) ORDER BY cid"
    schema = """SELECT type,name,tbl_name,sql FROM sqlite_schema
                WHERE tbl_name NOT GLOB 'sqlite_*' ORDER BY type,name"""
    for kind, name, table, sql in db.execute(schema):
        if market:
            sql = db.execute(columns, (name,)).fetchall() if kind == "table" else None
        elif kind == "table" and name in {"watchlists", "screens"}:
            sql = _COVERAGE_ADDITION.sub("", sql) + "".join(sorted(_COVERAGE_ADDITION.findall(sql)))
        rows.append((kind, name, table, sql))
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def _meta_matches(db: sqlite3.Connection, version: tuple[str, str], *, iq: bool = False) -> bool:
    meta = _meta(db)
    base_matches = (meta.get("schema_version"), meta.get("schema_hash")) == version
    if not base_matches or not iq:
        return base_matches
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
    _LIBRARY: ("wal", lambda db: _LIBRARY_META.items() <= _meta(db).items()),
    _MARKET: (None, lambda db: bool(db.execute("PRAGMA user_version").fetchone() == (2,))),
    "signal.db": ("wal", lambda db: _meta_matches(db, _SIGNAL_META)),
    _CATALOG: ("wal", lambda db: _version_matches(db, SHARED_CATALOG_SCHEMA_VERSION)),
}


def _reconciled(db: sqlite3.Connection | None, authority: Authority | None) -> bool:
    sql = "SELECT generation, authority_revision FROM main.host_restore_state WHERE singleton=1"
    try:
        state = db.execute(sql).fetchone() if db is not None else None
    except sqlite3.Error:
        return False
    if not state or type(state[0]) is not int or not isinstance(state[1], str):
        return False
    gen, rev = state
    return is_reconciliation_complete(authority, expected_generation=gen, expected_revision=rev)


class _EditionTarget(TypedDict):
    actor_id: int
    issuer_id: str
    revision_id: str
    mnpi_label: Literal["public", "private"]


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
            if not _reconciled(host_db, authority) or authority is None:
                return closed
            actor, issuer = target["actor_id"], target["issuer_id"]
            if type(actor) is not int or actor <= 0 or not issuer or issuer != issuer.strip():
                return closed
            key = issuer_grant_key(issuer)
            if actor in authority.disabled_accounts or key in authority.revoked_issuers(actor):
                return closed
            allowed = _allows_edition(host_db, actor, key, target["mnpi_label"])
            return GrantCheckResult(False, target["revision_id"]) if allowed else closed
    except (sqlite3.Error, OverflowError):
        return closed
    return closed


def _allows_edition(db: sqlite3.Connection, actor: int, key: str, label: str) -> bool:
    if label != "private" or not key:
        return label == "public"
    sql = """SELECT issuer_id FROM main.deal_entitlements WHERE user_id = ?
             AND clearance IN ('private_read', 'private_write', 'owner')"""
    rows = db.execute(sql, (actor,))
    return any(isinstance(issuer, str) and issuer_grant_key(issuer) == key for (issuer,) in rows)


def _edition_problem(path: Path, digest: str, size: int) -> str | None:
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    invalid_file = "Edition must be a regular file without links."
    try:
        path = _checked_local_folder(path.parent) / path.name
        flags = nofollow | getattr(os, "O_NONBLOCK", 0)
        with open(path, "rb", opener=lambda name, mode: os.open(name, mode | flags)) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return invalid_file
            if not nofollow and (not os.path.samestat(info, path.lstat()) or path.is_junction()):
                return invalid_file
            if info.st_size != size:
                return "Edition size does not match."
            matches = hashlib.file_digest(stream, "sha256").hexdigest() == digest
    except FileNotFoundError:
        return "Edition file is missing."
    except (OSError, StoreError, ValueError):
        return "Edition could not be read safely as a regular file."
    return None if matches else "Edition digest does not match."


def _edition_findings(
    host: sqlite3.Connection | None, folder: Path, expected: Mapping[str, tuple[str, int]]
) -> Iterator[HealthFinding]:
    for name, (digest, size) in expected.items():
        reason: str | None = "Edition filename is invalid."
        if re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.html", name) and ".." not in name:
            reason = _edition_problem(folder / name, digest, size)
        if reason is None:
            continue
        ids: list[str | None] = []
        if host is not None:
            try:
                sql = "SELECT id FROM deliv_revisions WHERE html_sha256=? ORDER BY id"
                ids = [revision for (revision,) in host.execute(sql, (digest,))]
            except sqlite3.Error:
                reason += " Edition revision lookup failed."
        code = "edition_integrity_failed"
        for revision in ids or [None]:
            yield HealthFinding(_HOST, code, "unhealthy", reason, revision_id=revision)


def _library_public_runs(db: sqlite3.Connection) -> dict[str, str] | None:
    try:
        meta = _meta(db)
        marker = meta.get("case_kind_checked_by")
        checked = bool(marker) and marker == meta.get("publisher_code_digest")
        eligible = """SELECT folder,manifest_sha256 FROM runs WHERE publication_verified = 1
                      AND (case_kind = 'public' OR (? AND case_kind IS NULL))"""
        runs: dict[str, str] = dict(db.execute(eligible, (checked,)))
        return runs if all(isinstance(digest, str) and digest for digest in runs.values()) else None
    except sqlite3.Error:
        return None


def _index_is_current(
    db: sqlite3.Connection, sql: str, expected: _IndexAuthority | None, ids: frozenset[str] | None
) -> bool:
    missing_keys, missing_ids = set(expected or ()), set(ids or ())
    absent = object()
    for row_id, key, *version in db.execute(sql):
        observed = version[0] if len(version) == 1 else tuple(version)
        if expected is not None and (key is None or expected.get(key, absent) != observed):
            return False
        if ids is not None and (row_id is None or row_id not in ids):
            return False
        missing_keys.discard(key)
        missing_ids.discard(row_id)
    return not missing_keys and not missing_ids


class _HealthInputs(TypedDict, total=False):
    editions_dir: Path | None
    expected_editions: Mapping[str, tuple[str, int]] | None
    check_fts: bool
    expected_public_runs: Mapping[str, str] | None
    expected_passage_ids: frozenset[str] | None
    expected_signal_items: Mapping[str, tuple[str, int, int]] | None


class EvaluateOptions(_HealthInputs, total=False):
    library_is_public_authority: bool


def _search_findings(
    db: sqlite3.Connection, library: sqlite3.Connection | None, options: _HealthInputs
) -> Iterator[HealthFinding]:
    public = options.get("expected_public_runs")
    if public is None and library is not None:
        public = _library_public_runs(library)
    public_sql = "SELECT passage_id, run_folder, run_digest FROM fts_public_passages"
    signal_sql = "SELECT NULL, item_id, source_id, ai_epoch, excerpt_epoch FROM fts_signal"
    signal = options.get("expected_signal_items")
    probes: tuple[tuple[str, str, _IndexAuthority | None], ...]
    probes = (("public", public_sql, public), ("signal", signal_sql, signal))
    for index, sql, expected in probes:
        ids = options.get("expected_passage_ids") if index == "public" else None
        if expected is None:
            code = f"fts_{index}_authority_unavailable"
            yield HealthFinding(_CATALOG, code, "degraded", "Authority unavailable.")
            if ids is None:
                continue
        try:
            if _index_is_current(db, sql, expected, ids):
                continue
            detail = "Index membership or revisions are stale. Rebuild required."
        except sqlite3.Error:
            detail = "Index could not be read."
        yield _closed(_CATALOG, f"fts_{index}_lag", detail)


def _marker_findings(stores: Mapping[str, sqlite3.Connection]) -> Iterator[HealthFinding]:
    exists = "SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?"
    for store, table, clause in _MARKERS:
        if (db := stores.get(store)) is None:
            continue
        try:
            if db.execute(exists, (table,)).fetchone() is None:
                yield HealthFinding(store, "pending_marker_table_missing", "degraded", table)
            elif count := db.execute(f"SELECT COUNT(*) FROM {table} WHERE {clause}").fetchone()[0]:
                yield HealthFinding(store, f"pending_{table}", "degraded", count=count)
        except sqlite3.Error:
            yield HealthFinding(store, "pending_marker_check_failed", "degraded", table)


def _pragma_passes(db: sqlite3.Connection, pragma: str, expected: list[tuple[str, ...]]) -> bool:
    try:
        return db.execute(pragma).fetchmany(2) == expected
    except sqlite3.Error:
        return False


def _closed(store: str, code: str, detail: str) -> HealthFinding:
    return HealthFinding(store, code, "unhealthy", detail, True)


def _open_ro(path: Path, stack: ExitStack) -> sqlite3.Connection:
    wal = path.with_name(path.name + "-wal")
    uri = "?mode=ro"
    if not wal.exists():
        uri += "&immutable=1"
    elif not path.with_name(path.name + "-shm").exists():
        scratch = Path(stack.enter_context(TemporaryDirectory()))
        path = shutil.copyfile(path, scratch / path.name)
        shutil.copyfile(wal, scratch / wal.name)
    return stack.enter_context(closing(sqlite3.connect(path.as_uri() + uri, uri=True)))


def _journal_matches(path: Path, journal: str) -> bool:
    # Immutable connections report DELETE even when the on-disk format is WAL.
    with path.open("rb") as stream:
        return stream.read(20)[18:] == (b"\x02\x02" if journal == "wal" else b"\x01\x01")


def _store_findings(
    paths: Mapping[str, Path], stack: ExitStack, stores: dict[str, sqlite3.Connection]
) -> Iterator[HealthFinding]:
    for store, (journal, check) in STORE_SCHEMA_CHECKS.items():
        if (path := paths.get(store)) is None:
            yield _closed(store, "store_missing", "Store path missing.")
            continue
        try:
            path = _checked_local_folder(path.parent) / path.name
            _check_database_paths(path)
            db = _open_ro(path, stack)
            db.execute("BEGIN")
            if not _pragma_passes(db, "PRAGMA quick_check", [("ok",)]):
                yield _closed(store, "integrity_check_failed", "Quick check failed.")
                continue
            stores[store] = db
            if not _pragma_passes(db, "PRAGMA foreign_key_check", []):
                yield _closed(store, "foreign_key_violation", "Foreign key check failed.")
            if not (
                (journal is None or _journal_matches(path, journal))
                and _schema_digest(db, market=store == _MARKET) == _SCHEMA_DIGESTS[store]
                and (check is None or check(db))
            ):
                yield _closed(store, "schema_mismatch", "Required schema does not match.")
        except (sqlite3.Error, OSError, StoreError, ValueError):
            yield _closed(store, "schema_mismatch", "Required store or schema could not be read.")


def evaluate_ops_health(
    store_paths: Mapping[str, Path],
    authority: Authority | None = None,
    *,
    library_is_public_authority: bool = False,
    **options: Unpack[_HealthInputs],
) -> HealthReport:
    """Evaluate each store in its own read snapshot of the caller-supplied paths."""
    stores: dict[str, sqlite3.Connection] = {}
    with ExitStack() as stack:
        findings = list(_store_findings(store_paths, stack, stores))
        findings.extend(_marker_findings(stores))
        host = stores.get(_HOST)
        if not _reconciled(host, authority):
            findings.append(_closed(_HOST, "authority_unreconciled", "Restore authority unknown."))
        folder, editions = options.get("editions_dir"), options.get("expected_editions")
        if folder is not None and editions:
            findings.extend(_edition_findings(host, folder, editions))
        if not options.get("check_fts", True):
            for index in ("public", "signal"):
                findings.append(HealthFinding(_CATALOG, f"fts_{index}_unchecked", "degraded"))
        elif (db := stores.get(_CATALOG)) is not None:
            library_closed = any(f.store == _LIBRARY and f.reads_closed for f in findings)
            use_library = library_is_public_authority is True and not library_closed
            library = stores.get(_LIBRARY) if use_library else None
            findings.extend(_search_findings(db, library, options))
    status: _Status = max((f.severity for f in findings), default="healthy")
    closed = frozenset(f.store for f in findings if f.reads_closed)
    return HealthReport(status, closed, tuple(findings))
