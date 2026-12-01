"""The metered gateway wires reserve -> forward -> settle into one request path."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tools.dev_meter_gateway import GatewayConfig, handle_responses

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "tools" / "dev_ledger.py"


def call(db: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(LEDGER), "--db", str(db), *args],
        capture_output=True,
        check=False,
        text=True,
    )


def policy_file(base: Path, model: str = "gpt-test", input_price: int = 30_000) -> Path:
    body = {
        "client": "openchamber",
        "provider": "openai",
        "model": model,
        "effort": "high",
        "input_usd_per_million": input_price,
        "output_usd_per_million": 0,
        "max_output_tokens": 1,
        "max_input_tokens": 100_000,
        "approved_data": "synthetic-only",
        "admission": "responses-v1",
    }
    path = base / f"policy-{model}.json"
    path.write_text(json.dumps(body, sort_keys=True))
    return path


def add_policy(db: Path, path: Path) -> None:
    shown = hashlib.sha256(path.read_bytes()).hexdigest()
    result = call(db, "metered-policy", "metered-run", str(path), "--shown-policy", shown)
    assert result.returncode == 0, result.stderr


def ledgers(db: Path) -> list[dict[str, object]]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT request_id, max_cost, actual, accounted_for FROM metered_requests ORDER BY request_id"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def cfg(db: Path, attempt: str = "a") -> GatewayConfig:
    return GatewayConfig(
        db=db,
        run="metered-run",
        attempt=attempt,
        upstream="https://upstream.invalid",
        api_key="test-key",
    )


def test_forwarded_request_reserves_and_settles_exactly_once(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["url"] = url
        seen["headers"] = headers
        seen["body"] = body
        return 200, {"id": "resp-1", "usage": {"input_tokens": 50_000, "output_tokens": 0}}

    status, data = handle_responses(
        cfg(db),
        {"model": "gpt-test", "reasoning": {"effort": "high"}, "input": "hi"},
        forward=forward,
    )
    assert status == 200
    assert data["id"] == "resp-1"
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["headers"]["OpenAI-Beta"] == "responses=1"
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 1
    assert rows[0]["max_cost"] == 3000  # $3.00 conservative maximum
    assert rows[0]["actual"] == 1500  # $1.50 attributable usage
    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "again"}, forward=forward)
    assert status == 200  # a second request is admitted; settlement is per-request


def test_unapproved_model_is_refused_before_upstream(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _data = handle_responses(cfg(db), {"model": "unknown", "input": "hi"}, forward=forward)
    assert status == 403
    assert not called
    assert ledgers(db) == []


def test_budget_enforced_before_upstream(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "1000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "1000", "s", "p").returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _data = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 403  # $3.00 maximum exceeds the $1.00 attempt ceiling
    assert not called
    assert ledgers(db) == []


def test_upstream_failure_keeps_the_full_hold(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        raise OSError("injected upstream failure")

    status, _data = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 502
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 0  # unknown usage keeps its full hold
    assert rows[0]["actual"] is None
    assert rows[0]["max_cost"] == 3000


def test_missing_route_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 403  # no metered policy recorded for the run
    assert not called


@pytest.mark.parametrize("effort_body", [{"reasoning": {"effort": "high"}}, {"effort": "high"}])
def test_effort_is_read_from_reasoning_or_top_level(tmp_path: Path, effort_body: object) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, {"id": "resp", "usage": {"input_tokens": 10_000, "output_tokens": 0}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", **effort_body, "input": "hi"}, forward=forward
    )
    assert status == 200


def test_default_upstream_url_does_not_repeat_v1(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    seen: dict[str, str] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["url"] = url
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert seen["url"] == "https://upstream.invalid/responses"  # upstream + "/responses", no /v1/v1


def test_missing_usage_keeps_the_full_hold_instead_of_zero_cost(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, {"id": "resp"}  # completed but no usage block

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 0  # unattributable completion keeps its hold
    assert rows[0]["actual"] is None
    assert rows[0]["max_cost"] == 3000


def test_output_bound_is_enforced_on_the_outgoing_request(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))  # max_output_tokens = 1
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "max_output_tokens": 5000}, forward=forward
    )
    assert status == 403  # the request asks for more output than the approved ceiling
    assert not called
    assert ledgers(db) == []


def test_missing_output_is_filled_from_the_approved_ceiling(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200
    assert seen["body"]["max_output_tokens"] == 1  # approved ceiling, not the client's absence


def test_input_above_the_approved_byte_bound_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))  # max_input_tokens = 100_000
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "x" * 200_000}, forward=forward
    )
    assert status == 403
    assert not called
    assert ledgers(db) == []


def test_overrun_beyond_the_reserved_maximum_is_never_clamped_or_released(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        # The (misbehaving) upstream reports usage beyond the reserved maximum.
        return 200, {"id": "resp", "usage": {"input_tokens": 200_000, "output_tokens": 0}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200  # the completion is delivered, but it is not settled to $0 or clamped
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 0  # held for reconciliation, never silently released
    assert rows[0]["actual"] is None
