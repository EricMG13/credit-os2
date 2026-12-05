"""Offline RV pin boundary and launch/resume checks."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
from test_changes import two_priors
from test_cp8_rv_pin_answer_key import _seed_market_db

from deploy_workflow import rv_history_pin as rv
from deploy_workflow.owners import cpos_history, cpos_launch
from deploy_workflow.owners.cpos import HandoffPlan

_CUTOFF = date(2026, 9, 30)


@pytest.mark.parametrize("has_db", [False, True])
def test_absent_history_yields_gaps_without_creating_a_store(tmp_path: Path, has_db: bool) -> None:
    market = tmp_path / "market.sqlite"
    if has_db:
        with closing(sqlite3.connect(market)) as db:
            db.execute("CREATE TABLE unrelated (id INTEGER)")
    request = rv.PinRequest("run", _CUTOFF, (("prior", _CUTOFF),))
    pins = rv.pin_run_rv_snapshots(market, tmp_path / "run", request)
    assert [pin.gap for pin in pins] == ["No stored RV snapshot in window for 2026-09-30"] * 2
    assert market.exists() == has_db
    assert not (tmp_path / "run").exists()


def test_symlink_paths_are_refused(tmp_path: Path) -> None:
    market = tmp_path / "market.sqlite"
    market.symlink_to(tmp_path / "missing.sqlite")
    request = rv.PinRequest("run", _CUTOFF)
    with pytest.raises(ValueError, match="market store must not be a symlink"):
        rv.pin_run_rv_snapshots(market, tmp_path, request)
    market.unlink()
    (tmp_path / "inputs").symlink_to(tmp_path / "historical", target_is_directory=True)
    with pytest.raises(ValueError, match="inputs must not be symlinks"):
        rv.pin_run_rv_snapshots(market, tmp_path, request)


@pytest.mark.parametrize(
    ("prior_count", "window", "message"), [(26, 7, "25 priors"), (0, -1, "window_days")]
)
def test_pin_request_bounds(tmp_path: Path, prior_count: int, window: int, message: str) -> None:
    request = rv.PinRequest("run", _CUTOFF, (("prior", _CUTOFF),) * prior_count, window_days=window)
    with pytest.raises(ValueError, match=message):
        rv.pin_run_rv_snapshots(tmp_path / "market.sqlite", tmp_path, request)


def test_stale_conflicted_and_invalid_quotes_do_not_displace_a_valid_snapshot(
    tmp_path: Path,
) -> None:
    market = _seed_market_db(tmp_path / "market.sqlite")
    with closing(sqlite3.connect(market)) as db, db:
        db.execute("UPDATE rv_snapshots SET date_source = 'workbook_cell'")
        db.execute("UPDATE rv_history_instruments SET identity_kind = 'id_conflict'")
        db.execute("""UPDATE rv_history_instruments SET identity_kind = 'figi',
            quote_date = '2026-09-22' WHERE tranche_key = 'figi:BBG000LOOK01'""")
        db.execute("""UPDATE rv_history_instruments SET identity_kind = 'figi',
            quote_date = '2026-09-31' WHERE workbook_as_of_date = '2026-09-30'""")
        db.execute("""UPDATE rv_history_instruments SET identity_kind = 'figi',
            quote_date = '2026-09-23', borrower_name = NULL, company = ' Alpha Corp '
            WHERE workbook_as_of_date = '2026-09-28' AND tranche_key = 'figi:BBG000BLNNH6'""")
    priors = (("../prior", _CUTOFF), ("prior", _CUTOFF), ("prior", _CUTOFF))
    request = rv.PinRequest("run", _CUTOFF, priors, (" alpha CORP ",))
    pins = rv.pin_run_rv_snapshots(market, tmp_path, request)
    assert len({pin.path for pin in pins}) == 4
    assert [pin.selected_snapshot_date for pin in pins] == ["2026-09-28"] * 4
    assert [pin.max_quote_date for pin in pins] == ["2026-09-23"] * 4
    for pin in pins:
        body = json.loads((tmp_path / str(pin.path)).read_bytes())
        assert [tranche["trancheKey"] for tranche in body["tranches"]] == ["figi:BBG000BLNNH6"]
        assert body["sourceWorkbookSha256"] == "sha-sep28"
        payload_hash = body.pop("contentSha256")
        payload = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        assert payload_hash == hashlib.sha256(payload).hexdigest()
    assert rv.pin_run_rv_snapshots(market, tmp_path, request) == pins


def test_durable_tranches_are_ordered_and_market_bytes_are_preserved(tmp_path: Path) -> None:
    market = _seed_market_db(tmp_path / "market ? history.sqlite")
    with closing(sqlite3.connect(market)) as db, db:
        db.executemany(
            """INSERT INTO rv_history_instruments VALUES
            ('2026-09-28', ?, 'bloomberg', 'Alpha Corp', NULL, 'USD', 'B2', 15,
            '{"Mid YTM":"6.50"}', 'sig', ?, ?)""",
            [("bloomberg:z", "2026-09-30", 1), ("bloomberg:a", "2026-09-29", 2)],
        )
    before = market.read_bytes()
    request = rv.PinRequest("run", _CUTOFF, issuer_names=("Alpha Corp",))
    (pin,) = rv.pin_run_rv_snapshots(market, tmp_path, request)
    assert pin.max_quote_date == "2026-09-30"
    body = json.loads((tmp_path / str(pin.path)).read_bytes())
    assert [row["trancheKey"] for row in body["tranches"]] == [
        "bloomberg:z",
        "figi:BBG000BLNNH6",
        "bloomberg:a",
    ]
    assert body["tranches"][0]["metrics"] == {"Mid YTM": "6.50"}
    (unmatched,) = rv.pin_run_rv_snapshots(market, tmp_path, rv.PinRequest("run", _CUTOFF))
    assert unmatched.gap == "No stored RV snapshot in window for 2026-09-30"
    assert market.read_bytes() == before


def test_manifest_and_verifier_refuse_traversal_and_artifact_symlinks(tmp_path: Path) -> None:
    market = _seed_market_db(tmp_path / "market.sqlite")
    request = rv.PinRequest("run", _CUTOFF, issuer_names=("Alpha Corp",))
    (pin,) = rv.pin_run_rv_snapshots(market, tmp_path, request)
    traversal = "inputs/../rv_snapshot_current_2026-09-30.json"
    with pytest.raises(ValueError, match="rv_snapshot"):
        rv.RvSnapshotPin.model_validate({**pin.model_dump(), "path": traversal})
    with pytest.raises(ValueError, match="rv_snapshot"):
        rv.verify_pinned_rv_snapshots(tmp_path, [pin.model_copy(update={"path": traversal})])
    target = tmp_path / str(pin.path)
    copy = target.with_name("copy.json")
    target.rename(copy)
    target.symlink_to(copy)
    with pytest.raises(ValueError, match="rv_snapshot"):
        rv.verify_pinned_rv_snapshots(tmp_path, [pin])


def test_opt_in_pins_two_priors_and_resume_reuses_manifest_without_market_db(
    tmp_path: Path,
) -> None:
    workspace, context, folder = two_priors(tmp_path)
    directory = workspace / "runs/current"
    market = _seed_market_db(workspace / "_engine/market.sqlite")
    days = ("2024-09-30", "2024-12-31", "2025-03-31")
    started = cpos_launch.prepare(context, folder, directory, config="sol-medium", cap="15")
    assert "rv_snapshot_pins" not in started.plan.model_dump()
    assert not list((directory / "inputs").glob("rv_snapshot_*.json"))
    with closing(sqlite3.connect(market)) as db, db:
        db.executemany(
            "INSERT INTO rv_snapshots VALUES (?, 'workbook_cell', 'hash', '', 'two_tab_v2')",
            [(day,) for day in days],
        )
        db.executemany(
            """INSERT INTO rv_history_instruments VALUES
            (?, 'bloomberg:key', 'bloomberg', ?, NULL, 'USD', NULL, NULL, '{}', 'sig', ?, 1)""",
            [(day, started.plan.run.issuer_name, day) for day in days],
        )
    pins = cpos_launch.pin_rv_history_for_plan(market, directory, started.plan)
    assert [(pin.role, pin.folder, pin.selected_snapshot_date) for pin in pins] == [
        ("current", "current", "2025-03-31"),
        ("prior", "older", "2024-09-30"),
        ("prior", "newer", "2024-12-31"),
    ]
    plan = started.plan.model_copy(update={"rv_snapshot_pins": pins})
    started.manifest.write_text(plan.model_dump_json(indent=2))
    loaded = HandoffPlan.model_validate_json(started.manifest.read_bytes())
    assert loaded.sources == started.plan.sources
    market.unlink()
    assert cpos_history.from_plan(directory, loaded).rv_snapshot_pins == pins
    resumed = cpos_launch.prepare(context, folder, directory, config="sol-medium", cap="15")
    assert resumed.plan == loaded
    context_sha = hashlib.sha256(context.read_bytes()).hexdigest()
    approval = cpos_history.store_approved(workspace, directory, loaded, context_sha)
    new_run = cpos_launch.prepare(
        context,
        folder,
        workspace / "runs/other",
        config="sol-medium",
        cap="15",
        approved_history=approval,
    )
    assert new_run.plan.prior_runs == loaded.prior_runs
    assert new_run.plan.rv_snapshot_pins == ()
    (directory / str(pins[-1].path)).unlink()
    with pytest.raises(cpos_launch.LaunchRefused, match="rv_snapshot"):
        cpos_launch.prepare(context, folder, directory, config="sol-medium", cap="15")
