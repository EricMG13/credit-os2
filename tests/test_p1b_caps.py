"""C2 cap checks against the owner-approved USD 20 to USD 15 Lite example."""

import os
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from test_cpos_launch import context_file, issuer_folder
from test_run_start_scheduler import answers_for, upload

from deploy_workflow.inbox import runs, startup
from deploy_workflow.inbox import scheduler as scheduler_module
from deploy_workflow.inbox.scheduler import Scheduler, Settings
from deploy_workflow.owners.cpos_launch import LaunchCostRefused, LaunchRefused, prepare, run_cap
from deploy_workflow.run_start import submissions
from deploy_workflow.run_start.submissions import CapChanged, custom_cap_ok
from deploy_workflow.storage_core.caps import (
    RULED_CAPS_USD,
    CapResolutionError,
    admitted_run_ceiling,
    new_run_cap,
    new_run_caps_map,
)
from deploy_workflow.storage_core.host_private import HOST_PRIVATE_FILE, open_host_private
from deploy_workflow.storage_core.protocols import StoreError

LITE = "lite_credit_assessment"


@pytest.fixture
def private_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    if os.name == "nt":
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    folder = tmp_path / "private"
    with closing(open_host_private(folder)):
        pass
    return folder


def _set_cap(folder: Path, value_json: str) -> None:
    with closing(open_host_private(folder)) as db, db:
        db.execute(
            "INSERT INTO adm_settings(key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            (f"cap_usd.{LITE}", value_json, "2026-12-23T00:00:00Z"),
        )


def test_operational_cap_affects_intake_and_preserves_admitted_runs(private_dir: Path) -> None:
    assert new_run_cap(LITE, host_private_dir=private_dir) == Decimal(20)
    _set_cap(private_dir, '"20"')
    assert new_run_cap(LITE, host_private_dir=private_dir) == Decimal(20)
    _set_cap(private_dir, "15")
    assert new_run_cap(LITE, host_private_dir=private_dir) == Decimal(15)
    assert new_run_caps_map(host_private_dir=private_dir)[LITE] == Decimal(15)
    assert new_run_cap(LITE) == Decimal(20)
    assert admitted_run_ceiling(20, LITE) == Decimal(20)
    assert RULED_CAPS_USD[LITE] == 20
    assert admitted_run_ceiling(25, LITE) == Decimal(20)

    pinned = runs.Record("r1", LITE, "Acme", "queued", "t", cap="20")
    assert runs.cap_of(pinned) == Decimal(20)
    assert run_cap(LITE, Decimal(20)) == Decimal(20)
    assert run_cap(LITE, None) == Decimal(20)
    with pytest.raises(LaunchRefused, match="above the"):
        run_cap(LITE, Decimal(25))


@pytest.mark.parametrize("setting", ["25", '"25"', "0.99", '"NaN"', '"bad"', "true", "null", "[]"])
def test_invalid_settings_refuse_new_runs(private_dir: Path, setting: str) -> None:
    _set_cap(private_dir, setting)
    with pytest.raises(CapResolutionError):
        new_run_cap(LITE, host_private_dir=private_dir)
    assert admitted_run_ceiling(20, LITE) == Decimal(20)


@pytest.mark.parametrize("pin", [Decimal("0.99"), Decimal("NaN"), Decimal("Infinity")])
def test_admitted_caps_require_a_finite_amount_at_least_one(pin: Decimal) -> None:
    with pytest.raises(ValueError):
        admitted_run_ceiling(pin, LITE)


def test_sub_dollar_caps_are_launch_cost_refusals(tmp_path: Path) -> None:
    with pytest.raises(LaunchCostRefused, match="--cap.*at least USD 1"):
        run_cap(LITE, Decimal("0.01"))
    out = tmp_path / "run"
    with pytest.raises(LaunchCostRefused, match="--cap.*at least USD 1"):
        prepare(
            context_file(tmp_path, LITE),
            issuer_folder(tmp_path),
            out,
            config="sol-medium",
            cap="0.01",
            modules=("CP-0", "CP-1"),
        )
    assert not out.exists()


def test_read_only_open_refuses_missing_private_database(private_dir: Path) -> None:
    path = private_dir / HOST_PRIVATE_FILE
    path.unlink()
    with pytest.raises(StoreError):
        open_host_private(private_dir, read_only=True)
    assert not path.exists()


def test_fallback_caps_apply_only_without_a_host_store(private_dir: Path) -> None:
    fallback = {LITE: Decimal(18)}
    assert new_run_cap(LITE, fallback_caps=fallback) == Decimal(18)
    assert new_run_cap(LITE, host_private_dir=private_dir, fallback_caps=fallback) == Decimal(20)
    _set_cap(private_dir, "21")
    with pytest.raises(CapResolutionError, match="ruled bounds"):
        new_run_cap(LITE, host_private_dir=private_dir, fallback_caps=fallback)


def test_offline_summary_and_submit_use_the_local_cap_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = {**submissions.PATHWAY_CAP_USD, "credit_snapshot": Decimal(25)}
    monkeypatch.setattr(scheduler_module, "PATHWAY_CAP_USD", changed)
    monkeypatch.setattr(submissions, "PATHWAY_CAP_USD", changed)
    scheduler = Scheduler(Settings(tmp_path, copilot_models=None, publish_on_start=False))
    try:
        sid = upload(tmp_path)
        answers = answers_for(modules=["CP-0", "CP-1"])
        issued = scheduler.issue_summary(sid, answers)
        assert issued["error"] == "", issued["error"]
        assert issued["cap"] == "25"
        assert scheduler.submit(sid, answers, issued["digest"]).cap == "25"
    finally:
        scheduler.close()


@pytest.mark.parametrize("damage", ["missing", "corrupt", "missing_table", "unreadable"])
def test_unreadable_store_refuses_new_runs(private_dir: Path, damage: str) -> None:
    path = private_dir / HOST_PRIVATE_FILE
    if damage == "missing_table":
        with closing(open_host_private(private_dir)) as db, db:
            db.execute("DROP TABLE adm_settings")
    else:
        path.unlink()
        if damage == "corrupt":
            path.write_bytes(b"not a SQLite database")
            path.chmod(0o600)
        elif damage == "unreadable":
            path.mkdir()  # A directory cannot stand in for the private database file.
    with pytest.raises(CapResolutionError):
        new_run_cap(LITE, host_private_dir=private_dir)
    if damage == "missing":
        assert not path.exists()


def test_new_cap_refuses_a_private_store_in_the_shared_root(private_dir: Path) -> None:
    with pytest.raises(CapResolutionError):
        new_run_cap(LITE, host_private_dir=private_dir, shared_root=private_dir.parent)


@pytest.mark.parametrize(
    ("pin", "approved"),
    [("1", True), ("50", True), ("51", False), ("01", False), ("1.0", False), ("0", False)],
)
def test_custom_pins_use_the_ruled_ceiling(pin: str, approved: bool, private_dir: Path) -> None:
    with closing(open_host_private(private_dir)) as db, db:
        db.execute(
            "INSERT INTO adm_settings(key, value_json, updated_at) VALUES (?, ?, ?)",
            ("cap_usd.custom", "15", "2026-12-23T00:00:00Z"),
        )
    assert new_run_cap("custom", host_private_dir=private_dir) == Decimal(15)
    assert custom_cap_ok(pin) == approved


def test_startup_checks_resolved_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    startup.check_launchable(startup.STANDING_RULING)
    caps = {**new_run_caps_map(), LITE: Decimal(25)}
    monkeypatch.setattr(startup, "new_run_caps_map", lambda: caps)
    with pytest.raises(startup.StartupRefused, match="above the ruled USD 20"):
        startup.check_launchable(startup.STANDING_RULING)


def test_submit_binds_caps_and_queue_replays_the_pinned_digest(
    tmp_path: Path, private_dir: Path
) -> None:
    root = tmp_path / "shared"
    scheduler = Scheduler(
        Settings(root, copilot_models=None, publish_on_start=False, host_private_dir=private_dir)
    )
    try:
        answers = answers_for(modules=["CP-0", "CP-1"])
        answers["context"]["run"]["pathway"] = LITE
        sid = upload(root)
        first = scheduler.issue_summary(sid, answers)
        assert first["error"] == ""
        assert first["cap"] == "20"
        _set_cap(private_dir, "15")
        with pytest.raises(CapChanged):
            scheduler.submit(sid, answers, first["digest"])
        second = scheduler.issue_summary(sid, answers)
        assert second["error"] == ""
        assert second["cap"] == "15"
        assert first["digest"] != second["digest"]
        queued = scheduler.submit(sid, answers, second["digest"])
        assert queued.cap == "15"

        _set_cap(private_dir, "12")
        drop = scheduler.layout.drops / queued.id
        assert scheduler._submission_approval_digest(queued, drop) == queued.digest
        assert scheduler._submission_approval_digest(replace(queued, cap="12"), drop) != (
            queued.digest
        )
        (private_dir / HOST_PRIVATE_FILE).unlink()
        assert scheduler._submission_approval_digest(queued, drop) == queued.digest
        assert runs.cap_of(queued) == Decimal(15)
        assert scheduler.submit(sid, answers, second["digest"]).id == queued.id
    finally:
        scheduler.close()
