"""SIGNAL-Q-004: a check dated in the future (the clock was briefly wrong) must not stall."""

from datetime import UTC, datetime
from pathlib import Path

from test_signal_feeds import RSS

from deploy_workflow.signal import ai_tries
from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import open_db, propose_source, set_source_state


def test_a_source_checked_under_a_clock_that_ran_ahead_is_due_again(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    calls: list[str] = []

    def fetch(url: str, _etag: str | None, _modified: str | None, /, **_: object) -> Fetched:
        calls.append(url)
        return Fetched(RSS, None, None)

    run_due(db, datetime(2027, 6, 1, tzinfo=UTC), fetch)  # the clock ran ahead
    run_due(db, datetime(2026, 12, 19, tzinfo=UTC), fetch)  # and was corrected a day later
    assert len(calls) == 2


def test_an_ai_claim_stamped_in_the_future_does_not_hold_a_story(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    run_due(db, datetime(2026, 12, 18, tzinfo=UTC), lambda *_a, **_k: Fetched(RSS, None, None))
    ids = [int(r["id"]) for r in db.execute("SELECT id FROM stories")]
    assert ids
    ahead = datetime(2027, 6, 1, tzinfo=UTC)
    assert ai_tries.claim(db, ids, ahead) == ids
    corrected = datetime(2026, 12, 19, tzinfo=UTC)
    assert ai_tries.claim(db, ids, corrected) == ids
