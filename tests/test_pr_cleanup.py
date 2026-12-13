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
    for cwd, *args in (
        (primary, "add", "."),
        (primary, "commit", "-m", "base"),
        (primary, "push", "-u", "origin", "main"),
        (primary, "worktree", "add", "-b", "pr-branch", str(wt)),
    ):
        git(env, cwd, *args)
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


# Non-root Linux cannot read root's /proc/<pid>/cwd, so the script's scan would (rightly) refuse
# every cleanup. Run it with /proc listings limited to this uid's processes: the children the
# tests spawn are still scanned; other users' processes are not. Not applied to the refusal test,
# which calls the script in-process.
OWN_PROC_SHIM = """
import os, runpy, sys
_listdir, _uid = os.listdir, os.getuid()
def _own(path="."):
    names = _listdir(path)
    if os.fspath(path) != "/proc":
        return names
    own = []
    for name in names:
        if name.isdigit():
            try:
                if os.stat("/proc/" + name).st_uid != _uid:
                    continue
            except FileNotFoundError:
                continue
        own.append(name)
    return own
os.listdir = _own
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def script_command() -> list[str]:
    if sys.platform.startswith("linux"):
        return [sys.executable, "-c", OWN_PROC_SHIM, str(SCRIPT)]
    return [sys.executable, str(SCRIPT)]


def go(
    fx: Fx, *extra: str, cwd: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*script_command(), "--pr", str(PR), *extra],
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


def test_clean_merged_worktree_is_archived_and_removed(fx: Fx) -> None:
    manifest(fx, **make_attempt(fx, "settled"))
    source = tree(fx.wt / ".superpowers")
    assert source
    done = go(fx)
    assert done.returncode == 0, done.stdout + done.stderr
    assert tree(fx.archive) == source
    assert not fx.wt.exists()
    assert str(fx.wt) not in git(fx.env, fx.primary, "worktree", "list", "--porcelain")
    assert git(fx.env, fx.primary, "branch", "--list", "pr-branch") == ""
    assert not fx.scratch.exists()
    for header in SECTIONS[:2] + SECTIONS[-2:] + ("Filesystem",):
        assert header in done.stdout
    assert f"{fx.wt}: removed" in done.stdout
    assert "absent" in done.stdout


def make_dirty(fx: Fx) -> dict[str, object]:
    (fx.wt / "untracked.txt").write_text("x")
    return {}


def make_locked(fx: Fx) -> dict[str, object]:
    git(fx.env, fx.primary, "worktree", "lock", str(fx.wt))
    return {}


def make_unmerged(fx: Fx) -> dict[str, object]:
    git(fx.env, fx.wt, "commit", "--allow-empty", "-m", "never merged")
    return {"head": git(fx.env, fx.wt, "rev-parse", "HEAD").strip()}


def make_attempt(fx: Fx, state: str | None = "active") -> dict[str, object]:
    ledger = fx.root / "ledger.db"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE attempts (run TEXT, id TEXT, state TEXT)")
        db.execute("INSERT INTO attempts VALUES ('r1', 'a1', ?)", (state,))
    return {"ledger": str(ledger), "attempts": [{"run": "r1", "id": "a1"}]}


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (make_dirty, "uncommitted or untracked"),
        (make_locked, "locked"),
        (make_unmerged, "unmerged head"),
        (make_attempt, "unsettled or unknown"),
    ],
)
def test_blocker_removes_nothing_and_reports_reason(fx: Fx, setup, reason: str) -> None:  # type: ignore[no-untyped-def]
    manifest(fx, **setup(fx))
    done = go(fx)
    assert done.returncode != 0
    assert reason in done.stdout
    assert "archive: not attempted" in done.stdout
    assert_intact(fx)


def test_process_inside_worktree_blocks(fx: Fx) -> None:
    manifest(fx)
    child = subprocess.Popen(["sleep", "60"], cwd=fx.wt)
    try:
        done = go(fx)
    finally:
        child.kill()
        child.wait()
    assert done.returncode != 0
    assert "working directory inside" in done.stdout
    assert_intact(fx)


def test_no_manifest_removes_nothing(fx: Fx) -> None:
    done = go(fx)
    assert done.returncode != 0
    assert "no manifest" in done.stdout
    assert_intact(fx)


def test_bystanders_are_untouched(fx: Fx) -> None:
    manifest(fx)
    before = (tree(fx.other), tree(fx.unlisted))
    assert go(fx).returncode == 0
    assert (tree(fx.other), tree(fx.unlisted)) == before


def test_primary_checkout_as_worktree_is_refused(fx: Fx) -> None:
    manifest(fx, worktree=str(fx.primary))
    done = go(fx)
    assert done.returncode == 2
    assert "refused" in done.stdout
    assert_intact(fx)


def test_callers_checkout_as_scratch_is_refused(fx: Fx) -> None:
    caller = fx.root / "wt-caller"
    git(fx.env, fx.primary, "worktree", "add", "-b", "caller-branch", str(caller))
    manifest(fx, scratch=[str(fx.scratch), str(caller)])
    done = go(fx, cwd=caller)
    assert done.returncode == 2
    assert "refused" in done.stdout
    assert caller.is_dir()
    assert_intact(fx)


def test_existing_archive_is_refused_and_untouched(fx: Fx) -> None:
    manifest(fx)
    fx.archive.mkdir(parents=True)
    (fx.archive / "keep.txt").write_text("keep")
    done = go(fx)
    assert done.returncode != 0
    assert "already exists" in done.stdout
    assert list(tree(fx.archive)) == ["keep.txt"]
    assert (fx.archive / "keep.txt").read_text() == "keep"
    assert_intact(fx, archive=True)


def shape(text: str) -> list[str]:
    keys = []
    for line in text.splitlines():
        keys += [k for k in SECTIONS if line.lstrip().startswith(k)][:1]
    return keys


def test_dry_run_changes_nothing_and_matches_real_shape(tmp_path: Path) -> None:
    dry, real = build(tmp_path / "dry"), build(tmp_path / "real")
    manifest(dry)
    manifest(real)
    dry_done = go(dry, "--dry-run")
    real_done = go(real)
    assert dry_done.returncode == 0, dry_done.stdout
    assert real_done.returncode == 0
    assert "would remove" in dry_done.stdout
    assert_intact(dry)
    assert shape(dry_done.stdout) == shape(real_done.stdout)
    assert shape(real_done.stdout).count("scratch ") == 1


def test_source_has_no_force_glob_or_wildcard_deletion() -> None:
    source = SCRIPT.read_text()
    for banned in ("--force", "-D", "glob", "fnmatch", "shell=True"):
        assert banned not in source
    for line in source.splitlines():
        if any(word in line for word in ("rmtree", "remove", "unlink", "rmdir")):
            assert "*" not in line


@pytest.mark.parametrize(
    "over",
    [
        {"worktree": "wt-pr"},
        {"scratch": ["/tmp/scratch-*"]},
        {"unknown_key": 1},
    ],
    ids=["relative", "wildcard", "unknown-key"],
)
def test_bad_manifest_is_refused(fx: Fx, over: dict[str, object]) -> None:
    manifest(fx, **over)
    done = go(fx)
    assert done.returncode == 2
    assert "refused" in done.stdout
    assert_intact(fx)


@pytest.mark.parametrize(("kind", "reason"), [("link", "symbolic link"), ("git", "git worktree")])
def test_symlink_or_git_scratch_is_skipped(fx: Fx, kind: str, reason: str) -> None:
    target = fx.root / "target"
    (target / ".git").mkdir(parents=True)
    (target / ".git" / "config").write_text("data")
    entry = fx.root / "scratch-link"
    if kind == "link":
        entry.symlink_to(target)
    else:
        entry = target
    manifest(fx, scratch=[str(entry)])
    done = go(fx)
    assert done.returncode == 1
    assert reason in done.stdout
    assert entry.exists()
    assert (target / ".git" / "config").read_text() == "data"
    assert_intact(fx)


def test_branch_checked_out_elsewhere_blocks_dry_and_live_cleanup(fx: Fx) -> None:
    git(fx.env, fx.wt, "checkout", "--detach")
    git(fx.env, fx.primary, "worktree", "add", str(fx.root / "wt-holder"), "pr-branch")
    manifest(fx)
    trace = fx.root / "trace.log"
    for flags in (("--dry-run",), ()):
        done = go(fx, *flags, env={"GIT_TRACE": str(trace)})
        assert done.returncode != 0 and "checked out" in done.stdout
        assert_intact(fx)
    assert "update-ref -d" not in trace.read_text()


def test_detached_worktree_with_unmerged_branch_is_refused(fx: Fx) -> None:
    tip = make_unmerged(fx)["head"]
    git(fx.env, fx.wt, "push", "-u", "origin", "pr-branch")
    git(fx.env, fx.wt, "switch", "--detach", fx.head)
    manifest(fx)
    done = go(fx)
    assert done.returncode != 0 and "branch" in done.stdout
    assert_intact(fx)
    assert git(fx.env, fx.primary, "rev-parse", "pr-branch").strip() == tip


def test_stale_caller_without_upstream_can_remove_branch(fx: Fx) -> None:
    git(fx.env, fx.primary, "switch", "--detach", "main^1")
    manifest(fx)
    assert go(fx, "--dry-run").returncode == 0
    done = go(fx)
    assert done.returncode == 0, done.stdout
    assert not any(path.exists() for path in (fx.wt, fx.scratch))
    assert not git(fx.env, fx.primary, "branch", "--list", "pr-branch")


@pytest.mark.parametrize(
    "kind",
    [
        "bystander",
        "metadata",
        "bare-metadata",
        "archive",
        "nested",
        "bare",
        "symlink-parent",
        "ancestor",
    ],
)
def test_protected_scratch_blocks_every_removal(fx: Fx, kind: str) -> None:
    entry = fx.scratch / "deep"
    if kind in {"bystander", "metadata", "bare-metadata", "archive"}:
        entry = {
            "bystander": fx.other / ".superpowers",
            "metadata": fx.primary / ".git",
            "bare-metadata": fx.root / "origin.git" / "objects" / "pack",
            "archive": fx.archive.parent,
        }[kind]
        entry.mkdir(exist_ok=True, parents=True)
    elif kind == "symlink-parent":
        link = fx.root / "alias"
        link.symlink_to(fx.scratch)
        entry = link / "deep"
    elif kind == "ancestor":
        entry = fx.root
    else:
        git(
            fx.env, fx.scratch, "init", *(["--bare"] if kind == "bare" else []), str(entry / "repo")
        )
    manifest(fx, scratch=[str(entry)])
    done = go(fx)
    assert done.returncode != 0, done.stdout
    assert entry.exists()
    assert_intact(fx)


def test_untracked_files_are_checked_despite_git_config(fx: Fx) -> None:
    git(fx.env, fx.wt, "config", "status.showUntrackedFiles", "no")
    manifest(fx, **make_dirty(fx))
    done = go(fx)
    assert "uncommitted or untracked" in done.stdout
    assert_intact(fx)


def test_scratch_case_alias_of_bystander_is_refused(fx: Fx) -> None:
    records = fx.other / ".superpowers"
    records.mkdir()
    alias = fx.other.with_name(fx.other.name.upper()) / records.name
    if not alias.is_dir():
        pytest.skip("requires a case-insensitive filesystem")
    manifest(fx, scratch=[str(alias)])
    done = go(fx)
    assert done.returncode != 0 and records.exists()
    assert_intact(fx)


@pytest.mark.parametrize("history", ["linear", "stale-tracking", "side-merge"])
def test_only_fetched_first_parent_merges_authorize_cleanup(fx: Fx, history: str) -> None:
    head = fx.head
    if history == "stale-tracking":
        git(fx.env, fx.primary, "config", "--unset-all", "remote.origin.fetch")
        git(fx.env, fx.root, "init", "--bare", "-b", "main", "replacement.git")
        git(fx.env, fx.primary, "push", str(fx.root / "replacement.git"), "main^1:refs/heads/main")
        git(fx.env, fx.primary, "remote", "set-url", "origin", str(fx.root / "replacement.git"))
    else:
        if history == "linear":
            git(fx.env, fx.wt, "merge", "--ff-only", "main")
        make_unmerged(fx)
        head = git(fx.env, fx.wt, "rev-parse", "HEAD").strip()
        if history == "linear":
            git(fx.env, fx.primary, "merge", "--ff-only", "pr-branch")
            git(fx.env, fx.primary, "commit", "--allow-empty", "-m", "linear successor")
        else:
            git(fx.env, fx.other, "merge", "--no-ff", "-m", "side merge", "pr-branch")
            git(fx.env, fx.primary, "merge", "--no-ff", "-m", "merge side", "other-branch")
        git(fx.env, fx.primary, "push", "origin", "main")
    manifest(fx, head=head)
    done = go(fx)
    assert done.returncode != 0 and "unmerged head" in done.stdout
    assert_intact(fx)


@pytest.mark.parametrize("state", [None, "unknown"])
def test_unknown_ledger_states_refuse_cleanup(fx: Fx, state: str | None) -> None:
    manifest(fx, **make_attempt(fx, state))
    done = go(fx)
    assert done.returncode != 0 and "unsettled or unknown" in done.stdout
    assert_intact(fx)


@pytest.fixture
def local(fx: Fx, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(fx.primary)
    for name, value in fx.env.items():
        if name.startswith("GIT_"):
            monkeypatch.setenv(name, value)


@pytest.mark.parametrize("platform", ["darwin", "linux", "linux-missing"])
def test_incomplete_process_scan_refuses_cleanup(
    fx: Fx, local: None, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    manifest(fx)
    monkeypatch.setattr(cleanup.sys, "platform", platform.split("-")[0])
    if platform == "darwin":
        run = cleanup.run

        def partial(tool, args, cwd=None):  # type: ignore[no-untyped-def]
            return cleanup.Run(1, "p1\nn/\n", "") if tool == "lsof" else run(tool, args, cwd)

        monkeypatch.setattr(cleanup, "run", partial)
    else:
        listdir, readlink = os.listdir, os.readlink

        def unreadable(path):  # type: ignore[no-untyped-def]
            if path == "/proc/1/cwd":
                if platform == "linux-missing":
                    raise FileNotFoundError("cwd unavailable")
                raise PermissionError("cwd denied")
            return readlink(path)

        monkeypatch.setattr(os, "listdir", lambda path: ["1"] if path == "/proc" else listdir(path))
        monkeypatch.setattr(cleanup, "proc_exists", lambda pid: pid == "1", raising=False)
        monkeypatch.setattr(os, "readlink", unreadable)
    assert cleanup.execute(PR, None, False) != 0
    assert_intact(fx)


@pytest.mark.parametrize("target", ["wt", "scratch"])
def test_process_entering_during_archive_blocks_removal(
    fx: Fx, local: None, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    manifest(fx)
    archive = cleanup.archive
    child = None

    def enter(*args):  # type: ignore[no-untyped-def]
        nonlocal child
        result = archive(*args)
        child = subprocess.Popen(["sleep", "30"], cwd=getattr(fx, target))
        return result

    monkeypatch.setattr(cleanup, "archive", enter)
    try:
        assert cleanup.execute(PR, None, False) != 0
        assert getattr(fx, target).exists()
    finally:
        if child is not None:
            child.terminate()
            child.wait(timeout=5)


def test_rerun_with_archived_removed_worktree_keeps_going(fx: Fx) -> None:
    manifest(fx)
    source = tree(fx.wt / ".superpowers")
    shutil.copytree(fx.wt / ".superpowers", fx.archive)
    git(fx.env, fx.primary, "worktree", "remove", str(fx.wt))
    done = go(fx)
    assert done.returncode == 0, done.stdout
    assert tree(fx.archive) == source
    assert not fx.scratch.exists()
    assert not git(fx.env, fx.primary, "branch", "--list", "pr-branch")


def test_archive_error_preserves_all_removal_targets(fx: Fx) -> None:
    manifest(fx)
    os.mkfifo(fx.wt / ".superpowers" / "pipe")
    done = go(fx)
    assert done.returncode != 0 and "archive: refused: copy failed" in done.stdout
    assert_intact(fx, archive=True)


def test_branch_moved_at_delete_keeps_new_tip(
    fx: Fx, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest(fx)
    tip = git(fx.env, fx.primary, "rev-parse", "main").strip()
    run = cleanup.run

    def race(tool, args, cwd=None):  # type: ignore[no-untyped-def]
        if tool == "git" and args[:2] in (["branch", "-d"], ["update-ref", "-d"]):
            git(fx.env, fx.primary, "update-ref", "refs/heads/pr-branch", tip)
        return run(tool, args, cwd)

    monkeypatch.setattr(cleanup, "run", race)
    assert cleanup.execute(PR, None, False) != 0
    assert git(fx.env, fx.primary, "rev-parse", "pr-branch").strip() == tip
    assert fx.scratch.exists()


def test_branch_checked_out_again_after_worktree_removal_is_kept(
    fx: Fx, local: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest(fx)
    git_step = cleanup.git_step

    def reopen(args: list[str], caller: str, dry: bool) -> str:
        outcome = git_step(args, caller, dry)
        if args[:2] == ["worktree", "remove"]:
            git(fx.env, fx.primary, "worktree", "add", str(fx.wt), "pr-branch")
        return outcome

    monkeypatch.setattr(cleanup, "git_step", reopen)
    assert cleanup.execute(PR, None, False) != 0
    assert_intact(fx, archive=True)
