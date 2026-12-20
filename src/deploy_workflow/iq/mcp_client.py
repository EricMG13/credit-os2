"""One POST per call to an approved outside MCP server (spec 2026-07-28); no retry."""

import base64
import json
import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from deploy_workflow.iq import outbound, safelog
from deploy_workflow.iq.mcp_servers import Server
from deploy_workflow.research import webfetch

PROTOCOL = "2026-07-28"
MAX_REPLY = 256 * 1024
SOCKET_TIMEOUT_S = 10.0
READ_TIMEOUT_S = SOCKET_TIMEOUT_S
TOTAL_TIMEOUT_S = 30.0
MAX_MCP_NAME_BYTES = 4096
LEFT_OUT = "Tools not listed because each needs a request header this client does not send: {n}"
MORE = "This server has more tools. Only its first page is listed."

_LOG = logging.getLogger(__name__)
_META = {
    "io.modelcontextprotocol/protocolVersion": PROTOCOL,
    "io.modelcontextprotocol/clientCapabilities": {},
}
_JSON = "application/json"
_STREAM = "text/event-stream"
_SENTINEL_START = "=?base64?"
_SENTINEL_END = "?="
_ANNOTATION = "x-mcp-header"
Code = Literal["fetch_refused", "unsupported_reply", "rpc_error", "bad_reply"]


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


def wire() -> Wire:
    return Wire(webfetch.system_resolver, None, time.monotonic, lambda: uuid.uuid4().hex)


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _canonical_reply(value: object) -> str:
    encoded = _canonical(value)
    if len(encoded.encode("utf-8")) > MAX_REPLY:
        raise McpRefused("bad_reply")
    return encoded


def mcp_name(tool: str) -> str:
    plain = (
        tool != ""
        and all(" " <= ch <= "~" for ch in tool)
        and tool[0] != " "
        and tool[-1] != " "
        and not (tool.startswith(_SENTINEL_START) and tool.endswith(_SENTINEL_END))
    )
    if plain:
        header = tool
    else:
        encoded = base64.b64encode(tool.encode("utf-8")).decode("ascii")
        header = f"{_SENTINEL_START}{encoded}{_SENTINEL_END}"
    if len(header.encode("ascii")) > MAX_MCP_NAME_BYTES:
        raise ValueError("bad_request")
    return header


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
    sent = None
    try:
        sent = webfetch.post_json(
            server.url,
            payload,
            host_allowed=lambda host: host == server.host,
            resolver=wire.resolver,
            connect=wire.connect,
            cap=MAX_REPLY,
            connect_timeout=SOCKET_TIMEOUT_S,
            total_timeout=TOTAL_TIMEOUT_S,
            clock=wire.clock,
            headers=headers,
        )
    except Exception as error:  # noqa: BLE001 -- fail closed: fetch_refused, logged
        safelog.error_frames(_LOG, "mcp request", error)
    if sent is None or sent[1] is None:
        raise McpRefused("fetch_refused")
    return request_id, sent[1], sent[2]


def _media_type(content_type: str | None) -> str:
    media = (content_type or "").split(";", 1)[0].strip(" \t").lower()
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


def _message(text: str) -> dict[str, Any]:
    try:
        message = json.loads(text, object_pairs_hook=outbound.unique_json_object)
    except ValueError:
        pass
    else:
        if type(message) is dict and outbound.json_value(message):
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
