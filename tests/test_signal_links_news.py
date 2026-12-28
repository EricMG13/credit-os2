"""R17a: Signal issuer to Library issuer linking (D-17) and News for Coverage. Expected values are
written by hand from the R17 brief's answer keys; nothing is derived from the code under test."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deploy_workflow.signal import issuer_view, issuers, store
from deploy_workflow.signal.issuers import Form, LibraryIssuer

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    held = store.open_db(tmp_path)
    yield held
    held.close()


def _add(db: sqlite3.Connection, name: str, *aliases: str, **more: str | None) -> issuers.Issuer:
    return issuers.get(db, issuers.add_issuer(db, Form(name, aliases, **more), "Mara L"))


def _link(
    db: sqlite3.Connection, issuer: issuers.Issuer, library: list[LibraryIssuer]
) -> str | None:
    return issuers.link_key(issuers.get(db, issuer.id), library)


def test_cik_links_even_when_the_names_differ(db) -> None:
    one = _add(db, "Alpha Holdings", cik="0000123456")
    library = [LibraryIssuer("lib-a", "Other", cik="0000123456")]
    assert _link(db, one, library) == "lib-a"


def test_ticker_step_reads_the_signal_alias_equal_to_the_library_ticker(db) -> None:
    one = _add(db, "Thor Industries Inc", "THO")
    library = [LibraryIssuer("thor", "Thor Industries, Incorporated", ticker="THO")]
    assert _link(db, one, library) == "thor"


def test_two_library_issuers_of_one_name_leave_the_signal_issuer_unmatched(db) -> None:
    one = _add(db, "TransDigm Group Incorporated")
    library = [
        LibraryIssuer("td-1", "TransDigm Group Incorporated"),
        LibraryIssuer("td-2", "TransDigm Group Incorporated"),
    ]
    assert _link(db, one, library) is None
    assert [x.name for x in issuers.unmatched([issuers.get(db, one.id)], library)] == [
        "TransDigm Group Incorporated"
    ]


def test_exact_name_or_alias_casefolded_but_never_fuzzy(db) -> None:
    exact = _add(db, "Northbridge Group")
    fuzzy = _add(db, "Halden Aero")
    library = [
        LibraryIssuer("nb", "NORTHBRIDGE GROUP"),
        LibraryIssuer("ha", "Halden Aerostructures"),
    ]
    assert _link(db, exact, library) == "nb"
    assert _link(db, fuzzy, library) is None


def test_an_explicit_library_key_wins_over_every_automatic_step(db) -> None:
    one = _add(db, "Alpha Holdings", cik="0000123456", library_key="chosen")
    library = [LibraryIssuer("lib-a", "Alpha Holdings", cik="0000123456")]
    assert _link(db, one, library) == "chosen"


def test_one_library_issuer_in_two_runs_is_one_issuer_not_ambiguous(db) -> None:
    one = _add(db, "Alpha Holdings")
    library = [LibraryIssuer("a", "Alpha Holdings"), LibraryIssuer("a", "Alpha Holdings")]
    assert _link(db, one, library) == "a"


def test_admin_link_and_unlink_write_only_the_library_key(db) -> None:
    one = _add(db, "Alpha Holdings", "ALP", cik="0000123456")
    issuers.set_library_key(db, one.id, "lib-x")
    held = issuers.get(db, one.id)
    assert (held.library_key, held.cik, held.aliases) == ("lib-x", "0000123456", ("ALP",))
    issuers.set_library_key(db, one.id, None)
    assert issuers.get(db, one.id).library_key is None


# News


def _story(
    db: sqlite3.Connection, issuer: int, title: str, at: datetime, kind: str = "news"
) -> int:
    source = db.execute("SELECT id FROM sources WHERE kind=?", (kind,)).fetchone()
    if source is None:
        ai_ok = 1 if kind in store.KINDS else 0
        with db:
            cur = db.execute(
                "INSERT INTO sources(name, kind, url, state, proposed_by, created_at, ai_permitted)"
                " VALUES(?, ?, ?, 'approved', 'x', ?, ?)",
                (f"S {kind}", kind, f"https://{kind}.example/", NOW.isoformat(), ai_ok),
            )
        source_id = int(cur.lastrowid or 0)
    else:
        source_id = int(source["id"])
    with db:
        cur = db.execute(
            "INSERT INTO stories(source_id, title, link, link_key, title_key, published_at,"
            " fetched_at, summary) VALUES(?, ?, ?, ?, ?, ?, ?, '')",
            (
                source_id,
                title,
                f"https://x.example/{title}",
                title,
                title,
                at.isoformat(),
                at.isoformat(),
            ),
        )
        story = int(cur.lastrowid or 0)
        db.execute("INSERT INTO issuer_stories(issuer_id, story_id) VALUES(?, ?)", (issuer, story))
    return story


def test_count7d_counts_only_the_stories_inside_seven_days(db) -> None:
    one = _add(db, "Alpha Holdings", library_key="lib-a")
    _story(db, one.id, "inside", NOW - timedelta(days=6, hours=23))
    _story(db, one.id, "outside", NOW - timedelta(days=7, hours=1))
    news = issuer_view.news_by_library_key(db, NOW)
    assert news["lib-a"]["count7d"] == 1
    assert news["lib-a"]["latest"] == {
        "headline": "inside",
        "date": (NOW - timedelta(days=6, hours=23)).isoformat(),
    }
    assert [s["headline"] for s in news["lib-a"]["stories"]] == ["inside", "outside"]
    assert news["lib-a"]["channel"] == f"#/signal/main/issuer/{one.id}"


def test_an_unlinked_issuer_is_absent_and_a_linked_one_without_stories_is_zero(db) -> None:
    _add(db, "Unlinked Holdings")
    _add(db, "Quiet Holdings", library_key="lib-q")
    news = issuer_view.news_by_library_key(db, NOW)
    assert list(news) == ["lib-q"]
    assert news["lib-q"]["count7d"] == 0
    assert news["lib-q"]["latest"] is None
    assert news["lib-q"]["stories"] == []
    assert news["lib-q"]["flag"] is None


def test_automatic_link_feeds_news_and_stories_are_three_newest(db) -> None:
    one = _add(db, "Alpha Holdings", cik="0000123456")
    for hours in (1, 2, 3, 4):
        _story(db, one.id, f"s{hours}", NOW - timedelta(hours=hours))
    news = issuer_view.news_by_library_key(
        db, NOW, [LibraryIssuer("lib-a", "Other", cik="0000123456")]
    )
    assert [s["headline"] for s in news["lib-a"]["stories"]] == ["s1", "s2", "s3"]
    assert news["lib-a"]["count7d"] == 4


def test_flag_is_a_filing_or_a_rating_action_and_future_stories_do_not_count(db) -> None:
    one = _add(db, "Alpha Holdings", library_key="lib-a")
    _story(db, one.id, "ten-k", NOW - timedelta(days=1), kind="filing")
    assert issuer_view.news_by_library_key(db, NOW)["lib-a"]["flag"] == "filing"
    story = _story(db, one.id, "downgrade", NOW - timedelta(days=2))
    with db:
        db.execute(
            "INSERT INTO story_ai(story_id, outcome, why, signal, tags, kind, moves, config_id,"
            " written_at, month) VALUES(?, 'written', 'w', 2, '[]', 'rating action', '[]', 'c',"
            " ?, '2026-11')",
            (story, NOW.isoformat()),
        )
    _story(db, one.id, "future", NOW + timedelta(hours=1))
    found = issuer_view.news_by_library_key(db, NOW)["lib-a"]
    assert found["flag"] == "rating action"
    assert found["count7d"] == 2


def test_two_different_ciks_never_link_by_name_alias_or_ticker(db) -> None:
    """R17-30: both state a CIK and they differ -> two companies of one name; no automatic link."""
    one = _add(db, "Acme Corp", "ACM", cik="0000000111")
    by_name = [LibraryIssuer("acme", "Acme Corp", cik="0000000222")]
    by_alias = [LibraryIssuer("acme", "Other Name", cik="0000000222", aliases=("Acme Corp",))]
    by_ticker = [LibraryIssuer("acme", "Other Name", cik="0000000222", ticker="ACM")]
    for library in (by_name, by_alias, by_ticker):
        assert _link(db, one, library) is None
        assert issuers.link_via(issuers.get(db, one.id), library) is None
    # A Library issuer with no CIK (nothing contradicts) still links by name, and the same CIK
    # (leading zeros aside) links by CIK; the contradicting one of two same-named drops out.
    assert _link(db, one, [LibraryIssuer("acme", "Acme Corp")]) == "acme"
    both = [LibraryIssuer("x", "Acme Corp", cik="222"), LibraryIssuer("y", "Acme Corp")]
    assert _link(db, one, both) == "y"
    same = [LibraryIssuer("z", "Different", cik="111")]
    assert _link(db, one, same) == "z"
