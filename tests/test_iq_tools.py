"""Task 29 acceptance examples: topic_inputs, my_watchlists, read_attached_file and tools."""

from __future__ import annotations

import ast
import io
import json
import os
import socket
import sqlite3
import zipfile
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import docx_text, html_text, pptx_text
from deploy_workflow.accounts import store as account_store
from deploy_workflow.accounts.watchlists import WatchlistStore
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler
from deploy_workflow.iq import chat, files, runner
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat import Cite, Label, Labelled, Pin
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.run_start import service, submissions
from proof import iq_seed
from react_frontend import iq_tools

NOW = datetime(2026, 12, 18, 10, tzinfo=UTC)
MODEL = "copilot-luna-xhigh"
W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
P_NS = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
A_NS = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
R_NS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL_NS = 'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"'
SLIDE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"


def _make_deps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> iq_tools.ToolDeps:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    root = tmp_path.resolve()
    accounts, files_dir = root / "accounts", root / "files"
    for folder in (accounts, files_dir):
        folder.mkdir(exist_ok=True)
        folder.chmod(0o700)
    return iq_tools.ToolDeps(
        layout=Layout(root / "library"),
        accounts=accounts,
        watchlists=WatchlistStore(accounts),
        inputs=iq_store.Store(accounts),
        chats=ChatStore(accounts),
        files=files_dir,
    )


def _add_account(accounts_dir: Path, name: str, email: str) -> account_store.Account:
    with closing(account_store.open_db(accounts_dir)) as db, account_store.write_transaction(db):
        key = account_store.pair_identity_key("t", email)
        cur = db.execute(
            "INSERT INTO accounts (identity_key, display_name, email, profile_type,"
            " created_at, disabled) VALUES (?, ?, ?, 'analyst', ?, 0)",
            (key, name, email, account_store.utc_text(NOW)),
        )
        assert cur.lastrowid is not None
        saved = account_store.account_by_id(db, cur.lastrowid)
        assert saved is not None
        return saved


def _tool(deps: iq_tools.ToolDeps, name: str) -> runner.Tool:
    return {tool.name: tool for tool in iq_tools.tools(deps)}[name]


def _ctx(
    account_id: int = 1,
    session_id: str = "s1",
    label: Label = "public",
    pinned: tuple[Pin, ...] = (),
) -> ToolContext:
    return ToolContext(account_id=account_id, session_id=session_id, label=label, pinned=pinned)


def _session(deps: iq_tools.ToolDeps, account_id: int, *, label: Label = "public") -> chat.Session:
    with deps.chats.write() as db:
        return chat.new_session(db, account_id, MODEL, context_bytes=0, label=label, now=NOW)


def _attach(
    deps: iq_tools.ToolDeps, session: chat.Session, name: str, data: bytes, **changes: Any
) -> files.StoredFile:
    mark = str(changes.get("mark", "public"))
    with deps.chats.read() as db:
        rev = chat.session(db, session.id).rev
    return files.attach(
        deps.chats,
        deps.files,
        session.id,
        rev=rev,
        name=name,
        data=data,
        mark=mark,
        replaces=changes.get("replaces"),
        accept_private=mark == "private",
        now=NOW,
    )


def _docx_bytes(paragraph: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "word/document.xml",
            f"<w:document {W_NS}><w:body><w:p><w:r><w:t>{paragraph}</w:t></w:r></w:p>"
            "</w:body></w:document>",
        )
    return out.getvalue()


def _pptx_bytes(line: str) -> bytes:
    out = io.BytesIO()
    slide = (
        f"<p:sld {P_NS} {A_NS} {R_NS}><p:cSld><p:spTree><p:sp>"
        '<p:nvSpPr><p:cNvPr id="1" name="s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        f"<p:txBody><a:bodyPr/><a:p><a:r><a:t>{line}</a:t></a:r></a:p></p:txBody>"
        "</p:sp></p:spTree></p:cSld></p:sld>"
    )
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(
            "ppt/presentation.xml",
            f'<p:presentation {P_NS} {R_NS}><p:sldIdLst><p:sldId id="256" r:id="rId1"/>'
            "</p:sldIdLst></p:presentation>",
        )
        archive.writestr(
            "ppt/_rels/presentation.xml.rels",
            f'<Relationships {REL_NS}><Relationship Id="rId1" Type="{SLIDE_REL}"'
            ' Target="slides/slide1.xml"/></Relationships>',
        )
        archive.writestr("ppt/slides/slide1.xml", slide)
    return out.getvalue()


def _note(
    text: str, run_id: str = "P2", label: Label = "public", author_id: int = 1
) -> iq_store.NewInput:
    fields = ("note", author_id, text, run_id, iq_seed.SEPTEMBER, "d1", label, label)
    return iq_store.NewInput(*fields)


def _walk_imports(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield node.module or ""
            for alias in node.names:
                yield f"{node.module}.{alias.name}" if node.module else alias.name


def test_the_registered_tools_are_these_seven(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    expected = [
        "find_issuer",
        "run_findings",
        "run_figures",
        "search_evidence",
        "topic_inputs",
        "my_watchlists",
        "read_attached_file",
    ]
    listed = iq_tools.tools(deps)
    assert [tool.name for tool in listed] == expected
    assert tuple(expected) == iq_tools.ALLOWED


def test_every_tool_is_declared_inbound(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    listed = iq_tools.tools(_make_deps(tmp_path, monkeypatch))
    assert len(listed) == 7
    assert all(tool.inbound is True for tool in listed)


def _assert_no_forbidden_ast() -> None:
    source = Path(__file__).resolve().parents[1] / "react_frontend" / "iq_tools.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    bad_mods = frozenset(
        {"socket", "urllib", "http", "httpx", "requests", "aiohttp"} | {"run_start", "scheduler"}
    )
    for mod in _walk_imports(tree):
        assert not any(bad in mod for bad in bad_mods), f"forbidden import: {mod}"
    bad_names = frozenset(
        {"summary", "submit", "resume", "issue_summary", "issue_resume_preview"}
        | {"resume_preview", "inspect_resume", "stage_resume_files", "_summary"}
        | {"_submit", "_resume", "_resume_preview"}
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr not in bad_names, f"forbidden attr: {node.attr}"
        elif isinstance(node, ast.Name):
            assert node.id not in bad_names, f"forbidden name: {node.id}"


def test_no_tool_reaches_summary_submit_or_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_no_forbidden_ast()

    def _forbid(*_args: object, **_kwargs: object) -> Any:
        raise AssertionError("summary/submit/resume/socket forbidden")

    monkeypatch.setattr(socket, "socket", _forbid)
    for attr in ("_summary", "_submit", "_resume", "_resume_preview"):
        monkeypatch.setattr(service.Handler, attr, _forbid)
    for attr in ("summary", "resume_preview", "inspect_resume", "stage_resume_files"):
        monkeypatch.setattr(submissions, attr, _forbid)
    for attr in ("issue_summary", "submit", "issue_resume_preview", "resume"):
        monkeypatch.setattr(Scheduler, attr, _forbid)

    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    deps.watchlists.create(
        account, {"name": "Coverage", "kind": "issuers", "items": ["Example P"]}, now=NOW
    )
    deps.inputs.add("id:xp", _note("P note", author_id=account.id), now=NOW)
    sess = _session(deps, account.id)
    stored = _attach(deps, sess, "memo.txt", b"Hello memo")
    pins = iq_tools.pins_for(deps.layout, ("id:xp",))
    assert pins is not None
    ctx = _ctx(account_id=account.id, session_id=sess.id, pinned=pins)
    args_by_name: dict[str, dict[str, Any]] = {
        "find_issuer": {},
        "run_findings": {"folder": "P2"},
        "run_figures": {"folder": "P2"},
        "search_evidence": {"folder": "P2"},
        "topic_inputs": {"key": "id:xp"},
        "my_watchlists": {},
        "read_attached_file": {"file_id": stored.id},
    }
    for tool in iq_tools.tools(deps):
        assert isinstance(tool.run(args_by_name[tool.name], ctx), Labelled)


def test_topic_inputs_are_published_and_public(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    kept, _ = deps.inputs.add("id:xp", _note("Published P note"), now=NOW)
    gone, _ = deps.inputs.add("id:xp", _note("Withdrawn P note"), now=NOW)
    deps.inputs.withdraw(gone.id, rev=gone.rev, actor_id=1, reason="stale", now=NOW)
    deps.inputs.add("id:xq", _note("Private Q note", run_id="Q1", label="private"), now=NOW)
    deps.inputs.add_run_mark(
        "Q1", 1, run_as_of=iq_seed.SEPTEMBER, run_digest="d2", run_case_kind="private", now=NOW
    )
    tool = _tool(deps, "topic_inputs")

    res = tool.run({"key": "id:xp"}, _ctx(label="public"))
    assert res.label == "public"
    body = json.loads(res.text)
    assert body["key"] == "id:xp"
    assert [row["id"] for row in body["inputs"]] == [kept.id]
    assert body["inputs"][0]["body"] == "Published P note"
    assert "Withdrawn P note" not in res.text

    res_q = tool.run({"key": "id:xq"}, _ctx(label="private"))
    assert res_q.label == "public"
    assert json.loads(res_q.text) == {"key": "id:xq", "inputs": []}
    assert "Private Q note" not in res_q.text

    res_empty = tool.run({"key": "id:xn"}, _ctx(label="public"))
    assert res_empty.label == "public"
    assert json.loads(res_empty.text) == {"key": "id:xn", "inputs": []}


def test_topic_inputs_take_no_run_marks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    seen: list[frozenset[str]] = []
    real_snapshot = iq_store.Store.snapshot

    def spy_snapshot(self: iq_store.Store, private_runs: frozenset[str]) -> iq_store.Snapshot:
        seen.append(private_runs)
        return real_snapshot(self, private_runs)

    monkeypatch.setattr(iq_store.Store, "snapshot", spy_snapshot)
    res = _tool(deps, "topic_inputs").run({"key": "id:xp"}, _ctx(label="private"))
    assert res.label == "public"
    assert seen == [frozenset()]


def test_my_watchlists_lists_owned_and_shared_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    a1 = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    a2 = _add_account(deps.accounts, "Analyst Two", "a2@example.test")
    deps.watchlists.create(
        a1, {"name": "Mine", "kind": "issuers", "items": ["Example P"], "shared": False}, now=NOW
    )
    deps.watchlists.create(
        a2,
        {"name": "Other Secret", "kind": "issuers", "items": ["Example N"], "shared": False},
        now=NOW,
    )
    deps.watchlists.create(
        a2, {"name": "Shared Desk", "kind": "issuers", "items": ["id:xp"], "shared": True}, now=NOW
    )

    res = _tool(deps, "my_watchlists").run({}, _ctx(account_id=a1.id, label="public"))
    assert res.label == "public"
    names = [wl["name"] for wl in json.loads(res.text)["watchlists"]]
    assert set(names) == {"Mine", "Shared Desk"}
    assert "Other Secret" not in res.text


def test_a_watchlist_item_matches_exactly_or_is_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    deps.watchlists.create(
        account,
        {
            "name": "Exactness",
            "kind": "issuers",
            "items": ["Example P", "id:xp", "example p holdings", "XS123"],
            "shared": False,
        },
        now=NOW,
    )
    tool = _tool(deps, "my_watchlists")
    res = tool.run({}, _ctx(account_id=account.id, label="public"))
    assert res.label == "public"
    expected_p = {"key": "id:xp", "name": "Example P", "folder": "P2", "asOf": "2025-09-30"}
    assert json.loads(res.text)["watchlists"][0]["items"] == [
        {"text": "Example P", "issuer": expected_p},
        {"text": "id:xp", "issuer": expected_p},
        {"text": "example p holdings", "issuer": None},
        {"text": "XS123", "issuer": None},
    ]

    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.execute(
            "UPDATE runs SET issuer_name='Example P', recorded_name='Example P' WHERE folder='N1'"
        )
    ambig = tool.run({}, _ctx(account_id=account.id, label="public"))
    ambig_items = json.loads(ambig.text)["watchlists"][0]["items"]
    assert ambig_items[0] == {"text": "Example P", "issuer": None}
    assert ambig_items[1] == {"text": "id:xp", "issuer": expected_p}


def test_my_watchlists_leaves_out_private_issuers_in_a_public_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    deps.watchlists.create(
        account,
        {"name": "Mixed", "kind": "issuers", "items": ["Example P", "Example Q"], "shared": False},
        now=NOW,
    )
    tool = _tool(deps, "my_watchlists")

    pub = tool.run({}, _ctx(account_id=account.id, label="public"))
    assert pub.label == "public"
    assert "Example Q" not in pub.text
    assert "id:xq" not in pub.text.casefold()
    pub_data = json.loads(pub.text)
    assert pub_data["omittedPrivate"] == 1
    assert pub_data["watchlists"][0]["omittedPrivate"] == 1
    assert [row["text"] for row in pub_data["watchlists"][0]["items"]] == ["Example P"]

    priv = tool.run({}, _ctx(account_id=account.id, label="private"))
    assert priv.label == "private"
    priv_data = json.loads(priv.text)
    assert priv_data["omittedPrivate"] == 0
    assert priv_data["watchlists"][0]["items"][1] == {
        "text": "Example Q",
        "issuer": {"key": "id:xq", "name": "Example Q", "folder": "Q1", "asOf": "2025-09-30"},
    }

    sql = "UPDATE runs SET issuer_name='Example P', recorded_name='Example P' WHERE folder='Q1'"
    with closing(library_store.open_db(deps.layout.engine / "library")) as db, db:
        db.execute(sql)
    mix = json.loads(tool.run({}, _ctx(account_id=account.id, label="public")).text)
    assert mix["omittedPrivate"] == 1
    assert mix["watchlists"][0]["items"] == [{"text": "Example Q", "issuer": None}]
    assert "Example P" not in json.dumps(mix) and "id:xq" not in json.dumps(mix)


def test_my_watchlists_accounts_ro(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    iq_seed.publish(deps.layout, "base")
    acct = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    db_path = deps.accounts / "accounts.db"
    with closing(account_store.open_db(deps.accounts, create=False)) as db:
        assert db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
    tool = _tool(deps, "my_watchlists")
    res = tool.run({}, _ctx(account_id=acct.id, label="public"))
    assert json.loads(res.text)["watchlists"] == []
    with closing(sqlite3.connect(db_path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
    if os.name != "nt":
        db_path.chmod(0o666)
        assert tool.run({}, _ctx(account_id=acct.id)).text == iq_tools._WATCHLISTS_UNAVAILABLE
        db_path.chmod(0o600)
    with closing(sqlite3.connect(db_path)) as db, db:
        db.execute("UPDATE meta SET value='99' WHERE key='schema_version'")
    assert tool.run({}, _ctx(account_id=acct.id)).text == iq_tools._WATCHLISTS_UNAVAILABLE


def test_read_attached_file_reads_its_own_sessions_attached_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    sess = _session(deps, account.id)
    stored = _attach(deps, sess, "notes.txt", b"Leverage 4.2x\n")

    res = _tool(deps, "read_attached_file").run(
        {"file_id": stored.id}, _ctx(account_id=account.id, session_id=sess.id)
    )
    assert res.text == "Leverage 4.2x\n"
    assert res.label == "public"
    assert res.cites == (Cite(source="notes.txt", run=None, as_of=None, file_id=stored.id),)


def test_a_cross_session_file_id_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    s1, s2 = _session(deps, account.id), _session(deps, account.id)
    stored = _attach(deps, s1, "secret.txt", b"Session one secret")
    tool = _tool(deps, "read_attached_file")

    cross = tool.run({"file_id": stored.id}, _ctx(account_id=account.id, session_id=s2.id))
    missing = tool.run({"file_id": 999_999}, _ctx(account_id=account.id, session_id=s2.id))
    assert cross.label == "public" and missing.label == "public"
    assert cross.cites == ()
    assert cross.text == missing.text == iq_tools.FILE_NOT_FOUND
    assert "Session one secret" not in cross.text


def test_a_replaced_file_is_not_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    sess = _session(deps, account.id)
    v1 = _attach(deps, sess, "draft.txt", b"Replaced v1 bytes")
    v2 = _attach(deps, sess, "final.txt", b"Current v2 bytes", replaces=v1.id)
    tool = _tool(deps, "read_attached_file")
    ctx = _ctx(account_id=account.id, session_id=sess.id)

    old = tool.run({"file_id": v1.id}, ctx)
    assert old.label == "public" and old.cites == () and old.text == iq_tools.FILE_NOT_FOUND
    assert "Replaced v1 bytes" not in old.text
    assert tool.run({"file_id": v2.id}, ctx).text == "Current v2 bytes"


def test_docx_pptx_and_html_go_through_the_extractors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    sess = _session(deps, account.id)
    raw_docx = _docx_bytes("Docx body line")
    raw_pptx = _pptx_bytes("Deck line")
    raw_html = b"<html><body><p>Alpha 100</p></body></html>"
    f_docx = _attach(deps, sess, "memo.docx", raw_docx)
    f_pptx = _attach(deps, sess, "deck.pptx", raw_pptx)
    f_html = _attach(deps, sess, "filing.html", raw_html)
    tool = _tool(deps, "read_attached_file")
    ctx = _ctx(account_id=account.id, session_id=sess.id)

    res_docx = tool.run({"file_id": f_docx.id}, ctx)
    res_pptx = tool.run({"file_id": f_pptx.id}, ctx)
    res_html = tool.run({"file_id": f_html.id}, ctx)
    assert res_docx.text == docx_text.docx_text(raw_docx) == "Docx body line"
    assert res_pptx.text == pptx_text.pptx_text(raw_pptx) == "Slide 1\nDeck line"
    assert res_html.text == html_text.convert_html(raw_html).text == "Alpha 100\n"
    assert res_docx.cites == (Cite(source="memo.docx", run=None, as_of=None, file_id=f_docx.id),)
    assert res_pptx.cites == (Cite(source="deck.pptx", run=None, as_of=None, file_id=f_pptx.id),)
    assert res_html.cites == (Cite(source="filing.html", run=None, as_of=None, file_id=f_html.id),)


def test_another_type_returns_one_sentence_and_no_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    sess = _session(deps, account.id)
    stored = _attach(deps, sess, "chart.png", b"\x89PNG\r\n\x1a\nPNGPAYLOAD")

    res = _tool(deps, "read_attached_file").run(
        {"file_id": stored.id}, _ctx(account_id=account.id, session_id=sess.id)
    )
    assert res.text == iq_tools.NO_TEXT
    assert res.label == "public"
    assert res.cites == ()
    assert "PNGPAYLOAD" not in res.text


def test_a_private_file_result_is_private(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deps = _make_deps(tmp_path, monkeypatch)
    account = _add_account(deps.accounts, "Analyst One", "a1@example.test")
    sess = _session(deps, account.id, label="private")
    stored = _attach(deps, sess, "memo.txt", b"Confidential memo", mark="private")
    png = _attach(deps, sess, "img.png", b"\x89PNG\r\n\x1a\nPRIVPNG", mark="private")
    tool = _tool(deps, "read_attached_file")
    ctx = _ctx(account_id=account.id, session_id=sess.id, label="private")

    res = tool.run({"file_id": stored.id}, ctx)
    assert res.label == "private"
    assert res.text == "Confidential memo"
    assert res.cites == (Cite(source="memo.txt", run=None, as_of=None, file_id=stored.id),)

    res_png = tool.run({"file_id": png.id}, ctx)
    assert res_png.label == "private"
    assert res_png.text == iq_tools.NO_TEXT
    assert res_png.cites == ()
