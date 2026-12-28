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
               VALUES ('s1', NULL, 'r1', ?, 0, NULL)""",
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


def test_no_column_is_real(db):
    types = db.execute(
        """SELECT tables.name, info.name, info.type FROM sqlite_schema AS tables,
                  pragma_table_info(tables.name) AS info WHERE tables.type = 'table'"""
    ).fetchall()
    assert [row for row in types if "REAL" in row[2].upper() or "FLOA" in row[2].upper()] == []


@pytest.mark.parametrize(
    "cause",
    [
        None,
        "",
        "Runtime reported a charge of $17.50",
        "1Error",
        "_Error",
        "Érror",
        "A.b",
        "A\x00b",
        "A" * 65,
    ],
)
def test_failed_cause_rejects_runtime_message_text(seeded_db, cause):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute("UPDATE messages SET state = 'failed', cause = ? WHERE id = 1", (cause,))


@pytest.mark.parametrize("cause", ["not sent", "continue in a new chat", "X", "Ab_1", "A" * 64])
def test_failed_cause_accepts_fixed_causes_and_identifiers(seeded_db, cause):
    seeded_db.execute("UPDATE messages SET state = 'failed', cause = ? WHERE id = 1", (cause,))
    assert seeded_db.execute("SELECT cause FROM messages WHERE id = 1").fetchone() == (cause,)


@pytest.mark.parametrize(
    "value", ["", "NaN", "Infinity", "-1", "1e3", " 5.0", "+5", "abc", b"5", "1\x00x"]
)
def test_money_is_fixed_point_text(seeded_db, value):
    for sql in (
        "UPDATE holds SET usd = ? WHERE id = 1",
        "UPDATE charges SET usd = ? WHERE request_id = 'r1'",
        "UPDATE charges SET nano_aiu = ? WHERE request_id = 'r1'",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            seeded_db.execute(sql, (value,))
    for sql in (
        """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
           VALUES (7, '2026-01', ?, 'copilot-luna-xhigh', 8, ?)""",
        """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
           VALUES (1, ?, '0', 8, 'Reviewed', ?)""",
        """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
           VALUES (1, '12', ?, 8, 'Reviewed', ?)""",
        """UPDATE holds SET state = 'settled', settled_usd = ?, first_settled_at = ?
           WHERE id = 1""",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            seeded_db.execute(sql, (value, NOW))
    seeded_db.execute("UPDATE holds SET usd = '5.736' WHERE id = 1")


@pytest.mark.parametrize("value", ["1.", "1.2.3", ".5"])
def test_decimal_point_requires_digits_on_both_sides(seeded_db, value):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute("UPDATE holds SET usd = ? WHERE id = 1", (value,))


def test_nano_aiu_requires_integer_text(seeded_db):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute("UPDATE charges SET nano_aiu = '1.5' WHERE request_id = 'r1'")

    value = "1000000000000000000000000000000"
    seeded_db.execute("UPDATE charges SET nano_aiu = ? WHERE request_id = 'r1'", (value,))
    assert seeded_db.execute("SELECT nano_aiu FROM charges").fetchone() == (value,)


@pytest.mark.parametrize("value", ["0", "00.000"])
def test_budget_and_settlement_percent_require_a_nonzero_digit(seeded_db, value):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(
            """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
               VALUES (7, '2026-01', ?, 'copilot-luna-xhigh', 8, ?)""",
            (value, NOW),
        )
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(
            """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
               VALUES (1, ?, '0', 8, 'Reviewed', ?)""",
            (value, NOW),
        )


def test_money_text_accepts_fractional_integer_and_zero_values(seeded_db):
    seeded_db.execute("UPDATE holds SET usd = '5.736' WHERE id = 1")
    seeded_db.execute("UPDATE charges SET usd = '0' WHERE request_id = 'r1'")
    seeded_db.execute(
        """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
           VALUES (7, '2026-01', '12', 'copilot-luna-xhigh', 8, ?)""",
        (NOW,),
    )
    seeded_db.execute(
        """INSERT INTO admin_settlements (hold_id, percent, usd, actor_id, reason, at)
           VALUES (1, '12', '0.68832', 8, 'Reviewed', ?)""",
        (NOW,),
    )
    assert seeded_db.execute("SELECT usd FROM holds").fetchone() == ("5.736",)
    assert seeded_db.execute("SELECT usd FROM charges").fetchone() == ("0",)
    assert seeded_db.execute("SELECT limit_usd FROM budgets").fetchone() == ("12",)
    assert seeded_db.execute("SELECT percent, usd FROM admin_settlements").fetchone() == (
        "12",
        "0.68832",
    )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE holds SET state = 'settled' WHERE id = 1",
        "UPDATE holds SET state = 'settled', settled_usd = '1.00' WHERE id = 1",
        "UPDATE holds SET first_settled_at = '2026-01-01T00:00:00Z' WHERE id = 1",
        "UPDATE holds SET settled_usd = '1.00' WHERE id = 1",
        "UPDATE holds SET state = 'released', settled_usd = '1.00' WHERE id = 1",
        (
            "UPDATE holds SET state = 'released', first_settled_at = '2026-01-01T00:00:00Z' "
            "WHERE id = 1"
        ),
    ],
)
def test_hold_amounts_follow_its_state(seeded_db, statement):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(statement)


def _settle_hold(db):
    db.execute(
        """UPDATE holds SET state = 'settled', settled_usd = '1.00', first_settled_at = ?
           WHERE id = 1""",
        (NOW,),
    )


def test_a_hold_can_settle_and_reopen_with_its_first_settlement_time(seeded_db):
    read_hold = "SELECT state, settled_usd, first_settled_at FROM holds WHERE id = 1"
    _settle_hold(seeded_db)
    assert seeded_db.execute(read_hold).fetchone() == ("settled", "1.00", NOW)
    seeded_db.execute("UPDATE holds SET state = 'unknown', settled_usd = NULL WHERE id = 1")
    assert seeded_db.execute(read_hold).fetchone() == ("unknown", None, NOW)


@pytest.mark.parametrize(
    "changes",
    [
        "state = 'cleared'",
        "state = 'cleared', cleared_by = 8, cleared_at = 'x', reason = ''",
        "state = 'cleared', cleared_at = 'x', reason = 'Reviewed'",
        "state = 'cleared', cleared_by = 8, reason = 'Reviewed'",
        "state = 'cleared', cleared_by = 8, cleared_at = 'x'",
        "state = 'cleared', cleared_by = 8, cleared_at = 'x', reason = '   '",
        "cleared_by = 8",
        "cleared_at = 'x'",
        "reason = 'Reviewed'",
    ],
)
def test_a_cleared_stop_has_who_when_and_why(seeded_db, changes):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(f"UPDATE stops SET {changes} WHERE id = 1")


def test_a_stop_can_be_cleared_with_who_when_and_why(seeded_db):
    seeded_db.execute(
        """UPDATE stops SET state = 'cleared', cleared_by = 8, cleared_at = ?, reason = 'Reviewed'
           WHERE id = 1""",
        (NOW,),
    )
    row = seeded_db.execute("SELECT state, cleared_by, cleared_at, reason FROM stops").fetchone()
    assert row == ("cleared", 8, NOW, "Reviewed")


def test_late_charge_requires_a_posting_month(seeded_db):
    seeded_db.execute("UPDATE messages SET state = 'complete' WHERE id = 1")
    _settle_hold(seeded_db)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(
            """INSERT INTO charges
               (session_id, hold_id, request_id, nano_aiu, usd, reported_at, late, month)
               VALUES ('s1', 1, 'r2', '200000000000', '2.00', '2026-02-03T00:00:00Z', 1, NULL)"""
        )
    seeded_db.execute(
        """INSERT INTO charges
           (session_id, hold_id, request_id, nano_aiu, usd, reported_at, late, month)
           VALUES ('s1', 1, 'r2', '200000000000', '2.00', '2026-02-03T00:00:00Z', 1, '2026-02')"""
    )
    row = seeded_db.execute("SELECT usd, late, month FROM charges WHERE request_id = 'r2'")
    assert row.fetchone() == ("2.00", 1, "2026-02")


@pytest.mark.parametrize(
    ("row", "constraint"),
    [
        (("s2", 1, "r1", 0, None, "2026-01"), "UNIQUE"),
        (("s1", 1, "", 0, None, "2026-01"), "CHECK"),
        (("s1", 1, "r9", 1, None, "2026-01"), "CHECK"),
        (("s1", None, "r8", 1, "1.00", "2026-01"), "CHECK"),
        (("s1", None, "u0", 0, "3.00", "2026-01"), "CHECK"),
        (("s1", None, "u1", 1, "3.00", "2026-01"), "CHECK"),
        (("s1", None, "u2", 1, "3.00", None), "CHECK"),
    ],
)
def test_one_charge_per_hold_and_request_with_valid_attribution(seeded_db, row, constraint):
    seeded_db.execute(
        """INSERT INTO sessions (id, owner_id, label, model, state, rev, generation,
                                 context_bytes, created_at)
           VALUES ('s2', 7, 'public', 'copilot-luna-xhigh', 'open', 1, 0, 0, ?)""",
        (NOW,),
    )
    *charge, month = row
    with pytest.raises(sqlite3.IntegrityError, match=f"{constraint} constraint failed"):
        seeded_db.execute(
            """INSERT INTO charges (session_id, hold_id, request_id, late, usd, reported_at, month)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (*charge, NOW, month),
        )


def test_unreadable_charges_can_be_recorded_without_a_month(seeded_db):
    seeded_db.executemany(
        """INSERT INTO charges (session_id, hold_id, request_id, reported_at, late)
           VALUES ('s1', ?, ?, ?, 0)""",
        [(None, "unattributed", NOW), (1, "unreadable", NOW)],
    )
    rows = seeded_db.execute(
        """SELECT hold_id, usd, month, late FROM charges
           WHERE request_id <> 'r1' ORDER BY request_id"""
    )
    assert rows.fetchall() == [(None, None, None, 0), (1, None, None, 0)]


@pytest.mark.parametrize("month", ["", "2026-1", "2026-01 ", "January", "2026-29", "2026-01\x00x"])
def test_a_month_is_yyyy_mm(seeded_db, month):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        _add_stop(seeded_db, "monthly budget", month)
    for sql in (
        "UPDATE holds SET month = ? WHERE id = 1",
        "UPDATE charges SET month = ? WHERE request_id = 'r1'",
        """INSERT INTO budgets (account_id, month, limit_usd, model, actor_id, at)
           VALUES (7, ?, '12', 'copilot-luna-xhigh', 8, '2026-01-01T00:00:00Z')""",
    ):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            seeded_db.execute(sql, (month,))


def test_a_messages_hold_is_its_own(seeded_db):
    seeded_db.execute(
        """INSERT INTO messages (id, session_id, seq, role, kind, body, state, created_at)
           VALUES (2, 's1', 2, 'assistant', 'turn', '', 'complete', ?)""",
        (NOW,),
    )
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY constraint failed"):
        seeded_db.execute("UPDATE messages SET hold_id = 1 WHERE id = 2")
    seeded_db.execute("UPDATE messages SET hold_id = 1 WHERE id = 1")


def test_a_refused_message_cannot_reference_its_hold(seeded_db):
    with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
        seeded_db.execute(
            "UPDATE messages SET state = 'refused', cause = 'monthly budget', hold_id = 1 "
            "WHERE id = 1"
        )


def test_a_generation_belongs_to_one_message(seeded_db):
    seeded_db.execute("UPDATE messages SET state = 'complete', generation = 1 WHERE id = 1")
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
        seeded_db.execute(
            """INSERT INTO messages
                   (session_id, seq, role, kind, body, state, generation, created_at)
               VALUES ('s1', 2, 'assistant', 'turn', '', 'complete', 1, ?)""",
            (NOW,),
        )
