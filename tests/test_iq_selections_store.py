"""Offline checks for Wave 1 selection storage and the external restore authority."""

import base64
import json
import re
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones

from deploy_workflow.iq.selections import SelectionError, SelectionSource, SelectionStore
from deploy_workflow.storage_core import _open_sqlite
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import (
    _DDL,
    _TABLES,
    _TRIGGERS,
    iq_workspace_flags,
    open_host_private,
)
from deploy_workflow.storage_core.protocols import StoreError
from tools.backup_stores import backup, restore

_NOW = datetime(2026, 12, 26, tzinfo=UTC)
_ACTOR = 17
_TARGET = "authorised-view"


@pytest.fixture
def external(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "external.json"
    monkeypatch.setenv(AUTHORITY_ENV, str(path))
    authority = {
        "authority_revision": "grant-set-7",
        "restore_generation": 0,
        "dated_at": "2026-12-01T00:00:00Z",
        "revoked_grants": [],
    }
    path.write_text(json.dumps(authority))
    return path


def _create(operation: str, issuers: list[str]) -> dict:
    return {
        "operationId": operation,
        "sourceRef": _TARGET,
        "subjectIssuerId": issuers[0],
        "memberChoices": [{"issuerId": key, "instrumentIds": ["20", "2", "10"]} for key in issuers],
    }


def _source() -> SelectionSource:
    return SelectionSource(
        "view-1",
        {"metric": "spread", "termsDescription": "2026 terms"},
        lambda issuer, instruments: (issuer.removeprefix("id:"), instruments),
        True,
        terms_version_id="private-terms-id",
    )


@pytest.mark.parametrize("collision", [False, True])
def test_v1_upgrade_is_additive_and_atomic(tmp_path: Path, collision: bool) -> None:
    tmp_path.chmod(0o700)
    path = tmp_path / "host_private.db"
    path.touch(mode=0o600)
    with closing(_open_sqlite(path, (1, _DDL), _TABLES, triggers=_TRIGGERS)) as db, db:
        db.execute("INSERT INTO adm_settings VALUES ('existing', 'true', NULL, 'unchanged')")
        if collision:
            db.execute("CREATE TABLE iq_starter_handles (held INTEGER)")
    if collision:
        with pytest.raises(sqlite3.OperationalError, match="already exists"):
            open_host_private(tmp_path)
        with closing(
            _open_sqlite(path, (1, _DDL), _TABLES, triggers=_TRIGGERS, read_only=True)
        ) as db:
            assert db.execute("SELECT value FROM schema_meta").fetchall() == [("1",)]
            table = db.execute("SELECT name FROM sqlite_schema WHERE name='iq_selections'")
            assert table.fetchone() is None
    else:
        for _ in range(2):
            with closing(open_host_private(tmp_path)) as db:
                assert db.execute("PRAGMA user_version").fetchone() == (2,)
                assert db.execute("SELECT key,updated_at FROM adm_settings").fetchall() == [
                    ("existing", "unchanged"),
                ]
                assert iq_workspace_flags(db, _ACTOR) == (False, False, False)
        with pytest.raises(StoreError, match="unsupported"):
            _open_sqlite(path, (1, _DDL), _TABLES, triggers=_TRIGGERS, read_only=True)


def test_selection_replay_refresh_and_purge(tmp_path: Path, external: Path) -> None:
    labels = {"10": "Ten", "2": "Two", "20": "Twenty"}

    with closing(open_host_private(tmp_path / "store")) as db:

        def at(**delta: int) -> SelectionStore:
            authority = read_authority(clock=lambda: _NOW + timedelta(**delta))
            return SelectionStore(db, authority, lambda _, issuer, __: labels.get(issuer))

        first = at()
        op = first.capability(_ACTOR, "create", _TARGET)
        body = _create(op, ["20", "2", "10"])
        reply = first.create(_ACTOR, body, 30, _source)
        ref = reply["selectionRef"]
        assert re.fullmatch(r"[A-Za-z0-9_-]{43}", ref)
        assert len(base64.urlsafe_b64decode(ref + "=")) == 32
        assert [row["issuerId"] for row in reply["summary"]["members"]] == ["20", "10", "2"]
        assert reply["summary"]["members"][0]["instrumentIds"] == ["10", "2", "20"]
        assert "private-terms-id" not in json.dumps(reply)
        (stored,) = db.execute("SELECT payload FROM iq_selection_versions").fetchone()
        assert "private-terms-id" in stored

        labels["20"] = "Renamed"
        later = at(hours=1)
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
        ready = later.resolve(_ACTOR, ref, "view-1")
        refresh = {
            "operationId": ready["refreshOperationId"],
            "selectionRef": ref,
            "expectedSelectionVersion": 1,
            "expectedViewRevision": "view-1",
        }
        assert later.refresh(_ACTOR, refresh, lambda: ("view-1", None))["selectionVersion"] == 1
        assert db.execute("SELECT * FROM iq_selection_versions").fetchall() == before
        assert db.execute("SELECT COUNT(*) FROM iq_selection_receipts").fetchone() == (2,)
        changed = later.resolve(_ACTOR, ref, "view-2")
        assert changed["offers"] == ["usePinned", "refresh", "return"]
        moved = {
            **refresh,
            "expectedViewRevision": "view-2",
            "operationId": changed["refreshOperationId"],
        }
        assert later.refresh(_ACTOR, moved, lambda: ("view-2", None))["selectionVersion"] == 2
        expires = db.execute("SELECT expires_at FROM iq_selections").fetchone()
        assert expires == ("2027-01-02T00:00:00+00:00",)
        assert at(hours=167, minutes=59).resolve(_ACTOR, ref, "view-2")["outcome"] == "ready"
        for elapsed, receipts in [(168, 3), (168 + 30 * 24, 0)]:
            with pytest.raises(SelectionError, match="not_found"):
                at(hours=elapsed).create(_ACTOR, body, 30, _source)
            assert db.execute("SELECT COUNT(*) FROM iq_selection_versions").fetchone() == (0,)
            count = db.execute("SELECT COUNT(*) FROM iq_selection_receipts").fetchone()
            assert count == (receipts,)


@pytest.mark.parametrize(
    "case",
    [
        (["20", "2", "10"], 2, 0, "invalid_request"),
        (["20", "id:20"], 25, 0, "invalid_request"),
        (["20", "id:20", "blocked"], 25, 0, "unknown_topic"),
        (["20"], 25, 1, "not_found"),
    ],
)
def test_create_refusals_write_no_selection(
    tmp_path: Path,
    external: Path,
    case: tuple[list[str], int, int, str],
) -> None:
    issuers, limit, hours, code = case
    with closing(open_host_private(tmp_path / "store")) as db:

        def at(offset: int) -> SelectionStore:
            authority = read_authority(clock=lambda: _NOW + timedelta(hours=offset))
            return SelectionStore(
                db, authority, lambda _, key, __: None if key == "blocked" else key
            )

        op = at(0).capability(_ACTOR, "create", _TARGET)
        with pytest.raises(SelectionError, match=code):
            at(hours).create(_ACTOR, _create(op, issuers), limit, _source)
        assert db.execute("SELECT COUNT(*) FROM iq_selections").fetchone() == (0,)
        assert db.execute("SELECT COUNT(*) FROM iq_selection_receipts").fetchone() == (0,)


def test_nine_store_restore_needs_current_authority(
    tmp_path: Path,
    external: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    live = _make_nine(tmp_path / "live")
    targets = _zones(tmp_path / "restore")
    legacy = tmp_path / "legacy"
    backup(live.files(), legacy)
    old_authority = read_authority()
    with closing(open_host_private(live.private_dir)) as db, db:
        db.execute("INSERT INTO deal_entitlements VALUES ('id:20', 17, 'private_read', 1, 'prior')")
        db.execute("INSERT INTO deal_entitlements VALUES ('10', 17, 'private_read', 1, 'prior')")
    with closing(open_host_private(live.private_dir)) as db:
        store = SelectionStore(db, old_authority, lambda actor, issuer, instruments: issuer)
        op = store.capability(_ACTOR, "create", _TARGET)
        revoked = store.create(_ACTOR, _create(op, ["20"]), 25, _source)
        unused = store.capability(_ACTOR, "create", _TARGET)
    destination = tmp_path / "backup"
    backup(live.files(), destination)
    current = json.loads(external.read_text())
    monkeypatch.delenv(AUTHORITY_ENV)
    for options in ({"require_authority": True}, {"authority_path": tmp_path / "missing.json"}):
        with pytest.raises(AuthorityUnavailableError, match="library cannot be read"):
            restore(legacy, targets.files(), **options)
    with pytest.raises(AuthorityUnavailableError, match="library cannot be read"):
        restore(destination, targets.files())

    current["revoked_grants"] = [{"actor_id": 17, "issuer_id": "20"}]
    external.write_text(json.dumps(current))
    with monkeypatch.context() as absent:
        absent.setitem(sys.modules, "deploy_workflow.storage_core.reconciler", None)
        with pytest.raises(AuthorityUnavailableError, match="library cannot be read"):
            restore(destination, targets.files(), authority_path=external)
    assert json.loads(external.read_text())["restore_generation"] == 0
    assert not any(path.exists() for path in targets.files().values())
    restore(destination, targets.files(), authority_path=external)
    monkeypatch.setenv(AUTHORITY_ENV, str(external))
    assert read_authority().generation == 1
    with closing(open_host_private(targets.private_dir)) as db:
        assert db.execute("SELECT issuer_id FROM deal_entitlements").fetchall() == [("10",)]
        assert db.execute("SELECT generation FROM host_restore_state").fetchone() == (1,)
        with pytest.raises(AuthorityUnavailableError):
            SelectionStore(db, old_authority, lambda actor, issuer, instruments: issuer)
        restored = SelectionStore(db, read_authority(), lambda actor, issuer, instruments: issuer)
        with pytest.raises(SelectionError, match="not_found"):
            restored.resolve(_ACTOR, revoked["selectionRef"], "view-1")
        with pytest.raises(SelectionError, match="not_found"):
            restored.create(_ACTOR, _create(unused, ["10"]), 25, _source)
        fresh = restored.capability(_ACTOR, "create", _TARGET)
        assert restored.create(_ACTOR, _create(fresh, ["10"]), 25, _source)["outcome"] == "ready"
