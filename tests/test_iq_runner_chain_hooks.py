"""Tests for IQ Slice 2 Runner chain hooks in _last_act and recover (Rows 7-2d, 7-2e)."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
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
        for fam in (thesis.FAMILY, FAMILY) if s2 else ():
            install.ensure(root, fam)
        cl = self.clients
        self.host = Runtime(lambda r: cl.append(c := inner(r)) or c, root, {}, idle_s=600.0)
        self.runner = runner.Runner(
            self.store, self.host, self.spend, chat.Waiters(), system="Be.", clock=lambda: NOW
        )
        if fresh:
            with self.store.write() as db:
                self.spend.set_budget(db, 1, Decimal("200.00"), MODEL, actor_id=1, now=NOW)
                self.session = chat.new_session(db, 1, MODEL, context_bytes=0, now=NOW)

    def until(self, pred: Any) -> None:
        async def poll() -> None:
            while not pred():
                await asyncio.sleep(0.005)

        self.host.run(asyncio.wait_for(poll(), WAIT)).result(WAIT + 1)

    def go(self, mid: int, sid: str | None = None) -> str:
        self.runner.start(sid or self.session.id, mid)
        self.until(lambda: self.mst(mid) not in chat.RUNNING)
        return self.mst(mid)

    def ch(self, cid: str) -> chains.Chain:
        with self.store.read() as db:
            return chains._load_chain(db, cid)

    def mst(self, mid: int) -> str:
        with self.store.read() as db:
            return str(db.execute("SELECT state FROM messages WHERE id = ?", (mid,)).fetchone()[0])

    def start(self, spec: chains.ChainSpec, *pts: str) -> tuple[chains.Chain, int]:
        with self.store.write() as db:
            plan, sid = chains.plan_chain(spec), self.session.id
            ch = chains.start_chain(db, session_id=sid, owner_id=1, plan=plan, now=NOW).chain
            kw_v = {"owner_id": 1, "text": "V", "session_id": sid, "chain_id": ch.id, "now": NOW}
            for pt in pts:
                vf.record(db, point=pt, **kw_v)
            req = chains.AdvanceRequest(ch.id, 1, ch.rev)
            return ch, chains.advance_next_step(db, self.spend, req, now=NOW).message_id or 0

    def adv(self, cid: str, rev: int | None = None) -> chains.AdvanceResult:
        req = chains.AdvanceRequest(cid, 1, self.ch(cid).rev if rev is None else rev)
        with self.store.write() as db:
            return chains.advance_next_step(db, self.spend, req, now=NOW)

    def send_plain(self, text: str) -> spend.Sent:
        kw: dict[str, Any] = dict(
            pins=(), private_pick=False, accept_private=False, seat_tokens=None, now=NOW
        )
        with self.store.write() as db:
            res = self.spend.send(db, self.session, rev=self.session.rev, text=text, **kw)
            assert isinstance(res, spend.Sent)
            return res


@contextmanager
def _open(
    root: Path, scripts: dict[str, Any], *, s2: bool = True, fresh: bool = True
) -> Iterator[_Rig]:
    rig = _Rig(root, scripts, s2=s2, fresh=fresh)
    try:
        yield rig
    finally:
        rig.host.close()


def _spec(skills: tuple[str, ...], topics: tuple[str, ...]) -> chains.ChainSpec:
    return chains.ChainSpec(skills, topics, "auto", Decimal(16), Decimal(200))


def _ok(t: str) -> sr.Script:
    return sr.Script([sr.TurnStart(t), sr.Delta("D"), sr.Idle()])


def test_runner_step_completion_and_crash_recovery_row_7_2d(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = sr.Script([sr.TurnStart("t1"), sr.Delta("P"), sr.Barrier("b")])
    sc1 = {"/earnings-quality example-p": _ok("t0"), "/covenants example-p": s1}
    with _open(tmp_path, sc1) as r:
        spec = _spec(("earnings-quality", "covenants", "doubt-check"), ("example-p",))
        ch, m0 = r.start(spec, "direction", "what_would_change")
        assert r.go(m0) == "complete" and r.ch(ch.id).steps[0].state == "ready"
        m1 = r.adv(ch.id).message_id or 0
        r.runner.start(r.session.id, m1)
        r.until(lambda: r.mst(m1) == "streaming")
        monkeypatch.setattr(r.runner, "_last_act", lambda *_a, **_kw: None)
        r.host.run(asyncio.sleep(0)).result(WAIT)
        r.clients[0]._close()
        r.until(lambda: not r.runner._tasks)
    with _open(tmp_path, {"/covenants example-p": _ok("t2")}, s2=False, fresh=False) as r2:
        r2.runner.recover()
        rec = r2.ch(ch.id)
        assert (rec.state, rec.steps[0].state, rec.steps[2].state) == ("stopped", "ready", "queued")
        assert (rec.steps[1].state, rec.steps[1].cause) == ("stopped", "interrupted")
        ret = r2.adv(ch.id, rec.rev)
        mid2 = ret.message_id or 0
        assert ret.status == "running" and mid2 != m1 and r2.go(mid2, rec.session_id) == "complete"
        assert r2.ch(ch.id).steps[1].state == "ready"


def test_runner_failure_not_sent_and_fail_closed_row_7_2e(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_s = sr.Script([sr.Error("SdkBoom")])
    sc = {"/earnings-quality example-p": fail_s, "/earnings-quality example-q": _ok("t1")}
    sc["/covenants example-q"] = fail_s
    with _open(tmp_path / "s2", sc) as rig:
        spec = _spec(("earnings-quality", "covenants"), ("example-p", "example-q"))
        ch, m0 = rig.start(spec, "direction")
        assert rig.go(m0) == "failed"
        c1 = rig.ch(ch.id)
        assert (c1.steps[0].state, c1.steps[2].state, c1.state) == ("failed", "blocked", "queued")
        for idx, end_st in ((1, "complete"), (3, "failed")):
            adv = rig.adv(ch.id)
            assert adv.step is not None and adv.step.idx == idx
            assert rig.go(adv.message_id or 0) == end_st
        assert rig.ch(ch.id).state == "failed"
        cns, mns = rig.start(spec, "direction")
        rig.runner.recover()
        rec_ns = rig.ch(cns.id)
        s0 = rec_ns.steps[0]
        assert (rec_ns.state, s0.state, s0.cause) == ("stopped", "stopped", "interrupted")
        assert rig.mst(mns) == "failed"

        def _boom(*_a: object, **_kw: object) -> None:
            raise sqlite3.OperationalError("corrupt chain")

        monkeypatch.setattr(chains, "recover_interrupted", _boom)
        with pytest.raises(sqlite3.OperationalError, match="corrupt chain"):
            rig.runner.recover()
        monkeypatch.setattr(chains, "on_step_finished", _boom)
        sent2 = rig.send_plain("Hi")
        rig.runner._last_act(sent2.answer.id, rig.session.id, runner._End("complete"))
        assert rig.mst(sent2.answer.id) == "saved"
    with _open(tmp_path / "bare", {"Plain hi": _ok("t0")}, s2=False) as bare:
        bare.runner.recover()
        sent = bare.send_plain("Plain hi")
        assert bare.go(sent.answer.id) == "complete"
