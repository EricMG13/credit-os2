"""Plan or verify a Windows runtime from the project lock and an approved wheelhouse."""

from __future__ import annotations

import argparse
import hashlib
import tomllib
from dataclasses import replace
from io import BufferedReader
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import Tag, compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

from deploy_vii.runtime.manifest import (
    LockedPackage,
    RuntimeContractError,
    RuntimeDeclaration,
    RuntimeManifest,
    parse_manifest,
)

PROJECT = Path(__file__).resolve().parents[1]
_EXTRA = "work-pc"


def _wheel_ranks(target: RuntimeDeclaration) -> dict[Tag, int]:
    platforms = [target.platform]
    tags = [
        *cpython_tags((3, 13), abis=[target.abi], platforms=platforms),
        *compatible_tags((3, 13), interpreter=target.abi, platforms=platforms),
    ]
    return {tag: rank for rank, tag in enumerate(dict.fromkeys(tags))}


def _select_wheel(
    package: dict[str, Any], ranks: dict[Tag, int], *, required: bool
) -> LockedPackage:
    name, version = package["name"], package["version"]
    candidates = []
    if "registry" not in package["source"]:
        raise RuntimeContractError(f"{name}=={version} lacks a registry wheel lock")
    for wheel in package.get("wheels", []):
        filename = urlsplit(wheel["url"]).path.rsplit("/", 1)[-1]
        wheel_name, wheel_version, _, tags = parse_wheel_filename(filename)
        if wheel_name != name or str(wheel_version) != version:
            raise RuntimeContractError(f"inconsistent locked wheel for {name}=={version}")
        compatible = ranks.keys() & tags
        if compatible:
            candidates.append((min(ranks[tag] for tag in compatible), filename, wheel["hash"]))
    candidates.sort()
    if not candidates:
        raise RuntimeContractError(f"no locked Windows x64 wheel for {name}=={version}")
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        raise RuntimeContractError(f"ambiguous locked Windows wheels for {name}=={version}")
    _, filename, digest = candidates[0]
    if not digest.startswith("sha256:"):
        raise RuntimeContractError(f"missing locked SHA-256 for {filename}")
    return LockedPackage.parse(
        {
            "version": version,
            "wheel": filename,
            "sha256": digest.removeprefix("sha256:"),
            "required": required,
            "native_files": {},
        }
    )


def _lock_index(lock: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    packages: dict[str, list[dict[str, Any]]] = {}
    for package in lock["package"]:
        packages.setdefault(package["name"], []).append(package)
    return packages


def _one_locked(index: dict[str, list[dict[str, Any]]], name: str) -> dict[str, Any]:
    candidates = index.get(name, [])
    if len(candidates) != 1:
        raise RuntimeContractError(f"expected one locked runtime entry for {name}")
    return candidates[0]


def _edges(dependencies: list[dict[str, Any]]) -> set[str]:
    if any(edge.keys() != {"name"} for edge in dependencies):
        raise RuntimeContractError("conditional or extra runtime lock edges are not supported")
    return {edge["name"] for edge in dependencies}


def _direct(declarations: list[str], index: dict[str, list[dict[str, Any]]]) -> set[str]:
    result: set[str] = set()
    for declaration in declarations:
        req = Requirement(declaration)
        name = canonicalize_name(req.name)
        locked = _one_locked(index, name)
        if req.marker or req.extras or req.url or str(req.specifier) != f"=={locked['version']}":
            raise RuntimeContractError(
                f"{name} must be an unconditional exact pin matching the lock"
            )
        result.add(name)
    return result


def _closure(roots: set[str], index: dict[str, list[dict[str, Any]]]) -> set[str]:
    pending = roots.copy()
    visited: set[str] = set()
    while pending:
        name = pending.pop()
        visited.add(name)
        package = _one_locked(index, name)
        pending.update(_edges(package.get("dependencies", [])) - visited)
    return visited


def derive_requirements(project: dict[str, Any], lock: dict[str, Any]) -> RuntimeManifest:
    target = RuntimeDeclaration.parse(project["tool"]["credit-os"]["windows-runtime"])
    metadata = project["project"]
    for constraint in (metadata["requires-python"], lock["requires-python"]):
        if target.python not in SpecifierSet(constraint):
            raise RuntimeContractError("declared Windows Python patch conflicts with the lock")
    if lock["version"] != 1:
        raise RuntimeContractError("unsupported uv.lock format")
    index = _lock_index(lock)
    root = _one_locked(index, metadata["name"])
    extras = metadata["optional-dependencies"]
    locked_extras = root["optional-dependencies"]
    if extras.keys() != {_EXTRA} or locked_extras.keys() != {_EXTRA}:
        raise RuntimeContractError("unsupported runtime capability declarations")
    direct = _direct(metadata["dependencies"], index)
    optional = _direct(extras[_EXTRA], index)
    if direct != _edges(root["dependencies"]):
        raise RuntimeContractError("project and lock required packages disagree")
    if optional != _edges(locked_extras[_EXTRA]):
        raise RuntimeContractError("project and lock work-pc packages disagree")
    required = _closure(direct, index)
    names = required | _closure(optional, index)
    ranks = _wheel_ranks(target)
    packages = {
        name: _select_wheel(_one_locked(index, name), ranks, required=name in required)
        for name in sorted(names)
    }
    return RuntimeManifest(target, packages)


def _native_inventory(wheelhouse: Path, package: LockedPackage) -> dict[str, str]:
    try:
        with (wheelhouse / package.wheel).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != package.sha256:
                raise RuntimeContractError(f"SHA-256 mismatch for approved wheel {package.wheel}")
            source.seek(0)
            with ZipFile(source) as archive:
                return _hash_native_members(archive)
    except FileNotFoundError:
        raise RuntimeContractError(
            f"approved wheelhouse lacks {package.wheel} (sha256:{package.sha256})"
        ) from None
    except (OSError, BadZipFile) as error:
        raise RuntimeContractError(
            f"cannot read approved wheel {package.wheel} ({type(error).__name__})"
        ) from None


def _hash_native_members(archive: ZipFile) -> dict[str, str]:
    native = {}
    for member in archive.infolist():
        if member.filename.lower().endswith((".dll", ".pyd")):
            if member.filename in native or ".data/" in member.filename:
                raise RuntimeContractError("unsupported native wheel layout")
            with archive.open(member) as source:
                native[member.filename] = hashlib.file_digest(
                    cast(BufferedReader, source), "sha256"
                ).hexdigest()
    return native


def verify_wheelhouse(plan: RuntimeManifest, wheelhouse: Path) -> RuntimeManifest:
    packages = {}
    blockers = []
    for name, package in plan.packages.items():
        try:
            packages[name] = replace(package, native_files=_native_inventory(wheelhouse, package))
        except RuntimeContractError as error:
            blockers.append(str(error))
    if blockers:
        raise RuntimeContractError("\n".join(blockers))
    return parse_manifest(replace(plan, packages=packages).to_json())


def _requirements(plan: RuntimeManifest) -> str:
    return "".join(
        f"{name}=={pkg.version} --hash=sha256:{pkg.sha256}\n" for name, pkg in plan.packages.items()
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=PROJECT)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--requirements", action="store_true", help="print locked requirements")
    modes.add_argument("--wheelhouse", type=Path, help="verify approved wheels and print manifest")
    args = parser.parse_args()
    try:
        project = tomllib.loads((args.project / "pyproject.toml").read_text(encoding="utf-8"))
        lock = tomllib.loads((args.project / "uv.lock").read_text(encoding="utf-8"))
        plan = derive_requirements(project, lock)
        if args.requirements:
            print(_requirements(plan), end="")
        else:
            print(verify_wheelhouse(plan, args.wheelhouse).to_json(), end="")
    except RuntimeContractError as error:
        parser.exit(1, f"{error}\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"could not read the project runtime lock ({type(error).__name__})\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
