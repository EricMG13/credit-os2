"""Frozen S2b answers at the CLI, SSH, Git and provider protocol boundaries."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict, Unpack

import pytest

from tests import test_dev_codespace_staging as staging
from tests.test_dev_codespace_staging import DOC, URL, commit, git
from tools import dev_dispatch, dev_ledger, dev_route

repos = staging.repos
COHORT_FIELDS = {
    "task_family": "fixture",
    "risk": "high",
    "policy_epoch": "s2b",
    "scoring_protocol": "s2b",
}
ROOT = "/workspaces/credit-os2"
HOST = "--codespace approved-cs"
CLOUD_POLICY = {
    "environments": ["gh-codespace"],
    "codespaces": ["approved-cs"],
    "remote_root": ROOT,
    "branch_prefix": "cloud-dev/",
}
CODEX = "env XLOOP_CHILD=1 codex app-server --listen stdio://"
SOL = ("gpt-6.2-sol", "high", "ultrafast")
LUNA = ("gpt-6-luna", "medium", "priority")
GEMINI = ("gemini-4-neon-xhigh", "xhigh", "")
PUSH = "--publish-mode push_branch"
REF = "refs/heads/cloud-dev/dev/a"

# Translate the remote filesystem namespace and route Git transport to a local upstream.
# The actual remote helper, Git commands and dispatcher all execute.
PEER = r"""
import json, os, shlex, sqlite3, subprocess, sys
from pathlib import Path

name, *args = [Path(sys.argv[0]).name, *sys.argv[1:]]
c = json.loads(os.environ["CS_FIXTURE"])
mode, root, remote = (c.get(key) for key in ("mode", "root", "remote"))
real_git = c["git"]

def log(kind, value):
    with open(c["log"], "a") as file:
        print(json.dumps([kind, value]), file=file)

def git(cwd, *argv):
    return subprocess.check_output([real_git, "-C", cwd, *argv], text=True).strip()

def change(sql):
    with sqlite3.connect(c["db"], timeout=0.5) as db:
        db.execute(sql, (c["run"],))

if name == "git":
    log("git", args)
    worktree = c.get("tree", "").replace(root, remote)
    if {"ls-remote", "refs/heads/main"} <= set(args) and Path(worktree).is_dir():
        if mode == "upstream":
            git(c["upstream"], "update-ref", "refs/heads/main", c["candidate"])
        if mode == "pause":
            change("UPDATE runs SET state='paused' WHERE id=?")
        if mode == "expire":
            change("UPDATE deadlines SET expires=0 WHERE run=?")
    if mode == "existing" and "push" in args:
        git(c["upstream"], "update-ref", "refs/heads/cloud-dev/dev/a", c["base"])
    removing = {"worktree", "remove"} <= set(args)
    if mode == "disconnect" and removing and not os.getenv("CS_ALLOW_REMOVE"):
        sys.exit(255)
    rewrite = "url." + Path(c["upstream"]).as_uri() + ".insteadOf=" + c["url"]
    opts = ["-c", rewrite] if {"fetch", "push", "ls-remote"}.intersection(args) else []
    os.execv(real_git, [real_git, *opts, *args])

if name == "gh":
    log("ssh", [os.getcwd(), args])
    assert args[:5] == ["codespace", "ssh", "-c", c["host"], "--"] and len(args) == 6
    shell = ["/bin/sh", "-c", args[-1]]
    if args[-1] == c["codex"]:
        os.execv(shell[0], shell)
    program = shlex.split(args[-1])
    assert len(program) == 4 and program[:3] == [
        "python3", "-c", "import base64,sys;exec(base64.b64decode(sys.argv[1]))"]
    request = sys.stdin.read()
    log("helper", json.loads(request))
    reply = subprocess.run(shell, input=request.replace(root, remote).encode(),
                           capture_output=True, timeout=8)
    output = reply.stdout
    if output.startswith(b"{"):
        output = output.replace(remote.encode(), root.encode())
    sys.stdout.buffer.write(output)
    sys.stderr.buffer.write(reply.stderr)
    sys.exit(reply.returncode)

assert os.environ["XLOOP_CHILD"] == "1"
model, effort, tier = c["route"]
if name == "agy":
    log("agy", [os.getcwd(), args])
    if args == ["usage", "--json"]:
        print(json.dumps({"command": {"data": {"groups": [{"buckets": [
            {"id": model, "remaining_fraction": 0.8}]}]}}}))
    elif mode == "disconnect":
        sys.exit(255)
    else:
        print(json.dumps({"status": "SUCCESS", "model": model, "structured_output": dict(
            verdict="APPROVED", summary="Ready", findings=[], coverage=[], limitations=[])}))
    sys.exit(0)

assert name == "codex" and args == ["app-server", "--listen", "stdio://"]
tree, reviewer = c["tree"], c["reviewer"]
readonly = reviewer and mode != "writable"
sandbox = dict(type="readOnly" if readonly else "workspaceWrite",
               writableRoots=[] if readonly and mode != "read-only-root" else [tree],
               networkAccess=False,
               excludeSlashTmp=True, excludeTmpdirEnvVar=True)
responses = {
    "initialize": {}, "account/read": {"account": {"type": "chatgpt", "planType": "plus"}},
    "model/list": {"data": [{"model": model, "serviceTiers": [{"id": tier}]}]},
    "thread/start": dict(cwd=tree, model=model, reasoningEffort=effort, modelProvider="openai",
                         approvalPolicy="never", thread={"id": "thread"}, sandbox=sandbox,
                         serviceTier={"missing": None, "wrong": "priority"}.get(mode, tier or None),
                         ),
    "turn/start": {"turn": {"id": "turn"}},
}
for line in sys.stdin:
    msg = json.loads(line)
    method = msg["method"]
    log(method, msg.get("params"))
    if "id" not in msg:
        continue
    if method == "turn/start":
        if mode == "disconnect":
            sys.exit(255)
        worktree = Path(tree.replace(root, remote))
        if reviewer:
            head = git(worktree, "rev-parse", "HEAD")
            log("review-head", [head, git(worktree, "branch", "--show-current")])
        else:
            git(worktree, "commit", "--allow-empty", "-qm", "remote worker")
            log("candidate", git(worktree, "rev-parse", "HEAD"))
            (worktree / "proof.json").write_text("{}")
        if mode == "revision":
            change("UPDATE runs SET revision=revision+1 WHERE id=?")
        if mode == "push-paused":
            change("UPDATE runs SET state='paused' WHERE id=?")
        if mode == "push-url":
            git(worktree, "config", "--add", "remote.origin.pushurl", c["url"])
            git(worktree, "config", "--add", "remote.origin.pushurl", "https://github.com/fixture/other")
        if mode == "dirty-doc":
            git(worktree, "update-index", "--assume-unchanged", "spec.md")
            (worktree / "spec.md").write_text("changed during review")
        if mode == "head":
            git(worktree, "reset", "--hard", "HEAD^")
        if mode == "attached":
            git(worktree, "switch", "-qc", "unexpected-review-branch")
    print(json.dumps(dict(id=msg["id"], result=responses[method])), flush=True)
    if method == "turn/start":
        print(json.dumps(dict(method="turn/completed", params=dict(threadId="thread",
              turn=dict(id="turn", status="completed", items=[])))), flush=True)
"""


class RunOptions(TypedDict, total=False):
    route: tuple[str, str, str]
    client: str
    env: str
    publish: str
    mode: str
    run: str
    attempt: str
    review: bool
    cwd: Path


@dataclass
class Cloud:
    tmp: Path
    local: Path
    remote: Path
    upstream: Path
    base: str
    candidate: str
    db: Path
    patch: pytest.MonkeyPatch
    capture: pytest.CaptureFixture[str]

    def local_worker(self) -> Path:
        worker = self.tmp / "local-worker"
        git(self.local, "worktree", "add", "-q", "--detach", str(worker), self.base)
        return worker

    def calls(self, name: str) -> list[Any]:
        log = self.tmp / "log"
        rows = log.read_text().splitlines() if log.exists() else []
        return [value for kind, value in map(json.loads, rows) if kind == name]

    def cli(
        self, *flags: str, ledger: bool = False, options: Mapping[str, object] | None = None
    ) -> tuple[int, str]:
        module = dev_ledger if ledger else dev_dispatch
        argv = [module.__file__, "--db", str(self.db), *flags]
        for name, value in (options or {}).items():
            if value is not None:
                argv.extend((f"--{name.replace('_', '-')}", str(value)))
        self.patch.setattr(sys, "argv", argv)
        self.capture.readouterr()
        try:
            code = module.main()
        except SystemExit as exc:
            assert isinstance(exc.code, int)
            code = exc.code
        out = self.capture.readouterr()
        return code, out.err or out.out

    def run(self, flags: str = HOST, **options: Unpack[RunOptions]) -> tuple[int, str]:
        route = options.get("route", SOL)
        client = options.get("client", "codex")
        env = options.get("env", "gh-codespace")
        publish = options.get("publish", "bundle_only")
        mode, run = options.get("mode", ""), options.get("run", "dev")
        attempt, review = options.get("attempt", "a"), options.get("review", False)
        model, effort, tier = route
        cohort = dev_route.Cohort(
            client=client,
            environment=env,
            role="reviewer" if review else "builder",
            **COHORT_FIELDS,
        )
        selected = dev_route.Route(model=model, effort=effort)
        policy = {"client": client, "routes": [selected.model_dump()], "unmetered": True}
        policy["max_attempt_seconds"] = 8
        if publish:
            policy["cloud"] = {**CLOUD_POLICY, "publish": publish}
        spec, plan, brief = self.local / DOC, self.tmp / "plan", self.tmp / "brief"
        plan.write_text("Approved plan")
        brief.write_text("é" * 60_001 if mode == "argv" else "Review or build")
        cohort_file = self.tmp / "cohort"
        cohort_file.write_text(cohort.model_dump_json())
        documents = {"spec": spec, "plan": plan, "prompt": brief}
        approval = argparse.Namespace(run=run, cap=0, workers=4, base_sha=self.base)
        approval.spec, approval.plan = (
            hashlib.sha256(p.read_bytes()).hexdigest() for p in (spec, plan)
        )
        approval.deadline = int(time.time()) + 60
        approval.policy = json.dumps(dev_ledger.parse_policy_json(json.dumps(policy)))
        with closing(dev_ledger.connect(self.db)) as db:
            dev_ledger.start_run(db, approval)
            dev_route.ensure_registry_schema(db)
            decision = dev_route.RouteUpdate(cohort, selected, run, "owner-override", "fixture")
            dev_route.write_route(db, decision)
        config = json.loads(os.environ["CS_FIXTURE"])
        config.update(
            db=str(self.db), mode=mode, run=run, tree=f"{ROOT}/.worktrees/{run}-{attempt}"
        )
        self.patch.setenv("CS_FIXTURE", json.dumps(config | {"route": route, "reviewer": review}))
        identity = {"run": run, "attempt": attempt, "revision": 1, "base": self.base, "reserve": 0}
        target = {
            "registry": self.db,
            "cohort": cohort_file,
            "cwd": options.get("cwd", self.local),
            "timeout": 8,
        }
        worker = {
            "client": client,
            "service_tier": tier or None,
            "candidate": self.candidate if review else None,
        }
        return self.cli(*flags.split(), options=identity | target | worker | documents)


@pytest.fixture
def cloud(
    repos: tuple[Path, Path, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> Cloud:
    upstream, local, base = repos[0].resolve(), repos[1].resolve(), repos[2]
    tmp = tmp_path.resolve()
    remote = tmp / "remote"
    git(local, "clone", "-q", str(upstream), str(remote))
    candidate = commit(remote, "review.txt", "Independent review candidate")
    git(remote, "branch", "review", candidate)
    git(remote, "reset", "--hard", base)
    for repo in (local, upstream):
        git(repo, "fetch", "-q", str(remote), "review:refs/heads/review")
    for repo in (local, remote):
        git(repo, "remote", "set-url", "origin", URL)
        git(repo, "config", "commit.gpgsign", "false")
        (repo / ".git/info/exclude").write_text(".superpowers/\n.worktrees/\nproof.json\n")
    for name in ("gh", "codex", "agy", "git"):
        command = tmp / name
        command.write_text(f"#!{sys.executable}\n{PEER}")
        command.chmod(0o700)
    config = {"root": ROOT, "host": "approved-cs", "codex": CODEX, "url": URL, "base": base}
    config.update(
        candidate=candidate, remote=str(remote), upstream=str(upstream), log=str(tmp / "log")
    )
    config["git"] = shutil.which("git") or "git"
    monkeypatch.setenv("CS_FIXTURE", json.dumps(config))
    monkeypatch.setenv("PATH", str(tmp), prepend=os.pathsep)
    monkeypatch.setattr(dev_dispatch, "__file__", str(local / "tools/dev_dispatch.py"))
    monkeypatch.chdir(local)
    db = local / ".superpowers/dev.sqlite"
    return Cloud(tmp, local, remote, upstream, base, candidate, db, monkeypatch, capsys)


def refused(result: tuple[int, str], reason: str) -> None:
    code, evidence = result
    last_line = evidence.strip().rsplit("\n", 1)[-1]
    assert code != 0 and "unrecognized arguments" not in last_line, result
    assert re.search(reason, last_line, re.IGNORECASE), result


@pytest.mark.parametrize(
    "flag",
    [
        HOST,
        "--remote-root /workspaces/credit-os2",
        PUSH,
        "--pull-artifacts proof.json",
        "--keep-worktree",
    ],
)
def test_local_rejects_cloud_options(cloud: Cloud, flag: str) -> None:
    refused(
        cloud.run(flag, env="local", publish="", cwd=cloud.local_worker()),
        r"forbid|not allowed|\bonly\b|requires.*--codespace|local.*codespace",
    )
    assert not cloud.calls("ssh")


@pytest.mark.parametrize(
    "flags,publish,client,reason",
    [
        ("", "bundle_only", "codex", r"codespace.*required|requires.*--codespace"),
        (HOST, "", "codex", "policy|authoriz|allow"),
        ("--codespace other", "bundle_only", "codex", "policy|authoriz|allow"),
        (f"{HOST} --remote-root /elsewhere", "bundle_only", "codex", "policy|authoriz|allow"),
        (f"{HOST} {PUSH}", "bundle_only", "codex", "policy|authoriz|allow"),
        (HOST, "bundle_only", "claude", "effort|attest"),
    ],
)
def test_cloud_authorizes_before_ssh(
    cloud: Cloud, flags: str, publish: str, client: str, reason: str
) -> None:
    route = ("claude-sonnet-5-5", "medium", "") if client == "claude" else SOL
    refused(cloud.run(flags, publish=publish, client=client, route=route), reason)
    assert not cloud.calls("ssh")


@pytest.mark.parametrize("route,publish", [(SOL, "push_branch"), (LUNA, "bundle_only")])
def test_builder_attests_imports_and_isolates_ledger(
    cloud: Cloud, route: tuple[str, str, str], publish: str
) -> None:
    bundle = publish == "bundle_only"
    flags = "--keep-worktree --pull-artifacts proof.json" if bundle else PUSH
    code, result = cloud.run(f"{HOST} {flags}", route=route, publish=publish)
    assert code == 0, result
    tree = f"{ROOT}/.worktrees/dev-a"
    (thread,) = cloud.calls("thread/start")
    assert thread["cwd"] == tree and not Path(tree).exists()
    assert (
        thread["model"],
        thread["config"]["model_reasoning_effort"],
        thread["serviceTier"],
    ) == route
    assert thread["config"]["sandbox_workspace_write"]["writable_roots"] == [tree]
    assert json.loads(result)["observed_service_tier"] == route[2]
    assert [cwd for cwd, argv in cloud.calls("ssh") if argv[-1] == CODEX] == [str(cloud.local)] * 2
    assert len({argv[-1] for _, argv in cloud.calls("ssh") if argv[-1] != CODEX}) == 1
    assert cloud.calls("model/list") and cloud.calls("account/read")
    (sha,) = cloud.calls("candidate")
    assert git(cloud.local, "rev-parse", "refs/dev-candidates/dev/a") == sha
    assert (cloud.remote / ".worktrees/dev-a").exists() is bundle
    if bundle:
        stage = cloud.db.parent / "staging/dev/a"
        assert len(list(stage.rglob("candidate.bundle"))) == 1
        assert [p.read_text() for p in stage.rglob("proof.json")] == ["{}"]
    else:
        assert git(cloud.upstream, "rev-parse", REF) == sha
        expected = {"--atomic", f"--force-with-lease={REF}:", f"{sha}:{REF}"}
        assert any("push" in argv and expected <= set(argv) for argv in cloud.calls("git"))
    accepted = cloud.cli("accept", "dev", "a", "1", "--candidate", sha, ledger=True)
    assert accepted[0] == 0, accepted
    local_worker = cloud.local_worker()
    cloud.db = local_worker / ".superpowers/dev.sqlite"
    refused(
        cloud.run("", env="local", publish="", cwd=local_worker, run="local"), "ledger.*outside"
    )


@pytest.mark.parametrize(
    "mode,reason",
    [
        ("missing", "tier mismatch"),
        ("wrong", "tier mismatch"),
        ("upstream", "base|upstream"),
        ("pause", "paused|approved|cancel"),
        ("expire", "deadline|expir|time remain"),
    ],
)
def test_freshness_and_tier_gate_stop_before_turn(cloud: Cloud, mode: str, reason: str) -> None:
    refused(cloud.run(mode=mode), reason)
    assert not cloud.calls("turn/start")
    assert bool(cloud.calls("thread/start")) is (reason == "tier mismatch")
    if reason != "tier mismatch":
        assert any({"ls-remote", "refs/heads/main"} <= set(argv) for argv in cloud.calls("git"))
        assert not cloud.calls("account/read")
        assert git(cloud.remote, "rev-parse", "origin/main") == cloud.base
        assert not (cloud.remote / ".worktrees/dev-a").exists()


@pytest.mark.parametrize("mode", ["revision", "push-paused", "push-url", "existing"])
def test_push_refuses_drift_and_updates_to_existing_branch(cloud: Cloud, mode: str) -> None:
    result = cloud.run(f"{HOST} {PUSH}", publish="push_branch", mode=mode)
    refused(result, "revision|stale|supersed|URL|push|branch|paused|approved|cancel")
    assert cloud.calls("turn/start")
    assert git(cloud.upstream, "for-each-ref", "--format=%(objectname)", REF) == (
        cloud.base if mode == "existing" else ""
    )
    assert any("push" in argv for argv in cloud.calls("git")) is (mode == "existing")


@pytest.mark.parametrize(
    "mode", ["", "writable", "read-only-root", "dirty-doc", "attached", "head"]
)
def test_reviewer_checks_read_only_and_candidate_after_turn(cloud: Cloud, mode: str) -> None:
    result = cloud.run(mode=mode, review=True)
    if mode:
        refused(result, "sandbox|clean|dirty|document|detach|branch|HEAD|candidate")
    else:
        assert result[0] == 0 and json.loads(result[1])["sandbox"]["type"] == "readOnly", result
    (thread,) = cloud.calls("thread/start")
    assert thread["sandbox"] == "read-only"
    blocked = mode in {"writable", "read-only-root"}
    assert cloud.calls("review-head") == ([] if blocked else [[cloud.candidate, ""]])


@pytest.mark.parametrize("mode", ["", "argv"])
def test_gemini_runs_remotely_and_applies_linux_arg_limit(cloud: Cloud, mode: str) -> None:
    cloud.patch.setattr(sys, "platform", "darwin")
    result = cloud.run(mode=mode, client="gemini", route=GEMINI, review=True)
    if mode:
        refused(result, "120[_ ,]?000.*bound")
        assert not cloud.calls("agy")
        return
    assert result[0] == 0 and json.loads(result[1])["route_verified"], result
    (usage_cwd, usage), (review_cwd, review) = cloud.calls("agy")
    assert usage == ["usage", "--json"]
    assert all(not Path(cwd).is_relative_to(cloud.remote) for cwd in (usage_cwd, review_cwd))
    assert review[0] == "-p" and cloud.candidate in review[1] and "--sandbox" in review
    for flag, value in (("--mode", "plan"), ("--output-format", "json")):
        assert review[review.index(flag) + 1] == value
    assert "--json-schema" in review


@pytest.mark.parametrize("client,route", [("codex", SOL), ("gemini", GEMINI)])
def test_disconnect_holds_reservation_until_owner_confirms(
    cloud: Cloud, client: str, route: tuple[str, str, str]
) -> None:
    result = cloud.run(client=client, route=route, mode="disconnect", review=client == "gemini")
    refused(result, "disconnect|cleanup|remote|agy|closed|EOF")
    with closing(sqlite3.connect(cloud.db)) as db:
        assert db.execute("SELECT state FROM attempts").fetchall() == [("active",)]
        (payload,) = db.execute("SELECT result FROM events WHERE id='observed:a'").fetchone()
    observed = json.loads(payload)
    assert observed["remote_terminated"] is False and observed["cleanup_error"]
    refused(cloud.cli("settle", "dev", "a", "0", ledger=True), "terminat|confirm-remote-exit")
    code, evidence = cloud.cli("recover", "dev", ledger=True)
    assert code == 0 and json.loads(evidence)["awaiting_terminal_evidence"] == ["a"]
    assert (
        cloud.cli("confirm-remote-exit", "dev", "a", "--reason", "Fixture exit", ledger=True)[0]
        == 0
    )
    code, evidence = cloud.cli("recover", "dev", ledger=True)
    assert code == 0 and json.loads(evidence)["settled"] == ["a"]


def test_admission_refuses_colliding_active_worktree(cloud: Cloud) -> None:
    refused(cloud.run(mode="disconnect", run="dev-1"), "disconnect|cleanup|remote|closed|EOF")
    # An absent remote directory does not release the first attempt's active slot.
    cloud.patch.setenv("CS_ALLOW_REMOVE", "1")
    git(cloud.remote, "worktree", "remove", "--force", str(cloud.remote / ".worktrees/dev-1-a"))
    refused(cloud.run(attempt="1-a"), "collid|active.*worktree|worktree.*active|in use")
    assert len(cloud.calls("thread/start")) == 1
    with closing(sqlite3.connect(cloud.db)) as db:
        assert db.execute("SELECT run,id,state FROM attempts").fetchall() == [
            ("dev-1", "a", "active")
        ]
