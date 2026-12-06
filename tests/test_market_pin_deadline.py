"""A: the pin writer skips an unchanged write and stays within its deadline."""

from __future__ import annotations

import logging
import sqlite3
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
