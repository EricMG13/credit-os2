"""Focused checks complementing the frozen watchlist and authorization examples."""

import ast
from dataclasses import replace
from datetime import UTC, datetime
from importlib.util import resolve_name
from pathlib import Path
from typing import Literal

import pytest

from deploy_workflow.accounts import watchlists
from deploy_workflow.accounts.store import Account, StoreError
from react_frontend.coverage_engine.authz import (
    AuthzDenied,
    CoverageAuthorizer,
    Principal,
    SharePolicyError,
)

AT = datetime(2026, 12, 5, tzinfo=UTC)
OWNER = Account(1, "desk", "one", "Alice", "alice@example.com", "Alice", None, "analyst", AT, False)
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
    standing = {"kind": "portfolio", "portfolioScope": "standing", "key": "clo"}
    legacy = {**run, "runFolder": "legacy"}
    authz.authorize_query_request(Principal(None, "local_user"), standing, legacy)
    for account in (None, replace(OWNER, id=2, profile_type="admin")):
        with pytest.raises(AuthzDenied, match="Run portfolio not found") as denied:
            authz.authorize_recommendation_reference(Principal(account, "local_user"), run)
        assert denied.value.status == 404
    with pytest.raises(AuthzDenied, match="Watchlist not found") as denied:
        authz.authorize_scope(Principal(replace(OWNER, id=2), "local_user"), scope)
    assert denied.value.status == 404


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


def test_watchlist_folder_refuses_symlink(tmp_path: Path) -> None:
    link = tmp_path / "linked"
    link.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(StoreError, match="symlink"):
        watchlists.WatchlistStore(link)


def test_reference_preview_and_share_policy(store: watchlists.WatchlistStore) -> None:
    authz = CoverageAuthorizer(store)
    record = store.create(OWNER, PAYLOAD, now=AT)
    reference = {"kind": "watchlist", "watchlistId": record["id"]}
    preview = Principal(None, "preview")
    for ref in (reference, {"kind": "standing", "key": "clo"}):
        with pytest.raises(AuthzDenied, match="Not available in preview mode") as denied:
            authz.authorize_recommendation_reference(preview, ref)
        assert denied.value.status == 404
    owner = Principal(OWNER, "local_user")
    scope = {"kind": "all"}
    with pytest.raises(SharePolicyError, match="Switch scope and recommendation reference"):
        authz.authorize_share_view(owner, scope=scope, rec_ref=reference)
    with pytest.raises(AuthzDenied, match="Only an Admin") as denied:
        authz.authorize_share_view(owner, scope=scope, rec_ref={"kind": "none"}, preset=True)
    assert denied.value.status == 403


def test_watchlist_limit_is_per_owner(store: watchlists.WatchlistStore) -> None:
    assert watchlists.MAX_WATCHLISTS == 100
    for _ in range(100):
        store.create(OWNER, PAYLOAD, now=AT)
    with pytest.raises(watchlists.WatchlistError):
        store.create(OWNER, PAYLOAD, now=AT)
    assert store.create(replace(OWNER, id=2), PAYLOAD, now=AT)["ownerId"] == 2


def test_watchlists_cannot_import_signal() -> None:
    source = Path(watchlists.__file__).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("deploy_workflow.signal") for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), watchlists.__package__)
            assert not module.startswith("deploy_workflow.signal")
            assert module != "deploy_workflow" or all(a.name != "signal" for a in node.names)
