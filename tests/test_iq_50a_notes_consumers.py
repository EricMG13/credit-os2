"""Frozen 50A examples on the real Notes, publication and connector stores."""

import json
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

from deploy_workflow.iq import chat, holds, install, publication_service
from deploy_workflow.iq import connector_observations as obs
from deploy_workflow.iq import connectors as registry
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
    with _host(wave) as host:
        change = partial(_change, host, wave.owner, connector_id=source.connector_id)
        change(registry.register_connector, 0, definition=_DEFINITION)
        change(registry.validate_connector, 1, checks=_checks(wave.owner.id))
        change(registry.approve_connector, 2)
        return obs.record_observation(host, actor=wave.owner, observation=source, now=_EXPIRY)


def _draft(wave, source, **options):
    path, request = _create(wave, **({"issuer_id": "acme", "text": _TEXT} | options))
    _pin(wave, _id(path), source)
    return path, request


def _pin(wave, note, source):
    with _host(wave) as host, install.connect(wave.accounts / FILE) as iq:
        return obs.pin_observation_to_note(
            iq,
            host,
            note_id=note,
            observation=source,
            actor=wave.owner,
            authority=read_authority,
            now=datetime.now(UTC),
        )


def _id(path):
    return int(path.rsplit("/", 1)[1])


def _change_live(wave, source, action=registry.suspend_connector):
    with _host(wave) as host:
        _change(host, wave.owner, action, 3, connector_id=source.connector_id)


def _advance(wave, source, rights, *, audience=None):
    definition = _DEFINITION | {"version": 2, "rights": RIGHTS | rights}
    if audience is not None:
        definition["audience"] = audience
    with _host(wave) as host:
        change = partial(_change, host, wave.owner, connector_id=source.connector_id)
        change(registry.register_connector, 3, definition=definition)
        check = "retention" if rights.get("display") is False else "display"
        change(registry.validate_connector, 4, checks=_checks(wave.owner.id, check))
        assert change(registry.approve_connector, 5)["activeVersion"] == 2


def _state(wave):
    tables = (
        "ideas research_notes thesis_versions sessions messages holds note_entries note_bindings "
        "note_operations pub_operations pub_deliveries pub_withdrawals note_doc_pins "
        "note_doc_pin_ops review_events review_disposition_ops review_event_history"
    ).split()
    host_tables = ("note_connector_pins", "note_publications", "note_lineage_order")
    with _host(wave) as host:
        return (
            [wave.rows(f"SELECT * FROM {table}") for table in tables],
            [host.execute(f"SELECT * FROM {table}").fetchall() for table in host_tables],
            tuple(wave.arrivals),
        )


def _continue(wave, sid):
    with wave.deps.store.write() as iq:
        return chat.new_session(
            iq, wave.owner.id, holds.DEFAULT_MODEL, context_bytes=100, source_id=sid, now=_EXPIRY
        ).id


def test_draft_and_assembly_surfaces(evidence):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    bound_req = {
        "operation_id": "bound", "issuer_id": "acme", "text": _TEXT, "mnpi_label": "public"
    }
    draft = wave.post("/notes/bound", bound_req, status=201)["note"]
    path = f"/notes/{draft['id']}"
    _pin(wave, draft["id"], source)
    assert wave.post("/notes/bound", bound_req)["replayed"]
    assert _get(wave, path)["text"] == _TEXT
    assert _get(wave, "/notes")["notes"][0]["text"] == _TEXT
    prior, publish = _draft(wave, source)
    edition = wave.post(prior + "/publish", publish)
    copy = {"supersedes_id": edition["id"], "title": "Revised", "text": _TEXT}
    copied = wave.post("/notes", copy, status=201)["id"]
    patch = partial(wave.call, "PATCH", "/iq" + path, {"rev": 1, "title": "Revised"})
    assert patch()["rev"] == 2
    assert patch(status=409)["current_text"] == _TEXT
    child, spare = (_continue(wave, draft["session_id"]) for _ in range(2))
    second = bound_req | {"operation_id": "child", "session_id": child}
    child_note = wave.post("/notes/bound", second, status=201)["note"]["id"]
    keep = _answer(wave, sid=child, body=_TEXT) | {"operation_id": "keep", "issuer_id": "acme"}
    kept = wave.post("/notes/keep", keep, status=201)["note"]["id"]
    assert wave.post("/notes/keep", keep)["replayed"]
    append = {key: val for key, val in keep.items() if key != "issuer_id"}
    append |= {"operation_id": "append", "expected_rev": 1}
    blank, _ = _create(wave, issuer_id="acme")
    assert _TEXT in wave.post(blank + "/keep", append)["note"]["text"]
    assert wave.post(blank + "/keep", append)["replayed"]
    stale = append | {"operation_id": "stale"}
    assert _TEXT in wave.post(blank + "/keep", stale, status=409)["current_text"]
    wave.post(f"/notes/{copied}/publish", {"rev": 1, "operation_id": "successor"})
    assert _get(wave, prior)["status"] == "superseded"
    with _host(wave) as host:
        pins = host.execute("SELECT note_id, observation_version FROM note_connector_pins")
        assert set(map(tuple, pins)) == {
            (note, source.observation_version)
            for note in (draft["id"], copied, child_note, kept, edition["id"], _id(blank))
        }
    _change_live(wave, source)
    before = _state(wave)
    for note_path in (path, prior, f"/notes/{copied}", blank):
        assert _get(wave, note_path, status=404) == _MISSING
    assert _get(wave, "/notes") == {"notes": []}
    assert patch(status=422) == _DENIED
    assert wave.call("PATCH", "/iq" + path, {"rev": 2, "title": "Denied"}, status=422) == _DENIED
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
    clean, _ = _create(wave)
    assert _get(wave, clean)["supersedes_id"] is None


@pytest.mark.parametrize("phase", ["new", "recover-denied", "recover-allowed", "replay"])
def test_publish_and_distribution_surfaces(evidence, monkeypatch, phase):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    path, request = _draft(wave, source)
    assert wave.post(path + "/publish-preview", request)["eligible"]
    assert wave.call("GET", f"/iq{path}/publish-preview?rev=1")["eligible"]
    if phase.startswith("recover"):
        _interrupt(wave, monkeypatch, path, request, window="A")
    published = phase in ("recover-allowed", "replay")
    if published:
        result = wave.post(path + "/publish", request)
        assert result["text"] == _TEXT and result["publicationStatus"] == "published"
        assert wave.post(path + "/publish", request)["replayed"]
        assert _listed(wave)
        _deliver(wave, path, "link", _other_id(wave))
        assert _deliver(wave, path, "link", _other_id(wave))["replayed"]
        assert _get(wave, path + "/deliveries")["deliveries"]
        assert _TEXT in wave.post(path + "/export", _EXPORT)["html"]
        assert wave.post(path + "/export", _EXPORT)["replayed"]
    _change_live(wave, source)
    before = _state(wave)
    assert wave.post(path + "/publish-preview", request, status=422) == _DENIED
    assert wave.call("GET", f"/iq{path}/publish-preview?rev=1", status=404) == _MISSING
    assert wave.post(path + "/publish", request, status=422) == _DENIED
    if published:
        assert not _listed(wave)
        assert _get(wave, path + "/deliveries", status=404) == _MISSING
        assert _deliver(wave, path, "link", _other_id(wave), status=404) == _MISSING
        assert wave.post(path + "/export", _EXPORT, status=404) == _MISSING
    assert _state(wave) == before


def _listed(wave):
    with _host(wave) as host, install.connect(wave.accounts / FILE, "ro") as iq:
        return list(_note_editions(iq, host, wave.owner.id))


@pytest.mark.parametrize("revoked", [False, True])
def test_withdrawal_preserves_governance_only(evidence, revoked):
    """EX-50A-08 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    path, request = _draft(wave, source, mnpi_label="private" if revoked else "public")
    published = wave.post(path + "/publish", request)
    assert _get(wave, path)["text"] == _TEXT
    if revoked:
        wave.grants("acme")
    else:
        _change_live(wave, source)
    assert _get(wave, path, status=404) == _MISSING
    before = _state(wave)
    result = wave.post(
        path + "/withdraw", {"rev": published["rev"]}, status=404 if revoked else 200
    )
    assert result == (_MISSING if revoked else {"status": "withdrawn"})
    if revoked:
        assert _state(wave) == before
    if not revoked:
        assert _get(wave, path, status=404) == _MISSING
        replacement = {"title": "Clean", "text": "New view.", "supersedes_id": published["id"]}
        draft = wave.post("/notes", replacement, status=201)
        assert (draft["text"], draft["entries"], draft["supersedes_id"]) == ("New view.", [], None)
        assert _get(wave, f"/notes/{draft['id']}")["text"] == "New view."
        with _host(wave) as host:
            assert [row[0] for row in host.execute("SELECT note_id FROM note_connector_pins")] == [
                published["id"]
            ]


@pytest.mark.parametrize(
    ("right", "leaf", "error"),
    [
        ("export", "export", "export_not_permitted"),
        ("onward_distribution", "deliver", "distribution_not_permitted"),
    ],
)
def test_mixed_edition_refuses_independent_delivery_right(evidence, right, leaf, error):
    """EX-50A-04/08 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    mixed = _register(wave, replace(source, connector_id="second_library"))
    path, request = _draft(wave, source)
    _pin(wave, _id(path), mixed)
    assert wave.post(path + "/publish", request)["text"] == _TEXT
    payload = (
        _EXPORT if leaf == "export" else {"operation_id": "link", "recipients": [_other_id(wave)]}
    )
    call = partial(wave.post, path + "/" + leaf)
    assert not call(payload)["replayed"]
    _advance(wave, mixed, {right: False})
    before = _state(wave)
    assert _get(wave, path)["text"] == _TEXT
    for body in (payload, payload | {"operation_id": "new"}):
        assert call(body, status=422) == {"error": error}
    assert _state(wave) == before


def test_distribution_and_publish_replay_check_every_destination(evidence):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    path, request = _draft(wave, source)
    wave.post(path + "/publish", request)
    other = _other_id(wave)
    assert not _deliver(wave, path, "link", other)["replayed"]
    audience = {"scope": "named_accounts", "account_ids": [wave.owner.id], "issuer_ids": []}
    _advance(wave, source, {}, audience=audience)
    before = _state(wave)
    assert _get(wave, path)["text"] == _TEXT
    assert _get(wave, path, token=wave.other, status=404) == _MISSING
    for op in ("link", "new"):
        assert _deliver(wave, path, op, other, status=422) == _DENIED
    assert wave.post(path + "/publish", request, status=422) == _DENIED
    assert _state(wave) == before


@pytest.mark.parametrize("right", ["display", "retention", "expiry", "quote", "model_processing"])
def test_draft_rights_narrow_independently(evidence, monkeypatch, right):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    path, request = _draft(wave, source)
    other, publish = _draft(wave, source)
    edition = wave.post(other + "/publish", publish)
    clone = {"supersedes_id": edition["id"], "text": _TEXT, "title": "Revision"}
    copied = wave.post("/notes", clone, status=201)
    assert copied["text"] == _TEXT
    if right == "quote":
        keep = _answer(wave, body=_TEXT) | {"expected_rev": 1, "operation_id": "quote"}
        keep_path = f"/notes/{copied['id']}/keep"
        assert wave.post(keep_path, keep)["note"]["rev"] == 2
    patch = partial(wave.call, "PATCH", "/iq" + path)
    if right == "expiry":
        _advance(wave, source, {"retention_expires_at": _EXPIRY.isoformat()})
        before_expiry = _EXPIRY - timedelta(seconds=1)
        monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: before_expiry)
    assert patch({"rev": request["rev"], "title": "Positive"})["text"] == _TEXT
    if right == "expiry":
        monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: _EXPIRY)
    else:
        _advance(wave, source, {right: False})
    before = _state(wave)
    if right in {"quote", "model_processing"}:
        assert _get(wave, path)["text"] == _TEXT
        if right == "quote":
            denied_quote = {"error": "quote_not_permitted"}
            assert wave.post("/notes", clone, status=422) == denied_quote
            assert wave.post(keep_path, keep, status=422) == denied_quote
    else:
        assert _get(wave, path, status=404) == _MISSING
        code = _MISSING if right == "display" else _DENIED
        status = 404 if right == "display" else 422
        assert patch({"rev": 2, "title": "Denied"}, status=status) == code
    assert _state(wave) == before


def test_legacy_publication_rechecks_connector_at_direct_boundary(evidence):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    path, request = _draft(wave, source)
    with _host(wave) as host, install.connect(wave.accounts / FILE) as iq:
        assert _legacy_publish(wave, (iq, host), _id(path), request)[0] == 200
        _change_live(wave, source)
        before = _state(wave)
        with pytest.raises(publication_service.Refused) as refusal:
            _legacy_publish(wave, (iq, host), _id(path), request)
        assert (refusal.value.status, refusal.value.body) == (422, _DENIED)
        assert _state(wave) == before


@pytest.mark.parametrize("replay", [False, True])
def test_document_pin_and_review_routes(evidence, replay):
    """EX-50A-04 [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    _, alias, replacement = _register_pair(wave)
    path, request = _draft(wave, source)
    doc_path = path + "/doc-pins"
    pin = {
        "doc_id": alias["doc_id"],
        "role": "current_basis",
        "operation_id": "pin",
        "expected_rev": request["rev"],
    }
    saved = wave.post(doc_path, pin)
    assert wave.post(doc_path, pin)["replayed"]
    assert _get(wave, doc_path)["pins"][0]["docId"] == alias["doc_id"]
    draft, draft_request = _draft(wave, source)
    first = pin | {"expected_rev": draft_request["rev"]}
    assert not wave.post(draft + "/doc-pins", first)["replayed"]
    wave.post(path + "/publish", request | {"rev": saved["rev"]})
    wave.post("/doc-replacements", replacement)
    [event] = _get(wave, path + "/reviews")["openItems"]
    assert _get(wave, "/review-queue")["items"][0]["eventId"] == event["eventId"]
    action = {
        "disposition": "no_change",
        "reason": "No change to thesis.",
        "expected_event_rev": event["eventRev"],
        "operation_id": "disposition",
    }
    disposition = f"{path}/reviews/{quote(event['eventId'], safe='')}/disposition"
    if replay:
        assert wave.post(disposition, action)["event"]["status"] == "no_change"
        assert wave.post(disposition, action)["replayed"]
    _change_live(wave, source)
    before = _state(wave)
    assert _get(wave, doc_path, status=404) == _MISSING
    assert _get(wave, path + "/reviews", status=404) == _MISSING
    queue = {"items": [], "openCount": 0, "total": 0, "feedsAllowlistEmpty": True}
    assert _get(wave, "/review-queue") == queue
    assert wave.post(doc_path, pin, status=422) == _DENIED
    fresh = first | {"operation_id": "fresh", "expected_rev": 2}
    assert wave.post(draft + "/doc-pins", fresh, status=422) == _DENIED
    assert wave.post(disposition, action, status=404) == _MISSING
    assert _state(wave) == before


def test_first_notes_access_after_ae8_restore(evidence, tmp_path, monkeypatch):
    """EX-50A-11b [CONTROLLED-OFFLINE-FIXTURE]."""
    wave, source = evidence
    _register_pair(wave)  # Creates the library database included in AE-8.
    retired = _register(wave, replace(source, connector_id="retired_library"))
    _change_live(wave, retired, action=registry.retire_connector)
    path, request = _draft(wave, source)
    edition, publish = _draft(wave, source)
    wave.post(edition + "/publish", publish)
    patch = {"rev": request["rev"], "title": "Positive"}
    assert _get(wave, path)["text"] == _TEXT
    assert wave.call("PATCH", "/iq" + path, patch)["text"] == _TEXT
    assert _TEXT in wave.post(edition + "/export", _EXPORT)["html"]
    sql = """SELECT status, rev, policy_epoch, invalidation_seq FROM connector_state
             ORDER BY connector_id"""
    with _host(wave) as host:
        (_, rev, epoch, seq), inactive = map(tuple, host.execute(sql))
    _backup_wave(wave, tmp_path)
    authority = json.loads(wave.authority.read_text(encoding="utf-8"))
    authority.update(
        restore_generation=authority["restore_generation"] + 1,
        suspended_connectors=[source.connector_id, retired.connector_id],
    )
    wave.authority.write_text(json.dumps(authority), encoding="utf-8")
    _restore_wave(wave, tmp_path, monkeypatch)
    with _host(wave) as host:
        assert list(map(tuple, host.execute(sql))) == [
            ("suspended", rev + 1, epoch + 1, seq + 2),
            (*inactive[:3], inactive[3] + 1),
        ]
    before = _state(wave)
    assert _get(wave, path, status=404) == _MISSING
    assert wave.call("PATCH", "/iq" + path, patch | {"rev": 2}, status=422) == _DENIED
    assert wave.post(edition + "/export", _EXPORT, status=404) == _MISSING
    assert _state(wave) == before
