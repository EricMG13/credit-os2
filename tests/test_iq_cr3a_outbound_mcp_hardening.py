"""Causal hardening tests for IQ slice 1b CR3-01, CR3-02, CR3-03, and CR3-04."""

import http.client
import io
import json
import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_mcp import ARGUMENTS, SERVER, Net, Reply

from deploy_workflow.iq import mcp_client, outbound

NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)
SEARCH_QUERY = outbound.query_of("web_search", {"query": "Example P covenant"})


class _FakeSocket:
    def __init__(self, raw: bytes) -> None:
        self._raw = raw

    def makefile(self, mode: str = "rb") -> io.BytesIO:
        return io.BytesIO(self._raw)


def _http_response(raw_headers: list[tuple[str, str]], body: bytes) -> http.client.HTTPResponse:
    lines = ["HTTP/1.1 200 OK", *(f"{name}: {value}" for name, value in raw_headers)]
    lines.append(f"Content-Length: {len(body)}")
    payload = ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")
    sock: Any = _FakeSocket(payload + body)
    response = http.client.HTTPResponse(sock)
    response.begin()
    return response


class _RawConnection:
    def __init__(self, response: Any) -> None:
        self._response = response

    def request(
        self,
        method: str,
        url: str,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        del method, url, body, headers

    def getresponse(self) -> Any:
        return self._response

    def close(self) -> None:
        close_fn = getattr(self._response, "close", None)
        if callable(close_fn):
            close_fn()


class _SplitHeaderResponse:
    def __init__(self, body: bytes) -> None:
        self.status = 200
        self._body = body
        self._pos = 0
        self.headers = http.client.HTTPMessage()
        self.headers.add_header("Content-Type", "application/json")
        self.headers.add_header("Content-Type", "text/plain")

    def getheader(self, name: str, /) -> str | None:
        if name.lower() == "content-type":
            return "application/json"
        if name.lower() == "content-length":
            return str(len(self._body))
        return None

    def read(self, amt: int) -> bytes:
        chunk = self._body[self._pos : self._pos + amt]
        self._pos += len(chunk)
        return chunk


def test_cr3_01_rolled_back_savepoint_notice_refuses_authorisation(tmp_path):
    assert SEARCH_QUERY is not None
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        with db:
            add_session(db, sid(1), label="public")

        def notify(conn: sqlite3.Connection, turn: outbound.Turn, sentence: str) -> None:
            conn.execute("SAVEPOINT inner_notice")
            conn.execute(
                "INSERT INTO outbound_notice (outbound_log_id, session_id, sentence, at) "
                "SELECT id, session_id, ?, at FROM outbound_log WHERE call_key = ?",
                (sentence, turn.call_key),
            )
            conn.execute("ROLLBACK TO inner_notice")
            conn.execute("RELEASE inner_notice")

        policy = outbound.Policy(outbound.Guard(), notify)
        turn = outbound.Turn(sid(1), 9, "savepoint-rollback")
        with pytest.raises(outbound.OutboundRefused, match="^not_recorded$"):
            outbound.authorise(db, turn, SEARCH_QUERY, now=NOW, policy=policy)
        assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT * FROM outbound_log").fetchall() == []
        assert reader.execute("SELECT * FROM outbound_notice").fetchall() == []


def test_cr3_01_mismatched_notice_row_refuses_authorisation(tmp_path):
    assert SEARCH_QUERY is not None
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        with db:
            add_session(db, sid(1), label="public")

        def wrong_sentence(conn: sqlite3.Connection, turn: outbound.Turn, sentence: str) -> None:
            del sentence
            conn.execute(
                "INSERT INTO outbound_notice (outbound_log_id, session_id, sentence, at) "
                "SELECT id, session_id, 'wrong sentence', at FROM outbound_log WHERE call_key = ?",
                (turn.call_key,),
            )

        policy = outbound.Policy(outbound.Guard(), wrong_sentence)
        turn = outbound.Turn(sid(1), 9, "wrong-sentence")
        with pytest.raises(outbound.OutboundRefused, match="^not_recorded$"):
            outbound.authorise(db, turn, SEARCH_QUERY, now=NOW, policy=policy)
        assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT * FROM outbound_log").fetchall() == []
        assert reader.execute("SELECT * FROM outbound_notice").fetchall() == []


def test_cr3_02_multiple_content_type_headers_refused():
    body = b'{"jsonrpc":"2.0","id":"req-1","result":{"tools":[]}}'
    cases = (
        [("Content-Type", "application/json; charset=utf-8"), ("Content-Type", "text/plain")],
        [("Content-Type", "application/json"), ("Content-Type", "application/json")],
        [],
    )
    for raw_headers in cases:
        response = _http_response(raw_headers, body)

        def make_conn(_target: Any, resp: Any = response) -> _RawConnection:
            return _RawConnection(resp)

        wire = mcp_client.Wire(
            lambda _host: ["93.184.216.34"],
            make_conn,
            lambda: 100.0,
            lambda: "req-1",
        )
        with pytest.raises(mcp_client.McpRefused, match="^unsupported_reply$"):
            mcp_client.list_tools(SERVER, wire)

    split_wire = mcp_client.Wire(
        lambda _host: ["93.184.216.34"],
        lambda _target: _RawConnection(_SplitHeaderResponse(body)),
        lambda: 100.0,
        lambda: "req-1",
    )
    with pytest.raises(mcp_client.McpRefused, match="^unsupported_reply$"):
        mcp_client.list_tools(SERVER, split_wire)


def test_cr3_02_comma_separated_content_type_with_params_refused():
    json_body = b'{"jsonrpc":"2.0","id":"req-1","result":{"content":[{"type":"text","text":"ok"}]}}'
    sse_body = b"data: " + json_body + b"\n\n"
    for content_type, body in (
        ("application/json; charset=utf-8, text/plain", json_body),
        ("application/json; charset=utf-8, application/json", json_body),
        ("text/event-stream; charset=utf-8, application/json", sse_body),
    ):
        net = Net([Reply(200, content_type, body)])
        with pytest.raises(mcp_client.McpRefused, match="^unsupported_reply$"):
            mcp_client.call_tool(SERVER, net.wire(["req-1"]), "get_weather", ARGUMENTS)


def test_cr3_03_preserves_exact_decimal_values_without_float_loss():
    raw_nums = ["9007199254740993.0", "1e-400", "-1e-400", "1e400", "0.1234567890123456789012345"]
    payload = (
        '{"jsonrpc":"2.0","id":"req-1","result":{"resultType":"complete","content":['
        + ",".join(raw_nums)
        + "]}}"
    ).encode("utf-8")
    for content_type, body in (
        ("application/json", payload),
        ("text/event-stream", b"data: " + payload + b"\n\n"),
    ):
        net = Net([Reply(200, content_type, body)])
        got = mcp_client.call_tool(SERVER, net.wire(["req-1"]), "get_weather", ARGUMENTS)
        parsed = json.loads(got, parse_float=Decimal)
        actual = parsed["content"]
        expected = [Decimal(item) for item in raw_nums]
        assert actual == expected
        assert actual[1] != Decimal("0")

    list_body = (
        '{"jsonrpc":"2.0","id":"req-1","result":{"tools":[{"name":"t","threshold":'
        "9007199254740993.0,"
        '"tiny":1e-400}]}}'
    ).encode("utf-8")
    net_list = Net([Reply(200, "application/json", list_body)])
    raw_list = mcp_client.list_tools(SERVER, net_list.wire(["req-1"]))
    listed = json.loads(raw_list, parse_float=Decimal)
    assert listed["tools"][0]["threshold"] == Decimal("9007199254740993.0")
    assert listed["tools"][0]["tiny"] == Decimal("1e-400")


def test_cr3_04_dns_resolution_enforces_total_deadline(monkeypatch):
    monkeypatch.setattr(mcp_client, "TOTAL_TIMEOUT_S", 0.02)
    release = threading.Event()
    net = Net()

    def slow_resolver(_host: str) -> list[str]:
        release.wait(0.5)
        return ["93.184.216.34"]

    wire = mcp_client.Wire(slow_resolver, net.connect, time.monotonic, lambda: "req-1")
    started = time.monotonic()
    try:
        with pytest.raises(mcp_client.McpRefused, match="^fetch_refused$"):
            mcp_client.call_tool(SERVER, wire, "get_weather", ARGUMENTS)
        elapsed = time.monotonic() - started
    finally:
        release.set()

    assert elapsed < 0.2
    assert net.targets == []


def test_cr3_04_dns_shares_budget_with_transport_and_bounds_threads(monkeypatch):
    monkeypatch.setattr(mcp_client, "TOTAL_TIMEOUT_S", 0.06)
    seen_deadlines: list[tuple[float, float]] = []
    body = b'{"jsonrpc":"2.0","id":"req-1","result":{"tools":[]}}'
    net = Net([Reply(200, "application/json", body)])

    def delayed_resolver(_host: str) -> list[str]:
        threading.Event().wait(0.03)
        return ["93.184.216.34"]

    def capture_connect(target: Any) -> Any:
        seen_deadlines.append((target.deadline, target.clock()))
        return net.connect(target)

    wire = mcp_client.Wire(delayed_resolver, capture_connect, time.monotonic, lambda: "req-1")
    assert mcp_client.list_tools(SERVER, wire) == '{"notes":[],"tools":[]}'
    deadline, now_at_connect = seen_deadlines[0]
    assert 0.0 < deadline - now_at_connect < 0.05

    monkeypatch.setattr(mcp_client, "TOTAL_TIMEOUT_S", 0.01)
    release = threading.Event()
    baseline_threads = threading.active_count()
    peak_threads = baseline_threads

    def blocked_resolver(_host: str) -> list[str]:
        release.wait(0.5)
        return ["93.184.216.34"]

    try:
        for idx in range(10):
            blocked_wire = mcp_client.Wire(
                blocked_resolver, net.connect, time.monotonic, lambda i=idx: f"req-{i}"
            )
            with pytest.raises(mcp_client.McpRefused, match="^fetch_refused$"):
                mcp_client.list_tools(SERVER, blocked_wire)
            peak_threads = max(peak_threads, threading.active_count())
    finally:
        release.set()

    assert peak_threads - baseline_threads <= 4

    monkeypatch.setattr(mcp_client, "TOTAL_TIMEOUT_S", 1.0)
    ok_net = Net([Reply(200, "application/json", body)])
    ok_wire = mcp_client.Wire(ok_net.resolver, ok_net.connect, time.monotonic, lambda: "req-1")
    assert mcp_client.list_tools(SERVER, ok_wire) == '{"notes":[],"tools":[]}'


def test_cr3_01_temp_shadowing_and_wrong_at_refuse_authorisation(tmp_path):
    assert SEARCH_QUERY is not None
    db_path = tmp_path / "iq.db"
    with iq_db(db_path) as db:
        with db:
            add_session(db, sid(1), label="public")

        def temp_view(conn: sqlite3.Connection, _turn: outbound.Turn, _sentence: str) -> None:
            conn.execute(
                "CREATE TEMP VIEW outbound_notice AS SELECT id AS outbound_log_id, "
                "session_id, shown AS sentence, at FROM main.outbound_log"
            )

        def wrong_at(conn: sqlite3.Connection, turn: outbound.Turn, sentence: str) -> None:
            conn.execute(
                "INSERT INTO main.outbound_notice (outbound_log_id, session_id, sentence, at) "
                "SELECT id, session_id, ?, '2026-01-01T00:00:00+00:00' "
                "FROM main.outbound_log WHERE call_key = ?",
                (sentence, turn.call_key),
            )

        for idx, fn in enumerate((temp_view, wrong_at)):
            turn = outbound.Turn(sid(1), 9, f"cr3-01-{idx}")
            policy = outbound.Policy(outbound.Guard(), fn)
            with pytest.raises(outbound.OutboundRefused, match="^not_recorded$"):
                outbound.authorise(db, turn, SEARCH_QUERY, now=NOW, policy=policy)
            assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT * FROM main.outbound_log").fetchall() == []
        assert reader.execute("SELECT * FROM main.outbound_notice").fetchall() == []


def test_cr3_02_obs_fold_ctl_and_bare_param_refused():
    body = b'{"jsonrpc":"2.0","id":"req-1","result":{"tools":[]}}'
    sse_body = b"data: " + body + b"\n\n"
    bad = (
        "application/json; charset=utf-8\r\n text/plain",
        "application/json; text/plain",
        "application/json; a=1; text/plain",
        "application/json;",
        "; text/plain",
        "application/json\x00",
        "application/json; x=\xe9",
    )
    for content_type in bad:
        with pytest.raises(mcp_client.McpRefused, match="^unsupported_reply$"):
            mcp_client.list_tools(SERVER, Net([Reply(200, content_type, body)]).wire(["req-1"]))
    for ct, raw in (
        ('application/json; charset="utf-8"', body),
        ('application/json; profile="a;b"', body),
        ('text/event-stream; profile="a;b"', sse_body),
    ):
        resp = _http_response([("Content-Type", ct)], raw)
        wire = mcp_client.Wire(
            lambda _host: ["93.184.216.34"],
            lambda _target, r=resp: _RawConnection(r),
            lambda: 100.0,
            lambda: "req-1",
        )
        assert mcp_client.list_tools(SERVER, wire) == '{"notes":[],"tools":[]}'


def test_cr3_03_out_of_range_decimal_exponents_return_bad_reply():
    for num in ("1e9999999999999999999", "1e-9999999999999999999", "0e9999999999999999999"):
        c = f'{{"jsonrpc":"2.0","id":"req-1","result":{{"content":[{num}]}}}}'.encode()
        l_body = (
            f'{{"jsonrpc":"2.0","id":"req-1","result":{{"tools":[{{"name":"t","x":{num}}}]}}}}'
        ).encode()
        cases = (
            ("application/json", c, False),
            ("text/event-stream", b"data: " + c + b"\n\n", False),
            ("application/json", l_body, True),
        )
        for content_type, body, is_list in cases:
            wire = Net([Reply(200, content_type, body)]).wire(["req-1"])
            with pytest.raises(mcp_client.McpRefused, match="^bad_reply$"):
                if is_list:
                    mcp_client.list_tools(SERVER, wire)
                else:
                    mcp_client.call_tool(SERVER, wire, "get_weather", ARGUMENTS)


def test_cr3_04_unlisted_resolver_exception_preserves_workers_without_stderr(capsys):
    body = b'{"jsonrpc":"2.0","id":"req-1","result":{"tools":[]}}'
    ok_wire = Net([Reply(200, "application/json", body)]).wire(["req-1"])
    assert mcp_client.list_tools(SERVER, ok_wire) == '{"notes":[],"tools":[]}'
    before = [thread.ident for thread in mcp_client._DNS_THREADS]

    def boom(_host: str) -> list[str]:
        raise KeyError("secret-host")

    bad_wire = mcp_client.Wire(boom, Net().connect, time.monotonic, lambda: "req-1")
    with pytest.raises(mcp_client.McpRefused, match="^fetch_refused$"):
        mcp_client.list_tools(SERVER, bad_wire)
    assert [thread.ident for thread in mcp_client._DNS_THREADS] == before
    assert all(thread.is_alive() for thread in mcp_client._DNS_THREADS)
    assert "secret-host" not in capsys.readouterr().err

    class _WorkerFatal(BaseException):
        pass

    def fatal(_host: str) -> list[str]:
        raise _WorkerFatal("secret-fatal")

    fatal_wire = mcp_client.Wire(fatal, Net().connect, time.monotonic, lambda: "req-1")
    with pytest.raises(_WorkerFatal, match="^secret-fatal$"):
        mcp_client.list_tools(SERVER, fatal_wire)
    dying = [thread for thread in before if thread not in mcp_client._DNS_THREADS]
    assert len(dying) == 1
    dying[0].join(timeout=1.0)
    assert not dying[0].is_alive()
    assert "secret-fatal" not in capsys.readouterr().err
