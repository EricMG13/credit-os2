"""Folding excludes only paused sources (SIGNAL-Q-008 review): proposed sources still fold
together, as on base; a paused source's story is not a fold candidate."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.store import add_story, open_db, propose_source, set_source_state

T = datetime(2026, 11, 13, 9, tzinfo=UTC)
TITLE = "Regulator opens in-depth review of Northwave"


def _two_sources(tmp_path: Path, state: str | None):  # type: ignore[no-untyped-def]
    db = open_db(tmp_path)
    ids = []
    for name in ("A", "B"):
        sid = propose_source(db, name, "news", f"https://{name.lower()}.example/feed", "t")
        if state is not None:
            set_source_state(db, sid, state)
        ids.append(sid)
    return db, ids[0], ids[1]


def test_two_proposed_sources_with_the_same_title_fold_into_one_story(tmp_path: Path) -> None:
    db, a, b = _two_sources(tmp_path, None)
    assert db.execute("SELECT state FROM sources WHERE id=?", (a,)).fetchone()[0] == "proposed"
    assert add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T) == "new"
    later = T + timedelta(hours=1)
    assert add_story(db, b, Entry(TITLE, "https://b.org/2", later, ""), later) == "duplicate"
    assert db.execute("SELECT count(*) FROM stories").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM story_duplicates").fetchone()[0] == 1


def test_a_paused_sources_story_is_not_a_fold_candidate(tmp_path: Path) -> None:
    db, a, b = _two_sources(tmp_path, "approved")
    add_story(db, a, Entry(TITLE, "https://a.org/1", T, ""), T)
    set_source_state(db, a, "paused")
    later = T + timedelta(hours=1)
    assert add_story(db, b, Entry(TITLE, "https://b.org/2", later, ""), later) == "new"
    assert db.execute("SELECT count(*) FROM stories").fetchone()[0] == 2
