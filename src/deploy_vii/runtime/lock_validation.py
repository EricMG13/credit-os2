"""Compare a runtime contract with the release's independently verified lock."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .manifest import RuntimeContractError, RuntimeDeclaration, RuntimeManifest, parse_manifest


def _one(index: dict[str, list[dict[str, Any]]], name: str) -> dict[str, Any]:
    entries = index.get(name, [])
    if len(entries) != 1:
        raise RuntimeContractError(f"expected one locked runtime entry for {name}")
    return entries[0]


def _lock_index(lock: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    index: dict[str, list[dict[str, Any]]] = {}
    for package in lock["package"]:
        index.setdefault(package["name"], []).append(package)
    return index


def _edges(entries: list[dict[str, Any]]) -> set[str]:
    if any(edge.keys() != {"name"} for edge in entries):
        raise RuntimeContractError("conditional or extra runtime lock edges are not supported")
    return {edge["name"] for edge in entries}


def _direct(entries: list[str], index: dict[str, list[dict[str, Any]]]) -> set[str]:
    names = set()
    for entry in entries:
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)==([A-Za-z0-9.+!]+)", entry)
        if not match:
            raise RuntimeContractError("runtime dependencies must be unconditional exact pins")
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        if _one(index, name)["version"] != match.group(2):
            raise RuntimeContractError(f"{name} pin does not match the lock")
        names.add(name)
    return names


def _closure(roots: set[str], index: dict[str, list[dict[str, Any]]]) -> set[str]:
    pending, visited = roots.copy(), set()
    while pending:
        name = pending.pop()
        visited.add(name)
        pending.update(_edges(_one(index, name).get("dependencies", [])) - visited)
    return visited


def _compatible_wheel(parts: list[str]) -> bool:
    python, abi, platform = (part.split(".") for part in parts[-3:])
    if not ({"win_amd64", "any"} & set(platform)):
        return False
    return (
        "cp313" in python
        and bool({"cp313", "abi3", "none"} & set(abi))
        or "abi3" in abi
        and any(f"cp3{minor}" in python for minor in range(2, 13))
        or bool({"py3", "py313"} & set(python))
        and "none" in abi
    )


def validate_locked_manifest(
    manifest: RuntimeManifest, project: dict[str, Any], lock: dict[str, Any]
) -> RuntimeManifest:
    """Validate complete serialized inventory against trusted release inputs."""
    manifest = parse_manifest(manifest.to_json())
    try:
        target = RuntimeDeclaration.parse(project["tool"]["credit-os"]["windows-runtime"])
        if manifest.declaration != target or lock["version"] != 1:
            raise RuntimeContractError("runtime declaration does not match trusted release")
        index = _lock_index(lock)
        metadata = project["project"]
        root = _one(index, metadata["name"])
        extras = metadata["optional-dependencies"]
        locked_extras = root["optional-dependencies"]
        if extras.keys() != {"work-pc"} or locked_extras.keys() != {"work-pc"}:
            raise RuntimeContractError("unsupported runtime capability declarations")
        direct = _direct(metadata["dependencies"], index)
        optional = _direct(extras["work-pc"], index)
        if direct != _edges(root["dependencies"]) or optional != _edges(locked_extras["work-pc"]):
            raise RuntimeContractError("project and lock runtime packages disagree")
        required = _closure(direct, index)
        if manifest.packages.keys() != required | _closure(optional, index):
            raise RuntimeContractError("runtime package inventory does not match trusted lock")
        for name, selected in manifest.packages.items():
            package = _one(index, name)
            parts = selected.wheel.removesuffix(".whl").split("-")
            wheel_name = re.sub(r"[-_.]+", "-", parts[0]).lower()
            if (
                wheel_name != name
                or parts[1] != selected.version
                or selected.version != package["version"]
                or selected.required != (name in required)
                or not _compatible_wheel(parts)
            ):
                raise RuntimeContractError(f"runtime wheel identity mismatch for {name}")
            if "registry" not in package["source"] or not any(
                urlsplit(wheel["url"]).path.rsplit("/", 1)[-1] == selected.wheel
                and wheel["hash"] == "sha256:" + selected.sha256
                for wheel in package.get("wheels", [])
            ):
                raise RuntimeContractError(f"runtime wheel not in trusted lock for {name}")
    except (KeyError, TypeError, IndexError) as error:
        raise RuntimeContractError("invalid trusted runtime lock") from error
    return manifest


def validate_release_manifest(manifest: RuntimeManifest, release_root: Path) -> RuntimeManifest:
    """Read lock inputs from the already verified release, never from the manifest."""
    try:
        project = tomllib.loads((release_root / "pyproject.toml").read_text(encoding="utf-8"))
        lock = tomllib.loads((release_root / "uv.lock").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise RuntimeContractError("cannot read trusted release runtime inputs") from error
    return validate_locked_manifest(manifest, project, lock)
