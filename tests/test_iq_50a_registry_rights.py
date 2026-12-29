import json
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from deploy_workflow.accounts import invites, store
from deploy_workflow.iq import connectors as c, edition_rights
from deploy_workflow.storage_core.host_private import open_host_private

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
DEFINITION = json.loads("""{
  "version": 1, "display_name": "Series", "source_class": "macro",
  "operator_name": "Operator", "operator_contact": "desk@example.test",
  "credential_binding_name": "SERIES_KEY", "approved_endpoints": [],
  "audience": {"scope": "all_analysts", "account_ids": [], "issuer_ids": []},
  "supported_dimensions": ["period"], "max_age_seconds": 0, "cutoff_policy": "as_of_date",
  "rights": {"display": true, "model_processing": true, "retention": true,
             "quote": true, "export": true, "onward_distribution": true},
  "fields": [{"field_id": "spread", "label": "Spread", "unit": "bp", "scale": "1",
              "currency": "USD", "period_kind": "day", "definition": "Option-adjusted spread",
              "limitations": "", "value_kind": "decimal"}]
}""")
FIELD = DEFINITION["fields"][0]
FIELD["schema_sha256"] = DEFINITION["schema_sha256"] = "a" * 64
RIGHTS = DEFINITION["rights"]


@pytest.fixture
def registry(tmp_path):
    with closing(store.open_db(tmp_path / "accounts")) as accounts:
        admin = store.ensure_local_admin(accounts, "Registry Admin", now=NOW)
        reader, _ = invites.create_account(
            accounts, name="Reader", email="reader@example.test", profile_type="analyst", now=NOW
        )
    with closing(open_host_private(tmp_path / "host")) as host:
        yield host, admin, reader


def _change(host, actor, rev, mutate, **kwargs):
    request = dict(connector_id="series", actor=actor, expected_rev=rev, operation_id=f"op-{rev}")
    return mutate(host, now=NOW, **(request | kwargs))


def _approve(host, admin, rev=0, **definition):
    _change(host, admin, rev, c.register_connector, definition=DEFINITION | definition)
    allowed = dict(account_id=admin.id, right="display", permitted=True)
    checks = (allowed, allowed | dict(account_id=None, permitted=False))
    _change(host, admin, rev + 1, c.validate_connector, checks=checks)
    _change(host, admin, rev + 2, c.approve_connector)


def test_rights_defaults_and_independence():
    """EX-50A-02, EX-50A-04(a), EX-50A-05 [SYNTHETIC-UNIT]."""
    for policy in ({}, {"display": "yes"}, {"display": 1}, {"display": None}):
        assert not c.ConnectorRights.from_policy(policy).display
        legacy = edition_rights._licence_rights(edition_rights._component("old", "run"), policy)
        assert {key for key, value in legacy.items() if value is True} == {"display"}
    edition = dict(display=True, process=True, quote=True, export=True, redistribute=True)
    intersect = c.intersect_connector_and_edition_rights
    mapped = dict(retention="retention_allowed", onward_distribution="redistribute")
    for right in ("retention", "quote", "export", "onward_distribution"):
        flags = c.ConnectorRights(**{right: True})
        result = intersect(flags, edition, now=NOW, retention_expires_at=None)
        assert {key for key, value in result.items() if value} == {mapped.get(right, right)}


def test_version_narrowing_for_existing_pin(registry):
    """EX-50A-03, EX-50A-04(a), EX-50A-05 [CONTROLLED-OFFLINE-FIXTURE]."""
    host, admin, _ = registry
    _approve(host, admin, fields=(FIELD | {"rights_override": {"quote": False}},))
    pin = dict(connector_id="series", descriptor_version=1, field_id="spread")
    assert c.effective_connector_rights(host, now=NOW, **pin).model_processing
    rights = RIGHTS | {"model_processing": False, "retention_expires_at": NOW.isoformat()}
    _approve(host, admin, 3, version=2, rights=rights)
    at_expiry = c.effective_connector_rights(host, now=NOW, **pin)
    assert at_expiry.display and not at_expiry.retention and not at_expiry.quote
    with pytest.raises(c.ConnectorRefused, match="model_processing_not_permitted"):
        at_expiry.require("model_processing")
    assert c.effective_connector_rights(host, now=NOW - timedelta(seconds=1), **pin).retention


def test_direct_refusals(registry):
    """EX-50A-05, EX-50A-07 [CONTROLLED-OFFLINE-FIXTURE]."""
    host, admin, reader = registry
    for mutate in (c.register_connector, c.approve_connector, c.suspend_connector):
        with pytest.raises(c.ConnectorForbidden):
            _change(host, reader, 0, mutate)
    fields = [FIELD | {"rights_override": {"quote": True}}]
    invalid = {
        "invalid_credential_binding": dict(credential_binding_name="sk-live-secret"),
        "invalid_rights_override": dict(rights=RIGHTS | {"quote": False}, fields=fields),
        "invalid_dimensions": dict(supported_dimensions={"operatorContact": "desk@example.test"}),
    }
    for code, values in invalid.items():
        with pytest.raises(c.ConnectorRefused, match=code):
            _change(host, admin, 0, c.register_connector, definition=DEFINITION | values)
    assert c.list_connectors_admin(host, admin) == []
    assert host.execute("SELECT count(*) FROM connector_audit_ops").fetchone() == (0,)


def test_readonly_preview_staleness_and_replay(registry, tmp_path):
    """EX-50A-10 [CONTROLLED-OFFLINE-FIXTURE]."""
    host, admin, reader = registry
    _approve(host, admin)
    with closing(open_host_private(tmp_path / "host", read_only=True)) as ro:
        preview = c.preview_connector_impact(ro, connector_id="series", action="suspend")
        assert preview["currentRev"] == 3 and ro.total_changes == 0
    _change(host, admin, 3, c.suspend_connector)
    (view,) = c.list_connectors_analyst(host, reader)
    assert view["freshness"] == "unavailable" and "credentialBindingName" not in view
    request = dict(action="apply_repair", reason="Fix", operation_id="repair")
    with pytest.raises(c.ConnectorConflict, match="This source has changed") as stale:
        _change(host, admin, 3, c.apply_connector_repair, **request)
    assert (stale.value.status, stale.value.code) == (409, "stale_preview")
    result = _change(host, admin, 4, c.apply_connector_repair, **request)
    assert (result["rev"], result["invalidationSeq"]) == (5, 3)
    replay = dict(result, replayed=True)
    assert _change(host, admin, 4, c.apply_connector_repair, **request) == replay
    with pytest.raises(c.ConnectorConflict, match="operation_conflict"):
        _change(host, admin, 4, c.apply_connector_repair, **(request | {"reason": "Changed"}))
    assert host.execute("SELECT count(*) FROM connector_audit_ops").fetchone() == (5,)
