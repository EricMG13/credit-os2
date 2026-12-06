"""HTTP adapter for Coverage v2 reads and complete-before-send CSV exports."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from contextlib import suppress
from decimal import Decimal, InvalidOperation
from itertools import chain
from typing import Any, Never
from urllib.parse import SplitResult, parse_qsl, unquote

from deploy_workflow import http_base
from deploy_workflow.accounts.store import StoreError
from deploy_workflow.http_base import AdmissionBusy as _Busy
from deploy_workflow.http_base import AdmissionGate, check_deadline

from .authz import AuthzDenied, Principal
from .csv_export import ExportTooLarge
from .query_engine import MAX_SAFE_INT, MAX_TRACE_LIMIT
from .service import CoverageService, Envelope
from .snapshot_store import SnapshotExpired

PREFIX = "/connected/coverage"
META_PATH = "/connected/coverage/meta"
QUERY_PATH = "/connected/coverage/query"
SERIES_PATH = "/connected/coverage/series"
COMPARE_PATH = "/connected/coverage/compare"
EXPORT_PATH = "/connected/coverage/export"
ISSUER_RE = re.compile(r"/connected/coverage/issuer/([0-9A-Za-z._~!*()':%-]{1,3072})")
TRACE_RE = re.compile(r"/connected/coverage/trace/([0-9A-Za-z._~!*()':%-]{1,3072})")
MAX_BODY = 64 * 1024
MAX_JSON_RESPONSE_BYTES = 4 * 1024 * 1024

_POST_PATHS = {QUERY_PATH, SERIES_PATH, COMPARE_PATH, EXPORT_PATH}
_SCOPE_FIELDS = {
    "scopeKind": "kind",
    "scopeKey": "key",
    "watchlistId": "watchlistId",
    "portfolioScope": "portfolioScope",
    "runFolder": "runFolder",
}
_REFERENCE_FIELDS = {
    "recRefKind": "kind",
    "recRefKey": "key",
    "recRefRunFolder": "runFolder",
    "recRefWatchlistId": "watchlistId",
}
_REVISION = "snapshotRevision"
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_NO_STORE = {"Cache-Control": "no-store"}
_SELECTOR_FIELDS = {
    "sector": ("key",),
    "watchlist": ("watchlistId",),
    "portfolio": ("key", "portfolioScope", "runFolder"),
    "standing": ("key",),
    "run": ("key", "runFolder"),
}


_FALLBACK_GATE = _DEFAULT_GATE = AdmissionGate()


def is_coverage_v2_path(path: str) -> bool:
    return path.startswith(PREFIX + "/")


def _error(
    status: int, code: str, message: str, *, headers: dict[str, str] | None = None
) -> http_base.Reply:
    return http_base.Reply(status, {"error": code, "message": message}, _NO_STORE | (headers or {}))


def _decode_segment(raw: str) -> str:
    message = "Invalid path identifier."
    if _BAD_ESCAPE.search(raw):
        raise ValueError(message)
    try:
        key = unquote(raw, errors="strict")
    except UnicodeDecodeError:
        raise ValueError(message) from None
    if not 0 < len(key) <= 256 or key in {".", ".."} or re.search(r"[/\\\x00-\x1f\x7f-\x9f]", key):
        raise ValueError(message)
    return key


def _route(path: str) -> tuple[str, str, str]:
    if path in _POST_PATHS:
        return "POST", path, ""
    if path == META_PATH:
        return "GET", "meta", ""
    for endpoint, pattern in (("issuer", ISSUER_RE), ("trace", TRACE_RE)):
        if match := pattern.fullmatch(path):
            return "GET", endpoint, _decode_segment(match[1])
    raise _error(404, "not_found", "Unknown Coverage route.")


def _invalid_constant(value: str) -> Never:
    raise ValueError("Non-finite JSON number.")


def _read_json(handler: http_base.Handler) -> dict[str, Any]:
    try:
        raw = handler.sized_body(MAX_BODY)
    except http_base.Reply as reply:
        codes = {400: "invalid_request", 411: "length_required", 413: "body_too_large"}
        raise _error(reply.status, codes[reply.status], reply.body["error"]) from None
    try:
        body = json.loads(
            raw.decode("utf-8"), parse_float=Decimal, parse_constant=_invalid_constant
        )
    except (ValueError, RecursionError, InvalidOperation):
        raise ValueError("The request body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise _error(400, "invalid_request", "The request body must be a JSON object.")
    return body


def _params(query: str, allowed: set[str]) -> dict[str, str]:
    if _BAD_ESCAPE.search(query):
        raise ValueError("Malformed query parameter encoding.")
    try:
        pairs = parse_qsl(
            query,
            strict_parsing=True,
            keep_blank_values=True,
            errors="strict",
            max_num_fields=len(allowed),
        )
    except ValueError:
        raise ValueError("Malformed query parameters.") from None
    params = dict(pairs)
    if len(params) != len(pairs) or params.keys() - allowed:
        raise ValueError("Unknown or repeated query parameter.")
    if any(not value.strip() or not value.isprintable() for value in params.values()):
        raise ValueError("Invalid query parameter value.")
    return params


def _page_integer(raw: str, minimum: int, maximum: int) -> int:
    digits = raw.lstrip("0") or "0"
    if not raw.isascii() or not raw.isdecimal() or len(digits) > len(str(maximum)):
        raise ValueError("Invalid trace page.")
    value = int(digits)
    if not minimum <= value <= maximum:
        raise ValueError("Invalid trace page.")
    return value


def _selector(params: dict[str, str], fields: dict[str, str]) -> dict[str, str] | None:
    selected = {key: params[name] for name, key in fields.items() if name in params}
    if selected and "kind" not in selected:
        raise ValueError("A selector requires its kind.")
    allowed = {"kind", *_SELECTOR_FIELDS.get(selected.get("kind", ""), ())}
    if selected.keys() - allowed or (
        selected.get("portfolioScope") == "standing" and "runFolder" in selected
    ):
        raise ValueError("Unexpected selector parameter.")
    return selected or None


def _get_request(query: str, endpoint: str) -> dict[str, Any]:
    extra = {
        "issuer": _SCOPE_FIELDS.keys() | _REFERENCE_FIELDS.keys(),
        "trace": {"offset", "limit"},
    }
    params = _params(query, {_REVISION} | extra.get(endpoint, set()))
    result: dict[str, Any] = {"requested_revision": params.get(_REVISION)}
    if endpoint == "trace":
        if _REVISION not in params:
            raise ValueError("snapshotRevision is required for trace requests.")
        result.update(
            offset=_page_integer(params.get("offset", "0"), 0, MAX_SAFE_INT),
            limit=_page_integer(params.get("limit", str(MAX_TRACE_LIMIT)), 1, MAX_TRACE_LIMIT),
        )
    if endpoint == "issuer":
        scope = _selector(params, _SCOPE_FIELDS)
        if scope and scope["kind"] == "sector" and "key" in scope:
            scope["value"] = scope.pop("key")
        result.update(scope=scope, rec_ref=_selector(params, _REFERENCE_FIELDS))
    return result


def _json_fits(value: Envelope, encoder: json.JSONEncoder) -> bool:
    """Size a JSON response in UTF-8 without encoding a large string in one allocation."""
    remaining = MAX_JSON_RESPONSE_BYTES
    end = object()
    stack: list[Iterator[Any]] = [iter((value,))]
    while stack and remaining >= 0:
        check_deadline()
        item = next(stack[-1], end)
        if item is end:
            stack.pop()
        elif isinstance(item, (dict, list, tuple)):
            size = len(item)
            remaining -= 2 + max(0, size - 1) * len(encoder.item_separator)
            if isinstance(item, dict):
                remaining -= size * len(encoder.key_separator)
                pairs = (
                    (k if isinstance(k, str) else encoder.encode(k), v) for k, v in item.items()
                )
                stack.append(chain.from_iterable(pairs))
            else:
                stack.append(iter(item))
        elif isinstance(item, str):
            remaining -= 2  # Opening and closing quotes.
            if len(item) > remaining:
                return False
            step = 64 * 1024
            for start in range(0, len(item), step):
                check_deadline()
                remaining -= len(encoder.encode(item[start : start + step]).encode("utf-8")) - 2
                if remaining < 0:
                    return False
        else:
            remaining -= len(encoder.encode(item).encode("utf-8"))
    return remaining >= 0


def _json_reply(payload: Envelope | None) -> http_base.Reply:
    if payload is None:
        return _error(404, "not_found", "Coverage item not found.")
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False)
    if not _json_fits(payload, encoder):
        return _error(413, "response_too_large", "Coverage response exceeds 4 MiB.")
    encoded = bytearray()
    for chunk in encoder.iterencode(payload):
        check_deadline()
        encoded.extend(chunk.encode("utf-8"))
    return http_base.Reply(200, bytes(encoded), {"Content-Type": http_base.JSON, **_NO_STORE})


def _dispatch(
    service: CoverageService, principal: Principal, endpoint: str, key: str, data: dict[str, Any]
) -> http_base.Reply:
    if endpoint == "meta":
        return _json_reply(service.meta(principal, **data))
    if endpoint in {"issuer", "trace"}:
        getter = service.issuer if endpoint == "issuer" else service.trace
        return _json_reply(getter(principal, key, **data))
    if endpoint == EXPORT_PATH:
        content, filename = service.export_csv(principal, data)
        headers = _NO_STORE | {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{filename}"',
        }
        return http_base.Reply(200, content, headers)
    method = {QUERY_PATH: service.query, SERIES_PATH: service.series, COMPARE_PATH: service.compare}
    return _json_reply(method[endpoint](principal, data))


def _prepare_request(
    handler: http_base.Handler, url: SplitResult, service: CoverageService, principal: Principal
) -> Callable[[], http_base.Reply]:
    allowed, endpoint, key = _route(url.path)
    if handler.command != allowed:
        raise _error(405, "method_not_allowed", "Method not allowed.", headers={"Allow": allowed})
    is_post = allowed == "POST"
    if url.fragment or (is_post and url.query):
        raise ValueError("Unexpected query or fragment.")
    if not is_post and "Content-Length" in handler.headers and handler.content_length() > MAX_BODY:
        raise _error(413, "body_too_large", "A request body is at most 64 KiB.")
    data = _read_json(handler) if is_post else _get_request(url.query, endpoint)

    def respond() -> http_base.Reply:
        check_deadline()
        try:
            return _dispatch(service, principal, endpoint, key, data)
        except SnapshotExpired as error:
            current = error.current_revision
            for _ in range(2):
                check_deadline()
                if current:
                    break
                with suppress(SnapshotExpired):
                    current = service.meta(principal)["snapshotRevision"]
            message = "Coverage snapshot expired. Refresh to continue."
            response = _error(410, "snapshot_expired", message)
            response.body["currentRevision"] = current
            return response

    return respond


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    service: CoverageService | None,
    principal: Principal,
    gate: AdmissionGate | None = None,
) -> http_base.Reply | None:
    if not is_coverage_v2_path(url.path):
        return None
    if service is None:
        return _error(404, "not_found", "Coverage service is unavailable.")
    try:
        selected = gate if gate is not None and _DEFAULT_GATE is _FALLBACK_GATE else _DEFAULT_GATE
        result = selected.run(_prepare_request(handler, url, service, principal))
    except http_base.Reply as response:
        result = response
    except _Busy:
        message = "Coverage service is busy. Retry shortly."
        result = _error(503, "service_busy", message, headers={"Retry-After": "1"})
    except AuthzDenied as error:
        code = "forbidden" if error.status == 403 else "not_found"
        result = _error(error.status, code, error.message)
    except ExportTooLarge as error:
        result = _error(413, "export_too_large", str(error))
    except StoreError:
        raise
    except ValueError as error:  # Includes QueryError, which carries a reader-safe validation code.
        result = _error(400, "invalid_request", str(error))
    return result
