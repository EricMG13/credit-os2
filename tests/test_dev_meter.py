"""Metered admission, transport and settlement: the frozen acceptance examples.

Each test derives its answer from the spec's hand-calculated examples (``spec.md``) and the
plan's frozen cap examples; the answer keys below are literal and are not edited.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from tools.dev_ledger import connect, start_run
from tools.dev_meter import (
    LoopbackState,
    Price,
    ResponsesError,
    cost_snapshot,
    release_hold,
    reserve,
    responses_transport,
    settle_attempt,
    settle_request,
)


def make_db(tmp_path: Path, *, cap: int = 100_000, workers: int = 2, run: str = "run-a") -> Path:
    db = tmp_path / "dev.sqlite"
    with connect(db) as conn:
        start_run(
            conn,
            __import__("argparse").Namespace(run=run, spec="s", plan="p", cap=cap, workers=workers),
        )
    return db


def add_metered_policy(
    db: Path,
    run: str = "run-a",
    model: str = "gpt-6.2-sol-ultrafast",
    effort: str = "high",
) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute(
            """INSERT INTO metered_policies VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                run,
                model,
                effort,
                "openchamber",
                "openai",
                8_000,
                12_000,
                8_000,
                64_000,
                "text-tools",
                "responses-v1",
            ),
        )


def add_attempt(db: Path, run: str = "run-a", attempt: str = "a", reserved: int = 100) -> None:
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO attempts(run,id,revision,state,reserved,settled) VALUES(?,?,?,?,?,NULL)",
            (run, attempt, 1, "active", reserved),
        )


# --- Slice 2: price and cost snapshot ---------------------------------------


def test_cost_snapshot_ceil_and_bounds() -> None:
    price = Price(input_usd_per_million=8_000, output_usd_per_million=12_000)
    minimum, maximum = cost_snapshot(
        price, 1_000, 1_000, max_input_tokens=64_000, max_output_tokens=8_000
    )
    # input 1000*8000 + output 1000*12000 = 20_000_000 nanos = 20 units
    assert minimum == 20
    # maximum from the full bounds: 64k in * 8k + 8k out * 12k -> 608 units
    assert maximum == 608
    with pytest.raises(ValueError, match="outside the approved token bound"):
        cost_snapshot(price, 0, 9_000, max_input_tokens=64_000, max_output_tokens=8_000)


# --- Accept: one request reaches the fixture under a tight project cap ------


def test_one_reservation_reaches_fixture_under_five_dollars_concurrent(tmp_path: Path) -> None:
    # Frozen example 1: at $5.00 remaining ceiling, concurrently presenting two $3.00 maximum
    # reservations admits exactly one.
    from concurrent.futures import ThreadPoolExecutor

    db = make_db(tmp_path, cap=5_000, workers=2)
    add_metered_policy(db)
    add_attempt(db, reserved=5_000)

    def attempt_reserve(rid: str) -> bool:
        with connect(db) as conn:
            try:
                reserve(conn, "run-a", "a", rid, max_cost=3_000)
                return True
            except ValueError:
                return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(attempt_reserve, ["r1", "r2"]))
    assert sum(outcomes) == 1


def test_attempt_cap_does_not_spend_another_attempts_headroom(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100, workers=2)
    add_metered_policy(db)
    add_attempt(db, attempt="a", reserved=6_000)
    add_attempt(db, attempt="b", reserved=6_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=3_000)
        reserve(conn, "run-a", "a", "r2", max_cost=3_000)
        with pytest.raises(ValueError, match="attempt ceiling reached"):
            reserve(conn, "run-a", "a", "r3", max_cost=3_000)
        # attempt b still has its own full headroom
        reserve(conn, "run-a", "b", "r4", max_cost=3_000)


# --- Settlement idempotency and hold release ---------------------------------


def test_duplicate_settlement_releases_unused_hold_exactly_once(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=2_000)
    with connect(db) as conn:
        assert settle_request(conn, "run-a", "a", "r1", 600) == 1_400
        # duplicate with the same actual is idempotent, no further change
        assert settle_request(conn, "run-a", "a", "r1", 600) == 1_400
        assert settle_attempt(conn, "run-a", "a") == 600


def test_conflicting_settlement_cannot_alter_the_original(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=2_000)
    with connect(db) as conn:
        settle_request(conn, "run-a", "a", "r1", 600)
        with pytest.raises(ValueError, match="conflicting settlement"):
            settle_request(conn, "run-a", "a", "r1", 700)
        row = conn.execute(
            "SELECT actual FROM metered_requests WHERE run='run-a' AND request_id='r1'"
        ).fetchone()
        assert row["actual"] == 600


def test_unknown_usage_keeps_its_hold_across_restart(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100_000, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=2_000)
    # Simulate a restart: a fresh connection sees the held request still unaccounted.
    with connect(db) as conn:
        held = conn.execute(
            """SELECT max_cost FROM metered_requests
               WHERE run='run-a' AND request_id='r1' AND actual IS NULL"""
        ).fetchone()
        assert held["max_cost"] == 2_000
    with connect(db) as conn:
        # The hold is retained: the attempt cannot spend that headroom twice.
        with pytest.raises(ValueError, match="attempt ceiling reached"):
            reserve(conn, "run-a", "a", "r2", max_cost=2_000)
        assert release_hold(conn, "run-a", "a", "r1") == 2_000


def test_attempt_cannot_settle_with_unaccounted_requests(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100_000, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=2_000)
    with connect(db) as conn, pytest.raises(ValueError, match="unaccounted requests"):
        settle_attempt(conn, "run-a", "a")


def test_settlement_over_the_reserved_maximum_is_refused(tmp_path: Path) -> None:
    db = make_db(tmp_path, cap=100_000, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with connect(db) as conn:
        reserve(conn, "run-a", "a", "r1", max_cost=2_000)
    with connect(db) as conn, pytest.raises(ValueError, match="exceeds the reserved maximum"):
        settle_request(conn, "run-a", "a", "r1", 2_500)


# --- Responses transport bindings -------------------------------------------


def test_responses_transport_honours_the_approved_policy(tmp_path: Path) -> None:
    captured: dict[str, object] = {}

    def fake_transport(url: str, headers: dict[str, str], body: bytes) -> bytes:
        captured["url"] = url
        captured["headers"] = headers
        captured["body"] = json.loads(body.decode())
        return json.dumps({"id": "resp-1", "output_text": "ok"}).encode()

    from tools.dev_meter import ResponsesRequest

    policy = {
        "model": "gpt-4o",
        "effort": "medium",
        "max_output_tokens": 8_000,
        "max_input_tokens": 64_000,
    }
    result = responses_transport(
        "https://api.example/v1",
        "sk-not-a-real-key",
        ResponsesRequest(
            model="gpt-4o",
            effort="medium",
            max_output_tokens=8_000,
            input=[
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": "hi"}],
                }
            ],
        ),
        transport=fake_transport,
        policy=policy,
    )
    assert result["id"] == "resp-1"
    assert captured["url"] == "https://api.example/v1/responses"
    assert captured["body"]["model"] == "gpt-4o"
    assert captured["body"]["max_output_tokens"] == 8_000
    # The key reaches only the outbound transport header, never the returned object.
    assert "sk-not-a-real-key" not in json.dumps(result)

    # A request whose effort is outside the approved policy is refused before upstream.
    with pytest.raises(ResponsesError, match="outside the approved metered policy"):
        responses_transport(
            "https://api.example/v1",
            "sk-x",
            ResponsesRequest("gpt-4o", "low", 8_000, [{"type": "x"}]),
            transport=fake_transport,
            policy=policy,
        )


# --- Loopback proof: real request -> settlement ------------------------------


def test_loopback_request_settles_and_releases_exactly_once(tmp_path: Path) -> None:
    import http.client
    from urllib.parse import urlsplit

    from tools.dev_meter import ResponsesRequest, loopback_responses, stop_loopback

    db = make_db(tmp_path, cap=100_000, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    state = LoopbackState([], [])
    base_url = loopback_responses(state)
    try:
        with connect(db) as conn:
            reserve(conn, "run-a", "a", "r1", max_cost=2_000)

        def loopback_transport(url: str, headers: dict[str, str], body: bytes) -> bytes:
            parts = urlsplit(url)
            conn = http.client.HTTPConnection(parts.hostname, parts.port)
            conn.request("POST", parts.path, body=body, headers=headers)
            reply = conn.getresponse()
            data = reply.read()
            conn.close()
            return data

        from tools.dev_meter import responses_transport

        result = responses_transport(
            base_url,
            "sk-synthetic",
            ResponsesRequest(
                model="gpt-6.2-sol-ultrafast",
                effort="high",
                max_output_tokens=8_000,
                input=[{"type": "message", "content": "hello", "role": "user"}],
            ),
            transport=loopback_transport,
        )
        assert result["id"] == "resp-loopback"  # data.id, the way session creation answers
        # The fixture reports attributable usage; the caller prices it with the pinned route.
        assert state.usage
        usage = state.usage[-1]
        _, actual = cost_snapshot(
            Price(input_usd_per_million=8_000, output_usd_per_million=12_000),
            usage["input_tokens"],
            usage["output_tokens"],
            max_input_tokens=64_000,
            max_output_tokens=8_000,
        )
        with connect(db) as conn:
            released = settle_request(conn, "run-a", "a", "r1", actual)
            assert released == 2_000 - actual
            assert settle_attempt(conn, "run-a", "a") == actual
        # The attempt's own row settles so the shared ledger reconciles the headroom.
        with connect(db) as conn:
            attempt = conn.execute(
                "SELECT state, settled FROM attempts WHERE run='run-a' AND id='a'"
            ).fetchone()
            assert attempt["state"] == "settled" and attempt["settled"] == actual
    finally:
        stop_loopback(state)


def test_metered_policy_validation_refuses_bad_routes(tmp_path: Path) -> None:
    import hashlib
    import subprocess
    import sys

    db = make_db(tmp_path, cap=100_000, workers=1)
    policy = {
        "client": "openchamber",
        "provider": "openai",
        "model": "gpt-6.3-astra",
        "effort": "high",
        "input_usd_per_million": 8_000,
        "output_usd_per_million": 12_000,
        "max_output_tokens": 8_000,
        "max_input_tokens": 64_000,
        "approved_data": "text-tools",
        "admission": "responses-v1",
    }
    ledger = Path(__file__).parents[1] / "tools" / "dev_ledger.py"

    def approve(run: str, body: dict[str, object]) -> subprocess.CompletedProcess[str]:
        path = tmp_path / f"{run}-{body.get('model')}-{body.get('effort')}.json"
        path.write_text(json.dumps(body))
        return subprocess.run(
            [
                sys.executable,
                str(ledger),
                "--db",
                str(db),
                "metered-policy",
                run,
                str(path),
                "--shown-policy",
                hashlib.sha256(path.read_bytes()).hexdigest(),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

    assert approve("run-a", policy).returncode == 0
    # A different model on the same run is accepted (data-driven allow-list, per model).
    assert approve("run-a", dict(policy, model="gpt-4o", effort="low")).returncode == 0
    # The same model at a different effort is a distinct, equally valid route.
    assert approve("run-a", dict(policy, effort="medium")).returncode == 0
    # A non-OpenAI provider is still refused: the allow-list is OpenAI models only.
    assert approve("run-a", dict(policy, provider="anthropic")).returncode == 2


def test_run_lists_and_loads_each_approved_model_and_effort(tmp_path: Path) -> None:
    from tools.dev_meter import list_metered_policies, load_metered_policy

    db = make_db(tmp_path, cap=100_000, workers=1)
    add_metered_policy(db, run="run-a", model="gpt-6.2-sol-ultrafast", effort="high")
    add_metered_policy(db, run="run-a", model="gpt-4o", effort="low")
    add_metered_policy(db, run="run-a", model="gpt-4o", effort="medium")

    with connect(db) as conn:
        routes = list_metered_policies(conn, "run-a")
        assert {(r["model"], r["effort"]) for r in routes} == {
            ("gpt-6.2-sol-ultrafast", "high"),
            ("gpt-4o", "low"),
            ("gpt-4o", "medium"),
        }
        row = load_metered_policy(conn, "run-a", "gpt-4o", "medium")
        assert row["model"] == "gpt-4o" and row["effort"] == "medium"
        with pytest.raises(ValueError, match="no approved metered policy"):
            load_metered_policy(conn, "run-a", "gpt-4o", "max")


def test_unapproved_route_is_refused_before_upstream(tmp_path: Path) -> None:
    from tools.dev_meter import ResponsesRequest

    calls: list[object] = []

    def fake_transport(url: str, headers: dict[str, str], body: bytes) -> bytes:
        calls.append(1)
        return json.dumps({"id": "x"}).encode()

    # A model outside the approved policy is refused before any transport call.
    policy = {"model": "gpt-6.2-sol-ultrafast", "effort": "high", "max_output_tokens": 8_000}
    with pytest.raises(ResponsesError, match="outside the approved metered policy"):
        responses_transport(
            "https://api.example/v1",
            "sk-x",
            ResponsesRequest("gpt-4-other", "high", 8_000, [{"type": "x"}]),
            transport=fake_transport,
            policy=policy,
        )
    assert calls == []


def test_cloud_meter_settlement_keeps_reservation_until_remote_exit(tmp_path: Path) -> None:
    from contextlib import closing

    from tools.dev_ledger import event

    db = make_db(tmp_path, cap=2_000, workers=1)
    add_metered_policy(db)
    add_attempt(db, reserved=2_000)
    with closing(connect(db)) as conn:
        with conn:
            event(conn, "run-a", "route:a", "route-resolved", {"environment": "gh-codespace"})
            event(conn, "run-a", "observed:a", "worker-result", {"returncode": 125})
        reserve(conn, "run-a", "a", "request", max_cost=2_000)
        settle_request(conn, "run-a", "a", "request", 600)

        with pytest.raises(ValueError):
            settle_attempt(conn, "run-a", "a")
        assert not conn.in_transaction
        row = conn.execute("SELECT state, reserved, settled FROM attempts").fetchone()
        assert tuple(row) == ("active", 2_000, None)
        assert conn.execute("SELECT count(*) FROM attempt_settlements").fetchone()[0] == 0

        with conn:
            event(conn, "run-a", "remote-terminated:a", "remote-terminated", {"reason": "Exited"})
        assert settle_attempt(conn, "run-a", "a") == 600
        row = conn.execute("SELECT state, settled FROM attempts").fetchone()
        assert tuple(row) == ("settled", 600)
