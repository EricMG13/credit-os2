"""Frozen archive round-trip and refusal examples (AE-70A-01)."""

import hashlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, BinaryIO

import pytest

from tools import sealed_archive as archive


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


RUN = "_engine/runs/r1"
PORTFOLIO = "_engine/reference_portfolios/runs/rp1"
SELECTED = f"{RUN}/requests/CP-1/{'a' * 64}/1"
NEWS = f"{RUN}/requests/CP-NEWS/{'b' * 64}/2"
REVIEW, SIGNAL = ".review.json", ".signal_authority.json"
EDITION = f"editions/{sha(b'edition')}.html"
PIN = {"signal_authority_sha256": sha(b"{}")}
HANDOFF = {"path": SELECTED.removeprefix(RUN + "/") + ".response.md", "sha256": sha(b"md")}
SEAL = json.dumps({"handoffs": {"CP-1": HANDOFF}}).encode()
FILES = {
    f"{RUN}/delivery-{sha(SEAL)}.json": SEAL,
    SELECTED + ".response.md": b"md",
    SELECTED + ".request.json": b"{}",
    SELECTED + REVIEW: json.dumps(dict(PIN, response_sha256=sha(b"md"))).encode(),
    SELECTED + SIGNAL: b"{}",
    NEWS + REVIEW: json.dumps(dict(PIN, response_sha256=sha(b"news"))).encode(),
    NEWS + SIGNAL: b"{}",
    NEWS + ".request.json": b"{}",
    NEWS + ".response.md": b"news",
    f"{PORTFOLIO}/nested/evidence.csv": b"x,y\n1,2\n",
    EDITION: b"edition",
    "editions/legacy.html": b"legacy",
}
for folder in (RUN, f"{RUN}/deliveries/release-1", f"{RUN}/deliveries/release-2"):
    FILES[f"{folder}/delivery.json"] = json.dumps({"files": {"view.json": sha(b"{}")}}).encode()
    FILES[f"{folder}/view.json"] = b"{}"


@pytest.fixture
def base(tmp_path: Path) -> Path:
    root = tmp_path.resolve()
    for path, raw in (FILES | {f"{RUN}/unlisted.txt": b"outside the receipt"}).items():
        target = root / "source" / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return root


def build(base: Path) -> dict[str, Any]:
    return archive.archive_sealed_files(
        root=base / "source",
        destination=base / "archive",
        runs={"r1": sha(SEAL)},
        reference_portfolio_runs=("rp1",),
        editions_dir=base / "source/editions",
    )


def restore(base: Path) -> dict[str, Any]:
    root = base / "restored"
    return archive.restore_sealed_archive(
        archive_dir=base / "archive", root=root, editions_dir=root / "editions"
    )


def test_archive_verify_restore(base: Path) -> None:
    manifest = build(base)
    (run,), (portfolio,) = manifest["runs"], manifest["reference_portfolios"]
    assert manifest["schema_version"] == 1
    assert (run["run_folder"], run["delivery_digest"]) == ("r1", sha(SEAL))
    assert portfolio["run_id"] == "rp1"
    rows = [*run["files"], *portfolio["files"], *manifest["editions"]]
    actual = [(f.get("path", f.get("file")), f["sha256"], f["bytes"]) for f in rows]
    assert sorted(actual) == sorted((p, sha(raw), len(raw)) for p, raw in FILES.items())
    assert archive.verify_sealed_archive(base / "archive") == restore(base) == manifest
    target = base / "restored"
    paths = {p.relative_to(target).as_posix(): p for p in target.rglob("*") if p.is_file()}
    assert {name: path.read_bytes() for name, path in paths.items()} == FILES


@pytest.mark.parametrize(
    ("path", "replacement"),
    [
        (SELECTED + SIGNAL, None),
        (SELECTED + REVIEW, None),
        (SELECTED + ".request.json", None),
        (NEWS + SIGNAL, None),
        (NEWS + REVIEW, None),
        (f"{RUN}/view.json", None),
        (SELECTED + ".request.json", b"invalid JSON"),
        (EDITION, b"Edition"),
        (NEWS[:-1] + "3.response.md", b"orphaned response"),
        (NEWS + ".response.md", b"md"),
        (f"{RUN}/deliveries/release-2/.extra", b"extra"),
        (f"{RUN}/view.json", "link"),
        (f"{RUN}/deliveries", "link"),
    ],
)
def test_invalid_input_refuses(base: Path, path: str, replacement: bytes | str | None) -> None:
    target = base / "source" / path
    if replacement is None:
        target.unlink()
    elif isinstance(replacement, bytes):
        target.write_bytes(replacement)
    else:
        moved = target.rename(base / "moved")
        target.symlink_to(moved, target_is_directory=moved.is_dir())
    with pytest.raises(archive.SealedArchiveError):
        build(base)
    assert not (base / "archive").exists()


@pytest.mark.parametrize("change", ["traversal", "dupe", "file", "run", "tamper", "rogue", "dir"])
def test_changed_archive_refuses(base: Path, change: str) -> None:
    manifest = build(base)
    tree, files = base / "archive", manifest["runs"][0]["files"]
    if change == "traversal":
        files[0]["path"] = f"{RUN}/../view.json"
    elif change == "dupe":
        files.append(files[0])
    elif change in {"file", "run"}:
        (files if change == "file" else manifest["runs"]).pop(0)
    elif change == "tamper":
        (tree / EDITION).write_bytes(b"Edition")
    elif change == "rogue":
        (tree / RUN / "rogue.txt").write_bytes(b"rogue")
    else:
        (tree / RUN / "unlisted").mkdir()
    (tree / archive.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(archive.SealedArchiveError):
        archive.verify_sealed_archive(tree)


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="POSIX directory descriptors")
def test_restore_refuses_parent_swap(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build(base)
    parent, outside, moved = base / "restored" / RUN, base / "outside", base / "moved"
    outside.mkdir()
    parent.parent.mkdir(parents=True)
    original = archive._writer

    @contextmanager
    def swap(path: Path, dir_fd: int | None = None) -> Iterator[BinaryIO]:
        assert not moved.exists()
        with original(path, dir_fd) as writer:
            yield writer
        assert (parent / path.name).read_bytes() == SEAL
        parent.rename(moved)
        parent.symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(archive, "_writer", swap)
    with pytest.raises(archive.SealedArchiveError):
        restore(base)
    assert moved.is_dir() and not list(outside.iterdir()) and not list(moved.iterdir())
