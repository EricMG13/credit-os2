"""HTTP routes for IQ slice 1b memory management and slice 1b HTTP core."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Final
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import install, memory, session_locks
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.outbound import Label

from . import iq

MAX_BODY = 64 * 1024
_MAX_SQLITE_INT = 2**63 - 1
_MEMORY_PREFIX = f"{iq.PREFIX}/memory"
_MEMORY_ID = re.compile(r"/memory/([^/]+)")
_MEMORY_REMOVE = re.compile(r"/memory/([^/]+)/remove")

CODES: Final[Mapping[str, tuple[int, str]]] = MappingProxyType(
    {
        "invalid_request": (400, "Invalid request."),
        "invalid_text": (400, "Enter a plain-text memory between 1 and 2,000 characters."),
        "label_lowered": (400, "A private memory cannot be lowered to public."),
        "unauthorized": (401, "Sign in first."),
        "forbidden": (403, "You do not have permission to do this."),
        "not_found": (404, "Not found."),
        "method_not_allowed": (405, "Method not allowed."),
        "iq_unavailable": (409, iq._MESSAGES["iq_unavailable"]),
        "revision_conflict": (409, "This changed elsewhere."),
        "feature_off": (409, "Outside MCP is switched off."),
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


def is_1b_path(path: str) -> bool:
    """Whether ``path`` targets an IQ slice 1b endpoint."""
    return path == _MEMORY_PREFIX or path.startswith(f"{_MEMORY_PREFIX}/")


def _error(code: str) -> http_base.Reply:
    status, message = CODES[code]
    return http_base.Reply(status, {"error": code, "message": message})


def _method_not_allowed(allow: str) -> http_base.Reply:
    status, message = CODES["method_not_allowed"]
    return http_base.Reply(
        status, {"error": "method_not_allowed", "message": message}, {"Allow": allow}
    )


def _conflict_reply(error: memory.RevisionConflict) -> http_base.Reply:
    current = {"id": error.memory_id, "rev": error.rev, "state": error.state}
    status, message = CODES["revision_conflict"]
    return http_base.Reply(
        status, {"error": "revision_conflict", "message": message, "current": current}
    )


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


def _memory_id(raw_id: str) -> int:
    if 1 <= len(raw_id) <= 19 and raw_id.isascii() and raw_id.isdecimal():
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


def _list_memory(deps: Deps, account: Account) -> http_base.Reply:
    with install.connect(deps.accounts / iq_store.FILE, "ro") as db:
        db.execute("BEGIN")
        try:
            rows = memory.listing(db, account.id)
        finally:
            if db.in_transaction:
                db.execute("ROLLBACK")
    return http_base.Reply(
        200,
        {
            "rows": [_memory_row(row) for row in rows],
            "privatePartExists": any(row.label == "private" for row in rows),
        },
    )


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
    memory_id = _memory_id(raw_id)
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
        raise _conflict_reply(error) from None
    return http_base.Reply(200, _memory_row(updated))


def _remove_memory(
    handler: http_base.Handler, deps: Deps, account: Account, raw_id: str
) -> http_base.Reply:
    body = _read_json(handler)
    rev = _revision_field(body.get("rev"))
    memory_id = _memory_id(raw_id)
    writer = memory.PageWriter(account.id)
    try:
        with install.connect(deps.accounts / iq_store.FILE) as db:
            removed = memory.remove(db, memory_id, writer, rev=rev, now=deps.clock())
    except memory.Missing:
        raise _error("not_found") from None
    except memory.RevisionConflict as error:
        raise _conflict_reply(error) from None
    return http_base.Reply(200, _memory_row(removed))


def _dispatch(
    handler: http_base.Handler, url: SplitResult, deps: Deps, account: Account
) -> http_base.Reply:
    path = url.path.removeprefix(iq.PREFIX)
    if path == "/memory":
        if handler.command != "GET":
            raise _method_not_allowed("GET")
        return _list_memory(deps, account)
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
    if isinstance(deps, iq.Off):
        body = iq._refusal("iq_unavailable")
        if account.profile_type == "admin":
            body["reason"] = deps.reason
        return http_base.Reply(409, body)
    if account.profile_type != "admin":
        raise _error("forbidden")
    return _dispatch(handler, url, deps, account)
