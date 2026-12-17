"""Frozen outbound authorisation examples for IQ slice 1b."""

import json
import logging
import sqlite3
from contextlib import closing
from dataclasses import fields, replace
from datetime import UTC, datetime
from inspect import getsource, signature
from unittest.mock import Mock

import pytest
from iq_1b_fixtures import iq_db

from deploy_workflow.iq import outbound as iq

NOW = datetime(2026, 3, 2, 12, tzinfo=UTC)
AT = "2026-03-02T12:00:00+00:00"
SEC = {"cik": "320193", "accession": "0000320193-25-000010", "document": "example-10k.htm"}
SEC_JSON = '{"accession":"0000320193-25-000010","cik":"320193","document":"example-10k.htm"}'
SEC_SENTENCE = (
    "SEC filing fetch: filer 320193, filing 0000320193-25-000010, document example-10k.htm"
)
SEARCH = {"query": "Example P covenant"}
MCP = {"server_id": 7, "tool": "find", "arguments": {"q": "Example P"}}
MCP_JSON = '{"arguments":{"q":"Example P"},"tool":"find"}'
MCP_SENTENCE = 'Outside tool call, server 7: {"arguments":{"q":"Example P"},"tool":"find"}'
UNENCODABLE = "[arguments could not be stored]"
MALFORMED = "A tool call was refused: its arguments were not in the expected form."
UNKNOWN = "A tool call was refused: the tool is not one this chat offers."
POLICY = iq.Policy(iq.Guard(), None)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "iq.db"


@pytest.fixture
def db(db_path):
    with iq_db(db_path) as conn:
        with conn:
            conn.executemany(
                "INSERT INTO sessions (id, owner_id, label, model, rev, state) "
                "VALUES (?, 1, ?, 'example', 1, 'open')",
                [(1, "public"), (2, "private")],
            )
            conn.executemany(
                "INSERT INTO mcp_servers "
                "(id, name, url, host, label, state, rev, approved_by, approved_at) "
                "VALUES (?, ?, 'https://mcp.example.test', "
                "'mcp.example.test', 'public', ?, 1, 1, ?)",
                [(7, "Example P", "approved", AT), (8, "Example Q", "removed", AT)],
            )
        yield conn


def _query(name, arguments):
    assert (query := iq.query_of(name, arguments)) is not None
    return query


def _authorise(db, query, key="call", *, policy=POLICY, session=1):
    return iq.authorise(db, iq.Turn(session, 9, key), query, now=NOW, policy=policy)


def _refuses(code, fn, *args, **kwargs):
    with pytest.raises(iq.OutboundRefused) as exc:
        fn(*args, **kwargs)
    assert (exc.value.code, str(exc.value), exc.value.args) == (code, code, (code,))


def _rows(db):
    return [dict(row) for row in db.execute("SELECT * FROM outbound_log ORDER BY id")]


def _notices(db):
    return list(db.execute("SELECT outbound_log_id, sentence FROM outbound_notice ORDER BY id"))


def _transport(db):
    send = Mock()

    def transport(query, key="call", **kwargs):
        send(_authorise(db, query, key, **kwargs))

    return send, transport


@pytest.mark.parametrize("tool", ["web_search", "mcp"])
@pytest.mark.parametrize("value", ["Example P covenant", "", "desk@example.test"])
def test_1b_1_private_session_refuses_web_search_and_mcp(tool, value):
    query = iq.Query(tool, tool, value, None, 7 if tool == "mcp" else None)
    _refuses("private_session", iq.check, "private", query, iq.Guard())


@pytest.mark.parametrize("label", ["private", "public"])
def test_1b_2_sec_fetch_is_the_structured_ask_only(label):
    ask = iq.sec_ask(**SEC)
    assert [field.name for field in fields(ask)] == ["cik", "accession", "document"]
    query = iq.Query("sec_fetch", "sec_fetch", None, ask, None)
    iq.check(label, query, iq.Guard())
    _refuses("free_text", iq.check, label, replace(query, text="anything"), iq.Guard())
    _refuses("bad_ask", iq.check, label, replace(query, sec=None), iq.Guard())


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("document", "what is the covenant"),
        ("document", "a/b.htm"),
        ("document", r"..\x"),
        ("document", "a..b"),
        ("document", ""),
        ("document", "a" * 152),
        ("document", "a\x00.htm"),
        ("document", "a\n.htm"),
        ("cik", "12345678901"),
        ("cik", "12a"),
        ("cik", " 12"),
        ("accession", "0000320193-25-10"),
    ],
)
def test_1b_2_free_text_and_paths_are_bad_asks(field, value):
    arguments = {**SEC, field: value}
    _refuses("bad_ask", iq.sec_ask, **arguments)
    query = iq.Query("sec_fetch", "sec_fetch", None, iq.SecAsk(**arguments), None)
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())


def test_public_query_passes_the_leak_guard():
    guard = iq.Guard(private_names=("Example Q",))
    iq.check("public", _query("web_search", SEARCH), guard)
    for value, code in (
        ("desk@example.test", "leak:blocked_email_address"),
        ("Example Q covenant", "leak:blocked_private_name"),
    ):
        _refuses(code, iq.check, "public", _query("web_search", {"query": value}), guard)


def test_bad_shapes_and_unknown_tool():
    query = _query("web_search", SEARCH)
    mcp = _query("mcp_call", MCP)
    for invalid in (
        replace(query, text=None),
        replace(query, text=""),
        replace(query, text="a" * 401),
        replace(query, sec=iq.SecAsk(**SEC)),
        replace(query, server_id=7),
        replace(mcp, server_id=None),
        replace(mcp, text="a" * 16385),
    ):
        _refuses("bad_ask", iq.check, "public", invalid, iq.Guard())
    _refuses("unknown_tool", iq.check, "public", iq.unknown_query("browser", {}), iq.Guard())


def test_query_of_never_raises():
    web = iq.Query("web_search", "web_search", "Example P covenant", None, None)
    mcp_list = iq.Query("mcp", "mcp_tools", "tools/list", None, 7)
    assert _query("web_search", SEARCH) == web
    assert _query("mcp_tools", {"server_id": 7}) == mcp_list
    assert _query("mcp_call", MCP) == iq.Query("mcp", "mcp_call", MCP_JSON, None, 7)
    for name, args, expected in (
        ("web_search", {}, "{}"),
        ("mcp_tools", {"server_id": 7, "extra": True}, '{"extra":true,"server_id":7}'),
        ("mcp_call", {**MCP, "arguments": []}, '{"arguments":[],"server_id":7,"tool":"find"}'),
        ("mcp_call", {**MCP, "arguments": b"not JSON"}, None),
    ):
        query = _query(name, args)
        assert query.malformed and query.text == expected
    assert iq.query_of("find_issuer", {}) is None
    assert iq.query_of("sec_fetch", SEC) is None
    assert iq.sec_query({**SEC, "note": "Example P"}).text == SEC_JSON[:-1] + ',"note":"Example P"}'
    assert iq.sec_query([]).malformed


@pytest.mark.parametrize(("session", "code"), [(1, "bad_ask"), (2, "private_session")])
def test_a_malformed_call_is_a_bad_ask(db, session, code):
    for name, args, raw in (
        ("web_search", {"other": "Example P"}, '{"other":"Example P"}'),
        ("mcp_call", {**MCP, "arguments": b"not JSON"}, UNENCODABLE),
    ):
        _refuses(code, _authorise, db, _query(name, args), name, session=session)
        row = _rows(db)[-1]
        assert (row["query"], row["outcome"], row["shown"]) == (raw, code, MALFORMED)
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
        ("mcp_tools", {"server_id": 2**63}, UNENCODABLE),
        ("mcp_tools", {"server_id": -(2**63) - 1}, UNENCODABLE),
        ("web_search", {"query": "\ud800"}, UNENCODABLE),
        ("web_search", {"query": " Example P"}, " Example P"),
        ("web_search", {"query": "Example P "}, "Example P "),
        *(
            ("mcp_call", {**MCP, "arguments": {"q": bad}}, UNENCODABLE)
            for bad in (float("nan"), float("inf"), {1: "x"}, {"x"}, b"x", "\ud800", _nested_list())
        ),
    ],
    ids=(
        "bool-id large-id small-id surrogate-query left-space right-space "
        "nan infinity int-key set bytes surrogate-mcp nested"
    ).split(),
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


def test_every_exceptional_exit_rolls_back(db):
    query = _query("web_search", SEARCH)

    def notify(db, turn, sentence):
        _notify(db, turn, sentence)
        raise RuntimeError("notice writer failed")

    with pytest.raises(RuntimeError, match="^notice writer failed$"):
        _authorise(db, query, policy=iq.Policy(iq.Guard(), notify))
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


def test_the_guard_is_required():
    with pytest.raises(TypeError):
        iq.Policy(notify=None)
    assert signature(iq.check).parameters["guard"].default is signature(iq.check).empty
    iq.check("public", _query("web_search", SEARCH), iq.Guard())


def test_1b_3_a_query_is_committed_before_authorise_returns(db, db_path):
    def transport(row_id):
        with closing(sqlite3.connect(db_path)) as reader:
            row = reader.execute(
                "SELECT session_id, message_id, call_key, tool, label, query, outcome, at "
                "FROM outbound_log WHERE id = ?",
                (row_id,),
            ).fetchone()
            expected = (1, 9, "call", "web_search", "public", "Example P covenant", "allowed", AT)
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
    turn = iq.Turn(1, 9, "call")
    assert "label" not in {field.name for field in fields(turn)}
    with closing(sqlite3.connect(db_path)) as writer, writer:
        writer.execute("UPDATE sessions SET label = 'private' WHERE id = 1")
    query = _query("web_search", SEARCH)
    _refuses("private_session", iq.authorise, db, turn, query, now=NOW, policy=POLICY)
    assert _rows(db)[0]["label"] == "private"
    _refuses("no_session", _authorise, db, query, "missing", session=31)
    assert len(_rows(db)) == len(_notices(db)) == 1
    (record,) = caplog.records
    assert (record.levelname, record.getMessage()) == ("WARNING", "no_session 31")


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
        iq.Turn(1, 9, "")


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
        *(
            {**new, "outcome": code}
            for code in ("ok", "no_session", "replayed", "not_recorded")
        ),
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


def test_no_query_text_in_errors_or_log_records(db, caplog):
    caplog.set_level(logging.DEBUG)
    secret = "Example Q covenant"
    query = _query("web_search", {"query": secret})
    policy = iq.Policy(iq.Guard(private_names=("Example Q",)), None)
    for session, payload, code in (
        (1, query, "leak:blocked_private_name"), (2, query, "private_session"),
        (3, query, "no_session"),
        (1, iq.sec_query({**SEC, "note": secret}), "free_text"),
        (1, _query("web_search", {"extra": secret}), "bad_ask"),
        (1, iq.unknown_query("browser", {"text": secret}), "unknown_tool"),
    ):
        _refuses(code, _authorise, db, payload, code, policy=policy, session=session)
    assert secret not in caplog.text and "Example Q" not in caplog.text


def test_shown_sentences():
    for query, kind, sentence in (
        (_query("web_search", SEARCH), "web_search", "Web search: Example P covenant"),
        (_query("mcp_tools", {"server_id": 7}), "mcp_list", "Outside tool list, server 7"),
        (_query("mcp_call", MCP), "mcp_call", MCP_SENTENCE),
        (iq.sec_query(SEC), "sec_fetch", SEC_SENTENCE),
        (_query("web_search", {"extra": "Example P"}), "malformed", MALFORMED),
        (iq.unknown_query("browser", {"text": "Example P"}), "unknown_tool", UNKNOWN),
    ):
        assert iq.shown(query) == sentence
        assert iq.notice_kind(query) == kind
