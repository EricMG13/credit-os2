"""Offline tests for tools/pr_cleanup.py on throwaway repositories under tmp_path."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from tools import pr_cleanup as cleanup

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "tools" / "pr_cleanup.py"
PR = 7
SECTIONS = (
    "df -k before:",
    "du -sk before:",
    "archive:",
    "outcomes:",
    "worktree ",
    "branch ",
    "scratch ",
    "df -k after:",
    "du -sk after:",
)


@dataclass
class Fx:
    root: Path
    env: dict[str, str]
    primary: Path
    wt: Path
    scratch: Path
    other: Path
    unlisted: Path
    head: str

    @property
    def archive(self) -> Path:
        return self.primary / ".superpowers" / "archive" / f"pr-{PR}-{self.head[:12]}"


def git(fx_env: dict[str, str], cwd: Path, *args: str) -> str:
    cmd = ["git", *args]
    return subprocess.run(
        cmd, cwd=cwd, env=fx_env, capture_output=True, text=True, check=True
    ).stdout


def build(root: Path) -> Fx:
    root = Path(os.path.realpath(root))
    root.mkdir(parents=True, exist_ok=True)
    cfg = root / "gitconfig"
    cfg.write_text("[user]\n\tname = T\n\temail = t@example.com\n[commit]\n\tgpgsign = false\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1")
    primary, wt = root / "primary", root / "wt-pr"
    git(env, root, "init", "--bare", "-b", "main", "origin.git")
    git(env, root, "clone", "origin.git", "primary")
    (primary / ".gitignore").write_text(".superpowers/\n")
    git(env, primary, "add", ".")
    git(env, primary, "commit", "-m", "base")
    git(env, primary, "push", "-u", "origin", "main")
    git(env, primary, "worktree", "add", "-b", "pr-branch", str(wt))
    (wt / "feature.txt").write_text("feature\n")
    for name, text in (("a.txt", "alpha"), ("sub/b.txt", "bravo bravo")):
        (wt / ".superpowers" / name).parent.mkdir(parents=True, exist_ok=True)
        (wt / ".superpowers" / name).write_text(text)
    git(env, wt, "add", "feature.txt")
    git(env, wt, "commit", "-m", "feature")
    head = git(env, wt, "rev-parse", "HEAD").strip()
    git(env, primary, "merge", "--no-ff", "-m", "merge pr", "pr-branch")
    git(env, primary, "push", "origin", "main")
    other = root / "wt-other"
    git(env, primary, "worktree", "add", "-b", "other-branch", str(other))
    scratch, unlisted = root / "scratch-a", root / "scratch-unlisted"
    for d in (scratch, unlisted):
        (d / "deep").mkdir(parents=True)
        (d / "deep" / "f.txt").write_text(d.name)
    return Fx(root, env, primary, wt, scratch, other, unlisted, head)


@pytest.fixture
def fx(tmp_path: Path) -> Fx:
    return build(tmp_path)


def manifest(fx: Fx, **over: object) -> Path:
    data: dict[str, object] = {
        "pr": PR,
        "head": fx.head,
        "worktree": str(fx.wt),
        "branch": "pr-branch",
        "scratch": [str(fx.scratch)],
        "ledger": None,
        "attempts": [],
    }
    data.update(over)
    path = fx.primary / ".superpowers" / "pr-cleanup" / f"{PR}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    return path


def go(
    fx: Fx, *extra: str, cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--pr", str(PR), *extra],
        cwd=cwd or fx.primary,
        env={**fx.env, **(env or {})},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def tree(path: Path) -> dict[str, tuple[int, str]]:
    """File list with size and sha256 of every file."""
    return {
        str(p.relative_to(path)): (p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest())
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def assert_intact(fx: Fx, *, archive: bool = False) -> None:
    assert fx.wt.is_dir()
    assert fx.scratch.is_dir()
    assert str(fx.wt) in git(fx.env, fx.primary, "worktree", "list", "--porcelain")
    assert "pr-branch" in git(fx.env, fx.primary, "branch", "--list", "pr-branch")
    assert fx.archive.exists() is archive


@pytest.fixture
def run_clean(fx: Fx, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    # The sandbox can require tmp_path inside a checkout. Exclude only the host
    # checkout markers above the fixture, leaving every test repository visible.
    lexists = os.path.lexists
    host_markers = {str(parent / ".git") for parent in fx.root.parents if lexists(parent / ".git")}

    def run(*flags: str, cwd: Path | None = None, scan: bool = False):
        with monkeypatch.context() as env:
            env.chdir(cwd or fx.primary)
            env.setattr(
                os.path, "lexists", lambda p: os.fspath(p) not in host_markers and lexists(p)
            )
            for name in ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM"):
                env.setenv(name, fx.env[name])
            if not scan:
                env.setattr(cleanup, "gather_procs", cleanup.Procs)
            code = cleanup.main(["--pr", str(PR), *flags])
        report = capsys.readouterr()
        return subprocess.CompletedProcess([], code, report.out, report.err)

    return run


def make_attempt(fx: Fx, state: str | None) -> dict[str, object]:
    ledger = fx.root / "ledger.db"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE attempts (run TEXT, id TEXT, state TEXT)")
        db.execute("INSERT INTO attempts VALUES ('r1', 'a1', ?)", (state,))
    return {"ledger": str(ledger), "attempts": [{"run": "r1", "id": "a1"}]}


@pytest.mark.parametrize("case", ["ordinary", "lagging", "absent"])
def test_absent_scratch_does_not_block_cleanup(fx, run_clean, case):
    absent = fx.root / "already-gone"
    scratch = [str(absent), str(fx.scratch)] if case == "absent" else [str(fx.scratch)]
    if case == "lagging":
        git(fx.env, fx.primary, "switch", "--detach", "main^1")
        git(fx.env, fx.wt, "reset", "--hard", "HEAD^")
    manifest(fx, scratch=scratch, **make_attempt(fx, "settled"))
    source = tree(fx.wt / ".superpowers")
    bystanders = tree(fx.other), tree(fx.unlisted)
    dry = run_clean("--dry-run")
    assert dry.returncode == 0 and "would remove" in dry.stdout, dry.stdout
    assert_intact(fx)
    done = run_clean()
    assert done.returncode == 0 and "verified" in done.stdout, done.stdout
    assert source and tree(fx.archive) == source
    assert (tree(fx.other), tree(fx.unlisted)) == bystanders
    assert not fx.wt.exists() and not fx.scratch.exists()
    assert str(fx.wt) not in git(fx.env, fx.primary, "worktree", "list", "--porcelain")
    assert not git(fx.env, fx.primary, "branch", "--list", "pr-branch")
    for report in (dry.stdout, done.stdout):
        if case == "absent":
            assert f"scratch {absent}: absent" in report
        lines = report.splitlines()
        positions = [
            next(i for i, line in enumerate(lines) if line.lstrip().startswith(key))
            for key in SECTIONS
        ]
        assert positions == sorted(set(positions))
        assert "Filesystem" in report
    assert f"{fx.wt}: removed" in done.stdout and "absent" in done.stdout
    assert f"scratch {fx.scratch}: removed" in done.stdout


@pytest.mark.parametrize(
    ("case", "reason"),
    [
        ("dirty", "uncommitted or untracked"),
        ("locked", "locked"),
        ("unmerged", "unmerged head"),
        ("active", "unsettled or unknown"),
        (None, "unsettled or unknown"),
        ("unknown", "unsettled or unknown"),
        ("detached", "attached"),
        ("other-branch", "attached"),
        ("elsewhere", "checked out"),
        ("detached-advanced", "attached"),
    ],
)
def test_blocker_removes_nothing_and_reports_reason(fx, run_clean, case, reason):
    options = {}
    if case == "dirty":
        git(fx.env, fx.wt, "config", "status.showUntrackedFiles", "no")
        (fx.wt / "untracked.txt").write_text("x")
    elif case == "locked":
        git(fx.env, fx.primary, "worktree", "lock", str(fx.wt))
    elif case in {"unmerged", "detached-advanced"}:
        git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "never merged")
        if case == "unmerged":
            options["head"] = git(fx.env, fx.wt, "rev-parse", "HEAD").strip()
        else:
            git(fx.env, fx.wt, "switch", "--detach", fx.head)
    elif case == "other-branch":
        git(fx.env, fx.wt, "switch", "-c", "replacement")
    elif case in {"detached", "elsewhere"}:
        git(fx.env, fx.wt, "switch", "--detach")
        if case == "elsewhere":
            git(fx.env, fx.primary, "worktree", "add", str(fx.root / "holder"), "pr-branch")
    else:
        options = make_attempt(fx, case)
    manifest(fx, **options)
    for flags in (("--dry-run",), ()) if case == "elsewhere" else ((),):
        done = run_clean(*flags)
        assert done.returncode != 0 and reason in done.stdout, done.stdout
        assert_intact(fx)


@pytest.mark.parametrize("case", ["missing", "primary", "caller", "relative", "wildcard", "key"])
def test_refused_manifest(fx, run_clean, case):
    options = {
        "primary": {"worktree": str(fx.primary)},
        "caller": {"scratch": [str(fx.other)]},
        "relative": {"worktree": "wt-pr"},
        "wildcard": {"scratch": ["/tmp/scratch-*"]},
        "key": {"unknown_key": 1},
    }
    if case != "missing":
        manifest(fx, **options[case])
    done = run_clean(cwd=fx.other if case == "caller" else fx.primary)
    assert (
        done.returncode == 2 and ("no manifest" if case == "missing" else "refused") in done.stdout
    )
    assert fx.other.is_dir()
    assert_intact(fx)


@pytest.mark.parametrize(
    "case",
    [
        "link",
        "link-parent",
        "git",
        "bystander",
        "case-alias",
        "metadata",
        "bare-metadata",
        "archive",
        "nested",
        "bare",
        "ancestor",
        "independent",
    ],
)
def test_unsafe_scratch_blocks_every_removal(fx, run_clean, case):
    entry = {
        "bystander": fx.other / ".superpowers",
        "case-alias": fx.other / ".superpowers",
        "metadata": fx.primary / ".git",
        "bare-metadata": fx.root / "origin.git/objects/pack",
        "archive": fx.archive.parent,
        "ancestor": fx.root,
    }.get(case, fx.scratch / "deep")
    entry.mkdir(exist_ok=True, parents=True)
    if case in {"link", "link-parent"}:
        link = fx.root / "alias"
        link.symlink_to(fx.scratch)
        entry = link if case == "link" else link / "deep"
    if case in {"nested", "bare", "git", "independent"}:
        repo = entry / "repo" if case in {"nested", "bare"} else entry
        git(fx.env, fx.root, "init", *(["--bare"] if case == "bare" else []), str(repo))
        if case == "independent":
            entry = repo / "docs"
            entry.mkdir()
    if case == "case-alias":
        entry = fx.other.with_name(fx.other.name.upper()) / entry.name
        if not entry.is_dir():
            pytest.skip("requires a case-insensitive filesystem")
    manifest(fx, scratch=[str(entry)])
    done = run_clean()
    assert done.returncode != 0 and ("skipped:" in done.stdout or "refused:" in done.stdout)
    if case == "independent":
        assert f"is inside a Git checkout or metadata at {repo}" in done.stdout
    assert entry.is_dir()
    assert_intact(fx)


def test_existing_archive_is_refused_and_untouched(fx, run_clean):
    manifest(fx)
    fx.archive.mkdir(parents=True)
    keep = fx.archive / "keep.txt"
    keep.write_text("keep")
    done = run_clean()
    assert done.returncode != 0 and "already exists" in done.stdout
    assert list(fx.archive.iterdir()) == [keep] and keep.read_text() == "keep"
    assert_intact(fx, archive=True)


@pytest.mark.parametrize("flag", ["assume-unchanged", "skip-worktree"])
def test_hidden_index_edit_is_refused(fx, run_clean, flag):
    manifest(fx)
    edited = fx.wt / "feature.txt"
    edited.write_text("local edit")
    git(fx.env, fx.wt, "update-index", f"--{flag}", edited.name)
    done = run_clean()
    assert done.returncode == 1 and "index flag" in done.stdout, done.stdout
    assert edited.name in done.stdout
    assert edited.read_text() == "local edit"
    assert_intact(fx)


@pytest.mark.parametrize("kind", ["regular", "bare", "checkout"])
def test_ignored_nested_repository_is_refused(fx, run_clean, kind):
    manifest(fx)
    (fx.primary / ".git/info/exclude").write_text("/private/\n")
    nested = fx.wt / "private"
    if kind == "checkout":
        git(fx.env, fx.root / "origin.git", "worktree", "add", "--detach", str(nested), fx.head)
    else:
        git(fx.env, fx.root, "init", *(["--bare"] if kind == "bare" else []), str(nested))
    done = run_clean()
    assert done.returncode == 1 and "contains a git worktree or repository" in done.stdout
    assert nested.is_dir(), done.stdout
    assert_intact(fx)


@pytest.mark.parametrize("override", ["replace", "grafts", "shallow"])
def test_local_git_history_overrides_cannot_authorize_cleanup(fx, run_clean, override):
    git_dir = fx.primary / ".git"
    head, reason = fx.head, override
    if override == "replace":
        git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "unmerged")
        head = git(fx.env, fx.wt, "rev-parse", "HEAD").strip()
        git(fx.env, fx.primary, "replace", "--graft", "main", "main^1", head)
        reason = "unmerged head"
    else:
        path = "info/grafts" if override == "grafts" else "shallow"
        (git_dir / path).write_text(git(fx.env, fx.primary, "rev-parse", "main^1"))
    manifest(fx, head=head)
    done = run_clean()
    assert done.returncode == 1 and reason in done.stdout, done.stdout
    assert_intact(fx)


def test_pr_manager_uses_uv_for_cleanup():
    text = (REPO / ".agents/skills/pr-manager/SKILL.md").read_text()
    assert "`uv run python tools/pr_cleanup.py --pr <n> --dry-run`" in text
    assert len(text.splitlines()) < 121


@pytest.mark.parametrize("history", ["linear", "stale-tracking", "side-merge", "tag", "fetch-head"])
def test_only_fetched_first_parent_merges_authorize_cleanup(fx, run_clean, monkeypatch, history):
    head = fx.head
    if history == "tag":
        git(fx.env, fx.primary, "tag", "main", "refs/heads/main")
        git(fx.env, fx.primary, "push", "origin", "refs/tags/main")
        git(fx.env, fx.root / "origin.git", "update-ref", "-d", "refs/heads/main")
    elif history == "fetch-head":
        git(fx.env, fx.primary, "push", "origin", "main:refs/heads/side")
        git(fx.env, fx.primary, "push", "origin", "+main^1:refs/heads/main")
        run = cleanup.run

        def other_fetch(tool, args, cwd=None):
            done = run(tool, args, cwd)
            if tool == "git" and args[0] == "fetch":
                git(fx.env, fx.primary, "fetch", "origin", "side")
            return done

        monkeypatch.setattr(cleanup, "run", other_fetch)
    elif history == "stale-tracking":
        git(fx.env, fx.primary, "config", "--unset-all", "remote.origin.fetch")
        git(fx.env, fx.root, "init", "--bare", "-b", "main", "replacement.git")
        replacement = str(fx.root / "replacement.git")
        git(fx.env, fx.primary, "push", replacement, "main^1:refs/heads/main")
        git(fx.env, fx.primary, "remote", "set-url", "origin", replacement)
    else:
        if history == "linear":
            git(fx.env, fx.wt, "merge", "--ff-only", "main")
        git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "later tip")
        head = git(fx.env, fx.wt, "rev-parse", "HEAD").strip()
        if history == "linear":
            git(fx.env, fx.primary, "merge", "--ff-only", "pr-branch")
            git(fx.env, fx.primary, "commit", "--allow-empty", "-m", "linear successor")
        else:
            git(fx.env, fx.other, "merge", "--no-ff", "-m", "side merge", "pr-branch")
            git(fx.env, fx.primary, "merge", "--no-ff", "-m", "merge side", "other-branch")
        git(fx.env, fx.primary, "push", "origin", "main")
    manifest(fx, head=head)
    done = run_clean()
    reason = "fetch origin main" if history == "tag" else "unmerged head"
    assert done.returncode != 0 and reason in done.stdout, done.stdout
    assert_intact(fx)


@pytest.mark.parametrize(
    "scan",
    [
        cleanup.Run(1, "p1\nn/\n", ""),
        cleanup.Run(0, "p1\nn/\n", "lsof: WARNING: partial listing"),
        cleanup.Run(0, "p1\nn/\np2\n", ""),
        cleanup.Run(0, "p1\nnrelative\n", ""),
        cleanup.Run(0, "", ""),
        PermissionError("cwd denied"),
        FileNotFoundError("cwd unavailable"),
    ],
    ids=["exit", "warning", "truncated", "relative", "empty", "denied", "missing"],
)
def test_incomplete_process_scan_refuses_cleanup(fx, run_clean, monkeypatch, scan):
    manifest(fx)
    if isinstance(scan, cleanup.Run):
        monkeypatch.setattr(cleanup.sys, "platform", "darwin")
        run = cleanup.run
        monkeypatch.setattr(
            cleanup,
            "run",
            lambda tool, args, cwd=None: scan if tool == "lsof" else run(tool, args, cwd),
        )
    else:
        monkeypatch.setattr(cleanup.sys, "platform", "linux")
        listdir, readlink = os.listdir, os.readlink

        def unreadable(path):
            if path == "/proc/1/cwd":
                raise scan
            return readlink(path)

        monkeypatch.setattr(os, "listdir", lambda path: ["1"] if path == "/proc" else listdir(path))
        monkeypatch.setattr(cleanup, "proc_exists", lambda pid: pid == "1")
        monkeypatch.setattr(os, "readlink", unreadable)
    done = run_clean(scan=True)
    assert done.returncode != 0 and "working directories unknown" in done.stdout, done.stdout
    assert_intact(fx)


@pytest.mark.skipif(sys.platform not in {"darwin", "linux"}, reason="requires a live cwd scan")
def test_process_inside_worktree_blocks(fx, run_clean, monkeypatch):
    # Keep the macOS subprocess unmocked even when tmp_path is inside the host checkout.
    manifest(fx, scratch=[] if sys.platform == "darwin" else [str(fx.scratch)])
    with subprocess.Popen(["sleep", "30"], cwd=fx.wt) as child:
        try:
            if sys.platform == "linux":
                listdir = os.listdir
                pids = [str(os.getpid()), str(child.pid)]
                monkeypatch.setattr(os, "listdir", lambda p: pids if p == "/proc" else listdir(p))
            done = go(fx) if sys.platform == "darwin" else run_clean(scan=True)
            assert done.returncode != 0 and "working directory inside" in done.stdout, done.stdout
            assert_intact(fx)
        finally:
            child.terminate()
    if sys.platform == "darwin":
        done = go(fx)
        assert done.returncode == 0, done.stdout
        assert not fx.wt.exists() and fx.archive.is_dir() and fx.scratch.is_dir()
        assert not git(fx.env, fx.primary, "branch", "--list", "pr-branch")


@pytest.mark.parametrize("target", ["rewrite", "wt", "scratch", "late.txt", "a.txt", "link"])
def test_changes_during_archive_comparison_block_removal(fx, run_clean, monkeypatch, target):
    manifest(fx)
    src = fx.wt / ".superpowers"
    during_comparison = target in {"rewrite", "wt", "scratch"}
    late = src / ("a.txt" if target == "rewrite" else target)
    if target == "link":
        late.symlink_to("a.txt")
    children, reads, paired = [], 0, False
    listing, linux_cwds = cleanup.listing, cleanup.linux_cwds

    def interleave(root, *args, **kwargs):
        nonlocal reads, paired
        result = listing(root, *args, **kwargs)
        if root == str(src):
            reads += 1
            paired = bool(args)
        # The comparison ends with the staged listing when the source captures metadata.
        if (paired and root != str(src)) or (not paired and reads == 2):
            if target == "rewrite":
                late.write_text("omega")
            else:
                children.append(subprocess.Popen(["sleep", "30"], cwd=getattr(fx, target)))
        return result

    def scan():
        if target == "link":
            late.unlink()
            late.symlink_to("b.txt")
        else:
            late.write_text("omega")
        return cleanup.Procs()

    with monkeypatch.context() as patch:
        method, inject = ("listing", interleave) if during_comparison else ("gather_procs", scan)
        patch.setattr(cleanup, method, inject)
        patch.setattr(cleanup, "linux_cwds", lambda: (linux_cwds()[0], 0))  # CI hides other users'
        try:
            done = run_clean(scan=True)
        finally:
            for child in children:
                child.kill()
    process = target in {"wt", "scratch"}
    reason = "working directory inside" if process else "differs from the source"
    assert done.returncode == 1 and reason in done.stdout, done.stdout
    assert_intact(fx)
    if target == "link":
        assert late.readlink() == Path("b.txt")
    else:
        assert ((src / "a.txt") if process else late).read_text() == (
            "alpha" if process else "omega"
        )
    if during_comparison:
        assert not list(fx.archive.parent.iterdir()) and run_clean().returncode == 0


@pytest.mark.parametrize("checkout_elsewhere", [False, True], ids=["detach", "checkout"])
@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["live", "dry"])
def test_worktree_changes_during_final_status_refuse_cleanup(
    fx, run_clean, monkeypatch, checkout_elsewhere, flags
):
    manifest(fx)
    run = cleanup.run

    def interleave(tool, args, cwd=None):
        result = run(tool, args, cwd)
        if tool == "git" and args[0] == "status":
            git(fx.env, fx.wt, "switch", "--detach")
            git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "detached work")
            if checkout_elsewhere:
                git(fx.env, fx.other, "switch", "pr-branch")
        return result

    monkeypatch.setattr(cleanup, "run", interleave)
    done = run_clean(*flags)
    reason = "checked out at" if checkout_elsewhere else "must be attached"
    assert done.returncode != 0 and reason in done.stdout, done.stdout
    assert "would remove" not in done.stdout
    assert_intact(fx)
    assert git(fx.env, fx.wt, "log", "-1", "--format=%s").strip() == "detached work"
    assert git(fx.env, fx.primary, "rev-parse", "pr-branch").strip() == fx.head


@pytest.mark.parametrize("state", ["full", "partial", "partial-no-archive", "recreated"])
def test_rerun_after_cleanup_refuses_and_preserves_reused_scratch(fx, run_clean, state):
    manifest(fx)
    if state == "recreated":
        shutil.rmtree(fx.wt / ".superpowers")
        dry = run_clean("--dry-run")
        assert dry.returncode == 0 and "would create empty marker" in dry.stdout, dry.stdout
        assert_intact(fx)
    if state in {"full", "recreated"}:
        first = run_clean()
        assert first.returncode == 0, first.stdout
        fx.scratch.mkdir()
    else:
        if state == "partial":
            shutil.copytree(fx.wt / ".superpowers", fx.archive)
        git(fx.env, fx.primary, "worktree", "remove", str(fx.wt))
    if state == "recreated":
        assert "created empty marker" in first.stdout
        git(fx.env, fx.primary, "worktree", "add", "-b", "pr-branch", str(fx.wt), fx.head)
    keep = fx.scratch / "new-session"
    keep.write_text("keep")
    done = run_clean()
    assert keep.read_text() == "keep"
    if state == "recreated":
        assert done.returncode != 0 and "archive folder already exists" in done.stdout, done.stdout
        assert_intact(fx, archive=True)
        assert not list(fx.archive.iterdir())
        return
    assert done.returncode == 2, done.stdout
    assert f"worktree {fx.wt}: absent" in done.stdout
    branch = "absent" if state == "full" else "exists"
    assert f"branch pr-branch: {branch}" in done.stdout
    assert f"scratch {fx.scratch}: exists" in done.stdout


def test_archive_error_preserves_all_removal_targets(fx, run_clean):
    manifest(fx)
    pipe = fx.wt / ".superpowers" / "pipe"
    os.mkfifo(pipe)
    for flags in (("--dry-run",), ()):
        done = run_clean(*flags)
        assert done.returncode != 0 and "special file" in done.stdout, done.stdout
        assert_intact(fx)
    pipe.unlink()
    assert run_clean().returncode == 0


@pytest.mark.parametrize("race", ["commit", "checkout"])
def test_branch_moved_at_delete_keeps_new_tip(fx, run_clean, monkeypatch, race):
    manifest(fx)
    run = cleanup.run

    def interleave(tool, args, cwd=None):
        removing = tool == "git" and args[:2] == ["worktree", "remove"]
        if removing and race == "commit":
            git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "late commit")
        outcome = run(tool, args, cwd)
        if removing and race == "checkout":
            git(fx.env, fx.primary, "worktree", "add", str(fx.wt), "pr-branch")
        return outcome

    monkeypatch.setattr(cleanup, "run", interleave)
    done = run_clean()
    assert done.returncode != 0 and fx.scratch.exists(), done.stdout
    if race == "commit":
        assert "branch pr-branch: failed: exit " in done.stdout
        subject = git(fx.env, fx.primary, "log", "-1", "--format=%s", "pr-branch").strip()
        assert subject == "late commit"
    else:
        assert "checked out" in done.stdout
        assert_intact(fx, archive=True)


def test_source_has_no_force_glob_or_wildcard_deletion():
    source = SCRIPT.read_text()
    for banned in ("--force", "-D", "glob", "fnmatch", "shell=True"):
        assert banned not in source
    for line in source.splitlines():
        if any(word in line for word in ("rmtree", "remove", "unlink", "rmdir")):
            assert "*" not in line


UV_MARKERS = (
    ".venv/uv-cache/sdists-v9/.git",
    ".venv/qa-uv-cache/sdists-v9/.git",
    ".venv/sdists-v9/.git",
)


def empty_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_uv_cache_markers_do_not_block_cleanup(fx, run_clean):
    manifest(fx)
    (fx.primary / ".git/info/exclude").write_text(".venv/\n")
    for name in UV_MARKERS:
        empty_file(fx.wt / name)
    done = run_clean()
    assert done.returncode == 0, done.stdout
    assert not fx.wt.exists()


EMPTY_AT = {
    "upper-case": ".venv/uv-cache/sdists-v9/.GIT",
    "outside-venv": "private/sdists-v9/.git",
    "nested-venv": "sub/.venv/sdists-v9/.git",
    "parent-sdists-v9x": ".venv/sdists-v9x/.git",
    "parent-sdists-v": ".venv/sdists-v/.git",
    "parent-sdists": ".venv/sdists/.git",
    "parent-wheels-v9": ".venv/wheels-v9/.git",
    "parent-not-direct": ".venv/sdists-v9/pkg/.git",
    "parent-prefixed": ".venv/my-sdists-v9/.git",
    "not-ignored": ".venv/sdists-v9/.git",
}


def uv_marker_case(fx: Fx, case: str) -> Path:
    """Build one lookalike of the uv cache marker; return the path left in place."""
    exclude = "other/\n" if case == "not-ignored" else ".venv/\nprivate/\n"
    (fx.primary / ".git/info/exclude").write_text(exclude)
    good = fx.wt / ".venv/uv-cache/sdists-v9"
    marker = good / ".git"
    empty_file(fx.wt / ".venv/sdists-v1/.git")  # a valid marker beside the case
    if case in EMPTY_AT:
        marker = fx.wt / EMPTY_AT[case]
        empty_file(marker)
    elif case == "non-empty":
        marker.parent.mkdir(parents=True)
        marker.write_text("gitdir: elsewhere\n")
    elif case == "directory":
        marker.mkdir(parents=True)
    elif case in {"symlink", "symlink-to-empty"}:
        marker.parent.mkdir(parents=True)
        target = fx.wt / ".venv/empty" if case == "symlink-to-empty" else fx.root / "nowhere"
        if case == "symlink-to-empty":
            empty_file(target)
        marker.symlink_to(target)
    else:
        marker = real_repo_beside_marker(fx, case, good)
    return marker


def real_repo_beside_marker(fx: Fx, case: str, good: Path) -> Path:
    empty_file(good / ".git")
    if case == "real-repo-elsewhere":
        git(fx.env, fx.root, "init", str(fx.wt / ".venv/other/repo"))
        return fx.wt / ".venv/other/repo/.git"
    if case == "real-repo-below":
        git(fx.env, fx.root, "init", str(good / "repo"))
        return good / "repo/.git"
    git(fx.env, fx.root, "init", "--bare", str(good / "repo.git"))
    for name in ("HEAD", "objects", "refs"):
        shutil.move(good / "repo.git" / name, good / name)
    return good / "HEAD"


@pytest.mark.parametrize(
    "case",
    [
        "non-empty",
        "directory",
        "symlink",
        "symlink-to-empty",
        "upper-case",
        "outside-venv",
        "nested-venv",
        "parent-sdists-v9x",
        "parent-sdists-v",
        "parent-sdists",
        "parent-wheels-v9",
        "parent-not-direct",
        "parent-prefixed",
        "not-ignored",
        "real-repo-elsewhere",
        "real-repo-beside",
        "real-repo-below",
    ],
)
def test_lookalike_uv_markers_still_refuse(fx, run_clean, case):
    manifest(fx)
    marker = uv_marker_case(fx, case)
    done = run_clean()
    assert done.returncode == 1, done.stdout
    assert "contains a git worktree or repository" in done.stdout, done.stdout
    assert os.path.lexists(marker)
    assert_intact(fx)


def test_uv_marker_in_scratch_directory_still_refuses(fx, run_clean):
    manifest(fx)
    (fx.primary / ".git/info/exclude").write_text(".venv/\n")
    marker = fx.scratch / ".venv/sdists-v9/.git"
    empty_file(marker)
    done = run_clean()
    assert done.returncode == 1, done.stdout
    assert f"scratch {fx.scratch}: contains a git worktree or repository" in done.stdout
    assert marker.exists()
    assert_intact(fx)


def ignored_venv_dir(fx: Fx) -> Path:
    """A folder inside a repository that ignores .venv/ and holds a valid empty marker."""
    (fx.primary / ".git/info/exclude").write_text(".venv/\n")
    root = fx.primary / "walked"
    empty_file(root / ".venv/sdists-v9/.git")
    return root


def test_uv_marker_is_skipped_only_by_the_worktree_walk(fx):
    root = ignored_venv_dir(fx)
    assert cleanup.nested_repo_reason(str(root), worktree=True) is None
    reason = cleanup.nested_repo_reason(str(root))
    assert reason is not None and "contains a git worktree or repository" in reason


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires os.mkfifo")
def test_uv_marker_fifo_still_refuses(fx, run_clean):
    manifest(fx)
    (fx.primary / ".git/info/exclude").write_text(".venv/\n")
    marker = fx.wt / ".venv/uv-cache/sdists-v9/.git"
    marker.parent.mkdir(parents=True)
    os.mkfifo(marker)
    done = run_clean()
    assert done.returncode == 1 and "contains a git worktree or repository" in done.stdout
    assert marker.exists()
    assert_intact(fx)


@pytest.mark.parametrize(
    "result",
    [cleanup.Run(128, "", "fatal: simulated"), cleanup.Run(None, "", "could not run git: boom")],
    ids=["exit-128", "no-exit-code"],
)
def test_uv_marker_refuses_when_check_ignore_errors(fx, run_clean, monkeypatch, result):
    root = ignored_venv_dir(fx)
    real_run = cleanup.run

    def failing(tool, args, cwd=None):
        return result if "check-ignore" in args else real_run(tool, args, cwd)

    assert cleanup.nested_repo_reason(str(root), worktree=True) is None
    monkeypatch.setattr(cleanup, "run", failing)
    with pytest.raises(cleanup.Refused, match=result.failure()):
        cleanup.nested_repo_reason(str(root), worktree=True)
    manifest(fx)
    marker = fx.wt / ".venv/uv-cache/sdists-v9/.git"
    empty_file(marker)
    done = run_clean()
    assert done.returncode == 1 and result.failure() in done.stdout, done.stdout
    assert "Traceback" not in done.stdout + done.stderr
    assert marker.exists()
    assert_intact(fx)
