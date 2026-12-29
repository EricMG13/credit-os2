"""Frozen 40D review rights, history isolation and disposition checks."""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple
from unittest.mock import Mock

import pytest
import test_iq_40d_docs_and_rights as documents
from test_iq_10b_e2e_controls import Wave
from test_iq_40d_monitoring_signal import _MOVE, _NOW, _PUBLISHED, _SOURCE, _note, _story
from test_iq_40d_schema_lineage import _frozen

from deploy_workflow.accounts import entitlements
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import doc_versions, feeds, install
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import monitoring_lineage as lineage
from deploy_workflow.iq import review_queue as queue
from deploy_workflow.signal import store
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto
from react_frontend.admission import publication_evidence

pytest_plugins = ["test_iq_10b_e2e_controls", "test_iq_40d_schema_lineage"]
_OWNER = queue.Viewer(7, False)
_READER = queue.Viewer(8, False)
_ADMIN = queue.Viewer(9, True)
_FALLBACK = "No external live market feeds configured — use What changed for manual comparison."


class Case(NamedTuple):
    ctx: queue.QueueContext
    signal: sqlite3.Connection
    jobs: jobs.MonitoringContext
    wave: Wave


def _deliver(case: Case, note: int, *, parent: int | None = None, audience: str = "[8,9]") -> None:
    _note(case.jobs, note, parent=parent)
    sql = """INSERT INTO pub_operations VALUES
             (?, ?, 7, 1, ?, 0, 'policy', 'content', 'payload', '[]', '{}', '[]',
              'receipt_recorded', ?, ?, ?)"""
    with case.ctx.iq:
        receipt = "SELECT published_at FROM note_publications WHERE note_id = ?"
        published = case.ctx.host.execute(receipt, (note,)).fetchone()[0]
        case.ctx.iq.execute(sql, (f"pub-{note}", note, audience, published, _PUBLISHED, _PUBLISHED))


@pytest.fixture
def case(wave: Wave, dbs: tuple[sqlite3.Connection, sqlite3.Connection]) -> Iterator[Case]:
    iq, host = dbs
    evidence = publication_evidence(Layout(wave.root), None, (wave.root,))
    access = documents._context(dbs, evidence).attachments_authorized
    ctx = queue.QueueContext(iq, host, evidence, wave.root, access, lambda: _NOW)
    sql = """INSERT INTO sources
             (id, name, kind, url, state, proposed_by, created_at, ai_permitted,
              shared_excerpt_permitted, ai_epoch, excerpt_epoch)
             VALUES (1, 'Wire', 'vendor_email', ?, 'approved', 'owner', ?, 1, 1, 3, 4)"""
    with closing(store.open_db(wave.root)) as signal:
        with signal:
            signal.execute(sql, (_SOURCE, _PUBLISHED))
        result = Case(ctx, signal, jobs.MonitoringContext(iq, host, wave.root, ctx.now), wave)
        _deliver(result, 1)
        yield result


def _capture(case: Case, story: int = 1, *, published: str = _PUBLISHED) -> queue.DispositionInput:
    _story(case.signal, story, published=published)
    assert jobs.run_signal_spread_scan(case.jobs) == 1
    sql = "SELECT event_id FROM review_events WHERE evidence_json ->> 'story_id' = ?"
    event = case.ctx.iq.execute(sql, (story,)).fetchone()[0]
    return queue.DispositionInput(1, event, "no_change", 1, "ack", "  Retain the thesis.  ")


def _active(ctx: queue.QueueContext, viewer: queue.Viewer = _READER) -> list[dict[str, Any]]:
    result = queue.list_review_queue(ctx, viewer)
    assert result["openCount"] == result["total"] == len(result["items"])
    assert set(result) == {"openCount", "total", "items", "feedsAllowlistEmpty"}
    return result["items"]


def _damage(case: Case, sql: str, parameters: tuple[object, ...] = ()) -> None:
    with case.ctx.iq:
        case.ctx.iq.execute(sql, parameters)


def test_note_reviews_without_issuer_scope(case: Case) -> None:
    _damage(case, "UPDATE thesis_versions SET issuers = '[]' WHERE idea_id = 1 AND n = 2")
    result = queue.list_note_reviews(case.ctx, 1, _READER)
    assert result["openCount"] == 0 and "reviewStateToken" not in result
    assert result["openItems"] == result["historyItems"] == []


_SIGNAL_FAULTS = (
    "regrant vendor_without_excerpt non_vendor_excerpt url unlinked summary summary_control "
    "store_id empty malformed non_native missing_digest missing corrupt"
)


@pytest.mark.parametrize("fault", _SIGNAL_FAULTS.split())
def test_frozen_signal_disclosure(case: Case, fault: str) -> None:
    if fault == "non_vendor_excerpt":
        with case.signal:
            case.signal.execute("UPDATE sources SET kind = 'news'")
    data = _capture(case)
    assert _active(case.ctx)[0]["evidence"] == {
        "storyId": 1,
        "publishedAt": _PUBLISHED,
        "observationDate": "2026-12-08",
        "beforeBps": "340",
        "afterBps": "385",
        "deltaBps": "45",
        "sourceRef": "Signal",
        "summary": "Spread moved from 340 to 385 bps.",
    }
    untouched = [_capture(case, 2).event_id] if fault == "summary_control" else []
    if fault in ("regrant", "vendor_without_excerpt", "non_vendor_excerpt"):
        if fault == "vendor_without_excerpt":
            _change_evidence(case, "$.carried_sources[0].used_excerpt", "false")
            assert len(_active(case.ctx)) == 1
        if fault == "regrant":
            store.set_source_policy(case.signal, 1, ai_permitted=False)
            store.set_source_policy(case.signal, 1, ai_permitted=True)
        store.set_source_policy(case.signal, 1, shared_excerpt_permitted=False)
        with case.signal:
            case.signal.execute("UPDATE stories SET summary = ?", (_MOVE,))
            case.signal.execute("INSERT OR IGNORE INTO issuer_stories SELECT id, 1 FROM issuers")
        assert _active(case.ctx) == []
        if fault != "non_vendor_excerpt":
            store.set_source_policy(case.signal, 1, shared_excerpt_permitted=True)
    elif fault in ("missing", "corrupt"):
        _signal_outage(case, corrupt=fault == "corrupt")
    elif fault in ("empty", "malformed", "non_native", "missing_digest"):
        _bad_evidence(case, fault)
    else:
        _change_signal(case, fault.removesuffix("_control"))
    assert [item["eventId"] for item in _active(case.ctx)] == untouched
    assert ("reviewStateToken" in queue.list_note_reviews(case.ctx, 1, _READER)) == bool(untouched)
    sql = "SELECT event_rev FROM review_events WHERE event_id = ?"
    assert case.ctx.iq.execute(sql, (data.event_id,)).fetchone()[0] == 1


def _bad_evidence(case: Case, fault: str) -> None:
    if fault == "missing_digest":
        sql = "UPDATE review_events SET evidence_json = json_remove(evidence_json, ?)"
        _damage(case, sql, ("$.story_digest_v1",))
    else:
        path, value = {
            "empty": ("$.carried_sources", "[]"),
            "malformed": ("$.carried_sources", "[null]"),
            "non_native": ("$.carried_sources[0].used_excerpt", "1"),
        }[fault]
        _change_evidence(case, path, value)


def _change_evidence(case: Case, path: str, value: str) -> None:
    sql = "UPDATE review_events SET evidence_json = json_set(evidence_json, ?, json(?))"
    _damage(case, sql, (path, value))


def _change_signal(case: Case, fault: str) -> None:
    with case.signal:
        if fault == "url":
            case.signal.execute("UPDATE sources SET url = 'https://changed.example'")
        elif fault == "unlinked":
            case.signal.execute("DELETE FROM issuer_stories")
        elif fault == "summary":
            sql = "UPDATE stories SET summary = replace(summary, '385', '360') WHERE id = 1"
            case.signal.execute(sql)
        else:
            store.set_meta(case.signal, "store_id", "0123456789abcdef")


def _signal_outage(case: Case, *, corrupt: bool = False) -> None:
    case.signal.close()
    path = case.ctx.signal_root / "signal" / "signal.db"
    path.unlink()
    if corrupt:
        path.write_text("Unreadable Signal fixture")


def test_read_only_overlay(case: Case, iq_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    opening = Mock(wraps=queue.open_signal_ro)
    monkeypatch.setattr(queue, "open_signal_ro", opening)
    first, second = _capture(case), _capture(case, 2)
    _deliver(case, 2, parent=1)
    history = {"note_id": 2, "from_status": "open", "to_status": "revised"}
    revised = {"status": "revised", "current_note_id": 2, "disposition_note_id": 2}
    overlay: queue.ProjectedOverlay = {
        first.event_id: (revised, [history | {"recorded_at": _PUBLISHED}]),
        second.event_id: ({"current_note_id": 2}, ()),
    }
    with install.connect(iq_path, "ro") as iq:
        rights = documents._context((iq, case.ctx.host), case.ctx.evidence)
        ctx = replace(case.ctx, iq=iq, attachments_authorized=rights.attachments_authorized)
        note = queue.list_note_reviews(ctx, 2, _READER, projected_overlay=overlay)
        active = queue.list_review_queue(ctx, _READER, offset=1, projected_overlay=overlay)
        assert active["items"] == [] and active["openCount"] == active["total"] == 1
        assert [item["eventId"] for item in note["openItems"]] == [second.event_id]
        revised = note["historyItems"][0]
        assert revised["eventId"] == first.event_id and revised["history"][-1]["noteId"] == 2
        assert note["manualFallback"] == _FALLBACK
        assert note["feedsAllowlistEmpty"] and feeds.LIVE_FEEDS == frozenset()
        raw = json.dumps(note)
        protected = ("carried_sources", "carriedSources", "story_digest_v1", "storyDigestV1")
        assert all(secret not in raw for secret in (*protected, _SOURCE, "https://item.example"))
    sql = "SELECT sum(event_rev), max(current_note_id) FROM review_events"
    assert tuple(case.ctx.iq.execute(sql).fetchone()) == (2, 1)
    assert opening.call_count == 2


def _refuse(case: Case, data: queue.DispositionInput, status: int, err: str, viewer=_OWNER) -> None:
    with documents._refuses(status, err):
        queue.record_disposition(case.ctx, viewer, data)


def test_competing_dispositions_serialize_at_revision_one(case: Case, iq_path: Path) -> None:
    winner = _capture(case)
    loser = replace(winner, operation_id="competing", reason="Different conclusion.")
    receipts: list[dict[str, Any]] = []
    folder = iq_path.parent / "host"
    with install.connect(iq_path) as iq, closing(open_host_private(folder)) as host:
        access = documents._context((iq, host), case.ctx.evidence).attachments_authorized
        peer = replace(case.ctx, iq=iq, host=host, attachments_authorized=access)
        for ctx in (case.ctx, peer):
            [item] = _active(ctx, _OWNER)
            assert (item["eventId"], item["eventRev"]) == (winner.event_id, 1)

        def commit_peer(sql: str) -> None:
            # The trace fires just before SQLite reserves the loser's writer slot.
            if sql == "BEGIN IMMEDIATE":
                receipts.append(queue.record_disposition(peer, _OWNER, winner))

        case.ctx.iq.set_trace_callback(commit_peer)
        try:
            _refuse(case, loser, 409, "already_resolved")
        finally:
            case.ctx.iq.set_trace_callback(None)
    [receipt] = receipts
    assert not receipt["replayed"]
    assert (receipt["event"]["status"], receipt["event"]["eventRev"]) == ("no_change", 2)
    assert queue.record_disposition(case.ctx, _OWNER, winner) == receipt | {"replayed": True}
    sql = "SELECT operation_id, result_rev FROM review_disposition_ops"
    assert list(map(tuple, case.ctx.iq.execute(sql))) == [("ack", 2)]
    sql = """SELECT from_status, to_status, detail_json ->> 'new_rev'
             FROM review_event_history ORDER BY id"""
    history = list(map(tuple, case.ctx.iq.execute(sql)))
    assert history == [(None, "open", 1), ("open", "no_change", 2)]


def test_disposition_order_replay_and_receipt_sequence(case: Case) -> None:
    _deliver(case, 2, parent=1)
    data = replace(_capture(case, published="2026-12-12T10:00:00Z"), note_id=2)
    _deliver(case, 99)
    sql = """INSERT INTO note_lineage_order
             (seq, lineage_root_id, note_id, kind, operation_id, recorded_at)
             SELECT ?, ?, note_id, 'receipt', ?, published_at FROM note_publications
             WHERE note_id = ?"""
    with case.ctx.host:
        orders = [(4, 1, "pub-1", 1), (9, 99, "pub-99", 99), (5, 1, "pub-2", 2)]
        case.ctx.host.executemany(sql, orders)
    _refuse(case, replace(data, reason=" "), 422, "reason_required")
    _refuse(case, replace(data, expected_event_rev=2), 409, "revision_conflict")
    _refuse(case, data, 403, "forbidden", _READER)
    receipt = queue.record_disposition(case.ctx, _OWNER, data)
    assert not receipt["replayed"]
    assert receipt["event"]["status"] == "no_change"
    assert receipt["event"]["dispositionReason"] == "Retain the thesis."
    assert receipt["event"]["eventRev"] == 2
    sql = "SELECT detail_json FROM review_event_history WHERE from_status = 'open'"
    assert json.loads(case.ctx.iq.execute(sql).fetchone()[0]) == {
        "prev_rev": 1,
        "new_rev": 2,
        "host_seq": 5,
    }
    _deliver(case, 3, parent=2)
    replay = replace(data, expected_event_rev=99, reason="Retain the thesis.")
    assert queue.record_disposition(case.ctx, _OWNER, replay) == receipt | {"replayed": True}
    _refuse(case, replace(data, reason="Different"), 409, "operation_conflict")
    _damage(case, "UPDATE review_events SET current_note_id = 3")
    _refuse(case, replace(data, note_id=3, operation_id="new"), 409, "already_resolved")


@pytest.mark.parametrize(
    ("outage", "status", "code"), [(False, 404, "not_found"), (True, 503, "signal_unavailable")]
)
def test_replay_requires_live_signal(case: Case, outage: bool, status: int, code: str) -> None:
    data = _capture(case)
    queue.record_disposition(case.ctx, _OWNER, data)
    if outage:
        _signal_outage(case)
    else:
        store.set_source_policy(case.signal, 1, ai_permitted=False)
    _refuse(case, data, status, code)
    assert case.ctx.iq.execute("SELECT count(*) FROM review_disposition_ops").fetchone()[0] == 1


def test_superseded_fresh_action_and_unresolved_hold(case: Case) -> None:
    data = _capture(case)
    _deliver(case, 2, parent=1)
    _damage(case, "UPDATE review_events SET current_note_id = 2, event_rev = 2")
    for revision in (1, 2):
        _refuse(case, replace(data, expected_event_rev=revision), 409, "revision_conflict")

    def hold(iq: sqlite3.Connection, host: sqlite3.Connection, root: int, now: object) -> bool:
        assert iq.in_transaction and host is case.ctx.host and root == 1 and now == _NOW
        iq.execute("UPDATE review_events SET event_rev = 3")
        return False

    action = replace(data, note_id=2, expected_event_rev=2)
    with documents._refuses(409, "lineage_reconciliation_required"):
        queue.record_disposition(replace(case.ctx, chronology_sync=hold), _OWNER, action)
    row = case.ctx.iq.execute("SELECT status, event_rev FROM review_events").fetchone()
    assert tuple(row) == ("open", 2)
    assert case.ctx.iq.execute("SELECT count(*) FROM review_event_history").fetchone()[0] == 1
    assert case.ctx.iq.execute("SELECT count(*) FROM review_disposition_ops").fetchone()[0] == 0
    with case.ctx.host:
        sql = "INSERT INTO adm_settings VALUES (?, 'false', NULL, ?)"
        case.ctx.host.execute(sql, (lineage.WRITES_ENABLED_KEY, _PUBLISHED))
    _refuse(case, action, 503, "monitoring_writes_disabled")
    assert _active(case.ctx)[0]["eventRev"] == 2


def test_role_flags_history_isolation_and_full_token(case: Case) -> None:
    data = _capture(case)
    flags = ("canNoChange", "canMarkRevised", "canRevise")
    assert tuple(_active(case.ctx)[0][key] for key in flags) == (False, False, False)
    assert tuple(_active(case.ctx, _ADMIN)[0][key] for key in flags) == (True, False, False)
    _refuse(case, replace(data, disposition="revised"), 403, "author_confirmation_required", _ADMIN)
    _deliver(case, 2, parent=1)
    _damage(case, "UPDATE review_events SET current_note_id = 2, event_rev = 2")
    request = replace(
        data, note_id=2, expected_event_rev=2, disposition="revised", successor_note_id=2
    )
    assert queue.record_disposition(case.ctx, _OWNER, request)["event"]["dispositionNoteId"] == 2
    before = queue.list_note_reviews(case.ctx, 1, _READER)
    _damage(case, "UPDATE pub_operations SET audience_json = '[9]' WHERE note_id = 2")
    with documents._refuses(404, "not_found"):
        queue.list_note_reviews(case.ctx, 2, _READER)
    assert _active(case.ctx) == []
    after = queue.list_note_reviews(case.ctx, 1, _READER)
    assert before["openCount"] == after["openCount"] == 0
    assert len(before["historyItems"]) == len(after["historyItems"]) == 1
    item = after["historyItems"][0]
    assert item["currentNoteId"] is item["dispositionNoteId"] is None
    assert [row["noteId"] for row in item["history"]] == [1]
    token = after.pop("reviewStateToken")
    expected = json.dumps(after, sort_keys=True, separators=(",", ":"))
    assert before["reviewStateToken"] != token
    assert token == hashlib.sha256(expected.encode()).hexdigest()[:16]
    hidden = _capture(case, 2, published="2026-12-12T09:01:00Z")
    assert [item["eventId"] for item in _active(case.ctx, _ADMIN)] == [hidden.event_id]
    _refuse(case, hidden, 404, "not_found", _READER)


def _terms(case: Case, *, private: bool = False) -> tuple[str, str]:
    ctx = case.ctx
    if private:
        with ctx.host:
            for viewer in (_OWNER, _READER):
                grant = DealEntitlementDto("acme", viewer.actor_id, "private_read", 7, _PUBLISHED)
                entitlements.grant_entitlement(ctx.host, grant)
    pre = replace(documents._index(case.wave, private=private), actor_id=_OWNER.actor_id)
    dbs = (ctx.iq, ctx.host)
    first = doc_versions.register_version(dbs, ctx.evidence, pre)["doc_id"]
    final = doc_versions.register_version(dbs, ctx.evidence, documents._executed(pre))["doc_id"]
    record = doc_versions.ReplacementInput(first, final, "Executed changes", 7, _NOW)
    doc_versions.register_replacement(dbs, record)
    pin = lineage.FrozenDocPin(first, "acme", "TRANCHE-A", "current_basis", "claim")
    sql = "INSERT INTO monitoring_publish_ops VALUES (1,'op','[]',?,1,?,?)"
    _damage(case, sql, (_frozen(pin), _PUBLISHED, _PUBLISHED))
    assert jobs.evaluate_executed_terms(case.jobs) == 1
    return first, final


@pytest.mark.parametrize("fault", ["grant", "preliminary", "executed", "signal_outage"])
def test_independent_term_rights(case: Case, fault: str, caplog: pytest.LogCaptureFixture) -> None:
    _capture(case)
    _terms(case, private=fault == "grant")
    _deliver(case, 2, parent=1)
    _damage(case, "UPDATE review_events SET current_note_id = 2, event_rev = 2")
    assert len(_active(case.ctx)) == 2
    if fault == "signal_outage":
        sql = "UPDATE review_events SET opened_at = '2026-12-14' WHERE scope_level = 'issuer'"
        _damage(case, sql)
        _signal_outage(case, corrupt=True)
        page = queue.list_review_queue(case.ctx, _READER, limit=1)
        assert page["openCount"] == page["total"] == 1
        items = page["items"]
        assert [item["triggerKind"] for item in items] == ["executed_terms"]
        evidence = items[0]["evidence"]
        assert evidence["preliminaryUrl"].endswith("/file-0")
        assert evidence["executedUrl"].endswith("/file-1")
        assert "Monitoring Signal verification" in caplog.text
        assert all(secret not in caplog.text for secret in (_SOURCE, "https://item.example"))
    else:
        if fault == "grant":
            with case.ctx.host:
                entitlements.revoke_entitlement(case.ctx.host, "acme", _READER.actor_id)
        else:
            sql = "UPDATE doc_versions SET run_digest = ? WHERE stage = ?"
            _damage(case, sql, ("0" * 64, fault))
        assert [item["triggerKind"] for item in _active(case.ctx)] == ["signal_spread"]


def test_revised_executed_basis_must_match_claim(case: Case) -> None:
    _, final = _terms(case)
    event = _active(case.ctx)[0]["eventId"]
    _deliver(case, 2, parent=1)
    _damage(case, "UPDATE review_events SET current_note_id = 2, event_rev = 2")
    action = queue.DispositionInput(2, event, "revised", 2, "revised", successor_note_id=2)
    pin = lineage.FrozenDocPin(final, "acme", "TRANCHE-A", "historical_comparison", "claim")
    sql = "INSERT INTO monitoring_publish_ops VALUES (2,'op','[]',?,1,?,?)"
    _damage(case, sql, (_frozen(pin), _PUBLISHED, _PUBLISHED))
    for invalid in (pin, pin._replace(role="current_basis", claim_id="other")):
        sql = "UPDATE monitoring_publish_ops SET doc_pins_json = ? WHERE note_id = 2"
        _damage(case, sql, (_frozen(invalid),))
        _refuse(case, action, 422, "executed_basis_required")
    _damage(case, sql, (_frozen(pin._replace(role="current_basis")),))
    assert queue.record_disposition(case.ctx, _OWNER, action)["event"]["status"] == "revised"
