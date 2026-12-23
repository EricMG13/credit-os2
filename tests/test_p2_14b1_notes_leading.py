"""Research Note authority, publication receipts, and Coverage Owner selection."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from iq_install_fixtures import make_slice_0

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import (
    chat_store,
    claims,
    claims_policy,
    install,
    notes,
    notes_schema,
    thesis,
)
from deploy_workflow.iq.leading import leading, leading_for_coverage
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import MnpiLabel

_NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
_OWNER = 7
_READER = 8
_ISSUER = "id:xp"
_PEER = "id:peer"
_TEXT = "Refinancing is on schedule."


@dataclass(frozen=True)
class _Stores:
    iq: sqlite3.Connection
    host: sqlite3.Connection


@pytest.fixture
def stores(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Stores]:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "iq"
    folder.mkdir(mode=0o700)
    path = make_slice_0(folder)
    for family in (chat_store.CHAT, thesis.FAMILY, notes_schema.FAMILY):
        install.ensure(folder, family)
    with install.connect(path) as iq, closing(open_host_private(tmp_path / "host")) as host:
        yield _Stores(iq, host)


def _new_draft(
    iq: sqlite3.Connection,
    *,
    label: MnpiLabel = "public",
    issuers: tuple[str, ...] = (_ISSUER,),
    supersedes_id: int | None = None,
) -> int:
    with write_transaction(iq):
        idea = thesis.create_idea(
            iq, owner_id=_OWNER, title="Credit view", topic_ids=(1,), now=_NOW
        )
        thesis.add_version(
            iq, idea.id, rev=idea.rev, actor_id=_OWNER, text=_TEXT, issuers=issuers, now=_NOW
        )
    notes.create(
        iq, idea.id, actor_id=_OWNER, supersedes_id=supersedes_id, mnpi_label=label, now=_NOW
    )
    return idea.id


class _NoSources:
    def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        return None


def _verdict() -> claims_policy.PublishVerdict:
    run = claims.PinnedRun("example", "a" * 64)
    sheet = claims.Sheet(run, (_TEXT,), (), "")
    policy = replace(claims_policy.SHIPPED_V2, approved=True)
    verdict = claims_policy.check_publish(sheet, policy, _OWNER, _NoSources())
    assert isinstance(verdict, claims_policy.PublishVerdict)
    return verdict


def _publish(stores: _Stores, idea_id: int, *, now: datetime = _NOW) -> None:
    notes.publish(stores.iq, stores.host, idea_id, _verdict(), actor_id=_OWNER, now=now)


def _status(iq: sqlite3.Connection, idea_id: int) -> str:
    row = iq.execute("SELECT status FROM research_notes WHERE idea_id = ?", (idea_id,)).fetchone()
    return str(row[0])


def test_refused_verdict_makes_no_writes(stores: _Stores) -> None:
    draft_id = _new_draft(stores.iq)
    before = (stores.iq.total_changes, stores.host.total_changes)
    for code in ("provenance_mismatch", "mnpi_breach"):
        reasons = ((code, "c1"),)
        with pytest.raises(notes.PublishRefused) as refusal:
            notes.publish(
                stores.iq,
                stores.host,
                draft_id,
                claims.Refused(reasons, ()),
                actor_id=_OWNER,
                now=_NOW,
            )
        assert (refusal.value.status, refusal.value.reasons) == (422, reasons)
    assert (stores.iq.total_changes, stores.host.total_changes) == before
    assert _status(stores.iq, draft_id) == "draft"
    assert notes.search(stores.iq, stores.host, "Refinancing", actor_id=_OWNER) == ()


@pytest.mark.parametrize("digest", ["", "a" * 63, "A" * 64, "g" * 64])
def test_publish_refuses_malformed_verdict_digest(stores: _Stores, digest: str) -> None:
    idea_id = _new_draft(stores.iq)
    verdict = replace(_verdict(), digest=digest)
    with pytest.raises(notes.PublishRefused):
        notes.publish(stores.iq, stores.host, idea_id, verdict, actor_id=_OWNER, now=_NOW)
    assert _status(stores.iq, idea_id) == "draft"


def test_publish_binds_to_expected_digest_when_supplied(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq)
    verdict = _verdict()
    args = (stores.iq, stores.host, idea_id, verdict)
    before = (stores.iq.total_changes, stores.host.total_changes)
    for mismatch in ("0" * 64, "é"):
        with pytest.raises(notes.PublishRefused):
            notes.publish(*args, actor_id=_OWNER, now=_NOW, expected_digest=mismatch)
    assert (stores.iq.total_changes, stores.host.total_changes) == before
    notes.publish(*args, actor_id=_OWNER, now=_NOW, expected_digest=verdict.digest)
    assert _status(stores.iq, idea_id) == "published"


def test_withdrawal_hides_an_edition_with_an_intact_receipt_and_index(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq)
    _publish(stores, idea_id)
    assert notes.search(stores.iq, stores.host, "Refinancing", actor_id=_READER)[0].body == _TEXT
    with pytest.raises(thesis.Forbidden):
        notes.withdraw(stores.iq, idea_id, actor_id=_READER, now=_NOW)

    notes.withdraw(stores.iq, idea_id, actor_id=_OWNER, now=_NOW)
    assert notes.search(stores.iq, stores.host, "Refinancing", actor_id=_OWNER) == ()
    assert _status(stores.iq, idea_id) == "withdrawn"
    assert thesis.idea(stores.iq, idea_id).state == "archived"
    assert stores.host.execute("SELECT note_id FROM note_publications").fetchall() == [(idea_id,)]
    assert stores.host.execute("SELECT note_id FROM fts_notes").fetchall() == [(str(idea_id),)]


def test_search_uses_live_visibility_and_every_issuer_entitlement(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq, issuers=(_ISSUER, _PEER))
    _publish(stores, idea_id)
    query = '"Refinancing"*'
    assert notes.search(stores.iq, stores.host, query, actor_id=_READER)[0].idea_id == idea_id
    literal_terms = 'title:absent OR "Refinancing"*'
    assert notes.search(stores.iq, stores.host, literal_terms, actor_id=_OWNER) == ()
    assert notes.search(stores.iq, stores.host, '("*)', actor_id=_OWNER) == ()

    # The live label rises while the projection still contains the original public label.
    with stores.iq:
        stores.iq.execute(
            "UPDATE research_notes SET mnpi_label = 'private' WHERE idea_id = ?", (idea_id,)
        )
    assert notes.search(stores.iq, stores.host, query, actor_id=_READER) == ()
    assert notes.search(stores.iq, stores.host, query, actor_id=_OWNER)[0].mnpi_label == "private"

    with stores.host:
        stores.host.execute(
            "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', ?, ?)",
            (_ISSUER, _READER, _OWNER, _NOW.isoformat()),
        )
    assert notes.search(stores.iq, stores.host, query, actor_id=_READER) == ()
    with stores.host:
        stores.host.execute(
            "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', ?, ?)",
            (_PEER, _READER, _OWNER, _NOW.isoformat()),
        )
    hits = notes.search(stores.iq, stores.host, query, actor_id=_READER)
    assert [hit.idea_id for hit in hits] == [idea_id]
    with stores.host:
        stores.host.execute(
            "DELETE FROM deal_entitlements WHERE user_id = ? AND issuer_id = ?", (_READER, _PEER)
        )
    assert notes.search(stores.iq, stores.host, query, actor_id=_READER) == ()


def test_search_pins_issuer_entitlements_to_one_snapshot(stores: _Stores, tmp_path: Path) -> None:
    idea_id = _new_draft(stores.iq, label="private", issuers=(_ISSUER, _PEER))
    _publish(stores, idea_id)
    with closing(open_host_private(tmp_path / "host")) as writer:
        with writer:
            writer.execute(
                "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', ?, ?)",
                (_ISSUER, _READER, _OWNER, _NOW.isoformat()),
            )
        snapshots = []

        def move_grant(sql: str) -> None:
            if "FROM deal_entitlements" in sql:
                snapshots.append((stores.iq.in_transaction, stores.host.in_transaction))
                if len(snapshots) == 2:
                    with writer:
                        writer.execute("UPDATE deal_entitlements SET issuer_id = ?", (_PEER,))

        stores.host.set_trace_callback(move_grant)
        try:
            assert notes.search(stores.iq, stores.host, "Refinancing", actor_id=_READER) == ()
        finally:
            stores.host.set_trace_callback(None)
        assert writer.execute("SELECT issuer_id FROM deal_entitlements").fetchone()[0] == _PEER
    assert snapshots == [(True, True), (True, True)]
    assert not stores.iq.in_transaction and not stores.host.in_transaction


@pytest.mark.parametrize(
    ("state", "owner", "topics"),
    [
        ("draft", _OWNER, "[1]"),
        ("published", _READER, "[1]"),
        ("published", _OWNER, "bad json"),
        ("published", _OWNER, "1"),
    ],
)
def test_search_skips_invalid_ideas(stores: _Stores, state: str, owner: int, topics: str) -> None:
    invalid, valid = _new_draft(stores.iq), _new_draft(stores.iq)
    _publish(stores, invalid)
    _publish(stores, valid)
    with write_transaction(stores.iq):
        stores.iq.execute(
            "UPDATE ideas SET state = ?, owner_id = ?, topic_ids = ? WHERE id = ?",
            (state, owner, topics, invalid),
        )
    hits = notes.search(stores.iq, stores.host, "Refinancing", actor_id=_READER)
    assert [hit.idea_id for hit in hits] == [valid]


def test_host_commit_failure_retries_the_same_publication(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq)
    at_host_begin: list[tuple[str, bool]] = []

    def deny_commit(action: int, argument: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and argument == "BEGIN":
            at_host_begin.append((_status(stores.iq, idea_id), stores.iq.in_transaction))
        if action == sqlite3.SQLITE_TRANSACTION and argument == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    stores.host.set_authorizer(deny_commit)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            _publish(stores, idea_id)
    finally:
        stores.host.set_authorizer(None)

    assert at_host_begin == [("published", False)]
    assert _status(stores.iq, idea_id) == "published"
    assert stores.host.execute("SELECT * FROM note_publications").fetchall() == []
    assert notes.search(stores.iq, stores.host, "Refinancing", actor_id=_OWNER) == ()
    later = _NOW + timedelta(days=1)
    _publish(stores, idea_id, now=later)
    _publish(stores, idea_id, now=later)
    assert stores.host.execute("SELECT * FROM note_publications").fetchall() == [
        (idea_id, "2026-12-23T09:00:00+00:00"),
    ]
    assert stores.host.execute("SELECT note_id FROM fts_notes").fetchall() == [(str(idea_id),)]


def test_in_review_note_refuses_thesis_edits(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq)
    with write_transaction(stores.iq):
        stores.iq.execute(
            "UPDATE research_notes SET status = 'in_review' WHERE idea_id = ?", (idea_id,)
        )
    before = thesis.idea(stores.iq, idea_id)
    action = {"rev": before.rev, "actor_id": _OWNER, "now": _NOW}
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.add_version(stores.iq, idea_id, text="Changed", issuers=(_ISSUER,), **action)
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.set_title(stores.iq, idea_id, title="New", **action)
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.set_topics(stores.iq, idea_id, topic_ids=(2,), **action)
    assert thesis.idea(stores.iq, idea_id) == before


def test_managed_thesis_keeps_published_versions(stores: _Stores) -> None:
    idea_id = _new_draft(stores.iq)
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.publish(stores.iq, idea_id, rev=2, actor_id=_OWNER, now=_NOW)
    _publish(stores, idea_id)
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.add_version(
            stores.iq, idea_id, rev=3, actor_id=_OWNER, text="Changed", issuers=(_ISSUER,), now=_NOW
        )
    with pytest.raises(thesis.InvalidTransition), write_transaction(stores.iq):
        thesis.archive(stores.iq, idea_id, rev=3, actor_id=_OWNER, now=_NOW)
    assert [version.text for version in thesis.versions(stores.iq, idea_id)] == [_TEXT]

    successor = _new_draft(stores.iq, supersedes_id=idea_id)
    assert _status(stores.iq, idea_id) == "published"
    _publish(stores, successor)
    assert _status(stores.iq, idea_id) == "superseded"
    assert thesis.idea(stores.iq, idea_id).state == "archived"
    hits = notes.search(stores.iq, stores.host, "Refinancing", actor_id=_OWNER)
    assert [hit.idea_id for hit in hits] == [successor]


def test_a_withdrawn_edition_cannot_get_two_published_successors(stores: _Stores) -> None:
    previous = _new_draft(stores.iq)
    _publish(stores, previous)
    notes.withdraw(stores.iq, previous, actor_id=_OWNER, now=_NOW)
    first = _new_draft(stores.iq, supersedes_id=previous)
    second = _new_draft(stores.iq, supersedes_id=previous)
    _publish(stores, first)
    notes.withdraw(stores.iq, first, actor_id=_OWNER, now=_NOW)
    with pytest.raises(thesis.InvalidTransition):
        _publish(stores, second)
    assert _status(stores.iq, second) == "draft"


@dataclass(frozen=True)
class _Recommendation:
    id: int
    author_id: int
    committed_at: str
    topic_id: int = 1
    kind: str = "recommendation"
    grade: str | None = "MW"
    state: str = "published"
    label: str = "public"


def test_coverage_owner_wins_only_with_a_public_published_recommendation() -> None:
    owner = _Recommendation(1, _OWNER, "2026-12-20T09:00:00+00:00", grade="Modest UW")
    other = _Recommendation(2, _READER, "2026-12-21T09:00:00+00:00")
    rows = [
        owner,
        other,
        replace(owner, id=3, state="withdrawn"),
        replace(owner, id=4, label="private"),
    ]
    latest = leading(rows)
    assert latest is not None and latest.leader == other
    pinned = leading_for_coverage(rows, coverage_owner_id=_OWNER)
    assert pinned is not None and pinned.leader == owner
    assert [(follower.row.id, follower.agrees) for follower in pinned.others] == [(2, False)]
    fallback = leading_for_coverage(rows[1:], coverage_owner_id=_OWNER)
    assert fallback is not None and fallback.leader == other
    with pytest.raises(TypeError, match="coverage_owner_id"):
        leading_for_coverage(rows, coverage_owner_id=True)
