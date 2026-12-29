"""HTTP routes for IQ research chat, budgets, and chat administration."""

from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import sys
from collections import defaultdict
from collections.abc import Callable, Container, Mapping, Sequence
from concurrent.futures import Future
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from hashlib import sha256
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Literal, NamedTuple, cast
from urllib.parse import SplitResult, parse_qs, unquote

from deploy_workflow import http_base
from deploy_workflow.accounts import screens as screens_store
from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.store import Account
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    chat,
    connector_observations,
    event_serializer,
    file_classifier,
    files,
    forks,
    gates,
    holds,
    inputs,
    memory,
    notes,
    outbound_policy,
    private_warning,
    queue,
    skill_prompts,
    skills_catalog,
    thesis,
    topic_keys,
    turn_prepare,
    typed_results,
    workbench_schema,
)
from deploy_workflow.iq.chat import Session, Waiters
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.connectors import ConnectorRights
from deploy_workflow.iq.runner import Runner
from deploy_workflow.iq.runtime import (
    Runtime,
    RuntimeDied,
    RuntimeUnavailable,
    Seat,
    SeatUnavailable,
)
from deploy_workflow.iq.selections import SelectionError
from deploy_workflow.iq.spend import (
    BudgetState,
    BudgetTooLow,
    LabelWouldRise,
    NoSummary,
    Refused,
    Sent,
    Spend,
    SummaryRefused,
    month_of,
)
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
    issuer_grant_key,
    read_authority,
)
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.publications import ResearchNoteDto

from . import admission, auth_gate, iq, iq_selections, iq_tools, iq_topics, market, sources
from .iq_tools import ToolDeps

MAX_BODY = 64 * 1024
MAX_TEXT = 32_000
SYSTEM: Final[str] = (
    "You are IQ, a credit research assistant. Answer ordinary questions directly without "
    "requiring a workflow or a formal report. For formal credit analysis, lead with the bottom "
    "line, then give key findings, contrary evidence and what would change the view, and "
    "limitations in that order. "
    "Ground claims in available tool evidence and cite the source, run, and as-of date where used. "
    "Preserve exact reported figures, periods, units, and currencies. Keep missing values "
    "distinct from zero and state evidence gaps explicitly. Never disclose IQ spending or costs."
)
_LOG = logging.getLogger(__name__)
_SEAT_CHECK_S = 10.0
_PICKER_LIMIT = 20
_SESSION_PREVIEW_LEN = 120
_UNLINKED_ISSUER_MARKER = "\n\nSelected issuer (no retained run): "
_ATTACH_COMMAND = re.compile(r"/attach(?= |\n|$)")
_OPERATION_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_ISSUER_WORD = re.compile(r"[^\W_]+")
_GENERIC_ISSUER_WORDS = frozenset(
    {
        "affect",
        "all",
        "american",
        "and",
        "are",
        "asset",
        "bank",
        "bond",
        "can",
        "capital",
        "check",
        "co",
        "communications",
        "company",
        "compare",
        "consumer",
        "corp",
        "corporation",
        "covenant",
        "covenants",
        "credit",
        "debt",
        "energy",
        "estate",
        "example",
        "financial",
        "first",
        "foods",
        "for",
        "from",
        "fund",
        "global",
        "group",
        "health",
        "healthcare",
        "holdings",
        "inc",
        "industrial",
        "industries",
        "international",
        "is",
        "leverage",
        "llc",
        "loan",
        "ltd",
        "management",
        "materials",
        "media",
        "new",
        "of",
        "packaging",
        "partners",
        "plc",
        "power",
        "prices",
        "rating",
        "ratings",
        "real",
        "resources",
        "retail",
        "services",
        "solutions",
        "spreads",
        "systems",
        "technologies",
        "the",
        "their",
        "this",
        "trust",
        "united",
        "us",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "with",
        "yield",
    }
)
_QUESTION_WORDS = frozenset(
    {
        "an",
        "as",
        "at",
        "be",
        "by",
        "do",
        "go",
        "how",
        "if",
        "in",
        "is",
        "it",
        "me",
        "my",
        "no",
        "of",
        "on",
        "or",
        "per",
        "so",
        "to",
        "up",
        "us",
        "was",
        "we",
    }
)
_FILE_WEB_LOCKS: Final = MappingProxyType(
    {
        "mnpi_marker_hit": "Web search is locked because an attachment contains an MNPI marker.",
        "file_scan_incomplete": "Web search is locked because a file scan was incomplete.",
        "file_scan_unreadable": "Web search is locked because a file scan could not be read.",
        "attachment_scan_not_recorded": "Web search is locked because an attachment has no scan.",
        "policy_unreadable": (
            "Web search is locked because the attachment policy could not be verified."
        ),
    }
)
# SQLite's default trim only removes spaces. Match Python's preview splitting.
_PREVIEW_WHITESPACE = (
    "\t\n\v\f\r\x1c\x1d\x1e\x1f \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004"
    "\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000"
)
_EVENTS_LIMIT = 500
_TOOL_EVENTS_LIMIT = 200
_MAX_EVENT_WAIT_S = 25
_MAX_EVENT_AFTER = (1 << 63) - 1
_MAX_ENCODED_NAME = 4096
_FILE_CHUNK = 64 * 1024
_BAD_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")
_DIGITS = re.compile(r"[0-9]+")
_POSITIVE_ID = re.compile(r"[1-9][0-9]{0,18}", re.ASCII)
_LIMIT_USD = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,2})?", re.ASCII)
_PERCENT = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.[0-9]{1,2})?", re.ASCII)
_SESSION_ID = re.compile(r"[0-9a-f]{32}")
_SESSION_ROUTE = re.compile(r"/sessions/([^/]+)")
_SESSION_READ_ROUTE = re.compile(r"/sessions/([^/]+)/read")
_SESSION_MESSAGES_ROUTE = re.compile(r"/sessions/([^/]+)/messages")
_SESSION_EVENTS_ROUTE = re.compile(r"/sessions/([^/]+)/events")
_SESSION_TOOL_EVENTS_ROUTE = re.compile(r"/sessions/([^/]+)/tool-events")
_SESSION_STOP_ROUTE = re.compile(r"/sessions/([^/]+)/stop")
_SESSION_FILES_ROUTE = re.compile(r"/sessions/([^/]+)/files")
_SESSION_CONTINUE_ROUTE = re.compile(r"/sessions/([^/]+)/continue")
_ADMIN_STOP_CLEAR_ROUTE = re.compile(r"/admin/stops/([^/]+)/clear")
_ADMIN_BUDGET_ROUTE = re.compile(r"/admin/budgets/([^/]+)")
_ADMIN_HOLD_SETTLE_ROUTE = re.compile(r"/admin/holds/([^/]+)/settle")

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
        "retention_not_permitted": (422, "This source cannot be retained."),
        "model_processing_not_permitted": (422, "This source cannot be sent to a model."),
        "export_not_permitted": (422, "This source cannot be exported."),
    }
)

_EXTRA_CODES: Final[Mapping[str, tuple[int, str]]] = MappingProxyType(
    {
        "attachment_not_found": (400, "Select one current attachment from this chat."),
        "unauthorized": (401, "Sign in first."),
        "body_length_required": (411, "A request body needs Content-Length."),
        "body_too_large": (413, "A request body is at most 64 KiB."),
        "file_too_large": (413, "A file is at most 10 MiB."),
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

Operation = Literal["read", "write", "admin_read"]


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
    desk: market.Desk | None = None
    signal_root: Path | None = None
    web_search_enabled: Callable[[], bool] | None = None
    host_private_dir: Path | None = None
    shared_catalog_dir: Path | None = None
    screens: screens_store.Store | None = None
    luna_only: bool = True

    def __post_init__(self) -> None:
        if self.host_private_dir is not None:
            with self.store.read() as db:
                if _connector_host_marked(db):
                    return
            schema = """CREATE TABLE IF NOT EXISTS schema_meta
                        (key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID"""
            sql = "INSERT OR IGNORE INTO schema_meta (key, value) VALUES (?, ?)"
            with self.store.write() as db:
                db.execute(schema)
                db.execute(sql, ("connector_host_required", "1"))

    def web_search_available(self) -> bool:
        return (
            self.web_search_enabled is not None
            and any(tool.name == "web_search" for tool in self.runner.tools)
            and self.web_search_enabled()
        )


def _now() -> datetime:
    return datetime.now(UTC)


class _ConnectorRefusal(http_base.Reply):
    """A live rights denial whose response must not become a queue receipt."""


def _error(code: str, reply_type: type[http_base.Reply] = http_base.Reply) -> http_base.Reply:
    entry = CODES.get(code) or _EXTRA_CODES[code]
    return reply_type(entry[0], {"error": code, "message": entry[1]})


def _connector_host_marked(db: sqlite3.Connection, *, pins: bool = False) -> bool:
    markers = ("connector_host_required", "connector_pins_required:*" if pins else None)
    queries = (
        ("schema_meta", "SELECT 1 FROM schema_meta WHERE key = ? OR key GLOB ? LIMIT 1"),
        ("meta", "SELECT 1 FROM meta WHERE key = ? OR key GLOB ? LIMIT 1"),
    )
    return any(
        workbench_schema.has_table(db, table) and db.execute(query, markers).fetchone() is not None
        for table, query in queries
    )


def _missing_required_pins(
    db: sqlite3.Connection, host: sqlite3.Connection, notes: tuple[int, ...]
) -> bool:
    if not workbench_schema.has_table(db, "meta"):
        return False
    installed = workbench_schema.has_table(host, "note_connector_pins")
    for note_id in notes:
        row = db.execute(
            "SELECT value FROM meta WHERE key = ?", (f"connector_pins_required:{note_id}",)
        ).fetchone()
        if not row or not row[0]:
            continue
        if not installed:
            return True
        pins = {
            version
            for (version,) in host.execute(
                "SELECT observation_version FROM note_connector_pins WHERE note_id = ?", (note_id,)
            )
        }
        try:
            required = None if row[0] == "1" else json.loads(row[0])
            if not pins or (
                required is not None
                and (not isinstance(required, list) or not pins.issuperset(required))
            ):
                return True
        except (ValueError, TypeError):
            return True
    return False


def _connector_rights(
    db: sqlite3.Connection, deps: Deps, target: str | int, actor: int
) -> ConnectorRights:
    allow_all = ConnectorRights(display=True, retention=True, model_processing=True, export=True)
    try:
        linked = (
            (target,)
            if isinstance(target, int)
            else connector_observations.resolve_session_pinned_note_ids(db, target)
        )
        if not linked:
            return allow_all
        if deps.host_private_dir is None:
            blocked = AUTHORITY_ENV in os.environ or _connector_host_marked(db, pins=True)
            return ConnectorRights() if blocked else allow_all
        layout_root = deps.tools.layout.root
        host_db = open_host_private(deps.host_private_dir, shared_root=layout_root, read_only=True)
        with closing(host_db) as host:
            if _missing_required_pins(db, host, linked):
                return ConnectorRights()
            now = deps.clock()
            outside = iq_tools.authority_outside(deps.tools)
            authority = partial(read_authority, clock=lambda: now, outside=outside)
            if isinstance(target, int):
                result = connector_observations.evaluate_note_connector_rights(
                    host, target, actor_id=actor, authority=authority, now=now
                )
            else:
                result = connector_observations.evaluate_session_connector_rights(
                    db, host, target, actor_id=actor, authority=authority, now=now
                )
            return result
    except (OSError, StoreError, sqlite3.Error) as error:
        _LOG.warning("IQ connector rights unavailable (%s).", type(error).__name__)
        return ConnectorRights()


def _require_connector_access(
    db: sqlite3.Connection,
    deps: Deps,
    target: str | int,
    actor: int,
    use: Literal["read", "write", "model_processing", "export"] = "read",
) -> None:
    rights = _connector_rights(db, deps, target, actor)
    if not rights.display or (use in ("read", "export") and not rights.retention):
        raise _error("not_found", _ConnectorRefusal)
    if not rights.retention:
        raise _error("retention_not_permitted", _ConnectorRefusal)
    if use in ("model_processing", "export") and not getattr(rights, use):
        raise _error(f"{use}_not_permitted", _ConnectorRefusal)


def _connector_visible(
    db: sqlite3.Connection, deps: Deps, sid: str, actor: int, *, processing: bool = False
) -> bool:
    rights = _connector_rights(db, deps, sid, actor)
    return rights.display and rights.retention and (not processing or rights.model_processing)


def is_chat_path(path: str) -> bool:
    """Whether ``path`` targets an IQ chat, budget, picker, or chat-admin endpoint."""
    return (
        path.startswith(iq.PREFIX) and path.removeprefix(iq.PREFIX) in iq_selections.ROUTES
    ) or any(path == segment or path.startswith(f"{segment}/") for segment in _CHAT_SEGMENTS)


def may_open_iq(account: Account) -> bool:
    """Whether ``account`` may open IQ (D1004: Admin only until slice 6)."""
    return account.profile_type == "admin"


def _access(
    db: sqlite3.Connection, account: Account, session_id: str, operation: Operation
) -> Session:
    if not _SESSION_ID.fullmatch(session_id):
        raise _error("not_found")
    if not may_open_iq(account) or not forks.is_offered(db, session_id):
        raise _error("not_found")
    try:
        found = chat.session(db, session_id)
    except chat.Missing:
        raise _error("not_found") from None
    if found.owner_id == account.id:
        if operation == "admin_read":
            raise _error("forbidden")
        return found
    if account.profile_type != "admin":
        raise _error("not_found")
    if operation == "read":
        raise _error("read_not_logged")
    if operation == "admin_read":
        return found
    raise _error("forbidden")


def _accounts_ro(accounts_dir: Path) -> tuple[Account, ...]:
    if not accounts_dir.is_absolute() or accounts_dir.is_symlink():
        raise account_store.StoreError("invalid account store folder")
    db_path = accounts_dir / "accounts.db"
    if db_path.is_symlink() or not db_path.is_file():
        raise account_store.StoreError("missing account store")
    if account_store._IS_WINDOWS:
        account_store._check_windows_folder(accounts_dir)
    else:
        checks = ((accounts_dir, "the account store's folder"), (db_path, "the account store"))
        for target, label in checks:
            account_store._check_private(target, label)
            if sys.platform.startswith("linux"):
                account_store._check_no_acl(target, label)
    with closing(sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True, timeout=30)) as db:
        db.row_factory = sqlite3.Row

        def _verify() -> None:
            account_store._check_made_here(db, db_path)
            if account_store._made_by(db)[0] < len(account_store.MIGRATIONS):
                raise account_store.StoreError(f"the account store {db_path} is not migrated")

        account_store._retry_locked(_verify)
        return tuple(account_store.list_accounts(db))


def _display_name(account: Account) -> str:
    return account_store.effective_analyst_name(account) or account.display_name


def _account_names_ro(accounts_dir: Path) -> dict[int, str]:
    return {p.id: _display_name(p) for p in _accounts_ro(accounts_dir)}


def _message_reply(
    message: chat.Message,
    metadata: tuple[list[str], bool, str | None] | None = None,
    *,
    view: event_serializer.SessionEntitlementView | None = None,
) -> dict[str, object]:
    if message.cause == chat.REFUSED_CAUSE:
        return {"id": message.id, "state": "refused", "message": chat.REFUSAL_MESSAGE}
    reply: dict[str, object] = {
        "id": message.id,
        "seq": message.seq,
        "role": message.role,
        "kind": message.kind,
        "body": message.body,
        "state": message.state,
        "cause": message.cause,
        "draft": message.state in chat.RUNNING,
        "cites": [
            {"source": c.source, "run": c.run, "asOf": c.as_of, "fileId": c.file_id}
            for c in message.cites
        ],
        "pins": [
            {"key": p.key, "run": p.run, "digest": p.digest, "label": p.label} for p in message.pins
        ],
        "flags": list(message.flags),
    }
    if metadata is not None and message.role == "assistant":
        reply["skillIds"], reply["isChainStep"], reply["skillTopicId"] = metadata
    if view is not None:
        if message.id in view.withheld_message_ids:
            reply.update(
                body="Unavailable", cites=[], pins=[], flags=[], skillTopicId=None, withheld=True
            )
        if (projected := view.by_message_id.get(message.id)) is not None:
            reply["typedResult"] = projected
            if (siblings := view.all_by_message_id.get(message.id)) is not None:
                reply["typedResults"] = siblings
    return reply


def _budget_payload(budget: BudgetState) -> dict[str, object]:
    return {
        "percent": budget.percent,
        "state": budget.state,
        "cause": budget.cause,
        "since": budget.since,
        "remedy": budget.remedy,
    }


def _tool_event_items(rows: Sequence[sqlite3.Row]) -> list[dict[str, object]]:
    return [
        {
            "id": int(row["id"]),
            "messageId": int(row["message_id"]),
            "seqKey": str(row["seq_key"]),
            "toolName": str(row["tool_name"]),
            "phase": str(row["phase"]),
            "outcome": row["outcome"],
            "at": str(row["at"]),
        }
        for row in rows
    ]


def _session_tool_events(db: sqlite3.Connection, sid: str) -> list[dict[str, object]]:
    if not workbench_schema.has_workbench_tables(db):
        return []
    rows = db.execute(
        """SELECT id, message_id, seq_key, tool_name, phase, outcome, at FROM (
               SELECT id, message_id, seq_key, tool_name, phase, outcome, at FROM tool_events
               WHERE session_id = ? ORDER BY id DESC LIMIT ?
           ) ORDER BY id ASC""",
        (sid, _TOOL_EVENTS_LIMIT),
    ).fetchall()
    return _tool_event_items(rows)


def _session_idea_id(db: sqlite3.Connection, session_id: str) -> int | None:
    row = db.execute("SELECT idea_id FROM sessions WHERE id = ?", (session_id,)).fetchone()
    return cast("int | None", row[0]) if row is not None else None


def web_lock_reason(db: sqlite3.Connection, session_id: str) -> str | None:
    """Use the host outbound policy for the current session and its attachments."""
    return outbound_policy.policy_for(db, session_id).deny_reason


def _web_lock_payload(db: sqlite3.Connection, session_id: str) -> dict[str, object]:
    reason = web_lock_reason(db, session_id)
    # Keep the established private-chat indicator for legacy standalone attachments.
    if reason == "attachment_scan_not_recorded" and chat.session(db, session_id).label == "private":
        reason = "private_session"
    return {"webLocked": reason is not None, "webLockReason": reason}


def _retained_scope(db: sqlite3.Connection, session_id: str) -> set[int]:
    return {
        row[0]
        for row in db.execute(
            "SELECT m.id FROM messages m JOIN meta "
            "ON meta.key = 'chat_turn_retained_scope:' || m.id "
            "WHERE m.session_id = ? AND meta.value = 'true' AND m.cause IS NOT ?",
            (session_id, chat.REFUSED_CAUSE),
        )
    }


def _session_reply(
    db: sqlite3.Connection,
    s: Session,
    deps: Deps,
    now: datetime,
    *,
    reader: int | None = None,
) -> dict[str, object]:
    owner = reader is None
    view = event_serializer.session_entitlement_view(
        db,
        s.id,
        entitled_issuers=_result_entitlements(
            db, deps, s.owner_id if reader is None else reader, session_id=s.id
        ),
        admitted_issuers=_result_admission(db, deps, s.id),
    )
    budget = deps.spend.state(db, s.owner_id, now=now)
    metadata = turn_prepare.owner_metadata(db, s.id) if owner else {}
    pins = frozenset(deps.runner.readable_pins(db, s, actor=reader))
    messages = chat.transcript(db, s.id)
    retained = _retained_scope(db, s.id)
    folders = (
        iq_tools.eligible_run_folders(deps.tools, s.owner_id if reader is None else reader)
        if any(m.cites for m in messages)
        else frozenset()
    )
    payload: dict[str, object] = {
        "id": s.id,
        "label": s.label,
        "state": s.state,
        "rev": s.rev,
        "lastSeq": chat.last_seq(db, s.id),
        "messages": [
            _message_reply(
                replace(
                    m,
                    pins=tuple(pin for pin in m.pins if pin in pins),
                    cites=tuple(c for c in m.cites if c.run is None or c.run in folders),
                ),
                metadata.get(m.id) or (([], False, None) if owner else None),
                view=view,
            )
            | ({"retainedHistoryScope": True} if m.id in retained else {})
            for m in messages
            if not (m.role == "analyst" and m.cause == chat.REFUSED_CAUSE)
        ],
        "files": [
            {"id": f.id, "name": f.name, "mark": f.mark, "state": f.state}
            for f in files.files_of(db, s.id)
        ],
        "budget": _budget_payload(budget),
    }
    if retained:
        payload["retainedHistoryScope"] = True
    if view.pending_results:
        payload["pendingResults"] = view.pending_results
    if view.has_withholding:
        payload["withheld"] = True
    if owner or view.has_withholding:
        payload["title"] = event_serializer.redact_title_if_withheld(
            db,
            s.id,
            workbench_schema.get_title(db, s.id),
            has_withheld_results=view.has_withholding,
        )
        if (view.by_message_id or view.pending_results or view.has_withholding) and (
            source := event_serializer.title_source(db, s.id)
        ) is not None:
            payload["titleSource"] = source
    if owner:
        desk_history = _has_desk_history(db, s.id)
        if desk_history != _has_non_refused_messages(messages):
            payload["deskHistory"] = desk_history
        idea_id = _session_idea_id(db, s.id)
        note = notes._note(db, idea_id) if idea_id is not None and _has_notes(db) else None
        payload.update(
            {"ideaId": idea_id, "cosDefault": note.cos_default if note is not None else True}
        )
        payload.update(_web_lock_payload(db, s.id))
        payload["toolEvents"] = [
            item
            for item in _session_tool_events(db, s.id)
            if item["messageId"] not in view.withheld_message_ids
        ]
        payload["memoryNotice"] = memory.notice_ro(db, s.owner_id, s.label)
        payload["queued"] = queue.list_payload(db, s.id)
        payload["capabilities"] = {
            "fork": gates.enabled("fork"),
            "memory": True,
            "queue": True,
            "webSearch": deps.web_search_available(),
        }
        reads = chat.admin_reads(db, s.id)
        names = _account_names_ro(deps.tools.accounts) if reads else {}
        payload["adminReads"] = [
            {
                "name": names.get(item.admin_id, f"Account {item.admin_id}"),
                "at": item.at,
                "reason": item.reason,
            }
            for item in reads
        ]
    return payload


def _read_write_body(handler: http_base.Handler) -> bytes | None:
    if handler.command not in ("POST", "PUT", "PATCH", "DELETE"):
        return None
    if "Content-Length" not in handler.headers and "Transfer-Encoding" not in handler.headers:
        return None
    try:
        return handler.sized_body(MAX_BODY)
    except http_base.Reply as error:
        codes = {411: "body_length_required", 413: "body_too_large"}
        raise _error(codes.get(error.status, "invalid_request")) from None


def _parse_json_object(raw: bytes | None) -> dict[str, object]:
    if raw is None:
        raise _error("invalid_request")
    try:
        body = http_base.json_value(raw)
    except http_base.Reply:
        raise _error("invalid_request") from None
    if not isinstance(body, dict):
        raise _error("invalid_request")
    return body


def _has_notes(db: sqlite3.Connection) -> bool:
    return workbench_schema.has_table(db, "research_notes")


def _requested_idea_id(body: Mapping[str, object]) -> int | None:
    idea_id: int | None = None
    for key in ("ideaId", "noteId"):
        value = body.get(key)
        if value is None:
            continue
        if (
            not isinstance(value, int)
            or isinstance(value, bool)
            or not 1 <= value <= _MAX_EVENT_AFTER
            or (idea_id is not None and idea_id != value)
        ):
            raise _error("invalid_request")
        idea_id = value
    return idea_id


def _owned_note(db: sqlite3.Connection, idea_id: int, owner_id: int) -> ResearchNoteDto:
    if not _has_notes(db):
        raise _error("iq_unavailable")
    try:
        note = notes._owned_note(db, idea_id, owner_id)
    except (LookupError, thesis.Forbidden):
        raise _error("not_found") from None
    if note.status not in ("draft", "in_review"):
        raise _error("session_closed")
    return note


def _post_sessions(deps: Deps, account: Account, raw: bytes | None) -> http_base.Reply:
    if not may_open_iq(account):
        raise _error("forbidden")
    idea_id = _requested_idea_id(_parse_json_object(raw)) if raw else None
    now = deps.clock()
    with deps.store.write() as db:
        budget = deps.spend.budget(db, account.id, month_of(now))
        model = budget[1] if budget is not None else holds.DEFAULT_MODEL
        base = deps.runner.base_bytes
        note = _owned_note(db, idea_id, account.id) if idea_id is not None else None
        if note is not None:
            _require_connector_access(db, deps, note.idea_id, account.id, "write")
        label = note.mnpi_label if note is not None else "public"
        created = chat.new_session(db, account.id, model, context_bytes=base, label=label, now=now)
        payload: dict[str, object] = {"id": created.id, "label": created.label, "rev": created.rev}
        if note is not None:
            db.execute("UPDATE sessions SET idea_id = ? WHERE id = ?", (note.idea_id, created.id))
            payload.update({"ideaId": note.idea_id, "cosDefault": note.cos_default})
            payload.update(_web_lock_payload(db, created.id))
    return http_base.Reply(201, payload)


def _get_sessions(deps: Deps, account: Account) -> http_base.Reply:
    if not may_open_iq(account):
        raise _error("forbidden")
    with deps.store.read() as db:
        has_forks = workbench_schema.has_table(db, "forks")
        entitled = _result_entitlements(db, deps, account.id, session_id=None)
        rows = db.execute(
            """SELECT s.id, s.label, s.state, s.rev, s.created_at,
                      COALESCE((SELECT MAX(created_at) FROM messages WHERE session_id = s.id),
                               s.created_at) AS updated_at,
                      m.id AS preview_id, m.body AS preview,
                      (SELECT COUNT(*) FROM messages WHERE session_id = s.id AND kind = 'turn')
                          AS message_count
               FROM sessions AS s LEFT JOIN messages m ON m.id = (
                       SELECT id FROM messages WHERE session_id = s.id AND kind = 'turn'
                       AND role IN ('analyst', 'assistant') AND state <> 'refused'
                       AND length(trim(body, ?)) > 0 ORDER BY seq DESC LIMIT 1)
               WHERE s.owner_id = ?
               ORDER BY updated_at DESC, s.created_at DESC, s.id""",
            (_PREVIEW_WHITESPACE, account.id),
        )
        admitted = _result_admission(db, deps, None)
        items = [
            _session_list_item(db, row, entitled, admitted)
            for row in rows
            if (not has_forks or forks.is_offered(db, row["id"]))
            and _connector_visible(db, deps, row["id"], account.id)
        ]
    return http_base.Reply(200, {"sessions": items})


def _session_list_item(
    db: sqlite3.Connection,
    row: sqlite3.Row,
    entitled: Container[str] | None,
    admitted: Container[str] | None = None,
) -> dict[str, object]:
    sid = row["id"]
    view = event_serializer.session_entitlement_view(
        db, sid, entitled_issuers=entitled, include_results=False, admitted_issuers=admitted
    )
    title = event_serializer.redact_title_if_withheld(
        db,
        sid,
        workbench_schema.get_title(db, sid),
        has_withheld_results=view.has_withholding,
    )
    body: str | None = row["preview"]
    if row["preview_id"] in view.withheld_message_ids:
        body = "Unavailable"
    preview = " ".join((body or "").split())[:_SESSION_PREVIEW_LEN].rstrip() or None
    item = {
        "id": row["id"],
        "label": row["label"],
        "state": row["state"],
        "rev": row["rev"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "title": title,
        "preview": preview,
        "messageCount": row["message_count"],
    }
    if view.has_withholding:
        item["withheld"] = True
    if (
        title is not None
        and workbench_schema.has_typed_result_tables(db)
        and db.execute(
            "SELECT 1 FROM typed_results WHERE session_id = ? LIMIT 1", (sid,)
        ).fetchone()
        is not None
        and (source := event_serializer.title_source(db, sid)) is not None
    ):
        item["titleSource"] = source
    return item


def _get_session(deps: Deps, account: Account, session_id: str) -> http_base.Reply:
    now = deps.clock()
    with deps.store.read() as db:
        _require_connector_access(db, deps, session_id, account.id)
        found = _access(db, account, session_id, "read")
        payload = _session_reply(db, found, deps, now)
    return http_base.Reply(200, payload)


def _patch_session(
    deps: Deps, account: Account, session_id: str, raw: bytes | None
) -> http_base.Reply:
    with deps.store.write() as db:
        found = _access(db, account, session_id, "write")
        _require_connector_access(db, deps, found.id, account.id, "write")
        if not workbench_schema.has_workbench_tables(db):
            raise _error("iq_unavailable")
        body = _parse_strict_json(raw, frozenset({"title"}))
        title = workbench_schema.validate_title(body.get("title"))
        if title is None:
            raise _error("invalid_request")
        if found.state != "open":
            raise _error("session_closed")
        workbench_schema.set_title(db, found.id, title, source="user", now=deps.clock())
    return http_base.Reply(200, {"id": found.id, "title": title})


def _post_session_read(
    deps: Deps, account: Account, session_id: str, raw: bytes | None
) -> http_base.Reply:
    with deps.store.read() as db:
        _require_connector_access(db, deps, session_id, account.id)
        _access(db, account, session_id, "admin_read")
    reason = iq._text(_parse_json_object(raw).get("reason"), 500)
    if reason is None:
        raise _error("reason_required")
    now = deps.clock()
    with deps.store.write() as db:
        _require_connector_access(db, deps, session_id, account.id)
        found = _access(db, account, session_id, "admin_read")
        chat.log_admin_read(db, account.id, found.id, reason, now=now)
        payload = _session_reply(db, found, deps, now, reader=account.id)
    return http_base.Reply(200, payload)


_SEND_ERRORS: Final[Mapping[type[Exception], str]] = MappingProxyType(
    {
        chat.Closed: "session_closed",
        chat.Running: "answer_running",
        LabelWouldRise: "label_would_rise",
        holds.ModelUnavailable: "model_unavailable",
    }
)


class _MessageBody(NamedTuple):
    rev: int
    text: str
    topic_ids: tuple[str, ...]
    accept_private: bool
    ack_warn: bool
    skill_ids: tuple[str, ...]
    cos_enabled: bool = True
    web_enabled: bool = False
    binding: turn_prepare.SelectionBinding = turn_prepare.SelectionBinding()
    queued: bool = False
    retain_history: bool = False
    operation_id: str | None = None


def _parse_operation_id(body: dict[str, object]) -> str | None:
    if "operationId" not in body:
        return None
    value = body["operationId"]
    if not isinstance(value, str) or not _OPERATION_ID.fullmatch(value):
        raise _error("invalid_request")
    return value


def _direct_skills(raw: object, topic_count: int) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(s, str) and s.strip() for s in raw):
        raise _error("invalid_request")
    if not raw:
        return ()
    if len(raw) == 1:
        try:
            skill = skills_catalog.get_skill(raw[0])
        except LookupError:
            raise _error("invalid_request") from None
        if skills_catalog.is_direct_send_eligible(skill):
            if skill.topic_scope == "one" and topic_count > 1:
                raise _error("invalid_request")
            return (skill.id,)
    message = "This skill requires a workflow plan or run draft."
    raise http_base.Reply(409, {"error": "skill_requires_workflow", "message": message})


def _parse_message_body(raw: bytes | None) -> _MessageBody:
    body = _parse_json_object(raw)
    if body.keys() - {
        "rev",
        "text",
        "topicIds",
        "acceptPrivate",
        "acknowledgePrivateWarning",
        "cosEnabled",
        "webEnabled",
        "retainHistory",
        "skillIds",
        "selectionRef",
        "selectionVersion",
        "starterHandle",
        "operationId",
        "model",
    }:
        raise iq_selections._error("invalid_request", "Check the selection")
    operation_id = _parse_operation_id(body)
    _check_body_model(body)
    rev, text = body.get("rev"), iq._text(body.get("text"), MAX_TEXT)
    accept_private = body.get("acceptPrivate", False)
    ack_warn = body.get("acknowledgePrivateWarning", False)
    cos_enabled, web_enabled = body.get("cosEnabled", True), body.get("webEnabled", False)
    retain_history = body.get("retainHistory", False)
    if (
        isinstance(rev, bool)
        or not isinstance(rev, int)
        or text is None
        or not isinstance(accept_private, bool)
        or not isinstance(ack_warn, bool)
    ):
        raise _error("invalid_request")
    raw_topics = body.get("topicIds", [])
    if not isinstance(raw_topics, list) or not all(isinstance(t, str) for t in raw_topics):
        raise _error("invalid_request")
    if not (
        isinstance(cos_enabled, bool)
        and isinstance(web_enabled, bool)
        and isinstance(retain_history, bool)
    ):
        raise _error("invalid_request")
    skill_ids = _direct_skills(body.get("skillIds", []), len(raw_topics))
    return _MessageBody(
        rev,
        text,
        tuple(raw_topics),
        accept_private,
        ack_warn,
        skill_ids,
        cos_enabled,
        web_enabled,
        iq_selections.wire(body),
        retain_history=retain_history,
        operation_id=operation_id,
    )


def read_publication(layout: Layout) -> dict[str, Any]:
    """Read the admitted library publication snapshot read-only."""
    if not admission.has_library_db(layout):
        raise _error("library_unavailable")
    try:
        with closing(library_store.open_db(layout.engine / "library", read_only=True)) as db:
            db.execute("BEGIN")
            return sources.db_publication(db, admission.admitted_filter(layout))
    except (library_store.LibraryStoreError, sqlite3.Error, OSError) as err:
        _LOG.warning("IQ publication unavailable (%s).", type(err).__name__)
        raise _error("library_unavailable") from None


def _bb_pick(tid: str, ctx: Any, cache: list[iq_topics.Membership]) -> tuple[str, ...]:
    try:
        kind, text = topic_keys.parse(tid)
    except (ValueError, topic_keys.TopicRefused):
        raise _error("unknown_topic") from None
    if not cache:
        pub = cast("iq_topics.Publication", read_publication(ctx[0]))
        cache.append(iq_topics.members(ctx[1], ctx[2], pub, ctx[3]))
    mem = cache[0]
    cat = mem.catalogue.sectors if kind == "sector" else mem.catalogue.industries
    if mem.status != "ready" or (tid not in mem.by_topic and text not in cat):
        raise _error("unknown_topic")
    return mem.by_topic.get(tid, ())


def _watchlist_pick(tid: str, wls: Sequence[dict[str, Any]]) -> dict[str, Any]:
    wl = next((w for w in wls if w.get("id") == tid.removeprefix("watchlist:")), None)
    if wl is None:
        raise http_base.Reply(
            400, {"error": "unknown_topic", "message": "Choose an available issuer"}
        )
    return wl


def _unlinked_name_pick(
    tid: str, sr: Path | None, groups: Mapping[str, inputs.Issuer], cache: list[frozenset[str]]
) -> None:
    if not cache:
        _, unlinked = iq_topics.read_signal_issuers(sr, groups)
        cache.append(frozenset(f"name:{i.name}" for i in unlinked))
    if tid not in cache[0]:
        raise _error("unknown_topic")


def _legacy_watchlist_pick(tid: str, tools: ToolDeps, acct_id: int, runs: Any) -> tuple[str, ...]:
    wls = iq_tools._active_watchlists(tools, acct_id) or ()
    wl = next((w for w in wls if w.get("id") == tid.removeprefix("watchlist:")), None)
    if wl is None:
        raise _error("unknown_topic")
    pmap = iq_tools._watchlist_index(runs, include_private=True)[0]
    hits = [h[0][0].key for i in wl["items"] if (h := pmap.get(i)) is not None and len(h) == 1]
    return tuple(dict.fromkeys(hits))


def _is_issuer_key(tid: str, groups: Mapping[str, inputs.Issuer]) -> bool:
    return tid in groups and tid != "market" and not tid.startswith("market:")


def _strict_context(
    tools: ToolDeps,
    acct_id: int,
    runs: Any,
    tids: Sequence[str],
    *,
    authority: Authority | None = None,
) -> tuple[dict[str, inputs.Issuer], list[dict[str, Any]]]:
    auth = authority or _read_issuer_authority(tools)
    try:
        groups = iq_topics.entitled_issuers(runs, acct_id, auth)
        has_watchlist = any(tid.startswith("watchlist:") for tid in tids)
        lists = iq_tools.neutral_lists(tools, acct_id, runs) if has_watchlist else []
    except AuthorityUnavailableError as error:
        _LOG.warning("IQ issuer authority unavailable (%s).", type(error).__name__)
        raise _error("library_unavailable") from None
    return groups, lists


def _resolve_strict_topics(
    tools: ToolDeps, acct: Account, sr: Path | None, runs: Any, tids: Sequence[str]
) -> tuple[tuple[str, ...], tuple[chat.Pin, ...], bool]:
    authority = _read_issuer_authority(tools)
    groups, lists = _strict_context(tools, acct.id, runs, tids, authority=authority)
    revoked = authority.revoked_issuers(acct.id)
    latest, bf = inputs.latest_runs(runs), {r.folder: r for r in runs}
    labels: dict[str, topic_keys.Label] = {
        r.key: r.label for r in iq_topics.resolve_names(tuple(groups), groups)
    }
    picks: list[topic_keys.Pick] = []
    mmap: dict[str, tuple[str, ...]] = {}
    provenance: dict[str, tuple[str, str, str | None]] = {}
    unlinked_box: list[frozenset[str]] = []
    unlinked_picks: list[str] = []
    for tid in dict.fromkeys(tids):
        if tid.startswith("watchlist:"):
            wl = _watchlist_pick(tid, lists)
            mmap[tid] = wl["issuerKeys"]
            for key in mmap[tid]:
                provenance.setdefault(key, ("watchlist", wl["id"], wl["revisionToken"]))
            is_priv = any(labels[k] != "public" for k in mmap[tid])
            picks.append(topic_keys.Pick("watchlist", tid, "private" if is_priv else "public"))
        elif _is_issuer_key(tid, groups):
            provenance[tid] = ("issuer", tid, None)
            picks.append(topic_keys.Pick("issuer", tid, labels[tid]))
        elif tid.startswith("name:") and issuer_grant_key(tid) not in revoked:
            _unlinked_name_pick(tid, sr, inputs.issuers(runs), unlinked_box)
            unlinked_picks.append(tid)
        else:
            raise _error("unknown_topic")
    exp = topic_keys.expand(picks, mmap, labels)
    pins = tuple(
        chat.Pin(k, (r := bf[latest[k]]).folder, r.digest, r.label, *provenance[k])
        for k in exp.issuers
    )
    return tuple(dict.fromkeys((*exp.issuers, *unlinked_picks))), pins, exp.label != "public"


def _resolve_legacy_topics(
    tools: ToolDeps,
    acct: Account,
    desk: market.Desk | None,
    sr: Path | None,
    tids_and_runs: tuple[Sequence[str], Any],
) -> tuple[tuple[str, ...], tuple[chat.Pin, ...], bool]:
    tids, runs = tids_and_runs
    groups, latest = inputs.issuers(runs), inputs.latest_runs(runs)
    bf = {r.folder: r for r in runs}
    labels: dict[str, topic_keys.Label] = {
        r.key: r.label for r in iq_topics.resolve_names(tuple(groups), groups)
    }
    picks: list[topic_keys.Pick] = []
    mmap: dict[str, tuple[str, ...]] = {}
    mem_box: list[iq_topics.Membership] = []
    unlinked_box: list[frozenset[str]] = []
    unlinked_picks: list[str] = []
    for tid in dict.fromkeys(tids):
        if tid.startswith("watchlist:"):
            kind, mmap[tid] = "watchlist", _legacy_watchlist_pick(tid, tools, acct.id, runs)
        elif tid.startswith(("sector:", "industry:")):
            kind = "sector" if tid.startswith("sector:") else "industry"
            mmap[tid] = _bb_pick(tid, (tools.layout, groups, desk, sr), mem_box)
        elif tid in groups and tid != "market" and not tid.startswith("market:"):
            picks.append(topic_keys.Pick("issuer", tid, labels[tid]))
            continue
        elif tid.startswith("name:"):
            _unlinked_name_pick(tid, sr, groups, unlinked_box)
            unlinked_picks.append(tid)
            continue
        else:
            raise _error("unknown_topic")
        is_priv = any(labels[k] != "public" for k in mmap[tid])
        picks.append(topic_keys.Pick(kind, tid, "private" if is_priv else "public"))
    exp = topic_keys.expand(picks, mmap, labels)
    pins = tuple(chat.Pin(k, (r := bf[latest[k]]).folder, r.digest, r.label) for k in exp.issuers)
    return tuple(dict.fromkeys((*exp.issuers, *unlinked_picks))), pins, exp.label != "public"


def resolve_topic_picks(
    tools: ToolDeps, acct: Account, desk: market.Desk | None, sr: Path | None, tids: Sequence[str]
) -> tuple[tuple[str, ...], tuple[chat.Pin, ...], bool]:
    """Expand issuer and non-issuer ``@`` picks into issuer keys, pins, and private taint."""
    if not tids:
        return (), (), False
    if (lib := iq._library(tools.layout)).status != "ready":
        raise _error("library_unavailable")
    if AUTHORITY_ENV in os.environ:
        return _resolve_strict_topics(tools, acct, sr, lib.runs, tids)
    return _resolve_legacy_topics(tools, acct, desk, sr, (tids, lib.runs))


def _check_seat(deps: Deps, account_id: int, config_id: str) -> int | None:
    _require_model(deps, config_id)
    iq_selections.allow_send(deps, account_id)
    if deps.runtime.unusable(account_id):
        raise _error("runtime_unavailable")
    future: Future[Seat] | None = None
    try:
        future = deps.runtime.run(deps.runtime.seat(account_id, config_id))
        return future.result(timeout=_SEAT_CHECK_S).prompt_tokens
    except SeatUnavailable:
        raise _error("model_unavailable") from None
    except RuntimeUnavailable as error:
        _LOG.warning("IQ runtime unavailable (%s).", error.reason)
        raise _error("runtime_unavailable") from None
    except (RuntimeDied, RuntimeError, TimeoutError) as error:
        if isinstance(error, TimeoutError) and future is not None:
            future.cancel()
        _LOG.warning("IQ runtime unavailable (%s).", type(error).__name__)
        raise _error("runtime_unavailable") from None


def _check_body_model(body: dict[str, Any]) -> None:
    if "model" in body:
        model = body["model"]
        if not isinstance(model, str):
            raise _error("model_unavailable")
        try:
            holds.require_admitted_model(model)
        except holds.ModelUnavailable:
            raise _error("model_unavailable") from None


def _require_model(deps: Deps, model: str) -> None:
    try:
        if deps.luna_only:
            holds.require_admitted_model(model)
        else:
            holds._require_model(model)
    except holds.ModelUnavailable:
        raise _error("model_unavailable") from None


def _conflict_reply(
    db: sqlite3.Connection, deps: Deps, account: Account, session_id: str, now: datetime
) -> http_base.Reply:
    current = _access(db, account, session_id, "write")
    _require_connector_access(db, deps, current.id, account.id)
    cur = _session_reply(db, current, deps, now)
    msg = CODES["revision_conflict"][1]
    return http_base.Reply(409, {"error": "revision_conflict", "message": msg, "current": cur})


def _send_fingerprint(body: _MessageBody) -> str:
    payload = {
        "text": body.text,
        "topicIds": body.topic_ids,
        "acceptPrivate": body.accept_private,
        "acknowledgePrivateWarning": body.ack_warn,
        "skillIds": body.skill_ids,
        "cosEnabled": body.cos_enabled,
        "webEnabled": body.web_enabled,
        "selectionRef": body.binding.selection_ref,
        "selectionVersion": body.binding.selection_version,
        "starterHandle": body.binding.starter_handle,
        "retainHistory": body.retain_history,
        "queued": body.queued,
    }
    return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _send_replay(
    db: sqlite3.Connection, deps: Deps, found: Session, body: _MessageBody
) -> http_base.Reply | None:
    sid = found.id
    _require_connector_access(db, deps, sid, found.owner_id, "model_processing")
    if body.operation_id is None:
        return None
    row = db.execute(
        "SELECT value FROM meta WHERE key = ?", (f"send_op:{sid}:{body.operation_id}",)
    ).fetchone()
    if row is None:
        return None
    stored = json.loads(row[0])
    if stored["hash"] != _send_fingerprint(body):
        return http_base.Reply(
            409,
            {
                "error": "operation_conflict",
                "message": "That operation ID was already used for a different request.",
            },
        )
    return http_base.Reply(stored["status"], stored["body"])


def _send_reply(
    db: sqlite3.Connection, sid: str, body: _MessageBody, result: Sent | Refused
) -> http_base.Reply:
    if isinstance(result, Refused):
        if result.status == 413:
            return _error("will_not_fit")
        return http_base.Reply(
            402, {"error": "stopped", "cause": result.cause, "message": CODES["stopped"][1]}
        )
    out: dict[str, object] = {
        "rev": chat.session(db, sid).rev,
        "messageId": result.answer.id,
        "lastSeq": chat.last_seq(db, sid),
    }
    if not body.cos_enabled and body.retain_history:
        out["retainedHistoryScope"] = True
    return http_base.Reply(202, out)


def _reserve_message(
    deps: Deps,
    account: Account,
    session_id: str,
    send_args: tuple[str, tuple[chat.Pin, ...], bool, int | None, tuple[str, ...]],
    body: _MessageBody,
) -> tuple[http_base.Reply, int | None]:
    with deps.runner.locks.hold(session_id), deps.store.write() as db:
        found = _access(db, account, session_id, "write")
        if replay := _send_replay(db, deps, found, body):
            raise replay
        try:
            _check_message(db, found, body.rev)
            result = _send_in_tx(db, deps, found, send_args, body)
        except chat.RevConflict:
            raise _conflict_reply(db, deps, account, found.id, deps.clock()) from None
        except (chat.Closed, chat.Running, LabelWouldRise, holds.ModelUnavailable) as error:
            raise _error(_SEND_ERRORS[type(error)]) from None
        reply = _send_reply(db, session_id, body, result)
        if body.operation_id is not None:
            stored = {"hash": _send_fingerprint(body), "status": reply.status, "body": reply.body}
            db.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?)",
                (f"send_op:{session_id}:{body.operation_id}", json.dumps(stored)),
            )
        return reply, result.answer.id if isinstance(result, Sent) else None


def _check_message(db: sqlite3.Connection, sess: Session, rev: int) -> None:
    # A competing queue admission reports a running answer even with the old revision.
    chat.check_turn(db, sess, rev=sess.rev)
    if rev != sess.rev:
        raise chat.RevConflict(sess.rev)


def _bare_issuer_key(key: str) -> str:
    if key[:3].casefold() == "id:":
        return key[3:]
    if key[:5].casefold() == "name:":
        return key[5:]
    return key


def _mentions_revoked_issuer(deps: Deps, keys: set[str], text: str) -> bool:
    folded = text.casefold()

    def mentioned(term: str) -> bool:
        return bool(term) and (
            re.search(rf"(?<!\w){re.escape(term.casefold())}(?!\w)", folded) is not None
        )

    if any(mentioned(key) or mentioned(_bare_issuer_key(key)) for key in keys):
        return True
    lib = iq._library(deps.tools.layout)
    if lib.status != "ready":
        raise _error("library_unavailable")
    normalized = {issuer_grant_key(key) for key in keys}
    return any(
        mentioned(issuer.name)
        for key, issuer in inputs.issuers(lib.runs).items()
        if issuer_grant_key(key) in normalized
    )


def _revoked_issuers(deps: Deps, owner_id: int) -> set[str]:
    if AUTHORITY_ENV not in os.environ:
        return set()
    return _read_issuer_authority(deps.tools).revoked_issuers(owner_id)


def _read_issuer_authority(tools: ToolDeps) -> Authority:
    try:
        return read_authority(outside=iq_tools.authority_outside(tools))
    except AuthorityUnavailableError as error:
        _LOG.warning("IQ issuer authority unavailable (%s).", type(error).__name__)
        raise _error("library_unavailable") from None


@dataclass(frozen=True)
class _IssuerEntitlements:
    library: frozenset[str]
    entitled: frozenset[str]
    revoked: frozenset[str]
    names: Mapping[str, set[str]]

    def __contains__(self, key: object) -> bool:
        if not isinstance(key, str):
            return False
        normalized = issuer_grant_key(key)
        aliases = self.names.get(key[5:].casefold(), ()) if key[:5].casefold() == "name:" else ()
        return all(
            candidate not in self.revoked
            and (candidate in self.entitled or candidate not in self.library)
            for candidate in (normalized, *aliases)
        )


def _entitled_issuers(
    deps: Deps, actor_id: int, *, library: iq.Library | None = None
) -> Container[str] | None:
    if AUTHORITY_ENV not in os.environ:
        return None
    auth = _read_issuer_authority(deps.tools)
    if library is None:
        library = iq._library(deps.tools.layout)
    if library.status != "ready":
        raise _error("library_unavailable")
    groups, _ = _strict_context(deps.tools, actor_id, library.runs, (), authority=auth)
    issuers = inputs.issuers(library.runs)
    names: dict[str, set[str]] = defaultdict(set)
    for key, group in issuers.items():
        for run in group.runs:
            if run.name:
                names[run.name.casefold()].add(issuer_grant_key(key))
    return _IssuerEntitlements(
        frozenset(map(issuer_grant_key, issuers)),
        frozenset(map(issuer_grant_key, groups)),
        frozenset(auth.revoked_issuers(actor_id)),
        names,
    )


def _read_entitled_issuers(deps: Deps, actor_id: int) -> Container[str] | None:
    """Withhold issuer-backed content when read-side authority is unavailable."""
    try:
        return _entitled_issuers(deps, actor_id)
    except http_base.Reply as reply:
        if reply.status != 409 or not isinstance(reply.body, dict):
            raise
        if reply.body.get("error") != "library_unavailable":
            raise
        return frozenset()


def _admitted_issuers(deps: Deps) -> frozenset[str]:
    library = iq._library(deps.tools.layout)
    if library.status != "ready":
        return frozenset()
    return frozenset(key for key in inputs.issuers(library.runs) if key.startswith("id:"))


def _result_admission(
    db: sqlite3.Connection, deps: Deps, session_id: str | None
) -> frozenset[str] | None:
    if not typed_results.has_cohort_references(db, session_id):
        return None
    return _admitted_issuers(deps)


def _has_issuer_references(db: sqlite3.Connection, actor_id: int, session_id: str | None) -> bool:
    field, value = ("s.owner_id", actor_id) if session_id is None else ("s.id", session_id)
    queries = [
        "SELECT 1 FROM messages m JOIN sessions s ON s.id = m.session_id WHERE m.pins <> '[]'"
    ]
    if workbench_schema.has_typed_result_tables(db):
        queries.append(
            "SELECT 1 FROM typed_results r JOIN sessions s ON s.id = r.session_id WHERE 1"
        )
    if workbench_schema.has_table(db, "iq_chain_steps"):
        queries.append(
            """SELECT 1 FROM iq_chain_steps st JOIN iq_chains c ON c.id = st.chain_id
               JOIN sessions s ON s.id = c.session_id WHERE st.message_id IS NOT NULL"""
        )
    return any(
        db.execute(f"{query} AND {field} = ? LIMIT 1", (value,)).fetchone() is not None
        for query in queries
    )


def _result_entitlements(
    db: sqlite3.Connection, deps: Deps, actor_id: int, *, session_id: str | None = None
) -> Container[str] | None:
    if AUTHORITY_ENV not in os.environ or not _has_issuer_references(db, actor_id, session_id):
        return None
    return _read_entitled_issuers(deps, actor_id)


def _revoked_issuer() -> http_base.Reply:
    return http_base.Reply(
        409,
        {
            "error": "issuer_access_revoked",
            "message": "Access to a referenced issuer is no longer available.",
        },
    )


def _check_topic_grants(
    db: sqlite3.Connection, deps: Deps, found: Session, topics: tuple[str, ...]
) -> None:
    requested = set(map(issuer_grant_key, topics)) & _revoked_issuers(deps, found.owner_id)
    if not requested:
        return
    lib = iq._library(deps.tools.layout)
    if lib.status != "ready":
        raise _error("library_unavailable")
    known = set(inputs.issuers(lib.runs)) | {pin.key for pin in chat.pins(db, found.id)}
    if requested & set(map(issuer_grant_key, known)):
        raise _revoked_issuer()


def _check_selection_grants(
    deps: Deps, found: Session, binding: turn_prepare.SelectionBinding
) -> None:
    if binding.selection_ref is None or not (revoked := _revoked_issuers(deps, found.owner_id)):
        return
    owner = iq_tools._read_active_account(deps.tools.accounts, found.owner_id)
    if owner is None or not may_open_iq(owner):
        return
    try:
        with iq_selections._host(deps) as host:
            projection = iq_selections.Projection(host, deps, owner)
            value, _ = projection.store._read(owner.id, iq_selections._ref(binding.selection_ref))
    except SelectionError:
        # The ordinary admission path returns the selection's existing error.
        return
    except (AuthorityUnavailableError, *iq_selections._UNAVAILABLE):
        raise _error("library_unavailable") from None
    if any(issuer_grant_key(member["issuerId"]) in revoked for member in value["members"]):
        raise _revoked_issuer()


def _check_current_grants(
    deps: Deps, owner_id: int, pins: tuple[chat.Pin, ...], history: tuple[chat.Pin, ...], text: str
) -> None:
    if not (pins or history):
        return
    revoked = _revoked_issuers(deps, owner_id)
    historical = {pin.key for pin in history if issuer_grant_key(pin.key) in revoked}
    # A protected runner opens a fresh SDK session when historical pins lose access.
    if any(issuer_grant_key(pin.key) in revoked for pin in pins) or (
        historical
        and (
            not getattr(deps.runner, "protect_history", False)
            or _mentions_revoked_issuer(deps, historical, text)
        )
    ):
        raise _revoked_issuer()


def _has_non_refused_messages(messages: Sequence[chat.Message]) -> bool:
    return any(m.state != "refused" and m.cause != chat.REFUSED_CAUSE for m in messages)


def _has_desk_history(db: sqlite3.Connection, sid: str) -> bool:
    if db.execute(
        "SELECT 1 FROM messages WHERE session_id = ? AND (pins <> '[]' OR kind = 'opening')",
        (sid,),
    ).fetchone():
        return True
    turns = db.execute(
        """SELECT CASE WHEN json_valid(options.value)
                       THEN json_type(options.value, '$[0]') = 'false' END, retained.value
           FROM messages AS analyst
           LEFT JOIN messages AS answer ON answer.session_id = analyst.session_id
               AND answer.seq = analyst.seq + 1 AND answer.role = 'assistant'
               AND answer.kind = 'turn'
           LEFT JOIN meta AS options ON options.key = 'chat_turn_tools:' || answer.id
           LEFT JOIN meta AS retained ON retained.key = 'chat_turn_retained_scope:' || answer.id
           WHERE analyst.session_id = ? AND analyst.role = 'analyst' AND analyst.kind = 'turn'
               AND analyst.state <> 'refused' AND analyst.cause IS NOT ?""",
        (sid, chat.REFUSED_CAUSE),
    ).fetchall()
    # The SDK session can also come from a continuation without locally recorded turns.
    if not turns:
        return chat.session(db, sid).sdk_session_id is not None
    return any(not clean or retained is not None for clean, retained in turns)


def _check_clean_request(db: sqlite3.Connection, sid: str, body: _MessageBody) -> None:
    if body.topic_ids:
        raise http_base.Reply(
            400,
            {
                "error": "clean_mode_topics_disallowed",
                "message": "Topics cannot be used when Credit OS is off.",
            },
        )
    if body.retain_history:
        return
    if _has_desk_history(db, sid):
        raise http_base.Reply(
            409,
            {
                "error": "clean_mode_choice_required",
                "defaultAction": "start_clean",
                "message": "This conversation contains Credit OS history. "
                "Start a clean chat or confirm keeping prior history.",
            },
        )


def _message_pins(
    db: sqlite3.Connection,
    deps: Deps,
    found: Session,
    body: _MessageBody,
    picks: tuple[chat.Pin, ...],
) -> tuple[chat.Pin, ...]:
    if not body.cos_enabled:
        _check_clean_request(db, found.id, body)
        iq_selections.allow_send(deps, found.owner_id)
        if iq_selections._DESK.search(body.text):
            raise iq_selections._error("invalid_request", "Desk measures stay in Coverage")
        return ()
    if not body.queued:
        _check_selection_grants(deps, found, body.binding)
    bound = iq_selections.admit(db, deps, found, (body.binding, body.text), queued=body.queued)
    if not body.queued:
        _check_current_grants(
            deps, found.owner_id, (*bound, *picks), chat.pins(db, found.id), body.text
        )
    return (*bound, *picks)


def _send_in_tx(
    db: sqlite3.Connection,
    deps: Deps,
    found: Session,
    send_args: tuple[str, tuple[chat.Pin, ...], bool, int | None, tuple[str, ...]],
    body: _MessageBody,
) -> Sent | Refused:
    _require_connector_access(db, deps, found.id, found.owner_id, "model_processing")
    if deps.luna_only:
        holds.require_admitted_model(found.model)
    else:
        holds._require_model(found.model)
    text, pins, private_pick, seat_tokens, flags = send_args
    pins = _message_pins(db, deps, found, body, pins)
    now = deps.clock()
    display = body.text if _ATTACH_COMMAND.match(body.text) else text
    prompt = text
    skills = body.skill_ids if body.cos_enabled else ()
    if skills:
        if not workbench_schema.has_workbench_tables(db):
            raise _error("iq_unavailable")
        display = body.text
        topic = body.topic_ids[0] if body.topic_ids else None
        prompt = skill_prompts.prompt_for(skills[0], topic, user_text=text)
    prepared = turn_prepare.prepare_turn(
        db,
        found,
        turn_prepare.TurnPrompt(
            display, prompt, skills, cos_enabled=body.cos_enabled, web_enabled=body.web_enabled
        ),
        current_system=deps.runner.system,
        current_base_bytes=deps.runner.base_bytes,
        include_memory=(
            body.cos_enabled
            and not any(body.binding)
            and not deps.runner.unproven_history(db, found)
        ),
        memory_allowed=partial(deps.runner.memory_allowed, db),
    )
    result = deps.spend.send(
        db,
        found,
        rev=body.rev,
        text=prepared.prompt.display_text,
        pins=pins,
        private_pick=private_pick,
        accept_private=body.accept_private,
        seat_tokens=seat_tokens,
        flags=flags,
        now=now,
        prepared_bytes=prepared.prepared_bytes,
    )
    if isinstance(result, Sent):
        turn_prepare.commit_prepared_in_tx(db, found.id, result.answer.id, prepared, now=now)
        if not body.cos_enabled and body.retain_history:
            db.execute(
                "INSERT INTO meta VALUES (?, 'true')",
                (f"chat_turn_retained_scope:{result.answer.id}",),
            )
        if body.cos_enabled and any(body.binding):
            db.execute(
                "INSERT INTO meta VALUES (?, ?)",
                (f"chat_turn_binding:{result.answer.id}", json.dumps(body.binding)),
            )
        if body.cos_enabled and body.binding.starter_handle and not body.queued:
            db.execute("DELETE FROM meta WHERE key = ?", (f"chat_pending_starter:{found.id}",))
        _maybe_auto_title(db, found.id, result.analyst.id, body.text, now)
    return result


def _maybe_auto_title(
    db: sqlite3.Connection, session_id: str, current_analyst_id: int, typed: str, now: datetime
) -> None:
    if not workbench_schema.has_workbench_tables(db):
        return
    row = db.execute(
        "SELECT id, body FROM messages WHERE session_id = ? AND kind = 'turn' AND role = 'analyst' "
        "AND state <> 'refused' AND NOT (state = 'failed' AND cause = ?) ORDER BY seq LIMIT 1",
        (session_id, chat.REFUSED_CAUSE),
    ).fetchone()
    title = None
    if row is not None and int(row["id"]) != current_analyst_id:
        first = str(row["body"]).partition(_UNLINKED_ISSUER_MARKER)[0]
        if not first.startswith("/"):
            title = workbench_schema.derive_auto_title(first)
    if title := title or workbench_schema.derive_auto_title(typed):
        workbench_schema.set_title(db, session_id, title, source="auto", now=now)


def _scan_private_warning(
    db: sqlite3.Connection, deps: Deps, account_id: int, text: str, ack_warn: bool
) -> tuple[str, ...]:
    warn = private_warning.scan(db, deps.files, account_id, text)
    if warn.matched_count > 0 and not ack_warn:
        msg = "This message contains a figure that also appears in your private files."
        ex = {"matchedCount": warn.matched_count, "scanIncomplete": warn.scan_incomplete}
        raise http_base.Reply(409, {"error": "private_figure_warning", "message": msg} | ex)
    return (private_warning.FLAG,) if warn.matched_count > 0 else ()


def _attach_prompt(db: sqlite3.Connection, session_id: str, text: str) -> str:
    if not _ATTACH_COMMAND.match(text):
        return text
    by_name: dict[str, list[int]] = {}
    for item in files.files_of(db, session_id):
        if item.state == "attached":
            by_name.setdefault(item.name, []).append(item.id)
    file_ids: dict[int, None] = {}
    while command := _ATTACH_COMMAND.match(text):
        name, _, text = text[command.end() :].partition("\n")
        name = name.strip()
        ids = by_name.get(name)
        if ids is None and len(name) > 1 and name[0] == name[-1] and name[0] in "\"'":
            ids = by_name.get(name[1:-1])
        if ids is None or len(ids) != 1:
            raise _error("attachment_not_found")
        file_ids[ids[0]] = None
        text = text.lstrip()
    selected = ", ".join(map(str, file_ids))
    question = text or "Acknowledge the selected attachments."
    return f"Use read_attached_file with these selected file IDs: {selected}.\n\n{question}"


def _web_locked(reason: str, *, cos_enabled: bool) -> http_base.Reply:
    return http_base.Reply(
        409,
        {
            "error": "web_search_locked",
            "reason": reason,
            "message": _FILE_WEB_LOCKS.get(reason, "Web search is locked in private chats"),
            "allowInternalOnly": cos_enabled and reason not in _FILE_WEB_LOCKS,
        },
    )


def _web_status(deps: Deps) -> Literal["enabled", "disabled"]:
    from .iq_chat_v2 import capability_status

    status = capability_status("web_search", deps.tools.layout, deps.host_private_dir)
    if status == "unreadable":
        raise http_base.Reply(
            409,
            {
                "error": "settings_unreadable",
                "reason": "settings_unreadable",
                "message": (
                    "Web search is unavailable because workspace settings could not be verified."
                ),
                "allowInternalOnly": False,
            },
        )
    return status


def _check_web_send(
    db: sqlite3.Connection, deps: Deps, found: Session, body: _MessageBody, *, private_pick: bool
) -> None:
    reason = web_lock_reason(db, found.id)
    if reason == "file_scan_partial_ocr":
        reason = "file_scan_incomplete"
    if reason is not None and reason in _FILE_WEB_LOCKS:
        raise _web_locked(reason, cos_enabled=body.cos_enabled)
    if private_warning.scan(db, deps.files, found.owner_id, body.text).scan_incomplete:
        raise _web_locked("file_scan_incomplete", cos_enabled=body.cos_enabled)
    if reason is not None or found.label == "private" or (private_pick and body.accept_private):
        raise _web_locked(reason or "private_session", cos_enabled=body.cos_enabled)
    if not body.cos_enabled or not body.accept_private or not any(body.binding):
        return
    pins = iq_selections.admit(db, deps, found, (body.binding, body.text), queued=False)
    if any(pin.label != "public" for pin in pins):
        raise _web_locked("private_session", cos_enabled=True)


def _check_ambiguous_issuer(deps: Deps, account: Account, text: str) -> None:
    lib = iq._library(deps.tools.layout)
    if lib.status != "ready":
        return
    groups = (
        _strict_context(deps.tools, account.id, lib.runs, ())[0]
        if AUTHORITY_ENV in os.environ
        else inputs.issuers(lib.runs)
    )
    names: dict[str, list[inputs.Issuer]] = defaultdict(list)
    for issuer in groups.values():
        if name := " ".join(_ISSUER_WORD.findall(issuer.name.casefold())):
            names[name].append(issuer)
    unmatched = " ".join(_ISSUER_WORD.findall(text.casefold()))
    ambiguous: dict[str, inputs.Issuer] = {}
    for name in sorted(names, key=lambda name: (-len(name), name)):
        unmatched, matches = re.subn(rf"(?<!\w){re.escape(name)}(?!\w)", " ", unmatched)
        if matches and len(names[name]) > 1:
            ambiguous.update((issuer.key, issuer) for issuer in names[name])
    words = set(unmatched.split()) - _GENERIC_ISSUER_WORDS - _QUESTION_WORDS
    shorthand = {word for word in words if len(word) >= 2}
    by_mention: dict[str, list[inputs.Issuer]] = defaultdict(list)
    for name, issuers in names.items():
        lead = next((word for word in name.split() if word not in _GENERIC_ISSUER_WORDS), "")
        for word in shorthand:
            if lead == word or (len(word) > 2 and lead.startswith(word)):
                by_mention[word].extend(issuers)
    ambiguous.update(
        (issuer.key, issuer) for hits in by_mention.values() if len(hits) > 1 for issuer in hits
    )
    if ambiguous:
        candidates = sorted(
            ambiguous.values(), key=lambda issuer: (issuer.name.casefold(), issuer.key)
        )
        raise http_base.Reply(
            409,
            {
                "error": "ambiguous_issuer",
                "message": (
                    "Multiple issuers match that name. Choose the specific issuer to continue."
                ),
                "candidates": [{"issuerKey": i.key, "name": i.name} for i in candidates],
            },
        )


def _preflight_message(
    deps: Deps,
    account: Account,
    session_id: str,
    pre: tuple[_MessageBody, bool, Literal["enabled", "disabled"] | None],
) -> tuple[Session, tuple[str, ...], str]:
    body, private_pick, web = pre
    with deps.store.read() as db:
        found = _access(db, account, session_id, "write")
        if replay := _send_replay(db, deps, found, body):
            raise replay
        try:
            _check_message(db, found, body.rev)
        except chat.RevConflict:
            raise _conflict_reply(db, deps, account, found.id, deps.clock()) from None
        except (chat.Closed, chat.Running) as error:
            raise _error(_SEND_ERRORS[type(error)]) from None
        if web is not None:
            _check_web_send(db, deps, found, body, private_pick=private_pick)
        if web == "disabled":
            raise http_base.Reply(
                409,
                {
                    "error": "web_search_unavailable",
                    "reason": "web_search_disabled",
                    "message": "Web search is not enabled in this workbench.",
                    "allowInternalOnly": body.cos_enabled,
                },
            )
        if body.cos_enabled:
            if not (body.topic_ids or any(body.binding) or chat.pins(db, found.id)):
                _check_ambiguous_issuer(deps, account, body.text)
        else:
            _check_clean_request(db, found.id, body)
        prompt = _attach_prompt(db, found.id, body.text)
        if private_pick and not body.accept_private and found.label == "public":
            raise _error("label_would_rise")
        if found.label != "public":
            return found, (), prompt
        return found, _scan_private_warning(db, deps, account.id, body.text, body.ack_warn), prompt


def _with_unlinked_issuers(text: str, issuers: Sequence[str], pins: Sequence[chat.Pin]) -> str:
    pinned = {pin.key for pin in pins}
    names = [k.removeprefix("name:") for k in issuers if k.startswith("name:") and k not in pinned]
    missing = [n for n in names if not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text)]
    if not missing:
        return text
    return f"{text}{_UNLINKED_ISSUER_MARKER}{', '.join(missing)}"


def _post_session_messages(
    handler: http_base.Handler, deps: Deps, account: Account, session_id: str, raw: bytes | None
) -> http_base.Reply:
    with deps.store.read() as db:
        found = _access(db, account, session_id, "write")
        body = _parse_message_body(raw)
        if replay := _send_replay(db, deps, found, body):
            return replay
        web = _web_status(deps) if body.web_enabled else None
        if body.cos_enabled and body.topic_ids:
            _check_topic_grants(db, deps, found, body.topic_ids)
    issuers, ps, pp = resolve_topic_picks(
        deps.tools, account, deps.desk, deps.signal_root, body.topic_ids if body.cos_enabled else ()
    )
    pre = (body, pp or any(p.label != "public" for p in ps), web)
    found, flags, prompt = _preflight_message(deps, account, session_id, pre)
    seat_tokens = _check_seat(deps, account.id, found.model)
    account = _live_account(handler, deps, account)
    prompt_text = _with_unlinked_issuers(prompt, issuers, ps)
    args = (prompt_text, ps, pp, seat_tokens, flags)
    reply, message_id = _reserve_message(deps, account, session_id, args, body)
    deps.waiters.bump(session_id)
    if message_id is not None:
        deps.runner.start(session_id, message_id)
    return reply


def _parse_query(query: str) -> dict[str, list[str]]:
    try:
        return parse_qs(query, keep_blank_values=True, max_num_fields=16)
    except ValueError:
        raise _error("invalid_request") from None


def _parse_query_int(params: dict[str, list[str]], key: str, ceiling: int) -> int:
    values = params.get(key)
    if values is None:
        return 0
    if len(values) != 1 or not _DIGITS.fullmatch(values[0]) or len(values[0]) > len(str(ceiling)):
        raise _error("invalid_request")
    value = int(values[0])
    if value > ceiling:
        raise _error("invalid_request")
    return value


def _read_events(deps: Deps, account: Account, session_id: str, after: int) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
        _require_connector_access(db, deps, session_id, account.id)
        entitled = _result_entitlements(db, deps, account.id, session_id=session_id)
        admitted = _result_admission(db, deps, session_id)
        view = event_serializer.session_entitlement_view(
            db,
            session_id,
            entitled_issuers=entitled,
            include_results=False,
            admitted_issuers=admitted,
        )
        batch = chat.events_after(db, session_id, after, limit=_EVENTS_LIMIT)
        payload = {
            "events": [
                event_serializer.project_event(
                    db,
                    event,
                    entitled_issuers=entitled,
                    admitted_issuers=admitted,
                    session_id=session_id,
                    replayed=after == 0,
                    withheld_message_ids=view.withheld_message_ids,
                )
                for event in batch.events
            ],
            "lastSeq": batch.last_seq,
            "more": batch.more,
        }
        if view.has_withholding:
            payload.update(
                refreshRequired=True,
                withheldResultIds=list(view.withheld_result_ids),
                withheldMessageIds=sorted(view.withheld_message_ids),
            )
        return http_base.Reply(200, payload)


def _live_account(handler: http_base.Handler, deps: Deps, account: Account) -> Account:
    local_user_id = getattr(handler, "local_user_id", None)
    token: str | None = None
    if local_user_id is None:
        cookie_name = auth_gate.session_cookie_name(handler)
        token = auth_gate.session_token(handler.headers.get_all("Cookie") or [], name=cookie_name)
        if token is None:
            raise _error("unauthorized")
    with closing(account_store.open_db(deps.tools.accounts, create=False)) as adb:
        fresh = (
            sessions.session_account(adb, token, now=deps.clock())
            if token is not None
            else account_store.account_by_id(adb, account.id)
        )
    if fresh is None or fresh.disabled:
        raise _error("unauthorized")
    return fresh


def _get_session_events(
    handler: http_base.Handler,
    deps: Deps,
    account: Account,
    session_id: str,
    url: SplitResult,
) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
    params = _parse_query(url.query)
    after = _parse_query_int(params, "after", _MAX_EVENT_AFTER)
    wait = _parse_query_int(params, "wait", _MAX_EVENT_WAIT_S)
    seen = deps.waiters.generation(session_id)
    reply = _read_events(deps, account, session_id, after)
    if (
        reply.body["events"]
        or reply.body.get("refreshRequired")
        or wait == 0
        or not deps.waiters.enter(account.id)
    ):
        return reply
    try:
        deps.waiters.wait(session_id, seen, wait)
    finally:
        deps.waiters.leave(account.id)
    fresh = _live_account(handler, deps, account)
    return _read_events(deps, fresh, session_id, after)


def _get_tool_events(
    deps: Deps, account: Account, session_id: str, url: SplitResult
) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
        _require_connector_access(db, deps, session_id, account.id)
        view = event_serializer.session_entitlement_view(
            db,
            session_id,
            entitled_issuers=_result_entitlements(db, deps, account.id, session_id=session_id),
            admitted_issuers=_result_admission(db, deps, session_id),
            include_results=False,
        )
        params = _parse_query(url.query)
        if set(params) - {"after", "limit"}:
            raise _error("invalid_request")
        after = _parse_query_int(params, "after", _MAX_EVENT_AFTER)
        limit = (
            _parse_query_int(params, "limit", _TOOL_EVENTS_LIMIT)
            if "limit" in params
            else _TOOL_EVENTS_LIMIT
        )
        if limit < 1:
            raise _error("invalid_request")
        rows: list[sqlite3.Row] = []
        if workbench_schema.has_workbench_tables(db):
            rows = db.execute(
                """SELECT id, message_id, seq_key, tool_name, phase, outcome, at FROM tool_events
                   WHERE session_id = ? AND id > ? ORDER BY id ASC LIMIT ?""",
                (session_id, after, limit + 1),
            ).fetchall()
    page = rows[:limit]
    return http_base.Reply(
        200,
        {
            "toolEvents": [
                item
                for item in _tool_event_items(page)
                if item["messageId"] not in view.withheld_message_ids
            ],
            "lastId": int(page[-1]["id"]) if page else after,
            "more": len(rows) > limit,
        },
    )


@dataclass(frozen=True)
class _FileMeta:
    name: str
    mark: chat.Label
    rev: int
    replaces: int | None
    accept_private: bool


def _file_content_length(handler: http_base.Handler) -> int:
    try:
        length = handler.content_length()
    except http_base.Reply as error:
        code = "body_length_required" if error.status == 411 else "invalid_request"
        raise _error(code) from None
    if length > files.MAX_BYTES:
        raise _error("file_too_large")
    return length


def _read_file_body(handler: http_base.Handler, length: int) -> bytes:
    body = http_base.Body(handler.rfile)
    buf = bytearray()
    remaining = length
    while remaining > 0:
        chunk = body.read(min(_FILE_CHUNK, remaining))
        if not chunk:
            raise _error("invalid_request")
        buf.extend(chunk)
        remaining -= len(chunk)
    return bytes(buf)


def _parse_file_name(handler: http_base.Handler) -> str:
    values = handler.headers.get_all("X-IQ-File-Name") or []
    if len(values) != 1:
        raise _error("invalid_request")
    raw_name = values[0]
    if len(raw_name) > _MAX_ENCODED_NAME or _BAD_PERCENT.search(raw_name):
        raise _error("invalid_request")
    try:
        name = unquote(raw_name, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        raise _error("invalid_request") from None
    try:
        files._check_name(name)
    except ValueError:
        raise _error("invalid_request") from None
    return name


def _parse_file_mark(handler: http_base.Handler) -> chat.Label:
    values = handler.headers.get_all("X-IQ-File-Mark") or []
    if len(values) > 1:
        raise _error("invalid_request")
    try:
        return files._check_mark(values[0] if values else None)
    except files.Unmarked:
        raise _error("unmarked") from None


def _parse_header_int(handler: http_base.Handler, header: str) -> int:
    values = handler.headers.get_all(header) or []
    if len(values) != 1:
        raise _error("invalid_request")
    text = values[0].strip(" \t")
    if not _DIGITS.fullmatch(text) or len(text) > len(str(_MAX_EVENT_AFTER)):
        raise _error("invalid_request")
    value = int(text)
    if value > _MAX_EVENT_AFTER:
        raise _error("invalid_request")
    return value


def _parse_optional_int(handler: http_base.Handler, header: str) -> int | None:
    if header not in handler.headers:
        return None
    return _parse_header_int(handler, header)


def _parse_header_bool(handler: http_base.Handler, header: str) -> bool:
    values = handler.headers.get_all(header) or []
    if not values:
        return False
    if len(values) == 1 and (text := values[0].strip(" \t")) in ("true", "false"):
        return text == "true"
    raise _error("invalid_request")


def _parse_file_headers(handler: http_base.Handler) -> _FileMeta:
    return _FileMeta(
        name=_parse_file_name(handler),
        mark=_parse_file_mark(handler),
        rev=_parse_header_int(handler, "X-IQ-Rev"),
        replaces=_parse_optional_int(handler, "X-IQ-Replaces"),
        accept_private=_parse_header_bool(handler, "X-IQ-Accept-Private"),
    )


def _preflight_attach(db: sqlite3.Connection, found: Session, meta: _FileMeta) -> None:
    if meta.replaces is not None:
        try:
            files._check_replacement(db, found.id, meta.replaces, meta.mark)
        except chat.Missing:
            raise _error("not_found") from None
        except files.StaleReplacement:
            raise _error("invalid_request") from None
        except files.MarkLowered:
            raise _error("mark_lowered") from None
    if found.label == "public" and meta.mark == "private" and not meta.accept_private:
        raise _error("label_would_rise")


def _attach_with_connector_check(
    deps: Deps, account: Account, sid: str, meta: _FileMeta, data: bytes
) -> files.StoredFile:
    mark = files._check_mark(meta.mark)
    files._check_types(meta.rev, meta.replaces, meta.accept_private)
    files._check_input(sid, meta.name, data)
    digest = sha256(data).hexdigest()
    request = files._Request(
        meta.rev, (meta.name, digest, len(data), mark, meta.replaces), meta.accept_private
    )
    scan = file_classifier.classify_bytes(meta.name, data)
    with deps.store.write() as db:
        _access(db, account, sid, "write")
        _require_connector_access(db, deps, sid, account.id, "write")
        files._check_session_request(db, sid, request)
        files._store_bytes(deps.store, deps.files, sid, data, digest)
        files._require_stored(deps.files, sid, digest)
        return files._record(db, sid, request, deps.clock(), scan)


def _attach_file(
    deps: Deps, account: Account, session_id: str, meta: _FileMeta, data: bytes
) -> files.StoredFile:
    now = deps.clock()
    try:
        if deps.host_private_dir is not None:
            return _attach_with_connector_check(deps, account, session_id, meta, data)
        return files.attach(
            deps.store,
            deps.files,
            session_id,
            rev=meta.rev,
            name=meta.name,
            data=data,
            mark=meta.mark,
            replaces=meta.replaces,
            accept_private=meta.accept_private,
            now=now,
        )
    except files.Unmarked:
        raise _error("unmarked") from None
    except files.MarkLowered:
        raise _error("mark_lowered") from None
    except LabelWouldRise:
        raise _error("label_would_rise") from None
    except chat.Missing:
        raise _error("not_found") from None
    except chat.RevConflict:
        with deps.store.read() as db:
            raise _conflict_reply(db, deps, account, session_id, now) from None
    except (files.StaleReplacement, ValueError, TypeError):
        raise _error("invalid_request") from None


def _post_session_files(
    handler: http_base.Handler, deps: Deps, account: Account, session_id: str
) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
        _require_connector_access(db, deps, session_id, account.id, "write")
    length = _file_content_length(handler)
    meta = _parse_file_headers(handler)
    data = _read_file_body(handler, length)
    fresh = _live_account(handler, deps, account)
    with deps.store.read() as db:
        found = _access(db, fresh, session_id, "write")
        _require_connector_access(db, deps, session_id, fresh.id, "write")
        if found.rev != meta.rev:
            raise _conflict_reply(db, deps, fresh, session_id, deps.clock())
        _preflight_attach(db, found, meta)
    status, _ = file_classifier.classify_bytes(meta.name, data)
    if status == "marker_hit":
        meta = replace(meta, mark="private")
    stored = _attach_file(deps, fresh, session_id, meta, data)
    deps.waiters.bump(session_id)
    with deps.store.read() as db:
        locks = _web_lock_payload(db, session_id)
        if workbench_schema.has_table(db, "note_file_scans"):
            row = db.execute(
                "SELECT scan_status FROM note_file_scans WHERE file_id = ?", (stored.id,)
            ).fetchone()
            if row is not None:
                status = row[0]
    return http_base.Reply(
        201,
        {
            "id": stored.id,
            "name": stored.name,
            "mark": stored.mark,
            "state": stored.state,
            "rev": meta.rev + 1,
            "scanStatus": status,
            **locks,
        },
    )


def _post_session_stop(
    deps: Deps, account: Account, session_id: str, raw: bytes | None
) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
    body = _parse_strict_json(raw, frozenset({"messageId"})) if raw else {}
    if "messageId" not in body:
        return http_base.Reply(200, {"stopped": deps.runner.stop(session_id)})
    message_id = body["messageId"]
    if not isinstance(message_id, int) or isinstance(message_id, bool) or message_id <= 0:
        raise _error("invalid_request")
    return http_base.Reply(200, {"stopped": deps.runner.stop(session_id, message_id=message_id)})


def _get_picker(url: SplitResult, deps: Deps, account: Account) -> http_base.Reply:
    if not may_open_iq(account):
        raise _error("forbidden")
    values = parse_qs(url.query, keep_blank_values=True).get("q", [])
    query = (values[0] if values else "").strip().casefold()
    library = iq._library(deps.tools.layout)
    if library.status != "ready":
        raise _error("library_unavailable")
    groups = inputs.issuers(library.runs)
    latest = inputs.latest_runs(library.runs)
    by_folder = {run.folder: run for run in library.runs}
    matched = [
        {"key": issuer.key, "name": issuer.name, "asOf": by_folder[latest[key]].as_of}
        for key, issuer in sorted(
            groups.items(), key=lambda item: (item[1].name.casefold(), item[0])
        )
        if not query or query in issuer.name.casefold()
    ]
    return http_base.Reply(200, {"issuers": matched[:_PICKER_LIMIT]})


def _dispatch_session_get(
    handler: http_base.Handler,
    path: str,
    url: SplitResult,
    deps: Deps,
    account: Account,
) -> http_base.Reply | None:
    if match := _SESSION_ROUTE.fullmatch(path):
        return _get_session(deps, account, match[1])
    if match := _SESSION_EVENTS_ROUTE.fullmatch(path):
        return _get_session_events(handler, deps, account, match[1], url)
    if match := _SESSION_TOOL_EVENTS_ROUTE.fullmatch(path):
        return _get_tool_events(deps, account, match[1], url)
    return None


def _parse_continue_body(raw: bytes | None) -> int:
    body = _parse_strict_json(raw, frozenset({"rev"}))
    rev = body.get("rev")
    if isinstance(rev, bool) or not isinstance(rev, int):
        raise _error("invalid_request")
    return rev


def _reserve_continue(
    deps: Deps, account: Account, session_id: str, attempt: tuple[int, int | None, bool]
) -> tuple[http_base.Reply | None, int | None, str, str]:
    rev, seat_tokens, seat_checked = attempt
    now = deps.clock()
    with deps.store.write() as db:
        found = _access(db, account, session_id, "write")
        _require_connector_access(db, deps, found.id, account.id, "model_processing")
        _require_model(deps, found.model)
        isolated = deps.runner.unproven_history(db, found)
        if isolated:
            db.execute("UPDATE sessions SET sdk_session_id = NULL WHERE id = ?", (found.id,))
        if not isolated and not seat_checked and found.sdk_session_id and found.rev == rev:
            running = db.execute(
                "SELECT 1 FROM messages WHERE session_id = ? AND state IN (?, ?, ?)",
                (found.id, *chat.RUNNING),
            ).fetchone()
            if running is None:
                return None, None, "", found.model
        base = deps.runner.base_bytes
        prepared = turn_prepare.prepare_turn(
            db,
            found,
            turn_prepare.TurnPrompt(chat.SUMMARY_PROMPT, chat.SUMMARY_PROMPT),
            current_system=deps.runner.system,
            current_base_bytes=base,
            include_memory=False,
        )
        try:
            result = deps.spend.reserve_summary(
                db,
                found,
                rev=rev,
                seat_tokens=seat_tokens,
                now=now,
                prepared_bytes=prepared.prepared_bytes,
            )
        except chat.RevConflict:
            raise _conflict_reply(db, deps, account, found.id, now) from None
        except chat.Running:
            raise _error("answer_running") from None
        except holds.ModelUnavailable:
            raise _error("model_unavailable") from None
        if isinstance(result, SummaryRefused):
            body = {"error": "stopped", "cause": result.cause, "message": CODES["stopped"][1]}
            return http_base.Reply(402, body), None, "", ""
        if isinstance(result, NoSummary):
            budget = deps.spend.budget(db, found.owner_id, month_of(now))
            model = budget[1] if budget is not None else found.model
            _require_model(deps, model)
            dest = chat.continue_into(
                db,
                found.id,
                model=model,
                base_bytes=base,
                opening=None,
                now=now,
            )
            dest_body = {"id": dest.id, "label": dest.label, "rev": dest.rev}
            return http_base.Reply(201, dest_body), None, dest.id, ""
        turn_prepare.commit_prepared_in_tx(db, found.id, result.answer.id, prepared, now=now)
        new_rev = chat.session(db, found.id).rev
        last_seq = chat.last_seq(db, found.id)
        reply = http_base.Reply(
            202, {"messageId": result.answer.id, "rev": new_rev, "lastSeq": last_seq}
        )
        return reply, result.answer.id, "", ""


def _post_session_continue(
    handler: http_base.Handler,
    deps: Deps,
    account: Account,
    session_id: str,
    raw: bytes | None,
) -> http_base.Reply:
    with deps.store.read() as db:
        _access(db, account, session_id, "write")
    rev = _parse_continue_body(raw)
    now = deps.clock()
    with deps.store.read() as db:
        found = _access(db, account, session_id, "write")
        _require_connector_access(db, deps, found.id, account.id, "model_processing")
        if found.rev != rev:
            raise _conflict_reply(db, deps, account, found.id, now)
    live, seat_tokens, seat_checked = account, None, False
    model: str | None = found.model if found.sdk_session_id else None
    for _ in range(2):
        if model is not None:
            seat_tokens = _check_seat(deps, live.id, model)
            live = _live_account(handler, deps, live)
            seat_checked = True
        reply, message_id, dest_id, model = _reserve_continue(
            deps, live, session_id, (rev, seat_tokens, seat_checked)
        )
        if reply is not None:
            break
    if reply is None:
        raise RuntimeError("continue retry exhausted")
    if reply.status != 402:
        deps.waiters.bump(session_id)
    if dest_id:
        deps.waiters.bump(dest_id)
    if message_id is not None:
        deps.runner.start(session_id, message_id)
    return reply


def _dispatch_session_post(
    handler: http_base.Handler,
    path: str,
    deps: Deps,
    account: Account,
    raw: bytes | None,
) -> http_base.Reply | None:
    if match := _SESSION_READ_ROUTE.fullmatch(path):
        return _post_session_read(deps, account, match[1], raw)
    if match := _SESSION_MESSAGES_ROUTE.fullmatch(path):
        return _post_session_messages(handler, deps, account, match[1], raw)
    if match := _SESSION_STOP_ROUTE.fullmatch(path):
        return _post_session_stop(deps, account, match[1], raw)
    if match := _SESSION_CONTINUE_ROUTE.fullmatch(path):
        return _post_session_continue(handler, deps, account, match[1], raw)
    return None


def _get_budget(deps: Deps, account: Account) -> http_base.Reply:
    if not may_open_iq(account):
        raise _error("forbidden")
    now = deps.clock()
    with deps.store.read() as db:
        state = deps.spend.state(db, account.id, now=now)
    return http_base.Reply(200, _budget_payload(state))


def _require_admin(account: Account) -> None:
    if account.profile_type != "admin":
        raise _error("forbidden")


def _parse_positive_id(raw_id: str) -> int:
    if not _POSITIVE_ID.fullmatch(raw_id):
        raise _error("not_found")
    value = int(raw_id)
    if value > _MAX_EVENT_AFTER:
        raise _error("not_found")
    return value


def _parse_strict_json(raw: bytes | None, allowed_keys: frozenset[str]) -> dict[str, object]:
    body = _parse_json_object(raw)
    if set(body) - allowed_keys:
        raise _error("invalid_request")
    return body


def _admin_account_ref(account_id: int, names: Mapping[int, str]) -> dict[str, object]:
    return {"id": account_id, "name": names.get(account_id, f"Account {account_id}")}


def _get_admin_stops(deps: Deps, account: Account) -> http_base.Reply:
    _require_admin(account)
    all_accounts = _accounts_ro(deps.tools.accounts)
    names = {acct.id: _display_name(acct) for acct in all_accounts}
    analysts = [
        acct
        for acct in all_accounts
        if acct.profile_type in ("analyst", "admin") and not acct.disabled
    ]
    now = deps.clock()
    month = month_of(now)
    with deps.store.read() as db:
        stops = deps.spend.open_stops(db)
        unknown = deps.spend.unknown_holds(db)
        unattributed = deps.spend.unattributed(db)
        settings = deps.spend.settings(db)
        highest_ratio = deps.spend.highest_ratio(db)
        analyst_rows = []
        for acct in analysts:
            budget = deps.spend.budget(db, acct.id, month)
            model = budget[1] if budget is not None else holds.DEFAULT_MODEL
            state = deps.spend.state(db, acct.id, now=now)
            analyst_rows.append(
                {
                    "account": {"id": acct.id, "name": names[acct.id]},
                    "percent": state.percent,
                    "state": state.state,
                    "cause": state.cause,
                    "model": model,
                }
            )
    return http_base.Reply(
        200,
        {
            "stops": [
                {
                    "id": s.id,
                    "account": _admin_account_ref(s.account_id, names),
                    "cause": s.cause,
                    "month": s.month,
                    "at": s.opened_at,
                    "action": "clear",
                }
                for s in stops
            ],
            "unknown": [
                {
                    "holdId": h.hold_id,
                    "account": _admin_account_ref(h.account_id, names),
                    "at": h.at,
                    "seenPercent": h.seen_percent,
                }
                for h in unknown
            ],
            "unattributed": unattributed,
            "analysts": analyst_rows,
            "settings": {"cap": settings.cap, "allowance": settings.allowance},
            "highestRatio": highest_ratio,
        },
    )


def _post_admin_stop_clear(
    deps: Deps, account: Account, raw_id: str, raw: bytes | None
) -> http_base.Reply:
    _require_admin(account)
    stop_id = _parse_positive_id(raw_id)
    body = _parse_strict_json(raw, frozenset({"reason"}))
    reason = iq._text(body.get("reason"), 500)
    if reason is None:
        raise _error("reason_required")
    now = deps.clock()
    with deps.store.write() as db:
        try:
            cleared = deps.spend.clear_stop(
                db, stop_id, actor_id=account.id, reason=reason, now=now
            )
        except ValueError as err:
            if "No open stop" in str(err):
                raise _error("not_found") from None
            raise _error("reason_required") from None
    return http_base.Reply(200, {"id": cleared.id, "state": cleared.state})


def _parse_decimal(value: object, pattern: re.Pattern[str]) -> Decimal:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise _error("invalid_amount")
    amount = Decimal(value)
    if amount <= 0:
        raise _error("invalid_amount")
    return amount


def _put_admin_budget(
    deps: Deps, account: Account, raw_account: str, raw: bytes | None
) -> http_base.Reply:
    _require_admin(account)
    target_id = _parse_positive_id(raw_account)
    if target_id not in {acct.id for acct in _accounts_ro(deps.tools.accounts)}:
        raise _error("not_found")
    body = _parse_strict_json(raw, frozenset({"limitUsd", "model"}))
    limit = _parse_decimal(body.get("limitUsd"), _LIMIT_USD)
    model = body.get("model", holds.DEFAULT_MODEL)
    if not isinstance(model, str):
        raise _error("invalid_request")
    now = deps.clock()
    with deps.store.write() as db:
        try:
            deps.spend.set_budget(db, target_id, limit, model, actor_id=account.id, now=now)
        except holds.ModelUnavailable:
            raise _error("model_unavailable") from None
        except BudgetTooLow:
            raise _error("budget_below_one_hold") from None
        state = deps.spend.state(db, target_id, now=now)
    return http_base.Reply(
        200,
        {
            "accountId": target_id,
            "model": model,
            "percent": state.percent,
            "state": state.state,
            "cause": state.cause,
        },
    )


def _parse_setting_int(value: object, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _error("invalid_settings")
    if not minimum <= value <= _MAX_EVENT_AFTER:
        raise _error("invalid_settings")
    return value


def _put_admin_settings(deps: Deps, account: Account, raw: bytes | None) -> http_base.Reply:
    _require_admin(account)
    body = _parse_strict_json(raw, frozenset({"cap", "allowance"}))
    cap = _parse_setting_int(body.get("cap"), 2)
    allowance = _parse_setting_int(body.get("allowance"), 1)
    now = deps.clock()
    with deps.store.write() as db:
        saved = deps.spend.set_settings(db, cap, allowance, actor_id=account.id, now=now)
    return http_base.Reply(200, {"cap": saved.cap, "allowance": saved.allowance})


def _post_admin_hold_settle(
    deps: Deps, account: Account, raw_id: str, raw: bytes | None
) -> http_base.Reply:
    _require_admin(account)
    hold_id = _parse_positive_id(raw_id)
    body = _parse_strict_json(raw, frozenset({"reason", "percent"}))
    reason = iq._text(body.get("reason"), 500)
    if reason is None:
        raise _error("reason_required")
    percent = _parse_decimal(body.get("percent"), _PERCENT)
    now = deps.clock()
    with deps.store.write() as db:
        try:
            settled = deps.spend.admin_settle(
                db, hold_id, percent, actor_id=account.id, reason=reason, now=now
            )
        except chat.Missing:
            raise _error("not_found") from None
        except ValueError as err:
            message = str(err)
            if "Only an unknown hold" in message:
                raise _error("not_found") from None
            if "percent" in message or "charges seen" in message:
                raise _error("invalid_amount") from None
            if "reason" in message:
                raise _error("reason_required") from None
            raise
    return http_base.Reply(200, {"holdId": settled.id, "state": settled.state})


def _dispatch_admin(
    path: str, method: str, deps: Deps, account: Account, raw: bytes | None
) -> http_base.Reply | None:
    if method == "GET" and path == "/budget":
        return _get_budget(deps, account)
    if method == "GET" and path == "/admin/stops":
        return _get_admin_stops(deps, account)
    if method == "PUT" and path == "/admin/settings":
        return _put_admin_settings(deps, account, raw)
    param_routes = (
        ("POST", _ADMIN_STOP_CLEAR_ROUTE, _post_admin_stop_clear),
        ("PUT", _ADMIN_BUDGET_ROUTE, _put_admin_budget),
        ("POST", _ADMIN_HOLD_SETTLE_ROUTE, _post_admin_hold_settle),
    )
    for route_method, pattern, handler in param_routes:
        if method == route_method and (match := pattern.fullmatch(path)):
            return handler(deps, account, match[1], raw)
    return None


def _dispatch(
    handler: http_base.Handler, url: SplitResult, deps: Deps, account: Account
) -> http_base.Reply:
    path = url.path.removeprefix(iq.PREFIX)
    method = handler.command
    if method == "POST" and (match := _SESSION_FILES_ROUTE.fullmatch(path)):
        return _post_session_files(handler, deps, account, match[1])
    raw = _read_write_body(handler)
    if path in iq_selections.ROUTES and url.path.startswith(f"{iq.PREFIX}/"):
        expected = "GET" if path in ("/workspace-flags", "/starters") else "POST"
        if method != expected:
            return http_base.Reply(405, {"error": "Method not allowed."}, {"Allow": expected})
        if url.query or url.fragment:
            raise _error("not_found")
        return iq_selections.reply(
            handler, deps, account, path, _parse_json_object(raw) if raw else {}
        )
    out: http_base.Reply | None = None
    if path == "/sessions" and method == "GET":
        out = _get_sessions(deps, account)
    elif path == "/sessions" and method == "POST":
        out = _post_sessions(deps, account, raw)
    elif path == "/picker" and method == "GET":
        out = _get_picker(url, deps, account)
    elif method == "GET":
        out = _dispatch_session_get(handler, path, url, deps, account)
    elif method == "POST":
        out = _dispatch_session_post(handler, path, deps, account, raw)
    elif method == "PATCH" and (match := _SESSION_ROUTE.fullmatch(path)):
        out = _patch_session(deps, account, match[1], raw)
    if out is None:
        out = _dispatch_admin(path, method, deps, account, raw)
    if out is not None:
        return out
    raise _error("not_found")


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
    return _dispatch(handler, url, deps, account)
