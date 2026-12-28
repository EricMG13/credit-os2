"""Task 26b acceptance examples: resume races (scripted runtime, price 1.00)."""

import asyncio
import contextlib
import logging
import os
import threading
import time
from decimal import Decimal

import pytest
import test_iq_runner as base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, runner, runtime
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.spend import Spend
from deploy_workflow.iq.store import Store

NOW = base.NOW
ABORT = FORCE = 0.4
BOUND = ABORT + FORCE + 1.0
SECRET = base.SECRET


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


class _Rig(base.Rig):
    """A runner stack on an existing folder, optionally initialising store and budget."""

    def __init__(self, tmp_path, scripts, *, fresh=True, **options):
        self.clients = []
        tools = options.pop("tools", ())
        inner = scripted.factory(lambda t: scripts.get(t, scripted.Script([])), **options)

        def make(request):
            self.clients.append(client := inner(request))
            return client

        if fresh:
            tmp_path.chmod(0o700)
            Store(tmp_path)
        self.store, self.waiters = ChatStore(tmp_path), chat.Waiters()
        self.spend = Spend(call=lambda model: Decimal("1.00"))
        self.host = runtime.Runtime(make, tmp_path, {}, idle_s=600.0)
        kw = {"system": base.SYSTEM, "clock": lambda: NOW, "tools": tools, "files": tmp_path}
        self.runner = runner.Runner(self.store, self.host, self.spend, self.waiters, **kw)
        if fresh:
            with self.store.write() as db:
                self.spend.set_budget(db, 1, Decimal("100.00"), base.MODEL, actor_id=7, now=NOW)


@pytest.fixture
def make_rig(tmp_path, monkeypatch):
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    made = []

    def build(scripts, *, tools=(), fresh=True, create_barrier=None):
        rig = _Rig(tmp_path, scripts, tools=tools, fresh=fresh, create_barrier=create_barrier)
        made.append(rig)
        return rig

    yield build
    for each in made:
        each.host.close()


def _recovered(make_rig, scripts=None, **options):
    rig = make_rig({} if scripts is None else scripts, fresh=False, **options)
    rig.runner.recover()
    return rig


async def _instant_terminate(self, account_id, client=None):
    return True


def _tool(run=lambda _a, _c: Labelled("ok", "public")):
    return runner.Tool(
        name="find_issuer",
        description="Find an issuer.",
        parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
        inbound=True,
        run=run,
    )


def _crash(rig, gate=None):
    """Drop the old runtime without letting its last act finish the running message."""
    rig.runner._last_act = lambda *_args, **_kwargs: None
    if rig.clients:
        rig.on_loop(lambda: rig.clients[0]._close())
    if gate is not None:
        gate.set()
    rig.until(lambda: not rig.runner._tasks)
    rig.host.close()


def _interrupted_with_call(make_rig, text="First"):
    entered, gate = threading.Event(), threading.Event()

    def slow(_args, _ctx):
        entered.set()
        assert gate.wait(base.WAIT)
        return Labelled("late", "public")

    call = scripted.Call("c1", "find_issuer", {"n": 1})
    steps = (scripted.TurnStart("t-old"), call, scripted.Idle())
    r1 = make_rig({text: base.script(*steps)}, tools=(_tool(slow),))
    ans1 = r1.go(text)
    assert entered.wait(base.WAIT)
    _crash(r1, gate)
    with r1.store.read() as db:
        sdk_id = chat.session(db, ans1.session_id).sdk_session_id
    return ans1, sdk_id


def _completed_chat(make_rig, text="First", *steps):
    script = base.script(*(steps or (scripted.TurnStart("t1"), scripted.Idle())))
    r1 = make_rig({text: script})
    ans1 = r1.go(text)
    assert r1.wait(ans1).state == "complete"
    with r1.store.read() as db:
        sdk_id = chat.session(db, ans1.session_id).sdk_session_id
    r1.host.close()
    return ans1, sdk_id


def _inside_bound(r, condition, start=None):
    started = time.monotonic() if start is None else start
    r.until(condition)
    assert time.monotonic() - started < BOUND


def _running_ended(r, *answers):
    return lambda: all(r.message(x).state not in chat.RUNNING for x in answers)


def _terminal(r, answer):
    return [s for s in r.states(answer) if s in base.TERMINAL]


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


def _trace_session_calls(monkeypatch):
    order = []
    finish = Spend.finish

    def traced_finish(self, db, message_id, *args, **kwargs):
        order.append(("finish", message_id))
        return finish(self, db, message_id, *args, **kwargs)

    monkeypatch.setattr(Spend, "finish", traced_finish)
    for name in ("send", "abort", "disconnect"):
        real = getattr(scripted.ScriptedSession, name)

        async def traced(self, *args, name=name, real=real):
            order.append((name, self.session_id, id(self)))
            return await real(self, *args)

        monkeypatch.setattr(scripted.ScriptedSession, name, traced)
    return order


@pytest.mark.parametrize("hangs", [False, True])
def test_an_unacknowledged_abort_at_resume_sends_nothing(make_rig, caplog, hangs):
    caplog.set_level(logging.DEBUG)
    ans1, sdk_id = _interrupted_with_call(make_rig)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    second = (scripted.TurnStart("t2"), scripted.Delta("Done."), scripted.Charge("r2", base.ONE))
    scripts = {
        "": base.script(ack="never", force_stop_hangs=hangs, on_resume=on_resume),
        "Second": base.script(*second, scripted.Idle()),
        "Third": base.script(scripted.TurnStart("t3"), scripted.Delta("After."), scripted.Idle()),
    }
    r2 = _recovered(make_rig, scripts, tools=(_tool(),))
    before_total = r2.total()
    start = time.monotonic()
    ans2 = r2.go("Second", ans1.session_id)
    _inside_bound(r2, lambda: r2.clients and r2.clients[0].force_stopped == 1, start)
    _inside_bound(r2, _running_ended(r2, ans2), start)
    done = r2.wait(ans2)
    session = r2.clients[0].sessions[0]
    assert (r2.clients[0].resumed, session.session_id, session.sent) == (1, sdk_id, [])
    assert session.aborted == 1 and "c1" not in session.answered
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert (r2.hold(ans2)[1], r2.total()) == ("released", before_total)
    assert r2.host.unusable(1) is hangs
    if hangs:
        with pytest.raises(runtime.RuntimeUnavailable) as caught:
            r2.host.run(r2.host.seat(1, base.MODEL)).result(base.WAIT)
        assert caught.value.reason == "unusable"
        again = r2.go("Third", ans1.session_id)
        done_again = r2.wait(again)
        got_again = (done_again.state, done_again.cause, r2.hold(again)[1])
        assert got_again == ("failed", "not sent", "released")
        assert r2.total() == before_total
        lines = [x.getMessage() for x in caplog.records if x.name == "deploy_workflow.iq.runner"]
        assert "IQ set-up failed (RuntimeUnavailable)." in lines


def test_transport_loss_during_resume_fails_unsent(make_rig, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    steps = (scripted.TurnStart("t1"), scripted.Charge("r1", base.ONE), scripted.Idle())
    ans1, sdk_id = _completed_chat(make_rig, "First", *steps)

    async def lost_resume(self, session_id, **options):
        raise runtime.RuntimeDied(SECRET)

    monkeypatch.setattr(scripted.ScriptedClient, "resume_session", lost_resume)
    r2 = _recovered(make_rig)
    before_total = r2.total()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
    assert (r2.hold(ans2)[1], r2.total()) == ("released", before_total)
    assert sum(len(c.sessions) for c in r2.clients) == 0
    assert _terminal(r2, ans2) == ["failed"]
    with r2.store.read() as db:
        current = chat.session(db, ans1.session_id)
        assert (current.state, current.sdk_session_id) == ("open", sdk_id)
    assert SECRET not in caplog.text + r2.dump()


def test_a_setup_refusal_leaves_the_chat_open(make_rig, monkeypatch):
    ans1, sdk_id = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())
    monkeypatch.setattr(runner, "_RESUME_S", 0.05)
    real_resume = scripted.ScriptedClient.resume_session
    errs = (runtime.RuntimeUnavailable("pause_in_force"), runtime.SeatUnavailable("not_listed"))
    failures = iter([*errs, "hang"])

    async def flaky_resume(self, session_id, **options):
        if (step := next(failures, None)) == "hang":
            await asyncio.Future()
        if step is not None:
            raise step
        return await real_resume(self, session_id, **options)

    monkeypatch.setattr(scripted.ScriptedClient, "resume_session", flaky_resume)
    f_d = (scripted.Delta("Resumed."), scripted.Charge("r5", base.ONE))
    fifth = base.script(scripted.TurnStart("t5"), *f_d, scripted.Idle())
    r2 = _recovered(make_rig, {"Fifth": fifth})
    before_total = r2.total()
    for text in ("Second", "Third", "Fourth"):
        ans = r2.go(text, ans1.session_id)
        done = r2.wait(ans)
        assert (done.state, done.cause, done.host_requests) == ("failed", "not sent", 0)
        assert (r2.hold(ans)[1], r2.total()) == ("released", before_total)
        with r2.store.read() as db:
            current = chat.session(db, ans1.session_id)
            assert (current.state, current.sdk_session_id) == ("open", sdk_id)
    monkeypatch.setattr(runner, "_RESUME_S", 5.0)
    ans5 = r2.go("Fifth", ans1.session_id)
    done5 = r2.wait(ans5)
    assert (done5.state, done5.body, done5.host_requests) == ("complete", "Resumed.", 1)
    assert r2.settled(ans5) == ("settled", Decimal("1.00"))
    session = r2.clients[0].sessions[0]
    assert (r2.clients[0].resumed, session.resumed, session.session_id) == (1, True, sdk_id)


@pytest.mark.parametrize("notice", [True, False])
def test_a_terminated_client_with_a_sibling_awaiting_resume(make_rig, monkeypatch, notice):
    if not notice:
        monkeypatch.setattr(scripted.ScriptedClient, "on_close", lambda self, handler: None)
    ans1, sdk_id = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())
    calls, seen = base._finish_spy(monkeypatch), _tasks(monkeypatch)
    quiet = base.script()
    c_script = base.script(scripted.TurnStart("tc"), scripted.Delta("x"), scripted.Barrier("c"))
    kw = {"create_barrier": {sdk_id: "b", "s2": "a"}}
    r2 = _recovered(make_rig, {"a": quiet, "b": quiet, "c": c_script}, **kw)
    b = r2.go("b", ans1.session_id)
    r2.until(lambda: r2.clients and r2.clients[0].resumed == 1)
    a = r2.go("a")
    r2.until(lambda: r2.clients[0].created == 1)
    c = r2.go("c")
    r2.until(lambda: r2.message(c).state == "streaming")
    start = time.monotonic()
    assert r2.runner.stop(a.session_id) is True
    _inside_bound(r2, _running_ended(r2, a, b, c), start)
    got = [(r2.message(x).state, r2.message(x).cause, r2.hold(x)[1:]) for x in (a, b, c)]
    assert got == [
        ("stopped", None, ("released", None, 0)),
        ("failed", "not sent", ("released", None, 0)),
        ("interrupted", None, ("unknown", None, 1)),
    ]
    r2.on_loop(lambda: None)
    assert sorted(calls) == sorted(x.id for x in (a, b, c))
    for x in (a, b, c):
        assert seen["last"][x.id] is seen["run"][x.id]
        assert _terminal(r2, x) == [r2.message(x).state]
    assert r2.states(c)[:2] == ["saved", "sending"]
    assert r2.clients[0].force_stopped == 1
    with r2.store.read() as db:
        assert chat.session(db, b.session_id).state == "open"


def test_transport_loss_after_authorisation_on_a_resumed_session(make_rig):
    ans1, sdk_id = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())
    s2 = (scripted.TurnStart("t2"), scripted.Charge("r2", base.ONE, "stop"), scripted.Dies())
    r2 = _recovered(make_rig, {"Second": base.script(*s2)})
    before_total = r2.total()
    ans2 = r2.go("Second", ans1.session_id)
    done = r2.wait(ans2)
    r2.until(lambda: r2.clients[0]._closed)
    r2.on_loop(lambda: None)
    assert (r2.clients[0].resumed, r2.clients[0].sessions[0].session_id) == (1, sdk_id)
    assert (done.state, done.cause, done.usage_events) == ("interrupted", None, 1)
    assert r2.states(ans2) == ["saved", "sending", "interrupted"]
    assert r2.hold(ans2)[1:] == ("unknown", None, 1)
    assert base._charge(r2, "r2") == (r2.hold(ans2)[0], 0, Decimal("1.00"))
    assert r2.total() == before_total + Decimal("16.00")


def test_a_send_after_a_stop_during_resume_gets_its_usage(make_rig, monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", 5.0)
    ans1, sdk_id = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())
    calls, order = base._finish_spy(monkeypatch), _trace_session_calls(monkeypatch)
    b_steps = (scripted.TurnStart("tb"), scripted.Charge("rb", base.ONE), scripted.Idle())
    a_s = base.script(scripted.TurnStart("ta"), scripted.Idle())
    r2 = _recovered(make_rig, {"A": a_s, "B": base.script(*b_steps)}, create_barrier={sdk_id: "a"})
    a = r2.go("A", ans1.session_id)
    r2.until(lambda: r2.clients and r2.clients[0].resumed == 1)
    assert r2.runner.stop(a.session_id) is True
    with r2.store.write() as db, pytest.raises(chat.Running):
        session = chat.session(db, a.session_id)
        r2.spend.send(db, session, rev=session.rev, text="B", **base.SEND)
    with r2.store.read() as db:
        assert len(chat.transcript(db, a.session_id)) == 4
    r2.clients[0].release("a")
    assert r2.wait(a).state == "stopped"
    assert (r2.hold(a)[1], _terminal(r2, a)) == ("released", ["stopped"])
    b = r2.go("B", a.session_id)
    done_b = r2.wait(b)
    assert (done_b.state, done_b.host_requests) == ("complete", 1)
    assert r2.settled(b) == ("settled", Decimal("1.00"))
    assert base._charge(r2, "rb") == (r2.hold(b)[0], 0, Decimal("1.00"))
    with r2.store.read() as db:
        own = chat.session(db, a.session_id)
        assert r2.spend.unattributed(db) == 0
    assert (own.sdk_session_id, own.generation) == (sdk_id, 3)
    session_a, session_b = r2.clients[0].sessions
    assert (session_a.sent, session_b.sent, bool(session_b._handlers)) == ([], ["B"], True)
    finish_a = order.index(("finish", a.id))
    before_a, after_a = order[:finish_a], order[finish_a + 1 :]
    assert ("disconnect", sdk_id, id(session_a)) in before_a
    assert id(session_a) not in [item[2] for item in after_a if len(item) == 3]
    assert ("disconnect", sdk_id, id(session_b)) not in after_a
    assert ("send", sdk_id, id(session_a)) not in order
    assert [x for x in calls if x in (a.id, b.id)] == [a.id, b.id]


def test_idle_abort_termination_waits_for_sibling_inflight_abort(make_rig, monkeypatch):
    ans1, sdk_id = _interrupted_with_call(make_rig)
    monkeypatch.setattr(runner, "_ABORT_S", 5.0)
    real_abort = scripted.ScriptedSession.abort
    abort_entered = threading.Event()

    async def traced_abort(self):
        if self.session_id != sdk_id:
            abort_entered.set()
            try:
                await asyncio.Future()
            finally:
                for _ in range(10):
                    await asyncio.sleep(0)
                order.append(("abort_end", self.session_id))
        return await real_abort(self)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", traced_abort)
    order = _trace_session_calls(monkeypatch)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    c_script = base.script(scripted.TurnStart("tc"), scripted.Delta("x"), scripted.Barrier("c"))
    b_script = base.script(scripted.TurnStart("tb"), scripted.Idle())
    scripts = {"": base.script(ack="never", on_resume=on_resume), "c": c_script, "b": b_script}
    # Register the resumed SDK ID before creating a sibling in the new runtime.
    r2 = _recovered(make_rig, scripts, tools=(_tool(),), create_barrier={sdk_id: "resume-b"})
    b = r2.go("b", ans1.session_id)
    r2.until(lambda: r2.clients and "resume-b" in r2.clients[0]._barriers)
    c = r2.go("c")
    r2.until(lambda: r2.message(c).state == "streaming")
    assert r2.runner.stop(c.session_id) is True
    assert abort_entered.wait(base.WAIT)
    monkeypatch.setattr(runner, "_ABORT_S", ABORT)
    start = time.monotonic()
    r2.clients[0].release("resume-b")
    _inside_bound(r2, _running_ended(r2, b, c), start)
    done_b, done_c = r2.wait(b), r2.wait(c)
    assert (done_b.state, done_b.cause, r2.hold(b)[1]) == ("failed", "not sent", "released")
    assert (done_c.state, done_c.cause) == ("stopped", None)
    assert r2.hold(c)[1:] == ("unknown", None, 1)
    s_c, s_b = r2.clients[0].sessions
    assert (s_b.session_id, s_b.aborted, s_b.sent) == (sdk_id, 1, [])
    assert s_c.session_id != sdk_id
    assert order.index(("abort_end", s_c.session_id)) < order.index(("finish", c.id))


def test_stop_terminating_during_resume_idle_abort_does_not_fail_next_send(make_rig, monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", 0.5)
    ans1, sdk_id = _interrupted_with_call(make_rig)
    started_idle: list[asyncio.Task[bool]] = []
    real_start_idle = runner.Runner._start_idle_abort

    def spy_start_idle(self, session_id, bound):
        real_start_idle(self, session_id, bound)
        if session_id == a.session_id and (task := self._idle_abort.get(session_id)) is not None:
            started_idle.append(task)

    monkeypatch.setattr(runner.Runner, "_start_idle_abort", spy_start_idle)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    b_steps = (scripted.TurnStart("tb"), scripted.Delta("After."), scripted.Charge("rb", base.ONE))
    idle_s = base.script(ack="never", on_resume=on_resume)
    scripts = {"": idle_s, "B": base.script(*b_steps, scripted.Idle())}
    r2 = _recovered(make_rig, scripts, tools=(_tool(),), create_barrier={sdk_id: "resuming"})
    a = r2.go("A", ans1.session_id)
    r2.until(lambda: r2.clients and r2.clients[0].resumed == 1)
    assert r2.runner.stop(a.session_id) is True
    r2.until(
        lambda: any(
            isinstance(t, asyncio.Task) and t.get_coro().__name__ == "_enforce"
            for t in r2.runner._tasks
        )
    )
    r2.host.run(asyncio.sleep(0.1)).result(base.WAIT)
    r2.clients[0].release("resuming")
    r2.until(lambda: bool(started_idle))
    idle_task = started_idle[0]
    done_a = r2.wait(a)
    assert (done_a.state, r2.hold(a)[1]) == ("stopped", "released")
    assert idle_task.cancelled()
    assert r2.on_loop(lambda: a.session_id not in r2.runner._idle_abort)
    on_resume.clear()
    b = r2.go("B", a.session_id)
    done_b = r2.wait(b)
    assert (done_b.state, done_b.body, done_b.host_requests) == ("complete", "After.", 1)
    assert r2.settled(b) == ("settled", Decimal("1.00"))


def test_concurrent_terminate_keeps_terminated_event_for_disconnect(make_rig, monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", 0.05)
    ans1, sdk_id = _interrupted_with_call(make_rig)
    real_disc, real_term = scripted.ScriptedSession.disconnect, runtime.Runtime.terminate
    t1_in, t2_in, gates, calls = threading.Event(), threading.Event(), {}, 0

    async def hanging_disc(self):
        return await asyncio.Future() if self.session_id == sdk_id else await real_disc(self)

    async def gated_term(self, account_id, client=None):
        nonlocal calls
        calls += 1
        if (idx := calls) <= 2:
            gates[idx] = asyncio.Event()
            (t1_in if idx == 1 else t2_in).set()
            await gates[idx].wait()
        return await real_term(self, account_id, client=client)

    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", hanging_disc)
    monkeypatch.setattr(runtime.Runtime, "terminate", gated_term)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    r2 = _recovered(make_rig, {"": base.script(ack="never", on_resume=on_resume)}, tools=(_tool(),))
    b = r2.go("b", ans1.session_id)
    assert t1_in.wait(base.WAIT)
    idle_task = r2.on_loop(lambda: r2.runner._idle_abort[b.session_id])
    c1 = r2.on_loop(lambda: r2.host._clients[1])
    term2 = r2.host.run(r2.runner._terminate(1, c1))
    assert t2_in.wait(base.WAIT)
    r2.on_loop(gates[1].set)
    done_b = r2.wait(b)
    assert (done_b.state, done_b.cause) == ("failed", "not sent") and not idle_task.cancelled()
    assert r2.on_loop(lambda: c1 in r2.runner._terminated and r2.runner._terminated[c1].is_set())
    r2.on_loop(gates[2].set)
    term2.result(base.WAIT)
    assert r2.on_loop(lambda: c1 not in r2.runner._terminated and c1 not in r2.runner._terminating)


def test_prestart_cancel_of_idle_abort_clears_state_for_next_send(make_rig):
    ans1, _ = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())
    b_steps = (scripted.TurnStart("tb"), scripted.Delta("Ok."), scripted.Charge("rb", base.ONE))
    a_script = base.script(scripted.TurnStart("ta"), scripted.Idle())
    r2 = _recovered(make_rig, {"A": a_script, "B": base.script(*b_steps, scripted.Idle())})
    assert r2.wait(r2.go("A", ans1.session_id)).state == "complete"

    async def prestart_cancel():
        sid = ans1.session_id
        waiter = asyncio.get_running_loop().create_future()
        r2.runner._idle_held.setdefault(sid, set()).add(waiter)
        r2.runner._start_idle_abort(sid, r2.runner._connected[sid].session)
        task = r2.runner._idle_abort[sid]
        task.cancel()
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        return waiter, task

    waiter, task = r2.host.run(prestart_cancel()).result(base.WAIT)
    assert waiter.cancelled() and task.cancelled()
    sid = ans1.session_id
    dicts = (r2.runner._idle_abort, r2.runner._idle_abort_acct, r2.runner._idle_held)
    assert r2.on_loop(lambda: all(sid not in d for d in dicts))
    b = r2.go("B", sid)
    done_b = r2.wait(b)
    assert (done_b.state, done_b.body, done_b.host_requests) == ("complete", "Ok.", 1)
    assert r2.settled(b) == ("settled", Decimal("1.00"))


def test_terminate_idle_waits_for_sibling_idle_abort(make_rig, monkeypatch):
    monkeypatch.setattr(runner, "_ABORT_S", 5.0)
    ans1, sdk_id = _interrupted_with_call(make_rig)
    finish_done: list[bool] = []
    real_finish = Spend.finish
    in_finally, release = threading.Event(), asyncio.Event()
    real_send = runner.Runner._send_idle_abort
    target_id: int | None = None
    idle_c: asyncio.Task[bool] | None = None
    c_session: scripted.ScriptedSession | None = None

    def spy_finish(self, db, message_id, *args, **kwargs):
        if message_id == target_id:
            finish_done.append(idle_c is not None and idle_c.done())
        return real_finish(self, db, message_id, *args, **kwargs)

    async def wrapped_send(self, connected, ack):
        try:
            return await real_send(self, connected, ack)
        finally:
            if connected.session is c_session:
                in_finally.set()
                await release.wait()

    monkeypatch.setattr(Spend, "finish", spy_finish)
    monkeypatch.setattr(runner.Runner, "_send_idle_abort", wrapped_send)
    monkeypatch.setattr(runtime.Runtime, "terminate", _instant_terminate)
    on_resume = [scripted.Call("c1", "find_issuer", {"n": 1}, turn="t-old")]
    c_steps = (scripted.TurnStart("tc"), scripted.Delta("x"), scripted.Barrier("c"))
    idle_s = base.script(ack="never", on_resume=on_resume)
    scripts = {"": idle_s, "c": base.script(*c_steps, ack="never")}
    r2 = _recovered(make_rig, scripts, tools=(_tool(),), create_barrier={sdk_id: "resume-b"})
    b = r2.go("b", ans1.session_id)
    r2.until(lambda: r2.clients and "resume-b" in r2.clients[0]._barriers)
    c = r2.go("c")
    target_id = c.id
    r2.until(lambda: r2.message(c).state == "streaming")
    c_session = r2.on_loop(lambda: r2.runner._connected[c.session_id].session)
    assert c_session.session_id != sdk_id
    r2.on_loop(lambda: r2.runner._start_idle_abort(c.session_id, c_session))
    idle_c = r2.on_loop(lambda: r2.runner._idle_abort[c.session_id])
    r2.until(lambda: c_session.aborted == 1)
    monkeypatch.setattr(runner, "_ABORT_S", 0.05)
    try:
        r2.clients[0].release("resume-b")
        assert in_finally.wait(base.WAIT)
        done_b = r2.wait(b)
        assert finish_done == []
    finally:
        r2.on_loop(release.set)
    done_c = r2.wait(c)
    assert (done_b.state, done_b.cause) == ("failed", "not sent")
    assert (done_c.state, done_c.cause) == ("interrupted", None)
    assert finish_done == [True]


def test_stale_idle_abort_unwind_keeps_next_send_waiter(make_rig, monkeypatch):
    ans1, _ = _completed_chat(make_rig, "First", scripted.TurnStart("t1"), scripted.Idle())

    async def hang_abort(self):
        await asyncio.Future()

    monkeypatch.setattr(scripted.ScriptedSession, "abort", hang_abort)
    monkeypatch.setattr(runtime.Runtime, "terminate", _instant_terminate)
    r2 = _recovered(make_rig, {"A": base.script(scripted.TurnStart("ta"), scripted.Idle())})
    assert r2.wait(r2.go("A", ans1.session_id)).state == "complete"

    async def scenario():
        sid = ans1.session_id
        connected = r2.runner._connected[sid]
        session = connected.session
        r2.runner._start_idle_abort(sid, session)
        task1 = r2.runner._idle_abort[sid]
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        await r2.runner._terminate(1, connected.client)
        assert sid not in r2.runner._idle_abort and not task1.done()
        waiter_b = asyncio.get_running_loop().create_future()
        r2.runner._idle_held.setdefault(sid, set()).add(waiter_b)
        with contextlib.suppress(asyncio.CancelledError):
            await task1
        kept = not waiter_b.cancelled() and waiter_b in r2.runner._idle_held.get(sid, ())
        waiter_b.cancel()
        r2.runner._closed(r2.runner._connected[sid].watch)
        late = asyncio.create_task(r2.runner._tool_handler(_tool(), sid, [session])(None))
        await asyncio.sleep(0)
        return kept, late.cancelled(), sid not in r2.runner._idle_held

    assert r2.host.run(scenario()).result(base.WAIT) == (True, True, True)


def test_stray_pre_tool_before_live_session_settles_abort_before_send(make_rig, monkeypatch):
    order = _trace_session_calls(monkeypatch)
    first = base.script(scripted.TurnStart("t1"), scripted.Idle())
    second = base.script(scripted.TurnStart("t2"), scripted.Delta("Done."), scripted.Idle())
    r = make_rig({"First": first, "Second": second}, tools=(_tool(),))
    a1 = r.go("First")
    assert r.wait(a1).state == "complete"
    session = r.clients[0].sessions[0]
    hook = session.options["hooks"]["on_pre_tool_use"]
    data = {"toolName": "find_issuer", "toolArgs": {"n": 1}}

    assert hook(data, {"session_id": "wrong-session"}) == {"permissionDecision": "deny"}
    assert hook(data, "not-a-mapping") == {"permissionDecision": "deny"}
    r.on_loop(lambda: None)
    assert session.aborted == 0
    assert r.on_loop(lambda: a1.session_id not in r.runner._idle_abort)

    real_settle = runner.Runner._settle_idle_aborts
    fired = False

    async def stray_before_settle(self, live, connected):
        nonlocal fired
        if live.session_id == a1.session_id and not fired:
            fired = True
            decision = hook(data, {"session_id": session.session_id})
            assert decision == {"permissionDecision": "deny"}
        return await real_settle(self, live, connected)

    monkeypatch.setattr(runner.Runner, "_settle_idle_aborts", stray_before_settle)
    a2 = r.go("Second", a1.session_id)
    done2 = r.wait(a2)
    assert (done2.state, done2.body, session.aborted) == ("complete", "Done.", 1)
    assert fired is True
    calls = [item[0] for item in order if item[0] in ("abort", "send")]
    assert calls == ["send", "abort", "send"]
