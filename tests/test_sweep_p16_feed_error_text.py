from datetime import UTC, datetime

import pytest

from deploy_workflow.signal import feeds
from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import open_db, propose_source, set_source_state

PREFIX = "feed uses an unsupported text encoding ("


def body(name):
    return f'<?xml version="1.0" encoding="{name}"?><rss/>'.encode()


def test_long_encoding_name_is_bounded_in_error_text():
    with pytest.raises(feeds.FeedError) as caught:
        feeds.parse(body("a" * 5000))
    text = str(caught.value)
    assert text.startswith(PREFIX)
    assert len(text) <= 260
    assert "a" * 300 not in text


def test_short_encoding_name_is_kept_in_error_text():
    with pytest.raises(feeds.FeedError) as caught:
        feeds.parse(body("x-nope"))
    assert "x-nope" in str(caught.value)


def test_stored_check_reason_is_bounded_end_to_end(tmp_path):
    db = open_db(tmp_path)
    sid = propose_source(db, "Hostile", "news", "https://h.example.com/feed", "owner")
    set_source_state(db, sid, "approved")
    payload = body("a" * 5000)
    run_due(db, datetime(2026, 11, 13, 9, tzinfo=UTC), lambda *a, **k: Fetched(payload, None, None))
    reasons = [r["reason"] for r in db.execute("SELECT reason FROM source_checks")]
    assert reasons
    assert all(len(r) <= 260 for r in reasons)
