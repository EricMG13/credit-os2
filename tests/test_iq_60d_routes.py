"""Frozen 60D starter-template examples at the localhost HTTP boundary."""

import json
from functools import partial
from pathlib import Path
from sqlite3 import Connection
from urllib.parse import SplitResult

import pytest
from test_iq_60a_catalogue import STAMP
from test_iq_60a_routes import APPS, UNAVAILABLE, Live, host, live
from test_iq_60c_routes import admin

import react_frontend
from react_frontend import _AppRoutes, _SignalReplies, routes_apps

__all__ = ["admin", "host", "live"]

GALLERY = "/connected/iq/app-templates"
RV = "tpl-rv-challenge"
ISSUE = "tpl-new-issue-review"
EARNINGS = "tpl-earnings-decision-review"
LOANS = "ll-2-loan-grid"
WITHDRAWAL = f"/admin/api/app-templates/{ISSUE}/withdrawal"
WITHDRAW = {"withdrawn": True, "reason": "Hold during template review"}
REQUEST = {"appId": "starter-app", "operationId": "instantiate"}
INVALID = {"error": "invalid_request"}
FORBIDDEN = b'{"error": "forbidden"}'
ALTERNATIVE = {
    "templateId": RV,
    "mode": "trial_grid_generic",
    "label": "Use generic 3-row trial grid (does not satisfy V4-K16-14)",
}


def _instantiate(template: str) -> str:
    return f"{GALLERY}/{template}/instantiate"


def _gallery(live: Live) -> dict[str, dict[str, object]]:
    status, result = live.call("GET", GALLERY)
    assert status == 200
    return {item["templateId"]: item for item in result["templates"]}


@pytest.mark.parametrize("template", [RV, ISSUE, EARNINGS])
@pytest.mark.parametrize("custom", [False, True])
def test_ex_60d_01_instantiates_private_apps(live: Live, template: str, custom: bool) -> None:
    gallery = _gallery(live)
    assert set(gallery) == {RV, ISSUE, EARNINGS}
    assert gallery[template]["qualificationStatus"] == "verified"
    overrides = {
        "title": "Committee review",
        "purpose": "Review the evidence for this decision.",
        "suggestedText": "Flag missing evidence.",
    }
    payload = REQUEST | overrides if custom else REQUEST
    post = partial(live.call, "POST", _instantiate(template))
    app = {
        "appId": "starter-app",
        "version": 1,
        "rev": 1,
        "status": "private",
        "replayed": False,
    }
    held = ["K3_REAL_DEAL_FIELDS", "K9A_EXECUTED_REPLACEMENT"] if template == ISSUE else []
    envelope = {"templateId": template, "heldClauses": held}
    assert post(payload) == (201, envelope | {"app": app})
    replay = payload if custom else payload | dict.fromkeys(overrides)
    assert post(replay) == (200, envelope | {"app": app | {"replayed": True}})
    path = APPS + "/starter-app"
    status, result = live.call("GET", path)
    assert status == 200
    definition = result["definition"]
    assert "heldClauses" not in definition
    assert definition["title"] == (overrides if custom else gallery[template])["title"]
    assert definition["purpose"] == (overrides if custom else gallery[template])["purpose"]
    if custom:
        assert definition["suggestedText"] == overrides["suggestedText"]
    status, validated = live.call("POST", APPS + "/validate", definition)
    assert (status, validated["valid"]) == (200, True)
    assert live.request("GET", path, token=live.other)[::2] == (404, UNAVAILABLE)


def test_ex_60d_01_metric_needs_approved_capability(live: Live, host: Connection) -> None:
    with host:
        host.execute("UPDATE connector_state SET status = 'suspended'")
    assert live.call("POST", _instantiate(RV), REQUEST) == (
        422,
        {"error": "no_approved_capability"},
    )
    assert live.call("GET", APPS) == (200, {"apps": []})


def test_ex_60d_02_ll2_hold_projects_safe_alternative(live: Live) -> None:
    status, result = live.call("GET", GALLERY)
    assert status == 200
    (entry,) = result["qualificationExamples"]
    assert entry["templateId"] == LOANS
    assert entry["status"] == "unavailable_held"
    assert entry["activationAllowed"] is False
    assert entry["safeAlternative"] == ALTERNATIVE
    assert live.call("POST", _instantiate(LOANS), REQUEST) == (
        422,
        {"error": "method_held", "safeAlternative": ALTERNATIVE},
    )
    assert live.call("GET", APPS) == (200, {"apps": []})


def test_ex_60d_03_only_selected_template_is_withdrawn(live: Live, admin: str) -> None:
    assert live.request("POST", WITHDRAWAL, WITHDRAW, token=live.owner)[::2] == (403, FORBIDDEN)
    assert set(_gallery(live)) == {RV, ISSUE, EARNINGS}
    status, _, raw = live.request("POST", WITHDRAWAL, WITHDRAW, token=admin)
    assert (status, json.loads(raw)) == (
        200,
        {"templateId": ISSUE, "withdrawn": True, "withdrawnTemplates": [ISSUE]},
    )
    assert set(_gallery(live)) == {RV, EARNINGS}
    assert live.call("POST", _instantiate(ISSUE), REQUEST) == (409, {"error": "template_withdrawn"})
    for template in (RV, EARNINGS):
        assert live.call("POST", _instantiate(template), REQUEST | {"appId": template})[0] == 201


def test_ex_60d_03_preview_refuses_withdrawal(
    live: Live, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatch = react_frontend._admin_api_request

    def preview(handler: _SignalReplies, url: SplitResult, routes: _AppRoutes) -> None:
        dispatch(handler, url, routes._replace(preview=True))

    with monkeypatch.context() as patch:
        patch.setattr(react_frontend, "_admin_api_request", preview)
        assert live.request("POST", WITHDRAWAL, b"{", token=admin)[::2] == (403, FORBIDDEN)
    assert set(_gallery(live)) == {RV, ISSUE, EARNINGS}


def test_ex_60d_04_method_drift_refuses_instantiation(live: Live, host: Connection) -> None:
    with host:
        host.execute(
            "INSERT INTO app_method_registry VALUES ('relative-value', 'MV-2', 'verified', 100, ?)",
            (STAMP,),
        )
    assert _gallery(live)[RV]["qualificationStatus"] == "unverified_requalification_required"
    assert live.call("POST", _instantiate(RV), REQUEST) == (422, {"error": "method_unverified"})
    assert live.call("GET", APPS) == (200, {"apps": []})


@pytest.mark.parametrize("metadata", ["{bad json", '{"not":"a list"}'])
def test_ex_60d_06_corrupt_withdrawals_fail_closed(
    live: Live, host: Connection, metadata: str
) -> None:
    with host:
        host.execute(
            "INSERT INTO schema_meta (key, value) VALUES ('withdrawn_starter_templates', ?)",
            (metadata,),
        )
    assert live.request("GET", GALLERY)[::2] == (503, UNAVAILABLE)
    assert live.request("POST", _instantiate(RV), REQUEST)[::2] == (503, UNAVAILABLE)


def test_template_methods_access_and_read_only(
    live: Live, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    open_private = routes_apps.open_host_private
    opened: list[bool] = []

    def observe(folder: Path, *, shared_root: Path, read_only: bool) -> Connection:
        opened.append(read_only)
        return open_private(folder, shared_root=shared_root, read_only=read_only)

    monkeypatch.setattr(routes_apps, "open_host_private", observe)
    for method, path, allow in (
        ("POST", GALLERY, "GET"),
        ("GET", _instantiate(RV), "POST"),
        ("GET", WITHDRAWAL, "POST"),
    ):
        status, headers, _ = live.request(method, path, token=admin)
        assert (status, headers["Allow"]) == (405, allow)
    assert not opened
    assert live.call("GET", GALLERY)[0] == 200
    assert opened == [True]
    assert live.request("GET", GALLERY, token=live.reader)[::2] == (403, FORBIDDEN)
    assert live.request("POST", _instantiate(RV), REQUEST, token=live.reader)[::2] == (
        404,
        UNAVAILABLE,
    )


def test_instantiation_rejects_bad_template_ids_and_envelopes(live: Live) -> None:
    for payload in (
        [],
        {"appId": "starter-app"},
        REQUEST | {"appId": 5},
        REQUEST | {"operationId": False},
        REQUEST | {"title": []},
        REQUEST | {"purpose": 4},
        REQUEST | {"suggestedText": True},
        REQUEST | {"unknown": None},
    ):
        assert live.call("POST", _instantiate(RV), payload) == (422, INVALID)
    assert live.call("POST", _instantiate("unknown-template"), REQUEST) == (422, INVALID)
    assert live.request("POST", _instantiate("%2f"), REQUEST)[::2] == (404, UNAVAILABLE)


def test_withdrawal_requires_closed_payload_and_valid_segment(live: Live, admin: str) -> None:
    post = partial(live.request, "POST", token=admin)
    for payload in (
        {"withdrawn": True},
        WITHDRAW | {"withdrawn": 1},
        WITHDRAW | {"reason": None},
        WITHDRAW | {"extra": False},
    ):
        assert post(WITHDRAWAL, payload)[::2] == (400, b'{"error": "invalid_request"}')
    assert post(WITHDRAWAL, WITHDRAW | {"reason": " "})[0] == 422
    assert post(WITHDRAWAL.replace(ISSUE, "%2f"), WITHDRAW)[0] == 400
    assert set(_gallery(live)) == {RV, ISSUE, EARNINGS}
