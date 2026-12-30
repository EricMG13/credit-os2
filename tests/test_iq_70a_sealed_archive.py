"""Frozen archive round-trip and refusal examples (AE-70A-01)."""

import hashlib
import json
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import sealed_archive as archive


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


RUN = "_engine/runs/r1"
PORTFOLIO = "_engine/reference_portfolios/runs/rp1"
SELECTED, NEWS = f"{RUN}/requests/CP-1/{'a' * 64}/1", f"{RUN}/requests/CP-NEWS/{'b' * 64}/2"
REVIEW, SIGNAL = ".review.json", ".signal_authority.json"
EDITION = f"editions/{sha(b'edition')}.html"
HANDOFF = {"path": SELECTED.removeprefix(RUN + "/") + ".response.md", "sha256": sha(b"md")}
SEAL = json.dumps({"handoffs": {"CP-1": HANDOFF}}).encode()
FILES = {
    f"{RUN}/delivery-{sha(SEAL)}.json": SEAL,
    f"{PORTFOLIO}/nested/evidence.csv": b"x,y\n1,2\n",
    EDITION: b"edition",
    "editions/legacy.html": b"legacy",
}
for stem, response in ((SELECTED, b"md"), (NEWS, b"news")):
    review = {"signal_authority_sha256": sha(b"{}"), "response_sha256": sha(response)}
    FILES.update({stem + REVIEW: json.dumps(review).encode(), stem + SIGNAL: b"{}"})
    FILES.update({stem + ".request.json": b"{}", stem + ".response.md": response})
for folder in (RUN, f"{RUN}/deliveries/release-1", f"{RUN}/deliveries/release-2"):
    FILES[f"{folder}/delivery.json"] = json.dumps({"files": {"view.json": sha(b"{}")}}).encode()
    FILES[f"{folder}/view.json"] = b"{}"


def populate(root: Path, files: dict[str, bytes]) -> None:
    for path, raw in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)


@pytest.fixture
def base(tmp_path):
    root = tmp_path.resolve()
    populate(root / "source", FILES | {f"{RUN}/unlisted.txt": b"outside the receipt"})
    return root


def build(base):
    return archive.archive_sealed_files(
        root=base / "source",
        destination=base / "archive",
        runs={"r1": sha(SEAL)},
        reference_portfolio_runs=("rp1",),
        editions_dir=base / "source/editions",
    )


def restore(base):
    root = base / "restored"
    return archive.restore_sealed_archive(
        archive_dir=base / "archive", root=root, editions_dir=root / "editions"
    )


@pytest.fixture
def fd_budget(monkeypatch):
    live, counts = set(), []
    real_open, real_close = os.open, os.close

    def track_open(path, flags, *args, **kwargs):
        directory = flags & os.O_DIRECTORY
        if directory and len(live) >= 32:
            raise OSError("Synthetic directory descriptor limit reached")
        fd = real_open(path, flags, *args, **kwargs)
        if directory:
            live.add(fd)
            counts.append(len(live))
        return fd

    def track_close(fd):
        real_close(fd)
        live.discard(fd)

    if archive._DIR_FLAGS:
        monkeypatch.setattr(os, "open", track_open)
        monkeypatch.setattr(os, "close", track_close)
    return live, counts


@pytest.mark.parametrize("path_only", [False, True])
def test_archive_verify_restore(base, monkeypatch, path_only, fd_budget):
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    siblings = {f"{PORTFOLIO}/p{i:03}/a.txt": str(i).encode() for i in range(300)}
    populate(base / "source", siblings)
    expected = FILES | siblings
    manifest = build(base)
    (run,), (portfolio,) = manifest["runs"], manifest["reference_portfolios"]
    assert manifest["schema_version"] == 1
    assert (run["run_folder"], run["delivery_digest"]) == ("r1", sha(SEAL))
    assert portfolio["run_id"] == "rp1"
    rows = [*run["files"], *portfolio["files"], *manifest["editions"]]
    actual = [(f.get("path", f.get("file")), f["sha256"], f["bytes"]) for f in rows]
    assert sorted(actual) == sorted((p, sha(raw), len(raw)) for p, raw in expected.items())
    assert archive.verify_sealed_archive(base / "archive") == restore(base) == manifest
    target = base / "restored"
    files = {
        p.relative_to(target).as_posix(): p.read_bytes() for p in target.rglob("*") if p.is_file()
    }
    assert files == expected
    live, counts = fd_budget
    assert not live
    if archive._DIR_FLAGS:
        assert 0 < max(counts) <= 32


@pytest.mark.parametrize(
    "name,data",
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
def test_invalid_input_refuses(base, name, data):
    path = base / "source" / name
    if data is None:
        path.unlink()
    elif isinstance(data, bytes):
        path.write_bytes(data)
    else:
        moved = path.rename(base / "moved")
        path.symlink_to(moved, target_is_directory=moved.is_dir())
    with pytest.raises(archive.SealedArchiveError):
        build(base)
    assert not (base / "archive").exists()


@pytest.mark.parametrize("change", ["traversal", "dupe", "file", "run", "tamper", "rogue", "dir"])
def test_changed_archive_refuses(base, change):
    manifest = build(base)
    tree, files = base / "archive", manifest["runs"][0]["files"]
    if change == "traversal":
        files[0]["path"] = f"{RUN}/../view.json"
    elif change == "dupe":
        files.append(files[0])
    elif change in {"file", "run"}:
        (files if change == "file" else manifest["runs"]).pop(0)
    elif change == "dir":
        (tree / RUN / "unlisted").mkdir()
    else:
        (tree / (EDITION if change == "tamper" else f"{RUN}/rogue.txt")).write_bytes(b"Edition")
    (tree / archive.MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(archive.SealedArchiveError):
        archive.verify_sealed_archive(tree)


@pytest.mark.parametrize("path_only", [False, True])
def test_restore_rolls_back_after_copy(base, monkeypatch, path_only, fd_budget):
    build(base)
    run, portfolio = (base / "restored" / name for name in (RUN, PORTFOLIO))
    outside, moved = base / "outside", base / "moved"
    outside.mkdir()
    sentinel = outside / "sentinel"
    sentinel.write_bytes(b"keep")
    original = archive._writer
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
        run.mkdir(parents=True)
        portfolio.mkdir(parents=True)
    else:
        if not archive._DIR_FLAGS:
            pytest.skip("POSIX directory descriptors")
        run.parent.mkdir(parents=True)

    @contextmanager
    def fail_after_copy(path, dir_fd=None):
        with original(path, dir_fd) as writer:
            yield writer
            if path_only and path.name == "evidence.csv":
                assert (run / "view.json").read_bytes() == b"{}"
                writer.write(b"partial")
                raise OSError("Injected write failure")
        if not path_only:
            assert (run / path.name).read_bytes() == SEAL
            run.rename(moved)
            run.symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(archive, "_writer", fail_after_copy)
    with pytest.raises(archive.SealedArchiveError) as error:
        restore(base)
    if path_only:
        assert str(error.value.__cause__) == "Injected write failure"
        assert not list(run.iterdir()) and not list(portfolio.iterdir())
    else:
        assert moved.is_dir() and not list(moved.iterdir())
    assert list(outside.iterdir()) == [sentinel] and sentinel.read_bytes() == b"keep"
    assert not fd_budget[0]


@pytest.mark.parametrize("reparse", [False, True])
def test_path_restore_refuses_link_components(base, monkeypatch, reparse):
    monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    build(base)
    target, outside = base / "restored", base / "outside"
    outside.mkdir()
    if reparse:
        target.mkdir()
        lstat = Path.lstat
        info = SimpleNamespace(
            st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
        monkeypatch.setattr(Path, "lstat", lambda p: info if p == target else lstat(p))
    else:
        target.symlink_to(outside, target_is_directory=True)
    with pytest.raises(archive.SealedArchiveError, match="Links"):
        restore(base)
    assert not list(outside.iterdir())
