"""Run one IQ answer. Every end goes through `_last_act`, the only caller of `Spend.finish`;
a second terminal input finds the outcome latched. Logs carry types, never content."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import threading
from collections.abc import Callable, Coroutine, Iterator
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
from deploy_workflow.model.copilot_adapter import _ABORT_S, _FORCE_S

UNPROVEN = "a tool call from an earlier answer"
NOT_SENT = "not sent"
_FLUSH_CHARS = 512
_FLUSH_S = 0.2
_LOG = logging.getLogger(__name__)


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


def _category(error: Exception) -> str:
    return error.type_name if isinstance(error, SdkFailure) else type(error).__name__


def _abort_late(live: _Live) -> Callable[[asyncio.Future[None]], None]:
    """Log an abort that failed after its deadline passed, by category only (R23-25). Quiet only
    when our own forced termination ended the call (`live.termination` is no longer the abort,
    and the call raised `RuntimeDied`) or it was cancelled. A `RuntimeDied` before our
    termination started is the client dying by itself, and is logged (R23-27)."""

    def log(task: asyncio.Future[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        ours = isinstance(error, RuntimeDied) and live.termination is not task
        if isinstance(error, Exception) and not ours:
            _LOG.warning("IQ abort failed late (%s).", _category(error))

    return log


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
    limit: int  # `cap x allowance` usage events (PD-1a-10)
    end: asyncio.Future[_End] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )
    watch: set[_Live] | None = None
    fresh: _Connected | None = None
    session: IqSession | None = None
    early: _End | None = None  # the end asked for by Stop or the cap (PD-1a-41)
    termination: asyncio.Future[None] | None = None
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    sent: bool = False
    lost: bool = False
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
            self.end.set_result(self._keep_early(end))

    def _keep_early(self, end: _End) -> _End:
        """Once Stop or the cap asked for an end, every end keeps its state: an acknowledgement
        settles by the rule, a death or a forced termination forces unknown (PD-1a-41, -58)."""
        if (early := self.early) is None:
            return end
        return _End(early.state, early.cause, forced_unknown=end.dead, dead=end.dead)

    def outcome(self) -> _End:
        """The latched end; death when a recording failed or nothing was latched (R22-17)."""
        if self.end.done() and not self.lost:
            return self.end.result()
        return self._keep_early(self.death())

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
    _terminated: dict[int, asyncio.Event] = field(init=False, default_factory=dict)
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
                await self._drive(acquired)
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
                               WHERE p.session_id = m.session_id AND p.seq = m.seq - 1) AS prompt,
                              h.cap * h.allowance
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

    async def _drive(self, live: _Live) -> None:
        """The one owner of the end (R22-16, R22-23): an exception propagates to `_done` only after
        the last act, which gives death unless an end was latched first; so does a cancel."""
        try:
            try:
                await self._attempt(live)
            finally:
                live.closed = True
                try:
                    self._guarded(live, self._flush, live)  # unstored text sets `lost` (R22-17)
                finally:
                    await self._drop_session(live)
        finally:
            try:
                await self._enforced(live)
            finally:
                self._last_act(live.message_id, live.session_id, live.outcome())
                live.finished.set()
                live.session = live.fresh = live.watch = None  # a retired client is collectable

    @staticmethod
    async def _enforced(live: _Live) -> None:
        """Let the abort or termination in progress finish before the last act (PD-1a-42)."""
        live.latch(live.death())  # nothing latched: the end is death (R22-17)
        while (task := live.termination) is not None and not task.done():
            await asyncio.wait({task})  # a termination started meanwhile is awaited too

    async def _attempt(self, live: _Live) -> None:
        opened = await self._open(live)
        if opened is None:
            return
        connected, created = opened
        live.session = connected.session
        live.fresh = connected if created else None
        if not (self._publish(live, connected) and self._begin(live)):
            live.latch(_End("stopped"))
            return
        live.sent = True
        if self._swap(live, connected):
            try:
                live.send_id = await self._beside_terminated(
                    live, connected.session.send(live.prompt)
                )
            except RuntimeDied:
                live.latch(live.death())
            except SdkFailure as failure:
                _LOG.warning("IQ send failed (%s).", failure.type_name)
                live.latch(_End("failed", failure.type_name))
        await asyncio.shield(live.end)  # a cancel must not cancel the shared end (R22-25)

    async def _open(self, live: _Live) -> tuple[_Connected, bool] | None:
        """Create the SDK session, or reuse the one made on this same client."""
        try:
            with _sdk():
                client = await self.runtime.client_for(live.account_id, live.model)
            if live.end.done():
                return None  # latched while it waited: no session (adversary L3)
            self._watch(client, live)
            connected = self._connected.get(live.session_id)
            if connected is not None and connected.client is not client:
                del self._connected[live.session_id]  # its client was retired
                connected = None
            created = connected is None
            if connected is None:
                # events arrive on the per-send subscription, not the creation callback
                options = session_options(live.model, (), self.system, {}, lambda _event: None)
                raw = await self._beside_terminated(live, client.create_session(**options))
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
                connected.unsubscribe = connected.session.on(
                    lambda event: self._guarded(live, self._handle, live, event)
                )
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

    async def _disconnect(self, live: _Live, connected: _Connected) -> None:
        try:
            await self._beside_terminated(live, connected.session.disconnect())
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ disconnect failed (%s).", _category(error))

    def _publish(self, live: _Live, connected: _Connected) -> bool:
        with self.store.write() as db:
            published = chat.publish_sdk_session(
                db, live.message_id, live.generation, connected.session.session_id
            )
        if published:
            self._connected[live.session_id] = connected
            live.fresh = None  # kept now
        return published

    def _begin(self, live: _Live) -> bool:
        with self.store.write() as db:
            begun = chat.begin_send(
                db, live.message_id, live.generation, live.cap, now=self.clock()
            )
        if begun:
            self.waiters.bump(live.session_id)
        return begun

    @staticmethod
    def _guarded(live: _Live, call: Callable[..., None], *args: Any) -> None:
        """A call that did not complete lost a recording: the end is death (R22-17). It propagates;
        the SDK drops a handler's exception and logs its type."""
        done = False
        try:
            call(*args)
            done = True
        finally:
            if not done:
                live.lost = True
                live.latch(live.death())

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
                events = db.execute(
                    "SELECT usage_events FROM messages WHERE id = ?", (live.message_id,)
                ).fetchone()[0]
            if events >= live.limit and not live.closed:
                self._early(live, _End("capped"))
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
        elif live.sent and (kind == "session.idle" or (kind == "abort" and live.early)):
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

    async def _drop_session(self, live: _Live) -> None:
        """Stop watching; disconnect a session created and not kept, and on a dead end the cached
        one (R22-18); not on cancellation, when the host closes every client."""
        if live.watch is not None:
            live.watch.discard(live)
        dropped = (
            self._connected.pop(live.session_id, None) if live.outcome().dead else None
        ) or live.fresh
        task = asyncio.current_task()
        if dropped is not None and not (task and task.cancelling()):
            await self._disconnect(live, dropped)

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
        except (sqlite3.Error, ValueError, TypeError, LookupError) as error:
            # The transaction rolled back; start-up recovery ends the message.
            error_frames(_LOG, "IQ last act failed", error)
            return
        self.waiters.bump(session_id)

    def stop(self, session_id: str) -> bool:
        """The analyst's Stop, from a request thread: write the request, then wake the runner.
        False when no answer is running."""
        with self.store.write() as db:
            message = self.spend.stop(db, session_id, now=self.clock())
        if message is None:
            return False
        try:
            task = self.runtime.run(self._stop(session_id, message.id))
        except RuntimeError:
            _LOG.warning("IQ stop not woken (runtime_closed).")  # start-up recovery ends it
            return True
        self._tasks.add(task)
        task.add_done_callback(self._done)
        return True

    async def _stop(self, session_id: str, message_id: int) -> None:
        live = self._latest.get(session_id)
        if live is not None and live.message_id == message_id:
            self._early(live, _End("stopped"))

    def _early(self, live: _Live, end: _End) -> None:
        """Ask for an early end once; the first reason wins (PD-1a-41)."""
        if live.early is not None or live.end.done():
            return
        live.early = end
        task = asyncio.get_running_loop().create_task(self._enforce(live))
        self._tasks.add(task)
        task.add_done_callback(self._done)

    async def _enforce(self, live: _Live) -> None:
        """Abort, then wait `_ABORT_S` for the acknowledgement and `_FORCE_S` more for the last
        act. Each deadline is decided on the latch in the step that wakes, and a forced end is
        latched in that same step, so nothing later settles it (PD-1a-41, -42; R23-3)."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _ABORT_S
        if live.sent and live.session is not None and not live.end.done():
            call = self._beside_terminated(live, live.session.abort())
            abort = live.termination = asyncio.ensure_future(call)  # the last act waits (PD-1a-42)
            try:
                await asyncio.wait({abort}, timeout=_ABORT_S)  # a pending abort is not cancelled
                if not abort.done():
                    abort.add_done_callback(_abort_late(live))
                    raise TimeoutError  # the forced end below terminates it (PD-1a-42)
                abort.result()
            except (RuntimeDied, SdkFailure, TimeoutError) as error:
                _LOG.warning("IQ abort failed (%s).", _category(error))
        await asyncio.wait({live.end}, timeout=max(0.0, deadline - loop.time()))
        if live.end.done():
            finished = asyncio.ensure_future(live.finished.wait())
            await asyncio.wait({finished}, timeout=max(0.0, deadline + _FORCE_S - loop.time()))
            finished.cancel()
        if live.finished.is_set():
            return
        for each in {live, *(live.watch or ())}:  # the runners on its client (V-2, R23-18)
            each.latch(each.death())
        live.termination = asyncio.ensure_future(self._terminate(live.account_id))
        await asyncio.wait({live.termination})

    async def _terminate(self, account: int) -> None:
        """Mark the account terminated, which wakes every runner with SDK calls on its client,
        then terminate the runtime. Each runner ends its own message (V-2)."""
        gone = self._terminated.setdefault(account, asyncio.Event())
        gone.set()
        try:
            await self.runtime.terminate(account)
            _LOG.warning("IQ runtime terminated (unacknowledged end).")
        finally:
            if self._terminated.get(account) is gone:
                del self._terminated[account]

    async def _beside_terminated[T](self, live: _Live, call: Coroutine[Any, Any, T]) -> T:
        """Await an SDK call beside the account's terminated event (V-2); a woken runner waits
        for its cancelled call to end first."""
        gone = self._terminated.setdefault(live.account_id, asyncio.Event())
        task = asyncio.ensure_future(call)
        waiting = asyncio.ensure_future(gone.wait())
        try:
            await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
            if not task.done():
                task.cancel()
                await asyncio.wait({task}, timeout=_FORCE_S)
                raise RuntimeDied("The IQ runtime client was terminated.")
            with _sdk():
                return task.result()
        finally:
            task.cancel()
            waiting.cancel()
