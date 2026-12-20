"""Task 24 acceptance examples: the tool handler, ownership, cap and hooks."""

import asyncio
import json
import logging
import os
import threading
import time
from decimal import Decimal
from types import SimpleNamespace

import pytest
import test_iq_runner as base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, runner, runtime
from deploy_workflow.iq.chat import Labelled, Pin
from deploy_workflow.iq.spend import Sent

NOW = base.NOW
ABORT = FORCE = 0.4
BOUND = ABORT + FORCE + 0.25


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


@pytest.fixture
def make_rig(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    made = []

    def build(scripts, *, tools=(), system=base.SYSTEM, **options):
        r = base.Rig(tmp_path, scripts, **options)
        r.runner = runner.Runner(
            r.store, r.host, r.spend, r.waiters, system=system, clock=lambda: NOW, tools=tools
        )
        made.append(r)
        return r

    yield build
    for each in made:
        each.host.close()


def _tool(
    run=lambda _a, _c: Labelled("ok", "public"),
    name="find_issuer",
    description="Find an issuer.",
    parameters=None,
):
    return runner.Tool(
        name=name,
        description=description,
        parameters=parameters or {"type": "object", "properties": {"n": {"type": "integer"}}},
        inbound=True,
        run=run,
    )


def _go(r, text="Example question", *, session_id=None, **send_overrides):
    send_args = base.SEND | send_overrides
    with r.store.write() as db:
        session = (
            chat.session(db, session_id)
            if session_id
            else chat.new_session(db, 1, base.MODEL, context_bytes=0, now=NOW)
        )
        sent = r.spend.send(db, session, rev=session.rev, text=text, **send_args)
    assert isinstance(sent, Sent)
    r.runner.start(sent.answer.session_id, sent.answer.id)
    return sent.answer


def _nine_calls_rig(make_rig, *, ack="before_return"):
    seen = []

    def run(args, _ctx):
        seen.append(args["n"])
        return Labelled(f"d{args['n']}", "public")

    calls = [scripted.Call(f"c{n}", "find_issuer", {"n": n}) for n in range(1, 10)]
    steps = (scripted.TurnStart("t1"), scripted.Delta("Part 1."), *calls, scripted.Idle())
    r = make_rig({"Example question": base.script(*steps, ack=ack)}, tools=(_tool(run),))
    return r, _go(r), seen


def test_1a_4_nine_tool_calls(make_rig):
    r, answer, _ = _nine_calls_rig(make_rig)
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    expected = {f"c{n}": f"d{n}" for n in range(1, 7)} | {"c7": "last step: answer now"}
    assert (done.state, done.body, done.host_requests) == ("capped", "Part 1.", 8)
    assert (session.answered, session.requests) == (expected, 8)
    assert (session.aborted, r.clients[0].force_stopped) == (1, 0)


def test_at_cap_minus_one_the_tool_is_not_run(make_rig):
    r, answer, seen = _nine_calls_rig(make_rig)
    assert r.wait(answer).state == "capped"
    assert seen == [1, 2, 3, 4, 5, 6]


def test_1a_13_the_abort_is_never_acknowledged(make_rig):
    r, answer, _ = _nine_calls_rig(make_rig, ack="never")
    start = time.monotonic()
    r.until(lambda: r.clients and r.clients[0].force_stopped == 1)
    assert time.monotonic() - start < BOUND
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert done.state == "capped"
    assert "c8" not in session.answered
    assert r.hold(answer)[1:] == ("unknown", None, 1)
    assert r.total() == Decimal("16.00")


def test_a_tool_that_raises_is_released_as_one_sentence(make_rig, caplog):
    caplog.set_level(logging.DEBUG)

    def broken(_args, _ctx):
        raise ValueError(base.SECRET)

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(broken),))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("complete", 2)
    assert session.answered == {"c1": "That tool failed."}
    assert base.SECRET not in caplog.text + r.dump()
    assert any("ValueError" in rec.getMessage() for rec in caplog.records)


def test_a_tool_runs_on_a_worker_thread(make_rig):
    entered, gate, threads = threading.Event(), threading.Event(), []

    def slow(_args, _ctx):
        threads.append(threading.get_ident())
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("ok", "public")

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(slow),))
    answer = _go(r)
    assert entered.wait(base.WAIT)
    session = r.clients[0].sessions[0]
    r.on_loop(
        lambda: session._emit("assistant.message_delta", deltaContent="Streaming ", messageId="m1")
    )
    r.until(lambda: r.message(answer).body == "Streaming ")
    gate.set()
    done = r.wait(answer)
    assert (done.state, session.answered) == ("complete", {"c1": "ok"})
    assert len(threads) == 1 and threads[0] != r.on_loop(threading.get_ident)


def _assert_unproven(make_rig, call):
    steps = (scripted.TurnStart("t1"), call, scripted.Idle())
    tool = _tool(lambda _a, _c: Labelled("never", "public"))
    r = make_rig({"Example question": base.script(*steps)}, tools=(tool,))
    done = r.wait(_go(r))
    session = r.clients[0].sessions[0]
    assert (done.state, done.cause, done.host_requests) == (
        "stopped",
        "a tool call from an earlier answer",
        1,
    )
    assert (session.answered, session.aborted) == ({}, 1)


def test_an_unannounced_call_is_unproven(make_rig):
    _assert_unproven(make_rig, scripted.Call("c1", "find_issuer", {}, announced=False))


def test_a_call_of_another_turn_is_unproven(make_rig):
    _assert_unproven(make_rig, scripted.Call("c1", "find_issuer", {}, turn="t-old"))


def _inv(session_id, call_id="c1", agent_id=None):
    base_kw = {"session_id": session_id, "tool_call_id": call_id, "tool_name": "find_issuer"}
    extra = {"arguments": {}, "available_tools": None, "agent_id": agent_id}
    return SimpleNamespace(**base_kw, **extra, request_id=f"q-{call_id}")


def _inject_at_barrier(make_rig, first_step, make_inv):
    steps = (scripted.TurnStart("t1"), first_step, scripted.Barrier("b"), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(),))
    answer = _go(r)
    r.until(lambda: "b" in r.clients[0]._barriers)
    session = r.clients[0].sessions[0]
    task = r.on_loop(
        lambda: asyncio.create_task(session.options["tools"][0].handler(make_inv(session)))
    )
    done = r.wait(answer)
    r.clients[0].release("b")
    r.until(task.done)
    assert task.cancelled()
    return done, session


def test_a_call_for_another_session_id_is_unproven(make_rig):
    done, session = _inject_at_barrier(
        make_rig, scripted.Announce("c1", "find_issuer"), lambda _s: _inv("s-other")
    )
    assert (done.state, done.cause, done.host_requests) == (
        "stopped",
        "a tool call from an earlier answer",
        1,
    )
    assert (session.answered, session.aborted) == ({}, 1)


def test_the_pre_tool_hook_denies_at_the_cap_and_after_a_stop_request(make_rig):
    r, answer, _ = _nine_calls_rig(make_rig)
    assert r.wait(answer).state == "capped"
    deny = {"permissionDecision": "deny"}
    assert r.clients[0].sessions[0].hook_outputs == [None] * 7 + [deny] * 2

    steps = (
        scripted.TurnStart("t1"),
        scripted.Call("c1", "find_issuer", {}),
        scripted.Barrier("b"),
        scripted.Call("c2", "find_issuer", {}),
        scripted.Idle(),
    )
    r2 = make_rig({"Example question": base.script(*steps)}, tools=(_tool(),))
    ans2 = _go(r2)
    r2.until(lambda: r2.message(ans2).host_requests == 2 and "b" in r2.clients[0]._barriers)
    with r2.store.write() as db:
        assert r2.spend.stop(db, ans2.session_id, now=NOW) is not None
    r2.clients[0].release("b")
    assert r2.wait(ans2).state == "stopped"
    session2 = r2.clients[0].sessions[0]
    assert session2.hook_outputs == [None, {"permissionDecision": "deny"}]
    assert session2.answered == {"c1": "ok"}


def test_the_pre_mcp_hook_returns_nothing(make_rig):
    r, answer, _ = _nine_calls_rig(make_rig)
    assert r.wait(answer).state == "capped"
    session = r.clients[0].sessions[0]
    assert "mcp_servers" not in session.options
    hook = session.options["hooks"]["on_pre_mcp_tool_call"]
    mcp_input = {
        "sessionId": session.session_id,
        "timestamp": NOW,
        "workingDirectory": "/scripted",
        "serverName": "mcp",
        "toolName": "find_issuer",
        "arguments": {},
    }
    assert hook(mcp_input, {"session_id": session.session_id}) is None


def test_an_accepted_private_pick_is_private_before_the_first_request(make_rig, monkeypatch):
    pin = Pin("P2", "run-1", "d1", "private")
    seen, at_send, real_send = [], [], scripted.ScriptedSession.send

    async def recording_send(self, text, /):
        with r.store.read() as db:
            at_send.append(db.execute("SELECT label FROM sessions").fetchone()[0])
        return await real_send(self, text)

    monkeypatch.setattr(scripted.ScriptedSession, "send", recording_send)

    def run(_args, ctx):
        with r.store.read() as db:
            seen.append((ctx, chat.session(db, ctx.session_id).label))
        return Labelled("ok", "private")

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(run),))
    answer = _go(r, pins=(pin,), private_pick=True, accept_private=True)
    assert r.wait(answer).state == "complete" and at_send == ["private"]
    assert seen == [(runner.ToolContext(1, answer.session_id, "private", (pin,)), "private")]


def test_base_bytes_counts_the_system_text_and_the_tool_definitions(make_rig):
    tools = (
        _tool(parameters={"z": 1, "a": {"k": "v"}}),
        _tool(
            name="read_file",
            description="Read a file.",
            parameters={"type": "object", "properties": {}},
        ),
    )
    r = make_rig(
        {"Example question": base.script(scripted.TurnStart("t1"), scripted.Idle())},
        tools=tools,
        system="Answer clearly — strictly from evidence.",
    )
    assert r.wait(_go(r)).state == "complete"
    session = r.clients[0].sessions[0]
    sys_bytes = len(session.options["system_message"]["content"].encode("utf-8"))
    defs = [
        {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
        for tool in session.options["tools"]
    ]
    tools_bytes = len(json.dumps(defs, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    assert r.runner.base_bytes == sys_bytes + tools_bytes


def test_a_tool_result_is_never_released_after_the_usage_cap(make_rig, monkeypatch):
    entered, gate = threading.Event(), threading.Event()
    real_abort = scripted.ScriptedSession.abort

    async def delayed_abort(self):
        await asyncio.sleep(0.05)
        await real_abort(self)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", delayed_abort)

    def slow(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("late data", "public")

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(slow),))
    answer = _go(r)
    assert entered.wait(base.WAIT)
    session = r.clients[0].sessions[0]
    for n in range(1, 17):
        r.on_loop(lambda n=n: base._deliver(session, base._usage_event(f"u{n}")))
    r.until(lambda: r.message(answer).usage_events == 16)
    gate.set()
    done = r.wait(answer)
    assert (done.state, done.host_requests) == ("capped", 1)
    assert "c1" not in session.answered


def _idle_stray(make_rig, *, ack="before_return"):
    scripts = {
        "first": base.script(scripted.TurnStart("t1"), scripted.Idle(), ack=ack),
        "second": base.script(scripted.TurnStart("t2"), scripted.Idle()),
    }
    r = make_rig(scripts, tools=(_tool(),))
    one = _go(r, "first")
    assert r.wait(one).state == "complete"
    session = r.clients[0].sessions[0]
    inv = _inv(session.session_id, "stray")
    task = r.on_loop(lambda: asyncio.create_task(session.options["tools"][0].handler(inv)))
    return r, one, session, task


def test_a_stray_call_when_idle_does_not_stop_the_next_message(make_rig):
    r, one, session, task = _idle_stray(make_rig)
    r.until(lambda: session.aborted == 1 and task.done())
    assert task.cancelled()
    done = r.wait(_go(r, "second", session_id=one.session_id))
    assert (done.state, done.cause) == ("complete", None)


def test_an_unacknowledged_idle_abort_fails_the_next_send(make_rig):
    r, one, session, task = _idle_stray(make_rig, ack="never")
    two = _go(r, "second", session_id=one.session_id)
    start = time.monotonic()
    r.until(lambda: r.clients[0].force_stopped == 1)
    assert time.monotonic() - start < BOUND
    done = r.wait(two)
    r.until(task.done)
    assert task.cancelled()
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert (r.hold(two)[1], session.sent) == ("released", ["first"])


def test_send_after_finished_unacknowledged_idle_abort_succeeds(make_rig):
    r, one, _, task = _idle_stray(make_rig, ack="never")
    r.until(lambda: r.clients[0].force_stopped == 1 and task.done())
    if (abort := r.on_loop(lambda: r.runner._idle_abort.get(one.session_id))) is not None:
        r.until(abort.done)
    assert r.wait(_go(r, "second", session_id=one.session_id)).state == "complete"


def test_pre_tool_deny_ends_capped_when_handler_is_skipped(make_rig, monkeypatch):
    real_call = scripted.ScriptedSession._call

    async def no_handler_on_deny(self, step, turn):
        if isinstance(step, scripted.Call):
            hook = self.options.get("hooks", {}).get("on_pre_tool_use")
            if hook is not None:
                data = {"sessionId": self.session_id, "toolName": step.name}
                if hook(data, {"session_id": self.session_id}) == {"permissionDecision": "deny"}:
                    self.hook_outputs.append({"permissionDecision": "deny"})
                    return
        await real_call(self, step, turn)

    monkeypatch.setattr(scripted.ScriptedSession, "_call", no_handler_on_deny)
    r, answer, _ = _nine_calls_rig(make_rig)
    assert r.wait(answer).state == "capped" and "c8" not in r.clients[0].sessions[0].answered


def test_subagent_and_replayed_tool_call_ids_are_unproven(make_rig):
    for step, make_inv in (
        (scripted.Announce("c1", "find_issuer"), lambda s: _inv(s.session_id, agent_id="sub-1")),
        (scripted.Call("c1", "find_issuer", {"n": 1}), lambda s: _inv(s.session_id)),
    ):
        done, _ = _inject_at_barrier(make_rig, step, make_inv)
        assert (done.state, done.cause) == ("stopped", "a tool call from an earlier answer")


def test_unbarriered_tool_call_sees_send_id_and_identity(make_rig, monkeypatch):
    seen_at_gate = []
    real_gate = runner.Runner._tool_gate

    def spy_gate(self, live, tool, invocation):
        seen_at_gate.append(live.identity())
        return real_gate(self, live, tool, invocation)

    monkeypatch.setattr(runner.Runner, "_tool_gate", spy_gate)

    steps = (scripted.TurnStart("t1"), scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    r = make_rig({"Example question": base.script(*steps)}, tools=(_tool(),))
    answer = _go(r)
    done = r.wait(answer)
    assert done.state == "complete"
    identity = r.runner.identity_of(answer.session_id)
    assert identity is not None
    assert identity.send_id == "u1"
    assert identity.calls == frozenset({"c1"})
    assert seen_at_gate == [identity]

    unannounced = (
        scripted.TurnStart("t1"),
        scripted.Call("c1", "find_issuer", {}, announced=False),
        scripted.Idle(),
    )
    r2 = make_rig({"Example question": base.script(*unannounced)}, tools=(_tool(),))
    ans2 = _go(r2)
    done2 = r2.wait(ans2)
    assert (done2.state, done2.cause) == ("stopped", runner.UNPROVEN)
    assert len(seen_at_gate) == 2
    assert seen_at_gate[1].send_id == "u1"
    assert seen_at_gate[1].turns == frozenset({"t1"})
    assert seen_at_gate[1].calls == frozenset()
