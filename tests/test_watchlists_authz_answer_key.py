"""Frozen coordinator answer key for PR 2D (accounts.watchlists + coverage_engine.authz).

DO NOT EDIT by implementers. Verified by SHA-256 against Spec 4.2, 4.3, 7 #7, and #388.
Expected values are independent literals.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from account_fixtures import account as value_account

from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import (
    MAX_ITEMS,
    Forbidden,
    Missing,
    RevisionConflict,
    WatchlistError,
    WatchlistStore,
)
from react_frontend.coverage_engine.authz import (
    AuthzDenied,
    CoverageAuthorizer,
    Principal,
    SharePolicyError,
)

AT = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
SHARE_MSG = "Switch scope and recommendation reference to shared/public before sharing."


def _acct(aid: int, role: str, name: str) -> Account:
    email = f"{name.lower()}@example.com"
    return value_account(aid, name, email, role, tenant_id="t1", given_name=name, created_at=AT)


def _store(tmp_path: Path) -> WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    folder.chmod(0o700)
    return WatchlistStore(folder)


def test_watchlist_crud_caps_cas_and_role_gates(tmp_path: Path) -> None:
    store = _store(tmp_path)
    alice, bob, admin = (
        _acct(1, "analyst", "Alice"),
        _acct(2, "reader", "Bob"),
        _acct(3, "admin", "Admin"),
    )

    wl = store.create(
        alice,
        {"name": "HY Focus", "kind": "issuers", "items": ["tdg", "acme", "tdg"], "shared": False},
        now=AT,
    )
    assert wl["revision"] == 1 and wl["items"] == ["tdg", "acme"] and wl["shared"] is False

    for other in (bob, admin):
        with pytest.raises(Missing):
            store.get(other, wl["id"])
    with pytest.raises(Missing):
        store.delete(bob, wl["id"])

    bad_def = {
        "name": "Bad",
        "kind": "issuers",
        "items": ["tdg"],
        "shared": True,
        "deskDefault": True,
    }
    bad_pre = {"name": "Bad2", "kind": "issuers", "items": ["tdg"], "shared": True, "preset": True}
    with pytest.raises(Forbidden):
        store.create(alice, bad_def, now=AT)
    with pytest.raises(Forbidden):
        store.create(bob, bad_pre, now=AT)

    preset = store.create(
        admin,
        {
            "name": "Desk Core",
            "kind": "instruments",
            "items": ["figi:BBG0001"],
            "shared": True,
            "deskDefault": True,
            "preset": True,
        },
        now=AT,
    )
    assert preset["deskDefault"] is True and preset["preset"] is True
    assert store.get(bob, preset["id"])["id"] == preset["id"]

    upd = {"name": "HY Focus v2", "kind": "issuers", "items": ["tdg"], "shared": True}
    updated = store.update(alice, wl["id"], upd, expected_revision=1, now=AT)
    assert updated["revision"] == 2 and updated["shared"] is True
    with pytest.raises(RevisionConflict):
        store.update(alice, wl["id"], upd, expected_revision=1, now=AT)

    items_2k = [f"i-{i}" for i in range(MAX_ITEMS)]
    ok_2k = store.create(
        alice, {"name": "Max2k", "kind": "issuers", "items": items_2k, "shared": False}, now=AT
    )
    assert len(ok_2k["items"]) == MAX_ITEMS
    with pytest.raises(WatchlistError):
        store.create(
            alice,
            {"name": "TooBig", "kind": "issuers", "items": [*items_2k, "extra"], "shared": False},
            now=AT,
        )


def test_role_action_object_matrix_for_both_scope_and_rec_ref(tmp_path: Path) -> None:
    """Spec 4.2 & 7 #7: IDOR denial across scope AND recommendationReference, incl. Admin."""
    store = _store(tmp_path)
    alice, bob, admin = (
        _acct(1, "analyst", "Alice"),
        _acct(2, "reader", "Bob"),
        _acct(3, "admin", "Admin"),
    )

    priv_spec = {"name": "Alice Priv", "kind": "issuers", "items": ["tdg"], "shared": False}
    pub_spec = {"name": "Alice Shared", "kind": "issuers", "items": ["tdg"], "shared": True}
    alice_priv = store.create(alice, priv_spec, now=AT)
    alice_pub = store.create(alice, pub_spec, now=AT)

    owners: dict[str, int | None] = {"run-alice": 1, "run-legacy": None}
    authz = CoverageAuthorizer(store, run_owner_lookup=owners.get)
    p_alice, p_bob = Principal(alice, "account"), Principal(bob, "account")
    p_admin, p_preview = Principal(admin, "account"), Principal(None, "preview")

    priv_wl = {"kind": "watchlist", "watchlistId": alice_priv["id"]}
    pub_wl = {"kind": "watchlist", "watchlistId": alice_pub["id"]}
    priv_fund_scope = {
        "kind": "portfolio",
        "portfolioScope": "run",
        "runFolder": "run-alice",
        "key": "custom",
    }
    priv_fund_ref = {"kind": "run", "runFolder": "run-alice", "key": "custom"}
    legacy_fund_ref = {"kind": "run", "runFolder": "run-legacy", "key": "custom"}
    standing_clo = {"kind": "standing", "key": "clo"}

    authz.authorize_query_request(p_alice, priv_wl, priv_fund_ref)
    authz.authorize_query_request(p_bob, pub_wl, standing_clo)
    authz.authorize_query_request(p_admin, pub_wl, standing_clo)

    for actor in (p_bob, p_admin):
        with pytest.raises(AuthzDenied) as exc_wl:
            authz.authorize_query_request(actor, priv_wl, {"kind": "none"})
        assert exc_wl.value.status in (403, 404)
        with pytest.raises(AuthzDenied):
            authz.authorize_query_request(actor, priv_fund_scope, {"kind": "none"})
        with pytest.raises(AuthzDenied):
            authz.authorize_query_request(actor, {"kind": "all"}, priv_fund_ref)
        with pytest.raises(AuthzDenied):
            authz.authorize_query_request(actor, {"kind": "all"}, legacy_fund_ref)

    authz.authorize_query_request(p_preview, {"kind": "all"}, {"kind": "none"})
    with pytest.raises(AuthzDenied) as exc_prev:
        authz.authorize_query_request(p_preview, pub_wl, {"kind": "none"})
    assert exc_prev.value.status == 404

    with pytest.raises(SharePolicyError, match=SHARE_MSG):
        authz.authorize_share_view(p_alice, scope=priv_wl, rec_ref={"kind": "none"})
    with pytest.raises(SharePolicyError, match=SHARE_MSG):
        authz.authorize_share_view(p_alice, scope={"kind": "all"}, rec_ref=priv_fund_ref)
    authz.authorize_share_view(p_alice, scope=pub_wl, rec_ref=standing_clo)
    with pytest.raises(AuthzDenied) as exc_def:
        authz.authorize_share_view(p_alice, scope=pub_wl, rec_ref=standing_clo, desk_default=True)
    assert exc_def.value.status == 403

    ok_bg, msg_bg = authz.authorize_background_alert(alice, scope=priv_wl, rec_ref=priv_fund_ref)
    assert ok_bg is True and msg_bg is None
    bad_bg, msg_bad = authz.authorize_background_alert(bob, scope=priv_wl, rec_ref={"kind": "none"})
    assert bad_bg is False and msg_bad is not None
