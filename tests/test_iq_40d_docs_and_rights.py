"""Frozen EX-40D-02 and EX-40D-03.2 at the document and edition boundaries."""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from functools import partial
from typing import Any

import pytest
import test_iq_40a_resolver_and_publish as proof
from test_iq_10b_e2e_controls import Wave
from test_iq_40a_publication_authority import _create, _host
from test_iq_40b_distribution_and_lineage import _EXPORT, _deliver, _get, _set_licences

from deploy_workflow.accounts import entitlements
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, install, notes, theme_claims
from deploy_workflow.iq import doc_versions as docs
from deploy_workflow.iq import edition_rights as rights
from deploy_workflow.iq.evidence_resolver import EvidenceConfig
from deploy_workflow.iq.note_assembly import AccessPolicy
from deploy_workflow.iq.publication_service import Refused
from deploy_workflow.iq.store import FILE
from deploy_workflow.storage_core.protocols import StoreError
from react_frontend import admission

pytest_plugins = ["test_iq_10b_e2e_controls"]
_NOW = datetime.fromisoformat(proof._AT)
_PRE, _EXEC = "tranche-a-prelim.pdf", "tranche-a-executed.pdf"
_SHA_PRE, _SHA_EXEC = "a" * 64, "b" * 64
type Case = tuple[Wave, EvidenceConfig]


@pytest.fixture
def case(wave: Wave, monkeypatch: pytest.MonkeyPatch) -> Case:
    proof._activate(wave, monkeypatch)
    outside = (wave.accounts, wave.root, wave.host)
    return wave, admission.publication_evidence(Layout(wave.root), None, outside)


@contextmanager
def _stores(wave: Wave) -> Iterator[docs.Stores]:
    with install.connect(wave.accounts / FILE) as iq, _host(wave) as host:
        yield iq, host


def _index(
    wave: Wave, *, issuer: str = "ACME", private: bool = False, fault: str = ""
) -> docs.VersionInput:
    pin = proof._indexed_run(wave, private=private)
    rows = [
        library_store.EvidenceDocument(name, "Terms", "Uploaded", "read", "", sha256=sha)
        for name, sha in ((_PRE, _SHA_PRE), (_EXEC, _SHA_EXEC))
    ]
    sources = [{"name": _PRE, "sha256": _SHA_PRE.upper()}]
    unused = [{"name": _EXEC, "sha256": _SHA_EXEC}]
    if fault == "db":
        rows.append(rows[0])
    if fault == "payload":
        unused.append(sources[0])
    with proof._library(wave) as db:
        row = library_store.get_run_row(db, pin.run_id)
        assert row is not None
        payload = {"run": {"evidence": {"sources": sources, "unused": unused}}}
        write = library_store.RunWrite(row | {"issuer_id": issuer}, payload, rows)
        library_store.upsert_runs_atomic(db, upserts=[write], remove_folders=[], meta_updates={})
    identity = ("K1", "TRANCHE-A", "preliminary", "2026-12-01T13:00:00+01:00", pin.run_id)
    return docs.VersionInput(*identity, pin.digest, _SHA_PRE, _PRE, "Terms", wave.owner.id, _NOW)


def _executed(pre: docs.VersionInput, **changes: str) -> docs.VersionInput:
    fields = {"canonical_doc_key": "K2", "stage": "executed", "source_ref": _EXEC}
    return replace(pre, doc_sha256=_SHA_EXEC, **(fields | changes))


def _refused(error: pytest.ExceptionInfo[Refused], status: int, code: str) -> None:
    assert (error.value.status, error.value.body) == (status, {"error": code})


@pytest.mark.parametrize(("issuer", "valid"), [("ACME", True), ("id:acme", False)])
def test_register_trusted_identity(case: Case, issuer: str, valid: bool) -> None:
    wave, evidence = case
    data = _index(wave, issuer=issuer)
    with _stores(wave) as stores:
        pre = docs.register_version(stores, evidence, data)
        at = "2026-12-01T11:30:00-01:00" if valid else "2026-12-01T12:30:00+01:00"
        exe = docs.register_version(stores, evidence, _executed(data, release_at=at))
        assert pre["evidence_url"] == "/report/P40A#evidence/sources/-/file-0"
        assert exe["evidence_url"] == "/report/P40A#evidence/sources/-/file-1"
        assert docs.register_version(stores, evidence, data) == pre | {"replayed": True}
        pair = docs.ReplacementInput(pre["doc_id"], exe["doc_id"], "Final", data.actor_id, _NOW)
        if valid:
            result = docs.register_replacement(stores, pair)
            assert docs.register_replacement(stores, pair) == result | {"replayed": True}
        else:
            with pytest.raises(Refused) as error:
                docs.register_replacement(stores, pair)
            _refused(error, 422, "invalid_release_order")
    sql = """SELECT issuer_id, raw_issuer, mnpi_label, release_at FROM doc_versions
             WHERE stage = 'preliminary'"""
    assert wave.rows(sql) == [("acme", issuer, "public", "2026-12-01T12:00:00+00:00")]


@pytest.mark.parametrize(
    ("fault", "changes", "status", "code"),
    [
        ("", {"source_ref": "Uploaded"}, 422, "unverified_document_ref"),
        ("", {"source_ref": "elsewhere.pdf"}, 422, "unverified_document_ref"),
        ("", {"doc_sha256": _SHA_EXEC}, 422, "unverified_document_ref"),
        ("db", {}, 422, "ambiguous_document_ref"),
        ("payload", {}, 422, "ambiguous_document_ref"),
        ("", {"run_digest": "bad"}, 422, "unverified_source_pin"),
        ("", {"release_at": "2026-12-01T12:00:00"}, 422, "invalid_timestamp"),
        ("", {"release_at": "yesterday"}, 422, "invalid_timestamp"),
        ("", {"declared_mnpi_label": "private"}, 422, "mnpi_label_mismatch"),
        ("private", {"declared_mnpi_label": "public"}, 422, "mnpi_label_mismatch"),
        ("library", {}, 503, "library_unavailable"),
        ("hidden", {}, 503, "library_unavailable"),
        ("key", {"stage": "executed"}, 409, "doc_key_conflict"),
        ("key", {"title": "Amended"}, 409, "doc_key_conflict"),
        ("key", {"release_at": "2026-12-02T12:00:00Z"}, 409, "doc_key_conflict"),
        ("key", {"doc_sha256": _SHA_EXEC, "source_ref": _EXEC}, 409, "doc_key_conflict"),
    ],
)
def test_register_refusals(
    case: Case, fault: str, changes: dict[str, str], status: int, code: str
) -> None:
    wave, evidence = case
    data = _index(wave, private=fault == "private", fault=fault)
    if fault == "library":
        evidence = replace(evidence, layout=Layout(wave.root / "missing"))
    elif fault == "hidden":
        evidence = replace(evidence, hidden=_outage)
    with _stores(wave) as stores:
        if fault == "key":
            docs.register_version(stores, evidence, data)
        with pytest.raises(Refused) as error:
            docs.register_version(stores, evidence, replace(data, **changes))
    _refused(error, status, code)
    assert len(wave.rows("SELECT doc_id FROM doc_versions")) == (1 if fault == "key" else 0)


def _outage(_folder: str) -> bool:
    raise StoreError("simulated admission storage outage")


@pytest.mark.parametrize("existing_hash", [False, True])
def test_alias_conflicts_before_either_insert(case: Case, existing_hash: bool) -> None:
    wave, evidence = case
    data = _index(wave)
    with _stores(wave) as stores:
        first = docs.register_version(stores, evidence, data)
        alias = replace(data, canonical_doc_key="K2")
        for _ in range(2):
            assert docs.register_version(stores, evidence, alias) == first | {"deduplicated": True}
        new_hash = replace(alias, doc_sha256=_SHA_EXEC, source_ref=_EXEC)
        if existing_hash:
            third = replace(new_hash, canonical_doc_key="K3")
            docs.register_version(stores, evidence, third)
        with pytest.raises(Refused) as error:
            docs.register_version(stores, evidence, new_hash)
    _refused(error, 409, "alias_conflict")
    assert len(wave.rows("SELECT doc_id FROM doc_versions")) == (2 if existing_hash else 1)


def _draft(case: Case) -> tuple[str, dict[str, Any], docs.PinInput]:
    wave, evidence = case
    data = _index(wave)
    path, request = _create(wave, **proof._NOTE)
    note_id = int(path.rsplit("/", 1)[1])
    with _stores(wave) as stores:
        doc = docs.register_version(stores, evidence, data)
    return path, request, docs.PinInput(
        note_id, doc["doc_id"], "current_basis", request["rev"], "pin", wave.owner.id, _NOW
    )


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        ({"note_id": 900}, 404, "not_found"),
        ({"actor_id": 900}, 404, "not_found"),
        ({"expected_rev": 900}, 409, "revision_conflict"),
        ({"claim_id": "unbound"}, 422, "invalid_claim_binding"),
        ({"claim_id": "corrupt"}, 422, "invalid_claim_binding"),
    ],
)
def test_pin_refusals(
    case: Case, changes: dict[str, Any], status: int, code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    wave, evidence = case
    _, _, pin = _draft(case)
    if changes.get("claim_id") == "corrupt":
        monkeypatch.setattr(theme_claims, "read", lambda *_: json.loads("{"))
    with _stores(wave) as stores, pytest.raises(Refused) as error:
        docs.pin_note_document(stores, evidence, replace(pin, **changes))
    _refused(error, status, code)
    assert wave.rows("SELECT doc_id FROM note_doc_pins") == []


def test_pin_scope_replay_and_atomic_private_switch(case: Case) -> None:
    wave, evidence = case
    path, request, pin = _draft(case)
    sid = wave.session()
    with _stores(wave) as stores:
        iq = stores[0]
        with iq:
            iq.execute("UPDATE sessions SET idea_id=? WHERE id=?", (pin.note_id, sid))
            iq.execute("""UPDATE thesis_versions SET issuers = '["other"]'""")
        with pytest.raises(Refused) as error:
            docs.pin_note_document(stores, evidence, pin)
        _refused(error, 422, "issuer_scope_mismatch")
        with iq:
            iq.execute("""UPDATE thesis_versions SET issuers = '["id:acme"]'""")
        first = docs.pin_note_document(stores, evidence, pin)
        assert docs.pin_note_document(stores, evidence, pin) == first | {"replayed": True}
        with pytest.raises(Refused) as error:
            docs.pin_note_document(stores, evidence, replace(pin, role="historical_comparison"))
        _refused(error, 409, "operation_conflict")
    assert wave.post(path + "/publish", request, status=409) == {"error": "revision_conflict"}
    proof._deal(wave, wave.owner.id)
    data = _index(wave, private=True)
    claim = proof._claims(claims.PinnedRun(data.run_folder, data.run_digest))[0]
    proof._save(wave, path, (claim,))
    with _stores(wave) as stores:
        doc = docs.register_version(stores, evidence, _executed(data))
        second = replace(
            pin,
            doc_id=doc["doc_id"],
            expected_rev=first["rev"],
            operation_id="switch",
            claim_id=claim.claim_id,
        )
        assert docs.pin_note_document(stores, evidence, second)["rev"] == first["rev"] + 1
    assert wave.rows("SELECT doc_id, role, claim_id FROM note_doc_pins") == [
        (second.doc_id, "current_basis", claim.claim_id)
    ]
    assert wave.rows("SELECT label FROM sessions WHERE id=?", sid) == [("private",)]
    assert wave.rows("SELECT mnpi_label FROM research_notes") == [("private",)]


def _freeze(wave: Wave, pin: docs.PinInput) -> None:
    # PR-5 writes this snapshot during publication. Seed that handoff without changing 40B.
    with _stores(wave) as (iq, _), iq:
        sql = """INSERT INTO monitoring_publish_ops VALUES (?, 'publish', '[]',
                 (SELECT json_group_array(json_object('doc_id', doc_id, 'issuer_id', issuer_id,
                    'instrument_id', instrument_id, 'role', role, 'claim_id', claim_id))
                  FROM note_doc_pins WHERE note_id = ?), 0, ?, ?)"""
        iq.execute(sql, (pin.note_id, pin.note_id, proof._AT, proof._AT))


def _context(stores: docs.Stores, evidence: EvidenceConfig) -> rights.RightsContext:
    access = partial(rights.attachments_authorized, *stores, policy=AccessPolicy())
    return rights.RightsContext(*stores, evidence, access)


@pytest.mark.parametrize(
    "fault", ["grant", "seal", "licence", "grant.A", "seal.A", "licence.A", "outage.A"]
)
def test_doc_only_edition_rights(case: Case, fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    wave, evidence = case
    fault, _, window = fault.partition(".")
    path, request, pin = _draft(case)
    admin = proof._other_id(wave)
    for reader in (wave.owner.id, admin):
        proof._deal(wave, reader)
    with _stores(wave) as stores:
        saved = docs.pin_note_document(stores, evidence, pin)
        ctx = _context(stores, evidence)
        assert rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))["display"]
    request |= {"rev": saved["rev"], "intended_audience": [wave.owner.id, admin]}
    if window:
        proof._interrupt(wave, monkeypatch, path, request, window="A")
    else:
        wave.post(path + "/publish", request)
    _freeze(wave, pin)
    if not window:
        assert _get(wave, path, token=wave.other)["id"] == pin.note_id
    with proof._library(wave) as db, db:
        db.execute("UPDATE runs SET case_kind = 'private' WHERE folder = 'P40A'")
    if fault == "grant":
        with _host(wave) as host, host:
            entitlements.revoke_entitlement(host, "acme", admin)
    elif fault == "licence":
        _set_licences(wave, '{"run:P40A": {"revoked": true}}')
    elif fault == "seal":
        next(evidence.layout.runs.glob("P40A/delivery-*.json")).unlink()
    else:
        monkeypatch.setattr(admission, "_publication_run_hidden", lambda *_: _outage("run"))
        with _stores(wave) as stores, pytest.raises(Refused) as error:
            ctx = _context(stores, replace(evidence, hidden=_outage))
            rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))
        _refused(error, 422, "resolver_unavailable")
        assert wave.post(path + "/publish", request, status=422)["error"] == "resolver_unavailable"
        return
    with _stores(wave) as (iq, host):
        ctx = _context((iq, host), evidence)
        op, note = notes.publication_operation(iq, pin.note_id), notes._note(iq, pin.note_id)
        assert op is not None and note is not None
        assert not rights.source_independent(iq, host, note, op)
        assert not rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))["display"]
        search = partial(rights.listed_source_display, ctx, admin)
        assert not notes.search(iq, host, "refinancing", actor_id=admin, source_check=search)
    if window:
        status = wave.post(path + "/publish", request)["publicationStatus"]
        assert status == "publication_recorded_delivery_withheld"
        return
    hidden = {"error": "not_found"}
    assert _get(wave, path, status=404, token=wave.other) == hidden
    assert _deliver(wave, path, "blocked", admin, status=404, token=wave.other) == hidden
    assert wave.post(path + "/export", _EXPORT, status=404, token=wave.other) == hidden
    assert _get(wave, "/notes", token=wave.other) == {"notes": []}
    status = 404 if fault == "grant" else 200
    payload = {"rev": saved["rev"] + 1}
    body = wave.post(path + "/withdraw", payload, token=wave.other, status=status)
    assert body.get("error", body.get("status")) == ("not_found" if status == 404 else "withdrawn")


@pytest.mark.parametrize(
    "damage",
    [
        "DROP TABLE monitoring_publish_ops",
        "DELETE FROM monitoring_publish_ops",
        "UPDATE monitoring_publish_ops SET doc_pins_json = '{}'",
        "UPDATE monitoring_publish_ops SET doc_pins_json = replace(doc_pins_json, 'acme', 'other')",
        "UPDATE monitoring_publish_ops SET doc_pins_json = replace(doc_pins_json, :doc, 'missing')",
    ],
)
def test_frozen_documents_fail_closed(case: Case, damage: str) -> None:
    wave, evidence = case
    _, _, pin = _draft(case)
    with _stores(wave) as stores:
        docs.pin_note_document(stores, evidence, pin)
    _freeze(wave, pin)
    with _stores(wave) as (iq, _):
        iq.execute("PRAGMA foreign_keys = OFF")
        iq.execute(damage, {"doc": pin.doc_id})
        assert rights._load_frozen_doc_pins(iq, pin.note_id) == (False, [])


@pytest.mark.parametrize(
    "entry", ["register_version", "register_alias", "register_replacement", "pin_note_document"]
)
def test_monitoring_write_switch_precedes_inputs(case: Case, entry: str) -> None:
    wave, evidence = case
    with _stores(wave) as stores:
        sql = "INSERT INTO adm_settings VALUES ('iq_monitoring_writes_enabled','false',NULL,?)"
        stores[1].execute(sql, (proof._AT,))
        args = (None,) if entry in ("register_alias", "register_replacement") else (evidence, None)
        with pytest.raises(Refused) as error:
            getattr(docs, entry)(stores, *args)
    _refused(error, 503, "monitoring_writes_disabled")
