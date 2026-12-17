"""SQLite acceptance checks for IQ slice 1a, Task 7."""

import hashlib
import re
import sqlite3
from contextlib import closing

import pytest

from deploy_workflow.iq.chat_schema import CHAT_VERSION, DDL, DDL_SHA256

NOW = "2026-01-01T00:00:00Z"


@pytest.fixture
def db():
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        for statement in DDL:
            connection.execute(statement)
        yield connection


@pytest.fixture
def seeded_db(db):
    db.execute(
        """INSERT INTO sessions (id, owner_id, label, model, state, rev, generation,
                                 context_bytes, created_at)
           VALUES ('s1', 7, 'public', 'copilot-luna-xhigh', 'open', 1, 0, 0, ?)""",
        (NOW,),
    )
    db.execute(
        """INSERT INTO messages (id, session_id, seq, role, kind, body, state, created_at)
           VALUES (1, 's1', 1, 'assistant', 'turn', '', 'saved', ?)""",
        (NOW,),
    )
    db.execute(
        """INSERT INTO holds (id, account_id, message_id, month, model, cap, allowance,
                              context_tokens, usd, state)
           VALUES (1, 7, 1, '2026-01', 'copilot-luna-xhigh', 8, 2, 1050000, '5.736', 'held')"""
    )
    db.execute(
        """INSERT INTO charges (session_id, hold_id, request_id, reported_at, late, month)
           VALUES ('s1', 1, 'r1', ?, 0, '2026-01')""",
        (NOW,),
    )
    db.execute(
        """INSERT INTO events (session_id, seq, message_id, kind, body, at)
           VALUES ('s1', 1, 1, 'state', 'saved', ?)""",
        (NOW,),
    )
    _add_stop(db, "monthly budget", "2026-01")
    return db


def _add_stop(db, cause, month):
    db.execute(
        """INSERT INTO stops (account_id, cause, month, opened_at, state)
           VALUES (7, ?, ?, ?, 'open')""",
        (cause, month, NOW),
    )


def test_schema_checks(seeded_db):
    for statement in (
        "UPDATE sessions SET label = 'secret'",
        "UPDATE messages SET state = 'done'",
        "UPDATE holds SET state = 'open'",
        "UPDATE stops SET cause = 'x'",
        "UPDATE events SET kind = 'x'",
        "UPDATE messages SET kind = 'x'",
        "UPDATE messages SET stop_requested = 2",
        "UPDATE messages SET role = 'x'",
        "UPDATE messages SET state = 'refused', cause = 'x'",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            seeded_db.execute(statement)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        seeded_db.execute(
            """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
               VALUES ('s1', 2, 'assistant', 'turn', '', 'streaming', ?)""",
            (NOW,),
        )

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        seeded_db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, reported_at, late, month)
               VALUES ('s1', NULL, 'r1', ?, 0, '2026-01')""",
            (NOW,),
        )


def test_one_open_stop_per_account_cause_and_month(db):
    _add_stop(db, "monthly budget", "2026-01")
    _add_stop(db, "monthly budget", "2026-02")
    _add_stop(db, "charge above its hold", None)

    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        _add_stop(db, "monthly budget", "2026-01")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        _add_stop(db, "charge above its hold", None)

    db.execute(
        """UPDATE stops SET state = 'cleared', cleared_by = 8, cleared_at = ?, reason = 'Reviewed'
           WHERE month = '2026-01'""",
        (NOW,),
    )
    _add_stop(db, "monthly budget", "2026-01")
    stops = db.execute("SELECT cause, month, state FROM stops ORDER BY id").fetchall()
    assert stops == [
        ("monthly budget", "2026-01", "cleared"),
        ("monthly budget", "2026-02", "open"),
        ("charge above its hold", None, "open"),
        ("monthly budget", "2026-01", "open"),
    ]


def test_money_columns_are_text(db):
    columns = db.execute(
        """SELECT tables.name, info.name, info.type
           FROM sqlite_schema AS tables, pragma_table_info(tables.name) AS info
           WHERE tables.type = 'table'
             AND info.name IN ('usd', 'settled_usd', 'limit_usd', 'percent', 'nano_aiu')"""
    ).fetchall()
    assert set(columns) == {
        ("admin_settlements", "percent", "TEXT"),
        ("admin_settlements", "usd", "TEXT"),
        ("budgets", "limit_usd", "TEXT"),
        ("charges", "nano_aiu", "TEXT"),
        ("charges", "usd", "TEXT"),
        ("holds", "settled_usd", "TEXT"),
        ("holds", "usd", "TEXT"),
    }


def test_no_statement_deletes_or_drops():
    assert all(not re.search(r"\b(?:DELETE|DROP)\b", statement, re.IGNORECASE) for statement in DDL)


def test_the_hash_is_of_the_statements():
    assert CHAT_VERSION == "1"
    assert isinstance(DDL, tuple)
    joined = "\n".join(DDL)
    changed = ("X" if joined[0] != "X" else "Y") + joined[1:]
    assert DDL_SHA256 == hashlib.sha256(joined.encode()).hexdigest()
    assert DDL_SHA256 != hashlib.sha256(changed.encode()).hexdigest()
