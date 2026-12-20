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


def _refuse(*_args, **_kwargs):
    raise OSError("disk")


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
    for name, key in (("_acquire", "run"), ("_last_act", "last")):
        real = getattr(runner.Runner, name)

        def spy(self, message_id, *args, real=real, key=key):
            seen[key][message_id] = asyncio.current_task()
            return real(self, message_id, *args)

        monkeypatch.setattr(runner.Runner, name, spy)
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
    turns = [(scripted.TurnStart(f"t{n}"), *_charges(2 * n)[-2:]) for n in range(1, 9)]
    *steps, last = [step for turn in turns for step in turn]
    r, one = _play(rig, *steps, scripted.Barrier("b"), last, scripted.Barrier("c"), scripted.Idle())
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


def test_stop_keeps_the_text_and_settles_by_the_rule(rig, monkeypatch):
    calls = base._finish_spy(monkeypatch)
    steps = (scripted.Delta("Leverage "), scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r, answer = _play(rig, *steps)
    r.until(lambda: (m := r.message(answer)).usage_events == 1 and bool(m.body))
    woke = base._wakes(r, answer)
    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    assert (done.state, done.body) == ("stopped", "Leverage ")
    assert r.settled(answer) == ("settled", Decimal("1.00"))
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
    calls, real = base._finish_spy(monkeypatch), scripted.ScriptedSession.abort

    async def abort(self):  # the call returns a moment after the acknowledgement (PD-1a-42)
        await real(self)
        await asyncio.sleep(0.1)
        calls.append("abort returned")

    if ack == "before_return":
        monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack=ack)
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    r.on_loop(lambda: None)
    first = ["abort returned"] if ack == "before_return" else []
    assert (done.state, _terminal(r, answer)) == ("stopped", ["stopped"])
    assert calls == [*first, answer.id]  # the abort call returned before the last act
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
        {"acked": base.script(*_steps(*steps)), "never": base.script(*_steps(*steps), ack="never")}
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
    assert SESSION_ID not in [who for _, who in after]  # no SDK call after A's terminal event
    assert ("send", SESSION_ID) not in order
    assert [x for x in calls if x in (a.id, b.id)] == [a.id, b.id]


@pytest.mark.parametrize("hangs", [False, True])
def test_a_stopped_setup_that_never_returns_ends_by_the_unusable_rule(rig, hangs):
    setup, done = base.script(force_stop_hangs=hangs), base.script(*_steps(scripted.Idle()))
    scripts = {"Example question": base.script(*_steps()), "": setup, "again": done}
    r = rig(scripts, create_barrier={SESSION_ID: "a", "s2": "z"})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    _inside_bound(r, lambda: r.clients[0].force_stopped == 1)
    _inside_bound(r, _running_ended(r, answer))
    assert (r.message(answer).state, r.hold(answer)[1], r.total()) == ("stopped", "released", 0)
    assert r.host.unusable(1) is hangs
    again = r.go("again")
    if hangs:
        assert (r.wait(again).cause, r.hold(again)[1]) == ("not sent", "released")
    else:  # the account's terminated event is gone: a creation that waits completes (P12b)
        r.until(lambda: len(r.clients) == 2 and r.clients[1].created == 1)
        r.clients[1].release("z")
        assert r.wait(again).state == "complete"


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


def test_a_forced_termination_wins_over_a_late_acknowledgement(rig, monkeypatch):  # R23-3a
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


def test_a_sibling_going_idle_during_force_stop_is_interrupted(rig, monkeypatch):  # R23-3b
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


def test_stop_during_client_start_ends_by_termination(rig, monkeypatch, caplog):  # R23-5a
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
    assert (r.message(answer).state, r.hold(answer)[1]) == ("stopped", "released")
    assert calls == [answer.id]
    assert not any("TypeError" in x.getMessage() or x.exc_info for x in caplog.records)


def test_stop_while_the_client_is_retiring_ends_within_the_bound(rig, monkeypatch):  # R23-5b
    async def slow_stop(self):
        self.stopped += 1
        await asyncio.sleep(3.0)
        self._close()

    monkeypatch.setattr(scripted.ScriptedClient, "stop", slow_stop)
    done_script = base.script(*_steps(scripted.Idle()))
    r = rig({"first": done_script, "second": done_script, "third": done_script}, idle_s=0.05)
    assert r.wait(r.go("first")).state == "complete"
    r.until(lambda: r.clients[0].stopped == 1)
    second, third = r.go("second"), r.go("third")
    r.until(lambda: {second.session_id, third.session_id} <= r.runner._latest.keys())
    assert r.runner.stop(second.session_id) is True
    _inside_bound(r, _running_ended(r, second))
    assert (r.message(second).state, r.hold(second)[1]) == ("stopped", "released")
    assert r.wait(third).state == "complete"  # on no terminated client: not latched (R23-18)
    assert [x.sent for x in r.clients[-1].sessions] == [["third"]]  # none for second (L3)


def test_stop_then_a_set_up_error_keeps_stopped(rig, monkeypatch):  # R23-6a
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


@pytest.mark.parametrize("loss", ["death", "lost"])
def test_stop_then_transport_death_keeps_stopped_and_unknown(rig, monkeypatch, loss):  # R23-6b
    steps = (scripted.Charge("r1", ONE), scripted.Delta("x"), scripted.Barrier("b"))
    r, answer = _play(rig, *steps, ack="never")
    r.until(lambda: r.message(answer).usage_events == 1)
    if loss == "lost":  # the text's timed flush fails after the Stop (invariants P11b)
        monkeypatch.setattr(chat, "append_text", _refuse)
    assert r.runner.stop(answer.session_id) is True
    if loss == "death":
        r.on_loop(r.clients[0]._close)
    done = r.wait(answer)
    assert (done.state, r.hold(answer)[1:]) == ("stopped", ("unknown", None, 1))


def test_a_disconnect_that_hangs_after_stop_is_terminated(rig, monkeypatch):  # R23-7
    calls = base._finish_spy(monkeypatch)
    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", lambda self: asyncio.Future())
    r = rig({"Example question": base.script(*_steps())}, create_barrier={SESSION_ID: "a"})
    answer = r.go()
    r.until(lambda: r.clients and r.clients[0].created == 1)
    assert r.runner.stop(answer.session_id) is True
    r.clients[0].release("a")
    _inside_bound(r, _running_ended(r, answer))
    assert (r.message(answer).state, r.hold(answer)[1]) == ("stopped", "released")
    assert (calls, r.clients[0].force_stopped) == ([answer.id], 1)


def test_an_abort_event_alone_acknowledges(rig, monkeypatch):  # R23-8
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
    r.until(lambda: r.message(one).usage_events == 1)
    assert r.runner.stop(one.session_id) is True
    done = r.wait(one)
    assert (done.state, r.clients[0].force_stopped) == ("stopped", 0)
    assert r.settled(one) == ("settled", Decimal("1.00"))
    assert r.message(sibling).state == "sending"
    r.clients[0].release("q")
    assert r.wait(sibling).state == "complete"


def test_a_sibling_blocked_in_send_is_woken_by_termination(rig, monkeypatch):  # R23-11
    real, calls = scripted.ScriptedSession.send, base._finish_spy(monkeypatch)

    async def send(self, text):
        if text == "sibling":
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                await asyncio.sleep(0.1)  # the cancelled call takes a moment to end
                calls.append("call ended")
                raise
        return await real(self, text)

    monkeypatch.setattr(scripted.ScriptedSession, "send", send)
    seen = _tasks(monkeypatch)
    never = base.script(*_steps(scripted.Barrier("q")), ack="never", force_stop_hangs=True)
    r = rig({"one": never, "sibling": base.script(*_steps())})
    one, sibling = r.go("one"), r.go("sibling")
    for x in (one, sibling):
        r.until(lambda x=x: r.message(x).state in ("sending", "streaming"))
    start = time.monotonic()
    assert r.runner.stop(one.session_id) is True
    r.until(_running_ended(r, sibling))
    assert time.monotonic() - start < ABORT + FORCE / 2  # woken before `terminate` returns
    r.until(_running_ended(r, one))
    assert time.monotonic() - start < BOUND
    r.on_loop(lambda: None)
    assert calls.index("call ended") < calls.index(sibling.id)  # its call ended first
    assert (r.message(sibling).state, r.hold(sibling)[1:]) == ("interrupted", ("unknown", None, 1))
    assert seen["last"][sibling.id] is seen["run"][sibling.id]


def test_a_retired_client_is_collectable(rig):  # R23-15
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


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        (-0.03, ("stopped", ("settled", Decimal("1.00")), 0, 0, "complete")),
        (0.01, ("stopped", ("unknown", None), 1, 1, "interrupted")),
    ],
)
def test_the_deadline_is_decided_on_the_latch(rig, monkeypatch, offset, expected):  # R23-17
    seen, real = {}, scripted.ScriptedSession.abort

    async def abort(self):
        seen["at"], seen["session"] = asyncio.get_running_loop().time(), self
        await real(self)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    never = base.script(*_steps(scripted.Charge("r1", ONE), scripted.Barrier("q")), ack="never")
    r = rig({"one": never, "two": base.script(*_steps(scripted.Barrier("q"), scripted.Idle()))})
    one, two = r.go("one"), r.go("two")
    r.until(lambda: r.message(one).usage_events == 1 and r.message(two).state != "saved")
    assert r.runner.stop(one.session_id) is True
    r.until(lambda: "at" in seen)

    def arm():  # the loop stalls across `_ABORT_S`; the acknowledgement is queued `offset` from it
        loop, at = asyncio.get_running_loop(), seen["at"] + ABORT
        loop.call_at(at - 0.05, time.sleep, 0.1)
        loop.call_at(at + offset, loop.call_soon, seen["session"]._ack)

    r.on_loop(arm)
    ended = (r.wait(one).state, r.settled(one), r.hold(one)[3], r.clients[0].force_stopped)
    r.clients[0].release("q")
    assert (*ended, r.wait(two).state) == expected


def test_a_last_act_written_in_a_stall_is_not_terminated(rig, monkeypatch):  # R23-7, q5
    real = chat.publish_sdk_session

    def stall(db, message_id, generation, sdk_id):
        if sdk_id == SESSION_ID:
            time.sleep(BOUND)  # a store write that holds the loop past both deadlines
        return real(db, message_id, generation, sdk_id)

    monkeypatch.setattr(chat, "publish_sdk_session", stall)
    quiet = base.script(*_steps(scripted.Charge("r2", ONE), scripted.Barrier("q"), scripted.Idle()))
    r = rig({"one": base.script(*_steps()), "two": quiet}, create_barrier={SESSION_ID: "a"})
    one = r.go("one")
    r.until(lambda: r.clients and r.clients[0].created == 1)
    two = r.go("two")
    r.until(lambda: r.message(two).usage_events == 1)
    assert r.runner.stop(one.session_id) is True
    r.clients[0].release("a")
    assert (r.wait(one).state, r.hold(one)[1]) == ("stopped", "released")
    r.clients[0].release("q")
    assert (r.wait(two).state, r.clients[0].force_stopped) == ("complete", 0)


def test_an_abort_that_never_returns_is_bounded(rig, monkeypatch):  # R23-22
    calls = base._finish_spy(monkeypatch)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", lambda self: asyncio.Future())
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(answer).usage_events == 1)
    start = time.monotonic()
    assert r.runner.stop(answer.session_id) is True
    r.until(_running_ended(r, answer))
    assert time.monotonic() - start < ABORT + FORCE / 2  # the abort call has its own bound
    r.on_loop(lambda: None)
    assert (r.wait(answer).state, r.hold(answer)[1:], r.clients[0].force_stopped) == (
        "stopped",
        ("unknown", None, 1),
        1,
    )
    assert calls == [answer.id]


def test_a_pending_abort_is_ended_by_the_termination(rig, monkeypatch, caplog):  # R23-23, PD-1a-42
    caplog.set_level(logging.DEBUG)
    calls, real = base._finish_spy(monkeypatch), scripted.ScriptedSession.abort
    seen = {}

    async def abort(self):  # acknowledges, then never returns
        await real(self)
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            seen["ended"] = time.monotonic()
            calls.append("abort ended")
            raise

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    start = time.monotonic()
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    r.on_loop(lambda: None)
    assert seen["ended"] - start >= ABORT + FORCE - 0.05  # not cancelled at the first deadline
    assert (r.settled(answer), r.clients[0].force_stopped) == (("settled", Decimal("1.00")), 1)
    assert calls == ["abort ended", answer.id]  # the termination ended it before the last act
    assert not [x for x in _runner_lines(caplog) if "late" in x]  # R23-27 (a): our own end is quiet


def _abort_then(monkeypatch, delay):
    """The scripted abort acknowledges, waits `delay`, then fails with an SDK error whose text is a
    secret."""
    real = scripted.ScriptedSession.abort

    async def abort(self):
        await real(self)
        await asyncio.sleep(delay)
        raise ValueError("SECRET-abort-text")

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)


def _runner_lines(caplog):
    return [x.getMessage() for x in caplog.records if x.name == "deploy_workflow.iq.runner"]


def test_an_abort_that_fails_late_is_logged_by_category(rig, monkeypatch, caplog):  # R23-25 (a)
    caplog.set_level(logging.DEBUG)
    _abort_then(monkeypatch, ABORT + FORCE / 2)  # after the abort deadline, before the termination
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    time.sleep(ABORT + FORCE)
    r.on_loop(lambda: None)
    lines = _runner_lines(caplog)
    assert [x for x in lines if "failed" in x] == [
        "IQ abort failed (TimeoutError).",
        "IQ abort failed late (ValueError).",
    ]
    assert "SECRET" not in caplog.text
    assert (r.message(answer).state, r.settled(answer)) == ("stopped", ("settled", Decimal("1.00")))


def test_an_abort_that_fails_in_time_is_logged_once(rig, monkeypatch, caplog):  # R23-25 (b)
    caplog.set_level(logging.DEBUG)
    _abort_then(monkeypatch, 0)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    time.sleep(ABORT + FORCE)
    r.on_loop(lambda: None)
    assert [x for x in _runner_lines(caplog) if "failed" in x] == ["IQ abort failed (ValueError)."]
    assert "SECRET" not in caplog.text


def test_the_last_act_follows_a_slow_termination(rig, monkeypatch):  # R23-26
    calls, real_end = base._finish_spy(monkeypatch), runtime.Runtime.terminate
    real_abort = scripted.ScriptedSession.abort

    async def abort(self):  # acknowledges, then never returns: the last act waits on it
        await real_abort(self)
        await asyncio.Future()

    async def slow(self, account_id, *, client=None):
        await asyncio.sleep(0.3)
        await real_end(self, account_id, client=client)
        calls.append("terminated")

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    monkeypatch.setattr(runtime.Runtime, "terminate", slow)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    r.on_loop(lambda: None)
    assert calls == ["terminated", answer.id]  # the last act waited for the termination


def test_a_client_that_dies_by_itself_during_a_pending_abort_is_logged(  # R23-27 (b)
    rig, monkeypatch, caplog
):
    caplog.set_level(logging.DEBUG)
    calls, real = base._finish_spy(monkeypatch), scripted.ScriptedSession.abort

    async def abort(self):  # acknowledges, then the client dies before our termination starts
        await real(self)
        await asyncio.sleep(ABORT + FORCE / 2)
        self._client._close()
        raise runtime.RuntimeDied("The IQ runtime connection closed.")

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    time.sleep(ABORT + FORCE)
    r.on_loop(lambda: None)
    assert [x for x in _runner_lines(caplog) if "late" in x] == [
        "IQ abort failed late (RuntimeDied)."
    ]
    assert (r.message(answer).state, r.settled(answer), calls) == (
        "stopped",
        ("settled", Decimal("1.00")),
        [answer.id],
    )


def test_a_host_shutdown_during_a_pending_abort_is_quiet(rig, monkeypatch, caplog):  # R23-27 (c)
    caplog.set_level(logging.DEBUG)
    real = scripted.ScriptedSession.abort

    async def abort(self):  # acknowledges, then never returns
        await real(self)
        await asyncio.Future()

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    time.sleep(ABORT + FORCE / 2)  # the abort is pending past its deadline
    r.host.close()
    lines = [x.getMessage() for x in caplog.records]  # the loop failure is logged by the runtime
    assert not [x for x in lines if "late" in x or "event loop failure" in x]


def test_an_abort_killed_by_our_termination_is_quiet(rig, monkeypatch, caplog):  # R23-27 (a)
    caplog.set_level(logging.DEBUG)
    calls, real = base._finish_spy(monkeypatch), scripted.ScriptedSession.abort

    async def abort(self):  # acknowledges, then our termination kills it: RuntimeDied
        await real(self)
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            raise runtime.RuntimeDied("The IQ runtime connection closed.") from None

    monkeypatch.setattr(scripted.ScriptedSession, "abort", abort)
    r, answer = _play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"))
    r.until(lambda: r.message(answer).usage_events == 1)
    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    r.on_loop(lambda: None)
    assert not [x for x in _runner_lines(caplog) if "late" in x]
    assert (r.settled(answer), r.clients[0].force_stopped, calls) == (
        ("settled", Decimal("1.00")),
        1,
        [answer.id],
    )
