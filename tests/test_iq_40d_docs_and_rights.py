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
from test_iq_40b_distribution_and_lineage import _EXPORT, _deliver, _get, _revoke, _set_licences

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
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.protocols import StoreError
from react_frontend import admission

pytest_plugins = ["test_iq_10b_e2e_controls"]
_NOW = datetime.fromisoformat(proof._AT)
_PRE, _EXEC = "tranche-a-prelim.pdf", "tranche-a-executed.pdf"
_SHA_PRE, _SHA_EXEC = "a" * 64, "b" * 64
_LOSSES = ("grant", "seal", "licence")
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
    unused = [{"name": _EXEC, "sha256": _SHA_EXEC}] + (sources if fault == "payload" else [])
    with proof._library(wave) as db:
        row = library_store.get_run_row(db, pin.run_id)
        assert row is not None
        all_rows = [*rows, rows[0]] if fault == "db" else rows
        payload = {"run": {"evidence": {"sources": sources, "unused": unused}}}
        write = library_store.RunWrite(row | {"issuer_id": issuer}, payload, all_rows)
        library_store.upsert_runs_atomic(db, upserts=[write], remove_folders=[], meta_updates={})
    identity = ("K1", "TRANCHE-A", "preliminary", "2026-12-01T13:00:00+01:00", pin.run_id)
    return docs.VersionInput(*identity, pin.digest, _SHA_PRE, _PRE, "Terms", wave.owner.id, _NOW)


def _executed(pre: docs.VersionInput, **changes: str) -> docs.VersionInput:
    fields = {"canonical_doc_key": "K2", "stage": "executed", "source_ref": _EXEC}
    return replace(pre, doc_sha256=_SHA_EXEC, **(fields | changes))


@contextmanager
def _refuses(status: int, code: str) -> Iterator[None]:
    with pytest.raises(Refused) as error:
        yield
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
            with _refuses(422, "invalid_release_order"):
                docs.register_replacement(stores, pair)
        sql = "SELECT issuer_id, raw_issuer, mnpi_label, release_at FROM doc_versions"
        assert ("acme", issuer, "public", "2026-12-01T12:00:00+00:00") in wave.rows(sql)
        direct = docs.AliasInput("direct", pre["doc_id"], _SHA_PRE, data.actor_id, _NOW)
        assert docs.register_alias(stores, direct)["replayed"] is False
        assert docs.register_alias(stores, direct)["replayed"] is True
        for doc_id, digest, status, code in (
            ("missing", _SHA_PRE, 404, "document_not_found"),
            (pre["doc_id"], _SHA_EXEC, 422, "unverified_document_ref"),
            (exe["doc_id"], _SHA_EXEC, 409, "alias_conflict"),
        ):
            with _refuses(status, code):
                docs.register_alias(stores, replace(direct, doc_id=doc_id, doc_sha256=digest))
        alias = replace(data, canonical_doc_key="K3")
        for _ in range(2):
            assert docs.register_version(stores, evidence, alias) == pre | {"deduplicated": True}
        new_hash = replace(alias, doc_sha256=_SHA_EXEC, source_ref=_EXEC)
        if valid:
            docs.register_version(stores, evidence, replace(new_hash, canonical_doc_key="K4"))
        with _refuses(409, "alias_conflict"):
            docs.register_version(stores, evidence, new_hash)
    assert len(wave.rows("SELECT doc_id FROM doc_versions")) == (3 if valid else 2)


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
        with _refuses(status, code):
            docs.register_version(stores, evidence, replace(data, **changes))
    assert len(wave.rows("SELECT doc_id FROM doc_versions")) == (1 if fault == "key" else 0)


def _outage(_folder: str) -> bool:
    raise StoreError("simulated admission storage outage")


def _draft(case: Case, *, private: bool = False) -> tuple[str, dict[str, Any], docs.PinInput]:
    wave, evidence = case
    path, req = _create(wave, **proof._NOTE)
    with _stores(wave) as stores:
        doc_id = docs.register_version(stores, evidence, _index(wave, private=private))["doc_id"]
    note_id = int(path.rsplit("/", 1)[1])
    pin = docs.PinInput(note_id, doc_id, "current_basis", req["rev"], "pin", wave.owner.id, _NOW)
    return path, req, pin


def test_pin_scope_replay_and_private_switch(case: Case, monkeypatch: pytest.MonkeyPatch) -> None:
    wave, evidence = case
    path, request, pin = _draft(case)
    sid = wave.session()
    with _stores(wave) as stores:
        for fields, status, code in (
            ({"note_id": 900}, 404, "not_found"),
            ({"actor_id": 900}, 404, "not_found"),
            ({"expected_rev": 900}, 409, "revision_conflict"),
        ):
            with _refuses(status, code):
                docs.pin_note_document(stores, evidence, replace(pin, **fields))
        with monkeypatch.context() as patch, _refuses(422, "invalid_claim_binding"):
            patch.setattr(theme_claims, "read", lambda *_: json.loads("{"))
            docs.pin_note_document(stores, evidence, replace(pin, claim_id="corrupt"))
        iq = stores[0]
        sql = "UPDATE thesis_versions SET issuers = ?"
        for scope in ([], ["other"]):
            with iq:
                iq.execute(sql, (json.dumps(scope),))
            with _refuses(422, "issuer_scope_mismatch"):
                docs.pin_note_document(stores, evidence, pin)
        with iq:
            iq.execute("UPDATE sessions SET idea_id=? WHERE id=?", (pin.note_id, sid))
            iq.execute(sql, ('["id:acme"]',))
        first = docs.pin_note_document(stores, evidence, pin)
        assert docs.pin_note_document(stores, evidence, pin) == first | {"replayed": True}
        with _refuses(409, "operation_conflict"):
            docs.pin_note_document(stores, evidence, replace(pin, role="historical_comparison"))
    assert wave.post(path + "/publish", request, status=409) == {"error": "revision_conflict"}
    data = _index(wave, private=True)
    claim = proof._claims(claims.PinnedRun(data.run_folder, data.run_digest))[0]
    proof._save(wave, path, (claim,))
    with _stores(wave) as stores:
        doc_id = docs.register_version(stores, evidence, _executed(data))["doc_id"]
        second = replace(pin, doc_id=doc_id, expected_rev=first["rev"], operation_id="switch")
        with _refuses(422, "invalid_claim_binding"):
            docs.pin_note_document(stores, evidence, replace(second, claim_id="missing"))
        second = replace(second, claim_id=claim.id)
        with _refuses(403, "source_access_denied"):
            docs.pin_note_document(stores, evidence, second)
        proof._deal(wave, wave.owner.id)
        with monkeypatch.context() as patch, _refuses(503, "authority_unavailable"):
            patch.delenv(AUTHORITY_ENV)
            docs.pin_note_document(stores, evidence, second)
        assert docs.pin_note_document(stores, evidence, second)["rev"] == first["rev"] + 1
    assert wave.rows("SELECT doc_id, role, claim_id FROM note_doc_pins") == [
        (second.doc_id, "current_basis", claim.id)
    ]
    assert wave.rows("SELECT label FROM sessions WHERE id=?", sid) == [("private",)]
    assert wave.rows("SELECT mnpi_label FROM research_notes") == [("private",)]


def _freeze(wave: Wave, pin: docs.PinInput) -> None:
    # PR-5 writes this snapshot during publication. Seed that handoff without changing 40B.
    with _stores(wave) as (iq, _), iq:
        sql = """INSERT INTO monitoring_publish_ops
                 SELECT ?, 'publish', '[]', json_group_array(json_object('doc_id', doc_id,
                 'issuer_id', issuer_id, 'instrument_id', instrument_id, 'role', role,
                 'claim_id', claim_id)), 0, ?, ? FROM note_doc_pins WHERE note_id = ?"""
        iq.execute(sql, (pin.note_id, proof._AT, proof._AT, pin.note_id))


def _context(stores: docs.Stores, evidence: EvidenceConfig) -> rights.RightsContext:
    access = partial(rights.attachments_authorized, *stores, policy=AccessPolicy())
    return rights.RightsContext(*stores, evidence, access)


def _lose_access(wave: Wave, fault: str, admin: int) -> None:
    label = "private" if fault in _LOSSES else "public"
    with proof._library(wave) as db, db:
        db.execute("UPDATE runs SET case_kind = ? WHERE folder = 'P40A'", (label,))
    if fault in ("grant", "stored", "library"):
        with _host(wave) as host, host:
            entitlements.revoke_entitlement(host, "acme", admin)
    elif fault in ("owner", "revoked"):
        _revoke(wave, wave.owner.id if fault == "owner" else admin, "ACME")
    elif fault == "licence":
        _set_licences(wave, '{"run:P40A": {"revoked": true}}')
    elif fault == "seal":
        next(Layout(wave.root).runs.glob("P40A/delivery-*.json")).unlink()


@pytest.mark.parametrize(
    "fault",
    [*_LOSSES, "stored", "library", "library-entitled"]
    + [f"{fault}.A" for fault in (*_LOSSES, "library", "authority", "owner", "revoked")],
)
def test_doc_only_edition_rights(case: Case, fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    wave, evidence = case
    fault, _, window = fault.partition(".")
    path, request, pin = _draft(case, private=fault == "stored")
    owner, admin = wave.owner.id, proof._other_id(wave)
    for reader in (owner, admin):
        proof._deal(wave, reader)
    with _stores(wave) as stores:
        rev = docs.pin_note_document(stores, evidence, pin)["rev"]
        ctx = _context(stores, evidence)
        assert rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))["display"]
    request |= {"rev": rev, "intended_audience": [admin] if fault == "owner" else [owner, admin]}
    _freeze(wave, pin)
    if window:
        proof._interrupt(wave, monkeypatch, path, request, window="A")
    else:
        wave.post(path + "/publish", request)
        assert _get(wave, path, token=wave.other)["id"] == pin.note_id
    _lose_access(wave, fault, admin)
    if fault in ("library", "library-entitled", "authority"):
        index = library_store.db_path(evidence.layout.engine / "library")
        unavailable = wave.authority if fault == "authority" else index
        moved = unavailable.rename(unavailable.with_suffix(".unavailable"))
        if window:
            assert wave.post(path + "/publish", request, status=422) == {
                "error": "resolver_unavailable"
            }
            moved.rename(unavailable)
            assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
            return
    with _stores(wave) as (iq, host):
        ctx = _context((iq, host), evidence)
        op, note = notes.publication_operation(iq, pin.note_id), notes._note(iq, pin.note_id)
        assert op is not None and note is not None
        assert not rights.source_independent(iq, host, note, op)
        if fault.startswith("library"):
            with _refuses(422, "resolver_unavailable"):
                rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))
        else:
            assert not rights.draft_doc_pin_rights(ctx, pin.note_id, (admin,))["display"]
        search = partial(rights.listed_source_display, ctx, admin)
        assert not notes.search(iq, host, "refinancing", actor_id=admin, source_check=search)
    if window:
        recovered = wave.post(path + "/publish", request)
        assert recovered["publicationStatus"] == "publication_recorded_delivery_withheld"
        return
    proof._deny_other(wave, path)
    hidden = {"error": "not_found"}
    assert _deliver(wave, path, "blocked", admin, status=404, token=wave.other) == hidden
    assert wave.post(path + "/export", _EXPORT, status=404, token=wave.other) == hidden
    status = 404 if fault in ("grant", "stored", "library") else 200
    body = wave.post(path + "/withdraw", {"rev": rev + 1}, token=wave.other, status=status)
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
        iq.execute(damage, {"doc": pin.doc_id})
        assert rights._load_frozen_doc_pins(iq, pin.note_id) == (False, [])


@pytest.mark.parametrize(
    "entry", ["register_version", "register_alias", "register_replacement", "pin_note_document"]
)
def test_monitoring_write_switch_at_transaction_boundary(case: Case, entry: str) -> None:
    wave, evidence = case
    with _stores(wave) as stores:
        sql = "INSERT INTO adm_settings VALUES ('iq_monitoring_writes_enabled','false',NULL,?)"
        disable = partial(stores[1].execute, sql, (proof._AT,))
        stores[0].set_trace_callback(lambda stmt: disable() if stmt == "BEGIN IMMEDIATE" else None)
        data = _index(wave) if entry == "register_version" else None
        args = (evidence, data) if entry in ("register_version", "pin_note_document") else (data,)
        with _refuses(503, "monitoring_writes_disabled"):
            getattr(docs, entry)(stores, *args)
