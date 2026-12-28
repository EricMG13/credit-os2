"""Exercise split memory and Signal staleness against the installed SQLite schemas."""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow.iq import memory, notes_schema, staleness, thesis
from deploy_workflow.signal import issuers, store
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.storage_core.host_private import open_host_private

NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
STAMP = NOW.isoformat()
ISSUER = "id:example"
PEER = "id:peer"
OWNER = 7
READER = 8
TITLE = "Example P refinancing"
BODY = "Refinancing risk is contained."


@pytest.fixture
def stores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[sqlite3.Connection, sqlite3.Connection]]:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with (
        closing(sqlite3.connect(":memory:")) as iq,
        closing(open_host_private(tmp_path / "host")) as host,
    ):
        iq.execute("PRAGMA foreign_keys = ON")
        thesis.create_tables(iq)
        for statement in notes_schema.DDL:
            iq.execute(statement)
        yield iq, host


def _publish(
    stores: tuple[sqlite3.Connection, sqlite3.Connection], keys: tuple[str, ...] = (ISSUER,)
) -> int:
    iq, host = stores
    with iq:
        iq.execute("BEGIN IMMEDIATE")
        draft = thesis.create_idea(iq, owner_id=OWNER, title=TITLE, topic_ids=(1,), now=NOW)
        updated, _ = thesis.add_version(
            iq, draft.id, rev=draft.rev, actor_id=OWNER, text=BODY, issuers=keys, now=NOW
        )
        thesis.publish(iq, draft.id, rev=updated.rev, actor_id=OWNER, now=NOW)
        iq.execute(
            """INSERT INTO research_notes
                   (idea_id, note_kind, mnpi_label, owner_id, status, created_at, updated_at)
               VALUES (?, 'note', 'public', ?, 'published', ?, ?)""",
            (draft.id, OWNER, STAMP, STAMP),
        )
    with host:
        host.execute(
            """INSERT INTO fts_notes (note_id, issuer_id, mnpi_label, owner_id, title, body)
               VALUES (?, ?, 'public', ?, ?, ?)""",
            (str(draft.id), keys[0], OWNER, TITLE, BODY),
        )
    return draft.id


def _story(
    root: Path,
    summary: str,
    *,
    kind: str = "vendor_email",
    state: str = "approved",
    permitted: tuple[bool, bool] = (True, True),
) -> None:
    url = "https://feed.example.test/example-p"
    with closing(store.open_db(root)) as signal:
        if kind == "vendor_email":
            source = store.create_vendor_email_source(signal, "Example vendor", "moodys.com", "A")
        else:
            with signal:
                source = store.insert_source(signal, "Example feed", kind, url, "A")
        # Keep a linked, populated story in every policy state to exercise the scan's own filter.
        with signal:
            signal.execute(
                """UPDATE sources SET state = ?, shared_excerpt_permitted = ?, ai_permitted = ?
                   WHERE id = ?""",
                (state, *permitted, source),
            )
        assert store.add_story(signal, source, Entry(TITLE, url, NOW, summary), NOW) == "new"
        issuer = issuers.add_issuer(signal, issuers.Form("Example P", library_key=ISSUER), "A")
        with signal:
            signal.execute(
                """INSERT OR IGNORE INTO issuer_stories (issuer_id, story_id)
                   SELECT ?, id FROM stories WHERE source_id = ?""",
                (issuer, source),
            )


def _deltas(host: sqlite3.Connection) -> list[float]:
    return [row[0] for row in host.execute("SELECT delta_bps FROM stale_note_events ORDER BY id")]


@pytest.mark.parametrize(
    ("summary", "expected", "badge"),
    [
        ("Spread 340.1 -> 365.1 bps", [], None),
        ("Spread 340 -> 366 bps", [26.0], "Review suggested (+26 bps)"),
        ("Spread 340 bps → 310 bps", [-30.0], "Review suggested (-30 bps)"),
        ("Spread \u221215 bps \u2192 15 bps", [30.0], "Review suggested (+30 bps)"),
        ("Spread 340 → 365.125 bps", [25.125], "Review suggested (+25.125 bps)"),
        ("Spread 340 -> 385 bps and 410 -> 370 bps", [], None),
    ],
)
def test_spread_moves_and_acknowledgement(
    tmp_path: Path,
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    summary: str,
    expected: list[float],
    badge: str | None,
) -> None:
    iq, host = stores
    note_id = _publish(stores)
    _story(tmp_path, summary)
    for _ in range(2):
        staleness.scan(tmp_path, iq, host, now=NOW)
    assert _deltas(host) == expected
    assert staleness.review_badge(host, note_id) == badge
    with host:
        host.execute("UPDATE stale_note_events SET acknowledged_at = ?", (STAMP,))
    staleness.scan(tmp_path, iq, host, now=NOW)
    assert _deltas(host) == expected
    assert staleness.review_badge(host, str(note_id)) is None


@pytest.mark.parametrize(
    "case",
    [
        ("vendor_email", "approved", (False, True), []),
        ("vendor_email", "approved", (True, False), []),
        ("vendor_email", "proposed", (True, True), []),
        ("market", "approved", (True, False), []),
        ("filing", "approved", (True, False), [45.0]),
    ],
)
def test_scan_licence_predicate(
    tmp_path: Path,
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    case: tuple[str, str, tuple[bool, bool], list[float]],
) -> None:
    kind, state, permitted, expected = case
    _publish(stores)
    _story(tmp_path, "Spread moved 340 -> 385 bps", kind=kind, state=state, permitted=permitted)
    staleness.scan(tmp_path, *stores, now=NOW)
    assert _deltas(stores[1]) == expected


@pytest.mark.parametrize(
    ("override", "expected"),
    [(29.5, [30.0]), (30, []), (0, []), (-1, []), ("30", []), (True, []), (None, [])],
)
def test_threshold_override(
    tmp_path: Path,
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    override: object,
    expected: list[float],
) -> None:
    _publish(stores)
    _story(tmp_path, "Spread moved 340 -> 370 bps")
    iq, host = stores
    with host:
        host.execute(
            "INSERT INTO adm_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
            (staleness.THRESHOLD_KEY, json.dumps(override), STAMP),
        )
    staleness.scan(tmp_path, iq, host, now=NOW)
    assert _deltas(host) == expected


def test_scan_uses_only_published_notes(
    tmp_path: Path, stores: tuple[sqlite3.Connection, sqlite3.Connection]
) -> None:
    iq, host = stores
    note_id = _publish(stores)
    _publish(stores, (PEER,))
    _story(tmp_path, "Spread moved 340 -> 385 bps")
    with iq:
        iq.execute("UPDATE research_notes SET status = 'withdrawn' WHERE idea_id = ?", (note_id,))
    staleness.scan(tmp_path, iq, host, now=NOW)
    assert _deltas(host) == []


@pytest.mark.parametrize(
    ("published_at", "expected"),
    [
        ("2026-12-23T10:30:00+02:00", []),  # 08:30 UTC, despite a fetch at 09:00 UTC.
        ("2026-12-23T11:00:00+02:00", [45.0]),  # Same instant as the Note.
        ("2026-12-23T09:00:00", []),  # No timezone.
        ("invalid", []),
    ],
)
def test_scan_checks_story_publication_time(
    tmp_path: Path,
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
    published_at: str,
    expected: list[float],
) -> None:
    iq, host = stores
    _publish(stores)
    _story(tmp_path, "Spread moved 340 -> 385 bps")
    with closing(store.open_db(tmp_path)) as signal, signal:
        signal.execute("UPDATE stories SET published_at = ?", (published_at,))
    staleness.scan(tmp_path, iq, host, now=NOW)
    assert _deltas(host) == expected


def test_preferences_use_a_closed_schema() -> None:
    defaults = memory.PersonalPreferences()
    assert (defaults.formatting, defaults.verbosity) == ("default", "standard")
    custom = memory.PersonalPreferences(formatting="bullets", verbosity="concise")
    assert (custom.formatting, custom.verbosity) == ("bullets", "concise")
    fields: dict[str, Any] = {"conclusion": "Buy Example P"}
    with pytest.raises(TypeError):
        memory.PersonalPreferences(**fields)


@pytest.mark.parametrize(
    "fields",
    [{"formatting": "Buy Example P"}, {"verbosity": "High leverage"}, {"verbosity": True}],
)
def test_preferences_reject_unlisted_values(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        memory.PersonalPreferences(**fields)


def test_recall_withdrawal_takes_effect_before_index_purge(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
) -> None:
    iq, host = stores
    note_id = _publish(stores)
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER) == (
        memory.RecallHit(note_id, ISSUER, TITLE, BODY),
    )
    # OR is a literal term and cannot broaden the search.
    assert memory.institutional_recall(iq, host, "absent OR refinancing", actor_id=READER) == ()
    with iq:
        iq.execute("UPDATE research_notes SET status = 'withdrawn' WHERE idea_id = ?", (note_id,))
    assert host.execute("SELECT count(*) FROM fts_notes").fetchone() == (1,)
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=OWNER) == ()


def test_recall_rejects_a_projection_id_that_only_casts_to_a_live_id(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
) -> None:
    iq, host = stores
    note_id = _publish(stores)
    with host:
        host.execute("UPDATE fts_notes SET note_id = ?", (f"{note_id}stale",))
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER) == ()


@pytest.mark.parametrize("busy_store", [0, 1], ids=["iq", "host"])
def test_recall_requires_idle_connections(
    stores: tuple[sqlite3.Connection, sqlite3.Connection], busy_store: int
) -> None:
    db = stores[busy_store]
    with db:
        db.execute("BEGIN")
        with pytest.raises(ValueError, match="requires idle IQ and host connections"):
            memory.institutional_recall(*stores, "refinancing", actor_id=READER)


def test_recall_skips_only_the_malformed_candidate(
    stores: tuple[sqlite3.Connection, sqlite3.Connection], caplog: pytest.LogCaptureFixture
) -> None:
    iq, host = stores
    malformed_id = _publish(stores)
    valid_id = _publish(stores)
    with iq:
        iq.execute("UPDATE thesis_versions SET issuers = '[' WHERE idea_id = ?", (malformed_id,))
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER) == (
        memory.RecallHit(valid_id, ISSUER, TITLE, BODY),
    )
    recall_records = [record for record in caplog.records if record.name == memory.__name__]
    assert any(record.levelname == "WARNING" for record in recall_records)


def test_recall_uses_current_label_and_entitlements_for_all_issuers(
    stores: tuple[sqlite3.Connection, sqlite3.Connection],
) -> None:
    iq, host = stores
    note_id = _publish(stores, (ISSUER, PEER))
    with iq:
        iq.execute("UPDATE research_notes SET mnpi_label = 'private' WHERE idea_id = ?", (note_id,))
    with host:
        host.execute(
            "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', ?, ?)",
            (ISSUER, READER, OWNER, STAMP),
        )
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=OWNER)
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER) == ()
    with host:
        host.execute(
            "INSERT INTO deal_entitlements VALUES (?, ?, 'private_write', ?, ?)",
            (PEER, READER, OWNER, STAMP),
        )
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER)
    with host:
        host.execute("DELETE FROM deal_entitlements WHERE issuer_id = ?", (PEER,))
    assert memory.institutional_recall(iq, host, "refinancing", actor_id=READER) == ()
