"""Offline storage cases from the frozen EX-60A-11 through EX-60A-13 examples."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

import pytest
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _rows, _zones
from test_iq_50a_schema_migration import _INSERT_VERSION, _durable_rows, _seed, _write_authority
from test_pg_schema_parity import _PG_DDL, _PG_TABLES

from deploy_workflow.accounts.screens import Store as ScreenStore
from deploy_workflow.storage_core import _open_sqlite, external_authority
from deploy_workflow.storage_core import host_private as host
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.reconciler import _reconcile_restore
from tools import backup_stores

_AT = "2026-12-01T00:00:00+00:00"
_RESTORED_AT = "2026-12-25T08:15:30+00:00"
_SEQUENCE = "SELECT value FROM schema_meta WHERE key = 'app_projection_seq'"
_TABLES = {
    "app_definitions",
    "app_state",
    "app_validation_ops",
    "app_screen_refs",
    "app_method_registry",
}
SHA = "a" * 64
_PIN = {"connectorId": "conn_rv", "descriptorVersion": 1, "fieldId": "oas_bps", "schemaSha256": SHA}
_DISCLOSURES = ("preserveWarnings", "preserveExclusions", "preserveLimitations")
_METRIC_BLOCK = {
    "blockId": "m1",
    "kind": "metric",
    "order": 0,
    "capabilityPin": _PIN,
    "methodRef": None,
    "inputBindings": [{"slot": "cohort", "from": "input:peers", "expectedKind": "cohort_ref"}],
    "display": {"density": "compact", "showWarnings": True},
    "pauseRule": None,
    "optional": False,
}
_APP = {
    "schemaVersion": 1,
    "title": "Relative value challenge",
    "purpose": "Compare spreads.",
    "subjectType": "cohort",
    "defaultCutoffPolicy": "as_of_date",
    "audienceRequest": "private",
    "inputs": [{"inputId": "peers", "kind": "cohort_ref", "required": True, "defaultRef": None}],
    "blocks": [_METRIC_BLOCK],
    "suggestedText": "",
    "outputType": "metric_summary",
    "updatePolicy": "manual",
    "essentialDisclosures": dict.fromkeys(_DISCLOSURES, True),
}
_METADATA_KEYS = ("title", "purpose", "subjectType", "defaultCutoffPolicy", "audienceRequest")
_DEFINITION = (
    "rv_app_1",
    1,
    1,
    10,
    *(_APP[key] for key in _METADATA_KEYS),
    json.dumps(_APP),
    json.dumps([_PIN]),
    "a" * 64,
    "b" * 64,
    10,
    _AT,
)


def _projection_operation(seq: int, digest: str) -> tuple[object, ...]:
    operation = ("rv_app_1", 10, f"op-{seq}", "project_screen_ref", digest * 64)
    result = {"refToken": f"ref-{seq}", "version": 1, "projectionSeq": seq}
    return (*operation, seq, seq + 1, 1, "private", json.dumps(result, separators=(",", ":")), _AT)


_OPERATION = _projection_operation(1, "c")
_PENDING_OPERATION = _projection_operation(2, "d")
_STATE = ("rv_app_1", 10, 1, "private", 3, 4, _AT)
_METHOD = ("whats-changed", "MV-1", "verified", 10, _AT)
_CLAIM = ("rv_app_1", "screen_1", 10, "ref-1", 1, 1, "projected", _AT)
_PENDING_CLAIM = ("rv_app_1", "screen_2", 10, "ref-2", 1, 2, "pending", _AT)
_SCREEN_REF = ("screen_1", 10, "ref-1", 1, 1, _AT)


def _v4_snapshot(db: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    connectors = db.execute("SELECT * FROM connector_state ORDER BY connector_id").fetchall()
    return {**_durable_rows(db), "connector_state": connectors}


def _legacy_host(folder: Path, version: int) -> dict[str, list[tuple[object, ...]]]:
    folder.mkdir(mode=0o700)
    path = folder / host.HOST_PRIVATE_FILE
    path.touch(mode=0o600)
    revisions = (host._V1, host._V2, host._V3, host._V4)
    ddl = tuple(sql for revision in revisions[:version] for sql in revision)
    with closing(_open_sqlite(path, (version, ddl), host._TABLES)) as db, db:
        db.execute("INSERT INTO note_publications VALUES (41, ?)", (_AT,))
        if version < 4:
            return {}
        _seed(db)
        return _v4_snapshot(db)


@pytest.mark.parametrize("version", [0, 1, 2, 3, 4])
def test_v5_installs_additively(tmp_path: Path, version: int) -> None:
    folder = tmp_path / "host"
    durable = _legacy_host(folder, version) if version else {}
    host.open_host_private(folder).close()
    with closing(host.open_host_private(folder, read_only=True)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        assert db.execute(_SEQUENCE).fetchall() == [("0",)]
        tables = db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")
        assert {name for (name,) in tables if name.startswith("app_")} == (
            _TABLES | {"app_shares", "app_desk_defaults"}
        )
        receipts = db.execute("SELECT * FROM note_publications").fetchall()
        assert receipts == ([(41, _AT)] if version else [])
        if version == 4:
            assert len(durable["connector_state"]) == 3
            assert _v4_snapshot(db) == durable
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(
    ("object_type", "name", "message"),
    [
        ("TABLE", "app_method_registry", "schema is incomplete"),
        ("TRIGGER", "app_validation_ops_no_replace", "missing required triggers"),
    ],
)
def test_v5_open_checks_required_objects(
    tmp_path: Path, object_type: str, name: str, message: str
) -> None:
    folder = tmp_path / "host"
    with closing(host.open_host_private(folder)) as db, db:
        db.execute(f"DROP {object_type} {name}")
    with pytest.raises(StoreError, match=message):
        host.open_host_private(folder, read_only=True).close()


def _insert(db: sqlite3.Connection, table: str, row: tuple[object, ...]) -> None:
    placeholders = ", ".join("?" for _ in row)
    db.execute(f"INSERT INTO {table} VALUES ({placeholders})", row)


@pytest.mark.parametrize("table", ["app_definitions", "app_validation_ops"])
def test_v5_refuses_all_immutable_mutations(tmp_path: Path, table: str) -> None:
    row = _DEFINITION if table == "app_definitions" else _OPERATION
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _insert(db, table, row)
        for sql in (
            f"UPDATE {table} SET app_id = 'different'",
            f"DELETE FROM {table}",
            f"INSERT OR REPLACE INTO {table} SELECT * FROM {table}",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)
        assert db.execute(f"SELECT * FROM {table}").fetchall() == [row]


@pytest.mark.parametrize("existing", ["pending", "projected"])
def test_v5_enforces_one_active_host_claim_per_screen(tmp_path: Path, existing: str) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _insert(db, "app_definitions", _DEFINITION)
        _insert(db, "app_definitions", ("other", *_DEFINITION[1:]))
        _insert(db, "app_screen_refs", (*_CLAIM[:6], existing, _AT))
        for state in ("pending", "projected"):
            with pytest.raises(sqlite3.IntegrityError, match="UNIQUE.*app_screen_refs.screen_id"):
                _insert(db, "app_screen_refs", ("other", "screen_1", 10, "ref-2", 1, 2, state, _AT))
        db.execute("UPDATE app_screen_refs SET projection_state = 'invalidated'")
        _insert(db, "app_screen_refs", ("other", "screen_1", 10, "ref-2", 1, 2, "pending", _AT))
        states = db.execute("SELECT app_id, projection_state FROM app_screen_refs ORDER BY app_id")
        assert states.fetchall() == [("other", "pending"), ("rv_app_1", "invalidated")]


def _seed_screens(db: sqlite3.Connection) -> None:
    sql = (
        "INSERT INTO screens (id, owner, record, shared, desk_default, created_at, updated_at)"
        " VALUES (?, 10, '{}', 0, 0, ?, ?)"
    )
    db.executemany(sql, [("screen_1", _AT, _AT), ("screen_2", _AT, _AT)])


@pytest.mark.parametrize("value", [None, 0, -1, 1.5, "x"])
def test_projection_sequence_requires_positive_integer(tmp_path: Path, value: object) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        _insert(db, "app_definitions", _DEFINITION)
        with pytest.raises(sqlite3.IntegrityError, match="projection_seq"):
            _insert(db, "app_screen_refs", (*_CLAIM[:5], value, *_CLAIM[6:]))
    with ScreenStore(tmp_path)._write() as db:
        _seed_screens(db)
        with pytest.raises(sqlite3.IntegrityError, match="projection_seq"):
            _insert(db, "screen_app_refs", (*_SCREEN_REF[:4], value, _AT))


@pytest.mark.parametrize("value", [1.5, "x"])
@pytest.mark.parametrize(
    ("table", "row", "columns"),
    [
        ("app_definitions", _DEFINITION, (1, 2, 3, 13)),
        ("app_validation_ops", _OPERATION, (1, 5, 6, 7)),
        ("app_state", _STATE, (1, 2, 4, 5)),
        ("app_screen_refs", _CLAIM, (2, 4)),
        ("app_method_registry", _METHOD, (3,)),
    ],
)
def test_other_host_integer_columns_reject_noninteger_storage(
    tmp_path: Path, table: str, row: tuple[object, ...], columns: tuple[int, ...], value: object
) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        if table in {"app_state", "app_screen_refs"}:
            _insert(db, "app_definitions", _DEFINITION)
        for col in columns:
            with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
                _insert(db, table, (*row[:col], value, *row[col + 1 :]))


@pytest.mark.parametrize("value", [1.5, "x"])
def test_other_screen_integer_columns_reject_noninteger_storage(
    tmp_path: Path, value: object
) -> None:
    with ScreenStore(tmp_path)._write() as db:
        _seed_screens(db)
        for col in (1, 3):
            with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
                _insert(db, "screen_app_refs", (*_SCREEN_REF[:col], value, *_SCREEN_REF[col + 1 :]))


@pytest.mark.parametrize("actor_id", [0, -1])
def test_validation_operation_actor_must_be_positive(tmp_path: Path, actor_id: int) -> None:
    error = pytest.raises(sqlite3.IntegrityError, match="actor_id")
    with closing(host.open_host_private(tmp_path / "host")) as db, db, error:
        _insert(db, "app_validation_ops", (_OPERATION[0], actor_id, *_OPERATION[2:]))


@pytest.mark.parametrize("value", ["a" * 63, "A" * 64, "z" * 64, "a" * 64 + "\x00", b"a" * 64])
def test_app_digests_require_exact_lowercase_hex_text(tmp_path: Path, value: object) -> None:
    with closing(host.open_host_private(tmp_path / "host")) as db, db:
        for col, name in ((11, "definition_sha256"), (12, "catalogue_digest")):
            with pytest.raises(sqlite3.IntegrityError, match=name):
                _insert(db, "app_definitions", (*_DEFINITION[:col], value, *_DEFINITION[col + 1 :]))
        with pytest.raises(sqlite3.IntegrityError, match="payload_digest"):
            _insert(db, "app_validation_ops", (*_OPERATION[:4], value, *_OPERATION[5:]))


def test_pg_projection_counter_and_append_only_permissions() -> None:
    assert "INSERT INTO host_private.schema_meta VALUES ('app_projection_seq', '0');" in _PG_DDL
    refs = _PG_TABLES["host_private", "app_screen_refs"]
    assert "projection_seq BIGINT NOT NULL CHECK (projection_seq > 0)" in refs
    revoke = (
        "REVOKE UPDATE, DELETE ON host_private.app_definitions, host_private.app_validation_ops "
        "FROM cpos_host_rw;"
    )
    assert revoke in " ".join(_PG_DDL.split())


def test_screen_ref_has_only_opaque_fields_and_cascades(tmp_path: Path) -> None:
    store = ScreenStore(tmp_path)
    with store._write() as db:
        _seed_screens(db)
        db.execute("DROP TABLE screen_app_refs")
    before = _rows(tmp_path / "screens.db", "SELECT * FROM screens ORDER BY id")
    with store._write() as db:
        _insert(db, "screen_app_refs", _SCREEN_REF)
        columns = db.execute("SELECT name FROM pragma_table_info('screen_app_refs')")
        expected = "screen_id owner ref_token app_version projection_seq updated_at"
        assert [row[0] for row in columns] == expected.split()
    assert _rows(tmp_path / "screens.db", "SELECT * FROM screens ORDER BY id") == before
    store.delete(10, "screen_1")
    assert _rows(tmp_path / "screens.db", "SELECT * FROM screen_app_refs") == []


def _seed_apps(db: sqlite3.Connection) -> None:
    _insert(db, "app_definitions", _DEFINITION)
    _insert(db, "app_state", _STATE)
    _insert(db, "app_validation_ops", _OPERATION)
    _insert(db, "app_validation_ops", _PENDING_OPERATION)
    _insert(db, "app_screen_refs", _CLAIM)
    _insert(db, "app_screen_refs", _PENDING_CLAIM)
    _insert(db, "app_method_registry", _METHOD)
    db.execute("UPDATE schema_meta SET value = '2' WHERE key = 'app_projection_seq'")


@pytest.mark.parametrize(
    ("table", "row"), [("app_method_registry", _METHOD), ("app_validation_ops", _OPERATION)]
)
def test_app_only_restore_refuses_missing_authority(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, table: str, row: tuple[object, ...]
) -> None:
    assert _TABLES <= backup_stores._AUTHORITY_STATE_TABLE_SQL.keys()
    monkeypatch.delenv(external_authority.AUTHORITY_ENV, raising=False)
    live = _make_nine(tmp_path / "live")
    destination, targets = tmp_path / "backup", _zones(tmp_path / "drill").files()
    with closing(host.open_host_private(live.private_dir)) as db, db:
        _insert(db, table, row)
    backup_stores.backup(live.files(), destination)
    with pytest.raises(external_authority.AuthorityUnavailableError):
        backup_stores.restore(destination, targets)
    assert not any(path.exists() for path in targets.values())


class _AuthorityClock(datetime):
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> datetime:
        return cls.fromisoformat(_RESTORED_AT).astimezone(tz)


def test_authorized_restore_invalidates_host_claims_and_preserves_screen_fence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(external_authority, "datetime", _AuthorityClock)
    live = _make_nine(tmp_path / "live")
    drill = _zones(tmp_path / "drill")
    destination, authority_path = tmp_path / "backup", tmp_path / "authority.json"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        _seed_apps(db)
        for connector, status in (("conn_rv", "approved"), ("retired", "retired")):
            db.execute(_INSERT_VERSION, (connector, 1, "macro", "a" * 64, _AT))
            db.execute(
                "INSERT INTO connector_state (connector_id, active_version, status, updated_at)"
                " VALUES (?, 1, ?, ?)",
                (connector, status, _AT),
            )
        db.execute("INSERT INTO host_restore_state VALUES (1, 7, 'original')")
    with ScreenStore(live.accounts_dir)._write() as db:
        _seed_screens(db)
        _insert(db, "screen_app_refs", _SCREEN_REF)
    backup_stores.backup(live.files(), destination)
    _write_authority(
        authority_path, suspended_connectors=["conn_rv", "retired"], reconciliation_complete=True
    )
    backup_stores.restore(destination, drill.files(), authority_path=authority_path)
    auth = external_authority.read_authority(authority_path=authority_path)
    assert auth.generation == 8
    assert _rows(drill.files()["screens.db"], "SELECT * FROM screen_app_refs") == [_SCREEN_REF]
    with closing(host.open_host_private(drill.private_dir)) as db, db:
        assert db.execute("SELECT generation FROM host_restore_state").fetchone() == (8,)
        assert db.execute(_SEQUENCE).fetchone() == ("2",)
        assert db.execute("SELECT * FROM app_definitions").fetchall() == [_DEFINITION]
        operations = db.execute("SELECT * FROM app_validation_ops ORDER BY operation_id")
        assert operations.fetchall() == [_OPERATION, _PENDING_OPERATION]
        assert db.execute("SELECT * FROM app_method_registry").fetchall() == [_METHOD]
        _assert_restored_claims(db)
        _reconcile_restore(db, replace(auth, now=auth.now + timedelta(days=1)))
        _assert_restored_claims(db)


def _assert_restored_claims(db: sqlite3.Connection) -> None:
    state = db.execute("SELECT active_version, rev, invalidation_seq FROM app_state")
    assert state.fetchall() == [(1, 3, 5)]
    claims = db.execute("SELECT * FROM app_screen_refs ORDER BY screen_id").fetchall()
    assert claims == [
        (*_CLAIM[:6], "invalidated", _RESTORED_AT),
        (*_PENDING_CLAIM[:6], "invalidated", _RESTORED_AT),
    ]
    status = db.execute("SELECT connector_id, status FROM connector_state ORDER BY connector_id")
    assert status.fetchall() == [
        ("conn_rv", "suspended"),
        ("retired", "retired"),
    ]
