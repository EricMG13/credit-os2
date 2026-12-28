"""Answer key for the PR 478 Lows 1-5 (screen-sharing authorization). Coordinator-owned: the
implementer does not edit it. Expected values come from the brief
(.superpowers/sdd/478-lows/brief.md), not from the production logic."""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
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
STANDING = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
DESK = {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}


def _v2(**changes: Any) -> dict[str, Any]:
    return screens_v2.migrate_v1_to_v2(screens.validate(LEGACY)) | changes


@pytest.fixture
def lists(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


class _World:
    """Accounts by id, with a lookup that can be made to fail, once or always."""

    def __init__(self) -> None:
        self.accounts: dict[int, Account] = {1: OWNER, 2: OTHER}
        self.error: Exception | None = None
        self.once = False
        self.calls: list[int] = []

    def lookup(self, owner: int) -> Account | None:
        self.calls.append(owner)
        if self.error is not None:
            error = self.error
            if self.once:
                self.error = None
            raise error
        return self.accounts.get(owner)


class _CountingPolicy(ScreenAccessPolicy):
    views = 0

    def view_state(self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]) -> Any:
        self.views += 1
        return super().view_state(owner, scope, reference)


def _store(
    tmp_path: Path, lists: watchlists.WatchlistStore, world: _World
) -> tuple[screens.Store, _CountingPolicy]:
    policy = _CountingPolicy(CoverageAuthorizer(lists, None), world.lookup)
    return screens.Store(tmp_path, policy), policy


def _hidden_desk(
    tmp_path: Path, lists: watchlists.WatchlistStore, world: _World
) -> tuple[screens.Store, _CountingPolicy, dict[str, Any]]:
    """A desk default whose watchlist was then unshared: hidden from the Admin (account 9)."""
    store, policy = _store(tmp_path, lists, world)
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
    return store, policy, made


# ---------------------------------------------------------------- 1. share verdicts


@pytest.mark.parametrize("error", [sqlite3.OperationalError("locked"), OSError("disk")])
def test_sharing_with_a_failing_lookup_is_unavailable_not_a_policy_refusal(
    tmp_path: Path, lists: watchlists.WatchlistStore, error: Exception
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    private = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    world.error = error
    with pytest.raises(screens.AccessUnavailable):
        store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    with pytest.raises(screens.AccessUnavailable):
        store.update(
            1, admin=False, screen_id=private["id"], record=private | {"shared": True},
            now=NOW, schema=2, expected_revision=1,
        )  # fmt: skip


def test_a_private_watchlist_scope_cannot_be_shared(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, _ = _store(tmp_path, lists, _World())
    desk = lists.create(OWNER, DESK | {"shared": False}, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    with pytest.raises(screens.ScreenError, match=screens.SHARE_POLICY_MESSAGE):
        store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)


@pytest.mark.parametrize("bad", [{"disabled": True}, {"profile_type": "intruder"}])
def test_a_disabled_or_invalid_role_owner_cannot_share_and_is_forbidden(
    tmp_path: Path, lists: watchlists.WatchlistStore, bad: dict[str, Any]
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    private = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    world.accounts[1] = dataclasses.replace(OWNER, **bad)
    with pytest.raises(screens.Forbidden):
        store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    with pytest.raises(screens.Forbidden):
        store.update(
            1, admin=False, screen_id=private["id"], record=private | {"shared": True},
            now=NOW, schema=2, expected_revision=1,
        )  # fmt: skip


def test_may_share_returns_the_four_verdicts(lists: watchlists.WatchlistStore) -> None:
    world = _World()
    policy = ScreenAccessPolicy(CoverageAuthorizer(lists, None), world.lookup)
    none: dict[str, Any] = {"kind": "none"}
    assert policy.may_share(1, STANDING, none) == "shareable"
    private = lists.create(OWNER, DESK | {"shared": False}, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": private["id"]}
    assert policy.may_share(1, scope, none) == "policy"
    world.accounts[1] = dataclasses.replace(OWNER, disabled=True)
    assert policy.may_share(1, STANDING, none) == "account"
    assert policy.may_share(9, STANDING, none) == "account"  # no such owner
    world.error = sqlite3.OperationalError("locked")
    assert policy.may_share(1, STANDING, none) == "unknown"


def test_a_watchlists_forbidden_is_a_verdict_not_a_fault(
    tmp_path: Path, lists: watchlists.WatchlistStore, caplog: pytest.LogCaptureFixture
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    made = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    world.error = watchlists.Forbidden("Account is disabled.")
    with caplog.at_level(logging.WARNING):
        with pytest.raises(screens.Forbidden):  # not AccessUnavailable (503)
            store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
        with pytest.raises(screens.Missing):  # a viewer is simply refused
            store.get(2, made["id"], schema=2)


def test_a_disabled_owners_non_private_screens_stay_visible_to_others(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    made = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    world.accounts[1] = dataclasses.replace(OWNER, disabled=True)
    assert store.get(2, made["id"], schema=2)["id"] == made["id"]
    assert made["id"] in {s["id"] for s in store.listing_v2(2)}


class _LegacyTrue:
    def view_state(self, owner: int, scope: Any, reference: Any) -> str:
        return "shareable"

    def may_share(self, owner: int, scope: Any, reference: Any) -> Any:
        return True

    def alert_allowed(self, owner: int, scope: Any, reference: Any) -> bool:
        return True


def test_a_may_share_that_returns_true_is_refused_and_logged(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    store = screens.Store(tmp_path, _LegacyTrue())  # type: ignore[arg-type]
    with caplog.at_level(logging.ERROR), pytest.raises(screens.AccessUnavailable):
        store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    assert any(r.levelno >= logging.ERROR for r in caplog.records)
    assert store.listing_v2(1) == []


class _Handler(SimpleNamespace):
    def json_body(self, _limit: int) -> Any:
        return self.body


def test_a_post_with_a_failing_lookup_answers_503_and_logs(
    tmp_path: Path, lists: watchlists.WatchlistStore, caplog: pytest.LogCaptureFixture
) -> None:
    world = _World()
    world.error = sqlite3.OperationalError("locked")
    store, _ = _store(tmp_path, lists, world)
    handler = _Handler(command="POST", body=LEGACY | {"shared": True})
    with (
        caplog.at_level(logging.WARNING, logger="react_frontend.screens"),
        pytest.raises(http_base.Reply) as caught,
    ):
        http_screens.reply(handler, urlsplit(http_screens.PREFIX), store, OWNER)
    assert caught.value.status == 503
    assert any(
        r.name == "react_frontend.screens" and r.levelno == logging.WARNING for r in caplog.records
    )


# ---------------------------------------------------------------- 2. hidden clear


@pytest.mark.parametrize("extra", [{"name": "x"}, {"shared": True}])
def test_a_hidden_clear_with_any_extra_key_is_missing_and_changes_nothing(
    tmp_path: Path, lists: watchlists.WatchlistStore, extra: dict[str, Any]
) -> None:
    store, _, made = _hidden_desk(tmp_path, lists, _World())
    before = store.get(1, made["id"], schema=2)
    with pytest.raises(screens.Missing):
        store.update(
            9, admin=True, screen_id=made["id"], record={"deskDefault": False} | extra,
            now=NOW, schema=2, expected_revision=before["revision"],
        )  # fmt: skip
    after = store.get(1, made["id"], schema=2)
    assert after["deskDefault"] is True
    assert after["revision"] == before["revision"]


def test_exactly_desk_default_false_clears_a_hidden_desk_default(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, _, made = _hidden_desk(tmp_path, lists, _World())
    before = store.get(1, made["id"], schema=2)
    store.update(
        9, admin=True, screen_id=made["id"], record={"deskDefault": False},
        now=NOW, schema=2, expected_revision=before["revision"],
    )  # fmt: skip
    assert store.get(1, made["id"], schema=2)["deskDefault"] is False


# ---------------------------------------------------------------- 3. view judged once


def test_update_judges_a_hidden_desk_default_once_and_a_flaky_lookup_clears_nothing(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    world = _World()
    store, policy, made = _hidden_desk(tmp_path, lists, world)
    before = store.get(1, made["id"], schema=2)
    world.error, world.once = sqlite3.OperationalError("locked"), True
    policy.views = 0
    with pytest.raises(screens.Missing):
        store.update(
            9, admin=True, screen_id=made["id"], record={"deskDefault": False},
            now=NOW, schema=2, expected_revision=before["revision"],
        )  # fmt: skip
    assert policy.views <= 1
    world.error = None
    after = store.get(1, made["id"], schema=2)
    assert after["deskDefault"] is True
    assert after["revision"] == before["revision"]


def test_update_of_a_visible_non_owner_row_consults_the_view_once(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, policy = _store(tmp_path, lists, _World())
    made = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    seen = store.get(9, made["id"], schema=2)
    policy.views = 0
    store.update(
        9, admin=True, screen_id=made["id"], record=seen | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    assert policy.views <= 1


# ---------------------------------------------------------------- 4. delete oracle


def test_a_non_owner_deleting_a_hidden_shared_screen_gets_missing(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, _, made = _hidden_desk(tmp_path, lists, _World())
    with pytest.raises(screens.Missing):
        store.delete(2, made["id"])
    assert store.get(1, made["id"], schema=2)["id"] == made["id"]


def test_a_non_owner_deleting_a_visible_shared_screen_is_forbidden(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, _ = _store(tmp_path, lists, _World())
    made = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    with pytest.raises(screens.Forbidden):
        store.delete(2, made["id"])
    assert store.get(1, made["id"], schema=2)["id"] == made["id"]


def test_deleting_an_absent_screen_is_missing_and_the_owner_deletes(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, _ = _store(tmp_path, lists, _World())
    with pytest.raises(screens.Missing):
        store.delete(2, "0" * 32)
    made = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    store.delete(1, made["id"])
    with pytest.raises(screens.Missing):
        store.get(1, made["id"], schema=2)


def test_delete_with_a_failing_lookup_is_missing_for_a_non_owner_and_works_for_the_owner(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    shared = store.create(
        1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2
    )
    mine = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    world.error = sqlite3.OperationalError("locked")
    with pytest.raises(screens.Missing):  # not 403, not 503
        store.delete(2, shared["id"])
    store.delete(1, mine["id"])  # the owner path never consults the policy
    world.error = None
    assert store.get(1, shared["id"], schema=2)["id"] == shared["id"]
    with pytest.raises(screens.Missing):
        store.get(1, mine["id"], schema=2)


# ---------------------------------------------------------------- 5. alert pass memo


def test_a_failed_owner_lookup_is_made_and_logged_once_per_pass(
    tmp_path: Path, lists: watchlists.WatchlistStore, caplog: pytest.LogCaptureFixture
) -> None:
    world = _World()
    store, _ = _store(tmp_path, lists, world)
    for _ in range(3):
        record = _v2(scope=STANDING, notify={"membership": True})
        store.create(1, admin=False, record=record, now=NOW, schema=2)
    world.error = sqlite3.OperationalError("locked")
    world.calls.clear()
    with caplog.at_level(logging.WARNING):
        inputs = store.evaluation_inputs()[0]
    assert inputs == []  # all three paused
    assert world.calls == [1]
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1


class _FlakyLists(watchlists.WatchlistStore):
    broken = False

    def get(self, account: Account, watchlist_id: str) -> dict[str, Any]:
        if self.broken:
            raise sqlite3.OperationalError("locked")
        return super().get(account, watchlist_id)


def test_a_watchlist_read_failure_pauses_only_its_own_screen(tmp_path: Path) -> None:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    flaky = _FlakyLists(folder)
    world = _World()
    store, _ = _store(tmp_path, flaky, world)
    desk = flaky.create(OWNER, DESK, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    listed = store.create(
        1, admin=False, record=_v2(scope=scope, notify={"membership": True}), now=NOW, schema=2
    )
    standing = store.create(
        1, admin=False, record=_v2(scope=STANDING, notify={"membership": True}), now=NOW, schema=2
    )
    flaky.broken = True
    ids = {row["screen"]["id"] for row in store.evaluation_inputs()[0]}
    assert standing["id"] in ids
    assert listed["id"] not in ids
