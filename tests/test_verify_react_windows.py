"""Small local contract checks; independent release acceptance remains separate."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
import tracemalloc
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
from zlib import crc32

import pytest

from deploy_vii.runtime import release_archive
from deploy_vii.runtime.manifest import RuntimeManifest
from deploy_vii.runtime.release_archive import (
    VerifiedRelease,
    _safe_names,
    inventory,
    verify_archive,
    verify_staged,
)
from tools import package_react_windows
from tools.package_react_windows import PROJECT, git
from tools.windows_runtime import derive_requirements


def _build_release_web(root: Path) -> None:
    script = (root / "web/scripts/source-provenance.mjs").read_text(encoding="utf-8")
    directories, singles = re.findall(r"const source(?:Directories|Files) = \[([^]]+)]", script)
    paths = {Path(name) for name in re.findall(r'"([^"]+)"', singles)}
    for directory in re.findall(r'"([^"]+)"', directories):
        paths.update(path.relative_to(root) for path in (root / directory).rglob("*"))
    names = [
        path.as_posix()
        for path in paths
        if (root / path).is_file() and {"__pycache__", ".pytest_cache"}.isdisjoint(path.parts)
    ]
    fingerprint = hashlib.sha256()
    size = 0
    for name in sorted(names, key=lambda name: name.encode("utf-16-be")):
        data = (root / name).read_bytes()
        fingerprint.update(name.encode("utf-8") + b"\0" + data + b"\0")
        size += len(data)
    outputs = (
        "index.html connected.html front.html connected-assets/app.js front-assets/front.js "
        "snapshot-assets/snapshot.js snapshot-assets/snapshot.css"
    )
    for name in outputs.split():
        path = root / "web/dist" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"<title>Release</title>" if name.endswith(".html") else b"\n")
    (root / "web/dist/data.js").write_bytes((root / "web/public/data.js").read_bytes())
    bundle = (root / "web/dist/connected-assets/app.js").read_bytes()
    provenance = {
        "source_sha256": fingerprint.hexdigest(),
        "source_file_count": len(names),
        "source_bytes": size,
        "built_bundles": {"app.js": hashlib.sha256(bundle).hexdigest()},
    }
    for name in (release_archive.BUILD_MANIFEST, release_archive.SERVED_MANIFEST):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(provenance), encoding="utf-8")


def _release_runtime(
    project: Path, revision: str, *, native: Callable[[str], dict[str, str]] | None = None
) -> RuntimeManifest:
    plan = derive_requirements(
        tomllib.loads(git(project, "show", f"{revision}:pyproject.toml").decode("utf-8")),
        tomllib.loads(git(project, "show", f"{revision}:uv.lock").decode("utf-8")),
    )
    if native is not None:
        for name, package in plan.packages.items():
            plan.packages[name] = replace(package, native_files=native(name))
        return plan
    # The package and wheel rows come from the lock. Native digests are synthetic.
    for name, path in (
        ("pydantic-core", "pydantic_core/_pydantic_core.cp313-win_amd64.pyd"),
        ("pypdfium2", "pypdfium2_raw/pdfium.dll"),
    ):
        plan.packages[name] = replace(plan.packages[name], native_files={path: "1" * 64})
    return plan


@pytest.fixture(scope="module")
def release(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, str]:
    out = tmp_path_factory.mktemp("release") / "release.zip"
    runtime_manifest = out.with_name("runtime-manifest.json")
    runtime_manifest.write_bytes(_release_runtime(PROJECT, "HEAD").to_json().encode("ascii"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(package_react_windows, "build_web", _build_release_web)
        digest = package_react_windows.package(PROJECT, "HEAD", out, runtime_manifest)
    return out, digest, git(PROJECT, "rev-parse", "HEAD").decode("ascii").strip()


@pytest.mark.parametrize(
    "change",
    [
        ("web/dist/data.js", b"stale", False, "inventory mismatch"),
        ("web/dist/front.html", None, True, "missing required assets"),
        ("src/tool.cmd", b"echo test", True, "unsafe release path"),
        ("src/deploy_vii/__init__.py", b"# changed", True, "release source differ"),
        (release_archive.RUNTIME_MANIFEST, None, True, "runtime wheel identity mismatch"),
    ],
)
def test_archive_refuses_changed_release(
    release: tuple[Path, str, str], tmp_path: Path, change: tuple[str, bytes | None, bool, str]
) -> None:
    name, data, refresh, message = change
    with ZipFile(release[0]) as zipped:
        files = {entry.filename: zipped.read(entry) for entry in zipped.infolist()}
    manifest = json.loads(files.pop(release_archive.RELEASE_MANIFEST))
    if name == release_archive.RUNTIME_MANIFEST:
        runtime = json.loads(files[name])
        packages = runtime["packages"]
        packages["pydantic"]["wheel"] = packages["pypdf"]["wheel"]
        data = (json.dumps(runtime, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        manifest["runtime_identity"] = hashlib.sha256(data).hexdigest()
    if data is None:
        del files[name]
    else:
        files[name] = data
    if refresh:
        manifest["files"] = {n: {"size": s, "sha256": h} for n, s, h in inventory(files)}
    files[release_archive.RELEASE_MANIFEST] = json.dumps(manifest).encode("utf-8")
    archive = tmp_path / "changed.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as zipped:
        for name, data in files.items():
            zipped.writestr(name, data)
    with pytest.raises(ValueError, match=message):
        verify_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest(), release[2])


@pytest.mark.parametrize("flags", [0, 1], ids=["oversized", "encrypted"])
def test_invalid_zip_members_are_refused(
    tmp_path: Path, request: pytest.FixtureRequest, flags: int
) -> None:
    archive = tmp_path / "invalid.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as zipped:
        zipped.writestr("asset", b"x" if flags else b"x" + b"\0" * (16 * 1024 * 1024))
        entry = zipped.getinfo("asset")
        entry.flag_bits = flags
        entry.file_size = 1
        entry.CRC = crc32(b"x")
    tracemalloc.start()
    request.addfinalizer(tracemalloc.stop)
    with pytest.raises(ValueError, match="invalid release ZIP" if flags else "release ZIP"):
        verify_archive(archive, hashlib.sha256(archive.read_bytes()).hexdigest(), "0" * 40)
    assert tracemalloc.get_traced_memory()[1] < 8 * 1024 * 1024


def test_wrong_digest_is_refused_before_reading_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, release: tuple[Path, str, str]
) -> None:
    archive = tmp_path / "release.zip"
    archive.write_bytes(b"not a zip")
    archive.with_suffix(".zip.sha256").write_text("forged receipt")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_archive(archive, "0" * 64, "0" * 40)
    path, digest, revision = release
    verify_archive(*release)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_archive(path, "0" * 64, revision)
    with pytest.raises(ValueError, match="release source revision mismatch"):
        verify_archive(path, digest, "0" * 40)
    archive.write_bytes(b"12345")
    monkeypatch.setattr(release_archive, "MAX_ARCHIVE_BYTES", 4)
    with pytest.raises(ValueError, match="compressed archive limit"):
        verify_archive(archive, "0" * 64, "0" * 40)


def test_staging_root_junction_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Path, "is_junction", lambda self: self == tmp_path, raising=False)
    receipt = VerifiedRelease("0" * 64, "0" * 40, "0" * 64, ())
    with pytest.raises(ValueError, match="staging root"):
        verify_staged(tmp_path, receipt)


@pytest.mark.parametrize(
    "case", ("changed", "missing", "extra", "empty", "hardlink", "symlink", "unreadable")
)
def test_staged_inventory_refuses_changed_and_unexpected_files(
    release: tuple[Path, str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    root = tmp_path / "stage"
    receipt = verify_archive(*release)
    with ZipFile(release[0]) as zipped:
        zipped.extractall(root)
    verify_staged(root, receipt)
    folder = root / "web/dist/front-assets"
    asset = folder / "front.js"
    if case == "changed":
        asset.write_bytes(b"x" * asset.stat().st_size)
    elif case == "missing":
        asset.unlink()
    elif case == "extra":
        (root / "extra.exe").write_bytes(b"unexpected")
        monkeypatch.setattr(Path, "open", lambda *_a, **_kw: pytest.fail("opened a staged file"))
    elif case == "empty":
        (root / "empty").mkdir()
    elif case == "hardlink":
        os.link(asset, tmp_path / "hardlink")
    elif case == "symlink":
        target = root / "web/dist/connected-assets/app.js"
        assert target.read_bytes() == asset.read_bytes()
        asset.unlink()
        asset.symlink_to(target)
    else:
        scandir = os.scandir

        def deny_folder(path: str | Path) -> Iterator[os.DirEntry[str]]:
            if path in (folder, str(folder)):
                raise PermissionError(path)
            return scandir(path)

        monkeypatch.setattr(os, "scandir", deny_folder)
    messages = {
        "changed": "differs",
        "symlink": "staging contains a link",
        "unreadable": "cannot read staged release",
    }
    with pytest.raises(ValueError, match=messages.get(case)):
        verify_staged(root, receipt)


def test_windows_directory_case_collisions_are_refused() -> None:
    with pytest.raises(ValueError, match="case-colliding"):
        _safe_names(["App/one", "app/two"])
