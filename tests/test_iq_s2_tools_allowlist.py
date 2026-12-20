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
BANNED_IDS = frozenset(
    {
        "summary", "submit", "resume", "issue_summary", "issue_resume_preview", "resume_preview",
        "inspect_resume", "stage_resume_files", "_summary", "_submit", "_resume", "_resume_preview",
    }
)


def _imports(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(p for a in node.names for p in a.name.split("."))
        elif isinstance(node, ast.ImportFrom):
            mods.update((node.module or "").split("."))
            mods.update(p for a in node.names for p in a.name.split("."))
    return mods


def _deps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[iq_tools.ToolDeps, iq_tools_s2.Slice2ToolDeps]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts, files_dir = root / "accounts", root / "files"
    for d in (accounts, files_dir):
        d.mkdir(exist_ok=True)
        d.chmod(0o700)
    layout, chats = Layout(root / "library"), ChatStore(accounts)
    install.ensure(accounts, thesis.FAMILY)
    install.ensure(accounts, FAMILY)
    s1 = iq_tools.ToolDeps(
        layout=layout, accounts=accounts, watchlists=WatchlistStore(accounts),
        inputs=iq_store.Store(accounts), chats=chats, files=files_dir,
    )
    return s1, iq_tools_s2.Slice2ToolDeps(layout=layout, chats=chats, clock=lambda: NOW)


def _ctx(sid: str, label: Label = "public") -> runner.ToolContext:
    return runner.ToolContext(account_id=1, session_id=sid, label=label, pinned=())


def test_allowlist_and_combined_nine_inbound_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1, s2 = _deps(tmp_path, monkeypatch)
    assert len(iq_tools.ALLOWED) == 7
    assert iq_tools_s2.SLICE2_ALLOWED == ("check_evidence", "propose_run_draft")
    combined = (*iq_tools.tools(s1), *iq_tools_s2.tools(s2))
    assert len(combined) == 9 and all(t.inbound is True for t in combined)
    assert [t.name for t in combined] == [*iq_tools.ALLOWED, *iq_tools_s2.SLICE2_ALLOWED]


def test_ast_isolation_and_no_provider_or_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    iq_dir = ROOT / "src" / "deploy_workflow" / "iq"
    iq_m = ("private_warning", "run_handoff", "chains", "skills_catalog", "evidence", "view_first")
    paths = (ROOT / "react_frontend" / "iq_tools_s2.py", *(iq_dir / f"{m}.py" for m in iq_m))
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.Assert) for n in ast.walk(tree)), path.name
        assert not (_imports(tree) & BANNED_MODS), path.name
        if path.name == "iq_tools_s2.py":
            for n in ast.walk(tree):
                for a in ("id", "attr", "name", "arg"):
                    assert getattr(n, a, None) not in BANNED_IDS

    def _forbid(*_a: object, **_kw: object) -> Any:
        raise AssertionError("forbidden runtime/socket call")

    monkeypatch.setattr(socket, "socket", _forbid)
    for cls, attrs in (
        (service.Handler, ("_summary", "_submit", "_resume", "_resume_preview")),
        (submissions, ("summary", "resume_preview", "inspect_resume", "stage_resume_files")),
        (Scheduler, ("issue_summary", "submit", "issue_resume_preview", "resume")),
    ):
        for attr in attrs:
            monkeypatch.setattr(cls, attr, _forbid)

    s1, s2 = _deps(tmp_path, monkeypatch)
    iq_seed.publish(s1.layout, "base")
    with s1.chats.write() as db:
        sess = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    f_pub = files.attach(
        s1.chats, s1.files, sess.id, rev=sess.rev, name="pub.txt", data=b"Public note",
        mark="public", replaces=None, accept_private=False, now=NOW,
    )
    tools = {t.name: t for t in iq_tools_s2.tools(s2)}
    ev_res = tools["check_evidence"].run(
        {"issuer_key": "id:xp", "event": "Q3", "event_date": "2025-09-01"}, _ctx(sess.id)
    )
    dr_res = tools["propose_run_draft"].run(
        {
            "issuer_key": "id:xp", "issuer_name": "Example P",
            "purpose": "credit_snapshot", "file_ids": [f_pub.id],
        },
        _ctx(sess.id),
    )
    assert isinstance(ev_res, Labelled) and isinstance(dr_res, Labelled)
    assert json.loads(ev_res.text)["outcome"] == "use_run"
    dr_body = json.loads(dr_res.text)
    assert (dr_body["created"], dr_body["state"], dr_body["label"]) == (True, "draft", "public")
    assert dr_body["fileIds"] == [f_pub.id]


def test_check_evidence_and_propose_run_draft_edge_cases(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1, s2 = _deps(tmp_path, monkeypatch)
    tools = {t.name: t for t in iq_tools_s2.tools(s2)}
    with s1.chats.write() as db:
        sa = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
        sb = chat.new_session(db, 1, MODEL, context_bytes=0, label="public", now=NOW)
    unavail = tools["check_evidence"].run({"issuer_key": "id:xp"}, _ctx(sa.id))
    assert unavail.label == "public" and str(tmp_path) not in unavail.text
    assert unavail.text == iq_tools._LIBRARY_UNAVAILABLE

    iq_seed.publish(s1.layout, "base")
    gap = json.loads(
        tools["check_evidence"].run(
            {"issuer_key": "id:xp", "instrument": "TLB", "event_date": "2025-12-01"}, _ctx(sa.id)
        ).text
    )
    assert gap["outcome"] == "use_run_with_gap"
    assert {g["field"]: g["reason"] for g in gap["gaps"]} == {
        "event": "event_after_run", "instrument": "not_recorded_in_run",
    }
    empty = json.loads(tools["check_evidence"].run({"issuer_key": "id:none"}, _ctx(sa.id)).text)
    assert (empty["outcome"], empty["offers"]) == ("draft_run", ["use_files", "draft_run"])
    f_priv = files.attach(
        s1.chats, s1.files, sa.id, rev=sa.rev, name="priv.txt", data=b"Secret",
        mark="private", replaces=None, accept_private=True, now=NOW,
    )
    uf = tools["check_evidence"].run({"issuer_key": "id:none"}, _ctx(sa.id, label="private"))
    assert uf.label == "private" and json.loads(uf.text)["outcome"] == "use_files"
    pq = tools["check_evidence"].run({"issuer_key": "id:xq"}, _ctx(sa.id))
    assert pq.label == "private" and json.loads(pq.text)["privateInput"] is True

    base_dr = {"issuer_key": "id:xp", "issuer_name": "Example P", "purpose": "credit_snapshot"}
    d1 = tools["propose_run_draft"].run(base_dr, _ctx(sa.id))
    assert d1.label == "private" and json.loads(d1.text)["label"] == "private"
    d2 = json.loads(
        tools["propose_run_draft"].run({**base_dr, "file_ids": [f_priv.id]}, _ctx(sa.id)).text
    )
    assert (d2["created"], d2["rev"]) == (False, 2)
    for bad in ({**base_dr, "purpose": "custom"}, {**base_dr, "file_ids": [f_priv.id]}):
        err = tools["propose_run_draft"].run(bad, _ctx(sb.id))
        assert err.label == "public" and "created" not in err.text
