"""Tests for P2 evidence check and D1021 view-first enforcement (Task 2-7a)."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime

import pytest

import deploy_workflow.iq.evidence as ev
import deploy_workflow.iq.view_first as vf
from deploy_workflow.iq import chat, install, store, thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, _MOD = datetime(2026, 12, 20, 12, tzinfo=UTC), "copilot-luna-xhigh"
TS, C1, C2 = "2026-12-20T12:00:00+00:00", "1" * 32, "2" * 32


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    ChatStore(tmp_path)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    with install.connect(tmp_path / store.FILE) as db, db:
        db.execute("BEGIN IMMEDIATE")
        ns, ci, av = chat.new_session, thesis.create_idea, thesis.add_version
        s1, s2, so = (ns(db, o, _MOD, context_bytes=0, now=NOW).id for o in (7, 7, 8))
        i1, i2 = (ci(db, owner_id=o, title=f"P{o}", topic_ids=(1,), now=NOW) for o in (7, 8))
        r1, tv1 = av(db, i1.id, rev=1, actor_id=7, text="V1", issuers=("id:xp",), now=NOW)
        _, tv2 = av(db, i1.id, rev=r1.rev, actor_id=7, text="V2", issuers=("id:xp",), now=NOW)
        _, tv_o = av(db, i2.id, rev=1, actor_id=8, text="O", issuers=("id:xo",), now=NOW)
        c_sql = "INSERT INTO iq_chains VALUES (?,?,7,?,'auto',?,'use_run','queued',1,?,?)"
        for c, d in ((C1, "a" * 64), (C2, "b" * 64)):
            db.execute(c_sql, (c, s1, d, tv1.id, TS, TS))
    return tmp_path / store.FILE, s1, s2, so, tv1.id, tv2.id, tv_o.id


def _ev(ao, dt, want="event_after_run"):
    q = ev.EvidenceQuery("E", "3Q26", None, None, dt)
    r = ev.check_evidence(q, ev.EvidenceRun("p", "d", ao, "3Q26", None, None, "public"), ())
    assert r.outcome == ("use_run" if want is None else "use_run_with_gap")
    assert r.gaps == () if want is None else ev.EvidenceGap("event", want) in r.gaps


def test_evidence_check_all_outcomes_and_gaps():
    q_c, r_c, f_c = ev.EvidenceQuery, ev.EvidenceRun, ev.EvidenceFile
    q = q_c("Earnings", "3Q26", "TL B", "v2", event_date="2026-10-15")
    run = r_c("runs/p1", "d1", "2026-10-20", "3Q26", ("tl b",), "v2", "public")
    old_p = f_c(2, "o.txt", "private", "replaced", "h2")
    ok = ev.check_evidence(q, run, (f_c(1, "n.txt", "public", "attached", "h1"), old_p))
    assert (ok.outcome, ok.label, ok.offers, ok.gaps) == ("use_run", "run", ("use_run",), ())
    assert ok.private_input is False and ok.run_folder == "runs/p1"
    gap = ev.check_evidence(q, r_c("runs/p2", "d2", "bad", "2Q26", None, None, "private"), ())
    assert (gap.outcome, gap.label, gap.private_input) == ("use_run_with_gap", "run with gap", True)
    assert gap.offers == ("use_run_with_gap", "draft_run")
    got = {g.field: g.reason for g in gap.gaps}
    assert got.items() >= {"event": "unreadable_date", "instrument": "not_recorded_in_run"}.items()
    assert got["terms_version"] == "not_recorded_in_run"
    files = ev.check_evidence(q, None, (f_c(3, "d.pdf", "private", "attached", "h3"), old_p))
    assert (files.outcome, files.label, files.private_input) == ("use_files", "no run", True)
    draft = ev.check_evidence(q, None, (old_p,))
    assert (draft.outcome, draft.label, draft.private_input) == ("draft_run", "no run", False)
    assert files.offers == draft.offers == ("use_files", "draft_run")
    _ev("2026-10-20", "bad", "unreadable_date")
    _ev("2026-10-20", "2026-11-01")
    _ev("2026-12-20T01:00:00+09:00", "2026-12-20T12:00:00+00:00")
    _ev("2026-12-20T01:00:00", "2026-12-20T23:00:00")
    _ev("2026-12-20T23:00:00-05:00", "2026-12-21T01:00:00+00:00", None)
    _ev("2026-12-20T01:00:00", "2026-12-20T02:00:00+00:00")
    _ev("2026-12-20", "20261221", "unreadable_date")
    _ev("2026-12-20", "2026-W01-1", "unreadable_date")


def _rec(db, **kw):
    vf.record(db, **({"owner_id": 7, "point": "direction", "text": "Long", "now": NOW} | kw))


def _nf(fn, db, *cases):
    for kw in cases:
        with pytest.raises(LookupError, match=r"^Not found\.$"):
            fn(db, **kw)


def test_view_first_validation_and_non_oracle_errors(tmp_path):
    dbp, _, _, so, t1, t2, to = _setup(tmp_path)
    assert vf.POINTS == ("direction", "call", "order_of_names", "what_would_change")
    labels = ("Direction", "The call", "Order of names", "What would change the view")
    assert tuple(vf.POINT_LABELS[p] for p in vf.POINTS) == labels
    assert "mode" not in inspect.signature(vf.require_for_step).parameters
    with install.connect(dbp) as db:
        with pytest.raises(ValueError):
            _rec(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            def _bad(exc, *cases):
                for kw in cases:
                    with pytest.raises(exc):
                        _rec(db, **kw)
            _bad((TypeError, ValueError), *({"owner_id": b} for b in (True, 0, -1, "7")))
            bads = ("", "   ", "x" * 2001, "a\x00b", "a\x07b", "a\u200bb", "a\ud800b")
            _bad(ValueError, *({"text": t} for t in bads))
            _bad(ValueError, {"point": "bad"}, {"chain_id": C1, "thesis_version_id": t2})
            _bad(TypeError, {"chain_id": C1, "thesis_version_id": True})
            with pytest.raises(ValueError, match="subject_key"):
                _rec(db, subject_key="   ")
            _nf(_rec, db, {"session_id": "f" * 32}, {"session_id": so}, {"chain_id": "f" * 32})
            _nf(_rec, db, {"owner_id": 8, "chain_id": C1}, {"owner_id": 8, "thesis_version_id": t1})
            _nf(_rec, db, {"thesis_version_id": 99999}, {"chain_id": C1, "thesis_version_id": to})


def test_view_first_scope_and_publish_gate(tmp_path):
    dbp, s1, s2, _, tv1, tv2, _ = _setup(tmp_path)
    cpv, req, pts = vf.check_publish_view_first, vf.require_for_step, vf.POINTS
    with install.connect(dbp) as db:
        kw = {"session_id": s1, "chain_id": C1, "thesis_version_id": tv1}
        with db:
            db.execute("BEGIN IMMEDIATE")
            for p in pts:
                _rec(db, point=p, text=f"View\n{p}", **kw)
        assert vf.missing_points(db, owner_id=7, required=pts, **kw) == ()
        with pytest.raises(TypeError):
            vf.missing_points(db, owner_id=7, required=pts, thesis_version_id=True)
        req(db, owner_id=7, required=pts, **kw)
        for o, s, c, t in ((7, s2, C1, tv1), (7, s1, C2, tv1), (7, s1, C1, tv2), (8, s1, C1, tv1)):
            with pytest.raises(vf.ViewFirstRequired) as exc:
                req(db, owner_id=o, required=pts, session_id=s, chain_id=c, thesis_version_id=t)
            assert exc.value.missing == pts
        with pytest.raises(PermissionError):
            cpv(db, author_id=7, author_active=False, thesis_version_id=tv1)
        with pytest.raises((TypeError, ValueError)):
            cpv(db, author_id=True, author_active=True, thesis_version_id=tv1)
        with pytest.raises(vf.ViewFirstRequired):
            cpv(db, author_id=7, author_active=True, thesis_version_id=tv2)
        _nf(cpv, db, {"author_id": 7, "author_active": True, "thesis_version_id": 99999})
        _nf(cpv, db, {"author_id": 8, "author_active": True, "thesis_version_id": tv1})
        cpv(db, author_id=7, author_active=True, thesis_version_id=tv1)
