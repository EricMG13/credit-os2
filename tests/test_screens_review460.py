"""Review findings on the screen-sharing policy (PR 460): a disabled owner's non-private shared
screens stay visible, alert lookups are cheap and fail closed, an Admin clears a hidden desk
default, and access checks run outside the screens write lock."""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import account as value_account

from deploy_workflow.accounts import screens, screens_v2, watchlists
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.store import Account
from react_frontend.coverage_engine import authz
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


def _v2(**changes: Any) -> dict[str, Any]:
    return screens_v2.migrate_v1_to_v2(screens.validate(LEGACY)) | changes


@pytest.fixture
def lists(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


def _policy(
    lists: watchlists.WatchlistStore, accounts: Mapping[int, Account]
) -> ScreenAccessPolicy:
    return ScreenAccessPolicy(CoverageAuthorizer(lists, {"ann-run": 1}.get), accounts.get)


def test_a_disabled_owners_non_private_shared_screens_stay_visible(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    accounts = {1: OWNER, 2: OTHER}
    store = screens.Store(tmp_path, _policy(lists, accounts))
    desk = lists.create(
        OWNER, {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}, now=NOW
    )
    legacy = store.create(
        1, admin=False, record=screens.validate(LEGACY | {"shared": True}), now=NOW
    )
    standing = store.create(
        1, admin=False, record=_v2(shared=True, scope=STANDING, notify={"membership": True}),
        now=NOW, schema=2,
    )  # fmt: skip
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    listed = store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    accounts[1] = dataclasses.replace(OWNER, disabled=True)
    seen = {s["id"] for s in store.listing_v2(2)}
    assert {legacy["id"], standing["id"]} <= seen
    assert listed["id"] not in seen  # a watchlist scope keeps the full check
    assert store.get(2, standing["id"], schema=2)["id"] == standing["id"]
    assert store.evaluation_inputs()[0] == []  # the alert still pauses


def test_an_evaluator_pass_looks_each_owner_up_once(tmp_path: Path) -> None:
    calls: list[int] = []

    def lookup(owner: int) -> Account | None:
        calls.append(owner)
        return OWNER

    policy = ScreenAccessPolicy(CoverageAuthorizer(None, None), lookup)
    store = screens.Store(tmp_path, policy)
    for _ in range(3):
        record = _v2(scope=STANDING, notify={"membership": True})
        store.create(1, admin=False, record=record, now=NOW, schema=2)
    calls.clear()
    assert len(store.evaluation_inputs()[0]) == 3
    assert calls == [1]


class _Failing(Exception):
    pass


@pytest.mark.parametrize(
    "error", [sqlite3.OperationalError("locked"), OSError("disk"), account_store.StoreError("bad")]
)
def test_a_failing_lookup_hides_the_screen_pauses_the_alert_and_logs(
    tmp_path: Path,
    lists: watchlists.WatchlistStore,
    error: Exception,
    caplog: pytest.LogCaptureFixture,
) -> None:
    broken = False

    def lookup(owner: int) -> Account | None:
        if broken:
            raise error
        return {1: OWNER, 2: OTHER}.get(owner)

    store = screens.Store(tmp_path, ScreenAccessPolicy(CoverageAuthorizer(lists, None), lookup))
    desk = lists.create(
        OWNER, {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}, now=NOW
    )
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    record = _v2(shared=True, scope=scope, notify={"membership": True})
    made = store.create(1, admin=False, record=record, now=NOW, schema=2)
    broken = True
    with caplog.at_level(logging.WARNING):
        assert store.listing_v2(2) == []
        with pytest.raises(screens.Missing):
            store.get(2, made["id"], schema=2)
        assert store.evaluation_inputs()[0] == []
    assert any(
        r.levelno == logging.WARNING and type(error).__name__ in r.getMessage()
        for r in caplog.records
    )


def test_an_admin_clears_a_desk_default_the_screen_no_longer_shows(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = screens.Store(tmp_path, _policy(lists, {1: OWNER, 2: OTHER}))
    desk = lists.create(
        OWNER, {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}, now=NOW
    )
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    made = store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    seen = store.get(9, made["id"], schema=2)
    store.update(
        9, admin=True, screen_id=made["id"], record=seen | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    lists.update(
        OWNER,
        desk["id"],
        {"name": "D", "kind": "issuers", "items": ["x"], "shared": False},
        expected_revision=desk["revision"],
        now=NOW,
    )
    with pytest.raises(screens.Missing):
        store.get(9, made["id"], schema=2)
    with pytest.raises(screens.Missing):  # a non-admin learns nothing
        store.update(2, admin=False, screen_id=made["id"], record={"deskDefault": False}, now=NOW)
    done = store.update(
        9, admin=True, screen_id=made["id"], record={"deskDefault": False}, now=NOW,
        schema=2, expected_revision=2,
    )  # fmt: skip
    assert done == {"id": made["id"], "deskDefault": False, "revision": 3}
    assert store.get(1, made["id"], schema=2)["deskDefault"] is False
    with pytest.raises(screens.Missing):  # no longer a desk default: nothing left to reach
        store.update(
            9, admin=True, screen_id=made["id"], record={"deskDefault": False}, now=NOW, schema=2
        )


class _Probe:
    """Records whether the screens file was write-locked while the policy ran."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / screens.FILE
        self.locked: list[bool] = []
        self.during: Any = None

    def _held(self) -> bool:
        db = sqlite3.connect(self.path, timeout=0, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("ROLLBACK")
            return False
        except sqlite3.OperationalError:
            return True
        finally:
            db.close()

    def view_state(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> screens.ViewState:
        return "shareable" if self.may_share(owner, scope, reference) == "shareable" else "denied"

    def may_share(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> screens.ShareVerdict:
        self.locked.append(self._held())
        if self.during is not None:
            self.during()
        return "shareable"

    def alert_allowed(
        self, owner: int, scope: Mapping[str, Any], reference: Mapping[str, Any]
    ) -> bool:
        return True


def test_update_judges_access_outside_the_write_lock(tmp_path: Path) -> None:
    probe = _Probe(tmp_path)
    store = screens.Store(tmp_path, probe)
    made = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    probe.locked.clear()
    store.update(
        1, admin=False, screen_id=made["id"], record=made | {"shared": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    assert probe.locked and not any(probe.locked)


def test_a_screen_changed_while_access_was_judged_is_a_conflict(tmp_path: Path) -> None:
    probe = _Probe(tmp_path)
    store = screens.Store(tmp_path, probe)
    made = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    probe.during = lambda: store.update(
        1, admin=False, screen_id=made["id"], record=made | {"name": "Other"},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    with pytest.raises(screens.RevisionConflict):
        store.update(
            1, admin=False, screen_id=made["id"], record=made | {"shared": True},
            now=NOW, schema=2, expected_revision=1,
        )  # fmt: skip


def test_the_share_message_is_defined_once() -> None:
    assert authz.SHARE_POLICY_MESSAGE is screens.SHARE_POLICY_MESSAGE


def test_a_screen_whose_owner_account_is_missing_is_not_shareable(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    accounts = {1: OWNER, 2: OTHER}
    store = screens.Store(tmp_path, _policy(lists, accounts))
    made = store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    del accounts[1]
    assert store.listing_v2(2) == []
    with pytest.raises(screens.Missing):
        store.get(2, made["id"], schema=2)


@pytest.mark.parametrize("bad", [{"disabled": True}, {"profile_type": "intruder"}])
def test_a_disabled_or_invalid_account_cannot_mark_a_screen_shared(
    tmp_path: Path, lists: watchlists.WatchlistStore, bad: dict[str, Any]
) -> None:
    accounts = {1: OWNER, 2: OTHER}
    store = screens.Store(tmp_path, _policy(lists, accounts))
    private = store.create(1, admin=False, record=_v2(), now=NOW, schema=2)
    accounts[1] = dataclasses.replace(OWNER, **bad)
    with pytest.raises(screens.Forbidden):
        store.create(1, admin=False, record=_v2(shared=True, scope=STANDING), now=NOW, schema=2)
    with pytest.raises(screens.Forbidden):
        store.update(
            1, admin=False, screen_id=private["id"], record=private | {"shared": True},
            now=NOW, schema=2, expected_revision=1,
        )  # fmt: skip


def _hidden_desk(
    tmp_path: Path, lists: watchlists.WatchlistStore, accounts: dict[int, Account]
) -> tuple[screens.Store, dict[str, Any]]:
    """A desk default whose watchlist was then unshared: hidden from the Admin (account 9)."""
    store = screens.Store(tmp_path, _policy(lists, accounts))
    desk = lists.create(
        OWNER, {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}, now=NOW
    )
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    made = store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    seen = store.get(9, made["id"], schema=2)
    store.update(
        9, admin=True, screen_id=made["id"], record=seen | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    lists.update(
        OWNER, desk["id"],
        {"name": "D", "kind": "issuers", "items": ["x"], "shared": False},
        expected_revision=desk["revision"], now=NOW,
    )  # fmt: skip
    return store, made


@pytest.mark.parametrize("body", [{"deskDefault": True}, {"name": "x"}, {}, "text", None])
def test_a_hidden_desk_default_and_an_absent_screen_answer_alike(
    tmp_path: Path, lists: watchlists.WatchlistStore, body: object
) -> None:
    store, made = _hidden_desk(tmp_path, lists, {1: OWNER, 2: OTHER})
    with pytest.raises(screens.Missing):
        store.update(9, admin=True, screen_id=made["id"], record=body, now=NOW, schema=2)


def test_a_hidden_desk_default_asks_for_schema_2_when_v1_cannot_express_it(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store, made = _hidden_desk(tmp_path, lists, {1: OWNER, 2: OTHER})
    with pytest.raises(screens.V2SchemaRequired):
        store.update(9, admin=True, screen_id=made["id"], record={"deskDefault": False}, now=NOW)
    assert store.get(1, made["id"], schema=2)["deskDefault"] is True


def test_a_lookup_failure_does_not_open_the_hidden_desk_path(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    broken = False

    def lookup(owner: int) -> Account | None:
        if broken:
            raise sqlite3.OperationalError("locked")
        return {1: OWNER, 2: OTHER}.get(owner)

    store = screens.Store(tmp_path, ScreenAccessPolicy(CoverageAuthorizer(lists, None), lookup))
    desk = lists.create(
        OWNER, {"name": "D", "kind": "issuers", "items": ["x"], "shared": True}, now=NOW
    )
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    made = store.create(1, admin=False, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    seen = store.get(9, made["id"], schema=2)
    store.update(
        9, admin=True, screen_id=made["id"], record=seen | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    broken = True
    with pytest.raises(screens.Missing):  # unknown is not denied: nothing is cleared
        store.update(
            9, admin=True, screen_id=made["id"], record={"deskDefault": False}, now=NOW, schema=2
        )
    broken = False
    assert store.get(1, made["id"], schema=2)["deskDefault"] is True
