"""Capture-side checks for the frozen EX-40D-01, 02.2, 04.5 and 05.1 examples."""

import hashlib
import json
import sqlite3
import subprocess
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple, Never, cast
from unittest.mock import Mock

import pytest
from test_iq_40d_schema_lineage import _doc, _edition, _frozen

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.iq import claims, claims_policy, doc_versions, notes
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq import publication_service as publication
from deploy_workflow.iq.publication_service import Refused
from deploy_workflow.signal import store
from react_frontend import _hosted_signal
from react_frontend.coverage_engine.service import CoverageService
from react_frontend.routes_notes import _read_edition

pytest_plugins = ["test_iq_40d_schema_lineage"]

_NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
_CREATED = "2026-12-10T10:00:00Z"
_DELIVERED = "2026-12-10T12:00:00Z"
_PUBLISHED = "2026-12-12T09:00:00Z"
_MOVE = "340 -> 385 bps on 2026-12-08"
_SOURCE = "https://wire.example/feed"
_REPLACEMENT = doc_versions.ReplacementInput("pre", "exec", "Final terms changed", 7, _NOW)


class Case(NamedTuple):
    ctx: jobs.MonitoringContext
    signal: sqlite3.Connection
    accounts: Path


@pytest.fixture
def case(iq_path: Path, dbs: tuple[sqlite3.Connection, sqlite3.Connection]) -> Iterator[Case]:
    iq, host = dbs
    accounts, root = iq_path.parent, iq_path.parent / "shared"
    with closing(store.open_db(root)) as signal:
        sql = """INSERT INTO sources
                 (id, name, kind, url, state, proposed_by, created_at,
                  ai_permitted, shared_excerpt_permitted, ai_epoch, excerpt_epoch)
                 VALUES (1, 'Wire', 'news', ?, 'approved', 'owner', ?, 1, 1, 3, 4)"""
        with signal:
            signal.execute(sql, (_SOURCE, _PUBLISHED))
        yield Case(jobs.MonitoringContext(iq, host, root, lambda: _NOW), signal, accounts)


def _note(
    ctx: jobs.MonitoringContext,
    note: int,
    issuers: tuple[str, ...] = ("id:acme",),
    *,
    parent: int | None = None,
    delivered: bool = True,
) -> None:
    created, published = (_PUBLISHED, _PUBLISHED) if parent else (_CREATED, _DELIVERED)
    with ctx.iq:
        _edition(ctx.iq, note, parent, "published" if delivered or parent else "draft")
        sql = "UPDATE thesis_versions SET created_at = ?, issuers = ? WHERE idea_id = ? AND n = 2"
        ctx.iq.execute(sql, (created, json.dumps(issuers), note))
        sql = "UPDATE research_notes SET status = 'superseded' WHERE idea_id = ?"
        ctx.iq.execute(sql, (parent,))
    if delivered:
        with ctx.host:
            ctx.host.execute("INSERT INTO note_publications VALUES (?, ?)", (note, published))


def _story(
    signal: sqlite3.Connection,
    story_id: int,
    summary: str = _MOVE,
    published: str = _PUBLISHED,
    issuers: tuple[str | None, ...] = ("id:acme",),
) -> None:
    with signal:
        sql = """INSERT INTO stories
                 (id, source_id, title, link, link_key, title_key, published_at, fetched_at,
                  summary, category, display_only_url, fetch_eligible)
                 VALUES (?, 1, 'Écart', ?, ?, 'écart', ?, ?, ?, NULL, NULL, 1)"""
        link = f"https://item.example/{story_id}"
        signal.execute(sql, (story_id, link, str(story_id), published, _PUBLISHED, summary))
        insert = """INSERT OR IGNORE INTO issuers
                    (name, aliases, library_key, created_by, created_at)
                    VALUES (?, '[]', ?, 'owner', ?)"""
        join = """INSERT INTO issuer_stories(issuer_id, story_id)
                  SELECT id, ? FROM issuers WHERE name = ?"""
        for key in issuers:
            signal.execute(insert, (repr(key), key, _PUBLISHED))
            signal.execute(join, (story_id, repr(key)))


def _events(ctx: jobs.MonitoringContext) -> list[sqlite3.Row]:
    return ctx.iq.execute("SELECT * FROM review_events ORDER BY lineage_root_id").fetchall()


def _cursor(iq: sqlite3.Connection) -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(jobs.job_status(iq)[0]["cursor_json"]))


@pytest.mark.parametrize(
    ("summary", "published", "delta"),
    [
        ("340 -> 364.99 bps", _PUBLISHED, None),
        ("340 -> 365.00 bps", _PUBLISHED, None),
        ("340 → 365.01 bps", _PUBLISHED, "25.01"),
        (_MOVE, _PUBLISHED, "45"),
        (_MOVE, "2026-12-09T23:59:59Z", None),
        (_MOVE, "2026-12-10T05:00:00-05:00", "45"),
        (_MOVE, "2026-12-12T09:00:00", None),
        ("340 -> 385 bps and 200 → 250 bps", _PUBLISHED, None),
    ],
)
def test_frozen_spread(case: Case, summary: str, published: str, delta: str | None) -> None:
    _note(case.ctx, 1)
    _story(case.signal, 1, summary, published)
    assert jobs.run_signal_spread_scan(case.ctx) == int(delta is not None)
    entries = [json.loads(row["evidence_json"]) for row in _events(case.ctx)]
    actual = [(entry["published_at"], entry["delta_bps"]) for entry in entries]
    assert actual == ([(published, delta)] if delta is not None else [])


@pytest.mark.parametrize(
    ("kind", "ai", "excerpt"),
    [("news", 1, 0), ("market", 0, 1), ("filing", 1, 1)]
    + [("vendor_email", ai, ex) for ai, ex in ((1, 1), (0, 1), (1, 0))],
)
def test_source_permissions_and_evidence(case: Case, kind: str, ai: int, excerpt: int) -> None:
    expected = int((kind, ai, excerpt) == ("vendor_email", 1, 1))
    _note(case.ctx, 1)
    with case.signal:
        sql = "UPDATE sources SET kind = ?, ai_permitted = ?, shared_excerpt_permitted = ?"
        case.signal.execute(sql, (kind, ai, excerpt))
    _story(case.signal, 1)
    assert jobs.run_signal_spread_scan(case.ctx) == expected
    events = _events(case.ctx)
    assert len(events) == expected
    if not events:
        return
    [row] = events
    assert (row["scope_level"], row["instrument_id"], row["status"]) == ("issuer", None, "open")
    identity = store.get_meta(case.signal, "store_id")
    link = "https://item.example/1"
    fields = [identity, "acme", 1, 1, "Écart", link, "1", "écart", _PUBLISHED, _PUBLISHED]
    fields += [_MOVE, None, None, 1]
    digest = hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode())
    source = {"source_id": 1, "source_kind": kind, "source_url": _SOURCE, "used_excerpt": True}
    epochs = {"ai_epoch": 3, "excerpt_epoch": 4, "store_id": identity}
    assert row["idempotency_key"] == f"signal_spread:1:acme:{identity}:1"
    assert link not in row["evidence_json"]
    assert json.loads(row["evidence_json"]) == {
        "story_id": 1,
        "published_at": _PUBLISHED,
        "observation_date": "2026-12-08",
        "before_bps": "340",
        "after_bps": "385",
        "delta_bps": "45",
        "source_ref": "Signal",
        "summary": "Spread moved from 340 to 385 bps.",
        "story_digest_v1": digest.hexdigest(),
        "carried_sources": [source | epochs],
    }


def test_single_story_batch_preserves_all_issuer_links(case: Case) -> None:
    _note(case.ctx, 1)
    _note(case.ctx, 2, ("beta",))
    for story in (1, 2, 3):
        _story(case.signal, story, "No spread change")
    _story(case.signal, 4, issuers=("ACME", "ID:acme", "beta", None, ""))
    assert [jobs.run_signal_spread_scan(case.ctx, batch_limit=1) for _ in range(5)] == [0] * 5
    assert _cursor(case.ctx.iq)["last_scan_story_id"] == 3
    assert [jobs.run_signal_spread_scan(case.ctx, batch_limit=1) for _ in range(2)] == [0, 2]
    assert [row["issuer_id"] for row in _events(case.ctx)] == ["acme", "beta"]
    assert case.ctx.iq.execute("SELECT count(*) FROM review_event_history").fetchone()[0] == 2


@pytest.mark.parametrize("batch_limit", [1, 2])
def test_backfill_wraps_under_continuous_forward_arrivals(case: Case, batch_limit: int) -> None:
    _note(case.ctx, 1)
    for story in range(2, 8):
        _story(case.signal, story, "No spread change")
    iq = case.ctx.iq
    for _ in range(8):
        assert jobs.run_signal_spread_scan(case.ctx, batch_limit=batch_limit) == 0
        cursor = _cursor(iq)
        if cursor["backfill_after_id"] == 2:
            break
    assert cursor["backfill_after_id"] == 2 and cursor["backfill_upper_id"] >= 3
    _story(case.signal, 1, published="2026-12-12T10:00:00+02:00")
    for story in range(8, 30):
        _story(case.signal, story)
        before = _cursor(iq)
        assert jobs.run_signal_spread_scan(case.ctx, batch_limit=batch_limit) <= batch_limit
        after = _cursor(iq)
        if before["backfill_after_id"] and after["backfill_after_id"]:
            assert after["backfill_upper_id"] == before["backfill_upper_id"]
    assert _cursor(iq)["max_published_at"] == _PUBLISHED
    assert sum(json.loads(row["evidence_json"])["story_id"] == 1 for row in _events(case.ctx)) == 1


@pytest.mark.parametrize("during_scan", [False, True])
def test_spread_handover(case: Case, during_scan: bool) -> None:
    ctx = case.ctx
    _note(ctx, 1)
    _note(ctx, 3)
    _note(ctx, 2, parent=1, delivered=False)
    _story(case.signal, 1, published="2026-12-11T12:00:00Z")

    def finish_receipt(sql: str) -> None:
        # A deferred reader reaches this receipt read with its snapshot already pinned.
        if sql == "BEGIN IMMEDIATE" or "FROM note_publications" in sql:
            writer.commit()

    scan = replace(ctx, chronology_sync=lambda iq, _, root, _at: iq.in_transaction and root != 3)
    path = case.accounts / "host" / "host_private.db"
    with closing(sqlite3.connect(path, autocommit=not during_scan)) as writer:
        writer.execute("INSERT INTO note_publications VALUES (2, ?)", (_PUBLISHED,))
        sql = """INSERT INTO note_lineage_order
                 (seq, lineage_root_id, note_id, kind, operation_id, recorded_at)
                 SELECT ?, ?, note_id, 'receipt', ?, published_at FROM note_publications
                 WHERE note_id = ?"""
        orders = [(1, 1, "pub-1", 1), (2, 1, "pub-2", 2), (9, 3, "pub-3", 3)]
        writer.executemany(sql, orders)
        ctx.host.set_trace_callback(finish_receipt)
        assert jobs.run_signal_spread_scan(scan) == 1
        ctx.host.set_trace_callback(None)
    [event] = _events(ctx)
    assert (event["origin_note_id"], event["current_note_id"]) == (1, 2)
    detail = ctx.iq.execute("SELECT detail_json FROM review_event_history").fetchone()[0]
    assert json.loads(detail) == {"prev_rev": 0, "new_rev": 1, "host_seq": 2}
    assert jobs.run_signal_spread_scan(ctx) == 1
    assert [row["lineage_root_id"] for row in _events(ctx)] == [1, 3]


@pytest.mark.parametrize("pre_existing", [False, True])
def test_executed_terms_uses_frozen_basis(case: Case, pre_existing: bool) -> None:
    ctx = case.ctx
    with ctx.iq:
        _doc(ctx.iq, "pre", stage="preliminary")
        _doc(ctx.iq, "exec")
        sql = "UPDATE doc_versions SET release_at = ?, evidence_url = ? WHERE doc_id = ?"
        ctx.iq.execute(sql, ("2026-12-01T12:00:00Z", "/pre-evidence", "pre"))
        ctx.iq.execute(sql, ("2026-12-09T12:00:00Z", "/exec-evidence", "exec"))
    if pre_existing:
        replacement = doc_versions.register_replacement((ctx.iq, ctx.host), _REPLACEMENT)
    pin = lineage.FrozenDocPin("pre", "acme", "bond", "current_basis", "claim-a")
    historical = pin._replace(role="historical_comparison")
    pins = (pin, historical, pin._replace(doc_id="exec"), pin._replace(instrument_id="other"), pin)
    sql = "INSERT INTO monitoring_publish_ops VALUES (?, 'receipt', '[]', ?, 0, 't', 't')"
    for note, basis in enumerate(pins, 1):
        _note(ctx, note, delivered=note != len(pins))
        with ctx.iq:
            ctx.iq.execute(sql, (note, _frozen(basis)))
    if not pre_existing:
        assert jobs.evaluate_executed_terms(ctx) == 0
        replacement = doc_versions.register_replacement((ctx.iq, ctx.host), _REPLACEMENT)
    target = replacement["replacement_id"]

    held = replace(ctx, chronology_sync=lambda _iq, _host, root, _now: root != 1)
    assert jobs.evaluate_executed_terms(held) == 0
    jobs.pause_job(ctx, "executed_terms")
    with write_transaction(ctx.iq):
        assert jobs.evaluate_executed_terms_in_tx(ctx.iq, ctx.host, root_id=1, now=_NOW) == 0
    jobs.resume_job(ctx, "executed_terms")
    if pre_existing:
        with write_transaction(ctx.iq):
            assert jobs.evaluate_executed_terms_in_tx(ctx.iq, ctx.host, root_id=1, now=_NOW) == 1
    else:
        assert jobs.evaluate_executed_terms(ctx, replacement_id=target) == 1
    [event] = _events(ctx)
    assert (event["scope_level"], event["instrument_id"]) == ("instrument", "bond")
    assert json.loads(event["evidence_json"]) == {
        "replacement_id": target,
        "preliminary_doc_id": "pre",
        "executed_doc_id": "exec",
        "bound_claim_id": "claim-a",
        "preliminary_url": "/pre-evidence",
        "executed_url": "/exec-evidence",
        "summary": "Final terms changed",
    }
    assert jobs.evaluate_executed_terms(ctx) == 0
    detail = ctx.iq.execute("SELECT detail_json FROM review_event_history").fetchone()[0]
    assert json.loads(detail) == {"prev_rev": 0, "new_rev": 1, "host_seq": 0}


def test_pause_retry_cap_and_rollback(case: Case) -> None:
    ctx = case.ctx
    _note(ctx, 1)
    for story in (1, 2, 3):
        _story(case.signal, story)
    assert jobs.run_signal_spread_scan(ctx, batch_limit=1) == 1
    [first] = _events(ctx)
    with ctx.iq:
        ctx.iq.execute("UPDATE review_events SET status = 'no_change'")
    jobs.pause_job(ctx, "signal_spread")
    [status] = jobs.job_status(ctx.iq)
    jobs.on_signal_updated(ctx)
    assert jobs.run_signal_spread_scan(ctx) == 0 and jobs.job_status(ctx.iq) == [status]
    jobs.resume_job(ctx, "signal_spread")

    sql = """CREATE TRIGGER stop_cursor BEFORE UPDATE OF cursor_json ON monitoring_jobs
             BEGIN SELECT RAISE(ABORT, 'https://secret.example/no-log'); END"""
    ctx.iq.execute(sql)
    for retries in range(1, 4):
        with pytest.raises(sqlite3.IntegrityError, match="secret"):
            jobs.run_signal_spread_scan(ctx)
        [row] = jobs.job_status(ctx.iq)
        assert row["cursor_json"] == status["cursor_json"]
        assert (row["retry_count"], row["last_error"]) == (retries, "IntegrityError")
    jobs.on_signal_updated(ctx)
    assert jobs.run_signal_spread_scan(ctx) == 0
    ctx.iq.execute("DROP TRIGGER stop_cursor")
    [retained] = _events(ctx)
    assert retained[0] == first[0] and retained["status"] == "no_change"
    assert ctx.iq.execute("SELECT count(*) FROM review_event_history").fetchone()[0] == 1
    jobs.resume_job(ctx, "signal_spread")
    assert sum(jobs.run_signal_spread_scan(ctx, batch_limit=1) for _ in range(4)) == 2
    [resumed] = jobs.job_status(ctx.iq)
    assert (resumed["retry_count"], resumed["last_error"], resumed["paused"]) == (0, None, 0)


def test_kill_switch_and_missing_schema(case: Case) -> None:
    ctx = case.ctx
    with ctx.host:
        sql = "INSERT INTO adm_settings VALUES (?, 'false', NULL, 't')"
        ctx.host.execute(sql, (lineage.WRITES_ENABLED_KEY,))
    runs = (
        jobs.run_signal_spread_scan,
        jobs.evaluate_executed_terms,
        lambda ctx: jobs.pause_job(ctx, "signal_spread"),
        lambda ctx: jobs.resume_job(ctx, "signal_spread"),
    )
    for run in runs:
        with pytest.raises(Refused) as refused:
            run(ctx)
        assert refused.value.status == 503 and str(refused.value) == "monitoring_writes_disabled"
    jobs.on_signal_updated(ctx)
    assert jobs.job_status(ctx.iq) == []
    with ctx.host:
        ctx.host.execute("DELETE FROM adm_settings")
    ctx.iq.execute("DROP TABLE monitoring_jobs")
    jobs.on_signal_updated(ctx)


def _delivered_root(ctx: jobs.MonitoringContext) -> None:
    """Supply the matching IQ operation and V3 receipt order used by the hosted scan."""
    _note(ctx, 1, delivered=False)
    edition = publication.Edition(*_read_edition(ctx.iq, 1))
    request = publication.Request.parse({"operation_id": "pub-1"}, edition.idea.rev)
    key = request.key(edition)
    policy = claims_policy.SHIPPED_V2.policy_digest
    candidate = publication._candidate(ctx.iq, edition, False)
    sheet = claims.Sheet(None, (edition.idea.title, candidate.text), candidate.saved, "")
    digest = claims.content_digest_v2(sheet, (), policy_digest=policy, signer_id=7)
    result = publication.Evaluation((), [], [], digest, [], "empty")
    content = publication._bound_digest(edition, candidate, result, (7,))
    with ctx.iq:
        notes._set_status(ctx.iq, 1, "published", _DELIVERED)
        ctx.iq.execute(
            """INSERT INTO pub_operations VALUES
               (?, 1, 7, 1, '[7]', 0, ?, ?, ?, '[]', '{}', '[]', 'receipt_recorded', ?, ?, ?)""",
            (key, policy, content, request.payload_digest(), _DELIVERED, _DELIVERED, _DELIVERED),
        )
    with ctx.host:
        receipt = notes.PublicationReceiptInput(*edition, _DELIVERED, 1, key)
        notes.record_publication_receipt(ctx.host, receipt)


def test_real_signal_pass_and_redacted_failure(
    case: Case, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ctx = case.ctx
    _delivered_root(ctx)
    _story(case.signal, 1)
    settings = Settings(ctx.signal_root, host_private_dir=case.accounts / "host")
    layout = Layout(ctx.signal_root)
    scheduler = SimpleNamespace(settings=settings, layout=layout, run_account_id=lambda _run: None)
    coverage = cast(CoverageService, SimpleNamespace(watchlist_store=None, watchlist_issuers=None))

    popen = Mock(side_effect=AssertionError("monitoring must run in-process"))
    monkeypatch.setattr(subprocess, "Popen", popen)
    with _hosted_signal({}, case.accounts, cast(Scheduler, scheduler), None, coverage) as host:
        assert host is not None and host.loop.on_pass is not None
        host.loop.on_pass()
        assert len(_events(ctx)) == 1
        detail = ctx.iq.execute("SELECT detail_json FROM review_event_history").fetchone()[0]
        assert json.loads(detail)["host_seq"] == 1
        assert case.signal.execute("SELECT count(*) FROM ai_usage").fetchone()[0] == 0

        scan = Mock(side_effect=AssertionError("SECRET-MONITORING-SENTINEL"))
        monkeypatch.setattr(jobs, "_scan", scan)
        for retries in range(1, 4):
            host.loop.on_pass()
            [row] = jobs.job_status(ctx.iq)
            assert (row["retry_count"], row["last_error"]) == (retries, "AssertionError")
        host.loop.on_pass()
        assert scan.call_count == 3
        assert "Monitoring on-pass hook: AssertionError" in caplog.text
        assert "SECRET-MONITORING-SENTINEL" not in caplog.text

        def fail(_ctx: jobs.MonitoringContext) -> Never:
            raise RuntimeError("https://secret.example/pass /private/sentinel")

        monkeypatch.setattr(jobs, "on_signal_updated", fail)
        host.loop.on_pass()
    popen.assert_not_called()
    assert "Monitoring on-pass hook: RuntimeError" in caplog.text
    assert "secret.example" not in caplog.text and "/private/sentinel" not in caplog.text
