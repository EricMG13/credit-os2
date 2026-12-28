"""A paused vendor-email source's stories reach no reader: not the feed, not the snapshot's
stories, views or counts (rulings/2026-12-05-vendor-email-corpus item 9). Paused NEWS sources
keep their existing snapshot behaviour (tests/test_signal_snapshot.py pins it)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from deploy_workflow.signal import feedview, snapshot
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.signal.identity import User
from deploy_workflow.signal.store import (
    add_story,
    create_vendor_email_source,
    open_db,
    set_source_state,
)

T = datetime(2026, 11, 13, 9, tzinfo=UTC)


def _entry(title: str, link: str) -> Entry:
    return Entry(title, "", T, "", None, link, None, False)


@pytest.fixture
def db(tmp_path: Path):  # type: ignore[no-untyped-def]
    return open_db(tmp_path)


def _snap(db, user: User) -> dict:  # type: ignore[no-untyped-def,type-arg]
    return snapshot.build(db, user, T + timedelta(hours=1), fmt=2)["scenes"][0]["snapshot"]


def test_paused_vendor_story_is_out_of_snapshot_views_and_counts(db) -> None:  # type: ignore[no-untyped-def]
    vendor = create_vendor_email_source(db, "Vendor", "spglobal.com", "owner")
    add_story(
        db, vendor, _entry("Vendor headline about Northwave", "vendor-email://spglobal.com/k1"), T
    )
    user = User("Mara L", "writer")
    assert len(feedview.feed(db, user.name, "latest").cards) == 1
    set_source_state(db, vendor, "paused")
    assert feedview.feed(db, user.name, "latest").cards == ()
    snap = _snap(db, user)
    assert snap["feed"]["stories"] == []
    latest = snap["feed"]["views"]["latest"]
    assert (latest["top"], latest["latest"], latest["older"]) == ([], [], [])
    assert feedview.view_ids(db, user.name, "latest", 10) == []
    assert feedview.new_count(db, user.name, "latest", 0) == 0
    assert "Vendor headline" not in repr(snap)
