"""A new story from an approved source never folds into a story of a paused source: it would
vanish from the feed with it (SIGNAL-Q-008). Tradeoff: when the paused source resumes, both
stories show."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow.signal import feedview
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.store import add_story, open_db, propose_source, set_source_state

T = datetime(2026, 11, 13, 9, tzinfo=UTC)
TITLE = "Authority opens in-depth review of Northwave"


def _setup(tmp_path: Path):  # type: ignore[no-untyped-def]
    db = open_db(tmp_path)
    ids = []
    for name in ("A", "B"):
        sid = propose_source(db, name, "news", f"https://{name.lower()}.example/feed", "t")
        set_source_state(db, sid, "approved")
        ids.append(sid)
    return db, ids[0], ids[1]


def _titles(db) -> list[str]:  # type: ignore[no-untyped-def]
    return [c.title for c in feedview.feed(db, "u", "latest").cards]


def test_same_title_from_approved_source_is_new_when_the_match_is_paused(tmp_path: Path) -> None:
    db, a, b = _setup(tmp_path)
    add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T)
    set_source_state(db, a, "paused")
    later = T + timedelta(hours=1)
    outcome = add_story(db, b, Entry(TITLE, "https://b.org/9", later, ""), later)
    assert outcome == "new"
    assert _titles(db) == [TITLE]
    assert db.execute("SELECT count(*) FROM story_duplicates").fetchone()[0] == 0


def test_same_link_from_approved_source_is_new_when_the_match_is_paused(tmp_path: Path) -> None:
    db, a, b = _setup(tmp_path)
    add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T)
    set_source_state(db, a, "paused")
    later = T + timedelta(hours=2)
    add_story(
        db, b, Entry("Other words wholly different here now", "https://a.org/1", later, ""), later
    )
    assert _titles(db) == ["Other words wholly different here now"]


def test_duplicate_of_paused_story_does_not_fold(tmp_path: Path) -> None:
    db, a, b = _setup(tmp_path)
    c = propose_source(db, "C", "news", "https://c.example/feed", "t")
    set_source_state(db, c, "approved")
    add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T)
    mid = T + timedelta(minutes=30)
    add_story(db, b, Entry(TITLE, "https://b.org/9", mid, ""), mid)  # folds into A's story
    set_source_state(db, a, "paused")
    later = T + timedelta(hours=1)
    add_story(
        db,
        c,
        Entry("Wholly unrelated words appear here today", "https://b.org/9", later, ""),
        later,
    )
    assert _titles(db) == ["Wholly unrelated words appear here today"]


def test_folding_still_works_when_both_approved(tmp_path: Path) -> None:
    db, a, b = _setup(tmp_path)
    add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T)
    later = T + timedelta(hours=1)
    add_story(db, b, Entry(TITLE, "https://b.org/9", later, ""), later)
    assert _titles(db) == [TITLE]
    assert db.execute("SELECT count(*) FROM stories").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM story_duplicates").fetchone()[0] == 1
