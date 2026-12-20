"""Tests for IQ Slice 2 tools allowlist, AST bans, and handlers (Row 7-5b)."""

from __future__ import annotations

import ast
import json
import os
import socket
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.iq import chat, files, install, runner, thesis
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Label, Labelled
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.workflows_schema import FAMILY
from deploy_workflow.run_start import service, submissions
from proof import iq_seed
from react_frontend import iq_tools, iq_tools_s2

NOW, MODEL = datetime(2026, 12, 20, 12, tzinfo=UTC), "copilot-luna-xhigh"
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


def _deps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[iq_tools.ToolDeps, iq_tools_s2.Slice2ToolDeps]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts, files_dir = root / "accounts", root / "files"
    for d in (accounts, files_dir):
        d.mkdir(mode=0o700, exist_ok=True)
        d.chmod(0o700)
    ins_st = iq_store.Store(accounts)
    layout, chats = Layout(root / "library"), ChatStore(accounts)
    for fam in (thesis.FAMILY, FAMILY):
        install.ensure(accounts, fam)
    s1 = iq_tools.ToolDeps(layout, accounts, WatchlistStore(accounts), ins_st, chats, files_dir)
    return s1, iq_tools_s2.Slice2ToolDeps(layout, chats, lambda: NOW)


def _ctx(sid: str, label: Label = "public") -> runner.ToolContext:
    return runner.ToolContext(1, sid, label, ())


def _put(s1: iq_tools.ToolDeps, sess: chat.Session, name: str, mark: str) -> files.StoredFile:
    with s1.chats.read() as db:
        rev = chat.session(db, sess.id).rev
    kw: dict[str, Any] = {"name": name, "data": b"Memo", "mark": mark, "replaces": None, "now": NOW}
    return files.attach(s1.chats, s1.files, sess.id, rev=rev, accept_private=True, **kw)


def _ban_runtime(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbid(*_a: object, **_kw: object) -> Any:
        raise AssertionError("forbidden runtime/socket call")

    monkeypatch.setattr(socket, "socket", _forbid)
    for cls, attrs in (
        (service.Handler, "_summary _submit _resume _resume_preview"),
        (submissions, "summary resume_preview inspect_resume stage_resume_files"),
        (Scheduler, "issue_summary submit issue_resume_preview resume"),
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


def test_s2_tools_no_provider_or_socket_and_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ban_runtime(monkeypatch)
    s1, s2 = _deps(tmp_path, monkeypatch)
    tools = {t.name: t for t in iq_tools_s2.tools(s2)}
    ce, pr = tools["check_evidence"].run, tools["propose_run_draft"].run
    with s1.chats.write() as db:
        sa = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
        sb = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    unavail = ce({"issuer_key": "id:xp"}, _ctx(sa.id))
    assert unavail.label == "public" and unavail.text == iq_tools._LIBRARY_UNAVAILABLE
    assert str(tmp_path) not in unavail.text
    iq_seed.publish(s1.layout, "base")
    f_pub = _put(s1, sa, "pub.txt", "public")
    ev_ok = ce({"issuer_key": "id:xp", "event": "Q3", "event_date": "2025-09-01"}, _ctx(sa.id))
    assert isinstance(ev_ok, Labelled) and json.loads(ev_ok.text)["outcome"] == "use_run"
    gq = {"issuer_key": "id:xp", "instrument": "TLB", "event_date": "2025-12-01"}
    gap = json.loads(ce(gq, _ctx(sa.id)).text)
    gm = {g["field"]: g["reason"] for g in gap["gaps"]}
    assert gap["outcome"] == "use_run_with_gap"
    assert gm == {"event": "event_after_run", "instrument": "not_recorded_in_run"}
    empty = json.loads(ce({"issuer_key": "id:none"}, _ctx(sb.id)).text)
    assert (empty["outcome"], empty["offers"]) == ("draft_run", ["use_files", "draft_run"])
    base_dr = {"issuer_key": "id:xp", "issuer_name": "Example P", "purpose": "credit_snapshot"}
    b_pub = json.loads(pr(base_dr | {"file_ids": [f_pub.id]}, _ctx(sa.id)).text)
    assert (b_pub["created"], b_pub["state"], b_pub["label"]) == (True, "draft", "public")
    assert b_pub["fileIds"] == [f_pub.id]
    f_priv = _put(s1, sa, "priv.txt", "private")
    uf = ce({"issuer_key": "id:none"}, _ctx(sa.id, label="private"))
    assert uf.label == "private" and json.loads(uf.text)["outcome"] == "use_files"
    pq = ce({"issuer_key": "id:xq"}, _ctx(sa.id))
    assert pq.label == "private" and json.loads(pq.text)["privateInput"] is True
    d1_b = json.loads((d1 := pr(base_dr | {"file_ids": [f_priv.id]}, _ctx(sa.id))).text)
    assert d1.label == "private" and (d1_b["created"], d1_b["rev"]) == (False, 2)
    for bad in (base_dr | {"purpose": "custom"}, base_dr | {"file_ids": [f_priv.id]}):
        err = pr(bad, _ctx(sb.id))
        assert err.label == "public" and "created" not in err.text
