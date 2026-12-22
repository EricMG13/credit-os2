"""W2b answer key for queue admission, ordering and recovery."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from test_coverage_idor_http_answer_key import _Client
from test_iq_chat_http_wiring import Case

from deploy_workflow.iq import chat, memory, queue
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import ClientRequest, Seat
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_admission, iq_chat
from tests import test_iq_chat_v2_http as _v2_http
from tests.test_iq_chat_v2_http import NOW, _j, _new, _poll
from tests.test_iq_runner_chain_hooks import _Rig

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

    def capture(request: ClientRequest) -> scripted.ScriptedClient:
        client = factory(request)
        assert isinstance(client, scripted.ScriptedClient)
        clients.append(client)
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
    for patch in ({"skillIds": ["frame-question"]}, {"acceptPrivate": 1}, {"topicIds": [3]}):
        assert _j(case, await_queue, body | patch, 400)["error"] == "invalid_request"
    queued = _j(case, await_queue, body, 201)
    item = queued["item"]
    assert item == {
        "id": item["id"],
        "position": 1,
        "body": body["text"],
        "topicIds": ["id:xp"],
        "acceptPrivate": False,
        "createdAt": item["createdAt"],
    }
    expected = {"items": [item], "paused": False, "pauseCause": None}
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


def test_stop_pauses_later_completions_and_resume_refusal_or_cancel(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch
) -> None:
    case, clients = _boot(v2_service, monkeypatch)
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    _j(case, f"POST {path}/messages", {"rev": rev, "text": "First"}, 202)
    _state(case, path, "streaming")
    invalid = {"text": "Missing", "topicIds": ["id:absent"]}
    _j(case, f"POST {path}/queue", invalid, 201)
    next_item = _j(case, f"POST {path}/queue", {"text": "Cancelled"}, 201)["item"]["id"]
    _j(case, f"POST {path}/stop", {})
    stopped = _state(case, path, "stopped")
    clients[0].release("release")
    assert stopped["queued"]["pauseCause"] == "stopped"
    _j(case, f"POST {path}/messages", {"rev": stopped["rev"], "text": "Apart"}, 202)
    assert len(_poll(case, path, 4)["queued"]["items"]) == 2
    result = _j(case, f"POST {path}/queue/resume")
    assert result["dispatchedMessageId"] is None
    assert result["queue"]["pauseCause"] == "unknown_topic"
    assert _j(case, f"DELETE {path}/queue/{next_item}") == _EMPTY
    good = _j(case, f"POST {path}/queue", {"text": "Resume this"}, 201)
    assert good["item"]["position"] == 3
    _poll(case, path, 6)


@pytest.mark.parametrize("interactive_first", [True, False])
def test_first_commit_wins_on_two_connections(
    v2_service: Service, monkeypatch: pytest.MonkeyPatch, *, interactive_first: bool
) -> None:
    case, clients = _boot(v2_service, monkeypatch)
    sid, rev = _new(case)
    path = f"/sessions/{sid}"
    store = ChatStore(case.folder)
    with store.write() as db:
        owner = case.sessions["admin"][0].id
        queue.enqueue(db, sid, owner, queue.NewItem("Queued racer", (), False), now=NOW)
    ready, release = Event(), Event()
    apply = iq_admission._apply

    def race(deps: iq_chat.Deps, pending: iq_admission._Candidate, seat: Seat | None) -> int | None:
        result = None if interactive_first else apply(deps, pending, seat)
        ready.set()
        assert release.wait(5)
        return apply(deps, pending, seat) if interactive_first else result

    monkeypatch.setattr(iq_admission, "_apply", race)
    with ThreadPoolExecutor(max_workers=1) as pool:
        draining = pool.submit(_j, case, f"POST {path}/queue/resume")
        try:
            assert ready.wait(5)
            status, response, _ = case.call(
                "POST", f"{path}/messages", {"rev": rev, "text": "Race winner"}, who="admin"
            )
        finally:
            release.set()
        dispatched = draining.result(timeout=5)["dispatchedMessageId"]
    with store.read() as db:
        held = db.execute("SELECT message_id FROM holds WHERE state = 'held'").fetchall()
        row = db.execute("SELECT state, message_id FROM queued_messages").fetchone()
        assert len(held) == 1
        if interactive_first:
            assert (status, dispatched, tuple(row)) == (202, None, ("queued", None))
            assert held[0][0] == response["messageId"]
        else:
            assert (status, response["error"]) == (409, "answer_running")
            assert tuple(row) == ("dispatched", held[0][0]) and dispatched == held[0][0]
    clients[0].release("release")


def test_startup_recovers_idle_queues_and_chatstore_only(
    v2_service: Service, tmp_path: Path
) -> None:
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
        rows = db.execute("SELECT state, error_code FROM queued_messages ORDER BY id").fetchall()
        assert [tuple(row) for row in rows] == [("refused", "start_up_interrupted")] * 2
        assert all(not queue.is_paused(db, sid) for sid in sids)
    with _Rig(tmp_path / "chat-only", {}, s2=False) as rig:
        rig.runner.recover()
        with rig.store.read() as db:
            assert chat.session(db, rig.session.id).state == "open"
            assert queue.list_payload(db, rig.session.id) == _EMPTY
