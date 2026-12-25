"""D1482: a session is keyed by its merged text id in every slice 1b table and module."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_outbound import SEARCH, _query
from test_iq_schema_1b import _ROWS

from deploy_workflow.iq import chat, drafts, memory
from deploy_workflow.iq import outbound as iq
from deploy_workflow.iq import signal_carry as carry
from deploy_workflow.iq.chat_schema import DDL

A = "1" * 31 + "2"
B = "1" * 31 + "3"
E = "1" * 15 + "e" + "1" * 16
E0 = "1e" + "0" * 30
NOW = datetime(2026, 12, 17, 9, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)
POLICY = iq.Policy(iq.Guard(), None)
URL = "https://news.example.test/example-p"
OTHER_URL = "https://news.example.test/example-q"
STORE_ID = "0123456789abcdef"
COLUMNS = (
    ("outbound_log", "session_id"),
    ("outbound_notice", "session_id"),
    ("signal_carry", "holder_id"),
    ("signal_closed", "session_id"),
    ("memory_revs", "written_in_session"),
    ("sec_files", "session_id"),
    ("drafts", "session_id"),
    ("drafts", "stored_in"),
)


class _StrSubclass(str):
    pass


def _insert(db: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    columns = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(row.values()))


def _row(table: str, column: str, value: Any, n: int = 1) -> dict[str, Any]:
    row = dict(_ROWS[table])
    row[column] = value
    if "id" in row:
        row["id"] = n
    if table == "outbound_log":
        row["call_key"] = f"call-{n}"
    if table == "outbound_notice":
        row["outbound_log_id"] = n
    if table == "memory_revs":
        row["memory_id"] = n
    if table == "signal_carry":
        row["holder_kind"] = "session"
    if table == "sec_files":
        row["origin"] = f'{{"name":"example-{n}.htm"}}'
    if table == "drafts" and column == "stored_in":
        row["session_id"] = A
    if table == "drafts" and column == "session_id":
        row["stored_in"] = A
    return row


def _carried(source_id: int, url: str = URL) -> carry.Carried:
    return carry.Carried(source_id, "news", url, False, 0, 0, STORE_ID)


def test_digit_only_and_single_e_session_ids_round_trip_unchanged() -> None:
    with iq_db() as db:
        for table, column in COLUMNS:
            for n, value in enumerate((A, B, E, E0), 1):
                _insert(db, table, _row(table, column, value, n))
            sql = f"SELECT {column}, typeof({column}) FROM {table} ORDER BY rowid"
            seen = [tuple(row) for row in db.execute(sql)]
            assert seen == [(A, "text"), (B, "text"), (E, "text"), (E0, "text")]
            for value in (A, B, E, E0):
                found = db.execute(f"SELECT count(*) FROM {table} WHERE {column} = ?", (value,))
                assert found.fetchone()[0] == 1, (table, column, value)
            db.rollback()


def _refused_values() -> list[Any]:
    return [
        5,
        1.5,
        "5",
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        b"a" * 32,
        "a" * 31 + "\x00",
        "a" * 32 + "\x00a",
    ]


def test_a_session_column_refuses_every_other_form() -> None:
    with iq_db() as db:
        for table, column in COLUMNS:
            info = {row["name"]: row["type"] for row in db.execute(f"PRAGMA table_info({table})")}
            assert info[column] == "TEXT", (table, column)
            for value in _refused_values():
                with pytest.raises(sqlite3.IntegrityError):
                    _insert(db, table, _row(table, column, value))
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
            if column == "written_in_session":
                _insert(db, table, _row(table, column, None))
                assert db.execute(f"SELECT {column} FROM {table}").fetchone()[0] is None
            else:
                with pytest.raises(sqlite3.IntegrityError, match="NOT NULL constraint failed"):
                    _insert(db, table, _row(table, column, None))
            db.rollback()


def test_holder_id_holds_a_session_as_text_and_an_integer_as_its_decimal_text() -> None:
    def put(kind: str, value: Any, n: int = 1) -> None:
        _insert(
            db,
            "signal_carry",
            {**_ROWS["signal_carry"], "holder_kind": kind, "holder_id": value, "source_id": n},
        )

    with iq_db() as db:
        put("session", A)
        put("session", B)
        assert db.execute("SELECT count(*) FROM signal_carry").fetchone()[0] == 2
        put("draft", 5)
        row = db.execute("SELECT holder_id, typeof(holder_id) FROM signal_carry WHERE rowid = 3")
        assert tuple(row.fetchone()) == ("5", "text")
        with pytest.raises(sqlite3.IntegrityError):
            put("draft", "5")
        for held in ("-7", "0", "9223372036854775807", "-9223372036854775808"):
            put("draft", held, 3)
        refused: list[tuple[str, Any]] = [("session", 5), ("session", "5"), ("draft", A)]
        for bad in (
            "05",
            "+5",
            "5.0",
            " 5",
            "5 ",
            "",
            "-0",
            "1e3",
            "0x10",
            "9223372036854775808",
            1.5,
            b"5",
        ):
            refused.append(("draft", bad))
        for kind, bad in refused:
            with pytest.raises(sqlite3.IntegrityError):
                put(kind, bad, 4)


def test_a_session_id_is_exactly_32_lower_case_hex_and_typed_str() -> None:
    for good in (sid(1), A, E, "abcdef0123456789" * 2):
        assert iq.is_session_id(good) is True
    bad_values: list[Any] = [
        1,
        True,
        1.0,
        None,
        b"a" * 32,
        "a" * 31,
        "a" * 33,
        "A" * 32,
        "g" * 32,
        "a" * 31 + "\n",
        " " + "a" * 31,
        _StrSubclass("a" * 32),
    ]
    with iq_db() as db:
        add_session(db, sid(2))
        db.commit()
        for value in bad_values:
            assert iq.is_session_id(value) is False
            with pytest.raises(ValueError, match="^session_id is invalid$"):
                iq.Turn(value, 9, "k")
            with pytest.raises(ValueError):
                carry.Holder("session", value)
            with pytest.raises(ValueError):
                carry.close(db, value, None, now=NOW)
            with pytest.raises(ValueError):
                carry.closed(db, value)
            with pytest.raises(memory.Missing):
                memory.add(db, memory.SessionWriter(1, value), "Example P", now=NOW)
            assert db.execute("SELECT count(*) FROM memory_revs").fetchone()[0] == 0
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(drafts.DraftRefused, match="^damaged$"):
                drafts.copy_rows(db, value, sid(2), now=NOW)
            db.rollback()
    for value in ("5", True, 2**63):
        with pytest.raises(ValueError):
            carry.Holder("draft", value)
    assert type(carry.Holder("draft", 5).id) is int


def test_two_all_digit_session_ids_one_digit_apart_stay_two_sessions(tmp_path: Path) -> None:
    path = tmp_path / "iq.db"
    first, second = _carried(1), _carried(2, OTHER_URL)
    with iq_db(path) as db:
        carry.carry(db, carry.Holder("session", A), (first,), now=NOW)
        carry.carry(db, carry.Holder("session", B), (second,), now=NOW)
        assert carry.carried(db, (carry.Holder("session", A),)) == (first,)
        assert carry.carried(db, (carry.Holder("session", B),)) == (second,)
        holders = (carry.Holder("session", x) for x in (A, B, E))
        assert carry.loadable(db, tuple(holders)) == (carry.Holder("session", E),)
        carry.close(db, A, 2, now=NOW)
        assert carry.closed(db, A) is True
        assert carry.closed(db, B) is False
        carry.close(db, B, 3, now=NOW)
        db.commit()
    with closing(sqlite3.connect(path)) as db:
        sql = "SELECT session_id, typeof(session_id), message_id FROM signal_closed ORDER BY rowid"
        assert [tuple(row) for row in db.execute(sql)] == [(A, "text", 2), (B, "text", 3)]
        assert carry.carried(db, (carry.Holder("session", A),)) == (first,)
        assert carry.carried(db, (carry.Holder("session", B),)) == (second,)


def test_integer_holders_are_found_beside_text_sessions() -> None:
    kinds: tuple[tuple[str, int | str], ...] = (
        ("draft", 5),
        ("memory", 5),
        ("message", 5),
        ("session", sid(5)),
    )
    holders = tuple(carry.Holder(kind, value) for kind, value in kinds)
    records = tuple(_carried(n, f"https://news.example.test/{n}") for n in range(1, 5))
    with iq_db() as db:
        for holder, record in zip(holders, records, strict=True):
            carry.carry(db, holder, (record,), now=NOW)
        for holder, record in zip(holders, records, strict=True):
            assert carry.carried(db, (holder,)) == (record,)
        assert carry.carried(db, holders) == records
        assert carry.copy(db, holders[0], carry.Holder("draft", 6), now=NOW) == 1
        assert carry.copy(db, holders[0], carry.Holder("draft", 6), now=NOW) == 0
        stored = db.execute(
            "SELECT holder_id, typeof(holder_id) FROM signal_carry WHERE holder_kind = 'draft'"
            " ORDER BY rowid"
        )
        assert [tuple(row) for row in stored] == [("5", "text"), ("6", "text")]
        keep = carry.Holder("draft", 7)
        assert carry.loadable(db, (*holders, keep)) == (keep,)


def test_outbound_rows_of_all_digit_sessions_stay_apart(caplog: pytest.LogCaptureFixture) -> None:
    query = _query("web_search", SEARCH)
    with iq_db() as db:
        add_session(db, A, label="public")
        add_session(db, B, label="private")
        db.commit()
        iq.authorise(db, iq.Turn(A, 9, "a"), query, now=NOW, policy=POLICY)
        with pytest.raises(iq.OutboundRefused, match="^private_session$"):
            iq.authorise(db, iq.Turn(B, 9, "b"), query, now=NOW, policy=POLICY)
        rows = db.execute("SELECT session_id, label, typeof(session_id) FROM outbound_log")
        assert [tuple(row) for row in rows] == [(A, "public", "text"), (B, "private", "text")]
        notice = db.execute("SELECT session_id, typeof(session_id) FROM outbound_notice")
        assert [tuple(row) for row in notice] == [(A, "text"), (B, "text")]
        before = db.execute("SELECT count(*) FROM outbound_log").fetchone()[0]
        caplog.clear()
        with caplog.at_level(logging.WARNING), pytest.raises(iq.OutboundRefused) as missing:
            iq.authorise(db, iq.Turn(E, 9, "e"), query, now=NOW, policy=POLICY)
        assert missing.value.code == "no_session"
        assert db.execute("SELECT count(*) FROM outbound_log").fetchone()[0] == before
        (record,) = caplog.records
        assert (record.levelname, record.getMessage()) == ("WARNING", f"no_session {E}")


def test_memory_written_in_an_all_digit_session_keeps_that_session() -> None:
    first = memory.SessionWriter(1, A)
    other = memory.SessionWriter(1, B)
    source = _carried(1)
    with iq_db() as db:
        add_session(db, A, owner_id=1, label="public")
        add_session(db, B, owner_id=2, label="private")
        db.commit()
        row = memory.add(db, first, "Example P", now=NOW)
        assert row.written_in_session == A
        assert row.label == "public"
        saved = db.execute("SELECT written_in_session, typeof(written_in_session) FROM memory_revs")
        assert [tuple(r) for r in saved] == [(A, "text")]
        with pytest.raises(memory.Missing):
            memory.add(db, other, "Example Q", now=NOW)
        assert db.execute("SELECT count(*) FROM memory_revs").fetchone()[0] == 1
        with db:
            carry.carry(db, carry.Holder("session", B), (source,), now=NOW)
        loaded = memory.load(db, 1, carry.Holder("session", A), now=LATER)
        assert loaded.rows == (row,)
        assert carry.carried(db, (carry.Holder("memory", row.id),)) == ()


def test_drafts_of_all_digit_sessions_stay_apart(tmp_path: Path) -> None:
    calls: list[Any] = []

    def folder_of(stored_in: str) -> Path:
        calls.append(stored_in)
        return tmp_path / stored_in

    with iq_db() as db:
        for value, label in ((A, "public"), (B, "private"), (sid(9), "public")):
            add_session(db, value, label=label)
        db.commit()
        mine = drafts.Place(db, folder_of, iq.Turn(A, None, "x"))
        theirs = drafts.Place(db, folder_of, iq.Turn(B, None, "x"))
        first = drafts.write(mine, drafts.NewDraft("a.md", b"one", "model"), now=NOW)
        second = drafts.write(theirs, drafts.NewDraft("a.md", b"two", "model"), now=NOW)
        assert drafts.read(mine, first.id)[1] == b"one"
        assert drafts.read(theirs, second.id)[1] == b"two"
        with pytest.raises(drafts.Missing):
            drafts.read(theirs, first.id)
        sql = "SELECT session_id, stored_in, typeof(session_id), typeof(stored_in) FROM drafts"
        assert [tuple(r) for r in db.execute(sql + " ORDER BY id")] == [
            (A, A, "text", "text"),
            (B, B, "text", "text"),
        ]
        assert set(calls) == {A, B}
        assert all(type(call) is str for call in calls)
        db.execute("BEGIN IMMEDIATE")
        assert drafts.copy_rows(db, A, sid(9), now=NOW) == 1
        db.commit()
        copied = db.execute("SELECT stored_in FROM drafts WHERE session_id = ?", (sid(9),))
        assert copied.fetchone()[0] == A


def test_folder_of_is_never_given_an_unvalidated_id(tmp_path: Path) -> None:
    calls: list[Any] = []

    def folder_of(stored_in: str) -> Path:
        calls.append(stored_in)
        return tmp_path / stored_in

    with iq_db() as db:
        add_session(db, A)
        db.commit()
        place = drafts.Place(db, folder_of, iq.Turn(A, None, "x"))
        db.execute("PRAGMA ignore_check_constraints = ON")
        db.execute(
            "INSERT INTO drafts (id, session_id, name, sha256, stored_in, label, origin, made_at)"
            " VALUES (1, ?, 'a.md', ?, '../x', 'public', 'model', ?)",
            (A, "0" * 64, NOW.isoformat()),
        )
        db.execute("PRAGMA ignore_check_constraints = OFF")
        with pytest.raises(drafts.DraftRefused, match="^damaged$"):
            drafts.read(place, 1)
        assert calls == []


def test_a_session_made_by_new_session_is_keyed_through_every_1b_table(tmp_path: Path) -> None:
    with iq_db() as db:
        made = chat.new_session(db, 1, "example", context_bytes=0, now=NOW)
        db.commit()
        key = made.id
        assert iq.is_session_id(key)
        iq.authorise(db, iq.Turn(key, 9, "n"), _query("web_search", SEARCH), now=NOW, policy=POLICY)
        carry.carry(db, carry.Holder("session", key), (_carried(1),), now=NOW)
        carry.close(db, key, None, now=NOW)
        db.commit()
        memory.add(db, memory.SessionWriter(1, key), "Example P", now=NOW)
        place = drafts.Place(db, lambda stored: tmp_path / stored, iq.Turn(key, None, "x"))
        drafts.write(place, drafts.NewDraft("a.md", b"one", "model"), now=NOW)
        _insert(db, "sec_files", _row("sec_files", "session_id", key))
        for table, column in COLUMNS:
            where = " WHERE holder_kind = 'session'" if table == "signal_carry" else ""
            sql = f"SELECT {column}, typeof({column}) FROM {table}{where}"
            value, kind = db.execute(sql).fetchone()
            assert (value, kind) == (key, "text"), (table, column)


def test_the_fixture_sessions_table_is_the_merged_one() -> None:
    statements = [sql for sql in DDL if sql.startswith("CREATE TABLE sessions (")]
    assert len(statements) == 1
    with closing(sqlite3.connect(":memory:")) as plain:
        plain.execute(statements[0])
        expected = plain.execute("SELECT sql FROM sqlite_master WHERE name = 'sessions'").fetchone()
    with iq_db() as db:
        found = db.execute("SELECT sql FROM sqlite_master WHERE name = 'sessions'").fetchone()
        assert tuple(found) == tuple(expected)
        info = {row["name"]: row["type"] for row in db.execute("PRAGMA table_info(sessions)")}
    assert info["id"] == "TEXT"
    assert {"generation", "context_bytes", "created_at"} <= set(info)
    assert sid(1) == "0" * 31 + "1"
    assert sid(10) == "0" * 31 + "a"
