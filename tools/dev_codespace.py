"""Codespace SSH commands and evidence collected before ledger admission."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shlex
import shutil
import subprocess
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any

SUPPORTED_ENVIRONMENTS: tuple[str, ...] = ("local", "gh-codespace")
_ROOT_PATTERN = r"/[A-Za-z0-9._/-]{1,255}"
_SHA_PATTERN = r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})"
_REPO_PATTERN = r"(?:https://github\.com/|git@github\.com:)(?i:ericmg13/credit-os2)(?:\.git)?"


def validate_codespace_name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name):
        raise ValueError("invalid Codespace name")
    return name


def validate_remote_root(path: str | PurePosixPath) -> PurePosixPath:
    raw = str(path)
    root = PurePosixPath(raw)
    if (
        not re.fullmatch(_ROOT_PATTERN, raw)
        or raw.startswith("//")
        or raw != str(root)
        or ".." in root.parts
    ):
        raise ValueError("invalid Codespace repository root")
    return root


def _validate_token(value: str) -> str:
    if value in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value):
        raise ValueError("invalid run or attempt token")
    return value


def derive_remote_worktree(
    remote_root: str | PurePosixPath, run: str, attempt: str
) -> PurePosixPath:
    return (
        validate_remote_root(remote_root)
        / ".worktrees"
        / (f"{_validate_token(run)}-{_validate_token(attempt)}")
    )


def derive_remote_branch(branch_prefix: str, run: str, attempt: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9._-]+/", branch_prefix):
        raise ValueError("invalid Codespace branch prefix")
    return f"{branch_prefix}{_validate_token(run)}/{_validate_token(attempt)}"


def canonicalize_repo_url(url: str) -> str | None:
    return "ericmg13/credit-os2" if re.fullmatch(_REPO_PATTERN, url) else None


def verify_push_urls(urls: Sequence[str]) -> list[str]:
    if (
        isinstance(urls, str)
        or not urls
        or any(not isinstance(url, str) or not canonicalize_repo_url(url) for url in urls)
    ):
        raise ValueError("every origin push URL must point to EricMG13/credit-os2")
    return list(urls)


# Only constants enter this source. Requests travel separately on stdin.
REMOTE_HELPER_SOURCE: str = (
    f"ROOT_PATTERN = {_ROOT_PATTERN!r}\nSHA_PATTERN = {_SHA_PATTERN!r}\n"
    f"REPO_PATTERN = {_REPO_PATTERN!r}\n"
    + r"""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath


def git(root, *args, check=True):
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True,
        check=check, shell=False, timeout=60,
    ).stdout.decode().removesuffix("\n")


def remote_paths(payload):
    raw = payload["remote_root"]
    root = Path(raw)
    if (not re.fullmatch(ROOT_PATTERN, raw) or raw.startswith("//")
            or str(root) != raw or ".." in root.parts
            or not stat.S_ISDIR(os.lstat(root).st_mode) or root.resolve() != root):
        raise ValueError("invalid remote repository directory")
    worktree = Path(payload["worktree"])
    parent = root / ".worktrees"
    if (str(worktree) != payload["worktree"] or not worktree.is_relative_to(parent)
            or worktree == parent or ".." in worktree.parts):
        raise ValueError("worktree must be inside the remote .worktrees directory")
    for ancestor in worktree.parents:
        if ancestor == root:
            break
        if os.path.lexists(ancestor) and not stat.S_ISDIR(os.lstat(ancestor).st_mode):
            raise ValueError("worktree parent must be a real directory")
    if os.path.lexists(worktree):
        raise ValueError("remote worktree already exists")
    return root


def verify_doc(root, name, expected):
    rel = PurePosixPath(name)
    if rel.is_absolute() or not rel.parts or str(rel) != name or ".." in rel.parts:
        raise ValueError("invalid tracked document path")
    directory = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(root, directory)
    try:
        for part in rel.parts[:-1]:
            if not stat.S_ISDIR(os.lstat(part, dir_fd=parent).st_mode):
                raise ValueError("tracked document parent must be a real directory")
            child = os.open(part, directory, dir_fd=parent)
            os.close(parent)
            parent = child
        leaf = rel.name
        if not stat.S_ISREG(os.lstat(leaf, dir_fd=parent).st_mode):
            raise ValueError("tracked document must be a regular file")
        fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                raise ValueError("tracked document must be a regular file")
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError("tracked document differs from the approved digest")
    finally:
        os.close(parent)


def verify_candidate(root, base, role, candidate):
    if role == "builder" and candidate is None:
        return
    if role != "reviewer" or not isinstance(candidate, str):
        raise ValueError("only a reviewer must supply a candidate SHA")
    if not re.fullmatch(SHA_PATTERN, candidate):
        raise ValueError("candidate must be a full Git object ID")
    sha = candidate.lower()
    kind = git(root, "cat-file", "-t", sha, check=False)
    if not kind:
        git(root, "fetch", "--no-tags", "origin", sha)
        kind = git(root, "cat-file", "-t", sha)
    if kind != "commit":
        raise ValueError("review candidate must be a Git commit")
    git(root, "merge-base", "--is-ancestor", base, sha)


def pre_admission(payload):
    root = remote_paths(payload)
    base = payload["approved_base"]
    if not re.fullmatch(SHA_PATTERN, base):
        raise ValueError("approved base must be a full Git object ID")
    if git(root, "rev-parse", "--show-toplevel") != str(root):
        raise ValueError("remote root must be the repository checkout")
    url_keys = r"^(remote\.origin\.(push)?url|url\..*\.(push)?insteadof)$"
    origin_config = git(root, "config", "--null", "--get-regexp", url_keys)
    if any(record.count("\n") != 1 for record in origin_config.rstrip("\0").split("\0")):
        raise ValueError("ambiguous newline in origin URL configuration")
    fetch_url = git(root, "remote", "get-url", "origin")
    push_urls = git(root, "remote", "get-url", "--push", "--all", "origin").split("\n")
    if any(not re.fullmatch(REPO_PATTERN, url) for url in [fetch_url, *push_urls]):
        raise ValueError("origin fetch and push URLs must point to EricMG13/credit-os2")
    git(root, "fetch", "--no-tags", "origin")
    origin_main = git(root, "rev-parse", "--verify", "origin/main")
    if origin_main != base.lower():
        raise ValueError("origin/main differs from the approved base")
    candidate = payload["candidate"]
    verify_candidate(root, origin_main, payload["role"], candidate)
    tracked_docs = payload["tracked_docs"]
    if not isinstance(tracked_docs, dict):
        raise ValueError("tracked documents must be a JSON object")
    for name, expected in tracked_docs.items():
        verify_doc(root, name, expected)
    return dict(ok=True, fetch_url=fetch_url, push_urls=push_urls, origin_main=origin_main,
                candidate=candidate, tracked_docs=tracked_docs)


try:
    payload = json.loads(sys.stdin.read())
    if not isinstance(payload, dict):
        raise ValueError("expected a JSON request object")
    if payload.get("action") == "echo":
        response = {"ok": True, "echo": payload}
    elif payload.get("action") == "pre_admission":
        response = pre_admission(payload)
    else:
        raise ValueError("unknown Codespace helper action")
except subprocess.CalledProcessError as error:
    print(json.dumps({"ok": False, "error": f"git {error.cmd[1]} exited {error.returncode}"}))
    sys.exit(1)
except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as error:
    print(json.dumps({"ok": False, "error": str(error)}))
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


def classify_approved_documents(
    coordinator: Path, approved_base: str, documents: Mapping[Path, str]
) -> tuple[dict[str, str], dict[Path, str]]:
    if not re.fullmatch(_SHA_PATTERN, approved_base):
        raise ValueError("approved base must be a full Git object ID")
    git = shutil.which("git")
    if git is None:
        raise ValueError("git is required to classify approved documents")
    root = coordinator.resolve()
    tracked: dict[str, str] = {}
    external: dict[Path, str] = {}
    for path, digest in documents.items():
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            external[path] = digest
            continue
        rel = resolved.relative_to(root).as_posix()
        tree = subprocess.run(
            [git, "--literal-pathspecs", "ls-tree", "-rz", approved_base.lower(), "--", rel],
            cwd=root,
            text=True,
            capture_output=True,
            check=True,
            shell=False,
            timeout=10,
        ).stdout
        entry, _, name = tree.partition("\t")
        if name != f"{rel}\0" or not entry.startswith(("100644 blob ", "100755 blob ")):
            raise ValueError(f"approved document is not a regular Git blob at the base: {rel}")
        tracked[rel] = digest
    return tracked, external


def _verified_response(
    result: subprocess.CompletedProcess[str], request: Mapping[str, Any]
) -> tuple[str, list[str]]:
    try:
        data = json.loads(result.stdout)
    except (ValueError, TypeError) as error:
        raise ValueError(
            f"Codespace helper returned invalid JSON (exit {result.returncode})"
        ) from error
    if not isinstance(data, dict) or result.returncode != 0 or data.get("ok") is not True:
        detail = (
            data.get("error", result.returncode) if isinstance(data, dict) else "expected object"
        )
        raise ValueError(f"Codespace pre-admission failed: {detail}")
    fetch_url, push_urls = data.get("fetch_url"), data.get("push_urls")
    if not isinstance(fetch_url, str) or not canonicalize_repo_url(fetch_url):
        raise ValueError("origin fetch URL must point to EricMG13/credit-os2")
    if not isinstance(push_urls, list) or not all(isinstance(url, str) for url in push_urls):
        raise ValueError("Codespace helper must return an origin push URL list")
    if any(
        field not in data or data[field] != request[key]
        for field, key in (
            ("origin_main", "approved_base"),
            ("candidate", "candidate"),
            ("tracked_docs", "tracked_docs"),
        )
    ):
        raise ValueError(
            "Codespace evidence differs from the approved base, candidate or documents"
        )
    return fetch_url, verify_push_urls(push_urls)


def collect_pre_admission_evidence(  # noqa: PLR0913 - preserve the approved dispatch interface
    codespace: str,
    remote_root: str | PurePosixPath,
    approved_base: str,
    worktree: str | PurePosixPath,
    *,
    role: str,
    candidate: str | None,
    tracked_docs: Mapping[str, str],
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    timeout: int = 120,
) -> dict[str, Any]:
    """Perform the SSH checks before the caller opens a ledger write transaction."""
    argv = build_ssh_helper_argv(codespace)
    root = validate_remote_root(remote_root)
    tree = PurePosixPath(worktree)
    parent = root / ".worktrees"
    if (
        str(tree) != str(worktree)
        or not tree.is_relative_to(parent)
        or tree == parent
        or ".." in tree.parts
    ):
        raise ValueError("worktree must be inside the remote .worktrees directory")
    if not re.fullmatch(_SHA_PATTERN, approved_base):
        raise ValueError("approved base must be a full Git object ID")
    if role not in {"builder", "reviewer"} or (candidate is not None) != (role == "reviewer"):
        raise ValueError("only a reviewer must supply a candidate SHA")
    if candidate is not None and not re.fullmatch(_SHA_PATTERN, candidate):
        raise ValueError("candidate must be a full Git object ID")
    request = {
        "remote_root": str(root),
        "worktree": str(tree),
        "approved_base": approved_base.lower(),
        "role": role,
        "candidate": candidate,
        "tracked_docs": dict(tracked_docs),
    }
    result = runner(
        argv,
        input=json.dumps({"action": "pre_admission", **request}),
        text=True,
        capture_output=True,
        check=False,
        timeout=timeout,
    )
    fetch_url, push_urls = _verified_response(result, request)
    evidence = dict(
        environment="gh-codespace",
        codespace=codespace,
        fetch_url=fetch_url,
        push_urls=push_urls,
        **request,
    )
    digest = hashlib.sha256(json.dumps(evidence, sort_keys=True, separators=(",", ":")).encode())
    return {**evidence, "pre_admission_digest": digest.hexdigest()}
