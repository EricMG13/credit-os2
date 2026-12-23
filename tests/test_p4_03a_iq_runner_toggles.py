"""Per-turn IQ tool policy and follow-up spend at the SDK boundary."""

from decimal import Decimal
from hashlib import sha256

import pytest
import test_iq_runner as base
from iq_1b_fixtures import iq_db

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import (
    chat,
    files,
    install,
    notes_schema,
    outbound,
    outbound_policy,
    runner,
    schema_1b,
    skill_prompts,
    step_holds_schema,
    thesis,
    turn_prepare,
)
from deploy_workflow.iq.spend import Refused, Sent

rig = base.rig
WEB_ASKS = {
    "web_search": {"query": "Public issuer news"},
    "sec_fetch": {"cik": "123", "accession": "0000000123-26-000001", "document": "10q.htm"},
}


def _tool(name, seen, *, requires_cos=False):
    def run(_args, _context):
        seen.append(name)
        return chat.Labelled("Result", "public")

    return runner.Tool(name, "Read evidence.", {}, True, run, requires_cos=requires_cos)


def _start(r, request, *, session_id=None, **toggles):
    with r.store.write() as db:
        session = (
            chat.session(db, session_id)
            if session_id
            else chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)
        )
        prompt = turn_prepare.TurnPrompt(request, request, **toggles)
        prepared = turn_prepare.prepare_turn(db, session, prompt)
        sent = r.spend.send(db, session, rev=session.rev, text=request, **base.SEND)
        assert isinstance(sent, Sent)
        turn_prepare.commit_prepared_in_tx(db, session.id, sent.answer.id, prepared, now=base.NOW)
    r.runner.start(session.id, sent.answer.id)
    return sent.answer


def _public_note(r):
    root = r.store._path.parent
    for family in (schema_1b.FAMILY, thesis.FAMILY, notes_schema.FAMILY):
        install.ensure(root, family)
    at = base.NOW.isoformat()
    with r.store.write() as db:
        db.execute("INSERT INTO ideas VALUES (1, 1, 'Note', '[]', 'draft', 1, ?, ?)", (at, at))
        db.execute(
            "INSERT INTO research_notes VALUES "
            "(1, 'note', 'public', 1, 'draft', NULL, 1, NULL, NULL, NULL, ?, ?)",
            (at, at),
        )
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)
        db.execute("UPDATE sessions SET idea_id = 1 WHERE id = ?", (session.id,))
        assert outbound_policy.policy_for(db, session.id).deny_reason is None
    return session.id


@pytest.mark.parametrize("web_enabled", [False, None])
def test_web_off_reaches_policy_for_both_outbound_calls(rig, monkeypatch, web_enabled):
    calls = [scripted.Call(f"c{i}", name, args) for i, (name, args) in enumerate(WEB_ASKS.items())]
    script = base.script(scripted.TurnStart("t1"), *calls, scripted.Idle())
    r = rig({"Read news": script, "Check again": script})
    session_id = _public_note(r)
    dispatched = []
    r.runner.tools = tuple(_tool(name, dispatched) for name in WEB_ASKS)
    r.runner.hook_policy_for = outbound_policy.policy_for
    details = []
    real_decide = outbound.hook_decision_detail

    def record(*args, **kwargs):
        result = real_decide(*args, **kwargs)
        details.append(result)
        return result

    monkeypatch.setattr(outbound, "hook_decision_detail", record)
    if web_enabled is None:
        answer = r.ask("Read news", session_id)
        with r.store.read() as db:
            assert turn_prepare.turn_tools(db, answer.id).web_enabled is False
        r.runner.start(session_id, answer.id)
    else:
        answer = _start(r, "Read news", session_id=session_id, web_enabled=web_enabled)
    assert r.wait(answer).state == "complete"
    sdk = r.clients[0].sessions[-1]
    assert sdk.options["tools"] == []
    assert sdk.hook_outputs == [{"permissionDecision": "deny"}] * 2
    assert details == [("deny", "web_disabled")] * 2
    assert dispatched == []

    enabled = _start(r, "Check again", session_id=session_id, web_enabled=True)
    assert r.wait(enabled).state == "complete"
    sdk = r.clients[0].sessions[-1]
    assert [t.name for t in sdk.options["tools"]] == list(WEB_ASKS)
    assert sdk.hook_outputs == [None, None]
    assert dispatched == list(WEB_ASKS)


@pytest.mark.parametrize("existing", [False, True])
def test_commit_default_settings_leaves_meta_untouched(rig, existing):
    r = rig({})
    answer = r.ask()
    key = f"chat_turn_tools:{answer.id}"
    with r.store.write() as db:
        session = chat.session(db, answer.session_id)
        if existing:
            db.execute("INSERT INTO meta VALUES (?, ?)", (key, "[false, true]"))
        prompt = turn_prepare.TurnPrompt("Question", "Question")
        prepared = turn_prepare.prepare_turn(db, session, prompt)
        turn_prepare.commit_prepared_in_tx(db, session.id, answer.id, prepared, now=base.NOW)
        stored = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        assert (stored[0] if stored else None) == ("[false, true]" if existing else None)
        expected = turn_prepare.TurnTools(False, True) if existing else turn_prepare.TurnTools()
        assert turn_prepare.turn_tools(db, answer.id) == expected


def test_web_on_denies_standalone_chat_with_an_attachment(rig):
    calls = [scripted.Call(f"c{i}", name, args) for i, (name, args) in enumerate(WEB_ASKS.items())]
    r = rig({"Read news": base.script(scripted.TurnStart("t1"), *calls, scripted.Idle())})
    root = r.store._path.parent
    install.ensure(root, schema_1b.FAMILY)
    with r.store.write() as db:
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)
        assert outbound_policy.policy_for(db, session.id).deny_reason is None
    files.attach(
        r.store,
        root,
        session.id,
        rev=session.rev,
        name="memo.txt",
        data=b"Public issuer background",
        mark="public",
        replaces=None,
        accept_private=False,
        now=base.NOW,
    )
    dispatched = []
    r.runner.tools = tuple(_tool(name, dispatched) for name in WEB_ASKS)
    r.runner.hook_policy_for = outbound_policy.policy_for
    answer = _start(r, "Read news", session_id=session.id, web_enabled=True)
    assert r.wait(answer).state == "complete"
    assert r.clients[0].sessions[-1].hook_outputs == [{"permissionDecision": "deny"}] * 2
    assert dispatched == []
    with r.store.read() as db:
        policy = outbound_policy.policy_for(db, session.id)
        assert policy.deny_reason == "attachment_scan_not_recorded"
    with r.store.write() as db:
        chat.raise_label(db, session.id, now=base.NOW)
        assert outbound_policy.policy_for(db, session.id).deny_reason == "private_session"


def test_standalone_public_chat_without_files_table_has_no_outbound_lock():
    with iq_db() as db:
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)
        files_obj = db.execute("SELECT 1 FROM main.sqlite_schema WHERE name = 'files'")
        assert files_obj.fetchone() is None
        assert outbound_policy.policy_for(db, session.id).deny_reason is None


def test_cos_off_blocks_registered_database_tools_on_a_reused_chat(rig):
    seen = []
    scripts = {
        "Enabled": base.script(scripted.TurnStart("t1"), scripted.Idle()),
        "Disabled": base.script(
            scripted.TurnStart("t2"),
            scripted.Call("cos1", "find_issuer", {}),
            scripted.Call("cos2", "desk_tool", {}),
            scripted.Call("local1", "calculate_table", {}),
            scripted.Call("local2", "read_attached_file", {}),
            scripted.Idle(),
        ),
    }
    r = rig(scripts)
    r.runner.tools = (
        _tool("calculate_table", seen),
        _tool("find_issuer", seen),
        _tool("desk_tool", seen, requires_cos=True),
        _tool("read_attached_file", seen),
        _tool("web_search", seen),
    )
    first = _start(r, "Enabled", cos_enabled=True, web_enabled=True)
    assert r.wait(first).state == "complete"
    initial = r.clients[0].sessions[0]
    assert [t.name for t in initial.options["tools"]] == [
        "find_issuer",
        "desk_tool",
        "calculate_table",
        "read_attached_file",
        "web_search",
    ]

    second = _start(r, "Disabled", session_id=first.session_id, cos_enabled=False, web_enabled=True)
    assert r.wait(second).state == "complete"
    sdk = r.clients[0].sessions[-1]
    assert sdk is not initial and sdk.session_id == initial.session_id
    assert [t.name for t in sdk.options["tools"]] == [
        "calculate_table",
        "read_attached_file",
        "web_search",
    ]
    assert sdk.hook_outputs == [{"permissionDecision": "deny"}] * 2 + [None, None]
    assert seen == ["calculate_table", "read_attached_file"]


def test_unreadable_turn_policy_fails_before_opening_an_sdk_session(rig):
    r = rig({})
    answer = r.ask()
    with r.store.write() as db:
        db.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            (f"chat_turn_tools:{answer.id}", '[true, "false"]'),
        )
    r.runner.start(answer.session_id, answer.id)
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("failed", 0)
    assert r.settled(answer) == ("released", None)
    assert r.clients == []


def _steps(r, answer):
    with r.store.read() as db:
        rows = db.execute(
            "SELECT step_index, state, reserved_usd, observed_usd FROM step_holds "
            "WHERE message_id = ? ORDER BY step_index",
            (answer.id,),
        )
        return [
            (index, state, Decimal(reserved), None if observed is None else Decimal(observed))
            for index, state, reserved, observed in rows
        ]


@pytest.mark.parametrize("confirmed", [True, False])
def test_follow_up_reserves_before_dispatch_and_settles_only_confirmed_usage(rig, confirmed):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Charge("r1", 40_000_000_000, "tool_calls"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Barrier("next"),
        scripted.Charge("r2", 210_000_000_000),
        scripted.Idle() if confirmed else scripted.Exit(),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    answer = _start(r, "Steps")
    r.until(lambda: bool(r.clients) and "next" in r.clients[0]._barriers)
    reservation = Decimal("2.00")
    assert _steps(r, answer) == [
        (1, "settled", reservation, Decimal("0.40")),
        (2, "dispatched", reservation, None),
    ]
    assert r.total() == Decimal("16.00")
    r.clients[0].release("next")
    assert r.wait(answer).state == ("complete" if confirmed else "interrupted")
    assert _steps(r, answer)[-1] == (
        2,
        "settled" if confirmed else "unknown",
        Decimal("2.10"),
        Decimal("2.10"),
    )
    assert r.total() == Decimal("2.50" if confirmed else "16.00")
    with r.store.read() as db:
        (parent_usd,) = db.execute(
            "SELECT usd FROM holds WHERE id = ?", (answer.hold_id,)
        ).fetchone()
        assert Decimal(parent_usd) == Decimal("16.00")
        assert r.spend.open_stops(db, 1) == ()


def test_rolled_unknown_step_can_be_settled_at_observed_usage(rig):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Charge("priced", 300_000_000_000, "tool_calls"),
        scripted.Charge("unpriced", None, "tool_calls"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Exit(),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    answer = _start(r, "Steps")
    assert r.wait(answer).state == "interrupted"
    assert _steps(r, answer)[0] == (1, "unknown", Decimal("3.00"), Decimal("3.00"))
    with r.store.write() as db:
        (step_id,) = db.execute(
            "SELECT id FROM step_holds WHERE message_id = ? AND step_index = 1", (answer.id,)
        ).fetchone()
        hold = r.spend.admin_settle_step(
            db, step_id, Decimal("3.00"), actor_id=7, reason="Reviewed usage", now=base.NOW
        )
        assert hold.usd == Decimal("16.00")


def test_follow_up_with_a_non_terminating_reservation_still_dispatches(rig):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Charge("r1", 40_000_000_000, "tool_calls"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Charge("r2", 22_000_000_000),
        scripted.Idle(),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    answer = r.ask("Steps")
    with r.store.write() as db:
        # A saved parent ceiling need not divide exactly by its request cap.
        db.execute("UPDATE holds SET cap = 3 WHERE message_id = ?", (answer.id,))
    r.runner.start(answer.session_id, answer.id)
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("complete", 2)
    assert _steps(r, answer)[1][2] == Decimal("5.333333333333")


def test_receipts_with_a_gap_stay_on_the_parent_ledger(rig):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Charge("r2", 1_460_000_000_000, "tool_calls"),
        scripted.Call("c2", "calculate_table", {}),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("16.50"), base.MODEL, actor_id=7, now=base.NOW)
    answer = _start(r, "Steps")
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("capped", 2)
    assert _steps(r, answer) == [(i, "unknown", Decimal("2.00"), None) for i in (1, 2)]
    with r.store.read() as db:
        assert r.spend.cumulative(db, done.hold_id) == Decimal("14.60")
    assert r.total() == Decimal("16.00")


def test_follow_up_over_budget_rolls_back_its_authorisation(rig):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Charge("r1", 40_000_000_000, "tool_calls"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Charge("r2", 1_460_000_000_000, "tool_calls"),
        scripted.Call("c2", "calculate_table", {}),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("16.50"), base.MODEL, actor_id=7, now=base.NOW)
    answer = _start(r, "Steps")
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("capped", 2)
    assert set(r.clients[0].sessions[0].answered) == {"c1"}
    assert [step[0] for step in _steps(r, answer)] == [1, 2]
    assert r.total() == Decimal("16.00")
    with r.store.read() as db:
        (parent_usd,) = db.execute(
            "SELECT usd FROM holds WHERE id = ?", (done.hold_id,)
        ).fetchone()
        assert Decimal(parent_usd) == Decimal("16.00")
        rows = db.execute(
            "SELECT n FROM authorisations WHERE hold_id = ? ORDER BY n", (done.hold_id,)
        )
        assert [row[0] for row in rows] == [1, 2]


def test_active_follow_up_counts_against_concurrent_turn_budget(rig):
    script = base.script(
        scripted.TurnStart("t1"),
        scripted.Charge("r1", 1_460_000_000_000, "tool_calls"),
        scripted.Call("c1", "calculate_table", {}),
        scripted.TurnStart("t2"),
        scripted.Barrier("next"),
        scripted.Charge("r2", 22_000_000_000),
        scripted.Idle(),
    )
    r = rig({"Steps": script})
    install.ensure(r.store._path.parent, step_holds_schema.FAMILY)
    r.runner.tools = (_tool("calculate_table", []),)
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("32.50"), base.MODEL, actor_id=7, now=base.NOW)
    answer = _start(r, "Steps")
    r.until(lambda: bool(r.clients) and "next" in r.clients[0]._barriers)
    assert _steps(r, answer)[1] == (2, "dispatched", Decimal("2.00"), None)
    with r.store.write() as db:
        parent_state, parent_usd = db.execute(
            "SELECT state, usd FROM holds WHERE id = ?", (answer.hold_id,)
        ).fetchone()
        assert (parent_state, Decimal(parent_usd)) == ("held", Decimal("16.00"))
        assert r.spend.month_total(db, 1, base.MONTH) == Decimal("16.00")
        assert r.spend._committed_month_total(db, 1, base.MONTH) == Decimal("16.60")
        assert r.spend.open_stops(db, 1) == ()
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=base.NOW)
        second = r.spend.send(db, session, rev=session.rev, text="Another question", **base.SEND)
    assert isinstance(second, Refused)
    assert (second.status, second.cause) == (402, "monthly budget")
    r.clients[0].release("next")
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("complete", 2)
    assert _steps(r, answer)[0] == (1, "settled", Decimal("14.60"), Decimal("14.60"))
    with r.store.read() as db:
        (parent_usd,) = db.execute(
            "SELECT usd FROM holds WHERE id = ?", (done.hold_id,)
        ).fetchone()
        assert Decimal(parent_usd) == Decimal("16.00")


def test_direct_qa_guidance_keeps_the_twelve_formal_checklists():
    ids = (
        "set-up-issuer",
        "whats-changed",
        "frame-question",
        "check-evidence",
        "draft-run",
        "earnings-refresh",
        "earnings-quality",
        "liquidity",
        "covenants",
        "relative-value",
        "doubt-check",
        "tear-sheet",
    )
    prompts = [skill_prompts.prompt_for(skill_id) for skill_id in ids]
    assert [prompt.splitlines()[0] for prompt in prompts] == [f"SKILL: /{key}" for key in ids]
    assert skill_prompts.DIRECT_QA_INSTRUCTION.strip()
    expected = "8edce105b9b997b2dfc0d08c74f5f4fec32c8acf7b52bba18e80cb30833a5127"
    assert sha256("\n".join(prompts).encode()).hexdigest() == expected
