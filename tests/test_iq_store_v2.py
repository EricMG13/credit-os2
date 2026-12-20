"""Acceptance tests for IQ store version 2 migration and theme claim tables (Task 3-6a)."""

import hashlib
import importlib
import json
import logging
import os
import pkgutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from typing import cast

import pytest
from iq_install_fixtures import CHAT_SHA256, hand_install, hand_install_probe, probe

import deploy_workflow.iq as iq_pkg
from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq import chat_schema, chat_store, install, thesis
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.store import FILE, NewInput, Store, StoreRefused

_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")
_BACKUP = f"{FILE}.before-2"
_V1_HASH = "eb92096da15f3ffd90b1ebfbd612f3dcdbf32617470efeff64c041ebd6817fee"
_V1_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE topics (
    id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, rev INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('issuer', 'sector', 'industry', 'market'))
);
CREATE TABLE topic_moves (
    from_topic_id INTEGER NOT NULL REFERENCES topics(id),
    to_topic_id INTEGER NOT NULL REFERENCES topics(id),
    source_rev INTEGER NOT NULL, target_rev INTEGER, actor_id INTEGER NOT NULL,
    reason TEXT NOT NULL, at TEXT NOT NULL, input_ids TEXT NOT NULL
);
CREATE TABLE inputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, topic_id INTEGER NOT NULL REFERENCES topics(id),
    kind TEXT NOT NULL CHECK (kind IN ('recommendation', 'research', 'note', 'reviewed')),
    author_id INTEGER NOT NULL, text TEXT, grade TEXT, thesis_version_id INTEGER,
    run_id TEXT NOT NULL, run_as_of TEXT, run_digest TEXT NOT NULL, run_case_kind TEXT,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('published', 'replaced', 'withdrawn')),
    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,
    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT
);
CREATE INDEX inputs_by_topic ON inputs(topic_id);
CREATE UNIQUE INDEX one_review ON inputs(author_id, run_id)
    WHERE kind = 'reviewed' AND state = 'published';
CREATE TABLE run_marks (
    run_id TEXT NOT NULL, n INTEGER NOT NULL, author_id INTEGER NOT NULL,
    run_as_of TEXT, run_digest TEXT NOT NULL, run_case_kind TEXT,
    state TEXT NOT NULL CHECK (state IN ('published', 'withdrawn')),
    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,
    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT,
    PRIMARY KEY (run_id, n)
);
CREATE UNIQUE INDEX one_run_mark ON run_marks(run_id, author_id) WHERE state = 'published';
"""
_V1_STMTS = tuple(s.strip() for s in _V1_SCHEMA.strip().rstrip(";").split(";"))
_V2_INPUTS_SQL = """CREATE TABLE inputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT, topic_id INTEGER NOT NULL REFERENCES topics(id),
    kind TEXT NOT NULL CHECK (kind IN ('recommendation', 'research', 'note', 'reviewed')),
    author_id INTEGER NOT NULL, text TEXT, grade TEXT, thesis_version_id INTEGER,
    run_id TEXT, run_as_of TEXT, run_digest TEXT, run_case_kind TEXT,
    label TEXT NOT NULL CHECK (label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('published', 'replaced', 'withdrawn')),
    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,
    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT
)"""
_V1_MASTER_EXPECTED = {
    ("table", "meta", "meta", _V1_STMTS[0]),
    ("table", "topics", "topics", _V1_STMTS[1]),
    ("table", "topic_moves", "topic_moves", _V1_STMTS[2]),
    ("index", "inputs_by_topic", "inputs", _V1_STMTS[4]),
    ("index", "one_review", "inputs", _V1_STMTS[5]),
    ("table", "run_marks", "run_marks", _V1_STMTS[6]),
    ("index", "one_run_mark", "run_marks", _V1_STMTS[7]),
    ("index", "sqlite_autoindex_meta_1", "meta", None),
    ("index", "sqlite_autoindex_run_marks_1", "run_marks", None),
    ("index", "sqlite_autoindex_topics_1", "topics", None),
}
_SLICE_0_TABLES = frozenset(
    {"meta", "topics", "topic_moves", "inputs", "run_marks", "theme_claims", "theme_drawn"}
)
_V1_INPUT_ROWS = [
    tuple(r)
    for r in json.loads(
        '[[1,1,"note",1,"First note",null,null,"P1","2025-06-30","d1","public","public",'
        '"published","2025-10-02T09:00:00Z",1,null,null,null],[2,1,"note",2,"Second note",null,'
        'null,"P1","2025-06-30","d1","public","public","withdrawn","2025-10-02T09:01:00Z",2,2,'
        '"2025-10-02T09:02:00Z","stale"],[3,2,"reviewed",1,null,null,null,"P2","2025-07-31",'
        '"d2","private","private","published","2025-10-02T09:03:00Z",1,null,null,null]]'
    )
]
# Tripwire (S3C-23): explicit indexes/triggers added on theme_claims or theme_drawn.
_V2_THEME_OBJECTS: tuple[str, ...] = ()
assert hashlib.sha256(_V1_SCHEMA.encode()).hexdigest() == _V1_HASH


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    return tmp_path


def _ro(path: Path):
    return closing(_REAL_CONNECT(f"{path.as_uri()}?mode=ro", uri=True))


def _meta(path: Path) -> dict[str, str]:
    return dict(_ro_all(path, "SELECT key, value FROM meta"))


def _ro_all(path: Path, query: str, params=()):
    with _ro(path) as db:
        return db.execute(query, params).fetchall()


def _sql_write(path: Path, *statements: str) -> None:
    with closing(_REAL_CONNECT(path)) as db, db:
        for statement in statements:
            db.execute(statement)


def _digests(path: Path) -> dict[str, str]:
    with _ro(path) as db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _snap(live: Path, *backups: Path):
    wal = live.with_name(FILE + "-wal")
    files = {p: (p.stat().st_ino, p.read_bytes()) for p in (live, *backups) if p.exists()}
    return files, wal.read_bytes() if wal.exists() else b""


def _make_v1(folder: Path, *, with_wal: bool = False, with_elsewhere: bool = False) -> Path:
    folder.chmod(0o700)
    live = folder / FILE
    if os.name != "nt":
        os.close(os.open(live, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    stmts = [
        *_V1_STMTS,
        f"INSERT INTO meta VALUES ('schema_version', '1'), ('schema_hash', '{_V1_HASH}')",
        "INSERT INTO topics VALUES (1, 'id:p1', 1, 'issuer'), (2, 'id:p2', 1, 'issuer')",
        "INSERT INTO topic_moves VALUES (1, 2, 1, 1, 3, 'merge', '2025-10-02T09:04:00Z', '[1]')",
        "INSERT INTO run_marks VALUES ('Q1', 1, 2, '2025-09-30', 'q1', 'private',"
        " 'published', '2025-10-02T09:05:00Z', 1, NULL, NULL, NULL)",
    ]
    if with_elsewhere:
        stmts += [
            "CREATE TABLE elsewhere (id INTEGER PRIMARY KEY)",
            "CREATE TRIGGER elsewhere_keep BEFORE DELETE ON elsewhere"
            " BEGIN SELECT RAISE(ABORT, 'kept'); END",
            "INSERT INTO meta VALUES ('elsewhere_schema_version', '9')",
        ]
    with closing(_REAL_CONNECT(live)) as db:
        with db:
            for stmt in stmts:
                db.execute(stmt)
            db.executemany(
                "INSERT INTO inputs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", _V1_INPUT_ROWS
            )
        db.execute("PRAGMA journal_mode = WAL")
    if with_wal:
        with closing(_REAL_CONNECT(live)) as db:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
            with db:
                db.execute("INSERT INTO meta VALUES ('wal_note', 'z')")
    return live


def _trace(monkeypatch, timeout=None):
    seen = []

    def connect(*args, **kwargs):
        if timeout is not None:
            kwargs["timeout"] = timeout
        db = _REAL_CONNECT(*args, **kwargs)
        db.set_trace_callback(seen.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", connect)
    return seen


def _writes(seen):
    return [s for s in seen if s.lstrip().upper().startswith(_WRITES) or "IMMEDIATE" in s]


def _seed_extras(live: Path) -> None:
    hand_install(live, chat_schema.DDL, "chat", CHAT_SHA256)
    hand_install_probe(live)
    stmts = (
        "INSERT INTO meta VALUES ('chat_unkeyed_unattributed', '1'),"
        " ('elsewhere_schema_version', '9'), ('probe_unkeyed', 'x')",
        "INSERT INTO iq_settings VALUES (2, 1, 1, '2025-10-02T09:00:00Z')",
        "INSERT INTO probe_items (id, code) VALUES (1, 'P1')",
        "CREATE TABLE elsewhere (id INTEGER PRIMARY KEY, val TEXT)",
        "CREATE INDEX elsewhere_val ON elsewhere(val)",
        "CREATE TRIGGER elsewhere_keep BEFORE DELETE ON elsewhere"
        " BEGIN SELECT RAISE(ABORT, 'kept'); END",
        "CREATE TRIGGER elsewhere_touch_inputs AFTER INSERT ON elsewhere"
        " BEGIN UPDATE inputs SET text = text WHERE 0; END",
        "INSERT INTO elsewhere VALUES (1, 'ok')",
    )
    with closing(_REAL_CONNECT(live)) as db, db:
        for stmt in stmts:
            db.execute(stmt)
        thesis.create_tables(db)


def _discover_families():
    found, seen_ids = [], set()
    for info in pkgutil.iter_modules(iq_pkg.__path__, iq_pkg.__name__ + "."):
        if not info.ispkg:
            for value in vars(importlib.import_module(info.name)).values():
                if isinstance(value, install.Family) and id(value) not in seen_ids:
                    seen_ids.add(id(value))
                    found.append(value)
    return sorted(found, key=lambda fam: (fam.name, fam.version))


def _assert_refused_v1(folder: Path, live: Path, before) -> None:
    with pytest.raises(StoreRefused) as caught:
        Store(folder)
    assert caught.value.reason == "not_this_build"
    assert str(folder) not in str(caught.value) and FILE not in str(caught.value)
    assert _snap(live) == before and not [p for p in folder.iterdir() if "before-" in p.name]
    assert _meta(live)["schema_version"] == "1"


def test_r12_v1_to_v2_migration_and_idempotence(folder, monkeypatch):
    live, backup = _make_v1(folder), folder / _BACKUP
    before_digests = _digests(live)
    fresh = folder / "fresh" / FILE
    fresh.parent.mkdir(mode=0o700)
    Store(fresh.parent)
    assert not (fresh.parent / _BACKUP).exists()
    Store(folder)
    cols = (
        "SELECT name, \"notnull\" FROM pragma_table_info('inputs')"
        " WHERE name IN ('run_id', 'run_digest') ORDER BY name"
    )
    master_q = "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name != 'sqlite_sequence'"
    meta, new_meta = _meta(live), _meta(fresh)
    assert meta["schema_version"] == new_meta["schema_version"] == "2"
    assert meta["schema_hash"] == new_meta["schema_hash"] and iq_store._VERSION_1_HASH == _V1_HASH
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    migrated = set(_ro_all(live, master_q))
    assert migrated == set(_ro_all(fresh, master_q)) and _V1_MASTER_EXPECTED <= migrated
    sql_q = "SELECT sql FROM sqlite_master WHERE name = 'inputs'"
    assert _ro_all(live, sql_q)[0][0] == _V2_INPUTS_SQL
    assert _ro_all(live, cols) == _ro_all(fresh, cols) == [("run_digest", 0), ("run_id", 0)]
    assert backup.is_file() and (os.name == "nt" or backup.stat().st_mode & 0o777 == 0o600)
    assert not any(backup.with_name(backup.name + e).exists() for e in ("-wal", "-shm", "-journal"))
    assert _ro_all(backup, "PRAGMA journal_mode") == [("delete",)]
    assert _meta(backup)["schema_version"] == "1" and _digests(backup) == before_digests
    assert _ro_all(backup, cols) == [("run_digest", 1), ("run_id", 1)]
    inode, seen = backup.stat().st_ino, _trace(monkeypatch)
    Store(folder)
    assert _writes(seen) == [] and backup.stat().st_ino == inode


_S3C20_CASES = [
    (
        "CREATE TABLE theme_claims (id INT PRIMARY KEY)",
        "CREATE INDEX tc_idx ON theme_claims(id)",
        "CREATE TRIGGER tc_trg AFTER INSERT ON theme_claims BEGIN SELECT 1; END",
    ),
    ("CREATE TABLE Theme_Drawn (id INTEGER PRIMARY KEY)",),
    ("CREATE VIEW theme_drawn AS SELECT 1 AS id",),
    (
        "CREATE TABLE elsewhere (id INT PRIMARY KEY)",
        "CREATE INDEX theme_claims ON elsewhere(id)",
    ),
    (
        "CREATE TABLE elsewhere (id INT PRIMARY KEY)",
        "CREATE TRIGGER theme_drawn AFTER INSERT ON elsewhere BEGIN SELECT 1; END",
    ),
]


@pytest.mark.parametrize("statements", _S3C20_CASES, ids=["i", "ii", "iii", "iv", "v"])
def test_r12_s3c20_refuses_existing_theme_objects(folder, statements):
    live = _make_v1(folder)
    _sql_write(live, *statements)
    q_master = "SELECT type, name, tbl_name, sql FROM sqlite_master"
    names = {"theme_claims", "theme_drawn", "elsewhere", "tc_idx", "tc_trg"}
    added = {r for r in _ro_all(live, q_master) if r[1].lower() in names}
    _assert_refused_v1(folder, live, _snap(live))
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    assert added <= set(_ro_all(live, q_master))


def test_r12_s3c23_tripwire_no_theme_indexes_or_triggers(folder):
    Store(folder)
    rows = _ro_all(
        folder / FILE,
        "SELECT type, name, sql FROM sqlite_master"
        " WHERE lower(tbl_name) IN ('theme_claims', 'theme_drawn')",
    )
    assert {n.lower() for k, n, _ in rows if k == "table"} == {"theme_claims", "theme_drawn"}
    explicit = tuple(sorted(n for k, n, s in rows if k in ("index", "trigger") and s is not None))
    assert explicit == _V2_THEME_OBJECTS


@pytest.mark.parametrize("field", ["run_id", "run_digest"])
def test_r14_add_refuses_null_run_id_or_run_digest(folder, field):
    store = Store(folder)
    rid = cast(str, None) if field == "run_id" else "P1"
    dig = cast(str, None) if field == "run_digest" else "digest"
    new = NewInput("note", 1, "text", rid, None, dig, None, "public")
    with pytest.raises(ValueError) as caught:
        store.add("id:p", new, now=datetime(2025, 10, 2, 9, tzinfo=UTC))
    assert type(caught.value) is ValueError
    assert _ro_all(folder / FILE, "SELECT count(*) FROM topics") == [(0,)]
    assert _ro_all(folder / FILE, "SELECT count(*) FROM inputs") == [(0,)]


def _foreign_snapshot(live: Path):
    q = (
        "SELECT type, name, tbl_name, sql FROM sqlite_master"
        " WHERE name != 'sqlite_sequence' ORDER BY 1, 2"
    )
    master = [r for r in _ro_all(live, q) if r[2] not in _SLICE_0_TABLES]
    trg = _ro_all(live, "SELECT sql FROM sqlite_master WHERE name = 'elsewhere_touch_inputs'")[0][0]
    meta_rows = _ro_all(live, "SELECT key, value FROM meta ORDER BY 1")
    return master, trg, [r for r in meta_rows if r[0] not in ("schema_version", "schema_hash")]


def test_r46_preserves_families_creators_and_unknown_objects(folder):
    live = _make_v1(folder)
    _seed_extras(live)
    before_state = _foreign_snapshot(live)
    before_digests = {k: v for k, v in _digests(live).items() if k not in ("meta", "sqlite_master")}
    Store(folder)
    assert _foreign_snapshot(live) == before_state
    after_digests = _digests(live)
    assert all(after_digests[k] == v for k, v in before_digests.items())


@pytest.mark.parametrize(
    "bad_sql",
    [
        "CREATE TRIGGER inputs_watch AFTER INSERT ON inputs BEGIN SELECT 1; END",
        "CREATE INDEX inputs_extra ON inputs(rev)",
    ],
    ids=["trigger", "index"],
)
def test_r46_refuses_foreign_object_on_inputs(folder, bad_sql):
    live = _make_v1(folder)
    _seed_extras(live)
    _sql_write(live, bad_sql)
    _assert_refused_v1(folder, live, _snap(live))


def _inject_fault(monkeypatch, mode: str):
    armed = {"on": True}

    class Faulty(sqlite3.Connection):
        def execute(self, statement, *args):
            if armed["on"] and statement.startswith("CREATE TABLE theme_claims"):
                if mode == "b":
                    raise sqlite3.OperationalError("injected")
                if mode == "f1":
                    super().execute("DROP TRIGGER elsewhere_keep")
                    super().execute(
                        "CREATE TRIGGER elsewhere_keep BEFORE DELETE ON elsewhere"
                        " BEGIN SELECT RAISE(ABORT, 'tampered'); END"
                    )
                if mode == "f2":
                    super().execute(
                        "UPDATE main.meta SET value = '99' WHERE key = 'elsewhere_schema_version'"
                    )
            return super().execute(statement, *args)

        def executemany(self, statement, *args):
            result = super().executemany(statement, *args)
            if mode == "c" and armed["on"] and "meta" in statement:
                raise sqlite3.OperationalError("injected")
            return result

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: _REAL_CONNECT(*a, factory=Faulty, **k))
    return armed


def _assert_v1_preserved(live: Path, before_snap) -> None:
    assert _snap(live) == before_snap and _meta(live)["schema_version"] == "1"
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    q = "SELECT name FROM sqlite_master WHERE lower(name) IN ('theme_claims', 'theme_drawn')"
    assert not _ro_all(live, q)


def _assert_migration_failed(folder: Path, live: Path, before, caplog, *terms: str) -> None:
    caplog.clear()
    with pytest.raises(StoreError) as caught:
        Store(folder)
    assert type(caught.value) is StoreError
    assert str(caught.value) == "The IQ store could not be migrated."
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    msg = warnings[0]
    assert str(folder) not in msg and FILE not in msg and all(term in msg for term in terms)
    _assert_v1_preserved(live, before)


@pytest.mark.parametrize("with_wal", [False, True], ids=["no-wal", "with-wal"])
def test_r47_case_a_stale_backup(folder, with_wal, caplog):
    live = _make_v1(folder, with_wal=with_wal)
    backup = install.verified_copy(live, _BACKUP)
    _sql_write(backup, "UPDATE inputs SET text = 'Changed' WHERE id = 1")
    before_live, before_both = _snap(live), _snap(live, backup)
    caplog.clear()
    with pytest.raises(install.CopyFailed) as caught:
        Store(folder)
    assert not isinstance(caught.value, StoreRefused)
    assert str(caught.value) == "The IQ backup does not match the live store."
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert _snap(live, backup) == before_both
    _assert_v1_preserved(live, before_live)


@pytest.mark.parametrize("with_wal", [False, True], ids=["no-wal", "with-wal"])
@pytest.mark.parametrize("case", ["b", "c", "d", "f1", "f2"])
def test_r47_cases_b_to_f(folder, monkeypatch, caplog, with_wal, case):
    live = _make_v1(folder, with_wal=with_wal, with_elsewhere=case in ("f1", "f2"))
    before, live_digests, armed = _snap(live), _digests(live), {"on": True}
    if case == "d":
        real_td = install.table_digests

        def wrapped_td(db):
            res = real_td(db)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'theme_claims'").fetchone():
                res["inputs"] = "tampered"
            return res

        monkeypatch.setattr(install, "table_digests", wrapped_td)
    else:
        armed = _inject_fault(monkeypatch, case)
    terms = ("store", "OperationalError", "None") if case in ("b", "c") else ("store", "check")
    _assert_migration_failed(folder, live, before, caplog, *terms)
    backup = folder / _BACKUP
    assert backup.is_file() and _digests(backup) == live_digests
    if case in ("f1", "f2"):
        sql = _ro_all(live, "SELECT sql FROM sqlite_master WHERE name = 'elsewhere_keep'")[0][0]
        assert "kept" in sql and _meta(live)["elsewhere_schema_version"] == "9"
    if case == "b":
        inode = backup.stat().st_ino
        armed["on"] = False
        Store(folder)
        assert _meta(live)["schema_version"] == "2" and backup.stat().st_ino == inode


@pytest.mark.parametrize("with_wal", [False, True], ids=["no-wal", "with-wal"])
def test_r47_case_e_held_lock(folder, monkeypatch, caplog, with_wal):
    live = _make_v1(folder, with_wal=with_wal)
    before = _snap(live)
    outside = _REAL_CONNECT(live, isolation_level=None)
    outside.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
    outside.execute("BEGIN IMMEDIATE")
    try:
        with monkeypatch.context() as patch:
            _trace(patch, timeout=0)
            args = ("store", "OperationalError", "SQLITE_BUSY")
            _assert_migration_failed(folder, live, before, caplog, *args)
    finally:
        outside.execute("ROLLBACK")
        outside.close()
    assert not [p for p in folder.iterdir() if "before-" in p.name]
    with closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as check:
        check.execute("BEGIN IMMEDIATE")
        check.execute("ROLLBACK")


@pytest.mark.parametrize(
    "is_v2, stmt, reason",
    [
        (False, "UPDATE meta SET value = 'bad' WHERE key = 'schema_hash'", "unknown_version"),
        (False, "UPDATE meta SET value = '3' WHERE key = 'schema_version'", "unknown_version"),
        (True, "UPDATE meta SET value = 'bad' WHERE key = 'schema_hash'", "not_this_build"),
    ],
    ids=["v1-bad-hash", "v3", "v2-bad-hash"],
)
def test_r47_non_failure_refusals(folder, is_v2, stmt, reason):
    live = (Store(folder), folder / FILE)[1] if is_v2 else _make_v1(folder)
    _sql_write(live, stmt)
    before = _snap(live)
    with pytest.raises(StoreRefused) as caught:
        Store(folder)
    assert caught.value.reason == reason and _snap(live) == before
    assert not (folder / _BACKUP).exists()


def test_r76_verify_has_no_side_effects(folder):
    live = _make_v1(folder)
    hand_install_probe(live)
    before = _snap(live)
    with install.connect(live, "ro", preserve_wal=True) as db:
        db.execute("BEGIN")
        for fn, args, end in (
            (iq_store._verify, (db, live), None),
            (install.installed, (db, live, probe()), "has an unknown version."),
        ):
            with pytest.raises(StoreRefused) as caught:
                fn(*args)
            assert caught.value.reason == "unknown_version" and db.total_changes == 0
            if end:
                assert str(caught.value).endswith(end)
    assert _snap(live) == before and not (folder / _BACKUP).exists()
    bare = folder / "bare" / FILE
    bare.parent.mkdir(mode=0o700)
    bare.touch(mode=0o600)
    if os.name != "nt":
        bare.chmod(0o600)
    Store(folder)
    for path, expected in ((bare, False), (live, True)):
        snap_before = _snap(path)
        with install.connect(path, "ro", preserve_wal=True) as db:
            db.execute("BEGIN")
            assert iq_store._verify(db, path) is expected and db.total_changes == 0
        assert _snap(path) == snap_before


def _family_state(db: sqlite3.Connection, fam: install.Family):
    master = db.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master"
        " WHERE lower(name) IN (SELECT value FROM json_each(?))"
        " OR lower(tbl_name) IN (SELECT value FROM json_each(?)) ORDER BY type, name",
        (json.dumps(sorted(fam.names)), json.dumps(sorted(fam.tables))),
    ).fetchall()
    q_meta = "SELECT key, value FROM meta WHERE key IN (?, ?)"
    return master, dict(db.execute(q_meta, (fam.version_key, fam.hash_key)))


def test_r77_every_family_in_package_is_accepted_after_migration(folder, monkeypatch):
    families = _discover_families()
    assert families and chat_store.CHAT in families
    live = _make_v1(folder)
    with closing(_REAL_CONNECT(live)) as db, db:
        for fam in families:
            for stmt in fam.ddl:
                db.execute(stmt)
            keys = ((fam.version_key, str(fam.version)), (fam.hash_key, fam.sha256))
            db.executemany("INSERT INTO meta VALUES (?, ?)", keys)
    with _ro(live) as db:
        before_fam_state = {fam.name: _family_state(db, fam) for fam in families}
    Store(folder)
    seen = _trace(monkeypatch)
    for fam in families:
        install.ensure(folder, fam)
        assert not (folder / fam.backup).exists()
    chat_store.ChatStore(folder)
    assert _writes(seen) == []
    with _ro(live) as db:
        assert all(_family_state(db, fam) == before_fam_state[fam.name] for fam in families)


@pytest.mark.parametrize("table", ["theme_claims", "theme_drawn"])
def test_r78_family_cannot_use_theme_table_names(table):
    ddl = (f"CREATE TABLE {table} (id INTEGER PRIMARY KEY)",)
    with pytest.raises(ValueError):
        install.Family(name="badfam", version=1, ddl=ddl)


def _open_at_barrier(target: Path, gate: Barrier) -> Store:
    gate.wait()
    return Store(target)


def test_r79_copy_order_and_concurrent_openers(folder, monkeypatch):
    live, calls, real_copy, seen = _make_v1(folder), [], install.verified_copy, _trace(monkeypatch)

    def wrapped_copy(path: Path, backup_name: str) -> Path:
        calls.append((path, backup_name))
        assert "BEGIN IMMEDIATE" in list(seen)
        assert not [s for s in seen if s.lstrip().upper().startswith(_WRITES)]
        with (
            closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as second,
            pytest.raises(sqlite3.OperationalError, match="database is locked"),
        ):
            second.execute("BEGIN IMMEDIATE")
        return real_copy(path, backup_name)

    monkeypatch.setattr(install, "verified_copy", wrapped_copy)
    Store(folder)
    assert calls == [(live, _BACKUP)]
    monkeypatch.undo()
    for round_idx in range(20):
        sub = folder / f"race-{round_idx}"
        sub.mkdir(mode=0o700)
        sub_live, race_calls = _make_v1(sub), []
        with monkeypatch.context() as patch:
            def _count(p, b, out=race_calls):
                return out.append((p, b)) or real_copy(p, b)

            patch.setattr(install, "verified_copy", _count)
            barrier = Barrier(2, timeout=5)
            with ThreadPoolExecutor(max_workers=2) as pool:
                fs = [pool.submit(_open_at_barrier, sub, barrier) for _ in range(2)]
                results = [f.result(timeout=10) for f in fs]
        assert len(results) == 2 and all(isinstance(s, Store) for s in results)
        assert race_calls == [(sub_live, _BACKUP)]
        assert [p.name for p in sub.iterdir() if "before-" in p.name] == [_BACKUP]
        assert _meta(sub_live)["schema_version"] == "2"
        assert _ro_all(sub_live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
