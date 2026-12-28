"""PR 479 round 3 fix round 2: no `os.pread` (Windows), a backward wall-clock step does not freeze
the pins, a store that stays busy is surfaced, an idle tick writes nothing, a rolled-back
transaction raises its own error, and tests release the change-counter descriptors."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
EPOCH = "E"
STORE = Path("_engine") / "market.sqlite"


def _counter(root: Path) -> int:
    with (root / STORE).open("rb") as handle:  # a test-only read; no desk transaction is running
        handle.seek(24)
        return int.from_bytes(handle.read(4), "big")


# --- H1: no os.pread ---------------------------------------------------------------------------


def test_the_store_writes_work_without_os_pread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(os, "pread")  # as on Windows, where it is not provided
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.configure(market.Options(path="", interval_minutes=15, enabled=False))
        desk.set_retain_history(True)
        assert "compactionPending" not in desk.admin_status()


def test_an_older_writer_is_still_detected_without_os_pread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delattr(os, "pread")
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.set_retain_history(True)
        with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
            db.execute("PRAGMA secure_delete = OFF")
            db.execute("UPDATE state SET read_requested = 1 - read_requested")  # unstamped write
        assert desk.admin_status().get("compactionPending") is True


# --- M1: a backward clock step ----------------------------------------------------------------

AHEAD = (7_000_000_000_000, 101)  # gen 6 was published while the clock ran ahead
CORRECTED = (6_000_000_000_000, 102)  # gen 7 after the clock was set back: an older stamp


def _put(desk: market.Desk, key: str, generation: int, stamp: tuple[int, int]) -> None:
    desk.update_pinned_signal_identities(
        (MarketIssuer(key, key.title()),), generation=generation, epoch=EPOCH, file_stamp=stamp
    )


def _keys(desk: market.Desk) -> list[str]:
    return [i.key for i in desk.pinned_signal_identities()]


def test_a_backward_clock_step_does_not_freeze_the_pins(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, AHEAD)
        _put(desk, "k7", 7, CORRECTED)
        assert _keys(desk) == ["k7"]
    with closing(market.Desk(tmp_path, lambda: NOW)) as again:  # a restart keeps the stored state
        _put(again, "k8", 8, (CORRECTED[0] + 10**9, 103))
        assert _keys(again) == ["k8"]


def test_the_reader_follows_a_backward_clock_step() -> None:
    def proj(generation: int, stamp: tuple[int, int]) -> sp.SignalProjection:
        return sp.SignalProjection(generation, "t", {}, (), 1, EPOCH, stamp)

    path = Path("p.json")
    with closing(sp.SignalProjectionReader()) as reader:
        reader.read(path, reader_fn=lambda _p: proj(6, AHEAD))
        seven = reader.read(path, reader_fn=lambda _p: proj(7, CORRECTED))
        assert seven.projection is not None and seven.projection.generation == 7
        eight = reader.read(path, reader_fn=lambda _p: proj(8, (CORRECTED[0] + 10**9, 103)))
        assert eight.projection is not None and eight.projection.generation == 8


def test_a_higher_generation_from_the_pre_restore_file_is_refused_then_a_newer_one_accepted(
    tmp_path: Path,
) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, (2_000, 12))  # a restore
        _put(desk, "k6", 6, (1_000, 11))  # a stale result of the pre-restore file
        assert _keys(desk) == ["k5"]
        _put(desk, "k7", 7, (3_000, 13))  # a normal publish after the restore
        assert _keys(desk) == ["k7"]
        _put(desk, "k8", 8, (2_500, 14))  # the flag is cleared: the generation orders again
        assert _keys(desk) == ["k8"]


def test_the_reader_keeps_the_restored_flag_until_a_newer_file_arrives() -> None:
    def proj(generation: int, stamp: tuple[int, int]) -> sp.SignalProjection:
        return sp.SignalProjection(generation, "t", {}, (), 1, EPOCH, stamp)

    path = Path("p.json")
    with closing(sp.SignalProjectionReader()) as reader:
        reader.read(path, reader_fn=lambda _p: proj(6, (1_000, 11)))
        reader.read(path, reader_fn=lambda _p: proj(5, (2_000, 12)))  # a restore
        late = reader.read(path, reader_fn=lambda _p: proj(6, (1_000, 11)))
        assert late.projection is not None and late.projection.generation == 5
        newer = reader.read(path, reader_fn=lambda _p: proj(7, (3_000, 13)))
        assert newer.projection is not None and newer.projection.generation == 7
        then = reader.read(path, reader_fn=lambda _p: proj(8, (2_500, 14)))
        assert then.projection is not None and then.projection.generation == 8


def test_the_stored_restored_flag_is_a_column_of_the_side_table(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, (2_000, 12))
    with closing(sqlite3.connect(tmp_path / STORE)) as db:
        assert db.execute("SELECT restored FROM pinned_signal_file").fetchone() == (1,)


def test_a_store_without_pinned_signal_file_is_brought_to_shape(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
    with closing(sqlite3.connect(tmp_path / STORE)) as db:
        db.execute("DROP TABLE pinned_signal_file")
        db.commit()
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k7", 7, (2_000, 12))
        assert _keys(desk) == ["k7"]
    with closing(sqlite3.connect(tmp_path / STORE)) as db:
        row = db.execute("SELECT generation, epoch, restored FROM pinned_signal_file").fetchone()
        assert tuple(row) == (7, EPOCH, 0)


def test_the_stamp_time_is_the_change_time_on_posix_so_a_kept_mtime_cannot_set_it(
    tmp_path: Path,
) -> None:
    path = tmp_path / "p.json"
    path.write_text('{"generation": 1}', encoding="utf-8")
    future = time.time() + 3600
    os.utime(path, (future, future))
    _raw, (stamp, _ino) = sp._read_stamped(path)
    assert stamp == path.stat().st_ctime_ns < path.stat().st_mtime_ns


def test_the_stamp_time_on_windows_is_the_later_of_creation_and_modification_time() -> None:
    status = SimpleNamespace(st_ctime_ns=10, st_mtime_ns=50)
    assert market.stamp_time_ns(status, os_name="nt") == 50
    assert market.stamp_time_ns(status, os_name="posix") == 10


def _body(generation: int) -> str:
    key = f"issuer{generation}"
    identity = {"library_key": key, "name": key.title()}
    return json.dumps(
        {
            "generation": generation,
            "publishedAt": NOW.isoformat(),
            "epoch": EPOCH,
            "news": {},
            "identities": [identity],
        }
    )


def _write(root: Path, body: str, *, mtime: float | None = None) -> None:
    path = sp.projection_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(body, encoding="utf-8")
    if mtime is not None:
        os.utime(tmp, (mtime, mtime))
    os.replace(tmp, path)
    time.sleep(0.02)  # the file times tick coarsely; keep two writes apart


def _follow(root: Path, desk: market.Desk, reader: sp.SignalProjectionReader) -> list[str]:
    sp.issuer_identities_with_pin(
        None,
        signal_root=root,
        market_desk=desk,
        signal_reader=reader,
        projection_path=sp.projection_path(root),
    )
    return [i.key for i in desk.pinned_signal_identities()]


def test_a_restore_that_keeps_a_future_mtime_does_not_freeze_the_pins(tmp_path: Path) -> None:
    _write(tmp_path, _body(5))
    with (
        closing(market.Desk(tmp_path, lambda: NOW)) as desk,
        closing(sp.SignalProjectionReader()) as reader,
    ):
        _write(tmp_path, _body(7))
        assert _follow(tmp_path, desk, reader) == ["issuer7"]
        _write(tmp_path, _body(5), mtime=time.time() + 86_400)  # cp -p of a future-dated copy
        assert _follow(tmp_path, desk, reader) == ["issuer5"]
        for generation in (6, 7):
            _write(tmp_path, _body(generation))
            assert _follow(tmp_path, desk, reader) == [f"issuer{generation}"], generation


def test_a_late_read_of_a_replaced_file_carries_no_stamp_so_it_cannot_pass_for_a_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(tmp_path, _body(5))
    path = sp.projection_path(tmp_path)
    real_loads = json.loads

    def loads_then_publish(data: bytes) -> object:
        parsed = real_loads(data)
        _write(tmp_path, _body(6))  # the publisher replaces the file under the open reader
        return parsed

    # The replaced inode's change time is later than the new file's (unlink moves it).
    monkeypatch.setattr(market, "stamp_time_ns", lambda _status, os_name=None: 5_000)
    monkeypatch.setattr(sp, "json", SimpleNamespace(loads=loads_then_publish))
    raw, stamp = sp._read_stamped(path)
    monkeypatch.undo()
    assert raw["generation"] == 5 and stamp == (0, 0)
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, stamp)
        assert _keys(desk) == ["k6"]


# --- L3: idle ticks and rollback --------------------------------------------------------------


def test_idle_ticks_leave_the_change_counter_alone(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.configure(market.Options(path="", interval_minutes=15, enabled=False))
        before = _counter(tmp_path)
        for _ in range(5):
            desk.refresh_due()
        assert _counter(tmp_path) == before
        assert "compactionPending" not in desk.admin_status()


def test_a_body_error_after_sqlite_rolled_back_surfaces_the_original(tmp_path: Path) -> None:
    with (
        closing(sqlite3.connect(tmp_path / "x.sqlite", isolation_level=None)) as db,
        pytest.raises(sqlite3.OperationalError, match="disk I/O error"),
        market._transaction(db, "BEGIN IMMEDIATE"),
    ):
        db.execute("ROLLBACK")  # what SQLite does itself on a disk error
        raise sqlite3.OperationalError("disk I/O error")


# --- L2: a store that stays busy --------------------------------------------------------------


def test_a_store_that_stays_busy_is_surfaced_after_three_deferrals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = market.Desk(tmp_path, lambda: NOW)
    desk.set_retain_history(True)
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
        db.execute("UPDATE store_compaction SET pending = 1")
    monkeypatch.setattr(market, "_VACUUM_ATTEMPTS", 1)
    monkeypatch.setattr(market, "_VACUUM_BUSY_MS", 1)
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM store_compaction").fetchall()
        for attempt in (1, 2):
            assert desk._compact() is market._Compaction.OWED
            status = desk.admin_status()
            assert "compactionFailed" not in status, attempt
            assert "no action is needed" in status["compactionNote"]
        assert desk._compact() is market._Compaction.OWED
        status = desk.admin_status()
        reader.execute("COMMIT")
    assert status["compactionFailed"] is True
    assert status["compactionNote"] == (
        "The market store file could not be compacted after 3 attempts because the file stayed"
        " in use. The desk keeps retrying every 15 minutes; if this persists, restart the desk"
        " when it is idle."
    )
    assert desk._compact() is market._Compaction.DONE  # the reader is gone
    assert desk._compact_busy == 0
    assert "compactionFailed" not in desk.admin_status()


def test_a_real_failure_takes_precedence_over_busy_deferrals(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path, lambda: NOW)
    desk.set_retain_history(True)
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
        db.execute("UPDATE store_compaction SET pending = 1")
    desk._compact_busy = 4
    desk._compact_failures, desk._compact_last_error = 3, "OperationalError: disk I/O error"
    note = desk.admin_status()["compactionNote"]
    assert "disk I/O error" in note and "kept it busy" not in note


def test_an_unreadable_change_counter_does_not_make_the_compaction_permanent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unreadable(_fd: int) -> bytes:
        raise OSError("no header")

    monkeypatch.setattr(market, "_read_header_counter", unreadable)
    vacuums: list[int] = []
    real_vacuum = market._vacuum_unless_busy

    def counting(db: sqlite3.Connection) -> bool:
        vacuums.append(1)
        return real_vacuum(db)

    monkeypatch.setattr(market, "_vacuum_unless_busy", counting)
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        desk.set_retain_history(True)
        with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
            db.execute("UPDATE store_compaction SET pending = 1")
        assert desk._compact() is market._Compaction.DONE
        assert desk._compaction_owed() is False
        before = len(vacuums)
        desk._compact_if_owed()
        assert len(vacuums) == before  # no repeat VACUUM
        desk.purge_history()  # a purge still marks owed and its compaction clears it
        assert desk._compaction_owed() is False


# --- L4: the descriptor registry --------------------------------------------------------------


def test_release_counter_fds_closes_the_descriptors_under_a_prefix(tmp_path: Path) -> None:
    for index in range(3):
        root = tmp_path / f"r{index}"
        with closing(market.Desk(root, lambda: NOW)) as desk:
            desk.set_retain_history(True)

    def held() -> list[str]:
        return [p for p in market._COUNTER_FDS if Path(p).is_relative_to(tmp_path.resolve())]

    assert len(held()) == 3
    market._release_counter_fds(tmp_path)
    assert held() == []


def test_the_autouse_fixture_released_the_descriptors_of_earlier_tests(tmp_path: Path) -> None:
    base = tmp_path.parent.resolve()  # every test of this run keeps its directory under this one
    assert [p for p in market._COUNTER_FDS if Path(p).is_relative_to(base)] == []


def test_busy_counts_do_not_carry_into_a_later_owed_episode(tmp_path: Path) -> None:
    first = market.Desk(tmp_path, lambda: NOW)
    first.set_retain_history(True)
    second = market.Desk(tmp_path, lambda: NOW)
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
        db.execute("UPDATE store_compaction SET pending = 1")
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as reader:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM store_compaction").fetchall()
        for _ in range(3):
            assert first._compact() is market._Compaction.OWED
        reader.execute("COMMIT")
    assert second._compact() is market._Compaction.DONE
    assert first._compact_busy == 3
    first._compact_if_owed()  # the worker's tick sees the store not owed
    with closing(sqlite3.connect(tmp_path / STORE, isolation_level=None)) as db:
        db.execute("UPDATE state SET read_requested = 1 - read_requested")  # an older writer
    status = first.admin_status()
    assert "compactionFailed" not in status
    assert "no action is needed" in status["compactionNote"]
    assert first._compact_busy == 0 and first._compact_failures == 0
