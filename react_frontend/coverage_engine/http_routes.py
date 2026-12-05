"""HTTP adapter for Coverage v2 reads and complete-before-send CSV exports."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from threading import Condition
from time import monotonic
from typing import Any, Never
from urllib.parse import SplitResult, parse_qsl

from deploy_workflow import http_base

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
ISSUER_RE = re.compile(r"/connected/coverage/issuer/([0-9A-Za-z._-]{1,128})")
TRACE_RE = re.compile(r"/connected/coverage/trace/([0-9A-Za-z._-]{1,128})")
MAX_BODY = 64 * 1024
MAX_JSON_RESPONSE_BYTES = 4 * 1024 * 1024
QUERY_TIMEOUT_SECONDS = 5.0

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


class AdmissionGate:
    def __init__(
        self,
        max_active: int = 8,
        max_queued: int = 16,
        timeout_seconds: float = QUERY_TIMEOUT_SECONDS,
    ) -> None:
        self.max_active = max_active
        self.max_queued = max_queued
        self.timeout_seconds = timeout_seconds
        self.active = self.waiting = 0
        self._condition = Condition()

    def _available(self) -> bool:
        return self.active < self.max_active

    def _acquire(self) -> bool:
        with self._condition:
            if not self._available():
                if self.waiting >= self.max_queued:
                    return False
                deadline = monotonic() + self.timeout_seconds
                self.waiting += 1
                try:
                    if (
                        not self._condition.wait_for(self._available, self.timeout_seconds)
                        or monotonic() >= deadline
                    ):
                        return False
                finally:
                    self.waiting -= 1
            self.active += 1
            return True

    @contextmanager
    def slot(self) -> Iterator[bool]:
        admitted = self._acquire()
        try:
            yield admitted
        finally:
            if admitted:
                with self._condition:
                    self.active -= 1
                    self._condition.notify_all()


_DEFAULT_GATE = AdmissionGate()


def is_coverage_v2_path(path: str) -> bool:
    return path.startswith(PREFIX + "/")


def _error(
    status: int, code: str, message: str, *, headers: dict[str, str] | None = None
) -> http_base.Reply:
    return http_base.Reply(status, {"error": code, "message": message}, _NO_STORE | (headers or {}))


def _route(path: str) -> tuple[str, str, str]:
    if path in _POST_PATHS:
        return "POST", path, ""
    if path == META_PATH:
        return "GET", "meta", ""
    if issuer := ISSUER_RE.fullmatch(path):
        return "GET", "issuer", issuer[1]
    if trace := TRACE_RE.fullmatch(path):
        return "GET", "trace", trace[1]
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
    return selected or None


def _get_request(query: str, endpoint: str) -> dict[str, Any]:
    allowed = {_REVISION}
    if endpoint == "issuer":
        allowed.update(_SCOPE_FIELDS, _REFERENCE_FIELDS)
    elif endpoint == "trace":
        allowed.update(("offset", "limit"))
    params = _params(query, allowed)
    revision = params.get(_REVISION)
    if endpoint == "trace":
        if revision is None:
            raise ValueError("snapshotRevision is required for trace requests.")
        return {
            "requested_revision": revision,
            "offset": _page_integer(params.get("offset", "0"), 0, MAX_SAFE_INT),
            "limit": _page_integer(params.get("limit", str(MAX_TRACE_LIMIT)), 1, MAX_TRACE_LIMIT),
        }
    if endpoint == "issuer":
        scope = _selector(params, _SCOPE_FIELDS)
        if scope and scope["kind"] == "sector" and "key" in scope:
            scope["value"] = scope.pop("key")
        return {
            "requested_revision": revision,
            "scope": scope,
            "rec_ref": _selector(params, _REFERENCE_FIELDS),
        }
    return {"requested_revision": revision}


def _json_reply(payload: Envelope | None) -> http_base.Reply:
    if payload is None:
        return _error(404, "not_found", "Coverage item not found.")
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_JSON_RESPONSE_BYTES:
        return _error(413, "response_too_large", "Coverage response exceeds 4 MiB.")
    return http_base.Reply(200, encoded, {"Content-Type": http_base.JSON, **_NO_STORE})


def _dispatch(
    service: CoverageService, principal: Principal, endpoint: str, key: str, data: dict[str, Any]
) -> http_base.Reply:
    if endpoint == "meta":
        return _json_reply(service.meta(principal, **data))
    if endpoint == "issuer":
        return _json_reply(service.issuer(principal, key, **data))
    if endpoint == "trace":
        return _json_reply(service.trace(principal, key, **data))
    if endpoint == EXPORT_PATH:
        content, filename = service.export_csv(principal, data)
        headers = {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{filename}"',
            **_NO_STORE,
        }
        return http_base.Reply(200, content, headers)
    method = {QUERY_PATH: service.query, SERIES_PATH: service.series, COMPARE_PATH: service.compare}
    return _json_reply(method[endpoint](principal, data))


def _request(
    handler: http_base.Handler, url: SplitResult, service: CoverageService, principal: Principal
) -> http_base.Reply:
    allowed, endpoint, key = _route(url.path)
    if handler.command != allowed:
        return _error(405, "method_not_allowed", "Method not allowed.", headers={"Allow": allowed})
    if url.fragment or (allowed == "POST" and url.query):
        raise ValueError("Unexpected query or fragment.")
    # Handler.serve_request checks Host, Origin and Sec-Fetch-Site before routing or reading a body.
    data = _read_json(handler) if allowed == "POST" else _get_request(url.query, endpoint)
    with _DEFAULT_GATE.slot() as admitted:
        if admitted:
            return _dispatch(service, principal, endpoint, key, data)
    return _error(
        503,
        "service_busy",
        "Coverage service is busy. Retry shortly.",
        headers={"Retry-After": "1"},
    )


def reply(
    handler: http_base.Handler,
    url: SplitResult,
    service: CoverageService | None,
    principal: Principal,
) -> http_base.Reply | None:
    if not is_coverage_v2_path(url.path):
        return None
    if service is None:
        return _error(404, "not_found", "Coverage service is unavailable.")
    try:
        result = _request(handler, url, service, principal)
    except http_base.Reply as response:
        result = response
    except SnapshotExpired as error:
        result = http_base.Reply(
            410,
            {
                "error": "snapshot_expired",
                "message": "Coverage snapshot expired. Refresh to continue.",
                "currentRevision": error.current_revision,
            },
            _NO_STORE,
        )
    except AuthzDenied as error:
        code = "forbidden" if error.status == 403 else "not_found"
        result = _error(error.status, code, error.message)
    except ExportTooLarge as error:
        result = _error(413, "export_too_large", str(error))
    except ValueError as error:  # Includes QueryError, which carries a reader-safe validation code.
        result = _error(400, "invalid_request", str(error))
    return result
