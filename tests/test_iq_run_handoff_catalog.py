"""Tests for IQ Slice 2 skills catalog, A5 run hand-off, and AST hygiene (Task 2-7b1)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from deploy_vii.contracts import DEACTIVATED_PATHWAYS, PATHWAY_MODULES
from deploy_workflow.iq import chat, install, run_handoff, skills_catalog, store, thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY

NOW, MOD = datetime(2026, 12, 20, 12, tzinfo=UTC), "copilot-luna-xhigh"
DIG_A, DIG_B = "a" * 64, "b" * 64
_NET = {"urllib", "http", "httpx", "requests", "aiohttp", "socket"}
BANNED_MODS = frozenset(_NET | {"run_start", "scheduler"})
BANNED_IDS = frozenset({"summary", "submit", "resume"})
IQ_DIR = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "iq"


def _setup(tmp_path):
    tmp_path.chmod(0o700)
    store.Store(tmp_path)
    cs = ChatStore(tmp_path)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(tmp_path, fam)
    with cs.write() as db:
        sa, sb = (chat.new_session(db, 7, MOD, context_bytes=0, now=NOW).id for _ in (1, 2))
        sql = (
            "INSERT INTO files(session_id,name,sha256,size,mark,state)"
            "VALUES(?,'p.txt',?,10,'public','attached'),"
            "(?,'q.txt',?,10,'private','attached'),(?,'r.txt',?,10,'public','replaced')"
        )
        db.execute(sql, (sa, DIG_A, sa, DIG_B, sb, DIG_A))
        fids = [r[0] for r in db.execute("SELECT id FROM files ORDER BY id")]
    return cs, sa, sb, fids[0], fids[1], fids[2]


def _dr(db, sid, **kw):
    d = {"owner_id": 7, "issuer_key": "id:xp", "issuer_name": "Example P"}
    kw.setdefault("purpose", "credit_snapshot")
    req = run_handoff.DraftRequest(session_id=sid, **(d | kw))
    return run_handoff.create_or_reopen_draft(db, req, now=NOW)


def _accept(_draft, _run_id, _digest) -> None:
    return None


def _rec(db, did, sid, rid, dig):
    req = run_handoff.DraftBindRequest(did, sid, rid, dig)
    return run_handoff.record_draft_result(db, req, now=NOW, verify=_accept)


def test_skills_catalog_stage_map_and_filter():
    assert {s.stage for s in skills_catalog.SKILLS} == set(range(7))
    assert all(not any(ch.isdigit() for ch in s.id + s.name) for s in skills_catalog.SKILLS)
    avail = {s.id: s for s in skills_catalog.SKILLS if s.available}
    assert all(s.topic_scope == "one" and s.slice == 2 for s in avail.values())
    vf = {k: s.view_first_points for k, s in avail.items()}
    assert vf["tear-sheet"] == ("direction", "call", "order_of_names", "what_would_change")
    assert vf["earnings-refresh"] == ("direction", "what_would_change")
    assert vf["relative-value"] == ("direction", "order_of_names")
    assert vf["doubt-check"] == ("what_would_change",)
    assert all(vf[k] == ("direction",) for k in ("earnings-quality", "liquidity", "covenants"))
    no_vf = {"set-up-issuer", "whats-changed", "frame-question", "check-evidence", "draft-run"}
    assert {k for k, v in vf.items() if not v} == no_vf and len(vf) == 12
    un = {s.id: s for s in skills_catalog.SKILLS if not s.available}
    many = {"screen-coverage", "theme-map", "compare-issuers", "theme-sheet"}
    assert all(un[k].topic_scope == "many" and un[k].slice == 3 for k in many)
    assert all(un[k].slice == 3 for k in ("bull-and-bear", "devils-advocate"))
    assert un["check-numbers"].unavailable_reason == "Sign-off is switched off."
    s4 = {"set-up-desk", "idea-from-news", "committee-prep", "morning-note", "document-grid"}
    s5 = {"thesis-check", "set-monitors", "event-impact", "catalyst-calendar"}
    assert all(un[k].slice == 4 for k in s4) and all(un[k].slice == 5 for k in s5)
    stages = tuple(s.stage for s in skills_catalog.SKILLS)
    assert stages == tuple(sorted(stages))
    assert skills_catalog.get_skill("tear-sheet").stage == 5
    with pytest.raises(LookupError):
        skills_catalog.get_skill("missing-skill")
    assert any(s.id == "tear-sheet" for s in skills_catalog.filter_skills(5, "tear"))
    for bad in (-1, 7, True, False):
        with pytest.raises(ValueError):
            skills_catalog.filter_skills(bad, "")


def test_run_handoff_validation_and_privacy(tmp_path):
    want = (frozenset(PATHWAY_MODULES) - DEACTIVATED_PATHWAYS) - {"custom"}
    assert run_handoff.ACTIVE_PURPOSES == want
    cs, sa, sb, fp_pub, fp_priv, f_rep = _setup(tmp_path)
    with cs._db() as raw, pytest.raises(ValueError):
        _dr(raw, sa)
    with cs.write() as db:
        for bad_p in ("short_snapshot", "custom", "unknown"):
            with pytest.raises(ValueError):
                _dr(db, sa, purpose=bad_p)
        bad_kw = (
            {"owner_id": True},
            {"file_ids": (True,)},
            {"file_ids": bytes([1])},
            {"file_ids": {1: "x"}},
            {"file_ids": "1"},
        )
        for kw in bad_kw:
            with pytest.raises(TypeError):
                _dr(db, sa, **kw)
        with pytest.raises(ValueError):
            _dr(db, sa, issuer_key="id:x\x00p")
        with pytest.raises(LookupError):
            _dr(db, sa, file_ids=(f_rep,))
        with pytest.raises(ValueError):
            _dr(db, sb, issuer_key="id:xq", issuer_name="Example Q", file_ids=(f_rep,))
        da = _dr(db, sa, file_ids=(fp_pub, fp_priv))
        assert da.created is True and da.draft.label == "private" and da.draft.continue_url is None
        re = _dr(db, sa, file_ids=(fp_pub,), issuer_run_label="public")
        assert re.created is False and re.draft.id == da.draft.id and re.draft.label == "private"
        pub = _dr(
            db,
            sa,
            purpose="covenant_refinancing",
            file_ids=(fp_pub,),
            issuer_run_label="public",
        )
        assert pub.created is True and pub.draft.label == "public" and pub.draft.rev == 1
        upg = _dr(db, sa, purpose="covenant_refinancing", file_ids=(fp_priv,))
        assert not upg.created and upg.draft.id == pub.draft.id
        assert upg.draft.label == "private" and upg.draft.rev == 2
        priv_run = _dr(db, sa, purpose="relative_value", issuer_run_label="private").draft
        assert priv_run.label == "private"
        sp = chat.new_session(db, 7, MOD, context_bytes=0, label="private", now=NOW).id
        sp_draft = _dr(db, sp, file_ids=(), issuer_run_label="public").draft
        assert sp_draft.label == "private"


def test_run_handoff_reverse_order_binding(tmp_path):
    cs, sa, sb, fp_pub, _, _ = _setup(tmp_path)
    with cs.write() as db:
        da = _dr(db, sa, file_ids=(fp_pub,), issuer_run_label="public").draft
        db_b = _dr(db, sb, issuer_key="id:xq", issuer_name="Example Q", purpose="earnings_update")
        q_sess = "SELECT id, rev, state, label FROM sessions ORDER BY id"
        snap = db.execute(q_sess).fetchall()
        msg_n = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
        hold_n = db.execute("SELECT COUNT(*) FROM holds").fetchone()[0]
        with pytest.raises(LookupError):
            _rec(db, da.id, sb, "rA", DIG_A)
        for bad_d in ("abc", DIG_A.upper(), "z" * 64):
            with pytest.raises(ValueError):
                _rec(db, da.id, sa, "rA", bad_d)
        rb = _rec(db, db_b.draft.id, sb, "runB", DIG_B)
        ra = _rec(db, da.id, sa, "runA", DIG_A)
        assert (rb.state, ra.state) == ("ready", "ready")
        assert (rb.returned_run_id, rb.delivery_digest) == ("runB", DIG_B)
        assert (ra.returned_run_id, ra.delivery_digest) == ("runA", DIG_A)
        rep = _rec(db, da.id, sa, "runA", DIG_A)
        assert rep.returned_run_id == "runA" and rep.rev == ra.rev
        with pytest.raises(ValueError):
            _rec(db, da.id, sa, "runX", DIG_A)
        with pytest.raises(ValueError):
            _rec(db, da.id, sa, "runA", DIG_B)
        q_ev = "SELECT kind, body FROM events WHERE session_id=? ORDER BY seq"
        rows = [(r[0], r[1]) for r in db.execute(q_ev, (sa,)).fetchall()]
        sb_rows = [(r[0], r[1]) for r in db.execute(q_ev, (sb,)).fetchall()]
        assert rows == [("notice", "run ready")] and len(rows) == 1
        assert sb_rows == [("notice", "run ready")]
        assert db.execute(q_sess).fetchall() == snap
        assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == msg_n
        assert db.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == hold_n
        fresh = _dr(db, sa, file_ids=(fp_pub,))
        assert fresh.created is True and fresh.draft.id != da.id and fresh.draft.rev == 1


def test_run_handoff_savepoint_and_tx_guard(tmp_path, monkeypatch):
    cs, sa, _, fp_pub, _, _ = _setup(tmp_path)
    with cs.write() as db:
        da = _dr(db, sa, file_ids=(fp_pub,), issuer_run_label="public").draft
    with cs._db() as raw, pytest.raises(ValueError):
        _rec(raw, da.id, sa, "runA", DIG_A)

    def _boom(*_a, **_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(chat, "_append_event", _boom)
    with cs.write() as db:
        with pytest.raises(RuntimeError, match="boom"):
            _rec(db, da.id, sa, "runA", DIG_A)
        q_row = "SELECT state, returned_run_id, delivery_digest, rev FROM iq_run_drafts WHERE id=?"
        row = db.execute(q_row, (da.id,)).fetchone()
        assert tuple(row) == ("draft", None, None, 1)
        ev_n = db.execute("SELECT COUNT(*) FROM events WHERE session_id=?", (sa,)).fetchone()[0]
        assert ev_n == 0


def test_run_handoff_requires_callable_verify(tmp_path):
    cs, sa, _, fp_pub, _, _ = _setup(tmp_path)
    with cs.write() as db:
        da = _dr(db, sa, file_ids=(fp_pub,), issuer_run_label="public").draft
        req = run_handoff.DraftBindRequest(da.id, sa, "runA", DIG_A)
        with pytest.raises(TypeError):
            cast(Any, run_handoff.record_draft_result)(db, req, now=NOW)
        with pytest.raises(TypeError):
            run_handoff.record_draft_result(db, req, now=NOW, verify=cast(Any, None))

        def _reject(_d, _r, _g):
            raise ValueError("rejected")

        with pytest.raises(ValueError, match="rejected"):
            run_handoff.record_draft_result(db, req, now=NOW, verify=_reject)
        row = db.execute(
            "SELECT state, returned_run_id, delivery_digest, rev FROM iq_run_drafts WHERE id=?",
            (da.id,),
        ).fetchone()
        assert tuple(row) == ("draft", None, None, 1)
        bound = run_handoff.record_draft_result(db, req, now=NOW, verify=_accept)
        assert bound.state == "ready"
        replayed = run_handoff.record_draft_result(db, req, now=NOW, verify=_reject)
        assert replayed == bound
        with pytest.raises(TypeError):
            run_handoff.record_draft_result(db, req, now=NOW, verify=cast(Any, None))


def test_ast_hygiene_c4_and_row_7_5b():
    for fname in ("skills_catalog.py", "run_handoff.py"):
        tree = ast.parse((IQ_DIR / fname).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(BANNED_MODS.isdisjoint(a.name.split(".")) for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert BANNED_MODS.isdisjoint((node.module or "").split("."))
                assert all(BANNED_MODS.isdisjoint(a.name.split(".")) for a in node.names)
            for attr in ("id", "attr", "name", "arg"):
                val = getattr(node, attr, None)
                if isinstance(val, str):
                    assert val not in BANNED_IDS
