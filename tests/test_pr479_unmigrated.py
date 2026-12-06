"""PR 479 round 2: a store without the pin generation column."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

from deploy_workflow.market_file import MarketIssuer
from react_frontend import market


def test_a_pre_459_store_without_the_pin_generation_column_is_migrated(tmp_path: Path) -> None:
    desk = market.Desk(tmp_path)
    desk.update_pinned_signal_identities((MarketIssuer("a", "A"),), generation=7, epoch="e1")
    with closing(sqlite3.connect(tmp_path / "_engine" / "market.sqlite")) as db:
        db.execute("ALTER TABLE state DROP COLUMN pinned_signal_generation")
        db.commit()
    fresh = market.Desk(tmp_path)
    fresh.update_pinned_signal_identities((MarketIssuer("b", "B"),), generation=8, epoch="e1")
    assert [i.key for i in fresh.pinned_signal_identities()] == ["b"]
