"""HTTP adapter for Coverage v2 reads and complete-before-send CSV exports."""

import json
import re
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import partial
from math import isfinite
from typing import Any
from urllib.parse import SplitResult, parse_qsl, unquote

from deploy_workflow import http_base
from deploy_workflow.http_base import AdmissionGate, check_deadline

from .analytics import SeriesModeError
from .authz import AuthzDenied, Principal
from .csv_export import ExportTooLarge
from .query_engine import MAX_SAFE_INT, MAX_TRACE_LIMIT, QueryError
from .service import CoverageService, Envelope
from .snapshot_store import SnapshotExpired

QUERY_PATH = "/connected/coverage/query"
SERIES_PATH = "/connected/coverage/series"
COMPARE_PATH = "/connected/coverage/compare"
EXPORT_PATH = "/connected/coverage/export"
ISSUER_RE = re.compile(r"/connected/coverage/issuer/([0-9A-Za-z._~!*()':%-]{1,3072})")
TRACE_RE = re.compile(r"/connected/coverage/trace/([0-9A-Za-z._~!*()':%-]{1,3072})")
MAX_BODY = 64 * 1024
MAX_JSON_RESPONSE_BYTES = 4 * 1024 * 1024

_K = ("watchlistId", "portfolioScope", "runFolder")
_SCOPE = {"scopeKind": "kind", "scopeKey": "key"} | {k: k for k in _K}
_REF = {f"recRef{k[0].upper()}{k[1:]}": k for k in ("kind", "key", "runFolder", "watchlistId")}
_BAD_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_NO_STORE = {"Cache-Control": "no-store"}
_S = {"sector": ("key",), "standing": ("key",), "watchlist": ("watchlistId",)}
_SELECTOR_FIELDS = _S | {"portfolio": ("key", *_K[1:]), "run": ("key", _K[2])}
_FALLBACK_GATE = _DEFAULT_GATE = AdmissionGate()


def is_coverage_v2_path(path: str) -> bool:
    return path.startswith("/connected/coverage/")


def _error(
    status: int, code: str, message: str, *, headers: dict[str, str] | None = None
) -> http_base.Reply:
    return http_base.Reply(status, {"error": code, "message": message}, _NO_STORE | (headers or {}))


def _decode_segment(raw: str) -> str:
    try:
        key = "" if _BAD_ESCAPE.search(raw) else unquote(raw, errors="strict")
    except UnicodeDecodeError:
        key = ""
    if not 0 < len(key) <= 256 or key in {".", ".."} or re.search(r"[/\\\x00-\x1f\x7f-\x9f]", key):
        raise QueryError("Invalid path identifier.")
    return key


def _route(path: str, query: str) -> tuple[str, str, str]:
    if path in {QUERY_PATH, SERIES_PATH, COMPARE_PATH, EXPORT_PATH}:
        return "POST", path, ""
    if path == "/connected/coverage/meta":
        return "GET", "meta", ""
    if path == "/connected/coverage/issuer" and query:
        return "GET", "issuer", ""
    for endpoint, pattern in (("issuer", ISSUER_RE), ("trace", TRACE_RE)):
        if match := pattern.fullmatch(path):
            return "GET", endpoint, _decode_segment(match[1])
    raise _error(404, "not_found", "Unknown Coverage route.")


def _read_json(handler: http_base.Handler) -> dict[str, Any]:
    try:
        raw = handler.sized_body(MAX_BODY)
    except http_base.Reply as reply:
        codes = {400: "invalid_request", 411: "length_required", 413: "body_too_large"}
        raise _error(reply.status, codes[reply.status], reply.body["error"]) from None
    try:
        body = json.loads(raw.decode("utf-8"), parse_float=Decimal, parse_constant=int)
    except (ValueError, RecursionError, InvalidOperation):
        raise QueryError("The request body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise _error(400, "invalid_request", "The request body must be a JSON object.")
    return body


def _params(query: str, allowed: set[str]) -> dict[str, str]:
    if _BAD_ESCAPE.search(query):
        raise QueryError("Malformed query parameter encoding.")
    try:
        pairs = parse_qsl(query, True, True, errors="strict", max_num_fields=len(allowed))
    except ValueError:
        raise QueryError("Malformed query parameters.") from None
    params = dict(pairs)
    if len(params) != len(pairs) or params.keys() - allowed:
        raise QueryError("Unknown or repeated query parameter.")
    if any(not value.strip() or not value.isprintable() for value in params.values()):
        raise QueryError("Invalid query parameter value.")
    return params


def _page_integer(raw: str, minimum: int, maximum: int) -> int:
    digits = raw.lstrip("0") or "0"
    ok = raw.isascii() and raw.isdecimal() and len(digits) <= len(str(maximum))
    value = int(digits) if ok else -1
    if not minimum <= value <= maximum:
        raise QueryError("Invalid trace page.")
    return value


def _selector(params: dict[str, str], fields: dict[str, str]) -> dict[str, str] | None:
    selected = {key: params[name] for name, key in fields.items() if name in params}
    if selected and "kind" not in selected:
        raise QueryError("A selector requires its kind.")
    allowed = {"kind", *_SELECTOR_FIELDS.get(selected.get("kind", ""), ())}
    if selected.keys() - allowed or (
        selected.get("portfolioScope") == "standing" and "runFolder" in selected
    ):
        raise QueryError("Unexpected selector parameter.")
    return selected or None


def _get_request(query: str, endpoint: str, key: str) -> tuple[str, dict[str, Any]]:
    extra = {
        "issuer": _SCOPE.keys() | _REF.keys() | (set() if key else {"issuerKey"}),
        "trace": {"offset", "limit"},
    }
    params = _params(query, {"snapshotRevision"} | extra.get(endpoint, set()))
    result: dict[str, Any] = {"requested_revision": params.get("snapshotRevision")}
    if endpoint == "trace":
        if "snapshotRevision" not in params:
            raise QueryError("snapshotRevision is required for trace requests.")
        result.update(
            offset=_page_integer(params.get("offset", "0"), 0, MAX_SAFE_INT),
            limit=_page_integer(params.get("limit", str(MAX_TRACE_LIMIT)), 1, MAX_TRACE_LIMIT),
        )
    if endpoint == "issuer":
        if not key:
            key = params.get("issuerKey", "")
            if not 0 < len(key) <= 256 or key in {".", ".."} or "\\" in key:
                raise QueryError("Invalid issuer key.")
        scope = _selector(params, _SCOPE)
        if scope and scope["kind"] == "sector" and "key" in scope:
            scope["value"] = scope.pop("key")
        result.update(scope=scope, rec_ref=_selector(params, _REF))
    return key, result


_JSON_ENCODE = json.JSONEncoder(ensure_ascii=False, allow_nan=False).encode
_STR_CHUNK = 16_384


def _small_decimal(value: Decimal) -> str | None:
    return str(value) if value.is_finite() else None


_FAST_SAFE = json.JSONEncoder(ensure_ascii=False, allow_nan=False, default=_small_decimal).encode


def _small_json_value(value: Any, kind: type[Any], safe: bool) -> bool:
    if kind is bool or value is None:
        return True
    if kind is int:
        return int.bit_length(value) <= 128
    if kind is float:
        return isfinite(value)
    return (
        safe
        and kind is Decimal
        and Decimal.__sizeof__(value) == Decimal.__basicsize__
        and abs(value.adjusted()) <= 100
    )


def _small_json_dict(value: dict[str, Any], safe: bool) -> bool:
    """Bound the native encoder's input by depth, entry count and total text length."""
    stack: list[tuple[dict[str, Any] | list[Any] | tuple[Any, ...], int]] = [(value, 0)]
    entries = chars = 0
    while stack:
        node, depth = stack.pop()
        entries += 1 + len(node)
        if depth > 12 or entries > 1_998:
            return False
        if isinstance(node, dict):
            if not all(type(key) is str for key in node):
                return False
            chars += sum(map(len, node))
        for item in node.values() if isinstance(node, dict) else node:
            kind = type(item)
            if kind is str:
                chars += len(item)
            elif kind in (dict, list, tuple):
                stack.append((item, depth + 1))
            elif not _small_json_value(item, kind, safe):
                return False
        if chars > _STR_CHUNK:
            return False
    return True


class _TooLarge(Exception):
    pass


def _dec_over(value: Decimal, extra: int, adj: int, rem: int) -> bool:
    if extra > 4096:
        lo, hi = (extra // 8 - 1) * 19 + 1, (extra // 8) * 19
        if lo > rem or hi + max(8, 4 + len(str(abs(adj)))) <= rem:
            return lo > rem
        q = (k for k in range(lo, hi + 1) if value.same_quantum(Decimal(f"1e{adj + 1 - k}")))
        n = next(q, 0)
    elif extra <= 0 and rem >= 128:
        return False
    else:
        n = len(value.as_tuple().digits)
    exp, s = adj + 1 - n, int(value.is_signed())
    if n == 0:
        return True
    if exp <= 0 and adj >= -6:
        return s + (n if exp == 0 else n + 1 if adj >= 0 else 2 - exp) > rem
    return s + n + (n > 1) + 2 + len(str(abs(adj))) > rem


class _Enc:
    __slots__ = ("buf", "kcache", "limit", "ops", "safe", "seen", "vcache")

    def __init__(self, limit: int, *, safe: bool = False) -> None:
        self.buf, self.limit, self.safe, self.ops = bytearray(), limit, safe, 0
        self.kcache: dict[str, bytes] = {}
        self.vcache: dict[str, bytes] = {}
        self.seen: set[int] = set()

    def _sv(self, text: str, suffix: bytes = b"") -> bytes:
        cache, cap = (self.kcache, 512) if suffix else (self.vcache, 1024)
        if (b := cache.get(text)) is None:
            b = _JSON_ENCODE(text).encode("utf-8") + suffix
            if len(cache) < cap:
                cache[text] = b
        return b

    def write_str(self, text: str) -> None:
        if len(self.buf) + 2 + len(text) > self.limit:
            raise _TooLarge
        if len(text) <= _STR_CHUNK:
            self.buf.extend(self._sv(text) if len(text) <= 128 else _JSON_ENCODE(text).encode())
            return
        self.buf.extend(b'"')
        for i in range(0, len(text), _STR_CHUNK):
            check_deadline()
            self.buf.extend(_JSON_ENCODE(text[i : i + _STR_CHUNK]).encode()[1:-1])
            if len(self.buf) + 1 > self.limit:
                raise _TooLarge
        self.buf.extend(b'"')

    def write_decimal(self, value: Decimal) -> None:
        if not value.is_finite():
            self.buf.extend(b"null")
            return
        rem = self.limit - len(self.buf) - 2 - len(self.seen)
        extra, adj = Decimal.__sizeof__(value) - type(value).__basicsize__, value.adjusted()
        if rem <= 0 or abs(adj) > self.limit or _dec_over(value, extra, adj, rem):
            raise _TooLarge
        self.buf.extend(f'"{value}"'.encode("ascii"))

    def write_key(self, key: Any) -> None:
        if type(key) is str and len(key) <= 128:
            self.buf.extend(self._sv(key, b": "))
        elif isinstance(key, str):
            self.write_str(str(key))
            self.buf.extend(b": ")
        elif key is None or (self.safe and isinstance(key, float) and not isfinite(key)):
            self.buf.extend(b'"null": ')
        else:
            raw = _JSON_ENCODE(key if isinstance(key, (bool, int, float)) else {key: 0})
            self.buf.extend(f'"{raw}": '.encode())
        if len(self.buf) > self.limit:
            raise _TooLarge

    def write_container(self, obj: Mapping[Any, Any] | list[Any] | tuple[Any, ...]) -> None:
        is_dict = type(obj) is dict or (type(obj) not in (list, tuple) and isinstance(obj, Mapping))
        if len(self.buf) + 2 + max(0, len(obj) * (5 if is_dict else 3) - 2) > self.limit:
            raise _TooLarge
        if (oid := id(obj)) in self.seen:
            raise ValueError("Circular reference detected")
        self.seen.add(oid)
        try:
            self.buf.append(123 if is_dict else 91)
            for idx, entry in enumerate(obj.items() if isinstance(obj, Mapping) else obj):
                if idx:
                    self.buf.extend(b", ")
                if is_dict:
                    self.write_key(entry[0])
                self.write(entry[1] if is_dict else entry)
            self.buf.append(125 if is_dict else 93)
        finally:
            self.seen.remove(oid)

    def write(self, value: Any) -> None:
        self.ops += 1
        if self.ops & 255 == 0:
            check_deadline()
        kind = type(value)
        if kind is str and len(value) <= _STR_CHUNK:
            self.buf.extend(self._sv(value) if len(value) <= 64 else _JSON_ENCODE(value).encode())
        elif kind is int:
            self.buf.extend(str(value).encode("ascii"))
        elif kind is bool:
            self.buf.extend(b"true" if value else b"false")
        elif value is None:
            self.buf.extend(b"null")
        elif kind is dict or kind is list or kind is tuple:
            self.write_container(value)
        else:
            self._write_other(value, kind)
        if len(self.buf) > self.limit:
            raise _TooLarge

    def _write_other(self, value: Any, kind: type[Any]) -> None:
        if (kind is Decimal or isinstance(value, Decimal)) and self.safe:
            self.write_decimal(value)
        elif isinstance(value, str):
            self.write_str(str(value))
        elif kind is float and self.safe and not isfinite(value):
            self.buf.extend(b"null")
        elif isinstance(value, (list, tuple)) or (self.safe and isinstance(value, Mapping)):
            self.write_container(value)
        elif self.safe and isinstance(value, date):
            self.buf.extend(self._sv(value.isoformat()))
        else:
            self.buf.extend(_JSON_ENCODE(value).encode("utf-8"))


def _encode_bounded(
    value: Any, limit: int = MAX_JSON_RESPONSE_BYTES, *, safe: bool = False
) -> bytes | None:
    check_deadline()
    if type(value) is dict and limit >= 262_144 and _small_json_dict(value, safe):
        raw = (_FAST_SAFE if safe else _JSON_ENCODE)(value).encode("utf-8")
        check_deadline()
        return raw if len(raw) <= limit else None
    enc = _Enc(limit, safe=safe)
    try:
        enc.write(value)
    except _TooLarge:
        return None
    check_deadline()
    return bytes(enc.buf)


_encode_safe = partial(_encode_bounded, safe=True)


def _json_reply(payload: Envelope | None) -> http_base.Reply:
    if payload is None:
        return _error(404, "not_found", "Coverage item not found.")
    if (encoded := _encode_bounded(payload)) is None:
        return _error(413, "response_too_large", "Coverage response exceeds 4 MiB.")
    return http_base.Reply(200, encoded, {"Content-Type": http_base.JSON, **_NO_STORE})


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
        cd = f'attachment; filename="{filename}"'
        hdrs = _NO_STORE | {"Content-Type": "text/csv; charset=utf-8", "Content-Disposition": cd}
        return http_base.Reply(200, content, hdrs)
    if endpoint == QUERY_PATH:
        if (raw := service.query_json(principal, data, _encode_safe)) is None:
            return _error(413, "response_too_large", "Coverage response exceeds 4 MiB.")
        return http_base.Reply(200, raw, {"Content-Type": http_base.JSON, **_NO_STORE})
    method = (
        partial(service.series, presentation=True) if endpoint == SERIES_PATH else service.compare
    )
    return _json_reply(method(principal, data))


def _prepare_request(
    handler: http_base.Handler, url: SplitResult, service: CoverageService, principal: Principal
) -> Callable[[], http_base.Reply]:
    allowed, endpoint, key = _route(url.path, url.query)
    if handler.command != allowed:
        raise _error(405, "method_not_allowed", "Method not allowed.", headers={"Allow": allowed})
    is_post = allowed == "POST"
    if url.fragment or (is_post and url.query):
        raise QueryError("Unexpected query or fragment.")
    if not is_post and "Content-Length" in handler.headers and handler.content_length() > MAX_BODY:
        raise _error(413, "body_too_large", "A request body is at most 64 KiB.")
    key, data = (key, _read_json(handler)) if is_post else _get_request(url.query, endpoint, key)

    def respond() -> http_base.Reply:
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
            msg = "Coverage snapshot expired. Refresh to continue."
            response = _error(410, "snapshot_expired", msg)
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
    except http_base.AdmissionBusy:
        msg = "Coverage service is busy. Retry shortly."
        result = _error(503, "service_busy", msg, headers={"Retry-After": "1"})
    except AuthzDenied as error:
        code = "forbidden" if error.status == 403 else "not_found"
        result = _error(error.status, code, error.message)
    except ExportTooLarge as error:
        result = _error(413, "export_too_large", str(error))
    except (QueryError, SeriesModeError) as error:
        result = _error(400, "invalid_request", str(error))
    return result
