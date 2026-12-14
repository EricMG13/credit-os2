"""One reply can carry several ``Set-Cookie`` headers (K3a.1).

Both ``send_reply`` functions are read from a real socket (the plain handler and the application's,
gzip path included). Expected header lines are written by hand. Localhost only."""

import inspect
import os
import socket
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
from urllib.parse import SplitResult

import pytest
from test_http_base import _Plain, _PlainHandler

import react_frontend
from deploy_workflow.http_base import Reply
from react_frontend import make_server

SESSION = "credit_os_session=" + "s" * 43 + "; HttpOnly; SameSite=Lax; Path=/; Max-Age=2592000"
# the comma inside Expires is part of one cookie: it must not be read as a separator
DEVICE = "credit_os_device=" + "d" * 43 + "; Path=/; Expires=Wed, 21 Oct 2026 07:28:00 GMT"
BOTH = (SESSION, DEVICE)
BIG = ("<p>" + "credit " * 400 + "</p>").encode()  # compressible, far above the 256-byte floor


def raw_get(port: int, path: str, extra: str = "") -> tuple[str, list[str], bytes]:
    """The status line, the raw header lines and the body of one GET, read off the socket."""
    request = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{extra}Connection: close\r\n\r\n"
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(request.encode())
        chunks = []
        while chunk := sock.recv(65536):
            chunks.append(chunk)
    head, _, body = b"".join(chunks).partition(b"\r\n\r\n")
    status, *lines = head.decode("latin-1").split("\r\n")
    return status, lines, body


def cookie_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if line.lower().startswith("set-cookie:")]


def test_reply_holds_its_cookies_as_a_tuple_and_by_keyword_only() -> None:
    assert Reply(200, b"").cookies == ()
    assert Reply(200, b"", None, cookies=BOTH).cookies == BOTH
    with pytest.raises(TypeError):
        cast(Any, Reply)(200, b"", None, BOTH)
    assert inspect.signature(Reply).parameters["cookies"].kind is inspect.Parameter.KEYWORD_ONLY


# -- the plain http_base handler ---------------------------------------------------------------


class _CookieHandler(_PlainHandler):
    def _route(self, url: SplitResult) -> Reply | None:
        match url.path:
            case "/bytes":
                return Reply(200, b"page", {"Content-Type": "text/plain"}, cookies=BOTH)
            case "/json":
                return Reply(200, {"ok": True}, cookies=BOTH)
            case "/none":
                return Reply(200, {"ok": True})
            case "/mixed":
                return Reply(200, b"x", {"Set-Cookie": DEVICE}, cookies=(SESSION,))
            case "/gone":
                return Reply(204, b"", cookies=(SESSION,))
        return None


@pytest.fixture
def plain() -> Iterator[int]:
    server = _Plain(("127.0.0.1", 0), _CookieHandler)
    thread = threading.Thread(target=server.serve_forever, args=(0.02,))
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize("path", ["/bytes", "/json"])
def test_the_plain_handler_sends_each_cookie_as_its_own_header(plain: int, path: str) -> None:
    status, lines, _ = raw_get(plain, path)
    assert status.split()[1] == "200"
    assert cookie_lines(lines) == [f"Set-Cookie: {SESSION}", f"Set-Cookie: {DEVICE}"]


def test_the_plain_handler_keeps_a_set_cookie_header_beside_the_cookies(plain: int) -> None:
    _, lines, _ = raw_get(plain, "/mixed")
    assert sorted(cookie_lines(lines)) == sorted(
        [f"Set-Cookie: {SESSION}", f"Set-Cookie: {DEVICE}"]
    )


def test_the_plain_handler_sends_no_cookie_unless_the_reply_has_one(plain: int) -> None:
    assert cookie_lines(raw_get(plain, "/none")[1]) == []


def test_the_plain_handler_keeps_a_cookie_on_a_bodyless_reply(plain: int) -> None:
    status, lines, body = raw_get(plain, "/gone")
    assert status.split()[1] == "204"
    assert body == b""
    assert cookie_lines(lines) == [f"Set-Cookie: {SESSION}"]


# -- the application's handler, with and without its gzip path -----------------------------------


@contextmanager
def application(monkeypatch: pytest.MonkeyPatch, reply: Reply) -> Iterator[int]:
    """The real application server (sign-in off) whose every GET answers ``reply``."""

    def answer(*_: object) -> None:
        raise reply

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    with (
        TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
        TemporaryDirectory() as web,
    ):
        folder = Path(web)
        (folder / "index.html").write_text(
            "<html><head><meta content=\"connect-src 'none'\"></head></html>", encoding="utf-8"
        )
        with make_server(Path(root), web=folder, environ={}) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                yield server.server_address[1]
            finally:
                server.shutdown()
                thread.join()


def test_the_application_sends_both_cookies_through_its_gzip_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    html = {"Content-Type": "text/html; charset=utf-8"}
    with application(monkeypatch, Reply(200, BIG, html, cookies=BOTH)) as port:
        status, lines, body = raw_get(port, "/x", "Accept-Encoding: gzip\r\n")
        assert status.split()[1] == "200"
        assert "Content-Encoding: gzip" in lines  # the gzip path really ran
        assert len(body) < len(BIG)
        assert cookie_lines(lines) == [f"Set-Cookie: {SESSION}", f"Set-Cookie: {DEVICE}"]
        plainly = raw_get(port, "/x")  # no Accept-Encoding: the same body, uncompressed
        assert plainly[2] == BIG
        assert cookie_lines(plainly[1]) == [f"Set-Cookie: {SESSION}", f"Set-Cookie: {DEVICE}"]


def test_the_application_sends_both_cookies_on_a_json_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with application(monkeypatch, Reply(200, {"ok": True}, cookies=BOTH)) as port:
        _, lines, _ = raw_get(port, "/x", "Accept-Encoding: gzip\r\n")
        assert cookie_lines(lines) == [f"Set-Cookie: {SESSION}", f"Set-Cookie: {DEVICE}"]


def test_the_application_sends_a_cookie_on_a_bodyless_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with application(monkeypatch, Reply(204, b"", cookies=(SESSION,))) as port:
        status, lines, _ = raw_get(port, "/x")
        assert status.split()[1] == "204"
        assert cookie_lines(lines) == [f"Set-Cookie: {SESSION}"]


def test_the_application_sends_no_cookie_unless_the_reply_has_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with application(monkeypatch, Reply(200, BIG, {"Content-Type": "text/html"})) as port:
        assert cookie_lines(raw_get(port, "/x", "Accept-Encoding: gzip\r\n")[1]) == []
