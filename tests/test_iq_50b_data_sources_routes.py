"""EX-50B-01 through EX-50B-04 [CONTROLLED-OFFLINE-FIXTURE]."""

import json
import os
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple, cast
from unittest.mock import patch
from urllib.parse import urlsplit

import pytest
from account_fixtures import make_account
from test_iq_50a_observations import SAMPLE, _draft, _pin
from test_iq_50a_registry_rights import DEFINITION, FIELD, NOW, RIGHTS, _change, _checks
from test_iq_50a_schema_migration import _write_authority
from test_p4_01e_wiring import CONNECTORS, _request
from web_serving import serving, write_web_folder

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.http_base import Reply
from deploy_workflow.iq import connector_observations, connectors, install
from deploy_workflow.iq import store as iq_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto
from react_frontend import Server, _SignalReplies, routes_data_sources, routes_notes

PICKER = "/connected/iq/data-sources"
KEY = "internal_library"
IMPACT = f"{CONNECTORS}/{KEY}/impact-preview"
REPAIR = f"{CONNECTORS}/{KEY}/repair"
PRIVATE = "private-suspended"
UNAVAILABLE = (404, {"error": "unavailable"})
FIELD_SPEC = FIELD | {"field_id": SAMPLE.field_id, "unit": "x", "limitations": "Reported"}


class App(NamedTuple):
    server: Server
    accounts: Path
    host: Path
    authority: Path
    admin: store.Account
    analyst: store.Account
    admin_token: str
    other_admin_token: str
    analyst_token: str

    @property
    def iq(self) -> Path:
        return self.accounts / iq_store.FILE


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[App]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root, host, accounts = (tmp_path / name for name in ("shared", "private", "accounts"))
    root.mkdir()
    authority = tmp_path / "authority.json"
    _write_authority(authority, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    monkeypatch.setenv("SERIES_KEY", "test-value-never-returned")
    now = datetime.now(UTC)
    with closing(store.open_db(accounts)) as db:
        admin = make_account(db, "First Admin", "first@example.test", "admin", now=now)
        other = make_account(db, "Second Admin", "second@example.test", "admin", now=now)
        analyst = make_account(db, "Analyst", "analyst@example.test", "analyst", now=now)
        tokens = tuple(
            sessions.mint_session(db, actor.id, now=now) for actor in (admin, other, analyst)
        )
    with serving(
        root, write_web_folder(tmp_path / "web"), accounts_dir=accounts, host_private_dir=host
    ) as server:
        yield App(server, accounts, host, authority, admin, analyst, *tokens)


def _call(
    app: App, method: str, path: str, token: str, payload: dict[str, object] | None = None
) -> tuple[int, dict[str, Any]]:
    status, _, body = _request(app.server, method, path, token, json.dumps(payload or {}).encode())
    return status, json.loads(body)


def _source(app: App, key: str, **overrides: Any) -> connector_observations.ConnectorObservation:
    definition = DEFINITION | {"fields": [FIELD_SPEC]} | overrides
    issuer = next(iter(definition["audience"]["issuer_ids"]), None)
    right = "display" if definition["rights"]["display"] else "retention"
    checks = tuple(check | {"issuer_id": issuer} for check in _checks(app.admin.id, right))
    with closing(open_host_private(app.host)) as host:
        change = partial(_change, host, app.admin, connector_id=key)
        change(connectors.register_connector, 0, definition=definition)
        change(connectors.validate_connector, 1, checks=checks)
        change(connectors.approve_connector, 2)
        sample = replace(
            SAMPLE, connector_id=key, raw_issuer="issuer", source_locator=str(app.host)
        )
        return connector_observations.record_observation(
            host, actor=app.admin, observation=sample, now=NOW
        )


def _snapshot(app: App) -> tuple[dict[str, str], ...]:
    with (
        install.connect(app.iq, "ro") as iq,
        closing(open_host_private(app.host, read_only=True)) as host,
        closing(store.open_db(app.accounts, create=False)) as accounts,
    ):
        return tuple(map(install.table_digests, (iq, host, accounts)))


def _revision(app: App, key: str = KEY) -> tuple[int, int, int]:
    with closing(open_host_private(app.host, read_only=True)) as host:
        sql = """SELECT rev, invalidation_seq, active_version FROM connector_state
                 WHERE connector_id=?"""
        return host.execute(sql, (key,)).fetchone()


def _observation(key: str, observation_id: str = SAMPLE.observation_id) -> str:
    return f"{PICKER}/{key}/observations/{observation_id}"


def test_impact_preview_writes_nothing_even_when_renewal_is_due(app: App) -> None:
    """EX-50B-01 includes a real IQ draft linked by a durable observation pin."""
    saved = _source(app, KEY)
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        note_id = _draft(iq, app.analyst)
        _pin(iq, host, app.analyst, note_id, saved)
    now = datetime.now(UTC)
    with closing(store.open_db(app.accounts)) as db:
        token = sessions.mint_session(db, app.admin.id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, token, now=now)
    before = _snapshot(app)
    get = partial(_call, app, "GET", token=token)
    observe_host = patch.object(routes_data_sources, "open_host_private", wraps=open_host_private)
    with (
        observe_host as host_open,
        patch.object(install, "connect", wraps=install.connect) as iq_open,
    ):
        status, impact = get(IMPACT + "?action=apply_repair")
        host_open.assert_called_once_with(app.host, read_only=True)
        iq_open.assert_called_once_with(app.iq, "ro")
    assert status == 200
    assert impact == {
        "connectorId": KEY,
        "currentRev": 3,
        "currentStatus": "approved",
        "proposedAction": "apply_repair",
        "affectedDraftCount": 1,
        "affectedEditionCount": 0,
        "cacheInvalidationCount": 1,
        "permissionDelta": {},
        "affectedItems": [{"noteId": note_id, "status": "draft"}],
    }
    for suffix in ("", "?action=", "?action=register", "?action=approve&action=suspend"):
        assert get(IMPACT + suffix) == (400, {"error": "invalid_action"})
    assert get(f"{CONNECTORS}/absent/impact-preview?action=apply_repair") == UNAVAILABLE
    assert _snapshot(app) == before
    assert get(CONNECTORS)[0] == 200
    with closing(store.open_db(app.accounts, create=False)) as db:
        assert not sessions.refresh_due(db, token, now=datetime.now(UTC))


def test_impact_preview_rejects_expired_and_disabled_admin_sessions(app: App) -> None:
    _source(app, KEY)
    path = IMPACT + "?action=apply_repair"
    with closing(store.open_db(app.accounts)) as db:
        created = datetime.now(UTC) - sessions.SESSION_LENGTH
        expired = sessions.mint_session(db, app.admin.id, now=created)
        assert _call(app, "GET", path, expired) == (401, {"error": "sign in first"})
        store.disable_account(db, app.admin.id)
    assert _call(app, "GET", path, app.admin_token) == (401, {"error": "sign in first"})


def test_stale_preview_and_idempotent_repair(app: App) -> None:
    """EX-50B-02/03 use two Admin sessions and compare the persisted state after each step."""
    _source(app, KEY)
    now = datetime.now(UTC)
    with closing(store.open_db(app.accounts)) as db:
        token = sessions.mint_session(db, app.admin.id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, token, now=now)
    preview = partial(_call, app, "GET", IMPACT + "?action=apply_repair", token)
    apply = partial(_call, app, "POST", REPAIR, token)
    before = _snapshot(app)
    status, impact = preview()
    assert status == 200 and impact["currentRev"] == 3
    assert _snapshot(app) == before
    request = {
        "expectedRev": impact["currentRev"],
        "action": "apply_repair",
        "operationId": "repair-1",
        "reason": "Restore after review",
    }
    rev, invalidations, version = _revision(app)
    suspend = {"connectorId": KEY, "action": "suspend", "expectedRev": rev, "operationId": "pause"}
    status, receipt = _call(app, "POST", CONNECTORS, app.other_admin_token, suspend)
    assert (status, receipt["rev"], receipt["status"]) == (200, rev + 1, "suspended")
    before = _snapshot(app)
    assert apply(request) == (
        409,
        {"error": "stale_preview", "message": "This source has changed. Review the latest impact."},
    )
    assert _snapshot(app) == before
    status, impact = preview()
    assert status == 200 and impact["currentRev"] == rev + 1
    assert impact["permissionDelta"]["display"] == {"before": False, "after": True}
    request["expectedRev"] = impact["currentRev"]
    status, applied = apply(request)
    assert (status, applied["rev"], applied["status"], applied["replayed"]) == (
        200,
        rev + 2,
        "approved",
        False,
    )
    assert _revision(app) == (rev + 2, invalidations + 2, version)
    with closing(open_host_private(app.host, read_only=True)) as host:
        sql = """SELECT action, expected_rev, result_rev FROM connector_audit_ops
                 WHERE operation_id=?"""
        assert host.execute(sql, ("repair-1",)).fetchall() == [("apply_repair", rev + 1, rev + 2)]
    after = _snapshot(app)
    assert after[2] == before[2]
    assert apply(request) == (200, applied | {"replayed": True})
    assert _snapshot(app) == after
    assert apply(request | {"reason": "Different reason"}) == (409, {"error": "operation_conflict"})
    assert _snapshot(app) == after


def _restricted_sources(app: App) -> None:
    _source(app, "display-denied", rights=RIGHTS | {"display": False})
    audience = {"scope": "named_accounts", "account_ids": [app.admin.id], "issuer_ids": []}
    _source(app, "account-denied", audience=audience)
    private = {"scope": "private_issuer", "account_ids": [], "issuer_ids": ["issuer"]}
    _source(app, PRIVATE, audience=private)
    _source(app, "public-suspended")
    with closing(open_host_private(app.host)) as db:
        with store.write_transaction(db):
            grant = DealEntitlementDto(
                "issuer", app.analyst.id, "private_read", app.admin.id, NOW.isoformat()
            )
            entitlements.grant_entitlement(db, grant)
        status, _ = _call(app, "GET", _observation(PRIVATE), app.analyst_token)
        assert status == 200  # The same private observation was accessible before suspension.
        for key in (PRIVATE, "public-suspended"):
            _change(db, app.admin, connectors.suspend_connector, 3, connector_id=key)


def test_analyst_picker_projection_and_d17(app: App) -> None:
    """EX-50B-04 compares same-path permitted, suspended, denied and absent controls."""
    saved = _source(app, KEY)
    _restricted_sources(app)
    get = partial(_call, app, "GET", token=app.analyst_token)
    status, payload = get(PICKER)
    assert (status, set(payload)) == (200, {"connectors"})
    visible = {row["connectorId"]: row for row in payload["connectors"]}
    public = {
        "connectorId": KEY,
        "displayName": "Series",
        "sourceClass": "macro",
        "cutoffPolicy": "as_of_date",
        "coverage": ["period"],
        "freshness": "unavailable",
        "fields": [
            {"fieldId": SAMPLE.field_id, "label": "Spread", "unit": "x", "limitations": "Reported"}
        ],
        "rights": RIGHTS,
    }
    suspended = {"connectorId": "public-suspended", "rights": dict.fromkeys(RIGHTS, False)}
    assert visible == {KEY: public, "public-suspended": public | suspended}
    status, payload = get(_observation(KEY))
    assert status == 200
    item = payload["observation"]
    assert (item["valueText"], item["displayText"], item["unit"], item["rights"]) == (
        "4.25",
        "4.3x",
        "x",
        RIGHTS,
    )
    assert item["observationVersion"] == saved.observation_version
    assert str(app.host) not in json.dumps(payload)
    denied = (PRIVATE, "public-suspended", "display-denied", "account-denied", "absent", "%FF")
    for path in (*map(_observation, denied), _observation(KEY, "missing")):
        assert get(path) == UNAVAILABLE
    _write_authority(app.authority, dated_at="2025-01-01T00:00:00Z", suspended_connectors=[KEY])
    assert get(PICKER) == (200, {"connectors": [public | suspended]})
    assert get(_observation(KEY)) == UNAVAILABLE
    app.authority.unlink()
    assert get(PICKER) == get(_observation(KEY)) == (503, {"error": "unavailable"})


def test_admin_auth_and_lifecycle(app: App) -> None:
    """EX-50B-04 includes collection mutations and positive Admin listing."""
    key = "series-a"
    change = partial(_call, app, "POST", CONNECTORS, app.admin_token)
    base = {"connectorId": key, "definition": DEFINITION, "checks": list(_checks(app.admin.id))}
    register = base | {"action": "register", "expectedRev": 0, "operationId": "invalid"}
    rejected = (422, {"error": "invalid_connector_id"})
    for invalid in ("bad/id", "bad..id", "bad id", "bad%2Fid", "."):
        assert change(register | {"connectorId": invalid}) == rejected
    for rev, action in enumerate(("register", "validate", "approve", "suspend", "retire")):
        request = base | {"action": action, "expectedRev": rev, "operationId": f"change-{rev}"}
        status, receipt = change(request)
        assert (status, receipt["connectorId"], receipt["rev"]) == (200, key, rev + 1)
    status, payload = _call(app, "GET", CONNECTORS, app.admin_token)
    assert status == 200
    listing = payload["connectors"]
    assert len(listing) == 1 and listing[0]["credentialBindingName"] == "SERIES_KEY"
    assert "test-value-never-returned" not in json.dumps(payload)
    before = _snapshot(app)
    endpoints = (("GET", CONNECTORS), ("POST", CONNECTORS), ("GET", IMPACT), ("POST", REPAIR))
    for method, path in endpoints:
        assert _call(app, method, path, app.analyst_token) == (403, {"error": "forbidden"})
        assert _call(app, method, path, "")[0] == 401
    assert _snapshot(app) == before


def test_disabled_session_is_rejected_by_the_http_gate(app: App) -> None:
    _source(app, KEY)
    get = partial(_call, app, "GET", token=app.analyst_token)
    assert get(_observation(KEY))[0] == 200
    with closing(store.open_db(app.accounts)) as db:
        store.disable_account(db, app.analyst.id)
    for path in (PICKER, _observation(KEY)):
        assert get(path) == (401, {"error": "sign in first"})


def test_analyst_request_fails_closed(app: App) -> None:
    handler = object.__new__(cast(type[_SignalReplies], app.server.RequestHandlerClass))
    routes = handler._routes
    assert routes is not None and not routes.preview and routes.host_private_dir == app.host
    handler.command = "GET"
    for actor, config, status in (
        (replace(app.analyst, disabled=True), routes, 404),
        (app.analyst, routes._replace(host_private_dir=None), 503),
        (app.analyst, routes._replace(preview=True), 503),
    ):
        handler.account = actor
        for path in (PICKER, _observation(KEY)):
            with pytest.raises(Reply) as denied:
                routes_notes._iq_request(handler, urlsplit(path), config)
            assert (denied.value.status, denied.value.body) == (status, {"error": "unavailable"})


def test_repair_requires_an_action_revision_operation_and_reason(app: App) -> None:
    _source(app, KEY)
    apply = partial(_call, app, "POST", REPAIR, app.admin_token)
    before = _snapshot(app)
    op = "repair-2"
    request = {"expectedRev": 3, "action": "apply_repair", "operationId": op, "reason": "Repair"}
    for field in request:
        payload = {key: value for key, value in request.items() if key != field}
        assert apply(payload)[0] == 400
    assert apply(request | {"expectedRev": True}) == (400, {"error": "invalid_request"})
    assert apply(request | {"reason": " "}) == (400, {"error": "reason_required"})
    assert _snapshot(app) == before
