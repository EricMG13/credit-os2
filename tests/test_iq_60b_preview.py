# SQLite service checks for frozen preview examples EX-60B-01 through EX-60B-05.
import ast
import json
from dataclasses import replace
from datetime import timedelta
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import test_iq_60a_catalogue as fixture
from pytest import mark, raises
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, app, host

from deploy_workflow.iq import app_preview, app_store
from deploy_workflow.iq.app_store import AppNotFound, AppRefused
from deploy_workflow.storage_core.external_authority import AuthorityUnavailableError

__all__ = ["app", "host"]
SCOPE = {"actor": ALICE, "authority": AUTH, "now": NOW}
ISSUERS = ("issuer_a", "issuer_b", "issuer_c")
UNAVAILABLE_MESSAGE = "Unavailable under current access."
UNAVAILABLE = {"status": "unavailable", "message": UNAVAILABLE_MESSAGE, "rows": [], "warnings": []}
_save = partial(app_store.create_app, app_id="rv_app", operation_id="save", expected_rev=0, **SCOPE)


def _preview(host, issuers=ISSUERS[:1], *, bindings=None, **options):
    bound = {"issuers": list(issuers), "period": None, "cutoffDate": None} | (bindings or {})
    return app_preview.preview_app(host, bindings=bound, **(SCOPE | options))


def _approve(host, connector, version=1, *, audience=fixture.PUBLIC, **field):
    fixture._version(host, connector, version, audience=audience)
    fixture._field(host, connector, version, **field)
    fixture._state(host, connector, version)


def _record(host, issuer, value="180", **changes):
    sql = """INSERT INTO connector_observations VALUES (:connector, :version, :obs, :rev, 'oas_bps',
        :issuer, :raw, 'issuer', NULL, :period, 'Source', :value, :display, 'bp', '1', :currency,
        'Definition', :limitations, :observed, :published, NULL, :ingested, 'UTC', :status,
        :created)"""
    times = dict.fromkeys(("observed", "published", "ingested", "created"), STAMP)
    keys = {"connector": "conn_rv", "version": 1, "obs": issuer, "issuer": issuer, "raw": issuer}
    values = {
        "value": value,
        "period": "2026",
        "status": "fresh",
        "currency": "USD",
        "rev": "r1",
        "display": "Display",
        "limitations": "None",
    }
    host.execute(sql, keys | values | times | changes)


@mark.parametrize("kind", ["text", "date"])
def test_preview_refuses_median_for_numeric_looking_non_numeric_values(host, app, kind):
    with host:
        _approve(host, "conn_non_numeric", value_kind=kind)
        for issuer, value in zip(ISSUERS, ("100", "200", "300"), strict=True):
            _record(host, issuer, value, connector="conn_non_numeric")
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = "conn_non_numeric"
    draft = app | {"blocks": app["blocks"][:-1]}
    rows = _preview(host, ISSUERS, definition=draft)["blocks"][1]["rows"]
    assert [row["valueText"] for row in rows] == ["100", "200", "300"]
    with raises(AppRefused, match="^non_numeric_comparison$"):
        _preview(host, ISSUERS, definition=app)


def test_preview_preserves_observation_and_comparison_limitations(host, app):
    limit = "Preliminary source covers secured debt only."
    with host:
        for issuer in ISSUERS:
            _record(host, issuer, status="partial", limitations=limit)
    observation, _, comparison = _preview(host, ISSUERS, definition=app)["blocks"][1:]
    assert observation["rows"][0]["limitations"] == limit
    assert observation["rows"][0]["status"] == "partial"
    assert comparison["rows"][0]["limitations"] == limit
    assert comparison["limitations"] == [limit]


def test_cohort_read_only(host, app):
    with host:
        for issuer, val in zip((*ISSUERS, "issuer_zero"), ["180", "220", "260", "0"], strict=True):
            _record(host, issuer, val)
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
    sparse = _preview(host, (*ISSUERS[:2], "issuer_sparse"), definition=app)["blocks"][-1]
    basis = sparse["calculationBasis"]
    assert (sparse["status"], sparse["cohortMedian"]) == ("sparse", None)
    assert basis["excludedCount"] == len(basis["exclusions"]) == 3
    assert [row["reason"] for row in basis["exclusions"]] == [
        "insufficient_comparable_cohort",
        "insufficient_comparable_cohort",
        "not_recorded",
    ]
    assert host.total_changes == writes and not host.in_transaction
    for issuer in ("ID:", "id:  "):
        raises(AppRefused, _preview, host, (issuer,), definition=app).match("^invalid_request$")


def test_cohort_discloses_mixed_period_basis(host, app):
    for issuer, value in zip(ISSUERS, ("180", "220", "260"), strict=True):
        _record(host, issuer, value)
    _record(host, "issuer_prior", period="2025")
    bound = (*ISSUERS, "issuer_prior")
    comparison = _preview(host, bound, definition=app)["blocks"][-1]
    assert comparison["cohortMedian"] == "220"
    periods = dict.fromkeys(ISSUERS, "2026") | {"issuer_prior": "2025"}
    assert {row["issuerId"]: row["period"] for row in comparison["rows"]} == periods
    assert comparison["calculationBasis"] == {
        "includedIssuerCount": 3,
        "totalIssuerCount": 4,
        "period": "2026",
        "unit": "bp",
        "scale": "1",
        "currency": "USD",
        "excludedCount": 1,
        "exclusions": [{"issuerId": "issuer_prior", "period": "2025", "reason": "period_mismatch"}],
    }
    assert comparison["warnings"] == [
        "Cohort median uses 3 of 4 issuers (period 2026); excluded 1 observation: period mismatch."
    ]
    for issuer in ISSUERS[:2]:
        _record(host, issuer, obs=f"{issuer}_prior", period="2025")
    ambiguous = _preview(host, bound, definition=app)["blocks"][-1]
    assert ambiguous["cohortMedian"] is None
    basis = ambiguous["calculationBasis"]
    assert basis["includedIssuerCount"] == 0
    assert basis["excludedCount"] == len(basis["exclusions"]) == 6
    assert {row["reason"] for row in basis["exclusions"]} == {"ambiguous_multiple_cohorts"}
    assert any("Multiple comparable period or dimension groups" in w for w in ambiguous["warnings"])


def test_cohort_discloses_both_conflicting_observations(host, app):
    for issuer in ISSUERS:
        _record(host, issuer)
    _record(host, "issuer_conflict")
    _record(host, "issuer_conflict", "260", obs="conflicting_observation")
    bound = (*ISSUERS, "issuer_conflict")
    comparison = _preview(host, bound, definition=app)["blocks"][-1]
    assert comparison["cohortMedian"] == "180"
    basis = comparison["calculationBasis"]
    counts = ("includedIssuerCount", "totalIssuerCount", "excludedCount")
    assert tuple(basis[key] for key in counts) == (3, 4, 2)
    assert basis["excludedCount"] == len(basis["exclusions"]) == 2
    assert basis["exclusions"] == [
        {"issuerId": "issuer_conflict", "period": "2026", "reason": "conflicting_values"},
        {"issuerId": "issuer_conflict", "period": "2026", "reason": "conflicting_values"},
    ]


@mark.parametrize("version", [1, 2])
def test_saved_switch_sparse_cutoff_and_latest_revision(host, app, version):
    app["defaultCutoffPolicy"] = "accepted_utc_inclusive"
    _save(host, definition=app)
    later = (NOW + timedelta(hours=1)).isoformat()
    with host:
        _record(host, "issuer_a", ingested=later)
        _record(host, "issuer_b", "220")
        _record(host, "issuer_c", published=None)
        _record(host, "issuer_d", published=later)
    run = partial(_preview, host, app_id="rv_app", bindings={"cutoffDate": STAMP, "period": "2026"})
    block = run(ISSUERS[1:])["blocks"][1]
    hit, sparse = block["rows"]
    assert (block["status"], hit["issuerId"], hit["valueText"]) == ("sparse", "issuer_b", "220")
    assert (sparse["status"], sparse["displayText"]) == ("not_recorded", "Not recorded")
    users = ("issuer_a", "issuer_d", "issuer_sparse")
    assert [row["valueText"] for row in run(users)["blocks"][1]["rows"]] == ["180", None, None]
    with host:
        fixture._version(host, "conn_rv", 2, action="register")
        fixture._field(host, "conn_rv", 2)
        _record(host, "issuer_a", version=version, rev="r2", status="withheld", created=later)
        _record(host, "issuer_naive", published=NOW.replace(tzinfo=None).isoformat())
    assert run(users)["blocks"][1:] == [UNAVAILABLE] * 3
    naive = run(("issuer_naive",))["blocks"][1]["rows"][0]
    assert naive["status"] == "not_recorded" and naive["valueText"] is None


@mark.parametrize(("active", "age"), [(90, 75), (30, 45)])
def test_dual_freshness_and_null_display(host, app, active, age):
    _save(host, definition=app)
    with host:
        sql = """INSERT INTO connector_versions SELECT connector_id, 2, display_name, operator_name,
        operator_contact, source_class, approved_endpoints_json, credential_binding_name,
        schema_sha256, audience_json, supported_dimensions_json, ?, cutoff_policy, rights_json,
        created_by, created_at FROM connector_versions WHERE connector_id='conn_rv' AND version=1"""
        approval = """INSERT INTO connector_audit_ops VALUES
            ('conn_rv', 100, 'op-2', 'approve', ?, 0, 2, 'approved', '{"activeVersion":2}', ?)"""
        host.execute(sql, (active,))
        host.execute(approval, (fixture.B, STAMP))
        fixture._field(host, "conn_rv", 2)
        fixture._state(host, "conn_rv", 2)
        _record(host, "issuer_a", observed=(NOW - timedelta(seconds=age)).isoformat())
        for letter, status in zip("bcd", ("missing", "incompatible", "fresh"), strict=True):
            _record(host, f"issuer_{letter}", None if status == "fresh" else "180", status=status)
        _record(host, "issuer_e", currency="EUR")
    rows = _preview(host, (*ISSUERS, "issuer_d", "issuer_e"), app_id="rv_app")["blocks"][1]["rows"]
    statuses = ["stale", "missing", "incompatible", "fresh", "incompatible"]
    assert [r["status"] for r in rows] == statuses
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
    _save(host, definition=app)
    draft = partial(_preview, host, issuers=(issuer,), definition=app, bindings={"period": "2026"})
    assert draft()["blocks"][1]["rows"][0]["valueText"] == "180"
    denied = draft(actor=BOB)
    assert draft(simulate_restricted=True) == denied == draft(issuers=(issuer, "other"))
    assert _preview(host, (issuer,), app_id="rv_app") == denied
    for key in ("rv_app", "unknown"):
        raises(AppNotFound, _preview, host, app_id=key, actor=BOB).match("^unavailable$")
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = "conn_nope"
    assert denied == draft()
    assert denied["blocks"][1:] == [UNAVAILABLE] * 3
    assert (denied["completionStatus"], denied["completionLabel"]) == ("incomplete", "Not complete")
    assert all(word not in json.dumps(denied).lower() for word in ("dogwood", "oas_bps"))


def test_private_preview_requires_a_grant_for_the_raw_issuer_too(host, app):
    source, issuer, raw = "conn_dogwood", "dogwood", "name:dogwood holdings"
    audience = fixture.PRIVATE | {"issuer_ids": [issuer], "account_ids": []}
    with host:
        _approve(host, source, audience=audience)
        _record(host, issuer, connector=source, raw=raw)
        host.execute(fixture.GRANT, (issuer, BOB.id, STAMP))
    app["blocks"][1]["capabilityPin"]["connectorId"] = source
    draft = partial(_preview, host, (issuer,), definition=app, actor=BOB)
    assert draft()["blocks"][1] == UNAVAILABLE
    with host:
        host.execute(fixture.GRANT, (raw, BOB.id, STAMP))
    row = draft()["blocks"][1]["rows"][0]
    assert (row["issuerId"], row["valueText"]) == (issuer, "180")


@mark.parametrize("connector", ["conn_rv", "conn_named"])
@mark.parametrize("issuer", ["issuer_a", "raw_a", "issuer_without_rows"])
def test_preview_honors_issuer_revocation(host, app, connector, issuer):
    with host:
        if connector == "conn_named":
            _approve(host, connector, audience=fixture.NAMED)
        _record(host, "issuer_a", connector=connector, raw="raw_a")
    for block in app["blocks"][1:3]:
        block["capabilityPin"]["connectorId"] = connector
    auth = replace(AUTH, revoked_grants=frozenset({(ALICE.id, f"  ID: {issuer.upper()}  ")}))
    assert _preview(host, definition=app)["blocks"][1]["rows"][0]["valueText"] == "180"
    bound = (issuer,) if issuer == "issuer_without_rows" else ISSUERS[:1]
    denied = _preview(host, bound, definition=app, authority=auth)
    assert (denied["completionStatus"], denied["blocks"][1:]) == ("incomplete", [UNAVAILABLE] * 3)


@mark.parametrize("status", ["obsolete_capability_schema", "unverified_migration_required"])
def test_saved_preview_preserves_schema_migration(host, app, status):
    app["blocks"][1]["capabilityPin"]["connectorId"] = "conn_old"
    with host:
        _approve(host, "conn_old")
    _save(host, definition=app)
    with host:
        if status == "obsolete_capability_schema":
            fixture._state(host, "conn_old", status="suspended")
        else:
            sql = "INSERT INTO app_method_registry VALUES (?, 'MV-1', 'revoked', 100, ?)"
            host.execute(sql, ("whats-changed", STAMP))
        _approve(host, "conn_rv", 2, scale="100", digest=fixture.C)
    result = _preview(host, app_id="rv_app")
    assert result["completionStatus"] == "not_run" and result["blocks"] == []
    assert result["liveStatus"] == status
    assert result["migrationPreview"]["fieldChanges"] == {"scale": ["1", "100"]}


@mark.parametrize("code", ["executable_content_forbidden", "method_unavailable", "cycle_detected"])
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
    raises(AppRefused, _preview, host, definition=app).match(f"^{code}$")
    assert not any("connector_observations" in sql for sql in statements)


def test_edited_redacted_clone_previews_as_unavailable(host, app):
    app["blocks"][1]["capabilityPin"] = {"unavailable": True}
    host.execute("PRAGMA query_only = ON")
    redacted = _preview(host, definition=app | {"title": "Edited clone"})
    assert redacted["completionStatus"] == "incomplete" and redacted["modelCalls"] == 0
    assert redacted["blocks"][1] == redacted["blocks"][3] == UNAVAILABLE


def test_reserved_ids_and_authority(host, app):
    for key in ("validate", "preview", "trial-grid"):
        raises(AppRefused, _save, host, app_id=key, definition=app).match("^invalid_app_id$")
    outage = Mock(side_effect=AuthorityUnavailableError)
    _save(host, definition=app)
    for target in ({"definition": app}, {"app_id": "rv_app"}, {"app_id": "missing"}):
        raises(app_store.AppUnavailable, _preview, host, authority=outage, **target)
    with raises(AppRefused, match="^invalid_request$"):
        _preview(host, app_id="missing", bindings={"extra": None})


def test_preview_has_no_model_imports():
    tree = ast.parse(Path(app_preview.__file__).read_text(encoding="utf-8"))
    nodes = [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
    forbidden = ("provider", "model", "litellm", "openai", "anthropic")
    assert all(word not in ast.unparse(node) for word in forbidden for node in nodes)
