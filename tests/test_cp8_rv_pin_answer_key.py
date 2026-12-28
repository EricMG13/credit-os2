"""Independent frozen answer key for PR 6E: CP-8 Optional Hash-Pinned RV Snapshots."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from deploy_workflow import rv_history_pin as pin_mod
from deploy_workflow.owners import cpos_history, cpos_launch

_SCHEMA = (
    """CREATE TABLE rv_snapshots (workbook_as_of_date TEXT PRIMARY KEY,
        date_source TEXT NOT NULL, content_sha256 TEXT NOT NULL, read_at TEXT NOT NULL,
        schema_version TEXT NOT NULL)""",
    """CREATE TABLE rv_history_instruments (
        workbook_as_of_date TEXT NOT NULL, tranche_key TEXT NOT NULL, identity_kind TEXT NOT NULL,
        borrower_name TEXT, company TEXT, currency TEXT, composite_rating TEXT,
        composite_rank INTEGER, metrics_json TEXT NOT NULL, tranche_sig TEXT NOT NULL,
        quote_date TEXT NOT NULL, seniority_rank INTEGER NOT NULL DEFAULT 99,
        PRIMARY KEY (workbook_as_of_date, tranche_key))""",
)


def _seed_market_db(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        for stmt in _SCHEMA:
            db.execute(stmt)
        db.executemany(
            "INSERT INTO rv_snapshots VALUES (?, ?, ?, ?, ?)",
            [
                ("2026-09-28", "workbook_cell", "sha-sep28", "2026-09-28T18:00:00Z", "two_tab_v2"),
                ("2026-09-30", "read_time", "sha-rt30", "2026-09-30T18:00:00Z", "two_tab_v2"),
                ("2026-11-27", "workbook_cell", "sha-nov27", "2026-11-27T18:00:00Z", "two_tab_v2"),
                ("2026-12-12", "workbook_cell", "sha-dec12", "2026-12-12T18:00:00Z", "two_tab_v2"),
            ],
        )
        db.executemany(
            "INSERT INTO rv_history_instruments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "2026-09-28",
                    "figi:BBG000BLNNH6",
                    "figi",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "320", "Mid YTM": "6.25"}),
                    "sig-1",
                    "2026-09-28",
                    1,
                ),
                (
                    "2026-09-28",
                    "ephemeral:deadbeef",
                    "unresolved_ephemeral",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "325"}),
                    "sig-eph",
                    "2026-09-28",
                    1,
                ),
                (
                    "2026-09-28",
                    "figi:BBG000LOOK01",
                    "figi",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "330"}),
                    "sig-look",
                    "2026-10-01",
                    2,
                ),
                (
                    "2026-09-30",
                    "figi:BBG000BLNNH6",
                    "figi",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "321"}),
                    "sig-1",
                    "2026-09-30",
                    1,
                ),
                (
                    "2026-11-27",
                    "figi:BBG000BLNNH6",
                    "figi",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "340"}),
                    "sig-1",
                    "2026-11-28",
                    1,
                ),
                (
                    "2026-12-12",
                    "figi:BBG000BLNNH6",
                    "figi",
                    "Alpha Corp",
                    "Alpha Corp",
                    "USD",
                    "B2",
                    15,
                    json.dumps({"Mid 3Y DM": "360"}),
                    "sig-1",
                    "2026-12-12",
                    1,
                ),
            ],
        )
    return path


def test_r6g_symmetric_cutoff_boundary_read_time_lookahead_and_same_as_of(tmp_path: Path) -> None:
    db_path = _seed_market_db(tmp_path / "_engine" / "market.sqlite")
    run_dir = tmp_path / "runs" / "run-cur"
    run_dir.mkdir(parents=True)

    pins = pin_mod.pin_run_rv_snapshots(
        db_path,
        run_dir,
        pin_mod.PinRequest(
            current_folder="run-cur",
            current_as_of=date(2026, 12, 5),
            prior_runs=(
                ("prior-sep-a", date(2026, 9, 30)),
                ("prior-sep-b", date(2026, 9, 30)),
                ("prior-dec5", date(2026, 12, 5)),
            ),
            issuer_names=("Alpha Corp",),
        ),
    )
    by_folder = {(p.role, p.folder): p for p in pins}

    cur = by_folder[("current", "run-cur")]
    assert cur.gap == "No stored RV snapshot in window for 2026-12-05"
    assert cur.selected_snapshot_date is None and cur.path is None

    prior_dec = by_folder[("prior", "prior-dec5")]
    assert prior_dec.gap == "No stored RV snapshot in window for 2026-12-05"
    assert prior_dec.selected_snapshot_date is None and prior_dec.path is None

    p_a, p_b = by_folder[("prior", "prior-sep-a")], by_folder[("prior", "prior-sep-b")]
    assert p_a.path is not None and p_b.path is not None and p_a.path != p_b.path
    for pin in (p_a, p_b):
        assert pin.gap is None
        assert pin.selected_snapshot_date == "2026-09-28"
        assert pin.max_quote_date == "2026-09-28"
        assert pin.path is not None and pin.content_sha256 is not None
        raw = (run_dir / pin.path).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == pin.content_sha256
        body: dict[str, Any] = json.loads(raw.decode("utf-8"))
        assert body["requestedAsOf"] == "2026-09-30"
        assert body["selectedSnapshotDate"] == "2026-09-28"
        assert body["maxQuoteDate"] == "2026-09-28"
        assert [t["trancheKey"] for t in body["tranches"]] == ["figi:BBG000BLNNH6"]


def test_resume_verifies_sha256_without_market_db_and_preserves_historical_dirs(
    tmp_path: Path,
) -> None:
    db_path = _seed_market_db(tmp_path / "_engine" / "market.sqlite")
    hist_dir = tmp_path / "runs" / "prior-sep"
    hist_dir.mkdir(parents=True)
    hist_marker = hist_dir / "delivery-1.json"
    hist_marker.write_text('{"ok": true}', encoding="utf-8")
    before_hist = sorted(p.name for p in hist_dir.rglob("*"))

    run_dir = tmp_path / "runs" / "run-new"
    run_dir.mkdir(parents=True)
    pins = pin_mod.pin_run_rv_snapshots(
        db_path,
        run_dir,
        pin_mod.PinRequest(
            current_folder="run-new",
            current_as_of=date(2026, 12, 15),
            prior_runs=(("prior-sep", date(2026, 9, 30)),),
            issuer_names=("Alpha Corp",),
        ),
    )
    assert len(pins) == 2 and all(p.gap is None and p.path is not None for p in pins)
    assert sorted(p.name for p in hist_dir.rglob("*")) == before_hist

    db_path.unlink()
    pin_mod.verify_pinned_rv_snapshots(run_dir, pins)

    cur_path = run_dir / str(pins[0].path)
    cur_path.write_bytes(cur_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="rv_snapshot"):
        pin_mod.verify_pinned_rv_snapshots(run_dir, pins)

    empty_earlier = cpos_history.EarlierInputs()
    assert "rv_snapshot_pins" not in empty_earlier.model_dump()
    assert hasattr(cpos_launch, "pin_rv_history_for_plan")
