"""T1-Q01 (owner D79): charge-held is the owner's exit for an unknown-usage metered hold."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import redirect_stdout
from pathlib import Path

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


@pytest.fixture
def held(tmp_path: Path) -> Iterator[tuple[sqlite3.Connection, int, str]]:
    """A run whose only attempt holds one unaccounted request after an upstream 429."""
    path = tmp_path / "dev.sqlite"
    policy = tmp_path / "p.json"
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

    def rate_limited(
        url: str, headers: dict[str, str], body: dict[str, object]
    ) -> tuple[int, None]:
        return 429, None

    cfg = GatewayConfig(db=path, run="r", attempt="a1", upstream="https://u.invalid", api_key="k")
    status, _ = handle_responses(cfg, {"model": "gpt-test", "input": "hi"}, forward=rate_limited)
    assert status == 502
    row = db.execute("SELECT request_id, max_cost FROM metered_requests").fetchone()
    yield db, int(row["max_cost"]), str(row["request_id"])
    db.close()


def charge(db: sqlite3.Connection, attempt: str = "a1", reason: str = "owner reviewed") -> str:
    return quiet(L.charge_held, db, ns(run="r", id=attempt, reason=reason))


def request_row(db: sqlite3.Connection) -> sqlite3.Row:
    return db.execute("SELECT actual, accounted_for FROM metered_requests").fetchone()


def test_blank_reason_refuses_and_changes_nothing(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, _, _ = held
    with pytest.raises(ValueError, match="owner's reason"):
        charge(db, reason="   ")
    row = request_row(db)
    assert row["accounted_for"] == 0 and row["actual"] is None


def test_unknown_and_settled_attempts_refuse(held: tuple[sqlite3.Connection, int, str]) -> None:
    db, _, _ = held
    with pytest.raises(ValueError):
        charge(db, attempt="nope")
    db.execute("UPDATE attempts SET state='settled' WHERE id='a1'")
    db.commit()
    with pytest.raises(ValueError):
        charge(db)
    assert request_row(db)["accounted_for"] == 0


def test_charge_accounts_full_hold_and_records_event(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, max_cost, request_id = held
    out = json.loads(charge(db, reason="429 may have billed"))
    assert out["ok"] is True and out["charged"] == max_cost and out["attempt"] == "a1"
    row = request_row(db)
    assert row["accounted_for"] == 1 and row["actual"] == max_cost
    ev = db.execute("SELECT kind, result FROM events WHERE id='charge-held:a1'").fetchone()
    assert ev["kind"] == "charge-held"
    payload = json.loads(ev["result"])
    assert payload["reason"] == "429 may have billed"
    assert payload["total"] == max_cost
    assert request_id in json.dumps(payload)


def test_settle_below_accounted_refuses_then_frees_worker_slot(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, max_cost, _ = held
    charge(db)
    with pytest.raises(ValueError, match="below the accounted"):
        quiet(L.settle_run, db, ns(run="r", id="a1", actual=max_cost - 1))
    quiet(L.settle_run, db, ns(run="r", id="a1", actual=max_cost))
    quiet(
        L.launch_run,
        db,
        ns(run="r", id="a2", expected_revision=1, reserve=0, spec="s", plan="p", role="builder"),
    )
    assert db.execute("SELECT state FROM attempts WHERE id='a2'").fetchone()[0] == "active"


def test_second_charge_refuses(held: tuple[sqlite3.Connection, int, str]) -> None:
    db, max_cost, _ = held
    charge(db)
    with pytest.raises(ValueError):
        charge(db)
    assert request_row(db)["actual"] == max_cost


def test_late_real_settlement_cannot_lower_the_charge(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, max_cost, request_id = held
    charge(db)
    with pytest.raises(ValueError, match="conflicting settlement"):
        dev_meter.settle_request(db, "r", "a1", request_id, 0)
    assert request_row(db)["actual"] == max_cost


def rate_limited(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, None]:
    return 429, None


def test_second_unknown_usage_request_is_chargeable_and_settles(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, max_cost, _ = held
    charge(db, reason="first 429")
    cfg = GatewayConfig(
        db=Path(db.execute("PRAGMA database_list").fetchone()[2]),
        run="r",
        attempt="a1",
        upstream="https://u.invalid",
        api_key="k",
    )
    status, _ = handle_responses(cfg, {"model": "gpt-test", "input": "again"}, forward=rate_limited)
    assert status == 502
    with pytest.raises(ValueError, match="charge-held"):
        quiet(L.settle_run, db, ns(run="r", id="a1", actual=2 * max_cost))
    out = json.loads(charge(db, reason="second 429"))
    assert out["charged"] == max_cost
    events = db.execute("SELECT id FROM events WHERE kind='charge-held'").fetchall()
    assert len({e["id"] for e in events}) == 2
    quiet(L.settle_run, db, ns(run="r", id="a1", actual=2 * max_cost))
    quiet(
        L.launch_run,
        db,
        ns(run="r", id="a2", expected_revision=1, reserve=0, spec="s", plan="p", role="builder"),
    )
    assert db.execute("SELECT state FROM attempts WHERE id='a2'").fetchone()[0] == "active"


def test_overrun_is_charged_at_the_reported_cost(
    held: tuple[sqlite3.Connection, int, str],
) -> None:
    db, max_cost, request_id = held
    path = Path(db.execute("PRAGMA database_list").fetchone()[2])
    cfg = GatewayConfig(db=path, run="r", attempt="a1", upstream="https://u.invalid", api_key="k")
    usage = {"input_tokens": 20000, "output_tokens": 100}
    reported = _usage_cost(Price(1000, 1000), 20000, 100)  # as the L1 probe's set-up
    assert reported > max_cost

    def over(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, {"id": "resp_1", "usage": usage}

    # a fresh request id: the fixture's own request stays held at max_cost
    status, _ = handle_responses(cfg, {"model": "gpt-test", "input": "big"}, forward=over)
    assert status == 200
    rows = db.execute("SELECT request_id, actual, accounted_for FROM metered_requests").fetchall()
    overrun = next(r for r in rows if r["request_id"] != request_id)
    assert overrun["accounted_for"] == 0 and overrun["actual"] is None
    out = json.loads(charge(db, reason="overrun"))
    assert out["charged"] == max_cost + reported
