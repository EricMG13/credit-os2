"""Independent 40D comparisons at the IQ and host commit boundaries."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from unittest.mock import Mock

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _save
from test_iq_40d_docs_and_rights import _draft, _executed, _index, _stores
from test_iq_40d_monitoring_signal import _NOW, _PUBLISHED, _SOURCE, _story
from test_p2_14b1_notes_leading import _new_draft, _verdict

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import claims, doc_versions, edition_distribution, install, notes
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import publication_service as service
from deploy_workflow.iq.store import FILE
from deploy_workflow.signal import store
from deploy_workflow.storage_core import _open_sqlite, host_private
from react_frontend.routes_notes import _read_edition
from tools.backup_stores import backup, restore

pytest_plugins = ["test_iq_40d_docs_and_rights", "test_iq_40d_schema_lineage"]
_ORDER = """SELECT seq,note_id,kind,operation_id FROM note_lineage_order
            WHERE lineage_root_id=? ORDER BY seq"""


def _set_switch(host: sqlite3.Connection, enabled: bool) -> None:
    sql = "REPLACE INTO adm_settings VALUES (?, ?, 7, ?)"
    with host:
        host.execute(sql, ("iq_monitoring_writes_enabled", json.dumps(enabled), _PUBLISHED))


def test_v2_restore_upgrades_without_replacing_receipts(tmp_path):
    live = _make_nine(tmp_path / "live")
    path = live.files()[host_private.HOST_PRIVATE_FILE]
    path.unlink()
    ddl = host_private._DDL[: -len(host_private._V3)] + host_private._V2
    with closing(_open_sqlite(path, (2, ddl), host_private._V2_TABLES)) as v2, v2:
        path.chmod(0o600)
        v2.execute("INSERT INTO note_publications VALUES (41, 'original')")
    destination, target = tmp_path / "backup", _zones(tmp_path / "restore")
    backup(live.files(), destination)
    restore(destination, target.files())
    with closing(host_private.open_host_private(target.private_dir)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, "original")]
        assert db.execute(_ORDER, (41,)).fetchall() == []
        db.execute("INSERT INTO note_lineage_order VALUES (1,41,42,'receipt','p','[]','t')")
        for sql in (
            "DELETE FROM note_publications",
            "UPDATE note_lineage_order SET event_verdicts_json = '[true]'",
            "DELETE FROM note_lineage_order",
            "INSERT OR REPLACE INTO note_lineage_order VALUES (1,41,99,'receipt','wrong','[]','t')",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)


@pytest.mark.parametrize("case", ["disabled", "withdrawal", "newer"])
def test_legacy_successor_and_interrupted_withdrawal_order(dbs, case):
    iq, host = dbs
    _set_switch(host, case != "disabled")
    publish = partial(notes.publish, *dbs, verdict=_verdict(), actor_id=7, now=_NOW)
    first = _new_draft(iq)
    publish(first)
    second = _new_draft(iq, supersedes_id=first)
    order = [(1, first, "receipt", f"legacy:{first}")]
    if case != "disabled":
        if case == "newer":
            publish(second)
        edition = service.Edition(*_read_edition(iq, first))
        withdrawal = edition_distribution.Withdrawal(7, "Retired", None, _PUBLISHED)
        with write_transaction(iq):
            edition_distribution.record_withdrawal(iq, edition, withdrawal, lambda _: None)
    if case == "newer":
        with pytest.raises(notes.PublishRefused):
            publish(_new_draft(iq, supersedes_id=second))
    else:
        for _ in range(2 if case == "withdrawal" else 1):
            publish(second)
        if case == "withdrawal":
            order.append((2, first, "withdrawal", f"withdraw:{first}:{_PUBLISHED}"))
    order.append((len(order) + 1, second, "receipt", f"legacy:{second}"))
    assert host.execute(_ORDER, (first,)).fetchall() == order
    assert iq.execute("SELECT 1 FROM monitoring_publish_ops").fetchone() is None


@pytest.mark.parametrize("failure", ["iq", "host", "A", "B"])
def test_service_commit_failure_and_receipt_replay(wave, monkeypatch, failure):
    _activate(wave, monkeypatch)
    path, request = _create(wave, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    if failure in ("A", "B"):
        _interrupt_edition(wave, monkeypatch, path, request, failure == "A")
        assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
    else:
        _deny_commit(wave, monkeypatch, path, request, failure)
        state = "draft" if failure == "iq" else "published"
        assert wave.rows("SELECT status FROM research_notes") == [(state,)]
    with _host(wave) as host:
        rows = host.execute(_ORDER, (note,)).fetchall()
        assert len(list(host.execute("SELECT * FROM note_publications"))) == (failure == "B")
        _set_switch(host, failure != "B")
    for replayed in (failure != "iq", True):
        assert wave.post(path + "/publish", request)["replayed"] == replayed
    sql = "SELECT operation_id,published_at,payload_digest FROM pub_operations"
    [(key, stamp, digest)] = wave.rows(sql)
    legacy = request | {"audience": None, "eligible_only": False, "preview_digest": None}
    body = json.dumps(legacy, sort_keys=True, separators=(",", ":")).encode()
    assert digest == sha256(body).hexdigest()
    order = [(1, note, "receipt", key)]
    assert rows == (order if failure == "B" else [])
    with _host(wave) as host:
        assert host.execute(_ORDER, (note,)).fetchall() == order
        assert host.execute("SELECT * FROM note_publications").fetchall() == [(note, stamp)]


def _deny_commit(wave, monkeypatch, path, request, deny):
    observed, connections = [], []

    @contextmanager
    def probe(db):
        name = "host" if connections else "iq"
        connections.append(db)

        def authorize(action, arg, *_):
            if (action, arg) != (sqlite3.SQLITE_TRANSACTION, "COMMIT"):
                return sqlite3.SQLITE_OK
            iq, host = connections
            (status,) = iq.execute("SELECT status FROM research_notes").fetchone()
            observed.append((name, iq.in_transaction, host.in_transaction, status))
            return sqlite3.SQLITE_DENY if name == deny else sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        with write_transaction(db):
            yield

    with monkeypatch.context() as patch:
        patch.setattr(service, "write_transaction", probe)
        assert wave.post(path + "/publish", request, status=503)["error"] == "notes_unavailable"
    expected = [("iq", True, True, "published"), ("host", False, True, "published")]
    assert observed == (expected[:1] if deny == "iq" else expected)


@pytest.mark.parametrize("variant", ["ordinary", "eligible", "omitted"])
def test_document_pin_switch_and_frozen_projection(case, variant):
    wave, evidence = case
    path, request, pin = _draft(case)
    omitted = variant == "omitted"
    if omitted:
        claim = claims.Derived("median", "median", (), "id:acme", "leverage", ("FY26",), "x", "4.2")
        _save(wave, path, (claim,))
        pin = replace(pin, claim_id="median")
    with _stores(wave) as stores:
        request["rev"] = doc_versions.pin_note_document(stores, evidence, pin)["rev"]
        _set_switch(stores[1], omitted)
    publish = path + "/publish"
    request["eligible_rows_only"] = variant == "eligible"
    code, error = (422, "unsupported_operation") if omitted else (503, "monitoring_writes_disabled")
    assert wave.post(publish, request, status=code)["error"] == error
    assert not wave.rows("SELECT * FROM monitoring_publish_ops")
    if not omitted:
        path, ordinary = _create(wave)
        wave.post(path + "/publish", ordinary)
        assert wave.rows("SELECT projection_json FROM pub_operations") == [("{}",)]
        with _host(wave) as host:
            _set_switch(host, True)
    wave.post(publish, request | {"eligible_rows_only": variant != "ordinary"})
    [(raw,)] = wave.rows("SELECT doc_pins_json FROM monitoring_publish_ops")
    expected = dict(doc_id=pin.doc_id, issuer_id="acme", instrument_id="TRANCHE-A")
    kept = dict(expected, role="current_basis", claim_id=None)
    assert json.loads(raw) == ([] if omitted else [kept])
    assert wave.rows("SELECT claim_id FROM note_doc_pins") == [("median" if omitted else None,)]


def _open_reviews(wave, root: int) -> list[str]:
    with closing(store.open_db(wave.root)) as signal, signal:
        sql = """INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at,
                  ai_permitted,shared_excerpt_permitted,ai_epoch,excerpt_epoch)
                 VALUES (1,'Wire','vendor_email',?,'approved','owner',?,1,1,3,4)"""
        signal.execute(sql, (_SOURCE, _PUBLISHED))
        for story, price in enumerate((385, 400), 1):
            _story(signal, story, f"340 -> {price} bps", datetime.now(UTC).isoformat())
    with _stores(wave) as stores:
        context = jobs.MonitoringContext(*stores, wave.root, partial(datetime.now, UTC))
        assert jobs.run_signal_spread_scan(context) == 2
    sql = "SELECT event_id FROM review_events WHERE lineage_root_id=? ORDER BY idempotency_key"
    return [row[0] for row in wave.rows(sql, root)]


@pytest.mark.parametrize("variant", ["carry", "missing_seq", "revoked_before", "revoked_after"])
def test_interrupted_receipt_projects_carried_events(wave, monkeypatch, variant):
    _activate(wave, monkeypatch)
    root = _publish_root(wave)
    events = _open_reviews(wave, root)
    fields = "SELECT status,current_note_id,event_rev FROM review_events ORDER BY idempotency_key"
    second, request = _create(wave, supersedes_id=root, issuer_id="acme")
    note = int(second.rsplit("/", 1)[1])
    before, revised = variant == "revoked_before", variant == "revoked_after"
    if addressed := before or revised:
        request["addressed_event_ids"] = [events[0]]
    _interrupt_edition(wave, monkeypatch, second, request, before)
    if variant == "missing_seq":
        with _stores(wave) as (iq, host), write_transaction(iq):
            iq.execute("UPDATE review_event_history SET detail_json = '{}'")
            assert not service.reconcile_lineage_chronology(iq, host, root, _NOW)
        assert wave.rows(fields) == [("open", root, 1)] * 2
        return
    if addressed:
        with closing(store.open_db(wave.root)) as signal, signal:
            signal.execute("UPDATE sources SET shared_excerpt_permitted = 0")
        if before:
            _interrupt_edition(wave, monkeypatch, second, request, False)
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        if addressed:
            _assert_event_proof((iq, host), (events[0], root, note), revised)
        overlay = service.project_lineage_chronology(iq, host, root)
    for event, status in zip(events, ("revised" if revised else "open", "open"), strict=True):
        patch, history = overlay[event]
        assert (patch["status"], patch["current_note_id"], patch["event_rev"]) == (status, note, 2)
        assert [json.loads(row["detail_json"])["host_seq"] for row in history] == [2]
    assert wave.rows(fields) == [("open", root, 1)] * 2
    latest = ("open", _publish_root(wave, parent=note), 3)
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)] * 3
    assert wave.post(second + "/publish", request)["replayed"]
    assert wave.rows(fields) == [("revised", note, 2) if revised else latest, latest]


def _interrupt_edition(wave, monkeypatch, path, request, before):
    seam = (notes, "_record_publication") if before else (service, "_set_operation_status")
    with monkeypatch.context() as patch:
        patch.setattr(*seam, Mock(side_effect=OSError("interrupted publication")))
        assert wave.post(path + "/publish", request, status=503)["error"] == "notes_unavailable"


def _assert_event_proof(stores, ids, allowed):
    iq, host = stores
    eid, root, note = ids
    (raw,) = next(iq.execute("SELECT evidence_json FROM review_events WHERE event_id=?", (eid,)))
    proof = dict(event_id=eid, expected_rev=1, pin_digest=sha256(b"[]").hexdigest())
    proof["evidence_digest"] = sha256(raw.encode()).hexdigest()
    binding = dict(proof, origin_note_id=root, predecessor_id=root, trigger_kind="signal_spread")
    (bound,) = iq.execute("SELECT addressed_event_ids_json FROM monitoring_publish_ops").fetchone()
    assert json.loads(bound) == [dict(binding, authorized_at_preflight=True)]
    sql = "SELECT event_verdicts_json FROM note_lineage_order WHERE note_id=?"
    proof["authorized_at_receipt"] = allowed
    assert json.loads(host.execute(sql, (note,)).fetchone()[0]) == [proof]


def test_addressed_executed_terms_requires_bound_current_basis(case):
    wave, evidence = case
    root = _publish_root(wave)
    second, request = _create(wave, issuer_id="acme", supersedes_id=root)
    with _stores(wave) as stores:
        preliminary = _index(wave)
        event = dict(bound_claim_id="claim", summary="Final terms")
        for version in (preliminary, _executed(preliminary)):
            doc = doc_versions.register_version(stores, evidence, version)
            event[f"{version.stage}_doc_id"] = doc["doc_id"]
            event[f"{version.stage}_url"] = doc["evidence_url"]
        with stores[0]:
            scope = (root, root, root, "acme", "TRANCHE-A")
            jobs._insert(stores, "executed_terms:replacement", scope, event, _PUBLISHED)
    [(identity,)] = wave.rows("SELECT event_id FROM review_events")
    request["addressed_event_ids"] = [identity]
    assert wave.post(second + "/publish", request, status=422)["error"] == "executed_basis_required"
    assert not wave.rows("SELECT * FROM monitoring_publish_ops")


def _publish_root(wave, *, parent=None):
    path, request = _create(wave, issuer_id="acme", supersedes_id=parent)
    return wave.post(path + "/publish", request)["id"]
