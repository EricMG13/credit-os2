"""Check the route split's import, signature and compatibility contracts."""

from importlib import import_module
from inspect import Parameter, getmembers, isfunction, signature
from typing import get_type_hints

import pytest
from test_quality_loop_tools import REPO, ql

from deploy_workflow.run_start import service


@pytest.mark.parametrize(
    ("domain", "entry_points"),
    [
        (
            "admin",
            (
                "_auth_me",
                "_only_get",
                "_activity_reply",
                "_run_access",
                "_strip_activity_js_payload",
            ),
        ),
        (
            "deliverables",
            (
                "_deliverable_reply",
                "_connected_report_reply",
                "_report_request",
                "_reports_reply",
                "_scope_query",
                "_source_reply",
                "_strip_snapshot_costs",
                "_visible_publication",
                "_visible_scope",
            ),
        ),
        (
            "notes",
            (
                "_iq_1b_request",
                "_iq_chat_any_request",
                "_iq_chat_v2_request",
                "_iq_chat_request",
                "_iq_request",
            ),
        ),
        (
            "coverage",
            (
                "_screens_request",
                "_market_request",
                "_watchlists_request",
                "_coverage_v2_request",
                "_library_request",
                "_library_issuers",
                "_signal_companions_request",
            ),
        ),
    ],
)
def test_domain_dispatch_imports_and_reexports(domain: str, entry_points: tuple[str, ...]) -> None:
    module = import_module(f"react_frontend.routes_{domain}")
    package = import_module("react_frontend")
    for name in entry_points:
        dispatch = getattr(module, name)
        assert dispatch.__module__ == module.__name__
        assert getattr(package, name) is dispatch
        contract = signature(dispatch)
        assert contract.return_annotation is not Parameter.empty
        for parameter in contract.parameters.values():
            assert parameter.annotation is not Parameter.empty

    # These two names are imported only for type checking to avoid circular imports.
    localns = {"_AppRoutes": package._AppRoutes, "_SignalReplies": package._SignalReplies}
    for _, function in getmembers(module, isfunction):
        if function.__module__ == module.__name__:
            get_type_hints(function, localns=localns)


def test_moved_http_routes_keep_get_anchors() -> None:
    rows, problems = ql.anchors(ql.Repo(REPO))
    assert problems == []
    anchors = {row["anchor"] for row in rows}
    source_path = "/connected/sources/([^/]+)/([0-9a-f]{64})/([^/]+)"
    assert f"http:GET {source_path}" in anchors
    assert f"http:ANY {source_path}" not in anchors
    snapshot_path = r"/connected/deliverables/([^/]+)/credit-snapshot\.html"
    assert {a for a in anchors if a.endswith(snapshot_path)} == {f"http:GET {snapshot_path}"}
    assert not any(a.endswith("/credit-snapshot.html") for a in anchors if a.startswith("http:"))

    expected_anchors = {
        "admin": {
            "http:GET /auth/me",
            "http:GET /admin/api/spend",
            "http:PUT /admin/api/caps/",
        },
        "coverage": {"http:GET /connected/library", "http:GET /connected/library/evidence"},
        "deliverables": {
            "http:GET /connected/coverage",
            "http:GET /connected/reports",
            "http:GET /connected/report/",
            "http:GET /connected/report/{var}",
            "http:GET /connected/deliverables/snapshot",
            "http:POST /connected/deliverables/snapshot",
            "http:GET /connected/deliverables/snapshot/([A-Za-z0-9_-]{1,128})",
            "http:POST /connected/deliverables/snapshot/([A-Za-z0-9_-]{1,128})",
            "http:POST /connected/deliverables/snapshot/([A-Za-z0-9_-]{1,128})/publish",
        },
    }
    for domain, expected in expected_anchors.items():
        source = f"http react_frontend/routes_{domain}.py"
        found = {row["anchor"] for row in rows if source in row["sources"]}
        assert found == expected


def test_server_composition_exports() -> None:
    package = import_module("react_frontend")
    reports = import_module("react_frontend.routes_deliverables")
    assert issubclass(package.Server, service._Server)
    assert issubclass(package._SignalReplies, service.Handler)
    assert callable(package.make_server)
    assert callable(package._connected_reply)
    assert {"context", "iq_chat", "coverage_v2"} <= set(package._AppRoutes._fields)
    assert package.REPORT_FOLDER is reports.REPORT_FOLDER
    assert package.REPORT_PREFIX is reports.REPORT_PREFIX
