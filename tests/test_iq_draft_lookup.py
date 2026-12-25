"""W5b HTTP coverage for the owner-only Start Run handoff."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_wiring import IQ, Case

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat
from deploy_workflow.iq.chat_store import ChatStore

pytest_plugins = ["test_iq_chat_http_wiring"]
_NOT_FOUND = (404, b'{"error": "not_found", "message": "Not found."}')
_MISSING = "/run-drafts/" + "0" * 32


def test_draft_lookup_admission_order(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    assert _Client(case.server).send("GET", IQ + _MISSING)[:2] == (401, {"error": "sign in first"})
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["admin2"][0].id)
    assert case.call("GET", _MISSING, who="admin2")[:2] == (401, {"error": "sign in first"})
    for method in ("GET", "POST"):
        status, body, _ = case.call(method, _MISSING, who="a")
        assert (status, body["error"]) == (403, "forbidden")
    status, _, headers = case.raw("POST", _MISSING, b"{", who="admin")
    assert status == 405 and headers["allow"] == "GET"

    off = iq_service(listen=False)
    with closing(sqlite3.connect(off.iq_path)) as db, db:
        db.execute("CREATE TABLE incompatible (id INTEGER)")
    off.iq_path.chmod(0o600)
    off.serve()
    assert _Client(off.server).send("GET", IQ + _MISSING)[0] == 401
    for who in ("admin", "a"):
        status, body, _ = off.call("GET", _MISSING, who=who)
        assert (status, body["error"]) == (409, "iq_unavailable")


def _new_session(case: Case) -> str:
    status, body, _ = case.call("POST", "/sessions", {}, who="admin")
    assert status == 201
    return str(body["id"])


def _pending_fork(case: Case, parent: str, created_at: str) -> None:
    source = _new_session(case)
    with ChatStore(case.folder).write() as db:
        db.execute(
            "INSERT INTO forks (source_session_id, target_session_id, owner_id, kind, "
            "source_label, state, created_at, updated_at) "
            "VALUES (?, ?, ?, 'branch', 'public', 'pending', ?, ?)",
            (source, parent, case.sessions["admin"][0].id, created_at, created_at),
        )


def test_draft_lookup_checks_owner_fork_and_state(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    parent = _new_session(case)
    request = {"issuerKey": "id:xp", "purpose": "earnings_update"}
    status, draft, _ = case.call("POST", f"/sessions/{parent}/run-drafts", request, who="admin")
    assert status == 201
    did = draft["id"]
    path = f"/run-drafts/{did}"
    expected = {
        "id": did,
        **request,
        "issuerName": "Example P",
        "label": "public",
        "state": "draft",
    }
    assert case.call("GET", path, who="admin")[:2] == (200, expected)
    for denied in (
        _MISSING,
        "/run-drafts",
        "/run-drafts/",
        "/run-drafts/a/b",
        "/run-drafts/bad",
        "/run-drafts/%2F",
        "/run-drafts/" + "A" * 32,
        path + "/",
    ):
        assert case.raw("GET", denied, who="admin")[:2] == _NOT_FOUND
    assert case.raw("GET", path, who="admin2")[:2] == _NOT_FOUND

    store = ChatStore(case.folder)
    _pending_fork(case, parent, draft["createdAt"])
    assert case.raw("GET", path, who="admin")[:2] == _NOT_FOUND
    with store.write() as db:
        db.execute("UPDATE forks SET state='ready' WHERE target_session_id=?", (parent,))
        db.execute("UPDATE iq_run_drafts SET state='queued', rev=rev+1 WHERE id=?", (did,))
    assert case.call("GET", path, who="admin")[:2] == (200, expected | {"state": "queued"})
    with store.write() as db:
        db.execute("UPDATE iq_run_drafts SET state='running', rev=rev+1 WHERE id=?", (did,))
    assert case.raw("GET", path, who="admin")[:2] == _NOT_FOUND
    with store.write() as db:
        db.execute("UPDATE iq_run_drafts SET state='stopped', rev=rev+1 WHERE id=?", (did,))
    assert case.raw("GET", path, who="admin")[:2] == _NOT_FOUND
    with store.write() as db:
        db.execute("UPDATE iq_run_drafts SET state='queued', rev=rev+1 WHERE id=?", (did,))
        chat.archive(db, parent)
    assert case.raw("GET", path, who="admin")[:2] == _NOT_FOUND


def test_draft_lookup_inherits_raised_session_label(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    parent = _new_session(case)
    request = {"issuerKey": "id:xp", "purpose": "earnings_update"}
    status, draft, _ = case.call("POST", f"/sessions/{parent}/run-drafts", request, who="admin")
    assert (status, draft["label"]) == (201, "public")

    with ChatStore(case.folder).write() as db:
        assert chat.raise_label(db, parent, now=datetime.now(UTC))

    status, body, _ = case.call("GET", f"/run-drafts/{draft['id']}", who="admin")
    assert (status, body["label"]) == (200, "private")


def test_draft_lookup_refuses_failed_fork(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    parent = _new_session(case)
    request = {"issuerKey": "id:xp", "purpose": "earnings_update"}
    status, draft, _ = case.call("POST", f"/sessions/{parent}/run-drafts", request, who="admin")
    assert status == 201
    _pending_fork(case, parent, draft["createdAt"])
    with ChatStore(case.folder).write() as db:
        db.execute(
            "UPDATE forks SET state='failed', error_code='fork_failed' WHERE target_session_id=?",
            (parent,),
        )
    assert case.raw("GET", f"/run-drafts/{draft['id']}", who="admin")[:2] == _NOT_FOUND
