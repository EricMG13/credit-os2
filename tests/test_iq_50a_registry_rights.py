import json
from contextlib import closing
from datetime import UTC, datetime
from functools import partial

import pytest
from test_iq_40d_schema_lineage import _edition
from test_iq_40d_schema_lineage import iq_path as iq_path
from test_iq_50a_schema_migration import _INSERT_OBSERVATION

from deploy_workflow.accounts import invites, store
from deploy_workflow.iq import edition_rights, install
from deploy_workflow.iq import connectors as c
from deploy_workflow.storage_core.external_authority import Authority, read_authority
from deploy_workflow.storage_core.host_private import open_host_private

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
DEFINITION = json.loads("""{"version": 1, "display_name": "Series", "source_class": "macro",
  "operator_name": "Desk", "operator_contact": "desk@example.test",
  "credential_binding_name": "SERIES_KEY", "supported_dimensions": ["period"],
  "approved_endpoints": [], "max_age_seconds": 0, "cutoff_policy": "as_of_date",
  "audience": {"scope":"all_analysts","account_ids":[],"issuer_ids":[]},
  "rights": {"display":true,"model_processing":true,"retention":true,"quote":true,
             "export":true,"onward_distribution":true},
  "fields": [{"field_id":"spread","label":"Spread","unit":"bp","scale":"1","currency":"USD",
          "period_kind":"day","definition":"Spread","limitations":"","value_kind":"decimal"}]}""")
FIELD, RIGHTS = DEFINITION["fields"][0], DEFINITION["rights"]
FIELD["schema_sha256"] = DEFINITION["schema_sha256"] = "a" * 64


@pytest.fixture
def registry(tmp_path):
    with closing(store.open_db(tmp_path / "accounts")) as accounts:
        admin = store.ensure_local_admin(accounts, "Registry Admin", now=NOW)
        reader, _ = invites.create_account(
            accounts, name="Reader", email="reader@example.test", profile_type="analyst", now=NOW
        )
    with closing(open_host_private(tmp_path / "host")) as host:
        yield host, reader, partial(_change, host, admin), admin.id


def _change(host, actor, mutate, rev, **kwargs):
    params = {"connector_id": "active", "actor": actor, "expected_rev": rev}
    return mutate(host, now=NOW, **(params | {"operation_id": f"op-{rev}"} | kwargs))


def _checks(actor_id, right="display"):
    permitted = {"account_id": actor_id, "right": right, "permitted": True}
    return permitted, permitted | {"account_id": None, "permitted": False}


def _error(error, expected, call, *args, **kwargs):
    caught = pytest.raises(error, call, *args, **kwargs)
    assert (caught.value.status, caught.value.code) == expected


def test_incomplete_policies_and_admin_guard(registry):
    """EX-50A-02/05/07 [CONTROLLED-OFFLINE-FIXTURE]."""
    host, reader, change, actor_id = registry
    register = partial(change, c.register_connector, 0)
    lookup = partial(c.lookup_connector_analyst, host, connector_id="active", actor=reader)
    for display in ({}, {"display": "yes"}, {"display": 1}, {"display": None}):
        policy = {key: flag for key, flag in RIGHTS.items() if key != "display"} | display
        assert not c.ConnectorRights.from_policy(policy).display
        legacy = edition_rights._licence_rights(edition_rights._component("old", "run"), display)
        assert {key for key, allowed in legacy.items() if allowed is True} == {"display"}
        data = DEFINITION | {"rights": policy}
        _error(c.ConnectorRefused, (422, "invalid_rights"), register, definition=data)
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup)
    for action in (c.register_connector, c.approve_connector, c.suspend_connector):
        _error(c.ConnectorForbidden, (403, "forbidden"), _change, host, reader, action, 0)
    secret = DEFINITION | {"credential_binding_name": "sk-live-secret"}
    _error(c.ConnectorRefused, (422, "invalid_credential_binding"), register, definition=secret)
    fields = [FIELD | {"rights_override": {"quote": True}}]
    widened = DEFINITION | {"fields": fields, "rights": RIGHTS | {"quote": False}}
    _error(c.ConnectorRefused, (422, "invalid_rights_override"), register, definition=widened)
    assert host.execute("SELECT count(*) FROM connector_audit_ops").fetchone() == (0,)
    hidden = partial(change, connector_id="hidden")
    hidden(c.register_connector, 0, definition=DEFINITION | {"rights": RIGHTS | {"display": False}})
    hidden(c.validate_connector, 1, checks=_checks(actor_id, "retention"))
    hidden(c.approve_connector, 2)
    assert "hidden" not in {item["connectorId"] for item in c.list_connectors_analyst(host, reader)}
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup, connector_id="hidden")


def test_independent_rights_and_compatibility():
    """EX-50A-04(a)/05/06 [SYNTHETIC-UNIT]."""
    edition = dict.fromkeys(("display", "process", "quote", "export", "redistribute"), True)
    keys = ("display", "process", "retention_allowed", "quote", "export", "redistribute")
    intersect = partial(c.intersect_connector_and_edition_rights, edition_rights=edition, now=NOW)
    for right, key in zip(RIGHTS, keys, strict=True):
        result = intersect(c.ConnectorRights(**{right: True}), retention_expires_at=None)
        assert {name for name, allowed in result.items() if allowed} == {key}
    flags = c.ConnectorRights(display=True, model_processing=True, retention=True)
    assert not intersect(flags, retention_expires_at=NOW)["retention_allowed"]
    expected = {"expected_currency": "USD", "expected_definition": "Spread"}
    compare = partial(c.evaluate_value_compatibility, **expected)
    for value, status in (("0", "fresh"), ("0.00", "fresh"), (None, "missing")):
        actual = compare(value_text=value, actual_currency="USD", actual_definition="Spread")
        assert actual == {"status": status, "value_text": value}
    for currency, definition in (("EUR", "Spread"), ("USD", "Nominal")):
        actual = compare(value_text="0", actual_currency=currency, actual_definition=definition)
        assert actual == {"status": "incompatible", "value_text": None}


def _check_preview_and_authority(iq_path, host, actor_id, audience, lookup):
    with install.connect(iq_path) as iq, iq, host:
        _edition(iq, 41, None, "draft")
        stamp = NOW.isoformat()
        host.execute(_INSERT_OBSERVATION, ("v1", "spread", "4.25", stamp, stamp, "fresh", stamp))
        pin = "INSERT INTO note_connector_pins VALUES (41, 'active', 1, 'obs', 'v1', ?, ?, ?)"
        host.execute(pin, ("current_basis", actor_id, stamp))
    host_ro = open_host_private(iq_path.parent / "host", read_only=True)
    with closing(host_ro) as ro, install.connect(iq_path, "ro") as iq:
        options = {"connector_id": "active", "action": "approve", "iq": iq}
        ro.execute("BEGIN")
        with pytest.raises(ValueError, match="IQ before host"):
            c.preview_connector_impact(ro, **options)
        assert ro.in_transaction and not iq.in_transaction
        ro.rollback()
        statements = []
        iq.set_trace_callback(lambda sql: statements.append(("iq", sql)))
        ro.set_trace_callback(lambda sql: statements.append(("host", sql)))
        impact = c.preview_connector_impact(ro, **options)
        reads = [source for source, sql in statements if sql.startswith("SELECT")]
        assert statements[0][0] == reads[0] == "iq" and "host" in reads
        assert (impact["affectedDraftCount"], impact["affectedEditionCount"]) == (1, 0)
        assert impact["currentRev"] == 11 and ro.total_changes == iq.total_changes == 0
        assert impact["permissionDelta"] == {
            f"audience.{key}": {"before": DEFINITION["audience"][key], "after": value}
            for key, value in audience.items()
        }
    view, writes = lookup(), host.total_changes
    assert {"credentialBindingName", "operator_contact"}.isdisjoint(view)
    absent = partial(read_authority, authority_path=iq_path.parent / "absent.json")
    _error(c.ConnectorUnavailable, (503, "unavailable"), lookup, authority=absent)
    assert lookup() == view and host.total_changes == writes
    suspended = Authority("1", 0, NOW, frozenset(), frozenset({"active"}))
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup, authority=suspended)


def test_registry_changes_and_readonly_preview(registry, iq_path):
    """M1–M5, EX-50A-03/04(a)/05/10 [CONTROLLED-OFFLINE-FIXTURE]."""
    host, reader, change, actor_id = registry
    register = partial(change, c.register_connector)
    register(0, definition=DEFINITION | {"fields": [FIELD | {"rights_override": {"quote": False}}]})
    change(c.validate_connector, 1, checks=_checks(actor_id))
    change(c.approve_connector, 2)
    payload = {"value": "4.25", "label": "Spread", "excerpt": "marker", "filter": ["active"]}
    context = {"connector_id": "active", "actor": reader, "now": NOW}
    project = partial(c.project_connector_for_model, host, payload=payload, **context)
    assert project() == payload
    register(3, definition=DEFINITION | {"version": 2, "rights": dict.fromkeys(RIGHTS, False)})
    change(c.suspend_connector, 4)
    repair = partial(change, c.apply_connector_repair, 5, action="apply_repair", reason="Restore")
    _error(c.ConnectorRefused, (422, "invalid_transition"), repair, target_version=2)
    assert repair()["activeVersion"] == 1
    expiry = {"model_processing": False, "retention_expires_at": NOW.isoformat()}
    current = DEFINITION | {"version": 3, "rights": RIGHTS | expiry}
    register(6, definition=current)
    validate = partial(change, c.validate_connector, 7)
    retention_check = _checks(actor_id, "retention")
    _error(c.ConnectorRefused, (422, "validation_check_mismatch"), validate, checks=retention_check)
    validate(checks=_checks(actor_id))
    audience = {"scope": "named_accounts", "account_ids": [actor_id], "issuer_ids": ["issuer"]}
    register(8, definition=current | {"version": 4, "audience": audience})
    assert change(c.approve_connector, 9)["activeVersion"] == 3
    lookup = partial(c.lookup_connector_analyst, host, **context)
    assert lookup()["displayName"] == "Series"
    _error(c.ConnectorRefused, (403, "model_processing_not_permitted"), project)
    pin = partial(c.effective_connector_rights, host, connector_id="active", field_id="spread")
    rights = pin(descriptor_version=1, now=NOW)
    assert rights.display and not (rights.retention or rights.quote or rights.model_processing)
    _error(c.ConnectorNotFound, (404, "unavailable"), pin, descriptor_version=2, now=NOW)
    change(c.validate_connector, 10, checks=_checks(actor_id))
    _check_preview_and_authority(iq_path, host, actor_id, audience, lookup)
    change(c.suspend_connector, 11)
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup)
    assert c.list_connectors_analyst(host, reader)[0]["freshness"] == "unavailable"
    repair_request = {"action": "apply_repair", "reason": "Fix", "operation_id": "repair"}
    repair = partial(change, c.apply_connector_repair, **repair_request)
    _error(c.ConnectorConflict, (409, "stale_preview"), repair, 11)
    result = repair(12)
    assert (result["rev"], result["activeVersion"], result["invalidationSeq"]) == (13, 4, 6)
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup)
    assert repair(12) == result | {"replayed": True}
    _error(c.ConnectorConflict, (409, "operation_conflict"), repair, 12, target_version=3)
    assert host.execute("SELECT count(*) FROM connector_audit_ops").fetchone() == (13,)
