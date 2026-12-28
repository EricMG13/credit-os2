"""Regressions at the trusted host's projection and authority boundaries."""

import hashlib
import json
import os
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
import test_ae8_storage_isolation_backup_answer_key as k
from test_ae8_storage_isolation_backup_answer_key import local_appdata

from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core import fact_publisher as fp
from deploy_workflow.storage_core.protocols import StoreError
from deploy_workflow.storage_core.reconciler import reconcile
from tools import backup_stores

__all__ = ["local_appdata"]

_PUBLIC = fp.LibFact("issuer", "CP-2", "revenue", "FY26", "0.00", "m", "GBP", "p2", "public")
_PRIVATE = replace(_PUBLIC, metric_key="adjustment", value_exact=None, mnpi_label="private")
_READ_AMOUNTS = "SELECT metric_key, value_exact FROM {} ORDER BY id"
_PROJECTION_TABLES = (
    ("shared_catalog.db", "public_lib_facts", "fts_public_passages"),
    ("host_private.db", "private_lib_facts", "fts_private_passages"),
)


def _exec(path: Path, sql: str, args: tuple[object, ...] = ()) -> None:
    with closing(k._open(path)) as db, db:
        db.execute(sql, args)


def test_refuses_unsealed_tampered_and_legacy_deliveries(tmp_path: Path) -> None:
    files, run_dir = (zones := k._make_nine(tmp_path)).files(), zones.run_dir()
    unsealed = k._delivery(run_dir, {})
    tampered = k._delivery(run_dir, k._SEAL)
    legacy = k._delivery(run_dir, {**k._SEAL, "legacy_signal_origins": {"CP-2": "legacy"}})
    (run_dir / f"delivery-{tampered}.json").write_bytes(b"{}")
    tail = b', "legacy_signal_origins": {}}'
    raw = (run_dir / f"delivery-{legacy}.json").read_bytes()[:-1] + tail
    duplicate = hashlib.sha256(raw).hexdigest()
    (run_dir / f"delivery-{duplicate}.json").write_bytes(raw)
    for digest in (unsealed, tampered, legacy, duplicate, "0" * 64, "../not-a-digest"):
        with pytest.raises(StoreError):
            fp.publish_run_facts(files, run_dir, digest, [_PUBLIC, _PRIVATE])
    for name, facts, _ in _PROJECTION_TABLES:
        assert k._rows(files[name], _READ_AMOUNTS.format(facts)) == []


def test_inner_receipts_and_request_seals(tmp_path: Path) -> None:
    files, run_dir = (zones := k._make_nine(tmp_path)).files(), zones.run_dir()
    response = run_dir / "requests" / "CP-2" / ("a" * 64) / "1.response.md"
    response.parent.mkdir(parents=True)
    response.write_bytes(b"Revenue handoff.\n")
    sidecar = json.dumps(k._SEAL["signal_authority"]).encode()
    response.with_name("1.signal_authority.json").write_bytes(sidecar)
    response_sha = hashlib.sha256(response.read_bytes()).hexdigest()
    signal_digest = hashlib.sha256(sidecar).hexdigest()
    review = {"response_sha256": response_sha, "signal_authority_sha256": signal_digest}
    response.with_name("1.review.json").write_text(json.dumps(review), encoding="utf-8")
    handoffs = {"CP-2": {"path": response.relative_to(run_dir).as_posix(), "sha256": response_sha}}
    digest = k._delivery(run_dir, {**k._SEAL, "handoffs": handoffs})
    receipt = run_dir / "deliveries" / "sub" / "delivery.json"
    receipt.parent.mkdir(parents=True)
    (receipt.parent.parent / ".DS_Store").touch()
    fp.publish_run_facts(files, run_dir, digest, [_PUBLIC])

    legacy = {**k._SEAL, "legacy_signal_origins": {"CP-2": "legacy"}}
    receipt.write_text(json.dumps(legacy), encoding="utf-8")
    with pytest.raises(StoreError, match="lacks current Signal provenance"):
        fp.publish_run_facts(files, run_dir, digest, [_PUBLIC])
    receipt.unlink()
    (run_dir / "requests" / "CP-NEWS").mkdir()
    with pytest.raises(StoreError, match="unsealed CP-NEWS evidence"):
        fp.publish_run_facts(files, run_dir, digest, [_PUBLIC])


@pytest.mark.skipif(os.name == "nt", reason="creating a symlink needs a Windows privilege")
def test_refuses_linked_run_directory_and_linked_seal(tmp_path: Path) -> None:
    run_dir = (zones := k._make_nine(tmp_path)).run_dir()
    digest = k._delivery(run_dir, k._SEAL)
    alias, seal = run_dir.with_name("alias"), run_dir / f"delivery-{digest}.json"
    alias.symlink_to(run_dir, target_is_directory=True)
    with pytest.raises(StoreError):
        fp.publish_run_facts(zones.files(), alias, digest, [_PUBLIC])

    target = seal.rename(run_dir / "real.json")
    seal.symlink_to(target)
    with pytest.raises(StoreError):
        fp.publish_run_facts(zones.files(), run_dir, digest, [_PUBLIC])


def test_issuer_ids_forecast_withholding_and_private_relabel(tmp_path: Path) -> None:
    files, run_dir = (zones := k._make_nine(tmp_path)).files(), zones.run_dir()
    digest = k._publish_run(zones, None)
    catalog, library = files["shared_catalog.db"], files["library.db"]
    public = replace(_PUBLIC, issuer_id="id:issuer")
    private = replace(_PRIVATE, issuer_id="Issuer")
    forecast = replace(public, module="CP-MODEL", value_exact="1.234567890")
    with pytest.raises(StoreError):
        fp.publish_run_facts(files, run_dir, digest, [replace(forecast, module="cp-model ")])
    for _ in range(2):
        fp.publish_run_facts(files, run_dir, digest, [public, private, forecast])
    public_rows = k._rows(catalog, _READ_AMOUNTS.format("public_lib_facts"))
    assert public_rows == [("revenue", "0.00"), ("revenue", "1.234567890")]
    rows = k._rows(files["host_private.db"], _READ_AMOUNTS.format("private_lib_facts"))
    assert rows == [("adjustment", None)]
    _exec(catalog, "UPDATE public_lib_facts SET module = 'cp-model ' WHERE module = 'CP-MODEL'")
    update = "UPDATE runs SET issuer_id = 'Issuer', issuer_key = 'id:issuer', run_summary_json = ?"
    _exec(library, update, ('{"_publisher":{"payload":{"run":{"forecastWithheld":"missing"}}}}',))
    rows = fp.read_lib_facts(files, "shared_catalog", "id:issuer")
    assert [(r["module"], r["value_exact"]) for r in rows] == [("CP-2", "0.00")]
    reconcile(files)
    assert k._rows(catalog, "SELECT module FROM public_lib_facts") == [("CP-2",)]
    assert [r["value_exact"] for r in fp.read_lib_facts(files, "host_private", "Issuer")] == [None]

    relabelled = replace(public, issuer_id="Issuer", mnpi_label="private")
    fp.publish_run_facts(files, run_dir, digest, [relabelled])
    assert fp.read_lib_facts(files, "shared_catalog", "id:issuer") == []
    assert k._rows(catalog, "SELECT id FROM public_lib_facts") == []
    rows = fp.read_lib_facts(files, "host_private", "Issuer")
    assert [r["value_exact"] for r in rows] == [None, "0.00"]
    _exec(library, "UPDATE runs SET manifest_sha256 = ?", ("f" * 64,))
    assert fp.read_lib_facts(files, "host_private", "Issuer") == []
    reset = "UPDATE runs SET manifest_sha256 = ?, issuer_id = '', run_summary_json = '{}'"
    _exec(library, reset, (digest,))
    insert = """INSERT INTO fts_public_passages (issuer_id, run_folder, run_digest, body)
        VALUES (NULL, 'run-1', ?, 'Debt'), ('', 'run-1', ?, 'Debt')"""
    _exec(catalog, insert, (digest, digest))
    reconcile(files)
    assert k._rows(catalog, "SELECT COUNT(*) FROM fts_public_passages") == [(0,)]


def test_seal_checks_live_signal_store_identity_and_epochs(tmp_path: Path) -> None:
    files = (zones := k._make_nine(tmp_path)).files()
    k._publish_run(zones, None)
    url = "https://news.example.test/feed"
    with closing(signal_store.open_db(zones.root)) as db:
        source = signal_store.propose_source(db, "News", "news", url, "owner")
        signal_store.set_source_state(db, source, "approved")
        policy = signal_store.set_source_policy(db, source, ai_permitted=True)
        identity = signal_store.get_meta(db, "store_id")
        assert identity is not None
    epochs = policy["ai_epoch"], policy["excerpt_epoch"]
    item = AdmittedSignalItem(source, "news", url, False, *epochs)
    admitted = AdmittedSignalSet().add(item, signal_store_id=identity)
    other = replace(admitted, signal_store_id=identity + "-different")
    wrong = k._delivery(zones.run_dir(), {**k._SEAL, "signal_authority": other.to_dict()})
    with pytest.raises(StoreError):
        fp.publish_run_facts(files, zones.run_dir(), wrong, [_PUBLIC])
    digest = k._delivery(zones.run_dir(), {**k._SEAL, "signal_authority": admitted.to_dict()})
    fp.publish_run_facts(files, zones.run_dir(), digest, [_PUBLIC])
    _exec(files["library.db"], "UPDATE runs SET manifest_sha256 = ?", (digest,))
    rows = fp.read_lib_facts(files, "shared_catalog", "issuer")
    assert [row["value_exact"] for row in rows] == ["0.00"]
    with closing(signal_store.open_db(zones.root)) as db:
        signal_store.set_source_policy(db, source, ai_permitted=False)
        signal_store.set_source_policy(db, source, ai_permitted=True)
    with pytest.raises(StoreError):
        fp.publish_run_facts(files, zones.run_dir(), digest, [_PUBLIC])
    assert fp.read_lib_facts(files, "shared_catalog", "issuer") == []


def test_literal_search_and_read_time_revocation(tmp_path: Path) -> None:
    sources, files = k._project(zones := k._make_nine(tmp_path)), zones.files()
    catalog, host = files["shared_catalog.db"], files["host_private.db"]
    _exec(catalog, "UPDATE fts_signal SET title = 'Debt OR bridge' WHERE item_id = 'live'")
    _exec(catalog, "UPDATE fts_signal SET title = 'Debt' WHERE item_id = 'revoked'")
    _exec(host, "UPDATE fts_notes SET title = 'Debt OR bridge' WHERE note_id = '1'")
    _exec(host, "UPDATE fts_notes SET title = 'Debt' WHERE note_id = '2'")
    query = 'debt" OR bridge*'
    assert [row["item_id"] for row in fp.read_signal(files, query)] == ["live"]
    assert [row["note_id"] for row in fp.read_notes(files, query)] == ["1"]
    with closing(signal_store.open_db(zones.root)) as db:
        signal_store.set_source_policy(db, sources["live"], shared_excerpt_permitted=False)
        signal_store.set_source_policy(db, sources["live"], shared_excerpt_permitted=True)
    _exec(files["iq.db"], "UPDATE research_notes SET status = 'withdrawn' WHERE idea_id = 1")
    assert fp.read_signal(files, query) == []
    assert fp.read_notes(files, query) == []
    for path, table, count in ((catalog, "fts_signal", 3), (host, "fts_notes", 2)):
        assert k._rows(path, f"SELECT COUNT(*) FROM {table}") == [(count,)]


def test_vendor_signal_title_still_requires_excerpt_permission(tmp_path: Path) -> None:
    files = (zones := k._make_nine(tmp_path)).files()
    with closing(signal_store.open_db(zones.root)) as db:
        source = signal_store.create_vendor_email_source(db, "S&P", "spglobal.com", "owner")
        policy = signal_store.set_source_policy(db, source, ai_permitted=True)
    insert = """INSERT INTO fts_signal (item_id, source_id, ai_epoch, excerpt_epoch, kind, title)
        VALUES ('vendor', ?, ?, ?, 'vendor_email', 'Covenant change')"""
    _exec(files["shared_catalog.db"], insert, (source, policy["ai_epoch"], policy["excerpt_epoch"]))
    assert fp.read_signal(files, "covenant") == []
    with closing(signal_store.open_db(zones.root)) as db:
        signal_store.set_source_policy(db, source, shared_excerpt_permitted=True)
    assert [row["item_id"] for row in fp.read_signal(files, "covenant")] == ["vendor"]


def test_restore_without_run_folder_purges_both_fact_and_passage_zones(tmp_path: Path) -> None:
    k._project(zones := k._make_nine(tmp_path / "live"))
    files = zones.files()
    [(digest,)] = k._rows(files["library.db"], "SELECT manifest_sha256 FROM runs")
    insert = """INSERT INTO {} (passage_id, issuer_id, run_folder, run_digest, body)
        VALUES ('p1', 'issuer', 'run-1', ?, 'A covenant excerpt')"""
    for name, _, passages in _PROJECTION_TABLES:
        _exec(files[name], insert.format(passages), (digest,))
    authorities = ("signal.db", "iq.db", "library.db")
    before = {name: k._digests(files[name]) for name in authorities}
    before_bytes = {name: files[name].read_bytes() for name in authorities}
    reconcile(files)
    assert {name: files[name].read_bytes() for name in authorities} == before_bytes
    passage_ids = "SELECT passage_id FROM {}"
    for name, _, passages in _PROJECTION_TABLES:
        assert k._rows(files[name], passage_ids.format(passages)) == [("p1",)]
    restored = (drill := k._zones(tmp_path / "drill")).files()
    archive = tmp_path / "backup"
    backup_stores.backup(files, archive)
    backup_stores.restore(archive, restored)
    assert not drill.run_dir().exists()
    for attempt in range(3):
        for name, facts, passages in _PROJECTION_TABLES:
            assert k._rows(restored[name], f"SELECT id FROM {facts}") == []
            assert k._rows(restored[name], passage_ids.format(passages)) == []
        assert {name: k._digests(restored[name]) for name in authorities} == before
        if attempt < 2:
            reconcile(restored)
