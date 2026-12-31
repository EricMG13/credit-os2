"""The Windows runtime contract shared by preparation, packaging and startup."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

FORMAT_VERSION = 1
BOOTSTRAP_VERSION = 1
ACTIVE_PAIR_VERSION = 1
OCR_TOOLS = ("pdftoppm", "tesseract")
PROBES = {
    "pydantic-core": "pydantic_core._pydantic_core",
    "pydantic": "pydantic",
    "pypdf": "pypdf",
    "openpyxl": "openpyxl",
    "pypdfium2": "pypdfium2.raw",
    "github-copilot-sdk": "copilot",
}
PDFIUM_PACKAGE = "pypdfium2"
STATE_FAMILIES = frozenset(
    {
        "accounts",
        "signal",
        "market",
        "library",
        "reporting",
        "run_records",
        "workflow_layout",
        "screens",
        "coverage",
    }
)


class RuntimeContractError(ValueError):
    """An incomplete, inconsistent, or unsupported release runtime contract."""


@dataclass(frozen=True)
class RuntimeDeclaration:
    python: str
    platform: str
    abi: str
    bootstrap: int
    active_pair: int
    ocr_language: str
    data_schema: dict[str, int]

    @classmethod
    def parse(cls, raw: object) -> RuntimeDeclaration:
        if not isinstance(raw, dict) or raw.keys() != cls.__dataclass_fields__.keys():
            raise RuntimeContractError("invalid Windows runtime declaration")
        patch = raw["python"]
        if not isinstance(patch, str) or not re.fullmatch(r"3\.13\.(0|[1-9][0-9]*)", patch):
            raise RuntimeContractError("expected an exact Windows CPython 3.13 patch")
        if (raw["platform"], raw["abi"]) != ("win_amd64", "cp313"):
            raise RuntimeContractError("expected the Windows x64 CPython ABI")
        bootstrap = _positive_int(raw["bootstrap"], "bootstrap")
        active_pair = _positive_int(raw["active_pair"], "active-pair marker")
        if bootstrap != BOOTSTRAP_VERSION:
            raise RuntimeContractError("unsupported bootstrap version")
        if active_pair != ACTIVE_PAIR_VERSION:
            raise RuntimeContractError("unsupported active-pair marker version")
        if raw["ocr_language"] != "eng":
            raise RuntimeContractError("unsupported OCR language")
        return cls(patch, "win_amd64", "cp313", bootstrap, active_pair, "eng", _schemas(raw))


def _positive_int(value: object, field: str) -> int:
    if type(value) is not int or value < 1:
        raise RuntimeContractError(f"invalid {field} version")
    return value


def _schemas(raw: dict[str, object]) -> dict[str, int]:
    schemas = raw["data_schema"]
    if not isinstance(schemas, dict) or schemas.keys() != STATE_FAMILIES:
        raise RuntimeContractError("incomplete persistent data schema declaration")
    return {name: _positive_int(schemas[name], name) for name in STATE_FAMILIES}


def _sha256(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise RuntimeContractError("invalid SHA-256 in Windows runtime manifest")
    return value


def _native_hashes(raw: object) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise RuntimeContractError("invalid native file inventory")
    hashes = {}
    for path, digest in raw.items():
        if not isinstance(path, str) or any(
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", part) or part.endswith(".")
            for part in path.split("/")
        ):
            raise RuntimeContractError("invalid native file path")
        hashes[path] = _sha256(digest)
    if len({name.casefold() for name in hashes}) != len(hashes):
        raise RuntimeContractError("duplicate Windows native file path")
    return hashes


@dataclass(frozen=True)
class LockedPackage:
    version: str
    wheel: str
    sha256: str
    required: bool
    native_files: dict[str, str]

    @classmethod
    def parse(cls, raw: object) -> LockedPackage:
        if not isinstance(raw, dict) or raw.keys() != cls.__dataclass_fields__.keys():
            raise RuntimeContractError("invalid locked package")
        version, wheel, required = raw["version"], raw["wheel"], raw["required"]
        if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9.+!]+", version):
            raise RuntimeContractError("invalid locked package version")
        if not isinstance(wheel, str) or not re.fullmatch(
            r"[a-zA-Z0-9_.+!-]+(?:-[a-zA-Z0-9_.]+){3}\.whl", wheel
        ):
            raise RuntimeContractError("invalid locked wheel name")
        if type(required) is not bool:
            raise RuntimeContractError("invalid locked package requirement")
        return cls(
            version, wheel, _sha256(raw["sha256"]), required, _native_hashes(raw["native_files"])
        )


@dataclass(frozen=True)
class RuntimeManifest:
    declaration: RuntimeDeclaration
    packages: dict[str, LockedPackage]
    format_version: int = FORMAT_VERSION
    ocr_tools: tuple[str, ...] = OCR_TOOLS

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":")) + "\n"

    @property
    def identity(self) -> str:
        return hashlib.sha256(self.to_json().encode("ascii")).hexdigest()


def _packages(raw: object) -> dict[str, LockedPackage]:
    if not isinstance(raw, dict):
        raise RuntimeContractError("invalid locked package inventory")
    packages = {}
    for name, package in raw.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name):
            raise RuntimeContractError("invalid locked package name")
        packages[name] = LockedPackage.parse(package)
    if not all(
        name in packages and packages[name].required for name in PROBES if name != PDFIUM_PACKAGE
    ):
        raise RuntimeContractError("incomplete required package inventory")
    if PDFIUM_PACKAGE not in packages:
        raise RuntimeContractError("missing PDFium capability declaration")
    _require_native_inventory(packages)
    return packages


def _require_native_inventory(packages: dict[str, LockedPackage]) -> None:
    core = packages["pydantic-core"].native_files
    if not any(re.fullmatch(r"pydantic_core/_pydantic_core\..+\.pyd", name) for name in core):
        raise RuntimeContractError("missing locked Pydantic Core extension")
    pdfium_dll(packages[PDFIUM_PACKAGE])


def pdfium_dll(package: LockedPackage) -> str:
    matches = [
        name for name in package.native_files if name.rsplit("/", 1)[-1].lower() == "pdfium.dll"
    ]
    if len(matches) != 1:
        raise RuntimeContractError("expected one locked PDFium DLL")
    return matches[0]


def _unique_members(pairs: list[tuple[str, object]]) -> dict[str, object]:
    members = dict(pairs)
    if len(members) != len(pairs):
        raise RuntimeContractError("duplicate Windows runtime manifest field")
    return members


def parse_manifest(content: str) -> RuntimeManifest:
    raw = json.loads(content, object_pairs_hook=_unique_members)
    if not isinstance(raw, dict) or raw.keys() != RuntimeManifest.__dataclass_fields__.keys():
        raise RuntimeContractError("invalid Windows runtime manifest")
    if _positive_int(raw["format_version"], "manifest") != FORMAT_VERSION:
        raise RuntimeContractError("unsupported Windows runtime manifest version")
    if raw["ocr_tools"] != list(OCR_TOOLS):
        raise RuntimeContractError("incomplete OCR tool requirements")
    return RuntimeManifest(RuntimeDeclaration.parse(raw["declaration"]), _packages(raw["packages"]))


def read_manifest(path: Path) -> RuntimeManifest:
    return parse_manifest(path.read_text(encoding="utf-8"))
