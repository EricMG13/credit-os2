"""Causal regression tests for IQ CR1-01..05 and CR4-01 HTTP hardening."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chat, chat_store, files, holds, inputs, run_handoff, runner, spend
from deploy_workflow.iq import store as iq_store
from deploy_workflow.signal import issuers as sig_iss
from deploy_workflow.signal import store as sig_store
from proof import iq_seed
from react_frontend import iq_chat, iq_tools, iq_tools_s2

pytest_plugins = ["test_iq_chat_http_wiring"]
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
_MIXED_UPDATES = (
    ("private", "SECRET42", "Shared Public", "Shared Public", "P1"),
    ("public", None, "Shared Public", "Shared Public", "P2"),
)


@pytest.fixture
def cr1_case(iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch) -> Any:
    def start(scenario: str = "base", *, listen: bool = True) -> Case:
        monkeypatch.setattr(holds, "worst_case_call", lambda _m: Decimal("1.00"))
        c = iq_service(listen=False)
        if scenario != "base":
            iq_seed.publish(c.layout, scenario)
        iq_store.Store(c.folder)
        sp, aid = spend.Spend(call=lambda _m: Decimal("1.00")), c.sessions["admin"][0].id
        with chat_store.ChatStore(c.folder).write() as db:
            sp.set_budget(db, aid, Decimal("150.00"), "copilot-luna-xhigh", actor_id=aid, now=NOW)
        return c.serve() if listen else c

    return start


def _j(c: Case, ep: str, b: Any = None, want: int = 200, who: str = "admin") -> Any:
    st, res, raw = c.call(*ep.split(" ", 1), b, who=who)
    assert st == want, raw
    return res


def _new(c: Case) -> str:
    return str(_j(c, "POST /sessions", {}, 201)["id"])


def _seed_reverse_mixed(c: Case) -> None:
    with closing(library_store.open_db(c.layout.engine / "library")) as ldb, ldb:
        ldb.executemany(
            "UPDATE runs SET case_kind=?, issuer_id=?, issuer_name=?, recorded_name=? "
            "WHERE folder=?",
            _MIXED_UPDATES,
        )


def _tool_deps(c: Case) -> tuple[iq_tools.ToolDeps, iq_tools_s2.Slice2ToolDeps]:
    acct_dir = c.folder
    t1 = iq_tools.ToolDeps(
        c.layout,
        acct_dir,
        WatchlistStore(acct_dir),
        iq_store.Store(acct_dir),
        chat_store.ChatStore(acct_dir),
        acct_dir,
    )
    t2 = iq_tools_s2.Slice2ToolDeps(c.layout, t1.chats, lambda: NOW)
    return t1, t2


def test_cr1_01_reverse_mixed_issuer_requires_private_consent(cr1_case: Any) -> None:
    c = cr1_case("mixed", listen=False)
    _seed_reverse_mixed(c)
    admin = c.sessions["admin"][0]
    wl_id = str(
        WatchlistStore(c.folder).create(
            admin, {"name": "Mix", "kind": "issuers", "items": ["Shared Public"]}, now=NOW
        )["id"]
    )
    c.serve()
    t1, _ = _tool_deps(c)
    for pick in ("id:secret42", f"watchlist:{wl_id}"):
        _, pins, priv_pick = iq_chat.resolve_topic_picks(t1, admin, None, c.layout.root, (pick,))
        assert priv_pick is True and len(pins) == 1
    sa = _new(c)
    msg_req = {"rev": 1, "text": "Go", "topicIds": ["id:secret42"]}
    r_msg = _j(c, f"POST /sessions/{sa}/messages", msg_req, 409)
    assert r_msg["error"] == "label_would_rise"
    chain_req = {"skills": ["earnings-refresh"], "topics": ["id:secret42"], "mode": "auto"}
    ev = _j(c, f"POST /sessions/{sa}/evidence-check", {"issuerKey": "id:secret42"})
    chain_req["readinessReceiptId"] = ev["readinessReceiptId"]
    r_ch = _j(c, f"POST /sessions/{sa}/chains", chain_req, 409)
    assert r_ch["error"] == "label_would_rise"
    _j(c, f"POST /sessions/{sa}/messages", msg_req | {"acceptPrivate": True}, 202)
    assert _j(c, f"GET /sessions/{sa}")["label"] == "private"


def test_cr1_02_unlinked_signal_issuer_preserved_in_prompt_and_bytes(cr1_case: Any) -> None:
    c = cr1_case(listen=False)
    with closing(sig_store.open_db(c.layout.root)) as sdb:
        sig_iss.add_issuer(sdb, sig_iss.Form("Example NR", ("NR Alias",)), "Admin")
        sig_iss.add_issuer(sdb, sig_iss.Form("Studio 54", ("S54",)), "Admin")
    c.serve()
    sp, cs = _new(c), chat_store.ChatStore(c.folder)
    files.attach(
        cs,
        c.folder,
        sp,
        rev=1,
        name="p.txt",
        data=b"54",
        mark="private",
        replaces=None,
        accept_private=True,
        now=NOW,
    )
    sa = _new(c)
    with cs.read() as db:
        before_bytes = chat.session(db, sa).context_bytes
    msg_a = {"rev": 1, "text": "Summarize this issuer", "topicIds": ["name:Studio 54"]}
    _j(c, f"POST /sessions/{sa}/messages", msg_a, 202)
    sess = _j(c, f"GET /sessions/{sa}")
    expected_body = "Summarize this issuer\n\nSelected issuer (no retained run): Studio 54"
    assert sess["messages"][-2]["body"] == expected_body
    assert sess["label"] == "public"
    with cs.read() as db:
        after_bytes = chat.session(db, sa).context_bytes
    assert after_bytes - before_bytes == len(expected_body.encode("utf-8"))
    sb = _new(c)
    msg_b = {"rev": 1, "text": "Summarize Example NR", "topicIds": ["name:Example NR"]}
    _j(c, f"POST /sessions/{sb}/messages", msg_b, 202)
    assert _j(c, f"GET /sessions/{sb}")["messages"][-2]["body"] == "Summarize Example NR"


def test_cr1_03_public_evidence_check_uses_public_projection(cr1_case: Any) -> None:
    c = cr1_case("mixed", listen=False)
    _seed_reverse_mixed(c)
    c.serve()
    spub, aid = _new(c), c.sessions["admin"][0].id
    ev = _j(c, f"POST /sessions/{spub}/evidence-check", {"issuerKey": "name:Shared Public"})
    assert (ev["outcome"], ev["runFolder"], ev["privateInput"]) == ("use_run", "P2", False)
    for priv_k in ("id:secret42", "id:xq"):
        hidden = _j(c, f"POST /sessions/{spub}/evidence-check", {"issuerKey": priv_k})
        assert (hidden["outcome"], hidden["runFolder"]) == ("draft_run", None)
    _, t2 = _tool_deps(c)
    ce = {t.name: t for t in iq_tools_s2.tools(t2)}["check_evidence"].run
    pub_ctx = runner.ToolContext(aid, spub, "public", ())
    tool_ev = json.loads(ce({"issuer_key": "name:Shared Public"}, pub_ctx).text)
    assert (tool_ev["outcome"], tool_ev["runFolder"]) == ("use_run", "P2")
    with chat_store.ChatStore(c.folder).write() as db:
        spriv = chat.new_session(
            db, aid, "copilot-luna-xhigh", context_bytes=0, label="private", now=NOW
        ).id
    priv_ev = _j(c, f"POST /sessions/{spriv}/evidence-check", {"issuerKey": "id:xq"})
    assert priv_ev["outcome"] == "use_run" and priv_ev["runFolder"] == "Q1"
    assert priv_ev["privateInput"] is True
    dup_refs = (
        inputs.RunRef("D1", None, "Dup Co", "2025-09-30", None, "a" * 64, "public", "public"),
        inputs.RunRef("D2", "XD", "Dup Co", "2025-09-30", None, "b" * 64, "public", "public"),
        inputs.RunRef("D3", "XD", "Dup Co", "2025-06-30", None, "c" * 64, "private", "private"),
    )
    with closing(sqlite3.connect(":memory:")) as mem:
        assert iq_tools_s2._latest_run(mem, dup_refs, "name:Dup Co", include_private=False) is None


def test_cr1_04_unmatched_exposes_emptied_topic_and_hides_private_only(cr1_case: Any) -> None:
    c = cr1_case(listen=False)
    admin_id = c.sessions["admin"][0].id
    with closing(sqlite3.connect(c.layout.engine / "library" / "library.db")) as ldb:
        digs = dict(ldb.execute("SELECT folder, delivery_sha256 FROM runs").fetchall())
    store = iq_store.Store(c.folder)
    pub_in = iq_store.NewInput(
        "note", admin_id, "Public note", "P2", "2025-09-30", digs["P2"], "public", "public"
    )
    note_row, _ = store.add("id:xp", pub_in, now=NOW)
    priv_in = iq_store.NewInput(
        "note", admin_id, "Priv note", "Q1", "2025-09-30", digs["Q1"], "private", "private"
    )
    store.add("id:xq", priv_in, now=NOW)
    moved = store.move_inputs(
        note_row.topic_id,
        "id:orphan",
        source_rev=1,
        target=None,
        actor_id=admin_id,
        reason="move",
        now=NOW,
    )
    c.serve()
    listing = _j(c, "GET /unmatched")
    xp_t = next(x for x in listing["issuers"] if x["key"] == "id:xp")["topic"]
    xq_t = next(x for x in listing["issuers"] if x["key"] == "id:xq")["topic"]
    assert xp_t == {"id": note_row.topic_id, "rev": 2, "inputs": 0}
    assert xq_t is None
    res = _j(
        c,
        f"POST /unmatched/{moved.id}/assign",
        {
            "run": "P2",
            "targetKey": "id:xp",
            "sourceRev": moved.rev,
            "targetTopicId": xp_t["id"],
            "targetRev": xp_t["rev"],
            "reason": "restore",
        },
    )
    assert res == {"target": note_row.topic_id, "rev": 3}


def test_cr1_05_chain_continue_preserves_running_and_closed_409_codes(cr1_case: Any) -> None:
    c = cr1_case()
    sa, sb = _new(c), _new(c)
    req = {"skills": ["set-up-issuer"], "topics": ["id:xp"], "mode": "auto"}
    ca = _j(c, f"POST /sessions/{sa}/chains", req, 201)
    cb = _j(c, f"POST /sessions/{sb}/chains", req, 201)
    with chat_store.ChatStore(c.folder).write() as db:
        sa_s = chat.session(db, sa)
        chat.add_turn(db, sa_s, text="busy", pins=(), raise_private=False, now=NOW)
        chat.archive(db, sb)
    r_run = _j(c, f"POST /sessions/{sa}/chains/{ca['id']}/continue", {"rev": ca["rev"]}, 409)
    assert r_run["error"] == "answer_running"
    r_cls = _j(c, f"POST /sessions/{sb}/chains/{cb['id']}/continue", {"rev": cb["rev"]}, 409)
    assert r_cls["error"] == "session_closed"


def test_cr4_01_draft_attach_verifies_admitted_run_digest_issuer_and_privacy(cr1_case: Any) -> None:
    c = cr1_case()
    sa, aid = _new(c), c.sessions["admin"][0].id
    with closing(sqlite3.connect(c.layout.engine / "library" / "library.db")) as ldb:
        digs = dict(ldb.execute("SELECT folder, delivery_sha256 FROM runs").fetchall())
    draft_req = {"issuerKey": "id:xp", "purpose": "credit_snapshot"}
    da = _j(c, f"POST /sessions/{sa}/run-drafts", draft_req, 201)
    att = f"POST /sessions/{sa}/run-drafts/{da['id']}/attach"
    _j(c, att, {"runId": "missing-run", "deliveryDigest": "a" * 64}, 400)
    _j(c, att, {"runId": "P2", "deliveryDigest": "0" * 64}, 400)
    _j(c, att, {"runId": "Q1", "deliveryDigest": digs["Q1"]}, 400)
    with closing(library_store.open_db(c.layout.engine / "library")) as ldb, ldb:
        ldb.execute("UPDATE runs SET case_kind='private' WHERE folder='P1'")
    _j(c, att, {"runId": "P1", "deliveryDigest": digs["P1"]}, 400)
    ok = _j(c, att, {"runId": "P2", "deliveryDigest": digs["P2"]}, 200)
    assert (ok["state"], ok["returnedRunId"]) == ("ready", "P2")
    with chat_store.ChatStore(c.folder).write() as db:
        req2 = run_handoff.DraftRequest(sa, aid, "id:xp", "Example P", "relative_value")
        d2 = run_handoff.create_or_reopen_draft(db, req2, now=NOW).draft

        def _reject(_dr: run_handoff.RunDraft, _rid: str, _dig: str) -> None:
            raise ValueError("rejected")

        with pytest.raises(ValueError, match="rejected"):
            bind2 = run_handoff.DraftBindRequest(d2.id, sa, "P2", digs["P2"])
            run_handoff.record_draft_result(db, bind2, now=NOW, verify=_reject)


def test_cr4_01_unlinked_ambiguity_history_spoof_and_run_id_binding(cr1_case: Any) -> None:
    c = cr1_case(listen=False)
    with closing(sig_store.open_db(c.layout.root)) as sdb:
        for nm in ("Twin Co", "Legacy Co", "Unlinked Co"):
            sig_iss.add_issuer(sdb, sig_iss.Form(nm, ()), "Admin")
    c.serve()
    sa, aid = _new(c), c.sessions["admin"][0].id
    _, t2 = _tool_deps(c)
    pr = {t.name: t for t in iq_tools_s2.tools(t2)}["propose_run_draft"].run
    sp_a = {
        "issuer_key": "name:Unlinked Co",
        "issuer_name": "Example P",
        "purpose": "credit_snapshot",
    }
    spoof_res = pr(sp_a, runner.ToolContext(aid, sa, "public", ()))
    assert "created" not in spoof_res.text
    ep_d = f"POST /sessions/{sa}/run-drafts"
    d_twin = _j(c, ep_d, {"issuerKey": "name:Twin Co", "purpose": "credit_snapshot"}, 201)
    d_leg = _j(c, ep_d, {"issuerKey": "name:Legacy Co", "purpose": "credit_snapshot"}, 201)
    d_id = _j(c, ep_d, {"issuerKey": "id:xp", "purpose": "relative_value"}, 201)
    with chat_store.ChatStore(c.folder).write() as db:
        req_sp = run_handoff.DraftRequest(
            sa, aid, "name:Unlinked Co", "Example P", "earnings_update"
        )
        d_spoof = run_handoff.create_or_reopen_draft(db, req_sp, now=NOW).draft
    with closing(library_store.open_db(c.layout.engine / "library")) as ldb, ldb:
        digs = dict(ldb.execute("SELECT folder, delivery_sha256 FROM runs").fetchall())
        ldb.executemany(
            "UPDATE runs SET case_kind='public', issuer_name='Twin Co', recorded_name='Twin Co' "
            "WHERE folder=?",
            (("N1",), ("U1",)),
        )
        ldb.execute("UPDATE runs SET recorded_name='Legacy Co' WHERE folder='P1'")
        ldb.execute("UPDATE runs SET run_id='run-p2-external' WHERE folder='P2'")
    _j(c, f"{ep_d}/{d_twin['id']}/attach", {"runId": "N1", "deliveryDigest": digs["N1"]}, 400)
    _j(c, f"{ep_d}/{d_leg['id']}/attach", {"runId": "P1", "deliveryDigest": digs["P1"]}, 400)
    _j(c, f"{ep_d}/{d_spoof.id}/attach", {"runId": "P2", "deliveryDigest": digs["P2"]}, 400)
    ok = _j(
        c,
        f"{ep_d}/{d_id['id']}/attach",
        {"runId": "run-p2-external", "deliveryDigest": digs["P2"]},
        200,
    )
    assert (ok["state"], ok["returnedRunId"]) == ("ready", "run-p2-external")


def test_wb5_topics_public_key_for_reverse_mixed_and_private_issuers(cr1_case: Any) -> None:
    c = cr1_case("mixed", listen=False)
    _seed_reverse_mixed(c)
    c.serve()
    topics = _j(c, "GET /topics")["issuers"]
    shared = next(x for x in topics if x["key"] == "id:secret42")
    assert (shared["name"], shared["publicKey"], shared["hasRun"]) == (
        "Shared Public",
        "name:Shared Public",
        True,
    )
    assert next(x for x in topics if x["key"] == "id:xq")["publicKey"] is None
    spub = _new(c)
    ev = _j(c, f"POST /sessions/{spub}/evidence-check", {"issuerKey": shared["publicKey"]})
    assert (ev["outcome"], ev["runFolder"], ev["privateInput"]) == ("use_run", "P2", False)
    hidden = _j(c, f"POST /sessions/{spub}/evidence-check", {"issuerKey": shared["key"]})
    assert (hidden["outcome"], hidden["runFolder"]) == ("draft_run", None)


def test_propose_draft_rejects_colliding_library_name_with_generic_refusal(cr1_case: Any) -> None:
    c = cr1_case(listen=False)
    with closing(library_store.open_db(c.layout.engine / "library")) as ldb, ldb:
        ldb.execute(
            "UPDATE runs SET case_kind='private', issuer_id=NULL, issuer_name='Secret Co', "
            "recorded_name='Secret Co' WHERE folder='N1'"
        )
    c.serve()
    spub, aid = _new(c), c.sessions["admin"][0].id
    _, t2 = _tool_deps(c)
    pr = {t.name: t for t in iq_tools_s2.tools(t2)}["propose_run_draft"].run

    def _req(nm: str) -> dict[str, str]:
        return {"issuer_key": f"name:{nm}", "issuer_name": nm, "purpose": "credit_snapshot"}

    pub_ctx = runner.ToolContext(aid, spub, "public", ())
    for raw_name in ("Example P", "example p"):
        res = pr(_req(raw_name), pub_ctx)
        assert res.label == "public" and res.text == "Invalid run draft request."
    q_res, n_res = pr(_req("Example Q"), pub_ctx), pr(_req("NoSuchIssuer"), pub_ctx)
    s_res = pr(_req("Secret Co"), pub_ctx)
    q_body, n_body, s_body = json.loads(q_res.text), json.loads(n_res.text), json.loads(s_res.text)
    assert q_res.label == n_res.label == s_res.label == "public"
    assert s_res.text != "Reading this would turn the chat private."
    for body in (q_body, n_body, s_body):
        assert (body["created"], body["label"], body["state"]) == (True, "public", "draft")
    with closing(sqlite3.connect(c.layout.engine / "library" / "library.db")) as ldb:
        digs = dict(ldb.execute("SELECT folder, delivery_sha256 FROM runs").fetchall())
    att = f"POST /sessions/{spub}/run-drafts/{q_body['draftId']}/attach"
    _j(c, att, {"runId": "Q1", "deliveryDigest": digs["Q1"]}, 400)
    with chat_store.ChatStore(c.folder).write() as db:
        spriv = chat.new_session(
            db, aid, "copilot-luna-xhigh", context_bytes=0, label="private", now=NOW
        ).id
    priv_ctx = runner.ToolContext(aid, spriv, "private", ())
    for raw_name in ("Example Q", "example q", "secret co"):
        res = pr(_req(raw_name), priv_ctx)
        assert res.label == "public" and res.text == "Invalid run draft request."
    with chat_store.ChatStore(c.folder).read() as db:
        pub_keys = db.execute(
            "SELECT issuer_key FROM iq_run_drafts WHERE session_id=? ORDER BY issuer_key",
            (spub,),
        ).fetchall()
        assert [row[0] for row in pub_keys] == [
            "name:Example Q",
            "name:NoSuchIssuer",
            "name:Secret Co",
        ]
        assert not db.execute("SELECT 1 FROM iq_run_drafts WHERE session_id=?", (spriv,)).fetchone()
