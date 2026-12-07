"""Independent frozen answer key for PR 3A-2b: Screens v2 Background Evaluator."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from deploy_workflow.accounts import screens as screen_store
from deploy_workflow.accounts import store
from deploy_workflow.accounts.watchlists import WatchlistStore
from react_frontend import screens
from react_frontend.coverage_engine.authz import CoverageAuthorizer, Principal
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.coverage_engine.snapshot_store import SnapshotKey, SnapshotRing


def _make_accounts(accounts_dir: Path) -> tuple[store.Account, store.Account]:
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    db = store.open_db(accounts_dir)
    try:
        out: list[store.Account] = []
        for oid, name in (("oid-a", "Analyst A"), ("oid-b", "Analyst B")):
            acct = store.register_reader(
                db,
                tenant_id="t-1",
                object_id=oid,
                name=name,
                email=f"{oid}@example.org",
                given_name=name.split()[0],
                family_name=name.split()[1],
                now=now,
            )
            store.set_profile_type(db, acct.id, "analyst")
            fresh = store.account_by_id(db, acct.id)
            assert fresh is not None
            out.append(fresh)
        return out[0], out[1]
    finally:
        db.close()


def _v2_screen(scope: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "schemaVersion": 2,
        "name": "Alert Screen",
        "shared": False,
        "deskDefault": False,
        "lens": "screener",
        "subView": "issuers",
        "scope": scope,
        "recommendationReference": {"kind": "none"},
        "period": {"mode": "latest"},
        "columns": ["cp1.ratio.net_lev"],
        "sort": [{"field": "issuer.key", "dir": "asc"}],
        "filter": {
            "op": "and",
            "children": [{"field": "run.state", "op": "in", "values": ["Delivered"]}],
        },
        "instrumentMatchMode": "same_tranche",
        "notify": {"membership": False, "levels": [], "news": False},
    }
    return {**base, **overrides}


def _snap_key(step: str, wl_rev: str) -> SnapshotKey:
    return SnapshotKey(
        library_revision=step,
        market_read_at="2026-12-05T12:00:00Z",
        market_catalog_version=1,
        market_history_revision=0,
        standing_store_revision="",
        run_portfolio_revisions=(),
        signal_store_revision=step,
        utc_hour="2026120512",
        caller_watchlist_revision=wl_rev,
    )


def test_v2_evaluator_levels_cross_unit_news_outage_revocation_and_retries(tmp_path: Path) -> None:
    accounts_dir = tmp_path / "accounts"
    acct_a, acct_b = _make_accounts(accounts_dir)
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    wl_store = WatchlistStore(accounts_dir)
    sc_store = screen_store.Store(accounts_dir)

    wl_a = wl_store.create(
        acct_a,
        {
            "name": "Owner List",
            "kind": "issuers",
            "shared": False,
            "items": ["id:alpha", "id:beta"],
        },
        now=now,
    )
    wl_rev = wl_store.create(
        acct_a,
        {"name": "Revoked List", "kind": "issuers", "shared": False, "items": ["id:alpha"]},
        now=now,
    )
    # Screen 1: net_lev + scalar cp2.factor.scale + rv.mid_3y_dm + notify.news
    s_ok = sc_store.create(
        acct_a.id,
        admin=False,
        schema=2,
        now=now,
        record=_v2_screen(
            {"kind": "watchlist", "watchlistId": wl_a["id"]},
            name="Alpha Alert",
            notify={
                "membership": True,
                "levels": [
                    {"field": "cp1.ratio.net_lev", "op": "above", "level": "4.0"},
                    {"field": "cp2.factor.scale", "op": "above", "level": "2"},
                    {"field": "rv.mid_3y_dm", "op": "above", "level": "300"},
                ],
                "news": True,
            },
        ),
    )
    # Screen 2: sector scope (market-dependent!) to prove rvLoaded=False skips without false leave
    s_mkt = sc_store.create(
        acct_a.id,
        admin=False,
        schema=2,
        now=now,
        record=_v2_screen(
            {"kind": "sector", "value": "TMT"},
            name="Sector Watch",
            notify={"membership": True, "levels": [], "news": False},
        ),
    )
    # Screen 3: revoked watchlist skipped cleanly
    s_rev = sc_store.create(
        acct_a.id,
        admin=False,
        schema=2,
        now=now,
        record=_v2_screen(
            {"kind": "watchlist", "watchlistId": wl_rev["id"]},
            name="Revoked Alert",
            notify={"membership": True, "levels": [], "news": False},
        ),
    )
    wl_store.delete(acct_a, wl_rev["id"])

    # Default evaluation_inputs(native_v2=False) keeps exact 3-key contract (no raw_baseline)
    legacy_items, _ = sc_store.evaluation_inputs()
    assert legacy_items and all(
        set(it) == {"screen", "revision", "baseline"} for it in legacy_items
    )

    state: dict[str, Any] = {"step": 1, "rv": True, "sig": "ok", "boom": 0}

    def universe_for(_principal: Principal) -> dict[str, Any]:
        if state["step"] == 4:
            state["boom"] += 1
            raise RuntimeError("boom")
        lev_a = "3.5" if state["step"] == 1 else "5.2"
        scale_a = "2" if state["step"] == 1 else "3"
        dm_a = "250" if state["step"] == 1 else "350"
        beta_unit = "x" if state["step"] == 1 else "%"
        beta_lev = "3.5" if state["step"] == 1 else "5.2"
        rows: list[dict[str, Any]] = [
            {
                "key": "id:alpha",
                "name": "Alpha Corp",
                "runState": "Delivered",
                "taxonomy": {"l1": "TMT"} if state["rv"] else {},
                "ratios": {"2025-Q4": {"net_debt_to_ebitda": {"value": lev_a, "unit": "x"}}},
                "factors": {"scale": scale_a},
                "rv": {"mid_3y_dm": dm_a} if state["rv"] else {},
                "latestPeriod": "2025-Q4",
                "tranches": [],
            },
            {
                "key": "id:beta",
                "name": "Beta Corp",
                "runState": "Delivered",
                "taxonomy": {},
                "ratios": {
                    "2025-Q4": {"net_debt_to_ebitda": {"value": beta_lev, "unit": beta_unit}}
                },
                "factors": {},
                "rv": {},
                "latestPeriod": "2025-Q4",
                "tranches": [],
            },
        ]
        stories: dict[str, Any] = {
            "id:alpha": {
                "count7d": 1 if state["step"] == 1 else 2,
                "items": (
                    [{"id": 10, "headline": "Initial"}]
                    if state["step"] == 1
                    else [{"id": 10, "headline": "Initial"}, {"id": 11, "headline": "New Filing"}]
                ),
            }
        }
        return {
            "universe": rows,
            "rvLoaded": state["rv"],
            "signalState": state["sig"],
            "signalStories": stories,
            "periods": ["2025-Q4"],
            "traces": {},
        }

    svc = CoverageService(
        ring=SnapshotRing(history_revision_fn=lambda: 0),
        authorizer=CoverageAuthorizer(wl_store),
        key_builder=lambda p: _snap_key(
            f"s{state['step']}-{state['rv']}-{state['sig']}",
            wl_store.revision_for(p.account) if p.account else "",
        ),
        universe_builder=universe_for,
        watchlist_store=wl_store,
        clock=lambda: now,
    )
    ev = screens.Evaluator(
        sc_store,
        probe=lambda: f"fp-{state['step']}-{state['rv']}-{state['sig']}",
        build=lambda: ({"issuers": []}, {}),
        clock=lambda: now,
        v2_service=svc,
        account_lookup=lambda aid: {acct_a.id: acct_a, acct_b.id: acct_b}.get(aid),
    )

    # Step 1: baseline written with 0 alerts; revoked screen skipped cleanly
    assert ev.tick() == 0
    assert sc_store.notifications(acct_a.id) == []

    # Step 2: RV outage -> market-dependent screens (s_ok has rv.mid_3y_dm, s_mkt has sector scope)
    # MUST skip without emitting false "left" alerts!
    state["step"], state["rv"] = 2, False
    assert ev.tick() == 0
    assert sc_store.notifications(acct_a.id) == []

    # Step 3: RV recovers with crossings on net_lev, cp2.factor.scale, rv.mid_3y_dm + new story;
    # Beta changed unit x -> % (#355) so Beta must NOT emit a level alert!
    state["step"], state["rv"] = 3, True
    assert ev.tick() >= 4
    notes = sc_store.notifications(acct_a.id)
    assert not any(n["screenId"] == s_rev["id"] for n in notes)
    assert not any(n["screenId"] == s_mkt["id"] and n["kind"] == "left" for n in notes)
    assert not any(n["issuer"] == "id:beta" and n["kind"] == "level" for n in notes)
    alpha_levels = [n for n in notes if n["screenId"] == s_ok["id"] and n["kind"] == "level"]
    assert len(alpha_levels) == 3
    assert any(n["screenId"] == s_ok["id"] and n["kind"] == "story" for n in notes)

    # Step 4: Persistent exception -> bounded 3 retries without resetting _seen
    state["step"] = 4
    for _ in range(5):
        ev.tick()
    assert 1 <= state["boom"] <= 3 and ev._seen == "fp-4-True-ok"
