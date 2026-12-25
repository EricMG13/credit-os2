"""Acceptance tests for IQ slice 1b queries, drafts, no-SEC, and MCP admin routes."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_iq_1b_http_answer_key import (
    IQ,
    LATER,
    NOW,
    Case,
    _assert_404_byte_identical,
    _assert_iq_unavailable,
)

from deploy_workflow.accounts import store as accounts
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, drafts, gates, install, memory, outbound
from deploy_workflow.iq.chat_store import ChatStore
from proof import iq_seed
from react_frontend import iq_1b, iq_chat

_MCP_URL = "https://mcp.example.test/tools"
_ABSENT_HEX = "0" * 32


@pytest.fixture
def iq_service(tmp_path: Path) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(*, listen: bool = True, sign_in: bool = True) -> Case:
            base = cleanup.enter_context(
                TemporaryDirectory(dir=None if os.name == "nt" else "/tmp")
            )
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            iq_seed.publish(case.layout, "base")
            return case.serve(sign_in=sign_in) if listen else case

        yield start


def _off_case(iq_service: Callable[..., Case]) -> Case:
    off_case = iq_service(listen=False)
    with closing(sqlite3.connect(off_case.iq_path)) as db, db:
        db.execute("CREATE TABLE x (id INTEGER)")
    off_case.iq_path.chmod(0o600)
    return off_case.serve()


def _unauth_status(case: Case, method: str, endpoint: str, body: bytes | None) -> int:
    client = case.clients["admin"]
    with closing(HTTPConnection("127.0.0.1", client.port, timeout=10)) as conn:
        conn.putrequest(method, f"{IQ}{endpoint}", skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", client.host)
        conn.putheader("Origin", f"http://{client.host}")
        if body is not None:
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        resp.read()
        return resp.status


def _assert_no_db_on_403(
    case: Case,
    monkeypatch: pytest.MonkeyPatch,
    requests: tuple[tuple[str, str, dict[str, Any] | None], ...],
) -> None:
    calls = 0

    def fail_connect(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal calls
        calls += 1
        raise AssertionError("forbidden request reached IQ database")

    with monkeypatch.context() as patch:
        patch.setattr(install, "connect", fail_connect)
        for who in ("reader", "a", "former"):
            for method, endpoint, payload in requests:
                st, body, _ = case.call(method, endpoint, payload, who=who)
                assert st == 403 and body["error"] == "forbidden"
    assert calls == 0


def _assert_no_dollars(replies: list[tuple[int, Any, str]]) -> None:
    for status, _, raw_text in replies:
        assert "$" not in raw_text and "USD" not in raw_text, (status, raw_text)


def _seed_two_admin_sessions(case: Case) -> tuple[str, str, int]:
    case.ensure_1b()
    a1, a2, former = (case.sessions[k][0].id for k in ("admin", "admin2", "former"))
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, former, "analyst")
    with ChatStore(case.folder).write() as db:
        s1 = chat.new_session(db, a1, "copilot-luna-xhigh", context_bytes=100, now=NOW)
        s2 = chat.new_session(db, a2, "copilot-luna-xhigh", context_bytes=100, now=NOW)
    return s1.id, s2.id, a2


def test_there_is_no_sec_fetch_route(iq_service: Callable[..., Case]) -> None:
    case = iq_service(listen=False)
    case.ensure_1b()
    with ChatStore(case.folder).write() as db:
        sess = chat.new_session(
            db, case.sessions["admin"][0].id, "copilot-luna-xhigh", context_bytes=100, now=NOW
        )
    case.serve()
    sec_eps = (
        "/sec",
        "/sec-fetch",
        "/sec_fetch",
        f"/sessions/{sess.id}/sec",
        f"/sessions/{sess.id}/sec-fetch",
        "/admin/sec",
    )
    for ep in sec_eps:
        assert not iq_1b.is_1b_path(f"{IQ}{ep}")
        for method in ("GET", "POST"):
            payload = {} if method == "POST" else None
            for who in ("admin", "a"):
                assert case.call(method, ep, payload, who=who)[0] == 404


def test_1b_3_queries_route_shows_each_logged_query(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    case = iq_service(listen=False)
    s1_id, s2_id, a2 = _seed_two_admin_sessions(case)
    admin_id = case.sessions["admin"][0].id
    with ChatStore(case.folder).write() as db:
        s_priv = chat.new_session(
            db, admin_id, "copilot-luna-xhigh", context_bytes=100, label="private", now=NOW
        )
    policy = outbound.Policy(outbound.Guard(), None)
    search_q = outbound.Query("web_search", "web_search", "Example P leverage", None, None)
    sec_q = outbound.sec_query(
        {"cik": "0000000001", "accession": "0000000001-26-000001", "document": "example-10k.htm"}
    )
    with install.connect(case.iq_path) as db:
        id1 = outbound.authorise(
            db, outbound.Turn(s1_id, None, "q-1"), search_q, now=NOW, policy=policy
        )
        id2 = outbound.authorise(
            db, outbound.Turn(s1_id, None, "q-2"), sec_q, now=LATER, policy=policy
        )
        with pytest.raises(outbound.OutboundRefused, match="^private_session$"):
            outbound.authorise(
                db, outbound.Turn(s_priv.id, None, "q-p"), search_q, now=NOW, policy=policy
            )
        # Seed a custom shown string to prove the route reads outbound_log verbatim.
        id3 = db.execute(
            "INSERT INTO outbound_log (session_id, message_id, call_key, tool, tool_name, "
            "server_id, label, query, outcome, notice_kind, shown, at) VALUES (?, NULL, ?, "
            "'web_search', 'web_search', NULL, 'public', ?, 'allowed', 'web_search', ?, ?)",
            (s1_id, "q-3", "raw query never rebuilt", "Verbatim log sentence", LATER.isoformat()),
        ).lastrowid
        db.commit()
        outbound.authorise(db, outbound.Turn(s2_id, None, "q-o"), search_q, now=NOW, policy=policy)
    case.serve()

    st, raw, hdrs = case.raw("GET", f"/sessions/{s1_id}/queries", who="admin")
    assert st == 200 and hdrs["cache-control"] == "no-store"
    body = json.loads(raw)
    sec_shown = (
        "SEC filing fetch: filer 0000000001, filing 0000000001-26-000001, document example-10k.htm"
    )
    assert body["queries"] == [
        {
            "id": id1,
            "tool": "web_search",
            "toolName": "web_search",
            "label": "public",
            "outcome": "allowed",
            "noticeKind": "web_search",
            "shown": "Web search: Example P leverage",
            "at": NOW.isoformat(),
        },
        {
            "id": id2,
            "tool": "sec_fetch",
            "toolName": "sec_fetch",
            "label": "public",
            "outcome": "allowed",
            "noticeKind": "sec_fetch",
            "shown": sec_shown,
            "at": LATER.isoformat(),
        },
        {
            "id": id3,
            "tool": "web_search",
            "toolName": "web_search",
            "label": "public",
            "outcome": "allowed",
            "noticeKind": "web_search",
            "shown": "Verbatim log sentence",
            "at": LATER.isoformat(),
        },
    ]

    priv_st, priv_body, _ = case.call("GET", f"/sessions/{s_priv.id}/queries", who="admin")
    assert priv_st == 200 and priv_body["queries"][0]["outcome"] == "private_session"
    for absent in (f"/sessions/{_ABSENT_HEX}/queries", "/sessions/bad/queries"):
        _assert_404_byte_identical(case, "GET", f"/sessions/{s2_id}/queries", absent, None)
    _assert_no_db_on_403(
        case,
        monkeypatch,
        (("GET", f"/sessions/{s1_id}/queries", None), ("GET", "/sessions/missing/queries", None)),
    )
    assert _unauth_status(case, "GET", f"/sessions/{s1_id}/queries", None) == 401
    post_st, post_raw, post_hdrs = case.raw(
        "POST", f"/sessions/{s1_id}/queries", b"{}", who="admin"
    )
    assert post_st == 405 and post_hdrs["allow"] == "GET"

    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, a2)
    assert case.call("GET", f"/sessions/{s2_id}/queries", who="admin2")[0] == 401

    off_case = _off_case(iq_service)
    _assert_iq_unavailable(
        off_case.call("GET", f"/sessions/{s1_id}/queries", who="admin"), reason="not_this_build"
    )
    _assert_iq_unavailable(off_case.call("GET", f"/sessions/{s1_id}/queries", who="a"), reason=None)
    _assert_no_dollars([(st, body, raw.decode("utf-8")), (post_st, {}, post_raw.decode("utf-8"))])


def test_drafts_route_carries_the_origin_field(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    case = iq_service(listen=False)
    s1_id, s2_id, a2 = _seed_two_admin_sessions(case)
    blobs = tmp_path / "draft_blobs"
    with install.connect(case.iq_path) as db:
        p1 = drafts.Place(db, lambda sid: blobs / sid, outbound.Turn(s1_id, None, "d-1"))
        d1 = drafts.write(p1, drafts.NewDraft("memo.md", b"DRAFT_BODY_MODEL", "model"), now=NOW)
        d2 = drafts.write(
            p1, drafts.NewDraft("memo.md", b"DRAFT_BODY_SANDBOX", "sandbox"), now=LATER
        )
        p2 = drafts.Place(db, lambda sid: blobs / sid, outbound.Turn(s2_id, None, "d-2"))
        drafts.write(p2, drafts.NewDraft("other.md", b"OTHER_ADMIN_DRAFT", "model"), now=NOW)
    case.serve()

    st, raw, hdrs = case.raw("GET", f"/sessions/{s1_id}/drafts", who="admin")
    assert st == 200 and hdrs["cache-control"] == "no-store"
    raw_text = raw.decode("utf-8")
    body = json.loads(raw_text)
    assert body["drafts"] == [
        {
            "id": d1.id,
            "name": "memo.md",
            "sha256": d1.sha256,
            "label": "public",
            "origin": "model",
            "replaces": None,
            "madeAt": NOW.isoformat(),
        },
        {
            "id": d2.id,
            "name": "memo.md",
            "sha256": d2.sha256,
            "label": "public",
            "origin": "sandbox",
            "replaces": d1.id,
            "madeAt": LATER.isoformat(),
        },
    ]
    for secret in ("DRAFT_BODY_MODEL", "DRAFT_BODY_SANDBOX", "OTHER_ADMIN_DRAFT"):
        assert secret not in raw_text

    _assert_404_byte_identical(
        case, "GET", f"/sessions/{s2_id}/drafts", f"/sessions/{_ABSENT_HEX}/drafts", None
    )
    _assert_no_db_on_403(case, monkeypatch, (("GET", f"/sessions/{s1_id}/drafts", None),))
    assert _unauth_status(case, "GET", f"/sessions/{s1_id}/drafts", None) == 401
    post_st, _, post_hdrs = case.raw("POST", f"/sessions/{s1_id}/drafts", b"{}", who="admin")
    assert post_st == 405 and post_hdrs["allow"] == "GET"

    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, a2)
    assert case.call("GET", f"/sessions/{s2_id}/drafts", who="admin2")[0] == 401
    _assert_iq_unavailable(
        _off_case(iq_service).call("GET", f"/sessions/{s1_id}/drafts", who="admin"),
        reason="not_this_build",
    )
    _assert_no_dollars([(st, body, raw_text)])


def _assert_bad_mcp_approvals(case: Case) -> None:
    bad_approvals: tuple[tuple[dict[str, Any], str], ...] = (
        ({"name": "Q", "url": "http://mcp.example.test/tools", "label": "public"}, "bad_url"),
        ({"name": "Q", "url": "https://u:s@mcp.example.test/tools", "label": "public"}, "bad_url"),
        ({"name": "Q", "url": f"{_MCP_URL}?k=v", "label": "public"}, "bad_url"),
        ({"name": "Q", "url": None, "label": "public"}, "bad_url"),
        ({"name": "   ", "url": _MCP_URL, "label": "public"}, "bad_name"),
        ({"name": 123, "url": _MCP_URL, "label": "public"}, "bad_name"),
        ({"name": "Q", "url": _MCP_URL, "label": "internal"}, "bad_label"),
        ({"name": "Q", "url": _MCP_URL, "label": None}, "bad_label"),
        ({"name": "Example P", "url": _MCP_URL, "label": "public"}, "name_taken"),
        ({"name": "Q", "url": _MCP_URL, "label": "public", "secret": "tok"}, "invalid_request"),
        ({"name": "Q", "url": _MCP_URL}, "invalid_request"),
    )
    for payload, code in bad_approvals:
        bad_st, bad_body, bad_raw = case.call("POST", "/admin/mcp-servers", payload, who="admin")
        assert bad_st == 400 and bad_body["error"] == code
        _assert_no_dollars([(bad_st, bad_body, bad_raw)])


def test_mcp_admin_only_and_no_secret_stored(
    iq_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))
    monkeypatch.setattr(iq_chat, "_now", lambda: NOW)
    case = iq_service(listen=False)
    case.ensure_1b()
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, case.sessions["former"][0].id, "analyst")
    case.serve()

    st0, raw0, hdrs0 = case.raw("GET", "/admin/mcp-servers", who="admin")
    assert st0 == 200 and hdrs0["cache-control"] == "no-store"
    assert json.loads(raw0) == {"servers": []}
    cr_st, created, cr_raw = case.call(
        "POST",
        "/admin/mcp-servers",
        {"name": "Example P", "url": _MCP_URL, "label": "public"},
        who="admin",
    )
    expected = {
        "id": created["id"],
        "name": "Example P",
        "url": _MCP_URL,
        "host": "mcp.example.test",
        "label": "public",
        "state": "approved",
        "rev": 1,
    }
    assert cr_st == 201 and created == expected
    ls_st, ls_body, ls_raw = case.call("GET", "/admin/mcp-servers", who="admin")
    assert ls_st == 200 and ls_body == {"servers": [expected]}

    _assert_bad_mcp_approvals(case)
    with install.connect(case.iq_path, "ro") as db:
        rows = db.execute("SELECT name, url, host, label, state, rev FROM mcp_servers").fetchall()
        assert [tuple(r) for r in rows] == [
            ("Example P", _MCP_URL, "mcp.example.test", "public", "approved", 1)
        ]

    for bad_rm, code in (
        ({"rev": True, "reason": "ok"}, "invalid_request"),
        ({"rev": 1, "reason": "ok", "extra": 1}, "invalid_request"),
        ({"rev": 1, "reason": "   "}, "reason_required"),
        ({"rev": 1}, "reason_required"),
    ):
        r_st, r_body, _ = case.call(
            "POST", f"/admin/mcp-servers/{created['id']}/remove", bad_rm, who="admin"
        )
        assert r_st == 400 and r_body["error"] == code

    rm_ep = f"/admin/mcp-servers/{created['id']}/remove"
    rm_st, rm_body, rm_raw = case.call("POST", rm_ep, {"rev": 1, "reason": "Retired"}, who="admin")
    assert rm_st == 200 and rm_body == {**expected, "state": "removed", "rev": 2}
    assert case.call("GET", "/admin/mcp-servers", who="admin")[1] == {"servers": []}
    cf_st, cf_body, cf_raw = case.call("POST", rm_ep, {"rev": 1, "reason": "Stale"}, who="admin")
    assert cf_st == 409 and cf_body["error"] == "revision_conflict"
    assert cf_body["current"] == {"id": created["id"], "rev": 2, "state": "removed"}

    rm_bytes = json.dumps({"rev": 1, "reason": "missing"}).encode("utf-8")
    for bad_id in ("abc", "01", "0", "-1", "9223372036854775808"):
        ep = f"/admin/mcp-servers/{bad_id}/remove"
        _assert_404_byte_identical(case, "POST", "/admin/mcp-servers/999999/remove", ep, rm_bytes)
    assert case.call("DELETE", "/admin/mcp-servers", {}, who="admin")[0] == 405
    assert case.call("GET", rm_ep, who="admin")[0] == 405
    assert case.call("GET", f"/admin/mcp-servers/{created['id']}", who="admin")[0] == 404

    _assert_no_db_on_403(
        case,
        monkeypatch,
        (
            ("GET", "/admin/mcp-servers", None),
            ("POST", "/admin/mcp-servers", {"name": "X", "url": _MCP_URL, "label": "public"}),
            ("POST", "/admin/mcp-servers/1/remove", {"rev": 1, "reason": "x"}),
        ),
    )
    assert _unauth_status(case, "GET", "/admin/mcp-servers", None) == 401
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["admin2"][0].id)
    assert case.call("GET", "/admin/mcp-servers", who="admin2")[0] == 401

    off_case = _off_case(iq_service)
    _assert_iq_unavailable(
        off_case.call("GET", "/admin/mcp-servers", who="admin"), reason="not_this_build"
    )
    _assert_iq_unavailable(off_case.call("GET", "/admin/mcp-servers", who="a"), reason=None)
    _assert_no_dollars(
        [
            (cr_st, created, cr_raw),
            (ls_st, ls_body, ls_raw),
            (rm_st, rm_body, rm_raw),
            (cf_st, cf_body, cf_raw),
        ]
    )


def test_no_text_in_logs_or_errors(
    iq_service: Callable[..., Case],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))
    case = iq_service(listen=False)
    s1_id, s2_id, _ = _seed_two_admin_sessions(case)
    a1 = case.sessions["admin"][0].id
    with install.connect(case.iq_path) as db:
        mem = memory.add(
            db, memory.PageWriter(a1), "SECRET_MEMORY_PROBE_TEXT", now=NOW, label="private"
        )
        outbound.authorise(
            db,
            outbound.Turn(s2_id, None, "q-secret"),
            outbound.Query("web_search", "web_search", "UNIQUE_QUERY_PROBE_TEXT", None, None),
            now=NOW,
            policy=outbound.Policy(outbound.Guard(), None),
        )
        place = drafts.Place(
            db, lambda sid: tmp_path / "drafts" / sid, outbound.Turn(s2_id, None, "d-s")
        )
        drafts.write(
            place, drafts.NewDraft("s.md", b"UNIQUE_DRAFT_CONTENT_BYTES", "model"), now=NOW
        )
    case.serve()

    probed = (
        "SECRET_MEMORY_PROBE_TEXT",
        "UNIQUE_QUERY_PROBE_TEXT",
        "UNIQUE_DRAFT_CONTENT_BYTES",
        "SECRET_CREDENTIAL",
        "SECRET_QUERY_TOKEN",
        "SECRET_EXTRA_FIELD",
        "SECRET_BAD_NAME_TEXT",
        "SECRET_REASON_TEXT",
    )
    bad_cred_url = f"https://u:{probed[3]}@mcp.example.test/tools"
    calls: tuple[tuple[str, str, dict[str, Any] | None, str], ...] = (
        ("GET", f"/sessions/{s2_id}/queries", None, "admin"),
        ("GET", f"/sessions/{s2_id}/drafts", None, "admin"),
        ("GET", f"/sessions/{s1_id}/queries", None, "a"),
        ("PATCH", f"/memory/{mem.id}", {"rev": 1, "text": probed[0], "label": "public"}, "admin"),
        (
            "POST",
            "/admin/mcp-servers",
            {"name": "P", "url": bad_cred_url, "label": "public"},
            "admin",
        ),
        (
            "POST",
            "/admin/mcp-servers",
            {"name": "P", "url": f"{_MCP_URL}?tok={probed[4]}", "label": "public"},
            "admin",
        ),
        (
            "POST",
            "/admin/mcp-servers",
            {"name": "P", "url": _MCP_URL, "label": "public", "secret": probed[5]},
            "admin",
        ),
        (
            "POST",
            "/admin/mcp-servers",
            {"name": f"{probed[6]}\nline", "url": _MCP_URL, "label": "public"},
            "admin",
        ),
        ("POST", "/admin/mcp-servers/999999/remove", {"rev": 1, "reason": probed[7]}, "admin"),
    )
    with caplog.at_level(logging.INFO):
        caplog.clear()
        replies = [case.call(m, ep, body, who=who) for m, ep, body, who in calls]
        over_st, over_raw, _ = case.raw(
            "POST", "/admin/mcp-servers", b"x" * (iq_1b.MAX_BODY + 1), who="admin"
        )
        replies.append((over_st, json.loads(over_raw), over_raw.decode("utf-8")))

    _assert_no_dollars(replies)
    for _, _, raw_text in replies:
        for secret in probed:
            assert secret not in raw_text
    for secret in probed:
        assert secret not in caplog.text


def test_mcp_routes_are_off_by_default(iq_service: Callable[..., Case]) -> None:
    assert gates.ON == frozenset()
    case = iq_service(listen=False)
    case.ensure_1b()
    case.serve()
    off_case = _off_case(iq_service)

    requests = (
        ("GET", "/admin/mcp-servers", None),
        ("POST", "/admin/mcp-servers", {"name": "Example P", "url": _MCP_URL, "label": "public"}),
        ("POST", "/admin/mcp-servers/1/remove", {"rev": 1, "reason": "cleanup"}),
    )
    for srv in (case, off_case):
        for who in ("admin", "a", "reader"):
            for method, ep, payload in requests:
                st, body, raw = srv.call(method, ep, payload, who=who)
                assert st == 409 and body == {
                    "error": "feature_off",
                    "message": "Outside MCP is switched off.",
                }
                _assert_no_dollars([(st, body, raw)])

    assert _unauth_status(case, "GET", "/admin/mcp-servers", None) == 401
    with install.connect(case.iq_path, "ro") as db:
        assert db.execute("SELECT * FROM mcp_servers").fetchall() == []
