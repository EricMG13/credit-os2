"""Regression tests for IQ runner hardening (PR-IQ3 / B11)."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
from collections import OrderedDict
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
import test_iq_runner as base
import test_iq_runner_end as end_base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import chat, runner, runtime
from deploy_workflow.iq.chat import Labelled
from deploy_workflow.iq.spend import TOO_LONG, Hold, Sent, Spend

type MP = pytest.MonkeyPatch
type Cap = pytest.LogCaptureFixture
rig, ONE, ABORT, FORCE = base.rig, base.ONE, end_base.ABORT, end_base.ABORT
CLOSED_LOG = "IQ runtime already closed (unacknowledged end)."
TERM_LOG = "IQ runtime terminated (unacknowledged end)."


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch: MP) -> None:
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


def _drain(r: Any) -> None:
    def empty() -> bool:
        with r.runner._lock:
            return not r.runner._tasks

    r.until(empty)
    r.on_loop(lambda: None)


def _script(*steps: scripted.Step, **kw: Any) -> scripted.Script:
    return base.script(*end_base._steps(*steps), **kw)


def _raise(err: BaseException) -> Any:
    raise err


class _Locked:
    def __init__(self, lock: threading.Lock, inner: Any, failures: list[str]) -> None:
        self._lock, self._inner, self._failures = lock, inner, failures

    def _chk(self, op: str) -> None:
        if not self._lock.locked():
            self._failures.append(op)

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if name not in {"add", "discard", "get", "pop", "move_to_end", "popitem"}:
            return attr
        return lambda *a, **k: (self._chk(name), attr(*a, **k))[1]

    def __setitem__(self, k: Any, v: Any) -> None:
        self._chk("__setitem__")
        self._inner[k] = v

    def __delitem__(self, k: Any) -> None:
        self._chk("__delitem__")
        del self._inner[k]

    def __contains__(self, item: Any) -> bool:
        self._chk("__contains__")
        return item in self._inner

    def __len__(self) -> int:
        self._chk("__len__")
        return len(self._inner)


def test_b11_f1_last_act_waits_for_slow_abort_after_fast_terminate(
    rig: Any, monkeypatch: MP
) -> None:
    order: list[tuple[str, Any]] = []
    real_finish, real_term = Spend.finish, runtime.Runtime.terminate

    def spy_finish(s: Spend, db: Any, mid: int, *a: Any, **kw: Any) -> Any:
        order.append(("finish", mid))
        return real_finish(s, db, mid, *a, **kw)

    async def fast_term(s: runtime.Runtime, aid: int, *, client: Any = None) -> bool:
        ok = await real_term(s, aid, client=client)
        order.append(("terminated", aid))
        return ok

    async def slow_abort(self: scripted.ScriptedSession) -> None:
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            await asyncio.sleep(0.25)
            order.append(("abort_unwound", self.session_id))
            raise

    monkeypatch.setattr(Spend, "finish", spy_finish)
    monkeypatch.setattr(runtime.Runtime, "terminate", fast_term)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", slow_abort)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1)
    live = r.runner._latest[ans.session_id]
    assert r.runner.stop(ans.session_id) is True and r.wait(ans).state == "stopped"
    _drain(r)
    assert r.hold(ans)[1:] == ("unknown", None, 1) and live.finished.is_set()
    assert order == [("terminated", 1), ("abort_unwound", "s1"), ("finish", ans.id)]


@pytest.mark.parametrize("close_notice", [True, False])
def test_b11_f2_closed_client_termination_spares_replacement_client(
    rig: Any, monkeypatch: MP, caplog: Cap, close_notice: bool
) -> None:
    caplog.set_level(logging.DEBUG)
    real_abort, real_term = scripted.ScriptedSession.abort, runtime.Runtime.terminate
    s1: list[scripted.ScriptedSession] = []
    calls: list[tuple[int, Any]] = []

    async def hang_abort(self: scripted.ScriptedSession) -> None:
        if s1 and self is s1[0]:
            self.aborted += 1
            await asyncio.Future()
        await real_abort(self)

    async def spy_term(s: runtime.Runtime, aid: int, *, client: Any = None) -> bool:
        calls.append((aid, client))
        return await real_term(s, aid, client=client)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", hang_abort)
    if not close_notice:
        monkeypatch.setattr(scripted.ScriptedClient, "on_close", lambda _s, _h: None)
    one_s = _script(scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r = rig({"one": one_s, "healthy": _script(scripted.Idle())}, create_barrier={"s2": "c2"})
    one = r.go("one")
    r.until(lambda: r.message(one).usage_events == 1)
    c1 = r.runner._latest[one.session_id].client
    s1.append(r.clients[0].sessions[0])
    assert r.runner.stop(one.session_id) is True
    r.until(lambda: s1[0].aborted == 1)
    if close_notice:
        r.on_loop(r.clients[0]._close)
    else:
        assert r.host.run(r.host.terminate(1)).result(base.WAIT) is True
    r.until(lambda: 1 not in r.host._clients)
    monkeypatch.setattr(runtime.Runtime, "terminate", spy_term)
    two = r.go("healthy")
    r.until(lambda: len(r.clients) == 2 and r.clients[1].created == 1)
    c2 = r.clients[1]
    assert r.wait(one).state == "stopped" and calls == [(1, c1)]
    assert (c2.force_stopped, c2._closed, r.message(two).state) == (0, False, "saved")
    lines = end_base._runner_lines(caplog)
    assert CLOSED_LOG in lines and TERM_LOG not in lines
    c2.release("c2")
    assert r.wait(two).state == "complete" and c2.force_stopped == 0


def test_b11_f2_unacquired_live_termination_spares_active_replacement_client(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_cf, calls = runtime.Runtime.client_for, 0
    entered, release_first = asyncio.Event(), asyncio.Event()

    async def gated_cf(self: runtime.Runtime, aid: int, cid: str) -> runtime.IqClient:
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await release_first.wait()
        return await real_cf(self, aid, cid)

    monkeypatch.setattr(runtime.Runtime, "client_for", gated_cf)
    r = rig({"slow": _script(), "healthy": _script(scripted.Barrier("b2"), scripted.Idle())})
    one = r.go("slow")
    r.until(entered.is_set)
    two = r.go("healthy")
    r.until(lambda: r.message(two).state in ("sending", "streaming"))
    assert r.runner._latest[one.session_id].client is None
    assert r.runner.stop(one.session_id) is True and r.wait(one).state == "stopped"
    c0 = r.clients[0]
    assert (c0.force_stopped, c0._closed) == (0, False) and CLOSED_LOG in end_base._runner_lines(
        caplog
    )
    r.on_loop(release_first.set)
    c0.release("b2")
    assert r.wait(two).state == "complete"
    _drain(r)
    assert c0.force_stopped == 0


@pytest.mark.parametrize("mode", ["raise", "cancel"])
def test_b11_f3_beside_terminated_drains_abandoned_task(
    rig: Any, monkeypatch: MP, caplog: Cap, mode: str
) -> None:
    caplog.set_level(logging.DEBUG)
    started, release = asyncio.Event(), asyncio.Event()

    async def stubborn_send(self: scripted.ScriptedSession, _text: str) -> str:
        started.set()
        while True:
            try:
                await release.wait()
                raise ValueError(base.SECRET)
            except asyncio.CancelledError:
                if mode == "cancel":
                    raise

    monkeypatch.setattr(scripted.ScriptedSession, "send", stubborn_send)
    r = rig({"Example question": _script()})
    ans = r.go()
    r.until(started.is_set)
    assert r.runner.stop(ans.session_id) is True and r.wait(ans).state == "stopped"
    if mode == "raise":
        r.on_loop(release.set)
    _drain(r)
    msgs = [rec.getMessage() for rec in caplog.records]
    assert base.SECRET not in caplog.text
    assert not any("never retrieved" in m or "IQ runtime event loop failure" in m for m in msgs)
    late = [m for m in msgs if "IQ SDK call failed late" in m]
    assert late == (["IQ SDK call failed late (ValueError)."] if mode == "raise" else [])


def test_b11_f4_unsanitized_sdk_failure_type_name_is_normalized(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    cases = (
        ("_InternalTransportOops", "InternalTransportOops"),
        ("E" * 80, "E" * 64),
        ("___", "SdkError"),
        ("FooError\n", "FooError"),
        ("E" * 64 + "\n", "E" * 64),
    )
    real_send, err = scripted.ScriptedSession.send, [Exception]
    monkeypatch.setattr(
        scripted.ScriptedSession,
        "send",
        lambda s, t: real_send(s, t) if t == "ok" else _raise(err[0](base.SECRET)),
    )
    r = rig({**{f"b{i}": _script() for i in range(len(cases))}, "ok": _script(scripted.Idle())})
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("200.00"), base.MODEL, actor_id=7, now=base.NOW)
    for i, (name, expected) in enumerate(cases):
        err[0] = type(name, (Exception,), {})
        first = r.go(f"b{i}")
        done = r.wait(first)
        assert (done.state, done.cause) == ("failed", expected)
        assert any(f"IQ send failed ({name})." in rec.getMessage() for rec in caplog.records)
        assert r.wait(r.go("ok", first.session_id)).state == "complete"
    assert base.SECRET not in caplog.text


def test_b11_f5_locked_collections_across_threads_and_failures(rig: Any, monkeypatch: MP) -> None:
    r = rig({f"q{i}": _script(scripted.Idle()) for i in range(6)})
    with r.store.write() as db:
        r.spend.set_budget(db, 1, Decimal("200.00"), base.MODEL, actor_id=7, now=base.NOW)
    failures: list[str] = []
    running: set[Any] = set()
    tasks: set[Any] = set()
    for name, inner in (("_running", running), ("_tasks", tasks)):
        monkeypatch.setattr(r.runner, name, _Locked(r.runner._lock, inner, failures))
    monkeypatch.setattr(r.runner, "_latest", _Locked(r.runner._lock, {}, failures))
    monkeypatch.setattr(r.runner, "_identities", _Locked(r.runner._lock, OrderedDict(), failures))
    real_run = r.host.run
    monkeypatch.setattr(r.host, "run", lambda c: (c.close(), _raise(RuntimeError("closed"))))
    probe = r.ask("q0")
    with pytest.raises(RuntimeError):
        r.runner.start(probe.session_id, probe.id)
    assert probe.id not in running and not tasks

    done_fut: concurrent.futures.Future[None] = concurrent.futures.Future()
    done_fut.set_result(None)
    monkeypatch.setattr(r.host, "run", lambda c: (c.close(), done_fut)[1])
    r.runner.start(probe.session_id, probe.id)
    with r.runner._lock:
        r.runner._running.discard(probe.id)
    assert not tasks

    monkeypatch.setattr(r.host, "run", real_run)
    answers, gate = [r.ask(f"q{i}") for i in range(6)], threading.Barrier(6)

    def drive(a: Any) -> None:
        gate.wait(base.WAIT)
        r.runner.start(a.session_id, a.id)
        r.runner.identity_of(a.session_id)
        r.runner.stop(a.session_id)

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        list(pool.map(drive, answers))
    assert all(r.wait(a).state in ("complete", "stopped") for a in answers)
    [r.runner.identity_of(a.session_id) for a in answers]
    _drain(r)
    assert (failures, not running, not tasks) == ([], True, True)


def test_b11_f6_finished_live_evicted_and_identity_retained_bounded(
    rig: Any, monkeypatch: MP
) -> None:
    monkeypatch.setattr(runner, "_MAX_IDENTITIES", 2)
    ann = scripted.Announce("c1", "find_issuer")
    r = rig({f"q{i}": _script(ann, scripted.Barrier(f"b{i}"), scripted.Idle()) for i in range(3)})
    sessions: list[str] = []
    for i in range(3):
        ans = r.go(f"q{i}")
        r.until(lambda a=ans: r.message(a).state in ("sending", "streaming"))
        live = r.runner._latest[ans.session_id]
        r.clients[0].release(f"b{i}")
        assert r.wait(ans).state == "complete"
        r.on_loop(lambda: None)
        sessions.append(ans.session_id)
        assert ans.session_id not in r.runner._latest
        assert (live.prompt, live.abort_task, live.termination) == ("", None, None)
        assert (live.session, live.client) == (None, None)
    assert len(r.runner._identities) == 2 and r.runner.identity_of(sessions[0]) is None
    expected = runner.Identity(1, "u1", "i1", frozenset({"t1"}), frozenset({"c1"}))
    assert (r.runner.identity_of(sessions[1]), r.runner.identity_of(sessions[2])) == (expected,) * 2


@pytest.mark.parametrize("mode", ["false", "raise"])
def test_b11_f10_terminate_false_and_exception_logged(
    rig: Any, monkeypatch: MP, caplog: Cap, mode: str
) -> None:
    caplog.set_level(logging.DEBUG)
    real_terminate = runtime.Runtime.terminate

    async def fail_term(s: runtime.Runtime, aid: int, *, client: Any = None) -> bool:
        await real_terminate(s, aid, client=client)
        return False if mode == "false" else _raise(RuntimeError(base.SECRET))

    monkeypatch.setattr(runtime.Runtime, "terminate", fail_term)
    r, ans = end_base._play(rig, scripted.Barrier("b"), ack="never")
    assert r.runner.stop(ans.session_id) is True and r.wait(ans).state == "stopped"
    _drain(r)
    lines = end_base._runner_lines(caplog)
    assert base.SECRET not in caplog.text and TERM_LOG not in lines
    prefix = "IQ runtime termination failed" if mode == "false" else "IQ termination failed:"
    assert any(line.startswith(prefix) for line in lines)


def test_b11_f12_create_session_after_latch_is_disconnected(rig: Any, monkeypatch: MP) -> None:
    disconnected: list[str] = []
    real_create = scripted.ScriptedClient.create_session
    real_disc = scripted.ScriptedSession.disconnect
    r = rig({"q": _script(scripted.Idle())})

    async def create_after_latch(self: scripted.ScriptedClient, **opts: Any) -> Any:
        session = await real_create(self, **opts)
        [live.latch(live.death()) for live in r.runner._latest.values()]
        return session

    async def spy_disc(s: scripted.ScriptedSession) -> None:
        disconnected.append(s.session_id)
        await real_disc(s)

    monkeypatch.setattr(scripted.ScriptedClient, "create_session", create_after_latch)
    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", spy_disc)
    done = r.wait(r.go("q"))
    assert (done.state, done.cause, disconnected) == ("failed", "not sent", ["s1"])


def test_b11_f13_sync_abort_exception_is_caught_by_sdk_and_terminates(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(runtime._HostedSession, "abort", lambda _s: _raise(ValueError(base.SECRET)))
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1)
    assert r.runner.stop(ans.session_id) is True and r.wait(ans).state == "stopped"
    _drain(r)
    lines = base._runner_log(r, caplog)
    assert base.SECRET not in caplog.text and "IQ abort failed (ValueError)." in lines
    assert not any(line.startswith("IQ runner stopped") for line in lines)


def test_enforce_cancelled_during_termination_still_logs_termination_error(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    entered, release = asyncio.Event(), asyncio.Event()

    async def fail_term(_s: Any, _a: int, *, client: Any = None) -> bool:
        entered.set()
        await release.wait()
        raise RuntimeError(base.SECRET)

    monkeypatch.setattr(runtime.Runtime, "terminate", fail_term)
    r, ans = end_base._play(rig, scripted.Barrier("b"), ack="never")
    live = r.runner._latest[ans.session_id]
    assert r.runner.stop(ans.session_id) is True
    r.until(entered.is_set)

    def cancel_enforce() -> list[str]:
        with r.runner._lock:
            return [
                (t.cancel(), "ok")[1]
                for t in r.runner._tasks
                if (
                    isinstance(t, asyncio.Task)
                    and t is not live.termination
                    and getattr(t.get_coro(), "__name__", None) == "_enforce"
                )
            ]

    assert r.on_loop(cancel_enforce) == ["ok"]
    r.on_loop(release.set)
    assert r.wait(ans).state == "stopped"
    _drain(r)
    lines = end_base._runner_lines(caplog)
    assert base.SECRET not in caplog.text
    assert sum(line.startswith("IQ termination failed: RuntimeError") for line in lines) == 1
    assert not any("IQ runtime event loop failure" in rec.getMessage() for rec in caplog.records)


def test_b11_f7_and_unhashable_events_and_identity_errors_finish(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    finish_calls, real_send = base._finish_spy(monkeypatch), scripted.ScriptedSession.send

    async def bad_send(self: scripted.ScriptedSession, text: str) -> Any:
        return (await real_send(self, text), ["unhashable-send-id"])[1]

    monkeypatch.setattr(scripted.ScriptedSession, "send", bad_send)
    r = rig({"q1": _script(scripted.Barrier("b"), scripted.Idle()), "ok": _script(scripted.Idle())})
    ans = r.go("q1")
    r.until(lambda: r.message(ans).state in ("sending", "streaming"))
    live, session = r.runner._latest[ans.session_id], r.clients[0].sessions[0]
    events = (
        ("assistant.message_delta", {"deltaContent": None, "messageId": "m1"}),
        ("assistant.message_delta", {"deltaContent": "", "messageId": "m1"}),
        ("user.message", {"messageId": None, "interactionId": "i9"}),
        ("assistant.turn_start", {"turnId": ["t-bad"], "interactionId": ["i-bad"]}),
        ("assistant.message", {"turnId": {"t": 1}, "toolRequests": [{"toolCallId": ["c"]}, 1]}),
        ("tool.execution_start", {"toolCallId": ["c-bad"], "turnId": ["t-bad"]}),
    )

    def deliver() -> None:
        for kind, payload in events:
            data = SimpleNamespace(to_dict=lambda p=payload: p)
            ns = SimpleNamespace(type=SimpleNamespace(value=kind), agent_id=None, data=data)
            base._deliver(session, ns)

    r.on_loop(deliver)
    assert None not in live.users and not live.lost and live.send_id is None
    assert r.message(ans).state == "sending"
    r.clients[0].release("b")
    assert r.wait(ans).state == "complete" and r.states(ans) == ["saved", "sending", "complete"]
    _drain(r)
    assert len(finish_calls) == 1 and r.hold(ans)[1] == "unknown"
    assert r.runner.identity_of(ans.session_id) == runner.Identity(
        1, None, None, frozenset(), frozenset()
    )
    monkeypatch.setattr(runner.Runner, "_record_identity", lambda _s, _l: _raise(RuntimeError("x")))
    assert r.wait(ans2 := r.go("ok")).state == "complete"
    _drain(r)
    assert len(finish_calls) == 2 and r.hold(ans2)[1] == "unknown" and not r.runner._latest
    assert any("IQ runner stopped" in rec.getMessage() for rec in caplog.records)


def test_terminate_none_client_wakes_pending_client_siblings(rig: Any, monkeypatch: MP) -> None:
    started, release_force = asyncio.Event(), asyncio.Event()

    async def slow_send(self: scripted.ScriptedSession, _text: str) -> Any:
        started.set()
        await asyncio.Future()

    async def gated_force_stop(self: scripted.ScriptedClient) -> None:
        self.force_stopped += 1
        await release_force.wait()
        self._close()

    monkeypatch.setattr(scripted.ScriptedSession, "send", slow_send)
    monkeypatch.setattr(scripted.ScriptedClient, "force_stop", gated_force_stop)
    monkeypatch.setattr(runtime, "_FORCE_S", 2.0)
    r = rig({"q": _script()})
    sibling = r.go("q")
    r.until(started.is_set)
    retire = r.host.run(r.host.terminate(1))
    r.until(lambda: r.host.pending_client(1) is not None)
    term = r.host.run(r.runner._terminate(1, None))
    assert r.wait(sibling).state == "interrupted"
    r.on_loop(release_force.set)
    term.result(base.WAIT)
    assert retire.result(base.WAIT) is True
    _drain(r)


def _make_live() -> runner._Live:
    hold = Hold(1, 1, 1, "2026-12", "m", 1, 1, 0, Decimal(1), None, None, "held", False)
    return runner._Live(
        message_id=1,
        session_id="s1",
        generation=1,
        account_id=1,
        model="m",
        cap=1,
        prompt="q",
        limit=1,
        hold=hold,
    )


_CLIENT_SENTINEL = SimpleNamespace(name="client")


def test_client_for_runs_on_runner_task_and_protects_client_from_idle_retirement(rig: Any) -> None:
    r = rig({"q": _script(scripted.Barrier("b"), scripted.Idle())}, idle_s=0.0)
    ans = r.go("q")
    r.until(lambda: "b" in r.clients[0]._barriers)
    hosted: Any = None

    async def check_idle_protection() -> None:
        nonlocal hosted
        hosted = r.host._clients[1]
        assert len(hosted.users) == 1
        (user,) = hosted.users
        assert not user.done() and getattr(user.get_coro(), "__name__", None) == "_run"
        await r.host.release_idle()
        assert hosted.retirement is None

    r.host.run(check_idle_protection()).result(base.WAIT)
    r.clients[0].release("b")
    assert r.wait(ans).state == "complete"
    _drain(r)
    assert hosted is not None and not hosted.users


def _direct_act(
    name: str, live: runner._Live, gate: asyncio.Future[Any], task: asyncio.Task[tuple[Any, int]]
) -> None:
    if name == "ready_first":
        gate.set_result(_CLIENT_SENTINEL)
    if name == "cancel_first":
        task.cancel()
    live.latch(runner._End("stopped"))
    if name == "latch_first":
        gate.set_result(_CLIENT_SENTINEL)
    elif name in ("latch_cancel", "swallow_ext"):
        task.cancel("EXT")


async def _run_direct_case(
    r: Any, monkeypatch: MP, case_name: str, *, swallow: bool = False
) -> asyncio.Task[tuple[Any, int]]:
    entered = asyncio.Event()
    gate: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
    expected: asyncio.Task[tuple[Any, int]] | None = None

    async def fake_client_for(_self: runtime.Runtime, _aid: int, _cid: str) -> Any:
        assert asyncio.current_task() is expected
        entered.set()
        try:
            return await gate
        except asyncio.CancelledError:
            if swallow:
                return _CLIENT_SENTINEL
            raise

    async def run_direct(live: runner._Live) -> tuple[Any, int]:
        me = asyncio.current_task()
        assert me is not None
        got = await r.runner._client_for(live)
        await asyncio.sleep(0)
        return got, me.cancelling()

    monkeypatch.setattr(runtime.Runtime, "client_for", fake_client_for)
    live = _make_live()
    expected = asyncio.create_task(run_direct(live))
    await entered.wait()
    _direct_act(case_name, live, gate, expected)
    return expected


def test_client_for_direct_same_tick_and_swallow_on_end(rig: Any, monkeypatch: MP) -> None:
    r = rig({"q": _script(scripted.Idle())})

    async def verify() -> None:
        cases: tuple[tuple[str, bool, Any], ...] = (
            ("ready_first", False, _CLIENT_SENTINEL),
            ("latch_first", False, None),
            ("unacquired", False, None),
            ("swallow_solo", True, _CLIENT_SENTINEL),
        )
        for name, swallow, expected in cases:
            task = await _run_direct_case(r, monkeypatch, name, swallow=swallow)
            got, cancelling = await task
            await asyncio.sleep(0)
            assert got is expected and cancelling == 0 and task.cancelling() == 0

    r.host.run(verify()).result(base.WAIT)
    _drain(r)


def test_client_for_direct_cancel_preserves_external_cancel(rig: Any, monkeypatch: MP) -> None:
    r = rig({"q": _script(scripted.Idle())})

    async def verify() -> None:
        cases = (("latch_cancel", False), ("cancel_first", False), ("swallow_ext", True))
        for name, swallow in cases:
            task = await _run_direct_case(r, monkeypatch, name, swallow=swallow)
            with pytest.raises(asyncio.CancelledError):
                await task
            assert task.cancelling() == 1

    r.host.run(verify()).result(base.WAIT)
    _drain(r)


@pytest.mark.parametrize(
    ("ack", "expected_hold"),
    [("never", "unknown"), ("before_return", "settled")],
)
def test_cr2_01_unacked_send_failure_after_stop_forces_unknown(
    rig: Any, monkeypatch: MP, caplog: Cap, ack: str, expected_hold: str
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, real_abort = scripted.ScriptedSession.send, scripted.ScriptedSession.abort
    release = asyncio.Event()

    async def failing_send(self: scripted.ScriptedSession, text: str) -> str:
        await real_send(self, text)
        await release.wait()
        raise ValueError(base.SECRET)

    async def release_on_abort(self: scripted.ScriptedSession) -> None:
        await real_abort(self)
        release.set()

    monkeypatch.setattr(scripted.ScriptedSession, "send", failing_send)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", release_on_abort)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack=ack)
    r.until(lambda: r.message(ans).usage_events == 1)
    assert r.runner.stop(ans.session_id) is True
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1]) == ("stopped", expected_hold)
    assert r.clients[0].force_stopped == (1 if ack == "never" else 0)
    assert r.total() == Decimal("16.00" if ack == "never" else "1.00")
    assert base.SECRET not in caplog.text


def test_cr2_02_cancelled_abort_does_not_strand_message_or_hold(rig: Any, monkeypatch: MP) -> None:
    async def cancelled_abort(self: scripted.ScriptedSession) -> None:
        self.aborted += 1
        raise asyncio.CancelledError

    monkeypatch.setattr(scripted.ScriptedSession, "abort", cancelled_abort)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1)
    assert r.runner.stop(ans.session_id) is True
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "stopped",
        ("unknown", None, 1),
        1,
    )
    assert not r.runner._latest


def test_cr2_03_buffered_deltas_flushed_before_tool_release_ceiling(rig: Any) -> None:
    tool = runner.Tool(
        name="find_issuer",
        description="Find an issuer.",
        parameters={"type": "object", "properties": {"n": {"type": "integer"}}},
        inbound=True,
        run=lambda _a, _c: Labelled("ok", "public"),
    )
    steps = (
        scripted.TurnStart("t1"),
        scripted.Delta("a" * 50),
        scripted.Call("c1", "find_issuer", {"n": 1}),
        scripted.Barrier("b"),
        scripted.Idle(),
    )
    r = rig({"q": base.script(*steps)})
    r.runner = runner.Runner(
        r.store,
        r.host,
        r.spend,
        r.waiters,
        system=base.SYSTEM,
        clock=lambda: base.NOW,
        tools=(tool,),
    )
    with r.store.write() as db:
        r.spend.set_settings(db, 2, 2, actor_id=7, now=base.NOW)
        sess = chat.new_session(db, 1, base.MODEL, context_bytes=3_137_651, now=base.NOW)
        sent = r.spend.send(db, sess, rev=sess.rev, text="q", **base.SEND)
    assert isinstance(sent, Sent)
    r.runner.start(sent.answer.session_id, sent.answer.id)
    done = r.wait(sent.answer)
    _drain(r)
    assert (done.state, done.cause, done.host_requests, done.body) == (
        "stopped",
        TOO_LONG,
        1,
        "a" * 50,
    )
    assert r.clients[0].sessions[0].answered == {}
    with r.store.read() as db:
        assert chat.session(db, sess.id).context_bytes == 3_137_702


def test_cr2_04_hanging_disconnect_after_terminal_latch_terminates(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", lambda _s: asyncio.Future())
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Fail("Boom", base.SECRET))
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "interrupted",
        ("unknown", None, 1),
        1,
    )
    assert base.SECRET not in caplog.text


def test_cr2_04_stop_recovers_wedged_teardown_after_terminal_latch(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, entered = scripted.ScriptedSession.send, asyncio.Event()

    async def hang_after_send(self: scripted.ScriptedSession, text: str) -> str:
        msg_id = await real_send(self, text)
        entered.set()
        await asyncio.Future()
        return msg_id

    monkeypatch.setattr(scripted.ScriptedSession, "send", hang_after_send)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Fail("Boom", base.SECRET))
    r.until(lambda: entered.is_set() and r.runner._latest[ans.session_id].end.done())
    assert r.runner.stop(ans.session_id) is True
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "interrupted",
        ("unknown", None, 1),
        1,
    )
    assert base.SECRET not in caplog.text


def test_stop_requested_before_stop_scheduled_handles_send_failure(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, real_stop = scripted.ScriptedSession.send, runner.Runner._stop
    entered, release, stop_gate = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def failing_send(self: scripted.ScriptedSession, text: str) -> str:
        await real_send(self, text)
        entered.set()
        await release.wait()
        raise ValueError(base.SECRET)

    async def gated_stop(self: runner.Runner, sid: str, mid: int) -> None:
        await stop_gate.wait()
        await real_stop(self, sid, mid)

    monkeypatch.setattr(scripted.ScriptedSession, "send", failing_send)
    monkeypatch.setattr(runner.Runner, "_stop", gated_stop)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1 and entered.is_set())
    assert r.runner.stop(ans.session_id) is True
    assert r.runner._latest[ans.session_id].early is None
    r.on_loop(release.set)
    r.until(lambda: r.runner._latest[ans.session_id].enforcing)
    r.on_loop(stop_gate.set)
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "stopped",
        ("unknown", None, 1),
        1,
    )
    assert base.SECRET not in caplog.text


def test_external_cancel_of_enforce_recovers_for_followup_stop(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, real_wait = scripted.ScriptedSession.send, runner.Runner._wait_for_finish
    entered, wait_entered = asyncio.Event(), asyncio.Event()

    async def hang_after_send(self: scripted.ScriptedSession, text: str) -> str:
        msg_id = await real_send(self, text)
        entered.set()
        await asyncio.Future()
        return msg_id

    async def gated_wait(self: runner.Runner, live: runner._Live, deadline: float) -> None:
        wait_entered.set()
        await real_wait(self, live, deadline)

    monkeypatch.setattr(scripted.ScriptedSession, "send", hang_after_send)
    monkeypatch.setattr(runner.Runner, "_wait_for_finish", gated_wait)
    monkeypatch.setattr(runner, "_FORCE_S", 2.0, raising=False)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Fail("Boom", base.SECRET))
    live = r.runner._latest[ans.session_id]
    r.until(lambda: entered.is_set() and live.end.done())
    assert r.runner.stop(ans.session_id) is True
    r.until(wait_entered.is_set)
    assert live.enforcing is True
    assert r.on_loop(lambda: live.enforce_task is not None and live.enforce_task.cancel()) is True
    r.until(lambda: not live.enforcing)
    assert not live.finished.is_set() and r.clients[0].force_stopped == 0
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)
    assert r.runner.stop(ans.session_id) is True
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "interrupted",
        ("unknown", None, 1),
        1,
    )
    assert base.SECRET not in caplog.text
    assert not any("IQ runner stopped" in rec.getMessage() for rec in caplog.records)


def test_send_child_cancelled_error_after_stop_terminates_and_forces_unknown(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, real_abort = scripted.ScriptedSession.send, scripted.ScriptedSession.abort
    release = asyncio.Event()

    async def cancelled_send(self: scripted.ScriptedSession, text: str) -> str:
        await real_send(self, text)
        await release.wait()
        raise asyncio.CancelledError(base.SECRET)

    async def release_on_abort(self: scripted.ScriptedSession) -> None:
        await real_abort(self)
        release.set()

    monkeypatch.setattr(scripted.ScriptedSession, "send", cancelled_send)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", release_on_abort)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1)
    assert r.runner.stop(ans.session_id) is True
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "stopped",
        ("unknown", None, 1),
        1,
    )
    assert 1 not in r.host._clients and base.SECRET not in caplog.text


def test_send_child_cancelled_error_without_stop_interrupts_and_evicts(
    rig: Any, monkeypatch: MP, caplog: Cap
) -> None:
    caplog.set_level(logging.DEBUG)
    real_send, release = scripted.ScriptedSession.send, asyncio.Event()

    async def cancelled_send(self: scripted.ScriptedSession, text: str) -> str:
        await real_send(self, text)
        await release.wait()
        raise asyncio.CancelledError(base.SECRET)

    monkeypatch.setattr(scripted.ScriptedSession, "send", cancelled_send)
    r, ans = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(ans).usage_events == 1 and ans.session_id in r.runner._connected)
    r.on_loop(release.set)
    done = r.wait(ans)
    _drain(r)
    assert (done.state, r.hold(ans)[1:], r.clients[0].force_stopped) == (
        "interrupted",
        ("unknown", None, 1),
        0,
    )
    assert ans.session_id not in r.runner._connected and base.SECRET not in caplog.text


def test_hanging_disconnect_tracks_sibling_idle_abort_before_last_act(
    rig: Any, monkeypatch: MP
) -> None:
    order: list[tuple[str, Any]] = []
    real_finish = Spend.finish
    real_disc = scripted.ScriptedSession.disconnect
    real_abort_idle = runner.Runner._abort_idle
    conn2_sid: list[str] = []
    abort_entered = asyncio.Event()

    def spy_finish(s: Spend, db: Any, mid: int, *a: Any, **kw: Any) -> Any:
        order.append(("finish", mid))
        return real_finish(s, db, mid, *a, **kw)

    async def slow_abort_idle(self: runner.Runner, sid: str, conn: Any) -> bool:
        abort_entered.set()
        try:
            return await real_abort_idle(self, sid, conn)
        except asyncio.CancelledError:
            await asyncio.sleep(0.25)
            order.append(("idle_abort_unwound", sid))
            raise

    async def hang_one_disc(self: scripted.ScriptedSession) -> None:
        if conn2_sid and self.session_id != conn2_sid[0]:
            await asyncio.Future()
        await real_disc(self)

    monkeypatch.setattr(Spend, "finish", spy_finish)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", lambda _s: asyncio.Future())
    monkeypatch.setattr(runner.Runner, "_abort_idle", slow_abort_idle)
    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", hang_one_disc)
    monkeypatch.setattr(runner, "_ABORT_S", 2.0, raising=False)
    monkeypatch.setattr(runner, "_FORCE_S", 0.05, raising=False)
    r = rig(
        {
            "init": _script(scripted.Idle()),
            "two": _script(scripted.Barrier("b2"), scripted.Idle()),
            "one": _script(scripted.Fail("Boom")),
        }
    )
    two_init = r.go("init")
    assert r.wait(two_init).state == "complete"
    two = r.go("two", two_init.session_id)
    r.until(lambda: "b2" in r.clients[0]._barriers)
    conn2 = r.runner._connected[two.session_id]
    conn2_sid.append(conn2.session.session_id)
    r.on_loop(lambda: r.runner._start_idle_abort(two.session_id, conn2.session))
    r.until(abort_entered.is_set)
    one = r.go("one")
    assert (r.wait(one).state, r.wait(two).state) == ("interrupted", "interrupted")
    _drain(r)
    unwound_idx = order.index(("idle_abort_unwound", two.session_id))
    assert unwound_idx < order.index(("finish", two.id))
