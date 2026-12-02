"""Q35: a bare `*` (the If-None-Match wildcard, not an entity tag) is never kept as an ETag."""

import pytest
from test_signal_fetch import Reply, Wire, run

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
