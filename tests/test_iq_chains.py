from __future__ import annotations

import ast
import importlib
import threading
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.iq import chains, chat, holds, install, spend, store, thesis, view_first
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MOD, _D = datetime(2026, 12, 20, 14, 0, tzinfo=UTC), holds.DEFAULT_MODEL, Decimal
_ROOT = Path(__file__).resolve().parents[1]
_ADV, _REQ = chains.advance_next_step, chains.AdvanceRequest
_SC, _PC = chains.ChainSpec, chains.plan_chain
_EQ = ("earnings-quality",)


def _setup(tmp_path: Path, *, limit: str = "100.00") -> tuple[ChatStore, spend.Spend, int, str]:
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs, sp = ChatStore(tmp_path), spend.Spend(call=lambda _m: _D(1))
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    with cs.write() as db:
        sp.set_budget(db, 1, _D(limit), MOD, actor_id=1, now=NOW)
        return cs, sp, 1, chat.new_session(db, 1, MOD, context_bytes=0, now=NOW).id


def _vf(db, ch, *pts) -> None:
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
    m = r.message_id
    assert r.status == "running" and m is not None and r.hold_id is not None
    if end != "failed":
        chat.begin_send(db, m, chat.acquire_generation(db, m), 8, now=NOW)
        chat.set_state(db, m, "streaming", now=NOW)
    sp.finish(db, m, "complete" if end == "ready" else end, cause=cause, now=NOW)
    f = chains.on_step_finished(db, m, end, now=NOW)
    assert f is not None
    return r, f


def test_reexports_and_chains_ast_hygiene() -> None:
    cp = importlib.import_module("deploy_workflow.iq.chains_plan")
    names = (
        "AdvanceRequest AdvanceResult Chain ChainMode ChainRevisionConflict ChainSpec ChainStep "
        "PlannedChain PlannedStep StartResult ThesisDrift advance_to_dict chain_to_dict "
        "hold_percent_text plan_chain plan_to_dict"
    ).split()
    for name in names:
        assert getattr(chains, name) is getattr(cp, name)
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


def test_start_chain_guards_and_concurrent_dedupe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cs, _sp, oid, sid = _setup(tmp_path)
    with cs.write() as db:
        fsid = chat.new_session(db, 2, MOD, context_bytes=0, now=NOW).id
        i1 = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        i2 = thesis.create_idea(db, owner_id=2, title="Example Z", topic_ids=(1,), now=NOW)
        av, sc = thesis.add_version, chains.start_chain
        _, tv = av(db, i1.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW)
        _, btv = av(db, i2.id, rev=1, actor_id=2, text="o", issuers=("id:xz",), now=NOW)
        plan = _PC(_SC(_EQ, ("example-p",), "auto", _D(16), _D(100), tv.id))
        bad_g = (("0" * 32, oid, tv.id), (fsid, oid, tv.id), (sid, 2, tv.id))
        for bs, bo, btv_id in (*bad_g, (sid, oid, 99999), (sid, oid, btv.id)):
            bp = _PC(_SC(_EQ, ("example-p",), "auto", _D(16), _D(100), btv_id))
            with pytest.raises(LookupError, match="Not found"):
                sc(db, session_id=bs, owner_id=bo, plan=bp, now=NOW)
        with pytest.raises(ValueError):
            sc(db, session_id=sid, owner_id=oid, plan=plan._replace(plan_key="0" * 64), now=NOW)
        with pytest.raises(TypeError):
            sc(db, session_id=sid, owner_id=oid, plan=None, now=NOW)
        ch0 = sc(db, session_id=sid, owner_id=oid, plan=plan, now=NOW).chain
        fa, h = chains._find_active, [1]
        monkeypatch.setattr(chains, "_find_active", lambda *a: None if h and h.pop() else fa(*a))
        ded = sc(db, session_id=sid, owner_id=oid, plan=plan, now=NOW)
        assert not ded.created and ded.chain.id == ch0.id
    db_path = tmp_path / store.FILE
    for r in range(10):
        rp = _PC(_SC(_EQ, (f"ex-{r}",), "auto", _D(16), _D(100), tv.id))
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


def test_modes_view_first_prompt_and_interrupted_recovery(tmp_path: Path) -> None:
    cs, sp, oid, sid = _setup(tmp_path, limit="36.00")
    with cs.write() as db:
        ch = _go(db, sid, _SC((*_EQ, "covenants"), ("example-p",), "grill", _D(16), _D(36)))
        p = _ADV(db, sp, _REQ(ch.id, oid, ch.rev), now=NOW)
        assert (p.status, p.hold_id, p.missing_points) == ("needs_you", None, ("direction",))
        _vf(db, ch, "direction")
        nc = _ADV(db, sp, _REQ(ch.id, oid, p.chain.rev), now=NOW)
        assert (nc.status, nc.cause, nc.hold_id) == ("needs_you", "confirm", None)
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
        for bad_ids in ("1", b"\x01", bytearray(b"\x01"), memoryview(b"\x01")):
            with pytest.raises(TypeError):
                chains.recover_interrupted(db, bad_ids, now=NOW)
        r0 = _ADV(db, sp, _REQ(ch.id, oid, r, confirm_step_idx=0, step_prompt="Custom"), now=NOW)
        mid = r0.message_id
        assert (r0.status, r0.hold_id is not None) == ("running", True) and mid is not None
        assert any(m.role == "analyst" and m.body == "Custom" for m in chat.transcript(db, sid))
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
        assert (ref.chain.steps[1].state, ref.chain.steps[1].cause) == ("stopped", "monthly budget")


def test_guided_blocking_and_thesis_drift(tmp_path: Path) -> None:
    cs, sp, oid, sid = _setup(tmp_path, limit="200.00")
    with cs.write() as db:
        idea = thesis.create_idea(db, owner_id=oid, title="Example P", topic_ids=(1,), now=NOW)
        av, sc = thesis.add_version, chains.start_chain
        r1, tv1 = av(db, idea.id, rev=1, actor_id=oid, text="v1", issuers=("id:xp",), now=NOW)
        _, tv2 = av(db, idea.id, rev=r1.rev, actor_id=oid, text="v2", issuers=("id:xp",), now=NOW)
        sks, tp = ("earnings-quality", "covenants", "doubt-check"), ("example-p", "example-q")
        spec = _SC(sks, tp, "guided", _D(12), _D(100), tv1.id)
        ch = _go(db, sid, spec, "direction", "what_would_change")
        d1 = chains.thesis_status(db, ch)
        assert d1 == chains.ThesisDrift(1, 2, True, "written against version 1")
        d2 = chains.thesis_status(db, ch._replace(thesis_version_id=tv2.id))
        assert d2 == chains.ThesisDrift(2, 2, False, None)
        assert chains.thesis_status(db, ch._replace(thesis_version_id=None)) is None
        assert chains.thesis_status(db, ch._replace(owner_id=2)) is None
        for bad_ch in (ch._replace(owner_id=True), ch._replace(thesis_version_id=True)):
            with pytest.raises(TypeError):
                chains.thesis_status(db, bad_ch)
        with pytest.raises(ValueError):
            chains.on_step_finished(db, 1, "unknown", now=NOW)
        assert chains.on_step_finished(db, 99999, "ready", now=NOW) is None
        _, cur = _step((db, sp), ch, "failed", "not sent")
        cs2, cs4 = cur.steps[2].state, cur.steps[4].state
        assert (cur.state, cs2, cs4) == ("needs_you", "blocked", "blocked")
        for idx in (1, 3, 5):
            rs, cur = _step((db, sp), cur, "ready")
            assert rs.step is not None and rs.step.idx == idx
            assert cur.state == ("failed" if idx == 5 else "needs_you")
        assert sc(db, session_id=sid, owner_id=oid, plan=_PC(spec), now=NOW).created


def test_blocking_guided_auto_and_thesis_drift(tmp_path: Path) -> None:
    cs, sp, oid, sid = _setup(tmp_path, limit="200.00")
    with cs.write() as db:
        sc = chains.start_chain
        ts = _go(db, sid, _SC(("tear-sheet",), ("example-p",), "auto", _D(12), _D(100)))
        p0 = _ADV(db, sp, _REQ(ts.id, oid, ts.rev), now=NOW)
        assert (p0.status, p0.missing_points, p0.hold_id) == ("needs_you", view_first.POINTS, None)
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
