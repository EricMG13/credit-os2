"""Frozen 40B examples at the HTTP and persisted-record boundaries."""

import json
import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256

import pytest
import test_iq_40a_publication_authority as authority_tests
from test_iq_10d_http_and_10c_return import _enable
from test_iq_40a_publication_authority import _ACTIVATION, ProofKey, _create, _host, configure
from test_iq_40a_resolver_and_publish import (
    _AT,
    _DELIVERY,
    _NOTE,
    _SYNTHESIS_OMISSION,
    _activate,
    _claims,
    _comparison_note,
    _deal,
    _facts,
    _indexed_run,
    _interrupt,
    _library,
    _migrate_message_keep,
    _other_id,
    _pinned_comparison,
    _save,
    _seal,
)
from test_iq_signal_carry import _admit as _admit_signal

from deploy_workflow.accounts import entitlements, invites, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    claims,
    install,
    memory,
    notes,
    publication_service,
    publications_schema,
    release,
    signal_carry,
    thesis,
)
from deploy_workflow.iq import store as iq_store
from deploy_workflow.owners import cpos_history
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from deploy_workflow.storage_core.publications import DealEntitlementDto, UserFeatureGrantDto
from deploy_workflow.storage_core.shared_catalog import open_shared_catalog
from react_frontend import admission, iq_chat, library, routes_notes

pytest_plugins = ["test_iq_10b_e2e_controls"]


@pytest.mark.parametrize("fault", ["missing_library", "unreadable_library", "blocked_state"])
def test_ex_40b_01a_distinguishes_resolver_failure_from_access_denial(wave, monkeypatch, fault):
    _, path, request = _pinned_comparison(wave, monkeypatch)

    def unreadable(_):
        raise PermissionError("library fixture is unreadable")

    with monkeypatch.context() as patch:
        if fault == "missing_library":
            patch.setattr(admission, "has_library_db", lambda _: False)
        elif fault == "unreadable_library":
            patch.setattr(admission, "open_library_ro", unreadable)
        else:
            patch.setattr(admission, "admitted_filter", lambda _: admission._BLOCKED_ADMISSION)
        query = f"rev={request['rev']}&eligible_rows_only=1"
        for preview in (
            wave.call("GET", f"/iq{path}/publish-preview?{query}"),
            wave.post(path + "/publish-preview", request),
        ):
            assert preview["resolverStatus"] == "unavailable"
            assert preview["eligible"] is False
            assert "resolver_unavailable" in [r["code"] for r in preview["blockingReasons"]]
            assert preview["trace"]["contentDigest"] is None
        assert wave.post(path + "/publish", request, status=422) == {
            "error": "resolver_unavailable"
        }
        assert wave.rows("SELECT operation_id FROM pub_operations") == []
    monkeypatch.setenv(AUTHORITY_ENV, str(wave.root / "missing-authority.json"))
    assert wave.post(path + "/publish", request, status=404) == {"error": "not_found"}


@pytest.mark.parametrize("window_a", [False, True])
def test_ex_40b_01b_unrelated_unreadable_record(wave, monkeypatch, window_a):
    layout, path, request = _pinned_comparison(wave, monkeypatch)
    with _library(wave) as db, db:
        fields = [row["name"] for row in db.execute("PRAGMA table_info(runs)")]
        overrides = {
            "folder": "'Z9'",
            "run_key": "'Z9'",
            "issuer_id": "'ISS-Z'",
            "issuer_key": "'id:iss-z'",
        }
        source = ", ".join(overrides.get(field, field) for field in fields)
        db.execute(f"INSERT INTO runs SELECT {source} FROM runs WHERE folder='A1'")
    if window_a:
        _interrupt(wave, monkeypatch, path, request, window="A")
    (layout.state / "Z9.json").write_text("{", encoding="utf-8")
    admission.clear_admission_cache()
    assert admission.admitted_filter(layout).unreadable_stems == {"z9"}
    if not window_a:
        assert wave.post(path + "/publish-preview", request)["eligible"] is True
        runs.save(layout, runs.Record("A1", "full", "A1", "running", _AT))
        assert wave.post(path + "/publish", request, status=404) == {"error": "not_found"}
        runs.save(layout, runs.Record("A1", "full", "A1", "finished", _AT))
        admission.clear_admission_cache()
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"


def test_ex_40b_01c_disjoint_redaction_assignments():
    replace = publication_service._replace_spans
    assert replace("aaaa", [("aa", "first"), ("aa", "second")]) == "firstsecond"
    with pytest.raises(ValueError):
        replace("cohort median 4.35x", [("cohort median", "X"), ("median 4.35x", "Y")])


def test_round_one_assigns_the_scarcest_passage_first():
    text = "cohort median. " + "cohort. " * 9
    replacements = [("cohort", "short")] * 8 + [("cohort median", "long")]
    assert publication_service._replace_spans(text, replacements) == (
        "long. " + "short. " * 8 + "cohort. "
    )


def test_ex_40b_01c_repeated_legacy_passages_are_all_redacted(wave, monkeypatch):
    path, draft, saved, _ = _comparison_note(
        wave, monkeypatch, variant="joint_without_comparison", public=True
    )
    _migrate_message_keep(wave, draft, saved, *(["cohort"] * 25))
    request = {
        "rev": draft["rev"],
        "operation_id": "many-legacy-passages",
        "eligible_rows_only": True,
    }
    published = wave.post(path + "/publish", request)
    assert published["text"].count(_SYNTHESIS_OMISSION) == 25
    assert "cohort" not in published["text"].replace(_SYNTHESIS_OMISSION, "")


def test_ex_40b_01d_corrupt_replay_reloads_published_status(wave, monkeypatch):
    path, draft, saved, _ = _comparison_note(wave, monkeypatch, variant="joint", public=True)
    load = routes_notes._publication_load
    with wave.deps.store.read() as db:
        stale = publication_service.Edition(*routes_notes._read_edition(db, draft["id"]))
    request = {"rev": draft["rev"], "operation_id": "stale-tab", "eligible_rows_only": True}
    assert wave.post(path + "/publish", request)["publicationStatus"] == "published"
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET payload_json='[]' WHERE id=?", (saved["resultId"],))
    loads = iter([stale])

    def first_load_is_stale(*args):
        return next(loads, None) or load(*args)

    monkeypatch.setattr(routes_notes, "_publication_load", first_load_is_stale)
    assert wave.post(path + "/publish", request) == {
        "id": draft["id"],
        "status": "published",
        "publicationStatus": "published",
        "replayed": True,
    }


def test_ex_40b_01e_populated_publications_v1_migrates(wave, monkeypatch):
    _activate(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    note = wave.post(path + "/publish", request)
    original = wave.rows("SELECT * FROM pub_operations")
    v1 = install.Family(name="publications", version=1, ddl=publications_schema.V1_DDL)
    v2 = publications_schema.FAMILY
    with wave.deps.store.write() as db:
        for table in ("pub_deliveries", "pub_withdrawals", "pub_edition_meta"):
            db.execute(f"DROP TABLE {table}")
        db.executemany(
            "UPDATE meta SET value=? WHERE key=?",
            [("1", v1.version_key), (v1.sha256, v1.hash_key)],
        )
    for _ in range(2):
        install.ensure(wave.accounts, v2)
        assert wave.rows("SELECT * FROM pub_operations") == original
        assert wave.rows("PRAGMA foreign_key_check") == []
    assert wave.rows("SELECT value FROM meta WHERE key=?", v2.version_key) == [("2",)]
    assert wave.rows("SELECT value FROM meta WHERE key=?", v2.hash_key) == [(v2.sha256,)]
    with wave.deps.store.write() as db:
        for statement, params in [
            (
                (
                    "INSERT INTO pub_edition_meta (note_id, author_label, created_at) "
                    "VALUES (?, NULL, ?)"
                ),
                (note["id"], _AT),
            ),
            (
                "INSERT INTO pub_withdrawals VALUES (?, 1, 'Reason', 999999, ?)",
                (note["id"], _AT),
            ),
            (
                """INSERT INTO pub_deliveries
                   VALUES ('d', '1:op', 'digest', ?, 1, 1, 'xlsx', '{}', 'delivered',
                           NULL, 0, ?, ?)""",
                (note["id"], _AT, _AT),
            ),
        ]:
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(statement, params)


def _reader_account(wave, name):
    now = datetime.now(UTC)
    with closing(store.open_db(wave.accounts)) as db:
        account, _ = invites.create_account(
            db, name=name, email=f"{name.lower()}@example.test", profile_type="analyst", now=now
        )
        return account.id, sessions.mint_session(db, account.id, now=now)


def _plain_audience(wave, monkeypatch):
    key = configure(wave, monkeypatch)
    reader, token = _reader_account(wave, "Reader")
    peer, peer_token = _reader_account(wave, "Peer")
    ids = [wave.owner.id, _other_id(wave), reader, peer]
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], ids))
    return (reader, token), (peer, peer_token)


def _comparison_audience(wave, monkeypatch, *, public=True, variant="direct"):
    key = ProofKey()
    monkeypatch.setattr(authority_tests, "ProofKey", lambda: key)
    path, note, saved, _ = _comparison_note(wave, monkeypatch, public=public, variant=variant)
    reader, token = _reader_account(wave, "Reader")
    peer, peer_token = _reader_account(wave, "Peer")
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], [wave.owner.id, reader, peer]))
    request = {
        "rev": note["rev"],
        "operation_id": "comparison-publish",
        "eligible_rows_only": True,
    }
    return path, note, saved, request, (reader, token), (peer, peer_token)


def _get(wave, path, *, status=200, token=None):
    return wave.call("GET", "/iq" + path, status=status, token=token)


def _deliver(wave, path, op, *ids, status=200, token=None):
    request = {"operation_id": op, "recipients": list(ids), "channel": "edition_link"}
    return wave.post(path + "/deliver", request, status=status, token=token)


_EXPORT = {"operation_id": "offline", "recall_limit_acknowledged": True}
_RIGHTS = {"display", "process", "quote", "redistribute", "export"}


def test_ex_40b_02_actor_wide_operation_conflict_and_receipt_visibility(wave, monkeypatch):
    (reader, token), (peer, peer_token) = _plain_audience(wave, monkeypatch)
    path, request = _create(wave, **_NOTE)
    edition = wave.post(path + "/publish", request)
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]
    assert not wave.rows("SELECT delivery_id FROM pub_deliveries")
    first = _deliver(wave, path, "del-1", reader)
    assert first["replayed"] is False
    [receipt] = first["deliveries"]
    assert receipt["status"] == "delivered" and receipt["channel"] == "edition_link"
    assert receipt["editionUrl"] == f"/iq?mode=note&noteId={edition['id']}"
    assert _deliver(wave, path, "del-1", reader) == first | {"replayed": True}
    assert wave.rows("SELECT operation_id FROM pub_deliveries") == [(f"{wave.owner.id}:del-1",)]
    assert _deliver(wave, path, "del-1", peer, status=409) == {"error": "operation_conflict"}
    other_path, request = _create(wave, **_NOTE)
    wave.post(other_path + "/publish", request)
    assert _deliver(wave, other_path, "del-1", reader, status=409) == {
        "error": "operation_conflict"
    }
    assert wave.post(path + "/export", _EXPORT | {"operation_id": "del-1"}, status=409) == {
        "error": "operation_conflict"
    }
    outside, outside_token = _reader_account(wave, "Outside")
    assert _deliver(wave, path, "outside", outside, status=422) == {
        "error": "recipient_not_in_audience"
    }
    assert _get(wave, path + "/deliveries") == {"deliveries": [receipt]}
    assert _get(wave, path + "/deliveries", token=wave.other) == {"deliveries": [receipt]}
    assert _get(wave, path + "/deliveries", token=token) == {"deliveries": [receipt]}
    assert _get(wave, path + "/deliveries", token=peer_token) == {"deliveries": []}
    assert _get(wave, path + "/deliveries", status=404, token=outside_token) == {
        "error": "not_found"
    }
    assert wave.rows("SELECT delivery_id FROM pub_deliveries") == [(receipt["deliveryId"],)]


def _set_licences(wave, registry):
    with _host(wave) as db, db:
        db.execute(
            "INSERT OR REPLACE INTO adm_settings VALUES ('iq_source_licences', ?, NULL, ?)",
            (registry, _AT),
        )


def _index_claim_run(wave, db, folder, issuer, *, private=False):
    digest, stamp = _seal(wave, folder)
    row = library_store.RunRow(
        folder=folder,
        run_key=folder,
        issuer_key=f"id:{issuer.casefold()}",
        issuer_id=issuer,
        issuer_name="Acme" if issuer == "acme" else issuer,
        case_kind="private" if private else "public",
        publication_verified=1,
        latest=1,
        delivery_sha256=_DELIVERY,
        workflow_sha256=digest,
        completion_sha256=stamp,
        manifest_sha256=digest,
        run_fingerprint_sha256=digest,
        catalogue_json="{}",
        run_summary_json="{}",
        not_assessable_json="[]",
        delivered_with_gaps_json="[]",
        updated_at=_AT,
    )
    with _library(wave, create=True) as library_db:
        library_store.upsert_runs_atomic(
            library_db,
            upserts=[library_store.RunWrite(row, {})],
            remove_folders=[],
            meta_updates={},
        )
    pin = claims.PinnedRun(folder, digest)
    _facts(db, pin, private=private)
    statement = (
        "UPDATE private_lib_facts SET issuer_id=? WHERE run_folder=?"
        if private
        else "UPDATE public_lib_facts SET issuer_id=? WHERE run_folder=?"
    )
    db.execute(statement, (issuer, folder))
    return replace(_claims(pin)[0], issuer=issuer)


def _claim_draft(wave, catalog, *, source_issuer="acme", **options):
    with closing(open_shared_catalog(catalog)) as db, db:
        claim = _index_claim_run(wave, db, "A1", source_issuer)
    path, request = _create(wave, **(_NOTE | options))
    _save(wave, path, (claim,))
    return path, request, Layout(wave.root).runs / "A1" / f"delivery-{claim.run.digest}.json"


def _lose_claim_source(wave, seal, fault):
    if fault == "licence":
        _set_licences(wave, '{"run:A1": {"revoked": true}}')
    else:
        seal.unlink()


def _lose_indexed_run(wave, seal):
    seal.unlink()
    with _library(wave) as db:
        library_store.upsert_runs_atomic(
            db, upserts=[], remove_folders=[seal.parent.name], meta_updates={}
        )


def _assert_source_listings(wave, catalog, note_id, *, visible, query="refinancing"):
    actor = wave.owner.id
    outside = (wave.accounts, wave.root, wave.host)
    library_context = library.LibraryContext(
        host_private_dir=wave.host,
        iq_db_path=wave.accounts / iq_store.FILE,
        accounts_dir=wave.accounts,
        viewer_user_id=actor,
        shared_catalog_dir=catalog,
        note_comparison_access=routes_notes.note_comparison_policy(
            wave.server.RequestHandlerClass._routes
        ),
    )
    with install.connect(wave.accounts / iq_store.FILE, "ro") as iq, _host(wave) as host:
        note = notes._note(iq, note_id)
        operation = notes.publication_operation(iq, note_id)
        version = thesis.latest_version(iq, note_id)
        assert note is not None and operation is not None and version is not None
        check = library._note_source_check(library_context, iq, host, wave.root, outside)
        reader = notes.PublicationReader(actor, outside, source_check=check)
        listed = notes.publication_listed((iq, host), note, version.issuers, reader, operation)
        assert listed is visible
        assert notes.search(iq, host, query, actor_id=actor, outside=outside) == ()
        assert memory.institutional_recall(iq, host, query, actor_id=actor, outside=outside) == ()
        options = {"actor_id": actor, "outside": outside, "source_check": check}
        expected = {note_id} if visible else set()
        assert {hit.idea_id for hit in notes.search(iq, host, query, **options)} == expected
        recalled = memory.institutional_recall(iq, host, query, **options)
        assert {hit.idea_id for hit in recalled} == expected
        assert bool(library._iq_editions(library_context, host, {}, wave.root)) is visible


@pytest.mark.parametrize("fault", ["licence", "seal"])
def test_round_one_source_loss_suppresses_all_listings_and_preserves_governance(
    wave, monkeypatch, tmp_path, fault
):
    catalog = tmp_path / "catalog"
    key = configure(wave, monkeypatch, catalog=catalog)
    reader, reader_token = _reader_account(wave, "Reader")
    admin = _other_id(wave)
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], [wave.owner.id, admin, reader]))
    path, request, seal = _claim_draft(wave, catalog)
    edition = wave.post(path + "/publish", request)
    receipt = edition["publicationReceipt"]
    assert admin in receipt["intendedAudience"]
    assert receipt["trace"]["buildSha"] == authority_tests._BUILD
    assert receipt["trace"]["venue"] == authority_tests._VENUE
    assert {row["id"] for row in receipt["audienceLabels"]} == set(receipt["intendedAudience"])
    assert (
        _get(wave, path, token=wave.other)["publicationReceipt"]["audienceLabels"]
        == receipt["audienceLabels"]
    )
    assert "audienceLabels" not in _get(wave, path, token=reader_token)["publicationReceipt"]
    assert _get(wave, path)["id"] == edition["id"]
    assert [note["id"] for note in _get(wave, "/notes")["notes"]] == [edition["id"]]
    _assert_source_listings(wave, catalog, edition["id"], visible=True)
    _lose_claim_source(wave, seal, fault)
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert _get(wave, "/notes") == {"notes": []}
    _assert_source_listings(wave, catalog, edition["id"], visible=False)
    withdrawn = wave.post(
        path + "/withdraw",
        {"rev": edition["rev"], "reason": "Source lost."},
        token=wave.other if fault == "seal" else wave.token,
    )
    assert withdrawn["status"] == "withdrawn"
    assert _get(wave, path)["withdrawal"]["reason"] == "Source lost."
    assert _get(wave, path, token=wave.other)["withdrawal"]["reason"] == "Source lost."
    assert _get(wave, path, token=reader_token, status=404) == {"error": "not_found"}


def test_round_one_revision_refuses_a_revoked_predecessor(wave, monkeypatch):
    path, draft, _, request, _, _ = _comparison_audience(wave, monkeypatch)
    source = _carry_session_source(wave, draft)
    edition = wave.post(path + "/publish", request)
    assert edition["entries"]
    entry_count = len(wave.rows("SELECT id FROM note_entries"))
    _set_licences(wave, json.dumps({f"signal_id:{source.source_id}": {"revoked": True}}))
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.post(
        "/notes",
        {"title": "Successor", "text": edition["text"], "supersedes_id": edition["id"]},
        status=404,
    ) == {"error": "not_found"}
    assert wave.rows("SELECT status FROM research_notes") == [("published",)]
    assert wave.rows("SELECT COUNT(*) FROM ideas") == [(1,)]
    assert wave.rows("SELECT COUNT(*) FROM note_entries") == [(entry_count,)]


def test_round_one_superseded_governance_preserves_source_scope(wave, monkeypatch, tmp_path):
    catalog = tmp_path / "catalog"
    key = configure(wave, monkeypatch, catalog=catalog)
    reader, token = _reader_account(wave, "Reader")
    admin = _other_id(wave)
    wave.post(_ACTIVATION, key.envelope([wave.owner.id], [wave.owner.id, admin, reader]))
    path, request, seal = _claim_draft(wave, catalog)
    prior = wave.post(path + "/publish", request)
    successor_path, successor_request = _create(wave, **_NOTE, supersedes_id=prior["id"])
    successor = wave.post(successor_path + "/publish", successor_request)
    # EX-40D-03 copies the prior claim, so both editions depend on run A1.
    pins = successor["publicationReceipt"]["trace"]["pins"]
    assert pins == prior["publicationReceipt"]["trace"]["pins"]
    assert [pin["run_id"] for pin in pins] == ["A1"]
    for viewer in (wave.token, wave.other, token):
        historical = _get(wave, path, token=viewer)
        assert historical["status"] == "superseded"
        assert historical["lineage"]["successorEditionId"] == successor["id"]

    _lose_claim_source(wave, seal, "licence")
    for manager_token in (wave.token, wave.other):
        historical = _get(wave, path, token=manager_token)
        assert historical["status"] == "superseded"
        for field in ("Id", "Title", "Status"):
            assert historical["lineage"][f"successorEdition{field}"] is None
        assert "rights" not in historical
        assert _get(wave, successor_path, token=manager_token, status=404) == {"error": "not_found"}
    assert _get(wave, path, token=token, status=404) == {"error": "not_found"}
    assert wave.post(path + "/export", _EXPORT, status=409) == {"error": "revision_conflict"}


def _assert_precommit_refusal(wave, path, request):
    preview = wave.post(path + "/publish-preview", request)
    assert preview["eligible"] is False
    assert preview["trace"]["contentDigest"] is None
    assert any(
        reason["code"] == "source_access_revoked"
        and reason["message"] == "Access to a required source has been revoked."
        for reason in preview["blockingReasons"]
    )
    assert wave.post(path + "/publish", request, status=422) == {"error": "source_access_revoked"}


@pytest.mark.parametrize("fault", ["licence", "authority"])
def test_round_one_blocks_revoked_run_before_supersession(wave, monkeypatch, tmp_path, fault):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    prior_path, prior_request = _create(wave, **_NOTE)
    prior = wave.post(prior_path + "/publish", prior_request)
    path, request, seal = _claim_draft(wave, catalog, supersedes_id=prior["id"])
    assert wave.post(path + "/publish-preview", request)["eligible"]
    if fault == "licence":
        _lose_claim_source(wave, seal, fault)
    else:
        _revoke(wave, wave.owner.id, "acme")
    _assert_precommit_refusal(wave, path, request)
    assert wave.rows("SELECT note_id FROM pub_operations") == [(prior["id"],)]
    with _host(wave) as host:
        assert host.execute("SELECT note_id FROM note_publications").fetchall() == [(prior["id"],)]
    if fault == "licence":
        assert _get(wave, prior_path)["status"] == "published"
    assert wave.rows("SELECT status FROM research_notes ORDER BY idea_id") == [
        ("published",),
        ("draft",),
    ]


@pytest.mark.parametrize("issuer", ["acme", None])
def test_round_two_public_claim_revocation_blocks_publication(wave, monkeypatch, tmp_path, issuer):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    path, request, _ = _claim_draft(wave, catalog, issuer_id=issuer)
    assert wave.post(path + "/publish-preview", request)["eligible"]

    _revoke(wave, wave.owner.id, "id:ACME")
    _assert_precommit_refusal(wave, path, request)
    assert wave.rows("SELECT status FROM research_notes") == [("draft",)]
    assert wave.rows("SELECT operation_id FROM pub_operations") == []
    assert wave.rows("SELECT note_id FROM pub_edition_meta") == []
    with _host(wave) as host:
        assert host.execute("SELECT COUNT(*) FROM note_publications").fetchone() == (0,)


def test_round_two_commit_rechecks_authority_after_resolving_claim(wave, monkeypatch, tmp_path):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    path, request, _ = _claim_draft(wave, catalog)
    assert wave.post(path + "/publish-preview", request)["eligible"]
    evaluate = publication_service._evaluate

    def revoke_after_evaluation(*args):
        result = evaluate(*args)
        _revoke(wave, wave.owner.id, "acme")
        return result

    monkeypatch.setattr(publication_service, "_evaluate", revoke_after_evaluation)
    assert wave.post(path + "/publish", request, status=422) == {"error": "source_access_revoked"}
    assert wave.rows("SELECT operation_id FROM pub_operations") == []
    with _host(wave) as host:
        assert host.execute("SELECT COUNT(*) FROM note_publications").fetchone() == (0,)


@pytest.mark.parametrize("status", ["published", "superseded", "withdrawn"])
def test_round_two_governance_rechecks_private_snapshot_entitlement(wave, monkeypatch, status):
    _activate(wave, monkeypatch, include_other=False)
    pin = _indexed_run(wave)
    _deal(wave, wave.owner.id)
    digest = "f" * 64
    with _host(wave) as host, host:
        host.execute(
            """INSERT INTO deliv_revisions VALUES
               ('1', 'acme', ?, ?, ?, 'private', 'issuer', 'published', 0, 1, NULL, '{}', ?, ?)""",
            (pin.run_id, _DELIVERY, _other_id(wave), digest, _AT),
        )
    path, request = _create(wave, **_NOTE, snapshot_revision_id=1, snapshot_html_sha256=digest)
    edition = wave.post(path + "/publish", request)
    if status == "superseded":
        successor, next_request = _create(wave, **_NOTE, supersedes_id=edition["id"])
        wave.post(successor + "/publish", next_request)
    elif status == "withdrawn":
        wave.post(path + "/withdraw", {"rev": edition["rev"]})
    if status != "published":
        seal = Layout(wave.root).runs / pin.run_id / f"delivery-{pin.digest}.json"
        seal.unlink()
    current = _get(wave, path)
    assert current["status"] == status

    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "acme", wave.owner.id)
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.post(path + "/withdraw", {"rev": current["rev"]}, status=404) == {
        "error": "not_found"
    }


def _publish_private_run_note(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    pin = _indexed_run(wave, private=True)
    assert admission.run_owner_lookup(Layout(wave.root))(pin.run_id) is None
    with _host(wave) as host, host:
        _facts(host, pin, private=True)
    _deal(wave, wave.owner.id)
    path, request = _create(wave, **_NOTE, mnpi_label="private")
    _save(wave, path, _claims(pin))
    edition = wave.post(path + "/publish", request)
    assert edition["publicationStatus"] == "published"
    return path, edition, Layout(wave.root).runs / pin.run_id / f"delivery-{pin.digest}.json"


@pytest.mark.parametrize("status", ["published", "superseded", "withdrawn"])
def test_round_three_governance_rechecks_private_run_entitlement(wave, monkeypatch, status):
    path, edition, _ = _publish_private_run_note(wave, monkeypatch)
    if status == "superseded":
        successor, request = _create(wave, **_NOTE, supersedes_id=edition["id"])
        assert wave.post(successor + "/publish", request)["publicationStatus"] == "published"
    elif status == "withdrawn":
        assert wave.post(path + "/withdraw", {"rev": edition["rev"]})["status"] == status
    current = _get(wave, path)
    assert current["status"] == status
    assert edition["id"] in {note["id"] for note in _get(wave, "/notes")["notes"]}

    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "acme", wave.owner.id)

    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.post(path + "/withdraw", {"rev": current["rev"]}, status=404) == {
        "error": "not_found"
    }
    assert edition["id"] not in {note["id"] for note in _get(wave, "/notes")["notes"]}


@pytest.mark.parametrize("fault", ["licence", "seal"])
def test_round_three_private_run_source_loss_preserves_withdrawal(wave, monkeypatch, fault):
    path, edition, seal = _publish_private_run_note(wave, monkeypatch)
    assert _get(wave, path)["status"] == "published"
    if fault == "licence":
        _set_licences(wave, '{"run:P40A": {"revoked": true}}')
    else:
        seal.unlink()

    assert _get(wave, path, status=404) == {"error": "not_found"}
    withdrawn = wave.post(path + "/withdraw", {"rev": edition["rev"], "reason": "Source lost."})
    assert withdrawn["status"] == "withdrawn"
    assert _get(wave, path)["withdrawal"]["reason"] == "Source lost."


def test_round_four_public_withdrawal_after_run_removed_from_index(wave, monkeypatch, tmp_path):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    path, request, seal = _claim_draft(wave, catalog)
    edition = wave.post(path + "/publish", request)
    assert _get(wave, path)["status"] == "published"

    _lose_indexed_run(wave, seal)

    withdrawn = wave.post(path + "/withdraw", {"rev": edition["rev"], "reason": "Run removed."})
    assert withdrawn["status"] == "withdrawn"
    assert _get(wave, path)["withdrawal"]["reason"] == "Run removed."


@pytest.mark.parametrize("revoked", [False, True])
def test_round_five_public_governance_checks_persisted_claim_issuer(
    wave, monkeypatch, tmp_path, revoked
):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    path, request, _ = _claim_draft(wave, catalog, source_issuer="ISS-A", issuer_id=None)
    edition = wave.post(path + "/publish", request)
    assert edition["publicationStatus"] == "published"
    assert edition["issuer_id"] is None
    successor, request = _create(wave, supersedes_id=edition["id"])
    assert wave.post(successor + "/publish", request)["publicationStatus"] == "published"

    with _library(wave) as db:
        library_store.upsert_runs_atomic(db, upserts=[], remove_folders=["A1"], meta_updates={})
    current = _get(wave, path)
    assert current["status"] == "superseded"
    withdraw = {"rev": current["rev"]}
    if revoked:
        _revoke(wave, wave.owner.id, "id:iss-a")
        assert _get(wave, path, status=404) == {"error": "not_found"}
        assert wave.post(path + "/withdraw", withdraw, status=404) == {"error": "not_found"}
        assert wave.rows("SELECT note_id FROM pub_withdrawals") == []
    else:
        assert wave.post(path + "/withdraw", withdraw)["status"] == "withdrawn"


@pytest.mark.parametrize("authority", ["intact", "revoked", "unavailable"])
def test_stage_seven_public_window_a_governance_rechecks_authority(wave, monkeypatch, authority):
    _activate(wave, monkeypatch, include_other=False)
    path, request = _create(wave, **_NOTE)
    _interrupt(wave, monkeypatch, path, request, window="A")
    assert wave.rows("SELECT pins_json FROM pub_operations") == [("[]",)]
    pending = _get(wave, path)
    assert pending["publicationStatus"] == "publication_recorded_delivery_pending"
    withdraw = {"rev": pending["rev"]}

    if authority == "intact":
        assert _deliver(wave, path, "window-a-link", wave.owner.id, status=409) == {
            "error": "revision_conflict"
        }
        assert wave.post(path + "/export", _EXPORT, status=409) == {"error": "revision_conflict"}
        assert wave.post(path + "/withdraw", withdraw)["status"] == "withdrawn"
        assert _get(wave, path)["status"] == "withdrawn"
        assert _get(wave, path + "/deliveries") == {"deliveries": []}
        _revoke(wave, wave.owner.id, "id:acme")
        assert _get(wave, path, status=404) == {"error": "not_found"}
        assert _get(wave, path + "/deliveries", status=404) == {"error": "not_found"}
        return
    if authority == "revoked":
        _revoke(wave, wave.owner.id, "id:acme")
    else:
        wave.authority.unlink()
    assert wave.post(path + "/withdraw", withdraw, status=404) == {"error": "not_found"}
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT note_id FROM pub_withdrawals") == []


@pytest.mark.parametrize("revoke_before_withdrawal", [False, True])
def test_stage_seven_missing_snapshot_row_preserves_per_run_issuer_scope(
    wave, monkeypatch, revoke_before_withdrawal
):
    _activate(wave, monkeypatch, include_other=False)
    layout = Layout(wave.root)
    author, snapshot_owner = wave.owner.id, _other_id(wave)
    runs.save(layout, runs.Record("A", "full", "A", "finished", _AT, account_id=author))
    runs.save(layout, runs.Record("B", "full", "B", "finished", _AT, account_id=snapshot_owner))
    digest = "f" * 64
    with _host(wave) as host, host:
        claim = _index_claim_run(wave, host, "A", "ISS-A", private=True)
        _index_claim_run(wave, host, "B", "ISS-B", private=True)
        entitlements.grant_entitlement(
            host, DealEntitlementDto("ISS-B", author, "private_read", snapshot_owner, _AT)
        )
        assert entitlements.get_entitlement_for_issuer(host, "ISS-A", author) is None
        host.execute(
            """INSERT INTO deliv_revisions VALUES
               ('1', 'ISS-B', 'B', ?, ?, 'private', 'issuer', 'published',
                0, 1, NULL, '{}', ?, ?)""",
            (_DELIVERY, snapshot_owner, digest, _AT),
        )
    path, request = _create(
        wave, mnpi_label="private", snapshot_revision_id=1, snapshot_html_sha256=digest
    )
    _save(wave, path, (claim,))
    edition = wave.post(path + "/publish", request)
    assert edition["publicationStatus"] == "published"
    assert {pin["run_id"] for pin in edition["publicationReceipt"]["trace"]["pins"]} == {"A", "B"}
    withdraw = {"rev": edition["rev"]}

    with _library(wave) as db:
        library_store.upsert_runs_atomic(db, upserts=[], remove_folders=["B"], meta_updates={})
    if not revoke_before_withdrawal:
        assert wave.post(path + "/withdraw", withdraw)["status"] == "withdrawn"
        assert _get(wave, path)["status"] == "withdrawn"
    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "ISS-B", author)
    assert wave.post(path + "/withdraw", withdraw, status=404) == {"error": "not_found"}
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT reason FROM pub_withdrawals") == (
        [] if revoke_before_withdrawal else [("Withdrawn by author.",)]
    )


@pytest.mark.parametrize("index_state", ["row_removed", "digest_mismatch", "database_missing"])
def test_round_five_private_pin_fallback_uses_each_runs_issuer(wave, monkeypatch, index_state):
    _activate(wave, monkeypatch, include_other=False)
    layout = Layout(wave.root)
    runs.save(layout, runs.Record("A", "full", "A", "finished", _AT, account_id=wave.owner.id))
    with _host(wave) as host, host:
        first = _index_claim_run(wave, host, "A", "ISS-A", private=True)
        second = replace(_index_claim_run(wave, host, "B", "ISS-B", private=True), id="b")
        entitlements.grant_entitlement(
            host, DealEntitlementDto("ISS-B", wave.owner.id, "private_read", wave.owner.id, _AT)
        )
        assert entitlements.get_entitlement_for_issuer(host, "ISS-A", wave.owner.id) is None
    owner_of = admission.run_owner_lookup(layout)
    assert (owner_of("A"), owner_of("B")) == (wave.owner.id, None)
    path, request = _create(wave, mnpi_label="private")
    _save(wave, path, (first, second))
    edition = wave.post(path + "/publish", request)
    assert edition["publicationStatus"] == "published"
    pins = edition["publicationReceipt"]["trace"]["pins"]
    assert {pin["run_id"] for pin in pins} == {"A", "B"}

    if index_state == "database_missing":
        library_store.db_path(layout.engine / "library").unlink()
    elif index_state == "row_removed":
        with _library(wave) as db:
            library_store.upsert_runs_atomic(db, upserts=[], remove_folders=["B"], meta_updates={})
    else:
        with _library(wave) as db, db:
            db.execute("UPDATE runs SET manifest_sha256=? WHERE folder='B'", ("f" * 64,))

    withdrawn = wave.post(path + "/withdraw", {"rev": edition["rev"]})
    assert withdrawn["status"] == "withdrawn"
    assert _get(wave, path)["status"] == "withdrawn"
    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "ISS-B", wave.owner.id)
    assert _get(wave, path, status=404) == {"error": "not_found"}


@pytest.mark.parametrize("index_state", ["row_removed", "database_missing"])
def test_round_four_private_withdrawal_after_library_loss(wave, monkeypatch, index_state):
    path, edition, seal = _publish_private_run_note(wave, monkeypatch)
    assert _get(wave, path)["status"] == "published"

    if index_state == "row_removed":
        _lose_indexed_run(wave, seal)
    else:
        seal.unlink()
        library_store.db_path(Layout(wave.root).engine / "library").unlink()

    withdrawn = wave.post(path + "/withdraw", {"rev": edition["rev"], "reason": "Run removed."})
    assert withdrawn["status"] == "withdrawn"
    assert _get(wave, path)["withdrawal"]["reason"] == "Run removed."

    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "acme", wave.owner.id)
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.post(path + "/withdraw", {"rev": withdrawn["rev"]}, status=404) == {
        "error": "not_found"
    }


def test_round_four_replacement_run_cannot_grant_private_governance_access(wave, monkeypatch):
    path, edition, seal = _publish_private_run_note(wave, monkeypatch)
    successor, request = _create(wave, **_NOTE, supersedes_id=edition["id"])
    assert wave.post(successor + "/publish", request)["publicationStatus"] == "published"
    current = _get(wave, path)
    assert current["status"] == "superseded"

    with _library(wave) as db, db:
        db.execute(
            "UPDATE runs SET manifest_sha256=?, case_kind='public', "
            "issuer_id='OTHER', issuer_key='id:OTHER' WHERE folder=?",
            ("f" * 64, seal.parent.name),
        )
    assert _get(wave, path)["status"] == "superseded"
    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, "acme", wave.owner.id)

    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert wave.post(path + "/withdraw", {"rev": current["rev"]}, status=404) == {
        "error": "not_found"
    }


@pytest.mark.parametrize("when", ["window_a", "after_receipt"])
def test_round_one_committed_revocation_returns_four_field_reply(wave, monkeypatch, tmp_path, when):
    catalog = tmp_path / "catalog"
    _activate(wave, monkeypatch, catalog=catalog)
    path, request, seal = _claim_draft(wave, catalog)
    if when == "window_a":
        _interrupt(wave, monkeypatch, path, request, window="A")
        _lose_claim_source(wave, seal, "licence")
    else:
        publish = publication_service.publish

        def revoke_after_publish(*args, **kwargs):
            replayed = publish(*args, **kwargs)
            _lose_claim_source(wave, seal, "licence")
            return replayed

        monkeypatch.setattr(publication_service, "publish", revoke_after_publish)
    assert wave.post(path + "/publish", request) == {
        "id": int(path.rsplit("/", 1)[1]),
        "status": "published",
        "publicationStatus": (
            "publication_recorded_delivery_withheld" if when == "window_a" else "published"
        ),
        "replayed": when == "window_a",
    }
    with _host(wave) as host:
        assert host.execute("SELECT COUNT(*) FROM note_publications").fetchone() == (
            0 if when == "window_a" else 1,
        )


def _right_flags(rights):
    return {key for key in _RIGHTS if rights[key]}


def test_ex_40b_03_public_restricted_and_unknown_source_licences(wave, monkeypatch):
    path, _, _, request, (_, token), _ = _comparison_audience(wave, monkeypatch)
    edition = wave.post(path + "/publish", request)
    assert _right_flags(edition["rights"]) == _RIGHTS
    limited = {
        "ai_allowed": False,
        "share_excerpts": False,
        "redistribute_allowed": False,
        "export_allowed": False,
        "login_only": True,
    }
    for entry, reasons in [
        (limited, {"source_licence_no_" + key for key in _RIGHTS - {"display"}}),
        ({"item": "incomplete"}, {"unknown_source_licence"}),
    ]:
        _set_licences(wave, json.dumps({"run:A1": entry}))
        rights = _get(wave, path, token=token)["rights"]
        assert _right_flags(rights) == {"display"}
        component = next(item for item in rights["components"] if item["componentId"] == "run:A1")
        assert set(component["reasons"]) == reasons
        assert wave.post(path + "/export", _EXPORT, status=403, token=token) == {
            "error": "export_not_permitted",
            "rights": rights,
        }
    with _host(wave) as db, db:
        db.execute("PRAGMA ignore_check_constraints=ON")
        db.execute("UPDATE adm_settings SET value_json='{' WHERE key='iq_source_licences'")
    assert _right_flags(_get(wave, path)["rights"]) == {"display"}


def test_ex_40b_03_private_edition_allows_link_and_refuses_export(wave, monkeypatch):
    (reader, token), _ = _plain_audience(wave, monkeypatch)
    _deal(wave, reader)
    path, request = _create(wave, **_NOTE, mnpi_label="private")
    wave.post(path + "/publish", request | {"intended_audience": [reader]})
    assert _deliver(wave, path, "private-link", reader)["deliveries"][0]["status"] == "delivered"
    for who in (None, token):
        rights = _get(wave, path, token=who)["rights"]
        assert _right_flags(rights) == {"display", "process", "quote"}
        assert rights["components"][0]["reasons"] == ["private_mnpi_restriction"]
        assert wave.post(path + "/export", _EXPORT, status=403, token=who) == {
            "error": "export_not_permitted",
            "rights": rights,
        }


def _revoke(wave, recipient, issuer):
    authority = json.loads(wave.authority.read_text(encoding="utf-8"))
    authority["revoked_grants"].append({"actor_id": recipient, "issuer_id": issuer})
    wave.authority.write_text(json.dumps(authority), encoding="utf-8")


def test_round_three_case_folded_grant_matches_private_delivery_and_reads(wave, monkeypatch):
    (reader, token), _ = _plain_audience(wave, monkeypatch)
    _deal(wave, reader)
    path, request = _create(wave, issuer_id="ACME", mnpi_label="private")
    edition = wave.post(path + "/publish", request | {"intended_audience": [reader]})
    assert edition["publicationStatus"] == "published"
    assert edition["issuer_id"] == "ACME"
    assert _deliver(wave, path, "case-folded", reader)["deliveries"][0]["status"] == "delivered"
    assert _get(wave, path, token=token)["id"] == edition["id"]
    assert [note["id"] for note in _get(wave, "/notes", token=token)["notes"]] == [edition["id"]]
    with install.connect(wave.accounts / iq_store.FILE, "ro") as iq, _host(wave) as host:
        options = {"actor_id": reader, "outside": (wave.accounts, wave.root, wave.host)}
        for find in (notes.search, memory.institutional_recall):
            hits = find(iq, host, "maturities", **options)
            assert [hit.idea_id for hit in hits] == [edition["id"]]

    _revoke(wave, reader, "ACME")

    denied = _deliver(wave, path, "case-folded-revoked", reader, status=403)
    assert denied["error"] == "delivery_rights_denied"
    assert _get(wave, path, token=token, status=404) == {"error": "not_found"}


def test_ex_40b_03_mixed_recipient_decisions_and_ex_40b_04_live_revocation(wave, monkeypatch):
    path, note, _, request, (reader, token), (peer, peer_token) = _comparison_audience(
        wave, monkeypatch
    )
    wave.post(path + "/publish", request)
    assert _get(wave, path, token=peer_token)["id"] == note["id"]
    _revoke(wave, peer, "ISS-C")
    mixed = _deliver(wave, path, "mixed", reader, peer)
    assert {row["recipientId"]: row["status"] for row in mixed["deliveries"]} == {
        reader: "delivered",
        peer: "withheld",
    }
    denied = _deliver(wave, path, "denied", peer, status=403)
    assert denied["error"] == "delivery_rights_denied"
    [withheld] = denied["deliveries"]
    assert withheld["recipientId"] == peer and withheld["status"] == "withheld"
    assert withheld["rights"]["display"] is False
    _revoke(wave, reader, "ISS-C")
    for suffix in ("", "/deliveries"):
        assert _get(wave, path + suffix, status=404, token=token) == {"error": "not_found"}
    assert not _get(wave, "/notes", token=token)["notes"]
    assert wave.post(path + "/export", _EXPORT, status=404, token=token) == {"error": "not_found"}
    _revoke(wave, wave.owner.id, "ISS-C")
    assert _deliver(wave, path, "mixed", reader, peer, status=404) == {"error": "not_found"}
    assert wave.rows("SELECT status FROM pub_operations") == [("receipt_recorded",)]
    assert sorted(wave.rows("SELECT status FROM pub_deliveries")) == [("delivered",), ("withheld",)]


def test_round_two_private_delivery_uses_readers_full_issuer_scope(wave, monkeypatch):
    path, note, _, request, (reader, token), _ = _comparison_audience(
        wave, monkeypatch, public=False
    )
    extra = "scope-only"
    with wave.deps.store.write() as iq:
        version = thesis.latest_version(iq, note["id"])
        assert version is not None
        scope = (*version.issuers, extra)
        iq.execute(
            "UPDATE thesis_versions SET issuers=? WHERE id=?", (json.dumps(scope), version.id)
        )
    [entry] = note["entries"]
    pinned = {pin["issuerKey"] for pin in entry["typed_result"]["sourcePins"]}
    with _host(wave) as host, host:
        for issuer in {*scope, *pinned}:
            canonical = entitlements.canonical_issuer_id(issuer)
            assert canonical is not None
            for key in {issuer, canonical}:
                grant = DealEntitlementDto(key, reader, "private_read", wave.owner.id, _AT)
                entitlements.grant_entitlement(host, grant)
    wave.post(path + "/publish", request | {"intended_audience": [wave.owner.id, reader]})
    assert _get(wave, path, token=token)["id"] == note["id"]

    with _host(wave) as host, host:
        entitlements.revoke_entitlement(host, extra, reader)
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}
    refused = _deliver(wave, path, "private-scope", reader, status=403)
    assert refused["error"] == "delivery_rights_denied"
    [receipt] = refused["deliveries"]
    assert not receipt["rights"]["display"]


def _replace_seal(wave, folder, pins):
    run = Layout(wave.root).runs / folder
    admitted = AdmittedSignalSet(
        "a" * 16, (AdmittedSignalItem(12, "news", "https://example.test/feed", True, 1, 1),)
    )
    seal = {"signal_authority_schema": "signal_authority/1", "signal_authority": admitted.to_dict()}
    manifest = json.dumps(seal).encode()
    digest = sha256(manifest).hexdigest()
    (run / f"delivery-{digest}.json").write_bytes(manifest)
    old = next(pin["digest"] for pin in pins if pin["run_id"] == folder)
    receipt, completion = next(
        (path, data)
        for path in run.glob("completed-*.json")
        if (data := json.loads(path.read_bytes()))["delivery_manifest_sha256"] == old
    )
    inner = json.dumps(seal | {"files": {}}).encode()
    (run / "deliveries" / completion["delivery_id"] / "delivery.json").write_bytes(inner)
    completion.update(delivery_manifest_sha256=digest, delivery_sha256=sha256(inner).hexdigest())
    encoded = json.dumps(completion).encode()
    receipt.unlink()
    completion_digest = sha256(encoded).hexdigest()
    (run / f"completed-{completion_digest}.json").write_bytes(encoded)
    with _library(wave) as db, db:
        db.execute(
            "UPDATE runs SET manifest_sha256=?, completion_sha256=? WHERE folder=?",
            (digest, completion_digest, folder),
        )
    with wave.deps.store.write() as db:
        replacement = [pin | {"digest": digest} if pin["run_id"] == folder else pin for pin in pins]
        db.execute("UPDATE pub_operations SET pins_json=?", (json.dumps(replacement),))
    assert len(cpos_history.run_signal_authority(run, digest).items) == 1
    with pytest.raises(release.RunWithheld):
        release.run_sources(run, digest)


def _carry_session_source(wave, draft):
    with closing(signal_store.open_db(wave.root)) as db:
        source = _admit_signal(db)
    with wave.deps.store.write() as db:
        holder = signal_carry.Holder("session", draft["entries"][0]["source_session_id"])
        signal_carry.carry(db, holder, (source,), now=datetime.now(UTC))
    return source


def _signal_note(wave, monkeypatch):
    _activate(wave, monkeypatch, include_other=False)
    _enable(wave)
    note = wave.post(
        "/notes/bound",
        _NOTE | {"operation_id": "bound-signal", "mnpi_label": "public"},
        status=201,
    )["note"]
    with closing(signal_store.open_db(wave.root)) as db:
        source = _admit_signal(db)
    with wave.deps.store.write() as db:
        holder = signal_carry.Holder("session", note["session_id"])
        signal_carry.carry(db, holder, (source,), now=datetime.now(UTC))
    request = {"rev": note["rev"], "operation_id": "publish-signal"}
    return f"/notes/{note['id']}", request, source


def test_round_two_signal_source_controls_library_search_and_recall(wave, monkeypatch):
    path, request, source = _signal_note(wave, monkeypatch)
    edition = wave.post(path + "/publish", request)
    assert edition["publicationReceipt"]["trace"]["pins"] == []
    _assert_source_listings(wave, None, edition["id"], visible=True)

    with closing(signal_store.open_db(wave.root)) as db:
        signal_store.set_source_policy(db, source.source_id, ai_permitted=False)
    _assert_source_listings(wave, None, edition["id"], visible=False)


def test_missing_signal_store_blocks_ordinary_read_listing_and_export(wave, monkeypatch):
    path, request, source = _signal_note(wave, monkeypatch)
    licence = {
        "ai_allowed": True,
        "share_excerpts": True,
        "redistribute_allowed": True,
        "export_allowed": True,
        "login_only": False,
    }
    _set_licences(wave, json.dumps({f"signal_id:{source.source_id}": licence}))
    edition = wave.post(path + "/publish", request)
    assert _get(wave, path)["id"] == edition["id"]
    assert [note["id"] for note in _get(wave, "/notes")["notes"]] == [edition["id"]]
    _assert_source_listings(wave, None, edition["id"], visible=True)
    exported = wave.post(path + "/export", _EXPORT)
    assert exported["replayed"] is False

    signal = wave.root / "signal" / "signal.db"
    backup = signal.read_bytes()
    signal.unlink()
    assert _get(wave, path, status=404) == {"error": "not_found"}
    assert _get(wave, "/notes") == {"notes": []}
    _assert_source_listings(wave, None, edition["id"], visible=False)
    assert wave.post(path + "/export", _EXPORT, status=404) == {"error": "not_found"}

    signal.write_bytes(backup)
    assert _get(wave, path)["id"] == edition["id"]
    assert [note["id"] for note in _get(wave, "/notes")["notes"]] == [edition["id"]]
    _assert_source_listings(wave, None, edition["id"], visible=True)
    replayed = wave.post(path + "/export", _EXPORT)
    assert replayed["replayed"] is True
    assert replayed["exportSha256"] == exported["exportSha256"]


def test_round_two_comparison_is_listed_with_live_comparison_access(wave, monkeypatch):
    path, note, _, catalog = _comparison_note(wave, monkeypatch, public=True)
    request = {"rev": note["rev"], "operation_id": "list-comparison", "eligible_rows_only": True}
    wave.post(path + "/publish", request)
    _assert_source_listings(wave, catalog, note["id"], visible=True, query="cohort")


@pytest.mark.parametrize("fault", ["unreadable", "missing", "revoked"])
def test_round_two_signal_recovery_distinguishes_read_failure_from_revocation(
    wave, monkeypatch, fault
):
    path, request, source = _signal_note(wave, monkeypatch)
    _interrupt(wave, monkeypatch, path, request, window="A")
    if fault == "revoked":
        with closing(signal_store.open_db(wave.root)) as db:
            signal_store.set_source_policy(db, source.source_id, ai_permitted=False)
        withheld = wave.post(path + "/publish", request)
        assert withheld["publicationStatus"] == "publication_recorded_delivery_withheld"
        assert wave.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]
    else:
        signal = wave.root / "signal" / "signal.db"
        backup = signal.with_suffix(".saved")
        signal.rename(backup)
        if fault == "unreadable":
            signal.write_text("unreadable", encoding="utf-8")
        assert wave.post(path + "/publish", request, status=422) == {
            "error": "resolver_unavailable"
        }
        assert wave.rows("SELECT status FROM pub_operations") == [("committed_iq",)]
        with _host(wave) as host:
            assert host.execute("SELECT COUNT(*) FROM note_publications").fetchone() == (0,)
        backup.replace(signal)
        assert wave.post(path + "/publish", request)["publicationStatus"] == "published"


@pytest.mark.parametrize(
    "fault", ["source_id", "source_kind", "unavailable_signal_store", "missing_signal_store"]
)
def test_round_one_blocks_revoked_carried_signal_before_commit(wave, monkeypatch, fault):
    path, draft, _, request, _, _ = _comparison_audience(wave, monkeypatch)
    source = _carry_session_source(wave, draft)
    assert wave.post(path + "/publish-preview", request)["eligible"]
    signal = wave.root / "signal" / "signal.db"
    licence_key = f"signal_id:{source.source_id}"
    if fault == "unavailable_signal_store":
        signal.write_text("unreadable", encoding="utf-8")
    elif fault == "missing_signal_store":
        signal.unlink()
    elif fault == "source_kind":
        _set_licences(
            wave,
            json.dumps({"signal:news": {"revoked": True}, licence_key: {"revoked": False}}),
        )
    else:
        _set_licences(wave, json.dumps({licence_key: {"revoked": True}}))
    _assert_precommit_refusal(wave, path, request)
    assert wave.rows("SELECT status FROM research_notes") == [("draft",)]
    assert wave.rows("SELECT operation_id FROM pub_operations") == []
    with _host(wave) as host:
        assert host.execute("SELECT COUNT(*) FROM note_publications").fetchone() == (0,)


@pytest.mark.parametrize("fault", ["missing", "nonempty"])
def test_ex_40b_03_unreleased_run_seal_denies_display(wave, monkeypatch, fault):
    path, _, _, request, (_, token), _ = _comparison_audience(wave, monkeypatch)
    edition = wave.post(path + "/publish", request)
    pins = edition["publicationReceipt"]["trace"]["pins"]
    if fault == "nonempty":
        _replace_seal(wave, "A1", pins)
    else:
        digest = next(pin["digest"] for pin in pins if pin["run_id"] == "A1")
        (Layout(wave.root).runs / "A1" / f"delivery-{digest}.json").unlink()
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}
    assert wave.post(path + "/export", _EXPORT, status=404, token=token) == {"error": "not_found"}


def test_ex_40b_03_signal_holder_collision_and_live_signal_restrictions(wave, monkeypatch):
    from test_iq_10d_http_and_10c_return import _answer

    path, note, saved, request, (_, token), _ = _comparison_audience(wave, monkeypatch)
    entry = note["entries"][0]
    mid = _answer(wave, sid=entry["source_session_id"], body="A retained source.")[
        "source_message_id"
    ]
    with closing(signal_store.open_db(wave.root)) as db:
        source = _admit_signal(db)
    now = datetime.now(UTC)
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET message_id=? WHERE id=?", (mid, saved["resultId"]))
        db.execute("UPDATE note_entries SET source_message_id=? WHERE id=?", (mid, entry["id"]))
        db.execute(
            """INSERT INTO drafts (id, session_id, name, sha256, stored_in, label, origin, made_at)
               VALUES (?, ?, 'Signal draft', ?, ?, 'public', 'model', ?)""",
            (note["id"], entry["source_session_id"], "a" * 64, "b" * 32, _AT),
        )
        signal_carry.carry(db, signal_carry.Holder("draft", note["id"]), (source,), now=now)
    assert _right_flags(wave.post(path + "/publish", request)["rights"]) == _RIGHTS
    with wave.deps.store.write() as db:
        holder = signal_carry.Holder("message", mid)
        signal_carry.carry(db, holder, (source,), now=now)
    rights = _get(wave, path, token=token)["rights"]
    assert _right_flags(rights) == {"display"}
    assert any(item["reasons"] == ["unknown_source_licence"] for item in rights["components"])
    assert wave.post(path + "/export", _EXPORT, status=403, token=token)["error"] == (
        "export_not_permitted"
    )
    licence_key = f"signal_id:{source.source_id}"
    _set_licences(wave, json.dumps({licence_key: {"revoked": True}}))
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}
    _set_licences(
        wave,
        json.dumps({"signal:news": {"revoked": True}, licence_key: {"revoked": False}}),
    )
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}
    _set_licences(wave, "{}")
    (wave.root / "signal" / "signal.db").write_text("unreadable", encoding="utf-8")
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}


def _two_editions(wave, monkeypatch):
    (reader, both_token), (peer, successor_only) = _plain_audience(wave, monkeypatch)
    prior_path, request = _create(wave, **_NOTE, title="First credit view")
    admin = _other_id(wave)
    prior = wave.post(prior_path + "/publish", request | {"intended_audience": [admin, reader]})
    next_path, request = _create(wave, **_NOTE, title="Next credit view", supersedes_id=prior["id"])
    current = wave.post(
        next_path + "/publish", request | {"intended_audience": [admin, reader, peer]}
    )
    return prior_path, next_path, prior, current, both_token, successor_only


def test_ex_40b_05_lifecycle_patch_precedence_and_lineage_visibility(wave, monkeypatch):
    prior_path, next_path, prior, current, both_token, successor_only = _two_editions(
        wave, monkeypatch
    )
    assert wave.call("PATCH", "/iq" + next_path, {"rev": 1}, status=409, token=None) == {
        "error": "revision_conflict"
    }
    for token in (None, wave.other):
        assert _deliver(wave, prior_path, "old", prior["author_id"], status=409, token=token) == {
            "error": "revision_conflict"
        }
        assert wave.post(prior_path + "/export", _EXPORT, status=409, token=token) == {
            "error": "revision_conflict"
        }
    assert wave.call("PATCH", "/iq" + next_path, {"rev": 1}, status=403, token=both_token) == {
        "error": "forbidden"
    }
    admin = _other_id(wave)
    reader = next(
        account_id
        for account_id in prior["publicationReceipt"]["intendedAudience"]
        if account_id != admin
    )
    with _host(wave) as host, host:
        entitlements.grant_feature(
            host, UserFeatureGrantDto(reader, "iq_research_notes", True, wave.owner.id, _AT)
        )
    for token in (wave.other, both_token):
        assert wave.call("PATCH", "/iq" + next_path, {"rev": 1}, status=404, token=token) == {
            "error": "not_found"
        }
    assert wave.post(prior_path + "/export", _EXPORT, status=404, token=both_token) == {
        "error": "not_found"
    }
    historical = _get(wave, prior_path, token=both_token)
    assert historical["status"] == "superseded" and "rights" not in historical
    assert historical["lineage"]["successorEditionId"] == current["id"]
    assert historical["lineage"]["successorEditionStatus"] == "published"
    visible = _get(wave, next_path, token=both_token)
    assert visible["supersedes_id"] == visible["lineage"]["priorEditionId"] == prior["id"]
    assert visible["lineage"]["priorEditionStatus"] == "superseded"
    hidden = _get(wave, next_path, token=successor_only)
    assert hidden["supersedes_id"] is None
    assert all(hidden["lineage"][f"priorEdition{key}"] is None for key in ("Id", "Title", "Status"))
    assert prior["title"] not in json.dumps(hidden)
    last_path, request = _create(wave, **_NOTE, supersedes_id=current["id"])
    wave.post(last_path + "/publish", request | {"intended_audience": [wave.owner.id]})
    assert _get(wave, next_path, token=both_token)["lineage"]["successorEditionId"] is None


def test_round_two_note_list_reads_account_labels_once(wave, monkeypatch):
    _two_editions(wave, monkeypatch)
    accounts_ro = iq_chat._accounts_ro
    reads = []

    def count_read(path):
        reads.append(path)
        return accounts_ro(path)

    monkeypatch.setattr(iq_chat, "_accounts_ro", count_read)
    listed = _get(wave, "/notes")["notes"]
    assert len(listed) == 2
    assert all(edition["publicationReceipt"]["audienceLabels"] for edition in listed)
    assert reads == [wave.accounts]


def test_ex_40b_06_withdraws_superseded_and_live_editions(wave, monkeypatch):
    prior_path, next_path, prior, current, token, _ = _two_editions(wave, monkeypatch)
    rev = _get(wave, prior_path)["rev"]
    request = {"rev": rev, "reason": "Replaced by the covenant update."}
    assert wave.post(prior_path + "/withdraw", request | {"reason": "  "}, status=400) == {
        "error": "invalid_request"
    }
    draft, _ = _create(wave, **_NOTE)
    assert wave.post(
        prior_path + "/withdraw",
        request | {"successor_note_id": int(draft.split("/")[-1])},
        status=422,
    ) == {"error": "invalid_successor"}
    withdrawn = wave.post(prior_path + "/withdraw", request | {"successor_note_id": current["id"]})
    assert withdrawn["status"] == "withdrawn"
    assert withdrawn["withdrawal"]["successorNoteId"] == current["id"]
    assert wave.rows("SELECT note_id, reason, successor_note_id FROM pub_withdrawals") == [
        (prior["id"], request["reason"], current["id"])
    ]
    reason = "Withdrawn pending executed terms."
    wave.post(next_path + "/withdraw", {"rev": current["rev"], "reason": reason})
    for suffix in ("", "/deliveries"):
        assert _get(wave, next_path + suffix, token=token, status=404) == {"error": "not_found"}
    assert _deliver(wave, next_path, "withdrawn", wave.owner.id, token=token, status=404) == {
        "error": "not_found"
    }
    assert wave.post(next_path + "/export", _EXPORT, status=404, token=token) == {
        "error": "not_found"
    }
    assert _get(wave, "/notes", token=token)["notes"] == []
    for who in (None, wave.other):
        recorded = _get(wave, next_path, token=who)
        assert recorded["withdrawal"]["reason"] == reason and "rights" not in recorded
        assert _get(wave, next_path + "/deliveries", token=who) == {"deliveries": []}
