"""Admit the next queued IQ turn through the ordinary message reservation path."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from concurrent.futures import CancelledError, Future
from typing import Literal, NamedTuple, cast

from deploy_workflow import http_base
from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chains, chat, forks, holds, queue, runner
from deploy_workflow.iq.runtime import RuntimeDied, Seat, SeatUnavailable
from deploy_workflow.iq.safelog import error_frames
from deploy_workflow.iq.spend import LabelWouldRise, Refused
from deploy_workflow.iq.workbench_schema import has_table

from . import iq_chat

_LOG = logging.getLogger(__name__)
type _SendArgs = tuple[str, tuple[chat.Pin, ...], bool, int | None, tuple[str, ...]]
type _Result = int | Literal["retry"] | None


class _Candidate(NamedTuple):
    session: chat.Session
    item: queue.QueuedItem
    offered: bool


def _candidate(db: sqlite3.Connection, sid: str) -> _Candidate | None:
    if queue.paused(db, sid) or (item := queue.head(db, sid)) is None:
        return None
    running = db.execute(
        "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?)", (sid, *chat.RUNNING)
    ).fetchone()
    if running or chains.auto_completion_pending(db, sid):
        return None
    return _Candidate(chat.session(db, sid), item, offered(db, sid))


def _peek(deps: iq_chat.Deps, sid: str) -> _Candidate | None:
    with deps.store.read() as db:
        return _candidate(db, sid)


def offered(db: sqlite3.Connection, sid: str) -> bool:
    return not has_table(db, "forks") or forks.is_offered(db, sid)


def _eligible(deps: iq_chat.Deps, candidate: _Candidate) -> accounts.Account | str:
    if not candidate.offered:
        return "not_found"
    if candidate.session.state != "open":
        return "session_closed"
    owner_id = candidate.session.owner_id
    owner = next((a for a in iq_chat._accounts_ro(deps.tools.accounts) if a.id == owner_id), None)
    return owner if owner and not owner.disabled and iq_chat.may_open_iq(owner) else "forbidden"


def _send_args(
    deps: iq_chat.Deps, candidate: _Candidate, seat: Seat, owner: accounts.Account
) -> _SendArgs | str:
    found, item, _ = candidate
    try:
        issuers, pins, private = iq_chat.resolve_topic_picks(
            deps.tools, owner, deps.desk, deps.signal_root, item.topic_ids
        )
        flags: tuple[str, ...] = ()
        if found.label == "public":
            with deps.store.read() as db:
                flags = iq_chat._scan_private_warning(db, deps, owner.id, item.body, True)
    except http_base.Reply as error:
        return cast("str", error.body["error"])
    text = iq_chat._with_unlinked_issuers(item.body, issuers, pins)
    return text, pins, private, seat.prompt_tokens, flags


def _send(
    db: sqlite3.Connection, deps: iq_chat.Deps, candidate: _Candidate, args: _SendArgs
) -> int | str:
    sess, item, _ = candidate
    text, pins, private, tokens, flags = args
    if sess.label == "public" and flags:
        return "private_figure_warning"
    body = iq_chat._MessageBody(
        sess.rev,
        item.body,
        item.topic_ids,
        item.accept_private,
        False,
        (),
        binding=item.binding,
        queued=True,
    )
    try:
        result = iq_chat._send_in_tx(db, deps, sess, (text, pins, private, tokens, ()), body)
    except (LabelWouldRise, holds.ModelUnavailable) as error:
        return iq_chat._SEND_ERRORS[type(error)]
    except iq_chat._ConnectorRefusal:
        raise
    except http_base.Reply:
        return "refused"
    if isinstance(result, Refused):
        return "will_not_fit" if result.status == 413 else "stopped"
    return result.answer.id


def _apply_once(deps: iq_chat.Deps, pending: _Candidate, args: _SendArgs | str) -> _Result:
    sid = pending.session.id
    with deps.runner.locks.hold(sid), deps.store.write() as db:
        if (candidate := _candidate(db, sid)) is None:
            return None
        if candidate.item != pending.item or candidate.session.label != pending.session.label:
            return "retry"
        owner = _eligible(deps, candidate)
        chosen = owner if isinstance(owner, str) else args
        result: int | str | None
        try:
            iq_chat._require_connector_access(
                db, deps, sid, candidate.session.owner_id, "model_processing"
            )
            result = chosen if isinstance(chosen, str) else _send(db, deps, candidate, chosen)
        except iq_chat._ConnectorRefusal:
            result = None
        now = deps.clock()
        if isinstance(result, int):
            queue.mark_dispatched(db, candidate.item.id, result, now=now)
        elif result is None:
            queue.set_paused(db, sid, "connector_restricted", now=now)
        else:
            queue.mark_refused(db, candidate.item.id, result, now=now)
            queue.set_paused(db, sid, result, now=now)
    deps.waiters.bump(sid)
    if isinstance(result, int):
        deps.runner.start(sid, result)
        return result
    return None


def _apply(deps: iq_chat.Deps, pending: _Candidate, args: _SendArgs | str) -> _Result:
    try:
        return _apply_once(deps, pending, args)
    except sqlite3.Error as error:
        error_frames(_LOG, "IQ queue drain write failed", error)
        return _apply_once(deps, pending, args if isinstance(args, str) else "runtime_unavailable")


async def _prepare(deps: iq_chat.Deps, candidate: _Candidate) -> _SendArgs | str:
    owner = await asyncio.to_thread(_eligible, deps, candidate)
    if isinstance(owner, str):
        return owner
    found = candidate.session
    try:
        if deps.luna_only:
            holds.require_admitted_model(found.model)
        else:
            holds._require_model(found.model)
    except holds.ModelUnavailable:
        return "model_unavailable"
    try:
        async with asyncio.timeout(iq_chat._SEAT_CHECK_S):
            with runner._sdk():
                try:
                    seat = await deps.runner.runtime.seat(found.owner_id, found.model)
                except SeatUnavailable:
                    return "model_unavailable"
    except (RuntimeDied, runner.SdkFailure, TimeoutError) as error:
        error_frames(_LOG, "IQ queue seat unavailable", error)
        return "runtime_unavailable"
    return await asyncio.to_thread(_send_args, deps, candidate, seat, owner)


async def drain_next(deps: iq_chat.Deps, sid: str) -> int | None:
    for _ in range(queue.MAX_QUEUED + 2):
        if (candidate := await asyncio.to_thread(_peek, deps, sid)) is None:
            break
        args = await _prepare(deps, candidate)
        if (result := await asyncio.to_thread(_apply, deps, candidate, args)) != "retry":
            return result
    return None


def _log_drain_error(done: Future[int | None]) -> None:
    if not done.cancelled() and (exc := done.exception()) is not None:
        error_frames(_LOG, "IQ queue drain failed", exc)


def drain_from_request(deps: iq_chat.Deps, sid: str) -> int | None:
    if (pending := _peek(deps, sid)) is None:
        return None
    try:
        future = deps.runner.runtime.run(drain_next(deps, sid))
    except RuntimeError:
        _LOG.warning("IQ queue drain unavailable (runtime_closed).")
        _apply(deps, pending, "runtime_unavailable")
        return None
    future.add_done_callback(_log_drain_error)
    try:
        return future.result(timeout=iq_chat._SEAT_CHECK_S + 5.0)
    except (TimeoutError, CancelledError) as error:
        _LOG.warning("IQ queue drain wait ended (%s).", type(error).__name__)
        return None
