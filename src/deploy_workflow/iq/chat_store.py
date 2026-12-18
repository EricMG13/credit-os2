"""Install the chat schema alongside the analyst inputs in the IQ store."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Literal

from deploy_workflow.iq import chat_backup, install, store
from deploy_workflow.iq.chat_schema import CHAT_VERSION, DDL

CHAT = install.Family(name="chat", version=int(CHAT_VERSION), ddl=DDL)
_CHAT_SCHEMA = CHAT.schema


class ChatStore:
    """Use the existing IQ database, with a separate connection for each transaction."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / store.FILE
        install.ensure(folder, CHAT, copy=chat_backup.verified_copy)

    def _db(
        self, mode: Literal["ro", "rw"] = "rw", *, preserve_wal: bool = False
    ) -> AbstractContextManager[sqlite3.Connection]:
        return install.connect(self._path, mode, preserve_wal=preserve_wal)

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
