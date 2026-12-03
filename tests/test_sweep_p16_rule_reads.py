"""Q39: one snapshot build reads each group's thread rules once, not once per thread; the write
paths (`threads.thread_state` with no rule reader given) still read the store."""

from __future__ import annotations

import pathlib
import sqlite3
from datetime import UTC, datetime, timedelta

from deploy_workflow.signal import groups, snapshot, threads
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import open_db

OLD = datetime(2026, 6, 1, 9, tzinfo=UTC)
NOW = datetime(2026, 11, 13, 9, tzinfo=UTC)  # 165 days after OLD: past the 90-day archive window
LATER = NOW + timedelta(minutes=1)  # inside the 15-minute edit window of a comment posted at NOW
USER = User("Mara L", "writer")
# Reads of `thread_rules` per group in one build, whatever the thread count: the group's three
# rules (comments-edited, authors-remove, archive-quiet) are each read once and held for the
# settings page, the archive cut and every thread of the build.
RULE_READS_PER_GROUP = 3


def _seed(db: sqlite3.Connection, name: str, count: int, old: int = 0) -> int:
    """A group with `count` threads started at NOW, each holding one comment by USER; `old` more
    started at OLD."""
    group = groups.create_group(db, USER, name, "everyone")
    for n in range(count + old):
        at = NOW if n < count else OLD
        thread, _ = threads.share(db, USER, group, threads.Item(None, f"{name} note {n}"), at)
        threads.comment(db, USER, thread, f"{name} comment {n}", at)
    return group


def _rule_reads(db: sqlite3.Connection, run):
    seen: list[str] = []
    db.set_trace_callback(seen.append)
    try:
        out = run()
    finally:
        db.set_trace_callback(None)
    return sum("thread_rules" in s for s in seen), out


def _build(db: sqlite3.Connection, at: datetime):
    return _rule_reads(db, lambda: snapshot.build(db, USER, at, fmt=1)["scenes"][0]["snapshot"])


def test_rule_reads_do_not_grow_with_the_threads(tmp_path: pathlib.Path) -> None:
    small = open_db(tmp_path / "small")
    _seed(small, "Desk", 10)
    large = open_db(tmp_path / "large")
    _seed(large, "Desk", 30)
    few, _ = _build(small, LATER)
    many, _ = _build(large, LATER)
    assert many <= RULE_READS_PER_GROUP  # one group
    assert many == few


def test_rules_off_and_archived_threads_read_as_the_store_says(tmp_path: pathlib.Path) -> None:
    db = open_db(tmp_path / "s")
    quiet = _seed(db, "Quiet", 3, old=2)
    _seed(db, "Plain", 3, old=2)
    groups.set_rule(db, USER, quiet, "archive-quiet", True)
    groups.set_rule(db, USER, quiet, "comments-edited", False)
    reads, snap = _build(db, LATER)
    assert reads <= 2 * RULE_READS_PER_GROUP
    by_group = {g["name"]: g["threads"] for g in snap["groups"]}
    # hand-written: Quiet's two old threads are archived (rule on, 165 days quiet); Plain's are not
    # (archive-quiet is off by default); the three recent threads are open in both
    assert sorted(t["archived"] for t in by_group["Quiet"]) == [False] * 3 + [True] * 2
    assert [t["archived"] for t in by_group["Plain"]] == [False] * 5
    edit = {}
    for record in snap["threads"]:
        if record["archived"]:
            continue
        name = record["subline"].split(",")[0]
        edit.setdefault(name, set()).update(c["canEdit"] for c in record["comments"])
    # a fresh own comment is editable while the group's rule is on (Plain's old ones are past the
    # 15 minutes), and not once it is off (Quiet's open threads are the fresh ones)
    assert edit == {"Quiet": {False}, "Plain": {False, True}}


def test_default_reader_reads_the_store_after_a_rule_change(tmp_path: pathlib.Path) -> None:
    db = open_db(tmp_path / "w")
    group = _seed(db, "Desk", 1)
    row = db.execute("SELECT * FROM threads").fetchone()
    assert threads.thread_state(db, row, LATER) == threads.ThreadState(False, True, True)
    groups.set_rule(db, USER, group, "comments-edited", False)
    groups.set_rule(db, USER, group, "archive-quiet", True)
    assert threads.thread_state(db, row, LATER) == threads.ThreadState(False, False, True)
    assert threads.thread_state(db, row, NOW + timedelta(days=91)) == threads.ThreadState(
        True, False, True
    )


def test_rule_memo_does_not_outlive_one_build(tmp_path: pathlib.Path) -> None:
    db = open_db(tmp_path / "m")
    group = _seed(db, "Desk", 1)

    def read() -> tuple[bool, bool]:
        snap = snapshot.build(db, USER, LATER, fmt=1)["scenes"][0]["snapshot"]
        setting = {r["id"]: r["on"] for r in snap["settings"]["groups"][0]["rules"]}[
            "comments-edited"
        ]
        return setting, snap["threads"][0]["comments"][0]["canEdit"]

    assert read() == (True, True)
    groups.set_rule(db, USER, group, "comments-edited", False)
    assert read() == (False, False)
