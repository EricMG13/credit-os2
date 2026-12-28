"""SIGNAL-P-001 review: /api/feed/new resolves the reading and counts inside one read
transaction. A deterministic interleaving needs a commit between two statements of one call,
which only a test hook in production code could place; so this asserts the cause instead: every
statement of the call on the request's connection runs while a transaction is open."""

from datetime import UTC, datetime
from pathlib import Path

from deploy_workflow.signal import routing, service
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import add_story, open_db, propose_source, set_source_state

T = datetime(2026, 11, 13, 9, tzinfo=UTC)


def test_feed_new_reads_sources_and_stories_in_one_transaction(tmp_path: Path) -> None:
    db = open_db(tmp_path)
    sid = propose_source(db, "A", "news", "https://a.example/feed", "t")
    set_source_state(db, sid, "approved")
    add_story(db, sid, Entry("Plant closes in the north", "https://a.org/1", T, ""), T)
    seen: list[tuple[bool, str]] = []
    db.set_trace_callback(lambda sql: seen.append((db.in_transaction, sql)))
    req = routing.Req(
        db, tmp_path, User("Mara L", "writer"), (), {"view": "latest", "after": "0"},
        body=dict, loop=None,
    )  # fmt: skip
    reply = service._feed_new(req)
    db.set_trace_callback(None)
    assert reply.body == {"count": 1}
    reads = [(tx, sql) for tx, sql in seen if sql.lstrip().upper().startswith("SELECT")]
    assert any("sources" in sql for _, sql in reads)
    assert any("stories" in sql for _, sql in reads)
    assert all(tx for tx, _ in reads), [sql for tx, sql in reads if not tx]
