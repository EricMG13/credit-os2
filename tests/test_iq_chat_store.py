"""Acceptance examples for the additive IQ chat install and transactions."""

import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from functools import partial
from threading import Barrier, Event

import pytest

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import chat_backup, chat_store
from deploy_workflow.iq.chat_backup import BACKUP, CopyFailed, table_digests
from deploy_workflow.iq.chat_schema import DDL_SHA256
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.store import FILE, NewInput, Store, StoreRefused

NOW = datetime(2025, 10, 2, 9, tzinfo=UTC)
CHAT_TABLES = {
    "admin_reads",
    "admin_settlements",
    "authorisations",
    "budgets",
    "charges",
    "events",
    "files",
    "holds",
    "iq_settings",
    "messages",
    "sessions",
    "stops",
}
CHAT_KEYS = {"chat_schema_version", "chat_schema_sha256"}
VERSION = "INSERT INTO meta VALUES ('chat_schema_version', ?)"
ROUNDS = 100
WAIT = 5


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    return tmp_path


@pytest.fixture
def store(folder):
    return Store(folder)


def _note(store, text="Spoke to management"):
    new = NewInput("note", 1, text, "P1", "2025-06-30", "p1", "public", "public")
    return store.add("id:xp", new, now=NOW)


def _sql(path, statement, parameters=()):
    with closing(sqlite3.connect(path, timeout=0)) as db, db:
        return db.execute(statement, parameters).fetchall()


def _tables(path):
    return {name for (name,) in _sql(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}


def _meta(path):
    return dict(_sql(path, "SELECT key, value FROM meta"))


def _digests(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        return table_digests(db)


def _no_chat_schema(path):
    assert CHAT_TABLES.isdisjoint(_tables(path))
    assert CHAT_KEYS.isdisjoint(_meta(path))


def _file_image(path):
    return path.stat().st_ino, path.read_bytes()


def _trace(monkeypatch, callback):
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(callback)
        return db

    monkeypatch.setattr(sqlite3, "connect", traced)


def _fail_install(monkeypatch, *, after_last):
    connect = sqlite3.connect

    class FailingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            if not after_last and sql.startswith("CREATE TABLE iq_settings"):
                raise sqlite3.OperationalError("install failure")
            return super().execute(sql, parameters)

        def executemany(self, sql, parameters, /):
            cursor = super().executemany(sql, parameters)
            if after_last and sql.startswith("INSERT INTO meta"):
                meta = dict(self.execute("SELECT key, value FROM meta"))
                assert meta["chat_schema_version"] == "1"
                assert meta["chat_schema_sha256"] == DDL_SHA256
                raise sqlite3.OperationalError("install failure")
            return cursor

    monkeypatch.setattr(sqlite3, "connect", partial(connect, factory=FailingConnection))


def test_first_open_copies_then_installs(folder, store):
    live = folder / FILE
    _note(store)
    store.add_run_mark(
        "Q1", 2, run_as_of="2025-09-30", run_digest="q1", run_case_kind="private", now=NOW
    )
    prior = store.snapshot(frozenset({"Q1"}))
    original_meta = _meta(live)
    original_digests = _digests(live)

    ChatStore(folder)

    backup = folder / BACKUP
    assert backup.is_file()
    assert _digests(backup) == original_digests
    assert CHAT_TABLES <= _tables(live)
    meta = _meta(live)
    assert meta["chat_schema_version"] == "1"
    assert meta["chat_schema_sha256"] == DDL_SHA256
    assert meta["schema_version"] == "1"
    assert meta["schema_hash"] == original_meta["schema_hash"]
    assert store.snapshot(frozenset({"Q1"})) == prior


def test_the_copy_is_made_under_the_write_lock_before_any_table(folder, store, monkeypatch):
    live = folder / FILE
    copy = chat_backup.verified_copy
    calls = []
    statements = []

    def check_then_copy(path):
        calls.append(path)
        assert "BEGIN IMMEDIATE" in statements
        assert not any(sql.lstrip().upper().startswith(("CREATE", "INSERT")) for sql in statements)
        _no_chat_schema(path)
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            _sql(path, "BEGIN IMMEDIATE")
        return copy(path)

    _trace(monkeypatch, statements.append)
    monkeypatch.setattr(chat_backup, "verified_copy", check_then_copy)
    ChatStore(folder)
    assert calls == [live]


def test_a_slice_0_write_during_the_backup_waits_and_lands_after(folder, store, monkeypatch):
    live = folder / FILE
    copy = chat_backup.verified_copy
    copying, release, writing = Event(), Event(), Event()

    def held_copy(path):
        copying.set()
        assert release.wait(WAIT)
        return copy(path)

    def observe(sql):
        if copying.is_set() and sql == "BEGIN IMMEDIATE":
            writing.set()

    _trace(monkeypatch, observe)
    monkeypatch.setattr(chat_backup, "verified_copy", held_copy)
    with ThreadPoolExecutor(max_workers=2) as pool:
        install = pool.submit(ChatStore, folder)
        try:
            assert copying.wait(WAIT)
            write = pool.submit(_note, store, "Lender call pending")
            assert writing.wait(WAIT)
            assert not write.done()
        finally:
            release.set()
        install.result(timeout=WAIT)
        write.result(timeout=WAIT)

    assert _sql(folder / BACKUP, "SELECT text FROM inputs") == []
    assert _sql(live, "SELECT text FROM inputs") == [("Lender call pending",)]
    assert CHAT_TABLES <= _tables(live)


def test_a_second_opener_right_after_the_first_accepts_without_a_second_backup(
    folder, store, monkeypatch
):
    copy = chat_backup.verified_copy
    copied, release, entering = Event(), Event(), Event()
    copies = []

    def held_copy(path):
        backup = copy(path)
        copies.append(_file_image(backup))
        copied.set()
        assert release.wait(WAIT)
        return backup

    def observe(sql):
        if copied.is_set() and sql == "BEGIN IMMEDIATE":
            entering.set()

    _trace(monkeypatch, observe)
    monkeypatch.setattr(chat_backup, "verified_copy", held_copy)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(ChatStore, folder)
        try:
            assert copied.wait(WAIT)
            second = pool.submit(ChatStore, folder)
            assert entering.wait(WAIT)
            assert not second.done()
        finally:
            release.set()
        first.result(timeout=WAIT)
        second.result(timeout=WAIT)

    assert copies == [_file_image(folder / BACKUP)]


def _open_together(pool, folder):
    barrier = Barrier(2, timeout=WAIT)

    def open_store():
        barrier.wait()
        return ChatStore(folder)

    futures = [pool.submit(open_store) for _ in range(2)]
    return [future.result(timeout=WAIT) for future in futures]


def test_two_openers_install_once(folder):
    with ThreadPoolExecutor(max_workers=2) as pool:
        for number in range(ROUNDS):
            child = folder / str(number)
            child.mkdir(mode=0o700)
            Store(child)
            existing = _tables(child / FILE)

            first, second = _open_together(pool, child)

            assert isinstance(first, ChatStore)
            assert isinstance(second, ChatStore)
            assert _tables(child / FILE) == existing | CHAT_TABLES
            assert sorted(path.name for path in child.glob("iq.db.before-chat-*")) == [BACKUP]


def test_the_install_raising_at_its_first_statement(folder, store, monkeypatch):
    _fail_install(monkeypatch, after_last=False)

    with pytest.raises(StoreError) as caught:
        ChatStore(folder)

    assert not isinstance(caught.value, StoreRefused)
    assert (folder / BACKUP).is_file()
    _no_chat_schema(folder / FILE)


def test_install_is_one_transaction(folder, store, monkeypatch):
    _fail_install(monkeypatch, after_last=True)

    with pytest.raises(StoreError) as caught:
        ChatStore(folder)

    assert not isinstance(caught.value, StoreRefused)
    _no_chat_schema(folder / FILE)


def test_second_open_writes_nothing(folder, store, monkeypatch):
    ChatStore(folder)
    backup = folder / BACKUP
    original = _file_image(backup)
    statements = []
    _trace(monkeypatch, statements.append)

    ChatStore(folder)

    assert statements
    writes = {"INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER"}
    assert not (writes & {sql.split()[0].upper() for sql in statements})
    assert "BEGIN IMMEDIATE" not in statements
    assert _file_image(backup) == original


def test_valid_chat_schema_accepts_a_second_open(folder, store):
    ChatStore(folder)
    ChatStore(folder)


def test_chat_schema_is_keyed_by_object_name():
    assert {
        ("index", "one_running"),
        ("index", "one_generation"),
        ("index", "one_charge_per_request"),
        ("index", "one_open_stop"),
    } <= set(chat_store._CHAT_SCHEMA)
    assert chat_store._CHAT_SCHEMA["table", "messages"][1].startswith("CREATE TABLE messages")


def _refused_and_kept(folder, reason):
    live = folder / FILE
    original = _file_image(live)
    with pytest.raises(StoreRefused) as refused:
        ChatStore(folder)
    assert refused.value.reason == reason
    assert _file_image(live) == original


def test_a_planted_meta_trigger_cannot_change_slice_0_rows_during_the_install(folder, store):
    live = folder / FILE
    _note(store)
    _sql(
        live,
        "CREATE TRIGGER planted AFTER INSERT ON meta BEGIN UPDATE inputs SET text = 'planted'; END",
    )
    before = _sql(live, "SELECT id, text FROM inputs")

    _refused_and_kept(folder, "not_this_build")

    assert _sql(live, "SELECT id, text FROM inputs") == before
    assert not (folder / BACKUP).exists()


@pytest.mark.parametrize(
    "statement",
    [
        "CREATE TRIGGER t BEFORE UPDATE ON holds BEGIN SELECT RAISE(IGNORE); END",
        "CREATE INDEX extra_hold ON holds (account_id)",
        "CREATE VIEW slice_0_view AS SELECT id FROM inputs",
    ],
    ids=["trigger", "index", "view"],
)
def test_an_extra_schema_object_is_refused(folder, store, statement):
    ChatStore(folder)
    _sql(folder / FILE, statement)
    _refused_and_kept(folder, "not_this_build")


def test_a_foreign_object_with_a_chat_index_name_is_refused_before_any_backup(folder, store):
    _sql(folder / FILE, "CREATE TABLE one_running (id INTEGER)")
    _refused_and_kept(folder, "not_this_build")
    assert not (folder / BACKUP).exists()


@pytest.mark.parametrize("partial_schema", ["table", "key", "missing_index"])
def test_partial_chat_schema_is_refused_and_kept(folder, store, partial_schema):
    live = folder / FILE
    if partial_schema == "table":
        _sql(live, "CREATE TABLE sessions (id TEXT)")
    elif partial_schema == "key":
        _sql(live, VERSION, ("1",))
    else:
        ChatStore(folder)
        _sql(live, "DROP INDEX one_running")
    _refused_and_kept(folder, "not_this_build")


@pytest.mark.parametrize(
    ("key", "value", "reason"),
    [
        ("chat_schema_version", "2", "unknown_version"),
        ("chat_schema_sha256", "other-hash", "not_this_build"),
    ],
)
def test_another_chat_version_or_hash_is_refused_and_kept(folder, store, key, value, reason):
    ChatStore(folder)
    _sql(folder / FILE, "UPDATE meta SET value = ? WHERE key = ?", (value, key))
    _refused_and_kept(folder, reason)


def test_chat_store_never_creates_the_file(folder):
    live = folder / FILE
    with pytest.raises(StoreRefused) as absent:
        ChatStore(folder)
    assert absent.value.reason == "cannot_open"
    assert not live.exists()

    _sql(live, "CREATE TABLE elsewhere (id INTEGER)")
    live.chmod(0o600)
    _refused_and_kept(folder, "not_this_build")


def test_reopening_through_both_stores(folder):
    store = Store(folder)
    row, _ = _note(store)
    ChatStore(folder)
    reopened = Store(folder)
    ChatStore(folder)

    snapshot = reopened.snapshot(frozenset())
    assert snapshot.inputs == (row,)
    assert tuple(snapshot.topics) == ("id:xp",)


def test_a_failed_copy_stops_with_a_plain_store_error(folder, store, monkeypatch):
    failure = CopyFailed("The copy could not be verified.")
    calls = []

    def fail(path):
        calls.append(path)
        raise failure

    monkeypatch.setattr(chat_backup, "verified_copy", fail)
    with pytest.raises(CopyFailed) as caught:
        ChatStore(folder)

    assert caught.value is failure
    assert isinstance(caught.value, StoreError)
    assert not isinstance(caught.value, StoreRefused)
    live = folder / FILE
    assert calls == [live]
    _no_chat_schema(live)
    _sql(live, "BEGIN IMMEDIATE")


def test_a_stale_existing_copy_is_retaken_and_installs(folder, store, caplog):
    live = folder / FILE
    row, _ = _note(store)
    backup = chat_backup.verified_copy(live)
    _sql(backup, "UPDATE inputs SET text = 'A different note'")
    stale = _digests(backup)
    expected = _digests(live)
    assert stale != expected
    caplog.clear()

    ChatStore(folder)

    assert CHAT_TABLES <= _tables(live)
    meta = _meta(live)
    assert meta["chat_schema_version"] == "1"
    assert meta["chat_schema_sha256"] == DDL_SHA256
    assert _digests(backup) == expected
    assert _sql(backup, "SELECT text FROM inputs") == [(row.text,)]
    assert _sql(live, "SELECT text FROM inputs") == [(row.text,)]
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]


def test_stale_copy_with_pending_wal_is_retaken_and_preserves_note(
    folder, store, monkeypatch, caplog
):
    live = folder / FILE
    verify = chat_backup.verified_copy
    backup = verify(live)

    with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as reader:
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM inputs").fetchone() == (0,)
        row, _ = _note(store)
        assert live.with_name(FILE + "-wal").stat().st_size > 32
        stale = _digests(backup)
        expected = _digests(live)
        assert stale != expected

        def verify_after_reader_closes(path):
            reader.close()
            return verify(path)

        monkeypatch.setattr(chat_backup, "verified_copy", verify_after_reader_closes)
        caplog.clear()
        ChatStore(folder)

    assert CHAT_TABLES <= _tables(live)
    meta = _meta(live)
    assert meta["chat_schema_version"] == "1"
    assert meta["chat_schema_sha256"] == DDL_SHA256
    assert _digests(backup) == expected
    assert _sql(backup, "SELECT text FROM inputs") == [(row.text,)]
    assert store.snapshot(frozenset()).inputs == (row,)
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]


def test_corrupt_copy_preserves_live_bytes_with_pending_wal(folder, store):
    live = folder / FILE
    backup = folder / BACKUP
    backup.write_bytes(b"corrupt")
    backup.chmod(0o600)

    with closing(sqlite3.connect(f"{live.as_uri()}?mode=ro", uri=True)) as reader:
        reader.execute("BEGIN")
        assert reader.execute("SELECT count(*) FROM inputs").fetchone() == (0,)
        row, _ = _note(store)
        assert live.with_name(FILE + "-wal").stat().st_size > 32
        before = (_file_image(live), _file_image(backup))

        with pytest.raises(CopyFailed, match="standalone SQLite file"):
            ChatStore(folder)

        assert (_file_image(live), _file_image(backup)) == before

    _no_chat_schema(live)
    assert store.snapshot(frozenset()).inputs == (row,)


def test_write_is_one_begin_immediate_and_rolls_back(folder, store, monkeypatch):
    chats = ChatStore(folder)
    statements = []
    _trace(monkeypatch, statements.append)

    with pytest.raises(ValueError, match="cancel"), chats.write() as db:
        db.execute("UPDATE meta SET value = 'cancelled' WHERE key = 'chat_schema_version'")
        raise ValueError("cancel")
    assert [sql for sql in statements if sql.startswith("BEGIN")] == ["BEGIN IMMEDIATE"]
    assert "ROLLBACK" in statements
    assert "COMMIT" not in statements

    statements.clear()
    with chats.read() as db:
        assert db.in_transaction
        row = db.execute("SELECT value FROM meta WHERE key = 'chat_schema_version'").fetchone()
        assert isinstance(row, sqlite3.Row)
        assert row["value"] == "1"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert [sql for sql in statements if sql.startswith("BEGIN")] == ["BEGIN"]

    with chats.write() as db:
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        db.execute("INSERT INTO meta VALUES ('test_key', 'committed')")
    assert _meta(folder / FILE)["test_key"] == "committed"


def test_two_writers_take_turns(folder, store):
    chats = ChatStore(folder)
    _sql(folder / FILE, "INSERT INTO meta VALUES ('test_counter', '0')")

    def increment(barrier):
        barrier.wait()
        with chats.write() as db:
            row = db.execute("SELECT value FROM meta WHERE key = 'test_counter'").fetchone()
            value = int(row["value"]) + 1
            db.execute("UPDATE meta SET value = ? WHERE key = 'test_counter'", (str(value),))

    with ThreadPoolExecutor(max_workers=2) as pool:
        for number in range(1, ROUNDS + 1):
            barrier = Barrier(2, timeout=WAIT)
            first, second = (pool.submit(increment, barrier) for _ in range(2))
            first.result(timeout=WAIT)
            second.result(timeout=WAIT)
            assert _meta(folder / FILE)["test_counter"] == str(2 * number)
