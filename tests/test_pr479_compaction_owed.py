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
    desk.purge_history()  # the owed state comes from the public path: a purge whose VACUUM fails
    assert len(attempts) == 1
    attempts.clear()
    other = market.Desk(tmp_path)
    mono = [1000.0]
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", lambda: mono[0])
        other._compact_if_owed()
        mono[0] += 14 * 60
        other._compact_if_owed()
        assert len(attempts) == 1
        mono[0] += 2 * 60
        other._compact_if_owed()
    assert len(attempts) == 2


class _Counting(_VacuumFails):
    """A connection whose VACUUM fails; every attempt is recorded in `ATTEMPTS`."""

    ATTEMPTS: list[str] = []  # noqa: RUF012

    def execute(self, sql: str, *args: Any) -> Any:
        if sql.strip().upper().startswith("VACUUM"):
            self.ATTEMPTS.append(sql)
        return super().execute(sql, *args)


def _stepping(value: list[float]) -> Any:
    return lambda: value[0]


def test_the_retry_timer_follows_the_monotonic_clock_not_the_wall_clock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    _Counting.ATTEMPTS = []
    real = sqlite3.connect
    monkeypatch.setattr(market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=_Counting))
    desk.purge_history()
    _Counting.ATTEMPTS.clear()
    wall = [datetime(2026, 12, 6, 9, tzinfo=UTC)]
    other = market.Desk(tmp_path, clock=lambda: wall[0])
    mono = [1000.0]
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", _stepping(mono))
        other._compact_if_owed()
        assert len(_Counting.ATTEMPTS) == 1
        wall[0] -= timedelta(hours=1)  # the wall clock steps back an hour
        mono[0] += 16 * 60
        other._compact_if_owed()
    assert len(_Counting.ATTEMPTS) == 2  # the monotonic 16 minutes elapsed: it retries


def test_a_wall_clock_jump_forward_does_not_trigger_an_early_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    _Counting.ATTEMPTS = []
    real = sqlite3.connect
    monkeypatch.setattr(market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=_Counting))
    desk.purge_history()
    _Counting.ATTEMPTS.clear()
    wall = [datetime(2026, 12, 6, 9, tzinfo=UTC)]
    other = market.Desk(tmp_path, clock=lambda: wall[0])
    mono = [1000.0]
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", _stepping(mono))
        other._compact_if_owed()
        wall[0] += timedelta(days=1)
        mono[0] += 60
        other._compact_if_owed()
    assert len(_Counting.ATTEMPTS) == 1


def _pending(root: Path) -> int:
    with closing(sqlite3.connect(root / "_engine" / "market.sqlite")) as db:
        return int(db.execute("SELECT pending FROM store_compaction WHERE id = 1").fetchone()[0])


def test_a_mark_landing_between_vacuum_and_the_clear_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _replaced_desk(tmp_path, monkeypatch, MARK)
    other = market.Desk(tmp_path)
    other._compact = lambda: None  # type: ignore[method-assign,assignment]  # it only marks
    real = sqlite3.connect
    fired = [False]

    class Interleaved(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            result = super().execute(sql, *args)
            if sql.strip().upper().startswith("VACUUM") and not fired[0]:
                fired[0] = True  # a purge in another desk commits right after the VACUUM
                other.purge_history()
            return result

    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Interleaved)
    )
    desk.purge_history()
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert fired[0]
    assert _pending(tmp_path) == 1  # the later mark was not cleared by the earlier VACUUM
