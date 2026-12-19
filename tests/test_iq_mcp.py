"""The outside MCP client (plan block 1b-4b-1), against the pinned recorded exchange."""

import ast
import hashlib
import itertools
import json
import logging
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.iq import mcp_client, mcp_servers
from deploy_workflow.research import webfetch

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "iq_mcp_exchange.json"
FIXTURE = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
DIGEST = "a3df09e0c2652bc94d6e2b17942069a434859dd69cfb4db8309fa0e01b693211"
SERVER = mcp_servers.Server(
    1, "Example server", "https://mcp.example.test/mcp", "mcp.example.test", "public", "approved", 1
)
ARGUMENTS = {"location": "New York"}
CODES = {"fetch_refused", "unsupported_reply", "rpc_error", "bad_reply"}
CLIENT_FILE = Path(mcp_client.__file__)
REPLIES = FIXTURE["replies"]
RESPONSE_R = next(row["body"] for row in REPLIES if row["name"] == "json")


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@dataclass
class Reply:
    status: int = 200
    content_type: str | None = None
    body: bytes = b""
    headers: dict[str, str] = field(default_factory=dict)
    read_error: BaseException | None = None
    clock_after_read: float | None = None


@dataclass
class Sent:
    method: str
    path: str
    body: bytes
    headers: dict[str, str]


class Response:
    def __init__(self, reply: Reply, net: "Net") -> None:
        self.status = reply.status
        self._reply = reply
        self._net = net
        self._pos = 0

    def getheader(self, name: str, /) -> str | None:
        if name.lower() == "content-type":
            return self._reply.content_type
        return self._reply.headers.get(name)

    def read(self, amt: int) -> bytes:
        self._net.reads += 1
        if self._reply.read_error is not None:
            raise self._reply.read_error
        chunk = self._reply.body[self._pos : self._pos + amt]
        self._pos += len(chunk)
        if not chunk and self._reply.clock_after_read is not None:
            self._net.now = self._reply.clock_after_read
        return chunk


class Connection:
    def __init__(self, net: "Net") -> None:
        self.net = net

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.net.sent.append(Sent(method, url, body or b"", dict(headers or {})))

    def getresponse(self) -> Response:
        return Response(self.net.replies[len(self.net.sent) - 1], self.net)

    def close(self) -> None:
        self.net.closed += 1


@dataclass
class Net:
    """The network only: a resolver and a connector. Everything above them is real."""

    replies: list[Reply] = field(default_factory=list)
    answers: list[str] = field(default_factory=lambda: ["93.184.216.34"])
    now: float = 100.0
    targets: list[webfetch.ConnectionTarget] = field(default_factory=list)
    sent: list[Sent] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)
    closed: int = 0
    reads: int = 0
    connect_error: BaseException | None = None

    def resolver(self, host: str) -> list[str]:
        self.resolved.append(host)
        return list(self.answers)

    def connect(self, target: webfetch.ConnectionTarget) -> Connection:
        self.targets.append(target)
        if self.connect_error is not None:
            raise self.connect_error
        return Connection(self)

    def wire(self, ids: Iterable[str]) -> mcp_client.Wire:
        minted = iter(ids)
        return mcp_client.Wire(self.resolver, self.connect, lambda: self.now, lambda: next(minted))


def reply_of(row: dict) -> Reply:
    return Reply(row["status"], row["content_type"], row["body"].encode("utf-8"))


def send(net: Net, method: str, ids: Iterable[str] = ("req-1",)) -> str:
    wire = net.wire(ids)
    if method == "tools/list":
        return mcp_client.list_tools(SERVER, wire)
    return mcp_client.call_tool(SERVER, wire, "get_weather", ARGUMENTS)


def test_the_recorded_exchange_is_replayed():
    assert hashlib.sha256(canonical(FIXTURE).encode("utf-8")).hexdigest() == DIGEST
    listed, called = FIXTURE["exchanges"]["tools_list"], FIXTURE["exchanges"]["tools_call"]
    net = Net([reply_of(listed["reply"]), reply_of(called["reply"])])
    wire = net.wire(["req-1", "req-2"])

    assert mcp_client.list_tools(SERVER, wire) == listed["text"]
    assert mcp_client.call_tool(SERVER, wire, "get_weather", ARGUMENTS) == called["text"]

    assert len(net.targets) == 2
    assert net.closed == 2
    assert len(net.sent) == 2
    for sent, exchange in zip(net.sent, (listed, called), strict=True):
        assert (sent.method, sent.path) == ("POST", "/mcp")
        assert {target.host for target in net.targets} == {"mcp.example.test"}
        body = canonical(exchange["body"]).encode("utf-8")
        assert sent.headers == {
            **exchange["headers"],
            "Host": "mcp.example.test",
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        }
        assert sent.body == body
        meta = json.loads(sent.body)["params"]["_meta"]
        assert set(meta) == {
            "io.modelcontextprotocol/protocolVersion",
            "io.modelcontextprotocol/clientCapabilities",
        }
    assert "Mcp-Name" not in net.sent[0].headers

    for row in FIXTURE["names"]:
        assert mcp_client.mcp_name(row["tool"]) == row["mcp_name"]
        each = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8"))])
        each_wire = each.wire(itertools.repeat("req-1"))
        mcp_client.call_tool(SERVER, each_wire, row["tool"], ARGUMENTS)
        assert each.sent[0].headers["Mcp-Name"] == row["mcp_name"]
        assert json.loads(each.sent[0].body)["params"]["name"] == row["tool"]


def test_a_json_reply_and_an_event_stream_reply_are_both_read():
    read = [row for row in REPLIES if "text" in row]
    assert len(read) == 11
    for row in read:
        net = Net([reply_of(row)])
        assert send(net, row["method"]) == row["text"], row["name"]
        assert len(net.sent) == 1


def test_requests_go_to_the_approved_host_only():
    net = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8"))])
    send(net, "tools/call")
    assert [(t.host, t.timeout, t.deadline) for t in net.targets] == [
        ("mcp.example.test", 10.0, 130.0)
    ]

    other = Net()
    elsewhere = mcp_servers.Server(
        1,
        "Example server",
        "https://other.example.test/mcp",
        "mcp.example.test",
        "public",
        "approved",
        1,
    )
    with pytest.raises(mcp_client.McpRefused) as refused:
        mcp_client.list_tools(elsewhere, other.wire(["req-1"]))
    assert refused.value.code == "fetch_refused"
    assert (other.resolved, other.targets) == ([], [])

    private = Net(answers=["10.0.0.5"])
    with pytest.raises(mcp_client.McpRefused) as refused:
        send(private, "tools/call")
    assert refused.value.code == "fetch_refused"
    assert private.targets == []

    redirect = Net([Reply(307, None, b"", {"Location": "https://mcp.example.test/other"})])
    with pytest.raises(mcp_client.McpRefused) as refused:
        send(redirect, "tools/list")
    assert refused.value.code == "fetch_refused"
    assert len(redirect.sent) == 1

    timed_out = Net([Reply(200, "application/json", b"", read_error=TimeoutError())])
    with pytest.raises(mcp_client.McpRefused) as refused:
        send(timed_out, "tools/call")
    assert refused.value.code == "fetch_refused"

    slow = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8"), clock_after_read=131.0)])
    with pytest.raises(mcp_client.McpRefused) as refused:
        send(slow, "tools/call")
    assert refused.value.code == "fetch_refused"

    production = mcp_client.wire()
    assert production.resolver is webfetch.system_resolver
    assert production.connect is None
    assert production.clock is time.monotonic
    first, second = production.new_id(), production.new_id()
    assert first != second
    for minted in (first, second):
        assert len(minted) == 32
        assert set(minted) <= set("0123456789abcdef")


def _assert_refused(net: Net, method: str, code: str) -> None:
    with pytest.raises(mcp_client.McpRefused) as refused:
        send(net, method)
    error = refused.value
    assert error.code == code
    assert str(error) == code
    assert error.args == (code,)
    assert error.__cause__ is None
    assert error.__context__ is None
    assert len(net.sent) == 1


def test_replies_the_client_does_not_implement_are_refused():
    refused = [row for row in REPLIES if "code" in row]
    assert len(refused) == 48
    seen = set()
    for row in refused:
        net = Net([reply_of(row)])
        _assert_refused(net, row["method"], row["code"])
        seen.add(row["code"])
        if row["status"] != 200:
            assert net.reads == 0, row["name"]
    assert seen == CODES

    filler = mcp_client.MAX_REPLY - len(RESPONSE_R.encode("utf-8"))
    exact = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8") + b" " * filler)])
    assert send(exact, "tools/call") == FIXTURE["exchanges"]["tools_call"]["text"]
    over = Net([Reply(200, "application/json", RESPONSE_R.encode("utf-8") + b" " * (filler + 1))])
    _assert_refused(over, "tools/call", "fetch_refused")

    for media in ("application/json", "text/event-stream"):
        _assert_refused(Net([Reply(200, media, b"\xff")]), "tools/call", "bad_reply")

    inside_string = (
        '{"jsonrpc":"2.0","id":"req-1","result":{"content":[{"type":"text","text":"a'.encode()
        + b"\xff"
        + b'"}]}}'
    )
    _assert_refused(Net([Reply(200, "application/json", inside_string)]), "tools/call", "bad_reply")
    split_string = (
        'data: {"jsonrpc":"2.0","id":"req-1","result":{"content":[{"type":"text","text":"a\n'
        'data: b"}]}}\n\n'
    ).encode()
    _assert_refused(Net([Reply(200, "text/event-stream", split_string)]), "tools/call", "bad_reply")

    prefix = '{"jsonrpc":"2.0","id":"req-1","result":{"resultType":"complete","content":'
    for depth in (2_000, 100_000):
        body = (prefix + "[" * depth + "]" * depth + "}}").encode("utf-8")
        _assert_refused(Net([Reply(200, "application/json", body)]), "tools/call", "bad_reply")


def test_arguments_reply_and_url_are_in_no_log_or_error(caplog):
    caplog.set_level(logging.DEBUG)
    secret = "Example P"
    text = f"https://mcp.example.test/mcp {secret}"

    for failure, logged in ((OSError(text), 0), (RuntimeError(text), 1)):
        net = Net(connect_error=failure)
        with pytest.raises(mcp_client.McpRefused) as refused:
            send(net, "tools/call")
        assert refused.value.code == "fetch_refused"
        assert refused.value.__cause__ is None
        assert refused.value.__context__ is None
        errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
        assert len(errors) == logged
        assert set(vars(refused.value)) == {"code"}
        for forbidden in (secret, "mcp.example.test", SERVER.url):
            assert forbidden not in caplog.text
        caplog.clear()
        caplog.set_level(logging.DEBUG)

    refusals = [
        (Net([Reply(200, "application/json", json.dumps({"x": secret}).encode())]), "tools/call"),
        (
            Net(
                [
                    Reply(
                        200,
                        "application/json",
                        json.dumps(
                            {
                                "jsonrpc": "2.0",
                                "id": "req-1",
                                "error": {"code": 1, "message": secret},
                            }
                        ).encode(),
                    )
                ]
            ),
            "tools/call",
        ),
        (Net([Reply(200, "application/json", b"not json " + secret.encode())]), "tools/call"),
    ]
    for (net, method), code in zip(refusals, ("bad_reply", "rpc_error", "bad_reply"), strict=True):
        with pytest.raises(mcp_client.McpRefused) as refused:
            send(net, method)
        assert refused.value.code == code
        assert secret not in str(refused.value)
        assert refused.value.args in {(code,) for code in CODES}
        assert refused.value.__cause__ is None
        assert refused.value.__context__ is None
        assert set(vars(refused.value)) == {"code"}
        assert not any(isinstance(v, webfetch.FetchRecord) for v in vars(refused.value).values())

    listing = {
        "jsonrpc": "2.0",
        "id": "req-1",
        "result": {"tools": [{"name": secret, "inputSchema": {"x-mcp-header": "H"}}]},
    }
    net = Net([Reply(200, "application/json", json.dumps(listing).encode())])
    assert secret not in send(net, "tools/list")

    net = Net([Reply(400, "application/json", json.dumps(listing).encode())])
    with pytest.raises(mcp_client.McpRefused) as refused:
        mcp_client.call_tool(SERVER, net.wire(["req-1"]), "get_weather", {"q": secret})
    assert refused.value.code == "fetch_refused"
    assert set(vars(refused.value)) == {"code"}
    assert refused.value.__cause__ is None
    assert refused.value.__context__ is None

    bad_calls: list[tuple[Any, Any]] = [
        (5, ARGUMENTS),
        ("\ud800", ARGUMENTS),
        ("get_weather", {"n": float("nan")}),
        ("get_weather", {"n": 10**5000}),
    ]
    for tool, arguments in bad_calls:
        net = Net()
        with pytest.raises(ValueError, match="bad_request") as bad:
            mcp_client.call_tool(SERVER, net.wire(["req-1"]), tool, arguments)
        assert str(bad.value) == "bad_request"
        assert bad.value.__cause__ is None
        assert bad.value.__context__ is None
        assert net.sent == [] and net.targets == []

    for forbidden in (secret, "mcp.example.test", SERVER.url):
        assert forbidden not in caplog.text


def test_no_dependency_was_added():
    tree = ast.parse(CLIENT_FILE.read_text(encoding="utf-8"))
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
