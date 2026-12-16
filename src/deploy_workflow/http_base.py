"""The hardened ``http.server`` base of the run start service, and through it of the React
application's server, which hosts Signal.

The service has no login and may be reachable from other machines, so every request is hostile
input. The rules are specified in the module docstring of ``run_start/service.py``; this module is
their one implementation. Plain ``http.server``; no framework.

What every service on this base shares lives here: the server with its connection ceiling, the
reply type, the checks every request passes before any body byte is read
(``Handler.serve_request``, in this order: the target is a path, ``Host``, ``Sec-Fetch-Site``,
``Origin``, no ``Transfer-Encoding``; an HTTP/0.9 request line is closed with no reply before
them), the ``Content-Length`` and JSON body rules, the headers every response carries, the fixed
500, and the way a file is served (``contained_file``).

What a service may set differently is a named parameter, never a branch on which service it is.
The run start service sets the parameters below; the application built on it inherits them:

``Server.connection_limits``
    The most connections open at once, read for every connection.
``Server.per_address_limit``
    The most connections open at once from one peer address, or ``None``.
``Handler.connection_deadline``
    Maximum lifetime in seconds for one connection, or ``None``.
``Handler.logger``
    The service's own logger.

Routes, methods, body size limits and the kind of JSON value accepted stay in each service.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import mimetypes
import os
import socket
import threading
import urllib.parse
from collections import deque
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic
from typing import Any, cast

from deploy_workflow.platform_io import flags as flag_bits
from deploy_workflow.platform_io import regular_open

__all__ = [
    "FAILED",
    "JSON",
    "WILDCARD_MESSAGE",
    "Body",
    "ClientGone",
    "Handler",
    "Reply",
    "Server",
    "contained_file",
    "hosts",
    "json_value",
    "read_regular",
    "refuse",
    "wildcard",
]

log = logging.getLogger(__name__)
_WORK = threading.local()

JSON = "application/json; charset=utf-8"
FAILED = "the service failed; see its log"
WILDCARD_MESSAGE = (
    "--host: pass this machine's own address, not 0.0.0.0 (no Host header would match)"
)


# What ``BaseHTTPRequestHandler`` does to the text it logs: C0, DEL and C1 characters and the
# backslash are written as escapes, so a request cannot forge a log line or drive the terminal.
_ESCAPES = {
    **{code: f"\\x{code:02x}" for code in (*range(0x20), *range(0x7F, 0xA0))},
    ord("\\"): "\\\\",
}


def printable(text: str) -> str:
    """``text`` with control characters (C0, DEL, C1) and backslashes escaped for a log line."""
    return text.translate(_ESCAPES)


class ClientGone(Exception):
    """The client's connection failed while its request body was being read."""


class Body:
    """The request body, whose reads turn a reset or timeout of the client's connection into
    ``ClientGone``, so that the same errors raised elsewhere are not taken for a client leaving."""

    def __init__(self, stream: Any) -> None:
        self._stream = stream

    def read(self, size: int = -1) -> bytes:
        try:
            return cast(bytes, self._stream.read(size))
        except (ConnectionError, TimeoutError) as error:
            raise ClientGone(str(error)) from error


class AdmissionBusy(Exception):
    pass


def check_deadline() -> None:
    budget: tuple[threading.Event, float] | None = getattr(_WORK, "budget", None)
    if budget is not None and (budget[0].is_set() or monotonic() >= budget[1]):
        raise AdmissionBusy


class AdmissionGate:
    def __init__(
        self, max_active: int = 8, max_queued: int = 16, timeout_seconds: float = 5.0
    ) -> None:
        self.max_active, self.max_queued = max_active, max_queued
        self.timeout_seconds, self.active, self._closed = timeout_seconds, 0, False
        self._condition = threading.Condition()
        self._queue: deque[object] = deque()
        self._pool: ThreadPoolExecutor | None = None

    def _admit(self, deadline: float) -> None:
        if self._closed or self.max_active <= 0:
            raise AdmissionBusy
        if not self._queue and self.active < self.max_active:
            return
        if len(self._queue) >= self.max_queued:
            raise AdmissionBusy
        ticket = object()
        self._queue.append(ticket)
        try:
            self._condition.wait_for(
                lambda: self._closed or self._queue[0] is ticket and self.active < self.max_active,
                deadline - monotonic(),
            )
            if self._closed or monotonic() >= deadline:
                raise AdmissionBusy
        finally:
            self._queue.remove(ticket)
            self._condition.notify_all()

    def run[T](self, fn: Callable[[], T]) -> T:
        deadline, cancel = monotonic() + self.timeout_seconds, threading.Event()
        admitted = threading.Event()
        released = True

        def release() -> None:
            nonlocal released
            with self._condition:
                if not released:
                    released = True
                    self.active -= 1
                    self._condition.notify_all()

        def work() -> T:
            admitted.wait()
            _WORK.budget = (cancel, deadline)
            try:
                check_deadline()
                result = fn()
                check_deadline()
                return result
            finally:
                del _WORK.budget
                release()

        with self._condition:
            self._admit(deadline)
            if self._pool is None:
                self._pool = ThreadPoolExecutor(max_workers=self.max_active)
            self.active, released = self.active + 1, False
            try:
                future = self._pool.submit(work)
            except BaseException:
                cancel.set()
                admitted.set()
                release()
                raise
            future.add_done_callback(lambda job: release() if job.cancelled() else None)
            admitted.set()
        done, _ = wait({future}, timeout=max(0, deadline - monotonic()))
        if not done or future.cancelled():
            cancel.set()
            future.cancel()
            raise AdmissionBusy
        return future.result()

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)


class Reply(Exception):  # control flow: it carries the response, not a failure
    """``cookies`` are whole ``Set-Cookie`` values, each sent as its own header."""

    def __init__(
        self,
        status: int,
        body: Any,
        headers: dict[str, str] | None = None,
        *,
        cookies: tuple[str, ...] = (),
    ) -> None:
        super().__init__(status)
        if isinstance(cookies, (str, bytes, bytearray, Mapping)):
            raise TypeError(
                "cookies must be a sequence of Set-Cookie strings, not str, bytes, bytearray, "
                "or Mapping"
            )
        self.status, self.body, self.headers = status, body, headers or {}
        self.cookies = tuple(cookies)


def refuse(status: int, text: str) -> Reply:
    return Reply(status, {"error": text})


def _strip_brackets(host: str) -> str:
    if host.startswith("[") and host.endswith("]") and _parse_ipv6(host[1:-1]) is not None:
        return host[1:-1]
    return host


def _parse_ipv6(host: str) -> ipaddress.IPv6Address | None:
    try:
        parsed = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return None
    return parsed if isinstance(parsed, ipaddress.IPv6Address) else None


class Server(ThreadingHTTPServer):
    """A server bound to ``address`` as given, answering only to that host and its bound port."""

    daemon_threads = True
    # Raise TCP listen backlog from stdlib's default of 5 so concurrent bursts up to
    # MAX_CONNECTIONS = 64 do not overflow the kernel accept queue on macOS.
    request_queue_size = 128
    allowed_hosts: frozenset[str]
    advertised_port: int
    origin_scheme = "http"

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler]) -> None:
        self.active_connections = 0
        self._per_address: dict[str, int] = {}
        self._count = threading.Lock()
        bind_host = _strip_brackets(address[0])
        if _parse_ipv6(bind_host) is not None:
            self.address_family = socket.AF_INET6
        super().__init__((bind_host, address[1]), handler)
        self.advertised_port = self.server_address[1]
        self.allowed_hosts = hosts(bind_host, self.advertised_port)

    def connection_limits(self) -> int:
        """The most connections open at once."""
        raise NotImplementedError

    def per_address_limit(self) -> int | None:
        """The most connections open at once from one peer address, or ``None``."""
        return None

    def verify_request(self, request: Any, client_address: Any) -> bool:
        most = self.connection_limits()
        most_per_address = self.per_address_limit()
        address = str(client_address[0]) if client_address else ""
        with self._count:
            held = self._per_address.get(address, 0)
            if self.active_connections >= most or (
                most_per_address is not None and held >= most_per_address
            ):
                return False  # closed by the server loop with no handler thread
            self.active_connections += 1
            self._per_address[address] = held + 1
        return True

    def _release(self, client_address: Any) -> None:
        address = str(client_address[0]) if client_address else ""
        with self._count:
            self.active_connections -= 1
            held = self._per_address.get(address, 0)
            if held <= 1:
                self._per_address.pop(address, None)
            else:
                self._per_address[address] = held - 1

    def process_request(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request(request, client_address)
        except BaseException:
            # the handler thread never ran (the OS refused it), so it cannot release
            self._release(client_address)
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release(client_address)


class Handler(BaseHTTPRequestHandler):
    """One request per connection, checked before any body byte is read.

    A service subclasses this, sets ``timeout`` and ``server_version``, and gives each ``do_*``
    method it serves a call of ``serve_request`` with its route.
    """

    sys_version = ""
    logger: logging.Logger = log
    _deadline: threading.Timer | None = None
    _deadline_lock: threading.Lock | None = None

    def connection_deadline(self) -> float | None:
        """Maximum lifetime in seconds for one connection, or ``None``."""
        return None

    def setup(self) -> None:
        super().setup()
        seconds = self.connection_deadline()
        if seconds is not None and seconds > 0:
            client = str(self.client_address[0]) if self.client_address else ""
            lock = threading.Lock()
            self._deadline_lock = lock
            timer = threading.Timer(seconds, self._expire)
            timer.args = (self.connection, client, self.logger, timer.finished, lock)
            timer.daemon = True
            self._deadline = timer
            timer.start()

    @staticmethod
    def _expire(
        connection: socket.socket,
        client: str,
        logger: logging.Logger,
        cancelled: threading.Event | None = None,
        lock: threading.Lock | None = None,
    ) -> None:
        with lock if lock is not None else contextlib.nullcontext():
            if cancelled is not None and cancelled.is_set():
                return
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                return
            logger.info("%s connection deadline reached", printable(client))

    def finish(self) -> None:
        try:
            lock = self._deadline_lock
            with lock if lock is not None else contextlib.nullcontext():
                if self._deadline is not None:
                    self._deadline.cancel()
                    self._deadline = None
        finally:
            super().finish()

    def log_message(self, format: str, *args: Any) -> None:
        method, path = self._safe_request_metadata()
        self.logger.info("%s %s %s", self.address_string(), method, path)

    def log_request(self, code: Any = "-", size: Any = "-") -> None:
        """Log status and parsed request fields without formatting the raw request line."""
        method, path = self._safe_request_metadata()
        status = getattr(code, "value", code)
        self.logger.info('%s "%s %s" %s %s', self.address_string(), method, path, status, size)

    def log_error(self, format: str, *args: Any) -> None:
        """Log an error category and status without formatting untrusted parser details."""
        method, path = self._safe_request_metadata()
        safe_request = f"{method} {path}".strip()
        if format == "code %d, message %s" and len(args) >= 2:
            status, detail = args[:2]
            category = self._safe_error_category(detail)
            diagnostic = f"HTTP error response {status} ({category})"
        elif format == "Request timed out: %r":
            diagnostic = "request timed out"
        else:
            diagnostic = "request processing error"
        if safe_request:
            self.logger.info("%s %s: %s", self.address_string(), safe_request, diagnostic)
        else:
            self.logger.info("%s: %s", self.address_string(), diagnostic)

    def _safe_request_metadata(self) -> tuple[str, str]:
        """Use parsed method/path or a query-stripped fallback for parser failures."""
        method = getattr(self, "command", None)
        path = getattr(self, "path", None)
        if isinstance(method, str) and isinstance(path, str):
            return printable(method), printable(self._safe_request_target(path))

        request_line = getattr(self, "requestline", "")
        words = request_line.split(maxsplit=2)
        if len(words) >= 2:
            return printable(words[0]), printable(self._safe_request_target(words[1]))
        return "", ""

    @staticmethod
    def _safe_request_target(target: str) -> str:
        """The request-target path without query or fragment, even when its syntax is invalid."""
        if not target.startswith("/"):
            return "<non-path target>"
        return target.split("?", 1)[0].split("#", 1)[0]

    @staticmethod
    def _safe_error_category(detail: Any) -> str:
        """A fixed parser/error category, without any request-derived detail."""
        categories = (
            "Bad request version",
            "Bad request syntax",
            "Bad HTTP/0.9 request type",
            "Invalid HTTP version",
            "Unsupported method",
            "Line too long",
            "Too many headers",
        )
        if isinstance(detail, str):
            for category in categories:
                if detail.startswith(category):
                    return category
        return "request rejected"

    def _safe_path(self) -> str:
        """The current request path for service logs, without query or fragment values."""
        return self._safe_request_metadata()[1]

    def serve_request(self, route: Callable[[urllib.parse.SplitResult], Reply | None]) -> None:
        """Check the request, then send what ``route`` returns or raises; None is a 404."""
        if self.request_version == "HTTP/0.9":
            self.close_connection = True  # no headers exist to check and none can be sent
            self.logger.info("%s: HTTP/0.9 request closed", self.address_string())
            return
        try:
            if not self.path.startswith("/"):
                raise refuse(400, "the request target must be a path")
            self.check_origin()
            if self.headers.get("Transfer-Encoding") is not None:
                raise refuse(411, "a body needs Content-Length")
            reply = route(urllib.parse.urlsplit(self.path))
            if reply is None:
                raise refuse(404, "not found")
            self.send_reply(reply)
        except Reply as reply:
            self.send_reply(reply)
        except ClientGone as gone:
            # A client that reset or stalled mid-body is not a service failure: one info line. Only
            # the reading of the request body raises this; the same errors met anywhere else (a
            # timeout on the shared folder) fall to the 500 below.
            self.logger.info(
                "%s %s: connection lost (%s)",
                printable(self.command),
                self._safe_path(),
                printable(str(gone)),
            )
            self.close_connection = True
        except Exception:
            # The only catch-all, documented: whatever a handler raises becomes a 500 with fixed
            # text. The traceback goes to the log; neither it, the exception text nor any
            # environment value (the provider key) reaches the client. KeyboardInterrupt and
            # SystemExit (BaseException) are not caught.
            self.logger.exception("%s %s", printable(self.command), self._safe_path())
            self.send_reply(refuse(500, FAILED))

    def check_origin(self) -> None:
        service = cast(Server, self.server)
        found = self.headers.get_all("Host") or []
        if len(found) != 1:
            raise refuse(403, "this address is not the one the service was started on")
        host = found[0].lower() if service.origin_scheme == "https" else found[0]
        if host not in service.allowed_hosts:
            raise refuse(403, "this address is not the one the service was started on")
        site = self.headers.get_all("Sec-Fetch-Site")
        if site is not None and site not in (["same-origin"], ["none"]) and not self.navigation():
            raise refuse(403, "the request came from another site")
        origins = self.headers.get_all("Origin") or []
        acceptable = [f"{service.origin_scheme}://{host}"]
        default_port = 443 if service.origin_scheme == "https" else 80
        suffix = f":{default_port}"
        if service.advertised_port == default_port and host.endswith(suffix):
            acceptable.append(
                f"{service.origin_scheme}://{host[: -len(suffix)]}"
            )  # browsers leave the default port out
        if (self.command != "GET" or origins) and not (
            len(origins) == 1 and origins[0] in acceptable
        ):
            raise refuse(403, "the request did not come from the service's own page")

    def navigation(self) -> bool:
        """A top-level navigation to a document: only a GET with both fetch-metadata values."""
        return (
            self.command == "GET"
            and self.headers.get_all("Sec-Fetch-Mode") == ["navigate"]
            and self.headers.get_all("Sec-Fetch-Dest") == ["document"]
        )

    def end_headers(self) -> None:
        # Here, not in send_reply, so the replies http.server writes itself (501, 400, 414) carry
        # them.
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()

    def send_reply(self, reply: Reply) -> None:
        if isinstance(reply.body, bytes):
            data, headers = reply.body, reply.headers
        else:
            data = json.dumps(reply.body, ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": JSON, "Cache-Control": "no-store", **reply.headers}
        try:
            self.send_response(reply.status)
            bodyless = 100 <= reply.status < 200 or reply.status == 204
            if not bodyless:
                self.send_header("Content-Length", str(len(data)))
            for name, value in headers.items():
                self.send_header(name, value)
            for cookie in reply.cookies:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            if self.command != "HEAD" and not bodyless:
                self.wfile.write(data)
        except OSError as error:  # the peer went away or stalled: nothing more can be said to it
            self.logger.info(
                "%s %s: reply not delivered (%s)",
                printable(self.command),
                self._safe_path(),
                printable(str(error)),
            )

    def content_length(self) -> int:
        """``Content-Length`` as a number; 411 when absent, 400 when it is no length."""
        values = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") is not None or not values:
            raise refuse(411, "a body needs Content-Length")
        text = values[0].strip()
        if len(values) != 1 or not (text.isascii() and text.isdigit()) or len(text) > 15:
            raise refuse(400, "Content-Length is not a length")
        return int(text)

    def sized_body(self, limit: int) -> bytes:
        """The whole body, of at most ``limit`` bytes; 411, 413 or 400 otherwise."""
        length = self.content_length()
        if length > limit:
            raise refuse(413, f"a request body is at most {limit // 1024} KiB")
        data = Body(self.rfile).read(length)  # a connection that fails meanwhile is ClientGone
        if len(data) != length:
            raise refuse(400, "the request body ended early")
        return data

    def json_body(self, limit: int) -> Any:
        """The body as one JSON value of at most ``limit`` bytes; 411, 413 or 400 otherwise."""
        return json_value(self.sized_body(limit))


def json_value(data: bytes) -> Any:
    """``data`` as the one JSON value it spells in UTF-8; 400 otherwise."""
    try:
        return json.loads(data.decode("utf-8"))
    except (ValueError, RecursionError):  # bad UTF-8, bad JSON, or nesting past the parser
        raise refuse(400, "the request body is not valid JSON") from None


def contained_file(
    base: Path,
    relative: str,
    *,
    direct: bool,
    headers: Mapping[str, str],
    logger: logging.Logger = log,
) -> Reply:
    """The reply serving a regular file inside ``base``; anything else is a 404.

    The final path is decided first (``index.html`` appended for a folder), then resolved with
    links followed, and that resolved path is what is checked and read. ``direct`` also
    requires the file to sit in ``base`` itself. The type comes from the file name; ``headers``
    follow it.
    """
    root = base.resolve()
    data: bytes | None = None
    try:
        wanted = root / urllib.parse.unquote(relative, errors="strict").lstrip("/")
        if wanted.resolve().is_dir():
            wanted = wanted / "index.html"
        target = wanted.resolve()
        if target.is_relative_to(root) and (not direct or target.parent == root):
            data = read_regular(target, logger)
    except (UnicodeDecodeError, ValueError, OSError):  # not UTF-8, a NUL, a loop of links
        data = None
    if data is None:
        raise refuse(404, "not found")
    kind = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return Reply(200, data, {"Content-Type": kind, **headers})


def read_regular(
    path: Path, logger: logging.Logger = log, *, limit: int | None = None
) -> bytes | None:
    """The bytes of ``path`` read from one handle, or None when it is not a regular file; with
    ``limit``, at most that many of them.

    The handle is opened by ``platform_io.regular_open`` (binary where the platform has the flag,
    without following a link, without waiting on a FIFO) and its own ``fstat`` decides, so a file
    swapped for a link after the path was checked is not read."""
    # O_NONBLOCK: opening a FIFO must not wait for a writer (it would hold this handler's thread).
    flags = flag_bits("O_RDONLY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK")
    try:
        fd = regular_open(path, flags)  # adds O_BINARY where it exists; refuses a link or non-file
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError as error:  # a link where O_NOFOLLOW forbids it (ELOOP), or not readable
        logger.info("library file %s not served: %s", path.name, error)
        return None
    with os.fdopen(fd, "rb") as handle:  # the handle owns the descriptor now
        return handle.read() if limit is None else handle.read(limit)


def wildcard(host: str) -> bool:
    """True when ``host`` is empty or resolves to an address that means every interface."""
    host = _strip_brackets(host)
    if not host:
        return True
    try:
        found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        return False  # not an address: binding it fails with its own message
    for *_, sockaddr in found:
        address = ipaddress.ip_address(str(sockaddr[0]).partition("%")[0])
        mapped = getattr(address, "ipv4_mapped", None)
        if address.is_unspecified or (mapped is not None and mapped.is_unspecified):
            return True
    return False


def hosts(host: str, port: int) -> frozenset[str]:
    """The ``Host`` values answered for a service started on ``host:port``."""
    bare = _strip_brackets(host)
    parsed = _parse_ipv6(bare)
    if parsed is not None:
        _, sep, zone = bare.partition("%")
        formatted = f"[{parsed.compressed}{sep}{zone}]"
        names = [formatted, "localhost"] if parsed == ipaddress.IPv6Address("::1") else [formatted]
    else:
        names = [bare, "localhost"] if bare == "127.0.0.1" else [bare]
    allowed = {f"{name}:{port}" for name in names}
    if port == 80:
        allowed.update(names)  # a browser leaves the default port out of Host
    return frozenset(allowed)
