"""Codespace SSH commands and evidence collected before ledger admission."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

SUPPORTED_ENVIRONMENTS: tuple[str, ...] = ("local", "gh-codespace")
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
    + r"""import hashlib, json, os, re, stat, subprocess, sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path, PurePosixPath
from typing import Any
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
GIT_ENV = {k: v for k, v in os.environ.items() if k not in GIT_ENV_KEYS.split()}
GIT_ENV["GIT_CONFIG_NOSYSTEM"] = "0"
def git_bytes(*args: str, check: bool = True) -> bytes:
    return subprocess.run(["git", "--no-replace-objects", *args], env=GIT_ENV,
                          capture_output=True, check=check, shell=False, timeout=60).stdout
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
def pre_admission(payload: dict[str, Any]) -> dict[str, Any]:
    raw = payload["remote_root"]
    if str(root := Path(raw)) != raw or ".." in root.parts or not re.fullmatch(ROOT_PATTERN, raw):
        raise ValueError("invalid remote repository directory")
    with directory(root.parts[1:]) as root_fd:
        worktree = payload["worktree"]
        if (str(tree := Path(worktree)) != worktree or tree.parent != root / ".worktrees"
                or not re.fullmatch(WORKTREE_LEAF, tree.name)):
            raise ValueError("worktree must be a direct child of the remote .worktrees directory")
        with suppress(FileNotFoundError), directory((".worktrees",), root_fd) as parent:
            os.lstat(tree.name, dir_fd=parent)
            raise ValueError("remote worktree already exists")
        os.fchdir(root_fd)
        return inspect_repository(payload, root, root_fd)
def verify_doc(root_fd: int, name: str, expected: str, target: str) -> None:
    rel = PurePosixPath(name)
    if rel.is_absolute() or not rel.parts or str(rel) != name or ".." in rel.parts:
        raise ValueError("invalid tracked document path")
    entry, _, raw = git("--literal-pathspecs", "ls-tree", "-rz", target, "--", name).partition("\t")
    if raw != f"{name}\0" or not entry.startswith(("100644 blob ", "100755 blob ")):
        raise ValueError("tracked document must be a regular Git blob")
    if hashlib.sha256(git_bytes("cat-file", "blob", f"{target}:{name}")).hexdigest() != expected:
        raise ValueError("tracked document blob differs from the approved digest")
    with directory(rel.parts[:-1], root_fd) as parent:
        if not stat.S_ISREG(os.lstat(rel.name, dir_fd=parent).st_mode):
            raise ValueError("tracked document must be a regular file")
        fd = os.open(rel.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("tracked document must be a regular file")
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError("tracked document differs from the approved digest")
def verify_candidate(base: str, role: str, candidate: object) -> str | None:
    if role == "builder" and candidate is None:
        return None
    if role != "reviewer" or not isinstance(candidate, str):
        raise ValueError("only a reviewer must supply a candidate SHA")
    if len(candidate) != len(base) or not re.fullmatch(SHA_PATTERN, candidate):
        raise ValueError("candidate must be a full Git object ID")
    if not git("cat-file", "-t", sha := candidate.lower(), check=False):
        git("fetch", "--no-tags", "--refmap=", "origin", sha)
    if git("rev-parse", "--verify", f"{sha}^{{commit}}", check=False) != sha:
        raise ValueError("review candidate must be a Git commit")
    git("merge-base", "--is-ancestor", base, sha)
    return sha
def inspect_repository(payload: dict[str, Any], root: Path, root_fd: int) -> dict[str, Any]:
    if not re.fullmatch(SHA_PATTERN, base := payload["approved_base"]):
        raise ValueError("approved base must be a full Git object ID")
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
    url_keys = r"^(remote\.origin\.(push)?url|url\..*\.(push)?insteadof)$"
    origin_config = git("config", "--null", "--get-regexp", url_keys)
    if any(record.count("\n") != 1 for record in origin_config.rstrip("\0").split("\0")):
        raise ValueError("ambiguous newline in origin URL configuration")
    fetch_urls = git("remote", "get-url", "--all", "origin").split("\n")
    push_urls = git("remote", "get-url", "--push", "--all", "origin").split("\n")
    if any(not re.fullmatch(REPO_PATTERN, url) for url in [*fetch_urls, *push_urls]):
        raise ValueError("origin fetch and push URLs must point to EricMG13/credit-os2")
    git("fetch", "--no-tags", "--refmap=", "origin", "+refs/heads/main:refs/remotes/origin/main")
    origin_main = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    if origin_main != base.lower():
        raise ValueError("origin/main differs from the approved base")
    candidate = verify_candidate(origin_main, payload["role"], payload["candidate"])
    if not isinstance(tracked_docs := payload["tracked_docs"], dict):
        raise ValueError("tracked documents must be a JSON object")
    for name, expected in tracked_docs.items():
        if not isinstance(expected, str) or not re.fullmatch(DIGEST_PATTERN, expected):
            raise ValueError("invalid approved document digest")
        tracked_docs[name] = expected.lower()
        verify_doc(root_fd, name, tracked_docs[name], candidate or origin_main)
    return dict(ok=True, fetch_url=fetch_urls[0], fetch_urls=fetch_urls, push_urls=push_urls,
                origin_main=origin_main, candidate=candidate, tracked_docs=tracked_docs)
try:
    if not isinstance(payload := json.load(sys.stdin), dict):
        raise ValueError("expected a JSON request object")
    action = payload.get("action")
    if action not in ("echo", "pre_admission"):
        raise ValueError("unknown Codespace helper action")
    response = pre_admission(payload) if action == "pre_admission" else dict(ok=True, echo=payload)
except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError,
        ValueError, KeyError, TypeError) as error:
    detail = (f"git {error.cmd[2]} exited {error.returncode}"
              if isinstance(error, subprocess.CalledProcessError) else str(error))
    print(json.dumps({"ok": False, "error": detail}))
    sys.exit(1)
print(json.dumps(response))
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


def classify_approved_documents(
    coordinator: Path, approved_base: str, documents: Mapping[Path, str]
) -> tuple[dict[str, str], dict[Path, str]]:
    if not re.fullmatch(_SHA_PATTERN, approved_base):
        raise ValueError("approved base must be a full Git object ID")
    if (executable := shutil.which("git")) is None:
        raise ValueError("git is required to classify approved documents")
    root = coordinator.resolve()
    env = {k: v for k, v in os.environ.items() if k not in _GIT_ENV_KEYS.split()}
    env.update(GIT_CONFIG_NOSYSTEM="0", LC_ALL="C")

    def git(*args: str, cwd: Path = root) -> str:
        argv = [executable, "--no-replace-objects", "--literal-pathspecs", "-C", str(cwd)]
        raw = subprocess.check_output([*argv, *args], env=env, stderr=subprocess.PIPE, timeout=10)
        return os.fsdecode(raw)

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
