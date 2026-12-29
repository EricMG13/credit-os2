"""Frozen EX-50A-04, 08 and 11b on real stores [CONTROLLED-OFFLINE-FIXTURE]."""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from urllib.parse import quote

import pytest
from test_iq_10d_http_and_10c_return import _answer, _enable
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _interrupt, _other_id
from test_iq_40b_distribution_and_lineage import _EXPORT, _deliver, _get
from test_iq_40d_handover_recovery import _backup_wave, _restore_wave
from test_iq_40d_routes import _legacy_publish, _register_pair
from test_iq_40d_routes import live as live
from test_iq_50a_observations import SAMPLE
from test_iq_50a_registry_rights import DEFINITION, FIELD, RIGHTS, _change, _checks

from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import chat, doc_versions, holds, install, note_assembly
from deploy_workflow.iq import connector_observations as obs
from deploy_workflow.iq import connectors as registry
from deploy_workflow.iq.publication_service import Refused
from deploy_workflow.iq.store import FILE
from deploy_workflow.storage_core.external_authority import read_authority
from react_frontend import routes_notes
from react_frontend.library import _note_editions

pytest_plugins = ["test_iq_10b_e2e_controls"]
_TEXT = "Pinned source marker 4.25x."
_MISSING = {"error": "not_found"}
_DENIED = {"error": "retention_not_permitted"}
_EXPIRY = datetime(2026, 12, 29, 12, tzinfo=UTC)
_FIELD = FIELD | {"field_id": SAMPLE.field_id, "unit": SAMPLE.unit, "definition": SAMPLE.definition}
_DEFINITION = DEFINITION | {"source_class": "internal_documents", "fields": [_FIELD]}


@pytest.fixture
def evidence(live):
    _enable(live)
    return live, _register(live, replace(SAMPLE, issuer_id="acme", raw_issuer="Acme"))


def _register(wave, source):
    _approve(wave, source)
    with _host(wave) as host:
        return obs.record_observation(host, actor=wave.owner, observation=source, now=_EXPIRY)


def _approve(wave, source, rights=None, **policy):
    rev = 0 if rights is None else 3
    rights = RIGHTS | (rights or {})
    definition = _DEFINITION | policy | {"version": 1 if rev == 0 else 2, "rights": rights}
    permitted = "display" if rights["display"] else "retention"
    with _host(wave) as host:
        change = partial(_change, host, wave.owner, connector_id=source.connector_id)
        change(registry.register_connector, rev, definition=definition)
        change(registry.validate_connector, rev + 1, checks=_checks(wave.owner.id, permitted))
        change(registry.approve_connector, rev + 2)


def _draft(wave, source, **options):
    path, request = _create(wave, **({"issuer_id": "acme", "text": _TEXT} | options))
    _pin(wave, _id(path), source)
    return path, request


def _pin(wave, note, source):
    with _host(wave) as host, install.connect(wave.accounts / FILE) as iq:
        pin = {"note_id": note, "observation": source, "actor": wave.owner}
        obs.pin_observation_to_note(iq, host, **pin, authority=read_authority, now=_EXPIRY)


def _id(path):
    return int(path.rsplit("/", 1)[1])


def _change_live(wave, source, action=registry.suspend_connector, *, rev=3):
    with _host(wave) as host:
        _change(host, wave.owner, action, rev, connector_id=source.connector_id)


def _state(wave):
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        return install.table_digests(iq), install.table_digests(host), tuple(wave.arrivals)


def _continue(wave, sid):
    with wave.deps.store.write() as iq:
        return chat.new_session(
            iq, wave.owner.id, holds.DEFAULT_MODEL, context_bytes=100, source_id=sid, now=_EXPIRY
        ).id


@pytest.fixture
def fail_write(evidence, monkeypatch):
    wave, _ = evidence

    def deny_commit(event, statement, *_):
        commit = event == sqlite3.SQLITE_TRANSACTION and statement == "COMMIT"
        return sqlite3.SQLITE_DENY if commit else sqlite3.SQLITE_OK

    def check(module, target, payload, *, expiry=False):
        now = _EXPIRY - timedelta(seconds=1)

        @contextmanager
        def lock(db):
            nonlocal now
            with write_transaction(db):
                iq = db.execute("PRAGMA database_list").fetchone()[2].endswith(FILE)
                if iq and not expiry:
                    db.set_authorizer(deny_commit)
                elif expiry and not iq:
                    now = _EXPIRY
                yield

        before = _state(wave)
        with monkeypatch.context() as patch:
            patch.setattr(module, "write_transaction", lock)
            if expiry:
                patch.setattr(routes_notes.iq_routes, "_now", lambda: now)
                assert wave.post(target, payload, status=422) == _DENIED
            else:
                assert wave.post(target, payload, status=503) == {"error": "notes_unavailable"}
        assert _state(wave) == before

    return check


def test_draft_and_assembly_surfaces(evidence, fail_write):
    wave, source = evidence
    bound_req, draft = _bound(wave, source)
    path = f"/notes/{draft['id']}"
    assert wave.post("/notes/bound", bound_req)["replayed"]
    assert _get(wave, "/notes")["notes"][0]["text"] == _TEXT
    prior, publish = _draft(wave, source)
    wave.post(prior + "/publish", publish)
    copy = {"supersedes_id": _id(prior), "title": "Revised", "text": _TEXT}
    copied = wave.post("/notes", copy, status=201)["id"]
    patch = partial(wave.call, "PATCH", "/iq" + path)
    change = {"rev": 1, "title": "Revised"}
    patch(change)
    assert patch(change, status=409)["current_text"] == _TEXT
    child, spare = (_continue(wave, draft["session_id"]) for _ in range(2))
    second = bound_req | {"operation_id": "child", "session_id": child}
    _assert_host_required(wave, child)
    child_note = wave.post("/notes/bound", second, status=201)["note"]["id"]
    keep = _answer(wave, sid=child, body=_TEXT) | {"operation_id": "keep"}
    kept = wave.post("/notes/keep", keep, status=201)["note"]["id"]
    assert wave.post("/notes/keep", keep)["replayed"]
    append = keep | {"operation_id": "append", "expected_rev": 1}
    blank, _ = _create(wave, issuer_id="acme")
    fail_write(note_assembly, blank + "/keep", append)
    assert _TEXT in wave.post(blank + "/keep", append)["note"]["text"]
    assert wave.post(blank + "/keep", append)["replayed"]
    stale = append | {"operation_id": "stale"}
    assert _TEXT in wave.post(blank + "/keep", stale, status=409)["current_text"]
    wave.post(f"/notes/{copied}/publish", {"rev": 1, "operation_id": "successor"})
    with _host(wave) as host:
        pins = host.execute("SELECT note_id, observation_version FROM note_connector_pins")
        note_ids = (draft["id"], copied, child_note, kept, _id(prior), _id(blank))
        assert set(map(tuple, pins)) == {(note, source.observation_version) for note in note_ids}
    _approve(wave, source, {"quote": False})
    before = _state(wave)
    for target, payload in (("/notes", copy), (blank + "/keep", append)):
        assert wave.post(target, payload, status=422) == {"error": "quote_not_permitted"}
    assert _state(wave) == before
    _change_live(wave, source, rev=6)
    before = _state(wave)
    for note_path in (path, prior, f"/notes/{copied}"):
        assert _get(wave, note_path, status=404) == _MISSING
    assert _get(wave, "/notes") == {"notes": []}
    assert patch(change, status=422) == _DENIED
    assert patch({"rev": 2, "title": "Denied"}, status=422) == _DENIED
    assert wave.post("/notes", copy, status=404) == _MISSING
    attempts = (
        ("/notes/bound", bound_req),
        ("/notes/bound", second),
        ("/notes/bound", second | {"operation_id": "spare", "session_id": spare}),
        ("/notes/keep", keep),
        ("/notes/keep", keep | {"operation_id": "unseen"}),
        (blank + "/keep", append),
        (blank + "/keep", stale),
        (blank + "/keep", append | {"operation_id": "fresh", "expected_rev": 2}),
    )
    for target, payload in attempts:
        assert wave.post(target, payload, status=422) == _DENIED
    assert _state(wave) == before


def _bound(wave, source):
    payload = {"operation_id": "bound", "issuer_id": "acme", "text": _TEXT, "mnpi_label": "public"}
    note = wave.post("/notes/bound", payload, status=201)["note"]
    _pin(wave, note["id"], source)
    return payload, note


def _assert_host_required(wave, child):
    before = _state(wave)
    request = note_assembly.BoundNote(100, session_id=child)
    op = note_assembly.Operation(wave.owner.id, "missing-host", _EXPIRY)
    policy = note_assembly.AccessPolicy(require_authority=True)
    refusal = pytest.raises(note_assembly.AudienceRestriction)
    with install.connect(wave.accounts / FILE) as iq, refusal:
        note_assembly.start_bound_note(iq, op, request, policy=policy)
    assert _state(wave) == before


@pytest.mark.parametrize("phase", ["new", "recover-denied", "recover-allowed", "quote"])
def test_publish_and_distribution_surfaces(evidence, monkeypatch, phase):
    wave, source = evidence
    path, request = _draft(wave, source)
    assert wave.post(path + "/publish-preview", request)["eligible"]
    assert wave.call("GET", f"/iq{path}/publish-preview?rev=1")["eligible"]
    if phase.startswith("recover"):
        _interrupt(wave, monkeypatch, path, request, window="A")
    published = phase in ("recover-allowed", "quote")
    publish = partial(wave.post, path + "/publish", request)
    export = partial(wave.post, path + "/export", _EXPORT)
    deliver = partial(_deliver, wave, path, "link", _other_id(wave))
    if published:
        assert publish()["text"] == _TEXT
        assert publish()["replayed"]
        assert _listed(wave)
        assert not deliver()["replayed"] and deliver()["replayed"]
        assert _get(wave, path + "/deliveries")["deliveries"]
        assert _TEXT in export()["html"] and export()["replayed"]
    if phase == "quote":
        _approve(wave, source, {"quote": False})
        fresh = wave.post(path + "/export", _EXPORT | {"operation_id": "fresh-export"})
        link = _deliver(wave, path, "fresh-link", _other_id(wave))["deliveries"][0]
        assert fresh["delivery"]["rights"]["quote"] is link["rights"]["quote"] is False
        assert '"quote":false' in fresh["html"]
    _change_live(wave, source, rev=6 if phase == "quote" else 3)
    before = _state(wave)
    assert wave.post(path + "/publish-preview", request, status=422) == _DENIED
    assert wave.call("GET", f"/iq{path}/publish-preview?rev=1", status=404) == _MISSING
    assert publish(status=422) == _DENIED
    if published:
        assert not _listed(wave)
        assert _get(wave, path + "/deliveries", status=404) == _MISSING
        assert deliver(status=404) == export(status=404) == _MISSING
    assert _state(wave) == before


def _listed(wave):
    with _host(wave) as host, install.connect(wave.accounts / FILE, "ro") as iq:
        return list(_note_editions(iq, host, wave.owner.id))


@pytest.mark.parametrize("revoked", [False, True])
def test_withdrawal_preserves_governance_only(evidence, revoked):
    wave, source = evidence
    path, request = _draft(wave, source, mnpi_label="private" if revoked else "public")
    rev = wave.post(path + "/publish", request)["rev"]
    wave.grants("acme") if revoked else _change_live(wave, source)
    assert _get(wave, path, status=404) == _MISSING
    before = _state(wave)
    result = wave.post(path + "/withdraw", {"rev": rev}, status=404 if revoked else 200)
    assert result == (_MISSING if revoked else {"status": "withdrawn"})
    if revoked:
        assert _state(wave) == before
    else:
        assert _get(wave, path, status=404) == _MISSING
        replacement = {"title": "Clean", "text": "Clean", "supersedes_id": _id(path)}
        draft = wave.post("/notes", replacement, status=201)
        assert (draft["text"], draft["entries"], draft["supersedes_id"]) == ("Clean", [], None)
        with _host(wave) as host:
            pins = host.execute("SELECT note_id FROM note_connector_pins")
            assert [row[0] for row in pins] == [_id(path)]


@pytest.mark.parametrize(
    ("right", "leaf", "error"),
    [
        ("export", "export", "export_not_permitted"),
        ("onward_distribution", "deliver", "distribution_not_permitted"),
    ],
)
def test_mixed_edition_refuses_independent_delivery_right(evidence, right, leaf, error):
    wave, source = evidence
    mixed = _register(wave, replace(source, connector_id="second_library"))
    path, request = _draft(wave, source)
    _pin(wave, _id(path), mixed)
    assert wave.post(path + "/publish", request)["text"] == _TEXT
    link = {"operation_id": "link", "recipients": [_other_id(wave)]}
    payload = _EXPORT if leaf == "export" else link
    call = partial(wave.post, f"{path}/{leaf}")
    assert not call(payload)["replayed"]
    _approve(wave, mixed, {right: False})
    before = _state(wave)
    assert _get(wave, path)["text"] == _TEXT
    for body in (payload, payload | {"operation_id": "new"}):
        assert call(body, status=422) == {"error": error}
    assert _state(wave) == before


def test_distribution_and_publish_replay_check_every_destination(evidence):
    wave, source = evidence
    path, request = _draft(wave, source)
    wave.post(path + "/publish", request)
    other = _other_id(wave)
    _deliver(wave, path, "link", other)
    prior, publish = _create(wave)
    narrow, wide = ({"intended_audience": ids} for ids in ([wave.owner.id], [wave.owner.id, other]))
    wave.post(prior + "/publish", publish | narrow)
    draft, _ = _draft(wave, source)
    preview = partial(wave.post, draft + "/publish-preview")
    proposed = {"rev": 1, "operation_id": publish["operation_id"]}
    audience = {"scope": "named_accounts", "account_ids": [wave.owner.id], "issuer_ids": []}
    _approve(wave, source, {}, audience=audience)
    before = _state(wave)
    assert _get(wave, path, token=wave.other, status=404) == _MISSING
    assert preview(proposed | narrow)["eligible"]
    assert preview(proposed | wide, status=422) == _DENIED
    for op in ("link", "new"):
        assert _deliver(wave, path, op, other, status=422) == _DENIED
    assert wave.post(path + "/publish", request, status=422) == _DENIED
    assert _state(wave) == before


@pytest.mark.parametrize("right", ["display", "retention", "model_processing", "expiry"])
def test_draft_rights_narrow_independently(evidence, fail_write, right):
    wave, source = evidence
    bound, note = _bound(wave, source)
    if right == "expiry":
        sid = _continue(wave, note["session_id"])
        keep = _answer(wave, sid=sid) | {"operation_id": "keep"}
        _approve(wave, source, {"retention_expires_at": _EXPIRY.isoformat()})
        child = bound | {"operation_id": "child", "session_id": sid}
        fail_write(note_assembly, "/notes/bound", child, expiry=True)
        fail_write(note_assembly, "/notes/keep", keep, expiry=True)
        return
    path = f"/notes/{note['id']}"
    patch = partial(wave.call, "PATCH", "/iq" + path)
    assert patch({"rev": 1, "title": "Positive"})["text"] == _TEXT
    _approve(wave, source, {right: False})
    before = _state(wave)
    if right == "model_processing":
        assert _get(wave, path)["text"] == _TEXT
    else:
        assert _get(wave, path, status=404) == _MISSING
        code = _MISSING if right == "display" else _DENIED
        status = 404 if right == "display" else 422
        assert patch({"rev": 2, "title": "Denied"}, status=status) == code
    assert _state(wave) == before


def test_legacy_publication_rechecks_connector_at_direct_boundary(evidence):
    wave, source = evidence
    path, request = _draft(wave, source)
    with _host(wave) as host, install.connect(wave.accounts / FILE) as iq:
        publish = partial(_legacy_publish, wave, (iq, host), _id(path), request)
        assert publish()[0] == 200
        _change_live(wave, source)
        before = _state(wave)
        error = pytest.raises(Refused, publish).value
        assert (error.status, error.body) == (422, _DENIED)
        assert _state(wave) == before


@pytest.mark.parametrize("replay", [False, True])
def test_document_pin_and_review_routes(evidence, replay, fail_write):
    wave, source = evidence
    _, alias, replacement = _register_pair(wave)
    path, request = _draft(wave, source)
    doc_path = path + "/doc-pins"
    pin = {"doc_id": alias["doc_id"], "role": "current_basis"}
    pin |= {"operation_id": "pin", "expected_rev": 1}
    saved = wave.post(doc_path, pin)
    assert wave.post(doc_path, pin)["replayed"]
    assert _get(wave, doc_path)["pins"][0]["docId"] == alias["doc_id"]
    wave.post(path + "/publish", request | {"rev": saved["rev"]})
    wave.post("/doc-replacements", replacement)
    [event] = _get(wave, path + "/reviews")["openItems"]
    assert _get(wave, "/review-queue")["items"][0]["eventId"] == event["eventId"]
    action = {"operation_id": "disposition", "expected_event_rev": event["eventRev"]}
    action.update(disposition="no_change", reason="No change to thesis.")
    disposition = f"{path}/reviews/{quote(event['eventId'], safe='')}/disposition"
    if replay:
        assert wave.post(disposition, action)["event"]["status"] == "no_change"
        assert wave.post(disposition, action)["replayed"]
        _approve(wave, source, {"retention_expires_at": _EXPIRY.isoformat()})
        fail_write(doc_versions, doc_path, pin, expiry=True)
    _change_live(wave, source, rev=6 if replay else 3)
    before = _state(wave)
    assert _get(wave, doc_path, status=404) == _MISSING
    assert _get(wave, path + "/reviews", status=404) == _MISSING
    queue = {"items": [], "openCount": 0, "total": 0, "feedsAllowlistEmpty": True}
    assert _get(wave, "/review-queue") == queue
    assert wave.post(doc_path, pin, status=422) == _DENIED
    assert wave.post(disposition, action, status=404) == _MISSING
    assert _state(wave) == before


def test_first_notes_access_after_ae8_restore(evidence, tmp_path, monkeypatch):
    wave, source = evidence
    _register_pair(wave)  # Creates the library database included in AE-8.
    retired = _register(wave, replace(source, connector_id="retired_library"))
    _change_live(wave, retired, action=registry.retire_connector)
    path, request = _draft(wave, source)
    edition, publish = _draft(wave, source)
    wave.post(edition + "/publish", publish)
    patch_note = partial(wave.call, "PATCH", "/iq" + path)
    assert patch_note({"rev": request["rev"], "title": "Positive"})["text"] == _TEXT
    assert _TEXT in wave.post(edition + "/export", _EXPORT)["html"]
    sql = """SELECT status, rev, policy_epoch, invalidation_seq FROM connector_state
             ORDER BY connector_id"""
    with _host(wave) as host:
        (_, rev, epoch, seq), inactive = map(tuple, host.execute(sql))
    _backup_wave(wave, tmp_path)
    authority = json.loads(wave.authority.read_text(encoding="utf-8"))
    authority["restore_generation"] += 1
    authority["suspended_connectors"] = [source.connector_id, retired.connector_id]
    wave.authority.write_text(json.dumps(authority), encoding="utf-8")
    _restore_wave(wave, tmp_path, monkeypatch)
    with _host(wave) as host:
        assert list(map(tuple, host.execute(sql))) == [
            ("suspended", rev + 1, epoch + 1, seq + 2),
            (*inactive[:3], inactive[3] + 1),
        ]
    before = _state(wave)
    assert _get(wave, path, status=404) == _MISSING
    assert patch_note({"rev": 2, "title": "Denied"}, status=422) == _DENIED
    assert wave.post(edition + "/export", _EXPORT, status=404) == _MISSING
    assert _state(wave) == before
