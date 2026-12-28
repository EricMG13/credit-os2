"""SIGNAL-Q-024: a source removed while its fetch is in flight must not abort the pass."""

import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_signal_feeds import RSS

from deploy_workflow.signal.fetch import Fetched
from deploy_workflow.signal.ingest import run_due
from deploy_workflow.signal.store import (
    get_meta,
    last_check,
    open_db,
    propose_source,
    remove_source,
    set_source_state,
)

NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)


def test_source_removed_mid_fetch_is_skipped_and_the_pass_completes(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db = open_db(tmp_path)
    owner = open_db(tmp_path)
    a = propose_source(db, "A", "news", "https://a.example/f", "x")
    set_source_state(db, a, "approved")
    b = propose_source(db, "B", "news", "https://b.example/f", "x")
    set_source_state(db, b, "approved")

    def fetch(url: str, _etag: str | None, _modified: str | None, /, **_: object) -> Fetched:
        if "a.example" in url:
            remove_source(owner, a, with_stories=False)
        return Fetched(RSS, None, None)

    with caplog.at_level(logging.WARNING):
        results = run_due(db, NOW, fetch)

    assert [(sid, ok) for sid, ok, _ in results] == [(b, True)]
    assert last_check(db, b) is not None
    assert get_meta(db, "last_pass_at") is not None
    warnings = [
        r for r in caplog.records if r.levelno == logging.WARNING and "removed" in r.message
    ]
    assert len(warnings) == 1
    assert str(a) in warnings[0].message
