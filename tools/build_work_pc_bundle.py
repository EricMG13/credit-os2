"""Build a clean Work PC release ZIP from a committed revision."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from deploy_workflow.platform_io import (
    RUNTIME_ASSET_DIR,
    RUNTIME_ASSET_MANIFEST,
    iter_runtime_files,
)
from tools import package_react_windows as windows

_RELEASE_DIRS = ("src", "react_frontend", "apps/issuer-library", "config", "web/public")
_RELEASE_FILES = (
    ".python-version",
    "pyproject.toml",
    "uv.lock",
    "tools/backup_stores.py",
    "tools/capture_work_pc_shape.py",
    "tools/synthetic_work_pc_refresher.py",
    "tools/work_pc_doctor.py",
)
_COMMIT_FILE = "SOURCE-COMMIT.txt"
_MANIFEST = "bundle-manifest.json"
_ROLLBACK = "rollback.json"
_PROOF_SEGMENTS = frozenset({"proof", "proof-artifacts", "run-react-proof.cmd"})


def _build_sources() -> tuple[str, ...]:
    assets = tuple(key for key in RUNTIME_ASSET_MANIFEST if not key.startswith("web/dist/"))
    paths = (*_RELEASE_DIRS, *_RELEASE_FILES, *assets, "web", windows.CP1_ANSWER_KEY)
    return tuple(dict.fromkeys(paths))


def _proof_path(name: str) -> bool:
    return bool(_PROOF_SEGMENTS.intersection(name.casefold().split("/")))


def _validate_release_path(name: str, *, is_link: bool = False) -> None:
    if (
        _proof_path(name)
        or name.casefold().split("/")[0] == "docs"
        or windows._is_unsafe_archive_path(name, is_symlink=is_link, reject_web_dist=False)
    ):
        raise ValueError(f"unsupported Work PC archive entry: {name}")


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


def _dist_files(root: Path) -> Iterator[tuple[str, Path]]:
    dist = root / "web/dist"
    if _is_link(root / "web") or _is_link(dist) or not dist.is_dir():
        raise ValueError("expected a regular web/dist directory")
    paths: set[str] = set()
    for path in sorted(dist.rglob("*")):
        name = path.relative_to(root).as_posix()
        _validate_release_path(name, is_link=_is_link(path))
        windows._record_archive_path(paths, name)
        if path.is_file():
            yield name, path
        elif not path.is_dir():
            raise ValueError(f"expected a regular file or directory: {name}")


def _is_release_source(name: str) -> bool:
    return name in _RELEASE_FILES or any(name.startswith(f"{folder}/") for folder in _RELEASE_DIRS)


def _json_bytes(document: object) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_bundle(
    source: ZipFile, root: Path, output: Path, commit: str, rollback: dict[str, str] | None
) -> None:
    written: set[str] = set()
    hashes: dict[str, str] = {}
    with ZipFile(output, "w") as dest:

        def add(name: str, data: bytes) -> None:
            _validate_release_path(name)
            windows._record_archive_path(written, name)
            dest.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
            hashes[name] = hashlib.sha256(data).hexdigest()

        for entry in source.infolist():
            name = entry.filename
            if not entry.is_dir() and _is_release_source(name) and not _proof_path(name):
                add(name, source.read(entry))
        for name, path in _dist_files(root):
            add(name, path.read_bytes())
        for key, path in iter_runtime_files(root=root):
            name = f"{RUNTIME_ASSET_DIR}/{key}"
            _validate_release_path(name, is_link=_is_link(path))
            add(name, path.read_bytes())
        add(_COMMIT_FILE, f"{commit}\n".encode("ascii"))
        add(
            _ROLLBACK,
            _json_bytes(
                {
                    "source_commit": commit,
                    "previous_bundle": rollback,
                    "procedure": "Verify the prior ZIP and extract it to a fresh directory. "
                    "Use the matching pre-upgrade store backup if store schemas changed.",
                }
            ),
        )
        add(_MANIFEST, _json_bytes({"source_commit": commit, "files": hashes}))


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def package(project: Path, revision: str, output: Path, rollback_bundle: Path | None = None) -> str:
    """Publish the verified ZIP and checksum after staging both beside the output."""
    _validate_release_path(output.name)
    sidecar = output.with_name(f"{output.name}.sha256")
    if output.is_dir() or sidecar.is_dir():
        raise ValueError("release and checksum destinations must be files")
    if os.environ.get("CREDIT_OS_OUT_DIR"):
        raise ValueError("unset CREDIT_OS_OUT_DIR to build inside the release staging directory")
    rollback = None
    if rollback_bundle is not None:
        if rollback_bundle.suffix.lower() != ".zip":
            raise ValueError("the rollback bundle must be a ZIP file")
        if rollback_bundle.resolve() == output.resolve():
            raise ValueError("retain the rollback bundle at a separate path from the new release")
        rollback = {"name": rollback_bundle.name, "sha256": _sha256(rollback_bundle)}
    commit = (
        windows.git(project, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}")
        .decode("ascii")
        .strip()
    )
    source_bytes = windows.git(project, "archive", "--format=zip", commit, "--", *_build_sources())
    output.parent.mkdir(parents=True, exist_ok=True)
    with (
        TemporaryDirectory(prefix="credit-os2-work-pc-") as workspace,
        TemporaryDirectory(dir=output.parent) as staging,
        ZipFile(BytesIO(source_bytes)) as source,
    ):
        windows.validate_source(source)
        source.extractall(workspace)
        root = Path(workspace)
        (root / _COMMIT_FILE).write_bytes(f"{commit}\n".encode("ascii"))
        windows.build_web(root)
        pending = Path(staging) / output.name
        _write_bundle(source, root, pending, commit, rollback)
        with ZipFile(pending) as archive:
            bad = archive.testzip()
        if bad is not None:
            raise ValueError(f"corrupt package archive entry: {bad}")
        digest = _sha256(pending)
        receipt = pending.with_name(sidecar.name)
        receipt.write_text(f"{digest}  {output.name}\n", encoding="utf-8", newline="\n")
        pending.replace(output)
        receipt.replace(sidecar)
    return digest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--rollback-bundle", type=Path, help="prior verified ZIP to record")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("--output must end in .zip")
    digest = package(windows.PROJECT, args.revision, args.output, args.rollback_bundle)
    print(f"{args.output}\nSHA-256 {digest}")


if __name__ == "__main__":
    main()
