"""PR 493 round 3: the store must stay readable by main's build (its `_bring_to_shape` refuses a
table with columns beyond its own), a pin write by an older build must void the restore stamp, and
an inode or stamp time beyond SQLite's 64 bits must not stop a pin write."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market

NOW = datetime(2026, 12, 5, 12, tzinfo=UTC)
EPOCH = "E"
STORE = Path("_engine") / "market.sqlite"
# main's shapes (origin/main react_frontend/market.py, the #479 merge 7a04db8b2), copied as literals
MAIN_DDL = {
    "pinned_signal_state": """CREATE TABLE pinned_signal_state (
        id INTEGER PRIMARY KEY CHECK (id = 1), generation INTEGER NOT NULL DEFAULT 0,
        epoch TEXT NOT NULL DEFAULT '')""",
    "store_compaction": """CREATE TABLE store_compaction (
        id INTEGER PRIMARY KEY CHECK (id = 1), pending INTEGER NOT NULL DEFAULT 0)""",
}


def _columns(db: sqlite3.Connection, table: str) -> list[tuple[object, ...]]:
    return [tuple(r[1:6]) for r in db.execute(f'PRAGMA table_info("{table}")')]


def _put(desk: market.Desk, key: str, gen: int, stamp: tuple[int, int] | None) -> None:
    desk.update_pinned_signal_identities(
        (MarketIssuer(key, key.title()),), generation=gen, epoch=EPOCH, file_stamp=stamp
    )


def _keys(desk: market.Desk) -> list[str]:
    return [i.key for i in desk.pinned_signal_identities()]


def _main_shape(root: Path) -> None:
    """Rebuild main's two tables with main's DDL, keeping their values; drop any other build's extra."""
    with closing(sqlite3.connect(root / STORE)) as db:
        pending = db.execute("SELECT pending FROM store_compaction").fetchone()[0]
        gen, epoch = db.execute("SELECT generation, epoch FROM pinned_signal_state").fetchone()
        for table, ddl in MAIN_DDL.items():
            db.execute(f"DROP TABLE {table}")
            db.execute(ddl)
        db.execute("INSERT INTO store_compaction VALUES (1, ?)", (pending,))
        db.execute("INSERT INTO pinned_signal_state VALUES (1, ?, ?)", (gen, epoch))
        db.execute("DROP TABLE IF EXISTS pinned_signal_file")
        db.execute("DROP TABLE IF EXISTS store_compaction_mark")
        db.commit()


@pytest.mark.parametrize("upgraded", [False, True])
def test_mains_tables_keep_mains_shape(tmp_path: Path, upgraded: bool) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, (2_000, 12))
        desk.purge_history()
    if upgraded:
        _main_shape(tmp_path)
        with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
            _put(desk, "k7", 7, (3_000, 13))
    with (
        closing(sqlite3.connect(":memory:")) as scratch,
        closing(sqlite3.connect(tmp_path / STORE)) as db,
    ):
        for table, ddl in MAIN_DDL.items():
            scratch.execute(ddl)
            assert _columns(db, table) == _columns(scratch, table), table


@pytest.mark.parametrize("writer", ["main", "pre479"])
def test_a_pin_write_by_an_older_build_voids_the_restore_stamp(tmp_path: Path, writer: str) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, (2_000, 12))  # a restore: pins from a fresher file, restored
        assert _keys(desk) == ["k5"]
    with closing(sqlite3.connect(tmp_path / STORE)) as db:
        if writer == "main":
            db.execute(
                "UPDATE pinned_signal_state SET generation = ?, epoch = ? WHERE id = 1", (7, EPOCH)
            )
        db.execute("UPDATE state SET pinned_signal_generation = ? WHERE id = 1", (7,))
        db.execute("DELETE FROM pinned_signal_identities")
        db.execute(
            "INSERT INTO pinned_signal_identities VALUES (?, ?, ?, ?, ?, ?)",
            ("k7", "K7", "", "[]", NOW.isoformat(), 7),
        )
        db.commit()
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k8", 8, (1_500, 14))  # a newer generation, file older than the voided restore
        assert _keys(desk) == ["k8"]


def test_an_inode_beyond_64_bits_does_not_stop_the_pin_write(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k1", 1, (1_700_000_000_000_000_000, 2**64 + 7))
        assert _keys(desk) == ["k1"]
        _put(desk, "k0", 0, (1_600_000_000_000_000_000, 2**64 + 8))  # older file, lower gen
        assert _keys(desk) == ["k1"]


def test_a_stamp_time_beyond_int64_is_clamped(tmp_path: Path) -> None:
    status = SimpleNamespace(st_ctime_ns=1, st_mtime_ns=32503680000 * 10**9)
    assert market.stamp_time_ns(status, "nt") == 2**63 - 1
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k1", 1, (2**63, 5))
        assert _keys(desk) == ["k1"]


def test_an_upgrade_from_mains_shape_owes_one_compaction(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        assert "compactionPending" not in desk.admin_status()
    _main_shape(tmp_path)
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        assert desk.admin_status().get("compactionPending") is True
        desk._compact_if_owed()
        assert "compactionPending" not in desk.admin_status()


def test_an_unrelated_write_by_main_keeps_the_restore(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
        _put(desk, "k5", 5, (2_000, 12))
    with closing(sqlite3.connect(tmp_path / STORE)) as db:
        db.execute("UPDATE state SET openfigi = 1 - openfigi WHERE id = 1")
        db.commit()
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))  # a late read of the pre-restore file
        assert _keys(desk) == ["k5"]


def test_mains_purge_flag_is_cleared_by_this_build(tmp_path: Path) -> None:
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        _put(desk, "k6", 6, (1_000, 11))
    with closing(sqlite3.connect(tmp_path / STORE)) as db:  # main's purge mark, no mark generation
        db.execute("UPDATE store_compaction SET pending = 1 WHERE id = 1")
        db.commit()
    with closing(market.Desk(tmp_path, lambda: NOW)) as desk:
        assert desk.admin_status().get("compactionPending") is True
        desk._compact_if_owed()
        assert "compactionPending" not in desk.admin_status()
