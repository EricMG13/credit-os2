"""Tests for Wave 6 PR 6A-1: completeness chips, portfolios/watchlists, and Evidence Hub."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import make_account
from rv_book_workbook import build_rv_book

from deploy_workflow import http_base
from deploy_workflow import reference_portfolios as rp
from deploy_workflow.accounts import sessions, store
from deploy_workflow.accounts import watchlists as wl
from deploy_workflow.credit_os.source import sections_of
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout, ensure_layout
from deploy_workflow.run_start import reference_portfolio
from react_frontend import Server, _library_index, library, make_server, market
from react_frontend.coverage_engine import authz, live_builder
from react_frontend.coverage_engine import signal_projection as sp

NOW, SHA = datetime(2026, 12, 5, 12, tzinfo=UTC), tuple(c * 64 for c in "abcd")
CSP = "connect-src 'none'"
HTML = f'<html><head><meta http-equiv="Content-Security-Policy" content="{CSP}"></head></html>'
EP, EV_EP = "/connected/library", "/connected/library/evidence"


@contextmanager
def _serve(root: Path, web: Path, **kw: Any) -> Iterator[Server]:
    with make_server(root, web=web, environ={}, **kw) as srv:
        th = threading.Thread(target=srv.serve_forever)
        th.start()
        try:
            yield srv
        finally:
            srv.shutdown()
            th.join()


def _req(srv: Server, m: str, path: str, **h: Any) -> tuple[int, Any, dict[str, str]]:
    host = f"127.0.0.1:{srv.server_address[1]}"
    with closing(HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)) as conn:
        conn.putrequest(m, path, skip_host=True, skip_accept_encoding=True)
        hdrs = {"Host": host, **({"Content-Length": "0"} if m != "GET" else {})}
        if (org := h.get("origin", f"http://{host}" if m != "GET" else None)) is not None:
            hdrs["Origin"] = org
        if h.get("site"):
            hdrs["Sec-Fetch-Site"] = h["site"]
        if h.get("token"):
            hdrs["Cookie"] = f"credit_os_session={h['token']}"
        for k, v in hdrs.items():
            conn.putheader(k, v)
        conn.endheaders()
        rep = conn.getresponse()
        raw, rh = rep.read(), {k.lower(): v for k, v in rep.getheaders()}
        return rep.status, (json.loads(raw.decode()) if raw else {}), rh


def _mint(accounts_dir: Path) -> tuple[dict[str, tuple[int, str]], store.Account, store.Account]:
    now, out = datetime.now(UTC), {}
    with closing(store.open_db(accounts_dir)) as db:
        for oid, role in (("a", "analyst"), ("b", "analyst"), ("adm", "admin"), ("dis", "reader")):
            acct = make_account(
                db,
                oid,
                f"{oid}@x.org",
                role,
                now=now,
                tenant_id="t",
                object_id=oid,
                given_name=oid,
                family_name="U",
            )
            tok = sessions.mint_session(db, acct.id, now=now)
            if oid == "dis":
                store.disable_account(db, acct.id)
            out[oid] = (acct.id, tok)
        acct_a = store.account_by_id(db, out["a"][0])
        acct_dis = store.account_by_id(db, out["dis"][0])
    assert acct_a is not None and acct_dis is not None
    return out, acct_a, acct_dis


def _doc(name: str, i: int, dt: str = "", rb: str = "", p: str = "") -> dict[str, Any]:
    d: dict[str, Any] = {"name": name, "sha256": SHA[i], "type": name.rsplit(".", 1)[-1]}
    o = {"provider": p} if p else None
    return d | {"documentDate": dt or None, "readBy": rb.split(",") if rb else [], "origin": o}


def _desk(root: Path, tmp: Path) -> market.Desk:
    desk = market.Desk(root)
    desk.configure(market.Options(str(build_rv_book(tmp / "book.xlsx")), 60, True))
    desk.refresh_due()
    return desk


def _publish(root: Path, *, owner_a: int | None = None, dup_ridge: bool = False) -> Layout:
    layout, md = ensure_layout(root), "## Findings\n### Bottom line\nOk.\n"
    h, bad = hashlib.sha256(md.encode()).hexdigest(), [_doc("../e.pdf", 2), _doc("/etc/passwd", 3)]
    d_r = _doc("Ridge_10Q_2026.pdf", 0, "2026-11-01", "CP-1,CP-4A", "SEC EDGAR")
    ev_r = {"sources": [d_r], "unused": [_doc("InvestorDeck.pptx", 1)], "unrecorded": bad}
    ev_w = {"sources": [_doc("Wh_Q3.xlsx", 2, "2026-10-30", "CP-1B")], "unused": []}
    ev_w["unrecorded"] = []
    m_r = {k: {"outputs": [v], "default": v} for k, v in (("CP-2", "o2"), ("CP-4A", "o4"))}
    m_w = {"CP-1B": {"outputs": ["o1b"], "default": "o1b"}}

    def r(s: str, pw: str, sc: str, ev: Any, **kw: Any) -> dict[str, Any]:
        b = {"folder": f"run-{s}", "issuerKey": f"{s}-key", "pathway": pw}
        return {**b, "assessmentScope": sc, "evidence": ev, **kw}

    cs, eu, wh = "credit_snapshot", "earnings_update", "CP-2G: no `scale` over thousands"
    all_runs = {
        "k-ridge": r("ridge", cs, "standard", ev_r, publicationVerified=True, modules=m_r),
        "k-wh": r(
            "wh", eu, "partial", ev_w, publicationVerified=True, modules=m_w, forecastWithheld=wh
        ),
        "k-unv": r("unv", cs, "unverified", {}, publicationVerified=False, modules={}),
        "k-night": r("night", cs, "standard", {}, publicationVerified=True, modules={}),
    }
    if dup_ridge:
        all_runs["k-ridge-dup"] = {**all_runs["k-ridge"]}
    mods = (("o2", "CP-2", "k-ridge"), ("o4", "CP-4A", "k-ridge"), ("o1b", "CP-1B", "k-wh"))
    outs = {k: {"id": k, "module": m, "run": rn, "sha256": h} for k, m, rn in mods}
    cats = (
        ("run-ridge", "Kestrel Ridge Finco Inc", "2026-11-20"),
        ("run-wh", "Withheld Co", "2026-11-18"),
        ("run-unv", "Unverified Co", "2026-11-15"),
        ("run-night", "Nightquay Group plc", "2026-11-14"),
    )
    ws = {"runs": all_runs, "outputs": outs, "handoffs": {h: sections_of(md)}}
    ws["models"] = [{"runFolder": "run-ridge", "source": "CP-1"}]
    lib = layout.engine / "library"
    lib.mkdir(parents=True, exist_ok=True)
    cat = [{"id": f, "name": n, "date": d} for f, n, d in cats]
    snap = {"catalogue": {"real": cat}, "workspace": ws, "chips": {}, "activity": {}}
    (lib / "data.js").write_text(f"window.CREDIT_OS_DATA={json.dumps(snap)};", encoding="utf-8")
    if owner_a is not None:
        runs.save(
            layout,
            runs.Record(
                "run-ridge", cs, "run-ridge", "finished", NOW.isoformat(), account_id=owner_a
            ),
        )
    return layout


def test_completeness_chips_signal_pin_and_corrupt_signal_db(tmp_path: Path) -> None:
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as rdir:
        root = Path(rdir)
        layout, desk = _publish(root), _desk(tmp_path / "desk", tmp_path)
        lnk = {"library_key": "night-key", "name": "Kestrel Point Holdco LLC", "cik": ""}
        pub = sp.SignalProjectionPublisher(root)
        pub.publish_candidate(1, {"news": {"ridge-key": {"count7d": 3}}, "identities": [lnk]})
        (root / "signal").mkdir()
        (root / "signal" / "signal.db").write_bytes(b"not a sqlite database" * 20)
        with closing(sp.SignalProjectionReader()) as rdr:
            t0 = time.monotonic()
            ctx = library.LibraryContext(market_desk=desk, signal_root=root, signal_reader=rdr)
            body = _library_index(layout, library_ctx=ctx).body
            assert (time.monotonic() - t0) < 0.250
        comp = body["completeness"]
        assert body["rv"]["desk"] == "configured"
        assert not any(c in json.dumps(comp) for c in ("CP-1", "CP-2G", "CP-4"))
        want = list(zip("RFCMS", ("Delivered", "available", "available", "available", "available")))
        rk, wk = comp["ridge-key"], comp["wh-key"]
        assert [(k, rk[k]["state"]) for k in "RFCMS"] == want
        assert rk["R"]["pathway"] == "credit_snapshot" and rk["S"]["count7d"] == 3
        assert wk["R"]["state"] == "Partial" and wk["F"]["withheld"]
        assert "scale" in wk["F"]["reason"] and wk["S"]["count7d"] == 0
        assert comp["unv-key"]["R"]["state"] == "Unverified"
        assert comp["night-key"]["M"]["state"] == "available"

        proj_p = root / "_engine" / "coverage_signal_projection.json"
        proj_p.unlink()
        (root / "signal" / "signal.db").unlink()
        gate = threading.Event()
        with closing(sp.SignalProjectionReader()) as fresh:
            ctx2 = library.LibraryContext(market_desk=desk, signal_root=root, signal_reader=fresh)
            out = _library_index(layout, library_ctx=ctx2).body
            assert out["signalState"] == "unavailable" and out["rv"]["desk"] == "configured"
            assert out["completeness"]["night-key"]["M"]["state"] == "available"
            assert out["completeness"]["ridge-key"]["S"]["state"] == "unavailable"
            assert not (root / "signal" / "signal.db").exists()
            t1 = time.monotonic()
            try:
                res = fresh.read(proj_p, enabled=True, reader_fn=lambda _: gate.wait(0.5))
                assert (time.monotonic() - t1) < 0.35 and res.state == "locked"
            finally:
                gate.set()

        null_p = sp.SignalProjection(1, NOW.isoformat(), {"wh-key": {"count7d": None}}, (), 0)
        n_sig = sp.ProjectionReadResult("ok", null_p, 0.0, "gen:1")
        reps = {"wh-key": ("k-wh", {"folder": "run-wh", "pathway": "earnings_update"}, None)}
        cm = library._completeness_map({}, {}, reps, (set(), n_sig), False)
        assert cm["wh-key"]["S"]["count7d"] == 0 and cm["wh-key"]["S"]["state"] == "absent"


def _check_http_authz_and_evidence(srv: Server, tok_a: str, tok_dis: str, root: Path) -> None:
    for m, kw in (("GET", {}), ("POST", {}), ("GET", {"token": tok_dis})):
        assert _req(srv, m, EV_EP, **kw)[0] == 401
    ev_o = "https://evil.example"
    for m, k, v in (("POST", "origin", ev_o), ("GET", "site", "cross-site")):
        assert _req(srv, m, EV_EP, token=tok_a, **{k: v})[0] == 403
    for m in ("POST", "DELETE"):
        st, err, hdr = _req(srv, m, EV_EP, token=tok_a)
        alw = hdr.get("allow", "")
        assert st == 405 and "GET" in alw and err.get("error") == "method_not_allowed"
    st_ev, ev, _ = _req(srv, "GET", EV_EP, token=tok_a)
    assert st_ev == 200 and ev["totalCount"] == 3 and str(root) not in json.dumps(ev)
    want_docs = {"Ridge_10Q_2026.pdf", "InvestorDeck.pptx", "Wh_Q3.xlsx"}
    assert {d["documentName"] for d in ev["documents"]} == want_docs
    ridge = next(d for d in ev["documents"] if d["documentName"] == "Ridge_10Q_2026.pdf")
    assert ridge["source"] == "SEC EDGAR" and ridge["evidenceUrl"] == "/report/run-ridge#evidence"
    for q, cnt in (("?source=SEC%20EDGAR", 1), ("?q=pptx", 1)):
        st_q, body_q, _ = _req(srv, "GET", f"{EV_EP}{q}", token=tok_a)
        assert st_q == 200 and body_q["totalCount"] == cnt
    for q in ("?runFolder=../bad", "?bogus=1", "?q=%FF"):
        assert _req(srv, "GET", f"{EV_EP}{q}", token=tok_a)[0] == 400


def test_portfolios_watchlists_evidence_hub_and_authz_via_http(tmp_path: Path) -> None:
    web, accounts = tmp_path / "web", tmp_path / "accounts"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(HTML, encoding="utf-8")
    with TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as rdir:
        root, (users, acct_a, acct_dis) = Path(rdir), _mint(accounts)
        (id_a, tok_a), (_, tok_b) = users["a"], users["b"]
        (_, tok_adm), (_, tok_dis) = users["adm"], users["dis"]
        layout = ensure_layout(root)
        with pytest.raises(http_base.Reply) as exc:
            library.check_principal(authz.Principal(acct_dis, "account"))
        assert exc.value.status == 403
        ws = wl.WatchlistStore(accounts)
        for nm, knd, it, sh in (
            ("A Private", "issuers", ["ridge-key"], False),
            ("Desk Shared", "issuers", ["wh-key"], True),
            ("Tranche Shared", "instruments", ["SYN01884PBNZ"], True),
        ):
            ws.create(acct_a, {"name": nm, "kind": knd, "items": it, "shared": sh}, now=NOW)

        with (
            closing(_desk(layout.root, tmp_path)) as desk,
            _serve(root, web, sign_in=True, accounts_dir=accounts) as srv,
        ):
            _publish(root, owner_a=id_a, dup_ridge=True)
            bor, dt = "Totally Different Borrower Name", NOW.date()
            pos = (rp.Position(2, bor, "loan", identifier="SYN01884PBNZ"),)
            p_clo = rp.Portfolio("clo", "CLO portfolio", "clo", dt, NOW, (), pos)
            p_run = rp.Portfolio("custom", "Analyst A Fund", "custom", dt, NOW, (), pos)
            rp.Store(reference_portfolio.standing_root(layout)).save(p_clo)
            reference_portfolio.run_store(layout, "run-ridge").save(p_run)
            _check_http_authz_and_evidence(srv, tok_a, tok_dis, root)

            toks = (("a", tok_a), ("b", tok_b), ("adm", tok_adm))
            libs = {k: _req(srv, "GET", EP, token=t)[1] for k, t in toks}
            assert {w["name"] for w in libs["a"]["watchlists"]} == {
                "A Private",
                "Desk Shared",
                "Tranche Shared",
            }
            for k in ("b", "adm"):
                assert {w["name"] for w in libs[k]["watchlists"]} == {
                    "Desk Shared",
                    "Tranche Shared",
                }
                assert all(p["portfolioScope"] != "run" for p in libs[k]["portfolios"])
            assert next(w for w in libs["b"]["watchlists"] if w["name"] == "Tranche Shared")[
                "issuerKeys"
            ] == ["ridge-key"]
            p_a = [p["name"] for p in libs["a"]["portfolios"] if p["portfolioScope"] == "run"]
            assert p_a == ["Analyst A Fund"]
            with closing(sp.SignalProjectionReader()) as rdr:
                deps = live_builder.LiveDeps(layout, desk, root, ws, False)
                pr = authz.Principal(acct_a, "account")
                univ = live_builder.build_live_universe(deps, pr, rdr)
            clo = next(p for p in libs["b"]["portfolios"] if p["key"] == "clo")
            mem = univ["portfolioMembers"][("standing", "", "clo")]
            assert clo["issuerKeys"] == mem == ["ridge-key"]

        with _serve(root, web, read_only=True) as prev_srv:
            _publish(root, owner_a=id_a)
            st_p, lib_p, _ = _req(prev_srv, "GET", EP)
            assert st_p == 200 and lib_p["portfolios"] == [] and lib_p["watchlists"] == []
            assert lib_p["completeness"]["ridge-key"]["R"]["state"] == "Test preview"
