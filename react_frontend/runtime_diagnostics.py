"""Path-free projection of the installed desktop's startup observations."""

from __future__ import annotations

import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from typing import get_args

from deploy_vii.ocr_runtime import OcrComponent, OcrReadiness, OcrState
from deploy_vii.ocr_selection import check_ocr
from deploy_vii.runtime.ocr_environment import OCR_ENVIRONMENT, settings_from_environment
from deploy_vii.runtime.readiness import PackageIssue, PackageReadiness, RuntimeReadiness
from deploy_workflow import http_base

PATH = "/connected/admin/runtime-diagnostics"
_PACKAGE_NAMES = (
    "annotated-types anyio certifi et-xmlfile github-copilot-sdk h11 httpcore httpx idna "
    "openpyxl pydantic pydantic-core pypdf pypdfium2 python-dateutil typing-extensions "
    "typing-inspection tzdata"
)
_PACKAGES = frozenset(_PACKAGE_NAMES.split())
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){0,3}(?:[a-z][0-9]+)?")
_REVISION = re.compile(r"[0-9a-f]{40}")
_PACKAGE_ISSUES = frozenset(get_args(PackageIssue.__value__))


@dataclass(frozen=True)
class Snapshot:
    runtime: RuntimeReadiness
    source_revision: str
    rollback_available: bool | None  # None means there is no previous release.
    cli_ready: bool | None


def _version(value: str | None) -> str | None:
    return value if value is not None and _VERSION.fullmatch(value) else None


def _state(value: bool | None) -> str:
    return "unknown" if value is None else "ready" if value else "unavailable"


def _package(name: str, report: PackageReadiness) -> dict[str, object]:
    return {
        "name": name,
        "required": report.required,
        "declared": _version(report.declared_version),
        "installed": _version(report.installed_version),
        "loaded": _version(report.loaded_version),
        "load_state": report.load_state
        if report.load_state in {"loaded", "installed_only", "unknown"}
        else "unknown",
        "issue": report.issue if report.issue in _PACKAGE_ISSUES else None,
    }


def observe_ocr(environment: Mapping[str, str]) -> OcrReadiness:
    configured = any(name in environment for name in OCR_ENVIRONMENT.values())
    if not configured:
        pdftoppm = shutil.which("pdftoppm")
        tesseract = shutil.which("tesseract")
        if pdftoppm and tesseract:
            return OcrReadiness("path")
        if pdftoppm or tesseract:
            return OcrReadiness("missing", "tesseract" if pdftoppm else "pdftoppm")
    return check_ocr(settings_from_environment(environment))


def project(snapshot: Snapshot | None) -> dict[str, object]:
    """Allowlist values as well as fields; never serialize the source objects."""
    if snapshot is None:
        return {"available": False}
    runtime = snapshot.runtime
    revision = snapshot.source_revision
    ocr = runtime.ocr
    ocr_state = ocr.state if ocr.state in get_args(OcrState.__value__) else "unchecked"
    component = ocr.component if ocr.component in get_args(OcrComponent.__value__) else None
    packages = [
        _package(name, package)
        for name, package in sorted(runtime.packages.items())
        if name in _PACKAGES
    ]
    rollback = snapshot.rollback_available
    return {
        "available": True,
        "release": revision if _REVISION.fullmatch(revision) else None,
        "python": _version(runtime.python),
        "architecture": {32: "32-bit", 64: "64-bit"}.get(runtime.bits),
        "platform": (
            runtime.platform if runtime.platform in {"win_amd64", "win_arm64", "win32"} else None
        ),
        "interpreter": _state(runtime.interpreter_matches),
        "offline": _state(runtime.offline_ready),
        "sdk_import": _state(runtime.sdk_import_verified if runtime.offline_ready else None),
        "cli": "not_checked" if snapshot.cli_ready is None else _state(snapshot.cli_ready),
        "rollback": "none" if rollback is None else "ready" if rollback else "archive_missing",
        "ocr": {"state": ocr_state, "component": component},
        "packages": packages,
        "unlisted_packages": len(runtime.packages) - len(packages),
    }


def reply(method: str, *, authorized: bool, snapshot: Snapshot | None) -> http_base.Reply:
    headers = {"Cache-Control": "no-store"}
    if not authorized:
        return http_base.Reply(403, {"error": "forbidden"}, headers)
    if method != "GET":
        return http_base.Reply(405, {"error": "method_not_allowed"}, {**headers, "Allow": "GET"})
    return http_base.Reply(200, project(snapshot), headers)
