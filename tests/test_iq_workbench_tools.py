"""W1c answer key for the host tool timeline and its owner-only delivery."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from threading import Event
from typing import Any

import pytest
import test_iq_chat_http_events as events_http
import test_iq_runner as base
import test_iq_runner_handler as tool_rig
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_events import _boot, _make_factory, _send, _wait_complete
from test_iq_chat_http_wiring import IQ, Case

from deploy_workflow.accounts import store as accounts
from deploy_workflow.iq import chat, install, runner, workbench_schema
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.chat_store import ChatStore
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_tools
from tests import test_iq_chat_http_sessions as sessions_http

make_rig = tool_rig.make_rig
events_service = events_http.events_service
session_service = sessions_http.session_service
MakeRig = Callable[..., base.Rig]
AT = "2026-12-17T10:00:00Z"
CALL_ID = "call-secret-999"
ARG_SECRET = "tool-argument £123"
OUTPUT_SECRET = "tool-result €456"
ERROR_SECRET = "tool-exception USD $789"
AUDIT_KEYS = {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
ITEM_KEYS = {"id", "messageId", "seqKey", "toolName", "phase", "outcome", "at"}


def _rows(store: ChatStore, sid: str) -> list[tuple[Any, ...]]:
    with store.read() as db:
        return [
            tuple(row)
            for row in db.execute(
                """SELECT id, session_id, message_id, seq_key, tool_name, phase, outcome, at
                   FROM tool_events WHERE session_id = ? ORDER BY id""",
                (sid,),
            )
        ]


def _seed_start(db: sqlite3.Connection, sid: str, mid: int, key: str) -> None:
    db.execute(
        """INSERT INTO tool_events (session_id, message_id, seq_key, tool_name, phase, at)
           VALUES (?, ?, ?, 'run_figures', 'start', ?)""",
        (sid, mid, key, AT),
    )


def _seed_tool_chat(db: sqlite3.Connection, sid: str, count: int) -> None:
    _, answer = chat.add_turn(
        db, chat.session(db, sid), text="Issuer", pins=(), raise_private=False, now=base.NOW
    )
    for i in range(count):
        _seed_start(db, sid, answer.id, f"{i:024x}")


def _assert_pairs(store: ChatStore, answer: chat.Message, outcomes: list[str]) -> None:
    rows = _rows(store, answer.session_id)
    assert len(rows) == 2 * len(outcomes)
    assert len({row[3] for row in rows}) == len(outcomes)
    for idx, outcome in enumerate(outcomes):
        start, end = rows[2 * idx : 2 * idx + 2]
        assert start[0] < end[0]
        assert start[1:5] == end[1:5]
        assert start[1:3] == (answer.session_id, answer.id)
        assert re.fullmatch(r"[0-9a-f]{24}", start[3])
        assert start[4:7] == ("find_issuer", "start", None)
        assert end[4:7] == ("find_issuer", "end", outcome)


@pytest.mark.parametrize("mode", ["refused", "capped", "legacy"])
def test_tool_end_states(make_rig: MakeRig, tmp_path: Path, mode: str) -> None:
    n_calls = 8 if mode == "capped" else 1
    args_seen: list[int] = []

    def run(args: Mapping[str, Any], _ctx: runner.ToolContext) -> Labelled:
        args_seen.append(args["n"])
        return Labelled(OUTPUT_SECRET, "private" if mode == "refused" else "public")

    calls = [scripted.Call(f"{CALL_ID}-{n}", "find_issuer", {"n": n}) for n in range(n_calls)]
    script = base.script(scripted.TurnStart("t1"), *calls, scripted.Idle())
    rig = make_rig({"Example question": script}, tools=(tool_rig._tool(run),))
    if mode != "legacy":
        install.ensure(tmp_path, workbench_schema.FAMILY)
    answer = rig.go()
    states = {"refused": "stopped", "capped": "capped", "legacy": "complete"}
    assert rig.wait(answer).state == states[mode]
    sdk_session = rig.clients[0].sessions[0]
    if mode == "refused":
        assert args_seen == [0] and sdk_session.answered == {}
        _assert_pairs(rig.store, answer, ["refused"])
    elif mode == "capped":
        assert args_seen == list(range(6))
        assert sdk_session.answered[f"{CALL_ID}-6"] == "last step: answer now"
        assert f"{CALL_ID}-7" not in sdk_session.answered
        _assert_pairs(rig.store, answer, ["ok"] * 6 + ["capped"])
    else:
        with rig.store.read() as db:
            assert not workbench_schema.has_workbench_tables(db)
        assert args_seen == [0] and sdk_session.answered == {f"{CALL_ID}-0": OUTPUT_SECRET}
        assert all(event.kind != "notice" for event in rig.events(answer))


@pytest.mark.parametrize("reason", ["stop", "death"])
def test_inflight_tool_is_paired_on_interruption(
    make_rig: MakeRig, tmp_path: Path, reason: str
) -> None:
    entered, release = Event(), Event()

    def blocked(_args: Mapping[str, Any], _ctx: runner.ToolContext) -> Labelled:
        entered.set()
        assert release.wait(base.WAIT)
        return Labelled(OUTPUT_SECRET, "public")

    script = base.script(
        scripted.TurnStart("t1"), scripted.Call(CALL_ID, "find_issuer", {}), scripted.Idle()
    )
    rig = make_rig({"Example question": script}, tools=(tool_rig._tool(blocked),))
    install.ensure(tmp_path, workbench_schema.FAMILY)
    answer = rig.go()
    try:
        assert entered.wait(base.WAIT)
        assert [row[5:7] for row in _rows(rig.store, answer.session_id)] == [("start", None)]
        if reason == "stop":
            assert rig.runner.stop(answer.session_id)
        else:
            rig.on_loop(rig.clients[0]._close)
        assert rig.wait(answer).state == {"stop": "stopped", "death": "interrupted"}[reason]
        _assert_pairs(rig.store, answer, ["interrupted"])
    finally:
        release.set()


@pytest.mark.parametrize(
    ("state", "stop", "offset"),
    [("sending", 1, 0), ("interrupted", 0, 0), ("complete", 0, 0), ("sending", 0, 1)],
)
def test_tool_start_rechecks_message_in_write_transaction(
    make_rig: MakeRig, tmp_path: Path, state: str, stop: int, offset: int
) -> None:
    rig = make_rig({})
    install.ensure(tmp_path, workbench_schema.FAMILY)
    answer = rig.ask()
    sid = answer.session_id
    live = rig.on_loop(lambda: rig.runner._acquire(answer.id))
    assert isinstance(live, runner._Live)
    with rig.store.write() as db:
        db.execute(
            "UPDATE messages SET state = ?, stop_requested = ?, generation = ? WHERE id = ?",
            (state, stop, live.generation + offset, answer.id),
        )
    seen = rig.waiters.generation(sid)
    assert rig.runner._start_tool_activity(live, "find_issuer") is False
    assert _rows(rig.store, sid) == []
    assert all(event.kind != "notice" for event in rig.events(answer))
    assert rig.waiters.generation(sid) == seen


@pytest.mark.parametrize(
    ("state_and_stop", "released", "outcome"),
    [
        (("sending", 1), True, "ok"),
        (("sending", 1), False, "interrupted"),
        (("complete", 0), False, "interrupted"),
    ],
)
def test_tool_finish_preserves_released_outcome(
    make_rig: MakeRig,
    tmp_path: Path,
    state_and_stop: tuple[str, int],
    released: bool,
    outcome: str,
) -> None:
    rig = make_rig({})
    install.ensure(tmp_path, workbench_schema.FAMILY)
    answer = rig.ask()
    live = rig.on_loop(lambda: rig.runner._acquire(answer.id))
    assert isinstance(live, runner._Live)
    activity = rig.runner._start_tool_activity(live, "find_issuer")
    assert isinstance(activity, tuple)
    with rig.store.write() as db:
        db.execute(
            "UPDATE messages SET state = ?, stop_requested = ? WHERE id = ?",
            (*state_and_stop, answer.id),
        )
    rig.runner._finish_tool_activity(activity, "ok", released=released)
    _assert_pairs(rig.store, answer, [outcome])


def test_terminal_and_startup_reconcile_orphaned_starts(make_rig: MakeRig, tmp_path: Path) -> None:
    rig = make_rig({})
    install.ensure(tmp_path, workbench_schema.FAMILY)
    terminal = rig.ask()
    saved, sending = rig.ask(), rig.ask()
    with rig.store.write() as db:
        generation = chat.acquire_generation(db, sending.id)
        assert generation is not None
        assert chat.begin_send(db, sending.id, generation, 8, now=base.NOW)
        for answer in (terminal, saved, sending):
            _seed_start(db, answer.session_id, answer.id, "saved-tool")
    sid = terminal.session_id
    rig.runner._last_act(terminal.id, sid, runner._End("stopped"))
    assert [row[5:7] for row in _rows(rig.store, sid)] == [
        ("start", None),
        ("end", "interrupted"),
    ]
    with rig.store.write() as db:
        _seed_start(db, sid, terminal.id, "late-orphan")
    generations = [rig.waiters.generation(m.session_id) for m in (terminal, saved, sending)]

    rig.runner.recover()
    assert [rig.message(m).state for m in (terminal, saved, sending)] == [
        "stopped",
        "failed",
        "interrupted",
    ]
    for answer, seen, pairs in zip((terminal, saved, sending), generations, (2, 1, 1), strict=True):
        rows = _rows(rig.store, answer.session_id)
        assert [row[5:7] for row in rows] == [("start", None), ("end", "interrupted")] * pairs
        notices = [e.body for e in rig.events(answer) if e.kind == "notice"]
        assert notices == ["tool_activity"] * pairs
        assert rig.waiters.generation(answer.session_id) == seen + 1
    activity = (sid, terminal.id, "late-orphan", "run_figures")
    rig.runner._finish_tool_activity(activity, "ok", released=True)
    assert rig.waiters.generation(sid) == generations[0] + 1
    rig.runner.recover()
    assert [len(_rows(rig.store, m.session_id)) for m in (terminal, saved, sending)] == [4, 2, 2]
    assert _rows(rig.store, sid)[-1][6] == "interrupted"


def _owner_get(case: Case, path: str) -> dict[str, Any]:
    status, body, raw = case.call("GET", path, who="admin")
    assert status == 200, raw
    return body


def test_live_notices_wake_after_commit_and_project_only_host_metadata(
    events_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    def run(args: Mapping[str, Any], _ctx: runner.ToolContext) -> Labelled:
        assert args["privateArg"] == ARG_SECRET
        if args.get("fail"):
            raise ValueError(ERROR_SECRET)
        return Labelled(OUTPUT_SECRET, "public")

    def tools(_deps: iq_tools.ToolDeps) -> tuple[runner.Tool, ...]:
        return (tool_rig._tool(run, name="run_findings"),)

    first = scripted.Call(CALL_ID, "run_findings", {"privateArg": ARG_SECRET})
    second = scripted.Call("call-two", "run_findings", first.arguments | {"fail": True})
    script = base.script(scripted.TurnStart("t1"), first, second, scripted.Idle())
    monkeypatch.setattr(iq_tools, "tools", tools)
    case, sid = _boot(events_service, factory=_make_factory({"Inspect issuer": script}))
    store, original_bump = ChatStore(case.folder), chat.Waiters.bump
    observed: list[tuple[str, str | None]] = []

    def observe_commit(waiters: chat.Waiters, session_id: str) -> None:
        if session_id == sid:
            rows = _rows(store, sid)
            if len(rows) > len(observed):
                observed.append(rows[-1][5:7])
        original_bump(waiters, session_id)

    monkeypatch.setattr(chat.Waiters, "bump", observe_commit)
    status, sent, raw = _send(case, sid, 1, "Inspect issuer")
    assert status == 202, raw
    detail = _wait_complete(case, sid)
    path = f"/sessions/{sid}"
    timeline = _owner_get(case, f"{path}/tool-events")
    items = timeline["toolEvents"]
    assert len(items) == 4 and timeline["lastId"] == items[-1]["id"] and not timeline["more"]
    assert detail["toolEvents"] == items
    assert [set(item) for item in items] == [ITEM_KEYS] * 4
    expected = [("start", None), ("end", "ok"), ("start", None), ("end", "failed")]
    assert [(item["phase"], item["outcome"]) for item in items] == expected == observed
    assert all(item["messageId"] == sent["messageId"] for item in items)
    assert all(item["toolName"] == "run_findings" for item in items)
    assert all(re.fullmatch(r"[0-9a-f]{24}", item["seqKey"]) for item in items)
    one, paired_one, two, paired_two = [item["seqKey"] for item in items]
    assert one == paired_one and two == paired_two and one != two
    events = _owner_get(case, f"{path}/events")
    notices = [(e["messageId"], e["body"]) for e in events["events"] if e["kind"] == "notice"]
    assert notices == [(sent["messageId"], "tool_activity")] * 4
    serialized = json.dumps([_rows(store, sid), events, timeline, detail], ensure_ascii=False)
    markers = ("call-two", "$", "£", "€", "USD")
    for secret in (ARG_SECRET, OUTPUT_SECRET, ERROR_SECRET, CALL_ID, *markers):
        assert secret not in serialized


def test_tool_cursor_is_bounded_and_session_snapshot_keeps_recent_rows(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    sid = sessions_http._create_session(case)["id"]
    other = sessions_http._create_session(case)["id"]
    with ChatStore(case.folder).write() as db:
        _seed_tool_chat(db, sid, 203)
        _seed_tool_chat(db, other, 1)
    path = f"/sessions/{sid}/tool-events"
    page = _owner_get(case, f"{path}?after=0&limit=2")
    second = _owner_get(case, f"{path}?after={page['lastId']}&limit=2")
    assert [item["id"] for item in page["toolEvents"] + second["toolEvents"]] == [1, 2, 3, 4]
    assert (page["lastId"], second["lastId"], page["more"], second["more"]) == (2, 4, True, True)
    default = _owner_get(case, path)
    assert (len(default["toolEvents"]), default["lastId"], default["more"]) == (200, 200, True)
    tail = _owner_get(case, f"{path}?after=201&limit=2")
    assert [item["id"] for item in tail["toolEvents"]] == [202, 203]
    assert (tail["lastId"], tail["more"]) == (203, False)
    snapshot = _owner_get(case, f"/sessions/{sid}")["toolEvents"]
    recent = _owner_get(case, f"{path}?after=200")["toolEvents"]
    assert snapshot == default["toolEvents"][3:] + recent
    assert _owner_get(case, f"{path}?after=9223372036854775807") == {
        "toolEvents": [],
        "lastId": 9223372036854775807,
        "more": False,
    }
    for query in (
        "after=-1",
        "after=9223372036854775808",
        "after=0&after=1",
        "limit=0",
        "limit=201",
        "limit=a",
        "limit=",
        "foo=1",
    ):
        status, body, _ = case.call("GET", f"{path}?{query}", who="admin")
        assert (status, body["error"]) == (400, "invalid_request")


def test_tool_events_are_owner_only_even_after_a_logged_admin_read(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    sid = sessions_http._create_session(case)["id"]
    with ChatStore(case.folder).write() as db:
        _seed_tool_chat(db, sid, 1)
    path = f"/sessions/{sid}/tool-events"
    unknown = f"/sessions/{sessions_http.UNKNOWN_HEX}/tool-events"
    assert _Client(case.server).raw("GET", IQ + path)[0] == 401
    assert case.raw("GET", path, who="disabled")[0] == 401
    absent = sessions_http._raw_404(case, "GET", unknown, None, who="admin")
    missing = sessions_http._raw_404(case, "GET", "/sessions//tool-events", None, who="admin")
    assert missing == absent
    for who in ("a", "reader"):
        assert sessions_http._raw_404(case, "GET", path, None, who=who) == absent
    status, body, _ = case.call("POST", f"/sessions/{sid}/read", {"reason": "Review"}, who="admin2")
    assert status == 200 and set(body) == AUDIT_KEYS
    status, body, _ = case.call("GET", path, who="admin2")
    assert (status, body["error"]) == (403, "forbidden")
    with closing(accounts.open_db(case.folder)) as db:
        accounts.set_profile_type(db, case.sessions["admin"][0].id, "analyst")
    assert sessions_http._raw_404(case, "GET", path, None, who="admin") == absent


def test_iq_off_refuses_tool_events(session_service: Callable[..., Case]) -> None:
    case = session_service(listen=False)
    with closing(sqlite3.connect(case.iq_path)) as db, db:
        db.execute("CREATE TABLE unrelated (id INTEGER)")
    case.iq_path.chmod(0o600)
    case.serve()
    path = f"/sessions/{sessions_http.UNKNOWN_HEX}/tool-events"
    status, body, _ = case.call("GET", path, who="admin")
    assert (status, body["error"]) == (409, "iq_unavailable")


def test_owner_can_read_tool_events_on_a_chat_only_store(
    session_service: Callable[..., Case],
) -> None:
    case = session_service()
    sid = sessions_http._create_session(case)["id"]
    with ChatStore(case.folder).write() as db:
        db.execute("DROP TABLE tool_events")
        db.execute("DROP TABLE turn_inputs")
        db.execute("DROP TABLE queue_pause")
        db.execute("DROP TABLE session_context_state")
        db.execute("DROP TABLE session_titles")
        assert not workbench_schema.has_workbench_tables(db)
    path = f"/sessions/{sid}"
    assert _owner_get(case, f"{path}/tool-events?after=23") == {
        "toolEvents": [],
        "lastId": 23,
        "more": False,
    }
    assert _owner_get(case, path)["toolEvents"] == []
