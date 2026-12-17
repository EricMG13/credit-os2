"""Install the chat schema alongside the analyst inputs in the IQ store."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Literal

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat_backup, store
from deploy_workflow.iq.chat_schema import CHAT_VERSION, DDL, DDL_SHA256

_VERSION_KEY = "chat_schema_version"
_HASH_KEY = "chat_schema_sha256"
_NOT_THIS_BUILD = "The IQ store does not have this build's chat schema."
_CANNOT_OPEN = "The IQ store could not be opened."


def _schema_name(statement: str) -> str:
    heading = statement.split("(", 1)[0]
    return heading.split()[-1]


# The DDL uses unqualified, uppercase CREATE statements as stored in sqlite_master.
_CHAT_SCHEMA = {_schema_name(statement): statement for statement in DDL}


def _installed(db: sqlite3.Connection, path: Path) -> bool:
    if not store._verify(db, path):
        raise store.StoreRefused("not_this_build", _NOT_THIS_BUILD)

    keys = dict(
        db.execute("SELECT key, value FROM meta WHERE key IN (?, ?)", (_VERSION_KEY, _HASH_KEY))
    )
    version = keys.get(_VERSION_KEY)
    if version is not None and version != CHAT_VERSION:
        raise store.StoreRefused("unknown_version", "The IQ chat schema version is unknown.")

    found = {
        name.lower(): sql
        for name, sql in db.execute("SELECT name, sql FROM sqlite_master")
        if name.lower() in _CHAT_SCHEMA
    }
    if not keys and not found:
        return False
    if version != CHAT_VERSION or keys.get(_HASH_KEY) != DDL_SHA256 or found != _CHAT_SCHEMA:
        raise store.StoreRefused("not_this_build", _NOT_THIS_BUILD)
    return True


class ChatStore:
    """Use the existing IQ database, with a separate connection for each transaction."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / store.FILE
        # Inspect beside an existing journal without replaying it on a refused open.
        journal = any(Path(f"{self._path}{end}").exists() for end in ("-wal", "-shm", "-journal"))
        try:
            with self._db(mode="ro" if journal else "rw") as db, db:
                db.execute("BEGIN")
                if _installed(db, self._path):
                    return
        except sqlite3.Error as error:
            if (getattr(error, "sqlite_errorcode", 0) & 0xFF) in store._OPEN_ERRORS:
                raise store.StoreRefused("cannot_open", _CANNOT_OPEN) from None
            raise accounts.StoreError("The IQ store could not be inspected.") from None

        self._install()

    def _install(self) -> None:
        try:
            with self.write() as db:
                if _installed(db, self._path):
                    return
                # The backup reads committed rows while this transaction excludes writers.
                chat_backup.verified_copy(self._path)
                for statement in DDL:
                    db.execute(statement)
                db.executemany(
                    "INSERT INTO meta (key, value) VALUES (?, ?)",
                    ((_VERSION_KEY, CHAT_VERSION), (_HASH_KEY, DDL_SHA256)),
                )
        except sqlite3.Error:
            raise accounts.StoreError("The IQ chat schema could not be installed.") from None

    @contextmanager
    def _db(self, mode: Literal["ro", "rw"] = "rw") -> Iterator[sqlite3.Connection]:
        try:
            store._check_folder(self._path.parent)
            if self._path.is_symlink():
                raise store.StoreRefused("not_private", "The IQ store is a symlink.")
            if not self._path.is_file():
                raise store.StoreRefused("cannot_open", _CANNOT_OPEN)
            if not accounts._IS_WINDOWS:
                store._check_private(self._path, "the IQ store")
        except OSError:
            raise store.StoreRefused("cannot_open", _CANNOT_OPEN) from None

        uri = f"{self._path.as_uri()}?mode={mode}"
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            yield db

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Read one snapshot."""
        with self._db(mode="ro") as db, db:
            db.execute("BEGIN")
            yield db

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """Take the write lock before reading or changing rows."""
        with self._db() as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db
