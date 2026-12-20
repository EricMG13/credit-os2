"""Tests for IQ Slice 2 skills catalog, A5 run hand-off, and AST hygiene (Task 2-7b)."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path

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
    return run_handoff.create_or_reopen_draft(db, session_id=sid, now=NOW, **(d | kw))


def _rec(db, d, s, r, g):
    fn = run_handoff.record_draft_result
    return fn(db, draft_id=d, expected_session_id=s, run_id=r, delivery_digest=g, now=NOW)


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
    assert any(s.id == "tear-sheet" for s in skills_catalog.filter_skills(5, "tear"))
    for bad in (-1, 7, True):
        with pytest.raises(ValueError):
            skills_catalog.filter_skills(bad, "")


def test_run_handoff_validation_and_privacy(tmp_path):
    want = (frozenset(PATHWAY_MODULES) - DEACTIVATED_PATHWAYS) - {"custom"}
    assert run_handoff.ACTIVE_PURPOSES == want
    cs, sa, sb, fp_pub, fp_priv, f_rep = _setup(tmp_path)
    with cs.write() as db:
        for bad_p in ("short_snapshot", "custom", "unknown"):
            with pytest.raises(ValueError):
                _dr(db, sa, purpose=bad_p)
        for kw in ({"owner_id": True}, {"file_ids": (True,)}):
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
        priv_run = _dr(db, sa, purpose="relative_value", issuer_run_label="private").draft
        assert priv_run.label == "private"


def test_run_handoff_reverse_order_binding(tmp_path):
    cs, sa, sb, fp_pub, _, _ = _setup(tmp_path)
    with cs.write() as db:
        da = _dr(db, sa, file_ids=(fp_pub,), issuer_run_label="public").draft
        db_b = _dr(db, sb, issuer_key="id:xq", issuer_name="Example Q", purpose="earnings_update")
        with pytest.raises(LookupError):
            _rec(db, da.id, sb, "rA", DIG_A)
        for bad_d in ("abc", DIG_A.upper(), "z" * 64):
            with pytest.raises(ValueError):
                _rec(db, da.id, sa, "rA", bad_d)
        rb = _rec(db, db_b.draft.id, sb, "runB", DIG_B)
        ra = _rec(db, da.id, sa, "runA", DIG_A)
        assert (rb.state, ra.state) == ("ready", "ready")
        assert _rec(db, da.id, sa, "runA", DIG_A).returned_run_id == "runA"
        with pytest.raises(ValueError):
            _rec(db, da.id, sa, "runX", DIG_A)
        ev = db.execute("SELECT kind, body FROM events WHERE session_id=? ORDER BY seq", (sa,))
        rows = [(r[0], r[1]) for r in ev.fetchall()]
        assert rows[-1] == ("notice", "run ready")


def test_ast_hygiene_c4_and_row_7_5b():
    for fname in ("skills_catalog.py", "chains.py", "run_handoff.py"):
        tree = ast.parse((IQ_DIR / fname).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                assert all(BANNED_MODS.isdisjoint(a.name.split(".")) for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert BANNED_MODS.isdisjoint((node.module or "").split("."))
                assert all(BANNED_MODS.isdisjoint(a.name.split(".")) for a in node.names)
            elif fname in ("skills_catalog.py", "run_handoff.py"):
                for attr in ("id", "attr", "name", "arg"):
                    val = getattr(node, attr, None)
                    if isinstance(val, str):
                        assert val not in BANNED_IDS
