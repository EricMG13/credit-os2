"""Q33: one definition of the 200-character error-text bound (texts.short_error)."""

from __future__ import annotations

import pytest

from deploy_workflow.signal import feeds, fetch, texts


def test_short_error_collapses_whitespace() -> None:
    assert texts.short_error("a  b\n c") == "a b c"


def test_short_error_bound() -> None:
    assert texts.ERROR_TEXT_LIMIT == 200
    assert len(texts.short_error("x" * 500)) == 200


def test_no_private_copies() -> None:
    for module in (fetch, feeds):
        assert not hasattr(module, "_short")
        assert not hasattr(module, "_ERROR_TEXT_LIMIT")


def test_fetch_refused_text_bounded() -> None:
    assert len(str(fetch.FetchRefused("y" * 500))) == 200


def test_feed_encoding_error_bounded() -> None:
    body = ('<?xml version="1.0" encoding="' + "a" * 5000 + '"?><rss/>').encode()
    with pytest.raises(feeds.FeedError) as caught:
        feeds.parse(body)
    assert "a" * 201 not in str(caught.value)
