"""A read with no paused vendor-email source carries no vendor sub-select (SIGNAL-P-001)."""

from __future__ import annotations

from pathlib import Path

from test_signal_snapshot import NOW, READER, seed_sample

from deploy_workflow.signal import feedview, snapshot, store, topics


def _statements(db: store.sqlite3.Connection, run: object) -> list[str]:
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    try:
        run()  # type: ignore[operator]
    finally:
        db.set_trace_callback(None)
    return seen


def test_reading_condition_has_no_vendor_subquery_without_a_paused_source(tmp_path: Path) -> None:
    db = seed_sample(tmp_path)
    for base in (feedview.EVERY, feedview.FORMAT_1):
        assert base.condition is None or "vendor_email" in base.condition  # unresolved: safe side
        assert "vendor_email" not in (base.resolve(db).condition or "")
    assert feedview.EVERY.resolve(db).condition is None


def test_a_paused_vendor_source_brings_the_exclusion_back(tmp_path: Path) -> None:
    db = seed_sample(tmp_path)
    sid = store.create_vendor_email_source(db, "S&P", "spglobal.com", "Ida")
    store.set_source_state(db, sid, "paused")
    assert "vendor_email" in (feedview.EVERY.resolve(db).condition or "")
    assert "vendor_email" in (feedview.FORMAT_1.resolve(db).condition or "")


def test_snapshot_statements_carry_no_vendor_subquery_without_a_paused_source(
    tmp_path: Path,
) -> None:
    db = seed_sample(tmp_path)
    seen = _statements(db, lambda: snapshot.build(db, None, NOW, fmt=2))
    counts = [t for t in seen if "topic_stories" in t and "COUNT(*)" in t]
    assert counts
    assert not [t for t in counts if "vendor_email" in t and "state <>" in t]
    listed = _statements(db, lambda: topics.list_topics(db, READER.name, None))
    assert len(listed) <= 2  # the topics query itself (and at most the transaction frame)
