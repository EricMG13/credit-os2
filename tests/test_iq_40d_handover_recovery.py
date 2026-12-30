"""Independent 40D comparisons at the IQ and host commit boundaries."""

import json
import shutil
import sqlite3
from contextlib import closing, nullcontext
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest
import test_iq_40d_docs_and_rights as documents
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _zones
from test_iq_10b_e2e_controls import Wave
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _deal, _other_id, _save
from test_iq_40b_distribution_and_lineage import _deliver, _get, _revoke
from test_iq_40d_docs_and_rights import _context, _draft, _stores
from test_iq_40d_monitoring_signal import _NOW, _PUBLISHED, _SOURCE, _story
from test_p2_14b1_notes_leading import _new_draft, _verdict

from deploy_workflow import update_library
from deploy_workflow.accounts import store as accounts
from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.credit_os import library_store
from deploy_workflow.credit_os.store import visual_catalogue
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, doc_versions, edition_distribution, install, notes, thesis
from deploy_workflow.iq import monitoring_job as jobs
from deploy_workflow.iq import publication_service as service
from deploy_workflow.iq import review_queue as queue
from deploy_workflow.iq.evidence_resolver import EvidenceConfig
from deploy_workflow.iq.store import FILE
from deploy_workflow.signal import store
from deploy_workflow.storage_core import _open_sqlite, host_private, reconciler
from deploy_workflow.storage_core.external_authority import Authority
from react_frontend import admission, routes_notes
from react_frontend.routes_notes import _read_edition
from tools.backup_stores import backup, restore

pytest_plugins = ["test_iq_40d_docs_and_rights", "test_iq_40d_schema_lineage"]
_ORDER = """SELECT seq,note_id,kind,operation_id FROM note_lineage_order
            WHERE lineage_root_id=? ORDER BY seq"""
_REVIEWS = "SELECT status,current_note_id,event_rev FROM review_events ORDER BY idempotency_key"
_MARKERS = "SELECT key, value FROM schema_meta WHERE key GLOB 'v2_receipt:*' ORDER BY key"
type _Handover = tuple[Wave, EvidenceConfig, int, int, str, dict[str, Any], list[str]]


def _set_switch(host: sqlite3.Connection, enabled: bool) -> None:
    sql = "REPLACE INTO adm_settings VALUES (?, ?, 7, ?)"
    with host:
        host.execute(sql, ("iq_monitoring_writes_enabled", json.dumps(enabled), _PUBLISHED))


def _queue_context(
    stores: doc_versions.Stores, wave: Wave, evidence: EvidenceConfig
) -> queue.QueueContext:
    access = _context(stores, evidence).attachments_authorized
    sync = service.reconcile_lineage_chronology
    return queue.QueueContext(*stores, evidence, wave.root, access, wave.deps.clock, sync)


def _v2_host(path: Path, receipts: list[tuple[int, str]]) -> None:
    path.unlink(missing_ok=True)
    ddl = host_private._V1 + host_private._V2
    with closing(_open_sqlite(path, (2, ddl), host_private._V2_TABLES)) as v2, v2:
        path.chmod(0o600)
        v2.executemany("INSERT INTO note_publications VALUES (?, ?)", receipts)


def test_v2_restore_upgrades_without_replacing_receipts(tmp_path: Path) -> None:
    live = _make_nine(tmp_path / "live")
    _v2_host(live.files()[host_private.HOST_PRIVATE_FILE], [(41, "original")])
    destination, target = tmp_path / "backup", _zones(tmp_path / "restore")
    backup(live.files(), destination)
    restore(destination, target.files())
    with closing(host_private.open_host_private(target.private_dir)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, "original")]
        with pytest.raises(sqlite3.IntegrityError, match="^note publication is immutable$"):
            db.execute("DELETE FROM note_publications")
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, "original")]


@pytest.mark.parametrize("upgrade", [False, True])
def test_v2_receipt_markers_are_migration_only(tmp_path: Path, upgrade: bool) -> None:
    folder = tmp_path / "host"
    if upgrade:
        folder.mkdir(mode=0o700)
        _v2_host(folder / host_private.HOST_PRIVATE_FILE, [(41, "original")])
    expected = [("v2_receipt:41", "original")] if upgrade else []
    message = "^v2 receipt marker is migration-only$"
    with closing(host_private.open_host_private(folder)) as host, host:
        triggers = host.execute("SELECT name FROM sqlite_schema WHERE type='trigger'")
        assert {name for (name,) in triggers} == (
            host_private._TRIGGERS
            | host_private._V3_TRIGGERS
            | host_private._V4_TRIGGERS
            | host_private._V5_TRIGGERS
            | host_private._V6_TRIGGERS
        )
        assert host.execute(_MARKERS).fetchall() == expected
        host.execute("INSERT INTO note_publications VALUES (42, 'later')")
        host.execute("INSERT INTO schema_meta VALUES ('ordinary', 'later')")
        for sql in (
            "INSERT INTO schema_meta VALUES ('v2_receipt:42', 'later')",
            "UPDATE schema_meta SET key='v2_receipt:42' WHERE key='ordinary'",
        ):
            with pytest.raises(sqlite3.IntegrityError, match=message):
                host.execute(sql)
        if upgrade:
            with pytest.raises(sqlite3.IntegrityError, match=message):
                host.execute("UPDATE schema_meta SET value='forged' WHERE key='v2_receipt:41'")
            with pytest.raises(sqlite3.IntegrityError, match=message):
                host.execute("UPDATE schema_meta SET key='renamed' WHERE key='v2_receipt:41'")
        assert host.execute(_MARKERS).fetchall() == expected
    with closing(host_private.open_host_private(folder, read_only=True)) as host:
        assert host.execute(_MARKERS).fetchall() == expected


def test_v2_legacy_withdrawal_precedes_first_v3_publication(
    dbs: doc_versions.Stores, tmp_path: Path
) -> None:
    iq, original = dbs
    root = _new_draft(iq)
    notes.publish(iq, original, root, verdict=_verdict(), actor_id=7, now=_NOW)
    notes.withdraw(iq, root, actor_id=7, now=_NOW)
    successor = _new_draft(iq, supersedes_id=root)
    folder = tmp_path / "legacy"
    folder.mkdir(mode=0o700)
    _v2_host(folder / host_private.HOST_PRIVATE_FILE, [(root, _NOW.isoformat())])
    with closing(host_private.open_host_private(folder)) as host:
        with write_transaction(iq):
            assert service.repair_withdrawal_order(iq, host, root, check_only=True)
        assert not host.execute(_ORDER, (root,)).fetchall()
        notes.publish(iq, host, successor, verdict=_verdict(), actor_id=7, now=_NOW)
        assert host.execute(_ORDER, (root,)).fetchall() == [
            (1, root, "receipt", f"legacy:{root}"),
            (2, root, "withdrawal", f"withdraw:{root}:{_NOW.isoformat()}"),
            (3, successor, "receipt", f"legacy:{successor}"),
        ]
        with write_transaction(iq):
            assert service.reconcile_lineage_chronology(iq, host, root, _NOW)


@pytest.mark.parametrize("nested", [False, True])
def test_projection_error_rolls_back_v2_backfill(
    dbs: doc_versions.Stores, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, nested: bool
) -> None:
    iq, original = dbs
    root = _new_draft(iq)
    notes.publish(iq, original, root, verdict=_verdict(), actor_id=7, now=_NOW)
    folder = tmp_path / "legacy"
    folder.mkdir(mode=0o700)
    stamp = _NOW.isoformat()
    _v2_host(folder / host_private.HOST_PRIVATE_FILE, [(root, stamp)])

    def fail_projection(*_args: object) -> None:
        assert host.execute(_ORDER, (root,)).fetchall() == [(1, root, "receipt", f"legacy:{root}")]
        assert host.execute(_MARKERS).fetchall() == []
        raise sqlite3.OperationalError("boom")

    monkeypatch.setattr(service, "_project", fail_projection)
    with closing(host_private.open_host_private(folder)) as host, write_transaction(iq):
        with write_transaction(host) if nested else nullcontext():
            with pytest.raises(sqlite3.OperationalError, match="^boom$"):
                service.reconcile_lineage_chronology(iq, host, root, _NOW)
            assert host.in_transaction == nested
            if nested:
                with pytest.raises(sqlite3.OperationalError, match="no such savepoint"):
                    host.execute("RELEASE v2_reconcile")
        assert host.execute("SELECT * FROM note_lineage_order").fetchall() == []
        assert host.execute(_MARKERS).fetchall() == [(f"v2_receipt:{root}", stamp)]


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


@pytest.mark.parametrize("prior", ["superseded", "withdrawn", "with_audit", "with_order"])
def test_external_withdrawal_preserves_receipted_lineage(
    dbs: tuple[sqlite3.Connection, sqlite3.Connection], iq_path: Path, prior: str
) -> None:
    iq, host = dbs
    _set_switch(host, True)
    publish = partial(notes.publish, iq, host, verdict=_verdict(), actor_id=7, now=_NOW)
    root = _new_draft(iq)
    publish(root)
    tip = _new_draft(iq, supersedes_id=root)
    publish(tip)
    receipts = host.execute("SELECT * FROM note_publications ORDER BY note_id").fetchall()
    assert [note for note, _ in receipts] == [root, tip]
    now = _NOW + timedelta(days=1)
    stamp = (now if prior == "superseded" else now - timedelta(hours=1)).isoformat()
    if prior == "with_audit":
        with write_transaction(iq):
            edition_distribution.record_withdrawal(
                iq,
                service.Edition(*_read_edition(iq, root)),
                edition_distribution.Withdrawal(8, "Recorded earlier", None, stamp),
                viewer=None,
            )
    elif prior != "superseded":
        with write_transaction(iq):
            notes._set_status(iq, root, "withdrawn", stamp)
    if prior == "with_order":
        with host:
            service.record_withdrawal_order(host, root, root, stamp)
    authority = Authority("restore", 1, now, frozenset(), withdrawn_notes=frozenset({str(root)}))
    for _ in range(2):
        with host:
            reconciler._reconcile_restore(host, authority, files={iq_path.name: iq_path})
    assert host.execute(_ORDER, (root,)).fetchall() == [
        (1, root, "receipt", f"legacy:{root}"),
        (2, tip, "receipt", f"legacy:{tip}"),
        (3, root, "withdrawal", f"withdraw:{root}:{stamp}"),
    ]
    assert host.execute("SELECT * FROM note_publications ORDER BY note_id").fetchall() == receipts
    reason = "Recorded earlier" if prior == "with_audit" else "Withdrawn by external authority."
    actor_id = 8 if prior == "with_audit" else 0
    assert list(map(tuple, iq.execute("SELECT * FROM pub_withdrawals"))) == [
        (root, actor_id, reason, None, stamp)
    ]
    owner = accounts.Account(
        7, "owner", "Analyst", "analyst@example.test", None, None, "analyst", _NOW, False
    )
    status, body = routes_notes.handle_note_get(owner, root, stores=routes_notes.NoteStores(*dbs))
    assert status == 200
    assert body["withdrawal"] == {
        "actorId": 8 if prior == "with_audit" else None,
        "reason": reason,
        "successorNoteId": None,
        "withdrawnAt": stamp,
    }
    assert service.project_lineage_chronology(iq, host, root) == {}
    with write_transaction(iq):
        assert service.reconcile_lineage_chronology(iq, host, root, now)
    assert _read_edition(iq, tip)[0].status == "published"


def test_external_withdrawal_preserves_pending_v2_backfill(
    dbs: tuple[sqlite3.Connection, sqlite3.Connection], iq_path: Path, tmp_path: Path
) -> None:
    iq, host = dbs
    publish = partial(notes.publish, iq, host, verdict=_verdict(), actor_id=7, now=_NOW)
    root = _new_draft(iq)
    publish(root)
    tip = _new_draft(iq, supersedes_id=root)
    publish(tip)
    receipts = host.execute("SELECT * FROM note_publications ORDER BY note_id").fetchall()
    folder = tmp_path / "v2-host"
    folder.mkdir(mode=0o700)
    _v2_host(folder / host_private.HOST_PRIVATE_FILE, receipts)
    now = _NOW + timedelta(days=1)
    authority = Authority("restore", 1, now, frozenset(), withdrawn_notes=frozenset({str(root)}))
    with closing(host_private.open_host_private(folder)) as migrated:
        _set_switch(migrated, True)
        with migrated:
            reconciler._reconcile_restore(migrated, authority, files={iq_path.name: iq_path})
        assert migrated.execute(_ORDER, (root,)).fetchall() == []
        assert len(migrated.execute(_MARKERS).fetchall()) == 2
        with write_transaction(iq):
            assert service.reconcile_lineage_chronology(iq, migrated, root, now)
        assert migrated.execute(_ORDER, (root,)).fetchall() == [
            (1, root, "receipt", f"legacy:{root}"),
            (2, tip, "receipt", f"legacy:{tip}"),
            (3, root, "withdrawal", f"withdraw:{root}:{now.isoformat()}"),
        ]
        assert migrated.execute(_MARKERS).fetchall() == []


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


def _spread_stories(wave: Wave) -> None:
    with closing(store.open_db(wave.root)) as signal, signal:
        sql = """INSERT INTO sources (id,name,kind,url,state,proposed_by,created_at,
                  ai_permitted,shared_excerpt_permitted,ai_epoch,excerpt_epoch)
                 VALUES (1,'Wire','vendor_email',?,'approved','owner',?,1,1,3,4)"""
        signal.execute(sql, (_SOURCE, _PUBLISHED))
        for story, price in enumerate((385, 400), 1):
            _story(signal, story, f"340 -> {price} bps", datetime.now(UTC).isoformat())


def _backup_wave(wave: Wave, tmp_path: Path, *, v2: bool = False) -> None:
    wave.stack.close()
    files = _make_nine(tmp_path / "auxiliary").files()
    files["accounts.db"] = wave.accounts / "accounts.db"
    files["iq.db"] = wave.accounts / FILE
    files["signal.db"] = wave.root / "signal" / "signal.db"
    if v2:
        with _host(wave) as host:
            sql = "SELECT note_id, published_at FROM note_publications"
            receipts = host.execute(sql).fetchall()
        _v2_host(files["host_private.db"], receipts)
    else:
        files["host_private.db"] = wave.host / host_private.HOST_PRIVATE_FILE
        files["library.db"] = Layout(wave.root).engine / "library" / "library.db"
    backup(files, tmp_path / "backup")


def _restore_wave(wave: Wave, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> EvidenceConfig:
    target = _zones(tmp_path / "restored")
    authority = json.loads(wave.authority.read_text()) | {"reconciliation_complete": True}
    wave.authority.write_text(json.dumps(authority))
    restore(tmp_path / "backup", target.files(), authority_path=wave.authority)
    # The sealed source files live outside the nine SQLite stores.
    runs = Layout(wave.root).runs
    layout = Layout(target.root)
    if runs.is_dir() and any(runs.iterdir()):
        shutil.copytree(runs, layout.runs)
        # As in iq_seed, keep startup from rebuilding a sealed fixture without workflow.json.
        # The run fingerprint includes file identities, so compute it after copying.
        meta = update_library._build_digests(update_library._method_inputs(), visual_catalogue())
        meta["runs_digest"] = update_library._runs_digest(layout.engine)
        with closing(library_store.open_db(layout.engine / "library")) as db:
            library_store.upsert_runs_atomic(db, upserts=[], remove_folders=[], meta_updates=meta)
    wave.root, wave.accounts, wave.host = target.root, target.accounts_dir, target.private_dir
    _activate(wave, monkeypatch)
    outside = (wave.accounts, wave.root, wave.host)
    return admission.publication_evidence(layout, None, outside)


def _monitoring_rows(wave: Wave) -> dict[str, list[tuple[Any, ...]]]:
    queries = (
        "SELECT * FROM doc_versions ORDER BY doc_id",
        "SELECT * FROM doc_version_aliases ORDER BY alias_ref",
        "SELECT * FROM doc_replacements ORDER BY replacement_id",
        "SELECT * FROM note_doc_pins ORDER BY note_id, doc_id",
        "SELECT * FROM note_doc_pin_ops ORDER BY note_id, actor_id, operation_id",
        "SELECT * FROM review_events ORDER BY event_id",
        "SELECT * FROM review_event_history ORDER BY id",
        "SELECT * FROM review_disposition_ops ORDER BY event_id, actor_id, operation_id",
        "SELECT * FROM monitoring_jobs ORDER BY job_name",
        "SELECT * FROM monitoring_publish_ops ORDER BY note_id",
    )
    rows = {sql: wave.rows(sql) for sql in queries}
    with _host(wave) as host:
        rows["host"] = host.execute("SELECT * FROM note_lineage_order ORDER BY seq").fetchall()
    assert all(rows.values())
    return rows


def _register_pair(
    stores: doc_versions.Stores, evidence: EvidenceConfig, pre: doc_versions.VersionInput
) -> doc_versions.ReplacementInput:
    first = doc_versions.register_version(stores, evidence, pre)["doc_id"]
    final = doc_versions.register_version(stores, evidence, documents._executed(pre))["doc_id"]
    return doc_versions.ReplacementInput(first, final, "Executed terms", pre.actor_id, pre.now)


def _monitored_edition(
    case: documents.Case, reader: int
) -> tuple[doc_versions.PinInput, doc_versions.VersionInput, doc_versions.ReplacementInput]:
    wave, evidence = case
    owner = wave.owner.id
    _deal(wave, owner)
    _deal(wave, reader)
    path, request = _create(wave, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    pre = documents._index(wave, private=True)
    with _stores(wave) as stores:
        pair = _register_pair(stores, evidence, pre)
        spare = _register_pair(stores, evidence, replace(pre, instrument_id="TRANCHE-B"))
        doc = pair.preliminary_doc_id
        alias = doc_versions.AliasInput("prelim", doc, pre.doc_sha256, owner, _NOW)
        doc_versions.register_alias(stores, alias)
        pin = doc_versions.PinInput(note, doc, "current_basis", request["rev"], "pin", owner, _NOW)
        rev = doc_versions.pin_note_document(stores, evidence, pin)["rev"]
    request |= {"rev": rev, "intended_audience": [owner, reader]}
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    _spread_stories(wave)
    with _stores(wave) as stores:
        doc_versions.register_replacement(stores, pair)
        jobs_ctx = jobs.MonitoringContext(*stores, wave.root, wave.deps.clock)
        assert jobs.evaluate_executed_terms(jobs_ctx) == 1
        assert jobs.run_signal_spread_scan(jobs_ctx) == 2
        ctx = _queue_context(stores, wave, evidence)
        sql = "SELECT event_id FROM review_events WHERE evidence_json ->> 'story_id' = 1"
        event = stores[0].execute(sql).fetchone()[0]
        close = queue.DispositionInput(note, event, "no_change", 1, "keep", "Still supported.")
        queue.record_disposition(ctx, queue.Viewer(owner, False), close)
        assert queue.list_review_queue(ctx, queue.Viewer(reader, False))["openCount"] == 2
    return pin, pre, spare


def _check_restored_rights(case: documents.Case, note: int, reader: int) -> str:
    wave, evidence = case
    path = f"/notes/{note}"
    assert _get(wave, path, token=wave.other, status=404) == {"error": "not_found"}
    assert _get(wave, path)["id"] == note
    owner, revoked = queue.Viewer(wave.owner.id, False), queue.Viewer(reader, False)
    with _stores(wave) as stores:
        ctx = _queue_context(stores, wave, evidence)
        with documents._refuses(404, "not_found"):
            queue.list_note_reviews(ctx, note, revoked)
        result = queue.list_review_queue(ctx, revoked)
        assert result["openCount"] == result["total"] == 0 and result["items"] == []
        before = queue.list_note_reviews(ctx, note, owner)
        assert before["openCount"] == 2 and len(before["historyItems"]) == 1
        [spread] = [e for e in before["openItems"] if e["triggerKind"] == "signal_spread"]
        return str(spread["eventId"])


def _check_source_revocation(case: documents.Case, note: int) -> None:
    wave, evidence = case
    owner = queue.Viewer(wave.owner.id, False)
    with _stores(wave) as stores:
        ctx = _queue_context(stores, wave, evidence)
        with closing(store.open_db(wave.root)) as signal:
            store.set_source_policy(signal, 1, shared_excerpt_permitted=False)
        after = queue.list_note_reviews(ctx, note, owner)
        assert after["openCount"] == 1 and after["historyItems"] == []
        [item] = after["openItems"]
        assert item["triggerKind"] == "executed_terms"
        assert queue.list_review_queue(ctx, owner)["openCount"] == 1


def _check_suspension(
    case: documents.Case,
    pin: doc_versions.PinInput,
    pre: doc_versions.VersionInput,
    spare: doc_versions.ReplacementInput,
    event: str,
) -> None:
    wave, evidence = case
    linked, request = _create(wave, issuer_id="acme", supersedes_id=pin.note_id)
    path, plain = _create(wave, issuer_id="beta")
    draft = int(path.rsplit("/", 1)[1])
    successor = int(linked.rsplit("/", 1)[1])
    fresh = replace(pin, note_id=successor, expected_rev=request["rev"], operation_id="new-pin")
    reason = queue.DispositionInput(pin.note_id, event, "no_change", 1, "hold", "Retain.")
    owner = queue.Viewer(wave.owner.id, False)
    alias = doc_versions.AliasInput("new", pin.doc_id, pre.doc_sha256, owner.actor_id, _NOW)
    original = _monitoring_rows(wave)
    with _stores(wave) as stores:
        _set_switch(stores[1], False)
        ctx = _queue_context(stores, wave, evidence)
        scan = jobs.MonitoringContext(*stores, wave.root, wave.deps.clock)
        version = replace(pre, instrument_id="TRANCHE-C")
        for action in (
            partial(doc_versions.register_version, stores, evidence, version),
            partial(doc_versions.register_alias, stores, alias),
            partial(doc_versions.register_replacement, stores, spare),
            partial(doc_versions.pin_note_document, stores, evidence, fresh),
            partial(queue.record_disposition, ctx, owner, reason),
            partial(jobs.run_signal_spread_scan, scan),
            partial(jobs.evaluate_executed_terms, scan),
        ):
            with documents._refuses(503, "monitoring_writes_disabled"):
                action()
        assert queue.list_review_queue(ctx, owner)["openCount"] == 2
        assert len(jobs.job_status(stores[0])) == 2
    body = request | {"addressed_event_ids": [event]}
    response = wave.post(linked + "/publish", body, status=503)
    assert response == {"error": "monitoring_writes_disabled"}
    assert wave.post(path + "/publish", plain)["publicationStatus"] == "published"
    [delivery] = _deliver(wave, path, "ordinary", _other_id(wave))["deliveries"]
    assert delivery["status"] == "delivered" and _get(wave, path, token=wave.other)["id"] == draft
    retained = _monitoring_rows(wave)
    # Ordinary publication adds exactly one host receipt and no monitoring writes.
    assert retained["host"].pop()[2:4] == (draft, "receipt")
    assert retained == original


def test_ae8_restored_monitoring_revocation_and_suspension(
    case: documents.Case, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wave, _ = case
    reader = _other_id(wave)
    pin, pre, spare = _monitored_edition(case, reader)
    assert _get(wave, f"/notes/{pin.note_id}", token=wave.other)["id"] == pin.note_id
    original = _monitoring_rows(wave)
    _backup_wave(wave, tmp_path)
    _revoke(wave, reader, "acme")
    restored = (wave, _restore_wave(wave, tmp_path, monkeypatch))
    assert _monitoring_rows(wave) == original
    event = _check_restored_rights(restored, pin.note_id, reader)
    _check_suspension(restored, pin, pre, spare, event)
    _check_source_revocation(restored, pin.note_id)


@pytest.mark.parametrize("withdrawn", [False, True])
def test_v2_restored_lineage_remains_monitored_and_publishable(
    case: documents.Case, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, withdrawn: bool
) -> None:
    wave, _ = case
    first, request = _create(wave, issuer_id="acme")
    root = wave.post(first + "/publish", request)["id"]
    second, request = _create(wave, issuer_id="acme", supersedes_id=root)
    tip = wave.post(second + "/publish", request)["id"]
    if withdrawn:
        body = {"rev": _get(wave, first)["rev"], "reason": "Replaced", "successor_note_id": tip}
        wave.post(first + "/withdraw", body)
    sql = """SELECT note_id, operation_id, published_at FROM pub_operations
             ORDER BY published_at, note_id"""
    expected = wave.rows(sql)
    _spread_stories(wave)
    _backup_wave(wave, tmp_path, v2=True)
    _restore_wave(wave, tmp_path, monkeypatch)
    read_host = host_private.open_host_private(wave.host, read_only=True)
    with closing(read_host) as host, install.connect(wave.accounts / FILE, "ro") as iq:
        assert service.project_lineage_chronology(iq, host, root) == {}
        assert iq.total_changes == host.total_changes == 0
    with _stores(wave) as (iq, host):
        assert host.execute("PRAGMA user_version").fetchone() == (6,)
        assert not host.execute(_ORDER, (root,)).fetchall()
        sync = service.reconcile_lineage_chronology
        ctx = jobs.MonitoringContext(iq, host, wave.root, wave.deps.clock, sync)
        assert jobs.run_signal_spread_scan(ctx) == 2
        with write_transaction(iq):
            assert sync(iq, host, root, _NOW)
        sql = """SELECT note_id, operation_id, recorded_at FROM note_lineage_order
                 WHERE kind='receipt' ORDER BY seq"""
        assert host.execute(sql).fetchall() == expected
        sql = "SELECT key FROM schema_meta WHERE key GLOB 'v2_receipt:*'"
        assert not host.execute(sql).fetchall()
        orders = host.execute(_ORDER, (root,)).fetchall()
        retired = [n for _, n, kind, _ in orders if kind == "withdrawal"]
        assert retired == ([root] if withdrawn else [])
    assert wave.rows(_REVIEWS) == [("open", tip, 1)] * 2
    event = wave.rows("SELECT event_id FROM review_events ORDER BY idempotency_key")[0][0]
    third, request = _create(wave, issuer_id="acme", supersedes_id=tip)
    result = wave.post(third + "/publish", request | {"addressed_event_ids": [event]})
    assert result["publicationStatus"] == "published"
    assert wave.rows(_REVIEWS) == [("revised", result["id"], 2), ("open", result["id"], 2)]


@pytest.fixture
def handover(case: documents.Case) -> _Handover:
    wave, evidence = case
    path, request = _create(wave, issuer_id="acme")
    root = wave.post(path + "/publish", request)["id"]
    _spread_stories(wave)
    with _stores(wave) as stores:
        context = jobs.MonitoringContext(*stores, wave.root, partial(datetime.now, UTC))
        assert jobs.run_signal_spread_scan(context) == 2
    sql = "SELECT event_id FROM review_events WHERE lineage_root_id=? ORDER BY idempotency_key"
    events = [row[0] for row in wave.rows(sql, root)]
    path, request = _create(wave, supersedes_id=root, issuer_id="acme")
    return wave, evidence, root, int(path.rsplit("/", 1)[1]), path, request, events


@pytest.mark.parametrize("nested", [False, True])
def test_invalid_history_preserves_pending_v2_backfill(
    handover: _Handover, tmp_path: Path, nested: bool
) -> None:
    wave, _, root, _, _, _, _ = handover
    with closing(host_private.open_host_private(wave.host, read_only=True)) as current:
        [(note, stamp)] = current.execute("SELECT note_id, published_at FROM note_publications")
    assert note == root
    folder = tmp_path / "legacy"
    folder.mkdir(mode=0o700)
    _v2_host(folder / host_private.HOST_PRIVATE_FILE, [(root, stamp)])
    with (
        closing(host_private.open_host_private(folder)) as host,
        install.connect(wave.accounts / FILE) as iq,
        write_transaction(iq),
    ):
        markers = [(f"v2_receipt:{root}", stamp)]
        assert host.execute(_MARKERS).fetchall() == markers
        iq.execute("SAVEPOINT damage")
        sql = "UPDATE review_event_history SET detail_json=json_remove(detail_json, '$.host_seq')"
        damaged = iq.execute(sql)
        assert damaged.rowcount == 2
        before = install.table_digests(iq)
        with write_transaction(host) if nested else nullcontext():
            assert not service.reconcile_lineage_chronology(iq, host, root, _NOW)
            assert host.in_transaction == nested
        assert host.execute("SELECT * FROM note_lineage_order").fetchall() == []
        assert host.execute(_MARKERS).fetchall() == markers
        assert install.table_digests(iq) == before
        iq.execute("ROLLBACK TO damage")
        iq.execute("RELEASE damage")
        assert service.reconcile_lineage_chronology(iq, host, root, _NOW)
        assert host.execute(_MARKERS).fetchall() == []
        sql = "SELECT seq, note_id, kind FROM note_lineage_order"
        assert host.execute(sql).fetchall() == [(1, root, "receipt")]


@pytest.mark.parametrize("damage", ["order", "operation", "superseded_receipt"])
def test_unproven_v3_receipt_is_not_backfilled(handover: _Handover, damage: str) -> None:
    wave, _, root, _, path, request, events = handover
    if damage == "superseded_receipt":
        tip = wave.post(path + "/publish", request)["id"]
        path, request = _create(wave, issuer_id="acme", supersedes_id=tip)
    before = wave.rows(_REVIEWS)
    with _stores(wave) as (iq, host):
        with host:
            host.execute("DROP TRIGGER note_lineage_order_no_delete")
            host.execute("DELETE FROM note_lineage_order WHERE note_id=?", (root,))
            host.execute(host_private._V3[2])
            if damage == "operation":
                sql = """INSERT INTO note_lineage_order
                         (lineage_root_id, note_id, kind, operation_id, recorded_at)
                         SELECT note_id, note_id, 'receipt', 'wrong', published_at
                         FROM note_publications WHERE note_id=?"""
                host.execute(sql, (root,))
            if damage == "superseded_receipt":
                host.execute("DROP TRIGGER note_publications_no_delete")
                host.execute("DELETE FROM note_publications WHERE note_id=?", (root,))
                trigger = "CREATE TRIGGER IF NOT EXISTS note_publications_no_delete"
                host.execute(next(sql for sql in host_private._DDL if sql.startswith(trigger)))
        orders = host.execute(_ORDER, (root,)).fetchall()
        with write_transaction(iq):
            assert not service.reconcile_lineage_chronology(iq, host, root, _NOW)
    body = request | {"addressed_event_ids": [events[0]]}
    response = wave.post(path + "/publish", body, status=409)
    assert response == {"error": "lineage_reconciliation_required"}
    assert wave.rows(_REVIEWS) == before
    with _host(wave) as host:
        assert host.execute(_ORDER, (root,)).fetchall() == orders


def _publish_addressed(stores: doc_versions.Stores, handover: _Handover) -> routes_notes.Result:
    wave, evidence, _, note, _, request, events = handover
    routes = wave.server.RequestHandlerClass._routes
    venue = routes_notes._note_stores(*stores, routes, wave.owner.id)
    venue = venue._replace(outside=evidence.outside)
    venue = routes_notes._with_publication(venue, routes, routes.iq, wave.owner.id, ro=False)
    body = request | {"addressed_event_ids": [events[0]]}
    with closing(accounts.open_db(wave.accounts)) as db:
        owner = accounts.account_by_id(db, wave.owner.id)
    return routes_notes.handle_note_publish_post(owner, note, stores=venue, payload=body)


def _race_handover(
    stores: doc_versions.Stores, ctx: queue.QueueContext, handover: _Handover, publish_first: bool
) -> None:
    wave, _, root, _, _, _, events = handover
    actor = queue.Viewer(wave.owner.id, False)
    data = queue.DispositionInput(root, events[0], "no_change", 1, "retain", "No change.")
    dispose = partial(queue.record_disposition, ctx, actor, data)
    publish = partial(_publish_addressed, stores, handover)
    iq, host = stores
    locks: list[tuple[str, bool]] = []
    disposition_locks: list[bool] = []
    published: list[routes_notes.Result] = []
    disposed: list[dict[str, Any]] = []

    def trace_iq(sql: str) -> None:
        if sql == "BEGIN IMMEDIATE":
            locks.append(("iq", host.in_transaction))
            if not publish_first and len(locks) == 1:
                disposed.append(dispose())

    def trace_host(sql: str) -> None:
        if sql == "BEGIN IMMEDIATE":
            locks.append(("host", iq.in_transaction))

    def trace_disposition(sql: str) -> None:
        if sql == "BEGIN IMMEDIATE" and publish_first:
            published.append(publish())

    def trace_disposition_host(sql: str) -> None:
        if sql == "BEGIN IMMEDIATE":
            disposition_locks.append(ctx.iq.in_transaction)

    # Let the competing connection commit just before the first writer reservation.
    iq.set_trace_callback(trace_iq)
    host.set_trace_callback(trace_host)
    ctx.iq.set_trace_callback(trace_disposition)
    ctx.host.set_trace_callback(trace_disposition_host)
    if publish_first:
        with documents._refuses(409, "revision_conflict"):
            dispose()
        [(status, response)] = published
        assert status == 200 and response["publicationStatus"] == "published"
        assert not response["replayed"]
        assert publish() == (200, response | {"replayed": True})
    else:
        assert publish() == (404, {"error": "not_found"})
        [receipt] = disposed
        assert not receipt["replayed"] and dispose() == receipt | {"replayed": True}
    assert locks[:2] == [("iq", False), ("host", True)]
    assert disposition_locks == ([True] if publish_first else [True, True])


@pytest.mark.parametrize("publish_first", [False, True])
def test_disposition_races_addressed_handover(handover: _Handover, publish_first: bool) -> None:
    wave, evidence, root, note, _, _, (event, other) = handover
    with _stores(wave) as writer, _stores(wave) as reader:
        ctx = _queue_context(reader, wave, evidence)
        _race_handover(writer, ctx, handover, publish_first)
    status, target = ("revised", note) if publish_first else ("no_change", root)
    carried = ("open", note, 2) if publish_first else ("open", root, 1)
    assert wave.rows(_REVIEWS) == [(status, target, 2), carried]
    sql = """SELECT from_status, to_status, note_id, detail_json ->> 'new_rev'
             FROM review_event_history WHERE event_id=? ORDER BY id"""
    opened = [(None, "open", root, 1)]
    assert wave.rows(sql, event) == [*opened, ("open", status, target, 2)]
    assert wave.rows(sql, other) == opened + ([("open", "open", note, 2)] if publish_first else [])
    ops = wave.rows("SELECT operation_id, result_rev FROM review_disposition_ops")
    assert ops == ([] if publish_first else [("retain", 2)])
    with _host(wave) as host:
        assert notes.has_publication_receipt(host, note) == publish_first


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
            ctx = _queue_context(stores, wave, evidence)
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


def _window_a_reviews(handover: _Handover, tip: int, operation: str) -> dict[str, Any]:
    wave, evidence, root, note, _, _, events = handover
    sql = """SELECT n.status, p.status FROM research_notes n
             JOIN pub_operations p ON p.note_id=n.idea_id WHERE n.idea_id=?"""
    assert wave.rows(sql, note) == [("superseded", operation)]
    assert wave.rows(_REVIEWS) == [("open", tip, 2)] * 2
    history = "SELECT event_id, note_id FROM review_event_history ORDER BY event_id, id"
    assert wave.rows(history) == [(event, n) for event in sorted(events) for n in (root, tip)]
    with _stores(wave) as stores:
        assert not notes.has_publication_receipt(stores[1], note)
        overlay = service.project_lineage_chronology(*stores, root)
        ctx = _queue_context(stores, wave, evidence)
        viewer = queue.Viewer(wave.owner.id, False)
        reviews = queue.list_note_reviews(ctx, tip, viewer, projected_overlay=overlay)
        active = queue.list_review_queue(ctx, viewer, projected_overlay=overlay)
    assert reviews["openCount"] == active["openCount"] == active["total"] == 2
    items = reviews["openItems"]
    assert sorted(item["eventId"] for item in items) == sorted(events)
    assert all(item["currentNoteId"] == tip for item in items)
    assert active["items"] == items
    # The stacked routes PR mounts the HTTP endpoints over these same projections.
    if hasattr(routes_notes, "_MONITOR_PATH"):
        assert _get(wave, f"/notes/{tip}/reviews", status=200) == reviews
        assert _get(wave, "/review-queue", status=200) == active
    return reviews


def _check_window_a_backfill(wave: Wave, folder: Path, root: int, tip: int) -> None:
    with _host(wave) as host:
        receipts = host.execute("SELECT note_id, published_at FROM note_publications").fetchall()
    folder.mkdir(mode=0o700)
    _v2_host(folder / host_private.HOST_PRIVATE_FILE, receipts)
    with (
        closing(host_private.open_host_private(folder)) as legacy,
        install.connect(wave.accounts / FILE) as iq,
        write_transaction(iq),
        write_transaction(legacy),
    ):
        assert service.repair_withdrawal_order(iq, legacy, root, check_only=True)
        assert service.repair_withdrawal_order(iq, legacy, root)
        orders = legacy.execute(_ORDER, (root,)).fetchall()
        assert [(n, kind) for _, n, kind, _ in orders] == [(root, "receipt"), (tip, "receipt")]


def test_window_a_supersession_carries_reviews_before_replay(
    handover: _Handover, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    wave, _, root, note, path, request, _ = handover
    _interrupt_edition(wave, monkeypatch, path, request, before=True)
    third, successor = _create(wave, issuer_id="acme", supersedes_id=note)
    tip = wave.post(third + "/publish", successor)["id"]
    before = _window_a_reviews(handover, tip, "committed_iq")
    _check_window_a_backfill(wave, tmp_path / "legacy", root, tip)
    with _stores(wave) as (iq, host):
        sync = service.reconcile_lineage_chronology
        ctx = jobs.MonitoringContext(iq, host, wave.root, wave.deps.clock, sync)
        assert jobs.run_signal_spread_scan(ctx) == 0
        # A skipped lineage also yields zero inserts when rescanning the same stories.
        with write_transaction(iq):
            windows = jobs._windows(ctx, ctx.now())["acme"]
            assert [window[:3] for window in windows] == [(root, root, tip), (root, tip, tip)]
    assert wave.post(path + "/publish", request, status=409) == {"error": "revision_conflict"}
    assert _window_a_reviews(handover, tip, "delivery_withheld") == before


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
