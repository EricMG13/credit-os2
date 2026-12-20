"""HTTP acceptance tests for IQ Slice 2 routes and preflight hooks (Task 2-7c2)."""

from __future__ import annotations

import json
import re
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
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat_store, files, holds, private_warning, spend
from deploy_workflow.iq import store as iq_store
from deploy_workflow.signal import issuers as sig_iss
from deploy_workflow.signal import store as sig_store
from proof import iq_scripted_runtime as scripted

pytest_plugins = ["test_iq_chat_http_wiring"]

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
P, Q, CS = "id:xp", "id:xq", "credit_snapshot"
_SPEND_RE = re.compile(r'"(?:usd|[a-z]+Usd)"\s*:|\$\s*\d|(?i:\bUSD\b)')


@pytest.fixture
def v2_service(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> Callable[..., Case]:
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
    m, p = ep.split(" ", 1)
    st, res, raw = c.call(m, p, b, who=who)
    assert st == want, raw
    return res


def _new(c: Case) -> tuple[str, int]:
    b = _j(c, "POST /sessions", {}, 201)
    return str(b["id"]), int(b["rev"])


def _poll(c: Case, ep: str, n: int = 0) -> dict[str, Any]:
    for _ in range(250):
        b = _j(c, f"GET {ep}")
        if (n and len(b["messages"]) >= n and b["messages"][-1]["state"] == "complete") or (
            not n and any(x["state"] != "running" for x in b["chains"])
        ):
            return b
        time.sleep(0.02)
    raise AssertionError("timeout")


def _chk_catalog(c: Case, wl_id: str, sa: str) -> None:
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
    assert tp["watchlists"][0]["key"] == f"watchlist:{wl_id}"
    assert tp["markets"] == {"available": False, "reason": "market_topics_disabled", "items": []}
    assert [x["key"] for x in _j(c, "GET /topics?q=XP%20Alias")["issuers"]] == [P]
    assert [x["name"] for x in _j(c, "GET /topics?q=NR%20Alias")["issuers"]] == ["Example NR"]
    _j(c, "GET /skills?stage=9", want=400)
    _j(c, "GET /picker")
    _j(c, f"GET /sessions/{sa}/chains", want=404, who="admin2")
    _j(c, "GET /skills", want=403, who="a")
    _j(c, "GET /topics", want=403, who="reader")
    _j(c, f"GET /sessions/{sa}/chains", want=404, who="a")
    _j(c, f"GET /sessions/{'0' * 32}/run-drafts", want=404, who="a")


def test_catalog_authz_and_drafts(v2_service: Callable[..., Case], tmp_path: Any) -> None:
    c = v2_service(False)
    with closing(sig_store.open_db(c.layout.root)) as sdb:
        sig_iss.add_issuer(sdb, sig_iss.Form("Example P", ("XP Alias",), library_key=P), "Admin")
        sig_iss.add_issuer(sdb, sig_iss.Form("Example NR", ("NR Alias",)), "Admin")
    item = {"name": "Core", "kind": "issuers", "items": ["Example P"]}
    wl_id = str(WatchlistStore(c.folder).create(c.sessions["admin"][0], item, now=NOW)["id"])
    c.serve()
    (sa, ra), (sb, _) = _new(c), _new(c)
    _chk_catalog(c, wl_id, sa)
    s_ep, b_ep = f"/sessions/{sa}/run-drafts", f"/sessions/{sb}/run-drafts"
    assert _j(c, f"GET /sessions/{sa}/drafts") == {"drafts": []}
    assert _j(c, f"POST /sessions/{sa}/evidence-check", {"issuerKey": P})["outcome"] == "use_run"
    _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": "custom"}, 400)
    da = _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": CS}, 201)
    db_d = _j(c, f"POST {b_ep}", {"issuerKey": Q, "purpose": CS}, 201)
    assert (da["label"], db_d["label"]) == ("public", "private")
    assert da["deepLink"] == f"/start?issuer=id%3Axp&draft={da['id']}&purpose={CS}"
    da_g, db_g = "a" * 64, "b" * 64
    aa, ab = f"{s_ep}/{da['id']}/attach", f"{b_ep}/{db_d['id']}/attach"
    assert _j(c, f"POST {ab}", {"runId": "runB", "deliveryDigest": db_g})["returnedRunId"] == "runB"
    assert _j(c, f"POST {aa}", {"runId": "runA", "deliveryDigest": da_g})["deliveryDigest"] == da_g
    evs = _j(c, f"GET /sessions/{sa}/events?after=0")["events"]
    assert any(e["kind"] == "notice" and e["body"] == "run ready" for e in evs)
    _j(c, f"POST {s_ep}/{db_d['id']}/attach", {"runId": "x", "deliveryDigest": da_g}, 404)
    _j(c, f"POST {aa}", {"runId": "alt", "deliveryDigest": da_g}, 409)
    _j(c, f"POST {aa}", {"runId": "runA", "deliveryDigest": "x"}, 400)
    assert len(_j(c, f"GET {s_ep}")["drafts"]) == 1
    cs, kw = chat_store.ChatStore(c.folder), {"replaces": None, "accept_private": True, "now": NOW}
    pf = files.attach(cs, c.folder, sa, rev=ra, name="s.txt", data=b"9.1", mark="private", **kw)
    up = _j(c, f"POST {s_ep}", {"issuerKey": P, "purpose": CS, "fileIds": [pf.id]}, 201)
    assert (up["label"], up["fileMarks"]) == ("private", {str(pf.id): "private"})
    with closing(acct_store.open_db(c.folder)) as adb:
        acct_store.disable_account(adb, c.sessions["admin2"][0].id)
    _j(c, "GET /skills", want=401, who="admin2")
    with ExitStack() as st_x:
        (np_r := tmp_path / "np_in").mkdir()
        np = Case(Layout(np_r), tmp_path / "np_ac", c.web, st_x)
        iq_store.Store(np.folder)
        _j(np.serve(), "GET /topics", want=409)
    sc_u = scripted.Script([scripted.Charge("r2", 10**11), scripted.Idle()])
    cb = v2_service(True, "16.00", {"U": sc_u})
    b, br = f"/sessions/{_new(cb)[0]}", {"skills": ["set-up-issuer"], "topics": [P], "mode": "auto"}
    ch = _j(cb, f"POST {b}/chains", br, 201)
    _j(cb, f"POST {b}/messages", {"rev": 1, "text": "U"}, 202)
    _poll(cb, b, 2)
    b402 = _no_usd(_j(cb, f"POST {b}/chains/{ch['id']}/continue", {"rev": ch["rev"]}, 402))
    assert b402["error"] == "stopped"


def test_chains_warning_and_stop(
    v2_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    c = v2_service(False, "150.00")
    q_item = {"name": "Priv", "kind": "issuers", "items": ["Example Q"]}
    wl_q = WatchlistStore(c.folder).create(c.sessions["admin"][0], q_item, now=NOW)["id"]
    sc_s = [scripted.Delta("P"), scripted.Charge("r1", 10**11), scripted.Idle()]
    ks = ("/earnings-refresh id:xp", "$1,250m term loan and USD 420m EBITDA", "Check 42.75")
    c.serve(scripts={k: scripted.Script(sc_s) for k in ks})
    sa, (spub, rpub) = _new(c)[0], _new(c)
    s, req = f"/sessions/{sa}", {"skills": ["earnings-refresh"], "topics": [P, "id:xn"]}
    pb = _no_usd(_j(c, f"POST {s}/chains/plan", req | {"mode": "grill"}))
    assert (pb["holdPercent"], pb["fitsBudget"], len(pb["steps"])) == ("21.4%", True, 2)
    _j(c, f"POST {s}/chains/plan", {"skills": ["compare-issuers"], "topics": [P]}, 400)
    tnt = {"skills": ["earnings-refresh"], "topics": [f"watchlist:{wl_q}"], "mode": "auto"}
    assert _j(c, f"POST {s}/chains", tnt, 409)["error"] == "label_would_rise"
    assert _j(c, f"GET {s}/chains")["chains"] == []
    c1 = _j(c, f"POST {s}/chains", req | {"mode": "grill"}, 201)
    assert c1["id"] == _j(c, f"POST {s}/chains", req | {"mode": "grill"})["id"]
    ct = f"{s}/chains/{c1['id']}/continue"
    evf = _j(c, f"POST {ct}", {"rev": c1["rev"]}, 409)
    assert evf["error"] == "view_first_required"
    assert evf["missingPoints"] == ["direction", "what_would_change"]
    _j(c, f"POST {ct}", {"rev": 1}, 409)
    _j(c, f"POST {s}/view-first", {"point": "direction", "text": "OW", "chainId": c1["id"]}, 201)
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
    monkeypatch.setattr(
        private_warning, "scan", lambda _d, _r, _o, t: (scans.append(t), orig(_d, _r, _o, t))[1]
    )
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
