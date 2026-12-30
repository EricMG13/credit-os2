"""Build the Windows React candidate from a selected commit in a clean directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import shutil
import stat
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

PROJECT = Path(__file__).resolve().parents[1]
PurePosixPath = pathlib.PurePosixPath
if not __package__:
    sys.path.insert(0, str(PROJECT))
    sys.path.insert(0, str(PROJECT / "src"))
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


def _load_archive_checks() -> tuple[Callable[..., bool], Callable[[set[str], str], None]]:
    from deploy_vii.runtime.release_archive import _is_unsafe_archive_path, _record_archive_path

    return _is_unsafe_archive_path, _record_archive_path


_is_unsafe_archive_path, _record_archive_path = _load_archive_checks()


RESERVED_BUNDLE_PATHS = (
    "source-commit.txt",
    "proof-artifacts/connected-build-manifest.json",
    "release-manifest.json",
    "runtime-manifest.json",
)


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


def package(
    project: Path, revision: str, output: Path, runtime_manifest: Path | None = None
) -> str:
    commit = git(project, "rev-parse", "--verify", f"{revision}^{{commit}}").decode("ascii").strip()
    fixture_type = git(project, "ls-tree", "--format=%(objecttype)", commit, "--", CP1_ANSWER_KEY)
    paths: tuple[str, ...] = SOURCE_PATHS
    if listing := git(project, "ls-tree", "-r", "-z", "--name-only", commit, "--", "windows"):
        selected = (
            "windows/__init__.py",
            "windows/bootstrap.py",
            "windows/ownership.py",
            "windows/update_state.py",
            "windows/update.py",
            "windows/Start Credit OS.cmd",
        )
        separator = "\0"
        present = set(listing.decode("utf-8").split(separator))
        paths += tuple(name for name in selected if name in present)
    if fixture_type.strip() != b"blob":
        paths = tuple(path for path in paths if path != CP1_ANSWER_KEY)
    guide = "docs/windows-release.md"
    if git(project, "ls-tree", "--format=%(objecttype)", commit, "--", guide).strip() == b"blob":
        paths += (guide,)
    line_endings = ("-c", "core.autocrlf=false", "-c", "core.eol=lf")
    source_bytes = git(project, *line_endings, "archive", "--format=zip", commit, "--", *paths)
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
        if runtime_manifest is not None:
            add_release_metadata(pending, runtime_manifest, commit)
        with ZipFile(pending) as archive:
            bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"corrupt package archive entry: {bad}")
        with pending.open("rb") as file:
            digest = hashlib.file_digest(file, "sha256").hexdigest()
        if runtime_manifest is not None:
            from deploy_vii.runtime.release_archive import verify_archive

            verify_archive(pending, digest, commit)
        pending.replace(output)
    output.with_suffix(".zip.sha256").write_text(f"{digest}  {output.name}\n", encoding="ascii")
    return digest


def add_release_metadata(archive: Path, runtime_manifest: Path, commit: str) -> None:
    """Add the canonical S1 contract and an inventory of every other file."""
    from deploy_vii.runtime import release_archive
    from deploy_vii.runtime.manifest import parse_manifest
    from tools.windows_runtime import derive_requirements

    runtime = runtime_manifest.read_bytes()
    identity = release_archive.runtime_identity(runtime)
    with ZipFile(archive, "a", ZIP_DEFLATED) as bundle:
        files = {entry.filename: bundle.read(entry) for entry in bundle.infolist()}
        actual = parse_manifest(runtime.decode("utf-8"))
        planned = derive_requirements(
            tomllib.loads(files["pyproject.toml"].decode("utf-8")),
            tomllib.loads(files["uv.lock"].decode("utf-8")),
        )
        packages = {
            name: replace(package, native_files={}) for name, package in actual.packages.items()
        }
        if replace(actual, packages=packages) != planned:
            raise ValueError("runtime manifest does not match the selected source lock")
        files[release_archive.RUNTIME_MANIFEST] = runtime
        inventory = release_archive.inventory(files)
        document = {
            "version": 1,
            "source_revision": commit,
            "runtime_identity": identity,
            "files": {name: {"size": size, "sha256": digest} for name, size, digest in inventory},
        }
        bundle.writestr(release_archive.RUNTIME_MANIFEST, runtime)
        payload = json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n"
        bundle.writestr(release_archive.RELEASE_MANIFEST, payload)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, default=PROJECT / "delivery/credit-os2-react.zip")
    parser.add_argument(
        "--runtime-manifest",
        type=Path,
        required=True,
        help="canonical S1 manifest prepared for this revision",
    )
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("--output must end in .zip")
    digest = package(PROJECT, args.revision, args.output.resolve(), args.runtime_manifest)
    print(f"{args.output.resolve()}\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
