"""Independent S2a answers for the Codespace trust boundaries."""

from __future__ import annotations

import argparse
import io
import json
import os
import stat
import subprocess
import tarfile
from contextlib import closing
from pathlib import Path

import pytest

from tools import dev_codespace as cloud
from tools import dev_ledger

URL = "https://github.com/ericmg13/credit-os2"
BRANCH = "cloud-dev/r1/a1"
REF = "refs/dev-candidates/r1/a1"
DOC = "spec.md"
REFUSAL = (ValueError, RuntimeError, subprocess.CalledProcessError)


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True, timeout=5).strip()


def commit(repo: Path, name: str, text: str) -> str:
    (repo / name).write_text(text)
    git(repo, "add", "--", name)
    git(repo, "commit", "-qm", name)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, str]:
    for key, value in {
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CEILING_DIRECTORIES": str(tmp_path.parent.resolve()),
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }.items():
        monkeypatch.setenv(key, value)
    upstream, checkout = tmp_path / "upstream", tmp_path / "credit-os2"
    git(tmp_path, "init", "-qb", "main", str(upstream))
    base = commit(upstream, DOC, "Approved document\n")
    git(tmp_path, "clone", "-q", str(upstream), str(checkout))
    git(checkout, "config", "user.name", "Fixture")
    git(checkout, "config", "user.email", "fixture@example.invalid")
    return upstream, checkout, base


def archive(entries: list[tuple[str, bytes, bytes]]) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as tar:
        for name, kind, data in entries:
            member = tarfile.TarInfo(name)
            member.type = kind
            member.size = len(data)
            if kind in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                member.linkname = "first.txt"
            tar.addfile(member, io.BytesIO(data))
    return output.getvalue()


@pytest.fixture
def archive_writes(monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, int]]:
    writes: list[tuple[int, int]] = []
    real_open = os.open

    def watch(
        path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        if flags & os.O_CREAT:
            writes.append((flags, mode))
        return real_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", watch)
    return writes


def test_codespace_tar_stages_regular_files_exclusively(
    tmp_path: Path,
    archive_writes: list[tuple[int, int]],
) -> None:
    assert cloud.ALLOWED_ARTIFACT_EXTENSIONS == frozenset(
        {".png", ".json", ".txt", ".md", ".sh", ".bundle"}
    )
    assert (
        cloud.MAX_ARTIFACT_FILES,
        cloud.MAX_ARTIFACT_FILE_BYTES,
        cloud.MAX_ARTIFACT_TOTAL_BYTES,
    ) == (
        200,
        10 * 1024 * 1024,
        50 * 1024 * 1024,
    )
    payload = archive([("nested/result.json", tarfile.REGTYPE, b"{}")])
    destination = cloud.extract_bounded_tar_bytes(payload, tmp_path)
    assert destination.parent.resolve() == tmp_path.resolve()
    assert stat.S_IMODE(destination.stat().st_mode) == 0o700
    assert (destination / "nested/result.json").read_bytes() == b"{}"
    assert len(archive_writes) == 1
    flags, mode = archive_writes[0]
    required = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    assert flags & required == required
    assert mode == 0o600


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("link.txt", tarfile.SYMTYPE),
        ("hard.txt", tarfile.LNKTYPE),
        ("pipe.txt", tarfile.FIFOTYPE),
        ("device.txt", tarfile.CHRTYPE),
        ("../protected.txt", tarfile.REGTYPE),
        ("first.txt", tarfile.REGTYPE),
        ("first.txt/item.txt", tarfile.REGTYPE),
        ("tool.py", tarfile.REGTYPE),
        ("tool.exe", tarfile.REGTYPE),
    ],
)
def test_codespace_tar_rejects_all_members_before_first_write(
    tmp_path: Path,
    archive_writes: list[tuple[int, int]],
    name: str,
    kind: bytes,
) -> None:
    parent = tmp_path / "staging"
    parent.mkdir()
    protected = tmp_path / "protected.txt"
    protected.write_bytes(b"original")
    payload = archive([("first.txt", tarfile.REGTYPE, b"valid"), (name, kind, b"")])
    assert_tar_refused(payload, parent, archive_writes)
    assert protected.read_bytes() == b"original"


def assert_tar_refused(payload: bytes, parent: Path, writes: list[tuple[int, int]]) -> None:
    with pytest.raises((ValueError, tarfile.TarError)):
        cloud.extract_bounded_tar_bytes(payload, parent)
    assert writes == []
    assert not any(path.is_file() or path.is_symlink() for path in parent.rglob("*"))


@pytest.mark.parametrize("limit", ["count", "individual", "total", "absolute"])
def test_codespace_tar_rejects_sizes_counts_and_absolute_paths_before_writing(
    tmp_path: Path,
    archive_writes: list[tuple[int, int]],
    limit: str,
) -> None:
    mib = 1024 * 1024
    entries = [("first.txt", tarfile.REGTYPE, b"x")]
    if limit == "count":
        entries.extend((f"{i}.txt", tarfile.REGTYPE, b"x") for i in range(200))
    elif limit == "individual":
        entries.append(("large.txt", tarfile.REGTYPE, b"x" * (10 * mib + 1)))
    elif limit == "total":
        chunk = b"x" * (10 * mib)
        entries.extend((f"{i}.txt", tarfile.REGTYPE, chunk) for i in range(5))
    else:
        entries.append((str(tmp_path / "absolute.txt"), tarfile.REGTYPE, b"x"))
    parent = tmp_path / "staging"
    parent.mkdir()
    assert_tar_refused(archive(entries), parent, archive_writes)
    assert not (tmp_path / "absolute.txt").exists()


def test_codespace_bundle_import_creates_candidate_ledger_can_accept(
    repos: tuple[Path, Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    upstream, coordinator, base = repos
    git(upstream, "switch", "-qc", BRANCH)
    candidate = commit(upstream, "deliverable.txt", "Candidate\n")
    tree = git(upstream, "rev-parse", f"{candidate}^{{tree}}")
    bundle = tmp_path / "candidate.bundle"

    def import_candidate(expected: str, approved: str = base) -> str:
        return cloud.import_staged_bundle(
            coordinator,
            bundle,
            run="r1",
            attempt="a1",
            approved_base=approved,
            expected_candidate=expected,
            branch=BRANCH,
        )

    bundle.write_bytes(b"not a bundle\n")
    with pytest.raises(REFUSAL):
        import_candidate(candidate)
    with pytest.raises(subprocess.CalledProcessError):
        git(coordinator, "rev-parse", "--verify", REF)
    git(upstream, "bundle", "create", str(bundle), f"{base}..refs/heads/{BRANCH}")
    with pytest.raises(subprocess.CalledProcessError):
        git(coordinator, "cat-file", "-e", candidate)
    assert import_candidate(candidate) == candidate
    assert git(coordinator, "rev-parse", "--verify", REF) == candidate
    monkeypatch.chdir(coordinator)
    assert dev_ledger.commit_tree(candidate) == tree
    with closing(dev_ledger.connect(tmp_path / "dev.sqlite")) as conn:
        dev_ledger.start_run(
            conn, argparse.Namespace(run="r1", spec="s", plan="p", cap=0, workers=1)
        )
        attempt = argparse.Namespace(
            run="r1",
            id="a1",
            expected_revision=1,
            reserve=0,
            spec="s",
            plan="p",
            role="builder",
            actual=0,
            candidate=candidate,
        )
        dev_ledger.launch_run(conn, attempt)
        dev_ledger.settle_run(conn, attempt)
        dev_ledger.accept_run(conn, attempt)
        row = conn.execute("SELECT kind, result FROM events WHERE id='accept:a1'").fetchone()
        assert row["kind"] == "accept"
        assert json.loads(row["result"]) == {
            "candidate_sha": candidate,
            "tree": tree,
            "revision": 1,
        }
    git(coordinator, "update-ref", "-d", REF)
    with pytest.raises(REFUSAL):
        import_candidate(base)
    git(coordinator, "update-ref", "-d", REF)
    divergent = commit(coordinator, "local.txt", "Divergent local commit\n")
    with pytest.raises(REFUSAL):
        import_candidate(candidate, divergent)


def test_codespace_push_is_create_only_even_for_fast_forward(repos: tuple[Path, Path, str]) -> None:
    upstream, repo, base = repos
    approved_urls = [URL, "git@github.com:EricMG13/credit-os2.git"]
    assert len(cloud.verify_push_urls(approved_urls)) == 2
    for urls in ([], [URL, "https://github.com/elsewhere/credit-os2"]):
        with pytest.raises(ValueError):
            cloud.verify_push_urls(urls)
    argv = cloud.build_atomic_create_push_argv(base, BRANCH)
    assert argv == [
        "git",
        "push",
        "--atomic",
        f"--force-with-lease=refs/heads/{BRANCH}:",
        "origin",
        f"{base}:refs/heads/{BRANCH}",
    ]
    subprocess.run(argv, cwd=repo, capture_output=True, check=True, timeout=5)
    newer = commit(repo, "newer.txt", "Fast-forward candidate\n")
    refused = subprocess.run(
        cloud.build_atomic_create_push_argv(newer, BRANCH),
        cwd=repo,
        capture_output=True,
        check=False,
        timeout=5,
    )
    assert refused.returncode != 0
    assert git(upstream, "rev-parse", f"refs/heads/{BRANCH}") == base
    assert (
        cloud.fetch_pushed_candidate(
            repo,
            run="r1",
            attempt="a1",
            approved_base=base,
            expected_candidate=base,
            branch=BRANCH,
        )
        == base
    )
    assert git(repo, "rev-parse", REF) == base
