"""Standalone IQ slice 1b fixtures while the slice 1a store is pending."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from deploy_workflow.iq.schema_1b import create_all


@contextmanager
def iq_db(path: str | Path = ":memory:") -> Iterator[sqlite3.Connection]:
    """Open a test store with the spec's stand-in sessions table and real 1b DDL."""
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute(
            """
            CREATE TABLE sessions (
                id INTEGER PRIMARY KEY,
                owner_id INTEGER NOT NULL,
                idea_id INTEGER,
                label TEXT NOT NULL CHECK (label IN ('public', 'private')),
                sdk_session_id TEXT,
                model TEXT NOT NULL,
                rev INTEGER NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('open', 'archived'))
            )
            """
        )
        create_all(db)
        yield db
