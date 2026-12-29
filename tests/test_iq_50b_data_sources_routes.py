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
from test_iq_40a_publication_authority import ProofKey
from test_iq_50a_observations import SAMPLE, _draft, _pin
from test_iq_50a_registry_rights import DEFINITION, FIELD, NOW, RIGHTS, _change, _checks
from test_iq_50a_schema_migration import _write_authority
from test_p4_01e_wiring import CONNECTORS, _request
from web_serving import serving, write_web_folder

import react_frontend
from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.http_base import Reply
from deploy_workflow.iq import connector_observations, connectors, install, notes
from deploy_workflow.iq import store as iq_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto, UserFeatureGrantDto
from react_frontend import Server, _SignalReplies, routes_data_sources, routes_notes
from react_frontend import iq as iq_routes
from react_frontend.coverage_engine.authz import Principal

PICKER = "/connected/iq/data-sources"
KEY = "internal_library"
IMPACT = f"{CONNECTORS}/{KEY}/impact-preview"
REPAIR = f"{CONNECTORS}/{KEY}/repair"
PRIVATE = "private-suspended"
UNAVAILABLE = (404, {"error": "unavailable"})
SERVICE_UNAVAILABLE = (503, {"error": "unavailable"})
INVALID_REQUEST = (400, {"error": "invalid_request"})
STALE_PREVIEW = (
    409,
    {"error": "stale_preview", "message": "This source has changed. Review the latest impact."},
)
FIELD_SPEC = FIELD | {
    "field_id": SAMPLE.field_id,
    "unit": SAMPLE.unit,
    "scale": SAMPLE.scale,
    "currency": SAMPLE.currency,
    "definition": SAMPLE.definition,
    "limitations": "Reported",
}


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


@pytest.fixture(scope="module")
def publication_signing() -> ProofKey:
    return ProofKey()


@pytest.fixture
def app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, publication_signing: ProofKey
) -> Iterator[App]:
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
        root,
        write_web_folder(tmp_path / "web"),
        accounts_dir=accounts,
        host_private_dir=host,
        shared_catalog_dir=tmp_path / "catalog",
        publication_config=publication_signing.config,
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


def _publication_draft(app: App, stores: routes_notes.NoteStores, *, label: str = "private") -> int:
    status, body = routes_notes.handle_notes_create_post(
        app.admin,
        stores=stores,
        payload={
            "title": "Draft",
            "text": "Analyst prose",
            "issuer_id": SAMPLE.issuer_id,
            "mnpi_label": label,
        },
    )
    assert status == 201
    note_id = body["id"]
    assert isinstance(note_id, int)
    return note_id


def test_draft_publish_preview_does_not_need_an_operation_id(app: App) -> None:
    handler = object.__new__(cast(type[_SignalReplies], app.server.RequestHandlerClass))
    routes = handler._routes
    assert routes is not None and isinstance(routes.iq, iq_routes.Deps)
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        stores = routes_notes._with_publication(
            routes_notes.NoteStores(iq, host), routes, routes.iq, app.admin.id, ro=True
        )
        note = _publication_draft(app, stores)
        status, body = routes_notes.handle_note_publish_preview(
            app.admin, note, stores=stores, payload="rev=1&eligible_rows_only=false"
        )
    assert status == 200
    assert body["authorityState"] == "held"
    assert body["eligible"] is False


def test_implicit_publication_retry_rechecks_the_original_audience(
    app: App, publication_signing: ProofKey
) -> None:
    saved = _source(app, KEY)
    post = partial(_call, app, "POST", token=app.admin_token)
    author = [app.admin.id]
    audience = [*author, app.analyst.id]
    activation = routes_notes._ACTIVATION
    activated = (200, {"authorityState": "d04a_controlled_proof"})
    assert post(activation, payload=publication_signing.envelope(author, audience)) == activated
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        note = _publication_draft(app, routes_notes.NoteStores(iq, host), label="public")
        _pin(iq, host, app.admin, note, saved)

    path = f"/connected/iq/notes/{note}/publish"
    request: dict[str, object] = {"rev": 1}
    with patch.object(notes, "_record_publication", side_effect=OSError("interrupted")):
        assert post(path, payload=request) == (503, {"error": "notes_unavailable"})
    with install.connect(app.iq, "ro") as iq:
        operation = notes.publication_operation(iq, note)
        assert operation is not None and operation["status"] == "committed_iq"
        assert json.loads(operation["audience_json"]) == audience

    assert post(activation, payload=publication_signing.envelope(author, author)) == activated
    _restrict_to_author(app)
    assert _call(app, "GET", _observation(KEY), app.analyst_token) == UNAVAILABLE
    before = _snapshot(app)[:2]
    assert post(path, payload=request) == (422, {"error": "retention_not_permitted"})
    assert _snapshot(app)[:2] == before


def _restrict_to_author(app: App) -> None:
    audience = {"scope": "named_accounts", "account_ids": [app.admin.id], "issuer_ids": []}
    definition = DEFINITION | {"version": 2, "fields": [FIELD_SPEC], "audience": audience}
    with closing(open_host_private(app.host)) as host:
        change = partial(_change, host, app.admin, connector_id=KEY)
        change(connectors.register_connector, 3, definition=definition)
        change(connectors.validate_connector, 4, checks=_checks(app.admin.id))
        change(connectors.approve_connector, 5)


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
    digest = impact.pop("impactDigest")
    assert len(digest) == 64 and all(char in "0123456789abcdef" for char in digest)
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


def _repair_request(rev: int, digest: object) -> dict[str, object]:
    return {
        "expectedRev": rev,
        "expectedImpactDigest": digest,
        "action": "apply_repair",
        "operationId": "repair-reviewed",
        "reason": "Repair after reviewing impact",
    }


def _reviewed_repair(app: App) -> dict[str, object]:
    status, impact = _call(app, "GET", IMPACT + "?action=apply_repair", app.admin_token)
    assert status == 200
    return _repair_request(impact["currentRev"], impact["impactDigest"])


def test_preview_and_repair_refuse_iq_startup_failure(
    app: App, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _source(app, KEY)
    root, web = tmp_path / "off-root", tmp_path / "off-web"
    root.mkdir()
    startup = iq_routes.Off("not_this_build"), None
    request = _reviewed_repair(app)
    monkeypatch.setattr(react_frontend, "_open_iq", lambda *args, **kwargs: startup)
    before = _snapshot(app)
    with serving(
        root,
        write_web_folder(web),
        accounts_dir=app.accounts,
        host_private_dir=app.host,
    ) as server:
        off = app._replace(server=server)
        path = IMPACT + "?action=apply_repair"
        assert _call(off, "GET", path, off.admin_token) == SERVICE_UNAVAILABLE
        repair = partial(_call, off, "POST", REPAIR, off.admin_token)
        assert repair(request) == SERVICE_UNAVAILABLE
        assert _call(off, "GET", CONNECTORS, off.admin_token)[0] == 200
    assert _snapshot(app) == before


def test_impact_and_repair_refuse_missing_iq_with_host_pins(app: App) -> None:
    saved = _source(app, KEY)
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        _pin(iq, host, app.analyst, _draft(iq, app.analyst), saved)
    request = _reviewed_repair(app)
    app.iq.unlink()
    path = IMPACT + "?action=apply_repair"
    assert _call(app, "GET", path, app.admin_token) == SERVICE_UNAVAILABLE
    assert _call(app, "POST", REPAIR, app.admin_token, request) == SERVICE_UNAVAILABLE
    assert _revision(app) == (3, 1, 1)
    assert not app.iq.exists()


def _stage_version(app: App, version: int, rev: int, **field_rights: bool) -> None:
    field = FIELD_SPEC | {"rights_override": field_rights}
    definition = DEFINITION | {"version": version, "fields": [field]}
    with closing(open_host_private(app.host)) as host:
        change = partial(_change, host, app.admin, connector_id=KEY)
        change(connectors.register_connector, rev, definition=definition)
        change(connectors.validate_connector, rev + 1, checks=_checks(app.admin.id))


def test_preview_and_repair_use_the_same_explicit_target_version(app: App) -> None:
    _source(app, KEY)
    _stage_version(app, 2, 3, display=False)
    _stage_version(app, 3, 5, quote=False)
    preview = partial(_call, app, "GET", token=app.admin_token)
    repair = partial(_call, app, "POST", REPAIR, app.admin_token)
    path = IMPACT + "?action=apply_repair"
    status, impact = preview(path + "&targetVersion=2")
    assert status == 200 and impact["currentRev"] == 7
    permission = {"before": RIGHTS, "after": RIGHTS | {"display": False}}
    assert impact["permissionDelta"] == {"fields": {SAMPLE.field_id: permission}}
    latest_status, latest = preview(path)
    assert latest_status == 200 and latest["impactDigest"] != impact["impactDigest"]
    request = _repair_request(7, impact["impactDigest"]) | {"targetVersion": 2}
    before = _snapshot(app)
    for value in ("", "0", "-1", "2.0", "9223372036854775808", "2&targetVersion=3"):
        assert preview(path + "&targetVersion=" + value) == INVALID_REQUEST
    for value in (None, False, 0, -1, "2", 2.0, 2**63):
        assert repair(request | {"targetVersion": value}) == INVALID_REQUEST
    assert _snapshot(app) == before
    status, applied = repair(request)
    assert (status, applied["activeVersion"], applied["rev"]) == (200, 2, 8)
    assert repair(request) == (200, applied | {"replayed": True})
    replay_conflict = (409, {"error": "operation_conflict"})
    assert repair(request | {"targetVersion": 3}) == replay_conflict


def test_repair_checks_impact_digest_after_note_pin_changes(app: App) -> None:
    saved = _source(app, KEY)
    path = IMPACT + "?action=apply_repair"
    status, impact = _call(app, "GET", path, app.admin_token)
    assert status == 200 and impact["affectedItems"] == []
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        note = _draft(iq, app.analyst)
        _pin(iq, host, app.analyst, note, saved)
    before = _snapshot(app)
    request = _repair_request(3, impact["impactDigest"])
    repair = partial(_call, app, "POST", REPAIR, app.admin_token)
    assert repair(request) == STALE_PREVIEW
    assert _snapshot(app) == before
    status, current = _call(app, "GET", path, app.admin_token)
    assert status == 200 and current["currentRev"] == 3
    assert current["affectedItems"] == [{"noteId": note, "status": "draft"}]
    assert current["impactDigest"] != impact["impactDigest"]
    assert repair(request | {"expectedImpactDigest": current["impactDigest"]})[0] == 200


@pytest.mark.parametrize("boundary", [None, "accounts", "shared", "private", "catalog"])
def test_http_authority_outage_blocks_access_and_activation_but_allows_revocation(
    app: App, monkeypatch: pytest.MonkeyPatch, boundary: str | None
) -> None:
    saved = _source(app, KEY)
    _stage_version(app, 2, 3)
    with install.connect(app.iq) as iq, closing(open_host_private(app.host)) as host:
        note = _publication_draft(app, routes_notes.NoteStores(iq, host))
        _pin(iq, host, app.admin, note, saved)
    get_note = partial(_call, app, "GET", f"/connected/iq/notes/{note}", app.admin_token)
    assert get_note()[0] == 200
    if boundary is None:
        monkeypatch.delenv(AUTHORITY_ENV)
    else:
        misplaced = app.authority.parent / boundary / "authority.json"
        misplaced.write_bytes(app.authority.read_bytes())
        monkeypatch.setenv(AUTHORITY_ENV, str(misplaced))

    assert get_note() == (404, {"error": "not_found"})
    for path in (PICKER, _observation(KEY)):
        assert _call(app, "GET", path, app.analyst_token) == SERVICE_UNAVAILABLE
    mutate = partial(_call, app, "POST", CONNECTORS, app.admin_token)
    action = {"connectorId": KEY, "expectedRev": 5, "operationId": "authority-outage-approve"}
    assert mutate(action | {"action": "approve", "targetVersion": 2}) == SERVICE_UNAVAILABLE
    repair = partial(_call, app, "POST", REPAIR, app.admin_token)
    assert repair(_reviewed_repair(app)) == SERVICE_UNAVAILABLE
    assert _revision(app)[0] == 5
    status, suspended = mutate(action | {"action": "suspend", "operationId": "outage-suspend"})
    assert (status, suspended["status"], suspended["rev"]) == (200, "suspended", 6)
    assert repair(_reviewed_repair(app)) == SERVICE_UNAVAILABLE
    retire = action | {"action": "retire", "expectedRev": 6, "operationId": "outage-retire"}
    status, retired = mutate(retire)
    assert (status, retired["status"], retired["rev"]) == (200, "retired", 7)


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
        "expectedImpactDigest": impact["impactDigest"],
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
    request["expectedImpactDigest"] = impact["impactDigest"]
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
    base = {"connectorId": key}
    register = base | {
        "action": "register",
        "expectedRev": 0,
        "operationId": "invalid",
        "definition": DEFINITION,
    }
    rejected = (422, {"error": "invalid_connector_id"})
    for invalid in ("bad/id", "bad..id", "bad id", "bad%2Fid", "."):
        assert change(register | {"connectorId": invalid}) == rejected
    for rev, action in enumerate(("register", "validate", "approve", "suspend", "retire")):
        request: dict[str, object] = base | {
            "action": action,
            "expectedRev": rev,
            "operationId": f"change-{rev}",
        }
        if action == "register":
            request["definition"] = DEFINITION
        if action == "validate":
            request["checks"] = list(_checks(app.admin.id))
        status, receipt = change(request)
        assert (status, receipt["connectorId"], receipt["rev"]) == (200, key, rev + 1)
    status, payload = _call(app, "GET", CONNECTORS, app.admin_token)
    assert status == 200
    listing = payload["connectors"]
    assert len(listing) == 1 and listing[0]["credentialBindingName"] == "SERIES_KEY"
    assert set(listing[0]) == {
        "connector_id",
        "display_name",
        "status",
        "last_success_at",
        "active_version",
        "rev",
        "credentialBindingName",
        "fields",
        "rights_json",
        "audience_json",
        "supported_dimensions_json",
    }
    assert "test-value-never-returned" not in json.dumps(payload)
    before = _snapshot(app)
    endpoints = (("GET", CONNECTORS), ("POST", CONNECTORS), ("GET", IMPACT), ("POST", REPAIR))
    for method, path in endpoints:
        assert _call(app, method, path, app.analyst_token) == (403, {"error": "forbidden"})
        assert _call(app, method, path, "")[0] == 401
    assert _snapshot(app) == before


def test_registration_rejects_credentials_and_unknown_fields(app: App) -> None:
    register = {
        "connectorId": KEY,
        "action": "register",
        "expectedRev": 0,
        "operationId": "register",
        "definition": DEFINITION,
    }
    post = partial(_call, app, "POST", CONNECTORS, app.admin_token)
    before = _snapshot(app)
    endpoints = (
        "https://user:password@example.test/data",
        "https://example.test?token=secret",
    )
    invalid_definition = (422, {"error": "invalid_definition"})
    for endpoint in endpoints:
        definition = DEFINITION | {"approved_endpoints": [endpoint]}
        assert post(register | {"definition": definition}) == invalid_definition
    field = FIELD | {"secret": "credential"}
    for payload in (
        register | {"secret": "credential"},
        register | {"definition": DEFINITION | {"secret": "credential"}},
        register | {"definition": DEFINITION | {"fields": [field]}},
    ):
        assert post(payload) == INVALID_REQUEST
    assert _snapshot(app) == before
    assert post(register)[0] == 200


def test_admin_listing_projects_legacy_policies(app: App) -> None:
    _source(app, KEY)
    legacy = "legacy-series"
    with closing(open_host_private(app.host)) as db, store.write_transaction(db):
        db.execute(
            """INSERT INTO connector_versions
               SELECT ?, version, display_name, operator_name, operator_contact, source_class,
                      approved_endpoints_json, credential_binding_name, schema_sha256,
                      json_set(audience_json, '$.legacy_secret', 'audience-secret'),
                      supported_dimensions_json, max_age_seconds, cutoff_policy,
                      json_set(rights_json, '$.legacy_secret', 'policy-secret'),
                      created_by, created_at
               FROM connector_versions WHERE connector_id = ? AND version = 1""",
            (legacy, KEY),
        )
        db.execute(
            """INSERT INTO connector_state (connector_id, active_version, status, updated_at)
               VALUES (?, 1, 'registered', ?)""",
            (legacy, NOW.isoformat()),
        )
    status, payload = _call(app, "GET", CONNECTORS, app.admin_token)
    assert status == 200
    row = next(row for row in payload["connectors"] if row["connector_id"] == legacy)
    assert json.loads(row["rights_json"]) == RIGHTS
    assert json.loads(row["audience_json"]) == DEFINITION["audience"]
    assert "legacy_secret" not in json.dumps(payload)


@pytest.mark.parametrize("change", ["demote", "disable", "revoke"])
def test_admin_mutation_rechecks_session_and_role_after_body_read(
    app: App, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    _source(app, KEY)
    read_body = _SignalReplies.sized_body

    def read_then_change(handler: _SignalReplies, limit: int) -> bytes:
        body = read_body(handler, limit)
        with closing(store.open_db(app.accounts, create=False)) as db:
            if change == "demote":
                store.set_profile_type(db, app.admin.id, "analyst")
            elif change == "disable":
                store.disable_account(db, app.admin.id)
            else:
                sessions.end_session(db, app.admin_token)
        return body

    before = _snapshot(app)[:2]
    request = _reviewed_repair(app)
    monkeypatch.setattr(_SignalReplies, "sized_body", read_then_change)
    reply = _call(app, "POST", REPAIR, app.admin_token, request)
    forbidden, signed_out = (403, {"error": "forbidden"}), (401, {"error": "sign in first"})
    expected = forbidden if change == "demote" else signed_out
    assert reply == expected
    assert _snapshot(app)[:2] == before


def test_disabled_session_is_rejected_by_the_http_gate(app: App) -> None:
    _source(app, KEY)
    get = partial(_call, app, "GET", token=app.analyst_token)
    assert get(_observation(KEY))[0] == 200
    with closing(store.open_db(app.accounts)) as db:
        store.disable_account(db, app.analyst.id)
    for path in (PICKER, _observation(KEY)):
        assert get(path) == (401, {"error": "sign in first"})


def test_reader_session_cannot_list_or_fetch_observations(app: App) -> None:
    _source(app, KEY)
    now = datetime.now(UTC)
    with closing(store.open_db(app.accounts)) as db:
        reader = make_account(db, "Reader", "reader@example.test", "reader", now=now)
        token = sessions.mint_session(db, reader.id, now=now)
    status, me = _call(app, "GET", "/auth/me", token)
    assert status == 200 and me["account"]["profile_type"] == "reader"
    for path in (PICKER, _observation(KEY)):
        assert _call(app, "GET", path, app.analyst_token)[0] == 200
        assert _call(app, "GET", path, token) == UNAVAILABLE


def test_current_field_display_restriction_withholds_v1(app: App) -> None:
    _source(app, KEY)
    get = partial(_call, app, "GET", _observation(KEY), app.analyst_token)
    status, payload = get()
    assert status == 200 and payload["observation"]["descriptorVersion"] == 1
    _stage_version(app, 2, 3, display=False)
    with closing(open_host_private(app.host)) as host:
        _change(host, app.admin, connectors.approve_connector, 5, connector_id=KEY)
    assert _revision(app)[2] == 2
    assert get() == UNAVAILABLE


def test_analyst_picker_returns_effective_field_rights(app: App) -> None:
    _source(app, KEY, fields=[FIELD_SPEC | {"rights_override": {"quote": False, "export": False}}])
    status, payload = _call(app, "GET", PICKER, app.analyst_token)
    assert status == 200
    [source] = payload["connectors"]
    assert source["rights"] == RIGHTS
    assert source["fields"] == [
        {
            "fieldId": SAMPLE.field_id,
            "label": "Spread",
            "unit": SAMPLE.unit,
            "limitations": "Reported",
            "rights": RIGHTS | {"quote": False, "export": False},
        }
    ]


def test_connector_routes_use_scheduler_host_directory(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    _source(app, KEY)
    handler = cast(type[_SignalReplies], app.server.RequestHandlerClass)
    routes = handler._routes
    assert routes is not None and app.server.scheduler.settings.host_private_dir == app.host
    monkeypatch.setattr(handler, "_routes", routes._replace(host_private_dir=None))
    with closing(open_host_private(app.host)) as db, store.write_transaction(db):
        grant = UserFeatureGrantDto(
            app.analyst.id, "iq_research_notes", True, app.admin.id, NOW.isoformat()
        )
        entitlements.grant_feature(db, grant)

    status, payload = _call(app, "GET", "/auth/me", app.analyst_token)
    assert status == 200 and payload["account"]["capabilities"] == {"iq_access": True}
    assert _call(app, "GET", _observation(KEY), app.analyst_token)[0] == 200
    request = _reviewed_repair(app)
    assert _call(app, "POST", REPAIR, app.admin_token, request)[0] == 200


def test_admin_reply_requires_explicit_boundary(app: App) -> None:
    reply = routes_data_sources.admin_reply(
        urlsplit(CONNECTORS), Principal(app.admin, "account"), (app.host, app.iq), None
    )
    assert (reply.status, reply.body) == SERVICE_UNAVAILABLE


def test_analyst_request_fails_closed(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    handler = object.__new__(cast(type[_SignalReplies], app.server.RequestHandlerClass))
    routes = handler._routes
    assert routes is not None and not routes.preview and routes.host_private_dir == app.host
    handler.server = app.server
    handler.command = "GET"
    scheduler = app.server.scheduler
    monkeypatch.setattr(scheduler, "settings", replace(scheduler.settings, host_private_dir=None))
    for actor, config, status in (
        (replace(app.analyst, disabled=True), routes, 404),
        (app.analyst, routes._replace(host_private_dir=None), 503),
        (app.analyst, routes._replace(preview=True), 503),
    ):
        handler.account = actor
        handler._routes = config
        for path in (PICKER, _observation(KEY)):
            with pytest.raises(Reply) as denied:
                routes_notes._iq_request(handler, urlsplit(path), config)
            assert (denied.value.status, denied.value.body) == (status, {"error": "unavailable"})


def test_repair_requires_an_action_revision_operation_and_reason(app: App) -> None:
    _source(app, KEY)
    apply = partial(_call, app, "POST", REPAIR, app.admin_token)
    before = _snapshot(app)
    request = _reviewed_repair(app)
    for field in request:
        payload = {key: value for key, value in request.items() if key != field}
        assert apply(payload)[0] == 400
    assert apply(request | {"expectedRev": True}) == (400, {"error": "invalid_request"})
    assert apply(request | {"reason": " "}) == (400, {"error": "reason_required"})
    assert _snapshot(app) == before


@pytest.mark.parametrize("action", ["apply_repair", "approve"])
def test_reviewed_repairs_require_a_valid_impact_digest(app: App, action: str) -> None:
    _source(app, KEY)
    request = _reviewed_repair(app) | {"action": action}
    del request["expectedImpactDigest"]
    apply = partial(_call, app, "POST", REPAIR, app.admin_token)
    before = _snapshot(app)
    assert apply(request) == INVALID_REQUEST
    for digest in (None, True, "a" * 63, "a" * 65, "g" * 64):
        assert apply(request | {"expectedImpactDigest": digest}) == INVALID_REQUEST
    assert _snapshot(app) == before
