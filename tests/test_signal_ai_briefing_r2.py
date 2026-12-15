"""Causal regression tests for S1.5 Round-2 audit fixes (4 Highs, 3 Mediums, 4 Lows)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any

import pytest
import signal_ai_fakes as fakes
from account_fixtures import account as value_account
from account_fixtures import make_account
from signal_app import PAGE, short_folder
from test_cpdr_websearch import BRAVE_KEY
from test_weblookup import FakeNet, FakeTime
from test_weblookup import ok as net_ok

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import store as acct_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.http_base import Reply
from deploy_workflow.intel import leak_guard
from deploy_workflow.research.weblookup import Runtime
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.signal import (
    ai_briefing,
    ai_call,
    ai_ledger,
    ai_run,
    briefings,
    service,
    store,
)
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.routing import Incoming
from react_frontend import Server, make_server, signal_host
from react_frontend.signal_host import SignalHost

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
STAMP, CAP, CFG = NOW.isoformat(), Decimal(25), fakes.CONFIG


def _acct(aid: int, role: str, name: str, *, disabled: bool = False) -> Account:
    return value_account(
        aid,
        name,
        f"{name}@x.com",
        role,
        tenant_id="t1",
        given_name=name,
        created_at=NOW,
        disabled=disabled,
    )


def _principal(acct: Account) -> briefings.ScopePrincipal:
    role = {"reader": "reader", "analyst": "writer", "admin": "owner"}[acct.profile_type]
    return briefings.ScopePrincipal(acct.display_name, role, account=acct)


def _host(
    tmp_path: Path, *, run_owner_lookup: Any = None, wl: WatchlistStore | None = None
) -> tuple[Path, WatchlistStore, rp.Store, SignalHost]:
    sig, accts, pfs = tmp_path / "sig", tmp_path / "accts", tmp_path / "pf"
    for p in (sig, accts, pfs):
        p.mkdir(parents=True, exist_ok=True)
    accts.chmod(0o700)
    ws = wl if wl is not None else WatchlistStore(accts)
    pf = rp.Store(pfs)
    h = SignalHost(
        sig,
        environ={},
        watchlist_store=ws,
        portfolio_store=pf,
        run_owner_lookup=run_owner_lookup,
    )
    return sig, ws, pf, h


def _api(h: SignalHost, a: Account, m: str, p: str, d: dict[str, Any] | None = None) -> Reply:
    fn = partial(dict, d or {})
    req = Incoming(m, p, "", a, body=fn, optional_body=fn, scope_provider=h.scope_provider)
    try:
        return service.answer(h.loop.root, h.loop, req)
    except Reply as reply:
        return reply


def _queue(h: SignalHost, acct: Account, form: dict[str, Any]) -> tuple[int, int]:
    cr = _api(h, acct, "POST", "/api/briefings", form)
    assert cr.status == 200, cr.body
    bid = int(cr.body["id"])
    qr = _api(h, acct, "POST", f"/api/briefings/{bid}/run")
    assert qr.status == 200, qr.body
    return bid, int(qr.body["id"])


def _guard(tmp_path: Path, tag: str = "g") -> ai_call.Guard:
    rulings = tmp_path / f"rulings-{tag}"
    rulings.mkdir(parents=True, exist_ok=True)
    text = (
        f"# Ruling\n\nlifts: live-provider-pause\nby: user\ndate: 2026-12-06\n"
        f"configs: {CFG}\ncap_usd: 25\npurposes: stories, digest, briefing\n"
    )
    (rulings / "2026-12-06-signal-ai-pass.md").write_text(text, encoding="utf-8")
    return ai_call.Guard(fakes.environ(tmp_path), rulings, lambda: NOW)


def _b_json(head: str, body: str, cids: list[str]) -> str:
    return json.dumps(
        {
            "nothing_material": False,
            "headline": head,
            "summary": body,
            "themes": [{"title": "T", "summary": body, "cited_ids": cids}],
        }
    )


def _seed_pub(db: sqlite3.Connection, title: str, summary: str) -> int:
    slug = title.lower().replace(" ", "-")
    sid = store.propose_source(db, f"Pub-{title[:8]}", "news", f"https://{slug}.ex/rss", "Alice")
    store.set_source_state(db, sid, "approved")
    store.add_story(
        db, sid, Entry(title, f"https://{slug}.ex/1", NOW - timedelta(minutes=2), summary), NOW
    )
    return int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def _seed_issuer(db: sqlite3.Connection, name: str) -> None:
    iid = store.fresh_id(db, "issuers")
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO issuers(id,name,aliases,cik,library_key,source_id,created_by,created_at)"
            " VALUES(?,?,'[]',NULL,NULL,NULL,'Alice',?)",
            (iid, name, STAMP),
        )


def _seed_alice_account(accts: Path) -> Account:
    db_a = acct_store.open_db(accts)
    try:
        return make_account(
            db_a,
            "Alice",
            "a@x.com",
            "analyst",
            now=NOW,
            tenant_id="t1",
            object_id="oid-a",
            given_name="Alice",
            family_name="One",
        )
    finally:
        db_a.close()


def _set_account_enabled(accts: Path, account_id: int, enabled: bool) -> None:
    db = acct_store.open_db(accts)
    try:
        if enabled:
            acct_store.enable_account(db, account_id)
        else:
            acct_store.disable_account(db, account_id)
    finally:
        db.close()


def _seed_loop_ready_db(root: Path) -> None:
    with closing(store.open_db(root)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _seed_pub(db, "Acme Corp note", "Public note")
        for (sid,) in db.execute("SELECT id FROM sources").fetchall():
            store.record_check(db, sid, store.Check(NOW, True, "ok", None, None, 0))
            db.execute(
                "INSERT OR IGNORE INTO source_logos(source_id, url, fetched_at, note)"
                " VALUES(?, 'https://acme-corp-note.ex/favicon.ico', ?, 'ok')",
                (sid, STAMP),
            )
        db.commit()


def test_high1_make_server_wires_real_stores_principal_and_loop(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(PAGE, encoding="utf-8")
    _guard(tmp_path)
    rulings = tmp_path / "rulings-g"
    env = {**fakes.environ(tmp_path), "CREDIT_OS_SIGNAL_AI": "1"}
    with short_folder() as base:
        root, accts = Path(base) / "root", Path(base) / "accts"
        root.mkdir()
        accts.mkdir(mode=0o700)
        accts.chmod(0o700)
        alice = _seed_alice_account(accts)
        with make_server(root, web=web, sign_in=True, accounts_dir=accts, environ=env) as srv:
            assert srv.signal is not None
            hosted = srv.signal
            assert isinstance(hosted.scope_provider._wl, WatchlistStore)
            assert isinstance(hosted.scope_provider._pf, rp.Store)
            assert hosted.loop.principal_lookup is not None
            assert hosted.loop.scope_provider is hosted.scope_provider
            assert hosted.loop.web_search_factory is not None
            found = hosted.loop.principal_lookup("Alice")
            assert found is not None and found.account is not None and found.account.id == alice.id
            _set_account_enabled(accts, alice.id, False)
            assert hosted.loop.principal_lookup("Alice") is None
            _set_account_enabled(accts, alice.id, True)
            _seed_loop_ready_db(root)
            _, rid = _queue(
                hosted, alice, {"name": "LiveLoop", "mode": "focused", "scope_kind": "desk_all"}
            )
            mdl = fakes.FakeModel(
                [
                    fakes.ok('{"items": []}'),
                    fakes.ok(_b_json("LoopRan", "Executed via Loop.run_once.", [])),
                ]
            )
            hosted.loop.ai = ai_run.Setup(env, rulings, lambda _c, _m: mdl, lambda: NOW)
            hosted.loop.run_once(NOW)
            assert hosted.loop.briefing_error is None
            with closing(store.open_db(root)) as db:
                row = db.execute("SELECT status FROM briefing_runs WHERE id=?", (rid,)).fetchone()
                assert row is not None and row[0] == "completed"


def test_make_server_can_close_when_signal_is_not_hosted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text(PAGE, encoding="utf-8")
    # Match the deny-by-default no-Signal fixture without binding or listening.
    monkeypatch.setattr(signal_host, "SignalHost", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(Server, "server_bind", lambda _self: None)
    monkeypatch.setattr(Server, "server_activate", lambda _self: None)
    with (
        short_folder() as root,
        make_server(
            Path(root), web=web, sign_in=True, accounts_dir=tmp_path / "accounts", environ={}
        ) as server,
    ):
        assert server.signal is None


def test_high2_t_auth_toctou_blocked_inside_reserve_with_zero_spend(tmp_path: Path) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "analyst", "Bob")
    for scenario in ("unshare_briefing", "unshare_watchlist", "disable_principal"):
        sub = tmp_path / scenario
        sig, ws, _, h = _host(sub)
        wl = ws.create(
            alice, {"name": "SW", "kind": "issuers", "items": ["ACME"], "shared": True}, now=NOW
        )
        bob_dis = [False]

        def lookup(name: str, dis: list[bool] = bob_dis) -> briefings.ScopePrincipal | None:
            if name == "Alice":
                return _principal(alice)
            return (
                _principal(_acct(2, "analyst", "Bob", disabled=dis[0])) if name == "Bob" else None
            )

        with closing(store.open_db(sig)) as db:
            ai_ledger.set_cap(db, CAP, NOW)
            st_p = _seed_pub(db, "ACME note", "Summary")
            sk = "desk_all" if scenario == "unshare_briefing" else "shared_watchlist"
            sr = "" if scenario == "unshare_briefing" else wl["id"]
            bid = int(
                _api(
                    h,
                    alice,
                    "POST",
                    "/api/briefings",
                    {
                        "name": "S",
                        "mode": "focused",
                        "visibility": "shared",
                        "scope_kind": sk,
                        "scope_ref": sr,
                    },
                ).body["id"]
            )
            rid = int(_api(h, bob, "POST", f"/api/briefings/{bid}/run").body["id"])
            mdl = fakes.FakeModel(
                [fakes.ok(_b_json("Paid", "Should never call.", [f"story:{st_p}"]))]
            )
            runner = ai_briefing._Runner(
                mdl, _guard(sub), NOW, lookup, h.scope_provider, None, lambda: "n1"
            )
            claim = ai_briefing.claim_next_run(db, NOW, lookup, h.scope_provider)
            assert isinstance(claim, ai_ledger.BriefingClaim)
            ctx = ai_briefing._prepare_context(db, claim, runner)
            assert isinstance(ctx, ai_briefing.BriefingContext)
            cands = ai_briefing.load_candidates(db, ctx)
            prompt = ai_briefing._prompt(
                ctx, cands, [], "n1", ai_briefing.prompt_metadata(db, ctx, h.scope_provider)
            )
            if scenario == "unshare_briefing":
                briefings.set_sharing(
                    db, _principal(alice), bid, shared=False, scope_provider=h.scope_provider
                )
            elif scenario == "unshare_watchlist":
                ws.update(
                    alice,
                    wl["id"],
                    {"name": "SW", "kind": "issuers", "items": ["ACME"], "shared": False},
                    expected_revision=wl["revision"],
                    now=NOW,
                )
            else:
                bob_dis[0] = True
            admitted = ai_briefing._AdmittedEvidence(ai_briefing.admitted_sources(cands), ())
            got, stop = ai_briefing._call_model(db, ctx, runner, prompt, admitted)
            assert isinstance(got, ai_briefing.RunResult) and got.status == "cancelled_auth_revoked"
            assert not stop and mdl.requests == []
            assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
            assert ai_ledger.switched_off(db) is None
            row = db.execute(
                "SELECT status, error_code FROM briefing_runs WHERE id=?", (rid,)
            ).fetchone()
            assert tuple(row) == ("cancelled_auth_revoked", "AUTH_REVOKED")


def test_high3_private_fund_resolution_and_empty_scope_websearch_block(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, ws, pf, h = _host(tmp_path, run_owner_lookup={"run-1": 1}.get)
    run_store = rp.Store(pf.root / "runs" / "run-1")
    run_store.save(
        rp.Portfolio(
            "custom",
            "SecretFundOne",
            "custom",
            NOW.date(),
            NOW,
            (),
            (rp.Position(1, borrower="Northbridge Holdings Ltd", ticker="NBH"),),
        )
    )
    resolved = h.scope_provider.resolve_issuers(_principal(alice), "private_fund", "run-1:custom")
    assert resolved == ("Northbridge Holdings Ltd", "NBH")

    empty_wl = ws.create(
        alice, {"name": "EmptyWL", "kind": "issuers", "items": [], "shared": False}, now=NOW
    )
    pf.save(rp.Portfolio("empty-pf", "EmptyPF", "custom", NOW.date(), NOW, (), ()))
    run_empty = rp.Store(pf.root / "runs" / "run-empty")
    run_empty.save(rp.Portfolio("custom", "EmptyRunFund", "custom", NOW.date(), NOW, (), ()))
    h2 = SignalHost(
        sig,
        environ={},
        watchlist_store=ws,
        portfolio_store=pf,
        run_owner_lookup={"run-1": 1, "run-empty": 1}.get,
    )
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _seed_issuer(db, "Northbridge Holdings Ltd")
        for tag, sk, sr in (
            ("empty_wl", "private_watchlist", empty_wl["id"]),
            ("empty_pf", "shared_portfolio", "empty-pf"),
            ("empty_fund", "private_fund", "run-empty:custom"),
        ):
            net = FakeNet(
                handler=lambda _h, _p: net_ok(b'{"web":{"results":[]}}', "application/json")
            )
            ws_c = WebSearchClient(
                Runtime(
                    net.resolver,
                    net.connect,
                    FakeTime().clock,
                    FakeTime().sleep,
                    lambda: NOW,
                    {SEARCH_API_KEY_ENV: BRAVE_KEY},
                ),
                NOW.date(),
            )
            bid, _ = _queue(
                h2,
                alice,
                {
                    "name": tag,
                    "mode": "focused",
                    "scope_kind": sk,
                    "scope_ref": sr,
                    "allow_web_search": True,
                },
            )
            ai_briefing.run_queued(
                db,
                fakes.FakeModel(),
                _guard(tmp_path, tag),
                NOW,
                principal_lookup=lambda _n: _principal(alice),
                scope_provider=h2.scope_provider,
                web_search=ws_c,
            )
            res = _api(h2, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
            assert res["lanes_status"]["web_search"] == "blocked_leak_guard" and net.requests == []


def test_high4_strip_urls_preserves_credit_ratios_and_strips_domains(tmp_path: Path) -> None:
    prose = "Leverage stands at 4.5x Debt:EBITDA with Moody's:Ba3 and Fitch:Stable and S&P:B+."
    assert ai_briefing._strip_urls(prose) == prose
    abbr = "Acme Co. and Northbridge Ltd. (S.A., N.V., Inc., Corp., No. 4, U.S. vs. EU, e.g., i.e.)"
    assert ai_briefing._strip_urls(abbr) == abbr
    dirty = (
        "Check https://evil.example vbscript:msgbox(1) Evil.example EVIL.COM evil.ai"
        " test.ch/path bank.ca foo.au [click](https://evil.example) ratio 4.5x Debt:EBITDA."
    )
    assert ai_briefing._strip_urls(dirty) == "Check click ratio 4.5x Debt:EBITDA."


def test_medium5_corrupt_scope_store_fails_closed_not_nothing_material(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, _, pf, h = _host(tmp_path)

    class CorruptPF(rp.Store):
        def load(self, key: str) -> rp.Portfolio:
            raise rp.StoreError("corrupt")

    pf.save(rp.Portfolio("badpf", "BadPF", "custom", NOW.date(), NOW, (), ()))
    h.scope_provider._pf = CorruptPF(pf.root)
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _seed_pub(db, "Acme story", "Public")
        _bid, rid = _queue(
            h,
            alice,
            {
                "name": "BadScope",
                "mode": "focused",
                "scope_kind": "shared_portfolio",
                "scope_ref": "badpf",
            },
        )
        mdl = fakes.FakeModel([fakes.ok(_b_json("ShouldNotRun", "X", []))])
        res = ai_briefing.run_queued(
            db,
            mdl,
            _guard(tmp_path),
            NOW,
            principal_lookup=lambda _n: _principal(alice),
            scope_provider=h.scope_provider,
        )
        assert res[0].status == "failed_error" and res[0].error_code == "SCOPE_UNAVAILABLE"
        assert mdl.requests == []
        row = db.execute(
            "SELECT status, result_json, error_code FROM briefing_runs WHERE id=?", (rid,)
        ).fetchone()
        assert tuple(row) == ("failed_error", None, "SCOPE_UNAVAILABLE")


def test_medium6_briefing_pass_recovers_35min_crash_and_unknown_usage(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, _, _, h = _host(tmp_path)
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _bid, rid1 = _queue(
            h, alice, {"name": "Crash35", "mode": "focused", "scope_kind": "desk_all"}
        )
        t_claim = NOW - timedelta(minutes=35)
        with store._write_transaction(db):
            (caller,) = db.execute(
                "UPDATE briefing_runs SET status='claimed', claimed_by='w', claimed_at=?"
                " WHERE id=? RETURNING triggered_by",
                (store._utc_text(t_claim), rid1),
            ).fetchone()
        claim = ai_ledger.BriefingClaim(rid1, caller, store._utc_text(t_claim))
        uid = ai_ledger.reserve(
            db,
            "briefing",
            CFG,
            Decimal("0.5"),
            t_claim + timedelta(seconds=1),
            ruled_cap=CAP,
            owner=caller,
            claim=claim,
        )
        # Crash at 35 min (CALL_BOUND < 35m < STALE_AFTER): one briefing_pass call must recover it!
        _guard(tmp_path)
        setup = ai_run.Setup(
            fakes.environ(tmp_path),
            tmp_path / "rulings-g",
            lambda _c, _p: fakes.FakeModel(),
            lambda: NOW,
        )
        ai_run.briefing_pass(
            db,
            NOW,
            setup,
            principal_lookup=lambda _n: _principal(alice),
            scope_provider=h.scope_provider,
        )
        r1 = db.execute(
            "SELECT status, error_code FROM briefing_runs WHERE id=?", (rid1,)
        ).fetchone()
        u1 = db.execute("SELECT status FROM ai_usage WHERE id=?", (uid,)).fetchone()[0]
        assert u1 == "unknown" and tuple(r1) == (
            "failed_interrupted",
            "INTERRUPTED_BEFORE_SETTLEMENT",
        )

        # Unknown settlement post-attempt -> INTERRUPTED_UNKNOWN_SETTLEMENT.
        ai_ledger.clear(db)
        _, rid2 = _queue(h, alice, {"name": "Unk", "mode": "focused", "scope_kind": "desk_all"})
        with store._write_transaction(db):
            (caller,) = db.execute(
                "UPDATE briefing_runs SET status='claimed', claimed_by='w', claimed_at=?"
                " WHERE id=? RETURNING triggered_by",
                (store._utc_text(t_claim), rid2),
            ).fetchone()
        uid2 = ai_ledger.reserve(
            db,
            "briefing",
            CFG,
            Decimal("0.5"),
            t_claim + timedelta(seconds=1),
            ruled_cap=CAP,
            owner=caller,
            claim=ai_ledger.BriefingClaim(rid2, caller, store._utc_text(t_claim)),
        )
        ai_ledger.settle(db, uid2, None, "raised: TimeoutError", t_claim + timedelta(seconds=2))
        ai_run.recover_briefing_claims(db, NOW - ai_ledger.CALL_BOUND, NOW)
        r2 = db.execute(
            "SELECT status, error_code FROM briefing_runs WHERE id=?", (rid2,)
        ).fetchone()
        assert tuple(r2) == ("failed_interrupted", "INTERRUPTED_UNKNOWN_SETTLEMENT")


def test_medium7_and_tiny_lows(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, ws, _, h = _host(tmp_path)
    cutoffs: list[date] = []

    def ws_factory(today: date) -> WebSearchClient:
        cutoffs.append(today)
        net = FakeNet(handler=lambda _h, _p: net_ok(b'{"web":{"results":[]}}', "application/json"))
        return WebSearchClient(
            Runtime(
                net.resolver,
                net.connect,
                FakeTime().clock,
                FakeTime().sleep,
                lambda: NOW,
                {SEARCH_API_KEY_ENV: BRAVE_KEY},
            ),
            today,
            max_searches=8,
        )

    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        for idx in range(3):
            _queue(
                h,
                alice,
                {
                    "name": f"P{idx}",
                    "mode": "pulse",
                    "scope_kind": "desk_all",
                    "allow_web_search": True,
                },
            )
        mdl = fakes.FakeModel([fakes.ok(_b_json("P", "Ok.", [])) for _ in range(3)])
        res = ai_briefing.run_queued(
            db,
            mdl,
            _guard(tmp_path),
            NOW,
            principal_lookup=lambda _n: _principal(alice),
            scope_provider=h.scope_provider,
            web_search_factory=ws_factory,
        )
        assert len(res) == 3 and len(cutoffs) == 3

    # Tiny Low: set_sharing checks _can_read (404) before PRIVATE_SCOPES (400).
    pwl = ws.create(
        alice, {"name": "TempWL", "kind": "issuers", "items": ["ACME"], "shared": False}, now=NOW
    )
    with closing(store.open_db(sig)) as db:
        bid = briefings.create_briefing(
            db,
            _principal(alice),
            {
                "name": "DelWL",
                "mode": "focused",
                "scope_kind": "private_watchlist",
                "scope_ref": pwl["id"],
            },
            h.scope_provider,
        )["id"]
        ws.delete(alice, pwl["id"])
        with pytest.raises(briefings.Missing):
            briefings.set_sharing(
                db, _principal(alice), int(bid), shared=True, scope_provider=h.scope_provider
            )

    # Tiny Low: leak_guard catches Private-investor, Desk-is-private, BL_1234567; keeps bl-2026.
    for bad in ("Private-investor", "Desk-is-private", "BL_1234567", "BL-1234567"):
        assert leak_guard.check_outbound_text(bad) is not None
    assert leak_guard.check_outbound_text("bl-2026 L'Oréal Paris Taylor Swift") is None
