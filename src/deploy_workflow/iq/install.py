"""The verified copy of the IQ store, shared by every table family's installer."""

from __future__ import annotations

import hashlib
import logging
import os
import sqlite3
import stat
import tempfile
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from deploy_workflow import platform_io
from deploy_workflow.accounts.store import StoreError

_SIDECARS = ("-journal", "-wal", "-shm")
_LOG = logging.getLogger(__name__)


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


def _read_write(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.absolute().as_uri() + "?mode=rw", uri=True, timeout=30)


def _sidecars(path: Path) -> Iterable[Path]:
    return (path.with_name(path.name + suffix) for suffix in _SIDECARS)


def _require_no_sidecars(path: Path) -> None:
    if any(sidecar.exists(follow_symlinks=False) for sidecar in _sidecars(path)):
        raise CopyFailed("The IQ backup must be a standalone database.")


def _require_delete(db: sqlite3.Connection, pragma: str) -> None:
    if db.execute(pragma).fetchone()[0] != "delete":
        raise CopyFailed("The IQ backup must use the DELETE journal mode.")


def _require_writable(db: sqlite3.Connection) -> None:
    # SQLite reopens a file it cannot open O_RDWR as read-only, silently. A DELETE that matches
    # no row changes no page and makes no journal, yet a read-only connection refuses it with
    # SQLITE_READONLY or an extended code of it (the primary code is the low byte); BEGIN IMMEDIATE
    # and PRAGMA reads are not refused.
    row = db.execute(
        "SELECT name FROM main.sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchone()
    if row is None:
        raise CopyFailed("The IQ backup holds no table to check.")
    try:
        # Only a quoted schema identifier is substituted into the statement.
        statement = " ".join(("DELETE FROM", "main." + _identifier(row[0]), "WHERE 0"))
        db.execute(statement)
    except sqlite3.OperationalError as error:
        if error.sqlite_errorcode & 0xFF != sqlite3.SQLITE_READONLY:
            raise
        raise CopyFailed("The IQ backup could not be opened for writing.") from None
    db.rollback()


def _verify(path: Path, live: Path, expected: dict[str, str]) -> None:
    mode = path.lstat().st_mode
    if not stat.S_ISREG(mode) or path.samefile(live):
        raise CopyFailed("The IQ backup must be a separate regular file.")
    if os.name != "nt" and stat.S_IMODE(mode) & 0o077:
        raise CopyFailed("The IQ backup must be private.")
    _require_no_sidecars(path)
    # SQLite can create WAL sidecars even when the database is opened read-only.
    with path.open("rb") as handle:
        header = handle.read(100)
    if not header.startswith(b"SQLite format 3\x00") or header[18:20] != b"\x01\x01":
        raise CopyFailed("The IQ backup must be a standalone SQLite file.")
    # A read-only connection skips CHECK-constraint violations on SQLite 3.53.1; the copy
    # is checked read-write (reading only, DELETE mode leaves no sidecar), never the live file.
    with closing(_read_write(path)) as db:
        _require_writable(db)
        if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise CopyFailed("The IQ backup failed its integrity check.")
    with closing(_readonly(path)) as db:
        db.execute("BEGIN")
        _require_delete(db, "PRAGMA journal_mode")
        if table_digests(db) != expected:
            raise CopyFailed("The IQ backup does not match the live store.")


def _sync_file(path: Path) -> None:
    fd = os.open(path, os.O_RDWR | platform_io.flags("O_BINARY"))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _remove_stage(staged: Path) -> None:
    first_error: OSError | None = None
    retry_staged = False
    for path in (staged, *_sidecars(staged)):
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            if first_error is None:
                first_error = error
            if path == staged:
                retry_staged = True
    if retry_staged:
        staged.unlink(missing_ok=True)
    if first_error is not None:
        # Even after a successful retry, the caller must roll back the new link.
        raise first_error


def _stage_copy(
    source: sqlite3.Connection,
    live: Path,
    backup: Path,
    expected: dict[str, str],
    backup_name: str,
) -> None:
    # mkstemp opens exclusively with mode 0600, in the directory where the link will be made.
    fd, name = tempfile.mkstemp(prefix=f".{backup_name}-", suffix=".tmp", dir=backup.parent)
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
            _require_no_sidecars(backup)
            try:
                os.link(staged, backup)
                linked = True
            except FileExistsError:
                _verify(backup, live, expected)
                _sync_file(backup)
        finally:
            _remove_stage(staged)
        platform_io.fsync_directory(backup.parent)
        ready = True
    finally:
        if linked and not ready:
            backup.unlink()


def verified_copy(live: Path, backup_name: str) -> Path:
    """Back up the committed live database while the installer holds its write lock."""
    backup = live.with_name(backup_name)
    try:
        with closing(_readonly(live)) as source:
            source.execute("BEGIN")
            expected = table_digests(source)
            if backup.exists(follow_symlinks=False):
                _verify(backup, live, expected)
                _sync_file(backup)
                platform_io.fsync_directory(backup.parent)
            else:
                _stage_copy(source, live, backup, expected, backup_name)
    except (OSError, sqlite3.Error) as error:
        # Filesystem and SQLite errors can contain paths. Record only diagnostic codes.
        code = (
            error.errno if isinstance(error, OSError) else getattr(error, "sqlite_errorname", None)
        )
        _LOG.warning("IQ backup failed (%s, %s)", type(error).__name__, code)
        raise CopyFailed("The IQ backup could not be made or verified.") from None
    return backup
