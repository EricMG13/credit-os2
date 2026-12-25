"""Installer family tests for VERIFICATIONS (plan 2026-12-14-iq-slice-4, Task 7, VI-1..VI-9)."""

import ast
import hashlib
import logging
import os
import shutil
import sqlite3
import stat
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from iq_install_fixtures import CHAT_SHA256, make_slice_0, sql

from deploy_workflow.accounts.store import Account, StoreError
from deploy_workflow.iq.method_skills import Pair, Reproduction, Verification
from deploy_workflow.iq.store import Store, StoreRefused

VERIFICATIONS_DIGEST = "64f7f0dabb02d7c9d17ea0a711c1e727fe9afbfc30ddf5b84a9602562dc6c8d5"
_BACKUP = "iq.db.before-verifications-1"
_VERSION_KEY = "verifications_schema_version"
_HASH_KEY = "verifications_schema_sha256"
_TABLE = "skill_verifications"
_GUARDS = (
    "skill_verifications_guard_insert",
    "skill_verifications_guard_update",
    "skill_verifications_guard_delete",
)
_NAMES = frozenset({_TABLE, *_GUARDS})
_NTB, _UV = "not_this_build", "unknown_version"
_WRITERS = ("INSERT", "UPDATE", "CREATE", "REPLACE", "DELETE", "DROP", "ALTER")
_REAL_CONNECT = sqlite3.connect
_ROOT = Path(__file__).resolve().parents[1]
_SLICE_0_NAMES = frozenset(
    {
        "meta",
        "topics",
        "topic_moves",
        "inputs",
        "run_marks",
        "inputs_by_topic",
        "one_review",
        "one_run_mark",
    }
)
_CHAT_NAMES = (
    frozenset({"admin_reads", "admin_settlements", "authorisations", "budgets", "charges"})
    | {"events", "files", "holds", "iq_settings", "messages", "sessions", "stops"}
    | {"one_running", "one_generation", "one_charge_per_request", "one_open_stop"}
)


@pytest.fixture
def live(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return make_slice_0(tmp_path)


def _master(path: Path) -> set[tuple[str, str, str, str | None]]:
    with closing(sqlite3.connect(path)) as db:
        return set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))


def _meta(path: Path) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path)) as db:
        return sorted(db.execute("SELECT key, value FROM meta"))


def _dump(path: Path, *, skip: tuple[str, ...] = ()) -> dict[str, object]:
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


def _listing(folder: Path) -> list[str]:
    return sorted(n for n in os.listdir(folder) if not n.startswith("iq.db-"))


def _zero_timeout_lock(path: Path) -> None:
    with closing(sqlite3.connect(path, timeout=0, isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("ROLLBACK")


def _assert_backup_clean(folder: Path, backup: Path) -> None:
    if os.name != "nt":
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    assert not [n for n in os.listdir(folder) if n.startswith((f"{_BACKUP}-", f".{_BACKUP}-"))]
    assert not any(Path(f"{backup}{end}").exists() for end in ("-journal", "-wal", "-shm"))


def _verifications_objects(path: Path) -> list[str]:
    return sorted(
        name
        for _, name, tbl, _ in _master(path)
        if name in _NAMES or name.startswith("skill_verifications") or tbl == _TABLE
    )


def _wal_sql(live: Path, *statements: str) -> None:
    with closing(sqlite3.connect(live)) as db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        with db:
            for statement in statements:
                db.execute(statement)


@contextmanager
def _traced(monkeypatch):
    seen: list[str] = []

    def connect(*args, **kwargs):
        db = _REAL_CONNECT(*args, **kwargs)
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


def _trace_create_tables(sv) -> None:
    seen: list[str] = []
    with closing(sqlite3.connect(":memory:", isolation_level=None)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.set_trace_callback(seen.append)
        sv.create_tables(db)
        in_tx = db.in_transaction
        db.set_trace_callback(None)
        rows = set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))
    with closing(sqlite3.connect(":memory:")) as check_db:
        for statement in sv.DDL:
            check_db.execute(statement)
        expected = set(check_db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))
    assert [s.strip() for s in seen] == [s.strip() for s in sv.DDL]
    assert in_tx is True
    assert rows == expected


def test_vi1_family_constants_and_create_tables():
    from deploy_workflow.iq import alerts_schema, chat_store, install, schema_1b, thesis
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    assert isinstance(family, install.Family)
    assert family.name == "verifications"
    assert family.version == 1 and type(family.version) is int
    assert family.ddl is sv.DDL and family.ddl == sv.DDL
    assert len(family.ddl) == 4
    heads = [s.lstrip() for s in family.ddl]
    assert sum(s.startswith("CREATE TABLE ") for s in heads) == 1
    assert sum(s.startswith("CREATE TRIGGER ") for s in heads) == 3
    assert all(not s.rstrip().endswith(";") for s in family.ddl)
    assert family.ddl[0].endswith(") WITHOUT ROWID")
    assert family.backup == _BACKUP
    assert (family.version_key, family.hash_key) == (_VERSION_KEY, _HASH_KEY)
    assert family.tables == frozenset({_TABLE}) and family.names == _NAMES
    assert all(n == n.lower() for n in family.names)
    assert not any(n == "sqlite_sequence" for n in family.names)
    assert not any(n.startswith("sqlite_autoindex_") for n in family.names)
    digest = hashlib.sha256("\n".join(sv.DDL).encode("utf-8")).hexdigest()
    assert family.sha256 == digest and family.sha256 == VERIFICATIONS_DIGEST
    with closing(sqlite3.connect(":memory:")) as db:
        thesis.create_tables(db)
        thesis_names = {r[0] for r in db.execute("SELECT name FROM sqlite_master")}
    other_names = (
        _SLICE_0_NAMES
        | chat_store.CHAT.names
        | schema_1b.FAMILY.names
        | alerts_schema.ALERTS.names
        | thesis_names
    )
    assert family.names.isdisjoint(other_names)
    _trace_create_tables(sv)


def test_vi2_fresh_install_and_backup(live):
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    folder = live.parent
    before_names = set(os.listdir(folder))
    before_dump = _dump(live)
    before_slice0 = _dump(live, skip=("meta",))
    before_meta = _meta(live)

    install.ensure(folder, family)

    with closing(sqlite3.connect(":memory:")) as db:
        for statement in sv.DDL:
            db.execute(statement)
        expected = set(db.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"))
    assert {row for row in _master(live) if row[1] in _NAMES or row[2] == _TABLE} == expected
    assert _meta(live) == sorted(
        [*before_meta, (_VERSION_KEY, "1"), (_HASH_KEY, VERIFICATIONS_DIGEST)]
    )
    after = _dump(live, skip=("meta",))
    assert after[_TABLE] == []
    assert {k: v for k, v in after.items() if k not in (_TABLE, "master")} == {
        k: v for k, v in before_slice0.items() if k != "master"
    }

    backup = folder / _BACKUP
    gained = {n for n in os.listdir(folder) if not n.startswith("iq.db-")} - before_names
    assert gained == {_BACKUP}
    _assert_backup_clean(folder, backup)
    assert _verifications_objects(backup) == []
    assert not [row for row in _meta(backup) if row[0].startswith("verifications_")]
    assert _dump(backup) == before_dump


def test_vi3_second_open_writes_nothing(live, monkeypatch):
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    folder = live.parent
    install.ensure(folder, family)
    backup, wal = folder / _BACKUP, Path(f"{live}-wal")

    before = (_file(live), _file(wal), _file(backup), _listing(folder))
    with _traced(monkeypatch) as seen:
        install.ensure(folder, family)
    _assert_writes_nothing(seen)
    assert (_file(live), _file(wal), _file(backup), _listing(folder)) == before

    backup.unlink()
    before_no_backup = (_file(live), _file(wal), _listing(folder))
    with _traced(monkeypatch) as seen:
        install.ensure(folder, family)
    _assert_writes_nothing(seen)
    assert (_file(live), _file(wal), _listing(folder)) == before_no_backup
    assert not backup.exists()


def _holds_families(path: Path, present: frozenset[str]) -> None:
    from deploy_workflow.iq import alerts_schema, schema_1b

    # Keep first-pass WAL pages in place for the second-pass byte comparison.
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        names = [r[0] for r in db.execute("SELECT name FROM sqlite_master")]
        meta = dict(db.execute("SELECT key, value FROM meta"))
    specs = {
        "chat": (_CHAT_NAMES, "chat_schema_version", "chat_schema_sha256", CHAT_SHA256),
        "iq1b": (
            schema_1b.FAMILY.names,
            "iq1b_schema_version",
            "iq1b_schema_sha256",
            schema_1b.FAMILY.sha256,
        ),
        "alerts": (
            alerts_schema.ALERTS.names,
            "alerts_schema_version",
            "alerts_schema_sha256",
            alerts_schema.ALERTS.sha256,
        ),
        "verifications": (_NAMES, _VERSION_KEY, _HASH_KEY, VERIFICATIONS_DIGEST),
    }
    for key, (expected_names, vkey, hkey, digest) in specs.items():
        if key in present:
            assert all(names.count(n) == 1 for n in expected_names), key
            assert (meta.get(vkey), meta.get(hkey)) == ("1", digest)
        else:
            assert all(names.count(n) == 0 for n in expected_names), key
            assert vkey not in meta and hkey not in meta


def _round_trip_verification(live: Path, sv) -> None:
    now = datetime(2026, 12, 18, 10, 30, tzinfo=timezone(timedelta(hours=1)))
    admin = Account(7, "example-7", "Example P", "p@example.test", None, None, "admin", now, False)
    pair = Pair("a1" * 32, "b2" * 32)
    ks, os_hex = "c3" * 32, "d4" * 32
    repro = Reproduction(pair, ks, os_hex, True, "2026-12-18T09:29:59+00:00")
    approval = sv.Approval("leveraged-loans/loan-terms", pair, 11, ks, 12, repro, "Reproduced.")
    with closing(sqlite3.connect(live, isolation_level=None)) as db:
        made = sv.record(db, admin, approval, now=now)
        expected = Verification(
            "leveraged-loans/loan-terms",
            1,
            pair,
            11,
            ks,
            12,
            repro,
            7,
            "2026-12-18T09:30:00+00:00",
            "Reproduced.",
        )
        assert made == expected
        assert sv.records(db) == (made,)


def test_vi4_coexists_with_chat_iq1b_and_alerts_both_orders(tmp_path, monkeypatch):
    from deploy_workflow.iq import alerts_schema, chat_store, install, schema_1b
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    def check_second_pass(folder: Path, *tracked: Path) -> None:
        names = ("iq.db-wal", *(f"iq.db.before-{k}-1" for k in ("chat", "iq1b", "alerts")))
        watch = [*tracked, *(folder / n for n in names)]
        before = ([_file(p) for p in watch], _listing(folder))
        with _traced(monkeypatch) as seen:
            chat_store.ChatStore(folder)
            install.ensure(folder, schema_1b.FAMILY)
            install.ensure(folder, alerts_schema.ALERTS)
            install.ensure(folder, family)
        _assert_writes_nothing(seen)
        assert ([_file(p) for p in watch], _listing(folder)) == before

    all_four = frozenset({"chat", "iq1b", "alerts", "verifications"})
    folder_a = tmp_path / "a"
    folder_a.mkdir()
    live_a = make_slice_0(folder_a)
    chat_store.ChatStore(folder_a)
    install.ensure(folder_a, schema_1b.FAMILY)
    install.ensure(folder_a, alerts_schema.ALERTS)
    install.ensure(folder_a, family)
    _holds_families(live_a, all_four)
    _holds_families(folder_a / _BACKUP, frozenset({"chat", "iq1b", "alerts"}))
    check_second_pass(folder_a, live_a, folder_a / _BACKUP)

    folder_b = tmp_path / "b"
    folder_b.mkdir()
    live_b = make_slice_0(folder_b)
    install.ensure(folder_b, family)
    install.ensure(folder_b, alerts_schema.ALERTS)
    install.ensure(folder_b, schema_1b.FAMILY)
    chat_store.ChatStore(folder_b)
    _holds_families(live_b, all_four)
    _holds_families(folder_b / _BACKUP, frozenset())
    check_second_pass(folder_b, live_b, folder_b / _BACKUP)
    snap = Store(folder_b).snapshot(frozenset({"Q1"}))
    assert [row.text for row in snap.inputs] == ["Spoke to management"]
    assert [row.run_id for row in snap.run_marks] == ["Q1"]
    _round_trip_verification(live_b, sv)


def _hand_tables_only(live: Path, *, in_wal: bool) -> None:
    from deploy_workflow.iq import skill_verifications as sv

    with closing(sqlite3.connect(live)) as db:
        if in_wal:
            db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        sv.create_tables(db)
        db.commit()


_GUARD_DEL = "skill_verifications_guard_delete"
_TAMPER_CASES = [
    *[
        pytest.param(lambda p, g=g: sql(p, f"DROP TRIGGER {g}"), _NTB, id=f"drop-{g}")
        for g in _GUARDS
    ],
    pytest.param(
        lambda p: sql(
            p,
            f"DROP TRIGGER {_GUARD_DEL}",
            f"CREATE TRIGGER {_GUARD_DEL} AFTER DELETE ON {_TABLE}"
            " BEGIN SELECT RAISE(ABORT, 'delete refused'); END",
        ),
        _NTB,
        id="guard-delete-after",
    ),
    pytest.param(
        lambda p: sql(
            p,
            f"DROP TRIGGER {_GUARD_DEL}",
            f"CREATE TRIGGER {_GUARD_DEL} BEFORE DELETE ON {_TABLE} WHEN 0"
            " BEGIN SELECT RAISE(ABORT, 'delete refused'); END",
        ),
        _NTB,
        id="guard-delete-when-0",
    ),
    pytest.param(
        lambda p: sql(
            p,
            f"CREATE TRIGGER skill_verifications_extra AFTER INSERT ON {_TABLE}"
            " BEGIN SELECT 1; END",
        ),
        _NTB,
        id="extra-trigger",
    ),
    pytest.param(
        lambda p: sql(p, f"CREATE INDEX skill_verifications_extra ON {_TABLE}(approved_by)"),
        _NTB,
        id="extra-index",
    ),
    pytest.param(
        lambda p: sql(p, f"UPDATE meta SET value = '{'0' * 64}' WHERE key = '{_HASH_KEY}'"),
        _NTB,
        id="bad-hash",
    ),
    pytest.param(
        lambda p: sql(p, f"DELETE FROM meta WHERE key = '{_HASH_KEY}'"),
        _NTB,
        id="missing-hash",
    ),
    pytest.param(
        lambda p: sql(p, f"UPDATE meta SET value = '2' WHERE key = '{_VERSION_KEY}'"),
        _UV,
        id="version-2",
    ),
    pytest.param(
        lambda p: sql(p, f"UPDATE meta SET value = '0' WHERE key = '{_VERSION_KEY}'"),
        _UV,
        id="version-0",
    ),
    pytest.param(
        lambda p: sql(p, "CREATE TRIGGER meta_extra AFTER INSERT ON meta BEGIN SELECT 1; END"),
        _NTB,
        id="trigger-on-meta",
    ),
    pytest.param(
        lambda p: sql(p, f"CREATE VIEW skill_verifications_v AS SELECT skill, n FROM {_TABLE}"),
        _NTB,
        id="view-over-table",
    ),
]
_VI5_CASES = [
    pytest.param(
        case.values[0],
        case.values[1],
        with_wal,
        id=f"{case.id}-{'wal' if with_wal else 'no-wal'}",
    )
    for with_wal in (False, True)
    for case in _TAMPER_CASES
] + [
    pytest.param(None, _NTB, False, id="hand-no-meta-no-wal"),
    pytest.param(None, _NTB, True, id="hand-no-meta-wal"),
]


@pytest.mark.parametrize(("tamper", "reason", "with_wal"), _VI5_CASES)
def test_vi5_tamper_and_partial_schema_refused(live, monkeypatch, tamper, reason, with_wal):
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    if with_wal:
        monkeypatch.setattr(sys.modules[__name__], "sql", _wal_sql)
    folder = live.parent
    had_backup = tamper is not None
    if tamper is None:
        _hand_tables_only(live, in_wal=with_wal)
    else:
        install.ensure(folder, family)
        tamper(live)

    wal, backup = Path(f"{live}-wal"), folder / _BACKUP
    live_before, wal_before, backup_before = _file(live), _file(wal), _file(backup)
    copy = folder / "before" / live.name
    copy.parent.mkdir()
    for suffix in ("", "-wal"):
        if Path(f"{live}{suffix}").exists():
            shutil.copy2(f"{live}{suffix}", f"{copy}{suffix}")
    master, meta, dump = _master(copy), _meta(copy), _dump(copy)
    listing_before = _listing(folder)

    with pytest.raises(StoreRefused) as caught:
        install.ensure(folder, family)
    assert caught.value.reason == reason
    wal_after = _file(wal)
    if with_wal:
        assert wal_before is not None and wal_after == wal_before
    else:
        assert wal_before is None and wal_after is not None and wal_after[1] == b""
        assert Path(f"{live}-shm").exists()
    assert _file(live) == live_before
    assert _listing(folder) == listing_before
    if had_backup:
        assert _file(backup) == backup_before
    else:
        assert not [n for n in os.listdir(folder) if n.startswith((_BACKUP, f".{_BACKUP}"))]
    assert (_master(live), _meta(live), _dump(live)) == (master, meta, dump)
    _zero_timeout_lock(live)


def _inject_fault(monkeypatch, method: str, prefix: str) -> None:
    class Faulty(sqlite3.Connection):
        def execute(self, statement: str, *args):
            if method == "execute" and statement.startswith(prefix):
                raise sqlite3.OperationalError("injected")
            return super().execute(statement, *args)

        def executemany(self, statement: str, *args):
            result = super().executemany(statement, *args)
            if method == "executemany" and statement.startswith(prefix):
                raise sqlite3.OperationalError("injected")
            return result

    def connect(*args, **kwargs):
        return _REAL_CONNECT(*args, factory=Faulty, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", connect)


def _assert_rolled_back(caplog, folder: Path, live: Path, before: dict[str, object]) -> None:
    assert _verifications_objects(live) == []
    assert not [k for k, _ in _meta(live) if k.startswith("verifications_")]
    assert _dump(live) == before
    _zero_timeout_lock(live)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    msg = warnings[0].getMessage()
    assert "verifications" in msg and "OperationalError" in msg
    assert "iq.db" not in msg and _TABLE not in msg
    assert str(folder) not in msg and "/" not in msg and "\\" not in msg
    assert "CREATE" not in msg and "INSERT" not in msg and "injected" not in msg


def test_vi6_failure_rolls_back_and_reuses_backup(tmp_path, monkeypatch, caplog):
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    folder_a = tmp_path / "a"
    folder_a.mkdir()
    live_a = make_slice_0(folder_a)
    before_a = _dump(live_a)
    with monkeypatch.context() as patch:
        _inject_fault(patch, "execute", "CREATE TABLE skill_verifications")
        with caplog.at_level(logging.WARNING), pytest.raises(StoreError) as caught_a:
            install.ensure(folder_a, family)
    assert type(caught_a.value) is StoreError
    _assert_rolled_back(caplog, folder_a, live_a, before_a)

    backup_a = folder_a / _BACKUP
    inode = backup_a.stat().st_ino
    install.ensure(folder_a, family)
    assert _verifications_objects(live_a) == sorted(_NAMES)
    assert (_VERSION_KEY, "1") in _meta(live_a)
    assert (_HASH_KEY, VERIFICATIONS_DIGEST) in _meta(live_a)
    assert backup_a.stat().st_ino == inode

    folder_b = tmp_path / "b"
    folder_b.mkdir()
    live_b = make_slice_0(folder_b)
    before_b = _dump(live_b)
    caplog.clear()
    with monkeypatch.context() as patch:
        _inject_fault(patch, "executemany", "INSERT INTO meta")
        with caplog.at_level(logging.WARNING), pytest.raises(StoreError) as caught_b:
            install.ensure(folder_b, family)
    assert type(caught_b.value) is StoreError
    _assert_rolled_back(caplog, folder_b, live_b, before_b)


def _assert_refused_backup(caplog, folder: Path, live: Path, backup: Path, family) -> None:
    from deploy_workflow.iq import install

    before = (_file(live), _file(backup))
    caplog.clear()
    with caplog.at_level(logging.WARNING), pytest.raises(install.CopyFailed) as caught:
        install.ensure(folder, family)
    assert not isinstance(caught.value, StoreRefused)
    for text in [str(caught.value), *(r.getMessage() for r in caplog.records)]:
        assert str(folder) not in text and "/" not in text and "\\" not in text
        assert "iq.db" not in text and _BACKUP not in text
        assert "not-a-sqlite-file" not in text
    assert (_file(live), _file(backup)) == before
    assert _verifications_objects(live) == []
    assert not [k for k, _ in _meta(live) if k.startswith("verifications_")]
    _zero_timeout_lock(live)


def test_vi7_corrupt_non_private_refused_and_stale_valid_retaken(tmp_path, monkeypatch, caplog):
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    corrupt_dir = tmp_path / "corrupt"
    corrupt_dir.mkdir()
    live_c = make_slice_0(corrupt_dir)
    backup_c = corrupt_dir / _BACKUP
    backup_c.write_bytes(b"not-a-sqlite-file")
    backup_c.chmod(0o600)
    _assert_refused_backup(caplog, corrupt_dir, live_c, backup_c, family)

    if os.name != "nt":
        mode_dir = tmp_path / "nonpriv"
        mode_dir.mkdir()
        live_m = make_slice_0(mode_dir)
        backup_m = install.verified_copy(live_m, _BACKUP)
        backup_m.chmod(0o644)
        _assert_refused_backup(caplog, mode_dir, live_m, backup_m, family)

    stale_dir = tmp_path / "stale"
    stale_dir.mkdir()
    live_s = make_slice_0(stale_dir)
    backup_s = install.verified_copy(live_s, _BACKUP)
    sql(live_s, "INSERT INTO meta VALUES ('elsewhere_note', 'changed')")
    stale_dump, pre_dump = _dump(backup_s), _dump(live_s)
    assert stale_dump != pre_dump
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        install.ensure(stale_dir, family)
    assert any(r.levelno == logging.WARNING and "stale" in r.getMessage() for r in caplog.records)
    _assert_backup_clean(stale_dir, backup_s)
    assert _dump(backup_s) == pre_dump
    assert _verifications_objects(live_s) == sorted(_NAMES)
    meta = dict(_meta(live_s))
    assert (meta[_VERSION_KEY], meta[_HASH_KEY]) == ("1", VERIFICATIONS_DIGEST)
    _zero_timeout_lock(live_s)


def test_vi8_family_build_rules_reject_bad_ddl_and_name():
    from deploy_workflow.iq import install
    from deploy_workflow.iq import skill_verifications as sv

    family = sv.VERIFICATIONS
    tail = family.ddl[0].rsplit(")", 1)[1]
    assert "--" not in tail and "/*" not in tail and tail.strip() == "WITHOUT ROWID"

    bad_cases = (
        ("skill_verifications", sv.DDL),
        ("verifications", (sv.DDL[0].replace(") WITHOUT ROWID", ") -- trailing"), *sv.DDL[1:])),
        ("verifications", (*sv.DDL, f"CREATE VIEW sv_view AS SELECT skill FROM {_TABLE}")),
        ("verifications", (*sv.DDL, f"INSERT INTO {_TABLE} (skill) VALUES ('a/b')")),
        (
            "verifications",
            (*sv.DDL, "CREATE TRIGGER meta_watch AFTER INSERT ON meta BEGIN SELECT 1; END"),
        ),
        ("verifications", (sv.DDL[0].replace(f"CREATE TABLE {_TABLE}", "CREATE TABLE Skill_T"),)),
        ("verifications", ("CREATE TABLE inputs (x INTEGER)",)),
    )
    for name, ddl in bad_cases:
        with pytest.raises(ValueError):
            install.Family(name, 1, ddl)


def _resolve_module(node: ast.ImportFrom, pkg_parts: tuple[str, ...]) -> str:
    mod = node.module or ""
    if node.level == 0:
        return mod
    if node.level - 1 > len(pkg_parts):
        return ""
    base = ".".join(pkg_parts[: len(pkg_parts) + 1 - node.level])
    return f"{base}.{mod}" if base and mod else (base or mod)


def _import_aliases(tree: ast.AST, pkg_parts: tuple[str, ...]) -> dict[str, set[str]]:
    buckets: dict[str, set[str]] = {"sv": set(), "ct": set(), "verif": set(), "ensure": set()}
    abs_map = {
        "deploy_workflow.iq": "iq",
        "deploy_workflow.iq.skill_verifications": "sv",
        "deploy_workflow.iq.install": "inst",
    }
    rules = {
        ("iq", "skill_verifications"): "sv",
        ("sv", "create_tables"): "ct",
        ("sv", "VERIFICATIONS"): "verif",
        ("inst", "ensure"): "ensure",
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "deploy_workflow.iq.skill_verifications" and alias.asname:
                    buckets["sv"].add(alias.asname)
            continue
        if not isinstance(node, ast.ImportFrom):
            continue
        kind = abs_map.get(_resolve_module(node, pkg_parts))
        if kind is None:
            continue
        for alias in node.names:
            if alias.name == "*":
                for (rk, rn), b in rules.items():
                    if rk == kind:
                        buckets[b].add(rn)
            elif (bucket := rules.get((kind, alias.name))) is not None:
                buckets[bucket].add(alias.asname or alias.name)
    return buckets


def _references_verifications(call: ast.Call, verif_names: set[str]) -> bool:
    names = verif_names | {"VERIFICATIONS"}
    for arg in [*call.args, *(kw.value for kw in call.keywords)]:
        for node in ast.walk(arg):
            if isinstance(node, ast.Name) and node.id in names:
                return True
            if isinstance(node, ast.Attribute) and node.attr == "VERIFICATIONS":
                return True
    return False


def _is_ensure_call(fn: ast.AST, ensure_names: set[str]) -> bool:
    if isinstance(fn, ast.Name):
        return fn.id in (ensure_names | {"ensure"})
    return isinstance(fn, ast.Attribute) and fn.attr == "ensure"


def _is_sv_create_tables(fn: ast.AST, sv_mods: set[str], ct_names: set[str]) -> bool:
    if isinstance(fn, ast.Name):
        return fn.id in ct_names
    if isinstance(fn, ast.Attribute) and fn.attr == "create_tables":
        target = fn.value
        if isinstance(target, ast.Name):
            return target.id in sv_mods
        return isinstance(target, ast.Attribute) and target.attr == "skill_verifications"
    return False


def _call_hits(tree: ast.AST, aliases: dict[str, set[str]]) -> tuple[bool, bool]:
    ensure_hit = False
    ct_hit = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if _is_ensure_call(node.func, aliases["ensure"]) and _references_verifications(
            node, aliases["verif"]
        ):
            ensure_hit = True
        if _is_sv_create_tables(node.func, aliases["sv"], aliases["ct"]):
            ct_hit = True
    return ensure_hit, ct_hit


def test_vi9_no_production_caller_yet():
    from deploy_workflow.iq import skill_verifications as sv

    assert sv.VERIFICATIONS.name == "verifications"
    ensure_callers: list[str] = []
    ct_callers: list[str] = []
    for folder_name in ("src", "react_frontend"):
        root_dir = _ROOT / folder_name
        for path in sorted(root_dir.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            aliases = _import_aliases(tree, path.parent.relative_to(root_dir).parts)
            ensure_hit, ct_hit = _call_hits(tree, aliases)
            rel = path.relative_to(_ROOT).as_posix()
            if ensure_hit:
                ensure_callers.append(rel)
            if ct_hit:
                ct_callers.append(rel)
    assert ensure_callers == []
    assert ct_callers == []
