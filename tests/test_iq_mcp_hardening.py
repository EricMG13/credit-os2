"""Hardening regression tests for IQ MCP client, tools, and outbound authorisation."""

import asyncio
import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from types import MappingProxyType, SimpleNamespace
from typing import Any

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_mcp import ARGUMENTS, RESPONSE_R, SERVER, Net, Reply

from deploy_workflow.iq import gates, mcp_client, mcp_servers, mcp_tools, outbound

NOW = datetime(2026, 12, 19, 9, tzinfo=UTC)
SEARCH_QUERY = outbound.query_of("web_search", {"query": "Example P covenant"})


def _single_id(calls: list[int]):
    def new_id() -> str:
        calls.append(1)
        return "req-1"

    return new_id


def test_canonical_reply_size_is_capped_after_float_expansion():
    expanded = ",".join(["1e15"] * 25_000)

    call_body = (
        '{"jsonrpc":"2.0","id":"req-1","result":{"resultType":"complete",'
        f'"content":[{expanded}]}}}}'
    ).encode("utf-8")
    assert len(call_body) < mcp_client.MAX_REPLY
    net_call = Net([Reply(200, "application/json", call_body)])
    with pytest.raises(mcp_client.McpRefused, match="^bad_reply$") as refused:
        mcp_client.call_tool(SERVER, net_call.wire(["req-1"]), "get_weather", ARGUMENTS)
    assert refused.value.__cause__ is None
    assert refused.value.__context__ is None

    list_body = (
        '{"jsonrpc":"2.0","id":"req-1","result":{"tools":['
        f'{{"name":"t","inputSchema":{{"v":[{expanded}]}}}}]}}}}'
    ).encode("utf-8")
    assert len(list_body) < mcp_client.MAX_REPLY
    net_list = Net([Reply(200, "application/json", list_body)])
    with pytest.raises(mcp_client.McpRefused, match="^bad_reply$") as refused_list:
        mcp_client.list_tools(SERVER, net_list.wire(["req-1"]))
    assert refused_list.value.__cause__ is None
    assert refused_list.value.__context__ is None

    # Exact MAX_REPLY canonical length passes; one byte over is refused.
    prefix = '{"jsonrpc":"2.0","id":"req-1","result":{"content":[1e15,1e15,1e15,1e15,"'
    suffix = '"]}}'
    canonical_overhead = len(
        json.dumps({"content": [1e15, 1e15, 1e15, 1e15, ""]}, separators=(",", ":"))
    )
    exact_text = "a" * (mcp_client.MAX_REPLY - canonical_overhead)
    exact_body = (prefix + exact_text + suffix).encode("utf-8")
    assert len(exact_body) <= mcp_client.MAX_REPLY
    net_exact = Net([Reply(200, "application/json", exact_body)])
    got = mcp_client.call_tool(SERVER, net_exact.wire(["req-1"]), "get_weather", ARGUMENTS)
    assert len(got) == mcp_client.MAX_REPLY

    over_body = (prefix + exact_text + "a" + suffix).encode("utf-8")
    assert len(over_body) <= mcp_client.MAX_REPLY
    net_over = Net([Reply(200, "application/json", over_body)])
    with pytest.raises(mcp_client.McpRefused, match="^bad_reply$"):
        mcp_client.call_tool(SERVER, net_over.wire(["req-1"]), "get_weather", ARGUMENTS)


def test_duplicate_json_keys_in_reply_are_refused():
    assert outbound.unique_json_object is outbound._unique_object

    dup_id = (
        b'{"jsonrpc":"2.0","id":"wrong","id":"req-1",'
        b'"result":{"content":[{"type":"text","text":"ok"}]}}'
    )
    dup_result = (
        b'{"jsonrpc":"2.0","id":"req-1","result":{"content":[]},'
        b'"result":{"content":[{"type":"text","text":"ok"}]}}'
    )
    dup_schema = (
        b'{"jsonrpc":"2.0","id":"req-1","result":{"tools":[{"name":"t",'
        b'"inputSchema":{"x-mcp-header":"H"},"inputSchema":{}}]}}'
    )
    sse_dup = b"data: " + dup_id + b"\n\n"

    cases = (
        ("tools/call", "application/json", dup_id),
        ("tools/call", "application/json", dup_result),
        ("tools/list", "application/json", dup_schema),
        ("tools/call", "text/event-stream", sse_dup),
    )
    for method, content_type, body in cases:
        net = Net([Reply(200, content_type, body)])
        wire = net.wire(["req-1"])
        with pytest.raises(mcp_client.McpRefused, match="^bad_reply$") as refused:
            if method == "tools/list":
                mcp_client.list_tools(SERVER, wire)
            else:
                mcp_client.call_tool(SERVER, wire, "get_weather", ARGUMENTS)
        assert refused.value.__cause__ is None
        assert refused.value.__context__ is None


def test_removed_or_non_server_is_refused_before_request():
    removed = replace(SERVER, state="removed")
    duck = SimpleNamespace(
        id=1,
        name="Example server",
        url=SERVER.url,
        host=SERVER.host,
        label="public",
        state="approved",
        rev=1,
    )
    bad_servers: tuple[Any, ...] = (removed, duck)
    for bad_server in bad_servers:
        net = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8"))])
        id_calls: list[int] = []
        wire = mcp_client.Wire(net.resolver, net.connect, lambda: net.now, _single_id(id_calls))
        for fn in (
            lambda s=bad_server, w=wire: mcp_client.list_tools(s, w),
            lambda s=bad_server, w=wire: mcp_client.call_tool(s, w, "get_weather", ARGUMENTS),
        ):
            with pytest.raises(mcp_client.McpRefused, match="^fetch_refused$") as refused:
                fn()
            assert refused.value.__cause__ is None
            assert refused.value.__context__ is None
        assert (net.resolved, net.targets, net.sent, id_calls) == ([], [], [], [])


@pytest.mark.parametrize("exc_type", [KeyboardInterrupt, SystemExit, asyncio.CancelledError])
def test_notify_propagates_base_exception_and_rolls_back(tmp_path, exc_type):
    assert SEARCH_QUERY is not None
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        with db:
            add_session(db, sid(1), label="public")

        def notify(conn, turn, sentence):
            conn.execute(
                "INSERT INTO outbound_notice (outbound_log_id, session_id, sentence, at) "
                "SELECT id, session_id, ?, at FROM outbound_log WHERE call_key = ?",
                (sentence, turn.call_key),
            )
            raise exc_type("interrupted")

        policy = outbound.Policy(outbound.Guard(), notify)
        turn = outbound.Turn(sid(1), 9, "k1")
        with pytest.raises(exc_type):
            outbound.authorise(db, turn, SEARCH_QUERY, now=NOW, policy=policy)
        assert not db.in_transaction
        with closing(sqlite3.connect(db_path)) as reader:
            assert reader.execute("SELECT * FROM outbound_log").fetchall() == []
            assert reader.execute("SELECT * FROM outbound_notice").fetchall() == []


def test_mcp_tools_rejects_non_int_server_id_without_cast(tmp_path, monkeypatch):
    monkeypatch.setattr(gates, "ON", frozenset({"outside_mcp"}))
    monkeypatch.setattr(outbound, "authorise", lambda *args, **kwargs: 1)

    called_get: list[int] = []
    monkeypatch.setattr(mcp_servers, "get", lambda *args: called_get.append(1))

    net = Net()
    wire = net.wire(["req-1"])
    mcp = mcp_tools.Mcp(wire, outbound.Policy(outbound.Guard(), None))

    bad_ids: tuple[Any, ...] = (None, True, "1")
    with iq_db(tmp_path / "iq.db") as db:
        for bad_id in bad_ids:
            query = outbound.Query("mcp", "mcp_tools", "tools/list", None, bad_id)
            with pytest.raises(outbound.OutboundRefused, match="^bad_ask$"):
                mcp_tools._server(mcp, db, outbound.Turn(sid(1), 9, "k"), query, NOW)
    assert called_get == []


def test_call_tool_rejects_non_dict_mapping_and_exposes_socket_timeout():
    assert mcp_client.SOCKET_TIMEOUT_S == 10.0
    assert mcp_client.READ_TIMEOUT_S == mcp_client.SOCKET_TIMEOUT_S

    net = Net()
    bad_args: Any = MappingProxyType({"location": "New York"})
    with pytest.raises(ValueError, match="^bad_request$") as bad:
        mcp_client.call_tool(SERVER, net.wire(["req-1"]), "get_weather", bad_args)
    assert bad.value.__cause__ is None
    assert bad.value.__context__ is None
    assert (net.resolved, net.targets, net.sent) == ([], [], [])


def test_mcp_name_header_length_is_bounded():
    limit = mcp_client.MAX_MCP_NAME_BYTES
    max_plain = "a" * limit
    assert mcp_client.mcp_name(max_plain) == max_plain

    net_ok = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8"))])
    mcp_client.call_tool(SERVER, net_ok.wire(["req-1"]), max_plain, ARGUMENTS)
    assert net_ok.sent[0].headers["Mcp-Name"] == max_plain

    # Plain tool name over MAX_MCP_NAME_BYTES and non-ASCII tool expanding past it via base64.
    too_long_plain = "a" * (limit + 1)
    too_long_utf8 = "é" * 1600
    assert len(too_long_utf8) < limit

    for bad_tool in (too_long_plain, too_long_utf8):
        with pytest.raises(ValueError, match="^bad_request$") as direct:
            mcp_client.mcp_name(bad_tool)
        assert direct.value.__cause__ is None
        assert direct.value.__context__ is None

        net = Net()
        id_calls: list[int] = []
        wire = mcp_client.Wire(net.resolver, net.connect, lambda: net.now, _single_id(id_calls))
        with pytest.raises(ValueError, match="^bad_request$") as bad:
            mcp_client.call_tool(SERVER, wire, bad_tool, ARGUMENTS)
        assert bad.value.__cause__ is None
        assert bad.value.__context__ is None
        assert (net.resolved, net.targets, net.sent, id_calls) == ([], [], [], [])
