"""Slice 5's tables as an installer family (plan 2026-12-14-iq-slice-5, Task 10, rows B1 to B10).

Expected values are typed from the plan's answer key; none is taken from `install`, and B9's dump
is the test's own. B5 needs slice 1a's task 50 (`ChatStore` on the installer).
"""

import hashlib
import os
import shutil
import sqlite3
import stat
import sys
from contextlib import closing, contextmanager
from pathlib import Path

import pytest
from iq_install_fixtures import CHAT_SHA256, make_slice_0, sql

from deploy_workflow.iq.store import StoreRefused

_SHA = "c50776b4f0b2f7db2d263360f4d0ea6fde719e94000bf94850a4dbe91581f451"
_TABLES = (
    "monitors",
    "monitor_state",
    "observations",
    "alerts",
    "receipts",
    "covers",
    "cover_access",
)
_GUARDS = (
    *(f"{t}_keep_rows" for t in _TABLES),
    *(f"{t}_new_key" for t in _TABLES),
    "monitors_end_once",
    "monitor_state_advance",
    "observations_immutable",
    "alerts_immutable",
    "receipts_advance",
    "covers_end_once",
    "cover_access_immutable",
)
_INDEX = "alerts_one_no_data_per_gap"
_BACKUP = "iq.db.before-alerts-1"
_NTB, _UV = "not_this_build", "unknown_version"
_WRITERS = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")


@pytest.fixture
def live(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


def _cut(schema: str) -> tuple[str, ...]:
    """The test's own cut of the schema into statements, each as cut."""
    cut, statement = [], ""
    for line in schema.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            cut.append(statement)
            statement = ""
    return tuple(cut)


def _scratch_rows(schema: str) -> set[tuple[str, str, str, str | None]]:
    with closing(sqlite3.connect(":memory:")) as db:
        for statement in _cut(schema):
            db.execute(statement)
        return set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))


def _master(path: Path) -> set[tuple[str, str, str, str | None]]:
    with closing(sqlite3.connect(path)) as db:
        return set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))


def _meta(path: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as db:
        return sorted(db.execute("SELECT key, value FROM meta"))


def _dump(path: Path, *, skip: tuple[str, ...] = ()) -> dict[str, object]:
    """sqlite_master and, for each table, its rows in sorted order."""
    with closing(sqlite3.connect(path)) as db:
        out: dict[str, object] = {"master": sorted(db.execute("SELECT * FROM sqlite_master"))}
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        for name in sorted(set(names) - set(skip)):
            out[name] = sorted(db.execute(f'SELECT * FROM "{name}"'), key=repr)
        return out


def _file(path: Path) -> tuple[int, bytes] | None:
    if not path.exists():
        return None
    return path.stat().st_ino, path.read_bytes()


def _zero_timeout_lock(path: Path) -> None:
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ROLLBACK")


def _slice_5_objects(path: Path) -> list[str]:
    typed = {*_TABLES, *_GUARDS, _INDEX, "sqlite_autoindex_receipts_1"}
    return sorted(name for _, name, _, _ in _master(path) if name in typed)


def _wal_sql(live: Path, *statements: str) -> None:
    """The statements committed into `iq.db-wal`, which stays beside an untouched `iq.db`."""
    with closing(sqlite3.connect(live)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        with db:
            for statement in statements:
                db.execute(statement)


def _listing(folder: Path) -> list[str]:
    """The folder's file names, `iq.db-*` sidecars left out (`-shm` may legitimately appear)."""
    return sorted(n for n in os.listdir(folder) if not n.startswith("iq.db-"))


@contextmanager
def _traced(monkeypatch):
    """Every statement of every connection `sqlite3.connect` opens while active, copy included."""
    seen: list[str] = []
    real = sqlite3.connect

    def connect(*args, **kwargs):
        db = real(*args, **kwargs)
        db.set_trace_callback(seen.append)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", connect)
        yield seen


def _assert_writes_nothing(seen: list[str]) -> None:
    statements = [s.strip() for s in seen if s.strip()]
    assert statements
    assert not [s for s in statements if s.upper().startswith(_WRITERS)]
    assert not [s for s in statements if s.upper().startswith("BEGIN IMMEDIATE")]


def test_b1_the_family_is_the_schema_cut_into_29_statements():
    from deploy_workflow.iq import alerts_schema

    ddl, family = alerts_schema.DDL, alerts_schema.ALERTS
    own = _cut(alerts_schema.SCHEMA)
    assert len(ddl) == 29
    assert "".join(ddl) == alerts_schema.SCHEMA
    assert ddl == own
    heads = [s.lstrip() for s in ddl]
    assert sum(s.startswith("CREATE TABLE ") for s in heads) == 7
    assert sum(s.startswith("CREATE UNIQUE INDEX ") for s in heads) == 1
    assert sum(s.startswith("CREATE TRIGGER ") for s in heads) == 21
    assert family.name == "alerts"
    assert family.version == 1
    assert type(family.version) is int
    assert family.ddl == ddl
    assert family.backup == _BACKUP
    assert (family.version_key, family.hash_key) == (
        "alerts_schema_version",
        "alerts_schema_sha256",
    )
    assert family.sha256 == _SHA
    assert family.sha256 == hashlib.sha256("\n".join(own).encode()).hexdigest()
    assert family.tables == frozenset(_TABLES)
    assert family.names == frozenset({*_TABLES, *_GUARDS, _INDEX, "sqlite_autoindex_receipts_1"})
    assert len(family.names) == 30
    assert not any(name == "sqlite_sequence" for _, name in family.schema)


def test_b2_create_tables_runs_the_family_statements():
    from deploy_workflow.iq import alerts_schema

    seen: list[str] = []
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.set_trace_callback(seen.append)
        alerts_schema.create_tables(db)
        in_transaction = db.in_transaction
        db.set_trace_callback(None)
        rows = set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))
    traced = [s.strip() for s in seen if s.strip().startswith("CREATE ")]
    assert traced == [s.strip() for s in alerts_schema.DDL]
    assert len(traced) == 29
    assert in_transaction
    assert rows == _scratch_rows(alerts_schema.SCHEMA)


def test_b3_a_fresh_store_gets_the_tables_and_a_named_backup(live):
    from deploy_workflow.iq import alerts_schema, install

    family = alerts_schema.ALERTS
    folder = live.parent
    before_names = set(os.listdir(folder))
    before_dump = _dump(live)
    before_slice_0 = _dump(live, skip=("meta",))
    before_meta = _meta(live)
    install.ensure(folder, family)
    expected = _scratch_rows(alerts_schema.SCHEMA)
    names = {name for _, name, _, _ in expected}
    assert {row for row in _master(live) if row[1] in names} == expected
    assert len(names) == 30 + 1  # the thirty family names and sqlite_sequence
    assert _meta(live) == sorted(
        [
            *before_meta,
            ("alerts_schema_version", "1"),
            ("alerts_schema_sha256", _SHA),
        ]
    )
    after = _dump(live, skip=("meta",))
    for table in _TABLES:
        assert after[table] == []
    assert {k: v for k, v in after.items() if k not in _TABLES and k != "master"} == {
        k: v for k, v in before_slice_0.items() if k != "master"
    }
    # B9: the backup
    backup = folder / _BACKUP
    gained = {n for n in os.listdir(folder) if not n.startswith("iq.db-")} - before_names
    assert gained == {_BACKUP}
    if os.name != "nt":
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert not [n for n in os.listdir(folder) if n.startswith(f"{_BACKUP}-")]
    assert not [n for n in os.listdir(folder) if n.startswith(f".{_BACKUP}-")]
    assert not [n for n in os.listdir(folder) if n.startswith("iq.db.before-chat")]
    held = _dump(backup)
    assert not [t for t in held if t in _TABLES]
    assert not [row for row in _meta(backup) if row[0].startswith("alerts_")]
    assert held == before_dump


def test_b4_a_second_open_writes_nothing(live, monkeypatch):
    from deploy_workflow.iq import alerts_schema, install

    family = alerts_schema.ALERTS
    folder = live.parent
    install.ensure(folder, family)
    backup = folder / _BACKUP
    wal = Path(f"{live}-wal")

    def state():
        return _file(live), _file(wal), _file(backup)

    before = state()
    names_before = _listing(folder)
    with _traced(monkeypatch) as seen:
        install.ensure(folder, family)
    _assert_writes_nothing(seen)
    assert state() == before
    assert _listing(folder) == names_before
    backup.unlink()
    before_iq = (_file(live), _file(wal))
    names_before = _listing(folder)
    with _traced(monkeypatch) as seen:
        install.ensure(folder, family)
    _assert_writes_nothing(seen)
    assert _listing(folder) == names_before
    assert (_file(live), _file(wal)) == before_iq
    assert not backup.exists()


def _guard_missing(name: str):
    return lambda live: sql(live, f"DROP TRIGGER {name}")


_B6 = [pytest.param(_guard_missing(g), _NTB, id=f"drop-{g}") for g in _GUARDS] + [
    pytest.param(lambda live: sql(live, f"DROP INDEX {_INDEX}"), _NTB, id=f"drop-{_INDEX}")
]
# The two guards' original statements as the plan's answer key types them (as stored: no `;`).
_KEEP_ROWS = (
    "CREATE TRIGGER monitors_keep_rows BEFORE DELETE ON monitors\n"
    "BEGIN\n"
    "    SELECT RAISE(ABORT, 'Cannot delete monitors');\n"
    "END"
)
_IMMUTABLE = (
    "CREATE TRIGGER alerts_immutable BEFORE UPDATE ON alerts\n"
    "BEGIN\n"
    "    SELECT RAISE(ABORT, 'Cannot update alerts');\n"
    "END"
)
# Each tamper is its original with the row's one change and nothing else.
_KEEP_ROWS_WHEN = _KEEP_ROWS.replace("BEGIN", "WHEN 0\nBEGIN")
_IMMUTABLE_AFTER = _IMMUTABLE.replace("BEFORE UPDATE", "AFTER UPDATE")
_B7 = [
    pytest.param(
        lambda live: sql(live, "DROP TRIGGER monitors_keep_rows", _KEEP_ROWS_WHEN),
        _NTB,
        id="a-guard-made-again-with-when",
    ),
    pytest.param(
        lambda live: sql(live, "DROP TRIGGER alerts_immutable", _IMMUTABLE_AFTER),
        _NTB,
        id="b-guard-made-again-after-update",
    ),
    pytest.param(
        lambda live: sql(
            live, "CREATE TRIGGER alerts_extra AFTER INSERT ON alerts BEGIN SELECT 1; END"
        ),
        _NTB,
        id="c-extra-trigger",
    ),
    pytest.param(
        lambda live: sql(live, "CREATE INDEX receipts_extra ON receipts(state)"),
        _NTB,
        id="d-extra-index",
    ),
    pytest.param(
        lambda live: sql(
            live, f"UPDATE meta SET value = '{'0' * 64}' WHERE key = 'alerts_schema_sha256'"
        ),
        _NTB,
        id="e-other-hash",
    ),
    pytest.param(
        lambda live: sql(live, "UPDATE meta SET value = '2' WHERE key = 'alerts_schema_version'"),
        _UV,
        id="f-other-version",
    ),
    pytest.param(
        lambda live: sql(
            live, "CREATE TRIGGER meta_extra AFTER INSERT ON meta BEGIN SELECT 1; END"
        ),
        _NTB,
        id="g-trigger-on-meta",
    ),
]


def _never_installed(live: Path) -> None:
    from deploy_workflow.iq import alerts_schema

    with closing(sqlite3.connect(live)) as db:
        alerts_schema.create_tables(db)
        db.commit()


def _never_installed_in_wal(live: Path) -> None:
    """As `_never_installed`, but the tables stay in `iq.db-wal`."""
    from deploy_workflow.iq import alerts_schema

    with closing(sqlite3.connect(live)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        alerts_schema.create_tables(db)
        db.commit()


_H = pytest.param(_never_installed, _NTB, id="h-tables-and-no-key")


def _prepared(live: Path, tamper) -> bool:
    """Install (unless the case is B7 h), then tamper; True where a backup was made."""
    from deploy_workflow.iq import alerts_schema, install

    if tamper in (_never_installed, _never_installed_in_wal):
        tamper(live)
        return False
    install.ensure(live.parent, alerts_schema.ALERTS)
    tamper(live)
    return True


@pytest.mark.parametrize(("tamper", "reason"), _B6)
def test_b6_a_missing_guard_is_refused(live, tamper, reason):
    from deploy_workflow.iq import alerts_schema, install

    family = alerts_schema.ALERTS
    _prepared(live, tamper)
    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, family)
    assert caught.value.reason == reason


@pytest.mark.parametrize(("tamper", "reason"), [*_B7, _H])
def test_b7_a_changed_or_added_guard_is_refused(live, tamper, reason):
    from deploy_workflow.iq import alerts_schema, install

    family = alerts_schema.ALERTS
    _prepared(live, tamper)
    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, family)
    assert caught.value.reason == reason


def test_b7_each_tamper_is_its_original_with_the_one_change(live):
    from deploy_workflow.iq import alerts_schema, install

    install.ensure(live.parent, alerts_schema.ALERTS)
    stored = {name: text for _, name, _, text in _master(live)}
    assert stored["monitors_keep_rows"] == _KEEP_ROWS
    assert stored["alerts_immutable"] == _IMMUTABLE
    assert _KEEP_ROWS_WHEN.count("WHEN 0") == 1
    assert _IMMUTABLE_AFTER.count("AFTER") == 1
    assert _KEEP_ROWS_WHEN != _KEEP_ROWS
    assert _IMMUTABLE_AFTER != _IMMUTABLE


_B8 = [
    pytest.param(*case.values, with_wal, id=f"{case.id}-{'wal' if with_wal else 'no-wal'}")
    for with_wal in (False, True)
    for case in [*_B6, *_B7]
] + [
    pytest.param(_never_installed, _NTB, False, id="h-tables-and-no-key-no-wal"),
    pytest.param(_never_installed_in_wal, _NTB, True, id="h-tables-and-no-key-wal"),
]


@pytest.mark.parametrize(("tamper", "reason", "with_wal"), _B8)
def test_b8_a_refusal_writes_nothing_and_makes_no_backup(
    live, monkeypatch, tamper, reason, with_wal
):
    from deploy_workflow.iq import alerts_schema, install

    if with_wal:
        monkeypatch.setattr(sys.modules[__name__], "sql", _wal_sql)
    family = alerts_schema.ALERTS
    folder = live.parent
    had_backup = _prepared(live, tamper)
    wal, backup = Path(f"{live}-wal"), folder / _BACKUP
    live_before, wal_before, backup_before = _file(live), _file(wal), _file(backup)
    # Read from a copy: the last connection to close on `iq.db` checkpoints and removes its WAL.
    copy = live.parent / "before" / live.name
    copy.parent.mkdir()
    for suffix in ("", "-wal"):
        if Path(f"{live}{suffix}").exists():
            shutil.copy2(f"{live}{suffix}", f"{copy}{suffix}")
    master, meta, dump = _master(copy), _meta(copy), _dump(copy)
    with pytest.raises(StoreRefused) as caught:
        install.ensure(folder, family)
    assert caught.value.reason == reason
    wal_after = _file(wal)
    if with_wal:
        assert wal_before is not None
        assert wal_after == wal_before
    else:
        assert wal_before is None
        assert wal_after is not None
        assert wal_after[1] == b""
        assert Path(f"{live}-shm").exists()
    assert _file(live) == live_before
    if had_backup:
        assert _file(backup) == backup_before
    else:
        assert not [
            n
            for n in os.listdir(folder)
            if n.startswith(("iq.db.before-alerts", ".iq.db.before-alerts"))
        ]
    assert _master(live) == master
    assert _meta(live) == meta
    assert _dump(live) == dump
    _zero_timeout_lock(live)


def test_b10_a_backup_of_other_content_is_not_a_refusal(live, caplog):
    from deploy_workflow.iq import alerts_schema, install

    family = alerts_schema.ALERTS
    folder = live.parent
    backup = folder / _BACKUP
    backup.write_bytes(b"not a sqlite backup")
    backup.chmod(0o600)
    live_before, backup_before = _file(live), _file(backup)
    with pytest.raises(install.CopyFailed) as caught:
        install.ensure(folder, family)
    assert not isinstance(caught.value, StoreRefused)
    assert "standalone SQLite file" in str(caught.value)
    assert (_file(live), _file(backup)) == (live_before, backup_before)
    assert _slice_5_objects(live) == []
    assert not [row for row in _meta(live) if row[0].startswith("alerts_")]
    _zero_timeout_lock(live)

    backup.unlink()
    shutil.copy2(live, backup)
    with closing(sqlite3.connect(backup)) as db:
        # The copy of a WAL-mode file is WAL-mode: the header check would refuse it before the
        # content comparison, so the copy is made a standalone file first.
        assert db.execute("PRAGMA journal_mode = DELETE").fetchone()[0] == "delete"
    with closing(sqlite3.connect(backup)) as db, db:
        db.execute(
            "UPDATE meta SET value = value || 'x' WHERE rowid = (SELECT min(rowid) FROM meta)"
        )
    expected_dump = _dump(live)
    stale_meta = _meta(backup)
    assert stale_meta != _meta(live)
    caplog.clear()

    install.ensure(folder, family)

    assert _slice_5_objects(live) == sorted(
        [*_TABLES, *_GUARDS, _INDEX, "sqlite_autoindex_receipts_1"]
    )
    assert ("alerts_schema_version", "1") in _meta(live)
    assert ("alerts_schema_sha256", _SHA) in _meta(live)
    assert _dump(backup) == expected_dump
    assert _meta(backup) != stale_meta
    assert _slice_5_objects(backup) == []
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]
    _zero_timeout_lock(live)


_CHAT_TABLES = (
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
)
_CHAT_INDEXES = ("one_running", "one_generation", "one_charge_per_request", "one_open_stop")
_CHAT_NAMES = (*_CHAT_TABLES, *_CHAT_INDEXES)
_CHAT_PAIRS = [
    ("chat_schema_sha256", CHAT_SHA256),
    ("chat_schema_version", "1"),
]
_ALERTS_PAIRS = [
    ("alerts_schema_sha256", _SHA),
    ("alerts_schema_version", "1"),
]


def _names(path: Path) -> list[str]:
    """Every object name of the file's sqlite_master, as listed (so a repeat shows)."""
    with closing(sqlite3.connect(path)) as db:
        return [r[0] for r in db.execute("SELECT name FROM sqlite_master")]


def _other_backups(folder: Path, *known: str) -> list[str]:
    return [n for n in os.listdir(folder) if n.startswith("iq.db.before-") and n not in known]


def _pairs(path: Path, pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    keys = {k for k, _ in pairs}
    return [row for row in _meta(path) if row[0] in keys]


def _holds(path: Path, *, chat: bool, alerts: bool) -> None:
    """Which family's objects and meta pairs `path` holds, each object once when it holds it."""
    names = _names(path)
    for name in _CHAT_NAMES:
        assert names.count(name) == (1 if chat else 0), name
    assert _pairs(path, _CHAT_PAIRS) == (_CHAT_PAIRS if chat else [])
    wanted = {*_TABLES, *_GUARDS, _INDEX}
    assert sorted(n for n in names if n in wanted) == (sorted(wanted) if alerts else [])
    assert _pairs(path, _ALERTS_PAIRS) == (_ALERTS_PAIRS if alerts else [])


def test_b5_chat_first_or_alerts_first(tmp_path, monkeypatch):
    from deploy_workflow.iq import alerts_schema, chat_store, install

    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    family = alerts_schema.ALERTS
    chat_backup, alerts_backup = "iq.db.before-chat-1", _BACKUP

    def second_pair_writes_nothing(folder: Path, *tracked: Path):
        wal = folder / "iq.db-wal"
        before = ([_file(p) for p in tracked], _listing(folder))
        wal_before = wal.read_bytes() if wal.exists() else b""
        with _traced(monkeypatch) as seen:
            chat_store.ChatStore(folder)
            install.ensure(folder, family)
        _assert_writes_nothing(seen)
        assert ([_file(p) for p in tracked], _listing(folder)) == before
        assert (wal.read_bytes() if wal.exists() else b"") == wal_before

    # (a) the slice 0 file, chat, then slice 5
    one = tmp_path / "one"
    one.mkdir()
    live_a = make_slice_0(one)
    dump_a = _dump(live_a)
    chat_store.ChatStore(one)
    chat_kept = _file(one / chat_backup)
    assert _dump(one / chat_backup) == dump_a
    dump_chat = _dump(live_a)
    install.ensure(one, family)
    _holds(live_a, chat=True, alerts=True)
    assert _file(one / chat_backup) == chat_kept
    _holds(one / chat_backup, chat=False, alerts=False)
    _holds(one / alerts_backup, chat=True, alerts=False)
    assert _dump(one / alerts_backup) == dump_chat
    assert _other_backups(one, chat_backup, alerts_backup) == []
    second_pair_writes_nothing(one, live_a, one / chat_backup, one / alerts_backup)
    _holds(live_a, chat=True, alerts=True)

    # (b) the other order, on a second folder
    two = tmp_path / "two"
    two.mkdir()
    live_b = make_slice_0(two)
    dump_b = _dump(live_b)
    install.ensure(two, family)
    alerts_kept = _file(two / alerts_backup)
    assert _dump(two / alerts_backup) == dump_b
    dump_alerts = _dump(live_b)
    chat_store.ChatStore(two)
    _holds(live_b, chat=True, alerts=True)
    assert _file(two / alerts_backup) == alerts_kept
    _holds(two / alerts_backup, chat=False, alerts=False)
    _holds(two / chat_backup, chat=False, alerts=True)
    assert _dump(two / chat_backup) == dump_alerts
    assert _other_backups(two, chat_backup, alerts_backup) == []
    second_pair_writes_nothing(two, live_b, two / chat_backup, two / alerts_backup)
    _holds(live_b, chat=True, alerts=True)
