"""The verified copy of the IQ store, shared by every table family's installer."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sqlite3
import stat
import tempfile
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Literal

from deploy_workflow import platform_io
from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import store

_SIDECARS = ("-journal", "-wal", "-shm")
_LOG = logging.getLogger(__name__)


class CopyFailed(StoreError):
    """The live store could not be backed up and verified."""


class _BackupStale(CopyFailed):
    """A well-formed backup whose tables differ from the live store's."""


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
            raise _BackupStale("The IQ backup does not match the live store.")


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


_CANNOT_OPEN = "The IQ store could not be opened."
_NAME_FORM = re.compile(r"[a-z][a-z0-9]*")
_TABLE_HEAD = re.compile(
    r'\s*CREATE\s+TABLE\s+(IF\s+NOT\s+EXISTS\s+)?((main|"main")\s*\.\s*)?', re.IGNORECASE
)
_STATEMENT_STARTS = ("CREATE TABLE ", "CREATE INDEX ", "CREATE UNIQUE INDEX ", "CREATE TRIGGER ")
_SCHEMA_QUERY = "SELECT type, name, tbl_name, sql FROM main.sqlite_master"


def _slice_0_names() -> frozenset[str]:
    # Read once at import from slice 0's own DDL; none of its names is typed here.
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(store._SCHEMA)
        return frozenset(name.lower() for (name,) in db.execute("SELECT name FROM sqlite_master"))


_SLICE_0_NAMES = _slice_0_names()


def _check_form(name: str, version: int, ddl: tuple[str, ...]) -> None:
    if not _NAME_FORM.fullmatch(name):
        raise ValueError("A family name is a lower case letter then lower case letters or digits.")
    if type(version) is not int or version < 1:
        raise ValueError("A family version is 1 or more.")
    if not ddl:
        raise ValueError("A family needs at least one statement.")
    for statement in ddl:
        if not statement.lstrip().startswith(_STATEMENT_STARTS):
            raise ValueError("A family statement creates a table, an index or a trigger.")


def _stored_as_written(db: sqlite3.Connection, statement: str) -> bool:
    # SQLite stores a table's text from its name on, a query-made one's as a made-up list. A
    # trailing comment after the `)` is refused (SQLite drops it), but not after a table option.
    (stored,) = db.execute(
        "SELECT sql FROM main.sqlite_master WHERE type = 'table' AND name NOT GLOB 'sqlite_*'"
        " ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    tail = stored.removeprefix("CREATE TABLE ").rstrip(" \t\r\n")
    text = statement.rstrip(" \t\r\n;")
    return text.endswith(tail) and bool(_TABLE_HEAD.fullmatch(text[: len(text) - len(tail)]))


def _schema_of(ddl: tuple[str, ...]) -> dict[tuple[str, str], tuple[str, str | None]]:
    # SQLite supplies the stored SQL and the implicit indexes made by constraints.
    with closing(sqlite3.connect(":memory:")) as db:
        try:
            for statement in ddl:
                (before,) = db.execute("SELECT count(*) FROM main.sqlite_master").fetchone()
                db.execute(statement)
                (after,) = db.execute("SELECT count(*) FROM main.sqlite_master").fetchone()
                if after == before:
                    raise ValueError("A family statement adds a main object.")
                if statement.lstrip().startswith("CREATE TABLE ") and not _stored_as_written(
                    db, statement
                ):
                    raise ValueError("A family table is made by its columns, not a query.")
        except sqlite3.Error as error:
            # SQLite's message can quote the statement, so only the chained cause carries it.
            raise ValueError("A family statement does not run alone.") from error
        rows = db.execute(_SCHEMA_QUERY).fetchall()
    return {
        (kind, name): (table, sql)
        for kind, name, table, sql in rows
        if not (kind == "table" and name.startswith("sqlite_"))
    }


def _check_names(schema: Mapping[tuple[str, str], tuple[str, str | None]]) -> None:
    for _, name in schema:
        if name != name.lower():
            raise ValueError("A family object name is lower case.")
        if name in _SLICE_0_NAMES:
            raise ValueError("A family object name is one of slice 0's names.")


@dataclass(frozen=True, eq=False)
class Family:
    """One table family: its statements, and everything the installer derives from them."""

    name: str
    version: int
    ddl: tuple[str, ...]
    backup: str = field(init=False)
    version_key: str = field(init=False)
    hash_key: str = field(init=False)
    sha256: str = field(init=False)
    schema: Mapping[tuple[str, str], tuple[str, str | None]] = field(init=False)
    tables: frozenset[str] = field(init=False)
    names: frozenset[str] = field(init=False)

    def __post_init__(self) -> None:
        _check_form(self.name, self.version, self.ddl)
        schema = _schema_of(self.ddl)
        _check_names(schema)
        derived = {
            "backup": f"{store.FILE}.before-{self.name}-{self.version}",
            "version_key": f"{self.name}_schema_version",
            "hash_key": f"{self.name}_schema_sha256",
            "sha256": hashlib.sha256("\n".join(self.ddl).encode()).hexdigest(),
            "schema": MappingProxyType(schema),
            "tables": frozenset(name for kind, name in schema if kind == "table"),
            "names": frozenset(name for _, name in schema),
        }
        for key, value in derived.items():
            object.__setattr__(self, key, value)


@contextmanager
def connect(
    path: Path, mode: Literal["ro", "rw"] = "rw", *, preserve_wal: bool = False
) -> Iterator[sqlite3.Connection]:
    """Open the IQ store after slice 0's folder and privacy checks."""
    try:
        store._check_folder(path.parent)
        if path.is_symlink():
            raise store.StoreRefused("not_private", "The IQ store is a symlink.")
        if not path.is_file():
            raise store.StoreRefused("cannot_open", _CANNOT_OPEN)
        if not accounts._IS_WINDOWS:
            store._check_private(path, "the IQ store")
    except OSError:
        raise store.StoreRefused("cannot_open", _CANNOT_OPEN) from None

    uri = f"{path.as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
        if preserve_wal:
            # Closing the last connection can checkpoint committed WAL pages after rollback.
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        yield db


def _in_scope(family: Family, kind: str, name: str, table: str) -> bool:
    table = table.lower()
    return (
        kind == "view"
        or (kind == "trigger" and table == "meta")
        or name.lower() in family.names
        or table in family.tables
    )


def installed(db: sqlite3.Connection, live: Path, family: Family) -> bool:
    """True if the family is installed as this build has it, False if absent; else refuse.

    The caller has begun a transaction on `db` (IN-1); this reads inside it and writes nothing.
    """
    not_this_build = f"The IQ store does not have this build's {family.name} schema."
    if not store._verify(db, live):
        raise store.StoreRefused("not_this_build", not_this_build)

    keys = dict(
        db.execute(
            "SELECT key, value FROM meta WHERE key IN (?, ?)", (family.version_key, family.hash_key)
        )
    )
    version = keys.get(family.version_key)
    if version is not None and version != str(family.version):
        message = f"The IQ {family.name} schema version is unknown."
        raise store.StoreRefused("unknown_version", message)

    found = {
        (kind.lower(), name): (table, sql)
        for kind, name, table, sql in db.execute(_SCHEMA_QUERY)
        if _in_scope(family, kind.lower(), name, table)
    }
    if not keys and not found:
        return False
    if (
        version is None
        or keys.get(family.hash_key) != family.sha256
        or found != dict(family.schema)
    ):
        raise store.StoreRefused("not_this_build", not_this_build)
    return True


def _log_failure(family: Family, error: sqlite3.Error) -> None:
    # Only the family, the error's type and SQLite's error name: no path, SQL or message text.
    _LOG.warning(
        "IQ %s install failed (%s, %s)",
        family.name,
        type(error).__name__,
        getattr(error, "sqlite_errorname", None),
    )


def _accepted(live: Path, family: Family) -> bool:
    # Inspect beside an existing journal without replaying it on a refused open.
    journal = any(Path(f"{live}{end}").exists() for end in ("-wal", "-shm", "-journal"))
    try:
        with connect(live, "ro" if journal else "rw", preserve_wal=True) as db, db:
            db.execute("BEGIN")
            return installed(db, live, family)
    except sqlite3.Error as error:
        if (getattr(error, "sqlite_errorcode", 0) & 0xFF) in store._OPEN_ERRORS:
            raise store.StoreRefused("cannot_open", _CANNOT_OPEN) from None
        _log_failure(family, error)
        raise StoreError("The IQ store could not be inspected.") from None


def _retake_stale_backup(live: Path, backup_name: str) -> None:
    # Called only while the family's schema is absent, so a leftover backup of this family was
    # made by an install that failed. Live data has moved on since; delete it so it is re-taken.
    # Any other fault in the file (not private, sidecars, not SQLite) raises CopyFailed from
    # _verify and propagates; the file is kept. Read errors are left for the copy to report.
    backup = live.with_name(backup_name)
    if not backup.exists(follow_symlinks=False):
        return
    try:
        with closing(_readonly(live)) as source:
            source.execute("BEGIN")
            _verify(backup, live, table_digests(source))
    except _BackupStale:
        _LOG.warning("IQ backup left by a failed install is stale; taking a new one")
        try:
            backup.unlink()
            platform_io.fsync_directory(backup.parent)
        except OSError as error:
            # Filesystem errors can contain paths. Record only diagnostic codes.
            _LOG.warning(
                "IQ stale backup removal failed (%s, %s)", type(error).__name__, error.errno
            )
            raise CopyFailed("The IQ backup could not be made or verified.") from None
    except (OSError, sqlite3.Error) as error:
        # Filesystem errors can contain paths. Record only diagnostic codes.
        _LOG.warning(
            "IQ stale backup check skipped (%s, %s)",
            type(error).__name__,
            getattr(error, "errno", None) or getattr(error, "sqlite_errorname", None),
        )
        return


def _install(live: Path, family: Family, copy: Callable[[Path], Path] | None) -> None:
    try:
        with connect(live, preserve_wal=True) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if installed(db, live, family):
                return
            # SQLite opens a file it cannot write as read-only, silently. A no-op write on the
            # live connection is refused with SQLITE_READONLY before any backup is made.
            db.execute("DELETE FROM main.meta WHERE 0")
            # The backup reads committed rows while this transaction excludes writers.
            _retake_stale_backup(live, family.backup)
            backup = copy(live) if copy else verified_copy(live, family.backup)
            if (
                backup != live.with_name(family.backup)
                or not backup.is_file(follow_symlinks=False)
                or backup.samefile(live)
            ):
                raise CopyFailed("The IQ backup is not the family's backup.")
            for statement in family.ddl:
                db.execute(statement)
            db.executemany(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                ((family.version_key, str(family.version)), (family.hash_key, family.sha256)),
            )
    except sqlite3.Error as error:
        _log_failure(family, error)
        raise StoreError(f"The IQ {family.name} schema could not be installed.") from None


def ensure(folder: Path, family: Family, *, copy: Callable[[Path], Path] | None = None) -> None:
    """Install the family in the folder's IQ store, or accept it as installed (IN-2)."""
    live = folder / store.FILE
    if not _accepted(live, family):
        _install(live, family, copy)
