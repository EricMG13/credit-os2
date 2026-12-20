"""`ensure`: the order, two families at once, the failures (PR 1a-49b; spec INK-1 to INK-17)."""

import importlib
import os
import sqlite3
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import closing
from pathlib import Path

import pytest
from iq_install_fixtures import (
    OTHER_BACKUP,
    OTHER_HASH_KEY,
    OTHER_SHA256,
    OTHER_VERSION_KEY,
    PROBE_BACKUP,
    PROBE_HASH_KEY,
    PROBE_NAMES,
    PROBE_SHA256,
    PROBE_TABLES,
    PROBE_VERSION_KEY,
    hand_install_probe,
    make_slice_0,
    other,
    probe,
    sql,
)
from test_iq_install_family import _EXTRAS, _REFUSALS, _extras

from deploy_workflow.accounts.store import StoreError
from deploy_workflow.iq.store import FILE, StoreRefused

_REAL_CONNECT = sqlite3.connect
_WRITES = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")
_OTHER_TABLES = frozenset({"other_rows"})
_PROBE_KEYS = {PROBE_VERSION_KEY: "1", PROBE_HASH_KEY: PROBE_SHA256}
_OTHER_KEYS = {OTHER_VERSION_KEY: "1", OTHER_HASH_KEY: OTHER_SHA256}
_BOTH = (PROBE_TABLES | _OTHER_TABLES, {**_PROBE_KEYS, **_OTHER_KEYS})
_PRIOR = b"an operator's file, never opened"


@pytest.fixture
def install():
    return importlib.import_module("deploy_workflow.iq.install")


@pytest.fixture
def live(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


def _ro(path):
    return closing(_REAL_CONNECT(f"{path.as_uri()}?mode=ro", uri=True))


def _state(path):
    """(family tables, family keys) held by a file, read through a read-only connection."""
    with _ro(path) as db:
        tables = {
            name
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if name.startswith(("probe_", "other_"))
        }
        keys = dict(
            db.execute(
                "SELECT key, value FROM meta WHERE key GLOB 'probe_schema_*'"
                " OR key GLOB 'other_schema_*'"
            )
        )
    return tables, keys


def _bare(live):
    """No probe object and no probe key."""
    with _ro(live) as db:
        rows = db.execute(
            "SELECT name FROM sqlite_master WHERE name GLOB 'probe_*' OR tbl_name GLOB 'probe_*'"
        ).fetchall()
    assert rows == []
    assert _state(live) == (set(), {})


def _slice_0(path):
    with _ro(path) as db:
        return [
            db.execute(f"SELECT * FROM {table} {where} ORDER BY 1, 2").fetchall()
            for table, where in (
                ("meta", "WHERE key NOT GLOB '*_schema_*'"),
                ("inputs", ""),
                ("run_marks", ""),
            )
        ]


def _digests(install, path):
    with _ro(path) as db:
        db.execute("BEGIN")
        return install.table_digests(db)


def _snap(live, *backups):
    wal = live.with_name(FILE + "-wal")
    files = {p: (p.stat().st_ino, p.read_bytes()) for p in (live, *backups) if p.exists()}
    return files, wal.read_bytes() if wal.exists() else b""


def _lock_is_free(live):
    with closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ROLLBACK")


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


def _silent_ensure(install, live, family, monkeypatch, *backups):
    """An accepted `ensure`: no write statement, no write lock, every file as it was."""
    before = _snap(live, *backups)
    with monkeypatch.context() as patch:
        seen = _trace(patch)
        install.ensure(live.parent, family)
    assert seen
    assert _writes(seen) == []
    assert _snap(live, *backups) == before


def _wal_sql(live, *statements):
    """The statements committed into `iq.db-wal`, which stays beside an untouched `iq.db`."""
    with closing(_REAL_CONNECT(live)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        with db:
            for statement in statements:
                db.execute(statement)


def _inject(monkeypatch, method, prefix):
    """A connection whose `method` raises, on a statement starting `prefix`, while armed."""
    armed = {"on": True}

    def maybe_raise(name, statement):
        if name == method and armed["on"] and statement.startswith(prefix):
            raise sqlite3.OperationalError("injected")

    class Faulty(sqlite3.Connection):
        def execute(self, statement, *args):
            maybe_raise("execute", statement)
            return super().execute(statement, *args)

        def executemany(self, statement, *args):
            result = super().executemany(statement, *args)
            maybe_raise("executemany", statement)
            return result

    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: _REAL_CONNECT(*a, factory=Faulty, **k))
    return armed


def test_a_fresh_file_is_backed_up_then_installed(install, live):
    family = probe()
    backup = live.with_name(PROBE_BACKUP)
    digests, slice_0 = _digests(install, live), _slice_0(live)

    install.ensure(live.parent, family)

    assert _state(live) == (PROBE_TABLES, _PROBE_KEYS)
    with _ro(live) as db:
        names = [n for (n,) in db.execute("SELECT name FROM sqlite_master")]
    assert [names.count(n) for n in sorted(family.names)] == [1] * len(family.names)
    assert "sqlite_autoindex_probe_items_1" in names
    assert [names.count(n) for n in sorted(PROBE_NAMES)] == [1] * len(PROBE_NAMES)
    assert _slice_0(live) == slice_0
    if os.name != "nt":
        assert backup.stat().st_mode & 0o777 == 0o600
    with _ro(backup) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert not [p for p in live.parent.iterdir() if p.name.startswith(PROBE_BACKUP + "-")]
    assert _digests(install, backup) == digests
    assert _state(backup) == (set(), {})
    install.ensure(live.parent, family)


def test_a_second_ensure_writes_nothing(install, live, monkeypatch):
    family = probe()
    install.ensure(live.parent, family)
    _silent_ensure(install, live, family, monkeypatch, live.with_name(PROBE_BACKUP))


def test_an_accepted_family_needs_no_backup_file(install, live, monkeypatch):
    family = probe()
    install.ensure(live.parent, family)
    backup = live.with_name(PROBE_BACKUP)
    backup.unlink()
    _silent_ensure(install, live, family, monkeypatch)
    assert not backup.exists()


@pytest.mark.parametrize("order", [("other", "probe"), ("probe", "other")], ids="-".join)
def test_two_families_install_in_either_order(install, live, order):
    families = {"probe": probe(), "other": other()}
    backups = {"probe": live.with_name(PROBE_BACKUP), "other": live.with_name(OTHER_BACKUP)}
    for name in order:
        install.ensure(live.parent, families[name])
    both = _snap(live, *backups.values())
    for name in (*order, *order):
        install.ensure(live.parent, families[name])
    assert _snap(live, *backups.values()) == both
    assert _state(live) == _BOTH
    first, second = order
    assert _state(backups[first]) == (set(), {})
    assert _state(backups[second]) == (
        (PROBE_TABLES, _PROBE_KEYS) if first == "probe" else (_OTHER_TABLES, _OTHER_KEYS)
    )


def test_ensure_installs_beside_unknown_extras(install, live, tmp_path_factory, monkeypatch):
    family = probe()
    sql(live, *_EXTRAS)
    extras = _extras(live)
    install.ensure(live.parent, family)
    assert _state(live) == (PROBE_TABLES, _PROBE_KEYS)
    assert _extras(live) == extras
    _silent_ensure(install, live, family, monkeypatch)

    after = make_slice_0(tmp_path_factory.mktemp("after"))
    install.ensure(after.parent, family)
    sql(after, *_EXTRAS)
    assert _extras(after) == extras
    _silent_ensure(install, after, family, monkeypatch)
    assert _extras(after) == extras
    with _ro(after) as db:
        assert db.execute("SELECT value FROM meta WHERE key = 'probe_unkeyed'").fetchone() == ("x",)


def _both_once(folder):
    assert _state(folder / FILE) == _BOTH
    backups = sorted(p.name for p in folder.iterdir() if "iq.db.before-" in p.name)
    assert backups == sorted([OTHER_BACKUP, PROBE_BACKUP])
    holds_other = _OTHER_TABLES <= _state(folder / PROBE_BACKUP)[0]
    holds_probe = PROBE_TABLES <= _state(folder / OTHER_BACKUP)[0]
    assert holds_other != holds_probe


def test_a_second_family_waits_for_the_first(install, live, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    real = install.verified_copy

    def held(path, name):
        if name == PROBE_BACKUP:
            entered.set()
            assert release.wait(30)
        return real(path, name)

    first, second = probe(), other()
    seen = _trace(monkeypatch)
    monkeypatch.setattr(install, "verified_copy", held)
    with ThreadPoolExecutor(2) as pool:
        one = pool.submit(install.ensure, live.parent, first)
        assert entered.wait(30)
        two = pool.submit(install.ensure, live.parent, second)
        deadline = time.monotonic() + 30
        while seen.count("BEGIN IMMEDIATE") < 2 and time.monotonic() < deadline:
            threading.Event().wait(0.01)
        assert seen.count("BEGIN IMMEDIATE") == 2
        assert wait([two], timeout=0.3).not_done
        release.set()
        one.result(60)
        two.result(60)
    _both_once(live.parent)
    assert _state(live.with_name(PROBE_BACKUP))[0] == set()
    assert _state(live.with_name(OTHER_BACKUP))[0] == PROBE_TABLES


def _together(install, folder, barrier, family):
    barrier.wait(30)
    install.ensure(folder, family)


def test_two_families_together_install_once_each(install, tmp_path_factory):
    families = probe(), other()
    for n in range(100):
        folder = make_slice_0(tmp_path_factory.mktemp(f"round{n}")).parent
        barrier = threading.Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            futures = [pool.submit(_together, install, folder, barrier, f) for f in families]
            for future in futures:
                future.result(60)
        _both_once(folder)


_CHILD = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from iq_install_fixtures import other, probe
from deploy_workflow.iq import install
family = {"probe": probe, "other": other}[sys.argv[3]]()
print("ready", flush=True)
sys.stdin.readline()
install.ensure(Path(sys.argv[2]), family)
"""


def test_two_processes_install_two_families(tmp_path_factory):
    tests = str(Path(__file__).parent)
    for n in range(3):
        folder = make_slice_0(tmp_path_factory.mktemp(f"proc{n}")).parent
        children = [
            subprocess.Popen(
                [sys.executable, "-I", "-c", _CHILD, tests, str(folder), name],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            for name in ("probe", "other")
        ]
        for child in children:
            assert child.stdout.readline() == "ready\n"
        for child in children:
            child.stdin.write("go\n")
            child.stdin.close()
        assert [child.wait(120) for child in children] == [0, 0]
        for child in children:
            child.stdout.close()
        _both_once(folder)


def _wal_or_not(wal):
    return _wal_sql if wal else sql


@pytest.mark.parametrize("backup_existed", [False, True], ids=["no-backup", "backup"])
@pytest.mark.parametrize("wal", [False, True], ids=["no-wal", "wal"])
@pytest.mark.parametrize("case", [pytest.param(p.values, id=p.id) for p in _REFUSALS])
def test_a_refusal_leaves_the_file_and_makes_no_backup(install, live, case, wal, backup_existed):
    first, statements, reason = case
    if first:
        hand_install_probe(live)
    _wal_or_not(wal)(live, *statements)
    backup = live.with_name(PROBE_BACKUP)
    if backup_existed:
        backup.write_bytes(_PRIOR)
        backup.chmod(0o600)
    sidecar = live.with_name(FILE + "-wal")
    assert (sidecar.exists() and sidecar.stat().st_size > 0) == wal
    before = _snap(live, *([backup] if backup_existed else []))

    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, probe())

    assert caught.value.reason == reason
    assert _snap(live, *([backup] if backup_existed else [])) == before
    assert sidecar.exists()
    expected = {FILE, FILE + "-wal", FILE + "-shm"} | ({PROBE_BACKUP} if backup_existed else set())
    assert {p.name for p in live.parent.iterdir()} == expected
    _lock_is_free(live)


def test_a_malformed_schema_is_refused_without_its_text(install, live, caplog):
    # SQLITE_CORRUPT (11) is in the store's open errors, so step 1 refuses with cannot_open.
    sql(
        live,
        "PRAGMA writable_schema = ON",
        "UPDATE sqlite_master SET sql = 'CREATE TABLE inputs (' WHERE name = 'inputs'",
    )
    before = _snap(live)
    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, probe())
    assert caught.value.reason == "cannot_open"
    assert "inputs" not in str(caught.value)
    assert "malformed" not in str(caught.value)
    assert _snap(live) == before
    assert caplog.records == []


def _stale_backup(install, live):
    sql(live, "INSERT INTO meta VALUES ('elsewhere_note', 'x')")
    install.verified_copy(live, PROBE_BACKUP)
    sql(live, "UPDATE meta SET value = 'y' WHERE key = 'elsewhere_note'")


def _corrupt_backup(_install, live):
    backup = live.with_name(PROBE_BACKUP)
    backup.write_bytes(_PRIOR)
    backup.chmod(0o600)


def _warning_names_only_the_error(caplog, name):
    (record,) = caplog.records
    message = record.getMessage()
    assert "probe" in message
    assert name in message
    assert "iq.db" not in message
    assert "/" not in message and "\\" not in message
    return message


# (prepare, fault, copy, CopyFailed rather than a plain StoreError)
_FAILURES = [
    pytest.param(_corrupt_backup, None, None, True, id="a-corrupt-backup"),
    pytest.param(None, ("execute", "CREATE TABLE probe_items"), None, False, id="b-first-ddl"),
    pytest.param(None, ("executemany", "INSERT INTO meta"), None, False, id="c-meta-insert"),
    pytest.param(None, None, lambda p: p.with_name(OTHER_BACKUP), True, id="d-other-path"),
    pytest.param(None, None, lambda p: p.with_name(PROBE_BACKUP), True, id="d-no-file"),
]


@pytest.mark.parametrize("case", [pytest.param(p.values, id=p.id) for p in _FAILURES])
def test_failures_that_are_not_refusals(install, live, monkeypatch, caplog, case):
    prepare, fault, copy, copy_failed = case
    backup = live.with_name(PROBE_BACKUP)
    family = probe()
    if prepare:
        prepare(install, live)
    if fault:
        _inject(monkeypatch, *fault)
    before = _snap(live, backup)

    with pytest.raises(StoreError) as caught:
        install.ensure(live.parent, family, copy=copy)

    assert not isinstance(caught.value, StoreRefused)
    assert type(caught.value) is (install.CopyFailed if copy_failed else StoreError)
    if fault:
        message = _warning_names_only_the_error(caplog, "OperationalError")
        assert message.endswith("None)")
        assert message == "IQ probe install failed (OperationalError, None)"
        assert _digests(install, backup) == _digests(install, live)
    else:
        assert _snap(live, backup) == before
    if prepare is None:
        _bare(live)
    _lock_is_free(live)


def test_a_failed_install_is_retried_on_its_own_backup(install, live, monkeypatch):
    family = probe()
    armed = _inject(monkeypatch, "execute", "CREATE TABLE probe_items")
    with pytest.raises(StoreError):
        install.ensure(live.parent, family)
    backup = live.with_name(PROBE_BACKUP)
    inode = backup.stat().st_ino
    armed["on"] = False
    install.ensure(live.parent, family)
    assert _state(live) == (PROBE_TABLES, _PROBE_KEYS)
    assert backup.stat().st_ino == inode


def test_a_stale_left_over_backup_is_retaken_after_another_family_installs(
    install, live, monkeypatch, caplog
):
    family, neighbour = probe(), other()
    armed = _inject(monkeypatch, "execute", "CREATE TABLE probe_items")
    with pytest.raises(StoreError):
        install.ensure(live.parent, family)
    armed["on"] = False
    install.ensure(live.parent, neighbour)
    backup = live.with_name(PROBE_BACKUP)
    stale = _digests(install, backup)
    expected = _digests(install, live)
    assert stale != expected
    caplog.clear()

    install.ensure(live.parent, family)

    assert _state(live) == (PROBE_TABLES | _OTHER_TABLES, {**_PROBE_KEYS, **_OTHER_KEYS})
    assert _digests(install, backup) == expected
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]


def test_a_held_lock_is_a_plain_store_error(install, live, monkeypatch, caplog):
    with closing(_REAL_CONNECT(live, isolation_level=None)) as outside:
        outside.execute("BEGIN IMMEDIATE")
        before = _snap(live)
        with monkeypatch.context() as patch:
            _trace(patch, timeout=0)
            with pytest.raises(StoreError) as caught:
                install.ensure(live.parent, probe())
        outside.execute("ROLLBACK")

    assert type(caught.value) is StoreError
    assert _warning_names_only_the_error(caplog, "OperationalError").endswith("SQLITE_BUSY)")
    assert [p.name for p in live.parent.iterdir() if "iq.db.before" in p.name] == []
    assert _snap(live) == before
    _bare(live)
    install.ensure(live.parent, probe())
    assert _state(live) == (PROBE_TABLES, _PROBE_KEYS)


@pytest.mark.parametrize("by_keyword", [False, True], ids=["default", "keyword"])
def test_the_copy_is_made_under_the_lock_before_any_statement(
    install, live, monkeypatch, by_keyword
):
    family = probe()
    calls = []
    real = install.verified_copy
    seen = _trace(monkeypatch)

    def record(*args):
        calls.append(args)
        statements = list(seen)
        with (
            closing(_REAL_CONNECT(live, timeout=0, isolation_level=None)) as second,
            pytest.raises(sqlite3.OperationalError, match="database is locked"),
        ):
            second.execute("BEGIN IMMEDIATE")
        assert "BEGIN IMMEDIATE" in statements
        assert not [s for s in statements if s.lstrip().upper().startswith(("CREATE", "INSERT"))]
        return real(live, family.backup)

    if by_keyword:
        install.ensure(live.parent, family, copy=record)
    else:
        monkeypatch.setattr(install, "verified_copy", record)
        install.ensure(live.parent, family)
    assert calls == [(live,) if by_keyword else (live, PROBE_BACKUP)]


def _between_steps(monkeypatch, hook):
    fired, seen = [], []

    class Hooked(sqlite3.Connection):
        def execute(self, statement, *args):
            seen.append(statement)
            if statement == "BEGIN IMMEDIATE" and not fired:
                fired.append(True)
                monkeypatch.setattr(sqlite3, "connect", _REAL_CONNECT)
                hook()
                monkeypatch.setattr(sqlite3, "connect", hooked)
            return super().execute(statement, *args)

    def hooked(*args, **kwargs):
        return _REAL_CONNECT(*args, factory=Hooked, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", hooked)
    return seen


def test_the_recheck_accepts_a_family_another_opener_installed(install, live, monkeypatch):
    family = probe()
    backup = live.with_name(PROBE_BACKUP)
    copies = []
    real = install.verified_copy
    monkeypatch.setattr(install, "verified_copy", lambda *a: copies.append(a) or real(*a))
    after = []

    def racer():
        install.ensure(live.parent, family)
        after.append(_snap(live, backup))

    seen = _between_steps(monkeypatch, racer)
    install.ensure(live.parent, family)

    assert len(copies) == 1
    assert _snap(live, backup) == after[0]
    later = seen[seen.index("BEGIN IMMEDIATE") :]
    assert not [s for s in later if s.lstrip().upper().startswith(("CREATE", "INSERT", "DELETE"))]


_RECHECK = [
    (("INSERT INTO meta VALUES ('probe_schema_version', '2')",), "unknown_version"),
    (("CREATE TABLE probe_items (x)",), "not_this_build"),
    ((f"INSERT INTO meta VALUES ('probe_schema_sha256', '{PROBE_SHA256}')",), "not_this_build"),
]


@pytest.mark.parametrize(
    "statements, reason", _RECHECK, ids=["unknown-version", "partial-table", "hash-only"]
)
def test_the_recheck_refuses_what_another_opener_left(
    install, live, monkeypatch, statements, reason
):
    copies = []
    monkeypatch.setattr(install, "verified_copy", lambda *a: copies.append(a))
    after = []

    def racer():
        sql(live, *statements)
        after.append(_snap(live))

    _between_steps(monkeypatch, racer)
    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, probe())

    assert caught.value.reason == reason
    assert copies == []
    assert _snap(live) == after[0]
    assert not [p for p in live.parent.iterdir() if ".before-" in p.name]


def test_a_live_file_that_opens_read_only_is_refused_before_the_copy(
    install, live, monkeypatch, caplog
):
    def read_only(target, **kwargs):
        return _REAL_CONNECT(target.replace("mode=rw", "mode=ro"), **kwargs)

    calls, before = [], _snap(live)
    monkeypatch.setattr(sqlite3, "connect", read_only)
    with pytest.raises(StoreError) as caught:
        install.ensure(live.parent, probe(), copy=lambda p: calls.append(p) or p)

    assert type(caught.value) is StoreError
    assert str(caught.value) == "The IQ probe schema could not be installed."
    assert calls == []
    assert [r.getMessage() for r in caplog.records] == [
        "IQ probe install failed (OperationalError, SQLITE_READONLY)"
    ]
    assert _snap(live) == before
    _bare(live)
    _lock_is_free(live)


def test_a_step_1_error_that_is_not_an_open_error_is_a_plain_store_error(
    install, live, monkeypatch, caplog
):
    with closing(_REAL_CONNECT(live, isolation_level=None)) as holder:
        holder.execute("PRAGMA locking_mode = EXCLUSIVE")
        holder.execute("BEGIN EXCLUSIVE")
        holder.execute("INSERT INTO meta VALUES ('elsewhere_note', 'x')")
        _trace(monkeypatch, timeout=0)
        with pytest.raises(StoreError) as caught:
            install.ensure(live.parent, probe())
        holder.rollback()

    assert type(caught.value) is StoreError
    assert str(caught.value) == "The IQ store could not be inspected."
    assert [r.getMessage() for r in caplog.records] == [
        "IQ probe install failed (OperationalError, SQLITE_BUSY)"
    ]
    assert [p.name for p in live.parent.iterdir() if "before" in p.name] == []
    _bare(live)


@pytest.mark.skipif(os.name == "nt", reason="a rollback journal is left by a killed process")
def test_a_hot_journal_is_inspected_read_only_and_left_alone(install, live):
    sql(live, "PRAGMA journal_mode = DELETE")
    crash = (
        "import os, sqlite3, sys\n"
        "db = sqlite3.connect(sys.argv[1], isolation_level=None)\n"
        "db.execute('PRAGMA cache_size = 1')\n"
        "db.execute('BEGIN IMMEDIATE')\n"
        "db.execute('CREATE TABLE zz_big (x)')\n"
        "db.executemany('INSERT INTO zz_big VALUES (randomblob(4000))', [()] * 200)\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", crash, str(live)], check=True)
    journal = live.with_name(FILE + "-journal")
    assert journal.exists() and journal.stat().st_size > 0
    before = (live.read_bytes(), journal.read_bytes())

    with pytest.raises(StoreRefused) as caught:
        install.ensure(live.parent, probe())

    assert caught.value.reason == "cannot_open"
    assert (live.read_bytes(), journal.read_bytes()) == before


def test_a_stale_backup_beside_a_wal_is_retaken_and_preserves_wal_commits(
    install, live, caplog
):
    _stale_backup(install, live)
    _wal_sql(live, "INSERT INTO meta VALUES ('wal_note', 'z')")
    backup = live.with_name(PROBE_BACKUP)
    assert live.with_name(FILE + "-wal").stat().st_size > 0
    stale = _digests(install, backup)
    expected = _digests(install, live)
    assert stale != expected
    caplog.clear()

    install.ensure(live.parent, probe())

    assert _state(live) == (PROBE_TABLES, _PROBE_KEYS)
    assert _state(backup) == (set(), {})
    assert _digests(install, backup) == expected
    for path in (backup, live):
        with _ro(path) as db:
            meta = dict(db.execute("SELECT key, value FROM meta"))
        assert meta["elsewhere_note"] == "y"
        assert meta["wal_note"] == "z"
    assert [r.getMessage() for r in caplog.records] == [
        "IQ backup left by a failed install is stale; taking a new one"
    ]
    _lock_is_free(live)


def test_a_corrupt_backup_beside_a_wal_leaves_the_wal_alone(install, live):
    _corrupt_backup(install, live)
    _wal_sql(live, "INSERT INTO meta VALUES ('wal_note', 'z')")
    backup = live.with_name(PROBE_BACKUP)
    assert live.with_name(FILE + "-wal").stat().st_size > 0
    before = _snap(live, backup)

    with pytest.raises(StoreError) as caught:
        install.ensure(live.parent, probe())

    assert type(caught.value) is install.CopyFailed
    assert _snap(live, backup) == before


@pytest.mark.skipif(os.name == "nt", reason="a symlink needs a privilege on Windows")
@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_a_symlink_is_not_the_backup(install, live, kind):
    target = install.verified_copy(live, "iq.db.before-elsewhere-1")
    backup = live.with_name(PROBE_BACKUP)

    def link(path):
        backup.symlink_to(target) if kind == "symlink" else os.link(live, backup)
        return backup

    with pytest.raises(StoreError) as caught:
        install.ensure(live.parent, probe(), copy=link)

    assert type(caught.value) is install.CopyFailed
    assert str(caught.value) == "The IQ backup is not the family's backup."
    _bare(live)
    _lock_is_free(live)
