"""Q31 round 2: a 304 to a request that carried no validators must not start keeping some."""

from datetime import UTC, datetime, timedelta

from test_signal_ingest import _big_rss

from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import last_check, open_db, propose_source, set_source_state

NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)
MODIFIED = "Tue, 02 Dec 2026 10:00:00 GMT"


def _story_count(db):
    return db.execute("SELECT COUNT(*) FROM stories").fetchone()[0]


def test_a_304_to_an_unconditional_request_keeps_no_validators_so_the_rest_is_stored(tmp_path):
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.org/f", "x")
    set_source_state(db, sid, "approved")
    body = _big_rss(501)

    run_due(db, NOW, lambda u, e, m: Fetched(body, None, None))
    assert _story_count(db) == 500
    check = last_check(db, sid)
    assert (check["etag"], check["modified"]) == (None, None)

    run_due(db, NOW + timedelta(minutes=10), lambda u, e, m: Fetched(None, '"v1"', MODIFIED))
    check = last_check(db, sid)
    assert (check["etag"], check["modified"]) == (None, None)

    calls = []

    def third(url, etag, modified):
        calls.append((etag, modified))
        return Fetched(body, None, None)

    run_due(db, NOW + timedelta(minutes=20), third)
    assert calls == [(None, None)]
    assert _story_count(db) == 501


def test_a_304_to_a_conditional_request_stores_its_fresh_validators(tmp_path):
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.org/f", "x")
    set_source_state(db, sid, "approved")
    run_due(db, NOW, lambda u, e, m: Fetched(_big_rss(2), '"old"', None))
    seen = []

    def answer(url, etag, modified):
        seen.append(etag)
        return Fetched(None, '"new"', None)

    run_due(db, NOW + timedelta(minutes=10), answer)
    assert seen == ['"old"']
    assert last_check(db, sid)["etag"] == '"new"'
