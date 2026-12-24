"""Focused projection and access checks; full connected identity proof is separate."""

from dataclasses import dataclass
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from deploy_workflow import http_base
from react_frontend import _diagnostics_request
from react_frontend import runtime_diagnostics as diagnostics


@dataclass(frozen=True)
class Package:
    required: bool = True
    declared_version: str = "2.14.1"
    installed_version: str | None = "2.14.1"
    load_state: str = "loaded"
    loaded_version: str | None = "2.14.1"
    issue: str | None = None


def test_projection_separates_versions_and_does_not_emit_untrusted_values():
    runtime = SimpleNamespace(
        python="3.13.17",
        platform="win_amd64",
        bits=64,
        interpreter_matches=True,
        offline_ready=True,
        sdk_import_verified=False,
        ocr=SimpleNamespace(state="missing", component="tesseract", path="secret/path"),
    )
    snapshot = diagnostics.Snapshot(
        runtime=runtime,
        packages={
            "pydantic": Package(),
            "pypdf": Package(load_state="installed_only", loaded_version=None),
            "secret/path": Package(),
        },
        release_version="secret/path",
        cli_ready=None,
        rollback_available=False,
    )
    result = diagnostics.project(snapshot)
    assert result["release"] is None
    assert result["unlisted_packages"] == 1
    assert result["cli"] == "unknown"
    assert result["rollback"] == "unavailable"
    assert result["packages"] == [
        {
            "name": "pydantic",
            "required": True,
            "declared": "2.14.1",
            "installed": "2.14.1",
            "loaded": "2.14.1",
            "load_state": "loaded",
            "issue": None,
        },
        {
            "name": "pypdf",
            "required": True,
            "declared": "2.14.1",
            "installed": "2.14.1",
            "loaded": None,
            "load_state": "installed_only",
            "issue": None,
        },
    ]
    assert "secret" not in str(result)


def test_refusal_precedes_projection_and_method_is_restricted():
    class Explodes:
        @property
        def runtime(self):
            raise AssertionError("source accessed")

    denied = diagnostics.reply("GET", authorized=False, snapshot=Explodes())
    assert denied.status == 403
    wrong_method = diagnostics.reply("POST", authorized=True, snapshot=Explodes())
    assert wrong_method.status == 405
    assert wrong_method.headers["Allow"] == "GET"
    assert wrong_method.headers["Cache-Control"] == "no-store"
    assert diagnostics.reply("GET", authorized=True, snapshot=None).body == {"available": False}


@pytest.mark.parametrize(
    ("preview", "account", "accounts", "local", "auth"),
    [
        (True, SimpleNamespace(disabled=False, profile_type="admin"), object(), 1, None),
        (False, None, object(), None, object()),
        (False, SimpleNamespace(disabled=True, profile_type="admin"), object(), 1, None),
        (False, SimpleNamespace(disabled=False, profile_type="reader"), object(), 1, None),
        (False, SimpleNamespace(disabled=False, profile_type="admin"), None, None, None),
        (False, SimpleNamespace(disabled=False, profile_type="admin"), object(), None, None),
    ],
)
def test_route_refuses_without_reading_source(preview, account, accounts, local, auth):
    class Handler:
        command = "GET"
        local_user_id = local
        auth_routes = auth

        @property
        def server(self):
            raise AssertionError("source accessed")

    handler = Handler()
    handler.account = account
    handler.accounts = accounts
    with pytest.raises(http_base.Reply) as caught:
        _diagnostics_request(handler, urlsplit(diagnostics.PATH), SimpleNamespace(preview=preview))
    assert caught.value.status == 403
