"""Causal 40A evidence, projection, visibility, and cross-store recovery tests."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from threading import Barrier, Event

import pytest
from test_iq_10b_e2e_controls import Wave
from test_iq_40a_publication_authority import _ACTIVATION, _create, _host, configure

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import SignalAuthorityRevoked
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    claims,
    edition_rights,
    file_classifier,
    install,
    memory,
    notes,
    publication_authority,
    publication_service,
    release,
    theme_claims,
    theme_evidence,
    typed_results,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.owners import cpos_history
from deploy_workflow.storage_core import fact_publisher, reconciler
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, AuthorityUnavailableError
from deploy_workflow.storage_core.publications import DealEntitlementDto
from deploy_workflow.storage_core.shared_catalog import SHARED_CATALOG_FILE, open_shared_catalog
from proof import iq_seed
from react_frontend import admission, iq, iq_chat, library, routes_notes

pytest_plugins = ["test_iq_10b_e2e_controls"]

_ISSUER = "acme"
_AT = "2026-12-22T00:00:00+00:00"
_NOTE = {"issuer_id": _ISSUER, "text": "Acme refinancing outlook."}
_SEAL = {
    "signal_authority_schema": "signal_authority/1",
    "signal_authority": {"schema": "signal_authority/1", "signal_store_id": None, "items": []},
}
_DELIVERY_RECEIPT = json.dumps(_SEAL | {"files": {}}, sort_keys=True).encode()
_DELIVERY = sha256(_DELIVERY_RECEIPT).hexdigest()
_SYNTHESIS = "The cohort median 4.35x is the benchmark."
_SYNTHESIS_OMISSION = (
    "Synthesis text omitted from eligible-rows-only publication "
    "(cohort medians are outside v2 policy)."
)


def _library(wave, *, create=False):
    return closing(library_store.open_db(Layout(wave.root).engine / "library", create=create))


def _seal(wave, folder, *, released=True, delivery=_DELIVERY):
    run = Layout(wave.root).runs / folder
    run.mkdir(parents=True, exist_ok=True)
    manifest = json.dumps(_SEAL if released else {}, sort_keys=True).encode()
    digest = sha256(manifest).hexdigest()
    (run / f"delivery-{digest}.json").write_bytes(manifest)
    delivery_dir = run / "deliveries" / "fixture"
    delivery_dir.mkdir(parents=True, exist_ok=True)
    (delivery_dir / "delivery.json").write_bytes(_DELIVERY_RECEIPT)
    receipt = json.dumps(
        {
            "kind": "cpos-markdown-delivery/1",
            "delivery_manifest_sha256": digest,
            "delivery_sha256": delivery,
            "delivery_id": delivery_dir.name,
        }
    ).encode()
    stamp = sha256(receipt).hexdigest()
    (run / f"completed-{stamp}.json").write_bytes(receipt)
    return digest, stamp


def seal_indexed_runs(wave):
    """Attach valid run seals to the synthetic comparison library's existing delivery identities."""
    with _library(wave) as db, db:
        for folder, delivery in db.execute("SELECT folder, delivery_sha256 FROM runs"):
            digest, stamp = _seal(wave, folder, delivery=delivery)
            db.execute(
                "UPDATE runs SET manifest_sha256=?, completion_sha256=? WHERE folder=?",
                (digest, stamp, folder),
            )


def _indexed_run(wave, *, private=False, withheld=False, released=True):
    folder = "P40A"
    digest, stamp = _seal(wave, folder, released=released)
    row = library_store.RunRow(
        folder=folder,
        run_key=folder,
        issuer_key="id:acme",
        issuer_id="acme",
        issuer_name="Acme",
        case_kind="private" if private else "public",
        publication_verified=1,
        latest=1,
        delivery_sha256=_DELIVERY,
        workflow_sha256=digest,
        completion_sha256=stamp,
        manifest_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json="{}",
        run_summary_json=json.dumps({"forecastWithheld": withheld}),
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at=_AT,
    )
    with _library(wave, create=True) as db:
        library_store.upsert_runs_atomic(
            db,
            upserts=[library_store.RunWrite(row, {})],
            remove_folders=[],
            meta_updates={},
        )
    return claims.PinnedRun(folder, digest)


def _facts(db, pin, *, private=False, module="CP-1"):
    table = "private_lib_facts" if private else "public_lib_facts"
    db.executemany(
        f"""INSERT INTO {table} (issuer_id, run_folder, run_digest, module, metric_key,
            period, value_exact, unit, currency, lifecycle, source_locator, updated_at)
            VALUES (?, ?, ?, ?, 'leverage', 'FY26', ?, 'x', 'USD', 'published', ?, ?)""",
        (
            (_ISSUER, pin.run_id, pin.digest, module, value, address, _AT)
            for address, value in (("row-1", "4.2"), ("row-2", "3.8"))
        ),
    )


def _claims(pin):
    metadata = {"currency": "USD", "period_kind": "FY", "run_folder": pin.run_id}
    return (
        claims.Sourced(
            "a",
            pin,
            "row-1",
            _ISSUER,
            "leverage",
            "FY26",
            "x",
            "4.2",
            display_text="4.2x",
            **metadata,
        ),
        claims.Sourced(
            "b",
            pin,
            "row-2",
            _ISSUER,
            "leverage",
            "FY26",
            "x",
            "3.8",
            display_text="3.8x",
            **metadata,
        ),
        claims.Derived(
            "multiple",
            "ratio",
            ("a", "b"),
            _ISSUER,
            "leverage",
            ("FY26",),
            claims.RATIO_UNIT,
            "1.1053",
            display_text="1.1053x",
            operand_roles=("numerator", "denominator"),
            **metadata,
        ),
    )


def _save(wave, path, saved, *, metric=None):
    with wave.deps.store.write() as db:
        version_id = db.execute(
            "SELECT id FROM thesis_versions WHERE idea_id=?", (int(path.rsplit("/", 1)[1]),)
        ).fetchone()[0]
        rows = tuple(
            theme_evidence.ThemeClaim(claim, "id:acme", metric, None, None) for claim in saved
        )
        theme_claims.save(db, version_id, rows)
        assert theme_claims.read(db, version_id) == rows


def _other_id(wave):
    with closing(store.open_db(wave.accounts)) as db:
        account = sessions.session_account(db, wave.other, now=datetime.now(UTC))
        assert account is not None
        return account.id


def _activate(wave, monkeypatch, *, catalog=None, include_other=True):
    key = configure(wave, monkeypatch, catalog=catalog)
    readers = [wave.owner.id]
    if include_other:
        readers.append(_other_id(wave))
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], readers))


@pytest.mark.parametrize(
    "failure",
    [
        None,
        "value",
        "ratio",
        "forecast",
        "ambiguous",
        "unreleased",
        "library",
        "catalog",
        "authority",
    ],
)
def test_ex_40a_05_verified_facts_and_availability(wave, tmp_path, monkeypatch, failure):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    pin = _indexed_run(wave, withheld=failure == "forecast", released=failure != "unreleased")
    with closing(open_shared_catalog(catalog)) as db, db:
        _facts(db, pin, module="CP-2G" if failure == "forecast" else "CP-1")
        if failure == "ambiguous":
            _facts(db, pin)
    path, request = _create(wave, **_NOTE)
    saved = list(_claims(pin))
    if failure == "value":
        saved[0] = replace(saved[0], value="3.1", display_text="3.1x")
    if failure == "ratio":
        saved[2] = replace(saved[2], result="1.2053", display_text="1.2053x")
    _save(wave, path, saved)
    unavailable = {
        "library": library_store.db_path(Layout(wave.root).engine / "library"),
        "catalog": catalog / SHARED_CATALOG_FILE,
        "authority": wave.authority,
    }
    if failure in unavailable:
        file = unavailable[failure]
        file.rename(file.with_suffix(".unavailable"))
    preview = wave.post(path + "/publish-preview", request)
    if failure is None:
        assert preview["eligible"] and preview["resolverStatus"] == "ready"
        assert [row["status"] for row in preview["claims"]] == ["verified"] * 3
        assert [row["label"] for row in preview["claims"]] == ["4.2x", "3.8x", "1.1053x"]
        published = wave.post(
            path + "/publish", request | {"preview_digest": preview["previewDigest"]}
        )
        assert (
            published["publicationReceipt"]["trace"]["contentDigest"]
            == preview["trace"]["contentDigest"]
        )
    else:
        expected = (
            "resolver_unavailable"
            if failure in unavailable
            else "ambiguous_source"
            if failure == "ambiguous"
            else "provenance_mismatch"
        )
        assert not preview["eligible"]
        if failure in unavailable:
            assert preview["resolverStatus"] == "unavailable"
        assert wave.post(path + "/publish", request, status=422) == {"error": expected}
        assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]


def _deal(wave, reader):
    with _host(wave) as db, db:
        entitlements.grant_entitlement(
            db,
            DealEntitlementDto(_ISSUER, reader, "private_read", wave.owner.id, _AT),
        )


@pytest.mark.parametrize("failure", [None, "public", "grant", "revoked"])
def test_ex_40a_06_private_facts_use_intended_audience(wave, monkeypatch, failure):
    _activate(wave, monkeypatch)
    pin = _indexed_run(wave, private=True)
    with _host(wave) as db, db:
        _facts(db, pin, private=True)
    path, request = _create(
        wave, **_NOTE, mnpi_label="public" if failure == "public" else "private"
    )
    _save(wave, path, _claims(pin))
    _deal(wave, wave.owner.id)
    other = _other_id(wave)
    if failure != "grant":
        _deal(wave, other)
    if failure == "revoked":
        raw = json.loads(wave.authority.read_text())
        raw["revoked_grants"] = [{"actor_id": other, "issuer_id": _ISSUER}]
        wave.authority.write_text(json.dumps(raw))
    request |= {"intended_audience": [wave.owner.id, other]}
    if failure is None:
        assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
        assert wave.call("GET", "/iq" + path, token=wave.other)["status"] == "published"
    else:
        assert wave.post(path + "/publish", request, status=422) == {"error": "mnpi_breach"}


@pytest.mark.parametrize(
    "state", ["published", "draft", "withdrawn", "superseded", "hash", "run", "manifest", "mnpi"]
)
def test_ex_40a_07_checks_linked_snapshot(wave, monkeypatch, state):
    _activate(wave, monkeypatch)
    pin = _indexed_run(wave)
    assert pin.digest != _DELIVERY
    if state == "manifest":
        with _library(wave) as db, db:
            db.execute("UPDATE runs SET manifest_sha256=?", ("e" * 64,))
    path, request = _create(wave, **_NOTE)
    html = "f" * 64
    lifecycle = state if state in ("draft", "withdrawn", "superseded") else "published"
    with _host(wave) as db, db:
        db.execute(
            """INSERT INTO deliv_revisions VALUES
               ('1', ?, ?, ?, ?, ?, 'issuer', ?, 0, 1, NULL, '{}', ?, ?)""",
            (
                _ISSUER,
                pin.run_id,
                pin.digest if state == "run" else _DELIVERY,
                wave.owner.id,
                "private" if state == "mnpi" else "public",
                lifecycle,
                html,
                _AT,
            ),
        )
    note_id = int(path.rsplit("/", 1)[1])
    with wave.deps.store.write() as db:
        db.execute(
            """UPDATE research_notes SET snapshot_revision_id='1', snapshot_html_sha256=?
                      WHERE idea_id=?""",
            ("c" * 64 if state == "hash" else html, note_id),
        )
    if state == "published":
        receipt = wave.post(path + "/publish", request)["publicationReceipt"]
        assert receipt["trace"]["pins"] == [{"run_id": pin.run_id, "digest": pin.digest}]
    else:
        expected = "mnpi_breach" if state == "mnpi" else "unverified_snapshot"
        assert wave.post(path + "/publish", request, status=422) == {"error": expected}


def _comparison_note(wave, monkeypatch, *, variant="direct", public=False, definition=None):
    from test_iq_30a_cohort_compare import _body
    from test_iq_30b_keep_compare import _direct, _kept, seal_comparison_facts

    catalog = wave.root.parent / "catalog"
    runs = tuple(iq_seed._Run(f"{letter}1", f"ISS-{letter}", letter) for letter in "ABCDEF")
    monkeypatch.setitem(iq_seed._SCENARIOS, "40a-comparison", runs)
    key = configure(wave, monkeypatch, scenario="40a-comparison", catalog=catalog)
    with _host(wave) as db, db:
        db.execute(
            "INSERT INTO adm_settings VALUES ('iq_note_writes_enabled', 'true', NULL, ?)", (_AT,)
        )
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], [wave.owner.id]))
    seal_comparison_facts(wave, catalog)
    with closing(open_shared_catalog(catalog)) as db, db:
        db.execute("UPDATE public_lib_facts SET currency='USD' WHERE run_folder='C1'")
    body = _body()
    if definition is not None:
        body["target"]["definition"] = definition
    for row in body["observations"]:
        row.update(currency="USD", source_ref=f"{row['issuer_name']}1#net_leverage")
        if definition is not None and row["definition"] == "net":
            row["definition"] = definition
    sid = wave.session()
    created, keep = _direct(wave, sid, body=body)
    if variant != "direct":
        matrix = created["comparison"]
        with wave.deps.store.write() as db:
            direct = json.loads(
                db.execute(
                    "SELECT source_pins_json FROM typed_results WHERE id=?", (created["resultId"],)
                ).fetchone()[0]
            )
            payload = {
                "cohortMembers": matrix["cohortMembers"],
                "answer": "The cohort median 4.35x is the benchmark.",
                "parentResults": [
                    {
                        "topicKey": "id:iss-a",
                        "stepId": "W-A",
                        "resultId": created["resultId"],
                        "answer": "The cohort median 4.35x was reported.",
                    }
                ],
                "orderOfNames": {"entryId": 1, "text": "A, B, C, D, E, F"},
            }
            if variant == "joint":
                payload["comparison"] = matrix
            result = typed_results.ResultInput(sid, "comparison", payload, direct, step_id="W-J")
            joint = typed_results.record_result(db, result, edges=(), now=datetime.now(UTC))
        keep |= {"source_result_id": joint}
    kept, saved = _kept(wave, keep | {"mnpi_label": "public"} if public else keep)
    note = kept["note"]
    return f"/notes/{note['id']}", note, saved, catalog


@pytest.mark.parametrize("case", ["definition", "accepted_claim", "unreadable", "clean"])
def test_public_publication_blocks_mnpi_markers_in_structured_attachments_and_claims(
    wave: Wave, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    marker = "CONFIDENTIAL"
    if case == "accepted_claim":
        _activate(wave, monkeypatch)
        path, request = _create(wave, **_NOTE, mnpi_label="public")
        claim = claims.Accepted("analyst", f"{marker} refinancing assessment.", wave.owner.id)
        _save(wave, path, (claim,), metric="refinancing")
        note = wave.call("GET", "/iq" + path)
    else:
        definition = f"{marker} net leverage definition" if case == "definition" else "net"
        path, note, saved, _ = _comparison_note(
            wave, monkeypatch, public=True, definition=definition
        )
        assert saved["structured"]["basis"]["definition"] == definition
        request = {"rev": note["rev"], "eligible_rows_only": True}
    assert note["mnpi_label"] == "public"
    assert marker not in note["title"] and marker not in note["text"]
    if case == "unreadable":
        classify = file_classifier.classify_bytes
        monkeypatch.setattr(
            file_classifier, "classify_bytes", lambda name, body: classify(name, body + b"\xff")
        )

    preview = wave.post(path + "/publish-preview", request)
    if case == "clean":
        assert preview["eligible"]
        published = wave.post(
            path + "/publish", request | {"preview_digest": preview["previewDigest"]}
        )
        assert published["publicationStatus"] == "published"
        return
    assert not preview["eligible"]
    assert [reason["code"] for reason in preview["blockingReasons"]] == ["mnpi_breach"]
    assert wave.post(path + "/publish", request, status=422) == {"error": "mnpi_breach"}
    assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]


def test_public_eligible_rows_only_blocks_mnpi_in_omitted_claim(wave, monkeypatch):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE, mnpi_label="public")
    request |= {"eligible_rows_only": True}
    label = "CONFIDENTIAL leverage"
    claim = claims.Derived("calculation", "median", (), _ISSUER, label, ("FY26",), "x", "4.2")
    _save(wave, path, (claim,))

    preview = wave.post(path + "/publish-preview", request)
    assert preview["claims"] == []
    assert preview["omittedOperations"] == [
        {"id": "calculation", "operation": "median", "label": label}
    ]
    assert preview["eligible"] is False
    assert [reason["code"] for reason in preview["blockingReasons"]] == ["mnpi_breach"]
    assert wave.post(path + "/publish", request, status=422) == {"error": "mnpi_breach"}
    assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]


def test_public_publication_blocks_mnpi_in_verified_source_address(wave, tmp_path, monkeypatch):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    pin = _indexed_run(wave)
    address = "CONFIDENTIAL row-1"
    with closing(open_shared_catalog(catalog)) as db, db:
        _facts(db, pin)
        db.execute(
            "UPDATE public_lib_facts SET source_locator=? WHERE source_locator='row-1'",
            (address,),
        )
    path, request = _create(wave, **_NOTE, mnpi_label="public")
    _save(wave, path, (replace(_claims(pin)[0], address=address),))

    preview = wave.post(path + "/publish-preview", request)
    assert [row["status"] for row in preview["claims"]] == ["verified"]
    assert preview["eligible"] is False
    assert [reason["code"] for reason in preview["blockingReasons"]] == ["mnpi_breach"]
    assert wave.post(path + "/publish", request, status=422) == {"error": "mnpi_breach"}
    assert wave.rows("SELECT COUNT(*) FROM pub_operations") == [(0,)]


def test_public_publication_scans_duplicate_prose_as_separate_fields(wave, monkeypatch):
    _activate(wave, monkeypatch)
    text = "Side businesses remain private"
    path, request = _create(wave, issuer_id=_ISSUER, text=text, mnpi_label="public")

    preview = wave.post(path + "/publish-preview", request)
    assert preview["eligible"] is True
    request |= {"preview_digest": preview["previewDigest"]}
    published = wave.post(path + "/publish", request)
    assert published["publicationStatus"] == "published"
    assert published["text"] == text


@pytest.mark.parametrize("variant", ["direct", "joint"])
def test_ex_40a_08_09_immutable_renderer_projection(wave, monkeypatch, variant):
    path, note, saved, _ = _comparison_note(wave, monkeypatch, variant=variant)
    assert saved["variant"] == variant
    params = {"rev": note["rev"], "operation_id": "kept-comparison"}
    blocked = wave.post(path + "/publish-preview", params)
    assert not blocked["eligible"] and blocked["canPreviewEligibleRowsOnly"]
    operations = ["joint_synthesis", "median"] if variant == "joint" else ["median"]
    assert [item["operation"] for item in blocked["unsupportedOperations"]] == operations
    assert wave.post(path + "/publish", params, status=422)["error"] == "unsupported_operation"
    original = wave.rows("SELECT structured_json, claim_binding_json FROM note_entry_results")
    params |= {"eligible_rows_only": True}
    preview = wave.post(path + "/publish-preview", params)
    assert preview["eligible"] and preview["omittedOperations"]
    assert wave.call("GET", "/iq" + path)["entries"][0]["typed_result"] == saved
    edition = wave.post(path + "/publish", params | {"preview_digest": preview["previewDigest"]})
    expected = deepcopy(saved)
    matrix = expected["structured"]
    if variant == "joint":
        omission = (
            "Synthesis text omitted from eligible-rows-only publication "
            "(cohort medians are outside v2 policy)."
        )
        matrix["answer"] = omission
        matrix["parentResults"][0]["answer"] = omission
        expected["claimBinding"]["parentResults"][0]["answer"] = omission
        assert "cohort median 4.35x" not in json.dumps(edition)
        matrix = matrix["comparison"]
    for group in ("subjectIncluded", "peersOnly"):
        matrix[group] |= {
            "median": None,
            "withheld": True,
            "withheldReason": (
                "Omitted from eligible-rows-only publication (median is outside v2 policy)"
            ),
        }
        del expected["claimBinding"][group]["median"]
    expected["claimBinding"]["omittedOperations"] = operations
    assert edition["entries"][0]["typed_result"] == expected
    assert wave.call("GET", "/iq" + path)["entries"] == edition["entries"]
    assert (
        wave.rows("SELECT structured_json, claim_binding_json FROM note_entry_results") == original
    )
    [(projection,)] = wave.rows("SELECT projection_json FROM pub_operations")
    assert json.loads(projection)["entries"][0]["typed_result"] == expected
    successor = wave.post(
        "/notes",
        {"title": "Successor", "text": note["text"], "supersedes_id": note["id"]},
        status=201,
    )
    assert successor["entries"][0]["typed_result"] == expected


def test_joint_answers_without_a_comparison_require_eligible_only(wave, monkeypatch):
    path, note, saved, _ = _comparison_note(wave, monkeypatch, variant="joint_without_comparison")
    assert saved["variant"] == "joint" and saved["structured"]["comparison"] is None
    binding = saved["claimBinding"] | {"audit": {"copy": {"answer": "median 4.35x"}}}
    with wave.deps.store.write() as db:
        db.execute("UPDATE note_entry_results SET claim_binding_json=?", (json.dumps(binding),))
    request = {"rev": note["rev"], "operation_id": "joint-synthesis"}
    refused = wave.post(path + "/publish", request, status=422)
    assert refused["error"] == "unsupported_operation"
    assert refused["canPreviewEligibleRowsOnly"]
    assert [item["operation"] for item in refused["unsupportedOperations"]] == ["joint_synthesis"]
    published = wave.post(path + "/publish", request | {"eligible_rows_only": True})
    [entry] = published["entries"]
    typed = entry["typed_result"]
    omitted = (
        "Synthesis text omitted from eligible-rows-only publication "
        "(cohort medians are outside v2 policy)."
    )
    assert typed["structured"]["answer"] == omitted
    assert typed["structured"]["parentResults"][0]["answer"] == omitted
    assert typed["claimBinding"]["parentResults"][0]["answer"] == omitted
    assert typed["claimBinding"]["audit"]["copy"]["answer"] == omitted
    assert typed["claimBinding"]["omittedOperations"] == ["joint_synthesis"]


def _migrate_message_keep(wave, note, saved, *passages, payload=None, text=None):
    from test_iq_10d_http_and_10c_return import _answer

    [entry] = note["entries"]
    sid = entry["source_session_id"]
    message = _answer(wave, sid=sid, body=" and ".join(passages))["source_message_id"]
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET message_id=? WHERE id=?", (message, saved["resultId"]))
        if payload is not None:
            db.execute(
                "UPDATE typed_results SET payload_json=? WHERE id=?",
                (json.dumps(payload), saved["resultId"]),
            )
        db.execute(
            "UPDATE note_entries SET source_message_id=?, body=? WHERE id=?",
            (message, passages[0], entry["id"]),
        )
        db.execute("DELETE FROM note_entry_results WHERE entry_id=?", (entry["id"],))
        db.executemany(
            """INSERT INTO note_entries (note_id, version_id, author_id, source_session_id,
               source_message_id, source_label, verification_state, body, created_at)
               SELECT note_id, version_id, author_id, source_session_id, source_message_id,
               source_label, verification_state, ?, created_at FROM note_entries WHERE id=?""",
            [(body, entry["id"]) for body in passages[1:]],
        )
        db.execute(
            "UPDATE thesis_versions SET text=? WHERE idea_id=? AND n=(SELECT MAX(n) "
            "FROM thesis_versions WHERE idea_id=?)",
            (text or "Review " + " and ".join(passages), note["id"], note["id"]),
        )
    return message


@pytest.mark.parametrize("with_comparison", [False, True])
def test_migrated_joint_message_keep_blocks_synthesis_and_redacts_eligible_only(
    wave, monkeypatch, with_comparison
):
    variant = "joint" if with_comparison else "joint_without_comparison"
    path, note, saved, _ = _comparison_note(wave, monkeypatch, variant=variant, public=True)
    message = _migrate_message_keep(wave, note, saved, _SYNTHESIS)
    [draft] = wave.call("GET", "/iq" + path)["entries"]
    assert draft["source_message_id"] == message and "typed_result" not in draft
    request = {"rev": note["rev"], "operation_id": "migrated-joint"}

    blocked = wave.post(path + "/publish-preview", request)
    assert not blocked["eligible"] and blocked["canPreviewEligibleRowsOnly"]
    expected = ["joint_synthesis", "median"] if with_comparison else ["joint_synthesis"]
    assert [item["operation"] for item in blocked["unsupportedOperations"]] == expected
    refused = wave.post(path + "/publish", request, status=422)
    assert refused["error"] == "unsupported_operation"
    assert all(_SYNTHESIS not in json.dumps(body) for body in (blocked, refused))

    request |= {"eligible_rows_only": True}
    check = wave.post(path + "/publish-preview", request)
    assert check["eligible"]
    request |= {"preview_digest": check["previewDigest"]}
    _interrupt(wave, monkeypatch, path, request, window="A")
    pending = wave.call("GET", "/iq" + path)
    published = wave.post(path + "/publish", request)
    assert published["status"] == published["publicationStatus"] == "published"
    assert published["replayed"]
    assert published["entries"] == pending["entries"] == [draft | {"body": _SYNTHESIS_OMISSION}]
    assert published["text"] == pending["text"] == "Review " + _SYNTHESIS_OMISSION
    omitted = published["publicationReceipt"]["omittedOperations"]
    assert omitted[0]["label"] == "Kept joint cohort synthesis."
    [(projection, omissions)] = wave.rows(
        "SELECT projection_json, omissions_json FROM pub_operations"
    )
    assert all(_SYNTHESIS not in body for body in (json.dumps(published), projection, omissions))
    assert wave.rows("SELECT body FROM note_entries") == [(_SYNTHESIS,)]
    successor = wave.post(
        "/notes",
        {"title": "Successor", "text": published["text"], "supersedes_id": note["id"]},
        status=201,
    )
    [entry] = successor["entries"]
    assert entry["body"] == _SYNTHESIS_OMISSION and entry["source_message_id"] == message
    assert _SYNTHESIS not in json.dumps(successor)
    layout = Layout(wave.root)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(layout, runs.Record("C1", "full", "C1", "running", _AT))
    wave.call("GET", f"/iq/notes/{successor['id']}", status=404)


@pytest.mark.parametrize("case", ["spans", "pending", "non_dict", "malformed_json"])
def test_migrated_joint_message_keep_guards_spans_pending_and_corrupt_payload(
    wave, monkeypatch, case
):
    path, note, saved, _ = _comparison_note(
        wave, monkeypatch, variant="joint_without_comparison", public=True
    )
    request = {"rev": note["rev"], "operation_id": "migrated-joint-guard"}
    pending = None if case == "spans" else {"state": "pending"}
    _migrate_message_keep(
        wave, note, saved, "cohort", "medians", payload=pending, text="Review cohort and medians."
    )
    check = wave.post(path + "/publish-preview", request)
    if case == "spans":
        assert not check["eligible"]
        published = wave.post(path + "/publish", request | {"eligible_rows_only": True})
        assert published["text"] == f"Review {_SYNTHESIS_OMISSION} and {_SYNTHESIS_OMISSION}."
        assert [entry["body"] for entry in published["entries"]] == [_SYNTHESIS_OMISSION] * 2
        return
    assert check["eligible"] and not check["unsupportedOperations"]
    if case == "pending":
        return

    _interrupt(wave, monkeypatch, path, request, window="A")
    with wave.deps.store.write() as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(
            "UPDATE typed_results SET payload_json=? WHERE id=?",
            ("[]" if case == "non_dict" else "{", saved["resultId"]),
        )
    assert wave.post(path + "/publish", request, status=422) == {"error": "provenance_mismatch"}
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]


@pytest.mark.parametrize(
    ("case", "endpoint"),
    [
        ("reordered_overlap", "publish"),
        ("unmatchable_span", "publish-preview"),
        ("unmatchable_span", "publish"),
    ],
)
def test_migrated_joint_overlapping_spans_assign_completely_or_fail_closed(
    wave, monkeypatch, case, endpoint
):
    path, note, saved, _ = _comparison_note(
        wave, monkeypatch, variant="joint_without_comparison", public=True
    )
    if case == "reordered_overlap":
        passages = ("cohort", "cohort median 4.35x")
        text = "cohort median 4.35x and cohort"
    else:
        passages = ("cohort median", "median 4.35x")
        text = "cohort median 4.35x"
    _migrate_message_keep(wave, note, saved, *passages, text=text)
    request = {"rev": note["rev"], "operation_id": "overlapping-spans", "eligible_rows_only": True}

    if case == "unmatchable_span":
        response = wave.post(f"{path}/{endpoint}", request, status=422)
        assert response == {"error": "provenance_mismatch"}
        assert wave.rows("SELECT status FROM pub_operations") == []
        return

    published = wave.post(f"{path}/{endpoint}", request)
    [(projection,)] = wave.rows("SELECT projection_json FROM pub_operations")
    expected = f"{_SYNTHESIS_OMISSION} and {_SYNTHESIS_OMISSION}"
    assert published["text"] == json.loads(projection)["text"] == expected
    assert all("median 4.35x" not in body for body in (published["text"], projection))


@pytest.mark.parametrize("bad_payload", ["[]", "{"])
@pytest.mark.parametrize("endpoint", ["get-preview", "post-preview", "publish"])
def test_initial_preview_and_publish_fail_closed_on_corrupt_wj_payload(
    wave, monkeypatch, bad_payload, endpoint
):
    path, note, saved, _ = _comparison_note(
        wave, monkeypatch, variant="joint_without_comparison", public=True
    )
    _migrate_message_keep(wave, note, saved, _SYNTHESIS)
    with wave.deps.store.write() as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(
            "UPDATE typed_results SET payload_json=? WHERE id=?", (bad_payload, saved["resultId"])
        )

    request = {"rev": note["rev"], "operation_id": "corrupt-wj", "eligible_rows_only": False}
    if endpoint == "get-preview":
        query = f"rev={note['rev']}&eligible_rows_only=false"
        response = wave.call("GET", f"/iq{path}/publish-preview?{query}", status=422)
    else:
        action = "publish-preview" if endpoint == "post-preview" else "publish"
        response = wave.post(f"{path}/{action}", request, status=422)
    assert response == {"error": "provenance_mismatch"}
    assert wave.rows("SELECT status FROM pub_operations") == []


@pytest.mark.parametrize(
    ("basis", "eligible"),
    [
        ({"currency": "USD", "scale": "thousands"}, False),
        ({"currency": "EUR", "scale": "millions"}, False),
        ({"currency": None, "scale": "millions"}, False),
        ({"currency": " usd ", "scale": "millions"}, True),
    ],
)
def test_kept_figures_check_currency_and_scale_even_for_ratios(wave, monkeypatch, basis, eligible):
    path, note, saved, catalog = _comparison_note(wave, monkeypatch)
    matrix, binding = saved["structured"], saved["claimBinding"]
    matrix["basis"].update(basis, unit="USD millions")
    binding["basis"] = matrix["basis"]
    for row, claim in zip(matrix["rows"], binding["claims"], strict=True):
        if row["value"] is not None:
            row.update(unit="USD millions", value="120", display="120USD millions")
            claim.update(value=row["value"], display=row["display"])
    with closing(open_shared_catalog(catalog)) as db, db:
        db.execute("UPDATE public_lib_facts SET unit='USD millions', value_exact='120'")
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE note_entry_results SET structured_json=?, claim_binding_json=?",
            (json.dumps(matrix), json.dumps(binding)),
        )
    request = {"rev": note["rev"], "operation_id": "money-dimensions", "eligible_rows_only": True}
    if eligible:
        assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    else:
        assert wave.post(path + "/publish", request, status=422) == {"error": "provenance_mismatch"}


@pytest.mark.parametrize("variant", ["direct", "joint"])
@pytest.mark.parametrize("failure", ["value", "basis", "missing", "forecast", "private"])
def test_kept_comparison_requires_sealed_facts(wave, monkeypatch, variant, failure):
    path, note, saved, catalog = _comparison_note(
        wave, monkeypatch, variant=variant, public=failure == "private"
    )
    request = {"rev": note["rev"], "operation_id": "comparison-check", "eligible_rows_only": True}
    check_path = path + "/publish-preview"
    assert wave.post(check_path, request)["eligible"]
    if failure in ("value", "basis"):
        payload = saved["structured"]
        matrix = payload["comparison"] if variant == "joint" else payload
        binding = saved["claimBinding"]
        if failure == "value":
            changed = {"value": "999", "display": "999x"}
            matrix["rows"][0].update(changed)
            binding["claims"][0].update(changed)
        else:
            matrix["basis"]["unit"] = "USD"
            binding["basis"]["unit"] = "USD"
        with wave.deps.store.write() as db:
            db.execute(
                "UPDATE note_entry_results SET structured_json=?, claim_binding_json=?",
                (json.dumps(payload), json.dumps(binding)),
            )
    elif failure == "missing":
        with closing(open_shared_catalog(catalog)) as db, db:
            db.execute("DELETE FROM public_lib_facts WHERE run_folder='A1'")
    elif failure == "forecast":
        with _library(wave) as db, db:
            db.execute(
                "UPDATE runs SET run_summary_json=? WHERE folder='A1'",
                (json.dumps({"forecastWithheld": True}),),
            )
    else:
        with _library(wave) as db:
            digest = db.execute("SELECT manifest_sha256 FROM runs WHERE folder='A1'").fetchone()[0]
        with _host(wave) as db, db:
            db.execute(
                """INSERT INTO private_lib_facts (issuer_id, run_folder, run_digest, module,
                   metric_key, period, value_exact, unit, currency, lifecycle, source_locator,
                   updated_at) VALUES ('ISS-A', 'A1', ?, 'CP-1', 'net_leverage',
                   'LTM 2026-09-30', '4.2', 'x', 'USD', 'published', 'A1#net_leverage', ?)""",
                (digest, _AT),
            )
    reason = "mnpi_breach" if failure == "private" else "provenance_mismatch"
    preview = wave.post(check_path, request)
    assert not preview["eligible"]
    assert reason in {item["code"] for item in preview["blockingReasons"]}
    assert wave.post(path + "/publish", request, status=422) == {"error": reason}
    assert wave.rows("SELECT status FROM pub_operations") == []


def test_prose_patch_preserves_blocked_claims(wave, monkeypatch):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    claim = claims.Derived(
        "held-median", "median", ("source",), _ISSUER, "leverage", ("FY26",), "x", "4.2"
    )
    _save(wave, path, (claim,))
    preview = wave.post(path + "/publish-preview", request)
    assert not preview["eligible"]
    edited = wave.call("PATCH", "/iq" + path, {"rev": request["rev"], "text": "Revised prose."})
    request |= {"rev": edited["rev"]}
    edited_preview = wave.post(path + "/publish-preview", request)
    assert not edited_preview["eligible"]
    assert edited_preview["unsupportedOperations"] == preview["unsupportedOperations"]
    assert wave.post(path + "/publish", request, status=422)["error"] == "unsupported_operation"


@pytest.mark.parametrize("corrupt", [False, True])
def test_keep_append_preserves_blocked_claims(wave, monkeypatch, corrupt):
    from test_iq_10d_http_and_10c_return import _answer, _enable

    _activate(wave, monkeypatch)
    _enable(wave)
    path, request = _create(wave, **_NOTE)
    claim = claims.Derived("median", "median", (), _ISSUER, "leverage", ("FY26",), "x", "4.2")
    _save(wave, path, (claim,))
    blockers = wave.post(path + "/publish-preview", request)["unsupportedOperations"]
    assert [item["id"] for item in blockers] == ["median"]
    keep = _answer(wave) | {"operation_id": "append-passage", "expected_rev": request["rev"]}
    if corrupt:
        with wave.deps.store.write() as db:
            db.execute("UPDATE theme_claims SET body='{}' WHERE claim_id='median'")
        assert wave.post(path + "/keep", keep, status=422) == {"error": "provenance_mismatch"}
        assert wave.call("GET", "/iq" + path)["rev"] == request["rev"]
        assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(0,)]
        return
    kept = wave.post(path + "/keep", keep)["note"]
    preview = wave.post(path + "/publish-preview", request | {"rev": kept["rev"]})
    assert not preview["eligible"]
    assert preview["unsupportedOperations"] == blockers


@pytest.mark.parametrize("operation", ["median", "fitted_line", "scenario"])
def test_ex_40a_08_derived_claim_is_neither_converted_nor_published(wave, monkeypatch, operation):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    claim = claims.Derived("calculation", operation, (), _ISSUER, "leverage", ("FY26",), "x", "4.2")
    _save(wave, path, (claim,))
    assert wave.post(path + "/publish", request, status=422)["error"] == "unsupported_operation"
    assert (
        wave.post(path + "/publish", request | {"eligible_rows_only": True})["status"]
        == "published"
    )
    [(projection,)] = wave.rows("SELECT projection_json FROM pub_operations")
    assert json.loads(projection)["claims"] == []
    assert wave.rows("SELECT claim_id FROM theme_claims") == [("calculation",)]


def _lookup_search(wave, actor):
    with install.connect(wave.accounts / iq_store.FILE, "ro") as iq, _host(wave) as host:
        return notes.search(iq, host, "refinancing", actor_id=actor)


def _check_publication_readers(wave, actor, count):
    with install.connect(wave.accounts / iq_store.FILE, "ro") as iq, _host(wave) as host:
        assert len(tuple(library._note_editions(iq, host, actor))) == count
        assert len(memory.institutional_recall(iq, host, "refinancing", actor_id=actor)) == count


def _deny_other(wave, path):
    assert wave.call("GET", "/iq" + path, token=wave.other, status=404) == {"error": "not_found"}
    assert wave.call("GET", "/iq/notes", token=wave.other) == {"notes": []}
    assert _lookup_search(wave, _other_id(wave)) == ()


def test_ex_40a_10_exact_replay_and_visibility(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    path, request = _create(wave, **_NOTE)
    edition = wave.post(path + "/publish", request)
    assert not edition["replayed"]
    assert wave.post(path + "/publish", request) == edition | {"replayed": True}
    for options in ({"eligible_rows_only": True}, {"intended_audience": [_other_id(wave)]}):
        assert wave.post(path + "/publish", request | options, status=409) == {
            "error": "operation_conflict"
        }
    _deny_other(wave, path)
    _check_publication_readers(wave, _other_id(wave), 0)
    _check_publication_readers(wave, wave.owner.id, 1)
    assert len(_lookup_search(wave, wave.owner.id)) == 1
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 1


def test_actorless_fact_search_returns_legacy_editions_only(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    path, request = _create(wave, **_NOTE)
    edition = wave.post(path + "/publish", request)
    files = {
        "iq.db": wave.accounts / iq_store.FILE,
        "host_private.db": wave.host / "host_private.db",
        SHARED_CATALOG_FILE: wave.root / SHARED_CATALOG_FILE,
    }
    assert len(_lookup_search(wave, wave.owner.id)) == 1
    assert fact_publisher.read_notes(files, "refinancing") == []
    with (
        closing(sqlite3.connect(f"{files['iq.db'].as_uri()}?mode=ro", uri=True)) as iq_db,
        _host(wave) as db,
        db,
    ):
        iq_db.row_factory = sqlite3.Row
        db.row_factory = sqlite3.Row
        reconciler._purge_search(db, iq_db, "host_private")
        assert db.execute("SELECT note_id FROM fts_notes").fetchone()[0] == str(edition["id"])
    assert len(_lookup_search(wave, wave.owner.id)) == 1
    assert fact_publisher.read_notes(files, "refinancing") == []
    with wave.deps.store.write() as db:
        db.execute("DELETE FROM pub_operations WHERE note_id=?", (edition["id"],))
    assert [row["note_id"] for row in fact_publisher.read_notes(files, "refinancing")] == [
        str(edition["id"])
    ]


@pytest.mark.parametrize("directory", ["accounts", "host", "root"])
def test_private_edition_reads_reject_authority_inside_store(wave, monkeypatch, directory):
    _activate(wave, monkeypatch)
    other = _other_id(wave)
    _deal(wave, other)
    path, request = _create(wave, **_NOTE, mnpi_label="private")
    wave.post(path + "/publish", request | {"intended_audience": [wave.owner.id, other]})
    assert wave.call("GET", "/iq" + path, token=wave.other)["status"] == "published"
    assert len(_lookup_search(wave, other)) == 1
    context = library.LibraryContext(
        host_private_dir=wave.host,
        iq_db_path=wave.accounts / iq_store.FILE,
        accounts_dir=wave.accounts,
        viewer_user_id=other,
    )
    with _host(wave) as host:
        assert len(library._iq_editions(context, host, {}, wave.root)) == 1
    _check_publication_readers(wave, other, 1)
    inside = getattr(wave, directory) / "rights.json"
    wave.authority.rename(inside)
    monkeypatch.setenv(AUTHORITY_ENV, str(inside))
    assert wave.call("GET", "/iq" + path, token=wave.other, status=404) == {"error": "not_found"}
    with install.connect(wave.accounts / iq_store.FILE, "ro") as iq, _host(wave) as host:
        outside = (wave.accounts, wave.host, wave.root)
        assert notes.search(iq, host, "refinancing", actor_id=other, outside=outside) == ()
        assert library._iq_editions(context, host, {}, wave.root) == []
        extra = (wave.root,) if directory == "root" else ()
        recall = memory.institutional_recall(iq, host, "refinancing", actor_id=other, outside=extra)
        assert recall == ()


def _interrupt(wave, monkeypatch, path, request, *, window):
    def stop(*args, **kwargs):
        raise OSError("simulated publication interruption")

    with monkeypatch.context() as patch:
        if window == "A":
            patch.setattr(notes, "_record_publication", stop)
        else:
            patch.setattr(publication_service, "_set_operation_status", stop)
        assert wave.post(path + "/publish", request, status=503) == {"error": "notes_unavailable"}
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]


@pytest.mark.parametrize("window", ["A", "B"])
def test_ex_40a_11_crash_boundary_recovery(wave, monkeypatch, window):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    _interrupt(wave, monkeypatch, path, request, window=window)
    [(stamp,)] = wave.rows("SELECT published_at FROM pub_operations")
    edition = wave.call("GET", "/iq" + path)
    if window == "A":
        assert edition["publicationStatus"] == "publication_recorded_delivery_pending"
        assert edition["pendingOperationId"] == request["operation_id"]
        _deny_other(wave, path)
        _check_publication_readers(wave, wave.owner.id, 0)
    else:
        assert edition["publicationStatus"] == "published"
        assert len(_lookup_search(wave, _other_id(wave))) == 1
        _check_publication_readers(wave, _other_id(wave), 1)
    replay = wave.post(path + "/publish", request)
    assert replay["replayed"] and replay["publicationStatus"] == "published"
    assert replay["publicationReceipt"]["publishedAt"] == stamp
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM fts_notes").fetchone()[0] == 1


def test_recovery_withholds_on_external_issuer_revocation_and_retries_on_outage(
    wave: Wave, monkeypatch: pytest.MonkeyPatch
) -> None:
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE, mnpi_label="public")
    _interrupt(wave, monkeypatch, path, request, window="A")

    def unavailable(*args: object, **kwargs: object) -> bool:
        raise AuthorityUnavailableError("simulated author authority outage")

    with monkeypatch.context() as patch:
        patch.setattr(edition_rights, "author_source_revoked", unavailable)
        assert wave.post(path + "/publish", request, status=422) == {
            "error": "resolver_unavailable"
        }
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 0

    wave.grants(_ISSUER)
    held = wave.post(path + "/publish", request)
    assert held["publicationStatus"] == "publication_recorded_delivery_withheld"
    assert held["replayed"]
    assert wave.post(path + "/publish", request) == held
    assert wave.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 0


@pytest.mark.parametrize("change", ["rights", "withdrawal", "supersession"])
def test_ex_40a_12_delivery_is_withheld_after_intervention(wave, monkeypatch, change):
    _activate(wave, monkeypatch)
    other = _other_id(wave)
    _deal(wave, other)
    path, request = _create(wave, **_NOTE, mnpi_label="private")
    request |= {"intended_audience": [wave.owner.id, other]}
    _interrupt(wave, monkeypatch, path, request, window="A")
    if change == "rights":
        with _host(wave) as db, db:
            entitlements.revoke_entitlement(db, _ISSUER, other)
        held = wave.post(path + "/publish", request)
        assert held["publicationStatus"] == "publication_recorded_delivery_withheld"
        assert wave.post(path + "/publish", request) == held
    elif change == "withdrawal":
        wave.post(path + "/withdraw", {"rev": request["rev"] + 1})
    else:
        successor, next_request = _create(wave, **_NOTE, supersedes_id=int(path.rsplit("/", 1)[1]))
        wave.post(successor + "/publish", next_request)
    if change != "rights":
        assert wave.post(path + "/publish", request, status=409) == {"error": "revision_conflict"}
    with _host(wave) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM fts_notes WHERE note_id=?", (path.rsplit("/", 1)[1],)
            ).fetchone()[0]
            == 0
        )
    assert wave.rows(
        "SELECT status FROM pub_operations WHERE note_id=?", int(path.rsplit("/", 1)[1])
    ) == [("delivery_withheld",)]
    if change != "supersession":
        _deny_other(wave, path)
        _check_publication_readers(wave, wave.owner.id, 0)


def test_window_a_attachment_revocation_withholds_receipt_without_content(wave, monkeypatch):
    path, note, _, _ = _comparison_note(wave, monkeypatch)
    request = {"rev": note["rev"], "operation_id": "window-a", "eligible_rows_only": True}
    _interrupt(wave, monkeypatch, path, request, window="A")
    wave.grants("ISS-D")
    assert wave.post(path + "/publish", request | {"operation_id": "other"}, status=404) == {
        "error": "not_found"
    }
    held = wave.post(path + "/publish", request)
    assert held["publicationStatus"] == "publication_recorded_delivery_withheld"
    assert held["replayed"]
    assert {"title", "text", "entries", "publicationReceipt"}.isdisjoint(held)
    assert wave.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 0
    wave.grants()
    assert wave.post(path + "/publish", request) == held


@pytest.mark.parametrize("bad_payload", ["[]", "{"])
def test_delivery_withheld_replay_ignores_later_corrupt_linked_payload(
    wave, monkeypatch, bad_payload
):
    path, note, saved, _ = _comparison_note(wave, monkeypatch, variant="joint", public=True)
    _migrate_message_keep(wave, note, saved, _SYNTHESIS)
    request = {"rev": note["rev"], "operation_id": "withheld-joint", "eligible_rows_only": True}
    _interrupt(wave, monkeypatch, path, request, window="A")
    wave.grants("ISS-D")
    expected = {
        "id": note["id"],
        "status": "published",
        "publicationStatus": "publication_recorded_delivery_withheld",
        "replayed": True,
    }
    assert wave.post(path + "/publish", request) == expected
    assert wave.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]

    with wave.deps.store.write() as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(
            "UPDATE typed_results SET payload_json=? WHERE id=?", (bad_payload, saved["resultId"])
        )
    assert wave.post(path + "/publish", request) == expected


@pytest.mark.parametrize("bad_payload", ["[]", "{"])
def test_receipt_recorded_replay_acknowledges_edition_with_corrupt_linked_payload(
    wave, monkeypatch, bad_payload
):
    path, note, saved, _ = _comparison_note(wave, monkeypatch, variant="joint", public=True)
    request = {"rev": note["rev"], "operation_id": "delivered-joint", "eligible_rows_only": True}
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]

    with wave.deps.store.write() as db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute(
            "UPDATE typed_results SET payload_json=? WHERE id=?", (bad_payload, saved["resultId"])
        )
    assert wave.post(path + "/publish", request) == {
        "id": note["id"],
        "status": "published",
        "publicationStatus": "published",
        "replayed": True,
    }


@pytest.mark.parametrize("failure", ["authority", "state", "library", "attachment_read"])
def test_window_a_message_only_keeps_retry_after_store_recovery(wave, monkeypatch, failure):
    from test_iq_10d_http_and_10c_return import _answer

    path, note, saved, _ = _comparison_note(wave, monkeypatch, public=True)
    [entry] = note["entries"]
    message = _answer(wave, sid=entry["source_session_id"])["source_message_id"]
    # Older keeps retain only the message link to the comparison.
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET message_id=? WHERE id=?", (message, saved["resultId"]))
        db.execute("UPDATE note_entries SET source_message_id=? WHERE id=?", (message, entry["id"]))
        db.execute("DELETE FROM note_entry_results WHERE entry_id=?", (entry["id"],))
    [legacy] = wave.call("GET", "/iq" + path)["entries"]
    assert legacy["source_message_id"] == message and "typed_result" not in legacy
    request = {"rev": note["rev"], "operation_id": "legacy-message-keep"}
    _interrupt(wave, monkeypatch, path, request, window="A")

    def unreadable(*args, **kwargs):
        raise library_store.LibraryStoreError("simulated library outage")

    def entitlement_outage(*args, **kwargs):
        raise iq_chat._error("library_unavailable")

    with monkeypatch.context() as patch:
        if failure == "authority":
            patch.setenv(AUTHORITY_ENV, str(wave.authority.with_name("absent.json")))
        elif failure == "state":
            patch.setattr(admission, "admitted_filter", lambda _: admission._BLOCKED_ADMISSION)
        elif failure == "library":
            patch.setattr(admission, "open_library_ro", unreadable)
        else:
            patch.setattr(iq_chat, "_entitled_issuers", entitlement_outage)
        response = wave.post(path + "/publish", request, status=422)
        assert response == {"error": "resolver_unavailable"}
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]


def _interrupt_message_only_comparison(wave, monkeypatch):
    path, note, saved, _ = _comparison_note(wave, monkeypatch, public=True)
    _migrate_message_keep(wave, note, saved, note["entries"][0]["body"])
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE typed_results SET source_pins_json=? WHERE id=?",
            (
                json.dumps([{"issuerKey": pin["issuerKey"]} for pin in saved["sourcePins"]]),
                saved["resultId"],
            ),
        )
    layout = Layout(wave.root)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(layout, runs.Record("A1", "full", "A1", "finished", _AT))
    request = {"rev": note["rev"], "operation_id": "message-only-admission"}
    _interrupt(wave, monkeypatch, path, request, window="A")
    return layout, path, request


@pytest.mark.parametrize("fault", ["permission_error", "corrupt_json"])
def test_window_a_message_only_unreadable_record_preserves_committed_iq(wave, monkeypatch, fault):
    layout, path, request = _interrupt_message_only_comparison(wave, monkeypatch)
    record = layout.state / "A1.json"
    original, stamp = record.read_bytes(), record.stat()
    regular_open = admission.regular_open

    def deny_record(path, flags):
        if path == record:
            raise PermissionError("scheduler record temporarily unreadable")
        return regular_open(path, flags)

    admission.clear_admission_cache()
    with monkeypatch.context() as patch:
        if fault == "permission_error":
            patch.setattr(admission, "regular_open", deny_record)
        else:
            record.write_text("{", encoding="utf-8")
            os.utime(record, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
        admitted = admission.admitted_filter(layout)
        assert not admitted.state_blocked and "a1" in admitted.unreadable_stems
        snapshot = iq._library(layout)
        assert snapshot.status == "ready" and all(run.folder != "A1" for run in snapshot.runs)
        assert wave.post(path + "/publish", request, status=422) == {
            "error": "resolver_unavailable"
        }
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
    record.write_bytes(original)
    admission.clear_admission_cache()
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]


def _pinned_comparison(wave, monkeypatch):
    path, note, saved, _ = _comparison_note(wave, monkeypatch)
    [(pins,)] = wave.rows(
        "SELECT source_pins_json FROM note_entry_results WHERE result_id=?", saved["resultId"]
    )
    assert any(pin["folder"] == "A1" for pin in json.loads(pins))
    layout = Layout(wave.root)
    layout.state.mkdir(parents=True, exist_ok=True)
    runs.save(layout, runs.Record("A1", "full", "A1", "finished", _AT))
    request = {"rev": note["rev"], "operation_id": "pinned-comparison", "eligible_rows_only": True}
    admission.clear_admission_cache()
    return layout, path, request


def _interrupt_pinned_comparison(wave, monkeypatch):
    layout, path, request = _pinned_comparison(wave, monkeypatch)
    _interrupt(wave, monkeypatch, path, request, window="A")
    admission.clear_admission_cache()
    return layout, path, request


def _break_scheduler_record(record, patch, fault):
    if fault == "corrupt_json":
        stamp = record.stat()
        record.write_text("{", encoding="utf-8")
        os.utime(record, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 2_000_000_000))
        return

    regular_open = admission.regular_open

    def deny_record(path, flags):
        if path == record:
            raise PermissionError("scheduler record temporarily unreadable")
        return regular_open(path, flags)

    patch.setattr(admission, "regular_open", deny_record)


@pytest.mark.parametrize("fault", ["permission_error", "corrupt_json"])
def test_initial_preview_and_publish_report_resolver_unavailable_on_unreadable_sole_run(
    wave, monkeypatch, fault
):
    layout, path, request = _pinned_comparison(wave, monkeypatch)
    with _library(wave) as db:
        folders = db.execute("SELECT folder FROM runs WHERE issuer_id='ISS-A'")
        assert [row["folder"] for row in folders] == ["A1"]
    preview = path + "/publish-preview"
    query = f"rev={request['rev']}&eligible_rows_only=1"
    get_preview = f"/iq{preview}?{query}"
    assert wave.call("GET", get_preview)["eligible"] is True

    with monkeypatch.context() as patch:
        _break_scheduler_record(layout.state / "A1.json", patch, fault)
        admission.clear_admission_cache()
        flt = admission.admitted_filter(layout)
        assert not flt.state_blocked and "a1" in flt.unreadable_stems
        for response in (wave.call("GET", get_preview), wave.post(preview, request)):
            assert response["resolverStatus"] == "unavailable"
            assert response["eligible"] is False
            assert "resolver_unavailable" in [item["code"] for item in response["blockingReasons"]]
            assert response["claims"] == []
            assert response["omittedOperations"] == []
            assert response["trace"]["contentDigest"] is None
            assert response["trace"]["pins"] == []
        assert wave.post(path + "/publish", request, status=422) == {
            "error": "resolver_unavailable"
        }
    assert wave.rows("SELECT status FROM pub_operations") == []

    runs.save(layout, runs.Record("A1", "full", "A1", "running", _AT))
    admission.clear_admission_cache()
    flt = admission.admitted_filter(layout)
    assert "A1" in flt.unfinished and "a1" not in flt.unreadable_stems
    assert wave.call("GET", get_preview, status=404) == {"error": "not_found"}
    assert wave.post(preview, request, status=404) == {"error": "not_found"}
    assert wave.post(path + "/publish", request, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT status FROM pub_operations") == []


@pytest.mark.parametrize("fault", ["permission_error", "corrupt_json"])
def test_window_a_pinned_typed_comparison_unreadable_record_returns_resolver_unavailable(
    wave, monkeypatch, fault
):
    layout, path, request = _interrupt_pinned_comparison(wave, monkeypatch)
    record = layout.state / "A1.json"
    original = record.read_bytes()

    with monkeypatch.context() as patch:
        _break_scheduler_record(record, patch, fault)
        admission.clear_admission_cache()
        flt = admission.admitted_filter(layout)
        assert not flt.state_blocked and "a1" in flt.unreadable_stems
        response = wave.post(path + "/publish", request, status=422)
        assert response == {"error": "resolver_unavailable"}
        assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]

    record.write_bytes(original)
    admission.clear_admission_cache()
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]


def test_window_a_pinned_comparison_with_readable_running_record_is_hidden(wave, monkeypatch):
    layout, path, request = _interrupt_pinned_comparison(wave, monkeypatch)
    runs.save(layout, runs.Record("A1", "full", "A1", "running", _AT))
    flt = admission.admitted_filter(layout)
    assert not flt.state_blocked and "a1" not in flt.unreadable_stems
    assert "A1" in flt.unfinished and flt.is_hidden("A1")
    assert wave.post(path + "/publish", request, status=422) == {"error": "provenance_mismatch"}
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]


@pytest.mark.parametrize("case", ["snapshot", "running", "unindexed"])
def test_window_a_recovery_reuses_library_snapshot_and_handles_controls(wave, monkeypatch, case):
    layout, path, request = _interrupt_message_only_comparison(wave, monkeypatch)
    if case == "running":
        runs.save(layout, runs.Record("A1", "full", "A1", "running", _AT))
        assert admission.admitted_filter(layout).unfinished == {"A1"}
        expected = "publication_recorded_delivery_withheld"
    else:
        expected = "published"
    if case == "unindexed":
        (layout.state / "stray-unindexed.json").write_text("{", encoding="utf-8")
        assert admission.admitted_filter(layout).unreadable_stems == {"stray-unindexed"}
    if case == "snapshot":
        recover = routes_notes._recovery_attachment_access

        def duplicate_read(*args, **kwargs):
            raise AssertionError("Recovery called the ordinary library reader.")

        def guarded_recovery(*args, **kwargs):
            with monkeypatch.context() as patch:
                patch.setattr(iq, "_library", duplicate_read)
                return recover(*args, **kwargs)

        monkeypatch.setattr(routes_notes, "_recovery_attachment_access", guarded_recovery)
    assert wave.post(path + "/publish", request)["publicationStatus"] == expected
    status = "delivery_withheld" if case == "running" else "receipt_recorded"
    assert wave.rows("SELECT status FROM pub_operations") == [(status,)]


@pytest.mark.parametrize("failure", ["state", "release_io", "wrapped_io", "provenance"])
def test_window_a_operational_failures_leave_receipt_retryable(wave, monkeypatch, failure):
    path, note, _, catalog = _comparison_note(wave, monkeypatch)
    request = {"rev": note["rev"], "operation_id": "retryable", "eligible_rows_only": True}
    _interrupt(wave, monkeypatch, path, request, window="A")

    def unavailable(*args, **kwargs):
        raise OSError("simulated release read interruption")

    def unreadable_seal(*args, **kwargs):
        raise SignalAuthorityRevoked("simulated unreadable seal") from OSError("unreadable")

    with monkeypatch.context() as patch, closing(open_shared_catalog(catalog)) as db:
        error = "resolver_unavailable"
        if failure == "state":
            patch.setattr(admission, "admitted_filter", lambda _: admission._BLOCKED_ADMISSION)
        elif failure == "release_io":
            patch.setattr(release, "run_sources", unavailable)
        elif failure == "wrapped_io":
            patch.setattr(cpos_history, "run_signal_authority", unreadable_seal)
        else:
            error = "provenance_mismatch"
            with db:
                db.execute("UPDATE public_lib_facts SET value_exact='999' WHERE run_folder='A1'")
        assert wave.post(path + "/publish", request, status=422) == {"error": error}
        if failure == "provenance":
            with db:
                db.execute("UPDATE public_lib_facts SET value_exact='4.2' WHERE run_folder='A1'")
    assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"


@pytest.mark.parametrize("state", ["pending", "delivered", "named"])
def test_admin_withdrawal_requires_a_delivered_edition_and_audience(wave, monkeypatch, state):
    _activate(wave, monkeypatch, include_other=state != "delivered")
    path, request = _create(wave, **_NOTE)
    if state == "pending":
        _interrupt(wave, monkeypatch, path, request, window="A")
    else:
        wave.post(path + "/publish", request)
    if state == "named":
        withdrawn = wave.post(path + "/withdraw", {"rev": request["rev"] + 1}, token=wave.other)
        assert withdrawn["status"] == "withdrawn"
        return
    for rev in (request["rev"], request["rev"] + 1):
        assert wave.post(path + "/withdraw", {"rev": rev}, token=wave.other, status=404) == {
            "error": "not_found"
        }
    assert wave.call("GET", "/iq" + path)["status"] == "published"


def test_ex_40a_12_revocation_is_serialized_through_iq_commit(wave, monkeypatch):
    _activate(wave, monkeypatch)
    before, request = _create(wave, **_NOTE)
    wave.post(_ACTIVATION + "/revoke", {})
    assert wave.post(before + "/publish", request, status=422) == {
        "error": "owner_decisions_pending"
    }
    assert not wave.rows("SELECT * FROM pub_operations")

    _activate(wave, monkeypatch)
    _prior_write = publication_service._write_edition
    verified, resume, revoking = Event(), Event(), Event()

    def pause(*args):
        _prior_write(*args)
        verified.set()
        assert resume.wait(5)

    def stop(*args):
        raise OSError("simulated Window A")

    def revoke_during_commit():
        with _host(wave) as db:
            db.set_trace_callback(lambda sql: revoking.set() if sql == "BEGIN IMMEDIATE" else None)
            publication_authority.revoke_activation(
                db, actor_id=wave.owner.id, now=datetime.now(UTC)
            )

    with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as workers:
        patch.setattr(publication_service, "_write_edition", pause)
        patch.setattr(notes, "_record_publication", stop)
        publish = workers.submit(wave.post, before + "/publish", request, status=503)
        try:
            assert verified.wait(5)
            with _host(wave) as db:
                db.execute("PRAGMA busy_timeout=0")
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    publication_authority.revoke_activation(
                        db, actor_id=wave.owner.id, now=datetime.now(UTC)
                    )
            assert not wave.rows("SELECT * FROM pub_operations")
            revoke = workers.submit(revoke_during_commit)
            assert revoking.wait(5)
            assert not revoke.done()
        finally:
            resume.set()
        assert publish.result(5) == {"error": "notes_unavailable"}
        revoke.result(5)

    assert wave.post(before + "/publish", request)["publicationStatus"] == "published"
    after, new_request = _create(wave, **_NOTE)
    assert (
        wave.post(after + "/publish", new_request, status=422)["error"] == "owner_decisions_pending"
    )


@pytest.mark.parametrize("same_id", [True, False])
def test_ex_40a_13_concurrent_dedup_and_immutable_edition(wave, monkeypatch, same_id):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    barrier = Barrier(2)
    acquire = publication_service.publish

    def simultaneous(*args):
        barrier.wait(5)
        return acquire(*args)

    monkeypatch.setattr(publication_service, "publish", simultaneous)
    if same_id:
        with ThreadPoolExecutor(max_workers=2) as workers:
            pending = [workers.submit(wave.post, path + "/publish", request) for _ in range(2)]
            assert sorted(result.result(10)["replayed"] for result in pending) == [False, True]
    else:

        def attempt(identifier):
            return wave.post(
                path + "/publish", request | {"operation_id": identifier}, status=(200, 409)
            )

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(attempt, ("op-a", "op-b")))
        assert [item.get("error") for item in results].count("revision_conflict") == 1
        assert [item.get("status") for item in results].count("published") == 1
    with _host(wave) as db:
        assert db.execute("SELECT COUNT(*) FROM note_publications").fetchone()[0] == 1
    assert len(wave.rows("SELECT operation_id FROM pub_operations")) == 1
    current_rev = request["rev"] + 1
    for token, status in [(wave.token, 409), (wave.other, 404)]:
        assert wave.call(
            "PATCH",
            "/iq" + path,
            {"rev": current_rev, "text": "Overwrite"},
            token=token,
            status=status,
        )["error"] in ("revision_conflict", "not_found")
