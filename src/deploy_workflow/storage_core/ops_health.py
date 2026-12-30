"""Read-only evaluation of the K12 store and restore integrity contract."""

import hashlib
import json
import os
import re
import sqlite3
import stat
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, closing
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict, Unpack

from . import _check_database_paths, _checked_local_folder, _inspect_schema, shared_catalog
from . import host_private as host
from .external_authority import Authority, is_reconciliation_complete, issuer_grant_key
from .protocols import StoreError

_Status = Literal["healthy", "degraded", "unhealthy"]
_HOST = host.HOST_PRIVATE_FILE
_CATALOG = shared_catalog.SHARED_CATALOG_FILE
_LIBRARY = "library.db"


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


# Pinned to 2d7899aac. Shape digests cover SQLite catalog rows and market column definitions.
_ACCOUNTS_META = ("4", "b8435766e4aae816f700471a008a9dc30aab672dda7aa04effbfb654f41b56a1")
_SIGNAL_META = ("15", "5aaa8e34ebc82949a73c527ac381d5ab5925f8dcc236e1a9211f5ca9852b8408")
_IQ_META = ("2", "53c417d0328fee30cb62cdf3e1a9891659828b2e696845eeec8d5476b8d7be78")
IQ_FAMILIES = {
    "chat": (1, "ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b"),
    "iq1b": (1, "5295ccd97a97a1486c478808eb4798b7038c440a86454b1efdc004ec3c6e41be"),
    "iq1bfork": (1, "43f191e1924f3f861d062b73bc7839ea225aecbec69f5c795ac01396fdc0021d"),
    "iq1bqueue": (4, "c0bd1bd1eb823ff28cacbbbfe53a0f609434e1b78e69dd768dc1df03a3aaacf9"),
    "thesis": (2, "4b377b297d666563c35bc5dc3f2987aed598a92fc7cc8b14a849ce25e2b909c5"),
    "iq2chat": (2, "f037650fdf44c6adc25399b682f6525d40bdecae5211bc236a9f9fe396156b27"),
    "iq2workbench": (8, "0bf5a6583e4d429b98bfc9f0b0abb4af24e731ddc46bc6f6135bf521135c0540"),
    "iq2stepholds": (1, "9fa71e6a3c20b516c1a87d4fc72d24773495792a4a3224c05bf4f6dd4931df68"),
    "iq2notes": (1, "906258a042ecb87cfb71b13958719f62a60c2b827c1fdab260d58fdc025a6bca"),
    "publications": (2, "c8dc40e816647653063795722b714f6d1eec69ce62d1bffb88668f46d4347180"),
    "monitoring": (1, "aca9e08e8530b3ee4d6eb73da63eb5fcb3a72f3243ccdf5cc1dd780e051b5b2e"),
    "scenarios": (1, "233352e72e5f272e4a5b5837d10add2fde2efcd100c16f8577ce08476de7adb6"),
}
_IQ_BASE = set("meta topics topic_moves inputs run_marks theme_claims theme_drawn".split())
_IQ_SHAPE = "166deb3e2de32eeb4ff6ce01533c81cacb77e1de01b0c300ef7652bb386709ff"
_MARKET_TABLES = """
    aliases check_runs figi_checks identifiers mapping name_inputs options pinned_signal_file
    pinned_signal_identities pinned_signal_state reads rv_history_indices rv_history_instruments
    rv_history_meta rv_snapshots state store_compaction store_compaction_mark tabs
""".split()
_MARKET_VERSION = 2
_MARKET_SHAPE = "a6e34160c2e870784a54a74afce073a807ce077b04649d1012976f91ce9667e7"
_LIBRARY_META = {"made_by": "credit-os-library/1", "schema_version": "1"}
_LIBRARY_TABLES = {"runs", "run_payloads", "evidence_documents", "run_cache"}
_COVERAGE_COLUMNS = set(
    "origin_state origin_cause revision_id restore_generation pending_marker create_result".split()
)
_SCREEN_TABLES = "screens screen_app_refs baselines notifications market_cut_over market_matched"
_HOST_VERSION = host.HOST_PRIVATE_SCHEMA_VERSION
_HOST_TABLES = host._V6_TABLES | host._MIGRATIONS[-1][0]
_HOST_TRIGGERS = host._V6_TRIGGERS | host._MIGRATIONS[-1][1]


def _tables(db: sqlite3.Connection) -> set[str]:
    return {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}


def _meta(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT key, value FROM meta"))


def _coverage_schema(db: sqlite3.Connection, table: str, tables: str) -> bool:
    column_query = "SELECT name FROM pragma_table_info(?)"
    columns = {name for (name,) in db.execute(column_query, (table,))}
    receipts = {name for (name,) in db.execute(column_query, ("save_operations",))}
    return set(tables.split()) | {"save_operations"} <= _tables(db) and (
        _COVERAGE_COLUMNS <= columns and "binding_digest" in receipts
    )


def _shape_digest(shape: object) -> str:
    return hashlib.sha256(json.dumps(shape).encode()).hexdigest()


def _base_meta(meta: Mapping[str, str]) -> tuple[str | None, str | None]:
    return meta.get("schema_version"), meta.get("schema_hash")


def _iq_schema(db: sqlite3.Connection) -> bool:
    meta = _meta(db)
    rows = db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_schema "
        "WHERE tbl_name NOT GLOB 'sqlite_*' ORDER BY type, name"
    )
    return (
        _base_meta(meta) == _IQ_META
        and _IQ_BASE <= _tables(db)
        and all(
            (meta.get(f"{name}_schema_version"), meta.get(f"{name}_schema_sha256"))
            == (str(version), digest)
            for name, (version, digest) in IQ_FAMILIES.items()
        )
        and _shape_digest([row for row in rows if row[2] not in _IQ_BASE]) == _IQ_SHAPE
    )


def _library_schema(db: sqlite3.Connection) -> bool:
    return _LIBRARY_META.items() <= _meta(db).items() and _LIBRARY_TABLES <= _tables(db)


def _market_schema(db: sqlite3.Connection) -> bool:
    if db.execute("PRAGMA user_version").fetchone() != (_MARKET_VERSION,):
        return False
    columns = "SELECT name, type, [notnull], dflt_value, pk FROM pragma_table_info(?) ORDER BY cid"
    shape = {name: db.execute(columns, (name,)).fetchall() for name in _MARKET_TABLES}
    return _shape_digest(shape) == _MARKET_SHAPE


STORE_SCHEMA_CHECKS: Mapping[str, tuple[str | None, Callable[[sqlite3.Connection], bool]]] = {
    "accounts.db": ("wal", lambda db: _base_meta(_meta(db)) == _ACCOUNTS_META),
    "watchlists.db": ("wal", lambda db: _coverage_schema(db, "watchlists", "watchlists")),
    "screens.db": (None, lambda db: _coverage_schema(db, "screens", _SCREEN_TABLES)),
    "iq.db": ("delete", _iq_schema),
    _HOST: ("wal", lambda db: _inspect_schema(db, _HOST_VERSION, _HOST_TABLES, _HOST_TRIGGERS)),
    _LIBRARY: ("wal", _library_schema),
    "_engine/market.sqlite": (None, _market_schema),
    "signal.db": ("wal", lambda db: _base_meta(_meta(db)) == _SIGNAL_META),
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
        sql = "SELECT generation, authority_revision FROM main.host_restore_state WHERE singleton=1"
        state = db.execute(sql).fetchone()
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
        meta = _meta(db)
        marker = meta.get("case_kind_checked_by")
        checked = bool(marker) and marker == meta.get("publisher_code_digest")
        runs = {}
        for folder, digest, kind in db.execute(
            "SELECT folder, manifest_sha256, case_kind FROM runs WHERE publication_verified = 1"
        ):
            if kind != "public" and (kind is not None or not checked):
                continue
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
        if key in expected and version != list(expected[key]):
            return False
        missing_keys.discard(key)
        missing_ids.discard(row_id)
    return not missing_keys and not missing_ids


class _HealthInputs(TypedDict, total=False):
    market_shape_check: Callable[[sqlite3.Connection], bool] | None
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
        if (db := stores.get(store)) is None:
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
    paths: Mapping[str, Path],
    stack: ExitStack,
    stores: dict[str, sqlite3.Connection],
    market_shape_check: Callable[[sqlite3.Connection], bool] | None,
) -> Iterator[HealthFinding]:
    for store, (journal, check) in STORE_SCHEMA_CHECKS.items():
        path = paths.get(store)
        if path is None:
            yield HealthFinding(store, "store_missing", "unhealthy", "Store path missing.", True)
            continue
        check_market = market_shape_check if store == "_engine/market.sqlite" else None
        detail = "Required schema does not match."
        try:
            path = _checked_local_folder(path.parent) / path.name
            _check_database_paths(path)
            db = stack.enter_context(closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)))
            db.execute("BEGIN")
            stores[store] = db
            if journal is not None and db.execute("PRAGMA journal_mode").fetchone() != (journal,):
                detail = f"Expected {journal.upper()} journal mode."
            elif check(db) and (check_market is None or check_market(db)):
                continue
        except (sqlite3.Error, OSError, StoreError):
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
        shape_check = options.get("market_shape_check")
        findings = list(_store_findings(store_paths, stack, stores, shape_check))
        findings.extend(_marker_findings(stores))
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
            library_closed = any(f.store == _LIBRARY and f.reads_closed for f in findings)
            library = None if library_closed else stores.get(_LIBRARY)
            findings.extend(_search_findings(db, library, options))
    status: _Status = "healthy"
    if findings:
        status = "unhealthy" if any(f.severity == "unhealthy" for f in findings) else "degraded"
    closed = frozenset(f.store for f in findings if f.reads_closed)
    return HealthReport(status, closed, tuple(findings))
