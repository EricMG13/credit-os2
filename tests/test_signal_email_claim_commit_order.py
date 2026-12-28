"""A successful drop import keeps its private claim until SQLite commits."""

from __future__ import annotations

import hashlib
import sqlite3
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from test_signal_email_watch import NOW, _env

from deploy_workflow.signal import email_ingest, email_watch, store
from deploy_workflow.signal.email_ingest import EmailImportOutcome, EmailPayload

MESSAGE_ID = "<ordinary-ordering@ratings.example>"
SUBJECT = "Northbridge Holdings ratings update"


def test_claim_remains_through_successful_import_commit_then_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if sys.platform == "win32":
        pytest.skip("POSIX claim ordering check")

    root = tmp_path / "signal"
    drop = tmp_path / "drop"
    incoming = drop / "incoming"
    domain_dir = incoming / "spglobal.com"
    for directory in (drop, incoming, domain_dir):
        directory.mkdir(mode=0o700)
    source_path = domain_dir / "ordinary.json"
    source_path.write_bytes(
        _env(
            "spglobal.com",
            SUBJECT,
            "Ordinary public rating update for a credit issuer.",
            MESSAGE_ID,
        )
    )
    claim_dir = drop / ".claiming"

    observations: list[tuple[bool, bool]] = []
    original_import = email_ingest.import_email_bytes

    def observe_import(
        db: sqlite3.Connection,
        source_id: int,
        payload: bytes | EmailPayload,
        now: datetime,
        *,
        transport: str = "http",
    ) -> EmailImportOutcome:
        before = tuple(claim_dir.glob("*.claim"))
        outcome = original_import(db, source_id, payload, now, transport=transport)
        after = tuple(claim_dir.glob("*.claim"))
        observations.append((len(before) == 1, len(after) == 1))
        return outcome

    monkeypatch.setattr(email_watch, "import_email_bytes", observe_import)

    with closing(store.open_db(root)) as db:
        source_id = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Analyst")
        outcome = email_watch.watch_drop_dir_once(db, drop, NOW)
        assert outcome == email_watch.WatcherOutcome(True, imported=1)

        msg_sha16 = hashlib.sha256(MESSAGE_ID.encode("utf-8")).hexdigest()[:16]
        expected_key = f"vendor-email://spglobal.com/urn:credit-os:email:{msg_sha16}:0"
        story = db.execute(
            "SELECT source_id, title, link, link_key, published_at, summary, category, "
            "display_only_url, fetch_eligible FROM stories WHERE source_id=?",
            (source_id,),
        ).fetchone()
        assert story is not None
        assert tuple(story) == (
            source_id,
            SUBJECT,
            "",
            expected_key,
            "2026-12-01T11:00:00+00:00",
            "",
            "commentary",
            None,
            0,
        )
        checks = db.execute(
            "SELECT source_id, at, ok, reason, new_stories FROM source_checks WHERE source_id=?",
            (source_id,),
        ).fetchall()
        assert [tuple(row) for row in checks] == [
            (source_id, "2026-12-01T12:00:00+00:00", 1, "1 new (imported)", 1)
        ]
        audits = db.execute(
            "SELECT source_id, at, transport, reason_code, count "
            "FROM email_ingest_audit WHERE source_id=?",
            (source_id,),
        ).fetchall()
        assert [tuple(row) for row in audits] == [
            (source_id, "2026-12-01T12:00:00+00:00", "drop_dir", "IMPORTED", 1)
        ]

    assert not tuple(claim_dir.glob("*.claim"))
    assert not source_path.exists()
    assert observations == [(True, True)]
