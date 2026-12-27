"""Wave 2 lifecycle examples through the production connected HTTP handler."""

import json
import re
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import test_iq_10b_e2e_controls
from test_iq_10b_e2e_controls import NOT_FOUND, NOW, complete
from test_p4_01c_notes_evidence_routes import _POLICY
from test_screens_v2_http import V2

from deploy_workflow.accounts import entitlements, sessions, store
from deploy_workflow.inbox.layout import Layout
from deploy_workflow.iq import chat, holds, install
from deploy_workflow.signal import issuers as signal_issuers
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.publications import DealEntitlementDto, UserFeatureGrantDto
from proof import iq_seed
from react_frontend import iq, iq_selections, routes_notes

wave = test_iq_10b_e2e_controls.wave

_MISSING = {"error": "not_found"}
_DRAFT = {"title": "N-5", "text": "Original", "issuer_id": "a"}
_BODY = "ANS-1: operating cash flow improved."
_SIGNAL = "/signal#/signal/live/issuer/xp"
_SIGNAL_ROOM = "/signal#/signal/live/issuer/1"


def _context(route, row="return-issuer"):
    return {
        "originatingRoute": route,
        "focusTarget": {"role": "button", "rowId": row},
        "focusColumn": "issuer.name",
        "scrollPosition": {"anchorRowKey": row, "anchorOffsetPx": 14},
    }


def _choose(wave, context, issuer="xp"):
    offer = wave.post("/selections/chooser", {"query": issuer})
    return {
        "sourceRef": offer["chooserRef"],
        "operationId": offer["operationId"],
        "memberChoices": [{"issuerId": issuer, "instrumentIds": []}],
        "subjectIssuerId": issuer,
        "returnContext": context,
    }


@pytest.mark.parametrize(
    "route",
    (
        _SIGNAL,
        "/report/P1#overview",
        "/report/P1#modules/cp-3",
        "/report/%50%31#overview",
    ),
)
def test_surface_return_round_trip(wave, route):
    wave.start("base")
    body = _choose(wave, _context(route))
    assert wave.post("/selections/create", body, status=409)["error"] == "library_unavailable"
    wave.flags(writes=True)
    created = wave.post("/selections/create", body)
    ref = {"selectionRef": created["selectionRef"]}
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", ref["selectionRef"])
    assert created == ref | {
        "outcome": "needsIndependentSelection",
        "pickerContext": {},
        "selectionVersion": 1,
    }
    assert wave.post("/selections/resolve", ref) == created
    assert wave.post("/selections/return", ref) == {
        "returnView": _context(route),
        "viewLabel": "Signal" if route.startswith("/signal") else "Report",
        "viewChanged": False,
    }
    assert wave.post("/selections/return", ref, token=wave.other, status=404) == NOT_FOUND
    wave.grants("xp")
    assert wave.post("/selections/return", ref, status=404) == NOT_FOUND
    assert wave.rows("SELECT COUNT(*) FROM messages") == [(0,)]
    assert not wave.arrivals


@pytest.mark.parametrize(
    "route, destination, selected",
    (
        ("/signal#/signal/live/issuer/xq", "xq", "xq"),
        ("/report/M2#overview", "xm", "xm"),
        ("/signal#/signal/live/issuer/xq", "xq", "xp"),
        ("/report/Q1#modules/cp-3", "xq", "xp"),
    ),
)
def test_private_surface_uses_current_destination_grant(wave, route, destination, selected):
    wave.start("mixed")
    wave.flags(writes=True)
    context = _context(route)
    assert (
        wave.post("/selections/create", _choose(wave, context, selected), status=404) == NOT_FOUND
    )
    _grant(wave, destination)
    created = wave.post("/selections/create", _choose(wave, context, selected))
    ref = {"selectionRef": created["selectionRef"]}
    assert wave.post("/selections/return", ref)["returnView"] == context
    wave.grants(destination)
    assert wave.post("/selections/return", ref, status=404) == NOT_FOUND
    wave.grants()
    with _host(wave) as db, db:
        entitlements.revoke_entitlement(db, destination, wave.owner.id)
    assert wave.post("/selections/return", ref, status=404) == NOT_FOUND


def _seed_signal_room(wave, *, name="Signal Room", library_key=None):
    with closing(signal_store.open_db(wave.root)) as db:
        form = signal_issuers.Form(name, (), library_key=library_key)
        assert signal_issuers.add_issuer(db, form, "Signal fixture") == 1


@pytest.mark.parametrize("library_key", ("id:xp", None))
def test_numeric_signal_room_round_trip(wave, library_key):
    wave.start("base")
    wave.flags(writes=True)
    _seed_signal_room(wave, name="Example P", library_key=library_key)
    context = _context(_SIGNAL_ROOM)
    created = wave.post("/selections/create", _choose(wave, context))
    ref = {"selectionRef": created["selectionRef"]}
    assert wave.post("/selections/return", ref) == {
        "returnView": context,
        "viewLabel": "Signal",
        "viewChanged": False,
    }
    assert wave.rows("SELECT COUNT(*) FROM messages") == [(0,)]


@pytest.mark.parametrize("revocation", ("authority", "entitlement"))
def test_numeric_signal_room_rechecks_private_destination(wave, revocation):
    wave.start("base")
    wave.flags(writes=True)
    _seed_signal_room(wave, library_key="xq")
    _grant(wave, "xq")
    context = _context(_SIGNAL_ROOM)
    private = wave.post("/selections/create", _choose(wave, context, "xq"))
    public = wave.post("/selections/create", _choose(wave, context))
    for created in (private, public):
        ref = {"selectionRef": created["selectionRef"]}
        assert wave.post("/selections/return", ref)["returnView"] == context
    if revocation == "authority":
        wave.grants("xq")
    else:
        with _host(wave) as db, db:
            entitlements.revoke_entitlement(db, "xq", wave.owner.id)
    for created in (private, public):
        ref = {"selectionRef": created["selectionRef"]}
        assert wave.post("/selections/return", ref, status=404) == NOT_FOUND
    assert wave.post("/selections/create", _choose(wave, context), status=404) == NOT_FOUND


@pytest.mark.parametrize("room_id", ("1", "999", "9223372036854775808", "%C2%B2"))
def test_numeric_signal_room_without_link_is_refused(wave, room_id):
    wave.start("base")
    wave.flags(writes=True)
    _seed_signal_room(wave)
    context = _context(f"/signal#/signal/live/issuer/{room_id}")
    assert wave.post("/selections/create", _choose(wave, context), status=404) == NOT_FOUND


@pytest.mark.parametrize("new_key", (None, "id:xw"))
def test_numeric_signal_room_return_refuses_changed_link(wave, new_key):
    wave.start("base")
    wave.flags(writes=True)
    _seed_signal_room(wave, name="Example P")
    context = _context(_SIGNAL_ROOM)
    created = wave.post("/selections/create", _choose(wave, context))
    with closing(signal_store.open_db(wave.root)) as db:
        if new_key is None:
            signal_issuers.unlink(db, 1)
        else:
            signal_issuers.set_library_key(db, 1, new_key)
    ref = {"selectionRef": created["selectionRef"]}
    assert wave.post("/selections/return", ref, status=404) == NOT_FOUND


def test_report_destination_must_still_be_admitted(wave):
    wave.start("base")
    wave.flags(writes=True)
    missing = _choose(wave, _context("/report/Unknown#overview"))
    assert wave.post("/selections/create", missing, status=404) == NOT_FOUND
    created = wave.post("/selections/create", _choose(wave, _context("/report/P1#overview")))
    iq_seed.hide(Layout(wave.root), "P1")
    ref = {"selectionRef": created["selectionRef"]}
    assert wave.post("/selections/return", ref, status=404) == NOT_FOUND


@pytest.mark.parametrize(
    "context",
    (
        _context("/coverage"),
        _context("/signal?issuer=xp"),
        _context("https://example.test/report/Example_P_2026"),
        _context("/report/%2e%2e#overview"),
        _context("/report/Example%2FP#overview"),
        _context("/report/Example%00P#overview"),
        _context("/signal#/signal/live/issuer/%2e%2e"),
        _context("/signal#/signal/live/issuer/%252e%252e"),
        _context(_SIGNAL) | {"rowOrder": ["client-row"]},
    ),
)
def test_chooser_rejects_invalid_surface_context(wave, context):
    wave.start("base")
    wave.flags(writes=True)
    assert wave.post("/selections/create", _choose(wave, context), status=400)["error"] == (
        "invalid_request"
    )


def test_surface_return_expiry(wave, monkeypatch):
    wave.start("base")
    wave.flags(writes=True)
    created = wave.post("/selections/create", _choose(wave, _context(_SIGNAL)))
    read = iq_selections.read_authority

    def future(**options):
        auth = read(**options)
        return replace(auth, now=auth.now + timedelta(days=8))

    monkeypatch.setattr(iq_selections, "read_authority", future)
    assert (
        wave.post("/selections/return", {"selectionRef": created["selectionRef"]}, status=404)
        == NOT_FOUND
    )


def test_coverage_returns_original_host_order(wave, monkeypatch):
    ordered = ("d", "a", "f", "b", "e", "c")
    runs = tuple(
        iq_seed._Run(f"RUN-{issuer.upper()}", issuer.upper(), f"Example {index}")
        for index, issuer in enumerate(ordered)
    )
    monkeypatch.setitem(iq_seed._SCENARIOS, "host-order", runs)
    wave.start("host-order")
    wave.flags(writes=True)
    create_op = wave.call("POST", "/screens/save-capability")["createOperationId"]
    screen = wave.call(
        "POST",
        "/screens?schema=2",
        V2 | {"createOperationId": create_op, "sort": [{"field": "issuer.name", "dir": "asc"}]},
    )
    wave.retained_neutral("screens", screen["id"])
    listed = wave.call("GET", "/screens?schema=2")["screens"][0]
    context = _context("/coverage/", "id:f")
    selected = wave.post(
        "/selections/create",
        {
            "sourceRef": screen["id"],
            "operationId": listed["selectionCreateOperationId"],
            "expectedSourceRevision": screen["revisionToken"],
            "memberChoices": [{"issuerId": key, "instrumentIds": []} for key in ("b", "f")],
            "subjectIssuerId": "f",
            "returnContext": context,
        },
    )
    assert selected["outcome"] == "needsIndependentSelection" and selected["pickerContext"] == {}
    result = wave.post("/selections/return", {"selectionRef": selected["selectionRef"]})
    view = result["returnView"]
    assert not result["viewChanged"] and result["viewLabel"] == screen["name"]
    assert view["screenId"] == screen["id"]
    assert view["rowOrder"] == [f"id:{key}" for key in ordered]
    assert view["selectedRows"] == ["id:f", "id:b"]
    assert {key: view[key] for key in context} == context
    assert wave.rows("SELECT COUNT(*) FROM messages") == [(0,)]
    assert not wave.arrivals


def _start_notes(wave):
    wave.root.mkdir()
    wave.start()


@pytest.fixture
def private_note_wave(wave, monkeypatch):
    runs = tuple(
        iq_seed._Run(folder, issuer, name, case_kind="private")
        for folder, issuer, name in (
            ("RUN-AP", "A", "Example A"),
            ("RUN-CP", "C", "Example C"),
        )
    )
    monkeypatch.setitem(iq_seed._SCENARIOS, "private-notes", runs)
    wave.start("private-notes")
    _enable(wave)
    return wave


def _host(wave):
    return closing(entitlements.open_host_private(wave.host, shared_root=wave.root))


def _actor(wave, role):
    with closing(store.open_db(wave.accounts)) as db:
        actor = next(account for account in store.list_accounts(db) if account.profile_type == role)
        return actor, sessions.mint_session(db, actor.id, now=datetime.now(UTC))


def _enable(wave):
    with _host(wave) as db, db:
        db.execute(
            "INSERT INTO adm_settings VALUES ('iq_note_writes_enabled','true',NULL,?)",
            (NOW.isoformat(),),
        )


def _grant(wave, issuer, actor=None):
    with _host(wave) as db, db:
        entitlements.grant_entitlement(
            db,
            DealEntitlementDto(
                issuer, actor or wave.owner.id, "private_read", None, NOW.isoformat()
            ),
        )


def _answer(wave, run=None, *, actor_id=None, sid=None, body=_BODY):
    before = wave.rows("SELECT COUNT(*) FROM research_notes")
    pins = ()
    if run:
        ref = next(ref for ref in iq._library(Layout(wave.root)).runs if ref.folder == run)
        pins = (chat.Pin(f"id:{ref.issuer_id.lower()}", ref.folder, ref.digest, "private"),)
    with wave.deps.store.write() as db:
        session = (
            chat.session(db, sid)
            if sid
            else chat.new_session(
                db,
                actor_id or wave.owner.id,
                holds.DEFAULT_MODEL,
                context_bytes=wave.deps.runner.base_bytes,
                now=wave.deps.clock(),
            )
        )
        _, answer = chat.add_turn(
            db,
            session,
            text="Assess operating cash flow",
            pins=pins,
            raise_private=bool(pins),
            now=wave.deps.clock(),
        )
        # Retained answer fixture. The HTTP server, stores and access checks are real.
        db.execute("UPDATE messages SET state='complete', body=? WHERE id=?", (body, answer.id))
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == before
    return {"source_session_id": session.id, "source_message_id": answer.id}


@pytest.mark.parametrize("setting", (None, '"true"', "1", "null"))
def test_note_write_flag_fails_closed(wave, setting):
    _start_notes(wave)
    if setting is not None:
        with _host(wave) as db, db:
            db.execute(
                "INSERT INTO adm_settings VALUES ('iq_note_writes_enabled',?,NULL,?)",
                (setting, NOW.isoformat()),
            )
    flags = wave.call("GET", "/iq/workspace-flags")
    assert flags["iqNoteWritesEnabled"] is False
    assert not any(
        flags[k] for k in ("workspacePreview", "previewSendEnabled", "selectionWritesEnabled")
    )
    for path in ("/notes/bound", "/notes/keep", "/notes/1/keep"):
        assert wave.post(path, {}, status=409) == {"error": "library_unavailable"}
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(0,)]


def test_asking_in_an_unbound_session_creates_no_note(wave):
    wave.start("base")
    _enable(wave)
    sid = wave.session()
    wave.send(sid, "What changed this quarter?", topicIds=["id:xp"])
    complete(wave, sid)
    assert wave.call("GET", "/iq/notes") == {"notes": []}
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]


def test_bound_note_replays_and_failed_binding_rolls_back(wave):
    _start_notes(wave)
    _enable(wave)
    assert wave.call("GET", "/iq/workspace-flags")["iqNoteWritesEnabled"] is True
    request = {"operation_id": "OP-BOUND", "title": "Bound", "issuer_id": "a"}
    result = wave.post("/notes/bound", request, status=201)
    note = result["note"]
    assert result == {"operation_id": "OP-BOUND", "replayed": False, "note": note}
    assert note["status"] == "draft" and note["mnpi_label"] == "private"
    assert note["author_id"] == wave.owner.id and note["entries"] == []
    assert wave.post("/notes/bound", request) == result | {"replayed": True}
    assert wave.call("GET", f"/iq/sessions/{note['session_id']}")["ideaId"] == note["id"]
    assert wave.rows("SELECT id, idea_id FROM sessions") == [(note["session_id"], note["id"])]
    conflict = request | {"operation_id": "OP-BOUND-2", "session_id": note["session_id"]}
    assert wave.post("/notes/bound", conflict, status=400) == {"error": "invalid_request"}
    assert wave.rows("SELECT id FROM ideas") == [(note["id"],)]
    assert wave.rows("SELECT id, idea_id FROM sessions") == [(note["session_id"], note["id"])]
    assert wave.rows("SELECT idea_id FROM thesis_versions") == [(note["id"],)]
    assert wave.rows("SELECT note_id, session_id FROM note_bindings") == [
        (note["id"], note["session_id"])
    ]
    assert wave.rows("SELECT operation_id FROM note_operations") == [("OP-BOUND",)]


def test_keep_new_replay_conflict_and_read_only_reopen(wave):
    _start_notes(wave)
    _enable(wave)
    request = _answer(wave) | {"operation_id": "OP-K5", "text": _BODY}
    result = wave.post("/notes/keep", request, status=201)
    note = result["note"]
    assert result["operation_id"] == "OP-K5" and not result["replayed"]
    assert note["text"] == _BODY and note["status"] == "draft"
    [entry] = note["entries"]
    assert entry["author_id"] == note["author_id"] == wave.owner.id
    assert entry["verification_state"] == "unchecked" and entry["body"] == _BODY
    assert entry["source_session_id"] == request["source_session_id"]
    assert entry["source_message_id"] == request["source_message_id"]
    with wave.deps.store.read() as db:
        version = db.execute("PRAGMA data_version").fetchone()[0]
        assert wave.post("/notes/keep", request) == result | {"replayed": True}
        assert wave.call("GET", f"/iq/notes/{note['id']}") == note
        assert wave.call("GET", "/iq/notes") == {"notes": [note]}
        assert db.execute("PRAGMA data_version").fetchone()[0] == version
    failure = wave.post("/notes/keep", request | {"text": "ANS-1"}, status=409)
    assert failure == {"error": "operation_conflict"}
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(1,)]
    assert wave.rows("SELECT body FROM note_entries") == [(_BODY,)]


def test_append_targets_original_draft_and_rejects_stale_revision(wave):
    _start_notes(wave)
    _enable(wave)
    request = _answer(wave) | {"operation_id": "OP-APPEND", "expected_rev": 1}
    first = wave.post("/notes", _DRAFT, status=201)
    other = wave.post("/notes", _DRAFT | {"title": "N-6"}, status=201)
    wave.session()
    path = f"/notes/{first['id']}"
    result = wave.post("/notes/keep", request | {"target_note_id": first["id"]})
    kept = result["note"]
    assert kept["id"] == first["id"] and kept["rev"] == 2
    assert kept["text"] == f"Original\n\n{_BODY}"
    assert wave.post(path + "/keep", request) == result | {"replayed": True}
    stale = {"error": "revision_conflict", "current_rev": 2, "current_text": kept["text"]}
    assert wave.post(path + "/keep", request | {"operation_id": "OP-STALE"}, status=409) == stale
    assert wave.call("PATCH", "/iq" + path, {"rev": 1, "text": "Unsaved"}, status=409) == stale
    assert wave.call("GET", "/iq" + path) == kept
    pending = request | {"operation_id": "OP-PENDING", "expected_rev": 4}
    for rev in (2, 3, 4):
        wave.call("PATCH", "/iq" + path, {"rev": rev, "text": f"Live revision {rev + 1}"})
    assert wave.post(path + "/keep", pending, status=409) == {
        "error": "revision_conflict",
        "current_rev": 5,
        "current_text": "Live revision 5",
    }
    assert wave.call("GET", "/iq" + path)["text"] == "Live revision 5"
    assert wave.call("GET", f"/iq/notes/{other['id']}") == other
    assert wave.rows("SELECT operation_id FROM note_operations") == [("OP-APPEND",)]


def test_public_answer_keeps_into_an_issuer_scoped_private_draft(wave):
    _start_notes(wave)
    _enable(wave)
    source = _answer(wave)
    draft = wave.post("/notes", _DRAFT | {"mnpi_label": "private"}, status=201)
    path = f"/notes/{draft['id']}"
    keep = source | {"operation_id": "OP-PUBLIC-APPEND", "expected_rev": 1}

    kept = wave.post(path + "/keep", keep, status=200)["note"]
    assert (kept["id"], kept["rev"]) == (draft["id"], 2)
    assert (kept["issuer_id"], kept["mnpi_label"]) == ("a", "private")
    assert kept["text"] == f"Original\n\n{_BODY}"
    [entry] = kept["entries"]
    assert (entry["source_label"], entry["body"]) == ("public", _BODY)
    assert {key: entry[key] for key in source} == source
    assert wave.call("GET", "/iq" + path) == kept


@pytest.mark.usefixtures("private_note_wave")
def test_pinned_bound_answer_keeps_into_its_own_issuer_scoped_draft(wave):
    _grant(wave, "a")
    bound = wave.post(
        "/notes/bound",
        {"operation_id": "OP-BOUND-PINNED", "issuer_id": "a"},
        status=201,
    )["note"]
    source = _answer(wave, "RUN-AP", sid=bound["session_id"])
    path = f"/notes/{bound['id']}"
    keep = source | {"operation_id": "OP-KEEP-PINNED", "expected_rev": 1}

    kept = wave.post(path + "/keep", keep, status=200)["note"]
    assert (kept["id"], kept["rev"], kept["session_id"]) == (bound["id"], 2, bound["session_id"])
    assert (kept["issuer_id"], kept["mnpi_label"]) == ("a", "private")
    assert kept["text"] == _BODY
    [entry] = kept["entries"]
    assert (entry["source_label"], entry["body"]) == ("private", _BODY)
    assert {key: entry[key] for key in source} == source
    assert wave.call("GET", "/iq" + path) == kept


def test_unpinned_bound_answer_keeps_only_into_its_own_unscoped_draft(wave):
    _start_notes(wave)
    _enable(wave)
    _grant(wave, "a")
    bound = wave.post("/notes/bound", {"operation_id": "OP-BOUND"}, status=201)["note"]
    assert (bound["issuer_id"], bound["mnpi_label"]) == (None, "private")
    source = _answer(wave, sid=bound["session_id"])
    scoped = wave.post("/notes", _DRAFT | {"mnpi_label": "private"}, status=201)
    keep = source | {"operation_id": "OP-OWN-BOUND", "expected_rev": 1}

    kept = wave.post(f"/notes/{bound['id']}/keep", keep, status=200)["note"]
    assert (kept["id"], kept["rev"], kept["session_id"]) == (bound["id"], 2, bound["session_id"])
    assert (kept["issuer_id"], kept["mnpi_label"]) == (None, "private")
    [entry] = kept["entries"]
    assert (entry["source_label"], entry["body"]) == ("private", _BODY)
    assert {key: entry[key] for key in source} == source

    path = f"/notes/{scoped['id']}"
    refused = keep | {"operation_id": "OP-OTHER-BOUND"}
    assert wave.post(path + "/keep", refused, status=422) == {"error": "audience_restriction"}
    assert wave.call("GET", "/iq" + path) == scoped
    assert wave.rows("SELECT note_id FROM note_entries") == [(bound["id"],)]
    assert wave.rows("SELECT note_id FROM note_operations WHERE kind='keep_append'") == [
        (bound["id"],)
    ]


def test_unpinned_bound_answer_cannot_keep_into_its_own_issuer_scoped_draft(wave):
    _start_notes(wave)
    _enable(wave)
    _grant(wave, "a")
    bound = wave.post(
        "/notes/bound",
        {"operation_id": "OP-BOUND", "issuer_id": "a"},
        status=201,
    )["note"]
    assert (bound["issuer_id"], bound["mnpi_label"]) == ("a", "private")
    sid = bound["session_id"]
    source = _answer(wave, sid=sid)
    assert wave.rows("SELECT label FROM sessions WHERE id=?", sid) == [("private",)]
    assert wave.rows("SELECT DISTINCT pins FROM messages WHERE session_id=?", sid) == [("[]",)]
    path = f"/notes/{bound['id']}"
    keep = source | {"operation_id": "OP-SCOPED-BOUND", "expected_rev": 1}

    assert wave.post(path + "/keep", keep, status=422) == {"error": "audience_restriction"}
    assert wave.call("GET", "/iq" + path) == bound
    assert wave.rows("SELECT note_id FROM note_entries") == []
    assert wave.rows("SELECT operation_id FROM note_operations") == [("OP-BOUND",)]


@pytest.mark.parametrize("label", ["public", "private"])
def test_private_keep_cannot_widen_destination_audience(private_note_wave, label):
    wave = private_note_wave
    reader, _ = _actor(wave, "reader")
    _grant(wave, "a", reader.id)
    _grant(wave, "c")
    request = _answer(wave, "RUN-CP") | {"operation_id": "OP-K5-17", "expected_rev": 1}
    note = wave.post("/notes", _DRAFT | {"mnpi_label": label}, status=201)
    path = f"/notes/{note['id']}"
    assert wave.post(path + "/keep", request, status=422) == {"error": "audience_restriction"}
    assert wave.call("GET", "/iq" + path) == note
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]


@pytest.mark.parametrize("external", [True, False])
def test_pending_keep_rechecks_private_access(private_note_wave, external):
    wave = private_note_wave
    _grant(wave, "a")
    request = _answer(wave, "RUN-AP") | {"operation_id": "OP-K5-20", "expected_rev": 1}
    note = wave.post("/notes", _DRAFT | {"mnpi_label": "private"}, status=201)
    if external:
        wave.grants("a")
    else:
        with _host(wave) as db, db:
            entitlements.revoke_entitlement(db, "a", wave.owner.id)
    path = f"/notes/{note['id']}"
    assert wave.post(path + "/keep", request, status=404) == _MISSING
    assert wave.call("GET", "/iq" + path) == note
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]


def test_keep_rechecks_entitlement_after_recording_receipt(private_note_wave, monkeypatch):
    wave = private_note_wave
    _grant(wave, "a")
    request = _answer(wave, "RUN-AP") | {"operation_id": "OP-COMMIT"}
    connect = install.connect
    revoked = []

    with _host(wave) as writer:
        writer.execute("PRAGMA busy_timeout=100")

        def revoke_at_receipt(sql):
            if sql.startswith("INSERT INTO note_operations"):
                with writer:
                    entitlements.revoke_entitlement(writer, "a", wave.owner.id)
                revoked.append(True)

        @contextmanager
        def observe(*args, **kwargs):
            with connect(*args, **kwargs) as db:
                db.set_trace_callback(revoke_at_receipt)
                yield db

        monkeypatch.setattr(install, "connect", observe)
        assert wave.post("/notes/keep", request, status=404) == _MISSING
        assert revoked == [True]
        assert entitlements.get_entitlement_for_issuer(writer, "a", wave.owner.id) is None
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(0,)]


def test_keep_uses_answer_provenance_before_later_turns(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    _grant(wave, "c")
    source = _answer(wave, "RUN-AP")
    _answer(wave, "RUN-CP", sid=source["source_session_id"])
    draft = wave.post("/notes", _DRAFT | {"mnpi_label": "private"}, status=201)
    kept = wave.post(
        f"/notes/{draft['id']}/keep", source | {"operation_id": "OP-PRIOR", "expected_rev": 1}
    )
    assert kept["note"]["text"] == f"Original\n\n{_BODY}"
    result = wave.post("/notes/keep", source | {"operation_id": "OP-NEW"}, status=201)
    assert result["note"]["issuer_id"] == "a"


def test_keep_only_inherits_parent_pins_available_at_continuation(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    _grant(wave, "c")
    parent = _answer(wave, "RUN-AP")["source_session_id"]
    with wave.deps.store.write() as db:
        child = chat.continue_into(
            db,
            parent,
            model=holds.DEFAULT_MODEL,
            base_bytes=0,
            opening="Earlier liquidity assessment.",
            now=wave.deps.clock(),
        )
    _answer(wave, "RUN-CP", sid=parent)
    source = _answer(wave, sid=child.id)
    result = wave.post("/notes/keep", source | {"operation_id": "OP-CONTINUED"}, status=201)
    assert result["note"]["issuer_id"] == "a"


def test_keep_requires_current_private_run_admission(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    source = _answer(wave, "RUN-AP")
    iq_seed.hide(Layout(wave.root), "RUN-AP")
    assert wave.post("/notes/keep", source | {"operation_id": "OP-HIDDEN"}, status=404) == _MISSING
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]
    assert wave.rows("SELECT COUNT(*) FROM research_notes") == [(0,)]


def test_keep_legacy_private_pin_still_uses_issuer_entitlement(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    source = _answer(wave, "RUN-AP")
    with wave.deps.store.write() as db:
        db.execute(
            "UPDATE messages SET pins=? WHERE id=?",
            (json.dumps([{"key": "id:a", "label": "private"}]), source["source_message_id"]),
        )
    iq_seed.hide(Layout(wave.root), "RUN-AP")
    result = wave.post("/notes/keep", source | {"operation_id": "OP-LEGACY"}, status=201)
    assert result["note"]["issuer_id"] == "a"


@pytest.fixture
def revoked_private_note_reader(private_note_wave):
    wave = private_note_wave
    reader, token = _actor(wave, "reader")
    _grant(wave, "a", reader.id)
    _grant(wave, "a")
    original = wave.authority.read_text()
    revoked = json.loads(original) | {"revoked_grants": [{"actor_id": reader.id, "issuer_id": "a"}]}
    wave.authority.write_text(json.dumps(revoked))
    with _host(wave) as db:
        assert entitlements.get_entitlement_for_issuer(db, "a", reader.id) is not None
        assert entitlements.get_entitlement_for_issuer(db, "a", wave.owner.id) is not None
    return wave, token, original


def test_private_keep_new_checks_destination_readers_against_authority(revoked_private_note_reader):
    wave, token, original = revoked_private_note_reader
    keep = _answer(wave, "RUN-AP") | {"operation_id": "OP-NEW-READERS"}
    denied = wave.post("/notes/keep", keep, status=422)
    assert denied == {"error": "audience_restriction"}
    assert wave.rows("SELECT idea_id FROM research_notes") == []
    assert wave.rows("SELECT note_id FROM note_operations") == []
    assert wave.rows("SELECT note_id FROM note_entries") == []
    assert wave.call("GET", "/iq/notes") == {"notes": []}

    wave.authority.write_text(original)
    note = wave.post("/notes/keep", keep, status=201)["note"]
    assert (note["status"], note["issuer_id"], note["mnpi_label"]) == ("draft", "a", "private")
    [entry] = note["entries"]
    assert (entry["source_label"], entry["body"]) == ("private", _BODY)
    path = f"/iq/notes/{note['id']}"
    assert wave.call("GET", path) == note
    assert wave.call("GET", path, status=404, token=token) == _MISSING
    assert wave.call("GET", "/iq/notes", token=token) == {"notes": []}


def test_private_append_checks_destination_readers_against_authority(revoked_private_note_reader):
    wave, token, original = revoked_private_note_reader
    source = _answer(wave, "RUN-AP")
    draft = wave.post("/notes", _DRAFT | {"mnpi_label": "private"}, status=201)
    path = f"/iq/notes/{draft['id']}"
    keep = source | {"operation_id": "OP-READERS", "expected_rev": 1}
    assert wave.call("POST", path + "/keep", keep, status=422) == {"error": "audience_restriction"}
    assert wave.call("GET", path) == draft
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(0,)]
    assert wave.rows("SELECT note_id FROM note_entries") == []

    wave.authority.write_text(original)
    kept = wave.call("POST", path + "/keep", keep, status=200)["note"]
    assert (kept["id"], kept["rev"], kept["mnpi_label"]) == (draft["id"], 2, "private")
    [entry] = kept["entries"]
    assert (entry["source_label"], entry["body"]) == ("private", _BODY)
    assert wave.call("GET", path) == kept
    assert wave.call("GET", path, status=404, token=token) == _MISSING


def test_m1_replay_after_revocation(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    request = _answer(wave, "RUN-AP") | {"operation_id": "OP-REPLAY"}
    wave.post("/notes/keep", request, status=201)
    wave.grants("a")
    assert wave.post("/notes/keep", request, status=404) == _MISSING
    assert wave.post("/notes/keep", request | {"text": "ANS-1"}, status=409) == {
        "error": "operation_conflict"
    }
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(1,)]


def test_append_replay_rechecks_every_kept_source_in_receipt(private_note_wave):
    wave = private_note_wave
    _grant(wave, "a")
    private = _answer(wave, "RUN-AP")
    public = _answer(wave, body="Second answer.")
    draft = wave.post("/notes/keep", private | {"operation_id": "OP-FIRST"}, status=201)["note"]
    path = f"/iq/notes/{draft['id']}/keep"
    request = public | {"operation_id": "OP-SECOND", "expected_rev": draft["rev"]}
    receipt = wave.call("POST", path, request)
    assert wave.call("POST", path, request) == receipt | {"replayed": True}
    wave.grants("a")
    assert wave.call("POST", path, request, status=404) == _MISSING
    assert wave.rows("SELECT COUNT(*) FROM note_operations") == [(2,)]


def test_lead_a_private_keep_cannot_become_public(private_note_wave):
    wave = private_note_wave
    _grant(wave, "c")
    source = _answer(wave, "RUN-CP")
    kept = wave.post("/notes/keep", source | {"operation_id": "OP-PRIVATE"}, status=201)["note"]
    path = f"/iq/notes/{kept['id']}"
    assert wave.call("PATCH", path, {"rev": 1, "mnpi_label": "public"}, status=422) == {
        "error": "mnpi_breach"
    }
    assert wave.call("GET", path) == kept


def test_published_note_hides_removed_entries_and_private_session_metadata(wave, monkeypatch):
    _start_notes(wave)
    _enable(wave)
    source = _answer(wave, body="Preliminary passage.")
    approved = _answer(wave, body="Approved text.")
    bound = wave.post(
        "/notes/bound",
        {"operation_id": "OP-PUBLIC", "text": "Initial", "mnpi_label": "public"},
        status=201,
    )["note"]
    path = f"/iq/notes/{bound['id']}"
    kept = wave.call(
        "POST", path + "/keep", source | {"operation_id": "OP-PASSAGE", "expected_rev": 1}
    )
    assert kept["note"]["entries"][0]["body"] == "Preliminary passage."
    wave.call("POST", path + "/keep", approved | {"operation_id": "OP-APPROVED", "expected_rev": 2})
    wave.call("PATCH", path, {"rev": 3, "text": "Approved text."})
    monkeypatch.setattr(routes_notes, "PublicationPolicy", lambda: _POLICY)
    wave.call("POST", path + "/publish", {"rev": 4})
    assert [entry["body"] for entry in wave.call("GET", path)["entries"]] == ["Approved text."]
    other = wave.call("GET", path, token=wave.other)
    assert other["text"] == "Approved text."
    assert other["session_id"] is None and other["entries"] == []
    assert wave.call("GET", "/iq/notes", token=wave.other) == {"notes": [other]}


def test_unpinned_private_answer_cannot_append_to_a_non_bound_note(wave):
    _start_notes(wave)
    _enable(wave)
    sid = wave.session()
    with wave.deps.store.write() as db:
        chat.raise_label(db, sid, now=wave.deps.clock())
    source = _answer(wave, sid=sid)
    note = wave.post("/notes", _DRAFT | {"issuer_id": None, "mnpi_label": "private"}, status=201)
    path = f"/iq/notes/{note['id']}"
    keep = source | {"operation_id": "OP-UNSCOPED", "expected_rev": 1}
    assert wave.call("POST", path + "/keep", keep, status=422) == {"error": "audience_restriction"}
    assert wave.call("GET", path) == note


def test_every_assembly_write_requires_readable_authority(wave):
    _start_notes(wave)
    _enable(wave)
    wave.authority.unlink()
    for path in ("/notes/bound", "/notes/keep", "/notes/1/keep"):
        assert wave.post(path, {}, status=409) == {"error": "library_unavailable"}


def test_note_access_parity_before_and_after_write_grant(wave):
    _start_notes(wave)
    _enable(wave)
    actor, token = _actor(wave, "analyst")
    source = _answer(wave, actor_id=actor.id)
    note = wave.post("/notes", _DRAFT, status=201)
    for status in (403, 404):
        expected = {"error": "forbidden"} if status == 403 else _MISSING
        for nid in (note["id"], 999):
            path = f"/iq/notes/{nid}"
            keep = source | {"operation_id": "OP-OTHER", "expected_rev": 1}
            assert wave.call("GET", path, status=404, token=token) == _MISSING
            assert wave.call("PATCH", path, {"rev": 1}, status=status, token=token) == expected
            assert wave.call("POST", path + "/keep", keep, status=status, token=token) == expected
            assert (
                wave.post("/notes/keep", keep | {"target_note_id": nid}, token=token, status=status)
                == expected
            )
        if status == 403:
            with _host(wave) as db, db:
                entitlements.grant_feature(
                    db,
                    UserFeatureGrantDto(
                        actor.id, "iq_research_notes", True, wave.owner.id, NOW.isoformat()
                    ),
                )
