"""W1a answer key for the workbench schema and the owner session routes."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_sessions import IQ, UNKNOWN_HEX, _create_session, _raw_404
from test_iq_chat_http_sessions import session_service as session_service
from test_iq_chat_http_wiring import NOW, Case

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat, chat_schema, install, workbench_schema
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted

CHAT_SHA = "43f191e1924f3f861d062b73bc7839ea225aecbec69f5c795ac01396fdc0021d"
MODEL = "copilot-luna-xhigh"
AUDIT_KEYS = {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}


def test_workbench_is_additive_and_install_is_idempotent(tmp_path: Path) -> None:
    folder = tmp_path / "accounts"
    folder.mkdir(mode=0o700)
    iq_store.Store(folder)
    chats = ChatStore(folder)
    with chats.write() as db:
        sid = chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW).id
        assert not workbench_schema.has_workbench_tables(db)
        assert workbench_schema.get_title(db, sid) is None

    install.ensure(folder, workbench_schema.FAMILY)
    backup = folder / "iq.db.before-iq2workbench-1"
    with closing(sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)) as old:
        assert not workbench_schema.has_workbench_tables(old)
        assert old.execute("SELECT id FROM sessions").fetchone() == (sid,)
    with chats.write() as db:
        assert workbench_schema.has_workbench_tables(db)
        workbench_schema.set_title(db, sid, "First title", source="user", now=NOW)
    before = backup.stat()
    install.ensure(folder, workbench_schema.FAMILY)
    with ChatStore(folder).read() as db:
        assert workbench_schema.get_title(db, sid) == "First title"
        stored_hash = db.execute("SELECT value FROM meta WHERE key='chat_schema_sha256'").fetchone()
        assert stored_hash[0] == CHAT_SHA
    assert (backup.stat().st_ino, backup.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert chat_schema.DDL_SHA256 == CHAT_SHA


def test_workbench_history_is_append_only(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case)["id"]
    at = NOW.isoformat()
    with ChatStore(case.folder).write() as db:
        analyst, answer = chat.add_turn(
            db, chat.session(db, sid), text="Question", pins=(), raise_private=False, now=NOW
        )
        prepared = "INSERT INTO turn_inputs VALUES (?, '[]', NULL, '[]', 'Question', 8, 0, ?)"
        db.execute(prepared, (answer.id, at))
        with pytest.raises(sqlite3.IntegrityError, match="row already exists"):
            db.execute(prepared.replace("INSERT", "INSERT OR REPLACE"), (answer.id, at))
        workbench_schema.set_title(db, sid, "Covenants", source="auto", now=NOW)
        db.execute(
            "INSERT INTO session_context_state VALUES (?, ?, 148, 0, ?)", (sid, "a" * 64, at)
        )
        db.execute("INSERT INTO queue_pause VALUES (?, 1, 'stopped', ?)", (sid, at))
        _assert_tool_pairs(db, (sid, analyst.id, answer.id), at)
        for statement in (
            "UPDATE turn_inputs SET model_prompt='Changed'",
            "UPDATE tool_events SET outcome='failed' WHERE phase='end'",
            "DELETE FROM turn_inputs",
            "DELETE FROM tool_events",
            "DELETE FROM session_titles",
            "DELETE FROM session_context_state",
            "DELETE FROM queue_pause",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="refused"):
                db.execute(statement)


def _assert_tool_pairs(db: sqlite3.Connection, ids: tuple[str, int, int], at: str) -> None:
    sid, analyst, answer = ids
    insert = (
        "INSERT INTO tool_events (session_id,message_id,seq_key,tool_name,phase,outcome,at) "
        "VALUES (?,?,?,?,?,?,?)"
    )
    db.execute(insert, (sid, answer, "one", "run_figures", "start", None, at))
    for message, key, tool, outcome in (
        (answer, "one", "run_figures", None),
        (analyst, "one", "run_figures", "ok"),
        (answer, "one", "run_findings", "ok"),
        (answer, "missing", "run_figures", "ok"),
    ):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, (sid, message, key, tool, "end", outcome, at))
    db.execute(insert, (sid, answer, "one", "run_figures", "end", "ok", at))
    with pytest.raises(sqlite3.IntegrityError, match="row already exists"):
        db.execute(
            insert.replace("INSERT", "INSERT OR REPLACE"),
            (sid, answer, "one", "run_figures", "end", "failed", at),
        )
    rows = db.execute("SELECT phase, outcome FROM tool_events ORDER BY id")
    assert [tuple(row) for row in rows] == [("start", None), ("end", "ok")]


def test_owner_title_and_capabilities_stay_out_of_admin_audit(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    sid = _create_session(case)["id"]
    path = f"/sessions/{sid}"
    title = "TDG covenant review"
    status, payload, patch = case.call("PATCH", path, {"title": f"  {title}  "}, who="admin")
    assert (status, payload) == (200, {"id": sid, "title": title})
    status, detail, owner = case.call("GET", path, who="admin")
    assert status == 200 and detail["title"] == title
    assert detail["capabilities"] == {"fork": False, "memory": True, "queue": True}
    stale, conflict, _ = case.call(
        "POST", f"{path}/messages", {"rev": 0, "text": "Question"}, who="admin"
    )
    assert (stale, conflict["error"], conflict["current"]) == (409, "revision_conflict", detail)
    status, listing, listed = case.call("GET", "/sessions", who="admin")
    assert status == 200 and listing["sessions"][0]["title"] == title
    status, audit, audited = case.call("POST", f"{path}/read", {"reason": "Review"}, who="admin2")
    assert status == 200 and set(audit) == AUDIT_KEYS
    assert title not in audited
    for raw in (patch, owner, listed, audited):
        assert not any(currency in raw for currency in ("$", "£", "€", "USD"))


def test_rename_validation_and_session_state(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case)["id"]
    path = f"/sessions/{sid}"
    invalid = (None, 42, "", "   ", "a" * 121, "a\n", "\ra", "\ta", "a\x00", "a\u202e", "\ud800")
    for body in ({"title": value} for value in invalid):
        status, payload, _ = case.call("PATCH", path, body, who="admin")
        assert (status, payload["error"]) == (400, "invalid_request")
    for extra in ({}, {"title": "Valid", "source": "auto"}, ["Title"]):
        status, payload, _ = case.call("PATCH", path, extra, who="admin")
        assert (status, payload["error"]) == (400, "invalid_request")
    title = "é" * 120
    assert case.call("PATCH", path, {"title": title}, who="admin")[:2] == (
        200,
        {"id": sid, "title": title},
    )
    with ChatStore(case.folder).write() as db:
        chat.archive(db, sid)
    status, payload, _ = case.call("PATCH", path, {"title": "After archive"}, who="admin")
    assert (status, payload["error"]) == (409, "session_closed")


def test_rename_authorization(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case, who="demoted")["id"]
    path, body = f"/sessions/{sid}", {"title": "Covenants"}
    assert _Client(case.server).send("PATCH", IQ + path, body)[0] == 401
    assert case.call("PATCH", path, body, who="disabled")[0] == 401
    status, payload, _ = case.call("PATCH", path, body, who="admin2")
    assert (status, payload["error"]) == (403, "forbidden")
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, case.sessions["demoted"][0].id, "analyst")
    missing = _raw_404(case, "PATCH", f"/sessions/{UNKNOWN_HEX}", body, who="admin")
    for who in ("a", "reader", "demoted"):
        assert _raw_404(case, "PATCH", path, body, who=who) == missing
    off = session_service(listen=False)
    with closing(sqlite3.connect(off.iq_path)) as db, db:
        db.execute("CREATE TABLE unrecognized (id INTEGER)")
    off.iq_path.chmod(0o600)
    off.serve()
    status, payload, _ = off.call("PATCH", path, body, who="admin")
    assert (status, payload["error"]) == (409, "iq_unavailable")


def test_sidebar_activity_and_offered_forks(session_service: Callable[..., Case]) -> None:
    case = session_service()
    owner = case.sessions["admin"][0].id
    later = NOW + timedelta(days=1)
    last = later + timedelta(days=1)
    with ChatStore(case.folder).write() as db:
        recent = chat.new_session(db, owner, MODEL, context_bytes=0, now=NOW)
        ready = _new_fork(db, recent, later, "ready")
        _new_fork(db, recent, later, "pending")
        _new_fork(db, recent, later, "failed")
        _, answer = chat.add_turn(
            db, recent, text="Question", pins=(), raise_private=False, now=later
        )
        db.execute(
            "UPDATE messages SET body=? WHERE id=?", ("Key\n\t finding " + "x" * 130, answer.id)
        )
        db.execute(
            "INSERT INTO messages (session_id, seq, role, kind, body, state, created_at) "
            "VALUES (?, 3, 'host', 'opening', 'Internal opening', 'complete', ?)",
            (recent.id, last.isoformat()),
        )
    status, result, _ = case.call("GET", "/sessions", who="admin")
    assert status == 200
    listed, fork = result["sessions"]
    assert listed == {
        "id": recent.id,
        "label": "public",
        "state": "open",
        "rev": 2,
        "createdAt": NOW.isoformat(),
        "updatedAt": last.isoformat(),
        "title": None,
        "preview": "Key finding " + "x" * 108,
        "messageCount": 2,
    }
    assert fork["id"] == ready and fork["updatedAt"] == later.isoformat()
    assert fork["preview"] is None and fork["title"] is None and fork["messageCount"] == 0


def _new_fork(db: sqlite3.Connection, source: chat.Session, at: datetime, state: str) -> str:
    target = chat.new_session(
        db, source.owner_id, MODEL, context_bytes=0, source_id=source.id, now=at
    )
    db.execute(
        "INSERT INTO forks (source_session_id, target_session_id, owner_id, kind, source_label, "
        "state, created_at, updated_at) VALUES (?, ?, ?, 'branch', 'public', 'pending', ?, ?)",
        (source.id, target.id, source.owner_id, at.isoformat(), at.isoformat()),
    )
    if state != "pending":
        error = "fork_failed" if state == "failed" else None
        db.execute(
            "UPDATE forks SET state=?, error_code=? WHERE target_session_id=?",
            (state, error, target.id),
        )
    return target.id


def test_first_sent_question_creates_a_durable_title(session_service: Callable[..., Case]) -> None:
    question = "Review\n   maturities " + "x" * 80
    script = scripted.Script(
        [scripted.Delta("Done"), scripted.Charge("r1", 1_000_000_000), scripted.Idle()]
    )
    case = session_service(scripts={question: script})
    owner = case.sessions["admin"][0].id
    sid = _create_session(case)["id"]
    path = f"/sessions/{sid}"
    with ChatStore(case.folder).write() as db:
        Spend().set_budget(db, owner, Decimal("1000"), MODEL, actor_id=owner, now=datetime.now(UTC))
    response = case.call("POST", f"{path}/messages", {"rev": 1, "text": question}, who="admin")
    assert response[0] == 202
    title = "Review maturities " + "x" * 62
    assert case.call("GET", path, who="admin")[1]["title"] == title
    with ChatStore(case.folder).write() as db:
        workbench_schema.set_title(db, sid, "Dupe", source="auto", now=NOW)
        assert workbench_schema.get_title(db, sid) == title
        workbench_schema.set_title(db, sid, "Manual", source="user", now=NOW)
        workbench_schema.set_title(db, sid, "Dupe", source="auto", now=NOW)
        assert workbench_schema.get_title(db, sid) == "Manual"
