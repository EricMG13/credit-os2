"""Frozen wire and scheduling examples for the proof-only IQ runtime."""

import asyncio
import json
from collections.abc import Callable, Coroutine
from functools import wraps
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
from copilot.generated.session_events import SessionEvent

from deploy_workflow.iq.runtime import ClientRequest, RuntimeDied
from deploy_workflow.model.copilot_adapter import ToolDef
import proof.iq_scripted_runtime as scripted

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
        wire = dict(id=event_id, timestamp=TIMESTAMP, parentId=None, type=kind, data=data)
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
