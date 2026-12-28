"""A corrupt market-store row must not stop the screens evaluator (owner items F-K1 to F-K5').

Re-keyed onto store v2 (G-21, C-S4-T5b-1): the old flat store's `retained` table is gone, so the
damage goes to v2's `options`, `tabs` and `state` tables. The wiring is real: a `market.Desk` over
a real RV book, whose stored rows are then damaged with sqlite3 directly, the real
`screens.probe` / `inputs`, and the real `coverage.coverage`. Any malformed part of a stored read
is an outage (no partial read); the expected messages and counts are written by hand from the
owner items' answer key. The desk converts `MarketStoreCorrupt` and any undecodable stored value
into `market._BookUndecodable` (a `sqlite3.DatabaseError`, `_decoding`, section 3.1)."""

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

MARKET_STORE_LINE = "the market store could not be read"
# The tab the test book rates (lines 17 and 18 hold "B1 / B"); its rows are what M reads.
RATED_TAB = "telecoms"


def _tab_row(world: _World) -> tuple[str, str, int]:
    with closing(sqlite3.connect(world.desk._store)) as db:
        rows_json, headers_json, kept = db.execute(
            "SELECT rows_json, headers_json, kept FROM tabs WHERE tab = ?", (RATED_TAB,)
        ).fetchone()
    return str(rows_json), str(headers_json), int(kept)


def _bump_book(db: sqlite3.Connection) -> None:
    """The desk caches a decoded book by (path, read_at, book_version); a stored read that
    changes bumps the version, so the next snapshot decodes the stored tabs again."""
    db.execute("UPDATE state SET book_version = book_version + 1 WHERE id = 1")


def _set_tab(
    world: _World,
    rows_json: str | None = None,
    headers_json: str | None = None,
    kept: int | None = None,
) -> None:
    good_rows, good_headers, good_kept = _tab_row(world)
    with closing(sqlite3.connect(world.desk._store)) as db, db:
        db.execute(
            "UPDATE tabs SET rows_json = ?, headers_json = ?, kept = ? WHERE tab = ?",
            (
                rows_json or good_rows,
                headers_json or good_headers,
                good_kept if kept is None else kept,
                RATED_TAB,
            ),
        )
        _bump_book(db)


def _set_read_at(world: _World, read_at: str) -> None:
    with closing(sqlite3.connect(world.desk._store)) as db, db:
        db.execute("UPDATE state SET book_read_at = ? WHERE id = 1", (read_at,))
        _bump_book(db)


def _set_options(world: _World, change: dict[str, Any] | str) -> None:
    with closing(sqlite3.connect(world.desk._store)) as db, db:
        (value,) = db.execute("SELECT value FROM options").fetchone()
        new = change if isinstance(change, str) else json.dumps({**json.loads(value), **change})
        db.execute("UPDATE options SET value = ? WHERE id = 1", (new,))


def _entries(world: _World) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = json.loads(_tab_row(world)[0])
    return entries


def _damage(world: _World, shape: str) -> None:
    rows = _entries(world)
    damaged: dict[str, Any] = {
        "bad read_at": lambda: _set_read_at(world, "not a time"),
        "naive read_at": lambda: _set_read_at(world, "2026-12-01T12:00:00"),
        "rows not json": lambda: _set_tab(world, rows_json="{"),
        "rows object": lambda: _set_tab(world, rows_json="{}"),
        "rows null": lambda: _set_tab(world, rows_json="null"),
        "rows string": lambda: _set_tab(world, rows_json='"abc"'),
        "rows hold a non-dict": lambda: _set_tab(world, rows_json=json.dumps([*rows, 5])),
        "entry lacks values": lambda: _set_tab(
            world, rows_json=json.dumps([rows[0], {"line": 7}, *rows[1:]])
        ),
        "entry lacks line": lambda: _set_tab(
            world, rows_json=json.dumps([{"values": rows[0]["values"]}, *rows[1:]])
        ),
        "headers not json": lambda: _set_tab(world, headers_json="{"),
        "kept not 0 or 1": lambda: _set_tab(world, kept=2),
        "cell value not a stored list": lambda: _set_tab(
            world,
            rows_json=json.dumps([{**rows[0], "values": {**rows[0]["values"], "Bid": 5}}]),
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
    "headers not json",
    "kept not 0 or 1",
    "cell value not a stored list",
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
# G-21 (C-S4-T5b-1): v2 keys the damage on tabs/state/options; outcome assertions unchanged.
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


@pytest.mark.parametrize(
    ("marker", "cell"),
    [
        ("true", ["n", "400"]),
        (True, None),
        (True, ["s", "400"]),
        (True, ["x", "4.00%"]),
        (True, ["n", "400", "unreadable"]),
    ],
)
def test_the_desk_rejects_a_malformed_discount_margin_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, marker: object, cell: list[str] | None
) -> None:
    world = _World(tmp_path, monkeypatch)
    rows = _entries(world)
    entry = rows[0]
    entry["mid_3y_dm_non_percent"] = marker
    if cell is None:
        entry["values"].pop("Mid 3Y DM", None)
    else:
        entry["values"]["Mid 3Y DM"] = cell
    _set_tab(world, rows_json=json.dumps(rows))

    with pytest.raises(market._BookUndecodable):
        world.desk.snapshot()


@pytest.mark.parametrize("read", ["snapshot", "bands"])
# G-21 (C-S4-T5b-1): the desk now raises _BookUndecodable (a DatabaseError), cause still chained.
def test_the_desk_names_a_corrupt_store_with_its_cause(tmp_path: Path, read: str) -> None:
    """The desk's reads raise one named error, never a bare ValueError/KeyError, cause chained.
    Changed from MarketStoreCorrupt: `_decoding` converts it into `_BookUndecodable`, a
    sqlite3.DatabaseError, chained to the options reader's MarketStoreCorrupt."""
    from test_coverage_service import _desk

    desk = _desk(tmp_path, read=True)
    with closing(sqlite3.connect(desk._store)) as db, db:
        db.execute("UPDATE options SET value = '{'")
        db.execute("UPDATE tabs SET rows_json = '{'")
    with pytest.raises(market._BookUndecodable) as raised:
        getattr(desk, read)()
    assert isinstance(raised.value, sqlite3.DatabaseError)
    assert isinstance(raised.value.__cause__, market.MarketStoreCorrupt)
    assert raised.value.__cause__.__cause__ is not None  # and that one chains the parse error
    assert not isinstance(raised.value, (OSError, ValueError, market.MarketStoreCorrupt))


# G-21 (C-S4-T5b-1): the damage and the recovery are keyed on v2's state and tabs rows.
def test_a_market_crossing_during_the_outage_is_told_once_on_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """F-K5': the outage ticks raise nothing and P is evaluated during them (H4); once a valid
    stored read is back, the crossing that M's members made meanwhile is told exactly once."""
    world = _World(tmp_path, monkeypatch)
    real = _tab_row(world)[0]  # the file's own ratings are B: nobody is in M (BB) yet
    upgraded = json.dumps(
        [
            {
                **entry,
                "values": {
                    **entry["values"],
                    **({"Rating": ["s", "Ba2 / BB"]} if entry["values"].get("Rating") else {}),
                },
            }
            for entry in json.loads(real)
        ]
    )
    before = _healthy(world, caplog)
    _set_read_at(world, "not a time")
    world.add_viasat()
    assert world.evaluator.tick() == 1 and world.messages() == ["VIASAT INC entered P"]
    assert world.baseline_rows()[world.ids["M"]] == before[world.ids["M"]]
    _set_read_at(world, "2026-12-01T12:00:00+00:00")  # valid again
    _set_tab(world, rows_json=upgraded)  # members rate BB
    told_now = world.evaluator.tick()
    told = [m for m in world.messages() if m.endswith("entered M")]
    assert told_now == len(told) >= 1 and len(set(told)) == len(told)
    assert world.evaluator.tick() == 0 and len(world.messages()) == 1 + len(told)  # not twice
