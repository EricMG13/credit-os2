"""Codespace SSH commands and evidence collected before ledger admission."""

from __future__ import annotations

import base64
import ctypes
import hashlib
import io
import json
import math
import os
import re
import secrets
import selectors
import shlex
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import typing
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from contextlib import ExitStack, nullcontext, suppress
from functools import cache, partial
from pathlib import Path, PurePosixPath
from typing import Any

SUPPORTED_ENVIRONMENTS: tuple[str, ...] = ("local", "gh-codespace")
ALLOWED_ARTIFACT_EXTENSIONS = frozenset({".png", ".json", ".txt", ".md", ".sh", ".bundle"})
MAX_ARTIFACT_FILES: int = 200
MAX_ARTIFACT_FILE_BYTES: int = 10 * 1024 * 1024
MAX_ARTIFACT_TOTAL_BYTES: int = 50 * 1024 * 1024
MAX_TAR_STREAM_BYTES: int = MAX_ARTIFACT_TOTAL_BYTES + (MAX_ARTIFACT_FILES + 4) * 4096
_GEMINI_PROMPT_LIMIT = 120_000
_GEMINI_MODEL = r"gemini-[A-Za-z0-9._-]+"
RemotePath = str | PurePosixPath
SshResult = subprocess.CompletedProcess[str]
_ROOT_PATTERN = r"/[A-Za-z0-9._-][A-Za-z0-9._/-]{0,254}"
_SHA_PATTERN = r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})"
_DIGEST_PATTERN = r"[0-9a-fA-F]{64}"
_WORKTREE_LEAF = r"(?!.*\.\.)(?!.*\.$)[A-Za-z0-9_][A-Za-z0-9._-]{0,128}"
_REF_COMPONENT = r"(?!.*\.\.)(?!.*(?:\.|\.lock)$)[A-Za-z0-9_][A-Za-z0-9._-]*"
_REPO_PATTERN = r"(?:https://github\.com/|git@github\.com:)(?i:ericmg13/credit-os2)(?:\.git)?"
_GIT_ENV_KEYS = (
    "GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES "
    "GIT_GRAFT_FILE GIT_REPLACE_REF_BASE GIT_COMMON_DIR GIT_SHALLOW_FILE GIT_NAMESPACE GIT_CONFIG "
    "GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_CONFIG_GLOBAL GIT_CONFIG_SYSTEM "
    "GIT_CONFIG_NOSYSTEM GIT_CEILING_DIRECTORIES GIT_DISCOVERY_ACROSS_FILESYSTEM"
)


def _artifact_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    valid_name = len(name) <= 1024 and str(path) == name and "\\" not in name and "\0" not in name
    if not valid_name or not 0 < len(path.parts) <= 64 or path.is_absolute() or ".." in path.parts:
        raise ValueError("invalid relative artifact path")
    return path


def validate_codespace_name(name: str) -> str:
    if not re.fullmatch(r"(?!.*\.\.)[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name):
        raise ValueError("invalid Codespace name")
    return name


def validate_remote_root(path: RemotePath) -> PurePosixPath:
    raw, root = str(path), PurePosixPath(path)
    if not re.fullmatch(_ROOT_PATTERN, raw) or raw != str(root) or ".." in root.parts:
        raise ValueError("invalid Codespace repository root")
    return root


def _validate_token(value: str) -> str:
    if len(value) > 64 or not re.fullmatch(_REF_COMPONENT, value):
        raise ValueError("invalid run or attempt token")
    return value


def derive_remote_worktree(remote_root: RemotePath, run: str, attempt: str) -> PurePosixPath:
    worktree = f"{_validate_token(run)}-{_validate_token(attempt)}"
    return validate_remote_root(remote_root) / ".worktrees" / worktree


def derive_remote_branch(branch_prefix: str, run: str, attempt: str) -> str:
    if not branch_prefix.endswith("/") or not re.fullmatch(_REF_COMPONENT, branch_prefix[:-1]):
        raise ValueError("invalid Codespace branch prefix")
    return f"{branch_prefix}{_validate_token(run)}/{_validate_token(attempt)}"


def _branch_ref(branch: str) -> str:
    if "/" not in branch or not all(re.fullmatch(_REF_COMPONENT, p) for p in branch.split("/")):
        raise ValueError("invalid Codespace branch name")
    return f"refs/heads/{branch}"


def canonicalize_repo_url(url: str) -> str | None:
    return "ericmg13/credit-os2" if re.fullmatch(_REPO_PATTERN, url) else None


def verify_push_urls(urls: Sequence[str]) -> list[str]:
    return _verify_urls(urls, "push")


def _verify_urls(urls: object, kind: str) -> list[str]:
    if not isinstance(urls, Sequence) or not urls or isinstance(urls, str):
        raise ValueError(f"Codespace helper must return an origin {kind} URL list")
    if any(not isinstance(url, str) or not canonicalize_repo_url(url) for url in urls):
        raise ValueError(f"every origin {kind} URL must point to EricMG13/credit-os2")
    return list(urls)


# Only constants enter this source. Requests travel separately on stdin.
REMOTE_HELPER_SOURCE: str = (
    f"ROOT_PATTERN = {_ROOT_PATTERN!r}\nSHA_PATTERN = {_SHA_PATTERN!r}\n"
    f"REPO_PATTERN = {_REPO_PATTERN!r}\nDIGEST_PATTERN = {_DIGEST_PATTERN!r}\n"
    f"WORKTREE_LEAF = {_WORKTREE_LEAF!r}\nGIT_ENV_KEYS = {_GIT_ENV_KEYS!r}\n"
    f"EXTENSIONS = {tuple(sorted(ALLOWED_ARTIFACT_EXTENSIONS))!r}\n"
    f"MAX_FILES = {MAX_ARTIFACT_FILES}\nMAX_FILE_BYTES = {MAX_ARTIFACT_FILE_BYTES}\n"
    f"MAX_TOTAL_BYTES = {MAX_ARTIFACT_TOTAL_BYTES}\nMAX_TAR_BYTES = {MAX_TAR_STREAM_BYTES}\n"
    f"REF_COMPONENT = {_REF_COMPONENT!r}\n"
    f"GEMINI_PROMPT_LIMIT = {_GEMINI_PROMPT_LIMIT}\nGEMINI_MODEL = {_GEMINI_MODEL!r}\n"
    + r"""import base64, fcntl, hashlib, io, json, os, re, shutil, signal, stat, subprocess, sys
import tarfile, tempfile, time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, nullcontext, suppress
from pathlib import Path, PurePosixPath
from typing import Any
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
MAX_VISITED = MAX_FILES * 8
GIT_ENV = {k: v for k, v in os.environ.items() if k not in GIT_ENV_KEYS.split()}
GIT_ENV["GIT_CONFIG_NOSYSTEM"] = "0"
GIT_ENV["LC_ALL"], BOOTSTRAP = "C", ".devcontainer/bootstrap-worktree.sh"
deadline: float | None = None
SIGNALS = {signal.SIGHUP, signal.SIGTERM}
class HelperInterrupted(BaseException): pass
def exited(pid: int) -> bool:
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
def kill_group(pid: int) -> None:
    try: os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError: pass  # The process group has already exited.
    except PermissionError as error:
        if sys.platform != "darwin" or not exited(pid):
            raise RuntimeError("cannot confirm remote process group termination") from error
def run(argv: list[str], env: dict[str, str], timeout: int = 60,
        input_bytes: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    now = time.monotonic()
    if now >= (stop := min(now + timeout, deadline) if deadline is not None else now + timeout):
        raise subprocess.TimeoutExpired(argv, timeout)
    with (tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as out,
          tempfile.TemporaryFile() as err):
        source.write(input_bytes or b""); source.seek(0)
        child: subprocess.Popen[bytes] | None = None
        active = {s for s in SIGNALS if signal.getsignal(s) != signal.SIG_IGN}
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
        try:
            active -= mask
            child = subprocess.Popen(argv, env=env, stdin=source, stdout=out, stderr=err,
                shell=False, start_new_session=True,
                preexec_fn=lambda: signal.pthread_sigmask(signal.SIG_SETMASK, mask))
            while not exited(child.pid):
                if signal.sigpending() & active: break
                if time.monotonic() >= stop: raise subprocess.TimeoutExpired(argv, timeout)
                time.sleep(0.02)
        except ChildProcessError as error:
            child = None  # The PID may already have been reused.
            raise RuntimeError("lost remote process group leader") from error
        finally:
            try:
                if child is not None:
                    kill_group(child.pid)
                    try: child.wait(timeout=5)
                    except subprocess.TimeoutExpired as error:
                        raise RuntimeError("remote child exceeded cleanup timeout") from error
            finally:
                sigs = [signal.sigwait(p) for _ in SIGNALS if (p := signal.sigpending() & active)]
                signal.pthread_sigmask(signal.SIG_SETMASK, mask)
                if sigs: signal.raise_signal(sigs[-1])
        out.seek(0); err.seek(0)
        return subprocess.CompletedProcess(argv, child.returncode, out.read(), err.read())
def git_bytes(*args: str, check: bool = True) -> bytes:
    result = run(["git", "--no-replace-objects", *args], GIT_ENV)
    if check: result.check_returncode()
    return result.stdout
def git(*args: str, check: bool = True) -> str:
    return os.fsdecode(git_bytes(*args, check=check)).removesuffix("\n")
@contextmanager
def directory(parts: tuple[str, ...], root_fd: int | None = None) -> Iterator[int]:
    parent = os.open("/", DIRECTORY) if root_fd is None else os.dup(root_fd)
    try:
        for part in parts:
            child = os.open(part, DIRECTORY, dir_fd=parent)
            os.close(parent)
            parent = child
        yield parent
    finally:
        os.close(parent)
def repository_root(payload: dict[str, Any]) -> Path:
    raw = payload["remote_root"]
    if str(root := Path(raw)) != raw or ".." in root.parts or not re.fullmatch(ROOT_PATTERN, raw):
        raise ValueError("invalid remote repository directory")
    return root
def repository_paths(payload: dict[str, Any]) -> tuple[Path, Path]:
    root = repository_root(payload)
    if (str(tree := Path(wt := payload["worktree"])) != wt or tree.parent != root / ".worktrees"
            or not re.fullmatch(WORKTREE_LEAF, tree.name)):
        raise ValueError("worktree must be a direct child of the remote .worktrees directory")
    return root, tree
def pre_admission(payload: dict[str, Any]) -> dict[str, Any]:
    root, tree = repository_paths(payload)
    with directory(root.parts[1:]) as root_fd:
        with suppress(FileNotFoundError), directory((".worktrees",), root_fd) as parent:
            os.lstat(tree.name, dir_fd=parent)
            raise ValueError("remote worktree already exists")
        os.fchdir(root_fd)
        return inspect_repository(payload, root, root_fd)
@contextmanager
def regular_file(parent: int, name: str) -> Iterator[io.BufferedReader]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with open(fd, "rb") as source:
        if not stat.S_ISREG(os.fstat(fd).st_mode): raise ValueError("expected a regular file")
        yield source
def verify_doc(root_fd: int, name: str, expected: str, target: str) -> None:
    rel = PurePosixPath(name)
    if rel.is_absolute() or not rel.parts or str(rel) != name or ".." in rel.parts:
        raise ValueError("invalid tracked document path")
    entry, _, raw = git("--literal-pathspecs", "ls-tree", "-rz", target, "--", name).partition("\t")
    if raw != f"{name}\0" or not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError("tracked document must be a regular Git blob")
    if hashlib.sha256(git_bytes("cat-file", "blob", f"{target}:{name}")).hexdigest() != expected:
        raise ValueError("tracked document blob differs from the approved digest")
    verify_file(root_fd, name, expected)
def verify_file(root_fd: int, name: str, expected: str) -> None:
    rel = PurePosixPath(name)
    with directory(rel.parts[:-1], root_fd) as parent, regular_file(parent, rel.name) as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("checkout file differs from the approved digest")
def verify_candidate(base: str, role: str, candidate: object, *, fetch: bool = False) -> str | None:
    if role == "builder" and candidate is None:
        return None
    if role != "reviewer" or not isinstance(candidate, str):
        raise ValueError("only a reviewer must supply a candidate SHA")
    if len(candidate) != len(base) or not re.fullmatch(SHA_PATTERN, candidate):
        raise ValueError("candidate must be a full Git object ID")
    sha = candidate.lower()
    if fetch and not git("cat-file", "-t", sha, check=False):
        git("fetch", "--no-tags", "--refmap=", "origin", sha)
    if git("rev-parse", "--verify", f"{sha}^{{commit}}", check=False) != sha:
        raise ValueError("review candidate must be a Git commit")
    git("merge-base", "--is-ancestor", base, sha)
    return sha
def verify_repository(root: Path, root_fd: int) -> None:
    git_dir = root / ".git"
    if not stat.S_ISDIR(os.lstat(".git", dir_fd=root_fd).st_mode):
        raise ValueError("remote root must be the repository checkout")
    paths = git("rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir",
               "--git-common-dir", "--git-path", "info/grafts", "--git-path", "shallow").split("\n")
    if paths[:3] != [str(root), str(git_dir), str(git_dir)]:
        raise ValueError("remote root must be the repository checkout")
    if (paths[3:] != [str(git_dir / "info/grafts"), str(git_dir / "shallow")]
            or any(os.path.lexists(path) for path in paths[3:])):
        raise ValueError("remote repository must have full, ungrafted history")
def origin_urls(*extra: str) -> tuple[list[str], list[str]]:
    for p in map(Path, git("rev-parse", "--path-format=absolute",
                           "--git-path", "remotes", "--git-path", "branches").split("\n")):
        if os.path.lexists(p) and (p.is_symlink() or not p.is_dir() or any(p.iterdir())):
            raise ValueError("legacy Git remotes and branches must be absent or empty")
    url_keys = r"^(remote\.origin\.(push)?url|url\..*\.(push)?insteadof)$"
    origin_config = git(*extra, "config", "--null", "--get-regexp", url_keys)
    if any(record.count("\n") != 1 for record in origin_config.rstrip("\0").split("\0")):
        raise ValueError("ambiguous newline in origin URL configuration")
    fetch_urls = git(*extra, "remote", "get-url", "--all", "origin").split("\n")
    push_urls = git(*extra, "remote", "get-url", "--push", "--all", "origin").split("\n")
    if any(not re.fullmatch(REPO_PATTERN, url) for url in [*fetch_urls, *push_urls]):
        raise ValueError("origin fetch and push URLs must point to EricMG13/credit-os2")
    for key, prefix in (r.split("\n", 1) for r in origin_config.rstrip("\0").split("\0")):
        base = key.removeprefix("url.").rpartition(".")[0]
        if key.startswith("url.") and any(u.startswith(prefix) and not re.fullmatch(
                REPO_PATTERN, base + u[len(prefix):]) for u in [*fetch_urls, *push_urls]):
            raise ValueError("origin URL rewrite must point to EricMG13/credit-os2")
    return fetch_urls, push_urls
def inspect_repository(payload: dict[str, Any], root: Path, root_fd: int) -> dict[str, Any]:
    base = full_sha(payload["approved_base"]); verify_repository(root, root_fd)
    fetch_urls, push_urls = origin_urls()
    git("fetch", "--no-tags", "--refmap=", "origin", "+refs/heads/main:refs/remotes/origin/main")
    if (origin_main := git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")) != base:
        raise ValueError("origin/main differs from the approved base")
    candidate = verify_candidate(origin_main, payload["role"], payload["candidate"], fetch=True)
    tracked_docs = verify_docs(payload, root_fd, candidate or origin_main)
    return dict(ok=True, fetch_url=fetch_urls[0], fetch_urls=fetch_urls, push_urls=push_urls,
                origin_main=origin_main, candidate=candidate, tracked_docs=tracked_docs)
def verify_docs(payload: dict[str, Any], root_fd: int, target: str) -> dict[str, str]:
    if not isinstance(tracked_docs := payload["tracked_docs"], dict):
        raise ValueError("tracked documents must be a JSON object")
    for name, expected in tracked_docs.items():
        if not isinstance(expected, str) or not re.fullmatch(DIGEST_PATTERN, expected):
            raise ValueError("invalid approved document digest")
        tracked_docs[name] = expected.lower()
        verify_doc(root_fd, name, tracked_docs[name], target)
    return tracked_docs
def artifact_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (not (len(name) <= 1024 and 0 < len(path.parts) <= 64)
            or path.is_absolute() or ".." in path.parts
            or path.as_posix() != name or "\\" in name or "\0" in name):
        raise ValueError("invalid relative artifact path")
    return path
def read_artifact(parent: int, path: PurePosixPath, limit: int) -> bytes:
    if path.suffix.lower() not in EXTENSIONS:
        raise ValueError("disallowed artifact extension")
    fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not 0 <= info.st_size <= limit:
            raise ValueError("invalid artifact file or size")
        data = source.read(info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError("artifact size changed during read")
        return data
def stream_artifacts(payload: dict[str, Any]) -> None:
    _, tree = repository_paths(payload)
    if not isinstance(subpaths := payload["subpaths"], list):
        raise ValueError("expected a JSON list of artifact subpaths")
    if len(subpaths) > MAX_VISITED:
        raise ValueError("artifact directory tree exceeds traversal limit")
    paths = [artifact_path(name) for name in subpaths]
    output, total, visited = io.BytesIO(), 0, set[PurePosixPath]()
    with directory(tree.parts[1:]) as tree_fd, tarfile.open(fileobj=output, mode="w") as archive:
        while paths:
            if (path := paths.pop()) in visited:
                continue
            visited.add(path)
            with directory(path.parts[:-1], tree_fd) as parent:
                mode = os.lstat(path.name, dir_fd=parent).st_mode
                if stat.S_ISDIR(mode):
                    with directory((path.name,), parent) as child, os.scandir(child) as entries:
                        for entry in entries:
                            if len(visited) + len(paths) >= MAX_VISITED:
                                raise ValueError("artifact directory tree exceeds traversal limit")
                            paths.append(artifact_path(f"{path}/{entry.name}"))
                    continue
                if not stat.S_ISREG(mode) or len(archive.getmembers()) >= MAX_FILES:
                    raise ValueError("invalid artifact file or count")
                data = read_artifact(parent, path, min(MAX_FILE_BYTES, MAX_TOTAL_BYTES - total))
            member = tarfile.TarInfo(str(path))
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
            total += member.size
    if output.tell() > MAX_TAR_BYTES:
        raise ValueError("artifact tar exceeds stream limit")
    sys.stdout.buffer.write(output.getbuffer())
def full_sha(value: str) -> str:
    if not re.fullmatch(SHA_PATTERN, value): raise ValueError("expected a full Git object ID")
    return value.lower()
def branch_ref(value: str) -> str:
    if "/" not in value or not all(re.fullmatch(REF_COMPONENT, part) for part in value.split("/")):
        raise ValueError("invalid Codespace branch name")
    return f"refs/heads/{value}"
@contextmanager
def repository(payload: dict[str, Any]) -> Iterator[tuple[Path, int]]:
    root, tree = repository_paths(payload)
    with directory(root.parts[1:]) as root_fd:
        os.fchdir(root_fd); verify_repository(root, root_fd); yield tree, root_fd
def worktree_gitdir(tree: Path, root_fd: int, fd: int | None = None,
                    dir_id: bool | tuple[int, int] = False) -> tuple[Path, tuple[int, int]]:
    with directory((".worktrees", tree.name), root_fd) if fd is None else nullcontext(fd) as wt:
        wt_id = ((st := os.fstat(wt)).st_dev, st.st_ino)
        if isinstance(dir_id, tuple) and wt_id != dir_id:
            raise ValueError("remote worktree was replaced")
        pointer = read_pointer(wt)
    target = Path(os.fsdecode(pointer.removeprefix(b"gitdir: ").removesuffix(b"\n")))
    if (target.parent != tree.parents[1] / ".git/worktrees" or target.name == ".."
            or pointer != os.fsencode(f"gitdir: {target}\n")):
        raise ValueError("invalid remote worktree Git directory")
    with directory((".git", "worktrees", target.name), root_fd) as metadata:
        if read_pointer(metadata, "gitdir") != os.fsencode(f"{tree / '.git'}\n"):
            raise ValueError("remote worktree Git directory has a different owner")
    return target, wt_id
@contextmanager
def checked_worktree(req: dict[str, Any]) -> Iterator[int]:
    with repository(req) as (tree, root_fd), directory((".worktrees", tree.name), root_fd) as fd:
        target, _ = worktree_gitdir(tree, root_fd, fd); os.fchdir(fd)
        paths = git("rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir",
                    "--git-common-dir").split("\n")
        if paths != [str(tree), str(target), str(tree.parents[1] / ".git")]:
            raise ValueError("remote worktree does not belong to the approved checkout")
        yield fd
def read_pointer(parent: int, name: str = ".git") -> bytes:
    try: mode = os.lstat(name, dir_fd=parent).st_mode
    except FileNotFoundError as error: raise ValueError("missing worktree Git pointer") from error
    if not stat.S_ISREG(mode): raise ValueError("worktree Git pointer must be a regular file")
    with regular_file(parent, name) as source:
        if len(data := source.read(4097)) > 4096: raise ValueError("oversized worktree Git pointer")
    return data
def checkout_target(payload: dict[str, Any], base: str) -> tuple[str, str | None]:
    if git("rev-parse", "--verify", f"{base}^{{commit}}", check=False) != base:
        raise ValueError("approved base must be a Git commit")
    if (candidate := verify_candidate(base, payload["role"], payload["candidate"])) is None:
        return base, branch_ref(payload["branch"])
    if payload["branch"] is None: return candidate, None
    raise ValueError("expected a builder branch or a detached review candidate")
def bootstrap_blob(base: str, builder: bool) -> bytes | None:
    row = git("--literal-pathspecs", "ls-tree", "-rz", base, "--", BOOTSTRAP)
    meta, _, raw = row.partition("\t")
    if row and (raw != f"{BOOTSTRAP}\0" or not meta.startswith(("100644 blob ", "100755 blob "))):
        raise ValueError("bootstrap script must be a regular Git blob")
    return git_bytes("cat-file", "blob", f"{base}:{BOOTSTRAP}") if row and builder else None
def worktrees() -> list[dict[str, str]]:
    rows = git("worktree", "list", "--porcelain", "-z").split("\0\0")
    return [{key: value for line in row.split("\0") if line
             for key, _, value in [line.partition(" ")]} for row in rows if row]
def find_worktree(tree: Path) -> dict[str, str] | None:
    return next((entry for entry in worktrees() if entry.get("worktree") == str(tree)), None)
def ref_exists(ref: str) -> bool:
    for args in (("show-ref", "--verify", "-q", ref), ("symbolic-ref", "--no-recurse", "-q", ref)):
        result = run(["git", "--no-replace-objects", *args], GIT_ENV)
        if result.returncode == 0: return True
        if result.returncode != 1: result.check_returncode()
    return False
def worktree_exists(root_fd: int, name: str) -> bool:
    with suppress(FileNotFoundError), directory((".worktrees",), root_fd) as parent:
        if not stat.S_ISDIR(os.lstat(name, dir_fd=parent).st_mode):
            raise ValueError("remote worktree must be a directory")
        return True
    return False
@contextmanager
def lock_dir(fd: int) -> Iterator[None]:
    while True:
        try: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB); break
        except BlockingIOError:
            if deadline is not None and time.monotonic() >= deadline:
                raise ValueError("timed out waiting for the remote worktree lock") from None
            time.sleep(0.02)
    try: yield
    finally:
        try: fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError as error:
            raise RuntimeError("failed to release remote worktree lock") from error
def drop_metadata(root_fd: int, tree: Path) -> None:
    expected = os.fsencode(f"{tree / '.git'}\n")
    with ExitStack() as dirs:
        try: wts = dirs.enter_context(directory((".git", "worktrees"), root_fd))
        except FileNotFoundError: return
        for name in os.listdir(wts):
            matched = False
            with suppress(OSError, ValueError), directory((name,), wts) as meta:
                matched = read_pointer(meta, "gitdir") == expected
            if matched: shutil.rmtree(name, dir_fd=wts)
def rollback_entry(tree: Path, ref: str | None, created: bool) -> dict[str, str] | None:
    entries, wt = worktrees(), str(tree); matched = [f for f in entries if f.get("worktree") == wt]
    if ref and any(f.get("worktree") != wt and f.get("branch") == ref for f in entries):
        raise RuntimeError("remote bootstrap rollback found moved branch")
    if len(matched) > 1: raise RuntimeError("remote bootstrap rollback found duplicate worktree")
    entry = matched[0] if matched else None
    bad_new = created and (entry is None or entry.get("branch") != ref or "locked" in entry)
    bad_old = (not created and entry is not None and (entry.get("branch") not in (None, ref)
               or entry.get("locked", "initializing") != "initializing"))
    if bad_new or bad_old: raise RuntimeError("remote bootstrap rollback found a foreign worktree")
    return entry
def rollback_worktree(tree: Path, root_fd: int, ref: str | None, expected: str,
                      *, created: bool | tuple[int, int] = False) -> None:
    global deadline
    try:
        os.fchdir(root_fd); deadline = time.monotonic() + 10
        with lock_dir(root_fd) if created else nullcontext():
            entry = rollback_entry(tree, ref, bool(created)); owner: tuple[int, int] | None = None
            if (exists := worktree_exists(root_fd, tree.name)) or created:
                if entry is None: raise ValueError("remote worktree is not registered")
                _, owner = worktree_gitdir(tree, root_fd, None, created)
            if not created and entry and "locked" in entry: git("worktree", "unlock", str(tree))
            if ref is not None and ref_exists(ref):
                head = entry.get("HEAD", "") if entry and entry.get("branch") == ref else expected
                git("update-ref", "--no-deref", "-d", ref, head if head.strip("0") else expected)
            if exists:
                git("worktree", "remove", "--force", str(tree), check=False)
                if worktree_exists(root_fd, tree.name):
                    with directory((".worktrees",), root_fd) as parent:
                        if ((st := os.lstat(tree.name, dir_fd=parent)).st_dev, st.st_ino) != owner:
                            raise ValueError("remote worktree was replaced")
                        shutil.rmtree(tree.name, dir_fd=parent)
            drop_metadata(root_fd, tree)
            if (find_worktree(tree) is not None or worktree_exists(root_fd, tree.name)
                    or (ref is not None and ref_exists(ref))):
                raise RuntimeError("remote worktree or branch remains after rollback")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError("remote bootstrap rollback failed") from error
def bootstrap_worktree(payload: dict[str, Any]) -> dict[str, Any]:
    with repository(payload) as (tree, root_fd):
        target, ref = checkout_target(payload, base := full_sha(payload["approved_base"]))
        script = bootstrap_blob(base, ref is not None); created: tuple[int, int] | None = None
        try:
            with lock_dir(root_fd):
                with suppress(FileExistsError): os.mkdir(".worktrees", 0o700, dir_fd=root_fd)
                if (find_worktree(tree) is not None or (ref is not None and ref_exists(ref))
                        or worktree_exists(root_fd, tree.name)):
                    raise ValueError("remote worktree or branch already exists")
                options = ["-b", ref.removeprefix("refs/heads/")] if ref else ["--detach"]
                try:
                    git("worktree", "add", *options, str(tree), target)
                    with directory((".worktrees", tree.name), root_fd) as fd:
                        created = ((st := os.fstat(fd)).st_dev, st.st_ino)
                except BaseException:
                    if created is None: rollback_worktree(tree, root_fd, ref, target)
                    raise
            if script is not None:
                with directory((".worktrees", tree.name), root_fd) as fd:
                    worktree_gitdir(tree, root_fd, fd, False if created is None else created)
                    verify_file(fd, BOOTSTRAP, hashlib.sha256(script).hexdigest()); os.fchdir(fd)
                    run(["bash", "-s", "--", str(tree)], worker_env(tree),
                        payload.get("timeout", 120), script).check_returncode()
        except BaseException:
            if created is not None: rollback_worktree(tree, root_fd, ref, target, created=created)
            raise
    return dict(head=target)
def require_clean_head(expected: str, ref: str | None) -> None:
    if any(r and not r.startswith("H ") for r in git("ls-files", "-v", "-z").split("\0")):
        raise ValueError("worktree index has assume-unchanged or skip-worktree entries")
    if git("status", "--porcelain", "-uall"): raise ValueError("remote working tree is not clean")
    symbolic = run(["git", "symbolic-ref", "--no-recurse", "-q", "HEAD"], GIT_ENV)
    matches = (symbolic.returncode == 1 if ref is None else
               symbolic.returncode == 0 and symbolic.stdout == os.fsencode(f"{ref}\n")
               and run(["git", "symbolic-ref", "--no-recurse", "-q", ref], GIT_ENV).returncode == 1)
    if git("rev-parse", "--verify", "HEAD") != expected or not matches:
        raise ValueError("remote HEAD differs from the expected worktree checkout")
def verify_checkout(payload: dict[str, Any]) -> dict[str, Any]:
    base = full_sha(payload["approved_base"])
    with checked_worktree(payload) as fd:
        if fresh := payload["action"] == "freshness_check":
            origin_urls()
            if git("ls-remote", "origin", "refs/heads/main") != f"{base}\trefs/heads/main":
                raise ValueError("upstream main differs from the approved base")
        target, ref = checkout_target(payload, base)
        require_clean_head(target, ref); verify_docs(payload, fd, target)
    return dict(head=target, upstream_main=base) if fresh else dict(head=target)
def stream_bundle(base: str, candidate: str, ref: str) -> None:
    with tempfile.TemporaryDirectory() as name:
        location = Path(name) / "candidate.bundle"
        git("bundle", "create", str(location), f"{base}..{ref}")
        if git("bundle", "list-heads", str(location)) != f"{candidate} {ref}":
            raise ValueError("bundle branch moved during publication")
        if not 0 < location.stat().st_size <= MAX_FILE_BYTES:
            raise ValueError("invalid candidate bundle size")
        with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as archive:
            archive.add(location, arcname=location.name)
def require_commit(base: str) -> str:
    if git("rev-parse", "--verify", f"{base}^{{commit}}", check=False) != base:
        raise ValueError("approved base must be a Git commit")
    return base
def push_target_config(target: str) -> tuple[str, tuple[str, ...]]:
    nonce = f"publish-{os.urandom(12).hex()}"
    cfg = ("-c", f"remote.{nonce}.url={target}", "-c", f"remote.{nonce}.pushurl={target}")
    if origin_urls(*cfg)[1] != [target]:
        raise ValueError("origin push URL changed under publication config")
    remotes = git(*cfg, "config", "--null", "--get-regexp", r"^remote\.").rstrip("\0").split("\0")
    if any(sep and name.casefold() == target.casefold() for name, sep, _ in (
           r.split("\n", 1)[0].removeprefix("remote.").rpartition(".") for r in remotes)):
        raise ValueError("push URL must not shadow a configured Git remote")
    resolved = [line.split("\t", 1)[1].removesuffix(" (push)")
                for line in git(*cfg, "remote", "-v").splitlines()
                if line.startswith(f"{nonce}\t") and line.endswith(" (push)")]
    if len(resolved) != 1 or not re.fullmatch(REPO_PATTERN, resolved[0]):
        raise ValueError("resolved push URL must point to EricMG13/credit-os2")
    return nonce, cfg
def publish_candidate(payload: dict[str, Any]) -> dict[str, Any]:
    base = full_sha(payload["approved_base"])
    branch = payload["branch"]
    ref = branch_ref(branch)
    with checked_worktree(payload) as fd:
        _, push_urls = origin_urls()
        base = require_commit(base)
        candidate = full_sha(git("rev-parse", "--verify", "HEAD^{commit}"))
        require_clean_head(candidate, ref)
        git("merge-base", "--is-ancestor", base, candidate)
        if candidate == base:
            raise ValueError("candidate has no commits beyond approved base")
        verify_docs(payload, fd, candidate)
        if payload["action"] == "stream_bundle":
            stream_bundle(base, candidate, ref)
        else:
            if len(push_urls) != 1:
                raise ValueError("branch push requires exactly one approved origin push URL")
            nonce, push_cfg = push_target_config(push_urls[0])
            refspec = f"{candidate}:{ref}"
            result = git(*push_cfg, "push", "--porcelain", "--atomic", "--no-follow-tags",
                         "--recurse-submodules=no", "--no-verify",
                         f"--force-with-lease={ref}:", nonce, refspec)
            pushes = [line for line in result.splitlines() if line[1:2] == "\t"]
            if len(pushes) != 1 or not pushes[0].startswith(f"*\t{refspec}\t"):
                raise ValueError("remote push did not create the expected candidate branch")
    return dict(candidate=candidate, branch=branch)
def registered_worktree(tree: Path, ref: str | None) -> tuple[bool, str | None]:
    found, head = False, None
    for fields in worktrees():
        branch = fields.get("branch")
        if fields.get("worktree") == str(tree):
            found = True
            if "locked" in fields: raise ValueError("remote worktree is locked")
            if ref is None and (branch is not None or "detached" not in fields):
                raise ValueError("remote worktree is attached to a branch")
            if ref is not None:
                if branch != ref: raise ValueError("worktree does not own the requested branch")
                head = sha if (sha := full_sha(fields["HEAD"])).strip("0") else None
        elif ref is not None and branch == ref:
            raise ValueError("requested branch is checked out in another worktree")
    return found, head
def prune_worktree(payload: dict[str, Any]) -> dict[str, Any]:
    ref = branch_ref(branch) if (branch := payload["branch"]) is not None else None
    with repository(payload) as (tree, root_fd), lock_dir(root_fd):
        (found, head), exists = registered_worktree(tree, ref), worktree_exists(root_fd, tree.name)
        if not found:
            if exists or (ref is not None and ref_exists(ref)):
                raise ValueError("remote worktree is not registered for the requested branch")
            return {}
        if exists: worktree_gitdir(tree, root_fd)
        if ref and head is None and ref_exists(ref): raise ValueError("remote branch is a symref")
        if ref and head: git("update-ref", "--no-deref", "-d", ref, head)
        if exists: git("worktree", "remove", "--force", str(tree))
        drop_metadata(root_fd, tree)
        if find_worktree(tree) is not None or (ref is not None and ref_exists(ref)):
            raise ValueError("remote worktree is still registered after prune")
    return {}
def _checkout_root(path: Path) -> Path | None:
    return next((p for p in (*reversed(path.parents), path) if os.path.lexists(p / ".git")), None)
def worker_env(cwd: Path) -> dict[str, str]:
    return dict({k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
                XLOOP_CHILD="1", PWD=str(cwd))
def gemini_command(payload: dict[str, Any], scratch: Path) -> list[str]:
    if payload["action"] == "gemini_usage":
        return ["agy", "usage", "--json"]
    prompt, model = payload["prompt"], payload["model"]
    if not isinstance(prompt, str) or "\0" in prompt or len(prompt.encode()) > GEMINI_PROMPT_LIMIT:
        raise ValueError("invalid Gemini review prompt or Linux argv bound exceeded")
    if not isinstance(model, str) or not re.fullmatch(GEMINI_MODEL, model):
        raise ValueError("invalid Gemini model")
    if type(timeout := payload["timeout"]) is not int or timeout < 1:
        raise ValueError("Gemini timeout must be a positive integer")
    schema = scratch / "schema.json"
    schema.write_text(json.dumps(payload["schema"]), encoding="utf-8")
    return ["agy", "-p", prompt, "--output-format", "json", "--json-schema", str(schema),
            "--mode", "plan", "--sandbox", "--print-timeout", f"{timeout}s", "--model", model]
def gemini(payload: dict[str, Any]) -> dict[str, Any]:
    root = repository_root(payload).resolve()
    parent = Path(tempfile.gettempdir()).resolve()
    checkout = _checkout_root(parent)
    if checkout is not None:
        parent = checkout.parent
    if parent.is_relative_to(root):
        parent = root.parent
    with tempfile.TemporaryDirectory(dir=parent) as name:
        scratch = Path(name)
        if scratch.is_relative_to(root) or _checkout_root(scratch) is not None:
            raise ValueError("Gemini must run outside every Git checkout")
        empty = scratch / "empty"
        empty.mkdir()
        os.chdir(empty)
        reply = run(gemini_command(payload, scratch), worker_env(empty), payload["timeout"])
        if payload["action"] == "gemini_review":
            return dict(stdout=base64.b64encode(reply.stdout).decode("ascii"),
                        stderr=base64.b64encode(reply.stderr).decode("ascii"),
                        returncode=reply.returncode)
        reply.check_returncode()
        usage = json.loads(reply.stdout)
        if not isinstance(usage, dict):
            raise ValueError("Gemini usage must return a JSON object")
        return dict(usage=usage)
def interrupt(signum: int, frame: Any) -> None:
    raise HelperInterrupted(f"Codespace helper interrupted by signal {signum}")
handlers: dict[str, Any] = {"echo": lambda p: dict(echo=p), "pre_admission": pre_admission,
    "bootstrap_worktree": bootstrap_worktree, "freshness_check": verify_checkout,
    "verify_reviewer": verify_checkout, "prune_worktree": prune_worktree,
    "publish_builder": publish_candidate, "stream_bundle": publish_candidate,
    "gemini_usage": gemini, "gemini_review": gemini}
action = None
for signum in SIGNALS: signal.signal(signum, interrupt)
try:
    if not isinstance(payload := json.load(sys.stdin), dict):
        raise ValueError("expected a JSON request object")
    action = payload.get("action")
    if type(timeout := payload.get("timeout", 120)) is not int or timeout < 1:
        raise ValueError("Codespace timeout must be a positive integer")
    deadline = time.monotonic() + timeout
    if action == "stream_artifacts":
        stream_artifacts(payload)
        sys.exit(0)
    if action not in handlers: raise ValueError("unknown Codespace helper action")
    response = handlers[action](payload)
    if action == "stream_bundle":
        sys.exit(0)
except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError,
        ValueError, KeyError, TypeError, tarfile.TarError) as error:
    detail = (f"{error.cmd[0]} exited {error.returncode}"
              if isinstance(error, subprocess.CalledProcessError)
              else f"{error.cmd[0]} exceeded its timeout"
              if isinstance(error, subprocess.TimeoutExpired) else str(error))
    output = sys.stderr if action in ("stream_artifacts", "stream_bundle") else sys.stdout
    print(json.dumps({"ok": False, "error": detail}), file=output)
    sys.exit(1)
print(json.dumps({**response, "ok": True}))
"""
)
CONST_B64_HELPER = base64.b64encode(REMOTE_HELPER_SOURCE.encode()).decode("ascii")
REMOTE_HELPER_CMD = shlex.join(
    ["python3", "-c", "import base64,sys;exec(base64.b64decode(sys.argv[1]))", CONST_B64_HELPER]
)


def build_ssh_codex_argv(codespace: str) -> list[str]:
    command = "env XLOOP_CHILD=1 codex app-server --listen stdio://"
    return ["gh", "codespace", "ssh", "-c", validate_codespace_name(codespace), "--", command]


def build_ssh_helper_argv(codespace: str) -> list[str]:
    host = validate_codespace_name(codespace)
    return ["gh", "codespace", "ssh", "-c", host, "--", REMOTE_HELPER_CMD]


def _same_path(first: Path, second: Path) -> bool:
    return first == second or (first.exists() and second.exists() and first.samefile(second))


def _tracked_document(path: Path, root: Path, worktrees: set[Path]) -> str | None:
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError("approved document must have an absolute path without traversal")
    # Keep each checkout's outermost alias so an internal symlink stays in the checked path.
    matches = {wt: parent for parent in path.parents for wt in worktrees if _same_path(parent, wt)}
    if not matches:
        resolved = path.resolve()
        if path.is_symlink() or any(
            _same_path(part, wt) for part in (resolved, *resolved.parents) for wt in worktrees
        ):
            raise ValueError("external approved document aliases a checkout or is a symlink")
        return None
    checkout = max(matches, key=lambda wt: len(matches[wt].parts))
    if checkout != root:
        raise ValueError("approved document belongs to another worktree")
    if (ancestor := matches[checkout]).is_symlink():
        raise ValueError("approved document uses a symlink to the checkout")
    rel = path.relative_to(ancestor)
    if any(not (root / part).is_dir(follow_symlinks=False) for part in reversed(rel.parents)):
        raise ValueError("approved document parent must be a real directory")
    if not (root / rel).is_file(follow_symlinks=False):
        raise ValueError("approved document must be a regular file")
    return rel.as_posix()


def _normalize_digest(digest: str) -> str:
    if not re.fullmatch(_DIGEST_PATTERN, digest):
        raise ValueError("invalid approved document digest")
    return digest.lower()


def _git_local(cwd: Path, *args: str, timeout: int = 30) -> str:
    if (executable := shutil.which("git")) is None:
        raise ValueError("git is required for Codespace Git operations")
    env = {k: v for k, v in os.environ.items() if k not in _GIT_ENV_KEYS.split()}
    env.update(GIT_CONFIG_NOSYSTEM="0", LC_ALL="C")
    argv = [executable, "--no-replace-objects", "--literal-pathspecs", "-C", str(cwd), *args]
    raw, code, err = _bounded_ssh_reply(argv, "", None, timeout, env)
    if code:
        raise subprocess.CalledProcessError(code, argv, raw, err)
    return os.fsdecode(raw)


def classify_approved_documents(
    coordinator: Path, approved_base: str, documents: Mapping[Path, str]
) -> tuple[dict[str, str], dict[Path, str]]:
    if not re.fullmatch(_SHA_PATTERN, approved_base):
        raise ValueError("approved base must be a full Git object ID")
    root = coordinator.resolve()

    def git(*args: str, cwd: Path = root) -> str:
        return _git_local(cwd, *args, timeout=10)

    try:
        top = Path(git("rev-parse", "--show-toplevel").removesuffix("\n"))
    except subprocess.CalledProcessError as error:
        raise ValueError("coordinator must be a Git checkout") from error
    if not _same_path(top, root):
        raise ValueError("coordinator must be the checkout root")
    rows = git("worktree", "list", "--porcelain", "-z").split("\0")
    prefix = "worktree "
    paths = (Path(row.removeprefix(prefix)).resolve() for row in rows if row.startswith(prefix))
    worktrees = {root} | {wt for wt in paths if not _same_path(wt, root)}
    tracked: dict[str, str] = {}
    external: dict[Path, str] = {}
    for path, digest in documents.items():
        digest = _normalize_digest(digest)
        if (rel := _tracked_document(path, root, worktrees)) is None:
            parents = path.resolve().parents
            if any(os.path.lexists(parent / ".git") for parent in parents):
                raise ValueError("external approved document belongs to another Git checkout")
            probe_dir = next(parent for parent in parents if parent.is_dir())
            try:
                git("rev-parse", "--git-dir", cwd=probe_dir)
            except subprocess.CalledProcessError as error:
                stderr = os.fsdecode(error.stderr or b"").lower()
                if error.returncode == 128 and "not a git repository" in stderr:
                    external[path] = digest
                    continue
                detail = "unable to verify external approved document is outside Git"
                raise ValueError(detail) from error
            raise ValueError("external approved document belongs to another Git checkout")
        entry, _, name = git("ls-tree", "-rz", approved_base.lower(), "--", rel).partition("\t")
        if name != f"{rel}\0" or not entry.startswith(("100644 blob ", "100755 blob ")):
            raise ValueError(f"approved document is not a regular Git blob at the base: {rel}")
        if tracked.setdefault(rel, digest) != digest:
            raise ValueError(f"conflicting approved document digests: {rel}")
    return tracked, external


def _verified_response(result: SshResult, request: Mapping[str, Any]) -> dict[str, str | list[str]]:
    try:
        data = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise ValueError(f"Codespace helper returned invalid JSON ({result.returncode})") from error
    is_object = isinstance(data, dict)
    if not is_object or result.returncode or data.get("ok") is not True:
        detail = data.get("error", result.returncode) if is_object else "expected object"
        raise ValueError(f"Codespace pre-admission failed: {detail}")
    expected = {key: request[key] for key in ("candidate", "tracked_docs")}
    expected["origin_main"] = request["approved_base"]
    if any(key not in data or data[key] != value for key, value in expected.items()):
        raise ValueError("Codespace evidence differs from the approved request")
    if (fetch_urls := _verify_urls(data.get("fetch_urls"), "fetch"))[0] != data.get("fetch_url"):
        raise ValueError("Codespace fetch URL differs from its URL list")
    push_urls = _verify_urls(data.get("push_urls"), "push")
    return {"fetch_url": fetch_urls[0], "fetch_urls": fetch_urls, "push_urls": push_urls}


def collect_pre_admission_evidence(  # noqa: PLR0913 - preserve the approved dispatch interface
    codespace: str,
    remote_root: RemotePath,
    approved_base: str,
    worktree: RemotePath,
    *,
    role: str,
    candidate: str | None,
    tracked_docs: Mapping[str, str],
    run: str | None = None,
    attempt: str | None = None,
    runner: Callable[..., SshResult] = subprocess.run,
    timeout: int = 120,
) -> dict[str, Any]:
    """Perform the SSH checks before the caller opens a ledger write transaction."""
    argv = build_ssh_helper_argv(codespace)
    root = validate_remote_root(remote_root)
    raw, tree = str(worktree), PurePosixPath(worktree)
    valid_leaf = re.fullmatch(_WORKTREE_LEAF, tree.name)
    if str(tree) != raw or tree.parent != root / ".worktrees" or not valid_leaf:
        raise ValueError("worktree must be a direct child of the remote .worktrees directory")
    if not re.fullmatch(_SHA_PATTERN, approved_base):
        raise ValueError("approved base must be a full Git object ID")
    if role not in {"builder", "reviewer"} or (candidate is not None) != (role == "reviewer"):
        raise ValueError("only a reviewer must supply a candidate SHA")
    if candidate is not None and not re.fullmatch(_SHA_PATTERN, candidate):
        raise ValueError("candidate must be a full Git object ID")
    request: dict[str, Any] = {"remote_root": str(root), "worktree": str(tree), "role": role}
    request["approved_base"] = approved_base.lower()
    request["candidate"] = candidate.lower() if candidate is not None else None
    request["tracked_docs"] = {name: _normalize_digest(sha) for name, sha in tracked_docs.items()}
    evidence: dict[str, Any] = dict(environment="gh-codespace", codespace=codespace, **request)
    if run is not None or attempt is not None:
        if run is None or attempt is None:
            raise ValueError("run and attempt must be supplied together")
        if tree != derive_remote_worktree(root, run, attempt):
            raise ValueError("worktree differs from the path derived from run and attempt")
        evidence.update(run=run, attempt=attempt)
    body = json.dumps({"action": "pre_admission", **request})
    result = runner(argv, input=body, text=True, capture_output=True, check=False, timeout=timeout)
    evidence.update(_verified_response(result, request))
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode())
    return {**evidence, "pre_admission_digest": digest.hexdigest()}


def _read_tar_members(
    payload: bytes, *, allowed_subpaths: Sequence[PurePosixPath] | None = None
) -> dict[PurePosixPath, memoryview]:
    files: dict[PurePosixPath, tuple[PurePosixPath, memoryview]] = {}
    total = 0
    view = memoryview(payload)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as archive:
        for member in archive:
            if not member.isfile() or member.sparse is not None:
                raise ValueError("artifact archive must contain only regular files")
            path = _artifact_path(member.name)
            if allowed_subpaths is not None and not any(map(path.is_relative_to, allowed_subpaths)):
                raise ValueError("artifact lies outside requested subpaths")
            if path.suffix.lower() not in ALLOWED_ARTIFACT_EXTENSIONS:
                raise ValueError("disallowed artifact extension")
            remaining = min(MAX_ARTIFACT_FILE_BYTES, MAX_ARTIFACT_TOTAL_BYTES - total)
            if not 0 <= member.size <= remaining or len(files) >= MAX_ARTIFACT_FILES:
                raise ValueError("artifact archive exceeds size or file count limit")
            total += member.size
            # Staging may be on a case-insensitive, Unicode-normalizing filesystem.
            key = PurePosixPath(unicodedata.normalize("NFD", member.name.casefold()))
            if any(key.is_relative_to(other) or other.is_relative_to(key) for other in files):
                raise ValueError("duplicate or colliding artifact path")
            data = view[member.offset_data : member.offset_data + member.size]
            if len(data) != member.size:
                raise ValueError("artifact size differs from its tar header")
            files[key] = path, data
        end = view[archive.offset :]
        if len(end) < 2 * tarfile.BLOCKSIZE or any(end):
            raise ValueError("artifact archive is truncated or has trailing data")
    return dict(files.values())


def _validate_staging_parent(staging_parent: Path) -> None:
    parent = staging_parent.absolute()
    if not parent.is_dir(follow_symlinks=False) or any(p.is_symlink() for p in parent.parents):
        raise ValueError("invalid staging directory or symlinked ancestors")


def extract_bounded_tar_bytes(
    payload: bytes, staging_parent: Path, *, allowed_subpaths: Sequence[PurePosixPath] | None = None
) -> Path:
    if len(payload) > MAX_TAR_STREAM_BYTES:
        raise ValueError("artifact tar exceeds stream limit")
    files = _read_tar_members(payload, allowed_subpaths=allowed_subpaths)
    return _stage_tar_files(files, staging_parent)


def _stage_tar_files(files: Mapping[PurePosixPath, memoryview], staging_parent: Path) -> Path:
    _validate_staging_parent(staging_parent)
    destination = Path(tempfile.mkdtemp(dir=staging_parent))
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    try:
        for path, data in files.items():
            with ExitStack() as fds:
                parent = os.open(destination, directory)
                fds.callback(os.close, parent)
                for part in path.parts[:-1]:
                    with suppress(FileExistsError):
                        os.mkdir(part, 0o700, dir_fd=parent)
                    parent = os.open(part, directory, dir_fd=parent)
                    fds.callback(os.close, parent)
                with os.fdopen(os.open(path.name, flags, 0o600, dir_fd=parent), "wb") as target:
                    target.write(data)
    except BaseException:
        shutil.rmtree(destination)
        raise
    return destination


def _full_sha(sha: str) -> str:
    if not re.fullmatch(_SHA_PATTERN, sha):
        raise ValueError("expected a full Git object ID")
    return sha.lower()


class _CandidateRequest(typing.TypedDict):
    run: str
    attempt: str
    approved_base: str
    expected_candidate: str
    branch: str


def _local_git_runner(repo: Path, timeout: int | None) -> Callable[..., str]:
    if timeout is None:
        return lambda *args, cleanup=False: _git_local(repo, *args)
    if type(timeout) is not int:
        raise TypeError("invalid Codespace timeout")
    if timeout < 1:
        raise ValueError("invalid Codespace timeout")
    stop = time.monotonic() + timeout

    def run(*args: str, cleanup: bool = False) -> str:
        if cleanup:
            return _git_local(repo, *args, timeout=min(timeout, 5))
        if (left := stop - time.monotonic()) <= 0:
            raise subprocess.TimeoutExpired(["git", *args], timeout)
        return _git_local(repo, *args, timeout=max(1, math.ceil(left)))

    return run


def _fetch_candidate(
    repo: Path,
    request: _CandidateRequest,
    bundle: Path | None = None,
    *,
    timeout: int | None = None,
) -> str:
    if request.keys() != _CandidateRequest.__required_keys__:
        raise TypeError("candidate request must contain the approved fields")
    git = _local_git_runner(repo, timeout)
    source_ref = _branch_ref(request["branch"])
    base, expected = map(_full_sha, (request["approved_base"], request["expected_candidate"]))
    run, attempt = request["run"], request["attempt"]
    ref = f"refs/dev-candidates/{_validate_token(run)}/{_validate_token(attempt)}"
    location = "origin" if bundle is None else str(bundle.absolute())
    if bundle is not None:
        if not bundle.is_file(follow_symlinks=False):
            raise ValueError("candidate bundle must be a regular file")
        git("bundle", "verify", location)
        heads = git("bundle", "list-heads", location).splitlines()
        if f"{expected} {source_ref}" not in heads:
            raise ValueError("bundle branch differs from the expected candidate")
    tmp_ref = f"refs/dev-candidates-tmp/{secrets.token_hex(16)}"
    flags = ("--no-tags", "--no-write-fetch-head", "--refmap=")
    try:
        git("fetch", *flags, location, f"{source_ref}:{tmp_ref}")
        if git("rev-parse", "--verify", tmp_ref).strip() != expected:
            raise ValueError("imported ref differs from the expected candidate")
        if git("cat-file", "-t", expected).strip() != "commit":
            raise ValueError("candidate object must be a Git commit")
        git("merge-base", "--is-ancestor", base, expected)
        git("rev-parse", "--verify", f"{expected}^{{tree}}")
        try:
            git("symbolic-ref", "-q", ref)
        except subprocess.CalledProcessError as probe:
            if probe.returncode != 1:
                raise
        else:
            raise ValueError("candidate ref already exists as a symbolic ref")
        git("update-ref", "--no-deref", ref, expected, "")
    except BaseException as primary:
        try:
            git("update-ref", "-d", tmp_ref, cleanup=True)
        except (subprocess.SubprocessError, OSError, ValueError, RuntimeError) as cleanup:
            primary.add_note(f"failed to delete {tmp_ref}: {cleanup}")
        raise
    git("update-ref", "-d", tmp_ref, cleanup=True)
    return expected


def import_staged_bundle(
    coordinator: Path,
    bundle: Path,
    *,
    timeout: int | None = None,
    **request: typing.Unpack[_CandidateRequest],
) -> str:
    return _fetch_candidate(coordinator, request, Path(bundle), timeout=timeout)


def build_atomic_create_push_argv(candidate: str, branch: str) -> list[str]:
    ref = _branch_ref(branch)
    lease = f"--force-with-lease={ref}:"
    return ["git", "push", "--atomic", lease, "origin", f"{_full_sha(candidate)}:{ref}"]


def fetch_pushed_candidate(
    coordinator: Path, *, timeout: int | None = None, **request: typing.Unpack[_CandidateRequest]
) -> str:
    return _fetch_candidate(coordinator, request, timeout=timeout)


_WAIT = os.WEXITED | os.WNOHANG | os.WNOWAIT


def _append_ssh_stdout(out: bytearray, chunk: bytes, limit: int | None) -> None:
    if limit is not None and len(out) + len(chunk) > limit:
        raise ValueError("Codespace artifact reply exceeds wire limit")
    out.extend(chunk)


def _drain_pipes(
    out_pipe: typing.IO[bytes], err_pipe: typing.IO[bytes], limit: int | None, stop: float
) -> tuple[bytes, bytes]:
    out, err = bytearray(), bytearray()
    try:
        with selectors.DefaultSelector() as sel:
            for pipe, is_out in ((out_pipe, True), (err_pipe, False)):
                os.set_blocking(pipe.fileno(), False)
                sel.register(pipe, selectors.EVENT_READ, (pipe, is_out))
            while sel.get_map():
                if (left := stop - time.monotonic()) <= 0:
                    raise TimeoutError
                for key, _ in sel.select(min(left, 0.05)):
                    pipe, is_out = key.data
                    cap = 65536 if not is_out or limit is None else min(65536, limit + 1 - len(out))
                    with suppress(BlockingIOError):
                        if not (chunk := os.read(key.fd, cap)):
                            sel.unregister(pipe)
                            pipe.close()
                        elif is_out:
                            _append_ssh_stdout(out, chunk, limit)
                        elif len(err) < 4096:
                            err.extend(chunk[: 4096 - len(err)])
    finally:
        out_pipe.close()
        err_pipe.close()
    return bytes(out), bytes(err)


@cache
def _darwin_proc_listpids() -> Callable[[int, int, Any, int], int]:
    list_pids = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True).proc_listpids
    list_pids.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int]
    list_pids.restype = ctypes.c_int
    return typing.cast(Callable[[int, int, Any, int], int], list_pids)


def _darwin_sole_exited_leader(pid: int) -> bool:
    if sys.platform != "darwin":
        return False
    deadline = time.monotonic() + 0.2
    try:
        # A leader in P_LEXIT may still be transitioning to SZOMB (still on pg_members).
        while os.waitid(os.P_PID, pid, _WAIT) is None:
            if (remaining := deadline - time.monotonic()) <= 0:
                return False
            time.sleep(min(0.02, remaining))
        pids = (ctypes.c_int * 64)()
        ctypes.set_errno(0)
        size = _darwin_proc_listpids()(2, pid, pids, ctypes.sizeof(pids))  # PROC_PGRP_ONLY
    except (OSError, AttributeError, ctypes.ArgumentError):
        return False
    count, trailing = divmod(size, ctypes.sizeof(ctypes.c_int))
    valid = not ctypes.get_errno() and not trailing and 0 < size < ctypes.sizeof(pids)
    return valid and list(pids[:count]) == [pid]


def _reap_ssh_child(child: subprocess.Popen[bytes]) -> int:
    # Keep the leader unreaped so its PID cannot be reused before killpg.
    try:
        os.waitid(os.P_PID, child.pid, _WAIT)
    except ChildProcessError as error:
        raise RuntimeError("lost Codespace SSH process group leader") from error
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        if not _darwin_sole_exited_leader(child.pid):
            with suppress(ChildProcessError):
                child.poll()
            raise
    try:
        return child.wait(timeout=5)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Codespace child did not exit within cleanup timeout") from error


def _bounded_ssh_reply(
    argv: list[str],
    body: str,
    limit: int | None,
    timeout: int,
    env: Mapping[str, str] | None = None,
) -> tuple[bytes, int, bytes]:
    if signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
        raise RuntimeError("cannot track Codespace child process with SIGCHLD ignored")
    pipe, stop = subprocess.PIPE, time.monotonic() + timeout
    owned = primary_failed = True
    with tempfile.TemporaryFile() if body else nullcontext(subprocess.DEVNULL) as source:
        if not isinstance(source, int):
            source.write(body.encode("utf-8"))
            source.seek(0)
        child = subprocess.Popen(
            argv, env=env, stdin=source, stdout=pipe, stderr=pipe, start_new_session=True
        )
        try:
            if child.stdout is None or child.stderr is None:
                raise RuntimeError("Codespace SSH pipes are unavailable")
            out, err = _drain_pipes(child.stdout, child.stderr, limit, stop)
            while os.waitid(os.P_PID, child.pid, _WAIT) is None:
                if time.monotonic() >= stop:
                    raise TimeoutError
                time.sleep(0.02)
            primary_failed = False
        except TimeoutError as error:
            raise subprocess.TimeoutExpired(argv, timeout) from error
        except ChildProcessError as error:
            owned = False
            raise RuntimeError("lost Codespace SSH process group leader") from error
        finally:
            primary = sys.exception() if primary_failed else None
            try:
                if owned:
                    code = _reap_ssh_child(child)
            except (OSError, RuntimeError) as cleanup:
                if primary is None:
                    raise
                primary.add_note(f"Codespace cleanup {type(cleanup).__name__}: {cleanup}")
    return out, code, err


def _helper_reply(
    codespace: str, request: Mapping[str, Any], timeout: int, limit: int
) -> tuple[bytes, int, bytes]:
    if type(timeout) is not int or timeout < 1:
        raise (TypeError if type(timeout) is not int else ValueError)("invalid Codespace timeout")
    grace = {"bootstrap_worktree": 15, "gemini_review": 10, "gemini_usage": 10}
    wire = timeout + grace.get(request["action"], 5)
    body = json.dumps({**request, "timeout": timeout})
    return _bounded_ssh_reply(build_ssh_helper_argv(codespace), body, limit, wire)


class RemoteHelperError(ValueError):
    """The remote helper returned a definitive failure after cleanup."""


def _operation(codespace: str, request: Mapping[str, Any], timeout: int) -> dict[str, Any]:
    stdout, code, stderr = _helper_reply(codespace, request, timeout, MAX_TAR_STREAM_BYTES)
    description = f"Codespace {request['action']} failed ({code})"
    detail = stderr[:4096].decode(errors="replace").strip()
    try:
        result = json.loads(stdout)
    except ValueError as error:
        raise ValueError(f"{description}: invalid JSON. {detail}") from error
    err = result.get("error") if isinstance(result, dict) and result.get("ok") is False else None
    if code == 1 and isinstance(err, str):
        raise RemoteHelperError(f"{description}: {err}")
    if code or not isinstance(result, dict) or result.pop("ok", None) is not True:
        raise ValueError(f"{description}: invalid helper reply. {detail}")
    return result


def _worktree_request(action: str, remote_root: RemotePath, worktree: RemotePath) -> dict[str, Any]:
    root, tree = validate_remote_root(remote_root), str(worktree)
    if not re.fullmatch(f"{re.escape(str(root / '.worktrees'))}/{_WORKTREE_LEAF}", tree):
        raise ValueError("worktree must be a direct child of the remote .worktrees directory")
    return {"action": action, "remote_root": str(root), "worktree": tree}


class _Publication(typing.TypedDict):
    tracked_docs: Mapping[str, str]
    timeout: typing.NotRequired[int]
    publish_mode: str
    staging_parent: typing.NotRequired[Path | None]


class _GeminiReview(typing.TypedDict):
    prompt: str
    schema: Mapping[str, Any]
    model: str
    timeout: int


def _remote_checkout(
    action: str,
    codespace: str,
    remote_root: RemotePath,
    worktree: RemotePath,
    approved_base: str,
    *extra: str,
    **options: Any,
) -> dict[str, Any]:
    need_docs = action != "bootstrap_worktree"
    allowed = {"role", "branch", "candidate", "timeout", *(("tracked_docs",) if need_docs else ())}
    bad_extra = len(extra) > int(action == "verify_reviewer") or (extra and "candidate" in options)
    if set(options) - allowed or "role" not in options or bad_extra:
        raise TypeError("invalid Codespace checkout arguments")
    role, branch = options["role"], options.get("branch")
    if action == "verify_reviewer" and role != "reviewer":
        raise ValueError("verify_remote_reviewer requires role='reviewer'")
    candidate = extra[0] if extra else options.get("candidate")
    if role == "builder" and branch is not None and candidate is None:
        _branch_ref(branch)
    elif role == "reviewer" and candidate is not None and branch is None:
        candidate = _full_sha(candidate)
    else:
        raise ValueError("expected a builder branch or a detached review candidate")
    base = _full_sha(approved_base)
    request = _worktree_request(action, remote_root, worktree)
    request.update(approved_base=base, role=role, branch=branch, candidate=candidate)
    if need_docs:
        if not isinstance(docs := options.get("tracked_docs"), Mapping):
            raise TypeError("tracked_docs mapping is required")
        request["tracked_docs"] = dict(docs)
    result = _operation(codespace, request, options.get("timeout", 120))
    if result.get("head") != (candidate or base):
        raise ValueError("Codespace helper returned an unexpected HEAD")
    if action == "freshness_check" and result.get("upstream_main") != base:
        raise ValueError("Codespace helper returned an unexpected upstream main")
    return result


bootstrap_remote_worktree = partial(_remote_checkout, "bootstrap_worktree")
check_remote_freshness = partial(_remote_checkout, "freshness_check")
verify_remote_reviewer = partial(_remote_checkout, "verify_reviewer", role="reviewer")


def _bundle_stream_error(code: int, stderr: bytes) -> ValueError:
    if code == 1:
        with suppress(ValueError):
            lines = [line for line in stderr.decode("utf-8").splitlines() if line.strip()]
            if lines:
                data = json.loads(lines[-1])
                if (
                    isinstance(data, dict)
                    and data.get("ok") is False
                    and isinstance(detail := data.get("error"), str)
                ):
                    return RemoteHelperError(f"Codespace bundle stream failed: {detail}")
    raw = stderr.decode(errors="replace").strip() or code
    return ValueError(f"Codespace bundle stream failed: {raw}")


def _published_bundle(
    codespace: str, request: Mapping[str, Any], timeout: int, staging_parent: Path, ref: str
) -> dict[str, Any]:
    _validate_staging_parent(staging_parent)
    limit = MAX_ARTIFACT_FILE_BYTES + tarfile.RECORDSIZE
    stdout, code, stderr = _helper_reply(codespace, request, timeout, limit)
    if code:
        raise _bundle_stream_error(code, stderr)
    path = PurePosixPath("candidate.bundle")
    try:
        files = _read_tar_members(stdout, allowed_subpaths=(path,))
    except tarfile.TarError as error:
        raise ValueError("invalid candidate bundle archive") from error
    if files.keys() != {path} or not files[path]:
        raise ValueError("Codespace stream must contain exactly one nonempty candidate bundle")
    bundle = _stage_tar_files(files, staging_parent).absolute() / path
    try:
        heads = _git_local(bundle.parent, "bundle", "list-heads", str(bundle))
        sha, _, actual_ref = heads.removesuffix("\n").partition(" ")
        if actual_ref != ref:
            raise ValueError("bundle must contain exactly the expected candidate branch")
        candidate = _full_sha(sha)
        if candidate == request["approved_base"]:
            raise ValueError("candidate has no commits beyond approved base")
    except subprocess.CalledProcessError as error:
        shutil.rmtree(bundle.parent)
        raise ValueError("invalid candidate bundle") from error
    except BaseException:
        shutil.rmtree(bundle.parent)
        raise
    return {"candidate": candidate, "branch": request["branch"], "bundle": bundle}


def publish_remote_candidate(
    codespace: str,
    remote_root: RemotePath,
    worktree: RemotePath,
    approved_base: str,
    branch: str,
    **options: typing.Unpack[_Publication],
) -> dict[str, Any]:
    mode = options.get("publish_mode")
    extra = ("staging_parent",) if mode != "push_branch" else ()
    allowed = {"publish_mode", "tracked_docs", "timeout", *extra}
    if set(options) - allowed or not {"publish_mode", "tracked_docs"} <= set(options):
        raise TypeError("invalid Codespace publication arguments")
    if not isinstance(docs := options["tracked_docs"], Mapping):
        raise TypeError("tracked_docs mapping is required")
    if mode not in ("bundle_only", "push_branch"):
        raise ValueError("invalid Codespace publication mode")
    ref, timeout = _branch_ref(branch), options.get("timeout", 120)
    action = "stream_bundle" if mode == "bundle_only" else "publish_builder"
    request = _worktree_request(action, remote_root, worktree)
    request.update(
        approved_base=_full_sha(approved_base),
        branch=branch,
        tracked_docs=dict(docs),
    )
    if mode == "bundle_only":
        if (parent := options.get("staging_parent")) is None:
            raise ValueError("bundle publication requires a staging parent")
        return _published_bundle(codespace, request, timeout, parent, ref)
    result = _operation(codespace, request, timeout)
    if result.get("branch") != branch or not isinstance(sha := result.get("candidate"), str):
        raise ValueError("Codespace publication returned invalid candidate evidence")
    candidate = _full_sha(sha)
    if candidate == request["approved_base"]:
        raise ValueError("candidate has no commits beyond approved base")
    return {"candidate": candidate, "branch": branch}


def prune_remote_worktree(
    codespace: str,
    remote_root: RemotePath,
    worktree: RemotePath,
    *,
    branch: str | None = None,
    timeout: int = 120,
) -> None:
    if branch is not None:
        _branch_ref(branch)
    request = _worktree_request("prune_worktree", remote_root, worktree)
    _operation(codespace, dict(request, branch=branch), timeout)


def run_remote_gemini_usage(
    codespace: str, remote_root: RemotePath, *, timeout: int = 30
) -> dict[str, Any]:
    request = {"action": "gemini_usage", "remote_root": str(validate_remote_root(remote_root))}
    result = _operation(codespace, request, timeout).get("usage")
    if isinstance(result, dict):
        return result
    raise ValueError("Codespace helper returned invalid Gemini usage")


def run_remote_gemini_review(
    codespace: str,
    remote_root: RemotePath,
    **options: typing.Unpack[_GeminiReview],
) -> tuple[bytes, bytes, int]:
    if options.keys() != _GeminiReview.__required_keys__:
        raise TypeError("invalid Codespace Gemini review arguments")
    prompt, schema = options["prompt"], options["schema"]
    model, timeout = options["model"], options["timeout"]
    if not (isinstance(prompt, str) and isinstance(schema, Mapping) and isinstance(model, str)):
        raise TypeError("invalid Codespace Gemini review argument types")
    if type(timeout) is not int:
        raise TypeError("Codespace timeout must be an integer")
    if "\0" in prompt or len(prompt.encode()) > _GEMINI_PROMPT_LIMIT:
        raise ValueError(
            f"Gemini prompt exceeds the {_GEMINI_PROMPT_LIMIT}-byte argv bound or contains NUL"
        )
    if not re.fullmatch(_GEMINI_MODEL, model):
        raise ValueError("invalid Gemini model")
    if timeout < 1:
        raise ValueError("Codespace timeout must be positive")
    request = {
        "action": "gemini_review",
        "remote_root": str(validate_remote_root(remote_root)),
        "prompt": prompt,
        "schema": dict(schema),
        "model": model,
    }
    result = _operation(codespace, request, timeout)
    stdout, stderr, code = (result.get(key) for key in ("stdout", "stderr", "returncode"))
    if not isinstance(stdout, str) or not isinstance(stderr, str) or type(code) is not int:
        raise ValueError("Codespace helper returned invalid Gemini review output")
    return base64.b64decode(stdout, validate=True), base64.b64decode(stderr, validate=True), code


def pull_remote_artifacts(  # noqa: PLR0913 - preserve the approved dispatch interface
    codespace: str,
    remote_root: RemotePath,
    worktree: RemotePath,
    subpaths: Sequence[str],
    staging_parent: Path,
    *,
    runner: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
    timeout: int = 120,
) -> Path:
    argv = build_ssh_helper_argv(codespace)
    root, tree = validate_remote_root(remote_root), str(worktree)
    if not re.fullmatch(f"{re.escape(str(root / '.worktrees'))}/{_WORKTREE_LEAF}", tree):
        raise ValueError("worktree must be a direct child of the remote .worktrees directory")
    if isinstance(subpaths, str):
        raise TypeError("artifact subpaths must be a sequence of paths")
    _validate_staging_parent(staging_parent)
    paths = tuple(map(_artifact_path, subpaths))
    request = {"action": "stream_artifacts", "remote_root": str(root), "worktree": tree}
    body = json.dumps({**request, "subpaths": [str(path) for path in paths]})
    if runner is subprocess.run:
        response = _bounded_ssh_reply(argv, body, MAX_TAR_STREAM_BYTES, timeout)
    else:
        result = runner(
            argv, input=body.encode("utf-8"), capture_output=True, check=False, timeout=timeout
        )
        response = result.stdout, result.returncode, result.stderr
    stdout, code, stderr = response
    if code:
        detail = stderr[:4096].decode("utf-8", errors="replace").strip() or code
        raise ValueError(f"Codespace artifact stream failed: {detail}")
    return extract_bounded_tar_bytes(stdout, staging_parent, allowed_subpaths=paths)
