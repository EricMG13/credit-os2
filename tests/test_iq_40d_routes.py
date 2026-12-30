"""Exercise the mounted 40D HTTP routes against the independent EX-40D-04 key."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import UTC, datetime
from shutil import copytree
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote

import pytest
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _deal, _library, _other_id
from test_iq_40b_distribution_and_lineage import _reader_account, _revoke, _set_licences
from test_iq_40d_docs_and_rights import _draft, _executed, _index, _stores
from test_iq_40d_handover_recovery import _interrupt_edition, _set_switch
from test_iq_40d_monitoring_signal import _PUBLISHED
from test_p4_01c_notes_evidence_routes import _POLICY

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.credit_os import library_store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import (
    claims,
    install,
    monitoring_job,
    publication_service,
    theme_claims,
    theme_evidence,
    thesis,
)
from deploy_workflow.iq.store import FILE
from deploy_workflow.storage_core.publications import DealEntitlementDto
from react_frontend import routes_notes

pytest_plugins = ["test_iq_40d_handover_recovery"]
_FIELDS = "SELECT event_id,status,current_note_id,event_rev FROM review_events ORDER BY event_id"
_ADMIN = "/admin/monitoring/status"
_DOCS = "/doc-versions"
_ALIASES = _DOCS + "/aliases"
_REPLACEMENTS = "/doc-replacements"
_DENIALS = ("issuer", "revoked", "before_lock", "preliminary_doc_id", "executed_doc_id")


@pytest.fixture
def live(wave, monkeypatch):
    _activate(wave, monkeypatch)
    # Wave retains the account created before _mint_accounts sets its profile.
    with closing(store.open_db(wave.accounts, create=False)) as db:
        owner = sessions.session_account(db, wave.token, now=datetime.now(UTC))
    assert owner is not None
    assert (owner.id, owner.profile_type) == (wave.owner.id, "admin")
    wave.owner = owner
    return wave


def _version(data):
    return {key: value for key, value in asdict(data).items() if key != "now"}


def _legacy_publish(wave, dbs, note, payload):
    return routes_notes.handle_note_publish_post(
        wave.owner, note, stores=routes_notes.NoteStores(*dbs), payload=payload, policy=_POLICY
    )


def _register_pair(wave):
    _deal(wave, wave.owner.id)
    pre = _index(wave)
    first = wave.post(_DOCS, _version(pre) | {"actor_id": -1})["doc_id"]
    executed = _executed(pre, release_at="2026-12-01T14:00:00+01:00")
    second = wave.post(_DOCS, _version(executed))["doc_id"]
    assert wave.rows("SELECT DISTINCT verified_by FROM doc_versions") == [(wave.owner.id,)]
    alias = {"alias_ref": "alternate-terms", "doc_id": first, "doc_sha256": pre.doc_sha256}
    replacement = {
        "preliminary_doc_id": first,
        "executed_doc_id": second,
        "summary": "Final terms.",
    }
    return pre, alias, replacement


def test_mounted_document_routes_and_monitoring_controls(live, monkeypatch):
    pre, alias, replacement = _register_pair(live)
    assert live.post(_ALIASES, alias | {"actor_id": -1})["doc_id"] == alias["doc_id"]
    assert live.call("GET", "/iq" + _ADMIN) == {"jobs": []}
    for action, paused in (("pause", 1), ("resume", 0), ("run", 0)):
        jobs = live.post(_ADMIN, {"action": action, "job_name": "executed_terms"})["jobs"]
        assert jobs[0]["paused"] == paused
    path, request = _create(live, issuer_id="acme")
    pins_path = path + "/doc-pins"
    pin = {
        "doc_id": alias["doc_id"],
        "role": "current_basis",
        "operation_id": "pin",
        "expected_rev": request["rev"],
    }
    rev = live.post(pins_path, pin)["rev"]
    common = {"issuerId": "acme", "instrumentId": "TRANCHE-A", "title": "Terms"}
    base = f"/report/{pre.run_folder}#evidence/sources/-/file-"
    docs = [
        {
            **common,
            "docId": replacement[f"{stage}_doc_id"],
            "stage": stage,
            "evidenceUrl": f"{base}{i}",
        }
        for i, stage in enumerate(("preliminary", "executed"))
    ]
    assert live.call("GET", "/iq" + pins_path) == {
        "noteId": int(path.rsplit("/", 1)[1]),
        "availableDocuments": docs,
        "pins": [docs[0] | {"role": "current_basis", "claimId": None}],
    }
    assert live.call("GET", "/iq" + pins_path, token=live.other, status=404)
    live.post(pins_path, pin, token=live.other, status=404)
    edition = live.post(path + "/publish", request | {"rev": rev})
    monkeypatch.setattr(monitoring_job, "uuid4", lambda: SimpleNamespace(hex="terms:E1/final%"))
    replaced = live.post(_REPLACEMENTS, replacement | {"actor_id": -1})
    sql = "SELECT replacement_id, verified_by FROM doc_replacements"
    assert live.rows(sql) == [(replaced["replacement_id"], live.owner.id)]
    [event] = _assert_review_metadata(live, path, 1)["openItems"]
    assert event["triggerKind"] == "executed_terms"
    action = {
        "disposition": "no_change",
        "reason": "Terms had no credit impact.",
        "expected_event_rev": event["eventRev"],
        "operation_id": "disposition",
    }
    url = f"{path}/reviews/{quote(event['eventId'], safe='')}/disposition"
    with monkeypatch.context() as patch:
        disposition = Mock()
        patch.setattr(routes_notes.review_queue, "record_disposition", disposition)
        live.post(f"{path}/reviews/terms%2F%2E%2E%2Ffinal/disposition", action, status=404)
        disposition.assert_not_called()
    assert live.post(url, action)["event"]["status"] == "no_change"
    assert live.post(f"{path}/reviews/terms:E1/final%25/disposition", action)["replayed"]
    assert live.call("GET", "/iq/review-queue")["items"] == []
    withdrawn = live.post(path + "/withdraw", {"rev": edition["rev"]})
    assert (withdrawn["id"], withdrawn["status"]) == (edition["id"], "withdrawn")
    _assert_review_metadata(live, path, 0)


def _assert_review_metadata(wave, path, count):
    reviews = wave.call("GET", "/iq" + path + "/reviews")
    for view in (wave.call("GET", "/iq" + path), wave.call("GET", "/iq/notes")["notes"][0]):
        assert view["openReviewCount"] == count
        assert view["reviewStateToken"] == reviews["reviewStateToken"]
    return reviews


def test_document_registration_requires_admin_even_with_issuer_access(live):
    pre, alias, replacement = _register_pair(live)
    reader, token = _reader_account(live, "Monitor")
    _deal(live, reader)
    version = _version(pre) | {"instrument_id": "TRANCHE-B"}
    for path, payload in ((_DOCS, version), (_ALIASES, alias), (_REPLACEMENTS, replacement)):
        body = payload | {"actor_id": live.owner.id}
        assert live.post(path, body, token=token, status=403) == {"error": "forbidden"}
    assert live.rows("SELECT COUNT(*) FROM doc_versions") == [(2,)]
    assert live.rows("SELECT * FROM doc_version_aliases") == []
    assert live.rows("SELECT * FROM doc_replacements") == []


@pytest.mark.parametrize("denied", _DENIALS)
def test_document_mutations_reject_wrong_issuer_or_revoked_actor(live, monkeypatch, denied):
    pre, alias, replacement = _register_pair(live)
    other = _other_id(live)
    fresh = _version(pre) | {"canonical_doc_key": "fresh-terms"}
    targets = ((_DOCS, fresh), (_ALIASES, alias), (_REPLACEMENTS, replacement))
    if denied == "issuer":
        with _host(live) as host, host:
            grant = DealEntitlementDto("other", other, "private_read", live.owner.id, _PUBLISHED)
            entitlements.grant_entitlement(host, grant)
    else:
        _deal(live, other)
        if denied == "revoked":
            authority = json.loads(live.authority.read_text())
            authority["revoked_grants"] = [{"actor_id": other, "issuer_id": "acme"}]
            live.authority.write_text(json.dumps(authority))
        elif denied == "before_lock":

            def revoke_before_lock(db):
                _set_licences(live, '{"run:P40A":{"revoked":true}}')
                return routes_notes.write_transaction(db)

            monkeypatch.setattr(routes_notes.doc_versions, "write_transaction", revoke_before_lock)
        else:
            allowed = routes_notes._document_allowed
            denied_doc = replacement[denied]

            def document_allowed(stores, doc, actor):
                return doc["doc_id"] != denied_doc and allowed(stores, doc, actor)

            monkeypatch.setattr(routes_notes, "_document_allowed", document_allowed)
            targets = targets[-1:]
    evaluate = Mock(wraps=monitoring_job.evaluate_executed_terms)
    monkeypatch.setattr(monitoring_job, "evaluate_executed_terms", evaluate)
    saved = (
        "SELECT * FROM doc_versions ORDER BY doc_id",
        "SELECT * FROM doc_version_aliases ORDER BY alias_ref",
        "SELECT * FROM doc_replacements",
        "SELECT * FROM monitoring_jobs",
    )
    before = [live.rows(sql) for sql in saved]
    for path, payload in targets:
        if denied == "before_lock":
            _set_licences(live, "{}")
        body = payload | {"actor_id": live.owner.id}
        assert live.post(path, body, token=live.other, status=404)["error"] == "not_found"
    assert [live.rows(sql) for sql in saved] == before
    evaluate.assert_not_called()


def test_duplicate_document_requires_live_access_to_original_run(live):
    _deal(live, live.owner.id)
    pre = _index(live)
    original = live.post(_DOCS, _version(pre))
    runs = Layout(live.root).runs
    copytree(runs / pre.run_folder, runs / "P40B")
    with _library(live) as db:
        row = library_store.get_run_row(db, pre.run_folder)
        payload = library_store.get_run_payload(db, pre.run_folder)
        assert row is not None and payload is not None
        doc = library_store.EvidenceDocument(
            pre.source_ref, "Terms", "Uploaded", "read", "", sha256=pre.doc_sha256
        )
        write = library_store.RunWrite(row | {"folder": "P40B", "run_key": "P40B"}, payload, [doc])
        library_store.upsert_runs_atomic(db, upserts=[write], remove_folders=[], meta_updates={})
    body = _version(pre) | {"run_folder": "P40B", "canonical_doc_key": "K3"}
    aliases = "SELECT alias_ref,doc_id FROM doc_version_aliases"
    _set_licences(live, '{"run:P40A":{"revoked":true}}')
    assert live.post(_DOCS, body, status=404) == {"error": "not_found"}
    assert live.rows(aliases) == []
    _set_licences(live, "{}")
    assert live.post(_DOCS, body) == original | {"deduplicated": True}


def test_incomplete_receipted_lineage_leaves_healthy_queue_intact(live, caplog):
    _, alias, replacement = _register_pair(live)
    editions = []
    for key in ("healthy", "incomplete"):
        path, request = _create(live, issuer_id="acme")
        pin = {"doc_id": alias["doc_id"], "role": "current_basis", "operation_id": key}
        rev = live.post(path + "/doc-pins", pin | {"expected_rev": request["rev"]})["rev"]
        editions.append(live.post(path + "/publish", request | {"rev": rev})["id"])
    live.post(_REPLACEMENTS, replacement)
    healthy, incomplete = editions
    baseline = live.call("GET", f"/iq/notes/{healthy}/reviews")
    assert live.call("GET", "/iq/review-queue")["openCount"] == 2
    with _stores(live) as (iq, host), iq:
        sql = "SELECT 1 FROM note_lineage_order WHERE note_id=? AND kind='receipt'"
        assert host.execute(sql, (incomplete,)).fetchone() is not None
        sql = """DELETE FROM thesis_version_topics WHERE version_id IN
                 (SELECT id FROM thesis_versions WHERE idea_id=?)"""
        iq.execute(sql, (incomplete,))
        iq.execute("DELETE FROM thesis_versions WHERE idea_id=?", (incomplete,))
    with _stores(live) as dbs:
        before = [list(db.iterdump()) for db in dbs]
        queue = live.call("GET", "/iq/review-queue")
        assert [list(db.iterdump()) for db in dbs] == before
    assert queue["items"] == baseline["openItems"]
    assert queue["openCount"] == queue["total"] == 1
    assert "Skipping unresolved review lineage (ValueError)." in caplog.text


@pytest.mark.parametrize(
    "path,allow",
    [
        (_DOCS, "POST"),
        (_ALIASES, "POST"),
        (_REPLACEMENTS, "POST"),
        ("/notes/1/doc-pins", "GET, POST"),
        ("/notes/1/reviews", "GET"),
        ("/notes/1/reviews/event-1/disposition", "POST"),
        ("/review-queue", "GET"),
        (_ADMIN, "GET, POST"),
    ],
)
def test_monitoring_routes_deny_unsupported_methods(live, monkeypatch, path, allow):
    handler_class = live.server.RequestHandlerClass
    send = Mock(wraps=handler_class.send_reply)
    monkeypatch.setattr(handler_class, "send_reply", lambda handler, reply: send(handler, reply))
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE"):
        if method not in allow.split(", "):
            assert live.call(method, "/iq" + path, status=405)["error"] == "method_not_allowed"
            assert send.call_args.args[1].headers.get("Allow") == allow


def test_monitoring_admin_and_missing_editions_are_denied(live):
    _, token = _reader_account(live, "Monitor")
    assert live.call("GET", "/iq" + _ADMIN, token=token, status=403)
    assert live.post(_ADMIN, {"action": "run"}, token=token, status=403)
    for tail in ("doc-pins", "reviews"):
        assert live.call("GET", "/iq/notes/1/" + tail, status=404)
    body = {"disposition": "no_change", "expected_event_rev": 1, "operation_id": "missing"}
    assert live.post("/notes/1/reviews/event-1/disposition", body, status=404)


@pytest.mark.parametrize("selection", [None, "id", [""], ["id", "id"]])
def test_publish_rejects_invalid_addressed_event_selection(live, selection):
    path, publish = _create(live, issuer_id="acme")
    payload = publish | {"addressed_event_ids": selection}
    assert live.post(path + "/publish", payload, status=400)["error"] == "invalid_request"
    assert live.rows("SELECT status FROM research_notes") == [("draft",)]
    assert live.rows("SELECT * FROM pub_operations") == []


@pytest.mark.parametrize("enabled", [False, True])
def test_legacy_publish_checks_monitoring_switch_before_refusing_events(live, enabled):
    path, request = _create(live, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    with _stores(live) as connections, pytest.raises(routes_notes.Reply) as refusal:
        _set_switch(connections[1], enabled)
        _legacy_publish(live, connections, note, request | {"addressed_event_ids": ["event"]})
    error = "monitored_publish_required" if enabled else "monitoring_writes_disabled"
    assert refusal.value.status == (422 if enabled else 503)
    assert refusal.value.body == {"error": error}


def _save_judgement(wave, note, statement, *, include_median=False):
    accepted = claims.Accepted("judgement", statement, wave.owner.id)
    rows = [theme_evidence.ThemeClaim(accepted, "id:acme", "credit_view", None, None)]
    if include_median:
        median = claims.Derived(
            "median", "median", (), "id:acme", "leverage", ("FY26",), "x", "4.2"
        )
        rows.append(theme_evidence.ThemeClaim(median, "id:acme", None, None, None))
    with wave.deps.store.write() as db:
        version = thesis.latest_version(db, note)
        assert version is not None
        theme_claims.save(db, version.id, rows)
        assert theme_claims.read(db, version.id) == tuple(rows)


@pytest.mark.parametrize("eligible", [False, True])
@pytest.mark.parametrize("bound", [False, True])
def test_revision_inherits_only_delivered_claims_and_pins(live, eligible, bound):
    _, alias, _ = _register_pair(live)
    path, publish = _create(live, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    _save_judgement(live, note, "Maturities staggered.", include_median=eligible)
    claim_id = ("median" if eligible else "judgement") if bound else None
    pin = {
        "doc_id": alias["doc_id"],
        "claim_id": claim_id,
        "role": "current_basis",
        "operation_id": "pin",
        "expected_rev": publish["rev"],
    }
    rev = live.post(path + "/doc-pins", pin)["rev"]
    prior = live.post(path + "/publish", publish | {"rev": rev, "eligible_rows_only": eligible})
    successor_path, _ = _create(live, supersedes_id=prior["id"], issuer_id="acme")
    new_id = int(successor_path.split("/")[-1])
    sql = """SELECT claim_id FROM theme_claims JOIN thesis_versions
             ON thesis_versions.id = theme_claims.version_id WHERE idea_id=?"""
    assert live.rows(sql, new_id) == [("judgement",)]
    sql = "SELECT doc_id,claim_id FROM note_doc_pins WHERE note_id=?"
    assert live.rows(sql, new_id) == ([] if eligible and bound else [(alias["doc_id"], claim_id)])


def test_suspended_monitoring_keeps_linked_revision_publishable_without_pins(live):
    _, alias, _ = _register_pair(live)
    path, publish = _create(live, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    _save_judgement(live, note, "Maturities staggered.")
    pin = {"doc_id": alias["doc_id"], "role": "current_basis", "operation_id": "pin"}
    rev = live.post(path + "/doc-pins", pin | {"expected_rev": publish["rev"]})["rev"]
    live.post(path + "/publish", publish | {"rev": rev})
    frozen = "SELECT note_id, doc_pins_json FROM monitoring_publish_ops"
    [(prior, raw)] = live.rows(frozen)
    assert prior == note
    assert [item["doc_id"] for item in json.loads(raw)] == [alias["doc_id"]]
    with _host(live) as host:
        _set_switch(host, False)

    successor, request = _create(live, supersedes_id=note, issuer_id="acme")
    assert live.rows("SELECT note_id, doc_id FROM note_doc_pins") == [(note, alias["doc_id"])]
    claims_sql = """SELECT claim_id FROM theme_claims JOIN thesis_versions
                    ON thesis_versions.id = theme_claims.version_id WHERE idea_id=?"""
    assert live.rows(claims_sql, int(successor.rsplit("/", 1)[1])) == [("judgement",)]
    edition = live.post(successor + "/publish", request)
    assert (edition["supersedes_id"], edition["publicationStatus"]) == (note, "published")
    assert live.rows(frozen) == [(note, raw)]


@pytest.mark.parametrize("status", ["withdrawn", "delivery_withheld"])
@pytest.mark.parametrize("inaccessible", [False, True])
def test_clean_replacement_skips_all_inheritance(live, monkeypatch, status, inaccessible):
    outside = (live.accounts, live.root, live.host)
    evidence = routes_notes.admission.publication_evidence(Layout(live.root), None, outside)
    _deal(live, live.owner.id)
    path, publish, pin = _draft((live, evidence))
    note = pin.note_id
    _save_judgement(live, note, "Credit view.")
    with _stores(live) as (iq, _), iq:
        sql = """INSERT INTO note_entries (note_id,version_id,author_id,source_label,
                 verification_state,body,created_at)
                 SELECT idea_id,id,?,'public','unchecked','Acme refinancing outlook.',?
                 FROM thesis_versions WHERE idea_id=?"""
        iq.execute(sql, (live.owner.id, _PUBLISHED, note))
    publish["rev"] = live.post(path + "/doc-pins", _version(pin))["rev"]
    if status == "withdrawn":
        edition = live.post(path + "/publish", publish)
        live.post(path + "/withdraw", {"rev": edition["rev"]})
    else:
        _interrupt_edition(live, monkeypatch, path, publish, True)
        # A lost licence between the commits causes recovery to withhold delivery.
        _set_licences(live, '{"run:P40A": {"revoked": true}}')
        live.post(path + "/publish", publish)
        _set_licences(live, "{}")
        assert live.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]
    if inaccessible:
        _set_licences(live, '{"run:P40A": {"revoked": true}}')
        app = live.server.RequestHandlerClass._routes
        with _stores(live) as (iq, host):
            actor = live.owner.id
            stores = routes_notes._note_stores(iq, host, app, actor)._replace(outside=outside)
            stores = routes_notes._with_publication(stores, app, app.iq, live.owner.id, ro=False)
            reader = routes_notes._reader(stores, live.owner)
            read_edition = routes_notes.viewer_can_read_edition
            assert read_edition(stores, note, reader=reader, historical=False) is None
    if not inaccessible or status == "withdrawn":
        assert live.call("GET", "/iq" + path)["canCreateReplacement"] is True
    else:
        assert live.call("GET", "/iq" + path, status=404)["error"] == "not_found"
    replacement_path, _ = _create(live, supersedes_id=note, issuer_id="acme")
    replacement = int(replacement_path.split("/")[-1])
    for sql in (
        "SELECT 1 FROM note_entries WHERE note_id=?",
        "SELECT 1 FROM note_doc_pins WHERE note_id=?",
        "SELECT 1 FROM theme_claims JOIN thesis_versions ON version_id=id WHERE idea_id=?",
    ):
        assert live.rows(sql, replacement) == []


def test_withdrawal_iq_commit_precedes_host_receipt_and_retry_is_ordered(live, monkeypatch):
    path, publish = _create(live, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    with _stores(live) as connections:
        _, edition = _legacy_publish(live, connections, note, publish)
    with install.connect(live.accounts / FILE, "rw") as peer, _host(live) as host:
        host.execute("PRAGMA busy_timeout = 0")

        def interrupt(_host_db, root, note_id, _stamp):
            assert (root, note_id) == (note, note)
            with peer:
                peer.execute("BEGIN IMMEDIATE")
                sql = "SELECT status FROM research_notes WHERE idea_id=?"
                assert peer.execute(sql, (note,)).fetchone()[0] == "withdrawn"
                sql = "SELECT reason FROM pub_withdrawals WHERE note_id=?"
                assert peer.execute(sql, (note,)).fetchone()[0] == "Retired."
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    host.execute("BEGIN IMMEDIATE")
            raise OSError("interrupted before host commit")

        body = {"rev": edition["rev"], "reason": "Retired."}
        with monkeypatch.context() as patch:
            patch.setattr(routes_notes, "_with_publication", lambda stores, *_, **__: stores)
            patch.setattr(publication_service, "record_withdrawal_order", interrupt)
            assert live.post(path + "/withdraw", body, status=503)["error"] == "notes_unavailable"
        order_sql = "SELECT kind,note_id FROM note_lineage_order ORDER BY seq"
        assert [kind for kind, _ in host.execute(order_sql)] == ["receipt"]
        successor_path, request = _create(live, issuer_id="acme", supersedes_id=note)
        successor = live.post(successor_path + "/publish", request)["id"]
        assert live.post(path + "/withdraw", body)["rev"] == edition["rev"] + 1
        expected = [("receipt", note), ("withdrawal", note), ("receipt", successor)]
        assert list(map(tuple, host.execute(order_sql))) == expected


def _assert_revised_history(response, revised, first, second):
    [closed] = response["historyItems"]
    fields = ("eventId", "status", "dispositionNoteId")
    assert tuple(closed[key] for key in fields) == (revised, "revised", second)
    history_steps = [(entry["noteId"], entry["toStatus"]) for entry in closed["history"]]
    assert history_steps == [(first, "open"), (second, "revised")]


@pytest.mark.parametrize("unresolved", [False, True])
def test_ex_40d_04_both_read_routes_project_interrupted_receipt(handover, monkeypatch, unresolved):
    wave, _, first, second, second_path, request, (revised, carried) = handover
    request["addressed_event_ids"] = [revised]
    _interrupt_edition(wave, monkeypatch, second_path, request, False)
    reviews_url = f"/iq{second_path}/reviews"
    if unresolved:
        with _stores(wave) as (iq, _), iq:
            sql = "UPDATE review_event_history SET detail_json='{}' WHERE event_id=?"
            iq.execute(sql, (carried,))
        _revoke(wave, _other_id(wave), "acme")
        assert wave.call("GET", "/iq/review-queue")["items"] == []
        assert wave.call("GET", "/iq/review-queue", token=wave.other)["items"] == []
        assert wave.call("GET", reviews_url, token=wave.other, status=404)
        response = wave.call("GET", reviews_url, status=409)
        assert response["error"] == "lineage_reconciliation_required"
        [second_view, _] = wave.call("GET", "/iq/notes")["notes"]
        assert second_view["id"] == second and "reviewStateToken" not in second_view
        return
    with _host(wave) as host:
        receipt = host.execute("SELECT kind FROM note_lineage_order WHERE note_id=?", (second,))
        assert list(map(tuple, receipt)) == [("receipt",)]
    history = "SELECT * FROM review_event_history ORDER BY id"
    operations = "SELECT note_id,status FROM pub_operations ORDER BY note_id"
    before = [wave.rows(sql) for sql in (_FIELDS, history, operations)]
    assert [row[1:] for row in before[0]] == [("open", first, 1)] * 2
    assert before[2][-1] == (second, "committed_iq")
    connect = routes_notes.install.connect

    def read_only(path, mode):
        assert mode == "ro"
        return connect(path, mode)

    with monkeypatch.context() as patch:
        patch.setattr(routes_notes, "install", SimpleNamespace(connect=read_only))
        queue = wave.call("GET", "/iq/review-queue")
        response = wave.call("GET", reviews_url)
    assert [wave.rows(sql) for sql in (_FIELDS, history, operations)] == before
    assert queue["openCount"] == response["openCount"] == 1
    assert "jobs" not in queue
    assert queue["items"] == response["openItems"]
    assert queue["items"][0]["eventId"] == carried
    assert queue["items"][0]["currentNoteId"] == second
    _assert_revised_history(response, revised, first, second)

    third_path, third_request = _create(wave, supersedes_id=second, issuer_id="acme")
    third = wave.post(third_path + "/publish", third_request)["id"]
    assert wave.rows(operations) == [(note, "receipt_recorded") for note in (first, second, third)]
    assert wave.post(second_path + "/publish", request)["replayed"]
    assert wave.post(third_path + "/publish", third_request)["replayed"]
    publish = second_path + "/publish"
    wave.post(publish, request | {"operation_id": "fresh-old-edition"}, status=409)
    wave.post(publish, request | {"addressed_event_ids": [carried]}, status=409)
    assert set(wave.rows(_FIELDS)) == {(revised, "revised", second, 2), (carried, "open", third, 3)}
