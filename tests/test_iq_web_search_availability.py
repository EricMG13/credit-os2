"""Owner session replies follow the running search tool and its live guard."""

import json
import os
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from test_coverage_idor_http_answer_key import _Client, _mint_accounts
from test_iq_chat_http_wiring import _serve
from test_iq_chat_serve import _make_web

from deploy_workflow.iq import chat, gates, holds
from deploy_workflow.iq import store as iq_store
from deploy_workflow.iq.chat_store import ChatStore
from deploy_workflow.iq.runner import ToolContext
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from proof import iq_scripted_runtime as scripted
from react_frontend import iq_chat

_KEY = "iq.capability.web_search"
_MISSING = object()


def _set(root: Path, folder: Path, value: object) -> None:
    with closing(open_host_private(folder, shared_root=root)) as db, db:
        if value is _MISSING:
            db.execute("DELETE FROM adm_settings WHERE key = ?", (_KEY,))
        else:
            db.execute(
                "INSERT OR REPLACE INTO adm_settings (key, value_json, updated_at) "
                "VALUES (?, ?, ?)",
                (_KEY, json.dumps(value), datetime.now(UTC).isoformat()),
            )


def _seed_chats(accounts: Path) -> tuple[int, str, str, str]:
    account, token = _mint_accounts(accounts)["admin"]
    iq_store.Store(accounts)
    with ChatStore(accounts).write() as db:
        now = datetime.now(UTC)
        sid = chat.new_session(db, account.id, holds.DEFAULT_MODEL, context_bytes=0, now=now).id
        private = chat.new_session(
            db, account.id, holds.DEFAULT_MODEL, context_bytes=0, label="private", now=now
        ).id
    return account.id, token, sid, private


@pytest.mark.parametrize("start", ["shipped", "enabled", "disabled", "no-settings"])
def test_running_tool_and_live_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, start: str
) -> None:
    root, accounts, host = (tmp_path / name for name in ("shared", "accounts", "host"))
    for folder in (root, accounts, host):
        folder.mkdir(mode=0o700)
    web = _make_web(tmp_path)
    account_id, token, sid, private = _seed_chats(accounts)
    if start != "shipped":
        monkeypatch.setattr(gates, "ON", frozenset({"web_search"}))
    settings = host if start != "no-settings" else None
    if settings is not None:
        _set(root, settings, start != "disabled")
    with _serve(
        root,
        web,
        environ={},
        sign_in=True,
        accounts_dir=accounts,
        host_private_dir=settings,
        iq_client_factory=scripted.factory(lambda _text: scripted.Script([])),
    ) as server:
        deps = server.RequestHandlerClass._routes.iq_chat
        assert isinstance(deps, iq_chat.Deps)
        client = _Client(server, token)

        def check(expected: bool, chat_id: str = sid) -> dict[str, Any]:
            tool = next((item for item in deps.runner.tools if item.name == "web_search"), None)
            assert (tool is not None) is (start == "enabled")
            if tool is not None:
                caplog.clear()
                tool.run({"query": "Public guidance"}, ToolContext(account_id, sid, "public", ()))
                code = "web_disabled" if expected else "capability_disabled"
                assert f"IQ outbound tool refused ({code})." in caplog.messages
            status, body, _ = client.send("GET", f"/connected/iq/sessions/{chat_id}")
            assert status == 200
            assert body["capabilities"] == {
                "fork": False,
                "memory": True,
                "queue": True,
                "webSearch": expected,
            }
            assert body["capabilities"]["webSearch"] is expected
            assert body["webLocked"] is (chat_id == private)
            assert body["webLockReason"] == ("private_session" if chat_id == private else None)
            return body

        detail = check(start == "enabled")
        if start == "disabled":
            _set(root, host, True)
            check(False)
        if start == "enabled":
            check(True, private)
            status, conflict, _ = client.send(
                "POST", f"/connected/iq/sessions/{sid}/messages", {"rev": 0, "text": "Question"}
            )
            assert (status, conflict["error"], conflict["current"]) == (
                409,
                "revision_conflict",
                detail,
            )
            assert conflict["current"]["capabilities"]["webSearch"] is True
            for value in (False, None, 1, "true", _MISSING):
                _set(root, host, value)
                check(False)
                _set(root, host, True)
                check(True)
            path = host / HOST_PRIVATE_FILE
            if os.name == "posix":
                path.chmod(0o644)
                check(False)
                path.chmod(0o600)
            path.rename(tmp_path / HOST_PRIVATE_FILE)
            check(False)
