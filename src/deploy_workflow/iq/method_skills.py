"""Hash method-skill inputs and evaluate verification evidence for their exact versions."""

import hashlib
import json
import os
import re
import stat
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from deploy_workflow import method_scripts
from deploy_workflow.platform_io import RUNTIME_ASSET_DIR

Status = Literal["verified", "not_verified", "changed_since_verified", "method_changed"]
EvidenceCode = Literal[
    "key", "author", "self_authored", "output", "version", "not_reproduced", "order"
]
_PathReason = Literal["symlink", "not_a_file"]
_SkillReason = Literal["symlink", "not_a_file", "suffix", "reserved"]
_MethodReason = Literal[
    "unknown_method",
    "manifest",
    "path",
    "missing",
    "bytes",
    "unregistered",
    "symlink",
    "not_a_file",
]
_PathRefusal = Callable[[str, _PathReason], ValueError]
_METHOD_ID = re.compile(r"[a-z0-9][a-z0-9-]*")
_SHA256 = re.compile(r"[a-f0-9]{64}")


class SkillRefused(ValueError):
    def __init__(self, path: str, reason: _SkillReason) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"{path}: {reason}")


class MethodRefused(ValueError):
    def __init__(self, path: str, reason: _MethodReason) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f"{path}: {reason}")


class EvidenceRefused(ValueError):
    def __init__(self, skill: str, n: int, code: EvidenceCode) -> None:
        self.skill = skill
        self.n = n
        self.code = code
        super().__init__(f"{skill} verification {n}: {code}")


@dataclass(frozen=True)
class Pair:
    skill: str
    method: str | None


@dataclass(frozen=True)
class Reproduction:
    pair: Pair
    key_sha256: str
    output_sha256: str
    passed: bool
    at: str


@dataclass(frozen=True)
class Withdrawal:
    by: int
    at: str
    reason: str


@dataclass(frozen=True)
class Verification:
    skill: str
    n: int
    pair: Pair
    skill_author: int
    key_sha256: str
    key_author: int
    reproduction: Reproduction
    by: int
    at: str
    reason: str
    withdrawn: Withdrawal | None = None


def digest(pairs: Iterable[tuple[str, str]]) -> str:
    """Hash the canonical JSON representation of path and digest pairs."""
    ordered = sorted(pairs, key=lambda pair: pair[0])
    raw = json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _path_parts(name: str) -> list[str] | None:
    parts = name.split("/")
    if "\0" in name or any(part in {"", ".", ".."} for part in parts):
        return None
    # Keep Win32 from reinterpreting a POSIX component as a drive, separator or alias.
    if os.sep == "\\" and any(
        "\\" in part or ":" in part or part.endswith((".", " ")) for part in parts
    ):
        return None
    return parts


def _path_kind(path: Path, relative: str, refuse: _PathRefusal) -> int:
    info = path.lstat()
    kind = stat.S_IFMT(info.st_mode)
    if kind == stat.S_IFLNK or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise refuse(relative, "symlink")
    if kind not in (stat.S_IFDIR, stat.S_IFREG):
        raise refuse(relative, "not_a_file")
    return kind


def _checked_path(root: Path, parts: list[str], kind: int, refuse: _PathRefusal) -> Path:
    if _path_kind(root, ".", refuse) != stat.S_IFDIR:
        raise refuse(".", "not_a_file")
    path = root
    for index, part in enumerate(parts):
        path /= part
        relative = path.relative_to(root).as_posix()
        expected = kind if index == len(parts) - 1 else stat.S_IFDIR
        if _path_kind(path, relative, refuse) != expected:
            raise refuse(relative, "not_a_file")
    return path


def _tree(folder: Path, origin: Path, refuse: _PathRefusal) -> Iterator[tuple[Path, str, int]]:
    pending = [folder]
    while pending:
        for path in sorted(pending.pop().iterdir()):
            relative = path.relative_to(origin).as_posix()
            kind = _path_kind(path, relative, refuse)
            yield path, relative, kind
            if kind == stat.S_IFDIR:
                pending.append(path)


def skill_digest(skills: Path, skill: str, texts: Iterable[tuple[str, str]] = ()) -> str | None:
    """Hash a skill's files, then consume its declared text hashes once it has text."""
    parts = _path_parts(skill)
    if parts is None or len(parts) != 2:
        raise SkillRefused(".", "not_a_file")
    try:
        folder = _checked_path(skills, parts, stat.S_IFDIR, SkillRefused)
    except FileNotFoundError:
        return None

    pairs = []
    for path, relative, kind in _tree(folder, folder, SkillRefused):
        if relative == "third_party":
            raise SkillRefused(relative, "reserved")
        if kind == stat.S_IFREG:
            if not relative.endswith(".md"):
                raise SkillRefused(relative, "suffix")
            pairs.append((relative, hashlib.sha256(path.read_bytes()).hexdigest()))
    if not pairs:
        return None
    pairs.extend((f"third_party/{text_id}", sha) for text_id, sha in texts)
    return digest(pairs)


def _verify_method_file(root: Path, name: str, sha: str) -> None:
    parts = _path_parts(name)
    if parts is None:
        raise MethodRefused(name, "path")
    try:
        path = _checked_path(root, parts, stat.S_IFREG, MethodRefused)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
    except FileNotFoundError:
        raise MethodRefused(name, "missing") from None
    if actual != sha:
        raise MethodRefused(name, "bytes")


def _checked_manifest(root: Path) -> tuple[Path, Path]:
    """Select the active asset root and validate its manifest before following any link."""
    parts = method_scripts.MANIFEST.split("/")
    try:
        manifest = _checked_path(root, [RUNTIME_ASSET_DIR, *parts], stat.S_IFREG, MethodRefused)
    except FileNotFoundError:
        return root, _checked_path(root, parts, stat.S_IFREG, MethodRefused)
    return root / RUNTIME_ASSET_DIR, manifest


def method_digest(method: str, *, root: Path = method_scripts.ROOT) -> str:
    """Hash the checked manifest entries for one own method without loading its text."""
    if _METHOD_ID.fullmatch(method) is None:
        raise MethodRefused(method, "path")
    try:
        asset_root, manifest = _checked_manifest(root)
        registered = method_scripts.read_manifest(manifest)
    except FileNotFoundError:
        raise MethodRefused(method_scripts.MANIFEST, "missing") from None
    name = f"{method_scripts.ARCHIVE}skills/{method}"
    prefix = name + "/"
    hashes = {path: sha for path, sha in registered.items() if path.startswith(prefix)}
    try:
        folder = _checked_path(asset_root, name.split("/"), stat.S_IFDIR, MethodRefused)
        for path, sha in hashes.items():
            _verify_method_file(asset_root, path, sha)
        for _, relative, kind in _tree(folder, asset_root, MethodRefused):
            if kind == stat.S_IFREG and relative not in hashes:
                raise MethodRefused(relative, "unregistered")
    except FileNotFoundError:
        raise MethodRefused(name, "missing" if hashes else "unknown_method") from None
    if not hashes:
        raise MethodRefused(name, "unknown_method")
    return digest(hashes.items())


def _account_id(value: object) -> bool:
    return type(value) is int and value > 0


def _sha256_text(value: object) -> bool:
    return type(value) is str and _SHA256.fullmatch(value) is not None


def _equal_str(first: object, second: object) -> bool:
    return type(first) is str and type(second) is str and str.__eq__(first, second) is True


def _equal_optional_str(first: object, second: object) -> bool:
    if first is None and second is None:
        return True
    return _equal_str(first, second)


def _ordered(before: str, after: str) -> bool:
    try:
        reproduced = datetime.fromisoformat(before)
        approved = datetime.fromisoformat(after)
    except (TypeError, ValueError):
        return False
    return reproduced.tzinfo is not None and approved.tzinfo is not None and reproduced < approved


def evidence(verification: Verification) -> None:
    """Refuse the first failed evidence check in PD-3 order."""
    skill, n = verification.skill, verification.n
    reproduction = verification.reproduction
    if not _sha256_text(verification.key_sha256) or not _account_id(verification.key_author):
        raise EvidenceRefused(skill, n, "key")
    if not _account_id(verification.skill_author):
        raise EvidenceRefused(skill, n, "author")
    if int.__eq__(verification.key_author, verification.skill_author) is True:
        raise EvidenceRefused(skill, n, "self_authored")
    if not _sha256_text(reproduction.output_sha256):
        raise EvidenceRefused(skill, n, "output")
    if (
        not _equal_str(reproduction.pair.skill, verification.pair.skill)
        or not _equal_optional_str(reproduction.pair.method, verification.pair.method)
        or not _equal_str(reproduction.key_sha256, verification.key_sha256)
    ):
        raise EvidenceRefused(skill, n, "version")
    if reproduction.passed is not True:
        raise EvidenceRefused(skill, n, "not_reproduced")
    if (
        type(reproduction.at) is not str
        or type(verification.at) is not str
        or not _ordered(reproduction.at, verification.at)
    ):
        raise EvidenceRefused(skill, n, "order")


def decide(pair: Pair, verifications: Sequence[Verification]) -> Status:
    """Read the latest record for one skill and compare its evidence to the current pair."""
    if not verifications:
        return "not_verified"
    if len({record.n for record in verifications}) != len(verifications):
        raise ValueError("Duplicate verification number")
    latest = max(verifications, key=lambda record: record.n)
    if latest.withdrawn is not None:
        return "not_verified"
    evidence(latest)
    if not _equal_str(pair.skill, latest.pair.skill):
        return "changed_since_verified"
    if not _equal_optional_str(pair.method, latest.pair.method):
        return "method_changed"
    return "verified"
