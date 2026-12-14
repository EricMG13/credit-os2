"""Independent S2a answers for the Codespace trust boundaries."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path, PurePosixPath
from threading import Event

import pytest

from tools import dev_codespace as cloud
from tools import dev_ledger

HOST = "my-cs"
URL = "https://github.com/ericmg13/credit-os2"
BRANCH = "cloud-dev/r1/a1"
DOC = "spec.md"
REFUSAL = (ValueError, RuntimeError, subprocess.CalledProcessError)


def test_codespace_validators_and_ssh_argv() -> None:
    assert cloud.SUPPORTED_ENVIRONMENTS == ("local", "gh-codespace")
    assert cloud.validate_codespace_name("My.Cloud_1") == "My.Cloud_1"
    root = PurePosixPath("/workspaces/credit-os2")
    assert cloud.validate_remote_root(str(root)) == root
    assert cloud.derive_remote_worktree(root, "r1", "a1") == root / ".worktrees/r1-a1"
    assert cloud.derive_remote_branch("cloud-dev/", "r1", "a1") == BRANCH
    assert cloud.build_ssh_codex_argv(HOST) == [
        "gh",
        "codespace",
        "ssh",
        "-c",
        HOST,
        "--",
        "env XLOOP_CHILD=1 codex app-server --listen stdio://",
    ]

    for bad_name in ("-option", "has space", "..", "cs;false", "cs\n", "a" * 129):
        with pytest.raises(ValueError):
            cloud.validate_codespace_name(bad_name)
    for bad_root in (
        "workspaces/credit-os2",
        "/workspaces/../elsewhere",
        "/workspaces//credit-os2",
        "/workspaces/./credit-os2",
        "/workspaces/credit-os2/",
        "/workspaces/credit os2",
        "/workspaces/a;false",
    ):
        with pytest.raises(ValueError):
            cloud.validate_remote_root(bad_root)
    for bad_token in ("../r1", "..", "a/b", "a b", "a;false", "a" * 65):
        with pytest.raises(ValueError):
            cloud.derive_remote_worktree(root, bad_token, "a1")
        with pytest.raises(ValueError):
            cloud.derive_remote_worktree(str(root), "r1", bad_token)
        with pytest.raises(ValueError):
            cloud.derive_remote_branch("cloud-dev/", bad_token, "a1")
        with pytest.raises(ValueError):
            cloud.derive_remote_branch("cloud-dev/", "r1", bad_token)
    for bad_prefix in ("cloud/dev/", "cloud-dev", "a;false/"):
        with pytest.raises(ValueError):
            cloud.derive_remote_branch(bad_prefix, "r1", "a1")


def test_codespace_helper_preserves_json_across_actual_shell_boundary() -> None:
    argv = cloud.build_ssh_helper_argv(HOST)
    assert argv[:6] == ["gh", "codespace", "ssh", "-c", HOST, "--"]
    trailing = argv[argv.index("--") + 1 :]
    assert len(trailing) == 1
    assert cloud.build_ssh_helper_argv("other-host")[6:] == trailing
    command = shlex.split(trailing[0])
    assert command[:2] == ["python3", "-c"] and len(command) == 4
    assert shlex.join(command) == trailing[0]
    prompt = "$(id) `id`; $HOME 'single' \"double\"\nsecond line"
    reply = subprocess.run(
        ["/bin/sh", "-c", " ".join(trailing)],
        input=json.dumps({"action": "echo", "prompt": prompt}),
        text=True,
        capture_output=True,
        check=True,
        timeout=5,
    )
    assert json.dumps(prompt) in json.dumps(json.loads(reply.stdout))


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
    return upstream, checkout.resolve(), base


def test_codespace_classifies_documents_against_approved_tree(
    repos: tuple[Path, Path, str],
    tmp_path: Path,
) -> None:
    _, repo, base = repos
    external = tmp_path / "external-plan.md"
    external.write_text("External plan\n")
    tracked = repo / DOC
    hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (tracked, external)}
    assert cloud.classify_approved_documents(repo, base, hashes) == (
        {DOC: hashes[tracked]},
        {external: hashes[external]},
    )
    late = repo / "late.md"
    commit(repo, late.name, "Added after approval\n")
    with pytest.raises(ValueError):
        cloud.classify_approved_documents(
            repo, base, {late: hashlib.sha256(late.read_bytes()).hexdigest()}
        )


@pytest.fixture
def remote_repos(
    repos: tuple[Path, Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path, str]:
    upstream, repo, _ = repos
    git(repo, "remote", "set-url", "origin", URL)
    git(repo, "config", "--add", "remote.origin.pushurl", URL)
    git(repo, "config", "--add", "remote.origin.pushurl", "git@github.com:EricMG13/credit-os2.git")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    real_git = shutil.which("git")
    assert real_git is not None
    # Only the transport is replaced. Remote helper, Git checks, and document reads run for real.
    (bin_dir / "gh").write_text(
        "#!/bin/sh\n"
        'test "$#" -eq 6 && test "$1 $2 $3 $4 $5" = "codespace ssh -c my-cs --" || exit 97\n'
        'exec /bin/sh -c "$6"\n'
    )
    rewrite = shlex.quote(f"url.{upstream.as_uri()}.insteadOf={URL}")
    git_exe = shlex.quote(real_git)
    (bin_dir / "git").write_text(
        "#!/bin/sh\n"
        "for arg do\n"
        f'  if [ "$arg" = fetch ]; then exec {git_exe} -c {rewrite} "$@"; fi\n'
        "done\n"
        f'exec {git_exe} "$@"\n'
    )
    for executable in bin_dir.iterdir():
        executable.chmod(0o700)
    monkeypatch.setenv("PATH", str(bin_dir), prepend=os.pathsep)
    return repos


def check_remote(
    repo: Path,
    base: str,
    *,
    candidate: str | None = None,
    attempt: str = "a1",
) -> str:
    evidence = cloud.collect_pre_admission_evidence(
        HOST,
        PurePosixPath(repo),
        base,
        PurePosixPath(repo / ".worktrees" / f"r1-{attempt}"),
        role="reviewer" if candidate else "builder",
        candidate=candidate,
        tracked_docs={DOC: hashlib.sha256(b"Approved document\n").hexdigest()},
    )
    digest = evidence["pre_admission_digest"]
    assert isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
    return digest


def test_codespace_pre_admission_binds_real_review_candidate_and_checks_ancestry(
    remote_repos: tuple[Path, Path, str],
) -> None:
    upstream, repo, base = remote_repos
    candidate = commit(upstream, "findings.txt", "Candidate\n")
    git(upstream, "branch", "review", candidate)
    git(upstream, "reset", "--hard", base)
    digest = check_remote(repo, base, candidate=candidate)
    assert check_remote(repo, base, candidate=candidate) == digest
    assert check_remote(repo, base, candidate=candidate, attempt="a2") != digest
    unrelated = git(
        repo, "commit-tree", git(repo, "rev-parse", f"{base}^{{tree}}"), "-m", "Other root"
    )
    assert unrelated != base
    with pytest.raises(REFUSAL):
        check_remote(repo, base, candidate=unrelated)


@pytest.mark.parametrize(
    "drift", ["fetch-url", "second-push-url", "base", "worktree", "deleted", "replaced", "symlink"]
)
def test_codespace_pre_admission_refuses_drift(
    remote_repos: tuple[Path, Path, str],
    tmp_path: Path,
    drift: str,
) -> None:
    upstream, repo, base = remote_repos
    check_remote(repo, base)  # Same fixture must be admissible before the single change.
    if drift == "fetch-url":
        git(repo, "remote", "set-url", "origin", upstream.as_uri())
    elif drift == "second-push-url":
        git(
            repo,
            "config",
            "--add",
            "remote.origin.pushurl",
            "https://github.com/elsewhere/credit-os2",
        )
    elif drift == "base":
        commit(upstream, "next.txt", "Upstream moved\n")
        assert git(repo, "rev-parse", "origin/main") == base
    elif drift == "worktree":
        (repo / ".worktrees/r1-a1").mkdir(parents=True)
    elif drift == "deleted":
        (repo / DOC).unlink()
    elif drift == "replaced":
        (repo / DOC).write_text("Changed document\n")
    else:
        external = tmp_path / "identical-spec.md"
        external.write_bytes((repo / DOC).read_bytes())
        (repo / DOC).unlink()
        (repo / DOC).symlink_to(external)
    with pytest.raises(REFUSAL):
        check_remote(repo, base)


def test_codespace_precheck_stall_leaves_sqlite_available(
    remote_repos: tuple[Path, Path, str],
    tmp_path: Path,
) -> None:
    _, repo, base = remote_repos
    db = tmp_path / "dev.sqlite"
    with closing(dev_ledger.connect(db)) as conn:
        dev_ledger.start_run(
            conn, argparse.Namespace(run="r1", spec="s", plan="p", cap=0, workers=1)
        )
    entered, release = Event(), Event()

    def pause[**P, R](runner: Callable[P, R]) -> Callable[P, R]:
        def staged(*args: P.args, **kwargs: P.kwargs) -> R:
            entered.set()
            assert release.wait(5), "test did not release simulated SSH"
            return runner(*args, **kwargs)

        return staged

    def precheck_and_admit() -> None:
        with closing(dev_ledger.connect(db)) as conn:
            evidence = cloud.collect_pre_admission_evidence(
                HOST,
                PurePosixPath(repo),
                base,
                PurePosixPath(repo / ".worktrees/r1-a1"),
                role="builder",
                candidate=None,
                tracked_docs={},
                runner=pause(subprocess.run),
            )

            def bind(active: sqlite3.Connection) -> None:
                assert active.in_transaction
                dev_ledger.event(active, "r1", "route:a1", "route-resolved", evidence)

            launch = argparse.Namespace(
                run="r1",
                id="a1",
                expected_revision=1,
                reserve=0,
                spec="s",
                plan="p",
                role="builder",
            )
            dev_ledger.launch_run(conn, launch, admit=bind)

    with ThreadPoolExecutor(max_workers=1) as pool:
        work = pool.submit(precheck_and_admit)
        try:
            assert entered.wait(5), "the SSH runner was never called"
            with closing(sqlite3.connect(db, timeout=0)) as other, other:
                other.execute("BEGIN IMMEDIATE")
                dev_ledger.event(other, "r1", "other-write", "note", {"ok": True})
            assert not work.done()
        finally:
            release.set()
        work.result(timeout=10)
    with closing(dev_ledger.connect(db)) as conn:
        assert conn.execute("SELECT 1 FROM events WHERE id='other-write'").fetchone()
        route = conn.execute("SELECT result FROM events WHERE id='route:a1'").fetchone()
        assert re.fullmatch(r"[a-f0-9]{64}", json.loads(route["result"])["pre_admission_digest"])


def test_classify_symlinks_and_checkout_roots(repos, tmp_path, monkeypatch) -> None:
    upstream, repo, base = repos
    classify = cloud.classify_approved_documents
    alias = upper if (upper := repo.with_name(repo.name.upper())).exists() else repo
    sha = "a" * 64
    (sub := repo / "sub").mkdir()
    (sub / DOC).touch()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(repo))
    for link, target in (
        (repo / "link.md", upstream / DOC),
        (repo.parent / "link.md", repo / DOC),
        (repo / "alias", repo),
        (repo.parent / "dir-link", alias / "sub"),
    ):
        link.symlink_to(target)
        path = link / DOC if target.is_dir() else link
        pytest.raises(ValueError, classify, repo, base, {path: sha})
    git(repo, "worktree", "add", "--detach", str(linked := repo / "secondary"), base)
    pytest.raises(ValueError, classify, repo, base, {linked / DOC: sha}).match("another worktree")
    git(tmp_path, "clone", "-q", str(upstream), str(other := tmp_path / "other-clone"))
    pytest.raises(ValueError, classify, repo, base, {other / DOC: sha})
    (other / "sub").mkdir()
    (nested := other / "sub" / DOC).touch()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(other))
    pytest.raises(ValueError, classify, repo, base, {nested: sha})
    (other / ".git/config").write_text("[bad\n")
    pytest.raises(ValueError, classify, repo, base, {other / DOC: sha})
    upstream_only = commit(upstream, "other.md", "Upstream only\n")
    (repo / "other.md").touch()
    monkeypatch.setenv("GIT_DIR", str(upstream / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(repo))
    pytest.raises(REFUSAL, classify, repo, upstream_only, {repo / "other.md": sha})
    expected = ({DOC: sha}, {})
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "bogus")
    assert classify(repo, base, {alias / DOC: "A" * 64}) == expected
    assert classify(alias, base, {repo / DOC: "A" * 64}) == expected
    external = {Path("/etc/hosts").resolve(): "b" * 64}
    assert classify(repo, base, {**external, repo / DOC: sha}) == (expected[0], external)


@pytest.mark.parametrize("drift", ["url", "refs", "grafts", "shallow", "common", "config", "blob"])
def test_pre_admission_refuses_repository_drift(remote_repos, monkeypatch, drift: str) -> None:
    upstream, repo, base = remote_repos
    candidate = None
    if drift == "url":
        git(repo, "config", "--add", "remote.origin.url", upstream.as_uri())
    elif drift == "refs":
        git(repo, "config", "--unset-all", "remote.origin.fetch")
        commit(upstream, "next.txt", "Next revision\n")
    elif drift == "blob":
        candidate = commit(repo, DOC, "Candidate document\n")
        (repo / DOC).write_bytes(b"Approved document\n")
    elif drift == "common":
        common = shutil.copytree(repo / ".git", repo.parent / "common-git")
        (common / "info/grafts").write_text(f"{base}\n")
        (repo / ".git/commondir").write_text(f"{common}\n")
    elif drift == "config":
        clean = shutil.copyfile(repo / ".git/config", repo.parent / "clean.cfg")
        git(repo, "config", "--add", "remote.origin.pushurl", f"{URL}\n{URL}")
        monkeypatch.setenv("GIT_CONFIG", str(clean))
    else:
        (repo / ".git" / ("info/grafts" if drift == "grafts" else drift)).write_text(f"{base}\n")
    pytest.raises(REFUSAL, check_remote, repo, base, candidate=candidate)


def test_pre_admission_candidate_env_and_tokens(remote_repos, monkeypatch) -> None:
    from functools import partial

    _, repo, base = remote_repos
    candidate = commit(repo, "review.txt", "Review\n")
    git(repo, "tag", "origin/main", candidate)
    git(repo, "replace", candidate, base)
    git(repo, "tag", "-am", "candidate tag", "review", candidate)
    with pytest.raises(ValueError, match="must be a Git commit"):
        check_remote(repo, base, candidate=git(repo, "rev-parse", "refs/tags/review"))
    expected = check_remote(repo, base, candidate=candidate)
    for key, value in {
        **dict.fromkeys(("GIT_CONFIG", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"), os.devnull),
        **dict.fromkeys(("GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_PARAMETERS"), "invalid"),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "remote.origin.pushurl",
        "GIT_CONFIG_VALUE_0": "https://example.invalid/other",
    }.items():
        monkeypatch.setenv(key, value)
    assert check_remote(repo, base, candidate=candidate.upper()) == expected
    pytest.raises(ValueError, cloud.validate_codespace_name, "work..space")
    for token in ("a/b", "a..b", "a.", ".hidden", "-dash", "a.lock", ".."):
        pytest.raises(ValueError, cloud.derive_remote_branch, f"{token}/", "r1", "a1")
        pytest.raises(ValueError, cloud.derive_remote_worktree, str(repo), "r1", token)
        if token in {"a/b", "a..b", "a."}:
            pytest.raises(ValueError, check_remote, repo, base, attempt=token).match("worktree")
    assert cloud.derive_remote_branch("cloud-dev/", "_run", "_a1") == "cloud-dev/_run/_a1"

    options = {"role": "builder", "candidate": None, "tracked_docs": {}}
    evidence = partial(cloud.collect_pre_admission_evidence, HOST, str(repo), base, **options)
    tree = cloud.derive_remote_worktree(str(repo), "_run", "_a1")
    assert evidence(tree)["worktree"] == str(repo / ".worktrees/_run-_a1")
    tree = cloud.derive_remote_worktree(str(repo), "dev-1", "a")
    first = evidence(tree, run="dev-1", attempt="a")
    second = evidence(tree, run="dev", attempt="1-a")
    assert first["pre_admission_digest"] != second["pre_admission_digest"]
    for ids in ({"run": "dev-1"}, {"attempt": "a"}, {"run": "dev", "attempt": "a"}):
        pytest.raises(ValueError, evidence, tree, **ids)
