"""Independent 40D comparisons at the IQ and host commit boundaries."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
import test_iq_40d_docs_and_rights as document_fixtures
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _interrupt, _save
from test_iq_40d_monitoring_signal import _NOW, _PUBLISHED, _SOURCE, _story
from test_p2_14b1_notes_leading import _new_draft, _verdict

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, doc_versions, edition_distribution, install, notes, thesis
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import publication_service as service
from deploy_workflow.iq.store import FILE
from deploy_workflow.signal import store
from deploy_workflow.storage_core import _open_sqlite, host_private
from react_frontend.admission import publication_evidence
from tools.backup_stores import backup, restore

pytest_plugins = ["test_iq_10b_e2e_controls", "test_iq_40d_schema_lineage"]
_ORDER = (
    "SELECT seq, note_id, kind, operation_id FROM note_lineage_order "
    "WHERE lineage_root_id = ? ORDER BY seq"
)


def _set_switch(host: sqlite3.Connection, enabled: bool) -> None:
    sql = "INSERT OR REPLACE INTO adm_settings VALUES ('iq_monitoring_writes_enabled', ?, 7, ?)"
    with host:
        host.execute(sql, (json.dumps(enabled), _PUBLISHED))


def test_v2_restore_upgrades_without_replacing_receipts(tmp_path: Path) -> None:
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
        sql = """INSERT INTO note_lineage_order
                 (lineage_root_id, note_id, kind, operation_id, recorded_at)
                 VALUES (41, 42, 'receipt', 'publish:42', 'later')"""
        db.execute(sql)
        for sql in (
            "DELETE FROM note_publications",
            "UPDATE note_lineage_order SET event_verdicts_json = '[true]'",
            "DELETE FROM note_lineage_order",
            """INSERT OR REPLACE INTO note_lineage_order
               (seq, lineage_root_id, note_id, kind, operation_id, recorded_at)
               VALUES (1, 41, 99, 'receipt', 'wrong', 'later')""",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(sql)


def _legacy(iq: sqlite3.Connection, host: sqlite3.Connection, note: int) -> None:
    notes.publish(iq, host, note, _verdict(), actor_id=7, now=_NOW)


def test_disabled_legacy_successor_has_common_order(dbs) -> None:
    iq, host = dbs
    _set_switch(host, False)
    first = _new_draft(iq)
    _legacy(iq, host, first)
    second = _new_draft(iq, supersedes_id=first)
    _legacy(iq, host, second)
    assert host.execute(_ORDER, (first,)).fetchall() == [
        (1, first, "receipt", f"legacy:{first}"),
        (2, second, "receipt", f"legacy:{second}"),
    ]
    assert iq.execute("SELECT * FROM monitoring_publish_ops").fetchall() == []


@pytest.mark.parametrize("newer", [False, True])
def test_iq_committed_withdrawal_orders_before_successor(dbs, newer: bool) -> None:
    iq, host = dbs
    first = _new_draft(iq)
    _legacy(iq, host, first)
    second = _new_draft(iq, supersedes_id=first)
    if newer:
        _legacy(iq, host, second)
    with write_transaction(iq):
        note, version = notes._note(iq, first), thesis.latest_version(iq, first)
        assert note and version
        edition = service.Edition(note, thesis.idea(iq, first), version)
        request = edition_distribution.Withdrawal(7, "Retired", None, _PUBLISHED)
        edition_distribution.record_withdrawal(iq, edition, request, lambda _: None)
    expected = [(1, first, "receipt", f"legacy:{first}")]
    if newer:
        with pytest.raises(notes.PublishRefused):
            _legacy(iq, host, _new_draft(iq, supersedes_id=second))
    else:
        _legacy(iq, host, second)
        _legacy(iq, host, second)
        expected.append((2, first, "withdrawal", f"withdraw:{first}:{_PUBLISHED}"))
    assert host.execute(_ORDER, (first,)).fetchall() == [
        *expected, (2 if newer else 3, second, "receipt", f"legacy:{second}")
    ]


def _check_service_commit_failure(wave, monkeypatch, deny: str) -> None:
    _activate(wave, monkeypatch)
    path, request = _create(wave)
    note = int(path.rsplit("/", 1)[1])
    observed, connections = [], {}

    @contextmanager
    def probe(db):
        name = "iq" if not connections else "host"
        connections[name] = db

        def authorize(action, argument, *_):
            if action == sqlite3.SQLITE_TRANSACTION and argument == "COMMIT":
                iq, host = connections["iq"], connections["host"]
                status = iq.execute("SELECT status FROM research_notes").fetchone()[0]
                observed.append((name, iq.in_transaction, host.in_transaction, status))
                if name == deny:
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        with write_transaction(db):
            yield

    with monkeypatch.context() as patch:
        patch.setattr(service, "write_transaction", probe)
        assert wave.post(path + "/publish", request, status=503)["error"] == "notes_unavailable"
    expected = [("iq", True, True, "published")]
    if deny == "host":
        expected.append(("host", False, True, "published"))
    assert observed == expected
    with _host(wave) as host:
        assert list(host.execute(_ORDER, (note,))) == []
        assert list(host.execute("SELECT * FROM note_publications")) == []
    state = "draft" if deny == "iq" else "published"
    assert wave.rows("SELECT status FROM research_notes") == [(state,)]
    assert wave.post(path + "/publish", request)["replayed"] == (deny == "host")


def test_host_write_lock_spans_iq_commit(wave, monkeypatch) -> None:
    _check_service_commit_failure(wave, monkeypatch, "host")


def test_iq_rollback_leaves_no_host_receipt(wave, monkeypatch) -> None:
    _check_service_commit_failure(wave, monkeypatch, "iq")


@pytest.mark.parametrize("window", ["A", "B"])
def test_service_receipt_replay_records_common_order_once(wave, monkeypatch, window) -> None:
    _activate(wave, monkeypatch)
    path, request = _create(wave, issuer_id="acme")
    _interrupt(wave, monkeypatch, path, request, window=window)
    note = int(path.rsplit("/", 1)[1])
    sql = "SELECT operation_id, published_at, payload_digest FROM pub_operations"
    [(operation, stamp, digest)] = wave.rows(sql)
    legacy = request | {"audience": None, "eligible_only": False, "preview_digest": None}
    frozen = json.dumps(legacy, sort_keys=True, separators=(",", ":")).encode()
    assert digest == hashlib.sha256(frozen).hexdigest()
    with _host(wave) as host:
        assert host.execute(_ORDER, (note,)).fetchall() == (
            [(1, note, "receipt", operation)] if window == "B" else []
        )
        if window == "B":
            _set_switch(host, False)
    for _ in range(2):
        assert wave.post(path + "/publish", request)["replayed"] is True
    with _host(wave) as host:
        assert host.execute(_ORDER, (note,)).fetchall() == [(1, note, "receipt", operation)]
        assert host.execute("SELECT * FROM note_publications").fetchall() == [(note, stamp)]


@pytest.mark.parametrize("eligible_only", [False, True])
def test_document_pin_switch_preserves_ordinary_publication(
    wave, monkeypatch, eligible_only: bool
) -> None:
    _activate(wave, monkeypatch)
    outside = (wave.accounts, wave.root, wave.host)
    evidence = publication_evidence(Layout(wave.root), None, outside)
    path, request, pin = document_fixtures._draft((wave, evidence))
    with document_fixtures._stores(wave) as stores:
        rev = doc_versions.pin_note_document(stores, evidence, pin)["rev"]
        _set_switch(stores[1], False)
    request |= {"rev": rev, "eligible_rows_only": eligible_only}
    assert wave.post(path + "/publish", request, status=503) == {
        "error": "monitoring_writes_disabled"
    }
    assert wave.rows("SELECT * FROM monitoring_publish_ops") == []
    ordinary_path, ordinary_request = _create(wave)
    wave.post(ordinary_path + "/publish", ordinary_request)
    assert wave.rows("SELECT projection_json FROM pub_operations") == [("{}",)]
    with _host(wave) as host:
        _set_switch(host, True)
    wave.post(path + "/publish", request)
    [(raw,)] = wave.rows("SELECT doc_pins_json FROM monitoring_publish_ops")
    assert json.loads(raw) == [
        {
            "doc_id": pin.doc_id,
            "issuer_id": "acme",
            "instrument_id": "TRANCHE-A",
            "role": "current_basis",
            "claim_id": None,
        },
    ]


def test_eligible_only_drops_pin_bound_to_omitted_claim(wave, monkeypatch) -> None:
    _activate(wave, monkeypatch)
    evidence = publication_evidence(Layout(wave.root), None, (wave.accounts, wave.root, wave.host))
    path, request, pin = document_fixtures._draft((wave, evidence))
    claim = claims.Derived("median", "median", (), "id:acme", "leverage", ("FY26",), "x", "4.2")
    _save(wave, path, (claim,))
    with document_fixtures._stores(wave) as stores:
        bound = replace(pin, claim_id="median")
        request["rev"] = doc_versions.pin_note_document(stores, evidence, bound)["rev"]
    assert wave.post(path + "/publish", request, status=422)["error"] == "unsupported_operation"
    assert wave.rows("SELECT * FROM monitoring_publish_ops") == []
    wave.post(path + "/publish", request | {"eligible_rows_only": True})
    assert wave.rows("SELECT doc_pins_json FROM monitoring_publish_ops") == [("[]",)]
    assert wave.rows("SELECT claim_id FROM note_doc_pins") == [("median",)]


def _open_reviews(wave, root: int) -> tuple[str, str]:
    with closing(store.open_db(wave.root)) as signal, signal:
        sql = """INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at,
                  ai_permitted,shared_excerpt_permitted,ai_epoch,excerpt_epoch)
                 VALUES (1,'Wire','vendor_email',?,'approved','owner',?,1,1,3,4)"""
        signal.execute(sql, (_SOURCE, _PUBLISHED))
        for story, summary in ((1, "340 -> 385 bps"), (2, "340 -> 400 bps")):
            _story(signal, story, summary, datetime.now(UTC).isoformat())
    with document_fixtures._stores(wave) as (iq, host):
        context = jobs.MonitoringContext(iq, host, wave.root, lambda: datetime.now(UTC))
        assert jobs.run_signal_spread_scan(context) == 2
    [(first,), (second,)] = wave.rows(
        "SELECT event_id FROM review_events WHERE lineage_root_id = ? "
        "ORDER BY json_extract(evidence_json, '$.story_id')", root,
    )
    return first, second


@pytest.mark.parametrize("missing_seq", [False, True])
def test_interrupted_receipt_projects_carried_events(wave, monkeypatch, missing_seq: bool) -> None:
    _activate(wave, monkeypatch)
    first, initial = _create(wave, issuer_id="acme")
    root = int(first.rsplit("/", 1)[1])
    wave.post(first + "/publish", initial)
    events = _open_reviews(wave, root)
    fields = "SELECT status, current_note_id, event_rev FROM review_events"
    second, request = _create(wave, supersedes_id=root, issuer_id="acme")
    note = int(second.rsplit("/", 1)[1])

    def interrupt(*_):
        raise OSError("interrupted publication")

    with monkeypatch.context() as patch:
        patch.setattr(service, "_set_operation_status", interrupt)
        wave.post(second + "/publish", request, status=503)
    if missing_seq:
        with document_fixtures._stores(wave) as (iq, host), write_transaction(iq):
            iq.execute("UPDATE review_event_history SET detail_json = '{}'")
            assert service.reconcile_lineage_chronology(iq, host, root, _NOW) is False
        assert wave.rows(fields) == [("open", root, 1)] * 2
        return
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        overlay = service.project_lineage_chronology(iq, host, root)
        for event in events:
            patch, history = overlay[event]
            assert (patch["current_note_id"], patch["event_rev"]) == (note, 2)
            assert [json.loads(row["detail_json"])["host_seq"] for row in history] == [2]
    assert wave.rows(fields) == [("open", root, 1)] * 2
    third, following = _create(wave, supersedes_id=note, issuer_id="acme")
    wave.post(third + "/publish", following)
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)] * 3
    assert wave.post(second + "/publish", request)["replayed"]
    newest = int(third.rsplit("/", 1)[1])
    assert wave.rows(fields) == [("open", newest, 3)] * 2


@pytest.mark.parametrize("allowed", [False, True])
def test_projection_uses_frozen_receipt_verdict(dbs, iq_path: Path, allowed: bool) -> None:
    iq, host = dbs
    first = _new_draft(iq)
    _legacy(iq, host, first)
    second = _new_draft(iq, supersedes_id=first)
    note, version = notes._note(iq, second), thesis.latest_version(iq, second)
    assert note and version
    with write_transaction(iq):
        scope = (first, first, first, "xp", None)
        for change in ("45", "60"):
            key = f"signal_spread:{change}"
            jobs._insert((iq, host), key, scope, {"summary": change}, _PUBLISHED)
        sql = "SELECT event_id, evidence_json FROM review_events ORDER BY idempotency_key"
        event, raw = iq.execute(sql).fetchone()
        digest = hashlib.sha256(raw.encode()).hexdigest()
        verdict = dict(event_id=event, expected_rev=1, evidence_digest=digest,
                       pin_digest=hashlib.sha256(b"[]").hexdigest())
        binding = verdict | dict(origin_note_id=first, predecessor_id=first,
                                 trigger_kind="signal_spread", authorized_at_preflight=True)
        sql = "INSERT INTO monitoring_publish_ops VALUES (?, 'receipt', ?, '[]', 0, ?, ?)"
        iq.execute(sql, (second, json.dumps([binding]), _PUBLISHED, _PUBLISHED))
        notes._supersede(iq, note, _PUBLISHED)
        notes._set_status(iq, second, "published", _PUBLISHED)
    receipt = notes.PublicationReceiptInput(
        note, thesis.idea(iq, second), version, _PUBLISHED, first, "receipt",
        json.dumps([verdict | {"authorized_at_receipt": allowed}]),
    )
    with write_transaction(host):
        notes.record_publication_receipt(host, receipt)
    with install.connect(iq_path, "ro") as reader:
        overlay = service.project_lineage_chronology(reader, host, first)
    assert sorted(patch["status"] for patch, _ in overlay.values()) == [
        "open", "revised" if allowed else "open"
    ]
