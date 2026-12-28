"""Exercise the mounted 40D HTTP routes against the independent EX-40D-04 key."""

import json
import sqlite3
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote

import pytest
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _deal, _other_id, _save
from test_iq_40b_distribution_and_lineage import _reader_account, _set_licences
from test_iq_40d_docs_and_rights import _draft, _executed, _index, _stores
from test_iq_40d_handover_recovery import _interrupt_edition, _open_reviews, _set_switch
from test_iq_40d_monitoring_signal import _PUBLISHED
from test_p4_01c_notes_evidence_routes import _POLICY

from deploy_workflow.accounts import entitlements
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import claims, install, monitoring_job, publication_service
from deploy_workflow.iq.store import FILE
from deploy_workflow.storage_core.publications import DealEntitlementDto
from react_frontend import routes_notes

pytest_plugins = ["test_iq_10b_e2e_controls"]
_FIELDS = "SELECT event_id,status,current_note_id,event_rev FROM review_events ORDER BY event_id"
_ADMIN = "/admin/monitoring/status"
_DOCS = "/doc-versions"
_ALIASES = _DOCS + "/aliases"
_REPLACEMENTS = "/doc-replacements"


def _version(data):
    return {key: value for key, value in asdict(data).items() if key != "now"}


def _register_pair(wave):
    _deal(wave, wave.owner.id)
    pre = _index(wave)
    first = wave.post(_DOCS, _version(pre) | {"actor_id": -1})["doc_id"]
    executed = _executed(pre, release_at="2026-12-01T14:00:00+01:00")
    second = wave.post(_DOCS, _version(executed))["doc_id"]
    assert wave.rows("SELECT DISTINCT verified_by FROM doc_versions") == [(wave.owner.id,)]
    alias = {"alias_ref": "alternate-terms", "doc_id": first, "doc_sha256": pre.doc_sha256}
    replacement = dict(preliminary_doc_id=first, executed_doc_id=second, summary="Final terms.")
    return pre, alias, replacement


def test_mounted_document_routes_and_monitoring_controls(wave, monkeypatch):
    _activate(wave, monkeypatch)
    pre, alias, replacement = _register_pair(wave)
    assert wave.post(_ALIASES, alias | {"actor_id": -1})["doc_id"] == alias["doc_id"]
    assert wave.call("GET", "/iq" + _ADMIN) == {"jobs": []}
    for action, paused in (("pause", 1), ("resume", 0), ("run", 0)):
        body = {"action": action, "job_name": "executed_terms"}
        assert wave.post(_ADMIN, body)["jobs"][0]["paused"] == paused
    path, request = _create(wave, issuer_id="acme")
    pins_path = path + "/doc-pins"
    pin = dict(doc_id=alias["doc_id"], role="current_basis", expected_rev=request["rev"])
    pin["operation_id"] = "pin"
    rev = wave.post(pins_path, pin)["rev"]
    common = {"issuerId": "acme", "instrumentId": "TRANCHE-A", "title": "Terms"}
    base = f"/report/{pre.run_folder}#evidence/sources/-/file-"
    docs = [
        common | dict(docId=replacement[f"{stage}_doc_id"], stage=stage, evidenceUrl=f"{base}{i}")
        for i, stage in enumerate(("preliminary", "executed"))
    ]
    assert wave.call("GET", "/iq" + pins_path) == {
        "noteId": int(path.rsplit("/", 1)[1]),
        "availableDocuments": docs,
        "pins": [docs[0] | {"role": "current_basis", "claimId": None}],
    }
    assert wave.call("GET", "/iq" + pins_path, token=wave.other, status=404)
    wave.post(pins_path, pin, token=wave.other, status=404)
    edition = wave.post(path + "/publish", request | {"rev": rev})
    monkeypatch.setattr(monitoring_job, "uuid4", lambda: SimpleNamespace(hex="terms:E1/final%"))
    replaced = wave.post(_REPLACEMENTS, replacement | {"actor_id": -1})
    assert wave.rows("SELECT replacement_id, verified_by FROM doc_replacements") == [
        (replaced["replacement_id"], wave.owner.id)
    ]
    [event] = _assert_review_metadata(wave, path, 1)["openItems"]
    assert event["triggerKind"] == "executed_terms"
    action = dict(disposition="no_change", reason="Terms had no credit impact.")
    action.update(expected_event_rev=event["eventRev"], operation_id="disposition")
    url = f"{path}/reviews/{quote(event['eventId'], safe='')}/disposition"
    with monkeypatch.context() as patch:
        disposition = Mock()
        patch.setattr(routes_notes.review_queue, "record_disposition", disposition)
        wave.post(f"{path}/reviews/terms%2F%2E%2E%2Ffinal/disposition", action, status=404)
        disposition.assert_not_called()
    assert wave.post(url, action)["event"]["status"] == "no_change"
    assert wave.post(f"{path}/reviews/terms:E1/final%25/disposition", action)["replayed"]
    assert wave.call("GET", "/iq/review-queue")["items"] == []
    withdrawn = wave.post(path + "/withdraw", {"rev": edition["rev"]})
    assert (withdrawn["id"], withdrawn["status"]) == (edition["id"], "withdrawn")
    _assert_review_metadata(wave, path, 0)


def _assert_review_metadata(wave, path, count):
    reviews = wave.call("GET", "/iq" + path + "/reviews")
    for view in (wave.call("GET", "/iq" + path), wave.call("GET", "/iq/notes")["notes"][0]):
        assert view["openReviewCount"] == count
        assert view["reviewStateToken"] == reviews["reviewStateToken"]
    return reviews


@pytest.mark.parametrize(
    "denied", ["issuer", "revoked", "before_lock", "preliminary_doc_id", "executed_doc_id"]
)
def test_document_mutations_reject_wrong_issuer_or_revoked_actor(wave, monkeypatch, denied):
    _activate(wave, monkeypatch)
    pre, alias, replacement = _register_pair(wave)
    other = _other_id(wave)
    fresh = _version(pre) | {"canonical_doc_key": "fresh-terms"}
    targets = ((_DOCS, fresh), (_ALIASES, alias), (_REPLACEMENTS, replacement))
    if denied == "issuer":
        with _host(wave) as host, host:
            grant = DealEntitlementDto("other", other, "private_read", wave.owner.id, _PUBLISHED)
            entitlements.grant_entitlement(host, grant)
    else:
        _deal(wave, other)
        if denied == "revoked":
            authority = json.loads(wave.authority.read_text())
            authority["revoked_grants"] = [{"actor_id": other, "issuer_id": "acme"}]
            wave.authority.write_text(json.dumps(authority))
        elif denied == "before_lock":

            def revoke_before_lock(db):
                _set_licences(wave, '{"run:P40A":{"revoked":true}}')
                return routes_notes.write_transaction(db)

            monkeypatch.setattr(routes_notes.doc_versions, "write_transaction", revoke_before_lock)
        else:
            # Simulate loss of one document's source access while leaving the other live.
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
    before = [wave.rows(sql) for sql in saved]
    for path, payload in targets:
        if denied == "before_lock":
            _set_licences(wave, "{}")
        body = payload | {"actor_id": wave.owner.id}
        assert wave.post(path, body, token=wave.other, status=404)["error"] == "not_found"
    assert [wave.rows(sql) for sql in saved] == before
    evaluate.assert_not_called()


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
def test_monitoring_routes_deny_unsupported_methods(wave, monkeypatch, path, allow):
    _activate(wave, monkeypatch)
    handler_class = wave.server.RequestHandlerClass
    send = handler_class.send_reply
    allowed = []

    def capture(handler, reply):
        allowed.append(reply.headers.get("Allow"))
        send(handler, reply)

    monkeypatch.setattr(handler_class, "send_reply", capture)
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE"):
        if method not in allow.split(", "):
            error = wave.call(method, "/iq" + path, status=405)
            assert error["error"] == "method_not_allowed"
            assert allowed[-1] == allow


def test_monitoring_admin_and_missing_editions_are_denied(wave, monkeypatch):
    _activate(wave, monkeypatch)
    _, token = _reader_account(wave, "Monitor")
    assert wave.call("GET", "/iq" + _ADMIN, token=token, status=403)
    assert wave.post(_ADMIN, {"action": "run"}, token=token, status=403)
    for tail in ("doc-pins", "reviews"):
        assert wave.call("GET", "/iq/notes/1/" + tail, status=404)
    body = {"disposition": "no_change", "expected_event_rev": 1, "operation_id": "missing"}
    assert wave.post("/notes/1/reviews/event-1/disposition", body, status=404)


@pytest.mark.parametrize("selection", [None, "id", [""], ["id", "id"]])
def test_publish_rejects_invalid_addressed_event_selection(wave, monkeypatch, selection):
    _activate(wave, monkeypatch)
    path, publish = _create(wave, issuer_id="acme")
    payload = publish | {"addressed_event_ids": selection}
    assert wave.post(path + "/publish", payload, status=400)["error"] == "invalid_request"
    assert wave.rows("SELECT status FROM research_notes") == [("draft",)]
    assert wave.rows("SELECT * FROM pub_operations") == []


@pytest.mark.parametrize("enabled", [False, True])
def test_legacy_publish_checks_monitoring_switch_before_refusing_events(wave, monkeypatch, enabled):
    _activate(wave, monkeypatch)
    path, request = _create(wave, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    with _stores(wave) as (iq, host), pytest.raises(routes_notes.Reply) as refusal:
        _set_switch(host, enabled)
        payload = request | {"addressed_event_ids": ["event"]}
        stores = routes_notes.NoteStores(iq, host)
        routes_notes.handle_note_publish_post(
            wave.owner, note, stores=stores, payload=payload, policy=_POLICY
        )
    error = "monitored_publish_required" if enabled else "monitoring_writes_disabled"
    assert refusal.value.status == (422 if enabled else 503)
    assert refusal.value.body == {"error": error}


@pytest.mark.parametrize("eligible", [False, True])
@pytest.mark.parametrize("bound", [False, True])
def test_revision_inherits_only_delivered_claims_and_pins(wave, monkeypatch, eligible, bound):
    _activate(wave, monkeypatch)
    _, alias, _ = _register_pair(wave)
    path, publish = _create(wave, issuer_id="acme")
    accepted = claims.Accepted("judgement", "Maturities staggered.", wave.owner.id)
    omitted = claims.Derived("median", "median", (), "id:acme", "leverage", ("FY26",), "x", "4.2")
    _save(wave, path, (accepted, omitted) if eligible else (accepted,))
    claim_id = ("median" if eligible else "judgement") if bound else None
    pin = dict(doc_id=alias["doc_id"], claim_id=claim_id, role="current_basis", operation_id="pin")
    pin["expected_rev"] = publish["rev"]
    rev = wave.post(path + "/doc-pins", pin)["rev"]
    prior = wave.post(path + "/publish", publish | {"rev": rev, "eligible_rows_only": eligible})
    successor_path, _ = _create(wave, supersedes_id=prior["id"], issuer_id="acme")
    successor = int(successor_path.split("/")[-1])
    sql = """SELECT claim_id FROM theme_claims JOIN thesis_versions
             ON thesis_versions.id = theme_claims.version_id WHERE idea_id=?"""
    assert wave.rows(sql, successor) == [("judgement",)]
    sql = "SELECT doc_id,claim_id FROM note_doc_pins WHERE note_id=?"
    expected = [] if eligible and bound else [(alias["doc_id"], claim_id)]
    assert wave.rows(sql, successor) == expected


@pytest.mark.parametrize("status", ["withdrawn", "delivery_withheld"])
@pytest.mark.parametrize("inaccessible", [False, True])
def test_clean_replacement_skips_all_inheritance(wave, monkeypatch, status, inaccessible):
    _activate(wave, monkeypatch)
    outside = (wave.accounts, wave.root, wave.host)
    evidence = routes_notes.admission.publication_evidence(Layout(wave.root), None, outside)
    _deal(wave, wave.owner.id)
    path, publish, pin = _draft((wave, evidence))
    note = pin.note_id
    _save(wave, path, (claims.Accepted("judgement", "Credit view.", wave.owner.id),))
    with _stores(wave) as (iq, _), iq:
        sql = """INSERT INTO note_entries (note_id,version_id,author_id,source_label,
                 verification_state,body,created_at)
                 SELECT idea_id,id,?,'public','unchecked','Acme refinancing outlook.',?
                 FROM thesis_versions WHERE idea_id=?"""
        iq.execute(sql, (wave.owner.id, _PUBLISHED, note))
    publish["rev"] = wave.post(path + "/doc-pins", _version(pin))["rev"]
    if status == "withdrawn":
        edition = wave.post(path + "/publish", publish)
        wave.post(path + "/withdraw", {"rev": edition["rev"]})
    else:
        _interrupt_edition(wave, monkeypatch, path, publish, True)
        # A lost licence between the commits causes recovery to withhold delivery.
        _set_licences(wave, '{"run:P40A": {"revoked": true}}')
        wave.post(path + "/publish", publish)
        _set_licences(wave, "{}")
        assert wave.rows("SELECT status FROM pub_operations") == [("delivery_withheld",)]
    if inaccessible:
        _set_licences(wave, '{"run:P40A": {"revoked": true}}')
        app = wave.server.RequestHandlerClass._routes
        with _stores(wave) as (iq, host):
            actor = wave.owner.id
            stores = routes_notes._note_stores(iq, host, app, actor)._replace(outside=outside)
            stores = routes_notes._with_publication(stores, app, app.iq, wave.owner.id, ro=False)
            reader = routes_notes._reader(stores, wave.owner)
            ordinary = routes_notes.viewer_can_read_edition(
                stores, note, reader=reader, historical=False
            )
            assert ordinary is None
    if not inaccessible or status == "withdrawn":
        edition = wave.call("GET", "/iq" + path)
        assert edition["canCreateReplacement"] is True
    else:
        assert wave.call("GET", "/iq" + path, status=404)["error"] == "not_found"
    replacement_path, _ = _create(wave, supersedes_id=note, issuer_id="acme")
    replacement = int(replacement_path.split("/")[-1])
    for sql in (
        "SELECT 1 FROM note_entries WHERE note_id=?",
        "SELECT 1 FROM note_doc_pins WHERE note_id=?",
        "SELECT 1 FROM theme_claims JOIN thesis_versions ON version_id=id WHERE idea_id=?",
    ):
        assert wave.rows(sql, replacement) == []


def test_withdrawal_iq_commit_precedes_host_receipt_and_retry_is_ordered(wave, monkeypatch):
    _activate(wave, monkeypatch)
    path, publish = _create(wave, issuer_id="acme")
    note = int(path.rsplit("/", 1)[1])
    with _stores(wave) as connections:
        stores = routes_notes.NoteStores(*connections)
        _, edition = routes_notes.handle_note_publish_post(
            wave.owner, note, stores=stores, payload=publish, policy=_POLICY
        )
    with install.connect(wave.accounts / FILE, "rw") as peer, _host(wave) as host:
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
            assert wave.post(path + "/withdraw", body, status=503)["error"] == "notes_unavailable"
        rows = host.execute("SELECT kind FROM note_lineage_order ORDER BY seq")
        assert list(map(tuple, rows)) == [("receipt",)]
        successor_path, request = _create(wave, issuer_id="acme", supersedes_id=note)
        successor = wave.post(successor_path + "/publish", request)["id"]
        assert wave.post(path + "/withdraw", body)["rev"] == edition["rev"] + 1
        rows = host.execute("SELECT kind,note_id FROM note_lineage_order ORDER BY seq")
        expected = [("receipt", note), ("withdrawal", note), ("receipt", successor)]
        assert list(map(tuple, rows)) == expected


@pytest.mark.parametrize("unresolved", [False, True])
def test_ex_40d_04_both_read_routes_project_interrupted_receipt(wave, monkeypatch, unresolved):
    _activate(wave, monkeypatch, include_other=False)
    path, request = _create(wave, issuer_id="acme")
    first = wave.post(path + "/publish", request)["id"]
    revised, carried = _open_reviews(wave, first)
    second_path, request = _create(wave, supersedes_id=first, issuer_id="acme")
    second = int(second_path.split("/")[-1])
    request["addressed_event_ids"] = [revised]
    _interrupt_edition(wave, monkeypatch, second_path, request, False)
    if unresolved:
        with _stores(wave) as (iq, _), iq:
            sql = "UPDATE review_event_history SET detail_json='{}' WHERE event_id=?"
            iq.execute(sql, (carried,))
        assert wave.call("GET", "/iq/review-queue")["items"] == []
        assert wave.call("GET", "/iq/review-queue", token=wave.other)["items"] == []
        assert wave.call("GET", "/iq" + second_path + "/reviews", token=wave.other, status=404)
        response = wave.call("GET", "/iq" + second_path + "/reviews", status=409)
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
        response = wave.call("GET", "/iq" + second_path + "/reviews")
    assert [wave.rows(sql) for sql in (_FIELDS, history, operations)] == before
    assert queue["openCount"] == response["openCount"] == 1
    assert "jobs" not in queue
    assert queue["items"] == response["openItems"]
    assert queue["items"][0]["eventId"] == carried
    assert queue["items"][0]["currentNoteId"] == second
    [closed] = response["historyItems"]
    fields = ("eventId", "status", "dispositionNoteId")
    assert tuple(closed[key] for key in fields) == (revised, "revised", second)
    assert [(entry["noteId"], entry["toStatus"]) for entry in closed["history"]] == [
        (first, "open"),
        (second, "revised"),
    ]

    third_path, third_request = _create(wave, supersedes_id=second, issuer_id="acme")
    third = wave.post(third_path + "/publish", third_request)["id"]
    assert wave.rows(operations) == [
        (first, "receipt_recorded"),
        (second, "receipt_recorded"),
        (third, "receipt_recorded"),
    ]
    assert wave.post(second_path + "/publish", request)["replayed"]
    assert wave.post(third_path + "/publish", third_request)["replayed"]
    publish = second_path + "/publish"
    wave.post(publish, request | {"operation_id": "fresh-old-edition"}, status=409)
    wave.post(publish, request | {"addressed_event_ids": [carried]}, status=409)
    assert set(wave.rows(_FIELDS)) == {(revised, "revised", second, 2), (carried, "open", third, 3)}
