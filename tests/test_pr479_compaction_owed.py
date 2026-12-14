"""M2: a purge whose VACUUM fails leaves no purged RV bytes; the owed compaction is stored."""

from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from test_pr458_low_findings import _book, _row, _VacuumFails
from test_pr479_purge import _replaced_desk, _residual

from deploy_workflow import rv_book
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
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    assert _residual(tmp_path, MARK) > 0  # an earlier day's history still holds the marker
    real = _vacuum_fails(monkeypatch)
    desk.purge_history()
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert _residual(tmp_path, MARK) == 0  # overwritten by the purge itself, not by a VACUUM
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
        while time.monotonic() < deadline and "compactionPending" in restarted.admin_status():
            time.sleep(0.05)
        assert "compactionPending" not in restarted.admin_status()
    finally:
        restarted.close()
    assert _residual(tmp_path, MARK) == 0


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


def _earlier_day_marker_desk(root: Path, monkeypatch: pytest.MonkeyPatch, mark: str) -> market.Desk:
    """History holds `mark` in an EARLIER day's rows while the current stored book is Alpha."""
    day = [date(2026, 12, 4)]
    phase = ["marker"]

    def read(_p: object, *, read_at: datetime | None = None) -> Any:
        stamp = datetime(day[0].year, day[0].month, day[0].day, 12, tzinfo=UTC)
        names = [f"{mark}{i:04d}" for i in range(300)] if phase[0] == "marker" else ["Alpha"]
        rows = tuple(_row(3 + i, n, "320", figi=f"BBG{i:09d}") for i, n in enumerate(names))
        return _book(day[0], stamp, rows)

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    tick = [datetime(2026, 12, 4, 12, tzinfo=UTC)]
    xlsx = root / "rv.xlsx"
    xlsx.write_bytes(b"placeholder")
    desk = market.Desk(root, clock=lambda: tick[0])
    desk.configure(market.Options(path=str(xlsx), interval_minutes=15, enabled=True))
    desk.set_retain_history(True)
    desk.refresh_due()
    day[0], phase[0], tick[0] = date(2026, 12, 5), "alpha", datetime(2026, 12, 5, 12, tzinfo=UTC)
    desk.refresh_due()
    return desk


def _insecure_delete_of_rv_history(root: Path) -> None:
    """What the version before this one does: a delete with `secure_delete` OFF, no stamp."""
    with closing(sqlite3.connect(root / "_engine" / "market.sqlite", isolation_level=None)) as db:
        db.execute("PRAGMA secure_delete = OFF")
        db.execute("DELETE FROM rv_history_instruments")


def test_a_write_by_an_older_version_owes_a_compaction_that_the_new_desk_pays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    assert _residual(tmp_path, MARK) > 0
    _insecure_delete_of_rv_history(tmp_path)
    assert _residual(tmp_path, MARK) > 0  # freed pages are still readable
    fresh = market.Desk(tmp_path)  # this version opens the store the older one wrote
    assert fresh.admin_status().get("compactionPending") is True
    fresh._compact_if_owed()
    assert _residual(tmp_path, MARK) == 0
    assert "compactionPending" not in fresh.admin_status()


def test_this_desks_own_writes_do_not_owe_a_compaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    desk.set_retain_history(False)
    desk.set_retain_history(True)
    assert "compactionPending" not in desk.admin_status()
    assert "compactionPending" not in market.Desk(tmp_path).admin_status()


def test_reading_the_change_counter_keeps_this_transactions_lock(tmp_path: Path) -> None:
    path = tmp_path / "x.sqlite"
    with closing(sqlite3.connect(path, isolation_level=None)) as holder:
        holder.execute("CREATE TABLE t (a)")
        holder.execute("BEGIN IMMEDIATE")
        counter = market._change_counter(holder)
        assert isinstance(counter, int)
        with (
            closing(sqlite3.connect(path, isolation_level=None, timeout=0.1)) as other,
            pytest.raises(sqlite3.OperationalError, match="locked"),
        ):
            other.execute("BEGIN IMMEDIATE")  # the helper did not drop the lock
        holder.execute("ROLLBACK")


@pytest.mark.parametrize("pending", [0, 1])
def test_a_store_without_store_compaction_mark_is_brought_to_shape_as_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pending: int
) -> None:
    _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        db.execute("DROP TABLE store_compaction_mark")
        db.execute("UPDATE store_compaction SET pending = ?", (pending,))
        db.commit()
    assert market.Desk(tmp_path).admin_status().get("compactionPending") is True
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        pending_now = db.execute("SELECT pending FROM store_compaction").fetchone()[0]
        mark = db.execute("SELECT id FROM store_compaction_mark").fetchone()
    assert pending_now == 1  # a build without the mark left no stamp, so a downgrade is possible
    assert mark == (1,)


def test_a_compacted_store_is_not_vacuumed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    vacuums: list[str] = []

    class Recording(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            if sql.strip().upper().startswith("VACUUM"):
                vacuums.append(sql)
            return super().execute(sql, *args)

    real = sqlite3.connect
    monkeypatch.setattr(market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Recording))
    desk.purge_history()
    assert len(vacuums) == 1
    assert "compactionPending" not in desk.admin_status()
    desk._compact_if_owed()
    desk._compact_if_owed()
    assert len(vacuums) == 1  # the clear and the re-stamp left nothing owed


_NOTE_WAITING = (
    "The market store file is waiting to be compacted."
    " The desk retries automatically every 15 minutes; no action is needed."
)


def _three_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[market.Desk, list[float], Any]:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    real = _vacuum_fails(monkeypatch)
    desk.purge_history()  # this desk's own attempt fails; `other` counts its own
    other = market.Desk(tmp_path)
    return other, [1000.0], real


def test_a_permanently_failing_compaction_is_surfaced_after_three_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other, mono, real = _three_failures(tmp_path, monkeypatch)
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", lambda: mono[0])
        other._compact_if_owed()
        mono[0] += 16 * 60
        other._compact_if_owed()
        status = other.admin_status()
        assert status["compactionNote"] == _NOTE_WAITING  # two attempts: unchanged
        assert "compactionFailed" not in status
        mono[0] += 16 * 60
        other._compact_if_owed()
        status = other.admin_status()
    assert status["compactionFailed"] is True and status["compactionFailures"] == 3
    assert status["compactionNote"] == (
        "The market store file could not be compacted after 3 attempts"
        " (OperationalError: disk I/O error). Check that the disk has free space and the store"
        " file is writable; the desk keeps retrying every 15 minutes."
    )
    monkeypatch.setattr(market.sqlite3, "connect", real)  # the disk recovers
    other._compact_retry_at = None
    other._compact_if_owed()
    status = other.admin_status()
    assert "compactionPending" not in status and "compactionFailed" not in status
    assert other._compact_failures == 0 and other._compact_last_error == ""


def test_a_still_owed_compaction_is_not_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    desk.purge_history()
    other = market.Desk(tmp_path)
    other._compact = lambda: None  # type: ignore[method-assign,assignment]  # it only marks
    real = sqlite3.connect
    fired = [False]

    class Interleaved(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            result = super().execute(sql, *args)
            if sql.strip().upper().startswith("VACUUM") and not fired[0]:
                fired[0] = True
                other.purge_history()
            return result

    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Interleaved)
    )
    assert desk._compact() is market._Compaction.OWED
    assert desk._compact_failures == 0


def test_a_busy_vacuum_does_not_stall_new_readers_and_stays_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    desk.purge_history()  # compacts; leaves the store with nothing owed
    path = tmp_path / "_engine" / "market.sqlite"
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        db.execute("UPDATE store_compaction SET pending = 1")
    results: list[Any] = []
    statements: list[str] = []
    elapsed: list[float] = []
    real = sqlite3.connect

    class Recording(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            if sql.strip().upper().startswith(("VACUUM", "PRAGMA BUSY_TIMEOUT")):
                statements.append(sql.strip())
            return super().execute(sql, *args)

    def compact() -> None:
        started = time.monotonic()
        results.append(desk._compact())
        elapsed.append(time.monotonic() - started)

    with closing(sqlite3.connect(path, isolation_level=None)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM store_compaction").fetchall()
        worker = threading.Thread(target=compact)
        with monkeypatch.context() as patch:  # patched here, in the main thread, and undone after
            patch.setattr(
                market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Recording)
            )
            worker.start()
            time.sleep(0.15)  # the VACUUM is now waiting for the reader
            with closing(real(path, isolation_level=None, timeout=0.2)) as newcomer:
                newcomer.execute("BEGIN")  # not refused behind a VACUUM that has not started
                newcomer.execute("SELECT count(*) FROM store_compaction").fetchall()
                newcomer.execute("COMMIT")
            worker.join(10)
        reader.execute("COMMIT")
    assert results == [market._Compaction.OWED]
    # The busy loop gives up within about a second: the VACUUM waits only the short busy time,
    # for a bounded number of tries (not the 5 s of the bookkeeping transactions). The counts
    # prove the bound, so it does not depend on how fast the machine is; the elapsed time, with
    # a wide margin, only catches a stall the counts cannot see (a longer pause, a wait outside).
    vacuums = [s for s in statements if s.upper() == "VACUUM"]
    assert len(vacuums) == market._VACUUM_ATTEMPTS
    worst = market._VACUUM_ATTEMPTS * (market._VACUUM_BUSY_MS / 1000 + market._VACUUM_PAUSE_S)
    assert worst <= 1.2
    assert elapsed[0] <= worst + 2
    assert f"PRAGMA busy_timeout = {market._VACUUM_BUSY_MS}" in statements
    assert statements.index(f"PRAGMA busy_timeout = {market._VACUUM_BUSY_MS}") < statements.index(
        "VACUUM"
    )
    assert desk._compact_failures == 0
    assert _pending(tmp_path) == 1
    other = market.Desk(tmp_path)
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", lambda: 5000.0)
        other._compact_if_owed()
    assert _pending(tmp_path) == 0


def test_an_older_version_write_between_the_vacuum_and_the_clear_stays_owed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    with closing(
        sqlite3.connect(tmp_path / "_engine" / "market.sqlite", isolation_level=None)
    ) as db:
        db.execute("PRAGMA secure_delete = OFF")
        db.execute("CREATE TABLE zz_old (a)")  # an older version's write: the store is owed
    assert desk._compaction_owed() is True
    real = sqlite3.connect
    fired = [False]

    class Interleaved(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            result = super().execute(sql, *args)
            if sql.strip().upper().startswith("VACUUM") and not fired[0]:
                fired[0] = True
                _insecure_delete_of_rv_history(tmp_path)  # and again, after our VACUUM
            return result

    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Interleaved)
    )
    assert desk._compact() is market._Compaction.OWED
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert fired[0]
    assert desk._compaction_owed() is True  # the unstamped write was not absorbed
    assert _residual(tmp_path, MARK) > 0
    with monkeypatch.context() as patch:
        patch.setattr(market, "monotonic", lambda: 5000.0)
        desk._compact_if_owed()
    assert _residual(tmp_path, MARK) == 0
    assert desk._compaction_owed() is False


def test_a_busy_bookkeeping_transaction_is_owed_not_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    monkeypatch.setattr(market, "_COMPACT_BUSY_MS", 100)
    with closing(
        sqlite3.connect(tmp_path / "_engine" / "market.sqlite", isolation_level=None)
    ) as w:
        w.execute("BEGIN IMMEDIATE")  # another desk's write holds the lock past T0's wait
        outcome = desk._compact()
        w.execute("ROLLBACK")
    assert outcome is market._Compaction.OWED
    assert desk._compact_failures == 0 and desk._compact_last_error == ""


def test_a_busy_clear_transaction_is_owed_not_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = _earlier_day_marker_desk(tmp_path, monkeypatch, MARK)
    monkeypatch.setattr(market, "_COMPACT_BUSY_MS", 100)
    path = tmp_path / "_engine" / "market.sqlite"
    real = sqlite3.connect
    holder = real(path, isolation_level=None)

    class Interleaved(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            result = super().execute(sql, *args)
            if sql.strip().upper().startswith("VACUUM"):
                holder.execute("BEGIN IMMEDIATE")  # a writer takes the lock before T2
            return result

    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=Interleaved)
    )
    with closing(holder):
        outcome = desk._compact()
        holder.execute("ROLLBACK")
    assert outcome is market._Compaction.OWED
    assert desk._compact_failures == 0
