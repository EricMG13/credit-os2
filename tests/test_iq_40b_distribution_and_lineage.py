"""Frozen 40B examples at the HTTP and persisted-record boundaries."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from hashlib import sha256

import pytest
import test_iq_40a_publication_authority as authority_tests
from test_iq_40a_publication_authority import _ACTIVATION, ProofKey, _create, _host, configure
from test_iq_40a_resolver_and_publish import (
    _AT,
    _NOTE,
    _SYNTHESIS_OMISSION,
    _activate,
    _comparison_note,
    _deal,
    _interrupt,
    _library,
    _migrate_message_keep,
    _other_id,
    _pinned_comparison,
)

from deploy_workflow.accounts import invites, sessions, store
from deploy_workflow.handoff_contract import AdmittedSignalItem, AdmittedSignalSet
from deploy_workflow.inbox import runs
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    install,
    publication_service,
    publications_schema,
    release,
    signal_carry,
)
from deploy_workflow.owners import cpos_history
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from react_frontend import admission, routes_notes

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
            ("INSERT INTO pub_edition_meta VALUES (?, NULL, ?)", (note["id"], _AT)),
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


def _comparison_audience(wave, monkeypatch):
    key = ProofKey()
    monkeypatch.setattr(authority_tests, "ProofKey", lambda: key)
    path, note, saved, _ = _comparison_note(wave, monkeypatch, public=True)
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


_SOURCE = signal_carry.Carried(12, "news", "https://example.test/feed", True, 1, 1, "a" * 16)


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
    now = datetime.now(UTC)
    with wave.deps.store.write() as db:
        db.execute("UPDATE typed_results SET message_id=? WHERE id=?", (mid, saved["resultId"]))
        db.execute("UPDATE note_entries SET source_message_id=? WHERE id=?", (mid, entry["id"]))
        db.execute(
            """INSERT INTO drafts (id, session_id, name, sha256, stored_in, label, origin, made_at)
               VALUES (?, ?, 'Signal draft', ?, ?, 'public', 'model', ?)""",
            (note["id"], entry["source_session_id"], "a" * 64, "b" * 32, _AT),
        )
        signal_carry.carry(db, signal_carry.Holder("draft", note["id"]), (_SOURCE,), now=now)
    assert _right_flags(wave.post(path + "/publish", request)["rights"]) == _RIGHTS
    with wave.deps.store.write() as db:
        holder = signal_carry.Holder("message", mid)
        signal_carry.carry(db, holder, (_SOURCE,), now=now)
    rights = _get(wave, path, token=token)["rights"]
    assert _right_flags(rights) == {"display"}
    assert any(item["reasons"] == ["unknown_source_licence"] for item in rights["components"])
    assert wave.post(path + "/export", _EXPORT, status=403, token=token)["error"] == (
        "export_not_permitted"
    )
    _set_licences(wave, json.dumps({"signal_id:12": {"revoked": True}}))
    assert _get(wave, path, status=404, token=token) == {"error": "not_found"}
    _set_licences(wave, "{}")
    signal_dir = wave.root / "signal"
    signal_dir.mkdir(exist_ok=True)
    (signal_dir / "signal.db").write_text("unreadable", encoding="utf-8")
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
