"""Round-2 answer key: currentRevision on the v2 PUT 409. Coordinator-owned; expected values
come from .superpowers/sdd/478-lows/brief-round2.md, not from the production logic."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import http_base
from deploy_workflow.accounts import watchlists
from tests import test_screens_v2_put_round1_answer_key as round1
from tests.test_screens_v2_put_round1_answer_key import (
    ADMIN,
    LEGACY,
    OTHER,
    OWNER,
    _body,
    _fund,
    _hidden_desk,
    _put,
    _refusal,
    _store,
    _World,
)

lists = round1.lists  # the round-1 fixture, reused by name


def _stored(store: Any, owner: int, screen_id: str) -> int:
    return int(store.get(owner, screen_id, schema=2)["revision"])


def test_stale_revision_gives_current_revision_and_retry_succeeds(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], _body(made, revision=7, name="B")))
    assert refused.status == 409
    assert refused.body["error"] == "revision_conflict"
    current = refused.body["currentRevision"]
    assert isinstance(current, int)
    assert current == _stored(store, 1, made["id"]) == 1
    done = _put(store, OWNER, made["id"], _body(made, revision=current, name="B"))
    assert done.status == 200
    assert _stored(store, 1, made["id"]) == 2


def test_missing_revision_gives_current_revision(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    body = {k: v for k, v in _body(made, name="B").items() if k != "revision"}
    refused = _refusal(lambda: _put(store, OWNER, made["id"], body))
    assert refused.status == 409
    assert refused.body["error"] == "revision_conflict"
    assert refused.body["currentRevision"] == 1
    assert isinstance(refused.body["currentRevision"], int)


@pytest.mark.parametrize("body", [{"deskDefault": False}, {"deskDefault": False, "revision": 99}])
def test_hidden_clear_without_right_revision_gives_current_revision(
    tmp_path: Path, lists: watchlists.WatchlistStore, body: dict[str, Any]
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _hidden_desk(store, lists)
    n = _stored(store, 1, made["id"])
    refused = _refusal(lambda: _put(store, ADMIN, made["id"], body))
    assert refused.status == 409
    assert refused.body["error"] == "revision_conflict"
    assert refused.body["currentRevision"] == n
    assert isinstance(refused.body["currentRevision"], int)
    done = _put(store, ADMIN, made["id"], {"deskDefault": False, "revision": n})
    assert done.status == 200
    assert _stored(store, 1, made["id"]) == n + 1


def test_hidden_desk_default_with_extra_field_is_404_without_current_revision(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _hidden_desk(store, lists)
    refused = _refusal(lambda: _put(store, ADMIN, made["id"], {"deskDefault": False, "name": "x"}))
    assert refused.status == 404
    assert "currentRevision" not in refused.body


@pytest.mark.parametrize("hidden", [True, False])
def test_non_admin_on_hidden_or_absent_id_is_404_without_current_revision(
    tmp_path: Path, lists: watchlists.WatchlistStore, hidden: bool
) -> None:
    store = _store(tmp_path, lists, _World())
    screen_id = _hidden_desk(store, lists)["id"] if hidden else "0" * 32
    refused = _refusal(lambda: _put(store, OTHER, screen_id, {"deskDefault": False}))
    assert refused.status == 404
    assert "currentRevision" not in refused.body


def test_v1_put_on_v2_only_screen_has_only_the_old_error(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = _store(tmp_path, lists, _World())
    made = _fund(store, lists)
    refused = _refusal(lambda: _put(store, OWNER, made["id"], LEGACY, query=""))
    assert isinstance(refused, http_base.Reply)
    assert refused.status == 409
    assert set(refused.body) == {"error", "message"} or set(refused.body) == {"error"}
    assert refused.body["error"] == "v2_screen_requires_schema_2"
    assert "currentRevision" not in refused.body
