"""Q35: a bare `*` (the If-None-Match wildcard, not an entity tag) is never kept as an ETag."""

from datetime import UTC, datetime, timedelta

import pytest
from test_signal_fetch import Reply, Wire, run
from test_signal_ingest import _big_rss

from deploy_workflow.signal.fetch import Fetched, FetchRefused
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import last_check, open_db, propose_source, set_source_state

STAR_FORMS = ["*", " * ", "W/*"]


@pytest.mark.parametrize("star", STAR_FORMS)
def test_a_200_with_a_star_etag_stores_no_etag(star):
    got = run(Wire(Reply(200, b"<rss/>", {"ETag": star})))
    assert got.body == b"<rss/>"
    assert got.etag is None


@pytest.mark.parametrize("star", STAR_FORMS)
def test_a_304_with_a_star_etag_keeps_the_tag_that_was_sent(star):
    wire = Wire(Reply(304, headers={"ETag": star}))
    got = run(wire, etag='"a"')
    assert got.body is None
    assert got.etag == '"a"'
    assert wire.requests[0][1]["If-None-Match"] == '"a"'


def test_a_normal_etag_still_passes_through():
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": '"b"'}))).etag == '"b"'
    assert run(Wire(Reply(304, headers={"ETag": '"b"'})), etag='"a"').etag == '"b"'


def test_a_256_character_unquoted_etag_still_passes_through():
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": "E" * 256}))).etag == "E" * 256


@pytest.mark.parametrize("star", STAR_FORMS)
def test_a_stored_star_etag_is_not_sent(star):
    wire = Wire(Reply(200, b"<rss/>"))
    got = run(wire, etag=star)
    assert "If-None-Match" not in wire.requests[0][1]
    assert got.etag is None


def test_a_stored_etag_and_modified_are_still_sent():
    wire = Wire(Reply(304))
    got = run(wire, etag='"a"', modified="Sat, 14 Nov 2026 09:00:00 GMT")
    headers = wire.requests[0][1]
    assert headers["If-None-Match"] == '"a"'
    assert headers["If-Modified-Since"] == "Sat, 14 Nov 2026 09:00:00 GMT"
    assert got.etag == '"a"'


def test_a_stored_star_does_not_change_the_stored_modified():
    wire = Wire(Reply(304))
    got = run(wire, etag="*", modified="Sat, 14 Nov 2026 09:00:00 GMT")
    assert "If-None-Match" not in wire.requests[0][1]
    assert wire.requests[0][1]["If-Modified-Since"] == "Sat, 14 Nov 2026 09:00:00 GMT"
    assert got.modified == "Sat, 14 Nov 2026 09:00:00 GMT"


# --- round 2 ---------------------------------------------------------------------------------

NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)
M = "Tue, 02 Dec 2026 10:00:00 GMT"
WILDCARDS = ["**", "*abc", "*, *", '"a", *', '*, "a"']


def _seeded(tmp_path, etag, modified):
    """A source whose last check holds the stored pair (a small feed: no validators dropped)."""
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.org/f", "x")
    set_source_state(db, sid, "approved")
    run_due(db, NOW, lambda u, e, m: Fetched(_big_rss(2), etag, modified))
    check = last_check(db, sid)
    assert (check["etag"], check["modified"]) == (etag, modified)
    return db, sid


def _second(db, sid, answer):
    sent = []

    def fake(url, etag, modified):
        sent.append((etag, modified))
        return answer

    run_due(db, NOW + timedelta(minutes=10), fake)
    check = last_check(db, sid)
    return sent, (check["etag"], check["modified"])


def test_a_stored_star_alone_is_an_unconditional_request_and_a_304_keeps_none(tmp_path):
    db, sid = _seeded(tmp_path, "*", None)
    sent, stored = _second(db, sid, Fetched(None, '"x"', None))
    assert sent == [(None, None)]
    assert stored == (None, None)


def test_a_stored_star_with_a_modified_keeps_the_modified_only(tmp_path):
    db, sid = _seeded(tmp_path, "*", M)
    sent, stored = _second(db, sid, Fetched(None, None, None))
    assert sent == [(None, M)]
    assert stored == (None, M)


def test_a_stored_normal_etag_behaves_as_before(tmp_path):
    db, sid = _seeded(tmp_path, '"a"', None)
    sent, stored = _second(db, sid, Fetched(None, None, None))
    assert sent == [('"a"', None)]
    assert stored == ('"a"', None)


@pytest.mark.parametrize("wild", WILDCARDS)
def test_a_wildcard_in_any_part_of_an_etag_is_not_stored_from_a_200(wild):
    got = run(Wire(Reply(200, b"<rss/>", {"ETag": wild})))
    assert got.etag is None


@pytest.mark.parametrize("wild", WILDCARDS)
def test_a_stored_wildcard_in_any_part_is_not_sent(wild):
    wire = Wire(Reply(200, b"<rss/>"))
    run(wire, etag=wild)
    assert "If-None-Match" not in wire.requests[0][1]


@pytest.mark.parametrize("tag", ['"*"', '"a, b"', '"a"', 'W/"a"'])
def test_quoted_and_ordinary_tags_are_still_kept(tag):
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": tag}))).etag == tag
    wire = Wire(Reply(304))
    assert run(wire, etag=tag).etag == tag
    assert wire.requests[0][1]["If-None-Match"] == tag


# --- Q36: list members are split outside double quotes ---------------------------------------

COMMA_STAR_TAGS = ['"a,*b"', 'W/"x,*y"', '"a, *b", "c"']
ALL_WILDCARDS = ["*", " * ", "W/*", *WILDCARDS]


@pytest.mark.parametrize("tag", COMMA_STAR_TAGS)
def test_a_star_after_a_comma_inside_quotes_is_a_tag_and_is_kept_and_sent(tag):
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": tag}))).etag == tag
    wire = Wire(Reply(304))
    assert run(wire, etag=tag).etag == tag
    assert wire.requests[0][1]["If-None-Match"] == tag


@pytest.mark.parametrize("wild", ALL_WILDCARDS)
def test_every_wildcard_is_still_refused_on_receive_and_on_send(wild):
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": wild}))).etag is None
    wire = Wire(Reply(200, b"<rss/>"))
    run(wire, etag=wild)
    assert "If-None-Match" not in wire.requests[0][1]


def test_an_unbalanced_quote_makes_the_rest_one_member():
    # the rest after the open quote is one member: it starts with a quote, so it is not a wildcard
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": '"a, *'}))).etag == '"a, *'
    # a wildcard member before the open quote is still found
    assert run(Wire(Reply(200, b"<rss/>", {"ETag": '*, "a'}))).etag is None


def test_a_refused_fetch_records_the_pair_that_was_sent_not_the_stored_star(tmp_path):
    db, sid = _seeded(tmp_path, "*", M)

    def refuse(url, etag, modified):
        raise FetchRefused("refused for the test")

    run_due(db, NOW + timedelta(minutes=10), refuse)
    check = last_check(db, sid)
    assert check["ok"] == 0
    assert (check["etag"], check["modified"]) == (None, M)
