"""B4 answer key for startup, account migration, office HTTP, sessions and the host CLI."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import partial
from http.client import HTTPConnection, HTTPException, HTTPMessage
from http.cookies import BaseCookie, CookieError, Morsel, SimpleCookie
from pathlib import Path
from typing import Any, NamedTuple, NoReturn
from urllib.parse import urlsplit

import pytest
from account_fixtures import PASSCODE, make_account

import react_frontend
from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.run_start import service
from react_frontend import Server, make_server
from react_frontend import __main__ as launcher

ACCOUNTS = "CREDIT_OS_ACCOUNTS_DIR"
ENTRA_KEYS = ("CREDIT_OS_ENTRA_TENANT", "CREDIT_OS_ENTRA_CLIENT")
HTTPS = "CREDIT_OS_HTTPS_ORIGIN"
OFFICE = "https://credit.example.org"
ENTRA_REMOVED = (
    "CREDIT_OS_ENTRA_TENANT and CREDIT_OS_ENTRA_CLIENT are no longer used: Credit OS signs "
    "people in with invite codes and passcodes. Remove them and start again."
)
OFFICE_NEEDS_STORE = (
    "the office address needs the account store's folder (--accounts-dir or CREDIT_OS_ACCOUNTS_DIR)"
)
SESSION = "credit_os_session"
DAY_30 = timedelta(days=30)


class Paths(NamedTuple):
    root: Path
    web: Path
    accounts: Path


@dataclass(frozen=True, repr=False)
class _Secret[T]:
    value: T

    def __repr__(self) -> str:
        return "<redacted>"


@dataclass(frozen=True)
class Reply:
    status: int
    headers: HTTPMessage = field(repr=False)
    body: bytes = field(repr=False)

    def _json(self) -> _Secret[Any]:
        try:
            return _Secret[Any](json.loads(self.body))
        except ValueError:
            pytest.fail("HTTP fixture response was not valid JSON", pytrace=False)

    def json_field(self, *keys: str) -> Any:
        field = self._json()
        for key in keys:
            field = _Secret[Any](field.value[key])
        return field.value

    def has_error(self, message: str) -> bool:
        payload: object = self._json().value
        return payload == {"error": message}

    @property
    def cookie_count(self) -> int:
        return len(self.headers.get_all("Set-Cookie", []))

    @property
    def cookies(self) -> _Secret[BaseCookie[str]]:
        parsed: _Secret[BaseCookie[str]] = _Secret(SimpleCookie())
        try:
            for header in map(_Secret[str], self.headers.get_all("Set-Cookie", [])):
                parsed.value.load(header.value)
        except CookieError:
            pytest.fail("HTTP fixture response had a malformed cookie", pytrace=False)
        return parsed

    def cookie(self, name: str) -> _Secret[Morsel[str]]:
        return _Secret(self.cookies.value[name])

    def session_token(self) -> _Secret[str]:
        return _Secret(self.cookie(SESSION).value.value)


@dataclass(frozen=True)
class Client:
    port: int
    origin: str | None = None

    def request(
        self,
        method: str,
        path: str,
        body: _Secret[dict[str, str]] | None = None,
        headers: _Secret[dict[str, str]] | None = None,
    ) -> Reply:
        origin = self.origin or f"http://localhost:{self.port}"
        defaults = {"Host": urlsplit(origin).netloc}
        if method != "GET":
            defaults["Origin"] = origin
        if body is not None:
            defaults["Content-Type"] = "application/json"
        data = _Secret(None if body is None else json.dumps(body.value).encode())
        wire_headers = _Secret(defaults | ({} if headers is None else headers.value))
        try:
            with closing(HTTPConnection("127.0.0.1", self.port, timeout=10)) as connection:
                connection.request(method, path, data.value, wire_headers.value)
                with connection.getresponse() as reply:
                    return Reply(reply.status, reply.msg, reply.read())
        except (HTTPException, OSError, ValueError) as error:
            pytest.fail(f"HTTP fixture request failed: {type(error).__name__}", pytrace=False)


@contextmanager
def running(server: Server, origin: str | None = None) -> Iterator[Client]:
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        yield Client(server.server_address[1], origin)
    finally:
        server.shutdown()
        worker.join()


@pytest.fixture
def paths(tmp_path: Path) -> Paths:
    root, web = tmp_path / "root", tmp_path / "web"
    root.mkdir()
    web.mkdir()
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" content="connect-src \'none\'">'
        "</head><body>Workspace</body></html>",
        encoding="utf-8",
    )
    return Paths(root, web, tmp_path / "accounts")


def write_front(web: Path) -> None:
    assets = web / "front-assets"
    assets.mkdir()
    (web / "front.html").write_text(
        '<html><head><script type="module" src="/front-assets/entry.js"></script></head>'
        '<body id="front-entry"></body></html>',
        encoding="utf-8",
    )
    (assets / "entry.js").write_text('document.title = "Credit OS";\n', encoding="utf-8")


def cli_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (*ENTRA_KEYS, HTTPS, ACCOUNTS):
        monkeypatch.delenv(name, raising=False)


def start_cli(
    paths: Paths,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    inspect: Callable[[Client, str], None],
) -> None:
    calls = 0

    def inspect_started_service(_scheduler: object) -> NoReturn:
        nonlocal calls
        calls += 1
        output = capsys.readouterr()
        port = urlsplit(output.out.strip()).port
        assert port is not None
        inspect(Client(port), output.err)
        raise KeyboardInterrupt

    argv = ["react_frontend", "--root", str(paths.root), "--port", "0", *flags]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(launcher, "serve", partial(react_frontend.serve, web=paths.web))
    monkeypatch.setattr(service, "_loop", inspect_started_service)
    launcher.main()
    assert calls == 1


def forbid_start(*_args: object, **_kwargs: object) -> NoReturn:
    pytest.fail("a refused start reached the scheduler, store or models request", pytrace=False)


def session_header(token: _Secret[str]) -> _Secret[dict[str, str]]:
    return _Secret({"Cookie": f"{SESSION}={token.value}"})


def session_key(token: _Secret[str]) -> str:
    return hashlib.sha256(token.value.encode()).hexdigest()


def schema_version(db: sqlite3.Connection) -> int:
    row = db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    assert row is not None
    return int(row[0])


def version_three(folder: Path, monkeypatch: pytest.MonkeyPatch) -> sqlite3.Connection:
    with monkeypatch.context() as patch:
        patch.setattr(store, "MIGRATIONS", store.MIGRATIONS[:3])
        return store.open_db(folder)


@pytest.mark.parametrize("setting", [*ENTRA_KEYS, HTTPS])
def test_k41_refused_live_start(
    setting: str, paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_environment(monkeypatch)
    monkeypatch.setenv(setting, OFFICE if setting == HTTPS else "")
    if setting != HTTPS:
        monkeypatch.setenv(ACCOUNTS, str(paths.accounts))
    argv = ["react_frontend", "--root", str(paths.root), "--copilot-preflight"]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(launcher, "_seat_models", forbid_start)
    monkeypatch.setattr(react_frontend, "_connected_scheduler", forbid_start)
    monkeypatch.setattr(store, "open_db", forbid_start)

    with pytest.raises(SystemExit) as raised:
        launcher.main()

    assert raised.value.code == 2
    expected = OFFICE_NEEDS_STORE if setting == HTTPS else ENTRA_REMOVED
    assert capsys.readouterr().err == f"{expected}\n"
    assert not paths.accounts.exists()


@pytest.mark.parametrize("source", ["flag", "environment", "off"])
def test_k41_store_selects_sign_in(
    source: str, paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_environment(monkeypatch)
    flags = []
    if source == "flag":
        flags.extend(["--accounts-dir", str(paths.accounts)])
    elif source == "environment":
        monkeypatch.setenv(ACCOUNTS, str(paths.accounts))
    write_front(paths.web)

    def inspect(client: Client, stderr: str) -> None:
        page = client.request("GET", "/" if source == "off" else "/workspace")
        if source == "off":
            assert stderr.splitlines() == ["sign-in is off"]
            assert page.status == 200
            assert b"credit-os-sign-in" not in page.body
        else:
            assert "sign-in is off" not in stderr
            assert page.status == 303
            assert page.headers["Location"] == "/sign-in"
            front = client.request("GET", "/sign-in")
            assert front.status == 200
            assert b'id="front-entry"' in front.body

    start_cli(paths, monkeypatch, capsys, flags, inspect)
    assert (paths.accounts / "accounts.db").exists() is (source != "off")


def test_k42_migration_ends_v3_session(paths: Paths, monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC)
    with closing(version_three(paths.accounts, monkeypatch)) as db:
        assert schema_version(db) == 3
        account = make_account(db, "Migration Reader", "migration@example.org", now=now)
        token = _Secret(sessions.mint_session(db, account.id, now=now))
        current = sessions.session_account(db, token.value, now=now)
        assert current == account
        original = db.execute("SELECT created_at, last_used_at FROM sessions").fetchone()
        assert original is not None

    with closing(store.open_db(paths.accounts)) as db:
        assert schema_version(db) == 4
        current = sessions.session_account(db, token.value, now=now)
        assert current is None
        assert store.account_by_id(db, account.id) == account
        kept = db.execute(
            "SELECT created_at, last_used_at, expires_at FROM sessions WHERE token_hash=?",
            (session_key(token),),
        ).fetchall()
        assert [tuple(row) for row in kept] == [(*original, original[0])]
        removed = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('passcodes', 'registration_attempts')"
        ).fetchall()
        assert removed == []


def assert_cookie(cookie: _Secret[Morsel[str]], *, max_age: str, secure: bool) -> None:
    actual: tuple[object, ...] = (
        cookie.value["httponly"],
        cookie.value["samesite"],
        cookie.value["path"],
        cookie.value["max-age"],
        cookie.value["secure"],
    )
    assert actual == (True, "Lax", "/", max_age, True if secure else "")


def test_k43_office_origin_and_cookies(paths: Paths) -> None:
    write_front(paths.web)
    with (
        make_server(
            paths.root, web=paths.web, accounts_dir=paths.accounts, environ={HTTPS: OFFICE}
        ) as server,
        running(server, OFFICE) as client,
    ):
        now = datetime.now(UTC)
        email = "office@example.org"
        with closing(store.open_db(paths.accounts)) as db:
            make_account(db, "Office Reader", email, now=now)
        payload = _Secret({"email": email, "passcode": PASSCODE})
        path = "/auth/sign-in"
        wrong_origin = client.request(
            "POST", path, payload, _Secret({"Origin": "https://other.example.org"})
        )
        assert wrong_origin.status == 403
        for host in ("other.example.org", f"127.0.0.1:{client.port}"):
            assert client.request("GET", "/sign-in", headers=_Secret({"Host": host})).status == 403
        assert client.request("GET", "/sign-in").status == 200
        reply = client.request("POST", path, payload)

    assert reply.status == 200
    assert reply.cookie_count == 2
    cookie_names = set(reply.cookies.value)
    assert cookie_names == {"__Host-credit_os_session", "__Host-credit_os_device"}
    assert_cookie(reply.cookie("__Host-credit_os_session"), max_age="2592000", secure=True)
    assert_cookie(reply.cookie("__Host-credit_os_device"), max_age="34560000", secure=True)
    has_domain = any(
        part.strip().partition("=")[0].lower() == "domain"
        for header in reply.headers.get_all("Set-Cookie", [])
        for part in header.split(";")[1:]
    )
    assert not has_domain


def test_k44_session_renews_then_expires(paths: Paths) -> None:
    with (
        make_server(
            paths.root, web=paths.web, accounts_dir=paths.accounts, environ={}, sign_in=True
        ) as server,
        running(server) as client,
        closing(store.open_db(paths.accounts)) as db,
    ):
        now = datetime.now(UTC)
        account = make_account(db, "Session Reader", "session@example.org", now=now)
        token = _Secret(sessions.mint_session(db, account.id, now=now - timedelta(minutes=61)))
        headers = session_header(token)
        reply = client.request("GET", "/auth/me", headers=headers)
        assert reply.status == 200
        assert reply.cookie_count == 1
        refreshed = reply.cookie(SESSION)
        same_token = secrets.compare_digest(refreshed.value.value, token.value)
        assert same_token
        assert_cookie(refreshed, max_age="2592000", secure=False)
        assert reply.headers["Cache-Control"] == "no-store"
        assert sessions.SESSION_LENGTH == DAY_30
        key = session_key(token)
        row = db.execute(
            "SELECT last_used_at, expires_at FROM sessions WHERE token_hash=?", (key,)
        ).fetchone()
        assert row is not None
        last, expiry = row
        assert datetime.fromisoformat(last) >= now
        assert datetime.fromisoformat(expiry) - datetime.fromisoformat(last) == DAY_30

        last_use = datetime.now(UTC) - DAY_30 - timedelta(seconds=1)
        with store.write_transaction(db):
            db.execute(
                "UPDATE sessions SET created_at=?, last_used_at=?, expires_at=? WHERE token_hash=?",
                (last_use.isoformat(), last_use.isoformat(), (last_use + DAY_30).isoformat(), key),
            )
        page = client.request("GET", "/workspace", headers=headers)
        assert page.status == 303
        assert page.headers["Location"] == "/sign-in"
        assert client.request("GET", "/auth/accounts", headers=headers).status == 401


def test_k45_removed_cli_is_a_usage_error(paths: Paths) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "deploy_workflow.accounts", "passcode", "set", "admin"],
        env=os.environ | {ACCOUNTS: str(paths.accounts)},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 2
    assert result.stderr.startswith("usage: python -m deploy_workflow.accounts ")
    assert result.stdout == ""
    assert not paths.accounts.exists()


def test_k45_cli_lists_four_states_without_writing(paths: Paths) -> None:
    now = datetime.now(UTC)
    expected = []
    with closing(store.open_db(paths.accounts)) as db:
        for state in ("active", "invited", "needs_invite", "disabled"):
            name, email = f"Fixture {state}", f"{state}@example.org"
            if state in {"invited", "needs_invite"}:
                at = now if state == "invited" else now - timedelta(days=8)
                account, _ = invites.create_account(
                    db, name=name, email=email, profile_type="reader", now=at
                )
            else:
                account = make_account(db, name, email, now=now)
            if state == "disabled":
                store.disable_account(db, account.id)
            expected.append(f"{account.id}\t{name}\t{email}\treader\t{state}")
    file = paths.accounts / "accounts.db"
    before = hashlib.sha256(file.read_bytes()).digest()
    result = subprocess.run(
        [sys.executable, "-m", "deploy_workflow.accounts", "accounts", "list"],
        env=os.environ | {ACCOUNTS: str(paths.accounts)},
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0
    assert result.stderr == ""
    assert sorted(result.stdout.splitlines()) == sorted(expected)
    assert hashlib.sha256(file.read_bytes()).digest() == before
