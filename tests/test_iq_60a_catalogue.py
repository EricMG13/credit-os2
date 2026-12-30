"""EX-60A-01, 04, 06 and 07 against SQLite and the shipped validator."""

import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from sqlite3 import Connection
from typing import Any, cast

import pytest
from test_iq_50a_registry_rights import DEFINITION
from test_iq_60a_validation import app

from deploy_workflow.accounts.store import Account
from deploy_workflow.iq import app_store, app_templates
from deploy_workflow.iq.app_catalogue import load_app_catalogue, public_catalogue_projection
from deploy_workflow.iq.app_validator import AppCatalogue, validate_app_definition
from deploy_workflow.iq.connectors import ConnectorNotFound, register_connector
from deploy_workflow.storage_core.external_authority import (
    Authority,
    AuthorityUnavailableError,
    read_authority,
)
from deploy_workflow.storage_core.host_private import open_host_private

__all__ = ["app"]

NOW = datetime(2026, 12, 29, 15, tzinfo=UTC)
STAMP = NOW.isoformat()
ALICE = Account(10, "alice", "Alice", "alice@example.test", None, None, "analyst", NOW, False)
BOB = replace(ALICE, id=11, identity_key="bob")
AUTH = Authority("catalogue-fixture", 0, NOW, frozenset())
A, B, C = "a" * 64, "b" * 64, "c" * 64
RIGHTS = dict.fromkeys(("display", "model_processing", "retention", "quote", "export"), True)
RIGHTS["onward_distribution"] = False
PUBLIC = {"scope": "all_analysts", "account_ids": [], "issuer_ids": []}
PRIVATE = {"scope": "private_issuer", "account_ids": [10], "issuer_ids": ["ID:Acme"]}
NAMED = {"scope": "named_accounts", "account_ids": [10], "issuer_ids": []}
GRANT = "INSERT INTO deal_entitlements VALUES (?, ?, 'private_read', NULL, ?)"
UNKNOWN = (
    b'{"code":"unknown_field","path":"blocks[1].capabilityPin",'
    b'"message":"Capability or field is unavailable in the approved catalogue."}'
)


def _version(db: Connection, connector: str, version: int = 1, **overrides: Any) -> None:
    fixture = {"audience": PUBLIC, "rights": RIGHTS, "action": "approve"} | overrides
    audience, rights = json.dumps(fixture["audience"]), json.dumps(fixture["rights"])
    binding = fixture.get("binding", "OLD_KEY_V1")
    db.execute(
        """INSERT INTO connector_versions VALUES (?, ?, 'Spread catalogue', 'Operator',
           'ops@example.test', 'coverage_rv', '["file:///Users/operator/feed"]',
           ?, ?, ?, '[]', 60, 'as_of_date', ?, 100, ?)""",
        (connector, version, binding, A, audience, rights, STAMP),
    )
    receipt = json.dumps({"activeVersion": fixture.get("attested", version)})
    db.execute(
        "INSERT INTO connector_audit_ops VALUES (?, 100, ?, ?, ?, 0, ?, 'approved', ?, ?)",
        (connector, f"op-{version}", fixture["action"], B, version, receipt, STAMP),
    )


def _field(
    db: Connection, connector: str, version: int = 1, *, field: str = "oas_bps", **changes: Any
) -> None:
    fixture = {"label": "OAS", "digest": A, "scale": "1", "override": None} | changes
    ratio, spread = ("x", None, "ltm", "ratio"), ("bp", "USD", "point_in_time", "decimal")
    unit, currency, period, kind = ratio if field == "lev_x" else spread
    identity = connector, version, field, fixture["label"]
    dimensions = unit, fixture["scale"], currency, period, fixture.get("value_kind", kind)
    override = json.dumps(fixture["override"]) if fixture["override"] is not None else None
    db.execute(
        """INSERT INTO field_descriptors VALUES
           (?, ?, ?, ?, ?, ?, ?, ?, 'Definition', 'None', ?, ?, ?)""",
        (*identity, *dimensions, override, fixture["digest"]),
    )


def _state(db: Connection, connector: str, version: int = 1, status: str = "approved") -> None:
    db.execute(
        """INSERT INTO connector_state (connector_id, active_version, status, updated_at)
           VALUES (?, ?, ?, ?) ON CONFLICT(connector_id) DO UPDATE SET
           active_version = excluded.active_version, status = excluded.status""",
        (connector, version, status, STAMP),
    )


@pytest.fixture
def host(tmp_path: Path) -> Iterator[Connection]:
    with closing(open_host_private(tmp_path / "host")) as db:
        with db:
            _version(db, "conn_rv")
            _field(db, "conn_rv", label="OAS spread")
            _field(db, "conn_rv", field="lev_x", label="Leverage", digest=B)
            _state(db, "conn_rv")
        yield db


def _load(host: Connection, actor: Account = ALICE, auth: Authority = AUTH) -> AppCatalogue:
    return load_app_catalogue(host, actor=actor, authority=lambda: auth, now=NOW)


def _pin(app: dict[str, Any]) -> dict[str, Any]:
    return cast("dict[str, Any]", app["blocks"][1]["capabilityPin"])


def _refusal(app: dict[str, Any], catalogue: AppCatalogue) -> bytes:
    result = validate_app_definition(app, catalogue)
    assert not result.valid and not result.migration_preview
    assert len(result.refusals) == 1
    return json.dumps(asdict(result.refusals[0]), separators=(",", ":")).encode()


def test_read_only_projection(host: Connection, app: dict[str, Any], tmp_path: Path) -> None:
    trace: list[str] = []
    with closing(open_host_private(tmp_path / "host", read_only=True)) as reader:
        reader.set_trace_callback(trace.append)
        catalogue = _load(reader)
        result = validate_app_definition(app, catalogue)
        assert result.valid and result.execution_order == ("ctx", "m1", "m2", "cmp")
        assert reader.total_changes == 0 and not reader.in_transaction
    assert all("connector_observations" not in query for query in trace)
    projected = public_catalogue_projection(catalogue)
    (source,) = projected["capabilities"]
    assert source["connectorId"] == "conn_rv"
    assert source["freshness"] == "unavailable"
    assert source["activeVersion"] == 1
    assert [field["fieldId"] for field in source["fields"]] == ["lev_x", "oas_bps"]
    assert source["fields"][1]["rights"] == RIGHTS
    assert len(projected["blockKinds"]) == 10
    payload = json.dumps(projected, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert catalogue.catalogue_digest == sha256(payload.encode()).hexdigest()
    for secret in ("OLD_KEY_V1", "ops@example.test", "/Users/", "denied", "retry", "spend"):
        assert secret not in payload
    assert catalogue.credential_binding_names == frozenset({"OLD_KEY_V1"})
    unsafe = dict(app, suggestedText="OLD_KEY_V1")
    assert b'"code":"path_or_secret_forbidden"' in _refusal(unsafe, catalogue)
    request = {"connector_id": "conn_rv", "expected_rev": 1, "operation_id": "stage-oas"}
    definition = DEFINITION | {"version": 2, "credential_binding_name": "OAS"}
    admin = replace(ALICE, profile_type="admin")
    receipt = register_connector(host, actor=admin, definition=definition, now=NOW, **request)
    assert (receipt["activeVersion"], receipt["candidateVersion"]) == (1, 2)
    assert _load(host) == catalogue  # Includes the active fields and catalogue digest.
    host.execute("UPDATE connector_state SET last_success_at = ?", (STAMP,))
    fresh = _load(host)
    assert fresh.capabilities["conn_rv", "oas_bps"].freshness == "fresh"
    assert fresh.catalogue_digest != catalogue.catalogue_digest
    later = load_app_catalogue(host, actor=ALICE, authority=AUTH, now=NOW + timedelta(seconds=61))
    assert later.capabilities["conn_rv", "oas_bps"].freshness == "stale"


def test_history_attestation_and_diff_only_preview(host: Connection, app: dict[str, Any]) -> None:
    assert validate_app_definition(app, _load(host)).valid
    _field(host, "conn_rv", field="rotated", scale="OLD_KEY_V1")
    _version(host, "conn_rv", 2, action="apply_repair", binding="NEW_KEY_V2")
    _field(host, "conn_rv", 2, digest=C, scale="100")
    _field(host, "conn_rv", 2, field="rotated", digest=C)
    _field(host, "conn_rv", 2, field="copied", label="OLD_KEY_V1")
    _state(host, "conn_rv", 2)
    before = json.dumps(app)
    catalogue = _load(host)
    result = validate_app_definition(app, catalogue)
    assert not result.valid and result.refusals[0].code == "obsolete_capability_schema"
    assert result.migration_preview == (
        {
            "connectorId": "conn_rv",
            "fieldId": "oas_bps",
            "pinnedVersion": 1,
            "activeVersion": 2,
            "pinnedSchemaSha256": A,
            "activeSchemaSha256": C,
            "fieldChanges": {"scale": ["1", "100"]},
        },
    )
    assert json.dumps(app) == before
    assert ("conn_rv", 1, "oas_bps") in catalogue.historical
    _pin(app)["fieldId"] = "rotated"
    assert _refusal(app, catalogue) == UNKNOWN
    assert "OLD_KEY_V1" not in json.dumps(public_catalogue_projection(catalogue))
    _pin(app)["fieldId"] = "oas_bps"
    _version(host, "conn_rv", 3, action="validate")
    _field(host, "conn_rv", 3)
    _version(host, "conn_rv", 4)
    _field(host, "conn_rv", 4, digest=C, scale="100")
    _state(host, "conn_rv", 4)
    _pin(app)["descriptorVersion"] = 3
    assert _refusal(app, _load(host)) == UNKNOWN
    assert ("conn_rv", 3, "oas_bps") not in _load(host).historical


@pytest.mark.parametrize("binding", ["MV", "TITLE"])
def test_private_binding_does_not_change_public_catalogue(
    host: Connection, app: dict[str, Any], binding: str
) -> None:
    _field(host, "conn_rv", field="spread", label="MV spread")
    host.commit()
    before = _load(host)
    expected = validate_app_definition(app, before)
    assert expected.valid
    scope: app_store._Scope = {"actor": ALICE, "authority": AUTH, "now": NOW}
    instantiate = app_templates.instantiate_template
    template = "tpl-rv-challenge"
    initial = instantiate(host, template, app_id="starter_before", operation_id="before", **scope)
    saved = app_store.get_app(host, "starter_before", **scope)
    _version(host, "conn_priv", audience=PRIVATE, binding=binding)
    _field(host, "conn_priv")
    _state(host, "conn_priv")
    host.commit()
    after = _load(host)
    assert public_catalogue_projection(after) == public_catalogue_projection(before)
    bindings = before.credential_binding_names | {binding}
    assert after == replace(before, credential_binding_names=bindings)
    for key in ("whats-changed", "ll-2-loan-grid"):
        assert after.methods[key].method_version == "MV-1"
    assert validate_app_definition(app, after) == expected
    repeat = instantiate(host, template, app_id="starter_after", operation_id="after", **scope)
    expected_receipt = cast("dict[str, object]", initial["app"]) | {"appId": "starter_after"}
    assert repeat == initial | {"app": expected_receipt}
    assert app_store.get_app(host, "starter_after", **scope) == saved | {"appId": "starter_after"}
    assert validate_app_definition(app | {"purpose": "Remove expired MV-1 data."}, after).valid
    leak = validate_app_definition(app | {"purpose": f"Uses {binding} for access."}, after)
    assert not leak.valid and leak.refusals[0].code == "path_or_secret_forbidden"


@pytest.mark.parametrize("suffix", ["", "   "])
def test_blank_grant_denies_private_connector(host: Connection, suffix: str) -> None:
    _version(host, "c_empty", audience=PRIVATE | {"issuer_ids": ["ID:" + suffix]})
    _field(host, "c_empty")
    _state(host, "c_empty")
    host.execute(GRANT, ("id:" + suffix, ALICE.id, STAMP))
    assert ("c_empty", "oas_bps") not in _load(host).capabilities


def test_audiences_and_five_way_zero_existence(host: Connection, app: dict[str, Any]) -> None:
    for connector, audience, status, rights in (
        ("conn_priv", PRIVATE, "approved", RIGHTS),
        ("conn_draft", PUBLIC, "registered", RIGHTS),
        ("conn_nodisplay", PUBLIC, "approved", RIGHTS | {"display": False}),
        ("conn_named", NAMED, "suspended", RIGHTS),
        ("conn_retired", PUBLIC, "retired", RIGHTS),
        ("conn_unattested", PUBLIC, "approved", RIGHTS),
    ):
        action = "register" if connector == "conn_draft" else "approve"
        attested = True if connector == "conn_unattested" else 1
        _version(
            host, connector, audience=audience, rights=rights, action=action, attested=attested
        )
        _field(host, connector)
        _state(host, connector, status=status)
    host.execute(GRANT, ("acme", BOB.id, STAMP))
    hidden = {"conn_priv", "conn_draft", "conn_nodisplay", "conn_unattested"}
    for connector in hidden | {"conn_nope"}:
        _pin(app)["connectorId"] = connector
        assert _refusal(app, _load(host)) == UNKNOWN
    for connector in ("conn_priv", "conn_named"):
        _pin(app)["connectorId"] = connector
        assert _refusal(app, _load(host, BOB)) == UNKNOWN
    suspended = replace(AUTH, suspended_connectors=frozenset(hidden | {"conn_rv"}))
    public = {"conn_named", "conn_retired", "conn_rv"}
    assert _load(host, auth=suspended).unavailable_public_connectors == public
    for connector in public:
        _pin(app)["connectorId"] = connector
        assert b'"code":"unapproved_operation"' in _refusal(app, _load(host, auth=suspended))
    for connector in hidden:
        _pin(app)["connectorId"] = connector
        assert _refusal(app, _load(host, auth=suspended)) == UNKNOWN

    _pin(app)["connectorId"] = "conn_priv"
    host.execute(GRANT, ("acme", ALICE.id, STAMP))
    assert validate_app_definition(app, _load(host)).valid
    host.execute("DELETE FROM deal_entitlements WHERE user_id = 10")
    host.execute(GRANT, ("ID:ACME", ALICE.id, STAMP))
    assert validate_app_definition(app, _load(host)).valid
    revoked = replace(AUTH, revoked_grants=frozenset({(10, "Acme")}))
    assert _refusal(app, _load(host, auth=revoked)) == UNKNOWN
    assert _refusal(app, _load(host, auth=suspended)) == UNKNOWN


def test_field_rights_digests_and_metadata(host: Connection, app: dict[str, Any]) -> None:
    _version(host, "conn_rv", 2, rights=RIGHTS | {"retention_expires_at": STAMP})
    _field(host, "conn_rv", 2, override={"quote": False, "export": False})
    _field(host, "conn_rv", 2, field="hidden", override={"display": False})
    # Simulate legacy rows that bypassed the current schema's digest check.
    host.execute("PRAGMA ignore_check_constraints = ON")
    try:
        for field, digest in (
            ("nondigest", A + "\x00"),
            ("upper", A.upper()),
            ("blob", A.encode()),
        ):
            _field(host, "conn_rv", 2, field=field, digest=digest)
    finally:
        host.execute("PRAGMA ignore_check_constraints = OFF")
    _field(host, "conn_rv", 2, field="desk", label="Peer 3Y DM")
    _field(host, "conn_rv", 2, field="path", label="/Users/operator/feed")
    _state(host, "conn_rv", 2)
    fields = _load(host).capabilities
    assert set(fields) == {("conn_rv", "oas_bps")}
    expected = RIGHTS | {"retention": False, "quote": False, "export": False}
    assert asdict(fields["conn_rv", "oas_bps"].rights) == expected
    assert validate_app_definition(app, _load(host)).valid


def test_method_version_and_holds_are_live(host: Connection, app: dict[str, Any]) -> None:
    registry = "INSERT OR REPLACE INTO app_method_registry VALUES (?, ?, ?, 100, ?)"
    host.execute(registry, ("whats-changed", " ", "revoked", STAMP))
    unavailable = _load(host)
    assert "whats-changed" not in unavailable.methods
    assert b'"code":"method_unavailable"' in _refusal(app, unavailable)
    host.execute(registry, ("whats-changed", "MV-2", "verified", STAMP))
    catalogue = _load(host)
    ref = app["blocks"][2]["methodRef"]
    assert b'"code":"method_unverified"' in _refusal(app, catalogue)
    ref["methodVersion"] = "MV-2"
    assert validate_app_definition(app, catalogue).valid
    host.execute(registry, ("whats-changed", "MV-2", "revoked", STAMP))
    assert b'"code":"method_revoked"' in _refusal(app, _load(host))
    for method in ("document-grid", "ll-2-loan-grid"):
        host.execute(registry, (method, "MV-2", "verified", STAMP))
        ref["methodId"] = method
        catalogue = _load(host)
        assert catalogue.methods[method].verification_status == "held"
        assert not catalogue.methods[method].available
        assert b'"code":"method_unavailable"' in _refusal(app, catalogue)


def test_authority_failure_and_inactive_actor(host: Connection, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        load_app_catalogue(host, actor=ALICE, authority=AUTH, now=NOW.replace(tzinfo=None))
    for source in (None, lambda: read_authority(authority_path=tmp_path / "absent")):
        with pytest.raises(AuthorityUnavailableError):
            load_app_catalogue(host, actor=ALICE, authority=source, now=NOW)
    with pytest.raises(ConnectorNotFound):
        _load(host, replace(ALICE, disabled=True))
