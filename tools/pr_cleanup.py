"""Clean up one merged PR (D628): archive its .superpowers/, then remove what the manifest lists.

Usage: tools/pr_cleanup.py --pr N [--manifest PATH] [--dry-run]

The manifest (default <primary checkout>/.superpowers/pr-cleanup/N.json) names the worktree, the
local branch and the scratch directories by exact absolute path. Nothing is derived or expanded.
When any precondition is in doubt the path is skipped and the reason reported; nothing is retried
and nothing is forced. Exit codes: 0 all listed paths gone (dry run: would go), 1 a path was
skipped or failed, 2 no manifest, a refused manifest, or not a git checkout.
An incomplete process scan blocks cleanup.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

KEYS = frozenset({"pr", "head", "worktree", "branch", "scratch", "ledger", "attempts"})
WILDCARDS = "*?["
DROPPED_ENV = frozenset(
    {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"}
)
HEX = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
GONE = frozenset({"removed", "would remove", "already absent"})
EARLIER = "skipped: an earlier step did not succeed"
real = os.path.realpath


class Refused(Exception):
    """The manifest or its paths cannot be trusted."""


class NoManifest(Exception):
    """The manifest file does not exist."""


class Unknown(Exception):
    """An answer a precondition needs could not be read."""


@dataclass(frozen=True)
class Run:
    code: int | None  # None: could not run
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0

    def failure(self) -> str:
        return f"exit {self.code}" if self.code is not None else self.err


def run(tool: str, args: Sequence[str], cwd: str | None = None) -> Run:
    exe = shutil.which(tool)
    if exe is None:
        return Run(None, "", f"{tool} is not available")
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV}
    try:
        done = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=300,
            check=False,
            cwd=cwd,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return Run(None, "", f"could not run {tool}: {exc}")
    return Run(done.returncode, done.stdout, done.stderr)


def contains(outer: str, inner: str) -> bool:
    prefix = outer.rstrip(os.sep) + os.sep
    if inner == outer or inner.startswith(prefix):
        return True
    # A spelling alias on a case-insensitive volume may survive realpath().
    folded_outer = unicodedata.normalize("NFD", prefix).casefold()
    folded_inner = unicodedata.normalize("NFD", inner.rstrip(os.sep) + os.sep).casefold()
    if not folded_inner.startswith(folded_outer):
        return False
    ancestor = Path(*Path(inner).parts[: len(Path(outer).parts)])
    try:
        return os.path.samefile(outer, ancestor)
    except FileNotFoundError:
        return False


@dataclass(frozen=True)
class Manifest:
    pr: int
    head: str
    worktree: str
    branch: str
    scratch: tuple[str, ...]
    ledger: str | None
    attempts: tuple[tuple[str, str], ...]


def check_path(label: str, value: object) -> str:
    if not isinstance(value, str) or not value:
        raise Refused(f"{label} is not a non-empty string")
    if not os.path.isabs(value):
        raise Refused(f"{label} is not an absolute path: {value!r}")
    if "\0" in value or any(c in value for c in WILDCARDS):
        raise Refused(f"{label} contains a NUL or wildcard character: {value!r}")
    if {".", ".."} & set(value.split(os.sep)):
        raise Refused(f"{label} has a . or .. component: {value!r}")
    return value


def check_branch(value: object) -> str:
    if not isinstance(value, str) or not value or value.startswith(("-", "@")) or "\0" in value:
        raise Refused(f"branch is not a usable branch name: {value!r}")
    verdict = run("git", ["check-ref-format", "--branch", value])
    if not verdict.ok:
        raise Refused(f"branch is not a valid branch name ({verdict.failure()}): {value!r}")
    return value


def check_attempts(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        raise Refused("attempts is not a list")
    pairs = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"run", "id"}:
            raise Refused("each attempt must be an object with exactly run and id")
        if not all(isinstance(v, str) for v in item.values()):
            raise Refused("attempt run and id must be strings")
        pairs.append((item["run"], item["id"]))
    return tuple(pairs)


def parse_manifest(text: str, pr: int) -> Manifest:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise Refused(f"invalid JSON: {exc}") from exc
    if not isinstance(data, dict) or set(data) != KEYS:
        raise Refused("keys must be exactly " + ", ".join(sorted(KEYS)))
    number = data["pr"]
    if isinstance(number, bool) or not isinstance(number, int) or number != pr:
        raise Refused(f"pr must be the integer {pr}")
    head = data["head"]
    if not isinstance(head, str) or not HEX.fullmatch(head):
        raise Refused("head must be 40 or 64 lowercase hex digits")
    if not isinstance(data["scratch"], list):
        raise Refused("scratch is not a list")
    paths = tuple(check_path("scratch entry", s) for s in data["scratch"])
    if len(set(paths)) != len(paths):
        raise Refused("scratch has duplicate entries")
    ledger = None if data["ledger"] is None else check_path("ledger", data["ledger"])
    return Manifest(
        pr=pr,
        head=head,
        worktree=check_path("worktree", data["worktree"]),
        branch=check_branch(data["branch"]),
        scratch=paths,
        ledger=ledger,
        attempts=check_attempts(data["attempts"]),
    )


def load_manifest(path: str, pr: int) -> Manifest:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise NoManifest(path) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"cannot read the manifest: {exc}") from exc
    return parse_manifest(text, pr)


@dataclass(frozen=True)
class Tree:
    path: str
    head: str
    branch: str | None
    locked: bool


def parse_trees(text: str) -> list[Tree]:
    trees = []
    delimiter = "\0" if "\0" in text else "\n"
    for block in text.split(delimiter * 2):
        fields: dict[str, str] = {}
        for line in block.split(delimiter):
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" in fields:
            branch = fields["branch"].removeprefix("refs/heads/") if "branch" in fields else None
            trees.append(
                Tree(fields["worktree"], fields.get("HEAD", ""), branch, "locked" in fields)
            )
    return trees


def discover() -> tuple[str, list[Tree]]:
    top = run("git", ["rev-parse", "--show-toplevel"])
    if not top.ok:
        raise Refused(f"not run from a checkout of a git repository ({top.failure()})")
    caller = real(top.out.rstrip("\n"))
    return caller, registered_trees(caller)


def registered_trees(caller: str) -> list[Tree]:
    listing = run("git", ["worktree", "list", "--porcelain", "-z"], cwd=caller)
    if not listing.ok:
        raise Refused(f"git worktree list failed: {listing.failure()}")
    trees = parse_trees(listing.out)
    if not trees:
        raise Refused("git lists no worktree")
    return trees


def check_relations(m: Manifest, caller: str, trees: list[Tree]) -> None:
    own = real(m.worktree)
    registered = [real(t.path) for t in trees]
    dest = archive_path(m, registered[0])
    if own != m.worktree:
        raise Refused(f"worktree path is not canonical: {m.worktree}")
    if own not in registered and not resumable(own, dest):
        raise Refused(f"worktree is not registered with this repository: {m.worktree}")
    for checkout in (registered[0], caller, *(p for p in registered if p != own)):
        if contains(own, checkout):
            raise Refused(f"{own} is, or contains, the checkout {checkout}")
    check_scratch_relations(m, caller, trees)


def check_scratch_relations(m: Manifest, caller: str, trees: list[Tree]) -> None:
    registered = [real(t.path) for t in trees]
    dest = archive_path(m, registered[0])
    guarded = [m.worktree, caller, dest, *registered, *git_dirs(caller)]
    for i, scratch in enumerate(m.scratch):
        for other in (*guarded, *m.scratch[:i]):
            if overlaps(scratch, other):
                raise Refused(f"scratch path {scratch} overlaps protected path {other}")


def git_dirs(caller: str) -> list[str]:
    dirs = run(
        "git", ["rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir"], caller
    )
    paths = dirs.out.splitlines()
    if not dirs.ok or len(paths) != 2 or not all(os.path.isabs(path) for path in paths):
        raise Refused("could not locate the Git directory and common directory")
    return [real(path) for path in paths]


def overlaps(left: str, right: str) -> bool:
    return contains(left, right) or contains(right, left)


@dataclass(frozen=True)
class Procs:
    cwds: tuple[str, ...] = ()
    skipped: int = 0
    unknown: str = ""

    def blocked(self, path: str) -> str | None:
        if self.unknown:
            return f"process working directories unknown: {self.unknown}"
        if self.skipped:
            return f"process working directories unknown: {self.skipped} unreadable"
        if any(contains(real(path), cwd) for cwd in self.cwds):
            return f"a process has its working directory inside {path}"
        return None


def proc_exists(pid: str) -> bool:
    try:
        os.stat(f"/proc/{pid}")
    except (FileNotFoundError, ProcessLookupError):
        return False
    return True


def linux_cwds() -> tuple[list[str], int]:
    cwds, skipped = [], 0
    for pid in os.listdir("/proc"):
        try:
            if pid.isdigit():
                cwds.append(real(os.readlink(f"/proc/{pid}/cwd")))
        except (FileNotFoundError, ProcessLookupError):
            skipped += proc_exists(pid)
        except PermissionError:
            skipped += 1
    return cwds, skipped


def macos_cwds() -> list[str]:
    listing = run("lsof", ["-a", "-d", "cwd", "-F", "pn"])
    if not listing.ok:
        raise Unknown(f"lsof {listing.failure()}")
    return [real(line[1:]) for line in listing.out.splitlines() if line.startswith("n")]


def gather_procs() -> Procs:
    try:
        if sys.platform == "darwin":
            return Procs(cwds=tuple(macos_cwds()))
        if sys.platform.startswith("linux"):
            cwds, skipped = linux_cwds()
            return Procs(cwds=tuple(cwds), skipped=skipped)
        return Procs(unknown=f"unsupported platform {sys.platform}")
    except (OSError, Unknown) as exc:
        return Procs(unknown=str(exc))


def merged_reasons(m: Manifest, caller: str) -> list[str]:
    fetch = run("git", ["fetch", "origin", "main"], cwd=caller)
    if not fetch.ok:
        return [f"git fetch origin main failed: {fetch.failure()}"]
    fetched = run("git", ["rev-parse", "--verify", "FETCH_HEAD^{commit}"], cwd=caller)
    if not fetched.ok or not HEX.fullmatch(fetched.out.strip()):
        return [f"cannot resolve fetched main: {fetched.failure()}"]
    log = run(
        "git",
        ["rev-list", "--first-parent", "--merges", "--parents", fetched.out.strip(), "--"],
        cwd=caller,
    )
    if not log.ok:
        return [f"git rev-list failed: {log.failure()}"]
    if any(m.head in line.split()[2:] for line in log.out.splitlines()):
        return []
    return ["unmerged head: fetched main has no first-parent merge with head as a side parent"]


def head_reasons(m: Manifest, caller: str, tree: Tree) -> list[str]:
    reasons = []
    if tree.branch is not None and tree.branch != m.branch:
        reasons.append(f"worktree is on branch {tree.branch}, not {m.branch}")
    if tree.head != m.head:
        mb = run("git", ["merge-base", "--is-ancestor", tree.head, m.head], cwd=caller)
        if mb.code == 1:
            reasons.append("worktree has commits not in the merged head")
        elif not mb.ok:
            reasons.append(f"git merge-base failed: {mb.failure()}")
    return reasons


def attempt_reasons(m: Manifest) -> list[str]:
    if not m.attempts:
        return []
    if m.ledger is None:
        return ["attempts are listed but no ledger: unsettled or unknown"]
    reasons = []
    try:
        with contextlib.closing(
            sqlite3.connect(Path(m.ledger).as_uri() + "?mode=ro", uri=True)
        ) as db:
            for run_id, attempt in m.attempts:
                row = db.execute(
                    "SELECT state FROM attempts WHERE run=? AND id=?", (run_id, attempt)
                ).fetchone()
                if row is None or row[0] not in ("settled", "accepted"):
                    reasons.append(f"attempt {run_id}/{attempt} is unsettled or unknown")
    except sqlite3.Error as exc:
        reasons.append(f"ledger cannot be read, attempts unsettled or unknown: {exc}")
    return reasons


def worktree_reasons(m: Manifest, caller: str, tree: Tree, procs: Procs | None = None) -> list[str]:
    reasons: list[str] = []
    status = run(
        "git",
        ["status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"],
        cwd=m.worktree,
    )
    if not status.ok:
        reasons.append(f"git status failed: {status.failure()}")
    elif status.out.strip():
        reasons.append("worktree has uncommitted or untracked files")
    if tree.locked:
        reasons.append("worktree is locked")
    reasons += head_reasons(m, caller, tree)
    if (busy := (procs or gather_procs()).blocked(m.worktree)) is not None:
        reasons.append(busy)
    return reasons


def listing(root: str) -> dict[str, int | None]:
    entries: dict[str, int | None] = {}
    for here, dirs, files in os.walk(root, onerror=scan_error):
        for name in dirs + files:
            full = os.path.join(here, name)
            info = os.lstat(full)
            entries[os.path.relpath(full, root)] = (
                None if stat.S_ISDIR(info.st_mode) else info.st_size
            )
    return entries


def archive_stop(src: str, dest: str) -> str | None:
    if os.path.lexists(dest):
        return f"archive folder already exists: {dest}"
    if real(dest) != dest:
        return "archive path has a symbolic link component"
    if os.path.islink(src):
        return ".superpowers is a symbolic link"
    if os.path.lexists(src) and not os.path.isdir(src):
        return ".superpowers is not a directory"
    return None


def archive_path(m: Manifest, primary: str) -> str:
    return os.path.join(primary, ".superpowers", "archive", f"pr-{m.pr}-{m.head[:12]}")


def resumable(worktree: str, dest: str) -> bool:
    return not os.path.lexists(worktree) and real(dest) == dest and os.path.isdir(dest)


def archive(m: Manifest, primary: str, dry: bool) -> tuple[str, str | None]:
    src = os.path.join(m.worktree, ".superpowers")
    dest = archive_path(m, primary)
    why = archive_stop(src, dest)
    try:
        if why is None:
            if not os.path.lexists(src):
                return "archive: nothing to archive", None
            before = listing(src)
            count = sum(1 for size in before.values() if size is not None)
            if dry:
                return f"archive: would copy {count} files to {dest}", None
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dest, symlinks=True)
            if listing(dest) != before:
                why = "the copy differs from the source in file list or sizes"
    except OSError as exc:  # Includes shutil.Error from copytree.
        why = f"copy failed: {exc}"
    if why is not None:
        return f"archive: refused: {why}", why
    return f"archive: copied {count} files to {dest}, verified", None


def git_step(args: list[str], caller: str, dry: bool) -> str:
    if dry:
        return "would remove"
    done = run("git", args, cwd=caller)
    return "removed" if done.ok else f"failed: {done.failure()}"


def scan_error(exc: OSError) -> None:
    raise exc


def has_git_metadata(path: Path) -> bool:
    if not (path / "HEAD").is_file():
        return False
    return (path / "commondir").is_file() or (
        (path / "objects").is_dir() and ((path / "refs").is_dir() or (path / "reftable").is_dir())
    )


def scratch_metadata_reason(path: str) -> str | None:
    for parent in Path(path).parents:
        if parent.name.casefold() == ".git" or has_git_metadata(parent):
            return f"is inside Git metadata at {parent}"
    for here, dirs, files in os.walk(path, onerror=scan_error):
        names = {name.casefold() for name in dirs + files}
        if ".git" in names or ("head" in names and has_git_metadata(Path(here))):
            return "contains a git worktree or repository, left untouched"
    return None


def scratch_skip(path: str, resume: bool) -> str | None:
    if real(path) != path:
        return "symbolic link or non-canonical path, left untouched"
    if resume and not os.path.lexists(path):
        return None
    if not os.path.isdir(path):
        return "not a directory"
    try:
        return scratch_metadata_reason(path)
    except OSError as exc:
        return f"cannot inspect scratch: {exc}"


def scratch_step(m: Manifest, path: str, caller: str, resume: bool, dry: bool) -> str:
    check_scratch_relations(m, caller, registered_trees(caller))
    if (why := scratch_skip(path, resume) or gather_procs().blocked(path)) is not None:
        return f"skipped: {why}"
    if resume and not os.path.lexists(path):
        return "already absent"
    if dry:
        return "would remove"
    try:
        shutil.rmtree(path)
    except OSError as exc:
        return f"failed: {exc}"
    return "removed"


def branch_tip(
    m: Manifest, caller: str, trees: list[Tree], resume: bool, *, allow_target: bool = True
) -> str | None:
    for tree in trees:
        if tree.branch == m.branch and (not allow_target or real(tree.path) != m.worktree):
            raise Refused(f"branch {m.branch} is checked out at {tree.path}")
    ref = f"refs/heads/{m.branch}"
    resolved = run("git", ["rev-parse", "--verify", "--quiet", ref], cwd=caller)
    tip = resolved.out.strip()
    if (
        resume
        and not resolved.ok
        and run("git", ["show-ref", "--exists", ref], cwd=caller).code == 2
    ):
        return None
    if not resolved.ok or not HEX.fullmatch(tip):
        raise Refused(f"cannot resolve branch {m.branch}: {resolved.failure()}")
    result = run("git", ["merge-base", "--is-ancestor", tip, m.head], cwd=caller)
    if not result.ok:
        raise Refused(f"branch {m.branch} is not contained in the merged head ({result.failure()})")
    return tip


def worktree_step(m: Manifest, caller: str, dry: bool, resume: bool) -> str:
    trees = registered_trees(caller)
    check_relations(m, caller, trees)
    tree = next((t for t in trees if real(t.path) == m.worktree), None)
    if resume:
        return "already absent" if tree is None else "skipped: worktree is registered again"
    if tree is None:
        return "skipped: worktree disappeared"
    branch_tip(m, caller, trees, False)
    if reasons := worktree_reasons(m, caller, tree):
        return f"skipped: {'; '.join(reasons)}"
    return git_step(["worktree", "remove", "--", m.worktree], caller, dry)


def branch_step(m: Manifest, caller: str, dry: bool, resume: bool) -> str:
    tip = branch_tip(m, caller, registered_trees(caller), resume, allow_target=dry)
    if tip is None:
        return "already absent"
    return git_step(["update-ref", "-d", "--no-deref", f"refs/heads/{m.branch}", tip], caller, dry)


def removals(
    m: Manifest, caller: str, procs: Procs, dry: bool, blockers: list[str]
) -> list[tuple[str, str]]:
    resume = not os.path.lexists(m.worktree)
    steps: list[tuple[str, Callable[[], str]]] = [
        (f"worktree {m.worktree}", lambda: worktree_step(m, caller, dry, resume)),
        (f"branch {m.branch}", lambda: branch_step(m, caller, dry, resume)),
    ]
    steps += [
        (f"scratch {s}", functools.partial(scratch_step, m, s, caller, resume, dry))
        for s in m.scratch
    ]
    reasons = blockers or [reason for reason in (procs.blocked(m.worktree),) if reason]
    first = f"skipped: {'; '.join(reasons)}" if reasons else ""
    results: list[tuple[str, str]] = []
    for label, step in steps:
        try:
            outcome = EARLIER if results and results[-1][1] not in GONE else first or step()
        except Refused as exc:
            outcome = f"skipped: {exc}"
        results.append((label, outcome))
    return results


def volume_dir(path: str) -> str:
    while not os.path.isdir(path):
        path = os.path.dirname(path)
    return path


def du_size(path: str) -> str:
    if not os.path.lexists(path):
        return "absent"
    done = run("du", ["-sk", path])
    if not done.ok or not done.out.split():
        return f"du failed: {done.failure()}"
    return done.out.split()[0]


def snapshot(when: str, m: Manifest) -> None:
    df = run("df", ["-k", volume_dir(m.worktree)])
    print(f"df -k {when}:")
    for line in df.out.splitlines() if df.ok else [f"df failed: {df.failure()}"]:
        print(f"  {line}")
    print(f"du -sk {when}:")
    for path in (m.worktree, *m.scratch):
        print(f"  {du_size(path)}  {path}")


def clean(m: Manifest, caller: str, trees: list[Tree], dry: bool) -> int:
    check_relations(m, caller, trees)
    tree = next((t for t in trees if real(t.path) == m.worktree), None)
    resume = tree is None
    procs = gather_procs()
    snapshot("before", m)
    blockers = merged_reasons(m, caller) + attempt_reasons(m)
    if tree is not None:
        blockers += worktree_reasons(m, caller, tree, procs)
    for scratch in m.scratch:
        if (why := scratch_skip(scratch, resume) or procs.blocked(scratch)) is not None:
            blockers.append(f"scratch {scratch}: {why}")
    try:
        branch_tip(m, caller, trees, resume)
    except Refused as exc:
        blockers.append(str(exc))
    line = "archive: not attempted"
    if not blockers and resume:
        line = "archive: existing archive retained"
    elif not blockers:
        line, refusal = archive(m, real(trees[0].path), dry)
        if refusal is not None:
            blockers.append(f"archive refused: {refusal}")
    print(line)
    results = removals(m, caller, procs, dry, blockers)
    print("outcomes:")
    for label, outcome in results:
        print(f"  {label}: {outcome}")
    snapshot("after", m)
    return 0 if all(outcome in GONE for _, outcome in results) else 1


def execute(pr: int, manifest: str | None, dry: bool) -> int:
    caller, trees = discover()
    path = manifest or os.path.join(real(trees[0].path), ".superpowers", "pr-cleanup", f"{pr}.json")
    print(f"pr_cleanup: PR {pr}" + (" (dry run: nothing is removed)" if dry else ""))
    print(f"manifest: {path}")
    m = load_manifest(path, pr)
    return clean(m, caller, trees, dry)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Clean up one merged PR (D628).")
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--manifest")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        return execute(args.pr, args.manifest, args.dry_run)
    except NoManifest as exc:
        print(f"no manifest: nothing is removed ({exc})")
    except (OSError, Refused) as exc:
        print(f"refused: {exc}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
