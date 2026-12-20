"""Regression tests for IQ runner hardening (PR-IQ3 / B11)."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest
import test_iq_runner as base
import test_iq_runner_end as end_base

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import runner, runtime
from deploy_workflow.iq.spend import Spend

rig = base.rig
ONE, NOW, SEND = base.ONE, base.NOW, base.SEND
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

    async def fast_terminate(self: runtime.Runtime, account_id: int) -> bool:
        ok = await real_terminate(self, account_id)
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


def test_b11_f2_closed_client_termination_spares_replacement_client(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_abort = scripted.ScriptedSession.abort
    real_terminate = runtime.Runtime.terminate
    s1_session: list[scripted.ScriptedSession] = []
    terminate_calls: list[int] = []

    async def hang_s1_abort(self: scripted.ScriptedSession) -> None:
        if s1_session and self is s1_session[0]:
            self.aborted += 1
            await asyncio.Future()
        await real_abort(self)

    async def spy_terminate(self: runtime.Runtime, account_id: int) -> bool:
        terminate_calls.append(account_id)
        return await real_terminate(self, account_id)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", hang_s1_abort)
    monkeypatch.setattr(runtime.Runtime, "terminate", spy_terminate)

    one_script = base.script(
        *end_base._steps(scripted.Charge("r1", ONE), scripted.Barrier("b")), ack="never"
    )
    r = rig(
        {
            "one": one_script,
            "healthy": base.script(*end_base._steps(scripted.Idle())),
        },
        create_barrier={"s2": "c2_create"},
    )
    one = r.go("one")
    r.until(lambda: r.message(one).usage_events == 1)
    s1_session.append(r.clients[0].sessions[0])

    assert r.runner.stop(one.session_id) is True
    r.until(lambda: s1_session[0].aborted == 1)
    r.on_loop(r.clients[0]._close)
    r.until(lambda: 1 not in r.host._clients)

    two = r.go("healthy")
    r.until(lambda: len(r.clients) == 2 and r.clients[1].created == 1)

    assert r.wait(one).state == "stopped"
    assert terminate_calls == []
    assert r.clients[1].force_stopped == 0
    assert not r.clients[1]._closed
    assert r.message(two).state == "saved"

    r.clients[1].release("c2_create")
    assert r.wait(two).state == "complete"
    assert r.clients[1].force_stopped == 0


def test_b11_f2_passes_client_kwarg_when_runtime_terminate_accepts_it(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[tuple[int, Any]] = []
    real_terminate = runtime.Runtime.terminate

    async def terminate_with_client(
        self: runtime.Runtime, account_id: int, *, client: Any = None
    ) -> bool:
        recorded.append((account_id, client))
        return await real_terminate(self, account_id)

    monkeypatch.setattr(runtime.Runtime, "terminate", terminate_with_client)
    monkeypatch.setattr(scripted.ScriptedSession, "abort", lambda self: asyncio.Future())

    r, answer = end_base._play(rig, scripted.Charge("r1", ONE), scripted.Barrier("b"), ack="never")
    r.until(lambda: r.message(answer).usage_events == 1)
    live_client = r.runner._latest[answer.session_id].client

    assert r.runner.stop(answer.session_id) is True
    assert r.wait(answer).state == "stopped"
    r.until(lambda: not r.runner._tasks)

    assert recorded == [(1, live_client)]
    assert live_client is not None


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


def test_b11_f5_start_runtime_error_clears_running_under_lock(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def closed_run(_coro: Any) -> Any:
        _coro.close()
        raise RuntimeError("closed")

    r = rig({})
    monkeypatch.setattr(r.host, "run", closed_run)
    answer = r.ask()
    with pytest.raises(RuntimeError):
        r.runner.start(answer.session_id, answer.id)

    assert answer.id not in r.runner._running
    assert not r.runner._tasks


def test_b11_f6_finished_live_evicted_and_identity_retained_bounded(
    rig: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "_MAX_IDENTITIES", 2)
    calls = (scripted.Announce("c1", "find_issuer"),)
    r = rig({"Example question": base.script(*end_base._steps(*calls, scripted.Idle()))})

    sessions: list[str] = []
    lives: list[runner._Live] = []
    for _ in range(3):
        answer = r.go()
        r.until(lambda s=answer.session_id: s in r.runner._latest)
        lives.append(r.runner._latest[answer.session_id])
        assert r.wait(answer).state == "complete"
        r.on_loop(lambda: None)
        sessions.append(answer.session_id)
        assert answer.session_id not in r.runner._latest

    for live in lives:
        assert live.prompt == ""
        assert live.abort_task is None
        assert live.termination is None
        assert live.session is None
        assert live.client is None

    assert len(r.runner._identities) == 2
    assert r.runner.identity_of(sessions[0]) is None
    assert r.runner.identity_of(sessions[1]) == runner.Identity(
        1, "u1", "i1", frozenset({"t1"}), frozenset({"c1"})
    )
    assert r.runner.identity_of(sessions[2]) == runner.Identity(
        1, "u1", "i1", frozenset({"t1"}), frozenset({"c1"})
    )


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

    async def failing_terminate(self: runtime.Runtime, account_id: int) -> bool:
        await real_terminate(self, account_id)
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

    def sync_fail(_self: scripted.ScriptedSession) -> Any:
        raise ValueError(base.SECRET)

    monkeypatch.setattr(scripted.ScriptedSession, "abort", sync_fail)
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
