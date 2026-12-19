"""A rejected symlink in the drop directory is removed, not audited on every poll (SIGNAL-Q-017)."""

from __future__ import annotations

import base64
import json
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow.signal import email_watch, ingest, store

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def _envelope(domain: str, message_id: str) -> bytes:
    head = f"From: D <d@{domain}>\r\nSubject: S1\r\nDate: Tue, 01 Dec 2026 11:00:00 +0000\r\n"
    raw = f"{head}Message-ID: {message_id}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nbody"
    return json.dumps(
        {
            "schema": "import_envelope/1",
            "exporter_version": "1.0",
            "mailbox_folder": "Inbox",
            "exported_at_utc": "2026-12-01T11:05:00Z",
            "raw_eml_b64": base64.b64encode(raw.encode()).decode(),
        }
    ).encode()


def _audit_rows(db: store.sqlite3.Connection) -> int:
    return int(db.execute("SELECT COUNT(*) FROM email_ingest_audit").fetchone()[0])


def test_symlinks_are_unlinked_once_and_targets_survive(tmp_path: Path) -> None:
    drop = tmp_path / "drop"
    drop.mkdir(mode=0o700)
    domain = drop / "incoming" / "spglobal.com"
    domain.mkdir(parents=True, mode=0o700)
    (drop / "incoming").chmod(0o700)
    target = tmp_path / "target"
    target.write_text("x")
    (domain / "zz.json").symlink_to(target)
    (drop / "incoming" / "top.json").symlink_to(target)
    with closing(store.open_db(tmp_path / "root")) as db:
        sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
        (domain / "a.json").write_bytes(_envelope("spglobal.com", "<a@v>"))
        email_watch.watch_drop_dir_once(db, drop, NOW)
        assert not (domain / "zz.json").is_symlink()
        assert not (drop / "incoming" / "top.json").is_symlink()
        assert target.read_text() == "x"
        rows = _audit_rows(db)
        checks = db.execute("SELECT COUNT(*) FROM source_checks WHERE source_id=?", (sid,))
        checks_before = checks.fetchone()[0]
        email_watch.watch_drop_dir_once(db, drop, NOW + timedelta(minutes=1))
        assert _audit_rows(db) == rows
        again = db.execute("SELECT COUNT(*) FROM source_checks WHERE source_id=?", (sid,))
        assert again.fetchone()[0] == checks_before
        assert ingest.health(db, sid, NOW + timedelta(minutes=2)) is not None
