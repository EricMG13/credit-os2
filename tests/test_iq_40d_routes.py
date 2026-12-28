"""Exercise the mounted 40D HTTP routes against the independent EX-40D-04 key."""

import json
import sqlite3
from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _activate, _deal, _other_id, _save
from test_iq_40b_distribution_and_lineage import _reader_account, _set_licences
from test_iq_40d_docs_and_rights import _draft, _executed, _index, _stores
from test_iq_40d_handover_recovery import _interrupt_edition, _open_reviews, _publish_root
from test_iq_40d_monitoring_signal import _PUBLISHED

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
    second = wave.post(_DOCS, _version(_executed(pre)))["doc_id"]
    assert wave.rows("SELECT DISTINCT verified_by FROM doc_versions") == [(wave.owner.id,)]
    alias = {"alias_ref": "alternate-terms", "doc_id": first, "doc_sha256": pre.doc_sha256}
    replacement = {
        "preliminary_doc_id": first,
        "executed_doc_id": second,
        "summary": "Final terms filed.",
    }
    return pre, alias, replacement


def test_mounted_document_routes_and_monitoring_controls(wave, monkeypatch):
    _activate(wave, monkeypatch)
    _, alias, replacement = _register_pair(wave)
    assert wave.post(_ALIASES, alias | {"actor_id": -1})["doc_id"] == alias["doc_id"]
    assert wave.call("GET", "/iq" + _ADMIN) == {"jobs": []}
    for action, paused in (("pause", 1), ("resume", 0), ("run", 0)):
        body = {"action": action, "job_name": "executed_terms"}
        assert wave.post(_ADMIN, body)["jobs"][0]["paused"] == paused
    path, request = _create(wave, issuer_id="acme")
    pins_path = path + "/doc-pins"
    pin = {
        "doc_id": alias["doc_id"],
        "role": "current_basis",
        "expected_rev": request["rev"],
        "operation_id": "pin",
    }
    pinned = wave.post(pins_path, pin)
    shown = wave.call("GET", "/iq" + pins_path)
    assert [row["doc_id"] for row in shown["pins"]] == [alias["doc_id"]]
    assert len(shown["availableDocuments"]) == 2
    assert wave.call("GET", "/iq" + pins_path, token=wave.other, status=404)
    wave.post(pins_path, pin, token=wave.other, status=404)
    edition = wave.post(path + "/publish", request | {"rev": pinned["rev"]})
    replaced = wave.post(_REPLACEMENTS, replacement | {"actor_id": -1})
    assert wave.rows("SELECT replacement_id, verified_by FROM doc_replacements") == [
        (replaced["replacement_id"], wave.owner.id)
    ]
    shown = wave.call("GET", "/iq" + path + "/reviews")
    [event] = shown["openItems"]
    assert event["triggerKind"] == "executed_terms"
    for edition_view in (wave.call("GET", "/iq" + path), wave.call("GET", "/iq/notes")["notes"][0]):
        assert edition_view["openReviewCount"] == 1
        assert edition_view["reviewStateToken"] == shown["reviewStateToken"]
    action = {
        "disposition": "no_change",
        "reason": "Terms had no credit impact.",
        "expected_event_rev": event["eventRev"],
        "operation_id": "disposition",
    }
    url = f"{path}/reviews/{event['eventId']}/disposition"
    assert wave.post(url, action)["event"]["status"] == "no_change"
    assert wave.post(url, action)["replayed"]
    assert wave.call("GET", "/iq/review-queue")["items"] == []
    assert shown["noteId"] == edition["id"]


@pytest.mark.parametrize("revoked", [False, True])
def test_document_mutations_reject_wrong_issuer_or_revoked_actor(wave, monkeypatch, revoked):
    _activate(wave, monkeypatch)
    pre, alias, replacement = _register_pair(wave)
    other = _other_id(wave)
    if revoked:
        _deal(wave, other)
        document = json.loads(wave.authority.read_text())
        document["revoked_grants"] = [{"actor_id": other, "issuer_id": "acme"}]
        wave.authority.write_text(json.dumps(document))
    else:
        with _host(wave) as host, host:
            grant = DealEntitlementDto("other", other, "private_read", wave.owner.id, _PUBLISHED)
            entitlements.grant_entitlement(host, grant)
    evaluate = Mock(wraps=monitoring_job.evaluate_executed_terms)
    monkeypatch.setattr(monitoring_job, "evaluate_executed_terms", evaluate)
    saved = (
        "SELECT * FROM doc_versions ORDER BY doc_id",
        "SELECT * FROM doc_version_aliases ORDER BY alias_ref",
        "SELECT * FROM doc_replacements",
        "SELECT * FROM monitoring_jobs",
    )
    before = [wave.rows(sql) for sql in saved]
    for path, payload in ((_DOCS, _version(pre)), (_ALIASES, alias), (_REPLACEMENTS, replacement)):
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
    pin = {
        "doc_id": alias["doc_id"],
        "claim_id": claim_id,
        "role": "current_basis",
        "expected_rev": publish["rev"],
        "operation_id": "pin",
    }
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
    case = (
        wave,
        routes_notes.admission.publication_evidence(
            Layout(wave.root), None, (wave.accounts, wave.root, wave.host)
        ),
    )
    _deal(wave, wave.owner.id)
    path, publish, pin = _draft(case)
    note = pin.note_id
    _save(wave, path, (claims.Accepted("judgement", "Credit view.", wave.owner.id),))
    with _stores(wave) as (iq, _), iq:
        sql = """INSERT INTO note_entries (note_id,version_id,author_id,source_label,
                 verification_state,body,created_at)
                 SELECT idea_id,id,?,'public','unchecked','Acme refinancing outlook.',?
                 FROM thesis_versions WHERE idea_id=?"""
        iq.execute(sql, (wave.owner.id, _PUBLISHED, note))
    pin_request = {key: value for key, value in asdict(pin).items() if key != "now"}
    rev = wave.post(path + "/doc-pins", pin_request)["rev"]
    publish["rev"] = rev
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
            stores = routes_notes._note_stores(iq, host, app, wave.owner.id)
            stores = stores._replace(outside=(wave.accounts, wave.root, wave.host))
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
    edition = wave.post(path + "/publish", publish)
    note = edition["id"]
    write_order = publication_service.record_withdrawal_order
    with install.connect(wave.accounts / FILE, "rw") as peer, _host(wave) as host:
        host.execute("PRAGMA busy_timeout = 0")

        def interrupt(_host_db, root, note_id, _stamp):
            assert (root, note_id) == (note, note)
            peer.execute("BEGIN IMMEDIATE")
            try:
                assert (
                    peer.execute(
                        "SELECT status FROM research_notes WHERE idea_id=?", (note,)
                    ).fetchone()[0]
                    == "withdrawn"
                )
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    host.execute("BEGIN IMMEDIATE")
            finally:
                peer.execute("ROLLBACK")
            raise OSError("interrupted before host commit")

        body = {"rev": edition["rev"], "reason": "Retired."}
        with monkeypatch.context() as patch:
            patch.setattr(publication_service, "record_withdrawal_order", interrupt)
            assert wave.post(path + "/withdraw", body, status=503)["error"] == "notes_unavailable"
        assert publication_service.record_withdrawal_order is write_order
        rows = host.execute("SELECT kind FROM note_lineage_order ORDER BY seq")
        assert list(map(tuple, rows)) == [("receipt",)]
        successor = _publish_root(wave, parent=note)
        assert wave.post(path + "/withdraw", body)["status"] == "withdrawn"
        rows = host.execute("SELECT kind,note_id FROM note_lineage_order ORDER BY seq")
        assert list(map(tuple, rows)) == [
            ("receipt", note),
            ("withdrawal", note),
            ("receipt", successor),
        ]


def test_ex_40d_04_both_read_routes_project_interrupted_receipt(wave, monkeypatch):
    _activate(wave, monkeypatch)
    first = _publish_root(wave)
    revised, carried = _open_reviews(wave, first)
    second_path, request = _create(wave, supersedes_id=first, issuer_id="acme")
    second = int(second_path.split("/")[-1])
    request["addressed_event_ids"] = [revised]
    update_status = publication_service._set_operation_status

    def interrupt_after_receipt(iq, key, status, stamp):
        operation = iq.execute(
            "SELECT note_id FROM pub_operations WHERE operation_id = ?", (key,)
        ).fetchone()
        if operation and operation[0] == second:
            raise OSError("interrupted before edition two finalization")
        update_status(iq, key, status, stamp)

    with monkeypatch.context() as patch:
        patch.setattr(publication_service, "_set_operation_status", interrupt_after_receipt)
        assert wave.post(second_path + "/publish", request, status=503)["error"] == (
            "notes_unavailable"
        )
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
    assert (closed["eventId"], closed["status"], closed["dispositionNoteId"]) == (
        revised,
        "revised",
        second,
    )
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
    for replay in (
        request | {"operation_id": "fresh-old-edition"},
        request | {"addressed_event_ids": [carried]},
    ):
        wave.post(second_path + "/publish", replay, status=409)
    assert set(wave.rows(_FIELDS)) == {(revised, "revised", second, 2), (carried, "open", third, 3)}
