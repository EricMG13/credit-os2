"""Sealed AE-6 answer key: claims v2, the Research Note lifecycle and Signal staleness.

Unmarked tests hold the landed C6 and C7 contracts and prove the seeded stores are valid, so a
strict xfail below fails for its missing slice and not for its setup. Expected values are typed by
hand. The names the unbuilt slices must supply are:

- P2-14a ``claims_policy.check_publish(sheet, policy, signer_id, resolver)``: ``claims.Refused``, or
  a verdict with ``passages`` (``text``, ``badge``) and ``advisories`` (``(code, subject)`` pairs).
- P2-14b ``iq.notes``: ``create``, ``publish``, ``withdraw``, ``search`` and ``PublishRefused``.
  Each write owns its transactions.
- P2-14c ``iq.staleness``: ``scan(signal_root, iq_db, host_db, now=)`` and ``review_badge``.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import FrozenInstanceError, dataclass, fields, replace
from datetime import UTC, datetime
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from typing import Any

import pytest
from iq_install_fixtures import make_slice_0

from deploy_workflow.iq import (
    chat_store,
    claims,
    claims_policy,
    install,
    notes_schema,
    thesis,
    workbench_schema,
)
from deploy_workflow.signal import issuers
from deploy_workflow.signal import store as signal_store
from deploy_workflow.signal.feeds import Entry
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import (
    NotePublicationDto,
    NoteStatus,
    ResearchNoteDto,
    derived_idea_state,
)

type _Fields = tuple[str, str, str, str, str, str, claims.PeriodKind, str, str]

_NOW = datetime(2026, 12, 23, 9, tzinfo=UTC)
_STAMP = "2026-12-23T09:00:00+00:00"
_ANALYST = 7
_ISSUER = "id:xp"
_TITLE = "Example P refinancing"
_TEXT = "Refinancing risk is contained."
_UNCHECKED = "Analyst prose — unchecked"
_ADDRESS = "T4.4:net-leverage"
_PRIMARY_RUN = claims.PinnedRun("primaryco-2026", "a" * 64)
_PEER_RUN = claims.PinnedRun("peer1-2026", "b" * 64)


def _fields(issuer: str, value: str) -> _Fields:
    return issuer, "net leverage", "LTM Sep-26", "x", value, "USD", "LTM", issuer, f"{value}x"


_SOURCES = {_PRIMARY_RUN: _fields("PrimaryCo", "4.2"), _PEER_RUN: _fields("Peer1", "3.8")}


class _Rows:
    def row(self, run: claims.PinnedRun, address: str) -> claims.SourceRow | None:
        if address != _ADDRESS or run not in _SOURCES:
            return None
        return claims.SourceRow(run.run_id, run.digest, *_SOURCES[run])


def _cited(claim_id: str, run: claims.PinnedRun) -> claims.Sourced:
    return claims.Sourced(claim_id, run, _ADDRESS, *_SOURCES[run])


def _operand(run: claims.PinnedRun, role: claims.OperandRole) -> claims.Operand:
    issuer, metric, period, unit, value, currency, period_kind, *_ = _SOURCES[run]
    return claims.Operand(
        issuer, metric, (period,), unit, Decimal(value), currency, period_kind, role=role
    )


def _sheet(*pills: claims.Claim, wording: tuple[str, ...] = ()) -> claims.Sheet:
    return claims.Sheet(_PRIMARY_RUN, wording, pills, "", pinned_runs=(_PRIMARY_RUN, _PEER_RUN))


def _planned(module: str) -> Any:
    return import_module(f"deploy_workflow.iq.{module}")


def _verdict(sheet: claims.Sheet) -> Any:
    policy = replace(claims_policy.SHIPPED_V2, approved=True)
    return _planned("claims_policy").check_publish(sheet, policy, _ANALYST, _Rows())


def _output_of(name: str, *operands: claims.Operand) -> claims.Output | str:
    rule = claims_policy.SHIPPED_V2.operations[name].output_rule
    assert rule is not None
    return rule(operands)


@dataclass(frozen=True)
class _World:
    iq: sqlite3.Connection
    host: sqlite3.Connection


@contextmanager
def _open_world(root: Path) -> Iterator[_World]:
    root.mkdir(mode=0o700, exist_ok=True)
    folder = root / "iq"
    folder.mkdir(mode=0o700)
    live = make_slice_0(folder)
    for family in (chat_store.CHAT, thesis.FAMILY, workbench_schema.FAMILY, notes_schema.FAMILY):
        install.ensure(folder, family)
    with install.connect(live) as iq, closing(open_host_private(root / "host")) as host:
        yield _World(iq, host)


@pytest.fixture(autouse=True)
def local_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))


@pytest.fixture
def world(tmp_path: Path) -> Iterator[_World]:
    with _open_world(tmp_path) as opened:
        yield opened


@contextmanager
def _write(db: sqlite3.Connection) -> Iterator[None]:
    db.execute("BEGIN IMMEDIATE")
    with db:
        yield


def _add_version(world: _World, note_id: int, text: str) -> None:
    thesis.add_version(
        world.iq,
        note_id,
        rev=thesis.idea(world.iq, note_id).rev,
        actor_id=_ANALYST,
        text=text,
        issuers=(_ISSUER,),
        now=_NOW,
    )


def _seed_idea(world: _World, text: str = _TEXT) -> int:
    with _write(world.iq):
        idea = thesis.create_idea(
            world.iq, owner_id=_ANALYST, title=_TITLE, topic_ids=(1,), now=_NOW
        )
        _add_version(world, idea.id, text)
    return idea.id


def _seed_published(world: _World) -> int:
    """Seed a published, indexed v1 through landed code and tables only."""
    note_id = _seed_idea(world)
    with _write(world.iq):
        rev = thesis.idea(world.iq, note_id).rev
        thesis.publish(world.iq, note_id, rev=rev, actor_id=_ANALYST, now=_NOW)
        world.iq.execute(
            "INSERT INTO research_notes (idea_id, note_kind, mnpi_label, owner_id, status,"
            " created_at, updated_at) VALUES (?, 'note', 'public', ?, 'published', ?, ?)",
            (note_id, _ANALYST, _STAMP, _STAMP),
        )
    with world.host:
        world.host.execute("INSERT INTO note_publications VALUES (?, ?)", (note_id, _STAMP))
        world.host.execute(
            "INSERT INTO fts_notes (note_id, issuer_id, mnpi_label, owner_id, title, body)"
            " VALUES (?, ?, 'public', ?, ?, ?)",
            (str(note_id), _ISSUER, _ANALYST, _TITLE, _TEXT),
        )
    return note_id


def _status(world: _World, note_id: int) -> str:
    row = world.iq.execute("SELECT status FROM research_notes WHERE idea_id = ?", (note_id,))
    return str(row.fetchone()[0])


def _receipts(world: _World) -> list[tuple[int, str]]:
    return world.host.execute("SELECT note_id, published_at FROM note_publications").fetchall()


def _indexed(world: _World) -> list[tuple[str]]:
    sql = "SELECT note_id FROM fts_notes WHERE fts_notes MATCH ?"
    return world.host.execute(sql, ('"refinancing"',)).fetchall()


def _events(world: _World) -> list[tuple[str, str, str, float]]:
    sql = "SELECT note_id, issuer_id, trigger_kind, delta_bps FROM stale_note_events ORDER BY id"
    return world.host.execute(sql).fetchall()


def _vendor_email(root: Path, *, ai_permitted: bool, after_bps: int) -> str:
    """Store one vendor email that reports a spread move for the note's issuer."""
    summary = f"Example P first lien spread moved 340 -> {after_bps} bps"
    key = "urn:credit-os:email:0123456789abcdef:0"
    entry = Entry("Example P spread move", "", _NOW, summary, item_key=key, fetch_eligible=False)
    with closing(signal_store.open_db(root)) as db:
        source = signal_store.create_vendor_email_source(db, "Vendor", "moodys.com", "owner")
        signal_store.set_source_policy(
            db, source, shared_excerpt_permitted=True, ai_permitted=ai_permitted
        )
        assert signal_store.add_story(db, source, entry, _NOW) == "new"
        issuers.add_issuer(db, issuers.Form("Example P", library_key=_ISSUER), "Admin")
    return summary


def _scan_deltas(root: Path, *, ai_permitted: bool, after_bps: int) -> list[float]:
    with _open_world(root) as opened:
        _seed_published(opened)
        _vendor_email(root / "shared", ai_permitted=ai_permitted, after_bps=after_bps)
        _planned("staleness").scan(root / "shared", opened.iq, opened.host, now=_NOW)
        return [event[3] for event in _events(opened)]


def test_policy_v2_declares_the_unchecked_prose_label() -> None:
    policy = claims_policy.SHIPPED_V2
    assert isinstance(policy, claims_policy.PolicyV2)
    assert (policy.version, policy.allow_prose_figures) == ("2", True)
    assert policy.unchecked_prose_label == _UNCHECKED
    for field in fields(policy):
        with pytest.raises(FrozenInstanceError):
            setattr(policy, field.name, None)


def test_v2_contract_types_carry_cross_issuer_operands() -> None:
    numerator, denominator = _operand(_PRIMARY_RUN, "numerator"), _operand(_PEER_RUN, "denominator")
    assert (numerator.issuer, numerator.role) == ("PrimaryCo", "numerator")
    assert (denominator.issuer, denominator.role) == ("Peer1", "denominator")
    assert (numerator.currency, numerator.period_kind) == ("USD", "LTM")
    pair = ("PrimaryCo", "Peer1")
    assert claims.Output("PrimaryCo", "net leverage", (), "x", issuers=pair).issuers == pair
    assert _sheet().pinned_runs == (_PRIMARY_RUN, _PEER_RUN)
    assert claims.ZERO_DENOMINATOR == "zero_denominator"
    assert claims.CURRENCY_MISMATCH == "currency_mismatch"
    assert claims.PERIOD_KIND_MISMATCH == "period_kind_mismatch"
    assert claims.PROVENANCE_MISMATCH == "provenance_mismatch"


@pytest.mark.parametrize(
    ("status", "state"),
    [
        ("draft", "draft"),
        ("in_review", "draft"),
        ("published", "published"),
        ("superseded", "archived"),
        ("withdrawn", "archived"),
    ],
)
def test_note_status_maps_to_the_idea_state(status: NoteStatus, state: str) -> None:
    assert derived_idea_state(status) == state


def test_publication_receipt_is_immutable_and_holds_only_the_event() -> None:
    receipt = NotePublicationDto(41, _STAMP)
    assert [field.name for field in fields(receipt)] == ["note_id", "published_at"]
    for field in fields(receipt):
        with pytest.raises(FrozenInstanceError):
            setattr(receipt, field.name, None)
    with pytest.raises(TypeError):
        NotePublicationDto.from_dict({**receipt.to_dict(), "status": "withdrawn"})
    for note_id, published_at in ((0, _STAMP), (True, _STAMP), (41, " ")):
        with pytest.raises(ValueError):
            NotePublicationDto(note_id, published_at)


def test_seeded_note_satisfies_the_landed_store_contracts(world: _World) -> None:
    note_id = _seed_published(world)
    row = dict(world.iq.execute("SELECT * FROM research_notes").fetchone())
    note = ResearchNoteDto.from_dict({**row, "cos_default": bool(row["cos_default"])})
    assert (note.idea_id, note.owner_id, note.status) == (note_id, _ANALYST, "published")
    assert thesis.idea(world.iq, note_id).state == derived_idea_state(note.status)
    assert _receipts(world) == [(note_id, _STAMP)]
    assert _indexed(world) == [(str(note_id),)]
    assert _events(world) == []


@pytest.mark.parametrize("ai_permitted", [True, False])
def test_seeded_vendor_email_is_linked_to_the_note_issuer(
    tmp_path: Path, ai_permitted: bool
) -> None:
    summary = _vendor_email(tmp_path, ai_permitted=ai_permitted, after_bps=385)
    sql = (
        "SELECT src.kind, src.ai_permitted, src.shared_excerpt_permitted, s.summary, i.library_key"
        " FROM stories s JOIN sources src ON src.id = s.source_id"
        " JOIN issuer_stories l ON l.story_id = s.id JOIN issuers i ON i.id = l.issuer_id"
    )
    with closing(signal_store.open_db(tmp_path)) as db:
        stored = [tuple(row) for row in db.execute(sql)]
    assert stored == [("vendor_email", int(ai_permitted), 1, summary, _ISSUER)]


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
@pytest.mark.parametrize("stated_value", ["3.1", "4.2"], ids=["value", "display-only"])
def test_tampered_cited_pill_blocks_publication(stated_value: str) -> None:
    genuine = _cited("c1", _PRIMARY_RUN)
    assert not isinstance(_verdict(_sheet(genuine)), claims.Refused)
    tampered = _verdict(_sheet(replace(genuine, value=stated_value, display_text="3.1x")))
    assert isinstance(tampered, claims.Refused)
    assert ("provenance_mismatch", "c1") in tampered.reasons


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
@pytest.mark.parametrize(
    ("prose", "figure"),
    [("Net leverage is 3.1x", "3.1x"), ("Management targets ~3.5x by 2028", "~3.5x")],
    ids=["stripped-pill", "free-prose"],
)
def test_unpilled_figure_publishes_with_the_unchecked_badge(prose: str, figure: str) -> None:
    verdict = _verdict(_sheet(_cited("c1", _PRIMARY_RUN), wording=(prose,)))
    assert not isinstance(verdict, claims.Refused)
    badges = {passage.text: passage.badge for passage in verdict.passages}
    assert badges == {prose: _UNCHECKED, "4.2x": None}
    assert figure in {subject for _, subject in verdict.advisories}


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
def test_analyst_override_publishes_with_its_baseline_and_an_advisory() -> None:
    statement = "Net leverage 3.9x (Model baseline: 4.2x)"
    verdict = _verdict(_sheet(claims.Accepted("a1", statement, _ANALYST)))
    assert not isinstance(verdict, claims.Refused)
    assert [(item.text, item.badge) for item in verdict.passages] == [(statement, _UNCHECKED)]
    assert "a1" in {subject for _, subject in verdict.advisories}


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
def test_cross_issuer_operations_compute_from_exact_operands() -> None:
    first, second = _operand(_PRIMARY_RUN, "numerator"), _operand(_PEER_RUN, "denominator")
    output = _output_of("ratio", first, second)
    assert isinstance(output, claims.Output)
    assert output.issuers == ("PrimaryCo", "Peer1")
    ratio = claims_policy.SHIPPED_V2.operations["ratio"].compute((first.value, second.value))
    assert abs(ratio * Decimal("3.8") - Decimal("4.2")) < Decimal("1e-20")
    assert ratio.quantize(Decimal("0.0001")) == Decimal("1.1053")

    first, second = replace(first, role="minuend"), replace(second, role="subtrahend")
    assert isinstance(_output_of("difference", first, second), claims.Output)
    difference = claims_policy.SHIPPED_V2.operations["difference"]
    assert difference.compute((first.value, second.value)) == Decimal("0.4")


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"value": Decimal(0)}, "zero_denominator"),
        ({"currency": "EUR"}, "currency_mismatch"),
        ({"period_kind": "FY"}, "period_kind_mismatch"),
    ],
)
def test_cross_issuer_ratio_refuses_unusable_operands(change: dict[str, Any], reason: str) -> None:
    denominator = replace(_operand(_PEER_RUN, "denominator"), **change)
    assert _output_of("ratio", _operand(_PRIMARY_RUN, "numerator"), denominator) == reason


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14a")
@pytest.mark.parametrize(("result", "blocked"), [("1.1053", False), ("1.2053", True)])
def test_derived_cross_issuer_pill_is_recomputed(result: str, blocked: bool) -> None:
    operands = _operand(_PRIMARY_RUN, "numerator"), _operand(_PEER_RUN, "denominator")
    output = _output_of("ratio", *operands)
    assert isinstance(output, claims.Output)
    derived = claims.Derived(
        "d1",
        "ratio",
        ("c1", "c2"),
        output.issuer,
        output.metric,
        output.periods,
        output.unit,
        result,
        display_text=result,
    )
    sheet = _sheet(_cited("c1", _PRIMARY_RUN), _cited("c2", _PEER_RUN), derived)
    assert isinstance(_verdict(sheet), claims.Refused) is blocked


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14b")
def test_publish_commits_v1_to_both_stores(world: _World) -> None:
    notes = _planned("notes")
    note_id = _seed_idea(world)
    draft = notes.create(world.iq, note_id, actor_id=_ANALYST, supersedes_id=None, now=_NOW)
    assert (draft.idea_id, draft.owner_id, draft.status) == (note_id, _ANALYST, "draft")
    assert _receipts(world) == []
    verdict = _verdict(_sheet(_cited("c1", _PRIMARY_RUN)))
    notes.publish(world.iq, world.host, note_id, verdict, actor_id=_ANALYST, now=_NOW)
    assert _status(world, note_id) == "published"
    assert thesis.idea(world.iq, note_id).state == "published"
    ((published_id, published_at),) = _receipts(world)
    assert (published_id, datetime.fromisoformat(published_at)) == (note_id, _NOW)


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14b")
def test_publish_refuses_a_blocked_verdict_and_writes_nothing(world: _World) -> None:
    notes = _planned("notes")
    note_id = _seed_idea(world)
    notes.create(world.iq, note_id, actor_id=_ANALYST, supersedes_id=None, now=_NOW)
    blocked = claims.Refused((("provenance_mismatch", "c1"),), ())
    with pytest.raises(notes.PublishRefused) as refusal:
        notes.publish(world.iq, world.host, note_id, blocked, actor_id=_ANALYST, now=_NOW)
    assert (refusal.value.status, refusal.value.reasons) == (422, blocked.reasons)
    assert (_status(world, note_id), _receipts(world)) == ("draft", [])


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14b")
def test_published_v1_refuses_another_version(world: _World) -> None:
    note_id = _seed_published(world)
    with pytest.raises(thesis.InvalidTransition), _write(world.iq):
        _add_version(world, note_id, "Edited after publication")
    assert [version.text for version in thesis.versions(world.iq, note_id)] == [_TEXT]


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14b")
def test_editing_a_published_note_starts_a_linked_draft(world: _World) -> None:
    v1, v2 = _seed_published(world), _seed_idea(world, "Refinancing risk has risen.")
    draft = _planned("notes").create(world.iq, v2, actor_id=_ANALYST, supersedes_id=v1, now=_NOW)
    assert (draft.idea_id, draft.status, draft.supersedes_id) == (v2, "draft", v1)
    assert _status(world, v1) == "published"
    assert [version.text for version in thesis.versions(world.iq, v1)] == [_TEXT]


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14b")
def test_withdrawn_note_leaves_search_before_the_reconciler_runs(world: _World) -> None:
    notes = _planned("notes")
    note_id = _seed_published(world)

    def hits() -> list[int]:
        found = notes.search(world.iq, world.host, "refinancing", actor_id=_ANALYST)
        return [hit.idea_id for hit in found]

    assert hits() == [note_id]
    notes.withdraw(world.iq, note_id, actor_id=_ANALYST, now=_NOW)
    assert _status(world, note_id) == "withdrawn"
    assert thesis.idea(world.iq, note_id).state == "archived"
    assert _indexed(world) == [(str(note_id),)]  # The stale index row is still there.
    assert hits() == []


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14c")
def test_permitted_spread_move_suggests_review_without_a_paid_run(
    world: _World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staleness = _planned("staleness")
    note_id = _seed_published(world)
    _vendor_email(tmp_path / "shared", ai_permitted=True, after_bps=385)
    launches: list[object] = []

    def refuse_launch(*args: object, **_options: object) -> None:
        launches.append(args)
        raise AssertionError("A staleness scan must not launch a run")

    monkeypatch.setattr(subprocess, "Popen", refuse_launch)
    staleness.scan(tmp_path / "shared", world.iq, world.host, now=_NOW)
    assert _events(world) == [(str(note_id), _ISSUER, "signal", 45.0)]
    assert staleness.review_badge(world.host, note_id) == "Review suggested (+45 bps)"
    assert launches == []
    assert world.iq.execute("SELECT COUNT(*) FROM holds").fetchone()[0] == 0
    assert _status(world, note_id) == "published"


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14c")
def test_ai_withheld_vendor_email_creates_no_staleness_event(tmp_path: Path) -> None:
    assert _scan_deltas(tmp_path / "permitted", ai_permitted=True, after_bps=385) == [45.0]
    assert _scan_deltas(tmp_path / "withheld", ai_permitted=False, after_bps=385) == []


@pytest.mark.xfail(strict=True, reason="AE-6 awaits P2-14c")
def test_spread_move_must_exceed_25_bps(tmp_path: Path) -> None:
    assert _scan_deltas(tmp_path / "above", ai_permitted=True, after_bps=366) == [26.0]
    assert _scan_deltas(tmp_path / "at-threshold", ai_permitted=True, after_bps=365) == []
