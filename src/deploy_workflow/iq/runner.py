"""Run one IQ answer. Every end goes through `_last_act`, the only caller of `Spend.finish`;
a second terminal input finds the outcome latched. Logs carry types, never content."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import ROUND_DOWN, Context, Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal
from weakref import WeakKeyDictionary

from deploy_workflow.accounts.store import utc_text
from deploy_workflow.iq import (
    chains,
    chat,
    files,
    forks,
    holds,
    labels,
    memory,
    outbound,
    outbound_policy,
    queue,
    runtime,
    sdk_config,
    session_locks,
    turn_prepare,
    typed_results,
    workbench_schema,
)
from deploy_workflow.iq.chat import REFUSED_CAUSE, Label, Labelled, Pin, Waiters
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import (
    IqSession,
    Runtime,
    RuntimeDied,
    resume_options,
    session_options,
)
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.spend import Hold, Spend, _hold, month_of, usage_of_event
from deploy_workflow.iq.turn_prepare import TurnTools, framed_opening, turn_binding, turn_tools
from deploy_workflow.model.copilot_adapter import _ABORT_S, _FORCE_S, ToolDef
from deploy_workflow.model.pricing import money_text
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

UNPROVEN = "a tool call from an earlier answer"
NOT_SENT = "not sent"
CONTINUE = "continue in a new chat"
LAST_STEP = "last step: answer now"
TOOL_FAILED = "That tool failed."
MAX_TURN_TOOL_CALLS: Final = 12
MAX_CONSECUTIVE_NO_PROGRESS: Final = 2
MAX_TURN_SECONDS: Final = 180.0
_CAPABILITY_UNAVAILABLE = "capability_unavailable:"
_HOST_END_CAUSES = frozenset(
    {
        "tool_call_limit",
        "no_progress_limit",
        "turn_timeout",
        "outbound_tool_locked",
        "outbound_policy_unreadable",
    }
)
_FLUSH_CHARS = 512
_FLUSH_S = 0.2
_RESUME_S = 30.0
_MAX_IDENTITIES = 1024
_CAUSE_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")
_LOG = logging.getLogger(__name__)
_WEB_TOOLS = frozenset({"web_search", "sec_fetch"})
_COS_TOOLS = frozenset(
    {
        "check_evidence",
        "compare_figures",
        "find_issuer",
        "get_facts",
        "list_runs",
        "my_watchlists",
        "propose_run_draft",
        "run_figures",
        "run_findings",
        "rv_book_rows",
        "search_evidence",
        "search_passages",
        "signal_item",
        "signal_search",
        "topic_inputs",
    }
)


class SdkFailure(Exception):
    """An SDK call failed, not by runtime death; the type name only."""

    def __init__(self, type_name: str) -> None:
        super().__init__(type_name)
        self.type_name = type_name


@contextmanager
def _sdk() -> Iterator[None]:
    """Translate any SDK failure but runtime death into `SdkFailure`."""
    try:
        yield
    except RuntimeDied:
        raise
    except Exception as error:
        raise SdkFailure(type(error).__name__) from error


def _category(error: Exception) -> str:
    return error.type_name if isinstance(error, SdkFailure) else type(error).__name__


def _opt_str(value: Any, *, allow_empty: bool = False) -> str | None:
    if not isinstance(value, str):
        return None
    return value if allow_empty or value else None


def _safe_cause(type_name: str) -> str:
    """Normalize an exception type name to satisfy `messages.cause` CHECK constraint."""
    if _CAUSE_RE.fullmatch(type_name):
        return type_name
    stripped = re.sub(r"[^A-Za-z0-9_]", "", type_name).lstrip("_0123456789")[:64]
    return stripped if _CAUSE_RE.fullmatch(stripped) else "SdkError"


def _abort_late(live: _Live) -> Callable[[asyncio.Future[None]], None]:
    """Log an abort that failed after its deadline passed, by category only (R23-25). Quiet only
    when our own forced termination ended the call (`live.terminating` is True and the call
    raised `RuntimeDied`) or it was cancelled. A `RuntimeDied` before our termination started
    is the client dying by itself, and is logged (R23-27)."""

    def log(task: asyncio.Future[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        ours = isinstance(error, RuntimeDied) and live.terminating
        if isinstance(error, Exception) and not ours:
            _LOG.warning("IQ abort failed late (%s).", _category(error))

    return log


@dataclass(frozen=True)
class ToolContext:
    """Session and pin snapshot handed to a tool invocation."""

    account_id: int
    session_id: str
    label: Label
    pinned: tuple[Pin, ...]


@dataclass(frozen=True)
class Tool:
    """An IQ tool registered on the runner."""

    name: str
    description: str
    parameters: dict[str, Any]
    inbound: bool
    run: Callable[[Mapping[str, Any], ToolContext], Labelled]
    requires_cos: bool = field(default=False, kw_only=True)


def _requires_cos(tool: Tool) -> bool:
    return bool(getattr(tool, "requires_cos", False)) or tool.name in _COS_TOOLS


def _tool_allowed(tool: Tool, settings: TurnTools) -> bool:
    return (settings.cos_enabled or not _requires_cos(tool)) and (
        settings.web_enabled or tool.name not in _WEB_TOOLS
    )


def _web_disabled(_db: sqlite3.Connection, _session_id: str) -> outbound.Policy:
    return outbound.Policy(outbound.Guard(), None, deny_reason="web_disabled")


class _StepBudgetRefused(Exception):
    """The next request cannot be reserved within the current budget."""


def _cancel_all(waiters: set[asyncio.Future[None]] | None) -> None:
    if waiters:
        for waiter in tuple(waiters):
            waiter.cancel()


async def _drain_self_cancel(task: asyncio.Task[Any]) -> None:
    """Clear a pending self-cancellation if `client_for` exited before raising CancelledError."""
    try:
        await asyncio.sleep(0)
    except asyncio.CancelledError:
        if task.uncancel() > 0:
            raise
    else:
        if task.uncancel() > 0:
            raise asyncio.CancelledError


def _track_wait(live: _Live, task: asyncio.Future[Any] | None) -> None:
    if task is not None and task not in live.waits:
        live.waits.append(task)


def _track_termination(live: _Live, task: asyncio.Future[Any] | None) -> None:
    live.termination = task
    _track_wait(live, task)


def _idle_abort_late(task: asyncio.Future[None]) -> None:
    if not task.cancelled() and isinstance(err := task.exception(), Exception):
        _LOG.warning("IQ idle abort failed late (%s).", _category(err))


def _clear_slot(slot: list[_Live | None] | None) -> None:
    if slot is not None:
        slot[0] = None


def _unsubscribe_idle(unsubscribe: Callable[[], None] | None) -> None:
    if unsubscribe is not None:
        try:
            with _sdk():
                unsubscribe()
        except (RuntimeDied, SdkFailure) as error:
            _LOG.debug("IQ idle unsubscribe failed (%s).", _category(error))


class _Retry: ...


_RETRY = _Retry()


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


def _tool_outcome(last_step: bool, text: str, reply: str | None, early: _End | None) -> str:
    if reply is None:
        if early is not None:
            if early.state == "capped":
                return "capped"
            if early.state == "stopped" and early.cause is None:
                return "interrupted"
        return "refused"
    if last_step:
        return "capped"
    return "failed" if text == TOOL_FAILED else "ok"


_TOOL_REFUSAL = re.compile(
    r"^(?:invalid (?:\w+ )*(?:arguments?|request|query)\b|unavailable\b|query is too long\.$)"
    r"|(?:not pinned|not attached|is unavailable|cannot (?:be )?read)\b",
    re.IGNORECASE,
)


def _no_progress_result(labelled: Labelled) -> str | None:
    text = labelled.text.strip()
    if not text or text == TOOL_FAILED:
        return ""
    if labelled.cites:
        return None
    if len(text) <= 200 and not text.startswith("{") and _TOOL_REFUSAL.search(text):
        return ""
    if not text.startswith("{") or '"error"' not in text:
        return None
    try:
        result = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return text if isinstance(result, dict) and result.get("error") else None


def _invalid_basis(valid: bool | None) -> _End | None:
    return None if valid is True else _End("refused", REFUSED_CAUSE, dead=True)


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
    hold: Hold
    protected: bool = False
    inherited_basis: bool = False
    cohort_step: bool = False
    tool_settings: TurnTools = field(default_factory=TurnTools)
    sdk_session_id: str | None = None
    opening: str | None = field(default=None, repr=False)
    end: asyncio.Future[_End] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    intake_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)
    held: set[asyncio.Future[None]] = field(default_factory=set)
    watch: set[_Live] | None = None
    fresh: _Connected | None = None
    resume_slot: list[_Live | None] | None = None
    session: IqSession | None = None
    client: Any = None
    early: _End | None = None  # the end asked for by Stop or the cap (PD-1a-41)
    abort_task: asyncio.Future[None] | None = None
    termination: asyncio.Future[Any] | None = None
    terminating: bool = False
    acked: bool = False
    enforce_task: asyncio.Task[None] | None = None
    waits: list[asyncio.Future[Any]] = field(default_factory=list)
    finished: asyncio.Event = field(default_factory=asyncio.Event)
    sent: bool = False
    lost: bool = False
    closed: bool = False
    breach_stop_requested: bool = False
    needs_idle_abort: bool = False
    requests: int = 1
    tool_calls: int = 0
    consecutive_no_progress: int = 0
    last_tool_result: tuple[str, object, str] | None = field(default=None, repr=False)
    step_holds: bool = False
    turn_starts: int = 0
    send_id: str | None = None
    users: dict[str, str | None] = field(default_factory=dict)
    starts: list[tuple[str | None, str | None]] = field(default_factory=list)
    announced: list[tuple[str | None, str | None]] = field(default_factory=list)
    used_calls: set[str] = field(default_factory=set)
    parts: list[str] = field(default_factory=list, repr=False)
    size: int = 0
    timer: asyncio.TimerHandle | None = None

    @property
    def enforcing(self) -> bool:
        return self.enforce_task is not None and not self.enforce_task.done()

    def request_breach_stop(self) -> bool:
        """Close text intake and record the stop before waking the owner loop."""
        with self.intake_lock:
            if self.closed:
                return False
            self.breach_stop_requested = True
            if self.early is None:
                self.early = _End("stopped")
            return True

    def latch(self, end: _End) -> None:
        """Record the first terminal input; later ones are no-ops."""
        if not self.end.done():
            with self.intake_lock:
                self.closed = True
                outcome = self._keep_early(end)
            self.end.set_result(outcome)
            _cancel_all(self.held)

    def _keep_early(self, end: _End) -> _End:
        """Once Stop or the cap asked for an end, every end keeps its state: an acknowledgement
        settles by the rule, a death or a forced termination forces unknown (PD-1a-41, -58)."""
        if (early := self.early) is None:
            return end
        unacked = self.sent and not self.acked
        return _End(early.state, early.cause, forced_unknown=end.dead or unacked, dead=end.dead)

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
        send_id = self.send_id
        interaction = self.users.get(send_id) if send_id is not None else None
        turns = frozenset(
            t
            for t, i in tuple(self.starts)
            if t is not None and interaction is not None and i == interaction
        )
        calls = frozenset(
            c for c, t in tuple(self.announced) if isinstance(c, str) and c and t in turns
        )
        return Identity(self.generation, send_id, interaction, turns, calls)


@dataclass
class _Connected:
    session: IqSession
    watch: set[_Live]
    client: Any
    account_id: int
    unsubscribe: Callable[[], None] | None = None
    resume_slot: list[_Live | None] | None = None
    tool_settings: TurnTools = field(default_factory=TurnTools)


def _step_priced(db: sqlite3.Connection, live: _Live, step: int) -> bool:
    # The authorisation records the usage count before dispatch. An empty interval or
    # missing receipt leaves attribution uncertain, even if later requests report usage.
    row = db.execute(
        """SELECT m.usage_events > a.usage_before AND m.unkeyed_usage = 0
                  AND m.usage_events = (SELECT count(usd) FROM charges WHERE hold_id = a.hold_id)
                  AND NOT EXISTS (SELECT 1 FROM step_holds
                                  WHERE message_id = m.id AND state = 'unknown')
           FROM messages AS m JOIN authorisations AS a ON a.hold_id = m.hold_id
           WHERE m.id = ? AND a.n = ?""",
        (live.message_id, step),
    ).fetchone()
    return row is not None and bool(row[0])


def _clear_ambiguous_step_usage(db: sqlite3.Connection, message_id: int) -> None:
    # Usage only carries a provider request ID. After a gap, the latest receipt may
    # belong to an earlier step. Keep its exact charge on the parent ledger only.
    db.execute(
        """UPDATE step_holds AS latest SET observed_usd = NULL
           WHERE latest.message_id = ? AND latest.observed_usd IS NOT NULL
             AND latest.step_index = (
                 SELECT max(step_index) FROM step_holds WHERE message_id = latest.message_id
             ) AND EXISTS (
                 SELECT 1 FROM step_holds AS prior WHERE prior.message_id = latest.message_id
                   AND prior.step_index < latest.step_index AND (
                       prior.state = 'unknown' OR EXISTS (
                           SELECT 1 FROM step_admin_settlements WHERE step_hold_id = prior.id
                       )
                   )
             )""",
        (message_id,),
    )


def _cover_observed_step_usage(db: sqlite3.Connection, message_id: int) -> None:
    # A last step can end unknown without rolling into a follow-up. Keep its Admin
    # settlement range valid as soon as its usage is recorded.
    row = db.execute(
        "SELECT id, reserved_usd, observed_usd FROM step_holds WHERE message_id = ? "
        "AND state IN ('reserved', 'dispatched', 'unknown') ORDER BY step_index DESC LIMIT 1",
        (message_id,),
    ).fetchone()
    if row is None:
        return
    step_id, reserved, observed = row
    if observed is not None and Decimal(observed) > Decimal(reserved):
        db.execute("UPDATE step_holds SET reserved_usd = ? WHERE id = ?", (observed, step_id))


def _has_iq_chains(db: sqlite3.Connection) -> bool:
    q = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'iq_chains'"
    return db.execute(q).fetchone() is not None


def _append_tool_activity(
    db: sqlite3.Connection,
    tool: tuple[str, int, str, str],
    outcome: str | None,
    at: str,
) -> None:
    phase = "start" if outcome is None else "end"
    db.execute(
        """INSERT INTO tool_events (session_id, message_id, seq_key, tool_name, phase, outcome, at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (*tool, phase, outcome, at),
    )
    chat._append_event(db, tool[0], (tool[1], "notice", "tool_activity"), at)


def _reconcile_open_tool_events(
    db: sqlite3.Connection, message_ids: Sequence[int], now: datetime
) -> set[str]:
    if not message_ids or not workbench_schema.has_workbench_tables(db):
        return set()
    touched: set[str] = set()
    at = utc_text(now)
    for message_id in message_ids:
        rows = db.execute(
            """SELECT s.session_id, s.message_id, s.seq_key, s.tool_name
               FROM tool_events AS s
               WHERE s.message_id = ? AND s.phase = 'start' AND NOT EXISTS (
                   SELECT 1 FROM tool_events AS e
                   WHERE e.session_id = s.session_id AND e.seq_key = s.seq_key AND e.phase = 'end'
               )
               ORDER BY s.id""",
            (message_id,),
        ).fetchall()
        for sid, mid, key, name in rows:
            _append_tool_activity(db, (sid, mid, key, name), "interrupted", at)
            touched.add(sid)
    return touched


def _recover_tool_activity(db: sqlite3.Connection, now: datetime) -> set[str]:
    if not workbench_schema.has_workbench_tables(db):
        return set()
    # chat.recover has already made the previously running messages terminal.
    rows = db.execute(
        """SELECT DISTINCT s.message_id FROM tool_events AS s
           JOIN messages AS m ON m.id = s.message_id
           WHERE s.phase = 'start'
             AND m.state IN ('complete', 'stopped', 'capped', 'failed', 'interrupted', 'refused')
             AND NOT EXISTS (
                 SELECT 1 FROM tool_events AS e
                 WHERE e.session_id = s.session_id AND e.seq_key = s.seq_key AND e.phase = 'end'
             )
           ORDER BY s.message_id"""
    )
    return _reconcile_open_tool_events(db, [int(row[0]) for row in rows], now)


@dataclass(eq=False)
class Runner:
    store: ChatStore
    runtime: Runtime
    spend: Spend
    waiters: Waiters
    system: str = field(kw_only=True)
    clock: Callable[[], datetime] = field(kw_only=True)
    tools: Sequence[Tool] = field(kw_only=True, default=())
    files: Path | None = field(kw_only=True, default=None)
    locks: session_locks.SessionLocks = field(
        kw_only=True, default_factory=session_locks.SessionLocks
    )
    on_complete: Callable[[str], Awaitable[object]] | None = field(kw_only=True, default=None)
    on_auto_advance: Callable[[str, int], Awaitable[int | None]] | None = field(
        kw_only=True, default=None
    )
    hook_policy_for: Callable[[sqlite3.Connection, str], outbound.Policy] | None = field(
        kw_only=True, default=None
    )
    filter_pins: Callable[[int, tuple[Pin, ...]], tuple[Pin, ...]] | None = None
    valid_binding: Callable[[sqlite3.Connection, int], bool | None] | None = None
    check_pins: Callable[[int, tuple[Pin, ...]], tuple[Pin, ...]] | None = None
    admit_model: Callable[[str], None] = holds.require_admitted_model
    protect_history: bool = True
    turn_timeout_seconds: float = field(kw_only=True, default=MAX_TURN_SECONDS)
    _connected: dict[str, _Connected] = field(init=False, default_factory=dict)
    _watched: WeakKeyDictionary[Any, set[_Live]] = field(
        init=False, default_factory=WeakKeyDictionary
    )
    _latest: dict[str, _Live] = field(init=False, default_factory=dict)
    _identities: OrderedDict[str, Identity] = field(init=False, default_factory=OrderedDict)
    _tasks: set[Any] = field(init=False, default_factory=set)
    _running: set[int] = field(init=False, default_factory=set)
    _terminated: WeakKeyDictionary[Any, asyncio.Event] = field(
        init=False, default_factory=WeakKeyDictionary
    )
    _terminating: WeakKeyDictionary[Any, set[asyncio.Task[Any]]] = field(
        init=False, default_factory=WeakKeyDictionary
    )
    _idle_abort: dict[str, asyncio.Task[bool]] = field(init=False, default_factory=dict)
    _idle_abort_acct: dict[str, int] = field(init=False, default_factory=dict)
    _idle_abort_client: dict[str, Any] = field(init=False, default_factory=dict)
    _idle_held: dict[str, set[asyncio.Future[None]]] = field(init=False, default_factory=dict)
    _lock: threading.Lock = field(init=False, default_factory=threading.Lock)

    @property
    def base_bytes(self) -> int:
        """UTF-8 byte count of the system text and sorted JSON tool definitions (Q-13)."""
        defs = [
            {"name": tool.name, "description": tool.description, "parameters": tool.parameters}
            for tool in self.tools
        ]
        tools_json = json.dumps(defs, sort_keys=True, separators=(",", ":"))
        return len(self.system.encode("utf-8")) + len(tools_json.encode("utf-8"))

    def recover(self) -> None:
        """End unfinished messages at start-up, settle their holds, then sweep orphaned files."""
        with self.store.write() as db:
            now = self.clock()
            for mid, state, sid in db.execute(
                "SELECT id, state, session_id FROM messages WHERE state IN (?, ?, ?)", chat.RUNNING
            ).fetchall():
                current_turn_validity = self._valid_turn(db, mid)
                inherited_history = turn_prepare.dispatch_inherited(db, mid)
                if current_turn_validity is not True or (
                    inherited_history is not False and self._eligible_history(db, sid) is not True
                ):
                    end = _End("refused", REFUSED_CAUSE, forced_unknown=state != "saved")
                    self._finish_turn(db, mid, end, "", now)
                    if _has_iq_chains(db):
                        chains.on_step_finished(db, mid, "refused", now=now)
            recovered = chat.recover(db, now=now)
            for message in recovered.not_sent:
                self.spend.finish(
                    db, message.id, "failed", cause=NOT_SENT, forced_unknown=False, now=now
                )
            for message in recovered.interrupted:
                self.spend.finish(db, message.id, "interrupted", forced_unknown=True, now=now)
            if _has_iq_chains(db):
                mids = (*(m.id for m in recovered.not_sent), *(m.id for m in recovered.interrupted))
                chains.recover_interrupted(db, mids, now=now)
                chains.reconcile_auto_completions(db, now=now)
            touched = _recover_tool_activity(db, now)
            touched.update(queue.recover_all(db, now=now))
        recovered_ids = (msg.session_id for msg in (*recovered.not_sent, *recovered.interrupted))
        for session_id in dict.fromkeys((*recovered_ids, *sorted(touched))):
            self.waiters.bump(session_id)
        files_folder = self.files if self.files is not None else self.store._path.parent
        files.sweep_unreferenced(self.store, files_folder)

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
            with self._lock:
                self._running.discard(message_id)
            raise
        self._track(task, self._done)

    def _latest_of(self, session_id: str) -> _Live | None:
        with self._lock:
            return self._latest.get(session_id)

    def identity_of(self, session_id: str) -> Identity | None:
        with self._lock:
            if (live := self._latest.get(session_id)) is not None:
                return live.identity()
            return self._identities.get(session_id)

    def _track(self, task: Any, callback: Callable[[Any], None] | None = None) -> None:
        with self._lock:
            self._tasks.add(task)
        task.add_done_callback(callback or self._discard)

    def _discard(self, task: Any) -> None:
        with self._lock:
            self._tasks.discard(task)

    def _done(self, task: Any) -> None:
        self._discard(task)
        if not task.cancelled() and (error := task.exception()) is not None:
            error_frames(_LOG, "IQ runner stopped", error)

    def _record_identity(self, live: _Live) -> None:
        identity = live.identity()
        with self._lock:
            self._identities[live.session_id] = identity
            self._identities.move_to_end(live.session_id)
            while len(self._identities) > _MAX_IDENTITIES:
                self._identities.popitem(last=False)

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

    def readable_pins(
        self, db: sqlite3.Connection, sess: chat.Session, *, actor: int | None = None
    ) -> tuple[Pin, ...]:
        pins = chat.pins(db, sess.id)
        viewer = sess.owner_id if actor is None else actor
        return pins if self.filter_pins is None else self.filter_pins(viewer, pins)

    def unproven_history(
        self, db: sqlite3.Connection, sess: chat.Session, *, strict: bool = False
    ) -> bool:
        check = self.check_pins if strict else self.filter_pins
        pending, checked = {sess.id}, set()
        while pending:
            sid = pending.pop()
            checked.add(sid)
            pins = chat.ancestor_pins(db, sid)
            if check is not None and check(sess.owner_id, pins) != pins:
                return True
            for refs in turn_prepare.loaded_memory(db, sid):
                origins = memory.revision_origins(db, sess.owner_id, json.loads(refs))
                if origins is None:
                    return True
                pending.update(origins - checked)
        return False

    def memory_allowed(self, db: sqlite3.Connection, sid: str) -> bool:
        return not self.unproven_history(db, chat.session(db, sid))

    def _eligible_history(self, db: sqlite3.Connection, sid: str) -> bool | None:
        try:
            return not self.unproven_history(db, chat.session(db, sid), strict=True)
        except AuthorityUnavailableError:
            return None

    def _valid_turn(self, db: sqlite3.Connection, mid: int) -> bool | None:
        return True if self.valid_binding is None else self.valid_binding(db, mid)

    def _live_basis(self, db: sqlite3.Connection, live: _Live) -> bool | None:
        valid = self._valid_turn(db, live.message_id)
        if valid is True and live.protected and live.inherited_basis:
            return self._eligible_history(db, live.session_id)
        return valid

    def _basis_failure(self, live: _Live) -> _End | None:
        if not live.protected and self.valid_binding is None:
            return None
        with self.store.read() as db:
            return _invalid_basis(self._live_basis(db, live))

    def _is_protected(
        self, db: sqlite3.Connection, message_id: int, *, isolated: bool, inherited: bool
    ) -> bool:
        if any(turn_binding(db, message_id)):
            return True
        pins = chat.turn_pins(db, message_id)
        if any(pin.sourceKind == "selection" for pin in pins):
            return True
        if not self.protect_history:
            return False
        if isolated or inherited:
            return True
        return any(pin.sourceKind in ("issuer", "watchlist") for pin in pins)

    def _acquire(self, message_id: int) -> _Live | _End | None:
        with self.store.write() as db:
            generation = chat.acquire_generation(db, message_id)
            if generation is not None:
                row = db.execute(
                    """SELECT h.*, m.session_id AS session_id, s.owner_id AS owner_id,
                              s.model AS session_model, s.sdk_session_id AS sdk_session_id,
                              (SELECT p.body FROM messages AS p WHERE p.session_id = m.session_id
                               AND p.seq = m.seq - 1) AS prompt,
                              (SELECT o.body FROM messages AS o WHERE o.session_id = m.session_id
                               AND o.role = 'host' AND o.kind = 'opening' ORDER BY o.seq LIMIT 1)
                              AS opening,
                              h.cap * h.allowance AS usage_limit
                       FROM messages AS m JOIN holds AS h ON h.id = m.hold_id
                       JOIN sessions AS s ON s.id = m.session_id WHERE m.id = ?""",
                    (message_id,),
                ).fetchone()
                if row is None:
                    raise chat.Missing("The message has no hold.")
                try:
                    self.admit_model(row["session_model"])
                    self.admit_model(row["model"])
                except holds.ModelUnavailable:
                    return _End("failed", "ModelUnavailable")
                if failure := _invalid_basis(self._valid_turn(db, message_id)):
                    return failure
                try:
                    tool_settings = turn_tools(db, message_id)
                except (TypeError, ValueError) as error:
                    _LOG.warning("IQ invalid turn tool settings (%s).", type(error).__name__)
                    return _End("failed", "InvalidTurnTools")
                sess = chat.session(db, row["session_id"])
                cohort_step = typed_results.is_cohort_step_message(db, message_id)
                isolated = cohort_step or self.unproven_history(db, sess)
                prompt = turn_prepare.dispatch_prompt(
                    db, message_id, str(row["prompt"]), isolated=isolated
                )
                sid = None if isolated else row["sdk_session_id"]
                opening = None if isolated else row["opening"]
                inherited = not isolated and bool(
                    chat.ancestor_pins(db, sess.id) or turn_prepare.loaded_memory(db, sess.id)
                )
                protected = self._is_protected(
                    db, message_id, isolated=isolated, inherited=inherited
                )
                live = _Live(
                    message_id=message_id,
                    session_id=str(row["session_id"]),
                    generation=generation,
                    account_id=int(row["owner_id"]),
                    model=str(row["session_model"]),
                    cap=int(row["cap"]),
                    prompt=prompt,
                    limit=int(row["usage_limit"]),
                    hold=_hold(row),
                    protected=protected,
                    inherited_basis=inherited,
                    cohort_step=cohort_step,
                    tool_settings=tool_settings,
                    sdk_session_id=str(sid) if sid is not None else None,
                    opening=str(opening) if opening is not None else None,
                )
                with self._lock:
                    self._latest[live.session_id] = live
                    self._identities.pop(live.session_id, None)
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
                await self._attempt_with_timeout(live)
            finally:
                with live.intake_lock:
                    live.closed = True
                try:
                    self._guarded(live, self._flush, live)  # unstored text sets `lost` (R22-17)
                finally:
                    await self._drop_session(live)
        finally:
            try:
                await self._enforced(live)
            finally:
                _clear_slot(live.resume_slot)
                try:
                    try:
                        self._record_identity(live)
                    finally:
                        committed = self._last_act(
                            live.message_id, live.session_id, live.outcome(), live.send_id
                        )
                finally:
                    _cancel_all(live.held)
                    _cancel_all(self._idle_held.pop(live.session_id, None))
                    with self._lock:
                        if self._latest.get(live.session_id) is live:
                            del self._latest[live.session_id]
                        self._running.discard(live.message_id)
                    live.prompt = ""
                    # Retired clients and completed tasks are collectable.
                    live.waits.clear()
                    live.session = live.fresh = live.watch = live.client = None
                    live.resume_slot = None
                    live.abort_task = live.termination = live.enforce_task = None
                    live.finished.set()
                if committed == "complete":
                    await self._after_complete(live)

    async def _after_complete(self, live: _Live) -> None:
        if self.on_auto_advance is not None:
            advanced = await self.on_auto_advance(live.session_id, live.message_id)
            if advanced is not None:
                return
        if self.on_complete is not None:
            with self.store.read() as db:
                valid = self._valid_turn(db, live.message_id)
            if valid is not True:
                await asyncio.to_thread(self._pause_queue_after_refusal, live.session_id)
                return
            await self.on_complete(live.session_id)

    def _pause_queue_after_refusal(self, sid: str) -> None:
        with self.locks.hold(sid), self.store.write() as db:
            if queue.head(db, sid) is None or queue.paused(db, sid):
                return
            queue.set_paused(db, sid, "refused", now=self.clock())
        self.waiters.bump(sid)

    @staticmethod
    async def _enforced(live: _Live) -> None:
        """Let any abort or termination in progress finish before the last act (PD-1a-42)."""
        live.latch(live.death())  # nothing latched: the end is death (R22-17)
        while pending := {
            task
            for task in (live.abort_task, live.termination, *live.waits)
            if task is not None and not task.done()
        }:
            await asyncio.wait(pending)  # a termination started meanwhile is awaited too

    async def _attempt_with_timeout(self, live: _Live) -> None:
        try:
            await asyncio.wait_for(
                self._attempt(live), timeout=min(MAX_TURN_SECONDS, self.turn_timeout_seconds)
            )
        except TimeoutError:
            self._early(live, _End("stopped", "turn_timeout"))
            # Abort and drain usage before teardown and settlement, as with an analyst Stop.
            await asyncio.shield(live.end)

    async def _attempt(self, live: _Live) -> None:
        while True:
            if not await self._wait_idle_abort(live):
                return
            opened = await self._open(live)
            if opened is None:
                return
            if isinstance(opened, _Retry):
                continue
            connected, created = opened
            if not await self._settle_idle_aborts(live, connected):
                return
            break
        live.fresh = connected if created else None
        if live.breach_stop_requested or not self._publish(live, connected):
            _clear_slot(connected.resume_slot)
            live.latch(_End("stopped"))
            return
        if not live.protected and not self._begin(live):
            live.latch(_End("stopped"))
            return
        if self._swap(live, connected):
            await self._send_and_handle(live, connected.session)
        await asyncio.shield(live.end)  # a cancel must not cancel the shared end (R22-25)

    async def _send_and_handle(self, live: _Live, session: IqSession) -> None:
        try:
            await self._beside_terminated(live, self._send(live, session))
        except RuntimeDied:
            live.latch(live.death())
        except holds.ModelUnavailable:
            _LOG.warning("IQ send failed (ModelUnavailable).")
            self._latch_failed_or_stop(live, _End("failed", "ModelUnavailable"))
        except SdkFailure as failure:
            _LOG.warning("IQ send failed (%s).", failure.type_name)
            self._latch_failed_or_stop(live, _End("failed", _safe_cause(failure.type_name)))
        except asyncio.CancelledError:
            me = asyncio.current_task()
            if me is not None and me.cancelling() > 0:
                raise
            _LOG.warning("IQ send failed (CancelledError).")
            self._latch_failed_or_stop(live, live.death())

    def _latch_failed_or_stop(self, live: _Live, fallback: _End) -> None:
        if live.early is not None:
            if not live.end.done():
                self._early(live, live.early)
            return
        if self._message_status(live)[1]:
            self._early(live, _End("stopped"))
        else:
            live.latch(fallback)

    async def _send(self, live: _Live, session: IqSession) -> None:
        self.admit_model(live.model)
        if live.protected and not self._begin(live):
            live.latch(_End("stopped"))
            return
        live.send_id = _opt_str(await session.send(live.prompt))

    async def _settle_idle_aborts(self, live: _Live, connected: _Connected) -> bool:
        while True:
            with self._lock:
                needs_abort = live.needs_idle_abort
                held = bool(self._idle_held.get(live.session_id))
                active_abort = live.session_id in self._idle_abort
                if not (needs_abort or held or active_abort):
                    live.session = connected.session
                    return True
                if needs_abort:
                    live.needs_idle_abort = False
            if needs_abort or held:
                self._start_idle_abort(live.session_id, connected.session)
            if not await self._wait_idle_abort(live):
                return False

    async def _client_for(self, live: _Live) -> Any:
        if (failure := self._basis_failure(live)) is not None:
            live.latch(failure)
            return None
        if live.end.done():
            return None
        me = asyncio.current_task()
        if me is None:
            raise RuntimeError("An IQ client requires an asyncio task.")
        active = True
        cancelled_for_end = False
        caught = False

        def on_end(ended: asyncio.Future[_End]) -> None:
            nonlocal cancelled_for_end
            if active and not ended.cancelled():
                cancelled_for_end = True
                me.cancel()

        live.end.add_done_callback(on_end)
        try:
            with _sdk():
                return await self.runtime.client_for(live.account_id, live.model)
        except asyncio.CancelledError:
            caught = True
            if cancelled_for_end and live.end.done() and me.uncancel() == 0:
                return None
            raise
        finally:
            active = False
            live.end.remove_done_callback(on_end)
            if cancelled_for_end and not caught:
                await _drain_self_cancel(me)

    async def _open(self, live: _Live) -> tuple[_Connected, bool] | _Retry | None:
        """Create or resume the SDK session, or reuse the one made on this same client."""
        try:
            self.admit_model(live.model)
            client = await self._client_for(live)
            if client is None or live.end.done():
                return None  # latched while it waited: no session (adversary L3)
            if live.session_id in self._idle_abort:
                return _RETRY
            self._watch(client, live)
            connected = await self._cached_session(live, client)
            created = connected is None
            if connected is None:
                if not live.end.done() and (failure := self._basis_failure(live)):
                    live.latch(failure)
                if live.end.done():
                    return None
                connected = await self._open_session(live, client)
        except holds.ModelUnavailable:
            _LOG.warning("IQ set-up failed (ModelUnavailable).")
            live.latch(_End("failed", "ModelUnavailable"))
        except runtime.SessionNotFound:
            _LOG.warning("IQ set-up failed (SessionNotFound).")
            live.latch(_End("failed", CONTINUE))
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ set-up failed (%s).", _category(error))
            live.latch(_End("failed", NOT_SENT, dead=isinstance(error, RuntimeDied)))
        else:
            return None if live.end.done() else (connected, created)
        return None

    async def _cached_session(self, live: _Live, client: Any) -> _Connected | None:
        self.admit_model(live.model)
        connected = self._connected.get(live.session_id)
        if connected is None:
            return None
        if connected.client is not client:
            del self._connected[live.session_id]  # its client was retired
            return None
        if live.sdk_session_id is None or connected.tool_settings != live.tool_settings:
            del self._connected[live.session_id]
            _unsubscribe_idle(connected.unsubscribe)
            await self._disconnect(live, connected)
            return None
        return connected

    def _system_for(self, live: _Live) -> str:
        if live.opening is None:
            return self.system
        return self.system + framed_opening(live.opening, secrets.token_hex(8))

    async def _open_session(self, live: _Live, client: Any) -> _Connected:
        holder: list[IqSession | None] = [None]
        tools = self._tool_defs(live, holder)
        hooks = self._hooks(live.session_id, holder, live.message_id)
        slot: list[_Live | None] | None = None
        if live.sdk_session_id is not None:
            raw, slot = await self._resume_session(live, client, tools, hooks)
        else:
            # events arrive on the per-send subscription, not the creation callback
            options = session_options(
                live.model, tools, self._system_for(live), hooks, lambda _event: None
            )
            raw = await self._beside_terminated(live, client.create_session(**options))
        with self._lock:
            holder[0] = raw
        connected = _Connected(
            raw,
            live.watch or set(),
            client,
            live.account_id,
            resume_slot=slot,
            tool_settings=live.tool_settings,
        )
        live.fresh = connected
        return connected

    async def _resume_session(
        self,
        live: _Live,
        client: Any,
        tools: tuple[ToolDef, ...],
        hooks: dict[str, Any],
    ) -> tuple[IqSession, list[_Live | None]]:
        self.admit_model(live.model)
        sdk_session_id = live.sdk_session_id
        if sdk_session_id is None or not sdk_session_id.strip():
            raise SdkFailure("InvalidSessionId")
        slot: list[_Live | None] = [live]
        live.resume_slot = slot

        def on_resume(event: Any) -> None:
            target = slot[0]
            if target is None or target.closed:
                return
            self._guarded(target, self._on_resume_event, target, event)

        options = resume_options(live.model, tools, self._system_for(live), hooks, on_resume)
        try:
            call = asyncio.wait_for(
                client.resume_session(sdk_session_id, **options), timeout=_RESUME_S
            )
            raw = await self._beside_terminated(live, call)
        except SdkFailure as failure:
            _clear_slot(slot)
            if isinstance(failure.__cause__, runtime.SessionNotFound):
                raise failure.__cause__ from failure
            raise
        except BaseException:
            _clear_slot(slot)
            raise
        if raw.session_id != sdk_session_id:
            _clear_slot(slot)
            try:
                await self._beside_terminated(live, raw.disconnect())
            except (RuntimeDied, SdkFailure) as error:
                _LOG.warning("IQ disconnect failed (%s).", _category(error))
            raise SdkFailure("SessionMismatch")
        return raw, slot

    def _on_resume_event(self, live: _Live, event: Any) -> None:
        if event.type.value == "assistant.usage":
            self._record_usage(live, event, check_cap=False)

    def _swap(self, live: _Live, connected: _Connected) -> bool:
        """Replace the session's one live subscription, after the first authorisation."""
        _clear_slot(connected.resume_slot)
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
        live.client = client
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
                _cancel_all(self._idle_held.pop(session_id, None))

    def _tool_defs(self, live: _Live, holder: list[IqSession | None]) -> tuple[ToolDef, ...]:
        if live.cohort_step:
            return ()
        return tuple(
            ToolDef(
                name=tool.name,
                description=tool.description,
                handler=self._tool_handler(tool, live.session_id, holder),
                parameters=tool.parameters,
            )
            for tool in sorted(self.tools, key=_requires_cos, reverse=True)
            if _tool_allowed(tool, live.tool_settings)
        )

    def _idle_abort_if_stale(self, session_id: str, session: IqSession) -> None:
        with self._lock:
            live = self._latest.get(session_id)
            if live is not None and not live.closed and live.session is session:
                return
        self._start_idle_abort(session_id, session)

    def _schedule_idle_abort(
        self, loop: asyncio.AbstractEventLoop, session_id: str, session: IqSession
    ) -> None:
        try:
            loop.call_soon_threadsafe(self._idle_abort_if_stale, session_id, session)
        except RuntimeError:
            if not loop.is_closed():
                raise
            _LOG.warning("IQ pre-tool stale idle abort reached a closed event loop.")

    def _active_pre_tool_live(
        self,
        session_id: str,
        holder: list[IqSession | None],
        context: Any,
        loop: asyncio.AbstractEventLoop,
    ) -> _Live | None:
        if not isinstance(context, Mapping):
            return None
        with self._lock:
            bound = holder[0]
            if bound is not None and context.get("session_id") != bound.session_id:
                return None
            live = self._latest.get(session_id)
            if bound is not None and live is not None and not live.closed and live.session is bound:
                return live
            if (
                live is not None
                and not live.closed
                and live.session is None
                and not live.end.done()
            ):
                live.needs_idle_abort = True
            schedule_bound = bound
        if schedule_bound is not None:
            self._schedule_idle_abort(loop, session_id, schedule_bound)
        return None

    def _request_breach_stop(
        self, session_id: str, holder: list[IqSession | None], opening_message_id: int
    ) -> _Live | None:
        with self._lock:
            live = self._latest.get(session_id)
            if live is None:
                return None
            if live.session is None:
                # Create and resume can call the hook before the session handle is assigned.
                if live.message_id != opening_message_id:
                    return None
            elif live.session is not holder[0]:
                return None
            return live if live.request_breach_stop() else None

    def _hooks(
        self, session_id: str, holder: list[IqSession | None], opening_message_id: int
    ) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        loop_thread = threading.current_thread()

        def pre_tool(data: Any, context: Any) -> dict[str, str] | None:
            try:
                live = self._active_pre_tool_live(session_id, holder, context, loop)
                if live is None or live.early is not None:
                    return {"permissionDecision": "deny"}
                state, stop_requested, host_requests = self._message_status(live)
                if stop_requested or state not in ("sending", "streaming"):
                    self._early(live, _End("stopped"))
                    return {"permissionDecision": "deny"}
                if host_requests >= live.cap:
                    self._early(live, _End("capped"))
                    return {"permissionDecision": "deny"}
                return self._pre_tool_decision(live, data)
            except Exception as error:  # noqa: BLE001 -- PD-1a-57: pre-tool fails closed
                _LOG.warning("IQ pre-tool hook failed (%s).", type(error).__name__)
                return {"permissionDecision": "deny"}

        def _breach(target: _Live | None) -> None:
            if target is not None:
                self._early(target, _End("stopped"))

        def on_breach() -> None:
            target = self._request_breach_stop(session_id, holder, opening_message_id)
            if threading.current_thread() is loop_thread:
                _breach(target)
                return
            try:
                loop.call_soon_threadsafe(_breach, target)
            except RuntimeError:
                if not loop.is_closed():
                    raise
                _LOG.warning("IQ pre-MCP breach notification reached a closed event loop.")

        return {
            "on_pre_tool_use": pre_tool,
            "on_pre_mcp_tool_call": sdk_config.pre_mcp_breach(on_breach),
        }

    def _pre_tool_decision(self, live: _Live, data: Any) -> dict[str, str] | None:
        if (failure := self._basis_failure(live)) is not None:
            self._early(live, failure)
            return {"permissionDecision": "deny"}
        registered = frozenset(
            tool.name for tool in self.tools if _tool_allowed(tool, live.tool_settings)
        )
        policy_for = self.hook_policy_for
        name = data.get("toolName") if isinstance(data, Mapping) else None
        if not live.tool_settings.web_enabled and isinstance(name, str) and name in _WEB_TOOLS:
            # Recognize the denied name for policy evaluation, even though it is hidden from
            # the SDK tool list. This resolver can only deny this particular invocation.
            registered |= {name}
            policy_for = _web_disabled
        deps = sdk_config.HookDeps(self.store._path, registered, policy_for, self.clock)
        return sdk_config.pre_tool_guard(deps, live.session_id, live.message_id, data)

    def _tool_handler(
        self, tool: Tool, session_id: str, holder: list[IqSession | None]
    ) -> Callable[[Any], Coroutine[Any, Any, str]]:
        async def handle(invocation: Any) -> str:
            bound = holder[0]
            live = self._latest_of(session_id)
            if live is None or live.closed or bound is None or live.session is not bound:
                if bound is not None:
                    self._start_idle_abort(session_id, bound)
                if session_id in self._idle_abort or (live is not None and not live.end.done()):
                    return await self._await_held(self._idle_held.setdefault(session_id, set()))
                raise asyncio.CancelledError
            try:
                reply, early = await self._run_tool(live, tool, invocation)
            except Exception as error:  # noqa: BLE001 -- PD-1a-42: fail closed on SDK call
                _LOG.warning("IQ tool handler failed (%s).", type(error).__name__)
                live.lost = True
                live.latch(live.death())
                return await self._hold_live(live)
            if reply is not None:
                return reply
            if early is not None:
                self._early(live, early)
            return await self._hold_live(live)

        return handle

    def _message_status(self, live: _Live) -> tuple[str, bool, int]:
        with self.store.read() as db:
            row = db.execute(
                "SELECT state, stop_requested, host_requests FROM messages WHERE id = ?",
                (live.message_id,),
            ).fetchone()
        if row is None:
            return ("", True, live.cap)
        return (str(row["state"]), bool(row["stop_requested"]), int(row["host_requests"]))

    def _tool_gate(self, live: _Live, tool: Tool, invocation: Any) -> tuple[int, str, _End | None]:
        sid = getattr(invocation, "session_id", None)
        call_id = getattr(invocation, "tool_call_id", None)
        agent_id = getattr(invocation, "agent_id", None)
        tool_name = getattr(invocation, "tool_name", None)
        if (
            live.session is None
            or agent_id is not None
            or not isinstance(sid, str)
            or sid != live.session.session_id
            or not isinstance(call_id, str)
            or not call_id
            or tool_name != tool.name
            or call_id not in live.identity().calls
            or call_id in live.used_calls
        ):
            return 0, "", _End("stopped", UNPROVEN)
        if live.early is not None:
            return 0, "", live.early
        state, stop_requested, host_requests = self._message_status(live)
        if stop_requested or state not in ("sending", "streaming"):
            return 0, "", _End("stopped")
        if host_requests >= live.cap:
            return 0, "", _End("capped")
        return host_requests, call_id, None

    def _tool_dispatch_refusal(self, live: _Live, tool: Tool) -> _End | None:
        if not _tool_allowed(tool, live.tool_settings) or tool not in self.tools:
            return _End("stopped", f"{_CAPABILITY_UNAVAILABLE}{tool.name}")
        if live.tool_calls >= min(live.cap, MAX_TURN_TOOL_CALLS):
            return _End("capped", "tool_call_limit")
        if tool.inbound:
            return None
        try:
            with self.store.read() as db:
                policy_for = self.hook_policy_for or outbound_policy.policy_for
                reason = policy_for(db, live.session_id).deny_reason
        except Exception as error:  # noqa: BLE001 -- a host policy failure must deny dispatch
            _LOG.warning("IQ outbound tool policy read failed (%s).", type(error).__name__)
            reason = "policy_unreadable"
        if reason == "policy_unreadable":
            return _End("stopped", "outbound_policy_unreadable")
        if reason is not None:
            return _End("stopped", "outbound_tool_locked")
        return None

    @staticmethod
    def _tool_execution_end(
        live: _Live, name: str, args: object, labelled: Labelled
    ) -> _End | None:
        if live.tool_calls >= min(live.cap, MAX_TURN_TOOL_CALLS):
            return _End("capped", "tool_call_limit")
        failure = _no_progress_result(labelled)
        result = (name, args, labelled.text.strip())
        previous = live.last_tool_result
        live.last_tool_result = result
        if failure == "" or result == previous or (previous is not None and failure == previous[2]):
            live.consecutive_no_progress += 1
        else:
            live.consecutive_no_progress = int(failure is not None)
        if live.consecutive_no_progress >= MAX_CONSECUTIVE_NO_PROGRESS:
            return _End("stopped", "no_progress_limit")
        return None

    async def _run_tool(
        self, live: _Live, tool: Tool, invocation: Any
    ) -> tuple[str | None, _End | None]:
        async with live.lock:
            if live.closed:
                return None, None
            failure = self._basis_failure(live)
            host_requests, call_id, early = (
                self._tool_gate(live, tool, invocation) if failure is None else (0, "", failure)
            )
            if early is not None:
                return None, early
            if (refusal := self._tool_dispatch_refusal(live, tool)) is not None:
                return None, refusal
            live.used_calls.add(call_id)
            activity = self._start_tool_activity(live, tool.name)
            if activity is False:
                return None, _End("stopped")
            outcome = "interrupted"
            released = False
            try:
                last_step = host_requests == live.cap - 1
                labelled = (
                    Labelled(LAST_STEP, "public")
                    if last_step
                    else await self._invoke_tool(live, tool, invocation)
                )
                if live.closed or live.early is not None:
                    return None, live.early
                stop = (
                    None
                    if last_step
                    else self._tool_execution_end(
                        live, tool.name, getattr(invocation, "arguments", None), labelled
                    )
                )
                reply, early = (None, stop) if stop else self._release_tool(live, labelled)
                released = reply is not None
                outcome = _tool_outcome(last_step, labelled.text, reply, early)
                return reply, early
            finally:
                if activity is not None:
                    self._finish_tool_activity(activity, outcome, released=released)

    def _start_tool_activity(
        self, live: _Live, name: str
    ) -> tuple[str, int, str, str] | Literal[False] | None:
        with self.store.write() as db:
            row = db.execute(
                "SELECT state, generation, stop_requested FROM messages WHERE id = ?",
                (live.message_id,),
            ).fetchone()
            if (
                row is None
                or row["state"] not in chat.RUNNING
                or row["generation"] != live.generation
                or row["stop_requested"]
            ):
                return False
            if not workbench_schema.has_workbench_tables(db):
                return None
            activity = (live.session_id, live.message_id, secrets.token_hex(12), name)
            _append_tool_activity(db, activity, None, utc_text(self.clock()))
        self.waiters.bump(live.session_id)
        return activity

    def _finish_tool_activity(
        self, activity: tuple[str, int, str, str], outcome: str, *, released: bool
    ) -> None:
        sid, mid, key, _ = activity
        with self.store.write() as db:
            if not workbench_schema.has_workbench_tables(db):
                return
            # The terminal transaction may have paired this start while the tool was awaiting.
            row = db.execute(
                """SELECT state, stop_requested FROM messages WHERE id = ? AND NOT EXISTS (
                       SELECT 1 FROM tool_events
                       WHERE session_id = ? AND seq_key = ? AND phase = 'end'
                   )""",
                (mid, sid, key),
            ).fetchone()
            if row is None:
                return
            stopped = row["stop_requested"] or row["state"] not in chat.RUNNING
            terminal = "interrupted" if not released and stopped else outcome
            _append_tool_activity(db, activity, terminal, utc_text(self.clock()))
        self.waiters.bump(sid)

    async def _invoke_tool(self, live: _Live, tool: Tool, invocation: Any) -> Labelled:
        with self.store.read() as db:
            current = chat.session(db, live.session_id)
            pinned = self.readable_pins(db, current)
        ctx = ToolContext(live.account_id, live.session_id, current.label, pinned)
        raw_args = getattr(invocation, "arguments", None)
        if raw_args is not None and not isinstance(raw_args, Mapping):
            _LOG.warning("IQ tool arguments invalid (%s).", type(raw_args).__name__)
            return Labelled(TOOL_FAILED, "public")
        args: Mapping[str, Any] = MappingProxyType(dict(raw_args) if raw_args is not None else {})
        live.tool_calls += 1
        try:
            result = await asyncio.to_thread(tool.run, args, ctx)
        except Exception as error:  # noqa: BLE001 -- PD-1a-42: tool errors become TOOL_FAILED
            _LOG.warning("IQ tool failed (%s).", type(error).__name__)
            return Labelled(TOOL_FAILED, "public")
        if not isinstance(result, Labelled):
            _LOG.warning("IQ tool returned invalid type (%s).", type(result).__name__)
            return Labelled(TOOL_FAILED, "public")
        return result

    def _release_tool(self, live: _Live, labelled: Labelled) -> tuple[str | None, _End | None]:
        self._guarded(live, self._flush, live)
        with ExitStack() as intake, self.store.write() as db:
            if (live.protected or self.valid_binding is not None) and (
                failure := _invalid_basis(self._live_basis(db, live))
            ):
                return None, failure
            row = db.execute(
                "SELECT stop_requested, host_requests FROM messages WHERE id = ?",
                (live.message_id,),
            ).fetchone()
            if row is None:
                # Latching death takes the intake lock itself.
                live.lost = True
                live.latch(live.death())
                return None, None
            intake.enter_context(live.intake_lock)
            if live.closed or live.early is not None:
                return None, live.early
            stopped = bool(row["stop_requested"])
            at_cap = int(row["host_requests"]) >= live.cap
            try:
                with chat._savepoint(db):
                    outcome = labels.release(
                        db, live.session_id, live.message_id, labelled, live.hold
                    )
                    step_holds = isinstance(outcome, labels.Released) and self._reserve_follow_up(
                        db, live, outcome.count
                    )
            except _StepBudgetRefused:
                return None, _End("capped")
        if isinstance(outcome, labels.Released):
            live.requests = outcome.count
            live.step_holds = step_holds
            return outcome.text, None
        if outcome.cause == "cap":
            cause = "capped" if not stopped and at_cap else "stopped"
            outcome_end = _End(cause)
        else:
            outcome_end = _End("stopped", outcome.cause)
        return None, outcome_end

    def _reserve_follow_up(self, db: sqlite3.Connection, live: _Live, step: int) -> bool:
        if not workbench_schema.has_table(db, "step_holds"):
            return False
        if not db.execute(
            "SELECT 1 FROM step_holds WHERE message_id = ? AND step_index = 1",
            (live.message_id,),
        ).fetchone():
            # A saved turn from before the additive family has no first-step receipt.
            # Its original whole-turn reservation still covers every authorized request.
            return False
        self._roll_step_hold(db, live, step)
        # The monthly total already sees the new reservation inside this savepoint.
        if self.spend._budget_refusal(db, live.account_id, live.hold.month, Decimal(0)) is not None:
            raise _StepBudgetRefused
        return True

    def _roll_step_hold(self, db: sqlite3.Connection, live: _Live, step: int) -> None:
        # Round a repeating share down so splitting a hold cannot create extra exposure.
        ctx = Context(prec=38, rounding=ROUND_DOWN)
        reserved = ctx.quantize(ctx.divide(live.hold.usd, live.cap), Decimal("0.000000000001"))
        preceding = db.execute(
            "SELECT id, observed_usd FROM step_holds "
            "WHERE message_id = ? AND step_index = ? AND state = 'dispatched'",
            (live.message_id, step - 1),
        ).fetchone()
        if preceding is None:
            raise sqlite3.IntegrityError("IQ preceding step is not dispatched")
        prior_id, observed = preceding
        at = utc_text(self.clock())
        prior = "settled" if _step_priced(db, live, step - 1) else "unknown"
        db.execute(
            "UPDATE step_holds SET state = ?, reserved_usd = ?, updated_at = ? WHERE id = ?",
            (prior, money_text(max(reserved, Decimal(observed or "0"))), at, prior_id),
        )
        db.execute(
            "INSERT INTO step_holds (message_id, step_index, reserved_usd, state, created_at, "
            "updated_at) VALUES (?, ?, ?, 'dispatched', ?, ?)",
            (live.message_id, step, money_text(reserved), at, at),
        )

    async def _await_held(self, waiters: set[asyncio.Future[None]]) -> str:
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        waiters.add(waiter)
        waiter.add_done_callback(waiters.discard)
        await waiter
        raise asyncio.CancelledError

    async def _hold_live(self, live: _Live) -> str:
        if live.end.done():
            raise asyncio.CancelledError
        return await self._await_held(live.held)

    def _clear_idle_abort(self, session_id: str, task: asyncio.Task[bool] | None) -> None:
        if task is not None and self._idle_abort.get(session_id) is task:
            with self._lock:
                if self._idle_abort.get(session_id) is task:
                    del self._idle_abort[session_id]
            self._idle_abort_acct.pop(session_id, None)
            self._idle_abort_client.pop(session_id, None)
            _cancel_all(self._idle_held.pop(session_id, None))

    def _start_idle_abort(self, session_id: str, bound: IqSession) -> None:
        connected = self._connected.get(session_id)
        if connected is None:
            live = self._latest_of(session_id)
            connected = live.fresh if live is not None and not live.end.done() else None
        if connected is None or connected.session is not bound:
            return
        existing = self._idle_abort.get(session_id)
        if existing is not None and not existing.done():
            return
        task = asyncio.get_running_loop().create_task(self._abort_idle(session_id, connected))
        with self._lock:
            self._idle_abort[session_id] = task
            live = self._latest.get(session_id)
            if live is not None and live.session is None:
                live.needs_idle_abort = False
        self._idle_abort_acct[session_id] = connected.account_id
        self._idle_abort_client[session_id] = connected.client
        self._track(task, self._done)

        def _clear(done: asyncio.Task[bool]) -> None:
            self._clear_idle_abort(session_id, done)

        task.add_done_callback(_clear)

    async def _abort_idle(self, session_id: str, connected: _Connected) -> bool:
        ack = asyncio.Event()

        def on_event(event: Any) -> None:
            if event.agent_id is None and event.type.value in ("abort", "session.idle"):
                ack.set()

        unsubscribe: Callable[[], None] | None = None
        ok = False
        try:
            try:
                with _sdk():
                    unsubscribe = connected.session.on(on_event)
                ok = await self._send_idle_abort(connected, ack)
            except (RuntimeDied, SdkFailure) as error:
                _LOG.warning("IQ idle abort failed (%s).", _category(error))
            finally:
                _unsubscribe_idle(unsubscribe)
            active = self._connected.get(session_id) is connected or (
                self._connected.get(session_id) is None
                and any(each.fresh is connected and not each.end.done() for each in connected.watch)
            )
            if not ok and active:
                await self._terminate_idle(session_id, connected)
            return ok
        finally:
            self._clear_idle_abort(session_id, asyncio.current_task())

    async def _terminate_idle(self, session_id: str, connected: _Connected) -> None:
        if self._connected.get(session_id) is connected:
            del self._connected[session_id]
        current = asyncio.current_task()
        for each in tuple(connected.watch):
            each.terminating = True
            _track_wait(each, self._idle_abort.get(each.session_id))
            _track_termination(each, current)
            each.latch(each.death())
        await self._terminate(connected.account_id, connected.client)

    async def _send_idle_abort(self, connected: _Connected, ack: asyncio.Event) -> bool:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _ABORT_S
        gone = (
            self._terminated.setdefault(connected.client, asyncio.Event())
            if connected.client is not None
            else asyncio.Event()
        )
        if gone.is_set():
            return False
        waiting: asyncio.Future[Any] = asyncio.ensure_future(gone.wait())
        abort_task: asyncio.Future[Any] | None = None
        waiter: asyncio.Future[Any] | None = None
        try:
            with _sdk():
                abort_task = asyncio.ensure_future(connected.session.abort())
            await asyncio.wait(
                {abort_task, waiting}, timeout=_ABORT_S, return_when=asyncio.FIRST_COMPLETED
            )
            if not abort_task.done() or abort_task.cancelled():
                return False
            with _sdk():
                abort_task.result()
            remaining = max(0.0, deadline - loop.time())
            if not ack.is_set() and not gone.is_set() and remaining > 0:
                waiter = asyncio.ensure_future(ack.wait())
                await asyncio.wait(
                    {waiter, waiting}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED
                )
            return ack.is_set()
        finally:
            waiting.cancel()
            if waiter is not None:
                waiter.cancel()
            if abort_task is not None and not abort_task.done():
                abort_task.add_done_callback(_idle_abort_late)
                abort_task.cancel()

    async def _wait_idle_abort(self, live: _Live) -> bool:
        task = self._idle_abort.get(live.session_id)
        if task is None:
            return True
        waiter = asyncio.shield(task)
        fs: set[asyncio.Future[Any]] = {waiter, live.end}
        await asyncio.wait(fs, return_when=asyncio.FIRST_COMPLETED)
        waiter.cancel()
        if not task.done():
            return False
        self._clear_idle_abort(live.session_id, task)
        if live.end.done():
            return False
        if live.early is not None:
            live.latch(_End("stopped"))
            return False
        if task.cancelled() or task.exception() is not None or not task.result():
            live.latch(_End("failed", NOT_SENT, dead=True))
            return False
        return True

    async def _disconnect(self, live: _Live, connected: _Connected) -> None:
        try:
            await asyncio.wait_for(
                self._beside_terminated(live, connected.session.disconnect()),
                timeout=_FORCE_S,
            )
        except (RuntimeDied, SdkFailure) as error:
            _LOG.warning("IQ disconnect failed (%s).", _category(error))
        except TimeoutError:
            _LOG.warning("IQ disconnect failed (TimeoutError).")
            client = live.client if live.client is not None else connected.client
            for each in tuple(self._watched.get(client, ())):
                each.terminating = True
                _track_wait(each, self._idle_abort.get(each.session_id))
                each.latch(each.death())
            live.terminating = True
            _track_wait(live, self._idle_abort.get(live.session_id))
            await self._terminate(live.account_id, client)

    def _publish(self, live: _Live, connected: _Connected) -> bool:
        if live.cohort_step:
            # Keep the prior resumable session ID and let _drop_session close this one.
            # _begin still verifies generation ownership before the SDK send.
            return True
        with self.store.write() as db:
            published = chat.publish_sdk_session(
                db, live.message_id, live.generation, connected.session.session_id
            )
        if published:
            self._connected[live.session_id] = connected
            live.fresh = None  # kept now
        return published

    def _begin(self, live: _Live) -> bool:
        # Take intake after SQLite's write lock and release it after transaction exit.
        with ExitStack() as intake, self.store.write() as db:
            if failure := _invalid_basis(self._live_basis(db, live)):
                live.latch(failure)
                return False
            intake.enter_context(live.intake_lock)
            if live.breach_stop_requested:
                return False
            begun = chat.begin_send(
                db, live.message_id, live.generation, live.cap, now=self.clock()
            )
            if begun:
                turn_prepare.record_dispatch_basis(db, live.message_id, live.inherited_basis)
        if begun:
            live.sent = True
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

    def _record_usage(self, live: _Live, event: Any, check_cap: bool = True) -> None:
        with self.store.write() as db:
            recorded = self.spend.record_usage(
                db,
                live.session_id,
                usage_of_event(event),
                generation=live.generation,
                now=self.clock(),
            )
            if recorded in ("charge", "reopened") and (
                live.step_holds or workbench_schema.has_table(db, "step_holds")
            ):
                if live.step_holds:
                    _clear_ambiguous_step_usage(db, live.message_id)
                _cover_observed_step_usage(db, live.message_id)
            if not check_cap:
                return
            events: int = db.execute(
                "SELECT usage_events FROM messages WHERE id = ?", (live.message_id,)
            ).fetchone()[0]
        if events >= live.limit and not live.closed:
            self._early(live, _End("capped"))

    def _handle(self, live: _Live, event: Any) -> None:
        kind: str = event.type.value
        data: dict[str, Any] = event.data.to_dict()
        if kind == "assistant.usage":
            self._record_usage(live, event)
        elif not live.closed and event.agent_id is None:
            self._own(live, kind, data)

    def _own(self, live: _Live, kind: str, data: dict[str, Any]) -> None:
        """Events of this message's own agent: identity, text and the terminal inputs."""
        if kind == "assistant.message_delta":
            delta = data.get("deltaContent")
            if isinstance(delta, str) and delta:
                self._delta(live, delta)
        elif kind == "user.message":
            self._record_user(live, data)
        elif kind == "assistant.turn_start":
            self._record_turn_start(live, data)
        elif kind == "assistant.message":
            self._record_assistant_message(live, data)
        elif kind == "tool.execution_start":
            self._record_tool_start(live, data)
        elif live.sent and (kind == "session.idle" or (kind == "abort" and live.early)):
            if not live.end.done():
                live.acked = True
            live.latch(_End("complete"))
        elif kind == "session.error":
            self._record_session_error(live, data)

    @staticmethod
    def _record_user(live: _Live, data: dict[str, Any]) -> None:
        if (message_id := _opt_str(data.get("messageId"))) is not None:
            live.users[message_id] = _opt_str(data.get("interactionId"), allow_empty=True)

    @staticmethod
    def _record_turn_start(live: _Live, data: dict[str, Any]) -> None:
        if (turn_id := _opt_str(data.get("turnId"))) is not None:
            live.starts.append((turn_id, _opt_str(data.get("interactionId"), allow_empty=True)))
        live.turn_starts += 1
        if live.turn_starts != live.requests:
            _LOG.warning("IQ turn start differs from the request count (turn_start_mismatch).")

    @staticmethod
    def _record_assistant_message(live: _Live, data: dict[str, Any]) -> None:
        turn_id = _opt_str(data.get("turnId"))
        requests = data.get("toolRequests")
        if turn_id is None or not isinstance(requests, (list, tuple)):
            return
        for request in requests:
            if not isinstance(request, Mapping):
                continue
            if (call_id := _opt_str(request.get("toolCallId"))) is not None:
                live.announced.append((call_id, turn_id))

    @staticmethod
    def _record_tool_start(live: _Live, data: dict[str, Any]) -> None:
        call_id = _opt_str(data.get("toolCallId"))
        turn_id = _opt_str(data.get("turnId"))
        if call_id is not None and turn_id is not None:
            live.announced.append((call_id, turn_id))

    def _record_session_error(self, live: _Live, data: dict[str, Any]) -> None:
        error_type = data.get("errorType")
        if isinstance(error_type, str) and error_type in runtime.REPORTED_ERRORS:
            self._latch_failed_or_stop(
                live, _End("failed", _safe_cause(error_type), forced_unknown=live.step_holds)
            )
        else:
            live.latch(live.death())

    def _delta(self, live: _Live, text: str) -> None:
        with live.intake_lock:
            if live.breach_stop_requested:
                return
            live.parts.append(text)
            live.size += len(text)
        if live.protected:
            return
        if live.size >= _FLUSH_CHARS:
            self._flush(live)
        elif live.timer is None:
            live.timer = asyncio.get_running_loop().call_later(
                _FLUSH_S, self._guarded, live, self._flush, live
            )

    def _flush(self, live: _Live) -> None:
        if live.protected:
            return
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
        _clear_slot(live.resume_slot)
        dropped = (
            self._connected.pop(live.session_id, None) if live.outcome().dead else None
        ) or live.fresh
        if dropped is not None:
            _clear_slot(dropped.resume_slot)
        task = asyncio.current_task()
        if dropped is not None and not (task and task.cancelling()):
            await self._disconnect(live, dropped)

    def _finish_summary(
        self, db: sqlite3.Connection, message_id: int, state: str, *, now: datetime
    ) -> str | None:
        if state == "refused":
            return None
        row = db.execute(
            "SELECT m.kind, m.state, m.body, s.id AS session_id, s.owner_id, s.model "
            "FROM messages AS m JOIN sessions AS s ON s.id = m.session_id WHERE m.id = ?",
            (message_id,),
        ).fetchone()
        if row is None or row["kind"] != "summary" or row["state"] in chat.RUNNING:
            return None
        budget = self.spend.budget(db, int(row["owner_id"]), month_of(now))
        model = budget[1] if budget is not None else str(row["model"])
        opening = str(row["body"]) if state == "complete" else None
        dest = chat.continue_into(
            db,
            str(row["session_id"]),
            model=model,
            base_bytes=self.base_bytes,
            opening=opening,
            now=now,
        )
        return dest.id

    @staticmethod
    def _record_send_event(
        db: sqlite3.Connection, message_id: int, session_id: str, send_id: str | None
    ) -> None:
        if type(send_id) is not str or not send_id or "\x00" in send_id:
            return
        try:
            send_id.encode("utf-8")
        except UnicodeEncodeError:
            return
        t_q = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'fork_message_events'"
        if db.execute(t_q).fetchone() is None:
            return
        m_q = (
            "SELECT id FROM messages WHERE session_id = ? AND role = 'analyst' "
            "AND seq = (SELECT seq - 1 FROM messages WHERE id = ? AND session_id = ?)"
        )
        row: sqlite3.Row | None = db.execute(m_q, (session_id, message_id, session_id)).fetchone()
        e_q = "SELECT 1 FROM fork_message_events WHERE message_id = ? LIMIT 1"
        if row is not None and db.execute(e_q, (aid := int(row[0]),)).fetchone() is None:
            forks.record_message_event(db, aid, send_id)

    def _settle_running(
        self,
        db: sqlite3.Connection,
        target: tuple[int, str],
        end: _End,
        running_and_now: tuple[str, datetime],
    ) -> _End:
        message_id, session_id = target
        running_state, now = running_and_now
        live = self._latest_of(session_id)
        current = live if live is not None and live.message_id == message_id else None
        valid = (
            self._live_basis(db, current)
            if current is not None
            else self._valid_turn(db, message_id)
        )
        if valid is not True or end.state == "refused":
            end = replace(
                end,
                state="refused",
                cause=REFUSED_CAUSE,
                forced_unknown=end.forced_unknown or running_state != "saved",
            )
        staged = "".join(current.parts) if current is not None and current.protected else ""
        self._finish_turn(db, message_id, end, staged, now)
        return end

    def _commit_last_act(
        self, message_id: int, session_id: str, end: _End, send_id: str | None
    ) -> tuple[_End, bool, str | None, set[str]]:
        dest_id: str | None = None
        with self.store.write() as db:
            was_running = db.execute(
                "SELECT stop_requested, state FROM messages WHERE id = ? AND state IN (?, ?, ?)",
                (message_id, *chat.RUNNING),
            ).fetchone()
            now = self.clock()
            touched = _reconcile_open_tool_events(db, (message_id,), now)
            if was_running is not None:
                # Stop can commit after the runtime reports success but before the last act.
                if was_running["stop_requested"] and end.state == "complete":
                    end = replace(end, state="stopped")
                end = self._settle_running(
                    db, (message_id, session_id), end, (str(was_running["state"]), now)
                )
            q = "SELECT 1 FROM messages WHERE id = ? AND state = ?"
            stored_state = "failed" if end.state == "refused" else end.state
            finished = db.execute(q, (message_id, stored_state)).fetchone()
            committed = was_running is not None and finished is not None
            cause = "stopped" if was_running and was_running["stop_requested"] else end.state
            if committed and cause != "complete" and queue.head(db, session_id) is not None:
                queue.set_paused(db, session_id, cause, now=now)
            if end.state == "failed" and end.cause == CONTINUE:
                chat.archive(db, session_id)
            if was_running is not None:
                dest_id = self._finish_summary(db, message_id, end.state, now=now)
            self._record_send_event(db, message_id, session_id, send_id)
            if _has_iq_chains(db):
                chains.on_step_finished(db, message_id, end.state, now=now)
        return end, committed, dest_id, touched

    def _last_act(
        self, message_id: int, session_id: str, end: _End, send_id: str | None = None
    ) -> str | None:
        """The only writer of a terminal state: one `Spend.finish`, after the SDK calls returned."""
        try:
            end, committed, dest_id, touched = self._commit_last_act(
                message_id, session_id, end, send_id
            )
        except (sqlite3.Error, ValueError, TypeError, LookupError) as error:
            # The transaction rolled back; start-up recovery ends the message.
            error_frames(_LOG, "IQ last act failed", error)
            return None
        for touched_id in dict.fromkeys((session_id, *sorted(touched))):
            self.waiters.bump(touched_id)
        if dest_id is not None:
            self.waiters.bump(dest_id)
        return end.state if committed else None

    def _finish_turn(
        self, db: sqlite3.Connection, mid: int, end: _End, staged: str, now: datetime
    ) -> None:
        if end.state == "refused":
            self.spend.finish(db, mid, "stopped", forced_unknown=end.forced_unknown, now=now)
            chat.purge_refused_turn(db, mid, now=now)
            return
        if staged:
            chat.append_text(db, mid, staged, now=now)
        cause = end.cause
        event_only = cause is not None and (
            cause in _HOST_END_CAUSES or cause.startswith(_CAPABILITY_UNAVAILABLE)
        )
        self.spend.finish(
            db,
            mid,
            end.state,
            cause=None if event_only else cause,
            forced_unknown=end.forced_unknown,
            now=now,
        )
        if event_only:
            # The frozen messages table only admits legacy causes for stopped and capped ends.
            db.execute(
                """UPDATE events SET body = json_set(body, '$.cause', :cause)
                   WHERE session_id = (SELECT session_id FROM messages WHERE id = :mid)
                     AND message_id = :mid AND kind = 'state'
                     AND json_extract(body, '$.state') = :state""",
                {"cause": cause, "mid": mid, "state": end.state},
            )

    def stop(self, session_id: str, *, message_id: int | None = None) -> bool:
        """The analyst's Stop, from a request thread: write the request, then wake the runner.
        False when no answer is running. Callers must authorize ownership of `session_id`
        before invoking this method; `Runner.stop` performs no account check itself."""
        if not outbound.is_session_id(session_id):
            return False
        with self.locks.hold(session_id), self.store.write() as db:
            now = self.clock()
            message = self.spend.stop(db, session_id, now=now, message_id=message_id)
            if message is None:
                return False
            if queue.head(db, session_id) is not None:
                queue.set_paused(db, session_id, "stopped", now=now)
        try:
            task = self.runtime.run(self._stop(session_id, message.id))
        except RuntimeError:
            _LOG.warning("IQ stop not woken (runtime_closed).")  # start-up recovery ends it
            return True
        self._track(task, self._done)
        return True

    async def _stop(self, session_id: str, message_id: int) -> None:
        with self._lock:
            live = self._latest.get(session_id)
        if live is not None and live.message_id == message_id:
            self._early(live, _End("stopped"))

    def _early(self, live: _Live, end: _End) -> None:
        """Ask for an early end once; the first reason wins (PD-1a-41)."""
        if live.finished.is_set() or live.terminating or live.enforcing:
            return
        with live.intake_lock:
            if not live.end.done() and live.early is None:
                live.early = end
        task = asyncio.get_running_loop().create_task(self._enforce(live))
        live.enforce_task = task
        self._track(task, self._done)

    async def _enforce(self, live: _Live) -> None:
        """Abort, then wait `_ABORT_S` for the acknowledgement and `_FORCE_S` more for the last
        act. Each deadline is decided on the latch in the step that wakes, and a forced end is
        latched in that same step, so nothing later settles it (PD-1a-41, -42; R23-3)."""
        try:
            loop = asyncio.get_running_loop()
            deadline = loop.time() + (0.0 if live.end.done() else _ABORT_S)
            if live.sent and live.session is not None and not live.end.done():
                await self._abort(live, live.session)
            await asyncio.wait({live.end}, timeout=max(0.0, deadline - loop.time()))
            await self._wait_for_finish(live, deadline)
            if not live.finished.is_set():
                await self._force_terminate(live)
        finally:
            if live.enforce_task is asyncio.current_task():
                live.enforce_task = None

    async def _wait_for_finish(self, live: _Live, deadline: float) -> None:
        acked_or_dead = (
            not live.sent
            or live.acked
            or live.early is None
            or (live.end.done() and live.end.result().dead)
        )
        if not (live.end.done() and acked_or_dead):
            return
        finished = asyncio.ensure_future(live.finished.wait())
        try:
            left = max(0.0, deadline + _FORCE_S - asyncio.get_running_loop().time())
            await asyncio.wait({finished}, timeout=left)
        finally:
            finished.cancel()

    async def _force_terminate(self, live: _Live) -> None:
        termination = asyncio.ensure_future(self._terminate(live.account_id, live.client))
        self._track(termination, self._termination_done)
        for each in {live, *(live.watch or ())}:  # the runners on its client (V-2, R23-18)
            each.terminating = True
            if each is live:
                _track_termination(each, termination)
            _track_wait(each, self._idle_abort.get(each.session_id))
            each.latch(each.death())
        await asyncio.wait({termination})

    def _termination_done(self, done: asyncio.Future[None]) -> None:
        self._discard(done)
        if not done.cancelled() and (error := done.exception()) is not None:
            error_frames(_LOG, "IQ termination failed", error)

    async def _abort(self, live: _Live, session: IqSession) -> None:
        abort: asyncio.Future[None] | None = None
        try:
            with _sdk():
                coro = session.abort()
            call = self._beside_terminated(live, coro)
            # The last act waits for abort to finish (PD-1a-42).
            abort = live.abort_task = asyncio.ensure_future(call)
            _track_wait(live, abort)
            self._track(abort)
            await asyncio.wait({abort}, timeout=_ABORT_S)  # a pending abort is not cancelled
            if not abort.done():
                abort.add_done_callback(_abort_late(live))
                raise TimeoutError  # the forced end below terminates it (PD-1a-42)
            abort.result()
        except (RuntimeDied, SdkFailure, TimeoutError) as error:
            _LOG.warning("IQ abort failed (%s).", _category(error))
        except BaseException as error:
            me = asyncio.current_task()
            if isinstance(error, asyncio.CancelledError) and (me is None or me.cancelling() == 0):
                _LOG.warning("IQ abort failed (%s).", type(error).__name__)
                return
            if abort is not None:
                if not abort.done():
                    abort.add_done_callback(_abort_late(live))
                elif not abort.cancelled():
                    abort.exception()
            raise

    def _cancel_idle_aborts(
        self, account: int, target: Any, active: set[asyncio.Task[Any]]
    ) -> None:
        current = asyncio.current_task()
        for sid, task in list(self._idle_abort.items()):
            if (
                self._idle_abort_acct.get(sid) == account
                and self._idle_abort_client.get(sid) in (target, None)
                and task is not current
                and task not in active
            ):
                self._clear_idle_abort(sid, task)
                task.cancel()

    async def _terminate(self, account: int, client: Any = None) -> None:
        """Mark the client terminated, which wakes every runner with SDK calls on its client,
        then terminate the runtime if the client is still hosted. Each runner ends its own
        message (V-2)."""
        target = client if client is not None else self.runtime.pending_client(account)
        if target is None:
            _LOG.warning("IQ runtime already closed (unacknowledged end).")
            return
        gone = self._terminated.setdefault(target, asyncio.Event())
        gone.set()
        current = asyncio.current_task()
        active = self._terminating.setdefault(target, set())
        if current is not None:
            active.add(current)
        self._cancel_idle_aborts(account, target, active)
        try:
            was_hosted = self.runtime.has_client(account, target)
            if not await self.runtime.terminate(account, client=target):
                _LOG.warning("IQ runtime termination failed (unacknowledged end).")
            elif was_hosted:
                _LOG.warning("IQ runtime terminated (unacknowledged end).")
            else:
                _LOG.warning("IQ runtime already closed (unacknowledged end).")
        finally:
            if current is not None:
                active.discard(current)
            if not active:
                self._terminating.pop(target, None)
                if self._terminated.get(target) is gone:
                    del self._terminated[target]

    async def _beside_terminated[T](self, live: _Live, call: Coroutine[Any, Any, T]) -> T:
        """Await an SDK call beside the client's terminated event (V-2); a woken runner waits
        for its cancelled call to end first."""
        if live.client is None:
            with _sdk():
                return await call
        gone = self._terminated.setdefault(live.client, asyncio.Event())
        task = asyncio.ensure_future(call)
        waiting = asyncio.ensure_future(gone.wait())
        abandoned = False
        drained = False

        def drain(done: asyncio.Future[Any]) -> None:
            nonlocal drained
            self._discard(done)
            if not abandoned or drained:
                return
            drained = True
            error = None if done.cancelled() else done.exception()
            ours = isinstance(error, RuntimeDied) and live.terminating
            if isinstance(error, Exception) and not ours:
                _LOG.warning("IQ SDK call failed late (%s).", _category(error))

        self._track(task, drain)
        retrieved = False
        try:
            await asyncio.wait({task, waiting}, return_when=asyncio.FIRST_COMPLETED)
            if not task.done():
                task.cancel()
                await asyncio.wait({task}, timeout=_FORCE_S)
                raise RuntimeDied("The IQ runtime client was terminated.")
            retrieved = True
            with _sdk():
                return task.result()
        finally:
            if not retrieved:
                abandoned = True
                task.cancel()
                if task.done():
                    drain(task)
            waiting.cancel()
