"""Regression tests for the nine-store backup and isolated restore."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
from stat import S_IMODE
from types import ModuleType

import pytest
from p7_storage_fixtures import make_current_stores
from test_ae8_storage_isolation_backup_answer_key import _digests, _make_nine, _rows

from deploy_workflow.storage_core.external_authority import Authority, AuthorityUnavailableError
from deploy_workflow.storage_core.protocols import StoreError, TrustZoneViolation
from tools import backup_stores
from tools.backup_stores import backup, restore

_RECONCILER = "deploy_workflow.storage_core.reconciler"
_RESTORE_ROWS = {
    "accounts.db": (
        "INSERT INTO meta VALUES ('restore_test', ?)",
        "SELECT value FROM meta WHERE key='restore_test'",
    ),
    "watchlists.db": (
        (
            "INSERT INTO watchlists (id, owner, name, kind, items, shared, desk_default, preset,"
            " created_at, updated_at) VALUES ('restore_test',1,?,'issuers','[]',0,0,0,'','')"
        ),
        "SELECT name FROM watchlists WHERE id='restore_test'",
    ),
    "screens.db": (
        (
            "INSERT INTO screens (id, owner, record, shared, desk_default, created_at, updated_at)"
            " VALUES ('restore_test',1,?,0,0,'','')"
        ),
        "SELECT record FROM screens WHERE id='restore_test'",
    ),
    "iq.db": (
        "INSERT INTO meta VALUES ('restore_test', ?)",
        "SELECT value FROM meta WHERE key='restore_test'",
    ),
    "host_private.db": (
        "INSERT INTO schema_meta VALUES ('restore_test', ?)",
        "SELECT value FROM schema_meta WHERE key='restore_test'",
    ),
    "library.db": (
        "INSERT INTO meta VALUES ('restore_test', ?)",
        "SELECT value FROM meta WHERE key='restore_test'",
    ),
    "_engine/market.sqlite": (
        "INSERT INTO reads (id, read_at, path) VALUES (1, '', ?)",
        "SELECT path FROM reads WHERE id=1",
    ),
    "signal.db": (
        "INSERT INTO meta VALUES ('restore_test', ?)",
        "SELECT value FROM meta WHERE key='restore_test'",
    ),
    "shared_catalog.db": (
        "INSERT INTO schema_meta VALUES ('restore_test', ?)",
        "SELECT value FROM schema_meta WHERE key='restore_test'",
    ),
}


def _restored_rows(files: Mapping[str, Path], *, mode: str = "ro") -> dict[str, list[object]]:
    return {name: _rows(path, _RESTORE_ROWS[name][1], mode) for name, path in files.items()}


def _paths(base: Path) -> dict[str, Path]:
    private, shared = base / "private", base / "shared"
    return {
        "accounts.db": private / "accounts.db",
        "watchlists.db": private / "watchlists.db",
        "screens.db": private / "screens.db",
        "iq.db": private / "iq.db",
        "host_private.db": private / "host_private.db",
        "library.db": shared / "_engine/library/library.db",
        "_engine/market.sqlite": shared / "_engine/market.sqlite",
        "signal.db": shared / "signal/signal.db",
        "shared_catalog.db": shared / "catalog/shared_catalog.db",
    }


@pytest.fixture
def live(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    paths = _paths(tmp_path / "live")
    for name, path in paths.items():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            if name in {"iq.db", "shared_catalog.db"}:
                db.execute("PRAGMA journal_mode = WAL")
            db.execute("CREATE TABLE records (id INTEGER PRIMARY KEY, value TEXT NOT NULL)")
            db.execute("INSERT INTO records VALUES (1, ?)", (name,))
    return paths


def _values(path: Path) -> list[str]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        return [value for (value,) in db.execute("SELECT value FROM records ORDER BY id")]


def test_backup_includes_committed_wal_frames(live: dict[str, Path], tmp_path: Path) -> None:
    destination = tmp_path / "backup"
    catalog = live["shared_catalog.db"]
    with closing(sqlite3.connect(catalog)) as db:
        db.execute("PRAGMA wal_autocheckpoint = 0")
        with db:
            db.execute("INSERT INTO records VALUES (2, 'in the WAL')")
        assert _values(catalog) == ["shared_catalog.db"]
        manifest = backup(live, destination)
    assert manifest == json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    stores = manifest["stores"]
    copy = destination / stores["shared_catalog.db"]["file"]
    assert _values(copy) == ["shared_catalog.db", "in the WAL"]
    assert copy.read_bytes()[18:20] == b"\x02\x02"
    iq = destination / stores["iq.db"]["file"]
    assert iq.read_bytes()[18:20] == b"\x01\x01"
    assert live["iq.db"].read_bytes()[18:20] == b"\x02\x02"
    if os.name == "posix":
        assert S_IMODE(copy.parent.stat().st_mode) == 0o700
        assert S_IMODE(copy.stat().st_mode) == 0o600
        assert S_IMODE((destination / "manifest.json").stat().st_mode) == 0o600


@pytest.mark.skipif(os.name != "posix", reason="Regression for POSIX record locks")
def test_backup_keeps_market_write_lock_during_copy(
    live: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    market = live["_engine/market.sqlite"].resolve()
    copy = backup_stores._backup_copy
    progress = backup_stores._backup_progress
    probe_ran = False
    probe = """
import sqlite3
import sys
from contextlib import closing

with closing(sqlite3.connect(sys.argv[1], timeout=0)) as db:
    try:
        db.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError as error:
        assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY, error
    else:
        raise AssertionError("Market writer acquired the lock during backup")
"""

    def check_market_lock(status: int, remaining: int, total: int) -> None:
        nonlocal probe_ran
        progress(status, remaining, total)
        subprocess.run([sys.executable, "-c", probe, str(market)], check=True, timeout=10)
        probe_ran = True

    def copy_with_probe(source: Path, target: Path, mode: str, busy_seconds: float) -> str:
        if source != market:
            return copy(source, target, mode, busy_seconds)
        with monkeypatch.context() as patch:
            patch.setattr(backup_stores, "_backup_progress", check_market_lock)
            return copy(source, target, mode, busy_seconds)

    monkeypatch.setattr(backup_stores, "_backup_copy", copy_with_probe)
    backup(live, tmp_path / "backup")
    assert probe_ran


def test_backup_reserves_stores_in_path_order(
    live: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = {path.resolve() for path in live.values()}
    reserved: list[Path] = []
    open_store = backup_stores._open

    def trace_open(path: Path, mode: str, timeout: float = 5.0) -> sqlite3.Connection:
        def record_reservation(statement: str) -> None:
            if statement == "BEGIN IMMEDIATE":
                reserved.append(path)

        db = open_store(path, mode, timeout)
        if mode == "rw" and path in paths:
            db.set_trace_callback(record_reservation)
        return db

    monkeypatch.setattr(backup_stores, "_open", trace_open)
    backup(live, tmp_path / "backup")
    assert reserved == sorted(paths, key=os.fspath)


@pytest.mark.parametrize("busy_seconds", [True, False])
def test_backup_refuses_a_boolean_timeout(
    live: dict[str, Path], tmp_path: Path, busy_seconds: bool
) -> None:
    with pytest.raises(StoreError, match="timeout"):
        backup(live, tmp_path / "backup", busy_seconds=busy_seconds)


@pytest.mark.parametrize("fault", ["missing", "empty"])
def test_backup_refusal_cleans_stage_and_unlocks_stores(
    live: dict[str, Path], tmp_path: Path, fault: str
) -> None:
    last = live["shared_catalog.db"]
    last.unlink()
    if fault == "empty":
        last.touch()
    destination = tmp_path / "backup"
    with pytest.raises(StoreError):
        backup(live, destination, busy_seconds=0)
    assert not list(destination.iterdir())
    for name, path in live.items():
        if name == "shared_catalog.db" and fault == "missing":
            assert not path.exists()
        else:
            with closing(sqlite3.connect(path, timeout=0)) as db:
                db.execute("BEGIN IMMEDIATE")


def test_backup_refuses_a_connection_that_fell_back_to_read_only(
    live: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = live["shared_catalog.db"].resolve().as_uri()
    connect = sqlite3.connect

    def open_database(
        database: str, *, uri: bool = False, timeout: float = 5.0
    ) -> sqlite3.Connection:
        if database == f"{catalog}?mode=rw":
            database = f"{catalog}?mode=ro"
        return connect(database, uri=uri, timeout=timeout)

    monkeypatch.setattr(sqlite3, "connect", open_database)
    destination = tmp_path / "backup"
    with pytest.raises(StoreError):
        backup(live, destination)
    assert not list(destination.iterdir())


def test_backup_preserves_an_existing_published_manifest(
    live: dict[str, Path], tmp_path: Path
) -> None:
    destination = tmp_path / "backup"
    first = backup(live, destination)
    with pytest.raises(StoreError):
        backup(live, destination)
    assert json.loads((destination / "manifest.json").read_text(encoding="utf-8")) == first
    assert len(list(destination.iterdir())) == 2


def test_backup_refuses_destination_symlink_into_shared_root(
    live: dict[str, Path], tmp_path: Path
) -> None:
    shared = live["signal.db"].parent.parent
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(shared, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires additional privileges on this host.")
    with pytest.raises(TrustZoneViolation):
        backup(live, alias / "backup")
    assert not (shared / "backup").exists()


def test_backup_refuses_resolved_shared_root_of_a_symlinked_store_directory(
    live: dict[str, Path], tmp_path: Path
) -> None:
    signal_dir = live["signal.db"].parent
    real_shared = tmp_path / "real-shared"
    real_shared.mkdir()
    target = signal_dir.rename(real_shared / "signal")
    try:
        signal_dir.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires additional privileges on this host.")
    destination = real_shared / "backup"
    with pytest.raises(TrustZoneViolation):
        backup(live, destination)
    assert not destination.exists()


def test_backup_rejects_shared_ancestor_and_warns_on_deferred_reconciliation(
    live: dict[str, Path], monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    pytest.raises(TrustZoneViolation, backup, live, live["signal.db"].parents[2])
    monkeypatch.setitem(sys.modules, _RECONCILER, None)
    backup_stores._reconcile(live)
    assert "Post-restore reconciler not installed yet (deferred to P2-16)" in caplog.text


@pytest.mark.parametrize("damage", ["traversal", "absolute", "missing", "corrupt", "sidecar"])
def test_restore_checks_last_copy_before_creating_any_target(
    live: dict[str, Path], tmp_path: Path, damage: str
) -> None:
    destination = tmp_path / "backup"
    manifest = backup(live, destination)
    store = manifest["stores"]["shared_catalog.db"]
    copy = destination / store["file"]
    if damage == "traversal":
        store["file"] = "../" + store["file"]
    elif damage == "absolute":
        store["file"] = str(copy)
    elif damage == "missing":
        del manifest["stores"]["shared_catalog.db"]
    elif damage == "corrupt":
        copy.write_bytes(b"not SQLite")
    else:
        copy.with_name(copy.name + "-wal").touch()
    (destination / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(StoreError):
        restore(destination, _paths(tmp_path / "restore"))
    assert not (tmp_path / "restore").exists()


def test_restore_does_not_overwrite_a_live_store(live: dict[str, Path], tmp_path: Path) -> None:
    destination = tmp_path / "backup"
    backup(live, destination)
    targets = _paths(tmp_path / "restore")
    targets["shared_catalog.db"] = live["shared_catalog.db"]
    with pytest.raises(StoreError):
        restore(destination, targets)
    assert not (tmp_path / "restore").exists()
    assert _values(live["shared_catalog.db"]) == ["shared_catalog.db"]


@pytest.fixture
def legacy_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv(backup_stores.AUTHORITY_ENV, raising=False)
    return _make_nine(tmp_path / "legacy").files()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("monitoring_schema_version", "1"),
        ("monitoring_schema_sha256", "0" * 64),
        ("extra", b"\x01\x02"),
        (b"\x01\x02", "extra"),
    ],
)
def test_legacy_unbound_restore_rejects_invalid_iq_metadata(
    legacy_paths: dict[str, Path], tmp_path: Path, key: str | bytes, value: str | bytes
) -> None:
    with closing(sqlite3.connect(legacy_paths["iq.db"])) as db, db:
        db.execute("INSERT INTO meta VALUES (?, ?)", (key, value))
    destination = tmp_path / "backup"
    backup(legacy_paths, destination)
    targets = _paths(tmp_path / "restored")
    with pytest.raises(StoreError, match="failed the post-reconciliation health check"):
        restore(destination, targets)
    assert not any(path.exists() for path in targets.values())


def test_legacy_unbound_restore_preserves_text_app_metadata(
    legacy_paths: dict[str, Path], tmp_path: Path
) -> None:
    with closing(sqlite3.connect(legacy_paths["iq.db"])) as db, db:
        db.execute("INSERT INTO meta VALUES ('app_note', 'keep')")
    destination = tmp_path / "backup"
    manifest = backup(legacy_paths, destination)
    targets = _paths(tmp_path / "restored")
    assert restore(destination, targets) == manifest
    assert _rows(targets["iq.db"], "SELECT value FROM meta WHERE key='app_note'") == [("keep",)]


def _inject_legacy_market_wal(path: Path, scratch: Path) -> None:
    shutil.copyfile(path, scratch)
    wal = scratch.with_name(scratch.name + "-wal")
    with closing(sqlite3.connect(scratch)) as db:
        db.executescript(
            "PRAGMA journal_mode=WAL; PRAGMA wal_autocheckpoint=0;"
            "ALTER TABLE rv_history_meta ADD COLUMN unreviewed TEXT;"
        )
        shutil.copyfile(scratch, path)
        shutil.copyfile(wal, path.with_name(path.name + "-wal"))


@pytest.mark.parametrize("fault", ["market-wal", "iq-wal", "current-iq"])
def test_legacy_restore_refuses_inconsistent_or_current_store(
    legacy_paths: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    if fault == "current-iq":
        current = make_current_stores(tmp_path / "current").files()["iq.db"]
        shutil.copyfile(current, legacy_paths["iq.db"])
    destination = tmp_path / "backup"
    backup(legacy_paths, destination)
    targets = _paths(tmp_path / "restored")
    reconcile = backup_stores._reconcile

    def reconcile_then_mutate(
        paths: Mapping[str, Path], current: Authority | None
    ) -> Authority | None:
        result = reconcile(paths, current)
        if fault == "market-wal":
            _inject_legacy_market_wal(paths["_engine/market.sqlite"], tmp_path / "wal-stage")
        elif fault == "iq-wal":
            with closing(sqlite3.connect(paths["iq.db"])) as db:
                assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        return result

    monkeypatch.setattr(backup_stores, "_reconcile", reconcile_then_mutate)
    with pytest.raises(StoreError, match="failed the post-reconciliation health check"):
        restore(destination, targets)
    assert not any(path.exists() for path in targets.values())


@pytest.fixture
def bound_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, dict[str, Path], Path]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    live = make_current_stores(tmp_path / "live").files()
    with closing(sqlite3.connect(live["accounts.db"])) as db, db:
        db.execute(
            """INSERT INTO accounts (id,identity_key,display_name,email,profile_type,created_at)
               VALUES (7,'test:reader','Reader','reader@example.test','reader','')"""
        )
    destination = tmp_path / "backup"
    backup(live, destination)
    authority = (tmp_path / "external" / "authority.json").resolve()
    authority.parent.mkdir()
    data = {
        "authority_revision": "old",
        "restore_generation": 2,
        "reconciliation_complete": True,
        "dated_at": "2025-12-02T00:00:00Z",
        "revoked_grants": [],
    }
    authority.write_text(json.dumps(data, indent=2))
    return destination, _paths(tmp_path / "restored"), authority


def test_restore_retries_an_authority_update_during_publication(
    bound_restore: tuple[Path, dict[str, Path], Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    destination, targets, authority = bound_restore
    latest = json.loads(authority.read_bytes())
    latest.update(authority_revision="new", restore_generation=9, disabled_accounts=[7])
    sync = backup_stores._sync_directory
    updates = []

    def publish_update(folder: Path) -> None:
        if folder == authority.parent and not updates:
            assert authority.with_suffix(".json.restore-lock").is_dir()
            authority.write_text(json.dumps(latest))
            updates.append(True)
        sync(folder)

    monkeypatch.setattr(backup_stores, "_sync_directory", publish_update)
    restore(destination, targets, authority_path=authority)
    assert updates == [True]
    assert json.loads(authority.read_bytes()) == latest | {"restore_generation": 10}
    assert _rows(targets["accounts.db"], "SELECT disabled FROM accounts WHERE id=7") == [(1,)]
    assert _rows(
        targets["host_private.db"], "SELECT generation, authority_revision FROM host_restore_state"
    ) == [(10, "new")]
    assert not authority.with_suffix(".json.restore-recovery").exists()


@pytest.mark.parametrize("fault", [None, "publish-sync", "compensate-replace", "compensate-sync"])
def test_authority_recovery_survives_indeterminate_compensation(
    bound_restore: tuple[Path, dict[str, Path], Path],
    monkeypatch: pytest.MonkeyPatch,
    fault: str | None,
) -> None:
    destination, targets, authority = bound_restore
    old = authority.read_bytes()
    recovery = authority.with_suffix(".json.restore-recovery")
    sync, replace_path = backup_stores._sync_directory, Path.replace
    states: list[int] = []

    def sync_authority(folder: Path) -> None:
        if folder == authority.parent:
            assert recovery.read_bytes() == old
            if os.name == "posix":
                assert S_IMODE(recovery.stat().st_mode) == 0o600
            states.append(json.loads(authority.read_bytes())["restore_generation"])
            if (fault is not None and len(states) == 2) or (
                fault == "compensate-sync" and len(states) == 3
            ):
                raise OSError("injected directory sync failure")
        sync(folder)

    def replace_authority(path: Path, target: Path) -> Path:
        if fault == "compensate-replace" and target == authority and states == [2, 3]:
            raise OSError("injected compensating replacement failure")
        return replace_path(path, target)

    monkeypatch.setattr(backup_stores, "_sync_directory", sync_authority)
    monkeypatch.setattr(Path, "replace", replace_authority)
    if fault is None:
        restore(destination, targets, authority_path=authority)
        assert states == [2, 3] and all(path.exists() for path in targets.values())
        assert _rows(targets["host_private.db"], "SELECT generation FROM host_restore_state") == [
            (3,)
        ]
    else:
        with pytest.raises(AuthorityUnavailableError):
            restore(destination, targets, authority_path=authority)
        assert states == ([2, 3] if fault == "compensate-replace" else [2, 3, 2])
        assert not any(path.exists() for path in targets.values())
    if fault in {None, "compensate-replace"}:
        assert json.loads(authority.read_bytes()) == json.loads(old) | {"restore_generation": 3}
    else:
        assert authority.read_bytes() == old
    assert recovery.exists() == (fault in {"compensate-replace", "compensate-sync"})
    if recovery.exists():
        assert recovery.read_bytes() == old


@pytest.mark.parametrize("sync_fails", [False, True], ids=["successful-sync", "failed-sync"])
def test_restore_preserves_new_authority_during_publication_sync(
    bound_restore: tuple[Path, dict[str, Path], Path],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    sync_fails: bool,
) -> None:
    destination, targets, authority = bound_restore
    old = authority.read_bytes()
    latest = json.loads(old) | {
        "authority_revision": "new",
        "restore_generation": 9,
        "disabled_accounts": [7],
    }
    latest_bytes = json.dumps(latest, indent=2).encode()
    recovery = authority.with_suffix(".json.restore-recovery")
    sync = backup_stores._sync_directory

    def sync_with_authority_update(folder: Path) -> None:
        if (
            folder == authority.parent
            and json.loads(authority.read_bytes())["restore_generation"] == 3
        ):
            authority.write_bytes(latest_bytes)
            if sync_fails:
                raise OSError("injected directory sync failure after authority update")
        sync(folder)

    monkeypatch.setattr(backup_stores, "_sync_directory", sync_with_authority_update)
    with pytest.raises(AuthorityUnavailableError):
        restore(destination, targets, authority_path=authority)
    assert "Authority changed after publication" in caplog.text
    assert authority.read_bytes() == latest_bytes
    assert recovery.read_bytes() == old
    assert not any(path.exists() for path in targets.values())


@pytest.mark.parametrize("reconcile_succeeds", [True, False])
def test_restore_installs_fresh_stores_and_reconciles_before_return(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reconcile_succeeds: bool
) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    live = make_current_stores(tmp_path / "live").files()
    host = "host_private.db"
    values = {name: name for name in live}
    values["screens.db"] = json.dumps({"name": "screens.db"})
    expected = {name: [(value,)] for name, value in values.items()}
    for name, (insert, _) in _RESTORE_ROWS.items():
        with closing(sqlite3.connect(live[name])) as db, db:
            db.execute(insert, (values[name],))
    destination = tmp_path / "backup"
    manifest = backup(live, destination)
    targets = _paths(tmp_path.resolve() / "restore")
    reconciled = []

    def reconcile(files: Mapping[str, Path], authority: object, *, restoring: bool) -> None:
        assert files == targets and authority is None and restoring
        assert _restored_rows(files) == expected
        assert all(_digests(path) == _digests(live[name]) for name, path in files.items())
        reconciled.append(True)
        with closing(sqlite3.connect(files[host])) as db, db:
            db.execute("DELETE FROM schema_meta WHERE key='restore_test'")
        if not reconcile_succeeds:
            raise StoreError("Reconciliation failed.")

    reconciler = ModuleType(_RECONCILER)
    monkeypatch.setattr(reconciler, "reconcile", reconcile, raising=False)
    monkeypatch.setitem(sys.modules, _RECONCILER, reconciler)

    if reconcile_succeeds:
        assert restore(destination, targets) == manifest
        assert _restored_rows(targets) == expected | {host: []}
        if os.name == "posix":
            assert S_IMODE(targets["host_private.db"].parent.stat().st_mode) == 0o700
            assert S_IMODE(targets["host_private.db"].stat().st_mode) == 0o600
    else:
        with pytest.raises(StoreError, match="Reconciliation failed"):
            restore(destination, targets)
        assert not any(path.exists() for path in targets.values())
    assert reconciled == [True]
    assert _restored_rows(live) == expected
    archived = {name: destination / manifest["stores"][name]["file"] for name in live}
    assert _restored_rows(archived, mode="ro&immutable=1") == expected
