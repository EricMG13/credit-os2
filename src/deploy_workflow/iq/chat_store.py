"""Install the chat schema alongside the analyst inputs in the IQ store."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from typing import Literal

from deploy_workflow.iq import install, store
from deploy_workflow.iq.chat_schema import CHAT_VERSION, DDL, MIGRATE, V1_DDL

CHAT = install.Family(
    name="chat",
    version=int(CHAT_VERSION),
    ddl=DDL,
    migrations=(install.Migration(1, V1_DDL, MIGRATE),),
)
_CHAT_SCHEMA = CHAT.schema


class ChatStore:
    """Use the existing IQ database, with a separate connection for each transaction."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / store.FILE
        install.ensure(folder, CHAT)

    def _db(self, mode: Literal["ro", "rw"] = "rw") -> AbstractContextManager[sqlite3.Connection]:
        return install.connect(self._path, mode)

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
