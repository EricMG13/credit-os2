"""Frozen 60C sharing and desk governance examples at the localhost HTTP boundary."""

import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from sqlite3 import Connection
from typing import Any
from urllib.parse import SplitResult

import pytest
from account_fixtures import make_account
from test_iq_60a_catalogue import GRANT, STAMP
from test_iq_60a_routes import (
    APPS,
    DATA_VERSION,
    ITEM,
    SESSION_TIMES,
    UNAVAILABLE,
    Live,
    _create,
    _operation,
    app,
    host,
    live,
)
from test_iq_60b_preview import _approve
from test_p4_01e_wiring import _request

import react_frontend
from deploy_workflow.accounts import sessions, store
from deploy_workflow.iq import claims_policy
from react_frontend import _AppRoutes, _SignalReplies

__all__ = ["app", "host", "live"]

APP_ID = "rv_app_1"
SHARES = ITEM + "/shares"
CLONE = ITEM + "/clone"
UNKNOWN = APPS + "/unknown"
ROSTER = "/admin/api/desk-roster"
DEFAULTS = "/admin/api/desk-defaults"
DESK = "DESK-1"
HELD = {"error": "sharing_held_pending_d04a"}
INVALID = {"error": "invalid_request"}
DEFAULT = {
    "desk_id": DESK,
    "app_id": APP_ID,
    "approved_version": 1,
    "status": "active",
    "reason": "Desk template",
}


@pytest.fixture
def admin(live: Live) -> str:
    now = datetime.now(UTC)
    with closing(store.open_db(live.accounts)) as db:
        actor = make_account(db, "Admin", "admin@example.test", "admin", now=now)
        return sessions.mint_session(db, actor.id, now=now)


def test_ex_60c_01_share_hold_and_access_precede_body(
    live: Live, app: dict[str, Any], host: Connection
) -> None:
    assert claims_policy.SHIPPED_V2.approved is False
    assert live.call("POST", APPS, _create(app))[0] == 201
    create = {"recipientId": live.other_id, "deskId": DESK, "expectedRosterRev": 2}
    confirm = {"shareId": "shr-" + "0" * 24, "targetVersion": 1, "expectedRosterRev": 2}
    for payload in (create, confirm, create | {"sharingEnabled": True}, b"{"):
        assert live.call("POST", SHARES, payload) == (409, HELD)
        denied = live.request("POST", SHARES, payload, token=live.other)
        missing = live.request("POST", UNKNOWN + "/shares", payload, token=live.other)
        assert denied[::2] == (404, UNAVAILABLE)
        assert denied[1].get("Set-Cookie") is None
        assert denied[1] | {"Date": ""} == missing[1] | {"Date": ""}
        assert denied[::2] == missing[::2]
    assert live.call("GET", SHARES) == (200, {"shares": []})
    assert host.execute("SELECT count(*) FROM app_shares").fetchone() == (0,)


def _add_member(live: Live, admin: str, account: int, rev: int) -> None:
    payload = {
        "desk_id": DESK,
        "account_id": account,
        "action": "add",
        "expected_roster_rev": rev,
        "reason": "Desk member",
    }
    status, _, body = live.request("POST", ROSTER, payload, token=admin)
    assert (status, json.loads(body)["rosterRev"]) == (200, rev + 1)


def test_ex_60c_07_admin_hold_and_withdrawal(
    live: Live, admin: str, app: dict[str, Any], host: Connection
) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    send = partial(live.request, token=admin)
    assert live.request("POST", DEFAULTS, DEFAULT, token=live.other)[0] == 403
    assert live.request("GET", ROSTER, token=live.other)[0] == 403
    assert send("GET", ROSTER)[::2] == (200, b'{"rosterRev": 0, "members": [], "audit": []}')
    assert send("POST", DEFAULTS, DEFAULT | {"sharing_enabled": True})[::2] == (
        409,
        json.dumps(HELD).encode(),
    )
    assert send("POST", DEFAULTS, DEFAULT)[::2] == (409, json.dumps(HELD).encode())
    assert host.execute("SELECT count(*) FROM app_desk_defaults").fetchone() == (0,)
    assert send("GET", DEFAULTS)[::2] == (200, b'{"rosterRev": 0, "defaults": []}')
    _add_member(live, admin, live.owner_id, 0)
    withdrawn = DEFAULT | {"status": "withdrawn"}
    assert send("POST", DEFAULTS, withdrawn | {"extra": True})[::2] == (
        400,
        json.dumps(INVALID).encode(),
    )
    status, _, raw = send("POST", DEFAULTS, withdrawn)
    assert (status, json.loads(raw)) == (
        200,
        {
            "deskId": DESK,
            "appId": APP_ID,
            "approvedVersion": 1,
            "status": "withdrawn",
            "rosterRev": 1,
        },
    )
    assert host.execute("SELECT status FROM app_desk_defaults").fetchall() == [("withdrawn",)]


@pytest.mark.parametrize("path", [SHARES, DEFAULTS])
def test_sharing_hold_does_not_renew_aged_session(
    live: Live, admin: str, app: dict[str, Any], path: str
) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    token = live.owner if path == SHARES else admin
    share = {"recipientId": live.other_id, "deskId": DESK, "expectedRosterRev": 0}
    with closing(store.open_db(live.accounts)) as db:
        now = datetime.now(UTC)
        actor = sessions.session_account(db, token, now=now)
        assert actor is not None
        aged = sessions.mint_session(db, actor.id, now=now - 2 * sessions.REFRESH_AFTER)
        assert sessions.refresh_due(db, aged, now=now)
        before = db.execute(SESSION_TIMES).fetchall()
        version = db.execute(DATA_VERSION).fetchone()
        post = partial(live.request, "POST", path, token=aged)
        status, headers, raw = post(share if path == SHARES else DEFAULT)
        assert (status, json.loads(raw)) == (409, HELD)
        assert db.execute(SESSION_TIMES).fetchall() == before
        assert db.execute(DATA_VERSION).fetchone() == version
        assert "Set-Cookie" not in headers
        if path == DEFAULTS:
            status, headers, _ = post(DEFAULT | {"status": "withdrawn"})
            assert status == 200 and "Set-Cookie" in headers
            assert not sessions.refresh_due(db, aged, now=datetime.now(UTC))


def test_preview_blocks_both_admin_mutations(
    live: Live, admin: str, host: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatch = react_frontend._admin_api_request

    def preview(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
        dispatch(handler, url, routes._replace(preview=True))

    monkeypatch.setattr(react_frontend, "_admin_api_request", preview)
    for path in (ROSTER, DEFAULTS):
        assert live.request("POST", path, b"{", token=admin)[::2] == (
            403,
            b'{"error": "forbidden"}',
        )
        assert live.request("GET", path, token=admin)[0] == 200
    assert host.execute("SELECT count(*) FROM desk_roster").fetchone() == (0,)
    assert host.execute("SELECT count(*) FROM app_desk_defaults").fetchone() == (0,)


def test_offline_desk_default_is_listed_and_can_be_withdrawn_after_hold(
    live: Live, admin: str, app: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert live.call("POST", APPS, _create(app))[0] == 201
    _add_member(live, admin, live.other_id, 0)
    as_admin = partial(live.request, token=admin)
    as_other = partial(live.request, token=live.other)
    approved = replace(claims_policy.SHIPPED_V2, approved=True)
    with monkeypatch.context() as patch:
        patch.setattr(claims_policy, "SHIPPED_V2", approved)
        assert as_admin("POST", DEFAULTS, DEFAULT)[0] == 200
    status, _, raw = as_other("GET", APPS)
    (listed,) = json.loads(raw)["apps"]
    assert (status, listed["accessRole"], listed["approvedVersion"]) == (200, "desk_default", 1)
    status, _, raw = as_other("GET", ITEM)
    assert (status, json.loads(raw)["grantedVersion"]) == (200, 1)
    assert as_admin("POST", DEFAULTS, DEFAULT | {"status": "withdrawn"})[0] == 200
    assert as_other("GET", ITEM)[::2] == (404, UNAVAILABLE)


def _check_recipient(
    live: Live, path: str, version: int, restricted: tuple[str, ...]
) -> dict[str, Any]:
    status, _, raw = live.request("GET", path, token=live.other)
    opened = json.loads(raw)
    assert (status, opened["accessRole"], opened["grantedVersion"]) == (200, "shared", version)
    assert opened["definition"]["blocks"][2]["capabilityPin"] == {"unavailable": True}
    assert all(term.lower().encode() not in raw.lower() for term in restricted)
    return opened


def _grant_private_app(live: Live, admin: str, app: dict[str, Any], host: Connection) -> str:
    source, issuer, label = "conn_dogwood", "dogwood_tiles", "Secured spread signal"
    audience = {"scope": "private_issuer", "account_ids": [], "issuer_ids": [issuer]}
    with host:
        _approve(host, source, audience=audience, label=label)
        host.execute(GRANT, (issuer, live.owner_id, STAMP))
    app["blocks"][2]["capabilityPin"]["connectorId"] = source
    assert live.call("POST", APPS, _create(app))[0] == 201
    _add_member(live, admin, live.owner_id, 0)
    _add_member(live, admin, live.other_id, 1)
    grant = {
        "recipientId": live.other_id,
        "deskId": DESK,
        "expectedRosterRev": 2,
        "grantedVersion": 1,
    }
    assert live.call("POST", SHARES, grant | {"sharingEnabled": True}) == (422, INVALID)
    status, share = live.call("POST", SHARES, grant)
    assert (status, share["grantedVersion"], share["recipientId"]) == (201, 1, live.other_id)
    assert live.call("GET", SHARES) == (200, {"shares": [share | {"revokedReason": None}]})
    status, _, raw = live.request("GET", APPS, token=live.other)
    (listed,) = json.loads(raw)["apps"]
    assert (status, listed["appId"], listed["accessRole"], listed["grantedVersion"]) == (
        200,
        APP_ID,
        "shared",
        1,
    )
    restricted = (source, issuer, label)
    assert all(term.lower().encode() not in raw.lower() for term in restricted)
    _check_recipient(live, ITEM, 1, restricted)
    return share["shareId"]


def test_offline_share_version_clone_and_revoke(
    live: Live, admin: str, app: dict[str, Any], host: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    approved = replace(claims_policy.SHIPPED_V2, approved=True)
    monkeypatch.setattr(claims_policy, "SHIPPED_V2", approved)
    share = _grant_private_app(live, admin, app, host)
    as_other = partial(live.request, token=live.other)
    version = app | {"title": "Relative value update"}
    versions = ITEM + "/versions"
    assert live.call("POST", versions, _operation(1, "v2", definition=version))[0] == 201
    assert as_other("GET", versions)[::2] == (404, UNAVAILABLE)
    assert as_other("GET", SHARES)[::2] == (404, UNAVAILABLE)
    restricted = ("conn_dogwood", "dogwood_tiles", "Secured spread signal")
    opened = _check_recipient(live, ITEM, 1, restricted)
    assert opened["definition"]["title"] == app["title"]
    preview = {
        "appId": APP_ID,
        "bindings": {"issuers": ["issuer_a"], "period": None, "cutoffDate": None},
    }
    assert as_other("POST", APPS + "/preview", preview)[0] == 200
    confirmed = {"shareId": share, "targetVersion": 2, "expectedRosterRev": 2}
    status, result = live.call("POST", SHARES, confirmed)
    assert (status, result["grantedVersion"]) == (200, 2)
    assert _check_recipient(live, ITEM, 2, restricted)["definition"]["title"] == version["title"]
    clone = {"newAppId": "private_copy", "operationId": "clone-1"}
    status, _, raw = as_other("POST", CLONE, clone)
    copied = json.loads(raw)
    assert (status, copied["appId"], copied["status"]) == (201, "private_copy", "private")
    assert as_other("POST", CLONE, clone)[0] == 200
    revoke = f"{SHARES}/{share}/revoke"
    assert as_other("POST", revoke, b"{")[::2] == (404, UNAVAILABLE)
    assert live.request("POST", f"{SHARES}/%2F/revoke", b"{")[::2] == (404, UNAVAILABLE)
    assert live.call("POST", revoke, {"extra": True}) == (422, INVALID)
    status, result = live.call("POST", revoke, b"")
    assert (status, result["status"]) == (200, "revoked")
    for method, path, suffix in (("GET", ITEM, ""), ("POST", CLONE, "/clone")):
        denied = as_other(method, path, b"{")
        missing = as_other(method, UNKNOWN + suffix, b"{")
        assert denied[::2] == missing[::2] == (404, UNAVAILABLE)
        assert denied[1] | {"Date": ""} == missing[1] | {"Date": ""}
    assert as_other("GET", APPS + "/private_copy")[0] == 200


@pytest.mark.parametrize("role", ["shared", "desk_default"])
def test_disabling_owner_revokes_recipient_access(
    live: Live, admin: str, app: dict[str, Any], host: Connection, role: str
) -> None:
    approved = replace(claims_policy.SHIPPED_V2, approved=True)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(claims_policy, "SHIPPED_V2", approved)
        share = _grant_private_app(live, admin, app, host)
        if role == "desk_default":
            assert live.request("POST", DEFAULTS, DEFAULT, token=admin)[0] == 200
            assert live.call("POST", f"{SHARES}/{share}/revoke", b"")[0] == 200
    recipient = partial(live.request, token=live.other)
    preview = {
        "appId": APP_ID,
        "bindings": {"issuers": ["issuer_a"], "period": None, "cutoffDate": None},
    }
    clone = {"newAppId": "copy_after_revocation", "operationId": "clone-disabled"}
    assert json.loads(recipient("GET", APPS)[2])["apps"][0]["accessRole"] == role
    assert recipient("GET", ITEM)[0] == 200
    assert recipient("POST", APPS + "/preview", preview)[0] == 200
    with closing(store.open_db(live.accounts)) as accounts:
        store.disable_account(accounts, live.owner_id)
    assert json.loads(recipient("GET", APPS)[2]) == {"apps": []}
    assert recipient("GET", ITEM)[::2] == (404, UNAVAILABLE)
    assert recipient("POST", APPS + "/preview", preview)[::2] == (404, UNAVAILABLE)
    assert recipient("POST", CLONE, clone)[::2] == (404, UNAVAILABLE)


@pytest.mark.parametrize(
    ("path", "allow"),
    [
        (SHARES, "GET, POST"),
        (SHARES + "/shr-000000000000000000000000/revoke", "POST"),
        (CLONE, "POST"),
        (ROSTER, "GET, POST"),
        (DEFAULTS, "GET, POST"),
    ],
)
def test_new_route_methods(live: Live, admin: str, path: str, allow: str) -> None:
    status, headers, _ = _request(live.server, "DELETE", path, admin)
    assert (status, headers["Allow"]) == (405, allow)
