"""The offline live-mode harness (``harness.py``), run for real over HTTP on loopback.

SYNTHETIC: every account, passcode, feed and key value here is written by this module. Expected
values are written by hand, never computed from the code under test.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from harness import Harness, live_harness

from deploy_workflow.accounts import passcodes
from deploy_workflow.accounts import store as account_store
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
    """The sign-in page's own host: the identity routes keep their cookies on ``localhost``."""
    return {"Host": f"localhost:{app.port}"}


def set_passcode(app: Harness, profile_type: str, passcode: str) -> None:
    """As the owner does from the accounts command line: no route sets a passcode."""
    db = account_store.open_db(app.accounts_dir)
    try:
        passcodes.set_passcode(db, profile_type, passcode=passcode, now=NOW)
    finally:
        db.close()


def redeem(app: Harness, cookie: str, passcode: str) -> str:
    """The new session cookie ``POST /auth/passcode`` answers a right passcode with."""
    status, headers, body = app.call(
        "POST", "/auth/passcode", cookie=cookie, body={"passcode": passcode}
    )
    assert status == 200, body
    return headers["Set-Cookie"].partition(";")[0]


def test_an_account_registers_is_promoted_and_signs_out_through_the_servers_routes(
    web: Path,
) -> None:
    """TEST-ONLY identity (owner ruling D132): Microsoft is replaced by the loopback provider of
    ``tests/auth_provider.py``; every route and store is the application's own."""
    with live_harness(web=web, test_only_identity=True) as app:
        assert app.label == "live-harness, TEST-ONLY loopback identity provider"
        set_passcode(app, "analyst", "analyst-passcode-1")
        status, _, page = app.call("GET", "/sign-in", headers=on_localhost(app))
        assert status == 200 and b"Sign in with your work account" in page
        cookie = app.register_by_identity()
        reader = {"id": 1, "display_name": "A. Kovac", "profile_type": "reader"}
        assert me(app, cookie) == reader  # the provider's one identity, registered as a Reader
        status, _, body = app.call(
            "POST", "/auth/passcode", cookie=cookie, body={"passcode": "not-the-passcode"}
        )
        assert (status, body) == (403, b'{"error": "wrong passcode"}')
        promoted = redeem(app, cookie, "analyst-passcode-1")
        assert me(app, cookie) is None  # the old session ended with the promotion
        assert me(app, promoted) == {**reader, "profile_type": "analyst"}
        status, _, _ = app.call("POST", "/auth/sign-out", cookie=promoted)
        assert status == 204
        assert me(app, promoted) is None
        status, headers, _ = app.call("GET", "/", cookie=promoted)
        assert (status, headers["Location"]) == (303, "/sign-in")
        again = app.register_by_identity()
        assert me(app, again) == {**reader, "profile_type": "analyst"}  # the same account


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
    """TEST-ONLY identity (owner ruling D132): the routes J-09 drives."""
    with live_harness(web=web, test_only_identity=True) as app:
        set_passcode(app, "admin", "admin-passcode-12")
        admin = redeem(app, app.register_by_identity(), "admin-passcode-12")
        target = app.account("Tess", "Target", "reader")
        theirs = app.sign_in(target)
        assert listed(app, admin) == [
            (1, "A. Kovac", "admin", False),
            (2, "Tess Target", "reader", False),
        ]
        status, _, body = app.call("POST", "/auth/accounts/1/disable", cookie=theirs)
        assert (status, body) == (403, b'{"error": "only an Admin can do this"}')
        promoted = changed(app, admin, "profile-type", {"profile_type": "analyst"})
        assert promoted["profile_type"] == "analyst"
        assert changed(app, admin, "analyst-name", {"analyst_name": "Tess T"}) == {
            "id": 2,
            "analyst_name_override": "Tess T",
        }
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


def test_the_identity_provider_is_off_unless_asked_for(web: Path) -> None:
    with live_harness(web=web) as app:
        assert app.label == "live-harness"
        assert app.server.auth_config is None
        with pytest.raises(RuntimeError, match="test_only_identity"):
            app.register_by_identity()


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/sign-in"),
        ("GET", "/auth/start"),
        ("POST", "/auth/passcode"),
        ("POST", "/auth/sign-out"),
        ("GET", "/auth/accounts"),
        ("POST", "/auth/accounts/1/disable"),
    ],
)
def test_by_default_no_sign_in_or_account_administration_route_exists(
    web: Path, method: str, path: str
) -> None:
    """``make_server`` builds these routes only where Entra is configured, and by default the
    harness gives the server an empty environment."""
    with live_harness(web=web) as app:
        cookie = app.sign_in(app.account("Ad", "Min", "admin"))
        status, _, body = app.call(method, path, cookie=cookie)
        assert (status, json.loads(body)) == (404, {"error": "not found"})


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
