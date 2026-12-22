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
from test_iq_chat_http_settle import _walk_no_spending_dollars
from test_iq_chat_http_wiring import NOW, Case

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat, chat_schema, install, workbench_schema
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from tests import test_iq_chat_http_sessions as _http_sessions
from tests.test_iq_chat_http_sessions import IQ, UNKNOWN_HEX, _create_session, _raw_404

session_service = _http_sessions.session_service
CHAT_SHA = "ff118d2715b25c229a4202f49efc71c3a8d949b428e70a4e1683fd3bc00e829b"
_LEGACY_SYSTEM = (
    "You are IQ, a credit research assistant. Answer clearly from the supplied "
    "evidence and tools, citing sources, runs, and as-of dates when used."
)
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
        workbench_schema.set_title(db, sid, "First title", source="user", now=NOW)
    before = backup.stat()
    install.ensure(folder, workbench_schema.FAMILY)
    with ChatStore(folder).read() as db:
        assert workbench_schema.get_title(db, sid) == "First title"
        stored_hash = db.execute("SELECT value FROM meta WHERE key='chat_schema_sha256'").fetchone()
        assert stored_hash[0] == CHAT_SHA
    assert (backup.stat().st_ino, backup.stat().st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert chat_schema.DDL_SHA256 == CHAT_SHA
    assert workbench_schema.LEGACY_SYSTEM_BYTES == len(_LEGACY_SYSTEM.encode("utf-8")) == 142


def test_workbench_history_is_append_only(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid, other = _create_session(case)["id"], _create_session(case)["id"]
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
        _assert_workbench_guards(db, (sid, other, analyst.id, answer.id), at)
        db.execute(
            "INSERT INTO session_context_state VALUES (?, ?, 142, 0, ?)", (sid, "a" * 64, at)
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


def _assert_workbench_guards(
    db: sqlite3.Connection, ids: tuple[str, str, int, int], at: str
) -> None:
    sid, other, analyst, answer = ids
    insert = "INSERT INTO tool_events VALUES (?, ?, ?, ?, ?, 'start', NULL, ?)"
    for event in (
        (1, other, answer, "one", "run_figures"),
        (1, sid, analyst, "one", "run_figures"),
        (0, sid, answer, "one", "run_figures"),
        (-1, sid, answer, "one", "run_figures"),
        (1, sid, answer, " \t", "run_figures"),
        (1, sid, answer, "one", " "),
    ):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(insert, (*event, at))
    with pytest.raises(sqlite3.IntegrityError, match="assistant message required"):
        db.execute(
            "INSERT INTO turn_inputs VALUES (?, '[]', NULL, '[]', 'Question', 8, 0, ?)",
            (analyst, at),
        )
    workbench_schema.set_title(db, sid, "Manual", source="user", now=NOW)
    for statement, params in (
        ("UPDATE session_titles SET source='auto' WHERE session_id=?", (sid,)),
        ("UPDATE session_titles SET session_id=?", (other,)),
        ("INSERT OR REPLACE INTO session_titles VALUES (?, 'Auto', 'auto', ?)", (sid, at)),
        ("INSERT INTO queue_pause VALUES (?, 0, 'stopped', ?)", (sid, at)),
    ):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(statement, params)
    for base, framing in ((-1, 0), (0, -1)):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO session_context_state VALUES (?, ?, ?, ?, ?)",
                (sid, "a" * 64, base, framing, at),
            )


def _assert_tool_pairs(db: sqlite3.Connection, ids: tuple[str, int, int], at: str) -> None:
    sid, analyst, answer = ids
    insert = "INSERT INTO tool_events VALUES (NULL, ?, ?, ?, ?, ?, ?, ?)"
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
    assert set(detail) == AUDIT_KEYS | {"adminReads", "title", "capabilities"}
    assert detail["capabilities"] == {"fork": False, "memory": True, "queue": True}
    stale, conflict, _ = case.call(
        "POST", f"{path}/messages", {"rev": 0, "text": "Question"}, who="admin"
    )
    assert (stale, conflict["error"], conflict["current"]) == (409, "revision_conflict", detail)
    status, listing, listed = case.call("GET", "/sessions", who="admin")
    assert status == 200 and listing["sessions"][0]["title"] == title
    status, audit, audited = case.call("POST", f"{path}/read", {"reason": "Review"}, who="admin2")
    assert status == 200 and set(audit) == AUDIT_KEYS
    for raw in (patch, owner, listed, audited):
        assert not any(currency in raw for currency in ("$", "£", "€", "USD"))


def test_rename_validation_and_session_state(session_service: Callable[..., Case]) -> None:
    case = session_service()
    sid = _create_session(case)["id"]
    path = f"/sessions/{sid}"
    invalid = (None, 42, "", "   ", "a" * 121, "a\n", "\ra", "\ta", "a\x00", "a\u202e", "\ud800")
    for body in ({"title": value} for value in (*invalid, "a\u2028b", "a\u2029b")):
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
    assert case.raw("PATCH", path, b"{", who="admin2")[0] == 403
    assert case.raw("PATCH", path, b"{", who="a")[0] == 404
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


def test_rename_without_workbench_family(
    session_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    ensure = install.ensure

    def install_without_workbench(
        folder: Path, family: install.Family, *, copy: Callable[[Path], Path] | None = None
    ) -> None:
        if family != workbench_schema.FAMILY:
            ensure(folder, family, copy=copy)

    monkeypatch.setattr(install, "ensure", install_without_workbench)
    case = session_service()
    sid = _create_session(case)["id"]
    code, payload, _ = case.call("PATCH", f"/sessions/{sid}", {"title": "Manual"}, who="admin")
    assert (code, payload["error"]) == (409, "iq_unavailable")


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
            "UPDATE messages SET body=?, state='complete' WHERE id=?",
            ("Key\n\t finding " + "x" * 130, answer.id),
        )
        chat.refuse_turn(
            db, chat.session(db, recent.id), text="Follow up", cause="monthly budget", now=later
        )
        chat.add_turn(
            db, chat.session(db, ready), text="Another Q", pins=(), raise_private=False, now=later
        )
        db.execute(
            "INSERT INTO messages (session_id, seq, role, kind, body, state, created_at) "
            "VALUES (?, 5, 'host', 'opening', 'Internal opening', 'complete', ?)",
            (recent.id, last.isoformat()),
        )
    status, result, _ = case.call("GET", "/sessions", who="admin")
    assert status == 200
    listed, fork = result["sessions"]
    assert listed == {
        "id": recent.id,
        "label": "public",
        "state": "open",
        "rev": 3,
        "createdAt": NOW.isoformat(),
        "updatedAt": last.isoformat(),
        "title": None,
        "preview": "Key finding " + "x" * 108,
        "messageCount": 4,
    }
    assert fork["id"] == ready and fork["updatedAt"] == later.isoformat()
    assert fork["preview"] == "Another Q" and fork["title"] is None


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


@pytest.mark.parametrize("mode", ["first", "older", "renamed"])
def test_first_sent_question_titles(session_service: Callable[..., Case], mode: str) -> None:
    question = "Compare $310m cash vs USD 1,250m debt."
    script = scripted.Script(
        [scripted.Delta(question), scripted.Charge("r1", 1_000_000_000), scripted.Idle()]
    )
    case = session_service(scripts={question: script})
    owner = case.sessions["admin"][0].id
    sid = _create_session(case)["id"]
    path = f"/sessions/{sid}"
    if mode != "renamed":
        status, refusal, _ = case.call(
            "POST", f"{path}/messages", {"rev": 1, "text": "Refused"}, who="admin"
        )
        assert (status, refusal["error"]) == (402, "stopped")
        item = case.call("GET", "/sessions", who="admin")[1]["sessions"][0]
        assert (item["title"], item["preview"]) == (None, None)
    titles = {"first": question, "older": "Review maturities " + "x" * 62, "renamed": "Manual"}
    if mode == "renamed":
        assert case.call("PATCH", path, {"title": "Manual"}, who="admin")[0] == 200
    with ChatStore(case.folder).write() as db:
        if mode == "older":
            prior = "Review\n   maturities " + "x" * 80
            _, answer = chat.add_turn(
                db, chat.session(db, sid), text=prior, pins=(), raise_private=False, now=NOW
            )
            db.execute("UPDATE messages SET state='complete' WHERE id=?", (answer.id,))
        rev = chat.session(db, sid).rev
        Spend().set_budget(db, owner, Decimal(1000), MODEL, actor_id=owner, now=datetime.now(UTC))
    code, _, _ = case.call("POST", f"{path}/messages", {"rev": rev, "text": question}, who="admin")
    assert code == 202
    detail = case.call("GET", path, who="admin")[1]
    item = case.call("GET", "/sessions", who="admin")[1]["sessions"][0]
    assert detail["title"] == item["title"] == titles[mode]
    assert item["preview"] == question
    _walk_no_spending_dollars([detail, item])
    for key in ("title", "preview"):
        with pytest.raises(AssertionError):
            _walk_no_spending_dollars(item | {key: "$16.00"})
        with pytest.raises(AssertionError):
            _walk_no_spending_dollars(item | {key: {"price": "sanitized"}})
