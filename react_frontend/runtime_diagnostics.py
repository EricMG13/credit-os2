"""Path-free projection of a startup-owned runtime readiness snapshot."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import get_args

from deploy_vii.ocr_runtime import OcrComponent, OcrState
from deploy_vii.runtime.readiness import PackageIssue, PackageReadiness, RuntimeReadiness
from deploy_workflow import http_base

PATH = "/connected/admin/runtime-diagnostics"
_PACKAGES = frozenset(
    {
        "annotated-types",
        "anyio",
        "certifi",
        "et-xmlfile",
        "github-copilot-sdk",
        "h11",
        "httpcore",
        "httpx",
        "idna",
        "openpyxl",
        "pydantic",
        "pydantic-core",
        "pypdf",
        "pypdfium2",
        "python-dateutil",
        "six",
        "typing-extensions",
        "typing-inspection",
    }
)
_VERSION = re.compile(r"[0-9]+(?:\.[0-9]+){0,3}(?:[a-z][0-9]+)?\Z")
_PACKAGE_ISSUES = frozenset(get_args(PackageIssue.__value__))


@dataclass(frozen=True)
class Snapshot:
    """Startup observations and independent statuses. None means unknown."""

    runtime: RuntimeReadiness
    packages: Mapping[str, PackageReadiness]
    release_version: str | None = None
    cli_ready: bool | None = None
    rollback_available: bool | None = None


def _version(value: str | None) -> str | None:
    return value if value is not None and _VERSION.fullmatch(value) else None


def _state(value: bool | None) -> str:
    return "unknown" if value is None else "ready" if value else "unavailable"


def project(snapshot: Snapshot | None) -> dict[str, object]:
    """Allowlist values as well as fields; never serialize source objects or errors."""
    if snapshot is None:
        return {"available": False}
    runtime = snapshot.runtime
    ocr = runtime.ocr
    ocr_state = ocr.state if ocr.state in get_args(OcrState.__value__) else "unchecked"
    component = ocr.component if ocr.component in get_args(OcrComponent.__value__) else None
    packages = []
    for name, package in sorted(snapshot.packages.items()):
        if name not in _PACKAGES:
            continue
        packages.append(
            {
                "name": name,
                "required": package.required,
                "declared": _version(package.declared_version),
                "installed": _version(package.installed_version),
                "loaded": _version(package.loaded_version),
                "load_state": package.load_state
                if package.load_state in {"loaded", "installed_only", "unknown"}
                else "unknown",
                "issue": package.issue if package.issue in _PACKAGE_ISSUES else None,
            }
        )
    return {
        "available": True,
        "release": _version(snapshot.release_version),
        "python": _version(runtime.python),
        "architecture": (
            "64-bit" if runtime.bits == 64 else "32-bit" if runtime.bits == 32 else None
        ),
        "platform": (
            runtime.platform if runtime.platform in {"win_amd64", "win_arm64", "win32"} else None
        ),
        "interpreter": _state(runtime.interpreter_matches),
        "offline": _state(runtime.offline_ready),
        "sdk_import": _state(runtime.sdk_import_verified if runtime.offline_ready else None),
        "cli": _state(snapshot.cli_ready),
        "rollback": _state(snapshot.rollback_available),
        "ocr": {"state": ocr_state, "component": component},
        "packages": packages,
        "unlisted_packages": sum(name not in _PACKAGES for name in snapshot.packages),
    }


def reply(method: str, *, authorized: bool, snapshot: Snapshot | None) -> http_base.Reply:
    headers = {"Cache-Control": "no-store"}
    if not authorized:
        return http_base.Reply(403, {"error": "forbidden"}, headers)
    if method != "GET":
        return http_base.Reply(405, {"error": "method_not_allowed"}, {**headers, "Allow": "GET"})
    return http_base.Reply(200, project(snapshot), headers)
