"""GitHub Copilot SDK adapter: one isolated SDK session per module exchange.

The parsing half is ``deploy_workflow.model.copilot``. Only ``real_client`` and
``deploy_workflow.iq.runtime._sdk_bindings`` import the SDK.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import dataclasses
import logging
import os
import re
import shutil
import threading
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from itertools import chain, pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol, cast

from deploy_workflow.model.adapter import (
    _REFLECTED_RAW,
    _UNPARSABLE_RAW,
    COPILOT_GH_LOGIN_VARIABLE,
    COPILOT_RUNTIME_VARIABLE,
    KEY_VARIABLES,
    AdapterReply,
    GateResult,
    _reply_from_error,
    check_live_gate,
)
from deploy_workflow.model.budget import exact_sum
from deploy_workflow.model.copilot import (
    COMPACTION_COMPLETE,
    COMPACTION_START,
    MESSAGE,
    SESSION_ERROR,
    TOKEN_LIMITS,
    TOOL_START,
    USAGE,
    _billed_usd,
    _compaction_usd,
    _request_id,
    _usage,
    compactions,
    event_record,
    prompt_tokens_estimate,
)
from deploy_workflow.model.pricing import covers_long_context, price_of, reservation_rates
from deploy_workflow.model.providers import (
    MAX_OUTPUT_TOKENS,
    ErrorKind,
    ProviderConfigError,
    ProviderError,
    _BadReply,
    _snippet,
    effort_for,
    parse,
)
from deploy_workflow.model.redact import Redactor, home_paths
from deploy_workflow.model.reply_classes import (
    ADAPTER_CLOSED,
    ADAPTER_ERROR,
    AUTO_ROUTED,
    BYOK_ROUTED,
    IDLE_TIMEOUT,
    MODEL_MISMATCH,
    OVERALL_TIMEOUT,
    PRE_SEND_FAILURE,
    SECOND_MODEL_REQUEST,
    TOOL_CALL_LOST,
    TOOL_CALL_MISMATCH,
)
from deploy_workflow.model.transport import IDLE_S as STREAM_IDLE_S
from deploy_workflow.model.transport import OVERALL_S
from deploy_workflow.model.turn import (
    Compaction,
    Message,
    ModelSpec,
    Turn,
    TurnError,
    TurnRequest,
    Usage,
    dump_json,
    load_json,
)

# ---------------------------------------------------------------- the adapter
#
# One isolated SDK session per module exchange (invocation digest). The adapter's own thread runs
# an asyncio loop; ``complete`` is synchronous and submits one coroutine per call. The SDK is
# imported only by ``real_client`` and ``deploy_workflow.iq.runtime._sdk_bindings``; everything
# above it talks to ``ClientLike``/``SessionLike``.

REJECT = "reject"  # the one permission verdict: ``real_client`` maps it to the SDK's reject result
_ABSOLUTE_PATH = re.compile(r"(?:[A-Za-z]:)?[\\/](?:[^\s\\/:()'\"<>]+[\\/])+[^\s\\/:()'\"<>]*")
_SEGMENT = r"[^\s\\/:()'\"<>.,;]"  # a path-name character that cannot end a sentence
_PROFILE_VARIABLES = (
    "USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)",
)  # fmt: skip
# Windows drive paths whose folders may hold spaces ("C:\\Users\\Jane Doe\\...\\x.js"): the file
# name ends at a space, a folder name does not.
_ROOT = r"(?:[A-Za-z]:|<path>)"
_WINDOWS_PATH = re.compile(
    rf"{_ROOT}\\(?:[^\\/:*?\"<>|\r\n()]+\\)*[^\s\\/:*?\"<>|()']*"  # backslashes: folders may hold spaces
    rf"|{_ROOT}/(?:[^\s\\/:*?\"<>|()']+/)*[^\s\\/:*?\"<>|()']*"
)
_TOKEN_VARIABLE = KEY_VARIABLES["copilot"]
# In the default, non-streaming session the runtime can be silent while the model writes.
IDLE_S = OVERALL_S
_DELTA_IDS = {"assistant.message_delta": "messageId", "assistant.reasoning_delta": "reasoningId"}
# Bound the per-call scratch space across both output channels and all stream IDs.
_MAX_DELTA_CHARS = 8 * MAX_OUTPUT_TOKENS
_MAX_DELTA_STREAMS = 1024
_MAX_MESSAGE_IDS = 1024
_MAX_MESSAGE_ID_CHARS = 65536
_DIGEST = re.compile(r"[A-Za-z0-9_-]{1,128}")
_TOOL_FINISH = ("tool_calls", "tool_use")
# Bounds of the release of one exchange. STOP_S covers the SDK's own stop: shutdown RPC 10 s,
# graceful exit 10 s, terminate 5 s, kill 5 s (client.py, 1.0.28); force_stop follows a failure.
_ABORT_S = 5.0  # on the reply's path (timeouts only)
_DISCONNECT_S = 5.0
_STOP_S = 30.0
_FORCE_S = 5.0
_TIER_READ_S = 10.0  # the read of a session's context tier, after its creation
LONG_CONTEXT = "long_context"  # the SDK's ContextTier value for the long-context tier
_JOIN_S = 5.0
_OUTER_SLACK_S = 5.0  # the synchronous wait outlasts the coroutine's own overall bound
_CLOSE_SLACK_S = 2.0
_ENV_ALLOWED = frozenset(
    {
        "PATH",
        "HOME",
        "USERPROFILE",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SYSTEMROOT",
        "WINDIR",
        "PATHEXT",
        "USERNAME",
        "SYSTEMDRIVE",
        "COMSPEC",
        "APPDATA",
        "LOCALAPPDATA",
        "PROGRAMDATA",
        "LANG",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
        "REQUESTS_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
    }
)
log = logging.getLogger(__name__)
_INVOKED = object()  # queue marker: a tool handler was called
_HEARTBEAT = object()  # queue marker: at least one delta arrived
_CLOSED_MSG = "AdapterClosed: the adapter was closed before sending"


def _teardown_budget() -> float:
    """One exchange's whole release: disconnect, stop, then force_stop."""
    return _DISCONNECT_S + _STOP_S + _FORCE_S


def runtime_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """The allowlisted part of ``environ`` the runtime process may see (never a provider key,
    never GH_TOKEN/GITHUB_TOKEN: the token travels only through ``github_token``)."""
    return {
        k: v for k, v in environ.items() if k.upper() in _ENV_ALLOWED or k.upper().startswith("LC_")
    }


@dataclass(frozen=True)
class ClientOptions:
    runtime: str
    # None: the opt-in gh login. The runtime then runs `gh auth token`, so the account and OAuth
    # token of the gh CLI (not the Copilot CLI's own sign-in; `gh auth switch` changes who pays).
    token: str | None = field(repr=False)
    home: str
    env: Mapping[str, str] = field(default_factory=dict, repr=False)
    private_paths: tuple[str, ...] = field(default=(), repr=False)  # also scrubbed from errors


@dataclass(frozen=True)
class ToolDef:
    """A tool as the adapter hands it over; ``real_client`` builds the SDK ``Tool`` from it."""

    name: str
    description: str
    handler: Callable[[Any], Awaitable[str]]
    parameters: dict[str, Any]
    skip_permission: bool = True


class SessionLike(Protocol):
    def on(self, handler: Callable[[Any], None], /) -> Callable[[], None]: ...
    async def send(self, text: str, /) -> str: ...
    async def abort(self) -> None: ...
    async def disconnect(self) -> None: ...


class ClientLike(Protocol):
    async def start(self) -> None: ...
    async def list_models(self) -> list[dict[str, Any]]: ...
    async def create_session(self, **options: Any) -> SessionLike: ...
    async def context_tier(self, session: SessionLike, /) -> str | None: ...
    async def stop(self) -> None: ...
    async def force_stop(self) -> None: ...


ClientFactory = Callable[[ClientOptions], ClientLike]


def reject_permission(request: Any, invocation: Any) -> str:
    """Every permission request is refused: the session has only handler-backed tools, which
    never ask, so a request means the runtime wants something we did not offer."""
    return REJECT


class _SdkClient:
    """The SDK client behind ``ClientLike``: converts the adapter's neutral types to the SDK's."""

    def __init__(self, client: Any, tool: Any, result: Any, reject: Any) -> None:
        self._client, self._tool, self._result, self._reject = client, tool, result, reject

    async def start(self) -> None:
        await self._client.start()

    async def list_models(self) -> list[dict[str, Any]]:
        return [m.to_dict() for m in await self._client.list_models()]

    async def create_session(self, **options: Any) -> SessionLike:
        session: SessionLike = await self._client.create_session(**self._session_options(options))
        return session

    def _session_options(self, options: dict[str, Any]) -> dict[str, Any]:
        options["tools"] = [self._sdk_tool(t) for t in options["tools"]]
        decide = options["on_permission_request"]

        async def permission(request: Any, invocation: Any) -> Any:
            if decide(request, invocation) != REJECT:
                raise ValueError("unknown permission verdict")
            # generated/rpc.py: PermissionDecisionReject, wire kind "reject" (line 33263 of the
            # 1.0.28 wheel; PermissionDecisionKind has no "reject" member, the variant class does)
            return self._reject(feedback="this session offers no permission-gated tool")

        options["on_permission_request"] = permission
        return options

    async def context_tier(self, session: Any, /) -> str | None:
        """The context tier the runtime reports for ``session`` ("default", "long_context") or
        None. ``session.rpc.model.get_current`` is experimental in SDK 1.0.28."""
        current = await session.rpc.model.get_current()
        tier = current.context_tier
        return None if tier is None else str(tier.value)

    def _sdk_tool(self, definition: ToolDef) -> Any:
        async def run(invocation: Any) -> Any:
            return self._result(text_result_for_llm=await definition.handler(invocation))

        return self._tool(
            name=definition.name,
            description=definition.description,
            handler=run,
            parameters=definition.parameters,
            skip_permission=definition.skip_permission,
        )

    async def stop(self) -> None:
        await self._client.stop()

    async def force_stop(self) -> None:
        await self._client.force_stop()


def real_client(options: ClientOptions) -> ClientLike:
    """The module adapter's SDK import site (IQ uses ``iq.runtime._sdk_bindings``)."""
    from copilot import CopilotClient, RuntimeConnection, Tool, ToolResult
    from copilot.generated.rpc import PermissionDecisionReject

    client = CopilotClient(
        connection=RuntimeConnection.for_stdio(path=options.runtime),
        github_token=options.token,
        use_logged_in_user=options.token is None,
        mode="empty",
        base_directory=options.home,
        log_level="none",
        env=dict(options.env),
    )
    return _SdkClient(client, Tool, ToolResult, PermissionDecisionReject)


class _Refuse(Exception):
    """A refusal before anything was sent: becomes a ``not_sent`` reply."""

    def __init__(self, error_class: str, message: str) -> None:
        super().__init__(message)
        self.error_class, self.message = error_class, message


@dataclass
class _StreamDeltas:
    """Private redaction buffer for one call, with separate message and reasoning streams."""

    chunks: dict[tuple[str, str], list[str]] = field(default_factory=dict, repr=False)
    channels: dict[str, list[str]] = field(default_factory=dict, repr=False)
    arrivals: list[str] = field(default_factory=list, repr=False)
    chars: int = 0
    overflow: bool = False
    heartbeat_pending: bool = False

    def add(self, kind: str, data: Mapping[str, Any]) -> bool:
        delta = data.get("deltaContent")
        if self.overflow or not isinstance(delta, str) or not delta:
            return False
        stream_id = data.get(_DELTA_IDS[kind])
        key = (kind, stream_id if isinstance(stream_id, str) else "")
        parts = self.chunks.setdefault(key, [])
        self.chars += len(delta) + (len(key[1]) if not parts else 0)
        if self.chars > _MAX_DELTA_CHARS or len(self.chunks) > _MAX_DELTA_STREAMS:
            self.overflow = True
            self.chunks.clear()
            self.channels.clear()
            self.arrivals.clear()
            return False
        parts.append(delta)
        self.channels.setdefault(kind, []).append(delta)
        self.arrivals.append(delta)
        return True

    def issue(self, redactor: Redactor) -> str | None:
        if self.overflow:
            return "the reply exceeded the streaming redaction scan limit"
        for parts in chain(self.chunks.values(), self.channels.values(), (self.arrivals,)):
            text = "".join(parts)
            if redactor.text(text) != text:
                return "the streamed reply reflected a key"
        return None


@dataclass
class _State:
    """One exchange's session, the history the adapter has seen, and the handlers it holds."""

    client: ClientLike
    queue: asyncio.Queue[Any] = field(default_factory=asyncio.Queue)
    stream: _StreamDeltas | None = None
    message_ids: OrderedDict[str, None] = field(default_factory=OrderedDict, repr=False)
    message_id_chars: int = 0
    session: SessionLike | None = None
    unsubscribe: Callable[[], None] | None = None
    tool_names: frozenset[str] = frozenset()
    max_prompt_tokens: int | None = None
    context_window_tokens: int | None = None
    max_output_tokens: int | None = None  # of the last request ``_guard_context`` checked
    long_confirmed: bool = False  # the runtime confirmed the session on the long tier
    tier_note: str | None = None  # why a requested long tier was not in force; first reply only
    history: tuple[Message, ...] = ()
    pending: dict[str, asyncio.Future[str]] = field(default_factory=dict)
    # (tool_call_id -> (tool_name, arguments)) of the handler invocations of the current call
    calls: dict[str, tuple[str, Any]] = field(default_factory=dict)
    releasing: asyncio.Task[None] | None = None
    # charges a call already billed for a summariser usage inside a compaction span that was still
    # open at its boundary; the span's later ``session.compaction_complete`` carries the same charge
    booked_open: list[Decimal] = field(default_factory=list)

    def repeated_message(self, message_id: object) -> bool:
        """Remember recent final-message IDs across turns within the exchange."""
        if not isinstance(message_id, str) or not 0 < len(message_id) <= _MAX_MESSAGE_ID_CHARS:
            return False
        if message_id in self.message_ids:
            return True
        self.message_ids[message_id] = None
        self.message_id_chars += len(message_id)
        while (
            len(self.message_ids) > _MAX_MESSAGE_IDS
            or self.message_id_chars > _MAX_MESSAGE_ID_CHARS
        ):
            oldest, _ = self.message_ids.popitem(last=False)
            self.message_id_chars -= len(oldest)
        return False


class _ToolCallLost(Exception):
    """A pending handler was already finished (cancelled by the SDK): its result has no taker."""


@dataclass(frozen=True)
class _Creds:
    redactor: Redactor
    token: str | None = field(repr=False)
    gh_login: bool
    gh_dir: str | None
    runtime: str | None
    env: Mapping[str, str] = field(repr=False)


@dataclass
class _Call:
    request: TurnRequest
    digest: str
    index: int
    effort: str
    started: float
    deadline: float
    reservation: str
    sent: bool = False


def _same(a: Message, b: Message) -> bool:
    return (a.role, a.text, a.tool_calls, a.tool_call_id) == (
        b.role,
        b.text,
        b.tool_calls,
        b.tool_call_id,
    )


def _plan_first(request: TurnRequest) -> tuple[str, str]:
    """(system text, user text) of a first request: system messages and exactly one user."""
    rest = [m for m in request.messages if m.role != "system"]
    if len(rest) != 1 or rest[0].role != "user":
        raise _Refuse("HistoryMismatch", "a first request needs exactly one user message")
    system = "\n\n".join(m.text for m in request.messages if m.role == "system")
    return system, rest[0].text


def _plan_next(request: TurnRequest, state: _State) -> tuple[dict[str, str], str | None]:
    """(answers by tool_call_id, user text to send) of a later request; refuses, changing
    nothing, unless the request extends the history by exactly the pending answers."""
    messages, seen = request.messages, state.history
    if len(messages) < len(seen) or not all(_same(a, b) for a, b in zip(seen, messages)):
        raise _Refuse("HistoryMismatch", "the request does not extend the history seen")
    if frozenset(t.name for t in request.tools) != state.tool_names:
        raise _Refuse("HistoryMismatch", "the request's tools differ from the session's")
    answers: dict[str, str] = {}
    user: str | None = None
    for message in messages[len(seen) :]:
        if message.role == "tool" and user is None and message.tool_call_id is not None:
            if message.tool_call_id in answers:
                raise _Refuse("ToolResultMismatch", "a tool call has more than one result")
            answers[message.tool_call_id] = message.text
        elif message.role == "user" and user is None:
            user = message.text
        else:
            raise _Refuse("HistoryMismatch", "the request's tail is not tool results, then a user")
    if answers.keys() != state.pending.keys():
        raise _Refuse("ToolResultMismatch", "tool results do not match the calls issued")
    if not answers and user is None:
        raise _Refuse("HistoryMismatch", "the request adds nothing to send")
    return answers, user


def _listed_efforts(value: object) -> frozenset[str]:
    return (
        frozenset(e for e in value if isinstance(e, str))
        if isinstance(value, list)
        else frozenset()
    )


def _seat_catalogue(models: list[dict[str, Any]]) -> dict[str, frozenset[str]]:
    catalogue: dict[str, frozenset[str]] = {}
    for row in models:
        name = row.get("id")
        if isinstance(name, str):
            policy = row.get("policy")
            if policy is not None and (
                not isinstance(policy, dict) or policy.get("state") != "enabled"
            ):
                catalogue[name] = frozenset()
            else:
                catalogue.setdefault(name, _listed_efforts(row.get("supportedReasoningEfforts")))
    return catalogue


def _check_model(models: list[dict[str, Any]], model: str, effort: str) -> dict[str, Any]:
    efforts = _seat_catalogue(models).get(model)
    if efforts is None:
        raise _Refuse("ModelUnavailable", f"the runtime does not list {model}")
    if effort not in efforts:
        raise _Refuse("EffortUnavailable", f"{model} does not support effort {effort}")

    row = next(item for item in models if item.get("id") == model)
    capabilities = row.get("capabilities")
    limits = capabilities.get("limits") if isinstance(capabilities, dict) else None
    return limits if isinstance(limits, dict) else {}


def _positive_limit(limits: dict[str, Any], key: str) -> int | None:
    value = limits.get(key)
    return value if type(value) is int and value > 0 else None


def _token_prices(models: list[dict[str, Any]], model: str) -> dict[str, Any] | None:
    """The seat's ``billing.tokenPrices`` for ``model``; None where it lists none."""
    row = next((item for item in models if item.get("id") == model), {})
    billing = row.get("billing")
    prices = billing.get("tokenPrices") if isinstance(billing, dict) else None
    return prices if isinstance(prices, dict) else None


def _long_listing(
    models: list[dict[str, Any]], model: str
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The seat's ``billing.tokenPrices`` and its ``longContext`` tier for ``model``; None where
    the seat lists no long tier."""
    prices = _token_prices(models, model)
    tier = prices.get("longContext") if prices is not None else None
    if prices is None or not isinstance(tier, dict):
        return None
    return prices, tier


def _long_budget(models: list[dict[str, Any]], model: str) -> int | None:
    """The long tier's prompt budget the seat lists for ``model``: ``maxPromptTokens``, else its
    deprecated alias ``contextMax``, at ``billing.tokenPrices.longContext``; None where the seat
    lists no long tier or the value is not a positive int."""
    listing = _long_listing(models, model)
    if listing is None:
        return None
    tier = listing[1]
    return _positive_limit(tier, "maxPromptTokens") or _positive_limit(tier, "contextMax")


_USD_PER_AI_CREDIT = Decimal("0.01")
# "cachePrice" is the SDK's deprecated alias of "cacheReadPrice"
_INPUT_PRICES = (
    "inputPrice",
    "cacheReadPrice",
    "cachePrice",
    "cacheWritePrice",
    "cacheWrite1hPrice",
)


def _usd_per_batch_million(value: object) -> Decimal | None:
    """A listed price in AI credits per batch, as USD per batch of one million-token units
    (``credits x USD 0.01 x 1,000,000``): divide by the batch size for USD per million tokens.
    Exact; None where it is not a finite non-negative number (a bool is not one)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    credits = Decimal(str(value))
    if not credits.is_finite() or credits < 0:
        return None
    return credits * _USD_PER_AI_CREDIT * 1_000_000


def _price_over_rates(
    listed: dict[str, Any], label: str, batch: int, top: tuple[Decimal, Decimal]
) -> str | None:
    """Why a listed price of ``listed`` (the ``label`` tier's prices) is no bound for the hold,
    else None: an input-side price over ``top[0]`` or the output price over ``top[1]`` (USD per
    million tokens), or one that is not a usable price. Only listed prices are checked."""
    for name in (*_INPUT_PRICES, "outputPrice"):
        if name not in listed:
            continue
        scaled = _usd_per_batch_million(listed[name])
        if scaled is None:
            return f"the {label} {name} is not a usable price"
        limit = top[1] if name == "outputPrice" else top[0]
        if scaled > limit * batch:  # exact: no division by the batch size
            return (
                f"the {label} {name} is USD {scaled / batch} per million tokens, "
                f"over the hold's {limit}"
            )
    return None


def _long_price_problem(
    models: list[dict[str, Any]], model: str, top: tuple[Decimal, Decimal]
) -> str | None:
    """Why the seat's listed prices do not bound a call by the hold, else None. The long tier's
    and the default tier's input-side prices must be no dearer than ``top[0]`` and the output
    prices than ``top[1]`` (the rates the hold is priced at, USD per million tokens); the batch
    size and the long tier's ``inputPrice`` and ``outputPrice`` must be listed (the default
    tier's prices only where listed). ``billing.multiplier`` is not read."""
    listing = _long_listing(models, model)
    if listing is None:
        return "the seat lists no long-tier prices"
    prices, tier = listing
    batch = _positive_limit(prices, "batchSize")
    if batch is None:
        return "the seat's price batchSize is not a positive integer"
    for name in ("inputPrice", "outputPrice"):
        if name not in tier:
            return f"the seat lists no long-tier {name}"
    return _price_over_rates(tier, "long-tier", batch, top) or _price_over_rates(
        prices, "default-tier", batch, top
    )


def _default_price_problem(
    models: list[dict[str, Any]], model: str, top: tuple[Decimal, Decimal]
) -> str | None:
    """Why the seat's listed default-tier prices are over the hold's rates or lack a usable
    batch size, else None (where the seat lists no ``billing.tokenPrices``)."""
    prices = _token_prices(models, model)
    if prices is None:
        return None
    batch = _positive_limit(prices, "batchSize")
    if batch is None:
        return "the seat's price batchSize is not a positive integer"
    return _price_over_rates(prices, "default-tier", batch, top)


def _effective_window(state: _State) -> tuple[int | None, str]:
    if state.context_window_tokens is not None or state.max_prompt_tokens is not None:
        return state.context_window_tokens, "the seat's"
    return min(TOKEN_LIMITS.values()), "the lowest known"


def _guard_context(request: TurnRequest, state: _State, model: str | None = None) -> None:
    state.max_output_tokens = request.max_output_tokens  # read by ``prompt_admits``
    estimate = prompt_tokens_estimate(len(dump_json(dataclasses.asdict(request)).encode()), model)
    if state.max_prompt_tokens is not None and estimate > state.max_prompt_tokens:
        raise _Refuse(
            "ContextTooLong",
            f"estimated input exceeds the seat's {state.max_prompt_tokens:,}-token limit",
        )
    window, limit_source = _effective_window(state)
    if window is not None and estimate + request.max_output_tokens > window:
        raise _Refuse(
            "ContextTooLong",
            f"estimated input and output exceed {limit_source} {window:,}-token window",
        )


def _usage_data(records: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((r["data"] for r in records if r["type"] == USAGE), None)


def _routing_error(turn: Turn, records: list[dict[str, Any]], model: str) -> str | None:
    if turn.reported_model != model:
        return MODEL_MISMATCH
    data = _usage_data(records) or {}
    if data.get("isByok") is True:
        return BYOK_ROUTED
    return AUTO_ROUTED if data.get("isAuto") is True else None


def _normal(arguments: Any) -> Any:
    """Arguments as the parser reads them (floats as Decimal, an absent value as {})."""
    return load_json(dump_json({} if arguments is None else arguments))


def _calls_match(turn: Turn, calls: Mapping[str, tuple[str, Any]]) -> bool:
    """Every parsed tool call was invoked, with the same name and arguments, and nothing else."""
    if calls.keys() != {c.call_id for c in turn.tool_calls}:
        return False
    try:
        for call in turn.tool_calls:
            name, arguments = calls[call.call_id]
            if call.bad_arguments is not None:
                same = dump_json(arguments) == call.bad_arguments
            else:
                same = _normal(arguments) == call.arguments
            if name != call.name or not same:
                return False
    except TurnError:
        return False
    return True


def _is_scrubbable(value: str) -> bool:
    """An absolute path of more than three characters; anything shorter or relative would erase
    ordinary text ("." or "/")."""
    return len(value) > 3 and (
        value.startswith(("/", "\\")) or value[1:3] == ":\\" or value[1:3] == ":/"
    )


def _paths_in(text: str, paths: list[str]) -> str:
    """``text`` without any of ``paths``, raw, repr-escaped, slash-flipped, in any case."""
    forms: set[str] = set()
    for path in paths:
        if path:
            escaped = repr(path)[1:-1]
            forms |= {path, escaped, path.replace("\\", "/"), path.replace("/", "\\")}
            forms |= {escaped.replace("\\", "/")}
    if not forms:
        return text
    pattern = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
    # whole segments only: "/home/jan" is not replaced inside "/home/janet" or "/home/jan.doe";
    # a sentence's closing "." or "," after the path does not count as part of it
    whole = f"(?:{pattern})(?:(?<=[\\\\/])|(?!\\.?{_SEGMENT}))"
    return re.sub(whole, "<path>", text, flags=re.IGNORECASE)


def _home_free(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The records with the text of each ``session.error`` free of home directories: the runtime's
    error names local files (``redact.home_paths``). Every other event is kept as observed."""
    return [
        {**r, "data": {k: home_paths(v) if isinstance(v, str) else v for k, v in r["data"].items()}}
        if r["type"] == SESSION_ERROR
        else r
        for r in records
    ]


class CopilotAdapter:
    """Every construction runs the R2 gate; the environment is read when ``auth`` is first read
    (executor init) or at the first ``complete``, whichever comes first."""

    def __init__(  # noqa: PLR0913 - keyword-only adapter and transport options
        self,
        model: ModelSpec,
        ruling: Path,
        *,
        environ: Mapping[str, str] | None = None,
        clock: Callable[[], float] = time.time,
        rulings_root: Path | None = None,
        client_factory: ClientFactory = real_client,
        idle_s: float | None = None,
        overall_s: float = OVERALL_S,
        long_context: bool = False,
        streaming: bool = False,
    ) -> None:
        """``long_context`` opens the session on the seat's long-context tier where the price
        covers it and the seat lists it (``_long_tier``); only a run asks for it.
        ``streaming`` opts into SDK deltas and the shorter default idle watchdog."""
        self._gate = check_live_gate(model, ruling, rulings_root=rulings_root)  # first
        if not isinstance(streaming, bool):
            raise TypeError("streaming must be a bool")
        default_idle = min(STREAM_IDLE_S, overall_s) if streaming else IDLE_S
        self.config_id = model.config_id
        self._ruling = Path(ruling)
        self._model = model
        self._environ = environ  # None: os.environ, read only at the first complete
        self._clock = clock
        self._factory = client_factory
        self._idle_s = default_idle if idle_s is None else idle_s
        self._overall_s = overall_s
        self._long_context = long_context
        self._streaming = streaming
        self._cached: _Creds | None = None
        self._states: dict[str, _State] = {}
        self._exchanges: set[asyncio.Task[Any]] = set()
        self._teardowns: set[asyncio.Task[None]] = set()
        self._notes: list[str] = []  # release failures; close() raises them
        self._close_notes: list[str] = []  # close_lock-owned; never mutated by loop thread
        self._close_lock = threading.Lock()  # strictly outer to _lock; never taken off close()
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._closed = False
        self._stopping = False
        self._released = False

    @property
    def ruling(self) -> Path | None:
        return self._ruling

    @property
    def auth(self) -> str:
        """The credential in use: ``token``, ``gh-login`` or ``none`` (never a value)."""
        creds = self._credentials()
        if creds.token is not None:
            return "token"
        return "gh-login" if creds.gh_login else "none"

    @property
    def gate(self) -> GateResult:
        return self._gate

    async def seat_models(self) -> dict[str, frozenset[str]]:
        """Read the runtime catalogue in an isolated client without creating a model session."""
        creds = self._credentials()
        if creds.runtime is None or (creds.token is None and creds.gh_dir is None):
            return {}
        with TemporaryDirectory(prefix="credit-os-copilot-seat-") as home:
            client = self._factory(ClientOptions(creds.runtime, creds.token, home, creds.env))
            try:
                async with asyncio.timeout(15):
                    await client.start()
                    return _seat_catalogue(await client.list_models())
            finally:
                if await _attempt("stop", client.stop(), _STOP_S) is not None:
                    await _attempt("force_stop", client.force_stop(), _FORCE_S)

    # -------------------------------------------------------- synchronous side

    def _credentials(self) -> _Creds:
        """Redactor, token, runtime path and runtime environment, read once; None for a missing
        token, or for a runtime variable that is unset or not an existing regular file."""
        if self._cached is None:
            environ = os.environ if self._environ is None else self._environ
            runtime = environ.get(COPILOT_RUNTIME_VARIABLE) or None
            if runtime is not None and not Path(runtime).is_file():
                runtime = None
            token = environ.get(_TOKEN_VARIABLE) or None
            gh_login = token is None and environ.get(COPILOT_GH_LOGIN_VARIABLE) == "1"
            runtime_env = runtime_environment(environ)
            gh_dir = None
            if gh_login:
                # ponytail: resolved once from the launching PATH; a gh planted earlier on that
                # PATH is still the one found (ceiling: the launching environment is trusted).
                gh = shutil.which("gh", path=environ.get("PATH"))
                if gh is not None:
                    gh_dir = os.path.dirname(os.path.abspath(gh))  # absolute; symlinks not followed
                    path = runtime_env.get("PATH")
                    runtime_env["PATH"] = gh_dir + (os.pathsep + path if path else "")
            self._cached = _Creds(
                Redactor.from_environ(environ),
                token,
                gh_login,
                gh_dir,
                runtime,
                runtime_env,
            )
        return self._cached

    def _not_sent(self, error_class: str, message: str, started: float) -> AdapterReply:
        return AdapterReply(
            "not_sent", None, None, None, error_class, None, started, self._clock(),
            message=message,
        )  # fmt: skip

    def _ensure_loop_locked(self) -> asyncio.AbstractEventLoop:
        if self._loop is None:
            loop = asyncio.new_event_loop()
            ready = threading.Event()
            loop.call_soon(ready.set)
            self._thread = threading.Thread(
                target=self._run, args=(loop,), daemon=True, name="copilot-adapter"
            )
            self._loop = loop
            self._thread.start()
            ready.wait()
        return self._loop

    @staticmethod
    def _run(loop: asyncio.AbstractEventLoop) -> None:
        asyncio.set_event_loop(loop)
        loop.run_forever()

    @staticmethod
    def _refusal(
        creds: _Creds, request: TurnRequest, digest: str, reservation_id: str
    ) -> tuple[str, str] | None:
        """The (error class, message) of a refusal before anything is sent, or None."""
        if creds.token is None and not creds.gh_login:
            return (
                "KeyMissing",
                f"{_TOKEN_VARIABLE} is not set or empty, and {COPILOT_GH_LOGIN_VARIABLE} is not 1",
            )
        if creds.token is None and creds.gh_dir is None:
            return (
                "KeyMissing",
                f"{COPILOT_GH_LOGIN_VARIABLE}=1 but gh is not on PATH; or set {_TOKEN_VARIABLE}",
            )
        if not _DIGEST.fullmatch(digest) or not _DIGEST.fullmatch(reservation_id):
            return "InvalidDigest", "the invocation digest or reservation id is not a name"
        if not 1 <= request.max_output_tokens <= MAX_OUTPUT_TOKENS:
            return (
                "MaxOutputTooLarge",
                f"max_output_tokens {request.max_output_tokens} outside 1..{MAX_OUTPUT_TOKENS}",
            )
        return None

    def _await_exchange(
        self,
        future: concurrent.futures.Future[AdapterReply],
        loop: asyncio.AbstractEventLoop,
        call: _Call,
    ) -> AdapterReply:
        # the only teardown step on the reply's path is abort() after a timeout
        try:
            return future.result(timeout=self._overall_s + _ABORT_S + _OUTER_SLACK_S)
        except concurrent.futures.TimeoutError:
            if not loop.is_closed():
                future.cancel()
                try:
                    loop.call_soon_threadsafe(self._release, call.digest)
                except RuntimeError:
                    log.debug("release after timeout on closed loop: close() already released it")
            unsent = _CLOSED_MSG if self._closed else "OverallTimeout: the exchange timed out"
            error_class, text = OVERALL_TIMEOUT, "the exchange outlasted its overall bound"
        except concurrent.futures.CancelledError:
            unsent = _CLOSED_MSG
            error_class, text = ADAPTER_CLOSED, "the adapter was closed during the call"
        if not call.sent:
            return self._not_sent(PRE_SEND_FAILURE, unsent, call.started)
        return AdapterReply(
            "sent_unknown", None, None, None, error_class, None, call.started, self._clock(),
            message=text,
        )  # fmt: skip

    def complete(
        self,
        request: TurnRequest,
        *,
        invocation_digest: str,
        call_index: int,
        reservation_id: str,
    ) -> AdapterReply:
        """One model call: send what the exchange needs and wait for the call's boundary."""
        started = self._clock()
        creds = self._credentials()
        redactor, token, runtime = creds.redactor, creds.token, creds.runtime
        if self._closed:
            return self._not_sent(PRE_SEND_FAILURE, "AdapterClosed: the adapter is closed", started)
        if (
            refusal := self._refusal(creds, request, invocation_digest, reservation_id)
        ) is not None:
            return self._not_sent(*refusal, started)
        if runtime is None:
            return self._not_sent(
                "RuntimeMissing",
                f"{COPILOT_RUNTIME_VARIABLE} is not set to an existing file",
                started,
            )
        try:
            effort = effort_for(self._model, request.effort)
        except ProviderConfigError as error:
            return self._not_sent(type(error).__name__, redactor.text(str(error)), started)
        environ = os.environ if self._environ is None else self._environ
        private = (str(Path(runtime).parent), *(environ.get(n, "") for n in _PROFILE_VARIABLES))
        options = ClientOptions(runtime, token, "", creds.env, private)
        with self._lock:
            if self._closed:
                return self._not_sent(
                    PRE_SEND_FAILURE, "AdapterClosed: the adapter is closed", started
                )
            loop = self._ensure_loop_locked()
            deadline = loop.time() + self._overall_s
            call = _Call(
                request, invocation_digest, call_index, effort, started, deadline, reservation_id
            )
            future = asyncio.run_coroutine_threadsafe(self._exchange(call, options, redactor), loop)
        return self._await_exchange(future, loop, call)

    def drain_compactions(self, invocation_digest: str) -> tuple[Compaction, ...]:
        """The compaction events still queued for a kept exchange, taken off its queue: what the
        runtime reported after the last call's boundary, when the module no longer needs the
        session. Best effort: an exchange already released, an adapter closed or a loop that does
        not answer within the bound gives nothing (documented fail-open: a compaction that began
        and never reported its end is disclosed by the loop as uncharged)."""
        with self._lock:
            if self._loop is None or self._closed:
                return ()
            loop = self._loop
            future = asyncio.run_coroutine_threadsafe(self._drain(invocation_digest), loop)
        try:
            return future.result(timeout=_OUTER_SLACK_S)
        except (concurrent.futures.TimeoutError, concurrent.futures.CancelledError):
            if not loop.is_closed():
                future.cancel()
            log.warning(
                "the compaction drain for an exchange did not answer within %.0f s; what it "
                "held is not read (a start without an end is disclosed as uncharged)",
                _OUTER_SLACK_S,
            )
            return ()

    def release(self, invocation_digest: str) -> None:
        """The module under this digest has ended for good: stop its runtime now, not at
        ``close()``. Callable from any thread (it only schedules ``_release`` on the loop thread,
        where every ``_states`` write happens; ``long_tier_in_force`` and
        ``long_tier_budget`` read it from other threads), idempotent, and a no-op for an unknown
        digest or after ``close()``. It does not wait for the teardown: that runs in the
        background under the usual bounds, and a failure goes to ``self._notes``, which
        ``close()`` raises. A later
        ``complete`` under the digest is refused with ``ExchangeExists`` while the teardown runs and
        ``SessionMissing`` after it (call_index > 0); a call_index 0 after it opens a fresh
        exchange, as a first call does. Drain the compactions first: a released session gives
        none. Do not call it while a call under the same digest is in flight: the executor
        calls it only after the module's last call returns, and a release during the digest's own
        open can leave a session created on a stopped client."""
        with self._lock:
            if self._loop is None or self._closed:
                return
            try:
                self._loop.call_soon_threadsafe(self._release, invocation_digest)
            except RuntimeError:  # the loop closed between the check and here: close() released it
                log.debug("release of an exchange after the loop closed: close() already did it")

    def long_tier_in_force(self, invocation_digest: str) -> bool:
        """True only while this digest's exchange holds a session the runtime confirmed on the long
        tier (``_confirm_tier``): false before its first call, after a fallback to the default tier,
        for an unpinned session and after ``release``. Read-only and callable from any thread: it
        is one dict lookup and one attribute read, and the loop thread only ever sets the flag
        True once, before the first send. ``long_tier_budget`` builds on it to size a
        module's source reads."""
        state = self._states.get(invocation_digest)
        return state is not None and state.long_confirmed and state.releasing is None

    def long_tier_budget(self, invocation_digest: str) -> int | None:
        """The long prompt budget (tokens) this digest's later calls are guarded with
        (``_guard_context``), while ``long_tier_in_force``; else None."""
        if not self.long_tier_in_force(invocation_digest):
            return None
        state = self._states.get(invocation_digest)
        return None if state is None else state.max_prompt_tokens

    def prompt_admits(self, invocation_digest: str) -> int | None:
        """The most input tokens this digest's next call's ``_guard_context`` admits: the smaller
        of the prompt limit and the effective window less the output of the last request checked
        (the window term needs one). None when neither term is available or the exchange is unknown
        or released. Read-only and callable from any thread, like ``long_tier_budget``."""
        state = self._states.get(invocation_digest)
        if state is None or state.releasing is not None:
            return None
        limits = [] if state.max_prompt_tokens is None else [state.max_prompt_tokens]
        window, _ = _effective_window(state)
        output = state.max_output_tokens
        if window is not None and output is not None:
            limits.append(window - output)
        return min(limits) if limits else None

    async def _drain(self, digest: str) -> tuple[Compaction, ...]:
        state = self._states.get(digest)
        if state is None or state.releasing is not None:
            return ()
        records: list[dict[str, Any]] = []
        while not state.queue.empty():
            item = state.queue.get_nowait()
            if item is not _INVOKED and item is not _HEARTBEAT:
                records.append(event_record(item))
        return _net_of_booked(state, compactions(dump_json(records)))

    @staticmethod
    def _run_on_loop(
        loop: asyncio.AbstractEventLoop, make_coro: Callable[[], Any], timeout: float
    ) -> list[str] | None:
        future: concurrent.futures.Future[list[str]] = concurrent.futures.Future()
        tasks: list[asyncio.Task[list[str]]] = []
        timed_out = threading.Event()

        def on_done(task: asyncio.Task[list[str]]) -> None:
            if not future.done() and not task.cancelled():
                exc = task.exception()
                future.set_result(task.result()) if exc is None else future.set_exception(exc)

        def start() -> None:
            if not timed_out.is_set() and future.set_running_or_notify_cancel():
                tasks.append(loop.create_task(make_coro()))
                tasks[0].add_done_callback(on_done)
                if timed_out.is_set():
                    tasks[0].cancel()

        loop.call_soon_threadsafe(start)
        try:
            return future.result(timeout=timeout)
        except concurrent.futures.TimeoutError:
            timed_out.set()
            future.cancel()
            if tasks:
                try:
                    loop.call_soon_threadsafe(tasks[0].cancel)
                except RuntimeError:
                    log.debug("loop closed before task cancel")
            return None

    @staticmethod
    def _stop_loop(loop: asyncio.AbstractEventLoop, thread: threading.Thread) -> None:
        if thread.is_alive() and loop.is_running():
            try:
                loop.call_soon_threadsafe(loop.stop)
            except RuntimeError:
                log.debug("loop stopped before call_soon_threadsafe(loop.stop)")

    @staticmethod
    def _drain_stopped_loop(loop: asyncio.AbstractEventLoop) -> None:
        try:
            asyncio.get_running_loop()
            return
        except RuntimeError:
            pass
        for _ in range(10):
            for task in (pending := asyncio.all_tasks(loop)):
                task.cancel()
            loop.call_soon(loop.stop)
            loop.run_forever()
            if not pending:
                break

    def _teardown_loop(
        self, loop: asyncio.AbstractEventLoop, thread: threading.Thread
    ) -> list[str]:
        if not (thread.is_alive() and loop.is_running()):
            return []
        notes = self._run_on_loop(loop, self._shutdown, _teardown_budget() + _CLOSE_SLACK_S)
        if notes is None:
            notes = ["release exceeded its budget; clients force-stopped"]
            if thread.is_alive() and loop.is_running():
                forced = self._run_on_loop(loop, self._force_all, _FORCE_S + _CLOSE_SLACK_S)
                notes += ["force_stop did not finish"] if forced is None else forced
            if thread.is_alive() and loop.is_running():
                self._run_on_loop(loop, self._cancel_pending, _CLOSE_SLACK_S)
        self._stop_loop(loop, thread)
        return notes

    def close(self) -> None:
        """Release every exchange (concurrently, within one exchange's teardown budget), force-stop
        what is left, stop the loop and join its thread. Idempotent once released; a call after
        a failed release retries it. Release failures are raised, after everything else was
        released."""
        with self._close_lock:
            self._close_locked()

    def _close_locked(self) -> None:
        with self._lock:
            self._closed = True
            if self._released:
                return
            loop, thread = self._loop, self._thread
            if loop is None or thread is None:
                self._released = True
                return
        join_timeout = max(_JOIN_S, _CLOSE_SLACK_S) if self._stopping else _JOIN_S
        if not self._stopping:
            self._close_notes.extend(self._teardown_loop(loop, thread))
            self._stopping = True
        else:
            self._stop_loop(loop, thread)
        if thread.is_alive():
            thread.join(timeout=join_timeout)
        if thread.is_alive():
            raise RuntimeError(
                "; ".join([*self._close_notes, *self._notes, "the loop thread did not stop"])
            )
        if not loop.is_closed():
            self._drain_stopped_loop(loop)
            loop.close()
        notes, self._close_notes[:], self._notes[:] = [*self._close_notes, *self._notes], [], []
        with self._lock:
            self._released = True
        if notes:
            raise RuntimeError("; ".join(notes))

    # -------------------------------------------------------- the loop side

    async def _cancel_pending(self) -> list[str]:
        others = asyncio.all_tasks() - {asyncio.current_task()}
        for task in others:
            task.cancel()
        if others:
            await asyncio.wait(others, timeout=_CLOSE_SLACK_S / 2)
        await asyncio.sleep(0)
        return []

    async def _shutdown(self) -> list[str]:
        for state in list(self._states.values()):
            for future in state.pending.values():
                future.cancel()
        for task in list(self._exchanges):
            task.cancel()
        await asyncio.sleep(0)
        for digest in list(self._states):
            self._release(digest)
        timed_out = False
        if self._teardowns:
            _, pending = await asyncio.wait(set(self._teardowns), timeout=_teardown_budget())
            timed_out = bool(pending)
        notes = await self._force_all()
        if timed_out:
            notes.insert(0, "release exceeded its budget; clients force-stopped")
        await self._cancel_pending()
        notes, self._notes = [*self._notes, *notes], []
        return notes

    async def _force_all(self) -> list[str]:
        """force_stop every client whose release has not finished."""
        notes = []
        for state in list(self._states.values()):
            if (
                note := await _attempt("force_stop", state.client.force_stop(), _FORCE_S)
            ) is not None:
                notes.append(note)
        return notes

    def _release(self, digest: str) -> None:
        """Start the release of an exchange in the background (loop thread only). The state
        stays registered until its client is stopped."""
        state = self._states.get(digest)
        if state is None or state.releasing is not None:
            return
        state.stream = None
        if state.unsubscribe is not None:
            state.unsubscribe()
        for future in state.pending.values():
            future.cancel()
        task = asyncio.get_running_loop().create_task(self._drop(digest, state))
        state.releasing = task
        self._teardowns.add(task)
        task.add_done_callback(self._teardowns.discard)

    async def _drop(self, digest: str, state: _State) -> None:
        """Disconnect, stop, and on a failed stop force_stop. Failures go to ``self._notes``,
        which ``close()`` raises: the reply that ended the exchange has already been returned."""
        try:
            notes = [
                await _attempt(
                    "disconnect",
                    state.session.disconnect() if state.session else None,
                    _DISCONNECT_S,
                ),
                await _attempt("stop", state.client.stop(), _STOP_S),
            ]
            if notes[1] is not None:
                notes.append(await _attempt("force_stop", state.client.force_stop(), _FORCE_S))
            self._notes += [n for n in notes if n is not None]
        finally:
            if self._states.get(digest) is state:
                del self._states[digest]

    def _post(self, state: _State, item: Any) -> None:
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        if here is self._loop:
            self._enqueue(state, item)
        elif self._loop is not None:
            self._loop.call_soon_threadsafe(self._enqueue, state, item)

    def _enqueue(self, state: _State, item: Any) -> None:
        """Keep the stream buffer, replay tracking and queue on the same loop."""
        if self._streaming and item is not _INVOKED:
            kind = item.type.value
            if kind in _DELTA_IDS:
                self._stream_heartbeat(state, kind, item.data.to_dict())
                return
            if kind == MESSAGE and state.repeated_message(item.data.to_dict().get("messageId")):
                return
        state.queue.put_nowait(item)

    @staticmethod
    def _stream_heartbeat(state: _State, kind: str, data: Mapping[str, Any]) -> None:
        stream = state.stream
        if stream is None or not stream.add(kind, data) or stream.heartbeat_pending:
            return
        stream.heartbeat_pending = True
        state.queue.put_nowait(_HEARTBEAT)

    def _tool_def(self, spec: Any, state: _State) -> ToolDef:
        async def handler(invocation: Any) -> str:
            call_id = str(invocation.tool_call_id)
            if getattr(invocation, "agent_id", None):
                raise ValueError("sub-agent tool calls are not served")
            if call_id in state.pending:
                raise ValueError("a tool call id was issued twice")
            future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
            state.pending[call_id] = future
            state.calls[call_id] = (str(invocation.tool_name), invocation.arguments)
            self._post(state, _INVOKED)
            return await future

        return ToolDef(spec.name, spec.description, handler, dict(spec.parameters))

    async def _open(
        self, call: _Call, options: ClientOptions, system: str, deadline: float
    ) -> _State:
        home = Path.cwd() / ".copilot-home" / call.digest / call.reservation
        try:
            home.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            raise _Refuse("HomeExists", "HomeExists") from None
        client = self._factory(dataclasses.replace(options, home=str(home)))
        state = _State(client)
        self._states[call.digest] = state
        try:
            async with asyncio.timeout_at(deadline):
                await client.start()
                model = self._model.model
                models = await client.list_models()
                limits = _check_model(models, model, call.effort)
                default = (
                    _positive_limit(limits, "max_prompt_tokens"),
                    _positive_limit(limits, "max_context_window_tokens") or TOKEN_LIMITS.get(model),
                )
                state.max_prompt_tokens, state.context_window_tokens = default
                tier = self._long_tier(state, models)
                if not tier:
                    self._warn_default_prices(models)
                _guard_context(call.request, state, self._model.model)
                tools = [self._tool_def(spec, state) for spec in call.request.tools]
                state.tool_names = frozenset(t.name for t in tools)
                # Each provider exchange needs a separate budget hold.
                state.session = await client.create_session(
                    model=self._model.model,
                    reasoning_effort=call.effort,
                    system_message={"mode": "replace", "content": system},
                    tools=tools,
                    available_tools=["custom:*"],
                    on_permission_request=reject_permission,
                    streaming=self._streaming,
                    infinite_sessions={"enabled": False},
                    autopilot={"continuation_enabled": False},
                    session_id=call.digest,
                    **tier,
                )
                # subscribed before the tier read: nothing the runtime emits in between is lost
                state.unsubscribe = state.session.on(lambda event: self._on_event(state, event))
                if tier:
                    await self._confirm_tier(call, state, default)
        except BaseException:
            self._release(call.digest)
            raise
        return state

    def _long_tier(self, state: _State, models: list[dict[str, Any]]) -> dict[str, str]:
        """The ``create_session`` option that pins the long tier, and the state's limits for it:
        the seat's long prompt budget alone (the window is that plus the output, which the seat
        has already counted). Only where this adapter was asked for it, the seat lists a budget
        (bounded by ``reservation_context_tokens`` when the price sets one) and its listed
        long-tier prices are no dearer than the hold's rates; else nothing and the default limits
        stand."""
        config = self._model.config_id
        if not self._long_context or (budget := _long_budget(models, self._model.model)) is None:
            return {}
        held = price_of(config).reservation_context_tokens
        if covers_long_context(config):
            if held is None:
                return {}
            if budget > held:
                log.warning(
                    "not pinning the long context tier (%s): the seat's long budget %s tokens is "
                    "over the hold's %s",
                    config,
                    f"{budget:,}",
                    f"{held:,}",
                )
                return {}
        elif held is not None:
            return {}
        problem = _long_price_problem(models, self._model.model, reservation_rates(config))
        if problem is not None:
            log.warning("not pinning the long context tier (%s): %s", config, problem)
            return {}
        state.max_prompt_tokens, state.context_window_tokens = budget, None
        return {"context_tier": LONG_CONTEXT}

    def _warn_default_prices(self, models: list[dict[str, Any]]) -> None:
        """A session on the default tier is held at the table's rates; where the seat lists dearer
        default prices, say so once for the session (documented fail-open: the session opens and
        the hold's bound is what is enforced)."""
        config = self._model.config_id
        problem = _default_price_problem(models, self._model.model, reservation_rates(config))
        if problem is not None:
            log.warning(
                "the hold assumes the table's rates (%s) but %s; the session opens on the "
                "default tier",
                config,
                problem,
            )

    async def _confirm_tier(
        self, call: _Call, state: _State, default: tuple[int | None, int | None]
    ) -> None:
        """Read the tier the runtime put the new session on, before anything is sent. If it is not
        the long tier, or the read fails or times out, fall back to the default tier's limits and
        guard the request again: an over-limit request is refused ``not_sent``. Documented
        fail-open of the read (it only ever tightens the limits): the reason is logged, put in the
        refusal's message or on the first reply (``tier_note``). It is not kept in ``self._notes``,
        which ``close()`` raises."""
        assert state.session is not None
        try:
            seen = await asyncio.wait_for(state.client.context_tier(state.session), _TIER_READ_S)
        except Exception as error:  # noqa: BLE001 - recorded below, see the docstring
            reason = f"the session's context tier could not be read ({type(error).__name__})"
        else:
            if seen == LONG_CONTEXT:
                state.long_confirmed = True
                return
            reason = f"the session is on the {seen!r} context tier, not {LONG_CONTEXT!r}"
        note = f"{reason}; the default tier's limits apply"
        log.warning("%s (%s)", note, self._model.config_id)
        state.max_prompt_tokens, state.context_window_tokens = default
        state.tier_note = note
        try:
            _guard_context(call.request, state, self._model.model)
        except _Refuse as refusal:
            raise _Refuse(refusal.error_class, f"{refusal.message}; {note}") from None

    def _on_event(self, state: _State, event: Any) -> None:
        if not getattr(event, "agent_id", None):  # a sub-agent's events are not this call's
            self._post(state, event)

    async def _exchange(
        self, call: _Call, options: ClientOptions, redactor: Redactor
    ) -> AdapterReply:
        if self._closed:
            return self._not_sent(PRE_SEND_FAILURE, _CLOSED_MSG, call.started)
        if (task := asyncio.current_task()) is not None:
            self._exchanges.add(task)
        try:
            return await self._run_exchange(call, options, redactor)
        finally:
            if task is not None:
                self._exchanges.discard(task)

    async def _run_exchange(
        self, call: _Call, options: ClientOptions, redactor: Redactor
    ) -> AdapterReply:
        try:
            answers: dict[str, str]
            nudge: str | None
            if call.index == 0:
                if call.digest in self._states:
                    raise _Refuse("ExchangeExists", "this exchange already has a session")
                system, first_user = _plan_first(call.request)
                state = await self._open(call, options, system, call.deadline)
                answers, nudge = {}, first_user
            else:
                found = self._states.get(call.digest)
                if found is None or found.releasing is not None:
                    raise _Refuse("SessionMissing", "no session for this exchange; never resent")
                state = found
                answers, nudge = _plan_next(call.request, state)
                _guard_context(call.request, state, self._model.model)
            if self._closed:
                self._release(call.digest)
                raise _Refuse(PRE_SEND_FAILURE, _CLOSED_MSG)
            call.sent = True
            state.calls.clear()
            state.stream = _StreamDeltas() if self._streaming else None
            await self._deliver(state, answers, nudge, call.deadline)
            records, timeout = await self._collect(state, call.deadline)
            reply = await self._settle(call, state, records, timeout, redactor)
            if call.index == 0:
                reply = self._with_note(reply, state.tier_note)
            # read back as the parser reads a body: the runtime's charge is a JSON float on the wire
            reported = _net_of_booked(state, compactions(dump_json(records)))
            return dataclasses.replace(reply, compactions=reported) if reported else reply
        except _Refuse as refusal:  # nothing was sent; a live exchange is left as it is
            return self._not_sent(refusal.error_class, refusal.message, call.started)
        except _ToolCallLost:
            return self._failed(call, TOOL_CALL_LOST, "a pending tool handler was cancelled")
        except asyncio.CancelledError:
            if not call.sent:
                return self._failed(call, PRE_SEND_FAILURE, _CLOSED_MSG, sent=False)
            raise
        except TimeoutError:
            return self._failed(
                call,
                OVERALL_TIMEOUT if call.sent else PRE_SEND_FAILURE,
                "the exchange timed out" if call.sent else "OverallTimeout: the exchange timed out",
                sent=call.sent,
            )
        except Exception as error:  # noqa: BLE001 - released, and reported as a reply
            cls = ADAPTER_ERROR if call.sent else PRE_SEND_FAILURE
            scrubbed = _ABSOLUTE_PATH.sub("<path>", self._scrub(str(error), options))
            text = f"{cls}: {type(error).__name__}: {scrubbed}"
            return self._failed(call, cls, _snippet(redactor, text), sent=call.sent)

    def _scrub(self, text: str, options: ClientOptions) -> str:
        """``text`` without the runtime path, the exchange's home or the working directory."""
        values = [options.runtime, options.home, str(Path.cwd()), *options.private_paths]
        text = _paths_in(text, [v for v in values if _is_scrubbable(v)])
        return _WINDOWS_PATH.sub("<path>", text)

    def _failed(
        self, call: _Call, error_class: str, text: str, *, sent: bool = True
    ) -> AdapterReply:
        self._release(call.digest)
        if not sent:
            return self._not_sent(error_class, text, call.started)
        return AdapterReply(
            "sent_unknown", None, None, None, error_class, None, call.started, self._clock(),
            message=text,
        )  # fmt: skip

    async def _deliver(
        self, state: _State, answers: dict[str, str], nudge: str | None, deadline: float
    ) -> None:
        if any(future.done() for future in state.pending.values()):
            raise _ToolCallLost  # the SDK finished a handler: its result would go nowhere
        for call_id, text in answers.items():
            state.pending.pop(call_id).set_result(text)
        if nudge is not None:
            assert state.session is not None
            async with asyncio.timeout_at(deadline):
                await state.session.send(nudge)

    async def _collect(
        self, state: _State, deadline: float
    ) -> tuple[list[dict[str, Any]], str | None]:
        """The call's event records up to its boundary, and the timeout class if it timed out."""
        loop = asyncio.get_running_loop()
        records: list[dict[str, Any]] = []
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0:
                return records, OVERALL_TIMEOUT
            try:
                item = await asyncio.wait_for(state.queue.get(), min(self._idle_s, remaining))
            except TimeoutError:
                return records, OVERALL_TIMEOUT if remaining <= self._idle_s else IDLE_TIMEOUT
            if item is _HEARTBEAT:
                if state.stream is not None:
                    state.stream.heartbeat_pending = False
                continue
            if item is not _INVOKED:
                records.append(event_record(item))
            if _boundary(records, state.calls):
                return records, None

    async def _settle(
        self,
        call: _Call,
        state: _State,
        records: list[dict[str, Any]],
        timeout: str | None,
        redactor: Redactor,
    ) -> AdapterReply:
        stream, state.stream = state.stream, None
        stream_issue = stream.issue(redactor) if stream is not None else None
        body = dump_json(_home_free(records)).encode("utf-8")
        if timeout is not None:
            assert state.session is not None
            raw = _REFLECTED_RAW if stream_issue is not None else redactor.bytes_(body)
            failure = await _attempt("abort", state.session.abort(), _ABORT_S)
            reply = self._timeout_reply(call, body, raw, timeout, redactor)
            self._release(call.digest)
            return self._with_note(reply, failure)
        if stream_issue is not None:
            reply = AdapterReply(
                "sent_unknown", None, _REFLECTED_RAW, 200, "KeyReflected", None,
                call.started, self._clock(), message=stream_issue,
            )  # fmt: skip
            loaded = cast(list[dict[str, Any]], load_json(body.decode("utf-8")))
            reply = self._with_collected_usage(call, loaded, reply, completed=True)
            self._release(call.digest)
            return reply
        return self._settle_sent(call, state, records, body, redactor)

    def _settle_sent(
        self,
        call: _Call,
        state: _State,
        records: list[dict[str, Any]],
        body: bytes,
        redactor: Redactor,
    ) -> AdapterReply:
        raw = redactor.bytes_(body)
        finished = self._clock()
        loaded = cast(list[dict[str, Any]], load_json(body.decode("utf-8")))
        outcome, raw, dropped_ids = self._parse_or_sum(call, loaded, body, redactor)
        if isinstance(outcome, AdapterReply):
            return dataclasses.replace(outcome, finished_at=finished)
        if isinstance(outcome, ProviderError):
            if outcome.error_class == "KeyReflected":
                raw = _REFLECTED_RAW
            elif outcome.error_class == "UnparsableReply":
                raw = _UNPARSABLE_RAW
            self._release(call.digest)
            return _reply_from_error(outcome, raw, 200, {}, call.started, finished)
        _drop_compacted_calls(state, dropped_ids)
        wrong = _routing_error(outcome, records, self._model.model)
        if wrong is None and not _calls_match(outcome, state.calls):
            wrong = TOOL_CALL_MISMATCH
        if wrong is None and state.pending.keys() == {c.call_id for c in outcome.tool_calls}:
            # the exchange goes on: the loop may answer the calls or nudge with a user message
            state.history = (
                *call.request.messages,
                Message("assistant", outcome.text, outcome.tool_calls),
            )
            return self._ok(call, outcome, raw, finished)
        self._release(call.digest)
        if wrong is None:
            return self._ok(call, outcome, raw, finished)
        message = f"the reply was refused: {wrong}"
        if outcome.usage == Usage() and outcome.billed_usd is None:
            # no counts and no charge: which charge was paid is unknown, as in the other paths
            return AdapterReply(
                "sent_unknown", None, raw, 200, wrong, None, call.started, finished,
                message=message,
            )  # fmt: skip
        return AdapterReply(
            "sent_usage", None, raw, 200, wrong, None, call.started, finished,
            outcome.usage, outcome.billed_usd,
            message=message,
        )  # fmt: skip

    def _parse_or_sum(
        self,
        call: _Call,
        loaded: list[dict[str, Any]],
        body: bytes,
        redactor: Redactor,
    ) -> tuple[Turn | ProviderError | AdapterReply, bytes, frozenset[str]]:
        raw = redactor.bytes_(body)
        compacted = _compaction_turn(loaded, self._model.model)
        if compacted is not None:
            turn_records, summed_usage, summed_billed, dropped_ids = compacted
            if (state := self._states.get(call.digest)) is not None:
                state.booked_open.extend(_open_span_charges(loaded))
            if raw != body or _joined_message_changed(loaded, redactor):
                msg = _KEY_REFLECTED_COMPACTION_MSG  # never body text
                err = ProviderError(
                    ErrorKind.SENT_CHARGE_USAGE, "KeyReflected", msg, 200,
                    summed_usage, summed_billed,
                )  # fmt: skip
                return err, _REFLECTED_RAW, dropped_ids
            outcome = parse("copilot", 200, dump_json(turn_records).encode("utf-8"), {}, redactor)
            if isinstance(outcome, ProviderError) and outcome.error_class == "KeyReflected":
                raw = _REFLECTED_RAW
                outcome = dataclasses.replace(outcome, kind=ErrorKind.SENT_CHARGE_USAGE)
            if isinstance(outcome, Turn) or (
                isinstance(outcome, ProviderError) and outcome.kind is ErrorKind.SENT_CHARGE_USAGE
            ):
                outcome = dataclasses.replace(outcome, usage=summed_usage, billed_usd=summed_billed)
            return outcome, raw, dropped_ids
        summed = _summed_usages(loaded)
        if summed is not None:  # more than one model request: settled at the sum of their charges
            self._release(call.digest)
            if _joined_message_changed(loaded, redactor):  # as parse_events checks the joined text
                raw = _REFLECTED_RAW
            reply = AdapterReply(
                "sent_usage", None, _REFLECTED_RAW if raw != body else raw, 200,
                _summed_class(loaded, self._model.model), None, call.started, call.started, *summed,
                message="the call held more than one model request; their charges are summed",
            )  # fmt: skip
            return reply, raw, frozenset()
        return parse("copilot", 200, body, {}, redactor), raw, frozenset()

    @staticmethod
    def _with_note(reply: AdapterReply, note: str | None) -> AdapterReply:
        if note is None:
            return reply
        return dataclasses.replace(reply, message="; ".join(filter(None, [reply.message, note])))

    @staticmethod
    def _ok(call: _Call, turn: Turn, raw: bytes, finished: float) -> AdapterReply:
        return AdapterReply(
            "ok", turn, raw, 200, None, None, call.started, finished, turn.usage, turn.billed_usd
        )  # fmt: skip

    def _timeout_reply(
        self,
        call: _Call,
        body: bytes,
        raw: bytes,
        timeout: str,
        redactor: Redactor,
    ) -> AdapterReply:
        if raw != body:  # a key is in the events so far: none of them is kept
            raw = _REFLECTED_RAW
        # read back as the parser reads a body: a charge written 100.0 is the integer 100
        records = cast(list[dict[str, Any]], load_json(body.decode("utf-8")))
        if _joined_message_changed(records, redactor):
            raw = _REFLECTED_RAW  # a key split across messages: none of them is kept
        reply = AdapterReply(
            "sent_unknown", None, raw, None, timeout, None, call.started, self._clock(),
            message=f"no further event within the {timeout} bound",
        )  # fmt: skip
        return self._with_collected_usage(call, records, reply)

    def _with_collected_usage(
        self,
        call: _Call,
        records: list[dict[str, Any]],
        reply: AdapterReply,
        *,
        completed: bool = False,
    ) -> AdapterReply:
        state = self._states.get(call.digest)
        booked_open = [] if state is None else state.booked_open
        tallied = _timeout_usages(records, self._model.model, booked_open, completed=completed)
        if tallied is None:
            return reply
        usage, billed_usd = tallied
        return dataclasses.replace(reply, kind="sent_usage", usage=usage, billed_usd=billed_usd)


def _timeout_usages(
    records: list[dict[str, Any]],
    model: str,
    booked_open: list[Decimal],
    *,
    completed: bool = False,
) -> tuple[Usage, Decimal | None] | None:
    """Tally usage for a timeout or withheld stream, excluding completed compaction charges."""
    usage_indices = [i for i, r in enumerate(records) if r["type"] == USAGE]
    if not usage_indices or not _timeout_spans_readable(records, booked_open, usage_indices[0]):
        return None
    if any(r["type"] in (COMPACTION_START, COMPACTION_COMPLETE) for r in records):
        return _timeout_compaction_usages(records, usage_indices, model, completed=completed)
    if len(usage_indices) > 1:
        return _summed_usages(records)
    data = records[usage_indices[0]]["data"]
    if (
        data.get("aiCreditsStatus", "complete") != "complete"
        or data.get("finishReason") in _TOOL_FINISH
    ):
        return None
    try:
        counts = _usage(data)
    except _BadReply:
        return None
    billed = _billed_usd(data)
    return (counts, billed) if billed is not None or counts != Usage() else None


def _timeout_spans_readable(
    records: list[dict[str, Any]], booked_open: list[Decimal], first_usage: int
) -> bool:
    """Check completion charges, including those already booked by an earlier call."""
    pending = booked_open.copy()
    possible_replays: set[Decimal] = set()
    span_open = False
    for index, record in enumerate(records):
        if pending and record["type"] == USAGE:
            usage_charge = _billed_usd(record["data"])
            if usage_charge is not None and usage_charge in pending:
                possible_replays.add(usage_charge)
        if record["type"] == COMPACTION_START:
            if span_open or pending:
                return False
            span_open = True
        if record["type"] != COMPACTION_COMPLETE:
            continue
        data = record["data"]
        charge = _compaction_usd(data)
        if pending:
            # An equal earlier usage may be a replay of the already-booked summariser.
            if charge is None or charge not in pending or charge in possible_replays:
                return False
            pending.remove(charge)
        elif not span_open and first_usage < index:
            return False  # usage before an unmatched completion from outside this call
        elif charge is None and (
            data.get("success") is not False or isinstance(data.get("compactionTokensUsed"), dict)
        ):
            return False
        span_open = False
    return True


def _timeout_compaction_usages(
    records: list[dict[str, Any]],
    usage_indices: list[int],
    model: str,
    *,
    completed: bool = False,
) -> tuple[Usage, Decimal] | None:
    events = [records[i]["data"] for i in usage_indices]
    spans = _compaction_spans(records, usage_indices)
    verified = _compaction_charges(events, model)
    completions = _timeout_completion_indices(records)
    if spans is None or verified is None or completions is None:
        return None
    charges, _ = verified
    by_index = dict(zip(usage_indices, charges, strict=True))
    for start, end, charge in spans:
        inside = [i for i in by_index if start < i < end]
        if not inside:
            continue
        matches = [i for i in inside if by_index[i] == charge]
        attempt = records[end]["data"].get("compactionAttemptId")
        if len(matches) != 1 or attempt != records[start]["data"].get("compactionAttemptId"):
            return None
        if isinstance(attempt, str) and completions.get(attempt, end) != end:
            return None  # only the first completion per attempt reaches the ledger
        del by_index[matches[0]]  # this charge is already on the compaction completion
    if not by_index:
        return None  # D1562: no usage of its own arrived; unknown, hold kept
    if records[next(reversed(by_index))]["data"].get("finishReason") in _TOOL_FINISH:
        # A completed call can use the normal compaction accounting for the tool turn.
        compacted = _compaction_turn(records, model) if completed else None
        return (compacted[1], compacted[2]) if compacted is not None else None
    counts = _sum_usage_counts([records[i]["data"] for i in by_index])
    return None if counts is None else (counts, exact_sum(by_index.values()))


def _timeout_completion_indices(records: list[dict[str, Any]]) -> dict[str, int] | None:
    """Locate each first completion and refuse a replay with a different reported charge."""
    first: dict[str, int] = {}
    for index, record in enumerate(records):
        if record["type"] != COMPACTION_COMPLETE:
            continue
        data = record["data"]
        attempt = data.get("compactionAttemptId")
        if not isinstance(attempt, str):
            continue
        previous = first.setdefault(attempt, index)
        if previous != index and _compaction_usd(records[previous]["data"]) != _compaction_usd(
            data
        ):
            return None
    return first


def _sum_usage_counts(events: list[dict[str, Any]]) -> Usage | None:
    try:
        counts = [dataclasses.asdict(_usage(data)) for data in events]
    except _BadReply:
        return None
    fields = {
        name: None if any(c[name] is None for c in counts) else sum(c[name] for c in counts)
        for name in counts[0]
    }
    return Usage(**fields)


def _compaction_charges(
    events: list[dict[str, Any]], model: str
) -> tuple[list[Decimal], Usage] | None:
    if any(
        d.get("model") != model
        or d.get("isByok") is True
        or d.get("isAuto") is True
        or d.get("aiCreditsStatus", "complete") != "complete"
        for d in events
    ):
        return None
    ids = [rid for rid in map(_request_id, events) if rid is not None]
    charges = [_billed_usd(data) for data in events]
    if len(ids) != len(set(ids)) or any(charge is None for charge in charges):
        return None
    summed_usage = _sum_usage_counts(events)
    if summed_usage is None:
        return None
    return [c for c in charges if c is not None], summed_usage


def _drop_compacted_calls(state: _State, dropped_ids: frozenset[str]) -> None:
    """Drop pre-compaction tool calls discarded when foreground compaction resumed the turn."""
    for call_id in dropped_ids:
        state.calls.pop(call_id, None)
        if (future := state.pending.pop(call_id, None)) is not None and not future.done():
            future.cancel()


_TOOL_COMPLETE = "tool.execution_complete"


def _is_truncated_tool_recovery(record: dict[str, Any]) -> bool:
    """True when the Copilot CLI intercepted a tool call truncated at the output token limit
    (without calling our external handler) so the session can run a recovery turn."""
    if record.get("type") != _TOOL_COMPLETE:
        return False
    data = record.get("data")
    if not isinstance(data, dict) or data.get("success") is not False:
        return False
    telemetry = data.get("toolTelemetry")
    props = telemetry.get("properties") if isinstance(telemetry, dict) else None
    if (
        isinstance(props, dict)
        and str(props.get("wasTruncatedByOutputLimit", "")).lower() == "true"
    ):
        return True
    error = data.get("error")
    message = error.get("message") if isinstance(error, dict) else None
    return (
        isinstance(message, str) and "truncated by the model output token limit" in message.lower()
    )


def _has_internal_recovery(records: list[dict[str, Any]], *, before: int | None = None) -> bool:
    """Whether ``records`` contains an explicit Copilot CLI internal recovery signal (foreground
    compaction or an output-limit-truncated tool call before ``before``)."""
    limit = len(records) if before is None else before
    return any(
        i < limit and (r["type"] == COMPACTION_START or _is_truncated_tool_recovery(r))
        for i, r in enumerate(records)
    )


def _compaction_spans(
    records: list[dict[str, Any]], usage_indices: list[int]
) -> list[tuple[int, int, Decimal | None]] | None:
    open_at: set[int] = set()
    spans: list[tuple[int, int, Decimal | None]] = []
    start_idx: int | None = None
    active = False
    for i, r in enumerate(records):
        t = r["type"]
        if t == COMPACTION_START:
            start_idx, active = i, True
        elif t == COMPACTION_COMPLETE:
            if start_idx is not None:
                spans.append((start_idx, i, _compaction_usd(r["data"])))
            start_idx, active = None, False
        elif t == USAGE and active:
            open_at.add(i)
            active = False
    ok = all(
        u0 in open_at
        or any(
            records[i]["type"] in (COMPACTION_START, COMPACTION_COMPLETE)
            or _is_truncated_tool_recovery(records[i])
            for i in range(u0 + 1, u1)
        )
        for u0, u1 in pairwise(usage_indices)
    )
    return spans if ok else None


def _last_recovery_index(records: list[dict[str, Any]], before: int) -> int:
    return max(
        (
            i
            for i, r in enumerate(records)
            if i < before and (r["type"] == COMPACTION_COMPLETE or _is_truncated_tool_recovery(r))
        ),
        default=-1,
    )


_KEY_REFLECTED_COMPACTION_MSG = (
    "the call held a compaction and its reply reflected a key; the reply is withheld"
)


def _open_span_charges(records: list[dict[str, Any]]) -> list[Decimal]:
    """The charge of the summariser usage inside a compaction span still open at the end of
    ``records`` (a start whose complete has not arrived): ``_compaction_turn`` bills it in this
    call, and the complete that closes the span later carries the same charge."""
    open_start = None
    for i, r in enumerate(records):
        if r["type"] == COMPACTION_START:
            open_start = i
        elif r["type"] == COMPACTION_COMPLETE:
            open_start = None
    if open_start is None:
        return []
    for r in records[open_start + 1 :]:
        if r["type"] == USAGE:
            charge = _billed_usd(r["data"])
            return [] if charge is None else [charge]
    return []


def _net_of_booked(state: _State, reported: tuple[Compaction, ...]) -> tuple[Compaction, ...]:
    """``reported`` with each completed compaction whose charge an earlier call already billed
    (``state.booked_open``) set to zero, once per recorded charge, so it is booked exactly once."""
    out: list[Compaction] = []
    for c in reported:
        if c.kind == "complete" and c.usd is not None and c.usd in state.booked_open:
            state.booked_open.remove(c.usd)
            c = dataclasses.replace(c, usd=Decimal(0))  # billed in the call that saw its usage
        out.append(c)
    return tuple(out)


def _compaction_turn(
    records: list[dict[str, Any]], model: str
) -> tuple[list[dict[str, Any]], Usage, Decimal, frozenset[str]] | None:
    """When Copilot CLI runs an internal recovery sub-turn (foreground compaction or an
    output-limit-truncated tool call) that emits an extra ``assistant.usage`` inside one call,
    isolate the resumed turn's events while booking every readable charge (without double-counting
    a charge already carried on ``session.compaction_complete``). Returns None to fail closed if
    any usage has an unreadable charge, duplicate request id, or routing mismatch."""
    usage_indices = [i for i, r in enumerate(records) if r["type"] == USAGE]
    if len(usage_indices) < 2 or not _has_internal_recovery(records, before=usage_indices[-1]):
        return None
    spans = _compaction_spans(records, usage_indices)
    if spans is None:
        return None
    events = [records[i]["data"] for i in usage_indices]
    verified = _compaction_charges(events, model)
    if verified is None:
        return None
    charges, _ = verified
    prev_usage_idx, last_usage_idx = usage_indices[-2], usage_indices[-1]
    billed: list[Decimal] = []
    kept: list[dict[str, Any]] = []
    for idx, charge, event in zip(usage_indices, charges, events):
        match = next((k for k, (s, e, c) in enumerate(spans) if s < idx < e and c == charge), None)
        if match is not None:
            spans.pop(match)  # already booked by handoff._charge via reply.compactions
        else:
            billed.append(charge)
            kept.append(event)
    # Counts come from exactly the usages whose charges are billed here. Every usage can match
    # a span only when the resumed turn itself is booked by a compaction record; then there is
    # nothing to bill or count (Usage() is the empty count the caller already treats as unread).
    summed_usage = _sum_usage_counts(kept) if kept else Usage()
    if summed_usage is None:
        return None
    cutoff = max(prev_usage_idx, _last_recovery_index(records, last_usage_idx))
    turn_records = [r for i, r in enumerate(records) if r["type"] == SESSION_ERROR or i > cutoff]
    kept_tools = {
        cid
        for r in turn_records
        if r["type"] == TOOL_START and isinstance((cid := r["data"].get("toolCallId")), str)
    }
    dropped_tools = frozenset(
        cid
        for r in records
        if r["type"] == TOOL_START
        and isinstance((cid := r["data"].get("toolCallId")), str)
        and cid not in kept_tools
    )
    return turn_records, summed_usage, exact_sum(billed), dropped_tools


def _summed_usages(records: list[dict[str, Any]]) -> tuple[Usage, Decimal] | None:
    """The counts and the charge of a call that held more than one ``assistant.usage`` event
    (more than one model request): each count summed (None where any event lacks it) and the
    charges added exactly. None when there is at most one event or any charge is unreadable
    (``_billed_usd`` None), is marked by ``aiCreditsStatus`` as not complete (as
    ``copilot._compaction_usd`` reads it), two events share a request id (one request delivered
    twice) or the last asks for tool calls (a further request may have been charged): which
    requests were paid is then unknown."""
    events = [r["data"] for r in records if r["type"] == USAGE]
    if len(events) < 2:
        return None
    if any(d.get("aiCreditsStatus", "complete") != "complete" for d in events):
        return None
    ids = [rid for rid in map(_request_id, events) if rid is not None]
    if len(ids) != len(set(ids)) or events[-1].get("finishReason") in _TOOL_FINISH:
        return None
    charges = [_billed_usd(data) for data in events]
    if any(charge is None for charge in charges):
        return None
    try:
        counts = [dataclasses.asdict(_usage(data)) for data in events]
    except _BadReply:
        return None
    fields = {
        name: None if any(c[name] is None for c in counts) else sum(c[name] for c in counts)
        for name in counts[0]
    }
    return Usage(**fields), exact_sum(c for c in charges if c is not None)


def _joined_message_changed(records: list[dict[str, Any]], redactor: Redactor) -> bool:
    """Whether the redactor's text check changes the ``assistant.message`` contents joined, as
    ``parse_events`` checks them: a key split across messages is whole only when joined."""
    joined = "".join(
        r["data"]["content"]
        for r in records
        if r["type"] == MESSAGE and isinstance(r["data"].get("content"), str)
    )
    return redactor.text(joined) != joined


def _summed_class(records: list[dict[str, Any]], model: str) -> str:
    """The error class of a summed call: the routing class of any of its usage events (as
    ``_routing_error`` names it for one), else ``SECOND_MODEL_REQUEST``."""
    events = [r["data"] for r in records if r["type"] == USAGE]
    if any(d.get("model") != model for d in events):
        return MODEL_MISMATCH
    if any(d.get("isByok") is True for d in events):
        return BYOK_ROUTED
    return AUTO_ROUTED if any(d.get("isAuto") is True for d in events) else SECOND_MODEL_REQUEST


async def _attempt(name: str, step: Awaitable[None] | None, bound: float) -> str | None:
    """Run one release step (abort, disconnect, stop, force_stop) within its bound.

    Documented fail-open: teardown failures ride on reply.message into the call record when the
    step is on the reply's path (abort); the background release keeps them in the adapter's
    notes, which close() raises. The decided reply is never replaced by a release failure."""
    if step is None:
        return None
    try:
        await asyncio.wait_for(step, bound)
    except Exception as error:  # noqa: BLE001 - returned as a note, see above
        return f"{name} failed: {type(error).__name__}"
    return None


def _boundary(records: list[dict[str, Any]], calls: Mapping[str, tuple[str, Any]]) -> bool:
    """The call is complete: a session error, a session.idle or a second usage event (outside
    internal recovery such as foreground compaction or an output-limit-truncated tool call); or
    usage and, for a tool turn, every announced handler invoked and its tool.execution_start."""
    kinds = [r["type"] for r in records]
    recovering = _has_internal_recovery(records)
    if (
        SESSION_ERROR in kinds
        or "session.idle" in kinds
        or (not recovering and kinds.count(USAGE) > 1)
    ):
        return True
    usage_indices = [i for i, kind in enumerate(kinds) if kind == USAGE]
    data = (
        records[usage_indices[-1]]["data"] if recovering and usage_indices else _usage_data(records)
    )
    if data is None:
        return False
    announced = data.get("numToolCalls")
    if isinstance(announced, int) and not isinstance(announced, bool) and announced > 0:
        resumed = recovering and len(usage_indices) >= 2
        start_after = (
            max(usage_indices[-2], _last_recovery_index(records, usage_indices[-1]))
            if resumed
            else -1
        )
        starts = {
            r["data"].get("toolCallId")
            for i, r in enumerate(records)
            if i > start_after and r["type"] == TOOL_START
        }
        return (
            len(starts) >= announced and starts <= calls.keys()
            if resumed
            else len(calls) >= announced and starts >= calls.keys()
        )
    # a tool turn that announces no count: parse names it, nothing else will come
    return data.get("finishReason") in _TOOL_FINISH
