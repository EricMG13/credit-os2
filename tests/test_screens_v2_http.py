"""Exercise the screens HTTP routes with real stores and in-memory request bodies."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from http.client import HTTPMessage
from io import BytesIO
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest
from account_fixtures import account as value_account

from deploy_workflow import http_base
from deploy_workflow.accounts import screens as screen_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.signal.store import StoreError
from react_frontend import screens
from react_frontend.coverage_engine.authz import CoverageAuthorizer, ScreenAccessPolicy

NOW = datetime(2026, 12, 5, tzinfo=UTC)
OWNER = value_account(
    1, "Owner", "o@example.org", "analyst", tenant_id="tenant", object_id="owner", created_at=NOW
)
READER = value_account(
    2, "Reader", "r@example.org", "analyst", tenant_id="tenant", object_id="reader", created_at=NOW
)
ADMIN = value_account(
    3, "Admin", "admin@example.org", "admin", tenant_id="tenant", object_id="admin", created_at=NOW
)
V2: dict[str, Any] = {
    "schemaVersion": 2,
    "name": "Screen",
    "lens": "screener",
    "subView": "issuers",
    "scope": {"kind": "all"},
    "recommendationReference": {"kind": "none"},
    "period": {"mode": "latest"},
    "columns": [],
    "sort": [{"field": "issuer.key", "dir": "asc"}],
    "filter": {"op": "and", "children": []},
    "instrumentMatchMode": "same_tranche",
}
V1 = {"name": "Screen", "view": "grid", "columns": []}
WATCHLIST = {"name": "Issuers", "kind": "issuers", "items": ["id:acme"]}
Send = Callable[..., tuple[int, dict[str, Any]]]


@pytest.fixture
def watchlists(tmp_path: Path) -> WatchlistStore:
    return WatchlistStore(tmp_path)


@pytest.fixture
def send(tmp_path: Path, watchlists: WatchlistStore) -> Send:
    accounts = {account.id: account for account in (OWNER, READER, ADMIN)}
    store = screen_store.Store(
        tmp_path,
        ScreenAccessPolicy(CoverageAuthorizer(watchlists), accounts.get),
    )

    def request(
        account: Account,
        method: str,
        target: str = "",
        body: object = None,
        *,
        headers: tuple[str, ...] = (),
    ) -> tuple[int, dict[str, Any]]:
        raw = json.dumps(body).encode()
        handler = http_base.Handler.__new__(http_base.Handler)
        handler.command, handler.rfile, handler.headers = method, BytesIO(raw), HTTPMessage()
        handler.headers["Content-Length"] = str(len(raw))
        for value in headers:
            handler.headers["X-Coverage-Schema"] = value
        url = urlsplit("/connected/screens" + target)
        try:
            response = screens.reply(handler, url, store, account)
        except http_base.Reply as error:
            response = error
        assert response is not None
        return response.status, response.body

    return request


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE"])
@pytest.mark.parametrize("suffix", ["", "?schema=2"])
def test_privatized_watchlist_hides_shared_screen(
    send: Send, watchlists: WatchlistStore, method: str, suffix: str
) -> None:
    wl = watchlists.create(OWNER, WATCHLIST | {"shared": True}, now=NOW)
    body = V2 | {"scope": {"kind": "watchlist", "watchlistId": wl["id"]}, "shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    path = f"/{made['id']}"
    assert send(READER, "GET") == (200, {"screens": [], "omittedV2Only": 1})
    watchlists.update(OWNER, wl["id"], WATCHLIST, expected_revision=wl["revision"], now=NOW)
    denied = (404, {"error": "no such screen"})
    if suffix and method == "PUT":
        denied = (404, {"error": "not_found", "message": "no such screen"})
    assert send(READER, method, path + suffix, made if suffix else V1) == denied
    if method == "PUT" and suffix:
        assert send(ADMIN, method, path + suffix, made) == denied
    assert send(READER, "GET", suffix) == (200, {"screens": []})


def _with_level(field: str) -> dict[str, Any]:
    return V2 | {"notify": {"levels": [{"field": field, "op": "above", "level": "3"}]}}


def test_v1_compatible_v2_level_can_be_read_and_updated_as_v1(send: Send) -> None:
    body = _with_level("cp1.ratio.net_lev") | {"shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    path = f"/{made['id']}"

    status, listed = send(READER, "GET")
    assert status == 200 and [screen["id"] for screen in listed["screens"]] == [made["id"]]
    assert "omittedV2Only" not in listed

    status, owner_view = send(OWNER, "GET", path)
    assert status == 200
    assert owner_view["notify"]["levels"] == [
        {"field": "cp-1/coverage-data/net-leverage", "op": "above", "level": "3"}
    ]
    status, reader_view = send(READER, "GET", path)
    assert status == 200 and reader_view["id"] == made["id"] and "notify" not in reader_view

    edit = V1 | {"name": "Renamed", "shared": True, "notify": owner_view["notify"]}
    assert send(OWNER, "PUT", path, edit)[0] == 200
    status, saved = send(OWNER, "GET", path + "?schema=2")
    assert status == 200 and saved["name"] == "Renamed"
    assert saved["notify"]["levels"] == body["notify"]["levels"]


@pytest.mark.parametrize("field", ["cp2.factor.Leverage", "rating.rank"])
def test_v2_only_levels_cannot_be_read_or_overwritten_as_v1(send: Send, field: str) -> None:
    status, made = send(OWNER, "POST", "?schema=2", _with_level(field) | {"shared": True})
    assert status == 200
    path = f"/{made['id']}"
    assert send(OWNER, "GET") == (200, {"screens": [], "omittedV2Only": 1})
    expected = (409, {"error": "v2_screen_requires_schema_2"})
    assert send(OWNER, "GET", path) == expected
    assert send(OWNER, "PUT", path, V1) == expected

    status, listed = send(READER, "GET")
    assert status == 200 and [screen["id"] for screen in listed["screens"]] == [made["id"]]
    assert "omittedV2Only" not in listed
    status, visible = send(READER, "GET", path)
    assert status == 200 and visible["id"] == made["id"] and "notify" not in visible
    assert send(READER, "PUT", path, V1) == (
        403,
        {"error": "only the owner may change a shared screen"},
    )
    assert send(READER, "DELETE", path) == (
        403,
        {"error": "only the owner may delete a screen"},
    )


@pytest.mark.parametrize("field", ["rv.mid_ytm", "rv.mid_3y_dm", "rv.oas"])
def test_v2_rejects_market_measures_as_alert_levels(send: Send, field: str) -> None:
    expected = (
        400,
        {
            "error": "invalid_screen",
            "message": "a level takes a numeric Coverage data field id",
        },
    )
    assert send(OWNER, "POST", "?schema=2", _with_level(field)) == expected


@pytest.mark.parametrize("field", ["bogus.field", "cp-1/coverage-data/notes"])
def test_v2_rejects_non_numeric_level_fields(send: Send, field: str) -> None:
    expected = {
        "error": "invalid_screen",
        "message": "a level takes a numeric Coverage data field id",
    }
    assert send(OWNER, "POST", "?schema=2", _with_level(field)) == (400, expected)


@pytest.mark.parametrize(
    "query,headers", [("?schema=1", ()), ("", ("1",)), ("?schema=2", ("1",)), ("", ("2", "2"))]
)
def test_invalid_schema_negotiation(send: Send, query: str, headers: tuple[str, ...]) -> None:
    assert send(OWNER, "GET", query, headers=headers) == (
        400,
        {"error": "Invalid request."},
    )


def test_v2_put_rejects_non_object_before_revision_check(send: Send) -> None:
    status, made = send(OWNER, "POST", "?schema=2", V2)
    assert status == 200
    assert send(OWNER, "PUT", f"/{made['id']}?schema=2", [])[0] == 400


def test_v2_put_maps_invalid_level_to_spec_error(send: Send) -> None:
    status, made = send(OWNER, "POST", "?schema=2", V2)
    assert status == 200
    bad = _with_level("rv.oas") | {"revision": made["revision"]}
    assert send(OWNER, "PUT", f"/{made['id']}?schema=2", bad) == (
        400,
        {"error": "invalid_screen", "message": "a level takes a numeric Coverage data field id"},
    )


def test_v2_put_keeps_compare_and_swap_revision_conflict(send: Send) -> None:
    status, made = send(OWNER, "POST", "?schema=2", V2)
    assert status == 200
    path = f"/{made['id']}?schema=2"
    first = V2 | {"name": "First update", "revision": made["revision"]}
    status, updated = send(OWNER, "PUT", path, first)
    assert status == 200 and updated["revision"] == made["revision"] + 1
    stale = V2 | {"name": "Stale update", "revision": made["revision"]}
    assert send(OWNER, "PUT", path, stale) == (
        409,
        {
            "error": "revision_conflict",
            "message": "screen revision changed",
            "currentRevision": updated["revision"],
        },
    )


def test_v2_create_maps_malformed_body_to_http_error(send: Send) -> None:
    malformed = V2 | {"scope": None}
    assert send(OWNER, "POST", "?schema=2", malformed) == (
        400,
        {"error": "invalid_screen", "message": "invalid kind"},
    )


def test_schema_2_collection_creates_and_lists_the_owners_screen(send: Send) -> None:
    body = V2 | {
        "shared": False,
        "deskDefault": False,
        "notify": {"membership": False, "levels": [], "news": False},
    }
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    expected = body | {"id": made["id"], "owner": OWNER.id, "revision": 1}
    assert made == expected
    assert send(OWNER, "GET", "?schema=2") == (200, {"screens": [expected]})
    assert send(READER, "GET", headers=("2",)) == (200, {"screens": []})


def test_v2_collection_propagates_access_unavailable(
    send: Send, monkeypatch: pytest.MonkeyPatch
) -> None:
    status, _ = send(OWNER, "POST", "?schema=2", V2 | {"shared": True})
    assert status == 200
    monkeypatch.setattr(
        screen_store.Store,
        "authorize_query",
        Mock(side_effect=screen_store.AccessUnavailable("offline")),
    )
    assert send(READER, "GET", "?schema=2") == (
        503,
        {
            "error": "access_unavailable",
            "message": "Screen access could not be checked; try again.",
        },
    )


def test_admin_v1_desk_default_change_preserves_private_owner_alerts(send: Send) -> None:
    body = _with_level("cp1.ratio.net_lev") | {"shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    status, admin_view = send(ADMIN, "GET", f"/{made['id']}")
    assert status == 200 and "notify" not in admin_view
    update = admin_view | {"deskDefault": True}
    status, changed = send(ADMIN, "PUT", f"/{made['id']}", update)
    assert status == 200 and changed["deskDefault"] is True
    status, owner_view = send(OWNER, "GET", f"/{made['id']}?schema=2")
    assert status == 200
    assert owner_view["notify"]["levels"] == body["notify"]["levels"]


def test_admin_v1_desk_change_preserves_legacy_owner_payload(send: Send) -> None:
    body = _with_level("cp1.ratio.net_lev") | {"shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    path = f"/{made['id']}"
    status, before = send(OWNER, "GET", path + "?schema=2")
    assert status == 200
    status, admin_view = send(ADMIN, "GET", path)
    assert status == 200 and "notify" not in admin_view

    status, changed = send(ADMIN, "PUT", path, admin_view | {"deskDefault": True})
    assert status == 200 and "notify" not in changed
    status, after = send(OWNER, "GET", path + "?schema=2")
    assert status == 200
    assert after == before | {"deskDefault": True, "revision": before["revision"] + 1}


def test_admin_v1_desk_change_refuses_v2_only_owner_payload_unchanged(send: Send) -> None:
    body = _with_level("cp2.factor.Leverage") | {"shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    path = f"/{made['id']}"
    status, before = send(OWNER, "GET", path + "?schema=2")
    assert status == 200
    status, admin_view = send(ADMIN, "GET", path)
    assert status == 200 and "notify" not in admin_view

    assert send(ADMIN, "PUT", path, admin_view | {"deskDefault": True}) == (
        409,
        {"error": "v2_screen_requires_schema_2"},
    )
    assert send(OWNER, "GET", path + "?schema=2") == (200, before)


def test_store_error_propagates(send: Send, monkeypatch: pytest.MonkeyPatch) -> None:
    unavailable = Mock(side_effect=StoreError("store unavailable"))
    monkeypatch.setattr(screen_store.Store, "listing_v2", unavailable)
    with pytest.raises(StoreError, match="store unavailable"):
        send(OWNER, "GET", "?schema=2")


def test_only_admin_may_change_desk_default_and_only_owner_may_send_notify(
    send: Send, watchlists: WatchlistStore
) -> None:
    body = V2 | {"shared": True}
    status, made = send(OWNER, "POST", "?schema=2", body)
    assert status == 200
    path = f"/{made['id']}?schema=2"
    edit = body | {"revision": made["revision"], "deskDefault": True}
    assert send(ADMIN, "PUT", path, edit | {"notify": {}})[0] == 403
    private = watchlists.create(ADMIN, WATCHLIST, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": private["id"]}
    assert send(ADMIN, "PUT", path, edit | {"scope": scope}) == (
        403,
        {"error": "forbidden", "message": "only the owner may change a shared screen"},
    )
    status, admin_updated = send(ADMIN, "PUT", path, edit)
    assert status == 200 and admin_updated["revision"] == made["revision"] + 1
    assert (
        send(
            OWNER,
            "PUT",
            path,
            edit | {"revision": admin_updated["revision"], "deskDefault": False},
        )[0]
        == 403
    )
