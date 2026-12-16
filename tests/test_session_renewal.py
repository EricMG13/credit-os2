"""The renewed session cookie on the running service (K3a.4), over HTTP and over HTTPS.

The application's own server runs behind the test-only switch with a session whose times the test
sets back. Expected values are written here; ``SESSION_LENGTH`` is read, never restated. No
network beyond the test's own localhost server.
"""

import hashlib
import json
import logging
import os
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from account_fixtures import get_or_make_account

import react_frontend
from deploy_workflow import http_base
from deploy_workflow.accounts import sessions, store
from react_frontend import Server, make_server

NAME = "credit_os_session"
HOST_NAME = f"__Host-{NAME}"
ORIGIN = "https://credit.example"
CLEARED = f"{NAME}=; Max-Age=0; Path=/"
DEVICE = "credit_os_device=" + "d" * 43 + "; Path=/"
OWN_LENGTH = int(sessions.SESSION_LENGTH.total_seconds())


@contextmanager
def running(
    accounts_dir: Path, tmp_path: Path, environ: dict[str, str], *, switch: bool = True
) -> Iterator[Server]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body></body></html>",
        encoding="utf-8",
    )
    with (
        TemporaryDirectory(dir=None if os.name == "nt" else "/tmp") as root,
        make_server(
            Path(root),
            web=web,
            environ=environ,
            sign_in=True,
            accounts_dir=accounts_dir,
            **({"passcode_routes": True} if switch else {}),  # the keyword exists only once built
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
def accounts_dir(tmp_path: Path) -> Path:
    return tmp_path / "accounts-store"


@pytest.fixture
def server(accounts_dir: Path, tmp_path: Path) -> Iterator[Server]:
    with running(accounts_dir, tmp_path, {}) as made:
        yield made


@pytest.fixture
def secure(accounts_dir: Path, tmp_path: Path) -> Iterator[Server]:
    """The same service with its public HTTPS origin set and no Entra setting at all."""
    with running(accounts_dir, tmp_path, {"CREDIT_OS_HTTPS_ORIGIN": ORIGIN}) as made:
        yield made


def ask(
    server: Server,
    token: str,
    path: str = "/auth/me",
    method: str = "GET",
    *,
    extra: dict[str, str] | None = None,
) -> tuple[int, list[tuple[str, str]], bytes]:
    port = server.server_address[1]
    https = server.origin_scheme == "https"  # set by the service from its public origin
    host = "credit.example" if https else f"127.0.0.1:{port}"
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", host)
        connection.putheader("Cookie", f"{HOST_NAME if https else NAME}={token}")
        if method != "GET":
            connection.putheader("Origin", f"{ORIGIN if https else f'http://{host}'}")
            connection.putheader("Content-Length", "0")
        for name, value in (extra or {}).items():
            connection.putheader(name, value)
        connection.endheaders()
        reply = connection.getresponse()
        return reply.status, reply.msg.items(), reply.read()
    finally:
        connection.close()


def session_cookies(headers: list[tuple[str, str]]) -> list[str]:
    return [value for name, value in headers if name.lower() == "set-cookie"]


def new_session(accounts_dir: Path, created: datetime, profile_type: str = "reader") -> str:
    db = store.open_db(accounts_dir)
    try:
        account = get_or_make_account(
            db, "A. Kovac", "a.kovac@example.org", profile_type, now=created
        )
        return sessions.mint_session(db, account.id, now=created)
    finally:
        db.close()


def stale(accounts_dir: Path, profile_type: str = "reader") -> str:
    """A live session whose last use was 61 minutes ago."""
    return new_session(accounts_dir, datetime.now(UTC) - timedelta(minutes=61), profile_type)


def row_of(accounts_dir: Path, token: str) -> tuple[str, str, str] | None:
    db = store.open_db(accounts_dir)
    try:
        row = db.execute(
            "SELECT created_at, last_used_at, expires_at FROM sessions WHERE token_hash=?",
            (hashlib.sha256(token.encode()).hexdigest(),),
        ).fetchone()
        return None if row is None else (row[0], row[1], row[2])
    finally:
        db.close()


def only_cookie(headers: list[tuple[str, str]], name: str, token: str) -> Any:
    cookies = session_cookies(headers)
    assert len(cookies) == 1
    jar: SimpleCookie = SimpleCookie()
    jar.load(cookies[0])
    morsel = jar[name]
    assert morsel.value == token  # the token does not change
    assert int(morsel["max-age"]) == OWN_LENGTH
    assert (morsel["path"], morsel["samesite"], bool(morsel["httponly"])) == ("/", "Lax", True)
    assert morsel["domain"] == ""
    return morsel


def test_a_get_after_an_hour_carries_one_renewed_cookie_and_the_next_none(
    server: Server, accounts_dir: Path
) -> None:
    token = stale(accounts_dir)
    status, headers, body = ask(server, token)
    assert status == 200
    assert json.loads(body)["account"]["display_name"] == "A. Kovac"
    assert not only_cookie(headers, NAME, token)["secure"]  # plain HTTP: no Secure
    row = row_of(accounts_dir, token)
    assert row is not None
    assert abs(datetime.now(UTC) - datetime.fromisoformat(row[1])) < timedelta(minutes=2)
    assert (
        datetime.fromisoformat(row[2]) - datetime.fromisoformat(row[1]) == sessions.SESSION_LENGTH
    )
    assert session_cookies(ask(server, token)[1]) == []  # used a moment ago: nothing to renew


def test_over_https_the_renewed_cookie_is_secure_and_host_bound(
    secure: Server, accounts_dir: Path
) -> None:
    token = stale(accounts_dir)
    status, headers, _ = ask(secure, token)
    assert status == 200
    assert only_cookie(headers, HOST_NAME, token)["secure"]
    assert session_cookies(ask(secure, token)[1]) == []


def test_over_https_a_reply_that_clears_the_host_cookie_gets_no_second_one(
    secure: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cleared = f"{HOST_NAME}=; Max-Age=0; Path=/; Secure"

    def answer(*_: object) -> None:
        raise http_base.Reply(204, b"", cookies=(cleared,))

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    _, headers, _ = ask(secure, stale(accounts_dir), "/anything")
    assert session_cookies(headers) == [cleared]


def test_a_session_used_within_the_hour_is_not_renewed(server: Server, accounts_dir: Path) -> None:
    token = new_session(accounts_dir, datetime.now(UTC) - timedelta(minutes=30))
    before = row_of(accounts_dir, token)
    assert session_cookies(ask(server, token)[1]) == []
    assert row_of(accounts_dir, token) == before


def test_a_refresh_that_wrote_nothing_sends_no_cookie(
    server: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sessions, "refresh", lambda *_, **__: False)  # it lost the race
    status, headers, _ = ask(server, stale(accounts_dir))
    assert status == 200
    assert session_cookies(headers) == []


def test_an_error_reply_the_application_builds_is_renewed_too(
    server: Server, accounts_dir: Path
) -> None:
    token = stale(accounts_dir)
    status, headers, _ = ask(server, token, "/connected/no-such-thing")
    assert status == 404
    only_cookie(headers, NAME, token)


def test_a_post_that_is_not_one_of_the_four_is_renewed(server: Server, accounts_dir: Path) -> None:
    token = stale(accounts_dir)
    status, headers, _ = ask(server, token, "/auth/me", "POST", extra={"Sec-Fetch-Site": "none"})
    assert status == 405  # the route refuses the method; the session was still in use
    only_cookie(headers, NAME, token)


@pytest.mark.parametrize(
    "path", ["/auth/sign-out", "/auth/sign-in", "/auth/invite", "/auth/accounts/999/disable"]
)
def test_a_post_that_replaces_or_ends_the_session_is_never_extended_or_renewed(
    server: Server, accounts_dir: Path, path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    real = sessions.refresh

    def watched(*args: Any, **kwargs: Any) -> bool:
        calls.append(path)
        return real(*args, **kwargs)

    monkeypatch.setattr(sessions, "refresh", watched)
    token = stale(accounts_dir, "admin" if path.endswith("/disable") else "reader")
    before = row_of(accounts_dir, token)
    status, headers, _ = ask(server, token, path, "POST", extra={"Sec-Fetch-Site": "same-origin"})
    assert status != 403  # the request was not turned away before the gate
    assert not [c for c in session_cookies(headers) if c.startswith(f"{NAME}={token}")]
    after = row_of(accounts_dir, token)
    assert after is None or after == before  # a real sign-out deletes the row; none extends it
    assert calls == []  # the gate did not even try: sign-out would delete the row first


@pytest.mark.parametrize("header", ["Set-Cookie", "set-cookie"])
def test_a_reply_that_sets_the_cookie_itself_gets_no_second_one(
    server: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch, header: str
) -> None:
    def answer(*_: object) -> None:
        raise http_base.Reply(200, b"x", {"Content-Type": "text/plain", header: CLEARED})

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    token = stale(accounts_dir)
    before = row_of(accounts_dir, token)
    _, headers, _ = ask(server, token, "/anything")
    assert session_cookies(headers) == [CLEARED]
    after = row_of(accounts_dir, token)
    assert after is not None
    assert before is not None
    assert after[1] != before[1]  # the store row was still extended


def test_a_reply_that_carries_its_own_cookie_in_cookies_gets_no_second_one(
    server: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(*_: object) -> None:
        raise http_base.Reply(204, b"", cookies=(CLEARED, DEVICE))

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    _, headers, _ = ask(server, stale(accounts_dir), "/anything")
    assert session_cookies(headers) == [CLEARED, DEVICE]


@pytest.mark.parametrize("where", ["cookies", "headers"])
def test_another_cookie_on_the_reply_is_kept_beside_the_renewed_one(
    server: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    def answer(*_: object) -> None:
        if where == "cookies":
            raise http_base.Reply(200, b"x", {"Content-Type": "text/plain"}, cookies=(DEVICE,))
        raise http_base.Reply(200, b"x", {"Content-Type": "text/plain", "Set-Cookie": DEVICE})

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    token = stale(accounts_dir)
    _, headers, _ = ask(server, token, "/anything")
    cookies = session_cookies(headers)
    assert len(cookies) == 2
    assert DEVICE in cookies
    assert [c for c in cookies if c.startswith(f"{NAME}={token};")]


def test_a_compressed_reply_keeps_the_renewed_cookie(
    server: Server, accounts_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def answer(*_: object) -> None:
        raise http_base.Reply(
            200, b"<p>" + b"credit " * 400 + b"</p>", {"Content-Type": "text/html"}
        )

    monkeypatch.setattr(react_frontend, "_app_get", answer)
    token = stale(accounts_dir)
    _, headers, _ = ask(server, token, "/anything", extra={"Accept-Encoding": "gzip"})
    assert ("Content-Encoding", "gzip") in headers
    only_cookie(headers, NAME, token)


def test_a_failed_refresh_still_answers_and_logs_one_warning_without_the_token(
    server: Server,
    accounts_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def locked(*_: object, **__: object) -> bool:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(sessions, "refresh", locked)
    token = stale(accounts_dir)
    before = row_of(accounts_dir, token)
    caplog.set_level(logging.WARNING)
    status, headers, body = ask(server, token)
    assert status == 200
    assert json.loads(body)["account"]["display_name"] == "A. Kovac"
    assert session_cookies(headers) == []  # nothing was renewed, so nothing is claimed
    assert row_of(accounts_dir, token) == before
    warnings = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(warnings) == 1
    text = warnings[0].getMessage() + str(warnings[0].args) + (warnings[0].exc_text or "")
    assert token not in text
    assert hashlib.sha256(token.encode()).hexdigest() not in text


def test_with_the_switch_off_nothing_is_renewed(accounts_dir: Path, tmp_path: Path) -> None:
    with running(accounts_dir, tmp_path, {}, switch=False) as server:
        token = stale(accounts_dir)
        before = row_of(accounts_dir, token)
        status, headers, _ = ask(server, token)
        assert status == 200  # today's service still answers the request
        assert session_cookies(headers) == []
        assert row_of(accounts_dir, token) == before


def test_with_the_switch_off_an_https_origin_without_entra_stops_the_start(
    accounts_dir: Path, tmp_path: Path
) -> None:
    with (
        pytest.raises(ValueError),
        running(accounts_dir, tmp_path, {"CREDIT_OS_HTTPS_ORIGIN": ORIGIN}, switch=False),
    ):
        pytest.fail("the server started")
