"""Standalone IQ slice 1b fixtures over the merged slice 1a chat store's sessions table."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from deploy_workflow.iq.chat_schema import DDL
from deploy_workflow.iq.schema_1b import create_all


def _sessions_ddl() -> str:
    found = [sql for sql in DDL if sql.startswith("CREATE TABLE sessions (")]
    if len(found) != 1:
        raise RuntimeError("chat_schema.DDL must hold exactly one sessions statement")
    return found[0]


def sid(n: int) -> str:
    """A fixed test session id: 32 hex digits, so sid(1) is thirty-one zeros and a 1."""
    return f"{n:032x}"


@contextmanager
def iq_db(path: str | Path = ":memory:") -> Iterator[sqlite3.Connection]:
    """Open a test store with the merged sessions table and the real 1b DDL."""
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute(_sessions_ddl())
        create_all(db)
        yield db


def add_session(
    db: sqlite3.Connection, session_id: str, *, owner_id: int = 1, label: str = "public"
) -> str:
    """Insert one row into the merged sessions table in the caller's transaction; no commit."""
    db.execute(
        "INSERT INTO sessions (id, owner_id, label, model, state, rev, generation,"
        " context_bytes, created_at) VALUES (?, ?, ?, 'example', 'open', 1, 0, 0, ?)",
        (session_id, owner_id, label, "2026-12-17T09:00:00+00:00"),
    )
    return session_id
