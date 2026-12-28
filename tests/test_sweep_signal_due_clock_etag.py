"""SIGNAL-Q-004: after the clock is corrected, a fetch is sent the corrected check's etag."""

from datetime import UTC, datetime
from pathlib import Path

from test_signal_feeds import RSS

from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import open_db, propose_source, set_source_state


def test_a_fetch_after_the_clock_was_corrected_sends_the_corrected_checks_etag(
    tmp_path: Path,
) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, sid, "approved")
    sent: list[tuple[str | None, str | None]] = []
    tags = iter(["future", "now", "later"])

    def fetch(_url: str, etag: str | None, modified: str | None, /, **_: object) -> Fetched:
        sent.append((etag, modified))
        tag = next(tags)
        return Fetched(RSS, tag, f"m-{tag}")

    run_due(db, datetime(2027, 6, 1, tzinfo=UTC), fetch)  # the clock ran ahead: "future"
    run_due(db, datetime(2026, 12, 19, tzinfo=UTC), fetch)  # corrected: "now"
    run_due(db, datetime(2026, 12, 19, 0, 11, tzinfo=UTC), fetch)  # MIN_INTERVAL has passed
    assert len(sent) == 3
    assert sent[2] == ("now", "m-now")
