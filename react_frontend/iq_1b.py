"""HTTP routes for IQ memory, session queues, logs, drafts, and the MCP registry."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Final
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import chat, gates, install, mcp_servers, memory, queue, session_locks
from deploy_workflow.iq import forks as iq_forks
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.outbound import Label, unique_json_object

from . import iq, iq_admission, iq_chat, iq_selections

MAX_BODY = 64 * 1024
_MAX_SQLITE_INT = 2**63 - 1
_MEMORY_PREFIX = f"{iq.PREFIX}/memory"
_MCP_PREFIX = f"{iq.PREFIX}/admin/mcp-servers"
_MEMORY_ID = re.compile(r"/memory/([^/]+)")
_MEMORY_REMOVE = re.compile(r"/memory/([^/]+)/remove")
_SESSION_ROUTE = re.compile(r"/sessions/([^/]+)/(queries|drafts|fork)")
_QUEUE_ROUTE = re.compile(r"/sessions/([^/]+)/queue(?:/([^/]+))?")
_MCP_REMOVE = re.compile(r"/admin/mcp-servers/([^/]+)/remove")

CODES: Final[Mapping[str, tuple[int, str]]] = MappingProxyType(
    {
        "invalid_request": (400, "Invalid request."),
        "invalid_text": (400, "Enter a plain-text memory between 1 and 2,000 characters."),
        "label_lowered": (400, "A private memory cannot be lowered to public."),
        "bad_url": (400, "Enter a public HTTPS URL on port 443 with no query or fragment."),
        "bad_name": (400, "Enter a plain-text server name."),
        "bad_label": (400, "Choose a public or private label."),
        "name_taken": (400, "A server with that name already exists."),
        "reason_required": (400, "Enter a plain-text reason."),
        "unauthorized": (401, "Sign in first."),
        "forbidden": (403, "You do not have permission to do this."),
        "not_found": (404, "Not found."),
        "method_not_allowed": (405, "Method not allowed."),
        "iq_unavailable": (409, iq._MESSAGES["iq_unavailable"]),
        "revision_conflict": (409, "This changed elsewhere."),
        "feature_off": (409, "Outside MCP is switched off."),
        "fork_failed": (502, "Could not fork this chat."),
        "body_length_required": (411, "A request body needs Content-Length."),
        "body_too_large": (413, "A request body is at most 64 KiB."),
    }
)


@dataclass(frozen=True)
class Deps:
    """Dependencies wired into the IQ slice 1b HTTP handler."""

    accounts: Path
    chats: ChatStore
    locks: session_locks.SessionLocks
    clock: Callable[[], datetime]
    chat_deps: iq_chat.Deps
    forks: iq_forks.ForkDeps


def _is_mcp_path(path: str) -> bool:
    return path == _MCP_PREFIX or path.startswith(f"{_MCP_PREFIX}/")


def is_1b_path(path: str) -> bool:
    """Whether ``path`` targets an IQ slice 1b endpoint."""
    if path == _MEMORY_PREFIX or path.startswith(f"{_MEMORY_PREFIX}/") or _is_mcp_path(path):
        return True
    if path.startswith(f"{iq.PREFIX}/"):
        leaf = path.removeprefix(iq.PREFIX)
        return bool(_SESSION_ROUTE.fullmatch(leaf) or _QUEUE_ROUTE.fullmatch(leaf))
    return False


def _error(code: str) -> http_base.Reply:
    status, message = CODES[code]
    return http_base.Reply(status, {"error": code, "message": message})


def _method_not_allowed(allow: str) -> http_base.Reply:
    status, message = CODES["method_not_allowed"]
    return http_base.Reply(
        status, {"error": "method_not_allowed", "message": message}, {"Allow": allow}
    )


def _conflict_reply(item_id: int, rev: int, state: str) -> http_base.Reply:
    status, message = CODES["revision_conflict"]
    body = {
        "error": "revision_conflict",
        "message": message,
        "current": {"id": item_id, "rev": rev, "state": state},
    }
    return http_base.Reply(status, body)


def _read_json(handler: http_base.Handler) -> dict[str, object]:
    try:
        body = handler.json_body(MAX_BODY)
    except http_base.Reply as error:
        codes = {411: "body_length_required", 413: "body_too_large"}
        raise _error(codes.get(error.status, "invalid_request")) from None
    if not isinstance(body, dict):
        raise _error("invalid_request")
    return body


def _revision_field(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise _error("invalid_request")
    return value


def _positive_id(raw_id: str) -> int:
    if (
        1 <= len(raw_id) <= 19
        and not raw_id.startswith("0")
        and raw_id.isascii()
        and raw_id.isdecimal()
    ):
        number = int(raw_id)
        if 1 <= number <= _MAX_SQLITE_INT:
            return number
    raise _error("not_found")


def _parse_label(body: dict[str, object]) -> Label | None:
    raw = body.get("label")
    if raw is None:
        return None
    if raw == "public":
        return "public"
    if raw == "private":
        return "private"
    raise _error("invalid_request")


@contextmanager
def _readonly_db(deps: Deps) -> Iterator[sqlite3.Connection]:
    with install.connect(deps.accounts / iq_store.FILE, "ro") as db:
        db.execute("BEGIN")
        try:
            yield db
        finally:
            if db.in_transaction:
                db.execute("ROLLBACK")


def _owned_session(db: sqlite3.Connection, account: Account, sid: str) -> chat.Session:
    try:
        session = chat.session(db, sid)
    except chat.Missing:
        raise _error("not_found") from None
    if session.owner_id != account.id or not iq_forks.is_offered(db, sid):
        raise _error("not_found")
    return session


def _queue_session(db: sqlite3.Connection, account: Account, sid: str) -> chat.Session:
    found = _owned_session(db, account, sid)
    if not queue.available(db):
        raise _error("iq_unavailable")
    return found


def _queue_item(handler: http_base.Handler) -> queue.NewItem:
    body = _read_json(handler)
    iq_chat._check_body_model(body)
    raw = body.get("text")
    text = iq._text(raw, iq_chat.MAX_TEXT)
    topics, accept = body.get("topicIds", []), body.get("acceptPrivate", False)
    if (
        set(body)
        - {
            "text",
            "topicIds",
            "acceptPrivate",
            "skillIds",
            "selectionRef",
            "selectionVersion",
            "starterHandle",
            "model",
        }
        or body.get("skillIds", []) != []
        or text is None
        or (isinstance(raw, str) and len(raw) > iq_chat.MAX_TEXT)
        or not isinstance(topics, list)
        or not isinstance(accept, bool)
    ):
        raise _error("invalid_request")
    return queue.NewItem(text, tuple(topics), accept, iq_selections.wire(body))


def _write_queue_change(
    deps: Deps, account: Account, sid: str, leaf: str | None, item: queue.NewItem | None
) -> queue.QueuedItem | None:
    now = deps.clock()
    with deps.locks.hold(sid), deps.chats.write() as db:
        found = _queue_session(db, account, sid)
        if item is not None or leaf == "resume":
            iq_chat._require_connector_access(
                db, deps.chat_deps, sid, account.id, "model_processing"
            )
            iq_chat._require_model(deps.chat_deps, found.model)
        if item is not None:
            if found.state != "open":
                raise iq_chat._error("session_closed")
            try:
                iq_selections.admit(
                    db, deps.chat_deps, found, (item.binding, item.body), queued=False
                )
                created = queue.enqueue(db, sid, account.id, item, now=now)
                if item.binding.starter_handle:
                    db.execute("DELETE FROM meta WHERE key = ?", (f"chat_pending_starter:{sid}",))
                return created
            except queue.InvalidItem:
                raise _error("invalid_request") from None
        elif leaf == "resume":
            queue.set_paused(db, sid, None, now=now)
        elif not queue.cancel(db, sid, account.id, _positive_id(leaf or ""), now=now):
            raise _error("not_found")
    return None


def _edit_queue(
    handler: http_base.Handler, deps: Deps, account: Account, sid: str, qid: int
) -> http_base.Reply:
    body = _read_json(handler)
    raw = body.get("text")
    text = iq._text(raw, iq_chat.MAX_TEXT)
    if (
        body.keys() != {"text"}
        or text is None
        or (isinstance(raw, str) and len(raw) > iq_chat.MAX_TEXT)
    ):
        raise _error("invalid_request")
    with deps.locks.hold(sid), deps.chats.write() as db:
        _queue_session(db, account, sid)
        iq_chat._require_connector_access(db, deps.chat_deps, sid, account.id, "model_processing")
        try:
            item = queue.update_body(db, (sid, account.id, qid), text, now=deps.clock())
        except queue.InvalidItem:
            raise _error("invalid_request") from None
        if item is None:
            found = db.execute(
                "SELECT 1 FROM queued_messages WHERE session_id = ? AND owner_id = ? AND id = ?",
                (sid, account.id, qid),
            ).fetchone()
            raise _error("revision_conflict" if found else "not_found")
        payload = queue.list_payload(db, sid)
    deps.chat_deps.waiters.bump(sid)
    return http_base.Reply(200, {"item": item.payload(), "queued": payload})


def _mutate_queue(
    handler: http_base.Handler, deps: Deps, account: Account, sid: str, leaf: str | None
) -> http_base.Reply:
    if handler.command == "PATCH" and leaf is not None and leaf != "resume":
        return _edit_queue(handler, deps, account, sid, _positive_id(leaf))
    method = "POST" if leaf == "resume" else "GET, PATCH, DELETE" if leaf else "GET, POST"
    if handler.command not in method.split(", "):
        raise _method_not_allowed(method)
    item = _queue_item(handler) if leaf is None else None
    created = _write_queue_change(deps, account, sid, leaf, item)
    deps.chat_deps.waiters.bump(sid)
    with deps.chats.read() as db:
        permitted = iq_chat._connector_visible(db, deps.chat_deps, sid, account.id, processing=True)
    dispatched = iq_admission.drain_from_request(deps.chat_deps, sid) if permitted else None
    with deps.chats.read() as db:
        if handler.command == "DELETE" and not iq_chat._connector_visible(
            db, deps.chat_deps, sid, account.id
        ):
            return http_base.Reply(
                200,
                {"cancelled": True, "items": [], "paused": False, "pauseCause": None},
            )
        iq_chat._require_connector_access(db, deps.chat_deps, sid, account.id)
        payload = queue.list_payload(db, sid)
    if handler.command == "DELETE":
        return http_base.Reply(200, payload)
    if created is not None:
        return http_base.Reply(201, {"item": created.payload(), "queue": payload})
    return http_base.Reply(200, {"queue": payload, "dispatchedMessageId": dispatched})


def _memory_row(row: memory.MemoryRow) -> dict[str, object]:
    return {
        "id": row.id,
        "label": row.label,
        "text": row.text,
        "state": row.state,
        "rev": row.rev,
        "writtenInSession": row.written_in_session,
        "createdAt": row.created_at,
        "changedAt": row.changed_at,
    }


def _server_row(server: mcp_servers.Server) -> dict[str, object]:
    return {
        "id": server.id,
        "name": server.name,
        "url": server.url,
        "host": server.host,
        "label": server.label,
        "state": server.state,
        "rev": server.rev,
    }


def _list_memory(deps: Deps, account: Account) -> http_base.Reply:
    with _readonly_db(deps) as db:
        rows = memory.listing(db, account.id)
    return http_base.Reply(
        200,
        {
            "rows": [_memory_row(row) for row in rows],
            "privatePartExists": any(row.label == "private" for row in rows),
        },
    )


def _create_memory(handler: http_base.Handler, deps: Deps, account: Account) -> http_base.Reply:
    body = _read_json(handler)
    if body.keys() - {"text", "label"}:
        raise _error("invalid_request")
    raw_text = body.get("text")
    if not isinstance(raw_text, str):
        raise _error("invalid_text")
    label = _parse_label(body)
    if label is None and "label" in body:
        raise _error("invalid_request")
    writer = memory.PageWriter(account.id)
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            created = memory.add(db, writer, raw_text, label=label or "public", now=deps.clock())
    except memory.InvalidText:
        raise _error("invalid_text") from None
    return http_base.Reply(201, _memory_row(created))


def _edit_memory(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    body = _read_json(handler)
    rev = _revision_field(body.get("rev"))
    if "text" not in body:
        raise _error("invalid_request")
    raw_text = body["text"]
    if not isinstance(raw_text, str):
        raise _error("invalid_text")
    label = _parse_label(body)
    memory_id = _positive_id(raw_id)
    writer = memory.PageWriter(account.id)
    change = memory.Edit(rev=rev, text=raw_text, label=label)
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            updated = memory.edit(db, memory_id, writer, change, now=deps.clock())
    except memory.Missing:
        raise _error("not_found") from None
    except memory.InvalidText:
        raise _error("invalid_text") from None
    except memory.LabelLowered:
        raise _error("label_lowered") from None
    except memory.RevisionConflict as error:
        raise _conflict_reply(error.memory_id, error.rev, error.state) from None
    return http_base.Reply(200, _memory_row(updated))


def _remove_memory(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    body = _read_json(handler)
    rev = _revision_field(body.get("rev"))
    memory_id = _positive_id(raw_id)
    writer = memory.PageWriter(account.id)
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            removed = memory.remove(db, memory_id, writer, rev=rev, now=deps.clock())
    except memory.Missing:
        raise _error("not_found") from None
    except memory.RevisionConflict as error:
        raise _conflict_reply(error.memory_id, error.rev, error.state) from None
    return http_base.Reply(200, _memory_row(removed))


def _list_queries(deps: Deps, account: Account, sid: str) -> http_base.Reply:
    with _readonly_db(deps) as db:
        _owned_session(db, account, sid)
        iq_chat._require_connector_access(db, deps.chat_deps, sid, account.id)
        rows = db.execute(
            "SELECT id, tool, tool_name, label, outcome, notice_kind, shown, at "
            "FROM outbound_log WHERE session_id = ? ORDER BY id",
            (sid,),
        ).fetchall()
    queries = [
        {
            "id": r["id"],
            "tool": r["tool"],
            "toolName": r["tool_name"],
            "label": r["label"],
            "outcome": r["outcome"],
            "noticeKind": r["notice_kind"],
            "shown": r["shown"],
            "at": r["at"],
        }
        for r in rows
    ]
    return http_base.Reply(200, {"queries": queries})


def _list_drafts(deps: Deps, account: Account, sid: str) -> http_base.Reply:
    with _readonly_db(deps) as db:
        _owned_session(db, account, sid)
        iq_chat._require_connector_access(db, deps.chat_deps, sid, account.id)
        rows = db.execute(
            "SELECT id, name, sha256, label, origin, replaces, made_at "
            "FROM drafts WHERE session_id = ? ORDER BY id",
            (sid,),
        ).fetchall()
    drafts = [
        {
            "id": r["id"],
            "name": r["name"],
            "sha256": r["sha256"],
            "label": r["label"],
            "origin": r["origin"],
            "replaces": r["replaces"],
            "madeAt": r["made_at"],
        }
        for r in rows
    ]
    return http_base.Reply(200, {"drafts": drafts})


def _list_mcp_servers(deps: Deps) -> http_base.Reply:
    with _readonly_db(deps) as db:
        servers = mcp_servers.approved(db)
    return http_base.Reply(200, {"servers": [_server_row(server) for server in servers]})


def _new_server(body: dict[str, object]) -> mcp_servers.NewServer:
    if body.keys() != {"name", "url", "label"}:
        raise _error("invalid_request")
    name, url, label = body["name"], body["url"], body["label"]
    if not isinstance(name, str):
        raise _error("bad_name")
    if not isinstance(url, str):
        raise _error("bad_url")
    if not isinstance(label, str):
        raise _error("bad_label")
    return mcp_servers.NewServer(name=name, url=url, label=label)


def _approve_mcp_server(
    handler: http_base.Handler, deps: Deps, account: Account
) -> http_base.Reply:
    new = _new_server(_read_json(handler))
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            created = mcp_servers.approve(db, account, new, now=deps.clock())
    except mcp_servers.Forbidden:
        raise _error("forbidden") from None
    except mcp_servers.Refused as error:
        raise _error(error.code) from None
    return http_base.Reply(201, _server_row(created))


def _remove_mcp_server(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    body = _read_json(handler)
    if set(body) - {"rev", "reason"}:
        raise _error("invalid_request")
    rev = _revision_field(body.get("rev"))
    raw_reason = body.get("reason")
    if not isinstance(raw_reason, str):
        raise _error("reason_required")
    server_id = _positive_id(raw_id)
    change = mcp_servers.Removal(rev=rev, reason=raw_reason)
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            removed = mcp_servers.remove(db, server_id, account, change, now=deps.clock())
    except mcp_servers.Forbidden:
        raise _error("forbidden") from None
    except mcp_servers.Missing:
        raise _error("not_found") from None
    except mcp_servers.Refused as error:
        raise _error(error.code) from None
    except mcp_servers.RevisionConflict as error:
        raise _conflict_reply(error.server_id, error.rev, error.state) from None
    return http_base.Reply(200, _server_row(removed))


def _dispatch_memory(
    handler: http_base.Handler, path: str, deps: Deps, account: Account
) -> http_base.Reply:
    if path == "/memory":
        if handler.command == "GET":
            return _list_memory(deps, account)
        if handler.command == "POST":
            return _create_memory(handler, deps, account)
        raise _method_not_allowed("GET, POST")
    if match := _MEMORY_REMOVE.fullmatch(path):
        if handler.command not in ("POST", "DELETE"):
            raise _method_not_allowed("POST, DELETE")
        return _remove_memory(handler, deps, account, match[1])
    if match := _MEMORY_ID.fullmatch(path):
        if handler.command in ("PATCH", "PUT"):
            return _edit_memory(handler, deps, account, match[1])
        if handler.command == "DELETE":
            return _remove_memory(handler, deps, account, match[1])
        raise _method_not_allowed("PATCH, PUT, DELETE")
    raise _error("not_found")


def _dispatch_mcp(
    handler: http_base.Handler, path: str, deps: Deps, account: Account
) -> http_base.Reply:
    if path == "/admin/mcp-servers":
        if handler.command == "GET":
            return _list_mcp_servers(deps)
        if handler.command == "POST":
            return _approve_mcp_server(handler, deps, account)
        raise _method_not_allowed("GET, POST")
    if match := _MCP_REMOVE.fullmatch(path):
        if handler.command != "POST":
            raise _method_not_allowed("POST")
        return _remove_mcp_server(handler, deps, account, match[1])
    raise _error("not_found")


def _fork_request(sid: str, raw: bytes | None) -> iq_forks.ForkRequest:
    if raw is None:
        raise _error("invalid_request")
    try:
        body: object = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json_object)
    except (ValueError, RecursionError):
        raise _error("invalid_request") from None
    if isinstance(body, dict) and len(body) == 2:
        match body:
            case {"kind": ("edit" | "regenerate") as kind, "sourceMessageId": int(mid)}:
                return iq_forks.ForkRequest(sid, kind, source_message_id=mid)
            case {"kind": "branch", "afterEventId": str(event)}:
                return iq_forks.ForkRequest(sid, "branch", after_event_id=event)
    raise _error("invalid_request")


def _post_fork(
    handler: http_base.Handler, deps: Deps, account: Account, sid: str
) -> http_base.Reply:
    iq_chat._require_admin(account)
    if handler.command != "POST":
        raise _method_not_allowed("POST")
    try:
        gates.require("fork")
    except gates.Off:
        raise http_base.Reply(
            409, {"error": "feature_off", "message": "Chat forks are switched off."}
        ) from None
    req = _fork_request(sid, iq_chat._read_write_body(handler))
    account = iq_chat._live_account(handler, deps.chat_deps, account)
    iq_chat._require_admin(account)

    def check_access(db: sqlite3.Connection) -> None:
        try:
            iq_chat._require_connector_access(
                db, deps.chat_deps, sid, account.id, "model_processing"
            )
        except iq_chat._ConnectorRefusal as refusal:
            raise iq_forks.ForkAccessRefused(refusal) from None

    try:
        iq_forks.validate_request(req)
        with deps.chats.read() as db:
            found = _owned_session(db, account, sid)
            check_access(db)
            iq_chat._require_model(deps.chat_deps, found.model)
            if deps.chat_deps.runner.unproven_history(db, found):
                raise iq_chat._error("library_unavailable")
        iq_selections.allow_send(deps.chat_deps, account.id)
        fork_deps = replace(deps.forks, check_access=check_access)
        rec = iq_forks.fork(fork_deps, account, req, now=deps.clock())
    except chat.Missing:
        raise _error("not_found") from None
    except iq_forks.ForkAccessRefused as error:
        raise error.refusal from None
    except iq_forks.ForkError as error:
        if error.code == "closed":
            raise iq_chat._error("session_closed") from None
        raise _error("invalid_request" if error.code == "bad_ask" else error.code) from None
    return http_base.Reply(
        201,
        {
            "id": rec.id,
            "sourceSessionId": rec.source_session_id,
            "targetSessionId": rec.target_session_id,
            "kind": rec.kind,
            "state": rec.state,
            "label": rec.source_label,
        },
    )


def _poll_queue(db: sqlite3.Connection, sid: str, leaf: str | None) -> http_base.Reply:
    if leaf is None:
        return http_base.Reply(200, queue.list_payload(db, sid))
    receipt = queue.refused_receipt(db, sid, _positive_id(leaf))
    if receipt is None:
        raise _error("not_found")
    return http_base.Reply(200, receipt)


def _dispatch(
    handler: http_base.Handler, url: SplitResult, deps: Deps, account: Account
) -> http_base.Reply:
    path = url.path.removeprefix(iq.PREFIX)
    if match := _QUEUE_ROUTE.fullmatch(path):
        sid = match[1]
        with deps.chats.read() as db:
            _queue_session(db, account, sid)
            if handler.command == "GET":
                iq_chat._require_connector_access(db, deps.chat_deps, sid, account.id)
                return _poll_queue(db, sid, match[2])
        return _mutate_queue(handler, deps, account, sid, match[2])
    if url.path == _MEMORY_PREFIX or url.path.startswith(f"{_MEMORY_PREFIX}/"):
        return _dispatch_memory(handler, path, deps, account)
    if match := _SESSION_ROUTE.fullmatch(path):
        if match[2] == "fork":
            return _post_fork(handler, deps, account, match[1])
        if handler.command != "GET":
            raise _method_not_allowed("GET")
        return (
            _list_queries(deps, account, match[1])
            if match[2] == "queries"
            else _list_drafts(deps, account, match[1])
        )
    if _is_mcp_path(url.path):
        return _dispatch_mcp(handler, path, deps, account)
    raise _error("not_found")


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    deps: Deps | iq.Off | None,
    account: Account | None,
) -> http_base.Reply | None:
    """Route IQ slice 1b requests; return ``None`` outside 1b paths or with no account store."""
    if deps is None or not is_1b_path(url.path):
        return None
    if account is None or account.disabled:
        raise _error("unauthorized")
    mcp_path = _is_mcp_path(url.path)
    if mcp_path:
        try:
            gates.require("outside_mcp")
        except gates.Off:
            raise _error("feature_off") from None
    if isinstance(deps, iq.Off):
        body = iq._refusal("iq_unavailable")
        if account.profile_type == "admin":
            body["reason"] = deps.reason
        return http_base.Reply(409, body)
    if not iq_chat.may_open_iq(account) or (mcp_path and account.profile_type != "admin"):
        raise _error("forbidden")
    return _dispatch(handler, url, deps, account)
