"""One POST per call to an approved outside MCP server (spec 2026-07-28); no retry."""

import json
import logging
import math
import queue
import re
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal, DecimalException
from typing import Any, Literal

from deploy_workflow.iq import outbound, safelog
from deploy_workflow.iq.mcp_servers import Server
from deploy_workflow.research import webfetch

PROTOCOL = "2026-07-28"
MAX_REPLY = 256 * 1024
SOCKET_TIMEOUT_S = 10.0
READ_TIMEOUT_S = SOCKET_TIMEOUT_S
TOTAL_TIMEOUT_S = 30.0
MAX_MCP_NAME_BYTES = outbound.MAX_MCP_NAME_BYTES
LEFT_OUT = "Tools not listed because each needs a request header this client does not send: {n}"
MORE = "This server has more tools. Only its first page is listed."

_LOG = logging.getLogger(__name__)
_META = {
    "io.modelcontextprotocol/protocolVersion": PROTOCOL,
    "io.modelcontextprotocol/clientCapabilities": {},
}
_JSON = "application/json"
_STREAM = "text/event-stream"
_ANNOTATION = "x-mcp-header"
Code = Literal["fetch_refused", "unsupported_reply", "rpc_error", "bad_reply"]
_DNS_WORKERS = 4
_DNS_SEMAPHORE = threading.BoundedSemaphore(_DNS_WORKERS)
_DNS_LOCK = threading.Lock()
_DNS_THREADS: list[threading.Thread] = []


class McpRefused(Exception):
    """A request or reply the client refuses; it holds its code and nothing else."""

    def __init__(self, code: Code) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Wire:
    resolver: webfetch.Resolver
    connect: Callable[[webfetch.ConnectionTarget], Any] | None
    clock: Callable[[], float]
    new_id: Callable[[], str]


@dataclass
class _DnsResult:
    addrs: list[str] | None = None
    error: BaseException | None = None
    cancelled: bool = False
    done: threading.Event = field(default_factory=threading.Event)


_DNS_QUEUE: queue.Queue[tuple[str, webfetch.Resolver, _DnsResult]] = queue.Queue()


def wire() -> Wire:
    return Wire(webfetch.system_resolver, None, time.monotonic, lambda: uuid.uuid4().hex)


def _reject_constant(token: str) -> Any:
    raise ValueError(f"invalid JSON constant: {token}")


def _decimal_json(value: Decimal) -> str:
    if not value.is_finite():
        raise ValueError("non-finite decimal")
    as_float = float(value)
    if (
        math.isfinite(as_float)
        and Decimal(str(as_float)) == value
        and value.is_signed() == (math.copysign(1.0, as_float) < 0)
    ):
        return json.dumps(as_float)
    return str(value)


def _canonical_scalar(value: object) -> str | None:
    encoded: str | None = None
    if value is None:
        encoded = "null"
    elif type(value) is bool:
        encoded = "true" if value else "false"
    elif type(value) is int:
        encoded = str(value)
    elif type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite float")
        encoded = json.dumps(value)
    elif type(value) is Decimal:
        encoded = _decimal_json(value)
    elif type(value) is str:
        encoded = json.dumps(value, ensure_ascii=False)
    return encoded


def _canonical(value: object) -> str:
    scalar = _canonical_scalar(value)
    if scalar is not None:
        return scalar
    if type(value) is list:
        return "[" + ",".join(_canonical(item) for item in value) + "]"
    if type(value) is dict:
        for key in value:
            if type(key) is not str:
                raise TypeError("object key must be str")
        items = sorted(value.items(), key=lambda pair: pair[0])
        body = ",".join(
            f"{json.dumps(key, ensure_ascii=False)}:{_canonical(item)}" for key, item in items
        )
        return "{" + body + "}"
    raise TypeError(f"not JSON serialisable: {type(value).__name__}")


def _canonical_reply(value: object) -> str:
    encoded = _canonical(value)
    if len(encoded.encode("utf-8")) > MAX_REPLY:
        raise McpRefused("bad_reply")
    return encoded


mcp_name = outbound.mcp_name


def _remove_dns_worker(thread: threading.Thread) -> None:
    with _DNS_LOCK:
        _DNS_THREADS[:] = [item for item in _DNS_THREADS if item is not thread and item.is_alive()]


class _CaptureDnsError:
    """Transfer any worker-thread resolver exception onto ``box.error`` for the caller."""

    def __init__(self, box: _DnsResult) -> None:
        self._box = box
        self.dying = False

    def __enter__(self) -> None:
        return None

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        exc: BaseException | None,
        _tb: object,
    ) -> bool:
        if exc is None:
            return False
        self._box.error = exc
        self.dying = not isinstance(exc, Exception)
        return True


def _dns_worker_loop() -> None:
    me = threading.current_thread()
    try:
        while True:
            host, resolver, box = _DNS_QUEUE.get()
            capture = _CaptureDnsError(box)
            try:
                with capture:
                    if not box.cancelled:
                        box.addrs = list(resolver(host))
            finally:
                if capture.dying:
                    _remove_dns_worker(me)
                box.done.set()
                _DNS_QUEUE.task_done()
                _DNS_SEMAPHORE.release()
            if capture.dying:
                return
    finally:
        _remove_dns_worker(me)


def _ensure_dns_workers() -> None:
    with _DNS_LOCK:
        _DNS_THREADS[:] = [thread for thread in _DNS_THREADS if thread.is_alive()]
        while len(_DNS_THREADS) < _DNS_WORKERS:
            thread = threading.Thread(
                target=_dns_worker_loop,
                name=f"iq-mcp-dns-{len(_DNS_THREADS)}",
                daemon=True,
            )
            thread.start()
            _DNS_THREADS.append(thread)


def _resolve_with_deadline(
    host: str, resolver: webfetch.Resolver, deadline: float, clock: Callable[[], float]
) -> list[str]:
    remaining = deadline - clock()
    if remaining <= 0 or not _DNS_SEMAPHORE.acquire(timeout=remaining):
        raise TimeoutError("DNS resolution timed out")
    box = _DnsResult()
    queued = False
    try:
        if deadline - clock() > 0:
            _ensure_dns_workers()
            _DNS_QUEUE.put((host, resolver, box))
            queued = True
    finally:
        if not queued:
            _DNS_SEMAPHORE.release()
    if not queued:
        raise TimeoutError("DNS resolution timed out")
    wait_for = deadline - clock()
    if wait_for <= 0 or not box.done.wait(timeout=wait_for) or clock() > deadline:
        box.cancelled = True
        raise TimeoutError("DNS resolution timed out")
    if box.error is not None:
        raise box.error
    if box.addrs is None:
        raise OSError("DNS resolution failed")
    return box.addrs


def _deadline_clock(clock: Callable[[], float], started_box: list[float]) -> Callable[[], float]:
    def tracked() -> float:
        now = clock()
        if not started_box:
            started_box.append(now)
        return now

    return tracked


class _HeaderCheckedConnection:
    def __init__(self, inner: Any, seen_ct: list[list[str]]) -> None:
        self._inner = inner
        self._seen_ct = seen_ct

    def request(
        self,
        method: str,
        url: str,
        body: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self._inner.request(method, url, body=body, headers=headers)

    def getresponse(self) -> Any:
        response = self._inner.getresponse()
        raw_headers = getattr(response, "headers", None)
        get_all = getattr(raw_headers, "get_all", None)
        if callable(get_all):
            self._seen_ct[:] = [list(get_all("Content-Type") or ())]
        return response

    def close(self) -> None:
        self._inner.close()


def _post(
    server: Server, wire: Wire, method: str, params: dict[str, Any]
) -> tuple[str, bytes, str | None]:
    if not isinstance(server, Server) or server.state != "approved":
        raise McpRefused("fetch_refused")
    headers = {
        "Accept": f"{_JSON}, {_STREAM}",
        "Accept-Encoding": "identity",
        "MCP-Protocol-Version": PROTOCOL,
        "Mcp-Method": method,
    }
    if method == "tools/call":
        headers["Mcp-Name"] = mcp_name(params["name"])
    request_id = wire.new_id()
    payload = _canonical(
        {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
    ).encode("utf-8")
    timeout_s = TOTAL_TIMEOUT_S
    started_box: list[float] = []
    tracked_clock = _deadline_clock(wire.clock, started_box)
    seen_ct: list[list[str]] = []
    inner_connect = wire.connect or webfetch._pinned_json_post_connection

    def checked_connect(target: webfetch.ConnectionTarget) -> _HeaderCheckedConnection:
        return _HeaderCheckedConnection(inner_connect(target), seen_ct)

    def bounded_resolver(host: str) -> list[str]:
        started = started_box[0] if started_box else tracked_clock()
        return _resolve_with_deadline(host, wire.resolver, started + timeout_s, tracked_clock)

    sent = None
    try:
        sent = webfetch.post_json(
            server.url,
            payload,
            host_allowed=lambda host: host == server.host,
            resolver=bounded_resolver,
            connect=checked_connect,
            cap=MAX_REPLY,
            connect_timeout=SOCKET_TIMEOUT_S,
            total_timeout=timeout_s,
            clock=tracked_clock,
            headers=headers,
        )
    except Exception as error:  # noqa: BLE001 -- fail closed: fetch_refused, logged
        safelog.error_frames(_LOG, "mcp request", error)
    if sent is None or sent[1] is None:
        raise McpRefused("fetch_refused")
    if seen_ct and len(seen_ct[0]) != 1:
        raise McpRefused("unsupported_reply")
    return request_id, sent[1], sent[2]


_TCHAR = r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
_QUOTED = r'"(?:[^"\\\x00-\x1f\x7f]|\\[\x20-\x7e])*"'
_PARAM_RE = rf"{_TCHAR}=(?:{_TCHAR}|{_QUOTED})"
_MEDIA_TYPE = re.compile(rf"({_TCHAR}/{_TCHAR})(?: *; *{_PARAM_RE})*", re.ASCII)


def _media_type(content_type: str | None) -> str:
    if content_type is None or any(ord(ch) < 0x20 or ord(ch) >= 0x7F for ch in content_type):
        raise McpRefused("unsupported_reply")
    match = _MEDIA_TYPE.fullmatch(content_type.strip(" "))
    if match is None:
        raise McpRefused("unsupported_reply")
    media = match.group(1).lower()
    if media not in (_JSON, _STREAM):
        raise McpRefused("unsupported_reply")
    return media


def _events(text: str) -> list[str]:
    """The data of each finished event (E-1 to E-6); an unfinished event is dropped unread."""
    text = text.replace("\r\n", "\n")
    if "\r" in text:
        raise McpRefused("bad_reply")
    messages: list[str] = []
    pending: list[str] = []
    for line in text.split("\n")[:-1]:
        if line:
            pending.append(line)
            continue
        data = _event_data(pending)
        pending = []
        if data:
            messages.append("\n".join(data))
    return messages


def _event_data(lines: list[str]) -> list[str]:
    data: list[str] = []
    for line in lines:
        if line.startswith(":"):
            continue
        name, colon, value = line.partition(":")
        if not colon:
            raise McpRefused("bad_reply")
        value = value.removeprefix(" ")
        if name == "data":
            data.append(value)
        elif name == "event":
            if value != "message":
                raise McpRefused("bad_reply")
        elif name not in ("id", "retry"):
            raise McpRefused("bad_reply")
    return data


def _is_response(message: dict[str, Any]) -> bool:
    """True for a response, False for a notification; anything else is refused (P-4)."""
    if message.get("jsonrpc") != "2.0":
        raise McpRefused("bad_reply")
    if "method" in message:
        if type(message["method"]) is not str or {"id", "result", "error"} & message.keys():
            raise McpRefused("bad_reply")
        return False
    if "id" in message and ("result" in message) != ("error" in message):
        return True
    raise McpRefused("bad_reply")


def _json_value(value: object) -> bool:
    try:
        if type(value) is Decimal:
            return value.is_finite()
        if type(value) is list:
            return all(_json_value(item) for item in value)
        if type(value) is dict:
            return all(
                outbound.json_value(key) and _json_value(item) for key, item in value.items()
            )
        return outbound.json_value(value)
    except RecursionError:
        return False


def _message(text: str) -> dict[str, Any]:
    try:
        message = json.loads(
            text,
            object_pairs_hook=outbound.unique_json_object,
            parse_float=Decimal,
            parse_constant=_reject_constant,
        )
    except (ValueError, RecursionError, DecimalException):
        pass
    else:
        if type(message) is dict and _json_value(message):
            return message
    raise McpRefused("bad_reply")


def _response(body: bytes, content_type: str | None, request_id: str) -> dict[str, Any]:
    media = _media_type(content_type)
    text = body.decode("utf-8")
    texts = [text] if media == _JSON else _events(text)
    messages = [_message(item) for item in texts]
    responses = [message for message in messages if _is_response(message)]
    if (
        len(responses) != 1
        or type(responses[0]["id"]) is not str
        or responses[0]["id"] != request_id
    ):
        raise McpRefused("bad_reply")
    return responses[0]


def _result(response: dict[str, Any]) -> dict[str, Any]:
    if "error" in response:
        raise McpRefused("rpc_error")
    result = response["result"]
    if type(result) is not dict or result.get("resultType", "complete") != "complete":
        raise McpRefused("bad_reply")
    return result


def _annotated(value: object) -> bool:
    if isinstance(value, dict):
        return _ANNOTATION in value or any(_annotated(item) for item in value.values())
    if isinstance(value, list):
        return any(_annotated(item) for item in value)
    return False


def _listing(result: dict[str, Any]) -> str:
    tools = result.get("tools")
    cursor = result.get("nextCursor")
    if (
        type(tools) is not list
        or not all(type(tool) is dict and type(tool.get("name")) is str for tool in tools)
        or not (cursor is None or type(cursor) is str)
    ):
        raise McpRefused("bad_reply")
    kept = [tool for tool in tools if not _annotated(tool)]
    notes: list[str] = []
    if len(kept) != len(tools):
        notes.append(LEFT_OUT.format(n=len(tools) - len(kept)))
    if cursor is not None:
        notes.append(MORE)
    return _canonical_reply({"notes": notes, "tools": kept})


def _read(body: bytes, content_type: str | None, request_id: str, method: str) -> str:
    try:
        result = _result(_response(body, content_type, request_id))
        if method == "tools/list":
            return _listing(result)
        if type(result.get("content")) is not list:
            raise McpRefused("bad_reply")
        return _canonical_reply(result)
    except (ValueError, RecursionError):
        pass
    raise McpRefused("bad_reply")


def _request(server: Server, wire: Wire, method: str, params: dict[str, Any]) -> str:
    request_id, body, content_type = _post(server, wire, method, params)
    return _read(body, content_type, request_id, method)


def list_tools(server: Server, wire: Wire) -> str:
    return _request(server, wire, "tools/list", {"_meta": _META})


def _encodable(tool: object) -> bool:
    if type(tool) is not str:
        return False
    try:
        mcp_name(tool)
    except ValueError:
        return False
    return True


def _serialisable(arguments: object) -> bool:
    if type(arguments) is not dict or not outbound.json_value(arguments):
        return False
    try:
        _canonical(arguments)
    except (ValueError, RecursionError):
        return False
    return True


def call_tool(server: Server, wire: Wire, tool: str, arguments: dict[str, object]) -> str:
    if not _encodable(tool) or not _serialisable(arguments):
        raise ValueError("bad_request")
    return _request(
        server, wire, "tools/call", {"name": tool, "arguments": arguments, "_meta": _META}
    )
