"""Tests for IQ Slice 2 Runner chain hooks in _last_act and recover (Rows 7-2d, 7-2e)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal
from functools import partial
from pathlib import Path
from typing import Any, Self

import pytest

import proof.iq_scripted_runtime as sr
from deploy_workflow.iq import (
    chains,
    chat,
    install,
    memory,
    runner,
    runtime,
    schema_1b,
    skill_prompts,
    thesis,
)
from deploy_workflow.iq import turn_prepare as prepare
from deploy_workflow.iq import view_first as vf
from deploy_workflow.iq import workbench_schema as workbench
from deploy_workflow.iq import workflows_schema as workflows
from tests import test_iq_runner as tr


class _SkillScripts(dict[str, Any]):
    def get(self, key: str, default: Any = None) -> Any:
        return super().get(skill_prompts.header_key(key) or key, default)


class _Rig(tr.Rig):
    def __init__(self, root: Path, scripts: dict[str, Any], s2: bool = True) -> None:
        root.mkdir(mode=0o700, exist_ok=True)
        super().__init__(root, _SkillScripts(scripts))
        families = (thesis.FAMILY, workflows.FAMILY, workbench.FAMILY)
        for fam in families if s2 else ():
            install.ensure(root, fam)
        with self.store.write() as db:
            self.session = chat.new_session(db, 1, tr.MODEL, context_bytes=0, now=tr.NOW)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_a: object) -> None:
        self.host.close()

    def go_step(self, mid: int, sid: str | None = None) -> str:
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
            ch = chains.start_chain(db, session_id=sid, owner_id=1, plan=plan, now=tr.NOW).chain
            kw = {"owner_id": 1, "text": "V", "session_id": sid, "chain_id": ch.id, "now": tr.NOW}
            subjects = spec.topics if len(spec.topics) > 1 else (None,)
            for pt in pts:
                for subject in subjects:
                    vf.record(db, point=pt, subject_key=subject, **kw)
            req = chains.AdvanceRequest(
                ch.id, 1, ch.rev, memory_allowed=partial(self.runner.memory_allowed, db)
            )
            return ch, chains.advance_next_step(db, self.spend, req, now=tr.NOW).message_id or 0

    def adv(self, cid: str, rev: int | None = None) -> chains.AdvanceResult:
        req = chains.AdvanceRequest(cid, 1, self.ch(cid).rev if rev is None else rev)
        with self.store.write() as db:
            return chains.advance_next_step(db, self.spend, req, now=tr.NOW)


def _ok(t: str) -> sr.Script:
    return sr.Script([sr.TurnStart(t), sr.Delta("D"), sr.Idle()])


def _boom(*_a: object, **_kw: object) -> None:
    raise sqlite3.OperationalError("corrupt chain")


def test_recovery_closes_refused_chain_step(tmp_path: Path) -> None:
    with _Rig(tmp_path, {}) as rig:
        spec = chains.ChainSpec(
            ("earnings-quality",), ("example-p",), "auto", Decimal(16), Decimal(100)
        )
        chain, mid = rig.start(spec, "direction")
        rig.runner.valid_binding = lambda _db, _mid: False
        rig.runner.recover()
        got = rig.ch(chain.id)
        assert (got.state, got.steps[0].state, rig.mst(mid)) == ("failed", "failed", "failed")


def test_chain_preparation_excludes_memory_from_restricted_ancestor(tmp_path: Path) -> None:
    with _Rig(tmp_path, {}) as rig:
        install.ensure(tmp_path, schema_1b.FAMILY)
        parent = rig.session
        key = "id:restricted"
        pin = chat.Pin(key, "restricted-run", "digest", "public", "watchlist", "old-list")
        with rig.store.write() as db:
            sent = rig.spend.send(
                db, parent, rev=parent.rev, text="Basis", **(tr.SEND | {"pins": (pin,)})
            )
            rig.spend.finish(db, sent.answer.id, "stopped", now=tr.NOW)
            rig.session = chat.continue_into(
                db, parent.id, model=tr.MODEL, base_bytes=0, opening=None, now=tr.NOW
            )
        with rig.store._db() as db:
            memory.add(
                db, memory.SessionWriter(1, parent.id), "Dogwood Tiles named context", now=tr.NOW
            )
            memory.add(db, memory.PageWriter(1), "Independent memory", now=tr.NOW)
        rig.runner.filter_pins = lambda _actor, pins: tuple(p for p in pins if p.key != key)
        spec = chains.ChainSpec(
            ("earnings-quality",), ("example-p",), "auto", Decimal(16), Decimal(100)
        )
        _, mid = rig.start(spec, "direction")
        with rig.store.read() as db:
            prompt = db.execute(
                "SELECT model_prompt FROM turn_inputs WHERE message_id=?", (mid,)
            ).fetchone()[0]
        assert "Independent memory" in prompt
        assert "Dogwood Tiles named context" not in prompt


def test_runner_recovery_row_7_2d(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s1 = sr.Script([sr.TurnStart("t1"), sr.Delta("P"), sr.Barrier("b")])
    sc1 = {"/earnings-quality example-p": _ok("t0"), "/covenants example-p": s1}
    with _Rig(tmp_path, sc1) as r:
        sk = ("earnings-quality", "covenants", "doubt-check")
        spec = chains.ChainSpec(sk, ("example-p",), "auto", Decimal(16), Decimal(100))
        ch, m0 = r.start(spec, "direction", "what_would_change")
        assert r.go_step(m0) == "complete" and r.ch(ch.id).steps[0].state == "ready"
        m1 = r.adv(ch.id).message_id or 0
        r.runner.start(r.session.id, m1)
        r.until(lambda: r.mst(m1) == "streaming")
        monkeypatch.setattr(r.runner, "_last_act", lambda *_a, **_kw: None)
        r.on_loop(lambda: r.clients[0]._close())
        r.until(lambda: not r.runner._tasks)
    with _Rig(tmp_path, {"/covenants example-p": _ok("t2")}, s2=False) as r2:
        r2.runner.recover()
        rec = r2.ch(ch.id)
        assert (rec.state, rec.steps[0].state, rec.steps[2].state) == ("stopped", "ready", "queued")
        assert (rec.steps[1].state, rec.steps[1].cause) == ("stopped", "interrupted")
        with monkeypatch.context() as patch, r2.store.read() as db:
            patch.setattr(workbench, "has_workbench_tables", lambda _: False)
            assert prepare.owner_metadata(db, rec.session_id)[m1] == (["covenants"], True, None)
        ret = r2.adv(ch.id, rec.rev)
        mid2 = ret.message_id or 0
        assert ret.status == "running" and mid2 != m1
        assert r2.go_step(mid2, rec.session_id) == "complete"
        assert r2.ch(ch.id).steps[1].state == "ready"


def test_runner_failure_row_7_2e(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "REPORTED_ERRORS", frozenset({"SdkBoom"}))
    fail_s = sr.Script([sr.TurnStart("t1"), sr.Fail("SdkBoom")])
    sc = {"/earnings-quality example-p": fail_s, "/earnings-quality example-q": _ok("t1")}
    sc["/covenants example-q"] = fail_s
    with _Rig(tmp_path / "s2", sc) as rig:
        sk, tp = ("earnings-quality", "covenants"), ("example-p", "example-q")
        spec = chains.ChainSpec(sk, tp, "auto", Decimal(16), Decimal(100))
        ch, m0 = rig.start(spec, "direction")
        assert rig.go_step(m0) == "failed"
        c1 = rig.ch(ch.id)
        assert (c1.steps[0].state, c1.steps[2].state, c1.state) == ("failed", "blocked", "queued")
        for idx, end_st in ((1, "complete"), (3, "failed")):
            adv = rig.adv(ch.id)
            assert adv.step is not None and adv.step.idx == idx
            assert rig.go_step(adv.message_id or 0) == end_st
        assert rig.ch(ch.id).state == "failed"
        cns, mns = rig.start(spec, "direction")
        rig.runner.recover()
        ns = rig.ch(cns.id)
        assert (ns.state, ns.steps[0].state, rig.mst(mns)) == ("stopped", "stopped", "failed")
        assert ns.steps[0].cause == "interrupted"
        monkeypatch.setattr(chains, "recover_interrupted", _boom)
        with pytest.raises(sqlite3.OperationalError, match="corrupt chain"):
            rig.runner.recover()
        monkeypatch.setattr(chains, "on_step_finished", _boom)
        ans = rig.ask("Hi", rig.session.id)
        rig.runner._last_act(ans.id, rig.session.id, runner._End("complete"))
        assert rig.mst(ans.id) == "saved"
    with _Rig(tmp_path / "bare", {"Plain hi": _ok("t0")}, s2=False) as bare:
        bare.runner.recover()
        assert bare.wait(bare.go("Plain hi")).state == "complete"
        with bare.store.read() as db:
            prompt = prepare.TurnPrompt("Hi", "Hi")
            system, base = bare.runner.system, bare.runner.base_bytes
            turn = prepare.prepare_turn(
                db, bare.session, prompt, current_system=system, current_base_bytes=base
            )
            assert turn.system_delta_bytes == 0
