"""Signed-in run preparation is limited to Analyst and Admin accounts."""

from __future__ import annotations

import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path

import pytest
import test_auth_admin_accounts
from account_fixtures import get_or_make_account, make_account
from test_auth_admin_accounts import Browser, assert_no_auth_material, sign_in
from test_run_start_service import answers_for

from deploy_workflow.accounts import store
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler

from react_frontend.auth_gate import COOKIE

app = test_auth_admin_accounts.app


@pytest.fixture(autouse=True)
def _local_gpt_seat(monkeypatch):
    original_init = Scheduler.__init__

    def initialize(self, settings, **kwargs):
        catalog = {"gpt-6.1-sol": frozenset({"medium", "high"})}
        original_init(self, replace(settings, copilot_models=catalog), **kwargs)

    monkeypatch.setattr(Scheduler, "__init__", initialize)


def _tree_snapshot(root: Path) -> dict[str, tuple[int, int, int, bytes | None]]:
    entries = [root, *root.rglob("*")]
    snapshot = {}
    for path in entries:
        state = path.stat()
        content = path.read_bytes() if path.is_file() else None
        snapshot[str(path.relative_to(root)) if path != root else "."] = (
            state.st_mode,
            state.st_size,
            state.st_mtime_ns,
            content,
        )
    return snapshot


def _reader_session(
    browser: Browser,
    accounts_dir: Path,
    *,
    name_parts: tuple[str, str] | None = None,
) -> str:
    given, family = name_parts if name_parts is not None else (None, None)
    with closing(store.open_db(accounts_dir)) as db:
        reader = make_account(
            db,
            " ".join(name_parts) if name_parts else "Unnamed",
            "reader@example.org",
            now=datetime.now(UTC),
            given_name=given,
            family_name=family,
        )
    assert reader.id == 1 and reader.profile_type == "reader"
    return sign_in(browser, reader.email)


def _promote(browser: Browser, accounts_dir: Path, cookie: str, role: str) -> str:
    with closing(store.open_db(accounts_dir)) as db:
        admin = get_or_make_account(
            db, "Support Admin", "admin@example.org", "admin", now=datetime.now(UTC)
        )
    admin_token = sign_in(browser, admin.email)
    status, body, _ = browser.request(
        "POST",
        "/auth/accounts/1/profile-type",
        cookie=f"{COOKIE}={admin_token}",
        body=json.dumps({"profile_type": role}).encode(),
    )
    assert status == 200 and json.loads(body)["account"]["profile_type"] == role
    token = sign_in(browser, "reader@example.org", cookie)
    assert f"{COOKIE}={token}" != cookie
    assert json.loads(browser.request("GET", "/auth/me", cookie=cookie)[1]) == {"account": None}
    return token


def _signed_json_request(
    browser: Browser, cookie: str, path: str, value: object
) -> tuple[int, dict[str, object]]:
    body = json.dumps(value).encode()
    connection = HTTPConnection("127.0.0.1", browser.port, timeout=10)
    try:
        connection.request(
            "POST",
            path,
            body=body,
            headers={
                "Host": f"localhost:{browser.port}",
                "Origin": f"http://localhost:{browser.port}",
                "Content-Length": str(len(body)),
                "Content-Type": "application/json",
                "X-Shown-Cap": "30",
                "Cookie": cookie,
            },
        )
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def _authorized_submission(
    browser: Browser, accounts_dir: Path, root: Path, cookie: str
) -> tuple[str, str]:
    rotated_token = _promote(browser, accounts_dir, cookie, "analyst")
    cookie = f"{COOKIE}={rotated_token}"
    status, body, _ = browser.request("GET", "/connected/context", cookie=cookie)
    assert status == 200
    assert json.loads(body)["run_access"] == {"can_prepare": True, "analyst_name": "Eric G"}
    status, body, _ = browser.request("POST", "/api/submissions", cookie=cookie)
    assert status == 200
    sid = json.loads(body)["id"]
    status, _, _ = browser.request(
        "POST",
        f"/api/submissions/{sid}/files?name=source.txt",
        cookie=cookie,
        body=b"Revenue was 100.",
    )
    assert status == 200
    status, summary = _signed_json_request(
        browser,
        cookie,
        f"/api/submissions/{sid}/summary",
        answers_for(submitted_by="Forged X"),
    )
    assert status == 200 and summary["error"] == ""
    assert summary["submitted_by"] == "Eric G"
    assert summary["copilot_verified"] is True
    status, submitted = _signed_json_request(
        browser,
        cookie,
        f"/api/submissions/{sid}/submit",
        {"answers": answers_for(submitted_by="Forged X"), "digest": summary["digest"]},
    )
    assert status == 200 and submitted["status"] == "queued"
    records = runs.load_all(Layout(root))
    assert len(records) == 1
    assert records[0].account_id == 1 and records[0].submitted_by == "Eric G"
    return sid, rotated_token


def _reader_denials(browser: Browser, cookie: str, sid: str) -> None:
    pairs = (
        ("POST", "/api/submissions"),
        ("POST", f"/api/submissions/{sid}/files?name=source.txt"),
        ("DELETE", f"/api/submissions/{sid}/files?name=source.txt"),
        ("GET", f"/api/submissions/{sid}/reading"),
        ("POST", f"/api/submissions/{sid}/summary"),
        ("POST", f"/api/submissions/{sid}/submit"),
        ("POST", f"/api/submissions/{sid}/carry"),
        ("GET", f"/api/submissions/{sid}/reference-portfolio"),
        ("POST", f"/api/submissions/{sid}/reference-portfolio"),
        ("POST", f"/api/submissions/{sid}/reference-portfolio/files?name=one.csv"),
        ("DELETE", f"/api/submissions/{sid}/reference-portfolio"),
        ("DELETE", f"/api/submissions/{sid}/reference-portfolio/files?name=one.csv"),
    )
    for method, path in pairs:
        status, body, _ = browser.request(method, path, cookie=cookie, body=b"not JSON")
        assert (status, json.loads(body)) == (
            403,
            {"error": "only an Analyst or Admin can prepare or submit a run"},
        ), (method, path)


def test_reader_can_open_start_context_but_all_exact_preparation_pairs_are_denied(
    app, caplog
) -> None:
    browser, accounts_dir, root = app
    caplog.set_level("DEBUG")
    token = _reader_session(browser, accounts_dir, name_parts=("Eric", "Green"))
    cookie = f"{COOKIE}={token}"
    assert browser.request("GET", "/start", cookie=cookie)[0] == 200
    status, body, _ = browser.request("GET", "/connected/context", cookie=cookie)
    assert status == 200
    assert json.loads(body)["run_access"] == {"can_prepare": False, "analyst_name": None}

    _, rotated_token = _authorized_submission(browser, accounts_dir, root, cookie)
    cookie = f"{COOKIE}={rotated_token}"
    status, body, _ = browser.request("POST", "/api/submissions", cookie=cookie)
    assert status == 200
    sid = json.loads(body)["id"]
    assert (
        browser.request(
            "POST",
            f"/api/submissions/{sid}/files?name=source.txt",
            cookie=cookie,
            body=b"Current draft.",
        )[0]
        == 200
    )
    status, summary = _signed_json_request(
        browser, cookie, f"/api/submissions/{sid}/summary", answers_for(submitted_by="Forged X")
    )
    assert status == 200 and summary["submitted_by"] == "Eric G"
    db = store.open_db(accounts_dir)
    try:
        db.execute("UPDATE accounts SET profile_type='reader' WHERE id=1")
        db.commit()
    finally:
        db.close()
    status, body, _ = browser.request("GET", "/connected/context", cookie=cookie)
    assert status == 200
    assert json.loads(body)["run_access"] == {"can_prepare": False, "analyst_name": None}

    before = _tree_snapshot(root)
    _reader_denials(browser, cookie, sid)
    assert _tree_snapshot(root) == before
    assert (root / "_engine" / "uploads" / sid / "issued").is_file()
    assert browser.request("GET", f"/api/submissions/{sid}/reading/", cookie=cookie)[0] == 404
    assert browser.request("GET", "/api/reference-portfolios", cookie=cookie)[0] == 200
    assert_no_auth_material(caplog, accounts_dir, token, rotated_token)


def test_underivable_analyst_name_requires_admin_override(app, caplog) -> None:
    browser, accounts_dir, root = app
    caplog.set_level("DEBUG")
    token = _reader_session(browser, accounts_dir)
    cookie = f"{COOKIE}={token}"
    analyst_token = _promote(browser, accounts_dir, cookie, "analyst")
    cookie = f"{COOKIE}={analyst_token}"
    status, body, _ = browser.request("GET", "/connected/context", cookie=cookie)
    assert status == 200
    assert json.loads(body)["run_access"] == {"can_prepare": True, "analyst_name": None}
    status, body, _ = browser.request("POST", "/api/submissions", cookie=cookie)
    assert status == 200
    sid = json.loads(body)["id"]
    assert (
        browser.request(
            "POST",
            f"/api/submissions/{sid}/files?name=source.txt",
            cookie=cookie,
            body=b"Revenue 100.",
        )[0]
        == 200
    )
    answers = answers_for(submitted_by="Fake Z")
    status, result = _signed_json_request(
        browser, cookie, f"/api/submissions/{sid}/summary", answers
    )
    assert status == 400 and result == {"error": "an Admin must set your analyst name"}
    status, result = _signed_json_request(
        browser,
        cookie,
        f"/api/submissions/{sid}/submit",
        {"answers": answers, "digest": "a" * 64},
    )
    assert status == 400 and result == {"error": "an Admin must set your analyst name"}

    admin_token = _promote(browser, accounts_dir, cookie, "admin")
    cookie = f"{COOKIE}={admin_token}"
    status, body, _ = browser.request(
        "POST",
        "/auth/accounts/1/analyst-name",
        cookie=cookie,
        body=json.dumps({"analyst_name": "Eric MG"}).encode(),
    )
    assert status == 200
    status, body, _ = browser.request("GET", "/connected/context", cookie=cookie)
    assert status == 200
    assert json.loads(body)["run_access"] == {"can_prepare": True, "analyst_name": "Eric MG"}
    status, summary = _signed_json_request(
        browser, cookie, f"/api/submissions/{sid}/summary", answers
    )
    assert status == 200 and summary["submitted_by"] == "Eric MG"
    assert summary["copilot_verified"] is True
    status, submitted = _signed_json_request(
        browser,
        cookie,
        f"/api/submissions/{sid}/submit",
        {"answers": answers, "digest": summary["digest"]},
    )
    assert status == 200 and submitted["status"] == "queued"
    record = runs.load_all(Layout(root))[0]
    assert record.account_id == 1 and record.submitted_by == "Eric MG"
    assert_no_auth_material(caplog, accounts_dir, token, analyst_token, admin_token)


def test_signed_submit_with_no_summary_is_a_400_that_moves_nothing(app) -> None:
    browser, accounts_dir, root = app
    token = _reader_session(browser, accounts_dir, name_parts=("Eric", "Green"))
    cookie = f"{COOKIE}={token}"
    rotated = _promote(browser, accounts_dir, cookie, "analyst")
    cookie = f"{COOKIE}={rotated}"
    status, body, _ = browser.request("POST", "/api/submissions", cookie=cookie)
    sid = json.loads(body)["id"]
    status, _, _ = browser.request(
        "POST", f"/api/submissions/{sid}/files?name=source.txt", cookie=cookie, body=b"Revenue."
    )
    assert status == 200
    before = _tree_snapshot(root)

    status, refused = _signed_json_request(
        browser,
        cookie,
        f"/api/submissions/{sid}/submit",
        {"answers": answers_for(submitted_by="Forged X"), "digest": "none"},
    )
    assert (status, refused) == (
        400,
        {"error": "review the summary again; no summary was issued for this run"},
    )
    assert (root / "_engine" / "uploads" / sid / "files" / "source.txt").is_file()
    assert _tree_snapshot(root) == before
    assert runs.load_all(Layout(root)) == []


def test_a_refused_reader_post_that_declares_a_body_closes_the_connection(app) -> None:
    """Characterisation test, no code change: the server speaks HTTP/1.0 and closes after every
    reply, so a 403 sent before any declared body is read leaves nothing to desynchronise."""
    import socket

    browser, accounts_dir, root = app
    token = _reader_session(browser, accounts_dir)
    before = _tree_snapshot(root)
    request = (
        "POST /api/submissions HTTP/1.1\r\n"
        f"Host: localhost:{browser.port}\r\n"
        f"Origin: http://localhost:{browser.port}\r\n"
        f"Cookie: {COOKIE}={token}\r\n"
        "Content-Length: 1048576\r\n"
        "\r\n"
    )
    with socket.create_connection(("127.0.0.1", browser.port), timeout=10) as sock:
        sock.sendall(request.encode("ascii"))  # the declared body is never sent
        received = b""
        for _ in range(100):  # bounded; EOF ends it long before
            chunk = sock.recv(65536)
            if not chunk:
                break
            received += chunk
        else:
            pytest.fail("the server did not close the connection")
        assert sock.recv(1) == b""  # still EOF
    head, _, body = received.partition(b"\r\n\r\n")
    assert head.split(b"\r\n")[0].split()[1] == b"403"
    assert json.loads(body) == {"error": "only an Analyst or Admin can prepare or submit a run"}
    assert _tree_snapshot(root) == before
