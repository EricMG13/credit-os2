"""PR 479 round 3 fix round 1 (I6): within one epoch the file stamp decides when both sides are
stamped (the fresher file wins whatever the generations); a tie or a missing stamp falls back to
the generation; a fresher stamp on an unchanged read is recorded."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market
from react_frontend.coverage_engine import signal_projection as sp

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
EPOCH = "E"


def _put(desk: market.Desk, key: str, generation: int, stamp: tuple[int, int] | None) -> None:
    desk.update_pinned_signal_identities(
        (MarketIssuer(key, key.title()),), generation=generation, epoch=EPOCH, file_stamp=stamp
    )


def _keys(desk: market.Desk) -> list[str]:
    return [i.key for i in desk.pinned_signal_identities()]


def _stored_stamp(root: Path) -> tuple[int, int]:
    with closing(sqlite3.connect(root / "_engine" / "market.sqlite")) as db:
        row = db.execute("SELECT file_ctime_ns, file_ino FROM pinned_signal_state").fetchone()
    return (row[0], row[1])


def test_a_late_higher_generation_from_an_older_file_does_not_overwrite_a_restore(
    tmp_path: Path,
) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))  # F6
        _put(desk, "k5", 5, (2_000, 12))  # the restore: a fresher file, a lower generation
        assert _keys(desk) == ["k5"]
        _put(desk, "k6", 6, (1_000, 11))  # a read of F6 that landed late
        assert _keys(desk) == ["k5"]


def test_the_reader_keeps_a_restore_over_a_late_higher_generation(tmp_path: Path) -> None:
    def proj(generation: int, stamp: tuple[int, int]) -> sp.SignalProjection:
        return sp.SignalProjection(generation, "t", {}, (), 0, EPOCH, stamp)

    path = tmp_path / "p.json"
    with closing(sp.SignalProjectionReader()) as reader:
        reader.read(path, reader_fn=lambda _p: proj(6, (1_000, 11)))
        restored = reader.read(path, reader_fn=lambda _p: proj(5, (2_000, 12)))
        assert restored.projection is not None and restored.projection.generation == 5
        late = reader.read(path, reader_fn=lambda _p: proj(6, (1_000, 11)))
        assert late.projection is not None and late.projection.generation == 5


def test_a_ctime_tie_on_different_files_falls_back_to_the_generation(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (5_000, 22))
        _put(desk, "k5", 5, (5_000, 21))  # a tie: ambiguous, so the higher generation wins
        assert _keys(desk) == ["k6"]
        _put(desk, "k7", 7, (5_000, 23))
        assert _keys(desk) == ["k7"]


def test_the_reader_breaks_a_ctime_tie_by_generation() -> None:
    def proj(generation: int, stamp: tuple[int, int]) -> sp.SignalProjection:
        return sp.SignalProjection(generation, "t", {}, (), 0, EPOCH, stamp)

    path = Path("p.json")
    with closing(sp.SignalProjectionReader()) as reader:
        reader.read(path, reader_fn=lambda _p: proj(6, (5_000, 22)))
        tie = reader.read(path, reader_fn=lambda _p: proj(5, (5_000, 21)))
        assert tie.projection is not None and tie.projection.generation == 6


def test_a_fresh_read_of_an_unstamped_store_records_its_stamp(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, None)  # stored before stamps existed: (0, 0)
        assert _stored_stamp(tmp_path) == (0, 0)
        _put(desk, "k6", 6, (9_000, 30))  # same generation, same pins, a real stamp
        assert _stored_stamp(tmp_path) == (9_000, 30)
        _put(desk, "k5", 5, (8_000, 29))  # a stale result from an older file
        assert _keys(desk) == ["k6"]


def test_an_equal_stamp_on_an_unchanged_read_writes_nothing(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (9_000, 30))
        path = tmp_path / "_engine" / "market.sqlite"
        with closing(sqlite3.connect(path)) as db:
            counter = market._change_counter(db)
        _put(desk, "k6", 6, (9_000, 30))
        with closing(sqlite3.connect(path)) as db:
            assert market._change_counter(db) == counter


def test_fresher_file_is_strict_and_a_missing_stamp_is_never_fresher() -> None:
    assert market.fresher_file((2, 1), (1, 2)) is True
    assert market.fresher_file((1, 1), (1, 2)) is False  # a tie is the caller's to decide
    assert market.fresher_file((0, 0), (1, 2)) is False
    assert market.fresher_file((2, 1), (0, 0)) is False  # unknown order: the generation decides
    assert market.older_file((1, 1), (2, 2)) is True
