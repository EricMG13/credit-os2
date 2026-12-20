"""HTTP routes for IQ research chat, budgets, and chat administration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Final
from urllib.parse import SplitResult

from deploy_workflow import http_base
from deploy_workflow.accounts.store import Account
from deploy_workflow.iq.chat import Waiters
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import Runner
from deploy_workflow.iq.runtime import Runtime
from deploy_workflow.iq.spend import Spend

from . import iq
from .iq_tools import ToolDeps

MAX_BODY = 64 * 1024
MAX_TEXT = 32_000
SYSTEM: Final[str] = (
    "You are IQ, a credit research assistant. Answer clearly from the supplied "
    "evidence and tools, citing sources, runs, and as-of dates when used."
)

CODES: Final[Mapping[str, tuple[int, str]]] = MappingProxyType(
    {
        "invalid_request": (400, "Invalid request."),
        "unknown_topic": (400, "Unknown topic."),
        "unmarked": (400, "The file needs a public or private mark."),
        "mark_lowered": (400, "A private file cannot be replaced by a public one."),
        "reason_required": (400, "Enter a plain-text reason between 1 and 500 characters."),
        "invalid_amount": (400, "Enter a valid decimal amount."),
        "invalid_settings": (400, "Enter valid cap and allowance integers."),
        "budget_below_one_hold": (400, "The budget is below one hold."),
        "stopped": (402, "Sending is stopped."),
        "forbidden": (403, "You do not have permission to do this."),
        "read_not_logged": (403, "Log a reason to read this chat."),
        "not_found": (404, "Not found."),
        "revision_conflict": (409, "This changed elsewhere."),
        "answer_running": (409, "An answer is running. Stop it to send another."),
        "label_would_rise": (
            409,
            (
                "Reading this will turn the chat private, and it cannot be made public again. "
                "You can start a separate chat instead."
            ),
        ),
        "model_unavailable": (409, "The selected model is not available."),
        "runtime_unavailable": (409, "The AI runtime is unavailable right now."),
        "session_closed": (409, "This chat is closed. Continue in a new chat."),
        "library_unavailable": (409, "The library cannot be read right now."),
        "iq_unavailable": (409, iq._MESSAGES["iq_unavailable"]),
        "will_not_fit": (413, "This chat is too long for its model. Continue in a new chat."),
    }
)

_EXTRA_CODES: Final[Mapping[str, tuple[int, str]]] = MappingProxyType(
    {
        "unauthorized": (401, "Sign in first."),
        "body_length_required": (411, "A request body needs Content-Length."),
        "body_too_large": (413, "A request body is at most 64 KiB."),
    }
)

_CHAT_SEGMENTS: Final[tuple[str, ...]] = (
    f"{iq.PREFIX}/sessions",
    f"{iq.PREFIX}/picker",
    f"{iq.PREFIX}/budget",
    f"{iq.PREFIX}/admin/stops",
    f"{iq.PREFIX}/admin/budgets",
    f"{iq.PREFIX}/admin/settings",
    f"{iq.PREFIX}/admin/holds",
)


@dataclass(frozen=True)
class Deps:
    """Dependencies wired into the IQ chat HTTP handler."""

    store: ChatStore
    spend: Spend
    runner: Runner
    runtime: Runtime
    waiters: Waiters
    tools: ToolDeps
    files: Path
    clock: Callable[[], datetime]


def _now() -> datetime:
    return datetime.now(UTC)


def _error(code: str) -> http_base.Reply:
    entry = CODES.get(code) or _EXTRA_CODES[code]
    return http_base.Reply(entry[0], {"error": code, "message": entry[1]})


def is_chat_path(path: str) -> bool:
    """Whether ``path`` targets an IQ chat, budget, picker, or chat-admin endpoint."""
    return any(path == segment or path.startswith(f"{segment}/") for segment in _CHAT_SEGMENTS)


def _check_write_body(handler: http_base.Handler) -> None:
    if handler.command not in ("POST", "PUT", "PATCH", "DELETE"):
        return
    if "Content-Length" not in handler.headers and "Transfer-Encoding" not in handler.headers:
        return
    try:
        handler.sized_body(MAX_BODY)
    except http_base.Reply as error:
        codes = {411: "body_length_required", 413: "body_too_large"}
        raise _error(codes.get(error.status, "invalid_request")) from None


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    deps: Deps | iq.Off | None,
    account: Account | None,
) -> http_base.Reply | None:
    """Route IQ chat requests; return ``None`` when the path or account store is absent."""
    if deps is None or not is_chat_path(url.path):
        return None
    if account is None or account.disabled:
        raise _error("unauthorized")
    if isinstance(deps, iq.Off):
        body = iq._refusal("iq_unavailable")
        if account.profile_type == "admin":
            body["reason"] = deps.reason
        return http_base.Reply(409, body)
    _check_write_body(handler)
    return _error("not_found")
