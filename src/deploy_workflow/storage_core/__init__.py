"""SQLite setup and local-path checks for the two trust-zone stores."""

from __future__ import annotations

import ctypes
import os
import sqlite3
import stat
import sys
import time
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

from .protocols import StoreError, TrustZoneViolation

_BUSY_SECONDS = 30


def _windows_drive_type(root: str) -> int:
    loader = getattr(ctypes, "windll", None)
    if loader is None:
        raise TrustZoneViolation("Cannot determine the type of the Windows storage drive.")
    return int(loader.kernel32.GetDriveTypeW(root))


def _check_local(path: Path) -> None:
    if str(path).startswith(("\\\\", "//")):
        raise TrustZoneViolation("The storage folder requires a local path.")
    if os.name == "nt":
        root = PureWindowsPath(str(path.absolute())).anchor
        if _windows_drive_type(root) in (0, 1, 4):
            raise TrustZoneViolation("The storage folder requires a local Windows drive.")


def _check_entry(path: Path, *, directory: bool = False) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or path.is_junction():
        raise TrustZoneViolation("Storage folders and database files must not be links.")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise TrustZoneViolation(f"The storage path is not a directory: {path}")
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise TrustZoneViolation(f"The storage entry must be a regular file with one link: {path}")


def _is_macos_system_link(ancestor: Path) -> bool:
    return (
        sys.platform == "darwin"
        and ancestor.parent == Path("/")
        and ancestor.name in ("tmp", "var", "etc")
        and ancestor.resolve() == Path("/private") / ancestor.name
    )


def _checked_local_folder(folder: Path) -> Path:
    _check_local(folder)
    absolute = folder.absolute()
    _check_entry(absolute, directory=True)
    for ancestor in absolute.parents:
        if not _is_macos_system_link(ancestor):
            _check_entry(ancestor, directory=True)
    resolved = absolute.resolve()
    if resolved != absolute:
        _check_local(resolved)
    return resolved


def _check_database_paths(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        _check_entry(path.with_name(path.name + suffix))


def _retry_locked[T](action: Callable[[], T]) -> T:
    deadline = time.monotonic() + _BUSY_SECONDS
    while True:
        try:
            return action()
        except sqlite3.OperationalError as error:
            if "locked" not in str(error).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


_Migration = tuple[tuple[frozenset[str], frozenset[str], tuple[str, ...]], ...]


def _open_sqlite(
    path: Path,
    versioned_ddl: tuple[int, tuple[str, ...]] | tuple[int, tuple[str, ...], _Migration],
    tables: frozenset[str],
    *,
    triggers: frozenset[str] = frozenset(),
    read_only: bool = False,
) -> sqlite3.Connection:
    version, ddl = versioned_ddl[:2]
    mode = "ro" if read_only else "rwc"
    try:
        db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=_BUSY_SECONDS)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if len(versioned_ddl) == 3 and not read_only:
                migration = versioned_ddl[2]
                _retry_locked(lambda: _upgrade_schema(db, version, triggers, tables, migration))
            initialized = _retry_locked(lambda: _inspect_schema(db, version, tables, triggers))
            if read_only:
                if not initialized:
                    raise StoreError("The storage database is uninitialized.")
            else:
                _enable_wal(db)
                if not initialized:
                    _initialize(db, ddl, version, tables, triggers)
        except BaseException:
            db.close()
            raise
    except sqlite3.OperationalError as error:
        if str(error) == "no such module: fts5":
            raise StoreError("The storage database requires SQLite with FTS5 enabled.") from error
        if read_only:
            raise StoreError("Could not open the storage database read-only.") from error
        raise
    return db


def _upgrade_schema(
    db: sqlite3.Connection,
    version: int,
    triggers: frozenset[str],
    tables: frozenset[str],
    migrations: _Migration,
) -> None:
    if not 0 < db.execute("PRAGMA user_version").fetchone()[0] < version:
        return
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("PRAGMA user_version").fetchone()[0]
        for target in range(current + 1, version + 1):
            old_tables, old_triggers, statements = migrations[target - 2]
            _inspect_schema(db, target - 1, old_tables, old_triggers)
            for statement in statements:
                db.execute(statement)
            sql = "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'"
            db.execute(sql, (str(target),))
            db.execute(f"PRAGMA user_version = {target:d}")
        _inspect_schema(db, version, tables, triggers)


def _inspect_schema(
    db: sqlite3.Connection, version: int, tables: frozenset[str], triggers: frozenset[str]
) -> bool:
    # Read the version and object list in the same SQLite snapshot during concurrent creation.
    rows = db.execute(
        "SELECT user_version, type, name FROM pragma_user_version() LEFT JOIN sqlite_schema ON TRUE"
    ).fetchall()
    if rows == [(0, None, None)]:
        return False
    if rows[0][0] != version:
        raise StoreError("Storage schema version is unsupported.")
    installed = {name for _, kind, name in rows if kind == "table"}
    if not tables <= installed or "schema_meta" not in installed:
        raise StoreError("The storage database schema is incomplete.")
    installed_triggers = {name for _, kind, name in rows if kind == "trigger"}
    if not triggers <= installed_triggers:
        raise StoreError("The storage database schema is missing required triggers.")
    row = db.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    if row != (str(version),):
        raise StoreError("Storage schema version is unsupported.")
    return True


def _enable_wal(db: sqlite3.Connection) -> None:
    if _retry_locked(lambda: db.execute("PRAGMA journal_mode").fetchone()) != ("wal",):
        journal = _retry_locked(lambda: db.execute("PRAGMA journal_mode = WAL").fetchone())
        if journal != ("wal",):
            raise StoreError("Could not enable WAL for the storage database.")
    db.execute("PRAGMA synchronous = NORMAL")


def _initialize(
    db: sqlite3.Connection,
    ddl: tuple[str, ...],
    version: int,
    tables: frozenset[str],
    triggers: frozenset[str],
) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        if _inspect_schema(db, version, tables, triggers):
            return  # Another opener initialized the database before we got the lock.
        db.execute(
            "CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID"
        )
        db.execute("INSERT INTO schema_meta VALUES ('schema_version', ?)", (str(version),))
        for statement in ddl:
            db.execute(statement)
        db.execute(f"PRAGMA user_version = {version:d}")
