"""Offline V6 storage and EX-60C-09 restore checks."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_iq_60a_schema_migration import _DEFINITION, _STATE, _insert

from deploy_workflow.storage_core import _open_sqlite
from deploy_workflow.storage_core import host_private as host
from deploy_workflow.storage_core.external_authority import Authority
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.reconciler import _reconcile_app_state
from tools import backup_stores

_TABLES = {"desk_roster", "desk_roster_audit", "app_shares", "app_desk_defaults"}
_TRIGGERS = {f"desk_roster_audit_no_{verb}" for verb in ("update", "delete", "replace")}
_REVISION = "SELECT value FROM schema_meta WHERE key = 'desk_roster_rev'"
_APP, _OWNER = "rv_app_1", 10
_DESK, _RECIPIENT = "DESK-1", 20
_BEFORE = "2026-12-01T00:00:00+00:00"
_AUTHORITY = Authority("restore", 2, datetime(2026, 12, 25, tzinfo=UTC), frozenset())
_AFTER = _AUTHORITY.now.isoformat()
_SHARE = ("share-1", _APP, _OWNER, _RECIPIENT, _DESK, 2, 1, "active", None, _BEFORE, _BEFORE)
_DEFAULT = (_DESK, _APP, 1, "active", _OWNER, "Approved", _BEFORE)


def _seed_app(db: sqlite3.Connection) -> None:
    _insert(db, "app_definitions", _DEFINITION)
    _insert(db, "app_state", _STATE)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with closing(host.open_host_private(tmp_path / "host")) as conn, conn:
        _seed_app(conn)
        yield conn


def _assert_v6(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA user_version").fetchone() == (6,)
    sql = "SELECT value FROM schema_meta WHERE key = 'schema_version'"
    assert conn.execute(sql).fetchone() == ("6",)
    assert conn.execute(_REVISION).fetchone() == ("0",)
    objects = set(conn.execute("SELECT type, name FROM sqlite_schema"))
    assert {("table", name) for name in _TABLES} <= objects
    assert {("trigger", name) for name in _TRIGGERS} <= objects
    assert ("index", "app_shares_active_pair") in objects
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_fresh_v6(db: sqlite3.Connection) -> None:
    _assert_v6(db)


def test_v5_upgrade_preserves_apps(tmp_path: Path) -> None:
    folder = tmp_path / "host"
    folder.mkdir(mode=0o700)
    path = folder / host.HOST_PRIVATE_FILE
    path.touch(mode=0o600)
    ddl = host._V1 + host._V2 + host._V3 + host._V4 + host._V5
    with closing(_open_sqlite(path, (5, ddl), host._V2_TABLES)) as old, old:
        _seed_app(old)
        assert old.execute(_REVISION).fetchone() is None
    host.open_host_private(folder).close()
    with closing(host.open_host_private(folder, read_only=True)) as upgraded:
        _assert_v6(upgraded)
        assert upgraded.execute("SELECT * FROM app_definitions").fetchall() == [_DEFINITION]
        assert upgraded.execute("SELECT * FROM app_state").fetchall() == [_STATE]


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        ("DROP TABLE desk_roster", "schema is incomplete"),
        ("DROP TRIGGER desk_roster_audit_no_replace", "missing required triggers"),
    ],
)
def test_v6_open_requires_roster_objects(tmp_path: Path, sql: str, error: str) -> None:
    folder = tmp_path / "host"
    with closing(host.open_host_private(folder)) as conn, conn:
        conn.execute(sql)
    with pytest.raises(StoreError, match=error):
        host.open_host_private(folder, read_only=True).close()


@pytest.mark.parametrize(
    ("col", "value", "error"),
    [
        (0, "", "CHECK"),
        (0, "share\0id", "CHECK"),
        (3, _OWNER, "CHECK"),
        (3, 1.5, "CHECK"),
        (5, 0, "CHECK"),
        (6, 2, "FOREIGN KEY"),
        (7, "revoked", "CHECK"),
        (8, "Unexpected reason", "CHECK"),
    ],
)
def test_share_constraints(db: sqlite3.Connection, col: int, value: object, error: str) -> None:
    with pytest.raises(sqlite3.IntegrityError, match=error):
        _insert(db, "app_shares", (*_SHARE[:col], value, *_SHARE[col + 1 :]))


def test_active_share_pair_can_be_reissued_after_revocation(db: sqlite3.Connection) -> None:
    _insert(db, "app_shares", _SHARE)
    another = ("share-2", *_SHARE[1:])
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        _insert(db, "app_shares", another)
    sql = "UPDATE app_shares SET status = 'revoked', revoked_reason = ?"
    for reason in (None, "", " ", "Removed\0member"):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(sql, (reason,))
    db.execute(sql, ("Removed member",))
    _insert(db, "app_shares", another)
    sql = "SELECT share_id, status, revoked_reason FROM app_shares ORDER BY share_id"
    assert db.execute(sql).fetchall() == [
        ("share-1", "revoked", "Removed member"),
        ("share-2", "active", None),
    ]


def test_desk_default_pins_existing_app_version(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        _insert(db, "app_desk_defaults", (*_DEFAULT[:2], 2, *_DEFAULT[3:]))
    _insert(db, "app_desk_defaults", _DEFAULT)


@pytest.mark.parametrize("text", ["", " ", "text\0more", b"text"])
def test_roster_id_and_audited_reasons_require_text(
    db: sqlite3.Connection, text: str | bytes
) -> None:
    for table, row in (
        ("desk_roster", (text, _OWNER, "active", 2, _OWNER, _BEFORE)),
        ("desk_roster_audit", (None, _DESK, _RECIPIENT, "add", 2, text, _OWNER, _BEFORE)),
        ("app_desk_defaults", (*_DEFAULT[:5], text, _BEFORE)),
    ):
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            _insert(db, table, row)


@pytest.mark.parametrize("desk_id", ["", " ", "Desk\0ID", b"Desk"])
def test_related_tables_require_valid_desk_id(db: sqlite3.Connection, desk_id: str | bytes) -> None:
    for table, row in (
        ("desk_roster_audit", (None, desk_id, _RECIPIENT, "add", 2, "Member", _OWNER, _BEFORE)),
        ("app_shares", (*_SHARE[:4], desk_id, *_SHARE[5:])),
        ("app_desk_defaults", (desk_id, *_DEFAULT[1:])),
    ):
        with pytest.raises(sqlite3.IntegrityError, match=r"(?s)CHECK constraint failed:.*desk_id"):
            _insert(db, table, row)


def test_roster_audit_is_append_only(db: sqlite3.Connection) -> None:
    row = (_DESK, _RECIPIENT, "add", 2, "New member", _OWNER, _BEFORE)
    _insert(db, "desk_roster_audit", (None, *row))
    for sql, args in (
        ("UPDATE desk_roster_audit SET reason = 'Changed'", ()),
        ("DELETE FROM desk_roster_audit", ()),
        ("INSERT OR REPLACE INTO desk_roster_audit VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (1, *row)),
    ):
        with pytest.raises(sqlite3.IntegrityError, match="desk_roster_audit is append-only"):
            db.execute(sql, args)
    _insert(db, "desk_roster_audit", (None, *row))
    assert db.execute("SELECT * FROM desk_roster_audit ORDER BY audit_id").fetchall() == [
        (1, *row),
        (2, *row),
    ]


def test_backup_recognizes_all_v6_authority_tables() -> None:
    assert _TABLES <= backup_stores._AUTHORITY_STATE_TABLE_SQL.keys()


def _seed_grants(conn: sqlite3.Connection) -> None:
    for account in (_OWNER, _RECIPIENT):
        _insert(conn, "desk_roster", (_DESK, account, "active", 2, _OWNER, _BEFORE))
    _insert(conn, "app_shares", _SHARE)
    _insert(conn, "app_desk_defaults", _DEFAULT)
    conn.execute("UPDATE schema_meta SET value = '2' WHERE key = 'desk_roster_rev'")


def _grants(conn: sqlite3.Connection) -> tuple[object, ...]:
    return (
        conn.execute("SELECT status, updated_at FROM desk_roster ORDER BY account_id").fetchall(),
        conn.execute("SELECT status, revoked_reason, updated_at FROM app_shares").fetchall(),
        conn.execute("SELECT status, updated_at FROM app_desk_defaults").fetchall(),
        conn.execute(_REVISION).fetchone(),
    )


def test_ex_60c_09_restore_invalidates_prior_desk_grants(db: sqlite3.Connection) -> None:
    _seed_grants(db)
    before = _grants(db)
    changes = db.total_changes
    _reconcile_app_state(db, _AUTHORITY, same_generation=True)
    assert _grants(db) == before
    assert db.total_changes == changes

    _reconcile_app_state(db, _AUTHORITY, same_generation=False)
    assert _grants(db) == (
        [("removed", _AFTER), ("removed", _AFTER)],
        [("revoked", "restore_generation_bump", _AFTER)],
        [("withdrawn", _AFTER)],
        ("3",),
    )

    _insert(db, "desk_roster", ("DESK-2", 30, "active", 4, _OWNER, _AFTER))
    db.execute("UPDATE schema_meta SET value = '4' WHERE key = 'desk_roster_rev'")
    sql = "SELECT desk_id, account_id FROM desk_roster WHERE status = 'active'"
    assert db.execute(sql).fetchall() == [("DESK-2", 30)]
    assert _grants(db)[1:3] == (
        [("revoked", "restore_generation_bump", _AFTER)],
        [("withdrawn", _AFTER)],
    )


@pytest.mark.parametrize("value", ["-1", "1.5", "2_0", "invalid", b"2"])
def test_restore_rejects_invalid_revision(db: sqlite3.Connection, value: str | bytes) -> None:
    _seed_grants(db)
    db.execute("UPDATE schema_meta SET value = ? WHERE key = 'desk_roster_rev'", (value,))
    db.commit()
    before = _grants(db)
    changes = db.total_changes
    with pytest.raises(StoreError, match="Invalid desk roster revision"), db:
        db.execute("BEGIN IMMEDIATE")
        _reconcile_app_state(db, _AUTHORITY, same_generation=False)
    assert _grants(db) == before
    assert db.total_changes == changes


@pytest.mark.parametrize(
    "evidence", ["all", "desk_roster", "desk_roster_audit", "app_shares", "app_desk_defaults"]
)
def test_restore_rejects_missing_revision_with_roster_history(
    db: sqlite3.Connection, evidence: str
) -> None:
    for table, row in (
        ("desk_roster", (_DESK, _RECIPIENT, "active", 5, _OWNER, _BEFORE)),
        ("desk_roster_audit", (None, _DESK, _RECIPIENT, "add", 5, "Member", _OWNER, _BEFORE)),
        ("app_shares", (*_SHARE[:5], 5, *_SHARE[6:])),
        ("app_desk_defaults", _DEFAULT),
    ):
        if evidence in ("all", table):
            _insert(db, table, row)
    db.execute("UPDATE schema_meta SET value = '5' WHERE key = 'desk_roster_rev'")
    db.execute("DELETE FROM schema_meta WHERE key = 'desk_roster_rev'")
    audit = "SELECT * FROM desk_roster_audit"
    before = (_grants(db), db.execute(audit).fetchall())
    changes = db.total_changes
    with pytest.raises(StoreError, match=r"^Invalid desk roster revision\.$"):
        _reconcile_app_state(db, _AUTHORITY, same_generation=False)
    assert (_grants(db), db.execute(audit).fetchall()) == before
    assert db.total_changes == changes


def test_restore_initializes_missing_revision(db: sqlite3.Connection) -> None:
    db.execute("DELETE FROM schema_meta WHERE key = 'desk_roster_rev'")
    _reconcile_app_state(db, _AUTHORITY, same_generation=False)
    assert db.execute(_REVISION).fetchone() == ("1",)
