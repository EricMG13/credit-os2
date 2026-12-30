"""Offline checks for IQ selection persistence and restore authority."""

import base64
import json
import re
import sqlite3
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _zones

from deploy_workflow.iq.selections import (
    RefreshedView,
    SelectionError,
    SelectionSource,
    SelectionStore,
    _contains_terms,
)
from deploy_workflow.storage_core import _open_sqlite
from deploy_workflow.storage_core import external_authority as authority
from deploy_workflow.storage_core import host_private as host
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.reconciler import _reconcile_restore
from tools.backup_stores import _host_private_requires_authority, backup, restore

_NOW = datetime(2026, 12, 26, tzinfo=UTC)
_ACTOR = 17
_TARGET = "authorised-view"
_CONTEXT = {"metric": "spread", "periodKind": "spot", "cutOff": _NOW.isoformat()}
_UNAVAILABLE = authority.AuthorityUnavailableError


@pytest.fixture
def external(tmp_path, monkeypatch):
    path = tmp_path / "external.json"
    monkeypatch.setenv(authority.AUTHORITY_ENV, str(path))
    record = {"authority_revision": "grants", "restore_generation": 0, "revoked_grants": []}
    path.write_text(json.dumps(dict(record, dated_at="2026-12-01T00:00:00Z")))
    return path


@pytest.fixture
def db(tmp_path, external):
    with closing(host.open_host_private(tmp_path / "store")) as conn:
        yield conn


def _store(db, hours=0, name=lambda _, issuer, __: None if issuer == "blocked" else issuer):
    auth = authority.read_authority(clock=lambda: _NOW + timedelta(hours=hours))
    return SelectionStore(db, auth, name)


def _body(store, issuers):
    return {
        **_CONTEXT,
        "operationId": store.capability(_ACTOR, "create", _TARGET),
        "sourceRef": _TARGET,
        "subjectIssuerId": issuers[0],
        "memberChoices": [{"issuerId": key, "instrumentIds": ["20", "2", "10"]} for key in issuers],
    }


def _source():
    return SelectionSource(
        "view-1",
        {**_CONTEXT, "termsDescription": "2026 terms"},
        lambda issuer, instruments: (issuer.removeprefix("id:"), instruments),
        source=("view", _TARGET, "view-1"),
        confirmed_origin=("neutral", "independent view"),
        terms_version_id="private-terms-id",
    )


def _count(db, table):
    return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()


def test_v1_upgrade_is_additive_and_atomic(tmp_path):
    path = tmp_path / "host_private.db"
    path.touch(mode=0o600)
    v1 = partial(_open_sqlite, path, (1, host._V1), host._TABLES, triggers=host._TRIGGERS)
    with closing(v1()) as db, db:
        db.execute("INSERT INTO adm_settings VALUES ('existing', 'true', NULL, 'unchanged')")
        db.execute("CREATE TABLE iq_starter_handles (held INTEGER)")
    with pytest.raises(sqlite3.OperationalError, match="already exists"):
        host.open_host_private(tmp_path)
    with closing(v1()) as db, db:
        assert db.execute("SELECT value FROM schema_meta").fetchall() == [("1",)]
        assert not db.execute("SELECT 1 FROM sqlite_schema WHERE name='iq_selections'").fetchone()
        db.execute("DROP TABLE iq_starter_handles")
    for _ in range(2):
        with closing(host.open_host_private(tmp_path)) as db:
            assert db.execute("PRAGMA user_version").fetchone() == (6,)
            saved = db.execute("SELECT key,updated_at FROM adm_settings").fetchall()
            assert saved == [("existing", "unchanged")]
            assert host.iq_workspace_flags(db, _ACTOR) == (False, False, False)
    with pytest.raises(StoreError, match="unsupported"):
        v1(read_only=True)


def test_selection_replay_refresh_and_purge(db):
    labels = {"10": "Ten", "2": "Two", "20": "Twenty"}
    first = _store(db, name=lambda _, issuer, __: labels.get(issuer))
    body = _body(first, ["20", "2", "10"])
    reply = first.create(_ACTOR, body, 30, _source)
    ref = reply["selectionRef"]
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", ref)
    assert len(base64.urlsafe_b64decode(ref + "=")) == 32
    members = reply["summary"]["members"]
    assert [row["issuerId"] for row in members] == ["20", "10", "2"]
    assert members[0]["instrumentIds"] == ["10", "2", "20"]
    assert "private-terms-id" not in json.dumps(reply)
    stored = json.loads(db.execute("SELECT payload FROM iq_selection_versions").fetchone()[0])
    assert stored["termsVersionId"] == "private-terms-id"
    keys = ("sourceKind", "sourceId", "sourceRevision")
    assert [stored[key] for key in keys] == ["view", _TARGET, "view-1"]
    binding = stored["originBinding"]
    assert binding["originState"] == "neutral" and binding["originCause"] == "independent view"

    labels["20"] = "Renamed"
    later = _store(db, 1, first.name)
    replay = later.create(_ACTOR, body, 30, lambda: pytest.fail("receipt reopened the source"))
    assert replay["selectionRef"] == ref
    assert replay["summary"]["members"][0]["displayName"] == "Renamed"
    with pytest.raises(SelectionError, match="revision_conflict"):
        later.create(_ACTOR, {**body, "sourceRef": "another-view"}, 30, _source)
    with pytest.raises(SelectionError, match="not_found"):
        later.resolve(_ACTOR + 1, ref, "view-1")
    with pytest.raises(SelectionError, match="invalid_request"):
        later.create(_ACTOR, {**body, "termsVersionId": "injected"}, 30, _source)

    before = db.execute("SELECT * FROM iq_selection_versions").fetchall()
    for version, view in enumerate(("view-1", "view-2"), 1):
        resolved = later.resolve(_ACTOR, ref, view)
        if version == 2:
            assert resolved["offers"] == ["usePinned", "refresh", "return"]
        refresh = {"selectionRef": ref, "expectedSelectionVersion": 1, "expectedViewRevision": view}
        refresh["operationId"] = resolved["refreshOperationId"]
        result = later.refresh(_ACTOR, refresh, lambda v=view: (v, None))
        assert result["selectionVersion"] == version
        if version == 1:
            assert db.execute("SELECT * FROM iq_selection_versions").fetchall() == before
            assert _count(db, "iq_selection_receipts") == (2,)
    assert db.execute("SELECT expires_at FROM iq_selections").fetchone() == (
        "2027-01-02T00:00:00+00:00",
    )
    assert _store(db, 167, first.name).resolve(_ACTOR, ref, "view-2")["outcome"] == "ready"
    with db:
        sql = "UPDATE iq_selection_versions SET payload=json_remove(payload, '$.originBinding')"
        db.execute(sql)
    refresh.update(expectedSelectionVersion=2, operationId=later.capability(_ACTOR, "refresh", ref))
    for result in (
        later.resolve(_ACTOR, ref, "view-2"),
        later.create(_ACTOR, body, 30, _source),
        later.refresh(_ACTOR, refresh, lambda: ("view-2", None)),
    ):
        assert result["outcome"] == "needsIndependentSelection" and "summary" not in result
    with pytest.raises(SelectionError, match="not_found"):
        _store(db, 168).create(_ACTOR, body, 30, _source)
    assert _count(db, "iq_selection_versions") == (0,)
    assert _count(db, "iq_selection_receipts") == (4,)


@pytest.mark.parametrize(
    "expiry,days",
    [("unreadable", 0), ("2028-01-01", 0), (_NOW.isoformat(), 0), (None, 38), (None, 39)],
)
def test_invalid_or_elapsed_expiry(db, expiry, days):
    store = _store(db)
    body = _body(store, ["20"])
    ref = store.create(_ACTOR, body, 25, _source)["selectionRef"]
    if expiry is not None:
        with db:
            db.execute("UPDATE iq_selections SET expires_at=?", (expiry,))
        with pytest.raises(SelectionError, match="not_found"):
            store.create(_ACTOR, body, 25, _source)
        return
    with pytest.raises(SelectionError, match="not_found"):
        _store(db, days * 24).resolve(_ACTOR, ref, "view-1")
    assert not db.in_transaction
    assert _count(db, "iq_selections") == _count(db, "iq_selection_versions") == (0,)
    assert _count(db, "iq_selection_receipts") == _count(db, "iq_operation_capabilities") == (0,)


def test_live_grants_change(db):
    first = _store(db)
    source = partial(replace, _source(), identify=lambda issuer, items: (issuer, items))
    ref = first.create(_ACTOR, _body(first, ["id:20"]), 25, source)["selectionRef"]
    assert first.resolve(_ACTOR, ref, "view-1")["outcome"] == "ready"
    denied = replace(first.auth, revision="grants-2", revoked_grants=frozenset({(_ACTOR, "20")}))
    store = SelectionStore(db, denied, first.name)
    with pytest.raises(SelectionError, match="not_found"):
        store.resolve(_ACTOR, ref, "view-1")
    sql = "SELECT authority_revision FROM host_restore_state"
    assert db.execute(sql).fetchone() == ("grants-2",)
    with pytest.raises(SelectionError, match="unknown_topic"):
        store.create(_ACTOR, _body(store, ["id:20"]), 25, source)
    store = SelectionStore(db, replace(first.auth, revision="grants-3"), first.name)
    with pytest.raises(_UNAVAILABLE):
        _reconcile_restore(db, store.auth, restoring=True)
    with db:
        _reconcile_restore(db, store.auth)
    assert db.execute(sql).fetchone() == ("grants-3",)
    assert store.resolve(_ACTOR, ref, "view-1")["outcome"] == "ready"


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO iq_starter_handles VALUES ('starter', 17, 0, 'future', '{}')",
        "INSERT INTO iq_operation_capabilities VALUES ('op', 17, 'create', 'view', 0, 'future')",
    ],
)
def test_preview_state_requires_restore_authority(db, tmp_path, sql):
    path = tmp_path / "store/host_private.db"
    assert not _host_private_requires_authority(path)
    with db:
        db.execute(sql)
    assert _host_private_requires_authority(path)


@pytest.mark.parametrize(
    "issuers,limit,hours,code",
    [
        (["20", "2", "10"], 2, 0, "invalid_request"),
        (["20", "id:20"], 25, 0, "invalid_request"),
        (["20", "id:20", "blocked"], 25, 0, "unknown_topic"),
        (["20"], 25, 1, "not_found"),
    ],
)
def test_create_refusals_write_no_selection(db, issuers, limit, hours, code):
    body = _body(_store(db), issuers)
    with pytest.raises(SelectionError, match=code):
        _store(db, hours).create(_ACTOR, body, limit, _source)
    assert _count(db, "iq_selections") == _count(db, "iq_selection_receipts") == (0,)


@pytest.mark.parametrize("key", ("subjectIssuerId", *_CONTEXT))
def test_member_create_requires_context(db, key):
    store = _store(db)
    body = _body(store, ["20"])
    del body[key]
    for request in (body, {**body, key: " "}):
        with pytest.raises(SelectionError, match="invalid_request"):
            store.create(_ACTOR, request, 25, lambda: pytest.fail("opened source"))
    assert _count(db, "iq_selections") == _count(db, "iq_selection_receipts") == (0,)


def test_nine_store_restore_needs_current_authority(tmp_path, external, monkeypatch):
    external.chmod(0o640)
    live = _make_nine(tmp_path / "live")
    targets = _zones(tmp_path / "restore").files()
    legacy, destination = tmp_path / "legacy", tmp_path / "backup"
    backup(live.files(), legacy)
    with closing(host.open_host_private(live.private_dir)) as db:
        with db:
            sql = "INSERT INTO deal_entitlements VALUES (?, 17, 'private_read', 1, 'prior')"
            db.executemany(sql, [("id:20",), ("10",)])
        stale = _store(db)
        body = _body(stale, ["20"])
        ref = stale.create(_ACTOR, body, 25, _source)["selectionRef"]
        unused = _body(stale, ["10"])
        backup(live.files(), destination)
        current = json.loads(external.read_text())
        current.update(revoked_grants=[{"actor_id": _ACTOR, "issuer_id": "20"}])
        external.write_text(json.dumps(current))
        monkeypatch.delenv(authority.AUTHORITY_ENV)
        for source, options in (
            (legacy, {"require_authority": True}),
            (legacy, {"authority_path": tmp_path / "missing.json"}),
            (destination, {}),
        ):
            with pytest.raises(_UNAVAILABLE, match="library cannot be read"):
                restore(source, targets, **options)
        external.write_text(json.dumps(current | {"reconciliation_complete": True}))
        with monkeypatch.context() as absent:
            absent.setitem(sys.modules, "deploy_workflow.storage_core.reconciler", None)
            with pytest.raises(_UNAVAILABLE, match="library cannot be read") as missing:
                restore(destination, targets, authority_path=external)
            assert isinstance(missing.value.__cause__, ModuleNotFoundError)
            assert missing.value.__cause__.name == "deploy_workflow.storage_core.reconciler"
        assert json.loads(external.read_text())["restore_generation"] == 0
        assert not any(path.exists() for path in targets.values())
        restore(destination, targets, authority_path=external)
        monkeypatch.setenv(authority.AUTHORITY_ENV, str(external))
        with db:
            _reconcile_restore(db, authority.read_authority(clock=lambda: _NOW))
        with pytest.raises(_UNAVAILABLE):
            stale.create(_ACTOR, body, 25, _source)
    assert authority.read_authority().generation == 1
    assert external.stat().st_mode & 0o777 == 0o640
    with closing(host.open_host_private(targets["host_private.db"].parent)) as db:
        assert db.execute("SELECT issuer_id FROM deal_entitlements").fetchall() == [("10",)]
        assert db.execute("SELECT generation FROM host_restore_state").fetchone() == (1,)
        with pytest.raises(_UNAVAILABLE):
            SelectionStore(db, stale.auth, stale.name)
        restored = _store(db)
        with pytest.raises(SelectionError, match="not_found"):
            restored.resolve(_ACTOR, ref, "view-1")
        for request in (body, unused):
            with pytest.raises(SelectionError, match="not_found"):
                restored.create(_ACTOR, request, 25, _source)
        assert restored.create(_ACTOR, _body(restored, ["10"]), 25, _source)["outcome"] == "ready"


def test_contains_terms_handles_deep_nesting():
    clean: object = {"ok": True}
    dirty: object = {"termsVersionId": "secret"}
    for _ in range(1500):
        clean = [{"nested": clean}]
        dirty = [{"nested": dirty}]
    assert not _contains_terms(clean)
    assert _contains_terms(dirty)


def test_changed_create_and_replay_issue_refresh_capability(db):
    store = _store(db)
    body = _body(store, ["20"])
    source = partial(replace, _source(), pinned_view_revision="view-0", return_view=None)
    created = store.create(_ACTOR, body, 25, source)
    assert created["outcome"] == "changed"
    assert created["canReturn"] is False
    assert created["refreshOperationId"]
    replayed = store.create(_ACTOR, body, 25, lambda: pytest.fail("receipt reopened source"))
    assert replayed["outcome"] == "changed"
    assert replayed["refreshOperationId"]
    assert replayed["refreshOperationId"] != created["refreshOperationId"]


@pytest.mark.parametrize(
    ("origin", "members_present", "degraded"),
    [
        (("neutral", "independent"), True, False),
        (("derived", "displayed_desk_field"), True, True),
        (("neutral", "independent"), False, True),
    ],
)
def test_refresh_for_saved_updates_or_degrades_selection(db, origin, members_present, degraded):
    store = _store(db)
    created = store.create(_ACTOR, _body(store, ["20"]), 25, _source)
    ref = created["selectionRef"]
    refresh = {
        "selectionRef": ref,
        "operationId": store.capability(_ACTOR, "refresh", ref),
        "expectedSelectionVersion": 1,
        "expectedViewRevision": "view-2",
    }
    seen_versions = []

    def inspect_fresh(saved):
        seen_versions.append(saved["selectionVersion"])
        return RefreshedView("view-2", None, origin, "view-2", members_present)

    reply = store.refresh(_ACTOR, refresh, for_saved=inspect_fresh)
    assert seen_versions == [1]
    assert reply["selectionVersion"] == 2
    row = json.loads(
        db.execute("SELECT payload FROM iq_selection_versions WHERE version=2").fetchone()[0]
    )
    assert row["sourceRevision"] == "view-2"
    if degraded:
        assert reply["outcome"] == "needsIndependentSelection"
        assert row["members"] == [] and row["termsVersionId"] is None
        assert row["originBinding"]["originState"] == "derived"
        assert row["originBinding"]["originCause"] == origin[1]
    else:
        assert reply["outcome"] == "ready"
        assert row["originBinding"]["originState"] == "neutral"
        assert row["originBinding"]["source"] == ["view", _TARGET, "view-2"]


def test_read_authority_supports_explicit_path_and_rejects_empty_prefixed_grant(tmp_path):
    path = tmp_path / "explicit.json"
    record = {"authority_revision": "r1", "restore_generation": 2, "dated_at": _NOW.isoformat()}
    path.write_text(json.dumps(record | {"revoked_grants": []}))
    assert authority.read_authority(authority_path=path).generation == 2
    path.write_text(json.dumps(record | {"revoked_grants": [{"actor_id": 1, "issuer_id": "id:"}]}))
    with pytest.raises(_UNAVAILABLE):
        authority.read_authority(authority_path=path)


def test_save_binding_triggers_restore_authority_and_reconcile_runs_before_bump(
    tmp_path, external, monkeypatch
):
    from deploy_workflow.storage_core import reconciler

    live = _make_nine(tmp_path / "live")
    targets = _zones(tmp_path / "restore").files()
    dest = tmp_path / "backup"
    with closing(host.open_host_private(live.private_dir)) as db, db:
        db.execute("INSERT INTO schema_meta VALUES ('iq_save_binding:screens:abc', '{}')")
    assert _host_private_requires_authority(live.private_dir / host.HOST_PRIVATE_FILE)
    backup(live.files(), dest)
    monkeypatch.delenv(authority.AUTHORITY_ENV)
    record = json.loads(external.read_text()) | {"reconciliation_complete": True}
    external.write_text(json.dumps(record))

    def boom(*_args, **_kwargs):
        raise RuntimeError("reconcile failed")

    with monkeypatch.context() as patched:
        patched.setattr(reconciler, "reconcile", boom)
        with pytest.raises(RuntimeError, match="reconcile failed"):
            restore(dest, targets, authority_path=external)
    assert json.loads(external.read_text())["restore_generation"] == 0

    real_reconcile = reconciler.reconcile
    seen_generations = []

    def trace_reconcile(paths, auth, *, restoring):
        seen_generations.append(auth.generation)
        real_reconcile(paths, auth, restoring=restoring)
        if auth.generation == 1:
            external.write_text(json.dumps(record | {"restore_generation": 1}))

    monkeypatch.setattr(reconciler, "reconcile", trace_reconcile)
    restore(dest, targets, authority_path=external)
    assert seen_generations == [1, 2]
    assert json.loads(external.read_text())["restore_generation"] == 2
