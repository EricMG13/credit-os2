"""Fork schema family (`iq1bfork`) and session fork workflow for IQ slice 1b."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import math
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Final, Literal

from deploy_workflow.accounts.store import Account, utc_text
from deploy_workflow.iq import (
    chat,
    drafts,
    gates,
    install,
    outbound,
    runtime,
    safelog,
    session_locks,
    signal_carry,
    turn_prepare,
    workbench_schema,
)
from deploy_workflow.iq.chat_store import ChatStore

_LOG = logging.getLogger(__name__)
_FORK_TIMEOUT_S: Final[float] = 60.0
_MAX_TIMEOUT_S: Final[float] = 86_400.0
_DISCONNECT_S: Final[float] = 5.0
ForkKind = Literal["edit", "regenerate", "branch"]

DDL: tuple[str, ...] = (
    (
        """CREATE TABLE forks (
    id INTEGER PRIMARY KEY NOT NULL,
    source_session_id TEXT NOT NULL REFERENCES sessions(id) CHECK (
        typeof(source_session_id) = 'text' AND length(source_session_id) = 32
        AND source_session_id NOT GLOB '*[^0-9a-f]*' AND instr(source_session_id, char(0)) = 0
    ),
    target_session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id) CHECK (
        typeof(target_session_id) = 'text' AND length(target_session_id) = 32
        AND target_session_id NOT GLOB '*[^0-9a-f]*' AND instr(target_session_id, char(0)) = 0
    ),
    owner_id INTEGER NOT NULL CHECK (typeof(owner_id) = 'integer' AND owner_id > 0),
    kind TEXT NOT NULL CHECK (kind IN ('edit', 'regenerate', 'branch')),
    source_message_id INTEGER CHECK (
        source_message_id IS NULL OR typeof(source_message_id) = 'integer'
    ),
    boundary_event_id TEXT CHECK (
        boundary_event_id IS NULL OR (
            typeof(boundary_event_id) = 'text' AND length(boundary_event_id) > 0
            AND instr(boundary_event_id, char(0)) = 0
        )
    ),
    source_label TEXT NOT NULL CHECK (source_label IN ('public', 'private')),
    state TEXT NOT NULL CHECK (state IN ('pending', 'ready', 'failed')),
    error_code TEXT CHECK (
"""
        "        (state = 'failed' AND error_code IS NOT NULL "
        "AND error_code IN ('fork_failed', 'start_up_interrupted'))\n"
        """        OR (state <> 'failed' AND error_code IS NULL)
    ),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK (source_session_id <> target_session_id),
    CHECK ((kind IN ('edit', 'regenerate') AND source_message_id IS NOT NULL) OR kind = 'branch')
);"""
    ),
    "CREATE INDEX forks_by_source ON forks(source_session_id);",
    "CREATE INDEX forks_by_owner_state ON forks(owner_id, state);",
    """CREATE TRIGGER forks_no_replacement BEFORE INSERT ON forks
BEGIN
    SELECT RAISE(ABORT, 'new fork must be pending') WHERE NEW.state <> 'pending';
    SELECT RAISE(ABORT, 'row already exists')
    WHERE EXISTS (
        SELECT 1 FROM forks WHERE id = NEW.id OR target_session_id = NEW.target_session_id
    );
END;""",
    """CREATE TRIGGER forks_positive_rowid AFTER INSERT ON forks
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    """CREATE TRIGGER forks_guard_update BEFORE UPDATE ON forks
WHEN NOT (
    OLD.id IS NEW.id
    AND OLD.source_session_id IS NEW.source_session_id
    AND OLD.target_session_id IS NEW.target_session_id
    AND OLD.owner_id IS NEW.owner_id
    AND OLD.kind IS NEW.kind
    AND OLD.source_message_id IS NEW.source_message_id
    AND OLD.boundary_event_id IS NEW.boundary_event_id
    AND OLD.source_label IS NEW.source_label
    AND OLD.created_at IS NEW.created_at
    AND OLD.state = 'pending'
    AND NEW.state IN ('ready', 'failed')
)
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;""",
    """CREATE TRIGGER forks_no_delete BEFORE DELETE ON forks
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;""",
    """CREATE TABLE fork_message_events (
    message_id INTEGER PRIMARY KEY NOT NULL REFERENCES messages(id),
    sdk_event_id TEXT NOT NULL CHECK (
        typeof(sdk_event_id) = 'text' AND length(sdk_event_id) > 0
        AND instr(sdk_event_id, char(0)) = 0
    )
);""",
    "CREATE INDEX fork_message_events_by_event ON fork_message_events(sdk_event_id);",
    """CREATE TRIGGER fork_message_events_no_replacement BEFORE INSERT ON fork_message_events
WHEN EXISTS (SELECT 1 FROM fork_message_events WHERE message_id = NEW.message_id)
BEGIN
    SELECT RAISE(ABORT, 'row already exists');
END;""",
    """CREATE TRIGGER fork_message_events_positive_rowid AFTER INSERT ON fork_message_events
WHEN NEW.rowid <= 0
BEGIN
    SELECT RAISE(ABORT, 'invalid row id');
END;""",
    """CREATE TRIGGER fork_message_events_guard_update BEFORE UPDATE ON fork_message_events
BEGIN
    SELECT RAISE(ABORT, 'update refused');
END;""",
    """CREATE TRIGGER fork_message_events_no_delete BEFORE DELETE ON fork_message_events
BEGIN
    SELECT RAISE(ABORT, 'delete refused');
END;""",
)
FAMILY: Final[install.Family] = install.Family(name="iq1bfork", version=1, ddl=DDL)


class ForkError(Exception):
    """Refusal or failure of an IQ session fork using a fixed error code."""

    def __init__(self, code: Literal["bad_ask", "fork_failed", "closed"]) -> None:
        super().__init__(code)
        self.code = code


class ForkAccessRefused(Exception):
    """Carry an access refusal across the SDK worker after settling its pending fork."""

    def __init__(self, refusal: Exception) -> None:
        super().__init__("fork access refused")
        self.refusal = refusal


@dataclass(frozen=True)
class ForkRequest:
    source_session_id: str
    kind: ForkKind
    source_message_id: int | None = None
    after_event_id: str | None = None


@dataclass(frozen=True)
class ForkRecord:
    id: int
    source_session_id: str
    target_session_id: str
    kind: ForkKind
    state: Literal["pending", "ready", "failed"]
    source_label: chat.Label
    error_code: str | None


@dataclass(frozen=True)
class ForkDeps:
    store: ChatStore
    runtime: runtime.Runtime
    locks: session_locks.SessionLocks
    system: str
    files_root: Path
    base_bytes: int | None = None
    # Raise ForkAccessRefused to return a live denial after an asynchronous boundary.
    check_access: Callable[[sqlite3.Connection], None] | None = None


def record_message_event(db: sqlite3.Connection, message_id: int, sdk_event_id: str) -> None:
    """Record one message's SDK event id in the caller's transaction."""
    if not db.in_transaction:
        raise sqlite3.ProgrammingError("Fork writes require an active transaction.")
    db.execute(
        "INSERT INTO fork_message_events (message_id, sdk_event_id) VALUES (?, ?)",
        (message_id, sdk_event_id),
    )


def validate_request(req: ForkRequest) -> None:
    """Check the mutually exclusive boundary fields before using a fork request."""
    if not isinstance(req, ForkRequest):
        raise ForkError("bad_ask")
    if req.kind in ("edit", "regenerate"):
        mid = req.source_message_id
        if type(mid) is not int or not (0 < mid < (1 << 63)) or req.after_event_id is not None:
            raise ForkError("bad_ask")
        return
    evt = req.after_event_id
    if req.kind != "branch" or req.source_message_id is not None or type(evt) is not str:
        raise ForkError("bad_ask")
    try:
        if not evt or "\x00" in evt or not evt.encode("utf-8"):
            raise ForkError("bad_ask")
    except UnicodeEncodeError:
        raise ForkError("bad_ask") from None


def _query_one(db: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> Any:
    row: sqlite3.Row | None = db.execute(sql, params).fetchone()
    if row is None:
        raise ForkError("bad_ask")
    return row[0]


def boundary_of(db: sqlite3.Connection, req: ForkRequest) -> str:
    """Resolve the exclusive SDK event boundary for a fork request."""
    validate_request(req)
    if req.kind in ("edit", "regenerate"):
        sql = (
            "SELECT fme.sdk_event_id FROM fork_message_events AS fme JOIN messages AS m "
            "ON m.id = fme.message_id WHERE m.id = ? AND m.session_id = ? AND m.role = 'analyst'"
        )
        return str(_query_one(db, sql, (req.source_message_id, req.source_session_id)))
    anchor_seq = _query_one(
        db,
        "SELECT m.seq FROM fork_message_events AS fme JOIN messages AS m ON m.id = fme.message_id "
        "WHERE m.session_id = ? AND fme.sdk_event_id = ? ORDER BY m.seq DESC LIMIT 1",
        (req.source_session_id, req.after_event_id),
    )
    next_sql = (
        "SELECT fme.sdk_event_id FROM messages AS m JOIN fork_message_events AS fme "
        "ON fme.message_id = m.id WHERE m.session_id = ? AND m.seq > ? "
        "ORDER BY m.seq ASC LIMIT 1"
    )
    return str(_query_one(db, next_sql, (req.source_session_id, anchor_seq)))


def _check_actor_owns(deps: ForkDeps, actor: Account, session_id: str) -> None:
    bad = not isinstance(actor, Account) or actor.disabled is not False
    sid_ok = outbound.is_session_id(session_id)
    if bad or type(actor.id) is not int or actor.id <= 0 or not sid_ok:
        raise chat.Missing("The chat does not exist.")
    with deps.store.read() as db:
        if chat.session(db, session_id).owner_id != actor.id:
            raise chat.Missing("The chat does not exist.")


def _copy_context_state(
    db: sqlite3.Connection, deps: ForkDeps, source: chat.Session, target_id: str, at: str
) -> None:
    copied = db.execute(
        """INSERT INTO session_context_state
           (session_id, system_sha256, recorded_base_bytes, continuation_framing_bytes,
            updated_at)
           SELECT ?, system_sha256, recorded_base_bytes, continuation_framing_bytes,
                  updated_at FROM session_context_state WHERE session_id = ?""",
        (target_id, source.id),
    )
    if copied.rowcount == 0:
        system_bytes = len(deps.system.encode("utf-8"))
        current_base = system_bytes if deps.base_bytes is None else deps.base_bytes
        prior_base, prior_framing = turn_prepare.prior_context(
            db, source, current_base, system_bytes
        )
        # Legacy sessions have no recorded system hash.
        db.execute(
            """INSERT INTO session_context_state
               (session_id, system_sha256, recorded_base_bytes, continuation_framing_bytes,
                updated_at) VALUES (?, ?, ?, ?, ?)""",
            (target_id, "0" * 64, prior_base, prior_framing, at),
        )


def _create_pending(
    deps: ForkDeps, actor: Account, req: ForkRequest, now: datetime
) -> tuple[int, chat.Session, str, str]:
    with deps.locks.hold(req.source_session_id), deps.store.write() as db:
        source = chat.session(db, req.source_session_id)
        if source.owner_id != actor.id or actor.disabled is not False:
            raise chat.Missing("The chat does not exist.")
        if deps.check_access is not None:
            deps.check_access(db)
        if source.state != "open" or signal_carry.closed(db, source.id):
            raise ForkError("closed")
        q = "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?) LIMIT 1"
        if source.sdk_session_id is None or db.execute(q, (source.id, *chat.RUNNING)).fetchone():
            raise ForkError("bad_ask")
        to_event_id = boundary_of(db, req)
        target = chat.new_session(
            db,
            actor.id,
            source.model,
            context_bytes=source.context_bytes,
            label=source.label,
            source_id=source.id,
            now=now,
        )
        at = utc_text(now)
        if workbench_schema.has_workbench_tables(db):
            _copy_context_state(db, deps, source, target.id, at)
        db.execute(
            """INSERT INTO messages (session_id, seq, role, kind, body, state, created_at)
               SELECT ?, 1, 'host', 'opening', body, 'complete', created_at FROM messages
               WHERE session_id = ? AND role = 'host' AND kind = 'opening'
               ORDER BY seq LIMIT 1""",
            (target.id, source.id),
        )
        base = (source.id, target.id, actor.id, req.kind)
        vals = (*base, req.source_message_id, to_event_id, source.label, at, at)
        row: sqlite3.Row | None = db.execute(
            "INSERT INTO forks (source_session_id, target_session_id, owner_id, kind, "
            "source_message_id, boundary_event_id, source_label, state, error_code, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, ?) "
            "RETURNING id",
            vals,
        ).fetchone()
        if row is None:
            raise sqlite3.IntegrityError("fork row id missing")
        holder = signal_carry.Holder
        signal_carry.copy(db, holder("session", source.id), holder("session", target.id), now=now)
        drafts.copy_rows(db, source.id, target.id, now=now)
        return int(row[0]), target, source.sdk_session_id, to_event_id


def _reconcile_outcome(
    store: ChatStore, fork_id: int, *, now: datetime
) -> Literal["ready", "failed"]:
    with store.read() as db:
        row = db.execute("SELECT state FROM forks WHERE id = ?", (fork_id,)).fetchone()
        if row is not None and row[0] in ("ready", "failed"):
            return "ready" if row[0] == "ready" else "failed"
    with store.write() as db:
        db.execute(
            "UPDATE forks SET state = 'failed', error_code = 'fork_failed', "
            "updated_at = ? WHERE id = ? AND state = 'pending'",
            (utc_text(now), fork_id),
        )
        row = db.execute("SELECT state FROM forks WHERE id = ?", (fork_id,)).fetchone()
        if row is not None and row[0] == "ready":
            return "ready"
        return "failed"


def _deny_tool(_data: Any, _context: Any) -> dict[str, str]:
    return {"permissionDecision": "deny"}


def _drain_disconnect_error(task: asyncio.Task[None]) -> None:
    if not task.cancelled():
        task.exception()


async def _disconnect_forked(forked: runtime.IqSession, *, settled: bool) -> None:
    task: asyncio.Task[None] | None = None
    try:
        task = asyncio.create_task(forked.disconnect())
        task.add_done_callback(_drain_disconnect_error)
        _, pending = await asyncio.wait({task}, timeout=_DISCONNECT_S)
        if pending:
            task.cancel()
            await asyncio.sleep(0)
            safelog.error_frames(
                _LOG, "IQ fork disconnect failed", TimeoutError("disconnect timed out")
            )
            return
        if task.cancelled():
            raise asyncio.CancelledError
        exc = task.exception()
        if exc is not None:
            safelog.error_frames(_LOG, "IQ fork disconnect failed", exc)
    except asyncio.CancelledError as error:
        if task is not None:
            task.cancel()
        safelog.error_frames(_LOG, "IQ fork disconnect failed", error)
        if not settled:
            raise
    except Exception as error:  # noqa: BLE001 -- disconnect fail-open; fork state settled
        safelog.error_frames(_LOG, "IQ fork disconnect failed", error)


async def _fork_and_settle(
    deps: ForkDeps,
    actor_id: int,
    pending: tuple[int, chat.Session, str, str],
    options: dict[str, Any],
    now: datetime,
) -> None:
    fork_id, target, sdk_source_id, to_event_id = pending
    forked: runtime.IqSession | None = None
    settled = False
    try:
        client = await deps.runtime.client_for(actor_id, target.model)
        if deps.check_access is not None:
            with deps.store.read() as db:
                deps.check_access(db)
        forked = await client.fork_session(sdk_source_id, to_event_id, **options)
        if forked.session_id == sdk_source_id:
            raise ValueError("Fork returned source SDK session id.")
        with deps.store.write() as db:
            if deps.check_access is not None:
                deps.check_access(db)
            q = "SELECT 1 FROM sessions WHERE sdk_session_id = ? LIMIT 1"
            if db.execute(q, (forked.session_id,)).fetchone() is not None:
                raise ValueError("Fork returned existing SDK session id.")
            chat.set_fork_sdk_session(db, target.id, forked.session_id)
            q = "UPDATE forks SET state='ready', updated_at=? WHERE id=? AND state='pending'"
            if db.execute(q, (utc_text(now), fork_id)).rowcount != 1:
                raise RuntimeError("fork not pending")
        settled = True
    except ForkAccessRefused:
        _reconcile_outcome(deps.store, fork_id, now=now)
        settled = True
        raise
    finally:
        if forked is not None:
            await _disconnect_forked(forked, settled=settled)


def _timeout_seconds(timeout: float | None) -> float:
    value = _FORK_TIMEOUT_S if timeout is None else timeout
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ForkError("bad_ask")
    if value <= 0:
        raise ForkError("bad_ask")
    cap = min(_MAX_TIMEOUT_S, threading.TIMEOUT_MAX)
    if isinstance(value, int) and value > cap:
        return cap
    if not math.isfinite(value):
        raise ForkError("bad_ask")
    return min(float(value), cap)


def fork(
    deps: ForkDeps,
    actor: Account,
    req: ForkRequest,
    *,
    now: datetime,
    timeout: float | None = None,
) -> ForkRecord:
    """Fork an open owned session at an exclusive SDK event boundary."""
    gates.require("fork")
    validate_request(req)
    timeout_s = _timeout_seconds(timeout)
    _check_actor_owns(deps, actor, req.source_session_id)
    pending = _create_pending(deps, actor, req, now)
    fork_id, target, _, _ = pending
    outcome: Literal["ready", "failed"] = "ready"
    future: concurrent.futures.Future[None] | None = None
    try:
        options = runtime.resume_options(
            target.model, (), deps.system, {"on_pre_tool_use": _deny_tool}, lambda _event: None
        )
        future = deps.runtime.run(_fork_and_settle(deps, actor.id, pending, options, now))
        future.result(timeout=timeout_s)
    except ForkAccessRefused:
        raise
    except Exception as error:  # noqa: BLE001 -- fork failures settle pending row as fork_failed
        if future is not None and not future.done():
            future.cancel()
        outcome = _reconcile_outcome(deps.store, fork_id, now=now)
        if outcome != "ready":
            safelog.error_frames(_LOG, "IQ fork failed", error)
    if outcome == "failed":
        raise ForkError("fork_failed")
    return ForkRecord(
        fork_id, req.source_session_id, target.id, req.kind, "ready", target.label, None
    )


def is_offered(db: sqlite3.Connection, session_id: str) -> bool:
    """Return True unless the session is a fork whose state is not ready."""
    if not workbench_schema.has_table(db, "forks"):
        return True
    q = "SELECT 1 FROM forks WHERE target_session_id = ? AND state <> 'ready'"
    return db.execute(q, (session_id,)).fetchone() is None


def offered_sessions(db: sqlite3.Connection, owner_id: int) -> tuple[chat.Session, ...]:
    """Return an owner's sessions excluding forks that are not ready."""
    return tuple(s for s in chat.sessions_of(db, owner_id) if is_offered(db, s.id))


def fail_pending(store: ChatStore, *, now: datetime) -> int:
    """Mark any pending fork rows failed on startup, writing nothing if none exist."""
    with store.read() as db:
        if db.execute("SELECT 1 FROM forks WHERE state = 'pending' LIMIT 1").fetchone() is None:
            return 0
    with store.write() as db:
        sql = (
            "UPDATE forks SET state = 'failed', error_code = 'start_up_interrupted', "
            "updated_at = ? WHERE state = 'pending'"
        )
        return db.execute(sql, (utc_text(now),)).rowcount
