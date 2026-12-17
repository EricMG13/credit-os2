"""Verify the analyst inputs store's backup before installing the chat schema."""

from __future__ import annotations

import hashlib
import os
import sqlite3
import stat
import tempfile
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.accounts.store import StoreError

BACKUP = "iq.db.before-chat-1"
_SIDECARS = ("-journal", "-wal", "-shm")


class CopyFailed(StoreError):
    """The live store could not be backed up and verified."""


def _digest(*sections: Iterable[tuple[object, ...]]) -> str:
    digest = hashlib.sha256()
    for rows in sections:
        for row in rows:
            # SQLite's scalar types have distinct reprs. Embedded newlines are escaped.
            digest.update(repr(row).encode("utf-8"))
            digest.update(b"\n")
        digest.update(b"\n")
    return digest.hexdigest()


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_digest(cursor: sqlite3.Cursor, table: str) -> str:
    keys = cursor.execute(
        "SELECT name FROM pragma_table_info(?, 'main') WHERE pk > 0 ORDER BY pk",
        (table,),
    ).fetchall()
    order = ", ".join(_identifier(name) for (name,) in keys) or "rowid"
    if table == "sqlite_sequence":
        order = "name, seq"
    foreign_keys = cursor.execute(
        "SELECT * FROM pragma_foreign_key_list(?, 'main') ORDER BY id, seq",
        (table,),
    ).fetchall()
    # Only quoted schema identifiers are substituted into the query.
    query = " ".join(("SELECT *", "FROM", "main." + _identifier(table), "ORDER BY", order))
    return _digest(foreign_keys, cursor.execute(query))


def table_digests(db: sqlite3.Connection) -> dict[str, str]:
    """Fingerprint schema, foreign key definitions and all rows of the open snapshot."""
    with closing(db.cursor()) as cursor:
        cursor.row_factory = None
        schema = cursor.execute(
            "SELECT type, name, tbl_name, sql FROM main.sqlite_master ORDER BY type, name"
        ).fetchall()
        digests = {"sqlite_master": _digest(schema)}
        for kind, name, _, _ in schema:
            if kind == "table":
                digests[name] = _table_digest(cursor, name)
    return digests


def _readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.absolute().as_uri() + "?mode=ro", uri=True, timeout=30)


def _sidecars(path: Path) -> Iterable[Path]:
    return (path.with_name(path.name + suffix) for suffix in _SIDECARS)


def _require_delete(db: sqlite3.Connection, pragma: str) -> None:
    if db.execute(pragma).fetchone()[0] != "delete":
        raise CopyFailed("The IQ backup must use the DELETE journal mode.")


def _verify(path: Path, live: Path, expected: dict[str, str]) -> None:
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode) or path.samefile(live):
        raise CopyFailed("The IQ backup must be a separate regular file.")
    if os.name != "nt" and stat.S_IMODE(mode) & 0o077:
        raise CopyFailed("The IQ backup must be private.")
    if any(sidecar.exists(follow_symlinks=False) for sidecar in _sidecars(path)):
        raise CopyFailed("The IQ backup must be a standalone database.")
    with closing(_readonly(path)) as db:
        db.execute("BEGIN")
        _require_delete(db, "PRAGMA journal_mode")
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise CopyFailed("The IQ backup failed its integrity check.")
        if table_digests(db) != expected:
            raise CopyFailed("The IQ backup does not match the live store.")


def _sync_file(path: Path) -> None:
    with path.open("rb") as handle:
        os.fsync(handle.fileno())


def _stage_copy(
    source: sqlite3.Connection, live: Path, backup: Path, expected: dict[str, str]
) -> None:
    # mkstemp opens exclusively with mode 0600, in the directory where the link will be made.
    fd, name = tempfile.mkstemp(prefix=f".{BACKUP}-", suffix=".tmp", dir=backup.parent)
    staged = Path(name)
    linked = False
    ready = False
    try:
        try:
            os.close(fd)
            with closing(sqlite3.connect(staged, timeout=30)) as destination:
                source.backup(destination)
                _require_delete(destination, "PRAGMA journal_mode = DELETE")
            _verify(staged, live, expected)
            _sync_file(staged)
            try:
                os.link(staged, backup)
                linked = True
            except FileExistsError:
                _verify(backup, live, expected)
                _sync_file(backup)
        finally:
            for path in (staged, *_sidecars(staged)):
                path.unlink(missing_ok=True)
        platform_io.fsync_directory(backup.parent)
        ready = True
    finally:
        if linked and not ready:
            backup.unlink()


def verified_copy(live: Path) -> Path:
    """Back up the committed live database while the installer holds its write lock."""
    backup = live.with_name(BACKUP)
    try:
        with closing(_readonly(live)) as source:
            source.execute("BEGIN")
            expected = table_digests(source)
            if backup.exists(follow_symlinks=False):
                _verify(backup, live, expected)
                _sync_file(backup)
                platform_io.fsync_directory(backup.parent)
            else:
                _stage_copy(source, live, backup, expected)
    except (OSError, sqlite3.Error):
        raise CopyFailed("The IQ backup could not be made or verified.") from None
    return backup
