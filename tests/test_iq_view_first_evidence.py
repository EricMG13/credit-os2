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

NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)
TS, C1, C2 = "2026-12-20T12:00:00+00:00", "1" * 32, "2" * 32


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    ChatStore(tmp_path)
    install.ensure(tmp_path, thesis.FAMILY)
    install.ensure(tmp_path, FAMILY)
    with install.connect(tmp_path / store.FILE) as db, db:
        db.execute("BEGIN IMMEDIATE")
        s1 = chat.new_session(db, 7, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
        s2 = chat.new_session(db, 7, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
        so = chat.new_session(db, 8, "copilot-luna-xhigh", context_bytes=0, now=NOW).id
        idea = thesis.create_idea(db, owner_id=7, title="Example P", topic_ids=(1,), now=NOW)
        r1, tv1 = thesis.add_version(
            db, idea.id, rev=1, actor_id=7, text="V1", issuers=("id:xp",), now=NOW
        )
        _, tv2 = thesis.add_version(
            db, idea.id, rev=r1.rev, actor_id=7, text="V2", issuers=("id:xp",), now=NOW
        )
        for cid, dig in ((C1, "a" * 64), (C2, "b" * 64)):
            db.execute(
                "INSERT INTO iq_chains VALUES (?,?,7,?,'auto',?,'use_run','queued',1,?,?)",
                (cid, s1, dig, tv1.id, TS, TS),
            )
    return tmp_path / store.FILE, s1, s2, so, tv1.id, tv2.id


def test_evidence_check_all_outcomes_and_gaps():
    q = ev.EvidenceQuery("Earnings", "3Q26", "TL B", "v2", event_date="2026-10-15")
    run = ev.EvidenceRun("runs/p1", "d1", "2026-10-20", "3Q26", ("tl b",), "v2", "public")
    pub = ev.EvidenceFile(1, "notes.txt", "public", "attached", "h1")
    old_priv = ev.EvidenceFile(2, "old.txt", "private", "replaced", "h2")
    ok = ev.check_evidence(q, run, (pub, old_priv))
    assert (ok.outcome, ok.label, ok.offers, ok.gaps) == ("use_run", "run", ("use_run",), ())
    assert ok.private_input is False and ok.run_folder == "runs/p1"
    gap_run = ev.EvidenceRun("runs/p2", "d2", "bad-as-of", "2Q26", None, None, "private")
    gap = ev.check_evidence(q, gap_run, ())
    assert (gap.outcome, gap.label, gap.private_input) == ("use_run_with_gap", "run with gap", True)
    assert gap.offers == ("use_run_with_gap", "draft_run")
    for field, reason in (
        ("event", "unreadable_date"),
        ("instrument", "not_recorded_in_run"),
        ("terms_version", "not_recorded_in_run"),
    ):
        assert ev.EvidenceGap(field, reason) in gap.gaps
    bad_ev = ev.EvidenceQuery("Earnings", "3Q26", None, None, event_date="not-a-date")
    assert ev.EvidenceGap("event", "unreadable_date") in ev.check_evidence(bad_ev, run, ()).gaps
    late_ev = ev.EvidenceQuery("Earnings", "3Q26", None, None, event_date="2026-11-01")
    assert ev.EvidenceGap("event", "event_after_run") in ev.check_evidence(late_ev, run, ()).gaps
    att_priv = ev.EvidenceFile(3, "deck.pdf", "private", "attached", "h3")
    files = ev.check_evidence(q, None, (att_priv, old_priv))
    assert (files.outcome, files.label, files.private_input) == ("use_files", "no run", True)
    assert files.offers == ("use_files", "draft_run")
    draft = ev.check_evidence(q, None, (old_priv,))
    assert (draft.outcome, draft.label, draft.private_input) == ("draft_run", "no run", False)
    assert draft.offers == ("use_files", "draft_run")


def _rec(db, **kw):
    base = {"owner_id": 7, "point": "direction", "text": "Long", "now": NOW}
    vf.record(db, **(base | kw))


def test_view_first_validation_and_non_oracle_errors(tmp_path):
    dbp, _, _, so, tv1, tv2 = _setup(tmp_path)
    assert vf.POINTS == ("direction", "call", "order_of_names", "what_would_change")
    labels = ("Direction", "The call", "Order of names", "What would change the view")
    assert tuple(vf.POINT_LABELS[p] for p in vf.POINTS) == labels
    assert "mode" not in inspect.signature(vf.require_for_step).parameters
    with install.connect(dbp) as db:
        with pytest.raises(ValueError):
            _rec(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            for bad_owner in (True, 0, -1, "7"):
                with pytest.raises((TypeError, ValueError)):
                    _rec(db, owner_id=bad_owner)
            for bad_text in ("", "   ", "x" * 2001, "a\x00b", "a\x07b", "a\u200bb", "a\ud800b"):
                with pytest.raises(ValueError):
                    _rec(db, text=bad_text)
            with pytest.raises(ValueError):
                _rec(db, point="bad")
            for kw in (
                {"session_id": "f" * 32},
                {"session_id": so},
                {"chain_id": "f" * 32},
                {"owner_id": 8, "chain_id": C1},
                {"thesis_version_id": 99999},
                {"owner_id": 8, "thesis_version_id": tv1},
            ):
                with pytest.raises(LookupError) as exc:
                    _rec(db, **kw)
                assert str(exc.value) == "Not found."
            with pytest.raises(ValueError):
                _rec(db, chain_id=C1, thesis_version_id=tv2)


def test_view_first_scope_and_publish_gate(tmp_path):
    dbp, s1, s2, _, tv1, tv2 = _setup(tmp_path)
    cpv = vf.check_publish_view_first
    with install.connect(dbp) as db:
        kw = {"session_id": s1, "chain_id": C1, "thesis_version_id": tv1}
        with db:
            db.execute("BEGIN IMMEDIATE")
            for p in vf.POINTS:
                _rec(db, point=p, text=f"View\n{p}", **kw)
        assert vf.missing_points(db, owner_id=7, required=vf.POINTS, **kw) == ()
        vf.require_for_step(db, owner_id=7, required=vf.POINTS, **kw)
        for oid, sid, cid, tv in (
            (7, s2, C1, tv1),
            (7, s1, C2, tv1),
            (7, s1, C1, tv2),
            (8, s1, C1, tv1),
        ):
            sk = {"session_id": sid, "chain_id": cid, "thesis_version_id": tv}
            with pytest.raises(vf.ViewFirstRequired) as exc:
                vf.require_for_step(db, owner_id=oid, required=vf.POINTS, **sk)
            assert exc.value.missing == vf.POINTS
        for err, aid, act, tv in (
            (PermissionError, 7, False, tv1),
            ((TypeError, ValueError), True, True, tv1),
            (vf.ViewFirstRequired, 7, True, tv2),
        ):
            with pytest.raises(err):
                cpv(db, author_id=aid, author_active=act, thesis_version_id=tv)
        for aid, tv in ((7, 99999), (8, tv1)):
            with pytest.raises(LookupError) as exc:
                cpv(db, author_id=aid, author_active=True, thesis_version_id=tv)
            assert str(exc.value) == "Not found."
        cpv(db, author_id=7, author_active=True, thesis_version_id=tv1)
