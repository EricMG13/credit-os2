"""Tests for IQ Slice 2 Runner chain hooks in _last_act and recover (Rows 7-2d, 7-2e)."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

import proof.iq_scripted_runtime as sr
from deploy_workflow.iq import chains, chat, holds, install, runner, spend, store, thesis
from deploy_workflow.iq import view_first as vf
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runtime import Runtime
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MODEL, WAIT = datetime(2026, 12, 20, 14, 0, tzinfo=UTC), holds.DEFAULT_MODEL, 10.0


class _Rig:
    def __init__(
        self, root: Path, scripts: dict[str, Any], *, s2: bool = True, fresh: bool = True
    ) -> None:
        self.clients: list[Any] = []
        inner = sr.factory(lambda t: scripts.get(t, sr.Script([])))
        if fresh:
            root.mkdir(mode=0o700, exist_ok=True)
            root.chmod(0o700)
            store.Store(root)
        self.store, self.spend = ChatStore(root), spend.Spend(call=lambda _m: Decimal(1))
        self.waiters = chat.Waiters()
        for fam in ((thesis.FAMILY, FAMILY) if s2 else ()):
            install.ensure(root, fam)
        self.host = Runtime(
            lambda r: (self.clients.append(c := inner(r)) or c), root, {}, idle_s=600.0
        )
        self.runner = runner.Runner(
            self.store, self.host, self.spend, self.waiters, system="Be concise.",
            clock=lambda: NOW, files=root,
        )
        if fresh:
            with self.store.write() as db:
                self.spend.set_budget(db, 1, Decimal("200.00"), MODEL, actor_id=1, now=NOW)
                self.session = chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW)

    def wait_msg(self, mid: int) -> chat.Message:
        end = time.monotonic() + WAIT
        while time.monotonic() < end:
            with self.store.read() as db:
                row = db.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
                if row is not None and row["state"] not in chat.RUNNING:
                    return chat._message(row)
            time.sleep(0.01)
        raise AssertionError("message did not end")

    def until(self, pred: Any) -> None:
        async def poll() -> None:
            while not pred():
                await asyncio.sleep(0.005)

        self.host.run(asyncio.wait_for(poll(), WAIT)).result(WAIT + 1)


def _ch(cs: ChatStore, cid: str) -> chains.Chain:
    with cs.read() as db:
        return chains._load_chain(db, cid)


def _mst(cs: ChatStore, mid: int) -> str:
    with cs.read() as db:
        return str(db.execute("SELECT state FROM messages WHERE id = ?", (mid,)).fetchone()[0])


def _start(rig: _Rig, spec: chains.ChainSpec, *pts: str) -> tuple[chains.Chain, int]:
    with rig.store.write() as db:
        plan, sid = chains.plan_chain(spec), rig.session.id
        ch = chains.start_chain(db, session_id=sid, owner_id=1, plan=plan, now=NOW).chain
        for pt in pts:
            vf.record(db, owner_id=1, point=pt, text="V", session_id=sid, chain_id=ch.id, now=NOW)
        req = chains.AdvanceRequest(ch.id, 1, ch.rev)
        adv = chains.advance_next_step(db, rig.spend, req, now=NOW)
        return ch, adv.message_id or 0


def _adv_run(rig: _Rig, cid: str) -> tuple[chains.AdvanceResult, str]:
    with rig.store.write() as db:
        rev = chains._load_chain(db, cid).rev
        adv = chains.advance_next_step(db, rig.spend, chains.AdvanceRequest(cid, 1, rev), now=NOW)
    rig.runner.start(rig.session.id, adv.message_id or 0)
    return adv, rig.wait_msg(adv.message_id or 0).state


def test_runner_step_completion_and_crash_recovery_row_7_2d(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s0 = sr.Script([sr.TurnStart("t0"), sr.Delta("Done"), sr.Idle()])
    s1 = sr.Script([sr.TurnStart("t1"), sr.Delta("Part"), sr.Barrier("b1")])
    s2 = sr.Script([sr.TurnStart("t2"), sr.Delta("Retry"), sr.Idle()])
    rig1 = _Rig(tmp_path, {"/earnings-quality example-p": s0, "/covenants example-p": s1})
    try:
        spec = chains.ChainSpec(
            ("earnings-quality", "covenants", "doubt-check"),
            ("example-p",), "auto", Decimal(16), Decimal(200),
        )
        ch, m0 = _start(rig1, spec, "direction", "what_would_change")
        rig1.runner.start(rig1.session.id, m0)
        assert rig1.wait_msg(m0).state == "complete"
        c0 = _ch(rig1.store, ch.id)
        assert (c0.steps[0].state, c0.state) == ("ready", "queued")
        with rig1.store.write() as db:
            r1 = chains.advance_next_step(
                db, rig1.spend, chains.AdvanceRequest(ch.id, 1, c0.rev), now=NOW
            )
        m1 = r1.message_id or 0
        rig1.runner.start(rig1.session.id, m1)
        rig1.until(lambda: _mst(rig1.store, m1) == "streaming")
        monkeypatch.setattr(rig1.runner, "_last_act", lambda *_a, **_kw: None)
        if rig1.clients:
            rig1.host.run(asyncio.sleep(0)).result(WAIT)
            rig1.clients[0]._close()
        rig1.until(lambda: not rig1.runner._tasks)
    finally:
        rig1.host.close()
    rig2 = _Rig(tmp_path, {"/covenants example-p": s2}, s2=False, fresh=False)
    try:
        rig2.runner.recover()
        rec = _ch(rig2.store, ch.id)
        assert rec.state == "stopped" and rec.steps[0].state == "ready"
        st1 = rec.steps[1]
        assert (st1.state, st1.cause, rec.steps[2].state) == ("stopped", "interrupted", "queued")
        with rig2.store.write() as db:
            ret = chains.advance_next_step(
                db, rig2.spend, chains.AdvanceRequest(ch.id, 1, rec.rev), now=NOW
            )
        assert ret.status == "running" and ret.message_id not in (None, m1)
        rig2.runner.start(rec.session_id, ret.message_id or 0)
        assert rig2.wait_msg(ret.message_id or 0).state == "complete"
        assert _ch(rig2.store, ch.id).steps[1].state == "ready"
    finally:
        rig2.host.close()


def test_runner_failure_propagation_and_not_sent_recovery_row_7_2e(tmp_path: Path) -> None:
    fail_s = sr.Script([sr.Error("SdkBoom")])
    ok_s = sr.Script([sr.TurnStart("t1"), sr.Delta("Ok"), sr.Idle()])
    rig = _Rig(
        tmp_path,
        {
            "/earnings-quality example-p": fail_s,
            "/earnings-quality example-q": ok_s,
            "/covenants example-q": fail_s,
        },
    )
    try:
        spec = chains.ChainSpec(
            ("earnings-quality", "covenants"),
            ("example-p", "example-q"), "auto", Decimal(16), Decimal(200),
        )
        ch, m0 = _start(rig, spec, "direction")
        rig.runner.start(rig.session.id, m0)
        assert rig.wait_msg(m0).state == "failed"
        c1 = _ch(rig.store, ch.id)
        assert (c1.steps[0].state, c1.steps[2].state, c1.state) == ("failed", "blocked", "queued")
        for idx, end_st in ((1, "complete"), (3, "failed")):
            adv, state = _adv_run(rig, ch.id)
            assert adv.step is not None and adv.step.idx == idx and state == end_st
        assert _ch(rig.store, ch.id).state == "failed"
        cns, mns = _start(rig, spec, "direction")
        rig.runner.recover()
        rec_ns = _ch(rig.store, cns.id)
        assert (rec_ns.state, rec_ns.steps[0].state, rec_ns.steps[0].cause) == (
            "stopped", "stopped", "interrupted"
        )
        assert _mst(rig.store, mns) == "failed"
    finally:
        rig.host.close()


def test_runner_without_iq2chat_and_fail_closed_sqlite_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ok_s = sr.Script([sr.TurnStart("t0"), sr.Delta("Plain"), sr.Idle()])
    kw: dict[str, Any] = {
        "pins": (), "private_pick": False, "accept_private": False,
        "seat_tokens": None, "now": NOW,
    }
    rig = _Rig(tmp_path / "bare", {"Plain hi": ok_s}, s2=False)
    try:
        rig.runner.recover()
        with rig.store.write() as db:
            sent = rig.spend.send(db, rig.session, rev=rig.session.rev, text="Plain hi", **kw)
        assert isinstance(sent, spend.Sent)
        rig.runner.start(rig.session.id, sent.answer.id)
        assert rig.wait_msg(sent.answer.id).state == "complete"
    finally:
        rig.host.close()
    rig_e = _Rig(tmp_path / "err", {"Hi": ok_s}, s2=True)
    try:
        def _boom(*_a: object, **_kw: object) -> None:
            raise sqlite3.OperationalError("corrupt chain table")

        monkeypatch.setattr(chains, "recover_interrupted", _boom)
        with pytest.raises(sqlite3.OperationalError, match="corrupt chain table"):
            rig_e.runner.recover()
        monkeypatch.setattr(chains, "on_step_finished", _boom)
        with rig_e.store.write() as db:
            sent2 = rig_e.spend.send(db, rig_e.session, rev=rig_e.session.rev, text="Hi", **kw)
        assert isinstance(sent2, spend.Sent)
        rig_e.runner._last_act(sent2.answer.id, rig_e.session.id, runner._End("complete"))
        assert _mst(rig_e.store, sent2.answer.id) == "saved"
    finally:
        rig_e.host.close()
