"""Tests for IQ Slice 2 P5 chains, percent-only holds, and thesis drift (Task 2-7b)."""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from deploy_workflow.iq import chains, chat, install, spend, store, thesis, view_first
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MOD = datetime(2026, 12, 20, 12, tzinfo=UTC), "copilot-luna-xhigh"
MONEY = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})


def _no_money(payload: object) -> None:
    text = json.dumps(payload, sort_keys=True)
    assert "$" not in text and "USD" not in text
    stack = [payload]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            assert MONEY.isdisjoint(cur)
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)


def _setup(tmp_path, *, limit: str = "100.00"):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs = ChatStore(tmp_path)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    sp = spend.Spend(call=lambda _m: Decimal("1.00"))
    with cs.write() as db:
        s1, s2, so = (chat.new_session(db, o, MOD, context_bytes=0, now=NOW).id for o in (7, 7, 8))
        sp.set_budget(db, 7, Decimal(limit), MOD, actor_id=7, now=NOW)
        ci, av = thesis.create_idea, thesis.add_version
        i1, i2 = (ci(db, owner_id=o, title=f"P{o}", topic_ids=(1,), now=NOW) for o in (7, 8))
        _, tv1 = av(db, i1.id, rev=1, actor_id=7, text="V1", issuers=("xp",), now=NOW)
        _, tv2 = av(db, i2.id, rev=1, actor_id=8, text="V2", issuers=("xq",), now=NOW)
    return cs, sp, s1, s2, so, i1.id, tv1.id, tv2.id


def _p(skills, topics, **kw):
    bud = kw.pop("bud", "100.00")
    step = Decimal(kw.pop("step", "16.00"))
    b = Decimal(bud) if bud is not None else None
    d = {"mode": "auto", "per_step_usd": step, "budget_usd": b}
    return chains.plan_chain(skill_ids=skills, topics=topics, **(d | kw))


def _adv(db, sp, cid, rev, **kw):
    return chains.advance_next_step(db, sp, chain_id=cid, owner_id=7, rev=rev, now=NOW, **kw)


def _vf(db, pt, **kw):
    view_first.record(db, **({"owner_id": 7, "point": pt, "text": "X", "now": NOW} | kw))


def test_hold_percent_text_and_plan_chain_vectors():
    hpt = chains.hold_percent_text
    assert hpt(Decimal("48.00"), Decimal("100.00")) == "48.0%"
    assert hpt(Decimal("32.00"), Decimal("150.00")) == "21.4%"
    assert hpt(Decimal("17.208"), Decimal("100.00")) == "17.3%"
    assert hpt(Decimal("229.44"), Decimal("500.00")) == "45.9%"
    assert hpt(Decimal("112.00"), Decimal("100.00")) == "112.0%"
    assert hpt(Decimal("10"), None) is None and hpt(Decimal("10"), Decimal("0")) is None
    with pytest.raises(ValueError):
        hpt(Decimal("-1"), Decimal("100.00"))
    pl = _p(("earnings-refresh",), ("id:example-p", "id:example-q"), step="56.00")
    assert len(pl.plan_key) == 64
    assert [s.topic_key for s in pl.steps] == ["id:example-p", "id:example-q"]
    assert pl.hold_percent == "112.0%" and not pl.fits_budget
    assert all(s.step_hold_percent == "56.0%" for s in pl.steps)
    _no_money(chains.plan_to_dict(pl))
    nb = _p(("whats-changed",), ("id:example-p",), bud=None)
    assert nb.hold_percent is None and not nb.fits_budget
    for bad in ("compare-issuers", "check-numbers", "no-such-skill"):
        with pytest.raises(ValueError):
            _p((bad,), ("id:example-p",))


def test_start_chain_ownership_race_and_thesis_drift(tmp_path):
    cs, _, s1, _, so, i1, tv1, tv2 = _setup(tmp_path)
    pl, sc = _p(("whats-changed",), ("id:example-p",), thesis_version_id=tv1), chains.start_chain
    with cs.write() as db:
        for sid, oid in (("f" * 32, 7), (so, 7), (s1, 8)):
            with pytest.raises(LookupError, match=r"^Not found\.$"):
                sc(db, session_id=sid, owner_id=oid, plan=pl, now=NOW)
        for bad_tv in (99999, tv2):
            bp = _p(("whats-changed",), ("id:x",), thesis_version_id=bad_tv)
            with pytest.raises(LookupError, match=r"^Not found\.$"):
                sc(db, session_id=s1, owner_id=7, plan=bp, now=NOW)
    for r in range(10):
        rp = _p(("whats-changed",), (f"id:example-p-{r}",), thesis_version_id=tv1)
        bar = threading.Barrier(2)

        def _hit() -> tuple[str, bool]:
            bar.wait(timeout=5)
            with cs.write() as db:
                got = sc(db, session_id=s1, owner_id=7, plan=rp, now=NOW)
                return got.chain.id, got.created

        with ThreadPoolExecutor(max_workers=2) as pool:
            a, b = (f.result() for f in (pool.submit(_hit), pool.submit(_hit)))
        assert a[0] == b[0] and sorted((a[1], b[1])) == [False, True]
    with cs.write() as db:
        st = sc(db, session_id=s1, owner_id=7, plan=pl, now=NOW)
        assert st.created is True and chains.thesis_status(db, st.chain).stale is False
        rv, av = thesis.idea(db, i1).rev, thesis.add_version
        av(db, i1, rev=rv, actor_id=7, text="V2", issuers=("xp",), now=NOW)
        want = chains.ThesisDrift(1, 2, True, "written against version 1")
        assert chains.thesis_status(db, st.chain) == want


def test_modes_view_first_and_interrupted_recovery(tmp_path):
    cs, sp, s1, s2, _, _, tv1, _ = _setup(tmp_path, limit="20.00")
    sc = chains.start_chain
    for mode in ("auto", "guided", "grill"):
        pl = _p(("tear-sheet",), (f"id:example-{mode}",), mode=mode, thesis_version_id=tv1)
        with cs.write() as db:
            c = sc(db, session_id=s1, owner_id=7, plan=pl, now=NOW).chain
            for pt in view_first.POINTS:
                _vf(db, pt, session_id=s2, thesis_version_id=tv1)
            res = _adv(db, sp, c.id, c.rev)
            assert res.status == "needs_you" and res.missing_points == view_first.POINTS
            assert db.execute("SELECT count(*) FROM holds").fetchone()[0] == 0
    gp = _p(("earnings-quality", "liquidity"), ("id:example-z",), mode="guided")
    with cs.write() as db:
        gc = sc(db, session_id=s1, owner_id=7, plan=gp, now=NOW).chain
        _vf(db, "direction", session_id=s1, chain_id=gc.id)
        r0 = _adv(db, sp, gc.id, gc.rev)
        assert r0.status == "running" and r0.message_id is not None and r0.hold_id is not None
        chat.set_state(db, r0.message_id, "sending", now=NOW)
        rec = chains.recover_interrupted(db, (r0.message_id,), now=NOW)
        assert (rec[0].state, rec[0].steps[0].cause) == ("stopped", "interrupted")
        assert rec[0].steps[1].state == "queued"
        r1 = _adv(db, sp, gc.id, rec[0].rev)
        assert r1.status == "running" and r1.step.cause is None
        assert r1.message_id != r0.message_id and r1.hold_id != r0.hold_id
        d0 = chains.on_step_finished(db, r1.message_id, "complete", now=NOW)
        assert d0 is not None and d0.state == "needs_you"
        r2 = _adv(db, sp, gc.id, d0.rev)
        assert r2.status == "stopped" and r2.hold_id is None
        _no_money(chains.advance_to_dict(r2))
        sp.set_budget(db, 7, Decimal("200.00"), MOD, actor_id=7, now=NOW)
        gpl = _p(("whats-changed",), ("id:g",), mode="grill")
        gr = sc(db, session_id=s1, owner_id=7, plan=gpl, now=NOW).chain
        pr = _adv(db, sp, gr.id, gr.rev)
        assert pr.status == "needs_you" and pr.missing_points == ()
        run = _adv(db, sp, gr.id, pr.chain.rev, confirm_step_idx=0)
        assert run.status == "running" and run.hold_id is not None
        fin = chains.on_step_finished(db, run.message_id, "ready", now=NOW)
        assert fin is not None and fin.state == "ready"


def test_failure_propagation_independent_branch_and_plan_release(tmp_path):
    cs, sp, s1, _, _, _, _, _ = _setup(tmp_path, limit="200.00")
    steps = (
        chains.PlannedStep(0, "whats-changed", "id:xp", (), (), "10.0%"),
        chains.PlannedStep(1, "whats-changed", "id:xq", (), (), "10.0%"),
        chains.PlannedStep(2, "doubt-check", "id:xq", (1,), (), "10.0%"),
        chains.PlannedStep(3, "whats-changed", "id:xz", (), (), "10.0%"),
        chains.PlannedStep(4, "tear-sheet", "id:xq", (2,), (), "10.0%"),
    )
    pl = chains.PlannedChain("e" * 64, "auto", None, "use_run", steps, "50.0%", True)
    with cs.write() as db:
        c = chains.start_chain(db, session_id=s1, owner_id=7, plan=pl, now=NOW).chain
        r0 = _adv(db, sp, c.id, c.rev)
        c0 = chains.on_step_finished(db, r0.message_id, "ready", now=NOW)
        r1 = _adv(db, sp, c.id, c0.rev)
        c1 = chains.on_step_finished(db, r1.message_id, "failed", now=NOW)
        assert (c1.steps[2].state, c1.steps[4].state) == ("blocked", "blocked")
        assert (c1.steps[3].state, c1.state) == ("queued", "queued")
        r3 = _adv(db, sp, c.id, c1.rev)
        assert r3.step.idx == 3 and r3.status == "running"
        c3 = chains.on_step_finished(db, r3.message_id, "ready", now=NOW)
        assert c3.state == "failed"
        _no_money(chains.chain_to_dict(c3))
        re = chains.start_chain(db, session_id=s1, owner_id=7, plan=pl, now=NOW)
        assert re.created is True and re.chain.id != c.id
