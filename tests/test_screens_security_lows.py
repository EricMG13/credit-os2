"""The three Low findings of the Coverage Workbench pre-merge security review (spec 4.2, 4.4): a
desk-default change is a new revision; a v1 PUT on a v2-only screen is a 409 and the v1 listing
counts the screens it omits; sharing and background alerts follow the access matrix under the
screen owner's principal."""

from __future__ import annotations

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from account_fixtures import account as value_account

from deploy_workflow.accounts import screens, screens_v2, watchlists
from deploy_workflow.accounts import store as account_store
from deploy_workflow.inbox.layout import Layout
from react_frontend import _screen_store
from react_frontend.coverage_engine.authz import CoverageAuthorizer, ScreenAccessPolicy
from tests.signal_app import Live
from tests.test_react_frontend_signal import call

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
RUN_REF = {"kind": "run", "key": "fund", "runFolder": "ann-run"}


def _v2(**changes: Any) -> dict[str, Any]:
    return screens_v2.migrate_v1_to_v2(screens.validate(LEGACY)) | changes


# ---------------------------------------------------------------- 1. desk default is a revision


def test_a_desk_default_change_makes_a_stale_v2_write_conflict(tmp_path: Path) -> None:
    store = screens.Store(tmp_path)
    made = store.create(1, admin=False, record=_v2(shared=True), now=NOW, schema=2)
    stale = store.get(1, made["id"], schema=2)
    marked = store.update(
        9, admin=True, screen_id=made["id"],
        record=store.get(9, made["id"], schema=2) | {"deskDefault": True},
        now=NOW, schema=2, expected_revision=1,
    )  # fmt: skip
    assert marked["deskDefault"] is True and marked["revision"] == 2
    with pytest.raises(screens.RevisionConflict):
        store.update(
            1, admin=True, screen_id=made["id"], record=stale | {"name": "Renamed"},
            now=NOW, schema=2, expected_revision=1,
        )  # fmt: skip
    kept = store.get(1, made["id"], schema=2)
    assert kept["deskDefault"] is True and kept["name"] == "Saved"


def test_a_desk_default_change_keeps_the_baseline_and_a_no_op_keeps_the_revision(
    tmp_path: Path,
) -> None:
    store = screens.Store(tmp_path)
    body = screens.validate(LEGACY | {"shared": True, "notify": {"membership": True}})
    key = store.create(1, admin=False, record=body, now=NOW)["id"]
    store.to_evaluate()
    assert store.record_evaluation(key, 1, {"members": ["a"]}, [], NOW)
    store.update(1, admin=False, screen_id=key, record=body, now=NOW)  # unchanged: no revision
    store.update(9, admin=True, screen_id=key, record=body | {"deskDefault": True}, now=NOW)
    [entry] = store.to_evaluate()
    assert entry["revision"] == 2 and entry["baseline"] == {"members": ["a"]}


# ---------------------------------------------------------------- 2. v1 routes and v2-only screens


def _as(app: Live, token: str, path: str, method: str = "GET", body: Any = None) -> tuple[int, Any]:
    status, raw, _ = call(
        app.server,
        path,
        method,
        headers={"Cookie": f"credit_os_session={token}"},
        body=None if body is None else json.dumps(body),
    )
    return status, json.loads(raw) if raw else None


def test_a_v1_put_on_a_v2_only_screen_is_a_409_and_the_listing_counts_it(tmp_path: Path) -> None:
    with Live(tmp_path, signed_in=True) as app:
        mara, token = app.create_account_session("Mara A", "analyst")
        assert app.accounts_dir is not None
        store = screens.Store(app.accounts_dir)
        record = _v2(scope=STANDING, notify={"membership": True})
        made = store.create(mara.id, admin=False, record=record, now=NOW, schema=2)
        legacy = LEGACY | {"notify": {"membership": True}}
        assert _as(app, token, "/connected/screens", "POST", legacy)[0] == 200

        status, listed = _as(app, token, "/connected/screens")
        assert status == 200 and listed["omittedV2Only"] == 1
        assert made["id"] not in [s["id"] for s in listed["screens"]]

        status, refused = _as(app, token, f"/connected/screens/{made['id']}", "PUT", legacy)
        assert (status, refused) == (409, {"error": "v2_screen_requires_schema_2"})
        kept = store.get(mara.id, made["id"], schema=2)
        assert kept["scope"] == STANDING and kept["notify"]["membership"] is True


# ---------------------------------------------------------------- 3. sharing and alerts (4.2)


@pytest.fixture
def lists(tmp_path: Path) -> watchlists.WatchlistStore:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    return watchlists.WatchlistStore(folder)


def _policy(lists: watchlists.WatchlistStore) -> ScreenAccessPolicy:
    authz = CoverageAuthorizer(lists, {"ann-run": OWNER.id}.get)
    return ScreenAccessPolicy(authz, {1: OWNER, 2: OTHER}.get)


def test_a_private_watchlist_or_run_is_refused_on_share(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = screens.Store(tmp_path, _policy(lists))
    private = lists.create(OWNER, {"name": "Mine", "kind": "issuers", "items": ["tdg"]}, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": private["id"]}
    for selector in ({"scope": scope}, {"recommendationReference": RUN_REF}):
        with pytest.raises(screens.ScreenError, match="Switch scope"):
            store.create(1, admin=False, record=_v2(shared=True, **selector), now=NOW, schema=2)
        personal = store.create(1, admin=False, record=_v2(**selector), now=NOW, schema=2)
        with pytest.raises(screens.ScreenError, match="Switch scope"):
            store.update(
                1, admin=False, screen_id=personal["id"], record=personal | {"shared": True},
                now=NOW, schema=2, expected_revision=1,
            )  # fmt: skip
    assert store.listing_v2(2) == []


def test_a_list_unshared_later_hides_the_view_and_pauses_its_alert(
    tmp_path: Path, lists: watchlists.WatchlistStore
) -> None:
    store = screens.Store(tmp_path, _policy(lists))
    payload = {"name": "Desk", "kind": "issuers", "items": ["tdg"], "shared": True}
    desk = lists.create(OWNER, payload, now=NOW)
    scope = {"kind": "watchlist", "watchlistId": desk["id"]}
    record = _v2(shared=True, scope=scope, notify={"membership": True})
    made = store.create(1, admin=False, record=record, now=NOW, schema=2)
    assert [s["id"] for s in store.listing_v2(2)] == [made["id"]]
    assert [e["screen"]["id"] for e in store.evaluation_inputs()[0]] == [made["id"]]

    lists.update(
        OWNER, desk["id"], {**payload, "shared": False}, expected_revision=desk["revision"], now=NOW
    )
    assert store.listing_v2(2) == []
    with pytest.raises(screens.Missing):
        store.get(2, made["id"], schema=2)
    assert store.listing_v2(1)[0]["scope"] == scope  # the owner still sees it
    assert [e["screen"]["id"] for e in store.evaluation_inputs()[0]] == [made["id"]]

    lists.delete(OWNER, desk["id"])  # the owner can no longer read the scope: alert paused
    assert store.evaluation_inputs()[0] == []


def test_the_app_store_refuses_to_share_a_private_run_scope(tmp_path: Path) -> None:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    with closing(account_store.open_db(folder)) as db:
        ann = account_store.ensure_local_admin(db, "Ann", now=NOW)
    store = _screen_store(folder, Layout(tmp_path), ann, preview=False)
    scope = {"kind": "portfolio", "portfolioScope": "run", "key": "fund", "runFolder": "ann-run"}
    with pytest.raises(screens.ScreenError, match="Switch scope"):
        store.create(ann.id, admin=True, record=_v2(shared=True, scope=scope), now=NOW, schema=2)
    shared = _v2(shared=True, scope=STANDING)
    assert store.create(ann.id, admin=True, record=shared, now=NOW, schema=2)["shared"] is True
