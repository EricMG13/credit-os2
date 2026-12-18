"""SIGNAL-Q-023: the real bound on a filing fetch's wait after the clock is set back.

A stored slot at most REWOUND ahead of the clock is a legitimate lead (another process), so it is
waited for; one further ahead is passed over. The wait is therefore at most REWOUND + SPACING."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from deploy_workflow.signal import filings
from deploy_workflow.signal.store import open_db


class FakePace(filings.Pace):
    def __init__(self, now: float) -> None:
        self.now = now
        self.waits: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    held = open_db(tmp_path)
    yield held
    held.close()


def test_a_clock_set_back_within_the_tolerance_waits_at_most_rewound_plus_spacing(db):
    ahead, back = FakePace(5000.0), FakePace(5000.0 - 250.0)
    filings.claim_slot(db, ahead)
    filings.claim_slot(db, back)
    assert 1.0 < back.waits[0] <= filings.REWOUND + filings.SPACING


def test_a_clock_set_back_past_the_tolerance_is_passed_over(db):
    ahead, back = FakePace(5000.0), FakePace(5000.0 - 3600.0)
    filings.claim_slot(db, ahead)
    filings.claim_slot(db, back)
    assert back.waits == [0.0]
