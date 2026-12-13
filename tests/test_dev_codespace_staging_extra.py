"""Artifact transport and candidate publication checks against local SSH and Git."""

from __future__ import annotations

import os
import subprocess
from functools import partial
from pathlib import Path
from tarfile import REGTYPE

import pytest
import test_dev_codespace_staging as frozen
from test_dev_codespace_staging import BRANCH, REF, REFUSAL, archive, commit, git

from tools import dev_codespace as cloud

repos = frozen.repos


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    tree = tmp_path.resolve() / "repo/.worktrees/r1-a1"
    (tree / "proof/nested").mkdir(parents=True)
    return tree


@pytest.mark.parametrize("case", ["valid", "symlink", "extension", "escape", "oversize", "scope"])
def test_pull_remote_artifacts(tmp_path: Path, tree: Path, case: str) -> None:
    proof = tree / "proof/nested"
    (proof / "progress.json").write_bytes(b"{}")
    if case == "symlink":
        outside = tmp_path / "private.txt"
        outside.write_bytes(b"outside")
        (proof / "leak.txt").symlink_to(outside)
    elif case == "extension":
        (proof / "command.exe").touch()
    elif case == "oversize":
        with (proof / "large.txt").open("wb") as target:
            target.truncate(10 * 1024 * 1024 + 1)

    def ssh(argv: list[str], *, check: bool, **kwargs: object) -> subprocess.CompletedProcess:
        assert argv[:-1] == ["gh", "codespace", "ssh", "-c", "test-cs", "--"]
        assert case != "escape"
        if case == "scope":
            payload = archive([(name, REGTYPE, b"x") for name in ("proof/in.txt", "other/out.txt")])
            return subprocess.CompletedProcess(argv, 0, payload, b"")
        result = subprocess.run(["/bin/sh", "-c", argv[-1]], check=check, **kwargs)
        if case != "valid":
            assert (result.returncode, result.stdout) == (1, b"")
            assert b'"ok": false' in result.stderr
        return result

    staging = tmp_path.resolve() / "staging"
    staging.mkdir()
    paths = ["../private.txt" if case == "escape" else "proof"]
    args = ("test-cs", str(tree.parent.parent), str(tree), paths, staging)
    if case == "valid":
        result = cloud.pull_remote_artifacts(*args, runner=ssh)
        assert (result / "proof/nested/progress.json").read_bytes() == b"{}"
        return
    match = "outside requested subpaths" if case == "scope" else None
    with pytest.raises(ValueError, match=match):
        cloud.pull_remote_artifacts(*args, runner=ssh)
    assert not list(staging.iterdir())


@pytest.mark.parametrize("case", ["large", "over-cap"])
def test_default_ssh(
    tmp_path: Path, tree: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    data = b"\x00\xff" * 110_000
    (tree / "proof/large.txt").write_bytes(data)
    gh = tmp_path / "gh"
    pid = tmp_path / "ssh.pid"
    command = 'shift 5; exec /bin/sh -c "$1"'
    if case == "over-cap":
        monkeypatch.setattr(cloud, "MAX_TAR_STREAM_BYTES", 180_000)
        command = f'echo $$ > "{pid}"; head -c 200000 /dev/zero; exec sleep 15'
    gh.write_text(f"#!/bin/sh\n{command}\n")
    gh.chmod(0o700)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    args = ("test-cs", str(tree.parent.parent), str(tree), ["proof"], tmp_path.resolve())
    if case == "large":
        staging = cloud.pull_remote_artifacts(*args, timeout=3)
        assert (staging / "proof/large.txt").read_bytes() == data
    else:
        with pytest.raises(ValueError, match="wire limit"):
            cloud.pull_remote_artifacts(*args, timeout=3)
        with pytest.raises(ProcessLookupError):
            os.kill(int(pid.read_text()), 0)


@pytest.mark.parametrize("mode", ["bundle", "fetch", "tag"])
def test_candidate_refs(repos: tuple[Path, Path, str], tmp_path: Path, mode: str) -> None:
    upstream, coordinator, base = repos
    candidate = commit(upstream, "candidate.txt", "Candidate")
    source = f"refs/heads/{BRANCH}"
    fetch_head = coordinator / ".git/FETCH_HEAD"
    fetch_head.write_text("preserve me\n")
    publish = partial(cloud.fetch_pushed_candidate, coordinator)
    if mode == "tag":
        git(upstream, "tag", "-am", "Annotated", "annotated", candidate)
        git(upstream, "symbolic-ref", source, "refs/tags/annotated")
    else:
        git(upstream, "update-ref", source, candidate)
        git(coordinator, "update-ref", REF, base)
    if mode == "bundle":
        bundle = tmp_path / "candidate.bundle"
        git(upstream, "bundle", "create", str(bundle), source)
        publish = partial(cloud.import_staged_bundle, coordinator, bundle)

    approved = {"run": "r1", "attempt": "a1", "branch": BRANCH, "approved_base": base}
    for expected in (base, candidate):
        with pytest.raises(REFUSAL):
            publish(expected_candidate=expected, **approved)
        current = git(coordinator, "for-each-ref", "--format=%(objectname)", REF)
        assert current == ("" if mode == "tag" else base)
        assert not git(coordinator, "for-each-ref", "refs/dev-candidates-tmp/")
        assert fetch_head.read_text() == "preserve me\n"


def test_symlinked_staging_ancestor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path.resolve()
    (root / "real/staging").mkdir(parents=True)
    (root / "alias").symlink_to(root / "real", target_is_directory=True)
    staging = root / "alias/staging"

    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("SSH and staging allocation must follow ancestor validation")

    monkeypatch.setattr(cloud.tempfile, "mkdtemp", unexpected)
    with pytest.raises(ValueError, match="symlinked ancestors"):
        args = ("test-cs", "/workspaces/repo", "/workspaces/repo/.worktrees/r-a", ["proof"])
        cloud.pull_remote_artifacts(*args, staging, runner=unexpected)
    with pytest.raises(ValueError, match="symlinked ancestors"):
        cloud.extract_bounded_tar_bytes(archive([]), staging)
    assert not list(staging.iterdir())
