"""Causal regression tests for S2b-2a Codespace dispatch fixes."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import time
from contextlib import closing, redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests import test_dev_codespace_staging as stg
from tools import dev_codespace as cloud
from tools import dev_dispatch, dev_ledger, dev_route

repos = stg.repos
DOC, commit, git = stg.DOC, stg.commit, stg.git
HOST, ROOT = "approved-cs", "/workspaces/credit-os2"
TREE = f"{ROOT}/.worktrees/dev-a"
SOL, GEM = ("gpt-6.2-sol", "high", "ultrafast"), ("gemini-4-neon-xhigh", "xhigh", "")
CODEX_OK = {"status": "completed", "rerouted": False, "turn_result_received": True}
REVIEW = {"verdict": "APPROVED", "summary": "Reviewed", "findings": [], "coverage": []}
REVIEW["limitations"] = []
LOCKED = sqlite3.OperationalError("database is locked")
LOCK_ERROR = "dispatch-error:OperationalError"
SB_OK = {"type": "workspaceWrite", "networkAccess": False, "excludeSlashTmp": True}
SB_OK |= {"excludeTmpdirEnvVar": True, "writableRoots": [TREE]}
CPOL = {"environments": ["gh-codespace"], "codespaces": [HOST], "remote_root": ROOT}
CPOL |= {"branch_prefix": "cloud-dev/", "publish": "bundle_only"}
COHORT = {"environment": "gh-codespace", "risk": "high", "task_family": "fx", "policy_epoch": "s2b"}


def _boom(exc: BaseException) -> Any:
    return lambda *a, **k: (_ for _ in ()).throw(exc)


@dataclass
class Env:
    tmp: Path
    upstream: Path
    local: Path
    base: str
    cand: str
    db: Path
    mp: pytest.MonkeyPatch
    hashes: tuple[str, str] = ("", "")
    pruned: list[bool] = field(default_factory=list)
    pub: dict[str, Any] = field(default_factory=dict)
    deadlines: dict[str, int] = field(default_factory=dict)

    def c(self, name: str, val: Any) -> None:
        self.mp.setattr(cloud, name, val)

    def d(self, name: str, val: Any) -> None:
        self.mp.setattr(dev_dispatch, name, val)

    def ok_codex(self, **extra: Any) -> None:
        result = {**CODEX_OK, "remote_terminated": True, **extra}
        self.d("_run_codex_guarded", lambda *a, **k: (result.copy(), 0))

    def gemini_reply(self, model: str) -> None:
        self.d("_gemini_usage", lambda *a: {"passed": True, "bucket_ids": [GEM[0]]})
        reply = {"status": "SUCCESS", "model": model, "structured_output": REVIEW}
        self.c("run_remote_gemini_review", lambda *a, **k: (json.dumps(reply).encode(), b"", 0))

    def cli(self, client: str = "codex", **opt: Any) -> int:
        tdb, run = opt.get("db_p", self.db), opt.get("run", "dev")
        m, e, tier = GEM if client == "gemini" else SOL
        role = "reviewer" if client == "gemini" else "builder"
        ch = dev_route.Cohort(**COHORT, client=client, role=role, scoring_protocol="s2b")
        (cfile := self.tmp / "cohort.json").write_text(ch.model_dump_json())
        sel = dev_route.Route(model=m, effort=e)
        pol = {"client": client, "routes": [sel.model_dump()], "unmetered": True}
        mode = opt.get("publish_mode", "bundle_only")
        pol |= {"max_attempt_seconds": 8, "cloud": CPOL | {"publish": mode}}
        ap_d = {"run": run, "cap": 0, "workers": 4, "base_sha": self.base, "spec": self.hashes[0]}
        if run not in self.deadlines:
            self.deadlines[run] = int(time.time()) + opt.get("offset", 60)
        ap_d |= {"plan": self.hashes[1], "deadline": self.deadlines[run]}
        ap_d["policy"] = json.dumps(dev_ledger.parse_policy_json(json.dumps(pol)))
        with closing(dev_ledger.connect(tdb)) as db, redirect_stdout(io.StringIO()):
            dev_ledger.start_run(db, argparse.Namespace(**ap_d))
            dev_route.ensure_registry_schema(db)
            dev_route.write_route(db, dev_route.RouteUpdate(ch, sel, run, "owner-override", "fx"))
        argv = (
            f"dev_dispatch.py --db {tdb} --registry {tdb} --cohort {cfile} --run {run} "
            f"--attempt a --revision 1 --base {self.base} --reserve 0 --spec {self.local / DOC} "
            f"--plan {self.tmp / 'plan.md'} --prompt {self.tmp / 'brief.md'} --cwd {self.local} "
            f"--client {client} --codespace {HOST} --timeout {opt.get('timeout', 8)}"
        ).split()
        argv += ["--service-tier", tier] if client == "codex" else ["--candidate", self.cand]
        argv += ["--remote-root", opt.get("rroot", ROOT), "--publish-mode", mode]
        argv += [x for p in opt.get("pull", ()) for x in ("--pull-artifacts", p)]
        self.mp.setattr(sys, "argv", argv)
        return dev_dispatch.main()

    def state(self, run: str = "dev") -> tuple[str, dict[str, Any]]:
        with closing(sqlite3.connect(self.db)) as db:
            st = db.execute("SELECT state FROM attempts WHERE run=? AND id='a'", (run,)).fetchone()[
                0
            ]
            raw = db.execute(
                "SELECT result FROM events WHERE run=? AND id='observed:a'", (run,)
            ).fetchone()[0]
        return st, json.loads(raw)


@pytest.fixture
def env(repos: tuple[Path, Path, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    upstream, local, base = repos[0].resolve(), repos[1].resolve(), repos[2]
    tmp = tmp_path.resolve()
    (plan := tmp / "plan.md").write_text("Approved plan")
    (tmp / "brief.md").write_text("Task")
    cand = commit(local, "cand.txt", "candidate")
    git(local, "reset", "--hard", base)
    git(local, "remote", "set-url", "origin", "https://github.com/ericmg13/credit-os2")
    e = Env(tmp, upstream, local, base, cand, tmp / "ledger/dev.sqlite", monkeypatch)
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    e.hashes, e.pub = (sha(local / DOC), sha(plan)), {"candidate": cand, "bundle": tmp / "b"}
    e.d("__file__", str(local / "tools/dev_dispatch.py"))
    e.d("read_service_tiers", lambda *a, **k: {SOL[0]: {SOL[2]}})
    pre = lambda *a, **k: {"codespace": HOST, "worktree": str(a[3])}
    e.c("collect_pre_admission_evidence", pre)
    e.c("bootstrap_remote_worktree", lambda *a, **k: {"head": base})
    e.c("check_remote_freshness", lambda *a, **k: {"head": base})
    e.c("verify_remote_reviewer", lambda *a, **k: {"head": cand})
    e.c("prune_remote_worktree", lambda *a, **k: e.pruned.append(True))
    if tmp.is_relative_to(Path(__file__).resolve().parents[1]):
        classify = cloud.classify_approved_documents
        e.c(
            "classify_approved_documents",
            lambda cwd, sha, docs: classify(cwd, sha, {local / DOC: docs[local / DOC]}),
        )
    return e


def _update(env: Env, sql: str) -> None:
    with closing(dev_ledger.connect(env.db)) as db, db:
        db.execute(sql)


@pytest.mark.parametrize("recover", [False, True])
@pytest.mark.parametrize("phase", ["freshness", "worker"])
def test_confirmed_exit_blocks_dispatch(env: Env, phase: str, recover: bool) -> None:
    def confirm(*a: Any, **k: Any) -> tuple[dict[str, Any], int]:
        ns = argparse.Namespace(run="dev", id="a", reason="confirmed", remote_exec_id="x")
        with closing(dev_ledger.connect(env.db)) as db, redirect_stdout(io.StringIO()):
            dev_ledger.confirm_remote_exit(db, ns)
            if recover:
                dev_ledger.recover_run(db, ns)
        return {**CODEX_OK, "remote_terminated": True}, 0

    stop = lambda *a, **k: pytest.fail("unexpected worker or publication")
    env.d("_run_codex_guarded", confirm if phase == "worker" else stop)
    if phase == "freshness":
        env.c("check_remote_freshness", confirm)
    env.c("pull_remote_artifacts", stop)
    env.c("publish_remote_candidate", stop)
    assert env.cli(pull=["proof.json"]) == 125
    state, obs = env.state()
    assert state == "settled" and ("no longer active" if recover else "remote exit") in obs["error"]


@pytest.mark.parametrize("phase", ["bootstrap", "freshness", "publish", "pull"])
@pytest.mark.parametrize(
    "error",
    [
        subprocess.TimeoutExpired("ssh", 1),
        TimeoutError("SSH_SECRET"),
        OSError("SSH_SECRET"),
        ValueError("Codespace artifact stream failed: SSH_SECRET"),
        cloud.RemoteHelperError("SSH_SECRET"),
    ],
)
def test_remote_failure_holds_only_uncertain_attempts(
    env: Env, phase: str, error: Exception
) -> None:
    env.ok_codex()
    names = (
        "bootstrap_remote_worktree",
        "check_remote_freshness",
        "publish_remote_candidate",
        "pull_remote_artifacts",
    )

    def fail(*a: Any, **k: Any) -> None:
        assert k["timeout"] <= 3
        raise error

    env.c(names[("bootstrap", "freshness", "publish", "pull").index(phase)], fail)
    if phase == "pull":
        env.c(names[2], lambda *a, **k: pytest.fail("published after failed transfer"))
    assert env.cli(pull=["proof.json"] if phase == "pull" else [], offset=3) == 125
    state, obs = env.state()
    done = isinstance(error, cloud.RemoteHelperError)
    assert (state, obs["remote_terminated"]) == (("settled", True) if done else ("active", False))
    assert env.pruned == ([True] if done and phase == "freshness" else [])
    assert "SSH_SECRET" not in json.dumps(obs)
    if isinstance(error, subprocess.TimeoutExpired | TimeoutError):
        assert "timeout" in obs["error"]


@pytest.mark.parametrize(
    "phase", ["expiry", "failed-turn", "failed-import", "prune", "expired-prune"]
)
def test_remote_worktree_retention_and_cleanup(env: Env, phase: str) -> None:
    admit = dev_dispatch.admit_dispatch
    env.ok_codex()
    env.c("publish_remote_candidate", lambda *a, **k: env.pub)
    env.c("import_staged_bundle", _boom(ValueError("bad bundle")))
    if phase == "expiry":

        def expire(*a: Any, **k: Any) -> dict[str, Any]:
            route = admit(*a, **k)
            _update(env, "UPDATE deadlines SET expires=0")
            return route

        env.d("admit_dispatch", expire)
        env.c("bootstrap_remote_worktree", lambda *a, **k: pytest.fail("bootstrap after expiry"))
    if phase == "failed-turn":
        env.d("_run_codex_guarded", lambda *a, **k: ({"remote_terminated": True}, 125))
        env.c("publish_remote_candidate", lambda *a, **k: pytest.fail("published failed turn"))
    if phase.endswith("prune"):

        def fail(*a: Any, **k: Any) -> None:
            if phase == "expired-prune":
                _update(env, "UPDATE deadlines SET expires=0")
            raise cloud.RemoteHelperError("SECRET_PRIMARY")

        def prune(*a: Any, **k: Any) -> None:
            if phase == "expired-prune":
                assert k["timeout"] == 1
                raise KeyboardInterrupt("SECRET_INTERRUPT")
            assert k["timeout"] <= 3
            raise RuntimeError("SECRET_PRUNE")

        env.c("check_remote_freshness", fail)
        env.c("prune_remote_worktree", prune)
    assert env.cli(offset=3) == 125 and not env.pruned
    state, obs = env.state()
    if phase.endswith("prune"):
        assert state == "active" and not obs["remote_terminated"] and " | " in obs["error"]
        assert "SECRET_" not in json.dumps(obs)
    else:
        assert (state, obs["remote_terminated"]) == ("settled", True)
        assert "cleanup_error" not in obs


@pytest.mark.parametrize("mode", ["eof", "timeout-eof", "stall", "pause", "tier"])
def test_codex_pipe_deadline_and_turn_boundary(env: Env, mode: str) -> None:
    script = {
        "eof": "import sys; sys.stdin.buffer.readline()",
        "stall": "import time; time.sleep(30)",
    }.get(mode, "import sys; sys.stdin.read()")
    cmd = [sys.executable, "-c", script]
    m, effort, tier = SOL
    th = {"model": m, "modelProvider": "openai", "reasoningEffort": effort, "thread": {"id": "t"}}
    th |= {"approvalPolicy": "never", "cwd": TREE, "serviceTier": tier, "sandbox": SB_OK}
    env.d("_verify_subscription", lambda *a: {"type": "chatgpt", "planType": "plus"})
    if mode != "eof":
        env.d("_await_turn", _boom(subprocess.TimeoutExpired("codex", 1)))

    def thread(*a: Any) -> dict[str, Any]:
        if mode == "pause":
            _update(env, "UPDATE runs SET state='paused'")
        return th | {"serviceTier": "SECRET_TIER" if mode == "tier" else tier}

    env.d("_start_thread", thread)
    if mode in {"pause", "tier"}:
        env.d("rpc_send", lambda *a: pytest.fail("unauthorized turn sent"))
    if mode == "stall":
        (env.tmp / "brief.md").write_text("x" * (200 * 1024))
    with subprocess.Popen(cmd, stdin=-1, stdout=-1, start_new_session=True) as process:
        try:
            if mode == "stall":
                before = time.monotonic()
                with pytest.raises(subprocess.TimeoutExpired):
                    dev_dispatch.rpc_send(process, {"x": "x" * (200 * 1024)}, before + 0.1)
                assert time.monotonic() - before < 1
            env.d("_open_app_server", lambda *a: process)
            assert env.cli(timeout=1 if mode == "stall" else 8) == (
                124 if mode in {"timeout-eof", "stall"} else 125
            )
        finally:
            if process.poll() is None:
                process.kill()
    state, obs = env.state()
    assert obs["argv"] == cloud.build_ssh_codex_argv(HOST)
    if mode in {"eof", "timeout-eof", "stall"}:
        assert state == "active" and obs["remote_terminated"] is False
    if mode == "eof":
        assert "remote disconnect" in obs["error"]
    if mode == "tier":
        assert "SECRET_" not in json.dumps(obs) and obs["observed_service_tier"] is None


@pytest.mark.parametrize("code", [0, 125])
def test_remote_codex_metadata_allowlist(
    env: Env, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = {
        "turn_id": "SECRET_TID",
        "final_text": "partial worker output",
        "usage": {"SECRET_U": 1},
        "observed_service_tier": "SECRET_TIER",
    }
    raw |= {
        "sandbox": {"type": "readOnly", "exclude_slash_tmp": "SECRET_SB"},
        "reroutes": [{"model": "SECRET_M", "reason": "SECRET_R", "serviceTier": "priority"}],
    }
    env.d("_run_codex_guarded", lambda *a, **k: (raw | {"remote_terminated": True}, code))
    env.c("publish_remote_candidate", lambda *a, **k: env.pub)
    env.c("import_staged_bundle", lambda *a, **k: env.cand)
    assert env.cli() == code
    obs = env.state()[1]
    stdout = capsys.readouterr().out
    assert "SECRET_" not in json.dumps(obs) + stdout
    assert json.loads(stdout)["final_text"] == ("" if code else raw["final_text"])
    assert obs["observed_service_tier"] is None and obs["argv"] == cloud.build_ssh_codex_argv(HOST)
    assert obs["reroutes"] == [{"serviceTier": "priority", "modelChanged": True}]


def test_primary_checkout_and_staging(env: Env) -> None:
    wt, sub, other = env.tmp / "sec-wt", env.local / "tools", env.tmp / "other"
    sub.mkdir()
    git(env.local, "worktree", "add", "-q", "--detach", str(wt), env.base)
    git(env.tmp, "clone", "-q", str(env.upstream), str(other))
    git(other, "remote", "set-url", "origin", stg.URL)
    for bad in (wt, sub, other):
        with pytest.raises(ValueError):
            dev_dispatch.validate_worktree(bad, env.base, coordinator_only=True)
    assert dev_dispatch.validate_worktree(env.local, env.base, coordinator_only=True) == env.local
    paths: list[Path] = []
    env.ok_codex()
    env.c("publish_remote_candidate", lambda *a, **k: paths.append(k["staging_parent"]) or env.pub)
    env.c("import_staged_bundle", lambda *a, **k: env.cand)
    assert env.cli(db_p=env.tmp / "outside/dev.sqlite") == 0
    root = env.local / ".superpowers/staging"
    assert paths == [root / "dev/a"] and paths[0].stat().st_mode & 0o777 == 0o700
    (root / "leaf").mkdir()
    (root / "leaf/a").symlink_to(env.tmp)
    (root / "ancestor").symlink_to(env.tmp)
    for name in ("leaf", "ancestor"):
        assert env.cli(run=name) == 125 and "symlink" in env.state(name)[1]["error"]


@pytest.mark.parametrize("change_type", ["content", "replacement", "symlink"])
def test_external_plan_rechecked_after_freshness(env: Env, change_type: str) -> None:
    plan = env.tmp / "plan.md"
    copy = env.tmp / "same.md"
    copy.write_bytes(plan.read_bytes())

    def change(*a: Any, **k: Any) -> None:
        if change_type == "symlink":
            plan.unlink()
            plan.symlink_to(copy)
        elif change_type == "replacement":
            copy.replace(plan)
        else:
            plan.write_text("Changed plan")

    env.c("check_remote_freshness", change)
    env.d("_run_codex_guarded", lambda *a, **k: pytest.fail("launched with changed plan"))
    assert env.cli() == 125
    assert ("symlink" if change_type == "symlink" else "document mismatch") in env.state()[1][
        "error"
    ]


@pytest.mark.parametrize("phase", ["envelope", "reviewer", "prune"])
def test_gemini_attestation_and_completion(
    env: Env, phase: str, capsys: pytest.CaptureFixture[str]
) -> None:
    model, effort, tier = SOL
    req = dev_dispatch.CodexRequest(
        ["codex"],
        cloud.PurePosixPath(TREE),
        "p",
        model,
        effort,
        8,
        service_tier=tier,
        require_service_tier=True,
    )
    settings = {
        "model": model,
        "effort": effort,
        "serviceTier": None,
        "approvalPolicy": "never",
        "sandboxPolicy": SB_OK,
    }
    assert not dev_dispatch._settings_match(settings, req)
    ctx = type("C", (), {"remote": (HOST, cloud.PurePosixPath(ROOT)), "cwd": env.local})()
    for error in (OSError("usage down"), subprocess.TimeoutExpired("agy", 1)):
        env.c("run_remote_gemini_usage", _boom(error))
        with pytest.raises(ValueError, match=dev_dispatch.GEMINI_USAGE_REFUSAL):
            dev_dispatch._gemini_usage(ctx, 8)
    buckets = [{"id": GEM[0], "remaining_fraction": 0.9}]
    env.c(
        "run_remote_gemini_usage",
        lambda *a, **k: {"command": {"data": {"groups": [{"buckets": buckets}]}}},
    )
    reply = {"model": GEM[0], "structured_output": REVIEW}
    if phase != "envelope":
        reply["status"] = "SUCCESS"
        target = "verify_remote_reviewer" if phase == "reviewer" else "prune_remote_worktree"
        env.c(target, lambda *a, **k: _update(env, "UPDATE runs SET revision=2"))
    env.c("run_remote_gemini_review", lambda *a, **k: (json.dumps(reply).encode(), b"", 0))
    with env.mp.context() as patch, redirect_stdout(io.StringIO()):
        stop = lambda *a, **k: pytest.fail("SSH attempted for invalid CLI options")
        patch.setattr(cloud, "collect_pre_admission_evidence", stop)
        patch.setattr(dev_dispatch, "read_service_tiers", stop)
        assert env.cli(run="bad", pull=["../secret"]) == env.cli(run="bad", rroot="") == 2
    assert env.cli("gemini") == 125
    obs, out = env.state()[1], json.loads(capsys.readouterr().out)
    assert obs["argv"] == cloud.build_ssh_helper_argv(HOST) and obs["route_verified"] is False
    assert out["final_text"] == "" and out["status"] == "failed"
    assert obs["observed_model"] is out["observed_model"] is None
    expected = "agy-envelope-invalid" if phase == "envelope" else "revision"
    assert expected in obs["error"]


def test_replayed_approval_uses_fixed_deadline(
    env: Env, capsys: pytest.CaptureFixture[str]
) -> None:
    now = int(time.time())
    env.mp.setattr(time, "time", lambda: now)
    assert env.cli(run="bad", pull=["../secret"]) == 2
    first = json.loads(capsys.readouterr().err)
    now += 1
    assert env.cli(run="bad", pull=["../secret"]) == 2
    assert json.loads(capsys.readouterr().err) == first


def test_rpc_send_supports_memory_stdin() -> None:
    stdin = io.BytesIO()
    dev_dispatch.rpc_send(SimpleNamespace(stdin=stdin), {"id": 3}, time.monotonic() + 5)
    assert stdin.getvalue() == b'{"id": 3}\n'


@pytest.mark.parametrize("expire", [True, False])
def test_attempt_deadline_shared_across_remote_phases(env: Env, expire: bool) -> None:
    clock, now = 0, int(time.time())
    env.mp.setattr(time, "monotonic", lambda: clock)
    env.mp.setattr(time, "time", lambda: now + clock)

    def advance(seconds: int, timeout: int) -> Any:
        def run(*a: Any, **k: Any) -> None:
            nonlocal clock
            assert k["timeout"] == timeout
            clock += seconds

        return run

    env.c("bootstrap_remote_worktree", advance(6, 8))
    env.c("check_remote_freshness", advance(3 if expire else 1, 2))
    env.ok_codex()
    env.c("publish_remote_candidate", lambda *a, **k: env.pub)
    env.c("import_staged_bundle", lambda *a, **k: env.cand)
    if expire:
        env.d("_run_codex_guarded", lambda *a, **k: pytest.fail("worker started after timeout"))
    else:
        env.c("prune_remote_worktree", advance(2, 1))
    assert env.cli(timeout=8, offset=60) == (125 if expire else 0)
    state, obs = env.state()
    assert state == "settled" and obs["remote_terminated"] is True
    if expire:
        assert env.pruned and "deadline" in obs["error"]
    else:
        assert clock == 9 and obs["error"] is None


def test_dispatch_time_atomic_snapshot_and_nested_tx(env: Env) -> None:
    check_run = dev_dispatch.check_run

    def confirm_then_check(
        db: sqlite3.Connection, approval: dev_dispatch.RunApproval
    ) -> tuple[int, int]:
        assert db.in_transaction
        args = argparse.Namespace(run="dev", id="a", reason="confirmed", remote_exec_id=None)
        with closing(dev_ledger.connect(env.db)) as other, redirect_stdout(io.StringIO()):
            dev_ledger.confirm_remote_exit(other, args)
            dev_ledger.settle_run(other, argparse.Namespace(**vars(args), actual=0))
        return check_run(db, approval)

    def worker(db: sqlite3.Connection, context: dev_dispatch.DispatchContext, *a: Any) -> Any:
        db.execute("BEGIN IMMEDIATE")
        assert dev_dispatch._dispatch_time(db, context, require_active=True) == 8
        assert db.in_transaction
        db.rollback()
        with env.mp.context() as patch:
            patch.setattr(dev_dispatch, "check_run", confirm_then_check)
            with pytest.raises(ValueError, match="attempt is no longer active"):
                dev_dispatch._dispatch_time(db, context, require_active=True)
        assert not db.in_transaction
        return {"remote_terminated": True}, 125

    env.d("_run_remote_worker", worker)
    assert env.cli() == 125
    assert env.state()[0] == "settled"


@pytest.mark.parametrize("returncode", [0, 125])
def test_failed_and_invalidated_remote_outputs_cleared(
    env: Env, capsys: pytest.CaptureFixture[str], returncode: int
) -> None:
    outcome = dev_dispatch.DispatchOutcome(
        {
            "final_text": "partial worker output",
            "model": SOL[0],
            "structured_output": {"partial": True},
            "model_verified": True,
            "remote_terminated": True,
            "requested_service_tier": SOL[2],
            "observed_service_tier": SOL[2],
        },
        returncode,
        0,
    )

    def supersede(*a: Any) -> dev_dispatch.DispatchOutcome:
        _update(env, "UPDATE runs SET revision=2")
        return outcome

    env.d("_execute_remote", supersede)
    assert env.cli() == 125
    out, obs = json.loads(capsys.readouterr().out), env.state()[1]
    assert (out["final_text"], out["observed_model"], obs["observed_model"]) == ("", None, None)
    assert outcome.result["structured_output"] is None
    assert outcome.result["model_verified"] is False
    if returncode == 0:
        assert "completion" in obs["error"] and "revision" in obs["error"]


@pytest.mark.parametrize("publish_mode", ["bundle_only", "push_branch"])
def test_publication_import_enforces_attempt_deadline(
    env: Env, capsys: pytest.CaptureFixture[str], publish_mode: str
) -> None:
    clock = 0
    env.d("time", SimpleNamespace(time=time.time, monotonic=lambda: clock))
    env.ok_codex(model=SOL[0], final_text="candidate")
    branch = "cloud-dev/dev/a"
    git(env.local, "branch", branch, env.cand)
    git(env.local, "bundle", "create", str(env.pub["bundle"]), branch)
    git(env.local, "push", str(env.upstream), branch)
    git_local = cloud._git_local

    def publish(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal clock
        assert ("staging_parent" in kwargs) is (publish_mode == "bundle_only")
        if publish_mode == "push_branch":
            git(env.local, "remote", "set-url", "origin", str(env.upstream))
        clock = 7
        return env.pub

    def import_git(cwd: Path, *args: str, **kwargs: Any) -> str:
        nonlocal clock
        if args[0] == "fetch":
            assert kwargs.get("timeout") == 1
            clock = 9
        return git_local(cwd, *args, **kwargs)

    env.c("publish_remote_candidate", publish)
    env.c("_git_local", import_git)
    assert env.cli(timeout=8, offset=60, publish_mode=publish_mode) == 125
    out, (state, obs) = json.loads(capsys.readouterr().out), env.state()
    assert (out["status"], out["final_text"], out["observed_model"]) == ("failed", "", None)
    assert state == "settled" and obs["remote_terminated"] is True and not env.pruned
    assert clock == 9 and git(env.local, "rev-parse", "refs/dev-candidates/dev/a") == env.cand
    accept = argparse.Namespace(run="dev", id="a", expected_revision=1, candidate=env.cand)
    with (
        closing(dev_ledger.connect(env.db)) as db,
        pytest.raises(ValueError, match="worker failed"),
    ):
        dev_ledger.accept_run(db, accept)


@pytest.mark.parametrize(
    "case",
    [
        ("event", KeyboardInterrupt(), True, 130, "agy-interrupted", "settled"),
        ("event", LOCKED, True, 125, LOCK_ERROR, "settled"),
        ("settle_run", KeyboardInterrupt(), True, 0, None, "settled"),
        ("settle_run", LOCKED, True, 0, None, "settled"),
        ("event", LOCKED, False, 125, LOCK_ERROR, "active"),
    ],
)
def test_remote_gemini_terminal_record_recovery(
    env: Env,
    capsys: pytest.CaptureFixture[str],
    case: tuple[str, BaseException, bool, int, str | None, str],
) -> None:
    target, exc, terminated, code, reason, expected_state = case
    env.gemini_reply(GEM[0])
    if not terminated:
        env.c("prune_remote_worktree", _boom(RuntimeError("SECRET_PRUNE")))
    real, fired = getattr(dev_dispatch, target), []

    def once(*args: Any) -> Any:
        if not fired and (target == "settle_run" or args[3] == "worker-result"):
            fired.append(True)
            raise exc
        return real(*args)

    env.d(target, once)
    try:
        rc = env.cli("gemini")
    except KeyboardInterrupt:
        pytest.fail("dispatch interrupted without returning the recorded result")
    assert rc == code
    state, obs = env.state()
    out = json.loads(capsys.readouterr().out)
    with closing(dev_ledger.connect(env.db)) as db:
        count = db.execute("SELECT count(*) FROM events WHERE kind='worker-result'").fetchone()[0]
        assert fired and (count, state) == (1, expected_state)
        assert (obs["returncode"], obs["error"]) == (code, reason)
        assert obs["remote_terminated"] is terminated
        assert obs["argv"] == cloud.build_ssh_helper_argv(HOST)
        assert rc != 0 or out["final_text"]
        if not terminated:
            assert obs["cleanup_error"] and "SECRET_" not in json.dumps(obs)
            dev_ledger.recover_run(db, argparse.Namespace(run="dev"))
            assert json.loads(capsys.readouterr().out)["awaiting_terminal_evidence"] == ["a"]


def test_failed_codex_clears_observed_model_and_preserves_gemini_mismatch(
    env: Env, capsys: pytest.CaptureFixture[str]
) -> None:
    env.ok_codex(model=SOL[0], final_text="candidate")
    env.c("publish_remote_candidate", lambda *a, **k: env.pub)
    env.pub["bundle"].write_text("invalid bundle")
    assert env.cli() == 125
    out, obs = json.loads(capsys.readouterr().out), env.state()[1]
    assert (out["final_text"], out["observed_model"], obs["observed_model"]) == ("", None, None)
    wrong = "gemini-wrong-model"
    env.gemini_reply(wrong)
    assert env.cli("gemini", run="gemini") == 125
    out, (state, obs) = json.loads(capsys.readouterr().out), env.state("gemini")
    assert (state, out["final_text"], obs["error"]) == ("settled", "", "agy-model-mismatch")
    assert (out["route_verified"], out["observed_model"]) == (False, wrong)
    assert (obs["route_verified"], obs["observed_model"]) == (False, wrong)


def test_read_service_tiers_wraps_spawn_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = FileNotFoundError("SECRET_GH")
    patch = monkeypatch.setattr
    patch(dev_dispatch, "_open_app_server", _boom(error))
    patch(dev_dispatch, "_cleanup_app_server", _boom(AssertionError("cleanup without a process")))
    for command, expected in (
        (None, "SECRET_GH"),
        (cloud.build_ssh_codex_argv(HOST), "Codespace catalogue failed"),
    ):
        with pytest.raises(ValueError) as err:
            dev_dispatch.read_service_tiers(tmp_path, 8, command=command)
        assert str(err.value) == f"Codex service tier catalogue unavailable: {expected}"
        assert err.value.__cause__ is error


@pytest.mark.parametrize("client", ["codex", "gemini"])
@pytest.mark.parametrize("error", [FileNotFoundError, PermissionError])
def test_remote_prespawn_error_settles_and_prunes(
    env: Env, client: str, error: type[OSError]
) -> None:
    if client == "codex":
        env.d("_open_app_server", _boom(error("SSH_SECRET")))
    else:
        env.d("_gemini_usage", lambda *a: {"passed": True, "bucket_ids": [GEM[0]]})
        env.c("run_remote_gemini_review", _boom(error("SSH_SECRET")))
    assert env.cli(client) == 125
    state, obs = env.state()
    assert state == "settled" and obs["remote_terminated"] is True and env.pruned
    assert "cleanup_error" not in obs and "SSH_SECRET" not in obs["error"]


def test_remote_gemini_agy_exit_255_confirms_termination(env: Env) -> None:
    env.d("_gemini_usage", lambda *a: {"passed": True, "bucket_ids": [GEM[0]]})
    env.c("_operation", lambda *a: {"stdout": "", "stderr": "", "returncode": 255})
    assert env.cli("gemini") == 125
    state, obs = env.state()
    assert state == "settled" and obs["remote_terminated"] is True and env.pruned
    assert obs["error"] == "agy-exit-nonzero"


@pytest.mark.parametrize("error", [cloud.RemoteHelperError, ValueError])
def test_pre_admission_and_sanitization_hardening(
    env: Env, error: type[ValueError], capsys: pytest.CaptureFixture[str]
) -> None:
    ctx = SimpleNamespace(remote=(HOST, cloud.PurePosixPath(ROOT)), cwd=env.local)
    fail = _boom(error("SECRET_PROVIDER_PAYLOAD"))
    env.c("run_remote_gemini_usage", fail)
    with pytest.raises(ValueError, match=dev_dispatch.GEMINI_USAGE_REFUSAL) as raised:
        dev_dispatch._gemini_usage(ctx, 8)
    assert "SECRET_" not in str(raised.value)
    env.c("collect_pre_admission_evidence", fail)
    assert env.cli() == 2
    stderr = json.loads(capsys.readouterr().err)["error"]
    assert "pre-admission" in stderr and "SECRET_" not in stderr


def test_remote_sanitization_allowlists() -> None:
    for reroutes, expected in ((None, []), (7, []), (["SECRET_R", 1], [{"redacted": True}] * 2)):
        result = {"reroutes": reroutes}
        dev_dispatch._sanitize_remote_result(result, {"observed_service_tier": None}, SOL[0])
        assert result["reroutes"] == expected
    for reason, expected_tag in (
        ("candidate has no commits beyond approved base", "candidate has no commits"),
        ("run was cancelled", "run paused, stale revision, or superseded"),
    ):
        assert expected_tag in dev_dispatch._sanitize_remote_error("test", ValueError(reason))
