from __future__ import annotations

import ast
import decimal
import json
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import chains, chat, holds, install, spend, store, thesis, view_first
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MOD, _D = datetime(2026, 12, 20, 14, 0, tzinfo=UTC), holds.DEFAULT_MODEL, Decimal
_MONEY_KEYS = frozenset({"usd", "holdUsd", "limitUsd", "settledUsd", "balanceUsd", "priceUsd"})
_ROOT = Path(__file__).resolve().parents[1]
_ADV, _REQ = chains.advance_next_step, chains.AdvanceRequest
_SC, _PC = chains.ChainSpec, chains.plan_chain
_EQ = ("earnings-quality",)


def _setup(tmp_path, *, limit="100.00"):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs, sp = ChatStore(tmp_path), spend.Spend(call=lambda _m: _D(1))
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    with cs.write() as db:
        sp.set_budget(db, 1, _D(limit), MOD, actor_id=1, now=NOW)
        return cs, sp, 1, chat.new_session(db, 1, MOD, context_bytes=0, now=NOW).id


def _vf(db, ch, *pts):
    kw = {"owner_id": ch.owner_id, "session_id": ch.session_id, "chain_id": ch.id, "now": NOW}
    for pt in pts:
        view_first.record(db, point=pt, text="T", thesis_version_id=ch.thesis_version_id, **kw)


def _go(db, sid, spec, *pts):
    ch = chains.start_chain(db, session_id=sid, owner_id=1, plan=_PC(spec), now=NOW).chain
    _vf(db, ch, *pts)
    return ch


def _step(ctx, ch, end, cause=None, idx=None):
    db, sp = ctx
    r = _ADV(db, sp, _REQ(ch.id, ch.owner_id, ch.rev, confirm_step_idx=idx), now=NOW)
    assert r.status == "running" and (m := r.message_id) is not None and r.hold_id is not None
    if end != "failed":
        chat.begin_send(db, m, chat.acquire_generation(db, m), 8, now=NOW)
        chat.set_state(db, m, "streaming", now=NOW)
    sp.finish(db, m, "complete" if end == "ready" else end, cause=cause, now=NOW)
    f = chains.on_step_finished(db, m, end, now=NOW)
    assert f is not None
    return r, f


def _no_money(payload):
    raw = json.dumps(payload)
    assert "$" not in raw and "USD" not in raw and not any(k in raw for k in _MONEY_KEYS)


def test_planning_and_hold_percent() -> None:
    hpt = chains.hold_percent_text
    assert hpt(_D(48), _D(100)) == "48.0%" and hpt(_D(32), _D(150)) == "21.4%"
    assert hpt(_D("17.208"), _D(100)) == "17.3%" and hpt(_D("229.44"), _D(500)) == "45.9%"
    assert hpt(_D(112), _D(100)) == "112.0%" and hpt(_D(10), None) is None
    assert hpt(_D(10), _D(0)) is None and hpt(_D(10), _D(-1)) is None
    assert (hpt(_D("1e200"), _D("1e-200")) or "").endswith(".0%")
    with pytest.raises(ValueError):
        hpt(_D(-1), _D(100))
    long_d = _D(f"1.{'0' * 50000}1")
    for bad in (_D("1e1000000"), _D("1e-1000000"), _D("NaN"), _D("Infinity"), long_d):
        for a, b in ((bad, _D(100)), (_D(10), bad)):
            with pytest.raises(ValueError):
                hpt(a, b)
    tp, s1, s2 = ("example-p", "example-q"), _EQ, (*_EQ, "doubt-check")
    plan = _PC(_SC(s2, tp, "auto", _D(12), _D(100)))
    assert len(plan.plan_key) == 64 and plan.hold_percent == "48.0%" and plan.fits_budget
    assert [s.topic_key for s in plan.steps] == ["example-p", "example-q", "example-p", "example-q"]
    assert plan.steps[2].depends_on == (0,) and plan.steps[3].depends_on == (1,)
    _no_money(chains.plan_to_dict(plan))
    none_p = _PC(_SC(s1, ("example-p",), "auto", _D(12), None))
    over_p = _PC(_SC(s2, tp, "auto", _D(28), _D(100)))
    assert none_p[5:] == (None, False) and over_p[5:] == ("112.0%", False)
    with decimal.localcontext() as ctx:
        ctx.prec = 2
        ex_p = _PC(_SC(s2, tp, "auto", _D("12.34"), _D("49.35")))
        assert ex_p.hold_percent == "100.1%" and ex_p.fits_budget is False
    with pytest.raises(ValueError):
        _PC(_SC(("screen-coverage",), ("example-p",), "auto", _D(16), _D(100)))
    for sks, tps in (("earnings-quality", tp), (s1, "example-p"), (s1, b"xp")):
        with pytest.raises(TypeError):
            _PC(_SC(sks, tps, "auto", _D(12), _D(100)))


def test_start_chain_guards_and_concurrent_dedupe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, _sp, oid, sid = _setup(tmp_path)
    with cs.write() as db:
        i1 = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        i2 = thesis.create_idea(db, owner_id=2, title="Example Z", topic_ids=(1,), now=NOW)
        av, sc = thesis.add_version, chains.start_chain
        _, tv = av(db, i1.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW)
        _, btv = av(db, i2.id, rev=1, actor_id=2, text="o", issuers=("id:xz",), now=NOW)
        eq, xp = _EQ, ("example-p",)
        plan = chains.plan_chain(_SC(eq, xp, "auto", _D(16), _D(100), tv.id))
        for bad_o, bad_tv in ((2, tv.id), (oid, 99999), (oid, btv.id)):
            bp = chains.plan_chain(_SC(eq, xp, "auto", _D(16), _D(100), bad_tv))
            with pytest.raises(LookupError, match="Not found"):
                sc(db, session_id=sid, owner_id=bad_o, plan=bp, now=NOW)
        s0, pr = plan.steps[0], plan._replace
        rs = s0._replace
        v1 = ((), (rs(depends_on=(-1,)),), (rs(required_points=()),))
        v2 = ((rs(required_points=(*s0.required_points, "x")),), (rs(skill_id="screen-coverage"),))
        vp = (*(pr(steps=s) for s in v1 + v2), pr(plan_key="0" * 64), pr(plan_key="bad"))
        ts = ((s for s in plan.steps), (rs(depends_on=(0 for _ in ())),))
        t2 = ((rs(required_points=(p for p in ())),), (rs(required_points=(1,)),))
        for exc, grp in ((ValueError, vp), (TypeError, (pr(steps=s) for s in ts + t2))):
            for pl in grp:
                with pytest.raises(exc):
                    sc(db, session_id=sid, owner_id=oid, plan=pl, now=NOW)
        ch0 = sc(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).chain
        fa, h = chains._find_active, [1]
        monkeypatch.setattr(chains, "_find_active", lambda *a: None if h and h.pop() else fa(*a))
        ded = sc(db, session_id=sid, owner_id=oid, plan=plan, now=NOW)
        assert not ded.created and ded.chain.id == ch0.id
    db_path = tmp_path / store.FILE
    for r in range(10):
        rp = chains.plan_chain(_SC(eq, (f"ex-{r}",), "auto", _D(16), _D(100), tv.id))
        bar, out = threading.Barrier(2), []

        def _hit(b=bar, p=rp, dst=out) -> None:
            with install.connect(db_path) as conn:
                b.wait(timeout=5)
                dst.append(sc(conn, session_id=sid, owner_id=oid, plan=p, now=NOW))

        t = threading.Thread(target=_hit)
        t.start()
        _hit()
        t.join(timeout=10)
        c0, c1 = out
        assert c0.chain.id == c1.chain.id and sorted(x.created for x in out) == [False, True]


def test_modes_view_first_and_interrupted_recovery(tmp_path: Path) -> None:
    cs, sp, oid, sid = _setup(tmp_path, limit="36.00")
    with cs.write() as db:
        ch = _go(db, sid, _SC((*_EQ, "covenants"), ("example-p",), "grill", _D(16), _D(36)))
        p = _ADV(db, sp, _REQ(ch.id, oid, ch.rev), now=NOW)
        assert (p.status, p.hold_id, p.missing_points) == ("needs_you", None, ("direction",))
        _no_money(chains.advance_to_dict(p))
        _vf(db, ch, "direction")
        nc = _ADV(db, sp, _REQ(ch.id, oid, p.chain.rev), now=NOW)
        assert nc.status == "needs_you" and nc.hold_id is None
        r = nc.chain.rev
        for exc, rq in (
            (TypeError, _REQ(ch.id, oid, r, confirm_step_idx=False)),
            (TypeError, _REQ(ch.id, oid, r, confirm_step_idx=0.0)),
            (ValueError, _REQ(ch.id, oid, r, step_prompt="   ")),
            (chains.ChainRevisionConflict, _REQ(ch.id, oid, r - 1)),
            (LookupError, _REQ(ch.id, 2, r)),
        ):
            with pytest.raises(exc):
                _ADV(db, sp, rq, now=NOW)
        r0 = _ADV(db, sp, _REQ(ch.id, oid, r, confirm_step_idx=0), now=NOW)
        assert (r0.status, r0.hold_id is not None) == ("running", True) and (mid := r0.message_id)
        chat.begin_send(db, mid, chat.acquire_generation(db, mid), 8, now=NOW)
        chat.recover(db, now=NOW)
        sp.finish(db, mid, "interrupted", forced_unknown=True, now=NOW)
        rec = chains.recover_interrupted(db, (mid,), now=NOW)[0]
        rs0 = rec.steps
        assert (rec.state, rs0[0].cause, rs0[1].state) == ("stopped", "interrupted", "queued")
        p2 = _ADV(db, sp, _REQ(ch.id, oid, rec.rev), now=NOW)
        assert (p2.status, p2.cause) == ("needs_you", "confirm")
        assert (p2.chain.steps[0].state, p2.chain.steps[0].cause) == ("stopped", "interrupted")
        rst, d0 = _step((db, sp), p2.chain, "complete", idx=0)
        assert rst.message_id != mid and rst.chain.steps[0].cause is None
        assert d0.steps[0].state == "ready"
        ref = _ADV(db, sp, _REQ(ch.id, oid, d0.rev, confirm_step_idx=1), now=NOW)
        assert ref.status == "refused" and ref.cause == "monthly budget"
        _no_money(chains.advance_to_dict(ref))


def test_blocking_guided_auto_and_thesis_drift(tmp_path: Path) -> None:
    cs, sp, oid, sid = _setup(tmp_path)
    with cs.write() as db:
        idea = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        av, sc = thesis.add_version, chains.start_chain
        r1, tv1 = av(db, idea.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW)
        av(db, idea.id, rev=r1.rev, actor_id=oid, text="v2", issuers=("id:xp",), now=NOW)
        sks, tp = ("earnings-quality", "covenants", "doubt-check"), ("example-p", "example-q")
        spec = _SC(sks, tp, "guided", _D(12), _D(100), tv1.id)
        ch = _go(db, sid, spec, "direction", "what_would_change")
        drift = chains.thesis_status(db, ch)
        assert drift == chains.ThesisDrift(1, 2, True, "written against version 1")
        assert chains.thesis_status(db, ch._replace(owner_id=2)) is None
        for bad_ch in (ch._replace(owner_id=True), ch._replace(thesis_version_id=True)):
            with pytest.raises(TypeError):
                chains.thesis_status(db, bad_ch)
        _no_money(chains.chain_to_dict(ch, drift=drift))
        _, cur = _step((db, sp), ch, "failed", "not sent")
        assert cur.state == "needs_you"
        assert cur.steps[2].state == "blocked" and cur.steps[4].state == "blocked"
        for idx in (1, 3, 5):
            rs, cur = _step((db, sp), cur, "ready")
            assert rs.step is not None and rs.step.idx == idx
            assert cur.state == ("failed" if idx == 5 else "needs_you")
        assert sc(db, session_id=sid, owner_id=oid, plan=chains.plan_chain(spec), now=NOW).created
        ts = _go(db, sid, _SC(("tear-sheet",), ("example-p",), "auto", _D(12), _D(100)))
        p0 = _ADV(db, sp, _REQ(ts.id, oid, ts.rev), now=NOW)
        assert p0.status == "needs_you" and p0.missing_points == view_first.POINTS
        _vf(db, ts, *view_first.POINTS)
        assert _step((db, sp), p0.chain, "ready")[1].state == "ready"
        for end in ("stopped", "capped"):
            for s_arg, tag in ((_EQ, "s"), ((*_EQ, "covenants"), "m")):
                sp1 = _SC(s_arg, (f"ex-{end}-{tag}",), "auto", _D(12), _D(100))
                ec = _go(db, sid, sp1, "direction")
                _, f = _step((db, sp), ec, end)
                assert (f.state, f.steps[0].state, f.steps[0].cause) == ("failed", "failed", end)
                assert len(f.steps) == 1 or f.steps[1].state == "blocked"
                assert _ADV(db, sp, _REQ(ec.id, oid, f.rev), now=NOW).status == "failed"
                assert sc(db, session_id=sid, owner_id=oid, plan=_PC(sp1), now=NOW).created
        ic = _go(db, sid, _SC(_EQ, ("ex-int",), "auto", _D(12), _D(100)), "direction")
        res, fi = _step((db, sp), ic, "interrupted")
        s0 = fi.steps[0]
        assert (fi.state, s0.state, s0.cause) == ("stopped", "stopped", "interrupted")
        ret = _ADV(db, sp, _REQ(ic.id, oid, fi.rev), now=NOW)
        assert ret.status == "running" and ret.message_id not in (None, res.message_id)
        assert ret.hold_id is not None and ret.chain.steps[0].cause is None


def test_chains_ast_hygiene() -> None:
    tree = ast.parse((_ROOT / "src" / "deploy_workflow" / "iq" / "chains.py").read_text())
    mods: set[str] = set()
    for node in ast.walk(tree):
        assert not isinstance(node, ast.Assert)
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.update(node.module.split("."))
    bad = {"urllib", "http", "httpx", "requests", "aiohttp", "socket", "run_start", "scheduler"}
    assert not (mods & bad)
