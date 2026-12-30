"""Tests for IQ Slice 2 tools allowlist, AST bans, and handlers (Row 7-5b)."""

from __future__ import annotations

import ast
import json
import socket
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.inbox import scheduler
from deploy_workflow.iq import install, thesis, workflows_schema
from deploy_workflow.run_start import service, submissions
from proof import iq_seed
from react_frontend import iq_tools, iq_tools_s2
from tests import test_iq_tools as tt

ROOT = Path(__file__).resolve().parents[1]
BANNED_MODS = frozenset(
    {"run_start", "scheduler", "socket", "urllib", "http", "httpx", "requests", "aiohttp"}
)
_B1 = ("summary", "submit", "resume", "issue_summary", "issue_resume_preview", "resume_preview")
_B2 = ("inspect_resume", "stage_resume_files", "_summary", "_submit", "_resume", "_resume_preview")
BANNED_IDS = frozenset((*_B1, *_B2))


def _imports(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            raw = [a.name for a in n.names] + ([n.module or ""] if hasattr(n, "module") else [])
            mods.update(p for s in raw for p in s.split("."))
    return mods


def _deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, Any]:
    s1 = tt._make_deps(tmp_path, monkeypatch)
    for fam in (thesis.FAMILY, workflows_schema.FAMILY):
        install.ensure(s1.accounts, fam)
    return s1, iq_tools_s2.Slice2ToolDeps(s1.layout, s1.chats, lambda: tt.NOW)


def _ban_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid(*_a: object, **_kw: object) -> Any:
        raise AssertionError("forbidden runtime/socket call")

    monkeypatch.setattr(socket, "socket", _forbid)
    for cls, attrs in (
        (service.Handler, "_summary _submit _resume _resume_preview"),
        (submissions, "summary resume_preview inspect_resume stage_resume_files"),
        (scheduler.Scheduler, "issue_summary submit issue_resume_preview resume"),
    ):
        for attr in attrs.split():
            monkeypatch.setattr(cls, attr, _forbid)


def test_allowlist_and_ast_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s1, s2 = _deps(tmp_path, monkeypatch)
    assert len(iq_tools.ALLOWED) == 7
    assert iq_tools_s2.SLICE2_ALLOWED == ("check_evidence", "propose_run_draft")
    combined = (*iq_tools.tools(s1), *iq_tools_s2.tools(s2))
    assert len(combined) == 9 and all(t.inbound is True for t in combined)
    assert [t.name for t in combined] == [*iq_tools.ALLOWED, *iq_tools_s2.SLICE2_ALLOWED]
    iq_dir = ROOT / "src" / "deploy_workflow" / "iq"
    iq_m = ("private_warning", "run_handoff", "chains", "skills_catalog", "evidence", "view_first")
    s2_path = ROOT / "react_frontend" / "iq_tools_s2.py"
    for path in (s2_path, *(iq_dir / f"{m}.py" for m in iq_m)):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.Assert) for n in ast.walk(tree)), path.name
        assert not (_imports(tree) & BANNED_MODS), path.name
        if path == s2_path:
            assert not any(
                getattr(n, a, None) in BANNED_IDS
                for n in ast.walk(tree)
                for a in ("id", "attr", "name", "arg")
            )


def test_s2_tools_and_edge_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ban_runtime(monkeypatch)
    s1, s2 = _deps(tmp_path, monkeypatch)
    tools = {t.name: t for t in iq_tools_s2.tools(s2)}
    ce, pr = tools["check_evidence"].run, tools["propose_run_draft"].run
    sa, sb = tt._session(s1, 1), tt._session(s1, 1)
    ca, cb = tt._ctx(session_id=sa.id), tt._ctx(session_id=sb.id)
    base_dr = {"issuer_key": "id:xp", "issuer_name": "Example P", "purpose": "credit_snapshot"}
    unavail = ce({"issuer_key": "id:xp"}, ca)
    assert unavail.label == "public" and unavail.text == iq_tools._LIBRARY_UNAVAILABLE
    assert str(tmp_path) not in unavail.text and pr(base_dr, ca) == unavail
    iq_seed.publish(s1.layout, "base")
    f_pub = tt._attach(s1, sa, "pub.txt", b"Memo", mark="public")
    ev_ok = ce({"issuer_key": "id:xp", "event": "Q3", "event_date": "2025-09-01"}, ca)
    assert ev_ok.label == "public" and json.loads(ev_ok.text)["outcome"] == "use_run"
    gq = {"issuer_key": "id:xp", "instrument": "TLB", "event_date": "2025-12-01"}
    gap = json.loads(ce(gq, ca).text)
    gm = {g["field"]: g["reason"] for g in gap["gaps"]}
    assert gap["outcome"] == "use_run_with_gap"
    assert gm == {"event": "event_after_run", "instrument": "not_recorded_in_run"}
    empty = json.loads(ce({"issuer_key": "id:none"}, cb).text)
    assert (empty["outcome"], empty["offers"]) == ("draft_run", ["use_files", "draft_run"])
    b_pub = json.loads(pr(base_dr | {"file_ids": [f_pub.id]}, ca).text)
    assert (b_pub["created"], b_pub["state"], b_pub["label"]) == (True, "draft", "public")
    assert b_pub["fileIds"] == [f_pub.id]
    f_priv = tt._attach(s1, sa, "priv.txt", b"Memo", mark="private")
    uf = ce({"issuer_key": "id:none"}, tt._ctx(session_id=sa.id, label="private"))
    assert uf.label == "private" and json.loads(uf.text)["outcome"] == "use_files"
    pq = ce({"issuer_key": "id:xq"}, ca)
    assert pq.label == "private" and json.loads(pq.text)["privateInput"] is True
    d1_b = json.loads((d1 := pr(base_dr | {"file_ids": [f_priv.id]}, ca)).text)
    assert d1.label == "private" and (d1_b["created"], d1_b["rev"]) == (False, 2)
    assert pr(base_dr | {"issuer_key": "id:xq"}, cb).label == "private"
    with s1.chats.read() as db:
        assert not db.execute("SELECT 1 FROM iq_run_drafts WHERE session_id=?", (sb.id,)).fetchone()
    for ov in ({"purpose": "custom"}, {"file_ids": [f_priv.id]}, {"file_ids": [2**63]}):
        err = pr(base_dr | ov, cb)
        assert err.label == "public" and "created" not in err.text
