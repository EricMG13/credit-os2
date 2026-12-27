"""HTTP acceptance tests for IQ Slice 2 routes and preflight hooks (Task 2-7c2)."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.accounts import store as acct_store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.iq import chat_store, files, holds, private_warning, spend, topic_keys
from deploy_workflow.iq import skill_prompts as prompts
from deploy_workflow.iq import store as iq_store
from deploy_workflow.signal import issuers as sig_iss
from deploy_workflow.signal import store as sig_store
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_topics

pytest_plugins = ["test_iq_chat_http_wiring"]
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
P, Q, CS = "id:xp", "id:xq", "credit_snapshot"
_SPEND_RE = re.compile(r'"(?:usd|[a-z]+Usd)"\s*:|\$\s*\d|(?i:\bUSD\b)')


@pytest.fixture
def v2_service(iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch) -> Any:
    def start(listen: bool = True, limit: str = "150.00", scripts: Any = None) -> Case:
        monkeypatch.setattr(holds, "worst_case_call", lambda _m: Decimal("1.00"))
        c = iq_service(listen=False)
        iq_store.Store(c.folder)
        sp, aid = spend.Spend(call=lambda _m: Decimal("1.00")), c.sessions["admin"][0].id
        with chat_store.ChatStore(c.folder).write() as db:
            sp.set_budget(db, aid, Decimal(limit), "copilot-luna-xhigh", actor_id=aid, now=NOW)
        return c.serve(scripts=scripts) if listen else c

    return start


def _no_usd(v: Any) -> Any:
    assert not _SPEND_RE.search(json.dumps(v)), v
    return v


def _j(c: Case, ep: str, b: Any = None, want: int = 200, who: str = "admin") -> Any:
    st, res, raw = c.call(*ep.split(" ", 1), b, who=who)
    assert st == want, raw
    return res


def _new(c: Case) -> tuple[str, int]:
    return str((b := _j(c, "POST /sessions", {}, 201))["id"]), int(b["rev"])


def _receipts(c: Case, s: str, *keys: str) -> dict[str, Any]:
    return {
        "readinessReceiptIds": {
            key: _j(c, f"POST {s}/evidence-check", {"issuerKey": key})["readinessReceiptId"]
            for key in keys
        }
    }


def _poll(c: Case, ep: str, n: int = 0) -> dict[str, Any]:
    for _ in range(250):
        b = _j(c, f"GET {ep}")
        done = n and len(b["messages"]) >= n and b["messages"][-1]["state"] == "complete"
        if done or (not n and any(x["state"] != "running" for x in b["chains"])):
            return b
        time.sleep(0.02)
    raise AssertionError("timeout")


def _chk_catalog(c: Case, wl_id: str, sa: str, mp: pytest.MonkeyPatch) -> None:
    ask = _j(c, "GET /skills")["skills"]
    sk = _j(c, "GET /skills?stage=3&q=bull")["skills"][0]
    cn = next(s for s in ask if s["id"] == "check-numbers")
    assert (sk["id"], sk["available"], sk["slice"]) == ("bull-and-bear", False, 3)
    assert _j(c, "GET /skills?stage=0")["skills"][0]["id"] == "set-up-issuer"
    assert not cn["available"] and cn["unavailableReason"] == "Sign-off is switched off."
    assert not any(ch.isdigit() for s in ask for ch in s["id"] + s["name"])
    tp = _j(c, "GET /topics")
    i0, i1 = tp["issuers"][0], tp["issuers"][-1]
    assert (i0["hasRun"], i0["asOf"], i1["asOf"]) == (True, "2025-09-30", None)
    assert (i1["name"], i1["badge"], i1["hasRun"]) == ("Example NR", "No run", False)
    wl_e = {
        "key": f"watchlist:{wl_id}",
        "name": "Core",
        "kind": "issuers",
        "count": 1,
        "memberKeys": [P],
    }
    assert tp["watchlists"][0] == wl_e
    assert next(x for x in tp["issuers"] if x["key"] == Q)["ticker"] == "EXQ"
    assert tp["sectors"] == {"status": "unavailable", "items": []} == tp["industries"]
    assert tp["markets"] == {"available": False, "reason": "market_topics_disabled", "items": []}
    for qs, fld, exp in ("EXQ", "key", [Q]), ("XP%20Alias", "key", [P]):
        assert [x[fld] for x in _j(c, f"GET /topics?q={qs}")["issuers"]] == exp
    assert [x["name"] for x in _j(c, "GET /topics?q=NR%20Alias")["issuers"]] == ["Example NR"]
    by_t = {"sector:Software": (P,), "industry:Tech": (P, Q)}
    cat = topic_keys.Catalogue(("Tech",), ("Software",))
    mem_r = iq_topics.Membership(by_t, (), cat, "ready", False)
    with mp.context() as m:
        m.setattr(iq_topics, "members", lambda *_a: mem_r)
        tp2 = _j(c, "GET /topics")
        s_it = [{"key": "sector:Software", "name": "Software", "count": 1, "memberKeys": [P]}]
        i_it = [{"key": "industry:Tech", "name": "Tech", "count": 2, "memberKeys": [P, Q]}]
        assert tp2["sectors"] == {"status": "ready", "items": s_it}
        assert tp2["industries"] == {"status": "ready", "items": i_it}
        pl = {"skills": ["earnings-refresh"], "topics": [*by_t], "mode": "auto"}
        s = f"/sessions/{sa}"
        files.attach(
            chat_store.ChatStore(c.folder),
            c.folder,
            sa,
            rev=1,
            name="public-source.txt",
            data=b"Published earnings materials.",
            mark="public",
            replaces=None,
            accept_private=False,
            now=NOW,
        )
        pr = _j(c, f"POST {s}/chains/plan", pl | _receipts(c, s, P, Q))
        assert pr["evidenceOutcome"] == "use_files"
    for ep, st in ("/skills?stage=9", 400), ("/skills?stage=%C2%B2", 400), ("/picker", 200):
        _j(c, f"GET {ep}", want=st)
    _j(c, "GET /skills", want=403, who="a")
    _j(c, "GET /topics", want=403, who="reader")
    z = "0" * 32
    for who in ("a", "admin2"):
        _j(c, f"GET /sessions/{sa}/chains", want=404, who=who)
        _j(c, f"GET /sessions/{z}/run-drafts", want=404, who=who)
        for ep in (f"{z}/run-drafts", f"{z}/chains", f"{sa}/run-drafts", f"{sa}/chains"):
            _j(c, f"POST /sessions/{ep}", {"topics": ["nope"], "issuerKey": "nope"}, 404, who=who)
        assert c.raw("POST", f"/sessions/{sa}/chains", b"{", who=who)[0] == 404


def test_catalog_authz_and_drafts(v2_service: Any, monkeypatch: Any, tmp_path: Any) -> None:
    c = v2_service(False)
    with closing(sig_store.open_db(c.layout.root)) as sdb:
        sig_iss.add_issuer(sdb, sig_iss.Form("Example P", ("XP Alias",), library_key=P), "Admin")
        sig_iss.add_issuer(sdb, sig_iss.Form("Example NR", ("NR Alias",)), "Admin")
    with closing(sqlite3.connect(c.layout.engine / "library" / "library.db")) as ldb, ldb:
        q_t = "UPDATE runs SET catalogue_json=json_set(catalogue_json,'$.ticker','EXQ')"
        ldb.execute(f"{q_t} WHERE folder='Q1'")
    item = {"name": "Core", "kind": "issuers", "items": ["Example P"]}
    wl_id = str(WatchlistStore(c.folder).create(c.sessions["admin"][0], item, now=NOW)["id"])
    c.serve()
    (sa, ra), (sb, _) = _new(c), _new(c)
    _chk_catalog(c, wl_id, sa, monkeypatch)
    s_ep, b_ep = f"/sessions/{sa}/run-drafts", f"/sessions/{sb}/run-drafts"
    assert _j(c, f"GET /sessions/{sa}/drafts") == {"drafts": []}
    assert _j(c, f"POST /sessions/{sa}/evidence-check", {"issuerKey": P})["outcome"] == "use_run"
    _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": "custom"}, 400)
    da = _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": CS}, 201)
    db_d = _j(c, f"POST {b_ep}", {"issuerKey": Q, "purpose": CS}, 201)
    assert (da["label"], db_d["label"]) == ("public", "private")
    assert da["deepLink"] == f"/start?issuer=id%3Axp&draft={da['id']}&purpose={CS}"
    with closing(sqlite3.connect(c.layout.engine / "library" / "library.db")) as ldb:
        digs = dict(ldb.execute("SELECT folder, delivery_sha256 FROM runs").fetchall())
    da_g, db_g = digs["P2"], digs["Q1"]
    aa, ab = f"{s_ep}/{da['id']}/attach", f"{b_ep}/{db_d['id']}/attach"
    assert _j(c, f"POST {ab}", {"runId": "Q1", "deliveryDigest": db_g})["returnedRunId"] == "Q1"
    assert _j(c, f"POST {aa}", {"runId": "P2", "deliveryDigest": da_g})["deliveryDigest"] == da_g
    evs = _j(c, f"GET /sessions/{sa}/events?after=0")["events"]
    assert any(e["kind"] == "notice" and e["body"] == "run ready" for e in evs)
    _j(c, f"POST {s_ep}/{db_d['id']}/attach", {"runId": "x", "deliveryDigest": da_g}, 404)
    _j(c, f"POST {aa}", {"runId": "P1", "deliveryDigest": digs["P1"]}, 409)
    for bad_d in ("x", " " + da_g):
        _j(c, f"POST {aa}", {"runId": "P2", "deliveryDigest": bad_d}, 400)
    assert len(_j(c, f"GET {s_ep}")["drafts"]) == 1
    cs, kw = chat_store.ChatStore(c.folder), {"replaces": None, "accept_private": True, "now": NOW}
    pf = files.attach(cs, c.folder, sa, rev=ra + 1, name="s.txt", data=b"9.1", mark="private", **kw)
    up = _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": CS, "fileIds": [pf.id]}, 201)
    assert (up["label"], up["fileMarks"]) == ("private", {str(pf.id): "private"})
    with closing(acct_store.open_db(c.folder)) as adb:
        acct_store.disable_account(adb, c.sessions["admin2"][0].id)
    _j(c, "GET /skills", want=401, who="admin2")
    with ExitStack() as st_x:
        (np_r := tmp_path / "np_in").mkdir()
        np = Case(type(c.layout)(np_r), tmp_path / "np_ac", c.web, st_x)
        iq_store.Store(np.folder)
        ns = _new(nps := np.serve())[0]
        assert _j(nps, "GET /topics", want=409)["error"] == "library_unavailable"
        ev_bd, dr_bd = {"issuerKey": P}, {"issuerKey": P, "purpose": CS}
        for ep, bd in (("evidence-check", ev_bd), ("run-drafts", dr_bd)):
            assert _j(nps, f"POST /sessions/{ns}/{ep}", bd, 409)["error"] == "library_unavailable"


def test_budget_stop(v2_service: Callable[..., Case]) -> None:
    sc_u = scripted.Script([scripted.Charge("r2", 10**11), scripted.Idle()])
    c = v2_service(True, "16.00", {"U": sc_u})
    b = f"/sessions/{_new(c)[0]}"
    x = _j(c, f"POST {b}/chains", {"skills": ["set-up-issuer"], "topics": [P], "mode": "auto"}, 201)
    _j(c, f"POST {b}/messages", {"rev": 1, "text": "U"}, 202)
    _poll(c, b, 2)
    r402 = _no_usd(_j(c, f"POST {b}/chains/{x['id']}/continue", {"rev": x["rev"]}, 402))
    assert r402["error"] == "stopped"


def test_chains_warning_and_stop(v2_service: Any, monkeypatch: Any) -> None:
    c = v2_service(False, "150.00")
    q_item = {"name": "Priv", "kind": "issuers", "items": ["Example Q"]}
    wl_q = WatchlistStore(c.folder).create(c.sessions["admin"][0], q_item, now=NOW)["id"]
    sc_s = [scripted.Delta("P"), scripted.Charge("r1", 10**11), scripted.Idle()]
    ks = ("/earnings-refresh id:xp", "$1,250m term loan and USD 420m EBITDA", "Check 42.75")

    def select(text: str) -> scripted.Script:
        return scripted.Script(sc_s if (prompts.header_key(text) or text) in ks else [])

    c.serve(iq_client_factory=scripted.factory(select))
    sa, (spub, rpub) = _new(c)[0], _new(c)
    s = f"/sessions/{sa}"
    req = {"skills": ["earnings-refresh"], "topics": [P, "id:xn"]} | _receipts(c, s, P, "id:xn")
    pb = _no_usd(_j(c, f"POST {s}/chains/plan", req | {"mode": "grill"}))
    assert (pb["holdPercent"], pb["fitsBudget"], len(pb["steps"])) == ("21.4%", True, 2)
    _j(c, f"POST {s}/chains/plan", {"skills": ["compare-issuers"], "topics": [P]}, 400)
    tnt = {
        "skills": ["earnings-refresh"],
        "topics": [f"watchlist:{wl_q}"],
        "mode": "auto",
    } | _receipts(c, s, Q)
    assert _j(c, f"POST {s}/chains", tnt, 409)["error"] == "label_would_rise"
    assert _j(c, f"GET {s}/chains")["chains"] == []
    c1 = _j(c, f"POST {s}/chains", req | {"mode": "grill"}, 201)
    assert c1["id"] == _j(c, f"POST {s}/chains", req | {"mode": "grill"})["id"]
    ct = f"{s}/chains/{c1['id']}/continue"
    evf = _j(c, f"POST {ct}", {"rev": c1["rev"]}, 409)
    assert evf["error"] == "view_first_required"
    assert evf["missingPoints"] == ["direction", "what_would_change"]
    r409 = _j(c, f"POST {ct}", {"rev": 1, "viewFirst": {"what_would_change": "S"}}, 409)
    assert r409["error"] == "revision_conflict"
    with chat_store.ChatStore(c.folder).read() as db:
        q_vf = "SELECT COUNT(*) FROM iq_view_first WHERE chain_id=?"
        assert db.execute(q_vf, (c1["id"],)).fetchone()[0] == 0
    _j(
        c,
        f"POST {s}/view-first",
        {
            "point": "direction",
            "text": "OW",
            "chainId": c1["id"],
            "subjectKey": c1["steps"][0]["topicKey"],
        },
        201,
    )
    gb = _j(c, f"POST {ct}", {"rev": evf["chain"]["rev"], "viewFirst": {"what_would_change": "L"}})
    assert (gb["status"], gb["cause"]) == ("needs_you", "confirm")
    go = _no_usd(_j(c, f"POST {ct}", {"rev": gb["chain"]["rev"], "confirmStepIdx": 0}))
    assert (go["status"], go["holdId"] is not None) == ("running", True)
    assert _poll(c, f"{s}/chains")["chains"][0]["steps"][0]["state"] == "ready"
    cs, kw = chat_store.ChatStore(c.folder), {"replaces": None, "accept_private": True, "now": NOW}
    ra = int(_j(c, f"GET {s}")["rev"])
    files.attach(cs, c.folder, sa, rev=ra, name="secret-m.txt", data=b"42.75", mark="private", **kw)
    files.attach(cs, c.folder, spub, rev=rpub, name="p.txt", data=b"7.77", mark="public", **kw)
    scans, orig = [], private_warning.scan
    monkeypatch.setattr(private_warning, "scan", lambda *a: (scans.append(a[3]), orig(*a))[1])
    ep = f"/sessions/{spub}/messages"
    assert _j(c, f"POST {ep}", {"rev": 999, "text": "42.75"}, 409)["error"] == "revision_conflict"
    assert scans == []
    st, wb, rw = c.call("POST", ep, {"rev": rpub + 1, "text": ks[2]}, who="admin")
    assert (st, wb["error"], wb["matchedCount"]) == (409, "private_figure_warning", 1)
    assert not wb["scanIncomplete"] and len(scans) == 1 and "42.75" not in rw
    assert "secret-m" not in rw and sa not in rw
    _j(c, f"POST {ep}", {"rev": rpub + 1, "text": ks[1]}, 202)
    rn = int(_poll(c, f"/sessions/{spub}", 2)["rev"])
    _j(c, f"POST {ep}", {"rev": rn, "text": ks[2], "acknowledgePrivateWarning": True}, 202)
    assert "private_figure_warning" in _poll(c, f"/sessions/{spub}", 4)["messages"][-2]["flags"]
