"""Play deterministic SDK events for tests and browser proofs.

The empty text selector (``scripts("")``) supplies the setup script for a
stalled creation or a resume without a retained first-send script.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import UTC, datetime
from inspect import isawaitable
from itertools import count
from threading import Lock
from types import SimpleNamespace
from typing import Any, Literal, NamedTuple, cast
from uuid import uuid4

from copilot.generated.session_events import SessionEvent

from deploy_workflow.iq.runtime import ClientFactory, ClientRequest, RuntimeDied

TIMESTAMP = datetime(2026, 12, 17, 10, tzinfo=UTC)
LOG = logging.getLogger(__name__)


class Delta(NamedTuple):
    text: str
    message_id: str = "m1"


class TurnStart(NamedTuple):
    turn_id: str
    agent_id: str | None = None
    interaction: str | None = None


class Call(NamedTuple):
    call_id: str
    name: str
    arguments: dict[str, Any]
    turn: str | None = None
    announced: bool = True


class Announce(NamedTuple):
    call_id: str
    name: str
    turn: str | None = None


class Calls(NamedTuple):
    calls: tuple[Call, ...]


class Charge(NamedTuple):
    request_id: str | None
    nano_aiu: int | float | None
    finish: str = "stop"
    status: str = "complete"


class AgentEvent(NamedTuple):
    type: str
    agent_id: str


class Barrier(NamedTuple):
    name: str


class Idle: ...


class Exit: ...


class Dies: ...


class Fail(NamedTuple):
    error_type: str
    message: str = "scripted"


type ToolStep = Call | Announce | Calls
type Step = Delta | TurnStart | ToolStep | Charge | AgentEvent | Barrier | Idle | Fail | Exit | Dies

_AGENT_DATA: dict[str, dict[str, Any]] = {
    "subagent.started": {
        "agentDescription": "scripted",
        "agentDisplayName": "Explore",
        "agentName": "explore",
        "toolCallId": "c9",
    },
    "assistant.turn_start": {"turnId": "t9", "interactionId": "i1", "parentToolCallId": "c9"},
    "assistant.message_delta": {"deltaContent": "Leverage is ", "messageId": "m1"},
    "assistant.usage": {
        "model": "gpt-6-luna",
        "apiCallId": "r1",
        "inputTokens": 1200,
        "outputTokens": 300,
        "finishReason": "stop",
        "aiCreditsStatus": "complete",
        "copilotUsage": {"totalNanoAiu": 1_750_000_000_000},
    },
    "tool.execution_start": {
        "toolCallId": "c1",
        "toolName": "find_issuer",
        "arguments": {"query": "P2"},
        "turnId": "t1",
    },
}


@dataclass
class Script:
    steps: list[Step]
    ack: Literal["before_return", "after_return", "never"] = "before_return"
    force_stop_hangs: bool = False
    on_resume: list[Step] = field(default_factory=list)
    enforce_hook_deny: bool = True

    def __post_init__(self) -> None:
        if any(
            isinstance(step, AgentEvent) and step.type not in _AGENT_DATA
            for step in (*self.steps, *self.on_resume)
        ):
            raise ValueError("Unsupported scripted agent event type.")


@dataclass
class _Playback:
    aborts: int
    charges: int
    waiting_for_tool: bool = False
    disconnected: bool = False


@dataclass
class _SessionHistory:
    first_script: Script | None = None
    sends: int = 0


DEFAULT_CATALOGUE: list[dict[str, Any]] = [
    {
        "id": model,
        "name": name,
        "capabilities": {
            "supports": {"vision": False, "reasoningEffort": True},
            "limits": {"max_prompt_tokens": 1_050_000},
        },
        "policy": {"state": "enabled", "terms": ""},
        "supportedReasoningEfforts": efforts,
        "defaultReasoningEffort": efforts[0],
    }
    for model, name, efforts in (
        ("gpt-6-luna", "GPT-6 Luna", ["xhigh"]),
        ("gpt-6.1-sol", "GPT-6.1 Sol", ["medium", "high"]),
        ("claude-opus-5.5", "Claude Opus 5.5", ["medium", "high"]),
    )
]


class ScriptedSession:
    def __init__(self, client: ScriptedClient, session_id: str, options: dict[str, Any]) -> None:
        self.session_id, self.options = session_id, options
        self.resumed = False
        self.disconnected = False
        self.forked_from: tuple[str, str] | None = None
        self.requests = self.aborted = self._pending_acks = 0
        self.sent: list[str] = []
        self.answered: dict[str, str] = {}
        self.hook_outputs: list[Any] = []
        self._client = client
        self._history = client._history.setdefault(session_id, _SessionHistory())
        self._handlers: dict[object, Callable[[Any], None]] = {}
        self._playbacks: dict[asyncio.Task[None], _Playback] = {}
        self._script: Script | None = None
        if (handler := options.get("on_event")) is not None:
            self.on(handler)

    def on(self, handler: Callable[[Any], None], /) -> Callable[[], None]:
        subscription = object()
        self._handlers[subscription] = handler

        def unsubscribe() -> None:
            self._handlers.pop(subscription, None)

        return unsubscribe

    def _emit(self, kind: str, /, *, agent: str | None = None, **data: Any) -> None:
        wire: dict[str, Any] = {
            "id": str(uuid4()),
            "timestamp": TIMESTAMP.isoformat(),
            "parentId": None,
            "type": kind,
            "data": data,
        }
        if agent is not None:
            wire["agentId"] = agent
        event = SessionEvent.from_dict(wire)
        for handler in tuple(self._handlers.values()):
            handler(event)

    def _start(self, steps: list[Step]) -> asyncio.Task[None]:
        playback = _Playback(self.aborted, sum(isinstance(step, Charge) for step in steps))
        task = asyncio.create_task(self._play(steps, self._history.sends, playback))
        self._playbacks[task] = playback
        task.add_done_callback(self._played)
        return task

    def _played(self, task: asyncio.Task[None]) -> None:
        self._playbacks.pop(task)
        error = None if task.cancelled() else task.exception()
        if error is not None:
            self._playback_failure(error)
        else:
            self._ack_when_drained()

    def _playback_failure(self, error: BaseException) -> None:
        LOG.warning("Scripted playback failed (%s).", type(error).__name__)
        # A pending send observes its exception before the close notification.
        asyncio.get_running_loop().call_soon(self._client._close)

    async def send(self, text: str, /) -> str:
        if self._client._closed:
            raise RuntimeDied("The scripted runtime connection closed.")
        script = self._script = self._client._scripts(text)
        if self._history.first_script is None:
            self._history.first_script = script
        self._history.sends += 1
        self.sent.append(text)
        self.requests += 1
        message_id = f"u{self._history.sends}"
        interaction = f"i{self._history.sends}"
        self._emit("user.message", content=text, messageId=message_id, interactionId=interaction)
        playback = self._start(script.steps)
        if any(isinstance(step, Dies) for step in script.steps):
            try:
                await playback
            except Exception:  # noqa: BLE001 -- fail closed: RuntimeDied, no raw text
                raise RuntimeDied("The scripted runtime connection closed.") from None
        return message_id

    def _cancel(self) -> None:
        for task, playback in self._playbacks.items():
            playback.disconnected = True
            if task is not asyncio.current_task():
                task.cancel()

    async def disconnect(self) -> None:
        self.disconnected = True
        self._pending_acks = 0
        self._cancel()
        self._handlers.clear()

    async def abort(self) -> None:
        self.aborted += 1
        for task, playback in self._playbacks.items():
            if playback.waiting_for_tool:
                task.cancel()
        ack = self._script.ack if self._script else "before_return"
        if ack == "before_return":
            self._ack()
        elif ack == "after_return":
            self._pending_acks += 1
            asyncio.get_running_loop().call_soon(self._ack_when_drained)

    def _ack_when_drained(self) -> None:
        if self._pending_acks and not any(p.charges for p in self._playbacks.values()):
            pending, self._pending_acks = self._pending_acks, 0
            for _ in range(pending):
                self._ack()

    def _ack(self) -> None:
        if not self._client._closed:
            try:
                self._emit("abort", reason="user_initiated")
                self._emit("session.idle")
            except Exception as error:  # noqa: BLE001 -- fail closed: playback failure path
                self._playback_failure(error)

    def _enforce_hook_deny(self) -> bool:
        return True if self._script is None else self._script.enforce_hook_deny

    async def _run_pre_tool_hook(self, step: Call) -> Any:
        hook = self.options.get("hooks", {}).get("on_pre_tool_use")
        if hook is None:
            return None
        data = {
            "sessionId": self.session_id,
            "timestamp": TIMESTAMP,
            "workingDirectory": "/scripted",
            "toolName": step.name,
            "toolArgs": step.arguments,
        }
        try:
            result = hook(data, {"session_id": self.session_id})
            decision = await result if isawaitable(result) else result
        except Exception as error:  # noqa: BLE001 -- recorded as no decision, logs type name only
            LOG.warning("Scripted pre-tool hook failed (%s).", type(error).__name__)
            decision = None
        self.hook_outputs.append(decision)
        return decision

    async def _invoke_tool(self, step: Call, details: dict[str, Any], args: dict[str, Any]) -> str:
        tools = {tool.name: tool for tool in self.options.get("tools", ())}
        tool = tools.get(step.name)
        if tool is None:
            raise KeyError(f"Unknown scripted tool {step.name!r}.")
        request_id = f"q-{step.call_id}"
        external: dict[str, Any] = {
            "requestId": request_id,
            "sessionId": self.session_id,
            **details,
            **args,
        }
        self._emit("external_tool.requested", **external)
        invocation = SimpleNamespace(
            session_id=self.session_id,
            tool_call_id=step.call_id,
            tool_name=step.name,
            arguments=step.arguments,
            available_tools=None,
            agent_id=None,
            request_id=request_id,
        )
        return cast(str, await tool.handler(invocation))

    async def _call(self, step: ToolStep, turn: str | None) -> None:
        if isinstance(step, Calls):
            async with asyncio.TaskGroup() as group:
                for call in step.calls:
                    group.create_task(self._call(call, turn))
            return
        args: dict[str, Any] = {"arguments": step.arguments} if isinstance(step, Call) else {}
        turn = step.turn if step.turn is not None else turn
        details: dict[str, Any] = {"toolCallId": step.call_id, "toolName": step.name}
        if isinstance(step, Announce) or step.announced:
            self._emit("tool.execution_start", turnId=turn, **details, **args)
        if isinstance(step, Announce):
            return
        aborts = self.aborted
        decision = await self._run_pre_tool_hook(step)
        if self.aborted != aborts or self._client._closed:
            return
        if (
            self._enforce_hook_deny()
            and isinstance(decision, Mapping)
            and decision.get("permissionDecision") == "deny"
        ):
            return
        reply = await self._invoke_tool(step, details, args)
        if self.aborted == aborts and not self._client._closed:
            self.answered[step.call_id] = reply
            self.requests += 1

    def _charge(self, charge: Charge) -> None:
        model = self.options.get("model") or "gpt-6-luna"
        data: dict[str, Any] = {"model": model, "aiCreditsStatus": charge.status}
        if charge.request_id is not None:
            data["apiCallId"] = charge.request_id
        if charge.nano_aiu is not None:
            data["copilotUsage"] = {"totalNanoAiu": charge.nano_aiu}
        self._emit("assistant.usage", finishReason=charge.finish, **data)

    async def _play_tool(self, step: ToolStep, turn: str | None, playback: _Playback) -> None:
        playback.waiting_for_tool = True
        try:
            await self._call(step, turn)
            if playback.aborts != self.aborted:
                # A handler can request abort itself and return before cancellation is delivered.
                await asyncio.sleep(0)
        except asyncio.CancelledError:
            if playback.disconnected or playback.aborts == self.aborted:
                raise
        finally:
            playback.waiting_for_tool = False

    def _play_event(self, step: Step) -> None:
        """Emit the steps that are a single event (or close the client)."""
        match step:
            case Delta(text, message):
                self._emit("assistant.message_delta", deltaContent=text, messageId=message)
            case AgentEvent(kind, agent):
                self._emit(kind, agent=agent, **_AGENT_DATA[kind])
            case Idle():
                self._emit("session.idle")
            case Fail(error_type, message):
                self._emit("session.error", errorType=error_type, message=message)
            case Exit():
                self._client._close()

    async def _play(self, steps: list[Step], send_number: int, playback: _Playback) -> None:
        turn: str | None = None
        for step in steps:
            if playback.disconnected:
                return
            if self.aborted != playback.aborts and not isinstance(step, (Charge, Barrier)):
                continue
            match step:
                case TurnStart(turn, agent, interaction):
                    identity = f"i{send_number}" if interaction is None else interaction
                    data = {"turnId": turn, "interactionId": identity}
                    self._emit("assistant.turn_start", agent=agent, **data)
                case Call() | Announce() | Calls():
                    await self._play_tool(step, turn, playback)
                case Charge():
                    self._charge(step)
                    playback.charges -= 1
                    self._ack_when_drained()
                case Barrier(name):
                    await self._client._wait(name)
                case Dies():
                    raise RuntimeDied("The scripted runtime connection closed.")
                case _:
                    self._play_event(step)


class ScriptedClient:
    """Play SDK sessions from scripted steps.

    All clients from one factory share the session ID sequence (``s<n>``) and consume
    creation barriers once per session ID, so a second client's first session is not ``s1``.
    """

    def __init__(
        self,
        scripts: Callable[[str], Script],
        catalogue: list[dict[str, Any]],
        create_barrier: dict[str, str],
        history: dict[str, _SessionHistory],
        ids: Iterator[int],
    ) -> None:
        self.started = self.stopped = self.force_stopped = self.created = self.resumed = 0
        self.forked: list[tuple[str, str]] = []
        self.sessions: list[ScriptedSession] = []
        self._opening: set[ScriptedSession] = set()
        self._history, self._ids = history, ids
        self._scripts, self._catalogue = scripts, catalogue
        self._create_barrier = create_barrier
        self._barriers: dict[str, Future[None]] = {}
        self._lock = Lock()
        self._closed = False
        self._on_close: list[Callable[[], None]] = []

    async def start(self) -> None:
        self.started += 1

    async def list_models(self) -> list[dict[str, Any]]:
        return self._catalogue

    async def create_session(self, **options: Any) -> ScriptedSession:
        self.created += 1
        session_id = f"s{next(self._ids)}"
        while session_id in self._history:
            session_id = f"s{next(self._ids)}"
        return await self._open(session_id, options)

    async def resume_session(self, session_id: str, **options: Any) -> ScriptedSession:
        self.resumed += 1
        session = await self._open(session_id, options, resumed=True)
        if (script := session._script) is not None and script.on_resume:
            session._start(script.on_resume)
            await asyncio.sleep(0)
        return session

    async def fork_session(
        self, session_id: str, to_event_id: str, **options: Any
    ) -> ScriptedSession:
        new_id = f"s{next(self._ids)}"
        while new_id in self._history:
            new_id = f"s{next(self._ids)}"
        session = await self._open(new_id, options)
        session.forked_from = (session_id, to_event_id)
        self.forked.append((session_id, to_event_id))
        return session

    async def _open(
        self, session_id: str, options: dict[str, Any], *, resumed: bool = False
    ) -> ScriptedSession:
        if self._closed:
            raise RuntimeDied("The scripted runtime connection closed.")
        session = ScriptedSession(self, session_id, options)
        if resumed:
            session.resumed = True
            session._script = session._history.first_script or self._scripts("")
        if (barrier := self._create_barrier.pop(session_id, None)) is not None:
            self._opening.add(session)
            try:
                await self._wait(barrier)
            finally:
                self._opening.remove(session)
        if self._closed:
            raise RuntimeDied("The scripted runtime connection closed.")
        self.sessions.append(session)
        return session

    async def _wait(self, name: str) -> None:
        with self._lock:
            barrier = self._barriers.setdefault(name, Future())
        await asyncio.shield(asyncio.wrap_future(barrier))

    def release(self, name: str) -> None:
        with self._lock:
            barrier = self._barriers.setdefault(name, Future())
            if not barrier.done():
                barrier.set_result(None)

    def on_close(self, handler: Callable[[], None]) -> None:
        self._on_close.append(handler)

    def _close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for session in self.sessions:
            session._cancel()
        with self._lock:
            for barrier in self._barriers.values():
                if not barrier.done():
                    barrier.set_result(None)
        for handler in tuple(self._on_close):
            try:
                handler()
            except Exception as error:  # noqa: BLE001 -- client already closed, logs type name only
                LOG.warning("Scripted close handler failed (%s).", type(error).__name__)

    async def stop(self) -> None:
        self.stopped += 1
        self._close()

    async def force_stop(self) -> None:
        self.force_stopped += 1
        sessions = (*self.sessions, *self._opening)
        scripted_hang = any(s._script and s._script.force_stop_hangs for s in sessions)
        needs_setup = any(s._script is None for s in self._opening)
        if scripted_hang or (needs_setup and self._scripts("").force_stop_hangs):
            await asyncio.Future()
        self._close()


def factory(
    scripts: Callable[[str], Script],
    *,
    catalogue: list[dict[str, Any]] = DEFAULT_CATALOGUE,
    create_barrier: dict[str, str] | None = None,
) -> ClientFactory:
    """Share first-send scripts across clients. ``scripts("")`` selects setup activity.

    All clients from one factory share the session ID sequence (``s<n>``) and consume
    creation barriers once per session ID, so a second client's first session is not ``s1``.
    """
    history: dict[str, _SessionHistory] = {}
    barriers = dict(create_barrier or {})
    ids = count(1)

    def make(_request: ClientRequest) -> ScriptedClient:
        return ScriptedClient(scripts, catalogue, barriers, history, ids)

    return make
