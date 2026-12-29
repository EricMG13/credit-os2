"""Frozen EX-50A-04, 08 and 11b on real stores [CONTROLLED-OFFLINE-FIXTURE]."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from test_iq_10d_http_and_10c_return import _answer, _enable, _grant, private_note_wave
from test_iq_40a_publication_authority import _create, _host
from test_iq_40a_resolver_and_publish import _interrupt, _other_id
from test_iq_40b_distribution_and_lineage import _EXPORT, _deliver, _get
from test_iq_40d_handover_recovery import _backup_wave, _restore_wave
from test_iq_40d_routes import _register_pair, live
from test_iq_50a_observations import SAMPLE
from test_iq_50a_registry_rights import DEFINITION, FIELD, RIGHTS, _change, _checks

from deploy_workflow.accounts import entitlements
from deploy_workflow.accounts.store import write_transaction
from deploy_workflow.iq import (
    chat,
    doc_versions,
    edition_distribution,
    holds,
    install,
    memory,
    note_assembly,
    notes,
)
from deploy_workflow.iq import connector_observations as obs
from deploy_workflow.iq import connectors as registry
from deploy_workflow.iq.store import FILE
from deploy_workflow.signal import store as signal_store
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV, read_authority
from react_frontend import routes_notes
from react_frontend.library import _note_editions

__all__ = ["live", "private_note_wave"]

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
    clock = (lambda: _EXPIRY) if rights.get("retention_expires_at") == _EXPIRY.isoformat() else None
    with _host(wave) as host:
        change = partial(_change, host, wave.owner, connector_id=source.connector_id)
        change(registry.register_connector, rev, definition=definition)
        checks = _checks(wave.owner.id, permitted)
        change(registry.validate_connector, rev + 1, checks=checks, clock=clock)
        change(registry.approve_connector, rev + 2, clock=clock)


def _draft(wave, source, **options):
    path, request = _create(wave, **({"issuer_id": "acme", "text": _TEXT} | options))
    _pin(wave, _id(path), source)
    return path, request


def _pin(wave, note, source, *, role="current_basis"):
    with install.connect(wave.accounts / FILE) as iq, _host(wave) as host:
        pin = {"note_id": note, "observation": source, "actor": wave.owner}
        obs.pin_observation_to_note(
            iq, host, **pin, authority=read_authority, now=_EXPIRY, role=role
        )


def _id(path):
    return int(path.rsplit("/", 1)[1])


def _change_live(wave, source, *, rev=3, clock=None):
    with _host(wave) as host:
        _change(
            host,
            wave.owner,
            registry.suspend_connector,
            rev,
            connector_id=source.connector_id,
            clock=clock,
        )


def _state(wave):
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        return install.table_digests(iq), install.table_digests(host), tuple(wave.arrivals)


def _continue(wave, sid):
    with wave.deps.store.write() as iq:
        return chat.new_session(
            iq, wave.owner.id, holds.DEFAULT_MODEL, context_bytes=100, source_id=sid, now=_EXPIRY
        ).id


def _future_expiry():
    return max(_EXPIRY, datetime.now(UTC)) + timedelta(days=1)


@pytest.mark.parametrize("replay", [False, True])
def test_private_keep_holds_entitlement_lock_through_iq_commit(
    private_note_wave, monkeypatch, replay
):
    wave = private_note_wave
    actor = wave.owner.id
    _grant(wave, "a")
    request = _answer(wave, "RUN-AP") | {"operation_id": "locked-keep"}
    if replay:
        wave.post("/notes/keep", request, status=201)
    connect = install.connect
    attempts = []

    with _host(wave) as writer:
        writer.execute("PRAGMA busy_timeout=0")

        def revoke_at_commit(sql):
            if sql == "COMMIT":
                try:
                    with write_transaction(writer):
                        entitlements.revoke_entitlement(writer, "a", actor)
                except sqlite3.OperationalError as error:
                    attempts.append(error.sqlite_errorcode)
                else:
                    attempts.append(sqlite3.SQLITE_OK)

        @contextmanager
        def observe(*args, **kwargs):
            with connect(*args, **kwargs) as db:
                db.set_trace_callback(revoke_at_commit)
                yield db

        monkeypatch.setattr(install, "connect", observe)
        receipt = wave.post("/notes/keep", request, status=200 if replay else 201)
        assert receipt["replayed"] is replay
        assert attempts == [sqlite3.SQLITE_BUSY]
        entitlement = entitlements.get_entitlement_for_issuer(writer, "a", actor)
        assert entitlement is not None
        with write_transaction(writer):
            entitlements.revoke_entitlement(writer, "a", actor)
    assert wave.post("/notes/keep", request, status=404) == _MISSING


@pytest.mark.parametrize("replay", [False, True])
def test_keep_rejects_authority_in_host_private_dir(evidence, monkeypatch, replay):
    wave, _ = evidence
    request = _answer(wave) | {"operation_id": "outside-host"}
    if replay:
        wave.post("/notes/keep", request, status=201)
    authority = wave.host / "rights.json"
    authority.write_bytes(wave.authority.read_bytes())
    monkeypatch.setenv(AUTHORITY_ENV, str(authority))
    before = _state(wave)
    result = wave.post("/notes/keep", request, status=409)
    assert result == {"error": "library_unavailable"}
    assert _state(wave) == before


def test_hostless_binding_checks_authority_and_direct_pins(evidence, monkeypatch):
    wave, source = evidence
    op = note_assembly.Operation(wave.owner.id, "hostless", _EXPIRY)
    request = note_assembly.BoundNote(0)
    with install.connect(wave.accounts / FILE) as iq, _host(wave) as host:
        # Exercise an older IQ store without the host requirement set by chat wiring.
        with write_transaction(iq):
            iq.execute("DELETE FROM schema_meta WHERE key = 'connector_host_required'")
        start = partial(note_assembly.start_bound_note, iq, op, request)
        for path in (str(wave.authority), ""):
            monkeypatch.setenv(AUTHORITY_ENV, path)
            with pytest.raises(note_assembly.AudienceRestriction):
                start()
        with monkeypatch.context() as legacy:
            legacy.delenv(AUTHORITY_ENV)
            replayed, receipt = start()
            assert not replayed
        monkeypatch.setenv(AUTHORITY_ENV, str(wave.authority))
        obs.pin_observation_to_note(
            iq,
            host,
            note_id=receipt["note"]["id"],
            observation=source,
            actor=wave.owner,
            authority=read_authority,
            now=_EXPIRY,
        )
        monkeypatch.delenv(AUTHORITY_ENV)
        with pytest.raises(note_assembly.AudienceRestriction):
            start()


def test_keep_replay_checks_expiry_after_locking_receipt_target(evidence, monkeypatch):
    wave, source = evidence
    request = _answer(wave) | {"operation_id": "replay-expiry"}
    receipt = wave.post("/notes/keep", request, status=201)
    _pin(wave, receipt["note"]["id"], source)
    expiry = _future_expiry()
    _approve(wave, source, {"retention_expires_at": expiry.isoformat()})
    now = expiry - timedelta(seconds=1)
    monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: now)
    assert wave.post("/notes/keep", request)["replayed"]
    before = _state(wave)

    @contextmanager
    def lock(db):
        nonlocal now
        with write_transaction(db):
            if not db.execute("PRAGMA database_list").fetchone()[2].endswith(FILE):
                now = expiry
            yield

    monkeypatch.setattr(note_assembly, "write_transaction", lock)
    assert wave.post("/notes/keep", request, status=422) == _DENIED
    assert now == expiry
    assert _state(wave) == before


@pytest.fixture
def fail_write(evidence, monkeypatch):
    wave, _ = evidence

    def check(module, target, payload, *, host_commit=False, service=None):
        now = _EXPIRY - timedelta(seconds=1)
        before = _state(wave)

        def authorize(event, statement, *_):
            commit = event == sqlite3.SQLITE_TRANSACTION and statement == "COMMIT"
            return sqlite3.SQLITE_DENY if commit else sqlite3.SQLITE_OK

        @contextmanager
        def lock(db):
            nonlocal now
            with write_transaction(db):
                iq = db.execute("PRAGMA database_list").fetchone()[2].endswith(FILE)
                if service is None and iq != host_commit:
                    db.set_authorizer(authorize)
                elif not iq:
                    now = _EXPIRY
                yield

        with monkeypatch.context() as patch:
            patch.setattr(module, "write_transaction", lock)
            if service is None:
                assert wave.post(target, payload, status=503) == {"error": "notes_unavailable"}
            else:
                patch.setattr(routes_notes.iq_routes, "_now", lambda: now)
                original = getattr(module, service)

                def defaults(*args, **kwargs):
                    if service == "start_bound_note":
                        iq, op, draft = args
                        replay = replace(op, operation_id="bound"), replace(draft, session_id=None)
                        denied = note_assembly.AudienceRestriction
                        with patch.context() as env:
                            env.setenv(AUTHORITY_ENV, "")
                            for unset in (False, True):
                                if unset:
                                    env.delenv(AUTHORITY_ENV)
                                for request in ((op, draft), replay):
                                    pytest.raises(denied, original, iq, *request)
                        assert _state(wave) == before
                        return original(*args, host_db=kwargs["host_db"])
                    return original(*args)

                patch.setattr(module, service, defaults)
                patch.setattr(module, "datetime", SimpleNamespace(now=lambda _: now))
                assert wave.post(target, payload, status=422) == _DENIED
        after = _state(wave)
        assert after[1:] == before[1:] and (after[0] != before[0]) is host_commit

    return check


def test_host_commit_failure_withholds_durable_append(evidence, fail_write):
    wave, source = evidence
    _, note = _bound(wave, source)
    older = _register(wave, replace(source, connector_id="older_basis"))
    path, _ = _draft(wave, older)
    keep = _answer(wave, sid=note["session_id"]) | {"expected_rev": 1, "operation_id": "append"}
    fail_write(note_assembly, path + "/keep", keep, host_commit=True)
    note_id = _id(path)
    before = _state(wave)
    with pytest.raises(registry.ConnectorConflict) as refused:
        _pin(wave, note_id, source, role="historical_comparison")
    assert (refused.value.status, refused.value.code) == (409, "pin_role_conflict")
    assert _state(wave) == before
    with _host(wave) as host, write_transaction(host):
        sql = """INSERT INTO note_connector_pins
                 SELECT ?, connector_id, descriptor_version, observation_id, observation_version,
                        'historical_comparison', pinned_by, pinned_at
                 FROM note_connector_pins WHERE note_id = ?"""
        host.execute(sql, (note_id, note["id"]))
    before = _state(wave)
    assert _get(wave, path, status=404) == _MISSING
    assert wave.call("PATCH", "/iq" + path, {"rev": 1, "title": "Denied"}, status=422) == _DENIED
    assert wave.post(path + "/export", _EXPORT, status=404) == _MISSING
    assert _state(wave) == before


def test_keep_pin_role_conflict_rolls_back_append_and_receipt(evidence):
    wave, source = evidence
    _, note = _bound(wave, source)
    path, _ = _create(wave, issuer_id="acme")
    _pin(wave, _id(path), source, role="historical_comparison")
    keep = _answer(wave, sid=note["session_id"]) | {"expected_rev": 1, "operation_id": "role"}
    before = _state(wave)
    assert wave.post(path + "/keep", keep, status=409) == {"error": "pin_role_conflict"}
    assert _state(wave) == before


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
    assert patch(change)["text"] == patch(change, status=409)["current_text"] == _TEXT
    child, spare = (_continue(wave, draft["session_id"]) for _ in range(2))
    second = bound_req | {"operation_id": "child", "session_id": child}
    child_note = wave.post("/notes/bound", second, status=201)["note"]["id"]
    keep = _answer(wave, sid=child, body=_TEXT) | {"operation_id": "keep"}
    kept = wave.post("/notes/keep", keep, status=201)["note"]["id"]
    assert wave.post("/notes/keep", keep)["replayed"]
    append = keep | {"operation_id": "append", "expected_rev": 1}
    blank, _ = _create(wave, issuer_id="acme")
    target = blank + "/keep"
    fail_write(note_assembly, target, append)
    assert _TEXT in wave.post(target, append)["note"]["text"]
    assert wave.post(target, append)["replayed"]
    stale = append | {"operation_id": "stale"}
    assert _TEXT in wave.post(target, stale, status=409)["current_text"]
    wave.post(f"/notes/{copied}/publish", {"rev": 1, "operation_id": "successor"})
    note_ids = (draft["id"], copied, child_note, kept, _id(prior), _id(blank))
    assert _pins(wave) == {(note, source.observation_version) for note in note_ids}
    _approve(wave, source, {"quote": False})
    before = _state(wave)
    for url, payload in (("/notes", copy), (target, append)):
        assert wave.post(url, payload, status=422) == {"error": "quote_not_permitted"}
    assert _state(wave) == before
    _change_live(wave, source, rev=6)
    before = _state(wave)
    for note_path in (path, prior, f"/notes/{copied}"):
        assert _get(wave, note_path, status=404) == _MISSING
    assert _get(wave, "/notes") == {"notes": []}
    for rev in (1, 2):
        assert patch(change | {"rev": rev}, status=422) == _DENIED
    assert wave.post("/notes", copy, status=404) == _MISSING
    new_bound = second | {"operation_id": "spare", "session_id": spare}
    for payload in (bound_req, second, new_bound):
        assert wave.post("/notes/bound", payload, status=422) == _DENIED
    for payload in (append, stale, append | {"operation_id": "fresh", "expected_rev": 2}):
        assert wave.post(target, payload, status=422) == _DENIED
    for payload in (keep, keep | {"operation_id": "unseen"}):
        assert wave.post("/notes/keep", payload, status=422) == _DENIED
    assert _state(wave) == before


def _bound(wave, source):
    payload = {"operation_id": "bound", "issuer_id": "acme", "text": _TEXT, "mnpi_label": "public"}
    note = wave.post("/notes/bound", payload, status=201)["note"]
    _pin(wave, note["id"], source)
    return payload, note


@pytest.mark.parametrize(
    "phase", ["new", "recover-bad", "recover", "quote", "export", "onward_distribution", "audience"]
)
def test_publish_and_distribution_surfaces(evidence, monkeypatch, phase):
    wave, source = evidence
    path, request = _draft(wave, source)
    mixed = phase in ("export", "onward_distribution")
    if mixed:
        source = _register(wave, replace(source, connector_id="second_library"))
        _pin(wave, _id(path), source)
    assert wave.post(path + "/publish-preview", request)["eligible"]
    assert wave.call("GET", f"/iq{path}/publish-preview?rev=1")["eligible"]
    if phase.startswith("recover"):
        _interrupt(wave, monkeypatch, path, request, window="A")
    published = phase not in ("new", "recover-bad")
    publish = partial(wave.post, path + "/publish", request)
    export = partial(wave.post, path + "/export", _EXPORT)
    deliver = partial(_deliver, wave, path, "link", _other_id(wave))
    if published:
        assert publish()["text"] == _TEXT and publish()["replayed"] and _listed(wave)
        assert not deliver()["replayed"] and deliver()["replayed"]
        assert _get(wave, path + "/deliveries")["deliveries"]
        assert '"quote":true' in export()["html"] and export()["replayed"]
    if mixed or phase == "quote":
        _approve(wave, source, {phase: False})
        _assert_distribution_narrowed(wave, path, phase, export, deliver)
    if phase == "audience":
        _assert_preview_audience(wave, source, path, publish, deliver)
    if mixed or phase == "audience":
        return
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


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("denial", ["suspension", "expiry", "display"])
def test_listings_recheck_connector_rights(evidence, monkeypatch, legacy, denial):
    wave, source = evidence
    path, request = _draft(wave, source)
    wave.post(path + "/publish", request)
    expiry = _future_expiry()
    if denial == "expiry":
        _approve(wave, source, {"retention_expires_at": expiry.isoformat()})
    if legacy:
        # Model a retained FTS edition written before publication operations existed.
        with wave.deps.store.write() as iq:
            iq.execute("DELETE FROM pub_operations WHERE note_id = ?", (_id(path),))

    now = expiry - timedelta(seconds=1)
    clock = partial(read_authority, clock=lambda: now)
    monkeypatch.setattr(notes, "read_authority", clock)
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        readers = (notes.search, memory.institutional_recall)
        for read in readers:
            [hit] = read(iq, host, "marker", actor_id=wave.owner.id)
            assert (hit.idea_id, hit.body) == (_id(path), _TEXT)
        assert _listed(wave)
        if denial == "suspension":
            _change_live(wave, source)
        elif denial == "expiry":
            now = expiry
        else:
            _approve(wave, source, {"display": False})
        for read in readers:
            assert read(iq, host, "marker", actor_id=wave.owner.id) == ()
        assert not _listed(wave)


def test_unrelated_account_cannot_distinguish_retention_expiry(evidence, monkeypatch):
    wave, source = evidence
    path, request = _draft(wave, source)
    wave.post(path + "/publish", request | {"intended_audience": [wave.owner.id]})
    expiry = _future_expiry()
    _approve(wave, source, {"retention_expires_at": expiry.isoformat()})
    before = expiry - timedelta(seconds=1)
    monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: before)
    assert _get(wave, path + "/deliveries") == {"deliveries": []}
    assert _get(wave, path + "/deliveries", token=wave.other, status=404) == _MISSING
    export = partial(wave.post, path + "/export", _EXPORT, token=wave.other, status=404)
    assert export() == _MISSING
    monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: expiry)
    assert _get(wave, path + "/deliveries", token=wave.other, status=404) == _MISSING
    assert export() == _MISSING


def test_delivery_checks_audience_and_operation_before_recipient_rights(evidence):
    wave, source = evidence
    path, request = _draft(wave, source)
    owner = wave.owner.id
    audience = {"scope": "named_accounts", "account_ids": [owner], "issuer_ids": []}
    _approve(wave, source, {}, audience=audience)
    wave.post(path + "/publish", request | {"intended_audience": [owner]})
    _deliver(wave, path, "existing", owner)
    other = _other_id(wave)
    before = _state(wave)
    assert _deliver(wave, path, "fresh", other, status=422) == {
        "error": "recipient_not_in_audience"
    }
    conflict = _deliver(wave, path, "existing", other, status=409)
    assert conflict == {"error": "operation_conflict"}
    assert _state(wave) == before


@pytest.mark.parametrize("replay", [False, True])
def test_export_rechecks_retention_at_expiry(evidence, monkeypatch, replay):
    wave, source = evidence
    path, request = _draft(wave, source)
    wave.post(path + "/publish", request)
    expiry = _future_expiry()
    _approve(wave, source, {"retention_expires_at": expiry.isoformat()})
    now = expiry - timedelta(seconds=1)
    monkeypatch.setattr(routes_notes.iq_routes, "_now", lambda: now)
    if replay:
        assert _TEXT in wave.post(path + "/export", _EXPORT)["html"]
    parse = edition_distribution._export_request

    def cross_expiry(payload, actor_id):
        nonlocal now
        now = expiry
        return parse(payload, actor_id)

    monkeypatch.setattr(edition_distribution, "_export_request", cross_expiry)
    before = _state(wave)
    assert wave.post(path + "/export", _EXPORT, status=422) == _DENIED
    assert now == expiry
    assert _state(wave) == before


def _assert_distribution_narrowed(wave, path, phase, export, deliver):
    before = _state(wave)
    fresh = _EXPORT | {"operation_id": "fresh-export"}
    if phase == "quote":
        assert export(status=409) == {"error": "export_content_conflict"}
        assert _state(wave) == before
        saved = wave.post(path + "/export", fresh)
        link = _deliver(wave, path, "fresh-link", _other_id(wave))["deliveries"][0]
        assert saved["delivery"]["rights"]["quote"] is link["rights"]["quote"] is False
        assert '"quote":false' in saved["html"]
        return
    assert _get(wave, path)["text"] == _TEXT
    if phase == "export":
        denied = {"error": "export_not_permitted"}
        assert export(status=422) == wave.post(path + "/export", fresh, status=422) == denied
    else:
        retry = _deliver(wave, path, "fresh", _other_id(wave), status=422)
        assert deliver(status=422) == retry == {"error": "distribution_not_permitted"}
    assert _state(wave) == before


def _listed(wave):
    with install.connect(wave.accounts / FILE, "ro") as iq, _host(wave) as host:
        return list(_note_editions(iq, host, wave.owner.id))


def _pins(wave):
    with _host(wave) as host:
        sql = "SELECT note_id, observation_version FROM note_connector_pins"
        return set(map(tuple, host.execute(sql)))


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
        return
    replacement = {"title": "Clean", "text": "Clean", "supersedes_id": _id(path)}
    draft = wave.post("/notes", replacement, status=201)
    assert (draft["text"], draft["entries"], draft["supersedes_id"]) == ("Clean", [], None)
    assert _pins(wave) == {(_id(path), source.observation_version)}


def _assert_preview_audience(wave, source, path, replay, deliver):
    other = _other_id(wave)
    prior, publish = _create(wave)
    narrow = {"intended_audience": [wave.owner.id]}
    wave.post(prior + "/publish", publish | narrow)
    draft, _ = _draft(wave, source)
    preview = partial(wave.post, draft + "/publish-preview")
    audience = DEFINITION["audience"] | {"scope": "named_accounts", "account_ids": [wave.owner.id]}
    _approve(wave, source, {}, audience=audience)
    before = _state(wave)
    assert _get(wave, path, token=wave.other, status=404) == _MISSING
    assert preview(publish | narrow)["eligible"]
    assert preview(publish | {"intended_audience": [wave.owner.id, other]}, status=422) == _DENIED
    assert _deliver(wave, path, "new", other, status=422) == _DENIED
    assert deliver(status=422) == replay(status=422) == _DENIED
    assert _state(wave) == before


@pytest.mark.parametrize("right", ["model_processing", "expiry", "expiry-schema"])
def test_draft_rights_narrow_independently(evidence, fail_write, monkeypatch, right):
    wave, source = evidence
    if right.startswith("expiry"):
        legacy = wave.accounts / "legacy-iq.sqlite"
        with install.connect(wave.accounts / FILE) as src, closing(sqlite3.connect(legacy)) as dst:
            src.backup(dst)
        legacy.chmod(0o600)
        with monkeypatch.context() as env, install.connect(legacy) as iq:
            if iq.execute("SELECT 1 FROM sqlite_master WHERE name = 'schema_meta'").fetchone():
                iq.execute("DELETE FROM schema_meta WHERE key = 'connector_host_required'")
                iq.commit()
            env.delenv(AUTHORITY_ENV)
            op = note_assembly.Operation(wave.owner.id, "legacy", _EXPIRY)
            start = partial(note_assembly.start_bound_note, iq, op, note_assembly.BoundNote(0))
            replayed, receipt = start()
            assert not replayed and start() == (True, receipt | {"replayed": True})
    bound, note = _bound(wave, source)
    if right.startswith("expiry"):
        if right == "expiry-schema":
            with wave.deps.store.write() as iq:
                key = "connector_host_required"
                iq.execute(
                    "CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT)"
                )
                iq.execute(
                    "INSERT OR REPLACE INTO schema_meta SELECT key, value FROM meta WHERE key = ?",
                    (key,),
                )
                iq.execute("DELETE FROM meta WHERE key = ?", (key,))
        sid = _continue(wave, note["session_id"])
        keep = _answer(wave, sid=sid) | {"operation_id": "keep"}
        _approve(wave, source, {"retention_expires_at": _EXPIRY.isoformat()})
        child = bound | {"operation_id": "child", "session_id": sid}
        fail_write(note_assembly, "/notes/bound", child, service="start_bound_note")
        fail_write(note_assembly, "/notes/keep", keep, service="keep_answer")
        return
    _approve(wave, source, {right: False})
    assert _get(wave, f"/notes/{note['id']}")["text"] == _TEXT


@pytest.mark.parametrize("replay", [False, True])
def test_document_pin_and_review_routes(evidence, replay, fail_write):
    wave, source = evidence
    _, alias, replacement = _register_pair(wave)
    path, request = _draft(wave, source)
    doc_path = path + "/doc-pins"
    pin = {"doc_id": alias["doc_id"], "role": "current_basis", "operation_id": "pin"}
    pin["expected_rev"] = 1
    saved = wave.post(doc_path, pin)
    assert wave.post(doc_path, pin)["replayed"]
    assert _get(wave, doc_path)["pins"][0]["docId"] == alias["doc_id"]
    wave.post(path + "/publish", request | {"rev": saved["rev"]})
    wave.post("/doc-replacements", replacement)
    [event] = _get(wave, path + "/reviews")["openItems"]
    assert _get(wave, "/review-queue")["items"][0]["eventId"] == event["eventId"]
    action = {"operation_id": "close", "disposition": "no_change", "reason": "Confirmed."}
    action["expected_event_rev"] = event["eventRev"]
    disposition = f"{path}/reviews/{quote(event['eventId'], safe='')}/disposition"
    if replay:
        assert wave.post(disposition, action)["event"]["status"] == "no_change"
        assert wave.post(disposition, action)["replayed"]
        _approve(wave, source, {"retention_expires_at": _EXPIRY.isoformat()})
        fail_write(doc_versions, doc_path, pin, service="pin_note_document")
    clock = (lambda: _EXPIRY) if replay else None
    _change_live(wave, source, rev=6 if replay else 3, clock=clock)
    before = _state(wave)
    for url in (doc_path, path + "/reviews"):
        assert _get(wave, url, status=404) == _MISSING
    queue = {"items": [], "openCount": 0, "total": 0, "feedsAllowlistEmpty": True}
    assert _get(wave, "/review-queue") == queue
    assert wave.post(doc_path, pin, status=422) == _DENIED
    assert wave.post(disposition, action, status=404) == _MISSING
    assert _state(wave) == before


def test_first_notes_access_after_ae8_restore(evidence, tmp_path, monkeypatch):
    wave, source = evidence
    _register_pair(wave)  # Creates the library database included in AE-8.
    signal_store.open_db(wave.root).close()
    path, _ = _draft(wave, source)
    edition, publish = _draft(wave, source)
    wave.post(edition + "/publish", publish)
    assert _TEXT in wave.post(edition + "/export", _EXPORT)["html"]
    _backup_wave(wave, tmp_path)
    authority = json.loads(wave.authority.read_text(encoding="utf-8"))
    authority["restore_generation"] += 1
    authority["suspended_connectors"] = [source.connector_id]
    wave.authority.write_text(json.dumps(authority), encoding="utf-8")
    _restore_wave(wave, tmp_path, monkeypatch)
    before = _state(wave)
    assert _get(wave, path, status=404) == _MISSING
    assert wave.call("PATCH", "/iq" + path, {"rev": 1, "title": "Denied"}, status=422) == _DENIED
    assert wave.post(edition + "/export", _EXPORT, status=404) == _MISSING
    assert _state(wave) == before


def test_keep_from_unpinned_note_leaves_host_transaction_closed(evidence):
    wave, _ = evidence
    note_path, _ = _create(wave)
    keep = _answer(wave)
    sid = keep["source_session_id"]
    with wave.deps.store.write() as db:
        db.execute("UPDATE sessions SET idea_id=? WHERE id=?", (_id(note_path), sid))
    op = note_assembly.Operation(wave.owner.id, "keep-unpinned", _EXPIRY)
    req = note_assembly.KeepAnswer(
        source_session_id=sid, source_message_id=keep["source_message_id"]
    )
    with install.connect(wave.accounts / FILE) as iq, _host(wave) as host:
        assert not host.in_transaction
        replayed, receipt = note_assembly.keep_answer(iq, host, op, req)
        assert not replayed and receipt["note"]["id"] != _id(note_path)
        assert not host.in_transaction


def test_keep_new_replay_recalculates_clock_after_target_host_lock(evidence):
    wave, source = evidence
    keep = _answer(wave) | {"operation_id": "keep-replay-clock"}
    created = wave.post("/notes/keep", keep, status=201)
    note_id = created["note"]["id"]
    _pin(wave, note_id, source)
    expiry = _future_expiry()
    before_lock = expiry - timedelta(seconds=5)
    _approve(wave, source, {"retention_expires_at": expiry.isoformat()})
    op = note_assembly.Operation(wave.owner.id, "keep-replay-clock", before_lock)
    req = note_assembly.KeepAnswer(
        source_session_id=keep["source_session_id"],
        source_message_id=keep["source_message_id"],
    )
    with install.connect(wave.accounts / FILE) as iq, _host(wave) as host:
        assert note_assembly.keep_answer(iq, host, op, req, clock=lambda: before_lock)[0]

        # Retention expires when the host write transaction is acquired.
        def clock():
            return expiry if host.in_transaction else before_lock

        with pytest.raises(doc_versions.Refused) as err:
            note_assembly.keep_answer(iq, host, op, req, clock=clock)
    assert (err.value.status, err.value.body["error"]) == (422, "retention_not_permitted")
