"""Task 23 acceptance examples: ending a message early (scripted runtime, price 1.00)."""

import asyncio
import gc
import logging
import threading
import time
import weakref
from decimal import Decimal

import pytest
import test_iq_runner as base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, runner, runtime
from deploy_workflow.iq.spend import Spend

rig = base.rig
ONE, NOW, TERMINAL, SEND = base.ONE, base.NOW, base.TERMINAL, base.SEND
ABORT = FORCE = 0.4
BOUND = ABORT + FORCE + 0.25
SESSION_ID = "s1"


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


def _steps(*steps):
    return (scripted.TurnStart("t1"), *steps)


def _charges(count, *, keyed=True):
    return tuple(scripted.Charge(f"r{n}" if keyed else None, ONE) for n in range(1, count + 1))


def _play(rig, *steps, ack="before_return", **options):
    """One answer past its first authorisation, its script `steps`."""
    r = rig({"Example question": base.script(*_steps(*steps), ack=ack, **options)})
    answer = r.go()
    r.until(lambda: r.message(answer).state in ("sending", "streaming"))
    return r, answer


def _terminal(r, answer):
    return [s for s in r.states(answer) if s in TERMINAL]


def _inside_bound(r, condition):
    start = time.monotonic()
    r.until(condition)
    assert time.monotonic() - start < BOUND


def _running_ended(r, *answers):
    return lambda: all(r.message(x).state not in chat.RUNNING for x in answers)


def _as_account(r, account, text):
    with r.store.write() as db:
        r.spend.set_budget(db, account, Decimal("100.00"), base.MODEL, actor_id=7, now=NOW)
        session = chat.new_session(db, account, base.MODEL, context_bytes=0, now=NOW)
        sent = r.spend.send(db, session, rev=session.rev, text=text, **SEND)
    r.runner.start(sent.answer.session_id, sent.answer.id)
    return sent.answer


def _tasks(monkeypatch):
    """The task that ran each message's `_acquire`, and the one that made its last act."""
    seen = {"run": {}, "last": {}}
    acquire, last = runner.Runner._acquire, runner.Runner._last_act

    def spy_acquire(self, message_id):
        seen["run"][message_id] = asyncio.current_task()
        return acquire(self, message_id)

    def spy_last(self, message_id, session_id, end):
        seen["last"][message_id] = asyncio.current_task()
        return last(self, message_id, session_id, end)

    monkeypatch.setattr(runner.Runner, "_acquire", spy_acquire)
    monkeypatch.setattr(runner.Runner, "_last_act", spy_last)
    return seen


@pytest.mark.parametrize("notice", [True, False])
def test_a_terminated_shared_client_is_finished_by_each_runner(rig, monkeypatch, notice):
    """V-2, also with the close notice suppressed (end batch L16)."""
    if not notice:
        monkeypatch.setattr(scripted.ScriptedClient, "on_close", lambda self, handler: None)
    calls, seen = base._finish_spy(monkeypatch), _tasks(monkeypatch)
    quiet = base.script()
    scripts = {
        "a": quiet,
        "b": quiet,
        "c": base.script(*_steps(scripted.Delta("x"), scripted.Barrier("c"))),
    }
    r = rig(scripts, create_barrier={"s1": "a", "s2": "b"})
    a = r.go("a")
    r.until(lambda: r.clients and r.clients[0].created == 1)
    b = r.go("b")
    r.until(lambda: r.clients[0].created == 2)
    c = r.go("c")
    r.until(lambda: r.message(c).state == "streaming")
    assert r.runner.stop(a.session_id) is True
    _inside_bound(r, _running_ended(r, a, b, c))
    got = [(r.message(x).state, r.message(x).cause, r.hold(x)[1:]) for x in (a, b, c)]
    assert got == [
        ("stopped", None, ("released", None, 0)),
        ("failed", "not sent", ("released", None, 0)),
        ("interrupted", None, ("unknown", None, 1)),
    ]
    r.on_loop(lambda: None)
    assert sorted(calls) == sorted(x.id for x in (a, b, c))
    for x in (a, b, c):
        assert seen["last"][x.id] is seen["run"][x.id]
        assert len(_terminal(r, x)) == 1
    assert r.states(c)[:2] == ["saved", "sending"]  # never `saved` straight to `interrupted`
    assert r.clients[0].force_stopped == 1


def test_1a_14_runtime_made_requests(rig, monkeypatch):
    calls = base._finish_spy(monkeypatch)
    turns = [
        (
            scripted.TurnStart(f"t{n}"),
            scripted.Charge(f"r{2 * n - 1}", ONE),
            scripted.Charge(f"r{2 * n}", ONE),
        )
        for n in range(1, 9)
    ]
    steps = [step for turn in turns[:7] for step in turn] + list(turns[7][:2])
    r, one = _play(
        rig,
        *steps,
        scripted.Barrier("b"),
        scripted.Charge("r16", ONE),
        scripted.Barrier("c"),
        scripted.Idle(),
    )
    r.until(lambda: r.message(one).usage_events == 15)
    assert r.on_loop(lambda: r.clients[0].sessions[0].aborted) == 0  # R-2: not before the 16th
    r.clients[0].release("b")
    done = r.wait(one)
    assert (done.state, done.host_requests, done.usage_events) == ("capped", 1, 16)
    assert (r.clients[0].sessions[0].aborted, r.clients[0].force_stopped) == (1, 0)
    assert r.settled(one) == ("settled", Decimal("16.00"))
    assert calls == [one.id]


def test_1a_14_a_seventeenth_charge_arrives_before_the_acknowledgement(rig):
    steps = (*_charges(16), scripted.Barrier("b"), scripted.Charge("r17", ONE))
    r, answer = _play(rig, *steps, ack="after_return")
    r.until(lambda: r.clients[0].sessions[0].aborted == 1)
    assert r.message(answer).state == "streaming" or r.message(answer).state == "sending"
    r.clients[0].release("b")
    done = r.wait(answer)
    assert (done.state, done.host_requests, done.usage_events) == ("capped", 1, 17)
    assert r.settled(answer) == ("settled", Decimal("17.00"))
    with r.store.read() as db:
        assert [s.cause for s in r.spend.open_stops(db)] == ["charge above its hold"]


def test_sixteen_unkeyed_events_abort(rig):
    steps = (*_charges(16, keyed=False), scripted.Barrier("b"), scripted.Charge(None, ONE))
    r, answer = _play(rig, *steps, ack="after_return")
    r.until(lambda: r.clients[0].sessions[0].aborted == 1)
    r.clients[0].release("b")
    done = r.wait(answer)
    assert (done.state, done.usage_events, r.clients[0].sessions[0].aborted) == ("capped", 17, 1)
    assert (r.hold(answer)[1], r.total()) == ("unknown", Decimal("16.00"))
    with r.store.read() as db:
        assert db.execute("SELECT count(*) FROM charges").fetchone()[0] == 0  # R-2


def _streaming(r, answer, usage):
    r.until(lambda: (m := r.message(answer)).usage_events == usage and bool(m.body))


def test_stop_keeps_the_text_and_settles_by_the_rule(rig, monkeypatch):
    calls = base._finish_spy(monkeypatch)
    steps = (scripted.Delta("Leverage "), scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r, answer = _play(rig, *steps)
    _streaming(r, answer, 1)
    woke = base._wakes(r, answer)
    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    assert (done.state, done.body, r.settled(answer)) == (
        "stopped",
        "Leverage ",
        ("settled", Decimal("1.00")),
    )
    assert woke.wait(1) and calls == [answer.id]  # a blocked waiter wakes, with no polling


def test_1a_16_stopped_with_an_incomplete_charge(rig):
    steps = (scripted.Charge("r1", ONE), scripted.Charge("r2", ONE, status="partial"))
    r, answer = _play(rig, *steps, scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 2)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    assert (r.hold(answer)[1], r.total()) == ("unknown", Decimal("16.00"))


def test_stop_before_the_first_authorisation_sends_nothing(rig, monkeypatch):
    calls = base._finish_spy(monkeypatch)
    r = rig({"Example question": base.script(*_steps())}, create_barrier={SESSION_ID: "a"})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    held = r.message(answer)
    assert (held.state, held.stop_requested, r.hold(answer)[1]) == ("saved", True, "held")
    assert _terminal(r, answer) == [] and calls == []
    r.clients[0].release("a")
    done = r.wait(answer)
    session = r.clients[0].sessions[0]
    assert (session.sent, session.requests, done.state) == ([], 0, "stopped")
    assert (r.hold(answer)[1], r.total(), _terminal(r, answer)) == ("released", 0, ["stopped"])
    assert calls == [answer.id]


def _acknowledged(rig, monkeypatch, ack):
    calls = base._finish_spy(monkeypatch)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack=ack)
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    r.on_loop(lambda: None)
    assert (done.state, _terminal(r, answer), calls) == ("stopped", ["stopped"], [answer.id])
    assert (r.settled(answer), r.clients[0].force_stopped) == (("settled", Decimal("1.00")), 0)


def test_the_acknowledgement_before_abort_returns(rig, monkeypatch):
    _acknowledged(rig, monkeypatch, "before_return")


def test_the_acknowledgement_after_abort_returns(rig, monkeypatch):
    _acknowledged(rig, monkeypatch, "after_return")


def test_no_acknowledgement_terminates_the_runtime(rig, monkeypatch):
    calls, seen = base._finish_spy(monkeypatch), _tasks(monkeypatch)
    quiet = base.script(*_steps(scripted.Barrier("q"), scripted.Idle()))
    never = base.script(*_steps(scripted.Barrier("q")), ack="never")
    r = rig({"stopped": never, "sibling": quiet, "other": quiet})
    one, sibling = r.go("stopped"), r.go("sibling")
    other = _as_account(r, 2, "other")
    for x in (one, sibling, other):
        r.until(lambda x=x: r.message(x).state in ("sending", "streaming"))
    assert r.runner.stop(one.session_id) is True
    _inside_bound(r, lambda: r.clients[0].force_stopped == 1)
    _inside_bound(r, _running_ended(r, one, sibling))
    assert (r.message(one).state, r.hold(one)[1:]) == ("stopped", ("unknown", None, 1))
    assert (r.message(sibling).state, r.hold(sibling)[1:]) == ("interrupted", ("unknown", None, 1))
    assert (r.message(other).state, r.clients[1].force_stopped) == ("sending", 0)
    assert all(seen["last"][x.id] is seen["run"][x.id] for x in (one, sibling))
    r.clients[1].release("q")
    assert r.wait(other).state == "complete"
    assert sorted(calls) == sorted(x.id for x in (one, sibling, other))


def test_an_unacknowledged_abort_after_complete_usage_stays_unknown(rig):
    steps = (scripted.Charge("r1", ONE, "stop"), scripted.Barrier("b"))
    r = rig(
        {
            "acked": base.script(*_steps(*steps)),
            "never": base.script(*_steps(*steps), ack="never"),
        }
    )
    acked, never = r.go("acked"), r.go("never")
    for x in (acked, never):
        r.until(lambda x=x: r.message(x).usage_events == 1)
        assert r.runner.stop(x.session_id) is True
        assert r.wait(x).state == "stopped"
    assert r.settled(acked) == ("settled", Decimal("1.00"))  # Q-5
    assert r.hold(never)[1:] == ("unknown", None, 1)
    assert r.total() == Decimal("17.00")


def test_a_force_stop_that_hangs_leaves_the_runtime_unusable(rig, caplog):
    caplog.set_level(logging.DEBUG)
    r, answer = _play(rig, scripted.Barrier("b"), ack="never", force_stop_hangs=True)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    assert (r.host.unusable(1), r.hold(answer)[1:]) == (True, ("unknown", None, 1))
    again = r.go("again")
    done = r.wait(again)
    assert (done.state, done.cause, r.hold(again)[1]) == ("failed", "not sent", "released")
    assert r.total() == Decimal("16.00")
    assert sum("IQ runtime is unusable" in x.getMessage() for x in caplog.records) == 1
    lines = [x.getMessage() for x in caplog.records if x.name == "deploy_workflow.iq.runner"]
    assert lines.count("IQ set-up failed (RuntimeUnavailable).") == 1  # R23-12


def test_a_send_during_cleanup_after_stop_is_refused_then_succeeds(rig, monkeypatch):
    calls, order = base._finish_spy(monkeypatch), []
    finish = Spend.finish

    def traced_finish(self, db, message_id, *args, **kwargs):
        order.append(("finish", message_id))
        return finish(self, db, message_id, *args, **kwargs)

    monkeypatch.setattr(Spend, "finish", traced_finish)
    for name in ("send", "abort", "disconnect"):
        real = getattr(scripted.ScriptedSession, name)

        async def traced(self, *args, name=name, real=real):
            order.append((name, self.session_id))
            return await real(self, *args)

        monkeypatch.setattr(scripted.ScriptedSession, name, traced)
    first = base.script(*_steps())
    scripts = {
        "Example question": first,
        "B": base.script(*_steps(scripted.Charge("rb", ONE), scripted.Idle())),
    }
    r = rig(scripts, create_barrier={SESSION_ID: "a"})
    a = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(a.session_id) is True
    with r.store.write() as db, pytest.raises(chat.Running):
        session = chat.session(db, a.session_id)
        r.spend.send(db, session, rev=session.rev, text="B", **SEND)
    with r.store.read() as db:
        assert len(chat.transcript(db, a.session_id)) == 2  # nothing stored
    r.clients[0].release("a")
    assert r.wait(a).state == "stopped"
    assert (r.hold(a)[1], _terminal(r, a)) == ("released", ["stopped"])
    b = r.go("B", a.session_id)
    assert r.wait(b).state == "complete"
    with r.store.read() as db:
        own = chat.session(db, a.session_id)
    assert own.sdk_session_id == "s2" and own.generation == 2
    assert base._charge(r, "rb") == (r.hold(b)[0], 0, Decimal("1.00"))
    assert r.settled(b) == ("settled", Decimal("1.00"))
    after = order[order.index(("finish", a.id)) + 1 :]
    assert SESSION_ID not in [
        who for _, who in after
    ]  # A made no SDK call after its terminal event
    assert ("send", SESSION_ID) not in order
    assert [x for x in calls if x in (a.id, b.id)] == [a.id, b.id]


@pytest.mark.parametrize("hangs", [False, True])
def test_a_stopped_setup_that_never_returns_ends_by_the_unusable_rule(rig, hangs):
    setup = base.script(force_stop_hangs=hangs)
    r = rig(
        {"Example question": base.script(*_steps()), "": setup}, create_barrier={SESSION_ID: "a"}
    )
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    _inside_bound(r, lambda: r.clients[0].force_stopped == 1)
    _inside_bound(r, _running_ended(r, answer))
    assert (r.message(answer).state, r.hold(answer)[1], r.total()) == ("stopped", "released", 0)
    assert r.host.unusable(1) is hangs
    if hangs:
        again = r.go("again")
        assert (r.wait(again).cause, r.hold(again)[1]) == ("not sent", "released")


def test_stop_before_generation_acquisition_ends_the_message(rig, monkeypatch):
    calls, gate, held = base._finish_spy(monkeypatch), threading.Event(), threading.Event()
    real = runner.Runner._acquire

    def late(self, message_id):
        held.set()
        gate.wait(base.WAIT)
        return real(self, message_id)

    monkeypatch.setattr(runner.Runner, "_acquire", late)
    r = rig({"Example question": base.script(*_steps(scripted.Idle()))})
    answer = r.go()
    assert held.wait(base.WAIT)
    assert r.runner.stop(answer.session_id) is True
    gate.set()
    done = r.wait(answer)
    r.on_loop(lambda: None)
    assert (done.state, r.clients, _terminal(r, answer)) == ("stopped", [], ["stopped"])
    assert (r.hold(answer)[1], r.total(), calls) == ("released", 0, [answer.id])
    monkeypatch.setattr(runner.Runner, "_acquire", real)
    assert r.wait(r.go(session_id=answer.session_id)).state == "complete"  # V-1


def test_a_stale_invocation_changes_nothing(rig):
    r = rig({"Example question": base.script(*_steps(scripted.Idle()))})
    answer = r.go()
    assert r.wait(answer).state == "complete"
    before = [r.dump(query) for query in base.TABLES]
    r.runner.start(answer.session_id, answer.id)
    r.on_loop(lambda: None)
    assert [r.dump(query) for query in base.TABLES] == before
    sessions = [x for c in r.clients for x in c.sessions]
    assert [x.sent for x in sessions] == [["Example question"]]


def test_stop_twice_is_one_transition(rig, monkeypatch):
    calls = base._finish_spy(monkeypatch)
    r = rig({"Example question": base.script(*_steps())}, create_barrier={SESSION_ID: "a"})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert (r.runner.stop(answer.session_id), r.runner.stop(answer.session_id)) == (True, True)
    r.clients[0].release("a")
    assert r.wait(answer).state == "stopped"
    r.on_loop(lambda: None)
    assert (_terminal(r, answer), calls) == (["stopped"], [answer.id])
    assert r.runner.stop(answer.session_id) is False


def test_stop_with_no_answer_running_is_false(rig):
    r = rig({})
    with r.store.write() as db:
        session = chat.new_session(db, 1, base.MODEL, context_bytes=0, now=NOW)
    assert r.runner.stop(session.id) is False
    assert r.runner.stop("no-such-session") is False


def _stop_when_streaming(r, answer):
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True


def test_a_forced_termination_wins_over_a_late_acknowledgement(rig, monkeypatch):
    """R23-3a: the acknowledgement arrives during `force_stop`, after `_ABORT_S`."""
    calls = base._finish_spy(monkeypatch)
    steps = (scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r, answer = _play(rig, *steps, ack="never", force_stop_hangs=True)
    r.until(lambda: r.message(answer).usage_events == 1)
    session = r.clients[0].sessions[0]
    r.on_loop(lambda: asyncio.get_running_loop().call_later(ABORT + 0.1, session._ack))
    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    r.on_loop(lambda: None)
    assert (done.state, r.clients[0].force_stopped) == ("stopped", 1)
    assert r.hold(answer)[1:] == ("unknown", None, 1)
    assert calls == [answer.id]


def test_a_sibling_going_idle_during_force_stop_is_interrupted(rig, monkeypatch):
    """R23-3b."""
    seen = _tasks(monkeypatch)
    never = base.script(*_steps(scripted.Barrier("q")), ack="never", force_stop_hangs=True)
    r = rig({"one": never, "two": base.script(*_steps(scripted.Barrier("q"), scripted.Idle()))})
    one, two = r.go("one"), r.go("two")
    for x in (one, two):
        r.until(lambda x=x: r.message(x).state in ("sending", "streaming"))
    session = next(x for x in r.clients[0].sessions if x.sent == ["two"])
    r.on_loop(
        lambda: asyncio.get_running_loop().call_later(ABORT + 0.1, session._emit, "session.idle")
    )
    assert r.runner.stop(one.session_id) is True
    _inside_bound(r, _running_ended(r, one, two))
    r.on_loop(lambda: None)
    assert (r.message(two).state, r.hold(two)[1:]) == ("interrupted", ("unknown", None, 1))
    assert seen["last"][two.id] is seen["run"][two.id]


def test_stop_during_client_start_ends_by_termination(rig, monkeypatch, caplog):
    """R23-5a: a Stop before the client is known."""
    caplog.set_level(logging.DEBUG)
    calls = base._finish_spy(monkeypatch)

    async def hang(self):
        self.started += 1
        await asyncio.Future()

    monkeypatch.setattr(scripted.ScriptedClient, "start", hang)
    r = rig({"Example question": base.script(*_steps())})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].started == 1)
    assert r.runner.stop(answer.session_id) is True
    _inside_bound(r, _running_ended(r, answer))
    assert (r.message(answer).state, r.hold(answer)[1], calls) == (
        "stopped",
        "released",
        [answer.id],
    )
    assert not any("TypeError" in x.getMessage() or x.exc_info for x in caplog.records)


def test_stop_while_the_client_is_retiring_ends_within_the_bound(rig, monkeypatch):
    """R23-5b (adversary P14): a send waits on an idle retirement, then Stop."""

    async def slow_stop(self):
        self.stopped += 1
        await asyncio.sleep(3.0)
        self._close()

    monkeypatch.setattr(scripted.ScriptedClient, "stop", slow_stop)
    done_script = base.script(*_steps(scripted.Idle()))
    r = rig({"first": done_script, "second": done_script}, idle_s=0.05)
    assert r.wait(r.go("first")).state == "complete"
    r.until(lambda: r.clients[0].stopped == 1)
    second = r.go("second")
    r.until(lambda: second.session_id in r.runner._latest)
    assert r.runner.stop(second.session_id) is True
    _inside_bound(r, _running_ended(r, second))
    assert (r.message(second).state, r.hold(second)[1]) == ("stopped", "released")


def test_stop_then_a_set_up_error_keeps_stopped(rig, monkeypatch):
    """R23-6a."""

    async def refuse(self, **options):
        self.created += 1
        await self._wait("a")
        raise ValueError("refused")

    monkeypatch.setattr(scripted.ScriptedClient, "create_session", refuse)
    r = rig({"Example question": base.script(*_steps())})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    r.clients[0].release("a")
    done = r.wait(answer)
    assert (done.state, done.cause, r.hold(answer)[1]) == ("stopped", None, "released")


def test_stop_then_transport_death_keeps_stopped_and_unknown(rig):
    """R23-6b."""
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    _stop_when_streaming(r, answer)
    r.on_loop(r.clients[0]._close)
    done = r.wait(answer)
    assert (done.state, r.hold(answer)[1:]) == ("stopped", ("unknown", None, 1))


def test_a_disconnect_that_hangs_after_stop_is_terminated(rig, monkeypatch):
    """R23-7 (invariants P7): the bound covers SDK calls made after the latch."""
    calls = base._finish_spy(monkeypatch)

    async def hang(self):
        await asyncio.Future()

    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", hang)
    r = rig({"Example question": base.script(*_steps())}, create_barrier={SESSION_ID: "a"})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    r.clients[0].release("a")
    _inside_bound(r, _running_ended(r, answer))
    assert (r.message(answer).state, r.hold(answer)[1], calls) == (
        "stopped",
        "released",
        [answer.id],
    )
    assert r.clients[0].force_stopped == 1


def test_an_abort_event_alone_acknowledges(rig, monkeypatch):
    """R23-8: PD-1a-41 counts an `abort` event as the acknowledgement."""

    def ack(self):
        if not self._client._closed:
            self._emit("abort", reason="user_initiated")

    monkeypatch.setattr(scripted.ScriptedSession, "_ack", ack)
    r = rig(
        {
            "stopped": base.script(*_steps(scripted.Charge("r1", ONE), scripted.Barrier("q"))),
            "sibling": base.script(*_steps(scripted.Barrier("q"), scripted.Idle())),
        }
    )
    one, sibling = r.go("stopped"), r.go("sibling")
    _stop_when_streaming(r, one)
    done = r.wait(one)
    assert (done.state, r.settled(one), r.clients[0].force_stopped) == (
        "stopped",
        ("settled", Decimal("1.00")),
        0,
    )
    assert r.message(sibling).state == "sending"
    r.clients[0].release("q")
    assert r.wait(sibling).state == "complete"


def test_a_sibling_blocked_in_send_is_woken_by_termination(rig, monkeypatch):
    """R23-11: `send` is awaited beside the terminated event."""
    real = scripted.ScriptedSession.send

    async def send(self, text):
        if text == "sibling":
            await asyncio.Future()
        return await real(self, text)

    monkeypatch.setattr(scripted.ScriptedSession, "send", send)
    seen = _tasks(monkeypatch)
    never = base.script(*_steps(scripted.Barrier("q")), ack="never")
    r = rig({"one": never, "sibling": base.script(*_steps())})
    one, sibling = r.go("one"), r.go("sibling")
    for x in (one, sibling):
        r.until(lambda x=x: r.message(x).state in ("sending", "streaming"))
    assert r.runner.stop(one.session_id) is True
    _inside_bound(r, _running_ended(r, one, sibling))
    r.on_loop(lambda: None)
    assert (r.message(sibling).state, r.hold(sibling)[1:]) == ("interrupted", ("unknown", None, 1))
    assert seen["last"][sibling.id] is seen["run"][sibling.id]


def test_a_retired_client_is_collectable(rig):
    """R23-15 (adversary P10): forced terminations leave no client pinned by the runner."""
    names = [f"q{n}" for n in range(3)]
    never = base.script(*_steps(scripted.Barrier("b")), ack="never")
    r = rig({name: never for name in names})
    refs = []
    for name in names:
        answer = r.go(name)
        r.until(lambda a=answer: r.message(a).state in ("sending", "streaming"))
        refs.append(weakref.ref(r.clients[-1]))
        assert r.runner.stop(answer.session_id) is True
        _inside_bound(r, _running_ended(r, answer))
    r.on_loop(lambda: None)
    r.clients.clear()
    r.on_loop(gc.collect)
    gc.collect()
    assert [ref() for ref in refs] == [None, None, None]
