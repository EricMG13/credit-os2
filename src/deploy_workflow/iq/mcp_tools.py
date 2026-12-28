"""The model tools mcp_tools and mcp_call: authorise and record, then one client request."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from deploy_workflow.iq import gates, mcp_client, mcp_servers, outbound
from deploy_workflow.iq.mcp_servers import Server
from deploy_workflow.iq.outbound import Policy, Query, Turn
from deploy_workflow.iq.signal_carry import ToolResult


@dataclass(frozen=True)
class Mcp:
    wire: mcp_client.Wire
    policy: Policy


def _query(tool_name: str, arguments: object) -> Query:
    gates.require("outside_mcp")
    query = outbound.query_of(tool_name, arguments)
    if query is None:
        raise outbound.OutboundRefused("bad_ask")
    return query


def _server(mcp: Mcp, db: sqlite3.Connection, turn: Turn, query: Query, now: datetime) -> Server:
    outbound.authorise(db, turn, query, now=now, policy=mcp.policy)
    if type(query.server_id) is not int:
        raise outbound.OutboundRefused("bad_ask")
    try:
        server = mcp_servers.get(db, query.server_id)
    except mcp_servers.Missing:
        pass
    else:
        return server
    raise outbound.OutboundRefused("bad_ask")


def handle_list(
    mcp: Mcp, db: sqlite3.Connection, turn: Turn, arguments: object, *, now: datetime
) -> ToolResult:
    server = _server(mcp, db, turn, _query("mcp_tools", arguments), now)
    return ToolResult(server.label, mcp_client.list_tools(server, mcp.wire), (), "host")


def handle_call(
    mcp: Mcp, db: sqlite3.Connection, turn: Turn, arguments: object, *, now: datetime
) -> ToolResult:
    query = _query("mcp_call", arguments)
    server = _server(mcp, db, turn, query, now)
    if query.text is None:
        raise outbound.OutboundRefused("bad_ask")
    committed = json.loads(query.text)
    text = mcp_client.call_tool(server, mcp.wire, committed["tool"], committed["arguments"])
    return ToolResult(server.label, text, (), "host")
