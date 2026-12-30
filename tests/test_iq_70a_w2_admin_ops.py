"""W2-E03 and W2-E04 against the real Admin HTTP server and nine SQLite stores."""

import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path
from threading import Barrier
from typing import Any, NamedTuple, Unpack
from unittest.mock import Mock, call

import pytest
from test_ae8_storage_isolation_backup_answer_key import _rows, _zones, local_appdata
from test_iq_50a_schema_migration import _write_authority
from test_iq_70a_ops_health import _sql
from test_p4_01e_wiring import MAINT, _request
from test_p4_01e_wiring import app as admin_server

import react_frontend
from deploy_vii.platform_io import regular_open
from deploy_workflow.storage_core import ops_health
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, Authority
from deploy_workflow.storage_core.protocols import StoreError
from react_frontend import Server, routes_admin_ops
from react_frontend import iq as iq_routes
from react_frontend.coverage_engine.authz import Principal
from tools import backup_stores

__all__ = ("admin_server", "local_appdata")
OVERVIEW = "/admin/api/overview"
DRILL = MAINT + "restore-drill"
PINS = "SELECT generation, authority_revision FROM host_restore_state WHERE singleton = 1"
MARKER = "private marker payload USD"
SIGNAL_LAG = {"index": "fts_signal_authority_unavailable", "reason": "Authority unavailable."}


class AdminApp(NamedTuple):
    server: Server
    admin: str
    files: dict[str, Path]
    authority: Path

    def request(self, method: str, path: str, body: object = None) -> tuple[int, dict[str, Any]]:
        data = json.dumps({} if body is None else body).encode()
        status, _, raw = _request(self.server, method, path, self.admin, data)
        return status, json.loads(raw)

    def get(self, path: str) -> dict[str, Any]:
        status, body = self.request("GET", path)
        assert status == 200
        return body

    @property
    def backup_dir(self) -> Path:
        return self.files["host_private.db"].parent / "backups"

    def backup(self) -> Path:
        status, receipt = self.request("POST", MAINT + "backup")
        assert (status, receipt["message"]) == (200, "Verified backup of all nine stores.")
        return max(self.backup_dir.glob("backup-[0-9]*"))


@pytest.fixture(name="app")
def _app(admin_server: tuple[Server, str, str], tmp_path: Path) -> AdminApp:
    files = _zones(tmp_path).files()
    _sql(files["host_private.db"], "INSERT INTO host_restore_state VALUES (1, 7, 'original')")
    return AdminApp(*admin_server[:2], files, tmp_path / "authority.json")


def _insert_pending_watchlist(app: AdminApp) -> None:
    sql = f"""INSERT INTO watchlists(id,owner,name,kind,items,shared,desk_default,preset,created_at,
        updated_at,pending_marker) VALUES ('w',1,'w','issuers','[]',0,0,0,'','','{MARKER}')"""
    _sql(app.files["watchlists.db"], sql)


def test_w2_e03_overview_health(app: AdminApp, monkeypatch: pytest.MonkeyPatch) -> None:
    _insert_pending_watchlist(app)
    authority_before = _live_pins(app)
    sidecars = [db.with_name(db.name + s) for db in app.files.values() for s in ("-wal", "-shm")]
    before = {path for path in sidecars if path.exists()}
    body = app.get(OVERVIEW)
    assert {path for path in sidecars if path.exists()} == before
    assert not any(path.name.startswith(("accounts.db-", "watchlists.db-")) for path in before)
    assert _live_pins(app) == authority_before
    assert len(body["stores"]) == 9
    assert {row["status"] for row in body["stores"]} == {"healthy"}
    assert body["k12Health"] == {
        "status": "degraded",
        "authorityComplete": True,
        "authorityRevision": "original",
        "schemaMismatches": [],
        "missingEditions": [],
        "ftsLag": [SIGNAL_LAG],
        "pendingMarkers": [{"store": "watchlists.db", "kind": "pending_watchlists", "count": 1}],
    }
    rendered = json.dumps(body)
    assert MARKER not in rendered and not routes_admin_ops._FORBIDDEN_COPY.search(rendered)
    _write_authority(app.authority, authority_revision="USD", reconciliation_complete=True)
    for revision in ("Unavailable", None):
        health = (body := app.get(OVERVIEW))["k12Health"]
        assert health["status"] == "unhealthy" and health["authorityComplete"] is False
        assert health["authorityRevision"] == revision
        assert {"name": "host_private.db", "status": "healthy"} in body["stores"]
        assert "USD" not in json.dumps(body)
        monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    _sql(app.files["host_private.db"], "UPDATE host_restore_state SET authority_revision = ' '")
    body = app.get(OVERVIEW)
    assert body["k12Health"]["authorityComplete"] is False
    assert body["k12Health"]["status"] == "unhealthy"
    assert {"name": "host_private.db", "status": "unavailable"} in body["stores"]
    app.files["screens.db"].with_name("screens.db-wal").write_bytes(b"stray-wal")
    _sql(app.files["watchlists.db"], "DROP TABLE watchlists")
    health = app.get(OVERVIEW)["k12Health"]
    assert "screens.db" in {row["store"] for row in health["schemaMismatches"]}
    assert not app.files["screens.db"].with_name("screens.db-shm").exists()
    assert [row["kind"] for row in health["pendingMarkers"]] == ["pending_marker_table_missing"]


@pytest.mark.parametrize("iq_refused", [False, True])
def test_w2_e03_overview_distinguishes_refused_iq_from_unconfigured_signal(
    app: AdminApp, iq_refused: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    maintenance = react_frontend._admin_maintenance_request

    def request_with_store_states(
        handler: react_frontend._SignalReplies,
        path: str,
        routes: react_frontend._AppRoutes,
        principal: Principal,
    ) -> None:
        iq = iq_routes.Off("not_this_build") if iq_refused else routes.iq
        maintenance(handler, path, routes._replace(iq=iq, signal=None), principal)

    monkeypatch.setattr(react_frontend, "_admin_maintenance_request", request_with_store_states)
    body = app.get(OVERVIEW)
    assert {"name": "signal.db", "status": "not_configured"} in body["stores"]
    iq_status = "unavailable" if iq_refused else "healthy"
    assert {"name": "iq.db", "status": iq_status} in body["stores"]
    assert body["k12Health"]["status"] == ("unhealthy" if iq_refused else "degraded")
    assert body["k12Health"]["ftsLag"] == [SIGNAL_LAG]
    finding = {"store": "iq.db", "reason": "Store refused at startup (not_this_build)."}
    assert body["k12Health"]["schemaMismatches"] == ([finding] if iq_refused else [])


def test_w2_e03_overview_keeps_snapshots_private(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    shared_dir = app.files["shared_catalog.db"].parent
    monkeypatch.setattr(tempfile, "tempdir", str(shared_dir))
    scratch = Mock(wraps=tempfile.TemporaryDirectory)
    monkeypatch.setattr(routes_admin_ops, "TemporaryDirectory", scratch)

    body = app.get(OVERVIEW)

    assert body["k12Health"]["schemaMismatches"] == []
    scratch.assert_called_once_with(
        prefix="credit-os-k12-", dir=app.files["host_private.db"].parent.resolve()
    )
    assert list(shared_dir.glob("credit-os-k12-*")) == []


@pytest.mark.parametrize("block_accounts", [False, True], ids=["host-only", "both"])
def test_w2_e03_overview_handles_unwritable_snapshot_dirs(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch, block_accounts: bool
) -> None:
    host_dir = app.files["host_private.db"].parent.resolve()
    accounts_dir = app.files["accounts.db"].parent.resolve()
    shared_dir = app.files["shared_catalog.db"].parent
    monkeypatch.setattr(tempfile, "tempdir", str(shared_dir))

    def make_scratch(*, prefix: str, dir: Path | None = None) -> tempfile.TemporaryDirectory[str]:
        if dir == host_dir or (block_accounts and dir == accounts_dir):
            raise PermissionError("Snapshot directory is unwritable")
        return tempfile.TemporaryDirectory(prefix=prefix, dir=dir)

    scratch = Mock(side_effect=make_scratch)
    monkeypatch.setattr(routes_admin_ops, "TemporaryDirectory", scratch)

    body = app.get(OVERVIEW)

    assert scratch.call_args_list == [
        call(prefix="credit-os-k12-", dir=host_dir),
        call(prefix="credit-os-k12-", dir=accounts_dir),
    ]
    assert list(shared_dir.glob("credit-os-k12-*")) == []
    assert list(accounts_dir.glob("credit-os-k12-*")) == []
    health = body["k12Health"]
    store_names = {name.removeprefix("_engine/") for name in app.files}
    statuses = {row["name"]: row["status"] for row in body["stores"]}
    if block_accounts:
        assert health["status"] == "unhealthy"
        assert health["authorityComplete"] is False
        findings = {row["store"]: row["reason"] for row in health["schemaMismatches"]}
        assert findings == dict.fromkeys(app.files, "Private snapshot directory unavailable.")
        assert statuses == dict.fromkeys(store_names, "unavailable")
    else:
        assert health["schemaMismatches"] == []
        assert health["authorityComplete"] is True
        assert statuses == dict.fromkeys(store_names, "healthy")


@pytest.mark.skipif(os.name != "posix", reason="requires POSIX directory permissions")
def test_w2_e03_overview_skips_nonprivate_snapshot_directory(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    host_dir = app.files["host_private.db"].parent
    accounts_dir = app.files["accounts.db"].parent.resolve()
    scratch = Mock(wraps=tempfile.TemporaryDirectory)
    monkeypatch.setattr(routes_admin_ops, "TemporaryDirectory", scratch)

    host_dir.chmod(0o755)
    try:
        body = app.get(OVERVIEW)
    finally:
        host_dir.chmod(0o700)

    scratch.assert_called_once_with(prefix="credit-os-k12-", dir=accounts_dir)
    assert body["k12Health"]["schemaMismatches"] == []
    assert list(accounts_dir.glob("credit-os-k12-*")) == []


@pytest.mark.parametrize("inside_shared", [False, True], ids=["missing", "shared"])
def test_w2_e03_without_private_snapshot_root_closes_stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, inside_shared: bool
) -> None:
    shared_dir = tmp_path / "shared"
    private_dir = shared_dir / "nested" if inside_shared else tmp_path / "missing"
    shared_dir.mkdir(mode=0o700)
    if inside_shared:
        private_dir.mkdir(mode=0o700)
    monkeypatch.setattr(tempfile, "tempdir", str(shared_dir))
    scratch = Mock(side_effect=AssertionError("Overview must not create a scratch directory"))
    monkeypatch.setattr(routes_admin_ops, "TemporaryDirectory", scratch)
    stores = {
        "host_private.db": (shared_dir if inside_shared else private_dir) / "host_private.db",
        "accounts.db": private_dir / "accounts.db",
        "shared_catalog.db": shared_dir / "shared_catalog.db",
    }

    report = routes_admin_ops.evaluate_live_k12_health(
        stores, refused_stores={"iq.db": "not_this_build"}
    )

    scratch.assert_not_called()
    assert list(shared_dir.glob("credit-os-k12-*")) == []
    assert report.status == "unhealthy"
    assert report.reads_closed_stores == frozenset({*stores, "iq.db"})
    assert {(finding.store, finding.code) for finding in report.findings} == {
        ("accounts.db", "snapshot_inconsistent"),
        ("host_private.db", "snapshot_inconsistent"),
        ("host_private.db", "authority_unreconciled"),
        ("shared_catalog.db", "snapshot_inconsistent"),
        ("iq.db", "schema_mismatch"),
    }


def test_pending_marker_check_failure_projects_null_count_and_reason() -> None:
    finding = ops_health.HealthFinding(
        "screens.db", "pending_marker_check_failed", "degraded", "screens"
    )
    report = ops_health.HealthReport("degraded", frozenset(), (finding,))
    assert routes_admin_ops.project_k12_health(report)["pendingMarkers"] == [
        {
            "store": "screens.db",
            "kind": "pending_marker_check_failed",
            "count": None,
            "reason": "screens",
        }
    ]


@pytest.mark.parametrize(
    "invalid",
    [
        {"restore_generation": 1 << 63},
        {"disabled_accounts": [1 << 63]},
        {"revoked_grants": [{"actor_id": 1 << 63, "issuer_id": "issuer"}]},
        {"revoked_desk_memberships": [{"actor_id": 1 << 63, "desk_id": "credit"}]},
        {"revoked_feature_grants": [{"actor_id": 1 << 63, "feature": "iq_workspace_preview"}]},
    ],
)
def test_oversized_authority_integer_records_failed_restore_drill(
    app: AdminApp, invalid: dict[str, object]
) -> None:
    app.backup()
    _write_authority(app.authority, reconciliation_complete=True, **invalid)
    before = _live_pins(app)
    status, receipt = app.request("POST", DRILL, {"reason": "Verify oversized authority IDs"})
    assert (status, receipt["ok"], receipt["status"]) == (500, False, "failed")
    assert receipt["message"] == "Could not complete restore-drill."
    assert _live_pins(app) == before
    sql = """SELECT target, reason, json_extract(after_json, '$.status')
             FROM adm_audit_log WHERE action = 'maintenance_job' AND target = 'restore-drill'"""
    assert _rows(app.files["host_private.db"], sql) == [
        ("restore-drill", "Verify oversized authority IDs", "failed")
    ]


def test_failed_restore_drill_keeps_its_failure_when_audit_is_unavailable(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    selected = app.backup()
    (selected / "manifest.json").write_text("{}")
    audit = Mock(return_value=False)
    monkeypatch.setattr(routes_admin_ops, "_record_maintenance", audit)
    status, receipt = app.request("POST", DRILL, {"reason": "Verify failed audit"})
    assert audit.call_args.args[3]["status"] == "failed"
    assert status == 500
    assert receipt == {
        "ok": False,
        "status": "failed",
        "message": "Could not complete restore-drill.",
        "log": "The maintenance history could not be updated.",
    }


@pytest.mark.parametrize("during_copy", [False, True], ids=["before-health", "during-copy"])
def test_w2_e03_concurrent_wal_open_does_not_fail_overview(
    app: AdminApp, during_copy: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = app.files["accounts.db"].resolve()
    wal, shm = (live.with_name(live.name + suffix) for suffix in ("-wal", "-shm"))
    assert not wal.exists() and not shm.exists()
    evaluate = ops_health.evaluate_ops_health
    progress = backup_stores._backup_progress
    finding_codes: list[str] = []
    opened_live = False
    open_store = Mock(wraps=backup_stores._open)
    monkeypatch.setattr(backup_stores, "_open", open_store)

    with ExitStack() as connections:

        def open_live() -> None:
            nonlocal opened_live
            assert not wal.exists() and not shm.exists()
            db = connections.enter_context(closing(sqlite3.connect(live, check_same_thread=False)))
            assert db.execute("SELECT 1 FROM main.sqlite_schema LIMIT 1").fetchone() == (1,)
            assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert shm.exists()
            opened_live = True

        def open_on_progress(status: int, remaining: int, total: int) -> None:
            progress(status, remaining, total)
            if not opened_live:
                open_live()

        def evaluate_with_live_connection(
            store_paths: Mapping[str, Path],
            authority: Authority | None = None,
            **options: Unpack[ops_health.EvaluateOptions],
        ) -> ops_health.HealthReport:
            if not during_copy:
                open_live()
            report = evaluate(store_paths, authority, **options)
            finding_codes.extend(finding.code for finding in report.findings)
            return report

        if during_copy:
            monkeypatch.setattr(backup_stores, "_backup_progress", open_on_progress)
        monkeypatch.setattr(ops_health, "evaluate_ops_health", evaluate_with_live_connection)
        status, body = app.request("GET", OVERVIEW)
        assert status == 200
        assert body["k12Health"]["schemaMismatches"] == []
        assert "snapshot_inconsistent" not in finding_codes
        assert opened_live and shm.exists()

    modes = [call.args[1] for call in open_store.call_args_list if call.args[0] == live]
    assert modes == (["ro&immutable=1", "ro"] if during_copy else ["ro&immutable=1"])


def _publish(app: AdminApp, digest: str, revision: str = "'revision-7'") -> None:
    sql = f"""INSERT INTO deliv_revisions VALUES ({revision},'i','run','digest',1,
             'public','','published',0,1,NULL,'{{}}','{digest}','')"""
    _sql(app.files["host_private.db"], sql)


def test_w2_e03_checkpoint_during_probe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    live = tmp_path.resolve() / "accounts.db"
    query = "SELECT value FROM sample ORDER BY value"
    _sql(live, "PRAGMA journal_mode=WAL; CREATE TABLE sample(value); INSERT INTO sample VALUES (1)")
    open_store = backup_stores._open
    modes = []

    def open_during_checkpoint(path: Path, mode: str, timeout: float = 5.0) -> sqlite3.Connection:
        db = open_store(path, mode, timeout)
        modes.append(mode)
        if mode == "ro&immutable=1":
            assert db.execute(query).fetchall() == [(1,)]
            with closing(sqlite3.connect(live, autocommit=True)) as writer:
                writer.execute("INSERT INTO sample VALUES (2)")
                assert writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone() == (0, 0, 0)
            assert not backup_stores._has_sidecars(live)
        return db

    monkeypatch.setattr(backup_stores, "_open", open_during_checkpoint)
    snapshot = routes_admin_ops._snapshot_live_store("snapshot.db", live, tmp_path)
    assert modes == ["ro&immutable=1", "ro"]
    assert snapshot == tmp_path / "snapshot.db"
    assert _rows(snapshot, query, "ro&immutable=1") == [(1,), (2,)]


def test_w2_e03_wal_journal_remains_visible(app: AdminApp, monkeypatch: pytest.MonkeyPatch) -> None:
    live = app.files["accounts.db"]
    evaluate = routes_admin_ops.evaluate_live_k12_health

    def evaluate_with_journal(*args: Any, **kwargs: Any) -> ops_health.HealthReport:
        assert not backup_stores._has_sidecars(live)
        live.with_name("accounts.db-journal").write_bytes(b"nonempty rollback journal")
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(routes_admin_ops, "evaluate_live_k12_health", evaluate_with_journal)
    health = app.get(OVERVIEW)["k12Health"]
    assert health["status"] == "unhealthy"
    assert health["schemaMismatches"] == [
        {"store": "accounts.db", "reason": "Hot rollback journal requires recovery."}
    ]


def test_w2_e03_retries_after_immutable_open_error(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = app.files["accounts.db"].resolve()
    open_store = backup_stores._open
    modes: list[str] = []

    def open_with_probe_error(path: Path, mode: str, timeout: float = 5.0) -> sqlite3.Connection:
        if path == live:
            modes.append(mode)
            if mode == "ro&immutable=1":
                raise sqlite3.DatabaseError("Immutable probe failed.")
        return open_store(path, mode, timeout)

    monkeypatch.setattr(backup_stores, "_open", open_with_probe_error)
    health = app.get(OVERVIEW)["k12Health"]
    assert modes == ["ro&immutable=1", "ro"]
    assert health["schemaMismatches"] == []


@pytest.mark.parametrize("after_copy", [False, True])
def test_w2_e03_wal_to_delete_transition_remains_visible(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch, after_copy: bool
) -> None:
    live = app.files["accounts.db"]
    write = routes_admin_ops._write_wal_snapshot
    attempts = 0

    def switch_to_delete() -> None:
        with closing(sqlite3.connect(live)) as writer:
            assert writer.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)

    def write_during_transition(reader: sqlite3.Connection, target: Path) -> Path:
        nonlocal attempts
        if target.name != "accounts.db":
            return write(reader, target)
        attempts += 1
        if attempts == 1:
            if not after_copy:
                switch_to_delete()
            raise StoreError("Scratch copy failed ahead of the WAL fallback.")
        snapshot = write(reader, target)
        reader.close()
        switch_to_delete()
        return snapshot

    monkeypatch.setattr(routes_admin_ops, "_write_wal_snapshot", write_during_transition)
    health = app.get(OVERVIEW)["k12Health"]
    assert attempts == (2 if after_copy else 1)
    assert health["status"] == "unhealthy"
    assert health["schemaMismatches"] == [
        {"store": "accounts.db", "reason": "Required schema does not match."}
    ]
    assert not backup_stores._has_sidecars(live)


@pytest.mark.parametrize("fail_retry", [False, True])
def test_w2_e03_snapshot_copy_failure(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch, fail_retry: bool
) -> None:
    assert not backup_stores._has_sidecars(app.files["accounts.db"])
    write = routes_admin_ops._write_wal_snapshot
    attempts = 0

    def write_with_failure(reader: sqlite3.Connection, target: Path) -> Path:
        nonlocal attempts
        if target.name == "accounts.db":
            attempts += 1
            if attempts == 1 or fail_retry:
                raise StoreError("Scratch copy failed.")
        return write(reader, target)

    monkeypatch.setattr(routes_admin_ops, "_write_wal_snapshot", write_with_failure)
    body = app.get(OVERVIEW)
    assert attempts == 2
    reason = "Live WAL snapshot failed; isolated copy required."
    findings = [{"store": "accounts.db", "reason": reason}] if fail_retry else []
    assert body["k12Health"]["status"] == ("unhealthy" if fail_retry else "degraded")
    assert body["k12Health"]["schemaMismatches"] == findings
    store_status = "unavailable" if fail_retry else "healthy"
    assert {"name": "accounts.db", "status": store_status} in body["stores"]


@pytest.mark.parametrize("authority_configured", [True, False])
def test_w2_e03_host_snapshot_failure_marks_authority_incomplete(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch, authority_configured: bool
) -> None:
    _publish(app, "a" * 64)
    baseline = app.get(OVERVIEW)["k12Health"]
    assert baseline["authorityComplete"] is True
    assert baseline["missingEditions"] == [
        {"revisionId": "revision-7", "reason": "Edition file is missing."}
    ]
    if not authority_configured:
        monkeypatch.delenv(AUTHORITY_ENV)
    assert not backup_stores._has_sidecars(app.files["host_private.db"])
    write = routes_admin_ops._write_wal_snapshot

    def write_with_host_error(reader: sqlite3.Connection, target: Path) -> Path:
        if target.name == "host_private.db":
            raise StoreError("Host snapshot copy failed.")
        return write(reader, target)

    monkeypatch.setattr(routes_admin_ops, "_write_wal_snapshot", write_with_host_error)
    health = app.get(OVERVIEW)["k12Health"]
    assert health["status"] == "unhealthy"
    assert health["authorityComplete"] is False
    assert "host_private.db" in {row["store"] for row in health["schemaMismatches"]}
    assert health["missingEditions"] == []


def test_w2_e03_recheck_live_paths_before_wal_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    live = tmp_path.resolve() / "accounts.db"
    open_store = backup_stores._open

    def open_then_link(path: Path, mode: str, timeout: float = 5.0) -> sqlite3.Connection:
        db = open_store(path, mode, timeout)
        if mode == "ro&immutable=1":
            os.link(live, live.with_suffix(".alias"))
        return db

    with closing(sqlite3.connect(live)) as writer:
        writer.executescript("PRAGMA journal_mode=WAL; CREATE TABLE sample(value)")
        assert live.with_name("accounts.db-wal").exists()
        monkeypatch.setattr(backup_stores, "_open", open_then_link)
        with pytest.raises(StoreError, match="regular file"):
            routes_admin_ops._snapshot_live_store("snapshot.db", live, tmp_path)


def _publish_library_run(app: AdminApp) -> None:
    digest = "a" * 64
    sql = f"""INSERT INTO runs VALUES ('pub','pub',NULL,'i',NULL,'Issuer',NULL,NULL,NULL,NULL,
             'public',NULL,NULL,NULL,1,1,0,'','','','{digest}','','{{}}','{{}}','[]','[]','')"""
    _sql(app.files["library.db"], sql)


def test_w2_e03_failed_snapshots_excluded_from_markers_and_indexes(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    _insert_pending_watchlist(app)
    _publish_library_run(app)
    baseline = app.get(OVERVIEW)["k12Health"]
    assert baseline["pendingMarkers"] == [
        {"store": "watchlists.db", "kind": "pending_watchlists", "count": 1}
    ]
    assert baseline["ftsLag"][0]["index"] == "fts_public_lag"
    attempts = {"watchlists.db": 0, "library.db": 0}
    write = routes_admin_ops._write_wal_snapshot

    def write_with_failures(reader: sqlite3.Connection, target: Path) -> Path:
        if target.name in attempts:
            attempts[target.name] += 1
            raise StoreError("Scratch copy failed.")
        return write(reader, target)

    monkeypatch.setattr(routes_admin_ops, "_write_wal_snapshot", write_with_failures)
    health = app.get(OVERVIEW)["k12Health"]
    assert attempts == {"watchlists.db": 2, "library.db": 2}
    assert health["status"] == "unhealthy"
    assert health["pendingMarkers"] == []
    assert health["ftsLag"] == [
        {"index": "fts_public_authority_unavailable", "reason": "Authority unavailable."},
        SIGNAL_LAG,
    ]
    reason = "Live WAL snapshot failed; isolated copy required."
    assert health["schemaMismatches"] == [{"store": name, "reason": reason} for name in attempts]


@pytest.mark.parametrize("kind", ["library", "text", "blob"])
def test_w2_e03_published_content_health(app: AdminApp, kind: str) -> None:
    if kind == "library":
        _publish_library_run(app)
        reason = "Index membership or revisions are stale. Rebuild required."
        key, rows = "ftsLag", [{"index": "fts_public_lag", "reason": reason}, SIGNAL_LAG]
    else:
        _publish(app, "a" * 64, "CAST('opaque-id' AS BLOB)" if kind == "blob" else "'revision-7'")
        rev = "Unavailable" if kind == "blob" else "revision-7"
        key, rows = "missingEditions", [{"revisionId": rev, "reason": "Edition file is missing."}]
    status, _, raw = _request(app.server, "GET", OVERVIEW, app.admin)
    assert status == 200 and b"opaque-id" not in raw
    body = json.loads(raw)
    assert (health := body["k12Health"])["status"] == "unhealthy" and health[key] == rows
    if kind == "library":
        assert [row["status"] for row in body["stores"]] == ["healthy"] * 9


@pytest.mark.parametrize("invalid_digest", ["CAST(X'FF' AS TEXT)", "X'FF'"], ids=["text", "blob"])
def test_w2_e03_published_edition_lookup_failure_is_unhealthy(
    app: AdminApp, invalid_digest: str
) -> None:
    baseline = app.get(OVERVIEW)
    assert {"name": "host_private.db", "status": "healthy"} in baseline["stores"]
    assert baseline["k12Health"]["status"] == "degraded"
    assert baseline["k12Health"]["missingEditions"] == []
    _publish(app, "a" * 64)
    _sql(app.files["host_private.db"], f"UPDATE deliv_revisions SET html_sha256 = {invalid_digest}")

    status, body = app.request("GET", OVERVIEW)
    assert status == 200
    assert (health := body["k12Health"])["status"] == "unhealthy"
    assert health["missingEditions"] == [
        {
            "revisionId": "Unavailable",
            "reason": "Published edition references could not be verified.",
        }
    ]


def _live_pins(app: AdminApp) -> tuple[bytes, list[object]]:
    return app.authority.read_bytes(), _rows(app.files["host_private.db"], PINS)


def test_w2_e04_restore_drill_rejects_invalid_input(app: AdminApp) -> None:
    older = app.backup()
    shutil.copytree(older, older.with_name("backup-..existing"))
    invalid_ids: list[object] = ["../evil", "backup-..", "backup-..existing", "backup-missing", 42]
    if os.name != "nt":
        older.with_name("backup-link").symlink_to(older, target_is_directory=True)
        invalid_ids.append("backup-link")
    with routes_admin_ops._MAINTENANCE_LOCK:
        for payload in ({}, {"reason": "   "}, {"reason": 17}):
            assert app.request("POST", DRILL, payload) == (400, {"error": "reason_required"})
        for invalid_id in invalid_ids:
            payload = {"reason": "valid", "backup_id": invalid_id}
            assert app.request("POST", DRILL, payload) == (400, {"error": "invalid_backup_id"})
    assert app.request("POST", DRILL, {"reason": "x" * (16 * 1024)})[0] == 413


@pytest.mark.parametrize("hidden", ["\u0000", "\u200b", "\ufeff"])
def test_w2_e04_restore_drill_rejects_invisible_reason_characters(
    app: AdminApp, hidden: str
) -> None:
    for reason in (hidden, f"Quarterly{hidden} drill", "x" * 500 + hidden):
        assert app.request("POST", DRILL, {"reason": reason}) == (400, {"error": "invalid_request"})
    assert app.get(MAINT + "jobs")["logs"] == []


@pytest.mark.parametrize("hidden", ["\u034f", "\ufe0f"])
def test_w2_e04_restore_drill_rejects_blank_truncated_reason(app: AdminApp, hidden: str) -> None:
    for reason in (hidden, hidden * 500 + "Quarterly drill"):
        assert app.request("POST", DRILL, {"reason": reason}) == (400, {"error": "reason_required"})


@pytest.mark.parametrize("stale_cache", [False, True])
def test_w2_e04_status_retries_transient_edition_read_failure(
    app: AdminApp, stale_cache: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"<html>Published report</html>"
    digest = hashlib.sha256(content).hexdigest()
    edition = app.files["host_private.db"].parent / "editions" / f"{digest}.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(content)
    _publish(app, digest)
    folder = app.backup().resolve()
    archived_edition = folder / "editions" / edition.name

    def fail_edition_open(path: Path, open_flags: int) -> int:
        if path == archived_edition:
            raise PermissionError("Edition temporarily unreadable.")
        return regular_open(path, open_flags)

    status_url = MAINT + "status"
    cache = routes_admin_ops._VERIFIED_BACKUP_CACHE
    if stale_cache:
        assert app.get(status_url)["backups"][0]["verified"] is True
        info = archived_edition.stat()
        os.utime(archived_edition, ns=(info.st_atime_ns, info.st_mtime_ns - 1_000_000_000))
    with monkeypatch.context() as patch:
        patch.setattr(ops_health, "regular_open", fail_edition_open)
        failed = app.get(status_url)
        assert failed["backups"][0]["verified"] is False
        assert failed["lastVerifiedBackup"] is None
        assert folder not in cache
    recovered = app.get(status_url)
    assert recovered["backups"][0]["verified"] is True
    assert recovered["lastVerifiedBackup"]["id"] == folder.name
    assert cache[folder][1] == (True, recovered["lastVerifiedBackup"]["verifiedAt"])


def test_w2_e04_status_caches_all_backups(app: AdminApp, monkeypatch: pytest.MonkeyPatch) -> None:
    older = app.backup()
    newer = app.backup()
    os.utime(older / "manifest.json", ((newer / "manifest.json").stat().st_mtime + 60,) * 2)
    copies = [older.with_name(f"backup-20000101T000000{i:06}Z-copy") for i in reversed(range(64))]
    for copy in copies:
        shutil.copytree(older, copy)
    verify = Mock(wraps=backup_stores._verify_copy)
    monkeypatch.setattr(backup_stores, "_verify_copy", verify)
    before_verification = datetime.now(UTC)
    metadata = app.get(MAINT + "status")
    after_verification = datetime.now(UTC)
    assert verify.call_count == 9 * (len(copies) + 2)
    verify.reset_mock()
    assert app.get(MAINT + "status") == metadata and verify.call_count == 0
    assert [row["id"] for row in metadata["backups"]] == [p.name for p in (newer, older, *copies)]
    assert all(row["verified"] is True for row in metadata["backups"])
    created = datetime.strptime(newer.name.split("-")[1], "%Y%m%dT%H%M%S%fZ").isoformat() + "+00:00"
    assert metadata["backups"][0] == {"id": newer.name, "verified": True, "createdAt": created}
    verified = metadata["lastVerifiedBackup"]
    assert verified["id"] == newer.name and verified["verifiedAt"] != created
    verified_at = datetime.fromisoformat(verified["verifiedAt"])
    assert before_verification <= verified_at <= after_verification
    assert metadata["authorityState"] == {"complete": True, "revision": "original"}
    added = newer.with_name("backup-20990101T000000Z-copy")
    shutil.copytree(newer, added)
    refreshed = app.get(MAINT + "status")
    assert refreshed["lastVerifiedBackup"]["id"] == added.name
    assert refreshed["backups"][1:] == metadata["backups"]
    assert verify.call_count == 9
    assert all(added.resolve() in call.args[0].parents for call in verify.call_args_list)
    verify.reset_mock()
    shutil.rmtree(added)
    assert app.get(MAINT + "status") == metadata and verify.call_count == 0
    assert added.resolve() not in routes_admin_ops._VERIFIED_BACKUP_CACHE


def test_w2_e04_concurrent_cold_status_verifies_backup_once(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    backup_stores.backup(app.files, app.backup_dir / "backup-20000101T000000Z-cold")
    verify = Mock(wraps=backup_stores._verify_copy)
    monkeypatch.setattr(backup_stores, "_verify_copy", verify)
    list_backups = routes_admin_ops._backups
    barrier = Barrier(2, timeout=5)

    def list_concurrently(backup_dir: Path) -> list[tuple[datetime, Path, tuple[bool, str | None]]]:
        barrier.wait()
        return list_backups(backup_dir)

    monkeypatch.setattr(routes_admin_ops, "_backups", list_concurrently)
    with ThreadPoolExecutor(max_workers=2) as executor:
        first, second = executor.map(app.get, [MAINT + "status"] * 2)
    assert first == second
    assert first["backups"][0]["verified"] is True
    assert verify.call_count == 9


def test_w2_e04_inventory_permission_error_is_distinct_from_missing_directory(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    status_url = MAINT + "status"
    assert not app.backup_dir.exists()
    assert app.get(status_url)["backups"] == []
    app.backup_dir.mkdir()
    iterdir = Path.iterdir

    def unavailable(folder: Path) -> Iterator[Path]:
        if folder == app.backup_dir.resolve():
            raise PermissionError("Cannot enumerate inventory.")
        return iterdir(folder)

    monkeypatch.setattr(Path, "iterdir", unavailable)
    assert app.request("GET", status_url) == (503, {"error": "Backup inventory is unavailable."})


def test_w2_e04_inventory_candidate_permission_error_preserves_cache(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = app.backup().resolve()
    manifest = folder / "manifest.json"
    status_url = MAINT + "status"
    assert app.get(status_url)["backups"][0]["verified"] is True
    cache = routes_admin_ops._VERIFIED_BACKUP_CACHE
    cached = cache[folder]
    lstat = Path.lstat

    def unavailable(path: Path) -> os.stat_result:
        if path == manifest:
            raise PermissionError("Cannot inspect backup manifest.")
        return lstat(path)

    monkeypatch.setattr(Path, "lstat", unavailable)
    assert app.request("GET", status_url) == (503, {"error": "Backup inventory is unavailable."})
    assert cache[folder] == cached
    payload = {"reason": "Check backup", "backup_id": folder.name}
    assert app.request("POST", DRILL, payload) == (400, {"error": "invalid_backup_id"})


def test_w2_e04_status_and_restore_drill(app: AdminApp, monkeypatch: pytest.MonkeyPatch) -> None:
    older = app.backup()
    newer = app.backup()
    metadata = app.get(MAINT + "status")
    assert [row["id"] for row in metadata["backups"] if row["verified"]] == [newer.name, older.name]
    verify = Mock(wraps=backup_stores._verify_copy)
    monkeypatch.setattr(backup_stores, "_verify_copy", verify)
    monkeypatch.setattr(backup_stores, "restore", restore := Mock(wraps=backup_stores.restore))
    assert (before := _live_pins(app))[1] == [(7, "original")]
    reason = "  " + "x" * 501 + "  "
    for selected, payload in (
        (older, {"reason": reason, "backup_id": older.name}),
        (newer, {"reason": reason}),
    ):
        status, receipt = app.request("POST", DRILL, payload)
        assert (status, receipt["status"], _live_pins(app)) == (200, "ok", before)
        assert restore.call_args.args[0] == selected.resolve()
        assert receipt["backup_id"] == selected.name
    assert verify.call_count == 36  # Eighteen per restore, with no archive cache misses.
    query = """SELECT reason, json_extract(after_json, '$.backup_id')
               FROM adm_audit_log WHERE target = 'restore-drill' ORDER BY id"""
    assert _rows(app.files["host_private.db"], query) == [
        ("x" * 500, older.name),
        ("x" * 500, newer.name),
    ]
    latest = app.get(MAINT + "jobs")["logs"][0]
    assert latest["message"] == "Backup restored and verified in isolated store paths."
    assert latest["backup_id"] == newer.name


def test_w2_e04_backup_created_with_mismatched_edition_reports_failure(app: AdminApp) -> None:
    content = b"<html>Published report</html>"
    digest = hashlib.sha256(content).hexdigest()
    edition = app.files["host_private.db"].parent / "editions" / f"{digest}.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(content.lower())
    _publish(app, digest)

    status, receipt = app.request("POST", MAINT + "backup")
    assert (status, receipt["ok"], receipt["status"]) == (500, False, "failed")
    message = "Backup created but failed verification."
    assert receipt["message"] == message
    (snapshot,) = app.backup_dir.glob("backup-[0-9]*")
    assert (snapshot / "editions" / edition.name).read_bytes() == content.lower()
    job = app.get(MAINT + "jobs")["logs"][0]
    assert (job["name"], job["status"], job["message"]) == ("backup", "failed", message)
    metadata = app.get(MAINT + "status")
    assert metadata["lastVerifiedBackup"] is None
    assert [(row["id"], row["verified"]) for row in metadata["backups"]] == [(snapshot.name, False)]


@pytest.mark.parametrize("invalid_pin", ["generation = 'not-a-number'", "authority_revision = ''"])
def test_w2_e04_malformed_restore_pins_fail_verification_and_drill(
    app: AdminApp, invalid_pin: str
) -> None:
    _sql(app.files["host_private.db"], f"UPDATE host_restore_state SET {invalid_pin}")
    before = _live_pins(app)
    status, receipt = app.request("POST", MAINT + "backup")
    assert (status, receipt["status"]) == (500, "failed")
    (snapshot,) = app.backup_dir.glob("backup-[0-9]*")
    assert app.get(MAINT + "status")["backups"][0]["verified"] is False

    reason = "Check archived restore pins"
    status, receipt = app.request("POST", DRILL, {"reason": reason, "backup_id": snapshot.name})
    assert (status, receipt["ok"], receipt["status"]) == (500, False, "failed")
    assert receipt["message"] == "Could not complete restore-drill."
    assert receipt["backup_id"] == snapshot.name and _live_pins(app) == before
    query = """SELECT reason, json_extract(after_json, '$.status')
               FROM adm_audit_log WHERE target = 'restore-drill'"""
    assert _rows(app.files["host_private.db"], query) == [(reason, "failed")]


def _damage_backup(unverified: Path, damage: str) -> None:
    manifest = unverified / "manifest.json"
    stores = (metadata := json.loads(manifest.read_bytes()))["stores"]
    if damage == "copy":
        _sql(unverified / stores["watchlists.db"]["file"], "CREATE TABLE unexpected (value TEXT)")
        return
    if damage == "edition":
        (unverified / metadata["editions"][0]["file"]).unlink()
        return
    if damage == "schema":
        path = unverified / (record := stores["_engine/market.sqlite"])["file"]
        _sql(path, "PRAGMA user_version = 1")
        with closing(backup_stores._open(path, "ro&immutable=1")) as db:
            record["logical_sha256"] = backup_stores._logical_digest(db)
    elif damage == "alias":
        record = dict(stores["watchlists.db"])
        alias = record["file"].replace("watchlists.db", "Watchlists.db")
        record["file"] = alias if (unverified / alias).exists() else record["file"]
        stores["screens.db"] = record
    else:
        del metadata["editions"]
    manifest.write_text(json.dumps(metadata), encoding="utf-8")


@pytest.mark.parametrize("damage", ["copy", "edition", "alias", "schema", "published", "omitted"])
def test_w2_e04_default_skips_unverified_backup(
    app: AdminApp, damage: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"<html>Report</html>"
    digest = hashlib.sha256(content).hexdigest()
    if damage in ("published", "omitted"):
        _publish(app, digest)
    edition = app.files["host_private.db"].parent / "editions" / f"{digest}.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(content)
    verified = app.backup()
    if damage == "published":
        edition.write_bytes(content.lower())
        status, receipt = app.request("POST", MAINT + "backup")
        assert (status, receipt["status"]) == (500, "failed")
        unverified = max(app.backup_dir.glob("backup-[0-9]*"))
        metadata = json.loads((unverified / "manifest.json").read_bytes())
        assert metadata["editions"][0]["sha256"] == hashlib.sha256(content.lower()).hexdigest()
    else:
        unverified = app.backup()
        assert [row["verified"] for row in app.get(MAINT + "status")["backups"]] == [True, True]
        _damage_backup(unverified, damage)
    assert (status := app.get(MAINT + "status"))["lastVerifiedBackup"]["id"] == verified.name
    assert [row["verified"] for row in status["backups"]] == [False, True]
    monkeypatch.setattr(backup_stores, "restore", restore := Mock(wraps=backup_stores.restore))
    before = _live_pins(app)
    assert app.request("POST", DRILL, {"reason": "verify", "backup_id": None})[0] == 200
    assert restore.call_args.args[0] == verified.resolve() and _live_pins(app) == before
    restore.reset_mock()
    status, receipt = app.request("POST", DRILL, {"reason": "verify", "backup_id": unverified.name})
    assert (status, receipt["ok"], receipt["status"]) == (500, False, "failed")
    restore.assert_not_called()
    assert _live_pins(app) == before
    query = """SELECT reason, json_extract(after_json, '$.status')
               FROM adm_audit_log WHERE target = 'restore-drill' ORDER BY id"""
    assert _rows(app.files["host_private.db"], query) == [("verify", "ok"), ("verify", "failed")]


def test_w2_e04_post_reconcile_failure(app: AdminApp, monkeypatch: pytest.MonkeyPatch) -> None:
    app.backup()
    before = _live_pins(app)
    with monkeypatch.context() as patch:
        patch.setattr(routes_admin_ops, "_record_maintenance", audit := Mock(return_value=False))
        status, receipt = app.request("POST", DRILL, {"reason": "Check audit failure"})
        assert audit.call_args.args[3]["status"] == "ok"
        assert (status, receipt["ok"], receipt["status"]) == (500, False, "failed")
        assert receipt["error"] == "restore_drill_audit_failed"
        assert receipt["message"] == (
            "The restore drill completed, but its audit record could not be saved."
        )
        assert _live_pins(app) == before
    sync_directory = backup_stores._sync_directory
    advanced = []

    def fail_after_reconciliation(path: Path) -> None:
        if path.name == "private" and path.parent.name.startswith("credit-os-restore-"):
            authority = path.parent / "drill-authority.json"
            if os.name == "posix":
                assert authority.stat().st_mode & 0o777 == 0o600
            advanced.append(json.loads(authority.read_bytes())["restore_generation"])
            assert _rows(path / "host_private.db", PINS) == [(8, "original")]
            raise OSError("isolated restore directory sync failed")
        sync_directory(path)

    monkeypatch.setattr(backup_stores, "_sync_directory", fail_after_reconciliation)
    status, receipt = app.request("POST", DRILL, {"reason": "Failed drill"})
    assert (status, receipt["status"], advanced, _live_pins(app)) == (500, "failed", [7], before)


def test_w2_e04_restored_editions_checked_after_manifest_verification(
    app: AdminApp, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = b"<html>Published report</html>"
    digest = hashlib.sha256(content).hexdigest()
    edition = app.files["host_private.db"].parent / "editions" / f"{digest}.html"
    edition.parent.mkdir(mode=0o700)
    edition.write_bytes(content)
    _publish(app, digest)
    selected = app.backup()
    with pytest.raises(StoreError, match="A backup directory is not configured"):
        routes_admin_ops._backup_or_restore(
            "restore-drill", app.files, None, selected_backup=selected
        )

    payload = {"reason": "Check published editions", "backup_id": selected.name}
    manifest = selected / "manifest.json"
    restore = backup_stores.restore
    restored = []

    def restore_after_manifest_change(*args: Any, **kwargs: Any) -> dict[str, Any]:
        metadata = json.loads(manifest.read_bytes())
        del metadata["editions"]
        manifest.write_text(json.dumps(metadata), encoding="utf-8")
        result = restore(*args, **kwargs)
        restored.append(result)
        return result

    before = _live_pins(app)
    monkeypatch.setattr(backup_stores, "restore", restore_after_manifest_change)
    status, receipt = app.request("POST", DRILL, payload)
    assert "editions" not in json.loads(manifest.read_bytes())
    assert (status, receipt["status"], len(restored), _live_pins(app)) == (500, "failed", 0, before)
