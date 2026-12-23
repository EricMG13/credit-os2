"""Take a quiesced SQLite backup and restore it into fresh, isolated store paths."""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import os
import re
import shutil
import sqlite3
import stat
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from typing import Any

from deploy_workflow.iq.install import CopyFailed, _require_writable, table_digests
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
_RECONCILER = "deploy_workflow.storage_core.reconciler"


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


def _copy_stores(
    paths: Mapping[str, Path], stage: Path, busy_seconds: float
) -> dict[str, dict[str, str]]:
    stores = {}
    with _quiesce(paths, busy_seconds) as modes:
        for name, path in paths.items():
            target = stage / Path(name).name
            mode = "delete" if name == "iq.db" else modes[name]
            stores[name] = {
                "file": f"{stage.name}/{target.name}",
                "logical_sha256": _backup_copy(path, target, mode, busy_seconds),
            }
    return stores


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
    """Back up all nine stores from the same write-quiescent interval."""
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
        try:
            if os.name == "posix":
                stage.chmod(0o700)
            manifest = {"stores": _copy_stores(paths, stage, busy_seconds)}
            _publish_manifest(destination, stage, manifest)
        except BaseException:
            shutil.rmtree(stage)
            raise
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


def _reconcile(paths: Mapping[str, Path]) -> None:
    try:
        reconciler = importlib.import_module(_RECONCILER)
    except ModuleNotFoundError as error:
        if error.name != _RECONCILER:
            raise
        # P2-16 adds reconciliation in RUN-08. Until then, allow offline restores.
        _LOG.warning(
            "Post-restore reconciler not installed yet (deferred to P2-16); "
            "skipping reconciliation."
        )
    else:
        reconciler.reconcile(paths)


def _discard_restored(target: Path) -> None:
    target.unlink()
    for sidecar in _sidecars(target):
        sidecar.unlink(missing_ok=True)


def _restore_verified(paths: Mapping[str, Path], entries: Mapping[str, tuple[Path, str]]) -> None:
    with ExitStack() as scratch, ExitStack() as rollback:
        staged = {}
        for name, target in paths.items():
            source, digest = entries[name]
            stage = _stage_restore(source, target, scratch, private=name in _HOST_ONLY)
            # Check the actual bytes about to be installed, in case the source changed since
            # preflight. Keep all target names absent until the full set passes.
            _verify_copy(stage, digest, iq=name == "iq.db")
            staged[target] = stage
        for target, stage in staged.items():
            os.link(stage, target)
            rollback.callback(_discard_restored, target)
        scratch.close()
        _reconcile(paths)
        for parent in {path.parent for path in paths.values()}:
            _sync_directory(parent)
        rollback.pop_all()


def restore(destination: Path, files: Mapping[str, Path]) -> dict[str, Any]:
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
        _restore_verified(paths, entries)
    except (ImportError, OSError, ValueError, sqlite3.Error) as error:
        raise StoreError("The nine-store restore could not be completed.") from error
    return manifest
