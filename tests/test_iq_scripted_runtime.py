"""Frozen wire and scheduling examples for the proof-only IQ runtime."""

import ast
import asyncio
import json
from collections.abc import Callable, Coroutine
from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from copilot.generated.session_events import SessionEvent

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq.runtime import ClientRequest, RuntimeDied, Seat, seat
from deploy_workflow.model.copilot_adapter import ToolDef

LUNA = "copilot-luna-xhigh"
ROOT = Path(__file__).resolve().parents[1]
TIMESTAMP = "2026-12-17T10:00:00.000Z"


def test_wire_fixtures_parse_as_sdk_events() -> None:
    fixtures = json.loads(
        """
        [
          ["user.message", {"content": "What is leverage?", "messageId": "u1",
                            "interactionId": "i1"}],
          ["assistant.turn_start", {"turnId": "t1", "interactionId": "i1"}],
          ["assistant.message_delta", {"deltaContent": "Leverage is ", "messageId": "m1"}],
          ["assistant.message", {"content": "", "messageId": "m2", "turnId": "t1",
            "interactionId": "i1", "toolRequests": [
              {"name": "find_issuer", "toolCallId": "c1",
               "arguments": {"query": "P2"}, "type": "function"}
            ]}],
          ["tool.execution_start", {"toolCallId": "c1", "toolName": "find_issuer",
                                   "arguments": {"query": "P2"}, "turnId": "t1"}],
          ["external_tool.requested", {"requestId": "q1", "sessionId": "s1",
            "toolCallId": "c1", "toolName": "find_issuer", "arguments": {"query": "P2"}}],
          ["assistant.usage", {"model": "gpt-6-luna", "apiCallId": "r1", "inputTokens": 1200,
            "outputTokens": 300, "finishReason": "stop", "aiCreditsStatus": "complete",
            "copilotUsage": {"totalNanoAiu": 1750000000000}}],
          ["assistant.usage", {"model": "gpt-6-luna", "apiCallId": "r2",
            "aiCreditsStatus": "partial", "copilotUsage": {"totalNanoAiu": 0}}],
          ["assistant.usage", {"model": "gpt-6-luna", "apiCallId": "r3",
            "aiCreditsStatus": "unavailable"}],
          ["subagent.started", {"agentDescription": "scripted", "agentDisplayName": "Explore",
            "agentName": "explore", "toolCallId": "c9"}],
          ["assistant.turn_start", {"turnId": "t9", "interactionId": "i1",
                                   "parentToolCallId": "c9"}],
          ["abort", {"reason": "user_initiated"}],
          ["session.error", {"errorType": "scripted", "message": "scripted"}],
          ["session.idle", {}]
        ]
        """
    )
    for index, (kind, data) in enumerate(fixtures, 1):
        agent = "a1" if index in (10, 11) else None
        event_id = f"00000000-0000-4000-8000-{index:012x}"
        wire = {
            "id": event_id,
            "timestamp": TIMESTAMP,
            "parentId": None,
            "type": kind,
            "data": data,
        }
        if agent is not None:
            wire["agentId"] = agent
        event = SessionEvent.from_dict(wire)
        assert (event.type.value, event.agent_id) == (kind, agent)


def _run[**P](probe: Callable[P, Coroutine[Any, Any, None]]) -> Callable[P, None]:
    @wraps(probe)
    def run(*args: P.args, **kwargs: P.kwargs) -> None:
        asyncio.run(probe(*args, **kwargs))

    return run


def _client(*steps: scripted.Step, **options: Any) -> scripted.ScriptedClient:
    script_options = options.pop("script_options", {})
    script = scripted.Script(list(steps), **script_options)
    make_client = scripted.factory(lambda _: script, **options)
    client = make_client(ClientRequest(7, LUNA, Path("/scripted"), {}))
    assert isinstance(client, scripted.ScriptedClient)
    return client


def _tool(handler: Any) -> ToolDef:
    return ToolDef("find_issuer", "Find an issuer.", handler, {})


class _Events:
    def __init__(self) -> None:
        self.events: list[SessionEvent] = []
        self.idle = asyncio.Event()
        self.delta = asyncio.Event()

    def __call__(self, event: SessionEvent) -> None:
        self.events.append(event)
        if event.type.value == "session.idle":
            self.idle.set()
        elif event.type.value == "assistant.message_delta":
            self.delta.set()

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [event.to_dict()["data"] for event in self.events if event.type.value == kind]

    async def wait(self) -> None:
        await asyncio.wait_for(self.idle.wait(), timeout=2)

    async def answer(
        self, client: scripted.ScriptedClient, **options: Any
    ) -> scripted.ScriptedSession:
        session = await client.create_session(on_event=self, **options)
        await session.send("Question")
        await self.wait()
        return session


@_run
async def test_an_ordinary_charge_arrives_as_a_float() -> None:
    client = _client(
        scripted.Charge("r1", 1_750_000_000_000),
        scripted.Charge(None, None, status="partial"),
        scripted.Charge("r3", None, status="unavailable"),
        scripted.Idle(),
    )
    events = _Events()
    await events.answer(client)
    complete, partial, unavailable = events.of("assistant.usage")
    amount = complete["copilotUsage"]["totalNanoAiu"]
    assert (type(amount), amount, complete["apiCallId"]) == (float, 1750000000000.0, "r1")
    assert partial["aiCreditsStatus"] == "partial"
    assert unavailable["aiCreditsStatus"] == "unavailable"
    assert "copilotUsage" not in partial and "copilotUsage" not in unavailable
    assert "apiCallId" not in partial


@_run
async def test_a_send_returns_its_id_and_announces_its_interaction() -> None:
    client = _client(scripted.TurnStart("t1"), scripted.Idle())
    events = _Events()
    session = await client.create_session()
    unsubscribe = session.on(events)
    assert await session.send("What is leverage?") == "u1"
    await events.wait()
    user = events.of("user.message")[0]
    turn = events.of("assistant.turn_start")[0]
    assert (user["messageId"], user["interactionId"]) == ("u1", "i1")
    assert (turn["turnId"], turn["interactionId"]) == ("t1", "i1")
    unsubscribe()
    assert await session.send("Follow up") == "u2"
    await session.disconnect()
    assert len(events.of("user.message")) == 1


@_run
async def test_unsubscribe_is_idempotent_even_after_disconnect() -> None:
    session = await _client().create_session()
    unsubscribe = session.on(_Events())
    unsubscribe()
    unsubscribe()
    unsubscribe_after_disconnect = session.on(_Events())
    await session.disconnect()
    unsubscribe_after_disconnect()


@_run
async def test_a_call_is_announced_with_its_turn() -> None:
    args = {"query": "P2"}
    client = _client(
        scripted.TurnStart("t1"),
        scripted.Call("c1", "find_issuer", args),
        scripted.Call("c2", "find_issuer", args, turn="t0"),
        scripted.Call("c3", "find_issuer", args, announced=False),
        scripted.Idle(),
    )
    events = _Events()
    seen = []

    async def handle(invocation: Any) -> str:
        seen.append(tuple(data["toolCallId"] for data in events.of("tool.execution_start")))
        assert (invocation.session_id, invocation.tool_call_id) == ("s1", f"c{len(seen)}")
        assert invocation.request_id
        assert (invocation.tool_name, invocation.arguments) == ("find_issuer", {"query": "P2"})
        assert invocation.available_tools is None and invocation.agent_id is None
        return "reply"

    await events.answer(client, tools=[_tool(handle)])
    starts = events.of("tool.execution_start")
    assert [(data["toolCallId"], data["turnId"]) for data in starts] == [
        ("c1", "t1"),
        ("c2", "t0"),
    ]
    assert seen == [("c1",), ("c1", "c2"), ("c1", "c2")]
    assert [row["toolCallId"] for row in events.of("external_tool.requested")] == ["c1", "c2", "c3"]


@_run
async def test_an_announcement_invokes_no_handler() -> None:
    client = _client(scripted.TurnStart("t1"), scripted.Announce("c1", "x"), scripted.Idle())
    events = _Events()
    hook = Mock()
    session = await events.answer(client, hooks={"on_pre_tool_use": hook})
    start = {"toolCallId": "c1", "toolName": "x", "turnId": "t1"}
    assert events.of("tool.execution_start") == [start]
    assert events.of("external_tool.requested") == []
    assert (session.hook_outputs, session.requests) == ([], 1)
    hook.assert_not_called()


@_run
async def test_a_dying_send_raises_before_the_close_handler() -> None:
    client = _client(scripted.Barrier("pending"), scripted.Dies())
    closed = asyncio.Event()
    actions: list[str] = []

    def on_close() -> None:
        actions.append("close")
        closed.set()

    async def send() -> None:
        with pytest.raises(RuntimeDied):
            await session.send("Question")
        actions.append("raised")

    client.on_close(on_close)
    session = await client.create_session()
    sending = asyncio.create_task(send())
    await asyncio.sleep(0)
    assert session.requests == 1
    assert not sending.done()
    client.release("pending")
    await asyncio.wait_for(sending, timeout=2)
    await asyncio.wait_for(closed.wait(), timeout=2)
    assert actions == ["raised", "close"]


@_run
async def test_a_foreign_cancel_of_a_pending_tool_does_not_close_the_client() -> None:
    entered = asyncio.Event()

    async def hold(_i: Any) -> str:
        entered.set()
        await asyncio.Future()
        return "reply"

    client = _client(scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    close = Mock()
    client.on_close(close)
    session = await client.create_session(tools=[_tool(hold)])
    await session.send("Question")
    await asyncio.wait_for(entered.wait(), timeout=2)
    (task,) = session._playbacks
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await asyncio.sleep(0)
    close.assert_not_called()


@_run
async def test_scripted_requests_are_counted() -> None:
    blocked = asyncio.Event()
    cancelled = asyncio.Event()

    async def handle(invocation: Any) -> str:
        if invocation.tool_call_id == "c2":
            blocked.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()
        return "reply"

    calls = [scripted.Call(call_id, "find_issuer", {}) for call_id in ("c1", "c2")]
    client = _client(*calls, scripted.Idle())
    session = await client.create_session(tools=[_tool(handle)])
    await session.send("Question")
    assert session.requests == 1
    await asyncio.wait_for(blocked.wait(), timeout=2)
    assert (session.requests, session.answered) == (2, {"c1": "reply"})
    await session.abort()
    await asyncio.wait_for(cancelled.wait(), timeout=2)
    assert (session.requests, session.answered) == (2, {"c1": "reply"})


@_run
async def test_concurrent_calls_overlap() -> None:
    both_entered = asyncio.Event()
    entered: list[str] = []

    async def handle(invocation: Any) -> str:
        entered.append(invocation.tool_call_id)
        if len(entered) == 2:
            both_entered.set()
        await both_entered.wait()
        return "reply"

    calls = (scripted.Call("c1", "find_issuer", {}), scripted.Call("c2", "find_issuer", {}))
    client = _client(scripted.Calls(calls), scripted.Idle())
    events = _Events()
    session = await events.answer(client, tools=[_tool(handle)])
    assert set(entered) == {"c1", "c2"}
    assert (session.requests, session.answered) == (3, {"c1": "reply", "c2": "reply"})


@_run
async def test_a_barrier_holds_the_script_until_released() -> None:
    client = _client(
        scripted.Delta("First"),
        scripted.Barrier("answer"),
        scripted.Delta("Second", "m2"),
        scripted.Idle(),
    )
    events = _Events()
    session = await client.create_session(on_event=events)
    await session.send("Question")
    await asyncio.wait_for(events.delta.wait(), timeout=2)
    assert events.of("assistant.message_delta") == [{"deltaContent": "First", "messageId": "m1"}]
    assert not events.idle.is_set()
    client.release("answer")
    await events.wait()
    assert events.of("assistant.message_delta")[1] == {"deltaContent": "Second", "messageId": "m2"}


@_run
async def test_a_creation_barrier_holds_only_its_session() -> None:
    client = _client(create_barrier={"s1": "a"})
    first = asyncio.create_task(client.create_session())
    await asyncio.sleep(0)
    try:
        second = await asyncio.wait_for(client.create_session(), timeout=2)
        assert second.session_id == "s2"
        assert not first.done()
    finally:
        client.release("a")
    assert (await asyncio.wait_for(first, timeout=2)).session_id == "s1"
    assert (await asyncio.wait_for(client.resume_session("s1"), timeout=2)).session_id == "s1"


@pytest.mark.parametrize("ack", ["before_return", "after_return", "never"])
@_run
async def test_abort_acknowledged_before_return_after_return_and_never(ack: Any) -> None:
    events = _Events()
    client = _client(scripted.Barrier("answer"), script_options={"ack": ack})
    session = await client.create_session(on_event=events)
    await session.send("Question")
    await session.abort()
    assert session.aborted == 1
    assert events.idle.is_set() is (ack == "before_return")
    if ack == "never":
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(events.idle.wait(), timeout=0.05)
        assert events.of("abort") == []
    else:
        await events.wait()
        assert events.of("abort") == [{"reason": "user_initiated"}]
        assert [event.type.value for event in events.events][-2:] == ["abort", "session.idle"]


@_run
async def test_force_stop_can_hang() -> None:
    client = _client(scripted.Barrier("answer"), script_options={"force_stop_hangs": True})
    session = await client.create_session()
    await session.send("Question")
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(client.force_stop(), timeout=0.2)
    assert client.force_stopped == 1
    await client.stop()


@_run
async def test_force_stop_can_hang_while_first_creation_is_blocked() -> None:
    client = _client(
        create_barrier={"s1": "open"},
        script_options={"force_stop_hangs": True},
    )
    creating = asyncio.create_task(client.create_session())
    await asyncio.sleep(0)
    assert not creating.done()
    try:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(client.force_stop(), timeout=0.2)
    finally:
        creating.cancel()
        await asyncio.gather(creating, return_exceptions=True)


@_run
async def test_force_stop_hangs_during_a_stalled_creation() -> None:
    client = _client(create_barrier={"s1": "a"}, script_options={"force_stop_hangs": True})
    creating = asyncio.create_task(client.create_session())
    await asyncio.sleep(0)
    try:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(client.force_stop(), timeout=0.2)
        assert not creating.done()
    finally:
        creating.cancel()
        await asyncio.gather(creating, return_exceptions=True)


@_run
async def test_in_flight_usage_arrives_before_abort_acknowledgement() -> None:
    events = _Events()
    client = _client(
        scripted.Delta("Answer"),
        scripted.Barrier("in-flight"),
        scripted.Charge("r17", 100_000_000_000),
        script_options={"ack": "after_return"},
    )
    session = await client.create_session(on_event=events)
    await session.send("Question")
    await asyncio.wait_for(events.delta.wait(), timeout=2)

    await session.abort()
    client.release("in-flight")
    await events.wait()

    assert [event.type.value for event in events.events][-3:] == [
        "assistant.usage",
        "abort",
        "session.idle",
    ]


@_run
async def test_abort_cancels_a_handler_and_skips_non_charge_steps() -> None:
    called = asyncio.Event()

    async def hold(_invocation: Any) -> str:
        called.set()
        await asyncio.Future()
        return "reply"

    events = _Events()
    client = _client(
        scripted.Call("c1", "find_issuer", {}),
        scripted.Delta("Skipped"),
        scripted.Barrier("charge"),
        scripted.Charge("r17", 100_000_000_000),
        scripted.Idle(),
        scripted.Barrier("after-last-charge"),
        script_options={"ack": "after_return"},
    )
    session = await client.create_session(on_event=events, tools=[_tool(hold)])
    await session.send("Question")
    await asyncio.wait_for(called.wait(), timeout=2)
    await session.abort()
    assert not events.idle.is_set()
    client.release("charge")
    await events.wait()
    assert session.answered == {}
    assert events.of("assistant.message_delta") == []
    assert [event.type.value for event in events.events] == [
        "user.message",
        "tool.execution_start",
        "external_tool.requested",
        "assistant.usage",
        "abort",
        "session.idle",
    ]
    await client.stop()


@_run
async def test_the_pre_tool_hook_is_called_and_recorded_and_the_pre_mcp_hook_is_not_called():
    events = _Events()
    calls = [scripted.Call(call_id, "find_issuer", {}) for call_id in ("c1", "c2")]
    client = _client(*calls, scripted.Idle())
    pre_tool = AsyncMock(return_value={"permissionDecision": "deny"})
    pre_mcp = Mock()
    hooks = {"on_pre_tool_use": pre_tool, "on_pre_mcp_tool_call": pre_mcp}
    tools = [_tool(AsyncMock(return_value="reply"))]
    session = await events.answer(client, tools=tools, hooks=hooks)
    assert pre_tool.await_count == 2
    expected_keys = {"sessionId", "timestamp", "workingDirectory", "toolName", "toolArgs"}
    for call in pre_tool.await_args_list:
        hook_input, context = call.args
        assert set(hook_input) == expected_keys
        assert isinstance(hook_input["timestamp"], datetime)
        assert hook_input["timestamp"].utcoffset() is not None
        assert hook_input["sessionId"] == "s1"
        assert (hook_input["toolName"], hook_input["toolArgs"]) == ("find_issuer", {})
        assert context == {"session_id": "s1"}
    assert session.hook_outputs == [{"permissionDecision": "deny"}, {"permissionDecision": "deny"}]
    pre_mcp.assert_not_called()


@_run
async def test_a_raising_pre_tool_hook_yields_no_decision(caplog: pytest.LogCaptureFixture) -> None:
    hook = AsyncMock(side_effect=ValueError("scripted hook failure"))
    handler = AsyncMock(return_value="reply")
    client = _client(scripted.Call("c1", "find_issuer", {}), scripted.Idle())

    session = await _Events().answer(
        client, tools=[_tool(handler)], hooks={"on_pre_tool_use": hook}
    )

    assert session.hook_outputs == [None]
    handler.assert_awaited_once()
    assert "ValueError" in caplog.text and "scripted hook failure" not in caplog.text


@_run
async def test_create_and_resume_are_separate() -> None:
    events = _Events()
    client = _client(scripted.Idle(), script_options={"on_resume": [scripted.Delta("Replayed")]})
    original = await client.create_session(on_event=events)
    assert (client.created, client.resumed) == (1, 0)
    assert not original.resumed
    await original.send("Question")
    await events.wait()
    assert events.of("assistant.message_delta") == []

    replay = _Events()
    resumed = await client.resume_session("s1", on_event=replay, continue_pending_work=False)
    assert (client.created, client.resumed) == (1, 1)
    assert resumed.session_id == original.session_id == "s1"
    assert resumed.resumed
    assert resumed.options["continue_pending_work"] is False
    assert replay.of("assistant.message_delta") == [{"deltaContent": "Replayed", "messageId": "m1"}]
    assert events.of("assistant.message_delta") == []
    assert await resumed.send("Follow up") == "u2"
    await replay.wait()
    assert len(replay.of("assistant.message_delta")) == 1


@_run
async def test_fresh_client_replays_the_script_selected_by_the_original_send() -> None:
    scripts = {
        "Question": scripted.Script(
            [scripted.Idle()], on_resume=[scripted.Delta("Retained replay")]
        )
    }
    make = scripted.factory(scripts.__getitem__)
    request = ClientRequest(7, LUNA, Path("/scripted"), {})
    client = make(request)
    assert isinstance(client, scripted.ScriptedClient)
    original = await _Events().answer(client)
    replay = _Events()

    await make(request).resume_session(original.session_id, on_event=replay)

    assert replay.of("assistant.message_delta") == [
        {"deltaContent": "Retained replay", "messageId": "m1"}
    ]


@_run
async def test_a_fresh_client_resume_replays() -> None:
    calls: list[str] = []

    def pick(text: str) -> scripted.Script:
        calls.append(text)
        return scripted.Script([], on_resume=[scripted.Delta("R")])

    client = scripted.factory(pick)(ClientRequest(7, LUNA, Path("/scripted"), {}))
    ev = _Events()
    await client.resume_session("s1", on_event=ev)
    await asyncio.sleep(0)
    assert calls == [""]
    assert ev.of("assistant.message_delta")


@_run
async def test_resume_keeps_the_first_script_after_a_second_send() -> None:
    scripts = {
        "First": scripted.Script([scripted.Idle()], on_resume=[scripted.Delta("First replay")]),
        "Second": scripted.Script([scripted.Idle()], on_resume=[scripted.Delta("Second replay")]),
    }
    make = scripted.factory(scripts.__getitem__)
    request = ClientRequest(7, LUNA, Path("/scripted"), {})
    events = _Events()
    session = await make(request).create_session(on_event=events)
    await session.send("First")
    await events.wait()
    events.idle.clear()
    await session.send("Second")
    await events.wait()

    replacement = make(request)
    assert (await replacement.create_session()).session_id != session.session_id
    replay = _Events()
    await replacement.resume_session(session.session_id, on_event=replay)
    assert replay.of("assistant.message_delta") == [
        {"deltaContent": "First replay", "messageId": "m1"}
    ]


@pytest.mark.parametrize(
    "kind",
    [
        "assistant.message_delta",
        "subagent.started",
        "assistant.turn_start",
        "assistant.usage",
        "tool.execution_start",
    ],
)
@_run
async def test_an_agent_event_of_any_type_reaches_the_handler(kind: str) -> None:
    client = _client(scripted.AgentEvent(kind, "a1"), scripted.Idle())
    events = _Events()
    await events.answer(client)
    (event,) = [e for e in events.events if e.type.value == kind]
    assert event.agent_id == "a1"


def test_an_unsupported_agent_event_is_refused_when_building_a_script() -> None:
    invalid = scripted.AgentEvent("session.idle", "a1")
    with pytest.raises(ValueError):
        scripted.Script([invalid])
    with pytest.raises(ValueError):
        scripted.Script([], on_resume=[invalid])


@_run
async def test_emitted_wire_names_an_agent_only_for_sub_agent_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parse = SessionEvent.from_dict
    envelopes: list[dict[str, Any]] = []

    def record(wire: dict[str, Any]) -> SessionEvent:
        envelopes.append(wire)
        return parse(wire)

    monkeypatch.setattr(SessionEvent, "from_dict", staticmethod(record))
    await _Events().answer(_client(scripted.TurnStart("t9", agent_id="a1"), scripted.Idle()))

    assert ["agentId" in wire for wire in envelopes] == [False, True, False]


@_run
async def test_playback_failure_logs_only_its_type_and_closes(
    caplog: pytest.LogCaptureFixture,
) -> None:
    events, closed = _Events(), asyncio.Event()
    client = _client(scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    close = Mock(side_effect=closed.set)
    client.on_close(close)
    handler = AsyncMock(side_effect=ValueError("scripted tool failure"))
    session = await client.create_session(on_event=events, tools=[_tool(handler)])
    await session.send("Question")
    await asyncio.wait_for(closed.wait(), timeout=2)

    assert not events.idle.is_set()
    close.assert_called_once_with()
    assert "ValueError" in caplog.text and "scripted tool failure" not in caplog.text


@_run
async def test_exit_closes_the_client_with_no_idle() -> None:
    events = _Events()
    closed = asyncio.Event()
    close = Mock(side_effect=closed.set)
    client = _client(scripted.Exit(), scripted.Idle())
    client.on_close(close)
    session = await client.create_session(on_event=events)
    await session.send("Question")
    await asyncio.wait_for(closed.wait(), timeout=2)
    assert not events.idle.is_set()
    close.assert_called_once_with()


def test_the_scripted_client_supplies_a_catalogue() -> None:
    client = _client()
    catalogue = asyncio.run(client.list_models())
    assert {row["id"]: row["supportedReasoningEfforts"] for row in catalogue} == {
        "gpt-6-luna": ["xhigh"],
        "gpt-6.1-sol": ["medium", "high"],
        "claude-opus-5.5": ["medium", "high"],
    }
    assert all("billing" not in row for row in catalogue)
    assert seat(catalogue, "copilot-luna-xhigh") == Seat(1_050_000)
    for effort in ("medium", "high"):
        assert seat(catalogue, f"copilot-sol-{effort}") == Seat(1_050_000)
        assert seat(catalogue, f"copilot-opus-{effort}") == Seat(1_050_000)


def test_the_scripted_runtime_is_not_imported_by_the_app() -> None:
    for directory in ("src", "react_frontend"):
        for path in (ROOT / directory).rglob("*"):
            if path.is_file():
                assert b"iq_scripted_runtime" not in path.read_bytes(), path


def test_the_scripted_factory_cannot_build_a_provider_client() -> None:
    path = ROOT / "proof" / "iq_scripted_runtime.py"
    source = path.read_text(encoding="utf-8")
    imports = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        if isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    assert {name for name in imports if name.split(".")[0] == "copilot"} == {
        "copilot.generated.session_events"
    }
    assert "real_client" not in source


@_run
async def test_pre_tool_deny_skips_handler_unless_enforce_hook_deny_is_false() -> None:
    deny = AsyncMock(return_value={"permissionDecision": "deny"})
    handler = AsyncMock(return_value="reply")
    events = _Events()
    client = _client(scripted.Call("c1", "find_issuer", {}), scripted.Idle())
    session = await events.answer(client, tools=[_tool(handler)], hooks={"on_pre_tool_use": deny})
    handler.assert_not_awaited()
    assert events.of("external_tool.requested") == []
    assert session.answered == {}
    assert session.requests == 1
    assert session.hook_outputs == [{"permissionDecision": "deny"}]

    observe_events = _Events()
    observe_client = _client(
        scripted.Call("c1", "find_issuer", {}),
        scripted.Idle(),
        script_options={"enforce_hook_deny": False},
    )
    observe_session = await observe_events.answer(
        observe_client, tools=[_tool(handler)], hooks={"on_pre_tool_use": deny}
    )
    handler.assert_awaited_once()
    assert len(observe_events.of("external_tool.requested")) == 1
    assert observe_session.answered == {"c1": "reply"}


@_run
async def test_unknown_tool_name_raises_descriptive_key_error() -> None:
    session = await _client().create_session(tools=[])
    with pytest.raises(KeyError, match="Unknown scripted tool 'missing_tool'"):
        await session._call(scripted.Call("c1", "missing_tool", {}), "t1")
