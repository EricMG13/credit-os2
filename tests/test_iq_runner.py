"""Task 22 acceptance examples: the runner, played by the scripted runtime (test price 1.00)."""

import asyncio
import contextlib
import json
import logging
import os
import sqlite3
import threading
import time
from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from copilot.generated.session_events import SessionEvent

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, runtime
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import Runtime, RuntimeDied
from deploy_workflow.iq.spend import Sent, Spend
from deploy_workflow.iq.store import Store

NOW = datetime(2026, 12, 17, 10, tzinfo=UTC)
MONTH = "2026-12"
MODEL = "copilot-luna-xhigh"
SYSTEM = "Answer from the supplied evidence."
ONE = 100_000_000_000  # nano AIU of 1.00 (1 USD = 10**11 nano AIU)
SECRET = "SECRET-SCRIPT-TEXT"
WAIT = 10.0
SEND = {"pins": (), "private_pick": False, "accept_private": False, "seat_tokens": None, "now": NOW}
TABLES = ("SELECT * FROM events", "SELECT * FROM messages")
TERMINAL = ("complete", "stopped", "capped", "failed", "interrupted")


class Rig:
    def __init__(self, tmp_path, scripts, idle_s=600.0, **options):
        from deploy_workflow.iq import runner

        self.clients = []
        inner = scripted.factory(lambda t: scripts.get(t, scripted.Script([])), **options)

        def make(request):
            self.clients.append(client := inner(request))
            return client

        tmp_path.chmod(0o700)
        Store(tmp_path)
        self.store = ChatStore(tmp_path)
        self.spend = Spend(call=lambda model: Decimal("1.00"))
        self.waiters = chat.Waiters()
        self.host = Runtime(make, tmp_path, {}, idle_s=idle_s)
        self.runner = runner.Runner(
            self.store, self.host, self.spend, self.waiters, system=SYSTEM, clock=lambda: NOW
        )
        with self.store.write() as db:
            self.spend.set_budget(db, 1, Decimal("100.00"), MODEL, actor_id=7, now=NOW)

    def ask(self, text="Example question", session_id=None):
        with self.store.write() as db:
            session = (
                chat.session(db, session_id)
                if session_id
                else chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW)
            )
            sent = self.spend.send(db, session, rev=session.rev, text=text, **SEND)
        assert isinstance(sent, Sent)
        return sent.answer

    def go(self, text="Example question", session_id=None):
        answer = self.ask(text, session_id)
        self.runner.start(answer.session_id, answer.id)
        return answer

    def message(self, answer):
        with self.store.read() as db:
            (found,) = [m for m in chat.transcript(db, answer.session_id) if m.id == answer.id]
        return found

    def wait(self, answer):
        deadline = time.monotonic() + WAIT
        while True:
            seen = self.waiters.generation(answer.session_id)
            found = self.message(answer)
            if found.state not in chat.RUNNING:
                return found
            assert time.monotonic() < deadline, "the message did not end"
            self.waiters.wait(answer.session_id, seen, 0.05)

    def until(self, condition):
        async def poll():
            while not condition():
                await asyncio.sleep(0.005)

        self.host.run(asyncio.wait_for(poll(), WAIT)).result(WAIT + 1)

    def on_loop(self, call):
        async def run():
            return call()

        return self.host.run(run()).result(WAIT)

    def hold(self, answer):
        with self.store.read() as db:
            row = db.execute(
                "SELECT id, state, settled_usd, forced FROM holds WHERE message_id = ?",
                (answer.id,),
            ).fetchone()
        return tuple(row)

    def settled(self, answer):
        _, state, usd, _ = self.hold(answer)
        return state, None if usd is None else Decimal(usd)

    def total(self):
        with self.store.read() as db:
            return self.spend.month_total(db, 1, MONTH)

    def states(self, answer):
        with self.store.read() as db:
            events = chat.events_after(db, answer.session_id, 0).events
        return [
            json.loads(e.body)["state"]
            for e in events
            if e.kind == "state" and e.message_id == answer.id
        ]

    def dump(self, query="SELECT body, cause FROM messages UNION ALL SELECT body, '' FROM events"):
        with self.store.read() as db:
            return json.dumps([tuple(r) for r in db.execute(query)])


@pytest.fixture
def rig(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    made = []

    def build(scripts, **options):
        made.append(Rig(tmp_path, scripts, **options))
        return made[-1]

    yield build
    for each in made:
        each.host.close()


def script(*steps, **options):
    return scripted.Script(list(steps), **options)


def play(rig, *steps, **options):
    r = rig({"Example question": script(*steps)}, **options)
    return r, r.go()


def _no_secret(rig, caplog):
    assert SECRET not in caplog.text + rig.dump()


def _step(*extra):
    return (scripted.TurnStart("t1"), *extra, scripted.Idle())


def test_1a_1_a_plain_answer_streams(rig):
    steps = (
        scripted.Delta("Leverage is "),
        scripted.Delta("2.1x."),
        scripted.Charge("r1", 175_000_000_000),
    )
    r, answer = play(rig, *_step(*steps))
    done = r.wait(answer)
    assert (done.state, done.body, done.host_requests) == ("complete", "Leverage is 2.1x.", 1)
    assert r.settled(answer) == ("settled", Decimal("1.75"))
    with r.store.read() as db:
        events = chat.events_after(db, answer.session_id, 0).events
    kinds = [(e.kind, json.loads(e.body)["state"] if e.kind == "state" else e.body) for e in events]
    names = [kind for kind, _ in kinds]
    assert kinds.index(("state", "streaming")) < names.index("delta")
    assert kinds[-1] == ("state", "complete")  # every delta precedes the last state event
    assert "".join(body for kind, body in kinds if kind == "delta") == "Leverage is 2.1x."


def test_an_answer_with_no_delta_completes(rig):
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.Idle())
    done = r.wait(answer)
    assert (done.state, done.body) == ("complete", "")
    assert r.states(answer) == ["saved", "sending", "complete"]


def test_usage_is_recorded_with_its_generation(rig):
    r, answer = play(rig, *_step(scripted.Charge("r1", ONE), scripted.Charge("r2", ONE // 2)))
    done = r.wait(answer)
    assert (done.state, done.usage_events, done.host_requests) == ("complete", 2, 1)
    hold_id = r.hold(answer)[0]
    with r.store.read() as db:
        rows = db.execute(
            "SELECT request_id, usd, hold_id FROM charges ORDER BY request_id"
        ).fetchall()
    assert [(a, Decimal(b), c) for a, b, c in rows] == [
        ("r1", Decimal("1.00"), hold_id),
        ("r2", Decimal("0.50"), hold_id),
    ]
    assert r.settled(answer) == ("settled", Decimal("1.50"))


def test_the_sends_identity_is_recorded(rig):
    from deploy_workflow.iq import runner

    calls = (
        scripted.Announce("c1", "find_issuer"),
        scripted.Announce("c0", "find_issuer", turn="t0"),
    )
    r, answer = play(rig, *_step(*calls, scripted.TurnStart("t2", agent_id="a1")))
    r.wait(answer)
    assert runner.UNPROVEN == "a tool call from an earlier answer"
    assert r.runner.identity_of(answer.session_id) == runner.Identity(
        generation=1,
        send_id="u1",
        interaction="i1",
        turns=frozenset({"t1"}),
        calls=frozenset({"c1"}),
    )


def test_a_reported_error_fails_the_message(rig, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(runtime, "REPORTED_ERRORS", frozenset({"X"}))
    r, answer = play(
        rig, scripted.TurnStart("t1"), scripted.Charge("r1", ONE), scripted.Fail("X", SECRET)
    )
    done = r.wait(answer)
    assert (done.state, done.cause) == ("failed", "X")
    assert r.settled(answer) == ("settled", Decimal("1.00"))
    _no_secret(r, caplog)


def _runtime_death(rig, caplog, ending):
    caplog.set_level(logging.DEBUG)
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.Charge("r1", ONE, "stop"), ending)
    done = r.wait(answer)
    assert (done.state, done.cause) == ("interrupted", None)
    assert r.hold(answer)[1:] == ("unknown", None, 1)
    assert r.total() == Decimal("16.00")
    r.on_loop(lambda: None)
    assert [s for s in r.states(answer) if s in TERMINAL] == ["interrupted"]
    assert r.message(answer).state == "interrupted"
    _no_secret(r, caplog)


def test_an_unnamed_error_is_runtime_death(rig, caplog):
    _runtime_death(rig, caplog, scripted.Fail("Y", SECRET))


def test_a_client_exit_interrupts_and_forces_unknown(rig, caplog):
    _runtime_death(rig, caplog, scripted.Exit())


def test_a_pending_send_that_dies_is_runtime_death(rig):
    r, answer = play(
        rig, scripted.TurnStart("t1"), scripted.Charge("r1", ONE, "stop"), scripted.Dies()
    )
    assert r.wait(answer).state == "interrupted"
    r.until(lambda: r.clients[0]._closed)
    r.on_loop(lambda: None)
    assert r.states(answer) == ["saved", "sending", "interrupted"]
    assert r.hold(answer)[1:] == ("unknown", None, 1)
    assert r.total() == Decimal("16.00")


def test_a_send_that_raises_fails_the_message(rig, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)

    async def refuse(self, text):
        raise ValueError(SECRET)

    monkeypatch.setattr(scripted.ScriptedSession, "send", refuse)
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.Idle())
    done = r.wait(answer)
    assert (done.state, done.cause, done.host_requests, done.usage_events) == (
        "failed",
        "ValueError",
        1,
        0,
    )
    assert r.hold(answer)[1] == "unknown"
    _no_secret(r, caplog)


async def _cannot_start(self):
    raise RuntimeError(SECRET)


async def _lost_in_creation(self, **options):
    raise RuntimeDied(SECRET)


def _not_sent(r, answer):
    done = r.wait(answer)
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert (r.hold(answer)[1], r.total()) == ("released", Decimal(0))
    assert [s for s in r.states(answer) if s in TERMINAL] == ["failed"]


def _unsent(rig, monkeypatch, caplog, attribute, replacement):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(scripted.ScriptedClient, attribute, replacement)
    r = rig({})
    _not_sent(r, r.go())
    assert sum(len(c.sessions) for c in r.clients) == 0
    _no_secret(r, caplog)


def test_a_client_that_cannot_start_releases_the_hold(rig, monkeypatch, caplog):
    _unsent(rig, monkeypatch, caplog, "start", _cannot_start)


def test_transport_loss_during_creation_fails_unsent(rig, monkeypatch, caplog):
    _unsent(rig, monkeypatch, caplog, "create_session", _lost_in_creation)


def _cancel_run(r, *events):
    """Emit `events` on the session, then cancel the runner's own asyncio task; return it."""

    def cancel():
        (task,) = [t for t in asyncio.all_tasks() if t.get_coro().__name__ == "_run"]
        for kind, data in events:
            r.clients[0].sessions[0]._emit(kind, **data)
        task.cancel()
        return task

    return r.on_loop(cancel)


@pytest.mark.parametrize("cancelled", [False, True])
def test_a_message_stopped_before_begin_send_is_not_sent(rig, monkeypatch, cancelled):
    async def hang(self):  # R22-19: a cancel during the disconnect keeps `stopped`
        self._handlers.clear()
        await self._client._wait("d")

    if cancelled:
        monkeypatch.setattr(scripted.ScriptedSession, "disconnect", hang)
    r, answer = play(rig, *_step(), create_barrier={"s1": "a"})
    r.until(lambda: r.clients and r.clients[0].created == 1)
    with r.store.write() as db:
        assert r.spend.stop(db, answer.session_id, now=NOW) is not None
    r.clients[0].release("a")
    if cancelled:
        r.until(lambda: "d" in r.clients[0]._barriers)
        _cancel_run(r)
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("stopped", 0)
    assert (session.sent, session.requests, session._handlers) == ([], 0, {})
    assert (r.hold(answer)[1], r.total()) == ("released", Decimal(0))
    assert [s for s in r.states(answer) if s in TERMINAL] == ["stopped"]
    with r.store.read() as db:
        assert chat.session(db, answer.session_id).sdk_session_id is None


@pytest.mark.parametrize("stopped", [True, False])
def test_a_stopped_or_stale_invocation_makes_no_sdk_call(rig, stopped):
    r = rig({"Example question": script(scripted.TurnStart("t1"), scripted.Idle())})
    answer = r.ask() if stopped else r.go()
    if stopped:
        with r.store.write() as db:
            r.spend.stop(db, answer.session_id, now=NOW)
    else:
        r.wait(answer)
    before = [r.dump(query) for query in TABLES]
    asked = []
    real = r.host.client_for

    async def spy(*args):
        asked.append(args)
        return await real(*args)

    r.host.client_for = spy
    r.runner.start(answer.session_id, answer.id)
    r.wait(answer)
    r.on_loop(lambda: None)
    sessions = [x for c in r.clients for x in c.sessions]
    assert asked == [] or not stopped  # V-1: a stopped message never reaches the runtime
    if stopped:
        assert (r.message(answer).state, r.hold(answer)[1], sessions) == ("stopped", "released", [])
    else:
        assert [r.dump(query) for query in TABLES] == before
        assert [x.sent for x in sessions] == [["Example question"]]


def test_sub_agent_events_are_not_this_messages(rig):
    kinds = "assistant.message_delta assistant.turn_start tool.execution_start subagent.started"
    agent = [scripted.AgentEvent(kind, "a1") for kind in (*kinds.split(), "assistant.usage")]
    r, answer = play(rig, *_step(scripted.Delta("Own text."), *agent))
    done = r.wait(answer)
    assert (done.state, done.body, done.usage_events) == ("complete", "Own text.", 1)
    identity = r.runner.identity_of(answer.session_id)
    assert (identity.turns, identity.calls) == (frozenset({"t1"}), frozenset())


def test_a_turn_start_mismatch_is_logged_not_gated(rig, caplog):
    caplog.set_level(logging.DEBUG)
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.TurnStart("t2"), scripted.Idle())
    assert r.wait(answer).state == "complete"
    assert sum("turn_start_mismatch" in x.getMessage() for x in caplog.records) == 1


def _usage_event(request_id):
    data = {"model": "gpt-6-luna", "apiCallId": request_id, "aiCreditsStatus": "complete"}
    data |= {"copilotUsage": {"totalNanoAiu": ONE // 2}, "finishReason": "stop"}
    wire = {"id": str(uuid4()), "timestamp": scripted.TIMESTAMP.isoformat(), "parentId": None}
    return SessionEvent.from_dict({**wire, "type": "assistant.usage", "data": data})


def _deliver(session, event):
    for handler in tuple(session._handlers.values()):
        handler(event)


def _charge(r, request_id):
    with r.store.read() as db:
        row = db.execute(
            "SELECT hold_id, late, usd FROM charges WHERE request_id = ?", (request_id,)
        ).fetchone()
    return None if row is None else (row[0], row[1], Decimal(row[2]))


def test_a_late_charge_on_the_ended_turns_subscription(rig):
    first = script(scripted.TurnStart("t1"), scripted.Charge("r1", ONE), scripted.Idle())
    second = script(scripted.TurnStart("t1"), scripted.Charge("r2", ONE), scripted.Idle())
    r = rig({"first": first, "second": second})
    one = r.go("first")
    assert r.wait(one).state == "complete"
    session, hold_one = r.clients[0].sessions[0], r.hold(one)[0]
    r.on_loop(lambda: _deliver(session, _usage_event("late-1")))
    assert _charge(r, "late-1") == (hold_one, 1, Decimal("0.50"))
    old_handlers = list(session._handlers.values())
    two = r.go("second", one.session_id)
    assert r.wait(two).state == "complete"
    assert (r.clients[0].created, len(r.clients[0].sessions)) == (1, 1)
    hold_two = r.hold(two)[0]
    assert _charge(r, "r2") == (hold_two, 0, Decimal("1.00"))
    r.on_loop(lambda: [handler(_usage_event("old-1")) for handler in old_handlers])
    assert _charge(r, "old-1") == (None, 0, Decimal("0.50"))
    with r.store.read() as db:
        assert r.spend.unattributed(db) == 1
    r.on_loop(lambda: _deliver(session, _usage_event("new-1")))
    assert _charge(r, "new-1") == (hold_two, 1, Decimal("0.50"))


def test_a_session_on_a_retired_client_is_not_reused(rig, monkeypatch):
    """R22-5: idle retirement gives no close notice; the next sends still complete."""

    async def stop(self):  # the SDK's graceful stop fires no close handler
        self.stopped += 1
        self._closed = True

    monkeypatch.setattr(scripted.ScriptedClient, "stop", stop)
    scripts = {
        t: script(*_step(scripted.Charge(t, ONE // n))) for t, n in (("a", 1), ("b", 2), ("c", 4))
    }
    r = rig(scripts, idle_s=0.05)
    one = r.go("a")
    assert r.wait(one).state == "complete"
    r.until(lambda: r.clients[0].stopped == 1)
    two = r.go("b", one.session_id)
    done = r.wait(two)
    assert (done.state, done.host_requests) == ("complete", 1)
    assert r.settled(two) == ("settled", Decimal("0.50"))
    assert r.total() == Decimal("1.50")
    three = r.go("c", one.session_id)
    assert r.wait(three).state == "complete"
    assert r.total() == Decimal("1.75")


def _runner_log(caplog):
    return [x.getMessage() for x in caplog.records if x.name == "deploy_workflow.iq.runner"]


@pytest.mark.parametrize("name", ["publish_sdk_session", "begin_send"])
def test_a_store_error_in_set_up_ends_the_message_and_disconnects(rig, monkeypatch, caplog, name):
    """R22-6; R22-18: the session it created is disconnected before the last act."""
    caplog.set_level(logging.DEBUG)
    ended, real = [], scripted.ScriptedSession.disconnect

    async def disconnect(self):
        ended.append(self.session_id)
        await real(self)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError(SECRET)

    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", disconnect)
    monkeypatch.setattr(chat, name, broken)
    r, answer = play(rig, *_step())
    _not_sent(r, answer)
    assert ended == [r.clients[0].sessions[0].session_id]
    r.until(lambda: not r.runner._tasks)
    assert [x.split(" [")[0] for x in _runner_log(caplog)] == [
        "IQ runner stopped: OperationalError"
    ]
    _no_secret(r, caplog)


@pytest.mark.parametrize(
    ("idle", "state", "forced"), [(False, "interrupted", 1), (True, "complete", 0)]
)
def test_a_cancelled_runner_still_makes_its_last_act(rig, monkeypatch, idle, state, forced):
    """R22-6; R22-19: a cancel keeps an end latched before it, and the task ends cancelled."""

    async def pending(self, text):
        await self._client._wait("never")

    monkeypatch.setattr(scripted.ScriptedSession, "send", pending)
    r, answer = play(rig, *_step())
    r.until(lambda: r.message(answer).state == "sending")
    delta = ("assistant.message_delta", {"deltaContent": "x", "messageId": "m"})
    task = _cancel_run(r, delta, *[("session.idle", {})] * idle)
    done = r.wait(answer)
    assert (done.state, done.body, r.hold(answer)[1:]) == (state, "x", ("unknown", None, forced))
    r.until(task.done)
    assert task.cancelled()


@pytest.mark.parametrize(
    "case",
    [
        ("create_session", KeyError, "IQ set-up failed (KeyError)."),
        ("session_options", RuntimeError, "IQ runner stopped: RuntimeError ["),
    ],
)
def test_a_set_up_failure_logs_its_own_type(rig, monkeypatch, caplog, case):
    """R22-7: an SDK failure, and a runner bug outside `_sdk()` (R22-16), log their own type."""
    from deploy_workflow.iq import runner

    caplog.set_level(logging.DEBUG)
    target, error, line = case

    def refuse(*args, **kwargs):
        raise error(SECRET)

    owner = scripted.ScriptedClient if target == "create_session" else runner
    monkeypatch.setattr(owner, target, refuse)
    r = rig({})
    answer = r.go()
    _not_sent(r, answer)
    r.until(lambda: not r.runner._tasks)
    assert [x[: len(line)] for x in _runner_log(caplog)] == [line]
    _no_secret(r, caplog)


def test_a_stopped_set_up_leaves_the_earlier_subscription_in_place(rig, monkeypatch):
    r = rig({"first": script(*_step(scripted.Charge("r1", ONE))), "second": script(*_step())})
    one = r.go("first")
    assert r.wait(one).state == "complete"
    session, real = r.clients[0].sessions[0], chat.begin_send

    def stopping(db, *args, **kwargs):  # the stop commits after the publish, before begin_send
        r.spend.stop(db, one.session_id, now=NOW)
        return real(db, *args, **kwargs)

    monkeypatch.setattr(chat, "begin_send", stopping)
    two = r.go("second", one.session_id)
    assert r.wait(two).state == "stopped"
    r.on_loop(lambda: _deliver(session, _usage_event("late-1")))
    assert _charge(r, "late-1") == (None, 0, Decimal("0.50"))  # unattributed (R22-8, R22-20)
    assert (r.hold(two)[1], r.total()) == ("released", Decimal("1.00"))


def test_a_second_start_for_a_running_message_does_nothing(rig, caplog):
    caplog.set_level(logging.DEBUG)
    r = rig({"Example question": script(*_step())}, create_barrier={"s1": "a"})
    answer = r.ask()
    r.runner.start(answer.session_id, answer.id)
    r.until(lambda: r.clients and r.clients[0].created == 1)
    r.runner.start(answer.session_id, answer.id)
    r.on_loop(lambda: None)
    r.clients[0].release("a")
    done = r.wait(answer)
    assert (done.state, done.stop_requested, r.clients[0].created) == ("complete", False, 1)
    assert [s for s in r.states(answer) if s in TERMINAL] == ["complete"]
    assert any("duplicate_start" in x.getMessage() for x in caplog.records)
    r.until(lambda: not r.runner._running)


def _sdk_drops_handler_errors(monkeypatch):
    """The real SDK drops an event handler's exception (copilot/session.py:2809); so does this."""
    real = scripted.ScriptedSession.on

    def on(self, handler, /):
        def dropping(event):
            with contextlib.suppress(Exception):
                handler(event)

        return real(self, dropping)

    monkeypatch.setattr(scripted.ScriptedSession, "on", on)


@pytest.mark.parametrize(
    "case",
    [
        ("usage", False, None),
        ("usage", True, None),
        ("text", True, "IQ runner stopped: RuntimeError"),
    ],
)
def test_a_failing_event_handler_fails_closed(rig, monkeypatch, caplog, case):
    """R22-10, R22-17: a failed recording ends the message as death, whatever was latched first;
    the dropped handler exception leaves the turn's later events handled; the session is
    disconnected; a failed final flush reaches `_done` as one type-only line (R22-23)."""
    lost, after, line = case
    caplog.set_level(logging.DEBUG)
    _sdk_drops_handler_errors(monkeypatch)
    real = Spend.record_usage

    def usage(self, db, session_id, used, **kwargs):
        if used.request_id == "r2":
            raise RuntimeError(SECRET)
        return real(self, db, session_id, used, **kwargs)

    def text(*args, **kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(
        *(Spend, "record_usage", usage) if lost == "usage" else (chat, "append_text", text)
    )
    tail = (scripted.Charge("r2", ONE // 2), scripted.Charge("r3", ONE // 2))
    before, late = ((), tail) if after else ((*tail, scripted.Barrier("x")), ())  # ends by latch
    r, answer = play(rig, *_step(scripted.Delta("x"), scripted.Charge("r1", ONE), *before), *late)
    done = r.wait(answer)
    assert (done.state, r.hold(answer)[1:]) == ("interrupted", ("unknown", None, 1))
    assert _charge(r, "r3") == (r.hold(answer)[0], 0, Decimal("0.50"))
    assert r.clients[0].sessions[0]._handlers == {}
    r.until(lambda: not r.runner._tasks)
    assert [x.split(" [")[0] for x in _runner_log(caplog)] == ([line] if line else [])
    _no_secret(r, caplog)


def test_a_store_error_in_the_last_act_is_logged_once(rig, monkeypatch, caplog):
    """R22-6: the finish transaction rolled back; one category line, left to recovery."""
    caplog.set_level(logging.DEBUG)

    def rolled_back(*args, **kwargs):
        raise sqlite3.OperationalError(SECRET)

    monkeypatch.setattr(Spend, "finish", rolled_back)
    r, answer = play(rig, *_step())
    r.until(lambda: not r.runner._running)
    lines = [x.split(" [")[0] for x in _runner_log(caplog)]
    assert lines == ["IQ last act failed: OperationalError"]
    assert (r.message(answer).state, r.hold(answer)[1]) == ("sending", "held")


def _delta_events(r, answer):
    with r.store.read() as db:
        events = chat.events_after(db, answer.session_id, 0).events
    return [e.body for e in events if e.kind == "delta"]


def test_deltas_join_to_512_characters(rig):
    r, answer = play(rig, scripted.TurnStart("t1"), *[scripted.Delta("x")] * 600, scripted.Idle())
    assert r.wait(answer).state == "complete"
    assert [len(body) for body in _delta_events(r, answer)] == [512, 88]


def test_a_lone_delta_is_stored_by_the_timer(rig):
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.Delta("x"), scripted.Barrier("b"))
    start = time.monotonic()
    r.until(lambda: _delta_events(r, answer))
    assert time.monotonic() - start < 2.0 and r.message(answer).state == "streaming"
    r.clients[0].release("b")


def _wakes(r, answer):
    """An event set when a waiter blocked on the session's generation wakes."""
    seen, woke = r.waiters.generation(answer.session_id), threading.Event()
    threading.Thread(
        target=lambda: (r.waiters.wait(answer.session_id, seen, 5), woke.set()), daemon=True
    ).start()
    return woke


def test_waiters_wake_on_the_flush_and_on_the_last_act(rig):
    r, answer = play(
        rig, scripted.TurnStart("t1"), scripted.Delta("x"), scripted.Barrier("b"), scripted.Idle()
    )
    r.until(lambda: r.message(answer).state in ("sending", "streaming"))
    assert _wakes(r, answer).wait(1)  # the 0.2 s flush
    r.until(lambda: r.message(answer).state == "streaming")
    woke = _wakes(r, answer)
    r.clients[0].release("b")
    assert woke.wait(1)
    assert r.wait(answer).state == "complete"


@pytest.mark.parametrize(
    ("ending", "state"),
    [
        (scripted.Idle(), "complete"),
        (scripted.Fail("X"), "failed"),
        (scripted.Exit(), "interrupted"),
        (None, "stopped"),
    ],
)
def test_finish_is_called_once_per_message(rig, monkeypatch, ending, state):
    monkeypatch.setattr(runtime, "REPORTED_ERRORS", frozenset({"X"}))
    calls, real = [], Spend.finish

    def finish(self, db, message_id, *args, **kwargs):
        calls.append(message_id)
        return real(self, db, message_id, *args, **kwargs)

    monkeypatch.setattr(Spend, "finish", finish)
    r = rig({"Example question": script(scripted.TurnStart("t1"), ending or scripted.Idle())})
    answer = r.ask()
    if ending is None:
        with r.store.write() as db:
            r.spend.stop(db, answer.session_id, now=NOW)
    r.runner.start(answer.session_id, answer.id)
    assert r.wait(answer).state == state
    r.on_loop(lambda: None)
    assert calls == [answer.id]


def test_a_close_while_creation_waits_fails_unsent(rig):
    r, answer = play(rig, *_step(), create_barrier={"s1": "a"})
    r.until(lambda: r.clients and r.clients[0].created == 1)
    r.on_loop(lambda: r.clients[0]._close())
    _not_sent(r, answer)


def test_an_earlier_answers_late_charge_after_begin_send_books_on_the_running_message(rig):
    """R22-14/15 (D1537): one live subscription per SDK session, swapped at begin_send."""
    first = script(*_step(scripted.Charge("r1", ONE)))
    second = script(*_step(scripted.Barrier("x"), scripted.Charge("r2", 15 * ONE)))
    r = rig({"first": first, "second": second})
    one = r.go("first")
    assert r.wait(one).state == "complete"
    session = r.clients[0].sessions[0]
    two = r.go("second", one.session_id)
    r.until(lambda: r.message(two).state == "sending")
    r.on_loop(lambda: _deliver(session, _usage_event("late-1")))  # the first answer's 0.50
    r.clients[0].release("x")
    assert r.wait(two).state == "complete"
    assert _charge(r, "late-1") == (r.hold(two)[0], 0, Decimal("0.50"))
    assert r.settled(one) == ("settled", Decimal("1.00"))
    assert r.settled(two) == ("settled", Decimal("15.50"))
    assert r.total() == Decimal("16.50")
