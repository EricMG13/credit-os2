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
