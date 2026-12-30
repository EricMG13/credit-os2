"""Offline store proofs for frozen EX-60A-01, 06, 10, 12 and 13."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from functools import partial
from threading import Barrier

import pytest
import test_iq_60a_catalogue as fixture
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _rows, _zones
from test_iq_50a_schema_migration import _write_authority
from test_iq_60a_catalogue import BOB, NOW, app, host
from test_iq_60a_routes import APPS, ITEM, Live, live
from test_iq_60a_schema_migration import _seed_screens

from deploy_workflow.accounts.screens import Store
from deploy_workflow.accounts.store import disable_account, open_db
from deploy_workflow.iq import app_roster, app_sharing
from deploy_workflow.iq import app_store as store
from deploy_workflow.storage_core import external_authority
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend.screens import PREFIX
from tools import backup_stores

__all__ = ["app", "host", "live"]
SCOPE = {"actor": fixture.ALICE, "authority": fixture.AUTH, "now": NOW}
A, B = "rv_app_1", "rv_app_2"
COUNTER = "SELECT value FROM schema_meta WHERE key='app_projection_seq'"
METHOD = "INSERT INTO app_method_registry VALUES ('whats-changed',?,'verified',10,?)"


def _request(op, rev=1, **changes):
    return SCOPE | {"operation_id": op, "expected_rev": rev} | changes


def _create(db, definition, key=A, op="op-create-1", **scope):
    return store.create_app(db, key, definition=definition, **_request(op, 0, **scope))


def _fails(status, code, call, *args, **kwargs):
    caught = pytest.raises(store.AppError, call, *args, **kwargs)
    assert (caught.value.status, caught.value.code) == (status, code)


def test_authority_precedence(host, app, tmp_path):
    _create(host, app, "bob_app", actor=BOB)

    def outage():
        assert not host.in_transaction
        raise external_authority.AuthorityUnavailableError

    for key in ("bob_app", "new_app"):
        _fails(503, "unavailable", _create, host, app, key, authority=outage)
    scope = SCOPE | {"actor": replace(BOB, disabled=True), "authority": None}
    _fails(404, "unavailable", store.list_apps, host, **scope)
    _fails(404, "unavailable", _project, host, Store(tmp_path), **scope)
    reader = SCOPE | {"actor": replace(BOB, profile_type="reader")}
    _fails(403, "forbidden", store.list_apps, host, **reader)


def test_versions_and_owner_parity(host, app):
    original = {"appId": A, "version": 1, "rev": 1, "status": "private", "replayed": False}
    assert _create(host, app) == original
    writes = host.total_changes
    assert _create(host, app) == original | {"replayed": True}
    edited = app | {"title": "New perspective"}
    for definition, rev in ((edited, 0), (app, -1)):
        _fails(409, "operation_conflict", _create, host, definition, expected_rev=rev)
    _fails(422, "invalid_expected_rev", _create, host, app, op="fresh", expected_rev=-1)
    _fails(409, "app_exists", _create, host, app, op="other")
    rollback = partial(store.rollback_app_pointer, host)
    bob = _request("", actor=BOB)
    for key in (A, "absent"):
        _fails(404, "unavailable", rollback, key, target_version=-1, **bob)
    _fails(404, "unavailable", _create, host, app, op="another", actor=BOB)
    assert not store.list_apps(host, **(SCOPE | {"actor": BOB}))
    assert store.get_app(host, A, **SCOPE)["liveStatus"] == "current"
    assert host.total_changes == writes
    assert store.save_app_version(host, A, definition=edited, **_request("save"))["version"] == 2
    assert [v["definition"] for v in store.list_app_versions(host, A, **SCOPE)] == [app, edited]
    with host:
        fixture._state(host, "conn_rv", status="suspended")
    rollback(A, target_version=1, **_request("back", 2))
    rolled = store.get_app(host, A, **SCOPE)
    assert (rolled["version"], rolled["rev"]) == (1, 3)
    assert rolled["liveStatus"] == "capability_unavailable"
    _fails(422, "invalid_target_version", rollback, A, target_version=1, **_request("same", 3))
    store.archive_app(host, A, **_request("archive", 3))
    _fails(409, "app_archived", rollback, A, target_version=2, **_request("back-again", 4))
    for sql in (
        "UPDATE app_definitions SET title='Changed'",
        "DELETE FROM app_definitions",
        "INSERT OR REPLACE INTO app_definitions SELECT * FROM app_definitions",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            host.execute(sql)


def test_live_drift(host, app):
    _create(host, app)
    with host:
        fixture._version(host, "conn_rv", 2)
        fixture._field(host, "conn_rv", 2, digest="c" * 64, scale="100")
        fixture._state(host, "conn_rv", 2)
    preview = {"connectorId": "conn_rv", "fieldId": "oas_bps"}
    preview.update(pinnedVersion=1, activeVersion=2)
    preview.update(pinnedSchemaSha256="a" * 64, activeSchemaSha256="c" * 64)
    preview["fieldChanges"] = {"scale": ["1", "100"]}
    expected = {"liveStatus": "obsolete_capability_schema", "migrationPreview": preview}
    assert store.evaluate_app_live_status(host, A, **SCOPE) == expected
    with host:
        host.execute(METHOD, ("MV-2", fixture.STAMP))
    result = store.get_app(host, A, **SCOPE)
    assert result["liveStatus"] == "unverified_migration_required" and result["definition"] == app
    assert "migrationPreview" not in result


def test_suspended_pin_suppresses_migration_preview(host, app):
    app["blocks"][2]["capabilityPin"]["connectorId"] = "conn_second"
    with host:
        fixture._version(host, "conn_second", audience=fixture.PRIVATE)
        fixture._field(host, "conn_second")
        fixture._state(host, "conn_second")
        host.execute(fixture.GRANT, ("acme", fixture.ALICE.id, fixture.STAMP))
    _create(host, app)
    with host:
        fixture._version(host, "conn_rv", 2)
        fixture._field(host, "conn_rv", 2, digest="c" * 64, scale="100")
        fixture._state(host, "conn_rv", 2)
        fixture._state(host, "conn_second", status="suspended")
    assert store.evaluate_app_live_status(host, A, **SCOPE) == {
        "liveStatus": "capability_unavailable",
    }
    with host:
        host.execute(METHOD, ("MV-2", fixture.STAMP))
    assert store.evaluate_app_live_status(host, A, **SCOPE) == {
        "liveStatus": "unverified_migration_required"
    }


def _screens(folder):
    screens = Store(folder)
    with screens._write() as db:
        _seed_screens(db)
    return screens


def _project(db, screens, key=A, **options):
    request = _request("project", screen_id="screen_1") | options
    return store.project_screen_app_ref(db, screens, key, **request)


def _refs(screens):
    return _rows(screens._path, "SELECT * FROM screen_app_refs ORDER BY screen_id")


def _claims(db):
    sql = "SELECT app_id, projection_seq, projection_state FROM app_screen_refs ORDER BY 2"
    return db.execute(sql).fetchall()


def _interrupt():
    raise InterruptedError


def test_attached_app_requires_projected_fence_and_viewer_access(host, app, tmp_path):
    screens = _screens(tmp_path)
    resolve = partial(store.resolve_screen_app_ref, host, screens, "screen_1")
    assert resolve(**SCOPE) is None
    _create(host, app)
    token = _project(host, screens)["refToken"]
    expected = {
        "status": "resolved",
        "appId": A,
        "version": 1,
        "refToken": token,
        "liveStatus": "current",
        "accessRole": "owner",
    }
    assert resolve(expected_owner=fixture.ALICE.id, **SCOPE) == expected
    unavailable = {"status": "unavailable"}
    assert resolve(expected_owner=BOB.id, **SCOPE) == unavailable
    assert resolve(**(SCOPE | {"actor": BOB})) == unavailable
    update = "UPDATE app_screen_refs SET projection_state=?, projection_seq=?"
    for state, seq in (("pending", 1), ("invalidated", 1), ("projected", 2)):
        with host:
            host.execute(update, (state, seq))
        writes = host.total_changes
        assert resolve(**SCOPE) == unavailable
        assert host.total_changes == writes


@pytest.mark.parametrize("archive", [False, True], ids=["superseded", "archived"])
def test_owner_attachment_requires_current_active_version(host, app, tmp_path, archive):
    screens = _screens(tmp_path)
    _create(host, app)
    _project(host, screens)
    if archive:
        store.archive_app(host, A, **_request("archive", 2))
    else:
        edited = app | {"title": "New perspective"}
        store.save_app_version(host, A, definition=edited, **_request("save", 2))
    assert store.resolve_screen_app_ref(host, screens, "screen_1", **SCOPE) == {
        "status": "unavailable",
    }


@pytest.mark.parametrize("granted,projected", [(1, 2), (2, 1), (1, 1)])
def test_shared_attachment_requires_exact_granted_version(host, app, tmp_path, granted, projected):
    screens = _screens(tmp_path)
    _create(host, app)
    _project(host, screens)
    edited = app | {"title": "New perspective"}
    store.save_app_version(host, A, definition=edited, **_request("save", 2))
    if projected == 2:
        _project(host, screens, expected_rev=3, operation_id="project-v2")
    ref = screens.get_app_ref("screen_1")
    assert ref is not None and ref["appVersion"] == projected
    desk = {"desk_id": "DESK-1", "reason": "Roster review", "action": "add"}
    admin = SCOPE | {"actor": replace(fixture.ALICE, id=99, profile_type="admin")}
    for rev, account in enumerate((fixture.ALICE, BOB)):
        app_roster.update_desk_roster(
            host, account_id=account.id, expected_roster_rev=rev, **desk, **admin
        )
    share = app_sharing.share_app(
        host,
        A,
        desk_id="DESK-1",
        recipient_id=BOB.id,
        granted_version=granted,
        expected_roster_rev=2,
        recipients={BOB.id: BOB},
        sharing_enabled=True,
        **SCOPE,
    )
    assert share["grantedVersion"] == granted
    accounts_dir = tmp_path / "accounts"
    with closing(open_db(accounts_dir)) as accounts, accounts:
        accounts.execute(
            """INSERT INTO accounts
            (id, identity_key, display_name, email, profile_type, created_at, disabled)
            VALUES (?, 'alice', 'Alice', ?, 'analyst', ?, 0)""",
            (fixture.ALICE.id, fixture.ALICE.email, fixture.STAMP),
        )
    viewer = SCOPE | {"actor": BOB, "accounts_dir": accounts_dir}
    assert app_sharing.open_shared_or_owned_app(host, A, **viewer)["version"] == granted
    resolve = partial(store.resolve_screen_app_ref, host, screens, "screen_1", **viewer)
    unavailable = {"status": "unavailable"}
    if granted == projected:
        assert resolve() == {
            "status": "resolved",
            "appId": A,
            "version": granted,
            "refToken": ref["refToken"],
            "liveStatus": "current",
            "accessRole": "shared",
        }
        assert resolve(accounts_dir=None) == unavailable
        with closing(open_db(accounts_dir)) as accounts:
            disable_account(accounts, fixture.ALICE.id)
    assert resolve() == unavailable


def test_screen_get_resolves_live_attachment(live: Live, host, app, monkeypatch):
    screens = Store(live.accounts)
    screen_id = "screen1"
    with screens._write() as db:
        screens._insert(db, screen_id, live.owner_id, {"shared": False, "deskDefault": False}, NOW)
    path = f"{PREFIX}/{screen_id}"
    status, screen = live.call("GET", path)
    assert status == 200 and "attachedApp" not in screen
    draft = {"appId": A, "definition": app, "operationId": "create"}
    assert live.call("POST", APPS, draft)[0] == 201
    body = {"screenId": screen_id, "expectedRev": 1, "operationId": "attach"}
    status, receipt = live.call("POST", f"{ITEM}/screen-ref", body)
    assert status == 200
    attached = {
        "status": "resolved",
        "appId": A,
        "version": 1,
        "refToken": receipt["refToken"],
        "liveStatus": "current",
        "accessRole": "owner",
    }
    assert live.call("GET", path) == (200, screen | {"attachedApp": attached})
    unavailable = 200, screen | {"attachedApp": {"status": "unavailable"}}
    with monkeypatch.context() as patch:
        patch.delenv(external_authority.AUTHORITY_ENV)
        no_token = {key: value for key, value in screen.items() if key != "revisionToken"}
        assert live.call("GET", path) == (
            200,
            no_token | {"attachedApp": {"status": "unavailable"}},
        )
    with host:
        host.execute("UPDATE app_screen_refs SET projection_state='invalidated'")
    assert live.call("GET", path) == unavailable


@pytest.mark.parametrize("hook", ["before_screen_write", "after_screen_write"])
def test_boundary_a_b(host, app, tmp_path, hook):
    screens = _screens(tmp_path)
    _create(host, app)
    with pytest.raises(InterruptedError):
        _project(host, screens, **{hook: _interrupt})
    assert _claims(host) == [(A, 1, "pending")]
    saved = _refs(screens)
    sql = "SELECT result_json FROM app_validation_ops WHERE operation_id='project'"
    expected = json.loads(host.execute(sql).fetchone()[0])
    assert expected.pop("projectionSeq") == 1
    writes = host.total_changes
    replay = _project(host, screens, now=NOW + timedelta(seconds=3))
    assert replay == expected | {"replayed": True}
    assert host.total_changes == writes + 1
    assert host.execute(COUNTER).fetchone() == ("1",)
    assert _claims(host) == [(A, 1, "projected")]
    assert host.execute("SELECT rev FROM app_state").fetchone() == (2,)
    (row,) = _refs(screens)
    assert saved == ([row] if hook == "after_screen_write" else [])
    assert row[:5] == ("screen_1", 10, replay["refToken"], 1, 1) and len(row) == 6
    screens.delete(10, "screen_1")
    assert _refs(screens) == []


@pytest.mark.parametrize("hook", [None, "before_screen_write", "after_screen_write"])
def test_replacement_d_d2_b2(host, app, tmp_path, hook):
    screens = _screens(tmp_path)
    _create(host, app)
    _create(host, app, B)
    reached, release = Barrier(2, timeout=5), Barrier(2, timeout=5)

    def pause():
        reached.wait()
        release.wait()

    def first():
        with closing(open_host_private(tmp_path / "host")) as other:
            return _project(other, screens, **({hook: pause} if hook else {}))

    with ThreadPoolExecutor(max_workers=1) as pool:
        worker = pool.submit(first)
        if hook:
            reached.wait()
        else:
            assert worker.result(timeout=5)["replayed"] is False
        winner = _project(host, screens, B, now=NOW + timedelta(seconds=1))
        saved = _refs(screens)
        if hook:
            release.wait()
            _fails(409, "projection_invalidated", worker.result, timeout=5)
    assert _claims(host) == [(A, 1, "invalidated"), (B, 2, "projected")]
    assert saved[0][2:5] == (winner["refToken"], 1, 2) and _refs(screens) == saved
    assert "projectionSeq" not in winner
    writes = host.total_changes
    assert _project(host, screens, B) == winner | {"replayed": True}
    _fails(409, "projection_invalidated", _project, host, screens)
    assert host.total_changes == writes and _refs(screens) == saved


def test_screen_ownership_and_deletion(host, app, tmp_path):
    screens = _screens(tmp_path)
    _create(host, app, actor=BOB)
    _fails(404, "unavailable", _project, host, screens, actor=BOB)
    assert _claims(host) == [] and host.execute(COUNTER).fetchone() == ("0",)
    _create(host, app, B)
    delete = partial(screens.delete, 10, "screen_1")
    _fails(409, "screen_missing", _project, host, screens, B, before_screen_write=delete)
    assert _claims(host) == [(B, 1, "invalidated")] and _refs(screens) == []


def test_projection_receipt_committed_before_screen_miss(host, app, tmp_path, monkeypatch):
    screens = _screens(tmp_path)
    _create(host, app)
    check_screen = store._check_screen
    recorded = {}

    def complete_then_delete(*args):
        monkeypatch.setattr(store, "_check_screen", check_screen)
        with closing(open_host_private(tmp_path / "host")) as other:
            recorded.update(_project(other, screens))
        screens.delete(10, "screen_1")
        return check_screen(*args)

    monkeypatch.setattr(store, "_check_screen", complete_then_delete)
    assert _project(host, screens) == recorded | {"replayed": True}
    assert _claims(host) == [(A, 1, "projected")] and _refs(screens) == []


def test_restore_replays_and_fence(app, tmp_path):
    live, drill = _make_nine(tmp_path / "live"), _zones(tmp_path / "drill")
    screens = _screens(live.accounts_dir)
    second = {"operation_id": "second", "expected_rev": 2, "screen_id": "screen_2"}
    with closing(open_host_private(live.private_dir)) as db:
        with db:
            for key, audience in (("conn_rv", fixture.PUBLIC), ("conn_priv", fixture.PRIVATE)):
                fixture._version(db, key, audience=audience)
                fixture._field(db, key)
                fixture._state(db, key)
            fixture._version(db, "retired")
            fixture._state(db, "retired", status="retired")
            db.execute(fixture.GRANT, ("acme", 10, fixture.STAMP))
            db.execute("INSERT INTO host_restore_state VALUES (1, 7, 'original')")
            db.execute(METHOD, ("MV-1", fixture.STAMP))
        _create(db, app)
        for block in app["blocks"]:
            if pin := block["capabilityPin"]:
                pin["connectorId"] = "conn_priv"
        _create(db, app, "priv_app")
        _project(db, screens)
        with pytest.raises(InterruptedError):
            _project(db, screens, **second, before_screen_write=_interrupt)
        saved = _refs(screens)
    backup, authority = tmp_path / "backup", tmp_path / "authority.json"
    backup_stores.backup(live.files(), backup)
    grants = [{"actor_id": 10, "issuer_id": "acme"}]
    _write_authority(
        authority,
        revoked_grants=grants,
        suspended_connectors=["conn_rv", "retired"],
        reconciliation_complete=True,
    )
    backup_stores.restore(backup, drill.files(), authority_path=authority)
    current = external_authority.read_authority(authority_path=authority)
    assert current.generation == 8
    restored = Store(drill.accounts_dir)
    assert _refs(restored) == saved
    with closing(open_host_private(drill.private_dir)) as db:
        assert db.execute(COUNTER).fetchone() == ("2",)
        assert _claims(db) == [(A, 1, "invalidated"), (A, 2, "invalidated")]
        scope = SCOPE | {"authority": current}
        assert store.resolve_screen_app_ref(db, restored, "screen_1", **scope) == {
            "status": "unavailable"
        }
        assert db.execute("SELECT invalidation_seq FROM app_state").fetchall() == [(1,), (1,)]
        status = "SELECT status FROM connector_state WHERE connector_id='retired'"
        assert db.execute(status).fetchone() == ("retired",)
        project = partial(_project, db, restored, authority=current)
        for fields in ({}, second):
            _fails(409, "projection_invalidated", project, **fields)
        result = project(operation_id="fresh", expected_rev=3)
        assert _refs(restored)[0][2:5] == (result["refToken"], 1, 3)
        assert db.execute(COUNTER).fetchone() == ("3",)
        for key in (A, "priv_app"):
            assert store.get_app(db, key, **scope)["liveStatus"] == "capability_unavailable"
