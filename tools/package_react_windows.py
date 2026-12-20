"""Build the Windows React candidate from a selected commit in a clean directory."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import stat
import subprocess
from io import BytesIO
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PROJECT = Path(__file__).resolve().parents[1]
CP1_ANSWER_KEY = "tests/fixtures/cp1-instruction-pr/answer-key.json"
SOURCE_PATHS = (
    ".python-version",
    "AGENTS.md",
    "DESIGN.md",
    "METHODOLOGY-REVIEW.md",
    "PRODUCT.md",
    "README.md",
    "Run-React-Proof.cmd",
    "apps/issuer-library",
    "cases/context",
    "docs/COPILOT.md",
    "docs/QUALITY-GATE.md",
    "docs/design/design-system.md",
    "docs/design/screen-map.md",
    "docs/methodology/portfolio-recommendation.md",  # CP-2's Risk Rubric table
    "docs/react-workflow.md",
    "docs/reuse/selected-methods",
    "docs/rulings",
    "docs/templates",
    "docs/visualisations",
    "prompts",
    "proof",
    "pyproject.toml",
    "react_frontend",
    "src",
    CP1_ANSWER_KEY,  # imported by a web TypeScript test in newer revisions
    "uv.lock",
    "web",
    ":(exclude)apps/issuer-library/credit_os/web",
    ":(exclude)docs/templates/context-form.html",
)


def git(project: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(project), *args])


WINDOWS_ILLEGAL_CHARS = frozenset('<>:"|?*\\')
WINDOWS_RESERVED_NAMES = frozenset(
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)
RESERVED_BUNDLE_PATHS = frozenset(
    {"source-commit.txt", "proof-artifacts/connected-build-manifest.json"}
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
    if low in {".env", "node_modules", ".venv"}:
        return True
    if low.startswith(".env.") and low != ".env.example":
        return True
    return low.split(".", 1)[0] in WINDOWS_RESERVED_NAMES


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
    bad_ext = parts_low[-1].endswith((".rtf", *CREDENTIAL_SUFFIXES))
    bad_name = _is_credential_name(parts_low[-1])
    bad_dist = reject_web_dist and parts_low[:2] == ("web", "dist")
    return bad_ext or bad_dist or bad_dir or bad_name


def _record_archive_path(written: set[str], arcname: str) -> None:
    folded = "/".join(part.rstrip(". ") for part in PurePosixPath(arcname).parts).casefold()
    if folded in written:
        raise ValueError(f"duplicate Windows archive path: {arcname}")
    written.add(folded)


def validate_source(source: ZipFile) -> None:
    paths: set[str] = set()
    for entry in source.infolist():
        name = entry.filename
        is_symlink = stat.S_ISLNK(entry.external_attr >> 16)
        if _is_unsafe_archive_path(
            name, is_symlink=is_symlink, reject_web_dist=True, is_dir=entry.is_dir()
        ):
            raise ValueError(f"unsupported source archive entry: {name}")
        normalized = name.rstrip("/").casefold()
        if any(
            normalized == reserved or normalized.startswith(f"{reserved}/")
            for reserved in RESERVED_BUNDLE_PATHS
        ):
            raise ValueError(f"unsupported source archive entry: {name}")
        _record_archive_path(paths, name)


def build_web(source: Path) -> None:
    npm = shutil.which("npm.cmd") or shutil.which("npm")
    if npm is None:
        raise ValueError("install the pinned Node.js toolchain to build the candidate")
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=source / "web", check=True)
    subprocess.run([npm, "run", "build"], cwd=source / "web", check=True)
    dist = source / "web/dist"
    if dist.is_symlink():
        raise ValueError("unsupported build entry: web/dist")
    for required in (
        "index.html",
        "connected.html",
        "data.js",
        "snapshot-assets/snapshot.js",
        "snapshot-assets/snapshot.css",
    ):
        if not (dist / required).is_file():
            raise ValueError(f"the build did not create web/dist/{required}")
    if (dist / "data.js").read_bytes() != (source / "web/public/data.js").read_bytes():
        raise ValueError("the build must contain the empty connected data placeholder")


def write_bundle(source: ZipFile, workspace: Path, output: Path) -> None:
    dist = workspace / "web/dist"
    if dist.is_symlink():
        raise ValueError("unsupported build entry: web/dist")
    written: set[str] = set()
    with ZipFile(output, "w", ZIP_DEFLATED) as dest:
        for entry in source.infolist():
            is_symlink = stat.S_ISLNK(entry.external_attr >> 16)
            if _is_unsafe_archive_path(
                entry.filename,
                is_symlink=is_symlink,
                reject_web_dist=True,
                is_dir=entry.is_dir(),
            ):
                raise ValueError(f"unsupported source archive entry: {entry.filename}")
            if not entry.is_dir():
                _record_archive_path(written, entry.filename)
                dest.writestr(
                    ZipInfo(entry.filename, entry.date_time),
                    source.read(entry),
                    compress_type=ZIP_DEFLATED,
                )
        for path in sorted(dist.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"unsupported build entry: {path.name}")
            if path.is_file():
                arcname = f"web/dist/{path.relative_to(dist).as_posix()}"
                if _is_unsafe_archive_path(arcname, is_symlink=False, reject_web_dist=False):
                    raise ValueError(f"unsupported build entry: {arcname}")
                _record_archive_path(written, arcname)
                dest.writestr(arcname, path.read_bytes())
        for name in ("SOURCE-COMMIT.txt", "proof-artifacts/connected-build-manifest.json"):
            _record_archive_path(written, name)
            dest.writestr(name, (workspace / name).read_bytes())


def package(project: Path, revision: str, output: Path) -> str:
    commit = git(project, "rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip()
    fixture_type = git(project, "ls-tree", "--format=%(objecttype)", commit, "--", CP1_ANSWER_KEY)
    paths: tuple[str, ...] = SOURCE_PATHS
    if fixture_type.strip() != b"blob":
        paths = tuple(path for path in paths if path != CP1_ANSWER_KEY)
    source_bytes = git(project, "archive", "--format=zip", commit, "--", *paths)
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(prefix="credit-os2-build-") as workspace,
        TemporaryDirectory(dir=output.parent) as staging,
        ZipFile(BytesIO(source_bytes)) as source,
    ):
        validate_source(source)
        source.extractall(workspace)
        root = Path(workspace)
        (root / "SOURCE-COMMIT.txt").write_bytes((commit + "\n").encode("ascii"))
        build_web(root)
        pending = Path(staging) / output.name
        write_bundle(source, root, pending)
        with ZipFile(pending) as archive:
            bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"corrupt package archive entry: {bad}")
        with pending.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        pending.replace(output)
    output.with_suffix(".zip.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    return digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, default=PROJECT / "delivery/credit-os2-react.zip")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("--output must end in .zip")
    digest = package(PROJECT, args.revision, args.output.resolve())
    print(f"{args.output.resolve()}\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
