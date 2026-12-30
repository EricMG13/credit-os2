"""W2c answer key for gated forks and session visibility."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing

import pytest
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_files import _std_headers, _upload
from test_iq_chat_http_wiring import IQ, Case

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts import store as accounts
from deploy_workflow.http_base import Handler
from deploy_workflow.iq import chat, forks, gates, turn_prepare, workbench_schema
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.model import pricing
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_chat
from tests import test_iq_chat_v2_http as _v2_http
from tests.test_iq_chat_v2_http import NOW, _j, _new, _poll

v2_service = _v2_http.v2_service
pytest_plugins = ["test_iq_chat_http_wiring"]
_UNKNOWN = "/sessions/" + "0" * 32
_NOT_FOUND = b'{"error": "not_found", "message": "Not found."}'
_SYSTEM_DELTA = len(iq_chat.SYSTEM.encode("utf-8")) - workbench_schema.LEGACY_SYSTEM_BYTES
_CONTINUATION_DELTA = _SYSTEM_DELTA + turn_prepare.continuation_framing_bytes()


def test_fork_admission_order_with_gate_off(iq_service: Callable[..., Case]) -> None:
    case = iq_service()
    sid, _ = _new(case)
    path = f"/sessions/{sid}"
    endpoint = f"{path}/fork"
    assert _j(case, f"GET {path}")["capabilities"]["fork"] is False
    assert _Client(case.server).send("POST", IQ + endpoint)[:2] == (
        401,
        {"error": "sign in first"},
    )
    with closing(accounts.open_db(case.folder)) as db:
        accounts.disable_account(db, case.sessions["admin2"][0].id)
    assert case.call("POST", endpoint, who="admin2")[:2] == (401, {"error": "sign in first"})
    for who, status, code in (
        ("admin2", 401, "sign in first"),
        ("a", 403, "forbidden"),
        ("admin", 409, "feature_off"),
    ):
        found, raw, _ = case.raw("POST", endpoint, b"{", who=who)
        assert found == status and f'"{code}"'.encode() in raw
    status, _, headers = case.raw("GET", endpoint, who="admin")
    assert status == 405 and headers.get("allow") == "POST"

    off = iq_service(listen=False)
    with closing(sqlite3.connect(off.iq_path)) as db, db:
        db.execute("CREATE TABLE incompatible (id INTEGER)")
    off.iq_path.chmod(0o600)
    off.serve()
    for who in ("admin", "a"):
        found, raw, _ = off.raw("POST", endpoint, b"{", who=who)
        assert found == 409 and b'"iq_unavailable"' in raw
    assert _Client(off.server).send("POST", IQ + endpoint)[0] == 401


def _source(case: Case) -> tuple[str, int, str]:
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    _j(case, f"POST {path}/messages", {"text": "First question", "rev": rev}, 202)
    first = _poll(case, path, 2)
    _j(case, f"POST {path}/messages", {"text": "Next question", "rev": first["rev"]}, 202)
    _poll(case, path, 4)
    mid: int = first["messages"][0]["id"]
    with ChatStore(case.folder).read() as db:
        (event,) = db.execute(
            "SELECT sdk_event_id FROM fork_message_events WHERE message_id = ?", (mid,)
        ).fetchone()
    return sid, mid, str(event)


@pytest.fixture
def enabled_case(v2_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch) -> Case:
    monkeypatch.setattr(gates, "ON", frozenset({"fork"}))
    monkeypatch.setattr(iq_chat, "_now", lambda: NOW)
    answer = scripted.Script([scripted.Delta("Answer."), scripted.Idle()])
    return v2_service(False).serve(
        scripts={"First question": answer, "Next question": answer, "New café question": answer}
    )


def test_enabled_forks_copy_the_context_baseline_and_charge_only_new_input(
    enabled_case: Case,
) -> None:
    case = enabled_case
    sid, mid, event = _source(case)
    store = ChatStore(case.folder)
    query = (
        "SELECT system_sha256, recorded_base_bytes, continuation_framing_bytes, updated_at "
        "FROM session_context_state WHERE session_id = ?"
    )
    with store.write() as db:
        chat.raise_label(db, sid, now=NOW)
        db.execute(
            "UPDATE session_context_state SET continuation_framing_bytes = 73 WHERE session_id = ?",
            (sid,),
        )
        db.execute("UPDATE sessions SET context_bytes = context_bytes + 73 WHERE id = ?", (sid,))
        baseline = tuple(db.execute(query, (sid,)).fetchone())
        context_bytes = chat.session(db, sid).context_bytes
    assert baseline[2] == 73

    for index, (kind, field) in enumerate(
        (
            ("edit", {"sourceMessageId": mid}),
            ("regenerate", {"sourceMessageId": mid}),
            ("branch", {"afterEventId": event}),
        ),
        start=1,
    ):
        status, reply, raw = case.call(
            "POST", f"/sessions/{sid}/fork", {"kind": kind} | field, who="admin"
        )
        assert status == 201 and all(unit not in raw for unit in ("$", "£", "€", "USD"))
        target = reply["targetSessionId"]
        assert reply == {
            "id": index,
            "sourceSessionId": sid,
            "targetSessionId": target,
            "kind": kind,
            "state": "ready",
            "label": "private",
        }
        assert target != sid
        with store.read() as db:
            assert tuple(db.execute(query, (target,)).fetchone()) == baseline
            assert chat.session(db, target).context_bytes == context_bytes

    path = f"/sessions/{target}"
    detail = _j(case, f"GET {path}")
    assert (detail["capabilities"]["fork"], detail["label"]) == (True, "private")
    text = "New café question"
    sent = _j(case, f"POST {path}/messages", {"text": text, "rev": detail["rev"]}, 202)
    _poll(case, path, 2)
    with store.read() as db:
        prepared = db.execute(
            "SELECT input_bytes, system_delta_bytes FROM turn_inputs WHERE message_id = ?",
            (sent["messageId"],),
        ).fetchone()
        assert tuple(prepared) == (18, 0)
        final_bytes = db.execute(
            "SELECT context_bytes FROM sessions WHERE id = ?", (target,)
        ).fetchone()[0]
    assert final_bytes == context_bytes + 18 + len("Answer.")


def test_fork_refusals_and_sdk_failure(enabled_case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    case = enabled_case
    sid, mid, _ = _source(case)
    path = f"/sessions/{sid}"
    req = {"kind": "edit", "sourceMessageId": mid}
    for raw_body in (b"{", b'{"kind":"branch","kind":"edit","sourceMessageId":1}'):
        assert case.raw("POST", f"{path}/fork", raw_body, who="admin")[0] == 400
    for body in (
        req | {"unknown": True},
        req | {"kind": "clone"},
        req | {"sourceMessageId": True},
        req | {"sourceMessageId": 2**63},
        {"kind": "branch", "afterEventId": ""},
        {"kind": "branch", "afterEventId": "\ud800"},
        {"kind": "branch", "afterEventId": "missing event"},
        {"kind": "regenerate"},
    ):
        assert _j(case, f"POST {path}/fork", body, 400)["error"] == "invalid_request"
    for denied, who in ((path, "admin2"), (_UNKNOWN, "admin")):
        assert case.call("POST", f"{denied}/fork", req, who=who)[:2] == (
            404,
            {"error": "not_found", "message": "Not found."},
        )

    async def unavailable(_client: scripted.ScriptedClient, *_args: object, **_kw: object) -> None:
        raise RuntimeError("SDK diagnostic stays server-side")

    monkeypatch.setattr(scripted.ScriptedClient, "fork_session", unavailable)
    status, body, raw = case.call("POST", f"{path}/fork", req, who="admin")
    assert status == 502 and body["error"] == "fork_failed"
    assert "SDK diagnostic" not in raw
    store = ChatStore(case.folder)
    with store.write() as db:
        failed, state = db.execute("SELECT target_session_id, state FROM forks").fetchone()
        assert state == "failed" and not forks.is_offered(db, failed)
        chat.archive(db, sid)
    assert case.raw("GET", f"/sessions/{failed}", who="admin")[:2] == (404, _NOT_FOUND)
    assert _j(case, f"POST {path}/fork", req, 409)["error"] == "session_closed"


@pytest.mark.parametrize(
    ("opening", "system_delta"),
    [(None, _SYSTEM_DELTA), ("Earlier café summary.", _CONTINUATION_DELTA)],
)
def test_legacy_source_and_fork_have_the_same_context_boundary(
    enabled_case: Case, monkeypatch: pytest.MonkeyPatch, opening: str | None, system_delta: int
) -> None:
    case = enabled_case
    fresh, _ = _new(case)
    store = ChatStore(case.folder)
    old_text = "Prior café question"
    transcript_bytes = len(old_text.encode("utf-8"))
    with store.write() as db:
        current = chat.session(db, fresh)
        current_base = current.context_bytes
        legacy_base = current_base - _SYSTEM_DELTA
        if opening is None:
            source = chat.new_session(
                db, current.owner_id, current.model, context_bytes=legacy_base, now=NOW
            )
        else:
            source = chat.continue_into(
                db, fresh, model=current.model, base_bytes=legacy_base, opening=opening, now=NOW
            )
        chat.set_fork_sdk_session(db, source.id, "legacy-sdk-session")
        analyst, answer = chat.add_turn(
            db, source, text=old_text, pins=(), raise_private=False, now=NOW
        )
        chat.set_state(db, answer.id, "stopped", now=NOW)
        forks.record_message_event(db, analyst.id, "legacy-sdk-event")
    req = {"kind": "edit", "sourceMessageId": analyst.id}
    target = _j(case, f"POST /sessions/{source.id}/fork", req, 201)["targetSessionId"]

    sql = (
        "SELECT system_sha256, recorded_base_bytes, continuation_framing_bytes "
        "FROM session_context_state WHERE session_id = ?"
    )
    text = "Café"
    fit_bytes = legacy_base + transcript_bytes + len((opening or "").encode("utf-8"))
    fit_bytes += system_delta + len(text.encode("utf-8"))
    seat = pricing.handoff_input_bound(current.model, fit_bytes)
    for _ in range(2):
        if pricing.handoff_input_bound(current.model, fit_bytes + 1) > seat:
            break
        fit_bytes += 1
        text += "x"
    assert pricing.handoff_input_bound(current.model, fit_bytes + 1) > seat
    monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: seat)
    with store.read() as db:
        assert db.execute(sql, (source.id,)).fetchone() is None
        assert tuple(db.execute(sql, (target,)).fetchone()) == ("0" * 64, legacy_base, 0)
        openings = db.execute(
            "SELECT body FROM messages WHERE session_id = ? AND role = 'host' AND kind = 'opening'",
            (target,),
        ).fetchall()
        assert [row[0] for row in openings] == ([] if opening is None else [opening])
        pair = (chat.session(db, source.id), chat.session(db, target))
        for session in pair:
            prepared = turn_prepare.prepare_turn(
                db,
                session,
                turn_prepare.TurnPrompt(text, text),
                current_system=iq_chat.SYSTEM,
                current_base_bytes=current_base,
            )
            assert prepared.system_delta_bytes == system_delta
            assert session.context_bytes + prepared.prepared_bytes == fit_bytes
    for session in pair:
        path = f"/sessions/{session.id}"
        refused = _j(case, f"POST {path}/messages", {"rev": session.rev, "text": text + "x"}, 413)
        assert refused["error"] == "will_not_fit"
        rev = _j(case, f"GET {path}")["rev"]
        _j(case, f"POST {path}/messages", {"rev": rev, "text": text}, 202)


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ("disable", 401, "unauthorized"),
        ("demote", 403, "forbidden"),
        ("sign_out", 401, "unauthorized"),
    ],
)
def test_fork_rechecks_admin_after_body_read(
    enabled_case: Case, monkeypatch: pytest.MonkeyPatch, change: str, status: int, code: str
) -> None:
    case = enabled_case
    sid, mid, _ = _source(case)
    account, token = case.sessions["admin"]
    read = iq_chat._read_write_body

    def revoke_during_read(handler: Handler) -> bytes | None:
        body = read(handler)
        with closing(accounts.open_db(case.folder)) as db:
            if change == "disable":
                accounts.disable_account(db, account.id)
            elif change == "demote":
                accounts.set_profile_type(db, account.id, "analyst")
            else:
                sessions.end_session(db, token)
                enabled = accounts.account_by_id(db, account.id)
                assert enabled is not None and not enabled.disabled
        return body

    def forbidden_fork(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("fork must not run")

    monkeypatch.setattr(iq_chat, "_read_write_body", revoke_during_read)
    monkeypatch.setattr(forks, "fork", forbidden_fork)
    req = {"kind": "edit", "sourceMessageId": mid}
    assert _j(case, f"POST /sessions/{sid}/fork", req, status)["error"] == code


def test_pending_and_failed_forks_are_hidden_across_route_families(enabled_case: Case) -> None:
    case = enabled_case
    sid, mid, _ = _source(case)
    store = ChatStore(case.folder)
    owner = case.sessions["admin"][0].id
    with store.write() as db:
        targets = [
            chat.new_session(db, owner, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
            for _ in range(2)
        ]
        db.executemany(
            """INSERT INTO forks
               (source_session_id, target_session_id, owner_id, kind, source_message_id,
                source_label, state, created_at, updated_at)
               VALUES (?, ?, ?, 'edit', ?, 'public', 'pending', ?, ?)""",
            [(sid, target, owner, mid, NOW.isoformat(), NOW.isoformat()) for target in targets],
        )
        db.execute(
            "UPDATE forks SET state = 'failed', error_code = 'fork_failed' "
            "WHERE target_session_id = ?",
            (targets[1],),
        )

    read_paths = (
        "",
        "/events",
        "/tool-events",
        "/queries",
        "/drafts",
        "/queue",
        "/chains",
        "/run-drafts",
    )
    for target in targets:
        path = f"/sessions/{target}"
        for method, suffix, body, who in (
            ("GET", "", None, "admin2"),
            ("POST", "/read", b'{"reason":"Desk review"}', "admin"),
            ("POST", "/read", b'{"reason":"Desk review"}', "admin2"),
            ("POST", "/fork", b'{"kind":"edit","sourceMessageId":1}', "admin"),
            ("POST", "/queue", b'{"text":"Follow up"}', "admin"),
            ("PATCH", "", b'{"title":"Fork title"}', "admin"),
            ("POST", "/messages", b"{}", "admin"),
            ("POST", "/stop", b"{}", "admin"),
            ("POST", "/files", b"{}", "admin"),
            ("POST", "/continue", b"{}", "admin"),
            ("POST", "/chains/plan", b"{}", "admin"),
            ("POST", "/evidence-check", b"{}", "admin"),
        ):
            assert case.raw(method, path + suffix, body, who=who)[:2] == (404, _NOT_FOUND)
        for suffix in read_paths:
            assert case.raw("GET", path + suffix, who="admin")[:2] == (404, _NOT_FOUND)
    assert {r["id"] for r in _j(case, "GET /sessions")["sessions"]} == {sid}

    with store.write() as db:
        assert db.execute("SELECT COUNT(*) FROM admin_reads").fetchone()[0] == 0
        db.execute("UPDATE forks SET state = 'ready' WHERE target_session_id = ?", (targets[0],))
    ready = f"/sessions/{targets[0]}"
    assert {r["id"] for r in _j(case, "GET /sessions")["sessions"]} == {sid, targets[0]}
    for suffix in read_paths:
        _j(case, f"GET {ready}{suffix}")
    _j(case, f"PATCH {ready}", {"title": "Fork title"})
    audit = _j(case, f"POST {ready}/read", {"reason": "Desk review"}, who="admin2")
    assert set(audit) == {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
    plan = {"skills": ["earnings-refresh"], "topics": ["id:xp"], "mode": "auto"}
    evidence = _j(case, f"POST {ready}/evidence-check", {"issuerKey": "id:xp"})
    plan["readinessReceiptId"] = evidence["readinessReceiptId"]
    _j(case, f"POST {ready}/chains/plan", plan)
    assert _j(case, f"POST {ready}/stop", {}) == {"stopped": False}
    rev = _j(case, f"GET {ready}")["rev"]
    headers = _std_headers({"X-IQ-Rev": str(rev)})
    assert _upload(case.clients["admin"], targets[0], headers=headers)[0] == 201
    rev = _j(case, f"GET {ready}")["rev"]
    _j(case, f"POST {ready}/continue", {"rev": rev}, 201)
    _j(case, f"POST {ready}/queue", {"text": "First question"}, 201)
    _poll(case, ready, 2)


def test_offered_is_safe_without_the_fork_family() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        assert forks.is_offered(db, "0" * 32)
