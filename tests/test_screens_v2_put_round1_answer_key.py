"""Round-1 answer key for the v2 PUT /connected/screens/<id> route. Coordinator-owned: the
implementer does not edit it. Expected values come from the brief
(.superpowers/sdd/478-lows/brief-round1.md), not from the production logic."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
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


def _message(headers: list[tuple[str, str]] | Mapping[str, str] | None) -> HTTPMessage:
    message = HTTPMessage()
    pairs = headers.items() if isinstance(headers, Mapping) else (headers or [])
    for name, value in pairs:
        message[name] = value  # HTTPMessage keeps repeated names; get_all returns them all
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
    headers: list[tuple[str, str]] | Mapping[str, str] | None = None,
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
    headers: list[tuple[str, str]] | Mapping[str, str] | None = None,
) -> http_base.Reply:
    return _call(store, account, "PUT", f"{http_screens.PREFIX}/{screen_id}{query}", body, headers)


def _refusal(call: Any) -> http_base.Reply:
    with pytest.raises(http_base.Reply) as caught:
        call()
    return caught.value


def _body(made: dict[str, Any], **changes: Any) -> dict[str, Any]:
    return (
        {k: v for k, v in made.items() if k not in ("id", "revision")} | {"revision": 1} | changes
    )


def _levels(*fields: Any) -> dict[str, Any]:
    return {
        "membership": False,
        "levels": [{"field": f, "op": "above", "level": "1"} for f in fields],
        "news": False,
    }


# R1
def test_a_level_on_a_market_measure_is_400_with_the_v1_sentence(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    body = _body(made, notify=_levels("rv.mid_3y_dm"))
    refused = _refusal(lambda: _put(store, OWNER, made["id"], body))
    assert refused.status == 400
    assert refused.body == {
        "error": "invalid_screen",
        "message": "a level takes a numeric Coverage data field id",
    }
    assert store.get(1, made["id"], schema=2)["revision"] == 1


def test_a_level_on_a_numeric_coverage_field_is_200(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    legacy = min(http_screens.level_fields())
    body = _body(made, notify=_levels(screens_v2._field(legacy)))
    assert _put(store, OWNER, made["id"], body).status == 200


@pytest.mark.parametrize("notify", ["x", {"levels": [5]}, {"levels": "x"}, [1]])
def test_a_malformed_notify_is_400_never_a_stray_exception(
    tmp_path: Path, lists: watchlists.WatchlistStore, notify: Any
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], _body(made, notify=notify)))
    assert refused.status == 400
    assert store.get(1, made["id"], schema=2)["revision"] == 1


# R2
def test_a_stale_revision_is_the_envelope_with_current_revision(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], _body(made, revision=7)))
    assert refused.status == 409
    assert refused.body["error"] == "revision_conflict"
    assert isinstance(refused.body["message"], str)
    assert refused.body["message"]
    assert refused.body["currentRevision"] == store.get(1, made["id"], schema=2)["revision"]
    assert refused.body["currentRevision"] == 1


def test_other_v2_refusals_use_the_envelope(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    world = _World()
    store = _store(tmp_path, lists, world)
    shared = _fund(store, lists, shared=True)
    forbidden = _refusal(lambda: _put(store, OTHER, shared["id"], _body(shared)))
    assert forbidden.status == 403
    assert forbidden.body["error"] == "forbidden"
    absent = _refusal(lambda: _put(store, OWNER, "0" * 32, _body(shared)))
    assert absent.status == 404
    assert absent.body["error"] == "not_found"
    bad = _refusal(lambda: _put(store, OWNER, shared["id"], ["not", "an", "object"]))
    assert bad.status == 400
    assert bad.body["error"] == "invalid_screen"
    assert isinstance(bad.body["message"], str)
    private = _fund(store, lists)
    world.error = sqlite3.OperationalError("locked")
    down = _refusal(lambda: _put(store, OWNER, private["id"], _body(private, shared=True)))
    assert down.status == 503
    assert down.body["error"] == "access_unavailable"


def test_a_v1_put_on_a_v2_only_screen_keeps_its_old_body(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], LEGACY, query=""))
    assert refused.status == 409
    assert refused.body["error"] == "v2_screen_requires_schema_2"


# R3
@pytest.mark.parametrize(
    ("query", "headers"),
    [
        ("", [("X-Coverage-Schema", "2"), ("X-Coverage-Schema", "1")]),
        ("", [("X-Coverage-Schema", "2"), ("X-Coverage-Schema", "2")]),
        ("?schema=2", [("X-Coverage-Schema", "2"), ("X-Coverage-Schema", "3")]),
    ],
    ids=["two-then-one", "two-twice", "query-plus-conflicting"],
)
def test_duplicate_schema_headers_are_400(
    tmp_path: Path,
    lists: watchlists.WatchlistStore,
    query: str,
    headers: list[tuple[str, str]],
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(
        lambda: _put(
            store, OWNER, made["id"], _body(made, name="Dup"), query=query, headers=headers
        )
    )
    assert refused.status == 400
    assert store.get(1, made["id"], schema=2)["revision"] == 1


def test_a_single_schema_header_is_200(tmp_path: Path, lists: watchlists.WatchlistStore) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    done = _put(
        store, OWNER, made["id"], _body(made, name="One"), query="",
        headers=[("X-Coverage-Schema", "2")],
    )  # fmt: skip
    assert done.status == 200
    assert store.get(1, made["id"], schema=2)["revision"] == 2
