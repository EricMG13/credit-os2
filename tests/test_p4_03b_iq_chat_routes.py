"""IQ Research Note session metadata, attachment shortcuts, and tool admission."""

from __future__ import annotations

import json
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from deploy_workflow import http_base
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, gates, install, notes, runner, thesis
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.storage_core.host_private import open_host_private
from react_frontend import admission, iq_chat, iq_chat_v2
from tests import test_iq_chat_http_files as http_files
from tests.test_iq_chat_http_wiring import Case

files_service = http_files.files_service
_SET_TOOL = "UPDATE adm_settings SET value_json = ? WHERE key = ?"


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        ({}, (True, False)),
        ({"cosEnabled": True, "webEnabled": True}, (True, True)),
        ({"cosEnabled": False, "webEnabled": True}, (False, True)),
        ({"cosEnabled": False, "webEnabled": False}, (False, False)),
    ],
)
def test_message_toggle_defaults_and_values(
    options: dict[str, bool], expected: tuple[bool, bool]
) -> None:
    raw = json.dumps({"text": "Explain the covenant", "rev": 1} | options).encode()
    body = iq_chat._parse_message_body(raw)
    assert (body.cos_enabled, body.web_enabled) == expected


@pytest.mark.parametrize("key", ["cosEnabled", "webEnabled"])
@pytest.mark.parametrize("value", [0, "false", None, []])
def test_message_toggles_require_booleans(key: str, value: object) -> None:
    raw = json.dumps({"text": "Explain the covenant", "rev": 1, key: value}).encode()
    with pytest.raises(http_base.Reply) as raised:
        iq_chat._parse_message_body(raw)
    assert raised.value.status == 400 and raised.value.body["error"] == "invalid_request"


def _new_note(case: Case) -> int:
    owner = case.sessions["admin"][0].id
    now = datetime.now(UTC)
    with ChatStore(case.folder).write() as db:
        idea = thesis.create_idea(db, owner_id=owner, title="Note", topic_ids=(1,), now=now)
    with install.connect(case.iq_path) as db, db:
        note = notes.create(db, idea.id, actor_id=owner, now=now)
        db.execute("UPDATE research_notes SET cos_default = 0 WHERE idea_id = ?", (idea.id,))
    return note.idea_id


def _linked_session(case: Case, key: str, idea_id: int) -> str:
    status, reply, raw = case.call("POST", "/sessions", {key: idea_id}, who="admin")
    assert status == 201, raw
    assert reply["ideaId"] == idea_id and reply["cosDefault"] is False
    return str(reply["id"])


def test_upload_scan_consent_locks_all_note_sessions(files_service: Callable[..., Case]) -> None:
    case = files_service()
    idea_id = _new_note(case)
    sid = _linked_session(case, "noteId", idea_id)
    sibling = _linked_session(case, "ideaId", idea_id)
    unrelated = _linked_session(case, "ideaId", _new_note(case))
    assert case.call("POST", "/sessions", {"ideaId": idea_id}, who="admin2")[0] == 404
    _, initial, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert (initial["ideaId"], initial["cosDefault"]) == (idea_id, False)
    assert (initial["webLocked"], initial["webLockReason"]) == (False, None)

    client = case.clients["admin"]
    data = b"CONFIDENTIAL MNPI - draft financing"
    status, denied, _ = http_files._upload(client, sid, data)
    assert status == 409 and denied is not None and denied["error"] == "label_would_rise"
    assert http_files._file_rows(case, sid) == ()
    headers = http_files._std_headers({"X-IQ-Accept-Private": "true"})
    status, uploaded, raw = http_files._upload(client, sid, data, headers)
    assert status == 201 and uploaded is not None, raw
    assert (uploaded["scanStatus"], uploaded["mark"]) == ("marker_hit", "private")
    assert (uploaded["webLocked"], uploaded["webLockReason"]) == (True, "mnpi_marker_hit")

    for session_id in (sid, sibling):
        status, reply, _ = case.call("GET", f"/sessions/{session_id}", who="admin")
        assert status == 200 and reply["label"] == "private"
        assert (reply["webLocked"], reply["webLockReason"]) == (True, "mnpi_marker_hit")
    _, still_public, _ = case.call("GET", f"/sessions/{unrelated}", who="admin")
    assert (still_public["webLocked"], still_public["webLockReason"]) == (False, None)


def test_unreadable_scan_locks_a_public_note_until_clean_replacement(
    files_service: Callable[..., Case],
) -> None:
    case = files_service()
    sid = _linked_session(case, "ideaId", _new_note(case))
    client = case.clients["admin"]
    status, uploaded, raw = http_files._upload(client, sid, b"\xff")
    assert status == 201 and uploaded is not None, raw
    assert (uploaded["scanStatus"], uploaded["webLocked"]) == ("unreadable", True)
    _, loaded, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert loaded["label"] == "public" and loaded["webLockReason"] == "file_scan_unreadable"
    headers = http_files._std_headers({"X-IQ-Rev": "2", "X-IQ-Replaces": str(uploaded["id"])})
    status, replacement, raw = http_files._upload(client, sid, b"clean memo", headers)
    assert status == 201 and replacement is not None, raw
    assert (replacement["scanStatus"], replacement["webLocked"]) == ("clean", False)
    assert replacement["webLockReason"] is None


def test_private_label_locks_web_after_clean_upload(files_service: Callable[..., Case]) -> None:
    case, sid = http_files._boot(files_service)
    headers = http_files._std_headers({"X-IQ-File-Mark": "private", "X-IQ-Accept-Private": "true"})
    status, uploaded, raw = http_files._upload(case.clients["admin"], sid, b"memo", headers)
    assert status == 201 and uploaded is not None, raw
    assert uploaded["scanStatus"] == "clean"
    assert (uploaded["webLocked"], uploaded["webLockReason"]) == (True, "private_session")
    _, loaded, _ = case.call("GET", f"/sessions/{sid}", who="admin")
    assert (loaded["webLocked"], loaded["webLockReason"]) == (True, "private_session")


@pytest.mark.parametrize(
    ("linked_to_note", "lock_reason"),
    [(False, "attachment_scan_not_recorded"), (True, None)],
    ids=["legacy-locked", "note-unlocked"],
)
def test_attach_shortcut_binds_active_session_file_in_turn(
    files_service: Callable[..., Case],
    linked_to_note: bool,
    lock_reason: str | None,
) -> None:
    case, sid = http_files._boot(files_service)
    if linked_to_note:
        sid = _linked_session(case, "ideaId", _new_note(case))
    headers = http_files._std_headers({"X-IQ-File-Name": "deal%20terms.txt"})
    status, uploaded, raw = http_files._upload(case.clients["admin"], sid, b"terms", headers)
    assert status == 201 and uploaded is not None, raw
    assert uploaded["webLocked"] is (lock_reason is not None)
    assert uploaded["webLockReason"] == lock_reason
    endpoint = f"/sessions/{sid}/messages"
    status, error, _ = case.call(
        "POST", endpoint, {"text": "/attach other.txt", "rev": 2}, who="admin"
    )
    assert status == 400 and error["error"] == "attachment_not_found"
    text = '/attach "deal terms.txt"\nSummarize pricing.'
    body = {"text": text, "rev": 2, "cosEnabled": False, "webEnabled": True}
    status, sent, raw = case.call("POST", endpoint, body, who="admin")
    assert status == 202, raw
    with ChatStore(case.folder).read() as db:
        row = db.execute(
            "SELECT model_prompt FROM turn_inputs WHERE message_id = ?", (sent["messageId"],)
        ).fetchone()
        expected = f"Use read_attached_file with these selected file IDs: {uploaded['id']}."
        assert row is not None and row[0] == f"{expected}\n\nSummarize pricing."
        assert chat.transcript(db, sid)[0].body == text
        tool_settings = db.execute(
            "SELECT value FROM meta WHERE key = ?", (f"chat_turn_tools:{sent['messageId']}",)
        ).fetchone()
        assert tool_settings is not None
        cos_enabled, web_enabled = json.loads(tool_settings[0])
        assert cos_enabled is False
        assert web_enabled is (lock_reason is None)


def test_extra_tools_require_witness_and_admin_toggle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = Layout(tmp_path / "shared")
    settings = tmp_path / "host"
    iq_db_path = tmp_path / "accounts" / "iq.db"

    def build() -> dict[str, runner.Tool]:
        return {
            tool.name: tool
            for tool in iq_chat_v2.build_p4_extra_tools(
                layout=layout,
                open_library_ro=admission.open_library_ro,
                admitted_filter=admission.admitted_filter,
                shared_catalog_dir=None,
                host_private_dir=settings,
                iq_db_path=iq_db_path,
            )
        }

    evidence = {"compare_figures", "get_facts", "list_runs", "search_passages"}
    assert set(build()) == evidence
    with closing(open_host_private(settings, shared_root=layout.root)) as db, db:
        db.executemany(
            "INSERT INTO adm_settings (key, value_json, updated_by, updated_at) "
            "VALUES (?, ?, 1, '2026-12-23T00:00:00Z')",
            [("iq.capability.sandbox", "true"), ("iq.capability.web_search", '"true"')],
        )
    assert set(build()) == evidence
    monkeypatch.setattr(gates, "ON", frozenset({"sandbox", "web_search"}))
    tools = build()
    assert set(tools) == evidence | {"calculate_table"}
    assert all(tool.inbound and tool.parameters["type"] == "object" for tool in tools.values())
    assert all(getattr(tools[name], "requires_cos", False) is True for name in evidence)

    calc = tools["calculate_table"]
    ctx = runner.ToolContext(1, "a" * 32, "public", ())
    assert calc.parameters["required"] == ["operation", "rows"]
    args = {"operation": "sum", "rows": [["0.1", "0.2"]]}
    assert json.loads(calc.run(args, ctx).text) == {"value": "0.3"}

    with closing(open_host_private(settings, shared_root=layout.root)) as db, db:
        db.execute(_SET_TOOL, ("false", "iq.capability.sandbox"))
        db.execute(_SET_TOOL, ("true", "iq.capability.web_search"))
    assert calc.run(args, ctx).text == "This tool is unavailable for this turn."
    tools = build()
    assert set(tools) == evidence | {"web_search", "sec_fetch"}
    assert tools["web_search"].parameters["required"] == ["query"]
    assert set(tools["sec_fetch"].parameters["required"]) == {"cik", "accession", "document"}
    assert all(not tools[name].inbound for name in ("web_search", "sec_fetch"))
