"""Frozen archive round-trip and refusal examples (AE-70A-01)."""

import json
import os
import stat
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from tools import sealed_archive as archive


def sha(data):
    return sha256(data).hexdigest()


RUN, PORTFOLIO = "_engine/runs/r1", "_engine/reference_portfolios/runs/rp1"
SELECTED, NEWS = f"{RUN}/requests/CP-1/{'a' * 64}/1", f"{RUN}/requests/CP-NEWS/{'b' * 64}/2"
REVIEW, SIGNAL, REQUEST = ".review.json", ".signal_authority.json", ".request.json"
EDITION = f"editions/{sha(b'edition')}.html"
HANDOFF = {"path": SELECTED[len(RUN) + 1 :] + ".response.md", "sha256": sha(b"md")}
SEAL = json.dumps({"handoffs": {"CP-1": HANDOFF}}).encode()
DIGEST = sha(SEAL)
FILES = {
    f"{RUN}/delivery-{DIGEST}.json": SEAL,
    f"{PORTFOLIO}/nested/evidence.csv": b"x,y\n1,2\n",
    EDITION: b"edition",
    "editions/legacy.html": b"legacy",
}
for stem, response in ((SELECTED, b"md"), (NEWS, b"news")):
    pins = {"signal_authority_sha256": sha(b"{}"), "response_sha256": sha(response)}
    FILES.update({stem + REVIEW: json.dumps(pins).encode(), stem + ".response.md": response})
    FILES.update(dict.fromkeys((stem + SIGNAL, stem + REQUEST), b"{}"))
for folder in (RUN, f"{RUN}/deliveries/release-1", f"{RUN}/deliveries/release-2"):
    FILES[f"{folder}/delivery.json"] = json.dumps({"files": {"view.json": sha(b"{}")}}).encode()
    FILES[f"{folder}/view.json"] = b"{}"


def populate(src, files):
    for name, raw in files.items():
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


@pytest.fixture
def world(tmp_path):
    root = tmp_path.resolve()
    src, bundle, out = (root / name for name in ("source", "archive", "restored"))
    populate(src, FILES | {f"{RUN}/unlisted.txt": b"outside the receipt"})
    build = partial(archive.archive_sealed_files, root=src, destination=bundle)
    build = partial(build, runs={"r1": DIGEST}, reference_portfolio_runs=("rp1",))
    build = partial(build, editions_dir=src / "editions")
    restore = partial(archive.restore_sealed_archive, archive_dir=bundle, root=out)
    restore = partial(restore, editions_dir=out / "editions")
    return SimpleNamespace(src=src, path=bundle, out=out, build=build, restore=restore)


@pytest.fixture(params=[False, True])
def fd_budget(monkeypatch, request):
    live, counts, path_only = set(), [], request.param
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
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
    return path_only, live, counts


def test_archive_verify_restore(world, fd_budget):
    siblings = {f"{PORTFOLIO}/p{i:03}/a.txt": str(i).encode() for i in range(300)}
    populate(world.src, siblings)
    expected, manifest = FILES | siblings, world.build()
    (run,), (portfolio,) = manifest["runs"], manifest["reference_portfolios"]
    assert manifest["schema_version"] == 1
    assert (run["run_folder"], run["delivery_digest"]) == ("r1", DIGEST)
    assert portfolio["run_id"] == "rp1"
    rows = [*run["files"], *portfolio["files"], *manifest["editions"]]
    actual = [(f.get("path", f.get("file")), f["sha256"], f["bytes"]) for f in rows]
    assert sorted(actual) == sorted((p, sha(raw), len(raw)) for p, raw in expected.items())
    assert archive.verify_sealed_archive(world.path) == world.restore() == manifest
    paths = (p for p in world.out.rglob("*") if p.is_file())
    assert {p.relative_to(world.out).as_posix(): p.read_bytes() for p in paths} == expected
    _, live, counts = fd_budget
    assert not live
    assert not archive._DIR_FLAGS or 0 < max(counts) <= 32


LINKS = [f"{RUN}/{name}" for name in ("view.json", "deliveries")]
MISSING = [stem + suffix for stem in (SELECTED, NEWS) for suffix in (SIGNAL, REVIEW)]
INVALID = [
    *dict.fromkeys([*MISSING, SELECTED + REQUEST, LINKS[0]]).items(),
    *dict.fromkeys(LINKS, "link").items(),
    (SELECTED + REQUEST, b"invalid JSON"),
    (EDITION, b"Edition"),
    (NEWS[:-1] + "3.response.md", b"orphaned response"),
    (NEWS + ".response.md", b"md"),
    (f"{RUN}/deliveries/release-2/.extra", b"extra"),
]


@pytest.mark.parametrize("name,data", INVALID)
def test_invalid_input_refuses(world, name, data):
    path = world.src / name
    if data is None:
        path.unlink()
    elif isinstance(data, bytes):
        path.write_bytes(data)
    else:
        moved = path.rename(world.src.with_name("moved"))
        path.symlink_to(moved, target_is_directory=moved.is_dir())
    pytest.raises(archive.SealedArchiveError, world.build)
    assert not world.path.exists()


@pytest.mark.parametrize("change", ["traversal", "dupe", "file", "run", "tamper", "rogue", "dir"])
def test_changed_archive_refuses(world, change):
    manifest = world.build()
    tree, files = world.path, manifest["runs"][0]["files"]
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
    pytest.raises(archive.SealedArchiveError, archive.verify_sealed_archive, tree)


def test_one_byte_tamper_refuses_before_restore_writes(world):
    world.build()
    path = world.path / EDITION
    path.write_bytes(b"Edition")
    with pytest.raises(archive.SealedArchiveError, match="pinned digest"):
        world.restore()
    assert not world.out.exists()


@pytest.mark.parametrize("target", [RUN, PORTFOLIO, "editions"])
def test_restore_refuses_nonempty_selected_targets(world, target):
    world.build()
    name = f"{target}/keep"
    populate(world.out, {name: b"existing"})
    before = set(world.out.rglob("*"))

    with pytest.raises(archive.SealedArchiveError, match="clean target directories"):
        world.restore()

    assert set(world.out.rglob("*")) == before
    assert (world.out / name).read_bytes() == b"existing"


@pytest.mark.parametrize("fault", ["existing-destination", "duplicate-run-id"])
def test_archive_refuses_invalid_selection(world, fault):
    if fault == "existing-destination":
        world.path.mkdir()
        with pytest.raises(archive.SealedArchiveError, match="destination"):
            world.build()
        assert not list(world.path.iterdir())
    else:
        with pytest.raises(archive.SealedArchiveError, match="Duplicate archive run identifier"):
            world.build(reference_portfolio_runs=("rp1", "RP1"))
        assert not world.path.exists()


def test_restore_refuses_missing_editions_directory(world):
    world.build()
    with pytest.raises(archive.SealedArchiveError, match="Missing restore editions directory"):
        world.restore(editions_dir=None)
    assert not world.out.exists()


def test_archive_publication_preserves_competing_empty_destination(world, monkeypatch):
    publish = archive._publish_stage
    created = []

    def competing_mkdir(stage, destination):
        destination.mkdir()
        created.append(destination.stat())
        publish(stage, destination)

    monkeypatch.setattr(archive, "_publish_stage", competing_mkdir)
    with pytest.raises(archive.SealedArchiveError, match="destination already exists"):
        world.build()
    assert os.path.samestat(world.path.stat(), created[0])
    assert not list(world.path.iterdir())


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
@pytest.mark.parametrize("overlap", ["delivery", "portfolio", "archive"])
def test_restore_refuses_overlapping_edition_targets(world, monkeypatch, path_only, overlap):
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    before = set(world.path.rglob("*"))
    editions = {
        "delivery": world.out / RUN / "deliveries/release-1/extra",
        "portfolio": world.out / PORTFOLIO / "extra",
        "archive": world.path,
    }

    with pytest.raises(archive.SealedArchiveError, match="overlaps"):
        world.restore(editions_dir=editions[overlap])

    assert not world.out.exists()
    assert set(world.path.rglob("*")) == before


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
def test_restore_removes_file_if_writer_identity_lookup_fails(world, monkeypatch, path_only):
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    original_writer, original_fstat = archive._writer, archive.os.fstat
    writer_fd = None

    @contextmanager
    def remember_writer(path, parent=None):
        nonlocal writer_fd
        with original_writer(path, parent) as writer:
            writer_fd = writer.fileno()
            try:
                yield writer
            finally:
                writer_fd = None

    def fail_writer_fstat(fd):
        if fd == writer_fd:
            raise OSError("Injected identity lookup failure")
        return original_fstat(fd)

    monkeypatch.setattr(archive, "_writer", remember_writer)
    monkeypatch.setattr(archive.os, "fstat", fail_writer_fstat)
    with pytest.raises(archive.SealedArchiveError) as caught:
        world.restore()
    assert str(caught.value.__cause__) == "Injected identity lookup failure"
    assert not world.out.exists()


@pytest.mark.parametrize("path_only", [False, True], ids=["dir-fd", "path-only"])
def test_restore_checks_exact_group_inventory_before_commit(world, monkeypatch, path_only):
    if path_only:
        monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    run = world.out / RUN
    run.mkdir(parents=True)
    foreign = run / "foreign.txt"
    group = archive._Restore.group

    def add_unexpected(self, source, target, prefix, entries):
        group(self, source, target, prefix, entries)
        if prefix == "editions":
            foreign.write_bytes(b"outside the restore")

    monkeypatch.setattr(archive._Restore, "group", add_unexpected)
    with pytest.raises(archive.SealedArchiveError, match="directory contents changed"):
        world.restore()
    assert list(run.iterdir()) == [foreign]
    assert foreign.read_bytes() == b"outside the restore"
    assert not (world.out / PORTFOLIO).exists()
    assert not (world.out / "editions").exists()


def test_restore_rolls_back_after_copy(world, monkeypatch, fd_budget):
    path_only, live, _ = fd_budget
    if not path_only and not archive._DIR_FLAGS:
        pytest.skip("POSIX directory descriptors")
    world.build()
    run, portfolio = world.out / RUN, world.out / PORTFOLIO
    outside, moved = (world.out.with_name(name) for name in ("outside", "moved"))
    sentinel = outside / "sentinel"
    populate(outside, {"sentinel": b"keep"})
    for folder in (run, portfolio) if path_only else (run.parent,):
        folder.mkdir(parents=True)
    original = archive._writer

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
    error = pytest.raises(archive.SealedArchiveError, world.restore)
    if path_only:
        assert str(error.value.__cause__) == "Injected write failure"
        assert not list(run.iterdir()) and not list(portfolio.iterdir())
    else:
        assert moved.is_dir() and not list(moved.iterdir())
    assert list(outside.iterdir()) == [sentinel] and sentinel.read_bytes() == b"keep"
    assert not live


@pytest.mark.parametrize("reparse", [False, True])
def test_path_restore_refuses_link_components(world, monkeypatch, reparse):
    monkeypatch.setattr(archive, "_DIR_FLAGS", 0)
    world.build()
    target, outside = world.out, world.out.with_name("outside")
    outside.mkdir()
    if reparse:
        target.mkdir()
        lstat, attrs = Path.lstat, stat.FILE_ATTRIBUTE_REPARSE_POINT
        info = SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=attrs)
        monkeypatch.setattr(Path, "lstat", lambda p: info if p == target else lstat(p))
    else:
        target.symlink_to(outside, target_is_directory=True)
    with pytest.raises(archive.SealedArchiveError, match="Links"):
        world.restore()
    assert not list(outside.iterdir())
