"""PR 479 round 2: a purge always compacts."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from test_pr458_low_findings import _book, _row, _VacuumFails

from deploy_workflow import rv_book
from react_frontend import market


def _replaced_desk(root: Path, monkeypatch: pytest.MonkeyPatch, mark: str) -> market.Desk:
    phase = ["first"]
    day = [date(2026, 9, 30)]

    def read(_p: object, *, read_at: datetime | None = None) -> Any:
        stamp = datetime(day[0].year, day[0].month, day[0].day, 12, tzinfo=UTC)
        if phase[0] == "marker":
            rows = tuple(
                _row(3 + i, f"{mark}{i:04d}", "320", figi=f"BBG{i:09d}") for i in range(300)
            )
        else:
            rows = (_row(3, "Alpha", "320", figi="BBG000ALPHA1"),)
        return _book(day[0], stamp, rows)

    monkeypatch.setattr(rv_book, "read_rv_book", read)
    tick = [datetime(2026, 9, 30, 12, tzinfo=UTC)]
    xlsx = root / "rv.xlsx"
    xlsx.write_bytes(b"placeholder")
    desk = market.Desk(root, clock=lambda: tick[0])
    desk.configure(market.Options(path=str(xlsx), interval_minutes=15, enabled=True))
    desk.refresh_due()
    desk.set_retain_history(True)
    day[0] = date(2026, 12, 5)
    phase[0], tick[0] = "marker", datetime(2026, 12, 5, 10, tzinfo=UTC)
    desk.refresh_due()
    phase[0], tick[0] = "alpha", datetime(2026, 12, 5, 16, tzinfo=UTC)
    desk.refresh_due()
    return desk


def _residual(root: Path, mark: str) -> int:
    files = (root / "_engine").glob("market.sqlite*")
    return sum(p.read_bytes().count(mark.encode()) for p in files)


def test_a_purge_after_a_restart_still_compacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mark = "ZEBRAREPLACEDSNAPSHOT"
    desk = _replaced_desk(tmp_path, monkeypatch, mark)
    real = sqlite3.connect
    monkeypatch.setattr(
        market.sqlite3, "connect", lambda *a, **k: real(*a, **k, factory=_VacuumFails)
    )
    desk.purge_history()  # compaction fails and is lost with this process
    monkeypatch.setattr(market.sqlite3, "connect", real)
    assert _residual(tmp_path, mark) > 0
    market.Desk(tmp_path).purge_history()  # a fresh desk, an empty history
    assert _residual(tmp_path, mark) == 0
