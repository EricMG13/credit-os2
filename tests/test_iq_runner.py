"""Task 22 acceptance examples: the runner, played by the scripted runtime (test price 1.00)."""

import asyncio
import json
import logging
import os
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
    def __init__(self, tmp_path, scripts, **options):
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
        self.host = Runtime(make, tmp_path, {})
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


def test_1a_1_a_plain_answer_streams(rig):
    r, answer = play(
        rig,
        scripted.TurnStart("t1"),
        scripted.Delta("Leverage is "),
        scripted.Delta("2.1x."),
        scripted.Charge("r1", 175_000_000_000),
        scripted.Idle(),
    )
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
    r, answer = play(
        rig,
        scripted.TurnStart("t1"),
        scripted.Charge("r1", ONE),
        scripted.Charge("r2", ONE // 2),
        scripted.Idle(),
    )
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

    r, answer = play(
        rig,
        scripted.TurnStart("t1"),
        scripted.Announce("c1", "find_issuer"),
        scripted.Announce("c0", "find_issuer", turn="t0"),
        scripted.TurnStart("t2", agent_id="a1"),
        scripted.Idle(),
    )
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


@pytest.mark.parametrize("ending", [scripted.Fail("Y", SECRET), scripted.Exit()])
def test_an_unnamed_error_or_a_client_exit_is_runtime_death(rig, caplog, ending):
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


@pytest.mark.parametrize(
    ("attribute", "replacement"), [("start", _cannot_start), ("create_session", _lost_in_creation)]
)
def test_setup_failures_release_the_hold_and_fail_unsent(
    rig, monkeypatch, caplog, attribute, replacement
):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(scripted.ScriptedClient, attribute, replacement)
    r = rig({})
    answer = r.go()
    done = r.wait(answer)
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert r.hold(answer)[1] == "released"
    assert r.total() == Decimal(0)
    assert [s for s in r.states(answer) if s in TERMINAL] == ["failed"]
    assert sum(len(c.sessions) for c in r.clients) == 0
    _no_secret(r, caplog)


def test_a_message_stopped_before_begin_send_is_not_sent(rig):
    r, answer = play(rig, scripted.TurnStart("t1"), scripted.Idle(), create_barrier={"s1": "a"})
    r.until(lambda: r.clients and r.clients[0].created == 1)
    with r.store.write() as db:
        assert r.spend.stop(db, answer.session_id, now=NOW) is not None
    r.clients[0].release("a")
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert (done.state, done.host_requests) == ("stopped", 0)
    assert (session.sent, session.requests, session._handlers) == ([], 0, {})
    assert r.hold(answer)[1] == "released"
    assert r.total() == Decimal(0)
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
    r.runner.start(answer.session_id, answer.id)
    r.wait(answer)
    r.on_loop(lambda: None)
    sessions = [x for c in r.clients for x in c.sessions]
    if stopped:
        assert (r.message(answer).state, r.hold(answer)[1], sessions) == ("stopped", "released", [])
    else:
        assert [r.dump(query) for query in TABLES] == before
        assert [x.sent for x in sessions] == [["Example question"]]


def test_sub_agent_events_are_not_this_messages(rig):
    r, answer = play(
        rig,
        scripted.TurnStart("t1"),
        scripted.Delta("Own text."),
        scripted.AgentEvent("assistant.message_delta", "a1"),
        scripted.AgentEvent("assistant.turn_start", "a1"),
        scripted.AgentEvent("tool.execution_start", "a1"),
        scripted.AgentEvent("subagent.started", "a1"),
        scripted.AgentEvent("assistant.usage", "a1"),
        scripted.Idle(),
    )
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
    session = r.clients[0].sessions[0]
    hold_one = r.hold(one)[0]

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
