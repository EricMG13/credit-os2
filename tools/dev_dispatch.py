"""Dispatch one approved local worker and record its resolved route.

The command uses the native Codex or Claude CLI. It requires a durable approved
run, exact approved document digests, and a route resolved from the local registry.
"""

from __future__ import annotations

import argparse
import errno
import hashlib
import io
import json
import math
import os
import re
import select
import selectors
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, redirect_stdout
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from tarfile import TarError
from typing import Any, cast

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import dev_codespace as cloud
from tools.dev_ledger import (
    OVERRUN_REFUSAL,
    admissible_route,
    capacity_available,
    connect,
    event,
    launch_run,
    model_name_parts,
    parse_policy_json,
    policy_allows_client,
    policy_allows_cloud,
    policy_allows_route,
    remote_termination_block,
    settle_run,
    subscription_billing_pending,
    unreconciled_overrun,
    writer_route,
)
from tools.dev_route import (
    Cohort,
    canary_attempt_key,
    claim_canary,
    cohort_key,
    ensure_registry_schema,
    resolve_for_dispatch,
    resolve_route_db,
)

CODEX_APP_SERVER = ("codex", "app-server", "--listen", "stdio://")


# Portions adapted from claudex-loop (https://github.com/chaseai-yt/claudex-loop), MIT License.
# Copyright (c) 2026 Chase AI
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
# associated documentation files (the "Software"), to deal in the Software without restriction,
# including without limitation the rights to use, copy, modify, merge, publish, distribute,
# sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all copies or
# substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT
# NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM,
# DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT
# OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
_FINDING_FIELDS = ("id", "severity", "path", "evidence", "fix")
GEMINI_REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "verdict": {"type": "string", "enum": ["APPROVED", "REVISE", "BLOCKED"]},
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    key: {"type": "string"}
                    | ({"enum": ["high", "medium", "low"]} if key == "severity" else {})
                    for key in _FINDING_FIELDS
                },
                "required": list(_FINDING_FIELDS),
            },
        },
        "coverage": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["verdict", "summary", "findings", "coverage", "limitations"],
}
GEMINI_USAGE_REFUSAL = "Gemini subscription usage is not verified"
GEMINI_OBSERVED_MODEL_KEY = "model"
GEMINI_PLAN_NO_EFFECT = "has no effect"
AGY_USAGE = ("agy", "usage", "--json")


def gemini_command(prompt: str, schema_path: Path, timeout: int, model: str) -> list[str]:
    """Read-only plan-mode argv. The prompt is the -p argument; stdin stays empty.

    Never add --disable-slash-commands: it silently turns --mode plan off.
    """
    return [
        "agy",
        "-p",
        prompt,
        "--output-format",
        "json",
        "--json-schema",
        str(schema_path),
        "--mode",
        "plan",
        "--sandbox",
        "--print-timeout",
        f"{timeout}s",
        "--model",
        model,
    ]


def recorded_argv(argv: list[str], prompt: str) -> list[str]:
    """Argv for the ledger: the prompt is replaced by its hash, never stored."""
    marker = f"<prompt sha256:{hashlib.sha256(prompt.encode('utf-8')).hexdigest()}>"
    return [marker if element == prompt else element for element in argv]


def check_gemini_route(route: Mapping[str, Any]) -> None:
    model, effort = route.get("model"), route.get("effort")
    if not isinstance(model, str) or not model.startswith("gemini-"):
        raise ValueError("Gemini route model must start with gemini-")
    if effort != model.rsplit("-", 1)[-1]:
        raise ValueError("Gemini route effort must equal the model id suffix")


def _is_fraction(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def _kill_group(proc: subprocess.Popen[bytes]) -> None:
    """Kill the process group, then reap the child.

    The caller has not reaped the leader: while it is unreaped its group id stays valid, so
    leftovers are still reachable. The two documented fail-open cases are a group that is
    already gone (ProcessLookupError) and macOS's EPERM (PermissionError) for a zombie leader
    alone in its group, where nothing is left to kill."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        print(f"agy cleanup: pid {proc.pid} group already gone, no kill", file=sys.stderr)
    except PermissionError:
        if os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
            raise  # a live leader we may not signal: waiting on it would be unbounded
        print(f"agy cleanup: pid {proc.pid} exited leader (EPERM), no kill", file=sys.stderr)
    proc.wait()


def _checkout_root(path: Path) -> Path | None:
    """The outermost of `path` and its ancestors that holds a `.git` entry, if any."""
    roots = [p for p in (path, *path.parents) if os.path.lexists(p / ".git")]
    return roots[-1] if roots else None


@contextmanager
def _outside_dir(worktree: Path) -> Iterator[Path]:
    """A fresh empty directory outside the worktree and every Git checkout (D691); when the
    temp root lies inside a checkout, the directory is made beside the outermost one."""
    root = Path(tempfile.gettempdir()).resolve()
    checkout = _checkout_root(root)
    with tempfile.TemporaryDirectory(dir=root if checkout is None else checkout.parent) as name:
        path = Path(name).resolve()
        if path.is_relative_to(worktree.resolve()) or _checkout_root(path) is not None:
            raise ValueError("a Gemini working directory must lie outside every Git checkout")
        yield path


_PROVIDER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


def _provider_id(value: object) -> str | None:
    """`value` if a bounded identifier, else None: no provider text in the ledger (ruling 13)."""
    return value if isinstance(value, str) and _PROVIDER_ID.fullmatch(value) else None


def _gemini_bucket_ids(reply: object) -> list[str]:
    node: object = reply
    for key in ("command", "data", "groups"):
        node = node.get(key) if isinstance(node, dict) else None
    groups = node
    buckets = [
        bucket
        for group in (groups if isinstance(groups, list) else [])
        if isinstance(group, dict) and isinstance(group.get("buckets"), list)
        for bucket in group["buckets"]
        if isinstance(bucket, dict)
    ]
    ids = [i for b in buckets if (i := _provider_id(b.get("id"))) is not None]
    proven = any(
        _provider_id(b.get("id")) is not None
        and b["id"].startswith("gemini-")
        and _is_fraction(b.get("remaining_fraction"))
        for b in buckets
    )
    if not proven:
        raise ValueError(GEMINI_USAGE_REFUSAL)
    return sorted(dict.fromkeys(ids), key=lambda i: not i.startswith("gemini-"))[:32]


def _wait_unreaped(proc: subprocess.Popen[bytes], timeout: float) -> None:
    """`proc.wait(timeout)` that leaves the exited leader unreaped for `_kill_group`."""
    deadline = time.monotonic() + timeout
    while os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
        if time.monotonic() >= deadline:
            raise subprocess.TimeoutExpired(proc.args, timeout)
        time.sleep(0.05)


def verify_gemini_usage(cwd: Path, timeout: int) -> list[str]:
    """Prove a subscription route from `agy usage --json`; return the bucket ids seen."""
    try:
        with tempfile.TemporaryFile() as out:
            proc = _spawn_agy(list(AGY_USAGE), cwd, out, subprocess.DEVNULL)
            owned = True
            try:
                _wait_unreaped(proc, timeout)
            except ChildProcessError:
                owned = False  # auto-reaped (SIGCHLD ignored): the pid may be reused
                raise
            finally:
                if owned:
                    _kill_group(proc)
            out.seek(0)
            stdout = out.read()
        if proc.returncode != 0:
            raise ValueError(GEMINI_USAGE_REFUSAL)
        reply = json.loads(stdout)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError) as exc:
        raise ValueError(GEMINI_USAGE_REFUSAL) from exc
    return _gemini_bucket_ids(reply)


def _gemini_precheck(
    db: sqlite3.Connection, context: DispatchContext, policy: Mapping[str, object]
) -> None:
    """Every refusal that needs no process, read-only, before `agy usage` runs."""
    if unreconciled_overrun(db):
        raise ValueError(OVERRUN_REFUSAL)
    resolved, args = context.resolved, context.args
    routes = [resolved["route"]]
    if resolved.get("canary_pending"):
        routes.append(resolved["canary_route"])
    for route in routes:
        if not policy_allows_route(policy, "gemini", route):
            raise ValueError("resolved route is outside the approved policy")
        _check_selected_route(context, route)
    if db.execute(
        "SELECT 1 FROM attempts WHERE run=? AND id=?", (args.run, args.attempt)
    ).fetchone():
        raise ValueError("attempt id already exists for this run")
    run = db.execute("SELECT cap, workers FROM runs WHERE id=?", (args.run,)).fetchone()
    limits = db.execute("SELECT cap, workers FROM project_limits WHERE id=1").fetchone()
    for scope, row, name in ((args.run, run, "run"), (None, limits, "project")):
        if row is not None and not capacity_available(
            db, row["cap"], row["workers"], args.reserve, scope
        ):
            raise ValueError(f"{name} worker or budget limit reached")


def _gemini_usage(context: DispatchContext, seconds: int) -> dict[str, object]:
    if remote := getattr(context, "remote", None):
        try:
            reply = cloud.run_remote_gemini_usage(*remote[:2], timeout=min(seconds, 30))
        except (OSError, subprocess.SubprocessError, ValueError, TypeError, RecursionError) as exc:
            raise ValueError(GEMINI_USAGE_REFUSAL) from exc
        return {"passed": True, "bucket_ids": _gemini_bucket_ids(reply)}
    try:
        with _outside_dir(context.cwd) as empty:
            ids = verify_gemini_usage(empty, min(seconds, 30))
    except OSError as exc:  # no writable directory outside the checkout: the refusal
        raise ValueError(GEMINI_USAGE_REFUSAL) from exc
    return {"passed": True, "bucket_ids": ids}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cli_command(client: str, model: str, effort: str, cwd: Path, prompt: str) -> list[str]:
    if client == "codex":
        return list(CODEX_APP_SERVER)
    if client == "claude":
        return [
            "claude",
            "--print",
            "--output-format",
            "stream-json",
            "--verbose",
            "--no-session-persistence",
            "--effort",
            effort,
            "--model",
            model,
            "--add-dir",
            str(cwd),
            prompt,
        ]
    raise ValueError(f"unsupported local client: {client}")


def rpc_send(
    process: subprocess.Popen[bytes], message: dict[str, Any], deadline: float | None = None
) -> None:
    if deadline is not None and time.monotonic() >= deadline:
        raise subprocess.TimeoutExpired("codex app-server", 0)
    if process.stdin is None:
        raise RuntimeError("app-server stdin is unavailable")
    data = (json.dumps(message) + "\n").encode()
    try:
        fd = process.stdin.fileno() if deadline is not None else None
    except (AttributeError, io.UnsupportedOperation):
        fd = None
    if deadline is None or fd is None:
        process.stdin.write(data)
        process.stdin.flush()
        return
    view = memoryview(data)
    os.set_blocking(fd, False)
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_WRITE)
        while view:
            left = deadline - time.monotonic()
            if left <= 0 or not selector.select(left) or time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("codex app-server", max(left, 0.0))
            try:
                wrote = os.write(fd, view)
            except BlockingIOError:
                continue
            if wrote <= 0:
                raise ConnectionError("Codex app-server stdin closed during write")
            view = view[wrote:]


def rpc_read(
    process: subprocess.Popen[bytes], deadline: float, buffer: bytearray, limit: int | None = None
) -> dict[str, Any]:
    if process.stdout is None:
        raise RuntimeError("app-server stdout is unavailable")
    oversized = False
    while b"\n" not in buffer:
        if limit is not None and len(buffer) > limit:
            oversized = True
            buffer.clear()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired("codex app-server", 0)
        ready, _, _ = select.select([process.stdout], [], [], remaining)
        if not ready:
            raise subprocess.TimeoutExpired("codex app-server", remaining)
        chunk = os.read(process.stdout.fileno(), 4096)
        if not chunk:
            if limit is None or not (buffer or oversized):
                raise ConnectionError("Codex app-server exited before replying")
            break  # Claude may omit the delimiter on its final JSON object.
        buffer.extend(chunk)
    line, _, remainder = buffer.partition(b"\n")
    buffer[:] = remainder
    if oversized or (limit is not None and len(line) > limit):
        raise ValueError("CLI frame exceeds the size limit")
    message = json.loads(line)
    if not isinstance(message, dict):
        raise TypeError("Codex app-server returned a non-object message")
    return message


def rpc_response(
    process: subprocess.Popen[bytes], request_id: int, deadline: float, buffer: bytearray
) -> dict[str, Any]:
    while True:
        message = rpc_read(process, deadline, buffer)
        if message.get("id") != request_id:
            continue
        if "error" in message:
            raise RuntimeError(f"Codex app-server request failed: {message['error']}")
        result = message.get("result")
        if not isinstance(result, dict):
            raise TypeError("Codex app-server response is missing its result")
        return result


@dataclass(frozen=True)
class CodexRequest:
    command: list[str]
    cwd: Path | PurePosixPath
    prompt: str
    model: str
    effort: str
    timeout: int
    sandbox_mode: str = "workspace-write"
    service_tier: str | None = None
    launcher_cwd: Path | None = None
    require_service_tier: bool = False


class TierMismatch(RuntimeError):
    def __init__(self, expected: str, observed: object) -> None:
        self.observed = observed
        super().__init__(
            f"Codex app-server service tier mismatch: expected {expected!r}, observed {observed!r}"
        )


@dataclass(frozen=True)
class RunApproval:
    run: str
    revision: int
    spec_digest: str
    plan_digest: str
    base_sha: str
    now: int


@dataclass(frozen=True)
class DispatchContext:
    args: argparse.Namespace
    cohort: Cohort
    resolved: dict[str, Any]
    prompt: str
    cwd: Path
    coordinator: Path
    approved_documents: dict[Path, str]
    spec_path: Path
    plan_path: Path
    service_tiers: Mapping[str, set[str]] = field(default_factory=dict)
    remote: tuple[str, PurePosixPath, PurePosixPath] | None = None
    tracked_docs: dict[str, str] = field(default_factory=dict)
    doc_identities: dict[Path, tuple[Path, int, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class DispatchOutcome:
    result: dict[str, Any]
    returncode: int
    elapsed_seconds: float
    deadline: float | None = None


def _initialize(process: subprocess.Popen[bytes], deadline: float, buffer: bytearray) -> None:
    rpc_send(
        process,
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "clientInfo": {
                    "name": "credit-os2-dev-coordinator",
                    "title": "Credit OS2 development coordinator",
                    "version": "1",
                }
            },
        },
        deadline,
    )
    rpc_response(process, 1, deadline, buffer)
    rpc_send(process, {"method": "initialized", "params": {}}, deadline)


def _verify_subscription(
    process: subprocess.Popen[bytes], deadline: float, buffer: bytearray
) -> dict[str, Any]:
    _initialize(process, deadline, buffer)
    rpc_send(
        process, {"id": 4, "method": "account/read", "params": {"refreshToken": False}}, deadline
    )
    account_response = rpc_response(process, 4, deadline, buffer)
    account = account_response.get("account")
    if (
        not isinstance(account, dict)
        or account.get("type") != "chatgpt"
        or account.get("planType") not in ("go", "plus", "pro", "prolite", "promax")
    ):
        raise RuntimeError("Codex local account is not verified as a ChatGPT subscription")
    return account


def _start_thread(
    process: subprocess.Popen[bytes], request: CodexRequest, deadline: float, buffer: bytearray
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "cwd": str(request.cwd),
        "model": request.model,
        "ephemeral": True,
        "sandbox": request.sandbox_mode,
        "approvalPolicy": "never",
        "config": {
            "model_reasoning_effort": request.effort,
            "sandbox_workspace_write": {
                "writable_roots": [str(request.cwd)],
                "exclude_slash_tmp": True,
                "exclude_tmpdir_env_var": True,
                "network_access": False,
            },
        },
    }
    params["serviceTier"] = request.service_tier or "default"
    rpc_send(process, {"id": 2, "method": "thread/start", "params": params}, deadline)
    return rpc_response(process, 2, deadline, buffer)


def _validate_thread(thread: dict[str, Any], request: CodexRequest) -> tuple[str, list[str]]:
    sandbox = thread.get("sandbox")
    if not isinstance(sandbox, dict):
        raise TypeError("Codex app-server returned an invalid sandbox policy")
    local = isinstance(request.cwd, Path)
    cwd = thread.get("cwd")
    cwd = str(PurePosixPath(cwd)) if not local and isinstance(cwd, str) else cwd
    if (
        thread.get("model") != request.model
        or thread.get("modelProvider") != "openai"
        or thread.get("reasoningEffort") != request.effort
        or cwd != str(request.cwd)
        or thread.get("approvalPolicy") != "never"
        or sandbox.get("networkAccess", False)
        or not _sandbox_matches(sandbox, request)
    ):
        raise RuntimeError(
            "Codex app-server route or sandbox mismatch: "
            + json.dumps(
                {
                    "model": thread.get("model"),
                    "model_provider": thread.get("modelProvider"),
                    "effort": thread.get("reasoningEffort"),
                    "cwd": thread.get("cwd"),
                    "approval_policy": thread.get("approvalPolicy"),
                    "sandbox": sandbox,
                },
                sort_keys=True,
            )
        )
    roots = sandbox.get("writableRoots", [])
    if not isinstance(roots, list) or not all(isinstance(path, str) for path in roots):
        raise RuntimeError("Codex app-server returned invalid writable roots")
    writable_roots = [Path(path).resolve() if local else PurePosixPath(path) for path in roots]
    if request.sandbox_mode == "workspace-write" and any(
        root != request.cwd for root in writable_roots
    ):
        raise RuntimeError(
            "Codex app-server writable roots differ from the single approved project"
        )
    if request.sandbox_mode == "read-only" and writable_roots:
        raise RuntimeError("read-only Codex smoke unexpectedly has writable roots")
    thread_data = thread.get("thread")
    thread_id = thread_data.get("id") if isinstance(thread_data, dict) else None
    if not isinstance(thread_id, str) or not thread_id:
        raise RuntimeError("Codex app-server did not return a thread ID")
    return thread_id, [str(path) for path in writable_roots]


def _sandbox_matches(sandbox: dict[str, Any], request: CodexRequest) -> bool:
    roots = sandbox.get("writableRoots", [])
    if request.sandbox_mode == "read-only":
        return sandbox.get("type") == "readOnly" and (isinstance(request.cwd, Path) or roots == [])
    if not isinstance(request.cwd, Path) and isinstance(roots, list):
        roots = [str(PurePosixPath(path)) if isinstance(path, str) else None for path in roots]
    return (
        sandbox.get("type") == "workspaceWrite"
        and sandbox.get("excludeSlashTmp") is True
        and sandbox.get("excludeTmpdirEnvVar") is True
        and roots in ([], [str(request.cwd)])
    )


def _await_turn(
    process: subprocess.Popen[bytes],
    request: CodexRequest,
    thread_id: str,
    deadline: float,
    buffer: bytearray,
) -> tuple[dict[str, Any], bool, list[dict[str, Any]], dict[str, Any] | None]:
    turn_result: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        message = rpc_read(process, deadline, buffer)
        if "method" in message and "id" in message and message.get("id") != 3:
            raise RuntimeError("worker requested an unsupported approval")
        if message.get("id") == 3:
            if "error" in message:
                raise RuntimeError(f"Codex turn failed to start: {message['error']}")
            result = message.get("result")
            turn_result = result if isinstance(result, dict) else None
        if message.get("method") == "model/rerouted":
            route_change = message.get("params", {})
            if not isinstance(route_change, dict):
                raise RuntimeError("Codex app-server returned invalid route-change metadata")
            return {"status": "interrupted"}, True, [route_change], turn_result
        if message.get("method") == "thread/settings/updated":
            params = message.get("params", {})
            settings = params.get("threadSettings", {}) if isinstance(params, dict) else {}
            if not _settings_match(settings, request):
                mismatch = settings if isinstance(settings, dict) else {}
                return {"status": "interrupted"}, True, [mismatch], turn_result
        if message.get("method") == "turn/completed":
            return _completed_turn(message, thread_id, turn_result), False, [], turn_result
    raise subprocess.TimeoutExpired(request.command, request.timeout)


def _settings_match(settings: object, request: CodexRequest) -> bool:
    if not isinstance(settings, dict):
        return False
    policy = settings.get("sandboxPolicy")
    if request.service_tier is None:
        expected_tiers: tuple[object, ...] = ("default",)
    else:
        expected_tiers = (
            (request.service_tier,)
            if request.require_service_tier and request.service_tier
            else (None, request.service_tier or "default")
        )
    return (
        isinstance(policy, dict)
        and settings.get("model") == request.model
        and settings.get("effort") == request.effort
        and settings.get("serviceTier") in expected_tiers
        and settings.get("approvalPolicy") == "never"
        and _sandbox_matches(policy, request)
        and not policy.get("networkAccess", False)
    )


def _completed_turn(
    message: dict[str, Any], thread_id: str, turn_result: dict[str, Any] | None
) -> dict[str, Any]:
    params = message.get("params", {})
    if not isinstance(params, dict) or params.get("threadId") != thread_id:
        raise RuntimeError("Codex completed a different thread")
    turn = params.get("turn", {})
    if not isinstance(turn, dict):
        raise TypeError("Codex app-server returned an invalid completed turn")
    start_turn = turn_result.get("turn", {}) if isinstance(turn_result, dict) else {}
    expected_turn = start_turn.get("id") if isinstance(start_turn, dict) else None
    if expected_turn and turn.get("id") != expected_turn:
        raise RuntimeError("Codex completed a different turn")
    return turn


def _spawn(  # noqa: PLR0913 - keyword-only stdio plus the one env override agy needs (D691)
    command: list[str],
    cwd: Path,
    *,
    stdin: Any,
    stdout: Any,
    stderr: Any,
    env: dict[str, str] | None = None,
) -> subprocess.Popen[bytes]:
    return subprocess.Popen(
        command,
        cwd=cwd,
        bufsize=0,
        stdin=stdin,
        stdout=stdout,
        stderr=stderr,
        env=env,
        start_new_session=True,
    )


def _spawn_agy(argv: list[str], cwd: Path, stdout: Any, stderr: Any) -> subprocess.Popen[bytes]:
    """agy from `cwd` with no Git repository override and PWD at `cwd` (D691)."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"PWD": str(cwd)}
    return _spawn(argv, cwd, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr, env=env)


def _open_app_server(command: list[str], cwd: Path) -> subprocess.Popen[bytes]:
    return _spawn(
        command, cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )


def _stop_app_server(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process_group = getattr(process, "pid", None)
        if process_group is None:
            process.kill()
        else:
            try:
                os.killpg(process_group, signal.SIGTERM)
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process_group, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            except ProcessLookupError:
                pass
    process.wait(timeout=5)


def _cleanup_app_server(
    process: subprocess.Popen[bytes],
    primary_error: BaseException | None,
    *,
    evidence: dict[str, Any] | None = None,
    ssh: bool = False,
) -> None:
    try:
        try:
            if ssh and evidence is not None:
                if process.stdin is not None:
                    process.stdin.close()
                evidence["remote_terminated"] = (
                    not isinstance(
                        primary_error, (OSError, subprocess.TimeoutExpired, KeyboardInterrupt)
                    )
                    and process.wait(timeout=5) == 0
                )
        finally:
            _stop_app_server(process)
    except (OSError, subprocess.TimeoutExpired) as exc:
        if primary_error is None and evidence is None:
            raise
        if primary_error is not None:
            primary_error.add_note(f"App-server cleanup failed: {exc}")
        if evidence is not None:
            evidence["cleanup_error"] = _sanitize_remote_error("cleanup", exc) if ssh else str(exc)
            if ssh:
                evidence["remote_terminated"] = False


def _catalogue_page(page: dict[str, Any]) -> dict[str, set[str]]:
    models = page.get("data")
    if not isinstance(models, list):
        raise TypeError("model/list response is missing its model list")
    catalogue: dict[str, set[str]] = {}
    for entry in models:
        if not isinstance(entry, dict) or not isinstance(entry.get("model"), str):
            raise TypeError("model/list response has an invalid model")
        tiers = entry.get("serviceTiers", [])
        if not isinstance(tiers, list) or any(
            not isinstance(tier, dict) or not isinstance(tier.get("id"), str) for tier in tiers
        ):
            raise TypeError("model/list response has invalid service tiers")
        catalogue[entry["model"]] = {tier["id"] for tier in tiers}
    return catalogue


def read_service_tiers(
    cwd: Path, timeout: int, *, command: list[str] | None = None
) -> dict[str, set[str]]:
    process: subprocess.Popen[bytes] | None = None
    buffer = bytearray()
    catalogue: dict[str, set[str]] = {}
    cursors: set[str] = set()
    cursor = None
    catalogue_ready = False
    try:
        process = _open_app_server(command or list(CODEX_APP_SERVER), cwd)
        deadline = time.monotonic() + timeout
        _initialize(process, deadline, buffer)
        while True:
            rpc_send(
                process, {"id": 2, "method": "model/list", "params": {"cursor": cursor}}, deadline
            )
            page = rpc_response(process, 2, deadline, buffer)
            for model, tiers in _catalogue_page(page).items():
                catalogue.setdefault(model, set()).update(tiers)
            cursor = page.get("nextCursor")
            if cursor is None:
                catalogue_ready = True
                return catalogue
            if not isinstance(cursor, str) or cursor in cursors:
                raise ValueError("model/list returned an invalid or repeated cursor")
            cursors.add(cursor)
    except (OSError, RuntimeError, TypeError, ValueError, subprocess.TimeoutExpired) as exc:
        error = str(exc) if command is None else _sanitize_remote_error("catalogue", exc)
        if command is not None and process is None:
            error = error.partition(" (")[0]
        raise ValueError(f"Codex service tier catalogue unavailable: {error}") from exc
    finally:
        if process is not None:
            _cleanup_app_server(process, None if catalogue_ready else sys.exception())


def run_codex(
    request: CodexRequest,
    *,
    tier_evidence: dict[str, object] | None = None,
    before_turn: Callable[[], int] | None = None,
) -> dict[str, Any]:
    try:
        process = _open_app_server(request.command, request.launcher_cwd or Path(request.cwd))
    except OSError:
        if tier_evidence is not None and request.launcher_cwd is not None:
            tier_evidence["spawn_failed"] = True
        raise
    started = time.monotonic()
    deadline = started + request.timeout
    buffer = bytearray()
    result = None
    try:
        account = _verify_subscription(process, deadline, buffer)
        thread = _start_thread(process, request, deadline, buffer)
        observed_tier = thread.get("serviceTier")
        if tier_evidence is not None:
            tier_evidence["observed_service_tier"] = (
                observed_tier if request.launcher_cwd is None else _safe_tier(observed_tier)
            )
        thread_id, writable_roots = _validate_thread(thread, request)
        expected_tier = request.service_tier or "default"
        if observed_tier != expected_tier and (
            request.service_tier is None
            or observed_tier is not None
            or (request.require_service_tier and request.service_tier)
        ):
            raise TierMismatch(expected_tier, observed_tier)
        sandbox = cast(dict[str, Any], thread["sandbox"])
        if before_turn is not None:
            deadline = min(deadline, time.monotonic() + before_turn())
        rpc_send(
            process,
            {
                "id": 3,
                "method": "turn/start",
                "params": {
                    "threadId": thread_id,
                    "model": request.model,
                    "effort": request.effort,
                    "cwd": str(request.cwd),
                    "input": [{"type": "text", "text": request.prompt}],
                },
            },
            deadline,
        )
        turn, rerouted, reroutes, turn_result = _await_turn(
            process, request, thread_id, deadline, buffer
        )
        result = {
            "thread_id": thread_id,
            "model": thread["model"],
            "model_provider": thread.get("modelProvider"),
            "effort": thread["reasoningEffort"],
            "account_type": account["type"],
            "plan_type": account["planType"],
            "status": turn.get("status"),
            "rerouted": rerouted,
            "reroutes": reroutes,
            "error": "Worker interrupted after the approved route changed" if rerouted else None,
            "turn_id": turn.get("id"),
            "duration_ms": turn.get("durationMs"),
            "started_at": turn.get("startedAt"),
            "completed_at": turn.get("completedAt"),
            "turn_result_received": turn_result is not None,
            "sandbox_roots": [str(request.cwd), *(str(path) for path in writable_roots)],
            "sandbox": {
                "type": sandbox["type"],
                "network_access": sandbox.get("networkAccess", False),
                "exclude_slash_tmp": sandbox.get("excludeSlashTmp"),
                "exclude_tmpdir_env_var": sandbox.get("excludeTmpdirEnvVar"),
            },
            "final_text": "\n\n".join(
                item.get("text", "")
                for item in turn.get("items", [])
                if isinstance(item, dict) and item.get("type") == "agentMessage"
            ),
        }
    finally:
        _cleanup_app_server(
            process,
            sys.exception() if result is None else None,
            evidence=result if result is not None else tier_evidence,
            ssh=request.launcher_cwd is not None,
        )
    return result


def check_run(db: sqlite3.Connection, approval: RunApproval) -> tuple[int, int]:
    row = db.execute("SELECT * FROM runs WHERE id=?", (approval.run,)).fetchone()
    deadline = db.execute("SELECT expires FROM deadlines WHERE run=?", (approval.run,)).fetchone()
    if row is None or row["revision"] != approval.revision or row["state"] != "approved":
        raise ValueError("run is unknown, paused, or at a stale revision")
    if (approval.spec_digest, approval.plan_digest) != (row["spec"], row["plan"]):
        raise ValueError("spec or plan differs from the approved content")
    if approval.base_sha.lower() != row["base_sha"]:
        raise ValueError("worker base differs from the approved integration base")
    expires = deadline["expires"] if deadline else approval.now + 86400
    if expires <= approval.now:
        raise ValueError("approved run deadline has elapsed")
    return row["cap"], expires


def _run_git(
    cwd: Path, *args: str, check: bool, timeout: float | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=check, capture_output=True, text=True, timeout=timeout
    )


def validate_worktree(cwd: Path, approved_base: str, *, coordinator_only: bool = False) -> Path:
    if re.fullmatch(r"[a-fA-F0-9]{40,64}", approved_base) is None:
        raise ValueError("approved base must be a full Git object ID")
    root = Path(
        subprocess.check_output(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], text=True
        ).strip()
    ).resolve()
    if root != cwd:
        raise ValueError("worker directory must be the Credit OS2 worktree root")
    remote = subprocess.check_output(
        ["git", "-C", str(root), "remote", "get-url", "origin"], text=True
    ).strip()
    canonical_remote = remote.rstrip("/").removesuffix(".git").lower()
    if canonical_remote not in {
        "https://github.com/ericmg13/credit-os2",
        "git@github.com:ericmg13/credit-os2",
    }:
        raise ValueError("worker worktree origin is not Credit OS2")
    coordinator = Path(__file__).resolve().parents[1]
    common_dir = Path(
        subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True,
        ).strip()
    ).resolve()
    coordinator_common = Path(
        subprocess.check_output(
            [
                "git",
                "-C",
                str(coordinator),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
            ],
            text=True,
        ).strip()
    ).resolve()
    if common_dir != coordinator_common:
        raise ValueError("worker worktree does not share the coordinator's Credit OS2 repository")
    current_base = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--verify", "origin/main"], text=True
    ).strip()
    if current_base.lower() != approved_base.lower():
        raise ValueError("origin/main moved after the approved base was recorded")
    worktrees = subprocess.check_output(
        ["git", "-C", str(root), "worktree", "list", "--porcelain"], text=True
    )
    primary = Path(worktrees.splitlines()[0].removeprefix("worktree ")).resolve()
    if coordinator_only:
        if root != primary:
            raise ValueError("gh-codespace dispatch must run from the primary Credit OS2 checkout")
        return primary
    if root == primary:
        raise ValueError("writers must run in a separate Credit OS2 worktree")
    base = _run_git(root, "merge-base", "--is-ancestor", approved_base, "HEAD", check=False)
    if base.returncode != 0:
        raise ValueError("approved base is not an ancestor of the worker worktree")
    changed = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
        text=True,
    )
    if changed.strip():
        raise ValueError("writer worktree must be clean before dispatch")
    return coordinator


def verify_worktree_documents(coordinator: Path, cwd: Path, documents: dict[Path, str]) -> None:
    for approved_path, expected_digest in documents.items():
        if not approved_path.is_relative_to(coordinator):
            continue
        candidate_path = cwd / approved_path.relative_to(coordinator)
        if (
            not candidate_path.resolve().is_relative_to(cwd)
            or not candidate_path.is_file()
            or digest(candidate_path) != expected_digest
        ):
            raise ValueError("worker worktree does not contain the approved spec and plan")


def _check_candidate(cwd: Path | None, role: str, candidate: str | None) -> None:
    if role == "builder":
        if candidate is not None:
            raise ValueError("builder cohort cannot use --candidate")
        return
    if candidate is None:
        raise ValueError("reviewer cohort requires candidate isolation with --candidate")
    if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", candidate) is None:
        raise ValueError("--candidate must be a full Git commit SHA")
    if cwd is None:
        return
    head = _run_git(cwd, "rev-parse", "--verify", "HEAD", check=True, timeout=10).stdout.strip()
    if head != candidate:
        raise ValueError("reviewer worktree HEAD must equal --candidate")
    symbolic_head = _run_git(cwd, "symbolic-ref", "-q", "HEAD", check=False, timeout=10)
    if symbolic_head.returncode != 1:
        raise ValueError("reviewer worktree HEAD must be detached")


# One agy argv element (D711, D715): Linux caps one argument at 131,072 bytes including the NUL;
# macOS caps all arguments plus the environment at 1,048,576 bytes (ARG_MAX).
# On any other platform the bound is 0, so every Gemini prompt is refused.
GEMINI_ARGV_BOUNDS = {"linux": 120_000, "darwin": 900_000}
GEMINI_PROMPT_MAX_BYTES = GEMINI_ARGV_BOUNDS.get(sys.platform, 0)


def _gemini_review_outcome(args: argparse.Namespace, outcome: str) -> str:
    """The requested outcome plus the candidate, its base and their diff (D711)."""
    if re.fullmatch(r"[0-9a-fA-F]{40,64}", args.base) is None:
        raise ValueError("approved base must be a full Git object ID")
    candidate, base = args.candidate, args.base
    diff = _run_git(
        args.cwd,
        "diff",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        f"{base}..{candidate}",
        check=True,
        timeout=30,
    ).stdout
    return (
        f"{outcome}\n\nCandidate under review (D711)\ncandidate_sha: {candidate}\n"
        f"base_sha: {base}\ngit diff {base}..{candidate}:\n{diff}"
    )


def _remote_target(
    args: argparse.Namespace, environment: str
) -> tuple[str, PurePosixPath, PurePosixPath] | None:
    options = vars(args)
    if environment == "local":
        flags = ("codespace", "remote_root", "publish_mode", "pull_artifacts")
        if any(options.get(flag) is not None for flag in flags) or options.get("keep_worktree"):
            raise ValueError("Codespace options are only allowed for a gh-codespace cohort")
        return None
    if not (host := options.get("codespace")):
        raise ValueError("gh-codespace dispatch requires --codespace")
    for subpath in options.get("pull_artifacts") or ():
        cloud._artifact_path(subpath)
    raw_root = "/workspaces/credit-os2" if options.get("remote_root") is None else args.remote_root
    root = cloud.validate_remote_root(raw_root)
    args.publish_mode = options.get("publish_mode") or "bundle_only"
    tree = cloud.derive_remote_worktree(root, args.run, args.attempt)
    return cloud.validate_codespace_name(host), root, tree


def _read_doc_strict(path: Path) -> tuple[bytes, tuple[Path, int, int]]:
    if path.is_symlink():
        raise ValueError("symlinked document rejected")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("symlinked document rejected") from exc
        raise
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("approved document must be a regular file")
        return file.read(), (path.resolve(strict=True), info.st_dev, info.st_ino)


def _load_docs(
    spec: Path, plan: Path, remote: bool
) -> tuple[bytes, bytes, dict[Path, tuple[Path, int, int]]]:
    if not remote:
        return spec.read_bytes(), plan.read_bytes(), {}
    documents = {path: _read_doc_strict(path) for path in dict.fromkeys((spec, plan))}
    identities = {path: identity for path, (_, identity) in documents.items()}
    return documents[spec][0], documents[plan][0], identities


def _verify_remote_docs(context: DispatchContext) -> None:
    for path, identity in context.doc_identities.items():
        data, observed = _read_doc_strict(path)
        actual = hashlib.sha256(data).hexdigest()
        if observed != identity or actual != context.approved_documents[path]:
            raise ValueError("approved document changed during dispatch")


def prepare_dispatch(args: argparse.Namespace) -> DispatchContext:
    if args.service_tier is not None and args.client != "codex":
        raise ValueError("--service-tier requires --client codex")
    route_data = Cohort.model_validate_json(args.cohort.read_bytes())
    if args.client == "gemini" and route_data.role == "builder":
        raise ValueError("Gemini cohorts are review-only: --mode plan cannot write")
    environment = route_data.environment
    if route_data.client != args.client or environment not in cloud.SUPPORTED_ENVIRONMENTS:
        raise ValueError("dispatch client or environment differs from the supported cohort")
    remote = _remote_target(args, environment)
    if args.client != "claude":
        _check_candidate(None if remote else args.cwd, route_data.role, args.candidate)
    if args.registry.resolve() != args.db.resolve():
        raise ValueError("route registry and coordinator ledger must share one database")
    resolved = cast(dict[str, Any], resolve_for_dispatch(args.registry, route_data))
    route = cast(dict[str, Any], resolved["route"])
    if not route.get("model") or not route.get("effort") or not resolved.get("decision_id"):
        raise ValueError("route registry returned an incomplete decision")
    if args.client == "gemini":
        check_gemini_route(route)
        if resolved.get("canary_pending"):
            check_gemini_route(cast(dict[str, Any], resolved["canary_route"]))

    prompt = args.prompt.read_text()
    if args.client == "gemini":
        prompt = _gemini_review_outcome(args, prompt)
    spec_path = args.spec.absolute() if remote else args.spec.resolve(strict=True)
    plan_path = args.plan.absolute() if remote else args.plan.resolve(strict=True)
    spec_bytes, plan_bytes, identities = _load_docs(spec_path, plan_path, bool(remote))
    approved_spec = hashlib.sha256(spec_bytes).hexdigest()
    approved_plan = hashlib.sha256(plan_bytes).hexdigest()
    spec_text = spec_bytes.decode("utf-8")
    plan_text = plan_bytes.decode("utf-8")
    prompt = json.dumps(
        {
            "instruction": "Use the approved spec and plan as binding task context.",
            "approved_spec_sha256": approved_spec,
            "approved_spec": spec_text,
            "approved_plan_sha256": approved_plan,
            "approved_plan": plan_text,
            "requested_outcome": prompt,
        },
        ensure_ascii=False,
        indent=2,
    )
    bound = GEMINI_ARGV_BOUNDS["linux"] if remote else GEMINI_PROMPT_MAX_BYTES
    if args.client == "gemini" and len(prompt.encode("utf-8")) > bound:
        raise ValueError(f"Gemini review prompt exceeds the {bound}-byte argv bound")
    cwd = args.cwd.resolve(strict=True)
    coordinator = validate_worktree(cwd, args.base, coordinator_only=bool(remote))
    approved_documents = {spec_path: approved_spec, plan_path: approved_plan}
    tracked: dict[str, str] = {}
    if remote:
        tracked, _ = cloud.classify_approved_documents(cwd, args.base, approved_documents)
    else:
        verify_worktree_documents(coordinator, cwd, approved_documents)
    return DispatchContext(
        args,
        route_data,
        resolved,
        prompt,
        cwd,
        coordinator,
        approved_documents,
        spec_path,
        plan_path,
        remote=remote,
        tracked_docs=tracked,
        doc_identities=identities,
    )


def authorize_dispatch(
    db: sqlite3.Connection, context: DispatchContext
) -> tuple[dict[str, Any], int]:
    args = context.args
    if getattr(args, "claude_config_dir", None) is not None and args.client != "claude":
        raise ValueError("--claude-config-dir requires --client claude")
    policy_row = db.execute(
        "SELECT policy FROM dispatch_policies WHERE run=?", (args.run,)
    ).fetchone()
    if policy_row is None:
        raise ValueError("run has no approved dispatch policy")
    try:
        policy = parse_policy_json(policy_row["policy"])
    except (json.JSONDecodeError, ValueError, TypeError) as exc:
        raise ValueError("resolved client or route is outside the approved policy") from exc
    if not policy_allows_client(policy, args.client):
        raise ValueError("resolved client or route is outside the approved policy")
    if args.client == "claude" and (context.remote or context.cohort.role != "reviewer"):
        raise ValueError("Claude effort attestation supports only local reviewer dispatch")
    host, root, _ = context.remote or (None, None, None)
    location = (host, str(root), args.publish_mode) if root else (None, None, None)
    if not policy_allows_cloud(policy, context.cohort.environment, *location):
        raise ValueError("execution location or publication is outside the approved cloud policy")
    if policy.get("unmetered") is not True or args.reserve != 0:
        raise ValueError("only an explicitly approved unmetered native route is supported")
    if args.timeout < 1 or args.timeout > policy.get("max_attempt_seconds", 0):
        raise ValueError("timeout is outside the approved per-attempt limit")
    if context.remote is None and args.db.resolve().is_relative_to(context.cwd):
        raise ValueError("ledger and route registry must be outside the worker directory")
    return policy, _dispatch_time(db, context)


def _dispatch_time(
    db: sqlite3.Connection,
    context: DispatchContext,
    *,
    require_active: bool = False,
    attempt_deadline: float | None = None,
) -> int:
    _verify_remote_docs(context)
    args = context.args
    now = int(time.time())
    started = not db.in_transaction
    if started:
        db.execute("BEGIN DEFERRED")
    try:
        cap, expires = check_run(
            db,
            RunApproval(
                args.run,
                args.revision,
                context.approved_documents[context.spec_path],
                context.approved_documents[context.plan_path],
                args.base,
                now,
            ),
        )
        if require_active:
            state = db.execute(
                "SELECT state, EXISTS (SELECT 1 FROM events WHERE run=a.run AND id=?) AS exited "
                "FROM attempts a WHERE run=? AND id=?",
                (f"remote-terminated:{args.attempt}", args.run, args.attempt),
            ).fetchone()
            if state is None or state["state"] != "active":
                raise ValueError("attempt is no longer active")
            if state["exited"]:
                raise ValueError("remote exit already confirmed for this attempt")
    finally:
        if started and db.in_transaction:
            db.rollback()
    if args.reserve > cap or args.reserve < 0:
        raise ValueError("reservation is outside the approved run ceiling")
    remaining_seconds = min(int(args.timeout), expires - now)
    if attempt_deadline is not None:
        attempt_left = attempt_deadline - time.monotonic()
        if attempt_left <= 0:
            raise ValueError("not enough time remains in the approved attempt")
        remaining_seconds = min(remaining_seconds, math.ceil(attempt_left))
    if remaining_seconds < 1:
        raise ValueError("not enough time remains in the approved run")
    return remaining_seconds


def _check_selected_route(context: DispatchContext, route: dict[str, Any]) -> None:
    if context.cohort.role == "builder":
        if not writer_route(context.args.client, route):
            raise ValueError("resolved route is not an admissible writer route")
    elif not admissible_route(route):
        raise ValueError("resolved route is not an admissible reviewer route")
    if context.args.client == "gemini":
        check_gemini_route(route)
    tier = context.args.service_tier
    model = route["model"]
    if context.args.client == "claude":
        if not re.fullmatch(r"claude-[a-z]+(?:-[0-9]+)+", model):
            raise ValueError("Claude review requires an exact versioned model ID")
        if route["effort"] not in ("low", "medium", "high", "xhigh"):
            raise ValueError("Claude effort is unsupported")
    parts = model_name_parts(model)
    if "sol" in parts and tier != "ultrafast":
        raise ValueError("Sol requires ultrafast dispatch")
    if tier is not None:
        if "astra" in parts:
            raise ValueError("Astra does not support tiered dispatch")
        if tier not in context.service_tiers.get(model, ()):
            raise ValueError(f"service tier {tier!r} is not in the catalogue for {model}")


def admit_dispatch(
    db: sqlite3.Connection,
    context: DispatchContext,
    policy: Mapping[str, object],
    subscription: dict[str, object] | None = None,
    remaining: int | None = None,
) -> dict[str, Any]:
    args, route_data, resolved = context.args, context.cohort, context.resolved
    _verify_remote_docs(context)
    read_digest = context.approved_documents.__getitem__ if context.remote else digest
    spec, plan = read_digest(context.spec_path), read_digest(context.plan_path)
    remote: dict[str, Any] = {}
    if context.remote:
        host, root, tree = context.remote
        bound = _dispatch_time(db, context) if remaining is None else remaining
        timeout = min(int(args.timeout), bound)
        if timeout < 1:
            raise ValueError("not enough time remains in the approved run")
        try:
            remote = cloud.collect_pre_admission_evidence(
                host,
                root,
                args.base,
                tree,
                role=route_data.role,
                candidate=args.candidate,
                tracked_docs=context.tracked_docs,
                run=args.run,
                attempt=args.attempt,
                timeout=timeout,
            )
        except (*_REMOTE_ERRORS, RuntimeError) as exc:
            raise ValueError(_sanitize_remote_error("pre-admission", exc)) from exc
        _verify_remote_docs(context)
        remote["remote_worktree"] = remote.pop("worktree")
        remote["publish_mode"] = args.publish_mode
    elif getattr(args, "service_tier", None) is not None or args.client in ("claude", "gemini"):
        coordinator = validate_worktree(context.cwd, args.base)
        verify_worktree_documents(coordinator, context.cwd, context.approved_documents)
        if (
            spec != context.approved_documents[context.spec_path]
            or plan != context.approved_documents[context.plan_path]
        ):
            raise ValueError("approved spec or plan changed before worker admission")
    selected = dict(resolved)
    launch = argparse.Namespace(
        run=args.run,
        id=args.attempt,
        expected_revision=args.revision,
        reserve=args.reserve,
        spec=spec,
        plan=plan,
        role=route_data.role,
    )

    def admit(connection: sqlite3.Connection) -> None:
        _verify_remote_docs(context)
        if (
            remote
            and connection.execute(
                "SELECT 1 FROM attempts a JOIN events e ON e.run=a.run AND e.id='route:' || a.id "
                "WHERE a.state IN ('active', 'charge_held') "
                "AND json_extract(e.result,'$.codespace')=? "
                "AND json_extract(e.result,'$.remote_worktree')=?",
                (remote["codespace"], remote["remote_worktree"]),
            ).fetchone()
        ):
            raise ValueError("remote worktree is already in use by an active attempt")
        current = cast(dict[str, Any], resolve_route_db(connection, route_data))
        decision_fields = ("decision_id", "route", "canary_decision_id", "canary_route")
        if any(current.get(field) != resolved.get(field) for field in decision_fields):
            raise ValueError("route changed while worker admission was pending")
        selected.clear()
        selected.update(current)
        if selected.get("canary_pending"):
            selected.update(
                claim_canary(
                    connection,
                    route_data,
                    canary_attempt_key(args.run, args.attempt),
                )
            )
        current_route = cast(dict[str, Any], selected["route"])
        allowed = policy_allows_route(policy, args.client, current_route)
        if not allowed or not selected.get("decision_id"):
            raise ValueError("resolved route is outside the approved policy")
        _check_selected_route(context, current_route)
        candidate = {"candidate_sha": args.candidate} if route_data.role == "reviewer" else {}
        proof = {"subscription_check": subscription} if subscription is not None else {}
        event(
            connection,
            args.run,
            f"route:{args.attempt}",
            "route-resolved",
            {
                "decision_id": selected["decision_id"],
                "cohort_key": cohort_key(route_data),
                "base_sha": args.base.lower(),
                "task": args.task,
                "model": current_route["model"],
                "effort": current_route["effort"],
                "client": args.client,
                "environment": route_data.environment,
                "role": route_data.role,
                "task_family": route_data.task_family,
                "risk": route_data.risk,
                "policy_epoch": route_data.policy_epoch,
                **_claude_account(args, policy),
                **candidate,
                **proof,
                **remote,
            },
        )
        if not remote:
            _check_candidate(context.cwd, route_data.role, args.candidate)

    with redirect_stdout(io.StringIO()):
        launch_run(db, launch, admit=admit)
    return selected


def _gemini_failure(
    argv: list[str], prompt: str, code: int, error: str, **extra: Any
) -> tuple[dict[str, Any], int]:
    """A failed attempt. `error` is a fixed reason code: provider text is never recorded."""
    result = {
        "argv": recorded_argv(argv, prompt),
        "model": None,
        "route_verified": False,
        "final_text": "",
        "error": error,
        "requested_service_tier": None,
        "observed_service_tier": None,
    }
    return {**result, **extra}, code


def _gemini_envelope(stdout: bytes) -> dict[str, Any]:
    try:
        envelope = json.loads(stdout)
    except (ValueError, RecursionError) as exc:
        raise ValueError("agy-envelope-invalid") from exc
    if (
        not isinstance(envelope, dict)
        or envelope.get("status") != "SUCCESS"
        or not isinstance(envelope.get("structured_output"), dict)
    ):
        raise ValueError("agy-envelope-invalid")
    return envelope


def _strings(value: object) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _finding_valid(finding: object) -> bool:
    return (
        isinstance(finding, dict)
        and set(finding) == set(_FINDING_FIELDS)
        and all(isinstance(value, str) for value in finding.values())
        and finding["severity"] in ("high", "medium", "low")
    )


def _review_valid(review: dict[str, Any]) -> bool:
    """Hand check against GEMINI_REVIEW_SCHEMA, plus: APPROVED cannot carry a high finding."""
    if set(review) != set(GEMINI_REVIEW_SCHEMA["required"]):
        return False
    findings = review["findings"]
    if not (
        review["verdict"] in GEMINI_REVIEW_SCHEMA["properties"]["verdict"]["enum"]
        and isinstance(review["summary"], str)
        and isinstance(findings, list)
        and all(_finding_valid(finding) for finding in findings)
        and _strings(review["coverage"])
        and _strings(review["limitations"])
    ):
        return False
    return not (review["verdict"] == "APPROVED" and any(f["severity"] == "high" for f in findings))


def _gemini_judge(
    argv: list[str], prompt: str, model: str, finished: tuple[bytes, bytes, int]
) -> tuple[dict[str, Any], int]:
    stdout, stderr, returncode = finished
    proof: dict[str, Any] = {
        "stderr_bytes": len(stderr),
        "stderr_sha256": hashlib.sha256(stderr).hexdigest(),
    }

    def fail(code: int, reason: str, **extra: Any) -> tuple[dict[str, Any], int]:
        return _gemini_failure(argv, prompt, code, reason, **proof, **extra)

    text = stderr.decode("utf-8", errors="replace").lower()
    if (start := text.find("plan")) >= 0 and GEMINI_PLAN_NO_EFFECT in text[start:]:
        return fail(125, "agy-plan-mode-ineffective")
    if returncode != 0:
        return fail(125, "agy-exit-nonzero")
    try:
        envelope = _gemini_envelope(stdout)
    except ValueError as exc:
        return fail(125, str(exc))
    if not _review_valid(envelope["structured_output"]):
        return fail(125, "agy-review-invalid")
    observed = envelope.get(GEMINI_OBSERVED_MODEL_KEY)
    if observed is not None and (not isinstance(observed, str) or observed != model):
        return fail(125, "agy-model-mismatch", model=_provider_id(observed))
    result, _ = fail(0, "")
    result.update(
        error=None,
        model=observed,
        route_verified=observed is not None,
        final_text=json.dumps(envelope["structured_output"], sort_keys=True),
    )
    return result, 0


def run_gemini(cwd: Path, prompt: str, model: str, timeout: int) -> tuple[dict[str, Any], int]:
    """Run agy in an empty directory outside every checkout (D691), always reaping its group."""
    with _outside_dir(cwd) as scratch, _outside_dir(cwd) as empty:
        schema = scratch / "schema.json"
        schema.write_text(json.dumps(GEMINI_REVIEW_SCHEMA))
        argv = gemini_command(prompt, schema, timeout, model)
        timed_out = False
        with (scratch / "out").open("wb") as out, (scratch / "err").open("wb") as err:
            proc = _spawn_agy(argv, empty, out, err)
            owned = True
            try:
                _wait_unreaped(proc, timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            except ChildProcessError:
                owned = False  # auto-reaped (SIGCHLD ignored): the pid may be reused
                raise
            finally:
                if owned:
                    _kill_group(proc)
        stdout, stderr = (scratch / "out").read_bytes(), (scratch / "err").read_bytes()
    if timed_out:
        return _gemini_failure(argv, prompt, 124, "agy-timeout")
    return _gemini_judge(argv, prompt, model, (stdout, stderr, proc.returncode))


def _run_codex_guarded(
    context: DispatchContext,
    selected: dict[str, Any],
    remaining_seconds: int,
    tier_evidence: dict[str, object],
    *,
    before_turn: Callable[[], int] | None = None,
) -> tuple[dict[str, Any], int]:
    model, effort = selected["route"]["model"], selected["route"]["effort"]
    remote = context.remote
    command = cli_command(context.args.client, model, effort, context.cwd, context.prompt)
    if remote:
        command = cloud.build_ssh_codex_argv(remote[0])
    try:
        result = run_codex(
            CodexRequest(
                command,
                remote[2] if remote else context.cwd,
                context.prompt,
                model,
                effort,
                remaining_seconds,
                service_tier=context.args.service_tier,
                launcher_cwd=context.cwd if remote else None,
                require_service_tier=bool(remote),
                sandbox_mode="read-only"
                if remote and context.cohort.role == "reviewer"
                else "workspace-write",
            ),
            tier_evidence=tier_evidence,
            before_turn=before_turn,
        )
        returncode = (
            0
            if result["status"] == "completed"
            and not result["rerouted"]
            and result["turn_result_received"]
            else 125
        )
    except subprocess.TimeoutExpired as exc:
        err = _sanitize_remote_error("codex", exc) if remote else str(exc)
        return {"error": err}, 124
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        err = _sanitize_remote_error("codex", exc) if remote else str(exc)
        return {"error": err}, 125
    return result, returncode


_REMOTE_REASON_TAGS: tuple[tuple[str, str], ...] = (
    (r"\btier mismatch\b", "tier mismatch"),
    (r"\bno commits beyond approved base\b", "candidate has no commits beyond approved base"),
    (r"\b(?:upstream main|approved base)\b", "upstream main differs from approved base"),
    (r"\b(?:not enough time|deadline)\b", "approved run deadline elapsed"),
    (
        r"\b(?:paused|revision|superseded|cancel(?:led|ed)?|not approved)\b",
        "run paused, stale revision, or superseded",
    ),
    (r"\b(?:no longer|not) active\b", "attempt is no longer active"),
    (r"\bremote exit\b", "remote exit already confirmed"),
    (r"\balready exists\b", "remote worktree already exists"),
    (r"\bpush ?urls?\b|\burls?\b", "unapproved origin push URL"),
    (r"\bcandidate branch\b|\bpush\b|\bbranch\b", "candidate branch push failed"),
    (r"\b(?:sandbox|read-only)\b", "sandbox policy mismatch"),
    (r"\b(?:(?:not )?clean|dirty|assume-unchanged)\b", "dirty working tree / not clean"),
    (r"\bsymlink(?:ed|s)?\b", "symlinked path rejected"),
    (r"\b(?:spec or plan|digest|document)\b", "approved document mismatch"),
    (r"\b(?:detached|head)\b", "worktree HEAD mismatch / not detached"),
    (r"\bcandidate\b", "invalid candidate"),
    (r"\bworktree\b", "invalid remote worktree"),
    (r"\b(?:bundle|artifact|tar|tarfile|archive)\b", "bundle or artifact transfer failed"),
    (r"\b(?:timeout|timed out)\b", "timeout"),
    (r"\b(?:disconnect|exited before replying|exited 255|closed|eof)\b", "remote disconnect"),
    (r"\bagy\b", "agy failure"),
    (r"\bcleanup\b", "cleanup failed"),
)


def _sanitize_remote_error(stage: str, exc: BaseException) -> str:
    raw = str(exc)
    encoded, low = raw.encode(errors="replace"), raw.lower()
    digest_hex = hashlib.sha256(encoded).hexdigest()[:12]
    if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)):
        reason = "timeout"
    elif isinstance(exc, KeyboardInterrupt):
        reason = "interrupted"
    elif isinstance(exc, ConnectionError):
        reason = "remote disconnect"
    elif isinstance(exc, TierMismatch):
        reason = "tier mismatch"
    else:
        fallback = "cleanup failed" if stage == "cleanup" else "remote operation failed"
        reason = next((tag for pat, tag in _REMOTE_REASON_TAGS if re.search(pat, low)), fallback)
    fingerprint = f"sha256={digest_hex}, bytes={len(encoded)}"
    return f"Codespace {stage} failed ({type(exc).__name__}: {reason}; {fingerprint})"


_SAFE_SB = {"readOnly", "workspaceWrite", "dangerFullAccess"}
_SAFE_ENUMS = {
    "serviceTier": {"default", "priority", "fast", "ultrafast"},
    "effort": {"low", "medium", "high", "xhigh"},
    "approvalPolicy": {"never", "on-request", "on-failure", "untrusted"},
    "sandboxType": _SAFE_SB,
}


def _safe_tier(value: object) -> str | None:
    return value if isinstance(value, str) and value in _SAFE_ENUMS["serviceTier"] else None


def _safe_reroute(item: object, expected_model: str) -> dict[str, object]:
    if not isinstance(item, dict):
        return {"redacted": True}
    safe: dict[str, object] = {
        key: value
        for key, allowed in _SAFE_ENUMS.items()
        if isinstance(value := item.get(key), str) and value in allowed
    }
    if item.get("model") not in (None, expected_model):
        safe["modelChanged"] = True
    return safe or {"redacted": True}


def _sanitize_remote_result(
    result: dict[str, Any], tier_evidence: dict[str, object], expected_model: str
) -> None:
    tier = result.get("observed_service_tier", tier_evidence["observed_service_tier"])
    tier_evidence["observed_service_tier"] = _safe_tier(tier)
    raw_reroutes = result.get("reroutes")
    reroutes = raw_reroutes[:8] if isinstance(raw_reroutes, list) else []
    result["reroutes"] = [_safe_reroute(item, expected_model) for item in reroutes]
    tid = result.get("turn_id")
    result["turn_id"] = (
        f"sha256:{hashlib.sha256(tid.encode(errors='replace')).hexdigest()[:12]}"
        if isinstance(tid, str) and tid
        else None
    )
    if isinstance(sandbox := result.pop("sandbox", None), dict):
        kind = sandbox.get("type")
        result["sandbox"] = {
            "type": kind if isinstance(kind, str) and kind in _SAFE_SB else None,
            "network_access": sandbox.get("network_access") is True,
            **{
                key: value if isinstance(value := sandbox.get(key), bool) else None
                for key in ("exclude_slash_tmp", "exclude_tmpdir_env_var")
            },
        }
    result["usage"] = {}


def _clear_remote_output(result: dict[str, Any], client: str) -> None:
    result["final_text"] = ""
    if client == "gemini" or "route_verified" in result:
        result["route_verified"] = False
    if not (client == "gemini" and result.get("error") == "agy-model-mismatch"):
        result["model"] = None
    if "structured_output" in result:
        result["structured_output"] = None
    if "model_verified" in result:
        result["model_verified"] = False


_REMOTE_UNCONFIRMED = "Codespace worker remote exit was not confirmed"


@dataclass
class _RemoteState:
    created: bool = False
    terminated: bool = True
    worker_started: bool = False
    published: bool = False
    argv: list[str] = field(default_factory=list)
    tier: dict[str, object] = field(default_factory=lambda: {"observed_service_tier": None})
    deadline: float | None = None


@contextmanager
def _remote_ssh_phase(state: _RemoteState) -> Iterator[None]:
    state.terminated = False
    try:
        yield
    except (cloud.RemoteHelperError, FileNotFoundError, PermissionError):
        state.terminated = True
        raise
    state.terminated = True


def _staging_dir(context: DispatchContext) -> Path:
    args = context.args
    staging = context.cwd / ".superpowers" / "staging" / str(args.run) / str(args.attempt)
    if staging.resolve() != staging or any(p.is_symlink() for p in (staging, *staging.parents)):
        raise ValueError("Codespace staging path has a symlinked component")
    staging.mkdir(mode=0o700, parents=True, exist_ok=True)
    if staging.resolve(strict=True) != staging or not staging.is_dir(follow_symlinks=False):
        raise ValueError("Codespace staging path has a symlinked component")
    return staging


def _publish_remote(
    db: sqlite3.Connection, context: DispatchContext, branch: str | None, state: _RemoteState
) -> None:
    if context.remote is None:
        raise ValueError("Codespace dispatch requires a remote target")
    args = context.args
    target, docs = (*context.remote, args.base), context.tracked_docs
    mode = args.publish_mode
    bundle = branch is not None and mode == "bundle_only"
    staging = _staging_dir(context) if bundle or args.pull_artifacts else None
    timeout = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
    if branch is None:
        candidate = cast(str, args.candidate)
        with _remote_ssh_phase(state):
            cloud.verify_remote_reviewer(*target, candidate, tracked_docs=docs, timeout=timeout)
        timeout = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
    if args.pull_artifacts and staging is not None:
        with _remote_ssh_phase(state):
            cloud.pull_remote_artifacts(
                *context.remote, args.pull_artifacts, staging, timeout=timeout
            )
        timeout = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
    if branch is None:
        return
    publish: cloud._Publication = {"publish_mode": mode, "tracked_docs": docs, "timeout": timeout}
    if bundle:
        publish["staging_parent"] = staging
    with _remote_ssh_phase(state):
        pub = cloud.publish_remote_candidate(*target, branch, **publish)
    timeout = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
    options = {"run": args.run, "attempt": args.attempt, "approved_base": args.base}
    options.update(expected_candidate=pub["candidate"], branch=branch)
    if mode == "push_branch":
        cloud.fetch_pushed_candidate(context.cwd, timeout=timeout, **options)
    else:
        cloud.import_staged_bundle(context.cwd, pub["bundle"], timeout=timeout, **options)
    _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)


_REMOTE_ERRORS = (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError, TarError)


def _run_remote_worker(
    db: sqlite3.Connection,
    context: DispatchContext,
    selected: dict[str, Any],
    seconds: int,
    state: _RemoteState,
) -> tuple[dict[str, Any], int]:
    state.worker_started = True
    if context.args.client == "codex":
        state.terminated = False
        result, code = _run_codex_guarded(
            context,
            selected,
            seconds,
            state.tier,
            before_turn=lambda: _dispatch_time(
                db, context, require_active=True, attempt_deadline=state.deadline
            ),
        )
        if state.tier.pop("spawn_failed", False):
            state.worker_started, state.terminated = False, True
        else:
            state.terminated = (
                result.get("remote_terminated", state.tier.get("remote_terminated")) is True
            )
        return result, code
    if context.remote is None:
        raise ValueError("Codespace dispatch requires a remote target")
    model = selected["route"]["model"]
    try:
        with _remote_ssh_phase(state):
            reply = cloud.run_remote_gemini_review(
                *context.remote[:2],
                prompt=context.prompt,
                schema=GEMINI_REVIEW_SCHEMA,
                model=model,
                timeout=seconds,
            )
    except (FileNotFoundError, PermissionError):
        state.worker_started = False
        raise
    return _gemini_judge(state.argv, context.prompt, model, reply)


def _prune_remote(
    db: sqlite3.Connection, context: DispatchContext, branch: str | None, attempt_deadline: float
) -> str | None:
    try:
        left = int(attempt_deadline - time.monotonic())
        row = db.execute(
            "SELECT expires FROM deadlines WHERE run=?", (context.args.run,)
        ).fetchone()
        if row is not None:
            left = min(left, int(row["expires"]) - int(time.time()))
        if context.remote is None:
            raise ValueError("Codespace dispatch requires a remote target")
        timeout = max(1, min(int(context.args.timeout), 120, left))
        cloud.prune_remote_worktree(*context.remote, branch=branch, timeout=timeout)
    except (*_REMOTE_ERRORS, RuntimeError, sqlite3.Error, KeyboardInterrupt) as exc:
        return _sanitize_remote_error("cleanup", exc)
    return None


def _execute_remote(
    db: sqlite3.Connection, context: DispatchContext, selected: dict[str, Any], branch: str | None
) -> DispatchOutcome:
    if context.remote is None:
        raise ValueError("Codespace dispatch requires a remote target")
    args, started = context.args, time.time()
    attempt_deadline = time.monotonic() + args.timeout
    target, docs = (*context.remote, args.base), context.tracked_docs
    worker = {"role": context.cohort.role, "branch": branch, "candidate": args.candidate}
    result, code = _gemini_failure([], context.prompt, 125, "")
    state, stage = _RemoteState(deadline=attempt_deadline), "bootstrap"
    ssh_argv = cloud.build_ssh_codex_argv if args.client == "codex" else cloud.build_ssh_helper_argv
    state.argv = recorded_argv(ssh_argv(context.remote[0]), context.prompt)
    try:
        seconds = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
        with _remote_ssh_phase(state):
            cloud.bootstrap_remote_worktree(*target, **worker, timeout=seconds)
        state.created, stage = True, "freshness"
        seconds = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
        with _remote_ssh_phase(state):
            cloud.check_remote_freshness(*target, **worker, tracked_docs=docs, timeout=seconds)
        seconds = _dispatch_time(db, context, require_active=True, attempt_deadline=state.deadline)
        stage = args.client
        result, code = _run_remote_worker(db, context, selected, seconds, state)
        if code == 0 and state.terminated:
            stage = args.publish_mode if branch else "review verification"
            _publish_remote(db, context, branch, state)
            state.published = True
    except (*_REMOTE_ERRORS, RuntimeError, sqlite3.Error, KeyboardInterrupt) as exc:
        result["error"] = _sanitize_remote_error(stage, exc)
        code = 125
    finally:
        can_prune = not branch or not state.worker_started or state.published
        if state.created and state.terminated and can_prune and not args.keep_worktree:
            cleanup_error = _prune_remote(db, context, branch, attempt_deadline)
            if cleanup_error:
                result["cleanup_error"] = cleanup_error
    _sanitize_remote_result(result, state.tier, selected["route"]["model"])
    result.update(state.tier, requested_service_tier=args.service_tier, argv=state.argv)
    result["remote_terminated"] = state.terminated
    if not state.terminated or "cleanup_error" in result:
        result["remote_terminated"] = False
        result.setdefault("cleanup_error", _REMOTE_UNCONFIRMED)
        result["error"] = " | ".join(filter(None, (result.get("error"), result["cleanup_error"])))
        code = code or 125
    if code != 0:
        _clear_remote_output(result, args.client)
    return DispatchOutcome(result, code, round(time.time() - started, 3))


def execute_dispatch(
    context: DispatchContext, selected: dict[str, Any], remaining_seconds: int
) -> DispatchOutcome:
    started = time.time()
    tier_evidence: dict[str, object] = {
        "requested_service_tier": context.args.service_tier,
        "observed_service_tier": None,
    }
    if context.args.client == "gemini":
        result, returncode = run_gemini(
            context.cwd, context.prompt, selected["route"]["model"], remaining_seconds
        )
    else:
        result, returncode = _run_codex_guarded(context, selected, remaining_seconds, tier_evidence)
    try:
        if context.args.client == "gemini":
            _check_candidate(context.cwd, context.cohort.role, context.args.candidate)
        verify_worktree_documents(context.coordinator, context.cwd, context.approved_documents)
        if any(digest(path) != expected for path, expected in context.approved_documents.items()):
            raise ValueError("approved spec or plan changed during worker execution")
    except (OSError, ValueError) as exc:
        result["error"] = str(exc)
        returncode = 125
        if context.args.client == "gemini":
            result.update(final_text="", route_verified=False, model=None)
    result.update(tier_evidence)
    return DispatchOutcome(result, returncode, round(time.time() - started, 3))


def _settle_attempt(db: sqlite3.Connection, args: argparse.Namespace) -> None:
    if remote_termination_block(db, args.run, args.attempt):
        return
    settle_args = argparse.Namespace(run=args.run, id=args.attempt, actual=0)
    try:
        with redirect_stdout(io.StringIO()):
            settle_run(db, settle_args)
    except ValueError:
        # A concurrent recover may have settled the attempt after the observation was
        # committed; an attempt that is settled is a completed dispatch, anything else is not.
        state = db.execute(
            "SELECT state FROM attempts WHERE run=? AND id=?", (args.run, args.attempt)
        ).fetchone()
        if state is None or state[0] != "settled":
            raise


def finish_dispatch(
    db: sqlite3.Connection,
    context: DispatchContext,
    selected: dict[str, Any],
    outcome: DispatchOutcome,
    *,
    settle: bool = True,
) -> dict[str, Any]:
    with db:
        db.execute("BEGIN IMMEDIATE")
        if context.remote or context.args.client == "claude":
            if outcome.returncode == 0:
                try:
                    _dispatch_time(
                        db, context, require_active=True, attempt_deadline=outcome.deadline
                    )
                except (OSError, ValueError) as exc:
                    outcome.result["error"] = (
                        _sanitize_remote_error("completion", exc)
                        if context.remote
                        else "Claude result refused by approval or deadline check"
                    )
                    outcome = replace(outcome, returncode=125)
            if outcome.returncode != 0:
                _clear_remote_output(outcome.result, context.args.client)
                if context.args.client == "claude":
                    outcome.result["effort"] = None
        response = _record_dispatch(db, context, selected, outcome)
    if settle:
        _settle_attempt(db, context.args)
    return response


def _record_dispatch(
    db: sqlite3.Connection,
    context: DispatchContext,
    selected: dict[str, Any],
    outcome: DispatchOutcome,
) -> dict[str, Any]:
    args, route_data = context.args, context.cohort
    result, returncode = outcome.result, outcome.returncode
    timed_out = returncode == 124
    model, effort = selected["route"]["model"], selected["route"]["effort"]
    tier_evidence = {
        "requested_service_tier": result["requested_service_tier"],
        "observed_service_tier": result["observed_service_tier"],
    }
    for key in ("cleanup_error", "remote_terminated", "subscription_check"):
        if key in result:
            tier_evidence[key] = result[key]
    gemini_proof: dict[str, object] = (
        {
            "argv": result["argv"],
            "route_verified": result["route_verified"],
            "stderr_bytes": result.get("stderr_bytes"),
            "stderr_sha256": result.get("stderr_sha256"),
        }
        if args.client == "gemini"
        else {}
    )
    event(
        db,
        args.run,
        f"observed:{args.attempt}",
        "worker-result",
        {
            "client": args.client,
            "account_type": result.get("account_type"),
            "plan_type": result.get("plan_type"),
            "model_provider": result.get("model_provider"),
            "requested_model": model,
            "observed_model": result.get("model"),
            "requested_effort": effort,
            "observed_effort": result.get("effort"),
            **tier_evidence,
            "decision_id": selected["decision_id"],
            "cohort_key": cohort_key(route_data),
            "task": args.task,
            "task_family": route_data.task_family,
            "risk": route_data.risk,
            "policy_epoch": route_data.policy_epoch,
            "returncode": returncode,
            "timed_out": timed_out,
            "elapsed_seconds": outcome.elapsed_seconds,
            "usage": result.get("usage", {}),
            "turn_id": result.get("turn_id"),
            "sandbox": result.get("sandbox"),
            "error": result.get("error"),
            "reroutes": result.get("reroutes", []),
            **gemini_proof,
            **(
                {"argv": result["argv"]}
                if context.remote and not gemini_proof and "argv" in result
                else {}
            ),
        },
    )
    return {
        "run": args.run,
        "attempt": args.attempt,
        "decision_id": selected["decision_id"],
        "requested_model": model,
        "observed_model": result.get("model"),
        "effort": effort,
        "observed_effort": result.get("effort"),
        **tier_evidence,
        "status": "timed-out" if timed_out else "completed" if returncode == 0 else "failed",
        "returncode": returncode,
        "elapsed_seconds": outcome.elapsed_seconds,
        "usage": result.get("usage", {}),
        "model_provider": result.get("model_provider"),
        "sandbox_roots": result.get("sandbox_roots", []),
        "sandbox": result.get("sandbox"),
        "error": result.get("error"),
        "final_text": result.get("final_text", ""),
        "reroutes": result.get("reroutes", []),
        **({"route_verified": result["route_verified"]} if gemini_proof else {}),
    }


def _launch_admitted_gemini(
    db: sqlite3.Connection, context: DispatchContext, selected: dict[str, Any]
) -> DispatchOutcome:
    """Launch budget from the run deadline as it stands after admission (R2)."""
    if context.remote:
        return _execute_remote(db, context, selected, None)
    args = context.args
    row = db.execute("SELECT expires FROM deadlines WHERE run=?", (args.run,)).fetchone()
    seconds = args.timeout if row is None else min(args.timeout, row["expires"] - int(time.time()))
    if seconds < 1:
        failure, code = _gemini_failure([], context.prompt, 124, "agy-deadline-elapsed")
        return DispatchOutcome(failure, code, 0.0)
    return execute_dispatch(context, selected, seconds)


def _record_gemini_abort(
    db: sqlite3.Connection,
    context: DispatchContext,
    selected: dict[str, Any],
    exc: BaseException,
    outcome: DispatchOutcome | None = None,
) -> dict[str, Any] | None:
    """Recover the worker result, returning None if it was already committed."""
    if db.in_transaction:
        db.rollback()
    args = context.args
    if db.execute(
        "SELECT 1 FROM events WHERE run=? AND id=? AND kind='worker-result'",
        (args.run, f"observed:{args.attempt}"),
    ).fetchone():
        _settle_attempt(db, args)
        return None
    code = 130 if isinstance(exc, KeyboardInterrupt) else 125
    reason = (
        f"dispatch-error:{type(exc).__name__}" if isinstance(exc, Exception) else "agy-interrupted"
    )
    prev = outcome.result if outcome is not None else {}
    settle = not context.remote or prev.get("remote_terminated") is True
    extra: dict[str, Any] = {"remote_terminated": settle} if context.remote else {}
    if context.remote and not settle:
        extra["cleanup_error"] = prev.get("cleanup_error") or _REMOTE_UNCONFIRMED
    argv = cloud.build_ssh_helper_argv(context.remote[0]) if context.remote else []
    failure, _ = _gemini_failure(argv, context.prompt, code, reason, **extra)
    return finish_dispatch(
        db, context, selected, DispatchOutcome(failure, code, 0.0), settle=settle
    )


def _run_admitted_gemini(
    db: sqlite3.Connection, context: DispatchContext, selected: dict[str, Any]
) -> dict[str, Any]:
    """Record one Gemini outcome (R1) and settle when exit is confirmed."""
    response: dict[str, Any] | None = None
    outcome: DispatchOutcome | None = None
    try:
        outcome = _launch_admitted_gemini(db, context, selected)
        response = finish_dispatch(db, context, selected, outcome, settle=False)
        _settle_attempt(db, context.args)
        return response
    except BaseException as exc:
        finished = _record_gemini_abort(db, context, selected, exc, outcome)
        recoverable = isinstance(exc, Exception) or (
            context.remote is not None and isinstance(exc, KeyboardInterrupt)
        )
        if response is not None and recoverable:
            return response  # worker-result committed; the abort path settled it
        if finished is None or not recoverable:
            raise
        return finished


_CLAUDE_SETTINGS = {
    "disableAllHooks": True,
    "autoContinueAtUsageLimit": False,
    "fastMode": False,
    "autoMemoryEnabled": False,
}
_CLAUDE_ENV = ("HOME", "PATH", "LANG", "LC_ALL", "TMPDIR", "USER", "LOGNAME", "SHELL")
_CLAUDE_MAX_FRAME = 2 * 1024 * 1024


class ClaudeRefused(ValueError):
    """A fixed Claude dispatch diagnostic safe to retain in the ledger."""


def _claude_argv(model: str, effort: str) -> list[str]:
    flags = (
        "claude --print --input-format stream-json --output-format stream-json --verbose "
        "--no-session-persistence --restricted --no-chrome --strict-mcp-config "
        "--disable-slash-commands --permission-mode dontAsk --max-turns 1"
    )
    options = {
        "--mcp-config": '{"mcpServers":{}}',
        "--tools": "",
        "--setting-sources": "",
        "--settings": json.dumps(_CLAUDE_SETTINGS),
        "--system-prompt": "Review the supplied material as plain text. You have no tools.",
        "--model": model,
        "--effort": effort,
    }
    return flags.split() + [item for pair in options.items() for item in pair]


def _claude_profile(alternate: Path | None) -> Path:
    try:
        home = Path.home()
        profile = alternate if alternate is not None else home / ".claude"
        allowed = alternate is None or (
            profile in (home / ".claude-b", home / ".claude-c") and profile.is_dir()
        )
        if allowed and profile.resolve() == profile and _checkout_root(profile) is None:
            return profile
    except (OSError, RuntimeError) as exc:
        raise ClaudeRefused("Claude home profile could not be verified") from exc
    raise ClaudeRefused("Claude account must use an approved home profile")


def _claude_account(args: argparse.Namespace, policy: Mapping[str, object]) -> dict[str, str]:
    if args.client != "claude":
        return {}
    profile = _claude_profile(args.claude_config_dir)
    slot = "primary" if args.claude_config_dir is None else f"alternate-{profile.name[-1]}"
    if slot not in cast(list[str], policy.get("claude_account_slots", ["primary"])):
        raise ValueError("Claude account slot is outside the approved run policy")
    return {"account_slot": slot}


def _claude_env(config_dir: Path) -> dict[str, str]:
    env = {key: os.environ[key] for key in _CLAUDE_ENV if key in os.environ}
    if config_dir.name != ".claude":
        env["CLAUDE_CONFIG_DIR"] = str(config_dir)
    env.update(
        CLAUDE_CODE_DISABLE_FAST_MODE="1",
        CLAUDE_CODE_DISABLE_FILE_MENTIONS="1",
        CLAUDE_CODE_MAX_OUTPUT_TOKENS="16384",
        DISABLE_AUTOUPDATER="1",
        DISABLE_ERROR_REPORTING="1",
        DISABLE_FEEDBACK_COMMAND="1",
        DISABLE_TELEMETRY="1",
        XLOOP_CHILD="1",
    )
    return env


def _verify_claude_subscription(admission: _ClaudeAdmission, cwd: Path, env: dict[str, str]) -> str:
    with tempfile.TemporaryFile() as out:
        with admission.child("auth", ["claude", "auth", "status", "--json"], cwd, env, out) as auth:
            pass
        out.seek(0)
        raw = out.read(_CLAUDE_MAX_FRAME + 1)
    account = json.loads(raw) if len(raw) <= _CLAUDE_MAX_FRAME else None
    if isinstance(account, dict) and auth.returncode == 0 and _claude_first_party(account):
        match account:
            case {"loggedIn": True, "authMethod": "claude.ai", "email": str(email)} if email:
                if account.get("apiKeySource") in (None, "none", "oauth"):
                    return email
    raise ClaudeRefused("Claude first-party subscription is not verified")


@dataclass
class _ClaudeStream:
    process: subprocess.Popen[bytes]
    deadline: float
    buffer: bytearray = field(default_factory=bytearray)

    def control(self, name: str) -> dict[str, Any]:
        request = {"type": "control_request", "request_id": name, "request": {"subtype": name}}
        rpc_send(self.process, request, self.deadline)
        while True:
            message = rpc_read(self.process, self.deadline, self.buffer, _CLAUDE_MAX_FRAME)
            kind = (message.get("type"), message.get("subtype"))
            if kind not in (("system", "ui_invalidate"), ("keep_alive", None), ("ping", None)):
                break
        reply = message.get("response", {})
        data = reply.get("response")
        actual = (message.get("type"), reply.get("request_id"), reply.get("subtype"))
        if actual != ("control_response", name, "success") or not isinstance(data, dict):
            raise ClaudeRefused(f"Claude CLI did not confirm {name}")
        return data


def _claude_first_party(account: dict[str, Any]) -> bool:
    plan = account.get("subscriptionType")
    return account.get("apiProvider") == "firstParty" and isinstance(plan, str) and bool(plan)


def _claude_attest(stream: _ClaudeStream, model: str, effort: str, email: str) -> dict[str, float]:
    init = stream.control("initialize")
    account = init.get("account", {})
    if not _claude_first_party(account) or account.get("email") != email:
        raise ClaudeRefused("Claude session does not match its authenticated account")
    if (init.get("fast_mode_state"), init.get("current_permission_mode")) != ("off", "dontAsk"):
        raise ClaudeRefused("Claude session lacks subscription or standard-speed evidence")
    settings = stream.control("get_settings")
    applied, effective = settings.get("applied", {}), settings.get("effective", {})
    route = {"model": model, "effort": effort, "apiProvider": "firstParty"}
    if (
        any(applied.get(key) != value for key, value in route.items())
        or applied.get("ultracode") is not False
        or any(effective.get(key) is not value for key, value in _CLAUDE_SETTINGS.items())
        or any(effective.get(key) for key in ("apiKeyHelper", "env", "fallbackModel"))
    ):
        raise ClaudeRefused("Claude applied settings differ from the requested review")
    return _claude_usage_windows(stream.control("get_usage"))


def _claude_usage_windows(usage: dict[str, Any]) -> dict[str, float]:
    limits = usage.get("rate_limits")
    if usage.get("rate_limits_available") is not True or not isinstance(limits, dict):
        raise ClaudeRefused("Claude did not report subscription limits and usage-credit state")
    credits = limits.get("extra_usage", {})
    if credits.get("is_enabled") is not False:
        raise ClaudeRefused("Claude account must report usage credits disabled before dispatch")
    values = []
    for key, window in limits.items():
        if key in ("model_scoped", "limits"):
            if not isinstance(window, list):
                raise ClaudeRefused("Claude reported an invalid subscription scope")
            values.extend(window)
        elif key != "extra_usage" and isinstance(window, dict) and "utilization" in window:
            values.append(window)
    largest: float | None = None
    for window in values:
        if window is not None and not isinstance(window, dict):
            raise ClaudeRefused("Claude reported an invalid subscription scope")
        if window is None or (percent := window.get("utilization")) is None:
            continue
        if type(percent) not in (int, float) or not 0 <= percent <= 100:
            raise ClaudeRefused("Claude reported an invalid subscription utilization")
        largest = max(largest or 0.0, float(percent))
    return {} if largest is None else {"maximum_window": largest}


def _claude_verify_turn(message: dict[str, Any], model: str, effort: str, prior: str) -> str:
    route = {"model": model, "tools": [], "mcp_servers": [], "fast_mode_state": "off"}
    if (
        any(message.get(key) != value for key, value in route.items())
        or message.get("effort", effort) != effort
        or message.get("apiKeySource") not in ("none", "oauth")
        or not (isinstance(session := message.get("session_id"), str) and session)
        or prior not in ("", session)
    ):
        raise ClaudeRefused("Claude turn lacks verified route and tool isolation")
    return session


def _claude_result(
    stream: _ClaudeStream, model: str, effort: str, admission: _ClaudeAdmission
) -> dict[str, Any]:
    session, pieces, message = _claude_transcript(stream, admission, model, effort)
    expected = {"session_id": session, "subtype": "success", "fast_mode_state": "off"}
    models = message.get("modelUsage")
    if not (isinstance(models, dict) and len(models) == 1 and isinstance(models.get(model), dict)):
        raise ClaudeRefused("Claude did not report only the attested review model")
    text = message.get("result")
    stripped = text.strip() if isinstance(text, str) else ""
    matches_text = bool(stripped) and "".join(pieces).strip() == stripped
    matching_turn = all(message.get(key) == value for key, value in expected.items())
    if not matches_text or not matching_turn or message.get("is_error") is not False:
        raise ClaudeRefused("Claude did not return a successful attested review")
    usage = message.get("usage", {})
    speed, tier = usage.get("speed"), usage.get("service_tier")
    tokens = "input_tokens output_tokens cache_read_input_tokens cache_creation_input_tokens"
    admission.evidence["usage"] = {
        key: usage[key] for key in tokens.split() if type(usage.get(key)) is int and usage[key] >= 0
    } | {
        key: value
        for key, value in (("speed", speed), ("service_tier", tier))
        if value in ("standard", "fast", "priority", "auto", "batch")
    }
    if speed != "standard" or tier != "standard":
        raise ClaudeRefused("Claude inference did not report standard speed and service tier")
    return {"final_text": text, "observed_service_tier": "default"}


def _claude_transcript(
    stream: _ClaudeStream, admission: _ClaudeAdmission, model: str, effort: str
) -> tuple[str, list[str], dict[str, Any]]:
    session = ""
    result: dict[str, Any] = {}
    failure: ClaudeRefused | None = None
    pieces: list[str] = []
    while True:
        try:
            message = admission.read(stream)
            kind = message.get("type")
            if kind == "result" and stream.process.stdin:
                stream.process.stdin.close()
            if failure is not None:
                continue  # billing events remain relevant until EOF
            if kind == "system" and message.get("subtype") == "init":
                session = _claude_verify_turn(message, model, effort, session)
            elif kind in ("assistant", "result") and (not session or result):
                raise ClaudeRefused("Claude returned review output outside its attested turn")
            elif kind == "assistant":
                pieces.extend(_claude_text(message, model, session))
            elif kind == "result":
                result = message
        except ConnectionError:
            if admission.evidence.get("billing_state") == "open":
                admission.evidence.pop("billing_state")
            break
        except ClaudeRefused as exc:
            failure = failure or exc
        except (ValueError, TypeError, AttributeError, RecursionError):
            failure = failure or ClaudeRefused("Claude review returned an invalid frame")
    if failure is not None:
        raise failure
    return session, pieces, result


@dataclass(frozen=True)
class _ClaudeAdmission:
    db: sqlite3.Connection
    context: DispatchContext
    deadline: float
    evidence: dict[str, Any]

    @contextmanager
    def child(
        self, phase: str, cmd: list[str], cwd: Path, env: dict[str, str], out: Any = subprocess.PIPE
    ) -> Iterator[subprocess.Popen[bytes]]:
        if signal.getsignal(signal.SIGCHLD) != signal.SIG_DFL:
            raise ClaudeRefused("Claude child tracking requires default SIGCHLD handling")
        stdin = subprocess.DEVNULL if phase == "auth" else subprocess.PIPE
        self.evidence["cleanup_phase"] = phase
        owned = True
        try:
            process = _spawn(cmd, cwd, env=env, stdin=stdin, stdout=out, stderr=subprocess.DEVNULL)
        except (FileNotFoundError, PermissionError):
            self.evidence.pop("cleanup_phase")
            raise
        try:
            yield process
            remaining = self.deadline - time.monotonic()
            _wait_unreaped(process, min(15, remaining) if phase == "auth" else remaining)
        except ChildProcessError as exc:
            owned = False
            raise ClaudeRefused("Claude child ownership was lost") from exc
        finally:
            if owned:
                try:
                    # Reaps only after checking group ownership, including macOS zombie leaders.
                    cloud._reap_ssh_child(process)
                except (OSError, RuntimeError, AttributeError) as exc:
                    reason = type(exc.__cause__ or exc).__name__
                    raise ClaudeRefused(f"Claude group cleanup failed ({reason})") from exc
                self.evidence.pop("cleanup_phase")

    def submit(self, stream: _ClaudeStream) -> None:
        _recheck_claude_candidate(self.context, self.deadline)
        prompt = json.loads(self.context.prompt)
        prompt["requested_outcome"] = _gemini_review_outcome(
            self.context.args, prompt["requested_outcome"]
        )
        user = {"role": "user", "content": json.dumps(prompt, ensure_ascii=False)}
        request = {"type": "user", "message": user, "parent_tool_use_id": None, "session_id": ""}
        with self.db:
            # Bound the write while it is serialized with owner pauses and revisions.
            self.db.execute("BEGIN IMMEDIATE")
            _dispatch_time(
                self.db, self.context, require_active=True, attempt_deadline=self.deadline
            )
            if unreconciled_overrun(self.db):
                raise ClaudeRefused(OVERRUN_REFUSAL)
            self.evidence["billing_state"] = "open"
            rpc_send(stream.process, request, min(self.deadline, time.monotonic() + 2))

    def read(self, stream: _ClaudeStream) -> dict[str, Any]:
        try:
            message = rpc_read(stream.process, self.deadline, stream.buffer, _CLAUDE_MAX_FRAME)
            rate_limit = message.get("rate_limit_info", {})
            overage = message.get("type") == "rate_limit_event" and rate_limit.get("isUsingOverage")
        except (ValueError, TypeError, AttributeError, RecursionError) as exc:
            self.evidence["billing_state"] = "unconfirmed"
            raise ClaudeRefused("Claude review returned an unreadable billing frame") from exc
        if overage is True:
            _record_claude_billing(self.db, self.context.args, "subscription-overage")
            raise ClaudeRefused("Claude reported subscription overage; reconcile actual billing")
        return message


def _record_claude_billing(db: sqlite3.Connection, args: argparse.Namespace, kind: str) -> None:
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not subscription_billing_pending(db, args.run, args.attempt):
            event(db, args.run, f"subscription-overage:{args.attempt}", kind, {})


def _claude_text(message: dict[str, Any], model: str, session: str) -> list[str]:
    reply = message.get("message", {})
    if message.get("session_id") != session or reply.get("model") != model or message.get("error"):
        raise ClaudeRefused("Claude assistant response reported an error or a different route")
    pieces = []
    for block in reply.get("content", []):
        kind = block.get("type")
        if kind in ("tool_use", "server_tool_use", "mcp_tool_use"):
            raise ClaudeRefused("Claude review contained a tool-use block")
        if kind == "text" and isinstance(text := block.get("text"), str):
            pieces.append(text)
    return pieces


def _run_claude_process(admission: _ClaudeAdmission, route: dict[str, Any]) -> dict[str, Any]:
    context, deadline, evidence = admission.context, admission.deadline, admission.evidence
    model, effort = route["model"], route["effort"]
    env = _claude_env(_claude_profile(context.args.claude_config_dir))
    with _outside_dir(context.cwd) as cwd:
        email = _verify_claude_subscription(admission, cwd, env)
        _claude_profile(context.args.claude_config_dir)
        with admission.child("review", _claude_argv(model, effort), cwd, env) as process:
            stream = _ClaudeStream(process, deadline)
            usage = _claude_attest(stream, model, effort, email)
            evidence.update(model=model, effort=effort, model_provider="anthropic")
            evidence["account_type"] = "subscription"
            evidence["subscription_check"] = {"usage_percent": usage or "unknown"}
            if usage.get("maximum_window", 0) > 90:
                raise ClaudeRefused("Claude subscription has less than 10% remaining")
            admission.submit(stream)
            result = _claude_result(stream, model, effort, admission)
        if process.returncode != 0:
            raise ClaudeRefused("Claude review process did not exit successfully")
        return result


def _recheck_claude_candidate(context: DispatchContext, stop: float) -> None:
    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return _run_git(context.cwd, *args, check=check, timeout=min(10, stop - time.monotonic()))

    head = git("rev-parse", "HEAD", "origin/main").stdout.splitlines()
    if head != [context.args.candidate, context.args.base]:
        raise ValueError("Claude candidate or base moved")
    if git("symbolic-ref", "-q", "HEAD", check=False).returncode != 1:
        raise ValueError("Claude review worktree must remain detached")
    if git("status", "--porcelain", "--untracked-files=all").stdout.strip():
        raise ValueError("Claude review worktree is dirty")
    verify_worktree_documents(context.coordinator, context.cwd, context.approved_documents)
    if any(digest(path) != expected for path, expected in context.approved_documents.items()):
        raise ValueError("approved documents changed during Claude dispatch")


def _run_admitted_claude(
    db: sqlite3.Connection, context: DispatchContext, selected: dict[str, Any]
) -> dict[str, Any]:
    start = time.monotonic()
    result: dict[str, Any] = {"requested_service_tier": None, "observed_service_tier": None}
    code = 0
    deadline = None
    try:
        deadline = start + _dispatch_time(db, context, require_active=True)
        admission = _ClaudeAdmission(db, context, deadline, result)
        result.update(_run_claude_process(admission, selected["route"]))
        _recheck_claude_candidate(context, deadline)
    except subprocess.TimeoutExpired:
        result["error"], code = "Claude review timed out", 124
    except KeyboardInterrupt:
        result["error"], code = "Claude review interrupted", 130
    except ClaudeRefused as exc:
        result["error"], code = str(exc), 125
    except (*_REMOTE_ERRORS, AttributeError, RecursionError):
        # CLI responses and errors may contain private account or workspace data.
        result["error"], code = "Claude review failed attestation, execution or isolation", 125
    args = context.args
    if result.pop("billing_state", None):
        _record_claude_billing(db, args, "subscription-billing-unconfirmed")
    if phase := result.pop("cleanup_phase", None):
        with db:
            diagnostic = {"phase": phase, "reason": result["error"]}
            event(db, args.run, f"cleanup:{args.attempt}", "worker-cleanup-unconfirmed", diagnostic)
        raise ValueError(f"Claude {phase} process exit was not confirmed; attempt remains active")
    outcome = DispatchOutcome(result, code, round(time.monotonic() - start, 3), deadline)
    return finish_dispatch(db, context, selected, outcome)


def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    context = prepare_dispatch(args)
    with connect(args.db) as db:
        ensure_registry_schema(db)
        policy, remaining_seconds = authorize_dispatch(db, context)
        if args.service_tier is not None:
            command = cloud.build_ssh_codex_argv(context.remote[0]) if context.remote else None
            catalogue = read_service_tiers(context.cwd, min(remaining_seconds, 30), command=command)
            context = replace(context, service_tiers=catalogue)
            policy, remaining_seconds = authorize_dispatch(db, context)
        subscription = None
        if args.client == "gemini":
            _gemini_precheck(db, context, policy)
            subscription = _gemini_usage(context, remaining_seconds)
            policy, remaining_seconds = authorize_dispatch(db, context)
        branch = None
        if context.remote and context.cohort.role == "builder":
            prefix = policy["cloud"]["branch_prefix"]
            branch = cloud.derive_remote_branch(prefix, args.run, args.attempt)
        if context.remote:
            selected = admit_dispatch(
                db, context, policy, subscription=subscription, remaining=remaining_seconds
            )
            if args.client == "gemini":
                return _run_admitted_gemini(db, context, selected)
            outcome = _execute_remote(db, context, selected, branch)
            return finish_dispatch(
                db, context, selected, outcome, settle=outcome.result["remote_terminated"]
            )
        if args.client == "gemini":
            selected = admit_dispatch(db, context, policy, subscription=subscription)
            return _run_admitted_gemini(db, context, selected)
        selected = admit_dispatch(db, context, policy)
        if args.client == "claude":
            return _run_admitted_claude(db, context, selected)
        outcome = execute_dispatch(context, selected, remaining_seconds)
        return finish_dispatch(db, context, selected, outcome)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--cohort", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--attempt", required=True)
    parser.add_argument("--revision", type=int, required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--task")
    parser.add_argument("--reserve", type=int, required=True)
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--prompt", type=Path, required=True)
    parser.add_argument("--cwd", type=Path, required=True)
    parser.add_argument("--client", choices=("codex", "claude", "gemini"), required=True)
    parser.add_argument("--service-tier", choices=("priority", "ultrafast"))
    parser.add_argument("--claude-config-dir", type=Path)
    parser.add_argument("--candidate")
    parser.add_argument("--codespace")
    parser.add_argument("--remote-root")
    parser.add_argument("--publish-mode", choices=("bundle_only", "push_branch"))
    parser.add_argument("--pull-artifacts", action="append")
    parser.add_argument("--keep-worktree", action="store_true")
    parser.add_argument("--timeout", type=int, required=True)
    args = parser.parse_args()
    if args.task is None:
        args.task = args.attempt
    try:
        result = dispatch(args)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(json.dumps({"ok": False, "error": str(error)}), file=sys.stderr)
        return 2
    return int(result["returncode"])


if __name__ == "__main__":
    raise SystemExit(main())
