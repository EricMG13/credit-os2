"""The renewed session cookie never rides a shareable or late reply (fix round 1)."""

import http.client
import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_front_page_gate import front_folder
from test_session_renewal import NAME, ask, new_session, row_of, session_cookies, stale

import react_frontend
from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store
from react_frontend import Server, auth_gate, make_server

TEXT = {"Content-Type": "text/plain"}


@contextmanager
def front_server(base: Path, environ: dict[str, str] | None = None) -> Iterator[Server]:
    web = front_folder(base / "web")
    with (
        TemporaryDirectory(dir="/tmp") as root,
        make_server(
            Path(root),
            web=web,
            environ=environ or {},
            sign_in=True,
            accounts_dir=base / "accounts",
            passcode_routes=True,
        ) as server,
    ):
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture
def server(tmp_path: Path) -> Iterator[Server]:
    with front_server(tmp_path) as made:
        yield made


@pytest.fixture
def accounts(tmp_path: Path) -> Path:
    return tmp_path / "accounts"


def header(headers: list[tuple[str, str]], name: str) -> str | None:
    found = [v for k, v in headers if k.lower() == name.lower()]
    return found[0] if found else None


OPEN_PATHS = [
    "/sign-in",
    "/auth/me",
    "/symbol.svg",
    "/fonts/Geist-Regular.woff2",
    "/fonts/Geist-SemiBold.woff2",
    "/front-assets/front-Dk3x9QpA.js",
    "/front-assets/plain.js",
    "/library",
]


@pytest.mark.parametrize("path", OPEN_PATHS)
def test_a_reply_with_the_renewed_cookie_is_no_store_and_the_next_has_its_own_header_back(
    server: Server, accounts: Path, path: str
) -> None:
    fresh = new_session(accounts, datetime.now(UTC))
    _, headers, _ = ask(server, fresh, path)
    today = header(headers, "Cache-Control")  # what this reply says when nothing is renewed
    assert session_cookies(headers) == []
    token = stale(accounts)
    _, headers, _ = ask(server, token, path)
    assert len(session_cookies(headers)) == 1
    assert header(headers, "Cache-Control") == "no-store"
    _, headers, _ = ask(server, token, path)
    assert session_cookies(headers) == []
    assert header(headers, "Cache-Control") == today


@pytest.mark.parametrize("name", ["Cache-Control", "cache-control", "CACHE-CONTROL"])
def test_the_cache_header_is_replaced_in_any_letter_case(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    def answer(*_: object) -> None:
        raise http_base.Reply(200, b"x", {**TEXT, name: "public, max-age=86400"})

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    _, headers, _ = ask(server, stale(accounts), "/anything")
    cache = [v for k, v in headers if k.lower() == "cache-control"]
    assert cache == ["no-store"]


@pytest.mark.parametrize("change", ["deleted", "replaced"])
def test_a_session_ended_while_the_route_runs_gets_no_cookie(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    held, release = threading.Event(), threading.Event()

    def answer(*_: object) -> None:
        held.set()
        release.wait(timeout=10)
        raise http_base.Reply(200, b"x", TEXT)

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    token = stale(accounts)
    seen: list[list[tuple[str, str]]] = []
    thread = threading.Thread(target=lambda: seen.append(ask(server, token, "/anything")[1]))
    thread.start()
    assert held.wait(timeout=10)
    db = store.open_db(accounts)
    try:
        account = sessions.session_account(db, token, now=datetime.now(UTC))
        assert account is not None
        sessions.end_session(db, token)
        if change == "replaced":
            sessions.mint_session(db, account.id, now=datetime.now(UTC))
    finally:
        db.close()
    release.set()
    thread.join(timeout=20)
    assert [session_cookies(h) for h in seen] == [[]]


def test_the_gate_opens_the_store_for_writing_only_when_due(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = sessions.refresh

    def watched(*args: Any, **kwargs: Any) -> bool:
        calls.append("refresh")
        return real(*args, **kwargs)

    monkeypatch.setattr(sessions, "refresh", watched)
    ask(server, new_session(accounts, datetime.now(UTC) - timedelta(minutes=30)))
    assert calls == []
    ask(server, stale(accounts))
    assert calls == ["refresh"]


def test_a_locked_store_delays_the_reply_by_a_second_not_thirty(
    server: Server, accounts: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token = stale(accounts)
    before = row_of(accounts, token)
    holder = store.open_db(accounts)
    holder.execute("BEGIN IMMEDIATE")
    caplog.set_level(logging.WARNING)
    try:
        started = datetime.now(UTC)
        status, headers, _ = ask(server, token)  # the client gives up after five seconds
        waited = datetime.now(UTC) - started
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert status == 200
    assert session_cookies(headers) == []
    assert waited < timedelta(seconds=4)
    assert row_of(accounts, token) == before
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == ["session renewal failed (SQLITE_BUSY)"]


@pytest.mark.parametrize("route", ["raises", "returns"])
@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database is locked"),
        sqlite3.DatabaseError("file is not a database"),
        store.StoreError("the store is broken"),
        PermissionError("not readable"),
    ],
    ids=["operational", "database", "store", "permission"],
)
def test_a_failed_liveness_read_adds_no_cookie_and_logs_once(
    server: Server,
    accounts: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    route: str,
) -> None:
    real: Callable[..., Any] = sessions.session_account
    seen: list[int] = []

    def flaky(*args: Any, **kwargs: Any) -> Any:
        seen.append(1)
        if len(seen) == 2:  # the gate's read passes; the one before the cookie fails
            raise error
        return real(*args, **kwargs)

    def returned(*_: object) -> http_base.Reply:
        return http_base.Reply(200, b"x", TEXT)

    def raised(*_: object) -> None:
        raise http_base.Reply(200, b"x", TEXT)

    monkeypatch.setattr(sessions, "session_account", flaky)
    if route == "returns":
        monkeypatch.setattr(server.RequestHandlerClass, "_get", returned)
    else:
        monkeypatch.setattr(react_frontend, "_app_get", raised)
    caplog.set_level(logging.WARNING)
    status, headers, _ = ask(server, stale(accounts), "/anything")
    assert status == 200
    assert session_cookies(headers) == []
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert warnings == ["session renewal failed (unknown)"]  # a hand-made error has no name


def test_an_error_reply_never_renews_again(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []

    def broken(*_: object, **__: object) -> bool:
        calls.append(1)
        raise ValueError("a defect")

    def returned(*_: object) -> http_base.Reply:
        return http_base.Reply(200, b"x", TEXT)

    monkeypatch.setattr(auth_gate, "still_live", broken)
    monkeypatch.setattr(server.RequestHandlerClass, "_get", returned)
    status, headers, _ = ask(server, stale(accounts), "/anything")
    assert status == 500
    assert session_cookies(headers) == []
    assert calls == [1]


def test_the_liveness_read_creates_no_store(tmp_path: Path) -> None:
    assert auth_gate.still_live(tmp_path / "none", "x" * 43) is False
    assert not (tmp_path / "none").exists()


def test_a_store_error_from_the_refresh_is_the_ordinary_500(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object, **__: object) -> bool:
        raise store.StoreError("the store is broken")

    monkeypatch.setattr(sessions, "refresh", broken)
    status, headers, _ = ask(server, stale(accounts))
    assert status == 500
    assert session_cookies(headers) == []


def test_the_second_request_on_one_connection_does_not_inherit_the_renewal(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server.RequestHandlerClass, "protocol_version", "HTTP/1.1")
    token = stale(accounts)
    port = server.server_address[1]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.putrequest("GET", "/auth/me", skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", f"127.0.0.1:{port}")
        connection.putheader("Cookie", f"{NAME}={token}")
        connection.endheaders()
        first = connection.getresponse()
        first.read()
        assert len(session_cookies(first.msg.items())) == 1
        connection.putrequest("GET", "/auth/me", skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", "wrong.example")  # refused before the gate's renewal
        connection.putheader("Cookie", f"{NAME}={token}")
        connection.endheaders()
        second = connection.getresponse()
        second.read()
        assert second.status == 403
        assert session_cookies(second.msg.items()) == []
    finally:
        connection.close()


def test_the_second_request_on_one_connection_does_not_inherit_the_account(
    server: Server, accounts: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handler = server.RequestHandlerClass
    monkeypatch.setattr(handler, "protocol_version", "HTTP/1.1")
    real = handler.send_reply
    seen: list[object] = []

    def watched(self: Any, reply: http_base.Reply) -> None:
        seen.append(self.account)
        real(self, reply)

    monkeypatch.setattr(handler, "send_reply", watched)
    port = server.server_address[1]
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        for host in (f"127.0.0.1:{port}", "wrong.example"):  # the second is refused at the Host
            connection.putrequest("GET", "/auth/me", skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", host)
            connection.putheader("Cookie", f"{NAME}={new_session(accounts, datetime.now(UTC))}")
            connection.endheaders()
            connection.getresponse().read()
    finally:
        connection.close()
    assert seen[0] is not None
    assert seen[1] is None


def test_sign_out_over_https_clears_the_host_bound_cookie(tmp_path: Path) -> None:
    origin = "https://credit.example"
    with front_server(tmp_path, {"CREDIT_OS_HTTPS_ORIGIN": origin}) as server:
        token = new_session(tmp_path / "accounts", datetime.now(UTC))
        status, headers, _ = ask(server, token, "/auth/sign-out", "POST")
        assert status == 204
        assert session_cookies(headers) == [
            "__Host-credit_os_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax; Secure"
        ]
        assert row_of(tmp_path / "accounts", token) is None
