"""The coordinator ledger serializes decisions and reserves shared run capacity."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from tools import dev_ledger, dev_meter

SCRIPT = Path(__file__).parents[1] / "tools" / "dev_ledger.py"


def call(db: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db), *args],
        cwd=cwd,
        capture_output=True,
        check=False,
        text=True,
    )


def start(db: Path, workers: int = 2, cap: int = 100) -> None:
    assert call(db, "start", "run-a", "spec-v1", "plan-v1", str(cap), str(workers)).returncode == 0


def test_run_requires_approved_spec_and_plan_and_stale_decisions_fail(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    changed = call(db, "launch", "run-a", "a", "1", "10", "spec-v2", "plan-v1", "--role", "builder")
    assert changed.returncode == 2
    decision = call(db, "decision", "run-a", "D-1", "1", '{"choice":"period"}')
    assert json.loads(decision.stdout)["revision"] == 2
    stale = call(db, "launch", "run-a", "b", "1", "10", "spec-v1", "plan-v1", "--role", "builder")
    assert stale.returncode == 2


def test_concurrent_launches_cannot_overbook_cap_or_workers(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db, workers=2, cap=100)

    def launch(name: str) -> subprocess.CompletedProcess[str]:
        return call(
            db, "launch", "run-a", name, "1", "60", "spec-v1", "plan-v1", "--role", "builder"
        )

    with ThreadPoolExecutor(max_workers=3) as pool:
        outcomes = list(pool.map(launch, ["a", "b", "c"]))
    assert sum(outcome.returncode == 0 for outcome in outcomes) == 1


def test_settlement_is_once_and_releases_unused_reservation(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db, workers=1, cap=100)
    assert (
        call(
            db, "launch", "run-a", "a", "1", "90", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )
    assert call(db, "settle", "run-a", "a", "30").returncode == 0
    assert call(db, "settle", "run-a", "a", "30").returncode == 2
    assert (
        call(
            db, "launch", "run-a", "b", "1", "70", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )


def test_late_result_keeps_its_cost_but_cannot_be_accepted(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    assert (
        call(
            db, "launch", "run-a", "old", "1", "60", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )
    payload = '{"choice":"period"}'
    first = call(db, "decision", "run-a", "D-1", "1", payload)
    replay = call(db, "decision", "run-a", "D-1", "1", payload)
    conflict = call(db, "decision", "run-a", "D-1", "1", '{"choice":"different"}')
    assert first.returncode == replay.returncode == 0
    assert conflict.returncode == 2
    assert call(db, "settle", "run-a", "old", "60").returncode == 0
    assert call(db, "accept", "run-a", "old", "1").returncode == 2
    assert call(db, "accept", "run-a", "old", "2").returncode == 2
    assert (
        call(
            db, "launch", "run-a", "new", "2", "41", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 2
    )
    assert (
        call(
            db, "launch", "run-a", "new", "2", "40", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )
    assert call(db, "settle", "run-a", "new", "40").returncode == 0
    assert call(db, "accept", "run-a", "new", "2").returncode == 0


def test_reservations_share_headroom_across_runs(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db, workers=2, cap=30)
    assert call(db, "start", "run-b", "spec-b", "plan-b", "30", "2").returncode == 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        a = pool.submit(
            call, db, "launch", "run-a", "a", "1", "20", "spec-v1", "plan-v1", "--role", "builder"
        )
        b = pool.submit(
            call, db, "launch", "run-b", "b", "1", "20", "spec-b", "plan-b", "--role", "builder"
        )
        assert sorted((a.result().returncode, b.result().returncode)) == [0, 2]


def test_spend_overrun_stops_launches_even_below_project_cap(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db, cap=100)
    launched = call(db, "launch", "run-a", "a", "1", "5", "spec-v1", "plan-v1", "--role", "builder")
    assert launched.returncode == 0
    assert call(db, "settle", "run-a", "a", "6").returncode == 0
    status = json.loads(call(db, "status", "run-a").stdout)
    assert status["attempts"][0]["settled"] == 6
    blocked = call(db, "launch", "run-a", "b", "1", "10", "spec-v1", "plan-v1", "--role", "builder")
    assert blocked.returncode == 2
    assert "exceeded its reservation" in blocked.stderr
    assert call(db, "reconcile", "run-a", "a", "5", "wrong amount").returncode == 2
    assert call(db, "reconcile", "run-a", "a", "6", "Owner verified invoice").returncode == 0
    assert (
        call(
            db, "launch", "run-a", "b", "1", "95", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 2
    )
    assert (
        call(
            db, "launch", "run-a", "b", "1", "94", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )
    assert json.loads(call(db, "status", "run-a").stdout)["project_spend"] == {
        "reserved": 94,
        "spent": 6,
    }


def test_approved_documents_pause_resume_and_read_only_explanation(tmp_path: Path) -> None:
    import hashlib
    import time

    spec, plan = tmp_path / "spec", tmp_path / "plan"
    spec.write_text("a")
    plan.write_text("b")
    db = tmp_path / "run.sqlite"
    args = ("approve", "run", str(spec), str(plan), "100", "1")
    hashes = tuple(hashlib.sha256(p.read_bytes()).hexdigest() for p in (spec, plan))
    future = str(int(time.time()) + 3600)
    base = "0123456789abcdef0123456789abcdef01234567"
    base_args = ("--base", base, "--shown-base", base)
    assert call(db, *args, "1", *hashes, *base_args).returncode == 2
    assert call(db, *args, future, hashes[0], hashes[0], *base_args).returncode == 2
    assert call(db, *args, future, *hashes, *base_args).returncode == 0
    assert json.loads(call(db, *args, future, *hashes, *base_args).stdout)["replayed"]
    assert call(db, *args, str(int(future) + 1), *hashes, *base_args).returncode == 2
    changed_base = "1123456789abcdef0123456789abcdef01234567"
    assert (
        call(
            db,
            *args,
            future,
            *hashes,
            "--base",
            changed_base,
            "--shown-base",
            changed_base,
        ).returncode
        == 2
    )
    pause = ("decision", "run", "D-1", "1", '{"action":"pause","reason":"owner request"}')
    assert call(db, *pause).returncode == call(db, *pause).returncode == 0
    explanation = json.loads(call(db, "explain", "run", "D-1").stdout)
    assert explanation["payload"]["reason"] == "owner request"
    assert call(db, "launch", "run", "w", "2", "0", *hashes, "--role", "builder").returncode == 2
    assert call(db, "decision", "run", "D-2", "2", '{"action":"resume"}').returncode == 0
    assert call(db, "launch", "run", "w", "3", "0", *hashes, "--role", "builder").returncode == 0


def test_approved_dispatch_policy_cannot_change_on_retry(tmp_path: Path) -> None:
    import hashlib
    import time

    db = tmp_path / "run.sqlite"
    doc = tmp_path / "spec"
    doc.write_text("approved")
    digest = hashlib.sha256(doc.read_bytes()).hexdigest()
    policy = tmp_path / "policy"
    limits = {
        "client": "codex",
        "unmetered": True,
        "max_attempt_seconds": 60,
        "routes": [{"model": "m", "effort": "high"}],
    }
    policy.write_text(json.dumps(limits))
    args = (
        "approve",
        "run",
        str(doc),
        str(doc),
        "0",
        "1",
        str(int(time.time()) + 3600),
        digest,
        digest,
        "--base",
        "0123456789abcdef0123456789abcdef01234567",
        "--shown-base",
        "0123456789abcdef0123456789abcdef01234567",
        "--dispatch-policy",
        str(policy),
        "--shown-policy",
    )
    shown = hashlib.sha256(policy.read_bytes()).hexdigest()
    assert call(db, *args, shown).returncode == 0
    limits["max_attempt_seconds"] = 1000
    policy.write_text(json.dumps(limits))
    assert call(db, *args, shown).returncode == 2
    assert call(db, *args, hashlib.sha256(policy.read_bytes()).hexdigest()).returncode == 2


def test_existing_ledger_schema_adds_approved_base_without_losing_runs(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.sqlite"
    with sqlite3.connect(path) as db:
        db.execute(
            """CREATE TABLE runs (
               id TEXT PRIMARY KEY, spec TEXT NOT NULL, plan TEXT NOT NULL,
               cap INTEGER NOT NULL, workers INTEGER NOT NULL,
               revision INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT 'approved',
               created INTEGER NOT NULL)"""
        )
        db.execute("INSERT INTO runs(id,spec,plan,cap,workers,created) VALUES('old','s','p',0,1,1)")
    from tools.dev_ledger import connect

    with connect(path) as db:
        row = db.execute("SELECT id,base_sha FROM runs WHERE id='old'").fetchone()
        assert tuple(row) == ("old", None)
        # The metered tables are added without touching the existing run.
        tables = {
            r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"metered_policies", "metered_requests", "attempt_settlements"} <= tables


def test_old_single_model_policy_migrates_to_model_and_effort_key(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.sqlite"
    old_policy = """CREATE TABLE metered_policies (
        run TEXT PRIMARY KEY REFERENCES runs(id), model TEXT NOT NULL,
        effort TEXT NOT NULL, client TEXT NOT NULL, provider TEXT NOT NULL,
        input_usd_per_million INTEGER NOT NULL, output_usd_per_million INTEGER NOT NULL,
        max_output_tokens INTEGER NOT NULL, max_input_tokens INTEGER NOT NULL,
        approved_data TEXT NOT NULL, admission TEXT NOT NULL)"""
    with sqlite3.connect(path) as db:
        db.execute(
            """CREATE TABLE runs (
               id TEXT PRIMARY KEY, spec TEXT NOT NULL, plan TEXT NOT NULL,
               cap INTEGER NOT NULL, workers INTEGER NOT NULL,
               revision INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL DEFAULT 'approved',
               created INTEGER NOT NULL)"""
        )
        db.execute("INSERT INTO runs(id,spec,plan,cap,workers,created) VALUES('old','s','p',0,1,1)")
        db.execute(old_policy)
        db.execute(
            """INSERT INTO metered_policies VALUES
               ('old','gpt-6.2-sol-ultrafast','high','openchamber','openai',
                8000,12000,8000,64000,'text-tools','responses-v1')"""
        )
    from tools.dev_ledger import connect

    with connect(path) as db:
        row = db.execute(
            "SELECT run, model, effort FROM metered_policies WHERE run='old'"
        ).fetchone()
        assert tuple(row) == ("old", "gpt-6.2-sol-ultrafast", "high")
        # The new (run, model, effort) key admits a second model on the same run.
        db.execute(
            """INSERT INTO metered_policies VALUES
               ('old','gpt-4o','low','openchamber','openai',
                4000,6000,8000,64000,'text-tools','responses-v1')"""
        )
        keys = {
            (r["model"], r["effort"])
            for r in db.execute("SELECT model, effort FROM metered_policies WHERE run='old'")
        }
        assert keys == {("gpt-6.2-sol-ultrafast", "high"), ("gpt-4o", "low")}


def test_failed_or_missing_worker_observation_blocks_acceptance(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "run.sqlite"
    start(db)
    launched = call(db, "launch", "run-a", "a", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launched.returncode == 0
    with sqlite3.connect(db) as conn:
        conn.execute("INSERT INTO events VALUES('run-a','route:a','route-resolved','{}',0)")
    assert call(db, "settle", "run-a", "a", "0").returncode == 0
    assert call(db, "accept", "run-a", "a", "1").returncode == 2
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO events VALUES('run-a','observed:a','worker-result',?,0)",
            (json.dumps({"returncode": 125}),),
        )
    assert call(db, "accept", "run-a", "a", "1").returncode == 2


def test_narrower_run_keeps_its_own_limits_inside_shared_project_cap(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db, workers=2, cap=100)
    assert call(db, "start", "small", "s", "p", "10", "1").returncode == 0
    assert (
        call(
            db, "launch", "run-a", "big", "1", "90", "spec-v1", "plan-v1", "--role", "builder"
        ).returncode
        == 0
    )
    launched = call(db, "launch", "small", "x", "1", "11", "s", "p", "--role", "builder")
    assert launched.returncode == 2
    launched = call(db, "launch", "small", "x", "1", "10", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    assert call(db, "launch", "small", "y", "1", "0", "s", "p", "--role", "builder").returncode == 2


def test_text_status_ranks_owner_decisions_before_applied_choices(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    for index, kind in enumerate(("verified", "applied", "owner"), 1):
        payload = json.dumps({"kind": kind, "summary": f"Item {index}"})
        assert call(db, "note", "run-a", f"D-{index}", "1", payload).returncode == 0
    lines = call(db, "status", "run-a", "--text").stdout.splitlines()
    assert [line.split(" · ")[0] for line in lines if line.startswith("D-")] == [
        "D-3",
        "D-2",
        "D-1",
    ]


def test_milestone_notes_keep_inflight_results_eligible(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    launched = call(db, "launch", "run-a", "w", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launched.returncode == 0
    payload = '{"kind":"verified","summary":"Fixture checked"}'
    assert call(db, "note", "run-a", "D-1", "1", payload).returncode == 0
    assert call(db, "decision", "run-a", "D-1", "1", payload).returncode == 2
    assert call(db, "settle", "run-a", "w", "0").returncode == 0
    assert call(db, "accept", "run-a", "w", "1").returncode == 0


def test_restart_settles_only_proven_terminal_unmetered_attempts(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "run.sqlite"
    start(db)
    for worker in ("finished", "unknown"):
        assert (
            call(
                db, "launch", "run-a", worker, "1", "0", "spec-v1", "plan-v1", "--role", "builder"
            ).returncode
            == 0
        )
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO dispatch_policies VALUES('run-a',?)", (json.dumps({"unmetered": True}),)
        )
        conn.execute(
            "INSERT INTO events VALUES('run-a','observed:finished','worker-result',?,0)",
            (json.dumps({"returncode": 125}),),
        )
    assert json.loads(call(db, "recover", "run-a").stdout) == {
        "settled": ["finished"],
        "awaiting_terminal_evidence": ["unknown"],
    }
    assert json.loads(call(db, "recover", "run-a").stdout)["settled"] == []
    assert call(db, "accept", "run-a", "finished", "1").returncode == 2


def test_merge_receipt_binds_accepted_tree_and_target(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            text=True,
        ).strip()

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "candidate")
    candidate = git("rev-parse", "HEAD")
    git("commit", "--allow-empty", "-qm", "merged with identical tree")
    merged = git("rev-parse", "HEAD")
    target = "refs/remotes/origin/test-target"
    git("update-ref", target, merged)
    db = tmp_path / "run.sqlite"
    start(db)
    launched = call(db, "launch", "run-a", "w", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launched.returncode == 0
    assert call(db, "settle", "run-a", "w", "0").returncode == 0
    assert call(db, "accept", "run-a", "w", "1", "--candidate", candidate).returncode == 0
    args = ("merged", "run-a", "w", candidate, merged, target)
    assert call(db, *args).returncode == call(db, *args).returncode == 0
    Path("app.txt").write_text("difference")
    git("add", "app.txt")
    git("commit", "-qm", "changed tree")
    assert (
        call(db, "merged", "run-a", "w", candidate, git("rev-parse", "HEAD"), target).returncode
        == 2
    )


def test_native_policy_enforces_subscription_and_medium_effort(tmp_path: Path) -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import approved_policy

    path = tmp_path / "policy.json"
    policy = {"client": "codex", "max_attempt_seconds": 60}

    def approve(model: str, effort: str, unmetered: bool = True) -> str | None:
        policy["unmetered"] = unmetered
        path.write_text(json.dumps({**policy, "routes": [{"model": model, "effort": effort}]}))
        return approved_policy(
            argparse.Namespace(
                dispatch_policy=path, shown_policy=hashlib.sha256(path.read_bytes()).hexdigest()
            )
        )

    message = "gpt-6.3-astra.*medium.*high.*Fable.*default"
    for effort in ("medium", "high", "low", "xhigh", "max", "ultra"):
        with pytest.raises(ValueError, match=message):
            approve("gpt-6.2-astra", effort)
    assert approve("gpt-6.3-astra", "medium") is not None
    assert approve("gpt-6.3-astra", "high") is not None
    for effort in ("low", "xhigh", "max", "ultra"):
        with pytest.raises(ValueError, match=message):
            approve("gpt-6.3-astra", effort)
    for model in ("claude-fable-5-2", "Fable"):
        assert approve(model, "high") is not None
        assert approve(model, "medium") is not None
        for effort in ("low", "xhigh", "max", "ultra"):
            with pytest.raises(ValueError, match=message):
                approve(model, effort)
    assert approve("gpt-6-luna", "low") is not None
    policy["client"] = "gemini"
    assert approve("gemini-4-neon", "high") is not None
    assert approve("gemini-pro", "medium") is not None
    assert approve("gemini-flash", "low") is not None
    policy["client"] = "codex"
    with pytest.raises(ValueError, match="subscription client"):
        approve("gpt-6.2-astra", "medium", unmetered=False)


def test_redirect_carries_only_reviewed_work_across_each_revision(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    for ident in ("source", "model"):
        assert (
            call(
                db, "launch", "run-a", ident, "1", "5", "spec-v1", "plan-v1", "--role", "builder"
            ).returncode
            == 0
        )
    reviewed = {"reason": "Source assumptions still hold", "revalidated_attempts": ["source"]}
    assert call(db, "decision", "run-a", "D-1", "1", json.dumps(reviewed)).returncode == 0
    for ident in ("source", "model"):
        assert call(db, "settle", "run-a", ident, "3").returncode == 0
    for invalid in (["source", "model"], ["source", "unknown"], ["source", "source"]):
        payload = json.dumps({**reviewed, "revalidated_attempts": invalid})
        assert call(db, "decision", "run-a", "D-2", "2", payload).returncode == 2
    assert call(db, "decision", "run-a", "D-2", "2", json.dumps(reviewed)).returncode == 0
    assert call(db, "accept", "run-a", "source", "2").returncode == 2
    assert call(db, "accept", "run-a", "model", "3").returncode == 2
    assert call(db, "accept", "run-a", "source", "3").returncode == 0
    status = json.loads(call(db, "status", "run-a").stdout)
    assert {attempt["revision"] for attempt in status["attempts"]} == {1}


def test_revalidation_requires_redirect_evidence_and_cannot_survive_pause(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    launched = call(db, "launch", "run-a", "w", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launched.returncode == 0
    ids = {"revalidated_attempts": ["w"]}
    reviewed = {**ids, "reason": "The same date still applies"}
    assert call(db, "decision", "run-a", "D-1", "1", json.dumps(ids)).returncode == 2
    assert call(db, "note", "run-a", "D-1", "1", json.dumps(reviewed)).returncode == 2
    pause = json.dumps({**reviewed, "action": "pause"})
    assert call(db, "decision", "run-a", "D-1", "1", pause).returncode == 2
    assert call(db, "decision", "run-a", "D-1", "1", json.dumps(reviewed)).returncode == 0
    assert call(db, "decision", "run-a", "D-2", "2", '{"action":"pause"}').returncode == 0
    assert call(db, "settle", "run-a", "w", "0").returncode == 0
    assert call(db, "decision", "run-a", "D-3", "3", '{"action":"resume"}').returncode == 0
    assert call(db, "accept", "run-a", "w", "4").returncode == 2


def test_competing_redirects_revalidate_only_the_winning_scope(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    start(db)
    for ident in ("a", "b"):
        assert (
            call(
                db, "launch", "run-a", ident, "1", "1", "spec-v1", "plan-v1", "--role", "builder"
            ).returncode
            == 0
        )

    def redirect(ident: str) -> int:
        payload = json.dumps({"reason": "Checked dependencies", "revalidated_attempts": [ident]})
        return call(db, "decision", "run-a", f"D-{ident}", "1", payload).returncode

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(redirect, ("a", "b")))
    assert sorted(outcomes) == [0, 2]
    for ident, result in zip(("a", "b"), outcomes, strict=True):
        assert call(db, "settle", "run-a", ident, "1").returncode == 0
        assert call(db, "accept", "run-a", ident, "2").returncode == result


def test_service_tier_safety_guardrails(tmp_path: Path) -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import approved_policy, valid_route

    assert valid_route({"model": "gpt-6.2-astra", "effort": "medium"})
    assert valid_route({"model": "gpt-6.2-astra", "effort": "high"})
    assert valid_route({"model": "gpt-6.2-astra", "effort": "medium", "service_tier": "default"})
    assert valid_route({"model": "gpt-6.2-astra", "effort": "high", "service_tier": "default"})
    assert not valid_route({"model": "gpt-6.2-astra", "effort": "medium", "service_tier": "fast"})
    assert not valid_route(
        {"model": "gpt-6.2-astra", "effort": "high", "service_tier": "ultrafast"}
    )

    assert valid_route({"model": "gpt-6.2-sol", "effort": "xhigh"})
    assert valid_route({"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "default"})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "fast"})
    assert valid_route({"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "ultrafast"})

    for route in (
        {"model": "gpt-6.2-sol", "effort": "medium", "service_tier": "ultrafast"},
        {"model": "gpt-6.2-sol", "effort": "high", "service_tier": "ultrafast"},
        {"model": "gpt-6-luna", "effort": "low", "service_tier": "ultrafast"},
        {"model": "gpt-6-luna", "effort": "medium", "service_tier": "fast"},
    ):
        assert valid_route(route)

    assert not valid_route({"model": "gpt-6.2-sol", "effort": "medium", "service_tier": "turbo"})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": "medium", "extra": "x"})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": "medium", "client": "openchamber"})
    assert not valid_route({"model": " gpt-6.2-astra ", "effort": "medium"})
    assert not valid_route({"model": "gpt-6.2-astra", "effort": " medium "})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": " xhigh "})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": "XHIGH", "service_tier": "fast"})
    assert not valid_route({"model": "gpt-6.2-sol", "effort": "XHIGH", "service_tier": "ultrafast"})
    assert not valid_route({"model": "GPT-6.2-ASTRA", "effort": "medium", "service_tier": "fast"})
    assert not valid_route({"model": "Astra", "effort": "high", "service_tier": "ultrafast"})

    path = tmp_path / "policy.json"

    def approve_routes(routes: list[dict[str, object]]) -> str | None:
        payload = {
            "client": "codex",
            "max_attempt_seconds": 60,
            "unmetered": True,
            "routes": routes,
        }
        path.write_text(json.dumps(payload))
        return approved_policy(
            argparse.Namespace(
                dispatch_policy=path, shown_policy=hashlib.sha256(path.read_bytes()).hexdigest()
            )
        )

    assert (
        approve_routes(
            [
                {"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "default"},
            ]
        )
        is not None
    )
    for bad in (
        [{"model": "gpt-6.2-astra", "effort": "high", "service_tier": "default"}],
        [{"model": "gpt-6.2-sol", "effort": "high", "service_tier": "ultrafast"}],
        [{"model": "gpt-6.2-astra", "effort": "medium", "service_tier": "fast"}],
        [{"model": "gpt-6.2-astra", "effort": "high", "service_tier": "ultrafast"}],
        [{"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "fast"}],
        [{"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "ultrafast"}],
        [{"model": "gpt-6.2-sol", "effort": "medium", "service_tier": "turbo"}],
        [{"model": "gpt-6.2-sol", "effort": "medium", "unknown": "x"}],
    ):
        with pytest.raises(ValueError):
            approve_routes(bad)


def test_multi_client_policy_validation_and_helpers(tmp_path: Path) -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import (
        approved_policy,
        policy_allows_client,
        policy_allows_route,
        policy_clients,
    )

    path = tmp_path / "policy.json"

    def approve_raw(payload: dict[str, object]) -> str | None:
        path.write_text(json.dumps(payload))
        return approved_policy(
            argparse.Namespace(
                dispatch_policy=path, shown_policy=hashlib.sha256(path.read_bytes()).hexdigest()
            )
        )

    multi = {
        "client": "gemini",
        "clients": ["gemini", "codex"],
        "max_attempt_seconds": 60,
        "unmetered": True,
        "routes": [
            {"client": "gemini", "model": "gemini-4-neon", "effort": "high"},
            {
                "client": "codex",
                "model": "gpt-6.2-astra",
                "effort": "high",
                "service_tier": "default",
            },
            {
                "client": "codex",
                "model": "gpt-6.2-sol",
                "effort": "medium",
                "service_tier": "ultrafast",
            },
        ],
    }

    check_historical_policy(multi, approve_raw)
    multi = {
        **multi,
        "routes": [
            {"client": "gemini", "model": "gemini-4-neon", "effort": "high"},
            {
                "client": "codex",
                "model": "gpt-6-luna",
                "effort": "medium",
                "service_tier": "default",
            },
            {"client": "codex", "model": "gpt-6.2-sol", "effort": "high"},
        ],
    }
    assert approve_raw(multi) is not None
    assert policy_clients(multi) == ("gemini", "codex")
    assert policy_allows_client(multi, "gemini")
    assert policy_allows_client(multi, "codex")
    assert not policy_allows_client(multi, "claude")

    assert policy_allows_route(multi, "codex", {"model": "gpt-6-luna", "effort": "medium"})
    assert policy_allows_route(
        multi,
        "codex",
        {"model": "gpt-6-luna", "effort": "medium", "service_tier": "default"},
    )
    assert not policy_allows_route(
        multi,
        "codex",
        {"model": "gpt-6.2-sol", "effort": "high", "service_tier": "ultrafast"},
    )
    assert policy_allows_route(multi, "codex", {"model": "gpt-6.2-sol", "effort": "high"})
    assert not policy_allows_route(multi, "codex", {"model": "gemini-4-neon", "effort": "high"})
    assert policy_allows_route(multi, "gemini", {"model": "gemini-4-neon", "effort": "high"})

    single = {
        "client": "codex",
        "max_attempt_seconds": 60,
        "unmetered": True,
        "routes": [
            {"model": "gpt-6-luna", "effort": "medium"},
            {"client": "codex", "model": "gpt-6.2-sol", "effort": "high"},
        ],
    }
    assert approve_raw(single) is not None
    assert policy_clients(single) == ("codex",)
    assert policy_allows_route(single, "codex", {"model": "gpt-6-luna", "effort": "medium"})
    assert not policy_allows_route(single, "gemini", {"model": "gpt-6-luna", "effort": "medium"})

    assert policy_clients({"client": "bad"}) == ()
    assert policy_clients({"client": "gemini", "clients": ["codex"]}) == ()
    assert policy_clients({"client": "gemini", "clients": []}) == ()
    assert policy_clients({"client": "gemini", "clients": "codex"}) == ()
    assert policy_clients({"client": "gemini", "clients": ["gemini", "gemini"]}) == ()
    assert policy_clients({"client": "gemini", "clients": None}) == ()
    assert policy_clients({"client": "gemini", "clients": [123]}) == ()

    unassigned_multi = {
        "client": "gemini",
        "clients": ["gemini", "codex"],
        "routes": [{"model": "gemini-4-neon", "effort": "high"}],
    }
    assert not policy_allows_route(
        unassigned_multi, "gemini", {"model": "gemini-4-neon", "effort": "high"}
    )

    for dup_raw in (
        (
            b'{"client": "codex", "client": "gemini", "max_attempt_seconds": 60, '
            b'"unmetered": true, "routes": [{"model": "gpt-6-luna", "effort": "low"}]}'
        ),
        (
            b'{"client": "codex", "max_attempt_seconds": 60, "unmetered": true, '
            b'"routes": [{"model": "gpt-6.2-sol", "effort": "medium", '
            b'"service_tier": "default", "service_tier": "ultrafast"}]}'
        ),
    ):
        path.write_bytes(dup_raw)
        with pytest.raises(ValueError, match="repeats a key"):
            approved_policy(
                argparse.Namespace(
                    dispatch_policy=path,
                    shown_policy=hashlib.sha256(dup_raw).hexdigest(),
                )
            )

    invalid_policies: list[dict[str, object]] = [
        {**multi, "extra": 1},
        {**multi, "clients": ["codex"]},
        {**multi, "clients": ["gemini", "gemini"]},
        {**multi, "clients": ["gemini", "openchamber"]},
        {**multi, "clients": []},
        {**multi, "clients": "gemini"},
        {
            **multi,
            "routes": [
                {"model": "gemini-4-neon", "effort": "high"},
                {"client": "codex", "model": "gpt-6.2-sol", "effort": "high"},
            ],
        },
        {
            **multi,
            "routes": [
                {"client": "claude", "model": "claude-fable-5-2", "effort": "high"},
                {"client": "codex", "model": "gpt-6.2-sol", "effort": "high"},
            ],
        },
        {
            **single,
            "routes": [{"client": "gemini", "model": "gemini-4-neon", "effort": "high"}],
        },
    ]
    for bad in invalid_policies:
        with pytest.raises(ValueError):
            approve_raw(bad)


def check_historical_policy(historical, approve_raw) -> None:
    import pytest

    from tools.dev_ledger import (
        parse_policy_json,
        policy_allows_client,
        policy_allows_route,
        policy_clients,
        valid_route,
    )

    assert parse_policy_json(json.dumps(historical)) == historical
    assert policy_clients(historical) == ("gemini", "codex")
    assert policy_allows_client(historical, "gemini")
    assert policy_allows_client(historical, "codex")
    assert not policy_allows_client(historical, "claude")
    assert all(valid_route(route) for route in historical["routes"])
    with pytest.raises(ValueError):
        approve_raw(historical)

    assert not policy_allows_route(
        historical, "codex", {"model": "gpt-6.2-astra", "effort": "high"}
    )
    assert not policy_allows_route(
        historical,
        "codex",
        {"model": "gpt-6.2-astra", "effort": "high", "service_tier": "default"},
    )
    assert not policy_allows_route(
        historical,
        "codex",
        {"model": "gpt-6.2-sol", "effort": "medium", "service_tier": "default"},
    )
    assert not policy_allows_route(
        historical, "codex", {"model": "gpt-6.2-sol", "effort": "medium"}
    )
    assert not policy_allows_route(
        historical, "codex", {"model": "gemini-4-neon", "effort": "high"}
    )
    assert policy_allows_route(historical, "gemini", {"model": "gemini-4-neon", "effort": "high"})


KEY_FIXTURES = Path(__file__).parent / "fixtures" / "dev_ledger"


def test_k35_route_admission_and_historical_decoding() -> None:
    from tools import dev_ledger

    cases = json.loads((KEY_FIXTURES / "k35_admission_cases.json").read_text())
    for case in cases["admissible_route"]:
        assert dev_ledger.admissible_route(case["route"]) is case["expected"], case
    for route in cases["valid_route_still_true"]:
        assert dev_ledger.valid_route(route) is True, route
    for route in cases["valid_route_false"]:
        assert dev_ledger.valid_route(route) is False, route
    for case in cases["writer_route"]:
        assert dev_ledger.writer_route(case["client"], case["route"]) is case["expected"], case


def test_k35_new_policy_admission() -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import approved_policy

    for suffix, approved in (
        ("sol_high_ultrafast", False),
        ("sol_high_fast", False),
        ("sol_high_default", True),
        ("sol_high_untiered", True),
        ("astra63_medium_high", True),
        ("astra62_medium", False),
    ):
        path = KEY_FIXTURES / f"k35_policy_{suffix}.json"
        args = argparse.Namespace(
            dispatch_policy=path, shown_policy=hashlib.sha256(path.read_bytes()).hexdigest()
        )
        if approved:
            assert approved_policy(args) is not None, suffix
        else:
            with pytest.raises(ValueError, match="gpt-6.3-astra.*medium.*high.*Fable.*default"):
                approved_policy(args)


def k38_run(tmp_path: Path, name: str, *attempts: str) -> Path:
    db = tmp_path / f"{name}.sqlite"
    assert call(db, "start", "run", "s", "p", "0", "2").returncode == 0
    for ident in attempts:
        role = "reviewer" if ident == "rv" else "builder"
        result = call(db, "launch", "run", ident, "1", "0", "s", "p", "--role", role)
        assert result.returncode == 0, result.stderr
    return db


def k38_decision(
    db: Path, ident: str, revision: int, payload: str
) -> subprocess.CompletedProcess[str]:
    raw = (KEY_FIXTURES / f"k38_{payload}.json").read_text()
    return call(db, "decision", "run", ident, str(revision), raw)


def k38_refused(
    db: Path,
    ident: str,
    revision: int,
    payload: str,
    message: str = "must revalidate every eligible builder attempt",
) -> None:
    import sqlite3
    from contextlib import closing

    revalidations = "SELECT * FROM revalidated_attempts ORDER BY run, attempt"
    with closing(sqlite3.connect(db)) as conn:
        before = conn.execute(revalidations).fetchall()
    result = k38_decision(db, ident, revision, payload)
    assert result.returncode == 2, (payload, result.stdout, result.stderr)
    assert message in result.stderr, (payload, result.stderr)
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT revision FROM runs WHERE id='run'").fetchone() == (revision,)
        assert conn.execute(
            "SELECT COUNT(*) FROM decisions WHERE run='run' AND id=?", (ident,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM events WHERE run='run' AND id=?", (f"decision:{ident}",)
        ).fetchone() == (0,)
        assert conn.execute(revalidations).fetchall() == before


def k38_advanced(db: Path, ident: str, revision: int, payload: str) -> None:
    result = k38_decision(db, ident, revision, payload)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["revision"] == revision + 1


def test_k38_owner_switch_requires_revalidating_all_eligible_work(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    db = k38_run(tmp_path, "named", "w1")
    k38_refused(db, "SW1", 1, "switch_complete")
    k38_advanced(db, "SW2", 1, "switch_names_w1")
    assert call(db, "settle", "run", "w1", "0").returncode == 0
    assert call(db, "accept", "run", "w1", "2").returncode == 0
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT * FROM revalidated_attempts").fetchall() == [("run", "w1", 2)]
        assert conn.execute(
            "SELECT state FROM attempts WHERE run='run' AND id='w1'"
        ).fetchone() == ("accepted",)

    db = k38_run(tmp_path, "missing_one", "w1", "w2")
    k38_refused(db, "SW", 1, "switch_names_w2")

    db = k38_run(tmp_path, "paused", "w1")
    k38_advanced(db, "P", 1, "pause")
    k38_advanced(db, "R", 2, "resume")
    k38_refused(db, "SW", 3, "switch_complete")
    assert call(db, "settle", "run", "w1", "0").returncode == 0
    k38_refused(db, "SW", 3, "switch_complete")
    k38_advanced(db, "SW", 3, "switch_names_w1")
    assert call(db, "accept", "run", "w1", "4").returncode == 0


def test_k38_superseded_and_reviewer_attempts_do_not_block_a_switch(tmp_path: Path) -> None:
    db = k38_run(tmp_path, "superseded", "w1")
    k38_advanced(db, "X", 1, "redirect")
    k38_advanced(db, "SW", 2, "switch_complete")

    db = k38_run(tmp_path, "reviewer", "rv")
    assert call(db, "settle", "run", "rv", "0").returncode == 0
    k38_advanced(db, "SW", 1, "switch_complete")


def test_k38_null_role_attempt_must_be_named(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    db = k38_run(tmp_path, "legacy")
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled,role) "
            "VALUES('run','w1',1,'settled',0,0,NULL)"
        )
    k38_refused(db, "SW", 1, "switch_complete")
    k38_advanced(db, "SW", 1, "switch_names_w1")


def test_k38_switch_requires_well_formed_metadata(tmp_path: Path) -> None:
    db = k38_run(tmp_path, "missing_digest")
    digest_error = "owner route switch requires a lowercase SHA-256 policy digest"
    k38_refused(db, "SW", 1, "switch_missing_policy_sha256", digest_error)
    k38_advanced(db, "SW", 1, "switch_complete")

    k38_advanced(k38_run(tmp_path, "integer_epoch"), "SW", 1, "switch_epoch_int_tier")
    messages = {
        "bad_epoch_list": "owner route switch epoch must be a string or an integer",
        "bad_epoch_null": "owner route switch epoch must be a string or an integer",
        "bad_previous_object": "previous must be route text in client/model/effort[/tier] form",
        "bad_ruling_empty": "owner route switch requires a ruling",
        "bad_ruling_number": "owner route switch requires a ruling",
        "bad_selected_five_parts": "selected must be route text in client/model/effort[/tier] form",
        "bad_selected_form": "selected must be route text in client/model/effort[/tier] form",
        "bad_sha_nonhex": digest_error,
        "bad_sha_short": digest_error,
        "bad_sha_upper": digest_error,
    }
    for path in sorted(KEY_FIXTURES.glob("k38_bad_*.json")):
        payload = path.stem.removeprefix("k38_")
        k38_refused(k38_run(tmp_path, path.stem), "SW", 1, payload, messages[payload])


def test_owner_switch_refuses_blank_epoch(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    db = k38_run(tmp_path, "blank_epoch")
    payload = json.loads((KEY_FIXTURES / "k38_switch_complete.json").read_text())
    payload["epoch"] = "  "
    with closing(sqlite3.connect(db)) as conn:
        before = list(conn.iterdump())
        result = call(db, "decision", "run", "SW", "1", json.dumps(payload))
        assert result.returncode == 2, result
        assert "epoch" in result.stderr
        assert list(conn.iterdump()) == before


def test_k312_role_controls_accept_and_merge(tmp_path: Path, monkeypatch) -> None:
    import sqlite3
    from contextlib import closing

    monkeypatch.chdir(tmp_path)

    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            text=True,
        ).strip()

    git("init", "-q")
    git("commit", "--allow-empty", "-qm", "base")
    git("branch", "side")
    git("commit", "--allow-empty", "-qm", "candidate")
    candidate = git("rev-parse", "HEAD")
    git("switch", "-q", "side")
    git("commit", "--allow-empty", "-qm", "side")
    git("merge", "--no-ff", "-qm", "merged", candidate)
    merged = git("rev-parse", "HEAD")
    target = "refs/remotes/origin/main"
    git("update-ref", target, merged)

    db = tmp_path / "roles.sqlite"
    run = "k312"
    assert call(db, "start", run, "s", "p", "0", "4").returncode == 0
    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute((KEY_FIXTURES / "k312_policy_row.sql").read_text(), {"run": run})

    for ident, role, session in (("rv1", "reviewer", "session-1"), ("b1", "builder", "session-2")):
        assert call(db, "launch", run, ident, "1", "0", "s", "p", "--role", role).returncode == 0
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute(
                "SELECT role FROM attempts WHERE run=? AND id=?", (run, ident)
            ).fetchone() == (role,)
        binding = subprocess.run(
            [
                sys.executable,
                str(SCRIPT.with_name("dev_claude_activity.py")),
                "--db",
                str(db),
                "bind",
                run,
                ident,
                session,
                role,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        assert binding.returncode == 0, binding.stderr
        assert call(db, "settle", run, ident, "0").returncode == 0

    assert call(db, "accept", run, "rv1", "1").returncode == 2
    assert call(db, "accept", run, "rv1", "1", "--candidate", candidate).returncode == 2
    assert call(db, "accept", run, "b1", "1", "--candidate", candidate).returncode == 0
    assert call(db, "merged", run, "b1", candidate, merged, target).returncode == 0
    with closing(sqlite3.connect(db)) as conn, conn:
        assert conn.execute(
            "SELECT state FROM attempts WHERE run=? AND id='rv1'", (run,)
        ).fetchone() == ("settled",)
        assert conn.execute(
            "SELECT id FROM events WHERE run=? AND id IN ('accept:rv1', 'merged:b1')", (run,)
        ).fetchall() == [("merged:b1",)]
        seed = (KEY_FIXTURES / "k312_seed.sql").read_text()
        values = {
            "run": run,
            "candidate": candidate,
            "tree": git("rev-parse", f"{candidate}^{{tree}}"),
        }
        for statement in seed.split(";"):
            if statement.strip():
                conn.execute(statement, values)

    assert call(db, "merged", run, "rv1", candidate, merged, target).returncode == 2
    assert call(db, "launch", run, "x", "1", "0", "s", "p").returncode == 2
    assert call(db, "launch", run, "x", "1", "0", "s", "p", "--role", "owner").returncode == 2
    assert call(db, "accept", run, "h1", "1").returncode == 0
    assert call(db, "accept", run, "rv2", "1").returncode == 2
    assert call(db, "accept", run, "b2", "1").returncode == 0
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute(
            "SELECT id,state FROM attempts WHERE run=? AND id IN ('b2','h1','rv2','x') ORDER BY id",
            (run,),
        ).fetchall() == [
            ("b2", "accepted"),
            ("h1", "accepted"),
            ("rv2", "settled"),
        ]
        assert (
            conn.execute(
                "SELECT id FROM events WHERE run=? AND id IN ('merged:rv1','accept:rv2')", (run,)
            ).fetchall()
            == []
        )


def seed_legacy_attempt(db: Path) -> None:
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(db)) as conn, conn:
        conn.execute(
            """CREATE TABLE attempts (
            run TEXT NOT NULL REFERENCES runs(id), id TEXT NOT NULL, revision INTEGER NOT NULL,
            state TEXT NOT NULL, reserved INTEGER NOT NULL, settled INTEGER, PRIMARY KEY(run,id)
            )"""
        )
        conn.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled) "
            "VALUES('k312','h1',1,'settled',0,0)"
        )


def test_k312_role_migration_preserves_existing_attempts(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    db = tmp_path / "legacy.sqlite"
    seed_legacy_attempt(db)
    assert call(db, "start", "k312", "s", "p", "0", "1").returncode == 0
    assert call(db, "accept", "k312", "h1", "1").returncode == 0
    with closing(sqlite3.connect(db)) as conn:
        assert conn.execute("SELECT role,state FROM attempts WHERE id='h1'").fetchone() == (
            None,
            "accepted",
        )


def test_k312_concurrent_legacy_first_open(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing
    from threading import Barrier

    def initialize(db: Path, ready: Barrier) -> subprocess.CompletedProcess[str]:
        ready.wait(timeout=10)
        return call(db, "init")

    for index in range(10):
        db = tmp_path / f"legacy-{index}.sqlite"
        seed_legacy_attempt(db)
        ready = Barrier(8)
        with ThreadPoolExecutor(max_workers=8) as pool:
            processes = [pool.submit(initialize, db, ready) for _ in range(8)]
            results = [process.result() for process in processes]
        assert all(result.returncode == 0 for result in results), results
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute(
                "SELECT name FROM pragma_table_info('attempts') WHERE name='role'"
            ).fetchall() == [("role",)]
            assert conn.execute("SELECT role FROM attempts WHERE id='h1'").fetchall() == [(None,)]


def test_k312_first_open_recovers_from_wal_upgrade_contention(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    import sqlite3
    from contextlib import closing

    from tools import dev_ledger

    db = tmp_path / "legacy.sqlite"
    seed_legacy_attempt(db)
    open_db = sqlite3.connect
    with closing(open_db(db)) as writer:
        writer.execute("BEGIN IMMEDIATE")

        class ReleaseWriterOnBusy(sqlite3.Connection):
            def execute(self, sql, parameters=(), /):
                try:
                    return super().execute(sql, parameters)
                except sqlite3.OperationalError as exc:
                    if (
                        sql == "PRAGMA journal_mode=WAL"
                        and exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    ):
                        writer.rollback()
                    raise

        def connect_with_competing_writer(*args, **kwargs):
            return open_db(*args, **kwargs, factory=ReleaseWriterOnBusy)

        monkeypatch.setattr(dev_ledger.sqlite3, "connect", connect_with_competing_writer)
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--db", str(db), "init"])
        exit_code = dev_ledger.main()

    output = capsys.readouterr()
    assert exit_code == 0, output.err
    assert json.loads(output.out) == {"ok": True, "db": str(db)}
    with closing(open_db(db)) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert conn.execute("SELECT role FROM attempts WHERE id='h1'").fetchall() == [(None,)]


def test_wal_retry_holds_exclusive_lock_until_journal_switch(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    from tools import dev_ledger

    db = tmp_path / "legacy.sqlite"
    seed_legacy_attempt(db)
    blocked = {}
    with closing(sqlite3.connect(db, isolation_level=None)) as writer:
        writer.execute("BEGIN IMMEDIATE")

        class ObserveWalRetry(sqlite3.Connection):
            def execute(self, sql, parameters=(), /):
                if sql == "PRAGMA journal_mode=WAL" and not writer.in_transaction:
                    assert not self.in_transaction
                    for operation, query in (
                        ("read", "SELECT count(*) FROM attempts"),
                        ("write", "BEGIN IMMEDIATE"),
                    ):
                        with closing(sqlite3.connect(db, timeout=0, isolation_level=None)) as other:
                            try:
                                other.execute(query).fetchall()
                            except sqlite3.OperationalError as exc:
                                blocked[operation] = exc.sqlite_errorcode
                try:
                    return super().execute(sql, parameters)
                except sqlite3.OperationalError as exc:
                    if (
                        sql == "PRAGMA journal_mode=WAL"
                        and exc.sqlite_errorcode == sqlite3.SQLITE_BUSY
                    ):
                        writer.rollback()
                    raise

        with closing(sqlite3.connect(db, isolation_level=None, factory=ObserveWalRetry)) as conn:
            dev_ledger._enable_wal(conn)
            assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
            assert conn.execute("PRAGMA locking_mode").fetchone() == ("normal",)
            with closing(sqlite3.connect(db, timeout=0, isolation_level=None)) as other:
                assert other.execute("SELECT count(*) FROM attempts").fetchone() == (1,)
                other.execute("BEGIN IMMEDIATE")
                assert other.in_transaction
                other.rollback()

    assert blocked == {"read": sqlite3.SQLITE_BUSY, "write": sqlite3.SQLITE_BUSY}


def test_k312_role_check_rejects_uppercase_on_fresh_and_migrated_schemas(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    import pytest

    for schema in ("fresh", "migrated"):
        db = tmp_path / f"{schema}.sqlite"
        if schema == "migrated":
            seed_legacy_attempt(db)
        assert call(db, "start", "k312", "s", "p", "0", "1").returncode == 0
        with (
            closing(sqlite3.connect(db)) as conn,
            pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"),
        ):
            conn.execute(
                "INSERT INTO attempts(run,id,revision,state,reserved,settled,role) "
                "VALUES('k312','bad',1,'settled',0,0,'REVIEWER')"
            )


def test_k313_metered_admission_and_historical_replays(tmp_path: Path) -> None:
    import hashlib
    import sqlite3
    from contextlib import closing

    from tools.dev_meter import load_metered_policy

    db = tmp_path / "metered.sqlite"
    run = "k313"
    assert call(db, "start", run, "s", "p", "100000", "1").returncode == 0

    def approve(path: Path, exit_code: int, *, replayed: bool = False) -> None:
        result = call(
            db,
            "metered-policy",
            run,
            str(path),
            "--shown-policy",
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )
        assert result.returncode == exit_code, (path, result.stdout, result.stderr)
        if replayed:
            assert json.loads(result.stdout)["replayed"] is True

    def verify(path: Path, *, stored: bool, event: bool) -> None:
        expected = json.loads(path.read_text())
        model, effort = expected["model"], expected["effort"]
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM metered_policies WHERE run=? AND model=? AND effort=?",
                (run, model, effort),
            ).fetchall()
            assert len(rows) == int(stored)
            if stored:
                assert load_metered_policy(conn, run, model, effort) == {"run": run, **expected}
            assert conn.execute(
                "SELECT count(*) FROM events WHERE run=? AND id=?",
                (run, f"metered-policy:{run}:{model}:{effort}"),
            ).fetchone()[0] == int(event)

    for suffix in ("astra62_medium", "fable_low", "sol_high", "sol_ultrafast_high"):
        path = KEY_FIXTURES / f"k313_metered_{suffix}.json"
        approve(path, 2)
        verify(path, stored=False, event=False)

    active = KEY_FIXTURES / "k313_metered_astra63_high.json"
    approve(active, 0)
    verify(active, stored=True, event=True)
    approve(active, 0, replayed=True)
    verify(active, stored=True, event=True)

    with closing(sqlite3.connect(db)) as conn:
        conn.executescript((KEY_FIXTURES / "k313_seed_historical.sql").read_text())
    for suffix in ("astra62_medium", "sol_high"):
        path = KEY_FIXTURES / f"k313_metered_{suffix}.json"
        verify(path, stored=True, event=False)
        approve(path, 0, replayed=True)
        verify(path, stored=True, event=False)
    sol = KEY_FIXTURES / "k313_metered_sol_high.json"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps({**json.loads(sol.read_text()), "input_usd_per_million": 2001}))
    approve(changed, 2)
    verify(sol, stored=True, event=False)


def t3_cli(db: Path, *args: str, cwd: Path = SCRIPT.parent.parent):
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--db", str(db), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def t3_rows(db: Path, query: str, parameters=()):
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(query, parameters)]


def t3_task_rows(db: Path):
    return t3_rows(db, "SELECT * FROM task_records ORDER BY context, task, ordinal")


def t3_expected(db: Path, expected) -> None:
    actual = [{key: row[key] for key in expected[0]} for row in t3_task_rows(db)]
    assert actual == sorted(expected, key=lambda row: (row["context"], row["task"], row["ordinal"]))


def t3_import_files(db: Path, *names: str):
    return t3_cli(db, "import-records", "--files", *(str(KEY_FIXTURES / name) for name in names))


def t3_git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def test_k31_sample_records_match_frozen_rows(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    t3_import_files(db, "verification_sample.md")
    expected = json.loads((KEY_FIXTURES / "expected_records.json").read_text())
    t3_expected(db, expected)
    assert t3_rows(db, "SELECT * FROM runs") == []
    assert t3_rows(db, "SELECT * FROM events") == []


def test_k32_historical_blob_conserves_records(tmp_path: Path) -> None:
    import re

    answer = (KEY_FIXTURES / "k32_count.md").read_text()
    (count,) = re.findall(r"expected `task_records` count is \*\*(\d+)\*\*", answer)
    historical = tmp_path / "VERIFICATION.md"
    subprocess.run(
        ["git", "show", "46448441c:VERIFICATION.md"],
        cwd=SCRIPT.parent.parent,
        stdout=historical.open("wb"),
        check=True,
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(historical))
    rows = t3_task_rows(db)
    assert len(rows) == int(count)
    assert all(row["route"] is None for row in rows)
    line = historical.read_text().splitlines()[325]
    unparsed = [row for row in rows if row["unparsed"]]
    (line_326,) = [row for row in unparsed if row["source_line"] == 326]
    assert line_326["task"] is None
    assert line_326["raw_line"] == line
    report = t3_cli(db, "report", "--json")
    (route,) = report["routes"]
    assert (route["route"], route["tasks"]) == ("unknown", int(count))
    assert report["unparsed"] == len(unparsed)


def test_k33_rebuild_preserves_identity_corrections_and_trims(tmp_path: Path) -> None:
    db, other = (tmp_path / name for name in ("ledger.sqlite", "rebuilt.sqlite"))
    versions = ("k33_v1.md", "k33_v2.md", "k33_v3.md")
    t3_import_files(db, *versions)
    t3_expected(db, json.loads((KEY_FIXTURES / "k33_expected.json").read_text()))
    initial = json.dumps(t3_task_rows(db), sort_keys=True)
    t3_import_files(db, *versions)
    assert json.dumps(t3_task_rows(db), sort_keys=True) == initial
    t3_import_files(other, versions[-1])
    t3_import_files(other, *versions)
    assert json.dumps(t3_task_rows(other), sort_keys=True) == initial


def test_k34_reachable_history_matches_frozen_revert_classes(tmp_path: Path) -> None:
    import pytest

    answer = json.loads((KEY_FIXTURES / "reverts.json").read_text())
    targets = [row["target_sha"] for row in answer["escapes"] if row["status"] == "verified-revert"]
    for sha in (answer["rev"], *targets):
        result = subprocess.run(
            ["git", "cat-file", "-e", f"{sha}^{{commit}}"],
            cwd=SCRIPT.parent.parent,
            check=False,
            capture_output=True,
        )
        if result.returncode:
            pytest.skip(f"K3.4 requires commit object {sha}")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", answer["rev"])
    rows = t3_rows(db, "SELECT sha, status, target_sha, pr, post_merge FROM escapes ORDER BY sha")
    assert rows == sorted(answer["escapes"], key=lambda row: row["sha"])
    assert t3_cli(db, "report", "--json")["escapes"] == answer["report_counts"]


def test_k38b_owner_switches_link_to_stored_policy_bytes(tmp_path: Path) -> None:
    import hashlib
    import re
    import time

    db = tmp_path / "ledger.sqlite"
    docs = KEY_FIXTURES / "k38b.md"
    answer = docs.read_text()
    policy = KEY_FIXTURES / "k35_policy_sol_high_untiered.json"
    docs_digest = hashlib.sha256(docs.read_bytes()).hexdigest()
    file_digest = hashlib.sha256(policy.read_bytes()).hexdigest()
    base = t3_git(SCRIPT.parent.parent, "rev-parse", "46448441c^{commit}")
    t3_cli(
        db,
        "approve",
        "k38b",
        str(docs),
        str(docs),
        "0",
        "1",
        str(int(time.time()) + 3600),
        docs_digest,
        docs_digest,
        "--base",
        base,
        "--shown-base",
        base,
        "--dispatch-policy",
        str(policy),
        "--shown-policy",
        file_digest,
    )
    query = "SELECT policy FROM dispatch_policies WHERE run = 'k38b'"
    (before,) = t3_rows(db, query)
    stored_digest = hashlib.sha256(before["policy"].encode()).hexdigest()
    assert [stored_digest, file_digest] == re.findall(r'digest" = ([a-f0-9]{64})', answer)
    assert stored_digest != file_digest
    decisions = json.loads(answer.split("```json\n")[1].split("```")[0])["owner_route_switches"]
    for revision, digest in enumerate((stored_digest, file_digest), 1):
        t3_cli(
            db,
            "decision",
            "k38b",
            f"D-K38B-{revision}",
            str(revision),
            json.dumps(
                {
                    "action": "owner-route-switch",
                    "ruling": "D498",
                    "previous": "claude/claude-sonnet-5-5/medium",
                    "selected": "codex/gpt-6.2-sol/high/ultrafast",
                    "epoch": revision,
                    "policy_sha256": digest,
                }
            ),
        )
    status = t3_cli(db, "status", "k38b")
    assert (status["run"], status["state"], status["revision"]) == ("k38b", "approved", 3)
    assert [row["id"] for row in status["decisions"]] == [row["id"] for row in decisions]
    assert status["attempts"] == []
    assert t3_cli(db, "report", "--json")["owner_route_switches"] == decisions
    assert t3_rows(db, query) == [before]
    assert t3_cli(db, "status", "k38b") == status


def t3_fixture_repo(tmp_path: Path):
    import re

    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["sh", str(KEY_FIXTURES / "make_fixture_repo.sh"), str(repo)], check=True)
    answer = (KEY_FIXTURES / "k315_k318_expected.md").read_text()
    table = [line.split("|")[1:-1] for line in answer.splitlines() if line.startswith("|")]
    tags = re.findall(r"`([a-z-]+)`", "|".join(table[0]))
    shas = {tag: t3_git(repo, "rev-parse", f"{tag}^{{commit}}") for tag in tags}
    tips = {}
    for tip, *cells, labels in table[2:]:
        tips[tip.strip().strip("`")] = (
            {
                shas[tag]: status.strip()
                for tag, status in zip(tags, cells, strict=True)
                if status.strip() != "—"
            },
            set(labels.strip().split(", ")),
        )
    return repo, shas, tips, answer


def t3_scope(db: Path, repo: Path, tip: str, expected, *, confirmed: str | None = None):
    statuses, labels = expected
    if confirmed is not None:
        statuses = {**statuses, confirmed: "confirmed-escape"}
    report = t3_cli(db, "report", "--json", cwd=repo)
    assert report["revision"] == t3_git(repo, "rev-parse", f"{tip}^{{commit}}")
    assert report["escapes"] == {
        **{
            status: list(statuses.values()).count(status)
            for status in ("candidate", "verified-revert", "unresolved-target", "confirmed-escape")
        },
        "verified_by_post_merge": {
            "true": 0,
            "false": list(statuses.values()).count("verified-revert"),
            "null": 0,
        },
    }
    rows = t3_rows(db, "SELECT sha, status FROM import_scope JOIN escapes USING (sha)")
    assert {row["sha"]: row["status"] for row in rows} == statuses
    assert sorted(row["task"] for row in t3_task_rows(db)) == sorted(labels)
    return report


def test_k315_reachable_reverts_and_confirmation_survive_reimport(tmp_path: Path) -> None:
    import re

    repo, shas, tips, answer = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    t3_scope(db, repo, "newer", tips["newer"])
    (side,) = t3_rows(db, "SELECT * FROM escapes WHERE sha = ?", (shas["side-revert"],))
    assert side["target_sha"] == t3_git(repo, "rev-parse", "side-target^{commit}")
    assert side["post_merge"] == 0
    (unresolved,) = t3_rows(db, "SELECT * FROM escapes WHERE sha = ?", (shas["unresolved"],))
    assert unresolved["target_sha"] is None
    assert unresolved["evidence"] == re.search(r"`(This reverts commit .+?)`", answer)[1]
    t3_cli(db, "link-escape", shas["side-revert"], "--confirm", "--evidence", "x", cwd=repo)
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    t3_scope(db, repo, "newer", tips["newer"], confirmed=shas["side-revert"])
    assert t3_rows(db, "SELECT * FROM escapes WHERE sha = ?", (shas["side-revert"],)) == [
        {**side, "status": "confirmed-escape", "evidence": "x"}
    ]
    assert t3_rows(db, "SELECT * FROM escapes WHERE sha = ?", (shas["unresolved"],)) == [unresolved]


def test_k316_record_boundaries_routes_and_outcomes(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    answer = json.loads((KEY_FIXTURES / "k316_expected.json").read_text())
    for versions, key, luna_fixes in (
        (("new_format.md",), "v1", 1),
        (("new_format.md", "new_format_v2.md"), "v1_then_v2", 2),
    ):
        t3_import_files(db, *versions)
        t3_expected(db, answer[key])
        report = t3_cli(db, "report", "--json")
        routes = {row["route"]: row for row in report["routes"]}
        metrics = {
            route: (
                row["tasks"],
                row["first_pass_rate"],
                row["mean_fix_rounds"],
                row["above_two"],
            )
            for route, row in routes.items()
        }
        assert metrics == {
            "codex/gpt-6.2-sol/high/ultrafast": (2, 0.5, 0.5, 0),
            "codex/gpt-6-luna/medium/fast": (1, 1, luna_fixes, 0),
            "unknown": (2, 0.5, 1, 0),
        }


def test_k318_import_scope_follows_older_and_divergent_tips(tmp_path: Path) -> None:
    repo, shas, tips, _ = t3_fixture_repo(tmp_path)
    db, fresh, divergent = (tmp_path / f"{name}.sqlite" for name in ("older", "fresh", "divergent"))
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    for database in (db, fresh):
        t3_cli(database, "import-records", "--rev", "older", cwd=repo)
    assert t3_scope(db, repo, "older", tips["older"]) == t3_scope(
        fresh, repo, "older", tips["older"]
    )
    assert t3_task_rows(db) == t3_task_rows(fresh)
    query = "SELECT sha, status, evidence FROM escapes WHERE sha = ?"
    assert t3_rows(db, query, (shas["unresolved"],))
    assert not t3_rows(fresh, query, (shas["unresolved"],))
    t3_cli(divergent, "import-records", "--rev", "x", cwd=repo)
    t3_scope(divergent, repo, "x", tips["x"])
    x_revert = shas["x-revert"]
    evidence = "confirmed under X"
    t3_cli(divergent, "link-escape", x_revert, "--confirm", "--evidence", evidence, cwd=repo)
    t3_cli(divergent, "import-records", "--rev", "y", cwd=repo)
    t3_scope(divergent, repo, "y", tips["y"])
    confirmed = [{"sha": x_revert, "status": "confirmed-escape", "evidence": evidence}]
    assert t3_rows(divergent, query, (x_revert,)) == confirmed
    t3_cli(divergent, "import-records", "--rev", "x", cwd=repo)
    t3_scope(divergent, repo, "x", tips["x"], confirmed=x_revert)
    assert t3_rows(divergent, query, (x_revert,)) == confirmed
    assert t3_rows(divergent, query, (shas["y-revert"],))


def test_ledger_record_labels_and_missing_agents(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    source = tmp_path / "records.md"
    source.write_text(
        "## Heading (PR #11)\n"
        "- Ledger parser: agent=mx-feature gates-first-pass=y\n"
        "- Labeled: agent=mx-feature gates-first-pass=y agent=mx-scaffold fix-rounds=2\n"
        "- Inline: agent=mx-feature (PR #20); Next (PR #21): agent=mx-scaffold\n"
        "- task=waiting route=opaque/route; task=next agent=mx-feature\n"
    )
    t3_cli(db, "import-records", "--files", str(source))
    assert [
        (row["task"], row["pr"], row["agent"], row["route"], row["unparsed"])
        for row in t3_task_rows(db)
    ] == [
        (None, 11, "mx-scaffold", None, 1),
        ("Labeled", 11, "mx-feature", None, 0),
        ("Ledger parser", 11, "mx-feature", None, 0),
        ("next", 11, "mx-feature", None, 0),
        ("waiting", 11, None, "opaque/route", 1),
        ("Inline", 20, "mx-feature", None, 0),
        ("Next (PR #21)", 21, "mx-scaffold", None, 0),
    ]


def test_legacy_record_boundaries_preserve_commas_in_labels(tmp_path: Path) -> None:
    historical = t3_git(SCRIPT.parent.parent, "show", "46448441c:VERIFICATION.md")
    source = tmp_path / "records.md"
    source.write_text(
        historical.splitlines()[167] + "\n"
        "- Trim, validate: agent=mx-feature fix-rounds=1, Check, publish: "
        "agent=mx-scaffold fix-rounds=2\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    rows = {row["task"]: (row["agent"], row["fix_rounds"]) for row in t3_task_rows(db)}
    assert rows["CI timeouts, method hash, knip"] == ("mx-scaffold", 0)
    assert rows["Trim, validate"] == ("mx-feature", 1)
    assert rows["Check, publish"] == ("mx-scaffold", 2)
    assert "knip" not in rows


def test_inline_code_route_round_trips_punctuation(tmp_path: Path) -> None:
    source = tmp_path / "records.md"
    source.write_text(
        "- `task=punctuated agent=mx-feature route=future/model(r2)/high/preview fix-rounds=1`\n"
        "- task=fenced agent=mx-feature ``route=future/model`v2;test/high/preview,`` fix-rounds=2\n"
        "- (task=plain agent=mx-feature route=future/model/high/preview)\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    assert {row["task"]: (row["route"], row["fix_rounds"]) for row in t3_task_rows(db)} == {
        "fenced": ("future/model`v2;test/high/preview,", 2),
        "plain": ("future/model/high/preview", None),
        "punctuated": ("future/model(r2)/high/preview", 1),
    }


def test_bare_record_paragraph_is_a_one_line_item(tmp_path: Path) -> None:
    source = tmp_path / "records.md"
    source.write_text(
        "## Heading\n"
        "task=Bare agent=mx-feature route=codex/gpt-6.2-sol/high/ultrafast\n"
        "Adjacent: agent=mx-scaffold fix-rounds=1\n"
        "## Heading with agent=mx-precise\n"
        "- Listed: agent=mx-feature\n"
        "After list: agent=mx-feature fix-rounds=2\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    assert [(row["task"], row["agent"], row["fix_rounds"]) for row in t3_task_rows(db)] == [
        ("Adjacent", "mx-scaffold", 1),
        ("Bare", "mx-feature", None),
        ("After list", "mx-feature", 2),
        ("Listed", "mx-feature", None),
    ]


def test_k32_prose_cross_reference_is_excluded(tmp_path: Path) -> None:
    historical = t3_git(SCRIPT.parent.parent, "show", "46448441c:VERIFICATION.md")
    source = tmp_path / "records.md"
    source.write_text(
        historical.splitlines()[523] + "\n"
        "- Control: agent=mx-feature, as recorded in their own entries above; fix-rounds=2\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    (control,) = t3_task_rows(db)
    assert (control["task"], control["fix_rounds"]) == ("Control", 2)


def t3_history_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "history"
    repo.mkdir()
    t3_git(repo, "init", "-q", "-b", "main")
    t3_git(repo, "config", "user.name", "Ledger fixture")
    t3_git(repo, "config", "user.email", "ledger@example.invalid")
    t3_git(repo, "config", "commit.gpgsign", "false")
    (repo / "VERIFICATION.md").write_text("- Base: agent=mx-feature\n")
    t3_git(repo, "add", "VERIFICATION.md")
    t3_git(repo, "commit", "-qm", "Base")
    return repo


def test_revert_of_direct_first_parent_commit_is_post_merge(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    t3_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "target.txt").write_text("Direct change\n")
    t3_git(repo, "add", "target.txt")
    t3_git(repo, "commit", "-qm", "Direct change")
    target = t3_git(repo, "rev-parse", "HEAD")
    t3_git(repo, "commit", "-q", "--allow-empty", "-m", "Later change")
    t3_git(repo, "revert", "--no-edit", target)
    revert = t3_git(repo, "rev-parse", "HEAD")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    assert t3_rows(db, "SELECT sha, status, target_sha, post_merge FROM escapes") == [
        {"sha": revert, "status": "verified-revert", "target_sha": target, "post_merge": 1}
    ]
    assert t3_cli(db, "report", "--json", cwd=repo)["escapes"]["verified_by_post_merge"] == {
        "true": 1,
        "false": 0,
        "null": 0,
    }
    shallow = tmp_path / "shallow"
    t3_git(repo, "clone", "-q", "--no-local", "--depth=3", str(repo), str(shallow))
    shallow_db = tmp_path / "shallow.sqlite"
    t3_cli(shallow_db, "import-records", "--rev", "main", cwd=shallow)
    assert t3_rows(shallow_db, "SELECT sha, status, target_sha, post_merge FROM escapes") == [
        {"sha": revert, "status": "verified-revert", "target_sha": target, "post_merge": None}
    ]


def test_link_escape_refuses_non_full_stored_revision(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    repo = t3_history_repo(tmp_path)
    sha = t3_git(repo, "rev-parse", "HEAD")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    with closing(sqlite3.connect(db)) as connection, connection:
        connection.execute("UPDATE import_scope SET revision=?", (sha[:12],))
    result = call(db, "link-escape", sha, "--confirm", "--evidence", "reviewed", cwd=repo)
    assert result.returncode == 2
    assert "full Git commit SHA" in result.stderr
    assert t3_rows(db, "SELECT * FROM escapes") == []
    assert t3_rows(db, "SELECT * FROM import_scope") == [{"revision": sha[:12], "sha": None}]


def test_import_tolerates_non_utf8_commit_message(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    parent = t3_git(repo, "rev-parse", "HEAD")
    tree = t3_git(repo, "rev-parse", "HEAD^{tree}")
    identity = "Ledger fixture <ledger@example.invalid> 1700000000 +0000"
    raw = f"tree {tree}\nparent {parent}\nauthor {identity}\ncommitter {identity}\n\n".encode()
    sha = (
        subprocess.check_output(
            ["git", "-C", str(repo), "hash-object", "-t", "commit", "-w", "--stdin"],
            input=raw + b"Revert caf\xe9 change\n",
        )
        .decode()
        .strip()
    )
    t3_git(repo, "update-ref", "refs/heads/main", sha)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    assert t3_rows(db, "SELECT sha, status FROM escapes") == [{"sha": sha, "status": "candidate"}]


def test_import_reports_a_gap_for_non_utf8_verification_version(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    source = repo / "VERIFICATION.md"
    damaged = b"Damaged caf\xe9 verification.\n"
    source.write_bytes(damaged)
    t3_git(repo, "commit", "-qam", "Damaged verification")
    damaged_sha = t3_git(repo, "rev-parse", "HEAD")
    source.write_text("- Later: agent=mx-feature\n")
    t3_git(repo, "commit", "-qam", "Readable verification")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    rows = t3_task_rows(db)
    (gap,) = [row for row in rows if row["unparsed"]]
    assert (gap["last_commit"], gap["source_line"], gap["raw_line"]) == (
        damaged_sha,
        1,
        damaged.decode("utf-8", errors="replace").strip(),
    )
    assert {row["task"] for row in rows if not row["unparsed"]} == {"Base", "Later"}
    assert t3_cli(db, "report", "--json", cwd=repo)["unparsed"] == 1


def test_invalid_import_arguments_preserve_records_and_scope(tmp_path: Path) -> None:
    repo, _, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    queries = (
        "SELECT * FROM task_records ORDER BY rowid",
        "SELECT * FROM import_scope ORDER BY revision, sha",
        "SELECT * FROM escapes ORDER BY sha",
    )
    before = [t3_rows(db, query) for query in queries]
    for option in ("--output=x", "-x"):
        t3_git(repo, "update-ref", f"refs/tags/{option}", "older")
    for args in (
        ("--rev=--output=x",),
        ("--rev=-x",),
        ("--files", str(KEY_FIXTURES / "new_format.md"), str(tmp_path / "missing.md")),
    ):
        result = call(db, "import-records", *args, cwd=repo)
        assert result.returncode == 2, result.stderr
        assert [t3_rows(db, query) for query in queries] == before


def test_import_refuses_out_of_range_fix_rounds_without_changing_ledger(tmp_path: Path) -> None:
    repo, _, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    queries = (
        "SELECT * FROM task_records ORDER BY rowid",
        "SELECT * FROM import_scope ORDER BY revision, sha",
        "SELECT * FROM escapes ORDER BY sha",
    )
    before = [t3_rows(db, query) for query in queries]
    source = tmp_path / "overflow.md"
    source.write_text(
        "- task=T1 agent=mx-feature fix-rounds=99999999999999999999 gates-first-pass=y\n"
    )

    result = call(db, "import-records", "--files", str(source), cwd=repo)

    assert result.returncode == 2, result.stderr
    error = json.loads(result.stderr)
    assert error["ok"] is False
    assert "fix-rounds" in error["error"]
    assert "SQLite INTEGER" in error["error"]
    assert [t3_rows(db, query) for query in queries] == before


def test_link_escape_resolves_abbreviated_sha_for_lookup_and_confirmation(tmp_path: Path) -> None:
    repo, shas, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    sha = shas["side-revert"]
    query = "SELECT * FROM escapes ORDER BY sha"
    before = t3_rows(db, query)
    (expected,) = [row for row in before if row["sha"] == sha]

    assert t3_cli(db, "link-escape", sha, cwd=repo) == expected
    assert t3_cli(db, "link-escape", sha[:8], cwd=repo) == expected
    assert t3_rows(db, query) == before

    confirmed = t3_cli(db, "link-escape", sha[:8], "--confirm", "--evidence", "reviewed", cwd=repo)
    assert confirmed == {**expected, "status": "confirmed-escape", "evidence": "reviewed"}
    assert t3_rows(db, query) == [confirmed if row["sha"] == sha else row for row in before]


def test_link_escape_requires_confirm_and_nonblank_evidence(tmp_path: Path) -> None:
    repo, shas, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    query = "SELECT * FROM escapes ORDER BY sha"
    before = t3_rows(db, query)
    for flags in (("--confirm",), ("--confirm", "--evidence", "  "), ("--evidence", "reviewed")):
        result = call(db, "link-escape", shas["side-revert"], *flags, cwd=repo)
        assert result.returncode == 2
        assert "requires --confirm and nonblank --evidence" in result.stderr
        assert t3_rows(db, query) == before


def test_k31_sample_records_match_frozen_rows_file_path_load() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("dev_ledger_path_load", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    assert spec.name not in sys.modules
    spec.loader.exec_module(module)
    source = next(module.source_records("- task=T agent=mx-feature fix-rounds=1\n"))
    record = module.TaskRecord(source, 1, None, None)
    assert record.values()[:9] == ("T", None, None, 1, "mx-feature", None, None, 1, None)
    escape = module.Escape("a" * 40, "candidate")
    assert (escape.sha, escape.status, escape.target_sha) == ("a" * 40, "candidate", None)


def test_k32_historical_blob_conserves_records_lead_in_pr(tmp_path: Path) -> None:
    from collections import Counter

    lines = t3_git(SCRIPT.parent.parent, "show", "46448441c:VERIFICATION.md").splitlines()
    source = tmp_path / "records.md"
    source.write_text("\n".join([lines[804], "", *lines[810:816]]) + "\n")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    rows = t3_task_rows(db)
    assert Counter(row["pr"] for row in rows) == {
        339: 48,
        340: 38,
        341: 24,
        342: 18,
        343: 13,
        344: 57,
    }
    assert {row["context"] for row in rows} == {f"#{n}" for n in range(339, 345)}


def test_ledger_record_labels_and_missing_agents_value_grammar(tmp_path: Path) -> None:
    source = tmp_path / "records.md"
    source.write_text(
        "## Heading (PR #900)\n"
        "- Colon: agent=mx-feature fix-rounds=0 gates-first-pass=n: the coordinator\n"
        "- Rounds colon: agent=mx-feature fix-rounds=2: two rounds gates-first-pass=y\n"
        "- Owner: agent=mx-feature fix-rounds=3+owner gates-first-pass=n\n"
        "- `task=T1 agent=mx-feature fix-rounds=2 gates-first-pass=y.`\n"
        "- `task=T2 agent=mx-feature gates-first-pass=y fix-rounds=2.`\n"
        "- Unknown: agent=not known fix-rounds=not known gates-first-pass=not known.\n"
        "- Docs: agent=mx-feature fix-rounds=0 gates-first-pass=n/a\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    got = {
        r["task"]: (
            r["agent"],
            r["fix_rounds"],
            r["gates_first_pass"],
            r["unparsed"],
            r["raw_line"],
        )
        for r in t3_task_rows(db)
    }
    assert got == {
        "Colon": ("mx-feature", 0, "n", 0, None),
        "Rounds colon": ("mx-feature", 2, "y", 0, None),
        "Owner": (
            "mx-feature",
            None,
            "n",
            1,
            "- Owner: agent=mx-feature fix-rounds=3+owner gates-first-pass=n",
        ),
        "T1": ("mx-feature", 2, "y", 0, None),
        "T2": ("mx-feature", 2, "y", 0, None),
        "Unknown": ("not known", None, None, 0, None),
        "Docs": ("mx-feature", 0, None, 0, None),
    }


def test_revert_of_direct_first_parent_commit_is_post_merge_without_main_refs(
    tmp_path: Path,
) -> None:
    repo = t3_history_repo(tmp_path)
    t3_git(repo, "branch", "-m", "main", "trunk")
    (repo / "target.txt").write_text("Direct change\n")
    t3_git(repo, "add", "target.txt")
    t3_git(repo, "commit", "-qm", "Direct change")
    target = t3_git(repo, "rev-parse", "HEAD")
    t3_git(repo, "commit", "-q", "--allow-empty", "-m", "Later change")
    t3_git(repo, "revert", "--no-edit", target)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "trunk", cwd=repo)
    assert [r["post_merge"] for r in t3_rows(db, "SELECT post_merge FROM escapes")] == [None]
    t3_git(repo, "update-ref", "refs/heads/main", "trunk")
    t3_cli(db, "import-records", "--rev", "trunk", cwd=repo)
    assert [r["post_merge"] for r in t3_rows(db, "SELECT post_merge FROM escapes")] == [1]


def test_import_reports_a_gap_for_non_utf8_verification_version_keeps_valid_records(
    tmp_path: Path,
) -> None:
    source = tmp_path / "records.md"
    source.write_bytes(
        b"Bad prose \xff\n## PR #77\n- task=A agent=mx-feature fix-rounds=0\n"
        b"- task=B agent=mx-feature fix-rounds=1 \xfe\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source), str(source))
    rows = t3_task_rows(db)
    kept = [(r["task"], r["pr"], r["fix_rounds"], r["unparsed"]) for r in rows if not r["unparsed"]]
    assert kept == [("A", 77, 0, 0)]
    gaps = sorted((r["source_line"], r["raw_line"]) for r in rows if r["unparsed"])
    assert gaps == [
        (1, "Bad prose �"),
        (4, "- task=B agent=mx-feature fix-rounds=1 �"),
    ]


def test_invalid_import_arguments_preserve_records_and_scope_empty_rev(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    t3_git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    db = tmp_path / "ledger.sqlite"
    result = call(db, "import-records", "--rev", "", cwd=repo)
    assert result.returncode == 2, result.stderr
    assert t3_rows(db, "SELECT * FROM task_records") == []
    assert t3_rows(db, "SELECT * FROM import_scope") == []


def test_invalid_import_arguments_preserve_records_and_scope_oversized_pr(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    source = tmp_path / "big.md"
    source.write_text("## Heading\n- Fix (#99999999999999999999): agent=mx-feature fix-rounds=0\n")
    result = call(db, "import-records", "--files", str(source))
    assert result.returncode == 2, result.stderr


def test_link_escape_resolves_abbreviated_sha_for_lookup_and_confirmation_hex_named_ref(
    tmp_path: Path,
) -> None:
    repo = t3_history_repo(tmp_path)
    base = t3_git(repo, "rev-parse", "HEAD")
    assert not base.startswith("cafe")
    t3_git(repo, "tag", "cafe", base)
    t3_git(repo, "commit", "-q", "--allow-empty", "-m", "Undo", "-m", "This reverts commit cafe.")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    assert [r["status"] for r in t3_rows(db, "SELECT status FROM escapes")] == ["unresolved-target"]
    assert call(db, "link-escape", "cafe", cwd=repo).returncode == 2
    result = call(db, "link-escape", "cafe", "--confirm", "--evidence", "checked", cwd=repo)
    assert result.returncode == 2, result.stderr
    assert "unknown escape commit" in result.stderr


def test_k316_record_boundaries_routes_and_outcomes_literal_unknown_route(tmp_path: Path) -> None:
    source = tmp_path / "records.md"
    source.write_text(
        "- Legacy: agent=mx-feature fix-rounds=0\n"
        "- task=T1 agent=mx-feature route=unknown fix-rounds=0\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    routes = t3_cli(db, "report", "--json")["routes"]
    assert [(r["route"], r["tasks"]) for r in routes] == [("unknown", 2)]


def test_k316_record_boundaries_routes_and_outcomes_report_boundaries(tmp_path: Path) -> None:
    source = tmp_path / "records.md"
    source.write_text(
        "- task=A agent=a route=r fix-rounds=3 gates-first-pass=y\n"
        "- task=B agent=a route=r fix-rounds=4 gates-first-pass=n\n"
        "- task=C agent=a route=r\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    (route,) = t3_cli(db, "report", "--json")["routes"]
    assert (
        route["tasks"],
        route["first_pass_rate"],
        route["mean_fix_rounds"],
        route["above_two"],
    ) == (3, 0.5, 3.5, 2)
    text = call(db, "report")
    assert text.returncode == 0 and text.stdout.startswith("Route | Tasks")


def test_owner_report_counts_lines_above_two_fix_rounds_d610(tmp_path: Path) -> None:
    # D610: "A line above 2 fix rounds goes to the owner": 3 counts, 2 does not.
    source = tmp_path / "records.md"
    source.write_text(
        "- task=A agent=a route=r fix-rounds=2 gates-first-pass=n\n"
        "- task=B agent=a route=r fix-rounds=3 gates-first-pass=n\n"
    )
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--files", str(source))
    (route,) = t3_cli(db, "report", "--json")["routes"]
    assert (route["tasks"], route["above_two"]) == (2, 1)


def test_k318_import_scope_follows_older_and_divergent_tips_non_revert_confirm(
    tmp_path: Path,
) -> None:
    repo, _, _, _ = t3_fixture_repo(tmp_path)
    target = t3_git(repo, "rev-parse", "x-target^{commit}")
    db = tmp_path / "ledger.sqlite"

    def count() -> int:
        return t3_cli(db, "report", "--json", cwd=repo)["escapes"]["confirmed-escape"]

    t3_cli(db, "import-records", "--rev", "x", cwd=repo)
    t3_cli(db, "link-escape", target, "--confirm", "--evidence", "fixed forward", cwd=repo)
    assert count() == 1
    t3_cli(db, "import-records", "--rev", "y", cwd=repo)
    assert count() == 0
    t3_cli(db, "import-records", "--rev", "x", cwd=repo)
    assert count() == 1
    assert t3_rows(db, "SELECT status, evidence FROM escapes WHERE sha=?", (target,)) == [
        {"status": "confirmed-escape", "evidence": "fixed forward"}
    ]


def test_k33_rebuild_preserves_identity_corrections_and_trims_first_commit(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    first = t3_git(repo, "rev-parse", "HEAD")
    (repo / "VERIFICATION.md").write_text("- Base: agent=mx-feature fix-rounds=1\n")
    t3_git(repo, "commit", "-qam", "Correct")
    second = t3_git(repo, "rev-parse", "HEAD")
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    (row,) = t3_task_rows(db)
    assert (row["first_commit"], row["last_commit"], row["corrections"]) == (first, second, 1)


def test_files_import_preserves_escape_report_scope(tmp_path: Path) -> None:
    repo, _, tips, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    before = t3_scope(db, repo, "newer", tips["newer"])

    t3_import_files(db, "new_format.md")

    after = t3_cli(db, "report", "--json", cwd=repo)
    assert after["revision"] == before["revision"]
    assert after["escapes"] == before["escapes"]


def test_link_escape_confirms_with_warning_before_first_import(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    sha = t3_git(repo, "rev-parse", "HEAD")
    db = tmp_path / "ledger.sqlite"

    result = t3_cli(db, "link-escape", sha, "--confirm", "--evidence", "reviewed", cwd=repo)

    assert result["status"] == "confirmed-escape"
    assert result.get("warning") == (
        "No revision has been imported, so report will not count this escape "
        "until import-records --rev runs."
    )
    assert t3_cli(db, "report", "--json", cwd=repo)["escapes"]["confirmed-escape"] == 0
    t3_cli(db, "import-records", "--rev", "HEAD", cwd=repo)
    assert t3_cli(db, "report", "--json", cwd=repo)["escapes"]["confirmed-escape"] == 1


def test_link_escape_lookup_can_read_during_ledger_write(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    from argparse import Namespace
    from contextlib import closing

    from tools.dev_ledger import connect, link_escape

    repo, shas, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "newer", cwd=repo)
    monkeypatch.chdir(repo)

    with closing(connect(db)) as reader, closing(connect(db)) as writer:
        reader.execute("PRAGMA busy_timeout=0")
        with writer:
            writer.execute("BEGIN IMMEDIATE")
            link_escape(reader, Namespace(sha=shas["side-revert"], confirm=False, evidence=None))

    assert json.loads(capsys.readouterr().out)["status"] == "verified-revert"


def test_link_escape_confirm_retries_when_import_changes_during_git(
    tmp_path: Path, monkeypatch
) -> None:
    from argparse import Namespace
    from contextlib import closing

    import pytest

    from tools.dev_ledger import connect, link_escape

    repo, _, _, _ = t3_fixture_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    sha = t3_git(repo, "rev-parse", "x-target^{commit}")
    t3_cli(db, "import-records", "--rev", "x", cwd=repo)
    monkeypatch.chdir(repo)
    run = subprocess.run

    def reimport_during_git(command, *args, **kwargs):
        if command[:3] == ["git", "merge-base", "--is-ancestor"]:
            t3_cli(db, "import-records", "--rev", "y", cwd=repo)
        return run(command, *args, **kwargs)

    with closing(connect(db)) as connection, connection, monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", reimport_during_git)
        with pytest.raises(ValueError, match="retry"):
            link_escape(connection, Namespace(sha=sha, confirm=True, evidence="reviewed"))

    assert t3_rows(db, "SELECT sha FROM escapes WHERE sha=?", (sha,)) == []
    assert t3_cli(db, "report", "--json", cwd=repo)["revision"] == t3_git(repo, "rev-parse", "y")


R1 = "- task=T agent=mx-feature model=sonnet fix-rounds=1 gates-first-pass=y\n"
R2 = "- task=T agent=mx-feature model=haiku fix-rounds=0 gates-first-pass=y\n"
R3 = "- task=T agent=mx-feature model=opus fix-rounds=2 gates-first-pass=n\n"


def _versions(tmp_path: Path, *texts: str) -> list[str]:
    out = []
    for number, text in enumerate(texts, 1):
        path = tmp_path / f"v{number}.md"
        path.write_text("## Ledger checks\n\n" + text)
        out.append(str(path))
    return out


def _project(db: Path) -> list[tuple[object, ...]]:
    return [
        (
            r["ordinal"],
            r["legacy_model"],
            r["fix_rounds"],
            r["gates_first_pass"],
            r["corrections"],
            r["ambiguous"],
        )
        for r in t3_task_rows(db)
    ]


def test_k33_rebuild_preserves_identity_corrections_and_trims_revived_ambiguous(
    tmp_path: Path,
) -> None:
    db = tmp_path / "ledger.sqlite"
    t3_cli(
        db,
        "import-records",
        "--files",
        *_versions(
            tmp_path, R1 + R2 + R3, R1 + R3, R2 + R3.replace("fix-rounds=2", "fix-rounds=3")
        ),
    )
    assert _project(db) == [
        (1, "sonnet", 1, "y", 0, 1),
        (2, "haiku", 0, "y", 0, 0),
        (3, "opus", 2, "n", 0, 1),
        (4, "opus", 3, "n", 0, 1),
    ]
    assert t3_cli(db, "report", "--json")["ambiguous"] == 3


def test_k33_rebuild_preserves_identity_corrections_and_trims_revived_edit(tmp_path: Path) -> None:
    db = tmp_path / "ledger.sqlite"
    t3_cli(
        db,
        "import-records",
        "--files",
        *_versions(tmp_path, R1 + R2, R1, R1.replace("fix-rounds=1", "fix-rounds=2") + R2),
    )
    assert _project(db) == [(1, "sonnet", 2, "y", 1, 0), (2, "haiku", 0, "y", 0, 0)]
    assert t3_cli(db, "report", "--json")["ambiguous"] == 0


def test_link_escape_requires_confirm_and_nonblank_evidence_unknown_escape(tmp_path: Path) -> None:
    repo = t3_history_repo(tmp_path)
    db = tmp_path / "ledger.sqlite"
    t3_cli(db, "import-records", "--rev", "main", cwd=repo)
    result = call(db, "link-escape", t3_git(repo, "rev-parse", "HEAD"), cwd=repo)
    assert result.returncode == 2 and "unknown escape" in result.stderr


def test_valid_route_d625_truth_table() -> None:
    from tools.dev_ledger import valid_route

    sol_ultra = {"model": "gpt-6.2-sol", "effort": "xhigh", "service_tier": "ultrafast"}
    assert valid_route(sol_ultra)
    assert not valid_route({**sol_ultra, "service_tier": "fast"})
    assert not valid_route({**sol_ultra, "effort": "XHIGH"})
    assert not valid_route({"model": "gpt-6-luna", "effort": "xhigh", "service_tier": "ultrafast"})
    assert not valid_route({"model": "gpt-6-luna", "effort": "xhigh", "service_tier": "fast"})
    assert not valid_route({"model": "gpt-6.3-astra", "effort": "xhigh"})
    assert not valid_route({"model": "gpt-6.3-astra", "effort": "medium", "service_tier": "fast"})
    assert valid_route({"model": "claude-fable-5-2", "effort": "medium"})
    assert not valid_route({"model": "claude-fable-5-2", "effort": "low"})
    for hybrid in ("gpt-6.3-astra-sol", "gpt-6.2-sol-astra", "claude-fable-sol"):
        assert not valid_route({"model": hybrid, "effort": "xhigh", "service_tier": "ultrafast"})


def cloud_policy() -> dict[str, object]:
    return {
        "client": "codex",
        "unmetered": True,
        "max_attempt_seconds": 60,
        "routes": [{"model": "gpt-6-luna", "effort": "medium"}],
    }


def cloud_scope() -> dict[str, object]:
    return {
        "environments": ["gh-codespace"],
        "codespaces": ["approved-host"],
        "remote_root": "/workspaces/credit-os2",
        "publish": "bundle_only",
        "branch_prefix": "cloud-dev/",
    }


def test_cloud_approval_binds_displayed_policy_bytes(tmp_path: Path) -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import approved_policy, parse_policy_json

    cloud = cloud_scope()
    payload = {**cloud_policy(), "cloud": cloud}
    raw = json.dumps(payload).encode()
    path = tmp_path / "dispatch.json"
    path.write_bytes(raw)
    args = argparse.Namespace(dispatch_policy=path, shown_policy=hashlib.sha256(raw).hexdigest())
    approved = approved_policy(args)
    assert approved is not None
    assert parse_policy_json(approved) == payload

    for field, value in (
        ("codespaces", ["other-host"]),
        ("remote_root", "/workspaces/other"),
        ("publish", "push_branch"),
        ("branch_prefix", "other/"),
    ):
        path.write_text(json.dumps({**payload, "cloud": {**cloud, field: value}}))
        with pytest.raises(ValueError, match="approved card"):
            approved_policy(args)


def test_cloud_policy_rejects_invalid_fields(tmp_path: Path) -> None:
    import argparse
    import hashlib

    import pytest

    from tools.dev_ledger import approved_policy, parse_policy_json

    cloud = cloud_scope()
    malformed: list[object] = [None, [], {**cloud, "extra": True}]
    malformed.extend({k: v for k, v in cloud.items() if k != field} for field in cloud)
    malformed.extend(
        {**cloud, field: value}
        for field, value in (
            ("environments", []),
            ("environments", ["gh-codespace", "local"]),
            ("codespaces", []),
            ("codespaces", "approved-host"),
            ("codespaces", ["approved-host", "-option"]),
            ("codespaces", ["host;"]),
            ("remote_root", "/workspaces/../other"),
            ("remote_root", "/workspaces//credit-os2"),
            ("remote_root", "/workspaces/credit os2"),
            ("publish", "force_push"),
            ("branch_prefix", "cloud-dev"),
            ("branch_prefix", "cloud/dev/"),
        )
    )
    path = tmp_path / "dispatch.json"
    for value in malformed:
        raw = json.dumps({**cloud_policy(), "cloud": value}).encode()
        path.write_bytes(raw)
        with pytest.raises(ValueError):
            parse_policy_json(raw)
        with pytest.raises(ValueError):
            approved_policy(
                argparse.Namespace(
                    dispatch_policy=path, shown_policy=hashlib.sha256(raw).hexdigest()
                )
            )


def test_cloud_policy_allows_only_bound_environment_host_root_and_publication() -> None:
    from tools.dev_ledger import policy_allows_cloud

    local = cloud_policy()
    host, root = "approved-host", "/workspaces/credit-os2"
    assert policy_allows_cloud(local, "local", None, None, None)
    assert not policy_allows_cloud(local, "gh-codespace", host, root, "bundle_only")
    cloud = cloud_scope()
    policy = {**local, "cloud": cloud}
    assert not policy_allows_cloud(policy, "local", host, None, None)
    assert not policy_allows_cloud(policy, "local", None, root, None)
    assert not policy_allows_cloud(policy, "local", None, None, "bundle_only")
    assert not policy_allows_cloud(policy, "other", host, root, None)
    assert not policy_allows_cloud(policy, "gh-codespace", "other-host", root, "bundle_only")
    assert not policy_allows_cloud(policy, "gh-codespace", host, "/workspaces/other", "bundle_only")
    assert not policy_allows_cloud(policy, "gh-codespace", host, root, "push_branch")
    for mode in (None, "bundle_only"):
        assert policy_allows_cloud(policy, "gh-codespace", host, root, mode)
    push_policy = {**policy, "cloud": {**cloud, "publish": "push_branch"}}
    for mode in (None, "bundle_only", "push_branch"):
        assert policy_allows_cloud(push_policy, "gh-codespace", host, root, mode)


def seed_cloud_attempt(
    db: Path, *, environment: str = "gh-codespace", observed: dict[str, object] | None = None
) -> None:
    from contextlib import closing

    from tools.dev_ledger import connect, event

    start(db)
    launch = call(db, "launch", "run-a", "a", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launch.returncode == 0, launch.stderr
    policy = {**cloud_policy(), "cloud": cloud_scope()}
    with closing(connect(db)) as conn, conn:
        # Persist route evidence independently of the approval and transport paths.
        conn.execute("INSERT INTO dispatch_policies VALUES(?,?)", ("run-a", json.dumps(policy)))
        event(conn, "run-a", "route:a", "route-resolved", {"environment": environment})
        if observed is not None:
            event(conn, "run-a", "observed:a", "worker-result", observed)


def test_cloud_settle_requires_exit_confirmation(tmp_path: Path) -> None:
    import argparse
    from contextlib import closing

    import pytest

    from tools.dev_ledger import connect, settle_run

    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db)
    with closing(connect(db)) as conn:
        with pytest.raises(ValueError):
            settle_run(conn, argparse.Namespace(run="run-a", id="a", actual=0))
        assert not conn.in_transaction
        row = conn.execute("SELECT state, settled FROM attempts").fetchone()
        assert tuple(row) == ("active", None)
    assert call(db, "settle", "run-a", "a", "0").returncode == 2
    assert call(db, "confirm-remote-exit", "run-a", "a", "--reason", " ").returncode == 2
    confirmed = call(
        db, "confirm-remote-exit", "run-a", "a", "--reason", "Exited", "--remote-exec-id", "exec-42"
    )
    assert confirmed.returncode == 0, confirmed.stderr
    with closing(connect(db)) as conn:
        row = conn.execute(
            "SELECT kind, result FROM events WHERE id='remote-terminated:a'"
        ).fetchone()
        assert row["kind"] == "remote-terminated"
        evidence = json.loads(row["result"])
        assert evidence["reason"] == "Exited"
        assert evidence["remote_exec_id"] == "exec-42"
        assert conn.execute("SELECT state FROM attempts").fetchone()["state"] == "active"
    settled = call(db, "settle", "run-a", "a", "0")
    assert settled.returncode == 0, settled.stderr
    assert call(db, "confirm-remote-exit", "run-a", "a", "--reason", "Exited").returncode == 2


def test_cloud_recover_waits_for_confirmed_exit(tmp_path: Path) -> None:
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, observed={"returncode": 125, "remote_terminated": False})
    recover = call(db, "recover", "run-a")
    assert recover.returncode == 0, recover.stderr
    assert json.loads(recover.stdout) == {"settled": [], "awaiting_terminal_evidence": ["a"]}
    confirmed = call(db, "confirm-remote-exit", "run-a", "a", "--reason", "Exited")
    assert confirmed.returncode == 0, confirmed.stderr
    recover = call(db, "recover", "run-a")
    assert recover.returncode == 0, recover.stderr
    assert json.loads(recover.stdout) == {"settled": ["a"], "awaiting_terminal_evidence": []}


def test_cloud_termination_guard_requires_positive_evidence_and_preserves_local(
    tmp_path: Path,
) -> None:
    from contextlib import closing

    from tools.dev_ledger import connect, event, remote_termination_block

    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, observed={"returncode": 0, "remote_terminated": 1})
    with closing(connect(db)) as conn, conn:
        event(conn, "run-a", "remote-terminated:a", "note", {"reason": "Wrong event kind"})
        reason = remote_termination_block(conn, "run-a", "a")
        assert isinstance(reason, str) and reason.strip()

    recovery_db = tmp_path / "recovery.sqlite"
    seed_cloud_attempt(recovery_db, observed={"returncode": 0, "remote_terminated": True})
    with closing(connect(recovery_db)) as conn:
        assert remote_termination_block(conn, "run-a", "a") is None
    recover = call(recovery_db, "recover", "run-a")
    assert recover.returncode == 0, recover.stderr
    assert json.loads(recover.stdout) == {"settled": ["a"], "awaiting_terminal_evidence": []}

    local_db = tmp_path / "local.sqlite"
    seed_cloud_attempt(local_db, environment="local")
    with closing(connect(local_db)) as conn:
        assert remote_termination_block(conn, "run-a", "a") is None
    assert call(local_db, "confirm-remote-exit", "run-a", "a", "--reason", "Exited").returncode == 2
    settle = call(local_db, "settle", "run-a", "a", "0")
    assert settle.returncode == 0, settle.stderr


BAD_CLOUD_ROOTS = (
    "//",
    "//workspaces/credit-os2",
    "/",
    "/workspaces/credit-os2/",
    "/workspaces/./credit-os2",
)
BAD_CLOUD_PREFIXES = (
    "../",
    "./",
    "a..b/",
    "dev../",
    ".hidden/",
    "-flag/",
    "dev.lock/",
)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("codespaces", ["approved-host", "approved-host"]),
        *(("remote_root", root) for root in BAD_CLOUD_ROOTS),
        *(("branch_prefix", prefix) for prefix in BAD_CLOUD_PREFIXES),
    ],
)
def test_cloud_policy_refuses_ambiguous_paths_and_duplicate_hosts(
    field: str, value: object
) -> None:
    policy = {**cloud_policy(), "cloud": {**cloud_scope(), field: value}}
    with pytest.raises(ValueError):
        dev_ledger.parse_policy_json(json.dumps(policy).encode())
    assert not dev_ledger.policy_allows_cloud(policy, "local", None, None, None)


@pytest.mark.parametrize("prefix", ["_dev/", "dev./", "a" * 64 + "/"])
def test_cloud_policy_accepts_valid_branch_prefixes(tmp_path: Path, prefix: str) -> None:
    policy = {**cloud_policy(), "cloud": {**cloud_scope(), "branch_prefix": prefix}}
    raw = json.dumps(policy).encode()
    assert dev_ledger.parse_policy_json(raw) == policy
    path = tmp_path / "dispatch.json"
    path.write_bytes(raw)
    args = argparse.Namespace(dispatch_policy=path, shown_policy=hashlib.sha256(raw).hexdigest())
    assert dev_ledger.approved_policy(args) == json.dumps(policy, sort_keys=True)
    assert dev_ledger.policy_allows_cloud(
        policy, "gh-codespace", "approved-host", "/workspaces/credit-os2", "bundle_only"
    )


def test_local_cloud_policy_checks_present_scope() -> None:
    policy = cloud_policy()
    assert dev_ledger.policy_allows_cloud(policy, "local", None, None, None)
    valid = {**policy, "cloud": cloud_scope()}
    assert dev_ledger.policy_allows_cloud(valid, "local", None, None, None)
    for cloud in (None, {}, {"environments": ["gh-codespace"]}):
        assert not dev_ledger.policy_allows_cloud(
            {**policy, "cloud": cloud}, "local", None, None, None
        )


@pytest.mark.parametrize(
    "record",
    [
        ("route:a", "route-resolved", raw, None)
        for raw in (
            None,
            "[]",
            "null",
            "{bad",
            '{"environment": 3}',
            '{"environment": null}',
            '{"environment": ""}',
            '{"environment": "   "}',
            '{"environment": " gh-codespace"}',
        )
    ]
    + [
        ("observed:a", "worker-result", None, "recover"),
        ("observed:a", "worker-result", "[]", "ledger"),
        ("observed:a", "worker-result", "null", "meter"),
        ("observed:a", "worker-result", "{bad", "recover"),
        ("observed:a", "note", '{"remote_terminated": true, "returncode": 0}', "recover"),
    ],
)
def test_cloud_settlement_and_recovery_require_valid_exit_evidence(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    record: tuple[str, str, str | None, str | None],
) -> None:
    event_id, kind, raw, after_confirmation = record
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, observed={"returncode": 0, "remote_terminated": True})
    launch = call(db, "launch", "run-a", "b", "1", "0", "spec-v1", "plan-v1", "--role", "builder")
    assert launch.returncode == 0, launch.stderr
    args = argparse.Namespace(run="run-a", id="a", actual=0, reason="Exited", remote_exec_id=None)
    with closing(dev_ledger.connect(db)) as conn:
        if raw is None:
            # The current schema disallows SQL NULL. Exercise a damaged record on this connection.
            conn.execute("CREATE TEMP TABLE events AS SELECT * FROM main.events")
        conn.execute("UPDATE events SET kind=?, result=? WHERE id=?", (kind, raw, event_id))
        dev_ledger.event(conn, "run-a", "observed:b", "worker-result", {"returncode": 0})
        if after_confirmation is None:
            dev_ledger.event(conn, "run-a", "remote-terminated:a", "remote-terminated", {})
        message = "invalid route" if after_confirmation is None else "lacks confirmed termination"
        assert message in (dev_ledger.remote_termination_block(conn, "run-a", "a") or "")
        with pytest.raises(ValueError, match=message):
            dev_ledger.settle_run(conn, args)
        assert not conn.in_transaction
        with pytest.raises(ValueError, match=message):
            dev_meter.settle_attempt(conn, "run-a", "a")
        assert not conn.in_transaction
        dev_ledger.recover_run(conn, args)
        assert json.loads(capsys.readouterr().out) == {
            "settled": ["b"],
            "awaiting_terminal_evidence": ["a"],
        }
        assert conn.execute("SELECT state FROM attempts WHERE id='a'").fetchone()[0] == "active"
        if after_confirmation is None:
            with pytest.raises(ValueError, match="requires a gh-codespace attempt"):
                dev_ledger.confirm_remote_exit(conn, args)
            assert not conn.in_transaction
            return
        dev_ledger.confirm_remote_exit(conn, args)
        capsys.readouterr()
        statements: list[str] = []
        conn.set_trace_callback(statements.append)
        assert dev_ledger.remote_termination_block(conn, "run-a", "a") is None
        assert not any("observed:" in statement for statement in statements)
        if after_confirmation == "recover":
            dev_ledger.recover_run(conn, args)
            assert json.loads(capsys.readouterr().out) == {
                "settled": ["a"],
                "awaiting_terminal_evidence": [],
            }
        elif after_confirmation == "ledger":
            dev_ledger.settle_run(conn, args)
        else:
            assert dev_meter.settle_attempt(conn, "run-a", "a") == 0
        assert not conn.in_transaction
        assert conn.execute("SELECT state FROM attempts WHERE id='a'").fetchone()[0] == "settled"


def test_legacy_route_without_environment_is_local(tmp_path: Path) -> None:
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, environment="local")
    with closing(dev_ledger.connect(db)) as conn:
        conn.execute("UPDATE events SET result='{}' WHERE id='route:a'")
        assert dev_ledger._attempt_environment(conn, "run-a", "a") == "local"


def test_local_recovery_requires_observed_result_even_with_remote_exit_event(
    tmp_path: Path,
) -> None:
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, environment="local")
    with closing(dev_ledger.connect(db)) as conn:
        dev_ledger.event(
            conn, "run-a", "remote-terminated:a", "remote-terminated", {"reason": "Exited"}
        )
    outcome = call(db, "recover", "run-a")
    assert outcome.returncode == 0, outcome.stderr
    assert json.loads(outcome.stdout) == {"settled": [], "awaiting_terminal_evidence": ["a"]}


def test_recovery_rolls_back_settlement_on_write_failure(tmp_path: Path) -> None:
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db, observed={"returncode": 0, "remote_terminated": True})
    with closing(dev_ledger.connect(db)) as conn:
        conn.execute(
            """CREATE TEMP TRIGGER refuse_settlement BEFORE INSERT ON events
               WHEN NEW.id='settle:a' BEGIN SELECT RAISE(ABORT, 'test write failure'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="test write failure"):
            dev_ledger.recover_run(conn, argparse.Namespace(run="run-a"))
        assert not conn.in_transaction
        row = conn.execute("SELECT state, settled FROM attempts").fetchone()
        assert tuple(row) == ("active", None)


def test_confirm_remote_exit_replays_exact_evidence_and_rejects_conflicts(tmp_path: Path) -> None:
    db = tmp_path / "dev.sqlite"
    seed_cloud_attempt(db)
    cli = ("confirm-remote-exit", "run-a", "a")
    evidence = ("--reason", "Exited", "--remote-exec-id", "exec-42")
    first = call(db, *cli, *evidence)
    replay = call(db, *cli, *evidence)
    assert first.returncode == replay.returncode == 0, replay.stderr
    assert json.loads(first.stdout) == json.loads(replay.stdout)
    for reason, exec_id in (("Other reason", "exec-42"), ("Exited", "exec-43")):
        conflict = call(db, *cli, "--reason", reason, "--remote-exec-id", exec_id)
        assert conflict.returncode == 2
        assert "remote exit already recorded with conflicting evidence" in conflict.stderr
    with closing(dev_ledger.connect(db)) as conn:
        conn.execute("UPDATE events SET kind='note' WHERE id='remote-terminated:a'")
    conflict = call(db, *cli, *evidence)
    assert conflict.returncode == 2
    assert "remote exit already recorded with conflicting evidence" in conflict.stderr


def test_confirm_remote_exit_validates_reason_before_starting_transaction(tmp_path: Path) -> None:
    with closing(dev_ledger.connect(tmp_path / "dev.sqlite")) as conn:
        statements: list[str] = []
        conn.set_trace_callback(statements.append)
        with pytest.raises(ValueError, match="requires a reason"):
            dev_ledger.confirm_remote_exit(
                conn, argparse.Namespace(run="run-a", id="a", reason=" ")
            )
        assert statements == []


def test_dynamic_guard_reconciles_and_drains(tmp_path):
    path = tmp_path / "ledger.sqlite"
    with closing(dev_ledger.connect(path)) as db:
        db.execute("INSERT INTO runs(id,spec,plan,cap,workers,created) VALUES('r','s','p',0,1,0)")
        claim = """INSERT INTO dynamic_claims VALUES
            ('a','r',1,NULL,'session','reviewer','CXA',1,'/tree',NULL,'pending',60,0,0)"""
        with pytest.raises(sqlite3.IntegrityError, match="invalid or conflicting"):
            db.execute(claim)
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE external_claims(account TEXT,phase TEXT)")
        db.execute("INSERT INTO external_claims VALUES('CXB','running')")
        db.commit()
    assert call(path, "enable-dynamic-guard", "--external-table", "external_claims").returncode == 0
    with closing(dev_ledger.connect(path)) as db:
        db.execute(claim)
        with pytest.raises(sqlite3.IntegrityError, match="ext_cross_dynamic"):
            db.execute("UPDATE external_claims SET account='CXA'")
        db.execute("UPDATE dynamic_claims SET phase='preflight'")
        db.execute("UPDATE dynamic_claims SET phase='running'")
        db.execute("INSERT INTO attempts VALUES('r','a',1,'active',0,NULL,'reviewer')")
        with pytest.raises(sqlite3.IntegrityError, match="authorized settlement"):
            db.execute("UPDATE attempts SET state='settled'")
        assert db.execute("SELECT state FROM attempts").fetchone()[0] == "active"
    assert json.loads(call(path, "rollback-dynamic").stdout)["drained"] is False
    with closing(dev_ledger.connect(path)) as db:
        with pytest.raises(sqlite3.IntegrityError, match="ext_cross_dynamic"):
            db.execute("INSERT INTO external_claims VALUES('CXA','running')")
        dev_ledger.event(
            db, "r", "observed:a", "worker-result", {"returncode": 1, "local_terminated": True}
        )
        dev_ledger.settle_run(db, argparse.Namespace(run="r", id="a", actual=0))
        with pytest.raises(sqlite3.IntegrityError, match="transition"):
            db.execute("UPDATE dynamic_claims SET created=1")
    assert json.loads(call(path, "rollback-dynamic").stdout)["triggers_removed"] is True


@pytest.fixture
def guarded_ledger():
    with closing(dev_ledger.connect(Path(":memory:"))) as db:
        db.execute("INSERT INTO runs(id,spec,plan,cap,workers,created) VALUES('r','s','p',0,1,0)")
        db.execute("CREATE TABLE external_claims(account TEXT, phase TEXT)")
        dev_ledger.enable_dynamic_guard(db, argparse.Namespace(external_table="external_claims"))
        yield db


def insert_builder(db, job="a", account="CXA", tree="/tree", scope='["allowed.txt"]'):
    db.execute(
        """INSERT INTO dynamic_claims VALUES
           (?,'r',1,NULL,'session','builder',?,1,?,?,'pending',60,0,0)""",
        (job, account, tree, scope),
    )


def running_builder(db):
    insert_builder(db)
    db.execute("INSERT INTO dynamic_write_leases VALUES('allowed.txt','a')")
    db.execute("UPDATE dynamic_claims SET phase='preflight' WHERE job='a'")
    db.execute("UPDATE dynamic_claims SET phase='running' WHERE job='a'")
    db.execute("INSERT INTO attempts VALUES('r','a',1,'active',0,NULL,'builder')")


def test_external_table_missing_blocks_enable_reconciliation_and_admission(guarded_ledger):
    db = guarded_ledger
    with pytest.raises(ValueError, match="table is missing"):
        dev_ledger.enable_dynamic_guard(db, argparse.Namespace(external_table="missing"))
    assert (
        db.execute("SELECT external_table FROM c0_guard_state").fetchone()[0] == "external_claims"
    )
    db.execute("DROP TABLE external_claims")
    for check in (dev_ledger._reconcile_guard, lambda db: dev_ledger._require_dynamic(db, "r")):
        with pytest.raises(ValueError, match="table is missing"):
            check(db)
    with pytest.raises(sqlite3.OperationalError, match="no such table"):
        insert_builder(db)


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        ("UPDATE dynamic_claims SET phase='closed'", "claim transition"),
        ("UPDATE dynamic_claims SET worktree='/new'", "claim transition"),
        ("DELETE FROM dynamic_claims", "live dynamic claim"),
        ("INSERT INTO dynamic_write_leases VALUES('different','a')", "dynamic write scope"),
        ("UPDATE dynamic_write_leases SET path='different'", "immutable"),
        ("DELETE FROM dynamic_write_leases", "live dynamic write lease"),
        ("INSERT OR REPLACE INTO attempts SELECT * FROM attempts", "dynamic attempt insertion"),
        ("DELETE FROM attempts", "live dynamic attempt"),
        ("UPDATE attempts SET revision=2", "authorized settlement"),
        ("UPDATE attempts SET state='settled'", "authorized settlement"),
        ("UPDATE attempts SET id='a' WHERE id='other'", "dynamic attempt key"),
        ("INSERT INTO external_claims VALUES('CXA','running')", "ext_cross_dynamic"),
        ("UPDATE external_claims SET account='CXA'", "ext_cross_dynamic"),
    ],
)
def test_live_dynamic_fences_reject_direct_sql(guarded_ledger, sql, error):
    db = guarded_ledger
    running_builder(db)
    db.execute("INSERT INTO external_claims VALUES('CXB','running')")
    db.execute("INSERT INTO attempts VALUES('r','other',1,'settled',0,0,'reviewer')")
    if sql == "UPDATE attempts SET revision=2":
        db.execute("DROP TRIGGER iq_attempt_cross_dynamic_upd")
    with pytest.raises(sqlite3.IntegrityError, match=error):
        db.execute(sql)
    assert db.execute("SELECT phase FROM dynamic_claims").fetchone()[0] == "running"
    assert db.execute("SELECT state FROM attempts WHERE id='a'").fetchone()[0] == "active"
    assert db.execute("SELECT path FROM dynamic_write_leases").fetchone()[0] == "allowed.txt"


@pytest.mark.parametrize("source", ["external", "legacy"])
def test_dynamic_cross_fences_block_both_directions(guarded_ledger, source):
    db = guarded_ledger
    if source == "external":
        db.execute("INSERT INTO external_claims VALUES('CXA','running')")
    else:
        db.execute("INSERT INTO attempts VALUES('r','legacy',1,'active',0,NULL,'reviewer')")
    with pytest.raises(sqlite3.IntegrityError, match="dynamic_cross_"):
        insert_builder(db)
    if source == "external":
        db.execute("UPDATE external_claims SET phase='closed'")
    else:
        db.execute("UPDATE attempts SET state='settled'")
    insert_builder(db)
    if source == "legacy":
        with pytest.raises(sqlite3.IntegrityError, match="attempt_cross_dynamic"):
            db.execute("INSERT INTO attempts VALUES('r','new',1,'active',0,NULL,'reviewer')")
        with pytest.raises(sqlite3.IntegrityError, match="attempt_cross_dynamic"):
            db.execute("UPDATE attempts SET state='active'")
    # Simulate a conflicting writer that entered before the reciprocal triggers were installed.
    prefix = "ext" if source == "external" else "attempt"
    db.execute(f"DROP TRIGGER iq_{prefix}_cross_dynamic_upd")
    if source == "external":
        db.execute("UPDATE external_claims SET phase='running'")
    else:
        db.execute("UPDATE attempts SET state='active'")
    dev_ledger._reconcile_guard(db)
    with pytest.raises(sqlite3.IntegrityError, match="dynamic_cross_"):
        db.execute("UPDATE dynamic_claims SET phase='preflight'")


def test_pending_dynamic_claim_fences(guarded_ledger):
    db = guarded_ledger
    with pytest.raises(sqlite3.IntegrityError, match="invalid or conflicting"):
        insert_builder(db, scope='["../outside"]')
    insert_builder(db)
    with pytest.raises(sqlite3.IntegrityError, match="invalid or conflicting"):
        insert_builder(db, job="b", tree="/tree/sub", account="CXB")
    insert_builder(db, job="b", tree="/other", account="CXB", scope='["allowed.txt/sub"]')
    db.execute("INSERT INTO dynamic_write_leases VALUES('allowed.txt','a')")
    with pytest.raises(sqlite3.IntegrityError, match="overlapping dynamic write scope"):
        db.execute("INSERT INTO dynamic_write_leases VALUES('allowed.txt/sub','b')")
    db.execute("UPDATE dynamic_claims SET phase='preflight' WHERE job='b'")
    with pytest.raises(sqlite3.IntegrityError, match="claim transition"):
        db.execute("UPDATE dynamic_claims SET phase='running' WHERE job='b'")
    dev_ledger.cancel_dynamic(db, argparse.Namespace(run="r", job="a"))
    assert db.execute("SELECT count(*) FROM dynamic_write_leases").fetchone()[0] == 0


@pytest.mark.parametrize("recovery", [False, True])
def test_dynamic_settlement_closes_claim_and_leases_atomically(guarded_ledger, recovery):
    db = guarded_ledger
    running_builder(db)
    db.execute("""INSERT INTO dispatch_policies VALUES('r','{"unmetered":true}')""")
    args = argparse.Namespace(run="r", id="a", actual=0)
    if recovery:
        dev_ledger.recover_run(db, args)
    else:
        with pytest.raises(ValueError, match="confirmed local termination"):
            dev_ledger.settle_run(db, args)
    assert db.execute("SELECT phase FROM dynamic_claims").fetchone()[0] == "running"
    assert db.execute("SELECT state FROM attempts").fetchone()[0] == "active"
    assert db.execute("SELECT count(*) FROM dynamic_write_leases").fetchone()[0] == 1
    dev_ledger.event(
        db,
        "r",
        "observed:a",
        "worker-result",
        {"returncode": 0, "local_terminated": True, "completion_authorized": True},
    )
    (dev_ledger.recover_run if recovery else dev_ledger.settle_run)(db, args)
    assert db.execute("SELECT phase FROM dynamic_claims").fetchone()[0] == "closed"
    assert db.execute("SELECT state FROM attempts").fetchone()[0] == "settled"
    assert db.execute("SELECT count(*) FROM dynamic_write_leases").fetchone()[0] == 0
    with pytest.raises(sqlite3.IntegrityError, match="authorized settlement"):
        db.execute("UPDATE attempts SET state='active'")
    receipt = dev_ledger._event_result(db, "r", "settle:a", "settle")
    assert receipt["completion_authorized"] is True
    assert receipt.get("recovered", False) is recovery


@pytest.mark.parametrize(
    "policy", ["[]", "null", '{"clients":"codex"}', '{"clients":["codex","claude"]}']
)
def test_dynamic_policy_state_preserves_legacy_policy(guarded_ledger, policy):
    db = guarded_ledger
    db.execute("INSERT INTO dispatch_policies VALUES('r',?)", (policy,))
    assert dev_ledger.dynamic_policy_state(db, "r") == "legacy"


def test_dynamic_acceptance_rechecks_candidate_scope(guarded_ledger, tmp_path, monkeypatch):
    db = guarded_ledger
    running_builder(db)
    monkeypatch.chdir(tmp_path)

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    def commit(label):
        git("add", "-A")
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            label,
        )
        return git("rev-parse", "HEAD")

    git("init", "-q")
    (tmp_path / "allowed.txt").write_text("base")
    base = commit("base")
    db.execute("UPDATE runs SET base_sha=? WHERE id='r'", (base,))
    db.execute(
        """INSERT INTO dispatch_policies VALUES('r','{"unmetered":true,"admission_mode":"dynamic_capacity"}')"""
    )
    db.execute("INSERT INTO run_dynamic_policies VALUES('r','dynamic_capacity','owner',0)")
    dev_ledger.event(
        db,
        "r",
        "observed:a",
        "worker-result",
        {"returncode": 0, "local_terminated": True, "completion_authorized": True},
    )
    dev_ledger.settle_run(db, argparse.Namespace(run="r", id="a", actual=0))
    (tmp_path / "allowed.txt").write_text("allowed")
    allowed = commit("in scope")
    (tmp_path / "outside.txt").write_text("outside")
    outside = commit("outside scope")
    args = argparse.Namespace(run="r", id="a", expected_revision=1, candidate=outside)
    with pytest.raises(ValueError, match="outside its reserved write scope"):
        dev_ledger.accept_run(db, args)
    assert db.execute("SELECT state FROM attempts").fetchone()[0] == "settled"
    args.candidate = allowed
    dev_ledger.accept_run(db, args)
    assert db.execute("SELECT state FROM attempts").fetchone()[0] == "accepted"


@pytest.mark.parametrize("change", ["committed", "staged", "unstaged", "untracked"])
def test_dynamic_builder_completion_checks_exact_reserved_paths(guarded_ledger, tmp_path, change):
    db = guarded_ledger

    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    def commit():
        git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "synthetic",
        )

    git("init", "-q")
    (tmp_path / "tracked.txt").write_text("base")
    git("add", "tracked.txt")
    commit()
    base = git("rev-parse", "HEAD")
    insert_builder(db, tree=str(tmp_path))
    db.execute("INSERT INTO dynamic_write_leases VALUES('allowed.txt','a')")
    db.execute("UPDATE dynamic_claims SET phase='preflight'")
    db.execute("UPDATE dynamic_claims SET phase='running'")
    db.execute("INSERT INTO attempts VALUES('r','a',1,'active',0,NULL,'builder')")
    (tmp_path / "allowed.txt").write_text("allowed")
    dev_ledger.check_dynamic_write_scope(db, "r", "a", tmp_path, base)
    target = "outside.txt" if change == "untracked" else "tracked.txt"
    (tmp_path / target).write_text("outside")
    if change in ("staged", "committed"):
        git("add", target)
    if change == "committed":
        commit()
    with pytest.raises(ValueError, match="outside its reserved write scope"):
        dev_ledger.check_dynamic_write_scope(db, "r", "a", tmp_path, base)
