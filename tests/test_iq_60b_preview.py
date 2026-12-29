# SQLite service checks for frozen preview examples EX-60B-01 through EX-60B-05.
import ast
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
import test_iq_60a_catalogue as fixture
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host

from deploy_workflow.iq import app_preview, app_store
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

__all__ = ["app", "host"]
SCOPE = {"actor": ALICE, "authority": AUTH, "now": NOW}
ISSUERS = ("issuer_a", "issuer_b", "issuer_c")
UNAVAILABLE_MESSAGE = "Unavailable under current access."
UNAVAILABLE = {"status": "unavailable", "message": UNAVAILABLE_MESSAGE, "rows": [], "warnings": []}


def _preview(host, issuers=ISSUERS[:1], *, bindings=None, **options):
    bound = {"issuers": list(issuers), "period": None, "cutoffDate": None} | (bindings or {})
    return app_preview.preview_app(host, bindings=bound, **(SCOPE | options))


def _save(db, app, key="rv_app"):
    app_store.create_app(db, key, definition=app, operation_id="save", expected_rev=0, **SCOPE)


def _approve(host, connector, version=1, *, audience=fixture.PUBLIC, **field):
    fixture._version(host, connector, version, audience=audience)
    fixture._field(host, connector, version, **field)
    fixture._state(host, connector, version)


def _record(host, issuer, value="180", **changes):
    sql = """INSERT INTO connector_observations VALUES (:connector, :version, :obs, :rev, 'oas_bps',
        :issuer, :raw, 'issuer', NULL, :period, 'Source', :value, 'Display', 'bp', '1', :currency,
        'Definition', 'None', :observed, :published, NULL, :ingested, 'UTC', :status, :created)"""
    times = dict.fromkeys(("observed", "published", "ingested", "created"), STAMP)
    keys = {"connector": "conn_rv", "version": 1, "obs": issuer, "issuer": issuer, "raw": issuer}
    values = {"value": value, "period": "2026", "status": "fresh", "currency": "USD", "rev": "r1"}
    host.execute(sql, keys | values | times | changes)


def test_cohort_read_only(host, app):
    with host:
        for issuer, value in zip(
            (*ISSUERS, "issuer_zero"), ["180", "220", "260", "0"], strict=True
        ):
            _record(host, issuer, value)
        _record(host, "issuer_prior", period="2025")
    writes = host.total_changes
    host.execute("PRAGMA query_only = ON")
    cases = [(ISSUERS, "220"), (ISSUERS[:2], None), (ISSUERS[:1] * 3, None)]
    cases.extend(((alias, *ISSUERS[:2]), None) for alias in ("ID:ISSUER_A", "  issuer_a  "))
    cases.extend([(("issuer_zero", *ISSUERS[1:]), "220"), (("issuer_prior", *ISSUERS[:2]), None)])
    for issuers, expected in cases:
        result = _preview(host, issuers, definition=app)
        assert result["completionStatus"] == "complete" and result["modelCalls"] == 0
        comparison = result["blocks"][-1]
        assert comparison["cohortMedian"] == expected
        assert all(row["status"] != "not_recorded" for row in comparison["rows"])
        warning = "Cohort median requires at least 3 comparable issuers."
        assert comparison["warnings"] == ([warning] if expected is None else [])
    assert host.total_changes == writes and not host.in_transaction
    for issuer in ("ID:", "id:  "):
        with pytest.raises(app_store.AppRefused, match="^invalid_request$"):
            _preview(host, (issuer,), definition=app)


@pytest.mark.parametrize("version", [1, 2])
def test_saved_switch_sparse_cutoff_and_latest_revision(host, app, version):
    app["defaultCutoffPolicy"] = "accepted_utc_inclusive"
    _save(host, app)
    later = (NOW + timedelta(hours=1)).isoformat()
    with host:
        _record(host, "issuer_a", ingested=later)
        _record(host, "issuer_b", "220")
        _record(host, "issuer_c", published=None)
        _record(host, "issuer_d", published=later)
    bound = {"app_id": "rv_app", "bindings": {"cutoffDate": STAMP, "period": "2026"}}
    block = _preview(host, ISSUERS[1:], **bound)["blocks"][1]
    assert block["status"] == "sparse"
    recorded, sparse = block["rows"]
    assert (recorded["issuerId"], recorded["valueText"]) == ("issuer_b", "220")
    assert (sparse["status"], sparse["displayText"]) == ("not_recorded", "Not recorded")
    users = ("issuer_a", "issuer_d", "issuer_sparse")
    rows = _preview(host, users, **bound)["blocks"][1]["rows"]
    assert [row["valueText"] for row in rows] == ["180", None, None]
    with host:
        fixture._version(host, "conn_rv", 2, action="register")
        fixture._field(host, "conn_rv", 2)
        _record(host, "issuer_a", version=version, rev="r2", status="withheld", created=later)
        _record(host, "issuer_naive", published=NOW.replace(tzinfo=None).isoformat())
    assert _preview(host, users, **bound)["blocks"][1:] == [UNAVAILABLE] * 3
    naive = _preview(host, ("issuer_naive",), **bound)["blocks"][1]["rows"][0]
    assert naive["status"] == "not_recorded" and naive["valueText"] is None


@pytest.mark.parametrize(("active", "age"), [(90, 75), (30, 45)])
def test_dual_freshness_and_null_display(host, app, active, age):
    _save(host, app)
    with host:
        version = """INSERT INTO connector_versions
            SELECT connector_id, 2, display_name, operator_name, operator_contact, source_class,
                   approved_endpoints_json, credential_binding_name, schema_sha256, audience_json,
                   supported_dimensions_json, ?, cutoff_policy, rights_json, created_by, created_at
            FROM connector_versions WHERE connector_id='conn_rv' AND version=1"""
        approval = """INSERT INTO connector_audit_ops VALUES
            ('conn_rv', 100, 'op-2', 'approve', ?, 0, 2, 'approved', '{"activeVersion":2}', ?)"""
        host.execute(version, (active,))
        host.execute(approval, (fixture.B, STAMP))
        fixture._field(host, "conn_rv", 2)
        fixture._state(host, "conn_rv", 2)
        _record(host, "issuer_a", observed=(NOW - timedelta(seconds=age)).isoformat())
        for letter, status in zip("bcd", ("missing", "incompatible", "fresh"), strict=True):
            _record(host, f"issuer_{letter}", None if status == "fresh" else "180", status=status)
        _record(host, "issuer_e", currency="EUR")
    rows = _preview(host, (*ISSUERS, "issuer_d", "issuer_e"), app_id="rv_app")["blocks"][1]["rows"]
    assert [r["status"] for r in rows] == [
        "stale",
        "missing",
        "incompatible",
        "fresh",
        "incompatible",
    ]
    assert all(row["valueText"] is row["displayText"] is None for row in rows[1:])


def test_private_preview_has_uniform_unavailability(host, app):
    source, issuer = "conn_dogwood", "dogwood_tiles"
    private = {"scope": "private_issuer", "account_ids": [], "issuer_ids": [issuer]}
    with host:
        _approve(host, source, audience=private, label="Dogwood Tiles Feed")
        host.execute(fixture.GRANT, ("ID:DOGWOOD_TILES", ALICE.id, STAMP))
        _record(host, issuer, connector=source)
        _record(host, issuer, connector=source, obs="raw-other", raw="other", period="2025")
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = source
    _save(host, app)
    scope = {"definition": app, "bindings": {"period": "2026"}}
    assert _preview(host, (issuer,), **scope)["blocks"][1]["rows"][0]["valueText"] == "180"
    denied = _preview(host, (issuer,), actor=BOB, **scope)
    assert _preview(host, (issuer,), simulate_restricted=True, **scope) == denied
    assert _preview(host, (issuer, "other"), **scope) == denied
    assert _preview(host, (issuer,), app_id="rv_app") == denied
    for key in ("rv_app", "unknown"):
        with pytest.raises(app_store.AppNotFound, match="^unavailable$"):
            _preview(host, app_id=key, actor=BOB)
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = "conn_nope"
    assert denied == _preview(host, (issuer,), **scope)
    assert denied["blocks"][1:] == [UNAVAILABLE] * 3
    assert (denied["completionStatus"], denied["completionLabel"]) == ("incomplete", "Not complete")
    assert all(word not in json.dumps(denied).lower() for word in ("dogwood", "oas_bps"))


@pytest.mark.parametrize("connector", ["conn_rv", "conn_named"])
@pytest.mark.parametrize("issuer", ["issuer_a", "raw_a"])
def test_preview_honors_issuer_revocation(host, app, connector, issuer):
    with host:
        if connector == "conn_named":
            _approve(host, connector, audience=fixture.NAMED)
        _record(host, "issuer_a", connector=connector, raw="raw_a")
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = connector
    auth = replace(AUTH, revoked_grants=frozenset({(ALICE.id, f"  ID: {issuer.upper()}  ")}))
    assert _preview(host, definition=app)["blocks"][1]["rows"][0]["valueText"] == "180"
    assert _preview(host, definition=app, authority=auth)["blocks"][1:] == [UNAVAILABLE] * 3


def test_unavailable_pin_does_not_hide_obsolete_schema(host, app):
    app["blocks"][1]["capabilityPin"]["connectorId"] = "conn_old"
    with host:
        _approve(host, "conn_old")
    _save(host, app)
    with host:
        fixture._state(host, "conn_old", status="suspended")
        _approve(host, "conn_rv", 2, scale="100", digest=fixture.C)
    result = _preview(host, app_id="rv_app")
    assert result["completionStatus"] == "not_run" and result["blocks"] == []
    assert result["liveStatus"] == "obsolete_capability_schema"
    assert result["migrationPreview"]["fieldChanges"] == {"scale": ["1", "100"]}


@pytest.mark.parametrize(
    "code", ["executable_content_forbidden", "method_unavailable", "cycle_detected"]
)
def test_invalid_blocks_refuse_before_observations(host, app, code):
    first, second = app["blocks"][1:3]
    first["capabilityPin"]["connectorId"] = "conn_nope"
    if code == "executable_content_forbidden":
        second["display"]["density"] = "<script>"
    elif code == "method_unavailable":
        second["methodRef"]["methodId"] = "ll-2-loan-grid"
    else:
        second["inputBindings"][0]["from"] = "block:cmp"
    statements = []
    host.set_trace_callback(statements.append)
    with pytest.raises(app_store.AppRefused, match=f"^{code}$"):
        _preview(host, definition=app)
    assert not any("connector_observations" in sql for sql in statements)


def test_reserved_ids_and_authority(host, app):
    for key in ("validate", "preview", "trial-grid"):
        with pytest.raises(app_store.AppRefused, match="^invalid_app_id$"):
            _save(host, app, key)
    outage = Mock(side_effect=AuthorityUnavailableError)
    _save(host, app)
    for target in ({"definition": app}, {"app_id": "rv_app"}, {"app_id": "missing"}):
        pytest.raises(app_store.AppUnavailable, _preview, host, authority=outage, **target)
    with pytest.raises(app_store.AppRefused, match="^invalid_request$"):
        _preview(host, app_id="missing", bindings={"extra": None})


def test_preview_has_no_model_imports():
    tree = ast.parse(Path(app_preview.__file__).read_text(encoding="utf-8"))
    nodes = [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
    forbidden = ("provider", "model", "litellm", "openai", "anthropic")
    assert all(word not in ast.unparse(node) for word in forbidden for node in nodes)
