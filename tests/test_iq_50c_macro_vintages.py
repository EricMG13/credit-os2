"""Frozen EX-50C-01 through EX-50C-05 using synthetic releases and offline fixtures."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import localcontext
from functools import partial

import pytest
import test_iq_10d_store as legacy
import test_iq_40d_routes as note_routes
import test_iq_50a_chat_consumers as chat_cases
import test_iq_50a_notes_consumers as note_cases
from test_iq_10b_e2e_controls import Wave
from test_iq_40a_publication_authority import _create, _host
from test_iq_50a_observations import AUTH, NOW, SAMPLE
from test_iq_50a_registry_rights import DEFINITION, FIELD, _change, _checks

from deploy_workflow.accounts import sessions
from deploy_workflow.accounts.store import open_db, write_transaction
from deploy_workflow.iq import connectors, note_assembly, notes, store, thesis
from deploy_workflow.iq.connector_observations import resolve_observation
from deploy_workflow.iq.connectors import ConnectorRefused
from deploy_workflow.iq.macro_vintages import (
    MacroAsOf,
    MacroConnectorField,
    MacroSeries,
    MacroVintageError,
    compare_macro_points,
    ingest_macro_csv,
    init_macro_store,
    query_macro_as_of,
    record_macro_observation,
)
from deploy_workflow.signal.market import PERCENT
from deploy_workflow.storage_core.external_authority import AUTHORITY_ENV
from react_frontend import iq as iq_routes

pytest_plugins = ["test_iq_10b_e2e_controls"]

live = note_routes.live
fail_write = note_cases.fail_write
legacy_stores = legacy.stores
chat_service = chat_cases.iq_service
chat_base = chat_cases.pinned_chat

# EX-50C-05 reuses the frozen 50A comparisons with the macro fixtures defined below.
test_note_assembly = note_cases.test_draft_and_assembly_surfaces
test_note_publishing = note_cases.test_publish_and_distribution_surfaces
test_note_withdrawal = note_cases.test_withdrawal_preserves_governance_only
test_note_monitor = note_cases.test_document_pin_and_review_routes
test_chat_suspend = chat_cases.test_same_routes_with_and_without_display
test_chat_audited_read = (
    chat_cases.test_audited_read_uses_the_requesting_admin_and_list_omits_the_session
)
test_chat_long_poll = chat_cases.test_second_long_poll_read_rechecks_rights
test_chat_binding = chat_cases.test_binding_and_upload_recheck_before_any_file_byte
test_chat_starters = chat_cases.test_starter_activation_and_safe_discard
test_chat_queue = chat_cases.test_queue_writes_and_safe_cancel
test_chat_worker = chat_cases.test_processing_narrowing_applies_to_continuations_replay_and_worker
test_chat_stop = chat_cases.test_stop_still_cancels_the_pending_turn
test_chat_export = chat_cases.test_chat_replay_and_comparison_export_recheck_their_own_rights
test_chat_restored = chat_cases.test_reopened_store_blocks_reads_and_dispatch
test_chat_drafts = chat_cases.test_v2_run_drafts_create_open_replay_attach_and_list
test_chat_chains = chat_cases.test_v2_manual_and_auto_chain_admission

SERIES = MacroSeries("fred", "DGS10", PERCENT)
DAY = date(2025, 12, 31)
FIRST = "2026-01-30T13:30:00Z"
SECOND = "2026-02-27T13:30:00Z"
RECEIVED_FIRST = datetime.fromisoformat("2026-01-30T13:35:00Z")
RECEIVED_SECOND = datetime.fromisoformat("2026-02-27T14:00:00Z")
SOURCE = "synthetic:release-control"
MARKER = "Synthetic DGS10 release 2026-01-30 at 1330 UTC 2.40 percent"
HEADER = "observation_date,release_vintage_utc,value_text\n"
CONNECTOR = MacroConnectorField(
    "macro_control", 1, "fred:DGS10", "acme", "Synthetic Treasury yield"
)
MACRO_FIELD = FIELD | {
    "field_id": CONNECTOR.field_id,
    "unit": PERCENT,
    "currency": None,
    "definition": CONNECTOR.definition,
}
MACRO_POLICY = DEFINITION | {"cutoff_policy": "release_vintage_inclusive", "fields": [MACRO_FIELD]}


@pytest.fixture
def vintage_db():
    with closing(sqlite3.connect(":memory:")) as db:
        init_macro_store(db)
        yield db


def _ingest(db, release=FIRST, value="2.40", *, ingested=RECEIVED_FIRST):
    row = f"{DAY},{release},{value}\n"
    return ingest_macro_csv(db, SERIES, HEADER + row, ingested_at=ingested, source_ref=SOURCE)


def _query(db, cutoff=RECEIVED_FIRST):
    return query_macro_as_of(db, SERIES, DAY, cutoff=cutoff)


def test_ex_50c_01_exact_changes_use_each_series_observed_dates(vintage_db):
    series = (MacroSeries("fred", "HY", PERCENT), MacroSeries("fred", "TEN", PERCENT))
    csvs = (
        "observation_date,HY\n2026-11-20,3.08\n2026-11-23,.\n2026-11-24,3.12\n",
        "observation_date,TEN\n2026-11-20,4.335\n2026-11-23,4.30\n",
    )
    snapshots = [
        ingest_macro_csv(vintage_db, item, body, ingested_at=NOW, source_ref=SOURCE)
        for item, body in zip(series, csvs, strict=True)
    ]
    hy, ten = snapshots
    assert hy.points[1].day == date(2026, 11, 23) and hy.points[1].value_text is None
    with localcontext() as ctx:
        ctx.prec = 1
        hy_before, hy_after, hy_change = compare_macro_points(hy.series, hy.points)
        ten_before, ten_after, ten_change = compare_macro_points(ten.series, ten.points)
    assert (hy_before.day, hy_after.day, hy_change) == (
        date(2026, 11, 20),
        date(2026, 11, 24),
        "+4 bp",
    )
    assert (ten_before.day, ten_after.day, ten_change) == (
        date(2026, 11, 20),
        date(2026, 11, 23),
        "-3.5 bp",
    )
    assert (ten_before.value_text, ten_after.value_text) == ("4.335", "4.30")


@pytest.mark.parametrize(
    "body", [f"{HEADER}{DAY},,2.40\n", f"DATE,DGS10\n{DAY},2.40\n", f"Date,dgs10\n{DAY},2.40\n"]
)
def test_ex_50c_02_current_snapshot_cannot_be_staged_for_a_draft(vintage_db, live, body):
    """[SYNTHETIC-UNIT] Current CSV and [CONTROLLED-OFFLINE-FIXTURE] draft staging."""
    snapshot = ingest_macro_csv(vintage_db, SERIES, body, ingested_at=NOW, source_ref=SOURCE)
    before = tuple(vintage_db.iterdump())
    result = query_macro_as_of(vintage_db, SERIES, DAY, cutoff=NOW, current_snapshot=snapshot)
    assert result.status == "vintage_unavailable" and result.historical is None
    assert result.current_snapshot is snapshot
    assert snapshot.label == "Current snapshot (release vintage unavailable)"
    assert snapshot.points[0].value_text == "2.40"
    assert vintage_db.execute("SELECT COUNT(*) FROM macro_vintages").fetchone() == (0,)
    assert tuple(vintage_db.iterdump()) == before
    with _host(live) as host:
        _approve(host, live.owner)
        before = tuple(host.iterdump())
        with pytest.raises(connectors.ConnectorRefused, match="vintage_unavailable"):
            record_macro_observation(host, result, actor=live.owner, field=CONNECTOR, now=NOW)
        assert tuple(host.iterdump()) == before


@pytest.mark.parametrize(
    ("cutoff", "known", "available", "lagged"),
    [
        ("2026-02-27T13:29:59Z", None, None, False),
        ("2026-02-27T13:29:59Z", "2.40", "2.40", False),
        ("2026-02-27T13:30:00Z", "2.65", "2.40", True),
        ("2026-02-27T14:00:00Z", "2.65", "2.65", False),
    ],
)
def test_ex_50c_03_release_and_ingestion_cutoffs(vintage_db, cutoff, known, available, lagged):
    if known is not None:
        _ingest(vintage_db)
    _ingest(vintage_db, SECOND, "2.65", ingested=RECEIVED_SECOND)
    result = _query(vintage_db, datetime.fromisoformat(cutoff))
    assert result.status == ("vintage_unavailable" if known is None else "ok")
    assert result.current_snapshot is None
    history = result.historical
    assert history.released_by_then is history.known_then
    released, ingested = history.known_then, history.available_in_workspace_then
    assert (released.point.value_text if released else None) == known
    assert (ingested.point.value_text if ingested else None) == available
    assert history.latest.point.value_text == "2.65" and history.ingestion_lag is lagged
    assert history.latest.release_vintage_utc == datetime.fromisoformat(SECOND)


def test_ex_50c_03_date_only_release_refuses_intraday(vintage_db):
    _ingest(vintage_db, "2026-01-30")
    result = _query(vintage_db)
    assert result.status == "intraday_precision_unavailable" and result.historical is None
    history = _query(vintage_db, date(2026, 1, 30)).historical
    assert history.known_then.precision_kind == "date_only"
    assert history.known_then.release_vintage_utc == date(2026, 1, 30)
    assert history.known_then.point.value_text == "2.40"


def test_date_only_release_does_not_block_a_selected_timestamped_revision(
    vintage_db: sqlite3.Connection,
) -> None:
    _ingest(vintage_db, "2026-01-30")
    _ingest(vintage_db, SECOND, "2.65", ingested=RECEIVED_SECOND)
    assert _query(vintage_db, RECEIVED_FIRST).status == "intraday_precision_unavailable"
    lagged = _query(vintage_db, datetime.fromisoformat(SECOND))
    assert lagged.status == "ok" and lagged.historical is not None
    available = lagged.historical.available_in_workspace_then
    assert available is not None and available.point.value_text == "2.40"
    result = _query(vintage_db, RECEIVED_SECOND)
    assert result.status == "ok" and result.historical is not None
    history = result.historical
    known = history.known_then
    assert known is not None and known.point.value_text == "2.65"
    assert known == history.available_in_workspace_then == history.latest


@pytest.mark.parametrize(
    ("column", "extra"),
    [(" DATE ", "2020-01-01"), ("dgs10", "9.99")],
)
def test_competing_csv_columns_are_rejected_before_ingest(
    vintage_db: sqlite3.Connection, column: str, extra: str
) -> None:
    body = f"{HEADER.rstrip()},{column}\n{DAY},{FIRST},2.40,{extra}\n"
    with pytest.raises(MacroVintageError, match="^invalid_csv_header$"):
        ingest_macro_csv(
            vintage_db,
            SERIES,
            body,
            ingested_at=RECEIVED_FIRST,
            source_ref=SOURCE,
        )
    assert vintage_db.execute("SELECT COUNT(*) FROM macro_vintages").fetchone() == (0,)


def test_unit_mismatch_refuses_ingest_and_query(vintage_db: sqlite3.Connection) -> None:
    _ingest(vintage_db)
    wrong_unit = replace(SERIES, unit="bp")
    before = tuple(vintage_db.iterdump())
    body = f"{HEADER}2026-01-01,{SECOND},265\n"
    with pytest.raises(MacroVintageError, match="^series_unit_mismatch$"):
        ingest_macro_csv(
            vintage_db,
            wrong_unit,
            body,
            ingested_at=RECEIVED_SECOND,
            source_ref=SOURCE,
        )
    assert tuple(vintage_db.iterdump()) == before
    for day in (DAY, date(2026, 1, 1)):
        with pytest.raises(MacroVintageError, match="^series_unit_mismatch$"):
            query_macro_as_of(vintage_db, wrong_unit, day, cutoff=RECEIVED_SECOND)
    assert _query(vintage_db).historical.latest.series == SERIES


def test_ex_50c_03_retries_keep_first_ingestion_and_conflicts_roll_back(vintage_db):
    _ingest(vintage_db)
    first = _query(vintage_db).historical.latest
    _ingest(vintage_db, ingested=RECEIVED_SECOND)
    assert _query(vintage_db).historical.latest == first
    candidate = replace(first, ingestion_time_utc=RECEIVED_SECOND)
    assert candidate.observation_version == first.observation_version
    corrected = replace(first, point=replace(first.point, value_text="2.41"))
    assert corrected.observation_version != first.observation_version
    before = tuple(vintage_db.iterdump())
    body = HEADER + f"{DAY},{SECOND},2.65\n{DAY},{FIRST},2.41\n"
    with pytest.raises(MacroVintageError, match="conflicting_release_vintage"):
        ingest_macro_csv(vintage_db, SERIES, body, ingested_at=RECEIVED_SECOND, source_ref=SOURCE)
    assert tuple(vintage_db.iterdump()) == before


def _approve(host, admin, *, initial=0, policy=MACRO_POLICY, **version_policy):
    update = partial(_change, host, admin, connector_id=CONNECTOR.connector_id)
    definition = policy | version_policy
    update(connectors.register_connector, initial, definition=definition)
    update(connectors.validate_connector, initial + 1, checks=_checks(admin.id))
    update(connectors.approve_connector, initial + 2)


@pytest.fixture
def archived_release(vintage_db):
    _ingest(vintage_db)
    return _query(vintage_db)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("source_class", "signal_vendor"),
        ("unit", "bp"),
        ("scale", "100"),
        ("currency", "USD"),
        ("value_kind", "text"),
    ],
)
def test_staging_refuses_incompatible_registered_descriptor(
    live: Wave, archived_release: MacroAsOf, key: str, value: str
) -> None:
    if key == "source_class":
        policy = MACRO_POLICY | {key: value}
    else:
        policy = MACRO_POLICY | {"fields": [MACRO_FIELD | {key: value}]}
    with _host(live) as host:
        _approve(host, live.owner, policy=policy)
        before = tuple(host.iterdump())
        with pytest.raises(ConnectorRefused, match="^incompatible_macro_field$"):
            record_macro_observation(
                host, archived_release, actor=live.owner, field=CONNECTOR, now=NOW
            )
        assert tuple(host.iterdump()) == before


def test_staging_gets_definition_from_registered_descriptor(
    live: Wave, archived_release: MacroAsOf
) -> None:
    with _host(live) as host:
        _approve(host, live.owner)
        field = replace(CONNECTOR, definition="Caller-supplied definition")
        staged = record_macro_observation(
            host, archived_release, actor=live.owner, field=field, now=NOW
        )
        assert staged.definition == "Synthetic Treasury yield"
        assert staged.source_locator == f"fred:DGS10 | {SOURCE}"
        missing = replace(field, descriptor_version=2)
        with pytest.raises(ConnectorRefused, match="^incompatible_macro_field$"):
            record_macro_observation(
                host, archived_release, actor=live.owner, field=missing, now=NOW
            )


def test_staging_refuses_another_series_with_the_same_unit(live, vintage_db) -> None:
    spread = MacroSeries("fred", "BAMLH0A0HYM2", PERCENT)
    body = HEADER + f"{DAY},{FIRST},2.40\n"
    ingest_macro_csv(vintage_db, spread, body, ingested_at=RECEIVED_FIRST, source_ref=SOURCE)
    result = query_macro_as_of(vintage_db, spread, DAY, cutoff=RECEIVED_FIRST)
    assert result.status == "ok"
    with _host(live) as host:
        _approve(host, live.owner)
        before = tuple(host.iterdump())
        with pytest.raises(ConnectorRefused, match="^incompatible_macro_field$"):
            record_macro_observation(host, result, actor=live.owner, field=CONNECTOR, now=NOW)
        assert tuple(host.iterdump()) == before


@pytest.mark.parametrize(
    ("release", "expected_instant", "status"),
    (
        (date(2026, 1, 30), datetime(2026, 1, 30, 23, 59, 59, 999999, tzinfo=UTC), "stale"),
        (NOW.date(), NOW, "fresh"),
    ),
)
def test_date_only_release_freshness(live, vintage_db, release, expected_instant, status) -> None:
    _ingest(vintage_db, release.isoformat(), ingested=NOW)
    cutoff = NOW.date() if release == NOW.date() else NOW
    result = _query(vintage_db, cutoff=cutoff)
    with _host(live) as host:
        _approve(host, live.owner)
        saved = record_macro_observation(host, result, actor=live.owner, field=CONNECTOR, now=NOW)
        resolved = resolve_observation(
            host,
            actor=live.owner,
            connector_id=CONNECTOR.connector_id,
            observation_id=saved.observation_id,
            authority=AUTH,
            requested_use="display",
            now=NOW,
        )
    assert resolved.publication_time == resolved.release_vintage == expected_instant
    assert (resolved.status, resolved.ingestion_time, resolved.value_text) == (status, NOW, "2.40")


@pytest.fixture
def evidence(live, monkeypatch, archived_release):
    """EX-50C-05 [CONTROLLED-OFFLINE-FIXTURE] Run the Notes matrix with the macro pin."""
    note_cases._enable(live)
    monkeypatch.setattr(note_cases, "_DEFINITION", MACRO_POLICY)
    monkeypatch.setattr(note_cases, "_TEXT", MARKER)
    with _host(live) as host:
        _approve(host, live.owner)
        saved = record_macro_observation(
            host, archived_release, actor=live.owner, field=CONNECTOR, now=NOW
        )
    return live, saved


def test_same_macro_release_resolves_for_both_issuers(evidence, archived_release):
    wave, first = evidence
    actor, field = wave.owner, replace(CONNECTOR, issuer_id="other")
    scope = {"actor": actor, "authority": AUTH, "now": NOW, "requested_use": "display"}
    with _host(wave) as host:
        second = record_macro_observation(host, archived_release, actor=actor, field=field, now=NOW)
        for saved, issuer in ((first, "acme"), (second, "other")):
            link = {
                "observation_id": saved.observation_id,
                "expected_version": saved.observation_version,
            }
            resolved = resolve_observation(host, connector_id=field.connector_id, **scope, **link)
            assert (resolved.issuer_id, resolved.value_text) == (issuer, "2.40")
    assert first.observation_id != second.observation_id


@pytest.mark.parametrize("configured", [True, False])
def test_legacy_bound_replay_before_host_setup(legacy_stores, monkeypatch, configured):
    iq, _, authority = legacy_stores
    monkeypatch.setenv(AUTHORITY_ENV, str(authority) if configured else "")
    op = note_assembly.Operation(legacy.AUTHOR, "legacy", NOW)
    start = partial(note_assembly.start_bound_note, iq, op, note_assembly.BoundNote(0))
    replayed, receipt = start()
    assert not replayed and start() == (True, receipt | {"replayed": True})


@pytest.mark.parametrize("right", ["model_processing", "expiry", "expiry-schema"])
def test_note_rights(evidence, fail_write, monkeypatch, right):
    if right == "model_processing":
        note_cases.test_draft_rights_narrow_independently(evidence, fail_write, monkeypatch, right)
        return
    wave, source = evidence
    bound, note = note_cases._bound(wave, source)
    # Chat startup marks schema_meta and the bound write marks meta. Exercise each alone.
    with wave.deps.store.write() as iq:
        key = "connector_host_required"
        iq.execute("""CREATE TABLE IF NOT EXISTS schema_meta (
                       key TEXT PRIMARY KEY, value TEXT)""")
        if right == "expiry-schema":
            iq.execute(
                """INSERT OR REPLACE INTO schema_meta
                   SELECT key, value FROM meta WHERE key = ?""",
                (key,),
            )
            iq.execute("DELETE FROM meta WHERE key = ?", (key,))
            schema_marker = "SELECT 1 FROM schema_meta WHERE key = ?"
            assert iq.execute(schema_marker, (key,)).fetchone()
        else:
            iq.execute("DELETE FROM schema_meta WHERE key = ?", (key,))
            assert iq.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    sid = note_cases._continue(wave, note["session_id"])
    keep = note_cases._answer(wave, sid=sid) | {"operation_id": "keep"}
    note_cases._approve(wave, source, {"retention_expires_at": NOW.isoformat()})
    child = bound | {"operation_id": "child", "session_id": sid}
    fail_write(note_assembly, "/notes/bound", child, service="start_bound_note")
    fail_write(note_assembly, "/notes/keep", keep, service="keep_answer")


@pytest.fixture
def iq_service(chat_service):
    def start(**options):
        case = chat_service(**options)
        _, token = case.sessions["admin"]
        with closing(open_db(case.folder, create=False)) as accounts:
            owner = sessions.session_account(accounts, token, now=datetime.now(UTC))
        assert owner is not None and owner.profile_type == "admin"
        case.sessions["admin"] = owner, token
        return case

    return start


def _chat_draft(iq, actor):
    with write_transaction(iq):
        key = "id:" + SAMPLE.issuer_id
        topic = store._topic_for(iq, key, "issuer") or store._make_topic(iq, key)
        topics = (topic.id,)
        idea = thesis.create_idea(iq, owner_id=actor.id, title=MARKER, topic_ids=topics, now=NOW)
    return notes.create(iq, idea.id, actor_id=actor.id, now=NOW, mnpi_label="private").idea_id


@pytest.fixture
def pinned_chat(request, monkeypatch, archived_release):
    """EX-50C-05 [CONTROLLED-OFFLINE-FIXTURE] Run the Chat matrix with the macro pin."""
    field = replace(CONNECTOR, issuer_id=SAMPLE.issuer_id)

    def record(host, *, actor, observation, now):
        assert observation.connector_id == field.connector_id
        return record_macro_observation(host, archived_release, actor=actor, field=field, now=now)

    sample = replace(SAMPLE, connector_id=CONNECTOR.connector_id, field_id=CONNECTOR.field_id)
    monkeypatch.setattr(chat_cases, "SAMPLE", sample)
    monkeypatch.setattr(chat_cases, "MARKER", MARKER)
    monkeypatch.setattr(chat_cases, "_approve", _approve)
    monkeypatch.setattr(chat_cases, "_draft", _chat_draft)
    monkeypatch.setattr(chat_cases, "record_observation", record)
    return request.getfixturevalue("chat_base")


def _note_wire_body(wave, path, monkeypatch):
    handler_class = wave.server.RequestHandlerClass
    send_reply = handler_class.send_reply
    outgoing = bytearray()

    def capture_reply(handler, reply):
        sendall = handler.request.sendall

        def capture_bytes(data):
            outgoing.extend(data)
            sendall(data)

        handler.request.sendall = capture_bytes
        send_reply(handler, reply)

    with monkeypatch.context() as scoped:
        scoped.setattr(handler_class, "send_reply", capture_reply)
        payload = wave.call("GET", "/iq" + path)
    return payload, bytes(outgoing).partition(b"\r\n\r\n")[2]


def test_ex_50c_04_refresh_preserves_a_private_draft(evidence, vintage_db, monkeypatch):
    """[CONTROLLED-OFFLINE-FIXTURE] Both releases are synthetic."""
    wave, first = evidence
    path, _ = _create(wave, issuer_id="acme", text=MARKER, mnpi_label="private")
    note_cases._pin(wave, note_cases._id(path), first)
    payload, original = _note_wire_body(wave, path, monkeypatch)
    assert payload["text"] == MARKER and MARKER.encode() in original
    _ingest(vintage_db, SECOND, "2.65", ingested=RECEIVED_SECOND)
    with _host(wave) as host:
        second = record_macro_observation(
            host, _query(vintage_db, RECEIVED_SECOND), actor=wave.owner, field=CONNECTOR, now=NOW
        )
    assert first.value_text == "2.40" and second.value_text == "2.65"
    assert first.release_vintage == datetime.fromisoformat(FIRST)
    assert second.release_vintage == datetime.fromisoformat(SECOND)
    assert second.observation_version != first.observation_version
    assert _note_wire_body(wave, path, monkeypatch) == (payload, original)
    assert note_cases._pins(wave) == {(note_cases._id(path), first.observation_version)}


def test_ex_50c_05_copied_draft_and_export_respect_retention_expiry(evidence, monkeypatch):
    """[CONTROLLED-OFFLINE-FIXTURE] A revision copies the exact pin and uses live rights."""
    wave, first = evidence
    now = datetime.now(UTC)
    expiry = now + timedelta(minutes=1)
    monkeypatch.setattr(iq_routes, "_now", lambda: now)
    path, publish = note_cases._draft(wave, first)
    wave.post(path + "/publish", publish)
    copy = {"supersedes_id": note_cases._id(path), "title": "Revision", "text": MARKER}
    draft = wave.post("/notes", copy, status=201)
    draft_path = f"/notes/{draft['id']}"
    patch = partial(wave.call, "PATCH", "/iq" + draft_path)
    export = partial(wave.post, path + "/export", note_cases._EXPORT)
    assert patch({"rev": draft["rev"], "text": MARKER})["text"] == MARKER
    assert MARKER in export()["html"]
    assert note_cases._pins(wave) == {
        (note_cases._id(path), first.observation_version),
        (draft["id"], first.observation_version),
    }
    note_cases._approve(wave, first, {"retention_expires_at": expiry.isoformat()})
    assert wave.call("GET", "/iq" + draft_path)["text"] == MARKER
    now = expiry
    before = note_cases._state(wave)
    assert wave.call("GET", "/iq" + draft_path, status=404) == {"error": "not_found"}
    assert export(status=422) == note_cases._DENIED
    assert patch({"rev": draft["rev"], "text": MARKER}, status=422) == note_cases._DENIED
    assert note_cases._state(wave) == before
    note_cases._change_live(wave, first, rev=6)
    before = note_cases._state(wave)
    assert export(status=404) == {"error": "not_found"}
    assert note_cases._state(wave) == before


def test_ex_50c_05_chat_expiry_blocks_new_turn_replay_and_continue(pinned_chat):
    """[CONTROLLED-OFFLINE-FIXTURE] Exact retention cutoff on a linked conversation."""
    case, clock, store, _, _, sid = pinned_chat
    path = f"/sessions/{sid}"
    request = partial(chat_cases._request, case)
    original, sent = chat_cases._turn(case, sid)
    assert request("POST", path + "/messages", original, status=202) == sent
    shown = request("GET", path)
    assert MARKER in str(shown)
    request("POST", path + "/continue", {"rev": shown["rev"]}, status=202)
    assert chat_cases._wait_complete(case, sid)["messages"][-1]["state"] == "complete"
    rev = request("GET", path)["rev"]
    clock.now = NOW
    before, dispatched = chat_cases._snapshot(store), list(case.arrivals)
    assert request("GET", path, status=404) == chat_cases.MISSING
    for leaf, body in (
        ("messages", original),
        ("messages", {"rev": rev, "text": "New prompt"}),
        ("continue", {"rev": rev}),
    ):
        refused = request("POST", f"{path}/{leaf}", body, status=422)
        assert refused["error"] == "retention_not_permitted" and MARKER not in str(refused)
    assert chat_cases._snapshot(store) == before and case.arrivals == dispatched
