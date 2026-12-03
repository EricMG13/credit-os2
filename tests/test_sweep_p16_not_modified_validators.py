"""Q31: a 304 that carries fresh validators replaces the ones sent (as fetch._answer does)."""

from datetime import UTC, datetime, timedelta

import pytest
from test_signal_feeds import RSS

from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import last_check, open_db, propose_source, set_source_state

NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)
OLD_ETAG = '"old"'
OLD_MODIFIED = "Mon, 01 Dec 2026 10:00:00 GMT"
NEW_ETAG = '"new"'
NEW_MODIFIED = "Tue, 02 Dec 2026 10:00:00 GMT"


@pytest.fixture
def db(tmp_path):
    conn = open_db(tmp_path)
    sid = propose_source(conn, "A", "news", "https://a.org/f", "x")
    set_source_state(conn, sid, "approved")
    run_due(conn, NOW, lambda u, e, m: Fetched(RSS, OLD_ETAG, OLD_MODIFIED))
    return conn


def _after_304(db, etag, modified):
    out = run_due(db, NOW + timedelta(hours=1), lambda u, e, m: Fetched(None, etag, modified))
    assert out == [(1, True, "not modified")]
    check = last_check(db, 1)
    return check["etag"], check["modified"]


def test_both_fresh_validators_replace_the_old(db):
    assert _after_304(db, NEW_ETAG, NEW_MODIFIED) == (NEW_ETAG, NEW_MODIFIED)


def test_no_validators_in_the_304_keeps_the_previous(db):
    assert _after_304(db, None, None) == (OLD_ETAG, OLD_MODIFIED)


def test_only_a_fresh_etag_replaces_the_etag(db):
    assert _after_304(db, NEW_ETAG, None) == (NEW_ETAG, OLD_MODIFIED)
