"""Independent 40D comparisons at the IQ and host commit boundaries."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
import test_iq_40d_docs_and_rights as document_fixtures
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _interrupt, _save
from test_iq_40d_monitoring_signal import _NOW, _PUBLISHED
from test_p2_14b1_notes_leading import _new_draft, _verdict

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, doc_versions, edition_distribution, notes, thesis
from deploy_workflow.iq import publication_service as service
from deploy_workflow.storage_core import _open_sqlite, host_private
from react_frontend.admission import publication_evidence
from tools.backup_stores import backup, restore

pytest_plugins = ["test_iq_10b_e2e_controls", "test_iq_40d_schema_lineage"]
_ORDER = (
    "SELECT seq, note_id, kind, operation_id FROM note_lineage_order "
    "WHERE lineage_root_id = ? ORDER BY seq"
)


def _set_switch(host: sqlite3.Connection, enabled: bool) -> None:
    with host:
        host.execute(
            "INSERT OR REPLACE INTO adm_settings VALUES ('iq_monitoring_writes_enabled', ?, 7, ?)",
            (json.dumps(enabled), _PUBLISHED),
        )


def test_v2_restore_upgrades_without_replacing_receipts(tmp_path: Path) -> None:
    live = _make_nine(tmp_path / "live")
    path = live.files()[host_private.HOST_PRIVATE_FILE]
    path.unlink()
    ddl = host_private._DDL[: -len(host_private._V3)] + host_private._V2
    with closing(_open_sqlite(path, (2, ddl), host_private._V2_TABLES)) as v2, v2:
        path.chmod(0o600)
        v2.execute("INSERT INTO note_publications VALUES (41, 'original')")
    destination = tmp_path / "backup"
    backup(live.files(), destination)
    target = _zones(tmp_path / "restore")
    restore(destination, target.files())
    with closing(host_private.open_host_private(target.private_dir)) as db:
        assert db.execute("PRAGMA user_version").fetchone() == (3,)
        assert db.execute("SELECT * FROM note_publications").fetchall() == [(41, "original")]
        assert db.execute(_ORDER, (41,)).fetchall() == []
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM note_publications")
        with db:
            db.execute(
                """INSERT INTO note_lineage_order
                   (lineage_root_id, note_id, kind, operation_id, recorded_at)
                   VALUES (41, 42, 'receipt', 'publish:42', 'later')"""
            )
        for sql in (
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
    if newer:
        third = _new_draft(iq, supersedes_id=second)
        with pytest.raises(notes.PublishRefused):
            _legacy(iq, host, third)
        assert host.execute(_ORDER, (first,)).fetchall() == [
            (1, first, "receipt", f"legacy:{first}"),
            (2, second, "receipt", f"legacy:{second}"),
        ]
    else:
        _legacy(iq, host, second)
        _legacy(iq, host, second)
        assert host.execute(_ORDER, (first,)).fetchall()[1:] == [
            (2, first, "withdrawal", f"withdraw:{first}:{_PUBLISHED}"),
            (3, second, "receipt", f"legacy:{second}"),
        ]


def test_host_write_lock_spans_iq_commit(dbs) -> None:
    iq, host = dbs
    note = _new_draft(iq)
    observed = []

    def deny_host_commit(action: int, argument: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and argument in ("BEGIN", "COMMIT"):
            row = iq.execute("SELECT status FROM research_notes WHERE idea_id = ?", (note,))
            observed.append((argument, row.fetchone()[0], iq.in_transaction))
            if argument == "COMMIT":
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    host.set_authorizer(deny_host_commit)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            _legacy(iq, host, note)
    finally:
        host.set_authorizer(None)
    assert observed == [("BEGIN", "draft", True), ("COMMIT", "published", False)]
    assert host.execute(_ORDER, (note,)).fetchall() == []
    assert host.execute("SELECT * FROM note_publications").fetchall() == []
    _legacy(iq, host, note)
    _legacy(iq, host, note)
    assert host.execute(_ORDER, (note,)).fetchall() == [(1, note, "receipt", f"legacy:{note}")]


def test_iq_rollback_leaves_no_host_receipt(dbs) -> None:
    iq, host = dbs
    note = _new_draft(iq)
    host_locked = []

    def deny_iq_commit(action: int, argument: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and argument == "COMMIT":
            host_locked.append(host.in_transaction)
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    iq.set_authorizer(deny_iq_commit)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            _legacy(iq, host, note)
    finally:
        iq.set_authorizer(None)
    assert host_locked == [True]
    assert host.execute(_ORDER, (note,)).fetchall() == []
    assert host.execute("SELECT * FROM note_publications").fetchall() == []
    assert iq.execute("SELECT status FROM research_notes").fetchone()[0] == "draft"
    _legacy(iq, host, note)
    assert host.execute(_ORDER, (note,)).fetchall() == [(1, note, "receipt", f"legacy:{note}")]


@pytest.mark.parametrize("window", ["A", "B"])
def test_service_receipt_replay_records_common_order_once(wave, monkeypatch, window) -> None:
    _activate(wave, monkeypatch)
    path, request = _create(wave, issuer_id="acme")
    _interrupt(wave, monkeypatch, path, request, window=window)
    note = int(path.rsplit("/", 1)[1])
    sql = "SELECT operation_id, published_at FROM pub_operations"
    [(operation, stamp)] = wave.rows(sql)
    with _host(wave) as host:
        assert host.execute(_ORDER, (note,)).fetchall() == (
            [(1, note, "receipt", operation)] if window == "B" else []
        )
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
