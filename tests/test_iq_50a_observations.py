"""Connector observation contracts over real host_private and IQ stores."""

import json
from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from functools import partial

import pytest
from test_ae8_storage_isolation_backup_answer_key import _make_nine, _zones
from test_coverage_service import _publication
from test_iq_50a_registry_rights import DEFINITION, FIELD, _change, _checks
from test_iq_50a_schema_migration import _write_authority

from deploy_workflow.accounts import entitlements, invites, store
from deploy_workflow.iq import (
    chat,
    chat_store,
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
from deploy_workflow.storage_core.external_authority import Authority, read_authority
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
    field = FIELD | {"field_id": SAMPLE.field_id, "unit": SAMPLE.unit}
    scope = options.get("scope", "all_analysts")
    definition = DEFINITION | {
        "version": options.get("version", 1),
        "source_class": "internal_documents",
        "max_age_seconds": 3600,
        "rights": options.get("rights", POLICY),
        "fields": [field | {"definition": SAMPLE.definition}],
        "audience": {"scope": scope, "account_ids": [], "issuer_ids": [issuer]},
    }
    change(registry.register_connector, initial, definition=definition)
    if before_validate := options.get("before_validate"):
        before_validate()
    checks = tuple(check | {"issuer_id": issuer} for check in _checks(admin.id))
    change(registry.validate_connector, initial + 1, checks=checks)
    change(registry.approve_connector, initial + 2)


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


def _pin(iq, host, actor, note_id, observation, **options):
    args = {"actor": actor, "note_id": note_id, "observation": observation, "authority": AUTH}
    return observations.pin_observation_to_note(iq, host, **(args | {"now": NOW} | options))


def _error(kind, expected, call, *args, **kwargs):
    caught = pytest.raises(kind, call, *args, **kwargs).value
    assert (caught.status, caught.code, str(caught)) == (*expected, expected[1])


_missing = partial(_error, registry.ConnectorNotFound, (404, "unavailable"))


def test_coverage_lookup_and_private_draft_share_exact_observation(stores):
    """EX-50A-01 [CONTROLLED-OFFLINE-FIXTURE]."""
    iq, host, admin, analyst = stores
    note_id = _draft(iq, analyst)
    _approve(host, admin)
    saved = observations.record_observation(host, actor=admin, observation=SAMPLE, now=NOW)
    exact = replace(SAMPLE, observation_version=saved.observation_version)
    expected = replace(exact, rights=ALL, max_age_seconds=3600, policy_epoch=2)
    scope = _scope(analyst)
    current = observations.resolve_observation(host, **scope, requested_use="display")
    reply = coverage.coverage(_publication(), host_private=host, connector_refs=(scope,))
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


def test_corrections_and_staged_descriptors(stores):
    """EX-50A-09 [SYNTHETIC-UNIT]."""
    _, host, admin, analyst = stores
    _approve(host, admin)
    record = partial(observations.record_observation, host, actor=admin, now=NOW)
    sample = replace(SAMPLE, value_text="385", display_text=None, unit="bp")
    unauthorized = partial(record, actor=analyst, observation=sample)
    _error(registry.ConnectorForbidden, (403, "forbidden"), unauthorized)
    first = record(observation=sample)
    second = record(observation=replace(sample, value_text="360"))
    later = replace(second, ingestion_time=NOW + timedelta(hours=1))
    retry = record(observation=later, now=later.ingestion_time)
    assert first.ingestion_time == second.ingestion_time == TIMES[3]
    assert first.observation_version != second.observation_version == retry.observation_version
    lookup = partial(observations.project_coverage_observation, host, **_scope(analyst))
    _missing(lookup, expected_version=first.observation_version)
    assert lookup(expected_version=second.observation_version).value_text == "360"
    sql = "SELECT value_text FROM connector_observations ORDER BY created_at"
    assert host.execute(sql).fetchall() == [("385",), ("360",)]
    for value, status in ((None, "missing"), ("0", "fresh")):
        record(observation=replace(sample, value_text=value))
        assert (lookup().value_text, lookup().status) == (value, status)

    def stage():
        record(observation=replace(SAMPLE, descriptor_version=2, value_text="5.25"))
        assert (lookup().descriptor_version, lookup().value_text) == (1, "0")

    _approve(host, admin, initial=3, version=2, before_validate=stage)
    assert (lookup().descriptor_version, lookup().value_text) == (2, "5.25")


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
def test_outage_is_transient_and_revocation_matches_missing(stores, tmp_path, issuer, revoked_key):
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
    _write_authority(path, suspended_connectors=[SAMPLE.connector_id], revoked_grants=[])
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
