"""Frozen outbound authorisation examples for IQ slice 1b."""

import json
import logging
import sqlite3
from contextlib import closing
from dataclasses import fields
from datetime import UTC, datetime
from inspect import getsource
from io import StringIO
from unittest.mock import Mock

import pytest
from iq_1b_fixtures import add_session, iq_db, sid
from test_iq_outbound import (
    MALFORMED,
    MCP,
    MCP_JSON,
    MCP_SENTENCE,
    SEARCH,
    SEC,
    SEC_JSON,
    SEC_SENTENCE,
    UNKNOWN,
    _invalid_mcp_server_queries,
    _invalid_queries,
    _query,
    _refuses,
)

from deploy_workflow.iq import outbound as iq

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)
AT = "2026-03-02T12:00:00+00:00"
UNENCODABLE = "[arguments could not be stored]"
POLICY = iq.Policy(iq.Guard(), None)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "iq.db"


@pytest.fixture
def db(db_path):
    with iq_db(db_path) as conn:
        with conn:
            add_session(conn, sid(1), label="public")
            add_session(conn, sid(2), label="private")
            conn.executemany(
                "INSERT INTO mcp_servers "
                "(id, name, url, host, label, state, rev, approved_by, approved_at) "
                "VALUES (?, ?, 'https://mcp.example.test', "
                "'mcp.example.test', 'public', 'approved', 1, 1, ?)",
                [(7, "Example P", AT), (8, "Example Q", AT)],
            )
            conn.execute(
                "UPDATE mcp_servers SET state = 'removed', rev = 2, removed_by = 1, "
                "removed_at = ?, removed_reason = 'Example reason' WHERE id = 8",
                (AT,),
            )
        yield conn


def _authorise(db, query, key="call", *, policy=POLICY, session=1):
    return iq.authorise(db, iq.Turn(sid(session), 9, key), query, now=NOW, policy=policy)


def _rows(db):
    return [dict(row) for row in db.execute("SELECT * FROM outbound_log ORDER BY id")]


def _notices(db):
    return list(db.execute("SELECT outbound_log_id, sentence FROM outbound_notice ORDER BY id"))


def _transport(db):
    send = Mock()

    def transport(query, key="call", **kwargs):
        send(_authorise(db, query, key, **kwargs))

    return send, transport


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("Example\nQ", "blocked_private_name"),
        ("Example\tQ", "blocked_private_name"),
        ("Loans held:\nBL1234567", "blocked_bloomberg_loan_id"),
        ("id\tBL1234567", "blocked_bloomberg_loan_id"),
        ("Note\nMNPI attached", "blocked_private_marker"),
    ],
)
def test_an_mcp_call_cannot_hide_a_leak_in_escaped_text(db, value, reason):
    policy = iq.Policy(iq.Guard(private_names=("Example Q",)), None)
    variants = (
        {**MCP, "arguments": {"q": [value]}},
        {**MCP, "arguments": {"q": [{value: "nested"}]}},
        {**MCP, "tool": value},
    )
    for key, args in enumerate(variants):
        code = f"leak:{reason}"
        _refuses(code, _authorise, db, _query("mcp_call", args), str(key), policy=policy)
        assert _rows(db)[-1]["outcome"] == code


@pytest.mark.parametrize(("session", "code"), [(1, "bad_ask"), (2, "private_session")])
def test_a_malformed_call_is_a_bad_ask(db, session, code):
    for name, args, raw in (
        ("web_search", {"other": "Example P"}, '{"other":"Example P"}'),
        ("mcp_call", {**MCP, "arguments": b"not JSON"}, UNENCODABLE),
    ):
        _refuses(code, _authorise, db, _query(name, args), name, session=session)
        row = _rows(db)[-1]
        assert (row["query"], row["outcome"], row["shown"]) == (raw, code, MALFORMED)
        assert tuple(_notices(db)[-1]) == (row["id"], MALFORMED)
    assert len(_rows(db)) == 2


def _nested_list():
    result = []
    for _ in range(500):
        result = [[[[result]]]]
    return result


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
def test_argument_value_rules_through_hook_and_handler(db, name, args, expected):
    # D1301 assigns the hook assertions to the next PR.
    _refuses("bad_ask", _authorise, db, _query(name, args), "handler")
    assert not db.in_transaction
    (row,) = _rows(db)
    assert (row["call_key"], row["query"], row["outcome"]) == ("handler", expected, "bad_ask")
    saved = _authorise(db, _query("web_search", SEARCH), "next")
    assert not db.in_transaction
    assert (_rows(db)[1]["id"], _rows(db)[1]["outcome"]) == (saved, "allowed")


def _notify(db, turn, sentence):
    db.execute(
        "INSERT INTO outbound_notice (outbound_log_id, session_id, sentence, at) "
        "SELECT id, session_id, ?, at FROM outbound_log WHERE call_key = ?",
        (sentence, turn.call_key),
    )


@pytest.mark.parametrize(("field", "value"), [("document", memoryview(b"x")), ("cik", 320193)])
def test_a_directly_built_sec_ask_with_non_string_fields_is_logged(db, db_path, field, value):
    query = iq.Query("sec_fetch", "sec_fetch", None, iq.SecAsk(**{**SEC, field: value}), None)
    _refuses("bad_ask", _authorise, db, query)
    assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT outcome, query FROM outbound_log").fetchall() == [
            ("bad_ask", UNENCODABLE),
        ]


def test_every_exceptional_exit_rolls_back(db):
    query = _query("web_search", SEARCH)

    def notify(db, turn, sentence):
        _notify(db, turn, sentence)
        raise RuntimeError(f"notice writer failed for {sentence}")

    with pytest.raises(iq.OutboundRefused, match="^not_recorded$") as exc:
        _authorise(db, query, policy=iq.Policy(iq.Guard(), notify))
    assert exc.value.args == ("not_recorded",)
    assert exc.value.__cause__ is exc.value.__context__ is None
    assert not db.in_transaction
    assert _rows(db) == _notices(db) == []
    saved = _authorise(db, query, policy=iq.Policy(iq.Guard(), _notify))
    assert not db.in_transaction
    assert [(row["id"], row["outcome"]) for row in _rows(db)] == [(saved, "allowed")]
    assert list(map(tuple, _notices(db))) == [(saved, "Web search: Example P covenant")]


@pytest.mark.parametrize("notify", [None, _notify])
def test_the_log_round_trips_after_a_reopen(db, db_path, notify):
    policy = iq.Policy(iq.Guard(), notify)
    queries = [
        _query("web_search", SEARCH),
        _query("mcp_tools", {"server_id": 7}),
        _query("mcp_call", MCP),
        iq.sec_query(SEC),
        iq.sec_query({**SEC, "note": "Example P"}),
        _query("web_search", {}),
        _query("web_search", SEARCH),
        iq.unknown_query("browser", {"query": "Example P"}),
        _query("web_search", b"not JSON"),
    ]
    web = "web_search"
    web_sentence = "Web search: Example P covenant"
    sec_extra = SEC_JSON[:-1] + ',"note":"Example P"}'
    expected = [
        (web, web, "Example P covenant", "allowed", web, web_sentence),
        ("mcp", "mcp_tools", "tools/list", "allowed", "mcp_list", "Outside tool list, server 7"),
        ("mcp", "mcp_call", MCP_JSON, "allowed", "mcp_call", MCP_SENTENCE),
        ("sec_fetch", "sec_fetch", SEC_JSON, "allowed", "sec_fetch", SEC_SENTENCE),
        ("sec_fetch", "sec_fetch", sec_extra, "free_text", "sec_fetch", SEC_SENTENCE),
        (web, web, "{}", "private_session", "malformed", MALFORMED),
        (web, web, "Example P covenant", "private_session", web, web_sentence),
        ("unknown", "browser", '{"query":"Example P"}', "unknown_tool", "unknown_tool", UNKNOWN),
        (web, web, UNENCODABLE, "bad_ask", "malformed", MALFORMED),
    ]
    for number, (query, row) in enumerate(zip(queries, expected, strict=True)):
        code = row[3]
        session = 2 if code == "private_session" else 1
        if code == "allowed":
            _authorise(db, query, str(number), policy=policy)
        else:
            _refuses(code, _authorise, db, query, str(number), policy=policy, session=session)
    db.close()
    with closing(sqlite3.connect(db_path)) as reader:
        actual = reader.execute(
            "SELECT tool, tool_name, query, outcome, notice_kind, shown "
            "FROM outbound_log ORDER BY id"
        ).fetchall()
        assert actual == expected
        assert [sentence for _, sentence in _notices(reader)] == [row[-1] for row in expected]


@pytest.mark.parametrize("notify", [None, _notify])
def test_no_stored_value_is_ever_cut(db, db_path, notify):
    policy = iq.Policy(iq.Guard(), notify)
    sec_base = SEC_JSON[:-1] + ',"note":""}'
    sec_at_limit = {**SEC, "note": "é" * (16384 - len(sec_base))}
    mcp_chars = 16384 - len('{"arguments":{"q":""},"tool":"find"}')
    mcp_text = ("a " * mcp_chars)[:mcp_chars]
    send, transport = _transport(db)
    cases = [
        ("bad_ask", iq.unknown_query("a" * 201, {})),
        ("bad_ask", iq.unknown_query("a" * 200 + "b" * 60, {})),
        ("unknown_tool", iq.unknown_query("a" * 200, {})),
        ("free_text", iq.sec_query(sec_at_limit)),
        ("bad_ask", iq.sec_query({**sec_at_limit, "note": sec_at_limit["note"] + "é"})),
        ("bad_ask", _query("web_search", {"extra": "a" * (16385 - len('{"extra":""}'))})),
    ]
    for number, (code, query) in enumerate(cases):
        _refuses(code, transport, query, str(number), policy=policy)
    send.assert_not_called()
    mcp = _query("mcp_call", {**MCP, "arguments": {"q": mcp_text}})
    transport(mcp, "allowed", policy=policy)
    db.close()
    with closing(sqlite3.connect(db_path)) as reader:
        reader.row_factory = sqlite3.Row
        rows = _rows(reader)
    queries = [row["query"] for row in rows]
    assert [raw if raw.startswith("<oversized> ") else json.loads(raw) for raw in queries] == [
        {},
        {},
        {},
        sec_at_limit,
        "<oversized> 16385",
        "<oversized> 16385",
        {"arguments": {"q": mcp_text}, "tool": "find"},
    ]
    names = ("<oversized> 201", "<oversized> 260", "a" * 200)
    codes = ("bad_ask", "bad_ask", "unknown_tool")
    for row, stored_name, code in zip(rows[:3], names, codes, strict=True):
        assert (row["tool"], row["tool_name"], row["outcome"]) == ("unknown", stored_name, code)
        assert (row["notice_kind"], row["shown"]) == ("unknown_tool", UNKNOWN)
    assert len(rows[3]["query"]) == 16384
    assert json.loads(rows[3]["query"]) == sec_at_limit
    assert rows[3]["outcome"] == "free_text"
    assert rows[4]["query"] == rows[5]["query"] == "<oversized> 16385"
    assert (rows[4]["notice_kind"], rows[5]["notice_kind"]) == ("sec_fetch", "malformed")
    assert rows[4]["shown"] == rows[3]["shown"] == SEC_SENTENCE
    assert rows[6]["outcome"] == "allowed"
    assert rows[6]["query"] == '{"arguments":{"q":"' + mcp_text + '"},"tool":"find"}'


def test_1b_3_a_query_is_committed_before_authorise_returns(db, db_path):
    def transport(row_id):
        with closing(sqlite3.connect(db_path)) as reader:
            row = reader.execute(
                "SELECT session_id, message_id, call_key, tool, label, query, outcome, at "
                "FROM outbound_log WHERE id = ?",
                (row_id,),
            ).fetchone()
            expected = (
                sid(1),
                9,
                "call",
                "web_search",
                "public",
                "Example P covenant",
                "allowed",
                AT,
            )
            assert row == expected
            assert _notices(reader) == [(row_id, "Web search: Example P covenant")]

    transport(_authorise(db, _query("web_search", SEARCH)))
    _authorise(db, iq.sec_query(SEC), "sec")
    assert _rows(db)[1]["query"] == SEC_JSON


def test_1b_3_a_refused_query_is_logged_with_its_code(db):
    send, transport = _transport(db)
    for session, query, code in (
        (2, _query("web_search", SEARCH), "private_session"),
        (1, _query("web_search", {"query": "desk@example.test"}), "leak:blocked_email_address"),
        (1, _query("web_search", {}), "bad_ask"),
        (1, iq.unknown_query("browser", {}), "unknown_tool"),
    ):
        _refuses(code, transport, query, code, session=session)
        row = _rows(db)[-1]
        assert row["outcome"] == code
        assert tuple(_notices(db)[-1]) == (row["id"], row["shown"])
    assert len(_rows(db)) == len(_notices(db)) == 4
    send.assert_not_called()


def test_the_label_is_read_from_the_sessions_row(db, db_path, caplog):
    turn = iq.Turn(sid(1), 9, "call")
    assert "label" not in {field.name for field in fields(turn)}
    with closing(sqlite3.connect(db_path)) as writer, writer:
        writer.execute("UPDATE sessions SET label = 'private' WHERE id = ?", (sid(1),))
    query = _query("web_search", SEARCH)
    _refuses("private_session", iq.authorise, db, turn, query, now=NOW, policy=POLICY)
    assert _rows(db)[0]["label"] == "private"
    _refuses("no_session", _authorise, db, query, "missing", session=31)
    assert len(_rows(db)) == len(_notices(db)) == 1
    (record,) = caplog.records
    assert (record.levelname, record.getMessage()) == ("WARNING", f"no_session {sid(31)}")


def test_a_call_key_has_one_row_and_one_outcome(db):
    query = _query("web_search", SEARCH)
    send, transport = _transport(db)
    transport(query, "first")
    _refuses("replayed", transport, query, "first")
    send.assert_called_once()
    assert len(_rows(db)) == len(_notices(db)) == 1
    transport(query, "second")
    assert [row["query"] for row in _rows(db)] == ["Example P covenant"] * 2
    _refuses("private_session", transport, query, "refused", session=2)
    _refuses("private_session", transport, query, "refused")
    assert send.call_count == 2
    assert [row["outcome"] for row in _rows(db)] == ["allowed", "allowed", "private_session"]
    with pytest.raises(ValueError, match="call_key"):
        iq.Turn(sid(1), 9, "")


@pytest.mark.parametrize(("session", "code"), [(1, "bad_ask"), (2, "private_session")])
def test_an_unknown_or_removed_server_is_a_bad_ask(db, session, code):
    send, transport = _transport(db)
    for server in (8, 9):
        query = _query("mcp_tools", {"server_id": server})
        _refuses(code, transport, query, str(server), session=session)
    assert [(row["server_id"], row["outcome"]) for row in _rows(db)] == [(8, code), (9, code)]
    send.assert_not_called()


def test_a_failed_notice_write_sends_nothing(db, caplog):
    policy = iq.Policy(iq.Guard(), Mock(side_effect=sqlite3.OperationalError("Example P covenant")))
    send, transport = _transport(db)
    _refuses("not_recorded", transport, _query("web_search", SEARCH), policy=policy)
    assert _rows(db) == _notices(db) == []
    assert not db.in_transaction
    send.assert_not_called()
    (record,) = caplog.records
    assert record.levelname == "ERROR"
    assert "OperationalError" in record.getMessage() and "Example P covenant" not in caplog.text


def test_a_failing_log_handler_never_prints_the_notice_sentence(db, capsys, monkeypatch):
    private_text = "Example Q covenant reset"
    query = _query("web_search", {"query": private_text})

    def notify(conn, turn, sentence):
        raise RuntimeError(f"notice failed for {sentence}")

    logger = logging.getLogger("deploy_workflow.iq.outbound")
    with StringIO() as stream:
        handler = logging.StreamHandler(stream)
    monkeypatch.setattr(logging, "raiseExceptions", True)
    logger.addHandler(handler)
    try:
        policy = iq.Policy(iq.Guard(), notify)
        _refuses("not_recorded", _authorise, db, query, policy=policy, session=2)
    finally:
        logger.removeHandler(handler)
        handler.close()

    stderr = capsys.readouterr().err
    assert _rows(db) == _notices(db) == []
    assert "--- Logging error ---" in stderr
    assert f"Web search: {private_text}" not in stderr
    assert private_text not in stderr


def test_a_notice_writer_that_writes_no_row_never_authorises(db):
    def notify(conn, turn, sentence):
        _notify(conn, iq.Turn(turn.session_id, turn.message_id, "no-such-key"), sentence)

    query = _query("web_search", SEARCH)
    _refuses("not_recorded", _authorise, db, query, policy=iq.Policy(iq.Guard(), notify))
    assert _rows(db) == _notices(db) == []
    assert not db.in_transaction

    saved = _authorise(db, query, policy=iq.Policy(iq.Guard(), _notify))
    assert [(row["id"], row["outcome"]) for row in _rows(db)] == [(saved, "allowed")]
    assert list(map(tuple, _notices(db))) == [(saved, "Web search: Example P covenant")]


def test_outbound_log_is_append_only_and_constrained(db):
    query = _query("web_search", SEARCH)
    _authorise(db, query)
    original = _rows(db)[0]
    insert = """
        INSERT OR REPLACE INTO outbound_log
        (id, session_id, call_key, tool, tool_name, label, query, outcome, notice_kind, shown, at)
        VALUES (:id, :session_id, :call_key, :tool, :tool_name, :label, :query, :outcome,
                :notice_kind, :shown, :at)
    """
    new = {**original, "id": 2, "call_key": "new"}
    for changed in (
        {**original, "call_key": "new"},
        {**original, "id": 2},
        {**new, "tool": "x"},
        *({**new, "outcome": code} for code in ("ok", "no_session", "replayed", "not_recorded")),
    ):
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute(insert, changed)
        assert _rows(db) == [original]
    for sql in ("UPDATE outbound_log SET query = ''", "DELETE FROM outbound_log"):
        with pytest.raises(sqlite3.IntegrityError), db:
            db.execute(sql)
        assert _rows(db) == [original]
    db.execute("BEGIN")
    with pytest.raises(ValueError):
        _authorise(db, query, "new")
    assert db.in_transaction
    assert _rows(db) == [original]
    db.rollback()
    assert "UPDATE " not in getsource(iq) and "DELETE " not in getsource(iq)


def test_oversized_query_notices_use_the_stored_marker(db):
    for key, query, marker, sentence in (
        (
            "web",
            _query("web_search", {"query": "a" * 999999}),
            "<oversized> 999999",
            "Web search: <oversized> 999999",
        ),
        (
            "mcp",
            _query("mcp_call", {**MCP, "arguments": {"q": "x" * 50000}}),
            "<oversized> 50036",
            "Outside tool call, server 7: <oversized> 50036",
        ),
    ):
        _refuses("bad_ask", _authorise, db, query, key)
        row = _rows(db)[-1]
        actual = _notices(db)[-1][1]
        assert row["query"] == marker
        assert iq.shown(query) == row["shown"] == actual == sentence
        assert len(row["shown"]) < 100 and len(actual) < 100


def test_a_notice_writer_that_commits_never_authorises_a_send(db, caplog):
    def notify(conn, turn, sentence):
        conn.commit()

    send, transport = _transport(db)
    query = _query("web_search", SEARCH)
    _refuses("not_recorded", transport, query, policy=iq.Policy(iq.Guard(), notify))
    _refuses("replayed", transport, query)
    send.assert_not_called()
    assert not db.in_transaction
    assert len(_rows(db)) == 1
    (record,) = caplog.records
    assert record.levelname == "ERROR" and record.getMessage().startswith("notify: RuntimeError")
    assert "Example P covenant" not in record.getMessage()


@pytest.mark.parametrize("end", ["rollback", "commit"])
@pytest.mark.parametrize("restart", [False, True])
def test_notice_writer_must_leave_the_authorising_transaction_open(db, db_path, end, restart):
    def notify(conn, turn, sentence):
        if restart:
            conn.execute(end.upper())
            conn.execute("BEGIN")
        elif end == "rollback":
            conn.rollback()
        else:
            conn.commit()
        _notify(conn, turn, sentence)

    query = _query("web_search", SEARCH)
    policy = iq.Policy(iq.Guard(), notify)
    _refuses("not_recorded", _authorise, db, query, "w", policy=policy)
    assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT * FROM outbound_notice").fetchall() == []
        logged = reader.execute("SELECT call_key, outcome FROM outbound_log").fetchall()
    if end == "rollback":
        assert logged == []
        assert _authorise(db, query, "w") == 1
    else:
        assert logged == [("w", "allowed")]
        _refuses("replayed", _authorise, db, query, "w")
    assert not db.in_transaction


def test_notice_writer_cannot_recreate_the_authorising_savepoint(db, db_path):
    db.execute("CREATE TABLE notify_events (sentence TEXT NOT NULL)")

    def notify(conn, turn, sentence):
        conn.execute("ROLLBACK")
        conn.execute("SAVEPOINT iq_notify")
        conn.execute("INSERT INTO notify_events VALUES (?)", (sentence,))

    policy = iq.Policy(iq.Guard(), notify)
    _refuses("not_recorded", _authorise, db, _query("web_search", SEARCH), policy=policy)
    assert not db.in_transaction
    with closing(sqlite3.connect(db_path)) as reader:
        assert reader.execute("SELECT * FROM notify_events").fetchall() == []
        assert reader.execute("SELECT * FROM outbound_log").fetchall() == []


@pytest.mark.parametrize("query", list(_invalid_queries()))
def test_hand_built_query_refusal_is_committed(db, query):
    with pytest.raises(iq.OutboundRefused) as exc:
        _authorise(db, query)
    (row,) = _rows(db)
    assert row["outcome"] == exc.value.code != "not_recorded"
    assert not db.in_transaction


@pytest.mark.parametrize("query", list(_invalid_mcp_server_queries()))
def test_invalid_mcp_server_id_records_a_fixed_notice(db, query):
    _refuses("bad_ask", _authorise, db, query)
    (row,) = _rows(db)
    assert (row["server_id"], row["outcome"], row["notice_kind"], row["shown"]) == (
        None,
        "bad_ask",
        "malformed",
        MALFORMED,
    )
    assert _notices(db)[0][1] == MALFORMED
    assert not db.in_transaction


def test_non_string_query_text_records_a_fixed_notice(db):
    query = iq.Query("web_search", "web_search", 5, None, None)
    _refuses("bad_ask", _authorise, db, query)
    (row,) = _rows(db)
    assert (row["query"], row["outcome"], row["shown"]) == (UNENCODABLE, "bad_ask", MALFORMED)
    assert not db.in_transaction


def test_no_query_text_in_errors_or_log_records(db, caplog):
    caplog.set_level(logging.DEBUG)
    secret = "Example Q covenant"
    query = _query("web_search", {"query": secret})
    guard = iq.Guard(private_names=("Example Q",))
    safe = _query("web_search", SEARCH)
    _authorise(db, safe, "first")

    def notify(conn, turn, sentence):
        error = RuntimeError if turn.call_key == "callback" else sqlite3.OperationalError
        raise error(f"notice failed for {sentence}")

    cases = (
        (1, query, "leak:blocked_private_name", "leak", None),
        (2, query, "private_session", "private", None),
        (3, query, "no_session", "missing", None),
        (1, iq.sec_query({**SEC, "note": secret}), "free_text", "sec", None),
        (1, _query("web_search", {"extra": secret}), "bad_ask", "shape", None),
        (1, iq.unknown_query("browser", {"text": secret}), "unknown_tool", "unknown", None),
        (1, query, "replayed", "first", None),
        (1, safe, "not_recorded", "callback", notify),
        (1, safe, "not_recorded", "sqlite", notify),
    )
    for session, payload, code, key, writer in cases:
        with pytest.raises(iq.OutboundRefused) as exc:
            _authorise(db, payload, key, policy=iq.Policy(guard, writer), session=session)
        assert (exc.value.code, str(exc.value), exc.value.args) == (code, code, (code,))
        assert exc.value.__cause__ is exc.value.__context__ is None
    assert secret not in caplog.text and "Example Q" not in caplog.text
    assert "Example P covenant" not in caplog.text
    assert {record.levelname for record in caplog.records} == {"ERROR", "WARNING"}
