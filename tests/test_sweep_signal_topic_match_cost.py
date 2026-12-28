"""Matching one story to topics reads its source once, not once per topic (SIGNAL-P-002)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.signal import store, topics
from deploy_workflow.signal.feeds import Entry

NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)


def _source(db: store.sqlite3.Connection, name: str, kind: str) -> int:
    with db:
        cur = db.execute(
            "INSERT INTO sources(name, kind, url, state, proposed_by, created_at,"
            " shared_excerpt_permitted, ai_permitted) VALUES(?, ?, ?, 'approved', 'x', ?, 1, 0)",
            (name, kind, f"https://{name}.example/rss", NOW.isoformat()),
        )
    assert cur.lastrowid is not None
    return cur.lastrowid


def _story(db: store.sqlite3.Connection, source: int, title: str, summary: str) -> int:
    count = db.execute("SELECT COUNT(*) FROM stories").fetchone()[0]
    entry = Entry(title, f"https://x.example/{count}", NOW, summary)
    assert store.add_story(db, source, entry, NOW) == "new"
    return int(db.execute("SELECT MAX(id) FROM stories").fetchone()[0])


def test_matched_topic_set_follows_the_rule_and_title_only_kinds(tmp_path: Path) -> None:
    db = store.open_db(tmp_path)
    news, filing = _source(db, "wire", "news"), _source(db, "edgar", "filing")
    any_kind = topics.add_topic(db, "Any", ["alpha"], [], "Mara L")
    news_only = topics.add_topic(db, "News", ["beta"], ["news"], "Mara L")
    two_words = topics.add_topic(db, "Two", ["gamma", "delta"], [], "Mara L")
    cases = [
        (news, "alpha deal", "x", [any_kind]),
        (news, "plain", "beta words", [news_only]),  # the summary counts for news
        (news, "plain", "gamma", [two_words]),
        (filing, "plain", "alpha", []),  # a filing matches on its title only; news-only skips it
        (filing, "delta notice", "alpha", [two_words]),  # second keyword; title-only
        (news, "nothing", "here", []),
    ]
    for source, title, summary, expected in cases:
        assert topics.match_story(db, _story(db, source, title, summary)) == expected


def test_one_story_against_many_topics_reads_its_source_once(tmp_path: Path) -> None:
    db = store.open_db(tmp_path)
    news = _source(db, "wire", "news")
    for i in range(20):
        topics.add_topic(db, f"Topic {i}", [f"term{i}"], ["news"], "Mara L")
    story = _story(db, news, "alpha beta", "gamma")
    seen: list[str] = []
    db.set_trace_callback(lambda text: seen.append(text) if text[:2] != "--" else None)
    try:
        assert topics.match_story(db, story) == []
    finally:
        db.set_trace_callback(None)
    sources = [t for t in seen if "src.shared_excerpt_permitted FROM stories s" in t]
    queries = [t for t in seen if t.startswith("SELECT 1 FROM stories_fts")]
    assert len(sources) == 1
    assert len(queries) == 20  # one phrase query per topic keyword, unchanged
    assert len(seen) <= 30  # 20 queries, the source, the topic list and a fixed few (was 45)
