"""Metered OpenChamber gateway: the request path that reserves, forwards and settles.

This is the missing "worker route": a fresh OpenChamber session points its OpenAI
provider ``baseURL`` at a local instance of this server, and every ``/v1/responses``
call is admitted against the shared ledger before any upstream byte, forwarded to the
real upstream through the launcher-held key, and settled to attributable usage exactly
once. It is an opt-in surface: nothing is served (and no upstream request can happen)
unless the launcher environment declares an approved run, attempt and key.

The cost unit is integer USD thousandths (``3_000`` is USD 3.00), matching
``tools/dev_meter``. The attempt's per-request ceiling is reserved at launch; each
request reserves its own maximum against the attempt before forwarding, and a failed or
disconnected upstream request keeps its full hold (unknown usage) rather than treating
an error as zero spend.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.dev_ledger import connect, project_database, record_overrun
from tools.dev_meter import (
    Price,
    cost_snapshot,
    load_metered_policy,
    reserve,
    settle_request_after_charge,
)
from tools.dev_meter_sol import MODEL as SOL_MODEL
from tools.dev_meter_sol import StandardBilling, pin_request

OPENAI_V1 = "https://api.openai.com/v1"
PATH = "/responses"
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class GatewayConfig:
    """Resolution of one gateway process's approved route and ledger."""

    db: Path
    run: str
    attempt: str
    upstream: str
    api_key: str
    worker_token: str = ""


def _bearer(header: str) -> str:
    scheme, _, token = header.partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def configuration() -> GatewayConfig:
    """Read the metered route from the launching environment, never the repository."""
    reserve_path = os.environ.get("CREDIT_OS2_METERED_DB")
    run = os.environ.get("CREDIT_OS2_METERED_RUN", "").strip()
    attempt = os.environ.get("CREDIT_OS2_METERED_ATTEMPT", "").strip()
    key = os.environ.get("CREDIT_OS2_METERED_KEY", "").strip()
    worker_token = os.environ.get("CREDIT_OS2_METERED_WORKER_TOKEN", "").strip()
    upstream = os.environ.get("CREDIT_OS2_METERED_UPSTREAM", "").strip() or OPENAI_V1
    if not run or not attempt or not key:
        raise ValueError("metered route requires run, attempt and key from the environment")
    return GatewayConfig(
        db=Path(reserve_path) if reserve_path else project_database(),
        run=run,
        attempt=attempt,
        upstream=upstream,
        api_key=key,
        worker_token=worker_token,
    )


def _request_effort(body: dict[str, Any]) -> str:
    reasoning = body.get("reasoning")
    if isinstance(reasoning, dict) and isinstance(reasoning.get("effort"), str):
        return str(reasoning["effort"])
    return str(body.get("effort", "high"))


HOSTED_TOOL_TYPES = frozenset(
    {
        "web_search",
        "web_search_preview",
        "file_search",
        "computer",
        "computer_use_preview",
        "code_interpreter",
        "mcp",
        "local_shell",
    }
)

# Conservative provider framing (system prompt, tool framing) counted against the input
# bound on top of the visible bytes, so the reservation covers the whole billed context.
FRAMING_OVERHEAD_TOKENS = 512

MEDIA_KEYS = ("input_image", "input_file", "file_id", "image_url", "file_url", "file_data")


def _refusal(body: dict[str, Any]) -> str | None:
    """A reason the request is not billable by the approved policy, or ``None``.

    Tool definitions are local and counted toward the input byte bound; streaming is
    settled from the ``response.completed`` event. Only context the pinned price plainly
    cannot cover is refused before any upstream byte.
    """
    return (
        _option_refusal(body)
        or _tool_refusal(body.get("tools"))
        or _input_refusal(body.get("input"))
    )


def _option_refusal(body: dict[str, Any]) -> str | None:
    """The first body option the approved policy does not price, or ``None``."""
    for key, reason in (
        ("conversation", "conversation carry is not priced by the approved metered policy"),
        (
            "previous_response_id",
            "previous_response_id is not priced by the approved metered policy",
        ),
        ("prompt", "a stored prompt is server-side context outside the input bound"),
    ):
        if body.get(key) is not None:
            return reason
    include = body.get("include")
    if include and include != ["reasoning.encrypted_content"]:
        return "include requests an unsupported or unpriced output field"
    if body.get("store"):
        return "store is not priced by the approved metered policy"
    reasoning = body.get("reasoning")
    if reasoning is not None and (not isinstance(reasoning, dict) or set(reasoning) - {"effort"}):
        return "reasoning options beyond effort are not priced by the approved metered policy"
    tier = body.get("service_tier")
    if tier is not None and tier != "default":
        return "service_tier is not the approved Standard tier"
    return None


def _tool_refusal(tools: object) -> str | None:
    if tools is None:
        return None
    if not isinstance(tools, list):
        return "tools must be a list"
    for tool in tools:
        reason = _single_tool_refusal(tool)
        if reason is not None:
            return reason
    return None


def _single_tool_refusal(tool: object) -> str | None:
    if not isinstance(tool, dict):
        return "each tool must be an object"
    if not isinstance(tool.get("type"), str):
        return f"tool type {tool.get('type')!r} is not an approved local function"
    if tool.get("type") == "function":
        if not isinstance(tool.get("name"), str) or not tool["name"]:
            return "function tools must carry a name"
        return None
    if tool.get("type") in HOSTED_TOOL_TYPES:
        return "hosted tools are not approved by the metered policy"
    return f"tool type {tool.get('type')!r} is not an approved local function"


def _item_type_refusal(item: dict[str, Any]) -> str | None:
    itype = item.get("type")
    if itype is None and not ("role" in item and "content" in item):
        return "an input item without a type must carry its own role and content"
    if itype not in (
        None,
        "message",
        "input_text",
        "function_call",
        "function_call_output",
        "output_text",
        "reasoning",
        "reasoning_text",
        "summary_text",
    ):
        return f"input type {itype!r} is not priced by the metered policy"
    if (
        itype == "reasoning"
        and item.get("id") is not None
        and not _is_text(item.get("encrypted_content"))
    ):
        return "a reasoning item by id resolves stored reasoning the gateway cannot size"
    return _id_item_refusal(item) or _content_part_refusal(item.get("content"))


TEXT_PART_TYPES = ("input_text", "output_text", "summary_text", "reasoning_text")
# The field of an id-bearing item that carries the content the provider bills.
BILLED_FIELD = {"function_call": "arguments", "function_call_output": "output"}
NO_CONTENT = "an item with an id and no content may resolve stored content the gateway cannot size"


def _is_text(value: object) -> bool:
    """A string with something other than whitespace in it."""
    return isinstance(value, str) and bool(value.strip())


def _has_content(value: object) -> bool:
    """Billable content: text, or a list that holds something (its parts are checked apart)."""
    return _is_text(value) or (isinstance(value, list) and bool(value))


def _id_item_refusal(item: dict[str, Any]) -> str | None:
    """A refusal when an item with an id carries none of the content the provider bills."""
    if item.get("id") is None:
        return None
    itype = item.get("type")
    if itype in TEXT_PART_TYPES:
        return None if _is_text(item.get("text")) else NO_CONTENT
    if itype in BILLED_FIELD:
        return None if _has_content(item.get(BILLED_FIELD[itype])) else NO_CONTENT
    if itype in (None, "message") and not _has_content(item.get("content")):
        return NO_CONTENT
    return None


def _content_part_refusal(content: object) -> str | None:
    """A refusal for a content part that only names stored content: an item reference, a
    reasoning item, or a text part with an id and no text."""
    if not isinstance(content, list):
        return None
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") in ("item_reference", "reasoning"):
            return "a content part may not reference stored items the gateway cannot size"
        refused = _id_item_refusal(part)
        if refused:
            return refused
    return None


def _input_refusal(input_field: object) -> str | None:
    def scan(value: object) -> str | None:
        if isinstance(value, dict):
            if any(key in value for key in MEDIA_KEYS):
                return "remote media or stored-file references are not priced by the metered policy"
            for item in value.values():
                refused = scan(item)
                if refused:
                    return refused
            return None
        if isinstance(value, list):
            for item in value:
                refused = scan(item)
                if refused:
                    return refused
            return None
        return None

    if isinstance(input_field, str):
        return None
    if not isinstance(input_field, list):
        return "input must be a string or a message list"
    for item in input_field:
        if not isinstance(item, dict):
            return "input items must be objects"
        refused = scan(item)
        if refused:
            return refused
        refused = _item_type_refusal(item)
        if refused:
            return refused
    return None


def _usage_cost(price: Price, input_tokens: int, output_tokens: int) -> int:
    def units(tokens: int, per_million: int) -> int:
        return (tokens * per_million + 999_999) // 1_000_000

    return units(input_tokens, price.input_usd_per_million) + units(
        output_tokens, price.output_usd_per_million
    )


def _attributable_usage(usage: object) -> tuple[int, int] | None:
    """``(input_tokens, output_tokens)`` when the completion reports both, else ``None``.

    A completion that does not report both token counts cannot be settled to a lower
    figure, so the caller keeps its full hold rather than treating missing usage as $0.
    """
    if not isinstance(usage, dict):
        return None
    try:
        input_tokens = int(usage["input_tokens"])
        output_tokens = int(usage["output_tokens"])
    except (KeyError, TypeError, ValueError):
        return None
    if input_tokens < 0 or output_tokens < 0:
        return None
    return input_tokens, output_tokens


class RequestRefused(ValueError):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RequestBilling:
    price: Price
    maximum: int
    sol: StandardBilling | None

    def actual(self, response: dict[str, Any] | None) -> int | None:
        if response is None:
            return None
        if self.sol is not None:
            return self.sol.actual(response)
        usage = _attributable_usage(response.get("usage"))
        return _usage_cost(self.price, *usage) if usage is not None else None


def _output_bound(body: dict[str, Any], ceiling: int) -> int:
    requested = body.get("max_output_tokens")
    if requested is None:
        return ceiling
    try:
        bound = int(requested)
    except (TypeError, ValueError, OverflowError):
        raise RequestRefused(400, "max_output_tokens must be an integer") from None
    if bound <= 0:
        raise RequestRefused(400, "max_output_tokens must be positive")
    if bound > ceiling:
        raise RequestRefused(403, "request output bound exceeds the approved ceiling")
    return bound


def _prepare_request(
    body: dict[str, Any], policy: dict[str, Any]
) -> tuple[dict[str, Any], RequestBilling]:
    refusal = _refusal(body)
    if refusal is not None:
        raise RequestRefused(403, refusal)
    if not body.get("input"):
        raise RequestRefused(400, "request must carry input")
    if body.get("instructions") is not None and not isinstance(body["instructions"], str):
        raise RequestRefused(400, "instructions must be a string")
    price = Price(int(policy["input_usd_per_million"]), int(policy["output_usd_per_million"]))
    max_input = int(policy["max_input_tokens"])
    max_output = int(policy["max_output_tokens"])
    outgoing = {
        **body,
        "service_tier": "default",
        "max_output_tokens": _output_bound(body, max_output),
    }
    sol = None
    if body["model"] == SOL_MODEL:
        pin_request(outgoing, max_input)
        maximum = StandardBilling(price, max_input, max_output).maximum()
        sol = StandardBilling(price, max_input, outgoing["max_output_tokens"])
    else:
        _, maximum = cost_snapshot(
            price, 0, 0, max_input_tokens=max_input, max_output_tokens=max_output
        )
    # Count all forwarded fields (text schemas, tool definitions, metadata) on both branches.
    if len(json.dumps(outgoing).encode()) + FRAMING_OVERHEAD_TOKENS > max_input:
        raise RequestRefused(403, "request context exceeds the approved data bound")
    return outgoing, RequestBilling(price, maximum, sol)


def _forward_response(cfg: GatewayConfig, outgoing: dict[str, Any], forward: Any) -> Any:
    headers = {
        "Authorization": f"Bearer {cfg.api_key}",
        "Content-Type": "application/json",
        "OpenAI-Beta": "responses=1",
    }
    upstream_url = f"{cfg.upstream.rstrip('/')}{PATH}"
    send = _https_forward if forward is None else forward
    try:
        status, data = send(upstream_url, headers, outgoing)
    except (OSError, RuntimeError, ValueError) as exc:
        _LOG.warning("Metered upstream failure: %s; reservation retained", type(exc).__name__)
        raise RequestRefused(502, "upstream request failed; reservation retained") from None
    if status != 200:
        raise RequestRefused(502, "upstream returned a non-200 response")
    return data


def handle_responses(
    cfg: GatewayConfig,
    body: dict[str, Any],
    *,
    forward: Any = None,
    read_key: Any = None,
    presented_token: str = "",
) -> tuple[int, Any]:
    """Admit, forward and settle one ``/v1/responses`` request.

    ``forward(headers, payload) -> (status, response_json_or_none)`` is injectable for
    offline tests; the production default forwards through the repository's bounded
    ``https_transport``. Returns ``(http_status, response_json)``; a refusal or an
    upstream failure never releases the reservation (unknown usage keeps its hold).
    """
    model = str(body.get("model", ""))
    effort = _request_effort(body)
    if not model:
        return 400, {"error": "request must carry a model"}
    # Validate the worker's disposable credential before any spend is reserved or forwarded.
    if cfg.worker_token and presented_token != cfg.worker_token:
        return 401, {"error": "invalid worker credential"}
    try:
        with connect(cfg.db) as db:
            policy = load_metered_policy(db, cfg.run, model, effort)
            outgoing, billing = _prepare_request(body, policy)
            request_id = uuid.uuid4().hex
            reserve(db, cfg.run, cfg.attempt, request_id, max_cost=billing.maximum)
        data = _forward_response(cfg, outgoing, forward)
    except RequestRefused as exc:
        return exc.status, {"error": str(exc)}
    except ValueError as exc:
        return 403, {"error": str(exc)}
    return _settle_completion(cfg, request_id, billing, data, stream=bool(outgoing.get("stream")))


def _decode_completion(data: Any) -> tuple[int, Any]:
    if isinstance(data, (bytes, bytearray)):
        try:
            data = json.loads(bytes(data))
        except json.JSONDecodeError:
            return 502, {"error": "upstream returned an unreadable response"}
    if not isinstance(data, dict) or "id" not in data or not isinstance(data["id"], str):
        return 502, {"error": "upstream response is missing data.id"}
    return 200, data


def _settle_completion(
    cfg: GatewayConfig,
    request_id: str,
    billing: RequestBilling,
    data: Any,
    *,
    stream: bool,
) -> tuple[int, Any]:
    """Return the provider payload; release funds only after a priced completion."""
    if stream:
        data = bytes(data) if isinstance(data, (bytes, bytearray)) else json.dumps(data).encode()
        response = _stream_response(data)
    else:
        status, response = _decode_completion(data)
        if status != 200:
            return status, response
        data = response
    actual = billing.actual(response)
    if actual is None or actual > billing.maximum:
        _LOG.warning("Metered completion not settled; reservation retained for %s", request_id)
        if actual is not None:
            with connect(cfg.db) as db:
                record_overrun(db, cfg.run, cfg.attempt, request_id, actual)
        return 200, data
    with connect(cfg.db) as db:
        settle_request_after_charge(db, cfg.run, cfg.attempt, request_id, actual)
    return 200, data


def _stream_response(raw: bytes) -> dict[str, Any] | None:
    """Read the provider's single completed response event; never guess a bill."""
    completed = None
    for line in raw.splitlines():
        if not line.startswith(b"data:"):
            continue
        payload = line[len(b"data:") :].strip()
        if payload == b"[DONE]":
            continue
        try:
            event = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict) or event.get("type") != "response.completed":
            continue
        response = event.get("response")
        if completed is not None or not isinstance(response, dict):
            return None
        completed = response
    return completed


def _https_forward(url: str, headers: dict[str, str], body: dict[str, Any]) -> tuple[int, Any]:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    # Offline proof only: the launcher may opt into a plain-HTTP loopback upstream, which
    # is needed because the repository transport is https-only by design and the offline
    # acceptance gate is loopback-only. Restricted to 127.0.0.1/localhost and off by default.
    if (
        parts.scheme == "http"
        and os.environ.get("CREDIT_OS2_METERED_LOOPBACK") == "1"
        and parts.hostname in ("127.0.0.1", "localhost")
    ):
        import http.client

        connection = http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=30)
        try:
            connection.request(
                "POST", parts.path or "/", body=json.dumps(body).encode(), headers=headers
            )
            loopback_response = connection.getresponse()
            return loopback_response.status, loopback_response.read()
        finally:
            connection.close()

    from deploy_workflow.model.transport import Request as HttpsRequest
    from deploy_workflow.model.transport import https_transport

    response = https_transport(HttpsRequest(url, headers, json.dumps(body).encode(), stream=True))
    return response.status, response.body


def serve(port: int) -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    cfg = configuration()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args: object) -> None:  # suppress request logging
            return

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else {}
                presented = _bearer(self.headers.get("Authorization", ""))
                status, data = handle_responses(cfg, body, presented_token=presented)
            except ValueError as exc:
                status, data = 403, {"error": str(exc)}
            self._reply(status, data)

        def _reply(self, status: int, data: Any) -> None:
            streaming = isinstance(data, (bytes, bytearray))
            payload = bytes(data) if streaming else json.dumps(data).encode()
            self.send_response(status)
            self.send_header(
                "Content-Type",
                "text/event-stream" if streaming else "application/json",
            )
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    serve(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
