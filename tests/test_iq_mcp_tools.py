"""The outside MCP tool handlers (plan block 1b-4b-2), over the real store and client."""

import ast
import json
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_mcp import Net, Reply

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import gates, mcp_client, mcp_servers, mcp_tools, outbound
from deploy_workflow.iq.outbound import Guard, OutboundRefused, Policy, Turn
from deploy_workflow.iq.signal_carry import ToolResult

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "iq_mcp_exchange.json").read_text(encoding="utf-8")
)
LISTED, CALLED = FIXTURE["exchanges"]["tools_list"], FIXTURE["exchanges"]["tools_call"]
NOW = datetime(2026, 12, 19, 9, tzinfo=UTC)
ADMIN = Account(7, "example-admin", "Example P", "p@example.test", None, None, "admin", NOW, False)
POLICY = Policy(Guard(private_names=("Example Q",)), None)
URL = FIXTURE["server"]["url"]
ARGUMENTS = {"location": "New York"}
TOOLS_FILE = Path(mcp_tools.__file__)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "iq.db"


@pytest.fixture
def db(db_path):
    with iq_db(db_path) as conn:
        with conn:
            add_session(conn, sid(1), label="public")
            add_session(conn, sid(2), label="private")
        yield conn


@pytest.fixture
def test_enabled(monkeypatch):
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))


class Ids:
    """new_id that records its calls and gives req-1, req-2 and so on."""

    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        return f"req-{self.calls}"


def _mcp(net, ids, connect=None):
    wire = mcp_client.Wire(net.resolver, connect or net.connect, lambda: net.now, ids)
    return mcp_tools.Mcp(wire, POLICY)


def _approve(db, label="public", name="Example server"):
    new = mcp_servers.NewServer(name, URL, label)
    return mcp_servers.approve(db, ADMIN, new, now=NOW)


def _remove(db, server):
    change = mcp_servers.Removal(server.rev, "Example reason")
    return mcp_servers.remove(db, server.id, ADMIN, change, now=NOW)


def _list(mcp, db, server_id, key, session=1):
    arguments = {"server_id": server_id}
    return mcp_tools.handle_list(mcp, db, Turn(sid(session), 9, key), arguments, now=NOW)


def _call(mcp, db, server_id, key, session=1):
    asked = {"server_id": server_id, "tool": "get_weather", "arguments": ARGUMENTS}
    return mcp_tools.handle_call(mcp, db, Turn(sid(session), 9, key), asked, now=NOW)


def _rows(db_path):
    with closing(sqlite3.connect(db_path)) as reader:
        return list(reader.execute("SELECT call_key, label, outcome FROM outbound_log ORDER BY id"))


def _ok_reply(exchange):
    reply = exchange["reply"]
    return Reply(reply["status"], reply["content_type"], reply["body"].encode("utf-8"))


def _spy_get(monkeypatch):
    reads = []
    real = mcp_servers.get

    def get(*args, **kwargs):
        reads.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(mcp_servers, "get", get)
    return reads


def test_handlers_are_off_by_default(db, db_path, monkeypatch):
    reads = _spy_get(monkeypatch)
    net, ids = Net(), Ids()
    mcp = _mcp(net, ids)
    for handler in (lambda: _list(mcp, db, 1, "a"), lambda: _call(mcp, db, 1, "b")):
        with pytest.raises(gates.Off) as refused:
            handler()
        assert refused.value.part == "outside_mcp"
    with closing(sqlite3.connect(db_path)) as reader:
        assert list(reader.execute("SELECT * FROM outbound_log")) == []
        assert list(reader.execute("SELECT * FROM outbound_notice")) == []
    assert (net.resolved, net.targets, ids.calls) == ([], [], 0)
    assert reads == []


@pytest.mark.usefixtures("test_enabled")
def test_1b_1_private_session_is_refused_before_the_server_is_read(db, db_path, monkeypatch):
    reads = _spy_get(monkeypatch)
    removed = _remove(db, _approve(db, name="Example removed"))
    approved = _approve(db)
    net, ids = Net(), Ids()
    mcp = _mcp(net, ids)
    keys = []
    for server_id in (approved.id, removed.id, 999):
        for name, handler in (("list", _list), ("call", _call)):
            key = f"{name}-{server_id}"
            keys.append(key)
            with pytest.raises(OutboundRefused, match="^private_session$"):
                handler(mcp, db, server_id, key, session=2)
    assert _rows(db_path) == [(key, "private", "private_session") for key in keys]
    assert (net.resolved, net.targets, ids.calls) == ([], [], 0)
    assert reads == []


@pytest.mark.usefixtures("test_enabled")
@pytest.mark.parametrize(("session", "code"), [(1, "bad_ask"), (2, "private_session")])
def test_a_malformed_ask_is_logged_with_its_code(db, db_path, session, code):
    server = _approve(db)
    net, ids = Net(), Ids()
    mcp = _mcp(net, ids)
    label = "public" if session == 1 else "private"
    asks = (
        (mcp_tools.handle_list, "list", {"server_id": str(server.id)}),
        (mcp_tools.handle_call, "call", {"server_id": server.id, "tool": "t", "arguments": "x"}),
    )
    for handler, key, asked in asks:
        with pytest.raises(OutboundRefused) as refused:
            handler(mcp, db, Turn(sid(session), 9, key), asked, now=NOW)
        assert refused.value.code == code
    assert _rows(db_path) == [("list", label, code), ("call", label, code)]
    assert (net.resolved, net.sent, ids.calls) == ([], [], 0)


@pytest.mark.usefixtures("test_enabled")
def test_1b_3_the_row_is_committed_before_the_first_request(db, db_path):
    server = _approve(db)
    seen = []

    def read_before_send(target):
        with closing(sqlite3.connect(db_path)) as reader:
            log = list(
                reader.execute(
                    "SELECT server_id, label, tool, tool_name, outcome, notice_kind, query, shown "
                    "FROM outbound_log WHERE call_key = ?",
                    (key[0],),
                )
            )
            notices = list(
                reader.execute("SELECT outbound_log_id, session_id FROM outbound_notice")
            )
        seen.append((log, notices))
        return net.connect(target)

    net = Net([_ok_reply(LISTED), _ok_reply(CALLED)])
    mcp = _mcp(net, Ids(), read_before_send)

    key = ["list"]
    assert _list(mcp, db, server.id, key[0]).text == LISTED["text"]
    row = (server.id, "public", "mcp", "mcp_tools", "allowed", "mcp_list", "tools/list")
    assert seen[0] == (
        [(*row, f"Outside tool list, server {server.id}")],
        [(1, sid(1))],
    )

    key[0] = "call"
    assert _call(mcp, db, server.id, key[0]).text == CALLED["text"]
    query = '{"arguments":{"location":"New York"},"tool":"get_weather"}'
    (log,), notices = seen[1]
    assert log[:7] == (server.id, "public", "mcp", "mcp_call", "allowed", "mcp_call", query)
    assert notices == [(1, sid(1)), (2, sid(1))]
    body = json.loads(net.sent[1].body)["params"]
    assert (body["name"], body["arguments"]) == ("get_weather", ARGUMENTS)

    sent = len(net.sent)
    with pytest.raises(OutboundRefused) as leak:
        asked = {"server_id": server.id, "tool": "get_weather", "arguments": {"q": "Example Q"}}
        mcp_tools.handle_call(mcp, db, Turn(sid(1), 9, "leak"), asked, now=NOW)
    assert leak.value.code.startswith("leak:")
    assert _rows(db_path)[-1] == ("leak", "public", leak.value.code)
    assert len(net.sent) == sent


@pytest.mark.usefixtures("test_enabled")
def test_a_removed_server_is_a_logged_bad_ask(db, db_path, monkeypatch):
    removed = _remove(db, _approve(db, name="Example removed"))
    net, ids = Net(), Ids()
    mcp = _mcp(net, ids)
    for server_id in (removed.id, 999):
        for name, handler in (("list", _list), ("call", _call)):
            with pytest.raises(OutboundRefused, match="^bad_ask$"):
                handler(mcp, db, server_id, f"{name}-{server_id}")
    assert [row[2] for row in _rows(db_path)] == ["bad_ask"] * 4
    assert (net.resolved, net.targets, ids.calls) == ([], [], 0)

    live = _approve(db)
    real = outbound.authorise

    def authorise_then_remove(*args, **kwargs):
        row_id = real(*args, **kwargs)
        _remove(db, live)
        return row_id

    monkeypatch.setattr(outbound, "authorise", authorise_then_remove)
    for name, handler in (("list", _list), ("call", _call)):
        with pytest.raises(OutboundRefused, match="^bad_ask$") as late:
            handler(mcp, db, live.id, f"late-{name}")
        assert late.value.__cause__ is None
        assert late.value.__context__ is None
        live = _approve(db, name=f"Example again {name}")
    assert [row[2] for row in _rows(db_path)][-2:] == ["allowed", "allowed"]
    assert net.sent == []


@pytest.mark.usefixtures("test_enabled")
def test_the_result_carries_the_servers_label(db):
    for label in ("private", "public"):
        server = _approve(db, label, name=f"Example {label}")
        net = Net([_ok_reply(LISTED), _ok_reply(CALLED)])
        mcp = _mcp(net, Ids())
        listed = _list(mcp, db, server.id, f"list-{label}")
        called = _call(mcp, db, server.id, f"call-{label}")
        assert listed == ToolResult(label, LISTED["text"], (), "host")
        assert called == ToolResult(label, CALLED["text"], (), "host")


def test_no_dependency_was_added():
    tree = ast.parse(TOOLS_FILE.read_text(encoding="utf-8"))
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                modules.add("deploy_workflow")
            elif node.module:
                modules.add(node.module.split(".")[0])
    assert modules
    assert modules <= set(sys.stdlib_module_names) | {"deploy_workflow"}


@pytest.mark.usefixtures("test_enabled")
def test_what_leaves_is_what_the_row_holds(db, db_path, monkeypatch):
    server = _approve(db)
    net = Net([_ok_reply(CALLED)])
    mcp = _mcp(net, lambda: "req-2")
    asked = {"server_id": server.id, "tool": "get_weather", "arguments": dict(ARGUMENTS)}
    real = outbound.authorise

    def authorise_then_change(*args, **kwargs):
        row_id = real(*args, **kwargs)
        asked["tool"] = "other_tool"
        asked["arguments"] = {"location": "Changed"}
        return row_id

    monkeypatch.setattr(outbound, "authorise", authorise_then_change)
    mcp_tools.handle_call(mcp, db, Turn(sid(1), 9, "held"), asked, now=NOW)
    with closing(sqlite3.connect(db_path)) as reader:
        (query,) = reader.execute("SELECT query FROM outbound_log").fetchone()
    held = json.loads(query)
    sent = json.loads(net.sent[0].body)["params"]
    assert (sent["name"], sent["arguments"]) == ("get_weather", ARGUMENTS)
    assert (sent["name"], sent["arguments"]) == (held["tool"], held["arguments"])


@pytest.mark.usefixtures("test_enabled")
def test_a_refused_request_leaves_the_handlers_unchanged(db):
    server = _approve(db)
    for name, handler in (("list", _list), ("call", _call)):
        net = Net([Reply(400, "application/json", b"{}")])
        with pytest.raises(mcp_client.McpRefused, match="^fetch_refused$"):
            handler(_mcp(net, Ids()), db, server.id, name)
        assert len(net.sent) == 1
