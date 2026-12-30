"""Read-only evaluation of the K12 store and restore integrity contract."""

import hashlib
import os
import re
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict, Unpack

from react_frontend import market

from deploy_workflow.accounts import screens, watchlists
from deploy_workflow.accounts import store as accounts_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import forks, inputs, install, monitoring_schema, notes_schema
from deploy_workflow.iq import publications_schema, queue_schema, scenarios_schema, schema_1b
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq import step_holds_schema, thesis, workbench_schema, workflows_schema
from deploy_workflow.iq.chat_store import CHAT
from deploy_workflow.signal import store as signal_store

from . import _check_database_paths, _checked_local_folder, _inspect_schema
from . import host_private, shared_catalog
from .external_authority import Authority, is_reconciliation_complete, issuer_grant_key
from .protocols import StoreError

_Status = Literal["healthy", "degraded", "unhealthy"]
_HOST = host_private.HOST_PRIVATE_FILE
_CATALOG = shared_catalog.SHARED_CATALOG_FILE
_LIBRARY = "library.db"
_READ_ERRORS = (sqlite3.Error, OSError, StoreError, library_store.LibraryStoreError)


@dataclass(frozen=True)
class HealthFinding:
    store: str
    code: str
    severity: Literal["degraded", "unhealthy"]
    detail: str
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


IQ_FAMILIES = (
    CHAT,
    schema_1b.FAMILY,
    forks.FAMILY,
    queue_schema.ACTIVE_FAMILY,
    thesis.FAMILY,
    workflows_schema.FAMILY,
    workbench_schema.FAMILY,
    step_holds_schema.FAMILY,
    notes_schema.FAMILY,
    publications_schema.FAMILY,
    monitoring_schema.FAMILY,
    scenarios_schema.FAMILY,
)
_HOST_TABLES = host_private._V6_TABLES | host_private._MIGRATIONS[-1][0]
_HOST_TRIGGERS = host_private._V6_TRIGGERS | host_private._MIGRATIONS[-1][1]


def _tables_in(ddl: str) -> set[str]:
    return set(re.findall(r"\bCREATE TABLE (?:IF NOT EXISTS )?(\w+)\s*\(", ddl))


def _tables(db: sqlite3.Connection) -> set[str]:
    return {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def _migration_meta(db: sqlite3.Connection, version: int, digest: str) -> bool:
    meta = library_store.read_meta(db)
    return meta.get("schema_version") == str(version) and meta.get("schema_hash") == digest


def _coverage_schema(db: sqlite3.Connection, table: str, ddl: str) -> bool:
    columns = {name for (name,) in db.execute("SELECT name FROM pragma_table_info(?)", (table,))}
    receipt = {row[1] for row in db.execute("PRAGMA table_info(save_operations)")}
    return (
        _tables_in(ddl) | {"save_operations"} <= _tables(db)
        and set(watchlists._JOURNAL_FIELDS) <= columns
        and "binding_digest" in receipt
    )


def _iq_schema(db: sqlite3.Connection) -> bool:
    meta = library_store.read_meta(db)
    objects = {
        (kind.lower(), name): (table, sql)
        for kind, name, table, sql in db.execute(install._SCHEMA_QUERY)
    }
    return (
        meta.get("schema_version") == str(iq_store.SCHEMA_VERSION)
        and meta.get("schema_hash") == iq_store._SCHEMA_HASH
        and all(("table", name) in objects for name in _tables_in(iq_store._SCHEMA))
        and all(
            meta.get(family.version_key) == str(family.version)
            and meta.get(family.hash_key) == family.sha256
            and family.schema.items() <= objects.items()
            for family in IQ_FAMILIES
        )
    )


def _library_schema(db: sqlite3.Connection) -> bool:
    library_store._verify_schema(db)
    return _tables_in(library_store._SCHEMA) <= _tables(db)


_ACCOUNTS_VERSION = len(accounts_store.MIGRATIONS)
_SIGNAL_VERSION = len(signal_store.MIGRATIONS)
STORE_SCHEMA_CHECKS: Mapping[str, tuple[str | None, Callable[[sqlite3.Connection], bool]]] = {
    "accounts.db": (
        "wal",
        lambda db: _migration_meta(
            db, _ACCOUNTS_VERSION, accounts_store.scripts_hash(_ACCOUNTS_VERSION)
        ),
    ),
    watchlists.FILE: ("wal", lambda db: _coverage_schema(db, "watchlists", watchlists._SCHEMA)),
    screens.FILE: (None, lambda db: _coverage_schema(db, "screens", screens._SCHEMA)),
    iq_store.FILE: ("delete", _iq_schema),
    _HOST: (
        "wal",
        lambda db: _inspect_schema(
            db, host_private.HOST_PRIVATE_SCHEMA_VERSION, _HOST_TABLES, _HOST_TRIGGERS
        ),
    ),
    _LIBRARY: ("wal", _library_schema),
    "_engine/market.sqlite": (
        None,
        lambda db: (
            db.execute("PRAGMA user_version").fetchone() == (market._STORE_VERSION,)
            and market._shape_current(db)
        ),
    ),
    "signal.db": (
        "wal",
        lambda db: _migration_meta(db, _SIGNAL_VERSION, signal_store.scripts_hash(_SIGNAL_VERSION)),
    ),
    _CATALOG: (
        "wal",
        lambda db: _inspect_schema(
            db, shared_catalog.SHARED_CATALOG_SCHEMA_VERSION, shared_catalog._TABLES, frozenset()
        ),
    ),
}


def _reconciled(db: sqlite3.Connection | None, authority: Authority | None) -> bool:
    if db is None:
        return False
    try:
        state = db.execute(
            "SELECT generation, authority_revision FROM main.host_restore_state WHERE singleton=1"
        ).fetchone()
    except sqlite3.Error:
        return False
    return (
        state is not None
        and type(state[0]) is int
        and isinstance(state[1], str)
        and is_reconciliation_complete(
            authority, expected_generation=state[0], expected_revision=state[1]
        )
    )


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
            actor, key = target["actor_id"], issuer_grant_key(target["issuer_id"])
            if actor in authority.disabled_accounts or key in authority.revoked_issuers(actor):
                return closed
            if not _allows_edition(host_db, actor, key, target["mnpi_label"]):
                return closed
    except (sqlite3.Error, OverflowError):
        return closed
    return GrantCheckResult(False, target["revision_id"])


def _allows_edition(db: sqlite3.Connection, actor: int, key: str, label: str) -> bool:
    if label == "public":
        return True
    if label != "private" or not key:
        return False
    rows = db.execute(
        "SELECT issuer_id FROM main.deal_entitlements WHERE user_id = ? "
        "AND clearance IN ('private_read', 'private_write', 'owner')",
        (actor,),
    )
    return any(isinstance(issuer, str) and issuer_grant_key(issuer) == key for (issuer,) in rows)


def _edition_problem(path: Path, digest: str, size: int) -> str | None:
    try:
        _checked_local_folder(path.parent)
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or path.is_junction():
            return "Edition must be a regular file without links."
        with path.open("rb") as stream:
            if os.fstat(stream.fileno()).st_size != size:
                return "Edition size does not match."
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                return "Edition digest does not match."
    except FileNotFoundError:
        return "Edition file is missing."
    except (OSError, StoreError):
        return "Edition file could not be read safely."
    return None


def _edition_findings(
    host: sqlite3.Connection | None, folder: Path, expected: Mapping[str, tuple[str, int]]
) -> Iterator[HealthFinding]:
    for name, (digest, size) in expected.items():
        reason = (
            _edition_problem(folder / name, digest, size)
            if re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.html", name) and ".." not in name
            else "Edition filename is invalid."
        )
        if reason is None:
            continue
        ids: list[str | None] = []
        if host is not None:
            try:
                sql = "SELECT id FROM deliv_revisions WHERE html_sha256=? ORDER BY id"
                ids = [revision for (revision,) in host.execute(sql, (digest,))]
            except sqlite3.Error:
                reason += " Edition revision lookup failed."
        for revision_id in ids or [None]:
            yield HealthFinding(
                _HOST, "edition_integrity_failed", "unhealthy", reason, revision_id=revision_id
            )


def _library_public_runs(db: sqlite3.Connection | None) -> dict[str, str] | None:
    if db is None:
        return None
    try:
        meta = library_store.read_meta(db)
        marker = meta.get("case_kind_checked_by")
        checked = bool(marker) and marker == meta.get("publisher_code_digest")
        runs = {}
        for folder, digest, kind in db.execute(
            "SELECT folder, manifest_sha256, case_kind FROM runs WHERE publication_verified = 1"
        ):
            if inputs.label_for(kind, checked=checked) == "public":
                if not isinstance(digest, str) or not digest:
                    return None
                runs[folder] = digest
        return runs
    except sqlite3.Error:
        return None


def _index_is_current(
    db: sqlite3.Connection,
    sql: str,
    expected: Mapping[str, Sequence[str | int]],
    passage_ids: frozenset[str] = frozenset(),
) -> bool:
    missing_keys, missing_ids = set(expected), set(passage_ids)
    for row_id, key, *version in db.execute(sql):
        if key in expected:
            if version != list(expected[key]):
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


def _search_findings(
    db: sqlite3.Connection, library: sqlite3.Connection | None, options: _HealthInputs
) -> Iterator[HealthFinding]:
    public = options.get("expected_public_runs")
    if public is None:
        public = _library_public_runs(library)
    signal = options.get("expected_signal_items")
    ids = options.get("expected_passage_ids") or frozenset()
    probes: tuple[tuple[str, str, Mapping[str, Sequence[str | int]] | None], ...] = (
        (
            "public",
            "SELECT passage_id, run_folder, run_digest FROM fts_public_passages",
            None if public is None else {folder: (digest,) for folder, digest in public.items()},
        ),
        ("signal", "SELECT NULL,item_id,source_id,ai_epoch,excerpt_epoch FROM fts_signal", signal),
    )
    for index, sql, expected in probes:
        if expected is None:
            yield HealthFinding(
                _CATALOG, f"fts_{index}_authority_unavailable", "degraded", "Authority unavailable."
            )
            continue
        try:
            if _index_is_current(db, sql, expected, ids if index == "public" else frozenset()):
                continue
            detail = "Index membership or revisions are stale. Rebuild required."
        except sqlite3.Error:
            detail = "Index could not be read."
        yield HealthFinding(_CATALOG, f"fts_{index}_lag", "unhealthy", detail)


_APP_REFS = "app_screen_refs"
_MARKERS = (
    ("watchlists.db", "watchlists", "FROM watchlists WHERE pending_marker IS NOT NULL"),
    ("screens.db", "screens", "FROM screens WHERE pending_marker IS NOT NULL"),
    ("iq.db", "pub_operations", "FROM pub_operations WHERE status = 'committed_iq'"),
    ("iq.db", "monitoring_publish_ops", "FROM monitoring_publish_ops WHERE handover_completed = 0"),
    ("iq.db", "scenario_transfers", "FROM scenario_transfers WHERE status = 'checkpoint_only'"),
    (_HOST, _APP_REFS, "FROM app_screen_refs WHERE projection_state IN('pending','invalidated')"),
)


def _marker_findings(stores: Mapping[str, sqlite3.Connection]) -> Iterator[HealthFinding]:
    for store, table, clause in _MARKERS:
        db = stores.get(store)
        if db is None:
            continue
        try:
            if table not in _tables(db):
                yield HealthFinding(store, "pending_marker_table_missing", "degraded", table)
                continue
            (count,) = db.execute("SELECT COUNT(*) " + clause).fetchone()
        except sqlite3.Error:
            yield HealthFinding(store, "pending_marker_check_failed", "degraded", table)
        else:
            if count:
                yield HealthFinding(store, f"pending_{table}", "degraded", "", count=count)


def _store_findings(
    paths: Mapping[str, Path], stack: ExitStack, stores: dict[str, sqlite3.Connection]
) -> Iterator[HealthFinding]:
    for store, (journal, check) in STORE_SCHEMA_CHECKS.items():
        path = paths.get(store)
        if path is None:
            yield HealthFinding(store, "store_missing", "unhealthy", "Store path missing.", True)
            continue
        try:
            path = _checked_local_folder(path.parent) / path.name
            _check_database_paths(path)
            db = stack.enter_context(closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)))
            db.execute("BEGIN")
            stores[store] = db
            if journal is not None and db.execute("PRAGMA journal_mode").fetchone() != (journal,):
                detail = f"Expected {journal.upper()} journal mode."
            elif check(db):
                continue
            else:
                detail = "Required schema does not match."
        except _READ_ERRORS:
            detail = "Required store or schema could not be read."
        yield HealthFinding(store, "schema_mismatch", "unhealthy", detail, True)


def evaluate_ops_health(
    store_paths: Mapping[str, Path],
    authority: Authority | None = None,
    **options: Unpack[_HealthInputs],
) -> HealthReport:
    """Evaluate each store in its own read snapshot of the caller-supplied paths."""
    stores: dict[str, sqlite3.Connection] = {}
    with ExitStack() as stack:
        findings = list(_store_findings(store_paths, stack, stores))
        findings.extend(_marker_findings(stores))
        closed = {finding.store for finding in findings if finding.reads_closed}
        host = stores.get(_HOST)
        if not _reconciled(host, authority):
            findings.append(
                HealthFinding(
                    _HOST, "authority_unreconciled", "unhealthy", "Restore authority unknown.", True
                )
            )
        folder, editions = options.get("editions_dir"), options.get("expected_editions")
        if folder is not None and editions:
            findings.extend(_edition_findings(host, folder, editions))
        if (db := stores.get(_CATALOG)) is not None and options.get("check_fts", True):
            library = None if _LIBRARY in closed else stores.get(_LIBRARY)
            findings.extend(_search_findings(db, library, options))
    status: _Status = "healthy"
    if findings:
        status = "unhealthy" if any(f.severity == "unhealthy" for f in findings) else "degraded"
    closed.update(f.store for f in findings if f.reads_closed)
    return HealthReport(status, frozenset(closed), tuple(findings))
