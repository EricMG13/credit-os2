"""Offline HTTP proofs for EX-20D-03 and EX-20D-04."""

import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier, Event

import pytest
from test_iq_10b_e2e_controls import complete, until
from test_iq_10b_e2e_controls import wave as offline_wave

from deploy_workflow.iq import chat, holds, queue
from deploy_workflow.iq.runner import Runner, _End
from proof import iq_scripted_runtime as sdk
from react_frontend import iq_chat

__all__ = ["offline_wave"]

SEND = {"rev": 1, "text": "Summarise the question", "operationId": "op-k11-1"}
CONFLICT = {
    "error": "operation_conflict",
    "message": "That operation ID was already used for a different request.",
}


@pytest.fixture
def service(offline_wave):
    offline_wave.root.mkdir()
    offline_wave.start()
    return offline_wave


@pytest.fixture
def controlled(service, monkeypatch):
    starts = []
    monkeypatch.setattr(Runner, "start", lambda _, sid, mid: starts.append((sid, mid)))
    return service, starts


def _counts(wave):
    return tuple(
        wave.rows(f"SELECT count(*) FROM {table}")[0][0]
        for table in ("messages", "holds", "charges")
    )


def _dispatch(wave, mid, *, streaming=False):
    with wave.deps.store.write() as db:
        generation = chat.acquire_generation(db, mid)
        assert generation is not None
        assert chat.begin_send(db, mid, generation, 8, now=wave.deps.clock())
        if streaming:
            chat.set_state(db, mid, "streaming", now=wave.deps.clock())


@pytest.mark.parametrize("state", chat.RUNNING)
def test_stale_stop_leaves_current_turn_alone_and_matching_stop_pauses_queue(
    controlled, monkeypatch, state
):
    wave, _ = controlled
    sid = wave.session()
    old = wave.send(sid, "Previous turn")["messageId"]
    with wave.deps.store.write() as db:
        wave.deps.spend.finish(db, old, "stopped", now=wave.deps.clock())
    mid = wave.send(sid, "Current turn")["messageId"]
    if state != "saved":
        _dispatch(wave, mid, streaming=state == "streaming")
    with wave.deps.store.write() as db:
        queue.enqueue(db, sid, wave.owner.id, ("Follow-up", (), False, ()), now=wave.deps.clock())

    route = f"/sessions/{sid}/stop"
    wakes = []
    runtime_class = type(wave.deps.runtime)
    run = runtime_class.run

    def observe(runtime, coroutine):
        if coroutine.cr_code.co_name == "_stop":
            wakes.append(True)
        return run(runtime, coroutine)

    monkeypatch.setattr(runtime_class, "run", observe)
    assert wave.post(route, {"messageId": old}) == {"stopped": False}
    assert wave.post(route, {"messageId": 1 << 80}) == {"stopped": False}
    assert wakes == []
    assert wave.rows("SELECT state, stop_requested FROM messages WHERE id = ?", mid) == [(state, 0)]
    assert wave.rows("SELECT cause FROM queue_pause WHERE paused = 1") == []
    assert wave.post(route, {"messageId": mid}) == {"stopped": True}
    assert wakes == [True]
    with wave.deps.store.read() as db:
        assert db.execute("SELECT stop_requested FROM messages WHERE id = ?", (mid,)).fetchone()[0]
        assert queue.list_payload(db, sid)["pauseCause"] == "stopped"


@pytest.mark.parametrize(
    "body",
    [
        {"messageId": True},
        {"messageId": 0},
        {"messageId": -1},
        {"messageId": None},
        {"messageId": "2"},
        {"other": 2},
    ],
)
def test_invalid_stop_body(service, body):
    path = f"/sessions/{service.session()}/stop"
    assert service.post(path, body, status=400)["error"] == "invalid_request"


@pytest.mark.parametrize("body", [None, {}, "scoped"])
def test_stop_before_runner_registration_keeps_follow_up_paused(service, monkeypatch, body):
    wave = service
    sid = wave.session()
    start = Runner.start
    with monkeypatch.context() as patch:
        patch.setattr(Runner, "start", lambda *_: None)
        mid = wave.send(sid, "Stop before registration")["messageId"]
    with wave.deps.store.write() as db:
        queue.enqueue(db, sid, wave.owner.id, ("Follow-up", (), False, ()), now=wave.deps.clock())
    route = f"/sessions/{sid}/stop"
    assert wave.post(route, {"messageId": mid} if body == "scoped" else body) == {"stopped": True}
    start(wave.deps.runner, sid, mid)
    assert complete(wave, sid, "stopped") == mid
    assert wave.arrivals == []
    assert wave.rows("SELECT state FROM queued_messages") == [("queued",)]
    assert wave.rows("SELECT cause FROM queue_pause") == [("stopped",)]


def test_stop_committed_before_last_act_wins_over_latched_completion(controlled):
    wave, _ = controlled
    sid = wave.session()
    mid = wave.send(sid, "Finishing turn")["messageId"]
    _dispatch(wave, mid, streaming=True)
    with wave.deps.store.write() as db:
        queue.enqueue(db, sid, wave.owner.id, ("Follow-up", (), False, ()), now=wave.deps.clock())

    assert wave.post(f"/sessions/{sid}/stop", {"messageId": mid}) == {"stopped": True}
    assert wave.deps.runner._last_act(mid, sid, _End("complete")) == "stopped"
    assert wave.rows("SELECT state FROM queued_messages") == [("queued",)]
    assert wave.rows("SELECT cause FROM queue_pause") == [("stopped",)]


def test_stale_stop_does_not_interrupt_a_live_runner(service):
    wave = service
    sid = wave.session()
    old = wave.send(sid, "Previous live turn")["messageId"]
    assert complete(wave, sid) == old
    question = "Current live turn"
    wave.scripts[question] = sdk.Script(
        [sdk.TurnStart("t"), sdk.Barrier("keep-running"), sdk.Idle()]
    )
    mid = wave.send(sid, question)["messageId"]
    until(lambda: question in wave.arrivals)
    live = wave.deps.runner._latest_of(sid)
    assert live is not None and live.message_id == mid
    route = f"/sessions/{sid}/stop"
    assert wave.post(route, {"messageId": old}) == {"stopped": False}
    assert not live.finished.is_set() and live.early is None
    assert wave.post(route, {"messageId": mid}) == {"stopped": True}
    assert complete(wave, sid, "stopped") == mid


@pytest.mark.parametrize("end", ["complete", "interrupted", "stopped", "failed"])
def test_exact_replay_during_turn_and_after_final_revision(controlled, end):
    wave, starts = controlled
    sid = wave.session()
    path = f"/sessions/{sid}/messages"
    payload = SEND | {"cosEnabled": False, "retainHistory": True}
    original = wave.post(path, payload, status=202)
    mid = original["messageId"]
    assert original["rev"] == 2 and original["retainedHistoryScope"] is True
    assert wave.post(path, payload, status=202) == original
    assert wave.post(path, payload | {"text": "Changed"}, status=409) == CONFLICT
    _dispatch(wave, mid)
    with wave.deps.store.write() as db:
        hold = wave.deps.spend.finish(
            db,
            mid,
            end,
            cause="SendError" if end == "failed" else None,
            forced_unknown=end == "interrupted",
            now=wave.deps.clock(),
        )
        if end == "interrupted":
            assert hold.state == "unknown"
        rev = chat.session(db, sid).rev
        assert rev > original["rev"]
    assert wave.post(path, payload, status=202) == original
    assert wave.post(path, payload | {"rev": rev}, status=202) == original
    assert _counts(wave) == (2, 1, 0)
    assert wave.rows("SELECT role FROM messages WHERE session_id = ? ORDER BY seq", sid) == [
        ("analyst",),
        ("assistant",),
    ]
    assert starts == [(sid, mid)]


@pytest.mark.parametrize("conflicting", [False, True])
def test_concurrent_sends_both_pass_preflight_but_only_one_reserves(
    controlled, monkeypatch, conflicting
):
    wave, starts = controlled
    sid = wave.session()
    path = f"/sessions/{sid}/messages"
    original_reserve = iq_chat._reserve_message
    barrier = Barrier(2)
    winner_committed = Event()

    def reserve(*args):
        barrier.wait(timeout=5)
        if args[-1].text != SEND["text"]:
            assert winner_committed.wait(timeout=5)
            return original_reserve(*args)
        try:
            return original_reserve(*args)
        finally:
            winner_committed.set()

    monkeypatch.setattr(iq_chat, "_reserve_message", reserve)
    other = SEND | {"text": "Changed"} if conflicting else SEND
    with ThreadPoolExecutor(max_workers=2) as threads:
        first = threads.submit(wave.post, path, SEND, status=202)
        second = threads.submit(wave.post, path, other, status=409 if conflicting else 202)
        original = first.result(timeout=8)
        assert second.result(timeout=8) == (CONFLICT if conflicting else original)
    assert _counts(wave) == (2, 1, 0)
    assert len(starts) == 1


@pytest.mark.parametrize("conflicting", [False, True])
def test_commit_between_entry_and_preflight_is_visible_in_the_preflight_snapshot(
    controlled, monkeypatch, conflicting
):
    wave, starts = controlled
    path = f"/sessions/{wave.session()}/messages"
    preflight = iq_chat._preflight_message
    originals = []

    def interleave(*args):
        monkeypatch.setattr(iq_chat, "_preflight_message", preflight)
        originals.append(wave.post(path, SEND, status=202))
        return preflight(*args)

    monkeypatch.setattr(iq_chat, "_preflight_message", interleave)
    body = SEND | {"text": "Changed"} if conflicting else SEND
    replay = wave.post(path, body, status=409 if conflicting else 202)
    assert replay == (CONFLICT if conflicting else originals[0])
    assert _counts(wave) == (2, 1, 0) and len(starts) == 1


@pytest.mark.parametrize(("status", "code"), [(402, "stopped"), (413, "will_not_fit")])
def test_refusal_replays_exactly_without_repeating_the_refused_turn(
    controlled, monkeypatch, status, code
):
    wave, starts = controlled
    path = f"/sessions/{wave.session()}/messages"
    if status == 402:
        monkeypatch.setattr(wave.deps.spend, "_call", lambda _: Decimal("0.075"))
        with wave.deps.store.write() as db:
            actor, now = wave.owner.id, wave.deps.clock()
            wave.deps.spend.set_settings(db, 2, 1, actor_id=actor, now=now)
            wave.deps.spend.set_budget(
                db, actor, Decimal("0.20"), holds.DEFAULT_MODEL, actor_id=actor, now=now
            )
            wave.deps.spend.set_settings(db, 4, 1, actor_id=actor, now=now)
    else:
        monkeypatch.setattr(iq_chat, "_check_seat", lambda *_: 1)
    body = SEND | {"operationId": f"op-{status}"}
    original = wave.post(path, body, status=status)
    assert original["error"] == code
    assert wave.post(path, body, status=status) == original
    (stored,) = wave.rows("SELECT value FROM meta WHERE key LIKE 'send_op:%'")
    assert json.loads(stored[0])["body"] == original
    assert _counts(wave) == (2, 0, 0) and starts == []


@pytest.mark.parametrize("bad_id", ["", "A" * 129, "x\n", "x x", "x\0", "é", True, None, 12])
def test_send_operation_id_validation(controlled, bad_id):
    wave, _ = controlled
    path = f"/sessions/{wave.session()}/messages"
    assert wave.post(path, SEND | {"operationId": bad_id}, status=400)["error"] == "invalid_request"


def test_revision_refusal_can_retry_and_replay_requires_session_access(controlled):
    wave, _ = controlled
    path = f"/sessions/{wave.session()}/messages"
    assert wave.post(path, SEND | {"rev": 99}, status=409)["error"] == "revision_conflict"
    assert _counts(wave) == (0, 0, 0)
    assert wave.rows("SELECT key FROM meta WHERE key LIKE 'send_op:%'") == []
    wave.post(path, SEND, status=202)
    assert wave.post(path, SEND, token=wave.other, status=403)["error"] == "forbidden"
    assert _counts(wave) == (2, 1, 0)


def test_failed_operation_persistence_rolls_back_its_turn_and_hold(controlled):
    wave, starts = controlled
    sid = wave.session()
    path = f"/sessions/{sid}/messages"
    with wave.deps.store.write() as db:
        db.execute("""
            CREATE TRIGGER refuse_send_operation BEFORE INSERT ON meta
            WHEN NEW.key LIKE 'send_op:%'
            BEGIN SELECT RAISE(ABORT, 'test operation persistence failure'); END
        """)
    wave.post(path, SEND, status=500)
    assert _counts(wave) == (0, 0, 0) and starts == []
    with wave.deps.store.write() as db:
        assert chat.session(db, sid).rev == 1
        db.execute("DROP TRIGGER refuse_send_operation")
    assert wave.post(path, SEND, status=202)["rev"] == 2
    assert _counts(wave) == (2, 1, 0)
