import hashlib
import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta, tzinfo
from functools import partial

import pytest
from test_iq_40d_schema_lineage import _edition, iq_path
from test_iq_50a_schema_migration import _INSERT_OBSERVATION, _write_authority

from deploy_workflow.accounts import invites, store
from deploy_workflow.iq import connectors as c
from deploy_workflow.iq import edition_rights, install
from deploy_workflow.storage_core.external_authority import (
    AUTHORITY_ENV,
    Authority,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import open_host_private

__all__ = ["iq_path"]
NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
_LIFECYCLE_EXPIRY = NOW + timedelta(seconds=1)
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
def registry(tmp_path, monkeypatch):
    monkeypatch.delenv(AUTHORITY_ENV, raising=False)
    with closing(store.open_db(tmp_path / "accounts")) as accounts:
        admin = store.ensure_local_admin(accounts, "Registry Admin", now=NOW)
        reader, _ = invites.create_account(
            accounts, name="Reader", email="reader@example.test", profile_type="analyst", now=NOW
        )
    with closing(open_host_private(tmp_path / "host")) as host:
        yield host, reader, partial(_change, host, admin), admin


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
    host, reader, change, admin = registry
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
    hidden(c.validate_connector, 1, checks=_checks(admin.id, "retention"))
    hidden(c.approve_connector, 2)
    assert "hidden" not in {item["connectorId"] for item in c.list_connectors_analyst(host, reader)}
    _error(c.ConnectorNotFound, (404, "unavailable"), lookup, connector_id="hidden")


def test_picker_projects_rights_only_for_restricted_fields(registry):
    host, reader, change, admin = registry
    override = {"quote": False, "export": False}
    restricted = FIELD | {
        "field_id": "restricted",
        "label": "Restricted",
        "rights_override": override,
    }
    hidden = FIELD | {"field_id": "hidden", "rights_override": {"display": False}}
    change(c.register_connector, 0, definition=DEFINITION | {"fields": [FIELD, restricted, hidden]})
    change(c.validate_connector, 1, checks=_checks(admin.id))
    change(c.approve_connector, 2)

    (projection,) = c.list_connectors_analyst(host, reader)
    assert projection["rights"] == RIGHTS
    fields = {field["fieldId"]: field for field in projection["fields"]}
    spread = {"fieldId": "spread", "label": "Spread", "unit": "bp", "limitations": ""}
    assert fields == {
        "spread": spread,
        "restricted": spread
        | {"fieldId": "restricted", "label": "Restricted", "rights": RIGHTS | override},
    }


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


def _check_preview_and_authority(iq_path, host, admin, audience, lookup):
    with install.connect(iq_path) as iq, iq, host:
        _edition(iq, 41, None, "draft")
        stamp = NOW.isoformat()
        host.execute(_INSERT_OBSERVATION, ("v1", "spread", "4.25", stamp, stamp, "fresh", stamp))
        pin = "INSERT INTO note_connector_pins VALUES (41, 'active', 1, 'obs', 'v1', ?, ?, ?)"
        host.execute(pin, ("current_basis", admin.id, stamp))
    host_ro = open_host_private(iq_path.parent / "host", read_only=True)
    with closing(host_ro) as ro, install.connect(iq_path, "ro") as iq:
        options = {"connector_id": "active", "action": "approve", "iq": iq, "actor": admin}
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
    host, reader, change, admin = registry
    actor_id = admin.id
    register = partial(change, c.register_connector)
    register(0, definition=DEFINITION | {"fields": [FIELD | {"rights_override": {"quote": False}}]})
    change(c.validate_connector, 1, checks=_checks(actor_id))
    change(c.approve_connector, 2)
    payload = {"value": "4.25", "label": "Spread", "excerpt": "marker", "filter": ["active"]}
    context = {"connector_id": "active", "actor": reader, "now": NOW}
    project = partial(
        c.project_connector_for_model, host, field_id="spread", descriptor_version=1, **context
    )
    _error(c.ConnectorRefused, (403, "invalid_model_payload"), project, payload=payload)
    safe_payload = {"value": "4.25", "label": "Spread"}
    assert project(payload=safe_payload) == safe_payload
    register(3, definition=DEFINITION | {"version": 2, "rights": dict.fromkeys(RIGHTS, False)})
    change(c.suspend_connector, 4)
    repair = partial(change, c.apply_connector_repair, 5, action="apply_repair", reason="Restore")
    _error(c.ConnectorRefused, (422, "invalid_transition"), repair, target_version=2)
    assert repair()["activeVersion"] == 1
    expiry = {"model_processing": False, "retention_expires_at": NOW.isoformat()}
    current = DEFINITION | {"version": 3, "rights": RIGHTS | expiry}
    register(6, definition=current)
    validate = partial(change, c.validate_connector, 7, clock=lambda: NOW)
    retention_check = _checks(actor_id, "retention")
    _error(c.ConnectorRefused, (422, "validation_check_mismatch"), validate, checks=retention_check)
    validate(checks=_checks(actor_id))
    audience = {"scope": "named_accounts", "account_ids": [actor_id], "issuer_ids": ["issuer"]}
    register(8, definition=current | {"version": 4, "audience": audience})
    assert change(c.approve_connector, 9, clock=lambda: NOW)["activeVersion"] == 3
    lookup = partial(c.lookup_connector_analyst, host, **context)
    assert lookup()["displayName"] == "Series"
    _error(
        c.ConnectorRefused, (403, "model_processing_not_permitted"), project, payload=safe_payload
    )
    pin = partial(c.effective_connector_rights, host, connector_id="active", field_id="spread")
    rights = pin(descriptor_version=1, now=NOW)
    assert rights.display and not (rights.retention or rights.quote or rights.model_processing)
    _error(c.ConnectorNotFound, (404, "unavailable"), pin, descriptor_version=2, now=NOW)
    change(c.validate_connector, 10, checks=_checks(actor_id), clock=lambda: NOW)
    _check_preview_and_authority(iq_path, host, admin, audience, lookup)
    change(c.suspend_connector, 11, clock=lambda: NOW)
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


def _stage(change, actor, rev, definition):
    change(c.register_connector, rev, definition=definition)
    issuer = next(iter(definition["audience"]["issuer_ids"]), None)
    checks = tuple(item | {"issuer_id": issuer} for item in _checks(actor.id))
    clock = (lambda: NOW) if "retention_expires_at" in definition["rights"] else None
    change(c.validate_connector, rev + 1, checks=checks, clock=clock)


def test_default_live_authority_controls_all_analyst_paths_and_activation(
    registry, tmp_path, monkeypatch
):
    host, analyst, change, admin = registry
    _stage(change, admin, 0, DEFINITION)
    path = tmp_path / "authority.json"
    monkeypatch.setenv(AUTHORITY_ENV, str(path))
    approve = partial(change, c.approve_connector, 2)
    _error(c.ConnectorUnavailable, (503, "unavailable"), approve)
    _write_authority(path, dated_at="2025-01-01T00:00:00Z", suspended_connectors=["active"])
    _error(c.ConnectorRefused, (422, "invalid_transition"), approve)
    _write_authority(path, dated_at="2025-01-01T00:00:00Z")
    approve()
    common = {"connector_id": "active", "actor": analyst, "now": NOW}
    field = {"field_id": "spread", "descriptor_version": 1}
    listing = partial(c.list_connectors_analyst, host, analyst)
    lookup = partial(c.lookup_connector_analyst, host, **common)
    project = partial(
        c.project_connector_for_model, host, payload={"value": "4.25"}, **common, **field
    )
    rights = partial(c.effective_connector_rights, host, connector_id="active", now=NOW, **field)
    assert listing() == [lookup()]
    assert project() == {"value": "4.25"} and rights().retention
    assert listing(outside=(tmp_path / "separate",)) == [lookup()]
    _error(c.ConnectorUnavailable, (503, "unavailable"), listing, outside=(tmp_path,))
    _write_authority(path, dated_at="2025-01-01T00:00:00Z", suspended_connectors=["active"])
    assert listing() == [] and rights() == c.ConnectorRights()
    for read in (lookup, project):
        _error(c.ConnectorNotFound, (404, "unavailable"), read)
    repair = partial(change, c.apply_connector_repair, 3, action="apply_repair", reason="Repair")
    _error(c.ConnectorRefused, (422, "invalid_transition"), repair)
    path.write_text("invalid JSON", encoding="utf-8")
    for read in (listing, lookup, project, rights, repair):
        _error(c.ConnectorUnavailable, (503, "unavailable"), read)


def test_reader_denied_and_impact_requires_admin_before_store_access(registry, iq_path, tmp_path):
    host, analyst, change, admin = registry
    _stage(change, admin, 0, DEFINITION)
    change(c.approve_connector, 2)
    with closing(store.open_db(tmp_path / "accounts")) as accounts:
        reader, _ = invites.create_account(
            accounts,
            name="Read Only",
            email="read-only@example.test",
            profile_type="reader",
            now=NOW,
        )
    assert reader.profile_type == "reader"
    for read in (
        partial(c.list_connectors_analyst, host, reader),
        partial(c.lookup_connector_analyst, host, actor=reader, connector_id="active"),
        partial(
            c.project_connector_for_model, host, actor=reader, connector_id="active", payload={}
        ),
    ):
        _error(c.ConnectorNotFound, (404, "unavailable"), read)
    with install.connect(iq_path) as iq:
        statements = []
        iq.set_trace_callback(statements.append)
        host.set_trace_callback(statements.append)
        _error(
            c.ConnectorForbidden,
            (403, "forbidden"),
            c.preview_connector_impact,
            host,
            connector_id="active",
            action="apply_repair",
            actor=analyst,
            iq=iq,
        )
        assert statements == []


def test_private_issuer_checks_entitlement_and_revocation(registry, tmp_path, monkeypatch):
    host, analyst, change, admin = registry
    audience = {"scope": "private_issuer", "account_ids": [], "issuer_ids": ["issuer"]}
    _stage(change, admin, 0, DEFINITION | {"audience": audience})
    change(c.approve_connector, 2)
    path = tmp_path / "authority.json"
    monkeypatch.setenv(AUTHORITY_ENV, str(path))
    _write_authority(path, dated_at="2025-01-01T00:00:00Z", revoked_grants=[])
    lookup = partial(c.lookup_connector_analyst, host, actor=analyst, connector_id="active")
    listing = partial(c.list_connectors_analyst, host, analyst)
    project = partial(
        c.project_connector_for_model,
        host,
        actor=analyst,
        connector_id="active",
        field_id="spread",
        descriptor_version=1,
        payload={"value": "4.25"},
    )
    denied_scopes = (
        {},
        {"issuer_id": "issuer"},
        {"issuer_id": "other", "entitled_issuers": {"other"}},
    )
    for denied in denied_scopes:
        assert listing(**denied) == []
        for read in (lookup, project):
            _error(c.ConnectorNotFound, (404, "unavailable"), read, **denied)
    allowed = {"issuer_id": "issuer", "entitled_issuers": {"issuer"}}
    assert listing(**allowed) == [lookup(**allowed)]
    assert project(**allowed) == {"value": "4.25"}
    revoked = [{"actor_id": analyst.id, "issuer_id": "id:ISSUER"}]
    _write_authority(path, dated_at="2025-01-01T00:00:00Z", revoked_grants=revoked)
    assert listing(**allowed) == []
    for read in (lookup, project):
        _error(c.ConnectorNotFound, (404, "unavailable"), read, **allowed)


@pytest.mark.parametrize("remove", [False, True], ids=["narrowed", "removed"])
def test_field_overrides_meet_across_versions_and_preview_reports_delta(registry, remove):
    host, analyst, change, admin = registry
    pinned_field = FIELD | {"rights_override": {"quote": False}}
    _stage(change, admin, 0, DEFINITION | {"fields": [pinned_field]})
    change(c.approve_connector, 2)
    narrowed = {"display": False, "export": False, "model_processing": False}
    fields = [] if remove else [FIELD | {"rights_override": narrowed}]
    _stage(change, admin, 3, DEFINITION | {"version": 2, "fields": fields})
    preview = c.preview_connector_impact(host, actor=admin, connector_id="active", action="approve")
    old_field = RIGHTS | {"quote": False}
    assert preview["permissionDelta"] == {
        "fields": {"spread": {"before": old_field, "after": None if remove else RIGHTS | narrowed}}
    }
    _set_freshness(host)
    change(c.approve_connector, 5)
    assert _freshness(host) == (None, None, None)
    rights = c.effective_connector_rights(
        host, connector_id="active", descriptor_version=1, field_id="spread", now=NOW
    )
    expected = {} if remove else {"retention": True, "onward_distribution": True}
    assert rights == c.ConnectorRights(**expected)
    _error(
        c.ConnectorRefused,
        (403, "model_processing_not_permitted"),
        c.project_connector_for_model,
        host,
        connector_id="active",
        actor=analyst,
        descriptor_version=1,
        field_id="spread",
        payload={"value": "4.25"},
        now=NOW,
    )


def _set_freshness(host):
    sql = """UPDATE connector_state
             SET last_success_at = ?, last_error_at = ?, last_error_code = ?"""
    with host:
        host.execute(sql, (NOW.isoformat(), NOW.isoformat(), "old_error"))


def _freshness(host):
    return host.execute(
        "SELECT last_success_at, last_error_at, last_error_code FROM connector_state"
    ).fetchone()


def test_model_projection_requires_unexpired_retention_and_one_safe_field(registry):
    host, analyst, change, admin = registry
    rights = RIGHTS | {"retention_expires_at": NOW.isoformat()}
    _stage(change, admin, 0, DEFINITION | {"rights": rights})
    change(c.approve_connector, 2, clock=lambda: NOW)
    project = partial(c.project_connector_for_model, host, connector_id="active", actor=analyst)
    field = {"field_id": "spread", "descriptor_version": 1}
    value = {"value": "0.00"}
    before = NOW.replace(hour=11)
    assert project(payload=value, now=before, **field) == value
    invalid = (["0.00"], value | {"other": "secret"}, {"value": {"other": "secret"}})
    for payload in invalid:
        _error(
            c.ConnectorRefused,
            (403, "invalid_model_payload"),
            project,
            payload=payload,
            now=before,
            **field,
        )
    denied = (403, "model_processing_not_permitted")
    _error(c.ConnectorRefused, denied, project, payload=value, now=before)
    _error(c.ConnectorRefused, denied, project, payload=value, now=NOW, **field)


@pytest.mark.parametrize("expiring_version", [1, 2])
def test_model_projection_uses_live_time_for_both_policies(registry, expiring_version):
    host, analyst, change, admin = registry
    expiry = NOW + timedelta(seconds=1)
    expiring_rights = RIGHTS | {"retention_expires_at": expiry.isoformat()}
    for version in (1, 2):
        rights = expiring_rights if version == expiring_version else RIGHTS
        definition = DEFINITION | {"version": version, "rights": rights}
        rev = (version - 1) * 3
        _stage(change, admin, rev, definition)
        clock = (lambda: NOW) if version == expiring_version else None
        change(c.approve_connector, rev + 2, clock=clock)

    project = partial(
        c.project_connector_for_model,
        host,
        connector_id="active",
        actor=analyst,
        now=NOW,
        field_id="spread",
        descriptor_version=1,
        payload={"value": "0.00"},
    )
    assert project(authority=Authority("before", 7, NOW, frozenset())) == {"value": "0.00"}
    _error(
        c.ConnectorRefused,
        (403, "model_processing_not_permitted"),
        project,
        authority=Authority("at-expiry", 7, expiry, frozenset()),
    )


def test_validate_uses_rights_and_audit_time_after_write_lock(registry):
    host, _, change, admin = registry
    rights = RIGHTS | {"retention_expires_at": _LIFECYCLE_EXPIRY.isoformat()}
    change(c.register_connector, 0, definition=DEFINITION | {"rights": rights})

    def clock() -> datetime:
        assert host.in_transaction
        return _LIFECYCLE_EXPIRY

    validate = partial(change, c.validate_connector, 1, clock=clock)
    before = install.table_digests(host)
    _error(
        c.ConnectorRefused,
        (422, "validation_check_mismatch"),
        validate,
        checks=_checks(admin.id, "retention"),
    )
    assert install.table_digests(host) == before
    allowed, _ = _checks(admin.id)
    expired = allowed | {"right": "retention", "permitted": False}
    assert validate(checks=(allowed, expired))["status"] == "validated"
    sql = "SELECT recorded_at FROM connector_audit_ops WHERE operation_id = 'op-1'"
    assert host.execute(sql).fetchone() == (_LIFECYCLE_EXPIRY.isoformat(),)


def test_direct_validate_defaults_to_post_lock_time(registry, monkeypatch):
    host, _, change, admin = registry
    rights = RIGHTS | {"retention_expires_at": _LIFECYCLE_EXPIRY.isoformat()}
    change(c.register_connector, 0, definition=DEFINITION | {"rights": rights})

    def after_lock() -> datetime:
        assert host.in_transaction
        return _LIFECYCLE_EXPIRY

    monkeypatch.setattr(c, "_utc_now", after_lock, raising=False)
    before = install.table_digests(host)
    with pytest.raises(c.ConnectorRefused) as caught:
        c.validate_connector(
            host,
            actor=admin,
            connector_id="active",
            expected_rev=1,
            operation_id="validate-at-expiry",
            now=NOW,
            checks=_checks(admin.id, "retention"),
        )
    assert (caught.value.status, caught.value.code) == (422, "validation_check_mismatch")
    assert install.table_digests(host) == before


def test_direct_suspend_defaults_to_post_lock_audit_time(registry, monkeypatch):
    host, _, change, admin = registry
    rights = RIGHTS | {"retention_expires_at": _LIFECYCLE_EXPIRY.isoformat()}
    _stage(change, admin, 0, DEFINITION | {"rights": rights})
    change(c.approve_connector, 2, clock=lambda: NOW)

    def after_lock() -> datetime:
        assert host.in_transaction
        return _LIFECYCLE_EXPIRY

    monkeypatch.setattr(c, "_utc_now", after_lock, raising=False)
    result = c.suspend_connector(
        host, actor=admin, connector_id="active", expected_rev=3, operation_id="suspend", now=NOW
    )
    assert result["status"] == "suspended"
    sql = "SELECT recorded_at FROM connector_audit_ops WHERE operation_id = 'suspend'"
    assert host.execute(sql).fetchone() == (_LIFECYCLE_EXPIRY.isoformat(),)


@pytest.mark.parametrize(
    "scenario",
    [
        ("apply_repair", "clock"),
        ("apply_repair", "authority"),
        ("apply_repair", "default"),
        ("suspend", "clock"),
        ("suspend", "default"),
    ],
)
def test_reviewed_repair_uses_time_after_both_locks(registry, iq_path, monkeypatch, scenario):
    host, _, change, admin = registry
    action, _ = scenario
    rights = RIGHTS | {"retention_expires_at": _LIFECYCLE_EXPIRY.isoformat()}
    expiring = DEFINITION | {"rights": rights}
    _stage(change, admin, 0, expiring if action == "suspend" else DEFINITION)
    clock = (lambda: NOW) if action == "suspend" else None
    change(c.approve_connector, 2, clock=clock)
    if action == "apply_repair":
        _stage(change, admin, 3, expiring | {"version": 2})
    host_path = host.execute("PRAGMA database_list").fetchone()[2]
    with install.connect(iq_path) as iq, closing(sqlite3.connect(host_path)) as blocker:
        _assert_repair_time_under_locks(registry, iq, blocker, monkeypatch, scenario)


def _repair_timing(
    time_source: str, decision_time: Callable[[], datetime], monkeypatch: pytest.MonkeyPatch
) -> dict[str, Callable[[], datetime] | Callable[[], Authority]]:
    if time_source == "clock":
        return {"clock": decision_time}
    if time_source == "authority":
        return {
            "clock": lambda: NOW,
            "authority": lambda: Authority("live", 7, decision_time(), frozenset()),
        }

    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            assert tz is UTC
            return decision_time()

    monkeypatch.setattr(c, "datetime", Clock)
    return {}


def _assert_repair_time_under_locks(registry, iq, blocker, monkeypatch, scenario):
    host, _, change, admin = registry
    action, time_source = scenario
    expiry = _LIFECYCLE_EXPIRY
    scope = {"connector_id": "active", "actor": admin, "action": action, "iq": iq}
    preview = partial(c.preview_connector_impact, host, **scope)
    reviewed = preview(now=NOW)
    later = preview(now=expiry)
    changed, unchanged = (reviewed, later) if action == "suspend" else (later, reviewed)
    assert changed["permissionDelta"]["retention"] == {"before": True, "after": False}
    assert "retention" not in unchanged["permissionDelta"]
    at = NOW

    def after_wait(sql):
        nonlocal at
        if sql == "BEGIN IMMEDIATE":
            at = expiry
            blocker.rollback()

    def decision_time() -> datetime:
        assert iq.in_transaction and host.in_transaction
        return at

    timing = _repair_timing(time_source, decision_time, monkeypatch)
    expected_rev = 3 if action == "suspend" else 5
    repair = partial(
        change,
        c.apply_connector_repair,
        expected_rev,
        action=action,
        reason="Reviewed",
        iq=iq,
        **timing,
    )
    before = install.table_digests(host), install.table_digests(iq)
    writes = host.total_changes, iq.total_changes
    blocker.execute("BEGIN IMMEDIATE")
    host.set_trace_callback(after_wait)
    try:
        _error(
            c.ConnectorConflict,
            (409, "stale_preview"),
            repair,
            expected_impact_digest=reviewed["impactDigest"],
        )
        assert at == expiry
        assert (install.table_digests(host), install.table_digests(iq)) == before
        assert (host.total_changes, iq.total_changes) == writes
        result = repair(expected_impact_digest=later["impactDigest"])
        expected = ("suspended", 1) if action == "suspend" else ("approved", 2)
        assert (result["status"], result["activeVersion"]) == expected
    finally:
        host.set_trace_callback(None)
    sql = "SELECT recorded_at FROM connector_audit_ops WHERE operation_id = ?"
    assert host.execute(sql, (f"op-{expected_rev}",)).fetchone() == (expiry.isoformat(),)


@pytest.mark.parametrize("connector", [" ", "\t", " active", "active "])
def test_external_authority_rejects_noncanonical_connector_ids(tmp_path, connector):
    path = tmp_path / "authority.json"
    _write_authority(path, suspended_connectors=[connector])
    with pytest.raises(AuthorityUnavailableError):
        read_authority(authority_path=path, clock=lambda: NOW)


@pytest.mark.parametrize("connector_id", [" active", "active ", "active\t"])
def test_registration_rejects_padded_connector_ids(registry, connector_id):
    host, _, change, _ = registry
    before = install.table_digests(host)
    _error(
        c.ConnectorRefused,
        (422, "invalid_operation"),
        change,
        c.register_connector,
        0,
        connector_id=connector_id,
        definition=DEFINITION,
    )
    assert install.table_digests(host) == before


def test_repair_binds_note_status_and_records_reason(registry, iq_path):
    host, _, change, admin = registry
    _stage(change, admin, 0, DEFINITION)
    change(c.approve_connector, 2)
    _stage(change, admin, 3, DEFINITION | {"version": 2})
    _set_freshness(host)
    change(c.suspend_connector, 5)
    assert _freshness(host) == (NOW.isoformat(), NOW.isoformat(), "old_error")
    _error(c.ConnectorRefused, (422, "invalid_transition"), change, c.approve_connector, 6)
    with install.connect(iq_path) as iq, iq, host:
        _edition(iq, 41, None, "draft")
        stamp = NOW.isoformat()
        host.execute(_INSERT_OBSERVATION, ("v1", "spread", "4.25", stamp, stamp, "fresh", stamp))
        host.execute(
            "INSERT INTO note_connector_pins VALUES (41, 'active', 1, 'obs', 'v1', ?, ?, ?)",
            ("current_basis", admin.id, stamp),
        )
    with install.connect(iq_path) as iq:
        preview = partial(
            c.preview_connector_impact,
            host,
            actor=admin,
            connector_id="active",
            action="apply_repair",
            iq=iq,
            now=NOW,
        )
        first = preview()
        delta = {right: {"before": False, "after": True} for right in RIGHTS}
        delta["fields"] = {"spread": {"before": dict.fromkeys(RIGHTS, False), "after": RIGHTS}}
        expected = ("active", 2, "apply_repair", [{"noteId": 41, "status": "draft"}], delta)
        encoded = json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()
        assert first["impactDigest"] == hashlib.sha256(encoded).hexdigest()
        assert first == preview()
        assert preview(target_version=1)["impactDigest"] != first["impactDigest"]
        with iq:
            iq.execute("UPDATE research_notes SET status = 'in_review' WHERE idea_id = 41")
        updated = preview()
        assert updated["currentRev"] == first["currentRev"] == 6
        assert updated["affectedItems"] == [{"noteId": 41, "status": "in_review"}]
        repair = partial(
            change, c.apply_connector_repair, 6, action="apply_repair", reason="New feed", iq=iq
        )
        _error(
            c.ConnectorConflict,
            (409, "stale_preview"),
            repair,
            expected_impact_digest=first["impactDigest"],
        )
        result = repair(expected_impact_digest=updated["impactDigest"])
        assert result["activeVersion"] == 2 and "reason" not in result
        assert repair(expected_impact_digest=updated["impactDigest"]) == result | {"replayed": True}
    assert _freshness(host) == (None, None, None)
    sql = """SELECT json_extract(result_json, '$.reason')
             FROM connector_audit_ops WHERE operation_id = 'op-6'"""
    assert host.execute(sql).fetchone() == ("New feed",)


@pytest.mark.parametrize(
    "bad",
    [
        {"approved_endpoints": ("https://example.test",)},
        {"approved_endpoints": [None]},
        {"approved_endpoints": ["http://example.test"]},
        {"approved_endpoints": ["https://user:password@example.test"]},
        {"approved_endpoints": ["https://example.test?%61pi_key=value"]},
        {"approved_endpoints": ["https://example.test?access_token"]},
        {"approved_endpoints": ["https://example.test?sig=abc"]},
        {"approved_endpoints": ["https://example.test?sv=2024-01-01&sig=xyz"]},
        {"approved_endpoints": ["https://example.test?X-Amz-Signature=deadbeef"]},
        {"approved_endpoints": ["https://example.test?api_key=123"]},
        {"approved_endpoints": ["https://example.test?format=json"]},
        {"approved_endpoints": ["https://example.test#"]},
        {"audience": DEFINITION["audience"] | {"unexpected": True}},
        {"rights": RIGHTS | {"unexpected": True}},
        {"operator_name": []},
        {"max_age_seconds": 2**63},
        {"fields": [None]},
        {"fields": [{key: value for key, value in FIELD.items() if key != "scale"}]},
        {"fields": [FIELD | {"rights_overide": {"retention": False}}]},
    ],
)
def test_definition_shape_refused_before_sql(registry, bad):
    host, _, change, _ = registry
    statements = []
    host.set_trace_callback(statements.append)
    _error(
        c.ConnectorRefused,
        (422, "invalid_definition"),
        change,
        c.register_connector,
        0,
        definition=DEFINITION | bad,
    )
    assert statements == []


@pytest.mark.parametrize("bad", [None, [None], [{}], [{"right": "display", "permitted": True}]])
def test_check_shape_refused_before_sql(registry, bad):
    host, _, change, _ = registry
    change(c.register_connector, 0, definition=DEFINITION)
    statements = []
    host.set_trace_callback(statements.append)
    validate = partial(change, c.validate_connector, 1, checks=bad)
    _error(c.ConnectorRefused, (422, "invalid_definition"), validate)
    assert statements == []
