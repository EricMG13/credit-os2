"""Q37: a feed page and a snapshot read the topic names and the other sources of their cards in
batches, so the statement count does not grow with the number of cards."""

from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime, timedelta

from deploy_workflow.signal import feedview, snapshot, store, topics
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import add_story, open_db, propose_source, set_source_state

NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)
USER = User("Mara L", "writer")
FEED_BOUND = 6  # the page, its topic names, its newest id, the transaction's begin and end: <= 6
# the statements per snapshot were 51 (format 1) and 72 (format 2) at every size from 10 to 300
# stories, so the growth allowed is 0
SNAPSHOT_GROWTH = 0


def _source(db: sqlite3.Connection, name: str, kind: str) -> int:
    url = f"https://{name.split()[0].lower()}.example.org/f"
    if kind in store.KINDS:
        source = propose_source(db, name, kind, url, "x")
        set_source_state(db, source, "approved")
        return source
    with db:  # a filing or market source is proposed by its own command: written directly here
        cursor = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at)"
            " VALUES(?, ?, ?, 'approved', 'x', ?)",
            (name, kind, url, NOW.isoformat()),
        )
    return int(cursor.lastrowid or 0)


def _seed(root: pathlib.Path, count: int) -> sqlite3.Connection:
    """`count` stories; every 5th is also seen by a news wire, a filing and a market source
    (and once more by the wire: a folded duplicate); every 3rd matches two topics."""
    db = open_db(root)
    main = _source(db, "Main Desk", "news")
    wire = _source(db, "Wire Service", "news")
    filing = _source(db, "Edgar Filings", "filing")
    market = _source(db, "Daily Market", "market")
    for n in range(count):
        title = f"Story {n} bond" + (" rating" if n % 3 == 0 else "")
        entry = Entry(title, f"https://main.example.org/{n}", NOW - timedelta(minutes=n), "text")
        add_story(db, main, entry, NOW)
        if n % 5 == 0:
            for step, other in enumerate((wire, filing, market, wire), start=1):
                add_story(db, other, entry, NOW + timedelta(minutes=step))
    rates = topics.add_topic(db, "Rates", ["bond"], ["news"], "Mara L")
    credit = topics.add_topic(db, "Credit", ["rating"], ["news"], "Mara L")
    topics.add_topic(db, "RATES", ["bond"], ["news"], "Mara L")  # a second spelling of Rates
    topics.follow(db, "Mara L", credit)
    assert rates < credit
    for n in (1, 2, 3, 6):  # story ids are 1-based: stories 0, 1, 2 and 5
        feedview.save(db, "Mara L", n)
    return db


def _count(db: sqlite3.Connection, run):
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    try:
        out = run()
    finally:
        db.set_trace_callback(None)
    return len(seen), out


def _feed_statements(tmp_path: pathlib.Path, count: int) -> tuple[int, feedview.Page]:
    db = _seed(tmp_path / f"f{count}", count)
    return _count(db, lambda: feedview.feed(db, "Mara L", "latest"))


def _snapshot_statements(tmp_path: pathlib.Path, count: int, fmt: int) -> tuple[int, dict]:
    db = _seed(tmp_path / f"s{fmt}-{count}", count)
    n, built = _count(db, lambda: snapshot.build(db, USER, NOW + timedelta(hours=1), fmt=fmt))
    return n, built["scenes"][0]["snapshot"]


def test_a_feed_page_costs_the_same_few_statements_at_both_sizes(tmp_path: pathlib.Path) -> None:
    small, page = _feed_statements(tmp_path, 10)
    large, _ = _feed_statements(tmp_path, 60)
    assert small == large <= FEED_BOUND
    by_title = {card.title: card for card in page.cards}
    # a story matching one topic, one matching two (the followed Credit first), none of them
    # naming the second spelling RATES
    assert by_title["Story 1 bond"].topics == ("Rates",)
    assert by_title["Story 3 bond rating"].topics == ("Credit", "Rates")
    assert by_title["Story 0 bond rating"].topics == ("Credit", "Rates")
    assert by_title["Story 0 bond rating"].other_sources == 3  # wire, filing, market (folded once)


def test_a_snapshot_adds_no_statement_per_card(tmp_path: pathlib.Path) -> None:
    for fmt in (1, 2):
        small, _ = _snapshot_statements(tmp_path, 10, fmt)
        large, _ = _snapshot_statements(tmp_path, 60, fmt)
        assert large - small <= SNAPSHOT_GROWTH, (fmt, small, large)


def _stories(snap: dict) -> dict[str, dict]:
    return {story["headline"]: story for story in snap["feed"]["stories"]}


def test_a_snapshot_names_each_cards_topics_and_other_sources(tmp_path: pathlib.Path) -> None:
    _, one = _snapshot_statements(tmp_path, 10, 1)
    stories = _stories(one)
    assert stories["Story 1 bond"]["tags"] == ["Rates"]
    assert stories["Story 3 bond rating"]["tags"] == ["Credit", "Rates"]
    assert stories["Story 1 bond"]["alsoIn"] is None
    # format 1 names the news wire alone: no filing or market source
    assert stories["Story 0 bond rating"]["alsoIn"] == {
        "label": "Also in 1 other source",
        "monograms": ["WS"],
        "more": None,
    }
    _, two = _snapshot_statements(tmp_path, 10, 2)
    also = _stories(two)["Story 0 bond rating"]["alsoIn"]
    assert also["label"] == "Also in 3 other sources"
    assert also["monograms"] == ["WS", "EF", "DM"] and also["more"] is None
    assert [s["name"] for s in also["sources"]] == ["Wire Service", "Edgar Filings", "Daily Market"]
    assert _stories(two)["Story 5 bond"]["alsoIn"]["label"] == "Also in 3 other sources"
    assert _stories(two)["Story 1 bond"]["alsoIn"] is None


def test_a_saved_view_holds_its_cards(tmp_path: pathlib.Path) -> None:
    db = _seed(tmp_path / "saved", 10)
    page = feedview.feed(db, "Mara L", "saved")
    topics_of = {card.title: card.topics for card in page.cards}
    assert topics_of == {
        "Story 0 bond rating": ("Credit", "Rates"),
        "Story 1 bond": ("Rates",),
        "Story 2 bond": ("Rates",),
        "Story 5 bond": ("Rates",),
    }


def test_cards_over_the_chunk_boundary_keep_their_topics(tmp_path: pathlib.Path) -> None:
    db = _seed(tmp_path / "chunk", 10)
    ids = list(range(1, 11)) + [900_000 + n for n in range(600)]
    found = feedview.cards(db, "Mara L", ids)
    assert sorted(found) == list(range(1, len(found) + 1))
    assert all(card.topics for card in found.values())


def test_cards_beyond_the_first_chunk_keep_topics_and_other_sources(tmp_path: pathlib.Path) -> None:
    db = _seed(tmp_path / "beyond", 520)  # story n has id n + 1; ids 1 to 520 span two chunks
    ids = list(range(1, 521))
    # story 510 (id 511, past the 500th) matches Credit and Rates and was seen by the wire, the
    # filing and the market source; story 515 (id 516) matches Rates alone, same three sources
    assert ids.index(511) >= 500 and ids.index(516) >= 500
    names = feedview._topic_names_many(db, ids, "Mara L")
    assert names[511] == ("Credit", "Rates")
    assert names[516] == ("Rates",)
    others = feedview.other_sources_many(db, ids)
    three = ((2, "Wire Service"), (3, "Edgar Filings"), (4, "Daily Market"))
    assert others[511] == three and others[516] == three
    assert 512 not in others
    found = feedview.cards(db, "Mara L", ids)
    assert found[511].title == "Story 510 bond rating"
    assert found[511].topics == ("Credit", "Rates") and found[511].other_sources == 3
    assert found[516].title == "Story 515 bond"
    assert found[516].topics == ("Rates",) and found[516].other_sources == 3
    assert found[520].topics == ("Credit", "Rates") and found[520].other_sources == 0


def test_the_id_list_reads_agree_for_many_missing_and_no_ids(tmp_path: pathlib.Path) -> None:
    db = _seed(tmp_path / "idlist", 10)  # story n has id n + 1
    # an empty list reads nothing
    assert feedview._topic_names_many(db, [], "Mara L") == {}
    assert feedview.other_sources_many(db, []) == {}
    assert feedview.cards(db, "Mara L", []) == {}
    # ids that do not exist: no topics, no other sources, no card
    missing = [900_000 + n for n in range(3)]
    assert feedview._topic_names_many(db, missing, "Mara L") == {n: () for n in missing}
    assert feedview.other_sources_many(db, missing) == {}
    assert feedview.cards(db, "Mara L", missing) == {}
    # more than 500 ids, mostly missing: the real stories keep their rows
    ids = list(range(1, 11)) + [900_000 + n for n in range(600)]
    names = feedview._topic_names_many(db, ids, "Mara L")
    assert len(names) == 610
    assert names[1] == ("Credit", "Rates") and names[2] == ("Rates",)
    assert names[900_000] == ()
    others = feedview.other_sources_many(db, ids)
    assert others[1] == ((2, "Wire Service"), (3, "Edgar Filings"), (4, "Daily Market"))
    assert 2 not in others
    assert not any(n >= 900_000 for n in others)
