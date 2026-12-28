"""S4 T5b, amended P-7 (C-S4-P7a, C-S4-P7b): how screens handle the cut-over to the RV book.

The answer key, written before the build. The rule, as ruled by the lead coordinator:

* P7a. At the cut-over the reset covers only a market-reading screen's market-derived
  membership. The old baseline's publication `values` (level crossings) and `stories` (Signal
  stories) stay compared, so they still notify across the cut-over.
* P7b-ii. The reset is per issuer. An issuer's first KNOWN market-derived membership (the first
  read in which it is matched) is its baseline and notifies nothing; changes after that notify.
  While an issuer's market inputs are unknown (unmatched, or the book unread) it keeps its last
  known membership and emits no enter and no leave: unknown is not out. Each issuer's reset ends
  at its own first known read.
* P7b-i. The screens fingerprint (`probe`) includes the desk's `catalog_version`, so an alias,
  mapping or clear-binding edit is evaluated on the next pass, not at the next hourly tick.

Everything runs over a real `Desk` reading a workbook built by `build_rv_book`; no network (the
OpenFIGI check is patched out). The expected notification texts are written by hand in the notes'
own wording. "Membership as reported" is the stored baseline's `members` list, the shape the
screens notifications page already reads; no new storage is assumed.

Telecoms fixture facts the expectations rest on (read date 2026-12-01, so "under 3 years" means a
maturity before 2029-12-01): Kestrel Ridge Finco Inc (the Northbridge alias) holds line 17,
maturing 07-Nov-27, and line 18, maturing 28-Jan-33; Dralaum Finco Inc (the VIASAT alias) holds
line 9, maturing 29-Nov-28.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from rv_book_workbook import build_rv_book
from test_screens_membership import LEV, _fact, _Hour, _reply, _screen

from deploy_workflow import openfigi_check
from deploy_workflow.accounts.screens import Store
from react_frontend import coverage, market, screens
from react_frontend.market import Desk, Options

NB, VS = "id:northbridge", "id:vsat"
NB_NAME, VS_NAME = "Northbridge Synthetic Group", "VIASAT INC"
KESTREL = "Kestrel Ridge Finco Inc"
DRALAUM = "Dralaum Finco Inc"
NB_ALIAS = {"name": NB_NAME, "borrower_name": KESTREL}
VS_ALIAS = {"name": VS_NAME, "borrower_name": DRALAUM}
T0 = datetime(2026, 11, 20, 9, tzinfo=UTC)
NOW = datetime(2026, 12, 1, 9, tzinfo=UTC)
FAR = date(2033, 1, 1)  # a maturity over five years from the read date
KESTREL_17 = 15  # data-row index of telecoms line 17 (its maturity is 07-Nov-27)
DRALAUM_9 = 7  # data-row index of telecoms line 9 (its maturity is 29-Nov-28)
NB_ONLY_LATE = {"telecoms": {(KESTREL_17, "Maturity"): FAR}}  # Northbridge: only line 18 left
VS_LATE = {"telecoms": {(DRALAUM_9, "Maturity"): FAR}}  # VIASAT: its one line is over 5 years


@pytest.fixture(autouse=True)
def _no_openfigi(monkeypatch: pytest.MonkeyPatch) -> None:
    """The OpenFIGI check never reaches the network."""

    def refused(*_: Any, **__: Any) -> Any:
        raise AssertionError("the answer key must not call OpenFIGI")

    monkeypatch.setattr(openfigi_check, "_post", refused)


def _publication() -> dict[str, Any]:
    from test_coverage_service import _publication as built

    return built()


class _Rig:
    """The evaluator's real inputs: a `Desk` over built books, the coverage reply and the
    Signal-free News the test passes. Publication figures (net leverage) are added to the reply
    by the test, as the admitted publication would carry them; the market side is the desk's."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp = tmp_path
        self.clock = datetime(2026, 12, 1, 12, tzinfo=UTC)
        self.desk = Desk(tmp_path / "desk", lambda: self.clock)
        self.books = tmp_path / "books"
        self.books.mkdir()
        self.reads = 0
        self.publication = _publication()
        self.figures: dict[str, str] = {}  # issuer key -> net leverage text
        accounts = tmp_path / "accounts"
        accounts.mkdir()
        self.store = Store(accounts)
        self.sources = screens.Sources(
            scope=lambda: self.publication,
            library=lambda: screens.library_issuers(
                market.issuer_identities(self.publication, None)
            ),
            coverage=self._coverage,
            desk=self.desk,
            read_at=lambda: self.desk.snapshot().read_at,
            signal_root=None,
            publication=tmp_path / "data.js",
        )
        monkeypatch.setattr(screens, "datetime", _Hour)  # the hour of `probe` is pinned to NOW
        self.evaluator = screens.Evaluator(
            self.store,
            lambda: screens.probe(self.sources),
            lambda: screens.inputs(self.sources),
            lambda: NOW,
        )

    def _coverage(self, scope: Any, *, desk: Any, signal_root: Any) -> dict[str, Any] | None:
        reply = coverage.coverage(scope, desk=desk, signal_root=signal_root)
        if reply is None:
            return None
        facts = [_fact(LEV, key, text) for key, text in self.figures.items()]
        return {**reply, **{k: v for k, v in _reply(facts).items() if k != "issuers"}}

    def read(self, edits: dict[str, Any] | None = None) -> None:
        """A new RV book read two hours after the last one (telecoms lines 17 and 18 are rated)."""
        self.reads += 1
        self.clock += timedelta(hours=2)
        rated = {(row, "Ratings"): "B1 / B" for row in (15, 16)}
        book = build_rv_book(
            self.books / f"book-{self.reads}.xlsx",
            edits={"telecoms": {**rated, **(edits or {}).get("telecoms", {})}},
        )
        self.desk.configure(Options(path=str(book), interval_minutes=60, enabled=True))
        self.desk.refresh_due()
        assert self.desk.snapshot().read_at == self.clock.isoformat()  # the fixture read happened

    def add(self, screen: dict[str, Any], name: str = "S") -> str:
        record = {**screen, "name": name, "view": "grid", "columns": ["a"], "sort": None}
        return str(
            self.store.create(1, admin=False, record={**record, "shared": False}, now=T0)["id"]
        )

    def run(self, news: dict[str, Any] | None = None, now: datetime = NOW) -> int:
        """One evaluation pass over the live inputs (no fingerprint gate); notifications stored."""
        reply, found = screens.inputs(self.sources)
        return screens.evaluate_all(self.store, reply, found if news is None else news, now)

    def messages(self) -> list[str]:
        return sorted(n["message"] for n in self.store.notifications(1))

    def baseline(self) -> dict[str, Any]:
        (item,) = self.store.to_evaluate()
        return item["baseline"]

    def members(self) -> list[str]:
        return sorted(self.baseline()["members"])

    def as_written_before_the_cut_over(self, members: dict[str, str] | None = None) -> None:
        """Rewrite the stored baseline as the flat-file build wrote it: no `feed` mark, and when
        `members` is given (issuer key -> name) those members."""
        with closing(sqlite3.connect(self.store._path)) as db, db:
            for screen_id, state in db.execute("SELECT screen_id, state FROM baselines").fetchall():
                old = {k: v for k, v in json.loads(state).items() if k != "feed"}
                if members is not None:
                    old["members"], old["names"] = sorted(members), dict(sorted(members.items()))
                db.execute(
                    "UPDATE baselines SET state = ? WHERE screen_id = ?",
                    (json.dumps(old), screen_id),
                )

    def corrupt_read_at(self) -> None:
        """The stored book's read time is not a time: the market store is unreadable."""
        with closing(sqlite3.connect(self.desk._store)) as db, db:
            db.execute("UPDATE state SET book_read_at = 'not a time' WHERE id = 1")
            db.execute("UPDATE state SET book_version = book_version + 1 WHERE id = 1")


def _tenor_screen() -> dict[str, Any]:
    """Reads the market: an issuer is a member while it holds an instrument under 3 years."""
    return _screen(tenor=["under 3 years"])


def _story_news(*ids: int) -> dict[str, Any]:
    return {
        NB: {
            "count7d": len(ids),
            "stories": [
                {"id": n, "headline": f"Refinancing talks {n}", "date": "2026-11-30T08:00:00+00:00"}
                for n in ids
            ],
        }
    }


def _all_notifications(screen: dict[str, Any], *, news: bool = True) -> dict[str, Any]:
    """Membership, a net leverage level and (unless `news` is False) Signal stories."""
    return {
        **screen,
        "notify": {
            "membership": True,
            "levels": [{"field": LEV, "op": "below", "level": "4.0"}],
            "news": news,
        },
    }


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Rig:
    return _Rig(tmp_path, monkeypatch)


# ---------------------------------------------------------------- 1. P7a: what the reset spares


def test_the_cut_over_notifies_a_publication_level_and_a_signal_story_but_resets_no_membership(
    rig: _Rig,
) -> None:
    """Probe p1. The old baseline has Northbridge as a member, net leverage 4.5 and story 1. The
    first RV read finds net leverage 3.5 and a new story 2: both are not market-derived, so both
    tell, exactly as with a feed-marked baseline. The membership is unchanged, so nothing enters
    or leaves."""
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.figures = {NB: "4.5"}
    rig.add(_all_notifications(_tenor_screen()))
    assert rig.run(_story_news(1), now=T0) == 0  # the baseline
    rig.as_written_before_the_cut_over()  # now an old, pre-cut-over baseline

    rig.figures = {NB: "3.5"}
    told = rig.run(_story_news(1, 2), now=NOW)

    assert rig.messages() == [
        "Northbridge Synthetic Group has a new Signal story: Refinancing talks 2",
        "net leverage 3.5, crossed below 4.0",
    ]
    assert told == 2
    assert rig.members() == [NB]


def test_the_cut_over_adds_no_membership_note_for_a_first_known_member_but_tells_the_level(
    rig: _Rig,
) -> None:
    """The same cut-over when the old baseline did not hold Northbridge: its first known read is
    its baseline (P7b-ii), so no "entered"; the level crossing still tells (P7a)."""
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.figures = {NB: "4.5"}
    rig.add(_all_notifications(_tenor_screen()))
    rig.run(_story_news(1), now=T0)
    rig.as_written_before_the_cut_over(members={})  # the flat-file build held no member
    rig.figures = {NB: "3.5"}

    rig.run(_story_news(1), now=NOW)

    assert rig.messages() == ["net leverage 3.5, crossed below 4.0"]
    assert rig.members() == [NB]


# ---------------------------------------------------------------- 2. P7b-ii: unknown is not out


def test_an_unmatched_issuer_keeps_its_old_membership_and_a_later_alias_baselines_it_silently(
    rig: _Rig,
) -> None:
    """Probe p2. The old baseline holds Northbridge. The first read arrives before any alias, so
    Northbridge is unmatched: no note, and it is still a member. The alias then makes it known:
    that read is its baseline, so no "entered"."""
    rig.read()  # the book is read; no alias yet
    rig.add(_tenor_screen())
    rig.run(now=T0)
    rig.as_written_before_the_cut_over(members={NB: NB_NAME})

    assert rig.run() == 0
    assert rig.messages() == []
    assert rig.members() == [NB]  # unknown is not out

    rig.desk.set_aliases([NB_ALIAS])  # catalog_version moves; the same hour, no new read
    assert rig.run() == 0
    assert rig.messages() == []
    assert rig.members() == [NB]


def test_the_first_known_read_that_says_not_a_member_is_silent_too_and_then_drops_the_issuer(
    rig: _Rig,
) -> None:
    """Probe p2, the other way: after the alias Northbridge holds no instrument under 3 years.
    That first known read is its baseline, so no "left"; it is simply not a member from then on."""
    rig.read(edits=NB_ONLY_LATE)  # line 17 matures over 5 years from the start
    rig.add(_tenor_screen())
    rig.run(now=T0)
    rig.as_written_before_the_cut_over(members={NB: NB_NAME})

    assert rig.run() == 0
    assert rig.members() == [NB]  # unmatched: held

    rig.desk.set_aliases([NB_ALIAS])
    assert rig.run() == 0
    assert rig.messages() == []  # no "left": it was the first known read
    assert rig.members() == []


# ---------------------------------------------------------------- 3. P7b-i: prompt re-evaluation


@pytest.mark.parametrize(
    "edit",
    [
        lambda desk: desk.set_aliases([NB_ALIAS]),
        lambda desk: desk.set_mapping([]),
        lambda desk: desk.clear_binding(NB),
    ],
    ids=["alias", "mapping", "clear-binding"],
)
def test_a_catalogue_edit_changes_the_fingerprint(rig: _Rig, edit: Any) -> None:
    rig.read()
    before = screens.probe(rig.sources)
    assert screens.probe(rig.sources) == before  # nothing else moves it (the hour is pinned)
    edit(rig.desk)
    assert screens.probe(rig.sources) != before


def test_an_alias_edit_is_evaluated_on_the_next_tick_in_the_same_hour(rig: _Rig) -> None:
    """The evaluator's own tick, no new read and no new hour: the alias edit alone re-evaluates.
    The publication figure that moved with it (not part of the fingerprint) shows the pass ran."""
    rig.read()
    rig.figures = {NB: "4.5"}
    rig.add(_all_notifications(_tenor_screen(), news=False))  # no Signal in this rig
    rig.evaluator.tick()  # the baseline; Northbridge is unmatched
    assert rig.evaluator.tick() == 0  # the inputs are unchanged

    rig.desk.set_aliases([NB_ALIAS])
    rig.figures = {NB: "3.5"}

    assert rig.evaluator.tick() == 1
    assert rig.messages() == ["net leverage 3.5, crossed below 4.0"]


# ---------------------------------------------------------------- 4. a genuine later change tells


def test_a_change_after_the_first_known_read_tells_leaving_and_entering(rig: _Rig) -> None:
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.add(_tenor_screen())
    rig.run(now=T0)  # the first known read: Northbridge is a member, silently
    assert rig.messages() == []

    rig.read(edits=NB_ONLY_LATE)  # line 17 now matures over 5 years: no instrument under 3 years
    assert rig.run() == 1
    assert rig.messages() == ["Northbridge Synthetic Group left S"]
    assert rig.members() == []

    rig.read()  # line 17 is back under 3 years
    assert rig.run() == 1
    assert rig.messages() == [
        "Northbridge Synthetic Group entered S",
        "Northbridge Synthetic Group left S",
    ]
    assert rig.members() == [NB]


def test_a_change_after_the_cut_over_reads_tells_from_the_old_baselines_issuer(rig: _Rig) -> None:
    """From an old baseline: the cut-over read is silent, the read after it tells."""
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.add(_tenor_screen())
    rig.run(now=T0)
    rig.as_written_before_the_cut_over()
    assert rig.run() == 0

    rig.read(edits=NB_ONLY_LATE)
    assert rig.run() == 1
    assert rig.messages() == ["Northbridge Synthetic Group left S"]


# ---------------------------------------------------------------- 5. unmatched later stays quiet


def test_an_issuer_that_becomes_unmatched_keeps_its_membership_and_rematching_is_quiet(
    rig: _Rig,
) -> None:
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.add(_tenor_screen())
    rig.run(now=T0)
    assert rig.members() == [NB]

    rig.desk.set_aliases([])  # no alias and a cleared binding: no name matches the book
    rig.desk.clear_binding(NB)
    assert rig.run() == 0
    assert rig.messages() == []  # no "left": unknown is not out
    assert rig.members() == [NB]

    rig.desk.set_aliases([NB_ALIAS])  # matched again, the same membership
    assert rig.run() == 0
    assert rig.messages() == []
    assert rig.members() == [NB]


def test_an_issuer_that_was_not_a_member_and_becomes_unmatched_does_not_enter_either(
    rig: _Rig,
) -> None:
    rig.desk.set_aliases([NB_ALIAS])
    rig.read(edits=NB_ONLY_LATE)
    rig.add(_tenor_screen())
    rig.run(now=T0)
    assert rig.members() == []

    rig.desk.set_aliases([])
    rig.desk.clear_binding(NB)
    rig.run()
    rig.desk.set_aliases([NB_ALIAS])
    rig.run()
    assert rig.messages() == []
    assert rig.members() == []


# ---------------------------------------------------------------- 6. the book unread


def test_an_unreadable_market_store_with_an_old_baseline_emits_nothing_and_keeps_it(
    rig: _Rig,
) -> None:
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.add(_tenor_screen())
    rig.run(now=T0)
    rig.as_written_before_the_cut_over(members={NB: NB_NAME})
    old = rig.baseline()
    rig.corrupt_read_at()  # the market is unreadable again: the same as an unread book

    assert rig.run() == 0
    assert rig.messages() == []
    assert rig.baseline() == old  # byte-for-byte: nothing recorded


def test_before_the_first_read_a_market_screen_with_an_old_baseline_emits_nothing_and_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = _Rig(tmp_path, monkeypatch)
    rig.desk.set_aliases([NB_ALIAS])
    assert rig.desk.snapshot().read_at is None  # the desk has never read a book
    screen_id = rig.add(_tenor_screen())
    (item,) = rig.store.to_evaluate()
    old = {
        "at": T0.isoformat(), "group": "FY/2024-Q3", "members": [NB], "names": {NB: NB_NAME},
        "values": {}, "stories": {},
    }  # fmt: skip
    assert rig.store.record_evaluation(screen_id, item["revision"], old, [], T0)

    assert rig.run() == 0
    assert rig.messages() == []
    assert rig.baseline() == old


# ---------------------------------------------------------------- 7. non-market screens


def test_a_screen_that_reads_no_market_behaves_as_before_the_cut_over(rig: _Rig) -> None:
    rig.desk.set_aliases([NB_ALIAS])
    rig.read()
    rig.figures = {NB: "3.9", VS: "4.1"}
    rig.add(_screen(ranges={LEV: {"min": None, "max": "4.0"}}))
    rig.run(now=T0)
    rig.as_written_before_the_cut_over()
    rig.figures = {NB: "3.9", VS: "3.5"}  # VIASAT's figure now falls inside the range

    assert rig.run() == 1
    assert rig.messages() == ["VIASAT INC entered S"]
    assert rig.members() == [NB, VS]


# ---------------------------------------------------------------- 8. once per issuer


def test_each_issuers_first_known_read_is_its_own_silent_baseline(rig: _Rig) -> None:
    """Northbridge is known at the first pass, VIASAT only at the third. VIASAT's first known
    read is silent though the screen has long had a baseline; Northbridge's change in between
    tells; and VIASAT's own later change tells."""
    rig.desk.set_aliases([NB_ALIAS])  # VIASAT has no alias yet
    rig.read()
    rig.add(_tenor_screen())
    rig.run(now=T0)
    rig.as_written_before_the_cut_over(members={})  # the flat-file build held no member

    assert rig.run() == 0  # Northbridge's first known read: silent; VIASAT unknown: held out
    assert rig.messages() == []
    assert rig.members() == [NB]

    rig.read(edits=NB_ONLY_LATE)  # Northbridge changes between the two passes
    assert rig.run() == 1
    assert rig.messages() == ["Northbridge Synthetic Group left S"]
    assert rig.members() == []

    rig.desk.set_aliases([NB_ALIAS, VS_ALIAS])  # VIASAT becomes known: a member, silently
    assert rig.run() == 0
    assert rig.messages() == ["Northbridge Synthetic Group left S"]  # nothing new
    assert rig.members() == [VS]

    rig.read(edits={"telecoms": {**NB_ONLY_LATE["telecoms"], **VS_LATE["telecoms"]}})
    assert rig.run() == 1  # VIASAT's change after its own baseline tells
    assert rig.messages() == [
        "Northbridge Synthetic Group left S",
        "VIASAT INC left S",
    ]
    assert rig.members() == []
