"""Admit the next queued IQ turn through the ordinary message reservation path."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from contextlib import closing
from typing import NamedTuple, cast

from deploy_workflow import http_base
from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat, forks, holds, queue
from deploy_workflow.iq.runtime import RuntimeDied, RuntimeUnavailable, Seat, SeatUnavailable
from deploy_workflow.iq.spend import LabelWouldRise, Refused
from deploy_workflow.iq.workbench_schema import has_table

from . import iq_chat

_LOG = logging.getLogger(__name__)
type _SendArgs = tuple[str, tuple[chat.Pin, ...], bool, int | None, tuple[str, ...]]


class _Candidate(NamedTuple):
    session: chat.Session
    item: queue.QueuedItem


def _candidate(db: sqlite3.Connection, sid: str) -> _Candidate | None:
    if queue.is_paused(db, sid) or (item := queue.head(db, sid)) is None:
        return None
    found = chat.session(db, sid)
    try:
        chat.check_turn(db, found, rev=found.rev)
    except chat.Running:
        return None
    except chat.Closed:
        pass  # An idle, closed session's head is refused rather than stranded.
    return _Candidate(found, item)


def _peek(deps: iq_chat.Deps, sid: str) -> _Candidate | None:
    with deps.store.read() as db:
        return _candidate(db, sid)


def _owner(deps: iq_chat.Deps, owner_id: int) -> accounts.Account | None:
    with closing(accounts.open_db(deps.tools.accounts, create=False)) as db:
        owner = accounts.account_by_id(db, owner_id)
    if owner is None or owner.disabled or not iq_chat.may_open_iq(owner):
        return None
    return owner


def offered(db: sqlite3.Connection, sid: str) -> bool:
    return not has_table(db, "forks") or forks.is_offered(db, sid)


def _send_args(deps: iq_chat.Deps, candidate: _Candidate, seat: Seat | None) -> _SendArgs | str:
    found, item = candidate
    if found.state != "open":
        return "session_closed"
    owner = _owner(deps, found.owner_id)
    if owner is None:
        return "forbidden"
    if seat is None:
        return "runtime_unavailable"
    try:
        issuers, pins, private = iq_chat.resolve_topic_picks(
            deps.tools, owner, deps.desk, deps.signal_root, item.topic_ids
        )
        with deps.store.read() as db:
            flags = ()
            if chat.session(db, found.id).label == "public":
                flags = iq_chat._scan_private_warning(db, deps, owner.id, item.body, False)
    except http_base.Reply as error:
        return cast("str", error.body["error"])
    text = iq_chat._with_unlinked_issuers(item.body, issuers, pins)
    return text, pins, private, seat.prompt_tokens, flags


def _send(
    db: sqlite3.Connection, deps: iq_chat.Deps, candidate: _Candidate, args: _SendArgs
) -> int | str:
    sess, item = candidate
    body = iq_chat._MessageBody(sess.rev, item.body, item.topic_ids, item.accept_private, False, ())
    try:
        result = iq_chat._send_in_tx(db, deps, sess, args, body)
    except (LabelWouldRise, holds.ModelUnavailable) as error:
        return iq_chat._SEND_ERRORS[type(error)]
    if isinstance(result, Refused):
        return "will_not_fit" if result.status == 413 else "stopped"
    return result.answer.id


def _apply(deps: iq_chat.Deps, pending: _Candidate, seat: Seat | None) -> int | None:
    sid = pending.session.id
    args = _send_args(deps, pending, seat)
    with deps.runner.locks.hold(sid), deps.store.write() as db:
        candidate = _candidate(db, sid)
        if candidate is None or candidate.item.id != pending.item.id:
            return None
        if not offered(db, sid):
            result: int | str = "not_found"
        elif candidate.session.state != "open":
            result = "session_closed"
        elif _owner(deps, candidate.session.owner_id) is None:
            result = "forbidden"
        elif isinstance(args, str):
            result = args
        else:
            result = _send(db, deps, candidate, args)
        now = deps.clock()
        if isinstance(result, int):
            queue.mark_dispatched(db, candidate.item, result, now=now)
        else:
            queue.mark_refused(db, candidate.item, result, now=now)
            queue.set_paused(db, sid, result, now=now)
    deps.waiters.bump(sid)
    if isinstance(result, int):
        deps.runner.start(sid, result)
        return result
    return None


async def drain_next(deps: iq_chat.Deps, sid: str) -> int | None:
    candidate = await asyncio.to_thread(_peek, deps, sid)
    if candidate is None:
        return None
    found = candidate.session
    seat = None
    if found.state == "open" and await asyncio.to_thread(_owner, deps, found.owner_id) is not None:
        try:
            async with asyncio.timeout(iq_chat._SEAT_CHECK_S):
                seat = await deps.runner.runtime.seat(found.owner_id, found.model)
        except (RuntimeDied, RuntimeUnavailable, SeatUnavailable, RuntimeError, TimeoutError) as e:
            _LOG.warning("IQ queue seat unavailable (%s).", type(e).__name__)
    return await asyncio.to_thread(_apply, deps, candidate, seat)


def drain_from_request(deps: iq_chat.Deps, sid: str) -> int | None:
    """Wait on the request thread while the seat check runs on the runtime loop."""
    try:
        future = deps.runner.runtime.run(drain_next(deps, sid))
    except RuntimeError:
        _LOG.warning("IQ queue drain unavailable (runtime_closed).")
        if candidate := _peek(deps, sid):
            _apply(deps, candidate, None)
        return None
    return future.result()
