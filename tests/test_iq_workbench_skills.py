"""Independent checks for workbench skill admission and prepared-input accounting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.iq import chains, chat, holds, skills_catalog, turn_prepare, workbench_schema
from deploy_workflow.iq import runner as iq_runner
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend, _turn_bytes
from deploy_workflow.model import pricing
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_chat
from tests import test_iq_chat_v2_http as _v2_http
from tests.test_iq_chat_v2_http import NOW, _j, _new, _poll
from tests.test_iq_runner_chain_hooks import _Rig

v2_service = _v2_http.v2_service

pytest_plugins = ["test_iq_chat_http_wiring"]
_MODEL = holds.DEFAULT_MODEL
Service = Callable[..., Case]


def test_catalog_contract() -> None:
    active = """set-up-issuer whats-changed frame-question check-evidence draft-run
    earnings-refresh earnings-quality liquidity covenants relative-value doubt-check tear-sheet"""
    assert {s.id for s in skills_catalog.SKILLS if s.available} == set(active.split())
    eligible = {s.id for s in skills_catalog.SKILLS if skills_catalog.is_direct_send_eligible(s)}
    assert eligible == {"set-up-issuer", "frame-question", "check-evidence"}


def test_direct_skill_and_audit_projection(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = scripted.Script([scripted.Delta("Framed."), scripted.Idle()])
    case = v2_service(False).serve(iq_client_factory=scripted.factory(lambda _: script))
    store = ChatStore(case.folder)
    empty, _ = _new(case)
    with store.write() as db:
        db.execute("DELETE FROM sessions WHERE id = ?", (empty,))
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    send = f"POST {path}/messages"
    question = "Frame this for comité."
    body: dict[str, Any] = {"rev": rev, "text": question, "skillIds": ["frame-question"]}
    for skill in ("whats-changed", "earnings-refresh", "draft-run", "set-up-desk", "check-numbers"):
        error = _j(case, send, body | {"skillIds": [skill]}, 409)["error"]
        assert error == "skill_requires_workflow"
    for bad in ("frame-question", [" "], [42], ["not-a-skill"]):
        assert _j(case, send, body | {"skillIds": bad}, 400)["error"] == "invalid_request"
    _j(case, send, body | {"skillIds": ["set-up-issuer", "frame-question"]}, 409)
    _j(case, send, body | {"topicIds": ["id:xp", "id:xq"]}, 400)
    with monkeypatch.context() as patch:
        patch.setattr(workbench_schema, "has_workbench_tables", lambda _: False)
        assert _j(case, send, body, 409)["error"] == "iq_unavailable"
    assert _j(case, f"GET {path}")["messages"] == []
    body["topicIds"] = ["id:xp"]
    with monkeypatch.context() as patch:
        patch.setattr(iq_chat, "_check_seat", lambda *_: 1)
        assert _j(case, send, body, 413)["error"] == "will_not_fit"
    body["rev"] = _j(case, f"GET {path}")["rev"]
    _j(case, send, body, 202)
    messages = _poll(case, path, 4)["messages"]
    analyst, answer = messages[-2:]
    assert analyst["body"] == question and "skillIds" not in analyst
    assert answer["skillIds"] == ["frame-question"]
    assert answer["isChainStep"] is False and answer["skillTopicId"] == "id:xp"
    with store.read() as db:
        sql = "SELECT model_prompt, system_delta_bytes FROM turn_inputs WHERE message_id=?"
        prompt, delta = db.execute(sql, (answer["id"],)).fetchone()
        assert delta == 0
        assert prompt.startswith("SKILL: /frame-question id:xp\n")
        assert prompt.endswith(f"\n\nAnalyst request:\n{question}")
    audit = _j(case, f"POST {path}/read", {"reason": "Review"}, who="admin2")
    assert set(audit) == {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
    extra = {"skillIds", "isChainStep", "skillTopicId"}
    assert audit["messages"] == [{k: v for k, v in m.items() if k not in extra} for m in messages]


@pytest.mark.parametrize("old_tools", [False, True])
def test_prepared_context_ceiling(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch, old_tools: bool
) -> None:
    factory = scripted.factory(lambda _: scripted.Script([scripted.Idle()]))
    case = v2_service(False).serve(iq_client_factory=factory)
    store = ChatStore(case.folder)
    sid, _ = _new(case)
    owner = case.sessions["admin"][0].id
    with store.write() as db:
        base = chat.session(db, sid).context_bytes
        prior = 142 + (base - len(iq_chat.SYSTEM.encode("utf-8")) if old_tools else 0)
        legacy = chat.new_session(db, owner, _MODEL, context_bytes=prior, now=NOW)
        _, prior_answer = chat.add_turn(
            db, legacy, text="é" * 179, pins=(), raise_private=False, now=NOW
        )
        chat.set_state(db, prior_answer.id, "stopped", now=NOW)
        legacy = chat.session(db, legacy.id)
    assert legacy.context_bytes == prior + 358
    text = "ééééé"
    target = base + 358 + 298 + len(text.encode())
    for _ in range(2):
        if not holds.fits(_MODEL, target + 1, pricing.handoff_input_bound(_MODEL, target)):
            break
        text, target = text + "x", target + 1
    seat = pricing.handoff_input_bound(_MODEL, target)
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: seat)
    path = f"/sessions/{legacy.id}"
    body = {"rev": legacy.rev, "text": text, "skillIds": ["frame-question"]}
    refused = _j(case, f"POST {path}/messages", body | {"text": text + "x"}, 413)
    assert refused["error"] == "will_not_fit"
    with store.read() as db:
        assert db.execute("SELECT count(*) FROM turn_inputs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM session_context_state").fetchone()[0] == 0
        current = chat.session(db, legacy.id)
        assert current.context_bytes == legacy.context_bytes
    _j(case, f"POST {path}/messages", body | {"rev": current.rev}, 202)
    rev = _poll(case, path, 6)["rev"]
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: None)
    _j(case, f"POST {path}/messages", {"rev": rev, "text": "Zoë"}, 202)
    _poll(case, path, 8)
    with store.read() as db:
        assert chat.session(db, legacy.id).context_bytes == target + 4
        rows = db.execute("SELECT input_bytes, system_delta_bytes FROM turn_inputs ORDER BY 1 DESC")
        assert [tuple(row) for row in rows] == [(target - base - 358, base - prior), (4, 0)]


@pytest.mark.parametrize("question", [None, "Give maturities extra weight."])
def test_continuation_and_cold_runner_reload(tmp_path: Path, question: str | None) -> None:
    script = scripted.Script([scripted.Delta("Framed."), scripted.Idle()])
    with _Rig(tmp_path, {"/frame-question id:xp": script}) as rig:
        with rig.store.write() as db:
            base, system = rig.runner.base_bytes, rig.runner.system
            dest = chat.continue_into(
                db, rig.session.id, model=_MODEL, base_bytes=base, opening="Cash flow €", now=NOW
            )
            spec = chains.ChainSpec(("frame-question",), ("id:xp",), "auto", Decimal(16), None)
            plan = chains.plan_chain(spec)
            chain = chains.start_chain(db, session_id=dest.id, owner_id=1, plan=plan, now=NOW).chain
            req = chains.AdvanceRequest(chain.id, 1, chain.rev, system=system, base_bytes=base)
            pick = replace(req, step_prompt=question, topic_label="Example P")
            mid = chains.advance_next_step(db, rig.spend, pick, now=NOW).message_id
        rig.runner = replace(rig.runner, store=ChatStore(tmp_path))
        assert mid is not None and rig.go_step(mid, dest.id) == "complete"
        sdk = rig.clients[0].sessions[-1]
        with rig.store.read() as db:
            opening, analyst, answer = chat.transcript(db, dest.id)
            assert opening.body == "Cash flow €"
            assert analyst.body == (question or "Frame Question — Example P")
            row = db.execute("SELECT * FROM turn_inputs WHERE message_id = ?", (mid,)).fetchone()
            assert row["model_prompt"] in sdk.sent
            assert row["model_prompt"].startswith("SKILL: /frame-question id:xp\n\nInstructions:")
            if question:
                assert row["model_prompt"].endswith("\n\nAnalyst request:\n" + question)
            assert answer.body == "Framed."
            assert row["chain_step_ref"] == f"{chain.id}:0" and row["system_delta_bytes"] == 315
            current = chat.session(db, dest.id)
            assert current.context_bytes == dest.context_bytes + row["input_bytes"] + 322


def test_legacy_summary_admission(v2_service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    case = v2_service()
    store = ChatStore(case.folder)
    sid, _ = _new(case)
    with store.write() as db:
        base = chat.session(db, sid).context_bytes - 301
        legacy = chat.continue_into(db, sid, model=_MODEL, base_bytes=base, opening="€", now=NOW)
        chat.set_fork_sdk_session(db, legacy.id, "retained")
    path, req = f"/sessions/{legacy.id}/continue", {"rev": legacy.rev}
    seat = pricing.handoff_input_bound(_MODEL, legacy.context_bytes + 123)
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: seat)
    _j(case, f"POST {path}", req, 201)
    with store.read() as db:
        assert db.execute("SELECT count(*) FROM session_context_state").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM turn_inputs").fetchone()[0] == 0
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: None)
    monkeypatch.setattr(iq_runner.Runner, "start", lambda *_: None)
    summary = _j(case, f"POST {path}", {"rev": legacy.rev + 1}, 202)
    with store.read() as db:
        row = db.execute("SELECT * FROM turn_inputs WHERE message_id = ?", (summary["messageId"],))
        assert row.fetchone()["system_delta_bytes"] == 616
        assert db.execute("SELECT session_id FROM session_context_state").fetchone()[0] == legacy.id
        assert chat.session(db, legacy.id).context_bytes == legacy.context_bytes + 739


def test_private_chain_refusals_preserve_legacy_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _Rig(tmp_path, {}) as rig:
        sid, skill = rig.session.id, "frame-question"
        plan = chains.plan_chain(chains.ChainSpec((skill,), ("id:xp",), "auto", Decimal(16), None))
        prompt = "Examine comité maturities"
        with monkeypatch.context() as patch, rig.store.write() as db:
            patch.setattr(workbench_schema, "has_workbench_tables", lambda _: False)
            ch = chains.start_chain(db, session_id=sid, owner_id=1, plan=plan, now=NOW).chain
            req = chains.AdvanceRequest(ch.id, 1, ch.rev, step_prompt=prompt)
            old = chains.advance_next_step(db, rig.spend, req, now=NOW).message_id or 0
        with rig.store.write() as db:
            gen = chat.acquire_generation(db, old)
            assert gen is not None and chat.begin_send(db, old, gen, 2, now=NOW)
        rig.runner.recover()
        with rig.store.write() as db:
            assert not db.execute("SELECT 1 FROM turn_inputs").fetchone()
            meta = ([skill], True, None)
            assert turn_prepare.owner_metadata(db, sid)[old] == meta
            rev = chains._load_chain(db, ch.id).rev
            req = chains.AdvanceRequest(ch.id, 1, rev, accept_private=True, private_pick=True)
            expensive = Spend(call=lambda _: Decimal(100))
            for seat, cause in ((None, "monthly budget"), (1, "too long for its model")):
                private = replace(req, rev=rev, seat_tokens=seat, topic_label="Private Target Co")
                result = chains.advance_next_step(db, expensive, private, now=NOW)
                assert (result.status, result.cause) == ("refused", cause)
                assert [m.body for m in chat.transcript(db, sid)[-2:]] == ["Frame Question", ""]
                assert chat.session(db, sid).label == "public"
                rev = result.chain.rev
            req = chains.AdvanceRequest(ch.id, 1, rev)
            retried = chains.advance_next_step(db, rig.spend, req, now=NOW)
            assert retried.message_id is not None and retried.message_id != old
            assert turn_prepare.owner_metadata(db, sid) == {old: meta, retried.message_id: meta}
            sql = "SELECT model_prompt, input_bytes FROM turn_inputs WHERE message_id = ?"
            assert [tuple(r) for r in db.execute(sql, (old,))] == [(prompt, 26)]


@pytest.mark.parametrize(
    ("value", "error"), [(True, TypeError), (-1, ValueError), (1.0, TypeError), ("3", TypeError)]
)
def test_prepared_byte_validation(value: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        _turn_bytes("Question", value)
