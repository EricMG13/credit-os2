"""Frozen starter-template examples EX-60D-01 through 04 and EX-60D-06."""

from dataclasses import replace
from datetime import timedelta, timezone
from sqlite3 import Connection
from typing import NamedTuple, cast

import pytest
from test_iq_60a_catalogue import ALICE, AUTH, BOB, NOW, STAMP, _load, host

from deploy_workflow.iq import app_store, app_templates
from deploy_workflow.iq.app_validator import validate_app_definition

__all__ = ["host"]

RV = "tpl-rv-challenge"
ISSUE = "tpl-new-issue-review"
EARNINGS = "tpl-earnings-decision-review"
LOANS = "ll-2-loan-grid"
SCOPE: app_store._Scope = {"actor": ALICE, "authority": AUTH, "now": NOW}
ADMIN: app_store._Scope = {**SCOPE, "actor": replace(ALICE, profile_type="admin")}


def _gallery(db: Connection) -> dict[str, dict[str, object]]:
    templates = app_templates.list_templates(db, **SCOPE)["templates"]
    return {str(row["templateId"]): row for row in cast("list[dict[str, object]]", templates)}


def _instantiate(
    db: Connection, template: str, *, title: str | None = None, custom: bool = False
) -> dict[str, object]:
    return app_templates.instantiate_template(
        db,
        template,
        app_id=f"{template}-app",
        operation_id="instantiate",
        title=title,
        purpose="Review the evidence for this decision." if custom else None,
        suggested_text="Flag missing evidence." if custom else None,
        **SCOPE,
    )


class _Example(NamedTuple):
    key: str
    title: str
    header: tuple[str, str, str]
    order: tuple[str, ...]
    sources: tuple[tuple[str, ...], ...]
    method: str
    field: str | None


_EXAMPLES = (
    _Example(
        RV,
        "Relative value challenge",
        ("cohort", "as_of_date", "comparison_matrix"),
        ("ctx", "m_spread", "cmp", "dst"),
        (("input:cohort",), ("block:ctx",), ("block:m_spread",), ("block:cmp",)),
        "relative-value",
        "oas_bps",
    ),
    _Example(
        ISSUE,
        "New issue review",
        ("instrument", "accepted_utc_inclusive", "evidence_brief"),
        ("ctx", "ev_prelim", "tbl_terms", "dst"),
        (
            ("input:cohort",),
            ("block:ctx",),
            ("block:ctx", "block:ev_prelim"),
            ("block:tbl_terms", "block:ev_prelim"),
        ),
        "frame-question",
        None,
    ),
    _Example(
        EARNINGS,
        "Earnings and decision review",
        ("period_review", "release_vintage_inclusive", "scenario_review"),
        ("ctx", "m_rev", "scn", "dst"),
        (("input:cohort",), ("block:ctx",), ("block:m_rev",), ("block:scn",)),
        "earnings-refresh",
        "lev_x",
    ),
)


@pytest.mark.parametrize("custom", [False, True])
@pytest.mark.parametrize("example", _EXAMPLES, ids=[case.key for case in _EXAMPLES])
def test_list_and_instantiate(host: Connection, custom: bool, example: _Example) -> None:
    key, title, header, order, sources, method, field = example
    before = host.total_changes
    gallery = _gallery(host)
    assert host.total_changes == before and not host.in_transaction
    assert set(gallery) == {RV, ISSUE, EARNINGS}
    entry = gallery[key]
    assert (entry["title"], entry["methodId"], entry["methodVersion"]) == (title, method, "MV-1")
    assert entry["qualificationStatus"] == "verified"
    override = "Committee review" if custom else None
    response = _instantiate(host, key, title=override, custom=custom)
    receipt = cast("dict[str, object]", response["app"])
    assert receipt == {
        "appId": f"{key}-app",
        "version": 1,
        "rev": 1,
        "status": "private",
        "replayed": False,
    }
    assert response["templateId"] == key
    held = ["K3_REAL_DEAL_FIELDS", "K9A_EXECUTED_REPLACEMENT"] if key == ISSUE else []
    assert response["heldClauses"] == held
    app = app_store.get_app(host, f"{key}-app", **SCOPE)
    with pytest.raises(app_store.AppNotFound):
        app_store.get_app(host, f"{key}-app", **{**SCOPE, "actor": BOB})
    definition = app["definition"]
    result = validate_app_definition(definition, _load(host))
    assert result.valid and not result.refusals and result.execution_order == order
    assert "heldClauses" not in definition and definition["schemaVersion"] == 1
    assert definition["title"] == (override or title)
    assert definition["purpose"] == (
        "Review the evidence for this decision." if custom else entry["purpose"]
    )
    assert definition["suggestedText"] == (
        "Flag missing evidence."
        if custom
        else "Summarize the findings, evidence gaps and limitations."
    )
    header_keys = ("subjectType", "defaultCutoffPolicy", "outputType")
    assert tuple(definition[item] for item in header_keys) == header
    blocks = definition["blocks"]
    actual_sources = tuple(tuple(b["from"] for b in block["inputBindings"]) for block in blocks)
    assert actual_sources == sources
    assert blocks[2]["methodRef"] == {"methodId": method, "methodVersion": "MV-1"}
    assert [pin["fieldId"] for pin in result.capability_pins] == ([field] if field else [])


@pytest.mark.parametrize("key", [RV, EARNINGS, ISSUE])
def test_no_display_entitlement(host: Connection, key: str) -> None:
    host.execute(
        "UPDATE connector_versions SET audience_json = ?",
        ('{"scope":"named_accounts","account_ids":[11],"issuer_ids":[]}',),
    )
    host.commit()
    assert not _load(host).capabilities
    if key == ISSUE:
        assert _instantiate(host, key)["templateId"] == ISSUE
    else:
        with pytest.raises(app_store.AppRefused, match="^no_approved_capability$"):
            _instantiate(host, key)
        assert app_store.list_apps(host, **SCOPE) == []


@pytest.mark.parametrize(
    ("title", "code"),
    [
        (" \t", "invalid_request"),
        ("<script>", "executable_content_forbidden"),
        ("private_issuer:Example", "private_value_forbidden"),
    ],
)
def test_rejects_invalid_customization(host: Connection, title: str, code: str) -> None:
    with pytest.raises(app_store.AppRefused, match=f"^{code}$"):
        _instantiate(host, ISSUE, title=title)
    assert app_store.list_apps(host, **SCOPE) == []


def test_ll2_is_held(host: Connection) -> None:
    result = app_templates.list_templates(host, **SCOPE)
    alternative = {
        "templateId": RV,
        "mode": "trial_grid_generic",
        "label": "Use generic 3-row trial grid (does not satisfy V4-K16-14)",
    }
    assert result["qualificationExamples"] == [
        {
            "templateId": LOANS,
            "title": "Leveraged loans grid (LL-2)",
            "methodId": LOANS,
            "status": "unavailable_held",
            "activationAllowed": False,
            "heldReason": (
                "Pending LL-2 approval, method text, provenance, and integration evidence "
                "(V4-K16-14)."
            ),
            "safeAlternative": alternative,
        }
    ]
    with pytest.raises(app_templates.TemplateMethodHeld, match="^method_held$") as error:
        _instantiate(host, LOANS)
    assert error.value.status == 422 and error.value.safe_alternative == alternative
    assert app_store.list_apps(host, **SCOPE) == []


def test_individual_withdrawal(host: Connection) -> None:
    set_withdrawal = app_templates.set_template_withdrawal
    with pytest.raises(app_store.AppForbidden):
        set_withdrawal(host, ISSUE, withdrawn=True, reason="Retire starter", **SCOPE)
    with pytest.raises(app_store.AppRefused, match="^invalid_request$"):
        set_withdrawal(host, ISSUE, withdrawn=True, reason=" ", **ADMIN)
    result = set_withdrawal(host, ISSUE, withdrawn=True, reason="Retire starter", **ADMIN)
    assert result == {"templateId": ISSUE, "withdrawn": True, "withdrawnTemplates": [ISSUE]}
    assert set(_gallery(host)) == {RV, EARNINGS}
    with pytest.raises(app_store.AppConflict, match="^template_withdrawn$"):
        _instantiate(host, ISSUE)
    for key in (RV, EARNINGS):
        assert _instantiate(host, key)["templateId"] == key
    result = set_withdrawal(host, ISSUE, withdrawn=False, reason="Restore starter", **ADMIN)
    assert result["withdrawnTemplates"] == []
    assert ISSUE in _gallery(host) and _instantiate(host, ISSUE)["templateId"] == ISSUE


def test_withdrawal_rejects_held_example_and_non_utc_time(host: Connection) -> None:
    with pytest.raises(app_store.AppRefused, match="^invalid_request$"):
        app_templates.set_template_withdrawal(host, LOANS, withdrawn=False, reason="Try", **ADMIN)
    for now in (NOW.replace(tzinfo=None), NOW.astimezone(timezone(timedelta(hours=1)))):
        with pytest.raises(app_store.AppRefused, match="^invalid_request$"):
            app_templates.set_template_withdrawal(
                host, ISSUE, withdrawn=True, reason="Retire starter", **{**ADMIN, "now": now}
            )


@pytest.mark.parametrize(
    ("version", "status", "code"),
    [
        ("MV-2", "verified", "method_unverified"),
        ("MV-1", "revoked", "method_revoked"),
        ("MV-1", "held", "method_unavailable"),
        ("MV-1", "unverified", "method_unverified"),
    ],
)
def test_method_drift(host: Connection, version: str, status: str, code: str) -> None:
    sql = "INSERT OR REPLACE INTO app_method_registry VALUES ('relative-value', ?, ?, 100, ?)"
    host.execute(sql, (version, status, STAMP))
    host.commit()
    assert _gallery(host)[RV]["qualificationStatus"] == "unverified_requalification_required"
    with pytest.raises(app_store.AppRefused, match=f"^{code}$"):
        _instantiate(host, RV)
    assert app_store.list_apps(host, **SCOPE) == []


@pytest.mark.parametrize("metadata", ["{bad json", '{"not":"a list"}', '["unknown-tpl"]', "[1]"])
def test_corrupt_withdrawal_fails_closed(host: Connection, metadata: str) -> None:
    sql = "INSERT INTO schema_meta (key, value) VALUES ('withdrawn_starter_templates', ?)"
    host.execute(sql, (metadata,))
    host.commit()
    before = host.total_changes
    with pytest.raises(app_store.AppUnavailable, match="^unavailable$"):
        app_templates.list_templates(host, **SCOPE)
    with pytest.raises(app_store.AppUnavailable, match="^unavailable$"):
        _instantiate(host, RV)
    with pytest.raises(app_store.AppUnavailable, match="^unavailable$"):
        app_templates.set_template_withdrawal(host, ISSUE, withdrawn=True, reason="Retire", **ADMIN)
    assert host.total_changes == before and not host.in_transaction
