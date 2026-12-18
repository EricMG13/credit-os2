"""The offline live-mode harness (``harness.py``), run for real over HTTP on loopback.

SYNTHETIC: every account, passcode, feed and key value here is written by this module. Expected
values are written by hand, never computed from the code under test.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from account_fixtures import PASSCODE
from harness import Harness, live_harness

from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.signal import service as signal_service
from deploy_workflow.signal import store, topics

NOW = datetime(2026, 11, 13, 10, 0, tzinfo=UTC)
FEED_URL = "https://authority.example.org/feed"
FEED = (
    b'<?xml version="1.0"?><rss version="2.0"><channel><title>Authority</title><item>'
    b"<title>Remedy accepted by the regulator</title><link>https://authority.example.org/1</link>"
    b"<pubDate>Fri, 13 Nov 2026 09:00:00 GMT</pubDate></item></channel></rss>"
)
# What ``/connected/context`` sends beside the context an analyst's answers carry.
NOT_CONTEXT = (
    "copilot_models",
    "submission_caps_usd",
    "run_access",
    "bics",
    "pathway_profiles",
    "iq_inputs",
)
PARENT_KEYS = (
    "OPENAI_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "COPILOT_GITHUB_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "COPILOT_USE_GH_LOGIN",
    "COPILOT_CLI_PATH",
    "OPENFIGI_API_KEY",
    "CREDIT_OS_SIGNAL_AI",
    "CREDIT_OS_ACCOUNTS_DIR",
    "SECTOR_RV_REFRESH_CMD",
)


def me(app: Harness, cookie: str) -> object:
    status, _, body = app.call("GET", "/auth/me", cookie=cookie)
    assert status == 200
    return json.loads(body)["account"]


def seed_feed(root: Path) -> None:
    db = store.open_db(root)
    try:
        source = store.propose_source(db, "Authority", "regulator", FEED_URL, "owner")
        store.set_source_state(db, source, "approved")
        assert topics.add_topic(db, "Remedy", ["remedy"], [], "owner") == 1
    finally:
        db.close()


def test_it_is_the_live_application_on_loopback_over_temporary_folders(web: Path) -> None:
    with live_harness(web=web) as app:
        assert app.server.server_address[0] == "127.0.0.1"
        assert app.server.signal is not None  # live mode hosts Signal
        assert app.accounts_dir.is_dir() and not app.accounts_dir.is_relative_to(app.root)
        status, _, page = app.call("GET", "/connected/context")
        assert status == 401, page  # sign-in is on: no session, no answer
        cookie = app.sign_in(app.account("Rea", "Der", "reader"))
        status, _, page = app.call("GET", "/", cookie=cookie)
        assert status == 200 and b'<meta name="credit-os-mode" content="live">' in page
        assert b'<meta name="credit-os-sign-in" content="on">' in page
        folders = (app.root, app.accounts_dir)
    assert not [folder for folder in folders if folder.exists()]


def on_localhost(app: Harness) -> dict[str, str]:
    """The sign-in page's own host: the sign-in routes keep their cookies on ``localhost``."""
    return {"Host": f"localhost:{app.port}"}


def test_an_account_accepts_an_invite_signs_out_and_signs_back_in(web: Path) -> None:
    with live_harness(web=web) as app:
        assert app.label == "live-harness"
        status, _, page = app.call("GET", "/sign-in", headers=on_localhost(app))
        assert status == 200 and b"Sign in" in page
        admin = app.sign_in(app.account("Ada", "Admin", "admin"))
        email = "reader@example.org"
        status, _, body = app.call(
            "POST",
            "/auth/accounts",
            cookie=admin,
            body={"name": "A. Kovac", "email": email, "profile_type": "reader"},
        )
        assert status == 201
        code = json.loads(body)["invite"]["code"]
        status, headers, _ = app.call(
            "POST", "/auth/invite", body={"email": email, "code": code, "passcode": PASSCODE}
        )
        cookie = app.session_cookie(status, headers)
        reader = {"id": 2, "display_name": "A. Kovac", "profile_type": "reader"}
        assert me(app, cookie) == reader
        status, _, body = app.call(
            "POST", "/auth/sign-in", body={"email": email, "passcode": "not-the-passcode"}
        )
        assert (status, body) == (401, b'{"error": "not recognised"}')
        status, _, _ = app.call("POST", "/auth/sign-out", cookie=cookie)
        assert status == 204
        assert me(app, cookie) is None
        status, headers, _ = app.call("GET", "/", cookie=cookie)
        assert (status, headers["Location"]) == (303, "/sign-in")
        status, headers, _ = app.call(
            "POST", "/auth/sign-in", body={"email": email, "passcode": PASSCODE}
        )
        assert me(app, app.session_cookie(status, headers)) == reader


def listed(app: Harness, cookie: str) -> list[tuple[object, ...]]:
    status, _, body = app.call("GET", "/auth/accounts", cookie=cookie)
    assert status == 200, body
    return [
        (row["id"], row["display_name"], row["profile_type"], row["disabled"])
        for row in json.loads(body)["accounts"]
    ]


def changed(app: Harness, cookie: str, action: str, body: object = None) -> dict[str, object]:
    """Account 2 as an Admin's ``action`` on it answers."""
    status, _, raw = app.call("POST", f"/auth/accounts/2/{action}", cookie=cookie, body=body)
    assert status == 200, raw
    account: dict[str, object] = json.loads(raw)["account"]
    return account


def test_an_admin_lists_disables_enables_and_changes_accounts_through_the_servers_routes(
    web: Path,
) -> None:
    with live_harness(web=web) as app:
        admin = app.sign_in(app.account("Ada", "Admin", "admin"))
        target = app.account("Tess", "Target", "reader")
        theirs = app.sign_in(target)
        assert listed(app, admin) == [
            (1, "Ada Admin", "admin", False),
            (2, "Tess Target", "reader", False),
        ]
        status, _, body = app.call("POST", "/auth/accounts/1/disable", cookie=theirs)
        assert (status, body) == (403, b'{"error": "only an Admin can do this"}')
        promoted = changed(app, admin, "profile-type", {"profile_type": "analyst"})
        assert promoted["profile_type"] == "analyst"
        renamed = changed(app, admin, "analyst-name", {"analyst_name": "Tess T"})
        assert (renamed["id"], renamed["analyst_name_override"]) == (2, "Tess T")
        assert (renamed["email"], renamed["state"], renamed["invite_expires_at"]) == (
            target.email,
            "active",
            None,
        )
        theirs = app.sign_in(target)
        status, _, body = app.call("GET", "/connected/context", cookie=theirs)
        assert status == 200
        assert json.loads(body)["run_access"] == {"can_prepare": True, "analyst_name": "Tess T"}
        assert changed(app, admin, "disable")["disabled"] is True
        assert me(app, theirs) is None
        assert listed(app, admin)[1] == (2, "Tess Target", "analyst", True)
        assert changed(app, admin, "enable")["disabled"] is False
        assert listed(app, admin)[1] == (2, "Tess Target", "analyst", False)
        assert me(app, app.sign_in(target)) == {
            "id": 2,
            "display_name": "Tess Target",
            "profile_type": "analyst",
        }


def test_a_signal_api_request_is_served_and_its_fetch_is_the_fake(web: Path) -> None:
    with live_harness(web=web, seed=seed_feed, feeds={FEED_URL: FEED}) as app:
        cookie = app.sign_in(app.account("Dana", "Reyes", "reader"))
        status, _, body = app.call("GET", "/signal/api/topics", cookie=cookie)
        assert status == 200
        assert json.loads(body) == [{"id": 1, "name": "Remedy", "following": False, "stories": 0}]
        app.signal_pass(NOW)
        assert app.fetched == [FEED_URL]
        status, _, body = app.call("GET", "/signal/api/topics", cookie=cookie)
        assert json.loads(body) == [{"id": 1, "name": "Remedy", "following": False, "stories": 1}]
        status, _, body = app.call("GET", "/signal/api/snapshot?format=2", cookie=cookie)
        assert status == 200 and b"Remedy accepted by the regulator" in body


def test_an_address_the_fake_holds_no_document_for_is_a_recorded_refusal(web: Path) -> None:
    with live_harness(web=web, seed=seed_feed) as app:
        app.signal_pass(NOW)
        assert app.fetched == [FEED_URL]
        cookie = app.sign_in(app.account("Dana", "Reyes", "reader"))
        status, _, body = app.call("GET", "/signal/api/status", cookie=cookie)
        assert status == 200
        assert json.loads(body)["sources"] == {"approved": 1, "failing": 1}


def test_it_cannot_submit_a_run(web: Path) -> None:
    with live_harness(web=web) as app:
        assert app.server.scheduler.model_choices == {}
        cookie = app.sign_in(app.account("Ana", "Lyst", "analyst"))
        status, _, body = app.call("GET", "/connected/context", cookie=cookie)
        template = json.loads(body)
        assert status == 200 and template["copilot_models"] == {}
        context = {key: value for key, value in template.items() if key not in NOT_CONTEXT}
        context["identity"].update(issuer_name="Acme Synthetic", issuer_id="acme-synthetic")
        context["run"].update(pathway="credit_snapshot", as_of="2026-11-09", case_kind="synthetic")
        answers = {
            "context": context,
            "modules": [],
            "max_turns": 32,
            "level": "basic",
            "model": "gpt",
            "effort": "balanced",
            "submitted_by": "Ana L",
        }
        status, _, body = app.call("POST", "/api/submissions", cookie=cookie)
        assert status == 200
        sid = json.loads(body)["id"]
        status, _, body = app.call(
            "POST",
            f"/api/submissions/{sid}/files?name=source.txt",
            cookie=cookie,
            body=b"Revenue was 100.",
        )
        assert status == 200, body
        shown = {"X-Shown-Cap": "30"}  # the Full pathway's cap, ruled 2026-11-15
        status, _, body = app.call(
            "POST", f"/api/submissions/{sid}/summary", cookie=cookie, body=answers, headers=shown
        )
        summary = json.loads(body)
        assert (status, summary.get("error")) == (200, ""), summary
        assert summary["copilot_verified"] is False
        status, _, body = app.call(
            "POST",
            f"/api/submissions/{sid}/submit",
            cookie=cookie,
            body={"answers": answers, "digest": summary["digest"]},
            headers=shown,
        )
        assert (status, json.loads(body)) == (
            400,
            {"error": "This model and effort are unavailable on the Copilot seat."},
        )
        assert runs.load_all(Layout(app.root)) == []


def test_the_parents_keys_are_not_visible_to_the_server(
    web: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in PARENT_KEYS:
        monkeypatch.setenv(name, "synthetic-parent-value")
    seen: list[tuple[str, str]] = []
    real = signal_service.answer

    def recording(root: Path, loop: signal_service.Loop, request: object) -> object:
        process = [name for name in PARENT_KEYS if name in os.environ]
        loop_own = [name for name in PARENT_KEYS if name in loop.ai.environ]
        seen.extend(("process", name) for name in process)
        seen.extend(("loop", name) for name in loop_own)
        seen.append(("asked", "yes"))
        return real(root, loop, request)  # type: ignore[arg-type]

    monkeypatch.setattr(signal_service, "answer", recording)
    with live_harness(web=web) as app:
        cookie = app.sign_in(app.account("Ana", "Lyst", "analyst"))
        assert app.call("GET", "/signal/api/status", cookie=cookie)[0] == 200
        status, _, body = app.call("GET", "/connected/sector-rv/status", cookie=cookie)
        assert (status, json.loads(body)) == (200, {"configured": False})
    assert seen == [("asked", "yes")]  # on the server's own thread, none of them
    assert {os.environ[name] for name in PARENT_KEYS} == {"synthetic-parent-value"}  # put back


def test_the_parents_keys_come_back_when_the_block_fails(
    web: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-parent-value")
    with pytest.raises(RuntimeError, match="the test's own"), live_harness(web=web):
        assert "OPENAI_API_KEY" not in os.environ
        raise RuntimeError("the test's own")
    assert os.environ["OPENAI_API_KEY"] == "synthetic-parent-value"


def test_the_environment_is_put_back_exactly_as_it_was(
    web: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANG", "before")
    monkeypatch.delenv("ADDED_INSIDE", raising=False)
    before = dict(os.environ)
    with live_harness(web=web):
        os.environ["ADDED_INSIDE"] = "added"
        os.environ["LANG"] = "changed inside"
    assert dict(os.environ) == before
