"""Real configured account directory and Admin mutation routes."""

from __future__ import annotations

import json
import logging
import shutil
import sqlite3
import tempfile
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path

import pytest
from account_fixtures import PASSCODE, make_account

from deploy_workflow.accounts import sessions, store
from react_frontend import make_server
from react_frontend.auth_gate import COOKIE
from react_frontend.auth_routes import AuthRoutes

FIRST = datetime(2026, 11, 26, 9, tzinfo=UTC)
SECOND = datetime(2026, 11, 26, 10, tzinfo=UTC)


class Browser:
    """One HTTP connection per call; keep Host and Origin explicit as a browser would."""

    def __init__(self, port: int) -> None:
        self.port = port

    def request(
        self,
        method: str,
        path: str,
        *,
        host: str = "localhost",
        cookie: str | None = None,
        body: bytes = b"",
    ) -> tuple[int, bytes, dict[str, str]]:
        connection = HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": f"{host}:{self.port}"}
        if method != "GET":
            headers["Origin"] = f"http://{host}:{self.port}"
            headers["Content-Length"] = str(len(body))
        if cookie:
            headers["Cookie"] = cookie
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            response_headers = dict(response.getheaders())
            for value in response.headers.get_all("Set-Cookie", []):
                if value.startswith(f"{COOKIE}="):
                    response_headers["Set-Cookie"] = value
            return response.status, response.read(), response_headers
        finally:
            connection.close()


def sign_in(browser: Browser, email: str, old_cookie: str | None = None) -> str:
    status, _, headers = browser.request(
        "POST",
        "/auth/sign-in",
        body=json.dumps({"email": email, "passcode": PASSCODE}).encode(),
        cookie=old_cookie,
    )
    assert status == 200
    return SimpleCookie(headers["Set-Cookie"])[COOKIE].value


def assert_no_auth_material(
    caplog: pytest.LogCaptureFixture, accounts_dir: Path, *secrets: str
) -> None:
    material = (PASSCODE, *secrets)
    assert '"POST /auth/sign-in"' in caplog.text
    assert all(secret not in caplog.text for secret in material)
    for path in accounts_dir.glob("accounts.db*"):
        data = path.read_bytes()
        assert all(secret.encode() not in data for secret in material)


@pytest.fixture
def app(tmp_path: Path) -> Iterator[tuple[Browser, Path, Path]]:
    with tempfile.TemporaryDirectory(prefix="s3root-", dir="/tmp") as directory:
        root = Path(directory)
        accounts = tmp_path / "accounts"
        web = tmp_path / "web"
        web.mkdir()
        (web / "index.html").write_text(
            "<html><head><meta content=\"connect-src 'none'\"></head></html>",
            encoding="utf-8",
        )
        with make_server(root, web=web, accounts_dir=accounts, environ={}) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                yield Browser(server.server_address[1]), accounts, root
            finally:
                server.shutdown()
                worker.join()


@pytest.fixture
def signed_app(app):
    return app[:2]


def create_account(
    accounts_dir: Path,
    name: str,
    profile_type: str,
    *,
    at: datetime | None = None,
    mint: bool = True,
) -> tuple[store.Account, str]:
    created = at or datetime.now(UTC)
    db = store.open_db(accounts_dir)
    try:
        account = make_account(
            db,
            name,
            f"{name.lower().replace(' ', '.')}@example.org",
            profile_type,
            now=created,
        )
        assert account is not None
        token = sessions.mint_session(db, account.id, now=created) if mint else ""
        return account, token
    finally:
        db.close()


def test_accounts_directory_safe_projection_and_read_only_latest_sign_in(signed_app) -> None:
    browser, accounts_dir = signed_app
    first, first_token = create_account(accounts_dir, "Test Admin", "admin")
    second, second_token = create_account(accounts_dir, "Test Analyst", "analyst")
    target, target_token = create_account(accounts_dir, "Test Reader", "reader")
    no_session, _ = create_account(accounts_dir, "Never Signed In", "reader", mint=False)
    db = store.open_db(accounts_dir)
    try:
        newer = sessions.mint_session(db, second.id, now=datetime.now(UTC))
        db.execute(
            "UPDATE sessions SET created_at=? WHERE account_id=?", (FIRST.isoformat(), first.id)
        )
        db.execute(
            "UPDATE sessions SET created_at=? WHERE account_id=? AND token_hash != ("
            "SELECT token_hash FROM sessions WHERE account_id=? ORDER BY created_at DESC LIMIT 1)",
            (FIRST.isoformat(), second.id, second.id),
        )
        db.execute(
            "UPDATE sessions SET created_at=? WHERE account_id=? AND token_hash=("
            "SELECT token_hash FROM sessions WHERE account_id=? ORDER BY created_at DESC LIMIT 1)",
            (SECOND.isoformat(), second.id, second.id),
        )
        db.execute(
            "UPDATE sessions SET created_at=? WHERE account_id=?", (SECOND.isoformat(), target.id)
        )
        db.commit()
        before = db.execute(
            "SELECT account_id, token_hash, created_at, last_used_at "
            "FROM sessions ORDER BY created_at"
        ).fetchall()
    finally:
        db.close()

    status, body, _ = browser.request("GET", "/auth/accounts", cookie=f"{COOKIE}={second_token}")
    assert status == 200
    value = json.loads(body)
    assert set(value) == {"accounts"}
    assert value["accounts"] == [
        {
            "id": first.id,
            "display_name": "Test Admin",
            "profile_type": "admin",
            "disabled": False,
            "signed_in_at": FIRST.isoformat(),
        },
        {
            "id": second.id,
            "display_name": "Test Analyst",
            "profile_type": "analyst",
            "disabled": False,
            "signed_in_at": SECOND.isoformat(),
        },
        {
            "id": target.id,
            "display_name": "Test Reader",
            "profile_type": "reader",
            "disabled": False,
            "signed_in_at": SECOND.isoformat(),
        },
        {
            "id": no_session.id,
            "display_name": "Never Signed In",
            "profile_type": "reader",
            "disabled": False,
            "signed_in_at": None,
        },
    ]
    assert all(
        set(row) == {"id", "display_name", "profile_type", "disabled", "signed_in_at"}
        for row in value["accounts"]
    )
    for token in (second_token, target_token):
        readable_status, readable_body, _ = browser.request(
            "GET", "/auth/accounts", cookie=f"{COOKIE}={token}"
        )
        assert (readable_status, readable_body) == (200, body)
    status_again, body_again, _ = browser.request(
        "GET", "/auth/accounts", cookie=f"{COOKIE}={first_token}"
    )
    assert status_again == 200
    assert json.loads(body_again)["accounts"] == [
        {
            **row,
            "email": account.email,
            "state": "active",
            "invite_expires_at": None,
        }
        for row, account in zip(value["accounts"], (first, second, target, no_session), strict=True)
    ]
    db = store.open_db(accounts_dir)
    try:
        after = db.execute(
            "SELECT account_id, token_hash, created_at, last_used_at "
            "FROM sessions ORDER BY created_at"
        ).fetchall()
        assert [tuple(row) for row in after] == [tuple(row) for row in before]
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 4
    finally:
        db.close()
    assert second_token != newer


def test_admin_disable_updates_safe_summary_and_blocks_old_session(signed_app) -> None:
    browser, accounts_dir = signed_app
    _, admin_token = create_account(accounts_dir, "Disabling Admin", "admin")
    target, target_token = create_account(accounts_dir, "Disabled Reader", "reader")
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/disable",
        cookie=f"{COOKIE}={admin_token}",
        body=b"",
    )
    assert status == 200
    summary = json.loads(body)["account"]
    assert summary["disabled"] is True
    assert summary["id"] == target.id
    db = store.open_db(accounts_dir)
    try:
        persisted = store.account_by_id(db, target.id)
        assert persisted is not None and persisted.disabled
    finally:
        db.close()
    status, body, _ = browser.request("GET", "/auth/accounts", cookie=f"{COOKIE}={target_token}")
    assert (status, json.loads(body)) == (401, {"error": "sign in first"})


def test_enable_requires_fresh_sign_in_and_preserves_analyst_profile(signed_app) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Directory Admin", "admin")
    admin_cookie = f"{COOKIE}={token}"
    account, _ = create_account(accounts_dir, "Returning", "reader", mint=False)
    old_cookie = f"{COOKIE}={sign_in(browser, account.email)}"
    target = account.id
    path = f"/auth/accounts/{target}"
    assert (
        browser.request(
            "POST", f"{path}/profile-type", cookie=admin_cookie, body=b'{"profile_type":"analyst"}'
        )[0]
        == 200
    )
    assert browser.request("POST", f"{path}/disable", cookie=admin_cookie, body=b"")[0] == 200
    assert browser.request("POST", f"{path}/enable", cookie=admin_cookie, body=b"x")[0] == 400
    status, data, _ = browser.request("POST", f"{path}/enable", cookie=admin_cookie, body=b"")
    assert status == 200
    assert json.loads(data)["account"]["disabled"] is False
    assert browser.request("GET", "/auth/accounts", cookie=old_cookie)[0] == 401

    fresh_cookie = f"{COOKIE}={sign_in(browser, account.email)}"
    assert fresh_cookie != old_cookie
    assert browser.request("POST", f"{path}/enable", cookie=admin_cookie, body=b"")[0] == 200
    status, data, _ = browser.request("GET", "/auth/me", cookie=fresh_cookie)
    assert status == 200
    account = json.loads(data)["account"]
    assert (account["id"], account["profile_type"]) == (target, "analyst")
    assert json.loads(browser.request("GET", "/connected/context", cookie=fresh_cookie)[1])[
        "run_access"
    ] == {"can_prepare": True, "analyst_name": None}
    names = ((b'{"analyst_name":"Ana R"}', 200), (b'{"analyst_name":"Ana Reyes"}', 400))
    for body, expected in names:
        assert (
            browser.request("POST", f"{path}/analyst-name", cookie=admin_cookie, body=body)[0]
            == expected
        )
        status, data, _ = browser.request("GET", "/connected/context", cookie=fresh_cookie)
        assert status == 200
        assert json.loads(data)["run_access"] == {"can_prepare": True, "analyst_name": "Ana R"}


def test_mutation_missing_target_and_out_of_range_id_do_not_echo_input(signed_app) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Missing Target Admin", "admin")
    missing = 999_999_999_999_999_999
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{missing}/disable",
        cookie=f"{COOKIE}={token}",
        body=b"",
    )
    assert (status, json.loads(body)) == (404, {"error": "account not found"})
    out_of_range = "9" * 19
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{out_of_range}/disable",
        cookie=f"{COOKIE}={token}",
        body=b"",
    )
    assert status == 404
    assert out_of_range.encode() not in body


def test_account_mutations_are_exact_post_routes(signed_app) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Exact Route Admin", "admin")
    target, _ = create_account(accounts_dir, "Exact Route Target", "reader")
    requests = (
        ("GET", f"/auth/accounts/{target.id}/disable"),
        ("POST", f"/auth/accounts/{target.id}/disable/"),
        ("POST", f"/auth/accounts/{target.id}/disabled"),
        ("POST", "/auth/accounts/"),
    )
    for method, path in requests:
        status, _, _ = browser.request(
            method,
            path,
            cookie=f"{COOKIE}={token}",
            body=b"" if method == "POST" else None,
        )
        assert status == 404, (method, path)


@pytest.mark.parametrize("body", [b"{", b'{"profile_type":"not-a-profile"}'])
def test_admin_invalid_profile_mutation_is_400_and_unchanged(signed_app, body: bytes) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Invalid Profile Admin", "admin")
    target, _ = create_account(accounts_dir, "Invalid Profile Target", "reader")
    status, response, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/profile-type",
        cookie=f"{COOKIE}={token}",
        body=body,
    )
    assert (status, json.loads(response)) == (400, {"error": "invalid account request"})
    db = store.open_db(accounts_dir)
    try:
        persisted = store.account_by_id(db, target.id)
        assert persisted is not None and persisted.profile_type == "reader"
    finally:
        db.close()


def test_summary_read_failure_after_update_returns_500_and_rolls_back(
    signed_app, monkeypatch: pytest.MonkeyPatch
) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Trigger Admin", "admin")
    target, _ = create_account(accounts_dir, "Trigger Target", "reader")

    def fail_summary(
        _db: sqlite3.Connection, _account_id: int, *, states_at: datetime | None = None
    ) -> None:
        assert states_at is not None
        raise sqlite3.OperationalError("injected summary read failure")

    monkeypatch.setattr(store, "account_summary", fail_summary)
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/profile-type",
        cookie=f"{COOKIE}={token}",
        body=b'{"profile_type":"analyst"}',
    )
    assert (status, json.loads(body)) == (
        500,
        {"error": "the service failed; see its log"},
    )
    db = store.open_db(accounts_dir)
    try:
        persisted = store.account_by_id(db, target.id)
        assert persisted is not None and persisted.profile_type == "reader"
    finally:
        db.close()


def test_account_routes_are_absent_when_sign_in_is_off(tmp_path: Path) -> None:
    root = Path(tempfile.mkdtemp(prefix="s5off-", dir="/tmp"))
    web = tmp_path / "off-web"
    web.mkdir()
    (web / "index.html").write_text(
        "<!doctype html><html><head><meta content=\"connect-src 'none'\"></head>"
        "<body>offline</body></html>",
        encoding="utf-8",
    )
    try:
        with make_server(root, web=web, synthetic=True, launcher=("accounts-test",)) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            browser = Browser(server.server_address[1])
            try:
                assert server.accounts is None
                assert browser.request("GET", "/auth/accounts")[0] == 404
                assert browser.request("POST", "/auth/accounts/1/disable", body=b"")[0] == 404
            finally:
                server.shutdown()
                thread.join()
    finally:
        shutil.rmtree(root)


def test_real_sign_in_admin_mutations_and_log_secrecy(
    signed_app, caplog: pytest.LogCaptureFixture
) -> None:
    browser, accounts_dir = signed_app
    caplog.set_level(logging.DEBUG)
    actor, session = create_account(accounts_dir, "Signing Admin", "admin")
    rotated = sign_in(browser, actor.email, f"{COOKIE}={session}")
    assert rotated != session
    assert browser.request("GET", "/auth/accounts", cookie=f"{COOKIE}={session}")[0] == 401
    target, _ = create_account(accounts_dir, "Mutation Target", "reader", mint=False)
    status, identity_body, _ = browser.request("GET", "/auth/me", cookie=f"{COOKIE}={rotated}")
    assert status == 200
    actor_id = json.loads(identity_body)["account"]["id"]
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/profile-type",
        cookie=f"{COOKIE}={rotated}",
        body=b'{"profile_type":"analyst"}',
    )
    assert status == 200
    assert json.loads(body) == {
        "account": {
            "id": target.id,
            "display_name": "Mutation Target",
            "profile_type": "analyst",
            "disabled": False,
            "signed_in_at": None,
            "email": target.email,
            "state": "active",
            "invite_expires_at": None,
        }
    }
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{actor_id}/profile-type",
        cookie=f"{COOKIE}={rotated}",
        body=b'{"profile_type":"reader"}',
    )
    assert status == 409
    assert json.loads(body) == {"error": "keep at least one enabled Admin"}
    assert_no_auth_material(caplog, accounts_dir, session, rotated)


@pytest.mark.parametrize("role", ["reader", "analyst"])
@pytest.mark.parametrize("action", ["disable", "enable", "profile-type"])
def test_non_admin_cannot_mutate_accounts(signed_app, role: str, action: str) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, f"Test {role.title()}", role)
    target, _ = create_account(accounts_dir, "Target Account", "reader")
    payload = b"" if action != "profile-type" else b'{"profile_type":"analyst"}'
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/{action}",
        cookie=f"{COOKIE}={token}",
        body=payload,
    )
    assert (status, json.loads(body)) == (403, {"error": "only an Admin can do this"})
    db = store.open_db(accounts_dir)
    try:
        unchanged = store.account_by_id(db, target.id)
        assert unchanged is not None
        assert unchanged.profile_type == "reader" and not unchanged.disabled
    finally:
        db.close()


@pytest.mark.parametrize("role", ["reader", "analyst"])
def test_non_admin_refusal_precedes_malformed_mutation_body(signed_app, role: str) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, f"Malformed {role.title()}", role)
    target, _ = create_account(accounts_dir, "Malformed Target", "reader")
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{target.id}/profile-type",
        cookie=f"{COOKIE}={token}",
        body=b"{",
    )
    assert (status, json.loads(body)) == (403, {"error": "only an Admin can do this"})


def test_disable_rejects_duplicate_content_length(signed_app) -> None:
    browser, accounts_dir = signed_app
    _, token = create_account(accounts_dir, "Framing Admin", "admin")
    target, _ = create_account(accounts_dir, "Framing Target", "reader")
    connection = HTTPConnection("127.0.0.1", browser.port, timeout=10)
    try:
        connection.putrequest("POST", f"/auth/accounts/{target.id}/disable", skip_host=True)
        connection.putheader("Host", f"localhost:{browser.port}")
        connection.putheader("Origin", f"http://localhost:{browser.port}")
        connection.putheader("Cookie", f"{COOKIE}={token}")
        connection.putheader("Content-Length", "0")
        connection.putheader("Content-Length", "1")
        connection.endheaders()
        response = connection.getresponse()
        body = response.read()
        assert (response.status, json.loads(body)) == (
            400,
            {"error": "invalid account request"},
        )
    finally:
        connection.close()
    db = store.open_db(accounts_dir)
    try:
        unchanged = store.account_by_id(db, target.id)
        assert unchanged is not None and not unchanged.disabled
    finally:
        db.close()


@pytest.mark.parametrize(
    ("action", "payload"),
    [
        ("disable", b""),
        ("profile-type", b'{"profile_type":"analyst"}'),
        ("profile-type", b'{"profile_type":"reader"}'),
    ],
)
def test_sole_admin_cannot_disable_or_demote_self(signed_app, action: str, payload: bytes) -> None:
    browser, accounts_dir = signed_app
    admin, token = create_account(accounts_dir, "Only Admin", "admin")
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{admin.id}/{action}",
        cookie=f"{COOKIE}={token}",
        body=payload,
    )
    assert (status, json.loads(body)) == (409, {"error": "keep at least one enabled Admin"})
    db = store.open_db(accounts_dir)
    try:
        unchanged = store.account_by_id(db, admin.id)
        assert unchanged is not None
        assert unchanged.profile_type == "admin" and not unchanged.disabled
    finally:
        db.close()


@pytest.mark.parametrize(
    ("action", "payload"),
    [("disable", b""), ("profile-type", b'{"profile_type":"reader"}')],
)
def test_local_admin_does_not_count_toward_sign_in_admin_guard(
    signed_app, action: str, payload: bytes
) -> None:
    browser, accounts_dir = signed_app
    admin, token = create_account(accounts_dir, "Only Sign-In Admin", "admin")
    db = store.open_db(accounts_dir)
    try:
        local = store.ensure_local_admin(db, "Local Admin", now=FIRST)
    finally:
        db.close()

    cookie = f"{COOKIE}={token}"
    status, body, _ = browser.request(
        "POST", f"/auth/accounts/{admin.id}/{action}", cookie=cookie, body=payload
    )
    assert (status, json.loads(body)) == (409, {"error": "keep at least one enabled Admin"})
    db = store.open_db(accounts_dir)
    try:
        unchanged = store.account_by_id(db, admin.id)
        assert unchanged is not None
        assert unchanged.profile_type == "admin" and not unchanged.disabled
    finally:
        db.close()

    status, body, _ = browser.request("POST", f"/auth/accounts/{local.id}/disable", cookie=cookie)
    assert status == 200
    assert json.loads(body)["account"]["disabled"] is True


@pytest.mark.parametrize(
    ("action", "payload"),
    [("disable", b""), ("profile-type", b'{"profile_type":"analyst"}')],
)
def test_self_mutation_allowed_when_another_enabled_admin_remains(
    signed_app, action: str, payload: bytes
) -> None:
    browser, accounts_dir = signed_app
    admin, token = create_account(accounts_dir, "Self Mutating Admin", "admin")
    other, _ = create_account(accounts_dir, "Remaining Admin", "admin")
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{admin.id}/{action}",
        cookie=f"{COOKIE}={token}",
        body=payload,
    )
    assert status == 200
    summary = json.loads(body)["account"]
    assert summary["id"] == admin.id
    assert summary["disabled"] is (action == "disable")
    assert summary["profile_type"] == ("analyst" if action == "profile-type" else "admin")
    db = store.open_db(accounts_dir)
    try:
        remaining = store.account_by_id(db, other.id)
        assert (
            remaining is not None and remaining.profile_type == "admin" and not remaining.disabled
        )
    finally:
        db.close()


def test_previously_disabled_admin_does_not_satisfy_last_admin_guard(signed_app) -> None:
    browser, accounts_dir = signed_app
    remaining, token = create_account(accounts_dir, "Guarded Admin", "admin")
    disabled_admin, _ = create_account(accounts_dir, "Disabled Admin", "admin")
    db = store.open_db(accounts_dir)
    try:
        store.disable_account(db, disabled_admin.id)
    finally:
        db.close()
    status, body, _ = browser.request(
        "POST",
        f"/auth/accounts/{remaining.id}/profile-type",
        cookie=f"{COOKIE}={token}",
        body=b'{"profile_type":"reader"}',
    )
    assert (status, json.loads(body)) == (409, {"error": "keep at least one enabled Admin"})


@pytest.mark.parametrize(
    ("action", "expected_refusal"),
    [("disable", (401, "sign in first")), ("profile-type", (403, "only an Admin can do this"))],
)
def test_cross_admin_mutation_race_rechecks_actor_under_write_lock(
    signed_app,
    monkeypatch: pytest.MonkeyPatch,
    action: str,
    expected_refusal: tuple[int, str],
) -> None:
    browser, accounts_dir = signed_app
    first, first_token = create_account(accounts_dir, "First Admin", "admin")
    second, second_token = create_account(accounts_dir, "Second Admin", "admin")
    router = AuthRoutes
    original_post = router.post
    both_gated = threading.Barrier(2)

    def synchronized_post(self, handler, url, account):
        if url.path.endswith(f"/{action}"):
            both_gated.wait(timeout=5)
        return original_post(self, handler, url, account)

    monkeypatch.setattr(router, "post", synchronized_post)

    def request(token: str, target_id: int) -> tuple[int, bytes, dict[str, str]]:
        payload = b"" if action == "disable" else b'{"profile_type":"analyst"}'
        return browser.request(
            "POST",
            f"/auth/accounts/{target_id}/{action}",
            cookie=f"{COOKIE}={token}",
            body=payload,
        )

    with ThreadPoolExecutor(max_workers=1) as worker:
        second_call = worker.submit(request, second_token, first.id)
        first_response = request(first_token, second.id)
        second_response = second_call.result(timeout=10)
    assert sorted([first_response[0], second_response[0]]) == sorted([200, expected_refusal[0]])
    refused = first_response if first_response[0] != 200 else second_response
    assert json.loads(refused[1]) == {"error": expected_refusal[1]}
    db = store.open_db(accounts_dir)
    try:
        enabled_admins = db.execute(
            "SELECT COUNT(*) FROM accounts WHERE profile_type='admin' AND disabled=0"
        ).fetchone()[0]
        assert enabled_admins == 1
    finally:
        db.close()
