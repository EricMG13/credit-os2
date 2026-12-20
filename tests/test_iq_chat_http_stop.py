"""Task 33 acceptance examples: POST /sessions/<id>/stop and GET /picker."""

from __future__ import annotations

import copy
import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from test_iq_chat_http_wiring import Case

from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds
from deploy_workflow.iq import runtime as iq_runtime
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from proof import iq_scripted_runtime as scripted
from proof import iq_seed
from react_frontend import iq_tools

LUNA = "copilot-luna-xhigh"
NANO_ONE = 100_000_000_000


def _make_factory(
    scripts: dict[str, scripted.Script] | None = None,
    *,
    clients: list[scripted.ScriptedClient] | None = None,
    create_barrier: dict[str, str] | None = None,
) -> iq_runtime.ClientFactory:
    chosen = scripts or {}
    inner = scripted.factory(
        lambda text: chosen.get(text, scripted.Script([])), create_barrier=create_barrier
    )

    def make(request: iq_runtime.ClientRequest) -> iq_runtime.IqClient:
        client = inner(request)
        if clients is not None:
            clients.append(client)
        return client

    return make


@pytest.fixture
def stop_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Case]]:
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text(
        '<html><head><meta http-equiv="Content-Security-Policy" '
        "content=\"connect-src 'none'\"></head><body></body></html>",
        encoding="utf-8",
    )
    with ExitStack() as cleanup:

        def start(
            *,
            listen: bool = True,
            publish: bool = True,
            iq_client_factory: iq_runtime.ClientFactory | None = None,
        ) -> Case:
            monkeypatch.setattr(holds, "worst_case_call", lambda _model: Decimal("1.00"))
            temp_dir = None if os.name == "nt" else "/tmp"
            base = cleanup.enter_context(TemporaryDirectory(dir=temp_dir))
            folder = tmp_path / f"accounts-{Path(base).name}"
            case = Case(Layout(Path(base)), folder, web, cleanup.enter_context(ExitStack()))
            if publish:
                iq_seed.publish(case.layout, "base")
            if listen:
                case.serve(iq_client_factory=iq_client_factory or _make_factory())
            return case

        yield start


def _seed_budget(case: Case, limit: Decimal = Decimal("100.00")) -> None:
    now, admin_id = datetime.now(UTC), case.sessions["admin"][0].id
    iq_store.Store(case.folder)
    spend = Spend(call=lambda _model: Decimal("1.00"))
    with ChatStore(case.folder).write() as db:
        spend.set_budget(db, admin_id, limit, LUNA, actor_id=admin_id, now=now)


def _boot(
    stop_service: Callable[..., Case],
    *,
    factory: iq_runtime.ClientFactory | None = None,
    limit: Decimal = Decimal("100.00"),
) -> tuple[Case, str]:
    case = stop_service(listen=False)
    _seed_budget(case, limit=limit)
    case.serve(iq_client_factory=factory or _make_factory())
    st, payload, raw = case.call("POST", "/sessions", {}, who="admin")
    assert st == 201, raw
    return case, str(payload["id"])


def _send(
    case: Case, sid: str, rev: int, text: str, **extra: Any
) -> tuple[int, dict[str, Any], str]:
    body = {"rev": rev, "text": text, **extra}
    return case.call("POST", f"/sessions/{sid}/messages", body, who="admin")


def _wait_complete(case: Case, sid: str) -> dict[str, Any]:
    for _ in range(250):
        st, payload, raw = case.call("GET", f"/sessions/{sid}", who="admin")
        assert st == 200, raw
        if payload["messages"] and all(m["state"] not in chat.RUNNING for m in payload["messages"]):
            return payload
        time.sleep(0.02)
    raise AssertionError("message did not finish in time")


def _wait_until(predicate: Callable[[], bool]) -> None:
    for _ in range(250):
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("condition did not hold in time")


def _session_counts(case: Case, sid: str) -> tuple[int, int, int]:
    with ChatStore(case.folder).read() as db:
        msgs = db.execute("SELECT count(*) FROM messages WHERE session_id = ?", (sid,)).fetchone()
        hds = db.execute(
            "SELECT count(*) FROM holds WHERE message_id IN "
            "(SELECT id FROM messages WHERE session_id = ?)",
            (sid,),
        ).fetchone()
        evts = db.execute("SELECT count(*) FROM events WHERE session_id = ?", (sid,)).fetchone()
        return int(msgs[0]), int(hds[0]), int(evts[0])


def test_a_second_message_while_an_answer_runs(stop_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [
        scripted.Delta("Partial "),
        scripted.Barrier("hold-open"),
        scripted.Idle(),
    ]
    factory = _make_factory({"First": scripted.Script(steps)}, clients=clients)
    case, sid = _boot(stop_service, factory=factory)

    try:
        assert _send(case, sid, 1, "First")[0] == 202
        _wait_until(lambda: bool(clients and clients[0].sessions and clients[0].sessions[0].sent))
        before = _session_counts(case, sid)

        st2, err, raw2 = _send(case, sid, 2, "Second")
        assert st2 == 409 and err == {
            "error": "answer_running",
            "message": "An answer is running. Stop it to send another.",
        }, raw2
        assert _session_counts(case, sid) == before

        stop_ep = f"/sessions/{sid}/stop"
        stop_st, stop_payload, stop_raw = case.call("POST", stop_ep, {}, who="admin")
        assert stop_st == 200 and stop_payload == {"stopped": True}, stop_raw
        done = _wait_complete(case, sid)
        assert done["messages"][1]["state"] == "stopped"
    finally:
        if clients:
            clients[0].release("hold-open")


def test_stop_before_the_first_authorisation(stop_service: Callable[..., Case]) -> None:
    clients: list[scripted.ScriptedClient] = []
    scripts = {
        "First": scripted.Script([scripted.Delta("Never sent"), scripted.Idle()]),
        "After": scripted.Script(
            [scripted.Delta("Fresh"), scripted.Charge("r2", NANO_ONE), scripted.Idle()]
        ),
    }
    factory = _make_factory(scripts, clients=clients, create_barrier={"s1": "open-s1"})
    case, sid = _boot(stop_service, factory=factory)

    try:
        before_st, before_session, _ = case.call("GET", f"/sessions/{sid}", who="admin")
        assert before_st == 200
        before_percent = before_session["budget"]["percent"]

        assert _send(case, sid, 1, "First")[0] == 202
        _wait_until(lambda: bool(clients and clients[0].created >= 1))

        stop_ep = f"/sessions/{sid}/stop"
        stop_st, stop_payload, stop_raw = case.call("POST", stop_ep, {}, who="admin")
        assert stop_st == 200 and stop_payload == {"stopped": True}, stop_raw
        before_counts = _session_counts(case, sid)

        with ChatStore(case.folder).read() as db:
            msgs = chat.transcript(db, sid)
            assert msgs[1].state == "saved" and msgs[1].stop_requested is True

        st2, err, raw2 = _send(case, sid, 2, "Second")
        assert st2 == 409 and err["error"] == "answer_running", raw2
        assert _session_counts(case, sid) == before_counts
    finally:
        if clients:
            clients[0].release("open-s1")

    done = _wait_complete(case, sid)
    assert clients[0].sessions[0].sent == []
    assert done["messages"][1]["state"] == "stopped"
    assert done["budget"]["percent"] == before_percent
    with ChatStore(case.folder).read() as db:
        hold_state = db.execute(
            "SELECT state FROM holds WHERE message_id = ?", (done["messages"][1]["id"],)
        ).fetchone()
    assert hold_state is not None and hold_state["state"] == "released"

    st3, rep3, raw3 = _send(case, sid, done["rev"], "After")
    assert st3 == 202 and rep3["rev"] == done["rev"] + 1, raw3
    final_done = _wait_complete(case, sid)
    assert final_done["messages"][-1]["state"] == "complete"
    assert final_done["messages"][-1]["body"] == "Fresh"


def test_stop_with_no_answer_running(stop_service: Callable[..., Case]) -> None:
    done_script = scripted.Script(
        [scripted.Delta("Ok"), scripted.Charge("r1", NANO_ONE), scripted.Idle()]
    )
    case, sid = _boot(stop_service, factory=_make_factory({"Done": done_script}))

    st1, payload1, raw1 = case.call("POST", f"/sessions/{sid}/stop", {}, who="admin")
    assert st1 == 200 and payload1 == {"stopped": False}, raw1

    assert _send(case, sid, 1, "Done")[0] == 202
    _wait_complete(case, sid)
    st2, payload2, raw2 = case.call("POST", f"/sessions/{sid}/stop", {}, who="admin")
    assert st2 == 200 and payload2 == {"stopped": False}, raw2


def test_stop_while_a_tool_result_is_pending(
    stop_service: Callable[..., Case], monkeypatch: pytest.MonkeyPatch
) -> None:
    clients: list[scripted.ScriptedClient] = []
    steps: list[scripted.Step] = [
        scripted.TurnStart("t1"),
        scripted.Call("c1", "find_issuer", {}),
        scripted.Charge("r1", NANO_ONE),
        scripted.Idle(),
    ]
    factory = _make_factory({"Tool stop": scripted.Script(steps)}, clients=clients)
    case, sid = _boot(stop_service, factory=factory)

    entered, release = threading.Event(), threading.Event()
    original_find = iq_tools._find_issuer_run

    def blocked_find(*args: Any, **kwargs: Any) -> Any:
        entered.set()
        assert release.wait(timeout=10.0)
        return original_find(*args, **kwargs)

    monkeypatch.setattr(iq_tools, "_find_issuer_run", blocked_find)
    try:
        assert _send(case, sid, 1, "Tool stop")[0] == 202
        assert entered.wait(timeout=5.0)
        assert not release.is_set()
        st, payload, raw = case.call("POST", f"/sessions/{sid}/stop", {}, who="admin")
        assert st == 200 and payload == {"stopped": True}, raw
        assert not release.is_set()
    finally:
        release.set()

    done = _wait_complete(case, sid)
    assert done["messages"][1]["state"] == "stopped"
    assert clients[0].sessions[0].answered == {}


def _seed_21_issuers(layout: Layout) -> None:
    base_run = iq_seed.runs("base")[0]
    with closing(library_store.open_db(layout.engine / "library")) as db:
        runs = []
        for idx in range(21):
            row = copy.deepcopy(base_run.row)
            folder = f"X{idx:02d}"
            row["folder"] = row["run_key"] = row["run_id"] = folder
            row["issuer_key"] = f"id:x{idx:02d}"
            row["issuer_id"] = f"X{idx:02d}"
            row["issuer_name"] = row["recorded_name"] = f"Alpha {idx:02d}"
            row["latest"] = 1
            payload = copy.deepcopy(base_run.payload)
            payload["run"]["folder"] = folder
            payload["catalogue"]["id"] = folder
            runs.append(library_store.RunWrite(row, payload))
        meta = library_store.read_meta(db)
        library_store.rebuild_atomic(db, runs=tuple(runs), meta_updates=meta)


def test_picker_lists_admitted_issuers_only(stop_service: Callable[..., Case]) -> None:
    case = stop_service(listen=False, publish=False)
    iq_seed.publish(case.layout, "g-named")
    case.serve()

    note = case.clients["admin"].send(
        "POST",
        "/connected/iq/inputs",
        {"run": "G0", "kind": "note", "text": "Unmatched note", "publicConfirmed": True},
    )
    assert note[0] == 201
    iq_seed.publish(case.layout, "base")

    unmatched_st, unmatched_body, _ = case.clients["admin"].send("GET", "/connected/iq/unmatched")
    assert unmatched_st == 200
    assert [t["key"] for t in unmatched_body["topics"]] == ["name:Example G"]

    st, payload, raw = case.call("GET", "/picker", who="admin")
    assert st == 200 and set(payload) == {"issuers"}, raw
    expected = [
        {"key": "id:xn", "name": "Example N", "asOf": "2025-09-30"},
        {"key": "id:xp", "name": "Example P", "asOf": "2025-09-30"},
        {"key": "id:xq", "name": "Example Q", "asOf": "2025-09-30"},
        {"key": "id:xu", "name": "Example U", "asOf": "2025-09-30"},
    ]
    assert payload["issuers"] == expected
    assert all(set(item) == {"key", "name", "asOf"} for item in payload["issuers"])

    q_st, q_payload, _ = case.call("GET", "/picker?q=q", who="admin")
    assert q_st == 200 and q_payload["issuers"] == [expected[2]]
    u_st, u_payload, _ = case.call("GET", "/picker?q=Example%20U", who="admin")
    assert u_st == 200 and u_payload["issuers"] == [expected[3]]
    assert case.call("GET", "/picker?q=Example%20G", who="admin")[:2] == (200, {"issuers": []})

    iq_seed.hide(case.layout, "U1")
    hidden_st, hidden_payload, _ = case.call("GET", "/picker", who="admin")
    assert hidden_st == 200 and hidden_payload["issuers"] == expected[:3]

    for who in ("a", "reader"):
        for_st, for_payload, _ = case.call("GET", "/picker", who=who)
        assert for_st == 403 and for_payload["error"] == "forbidden"

    _seed_21_issuers(case.layout)
    cap_st, cap_payload, _ = case.call("GET", "/picker", who="admin")
    assert cap_st == 200 and len(cap_payload["issuers"]) == 20

    no_lib = stop_service(publish=False)
    lib_st, lib_payload, _ = no_lib.call("GET", "/picker", who="admin")
    assert lib_st == 409 and lib_payload["error"] == "library_unavailable"


def _assert_no_canary(
    canaries: tuple[str, ...],
    replies: list[tuple[int, dict[str, Any], str]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    log_text = caplog.text
    for canary in canaries:
        assert canary not in log_text
    for status, payload, raw in replies:
        if status < 400:
            continue
        if payload.get("error") == "revision_conflict" and "current" in payload:
            without_current = {k: v for k, v in payload.items() if k != "current"}
            stripped = str(without_current)
            for canary in canaries:
                assert canary not in stripped
        else:
            for canary in canaries:
                assert canary not in raw


def test_chat_text_is_in_no_log_and_no_error_reply(
    stop_service: Callable[..., Case],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    user_canary = "CANARY_USER_PROMPT_9f3a"
    answer_canary = "CANARY_MODEL_ANSWER_7b2c"
    reason_canary = "CANARY_ADMIN_REASON_4e1d"
    runtime_canary = "CANARY_RUNTIME_ERROR_8c5f"
    picker_canary = "CANARY_PICKER_QUERY_2d4e"
    canaries = (user_canary, answer_canary, reason_canary, runtime_canary, picker_canary)

    scripts = {
        user_canary: scripted.Script(
            [scripted.Delta(answer_canary), scripted.Charge("r1", NANO_ONE), scripted.Idle()]
        ),
        "FailMsg": scripted.Script([scripted.Fail("provider_err", runtime_canary)]),
    }
    case, sid = _boot(stop_service, factory=_make_factory(scripts=scripts))
    replies: list[tuple[int, dict[str, Any], str]] = []

    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        replies.append(case.call("GET", "/sessions", who="admin"))
        replies.append(case.call("GET", f"/sessions/{sid}", who="admin"))
        replies.append(case.call("GET", f"/picker?q={picker_canary}", who="admin"))
        replies.append(_send(case, sid, 1, user_canary))
        _wait_complete(case, sid)

        read_ep = f"/sessions/{sid}/read"
        replies.append(case.call("POST", read_ep, {"reason": reason_canary}, who="admin2"))
        replies.append(_send(case, sid, 1, user_canary))
        assert replies[-1][0] == 409 and replies[-1][1]["error"] == "revision_conflict"
        replies.append(_send(case, sid, 3, user_canary, topicIds=["id:xq"]))
        replies.append(_send(case, sid, 3, user_canary, topicIds=["missing-topic"]))
        msg_ep = f"/sessions/{sid}/messages"
        replies.append(case.call("POST", msg_ep, {"rev": 3, "text": user_canary}, who="a"))
        replies.append(case.call("POST", f"/sessions/{sid}/stop", {}, who="admin"))
        replies.append(case.call("POST", f"/sessions/{sid}/stop", {}, who="admin2"))
        replies.append(_send(case, sid, 3, "FailMsg"))
        _wait_complete(case, sid)

        def broken_send(*_args: Any, **_kwargs: Any) -> Any:
            raise sqlite3.OperationalError("forced store failure")

        monkeypatch.setattr(Spend, "send", broken_send)
        replies.append(_send(case, sid, 5, user_canary))
        assert replies[-1][0] == 500

        def broken_stop(*_args: Any, **_kwargs: Any) -> Any:
            raise sqlite3.OperationalError("forced stop failure")

        monkeypatch.setattr(Spend, "stop", broken_stop)
        replies.append(case.call("POST", f"/sessions/{sid}/stop", {}, who="admin"))
        assert replies[-1][0] == 500

    _assert_no_canary(canaries, replies, caplog)
