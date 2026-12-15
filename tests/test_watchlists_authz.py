"""Focused checks complementing the frozen watchlist and authorization examples."""

import threading
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import pytest
from account_fixtures import account as value_account

from deploy_workflow.accounts import watchlists
from deploy_workflow.accounts.store import Account, StoreError
from react_frontend.coverage_engine.authz import (
    AuthzDenied,
    CoverageAuthorizer,
    Principal,
)

AT = datetime(2026, 12, 5, tzinfo=UTC)
OWNER = value_account(
    1,
    "Alice",
    "alice@example.com",
    "analyst",
    tenant_id="desk",
    object_id="one",
    given_name="Alice",
    created_at=AT,
)
PAYLOAD = {"name": "Core", "kind": "issuers", "items": ["tdg"]}


@pytest.fixture
def store(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


def test_local_user_scope_and_reference(store: watchlists.WatchlistStore) -> None:
    watchlist = store.create(OWNER, PAYLOAD, now=AT)
    scope = {"kind": "watchlist", "watchlistId": watchlist["id"]}
    run = {"kind": "run", "runFolder": "my-run", "key": "fund"}
    authz = CoverageAuthorizer(store, {"my-run": OWNER.id}.get)
    authz.authorize_query_request(Principal(OWNER, "local_user"), scope, run)
    legacy = {**run, "runFolder": "legacy"}
    standing = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
    authz.authorize_query_request(Principal(None, "local_user"), standing, legacy)
    decision = authz.authorize_background_alert(
        OWNER, scope=scope, rec_ref=legacy, mode="local_user"
    )
    assert decision == (True, None)
    for account in (None, replace(OWNER, id=2, profile_type="admin")):
        with pytest.raises(AuthzDenied, match="Run portfolio not found") as denied:
            authz.authorize_recommendation_reference(Principal(account, "local_user"), run)
        assert denied.value.status == 404


def test_non_mapping_denied() -> None:
    authz = CoverageAuthorizer(None)
    for authorize, message in (
        (authz.authorize_scope, "Invalid scope"),
        (authz.authorize_recommendation_reference, "Invalid recommendation reference"),
    ):
        with pytest.raises(AuthzDenied, match=message) as denied:
            authorize(Principal(OWNER, "account"), None)
        assert denied.value.status == 403


def test_revision_tracks_only_visible_changes(store: watchlists.WatchlistStore) -> None:
    other = replace(OWNER, id=2)
    empty = store.revision_for(other)
    record = store.create(OWNER, PAYLOAD, now=AT)
    private = store.revision_for(OWNER)
    assert private != empty == store.revision_for(other)
    shared = {**PAYLOAD, "shared": True}
    updated = store.update(OWNER, record["id"], shared, expected_revision=1, now=AT)
    assert empty != store.revision_for(other) == store.revision_for(OWNER) != private
    assert store.snapshot_for(other) == (store.revision_for(other), [updated])
    store.delete(OWNER, record["id"])
    assert store.revision_for(other) == empty == store.revision_for(OWNER)


@pytest.mark.parametrize("mode", ["account", "local_user", "preview"])
def test_disabled_account_denied(mode: Literal["account", "local_user", "preview"]) -> None:
    authz = CoverageAuthorizer(None)
    owner = replace(OWNER, disabled=True)
    with pytest.raises(AuthzDenied, match="Account is disabled") as denied:
        authz.authorize_query_request(Principal(owner, mode), {"kind": "all"}, {"kind": "none"})
    assert denied.value.status == 403


def test_disabled_account_cannot_use_store(store: watchlists.WatchlistStore) -> None:
    key = store.create(OWNER, PAYLOAD, now=AT)["id"]
    disabled = replace(OWNER, disabled=True)
    for operation in (
        lambda: store.list_for(disabled),
        lambda: store.get(disabled, key),
        lambda: store.create(disabled, PAYLOAD, now=AT),
        lambda: store.update(disabled, key, PAYLOAD, expected_revision=1, now=AT),
        lambda: store.delete(disabled, key),
        lambda: store.revision_for(disabled),
        lambda: store.snapshot_for(disabled),
    ):
        with pytest.raises(watchlists.Forbidden, match="Account is disabled"):
            operation()


def test_admin_edits_only_flags_on_another_owners_list(store: watchlists.WatchlistStore) -> None:
    admin = replace(OWNER, id=2, profile_type="admin")
    shared = {**PAYLOAD, "shared": True}
    key = store.create(OWNER, shared, now=AT)["id"]
    for change in ({"name": "Renamed"}, {"kind": "instruments"}, {"items": []}, {"shared": False}):
        with pytest.raises(watchlists.Forbidden, match="Admin can only change desk default"):
            store.update(admin, key, {**shared, **change}, expected_revision=1, now=AT)
    with pytest.raises(watchlists.Forbidden, match="Only the owner can delete"):
        store.delete(admin, key)
    store.update(OWNER, key, {**shared, "name": "Retitled"}, expected_revision=1, now=AT)
    with pytest.raises(watchlists.RevisionConflict):
        store.update(admin, key, {**shared, "deskDefault": True}, expected_revision=1, now=AT)
    with pytest.raises(watchlists.Forbidden, match="Only the owner or an Admin"):
        store.update(replace(OWNER, id=3), key, shared, expected_revision=1, now=AT)


def test_owner_preserves_admin_flags(store: watchlists.WatchlistStore) -> None:
    admin = replace(OWNER, id=2, profile_type="admin")
    shared = {**PAYLOAD, "shared": True}
    key = store.create(OWNER, shared, now=AT)["id"]
    marked = {**shared, "deskDefault": True, "preset": True}
    store.update(admin, key, marked, expected_revision=1, now=AT)
    for flag in ("deskDefault", "preset"):
        with pytest.raises(watchlists.Forbidden, match="Only an Admin can set or clear"):
            store.update(OWNER, key, {**marked, flag: False}, expected_revision=2, now=AT)
    updated = store.update(OWNER, key, {**shared, "name": "Retitled"}, expected_revision=2, now=AT)
    assert updated["deskDefault"] is True and updated["preset"] is True
    private = store.update(OWNER, key, PAYLOAD, expected_revision=3, now=AT)
    assert private["deskDefault"] is False and private["preset"] is False


def test_watchlist_store_refuses_relative_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tmp_path.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(StoreError, match="absolute"):
        watchlists.WatchlistStore(Path("."))


def test_watchlist_store_refuses_symlink(tmp_path: Path) -> None:
    tmp_path.chmod(0o700)
    link = tmp_path / watchlists.FILE
    link.symlink_to(tmp_path / "absent.db")
    with pytest.raises(StoreError, match="watchlist store must not be a symlink"):
        watchlists.WatchlistStore(tmp_path)
    with pytest.raises(StoreError, match="folder must not be a symlink"):
        watchlists.WatchlistStore(link)


def test_watchlist_limit_is_per_owner(store: watchlists.WatchlistStore) -> None:
    for _ in range(100):
        store.create(OWNER, PAYLOAD, now=AT)
    with pytest.raises(watchlists.WatchlistError):
        store.create(OWNER, PAYLOAD, now=AT)
    assert store.create(replace(OWNER, id=2), PAYLOAD, now=AT)["ownerId"] == 2


def test_concurrent_writers_at_the_shared_budget_boundary_admit_exactly_one(
    store: watchlists.WatchlistStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = {"name": "Race", "kind": "issuers", "items": ["x" * 100] * 20, "shared": True}
    probe = store.create(OWNER, payload, now=AT)
    row_bytes = len(watchlists.json.dumps(probe, ensure_ascii=False).encode()) + 2
    store.delete(OWNER, probe["id"])
    monkeypatch.setattr(watchlists, "SHARED_BUDGET_BYTES", row_bytes * 3 // 2)
    writers = [replace(OWNER, id=2), replace(OWNER, id=3)]
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def write(account: Account) -> None:
        barrier.wait()
        try:
            store.create(account, payload, now=AT)
            outcomes.append("ok")
        except watchlists.BudgetExceeded as error:
            outcomes.append(error.code)

    threads = [threading.Thread(target=write, args=(account,)) for account in writers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(outcomes) == ["ok", "shared_budget_exceeded"]
    assert len(store.list_for(OWNER)) == 1


def test_admin_rename_keeps_desk_default_and_preset(store: watchlists.WatchlistStore) -> None:
    admin = replace(OWNER, profile_type="admin")
    shared = PAYLOAD | {"shared": True}
    made = store.create(admin, shared | {"deskDefault": True, "preset": True}, now=AT)
    renamed = store.update(
        admin, made["id"], shared | {"name": "Renamed"}, expected_revision=made["revision"], now=AT
    )
    assert (renamed["name"], renamed["deskDefault"], renamed["preset"]) == ("Renamed", True, True)
    cleared = store.update(
        admin,
        made["id"],
        shared | {"deskDefault": False},
        expected_revision=renamed["revision"],
        now=AT,
    )
    assert (cleared["deskDefault"], cleared["preset"]) == (False, True)
