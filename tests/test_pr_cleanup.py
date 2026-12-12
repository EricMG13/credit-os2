"""Offline tests for tools/pr_cleanup.py on throwaway repositories under tmp_path."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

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
    done = subprocess.run(
        ["git", *args], cwd=cwd, env=fx_env, capture_output=True, text=True, check=True
    )
    return done.stdout


def build(root: Path) -> Fx:
    root = Path(os.path.realpath(root))
    root.mkdir(parents=True, exist_ok=True)
    cfg = root / "gitconfig"
    cfg.write_text("[user]\n\tname = T\n\temail = t@example.com\n[commit]\n\tgpgsign = false\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=str(cfg), GIT_CONFIG_NOSYSTEM="1")
    git(env, root, "init", "--bare", "-b", "main", "origin.git")
    git(env, root, "clone", "origin.git", "primary")
    primary = root / "primary"
    (primary / ".gitignore").write_text(".superpowers/\n")
    git(env, primary, "add", ".")
    git(env, primary, "commit", "-m", "base")
    git(env, primary, "push", "-u", "origin", "main")
    wt = root / "wt-pr"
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


def tree(path: Path) -> dict[str, int]:
    return {str(p.relative_to(path)): p.stat().st_size for p in path.rglob("*") if p.is_file()}


def hashes(path: Path) -> dict[str, str]:
    return {
        str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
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
    manifest(fx)
    source = tree(fx.wt / ".superpowers")
    assert source
    done = go(fx)
    assert done.returncode == 0, done.stdout + done.stderr
    assert tree(fx.archive) == source
    assert not fx.wt.exists()
    assert str(fx.wt) not in git(fx.env, fx.primary, "worktree", "list", "--porcelain")
    assert git(fx.env, fx.primary, "branch", "--list", "pr-branch") == ""
    assert not fx.scratch.exists()
    for header in ("df -k before:", "df -k after:", "du -sk before:", "du -sk after:"):
        assert header in done.stdout
    assert "Filesystem" in done.stdout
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


def make_active(fx: Fx) -> dict[str, object]:
    ledger = fx.root / "ledger.db"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE attempts (run TEXT, id TEXT, state TEXT)")
        db.execute("INSERT INTO attempts VALUES ('r1', 'a1', 'active')")
    return {"ledger": str(ledger), "attempts": [{"run": "r1", "id": "a1"}]}


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (make_dirty, "uncommitted or untracked"),
        (make_locked, "locked"),
        (make_unmerged, "unmerged head"),
        (make_active, "unsettled or unknown"),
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


def test_settled_attempt_does_not_block(fx: Fx) -> None:
    over = make_active(fx)
    with sqlite3.connect(over["ledger"]) as db:  # type: ignore[call-overload]
        db.execute("UPDATE attempts SET state = 'done'")
    manifest(fx, **over)
    assert go(fx).returncode == 0


def test_bystanders_are_untouched(fx: Fx) -> None:
    manifest(fx)
    before = (hashes(fx.other), hashes(fx.unlisted))
    assert go(fx).returncode == 0
    assert (hashes(fx.other), hashes(fx.unlisted)) == before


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
    assert tree(fx.archive) == {"keep.txt": 4}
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


def test_failing_branch_delete_is_reported_and_not_retried(fx: Fx) -> None:
    git(fx.env, fx.wt, "checkout", "--detach")
    git(fx.env, fx.primary, "worktree", "add", str(fx.root / "wt-holder"), "pr-branch")
    manifest(fx)
    trace = fx.root / "trace.log"
    done = go(fx, env={"GIT_TRACE": str(trace)})
    assert done.returncode == 1
    assert "branch pr-branch: failed: exit" in done.stdout
    assert EARLIER in done.stdout
    assert fx.scratch.is_dir()
    assert trace.read_text().count("git branch -d") == 1


EARLIER = "skipped: an earlier step did not succeed"
