"""W2b answer key for queue admission, ordering and recovery."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_wiring import Case

import react_frontend
from deploy_workflow.iq import memory, queue, runner, runtime
from deploy_workflow.iq.chat_store import ChatStore
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_1b, iq_admission, iq_chat
from tests import test_iq_chat_v2_http as _v2_http
from tests.test_iq_chat_v2_http import NOW, _j, _new, _poll

v2_service = _v2_http.v2_service
pytest_plugins = ["test_iq_chat_http_wiring"]
Service = Callable[..., Case]
_EMPTY: dict[str, object] = {"items": [], "paused": False, "pauseCause": None}


def _boot(
    service: Service, monkeypatch: pytest.MonkeyPatch
) -> tuple[Case, list[scripted.ScriptedClient]]:
    monkeypatch.setattr(iq_chat, "_now", lambda: NOW)
    clients: list[scripted.ScriptedClient] = []

    def script(text: str) -> scripted.Script:
        steps: list[scripted.Step] = [scripted.Delta("Answer.")]
        if memory.without_block(text) in {"First", "Race winner", "Queued racer"}:
            steps.append(scripted.Barrier("release"))
        return scripted.Script([*steps, scripted.Idle()])

    factory = scripted.factory(script)

    def capture(request: runtime.ClientRequest) -> scripted.ScriptedClient:
        clients.append(client := cast("scripted.ScriptedClient", factory(request)))
        return client

    return service(False).serve(iq_client_factory=capture), clients


def _state(case: Case, path: str, state: str) -> dict[str, Any]:
    for _ in range(250):
        detail = _j(case, f"GET {path}")
        if detail["messages"] and detail["messages"][-1]["state"] == state:
            return detail
        time.sleep(0.02)
    raise AssertionError(f"Answer never reached {state}")


def test_queue_http_dispatches_with_current_memory_and_pins(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    handler = react_frontend._handler

    def check_locks(routes: react_frontend._AppRoutes, *, read_only: bool) -> Any:
        assert isinstance(routes.iq_chat, iq_chat.Deps)
        assert isinstance(routes.iq_1b, iq_1b.Deps)
        assert routes.iq_chat_v2 is routes.iq_chat is routes.iq_1b.chat_deps
        assert routes.iq_1b.locks is routes.iq_chat.runner.locks
        return handler(routes, read_only=read_only)

    monkeypatch.setattr(react_frontend, "_handler", check_locks)
    case, clients = _boot(v2_service, monkeypatch)
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    await_queue = f"POST {path}/queue"
    body = {"text": "Check maturities next", "topicIds": ["id:xp"]}
    first = _j(case, f"POST {path}/messages", {"rev": rev, "text": "First"}, 202)
    assert _state(case, path, "streaming")["messages"][-1]["id"] == first["messageId"]
    assert _j(case, f"POST {path}/messages", body | {"rev": rev}, 409)["error"] == "answer_running"
    assert _Client(case.server).send("POST", f"/connected/iq{path}/queue", body)[0] == 401
    for who, status in (("a", 403), ("admin2", 404)):
        _j(case, await_queue, body, status, who=who)
    invalid = ({"skillIds": ["frame-question"]}, {"acceptPrivate": 1}, {"topicIds": [3]})
    for patch in (*invalid, {"topicIds": ["\ud800"]}):
        assert _j(case, await_queue, body | patch, 400)["error"] == "invalid_request"
    assert _j(case, f"GET {path}")["queued"] == _EMPTY
    with ChatStore(case.folder).read() as db:
        assert db.execute("SELECT count(*) FROM queued_messages").fetchone()[0] == 0
    queued = _j(case, await_queue, body, 201)
    item = queued["item"]
    fields = {"position": 1, "body": body["text"], "topicIds": ["id:xp"], "acceptPrivate": False}
    assert item == fields | {"id": item["id"], "createdAt": item["createdAt"]}
    expected = _EMPTY | {"items": [item]}
    assert queued["queue"] == expected == _j(case, f"GET {path}/queue")
    assert _j(case, f"GET {path}")["queued"] == expected
    audit = _j(case, f"POST {path}/read", {"reason": "Review"}, who="admin2")
    assert set(audit) == {"id", "label", "state", "rev", "lastSeq", "messages", "files", "budget"}
    saved = _j(case, "POST /memory", {"text": "Use net leverage"}, 201)
    _j(case, "POST /memory", {"text": "Desk only", "label": "private"}, 201)
    clients[0].release("release")
    answer = _poll(case, path, 4)["messages"][-1]
    assert [pin["key"] for pin in answer["pins"]] == ["id:xp"]
    with ChatStore(case.folder).read() as db:
        stored = db.execute("SELECT state, message_id FROM queued_messages").fetchone()
        prompt, revs = db.execute(
            "SELECT model_prompt, memory_revs FROM turn_inputs WHERE message_id = ?",
            (answer["id"],),
        ).fetchone()
        assert tuple(stored) == ("dispatched", answer["id"])
        assert json.loads(revs) == [[saved["id"], 1]]
        assert "Use net leverage" in prompt and "Desk only" not in prompt
        assert prompt.endswith("\n\nCheck maturities next")


@pytest.mark.parametrize("end_state", ["stopped", "complete", "capped"])
def test_terminal_pause_and_resume_refusal(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch, end_state: str
) -> None:
    case, clients = _boot(v2_service, monkeypatch)
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    _j(case, f"POST {path}/messages", {"rev": rev, "text": "First"}, 202)
    _state(case, path, "streaming")
    _j(case, f"POST {path}/queue", {"text": "Missing", "topicIds": ["id:absent"]}, 201)
    next_item = _j(case, f"POST {path}/queue", {"text": "Cancelled"}, 201)["item"]["id"]
    last_act = runner.Runner._last_act

    def finish(
        host: runner.Runner, mid: int, sid: str, end: runner._End, send_id: str | None = None
    ) -> str | None:
        assert end.state == "complete"
        if end_state == "complete":
            assert host.stop(sid)
        return last_act(host, mid, sid, runner._End(end_state), send_id)

    if end_state == "stopped":
        _j(case, f"POST {path}/stop", {})
        _state(case, path, "stopped")
    else:
        monkeypatch.setattr(runner.Runner, "_last_act", finish)
    clients[0].release("release")
    detail = _state(case, path, "stopped" if end_state == "complete" else end_state)
    monkeypatch.setattr(runner.Runner, "_last_act", last_act)
    assert len(detail["messages"]) == 2
    assert detail["queued"]["pauseCause"] == ("capped" if end_state == "capped" else "stopped")
    _j(case, f"POST {path}/messages", {"rev": detail["rev"], "text": "Apart"}, 202)
    assert len(_poll(case, path, 4)["queued"]["items"]) == 2
    refusal = "unknown_topic"
    with monkeypatch.context() as patch:
        if end_state != "stopped":
            error: Exception = runtime.RuntimeUnavailable("unusable")
            refusal = "runtime_unavailable"
            if end_state == "capped":
                error, refusal = runtime.SeatUnavailable("not_listed"), "model_unavailable"
            patch.setattr(runtime.Runtime, "seat", AsyncMock(side_effect=error))
        result = _j(case, f"POST {path}/queue/resume")
    assert result["dispatchedMessageId"] is None
    assert result["queue"]["paused"] and result["queue"]["pauseCause"] == refusal
    with ChatStore(case.folder).read() as db:
        q = "SELECT state, error_code, message_id FROM queued_messages ORDER BY id"
        assert tuple(db.execute(q).fetchone()) == ("refused", refusal, None)
    assert _j(case, f"DELETE {path}/queue/{next_item}") == _EMPTY
    assert _j(case, f"POST {path}/queue", {"text": "Resume this"}, 201)["item"]["position"] == 3
    _poll(case, path, 6)


@pytest.mark.parametrize("winner", ["interactive", "queue", "successor"])
def test_first_commit_wins_on_two_connections(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch, winner: str
) -> None:
    case, clients = _boot(v2_service, monkeypatch)
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    store = ChatStore(case.folder)
    owner = case.sessions["admin"][0].id
    with store.write() as db:
        head = None
        if winner == "successor":
            head = queue.enqueue(db, sid, owner, queue.NewItem("Cancel me", (), False), now=NOW)
        queue.enqueue(db, sid, owner, queue.NewItem("Queued racer", (), False), now=NOW)
    apply = iq_admission._apply
    response: tuple[int, dict[str, Any], str] | None = None

    def compete(
        deps: iq_chat.Deps, pending: iq_admission._Candidate, args: iq_admission._SendArgs | str
    ) -> iq_admission._Result:
        nonlocal response
        if head is not None:
            if pending.item.id == head.id:
                with store.write() as db:
                    assert queue.cancel(db, sid, owner, head.id, now=NOW)
            return apply(deps, pending, args)
        dispatched = apply(deps, pending, args) if winner == "queue" else None
        body = {"rev": rev, "text": "Race winner"}
        response = case.call("POST", f"{path}/messages", body, who="admin")
        return dispatched if winner == "queue" else apply(deps, pending, args)

    monkeypatch.setattr(iq_admission, "_apply", compete)
    dispatched = _j(case, f"POST {path}/queue/resume")["dispatchedMessageId"]
    with store.read() as db:
        held = db.execute("SELECT message_id FROM holds WHERE state = 'held'").fetchall()
        rows = db.execute("SELECT state, message_id FROM queued_messages ORDER BY id")
        states = list(map(tuple, rows))
        assert len(held) == 1
        if head is not None:
            assert states == [("cancelled", None), ("dispatched", dispatched)]
            assert dispatched == held[0][0]
        elif winner == "interactive":
            assert response and (response[0], dispatched, states) == (202, None, [("queued", None)])
            assert held[0][0] == response[1]["messageId"]
        else:
            assert response and (response[0], response[1]["error"]) == (409, "answer_running")
            assert states == [("dispatched", held[0][0])] and dispatched == held[0][0]
    clients[0].release("release")


def test_startup_recovers_idle_queues(v2_service: Service) -> None:
    case = v2_service()
    owner = case.sessions["admin"][0].id
    store = ChatStore(case.folder)
    sids = [_new(case)[0], _new(case)[0]]
    with store.write() as db:
        for sid in sids:
            queue.enqueue(db, sid, owner, queue.NewItem("Recover this", (), False), now=NOW)
        queue.set_paused(db, sids[0], "stopped", now=NOW)
    case.serve()
    with store.read() as db:
        rows = db.execute("SELECT state, error_code FROM queued_messages ORDER BY id")
        assert [tuple(row) for row in rows] == [("refused", "start_up_interrupted")] * 2
        assert all(queue.paused(db, sid) is None for sid in sids)
