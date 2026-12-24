"""Validate the selected interpreter and observe packages without launching a provider."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import platform
import re
import struct
import sys
import sysconfig
from collections import defaultdict
from contextlib import closing
from dataclasses import asdict, dataclass, replace
from email.parser import Parser
from importlib import import_module, metadata
from importlib.machinery import ExtensionFileLoader
from itertools import product
from pathlib import Path
from types import ModuleType
from typing import Literal

from deploy_vii.ocr_runtime import OcrReadiness

from .lock_validation import validate_release_manifest
from .manifest import (
    PDFIUM_PACKAGE,
    PROBES,
    LockedPackage,
    RuntimeContractError,
    RuntimeDeclaration,
    RuntimeManifest,
    pdfium_dll,
    read_manifest,
)

LOGGER = logging.getLogger(__name__)

_SDK = "github-copilot-sdk"
_CORE = "pydantic-core"
_VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+!-]{0,63}")
_TOP_LEVEL_RECORD = re.compile(r"([^/.]+)(?:\.py|/__init__\.py|\.[^/]+\.pyd)")
_OPTIONAL_CAPABILITY_ISSUES = frozenset(
    {"missing", "native_file_missing", "native_file_unreadable", "import_failed"}
)
type PackageIssue = Literal[
    "missing",
    "ambiguous",
    "wrong_version",
    "wrong_wheel",
    "metadata_error",
    "native_file_missing",
    "native_file_unreadable",
    "native_file_outside_release",
    "native_hash_mismatch",
    "import_failed",
    "import_identity_mismatch",
]
type LoadState = Literal["loaded", "installed_only", "unknown"]


@dataclass(frozen=True)
class PackageReadiness:
    required: bool
    declared_version: str
    installed_version: str | None = None
    load_state: LoadState = "unknown"
    loaded_version: str | None = None
    issue: PackageIssue | None = None


@dataclass(frozen=True)
class RuntimeReadiness:
    python: str
    platform: str
    bits: int
    interpreter_matches: bool
    sqlite_fts5: bool | None
    offline_ready: bool
    sdk_import_verified: bool
    packages: dict[str, PackageReadiness]
    ocr: OcrReadiness


def _version(value: object) -> str | None:
    return value if isinstance(value, str) and _VERSION.fullmatch(value) else None


def _interpreter_matches(target: RuntimeDeclaration, wheel_platform: str, bits: int) -> bool:
    return (
        sys.platform == "win32"
        and sys.implementation.name == "cpython"
        and sys.version_info.releaselevel == "final"
        and platform.python_version() == target.python
        and wheel_platform == target.platform
        and bits == 64
        and not sysconfig.get_config_var("Py_GIL_DISABLED")
        and not hasattr(sys, "gettotalrefcount")
        and sysconfig.get_config_var("EXT_SUFFIX") == f".{target.abi}-{target.platform}.pyd"
    )


def _wheel_tags(wheel: str) -> set[str]:
    _, python, abi, wheel_platform = wheel.removesuffix(".whl").rsplit("-", 3)
    return {
        "-".join(parts)
        for parts in product(python.split("."), abi.split("."), wheel_platform.split("."))
    }


@dataclass(frozen=True)
class _Installed:
    root: Path
    records: frozenset[str]

    def relative(self, module: ModuleType) -> str | None:
        filename = _module_file(module)
        if filename is None or not filename.is_relative_to(self.root):
            return None
        return filename.relative_to(self.root).as_posix().lower()


def _module_file(module: ModuleType) -> Path | None:
    filename = vars(module).get("__file__")
    if not isinstance(filename, str) or not Path(filename).is_absolute():
        return None
    try:
        return Path(filename).resolve()
    except (OSError, RuntimeError):
        return None


def _native_issue(package: LockedPackage, installed: _Installed) -> PackageIssue | None:
    for name, expected in package.native_files.items():
        if name.lower() not in installed.records:
            return "native_file_missing"
        try:
            file = (installed.root / name).resolve(strict=True)
            if not file.is_relative_to(installed.root):
                return "native_file_outside_release"
            with file.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                    return "native_hash_mismatch"
        except FileNotFoundError:
            return "native_file_missing"
        except (OSError, RuntimeError):
            return "native_file_unreadable"
    return None


def _inventory(name: str, package: LockedPackage) -> tuple[PackageReadiness, _Installed | None]:
    declared = PackageReadiness(package.required, package.version)
    found = list(metadata.distributions(name=name))
    if len(found) != 1:
        issue: PackageIssue = "missing" if not found else "ambiguous"
        return replace(declared, issue=issue), None
    dist = found[0]
    declared = replace(declared, installed_version=_version(dist.version))
    records = dist.files
    installed = (
        _Installed(
            Path(str(dist.locate_file(""))).resolve(),
            frozenset(path.as_posix().lower() for path in records),
        )
        if records
        else None
    )
    if declared.installed_version != package.version:
        return replace(declared, issue="wrong_version"), installed
    try:
        wheel = Parser().parsestr(dist.read_text("WHEEL") or "", headersonly=True)
    except (OSError, ValueError, RuntimeError):
        return replace(declared, issue="metadata_error"), installed
    if set(wheel.get_all("Tag", [])) != _wheel_tags(package.wheel):
        return replace(declared, issue="wrong_wheel"), installed
    if installed is None:
        return replace(declared, issue="metadata_error"), None
    return replace(declared, issue=_native_issue(package, installed)), installed


def _package_inventory(
    manifest: RuntimeManifest,
) -> tuple[dict[str, PackageReadiness], dict[str, _Installed]]:
    reports = {}
    installed = {}
    for name, package in manifest.packages.items():
        try:
            reports[name], located = _inventory(name, package)
        except (OSError, ValueError, RuntimeError):
            reports[name] = PackageReadiness(
                package.required, package.version, issue="metadata_error"
            )
            continue
        if located is not None:
            installed[name] = located
    return reports, installed


def _expected_owners(
    reports: dict[str, PackageReadiness], installed: dict[str, _Installed]
) -> dict[str, str]:
    expected = {
        match[1]: name
        for name, dist in installed.items()
        for record in dist.records
        if (match := _TOP_LEVEL_RECORD.fullmatch(record)) is not None
    }
    for name, module in PROBES.items():
        if name in reports:
            expected[module.partition(".")[0]] = name
            expected[module] = name
    return expected


def _loaded(
    reports: dict[str, PackageReadiness], installed: dict[str, _Installed]
) -> dict[str, PackageReadiness]:
    owners = {(dist.root, path): name for name, dist in installed.items() for path in dist.records}
    loaded: defaultdict[str, set[str]] = defaultdict(set)
    roots = {dist.root for dist in installed.values()}
    expected_owners = _expected_owners(reports, installed)
    foreign: set[str] = set()
    for module_name, module in sys.modules.copy().items():
        if not isinstance(module, ModuleType):
            continue
        path = _module_file(module)
        owner = None
        for root in roots:
            if path is not None and path.is_relative_to(root):
                owner = owners.get((root, path.relative_to(root).as_posix().lower()))
                if owner is not None:
                    loaded[owner]
                    break
        expected = expected_owners.get(module_name.lower())
        if expected is not None and owner != expected:
            foreign.add(expected)
            loaded[expected]
        name = expected or owner
        if (
            name is not None
            and "." not in module_name
            and (version := _version(vars(module).get("__version__"))) is not None
        ):
            loaded[name].add(version)
    result = reports.copy()
    for name, report in reports.items():
        observed_versions = loaded.get(name)
        if observed_versions is None:
            if name in installed:
                result[name] = replace(report, load_state="installed_only")
        else:
            loaded_version = next(iter(observed_versions)) if len(observed_versions) == 1 else None
            result[name] = replace(
                report,
                load_state="loaded",
                loaded_version=loaded_version,
                issue=report.issue or ("import_identity_mismatch" if name in foreign else None),
            )
    return result


def _pdfium_matches(module: ModuleType, installed: _Installed, package: LockedPackage) -> bool:
    path = pdfium_dll(package)
    dll = ctypes.CDLL(str(installed.root / path))
    actual = ctypes.cast(module.FPDF_GetLastError, ctypes.c_void_p).value
    return actual == ctypes.cast(dll.FPDF_GetLastError, ctypes.c_void_p).value


def _probe_identity(
    name: str, installed: _Installed, package: LockedPackage
) -> PackageIssue | None:
    module_name = PROBES[name]
    try:
        module = import_module(module_name)
        path = installed.relative(module)
        if path not in installed.records:
            return "import_identity_mismatch"
        if name == _CORE and (
            path not in {file.lower() for file in package.native_files}
            or not isinstance(module.__loader__, ExtensionFileLoader)
        ):
            return "import_identity_mismatch"
        if name == PDFIUM_PACKAGE and not _pdfium_matches(module, installed, package):
            return "import_identity_mismatch"
        actual = _version(getattr(module, "__version__", None))
        if actual is not None and actual != package.version:
            return "import_identity_mismatch"
    except Exception:
        LOGGER.exception("Could not probe runtime module %s", module_name)
        return "import_failed"
    return None


def _sqlite_supports_fts5() -> bool:
    try:
        import sqlite3
    except Exception:
        LOGGER.exception("Could not import sqlite3 for the FTS5 probe")
        return False
    try:
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE VIRTUAL TABLE support_probe USING fts5(content)")
    except sqlite3.Error:
        return False
    return True


def _package_ready(report: PackageReadiness) -> bool:
    return report.issue is None or (
        not report.required and report.issue in _OPTIONAL_CAPABILITY_ISSUES
    )


def preflight(
    manifest: RuntimeManifest, *, release_root: Path | None = None, ocr: OcrReadiness | None = None
) -> RuntimeReadiness:
    """Read-only check before opening state. Loaded state includes this process's probes."""
    if not (sys.dont_write_bytecode and sys.flags.isolated):
        raise RuntimeContractError("run the offline preflight with Python -I -B")
    if release_root is None:
        raise RuntimeContractError("trusted verified release root is required")
    manifest = validate_release_manifest(manifest, release_root)
    wheel_platform = sysconfig.get_platform().replace("-", "_")
    bits = struct.calcsize("P") * 8
    matches = _interpreter_matches(manifest.declaration, wheel_platform, bits)
    reports, installed = _package_inventory(manifest)
    ready = matches and all(map(_package_ready, reports.values()))
    fts5 = _sqlite_supports_fts5() if ready else None
    offline_ready, sdk_verified = bool(fts5), False
    for name in PROBES:
        if not offline_ready or name not in installed or reports[name].issue is not None:
            continue
        issue = _probe_identity(name, installed[name], manifest.packages[name])
        report = replace(reports[name], issue=issue)
        reports[name] = report
        if name == _SDK:
            sdk_verified = issue is None
        else:
            offline_ready = _package_ready(report)
    reports = _loaded(reports, installed)
    offline_ready = offline_ready and all(
        _package_ready(report) or (name == _SDK and report.issue == "import_failed")
        for name, report in reports.items()
    )
    sdk_verified = sdk_verified and reports[_SDK].issue is None
    return RuntimeReadiness(
        platform.python_version(),
        wheel_platform,
        bits,
        matches,
        fts5,
        offline_ready,
        sdk_verified,
        reports,
        ocr or OcrReadiness("unchecked"),
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--release-root", type=Path)
    args = parser.parse_args()
    if not (sys.dont_write_bytecode and sys.flags.isolated):
        parser.exit(2, "run the offline preflight with Python -I -B\n")
    try:
        report = preflight(read_manifest(args.manifest), release_root=args.release_root)
    except (OSError, ValueError) as error:
        detail = str(error) if isinstance(error, RuntimeContractError) else type(error).__name__
        parser.exit(2, f"invalid or unsupported runtime manifest ({detail})\n")
    print(json.dumps(asdict(report), sort_keys=True))
    return 0 if report.offline_ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
