"""Authorise IQ outbound calls and commit their notices before dispatch."""

import base64
import json
import logging
import math
import re
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from secrets import token_hex
from typing import Literal, TypedDict, TypeGuard, Unpack

from deploy_workflow.intel.leak_guard import check_outbound_text
from deploy_workflow.iq import safelog

Label = Literal["public", "private"]
TOOLS = ("web_search", "mcp", "sec_fetch")
HOST_TOOLS: Mapping[str, str] = {
    "web_search": "web_search",
    "sec_fetch": "sec_fetch",
    "mcp_tools": "mcp",
    "mcp_call": "mcp",
}
MAX_SEARCH_CHARS = 400
MAX_MCP_CHARS = 16 * 1024
MAX_NAME_CHARS = 200
MAX_MCP_NAME_BYTES = 4096
UNENCODABLE = "[arguments could not be stored]"
OVERSIZED = "<oversized>"
NOTICE_KINDS = ("web_search", "mcp_list", "mcp_call", "sec_fetch", "malformed", "unknown_tool")

# Forms from run_start/public_sources.py:133-135. IQ requires the filer as sent.
_CIK = re.compile(r"[0-9]{1,10}")
_ACCESSION = re.compile(r"[0-9]{10}-[0-9]{2}-[0-9]{6}")
_DOCUMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
_SEC_FIELDS = {"cik", "accession", "document"}
_CONVERSION_ERRORS = (TypeError, ValueError, OverflowError, RecursionError)
_LOG = logging.getLogger(__name__)
_MALFORMED = "A tool call was refused: its arguments were not in the expected form."
_MCP_SENTINEL_START = "=?base64?"
_MCP_SENTINEL_END = "?="


@dataclass(frozen=True)
class SecAsk:
    cik: str
    accession: str
    document: str


@dataclass(frozen=True)
class Query:
    tool: str
    name: str
    text: str | None
    sec: SecAsk | None
    server_id: int | None
    malformed: bool = False


_SESSION_ID = re.compile("[0-9a-f]{32}")


def is_session_id(value: object) -> TypeGuard[str]:
    """True only for a str of exactly 32 lower-case hex digits (what `uuid4().hex` makes)."""
    return type(value) is str and _SESSION_ID.fullmatch(value) is not None


@dataclass(frozen=True)
class Turn:
    session_id: str
    message_id: int | None
    call_key: str

    def __post_init__(self) -> None:
        if not is_session_id(self.session_id):
            raise ValueError("session_id is invalid")
        if not self.call_key:
            raise ValueError("call_key is required")


@dataclass(frozen=True)
class Guard:
    private_names: tuple[str, ...] = ()
    protected_prose: tuple[str, ...] = ()


Notify = Callable[[sqlite3.Connection, Turn, str], None]
"""Write in the caller's transaction without commit, rollback, or ``with conn:``."""


@dataclass(frozen=True)
class Policy:
    """Host policy for outbound calls. A denial reason is a host-owned code."""

    guard: Guard
    notify: Notify | None
    deny_reason: str | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        reason = self.deny_reason
        if reason is not None and (not isinstance(reason, str) or not reason.strip()):
            raise ValueError("deny_reason must be non-blank text")


PolicyFor = Callable[[sqlite3.Connection, str], Policy]
"""Read policy in the caller's transaction without committing or rolling it back."""


class _HookPolicy(TypedDict, total=False):
    policy: Policy | None
    policy_for: PolicyFor | None


@dataclass(frozen=True)
class Call:
    tool_name: str
    arguments: object
    registered: frozenset[str]


@dataclass(frozen=True)
class _DecisionContext:
    now: datetime
    policy: Policy | None = None
    policy_for: PolicyFor | None = None
    malformed_inbound: bool = False
    write_on_allow: bool = False


class OutboundRefused(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


def oversized(length: int) -> str:
    return f"{OVERSIZED} {length}"


def _integer(value: object) -> TypeGuard[int]:
    return type(value) is int and -(2**63) <= value < 2**63


def _text(value: object) -> TypeGuard[str]:
    if type(value) is not str:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def json_value(value: object) -> bool:
    try:
        if type(value) is list:
            return all(json_value(item) for item in value)
        if type(value) is dict:
            return all(_text(key) and json_value(item) for key, item in value.items())
        if type(value) is float:
            return math.isfinite(value)
        return value is None or type(value) in (bool, int) or _text(value)
    except _CONVERSION_ERRORS:
        return False


def _json(value: object) -> str | None:
    if not json_value(value):
        return None
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except _CONVERSION_ERRORS:
        return None


def sec_ask(cik: object, accession: object, document: object) -> SecAsk:
    if not (_text(cik) and _text(accession) and _text(document)):
        raise OutboundRefused("bad_ask")
    if (
        not _CIK.fullmatch(cik)
        or not _ACCESSION.fullmatch(accession)
        or not _DOCUMENT.fullmatch(document)
        or ".." in document
    ):
        raise OutboundRefused("bad_ask")
    return SecAsk(cik, accession, document)


def _valid_ask(ask: SecAsk | None) -> TypeGuard[SecAsk]:
    if type(ask) is not SecAsk:
        return False
    try:
        sec_ask(ask.cik, ask.accession, ask.document)
    except OutboundRefused:
        return False
    return True


def query_of(tool_name: str, arguments: object) -> Query | None:
    if type(tool_name) is not str or (tool := HOST_TOOLS.get(tool_name)) is None:
        return None
    if tool == "sec_fetch":
        return sec_query(arguments)
    if type(arguments) is dict and all(type(key) is str for key in arguments):
        match tool_name, arguments:
            case "web_search", {"query": text, **extra} if not extra and _text(text):
                return Query(tool, tool_name, text, None, None)
            case "mcp_tools", {"server_id": server, **extra} if not extra and _integer(server):
                return Query(tool, tool_name, "tools/list", None, server)
            case "mcp_call", {"server_id": server, "tool": name, "arguments": payload, **extra}:
                if (
                    not extra
                    and _integer(server)
                    and _text(name)
                    and type(payload) is dict
                    and (encoded := _json({"tool": name, "arguments": payload})) is not None
                ):
                    return Query(tool, tool_name, encoded, None, server)
    return Query(tool, tool_name, _json(arguments), None, None, malformed=True)


def sec_query(arguments: object) -> Query:
    raw = _json(arguments)
    if type(arguments) is not dict or raw is None:
        return Query("sec_fetch", "sec_fetch", raw, None, None, malformed=True)
    try:
        ask = sec_ask(*(arguments.get(field) for field in ("cik", "accession", "document")))
    except OutboundRefused:
        ask = None
    if arguments.keys() - _SEC_FIELDS:
        return Query("sec_fetch", "sec_fetch", raw, ask, None)
    return Query("sec_fetch", "sec_fetch", raw if ask is None else None, ask, None, ask is None)


def unknown_query(tool_name: object, arguments: object) -> Query:
    name = tool_name if _text(tool_name) else UNENCODABLE
    return Query("unknown", name, _json(arguments), None, None)


def notice_kind(query: Query) -> str:
    if query.tool not in TOOLS:
        return "unknown_tool"
    if query.malformed or (query.text is not None and not _text(query.text)):
        return "malformed"
    if query.tool == "sec_fetch" and not _valid_ask(query.sec):
        return "malformed"
    if query.tool == "mcp":
        if not _integer(query.server_id):
            return "malformed"
        return "mcp_list" if query.text == "tools/list" else "mcp_call"
    return query.tool


def shown(query: Query) -> str:
    text = _bounded(query.text, MAX_MCP_CHARS) if _text(query.text) else None
    match notice_kind(query):
        case "web_search":
            return f"Web search: {text}"
        case "mcp_list":
            return f"Outside tool list, server {query.server_id}"
        case "mcp_call":
            return f"Outside tool call, server {query.server_id}: {text}"
        case "sec_fetch" if (ask := query.sec) is not None:
            filer = f"filer {ask.cik}, filing {ask.accession}"
            return f"SEC filing fetch: {filer}, document {ask.document}"
        case "unknown_tool":
            return "A tool call was refused: the tool is not one this chat offers."
        case _:
            return _MALFORMED


def _query_text(query: Query) -> str:
    text = query.text
    ask = query.sec
    if text is None and _valid_ask(ask):
        text = _json(asdict(ask))
    return text if _text(text) else UNENCODABLE


def _check_sec(query: Query) -> None:
    if query.text is not None:
        if not _text(query.text) or len(query.text) > MAX_MCP_CHARS:
            raise OutboundRefused("bad_ask")
        raise OutboundRefused("free_text")
    if not _valid_ask(query.sec) or query.server_id is not None:
        raise OutboundRefused("bad_ask")


def _check_text(text: str, guard: Guard) -> None:
    reason = check_outbound_text(
        text, private_names=guard.private_names, protected_prose=guard.protected_prose
    )
    if reason is not None:
        raise OutboundRefused(f"leak:{reason}")


def _strings(value: object) -> Iterator[str]:
    pending = [value]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            yield current
        elif isinstance(current, dict):
            for key, item in reversed(current.items()):
                pending.extend((item, key))
        elif isinstance(current, list):
            pending.extend(reversed(current))


def unique_json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Decode a JSON object while rejecting duplicate keys."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate MCP object key")
        result[key] = value
    return result


def mcp_name(tool: str) -> str:
    """Encode an MCP tool name as its Mcp-Name header value within MAX_MCP_NAME_BYTES."""
    if len(tool) > MAX_MCP_NAME_BYTES:
        raise ValueError("bad_request")
    plain = (
        tool != ""
        and all(" " <= ch <= "~" for ch in tool)
        and tool[0] != " "
        and tool[-1] != " "
        and not (tool.startswith(_MCP_SENTINEL_START) and tool.endswith(_MCP_SENTINEL_END))
    )
    if plain:
        header = tool
    else:
        encoded = base64.b64encode(tool.encode("utf-8")).decode("ascii")
        header = f"{_MCP_SENTINEL_START}{encoded}{_MCP_SENTINEL_END}"
    if len(header) > MAX_MCP_NAME_BYTES:
        raise ValueError("bad_request")
    return header


def _valid_mcp_name(tool: str) -> bool:
    try:
        mcp_name(tool)
    except ValueError:
        return False
    return True


def _check_mcp_strings(text: str, guard: Guard) -> None:
    try:
        decoded = json.loads(text, object_pairs_hook=unique_json_object)
    except _CONVERSION_ERRORS:
        decoded = None
    match decoded:
        case {"tool": str(tool), "arguments": dict()} if len(decoded) == 2:
            if not _valid_mcp_name(tool):
                raise OutboundRefused("bad_ask")
            for item in _strings(decoded):
                _check_text(item, guard)
        case _:
            raise OutboundRefused("bad_ask")


def _allowed_guard(guard: Guard | Policy) -> Guard:
    if isinstance(guard, Policy):
        if guard.deny_reason is not None:
            raise OutboundRefused(guard.deny_reason)
        return guard.guard
    return guard


def check(label: Label, query: Query, guard: Guard | Policy) -> None:
    """Validate the query with a guard or a full outbound policy."""
    guard = _allowed_guard(guard)
    if query.tool not in TOOLS:
        long_name = not _text(query.name) or len(query.name) > MAX_NAME_CHARS
        raise OutboundRefused("bad_ask" if long_name else "unknown_tool")
    if label != "public":
        raise OutboundRefused("private_session")
    if query.malformed or not _text(query.name):
        raise OutboundRefused("bad_ask")
    if query.tool == "sec_fetch":
        _check_sec(query)
        return
    text = query.text
    search = query.tool == "web_search"
    limit = MAX_SEARCH_CHARS if search else MAX_MCP_CHARS
    valid_server = query.server_id is None if search else _integer(query.server_id)
    if not _text(text) or not 1 <= len(text) <= limit or not valid_server or query.sec is not None:
        raise OutboundRefused("bad_ask")
    if search and text != text.strip():
        raise OutboundRefused("bad_ask")
    _check_text(text, guard)
    if query.tool == "mcp" and text != "tools/list":
        _check_mcp_strings(text, guard)


def _outcome(db: sqlite3.Connection, label: Label, query: Query, guard: Guard) -> str:
    try:
        check(label, query, guard)
    except OutboundRefused as error:
        return error.code
    if query.tool == "mcp":
        lookup = "SELECT state FROM mcp_servers WHERE id = ?"
        server = db.execute(lookup, (query.server_id,)).fetchone()
        if server is None or server[0] != "approved":
            return "bad_ask"
    return "allowed"


def _bounded(value: str, limit: int) -> str:
    return oversized(len(value)) if len(value) > limit else value


def _notify(
    notify: Notify, db: sqlite3.Connection, turn: Turn, notice: tuple[int, str, str]
) -> None:
    row_id, sentence, at = notice
    savepoint = f"iq_notify_{token_hex(8)}"
    try:
        existing = db.execute(
            "SELECT 1 FROM main.outbound_notice WHERE outbound_log_id = ?",
            (row_id,),
        ).fetchone()
        if existing is not None:
            raise RuntimeError("notice already exists")
        db.execute(f"SAVEPOINT {savepoint}")
        notify(db, turn, sentence)
        if not db.in_transaction:
            raise RuntimeError("notice writer ended its transaction")
        db.execute(f"RELEASE {savepoint}")
        recorded = db.execute(
            "SELECT 1 FROM main.outbound_notice "
            "WHERE outbound_log_id = ? AND session_id = ? AND sentence = ? AND at = ?",
            (row_id, turn.session_id, sentence, at),
        ).fetchone()
        if recorded is None:
            raise RuntimeError("notice writer wrote no row")
    except Exception as error:  # noqa: BLE001 -- fail closed: not_recorded, logged
        # Callback errors can include the sentence. Log only the type and frames.
        safelog.error_frames(_LOG, "notify", error)
    else:
        return
    raise OutboundRefused("not_recorded")


def authorise(
    db: sqlite3.Connection, turn: Turn, query: Query, *, now: datetime, policy: Policy
) -> int:
    row_id = _authorise(db, turn, query, _DecisionContext(now, policy, write_on_allow=True))
    if row_id is None:
        raise RuntimeError("authorise must record an allowed call")
    return row_id


def _check_replay(db: sqlite3.Connection, call_key: str) -> None:
    prior = db.execute("SELECT outcome FROM outbound_log WHERE call_key = ?", (call_key,))
    row = prior.fetchone()
    if row is not None:
        raise OutboundRefused("replayed" if row[0] == "allowed" else row[0])


def _notice_details(
    db: sqlite3.Connection,
    label: Label,
    query: Query,
    guard: Guard,
    context: _DecisionContext,
) -> tuple[str, str, str] | None:
    if context.malformed_inbound:
        return "bad_ask", "malformed", _MALFORMED
    outcome = _outcome(db, label, query, guard)
    if outcome == "allowed" and not context.write_on_allow:
        return None
    return outcome, notice_kind(query), shown(query)


def _resolve_policy(db: sqlite3.Connection, session_id: str, context: _DecisionContext) -> Policy:
    policy = context.policy
    if context.policy_for is not None:
        policy = context.policy_for(db, session_id)
        if not db.in_transaction:
            raise ValueError("policy resolver ended its transaction")
    if policy is None:
        raise ValueError("outbound policy required")
    return policy


def _authorise(
    db: sqlite3.Connection, turn: Turn, query: Query, context: _DecisionContext
) -> int | None:
    if db.in_transaction:
        raise ValueError("authorise requires its own transaction")
    try:
        db.execute("BEGIN IMMEDIATE")
        _check_replay(db, turn.call_key)
        row = db.execute("SELECT label FROM sessions WHERE id = ?", (turn.session_id,)).fetchone()
        if row is None:
            _LOG.warning("no_session %s", turn.session_id)
            raise OutboundRefused("no_session")
        label: Label = "public" if row[0] == "public" else "private"
        policy = _resolve_policy(db, turn.session_id, context)
        # Policy-denied arguments must stay out of the outbound log and notice.
        guard = _allowed_guard(policy)
        details = _notice_details(db, label, query, guard, context)
        if details is None:
            return None
        outcome, kind, sentence = details
        at = context.now.isoformat()
        tool = query.tool if query.tool in TOOLS else "unknown"
        name = _bounded(query.name, MAX_NAME_CHARS) if _text(query.name) else UNENCODABLE
        server = query.server_id if _integer(query.server_id) else None
        text = _bounded(_query_text(query), MAX_MCP_CHARS)
        identity = (turn.session_id, turn.message_id, turn.call_key, tool, name, server, label)
        row_id = db.execute(
            "INSERT INTO outbound_log (session_id, message_id, call_key, tool, tool_name, "
            "server_id, label, query, outcome, notice_kind, shown, at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (*identity, text, outcome, kind, sentence, at),
        ).lastrowid
        if row_id is None:
            raise sqlite3.IntegrityError("outbound log id missing")
        if policy.notify is None:
            db.execute(
                "INSERT INTO main.outbound_notice (outbound_log_id, session_id, sentence, at) "
                "VALUES (?, ?, ?, ?)",
                (row_id, turn.session_id, sentence, at),
            )
        else:
            _notify(policy.notify, db, turn, (row_id, sentence, at))
        db.execute("COMMIT")
    except sqlite3.Error as error:
        safelog.error_frames(_LOG, "authorise", error)
    else:
        if outcome != "allowed":
            raise OutboundRefused(outcome)
        return row_id
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")
    raise OutboundRefused("not_recorded")


def hook_decision(
    db: sqlite3.Connection, turn: Turn, call: Call, *, now: datetime, **options: Unpack[_HookPolicy]
) -> Literal["allow", "deny"]:
    """Return the SDK hook decision."""
    decision, _ = hook_decision_detail(db, turn, call, now=now, **options)
    return decision


def hook_decision_detail(
    db: sqlite3.Connection, turn: Turn, call: Call, *, now: datetime, **options: Unpack[_HookPolicy]
) -> tuple[Literal["allow", "deny"], str | None]:
    """Report a decision and refusal code, resolving ``policy_for`` in the write transaction."""
    try:
        name = call.tool_name
        arguments = call.arguments
        registered = call.registered
        malformed_inbound = False
        query: Query | None
        if type(registered) is not frozenset or not _text(name) or name not in registered:
            query = unknown_query(name, arguments)
        else:
            query = query_of(name, arguments)
        if query is None:
            if type(arguments) is dict and json_value(arguments):
                _check_replay(db, turn.call_key)
                return "allow", None
            query = unknown_query(name, arguments)
            malformed_inbound = True
        context = _DecisionContext(now, malformed_inbound=malformed_inbound, **options)
        _authorise(db, turn, query, context)
    except OutboundRefused as error:
        return "deny", error.code
    except BaseException as error:  # noqa: BLE001 -- fail closed: PD-8, error is deny
        try:
            safelog.error_frames(_LOG, "hook_decision", error)
        except BaseException:  # noqa: BLE001, S110 -- fail closed: log failure unloggable
            # PD-8 fails closed: the SDK treats a raising hook as no answer,
            # and a failure to log cannot itself be logged.
            pass
        return "deny", "not_recorded"
    return "allow", None
