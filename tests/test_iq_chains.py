from __future__ import annotations

import ast
import json
import sqlite3
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import chains, chat, holds, install, spend, store, thesis, view_first
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MOD = datetime(2026, 12, 20, 14, 0, tzinfo=UTC), holds.DEFAULT_MODEL
_MONEY_KEYS = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})
_ROOT = Path(__file__).resolve().parents[1]


def _setup(tmp_path: Path, *, limit: str = "100.00") -> tuple[ChatStore, spend.Spend, int]:
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs = ChatStore(tmp_path)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    sp = spend.Spend(call=lambda _m: Decimal(1))
    with cs.write() as db:
        sp.set_budget(db, 1, Decimal(limit), MOD, actor_id=1, now=NOW)
    return cs, sp, 1


def _fin(
    db: sqlite3.Connection, sp: spend.Spend, mid: int, end: str, *, cause: str | None = None
) -> chains.Chain | None:
    if end == "ready":
        chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=NOW)
        chat.set_state(db, mid, "streaming", now=NOW)
    sp.finish(db, mid, "complete" if end == "ready" else end, cause=cause, now=NOW)
    return chains.on_step_finished(db, mid, end, now=NOW)


def _assert_no_money(payload: dict[str, object]) -> None:
    raw = json.dumps(payload)
    assert "$" not in raw and "USD" not in raw and not any(k in raw for k in _MONEY_KEYS)


def test_hold_percent_text_vectors() -> None:
    assert chains.hold_percent_text(Decimal(48), Decimal(100)) == "48.0%"
    assert chains.hold_percent_text(Decimal(32), Decimal(150)) == "21.4%"
    assert chains.hold_percent_text(Decimal("17.208"), Decimal(100)) == "17.3%"
    assert chains.hold_percent_text(Decimal("229.44"), Decimal(500)) == "45.9%"
    assert chains.hold_percent_text(Decimal(112), Decimal(100)) == "112.0%"
    assert chains.hold_percent_text(Decimal(10), None) is None
    assert chains.hold_percent_text(Decimal(10), Decimal(0)) is None
    with pytest.raises(ValueError):
        chains.hold_percent_text(Decimal(-1), Decimal(100))


def test_plan_chain_expansion_validation_and_redaction() -> None:
    spec = chains.ChainSpec(
        ("earnings-quality", "doubt-check"),
        ("example-p", "example-q"),
        "auto",
        Decimal(12),
        Decimal(100),
    )
    plan = chains.plan_chain(spec)
    assert len(plan.plan_key) == 64
    assert [s.topic_key for s in plan.steps] == ["example-p", "example-q", "example-p", "example-q"]
    assert plan.steps[2].depends_on == (0,) and plan.steps[3].depends_on == (1,)
    assert plan.hold_percent == "48.0%" and plan.fits_budget
    _assert_no_money(chains.plan_to_dict(plan))
    bad = chains.ChainSpec(("screen-coverage",), ("example-p",), "auto", Decimal(16), Decimal(100))
    with pytest.raises(ValueError):
        chains.plan_chain(bad)


def test_start_chain_guards_and_concurrent_dedupe(tmp_path: Path) -> None:
    cs, _sp, oid = _setup(tmp_path)
    with cs.write() as db:
        sid = chat.new_session(db, oid, MOD, context_bytes=0, now=NOW).id
        i1 = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        i2 = thesis.create_idea(db, owner_id=2, title="Example Z", topic_ids=(1,), now=NOW)
        _, tv = thesis.add_version(
            db, i1.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW
        )
        _, btv = thesis.add_version(
            db, i2.id, rev=1, actor_id=2, text="o", issuers=("id:xz",), now=NOW
        )
        spec = chains.ChainSpec(
            ("earnings-quality",), ("example-p",), "auto", Decimal(16), Decimal(100), tv.id
        )
        plan = chains.plan_chain(spec)
        with pytest.raises(LookupError, match="Not found"):
            chains.start_chain(db, session_id=sid, owner_id=2, plan=plan, now=NOW)
        for bad_id in (99999, btv.id):
            bp = plan._replace(thesis_version_id=bad_id)
            with pytest.raises(LookupError, match="Not found"):
                chains.start_chain(db, session_id=sid, owner_id=oid, plan=bp, now=NOW)
    db_path = tmp_path / store.FILE
    for r in range(10):
        rp = plan._replace(plan_key=f"{r:064x}")
        bar, out = threading.Barrier(2), []

        def _hit(
            b: threading.Barrier = bar,
            p: chains.PlannedChain = rp,
            dst: list[tuple[str, bool]] = out,
        ) -> None:
            with install.connect(db_path) as conn:
                b.wait(timeout=5)
                res = chains.start_chain(conn, session_id=sid, owner_id=oid, plan=p, now=NOW)
                dst.append((res.chain.id, res.created))

        t = threading.Thread(target=_hit)
        t.start()
        _hit()
        t.join(timeout=10)
        assert len(out) == 2 and out[0][0] == out[1][0]
        assert sorted(x[1] for x in out) == [False, True]


def test_modes_view_first_and_interrupted_recovery(tmp_path: Path) -> None:
    cs, sp, oid = _setup(tmp_path, limit="36.00")
    adv, req = chains.advance_next_step, chains.AdvanceRequest
    with cs.write() as db:
        sid = chat.new_session(db, oid, MOD, context_bytes=0, now=NOW).id
        spec_cls, vf_rec = chains.ChainSpec, view_first.record
        sks, sc = ("earnings-quality", "covenants"), chains.start_chain
        s1 = spec_cls(sks, ("example-p",), "grill", Decimal(16), Decimal("36.00"))
        ch = sc(db, session_id=sid, owner_id=oid, plan=chains.plan_chain(s1), now=NOW).chain
        pause = adv(db, sp, req(ch.id, oid, ch.rev), now=NOW)
        assert pause.status == "needs_you" and pause.missing_points == ("direction",)
        assert pause.hold_id is None
        _assert_no_money(chains.advance_to_dict(pause))
        vf_rec(
            db,
            owner_id=oid,
            point="direction",
            text="W",
            session_id=sid,
            chain_id=ch.id,
            now=NOW,
        )
        need_c = adv(db, sp, req(ch.id, oid, pause.chain.rev), now=NOW)
        assert need_c.status == "needs_you" and need_c.hold_id is None
        run0 = adv(db, sp, req(ch.id, oid, need_c.chain.rev, confirm_step_idx=0), now=NOW)
        assert run0.status == "running" and run0.hold_id is not None and run0.message_id is not None
        gen = chat.acquire_generation(db, run0.message_id)
        chat.begin_send(db, run0.message_id, gen, 8, now=NOW)
        chat.recover(db, now=NOW)
        sp.finish(db, run0.message_id, "interrupted", forced_unknown=True, now=NOW)
        rec = chains.recover_interrupted(db, (run0.message_id,), now=NOW)
        assert rec[0].state == "stopped" and rec[0].steps[0].cause == "interrupted"
        assert rec[0].steps[1].state == "queued"
        restarted = adv(db, sp, req(ch.id, oid, rec[0].rev, confirm_step_idx=0), now=NOW)
        assert restarted.status == "running" and restarted.message_id != run0.message_id
        assert restarted.chain.steps[0].cause is None and restarted.message_id is not None
        done0 = _fin(db, sp, restarted.message_id, "ready")
        assert done0 is not None
        refused = adv(db, sp, req(ch.id, oid, done0.rev, confirm_step_idx=1), now=NOW)
        assert refused.status == "refused" and refused.cause == "monthly budget"
        _assert_no_money(chains.advance_to_dict(refused))


def test_blocking_guided_pause_and_thesis_drift(tmp_path: Path) -> None:
    cs, sp, oid = _setup(tmp_path)
    adv, req = chains.advance_next_step, chains.AdvanceRequest
    with cs.write() as db:
        sid = chat.new_session(db, oid, MOD, context_bytes=0, now=NOW).id
        idea = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        av, sc = thesis.add_version, chains.ChainSpec
        r1, tv1 = av(db, idea.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW)
        av(db, idea.id, rev=r1.rev, actor_id=oid, text="v2", issuers=("id:xp",), now=NOW)
        sks, tp = ("earnings-quality", "covenants"), ("example-p", "example-q")
        spec = sc(sks, tp, "guided", Decimal(12), Decimal(100), tv1.id)
        plan = chains.plan_chain(spec)
        ch = chains.start_chain(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).chain
        view_first.record(
            db,
            owner_id=oid,
            point="direction",
            text="T",
            session_id=sid,
            chain_id=ch.id,
            thesis_version_id=tv1.id,
            now=NOW,
        )
        drift = chains.thesis_status(db, ch)
        assert drift == chains.ThesisDrift(1, 2, True, "written against version 1")
        _assert_no_money(chains.chain_to_dict(ch, drift=drift))
        r0 = adv(db, sp, req(ch.id, oid, ch.rev), now=NOW)
        assert r0.message_id is not None
        c1 = _fin(db, sp, r0.message_id, "failed", cause="not sent")
        assert c1 is not None and c1.steps[2].state == "blocked" and c1.state == "needs_you"
        r1s = adv(db, sp, req(ch.id, oid, c1.rev), now=NOW)
        assert r1s.step is not None and r1s.step.idx == 1 and r1s.message_id is not None
        c2 = _fin(db, sp, r1s.message_id, "ready")
        assert c2 is not None and c2.state == "needs_you"
        r3s = adv(db, sp, req(ch.id, oid, c2.rev), now=NOW)
        assert r3s.step is not None and r3s.step.idx == 3 and r3s.message_id is not None
        c3 = _fin(db, sp, r3s.message_id, "ready")
        assert c3 is not None and c3.state == "failed"
        assert chains.start_chain(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).created


def test_chains_ast_hygiene() -> None:
    src = (_ROOT / "src" / "deploy_workflow" / "iq" / "chains.py").read_text()
    tree = ast.parse(src)
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.update(node.module.split("."))
        assert not isinstance(node, ast.Assert)
    bad = {"urllib", "http", "httpx", "requests", "aiohttp", "socket", "run_start", "scheduler"}
    assert not (mods & bad)
