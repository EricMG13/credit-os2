"""Frozen outbound check examples for IQ slice 1b."""

from dataclasses import fields, replace
from inspect import signature

import pytest

from deploy_workflow.iq import outbound as iq

SEC = {"cik": "320193", "accession": "0000320193-25-000010", "document": "example-10k.htm"}
SEC_JSON = '{"accession":"0000320193-25-000010","cik":"320193","document":"example-10k.htm"}'
SEC_SENTENCE = (
    "SEC filing fetch: filer 320193, filing 0000320193-25-000010, document example-10k.htm"
)
SEARCH = {"query": "Example P covenant"}
MCP = {"server_id": 7, "tool": "find", "arguments": {"q": "Example P"}}
MCP_JSON = '{"arguments":{"q":"Example P"},"tool":"find"}'
MCP_SENTENCE = 'Outside tool call, server 7: {"arguments":{"q":"Example P"},"tool":"find"}'
MALFORMED = "A tool call was refused: its arguments were not in the expected form."
UNKNOWN = "A tool call was refused: the tool is not one this chat offers."


def _query(name, arguments):
    query = iq.query_of(name, arguments)
    assert query is not None
    return query


def _refuses(code, fn, *args, **kwargs):
    with pytest.raises(iq.OutboundRefused) as exc:
        fn(*args, **kwargs)
    assert (exc.value.code, str(exc.value), exc.value.args) == (code, code, (code,))


@pytest.mark.parametrize("tool", ["web_search", "mcp"])
@pytest.mark.parametrize("value", ["Example P covenant", "", "desk@example.test"])
def test_1b_1_private_session_refuses_web_search_and_mcp(tool, value):
    query = iq.Query(tool, tool, value, None, 7 if tool == "mcp" else None)
    _refuses("private_session", iq.check, "private", query, iq.Guard())


def test_1b_2_sec_fetch_is_the_structured_ask_only():
    ask = iq.sec_ask(**SEC)
    assert [field.name for field in fields(ask)] == ["cik", "accession", "document"]
    query = iq.Query("sec_fetch", "sec_fetch", None, ask, None)
    iq.check("public", query, iq.Guard())
    _refuses("private_session", iq.check, "private", query, iq.Guard())
    _refuses("free_text", iq.check, "public", replace(query, text="anything"), iq.Guard())
    _refuses("bad_ask", iq.check, "public", replace(query, sec=None), iq.Guard())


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
def test_check_refuses_mcp_leaks_in_escaped_text(value, reason):
    guard = iq.Guard(private_names=("Example Q",))
    variants = (
        {**MCP, "arguments": {"q": [value]}},
        {**MCP, "arguments": {"q": [{value: "nested"}]}},
        {**MCP, "tool": value},
    )
    for args in variants:
        code = f"leak:{reason}"
        _refuses(code, iq.check, "public", _query("mcp_call", args), guard)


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
    assert _query("sec_fetch", SEC) == iq.sec_query(SEC)
    assert iq.sec_query({**SEC, "note": "Example P"}).text == SEC_JSON[:-1] + ',"note":"Example P"}'
    assert iq.sec_query([]).malformed


def test_the_guard_is_required():
    with pytest.raises(TypeError):
        iq.Policy(notify=None)
    assert signature(iq.check).parameters["guard"].default is signature(iq.check).empty
    iq.check("public", _query("web_search", SEARCH), iq.Guard())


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


@pytest.mark.parametrize("label", ["Private", "", None, 1])
def test_only_the_public_label_allows_outbound_text(label):
    _refuses("private_session", iq.check, label, _query("web_search", SEARCH), iq.Guard())


@pytest.mark.parametrize(
    ("query", "sentence"),
    [
        (
            _query("web_search", {"query": "a" * 999999}),
            "Web search: <oversized> 999999",
        ),
        (
            _query("mcp_call", {**MCP, "arguments": {"q": "x" * 50000}}),
            "Outside tool call, server 7: <oversized> 50036",
        ),
    ],
)
def test_shown_uses_the_oversized_marker(query, sentence):
    assert iq.shown(query) == sentence
    assert len(sentence) < 100


def _invalid_queries():
    bases = (
        _query("web_search", SEARCH),
        _query("mcp_tools", {"server_id": 7}),
        _query("mcp_call", MCP),
        iq.sec_query(SEC),
        iq.unknown_query("other", {}),
    )
    for query in bases:
        for field in ("tool", "name", "text", "sec", "server_id"):
            for value in (5, b"x", ["x"], object()):
                if query.tool == "mcp" and field == "server_id" and value == 5:
                    continue
                yield replace(query, **{field: value})
    yield from _invalid_mcp_server_queries()


def _invalid_mcp_server_queries():
    for query in (_query("mcp_tools", {"server_id": 7}), _query("mcp_call", MCP)):
        for value in ("\ud800", "Example Q holdings", True, 2**63, 1.5):
            yield replace(query, server_id=value)


@pytest.mark.parametrize("query", list(_invalid_queries()))
def test_hand_built_query_check_and_notice_are_total(query):
    assert isinstance(iq.shown(query), str)
    with pytest.raises(iq.OutboundRefused):
        iq.check("public", query, iq.Guard())


@pytest.mark.parametrize("query", list(_invalid_mcp_server_queries()))
def test_invalid_mcp_server_id_has_a_fixed_refusal_and_notice(query):
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())
    assert iq.notice_kind(query) == "malformed"
    assert iq.shown(query) == MALFORMED


@pytest.mark.parametrize(
    ("query", "sentence"),
    [
        (iq.Query("web_search", "web_search", 5, None, None), MALFORMED),
        (iq.Query("sec_fetch", "sec_fetch", 5, None, None), MALFORMED),
        (iq.Query("sec_fetch", "sec_fetch", None, 5, None), MALFORMED),
        (iq.Query("unknown", 5, None, None, None), UNKNOWN),
    ],
)
def test_invalid_query_fields_have_fixed_refusals_and_notices(query, sentence):
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())
    assert iq.shown(query) == sentence


@pytest.mark.parametrize("name", ["mcp_tools", "other"])
def test_mcp_call_checks_its_decoded_text_regardless_of_name(name):
    text = r'{"arguments":{"q":"Example\nQ"},"tool":"find"}'
    query = iq.Query("mcp", name, text, None, 7)
    guard = iq.Guard(private_names=("Example Q",))
    _refuses("leak:blocked_private_name", iq.check, "public", query, guard)


def test_mcp_call_rejects_extra_top_level_fields():
    text = '{"arguments":{},"note":"Example P","tool":"find"}'
    query = iq.Query("mcp", "mcp_call", text, None, 7)
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())


def test_mcp_call_walks_deep_decoded_arguments():
    depth = 3000
    text = '{"arguments":{"q":' + "[" * depth + '"x"' + "]" * depth + '},"tool":"find"}'
    query = iq.Query("mcp", "mcp_call", text, None, 7)
    iq.check("public", query, iq.Guard())


def test_mcp_call_refuses_decoder_recursion_error(monkeypatch):
    def cannot_decode(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr(iq.json, "loads", cannot_decode)
    depth = 3000
    text = '{"arguments":{"q":' + "[" * depth + '"x"' + "]" * depth + '},"tool":"find"}'
    query = iq.Query("mcp", "mcp_call", text, None, 7)
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())


def test_mcp_call_refuses_duplicate_argument_keys():
    text = r'{"arguments":{"q":"Example\nQ","q":"x"},"tool":"find"}'
    query = iq.Query("mcp", "mcp_call", text, None, 7)
    guard = iq.Guard(private_names=("Example Q",))
    _refuses("bad_ask", iq.check, "public", query, guard)


@pytest.mark.parametrize(
    ("server_id", "text"),
    [
        (True, '{"server_id":true}'),
        (2**63, '{"server_id":9223372036854775808}'),
        (-(2**63) - 1, '{"server_id":-9223372036854775809}'),
    ],
)
def test_mcp_server_id_outside_integer_domain_is_malformed(server_id, text):
    query = _query("mcp_tools", {"server_id": server_id})
    assert query.malformed and query.text == text
    _refuses("bad_ask", iq.check, "public", query, iq.Guard())


@pytest.mark.parametrize("server_id", [-(2**63 - 1), 2**63 - 1])
def test_mcp_server_id_within_integer_domain_is_accepted(server_id):
    query = _query("mcp_tools", {"server_id": server_id})
    assert not query.malformed and query.server_id == server_id
    iq.check("public", query, iq.Guard())
