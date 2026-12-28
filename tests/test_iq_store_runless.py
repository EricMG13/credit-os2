"""Acceptance tests for runless sector/industry topics and unmatched filtering (Task 3-6a2)."""

import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import inputs
from deploy_workflow.iq.inputs import IssuerMark, IssuerTopic, Mark, RunRef, Unmatched
from deploy_workflow.iq.store import FILE, InputRow, NewInput, Store
from deploy_workflow.iq.topic_keys import TopicRefused
from react_frontend import iq as iq_http

NOW = datetime(2025, 10, 2, 9, tzinfo=UTC)


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    tmp_path.chmod(0o700)
    return tmp_path


def _ro_all(path: Path, query: str, params: tuple[object, ...] = ()) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as db:
        return db.execute(query, params).fetchall()


def _counts(folder: Path) -> list[tuple[int, int]]:
    query = "SELECT (SELECT count(*) FROM topics), (SELECT count(*) FROM inputs)"
    return [(int(t), int(i)) for t, i in _ro_all(folder / FILE, query)]


def test_r13_sector_and_industry_inputs_and_topic_kinds(folder: Path) -> None:
    store = Store(folder)
    sector_new = NewInput("note", 1, "Sector note", None, None, None, None, "public")
    industry_new = NewInput("note", 1, "Industry note", None, None, None, None, "private")
    issuer_new = NewInput("note", 1, "Issuer note", "P1", "2025-06-30", "d1", "public", "public")

    sector_row, sector_created = store.add("sector:Sector A1", sector_new, now=NOW)
    industry_row, industry_created = store.add("industry:Industry A", industry_new, now=NOW)
    issuer_row, issuer_created = store.add("id:p", issuer_new, now=NOW)

    assert sector_created and industry_created and issuer_created
    assert (
        sector_row.run_id,
        sector_row.run_as_of,
        sector_row.run_digest,
        sector_row.run_case_kind,
        sector_row.label,
    ) == (None, None, None, None, "public")
    assert (
        industry_row.run_id,
        industry_row.run_as_of,
        industry_row.run_digest,
        industry_row.run_case_kind,
        industry_row.label,
    ) == (None, None, None, None, "private")
    assert issuer_row.run_id == "P1"

    assert _ro_all(folder / FILE, "SELECT key, kind FROM topics ORDER BY id") == [
        ("sector:Sector A1", "sector"),
        ("industry:Industry A", "industry"),
        ("id:p", "issuer"),
    ]
    assert _ro_all(
        folder / FILE,
        "SELECT run_id, run_as_of, run_digest, run_case_kind, label FROM inputs ORDER BY id",
    ) == [
        (None, None, None, None, "public"),
        (None, None, None, None, "private"),
        ("P1", "2025-06-30", "d1", "public", "public"),
    ]
    assert store.snapshot(frozenset()).inputs == (sector_row, industry_row, issuer_row)


@pytest.mark.parametrize("key", ["sector:Sector A1", "industry:Industry A"])
@pytest.mark.parametrize(
    "run_fields",
    [
        ("P1", None, None, None),
        (None, "2025-06-30", None, None),
        (None, None, "d1", None),
        (None, None, None, "public"),
        ("", None, None, None),
    ],
)
def test_r14_refuses_any_run_field_on_sector_or_industry(
    folder: Path, key: str, run_fields: tuple[str | None, str | None, str | None, str | None]
) -> None:
    store = Store(folder)
    run_id, run_as_of, run_digest, run_case_kind = run_fields
    new = NewInput("note", 1, "Text", run_id, run_as_of, run_digest, run_case_kind, "public")
    with pytest.raises(ValueError) as caught:
        store.add(key, new, now=NOW)
    assert type(caught.value) is ValueError
    assert _counts(folder) == [(0, 0)]


@pytest.mark.parametrize("key", ["sector:Sector A1", "industry:Industry A"])
def test_r14_refuses_reviewed_on_sector_or_industry(folder: Path, key: str) -> None:
    store = Store(folder)
    new = NewInput("reviewed", 1, None, None, None, None, None, "public")
    with pytest.raises(ValueError) as caught:
        store.add(key, new, now=NOW)
    assert type(caught.value) is ValueError
    assert _counts(folder) == [(0, 0)]


@pytest.mark.parametrize("key", ["id:p", "name:Example P", "run:P0"])
@pytest.mark.parametrize("missing", ["run_id", "run_digest"])
def test_r14_refuses_missing_run_id_or_digest_on_issuer(
    folder: Path, key: str, missing: str
) -> None:
    store = Store(folder)
    rid, dig = (None, "d1") if missing == "run_id" else ("P1", None)
    new = NewInput("note", 1, "Text", rid, None, dig, None, "public")
    with pytest.raises(ValueError) as caught:
        store.add(key, new, now=NOW)
    assert type(caught.value) is ValueError
    assert _counts(folder) == [(0, 0)]


@pytest.mark.parametrize("bad_key", ["bad", "unknown:x", "sector:", "industry:bad\x00name"])
def test_r14_refuses_invalid_topic_keys(folder: Path, bad_key: str) -> None:
    store = Store(folder)
    new = NewInput("note", 1, "Text", None, None, None, None, "public")
    with pytest.raises(ValueError):
        store.add(bad_key, new, now=NOW)
    assert _counts(folder) == [(0, 0)]


def test_r14_refuses_market_topic_key(folder: Path) -> None:
    store = Store(folder)
    new = NewInput("note", 1, "Text", None, None, None, None, "public")
    with pytest.raises(TopicRefused) as caught:
        store.add("market:IDX1", new, now=NOW)
    assert caught.value.code == "market_topics_disabled"
    assert _counts(folder) == [(0, 0)]


def test_r15_public_note_on_checked_run_without_case_kind(folder: Path) -> None:
    store = Store(folder)
    n1 = RunRef(
        "N1", "XN", "Example N", "2025-09-30", "2025-10-02T09:00:00Z", "d-n1", None, "public"
    )
    new = NewInput("note", 1, "Public note on N1", "N1", n1.as_of, n1.digest, None, "public")

    row, created = store.add("id:xn", new, now=NOW)

    assert created is True
    assert (row.run_id, row.run_digest, row.run_case_kind, row.label) == (
        "N1",
        "d-n1",
        None,
        "public",
    )
    snap = store.snapshot(frozenset())
    assert snap.inputs == (row,)
    assert inputs.issuer_marks([n1], snap) == {
        "id:xn": IssuerMark("N1", Mark("note", 1, False, 0), True, False),
    }


def test_r16_sector_and_industry_absent_from_unmatched_and_refused_in_move(folder: Path) -> None:
    store = Store(folder)
    sec_new = NewInput("note", 1, "S1", None, None, None, None, "public")
    ind_new = NewInput("note", 1, "I1", None, None, None, None, "public")
    old_new = NewInput("note", 1, "Old", "P0", "2025-03-31", "d0", "public", "public")
    xp_new = NewInput("note", 1, "P1", "P1", "2025-06-30", "d1", "public", "public")
    store.add("sector:Sector A1", sec_new, now=NOW)
    ind_row, _ = store.add("industry:Industry A", ind_new, now=NOW)
    store.withdraw(ind_row.id, rev=1, actor_id=1, reason="stale", now=NOW)
    store.add("name:Old P", old_new, now=NOW)
    store.add("id:xp", xp_new, now=NOW)

    p1 = RunRef(
        "P1", "XP", "Example P", "2025-06-30", "2025-10-02T09:00:00Z", "d1", "public", "public"
    )
    snap = store.snapshot(frozenset())
    old_topic = snap.topics["name:Old P"]
    xp_topic = snap.topics["id:xp"]
    sector_topic = snap.topics["sector:Sector A1"]
    industry_topic = snap.topics["industry:Industry A"]

    assert inputs.unmatched([p1], snap) == Unmatched(
        (old_topic.id,), {"id:xp": IssuerTopic(xp_topic.id, xp_topic.rev, 1)}
    )

    bad_moves = (
        (sector_topic.id, "id:xp", sector_topic.rev, (xp_topic.id, xp_topic.rev)),
        (industry_topic.id, "id:xp", industry_topic.rev, (xp_topic.id, xp_topic.rev)),
        (old_topic.id, "sector:Sector A1", old_topic.rev, (sector_topic.id, sector_topic.rev)),
        (old_topic.id, "sector:Sector A2", old_topic.rev, None),
        (old_topic.id, "industry:Industry B", old_topic.rev, None),
    )
    for source_id, target_key, source_rev, target in bad_moves:
        with pytest.raises(ValueError) as caught:
            store.move_inputs(
                source_id,
                target_key,
                source_rev=source_rev,
                target=target,
                actor_id=3,
                reason="Wrong topic",
                now=NOW,
            )
        assert type(caught.value) is ValueError

    assert store.snapshot(frozenset()) == snap
    assert _ro_all(folder / FILE, "SELECT * FROM topic_moves") == []


@pytest.mark.parametrize("key", ["id:p", "name:Example P", "run:P0"])
@pytest.mark.parametrize(
    ("run_id", "run_digest"),
    [
        ("", "d1"),
        ("   ", "d1"),
        (cast(Any, 123), "d1"),
        ("P1", ""),
        ("P1", "   "),
        ("P1", cast(Any, 123)),
    ],
)
def test_r14_refuses_blank_or_non_string_run_id_or_digest_on_issuer(
    folder: Path, key: str, run_id: str, run_digest: str
) -> None:
    store = Store(folder)
    new = NewInput("note", 1, "Text", run_id, None, run_digest, None, "public")
    with pytest.raises(ValueError) as caught:
        store.add(key, new, now=NOW)
    assert type(caught.value) is ValueError
    assert _counts(folder) == [(0, 0)]


def test_r16_unmatched_handles_legacy_and_market_keys(folder: Path) -> None:
    store = Store(folder)
    xp_new = NewInput("note", 1, "P1", "P1", None, "d1", "public", "public")
    sec_new = NewInput("note", 1, "S1", None, None, None, None, "public")
    ind_new = NewInput("note", 1, "I1", None, None, None, None, "public")
    store.add("id:xp", xp_new, now=NOW)
    store.add("sector:Sector A1", sec_new, now=NOW)
    store.add("industry:Industry A", ind_new, now=NOW)
    with closing(sqlite3.connect(folder / FILE)) as db, db:
        legacy_id = db.execute(
            "INSERT INTO topics (key, rev, kind) VALUES ('bad_legacy', 1, 'issuer') RETURNING id"
        ).fetchone()[0]
        market_id = db.execute(
            "INSERT INTO topics (key, rev, kind) VALUES ('market:IDX1', 1, 'market') RETURNING id"
        ).fetchone()[0]
        db.execute(
            "INSERT INTO inputs (topic_id, kind, author_id, text, run_id, run_digest,"
            " label, state, committed_at, rev) VALUES"
            " (?, 'note', 1, 'Legacy', 'P0', 'd0', 'public', 'published', ?, 1),"
            " (?, 'note', 1, 'Market', NULL, NULL, 'public', 'published', ?, 1)",
            (legacy_id, NOW.isoformat(), market_id, NOW.isoformat()),
        )

    p1 = RunRef(
        "P1", "XP", "Example P", "2025-06-30", "2025-10-02T09:00:00Z", "d1", "public", "public"
    )
    snap = store.snapshot(frozenset())
    xp_topic = snap.topics["id:xp"]
    assert inputs.unmatched([p1], snap) == Unmatched(
        (legacy_id,), {"id:xp": IssuerTopic(xp_topic.id, xp_topic.rev, 1)}
    )


def test_sector_and_industry_absent_from_marks_and_mismatched_kind_refused(folder: Path) -> None:
    store = Store(folder)
    sec_new = NewInput("note", 1, "S1", None, None, None, None, "public")
    ind_new = NewInput("recommendation", 1, "I1", None, None, None, None, "public")
    store.add("sector:Sector A1", sec_new, now=NOW)
    store.add("industry:Industry A", ind_new, now=NOW)
    p1 = RunRef(
        "P1", "XP", "Example P", "2025-06-30", "2025-10-02T09:00:00Z", "d1", "public", "public"
    )
    snap = store.snapshot(frozenset())
    assert inputs.issuer_marks([p1], snap) == {
        "id:xp": IssuerMark("P1", Mark(None, None, False, 0), False, True)
    }
    assert inputs.run_marks([p1], snap) == {"P1": Mark(None, None, False, 0)}

    old_new = NewInput("note", 1, "Old", "P0", None, "d0", "public", "public")
    store.add("name:Old P", old_new, now=NOW)
    with closing(sqlite3.connect(folder / FILE)) as db, db:
        bad_issuer_id = db.execute(
            "INSERT INTO topics (key, rev, kind) VALUES ('id:bad', 0, 'sector') RETURNING id"
        ).fetchone()[0]
        bad_sector_id = db.execute(
            "INSERT INTO topics (key, rev, kind) VALUES ('sector:Bad', 0, 'issuer') RETURNING id"
        ).fetchone()[0]
        runless_origin_id = db.execute(
            "INSERT INTO topics (key, rev, kind) VALUES ('id:runless', 1, 'issuer') RETURNING id"
        ).fetchone()[0]
        db.execute(
            "INSERT INTO inputs (topic_id, kind, author_id, text, run_id, run_digest,"
            " label, state, committed_at, rev) VALUES"
            " (?, 'note', 1, 'Bad origin', 'P0', 'd0', 'public', 'published', ?, 1),"
            " (?, 'note', 1, 'Runless', NULL, NULL, 'public', 'published', ?, 1)",
            (bad_issuer_id, NOW.isoformat(), runless_origin_id, NOW.isoformat()),
        )

    before = store.snapshot(frozenset())
    old_topic = before.topics["name:Old P"]
    with pytest.raises(ValueError):
        store.add("id:bad", NewInput("note", 1, "X", "P1", None, "d1", "public", "public"), now=NOW)
    with pytest.raises(ValueError):
        store.add("sector:Bad", sec_new, now=NOW)
    for src_id, src_rev, tgt_key, tgt in (
        (bad_issuer_id, 0, "id:xp", None),
        (old_topic.id, old_topic.rev, "id:bad", (bad_issuer_id, 0)),
        (old_topic.id, old_topic.rev, "sector:Bad", (bad_sector_id, 0)),
        (runless_origin_id, 1, "id:xp", None),
    ):
        with pytest.raises(ValueError):
            store.move_inputs(
                src_id,
                tgt_key,
                source_rev=src_rev,
                target=tgt,
                actor_id=3,
                reason="Mismatch",
                now=NOW,
            )
    assert store.snapshot(frozenset()) == before
    assert _ro_all(folder / FILE, "SELECT * FROM topic_moves") == []


def test_on_this_run_is_false_when_viewer_folder_is_none() -> None:
    account = Account(1, "t:o", "Analyst A", "a@example.com", None, None, "analyst", NOW, False)
    viewer = iq_http._View(account, {1: "Analyst A"}, frozenset(), None)
    row = InputRow(
        1,
        1,
        "note",
        1,
        "Text",
        None,
        None,
        None,
        None,
        "public",
        "published",
        "2025-10-02",
        1,
        None,
        None,
        None,
        "OW",
    )
    assert iq_http._published(row, viewer)["onThisRun"] is False
    assert iq_http._published_rec(row, viewer)["onThisRun"] is False
