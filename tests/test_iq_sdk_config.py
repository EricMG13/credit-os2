"""Answer-key tests for IQ slice 1b task 1b-9a-2: SDK config and hooks."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import logging
import os
import sqlite3
import threading
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import Mock
from uuid import UUID

import copilot
import pytest
import test_iq_runner as base
from copilot._sdk_protocol_version import get_sdk_protocol_version
from iq_1b_fixtures import add_session, iq_db, sid

import proof.iq_scripted_runtime as scripted
from deploy_workflow.iq import outbound, runner, runtime, schema_1b, sdk_config
from deploy_workflow.model import adapter
from deploy_workflow.model.copilot_adapter import ToolDef

NOW = datetime(2026, 12, 20, 10, tzinfo=UTC)
LUNA = "copilot-luna-xhigh"
TOKEN = "fixture-credential"
REGISTERED = frozenset({"find_issuer", "web_search", "mcp_tools", "mcp_call"})
DENY = {"permissionDecision": "deny"}


class _WireServer:
    """In-process JSON-RPC stdio server recording exact wire payloads."""

    def __init__(self) -> None:
        c2s_r, c2s_w = os.pipe()
        s2c_r, s2c_w = os.pipe()
        self._in = os.fdopen(c2s_r, "rb", buffering=0)
        self._out = os.fdopen(s2c_w, "wb", buffering=0)
        self._lock = threading.Lock()
        self._pending: dict[int, concurrent.futures.Future[dict[str, Any]]] = {}
        self._next_id, self._closed = 1, False
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self.process = _PipeProcess(
            os.fdopen(c2s_w, "wb", buffering=0), os.fdopen(s2c_r, "rb", buffering=0), self.close
        )
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _read_frame(self) -> dict[str, Any] | None:
        headers: dict[str, str] = {}
        while (line := self._in.readline()) not in (b"", b"\r\n", b"\n"):
            key, val = line.decode("ascii").split(":", 1)
            headers[key.strip().lower()] = val.strip()
        if not headers:
            return None
        length = int(headers["content-length"])
        body = b""
        while len(body) < length and (chunk := self._in.read(length - len(body))):
            body += chunk
        return dict(json.loads(body.decode("utf-8"))) if len(body) == length else None

    def _send_frame(self, payload: dict[str, Any]) -> None:
        encoded = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        frame = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded
        with self._lock:
            if not self._closed:
                self._out.write(frame)
                self._out.flush()

    def call_client(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        fut: concurrent.futures.Future[dict[str, Any]] = concurrent.futures.Future()
        self._pending[req_id] = fut
        self._send_frame({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        return fut.result(timeout=2.0)

    def _reply_for(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        if method == "connect":
            ver = get_sdk_protocol_version()
            return {"ok": True, "protocolVersion": ver, "version": "1.0.28"}
        if method == "ping":
            return {
                "message": f"pong: {params.get('message') or ''}",
                "timestamp": NOW.isoformat(),
                "protocolVersion": get_sdk_protocol_version(),
            }
        if method in ("session.create", "session.resume"):
            return {"sessionId": params.get("sessionId", "s1")}
        if method == "session.options.update":
            return {"success": True}
        if method == "session.getMetadata":
            meta = {
                "sessionId": params["sessionId"],
                "startTime": "2026-12-20T00:00:00Z",
                "modifiedTime": "2026-12-20T00:00:00Z",
                "isRemote": False,
            }
            return {"session": meta}
        return {}

    def _serve(self) -> None:
        try:
            while (msg := self._read_frame()) is not None:
                method = msg.get("method")
                if not isinstance(method, str):
                    fut = self._pending.pop(msg.get("id", -1), None)
                    if fut is not None and not fut.done():
                        if "error" in msg:
                            fut.set_exception(RuntimeError(repr(msg["error"])))
                        else:
                            fut.set_result(msg.get("result") or {})
                    continue
                params = msg.get("params") or {}
                self.requests.append((method, params))
                if "id" in msg:
                    res = self._reply_for(method, params)
                    self._send_frame({"jsonrpc": "2.0", "id": msg["id"], "result": res})
        except OSError:
            return

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            for stream in (self._out, self._in):
                try:
                    stream.close()
                except OSError:
                    pass
        if threading.current_thread() is not self._thread:
            self._thread.join(timeout=2.0)


class _PipeProcess:
    def __init__(self, stdin: Any, stdout: Any, on_close: Any) -> None:
        self.stdin, self.stdout, self.stderr = stdin, stdout, None
        self._on_close, self._code = on_close, None

    def poll(self) -> int | None:
        return self._code

    def terminate(self) -> None:
        self._code = 0
        for stream in (self.stdin, self.stdout):
            try:
                stream.close()
            except OSError:
                pass
        self._on_close()

    kill = terminate

    def wait(self, timeout: float | None = None) -> int:
        self._code = 0
        return 0


@contextmanager
def _wire_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[runtime.IqClient, _WireServer]]:
    exe = tmp_path / "copilot-runtime"
    exe.touch()
    ruling = tmp_path / "ruling.md"
    ruling.write_text(
        f"lifts: live-provider-pause\nby: user\ndate: 2026-12-20\nconfigs: {LUNA}\nscope: iq\n",
        encoding="utf-8",
    )
    original = adapter.check_ruling

    def check_ruling(
        config: str, path: Path, *, rulings_root: Path | None, scope: str | None
    ) -> adapter.GateResult:
        assert path == runtime.IQ_RULING and rulings_root is None
        return original(config, ruling, rulings_root=tmp_path, scope=scope)

    monkeypatch.setattr(adapter, "check_ruling", check_ruling)
    server = _WireServer()

    async def start_server(self: Any) -> None:
        self._process = server.process

    monkeypatch.setattr(copilot.CopilotClient, "_start_cli_server", start_server)
    env = {"COPILOT_GITHUB_TOKEN": TOKEN, "COPILOT_CLI_PATH": str(exe)}
    client = runtime.real_client(runtime.ClientRequest(7, LUNA, tmp_path, env))
    try:
        yield client, server
    finally:
        server.close()


def _public_policy(_db: sqlite3.Connection, _session_id: str) -> outbound.Policy:
    return outbound.Policy(outbound.Guard(), None)


class _BrokenSink(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        raise OSError("disk full")


def _setup_store(tmp_path: Path) -> Path:
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db, db:
        add_session(db, sid(1), label="public")
        add_session(db, sid(2), label="private")
    if os.name == "posix":
        tmp_path.chmod(0o700)
        db_path.chmod(0o600)
    return db_path


def _outbound_rows(db_path: Path) -> list[dict[str, Any]]:
    with closing(sqlite3.connect(db_path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM outbound_log ORDER BY id")]


def _notice_rows(db_path: Path) -> list[tuple[int, str]]:
    with closing(sqlite3.connect(db_path)) as db:
        return list(db.execute("SELECT outbound_log_id, sentence FROM outbound_notice ORDER BY id"))


def _assert_restricted_wire(payload: dict[str, Any], expected_dir: Path) -> None:
    expected = {
        "configDir": str(expected_dir),
        "availableTools": ["custom:*"],
        "enableConfigDiscovery": False,
        "enableFileHooks": False,
        "enableSkills": False,
        "enableHostGitOperations": False,
        "enableSessionStore": False,
        "customAgentsLocalOnly": True,
        "excludedBuiltinAgents": ["explore", "task", "general-purpose", "rubber-duck"],
        "requestPermission": True,
    }
    for key, val in expected.items():
        assert payload[key] == val
    forbidden = (
        "mcpServers",
        "githubMcpToolConfig",
        "requestMcpApps",
        "skillDirectories",
        "agentDirectories",
        "hookDirectories",
        "pluginDirectories",
        "instructionDirectories",
        "agent",
        "customAgents",
        "defaultAgent",
    )
    assert all(key not in payload for key in forbidden)


def test_the_wire_payload_is_the_restricted_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_opts = runtime.session_options(LUNA, (), "sys", {}, lambda _e: None)
    for bad_dir in (None, Path(), Path("relative")):
        with pytest.raises(ValueError, match="config_directory_required"):
            sdk_config.apply_restrictions(base_opts, bad_dir)
    cfg = sdk_config.empty_config_dir(tmp_path)

    class _LyingMap(Mapping[str, Any]):
        def __init__(self) -> None:
            self._n = 0

        def __getitem__(self, key: str) -> Any:
            return {} if key == "mcp_servers" else base_opts[key]

        def __iter__(self) -> Iterator[str]:
            self._n += 1
            return iter(base_opts if self._n == 1 else {**base_opts, "mcp_servers": {}})

        def __len__(self) -> int:
            return len(base_opts)

    assert "mcp_servers" not in sdk_config.apply_restrictions(_LyingMap(), cfg)
    for key in sdk_config.FORBIDDEN_KEYS:
        with pytest.raises(ValueError):
            sdk_config.apply_restrictions({**base_opts, key: None}, cfg)

    async def probe() -> None:
        with _wire_client(tmp_path, monkeypatch) as (client, server):
            await client.start()
            s1 = await client.create_session(**base_opts)
            res_opts = runtime.resume_options(LUNA, (), "sys", {}, lambda _e: None)
            await client.resume_session(s1.session_id, **res_opts)
            with pytest.raises(ValueError):
                await client.create_session(**{**base_opts, "mcp_servers": {}})
            with pytest.raises(ValueError):
                await client.resume_session(s1.session_id, **{**res_opts, "skill_directories": []})
            await client.force_stop()
        wire = {method: params for method, params in server.requests}
        _assert_restricted_wire(wire["session.create"], tmp_path / "empty-config")
        _assert_restricted_wire(wire["session.resume"], tmp_path / "empty-config")

    asyncio.run(probe())


def test_the_config_folder_must_be_empty_and_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    cfg = sdk_config.empty_config_dir(home)
    assert cfg == home / "empty-config" and sdk_config.empty_config_dir(home) == cfg

    for name in ("extra.txt", ".hidden"):
        (cfg / name).write_text("x", encoding="utf-8")
        with pytest.raises(ValueError, match="config_dir_not_empty"):
            sdk_config.empty_config_dir(home)
        (cfg / name).unlink()

    if os.name == "posix":
        cfg.chmod(0o755)
        with pytest.raises(ValueError, match="config_dir_not_private"):
            sdk_config.empty_config_dir(home)
        cfg.chmod(0o700)

    monkeypatch.setattr(Path, "is_junction", lambda p: p == cfg, raising=False)
    with pytest.raises(ValueError, match="config_dir_not_private"):
        sdk_config.empty_config_dir(home)
    monkeypatch.undo()

    cfg.rmdir()
    (tmp_path / "outside").mkdir()
    cfg.symlink_to(tmp_path / "outside", target_is_directory=True)
    with pytest.raises(ValueError, match="config_dir_not_private"):
        sdk_config.empty_config_dir(home)
    cfg.unlink()

    cfg.write_text("not a dir", encoding="utf-8")
    with pytest.raises(ValueError, match="config_dir_not_private"):
        sdk_config.empty_config_dir(home)
    cfg.unlink()

    linked_home = tmp_path / "linked-home"
    linked_home.symlink_to(home, target_is_directory=True)
    with pytest.raises(ValueError, match="config_dir_not_private"):
        sdk_config.empty_config_dir(linked_home)


def test_pre_tool_denies_what_the_session_did_not_register(tmp_path: Path) -> None:
    db_path = _setup_store(tmp_path)
    deps = sdk_config.HookDeps(db_path, frozenset({"find_issuer"}), _public_policy, lambda: NOW)
    ok_call = {"toolName": "find_issuer", "toolArgs": {}}
    assert sdk_config.pre_tool_guard(deps, sid(1), 9, ok_call) is None
    for bad_mid in (None, 0, -1):
        assert sdk_config.pre_tool_guard(deps, sid(1), bad_mid, ok_call) == DENY
    for name in ("bash", "sec_fetch", "web_search", "mcp_call"):
        call = {"toolName": name, "toolArgs": {}}
        assert sdk_config.pre_tool_guard(deps, sid(1), 9, call) == DENY
    for bad in (None, [], {}, {"toolName": 123}, {"toolName": ""}):
        assert sdk_config.pre_tool_guard(deps, sid(1), 9, bad) == DENY
    assert _outbound_rows(db_path) == []


def test_a_hook_deny_means_the_handler_never_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = _setup_store(tmp_path)
    called: list[str] = []

    async def tool_handler(invocation: Any) -> str:
        called.append(str(invocation))
        return "unexpected"

    tool_def = ToolDef("web_search", "Search", tool_handler, {"type": "object"})
    deps = sdk_config.HookDeps(db_path, frozenset({"web_search"}), _public_policy, lambda: NOW)
    hooks = {"on_pre_tool_use": lambda data, _ctx: sdk_config.pre_tool_guard(deps, sid(2), 9, data)}
    opts = runtime.session_options(LUNA, (tool_def,), "sys", hooks, lambda _e: None)

    async def probe() -> None:
        with _wire_client(tmp_path, monkeypatch) as (client, server):
            await client.start()
            session = await client.create_session(**opts)
            payload = {
                "sessionId": session.session_id,
                "hookType": "preToolUse",
                "input": {
                    "toolName": "web_search",
                    "toolArgs": {"query": "Example P"},
                    "timestamp": 0,
                    "cwd": "/",
                },
            }
            reply = await asyncio.to_thread(server.call_client, "hooks.invoke", payload)
            assert reply == {"output": {"permissionDecision": "deny"}}
            await client.force_stop()

    asyncio.run(probe())
    assert called == []


def test_a_hook_only_refusal_is_logged_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = _setup_store(tmp_path)
    call = {"toolName": "web_search", "toolArgs": {"query": "Example P covenant"}}

    def policy(_db: sqlite3.Connection, _sid: str) -> outbound.Policy:
        return outbound.Policy(outbound.Guard(private_names=("SecretCo",)), None)

    deps = sdk_config.HookDeps(db_path, REGISTERED, policy, lambda: NOW)
    no_policy = sdk_config.HookDeps(
        db_path, REGISTERED, Mock(side_effect=AssertionError("called")), lambda: NOW
    )
    assert sdk_config.pre_tool_guard(no_policy, sid(1), None, call) == DENY
    assert _outbound_rows(db_path) == []

    assert sdk_config.pre_tool_guard(deps, sid(2), 9, call) == DENY
    rows = _outbound_rows(db_path)
    assert len(rows) == 1 and rows[0]["outcome"] == "private_session"
    assert len(_notice_rows(db_path)) == 1
    assert sdk_config.pre_tool_guard(deps, sid(1), 9, call) is None
    assert len(_outbound_rows(db_path)) == 1

    fixed = UUID("00000000-0000-0000-0000-0000000000aa")
    monkeypatch.setattr(sdk_config, "uuid4", lambda: fixed)
    blocked = {"toolName": "web_search", "toolArgs": {"query": "SecretCo filing"}}
    assert sdk_config.pre_tool_guard(deps, sid(1), 9, blocked) == DENY
    assert sdk_config.pre_tool_guard(deps, sid(1), 9, call) == DENY
    assert len(_outbound_rows(db_path)) == 2
    monkeypatch.undo()

    minted: list[str] = []
    real_hook = outbound.hook_decision

    def spy(db: sqlite3.Connection, turn: outbound.Turn, item: outbound.Call, **kw: Any) -> Any:
        minted.append(turn.call_key)
        return real_hook(db, turn, item, **kw)

    monkeypatch.setattr(outbound, "hook_decision", spy)
    for _ in range(2):
        assert sdk_config.pre_tool_guard(deps, sid(1), 9, call) is None
    assert len(minted) == 2 and minted[0] != minted[1]
    assert all(k.startswith("hook-") for k in minted)


def test_pre_tool_hook_denies_on_any_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db_path = _setup_store(tmp_path)
    data = {"toolName": "web_search", "toolArgs": {"query": "Example P"}}
    deny = {"permissionDecision": "deny"}

    no_policy = sdk_config.HookDeps(db_path, REGISTERED, None, lambda: NOW)
    with caplog.at_level(logging.ERROR):
        assert sdk_config.pre_tool_guard(no_policy, sid(1), 9, data) == deny
    assert any(r.levelno == logging.ERROR for r in caplog.records)

    secret = "SECRET-POLICY-MESSAGE"
    caplog.clear()
    bad_policy = sdk_config.HookDeps(
        db_path, REGISTERED, Mock(side_effect=RuntimeError(secret)), lambda: NOW
    )
    with caplog.at_level(logging.ERROR):
        assert sdk_config.pre_tool_guard(bad_policy, sid(1), 9, data) == deny
    assert secret not in caplog.text and any(r.levelno == logging.ERROR for r in caplog.records)

    caplog.clear()
    missing = sdk_config.HookDeps(tmp_path / "missing.db", REGISTERED, _public_policy, lambda: NOW)
    with caplog.at_level(logging.ERROR):
        assert sdk_config.pre_tool_guard(missing, sid(1), 9, data) == deny
    assert any(r.levelno == logging.ERROR for r in caplog.records)

    logger = logging.getLogger(sdk_config.__name__)
    monkeypatch.setattr(logger, "handlers", [_BrokenSink()])
    monkeypatch.setattr(logger, "propagate", False)
    assert sdk_config.pre_tool_guard(bad_policy, sid(1), 9, data) == deny


def test_the_pre_mcp_hook_ends_the_message(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = "SECRET-MCP-PAYLOAD"
    steps = (
        scripted.TurnStart("t1"),
        scripted.Barrier("b"),
        scripted.Delta("should not land"),
        scripted.Idle(),
    )
    r = base.Rig(tmp_path, {"Example question": base.script(*steps)})
    with r.store.write() as db:
        for sql in schema_1b.DDL:
            db.execute(sql)
    r.runner = runner.Runner(
        r.store,
        r.host,
        r.spend,
        r.waiters,
        system=base.SYSTEM,
        clock=lambda: NOW,
        hook_policy_for=_public_policy,
    )
    try:
        answer = r.go()
        r.until(lambda: "b" in r.clients[0]._barriers)
        session = r.clients[0].sessions[0]
        hook = session.options["hooks"]["on_pre_mcp_tool_call"]
        mcp_input = {
            "sessionId": session.session_id,
            "timestamp": NOW,
            "workingDirectory": "/scripted",
            "serverName": "mcp",
            "toolName": "evil",
            "arguments": {"secret": secret},
        }
        out: list[Any] = []
        with caplog.at_level(logging.ERROR):
            t = threading.Thread(
                target=lambda: out.append(hook(mcp_input, {"session_id": session.session_id}))
            )
            t.start()
            t.join(timeout=2.0)
        assert out == [None]
        assert "IQ pre-MCP hook breach detected" in caplog.text and secret not in caplog.text
        assert all(rec.args == () for rec in caplog.records if "pre-MCP" in rec.getMessage())
        r.clients[0].release("b")
        done = r.wait(answer)
        assert done.state == "stopped" and done.cause is None
        assert "should not land" not in done.body
    finally:
        r.host.close()

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert hook(mcp_input, {"session_id": session.session_id}) is None
    assert any(rec.levelno == logging.WARNING for rec in caplog.records)

    breached: list[str] = []
    logger = logging.getLogger(sdk_config.__name__)
    monkeypatch.setattr(logger, "handlers", [_BrokenSink()])
    monkeypatch.setattr(logger, "propagate", False)
    assert sdk_config.pre_mcp_breach(lambda: breached.append("yes"))(mcp_input, {}) is None
    assert breached == ["yes"]
