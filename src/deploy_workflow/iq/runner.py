"""Run one IQ answer. Every end goes through `_last_act`, the only caller of `Spend.finish`;
a second terminal input finds the outcome latched. Logs carry types, never content."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from weakref import WeakKeyDictionary

from deploy_workflow.iq import chat, runtime
from deploy_workflow.iq.chat import Waiters
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import IqSession, Runtime, RuntimeDied, session_options
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.spend import Spend, usage_of_event

UNPROVEN = "a tool call from an earlier answer"
NOT_SENT = "not sent"
_FLUSH_CHARS = 512
_FLUSH_S = 0.2
_LOG = logging.getLogger(__name__)
# What a store write for one event can raise; each is logged by type and position.
_STORE_ERRORS = (sqlite3.Error, ValueError, TypeError, LookupError)


class SdkFailure(Exception):
    """An SDK call failed, not by runtime death; the type name only."""

    def __init__(self, type_name: str) -> None:
        super().__init__(type_name)
        self.type_name = type_name


@contextmanager
def _sdk() -> Iterator[None]:
    """Translate any SDK failure but runtime death into `SdkFailure`, dropping its text."""
    try:
        yield
    except RuntimeDied:
        raise
    except Exception as error:
        raise SdkFailure(type(error).__name__) from error


def _category(error: RuntimeDied | SdkFailure) -> str:
    return error.type_name if isinstance(error, SdkFailure) else type(error).__name__


@dataclass(frozen=True)
class Identity:
    """The current send's identity (PD-1a-56)."""

    generation: int
    send_id: str | None
    interaction: str | None
    turns: frozenset[str]
    calls: frozenset[str]


@dataclass(frozen=True)
class _End:
    state: str
    cause: str | None = None
    forced_unknown: bool = False
    dead: bool = False


@dataclass(eq=False)
class _Live:
    """One running message: what its subscription's events fill in."""

    message_id: int
    session_id: str
    generation: int
    account_id: int
    model: str
    cap: int
    prompt: str = field(repr=False)
    end: asyncio.Future[_End] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )
    watch: set[_Live] | None = None
    fresh: _Connected | None = None
    sent: bool = False
    closed: bool = False
    requests: int = 1
    turn_starts: int = 0
    send_id: str | None = None
    users: dict[str, str | None] = field(default_factory=dict)
    starts: list[tuple[str | None, str | None]] = field(default_factory=list)
    announced: list[tuple[str | None, str | None]] = field(default_factory=list)
    parts: list[str] = field(default_factory=list, repr=False)
    size: int = 0
    timer: asyncio.TimerHandle | None = None

    def latch(self, end: _End) -> None:
        """Record the first terminal input; later ones are no-ops."""
        if not self.end.done():
            self.closed = True
            self.end.set_result(end)

    def death(self) -> _End:
        """Runtime death: interrupted once authorised, else never sent (U-2)."""
        if self.sent:
            return _End("interrupted", forced_unknown=True, dead=True)
        return _End("failed", NOT_SENT, dead=True)

    def identity(self) -> Identity:
        interaction = self.users.get(self.send_id) if self.send_id is not None else None
        turns = frozenset(
            t
            for t, i in self.starts
            if t is not None and interaction is not None and i == interaction
        )
        calls = frozenset(c for c, t in self.announced if c is not None and t in turns)
        return Identity(self.generation, self.send_id, interaction, turns, calls)


@dataclass
class _Connected:
    session: IqSession
    watch: set[_Live]
    client: Any
    unsubscribe: Callable[[], None] | None = None


def _unsubscribed(_event: Any) -> None:
    """The creation callback; events arrive on the per-send subscription."""


@dataclass(eq=False)
class Runner:
    store: ChatStore
    runtime: Runtime
    spend: Spend
    waiters: Waiters
    system: str = field(kw_only=True)
    clock: Callable[[], datetime] = field(kw_only=True)
    _connected: dict[str, _Connected] = field(init=False, default_factory=dict)
    _watched: WeakKeyDictionary[Any, set[_Live]] = field(
        init=False, default_factory=WeakKeyDictionary
    )
    _latest: dict[str, _Live] = field(init=False, default_factory=dict)
    _tasks: set[Any] = field(init=False, default_factory=set)
    _running: set[int] = field(init=False, default_factory=set)
    _lock: threading.Lock = field(init=False, default_factory=threading.Lock)

    def start(self, session_id: str, message_id: int) -> None:
        """Run the message after its send transaction committed; return at once."""
        with self._lock:
            if message_id in self._running:
                _LOG.warning("IQ start ignored (duplicate_start).")
                return
            self._running.add(message_id)
        try:
            task = self.runtime.run(self._run(session_id, message_id))
        except RuntimeError:
            self._running.discard(message_id)
            raise
        self._tasks.add(task)
        task.add_done_callback(self._done)

    def identity_of(self, session_id: str) -> Identity | None:
        return live.identity() if (live := self._latest.get(session_id)) else None

    def _done(self, task: Any) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            error_frames(_LOG, "IQ runner stopped", error)

    async def _run(self, session_id: str, message_id: int) -> None:
        try:
            acquired = self._acquire(message_id)
            if isinstance(acquired, _Live):
                try:
                    end = await self._drive(acquired)
                except asyncio.CancelledError:
                    self._conclude(acquired, acquired.death())
                    raise
                self._conclude(acquired, end)
            elif acquired is not None:
                self._last_act(message_id, session_id, acquired)
        finally:
            with self._lock:
                self._running.discard(message_id)

    def _acquire(self, message_id: int) -> _Live | _End | None:
        with self.store.write() as db:
            generation = chat.acquire_generation(db, message_id)
            if generation is not None:
                row = db.execute(
                    """SELECT m.session_id, s.owner_id, s.model, h.cap,
                              (SELECT p.body FROM messages AS p
                               WHERE p.session_id = m.session_id AND p.seq = m.seq - 1) AS prompt
                       FROM messages AS m JOIN holds AS h ON h.id = m.hold_id
                       JOIN sessions AS s ON s.id = m.session_id WHERE m.id = ?""",
                    (message_id,),
                ).fetchone()
                if row is None:
                    raise chat.Missing("The message has no hold.")
                live = _Live(message_id, row[0], generation, *row[1:])
                self._latest[live.session_id] = live
                return live
        with self.store.read() as db:
            row = db.execute(
                "SELECT state, stop_requested FROM messages WHERE id = ?", (message_id,)
            ).fetchone()
        if row is not None and row["state"] == "saved" and row["stop_requested"]:
            return _End("stopped")
        return None

    async def _drive(self, live: _Live) -> _End:
        """Every store failure here is classified like runtime death (U-2), then ended."""
        try:
            return await self._attempt(live)
        except _STORE_ERRORS as error:
            error_frames(_LOG, "IQ message failed", error)
            live.latch(live.death())
        if live.fresh is not None:
            await self._disconnect(live.fresh)
        return live.end.result()

    async def _attempt(self, live: _Live) -> _End:
        opened = await self._open(live)
        if opened is None or live.end.done():
            return await live.end
        connected, created = opened
        live.fresh = connected if created else None
        if not self._publish(live, connected):
            if created:
                await self._disconnect(connected)
            return _End("stopped")
        live.fresh = None
        if live.end.done():
            return live.end.result()
        if not self._begin(live):
            return _End("stopped")
        live.sent = True
        if self._swap(live, connected):
            try:
                with _sdk():
                    live.send_id = await connected.session.send(live.prompt)
            except RuntimeDied:
                live.latch(live.death())
            except SdkFailure as failure:
                _LOG.warning("IQ send failed (%s).", failure.type_name)
                live.latch(_End("failed", failure.type_name))
        return await live.end

    async def _open(self, live: _Live) -> tuple[_Connected, bool] | None:
        """Create the SDK session, or reuse the one made on this same client."""
        try:
            with _sdk():
                client = await self.runtime.client_for(live.account_id, live.model)
            self._watch(client, live)
            connected = self._connected.get(live.session_id)
            if connected is not None and connected.client is not client:
                del self._connected[live.session_id]  # its client was retired
                connected = None
            created = connected is None
            if connected is None:
                options = session_options(live.model, (), self.system, {}, _unsubscribed)
                with _sdk():
                    raw = await client.create_session(**options)
                connected = _Connected(raw, live.watch or set(), client)
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ set-up failed (%s).", _category(error))
            live.latch(_End("failed", NOT_SENT, dead=isinstance(error, RuntimeDied)))
            return None
        return None if live.end.done() else (connected, created)

    def _swap(self, live: _Live, connected: _Connected) -> bool:
        """Replace the session's one live subscription, after the first authorisation."""
        try:
            with _sdk():
                if connected.unsubscribe is not None:
                    connected.unsubscribe()
                connected.unsubscribe = connected.session.on(self._subscription(live))
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ subscription failed (%s).", _category(error))
            live.latch(live.death())
            return False
        return True

    def _watch(self, client: Any, live: _Live) -> None:
        lives = self._watched.get(client)
        if lives is None:
            lives = self._watched[client] = set()
            client.on_close(lambda: self._closed(lives))
        live.watch = lives
        lives.add(live)

    def _closed(self, lives: set[_Live]) -> None:
        for live in tuple(lives):
            live.latch(live.death())
        for session_id, connected in tuple(self._connected.items()):
            if connected.watch is lives:
                del self._connected[session_id]

    async def _disconnect(self, connected: _Connected) -> None:
        try:
            with _sdk():
                await connected.session.disconnect()
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ disconnect failed (%s).", _category(error))

    def _publish(self, live: _Live, connected: _Connected) -> bool:
        with self.store.write() as db:
            published = chat.publish_sdk_session(
                db, live.message_id, live.generation, connected.session.session_id
            )
        if published:
            self._connected[live.session_id] = connected
        return published

    def _begin(self, live: _Live) -> bool:
        with self.store.write() as db:
            begun = chat.begin_send(
                db, live.message_id, live.generation, live.cap, now=self.clock()
            )
        if begun:
            self.waiters.bump(live.session_id)
        return begun

    def _subscription(self, live: _Live) -> Callable[[Any], None]:
        def deliver(event: Any) -> None:
            self._guarded(live, self._handle, live, event)

        return deliver

    def _guarded(self, live: _Live, call: Callable[..., None], *args: Any) -> None:
        """Fail closed on any exception: the SDK drops a handler's exception, so it is logged by
        type name, latched as runtime death (the conservative outcome, PD-1a-58) and re-raised."""
        try:
            call(*args)
        except Exception as error:
            error_frames(_LOG, "IQ event handling failed", error)
            live.latch(live.death())
            raise

    def _handle(self, live: _Live, event: Any) -> None:
        kind: str = event.type.value
        data: dict[str, Any] = event.data.to_dict()
        if kind == "assistant.usage":
            with self.store.write() as db:
                self.spend.record_usage(
                    db,
                    live.session_id,
                    usage_of_event(event),
                    generation=live.generation,
                    now=self.clock(),
                )
        elif not live.closed and event.agent_id is None:
            self._own(live, kind, data)

    def _own(self, live: _Live, kind: str, data: dict[str, Any]) -> None:
        """Events of this message's own agent: identity, text and the terminal inputs."""
        if kind == "user.message":
            live.users[data.get("messageId", "")] = data.get("interactionId")
        elif kind == "assistant.turn_start":
            live.starts.append((data.get("turnId"), data.get("interactionId")))
            live.turn_starts += 1
            if live.turn_starts != live.requests:
                _LOG.warning("IQ turn start differs from the request count (turn_start_mismatch).")
        elif kind == "assistant.message":
            for request in data.get("toolRequests") or ():
                live.announced.append((request.get("toolCallId"), data.get("turnId")))
        elif kind == "tool.execution_start":
            live.announced.append((data.get("toolCallId"), data.get("turnId")))
        elif kind == "assistant.message_delta":
            self._delta(live, data.get("deltaContent", ""))
        elif kind == "session.idle" and live.sent:
            live.latch(_End("complete"))
        elif kind == "session.error":
            error_type = data.get("errorType")
            if isinstance(error_type, str) and error_type in runtime.REPORTED_ERRORS:
                live.latch(_End("failed", error_type))
            else:
                live.latch(live.death())

    def _delta(self, live: _Live, text: str) -> None:
        live.parts.append(text)
        live.size += len(text)
        if live.size >= _FLUSH_CHARS:
            self._flush(live)
        elif live.timer is None:
            live.timer = asyncio.get_running_loop().call_later(
                _FLUSH_S, self._guarded, live, self._flush, live
            )

    def _flush(self, live: _Live) -> None:
        if live.timer is not None:
            live.timer.cancel()
            live.timer = None
        if not live.parts:
            return
        text, live.parts, live.size = "".join(live.parts), [], 0
        with self.store.write() as db:
            chat.append_text(db, live.message_id, text, now=self.clock())
        self.waiters.bump(live.session_id)

    def _conclude(self, live: _Live, end: _End) -> None:
        self._last_act(live.message_id, live.session_id, self._settle_text(live, end))

    def _settle_text(self, live: _Live, end: _End) -> _End:
        """Store the text so far before the terminal state; unstored text means interrupted."""
        live.closed = True
        try:
            self._flush(live)
        except _STORE_ERRORS as error:
            error_frames(_LOG, "IQ text flush failed", error)
            end = live.death()
        if live.watch is not None:
            live.watch.discard(live)
        if end.dead:
            self._connected.pop(live.session_id, None)
        return end

    def _last_act(self, message_id: int, session_id: str, end: _End) -> None:
        """The only writer of a terminal state: one `Spend.finish`, after the SDK calls returned."""
        try:
            with self.store.write() as db:
                self.spend.finish(
                    db,
                    message_id,
                    end.state,
                    cause=end.cause,
                    forced_unknown=end.forced_unknown,
                    now=self.clock(),
                )
        except _STORE_ERRORS as error:
            # The transaction rolled back; start-up recovery ends the message.
            error_frames(_LOG, "IQ last act failed", error)
            return
        self.waiters.bump(session_id)
