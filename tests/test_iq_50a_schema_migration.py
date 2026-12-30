"""EX-50A-11a [CONTROLLED-OFFLINE-FIXTURE] at the SQLite and AE-8 boundaries."""

import json
import re
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _zones

from deploy_workflow.storage_core import _open_sqlite, reconciler
from deploy_workflow.storage_core import host_private as host
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.reconciler import _reconcile_restore
from tools.backup_stores import backup, restore

_IMMUTABLE = {
    "connector_versions": "display_name",
    "field_descriptors": "label",
    "connector_observations": "display_text",
    "connector_audit_ops": "result_status",
}
_TABLES = {*_IMMUTABLE, "connector_state", "note_connector_pins"}
_TRIGGERS = {
    f"{table}_no_{action}" for table in _IMMUTABLE for action in ("update", "delete", "replace")
}
_BEFORE = "2026-12-01T00:00:00+00:00"
_NOW = datetime(2026, 12, 25, tzinfo=UTC)
_STATE = """SELECT connector_id, status, rev, policy_epoch, invalidation_seq, updated_at
            FROM connector_state ORDER BY connector_id"""
_INSERT_VERSION = """INSERT INTO connector_versions VALUES
    (?,?, 'Source','Operator','team@example.test',?,'[]',NULL,?,
     '{"scope":"all_analysts","account_ids":[],"issuer_ids":[]}', '[]',3600,
     'release_vintage_inclusive',
     '{"display":true,"model_processing":true,"retention":true,"quote":true,
       "export":true,"onward_distribution":true}',17,?)"""
_INSERT_OBSERVATION = """INSERT INTO connector_observations VALUES
    ('active',1,'obs',?,?,'issuer','Issuer','consolidated',NULL,
     '2026-12-01','series:spread',?,'4.3','bp','1',NULL,'Spread','None',
     ?,NULL,NULL,?,'UTC',?,?)"""
_INITIAL = [
    ("active", "approved", 1, 1, 0, _BEFORE),
    ("other", "approved", 1, 1, 0, _BEFORE),
    ("retired", "retired", 1, 1, 0, _BEFORE),
]


def _assert_v4(db: sqlite3.Connection) -> None:
    assert db.execute("PRAGMA user_version").fetchone() == (6,)
    sql = "SELECT value FROM schema_meta WHERE key='schema_version'"
    assert db.execute(sql).fetchone() == ("6",)
    objects = {tuple(row) for row in db.execute("SELECT type, name FROM sqlite_schema")}
    assert {("table", table) for table in _TABLES} <= objects
    assert {("trigger", trigger) for trigger in _TRIGGERS} <= objects
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("version", [2, 3])
def test_existing_host_upgrades_without_replacing_legacy_rows(tmp_path: Path, version: int) -> None:
    folder = tmp_path / "host"
    folder.mkdir(mode=0o700)
    path = folder / host.HOST_PRIVATE_FILE
    path.touch(mode=0o600)
    ddl = host._V1 + host._V2
    if version == 3:
        ddl += host._V3
    with closing(_open_sqlite(path, (version, ddl), host._V2_TABLES)) as old, old:
        old.execute("INSERT INTO note_publications VALUES (41, ?)", (_BEFORE,))
        if version == 3:
            old.execute(
                """INSERT INTO note_lineage_order
                   (lineage_root_id,note_id,kind,operation_id,recorded_at)
                   VALUES (41,41,'receipt','original',?)""",
                (_BEFORE,),
            )
    with closing(host.open_host_private(folder)) as db:
        _assert_v4(db)
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, _BEFORE)]
        marker = "SELECT value FROM schema_meta WHERE key='v2_receipt:41'"
        lineage = "SELECT note_id, operation_id, recorded_at FROM note_lineage_order"
        assert db.execute(marker).fetchall() == ([(_BEFORE,)] if version == 2 else [])
        expected_lineage = [(41, "original", _BEFORE)] if version == 3 else []
        assert db.execute(lineage).fetchall() == expected_lineage
    with closing(host.open_host_private(folder, read_only=True)) as db:
        _assert_v4(db)


def _seed(db: sqlite3.Connection) -> None:
    # These are persisted V4 rows. The registry and observation writers land in later slices.
    db.executemany(
        _INSERT_VERSION,
        [(key, 1, "macro", "a" * 64, _BEFORE) for key, *_ in _INITIAL],
    )
    db.executemany(
        """INSERT INTO connector_state (connector_id,active_version,status,updated_at)
           VALUES (?,1,?,?)""",
        [(key, status, updated) for key, status, _, _, _, updated in _INITIAL],
    )
    db.execute(
        """INSERT INTO field_descriptors VALUES
           ('active',1,'spread','Spread','bp','1',NULL,'day','Spread','None','decimal',NULL,?)""",
        ("b" * 64,),
    )
    db.execute(_INSERT_OBSERVATION, ("v1", "spread", "4.25", _BEFORE, _BEFORE, "fresh", _BEFORE))
    db.execute(
        """INSERT INTO connector_audit_ops VALUES
           ('active',17,'repair-1','apply_repair','digest',0,1,'approved','{}',?)""",
        (_BEFORE,),
    )
    db.execute(
        "INSERT INTO note_connector_pins VALUES (41,'active',1,'obs','v1','current_basis',17,?)",
        (_BEFORE,),
    )


def _durable_rows(db: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    return {
        table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
        for table in _TABLES - {"connector_state"}
    }


def _assert_append_only(db: sqlite3.Connection) -> None:
    before = _durable_rows(db)
    assert all(before.values())
    for table, column in _IMMUTABLE.items():
        for sql in (
            f"UPDATE {table} SET {column} = 'changed'",
            f"DELETE FROM {table}",
            f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)
    assert _durable_rows(db) == before


def test_v4_schema_rejects_invalid_values_and_preserves_exact_pins(tmp_path: Path) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _seed(db)
        _assert_v4(db)
        _assert_append_only(db)
        for version, source_class, digest in (
            (0, "macro", "a" * 64),
            (1.5, "macro", "a" * 64),
            ("unknown", "macro", "a" * 64),
            (2, "invalid", "a" * 64),
            (2, "macro", "A" * 64),
            (2, "macro", "a" * 64 + "\0"),
            (2, "macro", b"a" * 64),
        ):
            with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
                db.execute(_INSERT_VERSION, ("active", version, source_class, digest, _BEFORE))
        for field, status, error in (
            ("spread", "invalid", "CHECK"),
            ("unregistered-field", "fresh", "FOREIGN KEY"),
        ):
            with pytest.raises(sqlite3.IntegrityError, match=error):
                db.execute(
                    _INSERT_OBSERVATION, ("v2", field, "4.00", _BEFORE, _BEFORE, status, _BEFORE)
                )
        # New observation versions may coexist and cannot silently retarget the pin.
        revised = ("v2", "spread", "4.00", _BEFORE, _BEFORE, "fresh", _BEFORE)
        db.execute(_INSERT_OBSERVATION, revised)
        sql = """SELECT value_text FROM note_connector_pins JOIN connector_observations
                 USING (connector_id, descriptor_version, observation_id, observation_version)"""
        assert db.execute(sql).fetchall() == [("4.25",)]
        for sql, error in (
            ("UPDATE connector_state SET status='invalid'", "CHECK"),
            ("UPDATE connector_state SET rev=0", "CHECK"),
            ("UPDATE connector_state SET active_version=2", "FOREIGN KEY"),
            ("UPDATE note_connector_pins SET observation_version='absent'", "FOREIGN KEY"),
            ("UPDATE note_connector_pins SET role='invalid'", "CHECK"),
            (
                """INSERT INTO field_descriptors VALUES
                   ('active',1,'other','Other','bp','1',NULL,'day','Spread','None',
                    'invalid',NULL,'digest')""",
                "CHECK",
            ),
            (
                """INSERT INTO connector_audit_ops VALUES
                   ('active',17,'repair-2','repair','digest',1,2,'approved','{}','now')""",
                "CHECK",
            ),
        ):
            with pytest.raises(sqlite3.IntegrityError, match=error):
                db.execute(sql)


@pytest.mark.parametrize("value", [1.5, "unknown"])
@pytest.mark.parametrize(
    ("sql", "column"),
    [
        ("UPDATE connector_state SET rev = ?", "rev"),
        ("UPDATE connector_state SET observed_latency_ms = ?", "observed_latency_ms"),
        ("UPDATE note_connector_pins SET note_id = ?", "note_id"),
    ],
)
def test_v4_rejects_noninteger_storage(
    tmp_path: Path, sql: str, column: str, value: float | str
) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _seed(db)
        with pytest.raises(sqlite3.IntegrityError, match=rf"CHECK constraint failed:.*{column}"):
            db.execute(sql, (value,))


@pytest.mark.parametrize("table", sorted(_TABLES))
@pytest.mark.parametrize("value", ["", "   ", b"active"])
def test_v4_rejects_invalid_connector_ids(tmp_path: Path, table: str, value: str | bytes) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _seed(db)
        # Reinsert a complete, otherwise valid row to exercise each table's own CHECK.
        cursor = db.execute(f"SELECT * FROM {table} WHERE connector_id = 'active'")
        columns = [column[0] for column in cursor.description]
        row = list(cursor.fetchone())
        row[columns.index("connector_id")] = value
        placeholders = ", ".join("?" for _ in columns)
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed:.*connector_id"):
            db.execute(f"INSERT INTO {table} VALUES ({placeholders})", row)


@pytest.mark.parametrize("digest", ["a" * 63, "A" * 64, "a" * 64 + "\0", b"a" * 64])
def test_v4_rejects_invalid_field_descriptor_digest(tmp_path: Path, digest: str | bytes) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _seed(db)
        sql = """INSERT INTO field_descriptors VALUES
                 ('active',1,'other','Other','bp','1',NULL,'day','Other','','decimal',NULL,?)"""
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed:.*schema_sha256"):
            db.execute(sql, (digest,))


def _write_authority(path: Path, **fields: object) -> None:
    record = {
        "authority_revision": "original",
        "restore_generation": 7,
        "dated_at": _BEFORE,
        "revoked_grants": [{"actor_id": 17, "issuer_id": "issuer"}],
        **fields,
    }
    path.write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("invalid", [None, "active", {"active": True}, [""], ["active", 1]])
def test_authority_keeps_legacy_behavior_and_refuses_invalid_connector_ids(
    tmp_path: Path, invalid: object
) -> None:
    path = tmp_path / "authority.json"
    _write_authority(path)
    legacy = read_authority(authority_path=path, clock=lambda: _NOW)
    assert legacy.suspended_connectors == frozenset()
    assert legacy.revoked_grants == frozenset({(17, "issuer")})
    _write_authority(path, suspended_connectors=["active", "retired", "active"])
    current = read_authority(authority_path=path, clock=lambda: _NOW)
    assert current.suspended_connectors == frozenset({"active", "retired"})
    assert current.revoked_grants == legacy.revoked_grants
    _write_authority(path, suspended_connectors=invalid)
    with pytest.raises(AuthorityUnavailableError):
        read_authority(authority_path=path, clock=lambda: _NOW)


@pytest.mark.parametrize("with_state", [False, True], ids=["version-only", "with-state"])
def test_ae8_refuses_connector_only_restore_without_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, with_state: bool
) -> None:
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    live = _make_nine(tmp_path / "live")
    targets = _zones(tmp_path / "drill").files()
    destination = tmp_path / "backup"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        db.execute(_INSERT_VERSION, ("active", 1, "macro", "a" * 64, _BEFORE))
        if with_state:
            db.execute(
                "INSERT INTO connector_state (connector_id, active_version, status, updated_at)"
                " VALUES ('active', 1, 'approved', ?)",
                (_BEFORE,),
            )
    backup(live.files(), destination)
    with pytest.raises(AuthorityUnavailableError):
        restore(destination, targets)
    assert not any(path.exists() for path in targets.values())


def test_ae8_refuses_audit_only_restore_without_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    live = _make_nine(tmp_path / "live")
    targets = _zones(tmp_path / "drill").files()
    destination = tmp_path / "backup"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        db.execute(
            """INSERT INTO connector_audit_ops VALUES
               ('active',17,'repair-1','apply_repair','digest',0,1,'approved','{}',?)""",
            (_BEFORE,),
        )
    backup(live.files(), destination)
    with pytest.raises(AuthorityUnavailableError):
        restore(destination, targets)
    assert not any(path.exists() for path in targets.values())


def test_ae8_reconciles_authority_updated_before_generation_advance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live, drill = _make_nine(tmp_path / "live"), _zones(tmp_path / "drill")
    destination, path = tmp_path / "backup", tmp_path / "authority.json"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        _seed(db)
        db.execute(
            "INSERT INTO deal_entitlements VALUES ('issuer',17,'private_read',17,?)",
            (_BEFORE,),
        )
    backup(live.files(), destination)
    _write_authority(path, revoked_grants=[], reconciliation_complete=True)
    reconcile = reconciler.reconcile

    def reconcile_then_update(files, auth, *, restoring):
        reconcile(files, auth, restoring=restoring)
        if not auth.suspended_connectors:
            _write_authority(path, suspended_connectors=["active"], reconciliation_complete=True)

    monkeypatch.setattr(reconciler, "reconcile", reconcile_then_update)
    restore(destination, drill.files(), authority_path=path)
    assert read_authority(authority_path=path).generation == 8
    with closing(host.open_host_private(drill.private_dir, read_only=True)) as db:
        assert db.execute("SELECT generation FROM host_restore_state").fetchall() == [(8,)]
        assert [row[:5] for row in db.execute(_STATE)] == [
            ("active", "suspended", 2, 2, 2),
            ("other", "approved", 1, 1, 1),
            ("retired", "retired", 1, 1, 1),
        ]
        assert db.execute("SELECT * FROM deal_entitlements").fetchall() == []


def test_ae8_restores_v4_and_reconciles_external_connector_suspensions(tmp_path: Path) -> None:
    live = _make_nine(tmp_path / "live")
    drill = _zones(tmp_path / "drill")
    destination, authority_path = tmp_path / "backup", tmp_path / "authority.json"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        _seed(db)
        db.execute("INSERT INTO host_restore_state VALUES (1,7,'original')")
        assert db.execute(_STATE).fetchall() == _INITIAL
        durable = _durable_rows(db)
    backup(live.files(), destination)
    _write_authority(
        authority_path,
        authority_revision="suspended-after-backup",
        suspended_connectors=["active", "retired", "unknown"],
        reconciliation_complete=True,
    )
    restore(destination, drill.files(), authority_path=authority_path)
    auth = read_authority(authority_path=authority_path)
    assert auth.generation == 8
    with closing(host.open_host_private(drill.private_dir)) as db, db:
        _assert_v4(db)
        _assert_append_only(db)
        assert _durable_rows(db) == durable
        assert db.execute("SELECT generation FROM host_restore_state").fetchone() == (8,)
        active, other, retired = db.execute(_STATE).fetchall()
        assert active[:5] == ("active", "suspended", 2, 2, 2)
        assert datetime.fromisoformat(active[5]) > datetime.fromisoformat(_BEFORE)
        assert other == ("other", "approved", 1, 1, 1, _BEFORE)
        assert retired == ("retired", "retired", 1, 1, 1, _BEFORE)
        _reconcile_restore(db, auth)
        assert db.execute(_STATE).fetchall() == [
            ("active", "suspended", 3, 3, 3, auth.now.isoformat()),
            other,
            retired,
        ]
    with closing(host.open_host_private(live.private_dir, read_only=True)) as db:
        assert db.execute(_STATE).fetchall() == _INITIAL
        assert _durable_rows(db) == durable


def test_pg_connector_tables_use_host_append_only_grants() -> None:
    blueprint = Path(host.__file__).with_name("pg_schema.sql").read_text(encoding="utf-8")
    revokes = re.findall(r"REVOKE UPDATE, DELETE ON ([^;]+) FROM cpos_host_rw;", blueprint)
    assert {f"host_private.{table}" for table in _IMMUTABLE} <= {
        table.strip() for group in revokes for table in group.split(",")
    }
    for table in _TABLES:
        assert f"CREATE TABLE host_private.{table} (" in blueprint
        assert f"ALTER TABLE host_private.{table} " not in blueprint
