"""Clean up one merged PR (D628): archive its .superpowers/, then remove what the manifest lists.

Usage: uv run python tools/pr_cleanup.py --pr N [--manifest PATH] [--dry-run]
Exit codes: 0 all paths gone or would go, 1 cleanup refused or incomplete, 2 invalid input.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

KEYS = frozenset({"pr", "head", "worktree", "branch", "scratch", "ledger", "attempts"})
WILDCARDS = "*?["
DROPPED_ENV = frozenset(
    {"GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"}
)
UV_CACHE_DIR = re.compile(r"sdists-v[0-9]+")
HEX = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
GONE = frozenset({"removed", "would remove", "absent"})
Metadata = dict[str, tuple[int, int, int]]
real = os.path.realpath


class Refused(Exception):
    """The manifest or its paths cannot be trusted."""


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
    env = {k: v for k, v in os.environ.items() if k not in DROPPED_ENV}
    if tool == "git":
        env["GIT_NO_REPLACE_OBJECTS"] = "1"
        env.pop("GIT_GRAFT_FILE", None)
        env.pop("GIT_SHALLOW_FILE", None)
    try:
        done = subprocess.run(
            [tool, *args],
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
        raise Refused(f"no manifest: nothing is removed ({path})") from exc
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


def check_relations(m: Manifest, caller: str, trees: list[Tree]) -> Tree:
    own = m.worktree
    if real(own) != own:
        raise Refused(f"worktree path is not canonical: {own}")
    registered = [real(t.path) for t in trees]
    if own not in registered:
        raise Refused(f"worktree is not registered with this repository: {own}")
    for checkout in (registered[0], caller, *(p for p in registered if p != own)):
        if contains(own, checkout):
            raise Refused(f"{own} is, or contains, the checkout {checkout}")
    check_scratch_relations(m, caller, trees)
    return trees[registered.index(own)]


def check_scratch_relations(m: Manifest, caller: str, trees: list[Tree]) -> None:
    registered = [real(t.path) for t in trees]
    dest = archive_path(m, registered[0])
    guarded = [m.worktree, caller, dest, *registered]
    present = [path for path in m.scratch if os.path.lexists(path)]
    for i, scratch in enumerate(present):
        for other in (*guarded, *present[:i]):
            if contains(scratch, other) or contains(other, scratch):
                raise Refused(f"scratch path {scratch} overlaps protected path {other}")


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
    scan = run("lsof", ["-a", "-d", "cwd", "-F", "pn"])
    if scan.err or not scan.ok:
        raise Refused(f"lsof: {scan.err.strip() or scan.failure()}")
    if not scan.out.startswith("p"):
        raise Refused("lsof returned no valid process records")
    cwds: list[str] = []
    for record in scan.out[1:].split("\np"):
        paths = [line[1:] for line in record.splitlines() if line.startswith("n/")]
        if not paths:
            raise Refused("lsof process record has no absolute working directory")
        cwds.extend(real(path) for path in paths)
    return cwds


def gather_procs() -> Procs:
    try:
        if sys.platform == "darwin":
            return Procs(cwds=tuple(macos_cwds()))
        if sys.platform.startswith("linux"):
            cwds, skipped = linux_cwds()
            return Procs(cwds=tuple(cwds), skipped=skipped)
        return Procs(unknown=f"unsupported platform {sys.platform}")
    except (OSError, Refused) as exc:
        return Procs(unknown=str(exc))


def merged_reasons(m: Manifest, caller: str) -> list[str]:
    history = run(
        "git", ["rev-parse", "--is-shallow-repository", "--git-path", "info/grafts"], caller
    )
    if not history.ok:
        return [f"cannot inspect Git history overrides: {history.failure()}"]
    shallow, _, grafts = history.out.rstrip("\n").partition("\n")
    if grafts and os.path.lexists(os.path.join(caller, grafts)):
        return ["Git info/grafts exists"]
    if shallow != "false":
        return ["Git repository is shallow or its history depth is unknown"]
    main = "refs/remotes/origin/main"
    fetch = run("git", ["fetch", "--no-tags", "origin", f"+refs/heads/main:{main}"], caller)
    if not fetch.ok:
        return [f"git fetch origin main branch failed: {fetch.failure()}"]
    log = run(
        "git",
        ["rev-list", "--first-parent", "--merges", "--parents", f"{main}^{{commit}}", "--"],
        cwd=caller,
    )
    if not log.ok:
        return [f"git rev-list failed: {log.failure()}"]
    return (
        []
        if any(m.head in line.split()[2:] for line in log.out.splitlines())
        else ["unmerged head: fetched main has no first-parent merge with head as a side parent"]
    )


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


def worktree_status(path: str) -> str | None:
    status = run(
        "git",
        ["status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"],
        cwd=path,
    )
    if not status.ok:
        return f"git status failed: {status.failure()}"
    flags = run("git", ["ls-files", "-v", "-z"], cwd=path)
    if not flags.ok:
        return f"git ls-files failed: {flags.failure()}"
    for entry in flags.out.split("\0"):
        if entry and (entry[0].islower() or entry[0] == "S"):
            return f"hidden index flag {entry[0]} on {entry[2:]!r}"
    return "worktree has uncommitted or untracked files" if status.out.strip() else None


def archive_entries(root: str) -> Iterator[tuple[str, os.stat_result]]:
    try:
        info = os.lstat(root)
    except FileNotFoundError:
        return
    yield root, info
    if stat.S_ISDIR(info.st_mode):
        for here, dirs, files in os.walk(root, onerror=scan_error):
            for name in dirs + files:
                full = os.path.join(here, name)
                yield full, os.lstat(full)


def listing(root: str, metadata: Metadata | None = None) -> dict[str, tuple[int, str]]:
    entries: dict[str, tuple[int, str]] = {}
    for full, info in archive_entries(root):
        kind = stat.S_IFMT(info.st_mode)
        if metadata is not None:
            metadata[full] = (kind, info.st_size, info.st_mtime_ns)
        if kind == stat.S_IFREG:
            fd = os.open(full, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    raise Refused(f"archive entry is no longer a regular file: {full}")
                value = hashlib.file_digest(stream, "sha256").hexdigest()
        elif kind == stat.S_IFLNK:
            value = os.readlink(full)
        elif kind == stat.S_IFDIR:
            value = ""
        else:
            raise Refused(f"archive contains a special file: {full}")
        entries[os.path.relpath(full, root)] = (kind, value)
    return entries


def check_archive(src: str, dest: str) -> None:
    if os.path.lexists(dest):
        raise Refused(f"archive folder already exists: {dest}")
    if real(dest) != dest:
        raise Refused("archive path has a symbolic link component")
    if os.path.islink(src):
        raise Refused(".superpowers is a symbolic link")
    if os.path.lexists(src) and not os.path.isdir(src):
        raise Refused(".superpowers is not a directory")


def archive_path(m: Manifest, primary: str) -> str:
    return os.path.join(primary, ".superpowers", "archive", f"pr-{m.pr}-{m.head[:12]}")


def archive(
    src: str, dest: str, dry: bool, stack: contextlib.ExitStack, metadata: Metadata
) -> str | None:
    check_archive(src, dest)
    before = listing(src, metadata)
    if dry:
        return None
    parent = Path(dest).parent
    parent.mkdir(parents=True, exist_ok=True)
    stage = stack.enter_context(tempfile.TemporaryDirectory(dir=parent, prefix=".tmp-pr-"))
    copy = os.path.join(stage, "archive")
    if before:
        shutil.copytree(src, copy, symlinks=True)
        if listing(copy) != before:
            raise Refused("the copy differs from the source in paths or contents")
    else:
        os.mkdir(copy)
    return copy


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


def uv_cache_marker(worktree: str, here: str) -> bool:
    """True for uv's empty `.git` file in an `sdists-v<N>` folder under the ignored top `.venv`."""
    parts = Path(here).relative_to(worktree).parts
    if len(parts) < 2 or parts[0] != ".venv" or not UV_CACHE_DIR.fullmatch(parts[-1]):
        return False
    info = os.lstat(os.path.join(here, ".git"))
    if not stat.S_ISREG(info.st_mode) or info.st_size:
        return False
    ignored = run("git", ["check-ignore", "-q", "--", ".venv"], cwd=worktree)
    if ignored.code not in (0, 1):
        raise Refused(f"git check-ignore failed: {ignored.failure()}")
    return ignored.ok


def nested_repo_reason(path: str, *, worktree: bool = False) -> str | None:
    for here, dirs, files in os.walk(path, onerror=scan_error):
        if worktree and here == path:
            dirs[:] = [name for name in dirs if name not in {".git", ".superpowers"}]
            files = [name for name in files if name != ".git"]
        elif worktree and ".git" in files and uv_cache_marker(path, here):
            files = [name for name in files if name != ".git"]
        names = {name.casefold() for name in dirs + files}
        if ".git" in names or ("head" in names and has_git_metadata(Path(here))):
            return "contains a git worktree or repository, left untouched"
    return None


def scratch_skip(path: str) -> str | None:
    if real(path) != path:
        return "symbolic link or non-canonical path, left untouched"
    if not os.path.isdir(path):
        return "not a directory"
    for parent in Path(path).parents:
        if parent.name.casefold() == ".git" or os.path.lexists(parent / ".git"):
            return f"is inside a Git checkout or metadata at {parent}"
        if has_git_metadata(parent):
            return f"is inside Git metadata at {parent}"
    return nested_repo_reason(path)


def branch_checkout(m: Manifest, trees: list[Tree], *, allow_target: bool) -> str | None:
    for tree in trees:
        if tree.branch == m.branch and (not allow_target or real(tree.path) != m.worktree):
            return f"branch {m.branch} is checked out at {tree.path}"
    return None


def removal_steps(
    m: Manifest, caller: str, tip: str, dry: bool, scratch: tuple[str, ...]
) -> Iterator[str]:
    yield git_step(["worktree", "remove", "--", m.worktree], caller, dry)
    if checked_out := branch_checkout(m, registered_trees(caller), allow_target=dry):
        raise Refused(checked_out)
    yield git_step(["update-ref", "-d", "--no-deref", f"refs/heads/{m.branch}", tip], caller, dry)
    for path in m.scratch:
        if path not in scratch or not os.path.lexists(path):
            yield "absent"
        elif dry:
            yield "would remove"
        else:
            shutil.rmtree(path)
            yield "removed"


def remove_targets(steps: Iterator[str]) -> list[str]:
    outcomes = []
    try:
        for outcome in steps:
            outcomes.append(outcome)
            if outcome not in GONE:
                break
    except OSError as exc:
        outcomes.append(f"failed: {exc}")
    except Refused as exc:
        outcomes.append(f"skipped: {exc}")
    return outcomes


def du_size(path: str) -> str:
    if not os.path.lexists(path):
        return "absent"
    done = run("du", ["-sk", path])
    if not done.ok or not done.out.split():
        return f"du failed: {done.failure()}"
    return done.out.split()[0]


def snapshot(when: str, m: Manifest) -> None:
    worktree = Path(m.worktree)
    volume = next(parent for parent in (worktree, *worktree.parents) if parent.is_dir())
    df = run("df", ["-k", str(volume)])
    print(f"df -k {when}:")
    for line in df.out.splitlines() if df.ok else [f"df failed: {df.failure()}"]:
        print(f"  {line}")
    print(f"du -sk {when}:")
    for path in (m.worktree, *m.scratch):
        print(f"  {du_size(path)}  {path}")


def inspect_targets(m: Manifest) -> tuple[str, ...]:
    scratch = []
    for path in m.scratch:
        try:
            os.lstat(path)
        except FileNotFoundError:
            continue
        if why := scratch_skip(path):
            raise Refused(f"scratch {path}: {why}")
        scratch.append(path)
    if why := nested_repo_reason(m.worktree, worktree=True):
        raise Refused(f"worktree {m.worktree}: {why}")
    return tuple(scratch)


def check_final_tree(m: Manifest, caller: str, tip: str) -> None:
    latest = registered_trees(caller)
    tree = check_relations(m, caller, latest)
    if checked_out := branch_checkout(m, latest, allow_target=True):
        raise Refused(checked_out)
    if tree.branch != m.branch:
        raise Refused(f"worktree must be attached to branch {m.branch}")
    if tree.head != tip:
        raise Refused("worktree branch tip changed during cleanup")
    if tree.locked:
        raise Refused("worktree is locked")


def stage_archive(
    m: Manifest, caller: str, trees: list[Tree], tip: str, dry: bool
) -> tuple[str, list[str]]:
    src = os.path.join(m.worktree, ".superpowers")
    dest = archive_path(m, real(trees[0].path))
    scratch = inspect_targets(m)
    with contextlib.ExitStack() as stack:
        metadata: Metadata = {}
        copy = archive(src, dest, dry, stack, metadata)
        if why := worktree_status(m.worktree):
            raise Refused(why)
        if pending := attempt_reasons(m):
            raise Refused("; ".join(pending))
        procs = gather_procs()
        for path in (m.worktree, *scratch):
            if why := procs.blocked(path):
                raise Refused(why)
        latest = {
            path: (stat.S_IFMT(info.st_mode), info.st_size, info.st_mtime_ns)
            for path, info in archive_entries(src)
        }
        if metadata != latest:
            raise Refused("the copy differs from the source in metadata")
        check_archive(src, dest)
        check_final_tree(m, caller, tip)
        if os.path.lexists(dest):
            raise Refused(f"archive folder already exists: {dest}")
        if copy is not None:
            os.rename(copy, dest)
        outcomes = remove_targets(removal_steps(m, caller, tip, dry, scratch))
    if not metadata:
        action = "would create" if dry else "created"
        message = f"{action} empty marker at {dest} (nothing to archive)"
    else:
        message = f"would copy to {dest}" if dry else f"copied to {dest}, verified"
    return message, outcomes


def target_paths(m: Manifest) -> Iterator[tuple[str, str]]:
    yield "worktree", m.worktree
    yield "branch", m.branch
    yield from (("scratch", path) for path in m.scratch)


def report_remaining(m: Manifest, caller: str) -> None:
    print("remaining paths:")
    branch = run("git", ["show-ref", "--exists", f"refs/heads/{m.branch}"], caller)
    states: dict[int | None, str] = {0: "exists", 2: "absent"}
    for kind, name in target_paths(m):
        if kind == "branch":
            state = states.get(branch.code, f"unknown ({branch.failure()})")
        else:
            state = "exists" if os.path.lexists(name) else "absent"
        print(f"  {kind} {name}: {state}")


def clean(m: Manifest, caller: str, trees: list[Tree], dry: bool) -> int:
    try:
        tree = check_relations(m, caller, trees)
    except Refused:
        report_remaining(m, caller)
        raise
    snapshot("before", m)
    blockers = merged_reasons(m, caller)
    tip = tree.head  # Expected value for branch deletion.
    if (
        not HEX.fullmatch(tip)
        or not run("git", ["merge-base", "--is-ancestor", tip, m.head], caller).ok
    ):
        blockers.append(f"worktree tip is not contained in the merged head of branch {m.branch}")
    message = "not attempted"
    outcomes: list[str] = []
    if not blockers:
        try:
            message, outcomes = stage_archive(m, caller, trees, tip, dry)
        except (OSError, Refused) as exc:
            message, blockers = f"refused: {exc}", [str(exc)]
    print(f"archive: {message}")
    print("outcomes:")
    blocked = bool(blockers)
    for i, (kind, name) in enumerate(target_paths(m)):
        if i < len(outcomes):
            outcome = outcomes[i]
        elif kind == "scratch" and not os.path.lexists(name):
            outcome = "absent"
        elif blockers:
            outcome = f"skipped: {'; '.join(blockers)}"
        else:
            outcome = "skipped: an earlier step did not succeed"
        blocked |= outcome not in GONE
        print(f"  {kind} {name}: {outcome}")
    snapshot("after", m)
    if not blocked:
        return 0
    report_remaining(m, caller)
    return 1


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
    except (OSError, Refused) as exc:
        print(f"refused: {exc}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
