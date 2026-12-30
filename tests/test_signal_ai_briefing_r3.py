"""Causal regression tests for S1.5 Round-3 root-cause fixes."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from typing import Any

import pytest
import signal_ai_fakes as fakes
import test_signal_ai_briefing_r2 as r2
from signal_app import PAGE, short_folder, start_serving
from test_cpdr_websearch import TAVILY_KEY, FakePostNet
from test_weblookup import FakeTime
from test_weblookup import ok as net_ok

from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts.store import Account
from deploy_workflow.accounts.watchlists import FILE as WL_FILE
from deploy_workflow.research.weblookup import Runtime
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.run_start import reference_portfolio
from deploy_workflow.signal import ai_briefing, ai_call, ai_ledger, briefing_prep, briefings, store
from react_frontend import make_server
from react_frontend.signal_host import SignalHost

NOW, CAP = r2.NOW, r2.CAP


def _pf(key: str, name: str, kind: rp.Kind, borrower: str | None = None) -> rp.Portfolio:
    pos = (rp.Position(1, borrower=borrower),) if borrower else ()
    return rp.Portfolio(key, name, kind, NOW.date(), NOW, (), pos)


def _foc(name: str, kind: str, ref: str, **kw: Any) -> dict[str, Any]:
    return {"name": name, "mode": "focused", "scope_kind": kind, "scope_ref": ref, **kw}


def _ws(
    db: sqlite3.Connection, h: SignalHost, a: Account, guard: ai_call.Guard, f: dict[str, Any]
) -> tuple[str, list[Any]]:
    net = FakePostNet(handler=lambda _h, _p: net_ok(b'{"results":[]}', "application/json"))
    rt = Runtime(
        net.resolver,
        net.connect,
        FakeTime().clock,
        FakeTime().sleep,
        lambda: NOW,
        {SEARCH_API_KEY_ENV: TAVILY_KEY},
        post_connect=net.post_connect,
    )
    bid, _ = r2._queue(h, a, f)
    pa = r2._principal(a)
    ai_briefing.run_queued(
        db,
        fakes.FakeModel(),
        guard,
        NOW,
        principal_lookup=lambda _n: pa,
        scope_provider=h.scope_provider,
        web_search=WebSearchClient(rt, NOW.date()),
    )
    res = r2._api(h, a, "GET", f"/api/briefings/{bid}").body["runs"][0]["result"]
    return str(res["lanes_status"]["web_search"]), net.post_requests


def test_task1_traversal_symlinks_no_fallback_and_local_user(tmp_path: Path) -> None:
    rp.Store(out := tmp_path / "outside_secret").save(_pf("custom", "Out", "custom", "LeakCo"))
    bad = [
        "../../outside_secret:custom",
        f"{out}:custom",
        "..:clo",
        ".:clo",
        "run-1:../x",
        "run-1:..\\x",
        "run-1\n:custom",
        "",
        ":custom",
        "run-1:",
    ]
    assert all(briefings.parse_private_fund_ref(x) is None for x in bad)
    assert briefings.parse_private_fund_ref("run-sec:ApexPrivateFund") == (
        "run-sec",
        "ApexPrivateFund",
    )
    alice = r2._acct(1, "admin", "Alice")
    lp = briefings.ScopePrincipal("Alice", "owner", account=alice, mode="local_user")
    ap = r2._principal(alice)
    sig, ws, pf, h = r2._host(
        tmp_path,
        run_owner_lookup={
            "../../outside_secret": 1,
            f"{out}": 1,
            "..": 1,
            ".": 1,
            "run-missing": 1,
        }.get,
    )
    pf.save(_pf("clo", "StandingCLO", "clo", "StandCo"))
    for x in bad:
        for p in (lp, ap):
            assert (
                not h.scope_provider.can_read(p, "private_fund", x)
                and h.scope_provider.resolve_issuers(p, "private_fund", x) is None
            )
    assert h.scope_provider.resolve_issuers(ap, "private_fund", "run-missing:clo") == ()
    rp.Store(tmp_path / "out_runs" / "run-sym").save(_pf("custom", "Sym", "custom", "SymCo"))
    (pfs_sym := tmp_path / "pf_runs_sym").mkdir()
    (pfs_sym / "runs").symlink_to(tmp_path / "out_runs")
    hs = SignalHost(
        sig,
        environ={},
        watchlist_store=ws,
        portfolio_store=rp.Store(pfs_sym),
        run_owner_lookup={"run-sym": 1}.get,
    )
    assert hs.scope_provider.resolve_issuers(ap, "private_fund", "run-sym:custom") == ()
    with pytest.raises(briefings.ScopeResolutionError):
        hs.scope_provider.resolve_issuers_strict(ap, "private_fund", "run-sym:custom")
    rp.Store(real_pf := tmp_path / "real_pf").save(_pf("clo", "CLO", "clo", "C"))
    rp.Store(real_pf / "runs" / "run-1").save(_pf("custom", "R1", "custom", "R"))
    (sym_root := tmp_path / "sym_pf_root").symlink_to(real_pf)
    hr = SignalHost(
        sig,
        environ={},
        watchlist_store=ws,
        portfolio_store=rp.Store(sym_root),
        run_owner_lookup={"run-1": 1}.get,
    )
    assert hr.scope_provider.resolve_issuers(ap, "private_fund", "run-1:custom") == ()
    with pytest.raises(briefings.ScopeResolutionError):
        hr.scope_provider.resolve_issuers_strict(ap, "private_fund", "run-1:custom")
    with pytest.raises(briefings.ScopeResolutionError):
        hr.scope_provider.can_read(ap, "shared_portfolio", "clo")
    ((web := tmp_path / "web") / "assets").mkdir(parents=True)
    (web / "index.html").write_text(PAGE, encoding="utf-8")
    with short_folder() as base:
        (root := Path(base) / "root").mkdir()
        (laccts := Path(base) / "accts").mkdir(mode=0o700)
        laccts.chmod(0o700)
        with make_server(
            root, web=web, accounts_dir=laccts, local_user="Alice", environ=fakes.environ(tmp_path)
        ) as srv:
            assert srv.signal and srv.signal.loop.principal_lookup
            looked = srv.signal.loop.principal_lookup("Alice")
            assert looked is not None and looked.mode == "local_user"
            reference_portfolio.run_store(srv.scheduler.layout, "run-unowned").save(
                _pf("custom", "LocalFund", "custom", "LocalCo")
            )
            thread = start_serving(srv, daemon=True)
            try:
                port = srv.server_address[1]
                conn = HTTPConnection("127.0.0.1", port, timeout=5)
                body = json.dumps(_foc("LPF", "private_fund", "run-unowned:custom")).encode()
                conn.request(
                    "POST",
                    "/signal/api/briefings",
                    body,
                    {
                        "Host": f"127.0.0.1:{port}",
                        "Origin": f"http://127.0.0.1:{port}",
                        "Content-Type": "application/json",
                        "Content-Length": str(len(body)),
                    },
                )
                assert conn.getresponse().status == 200
                conn.close()
            finally:
                srv.shutdown()
                thread.join(timeout=10)


def test_task2_strip_urls_and_sanitize_output_hardened() -> None:
    keep = [
        "4.5x Debt:EBITDA",
        "Moody's:Ba3",
        "Fitch:Stable",
        "S&P:B+",
        "Acme Co. Ltd. (Inc., U.S., U.K., E.U., e.g., i.e.)",
        "Market data: spreads and [Moody's](Ba3).",
    ]
    assert all(ai_briefing._strip_urls(t) == t for t in keep)
    vecs = [
        "JAVASCRIPT:",
        "JAVASCRIPT:alert(1)",
        "javascript: alert(1)",
        "data:text/html,<h1>x</h1>",
        "https://evil.example",
        "www.evil.com",
        "bank.ca",
        "foo.au",
        "test.ch/path",
        "[click](https://evil.example)",
        "[click](JAVASCRIPT:alert(1))",
        "[click](javascript: alert(1))",
        "[click](evil.tk)",
        "[click](<https://evil.example>)",
        "[click](/internal/leak)",
        "sub.evil.tk",
        "foo_https://evil.tk",
        "foo_javascript:alert(1)",
        "foo_data:text/html,x",
        "foo_www.evil.tk",
        "a//evil.tk",
        "a.ml b.ga c.cf d.gq",
    ]
    bad = [
        "javascript:",
        "data:",
        "://",
        "www.",
        "evil.",
        "bank.ca",
        "foo.au",
        "test.ch",
        ".ml",
        ".ga",
        ".cf",
        ".gq",
        "/internal",
        "[click]",
        ")",
    ]
    for v in vecs:
        low = ai_briefing._strip_urls(f"Check {v} now").lower()
        assert not any(tok in low for tok in bad), (v, low)
    th = {
        "title": "T",
        "summary": "Link foo_javascript:alert(1) [click](JAVASCRIPT:alert(1))",
        "cited_ids": [],
    }
    obj = {
        "nothing_material": False,
        "headline": "Check JAVASCRIPT:alert(1) and 4.5x Debt:EBITDA",
        "summary": "See [click](javascript: alert(1)) and sub.evil.tk and [Moody's](Ba3).",
        "themes": [th],
    }
    out = ai_briefing._sanitize_output(
        json.dumps(obj), {}, {"archive": "searched", "web_search": "disabled"}
    )
    assert (
        out is not None
        and "4.5x Debt:EBITDA" in out["headline"]
        and "[Moody's](Ba3)" in out["summary"]
    )
    assert (
        ")" not in out["themes"][0]["summary"]
        and "javascript:" not in out["themes"][0]["summary"].lower()
    )


def test_list_omits_only_the_briefing_with_an_unavailable_watchlist(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    alice = r2._acct(1, "analyst", "Alice")
    _, ws, _, host = r2._host(tmp_path)
    with closing(host):
        healthy, broken = (
            ws.create(alice, {"name": name, "kind": "issuers", "items": ["Acme"]}, now=NOW)
            for name in ("Healthy", "Broken")
        )
        good_id, _ = r2._queue(host, alice, _foc("Healthy", "private_watchlist", healthy["id"]))
        desk_id, _ = r2._queue(host, alice, _foc("Desk", "desk_all", ""))
        broken_id, _ = r2._queue(host, alice, _foc("Broken", "private_watchlist", broken["id"]))
        get = ws.get

        def get_watchlist(account: Account, watchlist_id: str) -> dict[str, Any]:
            if watchlist_id == broken["id"]:
                raise sqlite3.OperationalError("watchlist read failed")
            return get(account, watchlist_id)

        monkeypatch.setattr(ws, "get", get_watchlist)
        assert r2._api(host, alice, "POST", f"/api/briefings/{broken_id}/run").status == 503
        listing = r2._api(host, alice, "GET", "/api/briefings")
        assert listing.status == 200
        assert [row["id"] for row in listing.body["briefings"]] == [str(desk_id), str(good_id)]
        assert f"Briefing {broken_id} omitted: scope unavailable" in caplog.messages


def test_task3_corrupt_watchlists_503_no_starvation_and_boundaries(tmp_path: Path) -> None:
    alice, bob = r2._acct(1, "analyst", "Alice"), r2._acct(2, "analyst", "Bob")
    pa, pb = r2._principal(alice), r2._principal(bob)
    sig, ws, _, h = r2._host(tmp_path)
    wl = ws.create(
        alice, {"name": "SW", "kind": "issuers", "items": ["Acme"], "shared": True}, now=NOW
    )
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        st = r2._seed_pub(db, "acme-1", "S")
        f_wl = _foc("WL", "shared_watchlist", wl["id"], visibility="shared")
        b_wl = int(r2._api(h, alice, "POST", "/api/briefings", f_wl).body["id"])
        r2._api(h, bob, "POST", f"/api/briefings/{b_wl}/run")
        b_ok, _ = r2._queue(h, bob, _foc("OK", "desk_all", ""))
        (tmp_path / "accts" / WL_FILE).write_bytes(b"not sqlite")
        with pytest.raises(briefings.ScopeResolutionError):
            h.scope_provider.can_read(pb, "shared_watchlist", wl["id"])
        assert h.scope_provider._get_wl(pb, wl["id"], strict=False) is None
        reqs = [
            ("GET", f"/api/briefings/{b_wl}", None),
            ("POST", "/api/briefings", f_wl),
            ("POST", f"/api/briefings/{b_wl}/run", None),
            ("POST", f"/api/briefings/{b_wl}/share", {"shared": False}),
        ]
        assert all(r2._api(h, alice, m, p, d).status == 503 for m, p, d in reqs)
        listing = r2._api(h, bob, "GET", "/api/briefings")
        assert listing.status == 200
        assert [row["id"] for row in listing.body["briefings"]] == [str(b_ok)]
        mdl = fakes.FakeModel([fakes.ok(r2._b_json("OK", "S", [f"story:{st}"]))])
        res = ai_briefing.run_queued(
            db,
            mdl,
            r2._guard(tmp_path, "q"),
            NOW,
            principal_lookup=lambda n: pa if n == "Alice" else pb,
            scope_provider=h.scope_provider,
        )
        assert [(r.briefing_id, r.status, r.error_code) for r in res] == [
            (b_wl, "failed_error", "SCOPE_UNAVAILABLE"),
            (b_ok, "completed", None),
        ]


def test_task3_corrupt_watchlists_post_claim_boundaries(tmp_path: Path) -> None:
    pa = r2._principal(alice := r2._acct(1, "analyst", "Alice"))
    for bnd in ("authorized_run", "verify_entitlements", "persist_success"):
        sig_b, ws_b, _, hb = r2._host(sub := tmp_path / bnd)
        wlb = ws_b.create(
            alice, {"name": "PW", "kind": "issuers", "items": ["Acme"], "shared": False}, now=NOW
        )
        with closing(store.open_db(sig_b)) as db:
            ai_ledger.set_cap(db, CAP, NOW)
            stb = r2._seed_pub(db, f"acme-{bnd}", "B")
            _, rid = r2._queue(hb, alice, _foc("B", "private_watchlist", wlb["id"]))
            mdl_b = fakes.FakeModel([fakes.ok(r2._b_json("H", "B", [f"story:{stb}"]))])
            runner = ai_briefing._Runner(
                mdl_b, r2._guard(sub, bnd), NOW, lambda _n: pa, hb.scope_provider, None, lambda: "n"
            )
            claim = ai_briefing.claim_next_run(db, NOW, lambda _n: pa, hb.scope_provider)
            assert isinstance(claim, ai_ledger.BriefingClaim)
            if bnd == "authorized_run":
                (sub / "accts" / WL_FILE).write_bytes(b"not sqlite")
                res_b, _ = ai_briefing._execute_claim(db, claim, runner)
            else:
                ctx = ai_briefing._prepare_context(db, claim, runner)
                assert isinstance(ctx, ai_briefing.BriefingContext)
                cands = ai_briefing.load_candidates(db, ctx)
                prompt = ai_briefing._prompt(
                    ctx, cands, [], "n", ai_briefing.prompt_metadata(db, ctx, hb.scope_provider)
                )
                adm = ai_briefing._AdmittedEvidence(ai_briefing.admitted_sources(cands), ())
                if bnd == "verify_entitlements":
                    (sub / "accts" / WL_FILE).write_bytes(b"not sqlite")
                    got, _ = ai_briefing._call_model(db, ctx, runner, prompt, adm)
                    assert isinstance(got, ai_briefing.RunResult)
                    res_b = got
                    assert (
                        mdl_b.requests == []
                        and db.execute("SELECT COUNT(*) FROM ai_usage").fetchone()[0] == 0
                    )
                else:
                    ans, _ = ai_briefing._call_model(db, ctx, runner, prompt, adm)
                    assert not isinstance(ans, ai_briefing.RunResult) and ans.text is not None
                    san = ai_briefing._sanitize_output(
                        ans.text,
                        ai_briefing._citation_map(cands, []),
                        {"archive": "searched", "web_search": "disabled"},
                    )
                    assert san is not None
                    (sub / "accts" / WL_FILE).write_bytes(b"not sqlite")
                    res_b = ai_briefing._persist_success(
                        db, ctx, runner, adm, (san, ans.call_id, True)
                    )
            assert res_b.status == "failed_error" and res_b.error_code == "SCOPE_UNAVAILABLE"
            assert tuple(
                db.execute(
                    "SELECT status, result_json, error_code FROM briefing_runs WHERE id=?", (rid,)
                ).fetchone()
            ) == ("failed_error", None, "SCOPE_UNAVAILABLE")


def test_task4_standing_portfolios_excluded_from_private_names(tmp_path: Path) -> None:
    alice = r2._acct(1, "analyst", "Alice")
    sig, _, pf, h = r2._host(tmp_path, run_owner_lookup={"run-1": 1}.get)
    for k, n, kd in (
        ("clo", "CLO Portfolio", "clo"),
        ("lvln", "Senior Loan ETF (LVLN)", "loan_index"),
        ("jnk", "High-yield bond fund (JNK)", "hy_index"),
    ):
        pf.save(_pf(k, n, kd, "Northbridge Holdings Ltd"))
    pf.save(_pf("apex-ss", "Apex Special Sits Fund", "custom"))
    rp.Store(pf.root / "runs" / "run-1").save(_pf("custom", "SecretCLOFund", "custom"))
    names = briefing_prep._portfolio_names(h.scope_provider)
    pub = (
        "clo",
        "lvln",
        "jnk",
        "CLO Portfolio",
        "Senior Loan ETF (LVLN)",
        "High-yield bond fund (JNK)",
    )
    assert all(x not in names for x in pub) and all(
        x in names for x in ("apex-ss", "Apex Special Sits Fund", "SecretCLOFund")
    )
    with closing(store.open_db(sig)) as db:
        ai_ledger.set_cap(db, CAP, NOW)
        r2._seed_issuer(db, "Northbridge Holdings Ltd")
        lane, reqs = _ws(
            db,
            h,
            alice,
            r2._guard(tmp_path, "clo"),
            _foc(
                "CLO",
                "shared_portfolio",
                "clo",
                topic_query="CLO refinancing",
                allow_web_search=True,
            ),
        )
        assert lane == "no usable result" and len(reqs) == 1
        for bad in ("Apex Special Sits Fund", "SecretCLOFund"):
            lane_b, reqs_b = _ws(
                db,
                h,
                alice,
                r2._guard(tmp_path, bad),
                _foc(
                    bad,
                    "public_issuer",
                    "Northbridge Holdings Ltd",
                    topic_query=bad,
                    allow_web_search=True,
                ),
            )
            assert lane_b == "no usable result" and reqs_b == []
