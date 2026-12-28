"""Frozen examples for IQ's pre-tool hook."""

import logging
import sqlite3
import sys
import traceback
from contextlib import closing
from dataclasses import replace

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_authorise import NOW, POLICY, UNENCODABLE, _nested_list, _notices, _notify, _rows
from test_iq_outbound import MALFORMED, MCP, SEARCH, SEC, UNKNOWN

from deploy_workflow.iq.outbound import Call, Guard, Policy, Turn, hook_decision

REGISTERED = frozenset({"web_search", "sec_fetch", "mcp_tools", "mcp_call", "find_issuer"})


@pytest.fixture
def store(tmp_path):
    path = tmp_path / "iq.db"
    with iq_db(path) as db:
        with db:
            add_session(db, sid(1), label="public")
            add_session(db, sid(2), label="private")
        yield db, path


def _hook(db, call, key="hook", *, policy=POLICY, session=1):
    return hook_decision(db, Turn(sid(session), 9, key), call, now=NOW, policy=policy)


@pytest.mark.parametrize(
    ("name", "args", "expected"),
    [
        ("mcp_tools", {"server_id": True}, '{"server_id":true}'),
        ("mcp_tools", {"server_id": 2**63}, '{"server_id":9223372036854775808}'),
        ("mcp_tools", {"server_id": -(2**63) - 1}, '{"server_id":-9223372036854775809}'),
        ("web_search", {"query": "\ud800"}, UNENCODABLE),
        ("web_search", {"query": " Example P"}, " Example P"),
        ("web_search", {"query": "Example P "}, "Example P "),
        *(
            ("mcp_call", {**MCP, "arguments": {"q": bad}}, UNENCODABLE)
            for bad in (float("nan"), float("inf"), {1: "x"}, {"x"}, b"x", "\ud800", _nested_list())
        ),
    ],
    ids=[
        "bool-id",
        "large-id",
        "small-id",
        "surrogate-query",
        "left-space",
        "right-space",
        "nan",
        "infinity",
        "int-key",
        "set",
        "bytes",
        "surrogate-mcp",
        "nested",
    ],
)
def test_argument_value_rules_through_hook_and_handler(store, name, args, expected):
    db, path = store
    assert _hook(db, Call(name, args, REGISTERED)) == "deny"
    assert not db.in_transaction
    (row,) = _rows(db)
    assert (row["call_key"], row["query"], row["outcome"]) == ("hook", expected, "bad_ask")
    with closing(sqlite3.connect(path)) as reader:
        assert reader.execute("SELECT call_key FROM outbound_log").fetchall() == [("hook",)]
    assert _hook(db, Call("web_search", SEARCH, REGISTERED), "next") == "allow"
    assert not db.in_transaction
    assert _rows(db) == [row]


def test_every_exceptional_exit_rolls_back(store, caplog):
    db, _ = store

    def notify(db, turn, sentence):
        _notify(db, turn, sentence)
        raise RuntimeError(f"notice writer failed for {sentence}")

    call = Call("web_search", SEARCH, REGISTERED)
    policy = Policy(Guard(), notify)
    with caplog.at_level(logging.ERROR):
        assert _hook(db, call, session=2, policy=policy) == "deny"
    assert not db.in_transaction
    assert _rows(db) == _notices(db) == []
    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert "RuntimeError" in record.getMessage()
    assert f"{__file__}:" in record.getMessage() and " in notify" in record.getMessage()
    assert "Example P covenant" not in caplog.text
    assert "notice writer failed" not in caplog.text
    assert record.exc_info is None
    assert _hook(db, call, policy=Policy(Guard(), _notify)) == "allow"
    assert not db.in_transaction
    assert _rows(db) == _notices(db) == []


def _at_depth(frames, call):
    if frames == 0:
        return call()
    return _at_depth(frames - 1, call)


@pytest.mark.parametrize("stack_edge", [False, True], ids=["log-sink-failure", "stack-edge"])
def test_hook_denies_when_logging_fails(store, monkeypatch, stack_edge):
    db, _ = store
    attempts = []

    class BrokenSink(logging.Handler):
        def emit(self, record):
            attempts.append(record)
            if stack_edge:
                _at_depth(60, lambda: None)
                return
            raise OSError("log sink unavailable")

    def notify(db, turn, sentence):
        _notify(db, turn, sentence)
        raise RuntimeError("notice writer unavailable")

    def decide():
        call = Call("web_search", SEARCH, REGISTERED)
        return _hook(db, call, session=2, policy=Policy(Guard(), notify))

    logger = logging.getLogger(hook_decision.__module__)
    monkeypatch.setattr(logger, "handlers", [BrokenSink()])
    monkeypatch.setattr(logger, "propagate", False)
    if stack_edge:
        limit = sys.getrecursionlimit()
        try:
            # Leave room to write the notice, then run out of stack in the sink.
            sys.setrecursionlimit(min(1000, len(traceback.extract_stack()) + 120))
            decision = _at_depth(70, decide)
        finally:
            sys.setrecursionlimit(limit)
    else:
        decision = decide()

    assert decision == "deny"
    assert attempts
    assert not db.in_transaction
    assert _rows(db) == _notices(db) == []


@pytest.mark.parametrize("notify", [None, _notify])
def test_the_log_round_trips_after_a_reopen(store, notify):
    db, path = store
    call = Call("browser", {"query": "Example P"}, REGISTERED)
    assert _hook(db, call, policy=Policy(Guard(), notify)) == "deny"
    db.close()
    with closing(sqlite3.connect(path)) as reader:
        actual = reader.execute(
            "SELECT call_key, tool, tool_name, query, outcome, notice_kind, shown FROM outbound_log"
        ).fetchall()
        assert actual == [
            (
                "hook",
                "unknown",
                "browser",
                '{"query":"Example P"}',
                "unknown_tool",
                "unknown_tool",
                UNKNOWN,
            ),
        ]
        assert [sentence for _, sentence in _notices(reader)] == [UNKNOWN]


@pytest.mark.parametrize("notify", [None, _notify])
def test_no_stored_value_is_ever_cut(store, notify):
    db, path = store
    policy = Policy(Guard(), notify)
    exact_name = "a" * 200
    for number, name in enumerate((exact_name + "b", exact_name + "c" * 60, exact_name)):
        assert _hook(db, Call(name, {}, REGISTERED), str(number), policy=policy) == "deny"
    args = {**SEARCH, "extra": "a" * (16385 - len('{"extra":"","query":"Example P covenant"}'))}
    assert _hook(db, Call("web_search", args, REGISTERED), policy=policy) == "deny"
    db.close()
    with closing(sqlite3.connect(path)) as reader:
        actual = reader.execute(
            "SELECT tool, tool_name, query, outcome, notice_kind, shown "
            "FROM outbound_log ORDER BY id"
        ).fetchall()
        assert actual == [
            ("unknown", "<oversized> 201", "{}", "bad_ask", "unknown_tool", UNKNOWN),
            ("unknown", "<oversized> 260", "{}", "bad_ask", "unknown_tool", UNKNOWN),
            ("unknown", exact_name, "{}", "unknown_tool", "unknown_tool", UNKNOWN),
            ("web_search", "web_search", "<oversized> 16385", "bad_ask", "malformed", MALFORMED),
        ]
        assert [sentence for _, sentence in _notices(reader)] == [UNKNOWN] * 3 + [MALFORMED]


def test_hook_decision(store):
    db, _ = store
    search = Call("web_search", SEARCH, REGISTERED)
    assert _hook(db, search, "allow") == "allow"
    assert _hook(db, Call("find_issuer", {}, REGISTERED), "inbound") == "allow"
    assert _rows(db) == _notices(db) == []
    assert _hook(db, search, "private", session=2) == "deny"
    leak = replace(search, arguments={"query": "desk@example.test"})
    assert _hook(db, leak, "leak") == "deny"
    assert _hook(db, Call("sec_fetch", SEC, REGISTERED), "sec-private", session=2) == "deny"
    assert _hook(db, Call("sec_fetch", {}, REGISTERED), "sec-malformed") == "deny"
    unregistered = replace(search, registered=frozenset())
    assert _hook(db, unregistered, "unknown") == "deny"
    assert _hook(db, unregistered, "unknown") == "deny"
    assert _hook(db, replace(search, arguments={"query": b"x"}), "malformed") == "deny"
    assert _hook(db, Call("find_issuer", [], REGISTERED), "invalid-inbound") == "deny"
    assert not db.in_transaction
    assert [(row["call_key"], row["tool_name"], row["outcome"]) for row in _rows(db)] == [
        ("private", "web_search", "private_session"),
        ("leak", "web_search", "leak:blocked_email_address"),
        ("sec-private", "sec_fetch", "private_session"),
        ("sec-malformed", "sec_fetch", "bad_ask"),
        ("unknown", "web_search", "unknown_tool"),
        ("malformed", "web_search", "bad_ask"),
        ("invalid-inbound", "find_issuer", "bad_ask"),
    ]


def test_a_refused_key_cannot_allow_a_registered_inbound_tool(store):
    db, _ = store
    assert _hook(db, Call("find_issuer", [], REGISTERED)) == "deny"
    (row,) = _rows(db)
    assert (row["call_key"], row["outcome"]) == ("hook", "bad_ask")
    notices = _notices(db)

    assert _hook(db, Call("find_issuer", {}, REGISTERED)) == "deny"
    assert _rows(db) == [row]
    assert _notices(db) == notices
    assert not db.in_transaction


@pytest.mark.parametrize("notify", [None, _notify])
@pytest.mark.parametrize(
    ("call", "expected"),
    [
        (
            Call("web_search", {"query": "Example P"}, {"web_search"}),
            ("web_search", '{"query":"Example P"}', "unknown_tool", "unknown_tool", UNKNOWN),
        ),
        (
            Call("find_issuer", ["Example P"], REGISTERED),
            ("find_issuer", '["Example P"]', "bad_ask", "malformed", MALFORMED),
        ),
        (
            Call("a" * 201, b"x", frozenset({"a" * 201})),
            (
                "<oversized> 201",
                "[arguments could not be stored]",
                "bad_ask",
                "malformed",
                MALFORMED,
            ),
        ),
    ],
)
def test_refused_hook_calls_commit_one_row_and_notice(store, notify, call, expected):
    db, path = store
    assert _hook(db, call, policy=Policy(Guard(), notify)) == "deny"
    assert not db.in_transaction
    with closing(sqlite3.connect(path)) as reader:
        rows = reader.execute(
            "SELECT call_key, tool, tool_name, query, outcome, notice_kind, shown FROM outbound_log"
        ).fetchall()
        assert rows == [("hook", "unknown", *expected)]
        assert [sentence for _, sentence in _notices(reader)] == [expected[-1]]


@pytest.mark.parametrize("field", ["tool_name", "arguments", "registered"])
@pytest.mark.parametrize("value", [5, b"x", ["x"], object()])
def test_hand_built_calls_are_total(store, field, value):
    db, _ = store
    call = replace(Call("web_search", SEARCH, REGISTERED), **{field: value})
    assert _hook(db, call) == "deny"
    assert not db.in_transaction
