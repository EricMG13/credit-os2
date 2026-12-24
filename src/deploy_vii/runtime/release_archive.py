"""Verify a release before extraction and recheck its staged inventory.

The caller owns staging isolation and update locking. This module never activates.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tomllib
import zlib
from copy import copy
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import cast
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*\\')
WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul", "conin$", "conout$"}
    | {device + digit for device in ("com", "lpt") for digit in "0123456789¹²³"}
)
SHIPPED_SCRIPTS = {
    "Run-React-Proof.cmd",
    "apps/issuer-library/packaging/Smoke-test.ps1",
    "windows/Start Credit OS.cmd",
}
EXECUTABLE_SUFFIX = re.compile(
    r"\.(?:bat|cmd|com|cpl|hta|jse|lnk|msi|pif|ps1|psm1|reg|scr|url|vbe|vbs|wsf)\Z"
)

# Mirrors is_credential_file in tests/test_repo_rules.py (not imported from tests/).
CREDENTIAL_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".jks")
CREDENTIAL_DIRS = frozenset({"private", ".copilot-home"})
CREDENTIAL_SSH_KEYS = ("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa")
CREDENTIAL_NAMES = frozenset({".netrc", ".npmrc", ".pypirc", "credentials.json"})


def _is_credential_name(low: str) -> bool:
    if low in CREDENTIAL_NAMES:
        return True
    if any(low == prefix or low.startswith(f"{prefix}.") for prefix in CREDENTIAL_SSH_KEYS):
        return True
    return low.startswith("credentials.") and low.endswith(".json")


def _is_unsafe_segment(part: str) -> bool:
    if part in {"", ".", ".."}:
        return True
    if any(ch in WINDOWS_ILLEGAL_CHARS or ord(ch) < 32 for ch in part):
        return True
    if part.endswith((".", " ")):
        return True
    low = part.casefold()
    if low in {".env", "node_modules", ".venv", "__pycache__", ".pytest_cache"}:
        return True
    if low.startswith(".env.") and low != ".env.example":
        return True
    return low.split(".", 1)[0].rstrip(" ") in WINDOWS_RESERVED_NAMES


def _is_unsafe_archive_path(
    name: str, *, is_symlink: bool, reject_web_dist: bool, is_dir: bool = False
) -> bool:
    if is_symlink or not name:
        return True
    raw = name[:-1] if is_dir and name.endswith("/") else name
    parts = raw.split("/")
    if any(_is_unsafe_segment(part) for part in parts):
        return True
    parts_low = tuple(part.casefold() for part in parts)
    dirs = parts_low if is_dir else parts_low[:-1]
    bad_dir = bool(CREDENTIAL_DIRS.intersection(dirs))
    bad_ext = parts_low[-1].endswith(
        (
            ".rtf",
            ".db",
            ".sqlite",
            ".sqlite3",
            ".db-journal",
            ".db-wal",
            ".db-shm",
            ".sqlite-journal",
            ".sqlite-wal",
            ".sqlite-shm",
            ".sqlite3-journal",
            ".sqlite3-wal",
            ".sqlite3-shm",
            ".pyc",
            ".exe",
            ".dll",
            ".pyd",
            *CREDENTIAL_SUFFIXES,
        )
    )
    bad_name = _is_credential_name(parts_low[-1])
    bad_dist = reject_web_dist and parts_low[:2] == ("web", "dist")
    bad_script = name not in SHIPPED_SCRIPTS and EXECUTABLE_SUFFIX.search(parts_low[-1]) is not None
    return bad_ext or bad_dist or bad_dir or bad_name or bad_script


def _record_archive_path(written: set[str], arcname: str) -> None:
    folded = "/".join(part.rstrip(". ") for part in PurePosixPath(arcname).parts).casefold()
    if folded in written:
        raise ValueError(f"duplicate Windows archive path: {arcname}")
    written.add(folded)


RELEASE_MANIFEST = "release-manifest.json"
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
RUNTIME_MANIFEST = "runtime-manifest.json"
BUILD_MANIFEST = "proof-artifacts/connected-build-manifest.json"
SERVED_MANIFEST = "web/dist/connected-assets/source-provenance.json"
REQUIRED = frozenset(
    {
        "SOURCE-COMMIT.txt",
        RUNTIME_MANIFEST,
        BUILD_MANIFEST,
        SERVED_MANIFEST,
        "web/dist/index.html",
        "web/dist/connected.html",
        "web/dist/front.html",
        "web/dist/data.js",
        "web/dist/snapshot-assets/snapshot.js",
        "web/dist/snapshot-assets/snapshot.css",
        "pyproject.toml",
        "uv.lock",
    }
)
SOURCE_DIRS = (
    "src/",
    "react_frontend/",
    "apps/issuer-library/",
    "proof/",
    "web/src/",
    "web/scripts/",
    "web/public/",
)
SOURCE_FILES = frozenset(
    {
        "AGENTS.md",
        "SOURCE-COMMIT.txt",
        "pyproject.toml",
        "uv.lock",
        "tests/fixtures/cp1-instruction-pr/answer-key.json",
        "web/index.html",
        "web/connected.html",
        "web/front.html",
        "web/snapshot.html",
        "web/package.json",
        "web/package-lock.json",
        "web/tsconfig.json",
        "web/vite.config.ts",
        "web/vite.connected.config.ts",
        "web/vite.front.config.ts",
        "web/vite.snapshot.config.ts",
    }
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(data: bytes) -> object:
    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate JSON member")
        return result

    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def runtime_identity(data: bytes) -> str:
    # Use the installed S1 parser, never code imported from the archive.
    from deploy_vii.runtime.manifest import parse_manifest

    manifest = parse_manifest(data.decode("utf-8"))
    if manifest.to_json().encode("ascii") != data:
        raise ValueError("runtime manifest must use the S1 canonical encoding")
    return manifest.identity


def _safe_names(names: list[str]) -> None:
    seen: set[str] = set()
    spelling: dict[str, str] = {}
    for name in names:
        if _is_unsafe_archive_path(name, is_symlink=False, reject_web_dist=False):
            raise ValueError(f"unsafe release path: {name}")
        _record_archive_path(seen, name)
        parts = name.split("/")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            previous = spelling.setdefault(parent.casefold(), parent)
            if previous != parent:
                raise ValueError("release has case-colliding directories")
    for name in seen:
        parts = name.split("/")
        if any("/".join(parts[:i]) in seen for i in range(1, len(parts))):
            raise ValueError("release file conflicts with a directory")


def _source_provenance(files: dict[str, bytes]) -> tuple[str, int, int]:
    names = sorted(
        name
        for name in files
        if name in SOURCE_FILES
        or (
            name.startswith(SOURCE_DIRS)
            and not {"__pycache__", ".pytest_cache"}.intersection(name.split("/"))
        )
    )
    digest = hashlib.sha256()
    for name in names:
        digest.update(name.encode("utf-8") + b"\0" + files[name] + b"\0")
    return digest.hexdigest(), len(names), sum(len(files[name]) for name in names)


def _validate_contents(files: dict[str, bytes], expected_revision: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", expected_revision):
        raise ValueError("expected revision must be a full lowercase Git SHA")
    prefixes = ("src/", "react_frontend/", "prompts/", "docs/templates/", "web/dist/front-assets/")
    if not REQUIRED <= files.keys() or any(
        not any(name.startswith(prefix) for name in files) for prefix in prefixes
    ):
        raise ValueError("release is missing required assets or backend")
    if files["SOURCE-COMMIT.txt"] != (expected_revision + "\n").encode("ascii"):
        raise ValueError("release source revision mismatch")
    if files[BUILD_MANIFEST] != files[SERVED_MANIFEST]:
        raise ValueError("served and retained build provenance differ")
    build = _json(files[BUILD_MANIFEST])
    # JSON object decoding produces a plain dict; preserve ValueError for bad input.
    if build.__class__ is not dict:
        raise ValueError("invalid build provenance")
    build = cast(dict[str, object], build)
    source = _source_provenance(files)
    if source != (
        build.get("source_sha256"),
        build.get("source_file_count"),
        build.get("source_bytes"),
    ):
        raise ValueError("compiled UI and release source differ")
    prefix = "web/dist/connected-assets/"
    bundles = {
        n.removeprefix(prefix): _sha(data)
        for n, data in files.items()
        if n.startswith(prefix)
        and "/" not in n.removeprefix(prefix)
        and n.endswith((".js", ".css"))
    }
    if not bundles or build.get("built_bundles") != bundles:
        raise ValueError("connected build asset hashes differ")


@dataclass(frozen=True)
class VerifiedRelease:
    archive_sha256: str
    revision: str
    runtime_identity: str
    inventory: tuple[tuple[str, int, str], ...]


def inventory(files: dict[str, bytes]) -> tuple[tuple[str, int, str], ...]:
    return tuple((name, len(data), _sha(data)) for name, data in sorted(files.items()))


def _read_member(zipped: ZipFile, entry: ZipInfo) -> bytes:
    if entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
        raise ValueError(f"unsupported release ZIP compression: {entry.filename}")
    # ZipExtFile clips output at file_size before checking the CRC.
    probe = copy(entry)
    probe.file_size += 1
    with zipped.open(probe) as member:
        data = member.read(entry.file_size)
        if len(data) != entry.file_size or member.read(1):
            raise ValueError(f"release ZIP member size mismatch: {entry.filename}")
    return data


def verify_archive(archive: Path, expected_sha256: str, expected_revision: str) -> VerifiedRelease:
    """Check the independent digest first; never read an adjacent receipt."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected SHA-256 must be lowercase hexadecimal")
    with archive.open("rb") as source:
        size = source.seek(0, 2)
        if size > MAX_ARCHIVE_BYTES:
            raise ValueError("release exceeds compressed archive limit")
        source.seek(0)
        data = source.read(size + 1)
    if len(data) != size:
        raise ValueError("release archive size changed while reading")
    if _sha(data) != expected_sha256:
        raise ValueError("archive SHA-256 mismatch")
    try:
        with ZipFile(BytesIO(data)) as zipped:
            entries = zipped.infolist()
            if len(entries) > 30000 or sum(e.file_size for e in entries) > 512 * 1024 * 1024:
                raise ValueError("release exceeds inventory limits")
            if any(
                e.is_dir() or stat.S_IFMT(e.external_attr >> 16) not in (0, stat.S_IFREG)
                for e in entries
            ):
                raise ValueError("release contains a directory or non-regular entry")
            _safe_names([e.filename for e in entries])
            files = {e.filename: _read_member(zipped, e) for e in entries}
    except (BadZipFile, zlib.error) as error:
        raise ValueError("invalid release ZIP") from error
    if RELEASE_MANIFEST not in files:
        raise ValueError("missing release manifest")
    manifest_bytes = files.pop(RELEASE_MANIFEST)
    manifest = _json(manifest_bytes)
    if not isinstance(manifest, dict) or set(manifest) != {
        "version",
        "source_revision",
        "runtime_identity",
        "files",
    }:
        raise ValueError("invalid release manifest")
    if manifest["version"] != 1 or type(manifest["version"]) is not int:
        raise ValueError("unsupported release manifest")
    _validate_contents(files, expected_revision)
    identity = runtime_identity(files[RUNTIME_MANIFEST])
    if manifest["source_revision"] != expected_revision or manifest["runtime_identity"] != identity:
        raise ValueError("release manifest identity mismatch")
    from deploy_vii.runtime.lock_validation import validate_locked_manifest
    from deploy_vii.runtime.manifest import parse_manifest

    runtime = parse_manifest(files[RUNTIME_MANIFEST].decode("utf-8"))
    project = tomllib.loads(files["pyproject.toml"].decode("utf-8"))
    lock = tomllib.loads(files["uv.lock"].decode("utf-8"))
    validate_locked_manifest(runtime, project, lock)
    expected = {name: {"size": size, "sha256": digest} for name, size, digest in inventory(files)}
    declared = manifest["files"]
    if (
        not isinstance(declared, dict)
        or any(
            not isinstance(row, dict) or type(row.get("size")) is not int
            for row in declared.values()
        )
        or declared != expected
    ):
        raise ValueError("release inventory mismatch")
    files[RELEASE_MANIFEST] = manifest_bytes
    return VerifiedRelease(expected_sha256, expected_revision, identity, inventory(files))


def _raise_walk_error(error: OSError) -> None:
    raise error


def _is_reparse_point(info: os.stat_result) -> bool:
    return bool(getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def verify_staged(root: Path, receipt: VerifiedRelease) -> None:
    """Recheck exact staged files while the caller holds update ownership."""
    expected_sizes = {name: size for name, size, _ in receipt.inventory}
    expected_dirs = {
        str(parent) for name in expected_sizes for parent in PurePosixPath(name).parents[:-1]
    }
    directories: set[str] = set()
    sizes: dict[str, int] = {}
    try:
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or _is_reparse_point(info) or root.is_junction():
            raise ValueError("staging root must be a real directory")
        for directory, dirnames, filenames in root.walk(on_error=_raise_walk_error):
            for entry in dirnames + filenames:
                path = directory / entry
                name = path.relative_to(root).as_posix()
                info = path.lstat()
                if stat.S_ISLNK(info.st_mode) or _is_reparse_point(info):
                    raise ValueError(f"staging contains a link: {name}")
                if stat.S_ISDIR(info.st_mode):
                    directories.add(name)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    sizes[name] = info.st_size
                else:
                    raise ValueError(f"staging entry is not a single-link regular file: {name}")
        if directories != expected_dirs or sizes != expected_sizes:
            raise ValueError("staged release differs from verified archive")
        for name, _, digest in receipt.inventory:
            with (root / name).open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                    raise ValueError(f"staged release differs from verified archive: {name}")
    except OSError as error:
        raise ValueError("cannot read staged release") from error
