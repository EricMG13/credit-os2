"""Causal tests for IQ pre-merge hardening findings PM-1..PM-5 and L-4."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.accounts import sessions as acct_sessions
from deploy_workflow.accounts import store as acct_store
from deploy_workflow.credit_os import library_store
from deploy_workflow.iq import chains, chat, chat_store, files, holds, labels, skill_prompts, spend
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.release import ReleaseOutcome, release_result
from deploy_workflow.iq.signal_carry import ToolResult
from deploy_workflow.signal import issuers as sig_iss
from deploy_workflow.signal import store as sig_store
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_chat
from tests import test_iq_release as tr

pytest_plugins = ["test_iq_chat_http_wiring"]
NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
P, Q = "id:xp", "id:xq"


def _ok_script(text: str = "ok") -> scripted.Script:
    return scripted.Script([scripted.Delta(text), scripted.Charge("r1", 10**11), scripted.Idle()])


def _j(c: Case, ep: str, b: Any = None, want: int = 200, who: str = "admin") -> Any:
    st, res, raw = c.call(*ep.split(" ", 1), b, who=who)
    assert st == want, raw
    return res


def _new(c: Case, who: str = "admin") -> tuple[str, int]:
    res = _j(c, "POST /sessions", {}, 201, who=who)
    return str(res["id"]), int(res["rev"])


def _receipt(c: Case, sid: str, query: dict[str, str], who: str = "admin") -> dict[str, str]:
    reply = _j(c, f"POST /sessions/{sid}/evidence-check", query, who=who)
    return {"readinessReceiptId": reply["readinessReceiptId"]}


@pytest.fixture
def v2_case(iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch) -> Any:
    def start(listen: bool = True, limit: str = "150.00", scripts: Any = None) -> Case:
        monkeypatch.setattr(holds, "worst_case_call", lambda _m: Decimal("1.00"))
        c = iq_service(listen=False)
        iq_store.Store(c.folder)
        sp, aid = spend.Spend(call=lambda _m: Decimal("1.00")), c.sessions["admin"][0].id
        with chat_store.ChatStore(c.folder).write() as db:
            sp.set_budget(db, aid, Decimal(limit), "copilot-luna-xhigh", actor_id=aid, now=NOW)

        def select(text: str) -> scripted.Script:
            return (scripts or {}).get(skill_prompts.header_key(text) or text, scripted.Script([]))

        return c.serve(iq_client_factory=scripted.factory(select)) if listen else c

    return start


def _private_covenants_request(c: Case) -> tuple[str, dict[str, Any]]:
    with chat_store.ChatStore(c.folder).write() as db:
        sid = chat.new_session(
            db,
            c.sessions["admin"][0].id,
            holds.DEFAULT_MODEL,
            context_bytes=0,
            label="private",
            now=NOW,
        ).id
    with closing(library_store.open_db(c.layout.engine / "library")) as db, db:
        payload = library_store.get_run_payload(db, "Q1")
        assert payload is not None
        payload["run"]["termsVersion"] = "DOC-Q1"
        db.execute(
            "UPDATE run_payloads SET payload_zlib=? WHERE folder='Q1'",
            (library_store._pack(payload),),
        )
    query = {"issuerKey": Q, "termsVersion": "DOC-Q1"}
    req = {
        "skills": ["earnings-refresh", "covenants"],
        "topics": [Q],
        "mode": "auto",
        "acceptPrivate": True,
        "termsVersion": query["termsVersion"],
    }
    return sid, req | _receipt(c, sid, query)


def test_pm1_continue_rev_conflict_and_validation_before_seat(
    v2_case: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = v2_case(scripts={"/earnings-refresh id:xq": _ok_script()})
    monkeypatch.setattr(iq_runner.Runner, "start", lambda *_a: None)
    sid, req = _private_covenants_request(c)
    ch = _j(c, f"POST /sessions/{sid}/chains", req, 201)
    cid = ch["id"]
    vf = {"direction": "OW", "what_would_change": "L"}
    go = _j(
        c,
        f"POST /sessions/{sid}/chains/{cid}/continue",
        {"rev": 1, "viewFirst": vf, "acceptPrivate": True},
    )
    assert (go["status"], go["chain"]["rev"]) == ("running", 2)
    m0 = int(go["messageId"])

    seats: list[int] = []
    orig_seat = iq_chat._check_seat

    def race_seat(deps: Any, aid: int, model: str) -> int | None:
        seats.append(aid)
        with chat_store.ChatStore(c.folder).write() as db:
            chat.begin_send(db, m0, chat.acquire_generation(db, m0) or 1, 8, now=NOW)
            chat.set_state(db, m0, "streaming", now=NOW)
            deps.spend.finish(db, m0, "complete", now=NOW)
            chains.on_step_finished(db, m0, "ready", now=NOW)
        return orig_seat(deps, aid, model)

    monkeypatch.setattr(iq_chat, "_check_seat", race_seat)
    sends: list[str] = []
    orig_send = spend.Spend.send

    def spy_send(self_sp: Any, *args: Any, **kwargs: Any) -> Any:
        sends.append(str(kwargs.get("text", "")))
        return orig_send(self_sp, *args, **kwargs)

    monkeypatch.setattr(spend.Spend, "send", spy_send)
    picks: list[Any] = []
    orig_picks = iq_chat.resolve_topic_picks

    def spy_picks(*args: Any, **kwargs: Any) -> Any:
        picks.append(args[4] if len(args) > 4 else kwargs.get("tids"))
        return orig_picks(*args, **kwargs)

    monkeypatch.setattr(iq_chat, "resolve_topic_picks", spy_picks)
    ct = f"/sessions/{sid}/chains/{cid}/continue"
    bad = _j(c, f"POST {ct}", {"rev": 2, "confirmStepIdx": -1}, 400)
    assert bad["error"] == "invalid_request" and seats == [] and picks == []
    too_long = _j(c, f"POST {ct}", {"rev": 2, "stepPrompt": "x" * 2001}, 400)
    assert too_long["error"] == "invalid_request" and seats == [] and picks == []
    r409 = _j(c, f"POST {ct}", {"rev": 3}, 409)
    assert r409["error"] == "revision_conflict"
    assert seats == [] and picks == [] and sends == []
    race = _j(c, f"POST {ct}", {"rev": 2}, 409)
    assert race["error"] == "revision_conflict"
    assert seats == [c.sessions["admin"][0].id] and sends == []
    assert race["chain"]["rev"] == 3 and race["chain"]["steps"][0]["state"] == "ready"
    seats.clear()
    picks.clear()
    stale = _j(c, f"POST {ct}", {"rev": 99}, 409)
    assert stale["error"] == "revision_conflict"
    assert seats == [] and picks == [] and sends == []


def test_pm2_concurrent_view_first_toctou(v2_case: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    c = v2_case(scripts={"/earnings-refresh id:xp": _ok_script()})
    (sa, ra), (spub, _) = _new(c), _new(c)
    cs = chat_store.ChatStore(c.folder)
    kw = {"replaces": None, "accept_private": True, "now": NOW}
    files.attach(cs, c.folder, sa, rev=ra, name="secret-m.txt", data=b"42.75", mark="private", **kw)
    req = {"skills": ["earnings-refresh"], "topics": [P], "mode": "auto"}
    req.update(_receipt(c, spub, {"issuerKey": P}))
    ch = _j(c, f"POST /sessions/{spub}/chains", req, 201)
    cid = ch["id"]
    ct = f"/sessions/{spub}/chains/{cid}/continue"
    sends: list[str] = []
    started: list[str] = []
    orig_send = spend.Spend.send

    def spy_send(self_sp: Any, *args: Any, **kwargs: Any) -> Any:
        sends.append(str(kwargs.get("text", "")))
        return orig_send(self_sp, *args, **kwargs)

    monkeypatch.setattr(spend.Spend, "send", spy_send)
    monkeypatch.setattr(iq_runner.Runner, "start", lambda _s, sid, _m: started.append(sid))
    orig_seat = iq_chat._check_seat
    filled = False

    def race_view_first(deps: Any, aid: int, model: str) -> int | None:
        nonlocal filled
        if not filled:
            filled = True
            for pt, txt in (("direction", "OW"), ("what_would_change", "L")):
                _j(
                    c,
                    f"POST /sessions/{spub}/view-first",
                    {"point": pt, "text": txt, "chainId": cid},
                    201,
                )
        return orig_seat(deps, aid, model)

    monkeypatch.setattr(iq_chat, "_check_seat", race_view_first)
    body = {"rev": ch["rev"], "stepPrompt": "Check 42.75", "acknowledgePrivateWarning": False}
    r409 = _j(c, f"POST {ct}", body, 409)
    assert r409["error"] == "revision_conflict"
    assert sends == [] and started == []
    st, wb, raw = c.call("POST", ct, body | {"rev": r409["chain"]["rev"]}, who="admin")
    assert (st, wb["error"], wb["matchedCount"]) == (409, "private_figure_warning", 1)
    assert "42.75" not in raw and "secret-m" not in raw and sends == [] and started == []


def test_pm2_continue_step_prompt_private_warning(
    v2_case: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = v2_case(scripts={"/earnings-refresh id:xp": _ok_script()})
    (sa, ra), (spub, _) = _new(c), _new(c)
    cs = chat_store.ChatStore(c.folder)
    kw = {"replaces": None, "accept_private": True, "now": NOW}
    files.attach(cs, c.folder, sa, rev=ra, name="secret-m.txt", data=b"42.75", mark="private", **kw)
    req = {"skills": ["earnings-refresh"], "topics": [P], "mode": "grill"}
    req.update(_receipt(c, spub, {"issuerKey": P}))
    ch = _j(c, f"POST /sessions/{spub}/chains", req, 201)
    ct = f"/sessions/{spub}/chains/{ch['id']}/continue"
    seats: list[int] = []
    orig_seat = iq_chat._check_seat
    monkeypatch.setattr(
        iq_chat, "_check_seat", lambda d, aid, m: (seats.append(aid), orig_seat(d, aid, m))[1]
    )
    evf = _j(c, f"POST {ct}", {"rev": ch["rev"], "stepPrompt": "Check 42.75"}, 409)
    assert evf["error"] == "view_first_required"
    vf = {"direction": "OW", "what_would_change": "L"}
    gb_body = {"rev": evf["chain"]["rev"], "viewFirst": vf, "stepPrompt": "Check 42.75"}
    gb = _j(c, f"POST {ct}", gb_body)
    assert (gb["status"], gb["cause"]) == ("needs_you", "confirm")
    seats.clear()
    warn_body = {"rev": gb["chain"]["rev"], "confirmStepIdx": 0, "stepPrompt": "Check 42.75"}
    st, wb, raw = c.call("POST", ct, warn_body, who="admin")
    assert (st, wb["error"], wb["matchedCount"]) == (409, "private_figure_warning", 1)
    assert not wb["scanIncomplete"] and seats == []
    assert "42.75" not in raw and "secret-m" not in raw and sa not in raw
    go = _j(c, f"POST {ct}", warn_body | {"acknowledgePrivateWarning": True})
    assert go["status"] == "running"
    msgs = _j(c, f"GET /sessions/{spub}")["messages"]
    assert "private_figure_warning" in msgs[-2]["flags"]


def test_pm3_live_account_recheck_after_check_seat(
    v2_case: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = v2_case(listen=False)
    adm2_id = c.sessions["admin2"][0].id
    with chat_store.ChatStore(c.folder).write() as db:
        sp = spend.Spend(call=lambda _m: Decimal("1.00"))
        sp.set_budget(
            db, adm2_id, Decimal("150.00"), "copilot-luna-xhigh", actor_id=adm2_id, now=NOW
        )
    c.serve()
    (s1, r1), (s2, _) = _new(c, who="admin"), _new(c, who="admin2")
    req = {"skills": ["earnings-refresh"], "topics": [P], "mode": "auto"}
    req.update(_receipt(c, s2, {"issuerKey": P}, who="admin2"))
    ch2 = _j(c, f"POST /sessions/{s2}/chains", req, 201, who="admin2")
    started: list[str] = []
    monkeypatch.setattr(iq_runner.Runner, "start", lambda _s, sid, _m: started.append(sid))
    orig_seat = iq_chat._check_seat

    def disable_or_revoke(deps: Any, aid: int, model: str) -> int | None:
        with closing(acct_store.open_db(c.folder)) as adb:
            if aid == adm2_id:
                acct_sessions.end_session(adb, c.clients["admin2"].token or "")
            else:
                acct_store.disable_account(adb, aid)
        return orig_seat(deps, aid, model)

    monkeypatch.setattr(iq_chat, "_check_seat", disable_or_revoke)
    r_msg = _j(c, f"POST /sessions/{s1}/messages", {"rev": r1, "text": "hi"}, 401)
    assert r_msg["error"] == "unauthorized"
    vf = {"direction": "OW", "what_would_change": "L"}
    ct2 = f"/sessions/{s2}/chains/{ch2['id']}/continue"
    r_cont = _j(c, f"POST {ct2}", {"rev": ch2["rev"], "viewFirst": vf}, 401, who="admin2")
    assert r_cont["error"] == "unauthorized" and started == []
    with chat_store.ChatStore(c.folder).read() as db:
        assert db.execute("SELECT count(*) FROM holds").fetchone()[0] == 0


def test_pm4_release_result_allows_private_file_in_private_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, _sig_dir, deps = tr._setup_iq(tmp_path, monkeypatch)
    tr._forbid_signal_open(monkeypatch)
    with cs.write() as db:
        s_priv, m_priv, h_priv = tr._started(db, private=True)
        s_pub, m_pub, h_pub = tr._started(db, private=False)
        q_ins = (
            "INSERT INTO files (session_id, name, sha256, size, mark, state) "
            "VALUES (?, 'f.txt', 'h', 1, 'private', 'attached') RETURNING id"
        )
        f_priv = int(db.execute(q_ins, (s_priv,)).fetchone()[0])
        f_pub = int(db.execute(q_ins, (s_pub,)).fetchone()[0])
    r_priv = ToolResult("private", "Private reading", (), "host")
    r_pub = ToolResult("public", "Public reading", (), "host")
    object.__setattr__(r_priv, "cites", (chat.Cite("P", None, None, f_priv),))
    object.__setattr__(r_pub, "cites", (chat.Cite("P", None, None, f_pub),))
    assert release_result(deps, s_priv, m_priv, r_priv, h_priv) == ReleaseOutcome(
        "Private reading", 2
    )
    assert release_result(deps, s_pub, m_pub, r_pub, h_pub) == ReleaseOutcome(
        labels.FILE_REPLACED, 2
    )


def test_pm5_unlinked_signal_issuer_and_plan_topic_validation(v2_case: Any) -> None:
    c = v2_case()
    sid, rev = _new(c)
    pl = {"skills": ["earnings-refresh"], "topics": ["name:Example Z"], "mode": "auto"}
    assert _j(c, f"POST /sessions/{sid}/chains/plan", pl, 400)["error"] == "unknown_topic"
    with closing(sig_store.open_db(c.layout.root)) as sdb:
        sig_iss.add_issuer(sdb, sig_iss.Form("Example Z", ("XZ Alias",)), "Admin")
    tp = _j(c, "GET /topics")["issuers"]
    assert any(x["key"] == "name:Example Z" and not x["hasRun"] for x in tp)
    pl.update(_receipt(c, sid, {"issuerKey": "name:Example Z"}))
    planned = _j(c, f"POST /sessions/{sid}/chains/plan", pl)
    assert planned["steps"][0]["topicKey"] == "name:Example Z"
    created = _j(c, f"POST /sessions/{sid}/chains", pl, 201)
    assert created["steps"][0]["topicKey"] == "name:Example Z"
    msg = {"rev": rev, "text": "@Example Z check", "topicIds": ["name:Example Z"]}
    assert _j(c, f"POST /sessions/{sid}/messages", msg, 202)["rev"] == rev + 1
    bad = {"skills": ["earnings-refresh"], "topics": ["name:Nonexistent"], "mode": "auto"}
    assert _j(c, f"POST /sessions/{sid}/chains/plan", bad, 400)["error"] == "unknown_topic"
    assert _j(c, f"POST /sessions/{sid}/chains", bad, 400)["error"] == "unknown_topic"


def test_l4_continue_will_not_fit_returns_chain(
    v2_case: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = v2_case()
    sid, _ = _new(c)
    req = {"skills": ["earnings-refresh"], "topics": [P], "mode": "auto"}
    req.update(_receipt(c, sid, {"issuerKey": P}))
    ch = _j(c, f"POST /sessions/{sid}/chains", req, 201)
    vf = {"direction": "OW", "what_would_change": "L"}
    monkeypatch.setattr(holds, "fits", lambda *_a: False)
    ct = f"/sessions/{sid}/chains/{ch['id']}/continue"
    r413 = _j(c, f"POST {ct}", {"rev": ch["rev"], "viewFirst": vf}, 413)
    assert r413["error"] == "will_not_fit"
    assert r413["message"] == iq_chat.CODES["will_not_fit"][1]
    assert r413["chain"]["state"] == "stopped"
