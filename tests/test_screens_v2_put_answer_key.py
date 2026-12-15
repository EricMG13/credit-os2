"""Answer key for the v2 PUT /connected/screens/<id> route. Coordinator-owned: the implementer
does not edit it. Expected values come from the brief
(.superpowers/sdd/478-lows/brief-item6.md), not from the production logic."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import partial
from http.client import HTTPMessage
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlsplit

import pytest
from account_fixtures import account as value_account

from deploy_workflow import http_base
from deploy_workflow.accounts import screens, screens_v2, watchlists
from deploy_workflow.accounts.store import Account
from react_frontend import screens as http_screens
from react_frontend.coverage_engine.authz import CoverageAuthorizer, ScreenAccessPolicy

NOW = datetime(2026, 12, 6, tzinfo=UTC)
LEGACY: dict[str, Any] = {"name": "Saved", "view": "grid", "columns": []}
OWNER = value_account(
    1,
    "Ann",
    "ann@example.com",
    "analyst",
    tenant_id="desk",
    object_id="one",
    given_name="Ann",
    created_at=NOW,
)
OTHER = value_account(
    2,
    "Bo",
    "bo@example.com",
    "analyst",
    tenant_id="desk",
    object_id="two",
    given_name="Bo",
    created_at=NOW,
)
ADMIN = value_account(
    9,
    "Ad",
    "ad@example.com",
    "admin",
    tenant_id="desk",
    object_id="nine",
    given_name="Ad",
    created_at=NOW,
)
DESK = {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}


def _v2(**changes: Any) -> dict[str, Any]:
    return screens_v2.migrate_v1_to_v2(screens.validate(LEGACY)) | changes


@pytest.fixture
def lists(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


class _World:
    def __init__(self) -> None:
        self.accounts: dict[int, Account] = {1: OWNER, 2: OTHER, 9: ADMIN}
        self.error: Exception | None = None

    def lookup(self, owner: int) -> Account | None:
        if self.error is not None:
            raise self.error
        return self.accounts.get(owner)


def _store(tmp_path: Path, lists: watchlists.WatchlistStore, world: _World) -> screens.Store:
    return screens.Store(
        tmp_path, ScreenAccessPolicy(CoverageAuthorizer(lists, None), world.lookup)
    )


def _fund(store: screens.Store, lists: watchlists.WatchlistStore, **changes: Any) -> dict[str, Any]:
    """A v2-only screen owned by account 1, on a watchlist scope."""
    desk = lists.create(OWNER, DESK, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    return store.create(1, admin=False, record=_v2(scope=scope, **changes), now=NOW, schema=2)


def _hidden_desk(store: screens.Store, lists: watchlists.WatchlistStore) -> dict[str, Any]:
    """A desk default whose watchlist was then unshared: hidden from the Admin (account 9)."""
    desk = lists.create(OWNER, DESK, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    made = store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    seen = store.get(9, made["id"], schema=2)
    store.update(
        9, admin=True, screen_id=made["id"], record=seen | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    lists.update(
        OWNER, desk["id"], DESK | {"shared": False},
        expected_revision=desk["revision"], now=NOW,
    )  # fmt: skip
    return made


def _message(headers: Mapping[str, str] | None) -> HTTPMessage:
    message = HTTPMessage()
    for name, value in (headers or {}).items():
        message[name] = value
    return message


class _Handler(SimpleNamespace):
    def json_body(self, _limit: int) -> Any:
        return self.body


def _call(  # noqa: PLR0913 - one request: store, caller, method, target, body, headers
    store: screens.Store,
    account: Account,
    command: str,
    target: str,
    body: Any = None,
    headers: Mapping[str, str] | None = None,
) -> http_base.Reply:
    handler = _Handler(command=command, body=body, headers=_message(headers))
    result = http_screens.reply(handler, urlsplit(target), store, account)
    assert result is not None
    return result


def _put(  # noqa: PLR0913 - _call's arguments, defaulting the v2 query
    store: screens.Store,
    account: Account,
    screen_id: str,
    body: Any,
    query: str = "?schema=2",
    headers: Mapping[str, str] | None = None,
) -> http_base.Reply:
    return _call(store, account, "PUT", f"{http_screens.PREFIX}/{screen_id}{query}", body, headers)


def _refusal(call: Any) -> http_base.Reply:
    with pytest.raises(http_base.Reply) as caught:
        call()
    return caught.value


# 1
def test_owner_v2_put_with_the_right_revision_updates_and_keeps_scope(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    assert made["revision"] == 1
    body = {k: v for k, v in made.items() if k not in ("id", "revision")}
    done = _put(store, OWNER, made["id"], body | {"name": "Renamed", "revision": 1})
    assert done.status == 200
    assert done.body["revision"] == 2
    after = store.get(1, made["id"], schema=2)
    assert after["name"] == "Renamed"
    assert after["scope"] == made["scope"]


# 2
def test_the_schema_header_selects_v2_too(tmp_path: Path, lists: watchlists.WatchlistStore) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    body = {k: v for k, v in made.items() if k not in ("id", "revision")}
    done = _put(
        store, OWNER, made["id"], body | {"name": "Header", "revision": 1}, query="",
        headers={"X-Coverage-Schema": "2"},
    )  # fmt: skip
    assert done.status == 200
    assert done.body["revision"] == 2  # an unchanged PUT is a no-op, so the body renames
    both = _put(
        store, OWNER, made["id"], body | {"name": "Both", "revision": 2},
        headers={"X-Coverage-Schema": "2"},
    )  # fmt: skip
    assert both.status == 200
    assert store.get(1, made["id"], schema=2)["name"] == "Both"


# 3
@pytest.mark.parametrize(
    "revision",
    [{"revision": 7}, {}, {"revision": True}, {"revision": "1"}],
    ids=["stale", "missing", "bool", "string"],
)
def test_a_stale_missing_or_bool_revision_is_409(
    tmp_path: Path, lists: watchlists.WatchlistStore, revision: dict[str, Any]
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    body = {k: v for k, v in made.items() if k not in ("id", "revision")}
    refused = _refusal(lambda: _put(store, OWNER, made["id"], body | revision))
    assert refused.status == 409
    assert store.get(1, made["id"], schema=2)["revision"] == 1


# 4
def test_a_v1_put_on_a_v2_only_screen_still_requires_schema_2(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], LEGACY, query=""))
    assert refused.status == 409
    assert "v2_screen_requires_schema_2" in str(refused.body)


# 5
@pytest.mark.parametrize(
    ("query", "headers"),
    [
        ("?schema=3", {}),
        ("?schema=2&x=1", {}),
        ("", {"X-Coverage-Schema": "1"}),
        ("?schema=2", {"X-Coverage-Schema": "1"}),
        ("?schema=2#f", {}),
    ],
)
def test_any_other_selector_is_400(
    tmp_path: Path,
    lists: watchlists.WatchlistStore,
    query: str,
    headers: dict[str, str],
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    body = {k: v for k, v in made.items() if k not in ("id", "revision")} | {"revision": 1}
    refused = _refusal(lambda: _put(store, OWNER, made["id"], body, query=query, headers=headers))
    assert refused.status == 400
    assert store.get(1, made["id"], schema=2)["revision"] == 1


# 6
@pytest.mark.parametrize("command", ["GET", "POST"])
def test_schema_query_allows_get_and_rejects_legacy_post(
    tmp_path: Path, lists: watchlists.WatchlistStore, command: str
) -> None:
    store = _store(tmp_path, lists, _World())
    # D-W3-04 (owner): schema-2 GET supersedes #490's 400.
    if command == "GET":
        reply = _call(store, OWNER, command, f"{http_screens.PREFIX}?schema=2", LEGACY)
        assert (reply.status, reply.body) == (200, {"screens": []})
        return
    refused = _refusal(
        lambda: _call(store, OWNER, command, f"{http_screens.PREFIX}?schema=2", LEGACY)
    )
    assert refused.status == 400


# 7
def test_admin_clears_a_hidden_desk_default_through_http(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _hidden_desk(store, lists)
    before = store.get(1, made["id"], schema=2)["revision"]
    done = _put(store, ADMIN, made["id"], {"deskDefault": False, "revision": before})
    assert done.status == 200
    assert done.body == {"id": made["id"], "deskDefault": False, "revision": before + 1}
    assert store.get(1, made["id"], schema=2)["deskDefault"] is False


# 8
def test_a_hidden_desk_default_with_an_extra_key_is_404(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _hidden_desk(store, lists)
    before = store.get(1, made["id"], schema=2)
    body = {"deskDefault": False, "name": "x", "revision": before["revision"]}
    refused = _refusal(partial(_put, store, ADMIN, made["id"], body))
    assert refused.status == 404
    after = store.get(1, made["id"], schema=2)
    assert after["deskDefault"] is True
    assert after["revision"] == before["revision"]


def test_a_non_admin_and_an_absent_id_get_the_same_404(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _hidden_desk(store, lists)
    clear = {"deskDefault": False, "revision": 2}
    non_admin = _refusal(lambda: _put(store, OTHER, made["id"], clear))
    absent = _refusal(lambda: _put(store, ADMIN, "0" * 32, clear))
    assert non_admin.status == absent.status == 404
    assert non_admin.body == absent.body


# 9
def test_a_non_owner_on_a_visible_shared_screen_is_403_and_on_a_private_one_404(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    shared = _fund(store, lists, shared=True)
    private = _fund(store, lists)
    for made, status in ((shared, 403), (private, 404)):
        body = {k: v for k, v in made.items() if k not in ("id", "revision")} | {"revision": 1}
        refused = _refusal(partial(_put, store, OTHER, made["id"], body))
        assert refused.status == status


# 10
def test_sharing_with_a_failing_owner_lookup_is_503(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    world = _World()
    store = _store(tmp_path, lists, world)
    made = _fund(store, lists)
    world.error = sqlite3.OperationalError("locked")
    body = {k: v for k, v in made.items() if k not in ("id", "revision")}
    refused = _refusal(
        lambda: _put(store, OWNER, made["id"], body | {"shared": True, "revision": 1})
    )
    assert refused.status == 503
