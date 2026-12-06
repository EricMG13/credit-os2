"""M2: a purge whose VACUUM fails leaves no purged RV bytes; the owed compaction is stored."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_pr458_low_findings import _VacuumFails
from test_pr479_purge import _replaced_desk, _residual

from react_frontend import market

MARK = "ZEBRAREPLACEDSNAPSHOT"


def _vacuum_fails(monkeypatch: pytest.MonkeyPatch) -> Any:
    real = sqlite3.connect
    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=_VacuumFails)
    )
    return real


def test_deleted_rv_rows_are_overwritten_when_compaction_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    assert _residual(tmp_path, MARK) == 0  # the replaced same-day snapshot and book are overwritten
    real = _vacuum_fails(monkeypatch)
    desk.purge_history()
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert _residual(tmp_path, MARK) == 0
    assert sorted(p.name for p in (tmp_path / "_engine").glob("market.sqlite*")) == [
        "market.sqlite"
    ]


def test_an_owed_compaction_survives_a_restart_and_shows_in_another_desk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    other = market.Desk(tmp_path)  # a second process on the same store
    real = _vacuum_fails(monkeypatch)
    desk.purge_history()
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert other.admin_status().get("compactionPending") is True
    assert market.Desk(tmp_path).admin_status().get("compactionPending") is True  # after a restart


def test_a_legacy_store_is_compacted_with_retain_off_and_no_admin_action(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_connect = market.Desk._connect

    def insecure(
        self: market.Desk, **k: Any
    ) -> sqlite3.Connection:  # a store written before the fix
        db = real_connect(self, **k)
        db.execute("PRAGMA secure_delete = OFF")
        return db

    monkeypatch.setattr(market.Desk, "_connect", insecure)
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    desk.set_retain_history(False)
    real = _vacuum_fails(monkeypatch)
    desk.purge_history()
    monkeypatch.setattr(market.sqlite3, "connect", real)
    monkeypatch.setattr(market.Desk, "_connect", real_connect)
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        db.execute("DROP TABLE IF EXISTS store_compaction")
        db.commit()
    assert _residual(tmp_path, MARK) > 0
    restarted = market.Desk(tmp_path)
    status = restarted.admin_status()
    assert status["rv_history"]["retain"] is False and status["rv_history"]["snapshot_count"] == 0
    assert status.get("compactionPending") is True  # Purge is disabled in the UI; the note stands
    restarted.start()
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and _residual(tmp_path, MARK):
            time.sleep(0.05)
        assert _residual(tmp_path, MARK) == 0
        assert "compactionPending" not in restarted.admin_status()
    finally:
        restarted.close()


def test_a_failing_compaction_is_retried_at_most_every_fifteen_minutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    attempts: list[str] = []

    class Counting(_VacuumFails):
        def execute(self, sql: str, *args: Any) -> Any:
            if sql.strip().upper().startswith("VACUUM"):
                attempts.append(sql)
            return super().execute(sql, *args)

    real = sqlite3.connect
    monkeypatch.setattr(market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Counting))
    desk.purge_history()
    assert len(attempts) == 1
    attempts.clear()
    with closing(real(tmp_path / "_engine" / "market.sqlite")) as db:
        db.execute("UPDATE store_compaction SET pending = 1")
        db.commit()
    now = [datetime(2026, 12, 6, 9, tzinfo=UTC)]
    other = market.Desk(tmp_path, clock=lambda: now[0])
    other._compact_if_owed()
    now[0] += timedelta(minutes=14)
    other._compact_if_owed()
    assert len(attempts) == 1
    now[0] += timedelta(minutes=2)
    other._compact_if_owed()
    assert len(attempts) == 2
