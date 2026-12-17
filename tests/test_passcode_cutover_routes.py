"""B4 answer key for the HTTP cutover and the four carried rulings."""

from __future__ import annotations

import os
import re
import secrets
import select
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import test_passcode_cutover
from account_fixtures import make_account
from test_passcode_cutover import (
    ACCOUNTS,
    ENTRA_KEYS,
    ENTRA_REMOVED,
    HTTPS,
    OFFICE,
    SESSION,
    Client,
    Paths,
    Reply,
    _Secret,
    cli_environment,
    forbid_start,
    running,
    schema_version,
    session_header,
    session_key,
    start_cli,
    version_three,
    write_front,
)

import react_frontend
from deploy_workflow.accounts import attempts, invites, sessions, store
from react_frontend import make_server, serve
from react_frontend import __main__ as launcher

paths = test_passcode_cutover.paths

LOCAL_NAME = "Fixture Operator"
KEEP_ADMIN = "keep at least one enabled Admin"


@pytest.fixture
def site(paths: Paths) -> Iterator[Client]:
    write_front(paths.web)
    with (
        make_server(paths.root, web=paths.web, accounts_dir=paths.accounts, environ={}) as server,
        running(server) as client,
    ):
        yield client


def admin_session(paths: Paths) -> tuple[store.Account, _Secret[str]]:
    with closing(store.open_db(paths.accounts)) as db:
        now = datetime.now(UTC)
        admin = make_account(db, "Fixture Admin", "admin@example.org", "admin", now=now)
        return admin, _Secret(sessions.mint_session(db, admin.id, now=now))


def admin_change(client: Client, action: str, target: int, token: _Secret[str]) -> Reply:
    body = _Secret({"profile_type": "reader"}) if action == "profile-type" else None
    return client.request("POST", f"/auth/accounts/{target}/{action}", body, session_header(token))


def assert_persisted_change(
    db: sqlite3.Connection,
    account_id: int,
    response: Reply,
    *,
    disabled: bool,
    profile_type: str,
) -> None:
    assert response.status == 200
    assert response.json_field("account", "disabled") is disabled
    assert response.json_field("account", "profile_type") == profile_type
    saved = store.account_by_id(db, account_id)
    assert saved is not None
    assert saved.disabled is disabled
    assert saved.profile_type == profile_type


def assert_admin_headers(response: Reply) -> None:
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def session_times(db: sqlite3.Connection, token: _Secret[str]) -> tuple[str, str, str]:
    row = db.execute(
        "SELECT created_at, last_used_at, expires_at FROM sessions WHERE token_hash=?",
        (session_key(token),),
    ).fetchone()
    assert row is not None
    return str(row[0]), str(row[1]), str(row[2])


@contextmanager
def refuse_writes(db: sqlite3.Connection) -> Iterator[None]:
    """Witness a write attempted before refusal, even if it would have been rolled back."""
    db.executescript(
        "CREATE TRIGGER profile_write BEFORE UPDATE OF profile_type, disabled ON accounts "
        "BEGIN SELECT RAISE(ABORT, 'account write before refusal'); END;"
        "CREATE TRIGGER session_write BEFORE UPDATE ON sessions "
        "BEGIN SELECT RAISE(ABORT, 'session write before refusal'); END;"
        "CREATE TRIGGER device_write BEFORE DELETE ON devices "
        "BEGIN SELECT RAISE(ABORT, 'device write before refusal'); END;"
    )
    try:
        yield
    finally:
        db.executescript(
            "DROP TRIGGER profile_write; DROP TRIGGER session_write; DROP TRIGGER device_write;"
        )


@pytest.mark.parametrize("action", ["disable", "profile-type"])
def test_k46_last_admin_refusal_keeps_the_store(site: Client, paths: Paths, action: str) -> None:
    """B2 pre-merge Info: refusal before write preserves the profile, session and device."""
    admin, token = admin_session(paths)
    now = datetime.now(UTC)
    with closing(store.open_db(paths.accounts)) as db:
        invited = make_account(
            db, "Pending Admin", "pending@example.org", "admin", now=now, invited=True
        )
        with store.write_transaction(db):
            device = _Secret(attempts.mint_device_in(db, admin.id, now=now))
        before = session_times(db, token)

        with refuse_writes(db):
            refusal = admin_change(site, action, admin.id, token)
        assert refusal.status == 409
        assert refusal.has_error(KEEP_ADMIN)
        assert store.account_by_id(db, admin.id) == admin
        assert session_times(db, token) == before
        current = sessions.session_account(db, token.value, now=now)
        assert current == admin
        retained = attempts.known_device(db, admin.id, device.value)
        assert retained

        disabled = action == "disable"
        profile = "reader" if action == "profile-type" else "admin"
        changed = admin_change(site, action, invited.id, token)
        assert_persisted_change(db, invited.id, changed, disabled=disabled, profile_type=profile)
        make_account(db, "Backup Admin", "backup@example.org", "admin", now=now)
        changed = admin_change(site, action, admin.id, token)
        assert_persisted_change(db, admin.id, changed, disabled=disabled, profile_type=profile)


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/auth/start"), ("GET", "/auth/callback"), ("POST", "/auth/passcode")],
)
def test_k47_removed_routes_are_unknown(site: Client, paths: Paths, method: str, path: str) -> None:
    assert site.request(method, path).status == 401
    _, token = admin_session(paths)
    assert site.request(method, path, headers=session_header(token)).status == 404


def host_invite(folder: Path, email: str) -> _Secret[str]:
    argv = [sys.executable, "-m", "deploy_workflow.accounts", "--accounts-dir", str(folder)]
    argv.extend(["accounts", "invite-admin", "--name", "Fixture Admin", "--email", email])
    master, slave = os.openpty()
    try:
        child = _Secret(
            subprocess.run(
                argv, stdin=slave, stdout=slave, stderr=subprocess.PIPE, check=False, timeout=30
            )
        )
        if child.value.returncode or child.value.stderr:
            pytest.fail("the terminal command failed or wrote to stderr", pytrace=False)
        output = _Secret(bytearray())
        for _ in range(16):
            ready, _, _ = select.select([master], [], [], 0)
            if not ready:
                break
            output.value.extend(os.read(master, 4096))
    except subprocess.TimeoutExpired:
        pytest.fail("the terminal command timed out", pytrace=False)
    finally:
        os.close(slave)
        os.close(master)
    match = _Secret(re.search(rb"(?m)^Code: ([0-9A-Z]{4}(?:-[0-9A-Z]{4}){2})\r?$", output.value))
    if match.value is None:
        pytest.fail("the terminal command did not show an invite code", pytrace=False)
    return _Secret(match.value[1].decode("ascii"))


def redeem(client: Client, email: str, code: _Secret[str], passcode: _Secret[str]) -> Reply:
    payload = _Secret({"email": email, "code": code.value, "passcode": passcode.value})
    reply = client.request("POST", "/auth/invite", payload)
    assert reply.status == 200
    return reply


@pytest.mark.skipif(sys.platform == "win32", reason="the host command needs a POSIX terminal")
def test_k48_invite_sign_in_and_reset_over_http(site: Client, paths: Paths) -> None:
    admin_email = "journey-admin@example.org"
    admin_code = host_invite(paths.accounts, admin_email)
    admin_passcode = _Secret(secrets.token_urlsafe(18))
    admin = redeem(site, admin_email, admin_code, admin_passcode)
    assert admin.json_field("account", "profile_type") == "admin"
    original = session_header(admin.session_token())
    assert site.request("POST", "/auth/sign-out", headers=original).status == 204
    assert site.request("GET", "/auth/accounts", headers=original).status == 401
    signed_in = site.request(
        "POST", "/auth/sign-in", _Secret({"email": admin_email, "passcode": admin_passcode.value})
    )
    assert signed_in.status == 200
    admin_headers = session_header(signed_in.session_token())
    assert signed_in.json_field("account", "id") == admin.json_field("account", "id")

    email = "journey-analyst@example.org"
    invitation = _Secret({"name": "Fixture Analyst", "email": email, "profile_type": "analyst"})
    invited = site.request("POST", "/auth/accounts", invitation, admin_headers)
    assert invited.status == 201
    passcode = _Secret(secrets.token_urlsafe(18))
    code = _Secret[str](invited.json_field("invite", "code"))
    analyst = redeem(site, email, code, passcode)
    analyst_id = int(invited.json_field("account", "id"))
    assert analyst.json_field("account", "id") == analyst_id
    assert analyst.json_field("account", "profile_type") == "analyst"
    analyst_headers = session_header(analyst.session_token())
    assert site.request("GET", "/auth/accounts", headers=analyst_headers).status == 200

    reset = site.request("POST", f"/auth/accounts/{analyst_id}/reset", headers=admin_headers)
    assert reset.status == 200
    assert reset.json_field("account", "state") == "invited"
    assert site.request("GET", "/auth/accounts", headers=analyst_headers).status == 401
    payload = _Secret({"email": email, "passcode": passcode.value})
    old = site.request("POST", "/auth/sign-in", payload)
    assert old.status == 401
    assert old.has_error("not recognised")


def test_k49_local_cli_serves_without_a_front_page(
    paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_environment(monkeypatch)

    def inspect(client: Client, _stderr: str) -> None:
        assert client.request("GET", "/sign-in").status == 404
        assert client.request("POST", "/auth/sign-in").status == 404
        assert client.request("POST", "/auth/invite").status == 404
        page = client.request("GET", "/workspace")
        assert page.status == 200
        assert b'<meta name="credit-os-sign-in" content="on">' in page.body
        me = client.request("GET", "/auth/me")
        assert me.status == 200
        assert me.json_field("account", "display_name") == LOCAL_NAME
        assert me.json_field("account", "profile_type") == "admin"
        assert me.json_field("account", "local") is True

    flags = ["--local-user", LOCAL_NAME, "--accounts-dir", str(paths.accounts)]
    start_cli(paths, monkeypatch, capsys, flags, inspect)


@pytest.mark.parametrize("setting", [*ENTRA_KEYS, HTTPS])
def test_k49_local_cli_rejects_old_settings(
    setting: str, paths: Paths, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli_environment(monkeypatch)
    monkeypatch.setenv(ACCOUNTS, str(paths.accounts))
    monkeypatch.setenv(setting, OFFICE if setting == HTTPS else "")
    argv = ["react_frontend", "--root", str(paths.root), "--local-user", LOCAL_NAME]
    argv.append("--copilot-preflight")
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(launcher, "_seat_models", forbid_start)
    with pytest.raises(SystemExit) as raised:
        launcher.main()
    local_https = "local-user mode cannot be combined with the HTTPS origin"
    expected = local_https if setting == HTTPS else ENTRA_REMOVED
    assert raised.value.code == 2
    assert capsys.readouterr().err == f"{expected}\n"
    assert not paths.accounts.exists()


def test_k49_local_user_refuses_explicit_sign_in(paths: Paths) -> None:
    with (
        pytest.raises(ValueError, match="local-user mode cannot be combined with sign-in mode"),
        make_server(
            paths.root,
            web=paths.web,
            accounts_dir=paths.accounts,
            local_user=LOCAL_NAME,
            sign_in=True,
            environ={},
        ),
    ):
        pytest.fail("the incompatible modes started")


@pytest.mark.parametrize("missing", ["front.html", "front-assets/entry.js"])
def test_k410_front_guard_runs_before_scheduler_and_migration(
    missing: str, paths: Paths, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_front(paths.web)
    (paths.web / missing).unlink()
    with closing(version_three(paths.accounts, monkeypatch)):
        pass
    with monkeypatch.context() as patch:
        patch.setattr(react_frontend, "_connected_scheduler", forbid_start)
        with pytest.raises(ValueError) as raised:
            serve(paths.root, web=paths.web, accounts_dir=paths.accounts, environ={})
    assert str(raised.value) == "the front page is not built: run npm --prefix web run build"
    file = paths.accounts / "accounts.db"
    with closing(sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)) as db:
        assert schema_version(db) == 3


def test_k410_make_server_allows_missing_front_page(paths: Paths) -> None:
    with (
        make_server(paths.root, web=paths.web, accounts_dir=paths.accounts, environ={}) as server,
        running(server) as client,
    ):
        assert client.request("GET", "/sign-in").status == 404
        page = client.request("GET", "/workspace")
        assert page.status == 303
        assert page.headers["Location"] == "/sign-in"


def test_k412_mutations_return_admin_fields(site: Client, paths: Paths) -> None:
    _, token = admin_session(paths)
    email = "profile@example.org"
    now = datetime.now(UTC)
    with closing(store.open_db(paths.accounts)) as db:
        target, invite = invites.create_account(
            db, name="Fixture Viewer", email=email, profile_type="analyst", now=now
        )
        for action, state, expires, disabled in (
            ("profile-type", "invited", invite.expires_at.isoformat(), False),
            ("disable", "disabled", None, True),
            ("enable", "needs_invite", None, False),
        ):
            reply = admin_change(site, action, target.id, token)
            assert_persisted_change(db, target.id, reply, disabled=disabled, profile_type="reader")
            assert_admin_headers(reply)
            assert reply.json_field("account", "email") == email
            assert reply.json_field("account", "state") == state
            assert reply.json_field("account", "invite_expires_at") == expires


def test_k412_self_disable_never_refreshes(site: Client, paths: Paths) -> None:
    admin, _ = admin_session(paths)
    now = datetime.now(UTC)
    with closing(store.open_db(paths.accounts)) as db:
        make_account(db, "Backup Admin", "backup@example.org", "admin", now=now)
        token = _Secret(sessions.mint_session(db, admin.id, now=now - timedelta(minutes=61)))
        created, last_used, _ = session_times(db, token)
        current = sessions.session_account(db, token.value, now=now)
        assert current == admin

        response = admin_change(site, "disable", admin.id, token)
        assert_persisted_change(db, admin.id, response, disabled=True, profile_type="admin")
        assert_admin_headers(response)
        names = {cookie.partition("=")[0] for cookie in response.headers.get_all("Set-Cookie", [])}
        sets_session = bool(names & {SESSION, f"__Host-{SESSION}"})
        assert not sets_session
        assert session_times(db, token) == (created, last_used, created)
        current = sessions.session_account(db, token.value, now=now)
        assert current is None
    assert site.request("GET", "/auth/accounts", headers=session_header(token)).status == 401


def test_carried_signed_in_accounts_rejects_query(site: Client, paths: Paths) -> None:
    """D1161: the signed-in account directory refuses an invalid query."""
    headers = session_header(admin_session(paths)[1])
    response = site.request("GET", "/auth/accounts?x=1", headers=headers)
    assert response.status == 400
    assert response.has_error("invalid accounts request")


def test_carried_signed_out_accounts_requires_sign_in_before_query_check(site: Client) -> None:
    response = site.request("GET", "/auth/accounts?x=1")
    assert response.status == 401
    assert response.has_error("sign in first")


def test_carried_reset_admin_has_no_authority(paths: Paths) -> None:
    """B2 mx-adversary L1 / mx-invariants L3: a reset Admin cannot finish an Admin write."""
    admin, _ = admin_session(paths)
    now = datetime.now(UTC)
    with closing(store.open_db(paths.accounts)) as db:
        local = store.ensure_local_admin(db, LOCAL_NAME, now=now)
        target = make_account(db, "Fixture Target", "target@example.org", now=now)
        invites.reset_as_admin(db, local.id, admin.id, now=now)
        assert store.account_by_id(db, admin.id) == replace(admin, passcode_set_at=None)
        with pytest.raises(store.NotAdmin):
            invites.create_account_as_admin(
                db,
                admin.id,
                name="Blocked Invite",
                email="blocked@example.org",
                profile_type="reader",
                now=now,
            )
        with pytest.raises(store.NotAdmin):
            invites.reset_as_admin(db, admin.id, target.id, now=now)
        with pytest.raises(store.NotAdmin):
            store.disable_account_as_admin(db, admin.id, target.id)
        with pytest.raises(store.NotAdmin):
            store.enable_account_as_admin(db, admin.id, target.id)
        with pytest.raises(store.NotAdmin):
            store.set_profile_type_as_admin(db, admin.id, target.id, "analyst")
        with pytest.raises(store.NotAdmin):
            store.set_analyst_name_override_as_admin(db, admin.id, target.id, "Blocked Name")
        assert store.account_by_id(db, target.id) == target
        result = store.set_profile_type_as_admin(db, local.id, target.id, "analyst")
        assert result["profile_type"] == "analyst"


@pytest.mark.parametrize("signed_in", [False, True])
def test_carried_auth_me_referrer_policy(paths: Paths, signed_in: bool) -> None:
    """B3a root-cause ruling: session status is served with no-referrer in both states."""
    with (
        make_server(
            paths.root, web=paths.web, accounts_dir=paths.accounts, environ={}, sign_in=True
        ) as server,
        running(server) as client,
    ):
        headers = session_header(admin_session(paths)[1]) if signed_in else None
        response = client.request("GET", "/auth/me", headers=headers)
    assert response.status == 200
    has_account = response.json_field("account") is not None
    assert has_account is signed_in
    assert response.headers["Referrer-Policy"] == "no-referrer"
