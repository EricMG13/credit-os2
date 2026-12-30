"""HTTP coverage for the host integration, using the landed stores and handlers."""

import json
import os
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import pytest
from account_fixtures import make_account
from test_ae8_storage_isolation_backup_answer_key import _make_nine, local_appdata
from test_iq_50a_schema_migration import _write_authority
from test_p2_08_admin_spend import _seed_unknown_hold
from web_serving import serving, write_web_folder

import react_frontend
from deploy_workflow.accounts import sessions, store
from deploy_workflow.iq import outbound_policy
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from react_frontend import Server
from react_frontend.iq_evidence_tools import EVIDENCE_TOOL_NAMES

__all__ = ("local_appdata",)
SPEND = "/admin/api/spend"
CAP_PATH = "/admin/api/caps/lite_credit_assessment"
SETTLE = "/admin/api/spend/iq-step-holds/1/settle"
AUTH_LIST, REVOKE = "/auth/sessions", "/auth/sessions/revoke"
MAINT = "/admin/api/maintenance/"
GOVERNANCE = (
    "/admin/api/users/feature-grants",
    "/admin/api/users/coverage-owners",
    "/admin/api/users/deal-entitlements",
    "/admin/api/desk-roster",
    "/admin/api/desk-defaults",
)
CONNECTORS = "/admin/api/data/connectors"
IMPACT = CONNECTORS + "/source/impact-preview"
REPAIR = CONNECTORS + "/source/repair"
TEMPLATE_WITHDRAWAL = "/admin/api/app-templates/tpl-rv-challenge/withdrawal"
OBJECT_POSTS = (
    *GOVERNANCE,
    "/admin/api/data/batch-approve-figi",
    SETTLE,
    REVOKE,
    REPAIR,
    TEMPLATE_WITHDRAWAL,
)
ADMIN_METHODS = {
    SPEND: "GET",
    CAP_PATH: "PUT",
    AUTH_LIST: "GET",
    "/admin/api/overview": "GET",
    "/admin/api/analytics": "GET",
    "/admin/api/data/unmatched": "GET",
    CONNECTORS: "GET, POST",
    IMPACT: "GET",
    "/admin/api/users/audit-log": "GET",
    **dict.fromkeys(GOVERNANCE, "GET, POST"),
    **dict.fromkeys(OBJECT_POSTS[len(GOVERNANCE) :], "POST"),
    **{MAINT + name: "GET" for name in ("status", "jobs", "doctor")},
    **{
        MAINT + name: "POST"
        for name in ("backup", "restore-drill", "integrity-check", "wal-checkpoint", "gc")
    },
}
ADMIN_PAGES = tuple(
    "/admin/" + tab for tab in ("overview", "spend", "analytics", "users", "data", "maintenance")
)
PAGES = (*ADMIN_PAGES, "/research-notes", "/research-notes/", "/research-notes/s/" + "a" * 32)
METHODS = ("GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE")


def _request(
    server: Server, method: str, path: str, token: str = "", body: bytes = b"{}"
) -> tuple[int, dict[str, str], bytes]:
    port = server.server_address[1]
    headers = {"Origin": f"http://127.0.0.1:{port}"}
    if token:
        headers["Cookie"] = f"credit_os_session={token}"
    with closing(HTTPConnection("127.0.0.1", port, timeout=10)) as client:
        client.request(method, path, body if method in {"POST", "PUT"} else None, headers)
        with client.getresponse() as response:
            return response.status, dict(response.getheaders()), response.read()


def _cookie(folder: Path, role: str) -> str:
    now = datetime.now(UTC)
    with closing(store.open_db(folder)) as db:
        account = make_account(db, f"Ada {role.title()}", f"{role}@example.org", role, now=now)
        return sessions.mint_session(db, account.id, now=now)


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Server, str, str]]:
    zones = _make_nine(tmp_path)
    authority = tmp_path / "authority.json"
    _write_authority(authority, revoked_grants=[], reconciliation_complete=True)
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    web = write_web_folder(tmp_path / "web")
    admin, reader = (_cookie(zones.accounts_dir, role) for role in ("admin", "reader"))
    with (
        patch.object(react_frontend, "_handler", wraps=react_frontend._handler) as build,
        serving(
            zones.root,
            web,
            accounts_dir=zones.accounts_dir,
            host_private_dir=zones.private_dir,
            shared_catalog_dir=zones.shared_dir,
        ) as server,
    ):
        runner = build.call_args.args[0].iq_chat.runner
        assert runner.hook_policy_for is outbound_policy.policy_for
        assert set(EVIDENCE_TOOL_NAMES) <= {tool.name for tool in runner.tools}
        yield server, admin, reader


@pytest.mark.parametrize("role", ["anonymous", "reader", "admin"])
def test_admin_route_gate_and_methods(app: tuple[Server, str, str], role: str) -> None:
    server, admin, reader = app
    token = {"anonymous": "", "reader": reader, "admin": admin}[role]
    for path, allow in ADMIN_METHODS.items():
        for method in allow.split(", "):
            payload = b'{"reason":"Verify backup"}' if path == MAINT + "restore-drill" else b"{}"
            code, _, body = _request(server, method, path, token, payload)
            invalid = (path in (*OBJECT_POSTS, CONNECTORS) and method == "POST") or path in {
                CAP_PATH,
                IMPACT,
            }
            admin_code = 400 if invalid else 200
            expected = {"anonymous": 401, "reader": 403, "admin": admin_code}[role]
            assert code == expected, (path, method, body)
            if role == "admin" and path in {MAINT + "backup", MAINT + "restore-drill"}:
                assert json.loads(body)["status"] == "ok"
        for method in set(METHODS) - set(allow.split(", ")):
            code, headers, _ = _request(server, method, path, token)
            expected_reply = (401, None) if role == "anonymous" else (405, allow)
            assert (code, headers.get("Allow")) == expected_reply, (method, path)


@pytest.mark.parametrize("local", [False, True])
def test_admin_api_requires_account_mode(tmp_path: Path, local: bool) -> None:
    root = tmp_path / "shared"
    root.mkdir()
    web = write_web_folder(tmp_path / "web")
    with serving(
        root,
        web,
        accounts_dir=tmp_path / "accounts" if local else None,
        local_user="Ada Admin" if local else None,
    ) as server:
        for path, allow in {**ADMIN_METHODS, "/admin/api": "GET"}.items():
            code, _, body = _request(server, allow.split(", ")[0], path)
            assert (code, json.loads(body)) == (403, {"error": "auth_required"}), path


def test_payloads_and_session_revocation(app: tuple[Server, str, str]) -> None:
    server, admin, reader = app
    for path in (*OBJECT_POSTS, CONNECTORS):
        for body in (b"[]", b"42", b"{", b'{"invalid":NaN}'):
            assert _request(server, "POST", path, admin, body)[0] == 400, path
    assert _request(server, "GET", "/admin/api/analytics?since=a&since=b", admin)[0] == 400
    listing = json.loads(_request(server, "GET", AUTH_LIST, admin)[2])
    session_id = next(row["id"] for row in listing["sessions"] if row["user_id"] == 2)
    payload = json.dumps({"session_id": session_id}).encode()
    assert _request(server, "POST", REVOKE, admin, payload)[0] == 200
    assert _request(server, "GET", "/connected/context", reader)[0] == 401


def test_cap_and_exact_step_settlement(app: tuple[Server, str, str]) -> None:
    server, admin, _ = app
    assert _request(server, "PUT", CAP_PATH, admin, b'{"cap_usd":"15","reason":"Review"}')[0] == 200
    caps = json.loads(_request(server, "GET", SPEND, admin)[2])["pathway_caps"]
    assert {"pathway": "lite_credit_assessment", "cap_usd": "15", "ruled_ceiling_usd": "20"} in caps
    context = json.loads(_request(server, "GET", "/connected/context", admin)[2])
    assert "submission_caps_usd" not in context
    assert server.accounts is not None
    now = datetime.now(UTC)
    with ChatStore(server.accounts).write() as db:
        hold_id = _seed_unknown_hold(db, now, ())
        db.execute(
            """INSERT INTO step_holds (id, message_id, step_index, reserved_usd, observed_usd,
                                       state, created_at, updated_at)
               SELECT 1, message_id, 1, '16.00', '0.12', 'unknown', ?, ? FROM holds WHERE id = ?""",
            (now.isoformat(), now.isoformat(), hold_id),
        )
    exact = "0.12345678901234567890123456789"
    body = json.dumps({"usd": exact, "reason": "Invoice"}).encode()
    code, _, reply = _request(server, "POST", SETTLE, admin, body)
    assert (code, json.loads(reply)) == (200, {"settled": True, "step_hold_id": "1", "usd": exact})


def test_unconfigured_stores_refuse_admin_reads(tmp_path: Path) -> None:
    root, accounts = tmp_path / "shared", tmp_path / "accounts"
    root.mkdir()
    token = _cookie(accounts, "admin")
    with serving(root, write_web_folder(tmp_path / "web"), accounts_dir=accounts) as server:
        for path in (
            *GOVERNANCE,
            "/admin/api/users/audit-log",
            "/admin/api/analytics",
            "/admin/api/data/unmatched",
        ):
            assert _request(server, "GET", path, token)[0] == 503, path


@pytest.mark.parametrize("case", ["ancestor", "descendant", "symlink", "missing_root"])
def test_invalid_private_folder_is_rejected(tmp_path: Path, case: str) -> None:
    outer, inner = tmp_path, tmp_path / "child"
    inner.mkdir()
    root, private = (outer, inner) if case == "descendant" else (inner, outer)
    error = "host_private_dir must be outside the shared folder"
    if case == "symlink":
        if os.name == "nt":
            pytest.skip("creating a symlink needs a Windows privilege")
        (outer / "outside").mkdir()
        private = root / "priv_link"
        private.symlink_to(outer / "outside", target_is_directory=True)
        error = "Store folders and their parents must not be links"
    elif case == "missing_root":
        root, private = outer / "missing_root", outer / "MISSING_ROOT" / "priv"
        error = "host_private_dir needs the shared folder to exist"
    with (
        pytest.raises(ValueError, match=error),
        react_frontend.make_server(root, host_private_dir=private, read_only=case == "symlink"),
    ):
        pytest.fail("invalid store configuration started")


def test_signed_in_pages(app: tuple[Server, str, str]) -> None:
    server, admin, _ = app
    for path in PAGES:
        code, headers, _ = _request(server, "GET", path)
        assert (code, headers["Location"]) == (303, "/sign-in")
        code, headers, _ = _request(server, "GET", path, admin)
        assert code == 200 and headers["Content-Type"].startswith("text/html")
