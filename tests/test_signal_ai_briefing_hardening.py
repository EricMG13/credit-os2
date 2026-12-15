"""Regression tests for S1.5c adversarial hardening, invariants, and spec controls."""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import signal_ai_fakes as fakes
from account_fixtures import account as value_account
from test_cpdr_websearch import BRAVE_KEY
from test_weblookup import FakeNet, FakeTime
from test_weblookup import ok as net_ok

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import watchlists
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.http_base import Reply
from deploy_workflow.intel import leak_guard
from deploy_workflow.owners import cpos
from deploy_workflow.research.weblookup import Runtime
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.signal import (
    ai_briefing,
    ai_call,
    ai_digest,
    ai_ledger,
    ai_pass,
    briefings,
    digests,
    service,
    store,
)
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.routing import Incoming
from react_frontend.signal_host import SignalHost

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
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
    tmp_path: Path, *, run_owner_lookup: Any = None
) -> tuple[Path, WatchlistStore, rp.Store, SignalHost]:
    sig, accts, pfs = tmp_path / "sig", tmp_path / "accts", tmp_path / "pf"
    for p in (sig, accts, pfs):
        p.mkdir(parents=True, exist_ok=True)
    accts.chmod(0o700)
    ws, pf = WatchlistStore(accts), rp.Store(pfs)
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


def _focused(name: str, kind: str = "desk_all", ref: str = "", **extra: Any) -> dict[str, Any]:
    return {"name": name, "mode": "focused", "scope_kind": kind, "scope_ref": ref, **extra}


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
        f"# Ruling\n\nlifts: live-provider-pause\nby: user\ndate: 2026-12-05\n"
        f"configs: {CFG}\ncap_usd: 25\npurposes: stories, digest, briefing\n"
    )
    (rulings / "2026-12-05-signal-ai-pass.md").write_text(text, encoding="utf-8")
    return ai_call.Guard(fakes.environ(tmp_path), rulings, lambda: NOW)


def _ws_client(net: FakeNet) -> WebSearchClient:
    clk = FakeTime()
    env = {SEARCH_API_KEY_ENV: BRAVE_KEY}
    return WebSearchClient(
        Runtime(net.resolver, net.connect, clk.clock, clk.sleep, lambda: NOW, env), NOW.date()
    )


def _empty_net() -> FakeNet:
    return FakeNet(handler=lambda _h, _p: net_ok(b'{"web":{"results":[]}}', "application/json"))


def _run_q(
    db: sqlite3.Connection,
    mdl: fakes.FakeModel,
    guard: ai_call.Guard,
    h: SignalHost,
    web_search: Any = None,
) -> list[ai_briefing.RunResult]:
    alice = _acct(1, "analyst", "Alice")
    return ai_briefing.run_queued(
        db,
        mdl,
        guard,
        NOW,
        principal_lookup=lambda _n: _principal(alice),
        scope_provider=h.scope_provider,
        web_search=web_search,
    )


def _run_ws(
    db: sqlite3.Connection,
    h: SignalHost,
    guard: ai_call.Guard,
    form: dict[str, Any],
    net: FakeNet,
) -> dict[str, Any]:
    alice = _acct(1, "analyst", "Alice")
    bid, _ = _queue(h, alice, form)
    mdl = fakes.FakeModel([fakes.ok(_b_json("OK", "Safe.", []))])
    _run_q(db, mdl, guard, h, _ws_client(net))
    return _api(h, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]


def _seed_ven(
    db: sqlite3.Connection,
    title: str,
    summary: str,
    policy: tuple[int, int] = (1, 1),
    mins: int = 0,
) -> tuple[int, int]:
    sid, st_id = store.fresh_id(db, "sources"), store.fresh_id(db, "stories")
    ai, ex = policy
    ts = (NOW - timedelta(minutes=mins)).isoformat()
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO sources(id,name,kind,url,state,proposed_by,created_at,"
            "shared_excerpt_permitted,ai_permitted)"
            " VALUES(?,?,'vendor_email',?,'approved','Alice',?,?,?)",
            (sid, "cs.com", "vendor-email://cs.com", STAMP, ex, ai),
        )
        db.execute(
            "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
            "fetched_at,summary,display_only_url,fetch_eligible)"
            " VALUES(?,?,?,'',?,?,?,?,?,?,0)",
            (
                st_id,
                sid,
                title,
                f"urn:v:{sid}:{st_id}",
                title.lower(),
                ts,
                ts,
                summary,
                f"https://app.creditsights.com/doc/{st_id}",
            ),
        )
    return sid, st_id


def _seed_pub(db: sqlite3.Connection, title: str, summary: str, mins: int = 0) -> int:
    slug = title.lower().replace(" ", "-")
    sid = store.propose_source(db, f"Pub-{title[:8]}", "news", f"https://{slug}.ex/rss", "Alice")
    store.set_source_state(db, sid, "approved")
    store.add_story(
        db,
        sid,
        Entry(title, f"https://{slug}.ex/1", NOW - timedelta(minutes=mins), summary),
        NOW,
    )
    return int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def _seed_issuer(db: sqlite3.Connection, name: str, aliases: list[str] | None = None) -> None:
    iid = store.fresh_id(db, "issuers")
    with store._write_transaction(db):
        db.execute(
            "INSERT INTO issuers(id,name,aliases,cik,library_key,source_id,created_by,created_at)"
            " VALUES(?,?,?,NULL,NULL,NULL,'Alice',?)",
            (iid, name, json.dumps(aliases or []), STAMP),
        )


def _b_json(head: str, body: str, cids: list[str]) -> str:
    return json.dumps(
        {
            "nothing_material": False,
            "headline": head,
            "summary": body,
            "themes": [{"title": "T", "summary": body, "cited_ids": cids}],
        }
    )


def test_finding1_outbound_vendor_prose_self_exemption_and_positive_focused_control(
    tmp_path: Path,
) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, ws, _, h = _host(tmp_path)
    wl_prose = ws.create(
        alice,
        {
            "name": "ProseList",
            "kind": "issuers",
            "items": ["dealer desk chatter flags covenant headroom squeeze"],
            "shared": False,
        },
        now=NOW,
    )
    wl_mixed = ws.create(
        alice,
        {
            "name": "MixedList",
            "kind": "issuers",
            "items": ["Northbridge Holdings Ltd", "ungrounded private prose item"],
            "shared": False,
        },
        now=NOW,
    )
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _seed_ven(
            db,
            "Northbridge confidential call",
            "dealer desk chatter flags covenant headroom squeeze",
        )
        _seed_issuer(db, "Northbridge Holdings Ltd", ["Northbridge"])
        for label, scope_kind, scope_ref in (
            ("pub", "public_issuer", "dealer desk chatter flags covenant headroom squeeze"),
            ("wl", "private_watchlist", wl_prose["id"]),
        ):
            net = _empty_net()
            form = _focused(f"B-{label}", scope_kind, scope_ref, allow_web_search=True)
            res = _run_ws(db, h, _guard(tmp_path, label), form, net)
            assert res["lanes_status"]["web_search"] == "blocked_leak_guard" and net.requests == []

        # Positive focused web_search control: grounded issuer sent; ungrounded item omitted.
        hit = {
            "title": "Northbridge refi",
            "url": "https://pub.ex/nb",
            "description": "Public update",
            "age": "2026-12-04",
        }
        net_ws = FakeNet(
            handler=lambda _h, _p: net_ok(
                json.dumps({"web": {"results": [hit]}}).encode(), "application/json"
            )
        )
        b_ok, _ = _queue(
            h,
            alice,
            {
                "name": "PositiveFocused",
                "mode": "focused",
                "scope_kind": "private_watchlist",
                "scope_ref": wl_mixed["id"],
                "allow_web_search": True,
            },
        )
        mdl_ok = fakes.FakeModel([fakes.ok(_b_json("NB", "Update.", ["web:1"]))])
        _run_q(db, mdl_ok, _guard(tmp_path, "pos"), h, _ws_client(net_ws))
        run_ok = _api(h, alice, "GET", f"/api/briefings/{b_ok}").body["runs"][0]["result"]
        assert run_ok["lanes_status"]["web_search"] == "searched" and len(net_ws.requests) == 1
        req_qs = net_ws.requests[0][1]
        assert quote_plus("Northbridge Holdings Ltd") in req_qs
        assert "ungrounded" not in req_qs and "MixedList" not in req_qs
        assert "Selected public issuers" in mdl_ok.requests[0].messages[1].text


def test_finding2_fail_closed_stores_and_private_names_prompt_screening(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, ws, pf, h = _host(tmp_path, run_owner_lookup={"run-sec": 1}.get)
    wl = ws.create(
        alice,
        {"name": "TopSecretWLName", "kind": "issuers", "items": ["Acme"], "shared": False},
        now=NOW,
    )
    pf.save(rp.Portfolio("apex-ss", "Apex Special Sits Fund", "custom", NOW.date(), NOW, (), ()))

    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _seed_pub(db, "Acme refi", "Update")
        pf_form = _focused("FundBrief", "private_fund", "run-sec:ApexPrivateFund")
        assert _api(h, alice, "POST", "/api/briefings", pf_form).status == 200
        for label, bad_topic in (
            ("pf_name", "Apex Special Sits Fund"),
            ("pf_ref", "ApexPrivateFund"),
            ("wl_name", "TopSecretWLName"),
        ):
            net = _empty_net()
            form = _focused(f"Q-{label}", topic_query=bad_topic, allow_web_search=True)
            res = _run_ws(db, h, _guard(tmp_path, label), form, net)
            assert res["lanes_status"]["web_search"] == "blocked_leak_guard" and net.requests == []

        _queue(
            h,
            alice,
            _focused(
                "PromptScreen", "private_watchlist", wl["id"], topic_query="Acme TopSecretWLName"
            ),
        )
        _seed_pub(db, "Acme note", "TopSecretWLName mention")
        mdl_p = fakes.FakeModel([fakes.ok(_b_json("OK", "Acme covered.", []))])
        _run_q(db, mdl_p, _guard(tmp_path, "ps"), h)
        assert "topic_query" not in json.loads(mdl_p.requests[0].messages[1].text.splitlines()[1])

        class BrokenWL(WatchlistStore):
            def list_for(self, account: Account) -> list[dict[str, Any]]:
                raise watchlists.WatchlistError("locked")

        class BrokenPF(rp.Store):
            def load(self, key: str) -> rp.Portfolio:
                raise rp.StoreError("corrupt")

        orig_wl, orig_pf = h.scope_provider._wl, h.scope_provider._pf
        try:
            for tag, attr, broken, topic in (
                ("bw", "_wl", BrokenWL(tmp_path / "accts"), "TopSecretWLName"),
                ("bp", "_pf", BrokenPF(tmp_path / "pf"), "Apex Special Sits Fund"),
            ):
                setattr(h.scope_provider, attr, broken)
                net_err = _empty_net()
                form_err = _focused(f"FC-{tag}", topic_query=topic, allow_web_search=True)
                r_err = _run_ws(db, h, _guard(tmp_path, tag), form_err, net_err)
                assert r_err["lanes_status"]["web_search"] == "blocked_leak_guard"
                assert net_err.requests == []
                setattr(h.scope_provider, attr, orig_wl if attr == "_wl" else orig_pf)
        finally:
            h.scope_provider._wl, h.scope_provider._pf = orig_wl, orig_pf


def test_finding3_tx2_live_principal_and_recovered_status_preserved(tmp_path: Path) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob")
    bob_dis = _acct(2, "reader", "Bob", disabled=True)
    for mode in ("deleted", "disabled"):
        sub = tmp_path / mode
        sig, _, _, h = _host(sub)
        with closing(store.open_db(sig)) as db:
            ai_ledger.set_cap(db, CAP, NOW)
            _, st_id = _seed_ven(db, "Vendor Bond", "EXCERPT_OK")
            bid, _ = _queue(
                h,
                alice,
                {"name": "S", "mode": "focused", "visibility": "shared", "scope_kind": "desk_all"},
            )
            rid = int(_api(h, bob, "POST", f"/api/briefings/{bid}/run").body["id"])
            revoked = [False]

            def lookup(
                name: str, rev: list[bool] = revoked, m: str = mode
            ) -> briefings.ScopePrincipal | None:
                if name == "Bob" and rev[0]:
                    return None if m == "deleted" else _principal(bob_dis)
                return _principal(bob if name == "Bob" else alice)

            def in_flight(
                _req: object, rev: list[bool] = revoked, s: int = st_id
            ) -> fakes.AdapterReply:
                rev[0] = True
                return fakes.ok(_b_json("NO_SAVE", "LEAK", [f"story:{s}"]))

            with store._write_transaction(db):
                db.execute("DELETE FROM briefing_runs WHERE id != ?", (rid,))
            res = ai_briefing.run_queued(
                db,
                fakes.FakeModel(answer=in_flight),
                _guard(sub),
                NOW,
                principal_lookup=lookup,
                scope_provider=h.scope_provider,
            )
            row = db.execute(
                "SELECT status, result_json, error_code FROM briefing_runs WHERE id=?", (rid,)
            ).fetchone()
            assert res[0].status == "cancelled_auth_revoked"
            assert tuple(row) == ("cancelled_auth_revoked", None, "AUTH_REVOKED")
            assert db.execute("SELECT COUNT(*) FROM briefing_run_vendor_refs").fetchone()[0] == 0

    rec_dir = tmp_path / "rec"
    sig, _, _, h = _host(rec_dir)
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        _, st_id = _seed_ven(db, "Vendor Bond", "EXCERPT_OK")
        _, rid = _queue(h, alice, {"name": "R", "mode": "focused", "scope_kind": "desk_all"})

        def mark_interrupted(_req: object) -> fakes.AdapterReply:
            with closing(store.open_db(sig)) as db2, store._write_transaction(db2):
                db2.execute(
                    "UPDATE briefing_runs SET status='failed_interrupted',"
                    " error_code='INTERRUPTED_BEFORE_SETTLEMENT' WHERE id=?",
                    (rid,),
                )
            return fakes.ok(_b_json("H", "B", [f"story:{st_id}"]))

        res = _run_q(db, fakes.FakeModel(answer=mark_interrupted), _guard(rec_dir), h)
        row = db.execute(
            "SELECT status, result_json, error_code FROM briefing_runs WHERE id=?", (rid,)
        ).fetchone()
        assert res[0].status == "failed_interrupted"
        assert tuple(row) == ("failed_interrupted", None, "INTERRUPTED_BEFORE_SETTLEMENT")
        assert db.execute("SELECT COUNT(*) FROM briefing_run_vendor_refs").fetchone()[0] == 0


def test_finding4_prepare_context_enforces_unshare_and_disabled_for_desk_all_and_market(
    tmp_path: Path,
) -> None:
    alice, bob = _acct(1, "analyst", "Alice"), _acct(2, "reader", "Bob")
    bob_dis = _acct(2, "reader", "Bob", disabled=True)
    for case, scope in (("unshare", ("desk_all", "")), ("disable", ("market", "High Yield Bonds"))):
        sub = tmp_path / case
        sig, _, _, h = _host(sub)
        with closing(store.open_db(sig)) as db:
            ai_ledger.set_cap(db, CAP, NOW)
            _seed_pub(db, "Pub bond", "Sum")
            bid = int(
                _api(
                    h, alice, "POST", "/api/briefings", _focused("S", *scope, visibility="shared")
                ).body["id"]
            )
            _api(h, bob, "POST", f"/api/briefings/{bid}/run")
            claim = ai_briefing.claim_next_run(
                db, NOW, lambda _n: _principal(bob), h.scope_provider
            )
            assert isinstance(claim, ai_ledger.BriefingClaim)
            if case == "unshare":
                briefings.set_sharing(
                    db, _principal(alice), bid, shared=False, scope_provider=h.scope_provider
                )
                lk: ai_briefing.PrincipalLookup = lambda _n: _principal(bob)
            else:
                lk = lambda _n: _principal(bob_dis)
            mdl = fakes.FakeModel([fakes.ok(_b_json("Wasted", "Spend", []))])
            runner = ai_briefing._Runner(
                mdl, _guard(sub), NOW, lk, h.scope_provider, None, lambda: "deadbeef"
            )
            res, _ = ai_briefing._execute_claim(db, claim, runner)
            assert res.status == "cancelled_auth_revoked" and mdl.requests == []
            assert db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0


def test_finding5_and_6_leak_guard_markers_and_url_stripping(tmp_path: Path) -> None:
    for bad in (
        "MNPI_update",
        "LOR_deal",
        "Debtdomain_room",
        "Private_investor",
        "desk_is_private",
        "Private%E2%80%8Binvestor",
    ):
        assert leak_guard.check_outbound_text(bad) == "blocked_private_marker"
    assert leak_guard.check_outbound_text("L'Oréal Paris") is None
    assert leak_guard.check_outbound_text("Taylor Swift") is None

    alice = _acct(1, "analyst", "Alice")
    sig, _, _, h = _host(tmp_path)
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        with store._write_transaction(db):
            fl = store.insert_source(
                db, "SEC EDGAR", "filing", "https://www.sec.gov/edgar/nb", "Alice"
            )
        store.set_source_state(db, fl, "approved")
        store.add_story(
            db,
            fl,
            Entry(
                "Northbridge: 8-K, Current report",
                "https://www.sec.gov/8k",
                NOW,
                "SUPPRESSED_FILING",
                category="8-K",
            ),
            NOW,
        )
        st_f = int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])
        bid, _ = _queue(h, alice, {"name": "San", "mode": "focused", "scope_kind": "desk_all"})
        bad_txt = (
            "Northbridge Ltd. vbscript:msgbox(1) Evil.example EVIL.COM evil.ai"
            " [click](https://evil.example) EBITDA EUR 1.5m vs U.S. peers."
        )
        mdl = fakes.FakeModel([fakes.ok(_b_json("Clean Head", bad_txt, [f"story:{st_f}"]))])
        _run_q(db, mdl, _guard(tmp_path), h)
        assert "https://www.sec.gov/8k" not in mdl.requests[0].messages[1].text
        res = _api(h, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
        assert res["citations"][0]["link"] == "https://www.sec.gov/8k"
        assert res["summary"] == "Northbridge Ltd. click EBITDA EUR 1.5m vs U.S. peers."


def test_lows_uncited_refs_and_four_boundary_ai1_ex0(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig, _, _, h = _host(tmp_path)
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        sid_v, st_v = _seed_ven(
            db, "Acme Vendor Title", "STALE_VENDOR_EXCERPT_BYTE", policy=(1, 0), mins=2
        )
        t2_min = (NOW - timedelta(minutes=2)).isoformat()
        with store._write_transaction(db):
            db.execute(
                "INSERT INTO story_ai(story_id,outcome,why,signal,tags,kind,stage,moves,"
                "config_id,written_at,month,used_vendor_excerpt)"
                " VALUES(?,'written','EXCERPT_WHY_BYTE',2,'[\"Telecoms\"]','news',"
                "NULL,'[]',?,?,?,1)",
                (st_v, CFG, t2_min, "2026-12"),
            )
            st_v2 = store.fresh_id(db, "stories")
            db.execute(
                "INSERT INTO stories(id,source_id,title,link,link_key,title_key,published_at,"
                "fetched_at,summary,display_only_url,fetch_eligible)"
                " VALUES(?,?,?,'',?,?,?,?,?,?,0)",
                (
                    st_v2,
                    sid_v,
                    "Acme Second Vendor Title",
                    "urn:v:2",
                    "acme second",
                    t2_min,
                    t2_min,
                    "STALE_EXCERPT_PASS_BYTE",
                    "https://app.creditsights.com/doc/2",
                ),
            )
        st_p = _seed_pub(db, "Acme Pub Title", "Pub sum", mins=2)

        mdl_pass = fakes.FakeModel(
            answer=lambda req: fakes.ok(
                fakes.labels_reply(
                    [
                        fakes.label(int(json.loads(ln)["id"]))
                        for ln in req.messages[1].text.splitlines()[2:-1]
                    ]
                )
            )
        )
        ai_pass.run(db, mdl_pass, _guard(tmp_path, "p"), NOW)
        pass_dump = json.dumps([r.messages[1].text for r in mdl_pass.requests])
        assert "STALE_EXCERPT_PASS_BYTE" not in pass_dump

        # Run briefing while sid_v has ai=1, ex=0 -> title kept, stale summary/why masked.
        _queue(h, alice, {"name": "Ex0Br", "mode": "focused", "scope_kind": "desk_all"})
        mdl_ex0 = fakes.FakeModel([fakes.ok(_b_json("Ex0", "Metadata only.", [f"story:{st_v}"]))])
        _run_q(db, mdl_ex0, _guard(tmp_path, "ex0"), h)
        ex0_prompt = mdl_ex0.requests[0].messages[1].text
        assert "Acme Vendor Title" in ex0_prompt
        for leaked in ("STALE_VENDOR_EXCERPT_BYTE", "EXCERPT_WHY_BYTE", "STALE_EXCERPT_PASS_BYTE"):
            assert leaked not in ex0_prompt

        spec = digests.spec_from_form(
            db,
            "Alice",
            digests.Form("D", ["All stories"], "Daily, 07:00 UTC", "Up to 3 points", ""),
        )
        did = digests.create(db, "Alice", spec, NOW - timedelta(days=1))
        mdl_dig = fakes.FakeModel(
            [fakes.ok(json.dumps({"points": [{"lead": "L", "body": "B", "stories": [str(st_p)]}]}))]
        )
        run_dig = digests.run_now(
            db, "Alice", did, NOW, ai_digest.Writer(db, mdl_dig, _guard(tmp_path, "d"), NOW)
        )
        assert run_dig.outcome == "written" and len(mdl_dig.requests) == 1
        captured = mdl_dig.requests[0].messages[1].text
        assert "Acme Pub Title" in captured
        for omitted in ("STALE_VENDOR_EXCERPT_BYTE", "EXCERPT_WHY_BYTE", "STALE_EXCERPT_PASS_BYTE"):
            assert omitted not in captured
        assert cpos._query_signal_fts(db, ["STALE_VENDOR_EXCERPT_BYTE"], "2026-12-06", 20) == []
        assert cpos._query_signal_like(db, ["STALE_VENDOR_EXCERPT_BYTE"], "2026-12-06", 20) == []

        store.set_source_policy(db, sid_v, shared_excerpt_permitted=True)
        bid, _ = _queue(h, alice, {"name": "Uncited", "mode": "focused", "scope_kind": "desk_all"})
        mdl_br = fakes.FakeModel(
            [fakes.ok(_b_json("PubOnly", "Only cited pub.", [f"story:{st_p}"]))]
        )
        _run_q(db, mdl_br, _guard(tmp_path, "b"), h)
        assert (
            db.execute("SELECT source_id FROM briefing_run_vendor_refs").fetchall()[0][0] == sid_v
        )
        store.set_source_policy(db, sid_v, shared_excerpt_permitted=False)
        assert _api(h, alice, "GET", f"/api/briefings/{bid}").body["runs"][0]["withheld"] is True


def test_lows_claim_race_past_five_lost_races(tmp_path: Path) -> None:
    alice = _acct(1, "analyst", "Alice")
    sig_r, _, _, h_r = _host(tmp_path / "race")
    p_alice = _principal(alice)
    with closing(store.open_db(sig_r)) as db:
        bid_r = int(
            _api(
                h_r,
                alice,
                "POST",
                "/api/briefings",
                {"name": "Race", "mode": "focused", "scope_kind": "desk_all"},
            ).body["id"]
        )
        for i in range(7):
            briefings.queue_run(db, p_alice, bid_r, NOW + timedelta(seconds=i), h_r.scope_provider)
    step_gate, step_done = threading.Semaphore(0), threading.Semaphore(0)
    w2_res: list[object] = []

    def stepped(_n: str) -> briefings.ScopePrincipal:
        step_done.release()
        step_gate.acquire(timeout=5.0)
        return p_alice

    def worker2() -> None:
        with closing(store.open_db(sig_r)) as conn:
            w2_res.append(ai_briefing.claim_next_run(conn, NOW, stepped, h_r.scope_provider))

    t2 = threading.Thread(target=worker2)
    t2.start()
    with closing(store.open_db(sig_r)) as conn1:
        for _ in range(5):
            step_done.acquire(timeout=5.0)
            ai_briefing.claim_next_run(conn1, NOW, lambda _n: p_alice, h_r.scope_provider)
            step_gate.release()
        step_done.acquire(timeout=5.0)
        step_gate.release()
    t2.join(timeout=5.0)
    assert isinstance(w2_res[0], ai_ledger.BriefingClaim) and w2_res[0].run_id == 6
