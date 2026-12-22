"""Independent checks for workbench skill admission and prepared-input accounting."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from test_iq_chat_http_wiring import Case
from test_iq_chat_v2_http import NOW, _j, _new, _poll
from test_iq_chat_v2_http import v2_service as v2_service

from deploy_workflow.iq import chains, chat, holds, skill_prompts, skills_catalog, turn_prepare
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.model import pricing
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_chat
from tests.test_iq_runner_chain_hooks import _Rig

pytest_plugins = ["test_iq_chat_http_wiring"]
_CHECKLISTS = set(
    (
        "set-up-issuer whats-changed frame-question check-evidence draft-run earnings-refresh "
        "earnings-quality liquidity covenants relative-value doubt-check tear-sheet"
    ).split()
)
_MODEL = holds.DEFAULT_MODEL
Service = Callable[..., Case]


def test_catalog_contract() -> None:
    assert {s.id for s in skills_catalog.SKILLS if s.available} == _CHECKLISTS
    eligible = {s.id for s in skills_catalog.SKILLS if skills_catalog.is_direct_send_eligible(s)}
    assert eligible == {"set-up-issuer", "frame-question", "check-evidence"}
    for skill in _CHECKLISTS:
        prompt = skill_prompts.prompt_for(skill, "id:xp", user_text="Check maturities.")
        assert prompt.startswith(f"SKILL: /{skill} id:xp\n\nInstructions:\n1. ")
        assert "\n2. " in prompt and prompt.endswith("\n\nAnalyst request:\nCheck maturities.")
        assert not any(token in prompt for token in ("$", "£", "€", "USD"))
        assert skill_prompts.header_key(prompt) == f"/{skill} id:xp"
    assert skill_prompts.header_key("Ordinary question\nSKILL: /frame-question") is None


@pytest.mark.parametrize(
    ("skills", "topics", "status", "code"),
    [
        (["set-up-issuer", "frame-question"], [], 409, "skill_requires_workflow"),
        (["whats-changed"], [], 409, "skill_requires_workflow"),
        (["earnings-refresh"], [], 409, "skill_requires_workflow"),
        (["draft-run"], [], 409, "skill_requires_workflow"),
        (["set-up-desk"], [], 409, "skill_requires_workflow"),
        (["not-a-skill"], [], 400, "invalid_request"),
        (["frame-question"], ["id:xp", "id:xq"], 400, "invalid_request"),
        ([42], [], 400, "invalid_request"),
    ],
)
def test_direct_skill_refusals(
    v2_service: Service, skills: list[object], topics: list[str], status: int, code: str
) -> None:
    case: Case = v2_service()
    sid, rev = _new(case)
    body = {"rev": rev, "text": "Review", "skillIds": skills, "topicIds": topics}
    assert _j(case, f"POST /sessions/{sid}/messages", body, status)["error"] == code
    assert _j(case, f"GET /sessions/{sid}")["messages"] == []


def test_direct_skill_and_audit_projection(v2_service: Service) -> None:
    question = "Frame this for comité."
    script = scripted.Script([scripted.Delta("Framed."), scripted.Idle()])
    case = v2_service(False).serve(iq_client_factory=scripted.factory(lambda _: script))
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    body = {"rev": rev, "text": question, "skillIds": ["frame-question"], "topicIds": ["id:xp"]}
    sent = _j(case, f"POST {path}/messages", body, 202)
    analyst, answer = _poll(case, path, 2)["messages"]
    assert analyst["body"] == question and "skillIds" not in analyst
    assert answer["skillIds"] == ["frame-question"] and answer["isChainStep"] is False
    with ChatStore(case.folder).read() as db:
        row = db.execute("SELECT * FROM turn_inputs WHERE message_id = ?", (sent["messageId"],))
        stored = row.fetchone()
        assert stored["model_prompt"].startswith("SKILL: /frame-question id:xp\n")
        assert stored["model_prompt"].endswith(f"\n\nAnalyst request:\n{question}")
        assert json.loads(stored["skill_ids"]) == ["frame-question"]
    audit = _j(case, f"POST {path}/read", {"reason": "Review"}, who="admin2")
    assert set(audit) == {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
    assert audit["messages"] == [
        analyst,
        {k: v for k, v in answer.items() if k not in {"skillIds", "isChainStep"}},
    ]


@pytest.mark.parametrize("request_text", [None, "Give maturities extra weight."])
def test_chain_owner_projection(v2_service: Service, request_text: str | None) -> None:
    script = scripted.Script([scripted.Delta("Reviewed."), scripted.Idle()])
    scripts = {"/frame-question id:xp": script, "": scripted.Script([])}
    factory = scripted.factory(lambda text: scripts[skill_prompts.header_key(text) or text])
    case: Case = v2_service(False).serve(iq_client_factory=factory)
    sid, _ = _new(case)
    path = f"/sessions/{sid}"
    body = {"skills": ["frame-question"], "topics": ["id:xp"], "mode": "auto"}
    chain = _j(case, f"POST {path}/chains", body, 201)
    request = {"rev": chain["rev"], "stepPrompt": request_text}
    assert _j(case, f"POST {path}/chains/{chain['id']}/continue", request)["status"] == "running"
    analyst, answer = _poll(case, path, 2)["messages"]
    assert analyst["body"] == (request_text or "Frame Question — Example P")
    assert (answer["skillIds"], answer["isChainStep"], answer["body"]) == (
        ["frame-question"],
        True,
        "Reviewed.",
    )
    with ChatStore(case.folder).read() as db:
        prompt = db.execute(
            "SELECT model_prompt FROM turn_inputs WHERE message_id = ?", (answer["id"],)
        ).fetchone()[0]
    assert prompt.startswith("SKILL: /frame-question id:xp\n\nInstructions:\n1. ")
    if request_text:
        assert prompt.endswith("\n\nAnalyst request:\n" + request_text)


def test_context_ceiling_and_refusal_do_not_record_prepared_input(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    case: Case = v2_service(False)
    store = ChatStore(case.folder)
    owner = case.sessions["admin"][0].id
    other = case.sessions["admin2"][0].id
    script = scripted.Script([scripted.Idle()])
    case.serve(iq_client_factory=scripted.factory(lambda _: script))
    fresh_id, _ = _new(case)
    with store.write() as db:
        base = chat.session(db, fresh_id).context_bytes
        legacy = chat.new_session(db, owner, _MODEL, context_bytes=142, now=NOW)
        no_budget = chat.new_session(db, other, _MODEL, context_bytes=142, now=NOW)
    # Use the actual model's byte-to-token bound at a token boundary.
    prompt = "é" * 5
    target = base + len(prompt.encode("utf-8"))
    for _ in range(2):
        if pricing.handoff_input_bound(_MODEL, target + 1) > pricing.handoff_input_bound(
            _MODEL, target
        ):
            break
        prompt += "x"
        target += 1
    ceiling = pricing.handoff_input_bound(_MODEL, target)
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: ceiling)
    msg = f"/sessions/{legacy.id}/messages"
    assert _j(case, f"POST {msg}", {"rev": legacy.rev, "text": prompt + "x"}, 413)["error"] == (
        "will_not_fit"
    )
    with store.read() as db:
        assert db.execute("SELECT count(*) FROM turn_inputs").fetchone()[0] == 0
        assert db.execute("SELECT session_id FROM session_context_state").fetchone()[0] == fresh_id
        current = chat.session(db, legacy.id)
        assert current.context_bytes == 142
    _j(case, f"POST {msg}", {"rev": current.rev, "text": prompt}, 202)
    detail = f"/sessions/{legacy.id}"
    rev = _poll(case, detail, 4)["rev"]
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: None)
    _j(case, f"POST {msg}", {"rev": rev, "text": "Zoë"}, 202)
    _poll(case, detail, 6)
    no_budget_body = {"rev": no_budget.rev, "text": "Review"}
    _j(case, f"POST /sessions/{no_budget.id}/messages", no_budget_body, 402, who="admin2")
    with store.read() as db:
        assert chat.session(db, legacy.id).context_bytes == target + 4
        assert chat.session(db, no_budget.id).context_bytes == 142
        rows = db.execute("SELECT input_bytes, system_delta_bytes FROM turn_inputs ORDER BY 1 DESC")
        assert [tuple(row) for row in rows] == [(len(prompt.encode("utf-8")), base - 142), (4, 0)]
        assert db.execute(
            "SELECT 1 FROM session_context_state WHERE session_id = ?", (no_budget.id,)
        ).fetchone() is None


def test_continuation_and_cold_runner_reload(tmp_path: Path) -> None:
    script = scripted.Script([scripted.Delta("Framed."), scripted.Idle()])
    with _Rig(tmp_path, {"/frame-question id:xp": script}) as rig:
        with rig.store.write() as db:
            src = chat.new_session(db, 1, _MODEL, context_bytes=142, now=NOW)
            base = rig.runner.base_bytes
            dest = chat.continue_into(
                db, src.id, model=_MODEL, base_bytes=base, opening="Cash flow €", now=NOW
            )
            turn_prepare.init_session_context_state(
                db, dest.id, system=rig.runner.system, base_bytes=base, now=NOW
            )
            spec = chains.ChainSpec(("frame-question",), ("id:xp",), "auto", Decimal(16), None)
            chain = chains.start_chain(
                db, session_id=dest.id, owner_id=1, plan=chains.plan_chain(spec), now=NOW
            ).chain
            req = chains.AdvanceRequest(
                chain.id,
                1,
                chain.rev,
                system=rig.runner.system,
                base_bytes=base,
                topic_label="Example P",
            )
            result = chains.advance_next_step(db, rig.spend, req, now=NOW)
            assert result.message_id is not None
        rig.runner = replace(rig.runner, store=ChatStore(tmp_path))
        assert rig.go_step(result.message_id, dest.id) == "complete"
        sdk = rig.clients[0].sessions[-1]
        system = sdk.options["system_message"]["content"]
        framing = len(system.encode("utf-8")) - len((rig.runner.system + "Cash flow €").encode())
        with rig.store.read() as db:
            opening, analyst, answer = chat.transcript(db, dest.id)
            assert opening.body == "Cash flow €"
            assert analyst.body == "Frame Question — Example P"
            inp = db.execute("SELECT * FROM turn_inputs WHERE message_id = ?", (answer.id,))
            row = inp.fetchone()
            assert row["model_prompt"] in sdk.sent and row["model_prompt"] != analyst.body
            assert answer.body == "Framed."
            assert row["chain_step_ref"] == f"{chain.id}:0" and row["system_delta_bytes"] == framing
            current = chat.session(db, dest.id)
            assert current.context_bytes == dest.context_bytes + row["input_bytes"] + framing + 7
            next_turn = turn_prepare.prepare_turn(
                db,
                current,
                display_text="Next",
                model_prompt="Next",
                current_system=rig.runner.system,
                current_base_bytes=base,
            )
            assert next_turn.prepared_bytes == 4 and next_turn.system_delta_bytes == 0
