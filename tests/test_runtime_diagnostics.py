"""Projection and authorization checks that also run on Linux."""

import shutil
import sys
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from deploy_vii.ocr_runtime import OcrComponent, OcrReadiness
from deploy_vii.runtime.readiness import PackageReadiness, RuntimeReadiness
from deploy_workflow import http_base
from deploy_workflow.accounts import store
from react_frontend import _AppRoutes, _diagnostics_request, _SignalReplies
from react_frontend import runtime_diagnostics as diagnostics
from react_frontend.auth_routes import AuthRoutes

_REVISION = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.parametrize(
    ("revision", "cli", "rollback", "expected_cli"),
    [
        (_REVISION, None, None, "not_checked"),
        (_REVISION, True, True, "ready"),
        (_REVISION.upper(), False, False, "unavailable"),
        (_REVISION[:-1], None, False, "not_checked"),
        ("secret/path", None, False, "not_checked"),
    ],
)
def test_projection(
    revision: str,
    cli: bool | None,
    rollback: bool | None,
    expected_cli: str,
) -> None:
    item = PackageReadiness(True, "2.14.1", "2.14.1", "loaded", "2.14.1")
    packages = {
        "pydantic": item,
        "pydantic-core": replace(item, issue="native_file_outside_release"),
        "pypdf": replace(item, load_state="installed_only", loaded_version=None),
        "secret/path": item,
    }
    ocr = OcrReadiness("missing", "tesseract", tesseract_version="secret/path")
    runtime = RuntimeReadiness("3.13.17", "win_amd64", 64, True, True, True, False, packages, ocr)
    result = diagnostics.project(diagnostics.Snapshot(runtime, revision, rollback, cli))
    assert result["release"] == (_REVISION if revision == _REVISION else None)
    assert result["python"] == "3.13.17" and result["architecture"] == "64-bit"
    assert result["unlisted_packages"] == 1
    assert result["cli"] == expected_cli
    assert result["rollback"] == {None: "none", True: "ready", False: "archive_missing"}[rollback]
    assert result["ocr"] == {"state": "missing", "component": "tesseract"}
    fields = {"required": True, "declared": "2.14.1", "installed": "2.14.1", "issue": None}
    core = dict(fields, issue="native_file_outside_release")
    assert result["packages"] == [
        dict(fields, name="pydantic", loaded="2.14.1", load_state="loaded"),
        dict(core, name="pydantic-core", loaded="2.14.1", load_state="loaded"),
        dict(fields, name="pypdf", loaded=None, load_state="installed_only"),
    ]
    assert "secret" not in str(result)


@pytest.mark.parametrize(
    ("first", "missing"), [("pdftoppm", "tesseract"), ("tesseract", "pdftoppm")]
)
def test_ocr_discovers_both_tools_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, first: str, missing: OcrComponent
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    suffix = ".exe" if sys.platform == "win32" else ""
    assert diagnostics.observe_ocr({}) == OcrReadiness("unconfigured", "pdftoppm")
    shutil.copy(sys.executable, tmp_path / f"{first}{suffix}")
    assert diagnostics.observe_ocr({}) == OcrReadiness("missing", missing)
    shutil.copy(sys.executable, tmp_path / f"{missing}{suffix}")
    assert diagnostics.observe_ocr({}).state == "path"


def test_refusal_precedes_projection_and_method_is_restricted() -> None:
    unreadable = object.__new__(diagnostics.Snapshot)
    denied = diagnostics.reply("GET", authorized=False, snapshot=unreadable)
    assert denied.status == 403
    wrong_method = diagnostics.reply("POST", authorized=True, snapshot=unreadable)
    assert wrong_method.status == 405
    assert wrong_method.headers["Allow"] == "GET"
    assert wrong_method.headers["Cache-Control"] == "no-store"
    assert diagnostics.reply("GET", authorized=True, snapshot=None).body == {"available": False}


@pytest.mark.parametrize(
    "case", ["preview", "anonymous", "disabled", "reader", "no_store", "no_auth"]
)
def test_route_refuses_without_reading_source(tmp_path: Path, case: str) -> None:
    with closing(store.open_db(tmp_path)) as db:
        account = store.ensure_local_admin(db, "Review Admin", now=datetime.now(UTC))
    handler = object.__new__(_SignalReplies)
    handler.command = "GET"
    profile = "reader" if case == "reader" else "admin"
    account = replace(account, disabled=case == "disabled", profile_type=profile)
    handler.account = None if case == "anonymous" else account
    handler.accounts = None if case == "no_store" else tmp_path
    handler.local_user_id = account.id if case in {"preview", "disabled", "reader"} else None
    handler.auth_routes = AuthRoutes(tmp_path, None, {}) if case == "anonymous" else None
    routes = _AppRoutes(tmp_path, b"", {}, {}, None, None, None, preview=case == "preview")
    with pytest.raises(http_base.Reply) as caught:
        _diagnostics_request(handler, urlsplit(diagnostics.PATH), routes)
    assert caught.value.status == 403
