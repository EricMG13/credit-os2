"""A corrupt market-store row must not stop the screens evaluator (owner items F-K1 to F-K5').

The wiring is real: a `market.Desk` over a real market file whose stored `retained` and `options`
rows are then damaged with sqlite3 directly, the real `screens.probe` / `inputs`, and the real
`coverage.coverage`. Any malformed part of a stored read is an outage (no partial read); the
expected messages and counts are written by hand from the owner items' answer key."""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from test_screens_signal_outage import _skips, _World

from react_frontend import coverage, market, screens

RETAINED = "retained"
OPTIONS = "options"
MARKET_STORE_LINE = "the market store could not be read"


def _retained_row(world: _World) -> tuple[str, str, str]:
    with closing(sqlite3.connect(world.desk._store)) as db:
        path, read_at, rows_json = db.execute(
            "SELECT path, read_at, rows_json FROM retained"
        ).fetchone()
    return str(path), str(read_at), str(rows_json)


def _set_retained(world: _World, read_at: str | None = None, rows_json: str | None = None) -> None:
    path, good_at, good_rows = _retained_row(world)
    with closing(sqlite3.connect(world.desk._store)) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO retained (id, path, read_at, rows_json) VALUES (1, ?, ?, ?)",
            (path, read_at or good_at, rows_json or good_rows),
        )


def _set_options(world: _World, change: dict[str, Any] | str) -> None:
    with closing(sqlite3.connect(world.desk._store)) as db, db:
        (value,) = db.execute("SELECT value FROM options").fetchone()
        new = change if isinstance(change, str) else json.dumps({**json.loads(value), **change})
        db.execute("UPDATE options SET value = ? WHERE id = 1", (new,))


def _entries(world: _World) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads(_retained_row(world)[2])
    return entries


def _without(entry: dict[str, Any], key: str) -> dict[str, Any]:
    return {**entry, "values": {k: v for k, v in entry["values"].items() if k != key}}


def _damage(world: _World, shape: str) -> None:
    rows = _entries(world)
    damaged: dict[str, Any] = {
        "bad read_at": lambda: _set_retained(world, read_at="not a time"),
        "naive read_at": lambda: _set_retained(world, read_at="2026-12-01T12:00:00"),
        "rows not json": lambda: _set_retained(world, rows_json="{"),
        "rows object": lambda: _set_retained(world, rows_json="{}"),
        "rows null": lambda: _set_retained(world, rows_json="null"),
        "rows string": lambda: _set_retained(world, rows_json='"abc"'),
        "rows hold a non-dict": lambda: _set_retained(world, rows_json=json.dumps([*rows, 5])),
        "entry lacks values": lambda: _set_retained(
            world, rows_json=json.dumps([rows[0], {"line": 7}, *rows[1:]])
        ),
        "entry lacks line": lambda: _set_retained(
            world, rows_json=json.dumps([{"values": rows[0]["values"]}, *rows[1:]])
        ),
        "entry lacks issuer": lambda: _set_retained(
            world, rows_json=json.dumps([_without(rows[0], "issuer"), *rows[1:]])
        ),
        "entry lacks instrument": lambda: _set_retained(
            world, rows_json=json.dumps([_without(rows[0], "instrument"), *rows[1:]])
        ),
        "entry value not a string": lambda: _set_retained(
            world,
            rows_json=json.dumps([{**rows[0], "values": {**rows[0]["values"], "price": 5}}]),
        ),
        "options not json": lambda: _set_options(world, "{"),
        "options bands a list": lambda: _set_options(world, {"bands": [1, 2]}),
        "options interval a string": lambda: _set_options(world, {"interval_minutes": "60"}),
    }
    damaged[shape]()


SHAPES = [
    "bad read_at",
    "naive read_at",
    "rows not json",
    "rows object",
    "rows null",
    "rows string",
    "rows hold a non-dict",
    "entry lacks values",
    "entry lacks line",
    "entry lacks issuer",
    "entry lacks instrument",
    "entry value not a string",
    "options not json",
    "options bands a list",
    "options interval a string",
]


def _healthy(world: _World, caplog: pytest.LogCaptureFixture) -> dict[str, Any]:
    world.evaluator.tick()  # baselines for P, N and M
    rows = world.baseline_rows()
    assert len(rows) == 3
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    return rows


@pytest.mark.parametrize("shape", SHAPES)
def test_a_corrupt_stored_market_read_is_an_outage_not_a_halt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, shape: str
) -> None:
    """F-K1 to F-K3 and the M2 shapes. The probe returns a string, P is evaluated, M is skipped
    with a stated reason and its baseline row is byte-identical, the Coverage reply says the
    market is unavailable, and three ticks log at most one traceback and nothing after the first."""
    world = _World(tmp_path, monkeypatch)
    before = _healthy(world, caplog)
    _damage(world, shape)
    assert isinstance(screens.probe(world.sources), str)
    reply = coverage.coverage(world.publication, desk=world.desk, signal_root=world.root)
    assert reply["market"] is None and reply["marketError"] == "market data unavailable"
    world.add_viasat()  # P is the screen that shows the pass ran: a member joins in the outage
    assert world.evaluator.tick() == 1
    assert world.messages() == ["VIASAT INC entered P"]
    after = world.baseline_rows()
    assert after[world.ids["M"]] == before[world.ids["M"]]
    assert after[world.ids["P"]] != before[world.ids["P"]]
    skip = _skips(caplog, world.ids["M"])
    assert len(skip) == 1 and skip[0].levelno == logging.WARNING
    assert MARKET_STORE_LINE in skip[0].getMessage()
    assert not _skips(caplog, world.ids["P"])
    assert not [r for r in caplog.records if r.name == "react_frontend.screens" and r.levelno > 30]
    first = len(caplog.records)
    assert world.evaluator.tick() == 0 and world.evaluator.tick() == 0  # ticks 2 and 3
    assert not [r for r in caplog.records[first:] if r.levelno >= logging.INFO]
    traced = [r for r in caplog.records if MARKET_STORE_LINE in r.getMessage() and r.exc_info]
    assert len(traced) <= 1  # one traceback per desk streak, not one per tick or per read


@pytest.mark.parametrize("read", ["snapshot", "bands"])
def test_the_desk_names_a_corrupt_store_with_its_cause(tmp_path: Path, read: str) -> None:
    """The desk's reads raise one named error, never a bare ValueError/KeyError, cause chained."""
    from test_coverage_service import _desk

    desk = _desk(tmp_path, read=True)
    with closing(sqlite3.connect(desk._store)) as db, db:
        db.execute("UPDATE options SET value = '{'")
        db.execute("UPDATE retained SET rows_json = '{'")
    with pytest.raises(market.MarketStoreCorrupt) as raised:
        getattr(desk, read)()
    assert raised.value.__cause__ is not None
    assert not isinstance(raised.value, (OSError, sqlite3.Error, ValueError))


def test_a_market_crossing_during_the_outage_is_told_once_on_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """F-K5': the outage ticks raise nothing and P is evaluated during them (H4); once a valid
    retained row is back, the crossing that M's members made meanwhile is told exactly once."""
    world = _World(tmp_path, monkeypatch)
    _, good_at, real = _retained_row(world)  # the file's own ratings are B: nobody is in M (BB) yet
    upgraded = json.dumps(
        [
            {**entry, "values": {**entry["values"], "moodys": "Ba2", "sp": "BB", "fitch": ""}}
            for entry in json.loads(real)
        ]
    )
    before = _healthy(world, caplog)
    _set_retained(world, read_at="not a time")
    world.add_viasat()
    assert world.evaluator.tick() == 1 and world.messages() == ["VIASAT INC entered P"]
    assert world.baseline_rows()[world.ids["M"]] == before[world.ids["M"]]
    _set_retained(world, read_at=good_at, rows_json=upgraded)  # valid again: members rate BB
    told_now = world.evaluator.tick()
    told = [m for m in world.messages() if m.endswith("entered M")]
    assert told_now == len(told) >= 1 and len(set(told)) == len(told)
    assert world.evaluator.tick() == 0 and len(world.messages()) == 1 + len(told)  # not twice
