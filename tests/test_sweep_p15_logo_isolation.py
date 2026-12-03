"""A malformed image address declared by a feed is that source's failure note, not a failed pass.

Oracle (hand-written): spec 2026-11-25-signal-issuers-filings-market ## 11, "each icon ... retried
no sooner than a day after a failure"; logos.fetch_one's contract, "one source's fault never
stops the others". No network: the fetch function is a fake."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow.signal import logos, store
from deploy_workflow.signal.fetch import Fetched

NOW = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    + (16).to_bytes(4, "big")
    + (16).to_bytes(4, "big")
    + b"\x08\x06\x00\x00\x00"
    + b"\x00" * 30
)


def _two_sources(tmp_path: Path) -> tuple[sqlite3.Connection, int, int]:
    db = store.open_db(tmp_path)
    ids = []
    for name, host in (("Bad feed", "bad"), ("Good feed", "good")):
        sid = store.propose_source(db, name, "news", f"https://{host}.example/feed", "Mara L")
        store.set_source_state(db, sid, "approved")
        ids.append(sid)
    logos.note_declared(db, ids[0], "https://[::1")
    return db, ids[0], ids[1]


def test_malformed_declared_address_is_a_note_and_the_pass_goes_on(tmp_path: Path) -> None:
    db, bad, good = _two_sources(tmp_path)
    asked: list[str] = []

    def fake(url: str) -> Fetched:
        asked.append(url)
        return Fetched(PNG, None, None)

    outcomes = logos.run_due(db, NOW, fake)

    assert [(o.source_id, o.ok) for o in outcomes] == [(bad, False), (good, True)]
    assert asked == ["https://good.example/favicon.ico"]  # the bad address is never fetched
    assert logos.delivered_bytes(db, good) is not None
    row = db.execute(
        "SELECT fetched_at, note FROM source_logos WHERE source_id=?", (bad,)
    ).fetchone()
    assert row["fetched_at"] is not None and row["note"]
    # retried no sooner than a day after the failure
    later = logos.run_due(db, NOW + timedelta(hours=23), lambda _u: Fetched(PNG, None, None))
    assert later == []


def test_refresh_of_the_malformed_source_reports_a_failed_fetch(tmp_path: Path) -> None:
    db, bad, _good = _two_sources(tmp_path)
    outcome = logos.refresh(db, bad, NOW, lambda _u: Fetched(PNG, None, None))
    assert outcome.ok is False and outcome.note
