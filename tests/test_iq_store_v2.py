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
_V1_SCHEMA = (
    "\nCREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);\nCREATE TABLE topics (\n    "
    "id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, rev INTEGER NOT NULL,\n    kind TEXT NOT NU"
    "LL CHECK (kind IN ('issuer', 'sector', 'industry', 'market'))\n);\nCREATE TABLE topic_moves ("
    "\n    from_topic_id INTEGER NOT NULL REFERENCES topics(id),\n    to_topic_id INTEGER NOT NULL"
    " REFERENCES topics(id),\n    source_rev INTEGER NOT NULL, target_rev INTEGER, actor_id INTEGE"
    "R NOT NULL,\n    reason TEXT NOT NULL, at TEXT NOT NULL, input_ids TEXT NOT NULL\n);\nCREATE "
    "TABLE inputs (\n    id INTEGER PRIMARY KEY AUTOINCREMENT, topic_id INTEGER NOT NULL REFERENCE"
    "S topics(id),\n    kind TEXT NOT NULL CHECK (kind IN ('recommendation', 'research', 'note', '"
    "reviewed')),\n    author_id INTEGER NOT NULL, text TEXT, grade TEXT, thesis_version_id INTEGE"
    "R,\n    run_id TEXT NOT NULL, run_as_of TEXT, run_digest TEXT NOT NULL, run_case_kind TEXT,\n"
    "    label TEXT NOT NULL CHECK (label IN ('public', 'private')),\n    state TEXT NOT NULL CHEC"
    "K (state IN ('published', 'replaced', 'withdrawn')),\n    committed_at TEXT NOT NULL, rev INT"
    "EGER NOT NULL,\n    withdrawn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT\n);\nCREAT"
    "E INDEX inputs_by_topic ON inputs(topic_id);\nCREATE UNIQUE INDEX one_review ON inputs(author"
    "_id, run_id)\n    WHERE kind = 'reviewed' AND state = 'published';\nCREATE TABLE run_marks ("
    "\n    run_id TEXT NOT NULL, n INTEGER NOT NULL, author_id INTEGER NOT NULL,\n    run_as_of TE"
    "XT, run_digest TEXT NOT NULL, run_case_kind TEXT,\n    state TEXT NOT NULL CHECK (state IN ('"
    "published', 'withdrawn')),\n    committed_at TEXT NOT NULL, rev INTEGER NOT NULL,\n    withdr"
    "awn_by INTEGER, withdrawn_at TEXT, withdrawn_reason TEXT,\n    PRIMARY KEY (run_id, n)\n);\nC"
    "REATE UNIQUE INDEX one_run_mark ON run_marks(run_id, author_id) WHERE state = 'published';\n"
)
_V1_STMTS = tuple(s.strip() for s in _V1_SCHEMA.strip().rstrip(";").split(";"))
_V2_IN_0 = _V1_STMTS[3].replace("run_id TEXT NOT NULL", "run_id TEXT")
_V2_INPUTS_SQL = _V2_IN_0.replace("run_digest TEXT NOT NULL", "run_digest TEXT")
_T_V1 = ((0, "meta"), (1, "topics"), (2, "topic_moves"), (6, "run_marks"))
_V1_MASTER_EXPECTED = (
    {("table", n, n, _V1_STMTS[i]) for i, n in _T_V1}
    | {("index", n, "inputs", _V1_STMTS[i]) for i, n in ((4, "inputs_by_topic"), (5, "one_review"))}
    | {("index", "one_run_mark", "run_marks", _V1_STMTS[7])}
    | {("index", f"sqlite_autoindex_{t}_1", t, None) for t in ("meta", "run_marks", "topics")}
)
_SLICE_0 = frozenset(
    {"meta", "topics", "topic_moves", "inputs", "run_marks", "theme_claims", "theme_drawn"}
)
_V2_THEME_OBJECTS: tuple[str, ...] = ()
_EW_META = "INSERT INTO meta VALUES ('elsewhere_schema_version','9')"
_R1 = (1, 1, "note", 1, "First note", None, None, "P1", "2025-06-30", "d1", "public", "public")
_R2 = (2, 1, "note", 2, "Second note", None, None, "P1", "2025-06-30", "d1", "public", "public")
_R3 = (3, 2, "reviewed", 1, None, None, None, "P2", "2025-07-31", "d2", "private", "private")
_V1_INPUT_ROWS = [
    (*_R1, "published", "2025-10-02T09:00:00Z", 1, None, None, None),
    (*_R2, "withdrawn", "2025-10-02T09:01:00Z", 2, 2, "2025-10-02T09:02:00Z", "stale"),
    (*_R3, "published", "2025-10-02T09:03:00Z", 1, None, None, None),
]
_KEEP_TRIG = (
    "CREATE TRIGGER elsewhere_keep BEFORE DELETE ON elsewhere BEGIN SELECT RAISE(ABORT,'kept'); END"
)
assert hashlib.sha256(_V1_SCHEMA.encode()).hexdigest() == _V1_HASH == iq_store._VERSION_1_HASH


@pytest.fixture
def folder(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    return tmp_path


def _ro_all(path: Path, query: str, params=()):
    with closing(_REAL_CONNECT(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        return db.execute(query, params).fetchall()


def _meta(path: Path) -> dict[str, str]:
    return dict(_ro_all(path, "SELECT key, value FROM meta"))


def _sql_write(path: Path, *statements: str) -> None:
    with closing(_REAL_CONNECT(path)) as db, db:
        for statement in statements:
            db.execute(statement)


def _digests(path: Path) -> dict[str, str]:
    with closing(_REAL_CONNECT(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _snap(live: Path, *backups: Path):
    wal = live.with_name(FILE + "-wal")
    files = {p: (p.stat().st_ino, p.read_bytes()) for p in (live, *backups) if p.exists()}
    return files, wal.read_bytes() if wal.exists() else b""


def _touch_private(path: Path) -> Path:
    path.parent.mkdir(mode=0o700, exist_ok=True)
    path.parent.chmod(0o700)
    if os.name == "nt":
        path.touch()
    else:
        os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    return path


def _make_v1(folder: Path, *, with_wal=False, extra=(), seed="full", base=_V1_STMTS) -> Path:
    live = _touch_private(folder / FILE)
    meta = f"INSERT INTO meta(key,value) VALUES ('schema_version','1'),('schema_hash','{_V1_HASH}')"
    stmts = [*base, meta]
    if seed != "empty":
        rm = "'Q1',1,2,'2025-09-30','q1','private','published','2025-10-02T09:05:00Z',1"
        stmts.append("INSERT INTO topics VALUES (1,'id:p1',1,'issuer'),(2,'id:p2',1,'issuer')")
        stmts.append(f"INSERT INTO run_marks VALUES ({rm},NULL,NULL,NULL)")
    if seed == "full":
        stmts.append("INSERT INTO topic_moves VALUES (1,2,1,1,3,'m','2025-10-02','[1]')")
    with closing(_REAL_CONNECT(live)) as db:
        with db:
            for stmt in (*stmts, *extra):
                db.execute(stmt)
            if seed == "full":
                db.executemany(f"INSERT INTO inputs VALUES ({','.join('?' * 18)})", _V1_INPUT_ROWS)
        db.execute("PRAGMA journal_mode = WAL")
    if with_wal:
        with closing(_REAL_CONNECT(live)) as db, db:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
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
    t = "elsewhere_touch_inputs AFTER INSERT ON elsewhere"
    stmts = (
        "INSERT INTO meta VALUES ('chat_unkeyed_unattributed','1'),('probe_unkeyed','x')",
        _EW_META,
        "INSERT INTO iq_settings VALUES (2, 1, 1, '2025-10-02T09:00:00Z')",
        "INSERT INTO probe_items (id, code) VALUES (1, 'P1')",
        "CREATE TABLE elsewhere (id INTEGER PRIMARY KEY, val TEXT)",
        "CREATE INDEX elsewhere_val ON elsewhere(val)",
        _KEEP_TRIG,
        f"CREATE TRIGGER {t} BEGIN UPDATE inputs SET text=text WHERE 0; END",
        "CREATE TRIGGER inputs AFTER INSERT ON elsewhere BEGIN SELECT 1; END",
        "INSERT INTO elsewhere VALUES (1, 'ok')",
    )
    with closing(_REAL_CONNECT(live)) as db, db:
        for stmt in stmts:
            db.execute(stmt)
        thesis.create_tables(db)


def _assert_refused_v1(folder: Path, live: Path, before, monkeypatch=None) -> None:
    seen = _trace(monkeypatch) if monkeypatch is not None else []
    with pytest.raises(StoreRefused) as caught:
        Store(folder)
    assert caught.value.reason == "not_this_build" and _writes(seen) == []
    assert str(folder) not in str(caught.value) and FILE not in str(caught.value)
    assert _snap(live) == before and not [p for p in folder.iterdir() if "before-" in p.name]
    assert _meta(live)["schema_version"] == "1"


def test_r12_v1_to_v2_migration_and_idempotence(folder, monkeypatch):
    live, backup, fresh = _make_v1(folder), folder / _BACKUP, folder / "fresh"
    before_digests = _digests(live)
    fresh.mkdir(mode=0o700)
    Store(fresh)
    assert not (fresh / _BACKUP).exists()
    Store(folder)
    c = 'SELECT name, "notnull" FROM pragma_table_info'
    cols = f"{c}('inputs') WHERE name IN ('run_id','run_digest') ORDER BY name"
    mq = "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name != 'sqlite_sequence'"
    m = _meta(live)
    assert m == _meta(fresh / FILE) and m["schema_version"] == "2"
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    migrated = set(_ro_all(live, mq))
    assert migrated == set(_ro_all(fresh / FILE, mq)) and _V1_MASTER_EXPECTED <= migrated
    assert _ro_all(live, "SELECT sql FROM sqlite_master WHERE name='inputs'") == [(_V2_INPUTS_SQL,)]
    assert _ro_all(live, cols) == _ro_all(fresh / FILE, cols) == [("run_digest", 0), ("run_id", 0)]
    assert backup.is_file() and (os.name == "nt" or backup.stat().st_mode & 0o777 == 0o600)
    assert not any(backup.with_name(backup.name + e).exists() for e in ("-wal", "-shm", "-journal"))
    assert _ro_all(backup, "PRAGMA journal_mode") == [("delete",)]
    assert _meta(backup)["schema_version"] == "1" and _digests(backup) == before_digests
    assert _ro_all(backup, cols) == [("run_digest", 1), ("run_id", 1)]
    inode, seen = backup.stat().st_ino, _trace(monkeypatch)
    Store(folder)
    assert _writes(seen) == [] and backup.stat().st_ino == inode


@pytest.mark.parametrize("seed", ["empty", "marks"])
def test_r12_empty_v1_migrates_without_touching_sqlite_sequence(folder, seed):
    live = _make_v1(folder, seed=seed)
    assert _ro_all(live, "SELECT * FROM sqlite_sequence") == []
    Store(folder)
    assert _meta(live)["schema_version"] == "2" and (folder / _BACKUP).is_file()
    assert not _ro_all(live, "SELECT 1 FROM sqlite_sequence UNION ALL SELECT 1 FROM inputs")


_EW = "CREATE TABLE elsewhere (id INT PRIMARY KEY)"
_S3C20 = [
    (
        "CREATE TABLE theme_claims (id INT PRIMARY KEY)",
        "CREATE INDEX tc_idx ON theme_claims(id)",
        "CREATE TRIGGER tc_trg AFTER INSERT ON theme_claims BEGIN SELECT 1; END",
    ),
    ("CREATE TABLE Theme_Drawn (id INTEGER PRIMARY KEY)",),
    ("CREATE VIEW theme_drawn AS SELECT 1 AS id",),
    (_EW, "CREATE INDEX theme_claims ON elsewhere(id)"),
    (_EW, "CREATE TRIGGER theme_drawn AFTER INSERT ON elsewhere BEGIN SELECT 1; END"),
]


@pytest.mark.parametrize("statements", _S3C20)
def test_r12_s3c20_refuses_existing_theme_objects(folder, statements):
    live = _make_v1(folder)
    _sql_write(live, *statements)
    q = "SELECT type, name, tbl_name, sql FROM sqlite_master"
    names = {"theme_claims", "theme_drawn", "elsewhere", "tc_idx", "tc_trg"}
    added = {r for r in _ro_all(live, q) if r[1].lower() in names}
    _assert_refused_v1(folder, live, _snap(live))
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    assert added <= set(_ro_all(live, q))


def test_r12_s3c23_tripwire_no_theme_indexes_or_triggers(folder):
    Store(folder)
    w = "lower(tbl_name) IN ('theme_claims','theme_drawn')"
    rows = _ro_all(folder / FILE, f"SELECT type, name, sql FROM sqlite_master WHERE {w}")
    assert {n.lower() for k, n, _ in rows if k == "table"} == {"theme_claims", "theme_drawn"}
    explicit = tuple(sorted(n for k, n, s in rows if k in ("index", "trigger") and s))
    assert explicit == _V2_THEME_OBJECTS


@pytest.mark.parametrize("field", ["run_id", "run_digest"])
def test_r14_add_refuses_null_run_id_or_run_digest(folder, field):
    store = Store(folder)
    rid, dig = (cast(str, None), "digest") if field == "run_id" else ("P1", cast(str, None))
    new = NewInput("note", 1, "text", rid, None, dig, None, "public")
    with pytest.raises(ValueError) as caught:
        store.add("id:p", new, now=datetime(2025, 10, 2, 9, tzinfo=UTC))
    q = "SELECT (SELECT count(*) FROM topics), (SELECT count(*) FROM inputs)"
    assert type(caught.value) is ValueError and _ro_all(folder / FILE, q) == [(0, 0)]


def test_r46_preserves_families_creators_and_unknown_objects(folder):
    live = _make_v1(folder)
    _seed_extras(live)
    mq = "SELECT type, name, tbl_name, sql FROM sqlite_master WHERE name!='sqlite_sequence'"

    def snap():
        mr = _ro_all(live, "SELECT key, value FROM meta ORDER BY 1")
        trg = _ro_all(live, "SELECT sql FROM sqlite_master WHERE name='elsewhere_touch_inputs'")
        rows = sorted(r for r in _ro_all(live, mq) if r[2] not in _SLICE_0)
        return rows, trg[0][0], [r for r in mr if r[0] not in ("schema_version", "schema_hash")]

    before_state = snap()
    assert any(r[:3] == ("trigger", "inputs", "elsewhere") for r in before_state[0])
    before_dig = {k: v for k, v in _digests(live).items() if k not in ("meta", "sqlite_master")}
    with install.connect(live, "ro") as db:
        assert ("trigger", "inputs") in {(r[0], r[1]) for r in iq_store._preserved_state(db)[0]}
    Store(folder)
    assert snap() == before_state and before_dig.items() <= _digests(live).items()


_FOREIGN_SQL = [
    "CREATE TRIGGER inputs_watch AFTER INSERT ON inputs BEGIN SELECT 1; END",
    "CREATE INDEX inputs_extra ON inputs(rev)",
    "CREATE TRIGGER meta_watch AFTER UPDATE ON meta BEGIN SELECT 1; END",
    "CREATE INDEX meta_extra ON meta(value)",
]


@pytest.mark.parametrize("bad_sql", _FOREIGN_SQL)
def test_r46_refuses_foreign_object_on_inputs_or_meta(folder, monkeypatch, bad_sql):
    live = _make_v1(folder)
    _seed_extras(live)
    _sql_write(live, bad_sql)
    _assert_refused_v1(folder, live, _snap(live), monkeypatch)


@pytest.mark.parametrize("kind", ["swapped", "extra_col", "extra_meta", "no_idx", "virtual"])
def test_r46_refuses_tampered_v1_schema(folder, monkeypatch, kind):
    s = list(_V1_STMTS)
    patches = {
        "swapped": (3, "text TEXT, grade TEXT", "grade TEXT, text TEXT"),
        "extra_col": (3, "withdrawn_reason TEXT", "withdrawn_reason TEXT, x TEXT"),
        "extra_meta": (0, "value TEXT NOT NULL", "value TEXT NOT NULL, x TEXT"),
    }
    if kind in patches:
        idx, old, new = patches[kind]
        s[idx] = s[idx].replace(old, new)
    elif kind == "no_idx":
        s.pop(4)
    else:
        s[3:] = [f"CREATE VIRTUAL TABLE inputs USING fts5({iq_store._INPUT_COLS})", *s[6:]]
    live = _make_v1(folder, seed="empty", base=tuple(s))
    _assert_refused_v1(folder, live, _snap(live), monkeypatch)


def _inject_fault(monkeypatch, mode: str):
    armed = {"on": True}
    if mode == "d":
        real_td = install.table_digests

        def wrapped_td(db):
            res = real_td(db)
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='theme_claims'").fetchone():
                res["inputs"] = "tampered"
            return res

        monkeypatch.setattr(install, "table_digests", wrapped_td)
        return armed
    f1 = _KEEP_TRIG.replace("kept", "tampered")
    f2 = ("UPDATE main.meta SET value='99' WHERE key='elsewhere_schema_version'",)
    edits = {"f1": ("DROP TRIGGER elsewhere_keep", f1), "f2": f2}

    class Faulty(sqlite3.Connection):
        def execute(self, statement, *args):
            if armed["on"] and statement.startswith("CREATE TABLE theme_claims"):
                if mode == "b":
                    raise sqlite3.OperationalError("injected")
                for sql in edits.get(mode, ()):
                    super().execute(sql)
            return super().execute(statement, *args)

        def executemany(self, statement, *args):
            res = super().executemany(statement, *args)
            if mode == "c" and armed["on"] and "meta" in statement:
                raise sqlite3.OperationalError("injected")
            return res

    rc = _REAL_CONNECT
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **kw: rc(*a, factory=Faulty, **kw))
    return armed


def _assert_v1_preserved(live: Path, before_snap) -> None:
    assert _snap(live) == before_snap and _meta(live)["schema_version"] == "1"
    assert _ro_all(live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS
    q = "SELECT name FROM sqlite_master WHERE lower(name) IN ('theme_claims','theme_drawn')"
    assert not _ro_all(live, q)


def _assert_migration_failed(folder: Path, live: Path, before, caplog, *terms: str) -> None:
    caplog.clear()
    with pytest.raises(StoreError) as caught:
        Store(folder)
    assert type(caught.value) is StoreError
    assert str(caught.value) == "The IQ store could not be migrated."
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1 and str(folder) not in warnings[0] and FILE not in warnings[0]
    assert all(term in warnings[0] for term in terms)
    _assert_v1_preserved(live, before)


@pytest.mark.parametrize("with_wal", [False, True])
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


@pytest.mark.parametrize("with_wal", [False, True])
@pytest.mark.parametrize("case", ["b", "c", "d", "f1", "f2"])
def test_r47_cases_b_to_f(folder, monkeypatch, caplog, with_wal, case):
    extra = (_EW, _KEEP_TRIG, _EW_META) if case in ("f1", "f2") else ()
    live = _make_v1(folder, with_wal=with_wal, extra=extra)
    before, live_digests, armed = _snap(live), _digests(live), _inject_fault(monkeypatch, case)
    terms = ("store", "OperationalError", "None") if case in ("b", "c") else ("store", "check")
    _assert_migration_failed(folder, live, before, caplog, *terms)
    backup = folder / _BACKUP
    assert backup.is_file() and _digests(backup) == live_digests
    if case in ("f1", "f2"):
        sql = _ro_all(live, "SELECT sql FROM sqlite_master WHERE name='elsewhere_keep'")[0][0]
        assert "kept" in sql and _meta(live)["elsewhere_schema_version"] == "9"
    if case == "b":
        armed["on"], inode = False, backup.stat().st_ino
        Store(folder)
        assert _meta(live)["schema_version"] == "2" and backup.stat().st_ino == inode


@pytest.mark.parametrize("with_wal", [False, True])
def test_r47_case_e_held_lock(folder, monkeypatch, caplog, with_wal):
    live = _make_v1(folder, with_wal=with_wal)
    before = _snap(live)
    with closing(_REAL_CONNECT(live, isolation_level=None)) as outside:
        outside.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        outside.execute("BEGIN IMMEDIATE")
        try:
            with monkeypatch.context() as patch:
                _trace(patch, timeout=0)
                err = ("store", "OperationalError", "SQLITE_BUSY")
                _assert_migration_failed(folder, live, before, caplog, *err)
        finally:
            outside.execute("ROLLBACK")
    assert not [p for p in folder.iterdir() if "before-" in p.name]
    with closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as check:
        check.execute("BEGIN IMMEDIATE")
        check.execute("ROLLBACK")


def test_r47_readonly_v1_refused_before_backup(folder):
    if os.name == "nt" or os.geteuid() == 0:
        pytest.skip("requires POSIX non-root permissions")
    live = _make_v1(folder)
    before = _snap(live)
    live.chmod(0o400)
    try:
        with pytest.raises(StoreError) as caught:
            Store(folder)
        assert type(caught.value) is StoreError and not (folder / _BACKUP).exists()
    finally:
        live.chmod(0o600)
    assert _snap(live) == before and _meta(live)["schema_version"] == "1"


_NON_FAIL = [
    (False, "UPDATE meta SET value='bad' WHERE key='schema_hash'", "unknown_version"),
    (False, "UPDATE meta SET value='3' WHERE key='schema_version'", "unknown_version"),
    (True, "UPDATE meta SET value='bad' WHERE key='schema_hash'", "not_this_build"),
]


@pytest.mark.parametrize("is_v2, stmt, reason", _NON_FAIL)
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
        p, tail = probe(), "has an unknown version."
        checks = ((iq_store._verify, (db, live), None), (install.installed, (db, live, p), tail))
        for fn, args, end in checks:
            with pytest.raises(StoreRefused) as caught:
                fn(*args)
            assert caught.value.reason == "unknown_version" and db.total_changes == 0
            assert not end or str(caught.value).endswith(end)
    assert _snap(live) == before and not (folder / _BACKUP).exists()
    bare = _touch_private(folder / "bare" / FILE)
    Store(folder)
    for path, expected in ((bare, False), (live, True)):
        snap_before = _snap(path)
        with install.connect(path, "ro", preserve_wal=True) as db:
            db.execute("BEGIN")
            assert iq_store._verify(db, path) is expected and db.total_changes == 0
        assert _snap(path) == snap_before


def test_r77_every_family_in_package_is_accepted_after_migration(folder, monkeypatch):
    pkg = pkgutil.iter_modules(iq_pkg.__path__, iq_pkg.__name__ + ".")
    mods = [importlib.import_module(i.name) for i in pkg if not i.ispkg]
    raw_fams = {v for m in mods for v in vars(m).values() if isinstance(v, install.Family)}
    latest_by_name = {fam.name: fam for fam in sorted(raw_fams, key=lambda f: (f.name, f.version))}
    families = list(latest_by_name.values())
    assert families and chat_store.CHAT in families
    live = _make_v1(folder)
    with closing(_REAL_CONNECT(live)) as db, db:
        for fam in families:
            for stmt in fam.ddl:
                db.execute(stmt)
            keys = ((fam.version_key, str(fam.version)), (fam.hash_key, fam.sha256))
            db.executemany("INSERT INTO meta VALUES (?, ?)", keys)

    def fam_state(db: sqlite3.Connection, fam: install.Family):
        t = "SELECT value FROM json_each(?)"
        w = f"lower(name) IN ({t}) OR lower(tbl_name) IN ({t})"
        q = f"SELECT type, name, tbl_name, sql FROM sqlite_master WHERE {w} ORDER BY type, name"
        args = (json.dumps(sorted(fam.names)), json.dumps(sorted(fam.tables)))
        meta_k = (fam.version_key, fam.hash_key)
        rows = db.execute("SELECT key, value FROM meta WHERE key IN (?, ?)", meta_k)
        return db.execute(q, args).fetchall(), dict(rows)

    with install.connect(live, "ro") as db:
        before_fam = {fam.name: fam_state(db, fam) for fam in families}
    Store(folder)
    seen = _trace(monkeypatch)
    for fam in families:
        install.ensure(folder, fam)
        assert not (folder / fam.backup).exists()
    chat_store.ChatStore(folder)
    assert _writes(seen) == []
    with install.connect(live, "ro") as db:
        assert all(fam_state(db, fam) == before_fam[fam.name] for fam in families)


@pytest.mark.parametrize("table", ["theme_claims", "theme_drawn"])
def test_r78_family_cannot_use_theme_table_names(table):
    with pytest.raises(ValueError):
        install.Family(name="bad", version=1, ddl=(f"CREATE TABLE {table} (id INT PRIMARY KEY)",))


def test_r79_copy_order_and_concurrent_openers(folder, monkeypatch):
    live, calls, real_copy, seen = _make_v1(folder), [], install.verified_copy, _trace(monkeypatch)

    def wrapped_copy(path: Path, backup_name: str) -> Path:
        calls.append((path, backup_name))
        writes = [s for s in seen if s.lstrip().upper().startswith(_WRITES)]
        assert "BEGIN IMMEDIATE" in list(seen) and writes == ["DELETE FROM main.meta WHERE 0"]
        with (
            closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as second,
            pytest.raises(sqlite3.OperationalError, match="database is locked"),
        ):
            second.execute("BEGIN IMMEDIATE")
        return real_copy(path, backup_name)

    def _open(target: Path, gate: Barrier) -> Store:
        gate.wait()
        return Store(target)

    monkeypatch.setattr(install, "verified_copy", wrapped_copy)
    Store(folder)
    assert calls == [(live, _BACKUP)]
    monkeypatch.undo()
    race_calls: list[tuple[Path, str]] = []

    def fake_copy(p: Path, b: str) -> Path:
        race_calls.append((p, b))
        return real_copy(p, b)

    for round_idx in range(20):
        sub = folder / f"race-{round_idx}"
        race_calls.clear()
        sub_live, barrier = _make_v1(sub), Barrier(2, timeout=5)
        with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
            patch.setattr(install, "verified_copy", fake_copy)
            results = [f.result(10) for f in [pool.submit(_open, sub, barrier) for _ in (0, 1)]]
        assert len(results) == 2 and all(isinstance(s, Store) for s in results)
        assert race_calls == [(sub_live, _BACKUP)] and _meta(sub_live)["schema_version"] == "2"
        assert [p.name for p in sub.iterdir() if "before-" in p.name] == [_BACKUP]
        assert _ro_all(sub_live, "SELECT * FROM inputs ORDER BY id") == _V1_INPUT_ROWS


def test_store_init_preserves_uncheckpointed_wal_pages(folder):
    Store(folder)
    live = folder / FILE
    with install.connect(live, "ro", preserve_wal=True) as db:
        assert str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
    chat_store.ChatStore(folder)
    wal = folder / f"{FILE}-wal"
    assert wal.exists() and wal.stat().st_size > 0
    before = live.read_bytes()
    Store(folder)
    assert live.read_bytes() == before
    with install.connect(live, "ro", preserve_wal=True) as db:
        db.execute("BEGIN")
        assert install.installed(db, live, chat_store.CHAT)
        assert str(db.execute("PRAGMA journal_mode").fetchone()[0]).lower() == "wal"
