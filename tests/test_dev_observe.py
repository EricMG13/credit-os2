from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_dev_route import (
    BUILDER_INPUT,
    ROUTE_FIXTURES,
    assert_keyed_delta,
    keyed_apply,
    route_cli,
    seed_route_sql,
)

from tests.fixtures.dev_route.snap import held_reader, snap
from tools.dev_ledger import connect as connect_ledger
from tools.dev_ledger import decision_run, start_run
from tools.dev_observe import (
    Cohort,
    ObserverContext,
    ReviewEvent,
    RoutePolicy,
    apply_completed_reviews,
    approved_route_policy,
    assess,
    assess_new_windows,
    evidence_file,
    ingest,
    open_db,
    process_trial_reviews,
    recorded_route_policy,
    trial_decision_prefix,
    worker_facts,
)
from tools.dev_route import (
    Route,
    canary_attempt_key,
    claim_canary,
    cohort_key,
    connect_registry,
    owner_route,
    resolve_route,
    select_route,
)

COHORT = Cohort(
    client="codex",
    environment="local",
    role="builder",
    task_family="parser-fixes",
    risk="low",
    policy_epoch="1",
    scoring_protocol="frozen-oracle-1",
)
OTHER = COHORT.model_copy(update={"task_family": "docs-fixes"})
INCUMBENT = {"model": "gpt-6-luna", "effort": "medium"}
CHALLENGER = {"model": "gpt-6-luna", "effort": "high"}
NOTICE_IDS = json.loads((ROUTE_FIXTURES / "expected" / "notice_ids.json").read_text())
TRIAL_PREFIX = NOTICE_IDS["trial_prefix_run1_trial1"]
PRE_CANARY_STAGES = ("baseline", "incumbent_replay", "challenger_replay")


def make_event(root: Path, *, task: str, event_id: str, **changes: object) -> ReviewEvent:
    evidence = root / f"{event_id}.txt"
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(f"immutable evidence {event_id}")
    values: dict[str, object] = {
        "event_id": event_id,
        "task_id": task,
        "attempt_id": f"attempt-{event_id}",
        "run_id": "run-1",
        "cohort": COHORT,
        "spec_revision": "spec-1",
        "brief_revision": "brief-1",
        "route_requested_model": INCUMBENT["model"],
        "route_requested_effort": INCUMBENT["effort"],
        "route_resolved_model": INCUMBENT["model"],
        "route_resolved_effort": INCUMBENT["effort"],
        "route_evidence": "worker-ledger",
        "skill_version": "skill-1",
        "reviewer": "reviewer-1",
        "verifier": "verifier-1",
        "candidate_sha": "a" * 40,
        "evidence_path": evidence.name,
        "evidence_sha256": hashlib.sha256(evidence.read_bytes()).hexdigest(),
        "event_time": datetime.now(UTC),
        "cause": "clean",
        "first_grade": "Perfect",
        "final_grade": "Perfect",
        "severity": "clear",
        "independent_confirmed": True,
        "accepted": True,
        "gates_passed": True,
        "accepted_seconds": 60,
        "queue_seconds": 5,
        "active_seconds": 30,
        "review_seconds": 10,
        "rework_seconds": 0,
        "human_wait_seconds": 0,
        "tokens": 1000,
        "cost_units": 0,
    }
    values.update(changes)
    return ReviewEvent.model_validate(values)


def approved_policy(db_path: Path, *, cap: int = 0) -> RoutePolicy:
    dispatch_policy = json.dumps(
        {
            "client": "codex",
            "routes": [INCUMBENT, CHALLENGER],
            "max_attempt_seconds": 100,
            "unmetered": True,
        }
    )
    with connect_ledger(db_path) as ledger:
        start_run(
            ledger,
            SimpleNamespace(
                run="run-1",
                spec="spec-sha",
                plan="plan-sha",
                cap=cap,
                workers=2,
                deadline=int(time.time()) + 3600,
                policy=dispatch_policy,
            ),
        )
        decision_run(
            ledger,
            SimpleNamespace(
                run="run-1",
                id="D-APPROVE-ROUTE",
                expected_revision=1,
                payload=json.dumps(
                    {
                        "action": "approve-route-policy",
                        "cohort": COHORT.model_dump(mode="json"),
                        "incumbent": INCUMBENT,
                        "challenger": CHALLENGER,
                    }
                ),
            ),
        )
    return RoutePolicy(
        run_id="run-1",
        approval_decision_id="D-APPROVE-ROUTE",
        cohort=COHORT,
        incumbent=Route(**INCUMBENT),
        challenger=Route(**CHALLENGER),
    )


def seed_worker_ledger(
    db_path: Path,
    event: ReviewEvent,
    *,
    merged: bool = False,
    decision_id: str = "D-ROUTE-TEST",
) -> None:
    with connect_ledger(db_path) as ledger:
        route = json.dumps(
            {
                "decision_id": decision_id,
                "model": event.route_resolved_model,
                "effort": event.route_resolved_effort,
                "client": event.cohort.client,
                "cohort_key": cohort_key(event.cohort),
                "task": event.task_id,
            }
        )
        observation = json.dumps(
            {
                "returncode": 0,
                "cohort_key": cohort_key(event.cohort),
                "task": event.task_id,
                "requested_model": event.route_requested_model,
                "observed_model": event.route_resolved_model,
                "requested_effort": event.route_requested_effort,
                "observed_effort": event.route_resolved_effort,
                "elapsed_seconds": event.accepted_seconds,
            }
        )
        started = int(time.time()) - 60
        accepted = started + (event.accepted_seconds or 60)
        for suffix, kind, payload, timestamp in (
            ("launch", "launch", "{}", started),
            ("route", "route-resolved", route, started),
            ("observed", "worker-result", observation, accepted),
            ("accept", "accept", json.dumps({"candidate_sha": event.candidate_sha}), accepted),
        ):
            ledger.execute(
                "INSERT INTO events VALUES(?,?,?,?,?)",
                (event.run_id, f"{suffix}:{event.attempt_id}", kind, payload, timestamp),
            )
        ledger.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled) VALUES(?,?,?,?,?,?)",
            (event.run_id, event.attempt_id, 1, "accepted", 0, 0),
        )
        if merged:
            ledger.execute(
                "INSERT INTO events VALUES(?,?,?,?,?)",
                (
                    event.run_id,
                    f"merged:{event.attempt_id}",
                    "merged",
                    json.dumps(
                        {
                            "candidate_sha": event.candidate_sha,
                            "merged_sha": event.merged_sha,
                        }
                    ),
                    accepted + 1,
                ),
            )


def add_trial(
    db,
    root: Path,
    db_path: Path,
    stages: tuple[str, ...] = (*PRE_CANARY_STAGES, "canary"),
) -> list[ReviewEvent]:
    events = trial_events(root, stages, "trial-1", CHALLENGER)
    for item in events:
        ingest(db, item, evidence_file(root, item))
        if item.trial_stage == "canary":
            seed_worker_ledger(db_path, item, decision_id=TRIAL_PREFIX + "-canary")
    return events


def trial_events(
    root: Path, stages: tuple[str, ...], trial_id: str, challenger: dict[str, str]
) -> list[ReviewEvent]:
    stage_counts = {
        "baseline": (10, INCUMBENT, 4),
        "incumbent_replay": (6, INCUMBENT, 4),
        "challenger_replay": (6, challenger, 1),
        "canary": (5, challenger, 0),
    }
    events: list[ReviewEvent] = []
    for stage, (count, route, defects) in stage_counts.items():
        if stage not in stages:
            continue
        for index in range(count):
            task = (
                f"baseline-{index}"
                if stage == "baseline"
                else f"canary-task-{index}"
                if stage == "canary"
                else f"replay-{index}"
            )
            serious = index < defects
            item = make_event(
                root,
                task=task,
                event_id=f"{stage}-{index}",
                route_requested_model=route["model"],
                route_requested_effort=route["effort"],
                route_resolved_model=route["model"],
                route_resolved_effort=route["effort"],
                trial_id=trial_id,
                trial_stage=stage,
                fixture=f"fixture-{task}",
                attempt_id=f"attempt-{stage}-{index}",
                route_evidence="worker-ledger" if stage == "canary" else "retained-trial",
                cause="implementation" if serious else "clean",
                first_grade="Bad" if serious else "Perfect",
                final_grade="Bad" if serious else "Perfect",
                severity="M" if serious else "clear",
                cost_units=0,
            )
            events.append(item)
    return events


def test_record_is_idempotent_and_conflict_or_changed_source_fails(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db = open_db(tmp_path / "dev.sqlite")
    item = make_event(root, task="task-1", event_id="event-1")
    source = evidence_file(root, item)
    assert ingest(db, item, source) == "recorded"
    assert ingest(db, item, source) == "duplicate"
    changed = item.model_copy(update={"accepted_seconds": 61})
    with pytest.raises(ValueError, match="different contents"):
        ingest(db, changed, source)
    source.write_text("tampered")
    with pytest.raises(ValueError, match="does not match"):
        evidence_file(root, item)


def test_sparse_unresolved_and_mixed_observations_hold_routing(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db_path = tmp_path / "dev.sqlite"
    db = open_db(db_path)
    approved_policy(db_path)
    for index in range(10):
        item = make_event(
            root,
            task=f"task-{index}",
            event_id=f"event-{index}",
            route_resolved_model=None if index == 0 else INCUMBENT["model"],
            route_resolved_effort=None if index == 0 else INCUMBENT["effort"],
            cause="mixed" if index == 1 else ("implementation" if index < 5 else "clean"),
            first_grade="Bad" if index < 5 else "Perfect",
            final_grade="Bad" if index < 5 else "Perfect",
            severity="M" if index < 5 else "clear",
            independent_confirmed=index not in {0, 1},
            route_evidence="unverified" if index == 0 else "worker-ledger",
        )
        ingest(db, item, evidence_file(root, item))
        if index != 0:
            seed_worker_ledger(db_path, item)
    report = assess(db, COHORT, root)
    assert report["eligible_first_reviews"] == 8
    assert report["ungraded_or_unresolved"] == 2
    assert report["causes"]["mixed"] == 1
    assert report["implementation_HM"] == 3
    assert report["recommendation"] == "hold-incomplete-evidence"
    assert report["applies_route"] is False


def test_brief_failures_are_not_attributed_to_model(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db_path = tmp_path / "dev.sqlite"
    db = open_db(db_path)
    approved_policy(db_path)
    for index in range(10):
        cause = "brief" if index < 4 else "clean"
        item = make_event(
            root,
            task=f"task-{index}",
            event_id=f"event-{index}",
            cause=cause,
            first_grade="Bad" if index < 4 else "Perfect",
            final_grade="Bad" if index < 4 else "Perfect",
            severity="M" if index < 4 else "clear",
        )
        ingest(db, item, evidence_file(root, item))
        seed_worker_ledger(db_path, item)
    report = assess(db, COHORT, root)
    assert report["causes"]["brief"] == 4
    assert report["implementation_HM"] == 0
    assert report["recommendation"] == "retain-incumbent"


def test_approved_trial_starts_canary_promotes_and_owner_can_reverse(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db_path = tmp_path / "dev.sqlite"
    db = open_db(db_path)
    policy = approved_policy(db_path)
    registry = db_path
    add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))

    notices = apply_completed_reviews(db, registry, root, policy)
    assert len(notices) == 1
    assert "Five low-risk tasks" in notices[0]
    assert apply_completed_reviews(db, registry, root, policy) == []
    active = resolve_route(registry, COHORT)
    assert active["route"] == INCUMBENT
    assert active["canary_route"] == CHALLENGER

    with connect_registry(registry) as route_db:
        for index in range(5):
            route_db.execute("BEGIN IMMEDIATE")
            claim_canary(
                route_db,
                COHORT,
                canary_attempt_key("run-1", f"attempt-canary-{index}"),
            )
            route_db.commit()
    add_trial(db, root, db_path, stages=("canary",))
    outstanding = make_event(root, task="unreviewed", event_id="missing-start")
    seed_worker_ledger(db_path, outstanding)
    retained = make_event(
        root,
        task=outstanding.task_id,
        attempt_id=outstanding.attempt_id,
        event_id="retained-start",
        trial_id="historical-replay",
        trial_stage="incumbent_replay",
        fixture="older",
        route_evidence="retained-trial",
    )
    ingest(db, retained, evidence_file(root, retained))
    held = apply_completed_reviews(db, registry, root, policy)
    assert any("missing start outcome" in notice for notice in held)
    assert resolve_route(registry, COHORT)["route"] == INCUMBENT
    ingest(db, outstanding, evidence_file(root, outstanding))
    notices = apply_completed_reviews(db, registry, root, policy)
    assert len(notices) == 1
    assert "passed the verified canary" in notices[0]
    assert resolve_route(registry, COHORT)["route"] == CHALLENGER
    assert apply_completed_reviews(db, registry, root, policy) == []
    with connect_registry(registry) as route_db:
        assert select_route(route_db, COHORT, Route(**INCUMBENT)) == Route(**CHALLENGER)

    owner_route(
        registry,
        _write_json(tmp_path / "cohort.json", COHORT.model_dump(mode="json")),
        _write_json(tmp_path / "route.json", INCUMBENT),
        "D-OWNER-1",
        "Restore after comparing the next cycle",
    )
    assert resolve_route(registry, COHORT)["route"] == INCUMBENT
    with connect_registry(registry) as route_db:
        assert select_route(route_db, COHORT, Route(**CHALLENGER)) == Route(**INCUMBENT)
    with pytest.raises(ValueError, match="no qualified route"):
        resolve_route(registry, OTHER)


def test_owner_decision_is_required_and_zero_cost_trial_is_allowed(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db_path = tmp_path / "dev.sqlite"
    db = open_db(db_path)
    add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))
    registry = db_path
    policy = RoutePolicy(
        run_id="run-1",
        approval_decision_id="missing",
        cohort=COHORT,
        incumbent=Route(**INCUMBENT),
        challenger=Route(**CHALLENGER),
    )
    with connect_ledger(db_path):
        pass
    with pytest.raises(Exception, match="no active approved coordinator run"):
        apply_completed_reviews(db, registry, root, policy)
    approved = approved_policy(db_path, cap=0)
    notices = apply_completed_reviews(db, registry, root, approved)
    assert len(notices) == 1
    assert resolve_route(registry, COHORT)["canary_route"] == CHALLENGER


def test_only_verified_high_escape_reverses_promoted_route(tmp_path: Path) -> None:
    root = tmp_path / "evidence"
    db_path = tmp_path / "dev.sqlite"
    db = open_db(db_path)
    policy = approved_policy(db_path)
    registry = db_path
    add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))
    apply_completed_reviews(db, registry, root, policy)
    with connect_registry(registry) as route_db:
        for index in range(5):
            route_db.execute("BEGIN IMMEDIATE")
            claim_canary(
                route_db,
                COHORT,
                canary_attempt_key("run-1", f"attempt-canary-{index}"),
            )
            route_db.commit()
    add_trial(db, root, db_path, stages=("canary",))
    apply_completed_reviews(db, registry, root, policy)
    assert resolve_route(registry, COHORT)["route"] == CHALLENGER

    def record_escape(event_id: str, *, seed_ledger: bool) -> tuple[ReviewEvent, Path]:
        event = make_event(
            root,
            task=f"task-{event_id}",
            event_id=event_id,
            route_requested_model=CHALLENGER["model"],
            route_requested_effort=CHALLENGER["effort"],
            route_resolved_model=CHALLENGER["model"],
            route_resolved_effort=CHALLENGER["effort"],
            route_evidence="worker-ledger",
            cause="implementation",
            first_grade="Bad",
            final_grade="Bad",
            severity="H",
            linked_high_escape=True,
            merged_sha="b" * 40,
        )
        source = evidence_file(root, event)
        if seed_ledger:
            seed_worker_ledger(db_path, event, merged=True, decision_id=TRIAL_PREFIX + "-promote")
        ingest(db, event, source)
        return event, source

    record_escape("unverified-high", seed_ledger=False)
    with held_reader(registry):
        before = snap(registry)
        apply_completed_reviews(db, registry, root, policy)
        assert resolve_route(registry, COHORT)["route"] == CHALLENGER
        assert snap(registry) == before
        assert not any(
            ident.startswith(NOTICE_IDS["redlist_unverified_high_absent_prefix"])
            for ident in notice_ids(registry)
        )

    _, changed_source = record_escape("tampered-high", seed_ledger=True)
    changed_source.write_text("changed after ingestion")
    with held_reader(registry):
        before = snap(registry)
        apply_completed_reviews(db, registry, root, policy)
        assert resolve_route(registry, COHORT)["route"] == CHALLENGER
        assert snap(registry) == before
        assert not any(
            ident.startswith(NOTICE_IDS["redlist_tampered_high_absent_prefix"])
            for ident in notice_ids(registry)
        )

    record_escape("confirmed-high", seed_ledger=True)
    before = snap(registry)
    notices = apply_completed_reviews(db, registry, root, policy)
    assert any("verified High escaped" in message for message in notices)
    assert resolve_route(registry, COHORT)["route"] == INCUMBENT
    ident = NOTICE_IDS["redlist_confirmed_high"]
    assert ident in notice_ids(registry)
    added = added_events(before, snap(registry))
    assert [(row[0], row[2]) for row in added] == [(ident, "rollback")]


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value))
    return path


@pytest.mark.parametrize(
    "changes", [{"task_id": "different"}, {"cohort": OTHER}, {"candidate_sha": "c" * 40}]
)
def test_worker_receipts_bind_each_identity(tmp_path: Path, changes: dict[str, object]) -> None:
    event = make_event(tmp_path, task="original", event_id="receipt")
    db_path = tmp_path / "dev.sqlite"
    approved_policy(db_path)
    seed_worker_ledger(db_path, event)
    with open_db(db_path) as db:
        assert worker_facts(db, event)[0]
        assert not worker_facts(db, event.model_copy(update=changes))[0]
        db.execute(
            "UPDATE events SET result=json_remove(result,'$.task') WHERE kind='worker-result'"
        )
        assert not worker_facts(db, event)[0]


def test_superseding_specific_approval_excludes_its_policy(tmp_path: Path) -> None:
    db_path = tmp_path / "dev.sqlite"
    policy = approved_policy(db_path)
    with connect_ledger(db_path) as db:
        decision_run(
            db,
            SimpleNamespace(
                run="run-1",
                id="D-NOTE",
                command="note",
                expected_revision=2,
                payload=json.dumps({"summary": "unrelated progress"}),
            ),
        )
        db.execute(
            "INSERT INTO decisions VALUES(?,?,?,?)",
            (
                policy.run_id,
                "P-LEGACY",
                1,
                json.dumps({"kind": "progress", "supersedes": policy.approval_decision_id}),
            ),
        )
        assert approved_route_policy(db, policy).incumbent == policy.incumbent
        decision_run(
            db,
            SimpleNamespace(
                run="run-1",
                id="D-STOP",
                expected_revision=2,
                payload=json.dumps({"supersedes": policy.approval_decision_id}),
            ),
        )
        with pytest.raises(ValueError, match="superseded"):
            approved_route_policy(db, policy)


def test_window_membership_survives_removed_evidence_and_duplicates(tmp_path: Path) -> None:
    db_path = tmp_path / "dev.sqlite"
    approved_policy(db_path)
    with open_db(db_path) as db:
        for i in range(20):
            item = make_event(tmp_path, task=f"task-{i}", event_id=f"event-{i}")
            ingest(db, item, evidence_file(tmp_path, item))
            seed_worker_ledger(db_path, item)
        (tmp_path / "event-0.txt").unlink()
        duplicate = make_event(tmp_path, task="task-0", event_id="second")
        ingest(db, duplicate, evidence_file(tmp_path, duplicate))
        first = assess(db, COHORT, tmp_path, 1)
        second = assess(db, COHORT, tmp_path, 2)
        assert first["event_ids"] == [f"event-{i}" for i in range(10)]
        assert first["invalid_provenance"] == 1
        assert second["event_ids"] == [f"event-{i}" for i in range(10, 20)]
        assert second["recommendation"] == "retain-incumbent"
        assess_new_windows(db, tmp_path)
        assert (
            db.execute(
                "SELECT count(*) FROM dev_route_notification_runs WHERE run_id='run-1'"
            ).fetchone()[0]
            == 2
        )


@pytest.mark.parametrize("live", [False, True])
def test_overrun_holds_incumbent_or_stops_active_canary(tmp_path: Path, live: bool) -> None:
    db_path = tmp_path / "dev.sqlite"
    root = tmp_path / "evidence"
    with open_db(db_path) as db:
        policy = approved_policy(db_path)
        add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))
        db.execute(
            "UPDATE dev_observations SET payload=json_set(payload,'$.cost_units',9) "
            "WHERE event_id='baseline-0'"
        )
        if live:
            assert "Five low-risk tasks" in apply_completed_reviews(db, db_path, root, policy)[0]
        db.execute(
            "UPDATE dev_observations SET payload=json_set(payload,'$.cost_units',1) "
            "WHERE event_id='challenger_replay-0'"
        )
        notice = apply_completed_reviews(db, db_path, root, policy)
        if live:
            assert "restored the incumbent" in notice[0]
            assert resolve_route(db_path, COHORT)["canary_route"] is None
        else:
            assert "failed trial" in notice[0]
        with held_reader(db_path):
            before = snap(db_path)
            assert apply_completed_reviews(db, db_path, root, policy) == []
            assert snap(db_path) == before


@pytest.mark.parametrize(
    "escaped,previous,suffix",
    [
        (CHALLENGER, None, ""),
        (INCUMBENT, None, "-stale"),
        (INCUMBENT, {"model": "gpt-6-luna", "effort": "low"}, "-owner"),
    ],
)
def test_verified_high_escape_stops_live_canary(
    tmp_path: Path, escaped: dict[str, str], previous: dict[str, str] | None, suffix: str
) -> None:
    db_path = tmp_path / "dev.sqlite"
    root = tmp_path / "evidence"
    with open_db(db_path) as db:
        policy = approved_policy(db_path)
        if previous:
            cohort_path = _write_json(tmp_path / "cohort.json", COHORT.model_dump(mode="json"))
            owner_route(
                db_path,
                cohort_path,
                _write_json(tmp_path / "previous.json", previous),
                "D-PREVIOUS",
                "previous route",
            )
            owner_route(
                db_path,
                cohort_path,
                _write_json(tmp_path / "incumbent.json", INCUMBENT),
                "D-INCUMBENT",
                "current incumbent",
            )
        add_trial(db, root, db_path, stages=("baseline", "incumbent_replay", "challenger_replay"))
        apply_completed_reviews(db, db_path, root, policy)
        event = make_event(
            root,
            task="canary",
            event_id="escaped",
            route_requested_effort=escaped["effort"],
            route_resolved_effort=escaped["effort"],
            cause="implementation",
            first_grade="Bad",
            final_grade="Bad",
            severity="H",
            linked_high_escape=True,
            merged_sha="b" * 40,
        )
        if not suffix:
            claim_slots(db_path, 1, attempt="attempt-escaped")
            decision_id = TRIAL_PREFIX + "-canary"
        elif previous:
            decision_id = "D-INCUMBENT"
        else:
            decision_id = "baseline:" + NOTICE_IDS["cohort_key_builder"]
        seed_worker_ledger(db_path, event, merged=True, decision_id=decision_id)
        ingest(db, event, evidence_file(root, event))
        earlier_notices = notice_ids(db_path)
        ident = NOTICE_IDS["redlist_escaped"] + suffix
        with held_reader(db_path):
            before = snap(db_path)
            notices = apply_completed_reviews(db, db_path, root, policy)
            assert "verified High escaped" in notices[0]
            current = resolve_route(db_path, COHORT)
            assert current["route"] == INCUMBENT
            after = snap(db_path)
            if suffix:
                assert current["canary_route"] == CHALLENGER
                assert current["canary_remaining"] == 5
                assert after == before
            else:
                assert current["canary_route"] is None
                added = added_events(before, after)
                assert [(row[0], row[2], json.loads(row[3])) for row in added] == [
                    (ident, "rollback", INCUMBENT)
                ]
            assert notice_ids(db_path) == earlier_notices | {ident}
            assert apply_completed_reviews(db, db_path, root, policy) == []
            assert snap(db_path) == after


def test_multi_client_approved_route_policy_isolates_routes_by_client(tmp_path: Path) -> None:
    db_path = tmp_path / "dev.sqlite"
    luna_medium = {"model": "gpt-6-luna", "effort": "medium"}
    sol_high = {"model": "gpt-6.2-sol", "effort": "high"}
    gemini_route = {"model": "gemini-4-neon", "effort": "high"}
    dispatch_policy = json.dumps(
        {
            "client": "gemini",
            "clients": ["gemini", "codex"],
            "routes": [
                {"client": "gemini", **gemini_route},
                {"client": "codex", **luna_medium},
                {"client": "codex", **sol_high},
            ],
            "max_attempt_seconds": 100,
            "unmetered": True,
        }
    )
    with connect_ledger(db_path) as ledger:
        start_run(
            ledger,
            SimpleNamespace(
                run="run-1",
                spec="spec-sha",
                plan="plan-sha",
                cap=0,
                workers=2,
                deadline=int(time.time()) + 3600,
                policy=dispatch_policy,
            ),
        )
        for idx, (cohort_client, inc, chal) in enumerate(
            [
                ("codex", luna_medium, sol_high),
                ("codex", luna_medium, gemini_route),
                ("claude", luna_medium, sol_high),
            ],
            1,
        ):
            cohort = COHORT.model_copy(update={"client": cohort_client})
            decision_id = f"D-APPROVE-{idx}"
            decision_run(
                ledger,
                SimpleNamespace(
                    run="run-1",
                    id=decision_id,
                    expected_revision=idx,
                    payload=json.dumps(
                        {
                            "action": "approve-route-policy",
                            "cohort": cohort.model_dump(mode="json"),
                            "incumbent": inc,
                            "challenger": chal,
                        }
                    ),
                ),
            )
        valid_policy = RoutePolicy(
            run_id="run-1",
            approval_decision_id="D-APPROVE-1",
            cohort=COHORT,
            incumbent=Route(**luna_medium),
            challenger=Route(**sol_high),
        )
        assert approved_route_policy(ledger, valid_policy).challenger == Route(**sol_high)
        cross_client = RoutePolicy(
            run_id="run-1",
            approval_decision_id="D-APPROVE-2",
            cohort=COHORT,
            incumbent=Route(**luna_medium),
            challenger=Route(**gemini_route),
        )
        with pytest.raises(ValueError, match="outside the approved model and effort allowlist"):
            approved_route_policy(ledger, cross_client)
        unapproved_client = RoutePolicy(
            run_id="run-1",
            approval_decision_id="D-APPROVE-3",
            cohort=COHORT.model_copy(update={"client": "claude"}),
            incumbent=Route(**luna_medium),
            challenger=Route(**sol_high),
        )
        with pytest.raises(ValueError, match="outside the approved subscription run"):
            approved_route_policy(ledger, unapproved_client)

        for bad_raw in (
            (
                '{"client": "gemini", "client": "codex", "routes": [{"model": "gpt-6-luna", '
                '"effort": "medium"}, {"model": "gpt-6.2-sol", "effort": "high"}], '
                '"max_attempt_seconds": 100, "unmetered": true}'
            ),
            "{malformed",
        ):
            ledger.execute("UPDATE dispatch_policies SET policy=? WHERE run='run-1'", (bad_raw,))
            with pytest.raises(ValueError, match="outside the approved subscription run"):
                approved_route_policy(ledger, valid_policy)


LUNA_SOL = "luna_sol"
SOL_HIGH = json.loads((ROUTE_FIXTURES / "inputs" / "route_sol_high.json").read_text())


def observer_fixture(tmp_path, registry_seed, *ledger_seeds, policy=LUNA_SOL):
    db = tmp_path / "observer.sqlite"
    connect_ledger(db).close()
    open_db(db).close()
    connect_registry(db).close()
    seed_route_sql(db, f"ledger_policy_{policy}", registry_seed, *ledger_seeds)
    shutil.copytree(ROUTE_FIXTURES / "evidence", tmp_path / "evidence")
    return db


def observer_args(db, command, *args, policy=LUNA_SOL):
    script = ROUTE_FIXTURES.parents[2] / "tools" / "dev_observe.py"
    result = [
        str(script),
        "--db",
        str(db),
        command,
        *map(str, args),
        "--evidence-root",
        str(db.parent / "evidence"),
    ]
    if policy:
        result.extend(
            [
                "--registry",
                str(db),
                "--route-policy",
                str(ROUTE_FIXTURES / "inputs" / f"route_policy_{policy}.json"),
            ]
        )
    return result


def cli(args):
    return subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def record_keyed(db, events, policy=LUNA_SOL):
    path = ROUTE_FIXTURES / "events" / f"{events}.jsonl"
    result = cli(observer_args(db, "record", path, policy=policy))
    assert result.returncode == 0, result
    return result


def notice_ids(db):
    with closing(open_db(db)) as reader:
        rows = reader.execute("SELECT decision_id FROM dev_route_notifications")
        return {row[0] for row in rows}


def added_events(before, after):
    return set(after["route_events"]) - set(before["route_events"])


@pytest.mark.parametrize("operation", ["start", "promote", "rollback"])
def test_k37_retired_policy_keeps_registry_and_historical_observation(tmp_path, operation):
    db = observer_fixture(tmp_path, f"k37_{operation}", "k37_ledger", policy="luna_astra62")
    record_keyed(db, "k37_observation", policy=None)
    status = ROUTE_FIXTURES.parents[2] / "tools" / "dev_ledger.py"
    status_args = [str(status), "--db", str(db), "status", "run-1"]
    prior_status = cli(status_args)
    assert prior_status.returncode == 0, prior_status
    observation_sql = "SELECT * FROM dev_observations WHERE event_id='obs-k37'"
    with closing(open_db(db)) as reader, held_reader(db):
        observation = reader.execute(observation_sql).fetchone()
        assert observation is not None
        before = snap(db)
        if operation == "rollback":
            result = route_cli(
                db,
                "rollback",
                "--cohort",
                BUILDER_INPUT,
                "--decision-id",
                "K37-RB",
                "--reason",
                "retired policy",
            )
        else:
            result = keyed_apply(tmp_path / "trial", db, f"k37_{operation}", f"K37-{operation}")
        assert result.returncode == 2, result
        assert snap(db) == before
        later_status = cli(status_args)
        assert later_status.returncode == 0, later_status
        assert later_status.stdout == prior_status.stdout
        assert reader.execute(observation_sql).fetchone() == observation


def test_trial_decision_prefix_preserves_plain_ids_and_disambiguates_colons():
    assert trial_decision_prefix("run-1", "trial-1") == TRIAL_PREFIX
    assert trial_decision_prefix("run-1:task", "t") != trial_decision_prefix("run-1", "task:t")


def test_approved_route_policy_refuses_astra_builder(tmp_path):
    db = observer_fixture(tmp_path, "k319_registry")
    policy_path = ROUTE_FIXTURES / "inputs" / "route_policy_luna_sol.json"
    policy = RoutePolicy.model_validate_json(policy_path.read_bytes())
    astra = {"model": "gpt-6.3-astra", "effort": "high"}
    policy = policy.model_copy(update={"challenger": Route(**astra)})
    with closing(connect_ledger(db)) as connection, connection:
        connection.execute(
            "UPDATE dispatch_policies SET policy=json_set(policy,'$.routes[1]',json(?))",
            (json.dumps(astra),),
        )
        connection.execute(
            "UPDATE decisions SET payload=json_set(payload,'$.challenger',json(?))",
            (json.dumps(astra),),
        )
        assert recorded_route_policy(connection, policy)[0].challenger == Route(**astra)
        with pytest.raises(ValueError, match="not an admissible writer route"):
            approved_route_policy(connection, policy)


@pytest.mark.parametrize("case,policy", [("a", LUNA_SOL), ("c", "astra62_sol")])
def test_k311_owner_and_retired_rollback_produce_one_notice(tmp_path, case, policy):
    db = observer_fixture(tmp_path, f"k311_{case}_registry", f"k311_{case}_ledger", policy=policy)
    expected = {NOTICE_IDS[f"K3.11{case}"]}
    with held_reader(db):
        before = snap(db)
        for _ in range(2):
            record_keyed(db, f"k311_{case}", policy)
            assert snap(db) == before
            assert notice_ids(db) == expected


def test_k311_current_promotion_is_rolled_back(tmp_path):
    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    before = snap(db)
    record_keyed(db, "k311_b")
    assert_keyed_delta(before, snap(db), "k311_b_rollback")
    assert notice_ids(db) == {NOTICE_IDS["K3.11b"]}
    assert resolve_route(db, COHORT)["route"] == INCUMBENT


def test_backdated_owner_override_is_current(tmp_path):
    db = observer_fixture(tmp_path, "k311_b_registry")
    owner_route(
        db, BUILDER_INPUT, ROUTE_FIXTURES / "inputs" / "route_luna_medium.json", "OWNER", "r"
    )
    with closing(open_db(db)) as connection:
        connection.execute("UPDATE route_events SET created=1700000000 WHERE decision_id='OWNER'")
    resolved = resolve_route(db, COHORT)
    assert resolved["decision_id"] == "OWNER"
    assert resolved["route"] == INCUMBENT


def test_escape_from_promotion_is_stale_after_backdated_override(tmp_path):
    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    owner_route(
        db, BUILDER_INPUT, ROUTE_FIXTURES / "inputs" / "route_luna_medium.json", "OWNER", "r"
    )
    with closing(open_db(db)) as connection:
        connection.execute("UPDATE route_events SET created=1700000000 WHERE decision_id='OWNER'")
    before = snap(db)
    record_keyed(db, "k311_b")
    assert notice_ids(db) == {NOTICE_IDS["K3.11b"] + "-stale"}
    assert snap(db) == before
    assert resolve_route(db, COHORT)["route"] == INCUMBENT


def test_k311_reselection_binds_each_escape_to_its_own_decision(tmp_path):
    db = observer_fixture(tmp_path, "k311_d_registry", "k311_d1_ledger")
    owner_notice = NOTICE_IDS["K3.11d_A1"]
    with held_reader(db):
        before = snap(db)
        for _ in range(2):
            record_keyed(db, "k311_d1")
            assert snap(db) == before
            assert notice_ids(db) == {owner_notice}
            assert resolve_route(db, COHORT)["decision_id"] == "K311D-P1"
    seed_route_sql(db, "k311_d2_ledger")
    record_keyed(db, "k311_d2")
    assert_keyed_delta(before, snap(db), "k311_d2_rollback")
    assert notice_ids(db) == {owner_notice, NOTICE_IDS["K3.11d_A2"]}


def test_k311_unbound_escape_still_requires_complete_merge_evidence(tmp_path):
    db = observer_fixture(tmp_path, "k311_e_registry", "k311_e_ledger")
    record_keyed(db, "k311_e", policy=None)
    (tmp_path / "evidence" / "esc-e-altered.txt").write_text("altered after ingestion")
    with held_reader(db):
        before = snap(db)
        for _ in range(2):
            record_keyed(db, "empty")
            assert snap(db) == before
            ids = notice_ids(db)
            assert ids == {NOTICE_IDS["K3.11e"]}
            assert not any(
                ident.startswith(tuple(NOTICE_IDS["K3.11e_controls_absent_prefixes"]))
                for ident in ids
            )


@pytest.mark.parametrize("decision", [None, "ABSENT-DECISION"], ids=["missing-id", "absent-row"])
def test_k311_unbound_route_event_is_reported_once(tmp_path, decision):
    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    with closing(open_db(db)) as connection:
        row = connection.execute("SELECT result FROM events WHERE id='route:att-b'").fetchone()
        payload = json.loads(row["result"])
        if decision is None:
            del payload["decision_id"]
        else:
            payload["decision_id"] = decision
        connection.execute(
            "UPDATE events SET result=? WHERE id='route:att-b'", (json.dumps(payload),)
        )
    with held_reader(db):
        before = snap(db)
        for _ in range(2):
            record_keyed(db, "k311_b")
            assert notice_ids(db) == {NOTICE_IDS["K3.11b"] + "-unbound"}
            assert snap(db) == before


def test_unbound_escape_stays_reported_once_after_route_event_gains_decision(tmp_path):
    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    with closing(open_db(db)) as connection:
        connection.execute(
            "UPDATE events SET result=json_remove(result,'$.decision_id') WHERE id='route:att-b'"
        )
        before = snap(db)
        first = record_keyed(db, "k311_b")
        notice = NOTICE_IDS["K3.11b"] + "-unbound"
        assert len(json.loads(first.stdout)["decisions"]) == 1
        assert notice_ids(db) == {notice}
        assert snap(db) == before
        connection.execute(
            "UPDATE events SET result=json_set(result,'$.decision_id','K311B-P1') "
            "WHERE id='route:att-b'"
        )
        second = record_keyed(db, "k311_b")
        assert json.loads(second.stdout)["decisions"] == []
        assert notice_ids(db) == {notice}
        assert snap(db) == before


def test_k311_owner_switch_before_escape_lock_is_reported_stale(tmp_path, monkeypatch):
    from tools import dev_observe

    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    event_path = ROUTE_FIXTURES / "events" / "empty.jsonl"
    record_keyed(db, "k311_b", policy=None)
    owner_snapshot = None

    def switch_owner():
        nonlocal owner_snapshot
        owner_route(
            db,
            BUILDER_INPUT,
            ROUTE_FIXTURES / "inputs" / "route_luna_medium.json",
            "OWNER-INTERLEAVED",
            "interleaved owner selection",
        )
        owner_snapshot = snap(db)

    original_disposition = dev_observe.escape_disposition

    def interleaved_disposition(connection, cohort, decision_id):
        disposition = original_disposition(connection, cohort, decision_id)
        if not connection.in_transaction:
            switch_owner()
        return disposition

    monkeypatch.setattr(dev_observe, "escape_disposition", interleaved_disposition)
    monkeypatch.setattr(sys, "argv", observer_args(db, "record", event_path))
    with held_reader(db), closing(open_db(db)) as connection:
        # With the fixed transaction the owner can win just before BEGIN. With the old
        # separate rollback connection the hook above instead switches after classification.
        def before_begin(statement):
            if statement == "BEGIN IMMEDIATE" and owner_snapshot is None:
                switch_owner()

        connection.set_trace_callback(before_begin)
        monkeypatch.setattr(dev_observe, "open_db", lambda path: connection)
        assert dev_observe.main() == 0
        assert owner_snapshot is not None
        assert snap(db) == owner_snapshot
    assert resolve_route(db, COHORT)["decision_id"] == "OWNER-INTERLEAVED"
    assert notice_ids(db) == {NOTICE_IDS["K3.11b"] + "-stale"}


def test_k311_competing_escape_recordings_store_one_rollback_and_notice(tmp_path, monkeypatch):
    from tools import dev_observe

    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    event_path = ROUTE_FIXTURES / "events" / "k311_b.jsonl"
    record_keyed(db, "k311_b", policy=None)
    original_disposition = dev_observe.escape_disposition
    blocked = False

    def interleaved_disposition(connection, cohort, decision_id):
        nonlocal blocked
        with closing(sqlite3.connect(db, isolation_level=None, timeout=0)) as contender:
            try:
                contender.execute("BEGIN IMMEDIATE")
            except sqlite3.OperationalError as error:
                assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY
                blocked = True
            else:
                contender.rollback()
                record_keyed(db, "k311_b")
        return original_disposition(connection, cohort, decision_id)

    monkeypatch.setattr(dev_observe, "escape_disposition", interleaved_disposition)
    monkeypatch.setattr(sys, "argv", observer_args(db, "record", event_path))
    with held_reader(db):
        before = snap(db)
        assert dev_observe.main() == 0
        assert_keyed_delta(before, snap(db), "k311_b_rollback")
        assert notice_ids(db) == {NOTICE_IDS["K3.11b"]}
        assert blocked
        after = snap(db)
        record_keyed(db, "k311_b")
        assert snap(db) == after
        assert notice_ids(db) == {NOTICE_IDS["K3.11b"]}


def test_k311_concurrent_first_records_converge(tmp_path):
    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    with held_reader(db), ThreadPoolExecutor(max_workers=2) as executor:
        before = snap(db)
        records = [executor.submit(record_keyed, db, "k311_b") for _ in range(2)]
        reports = [json.loads(record.result(timeout=30).stdout) for record in records]
        assert sorted((report["recorded"], report["duplicate"]) for report in reports) == [
            (0, 1),
            (1, 0),
        ]
        assert sum(len(report["decisions"]) for report in reports) == 1
        assert_keyed_delta(before, snap(db), "k311_b_rollback")
        assert notice_ids(db) == {NOTICE_IDS["K3.11b"]}


def test_k311_unrelated_rollback_error_propagates(tmp_path, monkeypatch, capsys):
    from tools import dev_observe

    def unexpected_error(*args, **kwargs):
        raise ValueError("probe")

    db = observer_fixture(tmp_path, "k311_b_registry", "k311_b_ledger")
    event_path = ROUTE_FIXTURES / "events" / "k311_b.jsonl"
    monkeypatch.setattr(dev_observe, "rollback_route", unexpected_error)
    monkeypatch.setattr(sys, "argv", observer_args(db, "record", event_path))
    with held_reader(db):
        before = snap(db)
        assert dev_observe.main() == 2
        assert "probe" in capsys.readouterr().err
        assert snap(db) == before
        assert notice_ids(db) == set()


def claim_slots(db, count, *, attempt=None):
    with closing(connect_registry(db)) as registry:
        for index in range(count):
            registry.execute("BEGIN IMMEDIATE")
            token = attempt or f"attempt-canary-{index}"
            claim_canary(registry, COHORT, canary_attempt_key("run-1", token))
            registry.commit()


def prepare_trial(db, stages, trial_id, *, canary_count=5, overrun=False):
    root = db.parent / "evidence"
    prefix = NOTICE_IDS[f"trial_prefix_run1_{trial_id.replace('-', '')}"]
    reviews = [
        item
        for item in trial_events(root, stages, trial_id, SOL_HIGH)
        if item.trial_stage != "canary" or int(item.event_id.rsplit("-", 1)[1]) < canary_count
    ]
    path = db.parent / "trial.jsonl"
    with path.open("w") as out:
        for item in reviews:
            if item.trial_stage == "canary":
                seed_worker_ledger(db, item, decision_id=prefix + "-canary")
            if overrun and item.event_id == "challenger_replay-0":
                item = item.model_copy(update={"cost_units": 1})
            out.write(item.model_dump_json() + "\n")
    return path


def record_trial(db, stages, trial_id="trial-1", *, canary_count=5, overrun=False):
    path = prepare_trial(db, stages, trial_id, canary_count=canary_count, overrun=overrun)
    result = cli(observer_args(db, "record", path))
    assert result.returncode == 0, result
    return path


def export_keyed_trial(db):
    output = db.parent / "export.json"
    manifest = db.parent / "manifest.json"
    result = cli(
        observer_args(
            db, "export-trial", "run-1", "trial-1", "--output", output, "--manifest", manifest
        )
    )
    assert result.returncode == 0, result
    return output.read_bytes()


@pytest.mark.parametrize(
    "case,seed,notice",
    [
        ("a", "a", "K3.19a"),
        ("b", "b", "K3.19b"),
        ("a2_default_first_review", "a", "K3.19a2_first_review_absent"),
    ],
)
def test_k319_promoted_trial_followups_preserve_export(tmp_path, case, seed, notice):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, PRE_CANARY_STAGES)
    assert resolve_route(db, COHORT)["canary_decision_id"] == TRIAL_PREFIX + "-canary"
    claim_slots(db, 5)
    record_trial(db, ("canary",))
    assert resolve_route(db, COHORT)["decision_id"] == TRIAL_PREFIX + "-promote"
    original = export_keyed_trial(db)
    assert len(json.loads(original)["canary"]) == 5
    assert json.loads(original)["high_escape"] is False
    seed_route_sql(db, f"k319_{seed}_ledger")
    existing = notice_ids(db)
    with held_reader(db):
        before = snap(db)
        for _ in range(2):
            record_keyed(db, f"k319_{case}")
            assert export_keyed_trial(db) == original
            assert notice_ids(db) == existing | {NOTICE_IDS[notice]}
            assert snap(db) == before


@pytest.mark.parametrize(
    "changes",
    [
        {"event_id": "a-followup"},
        {"trial_stage": "baseline", "first_review": False},
        {"trial_stage": "baseline"},
    ],
    ids=["event-id-before-first", "explicit-followup-unseen-stage", "missing-flag-wrong-stage"],
)
def test_followup_leaves_trial_export_unchanged(tmp_path, changes):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, PRE_CANARY_STAGES)
    claim_slots(db, 5)
    record_trial(db, ("canary",))
    assert resolve_route(db, COHORT)["decision_id"] == TRIAL_PREFIX + "-promote"
    original = export_keyed_trial(db)
    seed_route_sql(db, "k319_a_ledger")
    source = ROUTE_FIXTURES / "events" / "k319_a2_default_first_review.jsonl"
    path = tmp_path / "followup.jsonl"
    path.write_text(json.dumps(json.loads(source.read_text()) | changes) + "\n")
    with held_reader(db):
        before = snap(db)
        result = cli(observer_args(db, "record", path))
        assert result.returncode == 0, result
        assert export_keyed_trial(db) == original
        assert snap(db) == before


def test_non_escape_followup_does_not_shadow_first_review(tmp_path):
    db = observer_fixture(tmp_path, "k319_registry")
    root = tmp_path / "evidence"
    followup = make_event(
        root,
        task="baseline-0",
        event_id="a-followup",
        trial_id="trial-1",
        trial_stage="baseline",
        fixture="fixture-baseline-0",
        first_review=False,
        route_evidence="retained-trial",
    )
    with closing(open_db(db)) as connection:
        ingest(connection, followup, evidence_file(root, followup))
    record_trial(db, ("baseline",))
    baseline = json.loads(export_keyed_trial(db))["baseline"]
    assert len(baseline) == 10
    assert baseline[0]["evidence"] == "trial-1/baseline-0"
    assert baseline[0]["severity"] == "M"


@pytest.mark.parametrize(
    "recorded_at,expected",
    [
        ("2000-01-01T00:00:00+00:00", "a-review"),
        ("2000-01-02T00:00:00+00:00", "baseline-0"),
    ],
    ids=["earlier-timestamp", "tied-timestamps"],
)
def test_trial_export_selects_by_recorded_at_then_rowid(tmp_path, recorded_at, expected):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, ("baseline",))
    root = tmp_path / "evidence"
    event = make_event(
        root,
        task="baseline-0",
        event_id="a-review",
        trial_id="trial-1",
        trial_stage="baseline",
        fixture="fixture-baseline-0",
        route_evidence="retained-trial",
    )
    with closing(open_db(db)) as connection:
        ingest(connection, event, evidence_file(root, event))
        connection.executemany(
            "UPDATE dev_observations SET recorded_at=? WHERE event_id=?",
            [("2000-01-02T00:00:00+00:00", "baseline-0"), (recorded_at, "a-review")],
        )
    baseline = json.loads(export_keyed_trial(db))["baseline"]
    assert len(baseline) == 10
    assert baseline[0]["evidence"] == f"trial-1/{expected}"


def test_k319_only_claimed_attempt_escape_cancels_pending_canary(tmp_path):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, PRE_CANARY_STAGES, "trial-2")
    prefix = NOTICE_IDS["trial_prefix_run1_trial2"]
    assert resolve_route(db, COHORT)["canary_decision_id"] == prefix + "-canary"
    seed_route_sql(db, "k319_c1_ledger")
    existing = notice_ids(db)
    with held_reader(db):
        before = snap(db)
        record_keyed(db, "k319_c1")
        current = resolve_route(db, COHORT)
        assert current["canary_remaining"] == 5 and current["canary_pending"]
        assert snap(db) == before
        assert notice_ids(db) == existing | {NOTICE_IDS["K3.19c_first"]}
    claim_slots(db, 1)
    with held_reader(db) as connection:
        after_claim = snap(db)
        record_trial(db, ("canary",), "trial-2", canary_count=1)
        row = connection.execute(
            "SELECT status FROM dev_route_assessments WHERE run_id='run-1' AND trial_id='trial-2'"
        ).fetchone()
        assert row == ("continue-canary",)
        assert snap(db) == after_claim
    assert resolve_route(db, COHORT)["canary_remaining"] == 4
    seed_route_sql(db, "k319_c2_ledger")
    before = snap(db)
    record_keyed(db, "k319_c2")
    assert_keyed_delta(before, snap(db), "k319_c2_cancel")
    assert resolve_route(db, COHORT)["route"] == INCUMBENT
    existing = notice_ids(db)
    assert NOTICE_IDS["K3.19c_second"] in existing
    with held_reader(db):
        before = snap(db)
        record_keyed(db, "k319_c2")
        assert snap(db) == before
        assert notice_ids(db) == existing


@pytest.mark.parametrize("seed", ["a_promoted", "b_owner", "c_other_canary"])
def test_k320_observer_holds_trial_without_its_pending_canary(tmp_path, seed):
    db = observer_fixture(tmp_path, f"k320obs_{seed}")
    with held_reader(db), closing(open_db(db)) as reader:
        before = snap(db)
        path = record_trial(db, PRE_CANARY_STAGES, overrun=True)
        assert snap(db) == before
        expected = {NOTICE_IDS["K3.20_observer_a_to_c_hold"]}
        assert notice_ids(db) == expected
        row = reader.execute(
            "SELECT status FROM dev_route_assessments WHERE run_id='run-1' AND trial_id='trial-1'"
        ).fetchone()
        assert tuple(row) == ("hold-failed-trial",)
        replay = cli(observer_args(db, "record", path))
        assert replay.returncode == 0, replay
        assert snap(db) == before
        assert notice_ids(db) == expected


def test_process_trial_reviews_refuses_open_transaction_without_committing(tmp_path):
    db = observer_fixture(tmp_path, "k319_registry")
    reviews = prepare_trial(db, ("baseline",), "trial-1")
    recorded = cli(observer_args(db, "record", reviews, policy=None))
    assert recorded.returncode == 0, recorded
    root = tmp_path / "evidence"
    policy = RoutePolicy.model_validate_json(
        (ROUTE_FIXTURES / "inputs" / f"route_policy_{LUNA_SOL}.json").read_bytes()
    )
    with closing(open_db(db)) as writer, held_reader(db) as reader:
        context = ObserverContext(db, root, policy, approved_route_policy(writer, policy))
        writer.execute("BEGIN")
        writer.execute(
            "INSERT INTO dev_route_notifications (decision_id, message) VALUES (?, ?)",
            ("pending", "pending write"),
        )
        with pytest.raises(
            ValueError, match="^process_trial_reviews needs an autocommit ledger connection$"
        ):
            process_trial_reviews(writer, context)
        assert writer.in_transaction
        pending = "SELECT message FROM dev_route_notifications WHERE decision_id='pending'"
        assert writer.execute(pending).fetchone()[0] == "pending write"
        assert reader.execute(pending).fetchone() is None
        writer.rollback()
        assert reader.execute(pending).fetchone() is None


@pytest.mark.parametrize(
    "seed,overrun,applicable,registry_state",
    [
        ("k320obs_d_own_canary", True, True, "initialized"),
        ("k320obs_c_other_canary", True, False, "initialized"),
        ("k319_registry", False, None, "initialized"),
        ("k319_registry", False, None, "missing"),
        ("k320obs_d_own_canary", True, False, "schemaless"),
    ],
    ids=["bound-restore", "unbound-restore", "start-canary", "missing-start", "schemaless-restore"],
)
def test_export_reports_applicability_only_for_restores(
    tmp_path, seed, overrun, applicable, registry_state
):
    db = observer_fixture(tmp_path, seed)
    reviews = prepare_trial(db, PRE_CANARY_STAGES, "trial-1", overrun=overrun)
    recorded = cli(observer_args(db, "record", reviews, policy=None))
    assert recorded.returncode == 0, recorded
    trial = tmp_path / "export.json"
    manifest = tmp_path / "manifest.json"
    args = observer_args(
        db, "export-trial", "run-1", "trial-1", "--output", trial, "--manifest", manifest
    )
    registry = db if registry_state == "initialized" else tmp_path / "registry #?.sqlite"
    if registry_state == "schemaless":
        sqlite3.connect(registry).close()
    args[args.index("--registry") + 1] = str(registry)
    exported = cli(args)
    assert exported.returncode == 0, exported
    result = json.loads(exported.stdout)
    if applicable is None:
        assert result == {"ok": True, "trial": str(trial), "manifest": str(manifest)}
    else:
        assert result["restore_applicable"] is applicable
    if applicable is False:
        assert result["warning"] == (
            "The registry has no routing tables, so the manifest cannot authorise a restore; "
            "check --registry."
            if registry_state == "schemaless"
            else "No pending canary start is recorded for this trial's decision, "
            "so the manifest cannot authorise a restore."
        )
        binding = json.loads(manifest.read_bytes())
        assert binding["canary_decision_id"] == TRIAL_PREFIX + "-canary"
        assert binding["canary_trial_sha256"] == hashlib.sha256(trial.read_bytes()).hexdigest()
    else:
        assert "warning" not in result
    if registry_state == "missing":
        assert not registry.exists()
    if registry_state == "schemaless":
        with closing(sqlite3.connect(f"{registry.as_uri()}?mode=ro", uri=True)) as reader:
            assert reader.execute("SELECT name FROM sqlite_master").fetchall() == []


@pytest.mark.parametrize("registry_state", ["missing", "schemaless"])
def test_export_disqualifies_canary_review_without_claim_registry(tmp_path, registry_state):
    db = observer_fixture(tmp_path, "k319_registry")
    reviews = prepare_trial(db, (*PRE_CANARY_STAGES, "canary"), "trial-1", canary_count=1)
    recorded = cli(observer_args(db, "record", reviews, policy=None))
    assert recorded.returncode == 0, recorded
    registry = tmp_path / "claim-registry.sqlite"
    if registry_state == "schemaless":
        sqlite3.connect(registry).close()
    trial = tmp_path / "export.json"
    manifest = tmp_path / "manifest.json"
    args = observer_args(
        db, "export-trial", "run-1", "trial-1", "--output", trial, "--manifest", manifest
    )
    args[args.index("--registry") + 1] = str(registry)
    exported = cli(args)
    assert exported.returncode == 0, exported
    assert json.loads(exported.stdout)["registry_warning"] == (
        "No claim registry was found at --registry, so canary reviews are exported without "
        "a qualifying claim."
    )
    [review] = json.loads(trial.read_bytes())["canary"]
    assert review["route"] is None and review["gates"] is False
    if registry_state == "missing":
        assert not registry.exists()
    else:
        with closing(sqlite3.connect(f"{registry.as_uri()}?mode=ro", uri=True)) as reader:
            assert reader.execute("SELECT name FROM sqlite_master").fetchall() == []


def test_restore_export_refuses_missing_registry_without_creating_files(tmp_path):
    db = observer_fixture(tmp_path, "k320obs_d_own_canary")
    reviews = prepare_trial(db, PRE_CANARY_STAGES, "trial-1", overrun=True)
    recorded = cli(observer_args(db, "record", reviews, policy=None))
    assert recorded.returncode == 0, recorded
    registry = tmp_path / "missing #?.sqlite"
    trial = tmp_path / "export.json"
    manifest = tmp_path / "manifest.json"
    args = observer_args(
        db, "export-trial", "run-1", "trial-1", "--output", trial, "--manifest", manifest
    )
    args[args.index("--registry") + 1] = str(registry)
    exported = cli(args)
    assert exported.returncode == 2, exported
    assert "unable to open database file" in json.loads(exported.stderr)["error"]
    assert not registry.exists()
    assert not trial.exists()
    assert not manifest.exists()


def test_record_holds_pending_canary_without_start_digest(tmp_path):
    db = observer_fixture(tmp_path, "k320obs_d_own_canary")
    with closing(sqlite3.connect(db)) as writer, writer:
        writer.execute(
            "UPDATE route_events SET reason='trial_sha256:seeded' WHERE decision_id=?",
            (TRIAL_PREFIX + "-canary",),
        )
    with held_reader(db) as reader:
        before = snap(db)
        reviews = record_trial(db, PRE_CANARY_STAGES, overrun=True)
        notices_sql = "SELECT decision_id, message FROM dev_route_notifications"
        notice = reader.execute(notices_sql).fetchall()
        assert len(notice) == 1
        assert notice[0][0] == TRIAL_PREFIX + "-hold-missing-start-digest"
        assert "pending canary-start must record a trial_sha256 digest" in notice[0][1]
        assert snap(db) == before
        replay = cli(observer_args(db, "record", reviews))
        assert replay.returncode == 0, replay
        assert json.loads(replay.stdout)["decisions"] == []
        assert reader.execute(notices_sql).fetchall() == notice
        assert snap(db) == before


def test_exported_reviewed_restore_cannot_clear_foreign_same_route_canary(tmp_path):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, PRE_CANARY_STAGES, "trial-2")
    foreign = NOTICE_IDS["trial_prefix_run1_trial2"] + "-canary"
    claim_slots(db, 1)
    root = tmp_path / "evidence"
    review = trial_events(root, ("canary",), "trial-1", SOL_HIGH)[0].model_copy(
        update={
            "severity": "M",
            "cause": "implementation",
            "first_grade": "Bad",
            "final_grade": "Bad",
        }
    )
    seed_worker_ledger(db, review, decision_id=foreign)
    with closing(open_db(db)) as ledger:
        for event in trial_events(root, PRE_CANARY_STAGES, "trial-1", SOL_HIGH):
            own = event.model_copy(update={"event_id": "trial-1-" + event.event_id})
            ingest(ledger, own, evidence_file(root, own))
        ingest(ledger, review, evidence_file(root, review))

    assert resolve_route(db, COHORT)["canary_decision_id"] == foreign
    trial = tmp_path / "export.json"
    manifest = tmp_path / "manifest.json"
    with held_reader(db):
        before = snap(db)
        notices = notice_ids(db)
        exported = cli(
            observer_args(
                db, "export-trial", "run-1", "trial-1", "--output", trial, "--manifest", manifest
            )
        )
        assert exported.returncode == 0, exported
        reviewed = json.loads(trial.read_bytes())["canary"]
        assert [(row["attempt"], row["severity"]) for row in reviewed] == [
            ("attempt-canary-0", "M")
        ]
        result = route_cli(
            db,
            "apply",
            trial,
            "--manifest",
            manifest,
            "--evidence-root",
            root,
            "--decision-id",
            "TRIAL-A-RESTORE",
        )
        current = resolve_route(db, COHORT)["canary_decision_id"]
        assert (result.returncode, current) == (2, foreign), result
        assert snap(db) == before
        assert notice_ids(db) == notices


def test_observer_restores_canary_started_between_export_and_apply(tmp_path, monkeypatch, capsys):
    from tools import dev_observe

    db = observer_fixture(tmp_path, "k319_registry")
    reviews = prepare_trial(db, PRE_CANARY_STAGES, "trial-1", overrun=True)
    export = dev_observe.export_trial
    start_digest = "5cdd23466959393ee0736f926aee9e60cac7b551578f427d1caa408d5b2fb864"
    restore_digest = "7c533d481e2469a502677ac567bb76467242b9ec0f8b6764bd2662591c9c38ff"

    def export_then_start(*args, **kwargs):
        trial, manifest, restore_status = export(*args, **kwargs)
        start = trial | {"challenger_replay": [row.copy() for row in trial["challenger_replay"]]}
        start["challenger_replay"][0]["cost_units"] = 0
        start_bytes = (json.dumps(start, indent=2, sort_keys=True) + "\n").encode()
        assert hashlib.sha256(start_bytes).hexdigest() == start_digest
        start_path = tmp_path / "start.json"
        start_manifest = tmp_path / "start-manifest.json"
        start_path.write_bytes(start_bytes)
        start_manifest.write_text(
            json.dumps({"files": manifest["files"], "trial_sha256": start_digest})
        )
        started = route_cli(
            db,
            "apply",
            start_path,
            "--manifest",
            start_manifest,
            "--evidence-root",
            tmp_path / "evidence",
            "--decision-id",
            TRIAL_PREFIX + "-canary",
        )
        assert started.returncode == 0, started
        assert resolve_route(db, COHORT)["canary_decision_id"] == TRIAL_PREFIX + "-canary"
        return trial, manifest, restore_status

    monkeypatch.setattr(dev_observe, "export_trial", export_then_start)
    monkeypatch.setattr(sys, "argv", observer_args(db, "record", reviews))
    exit_code = dev_observe.main()
    output = capsys.readouterr()
    assert exit_code == 0, output.err
    assert resolve_route(db, COHORT)["canary_decision_id"] is None
    assert (
        dev_observe.applied_trial_action(db, NOTICE_IDS["cohort_key_builder"], restore_digest)
        == "canary-rollback"
    )
    assert notice_ids(db) == {NOTICE_IDS["K3.20_observer_d_rollback"]}


def test_k320_observer_restores_its_pending_canary(tmp_path, monkeypatch, capsys):
    from tools import dev_observe, dev_route

    db = observer_fixture(tmp_path, "k320obs_d_own_canary")
    path = prepare_trial(db, PRE_CANARY_STAGES, "trial-1", overrun=True)
    manifests = []
    verified_manifests = []
    apply = dev_observe.apply_trial
    verify = dev_route.verify_manifest

    def capture_manifest(trial, manifest, *args):
        manifests.append(json.loads(manifest.read_bytes()))
        return apply(trial, manifest, *args)

    def capture_verified_manifest(trial_bytes, trial, manifest, evidence_root):
        verified_manifests.append(manifest.read_bytes())
        return verify(trial_bytes, trial, manifest, evidence_root)

    monkeypatch.setattr(dev_observe, "apply_trial", capture_manifest)
    monkeypatch.setattr(dev_route, "verify_manifest", capture_verified_manifest)
    monkeypatch.setattr(sys, "argv", observer_args(db, "record", path))
    with held_reader(db):
        before = snap(db)
        assert dev_observe.main() == 0
        after = snap(db)
    expected = ROUTE_FIXTURES / "manifests" / "k320obs_d_own_canary.json"
    assert manifests == [json.loads(expected.read_bytes())]
    [verified_bytes] = verified_manifests
    verified_payload = json.loads(verified_bytes)
    frozen_payload = json.loads(expected.read_bytes())
    [start] = [row for row in before["route_events"] if row[2] == "canary-start"]
    for field, actual in {
        "canary_decision_id": start[0],
        "canary_trial_sha256": start[5].removeprefix("trial_sha256:"),
    }.items():
        assert verified_payload[field] == actual == frozen_payload[field]
    ident = NOTICE_IDS["K3.20_observer_d_rollback"]
    assert notice_ids(db) == {ident}
    assert json.loads(capsys.readouterr().out)["decisions"] == [
        f"{ident} applied. A failed canary restored the incumbent route for eligible work."
    ]
    current = resolve_route(db, COHORT)
    assert current["route"] == INCUMBENT and current["canary_route"] is None
    assert len(after["active_routes"]) == 1
    assert after["active_routes"][0][6:] == (None, None, 0, 0, None)
    latest_seed = max(event[6] for event in before["route_events"])
    updated = after["active_routes"][0][5]
    assert type(updated) is int and updated >= latest_seed
    assert set(before["applied_trials"]) <= set(after["applied_trials"])
    [(cohort, digest, applied_id)] = set(after["applied_trials"]) - set(before["applied_trials"])
    assert len(digest) == 64
    assert digest == "7c533d481e2469a502677ac567bb76467242b9ec0f8b6764bd2662591c9c38ff"
    assert (cohort, applied_id) == (NOTICE_IDS["cohort_key_builder"], ident)
    assert set(before["route_events"]) <= set(after["route_events"])
    [row] = added_events(before, after)
    assert row[:3] == (ident, cohort, "canary-rollback")
    assert json.loads(row[3]) == json.loads(row[4]) == INCUMBENT
    assert row[5] == f"trial_sha256:{digest}"
    assert type(row[6]) is int and row[6] >= latest_seed
    assert after["canary_claims"] == before["canary_claims"]


@pytest.mark.parametrize(
    "decision_suffix,merged,expected",
    [
        ("-canary", True, True),
        ("-canary", False, False),
        ("-promote", True, False),
    ],
)
def test_k319_scored_escape_requires_verified_own_canary(
    tmp_path, decision_suffix, merged, expected
):
    db = observer_fixture(tmp_path, "k319_registry")
    record_trial(db, PRE_CANARY_STAGES)
    claim_slots(db, 1)
    path = ROUTE_FIXTURES / "events" / "k319_a.jsonl"
    event = ReviewEvent.model_validate_json(path.read_bytes()).model_copy(
        update={"first_review": True}
    )
    seed_worker_ledger(db, event, merged=merged, decision_id=TRIAL_PREFIX + decision_suffix)
    input_path = tmp_path / "first-review.jsonl"
    input_path.write_text(event.model_dump_json() + "\n")
    recorded = cli(observer_args(db, "record", input_path, policy=None))
    assert recorded.returncode == 0, recorded
    trial = json.loads(export_keyed_trial(db))
    assert len(trial["canary"]) == 1
    assert trial["canary"][0]["severity"] == "H"
    assert trial["high_escape"] is expected
