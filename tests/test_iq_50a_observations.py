"""Connector observation contracts over real host_private and IQ stores."""

import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from p7_storage_fixtures import make_current_stores as _make_nine
from test_ae8_storage_isolation_backup_answer_key import _zones
from test_coverage_service import _publication
from test_iq_50a_registry_rights import DEFINITION, FIELD, _change, _checks
from test_iq_50a_schema_migration import _write_authority

from deploy_workflow.accounts import entitlements, invites, store
from deploy_workflow.iq import (
    chat,
    chat_store,
    doc_versions,
    holds,
    install,
    note_assembly,
    notes,
    notes_schema,
    thesis,
    workbench_schema,
)
from deploy_workflow.iq import connector_observations as observations
from deploy_workflow.iq import connectors as registry
from deploy_workflow.iq import store as iq_store
from deploy_workflow.storage_core import external_authority
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    read_authority,
)
from deploy_workflow.storage_core.host_private import open_host_private
from deploy_workflow.storage_core.publications import DealEntitlementDto
from react_frontend import coverage
from tools.backup_stores import backup, restore

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
TIMES = tuple(NOW - timedelta(minutes=minutes) for minutes in (40, 30, 20, 10))
AUTH = Authority("original", 7, NOW, frozenset())
ALL = registry.ConnectorRights(True, True, True, True, True, True)
DENIED = registry.ConnectorRights()
POLICY = asdict(ALL)
SAMPLE = observations.ConnectorObservation(
    connector_id="internal_library",
    descriptor_version=1,
    observation_id="net-leverage",
    field_id="net-leverage",
    issuer_id="issuer",
    raw_issuer="Issuer plc",
    perimeter="consolidated",
    period="FY2025",
    source_locator="library:issuer/net-leverage",
    value_text="4.25",
    display_text="4.3x",
    unit="x",
    scale="1",
    currency="USD",
    definition="Net debt / EBITDA",
    limitations="As reported",
    observation_time=TIMES[0],
    publication_time=TIMES[1],
    release_vintage=TIMES[2],
    ingestion_time=TIMES[3],
)
OBSERVATION_REF = {"connector_id": SAMPLE.connector_id, "observation_id": SAMPLE.observation_id}
SPREAD_FIELD = {"field_id": "spread", "unit": "bp", "definition": "Spread"}
SPREAD = replace(
    SAMPLE,
    observation_id="spread",
    value_text="385",
    display_text=None,
    **SPREAD_FIELD,
)


def _accounts(folder):
    with closing(store.open_db(folder)) as accounts:
        admin = store.ensure_local_admin(accounts, "Connector Admin", now=NOW)
        analyst, _ = invites.create_account(
            accounts, name="Analyst", email="analyst@example.test", profile_type="analyst", now=NOW
        )
    return admin, analyst


@pytest.fixture
def stores(tmp_path):
    folder = tmp_path / "accounts"
    admin, analyst = _accounts(folder)
    iq_store.Store(folder)
    for family in (chat_store.CHAT, thesis.FAMILY, notes_schema.FAMILY, workbench_schema.FAMILY):
        install.ensure(folder, family)
    with (
        install.connect(folder / iq_store.FILE) as iq,
        closing(open_host_private(tmp_path / "host")) as host,
    ):
        yield iq, host, admin, analyst


def _approve(host, admin, **options):
    change = partial(_change, host, admin, connector_id=SAMPLE.connector_id)
    initial, issuer = options.get("initial", 0), options.get("issuer", SAMPLE.issuer_id)
    metadata = {
        "field_id": SAMPLE.field_id,
        "unit": SAMPLE.unit,
        "definition": SAMPLE.definition,
    }
    field = FIELD | metadata | options.get("field", {})
    scope = options.get("scope", "all_analysts")
    rights = options.get("rights", POLICY)
    definition = DEFINITION | {
        "version": options.get("version", 1),
        "source_class": "internal_documents",
        "max_age_seconds": options.get("max_age_seconds", 3600),
        "rights": rights,
        "cutoff_policy": options.get("cutoff_policy", "as_of_date"),
        "fields": [field],
        "audience": {"scope": scope, "account_ids": [], "issuer_ids": [issuer]},
    }
    change(registry.register_connector, initial, definition=definition)
    if before_validate := options.get("before_validate"):
        before_validate()
    checks = tuple(check | {"issuer_id": issuer} for check in _checks(admin.id))
    clock = (lambda: NOW) if "retention_expires_at" in rights else None
    change(registry.validate_connector, initial + 1, checks=checks, clock=clock)
    change(registry.approve_connector, initial + 2, clock=clock)


def _draft(iq, actor):
    with store.write_transaction(iq):
        key = "id:" + SAMPLE.issuer_id
        topic = iq_store._topic_for(iq, key, "issuer") or iq_store._make_topic(iq, key)
        topics = (topic.id,)
        idea = thesis.create_idea(iq, owner_id=actor.id, title="Draft", topic_ids=topics, now=NOW)
    return notes.create(iq, idea.id, actor_id=actor.id, now=NOW, mnpi_label="private").idea_id


def _bound(iq, actor):
    op = note_assembly.Operation(actor.id, "bind-draft", NOW)
    _, receipt = note_assembly.start_bound_note(iq, op, note_assembly.BoundNote(0))
    return receipt["note"]["id"], receipt["note"]["session_id"]


def _scope(analyst):
    return {"actor": analyst, "authority": AUTH, "now": NOW, **OBSERVATION_REF}


def _record(host, actor, sample=SAMPLE):
    record = observations.record_observation
    return record(host, actor=actor, observation=sample, now=NOW)


def _pin(iq, host, actor, note_id, observation, **options):
    args = {"actor": actor, "note_id": note_id, "observation": observation, "authority": AUTH}
    timing = {"now": NOW, "clock": lambda: NOW}
    return observations.pin_observation_to_note(iq, host, **(args | timing | options))


def _error(kind, expected, call, *args, **kwargs):
    caught = pytest.raises(kind, call, *args, **kwargs).value
    assert (caught.status, caught.code, str(caught)) == (*expected, expected[1])


_missing = partial(_error, registry.ConnectorNotFound, (404, "unavailable"))


def test_direct_pin_requires_host_for_bound_note_replay_and_continuation(stores, monkeypatch):
    iq, host, admin, analyst = stores
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    _approve(host, admin)
    saved = _record(host, admin)
    op = note_assembly.Operation(analyst.id, "bind-draft", NOW)
    request = note_assembly.BoundNote(0)
    start = partial(note_assembly.start_bound_note, iq)
    _, receipt = start(op, request)
    note = receipt["note"]
    assert start(op, request) == (True, receipt | {"replayed": True})

    _pin(iq, host, analyst, note["id"], saved)
    with store.write_transaction(iq):
        continuation = chat.continue_into(
            iq, note["session_id"], model=holds.DEFAULT_MODEL, base_bytes=0, opening=None, now=NOW
        )
    before = install.table_digests(iq)
    with pytest.raises(note_assembly.AudienceRestriction):
        start(op, request)
    with pytest.raises(note_assembly.AudienceRestriction):
        start(replace(op, operation_id="bind-child"), replace(request, session_id=continuation.id))
    assert install.table_digests(iq) == before
    marker = f"connector_pins_required:{note['id']}"
    value = iq.execute("SELECT value FROM meta WHERE key = ?", (marker,)).fetchone()
    assert value is not None
    assert json.loads(value[0]) == [[saved.observation_version, "current_basis"]]


def test_direct_pin_requires_missing_observation_after_host_commit_fails(stores):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id, session_id = _bound(iq, analyst)

    def authorize(action: int, argument: str | None, *_: object) -> int:
        if action == sqlite3.SQLITE_TRANSACTION and argument == "COMMIT":
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    host.set_authorizer(authorize)
    try:
        with pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            _pin(iq, host, analyst, note_id, saved)
    finally:
        host.set_authorizer(None)

    assert host.execute("SELECT observation_version FROM note_connector_pins").fetchall() == []
    decision = {"actor_id": analyst.id, "authority": AUTH, "now": NOW}
    session_rights = partial(observations.evaluate_session_connector_rights, iq, host, session_id)
    assert doc_versions.evaluate_connector_rights((iq, host), note_id, **decision) == DENIED
    assert session_rights(**decision) == DENIED
    _pin(iq, host, analyst, note_id, saved)
    assert doc_versions.evaluate_connector_rights((iq, host), note_id, **decision) == ALL
    assert session_rights(**decision) == ALL


@pytest.mark.parametrize("wildcard", [False, True])
def test_legacy_pin_marker_accepts_installed_pin_and_upgrades_on_retry(stores, wildcard):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id = _draft(iq, analyst)
    _pin(iq, host, analyst, note_id, saved, role="historical_comparison")
    key = f"connector_pins_required:{note_id}"
    marker = "1" if wildcard else json.dumps([saved.observation_version])
    with store.write_transaction(iq):
        iq.execute("REPLACE INTO meta VALUES (?, ?)", (key, marker))
    decision = {"actor_id": analyst.id, "authority": AUTH, "now": NOW}
    assert doc_versions.evaluate_connector_rights((iq, host), note_id, **decision) == ALL
    _pin(iq, host, analyst, note_id, saved, role="historical_comparison")
    updated = iq.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    assert json.loads(updated[0]) == [[saved.observation_version, "historical_comparison"]]


def test_coverage_lookup_and_private_draft_share_exact_observation(stores):
    """EX-50A-01 [CONTROLLED-OFFLINE-FIXTURE]."""
    iq, host, admin, analyst = stores
    note_id = _draft(iq, analyst)
    sample = replace(SAMPLE, issuer_id="id:northbridge", raw_issuer="Northbridge")
    _approve(host, admin, issuer=sample.issuer_id)
    saved = _record(host, admin, sample)
    exact = replace(sample, observation_version=saved.observation_version)
    expected = replace(exact, rights=ALL, max_age_seconds=3600, policy_epoch=2)
    scope = _scope(analyst)
    current = observations.resolve_observation(host, **scope, requested_use="display")
    reply = coverage.coverage(
        _publication(),
        host_private=host,
        connector_scope=scope,
        connector_refs=(scope,),
    )
    pinned = _pin(iq, host, analyst, note_id, current, role="historical_comparison")
    assert len(current.observation_version) == 64
    assert expected == current == pinned
    assert json.dumps(reply["connectorObservations"]) == json.dumps(
        [asdict(expected)], default=datetime.isoformat
    )
    target = _draft(iq, analyst)
    with store.write_transaction(iq), store.write_transaction(host):
        assert observations.copy_note_connector_pins(host, note_id, target)
        assert not observations.copy_note_connector_pins(host, note_id, target)
    sql = """SELECT descriptor_version, observation_id, observation_version, role, pinned_by,
                    pinned_at FROM note_connector_pins ORDER BY note_id"""
    provenance = (1, SAMPLE.observation_id, current.observation_version, "historical_comparison")
    assert host.execute(sql).fetchall() == [(*provenance, analyst.id, NOW.isoformat())] * 2


def test_coverage_uses_one_principal_and_admitted_issuer_set(stores):
    _, host, admin, analyst = stores
    admitted = replace(SAMPLE, issuer_id="id:northbridge", raw_issuer="Northbridge")
    excluded = replace(SAMPLE, observation_id="excluded", raw_issuer="Northbridge")
    _approve(host, admin)
    _record(host, admin, admitted)
    _record(host, admin, excluded)
    scope = _scope(analyst)
    reads = []

    def live_authority():
        reads.append(host.in_transaction)
        return AUTH

    def unexpected_authority():
        pytest.fail("Coverage must use the request's authority for every reference")

    denied = (
        scope | {"actor": admin},
        scope | {"observation_id": excluded.observation_id},
        scope | {"observation_id": "missing"},
    )
    later = NOW + timedelta(days=1)
    allowed = scope | {"authority": unexpected_authority, "now": later}
    reply = coverage.coverage(
        _publication(),
        host_private=host,
        connector_scope=scope | {"authority": live_authority},
        connector_refs=(*denied, allowed, scope),
    )
    assert reads == [True]
    unavailable = [
        {
            "connector_id": ref["connector_id"],
            "observation_id": ref["observation_id"],
            "status": "unavailable",
        }
        for ref in denied
    ]
    *failures, first, second = reply["connectorObservations"]
    assert failures == unavailable
    assert first == second
    assert (first["issuer_id"], first["value_text"], first["status"]) == (
        "id:northbridge",
        "4.25",
        "fresh",
    )


def test_corrections_and_staged_descriptors(stores):
    """EX-50A-09 [SYNTHETIC-UNIT]."""
    _, host, admin, analyst = stores
    _approve(host, admin, field=SPREAD_FIELD)
    record = partial(observations.record_observation, host, actor=admin, now=NOW)
    sample = SPREAD
    unauthorized = partial(record, actor=analyst, observation=sample)
    _error(registry.ConnectorForbidden, (403, "forbidden"), unauthorized)
    first = record(observation=sample)
    second = record(observation=replace(sample, value_text="360"))
    later = replace(second, ingestion_time=NOW + timedelta(hours=1))
    retry = record(observation=later, now=later.ingestion_time)
    assert first.ingestion_time == second.ingestion_time == TIMES[3]
    assert first.observation_version != second.observation_version == retry.observation_version
    scope = _scope(analyst) | {"observation_id": sample.observation_id}
    lookup = partial(observations.project_coverage_observation, host, **scope)
    _missing(lookup, expected_version=first.observation_version)
    assert lookup(expected_version=second.observation_version).value_text == "360"
    sql = "SELECT value_text FROM connector_observations ORDER BY created_at"
    assert host.execute(sql).fetchall() == [("385",), ("360",)]
    for value, status in ((None, "missing"), ("0", "fresh")):
        record(observation=replace(sample, value_text=value))
        assert (lookup().value_text, lookup().status) == (value, status)

    def stage():
        active = replace(sample, value_text="0")
        staged = record(observation=replace(sample, descriptor_version=2, value_text="5.25"))
        assert (lookup().descriptor_version, lookup().value_text) == (1, "0")
        assert record(observation=active).observation_version == lookup().observation_version
        assert record(observation=staged) == staged
        _error(
            registry.ConnectorConflict,
            (409, "observation_version_conflict"),
            record,
            observation=second,
        )

    options = {"field": SPREAD_FIELD, "before_validate": stage}
    _approve(host, admin, initial=3, version=2, **options)
    assert (lookup().descriptor_version, lookup().value_text) == (2, "5.25")
    _error(
        registry.ConnectorConflict,
        (409, "observation_version_conflict"),
        record,
        observation=replace(sample, value_text="0"),
    )


def test_rerecording_superseded_value_conflicts(stores):
    _, host, admin, analyst = stores
    _approve(host, admin, field=SPREAD_FIELD)
    _record(host, admin, SPREAD)
    latest = _record(host, admin, replace(SPREAD, value_text="360"))
    _error(
        registry.ConnectorConflict,
        (409, "observation_version_conflict"),
        _record,
        host,
        admin,
        SPREAD,
    )
    scope = _scope(analyst) | {"observation_id": "spread"}
    current = observations.project_coverage_observation(host, **scope)
    assert (current.value_text, current.observation_version) == (
        "360",
        latest.observation_version,
    )
    sql = "SELECT value_text FROM connector_observations ORDER BY created_at"
    assert host.execute(sql).fetchall() == [("385",), ("360",)]


@pytest.mark.parametrize("status", ("withheld", "suspended", "unavailable"))
def test_latest_withholding_denies_historical_pins_and_consumers(stores, status):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id, session_id = _bound(iq, analyst)
    _pin(iq, host, analyst, note_id, saved)
    note = partial(observations.evaluate_note_connector_rights, host, note_id)
    session_access = observations.evaluate_session_connector_rights
    session = partial(session_access, iq, host, session_id)
    decision = {"actor_id": analyst.id, "authority": AUTH}
    assert note(**decision) == session(**decision) == ALL
    correction = replace(SAMPLE, status=status, value_text=None, display_text=None)
    _record(host, admin, correction)
    other_draft = _draft(iq, analyst)
    _missing(_pin, iq, host, analyst, other_draft, saved, role="historical_comparison")
    assert note(**decision) == session(**decision) == DENIED
    sql = "SELECT note_id FROM note_connector_pins"
    assert host.execute(sql).fetchall() == [(note_id,)]


def test_staged_observation_cannot_unmask_withheld_historical_pin(stores):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id, session_id = _bound(iq, analyst)
    _pin(iq, host, analyst, note_id, saved, role="historical_comparison")
    _record(host, admin, replace(SAMPLE, status="withheld"))
    field = FIELD | {
        "field_id": SAMPLE.field_id,
        "unit": SAMPLE.unit,
        "definition": SAMPLE.definition,
    }
    staged_definition = DEFINITION | {
        "version": 2,
        "source_class": "internal_documents",
        "fields": [field],
    }
    _change(
        host,
        admin,
        registry.register_connector,
        3,
        connector_id=SAMPLE.connector_id,
        definition=staged_definition,
    )
    staged = _record(host, admin, replace(SAMPLE, descriptor_version=2))
    assert staged.status == "fresh"
    _missing(observations.project_coverage_observation, host, **_scope(analyst))
    _missing(_pin, iq, host, analyst, _draft(iq, analyst), saved, role="historical_comparison")
    decision = {"actor_id": analyst.id, "authority": AUTH}
    assert observations.evaluate_note_connector_rights(host, note_id, **decision) == DENIED
    assert (
        observations.evaluate_session_connector_rights(iq, host, session_id, **decision) == DENIED
    )


def test_staged_withholding_hides_approved_observation_before_approval(stores):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id, session_id = _bound(iq, analyst)
    _pin(iq, host, analyst, note_id, saved)
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    assert lookup().observation_version == saved.observation_version
    decision = {"actor_id": analyst.id, "authority": AUTH}
    assert observations.evaluate_note_connector_rights(host, note_id, **decision) == ALL

    def stage():
        _record(host, admin, replace(SAMPLE, descriptor_version=2, status="withheld"))
        _missing(lookup)
        _missing(_pin, iq, host, analyst, _draft(iq, analyst), saved, role="historical_comparison")
        assert observations.evaluate_note_connector_rights(host, note_id, **decision) == DENIED
        rights = observations.evaluate_session_connector_rights(iq, host, session_id, **decision)
        assert rights == DENIED

    _approve(host, admin, initial=3, version=2, before_validate=stage)


def test_current_basis_rejects_superseded_row_but_historical_pin_can_keep_it(stores):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    first = _record(host, admin)
    correction = replace(SAMPLE, value_text="3.75", display_text="3.75x")
    latest = _record(host, admin, correction)
    note_id = _draft(iq, analyst)
    pin = partial(_pin, iq, host, analyst, note_id)
    _error(registry.ConnectorConflict, (409, "observation_superseded"), pin, first)
    historical = pin(first, role="historical_comparison")
    assert historical.observation_version == first.observation_version
    assert pin(latest).observation_version == latest.observation_version


@pytest.mark.parametrize("role", ("current_basis", "historical_comparison"))
def test_pin_role_is_idempotent_and_cannot_change_silently(stores, role):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id = _draft(iq, analyst)
    pin = partial(_pin, iq, host, analyst, note_id, saved)
    other_role = "historical_comparison" if role == "current_basis" else "current_basis"
    assert pin(role=role) == pin(role=role)
    _error(registry.ConnectorConflict, (409, "pin_role_conflict"), pin, role=other_role)
    assert host.execute("SELECT role FROM note_connector_pins").fetchall() == [(role,)]


@pytest.mark.parametrize("role", ("current_basis", "historical_comparison"))
def test_copy_pin_role_is_idempotent_and_cannot_change_silently(stores, role):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    source, same, conflict = (_draft(iq, analyst) for _ in range(3))
    other_role = "historical_comparison" if role == "current_basis" else "current_basis"
    _pin(iq, host, analyst, source, saved, role=role)
    _pin(iq, host, analyst, conflict, saved, role=other_role)
    copy = partial(observations.copy_note_connector_pins, host, source)
    with store.write_transaction(host):
        assert copy(same)
        assert not copy(same)
        _error(registry.ConnectorConflict, (409, "pin_role_conflict"), copy, conflict)
    rows = host.execute("SELECT note_id, role FROM note_connector_pins ORDER BY note_id")
    assert rows.fetchall() == [(source, role), (same, role), (conflict, other_role)]


def test_observation_and_pin_validation_map_storage_errors(stores):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    naive = NOW.replace(tzinfo=None)
    record = partial(observations.record_observation, host, actor=admin, now=NOW)
    refused = partial(_error, registry.ConnectorRefused)
    unknown_field = replace(SAMPLE, field_id="bad")
    refused((422, "invalid_observation_field"), record, observation=unknown_field)
    refused((422, "invalid_observation_time"), record, observation=SAMPLE, now=naive)
    naive_ingestion = replace(SAMPLE, ingestion_time=naive)
    refused((422, "invalid_observation_time"), record, observation=naive_ingestion)
    invalid_status = replace(SAMPLE, status="bad")
    refused((422, "invalid_observation"), record, observation=invalid_status)
    count = "SELECT count(*) FROM connector_observations"
    assert host.execute(count).fetchone() == (0,)
    saved = record(observation=SAMPLE)
    pin = partial(_pin, iq, host, analyst, _draft(iq, analyst), saved)
    refused((422, "invalid_observation_pin"), pin, role="bad")
    refused((422, "invalid_observation_time"), pin, now=naive)
    assert host.execute("SELECT count(*) FROM note_connector_pins").fetchone() == (0,)


@pytest.mark.parametrize(
    "changes",
    ({"unit": "bp"}, {"scale": "1000"}, {"currency": "EUR"}, {"definition": "Gross"}),
)
def test_incompatible_observation_metadata_is_refused(stores, changes):
    _, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    _error(
        registry.ConnectorRefused,
        (422, "incompatible_observation"),
        _record,
        host,
        admin,
        replace(SAMPLE, **changes),
    )
    current = observations.project_coverage_observation(host, **_scope(analyst))
    assert current.observation_version == saved.observation_version
    count = "SELECT count(*) FROM connector_observations"
    assert host.execute(count).fetchone() == (1,)


@pytest.mark.parametrize(
    ("cutoff", "basis"),
    (
        ("as_of_date", TIMES[0]),
        ("accepted_utc_inclusive", TIMES[1]),
        ("release_vintage_inclusive", TIMES[2]),
    ),
)
def test_projection_recomputes_freshness_without_mutating_row(stores, cutoff, basis):
    _, host, admin, analyst = stores
    _approve(host, admin, cutoff_policy=cutoff)
    saved = _record(host, admin)
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    expiry = basis + timedelta(hours=1)
    fresh = lookup(now=expiry)
    stale = lookup(now=expiry + timedelta(microseconds=1))
    assert (fresh.status, stale.status, stale.value_text) == ("fresh", "stale", "4.25")
    version = saved.observation_version
    assert fresh.observation_version == stale.observation_version == version
    sql = "SELECT status FROM connector_observations"
    assert host.execute(sql).fetchall() == [("fresh",)]


@pytest.mark.parametrize(
    ("cutoff", "basis"),
    (
        ("accepted_utc_inclusive", "publication_time"),
        ("release_vintage_inclusive", "release_vintage"),
    ),
)
def test_missing_freshness_basis_does_not_use_ingestion(stores, cutoff, basis):
    _, host, admin, analyst = stores
    _approve(host, admin, cutoff_policy=cutoff)
    sample = replace(SAMPLE, publication_time=None, release_vintage=None, ingestion_time=NOW)
    _record(host, admin, sample)
    result = observations.project_coverage_observation(host, **_scope(analyst))
    assert (getattr(result, basis), result.status, result.value_text) == (None, "stale", "4.25")


def test_active_cutoff_requires_publication_time_for_pinned_observation(stores):
    _, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin, replace(SAMPLE, publication_time=None))
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    assert lookup().status == "fresh"
    _approve(host, admin, initial=3, version=2, cutoff_policy="accepted_utc_inclusive")
    result = lookup()
    assert (result.observation_version, result.status) == (saved.observation_version, "stale")


def test_freshness_also_respects_the_pinned_cutoff_and_max_age(stores):
    _, host, admin, analyst = stores
    _approve(host, admin, max_age_seconds=60)
    saved = _record(host, admin, replace(SAMPLE, publication_time=NOW))
    _approve(host, admin, initial=3, version=2, cutoff_policy="accepted_utc_inclusive")
    result = observations.project_coverage_observation(host, **_scope(analyst))
    assert (result.observation_version, result.status) == (saved.observation_version, "stale")


@pytest.mark.parametrize(
    ("status", "value_text"),
    [
        ("fresh", None),
        ("missing", None),
        ("incompatible", None),
        ("missing", "385"),
        ("incompatible", "385"),
    ],
)
def test_removed_value_clears_display_at_ingestion_and_projection(stores, status, value_text):
    _, host, admin, analyst = stores
    _approve(host, admin, field=SPREAD_FIELD)
    lookup = partial(
        observations.project_coverage_observation,
        host,
        **(_scope(analyst) | {"observation_id": "spread"}),
    )
    zero = replace(SPREAD, value_text="0", display_text="0 bp")
    saved = _record(host, admin, zero)
    current = lookup()
    assert (saved.value_text, saved.display_text) == (current.value_text, current.display_text)
    assert (current.status, current.value_text, current.display_text) == ("fresh", "0", "0 bp")
    formatted = "385 bp" if value_text is not None else "0 bp"
    removed = _record(
        host, admin, replace(zero, status=status, value_text=value_text, display_text=formatted)
    )
    assert (removed.value_text, removed.display_text) == (None, None)
    sql = """SELECT value_text, display_text FROM connector_observations
             WHERE observation_version = ?"""
    assert host.execute(sql, (removed.observation_version,)).fetchone() == (None, None)
    _insert_legacy_formatted_value(host, removed.observation_version, value_text, formatted)
    current = lookup(observation_id="legacy-spread")
    expected = "missing" if status == "fresh" else status
    assert (current.status, current.value_text, current.display_text) == (expected, None, None)


def _insert_legacy_formatted_value(host, version, value_text, formatted):
    sql = """INSERT INTO connector_observations
             SELECT connector_id, descriptor_version, 'legacy-spread', 'legacy-version',
                    field_id, issuer_id, raw_issuer, perimeter, instrument_id, period,
                    source_locator, ?, ?, unit, scale, currency, definition,
                    limitations, observation_time, publication_time, release_vintage,
                    ingestion_time, timezone, status, created_at
             FROM connector_observations WHERE observation_version = ?"""
    with store.write_transaction(host):
        host.execute(sql, (value_text, formatted, version))


def test_missing_pin_table_only_defaults_to_all_for_legacy_host(stores):
    _, host, _, analyst = stores
    access = partial(observations.evaluate_note_connector_rights, actor_id=analyst.id)
    host.execute("DROP TABLE note_connector_pins")
    assert access(host, 1) == DENIED
    host.execute("PRAGMA user_version=3")
    assert access(host, 1) == DENIED
    with closing(sqlite3.connect(":memory:")) as legacy:
        legacy.execute("PRAGMA user_version=3")
        assert access(legacy, 1) == ALL
        legacy.execute("CREATE TABLE field_descriptors (field_id TEXT)")
        assert access(legacy, 1) == DENIED


def test_default_authority_rejects_excluded_storage_path(stores, tmp_path, monkeypatch):
    _, host, admin, analyst = stores
    _approve(host, admin)
    _record(host, admin)
    authority_path = tmp_path / "host" / "authority.json"
    _write_authority(authority_path, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority_path))
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    assert lookup(authority=None, outside=(tmp_path / "accounts",)).value_text == "4.25"
    _error(
        registry.ConnectorUnavailable,
        (503, "unavailable"),
        lookup,
        authority=None,
        outside=(tmp_path / "host",),
    )


def test_default_authority_uses_live_time_despite_earlier_caller(stores, tmp_path, monkeypatch):
    iq, host, admin, analyst = stores
    expiry = NOW + timedelta(seconds=1)
    _approve(host, admin, rights=POLICY | {"retention_expires_at": expiry.isoformat()})
    note_id = _draft(iq, analyst)
    _pin(iq, host, analyst, note_id, _record(host, admin))
    authority_path = tmp_path / "authority.json"
    _write_authority(authority_path, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority_path))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz is UTC
            return expiry

    monkeypatch.setattr(external_authority, "datetime", Clock)
    decision = {"actor_id": analyst.id, "now": NOW}
    access = partial(observations.evaluate_note_connector_rights, host, note_id, **decision)
    assert access(authority=AUTH) == ALL
    assert access(authority=None) == replace(ALL, retention=False)
    scope = _scope(analyst) | {"authority": None}
    result = observations.project_coverage_observation(host, **scope)
    assert result.value_text == "4.25" and not result.rights.retention


def test_pin_checks_retention_and_lock_order(stores):
    """EX-50A-04(a) [CONTROLLED-OFFLINE-FIXTURE]."""
    iq, host, admin, analyst = stores
    note_id = _draft(iq, analyst)
    expiry = NOW + timedelta(seconds=1)
    _approve(host, admin, rights=POLICY | {"retention_expires_at": expiry.isoformat()})
    saved = observations.record_observation(host, actor=admin, observation=SAMPLE, now=NOW)
    pin = partial(_pin, iq, host, analyst, note_id, saved)
    trace = []
    iq.set_trace_callback(lambda sql: trace.append(("iq", sql)))
    host.set_trace_callback(lambda sql: trace.append(("host", sql)))
    _error(registry.ConnectorRefused, (422, "retention_not_permitted"), pin, now=expiry)
    assert [source for source, sql in trace if sql == "BEGIN IMMEDIATE"] == ["iq", "host"]
    assert host.execute("SELECT count(*) FROM note_connector_pins").fetchone() == (0,)
    assert pin().rights == ALL
    host.execute("BEGIN")
    with pytest.raises(ValueError, match="Acquire IQ before host"):
        pin()
    assert host.in_transaction and not iq.in_transaction
    host.rollback()


def test_pin_and_existing_rights_use_authority_time_after_lock(stores):
    iq, host, admin, analyst = stores
    bound, session_id = _bound(iq, analyst)
    expiry = NOW + timedelta(seconds=1)
    _approve(host, admin, rights=POLICY | {"retention_expires_at": expiry.isoformat()})
    saved = _record(host, admin)
    _pin(iq, host, analyst, bound, saved)
    other = _draft(iq, analyst)
    at = NOW

    def advance_clock(sql):
        nonlocal at
        if sql in ("BEGIN", "BEGIN IMMEDIATE"):
            at = expiry

    def authority():
        assert iq.in_transaction and host.in_transaction
        return replace(AUTH, now=at)

    host.set_trace_callback(advance_clock)
    _error(
        registry.ConnectorRefused,
        (422, "retention_not_permitted"),
        _pin,
        iq,
        host,
        analyst,
        other,
        saved,
        authority=authority,
        now=NOW,
    )
    sql = "SELECT note_id FROM note_connector_pins"
    assert host.execute(sql).fetchall() == [(bound,)]
    decision = {"actor_id": analyst.id, "now": NOW}
    narrowed = replace(ALL, retention=False)
    at = NOW
    rights = observations.evaluate_session_connector_rights(
        iq, host, session_id, authority=authority, **decision
    )
    assert rights == narrowed
    live = replace(AUTH, now=expiry)
    access = observations.evaluate_note_connector_rights
    rights = access(host, bound, authority=live, **decision)
    assert rights == narrowed


def test_default_pin_authority_checks_retention_after_host_lock(stores, tmp_path, monkeypatch):
    iq, host, admin, analyst = stores
    authority_path = tmp_path / "authority.json"
    _write_authority(authority_path, dated_at="2000-01-01T00:00:00Z", revoked_grants=[])
    monkeypatch.setenv(AUTHORITY_ENV, str(authority_path))
    expiry = NOW + timedelta(seconds=1)
    _approve(host, admin, rights=POLICY | {"retention_expires_at": expiry.isoformat()})
    saved, note_id = _record(host, admin), _draft(iq, analyst)
    sampled = []

    def clock():
        sampled.append((iq.in_transaction, host.in_transaction))
        return expiry if host.in_transaction else NOW

    pin = partial(observations.pin_observation_to_note, iq, host, clock=clock)
    _error(
        registry.ConnectorRefused,
        (422, "retention_not_permitted"),
        pin,
        actor=analyst,
        note_id=note_id,
        observation=saved,
        now=NOW,
    )
    assert sampled == [(True, True)]
    assert host.execute("SELECT count(*) FROM note_connector_pins").fetchone() == (0,)


def test_static_pin_authority_uses_default_clock_after_host_lock(stores, monkeypatch):
    iq, host, admin, analyst = stores
    expiry = NOW + timedelta(seconds=1)
    _approve(host, admin, rights=POLICY | {"retention_expires_at": expiry.isoformat()})
    saved, note_id = _record(host, admin), _draft(iq, analyst)
    sampled = []

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz is UTC
            sampled.append((iq.in_transaction, host.in_transaction))
            return expiry if host.in_transaction else NOW

    monkeypatch.setattr(observations, "datetime", Clock)
    _error(
        registry.ConnectorRefused,
        (422, "retention_not_permitted"),
        _pin,
        iq,
        host,
        analyst,
        note_id,
        saved,
        clock=None,
    )
    assert sampled == [(True, True)]
    assert host.execute("SELECT count(*) FROM note_connector_pins").fetchone() == (0,)


@pytest.mark.parametrize("removed", (False, True))
def test_live_field_policy_for_old_observation(stores, removed, tmp_path, monkeypatch):
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = _record(host, admin)
    note_id = _draft(iq, analyst)
    _pin(iq, host, analyst, note_id, saved)
    narrowed = replace(ALL, model_processing=False, quote=False)
    override = {"model_processing": False, "quote": False}
    field = {"field_id": "replacement"} if removed else {"rights_override": override}
    _approve(host, admin, initial=3, version=2, field=field)
    monkeypatch.setenv(AUTHORITY_ENV, str(tmp_path / "absent.json"))
    access = observations.evaluate_note_connector_rights
    rights = access(host, note_id, actor_id=analyst.id, authority=AUTH)
    assert rights == (DENIED if removed else narrowed)
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    if removed:
        _missing(lookup)
    else:
        current = lookup()
        assert current.descriptor_version == 1
        assert current.observation_version == saved.observation_version
        assert current.rights == narrowed


def test_session_checks_binding_and_idea_links_across_continuations(stores):
    """EX-50A-04(b) evaluator boundary [CONTROLLED-OFFLINE-FIXTURE]."""
    iq, host, admin, analyst = stores
    _approve(host, admin)
    saved = observations.record_observation(host, actor=admin, observation=SAMPLE, now=NOW)
    bound, root = _bound(iq, analyst)
    _pin(iq, host, analyst, bound, saved)
    # Keep one independent binding and one idea-only link in the ancestor chain.
    idea = _draft(iq, analyst)
    with store.write_transaction(iq):
        iq.execute("UPDATE sessions SET idea_id=NULL WHERE id=?", (root,))
        advance = partial(chat.continue_into, iq, model=holds.DEFAULT_MODEL, base_bytes=0)
        middle = advance(root, opening=None, now=NOW).id
        iq.execute("UPDATE sessions SET idea_id=? WHERE id=?", (idea, middle))
        leaf = advance(middle, opening=None, now=NOW).id
    assert observations.resolve_session_pinned_note_ids(iq, leaf) == (bound, idea)
    access = partial(observations.evaluate_session_connector_rights, iq, host, leaf)
    assert access(actor_id=analyst.id, authority=AUTH) == ALL
    _approve(host, admin, initial=3, version=2, rights=POLICY | {"model_processing": False})
    narrowed = replace(ALL, model_processing=False)
    assert access(actor_id=analyst.id, authority=AUTH) == narrowed
    note_rights = observations.evaluate_note_connector_rights
    assert note_rights(host, bound, actor_id=analyst.id, authority=AUTH) == narrowed
    lookup = partial(observations.resolve_observation, host, **_scope(analyst))
    assert lookup(requested_use="display").policy_epoch == 3
    process = partial(lookup, requested_use="model_processing")
    _error(registry.ConnectorRefused, (422, "model_processing_not_permitted"), process)
    host.execute("BEGIN")
    with pytest.raises(ValueError, match="Acquire IQ before host"):
        access(actor_id=analyst.id, authority=AUTH)
    assert host.in_transaction and not iq.in_transaction
    host.rollback()


@pytest.mark.parametrize("issuer", ("issuer", " ID: Issuer "))
@pytest.mark.parametrize("revoked_key", ("id:ISSUER", "id:ALIAS", " ID: Issuer "))
def test_outage_is_transient_and_revocation_matches_missing(
    stores, tmp_path, caplog, issuer, revoked_key
):
    """EX-50A-10 [CONTROLLED-OFFLINE-FIXTURE]."""
    iq, host, admin, analyst = stores
    sample = replace(SAMPLE, issuer_id=issuer, raw_issuer=" ALIAS ")
    _approve(host, admin, scope="private_issuer", issuer=sample.issuer_id)
    saved = observations.record_observation(host, actor=admin, observation=sample, now=NOW)
    note_id, session_id = _bound(iq, analyst)
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    _missing(lookup)
    with store.write_transaction(host):
        grant = DealEntitlementDto("issuer", analyst.id, "private_read", admin.id, NOW.isoformat())
        entitlements.grant_entitlement(host, grant)
    pin = partial(_pin, iq, host, analyst, note_id, saved)
    pin()
    writes = host.total_changes
    missing_authority = partial(read_authority, authority_path=tmp_path / "absent.json")
    _error(registry.ConnectorUnavailable, (503, "unavailable"), lookup, authority=missing_authority)
    path = tmp_path / "authority.json"
    _write_authority(path, revoked_grants=[{"actor_id": analyst.id, "issuer_id": revoked_key}])
    revoked = read_authority(authority_path=path, clock=lambda: NOW)
    _missing(lookup, authority=revoked)
    _missing(lookup, observation_id="unknown")
    note = partial(observations.evaluate_note_connector_rights, host, note_id)
    session = partial(observations.evaluate_session_connector_rights, iq, host, session_id)
    for access in (note, session):
        assert access(actor_id=analyst.id, authority=missing_authority) == DENIED
        assert access(actor_id=analyst.id, authority=revoked) == DENIED
        assert access(actor_id=analyst.id, authority=AUTH) == ALL
    assert caplog.messages.count("Connector authority unavailable (ConnectorUnavailable)") == 2
    _missing(pin, authority=revoked)
    assert lookup().value_text == "4.25" and host.total_changes == writes


def test_ae8_restore_rechecks_suspension_for_pinned_observation(tmp_path):
    """EX-50A-11b observation layer [CONTROLLED-OFFLINE-FIXTURE]."""
    live, drill = _make_nine(tmp_path / "live"), _zones(tmp_path / "drill")
    admin, analyst = _accounts(live.accounts_dir)
    with (
        install.connect(live.files()["iq.db"]) as iq,
        closing(open_host_private(live.private_dir)) as host,
    ):
        _approve(host, admin)
        saved = observations.record_observation(host, actor=admin, observation=SAMPLE, now=NOW)
        note_id = _draft(iq, analyst)
        assert _pin(iq, host, analyst, note_id, saved).rights == ALL
    destination, path = tmp_path / "backup", tmp_path / "authority.json"
    backup(live.files(), destination)
    _write_authority(
        path,
        suspended_connectors=[SAMPLE.connector_id],
        revoked_grants=[],
        reconciliation_complete=True,
    )
    restore(destination, drill.files(), authority_path=path)
    authority = read_authority(authority_path=path)
    assert authority.generation == 8
    with closing(open_host_private(drill.private_dir)) as host:
        assert host.execute("SELECT status FROM connector_state").fetchone() == ("suspended",)
        pinned = host.execute("SELECT observation_version FROM note_connector_pins").fetchone()
        assert pinned == (saved.observation_version,)
        # Isolate the reconciled database status from the external suspension list.
        authority = replace(authority, suspended_connectors=frozenset())
        lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
        _missing(lookup, authority=authority)
        rights = observations.evaluate_note_connector_rights(
            host, note_id, actor_id=analyst.id, authority=authority
        )
        assert rights == DENIED
