"""A Signal-store outage must not halt the screens evaluator (owner items E-K1 to E-K5).

The wiring is real: `screens.probe`, `screens.inputs`, `coverage.coverage`, a `market.Desk` over a
real market file and unpatched Signal reads over a real `signal.db`. The outage is a store that is
really unreadable (64 bytes of "x", or one issuer whose stored aliases are not JSON). The expected
messages and log lines are written by hand from the owner items' answer key."""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from test_coverage_service import _desk, _publication
from test_r17b_news_join import _signal, _story
from test_screens_membership import LEV, NOW, _Hour, _market_screen, _news_screen, _screen

from deploy_workflow.accounts.screens import Store
from deploy_workflow.signal import issuers, store
from react_frontend import coverage, market, screens

CORRUPT = b"x" * 64
NEWS_LINE = "the Signal store could not be read"
MARKET_LINE = "it needs market data; market data could not be read"
VIASAT_JOINS = "VIASAT INC entered P"


class _World:
    """The evaluator over real inputs. `publication` holds the Northbridge run only until
    `add_viasat`; Signal holds one issuer linked to Northbridge by name."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(screens, "datetime", _Hour)  # the hour cannot change the print
        self.root = tmp_path / "signal-root"
        self.root.mkdir()
        self.publication = _publication()
        self._viasat = (
            self.publication["catalogue"]["real"].pop(),
            self.publication["workspace"]["runs"].pop("vs1"),
        )
        self.desk = _desk(tmp_path / "desk", read=True)
        self.issuer = _signal(self.root, "Northbridge Synthetic Group")
        self.db_path = self.root / "signal" / "signal.db"
        accounts = tmp_path / "accounts"
        accounts.mkdir()
        self.store = Store(accounts)
        self.sources = screens.Sources(
            scope=lambda: self.publication,
            library=lambda: screens.library_issuers(
                market.issuer_identities(self.publication, None)
            ),
            coverage=coverage.coverage,
            desk=self.desk,
            read_at=lambda: self.desk.snapshot().read_at,
            signal_root=self.root,
            publication=tmp_path / "data.js",
        )
        self.evaluator = screens.Evaluator(
            self.store,
            lambda: screens.probe(self.sources),
            lambda: screens.inputs(self.sources),
            lambda: NOW,
        )
        self.ids = {
            "P": self.add("P", _plain_screen()),
            "N": self.add("N", _news_screen()),
            "M": self.add("M", _market_screen()),
        }

    def add(self, name: str, screen: dict[str, Any]) -> str:
        record = {**screen, "name": name, "view": "grid", "columns": ["a"], "sort": None}
        return str(
            self.store.create(1, admin=False, record={**record, "shared": False}, now=NOW)["id"]
        )

    def add_viasat(self) -> None:
        self.publication["catalogue"]["real"].append(self._viasat[0])
        self.publication["workspace"]["runs"]["vs1"] = self._viasat[1]

    def story(self, title: str) -> None:
        """A story linked to the issuer; the first one also makes the source."""
        at = (NOW - timedelta(minutes=10)).isoformat()
        with closing(store.open_db(self.root)) as db, db:
            found = db.execute("SELECT max(id) FROM sources").fetchone()[0]
            if found is None:
                _story(self.root, self.issuer, title, NOW - timedelta(minutes=10))
                return
            cur = db.execute(
                "INSERT INTO stories(source_id, title, link, link_key, title_key, published_at,"
                " fetched_at, summary) VALUES(?, ?, ?, ?, ?, ?, ?, '')",
                (found, title, f"https://x.example/{title}", title, title, at, at),
            )
            db.execute(
                "INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?, ?)",
                (self.issuer, int(cur.lastrowid or 0)),
            )

    def corrupt_file(self) -> bytes:
        good = self.db_path.read_bytes()
        self.db_path.write_bytes(CORRUPT)
        return good

    def corrupt_aliases(self) -> bytes:
        good = self.db_path.read_bytes()
        with closing(store.open_db(self.root)) as db, db:
            db.execute("UPDATE issuers SET aliases = '{' WHERE id = ?", (self.issuer,))
        return good

    def baseline_rows(self) -> dict[str, Any]:
        with sqlite3.connect(self.store._path) as db:
            return {r[0]: tuple(r) for r in db.execute("SELECT * FROM baselines")}

    def messages(self) -> list[str]:
        return sorted(n["message"] for n in self.store.notifications(1))


def _plain_screen() -> dict[str, Any]:
    """P: no market, no news; a membership and a level notification on a fact measure."""
    screen = _screen()
    screen["notify"] = {
        "membership": True,
        "levels": [{"field": LEV, "op": "below", "level": "4.0"}],
        "news": False,
    }
    return screen


def _skips(caplog: pytest.LogCaptureFixture, screen_id: str) -> list[logging.LogRecord]:
    return [
        r
        for r in caplog.records
        if screen_id in r.getMessage() and "was not evaluated" in r.getMessage()
    ]


def _healthy(world: _World, caplog: pytest.LogCaptureFixture) -> dict[str, Any]:
    world.story("first")
    world.evaluator.tick()  # baselines for P, N and M: N holds story 1 for Northbridge
    rows = world.baseline_rows()
    assert len(rows) == 3
    caplog.set_level(logging.DEBUG)
    caplog.clear()
    return rows


def _unreadable(world: _World, how: str) -> None:
    {"bytes": world.corrupt_file, "aliases": world.corrupt_aliases}[how]()


@pytest.mark.parametrize("how", ["bytes", "aliases"])
def test_a_signal_outage_still_evaluates_the_screens_that_need_no_signal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, how: str
) -> None:
    """E-K1 (a corrupt `signal.db`) and E-K4 (one issuer's aliases are not JSON), and E-K3 (the
    market skip's reason is true when Signal is down too)."""
    world = _World(tmp_path, monkeypatch)
    before = _healthy(world, caplog)
    _unreadable(world, how)
    world.add_viasat()  # P is the screen that shows the pass ran: a member joins during the outage
    assert world.evaluator.tick() == 1  # nothing raises; only P's notification
    assert world.messages() == [VIASAT_JOINS]
    after = world.baseline_rows()
    assert after[world.ids["N"]] == before[world.ids["N"]]  # byte-identical rows
    assert after[world.ids["M"]] == before[world.ids["M"]]
    assert after[world.ids["P"]] != before[world.ids["P"]]
    news_skip, market_skip = _skips(caplog, world.ids["N"]), _skips(caplog, world.ids["M"])
    assert len(news_skip) == len(market_skip) == 1 and not _skips(caplog, world.ids["P"])
    assert news_skip[0].levelno == market_skip[0].levelno == logging.WARNING
    assert NEWS_LINE in news_skip[0].getMessage()
    assert MARKET_LINE in market_skip[0].getMessage()
    assert not [r for r in caplog.records if r.name == "react_frontend.screens" and r.levelno > 30]
    first = len(caplog.records)
    assert world.evaluator.tick() == 0 and world.evaluator.tick() == 0  # ticks 2 and 3
    assert not [r for r in caplog.records[first:] if r.levelno >= logging.INFO]
    assert len(_skips(caplog, world.ids["N"])) == len(_skips(caplog, world.ids["M"])) == 1
    for text in ("market store could not be read", "Signal store could not be read for News"):
        traced = [r for r in caplog.records if text in r.getMessage() and r.exc_info]
        assert len(traced) <= 1  # one traceback per desk streak, not one per tick


def test_the_fingerprint_states_the_outage_and_recovery_changes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = _World(tmp_path, monkeypatch)
    _healthy(world, caplog)
    well = screens.probe(world.sources)
    good = world.corrupt_file()
    down = screens.probe(world.sources)
    assert isinstance(down, str) and down != well
    world.db_path.write_bytes(good)
    assert screens.probe(world.sources) == well


def test_a_story_published_during_the_outage_is_told_once_on_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """E-K2: the outage ticks raise nothing and P is evaluated during them (H4); on recovery N
    tells the story of the outage once and not story 1, which its baseline holds."""
    world = _World(tmp_path, monkeypatch)
    before = _healthy(world, caplog)
    world.story("second")
    saved = world.db_path.read_bytes()  # the store with story 2 in it
    world.db_path.write_bytes(CORRUPT)
    world.add_viasat()
    assert world.evaluator.tick() == 1 and world.messages() == [VIASAT_JOINS]
    assert world.evaluator.tick() == 0
    assert world.baseline_rows()[world.ids["N"]] == before[world.ids["N"]]
    world.db_path.write_bytes(saved)
    assert world.evaluator.tick() == 1
    told = [m for m in world.messages() if "new Signal story" in m]
    assert told == ["Northbridge Synthetic Group has a new Signal story: second"]
    assert world.messages().count(VIASAT_JOINS) == 1
    assert world.evaluator.tick() == 0 and len(world.messages()) == 2  # nothing told twice


def test_a_news_screen_created_during_the_outage_logs_its_skip_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """E-K5: no baseline, so every tick builds the inputs; ticks 2 and 3 log nothing at INFO or
    above, and recovery baselines the screen without inventing a notification."""
    world = _World(tmp_path, monkeypatch)
    _healthy(world, caplog)
    good = world.corrupt_file()
    world.evaluator.tick()
    n2 = world.add("N2", _news_screen())
    caplog.clear()
    world.evaluator.tick()  # the first pass over N2: its skip is logged here
    (skip,) = _skips(caplog, n2)
    assert skip.levelno == logging.WARNING and NEWS_LINE in skip.getMessage()
    caplog.clear()
    world.evaluator.tick()
    world.evaluator.tick()
    assert not [r for r in caplog.records if r.levelno >= logging.INFO]
    assert world.messages() == []
    world.db_path.write_bytes(good)
    world.evaluator.tick()
    assert n2 in world.baseline_rows()  # baselined on recovery
    assert world.messages() == []  # with no notification invented


def test_the_skip_wording_follows_which_errors_the_reply_carries(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """OI-18: only a reply with both errors changes the market reason; the T-D wording stays."""
    caplog.set_level(logging.DEBUG)
    both = {"market": None, "marketError": "market data unavailable", "newsError": "x"}
    only_market = {"market": None, "marketError": "market data unavailable"}
    only_news = {"market": None, "newsError": "news unavailable"}
    cases = [
        ("a", _market_screen(), both, None, MARKET_LINE),
        ("b", _market_screen(), only_market, {}, "it needs market data; the market store could"),
        ("c", _news_screen(), only_news, None, "it needs Signal news; " + NEWS_LINE),
        ("d", _news_screen(), {"market": None}, None, "it needs Signal news; none is available"),
    ]
    for screen_id, screen, reply, found, _ in cases:
        screens._log_skip(screen_id, screen, reply, found)
    for screen_id, _, _, _, want in cases:
        (record,) = [r for r in caplog.records if r.getMessage().startswith(f"Screen {screen_id} ")]
        assert want in record.getMessage()
    levels = {r.getMessage()[7]: r.levelno for r in caplog.records}
    assert levels == {"a": 30, "b": 30, "c": 30, "d": 20}


@pytest.mark.parametrize("aliases", ["{", '"abc"', "[1]", "null"])
def test_a_stored_alias_list_that_is_not_a_json_array_of_strings_is_a_store_error(
    tmp_path: Path, aliases: str
) -> None:
    with closing(store.open_db(tmp_path)) as db, db:
        one = issuers.add_issuer(db, issuers.Form("Acme Holdings Inc"), "Mara L")
        db.execute("UPDATE issuers SET aliases = ? WHERE id = ?", (aliases, one))
        for read in (lambda: issuers.get(db, one), lambda: issuers.every(db)):
            with pytest.raises(store.StoreError) as raised:
                read()
            assert f"issuer {one}" in str(raised.value)
            assert raised.value.__cause__ is not None


def test_a_library_read_failure_is_not_taken_for_a_signal_outage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L1: `library()` is read outside the Signal guard, so its OSError reaches the caller."""
    world = _World(tmp_path, monkeypatch)

    def broken() -> list[issuers.LibraryIssuer]:
        raise OSError("library unreadable")

    sources = dataclasses.replace(world.sources, library=broken)
    with pytest.raises(OSError, match="library unreadable"):
        screens.inputs(sources)


def test_a_signal_outage_adds_news_error_to_a_reply_that_lacks_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L2: whatever the coverage reply carries, an unreadable Signal store makes the reply state
    `newsError`, and the reply the coverage reader returned is not changed."""
    world = _World(tmp_path, monkeypatch)
    given: list[dict[str, Any]] = []

    def without_news_error(scope: Any, /, **kwargs: Any) -> dict[str, Any] | None:
        reply = coverage.coverage(scope, **kwargs)
        assert reply is not None
        reply = {k: v for k, v in reply.items() if k != "newsError"}
        given.append(reply)
        return reply

    sources = dataclasses.replace(world.sources, coverage=without_news_error)
    world.corrupt_file()
    reply, news = screens.inputs(sources)
    assert news is None and reply is not None
    assert reply["newsError"] == coverage.NEWS_UNAVAILABLE
    assert "newsError" not in given[0]
    assert reply is not given[0]
