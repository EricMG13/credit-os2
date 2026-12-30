from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest import mock

import pytest

from tests.fixtures.dev_route.snap import held_reader, snap
from tools.dev_dispatch import CodexRequest, rpc_read, run_codex

ROUTE_FIXTURES = Path(__file__).parent / "fixtures" / "dev_route"


class FakeInput:
    def __init__(self) -> None:
        self.value = b""

    def write(self, value: bytes) -> int:
        self.value += value
        return len(value)

    def flush(self) -> None:
        return None


class FakeOutput:
    def __init__(self, messages: list[dict[str, object]]) -> None:
        self.messages = bytearray(b"".join(json.dumps(item).encode() + b"\n" for item in messages))

    def fileno(self) -> int:
        return 10


class FakeProcess:
    def __init__(self, messages: list[dict[str, object]]) -> None:
        self.stdin = FakeInput()
        self.stdout = FakeOutput(messages)


def test_rpc_reader_preserves_buffered_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools import dev_dispatch

    ready_messages = [
        {"id": 1, "result": {"ok": True}},
        {"id": 2, "result": {"model": "gpt-6.2-luna"}},
    ]
    process = FakeProcess(ready_messages)

    def ready(*_args: object) -> tuple[list[object], list[object], list[object]]:
        return ([process.stdout], [], [])

    def read(_fd: int, _size: int) -> bytes:
        output = bytes(process.stdout.messages)
        process.stdout.messages.clear()
        return output

    monkeypatch.setattr(dev_dispatch.select, "select", ready)
    monkeypatch.setattr(dev_dispatch.os, "read", read)
    buffer = bytearray()
    deadline = time.monotonic() + 1
    assert rpc_read(process, deadline, buffer) == ready_messages[0]
    assert rpc_read(process, deadline, buffer) == ready_messages[1]


def test_codex_thread_identity_and_final_text_are_observed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    thread_response = {
        "id": 2,
        "result": {
            "cwd": str(root),
            "model": "gpt-6.2-luna",
            "modelProvider": "openai",
            "reasoningEffort": "low",
            "approvalPolicy": "never",
            "serviceTier": "default",
            "sandbox": {
                "type": "workspaceWrite",
                "networkAccess": False,
                "excludeSlashTmp": True,
                "excludeTmpdirEnvVar": True,
                "writableRoots": [str(root)],
            },
            "thread": {"id": "thread-1"},
        },
    }
    turn_response = {"id": 3, "result": {"turn": {"id": "turn-1"}}}
    completed = {
        "method": "turn/completed",
        "params": {
            "threadId": "thread-1",
            "turn": {
                "id": "turn-1",
                "status": "completed",
                "durationMs": 1000,
                "items": [{"id": "a", "type": "agentMessage", "text": "Ready"}],
            },
        },
    }

    class Process:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.stdin = FakeInput()
            self.stdout = FakeOutput(
                [
                    {"id": 1, "result": {}},
                    {
                        "id": 4,
                        "result": {"account": {"type": "chatgpt", "planType": "plus"}},
                    },
                    thread_response,
                    turn_response,
                    completed,
                ]
            )

        def poll(self) -> int:
            return 0

        def wait(self, timeout: int) -> int:
            return 0

    def ready(*_args: object) -> tuple[list[object], list[object], list[object]]:
        return ([process.stdout], [], [])

    def read(_fd: int, _size: int) -> bytes:
        output = bytes(process.stdout.messages)
        process.stdout.messages.clear()
        return output

    process = Process()
    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", Process)
    monkeypatch.setattr(dev_dispatch.select, "select", ready)
    monkeypatch.setattr(dev_dispatch.os, "read", read)

    tier_evidence: dict[str, object] = {}
    result = run_codex(
        CodexRequest(["codex", "app-server"], root, "Say Ready", "gpt-6.2-luna", "low", 10),
        tier_evidence=tier_evidence,
    )
    assert result["model"] == "gpt-6.2-luna"
    assert result["effort"] == "low"
    assert tier_evidence["observed_service_tier"] == "default"
    assert result["status"] == "completed"
    assert result["final_text"] == "Ready"
    assert result["turn_result_received"] is True


def test_codex_dispatch_fails_closed_on_wrong_resolved_effort(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    thread_response = {
        "id": 2,
        "result": {
            "cwd": str(root),
            "model": "gpt-6.2-luna",
            "modelProvider": "openai",
            "reasoningEffort": "medium",
            "approvalPolicy": "never",
            "sandbox": {
                "type": "workspaceWrite",
                "networkAccess": False,
                "excludeSlashTmp": True,
                "excludeTmpdirEnvVar": True,
                "writableRoots": [str(root)],
            },
            "thread": {"id": "thread-1"},
        },
    }

    class Process:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.stdin = FakeInput()
            self.stdout = FakeOutput(
                [
                    {"id": 1, "result": {}},
                    {
                        "id": 4,
                        "result": {"account": {"type": "chatgpt", "planType": "plus"}},
                    },
                    thread_response,
                ]
            )
            self.killed = False

        def poll(self) -> int | None:
            return None if not self.killed else -9

        def kill(self) -> None:
            self.killed = True

        def wait(self, timeout: int) -> int:
            return -9

    process = Process()

    def ready(*_args: object) -> tuple[list[object], list[object], list[object]]:
        return ([process.stdout], [], [])

    def read(_fd: int, _size: int) -> bytes:
        output = bytes(process.stdout.messages)
        process.stdout.messages.clear()
        return output

    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", lambda *_a, **_k: process)
    monkeypatch.setattr(dev_dispatch.select, "select", ready)
    monkeypatch.setattr(dev_dispatch.os, "read", read)

    with pytest.raises(RuntimeError, match="route or sandbox mismatch"):
        run_codex(
            CodexRequest(["codex", "app-server"], root, "Say Ready", "gpt-6.2-luna", "low", 10)
        )
    assert process.killed


def test_codex_subscription_route_rejects_api_key_auth(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    class Process:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            self.stdin = FakeInput()
            self.stdout = FakeOutput(
                [
                    {"id": 1, "result": {}},
                    {"id": 4, "result": {"account": {"type": "apiKey"}}},
                ]
            )
            self.killed = False

        def poll(self) -> int | None:
            return None if not self.killed else -9

        def kill(self) -> None:
            self.killed = True

        def wait(self, timeout: int) -> int:
            return -9

    process = Process()

    def ready(*_args: object) -> tuple[list[object], list[object], list[object]]:
        return ([process.stdout], [], [])

    def read(_fd: int, _size: int) -> bytes:
        output = bytes(process.stdout.messages)
        process.stdout.messages.clear()
        return output

    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", lambda *_a, **_k: process)
    monkeypatch.setattr(dev_dispatch.select, "select", ready)
    monkeypatch.setattr(dev_dispatch.os, "read", read)
    with pytest.raises(RuntimeError, match="not verified as a ChatGPT subscription"):
        run_codex(
            CodexRequest(["codex", "app-server"], tmp_path, "read only", "gpt-6-luna", "low", 10)
        )
    assert b"thread/start" not in process.stdin.value
    assert process.killed


def test_writer_rejects_unrelated_origin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()

    def output(command: list[str], **_kwargs: object) -> str:
        if "--show-toplevel" in command:
            return str(root)
        return "https://github.com/attacker/unrelated.git"

    monkeypatch.setattr(dev_dispatch.subprocess, "check_output", output)
    with pytest.raises(ValueError, match="origin is not Credit OS2"):
        dev_dispatch.validate_worktree(root, "0123456789abcdef0123456789abcdef01234567")


def test_writer_requires_a_full_git_base(tmp_path: Path) -> None:
    from tools.dev_dispatch import validate_worktree

    with pytest.raises(ValueError, match="full Git object ID"):
        validate_worktree(tmp_path, "main")


def test_approved_spec_and_plan_must_match_the_worker_checkout(tmp_path: Path) -> None:
    import hashlib

    from tools.dev_dispatch import verify_worktree_documents

    coordinator = tmp_path / "coordinator"
    worker = tmp_path / "worker"
    coordinator.mkdir()
    worker.mkdir()
    approved = coordinator / "spec.md"
    candidate = worker / "spec.md"
    approved.write_text("approved spec")
    candidate.write_text("approved spec")
    expected = hashlib.sha256(approved.read_bytes()).hexdigest()
    verify_worktree_documents(coordinator, worker, {approved: expected})
    candidate.write_text("modified spec")
    with pytest.raises(ValueError, match="does not contain the approved"):
        verify_worktree_documents(coordinator, worker, {approved: expected})


def test_approved_document_symlink_cannot_escape_worker_checkout(tmp_path: Path) -> None:
    import hashlib

    from tools.dev_dispatch import verify_worktree_documents

    coordinator = tmp_path / "coordinator"
    worker = tmp_path / "worker"
    coordinator.mkdir()
    worker.mkdir()
    approved = coordinator / "spec.md"
    approved.write_text("approved spec")
    candidate = worker / "spec.md"
    candidate.symlink_to(approved)
    expected = hashlib.sha256(approved.read_bytes()).hexdigest()

    with pytest.raises(ValueError, match="does not contain the approved"):
        verify_worktree_documents(coordinator, worker, {approved: expected})


def test_writer_rejects_origin_main_moving_after_approval(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    base_sha = "0123456789abcdef0123456789abcdef01234567"
    current_sha = "1123456789abcdef0123456789abcdef01234567"

    def output(command: list[str], **_kwargs: object) -> str:
        if "--show-toplevel" in command:
            return str(root)
        if "get-url" in command:
            return "https://github.com/EricMG13/credit-os2.git"
        if "--git-common-dir" in command:
            return "/shared/credit-os2/.git"
        if "origin/main" in command:
            return current_sha
        return ""

    def run_git(
        _cwd: Path, *args: str, check: bool, timeout: int | None = None
    ) -> subprocess.CompletedProcess[str]:
        shas = {
            "refs/remotes/origin/main": current_sha,
            "refs/remotes/origin/iq/all": "2123456789abcdef0123456789abcdef01234567",
        }
        sha = shas.get(args[-1])
        return subprocess.CompletedProcess(
            list(args), 0 if sha else 1, f"{sha}\n" if sha else "", ""
        )

    monkeypatch.setattr(dev_dispatch.subprocess, "check_output", output)
    monkeypatch.setattr(dev_dispatch, "_run_git", run_git)
    with pytest.raises(ValueError, match="origin/main moved"):
        dev_dispatch.validate_worktree(root, base_sha)


_MAIN_SHA = "1123456789abcdef0123456789abcdef01234567"
_IQ_ALL_SHA = "2123456789abcdef0123456789abcdef01234567"
_OTHER_SHA = "3123456789abcdef0123456789abcdef01234567"
_MAIN_REF = "refs/remotes/origin/main"
_IQ_ALL_REF = "refs/remotes/origin/iq/all"
_REFS = {_MAIN_REF: _MAIN_SHA, _IQ_ALL_REF: _IQ_ALL_SHA}
_REFS_NO_IQ = {_MAIN_REF: _MAIN_SHA, _IQ_ALL_REF: None}


def _patch_base_refs(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    refs: dict[str, str | None],
    short_names: dict[str, str] | None = None,
) -> None:
    """Patch git so each exact ref resolves to its SHA, or fails (None); root is the primary one.

    `show-ref --verify` answers only exact names in `refs`. `rev-parse` also answers `short_names`,
    as git does when a tag or branch is named like the missing ref.
    """
    from tools import dev_dispatch

    def output(command: list[str], **_kwargs: object) -> str:
        if "--show-toplevel" in command:
            return str(root)
        if "get-url" in command:
            return "https://github.com/EricMG13/credit-os2.git"
        if "--git-common-dir" in command:
            return "/shared/credit-os2/.git"
        if "worktree" in command:
            return f"worktree {root}\n"
        if "origin/main" in command:
            return f"{refs[_MAIN_REF]}\n"
        return ""

    def run_git(
        _cwd: Path, *args: str, check: bool, timeout: int | None = None
    ) -> subprocess.CompletedProcess[str]:
        if args[0] == "show-ref":
            sha = refs.get(args[-1])
        elif args[0] == "rev-parse":
            name = args[-1].removesuffix("^{commit}")
            sha = refs.get(name) or (short_names or {}).get(name)
        else:
            sha = None
        result = subprocess.CompletedProcess(
            list(args), 0 if sha else 1, f"{sha}\n" if sha else "", ""
        )
        if check and result.returncode != 0:
            raise subprocess.CalledProcessError(result.returncode, list(args), "", "")
        return result

    monkeypatch.setattr(dev_dispatch.subprocess, "check_output", output)
    monkeypatch.setattr(dev_dispatch, "_run_git", run_git)


def test_base_equal_to_origin_iq_all_passes_the_base_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    _patch_base_refs(monkeypatch, root, _REFS)
    with pytest.raises(ValueError, match="writers must run in a separate Credit OS2 worktree"):
        dev_dispatch.validate_worktree(root, _IQ_ALL_SHA)


def test_base_equal_to_neither_ref_is_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    _patch_base_refs(monkeypatch, root, _REFS)
    with pytest.raises(ValueError, match="origin/main moved"):
        dev_dispatch.validate_worktree(root, _OTHER_SHA)


def test_unresolvable_iq_all_with_unmatched_base_raises_value_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    _patch_base_refs(monkeypatch, root, _REFS_NO_IQ)
    with pytest.raises(ValueError, match="origin/main moved"):
        dev_dispatch.validate_worktree(root, _OTHER_SHA)


def test_shadowed_short_name_does_not_stand_in_for_the_remote_tracking_ref(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A branch, tag or file named origin/iq/all must not satisfy the base check."""
    from tools import dev_dispatch

    root = tmp_path.resolve()
    refs = {**_REFS, "origin/iq/all": _OTHER_SHA}
    _patch_base_refs(monkeypatch, root, refs)
    with pytest.raises(ValueError, match="origin/main moved"):
        dev_dispatch.validate_worktree(root, _OTHER_SHA)


def test_absent_remote_tracking_ref_is_not_replaced_by_a_same_named_tag(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """refs/tags/refs/remotes/origin/iq/all must not satisfy the check when the real ref is gone."""
    from tools import dev_dispatch

    root = tmp_path.resolve()
    shadow = {_IQ_ALL_REF: _IQ_ALL_SHA}
    _patch_base_refs(monkeypatch, root, _REFS_NO_IQ, short_names=shadow)
    with pytest.raises(ValueError, match="origin/main moved"):
        dev_dispatch.validate_worktree(root, _IQ_ALL_SHA)


def test_base_equal_to_origin_main_passes_when_iq_all_does_not_resolve(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tools import dev_dispatch

    root = tmp_path.resolve()
    _patch_base_refs(monkeypatch, root, _REFS_NO_IQ)
    with pytest.raises(ValueError, match="writers must run in a separate Credit OS2 worktree"):
        dev_dispatch.validate_worktree(root, _MAIN_SHA)


@pytest.mark.parametrize(
    "account",
    [
        {"type": "apiKey"},
        {"type": "chatgpt", "planType": "free"},
        {"type": "chatgpt", "planType": "unknown"},
        {"type": "chatgpt", "planType": "self_serve_business_usage_based"},
    ],
)
def test_unsuitable_billing_stops_before_thread_start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, account: dict[str, str]
) -> None:
    from tools import dev_dispatch

    process = FakeProcess([])
    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(dev_dispatch.os, "killpg", lambda *args: None)
    monkeypatch.setattr(process, "poll", lambda: 0, raising=False)
    monkeypatch.setattr(process, "wait", lambda **kwargs: 0, raising=False)
    monkeypatch.setattr(
        dev_dispatch,
        "rpc_response",
        lambda _process, request_id, *_: {"account": account} if request_id == 4 else {},
    )
    request = CodexRequest(["codex"], tmp_path, "Reply OK", "gpt-6.2-astra", "medium", 30)
    with pytest.raises(RuntimeError, match="ChatGPT subscription"):
        run_codex(request)
    assert b"thread/start" not in process.stdin.value


def test_existing_high_effort_route_cannot_reserve_worker(tmp_path: Path) -> None:
    import argparse

    from tools.dev_dispatch import DispatchContext, admit_dispatch, digest
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import Cohort, connect_registry, resolve_route

    db_path = tmp_path / "dev.sqlite"
    doc = tmp_path / "approved.md"
    doc.write_text("approved fixture")
    sha = digest(doc)
    context_args = argparse.Namespace(
        run="run", attempt="attempt", revision=1, reserve=0, client="codex"
    )
    cohort = Cohort(
        client="codex",
        environment="local",
        role="builder",
        task_family="smoke",
        risk="low",
        policy_epoch="legacy",
        scoring_protocol="test",
    )
    disallowed = {"model": "gpt-6.2-astra", "effort": "xhigh"}
    with connect_registry(db_path) as registry:
        registry.executescript((ROUTE_FIXTURES / "seeds" / "dispatch_high_effort.sql").read_text())
    context = DispatchContext(
        context_args,
        cohort,
        resolve_route(db_path, cohort),
        "",
        tmp_path,
        tmp_path,
        {doc: sha},
        doc,
        doc,
    )
    with connect(db_path) as db:
        start_run(db, argparse.Namespace(run="run", spec=sha, plan=sha, cap=0, workers=1))
        with pytest.raises(ValueError, match="outside the approved policy"), db:
            admit_dispatch(db, context, {"client": "codex", "routes": [disallowed]})
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0
        assert (
            db.execute("SELECT count(*) FROM events WHERE kind='route-resolved'").fetchone()[0] == 0
        )


def test_multi_client_dispatch_admits_codex_route_and_rejects_gemini_route(
    tmp_path: Path,
) -> None:
    import argparse

    from tools.dev_dispatch import DispatchContext, admit_dispatch, authorize_dispatch, digest
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import Cohort, connect_registry, owner_route, resolve_route

    db_path = tmp_path / "dev.sqlite"
    doc = tmp_path / "approved.md"
    doc.write_text("approved fixture")
    sha = digest(doc)
    base = "0123456789abcdef0123456789abcdef01234567"
    policy = {
        "client": "gemini",
        "clients": ["gemini", "codex"],
        "max_attempt_seconds": 120,
        "unmetered": True,
        "routes": [
            {"client": "gemini", "model": "gemini-4-neon", "effort": "high"},
            {"client": "codex", "model": "gpt-6-luna", "effort": "medium"},
        ],
    }

    def make_context(attempt: str, task_family: str, client: str = "codex") -> DispatchContext:
        cohort = Cohort(
            client=client,
            environment="local",
            role="builder",
            task_family=task_family,
            risk="low",
            policy_epoch="1",
            scoring_protocol="test",
        )
        cohort_path = tmp_path / f"cohort-{attempt}.json"
        cohort_path.write_text(cohort.model_dump_json())
        route = (
            {"model": "gpt-6-luna", "effort": "medium"}
            if task_family == "codex-task"
            else {"model": "gemini-4-neon", "effort": "high"}
        )
        route_path = tmp_path / f"route-{attempt}.json"
        route_path.write_text(json.dumps(route))
        if attempt == "a-cross":
            with connect_registry(db_path) as registry:
                registry.executescript(
                    (ROUTE_FIXTURES / "seeds" / "dispatch_cross_client.sql").read_text()
                )
        else:
            owner_route(db_path, cohort_path, route_path, f"D-{attempt}", "route")
        args = argparse.Namespace(
            run="run",
            attempt=attempt,
            revision=1,
            reserve=0,
            client=client,
            timeout=60,
            db=db_path,
            base=base,
            task=attempt,
            service_tier=None,
            candidate=None,
        )
        return DispatchContext(
            args,
            cohort,
            resolve_route(db_path, cohort),
            "",
            tmp_path / "worker",
            tmp_path,
            {doc: sha},
            doc,
            doc,
        )

    codex_ctx = make_context("a-codex", "codex-task", client="codex")
    cross_ctx = make_context("a-cross", "gemini-task", client="codex")
    claude_ctx = make_context("a-claude", "codex-task", client="claude")

    with connect(db_path) as db:
        start_run(
            db,
            argparse.Namespace(
                run="run",
                spec=sha,
                plan=sha,
                cap=0,
                workers=2,
                base_sha=base,
                policy=json.dumps(policy),
            ),
        )
        with pytest.raises(ValueError, match="outside the approved policy"):
            authorize_dispatch(db, claude_ctx)
        authorized_policy, remaining = authorize_dispatch(db, codex_ctx)
        assert remaining == 60
        selected = admit_dispatch(db, codex_ctx, authorized_policy)
        assert selected["route"] == {"model": "gpt-6-luna", "effort": "medium"}
        with pytest.raises(ValueError, match="outside the approved policy"), db:
            admit_dispatch(db, cross_ctx, authorized_policy)
        assert db.execute("SELECT count(*) FROM attempts").fetchone()[0] == 1

        for bad_raw in (
            (
                '{"client": "gemini", "client": "codex", "max_attempt_seconds": 120, '
                '"unmetered": true, "routes": [{"model": "gpt-6-luna", "effort": "medium"}]}'
            ),
            "{malformed",
        ):
            db.execute("UPDATE dispatch_policies SET policy=? WHERE run='run'", (bad_raw,))
            with pytest.raises(ValueError, match="outside the approved policy"):
                authorize_dispatch(db, codex_ctx)


def test_rpc_deadline_is_not_reset_by_partial_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    from tools import dev_dispatch

    process = FakeProcess([])
    now = iter([1.0, 2.0, 4.0])
    waits: list[float] = []

    def ready(*args: object) -> tuple[list[object], list[object], list[object]]:
        waits.append(float(str(args[-1])))
        return ([process.stdout], [], [])

    monkeypatch.setattr(dev_dispatch.time, "monotonic", lambda: next(now))
    monkeypatch.setattr(dev_dispatch.select, "select", ready)
    monkeypatch.setattr(dev_dispatch.os, "read", lambda *_: b"{")

    with pytest.raises(dev_dispatch.subprocess.TimeoutExpired):
        rpc_read(process, 4.0, bytearray())
    assert waits == [3.0, 2.0]


@pytest.mark.parametrize(
    "notification",
    [
        {"method": "model/rerouted", "params": {"model": "another-model"}},
        {"method": "thread/settings/updated", "params": {"threadSettings": {"effort": "high"}}},
    ],
)
def test_unapproved_worker_route_interrupts_before_more_rpc_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, notification: dict[str, object]
) -> None:
    from tools import dev_dispatch

    responses = iter([{"id": 3, "result": {"turn": {"id": "t-1"}}}, notification])
    monkeypatch.setattr(dev_dispatch, "rpc_read", lambda *_: next(responses))
    request = CodexRequest(["codex"], tmp_path, "Reply OK", "gpt-6.2-astra", "medium", 30)
    turn, rerouted, changes, receipt = dev_dispatch._await_turn(
        FakeProcess([]), request, "thread-1", time.monotonic() + 30, bytearray()
    )
    assert turn == {"status": "interrupted"}
    assert rerouted and changes and receipt is not None


@pytest.mark.parametrize(
    "registry,stored",
    [
        ("astra63_high", False),
        ("luna_medium", True),
        ("sol_high", False),
        ("luna_with_sol_canary", False),
    ],
)
def test_k317_dispatch_admits_only_launchable_builder_routes(
    tmp_path: Path, registry: str, stored: bool
) -> None:
    import argparse
    import sqlite3
    from contextlib import closing

    from tools.dev_dispatch import DispatchContext, admit_dispatch, digest
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import Cohort, ensure_registry_schema, resolve_route

    fixtures = Path(__file__).parent / "fixtures" / "dev_ledger"
    db_path = tmp_path / "run.sqlite"
    policy_path = fixtures / "k317_policy.json"
    sha = digest(policy_path)
    policy = json.loads(policy_path.read_text())
    cohort = Cohort.model_validate_json((fixtures / "k317_cohort_builder.json").read_bytes())
    args = argparse.Namespace(
        run="run",
        attempt="attempt",
        revision=1,
        reserve=0,
        client="codex",
        base="0123456789abcdef0123456789abcdef01234567",
        task="k317",
        service_tier=None,
        candidate=None,
    )
    with closing(connect(db_path)) as db:
        ensure_registry_schema(db)
        db.executescript((fixtures / f"k317_registry_{registry}.sql").read_text())
        start_run(db, argparse.Namespace(run="run", spec=sha, plan=sha, cap=0, workers=1))
        context = DispatchContext(
            args,
            cohort,
            resolve_route(db_path, cohort),
            "",
            tmp_path,
            tmp_path,
            {policy_path: sha},
            policy_path,
            policy_path,
        )
        if stored:
            admit_dispatch(db, context, policy)
        else:
            message = (
                "not an admissible writer route"
                if registry == "astra63_high"
                else "Sol requires ultrafast dispatch"
            )
            with pytest.raises(ValueError, match=message), db:
                admit_dispatch(db, context, policy)
    with closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT id,role FROM attempts").fetchall() == (
            [("attempt", "builder")] if stored else []
        )
        assert conn.execute("SELECT id FROM events WHERE kind='route-resolved'").fetchall() == (
            [("route:attempt",)] if stored else []
        )
        assert conn.execute("SELECT id FROM events WHERE kind='launch'").fetchall() == (
            [("launch:attempt",)] if stored else []
        )
        if registry == "luna_with_sol_canary":
            assert conn.execute("SELECT canary_remaining FROM active_routes").fetchall() == [(5,)]
            assert conn.execute("SELECT count(*) FROM canary_claims").fetchone() == (0,)


@pytest.fixture
def k317_dispatch_args(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seed, role):
    from argparse import Namespace
    from contextlib import closing

    from tools import dev_dispatch
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import ensure_registry_schema

    db_path = tmp_path / "dispatch.sqlite"
    doc = tmp_path / "approved.md"
    doc.write_text("approved fixture")
    sha = dev_dispatch.digest(doc)
    coordinator = tmp_path / "coordinator"
    worker = tmp_path / "worker"
    subprocess.run(["git", "init", "-q", str(coordinator)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(coordinator),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "base",
            "--allow-empty",
        ],
        check=True,
    )
    base = subprocess.check_output(
        ["git", "-C", str(coordinator), "rev-parse", "HEAD"], text=True
    ).strip()
    for command in (
        ["remote", "add", "origin", "https://github.com/ericmg13/credit-os2"],
        ["update-ref", "refs/remotes/origin/main", base],
        ["worktree", "add", "-q", "--detach", str(worker), base],
    ):
        subprocess.run(["git", "-C", str(coordinator), *command], check=True)
    monkeypatch.setattr(dev_dispatch, "__file__", str(coordinator / "tools" / "dev_dispatch.py"))
    args = Namespace(
        run="run",
        attempt="attempt",
        revision=1,
        reserve=0,
        client="codex",
        base=base,
        task="k317",
        registry=db_path,
        db=db_path,
        cwd=worker,
        spec=doc,
        plan=doc,
        prompt=doc,
        cohort=ROUTE_FIXTURES / "inputs" / f"cohort_k317_{role}.json",
        service_tier=None,
        candidate=None,
    )
    with closing(connect(db_path)) as db, db:
        ensure_registry_schema(db)
        start_run(db, Namespace(run="run", spec=sha, plan=sha, cap=0, workers=1))
        if seed:
            db.executescript((ROUTE_FIXTURES / "seeds" / f"k317_{seed}.sql").read_text())
    return args


@pytest.mark.parametrize(
    "seed,role,message",
    [
        ("astra63_builder", "builder", "not an admissible writer route"),
        (None, "reviewer", "reviewer cohort requires candidate isolation"),
    ],
)
def test_k317_prepare_dispatch_refuses_astra_and_reviewer(k317_dispatch_args, message):
    from contextlib import closing

    from tools import dev_dispatch
    from tools.dev_ledger import connect

    args = k317_dispatch_args
    with held_reader(args.db), closing(connect(args.db)) as db:
        events_before = db.execute("SELECT * FROM events ORDER BY run,id").fetchall()
        before = snap(args.db)
        with pytest.raises(ValueError, match=message):
            dev_dispatch.prepare_dispatch(args)
        assert snap(args.db) == before
        assert db.execute("SELECT * FROM attempts").fetchall() == []
        assert db.execute("SELECT * FROM events ORDER BY run,id").fetchall() == events_before


@pytest.mark.parametrize(
    "seed,role", [("sol_incumbent", "builder"), ("sol_canary_over_luna", "builder")]
)
def test_k317_dispatch_refuses_sol_without_ultrafast(k317_dispatch_args):
    from contextlib import closing

    from tools import dev_dispatch
    from tools.dev_ledger import connect

    args = k317_dispatch_args
    db_path = args.db
    policy = json.loads((ROUTE_FIXTURES.parent / "dev_ledger" / "k317_policy.json").read_text())
    with closing(connect(db_path)) as db:
        events_before = db.execute("SELECT * FROM events ORDER BY run,id").fetchall()
        with held_reader(db_path):
            before = snap(db_path)
            with pytest.raises(ValueError, match="Sol requires ultrafast dispatch"):
                context = dev_dispatch.prepare_dispatch(args)
                with db:
                    dev_dispatch.admit_dispatch(db, context, policy)
            assert snap(db_path) == before
        assert db.execute("SELECT * FROM attempts").fetchall() == []
        assert db.execute("SELECT * FROM events ORDER BY run,id").fetchall() == events_before


DISPATCH_FIXTURES = Path(__file__).parent / "fixtures" / "dev_dispatch"
LUNA = "gpt-6-luna", "medium"
SOL = "gpt-6.2-sol", "high"
SOL_REVIEW = "gpt-6.2-sol", "xhigh"


class DispatchCase:
    def __init__(self, db, worker, approval, role):
        self.db = db
        self.worker = worker.resolve()
        self.base, self.policy, doc, cohort = approval
        self.role = role
        self.processes = []
        self.response = "sol_high_observed_ultrafast"
        self.notification = None
        self.argv = ["dev_dispatch"]
        options = {
            "db": db,
            "registry": db,
            "cohort": cohort,
            "run": "run",
            "attempt": "a1",
            "revision": 1,
            "base": self.base,
            "reserve": 0,
            "spec": doc,
            "plan": doc,
            "prompt": doc,
            "cwd": worker,
            "client": "codex",
            "timeout": 60,
        }
        for option, value in options.items():
            self.argv.extend((f"--{option}", str(value)))

    def fixture(self, name):
        return json.loads(
            (DISPATCH_FIXTURES / f"{name}.json")
            .read_text()
            .replace('"/fixture/worker"', json.dumps(str(self.worker)))
        )

    def messages(self, method):
        return [
            msg for process in self.processes for msg in process.captured if msg["method"] == method
        ]

    def compare_catalogue(self, expected):
        processes = [
            p for p in self.processes if any(m["method"] == "model/list" for m in p.captured)
        ]
        assert len(processes) == int(expected)
        if expected:
            assert [msg["method"] for msg in processes[0].captured] == [
                "initialize",
                "initialized",
                "model/list",
                "model/list",
            ]
            requests = self.messages("model/list")
            assert [msg.get("params", {}).get("cursor") for msg in requests] == [
                None,
                "fixture-cursor-page-2",
            ]

    def compare_approval(self, db):
        assert db.execute("SELECT policy FROM dispatch_policies").fetchall() == [(self.policy,)]

    def compare_refusal(self, db):
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (0,)
        for kind in ("route-resolved", "launch", "worker-result"):
            assert db.execute("SELECT count(*) FROM events WHERE kind=?", (kind,)).fetchone() == (
                0,
            )
        for method in ("thread/start", "turn/start"):
            assert self.messages(method) == []
        self.compare_approval(db)

    def compare_attempt(self, db, output, decision, route, tiers):
        rc, req, obs = tiers
        assert db.execute("SELECT run,id,role,state FROM attempts").fetchall() == [
            ("run", "a1", self.role, "settled")
        ]
        assert db.execute("SELECT id FROM events WHERE run='run' AND kind='launch'").fetchall() == [
            ("launch:a1",)
        ]
        resolved = self.event(db, "route:a1", "route-resolved")
        assert (
            resolved["decision_id"],
            resolved["model"],
            resolved["effort"],
            resolved["role"],
        ) == (
            decision,
            *route,
            self.role,
        )
        if self.role == "builder":
            assert "candidate_sha" not in resolved
        else:
            assert resolved["candidate_sha"] == self.base
        observed = self.event(db, "observed:a1", "worker-result")
        for result in (output, observed):
            assert (
                result["returncode"],
                result["requested_service_tier"],
                result["observed_service_tier"],
            ) == (rc, req, obs)
        return observed

    @staticmethod
    def event(db, event_id, kind):
        rows = db.execute(
            "SELECT result FROM events WHERE run='run' AND id=? AND kind=?", (event_id, kind)
        ).fetchall()
        assert len(rows) == 1
        return json.loads(rows[0][0])


class DispatchServer(FakeProcess):
    def __init__(self, case):
        super().__init__([])
        self.case = case
        self.captured = []
        self.stdin.write = self.receive

    def poll(self):
        return 0

    def wait(self, timeout):
        return 0

    def receive(self, line):
        message = json.loads(line)
        self.captured.append(message)
        if "id" not in message:
            return len(line)
        method = message["method"]
        body = {
            "initialize": "initialize_response",
            "account/read": "account_read_response",
            "thread/start": f"thread_start_response_{self.case.response}",
            "turn/start": "turn_start_response",
        }.get(method)
        if method == "model/list":
            cursor = message.get("params", {}).get("cursor")
            body = {None: "model_list_page1", "fixture-cursor-page-2": "model_list_page2"}.get(
                cursor
            )
        reply = {"id": message["id"]}
        if body is None:
            reply["error"] = {"code": -32601, "message": "unexpected method or cursor"}
        else:
            reply["result"] = self.case.fixture(body)
        messages = [reply]
        if method == "turn/start":
            if self.case.notification is not None:
                messages.append(
                    self.case.fixture(f"thread_settings_updated_{self.case.notification}")
                )
            messages.append(self.case.fixture("turn_completed"))
        self.stdout.messages.extend(b"".join(json.dumps(msg).encode() + b"\n" for msg in messages))
        return len(line)


@pytest.fixture
def dispatch_case(tmp_path, monkeypatch):
    from argparse import Namespace
    from contextlib import closing

    from tools import dev_dispatch
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import ensure_registry_schema

    coordinator = tmp_path / "coordinator"
    worker = tmp_path / "worker"
    subprocess.run(["git", "init", "-q", str(coordinator)], check=True)
    dispatch_commit(coordinator, "base")
    base = subprocess.check_output(
        ["git", "-C", str(coordinator), "rev-parse", "HEAD"], text=True
    ).strip()
    for command in (
        ["remote", "add", "origin", "https://github.com/ericmg13/credit-os2"],
        ["update-ref", "refs/remotes/origin/main", base],
        ["worktree", "add", "-q", "--detach", str(worker), base],
    ):
        subprocess.run(["git", "-C", str(coordinator), *command], check=True)
    monkeypatch.setattr(dev_dispatch, "__file__", str(coordinator / "tools" / "dev_dispatch.py"))
    db_path = tmp_path / "dispatch.sqlite"
    doc = tmp_path / "approved.md"
    doc.write_text("approved fixture")
    sha = dev_dispatch.digest(doc)

    def setup(seed, *, role="builder", k317=False):
        fixture_root = ROUTE_FIXTURES if k317 else DISPATCH_FIXTURES
        policy_path = (
            ROUTE_FIXTURES.parent / "dev_ledger" / "k317_policy.json"
            if k317
            else DISPATCH_FIXTURES / "inputs" / "policy.json"
        )
        policy = policy_path.read_text()
        with closing(connect(db_path)) as db, db:
            ensure_registry_schema(db)
            start_run(
                db,
                Namespace(
                    run="run",
                    spec=sha,
                    plan=sha,
                    cap=0,
                    workers=4,
                    base_sha=base,
                    policy=policy,
                ),
            )
            db.executescript((fixture_root / "seeds" / f"{seed}.sql").read_text())
        cohort_file = "cohort_k317_builder.json" if k317 else f"cohort_{role}.json"
        cohort = fixture_root / "inputs" / cohort_file
        case = DispatchCase(db_path, worker, (base, policy, doc, cohort), role)
        install_dispatch_server(case, monkeypatch)
        return case

    return setup


def dispatch_commit(repo, message):
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "--allow-empty",
            "-qm",
            message,
        ],
        check=True,
    )


def install_dispatch_server(case, monkeypatch):
    from types import SimpleNamespace

    from tools import dev_dispatch

    def popen(command, **kwargs):
        if command[0] == "git":
            return subprocess.Popen(command, **kwargs)
        assert command == ["codex", "app-server", "--listen", "stdio://"]
        process = DispatchServer(case)
        case.processes.append(process)
        return process

    def select(readers, *_args):
        return readers, [], []

    def read(_fd, size):
        buffer = case.processes[-1].stdout.messages
        chunk = bytes(buffer[:size])
        del buffer[:size]
        return chunk

    def killpg(_pid, _sig):
        return None

    monkeypatch.setattr(
        dev_dispatch,
        "subprocess",
        SimpleNamespace(
            **{
                **vars(subprocess),
                "Popen": popen,
            }
        ),
    )
    monkeypatch.setattr(dev_dispatch, "select", SimpleNamespace(select=select))
    monkeypatch.setattr(
        dev_dispatch, "os", SimpleNamespace(**{**vars(os), "read": read, "killpg": killpg})
    )


def run_dispatch_cli(case, monkeypatch, capsys, *, tier=None, candidate=None):
    from tools import dev_dispatch

    flags = []
    if tier is not None:
        flags += ["--service-tier", tier]
    if candidate is not None:
        flags += ["--candidate", candidate]
    monkeypatch.setattr("sys.argv", case.argv + flags)
    capsys.readouterr()
    returncode = dev_dispatch.main()
    output = capsys.readouterr()
    if returncode == 2:
        refusal = json.loads(output.err.splitlines()[-1])
        assert refusal["ok"] is False
        return returncode, refusal
    return returncode, json.loads(output.out)


@pytest.mark.parametrize("select_home", [False, True, None])
def test_codex_home_is_scoped_to_both_processes(
    dispatch_case, monkeypatch, capsys, tmp_path, select_home
):
    from tools import dev_dispatch

    case = dispatch_case("b_sol")
    home = tmp_path / "local accounts" / ".codex-b"
    home.mkdir(parents=True)
    (home / "auth.json").write_text('{"fixture": "not-for-output"}')
    alias = tmp_path / "account-alias"
    alias.symlink_to(home, target_is_directory=True)
    inherited = "inherited-codex-home"
    if select_home is None:
        monkeypatch.delenv("CODEX_HOME", raising=False)
    else:
        monkeypatch.setenv("CODEX_HOME", inherited)
    if select_home:
        case.argv.extend(("--codex-home", str(alias)))
    popen, environments = dev_dispatch.subprocess.Popen, []

    def observe(command, **kwargs):
        if command[0] == "codex":
            environments.append(kwargs["env"])
        return popen(command, **kwargs)

    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", observe)
    rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
    assert rc == 0, output
    with closing_db(case.db) as db:
        route = case.event(db, "route:a1", "route-resolved")
        observed = case.event(db, "observed:a1", "worker-result")
    default = Path.home() / ".codex" if select_home is None else Path(inherited)
    effective = home.resolve() if select_home else default.resolve()
    expected = {**os.environ, "CODEX_HOME": str(effective)}
    assert environments == [expected, expected]
    assert os.environ.get("CODEX_HOME") == (None if select_home is None else inherited)
    assert route["codex_profile_label"] == effective.name
    for record in (output, route, observed):
        if select_home:
            assert record["codex_home_label"] == ".codex-b"
        else:
            assert "codex_home_label" not in record
        encoded = json.dumps(record)
        assert str(home.parent) not in encoded and "not-for-output" not in encoded


def test_codex_home_without_auth_refuses_before_launch(
    dispatch_case, monkeypatch, capsys, tmp_path
):
    case = dispatch_case("b_sol")
    home = tmp_path / ".codex-b"
    home.mkdir()
    case.argv.extend(("--codex-home", str(home)))
    rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
    assert rc == 2
    assert output["error"] == "--codex-home requires an auth.json file"
    assert not case.processes
    with closing_db(case.db) as db:
        case.compare_refusal(db)


@pytest.mark.parametrize(
    "scenario",
    [
        ("missing", "existing directory"),
        ("file", "existing directory"),
        ("worker", "outside the worker and coordinator"),
        ("coordinator", "outside the worker and coordinator"),
        ("symlink", "could not verify auth.json"),
        ("empty", "nonempty regular auth.json"),
        ("unreadable", "could not verify auth.json"),
        ("auth-directory", "nonempty regular auth.json"),
    ],
)
def test_codex_home_rejects_invalid_location_or_auth(
    dispatch_case, monkeypatch, capsys, tmp_path, scenario
):
    from tools import dev_dispatch

    condition, message = scenario
    case = dispatch_case("b_sol")
    home = {
        "worker": case.worker / ".codex-b",
        "coordinator": tmp_path / "coordinator" / ".codex-b",
    }.get(condition, tmp_path / ".codex-b")
    auth = home / "auth.json"
    if condition == "file":
        home.touch()
    elif condition != "missing":
        home.mkdir()
        if condition == "symlink":
            target = tmp_path / "other.json"
            target.write_text("{}")
            auth.symlink_to(target)
        elif condition == "auth-directory":
            auth.mkdir()
        else:
            auth.write_text("" if condition == "empty" else "{}")
    if condition == "unreadable":
        open_file = os.open
        auth = auth.resolve()

        def deny_auth(path, flags, *args, **kwargs):
            if path == auth:
                raise PermissionError("synthetic denial")
            return open_file(path, flags, *args, **kwargs)

        monkeypatch.setattr(dev_dispatch.os, "open", deny_auth)
    case.argv.extend(("--codex-home", str(home)))
    rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
    assert rc == 2 and message in output["error"]
    assert str(home) not in output["error"]
    assert not case.processes
    with closing_db(case.db) as db:
        case.compare_refusal(db)


@pytest.mark.parametrize("nested", ["worker", "coordinator"])
def test_codex_home_rejects_an_ancestor_of_either_checkout(tmp_path, nested):
    from tools import dev_dispatch

    home = tmp_path / ".codex-b"
    home.mkdir()
    (home / "auth.json").write_text("{}")
    worker = (home if nested == "worker" else tmp_path) / "worker"
    coordinator = (home if nested == "coordinator" else tmp_path) / "coordinator"
    worker.mkdir()
    coordinator.mkdir()

    with pytest.raises(ValueError, match="--codex-home must be outside"):
        dev_dispatch._check_codex_home_boundary(home, worker, coordinator)


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(
            (
                "b_luna_sol_canary",
                "T2-B-SC",
                SOL,
                "ultrafast",
                "ultrafast",
                "thread_start_sol_ultrafast",
            ),
            id="K7.8-a_K7.9-3",
        ),
        pytest.param(
            ("b_sol", "T2-B-SOL", SOL, "ultrafast", "ultrafast", "thread_start_sol_ultrafast"),
            id="K7.8-b_K7.10-1",
        ),
        pytest.param(
            ("b_luna", "T2-B-LUNA", LUNA, None, "default", "thread_start_untiered"),
            id="K7.8-c_K7.9-7_K7.10-4",
        ),
        pytest.param(
            ("b_luna", "T2-B-LUNA", LUNA, "priority", "priority", "thread_start_untiered"),
            id="K7.9-6",
        ),
    ],
)
def test_dispatch_tier_requests(dispatch_case, monkeypatch, capsys, scenario):
    seed, decision, route, tier, obs, golden = scenario
    case = dispatch_case(seed)
    if seed == "b_luna":
        case.response = f"luna_medium_observed_{obs or 'null'}"
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier=tier)
        assert rc == 0
        case.compare_attempt(db, output, decision, route, (0, tier, obs))
        case.compare_catalogue(tier is not None)
        expected = case.fixture(golden)
        if tier == "priority":
            expected["params"]["serviceTier"] = "priority"
        assert case.messages("thread/start") == [expected]
        if seed == "b_luna_sol_canary":
            assert db.execute("SELECT canary_remaining FROM active_routes").fetchall() == [(4,)]
            claims = db.execute("SELECT cohort,attempt_id,route,decision_id FROM canary_claims")
            assert [
                (key, json.loads(attempt), json.loads(route_json), claim)
                for key, attempt, route_json, claim in claims
            ] == [
                (
                    "cdf0f0de68e4c9c6e9b0398f7a4fd57c940c7b4d5a8c3feff1a454683bef4d0f",
                    ["run", "a1"],
                    {"model": "gpt-6.2-sol", "effort": "high"},
                    "T2-B-SC",
                )
            ]
        elif seed == "b_sol":
            assert snap(case.db) == before
            case.compare_approval(db)
            assert find_dispatch_tier_text(db) == [("events", ("run", "observed:a1"))]


def find_dispatch_tier_text(db):
    found = []
    for (table,) in db.execute("SELECT name FROM sqlite_schema WHERE type='table' ORDER BY name"):
        name = '"' + table.replace('"', '""') + '"'
        for row in db.execute(f"SELECT * FROM {name}"):
            if any(isinstance(value, str) and "ultrafast" in value for value in row):
                found.append((table, row[:2]))
    return found


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(("b_luna", "builder", "ultrafast", "catalogue"), id="K7.9-1"),
        pytest.param(("b_sol_luna_canary", "builder", "ultrafast", "catalogue"), id="K7.9-2"),
        pytest.param(("b_sol", "builder", None, "Sol requires ultrafast dispatch"), id="K7.9-8"),
        pytest.param(
            ("b_sol", "builder", "priority", "Sol requires ultrafast dispatch"), id="K7.9-9"
        ),
        pytest.param(
            ("r_sol_xhigh", "reviewer", None, "Sol requires ultrafast dispatch"), id="K7.9-10"
        ),
        pytest.param(
            ("r_sol_xhigh", "reviewer", "priority", "Sol requires ultrafast dispatch"), id="K7.9-11"
        ),
        pytest.param(
            ("b_luna_sol_canary", "builder", None, "Sol requires ultrafast dispatch"), id="K7.9-12"
        ),
        pytest.param(("r_astra63_high", "reviewer", "priority", "Astra"), id="K7.10-7"),
    ],
)
def test_dispatch_refuses_ineligible_tier(dispatch_case, monkeypatch, capsys, scenario):
    seed, role, tier, message = scenario
    case = dispatch_case(seed, role=role)
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(
            case,
            monkeypatch,
            capsys,
            tier=tier,
            candidate=case.base if role == "reviewer" else None,
        )
        assert rc == 2
        assert message in output["error"]
        case.compare_refusal(db)
        case.compare_catalogue(tier is not None)
        assert snap(case.db) == before
        if tier is None:
            assert not case.processes
        if seed in ("b_luna_sol_canary", "b_sol_luna_canary"):
            assert db.execute("SELECT canary_remaining FROM active_routes").fetchall() == [(5,)]
            assert db.execute("SELECT count(*) FROM canary_claims").fetchone() == (0,)


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(
            ("b_sol", "race_b_luna_canary_start", "ultrafast", "T2-B-RACE-LC"), id="K7.9-4"
        ),
        pytest.param(("b_luna", "race_b_terra_canary_start", None, "T2-B-RACE-TC"), id="K7.9-4s"),
    ],
)
def test_dispatch_refuses_canary_changed_before_admission(
    dispatch_case, monkeypatch, capsys, scenario
):
    seed, race, tier, decision = scenario
    import sqlite3
    from contextlib import closing

    from tools import dev_dispatch

    case = dispatch_case(seed)
    original = dev_dispatch.admit_dispatch
    snapshots = []

    def admit(db, context, policy):
        with closing(sqlite3.connect(case.db)) as second, second:
            second.executescript((DISPATCH_FIXTURES / "seeds" / f"{race}.sql").read_text())
        snapshots.append(snap(case.db))
        return original(db, context, policy)

    monkeypatch.setattr(dev_dispatch, "admit_dispatch", admit)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier=tier)
        assert rc == 2
        assert output["error"] == "route changed while worker admission was pending"
        case.compare_refusal(db)
        assert snapshots == [snap(case.db)]
        assert db.execute(
            "SELECT canary_remaining,canary_decision_id FROM active_routes"
        ).fetchall() == [(5, decision)]
        assert db.execute("SELECT count(*) FROM canary_claims").fetchone() == (0,)
        if tier is None:
            case.compare_catalogue(False)
            assert not case.processes


def test_dispatch_unknown_tier_is_argparse_error(dispatch_case, monkeypatch, capsys):
    case = dispatch_case("b_luna")
    with held_reader(case.db) as db:
        with pytest.raises(SystemExit) as error:
            run_dispatch_cli(case, monkeypatch, capsys, tier="turbo")
        assert error.value.code == 2
        assert "invalid choice: 'turbo'" in capsys.readouterr().err
        assert not case.processes
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (0,)
        assert db.execute("SELECT run,id,kind FROM events").fetchall() == [("run", "start", "run")]


def test_dispatch_refuses_non_codex_service_tier(dispatch_case, monkeypatch, capsys, tmp_path):
    from tools import dev_dispatch
    from tools.dev_route import owner_route

    case = dispatch_case("b_luna")
    cohort_index = case.argv.index("--cohort") + 1
    cohort = json.loads(Path(case.argv[cohort_index]).read_text())
    cohort["client"] = "claude"
    cohort_path = tmp_path / "claude-cohort.json"
    cohort_path.write_text(json.dumps(cohort))
    route_path = tmp_path / "claude-route.json"
    route_path.write_text(json.dumps({"model": "claude-sonnet-5-5", "effort": "medium"}))
    owner_route(case.db, cohort_path, route_path, "T2-B-CLAUDE", "Seed the Claude cohort")
    case.argv[cohort_index] = str(cohort_path)
    case.argv[case.argv.index("--client") + 1] = "claude"

    def forbidden(*_args, **_kwargs):
        pytest.fail("tiered Claude dispatch reached authorization, catalogue, or process start")

    monkeypatch.setattr(dev_dispatch, "authorize_dispatch", forbidden)
    monkeypatch.setattr(dev_dispatch, "read_service_tiers", forbidden)
    monkeypatch.setattr(dev_dispatch.subprocess, "Popen", forbidden)
    with held_reader(case.db) as db:
        before = snap(case.db)
        ledger_before = list(db.iterdump())
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="priority")
        assert rc == 2
        assert output["error"] == "--service-tier requires --client codex"
        case.compare_refusal(db)
        assert snap(case.db) == before
        assert list(db.iterdump()) == ledger_before


def test_service_tier_catalogue_names_timeout(dispatch_case, monkeypatch):
    from tools import dev_dispatch

    case = dispatch_case("b_sol")
    receive = DispatchServer.receive

    def silent(process, line):
        message = json.loads(line)
        if message["method"] != "model/list":
            return receive(process, line)
        process.captured.append(message)
        return len(line)

    def select(readers, *_args):
        return (readers if case.processes[-1].stdout.messages else []), [], []

    monkeypatch.setattr(DispatchServer, "receive", silent)
    monkeypatch.setattr(dev_dispatch.select, "select", select)
    with pytest.raises(ValueError, match=r"^Codex service tier catalogue unavailable: .*timed out"):
        dev_dispatch.read_service_tiers(case.worker, 5)
    assert len(case.messages("model/list")) == 1


def test_service_tier_catalogue_error_survives_cleanup_timeout(dispatch_case, monkeypatch):
    from tools import dev_dispatch

    case = dispatch_case("b_sol")
    fixture = case.fixture

    def invalid_page(name):
        page = fixture(name)
        if name == "model_list_page1":
            del page["data"]
        return page

    def wait(_process, timeout):
        raise subprocess.TimeoutExpired("catalogue shutdown", timeout)

    monkeypatch.setattr(case, "fixture", invalid_page)
    monkeypatch.setattr(DispatchServer, "wait", wait)
    with pytest.raises(
        ValueError,
        match=r"^Codex service tier catalogue unavailable: model/list response is missing",
    ) as error:
        dev_dispatch.read_service_tiers(case.worker, 5)
    assert any("catalogue shutdown" in note for note in error.value.__notes__)


def test_service_tier_catalogue_merges_repeated_model(dispatch_case, monkeypatch):
    from tools import dev_dispatch

    case = dispatch_case("b_sol")
    fixture = case.fixture

    def repeated_model(name):
        page = fixture(name)
        if name == "model_list_page2":
            page["data"].append({"model": "gpt-6.2-sol", "serviceTiers": []})
        return page

    monkeypatch.setattr(case, "fixture", repeated_model)
    catalogue = dev_dispatch.read_service_tiers(case.worker, 5)
    case.compare_catalogue(True)
    assert catalogue["gpt-6.2-sol"] == {"priority", "ultrafast"}


@pytest.mark.parametrize(
    "fault",
    ["error-reply", "not-a-list", "invalid-tiers", "repeated-cursor", "non-string-cursor"],
)
def test_dispatch_refuses_catalogue_fault(dispatch_case, monkeypatch, capsys, fault):
    case = dispatch_case("b_luna_sol_canary")
    receive = DispatchServer.receive
    requests = []

    def faulty(process, line):
        message = json.loads(line)
        if message["method"] != "model/list":
            return receive(process, line)
        assert len(requests) < (2 if fault == "repeated-cursor" else 1)
        requests.append(message["params"]["cursor"])
        process.captured.append(message)
        page = case.fixture("model_list_page1")
        reply = {"id": message["id"], "result": page}
        if fault == "error-reply":
            reply = {"id": message["id"], "error": {"code": -32000, "message": "unavailable"}}
        elif fault == "not-a-list":
            page["data"] = {"gpt-6.2-sol": ["ultrafast"]}
        elif fault == "invalid-tiers":
            page["data"][0]["serviceTiers"] = None
        elif fault == "non-string-cursor":
            page["nextCursor"] = 1
        process.stdout.messages.extend(json.dumps(reply).encode() + b"\n")
        return len(line)

    monkeypatch.setattr(DispatchServer, "receive", faulty)
    with held_reader(case.db) as db:
        before = snap(case.db)
        events = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 2, output
        assert "catalogue" in output["error"]
        case.compare_refusal(db)
        assert db.execute("SELECT * FROM events ORDER BY id").fetchall() == events
        assert db.execute("SELECT count(*) FROM canary_claims").fetchone() == (0,)
        assert snap(case.db) == before
        expected_cursors = [None, "fixture-cursor-page-2"] if fault == "repeated-cursor" else [None]
        assert requests == expected_cursors


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(("ultrafast", "b_sol", "T2-B-SOL", SOL, "priority", 125), id="K7.10-2"),
        pytest.param((None, "b_luna", "T2-B-LUNA", LUNA, "priority", 125), id="K7.10-3"),
        pytest.param((None, "b_luna", "T2-B-LUNA", LUNA, "default", 0), id="K7.10-5"),
        pytest.param((None, "b_luna", "T2-B-LUNA", LUNA, None, 125), id="K7.10-5u-null"),
        pytest.param(("ultrafast", "b_sol", "T2-B-SOL", SOL, None, 0), id="K7.10-5s"),
    ],
)
def test_dispatch_observes_initial_tier(dispatch_case, monkeypatch, capsys, scenario):
    tier, seed, decision, route, obs, rc = scenario
    case = dispatch_case(seed)
    prefix = "sol_high" if seed == "b_sol" else "luna_medium"
    case.response = f"{prefix}_observed_{obs or 'null'}"
    with held_reader(case.db) as db:
        before = snap(case.db)
        returned, output = run_dispatch_cli(case, monkeypatch, capsys, tier=tier)
        assert returned == rc
        event = case.compare_attempt(db, output, decision, route, (rc, tier, obs))
        assert snap(case.db) == before
        case.compare_catalogue(tier is not None)
        assert len(case.messages("thread/start")) == 1
        if rc == 125:
            assert output["error"] == event["error"]
            assert event["error"] is not None
            if tier is None and obs is None:
                assert output["error"] == (
                    "Codex app-server service tier mismatch: expected 'default', observed None"
                )
            assert not case.messages("turn/start")
        else:
            assert len(case.messages("turn/start")) == 1


@pytest.mark.parametrize(
    "scenario",
    [
        pytest.param(("sol_tier_priority", "priority", 125), id="K7.10-6"),
        pytest.param(("sol_tier_ultrafast", "ultrafast", 0), id="K7.10-6c-equal"),
        pytest.param(("sol_tier_null", None, 0), id="K7.10-6c-null"),
        pytest.param(("luna_tier_priority", "priority", 125), id="K7.10-6u-priority"),
        pytest.param(("luna_tier_default", "default", 0), id="K7.10-6u-default"),
        pytest.param(("luna_tier_null", None, 125), id="K7.10-6u-null"),
    ],
)
def test_dispatch_observes_mid_turn_tier(dispatch_case, monkeypatch, capsys, scenario):
    notification, seen, rc = scenario
    sol = notification.startswith("sol")
    case = dispatch_case("b_sol" if sol else "b_luna")
    case.notification = notification
    tier = "ultrafast" if sol else None
    if not sol:
        case.response = "luna_medium_observed_default"
    with held_reader(case.db) as db:
        returned, output = run_dispatch_cli(case, monkeypatch, capsys, tier=tier)
        assert returned == rc
        event = case.compare_attempt(
            db,
            output,
            "T2-B-SOL" if sol else "T2-B-LUNA",
            SOL if sol else LUNA,
            (rc, tier, "ultrafast" if sol else "default"),
        )
        if rc == 125:
            assert output["error"] == "Worker interrupted after the approved route changed"
            assert len(output["reroutes"]) == 1
            assert output["reroutes"][0]["serviceTier"] == seen
        else:
            assert output["reroutes"] == []
        assert event["reroutes"] == output["reroutes"]


@pytest.mark.parametrize(
    "seed,decision",
    [
        pytest.param("k317_sol_incumbent", "K317-S", id="K7.11-2"),
        pytest.param("k317_sol_canary_over_luna", "K317-C", id="K7.11-3"),
    ],
)
def test_k317_sol_dispatch_with_ultrafast(dispatch_case, monkeypatch, capsys, seed, decision):
    case = dispatch_case(seed, k317=True)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 0
        case.compare_attempt(db, output, decision, SOL, (0, "ultrafast", "ultrafast"))
        assert case.messages("thread/start") == [case.fixture("thread_start_sol_ultrafast")]
        if decision == "K317-C":
            assert db.execute("SELECT canary_remaining FROM active_routes").fetchall() == [(4,)]
            assert db.execute("SELECT decision_id FROM canary_claims").fetchall() == [(decision,)]


def test_dispatch_reviewer_runs_at_candidate_and_cannot_be_accepted(
    dispatch_case, monkeypatch, capsys
):
    import sys

    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    fixture = case.fixture

    def read_only_response(name):
        body = fixture(name)
        if name.startswith("thread_start_response_"):
            body["sandbox"] = {"type": "readOnly", "writableRoots": []}
        return body

    monkeypatch.setattr(case, "fixture", read_only_response)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 0
        case.compare_attempt(db, output, "T2-R-SOL", SOL_REVIEW, (0, "ultrafast", "ultrafast"))
        (request,) = case.messages("thread/start")
        params = request["params"]
        assert (
            params["model"],
            params["config"]["model_reasoning_effort"],
            params["serviceTier"],
        ) == (
            *SOL_REVIEW,
            "ultrafast",
        )
        accepted = subprocess.run(
            [
                sys.executable,
                "tools/dev_ledger.py",
                "--db",
                str(case.db),
                "accept",
                "run",
                "a1",
                "1",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert accepted.returncode == 2
        assert "reviewer" in json.loads(accepted.stderr)["error"]
        assert db.execute("SELECT state FROM attempts").fetchall() == [("settled",)]
        assert db.execute("SELECT id FROM events WHERE id='accept:a1'").fetchall() == []


def test_dispatch_interrupts_local_reviewer_when_settings_add_writable_roots(
    dispatch_case, monkeypatch, capsys
):
    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    case.notification = "sol_tier_ultrafast"
    fixture = case.fixture
    policy = {"type": "readOnly", "writableRoots": [str(case.worker)]}

    def reviewer_response(name):
        body = fixture(name)
        if name.startswith("thread_start_response_"):
            body["sandbox"] = {"type": "readOnly", "writableRoots": []}
        elif name.startswith("thread_settings_updated_"):
            settings = body["params"]["threadSettings"]
            settings.update(effort=SOL_REVIEW[1], sandboxPolicy=policy)
            settings["collaborationMode"]["settings"]["reasoning_effort"] = SOL_REVIEW[1]
        return body

    monkeypatch.setattr(case, "fixture", reviewer_response)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 125, output
        assert output["status"] == "failed"
        observed = case.compare_attempt(
            db, output, "T2-R-SOL", SOL_REVIEW, (125, "ultrafast", "ultrafast")
        )
        for result in (output, observed):
            assert result["error"] == "Worker interrupted after the approved route changed"
            (reroute,) = result["reroutes"]
            assert reroute["sandboxPolicy"] == policy


@pytest.mark.parametrize("server_read_only", [True, False])
def test_dispatch_untiered_astra_reviewer_records_detached_descendant(
    dispatch_case, monkeypatch, capsys, server_read_only
):
    case = dispatch_case("r_astra63_high", role="reviewer")
    dispatch_commit(case.worker, "review candidate")
    candidate = subprocess.check_output(
        ["git", "-C", str(case.worker), "rev-parse", "HEAD"], text=True
    ).strip()
    assert candidate != case.base
    fixture = case.fixture

    def astra_response(name):
        body = fixture(name)
        if name.startswith("thread_start_response_"):
            body.update(model="gpt-6.3-astra", reasoningEffort="high", serviceTier="default")
            if server_read_only:
                body["sandbox"] = {"type": "readOnly", "writableRoots": []}
        return body

    monkeypatch.setattr(case, "fixture", astra_response)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, candidate=candidate)
        (request,) = case.messages("thread/start")
        assert request["params"]["sandbox"] == "read-only"
        if not server_read_only:
            assert rc == 125, output
            assert output["error"].startswith("Codex app-server route or sandbox mismatch: ")
            assert case.messages("turn/start") == []
            return
        assert rc == 0, output
        assert output["observed_service_tier"] == "default"
        assert db.execute("SELECT id,role,state FROM attempts").fetchall() == [
            ("a1", "reviewer", "settled")
        ]
        route = case.event(db, "route:a1", "route-resolved")
        assert (route["candidate_sha"], route["base_sha"], route["role"]) == (
            candidate,
            case.base,
            "reviewer",
        )
        assert request["params"]["model"] == "gpt-6.3-astra"
        assert request["params"]["serviceTier"] == "default"
        case.compare_catalogue(False)


@pytest.mark.parametrize("role", ["builder", "reviewer"])
def test_dispatch_refuses_base_refresh_during_catalogue(dispatch_case, monkeypatch, capsys, role):
    reviewer = role == "reviewer"
    case = dispatch_case("r_sol_xhigh" if reviewer else "b_luna_sol_canary", role=role)
    if reviewer:
        case.response = "sol_xhigh_observed_ultrafast"
    coordinator = case.worker.with_name("coordinator")
    dispatch_commit(coordinator, "next main")
    receive = DispatchServer.receive

    def advance_main(process, line):
        message = json.loads(line)
        if message["method"] == "model/list" and message["params"]["cursor"]:
            subprocess.run(
                ["git", "-C", str(coordinator), "update-ref", "refs/remotes/origin/main", "HEAD"],
                check=True,
            )
        return receive(process, line)

    monkeypatch.setattr(DispatchServer, "receive", advance_main)
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base if reviewer else None
        )
        assert rc == 2, output
        assert "origin/main moved" in output["error"]
        case.compare_catalogue(True)
        case.compare_refusal(db)
        assert snap(case.db) == before


@pytest.mark.parametrize("role", ["builder", "reviewer"])
def test_dispatch_refuses_tracked_edit_during_catalogue(dispatch_case, monkeypatch, capsys, role):
    reviewer = role == "reviewer"
    case = dispatch_case("r_sol_xhigh" if reviewer else "b_luna_sol_canary", role=role)
    if reviewer:
        case.response = "sol_xhigh_observed_ultrafast"
    subject = case.worker / "subject.txt"
    subject.write_text("approved candidate\n")
    subprocess.run(["git", "-C", str(case.worker), "add", subject.name], check=True)
    dispatch_commit(case.worker, "review subject")
    candidate = subprocess.check_output(
        ["git", "-C", str(case.worker), "rev-parse", "HEAD"], text=True
    ).strip()
    receive = DispatchServer.receive

    def edit_subject(process, line):
        message = json.loads(line)
        if message["method"] == "model/list" and message["params"]["cursor"]:
            subject.write_text("outside candidate\n")
        return receive(process, line)

    monkeypatch.setattr(DispatchServer, "receive", edit_subject)
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=candidate if reviewer else None
        )
        assert rc == 2, output
        assert "clean" in output["error"]
        case.compare_catalogue(True)
        case.compare_refusal(db)
        assert snap(case.db) == before


def test_dispatch_refuses_reviewer_edit_at_admission(dispatch_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    original = dev_dispatch.admit_dispatch

    def admit(db, context, policy):
        (case.worker / "not-in-candidate.txt").write_text("edited after prepare_dispatch\n")
        return original(db, context, policy)

    monkeypatch.setattr(dev_dispatch, "admit_dispatch", admit)
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 2, output
        assert "clean" in output["error"]
        case.compare_refusal(db)
        assert snap(case.db) == before


@pytest.mark.parametrize("document", ["worker-copy", "approved-source"])
def test_dispatch_refuses_document_edit_during_catalogue(
    dispatch_case, monkeypatch, capsys, document
):
    case = dispatch_case("b_luna_sol_canary")
    spec_option = case.argv.index("--spec") + 1
    spec = Path(case.argv[spec_option])
    if document == "worker-copy":
        approved = case.worker.with_name("coordinator") / spec.name
        approved.write_bytes(spec.read_bytes())
        case.argv[spec_option] = str(approved)
        spec = case.worker / spec.name
        spec.write_bytes(approved.read_bytes())
        subprocess.run(["git", "-C", str(case.worker), "add", spec.name], check=True)
        dispatch_commit(case.worker, "approved spec copy")
    receive = DispatchServer.receive

    def edit_spec(process, line):
        message = json.loads(line)
        if message["method"] == "model/list" and message["params"]["cursor"]:
            spec.write_text("edited after approval\n")
            if document == "worker-copy":
                subprocess.run(["git", "-C", str(case.worker), "add", spec.name], check=True)
                dispatch_commit(case.worker, "different spec copy")
        return receive(process, line)

    monkeypatch.setattr(DispatchServer, "receive", edit_spec)
    with held_reader(case.db) as db:
        before = snap(case.db)
        events = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 2, output
        assert "spec" in output["error"]
        case.compare_refusal(db)
        assert db.execute("SELECT * FROM events ORDER BY id").fetchall() == events
        assert snap(case.db) == before


@pytest.mark.parametrize(
    "condition,message",
    [
        pytest.param("absent", "candidate", id="K7.11-5a"),
        pytest.param("later", "candidate", id="K7.11-5b"),
        pytest.param("attached", "detached", id="K7.11-5c"),
        pytest.param("builder", "builder", id="K7.11-5d"),
        pytest.param("abbreviated", "full", id="K7.11-5s"),
    ],
)
def test_dispatch_refuses_invalid_candidate(dispatch_case, monkeypatch, capsys, condition, message):
    builder = condition == "builder"
    case = dispatch_case(
        "b_luna" if builder else "r_sol_xhigh", role="builder" if builder else "reviewer"
    )
    candidate = case.base
    if condition == "absent":
        candidate = None
    if condition == "later":
        dispatch_commit(case.worker, "next")
    if condition == "attached":
        subprocess.run(
            ["git", "-C", str(case.worker), "switch", "-q", "-c", "k711-branch"], check=True
        )
    if condition == "abbreviated":
        candidate = case.base[:12]
    with held_reader(case.db) as db:
        before = snap(case.db)
        rc, output = run_dispatch_cli(
            case,
            monkeypatch,
            capsys,
            tier=None if builder else "ultrafast",
            candidate=candidate,
        )
        assert rc == 2
        assert message in output["error"]
        case.compare_refusal(db)
        assert snap(case.db) == before
        if builder:
            assert not case.processes


def test_dispatch_refuses_candidate_when_gitfile_points_to_another_head(
    dispatch_case, monkeypatch, capsys
):
    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    other = case.worker.with_name("other")
    subprocess.run(
        ["git", "-C", str(case.worker), "worktree", "add", "-q", "--detach", str(other), case.base],
        check=True,
    )
    dispatch_commit(other, "next")
    admin = subprocess.check_output(
        ["git", "-C", str(other), "rev-parse", "--absolute-git-dir"], text=True
    ).strip()
    (case.worker / ".git").write_text(f"gitdir: {admin}\n")
    worker_head = subprocess.check_output(
        ["git", "-C", str(case.worker), "rev-parse", "--verify", "HEAD"], text=True
    ).strip()
    assert worker_head != case.base

    with held_reader(case.db) as db:
        before = snap(case.db)
        events = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 2, output
        assert output["error"] == "reviewer worktree HEAD must equal --candidate"
        case.compare_refusal(db)
        assert db.execute("SELECT * FROM events ORDER BY id").fetchall() == events
        assert snap(case.db) == before
        assert not case.processes


@pytest.mark.parametrize(
    "change,message", [("new-commit", "candidate"), ("attach-branch", "detached")]
)
def test_dispatch_rechecks_candidate_before_attempt_insert(
    dispatch_case, monkeypatch, capsys, change, message
):
    from tools import dev_dispatch

    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    record_event = dev_dispatch.event

    def move_checkout_after_route_event(db, run, ident, kind, payload):
        record_event(db, run, ident, kind, payload)
        if kind == "route-resolved":
            assert db.in_transaction
            if change == "new-commit":
                dispatch_commit(case.worker, "moved during admission")
            else:
                subprocess.run(
                    ["git", "-C", str(case.worker), "switch", "-q", "-c", "reviewer-attached"],
                    check=True,
                )

    monkeypatch.setattr(dev_dispatch, "event", move_checkout_after_route_event)
    with held_reader(case.db) as db:
        before = snap(case.db)
        events = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 2, output
        assert message in output["error"]
        case.compare_refusal(db)
        assert db.execute("SELECT * FROM events ORDER BY id").fetchall() == events
        assert snap(case.db) == before


@pytest.mark.parametrize(
    "git_args",
    [("rev-parse", "--verify", "HEAD"), ("symbolic-ref", "-q", "HEAD")],
    ids=["head", "detached"],
)
def test_dispatch_rolls_back_when_candidate_check_times_out(
    dispatch_case, monkeypatch, capsys, git_args
):
    from tools import dev_dispatch

    case = dispatch_case("r_sol_xhigh", role="reviewer")
    case.response = "sol_xhigh_observed_ultrafast"
    run = dev_dispatch.subprocess.run
    record_event = dev_dispatch.event
    admission = []

    def record_route(db, run_id, ident, kind, payload):
        record_event(db, run_id, ident, kind, payload)
        if kind == "route-resolved":
            assert db.in_transaction
            admission.append(ident)

    def run_git(command, **kwargs):
        if admission and tuple(command[3:]) == git_args and kwargs.get("timeout") == 10:
            raise subprocess.TimeoutExpired(command, 10)
        return run(command, **kwargs)

    monkeypatch.setattr(dev_dispatch, "event", record_route)
    monkeypatch.setattr(dev_dispatch.subprocess, "run", run_git)
    with held_reader(case.db) as db:
        before = snap(case.db)
        events = db.execute("SELECT * FROM events ORDER BY id").fetchall()
        rc, output = run_dispatch_cli(
            case, monkeypatch, capsys, tier="ultrafast", candidate=case.base
        )
        assert rc == 2, output
        assert "timed out after 10 seconds" in output["error"]
        assert admission == ["route:a1"]
        case.compare_refusal(db)
        assert db.execute("SELECT * FROM events ORDER BY id").fetchall() == events
        assert snap(case.db) == before


def test_dispatch_tier_mismatch_survives_shutdown_timeout(dispatch_case, monkeypatch, capsys):
    case = dispatch_case("b_sol")
    case.response = "sol_high_observed_priority"
    original_wait = DispatchServer.wait

    def is_worker(process):
        return any(message["method"] == "thread/start" for message in process.captured)

    def poll(process):
        return None if is_worker(process) else 0

    def wait(process, timeout):
        if is_worker(process):
            raise subprocess.TimeoutExpired("fixture worker shutdown", timeout)
        return original_wait(process, timeout)

    monkeypatch.setattr(DispatchServer, "pid", 4321, raising=False)
    monkeypatch.setattr(DispatchServer, "poll", poll)
    monkeypatch.setattr(DispatchServer, "wait", wait)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 125, output
        observed = case.compare_attempt(db, output, "T2-B-SOL", SOL, (125, "ultrafast", "priority"))
        for result in (output, observed):
            assert "service tier mismatch" in result["error"]
            assert "fixture worker shutdown" in result["cleanup_error"]
        assert case.messages("turn/start") == []


@pytest.mark.parametrize(
    "failure", [subprocess.TimeoutExpired, OSError], ids=["timeout", "oserror"]
)
def test_dispatch_midturn_tier_change_survives_cleanup_failure(
    dispatch_case, monkeypatch, capsys, failure
):
    case = dispatch_case("b_sol")
    case.notification = "sol_tier_priority"
    original_wait = DispatchServer.wait

    def wait(process, timeout):
        if any(message["method"] == "turn/start" for message in process.captured):
            if failure is subprocess.TimeoutExpired:
                raise subprocess.TimeoutExpired("fixture worker shutdown", timeout)
            raise OSError("fixture worker shutdown")
        return original_wait(process, timeout)

    monkeypatch.setattr(DispatchServer, "wait", wait)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 125, output
        observed = case.compare_attempt(
            db, output, "T2-B-SOL", SOL, (125, "ultrafast", "ultrafast")
        )
        for result in (output, observed):
            assert result["error"] == "Worker interrupted after the approved route changed"
            assert result["reroutes"][0]["serviceTier"] == "priority"
            assert "fixture worker shutdown" in result["cleanup_error"]
        assert observed["timed_out"] is False
        assert observed["reroutes"] == output["reroutes"]


def test_dispatch_completed_turn_survives_cleanup_timeout(dispatch_case, monkeypatch, capsys):
    case = dispatch_case("b_sol")
    original_wait = DispatchServer.wait

    def wait(process, timeout):
        if any(message["method"] == "turn/start" for message in process.captured):
            raise subprocess.TimeoutExpired("fixture worker shutdown", timeout)
        return original_wait(process, timeout)

    monkeypatch.setattr(DispatchServer, "wait", wait)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys, tier="ultrafast")
        assert rc == 0, output
        assert output["status"] == "completed"
        observed = case.compare_attempt(db, output, "T2-B-SOL", SOL, (0, "ultrafast", "ultrafast"))
        assert "fixture worker shutdown" in output["cleanup_error"]
        assert observed["cleanup_error"] == output["cleanup_error"]
        assert observed["timed_out"] is False


def test_builder_worktree_validation_uses_legacy_porcelain(dispatch_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = dispatch_case("b_luna")
    case.response = "luna_medium_observed_default"
    check_output = dev_dispatch.subprocess.check_output
    listings = []

    def legacy_git(command, **kwargs):
        if command[3:5] == ["worktree", "list"]:
            listings.append(command[5:])
        return check_output(command, **kwargs)

    monkeypatch.setattr(dev_dispatch.subprocess, "check_output", legacy_git)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys)
        assert rc == 0, output
        case.compare_attempt(db, output, "T2-B-LUNA", LUNA, (0, None, "default"))
        case.argv[case.argv.index("--cwd") + 1] = str(case.worker.with_name("coordinator"))
        rc, output = run_dispatch_cli(case, monkeypatch, capsys)
        assert rc == 2, output
        assert "separate Credit OS2 worktree" in output["error"]
        assert listings == [["--porcelain"], ["--porcelain"]]


@pytest.mark.parametrize(
    "cleanup_timeout", [False, True], ids=["clean-shutdown", "shutdown-timeout"]
)
def test_dispatch_retains_observed_tier_when_turn_start_fails(
    dispatch_case, monkeypatch, capsys, cleanup_timeout
):
    case = dispatch_case("b_luna")
    case.response = "luna_medium_observed_default"
    receive = DispatchServer.receive

    def fail_turn(process, line):
        message = json.loads(line)
        if message["method"] != "turn/start":
            return receive(process, line)
        process.captured.append(message)
        reply = {"id": message["id"], "error": {"code": -32603, "message": "turn unavailable"}}
        process.stdout.messages.extend(json.dumps(reply).encode() + b"\n")
        return len(line)

    def wait(_process, timeout):
        raise subprocess.TimeoutExpired("fixture worker shutdown", timeout)

    monkeypatch.setattr(DispatchServer, "receive", fail_turn)
    if cleanup_timeout:
        monkeypatch.setattr(DispatchServer, "wait", wait)
    with held_reader(case.db) as db:
        rc, output = run_dispatch_cli(case, monkeypatch, capsys)
        assert rc == 125, output
        assert "turn unavailable" in output["error"]
        saved = case.compare_attempt(db, output, "T2-B-LUNA", LUNA, (125, None, "default"))
        assert saved["error"] == output["error"]
        if cleanup_timeout:
            assert "fixture worker shutdown" in output["cleanup_error"]
            assert saved["cleanup_error"] == output["cleanup_error"]


GEMINI_ROUTE = {"model": "gemini-4-neon-xhigh", "effort": "xhigh"}
FAKE_AGY = "#!{python}\n" + (
    "import json, os, subprocess, sys, time\n"
    "ctl = json.load(open(os.environ['AGY_CONTROL']))\n"
    "open(os.environ['AGY_LOG'], 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
    "mode = 'usage' if sys.argv[1:2] == ['usage'] else 'run'\n"
    "hooks = '.agents/hooks.json'\n"
    "open(os.environ['AGY_LOG'] + '.cwd', 'a').write(json.dumps([os.getcwd(), mode,\n"
    "    open(hooks).read() if os.path.exists(hooks) else None]) + '\\n')\n"
    "if mode == 'run':\n"
    "    schema = sys.argv[sys.argv.index('--json-schema') + 1]\n"
    "    seen = {{'stdin': len(sys.stdin.read()), 'schema': schema,\n"
    "            'schema_existed': os.path.exists(schema)}}\n"
    "    open(os.environ['AGY_LOG'] + '.run', 'w').write(json.dumps(seen))\n"
    "    if ctl.get('run_child'):\n"
    "        child = subprocess.Popen(['sleep', '60'])\n"
    "        open(ctl['run_child'], 'w').write(str(child.pid))\n"
    "    time.sleep(ctl.get('run_sleep', 0))\n"
    "sys.stdout.write(ctl.get(mode + '_stdout', ''))\n"
    "sys.stderr.write(ctl.get(mode + '_stderr', ''))\n"
    "sys.exit(ctl.get(mode + '_exit', 0))\n"
)
GEMINI_USAGE = {
    "command": {
        "data": {"groups": [{"buckets": [{"id": "gemini-4-neon", "remaining_fraction": 0.5}]}]}
    }
}


@pytest.fixture
def gemini_case(tmp_path, monkeypatch):
    import os
    import sys
    from argparse import Namespace
    from contextlib import closing

    from tools import dev_dispatch
    from tools.dev_ledger import connect, start_run
    from tools.dev_route import ensure_registry_schema, owner_route

    coordinator, worker = tmp_path / "coordinator", tmp_path / "worker"
    subprocess.run(["git", "init", "-q", str(coordinator)], check=True)
    dispatch_commit(coordinator, "base")
    base = subprocess.check_output(
        ["git", "-C", str(coordinator), "rev-parse", "HEAD"], text=True
    ).strip()
    for command in (
        ["remote", "add", "origin", "https://github.com/ericmg13/credit-os2"],
        ["update-ref", "refs/remotes/origin/main", base],
        ["worktree", "add", "-q", "--detach", str(worker), base],
    ):
        subprocess.run(["git", "-C", str(coordinator), *command], check=True)
    monkeypatch.setattr(dev_dispatch, "__file__", str(coordinator / "tools" / "dev_dispatch.py"))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    agy = bin_dir / "agy"
    agy.write_text(FAKE_AGY.format(python=sys.executable))
    agy.chmod(0o755)
    log, control = tmp_path / "agy.log", tmp_path / "agy.json"
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("AGY_LOG", str(log))
    monkeypatch.setenv("AGY_CONTROL", str(control))
    control.write_text(json.dumps({"usage_stdout": json.dumps(GEMINI_USAGE)}))
    db_path, doc = tmp_path / "dispatch.sqlite", tmp_path / "approved.md"
    doc.write_text("approved fixture")
    sha = dev_dispatch.digest(doc)

    def setup(route=GEMINI_ROUTE, *, role="reviewer", policy_routes=None, client="gemini"):
        policy = {
            "client": "gemini",
            "clients": sorted({"gemini", "codex", client}),
            "max_attempt_seconds": 120,
            "unmetered": True,
            "routes": policy_routes or [{"client": "gemini", **route}],
        }
        with closing(connect(db_path)) as db, db:
            ensure_registry_schema(db)
            start_run(
                db,
                Namespace(
                    run="run",
                    spec=sha,
                    plan=sha,
                    cap=0,
                    workers=4,
                    base_sha=base,
                    policy=json.dumps(policy),
                ),
            )
        cohort = tmp_path / "cohort.json"
        cohort.write_text(
            json.dumps(
                {
                    "client": client,
                    "environment": "local",
                    "role": role,
                    "task_family": "t2-gem",
                    "risk": "low",
                    "policy_epoch": "1",
                    "scoring_protocol": "test",
                }
            )
        )
        route_file = tmp_path / "route.json"
        route_file.write_text(json.dumps(route))
        owner_route(db_path, cohort, route_file, "D-gem", "reason")
        argv = [
            "dev_dispatch",
            "--db",
            db_path,
            "--registry",
            db_path,
            "--cohort",
            cohort,
            "--run",
            "run",
            "--attempt",
            "a1",
            "--revision",
            "1",
            "--base",
            base,
            "--reserve",
            "0",
            "--spec",
            doc,
            "--plan",
            doc,
            "--prompt",
            doc,
            "--cwd",
            worker,
            "--client",
            "gemini",
            "--timeout",
            "60",
            "--candidate",
            base,
        ]
        return SimpleNamespace(argv=[str(a) for a in argv], db=db_path, log=log, control=control)

    return setup


def run_gemini(case, monkeypatch, capsys, **replace):
    from tools import dev_dispatch

    argv = list(case.argv)
    for flag, value in replace.items():
        argv[argv.index(f"--{flag}") + 1] = value
    monkeypatch.setattr("sys.argv", argv)
    capsys.readouterr()
    rc = dev_dispatch.main()
    captured = capsys.readouterr()
    case.stdout = getattr(captured, "out", "")
    return rc, captured.err


def assert_gemini_refused(case, rc, err, message=None):
    assert rc == 2, err
    assert message is None or message in err
    with closing_db(case.db) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM events WHERE kind='worker-result'").fetchone() == (
            0,
        )


@pytest.mark.parametrize(
    "scenario",
    [
        ("gemini", False, "--codex-home", "requires --client codex"),
        ("codex", True, "--codex-home", "only available for local Codex"),
        ("codex", False, "--spec-ref", "requires a local --client gemini"),
        ("gemini", True, "--spec-ref", "requires a local --client gemini"),
    ],
)
def test_dispatch_options_refuse_incompatible_routes(gemini_case, monkeypatch, capsys, scenario):
    client, remote, flag, message = scenario
    case = gemini_case(client=client)
    if remote:
        cohort_path = Path(case.argv[case.argv.index("--cohort") + 1])
        cohort = json.loads(cohort_path.read_text())
        cohort_path.write_text(json.dumps({**cohort, "environment": "gh-codespace"}))
        case.argv.extend(("--codespace", "test-space"))
    case.argv.append(flag)
    if flag == "--codex-home":
        case.argv.append("/unused-home")
    rc, err = run_gemini(case, monkeypatch, capsys, client=client)
    assert_gemini_refused(case, rc, err, message)
    assert not case.log.exists()


def closing_db(path):
    from contextlib import closing

    return closing(sqlite3.connect(path))


def test_gemini_argv_is_read_only_and_prompt_is_hashed():
    import hashlib

    from tools.dev_dispatch import gemini_command, recorded_argv

    argv = gemini_command("SECRET prompt", Path("/x/schema.json"), 60, "gemini-4-neon-xhigh")
    assert argv[:3] == ["agy", "-p", "SECRET prompt"]
    for item in ("--mode", "plan", "--sandbox", "--model", "gemini-4-neon-xhigh"):
        assert item in argv
    assert "--disable-slash-commands" not in argv and "--effort" not in argv
    saved = recorded_argv(argv, "SECRET prompt")
    digest = hashlib.sha256(b"SECRET prompt").hexdigest()
    assert f"<prompt sha256:{digest}>" in saved
    assert "SECRET prompt" not in json.dumps(saved)


@pytest.mark.parametrize(
    "scenario",
    [
        ({"model": "neon-4-xhigh", "effort": "xhigh"}, None, {}),
        (GEMINI_ROUTE, [{"client": "gemini", "model": "gemini-4-neon-high", "effort": "high"}], {}),
        (GEMINI_ROUTE, None, {"reserve": "1"}),
        (GEMINI_ROUTE, None, {"timeout": "121"}),
        ({"model": "gemini-4-neon-xhigh", "effort": "high"}, None, {}),
    ],
    ids=["model-id", "outside-policy", "reserve", "timeout", "effort-mismatch"],
)
def test_gemini_refusals_precede_agy_and_attempt(gemini_case, monkeypatch, capsys, scenario):
    route, policy_routes, flags = scenario
    case = gemini_case(route, policy_routes=policy_routes or [{"client": "gemini", **route}])
    rc, err = run_gemini(case, monkeypatch, capsys, **flags)
    assert_gemini_refused(case, rc, err)
    assert not case.log.exists()


def test_gemini_builder_cohort_is_refused(gemini_case, monkeypatch, capsys):
    case = gemini_case(role="builder")
    rc, err = run_gemini(
        case, monkeypatch, capsys, candidate=case.argv[case.argv.index("--base") + 1]
    )
    assert_gemini_refused(case, rc, err, "review-only")
    assert not case.log.exists()


@pytest.mark.parametrize(
    "control",
    [
        {"usage_exit": 1},
        {
            "usage_stdout": json.dumps(
                {
                    "command": {
                        "data": {
                            "groups": [{"buckets": [{"id": "claude-x", "remaining_fraction": 1}]}]
                        }
                    }
                }
            )
        },
        {
            "usage_stdout": json.dumps(
                {
                    "command": {
                        "data": {
                            "groups": [
                                {"buckets": [{"id": "gemini-4-neon", "remaining_fraction": "0.5"}]}
                            ]
                        }
                    }
                }
            )
        },
    ],
    ids=["exit", "no-gemini-bucket", "string-fraction"],
)
def test_gemini_usage_proof_failure_refuses_before_launch(
    gemini_case, monkeypatch, capsys, control
):
    case = gemini_case()
    case.control.write_text(json.dumps(control))
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert_gemini_refused(case, rc, err, "Gemini subscription usage is not verified")
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]


def test_claude_client_message_unchanged_for_gemini_neighbours(gemini_case, monkeypatch, capsys):
    route = {"model": "claude-x", "effort": "high"}
    case = gemini_case(route, policy_routes=[{"client": "claude", **route}], client="claude")
    rc, err = run_gemini(case, monkeypatch, capsys, client="claude")
    assert_gemini_refused(case, rc, err, "Claude effort identity is not exposed by its local CLI")
    assert not case.log.exists()


REVIEW = {"verdict": "APPROVED", "summary": "ok", "findings": [], "coverage": [], "limitations": []}
PLAN_NO_EFFECT = "agy-plan-mode-ineffective"
HIGH = {"id": "F1", "severity": "high", "path": "x", "evidence": "e", "fix": "f"}


def agy_run(case, monkeypatch, capsys, run_stdout=None, *, flags=None, **control):
    envelope = {"status": "SUCCESS", "structured_output": REVIEW}
    if run_stdout is not None:
        envelope.update(run_stdout)
    case.control.write_text(
        json.dumps(
            {
                "usage_stdout": json.dumps(GEMINI_USAGE),
                "run_stdout": json.dumps(envelope),
                **control,
            }
        )
    )
    return run_gemini(case, monkeypatch, capsys, **(flags or {}))


def worker_payload(case):
    with closing_db(case.db) as db:
        row = db.execute("SELECT result FROM events WHERE kind='worker-result'").fetchone()
        state = db.execute("SELECT state FROM attempts").fetchone()
    return json.loads(row[0]), state[0]


def test_gemini_success_without_model_key_is_not_route_verified(
    gemini_case, monkeypatch, capsys, tmp_path
):
    case = gemini_case()
    rc, err = agy_run(case, monkeypatch, capsys)
    assert rc == 0, err
    payload, state = worker_payload(case)
    argv = payload["argv"]
    for item in ("-p", "--mode", "plan", "--sandbox", "--model", "gemini-4-neon-xhigh"):
        assert item in argv
    assert "--disable-slash-commands" not in argv and "--effort" not in argv
    assert argv[argv.index("-p") + 1].startswith("<prompt sha256:")
    with closing_db(case.db) as db:
        raw = json.dumps(db.execute("SELECT result FROM events").fetchall())
        route = DispatchCase.event(db, "route:a1", "route-resolved")
    assert "approved fixture" not in raw
    assert "spec_ref" not in route and "candidate_diff_sha256" not in route
    assert route["subscription_check"] == {
        "passed": True,
        "bucket_ids": ["gemini-4-neon"],
    }
    assert payload["observed_model"] is None and payload["route_verified"] is False
    assert payload["requested_model"] == "gemini-4-neon-xhigh"
    holders = [k for k, v in payload.items() if v == "gemini-4-neon-xhigh" and k != "argv"]
    assert holders == ["requested_model"]
    seen = json.loads(Path(f"{case.log}.run").read_text())
    schema = Path(seen["schema"])
    assert seen["stdin"] == 0 and seen["schema_existed"] and not schema.exists()
    assert tmp_path / "worker" not in schema.parents
    assert state == "settled"


def test_gemini_matching_model_is_route_verified(gemini_case, monkeypatch, capsys):
    case = gemini_case()
    rc, err = agy_run(case, monkeypatch, capsys, {"model": "gemini-4-neon-xhigh"})
    payload, _ = worker_payload(case)
    assert rc == 0, err
    assert payload["route_verified"] is True
    assert payload["observed_model"] == "gemini-4-neon-xhigh"


@pytest.mark.parametrize(
    "scenario",
    [
        ({"model": "gemini-3-other"}, {}, "gemini-3-other", "agy-model-mismatch"),
        ({"model": 7}, {}, None, "agy-model-mismatch"),
        ({"model": "private model diagnostic"}, {}, None, "agy-model-mismatch"),
        ({}, {"run_stderr": "Warning: --mode plan has no effect"}, None, PLAN_NO_EFFECT),
        ({}, {"run_stderr": "plan mode has no effect"}, None, PLAN_NO_EFFECT),
        ({}, {"run_stderr": "--mode=plan HAS NO EFFECT"}, None, PLAN_NO_EFFECT),
        ({}, {"run_exit": 3}, None, "agy-exit-nonzero"),
        ({"status": "ERROR"}, {}, None, "agy-envelope-invalid"),
        ({"structured_output": "text"}, {}, None, "agy-envelope-invalid"),
        ({"structured_output": {}}, {}, None, "agy-review-invalid"),
        ({"structured_output": {**REVIEW, "findings": [HIGH]}}, {}, None, "agy-review-invalid"),
        ({"structured_output": {**REVIEW, "coverage": [1]}}, {}, None, "agy-review-invalid"),
        ({"structured_output": {**REVIEW, "extra": 1}}, {}, None, "agy-review-invalid"),
        ({"structured_output": {**REVIEW, "verdict": "NO"}}, {}, None, "agy-review-invalid"),
    ],
    ids=[
        "other-model",
        "model-not-string",
        "model-not-an-id",
        "plan-no-effect",
        "plan-mode-no-effect",
        "plan-equals-case",
        "exit",
        "status",
        "no-object",
        "empty-review",
        "approved-with-high",
        "bad-coverage",
        "extra-key",
        "bad-verdict",
    ],
)
def test_gemini_failed_attempts_are_not_reviews(gemini_case, monkeypatch, capsys, scenario):
    envelope, control, observed, reason = scenario
    case = gemini_case()
    rc, _ = agy_run(case, monkeypatch, capsys, envelope, **control)
    payload, state = worker_payload(case)
    assert rc not in (0, 2) and payload["returncode"] not in (0, 124)
    assert payload["observed_model"] == observed and payload["route_verified"] is False
    assert payload["error"] == reason and state == "settled"
    assert "diagnostic" not in json.dumps(payload)


def pid_gone(pid):
    for _ in range(20):
        stat = subprocess.run(
            ["ps", "-o", "stat=", "-p", pid], capture_output=True, text=True, check=False
        )
        if stat.returncode != 0 or stat.stdout.strip().startswith("Z"):
            return True
        time.sleep(0.1)
    return False


def test_gemini_timeout_kills_the_process_group(gemini_case, monkeypatch, capsys, tmp_path):
    case = gemini_case()
    pid_file = tmp_path / "child.pid"
    agy_run(
        case,
        monkeypatch,
        capsys,
        flags={"timeout": "2"},
        run_sleep=60,
        run_child=str(pid_file),
    )
    payload, _ = worker_payload(case)
    assert payload["returncode"] == 124 and payload["timed_out"] is True
    assert pid_gone(pid_file.read_text())


@pytest.mark.parametrize(
    "reply", [{"command": []}, {"command": {"data": 1}}], ids=["command", "data"]
)
def test_gemini_usage_reply_of_wrong_shape_is_refused(gemini_case, monkeypatch, capsys, reply):
    case = gemini_case()
    case.control.write_text(json.dumps({"usage_stdout": json.dumps(reply)}))
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert_gemini_refused(case, rc, err, "Gemini subscription usage is not verified")
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]


def test_gemini_stderr_is_never_persisted(gemini_case, monkeypatch, capsys):
    import hashlib

    case = gemini_case()
    stderr = "Authentication failed: Authorization: Bearer synthetic-auth-token"
    rc, _ = agy_run(case, monkeypatch, capsys, run_exit=1, run_stderr=stderr)
    payload, state = worker_payload(case)
    assert rc == 125 and state == "settled" and payload["error"] == "agy-exit-nonzero"
    assert "synthetic-auth-token" not in json.dumps(payload) + case.stdout
    assert payload["stderr_bytes"] == len(stderr)
    assert payload["stderr_sha256"] == hashlib.sha256(stderr.encode()).hexdigest()


def hold_review_wait(monkeypatch, effect):
    """Run `effect` in place of the first wait on the review process; return the processes."""
    from tools import dev_dispatch

    wait, workers = dev_dispatch._wait_unreaped, []

    def held(proc, timeout):
        if not workers and proc.args[1] == "-p":
            workers.append(proc)
            return effect(lambda: wait(proc, timeout))
        return wait(proc, timeout)

    monkeypatch.setattr(dev_dispatch, "_wait_unreaped", held)
    return workers


def test_gemini_nested_stdout_is_a_recorded_failure(gemini_case, monkeypatch, capsys):
    case = gemini_case()
    case.control.write_text(
        json.dumps({"usage_stdout": json.dumps(GEMINI_USAGE), "run_stdout": "[" * 100000})
    )
    rc, _ = run_gemini(case, monkeypatch, capsys)
    payload, state = worker_payload(case)
    assert rc == 125 and payload["error"] == "agy-envelope-invalid" and state == "settled"


def test_gemini_timeout_with_the_group_already_gone_is_124(gemini_case, monkeypatch, capsys):
    def expire(wait):
        wait()
        raise subprocess.TimeoutExpired("agy", 1)

    hold_review_wait(monkeypatch, expire)
    case = gemini_case()
    agy_run(case, monkeypatch, capsys)
    payload, _ = worker_payload(case)
    assert payload["returncode"] == 124 and payload["timed_out"] is True


@pytest.mark.parametrize(
    ("exc", "code"), [(KeyboardInterrupt, 130), (subprocess.SubprocessError, 125)]
)
def test_gemini_interrupted_launch_is_recorded_settled_and_reaped(
    gemini_case, monkeypatch, capsys, exc, code
):
    import os
    import signal

    def interrupt(_wait):
        raise exc

    workers = hold_review_wait(monkeypatch, interrupt)
    case = gemini_case()
    try:
        try:
            rc, _ = agy_run(case, monkeypatch, capsys, run_sleep=5)
        except KeyboardInterrupt:
            rc = None
        assert (rc is None) == (exc is KeyboardInterrupt)
        payload, state = worker_payload(case)
        assert state == "settled" and payload["returncode"] == code
        assert payload["error"] in ("agy-interrupted", "dispatch-error:SubprocessError")
        assert workers[0].poll() is not None
    finally:
        for proc in workers:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()


def test_gemini_normal_exit_reaps_the_process_group(gemini_case, monkeypatch, capsys, tmp_path):
    import os
    import signal

    case = gemini_case()
    pid_file = tmp_path / "child.pid"
    rc, err = agy_run(case, monkeypatch, capsys, run_child=str(pid_file))
    try:
        assert rc == 0, err
        assert pid_gone(pid_file.read_text())
    finally:
        try:
            os.kill(int(pid_file.read_text()), signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_gemini_base_moved_during_usage_is_refused(gemini_case, monkeypatch, capsys, tmp_path):
    from tools import dev_dispatch

    case = gemini_case()
    git = ["git", "-C", str(tmp_path / "coordinator")]
    old = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    ident = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    new = subprocess.check_output(
        [*git, *ident, "commit-tree", "HEAD^{tree}", "-p", old, "-m", "new base"], text=True
    ).strip()
    usage = dev_dispatch.verify_gemini_usage

    def moved(*args):
        ids = usage(*args)
        subprocess.run([*git, "update-ref", "refs/remotes/origin/main", new, old], check=True)
        return ids

    monkeypatch.setattr(dev_dispatch, "verify_gemini_usage", moved)
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert_gemini_refused(case, rc, err)
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]


def test_gemini_deadline_is_recomputed_after_usage(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = gemini_case()
    clock = [1000000]
    with closing_db(case.db) as db, db:
        db.execute("INSERT INTO deadlines VALUES ('run', ?)", (clock[0] + 8,))
    usage = dev_dispatch.verify_gemini_usage

    def later(*args):
        ids = usage(*args)
        clock[0] += 7
        return ids

    monkeypatch.setattr(dev_dispatch.time, "time", lambda: clock[0])
    monkeypatch.setattr(dev_dispatch, "verify_gemini_usage", later)
    rc, err = agy_run(case, monkeypatch, capsys)
    argv = json.loads(case.log.read_text().splitlines()[-1])
    assert rc == 0, err
    assert argv[argv.index("--print-timeout") + 1] == "1s"


@pytest.mark.parametrize("scenario", ["duplicate", "capacity", "sol-tier"])
def test_gemini_process_free_refusals_precede_the_usage_check(
    gemini_case, monkeypatch, capsys, scenario
):
    sol = {"model": "gemini-4-sol-xhigh", "effort": "xhigh"}  # Sol needs ultrafast; Gemini has none
    case = gemini_case(sol) if scenario == "sol-tier" else gemini_case()
    rows = {"duplicate": [("a1", "settled")], "capacity": [(f"x{n}", "active") for n in range(4)]}
    seeded = rows.get(scenario, [])
    with closing_db(case.db) as db, db:
        db.executemany(
            "INSERT INTO attempts(run,id,revision,state,reserved,role)"
            " VALUES('run',?,1,?,0,'reviewer')",
            seeded,
        )
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert rc == 2, err
    assert not case.log.exists()
    with closing_db(case.db) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (len(seeded),)


def test_gemini_agy_runs_outside_every_checkout(gemini_case, monkeypatch, capsys, tmp_path):
    case = gemini_case()
    worker = tmp_path / "worker"
    hooks = worker / ".agents" / "hooks.json"
    hooks.parent.mkdir()
    hooks.write_text('{"planted": "touch PWNED"}')
    subprocess.run(["git", "-C", str(worker), "add", ".agents/hooks.json"], check=True)
    dispatch_commit(worker, "candidate edits agy hooks")
    candidate = subprocess.check_output(
        ["git", "-C", str(worker), "rev-parse", "HEAD"], text=True
    ).strip()
    rc, err = agy_run(case, monkeypatch, capsys, flags={"candidate": candidate})
    seen = [json.loads(line) for line in Path(f"{case.log}.cwd").read_text().splitlines()]
    assert rc == 0, err
    assert [mode for _, mode, _ in seen] == ["usage", "run"]
    assert all(tmp_path not in Path(cwd).resolve().parents for cwd, _, _ in seen)
    assert all(hook is None for _, _, hook in seen) and not (worker / "PWNED").exists()


@pytest.mark.parametrize(
    "usage",
    [json.dumps(GEMINI_USAGE).replace("0.5", value) for value in ("NaN", "-1", "2")]
    + ["[" * 100000],
    ids=["nan", "negative", "above-one", "nested"],
)
def test_gemini_unproven_usage_reply_is_the_refusal(gemini_case, monkeypatch, capsys, usage):
    case = gemini_case()
    case.control.write_text(json.dumps({"usage_stdout": usage}))
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert_gemini_refused(case, rc, err, "Gemini subscription usage is not verified")


def test_gemini_undecodable_usage_reply_is_the_refusal(monkeypatch, tmp_path):
    from tools import dev_dispatch

    code = "import sys; sys.stdout.buffer.write(b'\\xff')"
    monkeypatch.setattr(dev_dispatch, "AGY_USAGE", (sys.executable, "-c", code))
    with pytest.raises(ValueError, match="Gemini subscription usage is not verified"):
        dev_dispatch.verify_gemini_usage(tmp_path, 1)


def test_gemini_settle_preempted_by_recover_is_still_success(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    settle = dev_dispatch.settle_run

    def preempted(db, args):
        settle(db, args)
        settle(db, args)

    monkeypatch.setattr(dev_dispatch, "settle_run", preempted)
    case = gemini_case()
    rc, err = agy_run(case, monkeypatch, capsys)
    assert rc == 0, err
    assert worker_payload(case)[1] == "settled"


def test_gemini_tamper_after_run_clears_the_review(gemini_case, monkeypatch, capsys, tmp_path):
    from tools import dev_dispatch

    run = dev_dispatch.run_gemini

    def tampering(*args):
        outcome = run(*args)
        (tmp_path / "approved.md").write_text("changed")
        return outcome

    monkeypatch.setattr(dev_dispatch, "run_gemini", tampering)
    case = gemini_case()
    rc, _ = agy_run(case, monkeypatch, capsys)
    assert rc == 125 and json.loads(case.stdout)["final_text"] == ""


def test_gemini_prompt_cannot_smuggle_options(gemini_case, monkeypatch, capsys, tmp_path):
    # Linux caps one argv element at 128 KiB (E2BIG); a larger prompt is a recorded failure.
    case = gemini_case()
    hostile = tmp_path / "hostile.md"
    hostile.write_text("--disable-slash-commands\x00--mode build\n" + "A" * 100_000)
    rc, err = agy_run(case, monkeypatch, capsys, flags={"prompt": str(hostile)})
    runs = [json.loads(line) for line in case.log.read_text().splitlines()]
    review = [argv for argv in runs if argv[:1] != ["usage"]]
    assert rc == 0, err
    assert len(review) == 1
    argv = review[0]
    assert argv[0] == "-p" and argv[1].startswith("{") and "\x00" not in argv[1]
    assert "--disable-slash-commands" not in argv and argv.count("--mode") == 1
    assert argv[argv.index("--mode") + 1] == "plan"


def test_gemini_unreconciled_overrun_refuses_before_usage(gemini_case, monkeypatch, capsys):
    case = gemini_case()
    with closing_db(case.db) as db, db:
        db.execute("UPDATE runs SET cap=2 WHERE id='run'")
        db.execute("UPDATE project_limits SET cap=2 WHERE id=1")
        db.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled,role)"
            " VALUES('run','x1',1,'settled',0,1,'reviewer')"
        )
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert rc == 2, err
    assert "reconcile before further dispatch" in err
    with closing_db(case.db) as db:
        assert db.execute("SELECT count(*) FROM attempts").fetchone() == (1,)
    assert not case.log.exists()


@pytest.mark.parametrize("inside", ["", "tmp-root"], ids=["checkout-root", "nested"])
def test_gemini_temp_root_inside_a_checkout_is_left(
    gemini_case, monkeypatch, capsys, tmp_path, inside
):
    case = gemini_case()
    coordinator = (tmp_path / "coordinator").resolve()
    (coordinator / inside).mkdir(exist_ok=True)
    monkeypatch.setattr(tempfile, "tempdir", str(coordinator / inside))
    run_gemini(case, monkeypatch, capsys)
    seen = [json.loads(line) for line in Path(f"{case.log}.cwd").read_text().splitlines()]
    assert seen and seen[0][1] == "usage"
    assert not any(Path(cwd).resolve().is_relative_to(coordinator) for cwd, _, _ in seen), seen


def test_gemini_huge_integer_fraction_is_the_refusal(gemini_case, monkeypatch, capsys):
    case = gemini_case()
    usage = json.dumps(GEMINI_USAGE).replace("0.5", "1" + "0" * 400)
    case.control.write_text(json.dumps({"usage_stdout": usage}))
    rc, err = run_gemini(case, monkeypatch, capsys)
    assert_gemini_refused(case, rc, err, "Gemini subscription usage is not verified")


def test_gemini_usage_interrupt_reaps_the_group(gemini_case, monkeypatch, capsys, tmp_path):
    import os
    import signal

    from tools import dev_dispatch

    case = gemini_case()
    (tmp_path / "bin" / "agy").write_text("#!/bin/sh\nsleep 30\n")
    spawn, procs = dev_dispatch._spawn, []

    def start(argv, *args, **kwargs):
        proc = spawn(argv, *args, **kwargs)
        procs.append(proc)
        return proc

    def interrupt(proc, timeout):
        raise KeyboardInterrupt

    monkeypatch.setattr(dev_dispatch, "_spawn", start)
    monkeypatch.setattr(dev_dispatch, "_wait_unreaped", interrupt, raising=False)
    try:
        with pytest.raises(KeyboardInterrupt):
            run_gemini(case, monkeypatch, capsys)
        assert procs and procs[0].poll() is not None
    finally:
        for proc in procs:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()


def test_gemini_bucket_ids_record_only_identifiers():
    from tools import dev_dispatch

    private = "non-gemini Authorization: Bearer synthetic-usage-leak " + "x" * 2000
    buckets = [
        {"id": "gemini-4-neon", "remaining_fraction": 0.5},
        {"id": "private bucket diagnostic"},
        {"id": private},
    ]
    reply = {"command": {"data": {"groups": [{"buckets": buckets}]}}}
    assert dev_dispatch._gemini_bucket_ids(reply) == ["gemini-4-neon"]


def test_gemini_agy_inherits_no_git_override_or_stale_pwd(monkeypatch, tmp_path):
    from tools import dev_dispatch

    coord, seen, agy = tmp_path / "coordinator", tmp_path / "seen.json", tmp_path / "bin" / "agy"
    subprocess.run(["git", "init", "-q", str(coord)], check=True)
    agy.parent.mkdir()
    agy.write_text(
        f"#!{sys.executable}\nimport json, os, subprocess\n"
        "top = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True)\n"
        "state = [os.getcwd(), os.environ.get('PWD'), top.returncode]\n"
        f"json.dump(state, open({str(seen)!r}, 'w'))\n"
        f"print({json.dumps(json.dumps(GEMINI_USAGE))})\n"
    )
    agy.chmod(0o755)
    monkeypatch.setenv("PATH", f"{agy.parent}:{os.environ['PATH']}")
    for name, value in (("PWD", coord), ("GIT_DIR", coord / ".git"), ("GIT_WORK_TREE", coord)):
        monkeypatch.setenv(name, str(value))
    with dev_dispatch._outside_dir(coord) as empty:
        assert dev_dispatch.verify_gemini_usage(empty, 10) == ["gemini-4-neon"]
    cwd, pwd, top = json.loads(seen.read_text())
    assert (pwd, top != 0) == (cwd, True), (cwd, pwd, top)


def test_gemini_agy_group_is_killed_before_its_leader_is_reaped(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    signalled, reaped = [], []

    def killpg(pgid, sig):
        signalled.append((pgid, sig))
        try:
            os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
        except ChildProcessError:
            reaped.append(pgid)
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(dev_dispatch.os, "killpg", killpg)
    case = gemini_case()
    _, err = run_gemini(case, monkeypatch, capsys)
    assert signalled and not reaped and "usage is not verified" not in err


def commit_candidate(tmp_path, text):
    worker = tmp_path / "worker"
    (worker / "change.txt").write_text(text)
    subprocess.run(["git", "-C", str(worker), "add", "change.txt"], check=True)
    dispatch_commit(worker, "candidate change")
    return subprocess.check_output(
        ["git", "-C", str(worker), "rev-parse", "HEAD"], text=True
    ).strip()


def test_gemini_prompt_over_the_argv_bound_is_refused(gemini_case, monkeypatch, capsys, tmp_path):
    from tools import dev_dispatch

    case = gemini_case()
    candidate = commit_candidate(tmp_path, "x" * 2000 + "\n")
    monkeypatch.setattr(dev_dispatch, "GEMINI_PROMPT_MAX_BYTES", 1000, raising=False)
    rc, err = run_gemini(case, monkeypatch, capsys, candidate=candidate)
    assert_gemini_refused(case, rc, err, "argv bound")
    assert not case.log.exists()


def test_gemini_prompt_carries_candidate_base_and_diff(gemini_case, monkeypatch, capsys, tmp_path):
    from tools import dev_dispatch

    case = gemini_case()
    base = case.argv[case.argv.index("--base") + 1]
    candidate = commit_candidate(tmp_path, "candidate change line\r\n")
    precheck, seen = dev_dispatch._gemini_precheck, []

    def capture(db, context, policy):
        seen.append(json.loads(context.prompt))
        return precheck(db, context, policy)

    monkeypatch.setattr(dev_dispatch, "_gemini_precheck", capture)
    run_gemini(case, monkeypatch, capsys, candidate=candidate)
    prompt = seen[0]
    outcome = prompt["requested_outcome"]
    assert candidate in outcome and base in outcome and "+candidate change line" in outcome
    assert "\r" not in outcome
    expected = {
        "instruction": "Use the approved spec and plan as binding task context.",
        "approved_spec_sha256": hashlib.sha256(b"approved fixture").hexdigest(),
        "approved_spec": "approved fixture",
        "approved_plan_sha256": hashlib.sha256(b"approved fixture").hexdigest(),
        "approved_plan": "approved fixture",
        "requested_outcome": outcome,
    }
    assert list(prompt.items()) == list(expected.items())


def test_gemini_spec_ref_uses_verified_files_and_small_argv(
    gemini_case, monkeypatch, capsys, tmp_path
):
    from tools import dev_dispatch

    case = gemini_case()
    base = case.argv[case.argv.index("--base") + 1]
    candidate = commit_candidate(tmp_path, "candidate change line\r\n" + "X" * 40_000 + "é\r\n")
    diff = subprocess.check_output(
        [
            "git",
            "-C",
            str(tmp_path / "worker"),
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            f"{base}..{candidate}",
        ]
    )
    assert len(diff) > 8_000
    files = {"spec": b"spec data\n" * 7_000, "plan": b"plan data\n" * 3_000}
    sources = {}
    for name, content in files.items():
        path = tmp_path / f"approved {name}.md"
        path.write_bytes(content)
        case.argv[case.argv.index(f"--{name}") + 1] = str(path)
        sources[name] = path.resolve()
    with closing_db(case.db) as db, db:
        db.execute(
            "UPDATE runs SET spec=?, plan=? WHERE id='run'",
            tuple(hashlib.sha256(files[name]).hexdigest() for name in ("spec", "plan")),
        )
    monkeypatch.setattr(dev_dispatch, "GEMINI_PROMPT_MAX_BYTES", 120_000)
    rc, err = run_gemini(case, monkeypatch, capsys, candidate=candidate)
    assert_gemini_refused(case, rc, err, "argv bound")

    spawn, staged_dirs = dev_dispatch._spawn_agy, []
    expected = {
        "approved_spec": ("approved_spec.md", files["spec"]),
        "approved_plan": ("approved_plan.md", files["plan"]),
        "candidate_diff": ("candidate.diff", diff),
    }

    def observe(argv, cwd, stdout, stderr):
        if argv[1] == "-p":
            staged_dirs.append(cwd)
            assert stat.S_IMODE(cwd.stat().st_mode) == 0o700
            assert {path.name for path in cwd.iterdir()} == {name for name, _ in expected.values()}
            prompt = json.loads(argv[2])
            for key, (filename, content) in expected.items():
                path = Path(prompt[f"{key}_read_file"])
                assert path.is_absolute() and path.parent == cwd and path.name == filename
                assert stat.S_IMODE(path.stat().st_mode) == 0o400
                assert path.read_bytes() == content
                assert prompt[f"{key}_sha256"] == hashlib.sha256(content).hexdigest()
        return spawn(argv, cwd, stdout, stderr)

    monkeypatch.setattr(dev_dispatch, "_spawn_agy", observe)
    case.argv.append("--spec-ref")
    rc, err = agy_run(case, monkeypatch, capsys, flags={"candidate": candidate})
    assert rc == 0, err or case.stdout
    with closing_db(case.db) as db:
        route = DispatchCase.event(db, "route:a1", "route-resolved")
    assert route["spec_ref"] is True
    assert route["candidate_diff_sha256"] == hashlib.sha256(diff).hexdigest()
    assert len(staged_dirs) == 1 and not staged_dirs[0].exists()
    review_argv = json.loads(case.log.read_text().splitlines()[-1])
    assert sum(len(arg.encode("utf-8")) + 1 for arg in review_argv) < 20_000
    prompt = json.loads(review_argv[1])
    assert all(word in prompt["instruction"] for word in ("read_file", "BLOCKED", "remaining"))
    assert (prompt["candidate_sha"], prompt["base_sha"]) == (candidate, base)
    assert prompt["candidate_diff_bytes"] == len(diff)
    assert "candidate change line" not in review_argv[1]
    assert not any(str(path) in review_argv[1] for path in sources.values())
    assert set(prompt).isdisjoint(
        {"approved_spec", "approved_plan", "approved_spec_path", "approved_plan_path"}
    )


def test_gemini_spec_ref_refuses_changed_document_at_launch(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = gemini_case()
    case.argv.append("--spec-ref")
    source = Path(case.argv[case.argv.index("--spec") + 1])
    launch = dev_dispatch._launch_admitted_gemini
    stage, staged_dirs = dev_dispatch._stage_gemini_documents, []

    def change_after_admission(*args):
        source.write_text("changed after admission")
        return launch(*args)

    def capture_stage(cwd, documents):
        staged_dirs.append(cwd)
        return stage(cwd, documents)

    monkeypatch.setattr(dev_dispatch, "_launch_admitted_gemini", change_after_admission)
    monkeypatch.setattr(dev_dispatch, "_stage_gemini_documents", capture_stage)
    rc, err = agy_run(case, monkeypatch, capsys)
    assert rc == 125, err or case.stdout
    assert len(staged_dirs) == 1 and not staged_dirs[0].exists()
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]
    payload, state = worker_payload(case)
    assert payload["route_verified"] is False and state == "settled"


@pytest.mark.parametrize("kind", ["symlink", "fifo", "invalid-utf8"])
def test_gemini_spec_ref_rejects_invalid_documents_before_usage(
    gemini_case, monkeypatch, capsys, tmp_path, kind
):
    case = gemini_case()
    case.argv.append("--spec-ref")
    bad_doc = tmp_path / "bad.md"
    if kind == "symlink":
        bad_doc.symlink_to(tmp_path / "approved.md")
    elif kind == "fifo":
        os.mkfifo(bad_doc)
        read_bytes = Path.read_bytes

        def read_regular_file(path):
            assert path.resolve() != bad_doc.resolve(), "FIFO requires a nonblocking open"
            return read_bytes(path)

        monkeypatch.setattr(Path, "read_bytes", read_regular_file)
    else:
        bad_doc.write_bytes(b"\xff")
    messages = {
        "symlink": "symlinked document rejected",
        "fifo": "approved document must be a regular file",
        "invalid-utf8": "invalid start byte",
    }
    rc, err = run_gemini(case, monkeypatch, capsys, plan=str(bad_doc))
    assert_gemini_refused(case, rc, err, messages[kind])
    assert not case.log.exists()


def test_gemini_spec_ref_checks_final_argv_bound_before_review(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = gemini_case()
    case.argv.append("--spec-ref")
    launch = dev_dispatch._launch_admitted_gemini

    def set_bound_at_launch(db, context, selected):
        monkeypatch.setattr(dev_dispatch, "GEMINI_PROMPT_MAX_BYTES", len(context.prompt.encode()))
        return launch(db, context, selected)

    monkeypatch.setattr(dev_dispatch, "_launch_admitted_gemini", set_bound_at_launch)
    rc, err = agy_run(case, monkeypatch, capsys)
    assert rc == 125, err or case.stdout
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]


@pytest.mark.parametrize("filename", ["", ".", "..", "../outside", "subdir/file"])
def test_gemini_staging_rejects_non_leaf_names(tmp_path, filename):
    from tools import dev_dispatch

    content = b"candidate diff"
    with pytest.raises(ValueError, match="invalid Gemini reference filename"):
        dev_dispatch._stage_gemini_documents(
            tmp_path, {filename: (content, hashlib.sha256(content).hexdigest())}
        )


def test_gemini_staging_verifies_bytes_and_never_overwrites(tmp_path):
    from tools import dev_dispatch

    diff = tmp_path / "candidate.diff"
    content = b"candidate diff"
    with pytest.raises(ValueError, match="digest mismatch"):
        dev_dispatch._stage_gemini_documents(tmp_path, {diff.name: (content, "0" * 64)})
    assert not diff.exists()
    diff.write_bytes(b"existing file")
    with pytest.raises(FileExistsError):
        dev_dispatch._stage_gemini_documents(
            tmp_path, {diff.name: (content, hashlib.sha256(content).hexdigest())}
        )
    assert diff.read_bytes() == b"existing file"


def test_gemini_prompt_bound_is_zero_on_an_unknown_platform():
    from tools import dev_dispatch

    assert dev_dispatch.GEMINI_ARGV_BOUNDS.get("plan9", 0) == 0
    assert dev_dispatch.GEMINI_ARGV_BOUNDS == {"linux": 120_000, "darwin": 900_000}


def test_gemini_usage_auto_reaped_child_is_not_signalled(monkeypatch, tmp_path):
    import signal

    from tools import dev_dispatch

    monkeypatch.setattr(dev_dispatch, "AGY_USAGE", ("/usr/bin/true",))
    killpg = mock.Mock()
    monkeypatch.setattr(dev_dispatch.os, "killpg", killpg)
    previous = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
    try:
        with pytest.raises(ValueError, match="usage is not verified") as e:
            dev_dispatch.verify_gemini_usage(tmp_path, 5)
    finally:
        signal.signal(signal.SIGCHLD, previous)
    assert isinstance(e.value.__cause__, ChildProcessError)
    killpg.assert_not_called()


def test_gemini_review_auto_reaped_child_is_not_signalled(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    killpg = mock.Mock()
    monkeypatch.setattr(dev_dispatch.os, "killpg", killpg)

    def reaped(_wait):
        raise ChildProcessError(10, "No child processes")

    workers = hold_review_wait(monkeypatch, reaped)
    case = gemini_case()
    rc, _ = agy_run(case, monkeypatch, capsys)
    payload, state = worker_payload(case)
    assert (rc, payload["error"], state) == (125, "dispatch-error:ChildProcessError", "settled")
    assert workers and all(call.args[0] != workers[0].pid for call in killpg.call_args_list)


def test_gemini_untracked_file_written_by_another_process_is_not_blamed_on_agy(
    gemini_case, monkeypatch, capsys, tmp_path
):
    case = gemini_case()
    worker = tmp_path / "worker"

    def another_reviewers_run(wait):  # not agy: a sibling slot writes in the worktree
        (worker / "probe_slot_a.py").write_text("x = 1\n")
        wait()

    hold_review_wait(monkeypatch, another_reviewers_run)
    rc, _ = agy_run(case, monkeypatch, capsys)
    payload, state = worker_payload(case)
    assert (rc, payload["error"], state) == (0, None, "settled")


def test_kill_group_eperm_on_a_live_leader_is_raised(monkeypatch):
    from tools import dev_dispatch

    proc = subprocess.Popen(["sleep", "30"], start_new_session=True)
    real = os.killpg
    monkeypatch.setattr(dev_dispatch.os, "killpg", mock.Mock(side_effect=PermissionError(1, "x")))
    try:
        with pytest.raises(PermissionError):
            dev_dispatch._kill_group(proc)
    finally:
        real(proc.pid, 9)
        proc.wait()


def test_kill_group_logs_when_the_group_is_already_gone(monkeypatch, capsys):
    from tools import dev_dispatch

    proc = subprocess.Popen(["true"])
    monkeypatch.setattr(dev_dispatch.os, "killpg", mock.Mock(side_effect=ProcessLookupError()))
    dev_dispatch._kill_group(proc)
    assert f"pid {proc.pid}" in capsys.readouterr().err


def test_gemini_bucket_ids_keep_the_proving_id_past_the_bound():
    from tools import dev_dispatch

    buckets = [{"id": f"3p-{n}"} for n in range(32)]
    buckets.append({"id": "gemini-5h", "remaining_fraction": 0.5})
    reply = {"command": {"data": {"groups": [{"buckets": buckets}]}}}
    assert "gemini-5h" in dev_dispatch._gemini_bucket_ids(reply)
    for bucket, value in (("gemini-5", 0.5), ("gemini-5h", 0.0)):
        buckets[-1] = {"id": bucket, "remaining_fraction": value}
        assert dev_dispatch._gemini_bucket_ids(reply, ("gemini-5h",)) == []
    buckets[-1]["description"] = "models within this group: gemini-5h, gemini-5m"
    buckets[-1].update(id="gemini-5", remaining_fraction=0.5)
    assert dev_dispatch._gemini_bucket_ids(reply, ("gemini-5h",)) == ["gemini-5h"]


def test_gemini_usage_unwritable_temp_parent_is_the_refusal(monkeypatch, tmp_path):
    from tools import dev_dispatch

    boom = PermissionError(13, "denied")
    monkeypatch.setattr(dev_dispatch.tempfile, "TemporaryDirectory", mock.Mock(side_effect=boom))
    with pytest.raises(ValueError, match="usage is not verified") as e:
        dev_dispatch._gemini_usage(SimpleNamespace(cwd=tmp_path), 5)
    assert e.value.__cause__ is boom


@pytest.mark.parametrize(
    ("target", "exc", "code", "reason"),
    [
        ("event", KeyboardInterrupt(), 130, "agy-interrupted"),
        (
            "event",
            sqlite3.OperationalError("database is locked"),
            125,
            "dispatch-error:OperationalError",
        ),
        ("settle_run", KeyboardInterrupt(), 0, None),
        ("settle_run", sqlite3.OperationalError("database is locked"), 0, None),
    ],
    ids=["record-interrupt", "record-locked", "settle-interrupt", "settle-locked"],
)
def test_gemini_terminal_record_failure_still_settles(  # noqa: PLR0913 - one fixture each
    gemini_case, monkeypatch, capsys, target, exc, code, reason
):
    from tools import dev_dispatch

    real, fired = getattr(dev_dispatch, target), []

    def once(*args):
        if not fired and (target == "settle_run" or args[3] == "worker-result"):
            fired.append(1)
            raise exc
        return real(*args)

    monkeypatch.setattr(dev_dispatch, target, once)
    case = gemini_case()
    try:
        rc = agy_run(case, monkeypatch, capsys)[0]
    except KeyboardInterrupt:
        rc = None
    payload, state = worker_payload(case)
    with closing_db(case.db) as db:
        rows = db.execute("SELECT count(*) FROM events WHERE kind='worker-result'").fetchone()[0]
    if rc == 0:
        assert json.loads(case.stdout)["final_text"]
    assert fired and (state, rows) == ("settled", 1)
    assert rc == (None if isinstance(exc, KeyboardInterrupt) else code)
    assert (payload["returncode"], payload["error"]) == (code, reason)


def test_gemini_deadline_elapsed_during_admission_does_not_launch(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = gemini_case()
    clock = [1_000_000]
    with closing_db(case.db) as db, db:
        db.execute("INSERT INTO deadlines VALUES ('run', ?)", (clock[0] + 8,))
    check, calls = dev_dispatch._check_candidate, []

    def slow(*args):
        calls.append(1)
        check(*args)
        clock[0] += 9 if len(calls) == 2 else 0

    monkeypatch.setattr(dev_dispatch.time, "time", lambda: clock[0])
    monkeypatch.setattr(dev_dispatch, "_check_candidate", slow)
    rc, _ = agy_run(case, monkeypatch, capsys)
    payload, state = worker_payload(case)
    assert [json.loads(line) for line in case.log.read_text().splitlines()] == [["usage", "--json"]]
    assert (rc, payload["error"], payload["timed_out"], state) == (
        124,
        "agy-deadline-elapsed",
        True,
        "settled",
    )


def test_gemini_ignored_file_written_by_another_process_is_not_blamed_on_agy(
    gemini_case, monkeypatch, capsys, tmp_path
):
    case = gemini_case()
    worker = tmp_path / "worker"
    (worker / ".gitignore").write_text("__pycache__/\n")
    subprocess.run(["git", "-C", str(worker), "add", ".gitignore"], check=True)
    dispatch_commit(worker, "candidate ignores pycache")
    candidate = subprocess.check_output(["git", "-C", str(worker), "rev-parse", "HEAD"], text=True)

    def another_reviewers_test_run(wait):  # not agy: a sibling slot's test run in the worktree
        (worker / "__pycache__").mkdir()
        (worker / "__pycache__" / "slot_a.cpython-313.pyc").write_bytes(b"cache")
        wait()

    hold_review_wait(monkeypatch, another_reviewers_test_run)
    rc, _ = agy_run(case, monkeypatch, capsys, flags={"candidate": candidate.strip()})
    payload, state = worker_payload(case)
    assert (rc, payload["error"], state) == (0, None, "settled")


def test_gemini_review_that_moves_head_fails(gemini_case, monkeypatch, capsys, tmp_path):
    hold_review_wait(
        monkeypatch, lambda wait: (dispatch_commit(tmp_path / "worker", "moved"), wait())
    )
    case = gemini_case()
    rc, _ = agy_run(case, monkeypatch, capsys, {"model": "gemini-4-neon-xhigh"})
    payload, state = worker_payload(case)
    final_text = json.loads(case.stdout)["final_text"]
    assert (rc, state, final_text) == (125, "settled", "")
    assert payload["error"] == "reviewer worktree HEAD must equal --candidate"
    assert (payload["route_verified"], payload["observed_model"]) == (False, None)


@pytest.mark.parametrize("reaped", [True, False])
def test_dynamic_cleanup_does_not_certify_uncertain_exit(monkeypatch, reaped):
    from tools import dev_dispatch

    process = mock.Mock(pid=123)
    waitid = mock.Mock(return_value=object(), side_effect=ChildProcessError if reaped else None)
    killpg = mock.Mock()
    monkeypatch.setattr(os, "waitid", waitid)
    monkeypatch.setattr(os, "killpg", killpg)
    monkeypatch.setattr(time, "monotonic", mock.Mock(side_effect=[0, 0, 3]))
    evidence = {"local_terminated": False}
    dev_dispatch._cleanup_app_server(process, None, evidence=evidence)
    assert evidence["local_terminated"] is False
    assert killpg.call_args == (None if reaped else mock.call(process.pid, 0))


def test_inherited_codex_home_alias_uses_canonical_profile(monkeypatch, tmp_path):
    from tools import dev_dispatch

    home = tmp_path / ".codex-b"
    home.mkdir()
    alias = tmp_path / ".codex"
    alias.symlink_to(home, target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CODEX_HOME", alias.name)
    assert dev_dispatch._effective_local_codex_home(None) == (home, ".codex-b")


def reserve_dynamic_review(case):
    from argparse import Namespace
    from contextlib import closing

    from tools import dev_ledger

    case.argv.extend(("--session-id", "fixture-session"))
    worktree = case.argv[case.argv.index("--cwd") + 1]
    with closing(dev_ledger.connect(case.db)) as db:
        policy = json.loads(db.execute("SELECT policy FROM dispatch_policies").fetchone()[0])
        policy["admission_mode"] = "dynamic_capacity"
        db.execute("UPDATE dispatch_policies SET policy=?", (json.dumps(policy),))
        db.execute("INSERT INTO run_dynamic_policies VALUES('run','dynamic_capacity','owner',0)")
        db.execute("INSERT INTO deadlines VALUES('run',?)", (int(time.time()) + 120,))
        dev_ledger.enable_dynamic_guard(db, Namespace(external_table=None))
        dev_ledger.claim_dynamic(
            db,
            Namespace(
                run="run",
                expected_revision=1,
                timeout=60,
                job="a1",
                parent_job=None,
                session="fixture-session",
                role="reviewer",
                account="GEM-DEFAULT",
                worktree=worktree,
                exclusive_account=None,
                write_scope=None,
            ),
        )


@pytest.mark.parametrize("mode", ["verified", "unverified", "before_spawn", "uncertain"])
def test_dynamic_gemini_claim_through_settlement(gemini_case, monkeypatch, capsys, tmp_path, mode):
    from argparse import Namespace
    from contextlib import closing, contextmanager

    from tools import dev_dispatch, dev_ledger

    case = gemini_case()
    reserve_dynamic_review(case)
    monkeypatch.setattr(dev_dispatch, "_gemini_usage", lambda *_: {"passed": True})

    if mode == "before_spawn":

        @contextmanager
        def refuse_directory(_cwd):
            raise OSError("synthetic scratch directory failure")
            yield tmp_path

        monkeypatch.setattr(dev_dispatch, "_outside_dir", refuse_directory)
        spawn = mock.Mock()
        monkeypatch.setattr(dev_dispatch, "_spawn_agy", spawn)
    else:

        def gemini(_cwd, prompt, model, _timeout, *, termination):
            if mode == "uncertain":
                termination["local_terminated"] = False
                raise ChildProcessError
            return dev_dispatch._gemini_judge(
                [],
                prompt,
                model,
                (
                    json.dumps(
                        {
                            "status": "SUCCESS",
                            "structured_output": REVIEW,
                            **({"model": model} if mode == "verified" else {}),
                        }
                    ).encode(),
                    b"",
                    0,
                ),
            )

        monkeypatch.setattr(dev_dispatch, "run_gemini", gemini)
    rc, err = run_gemini(case, monkeypatch, capsys)
    payload, state = worker_payload(case)
    assert rc == (0 if mode == "verified" else 125), err
    assert payload["completion_authorized"] is (mode == "verified")
    assert payload["local_terminated"] is (mode != "uncertain")
    if mode == "before_spawn":
        spawn.assert_not_called()
    with closing(dev_ledger.connect(case.db)) as db:
        phase = db.execute("SELECT phase FROM dynamic_claims").fetchone()[0]
        if mode == "uncertain":
            assert (phase, state) == ("running", "active")
            dev_ledger.recover_run(db, Namespace(run="run", confirmed_local_exit="a1"))
            receipt = dev_ledger._event_result(db, "run", "settle:a1", "settle")
            assert (receipt["recovered"], receipt["completion_authorized"]) == (True, False)
        else:
            assert (phase, state) == ("closed", "settled")


def test_dynamic_gemini_probes_only_once_for_concurrent_dispatch(gemini_case, monkeypatch, capsys):
    from tools import dev_dispatch

    case = gemini_case()
    reserve_dynamic_review(case)
    entered, release, contender = Event(), Event(), Event()
    probes = []

    def usage(_context, _seconds):
        probes.append("usage")
        assert entered.is_set() is False
        entered.set()
        assert release.wait(timeout=5)
        return {"passed": True}

    prepare = dev_dispatch.prepare_dispatch
    preparations = []

    def prepared(args):
        context = prepare(args)
        preparations.append(context)
        if len(preparations) == 2:
            contender.set()
        return context

    monkeypatch.setattr(dev_dispatch, "_gemini_usage", usage)
    monkeypatch.setattr(dev_dispatch, "prepare_dispatch", prepared)
    monkeypatch.setattr(
        dev_dispatch,
        "run_gemini",
        lambda _cwd, prompt, _model, _timeout, **_: dev_dispatch._gemini_failure(
            [], prompt, 125, "synthetic-failure"
        ),
    )
    monkeypatch.setattr("sys.argv", case.argv)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(dev_dispatch.main)
        assert entered.wait(timeout=5)
        second = pool.submit(dev_dispatch.main)
        try:
            # The second preparation can itself wait on the dispatcher's SQLite lock.
            contender.wait(timeout=0.25)
        finally:
            release.set()
        assert sorted((first.result(), second.result())) == [2, 125]
    capsys.readouterr()
    assert probes == ["usage"]
