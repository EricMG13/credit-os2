"""Check the route split's import, signature and compatibility contracts."""

from importlib import import_module
from inspect import Parameter, signature

import pytest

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
                "_reports_reply",
                "_scope_query",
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


def test_server_composition_exports() -> None:
    package = import_module("react_frontend")
    reports = import_module("react_frontend.routes_deliverables")
    assert issubclass(package.Server, service._Server)
    assert issubclass(package._SignalReplies, service.Handler)
    assert callable(package.make_server)
    assert callable(package._connected_reply)
    assert {"context", "iq_chat", "coverage_v2"} <= set(package._AppRoutes._fields)
    assert package.REPORT_FOLDER is reports.REPORT_FOLDER
