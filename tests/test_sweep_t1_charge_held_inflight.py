"""T1-Q01 (owner D99, D100): charge-held while a metered request is still in flight."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sqlite3
from collections.abc import Callable
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

import pytest

from tools import dev_ledger as L
from tools import dev_meter
from tools.dev_meter import Price
from tools.dev_meter_gateway import GatewayConfig, _usage_cost, handle_responses


def ns(**kw: object) -> argparse.Namespace:
    return argparse.Namespace(**kw)


def quiet(
    fn: Callable[[sqlite3.Connection, argparse.Namespace], None],
    db: sqlite3.Connection,
    args: argparse.Namespace,
) -> str:
    out = io.StringIO()
    with redirect_stdout(out):
        fn(db, args)
    return out.getvalue()


def setup(tmp: Path) -> tuple[sqlite3.Connection, Path, GatewayConfig]:
    path = tmp / "dev.sqlite"
    policy = tmp / "p.json"
    policy.write_text(
        json.dumps(
            {
                "client": "openchamber",
                "provider": "openai",
                "model": "gpt-test",
                "effort": "high",
                "input_usd_per_million": 1000,
                "output_usd_per_million": 1000,
                "max_output_tokens": 100,
                "max_input_tokens": 10000,
                "approved_data": "synthetic-only",
                "admission": "responses-v1",
            },
            sort_keys=True,
        )
    )
    shown = hashlib.sha256(policy.read_bytes()).hexdigest()
    db = L.connect(path)
    quiet(L.start_run, db, ns(run="r", spec="s", plan="p", cap=5000, workers=1))
    quiet(
        L.add_metered_policy,
        db,
        ns(run="r", policy=policy, shown_policy=shown, client="openchamber"),
    )
    quiet(
        L.launch_run,
        db,
        ns(run="r", id="a1", expected_revision=1, reserve=1000, spec="s", plan="p", role="builder"),
    )
    cfg = GatewayConfig(db=path, run="r", attempt="a1", upstream="https://u.invalid", api_key="k")
    return db, path, cfg


def owner_charge(path: Path) -> None:
    owner = L.connect(path)
    quiet(L.charge_held, owner, ns(run="r", id="a1", reason="stuck attempt"))
    owner.close()


def request_row(db: sqlite3.Connection) -> sqlite3.Row:
    row: sqlite3.Row = db.execute(
        "SELECT max_cost, actual, accounted_for FROM metered_requests"
    ).fetchone()
    return row


def test_overrun_after_charge_raises_booked_to_reported(tmp_path: Path) -> None:
    db, path, cfg = setup(tmp_path)
    reported = _usage_cost(Price(1000, 1000), 20000, 100)

    def forward(url: str, headers: Any, body: Any) -> tuple[int, Any]:
        owner_charge(path)
        return 200, {"id": "resp_1", "usage": {"input_tokens": 20000, "output_tokens": 100}}

    status, _ = handle_responses(cfg, {"model": "gpt-test", "input": "big"}, forward=forward)
    row = request_row(db)
    assert status == 200
    assert row["actual"] == reported > row["max_cost"]
    assert row["accounted_for"] == 1
    assert db.execute("SELECT count(*) FROM events WHERE kind='overrun'").fetchone()[0] == 1


def test_settlement_below_hold_after_charge_returns_response(tmp_path: Path) -> None:
    db, path, cfg = setup(tmp_path)

    def forward(url: str, headers: Any, body: Any) -> tuple[int, Any]:
        owner_charge(path)
        return 200, {"id": "resp_2", "usage": {"input_tokens": 10, "output_tokens": 10}}

    status, data = handle_responses(cfg, {"model": "gpt-test", "input": "small"}, forward=forward)
    row = request_row(db)
    assert status == 200
    assert data["id"] == "resp_2"
    assert row["actual"] == row["max_cost"]


def test_overrun_after_charge_and_settle_raises_attempt_settled(tmp_path: Path) -> None:
    db, path, cfg = setup(tmp_path)
    reported = _usage_cost(Price(1000, 1000), 20000, 100)
    seen: dict[str, int] = {}

    def forward(url: str, headers: Any, body: Any) -> tuple[int, Any]:
        owner_charge(path)
        owner = L.connect(path)
        seen["max_cost"] = int(request_row(owner)["max_cost"])
        quiet(L.settle_run, owner, ns(run="r", id="a1", actual=seen["max_cost"] + 5))
        owner.close()
        return 200, {"id": "resp_3", "usage": {"input_tokens": 20000, "output_tokens": 100}}

    status, _ = handle_responses(cfg, {"model": "gpt-test", "input": "big"}, forward=forward)
    assert status == 200
    settled = db.execute("SELECT settled FROM attempts WHERE id='a1'").fetchone()[0]
    assert settled == seen["max_cost"] + 5 + (reported - seen["max_cost"])
    assert request_row(db)["actual"] == reported


def test_after_charge_flag_keeps_conflict_guard_for_provider_settled_row(tmp_path: Path) -> None:
    db, _, _ = setup(tmp_path)
    max_cost = 1000
    db.execute(
        "INSERT INTO metered_requests(run, attempt, request_id, admitted, max_cost) "
        "VALUES('r','a1','q1',0,?)",
        (max_cost,),
    )
    db.commit()
    dev_meter.settle_request(db, "r", "a1", "q1", 600)
    with pytest.raises(ValueError, match="conflicting settlement"):
        dev_meter.settle_request_after_charge(db, "r", "a1", "q1", 500)
    assert (
        db.execute("SELECT actual FROM metered_requests WHERE request_id='q1'").fetchone()[0] == 600
    )


def test_overrun_event_cannot_raise_twice(tmp_path: Path) -> None:
    db, path, _ = setup(tmp_path)
    reported = _usage_cost(Price(1000, 1000), 20000, 100)
    db.execute(
        "INSERT INTO metered_requests(run, attempt, request_id, admitted, max_cost) "
        "VALUES('r','a1','q1',0,?)",
        (5,),
    )
    db.commit()
    owner_charge(path)
    quiet(L.settle_run, db, ns(run="r", id="a1", actual=5))
    L.record_overrun(db, "r", "a1", "q1", reported)
    booked = db.execute("SELECT actual FROM metered_requests WHERE request_id='q1'").fetchone()[0]
    settled = db.execute("SELECT settled FROM attempts WHERE id='a1'").fetchone()[0]
    assert booked == reported
    assert settled == 5 + (reported - 5)
    with pytest.raises(sqlite3.IntegrityError):
        L.record_overrun(db, "r", "a1", "q1", reported + 100)
    assert (
        db.execute("SELECT actual FROM metered_requests WHERE request_id='q1'").fetchone()[0]
        == booked
    )
    assert db.execute("SELECT settled FROM attempts WHERE id='a1'").fetchone()[0] == settled


def _late_cost_on_accepted(tmp: Path, via_attempt: bool) -> tuple[sqlite3.Connection, int, int]:
    db, path, _ = setup(tmp)
    max_cost, reported = 11, 21
    dev_meter.reserve(db, "r", "a1", "q1", max_cost=max_cost)
    owner_charge(path)
    if via_attempt:
        dev_meter.settle_attempt(db, "r", "a1")
    else:
        quiet(L.settle_run, db, ns(run="r", id="a1", actual=max_cost))
    quiet(L.accept_run, db, ns(run="r", id="a1", expected_revision=1))
    assert db.execute("SELECT state FROM attempts WHERE id='a1'").fetchone()[0] == "accepted"
    L.record_overrun(db, "r", "a1", "q1", reported)
    return db, max_cost, reported


def test_late_cost_raises_accepted_attempt_settled(tmp_path: Path) -> None:
    db, max_cost, reported = _late_cost_on_accepted(tmp_path, via_attempt=False)
    assert db.execute("SELECT settled FROM attempts WHERE id='a1'").fetchone()[0] == (
        max_cost + (reported - max_cost)
    )
    assert request_row(db)["actual"] == reported
    assert L.committed_spend(db, "r") >= reported


def test_late_cost_keeps_settlement_record_and_attempt_equal(tmp_path: Path) -> None:
    db, _, reported = _late_cost_on_accepted(tmp_path, via_attempt=True)
    settled = db.execute("SELECT settled FROM attempts WHERE id='a1'").fetchone()[0]
    recorded = db.execute("SELECT actual FROM attempt_settlements WHERE attempt='a1'").fetchone()[0]
    assert settled == recorded == reported
    assert request_row(db)["actual"] == reported
