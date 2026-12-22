"""SQLite setup shared by the two trust-zone stores."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation


def _reject_link(path: Path) -> None:
    if path.is_symlink() or path.is_junction():
        raise TrustZoneViolation("Storage folders and database files must not be links.")


def _open_sqlite(
    path: Path, ddl: tuple[str, ...], version: int, *, read_only: bool = False
) -> sqlite3.Connection:
    _reject_link(path)
    mode = "ro" if read_only else "rwc"
    db = sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True, timeout=30)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        if read_only:
            _require_version(db, version)
        else:
            _initialize(db, ddl, version)
    except BaseException:
        db.close()
        raise
    return db


def _require_version(db: sqlite3.Connection, version: int) -> None:
    row = db.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    if row != (str(version),):
        raise StoreError("Storage schema version is unsupported.")


def _initialize(db: sqlite3.Connection, ddl: tuple[str, ...], version: int) -> None:
    if db.execute("PRAGMA journal_mode = WAL").fetchone() != ("wal",):
        raise StoreError("Could not enable WAL for the storage database.")
    db.execute("PRAGMA synchronous = NORMAL")
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "CREATE TABLE IF NOT EXISTS schema_meta ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID"
            )
            db.execute(
                "INSERT INTO schema_meta (key, value) VALUES ('schema_version', ?) "
                "ON CONFLICT (key) DO NOTHING",
                (str(version),),
            )
            _require_version(db, version)
            for statement in ddl:
                db.execute(statement)
    except sqlite3.OperationalError as error:
        if str(error) == "no such module: fts5":
            raise StoreError("The storage database requires SQLite with FTS5 enabled.") from error
        raise
