"""Regression tests for IQ runner hardening (PR-IQ3 / B11)."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
from types import SimpleNamespace
from typing import Any

import pytest
import test_iq_runner as base
import test_iq_runner_end as end_base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import runner, runtime
from deploy_workflow.iq.spend import Spend

rig, ONE = base.rig, base.ONE
ABORT = FORCE = end_base.ABORT


@pytest.fixture(autouse=True)
def _short_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "_ABORT_S", ABORT, raising=False)
    monkeypatch.setattr(runtime, "_FORCE_S", FORCE)
    monkeypatch.setattr(runner, "_FORCE_S", FORCE, raising=False)


def test_b11_f1_last_act_waits_for_slow_abort_after_fast_terminate(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    order: list[tuple[str, Any]] = []
    real_finish = Spend.finish
    real_terminate = runtime.Runtime.terminate

    def traced_finish(self: Spend, db: Any, message_id: int, *args: Any, **kwargs: Any) -> Any:
        order.append(("finish", message_id))
        return real_finish(self, db, message_id, *args, **kwargs)

    async def fast_terminate(self: runtime.Runtime, account_id: int, *, client: Any = None) -> bool:
        ok = await real_terminate(self, account_id, client=client)
        order.append(("terminated", account_id))
        return ok

    async def slow_unwind_abort(self: scripted.ScriptedSession) -> None:
        try:
            await asyncio.Future()
        except asyncio.CancelledError:
            await asyncio.sleep(0.25)
            order.append(("abort_unwound", self.session_id))
            raise

    monkeypatch.setattr(Spend, "finish", traced_finish)
    monkeypatch.setattr(runtime.Runtime, "terminate", fast_terminate)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", slow_unwind_abort)

    r, answer = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(answer).usage_events == 1)
    live = r.runner._latest[answer.session_id]

    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    r.until(lambda: not r.runner._tasks)
    r.on_loop(lambda: None)

    assert done.state == "stopped"
    assert r.hold(answer)[1:] == ("unknown", None, 1)
    assert live.finished.is_set()
    assert order.index(("terminated", 1)) < order.index(("abort_unwound", "s1"))
    assert order.index(("abort_unwound", "s1")) < order.index(("finish", answer.id))


@pytest.mark.parametrize("close_notice", [True, False])
def test_b11_f2_closed_client_termination_spares_replacement_client(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, close_notice: bool
) -> None:
    caplog.set_level(logging.DEBUG)
    real_abort = scripted.ScriptedSession.abort
    real_terminate = runtime.Runtime.terminate
    s1_session: list[scripted.ScriptedSession] = []
    terminate_calls: list[tuple[int, Any]] = []

    async def hang_s1_abort(self: scripted.ScriptedSession) -> None:
        if s1_session and self is s1_session[0]:
            self.aborted += 1
            await asyncio.Future()
        await real_abort(self)

    async def spy_terminate(self: runtime.Runtime, account_id: int, *, client: Any = None) -> bool:
        terminate_calls.append((account_id, client))
        return await real_terminate(self, account_id, client=client)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", hang_s1_abort)
    if not close_notice:
        monkeypatch.setattr(scripted.ScriptedClient, "on_close", lambda self, handler: None)

    one_steps = (scripted.Charge("r1", ONE), scripted.Barrier("b"))
    scripts = {
        "one": base.script(*end_base._steps(*one_steps), ack="never"),
        "healthy": base.script(*end_base._steps(scripted.Idle())),
    }
    r = rig(scripts, create_barrier={"s2": "c2_create"})
    one = r.go("one")
    r.until(lambda: r.message(one).usage_events == 1)
    c1_client = r.runner._latest[one.session_id].client
    s1_session.append(r.clients[0].sessions[0])

    assert r.runner.stop(one.session_id) is True
    r.until(lambda: s1_session[0].aborted == 1)
    if close_notice:
        r.on_loop(r.clients[0]._close)
    else:
        assert r.host.run(r.host.terminate(1)).result(base.WAIT) is True
    r.until(lambda: 1 not in r.host._clients)

    monkeypatch.setattr(runtime.Runtime, "terminate", spy_terminate)
    two = r.go("healthy")
    r.until(lambda: len(r.clients) == 2 and r.clients[1].created == 1)

    assert r.wait(one).state == "stopped"
    assert terminate_calls == [(1, c1_client)]
    assert (r.clients[1].force_stopped, r.clients[1]._closed) == (0, False)
    assert r.message(two).state == "saved"
    lines = end_base._runner_lines(caplog)
    assert "IQ runtime already closed (unacknowledged end)." in lines
    assert "IQ runtime terminated (unacknowledged end)." not in lines

    r.clients[1].release("c2_create")
    assert r.wait(two).state == "complete"
    assert r.clients[1].force_stopped == 0


def test_b11_f2_unacquired_live_termination_spares_active_replacement_client(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    real_client_for = runtime.Runtime.client_for
    entered = asyncio.Event()
    release_first = asyncio.Event()
    calls = 0

    async def gated_client_for(
        self: runtime.Runtime, account_id: int, config_id: str
    ) -> runtime.IqClient:
        nonlocal calls
        calls += 1
        if calls == 1:
            entered.set()
            await release_first.wait()
        return await real_client_for(self, account_id, config_id)

    monkeypatch.setattr(runtime.Runtime, "client_for", gated_client_for)
    scripts = {
        "slow": base.script(*end_base._steps()),
        "healthy": base.script(*end_base._steps(scripted.Barrier("b2"), scripted.Idle())),
    }
    r = rig(scripts)
    one = r.go("slow")
    r.until(entered.is_set)
    two = r.go("healthy")
    r.until(lambda: r.message(two).state in ("sending", "streaming"))
    assert r.runner._latest[one.session_id].client is None

    assert r.runner.stop(one.session_id) is True
    assert r.wait(one).state == "stopped"
    assert (r.clients[0].force_stopped, r.clients[0]._closed) == (0, False)
    assert "IQ runtime already closed (unacknowledged end)." in end_base._runner_lines(caplog)

    r.on_loop(release_first.set)
    r.clients[0].release("b2")
    assert r.wait(two).state == "complete"
    r.until(lambda: not r.runner._tasks)
    assert r.clients[0].force_stopped == 0


@pytest.mark.parametrize("mode", ["raise", "cancel"])
def test_b11_f3_beside_terminated_drains_abandoned_task(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    caplog.set_level(logging.DEBUG)
    started = asyncio.Event()
    release = asyncio.Event()

    async def stubborn_send(self: scripted.ScriptedSession, _text: str) -> str:
        started.set()
        while True:
            try:
                await release.wait()
                break
            except asyncio.CancelledError:
                if mode == "cancel":
                    raise
                # Ignore cancellation until released, then fail after _beside_terminated exits.
        raise ValueError(base.SECRET)

    monkeypatch.setattr(scripted.ScriptedSession, "send", stubborn_send)
    r = rig({"Example question": base.script(*end_base._steps())})
    answer = r.go()
    r.until(started.is_set)

    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    if mode == "raise":
        r.on_loop(release.set)
    r.until(lambda: not r.runner._tasks)
    r.on_loop(lambda: None)

    assert base.SECRET not in caplog.text
    assert not any("never retrieved" in rec.getMessage() for rec in caplog.records)
    assert not any("IQ runtime event loop failure" in rec.getMessage() for rec in caplog.records)
    late_lines = [
        rec.getMessage() for rec in caplog.records if "IQ SDK call failed late" in rec.getMessage()
    ]
    expected = ["IQ SDK call failed late (ValueError)."] if mode == "raise" else []
    assert late_lines == expected


@pytest.mark.parametrize(
    ("name", "expected_cause"),
    [
        ("_InternalTransportOops", "InternalTransportOops"),
        ("E" * 80, "E" * 64),
        ("___", "SdkError"),
        ("FooError\n", "FooError"),
        ("E" * 64 + "\n", "E" * 64),
        ("ValueError\n", "ValueError"),
        ("A" * 64 + "\n", "A" * 64),
    ],
)
def test_b11_f4_unsanitized_sdk_failure_type_name_is_normalized(
    rig: Any,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    name: str,
    expected_cause: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    err_cls = type(name, (Exception,), {})
    real_send = scripted.ScriptedSession.send

    async def fail_first(self: scripted.ScriptedSession, text: str) -> str:
        if text == "first":
            raise err_cls(base.SECRET)
        return await real_send(self, text)

    monkeypatch.setattr(scripted.ScriptedSession, "send", fail_first)
    r = rig({"first": base.script(*end_base._steps()), "ok": base.script(*end_base._steps())})
    first = r.go("first")
    done = r.wait(first)

    assert (done.state, done.cause) == ("failed", expected_cause)
    assert base.SECRET not in caplog.text
    assert any(f"IQ send failed ({name})." in rec.getMessage() for rec in caplog.records)

    second = r.go("ok", first.session_id)
    assert r.wait(second).state == "complete"


class _LockedSet(set[Any]):
    def __init__(self, lock: threading.Lock, failures: list[str]) -> None:
        super().__init__()
        self._lock, self._failures = lock, failures

    def _check(self, op: str) -> None:
        if not self._lock.locked():
            self._failures.append(op)
            raise AssertionError(f"{op} without lock")

    def add(self, element: Any) -> None:
        self._check("add")
        super().add(element)

    def discard(self, element: Any) -> None:
        self._check("discard")
        super().discard(element)


def test_b11_f5_start_runtime_error_clears_running_under_lock(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed_run(_coro: Any) -> Any:
        _coro.close()
        raise RuntimeError("closed")

    r = rig({})
    failures: list[str] = []
    r.runner._running = _LockedSet(r.runner._lock, failures)
    r.runner._tasks = _LockedSet(r.runner._lock, failures)
    monkeypatch.setattr(r.host, "run", closed_run)
    answer = r.ask()
    with pytest.raises(RuntimeError):
        r.runner.start(answer.session_id, answer.id)

    assert failures == []
    assert answer.id not in r.runner._running
    assert not r.runner._tasks


def test_b11_f5_tasks_locked_across_threads_and_sync_done_no_deadlock(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = rig({f"q{i}": base.script(*end_base._steps(scripted.Idle())) for i in range(6)})
    failures: list[str] = []
    r.runner._running = _LockedSet(r.runner._lock, failures)
    r.runner._tasks = _LockedSet(r.runner._lock, failures)

    done_future: concurrent.futures.Future[None] = concurrent.futures.Future()
    done_future.set_result(None)
    real_run = r.host.run

    def already_done_run(coro: Any) -> concurrent.futures.Future[None]:
        coro.close()
        return done_future

    monkeypatch.setattr(r.host, "run", already_done_run)
    probe = r.ask("q0")
    r.runner.start(probe.session_id, probe.id)
    assert not r.runner._tasks
    with r.runner._lock:
        r.runner._running.discard(probe.id)

    monkeypatch.setattr(r.host, "run", real_run)
    answers = [r.ask(f"q{i}") for i in range(6)]
    gate = threading.Barrier(len(answers))

    def drive_from_thread(ans: Any) -> None:
        gate.wait(base.WAIT)
        r.runner.start(ans.session_id, ans.id)
        r.runner.stop(ans.session_id)

    threads = [threading.Thread(target=drive_from_thread, args=(a,)) for a in answers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(base.WAIT)

    for ans in answers:
        assert r.wait(ans).state in ("complete", "stopped")
    r.until(lambda: not r.runner._tasks)
    r.on_loop(lambda: None)
    assert (failures, not r.runner._running, not r.runner._tasks) == ([], True, True)


def test_b11_f6_finished_live_evicted_and_identity_retained_bounded(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "_MAX_IDENTITIES", 2)
    calls = (scripted.Announce("c1", "find_issuer"),)
    scripts = {
        f"q{i}": base.script(*end_base._steps(*calls, scripted.Barrier(f"b{i}"), scripted.Idle()))
        for i in range(3)
    }
    r = rig(scripts)

    sessions: list[str] = []
    lives: list[runner._Live] = []
    for i in range(3):
        answer = r.go(f"q{i}")
        r.until(
            lambda s=answer.session_id, a=answer: (
                s in r.runner._latest and r.message(a).state in ("sending", "streaming")
            )
        )
        lives.append(r.runner._latest[answer.session_id])
        r.clients[0].release(f"b{i}")
        assert r.wait(answer).state == "complete"
        r.on_loop(lambda: None)
        sessions.append(answer.session_id)
        assert answer.session_id not in r.runner._latest

    for live in lives:
        assert (live.prompt, live.abort_task, live.termination) == ("", None, None)
        assert (live.session, live.client) == (None, None)

    assert len(r.runner._identities) == 2
    assert r.runner.identity_of(sessions[0]) is None
    expected_id = runner.Identity(1, "u1", "i1", frozenset({"t1"}), frozenset({"c1"}))
    assert r.runner.identity_of(sessions[1]) == expected_id
    assert r.runner.identity_of(sessions[2]) == expected_id


def test_b11_f7_none_or_empty_delta_and_none_message_id_handled_safely(rig: Any) -> None:
    r, answer = end_base._play(rig, scripted.Barrier("b"), scripted.Idle())
    live = r.runner._latest[answer.session_id]
    session = r.clients[0].sessions[0]

    def emit_edge_events() -> None:
        for kind, payload in (
            ("assistant.message_delta", {"deltaContent": None, "messageId": "m1"}),
            ("assistant.message_delta", {"deltaContent": "", "messageId": "m1"}),
            ("user.message", {"messageId": None, "interactionId": "i9"}),
        ):
            event = SimpleNamespace(
                type=SimpleNamespace(value=kind),
                agent_id=None,
                data=SimpleNamespace(to_dict=lambda p=payload: p),
            )
            base._deliver(session, event)

    r.on_loop(emit_edge_events)
    assert None not in live.users
    assert not live.lost
    assert r.message(answer).state == "sending"

    r.clients[0].release("b")
    done = r.wait(answer)
    assert done.state == "complete"
    assert r.states(answer) == ["saved", "sending", "complete"]


@pytest.mark.parametrize("mode", ["false", "raise"])
def test_b11_f10_terminate_false_and_exception_logged(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, mode: str
) -> None:
    caplog.set_level(logging.DEBUG)
    real_terminate = runtime.Runtime.terminate

    async def failing_terminate(
        self: runtime.Runtime, account_id: int, *, client: Any = None
    ) -> bool:
        await real_terminate(self, account_id, client=client)
        if mode == "false":
            return False
        raise RuntimeError(base.SECRET)

    monkeypatch.setattr(runtime.Runtime, "terminate", failing_terminate)
    r, answer = end_base._play(rig, scripted.Barrier("b"), ack="never")

    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    r.until(lambda: not r.runner._tasks)
    r.on_loop(lambda: None)

    assert base.SECRET not in caplog.text
    lines = end_base._runner_lines(caplog)
    if mode == "false":
        assert "IQ runtime termination failed (unacknowledged end)." in lines
        assert "IQ runtime terminated (unacknowledged end)." not in lines
    else:
        assert any(line.startswith("IQ termination failed: RuntimeError") for line in lines)


def test_b11_f12_create_session_after_latch_is_disconnected(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    disconnected: list[str] = []
    real_create = scripted.ScriptedClient.create_session
    real_disconnect = scripted.ScriptedSession.disconnect
    runner_ref: list[runner.Runner] = []

    async def create_after_latch(
        self: scripted.ScriptedClient, **options: Any
    ) -> scripted.ScriptedSession:
        session = await real_create(self, **options)
        for live in runner_ref[0]._latest.values():
            live.latch(live.death())
        return session

    async def spy_disconnect(self: scripted.ScriptedSession) -> None:
        disconnected.append(self.session_id)
        await real_disconnect(self)

    monkeypatch.setattr(scripted.ScriptedClient, "create_session", create_after_latch)
    monkeypatch.setattr(scripted.ScriptedSession, "disconnect", spy_disconnect)

    r = rig({"Example question": base.script(*end_base._steps(scripted.Idle()))})
    runner_ref.append(r.runner)
    answer = r.go()
    done = r.wait(answer)

    assert (done.state, done.cause) == ("failed", "not sent")
    assert disconnected == ["s1"]


def test_b11_f13_sync_abort_exception_is_caught_by_sdk_and_terminates(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    def sync_fail(_self: runtime._HostedSession) -> Any:
        raise ValueError(base.SECRET)

    monkeypatch.setattr(runtime._HostedSession, "abort", sync_fail)
    r, answer = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(answer).usage_events == 1)

    assert r.runner.stop(answer.session_id) is True
    done = r.wait(answer)
    r.until(lambda: not r.runner._tasks)

    assert done.state == "stopped"
    assert base.SECRET not in caplog.text
    lines = base._runner_log(r, caplog)
    assert "IQ abort failed (ValueError)." in lines
    assert not any(line.startswith("IQ runner stopped") for line in lines)


def test_enforce_cancelled_during_termination_still_logs_termination_error(
    rig: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def failing_terminate(
        _self: runtime.Runtime, _account_id: int, *, client: Any = None
    ) -> bool:
        entered.set()
        await release.wait()
        raise RuntimeError(base.SECRET)

    monkeypatch.setattr(runtime.Runtime, "terminate", failing_terminate)
    r, answer = end_base._play(rig, scripted.Barrier("b"), ack="never")
    live = r.runner._latest[answer.session_id]

    assert r.runner.stop(answer.session_id) is True
    r.until(entered.is_set)

    cancelled: list[str] = []

    def cancel_enforce() -> None:
        with r.runner._lock:
            tasks = list(r.runner._tasks)
        for task in tasks:
            if (
                isinstance(task, asyncio.Task)
                and task is not live.termination
                and getattr(task.get_coro(), "__name__", None) == "_enforce"
            ):
                task.cancel()
                cancelled.append("ok")

    r.on_loop(cancel_enforce)
    assert cancelled == ["ok"]
    r.on_loop(release.set)
    assert r.wait(answer).state == "stopped"
    r.until(lambda: not r.runner._tasks)
    r.on_loop(lambda: None)

    assert base.SECRET not in caplog.text
    lines = end_base._runner_lines(caplog)
    assert sum(line.startswith("IQ termination failed: RuntimeError") for line in lines) == 1
    assert not any("IQ runtime event loop failure" in rec.getMessage() for rec in caplog.records)
