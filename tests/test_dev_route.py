import hashlib
import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.fixtures.dev_route.snap import assert_control_differs, held_reader, snap
from tools.dev_route import (
    AuthorizedRegistry,
    RetiredRouteError,
    Trial,
    apply_trial,
    assess,
    canary_attempt_key,
    claim_canary,
    connect_registry,
    explain_route,
    main,
    owner_route,
    resolve_route,
    rollback_route,
)

INCUMBENT = {"model": "gpt-6-luna", "effort": "medium"}
CHALLENGER = {"model": "gpt-6-luna", "effort": "high"}
COHORT = {
    "client": "codex",
    "environment": "local",
    "role": "builder",
    "task_family": "parser-fixes",
    "risk": "low",
    "policy_epoch": "1",
    "scoring_protocol": "frozen-oracle-1",
}


def batch(prefix, count, route, defects=0):
    return [
        {
            "task": f"{prefix}-{index}",
            "run": "run-1",
            "attempt": f"attempt-{prefix}-{index}",
            "fixture": f"{prefix}-{index}-v1",
            "cohort": COHORT,
            "evidence": f"artifact/{prefix}-{index}/{route['effort']}",
            "route": route,
            "severity": "M" if index < defects else "clear",
            "cause": "implementation" if index < defects else "clean",
            "accepted_seconds": 60,
            "gates": True,
            "cost_units": 100,
        }
        for index in range(count)
    ]


def pilot():
    return {
        "cohort": COHORT,
        "incumbent": INCUMBENT,
        "challenger": CHALLENGER,
        "max_trial_cost_units": 2000,
        "attempt_deadline_seconds": 100,
        "baseline": batch("baseline", 10, INCUMBENT, 4),
        "incumbent_replay": batch("replay", 6, INCUMBENT, 4),
        "challenger_replay": batch("replay", 6, CHALLENGER, 1),
        "canary": batch("canary", 5, CHALLENGER),
    }


def decision(record):
    return assess(Trial.model_validate_json(json.dumps(record)))


def test_promotes_only_after_full_eligible_trial():
    record = pilot()
    assert decision(record) == "eligible-to-promote"
    record["canary"].pop()
    assert decision(record) == "continue-canary"


def test_timeouts_cannot_select_the_challenger():
    record = pilot()
    for task in record["challenger_replay"][2:]:
        task.update(accepted_seconds=None, severity=None, cause="unknown", gates=False)
    assert decision(record) == "hold-replay"


def test_mixed_or_missing_route_stops_inference():
    record = pilot()
    record["baseline"][0]["route"] = None
    assert decision(record) == "hold-incomplete-baseline"
    record["baseline"][0]["route"] = INCUMBENT
    record["baseline"][0]["cause"] = "mixed"
    assert decision(record) == "hold-incomplete-baseline"


def test_context_errors_are_not_model_defects():
    record = pilot()
    for task in record["baseline"][:3]:
        task["cause"] = "brief"
    assert decision(record) == "retain-incumbent"


@pytest.mark.parametrize("failure", ["severity", "budget", "speed", "escape"])
def test_failed_canary_restores_incumbent(failure):
    record = pilot()
    if failure == "severity":
        record["canary"][0].update(severity="M", cause="implementation")
    elif failure == "budget":
        record["max_trial_cost_units"] = 1600
    elif failure == "speed":
        for item in record["canary"]:
            item["accepted_seconds"] = 73
    else:
        record["high_escape"] = True
    assert decision(record) == "restore-incumbent"


def test_duplicate_attempts_and_changed_fixtures_cannot_manufacture_evidence():
    record = pilot()
    record["challenger_replay"][0]["fixture"] = "revised"
    assert decision(record) == "hold-replay"
    record["challenger_replay"][0]["task"] = record["challenger_replay"][1]["task"]
    with pytest.raises(ValidationError, match="duplicate task"):
        decision(record)


@pytest.mark.parametrize("field", ["cohort", "evidence"])
def test_trial_requires_comparable_and_distinct_evidence(field):
    record = pilot()
    task = record["canary"][0]
    if field == "cohort":
        task["cohort"] = {**COHORT, "scoring_protocol": "different"}
    else:
        task["evidence"] = record["baseline"][0]["evidence"]
    with pytest.raises(ValidationError):
        decision(record)


def evidence_bundle(
    tmp_path, record, *, canary_decision=None, canary_digest=None, frozen_manifest=None
):
    tmp_path.mkdir(parents=True, exist_ok=True)
    trial_path = tmp_path / "trial.json"
    trial_bytes = json.dumps(record).encode()
    trial_path.write_bytes(trial_bytes)
    files = {}
    reviews = (
        record["baseline"]
        + record["incumbent_replay"]
        + record["challenger_replay"]
        + record["canary"]
    )
    evidence_root = tmp_path / "evidence"
    evidence_root.mkdir()
    for index, review in enumerate(reviews):
        relative = f"review-{index}.json"
        content = json.dumps({"review": review, "grader": "independent"}).encode()
        (evidence_root / relative).write_bytes(content)
        files[review["evidence"]] = {
            "path": relative,
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    if frozen_manifest is not None:
        return trial_path, ROUTE_FIXTURES / "manifests" / f"{frozen_manifest}.json", evidence_root
    manifest_path = tmp_path / "manifest.json"
    manifest = {"trial_sha256": hashlib.sha256(trial_bytes).hexdigest(), "files": files}
    if canary_decision is not None:
        manifest["canary_decision_id"] = canary_decision
    if canary_digest is not None:
        manifest["canary_trial_sha256"] = canary_digest
    manifest_path.write_text(json.dumps(manifest))
    return trial_path, manifest_path, evidence_root


def test_qualified_trial_verifies_manifest_and_resolves_route(tmp_path):
    record = pilot()
    record["canary"] = []
    trial_path, manifest, evidence = evidence_bundle(tmp_path, record)
    registry = tmp_path / "registry.sqlite"
    assert apply_trial(trial_path, manifest, evidence, registry, "canary-1") == "canary-start"
    cohort = Trial.model_validate(record).cohort
    resolved = resolve_route(registry, cohort)
    assert resolved["route"] == INCUMBENT
    assert resolved["canary_pending"] is True
    assert resolved["canary_remaining"] == 5
    for index in range(5):
        with connect_registry(registry) as db:
            db.execute("BEGIN IMMEDIATE")
            claim = claim_canary(db, cohort, canary_attempt_key("run-1", f"attempt-canary-{index}"))
            db.commit()
        assert claim["route"] == CHALLENGER
    with connect_registry(registry) as db:
        db.execute("BEGIN IMMEDIATE")
        replay = claim_canary(db, cohort, canary_attempt_key("run-1", "attempt-canary-0"))
        db.commit()
    assert replay["replayed"] is True
    assert replay["remaining"] == 0
    ordinary = resolve_route(registry, cohort)
    assert ordinary["canary_pending"] is False
    assert ordinary["route"] == INCUMBENT
    assert ordinary["decision_id"].startswith("baseline:")
    with connect_registry(registry) as db:
        db.execute("BEGIN IMMEDIATE")
        with pytest.raises(ValueError, match="no unclaimed bounded canary"):
            claim_canary(db, cohort, "canary-5")
        db.rollback()

    record["canary"] = batch("canary", 5, CHALLENGER)
    trial_path, manifest, evidence = evidence_bundle(tmp_path / "complete", record)
    assert apply_trial(trial_path, manifest, evidence, registry, "promote-1") == "promote"
    resolved = resolve_route(registry, cohort)
    assert resolved["route"] == CHALLENGER
    assert resolved["canary_pending"] is False
    assert resolved["decision_id"] == "promote-1"
    with pytest.raises(ValueError, match="already been applied"):
        apply_trial(trial_path, manifest, evidence, registry, "promote-2")


def test_manifest_rejects_tampering_and_escaping_paths(tmp_path):
    record = pilot()
    trial_path, manifest, evidence = evidence_bundle(tmp_path, record)
    next(evidence.iterdir()).write_text("changed")
    with pytest.raises(ValueError, match="digest mismatch"):
        apply_trial(trial_path, manifest, evidence, tmp_path / "registry.sqlite", "promote")

    nested = tmp_path / "second"
    nested.mkdir()
    (nested / "outside.json").write_text("outside evidence root")
    trial_path, manifest, evidence = evidence_bundle(nested, record)
    manifest_data = json.loads(manifest.read_text())
    reference = next(iter(manifest_data["files"]))
    manifest_data["files"][reference]["path"] = "../outside.json"
    manifest.write_text(json.dumps(manifest_data))
    with pytest.raises((ValidationError, ValueError)):
        apply_trial(trial_path, manifest, evidence, tmp_path / "registry.sqlite", "escape")


def test_owner_override_and_rollback_are_audited(tmp_path):
    cohort_path = tmp_path / "cohort.json"
    cohort_path.write_text(json.dumps(COHORT))
    route_path = tmp_path / "route.json"
    route_path.write_text(json.dumps(INCUMBENT))
    registry = tmp_path / "registry.sqlite"
    owner_route(registry, cohort_path, route_path, "owner-1", "restore baseline")
    route_path.write_text(json.dumps(CHALLENGER))
    owner_route(registry, cohort_path, route_path, "owner-2", "try higher effort")
    rollback_route(registry, cohort_path, "rollback-1", "regression observed")
    rollback_route(registry, cohort_path, "rollback-1", "regression observed")
    resolved = resolve_route(registry, Trial.model_validate(pilot()).cohort)
    assert resolved["route"] == INCUMBENT
    assert resolved["decision_id"] == "rollback-1"
    with connect_registry(registry) as db:
        events = db.execute("SELECT action, reason FROM route_events ORDER BY rowid").fetchall()
    assert [row["action"] for row in events] == ["owner-override", "owner-override", "rollback"]
    explanation = explain_route(registry, "owner-2")
    assert explanation["previous"] == INCUMBENT
    assert explanation["selected"] == CHALLENGER
    assert explanation["reason"] == "try higher effort"


def test_unknown_cohort_fails_closed_and_changed_decision_id_rejected(tmp_path):
    registry = tmp_path / "registry.sqlite"
    cohort = Trial.model_validate(pilot()).cohort
    with pytest.raises(ValueError, match="no qualified route"):
        resolve_route(registry, cohort)
    cohort_path = tmp_path / "cohort.json"
    cohort_path.write_text(json.dumps(COHORT))
    route_path = tmp_path / "route.json"
    route_path.write_text(json.dumps(INCUMBENT))
    owner_route(registry, cohort_path, route_path, "owner-1", "initial")
    route_path.write_text(json.dumps(CHALLENGER))
    with pytest.raises(ValueError, match="different route evidence"):
        owner_route(registry, cohort_path, route_path, "owner-1", "changed")


def test_failed_canary_restores_only_the_active_challenger(tmp_path):
    record = pilot()
    record["canary"] = []
    trial_path, manifest, evidence = evidence_bundle(tmp_path, record)
    registry = tmp_path / "registry.sqlite"
    apply_trial(trial_path, manifest, evidence, registry, "canary-start")
    cohort = Trial.model_validate(record).cohort
    with connect_registry(registry) as db:
        db.execute("BEGIN IMMEDIATE")
        claim_canary(db, cohort, canary_attempt_key("run-1", "attempt-canary-0"))
        db.commit()

    failed = pilot()
    failed["canary"] = batch("canary", 1, CHALLENGER, defects=1)
    failed["canary"][0].update(severity="H", cause="implementation")
    trial_path, manifest, evidence = evidence_bundle(tmp_path / "failed", failed)
    assert assess(Trial.model_validate(failed)) == "restore-incumbent"
    assert apply_trial(trial_path, manifest, evidence, registry, "restore") == "canary-rollback"
    resolved = resolve_route(registry, Trial.model_validate(failed).cohort)
    assert resolved["route"] == INCUMBENT
    assert resolved["canary_pending"] is False
    failed["high_escape"] = True
    trial_path, manifest, evidence = evidence_bundle(tmp_path / "failed-again", failed)
    with held_reader(registry):
        before = snap(registry)
        with pytest.raises(ValueError, match="does not match the active canary"):
            apply_trial(trial_path, manifest, evidence, registry, "restore-again")
        assert snap(registry) == before


def test_zero_budget_allows_unmetered_trials_but_rejects_any_spend():
    record = pilot()
    record["max_trial_cost_units"] = 0
    for group in (
        record["baseline"],
        record["incumbent_replay"],
        record["challenger_replay"],
        record["canary"],
    ):
        for review in group:
            review["cost_units"] = 0
    assert decision(record) == "eligible-to-promote"
    record["challenger_replay"][0]["cost_units"] = 1
    assert decision(record) == "restore-incumbent"


def test_legacy_positional_trial_cli_remains_supported(tmp_path, monkeypatch, capsys):
    record = pilot()
    record["canary"] = []
    trial_path = tmp_path / "trial.json"
    trial_path.write_text(json.dumps(record))
    monkeypatch.setattr("sys.argv", ["dev_route.py", str(trial_path)])
    assert main() == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "start-canary"


def test_concurrent_canary_claims_cannot_exceed_five_slots(tmp_path):
    record = pilot()
    record["canary"] = []
    trial_path, manifest, evidence = evidence_bundle(tmp_path, record)
    registry = tmp_path / "registry.sqlite"
    apply_trial(trial_path, manifest, evidence, registry, "canary-start")
    cohort = Trial.model_validate(record).cohort

    def claim(index):
        with connect_registry(registry) as db:
            db.execute("BEGIN IMMEDIATE")
            result = claim_canary(db, cohort, f"concurrent-{index}")
            db.commit()
            return result

    with ThreadPoolExecutor(max_workers=5) as workers:
        results = list(workers.map(claim, range(5)))
    assert len({result["route"]["effort"] for result in results}) == 1
    resolved = resolve_route(registry, cohort)
    assert resolved["canary_remaining"] == 0


def test_existing_route_registry_gains_canary_columns(tmp_path):
    registry = tmp_path / "existing.sqlite"
    with sqlite3.connect(registry) as db:
        db.executescript(
            """
            CREATE TABLE active_routes (
                cohort TEXT PRIMARY KEY, cohort_json TEXT NOT NULL, model TEXT NOT NULL,
                effort TEXT NOT NULL, policy_epoch TEXT NOT NULL, updated INTEGER NOT NULL
            );
            CREATE TABLE route_events (
                decision_id TEXT PRIMARY KEY, cohort TEXT NOT NULL, action TEXT NOT NULL,
                previous TEXT, selected TEXT NOT NULL, reason TEXT NOT NULL,
                created INTEGER NOT NULL
            );
            """
        )
    with connect_registry(registry) as db:
        names = {row["name"] for row in db.execute("PRAGMA table_info(active_routes)")}
        assert {"canary_model", "canary_effort", "canary_remaining"} <= names


ROUTE_FIXTURES = Path(__file__).parent / "fixtures" / "dev_route"
BUILDER_INPUT = ROUTE_FIXTURES / "inputs" / "cohort_builder.json"
REVIEWER_INPUT = ROUTE_FIXTURES / "inputs" / "cohort_reviewer.json"


def seed_route_sql(db, *seeds):
    with sqlite3.connect(db) as connection:
        for seed in seeds:
            connection.executescript((ROUTE_FIXTURES / "seeds" / f"{seed}.sql").read_text())


def keyed_registry(tmp_path, *seeds):
    registry = tmp_path / "keyed.sqlite"
    connect_registry(registry).close()
    seed_route_sql(registry, *seeds)
    return registry


def route_cli(registry, command, *args):
    script = ROUTE_FIXTURES.parents[2] / "tools" / "dev_route.py"
    return subprocess.run(
        [sys.executable, str(script), command, "--registry", str(registry), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def keyed_apply(tmp_path, registry, trial, ident, **manifest_options):
    record = json.loads((ROUTE_FIXTURES / "trials" / f"{trial}.json").read_text())
    path, manifest, evidence = evidence_bundle(tmp_path, record, **manifest_options)
    return route_cli(
        registry,
        "apply",
        path,
        "--manifest",
        manifest,
        "--evidence-root",
        evidence,
        "--decision-id",
        ident,
    )


def keyed_override(registry, route, ident, cohort=BUILDER_INPUT):
    return route_cli(
        registry,
        "override",
        "--cohort",
        cohort,
        "--route",
        ROUTE_FIXTURES / "inputs" / f"route_{route}.json",
        "--decision-id",
        ident,
        "--reason",
        "r",
    )


def assert_keyed_delta(before, after, key):
    expected = json.loads((ROUTE_FIXTURES / "expected" / f"{key}.json").read_text())
    assert len(after["active_routes"]) == len(expected["active_routes"])
    for actual, reference in zip(after["active_routes"], expected["active_routes"], strict=True):
        assert actual[:5] == tuple(reference[:5])
        assert type(actual[5]) is int and actual[5] >= 1700000005
        assert actual[6:] == tuple(reference[6:])
    for table in ("route_events", "applied_trials", "canary_claims"):
        assert set(before[table]) <= set(after[table])
        added = sorted(set(after[table]) - set(before[table]))
        references = expected[f"{table}_added"]
        assert len(added) == len(references)
        for actual, reference in zip(added, references, strict=True):
            if table == "route_events":
                assert type(actual[6]) is int and actual[6] >= 1700000005
                assert actual[:6] == tuple(reference[:6])
            else:
                assert actual == tuple(reference)


@pytest.mark.parametrize(
    "operation,seed,trial",
    [
        ("rollback", "rollback_retired", None),
        ("authorized", "rollback_retired", None),
        ("astra63_high", "rollback_retired", None),
        ("astra62_high", "rollback_retired", None),
        ("fable_low", "rollback_retired", None),
        ("apply", "rollback_retired", "k39_start_astra63"),
        ("apply", "rollback_retired", "k39_restore_astra62"),
        ("apply", "rollback_retired_restore", "k39_restore_astra62"),
    ],
)
def test_k39_retired_destinations_are_refused(tmp_path, operation, seed, trial):
    registry = keyed_registry(tmp_path, seed)
    binding = {}
    if trial == "k39_restore_astra62":
        digest = "64b498223bb6a6e58cc8a5a35a478364525b909d766a9e88abb95c7ef1d922ac"
        binding = {"canary_decision": "K39R-C", "canary_digest": digest}
        if seed == "rollback_retired_restore":
            with closing(sqlite3.connect(registry)) as db, db:
                cohort = "0d0dab3e20a0ea3e6f4e4e59f9e35c07f5f2451f02838f78a6ccade175446274"
                db.execute(
                    "UPDATE route_events SET reason=? WHERE cohort=? AND decision_id='K39R-C' "
                    "AND action='canary-start'",
                    (f"trial_sha256:{digest}", cohort),
                )
                db.execute(
                    "INSERT INTO applied_trials (cohort, trial_sha256, decision_id) "
                    "VALUES (?, ?, ?)",
                    (cohort, digest, "K39R-C"),
                )
    with held_reader(registry):
        before = snap(registry)
        if operation == "authorized":
            with pytest.raises(RetiredRouteError, match="not an admissible writer route"):
                rollback_route(
                    AuthorizedRegistry(registry, lambda db: None), BUILDER_INPUT, "K39-RB2", "r"
                )
        elif operation == "rollback":
            result = route_cli(
                registry,
                "rollback",
                "--cohort",
                BUILDER_INPUT,
                "--decision-id",
                "K39-RB",
                "--reason",
                "r",
            )
            assert result.returncode == 2, result
        else:
            result = (
                keyed_apply(tmp_path, registry, trial, "K39-APPLY", **binding)
                if operation == "apply"
                else keyed_override(registry, operation, "K39-OVERRIDE")
            )
            assert result.returncode == 2, result
            if trial == "k39_restore_astra62":
                diagnostic = (
                    "gpt-6.2-astra/medium is not an admissible writer route"
                    if seed == "rollback_retired_restore"
                    else "failed route does not match the active canary"
                )
                assert diagnostic in result.stderr, result
        assert snap(registry) == before


def test_k39_admissible_predecessor_can_be_restored(tmp_path):
    registry = keyed_registry(tmp_path, "rollback_positive")
    before = snap(registry)
    result = route_cli(
        registry,
        "rollback",
        "--cohort",
        BUILDER_INPUT,
        "--decision-id",
        "K39P-RB",
        "--reason",
        "probe rollback",
    )
    assert result.returncode == 0, result
    assert_keyed_delta(before, snap(registry), "k39_rollback_positive")
    assert_control_differs(registry)


def test_rollback_uses_predecessor_of_last_inserted_route(tmp_path):
    registry = keyed_registry(tmp_path, "k311_b_registry")
    assert keyed_override(registry, "luna_medium", "OWNER-EARLIER").returncode == 0
    with sqlite3.connect(registry) as db:
        db.execute("UPDATE route_events SET created=1700000000 WHERE decision_id='OWNER-EARLIER'")
    result = route_cli(
        registry, "rollback", "--cohort", BUILDER_INPUT, "--decision-id", "RB", "--reason", "r"
    )
    assert result.returncode == 0, result
    assert explain_route(registry, "RB")["selected"] == {"model": "gpt-6.2-sol", "effort": "high"}


@pytest.mark.parametrize("action", ["owner-override", "rollback"])
def test_retired_route_decision_replays_without_writing(tmp_path, action):
    registry = keyed_registry(tmp_path, "rollback_retired")
    with sqlite3.connect(registry) as db:
        if action == "owner-override":
            db.execute("UPDATE route_events SET reason='r' WHERE decision_id='K39-O1'")
        else:
            db.execute(
                """INSERT INTO route_events
                   SELECT 'K39-R1', sol.cohort, 'rollback', sol.selected, astra.selected, 'r',
                          sol.created+1
                   FROM route_events sol, route_events astra
                   WHERE sol.decision_id='K39-O2' AND astra.decision_id='K39-O1'"""
            )
            db.execute("UPDATE active_routes SET model='gpt-6.2-astra', effort='medium'")
            # A new rollback would select Sol, whereas the stored rollback selected Astra.
    with held_reader(registry):
        before = snap(registry)
        result = (
            keyed_override(registry, "astra62_medium", "K39-O1")
            if action == "owner-override"
            else route_cli(
                registry,
                "rollback",
                "--cohort",
                BUILDER_INPUT,
                "--decision-id",
                "K39-R1",
                "--reason",
                "r",
            )
        )
        assert result.returncode == 0, result
        assert snap(registry) == before


def test_writer_route_refuses_unsupported_client():
    from tools.dev_ledger import writer_route

    assert not writer_route("CODEX", {"model": "gpt-6.2-luna", "effort": "medium"})


def test_owner_override_refuses_unsupported_builder_client(tmp_path):
    registry = keyed_registry(tmp_path)
    cohort = json.loads(BUILDER_INPUT.read_text())
    cohort["client"] = "CODEX"
    cohort_path = tmp_path / "cohort.json"
    cohort_path.write_text(json.dumps(cohort))
    with held_reader(registry):
        before = snap(registry)
        result = keyed_override(registry, "luna62_medium", "UNSUPPORTED-CLIENT", cohort_path)
        assert result.returncode == 2, result
        assert "not an admissible writer route" in result.stderr
        assert snap(registry) == before


@pytest.mark.parametrize(
    "route,cohort,exit_code",
    [
        ("astra63_medium", BUILDER_INPUT, 2),
        ("astra63_high", BUILDER_INPUT, 2),
        ("astra63_medium", REVIEWER_INPUT, 0),
        ("astra63_high", REVIEWER_INPUT, 0),
        ("astra63_xhigh", REVIEWER_INPUT, 2),
        ("astra62_medium", REVIEWER_INPUT, 2),
        ("sol_high", BUILDER_INPUT, 0),
        ("luna_medium", BUILDER_INPUT, 0),
        ("terra_medium", BUILDER_INPUT, 0),
        ("luna62_medium", BUILDER_INPUT, 2),
    ],
)
def test_k310_role_controls_registry_admission(tmp_path, route, cohort, exit_code):
    from tools.dev_ledger import admissible_route, writer_route

    registry = keyed_registry(tmp_path)
    expected = json.loads((ROUTE_FIXTURES / "inputs" / f"route_{route}.json").read_text())
    if route in {"astra63_medium", "astra63_high"}:
        assert not writer_route("codex", expected)
        assert admissible_route(expected)
    with held_reader(registry):
        before = snap(registry)
        result = keyed_override(registry, route, f"K310-{route}", cohort)
        assert result.returncode == exit_code, result
        if exit_code:
            assert snap(registry) == before
        else:
            resolved = route_cli(registry, "resolve", "--cohort", cohort)
            assert resolved.returncode == 0, resolved
            assert json.loads(resolved.stdout)["route"] == expected


def test_k310_reviewer_trial_cannot_start(tmp_path):
    registry = keyed_registry(tmp_path)
    with held_reader(registry):
        before = snap(registry)
        result = keyed_apply(tmp_path, registry, "k310_reviewer_start", "K310-C")
        assert result.returncode == 2, result
        assert snap(registry) == before


@pytest.mark.parametrize(
    "seed,exit_code,history",
    [
        ("retired_incumbent", 2, ("K314-O1", "owner-override", None, "astra62_medium")),
        ("astra_canary", 2, ("K314-C", "canary-start", "sol_high", "astra63_high")),
        ("sol", 0, ("K314-S1", "owner-override", None, "sol_high")),
    ],
)
def test_k314_dispatch_resolve_validates_history_stays_readable(tmp_path, seed, exit_code, history):
    def fixture_route(name):
        return json.loads((ROUTE_FIXTURES / "inputs" / f"route_{name}.json").read_text())

    ident, action, previous, selected = history
    registry = keyed_registry(tmp_path, f"k314_{seed}")
    with held_reader(registry):
        before = snap(registry)
        resolved = route_cli(registry, "resolve", "--cohort", BUILDER_INPUT)
        assert resolved.returncode == exit_code, resolved
        if not exit_code:
            state = json.loads(resolved.stdout)
            assert state["route"] == fixture_route(selected)
            assert state["decision_id"] == ident
            assert state["canary_pending"] is False
        assert snap(registry) == before

    with held_reader(registry):
        before = snap(registry)
        explained = route_cli(registry, "explain", "--decision-id", ident)
        assert explained.returncode == 0, explained
        event = json.loads(explained.stdout)
        assert event["action"] == action
        assert event["previous"] == (fixture_route(previous) if previous else None)
        assert event["selected"] == fixture_route(selected)
        if seed == "retired_incumbent":
            assert event["reason"] == "historical retired route"
        assert snap(registry) == before


def route_notification_rows(db):
    if (
        db.execute(
            "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='dev_route_notifications'"
        ).fetchone()
        is None
    ):
        return []
    return db.execute("SELECT * FROM dev_route_notifications ORDER BY decision_id").fetchall()


@pytest.mark.parametrize(
    "seed,ident,exit_code",
    [
        ("a_promoted", "K320A-R", 2),
        ("b_owner", "K320B-R", 2),
        ("c_other_canary", "K320C-R", 2),
        ("d_own_canary", "K320D-R", 0),
    ],
)
def test_k320_direct_apply_restores_only_its_own_pending_canary(tmp_path, seed, ident, exit_code):
    registry = keyed_registry(tmp_path, f"k320_{seed}")
    with held_reader(registry) as reader:
        before = snap(registry)
        notices = route_notification_rows(reader)
        result = keyed_apply(
            tmp_path, registry, "k320_restore", ident, frozen_manifest="k320_d_own_canary"
        )
        assert result.returncode == exit_code, result
        if exit_code:
            assert snap(registry) == before
        else:
            assert json.loads(result.stdout)["action"] == "canary-rollback"
            assert_keyed_delta(before, snap(registry), "k320_d_own_canary")
        assert route_notification_rows(reader) == notices


@pytest.mark.parametrize(
    "ident,seed,manifest,diagnostic",
    [
        pytest.param(
            "K320D-E", "d_e_wrong_digest", "d_e_wrong_digest", "active canary start digest", id="E"
        ),
        pytest.param(
            "K320D-F",
            "d_f_missing_applied",
            "d_f_missing_applied",
            "applied canary start trial",
            id="F",
        ),
        pytest.param(
            "K320D-G",
            "d_own_canary",
            "d_g_missing_decision",
            "canary_decision_id and canary_trial_sha256 must be supplied together; "
            "re-export the trial with dev_observe.py export-trial",
            id="G",
        ),
    ],
)
def test_k320_direct_apply_refuses_invalid_start_binding(
    tmp_path, ident, seed, manifest, diagnostic
):
    registry = keyed_registry(tmp_path, f"k320_{seed}")
    with held_reader(registry) as reader:
        before = snap(registry)
        notices = route_notification_rows(reader)
        result = keyed_apply(
            tmp_path, registry, "k320_restore", ident, frozen_manifest=f"k320_{manifest}"
        )
        assert result.returncode == 2, result
        assert snap(registry) == before
        assert route_notification_rows(reader) == notices
        assert diagnostic in result.stderr, result


def test_k320_direct_apply_refuses_start_digest_applied_to_another_decision(tmp_path):
    registry = keyed_registry(tmp_path, "k320_d_own_canary")
    with closing(sqlite3.connect(registry)) as writer, writer:
        writer.execute(
            "UPDATE applied_trials SET decision_id='K320D-O0' WHERE decision_id='K320D-C'"
        )
    with held_reader(registry):
        before = snap(registry)
        result = keyed_apply(
            tmp_path, registry, "k320_restore", "K320D-H", frozen_manifest="k320_d_own_canary"
        )
        assert result.returncode == 2, result
        assert "does not match the applied canary start trial" in result.stderr, result
        assert snap(registry) == before


def test_k320_direct_apply_refuses_manifest_with_only_canary_decision(tmp_path):
    registry = keyed_registry(tmp_path, "k320_d_own_canary")
    with held_reader(registry):
        before = snap(registry)
        result = keyed_apply(
            tmp_path, registry, "k320_restore", "K320D-I", canary_decision="K320D-C"
        )
        assert result.returncode == 2, result
        assert (
            "canary_decision_id and canary_trial_sha256 must be supplied together; "
            "re-export the trial with dev_observe.py export-trial"
        ) in result.stderr, result
        assert snap(registry) == before


def test_restore_rejects_foreign_same_route_canary(tmp_path):
    registry = keyed_registry(tmp_path)
    failed = json.loads((ROUTE_FIXTURES / "trials" / "k320_restore.json").read_text())
    start = {**failed, "high_escape": False}
    first = evidence_bundle(tmp_path / "start-a", start)
    assert apply_trial(*first, registry, "A-CANARY") == "canary-start"
    rollback_route(registry, BUILDER_INPUT, "CANCEL-A", "close first trial")
    start["baseline"][0]["accepted_seconds"] += 1
    second = evidence_bundle(tmp_path / "start-b", start)
    assert apply_trial(*second, registry, "B-CANARY") == "canary-start"

    with held_reader(registry):
        before = snap(registry)
        result = keyed_apply(tmp_path / "failed-a", registry, "k320_restore", "A-RESTORE")
        assert result.returncode == 2, result
        assert snap(registry) == before
        bound_a = keyed_apply(
            tmp_path / "bound-a",
            registry,
            "k320_restore",
            "A-RESTORE",
            canary_decision="A-CANARY",
            canary_digest=hashlib.sha256(first[0].read_bytes()).hexdigest(),
        )
        assert bound_a.returncode == 2 and "active canary decision" in bound_a.stderr, bound_a
        assert snap(registry) == before

        failed_b = {**start, "high_escape": True}
        bundle = evidence_bundle(
            tmp_path / "failed-b",
            failed_b,
            canary_decision="B-CANARY",
            canary_digest=hashlib.sha256(second[0].read_bytes()).hexdigest(),
        )
        assert apply_trial(*bundle, registry, "B-RESTORE") == "canary-rollback"
        assert (
            resolve_route(registry, Trial.model_validate(failed_b).cohort)["canary_pending"]
            is False
        )
