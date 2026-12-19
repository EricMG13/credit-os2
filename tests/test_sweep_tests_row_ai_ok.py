"""TESTS-Q-023: row_ai_ok policy table."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from deploy_workflow.signal import ai_ledger


# TESTS-Q-023: approved and permitted for AI; filings and market data never go to AI.
def _row(state: str | None, kind: str, permitted: int) -> sqlite3.Row:
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        return db.execute(
            "SELECT ? AS state, ? AS source_kind, ? AS ai_permitted", (state, kind, permitted)
        ).fetchone()


@pytest.mark.parametrize(
    ("state", "kind", "permitted", "expected"),
    [
        ("approved", "news", 1, True),
        ("approved", "news", 0, False),
        ("pending", "news", 1, False),
        ("revoked", "news", 1, False),
        ("pending", "news", 0, False),
        ("approved", ai_ledger.FILING, 1, False),
        ("approved", ai_ledger.MARKET, 1, False),
        ("approved", ai_ledger.FILING, 0, False),
        ("pending", ai_ledger.FILING, 1, False),
        ("revoked", ai_ledger.MARKET, 0, False),
    ],
)
def test_row_ai_ok_table(state: str, kind: str, permitted: int, expected: bool) -> None:
    assert ai_ledger.row_ai_ok(_row(state, kind, permitted)) is expected


def test_row_ai_ok_none_row_is_false() -> None:
    assert ai_ledger.row_ai_ok(None) is False
