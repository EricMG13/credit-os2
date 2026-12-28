"""Independent 40D comparisons at the IQ and host commit boundaries."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from unittest.mock import Mock

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _save
from test_iq_40d_docs_and_rights import _context, _draft, _stores
from test_iq_40d_monitoring_signal import _NOW, _PUBLISHED, _SOURCE, _story
from test_p2_14b1_notes_leading import _new_draft, _verdict

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import claims, doc_versions, edition_distribution, install, notes, thesis
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import publication_service as service
from deploy_workflow.iq import review_queue as queue
from deploy_workflow.iq.store import FILE
from deploy_workflow.signal import store
from deploy_workflow.storage_core import _open_sqlite, host_private
from react_frontend import admission
from react_frontend.routes_notes import _read_edition
from tools.backup_stores import backup, restore

pytest_plugins = ["test_iq_40d_docs_and_rights", "test_iq_40d_schema_lineage"]
_ORDER = """SELECT seq,note_id,kind,operation_id FROM note_lineage_order
            WHERE lineage_root_id=? ORDER BY seq"""
_REVIEWS = "SELECT status,current_note_id,event_rev FROM review_events ORDER BY idempotency_key"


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
        with pytest.raises(sqlite3.IntegrityError, match="^note publication is immutable$"):
            db.execute("DELETE FROM note_publications")
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, "original")]


@pytest.mark.parametrize("case", ["disabled", "withdrawal", "newer", "superseded"])
def test_legacy_successor_and_interrupted_withdrawal_order(dbs, iq_path, monkeypatch, case):
    iq, host = dbs
    _set_switch(host, case != "disabled")
    publish = partial(notes.publish, *dbs, verdict=_verdict(), actor_id=7, now=_NOW)
    first = _new_draft(iq)
    publish(first)
    second = _new_draft(iq, supersedes_id=first)
    order = [(1, first, "receipt", f"legacy:{first}")]
    if case == "newer":
        publish(second)
    if case in {"newer", "withdrawal"}:
        _withdraw(dbs, first, monkeypatch)
    if case == "superseded":
        host_path = iq_path.parent / "host" / host_private.HOST_PRIVATE_FILE

        def begin(db):
            if db is host:
                with install.connect(iq_path) as peer, closing(sqlite3.connect(host_path)) as sink:
                    third = _new_draft(peer, supersedes_id=second)
                    order.append((2, third, "receipt", f"legacy:{third}"))
                    notes.publish(peer, sink, third, verdict=_verdict(), actor_id=7, now=_NOW)
            return write_transaction(db)

        monkeypatch.setattr(notes, "write_transaction", begin)
        with pytest.raises(thesis.InvalidTransition, match="superseded"):
            publish(second)
        assert not notes.has_publication_receipt(host, second)
    elif case == "newer":
        third = _new_draft(iq, supersedes_id=second)
        sql = "SELECT status FROM research_notes ORDER BY idea_id"
        changes = iq.total_changes
        pytest.raises(notes.PublishRefused, publish, third)
        assert iq.total_changes == changes
        assert list(map(tuple, iq.execute(sql))) == [("withdrawn",), ("published",), ("draft",)]
    else:
        publish(second)
    if case == "withdrawal":
        order.append((2, first, "withdrawal", f"withdraw:{first}:{_PUBLISHED}"))
    if case != "superseded":
        order.append((len(order) + 1, second, "receipt", f"legacy:{second}"))
    assert host.execute(_ORDER, (first,)).fetchall() == order


@pytest.mark.parametrize("variant", ["ordinary", "eligible", "omitted"])
def test_document_pin_switch_and_frozen_projection(case, variant):
    wave, evidence = case
    path, request, pin = _draft(case)
    omitted = variant == "omitted"
    if omitted:
        claim = claims.Derived("median", "median", (), "id:acme", "leverage", ("FY26",), "x", "4.2")
        _save(wave, path, (claim,))
        pin = replace(pin, claim_id="median")
    publish = path + "/publish"
    code, error = (422, "unsupported_operation") if omitted else (503, "monitoring_writes_disabled")
    with _stores(wave) as stores:
        request["rev"] = doc_versions.pin_note_document(stores, evidence, pin)["rev"]
        _set_switch(stores[1], omitted)
        assert wave.post(publish, request, status=code)["error"] == error
        _set_switch(stores[1], True)
    wave.post(publish, request | {"eligible_rows_only": variant != "ordinary"})
    [(raw,)] = wave.rows("SELECT doc_pins_json FROM monitoring_publish_ops")
    kept = {
        "doc_id": pin.doc_id,
        "issuer_id": "acme",
        "instrument_id": "TRANCHE-A",
        "role": "current_basis",
        "claim_id": None,
    }
    assert json.loads(raw) == ([] if omitted else [kept])


@pytest.fixture
def handover(case):
    wave, evidence = case
    path, request = _create(wave, issuer_id="acme")
    root = wave.post(path + "/publish", request)["id"]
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
    events = [row[0] for row in wave.rows(sql, root)]
    path, request = _create(wave, supersedes_id=root, issuer_id="acme")
    return wave, evidence, root, int(path.rsplit("/", 1)[1]), path, request, events


@pytest.mark.parametrize(
    "variant", ["carry", "missing_seq", "revoked_before", "revoked_after", "no_change"]
)
def test_interrupted_receipt_projects_carried_events(handover, monkeypatch, variant):
    wave, evidence, root, note, path, request, (first, other) = handover
    assert not admission.has_library_db(evidence.layout)
    closed, revised = variant == "no_change", variant == "revoked_after"
    if (before := variant in {"no_change", "revoked_before"}) or revised:
        request["addressed_event_ids"] = [first]
    _interrupt_edition(wave, monkeypatch, path, request, before)
    if variant == "missing_seq":
        with _stores(wave) as (iq, host), write_transaction(iq):
            iq.execute("UPDATE review_event_history SET detail_json = '{}'")
            assert not service.reconcile_lineage_chronology(iq, host, root, _NOW)
        assert wave.rows(_REVIEWS) == [("open", root, 1)] * 2
        return
    if closed:
        with _stores(wave) as stores:
            access = _context(stores, evidence).attachments_authorized
            sync = service.reconcile_lineage_chronology
            ctx = queue.QueueContext(*stores, evidence, wave.root, access, wave.deps.clock, sync)
            data = queue.DispositionInput(root, first, "no_change", 1, "close", "No change.")
            queue.record_disposition(ctx, queue.Viewer(wave.owner.id, False), data)
    elif before or revised:
        with closing(store.open_db(wave.root)) as signal:
            store.set_source_policy(signal, 1, shared_excerpt_permitted=False)
    if before:
        _interrupt_edition(wave, monkeypatch, path, request, False)
    open_ro = partial(host_private.open_host_private, wave.host, read_only=True)
    with install.connect(wave.accounts / FILE, "ro") as iq, closing(open_ro()) as host:
        overlay = service.project_lineage_chronology(iq, host, root)
    for event, status in ((first, "revised" if revised else "open"), (other, "open")):
        edit, [row] = overlay[event]
        detail = json.loads(row["detail_json"])
        assert detail["host_seq"] == 2
        if closed and event == first:
            assert not edit and detail["outcome"] == "skipped_mismatch"
        else:
            assert (edit["status"], edit["current_note_id"], edit["event_rev"]) == (status, note, 2)
    if variant == "carry":
        legacy = request | {"audience": None, "eligible_only": False, "preview_digest": None}
        body = json.dumps(legacy, sort_keys=True, separators=(",", ":")).encode()
        sql = "SELECT payload_digest,projection_json,status FROM pub_operations WHERE note_id=?"
        assert wave.rows(sql, note) == [(sha256(body).hexdigest(), "{}", "committed_iq")]
        with _host(wave) as host:
            _set_switch(host, False)
            assert wave.post(path + "/publish", request)["replayed"]
            _set_switch(host, True)
    third, successor = _create(wave, issuer_id="acme", supersedes_id=note)
    latest = ("open", wave.post(third + "/publish", successor)["id"], 3)
    assert wave.post(path + "/publish", request)["replayed"]
    final = {"no_change": ("no_change", root, 2), "revoked_after": ("revised", note, 2)}
    assert wave.rows(_REVIEWS) == [final.get(variant, latest), latest]


@pytest.mark.parametrize("variant", ["current", "prior", "withheld"])
def test_withdrawal_handover(handover, monkeypatch, variant):
    wave, _, root, note, path, request, _ = handover
    withheld = variant == "withheld"
    _interrupt_edition(wave, monkeypatch, path, request, withheld)
    target = root if variant == "prior" else note
    with _stores(wave) as (iq, host):
        if withheld:
            with iq:
                sql = "UPDATE pub_operations SET status='delivery_withheld' WHERE note_id=?"
                iq.execute(sql, (note,))
            _withdraw((iq, host), target, monkeypatch)
        _withdraw((iq, host), target)
        assert notes._has_withdrawal_order(host, target)
        with write_transaction(iq):
            assert service.reconcile_lineage_chronology(iq, host, root, _NOW)
    expected = {"withheld": ("open", root, 1), "current": ("withdrawn", note, 3)}
    assert wave.rows(_REVIEWS) == [expected.get(variant, ("open", note, 2))] * 2


def _withdraw(stores, note, monkeypatch=None):
    def load():
        return service.Edition(*_read_edition(stores[0], note))

    request = edition_distribution.Withdrawal(load().note.owner_id, "Retired", None, _PUBLISHED)
    if monkeypatch is None:
        return edition_distribution.withdraw_edition(stores, request, load)
    with monkeypatch.context() as patch, pytest.raises(OSError, match="interrupted"):
        patch.setattr(service, "record_withdrawal_order", Mock(side_effect=OSError("interrupted")))
        edition_distribution.withdraw_edition(stores, request, load)


def _interrupt_edition(wave, monkeypatch, path, request, before):
    def fail_current(iq, key, status, stamp, update=service._set_operation_status):
        if key.rpartition(service._KEY_SEPARATOR)[2] == request["operation_id"]:
            raise OSError("interrupted")
        update(iq, key, status, stamp)

    with monkeypatch.context() as patch:
        seam = (notes, "_record_publication") if before else (service, "_set_operation_status")
        patch.setattr(*seam, Mock(side_effect=OSError("interrupted")) if before else fail_current)
        assert wave.post(path + "/publish", request, status=503)["error"] == "notes_unavailable"
