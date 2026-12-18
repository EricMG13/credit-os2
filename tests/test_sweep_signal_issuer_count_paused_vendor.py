"""An issuer channel's count leaves out a paused vendor email's stories (SIGNAL-Q-018)."""

from __future__ import annotations

import base64
import json
from pathlib import Path

from test_signal_snapshot import NOW, READER, seed_sample

from deploy_workflow.signal import email_ingest, issuers, snapshot, store
from deploy_workflow.signal.snapshot import Focus


def _envelope() -> bytes:
    head = "From: D <d@spglobal.com>\r\nSubject: Corvane Packaging downgrade watch\r\n"
    head += "Date: Tue, 01 Dec 2026 11:00:00 +0000\r\n"
    raw = f"{head}Message-ID: <z@v>\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nbody"
    return json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1.0",
            "mailbox_folder": "Inbox",
            "exported_at_utc": "2026-12-01T11:05:00Z",
            "raw_eml_b64": base64.b64encode(raw.encode()).decode(),
        }
    ).encode()


def _count(db: store.sqlite3.Connection, issuer: int) -> str:
    scene = snapshot.build(db, READER, NOW, fmt=2, focus=Focus(issuer=issuer))["scenes"][0]
    rows = scene["snapshot"]["channels"]["issuers"]
    return next(row["count"] for row in rows if row["id"] == str(issuer))


def test_paused_vendor_stories_leave_the_issuer_count(tmp_path: Path) -> None:
    db = seed_sample(tmp_path)
    issuer = issuers.add_issuer(db, issuers.Form("Corvane Packaging"), "Mara L")
    sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
    email_ingest.import_email_bytes(db, sid, _envelope(), NOW)
    store.set_source_state(db, sid, "approved")
    approved = int(_count(db, issuer))
    assert approved >= 1
    store.set_source_state(db, sid, "paused")
    assert int(_count(db, issuer)) == approved - 1
