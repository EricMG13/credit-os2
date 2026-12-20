"""HTTP acceptance tests for IQ Slice 2 routes and preflight hooks (Task 2-7c2)."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.accounts import store as acct_store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, files, holds, private_warning
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_chat_v2

LUNA = "copilot-luna-xhigh"
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
_D = Decimal
_BAD_KEYS = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})
_SPEND_RE = re.compile(r"\$\s*\d|\bUSD\b", re.IGNORECASE)
_NANO_ONE = 100_000_000_000


def _factory(scripts: dict[str, scripted.Script] | None = None) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    return scripted.factory(lambda text: chosen.get(text, scripted.Script([])))


def _ok_script(text: str = "ok") -> scripted.Script:
    steps: list[scripted.Step] = [scripted.Delta(text), scripted.Charge("r1", _NANO_ONE)]
    return scripted.Script([*steps, scripted.Idle()])


@pytest.fixture
def v2_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(
            *,
            listen: bool = True,
            publish: bool = True,
            limit: Decimal = _D("150.00"),
            scripts: dict[str, scripted.Script] | None = None,
        ) -> Case:
            monkeypatch.setattr(holds, "worst_case_call", lambda _model: _D("1.00"))
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            if publish:
                iq_seed.publish(case.layout, "base")
            iq_store.Store(case.folder)
            spend = Spend(call=lambda _m: _D("1.00"))
            admin_id = case.sessions["admin"][0].id
            with ChatStore(case.folder).write() as db:
                spend.set_budget(db, admin_id, limit, LUNA, actor_id=admin_id, now=NOW)
            if listen:
                case.serve(iq_client_factory=_factory(scripts))
            return case

        yield start


def _no_usd(payload: Any) -> None:
    if isinstance(payload, dict):
        assert not (_BAD_KEYS & set(payload)), payload
        for v in payload.values():
            _no_usd(v)
    elif isinstance(payload, list):
        for v in payload:
            _no_usd(v)
    elif isinstance(payload, str):
        assert not _SPEND_RE.search(payload), payload


def _new_session(case: Case) -> tuple[str, int]:
    st, body, raw = case.call("POST", "/sessions", {}, who="admin")
    assert st == 201, raw
    return str(body["id"]), int(body["rev"])


def _wait_session(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        body = case.call("GET", f"/sessions/{sid}", who="admin")[1]
        if body["messages"] and all(m["state"] not in chat.RUNNING for m in body["messages"]):
            return body
        time.sleep(0.02)
    raise AssertionError("session did not finish in time")


def _wait_chain(case: Case, sid: str, cid: str) -> dict[str, Any]:
    for _ in range(250):
        body = case.call("GET", f"/sessions/{sid}/chains", who="admin")[1]
        found = next((c for c in body["chains"] if c["id"] == cid), None)
        if found is not None and found["state"] != "running":
            return found
        time.sleep(0.02)
    raise AssertionError("chain did not finish in time")


def test_skills_topics_and_non_oracle_authz(v2_service: Callable[..., Case]) -> None:
    case = v2_service(listen=False)
    with closing(signal_store.open_db(case.layout.root)) as sdb:
        signal_issuers.add_issuer(
            sdb, signal_issuers.Form("Example P Corp", ("XP Alias",), library_key="id:xp"), "Admin"
        )
        signal_issuers.add_issuer(sdb, signal_issuers.Form("Example NR", ("NR Alias",)), "Admin")
    wl = WatchlistStore(case.folder).create(
        case.sessions["admin"][0],
        {"name": "Core Focus", "kind": "issuers", "items": ["Example P"]},
        now=NOW,
    )
    case.serve()
    st_sk, body_sk, _ = case.call("GET", "/skills?stage=3&q=bull", who="admin")
    assert st_sk == 200 and body_sk["skills"][0]["id"] == "bull-and-bear"
    assert body_sk["skills"][0]["available"] is False and body_sk["skills"][0]["slice"] == 3
    all_sk = case.call("GET", "/skills", who="admin")[1]["skills"]
    assert all(not any(ch.isdigit() for ch in s["id"] + s["name"]) for s in all_sk)
    cn = next(s for s in all_sk if s["id"] == "check-numbers")
    assert cn["available"] is False and cn["unavailableReason"] == "Sign-off is switched off."
    assert case.call("GET", "/skills?stage=9", who="admin")[0] == 400
    st_tp, body_tp, raw_tp = case.call("GET", "/topics", who="admin")
    assert st_tp == 200, raw_tp
    iss = body_tp["issuers"]
    assert iss[0]["hasRun"] is True and iss[0]["asOf"] == "2025-09-30"
    assert iss[-1]["name"] == "Example NR" and iss[-1]["badge"] == "No run"
    assert iss[-1]["hasRun"] is False and iss[-1]["asOf"] is None
    assert body_tp["watchlists"][0]["key"] == f"watchlist:{wl['id']}"
    assert body_tp["markets"] == {
        "available": False,
        "reason": "market_topics_disabled",
        "items": [],
    }
    xp_q = case.call("GET", "/topics?q=XP%20Alias", who="admin")[1]["issuers"]
    nr_q = case.call("GET", "/topics?q=NR%20Alias", who="admin")[1]["issuers"]
    assert [x["key"] for x in xp_q] == ["id:xp"]
    assert [x["name"] for x in nr_q] == ["Example NR"]
    assert case.call("GET", "/picker", who="admin")[0] == 200
    sid, _ = _new_session(case)
    for who in ("a", "reader"):
        assert case.call("GET", "/skills", who=who)[0] == 403
        assert case.call("GET", "/topics", who=who)[0] == 403
        for ep in (f"/sessions/{sid}/chains", f"/sessions/{'0' * 32}/run-drafts"):
            assert case.call("GET", ep, who=who)[0] == 404
    assert case.call("GET", f"/sessions/{sid}/chains", who="admin2")[0] == 404
    with closing(acct_store.open_db(case.folder)) as adb:
        acct_store.disable_account(adb, case.sessions["admin2"][0].id)
    assert case.call("GET", "/skills", who="admin2")[0] == 401
    assert v2_service(publish=False).call("GET", "/topics", who="admin")[0] == 409


def test_chains_percent_hold_view_first_taint_and_budget_stop(
    v2_service: Callable[..., Case],
) -> None:
    case = v2_service(listen=False, limit=_D("150.00"))
    wl_q = WatchlistStore(case.folder).create(
        case.sessions["admin"][0],
        {"name": "Priv WL", "kind": "issuers", "items": ["Example Q"]},
        now=NOW,
    )
    case.serve(scripts={"/earnings-refresh id:xp": _ok_script("Refreshed P")})
    sid, _ = _new_session(case)
    plan_ep, ch_ep = f"/sessions/{sid}/chains/plan", f"/sessions/{sid}/chains"
    plan_req = {"skills": ["earnings-refresh"], "topics": ["id:xp", "id:xn"], "mode": "grill"}
    st_p, p_body, raw_p = case.call("POST", plan_ep, plan_req, who="admin")
    assert st_p == 200 and p_body["holdPercent"] == "21.4%" and p_body["fitsBudget"] is True, raw_p
    assert len(p_body["steps"]) == 2
    _no_usd(p_body)
    bad_plan = {"skills": ["compare-issuers"], "topics": ["id:xp"], "mode": "auto"}
    assert case.call("POST", plan_ep, bad_plan, who="admin")[0] == 400
    taint = {"skills": ["earnings-refresh"], "topics": [f"watchlist:{wl_q['id']}"], "mode": "auto"}
    st_t, err_t, _ = case.call("POST", ch_ep, taint, who="admin")
    assert st_t == 409 and err_t["error"] == "label_would_rise"
    assert case.call("GET", ch_ep, who="admin")[1]["chains"] == []
    st_c1, c1, _ = case.call("POST", ch_ep, plan_req, who="admin")
    st_c2, c2, _ = case.call("POST", ch_ep, plan_req, who="admin")
    assert st_c1 == 201 and st_c2 == 200 and c1["id"] == c2["id"]
    cont_ep = f"/sessions/{sid}/chains/{c1['id']}/continue"
    st_vf, err_vf, _ = case.call("POST", cont_ep, {"rev": c1["rev"]}, who="admin")
    assert st_vf == 409 and err_vf["error"] == "view_first_required"
    assert err_vf["missingPoints"] == ["direction", "what_would_change"]
    assert case.call("POST", cont_ep, {"rev": 1}, who="admin")[0] == 409
    vf_body = {"point": "direction", "text": "OW", "chainId": c1["id"]}
    assert case.call("POST", f"/sessions/{sid}/view-first", vf_body, who="admin")[0] == 201
    cont_vf = {"rev": err_vf["chain"]["rev"], "viewFirst": {"what_would_change": "Lev > 5x"}}
    st_g, g_body, _ = case.call("POST", cont_ep, cont_vf, who="admin")
    assert st_g == 200 and g_body["status"] == "needs_you" and g_body["cause"] == "confirm"
    cont_go = {"rev": g_body["chain"]["rev"], "confirmStepIdx": 0}
    st_go, go_body, _ = case.call("POST", cont_ep, cont_go, who="admin")
    assert st_go == 200 and go_body["status"] == "running" and go_body["holdId"] is not None
    _no_usd(go_body)
    assert _wait_chain(case, sid, c1["id"])["steps"][0]["state"] == "ready"
    case_b = v2_service(limit=_D("16.00"))
    sid_b, _ = _new_session(case_b)
    ch_req = {"skills": ["set-up-issuer"], "topics": ["id:xp"], "mode": "auto"}
    ch_b = case_b.call("POST", f"/sessions/{sid_b}/chains", ch_req, who="admin")[1]
    msg_b = {"rev": 1, "text": "Use 16"}
    assert case_b.call("POST", f"/sessions/{sid_b}/messages", msg_b, who="admin")[0] == 202
    _wait_session(case_b, sid_b)
    st_402, b_402, _ = case_b.call(
        "POST", f"/sessions/{sid_b}/chains/{ch_b['id']}/continue", {"rev": ch_b["rev"]}, who="admin"
    )
    assert st_402 == 402 and b_402["error"] == "stopped"
    _no_usd(b_402)


def test_run_drafts_evidence_and_reverse_bind_d523(v2_service: Callable[..., Case]) -> None:
    case = v2_service()
    s_a, r_a = _new_session(case)
    s_b, _ = _new_session(case)
    assert case.call("GET", f"/sessions/{s_a}/drafts", who="admin")[1] == {"drafts": []}
    ev_req = {"issuerKey": "id:xp", "event": "Q3"}
    ev_st, ev_b, _ = case.call("POST", f"/sessions/{s_a}/evidence-check", ev_req, who="admin")
    assert ev_st == 200 and ev_b["outcome"] == "use_run"
    bad_dr = {"issuerKey": "id:xp", "purpose": "custom"}
    assert case.call("POST", f"/sessions/{s_a}/run-drafts", bad_dr, who="admin")[0] == 400
    dr_p = {"issuerKey": "id:xp", "purpose": "credit_snapshot"}
    dr_q = {"issuerKey": "id:xq", "purpose": "credit_snapshot"}
    st_da, da, _ = case.call("POST", f"/sessions/{s_a}/run-drafts", dr_p, who="admin")
    st_db, db_d, _ = case.call("POST", f"/sessions/{s_b}/run-drafts", dr_q, who="admin")
    assert st_da == 201 and st_db == 201 and da["label"] == "public" and db_d["label"] == "private"
    assert da["deepLink"] == f"/start?issuer=id%3Axp&draft={da['id']}&purpose=credit_snapshot"
    dig_a, dig_b = "a" * 64, "b" * 64
    ev_before = case.call("GET", f"/sessions/{s_a}/events?after=0", who="admin")[1]["lastSeq"]
    att_b = f"/sessions/{s_b}/run-drafts/{db_d['id']}/attach"
    att_a = f"/sessions/{s_a}/run-drafts/{da['id']}/attach"
    st_bb, bb, _ = case.call("POST", att_b, {"runId": "runB", "deliveryDigest": dig_b}, who="admin")
    st_ba, ba, _ = case.call("POST", att_a, {"runId": "runA", "deliveryDigest": dig_a}, who="admin")
    assert st_bb == 200 and bb["returnedRunId"] == "runB" and bb["deliveryDigest"] == dig_b
    assert st_ba == 200 and ba["returnedRunId"] == "runA" and ba["deliveryDigest"] == dig_a
    ev_after = case.call("GET", f"/sessions/{s_a}/events?after={ev_before}", who="admin")[1]
    assert any(e["kind"] == "notice" and e["body"] == "run ready" for e in ev_after["events"])
    cross = f"/sessions/{s_a}/run-drafts/{db_d['id']}/attach"
    assert case.call("POST", cross, {"runId": "x", "deliveryDigest": dig_a}, who="admin")[0] == 404
    bad_alt = {"runId": "alt", "deliveryDigest": dig_a}
    bad_dig = {"runId": "runA", "deliveryDigest": "x"}
    assert case.call("POST", att_a, bad_alt, who="admin")[0] == 409
    assert case.call("POST", att_a, bad_dig, who="admin")[0] == 400
    assert len(case.call("GET", f"/sessions/{s_a}/run-drafts", who="admin")[1]["drafts"]) == 1
    pf = files.attach(
        ChatStore(case.folder),
        case.folder,
        s_a,
        rev=r_a,
        name="p.txt",
        data=b"Memo",
        mark="private",
        replaces=None,
        accept_private=True,
        now=NOW,
    )
    up_d = case.call(
        "POST", f"/sessions/{s_a}/run-drafts", dr_p | {"fileIds": [pf.id]}, who="admin"
    )
    assert up_d[0] == 201 and up_d[1]["label"] == "private" and up_d[1]["fileMarks"] == {
        str(pf.id): "private"
    }


def test_private_warning_preflight_order_and_d1474(
    v2_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case = v2_service()
    s_pub, r_pub = _new_session(case)
    s_priv, r_priv = _new_session(case)
    cs = ChatStore(case.folder)
    files.attach(
        cs, case.folder, s_priv, rev=r_priv, name="secret-memo.txt", data=b"Debt 42.75m",
        mark="private", replaces=None, accept_private=True, now=NOW,
    )
    files.attach(
        cs, case.folder, s_pub, rev=r_pub, name="pub.txt", data=b"Ratio 77.77",
        mark="public", replaces=None, accept_private=True, now=NOW,
    )
    r_pub += 1
    scans: list[str] = []
    orig_scan = private_warning.scan

    def spy_scan(
        db: sqlite3.Connection, root: Path, oid: int, txt: str
    ) -> private_warning.WarningResult:
        scans.append(txt)
        return orig_scan(db, root, oid, txt)

    monkeypatch.setattr(private_warning, "scan", spy_scan)
    msg_ep = f"/sessions/{s_pub}/messages"
    st_stale, err_stale, _ = case.call(
        "POST", msg_ep, {"rev": 999, "text": "Check 42.75"}, who="admin"
    )
    assert st_stale == 409 and err_stale["error"] == "revision_conflict" and scans == []
    st_w, w_body, raw_w = case.call(
        "POST", msg_ep, {"rev": r_pub, "text": "Check 42.75"}, who="admin"
    )
    assert st_w == 409 and w_body["error"] == "private_figure_warning"
    assert w_body["matchedCount"] == 1 and w_body["scanIncomplete"] is False
    assert "42.75" not in raw_w and "secret-memo" not in raw_w and s_priv not in raw_w
    assert len(scans) == 1
    iss_txt = "$1,250m term loan and USD 420m EBITDA"
    assert case.call("POST", msg_ep, {"rev": r_pub, "text": iss_txt}, who="admin")[0] == 202
    r_pub = int(_wait_session(case, s_pub)["rev"])
    ack = {"rev": r_pub, "text": "Check 42.75", "acknowledgePrivateWarning": True}
    assert case.call("POST", msg_ep, ack, who="admin")[0] == 202
    s_done = _wait_session(case, s_pub)
    assert "private_figure_warning" in s_done["messages"][-2]["flags"]
    assert iq_chat_v2.build_deep_link("id:xp", "d1", "credit_snapshot").startswith("/start?")
