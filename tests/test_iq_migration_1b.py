"""The install of slice 1b's tables through the shared installer (PR 1b-1m)."""

import hashlib
import logging
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import chat, chat_store, install, schema_1b
from deploy_workflow.iq.store import FILE, NewInput, Store, StoreRefused

_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")
_NOW = datetime(2025, 10, 2, 9, tzinfo=UTC)
EIGHT = frozenset(
    {
        "outbound_log",
        "outbound_notice",
        "signal_carry",
        "signal_closed",
        "memory_revs",
        "sec_files",
        "mcp_servers",
        "drafts",
    }
)
DIGEST = "5295ccd97a97a1486c478808eb4798b7038c440a86454b1efdc004ec3c6e41be"
VERSION_KEY = "iq1b_schema_version"
HASH_KEY = "iq1b_schema_sha256"
BACKUP = "iq.db.before-iq1b-1"
CHAT_BACKUP = "iq.db.before-chat-1"
_ECHO = "Spoke to management"


def _folder(tmp_path: Path, name: str = "f") -> Path:
    folder = tmp_path / name
    folder.mkdir(mode=0o700)
    folder.chmod(0o700)
    return folder


def _fresh(tmp_path: Path, name: str = "f") -> Path:
    """Slice 0 and the chat schema, no 1b table."""
    folder = _folder(tmp_path, name)
    Store(folder)
    chat_store.ChatStore(folder)
    return folder


def _seeded(tmp_path: Path, name: str = "f") -> tuple[Path, str]:
    """A note, a run mark and one private session, through the stores' own functions."""
    folder = _folder(tmp_path, name)
    store = Store(folder)
    store.add(
        "id:xp",
        NewInput("note", 1, _ECHO, "P1", "2025-06-30", "p1", "public", "public"),
        now=_NOW,
    )
    store.add_run_mark(
        "Q1", 2, run_as_of="2025-09-30", run_digest="q1", run_case_kind="private", now=_NOW
    )
    with chat_store.ChatStore(folder).write() as db:
        made = chat.new_session(db, 1, "model-x", context_bytes=0, label="private", now=_NOW)
    return folder, made.id


def _install(folder: Path) -> None:
    install.ensure(folder, schema_1b.FAMILY)


def _read(live: Path):
    return closing(_REAL_CONNECT(f"{live.as_uri()}?mode=ro", uri=True))


def _rows(live: Path, where: str = "1", parameters=()) -> dict:
    with _read(live) as db:
        return {
            (kind, name): (table, text)
            for kind, name, table, text in db.execute(
                f"SELECT type, name, tbl_name, sql FROM sqlite_master WHERE {where}", parameters
            )
        }


def _in_eight(live: Path) -> dict:
    marks = ", ".join("?" * len(EIGHT))
    return _rows(live, f"tbl_name IN ({marks})", tuple(sorted(EIGHT)))


def _outside_eight(live: Path) -> dict:
    marks = ", ".join("?" * len(EIGHT))
    return _rows(live, f"tbl_name NOT IN ({marks})", tuple(sorted(EIGHT)))


def _meta(live: Path) -> dict:
    with _read(live) as db:
        return dict(db.execute("SELECT key, value FROM meta"))


def _digests(path: Path) -> dict:
    with _read(path) as db:
        return install.table_digests(db)


def _sql(live: Path, *statements: str) -> None:
    with closing(_REAL_CONNECT(live)) as db, db:
        for statement in statements:
            db.execute(statement)


def _held(folder: Path, *named: str) -> dict:
    """Inode and bytes of `iq.db` and each named file, the WAL's bytes, and the 1b backup names."""
    held = {}
    for path in (folder / FILE, *(folder / name for name in named)):
        held[path.name] = (path.stat().st_ino, path.read_bytes())
    wal = folder / f"{FILE}-wal"
    held["wal"] = wal.read_bytes() if wal.exists() else None
    held["backups"] = sorted(
        entry.name
        for entry in folder.iterdir()
        if entry.name.startswith((f"{FILE}.before-iq1b-", f".{FILE}.before-iq1b-"))
    )
    return held


def _writes(seen: list[str]) -> list[str]:
    return [s for s in seen if s.lstrip().upper().startswith(_WRITES) or "IMMEDIATE" in s]


def _trace(monkeypatch) -> list[str]:
    seen: list[str] = []

    def connect(*args, **kwargs):
        db = _REAL_CONNECT(*args, **kwargs)
        db.set_trace_callback(seen.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return seen


def _refused(folder: Path, reason: str) -> None:
    existing = sorted(
        entry.name for entry in folder.iterdir() if entry.name.startswith(f"{FILE}.before-iq1b-")
    )
    before = _held(folder, *existing)
    with pytest.raises(StoreRefused) as caught:
        _install(folder)
    assert caught.value.reason == reason
    after = _held(folder, *existing)
    assert after[FILE] == before[FILE]
    for name in existing:
        assert after[name] == before[name]
    if before["wal"] is None:
        assert after["wal"] in (None, b"")
    else:
        assert after["wal"] == before["wal"]
    assert after["backups"] == before["backups"]


def test_migrated_tables_equal_create_all(tmp_path):
    folder, session_id = _seeded(tmp_path)
    live = folder / FILE
    _install(folder)
    with closing(sqlite3.connect(":memory:")) as db:
        schema_1b.create_all(db)
        expected = {
            (kind, name): (table, text)
            for kind, name, table, text in db.execute(
                "SELECT type, name, tbl_name, sql FROM sqlite_master"
            )
        }
    found = _in_eight(live)
    assert len(schema_1b.DDL) == 41
    assert found == expected
    kinds = [kind for kind, _ in found]
    assert (len(found), kinds.count("table"), kinds.count("index"), kinds.count("trigger")) == (
        47,
        8,
        7,
        32,
    )
    with closing(_REAL_CONNECT(live)) as db:
        insert = "INSERT INTO signal_closed (session_id, message_id, at) VALUES (?, NULL, ?)"
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            db.execute(insert, ("A" * 32, "2025-10-02T09:00:00Z"))
        db.execute(insert, (session_id, "2025-10-02T09:00:00Z"))
        db.commit()
        row = db.execute("SELECT session_id, typeof(session_id) FROM signal_closed").fetchall()
    assert row == [(session_id, "text")]


def test_a_differing_1b_object_is_refused_and_a_foreign_table_is_not(tmp_path, monkeypatch):
    cases = {
        "index": "CREATE INDEX drafts_extra ON drafts(id)",
        "trigger": (
            "CREATE TRIGGER outbound_log_extra BEFORE DELETE ON outbound_log"
            " BEGIN SELECT RAISE(ABORT, 'x'); END"
        ),
        "dropped": "DROP TRIGGER drafts_no_delete",
    }
    for name, statement in cases.items():
        folder = _fresh(tmp_path, name)
        _install(folder)
        _sql(folder / FILE, statement)
        _refused(folder, "not_this_build")
    folder = _fresh(tmp_path, "table")
    _sql(folder / FILE, "CREATE TABLE drafts (only_column TEXT)")
    _refused(folder, "not_this_build")
    assert not (folder / BACKUP).exists()
    folder = _fresh(tmp_path, "foreign")
    _install(folder)
    _sql(
        folder / FILE,
        "CREATE TABLE elsewhere (id INTEGER)",
        "CREATE INDEX elsewhere_by_id ON elsewhere(id)",
        "CREATE TRIGGER elsewhere_keep BEFORE DELETE ON elsewhere BEGIN SELECT 1; END",
    )
    seen = _trace(monkeypatch)
    _install(folder)
    assert _writes(seen) == []


def test_earlier_slices_schema_and_rows_are_kept(tmp_path):
    folder, session_id = _seeded(tmp_path)
    live = folder / FILE
    before_rows = _outside_eight(live)
    before_digests = _digests(live)
    before_meta = _meta(live)
    _install(folder)
    assert _outside_eight(live) == before_rows
    after_digests = _digests(live)
    kept = set(before_digests) - {"sqlite_master", "meta"}
    assert kept
    assert {key: after_digests[key] for key in kept} == {k: before_digests[k] for k in kept}
    assert _meta(live) == {**before_meta, VERSION_KEY: "1", HASH_KEY: DIGEST}
    with _read(live) as db:
        assert db.execute("SELECT text FROM inputs").fetchall() == [(_ECHO,)]
        assert db.execute("SELECT run_id FROM run_marks").fetchall() == [("Q1",)]
        assert db.execute("SELECT id, label FROM sessions").fetchall() == [(session_id, "private")]


def _fail_install(monkeypatch, *, after_last: bool) -> None:
    class FailingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=(), /):
            if not after_last and sql.startswith("CREATE TABLE outbound_log"):
                raise sqlite3.OperationalError("install failure")
            return super().execute(sql, parameters)

        def executemany(self, sql, parameters, /):
            cursor = super().executemany(sql, parameters)
            if after_last and sql.startswith("INSERT INTO meta"):
                meta = dict(self.execute("SELECT key, value FROM meta"))
                assert meta[VERSION_KEY] == "1"
                assert meta[HASH_KEY] == DIGEST
                raise sqlite3.OperationalError("install failure")
            return cursor

    def connect(*args, **kwargs):
        return _REAL_CONNECT(*args, factory=FailingConnection, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)


@pytest.mark.parametrize("after_last", [False, True])
def test_a_failed_migration_rolls_back_whole(tmp_path, monkeypatch, caplog, after_last):
    folder, _ = _seeded(tmp_path)
    live = folder / FILE
    before = _digests(live)
    _fail_install(monkeypatch, after_last=after_last)
    with caplog.at_level(logging.WARNING), pytest.raises(StoreError) as caught:
        _install(folder)
    assert not isinstance(caught.value, (StoreRefused, install.CopyFailed))
    assert _in_eight(live) == {}
    assert VERSION_KEY not in _meta(live)
    assert HASH_KEY not in _meta(live)
    assert _digests(live) == before
    backup = folder / BACKUP
    assert backup.is_file()
    assert _digests(backup) == before
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    message = warnings[0].getMessage()
    assert all(word in message for word in ("iq1b", "OperationalError", "None"))
    assert "iq.db" not in message
    assert str(folder) not in message
    with closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        other.execute("ROLLBACK")
    inode = backup.stat().st_ino
    monkeypatch.setattr(sqlite3, "connect", _REAL_CONNECT)
    _install(folder)
    assert set(_in_eight(live)) >= {("table", name) for name in EIGHT}
    assert backup.stat().st_ino == inode


def test_the_version_and_digest_are_recorded_under_1bs_own_keys(tmp_path):
    folder, _ = _seeded(tmp_path)
    live = folder / FILE
    before = _meta(live)
    _install(folder)
    meta = _meta(live)
    assert (meta[VERSION_KEY], meta[HASH_KEY]) == ("1", DIGEST)
    for key in ("schema_version", "schema_hash", "chat_schema_version", "chat_schema_sha256"):
        assert meta[key] == before[key]

    def sha(statements) -> str:
        return hashlib.sha256("\n".join(statements).encode()).hexdigest()

    assert sha(schema_1b.DDL) == DIGEST
    assert sha(schema_1b.TABLES[name] for name in schema_1b.TABLES) == DIGEST
    changed = (schema_1b.DDL[0].replace("CREATE", "CREATf", 1), *schema_1b.DDL[1:])
    assert sha(changed) != DIGEST
    family = schema_1b.FAMILY
    assert (family.name, family.version, family.version_key, family.hash_key) == (
        "iq1b",
        1,
        VERSION_KEY,
        HASH_KEY,
    )
    assert (family.backup, family.sha256) == (BACKUP, DIGEST)


def test_another_1b_version_or_digest_is_refused_and_kept(tmp_path):
    installed_cases = {
        "v2": (f"UPDATE meta SET value = '2' WHERE key = '{VERSION_KEY}'", "unknown_version"),
        "v0": (f"UPDATE meta SET value = '0' WHERE key = '{VERSION_KEY}'", "unknown_version"),
        "other": (f"UPDATE meta SET value = 'other' WHERE key = '{HASH_KEY}'", "not_this_build"),
        "gone": (f"DELETE FROM meta WHERE key = '{HASH_KEY}'", "not_this_build"),
    }
    for name, (statement, reason) in installed_cases.items():
        folder = _fresh(tmp_path, name)
        _install(folder)
        _sql(folder / FILE, statement)
        _refused(folder, reason)
    for value, reason in (("1", "not_this_build"), ("2", "unknown_version")):
        folder = _fresh(tmp_path, f"bare{value}")
        _sql(folder / FILE, f"INSERT INTO meta (key, value) VALUES ('{VERSION_KEY}', '{value}')")
        _refused(folder, reason)


def test_a_reopened_migrated_store_equals_a_fresh_install(tmp_path, monkeypatch):
    folder, _ = _seeded(tmp_path, "a")
    live = folder / FILE
    _install(folder)
    held = _held(folder, BACKUP, CHAT_BACKUP)
    seen = _trace(monkeypatch)
    Store(folder)
    chat_store.ChatStore(folder)
    _install(folder)
    assert _writes(seen) == []
    monkeypatch.setattr(sqlite3, "connect", _REAL_CONNECT)
    assert _held(folder, BACKUP, CHAT_BACKUP)[BACKUP] == held[BACKUP]
    assert _held(folder, BACKUP, CHAT_BACKUP)[CHAT_BACKUP] == held[CHAT_BACKUP]
    other = _fresh(tmp_path, "b")
    _install(other)
    assert _rows(live) == _rows(other / FILE)
    keys = {VERSION_KEY, HASH_KEY}
    assert {k: v for k, v in _meta(live).items() if k in keys} == {
        k: v for k, v in _meta(other / FILE).items() if k in keys
    }
    for path in (live, other / FILE):
        with _read(path) as db:
            for table in sorted(EIGHT):
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)
    (folder / BACKUP).unlink()
    seen = _trace(monkeypatch)
    _install(folder)
    assert _writes(seen) == []
    assert not (folder / BACKUP).exists()


def _copy_refused(tmp_path, monkeypatch) -> None:
    folder = _fresh(tmp_path, "two")
    live = folder / FILE

    raised = install.CopyFailed("the copy failed")

    def refusing(path, name):
        raise raised

    monkeypatch.setattr(install, "verified_copy", refusing)
    with pytest.raises(install.CopyFailed) as caught:
        _install(folder)
    assert caught.value is raised
    assert _in_eight(live) == {}
    assert VERSION_KEY not in _meta(live)
    assert HASH_KEY not in _meta(live)
    with closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as other:
        other.execute("BEGIN IMMEDIATE")
        other.execute("ROLLBACK")


def _stale_backup_retaken(tmp_path, caplog) -> None:
    folder = _fresh(tmp_path, "three")
    live = folder / FILE
    install.verified_copy(live, BACKUP)
    _sql(live, "UPDATE meta SET value = 'x' WHERE key = 'chat_schema_sha256'")
    backup = folder / BACKUP
    stale = _digests(backup)
    expected = _digests(live)
    assert stale != expected
    caplog.clear()
    _install(folder)
    assert len(_in_eight(live)) == 47
    meta = _meta(live)
    assert meta[VERSION_KEY] == "1"
    assert meta[HASH_KEY] == DIGEST
    assert _digests(backup) == expected
    assert _digests(backup) != stale
    assert _meta(backup)["chat_schema_sha256"] == "x"
    assert _in_eight(backup) == {}
    assert VERSION_KEY not in _meta(backup)
    assert HASH_KEY not in _meta(backup)
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]


def test_migration_is_forward_only_and_backed_up(tmp_path, monkeypatch, caplog):
    prefixes = ("CREATE TABLE ", "CREATE UNIQUE INDEX ", "CREATE TRIGGER ")
    assert all(statement.startswith(prefixes) for statement in schema_1b.DDL)
    assert [sum(s.startswith(p) for s in schema_1b.DDL) for p in prefixes] == [8, 1, 32]

    folder, _ = _seeded(tmp_path, "one")
    live = folder / FILE
    before = _digests(live)
    chat_held = _held(folder, CHAT_BACKUP)[CHAT_BACKUP]
    real = install.verified_copy
    calls = []
    seen = _trace(monkeypatch)

    def wrapper(path, name):
        calls.append((path, name))
        assert "BEGIN IMMEDIATE" in seen
        assert not any(s.lstrip().upper().startswith(("CREATE", "INSERT")) for s in seen)
        assert not {t for (kind, t) in _rows(live) if kind == "table"} & EIGHT
        with (
            closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as other,
            pytest.raises(sqlite3.OperationalError, match="database is locked"),
        ):
            other.execute("BEGIN IMMEDIATE")
        return real(path, name)

    monkeypatch.setattr(install, "verified_copy", wrapper)
    _install(folder)
    assert calls == [(live, BACKUP)]
    backup = folder / BACKUP
    assert backup.stat().st_mode & 0o777 == 0o600
    assert not any(Path(f"{backup}{end}").exists() for end in ("-wal", "-shm", "-journal"))
    with _read(backup) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert db.execute("SELECT label FROM sessions").fetchall() == [("private",)]
    assert _digests(backup) == before
    assert not {name for (_, name) in _in_eight(backup)}
    assert VERSION_KEY not in _meta(backup)
    assert HASH_KEY not in _meta(backup)
    assert _held(folder, CHAT_BACKUP)[CHAT_BACKUP] == chat_held

    monkeypatch.undo()
    _copy_refused(tmp_path, monkeypatch)
    monkeypatch.undo()
    _stale_backup_retaken(tmp_path, caplog)


def test_two_openers_migrate_once(tmp_path):
    for number in range(100):
        folder = _fresh(tmp_path, f"round{number}")
        barrier = threading.Barrier(2)

        def opener(folder=folder, barrier=barrier) -> None:
            barrier.wait()
            _install(folder)

        with ThreadPoolExecutor(2) as pool:
            for future in [pool.submit(opener), pool.submit(opener)]:
                future.result()
        found = _in_eight(folder / FILE)
        assert len(found) == 47
        with _read(folder / FILE) as db:
            for key in (VERSION_KEY, HASH_KEY):
                assert db.execute("SELECT count(*) FROM meta WHERE key = ?", (key,)).fetchone() == (
                    1,
                )
        assert sorted(entry.name for entry in folder.iterdir() if "before-iq1b" in entry.name) == [
            BACKUP
        ]
