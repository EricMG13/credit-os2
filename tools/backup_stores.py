"""Take a quiesced SQLite backup and restore it into fresh, isolated store paths."""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import ntpath
import os
import re
import shutil
import sqlite3
import stat
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

from deploy_workflow.iq.install import CopyFailed, _require_writable, table_digests
from deploy_workflow.platform_io import flags, regular_open
from deploy_workflow.storage_core import _check_entry, external_authority, ops_health
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
    is_reconciliation_complete,
)
from deploy_workflow.storage_core.host_private import _check_windows_folder, _is_inside
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation

_LOG = logging.getLogger(__name__)
_HOST_ONLY = frozenset({"accounts.db", "watchlists.db", "screens.db", "iq.db", "host_private.db"})
_SHARED_DEPTH = {
    "signal.db": 2,
    "library.db": 3,
    "_engine/market.sqlite": 2,
    "shared_catalog.db": 1,
}
_JOURNAL_MODES = {b"\x01\x01": "delete", b"\x02\x02": "wal"}
_SIDECARS = ("-journal", "-wal", "-shm")
_MANIFEST = "manifest.json"
_EDITIONS = "editions"
_RECONCILER = "deploy_workflow.storage_core.reconciler"
_MAX_RESTORE_GENERATION = 2**63 - 1
_AUTHORITY_UNAVAILABLE = "The library cannot be read right now."
# Legacy schema from HISTORY_TABLES in react_frontend/market_history.py.
_LEGACY_MARKET_TABLES: tuple[str, ...] = (
    """CREATE TABLE IF NOT EXISTS rv_history_meta (id INTEGER PRIMARY KEY CHECK (id = 1),
        retain_history INTEGER NOT NULL DEFAULT 0, market_history_revision INTEGER NOT NULL
        DEFAULT 0, last_purged_at TEXT, audit_log_json TEXT NOT NULL DEFAULT '[]')""",
    """CREATE TABLE IF NOT EXISTS rv_snapshots (workbook_as_of_date TEXT PRIMARY KEY,
        date_source TEXT NOT NULL, content_sha256 TEXT NOT NULL, read_at TEXT NOT NULL,
        schema_version TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS rv_history_instruments (
        workbook_as_of_date TEXT NOT NULL, tranche_key TEXT NOT NULL, identity_kind TEXT NOT NULL,
        borrower_name TEXT, company TEXT, currency TEXT, composite_rating TEXT,
        composite_rank INTEGER, metrics_json TEXT NOT NULL, tranche_sig TEXT NOT NULL,
        quote_date TEXT NOT NULL, seniority_rank INTEGER NOT NULL DEFAULT 99,
        PRIMARY KEY (workbook_as_of_date, tranche_key))""",
    """CREATE TABLE IF NOT EXISTS rv_history_indices (
        workbook_as_of_date TEXT NOT NULL, series_key TEXT NOT NULL, index_name TEXT NOT NULL,
        index_id TEXT, currency TEXT, conflict_reason TEXT, metrics_json TEXT NOT NULL,
        quote_date TEXT NOT NULL, PRIMARY KEY (workbook_as_of_date, series_key))""",
)
_RestoreAuthority = tuple[Path | None, bool]
_AUTHORITY_STATE_TABLE_SQL: dict[str, str] = {
    "iq_selections": "SELECT 1 FROM iq_selections LIMIT 1",
    "iq_selection_versions": "SELECT 1 FROM iq_selection_versions LIMIT 1",
    "iq_selection_receipts": "SELECT 1 FROM iq_selection_receipts LIMIT 1",
    "iq_operation_capabilities": "SELECT 1 FROM iq_operation_capabilities LIMIT 1",
    "iq_starter_handles": "SELECT 1 FROM iq_starter_handles LIMIT 1",
    "host_restore_state": "SELECT 1 FROM host_restore_state LIMIT 1",
    "connector_audit_ops": "SELECT 1 FROM connector_audit_ops LIMIT 1",
    "connector_state": "SELECT 1 FROM connector_state LIMIT 1",
    "connector_versions": "SELECT 1 FROM connector_versions LIMIT 1",
    "app_definitions": "SELECT 1 FROM app_definitions LIMIT 1",
    "app_state": "SELECT 1 FROM app_state LIMIT 1",
    "app_validation_ops": "SELECT 1 FROM app_validation_ops LIMIT 1",
    "app_screen_refs": "SELECT 1 FROM app_screen_refs LIMIT 1",
    "app_method_registry": "SELECT 1 FROM app_method_registry LIMIT 1",
    "desk_roster": "SELECT 1 FROM desk_roster LIMIT 1",
    "desk_roster_audit": "SELECT 1 FROM desk_roster_audit LIMIT 1",
    "app_shares": "SELECT 1 FROM app_shares LIMIT 1",
    "app_desk_defaults": "SELECT 1 FROM app_desk_defaults LIMIT 1",
}


def _shared_roots(files: Mapping[str, Path]) -> set[Path]:
    roots = set()
    for name, depth in _SHARED_DEPTH.items():
        path = files[name].absolute()
        resolved = path.resolve()
        if len(path.parents) < depth or len(resolved.parents) < depth:
            raise TrustZoneViolation("A shared store path is too shallow to locate its root.")
        roots.add(path.parents[depth - 1].resolve())
        roots.add(resolved.parents[depth - 1])
    return roots


def _store_paths(files: Mapping[str, Path]) -> dict[str, Path]:
    if files.keys() != _HOST_ONLY | _SHARED_DEPTH.keys():
        raise StoreError("Exactly the nine SQLite stores are required.")
    paths = {name: path.resolve() for name, path in files.items()}
    if len(set(paths.values())) != len(paths):
        raise StoreError("Each store must have a distinct path.")
    roots = _shared_roots(files)
    for name in _HOST_ONLY:
        folder = paths[name].parent
        if any(_is_inside(folder, root) or _is_inside(root, folder) for root in roots):
            raise TrustZoneViolation("Host-only stores require a folder outside the shared roots.")
    return paths


def _open(path: Path, mode: str, timeout: float = 5.0) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=timeout)


@contextmanager
def _quiesce(paths: Mapping[str, Path], busy_seconds: float) -> Iterator[dict[str, str]]:
    timeout_ms = max(0, int(busy_seconds * 1000))
    modes: dict[str, str] = {}
    with ExitStack() as locks:
        for name, path in sorted(paths.items(), key=lambda item: os.fspath(item[1])):
            db = locks.enter_context(closing(_open(path, "rw", busy_seconds)))
            locks.callback(db.rollback)
            db.execute(f"PRAGMA busy_timeout = {timeout_ms}")
            # SQLite can silently open read-only and accept BEGIN IMMEDIATE without reserving
            # a writer. The IQ installer's no-op write verifies this handle before we lock it.
            try:
                _require_writable(db)
            except CopyFailed as error:
                raise StoreError("A store could not be opened for a write reservation.") from error
            db.execute("BEGIN IMMEDIATE")
            # Closing a raw file descriptor to the live store would drop its POSIX locks.
            (mode,) = db.execute("PRAGMA journal_mode").fetchone()
            if mode not in _JOURNAL_MODES.values():
                raise StoreError("The store lacks a supported journal mode.")
            modes[name] = mode
        yield modes


def _sidecars(path: Path) -> Iterator[Path]:
    return (path.with_name(path.name + suffix) for suffix in _SIDECARS)


def _has_sidecars(path: Path) -> bool:
    return any(sidecar.exists(follow_symlinks=False) for sidecar in _sidecars(path))


def _journal_mode(path: Path) -> str:
    with path.open("rb") as handle:
        header = handle.read(20)
    mode = _JOURNAL_MODES.get(header[18:20])
    if header[:16] != b"SQLite format 3\x00" or mode is None:
        raise StoreError("The store lacks a supported SQLite header.")
    return mode


def _logical_digest(db: sqlite3.Connection) -> str:
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise StoreError("A store failed its integrity check.")
    rows = json.dumps(table_digests(db), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(rows.encode("utf-8")).hexdigest()


def _sync_file(path: Path) -> None:
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())


def _sync_directory(path: Path) -> None:
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _backup_progress(status: int, _remaining: int, _total: int) -> None:
    # Connection.backup retries SQLITE_BUSY and SQLITE_LOCKED on its own unless interrupted.
    if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
        raise StoreError("A store became busy while being copied.")


def _make_private_file(path: Path) -> None:
    path.touch(mode=0o600, exist_ok=False)
    if os.name == "posix":
        path.chmod(0o600)


def _backup_copy(source: Path, target: Path, mode: str, busy_seconds: float) -> str:
    _make_private_file(target)
    # A connection holding BEGIN IMMEDIATE cannot itself be the backup source. Read the
    # committed image on another connection while the reservations still exclude all writers.
    with (
        closing(_open(source, "ro", busy_seconds)) as reader,
        closing(_open(target, "rw", busy_seconds)) as writer,
    ):
        reader.backup(writer, progress=_backup_progress)
        (actual,) = writer.execute(f"PRAGMA journal_mode = {mode}").fetchone()
        if actual != mode:
            raise StoreError("A backup copy could not preserve its required journal mode.")
        if mode == "wal" and writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] != 0:
            raise StoreError("A backup copy could not checkpoint its WAL.")
        digest = _logical_digest(writer)
    if _has_sidecars(target) or _journal_mode(target) != mode:
        raise StoreError("The backup copy is not a standalone SQLite file in the required mode.")
    _sync_file(target)
    return digest


def _edition_name(name: str) -> str:
    if (
        not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\.html", name)
        or ".." in name
        or ntpath.isreserved(name)
    ):
        raise StoreError("Invalid edition filename in the backup.")
    return name


def _copy_edition(source: Path, target: Path) -> tuple[str, int]:
    _check_entry(source)
    _make_private_file(target)
    digest = hashlib.sha256()
    size = 0
    descriptor = regular_open(source, os.O_RDONLY | flags("O_NONBLOCK", "O_CLOEXEC"))
    with os.fdopen(descriptor, "rb") as reader, target.open("wb") as writer:
        while chunk := reader.read(1 << 20):
            writer.write(chunk)
            digest.update(chunk)
            size += len(chunk)
        writer.flush()
        os.fsync(writer.fileno())
    return digest.hexdigest(), size


def _copy_editions(source: Path, target: Path, rollback: ExitStack) -> list[dict[str, str | int]]:
    _check_entry(source, directory=True)
    try:
        editions = sorted(path for path in source.iterdir() if path.name.endswith(".html"))
    except FileNotFoundError:
        return []
    if not editions:
        return []
    target.mkdir(mode=0o700)
    rollback.callback(shutil.rmtree, target)
    entries: list[dict[str, str | int]] = []
    for edition in editions:
        name = _edition_name(edition.name)
        digest, size = _copy_edition(edition, target / name)
        entries.append({"file": f"{_EDITIONS}/{name}", "sha256": digest, "bytes": size})
    _sync_directory(target)
    return entries


def _copy_stores(
    paths: Mapping[str, Path], stage: Path, busy_seconds: float, rollback: ExitStack
) -> dict[str, Any]:
    stores = {}
    with _quiesce(paths, busy_seconds) as modes:
        for name, path in paths.items():
            target = stage / Path(name).name
            mode = "delete" if name == "iq.db" else modes[name]
            stores[name] = {
                "file": f"{stage.name}/{target.name}",
                "logical_sha256": _backup_copy(path, target, mode, busy_seconds),
            }
        # Snapshot publication archives the HTML while holding the host-private write lock.
        editions = _copy_editions(
            paths["host_private.db"].parent / _EDITIONS, stage.parent / _EDITIONS, rollback
        )
    manifest: dict[str, Any] = {"stores": stores}
    if editions:
        manifest["editions"] = editions
    return manifest


def _publish_manifest(destination: Path, stage: Path, manifest: dict[str, Any]) -> None:
    staged_manifest = stage / _MANIFEST
    _make_private_file(staged_manifest)
    staged_manifest.write_text(json.dumps(manifest, sort_keys=True) + "\n", encoding="utf-8")
    _sync_file(staged_manifest)
    _sync_directory(stage)
    published = destination / _MANIFEST
    # Publish the complete manifest atomically and refuse to overwrite another backup.
    os.link(staged_manifest, published)
    try:
        staged_manifest.unlink()
        _sync_directory(destination)
    except BaseException:
        published.unlink()
        raise


def backup(
    files: Mapping[str, Path], destination: Path, *, busy_seconds: float = 5.0
) -> dict[str, Any]:
    """Back up the nine stores and archived Snapshot editions in one quiescent interval."""
    try:
        paths = _store_paths(files)
        destination = destination.resolve()
        if any(
            _is_inside(destination, root) or _is_inside(root, destination)
            for root in _shared_roots(files)
        ):
            raise TrustZoneViolation("The backup destination must be outside the shared roots.")
        if isinstance(busy_seconds, bool) or not 0 <= busy_seconds <= (2**31 - 1) / 1000:
            raise StoreError("The backup timeout is outside the supported range.")
        if os.name == "nt":
            _check_windows_folder(destination)
        destination.mkdir(mode=0o700, parents=True, exist_ok=True)
        if (destination / _MANIFEST).exists(follow_symlinks=False):
            raise StoreError("The destination already holds a backup.")
        stage = Path(tempfile.mkdtemp(prefix="stores-", dir=destination))
        with ExitStack() as rollback:
            rollback.callback(shutil.rmtree, stage)
            if os.name == "posix":
                stage.chmod(0o700)
            manifest = _copy_stores(paths, stage, busy_seconds, rollback)
            _publish_manifest(destination, stage, manifest)
            rollback.pop_all()
    except (OSError, ValueError, sqlite3.Error) as error:
        raise StoreError("The nine-store backup could not be completed.") from error
    return manifest


def _entry(destination: Path, record: object) -> tuple[Path, str]:
    if not isinstance(record, dict):
        raise StoreError("A store entry is missing from the backup manifest.")
    filename, digest = record.get("file"), record.get("logical_sha256")
    if not isinstance(filename, str) or not isinstance(digest, str):
        raise StoreError("A backup manifest entry is invalid.")
    relative = Path(filename)
    if relative.anchor or ".." in relative.parts or not relative.parts:
        raise StoreError("A backup manifest entry escapes the backup directory.")
    path = destination / relative
    if not _is_inside(path.resolve(), destination):
        raise StoreError("A backup manifest entry escapes the backup directory.")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise StoreError("A backup manifest digest is invalid.")
    return path, digest


def _verify_copy(path: Path, digest: str, *, iq: bool) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or _has_sidecars(path):
        raise StoreError("A backup copy must be a standalone regular file.")
    mode = _journal_mode(path)
    if iq and mode != "delete":
        raise StoreError("The IQ backup must use DELETE journal mode.")
    with closing(_open(path, "ro&immutable=1")) as db:
        if _logical_digest(db) != digest:
            raise StoreError("A backup copy does not match its logical digest.")


def _load_manifest(destination: Path) -> dict[str, Any]:
    path = destination / _MANIFEST
    if not stat.S_ISREG(path.lstat().st_mode):
        raise StoreError("The backup manifest must be a regular file.")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not isinstance(manifest.get("stores"), dict):
        raise StoreError("The backup manifest must contain the stores.")
    return manifest


def _edition_entry(record: object) -> tuple[str, str, int]:
    if not isinstance(record, dict):
        raise StoreError("An edition entry is invalid.")
    relative, digest, size = record.get("file"), record.get("sha256"), record.get("bytes")
    prefix = f"{_EDITIONS}/"
    if not isinstance(relative, str) or not relative.startswith(prefix):
        raise StoreError("An edition entry must be relative to the backup editions directory.")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise StoreError("An edition digest is invalid.")
    if type(size) is not int or size < 0:
        raise StoreError("An edition size is invalid.")
    return _edition_name(relative.removeprefix(prefix)), digest, size


def _edition_entries(manifest: Mapping[str, Any]) -> list[tuple[str, str, int]]:
    records = manifest.get(_EDITIONS, [])
    if not isinstance(records, list):
        raise StoreError("Backup editions must be a list.")
    entries = [_edition_entry(record) for record in records]
    if len({name for name, _, _ in entries}) != len(entries):
        raise StoreError("The backup contains duplicate edition filenames.")
    return entries


def _check_restore_target(path: Path, destination: Path) -> None:
    if _is_inside(path, destination):
        raise TrustZoneViolation("Restore paths must be outside the backup directory.")
    if path.exists(follow_symlinks=False) or _has_sidecars(path):
        raise StoreError("Restore requires fresh store paths with no SQLite sidecars.")


def _stage_restore(source: Path, target: Path, scratch: ExitStack, *, private: bool) -> Path:
    if private and os.name == "nt":
        _check_windows_folder(target.parent)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if private and os.name == "posix":
        info = target.parent.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise TrustZoneViolation("A host-only restore folder must be private.")
    fd, name = tempfile.mkstemp(prefix=".restore-", dir=target.parent)
    stage = Path(name)
    scratch.callback(stage.unlink, missing_ok=True)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    shutil.copyfile(source, stage)
    _sync_file(stage)
    return stage


def _host_private_requires_authority(path: Path) -> bool:
    with closing(_open(path, "ro")) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        sql = "SELECT value_json FROM adm_settings WHERE key='iq_selection_writes_enabled'"
        if "adm_settings" in tables and db.execute(sql).fetchone() == ("true",):
            return True
        if (
            "schema_meta" in tables
            and db.execute(
                "SELECT 1 FROM schema_meta WHERE key LIKE 'iq_save_binding:%' LIMIT 1"
            ).fetchone()
        ):
            return True
        relevant = tables & _AUTHORITY_STATE_TABLE_SQL.keys()
        return any(db.execute(_AUTHORITY_STATE_TABLE_SQL[table]).fetchone() for table in relevant)


def _authority_identity(path: Path) -> tuple[int, int, int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _authority_matches(path: Path, identity: tuple[int, int, int, int], data: bytes) -> bool:
    try:
        return (
            _authority_identity(path) == identity
            and path.read_bytes() == data
            and _authority_identity(path) == identity
        )
    except FileNotFoundError:
        return False


def _write_synced(path: Path, data: bytes, *, mode_from: Path | None = None) -> None:
    _make_private_file(path)
    try:
        with path.open("wb") as stream:
            stream.write(data)
            stream.flush()
            if mode_from is not None:
                shutil.copymode(mode_from, path)
            os.fsync(stream.fileno())
    except OSError:
        path.unlink(missing_ok=True)
        raise


def _release_recovery(recovery: Path) -> None:
    try:
        recovery.unlink()
    except OSError:
        _LOG.warning("Could not remove the external authority recovery file.")


def _require_published_authority(
    path: Path, identity: tuple[int, int, int, int], published_bytes: bytes
) -> None:
    if not _authority_matches(path, identity, published_bytes):
        _LOG.warning("Authority changed after publication. The restore recovery file was retained.")
        raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE)


def _sync_authority_publish(
    path: Path,
    temp: Path,
    recovery: Path,
    identity: tuple[int, int, int, int],
    published_bytes: bytes,
) -> None:
    try:
        _sync_directory(path.parent)
    except OSError:
        try:
            # Keep the durable copy until the compensating rename is also synced.
            _require_published_authority(path, identity, published_bytes)
            _write_synced(temp, recovery.read_bytes(), mode_from=path)
            # Recheck after the recovery write and its fsync.
            _require_published_authority(path, identity, published_bytes)
            temp.replace(path)
            _sync_directory(path.parent)
        except OSError as error:
            _LOG.error("Authority compensation failed. The restore recovery file was retained.")
            raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE) from error
        _release_recovery(recovery)
        raise
    _require_published_authority(path, identity, published_bytes)
    _release_recovery(recovery)


def _publish_locked(outside: set[Path], path: Path, current: Authority, temp: Path) -> bool:
    identity = _authority_identity(path)
    previous = path.read_bytes()
    try:
        _, raw, latest = external_authority._read(None, outside, path)
    except AuthorityUnavailableError:
        if not _authority_matches(path, identity, previous):
            return False
        raise
    if not is_reconciliation_complete(latest):
        raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE)
    if replace(latest, now=current.now) != current:
        return False
    raw["restore_generation"] = current.generation + 1
    published_bytes = json.dumps(raw, allow_nan=False).encode()
    _write_synced(temp, published_bytes, mode_from=path)
    recovery = path.with_suffix(path.suffix + ".restore-recovery")
    _write_synced(recovery, previous)
    try:
        _sync_directory(path.parent)
        if not _authority_matches(path, identity, previous):
            _release_recovery(recovery)
            return False
        temp.replace(path)
    except OSError:
        _release_recovery(recovery)
        raise
    published_identity = _authority_identity(path)
    _sync_authority_publish(path, temp, recovery, published_identity, published_bytes)
    return True


def _publish_generation(outside: set[Path], path: Path, current: Authority) -> bool:
    # Use the same exclusive mkdir lock as external_authority.advance_generation.
    try:
        lock = path.with_suffix(path.suffix + ".restore-lock")
        lock.mkdir(mode=0o700)
        try:
            return _publish_locked(outside, path, current, lock / "authority.json")
        finally:
            try:
                shutil.rmtree(lock)
            except OSError:
                _LOG.warning("Could not release the external authority restore lock.")
    except (OSError, RecursionError, ValueError):
        raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE) from None


def _reconcile(paths: Mapping[str, Path], current: Authority | None = None) -> Authority | None:
    try:
        reconcile = importlib.import_module(_RECONCILER).reconcile
    except (ImportError, AttributeError) as error:
        if current is not None:
            raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE) from error
        if not isinstance(error, ModuleNotFoundError) or error.name != _RECONCILER:
            raise
        _LOG.warning(
            "Post-restore reconciler not installed yet (deferred to P2-16); "
            "skipping reconciliation."
        )
        return None
    effective = replace(current, generation=current.generation + 1) if current is not None else None
    reconcile(paths, effective, restoring=True)
    return effective


def _discard_restored(target: Path) -> None:
    target.unlink(missing_ok=True)
    for sidecar in _sidecars(target):
        sidecar.unlink(missing_ok=True)


def _discard_editions(target: Path) -> None:
    if target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)
    else:
        target.unlink(missing_ok=True)


def _stage_editions(
    source: Path, target: Path, entries: list[tuple[str, str, int]], scratch: ExitStack
) -> Path:
    _check_entry(source, directory=True)
    if target.exists(follow_symlinks=False):
        raise StoreError("Restore requires a fresh editions directory.")
    parent = Path(scratch.enter_context(tempfile.TemporaryDirectory(dir=target.parent)))
    stage = parent / _EDITIONS
    stage.mkdir(mode=0o700)
    if os.name == "posix":
        stage.chmod(0o700)
    for name, digest, size in entries:
        if _copy_edition(source / name, stage / name) != (digest, size):
            raise StoreError("A backup edition does not match its digest and size.")
    _sync_directory(stage)
    return stage


def _published_edition_digests(host_private: Path) -> set[str]:
    message = "Restored published edition digest is invalid."
    with ExitStack() as stack:
        opened = ops_health._open_ro("host_private.db", host_private, stack, isolated=True)
        if isinstance(opened, ops_health.HealthFinding):
            raise StoreError(
                "Restored host_private.db could not be opened for edition verification."
            )
        db = opened[0]
        db.text_factory = bytes
        rows = db.execute(
            "SELECT DISTINCT html_sha256, typeof(html_sha256) "
            "FROM deliv_revisions WHERE state = 'published'"
        ).fetchall()

    digests: set[str] = set()
    for raw, kind in rows:
        if kind != b"text" or not isinstance(raw, bytes):
            raise StoreError(message)
        try:
            digest = raw.decode("ascii")
        except UnicodeDecodeError as error:
            raise StoreError(message) from error
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise StoreError(message)
        digests.add(digest)
    return digests


def _verify_restored_health(
    paths: Mapping[str, Path],
    authority: Authority | None,
    editions: list[tuple[str, str, int]],
) -> None:
    expected = {name: (digest, size) for name, digest, size in editions}
    published = _published_edition_digests(paths["host_private.db"])
    if any(expected.get(f"{digest}.html", ("", -1))[0] != digest for digest in published):
        raise StoreError("Restored published editions are incomplete.")
    report = ops_health.evaluate_ops_health(
        paths,
        authority=authority,
        editions_dir=paths["host_private.db"].parent / _EDITIONS if editions else None,
        expected_editions=expected,
        check_fts=False,
        isolated_snapshot=True,
    )
    blocking = [
        (finding.store, finding.code)
        for finding in report.findings
        if finding.reads_closed or finding.code == "edition_integrity_failed"
    ]
    unbound = authority is None and blocking == [("host_private.db", "authority_unreconciled")]
    if blocking and not unbound and not _legacy_unbound_restore(paths, authority, blocking):
        raise StoreError("Restored files failed the post-reconciliation health check.")


def _legacy_unbound_restore(
    paths: Mapping[str, Path], authority: Authority | None, blocking: list[tuple[str, str]]
) -> bool:
    """Match stores created by the landed openers before the IQ app and Desk opened them."""
    if authority is not None or set(blocking) != {
        ("host_private.db", "authority_unreconciled"),
        ("iq.db", "schema_mismatch"),
        ("_engine/market.sqlite", "schema_mismatch"),
    }:
        return False
    iq, market = paths["iq.db"], paths["_engine/market.sqlite"]
    if _has_sidecars(iq) or _has_sidecars(market) or _journal_mode(iq) != "delete":
        return False
    if not _legacy_iq_matches(iq):
        return False
    with closing(_open(market, "ro&immutable=1")) as db:
        return db.execute("PRAGMA user_version").fetchone() == (0,) and _matches_legacy_schema(
            db, _LEGACY_MARKET_TABLES
        )


def _legacy_iq_matches(path: Path) -> bool:
    from deploy_workflow.iq import chat_store, notes_schema, step_holds_schema, thesis
    from deploy_workflow.iq import store as iq_store

    families = (chat_store.CHAT, thesis.FAMILY, step_holds_schema.FAMILY, notes_schema.FAMILY)
    statements = (*iq_store._STATEMENTS, *(sql for family in families for sql in family.ddl))
    with closing(_open(path, "ro&immutable=1")) as iq:
        keys = dict(iq.execute("SELECT key, value FROM meta"))
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in keys.items()):
            return False
        expected_families: dict[str, str] = {}
        for family in families:
            expected_families[family.version_key] = str(family.version)
            expected_families[family.hash_key] = family.sha256
        suffixes = ("_schema_version", "_schema_sha256")
        actual_families = {k: v for k, v in keys.items() if k.endswith(suffixes)}
        base_matches = (
            keys.get("schema_version") == str(iq_store.SCHEMA_VERSION)
            and keys.get("schema_hash") == iq_store._SCHEMA_HASH
        )
        return (
            base_matches
            and actual_families == expected_families
            and _matches_legacy_schema(iq, statements)
        )


def _matches_legacy_schema(db: sqlite3.Connection, statements: tuple[str, ...]) -> bool:
    schema = """SELECT type, name, tbl_name, sql FROM sqlite_schema
                WHERE tbl_name NOT GLOB 'sqlite_*' ORDER BY type, name"""
    with closing(sqlite3.connect(":memory:")) as reference:
        for statement in statements:
            reference.execute(statement)
        return bool(db.execute(schema).fetchall() == reference.execute(schema).fetchall())


def _restore_verified(
    paths: Mapping[str, Path],
    destination: Path,
    contents: tuple[Mapping[str, tuple[Path, str]], list[tuple[str, str, int]]],
    authority: _RestoreAuthority,
) -> bool:
    entries, editions = contents
    authority_path, require_authority = authority
    with ExitStack() as scratch, ExitStack() as rollback:
        staged = {}
        for name, target in paths.items():
            source, digest = entries[name]
            stage = _stage_restore(source, target, scratch, private=name in _HOST_ONLY)
            # Check the actual bytes about to be installed, in case the source changed since
            # preflight. Keep all target names absent until the full set passes.
            _verify_copy(stage, digest, iq=name == "iq.db")
            staged[target] = stage
        edition_target = paths["host_private.db"].parent / _EDITIONS
        edition_stage = (
            _stage_editions(destination / _EDITIONS, edition_target, editions, scratch)
            if editions
            else None
        )
        for target, stage in staged.items():
            os.link(stage, target)
            rollback.callback(_discard_restored, target)
        if edition_stage is not None:
            os.rename(edition_stage, edition_target)
            rollback.callback(_discard_editions, edition_target)
        scratch.close()
        parents = {path.parent for path in paths.values()}
        outside = parents | {destination}
        current = None
        configured = require_authority or authority_path is not None or os.getenv(AUTHORITY_ENV)
        if configured or _host_private_requires_authority(paths["host_private.db"]):
            authority_path, _, current = external_authority._read(None, outside, authority_path)
            complete = is_reconciliation_complete(current)
            if not complete or current.generation == _MAX_RESTORE_GENERATION:
                raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE)
        _verify_restored_health(paths, _reconcile(paths, current), editions)
        for parent in parents:
            _sync_directory(parent)
        if (
            current is not None
            and authority_path is not None
            and not _publish_generation(outside, authority_path, current)
        ):
            return False
        rollback.pop_all()
        return True


def restore(
    destination: Path,
    files: Mapping[str, Path],
    *,
    authority_path: Path | None = None,
    require_authority: bool = False,
) -> dict[str, Any]:
    """Verify a complete backup before installing it into an offline restore target."""
    try:
        destination = destination.resolve()
        for target in files.values():
            if target.is_symlink():
                raise TrustZoneViolation("A restore target cannot be a symbolic link.")
        paths = _store_paths(files)
        manifest = _load_manifest(destination)
        stores = manifest["stores"]
        entries = {}
        for name, target in paths.items():
            _check_restore_target(target, destination)
            source, digest = _entry(destination, stores.get(name))
            _verify_copy(source, digest, iq=name == "iq.db")
            entries[name] = (source, digest)
        contents = entries, _edition_entries(manifest)
        authority = authority_path, require_authority
        for _ in range(3):
            if _restore_verified(paths, destination, contents, authority):
                return manifest
        raise AuthorityUnavailableError(_AUTHORITY_UNAVAILABLE)
    except (ImportError, OSError, ValueError, sqlite3.Error) as error:
        raise StoreError("The nine-store restore could not be completed.") from error
