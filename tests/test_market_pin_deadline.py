"""A: the pin writer skips an unchanged write and stays within its deadline."""

from __future__ import annotations

import logging
import sqlite3
import threading
from pathlib import Path
from time import monotonic

import pytest

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market

_OLD = (MarketIssuer("k1", "Old"),)
_NEW = (MarketIssuer("k1", "New"),)


def _locked(desk: market.Desk) -> sqlite3.Connection:
    holder = sqlite3.connect(desk._store, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    return holder


def test_a_write_locked_store_ends_at_the_deadline_and_keeps_the_old_pins(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_OLD, generation=1)
    holder = _locked(desk)
    try:
        start = monotonic()
        with caplog.at_level(logging.WARNING):
            desk.update_pinned_signal_identities(_NEW, generation=2, deadline_s=0.2)
        assert monotonic() - start < 3.0  # SQLite's own wait is 5 s
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1
    assert desk.pinned_signal_identities(deadline_s=0.0) == _OLD
    assert market.Desk(tmp_path).pinned_signal_identities() == _OLD


def test_a_held_desk_lock_ends_at_the_deadline(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_OLD, generation=1)
    with desk._lock:
        start = monotonic()
        desk.update_pinned_signal_identities(_NEW, generation=2, deadline_s=0.2)
        assert monotonic() - start < 3.0
    assert market.Desk(tmp_path).pinned_signal_identities() == _OLD


def test_an_unchanged_projection_takes_no_write_lock(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_OLD, generation=1)
    holder = _locked(desk)
    try:
        start = monotonic()
        with caplog.at_level(logging.WARNING):
            desk.update_pinned_signal_identities(_OLD, generation=1, deadline_s=0.2)
            desk.update_pinned_signal_identities(_OLD, deadline_s=0.2)
        assert monotonic() - start < 3.0
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert desk.pinned_signal_identities(deadline_s=0.0) == _OLD


def test_the_pin_write_skips_the_write_when_nothing_changed(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_OLD, generation=1)
    stamp = desk._store.stat().st_mtime_ns
    desk.update_pinned_signal_identities(_OLD, generation=1, deadline_s=1.0)
    assert desk._store.stat().st_mtime_ns == stamp


def test_a_stale_projection_is_not_written_and_keeps_the_stored_pins(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_NEW, generation=4)
    holder = _locked(desk)
    try:
        desk.update_pinned_signal_identities(_OLD, generation=3, deadline_s=0.2)
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert desk.pinned_signal_identities(deadline_s=0.0) == _NEW


def _hold_exclusive(desk: market.Desk, seconds: float) -> threading.Thread:
    holder = sqlite3.connect(desk._store, isolation_level=None, check_same_thread=False)
    holder.execute("BEGIN EXCLUSIVE")

    def release() -> None:
        threading.Event().wait(seconds)
        holder.execute("ROLLBACK")
        holder.close()

    thread = threading.Thread(target=release)
    thread.start()
    return thread


def test_an_exclusive_holder_on_the_compare_ends_at_the_deadline_and_keeps_the_pins(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_OLD, generation=1)
    thread = _hold_exclusive(desk, 0.6)
    try:
        start = monotonic()
        with caplog.at_level(logging.WARNING):
            desk.update_pinned_signal_identities(_NEW, generation=2, deadline_s=0.2)
        assert monotonic() - start < 0.55
    finally:
        thread.join()
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1
    assert market.Desk(tmp_path).pinned_signal_identities() == _OLD


def test_a_zero_byte_store_is_migrated_and_written(tmp_path: Path) -> None:
    (tmp_path / "_engine").mkdir()
    (tmp_path / "_engine" / "market.sqlite").touch()
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities(_NEW, generation=1, deadline_s=5.0)
    assert market.Desk(tmp_path).pinned_signal_identities() == _NEW


def test_the_migration_honours_the_deadline(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (tmp_path / "_engine").mkdir()
    store = tmp_path / "_engine" / "market.sqlite"
    store.touch()
    desk = market.Desk(tmp_path)
    holder = sqlite3.connect(store, isolation_level=None)
    holder.execute("BEGIN EXCLUSIVE")
    try:
        start = monotonic()
        with caplog.at_level(logging.WARNING):
            desk.update_pinned_signal_identities(_NEW, generation=1, deadline_s=0.2)
        assert monotonic() - start < 2.0  # the default wait is 5 s
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 1
