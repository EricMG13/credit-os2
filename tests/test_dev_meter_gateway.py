"""The metered gateway wires reserve -> forward -> settle into one request path."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tools.dev_meter_gateway import GatewayConfig, _refusal, handle_responses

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
        "SELECT request_id, max_cost, actual, accounted_for "
        "FROM metered_requests ORDER BY request_id"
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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "1000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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


def test_worker_without_an_active_attempt_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    # No launch: the attempt is absent, so the worker cannot fall back to direct API access.
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 403
    assert not called


def test_budget_recommends_both_run_and_project_caps(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "0", "2").returncode == 0
    result = call(db, "set-budget", "metered-run", "25000", "25000")
    assert result.returncode == 0, result.stderr
    # A launch now succeeds because both the run and project caps are above the reserve.
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    status = json.loads(call(db, "status", "metered-run").stdout)
    assert status["cap"] == 25000
    assert status["project_spend"]["reserved"] == 5000


def test_budget_cannot_lower_the_project_cap_below_the_run(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "0", "2").returncode == 0
    result = call(db, "set-budget", "metered-run", "25000", "10000")
    assert result.returncode == 2
    assert "project cap must be at least" in result.stderr


@pytest.mark.parametrize("effort_body", [{"reasoning": {"effort": "high"}}, {"effort": "high"}])
def test_effort_is_read_from_reasoning_or_top_level(tmp_path: Path, effort_body: object) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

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
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        # The (misbehaving) upstream reports usage beyond the reserved maximum.
        return 200, {"id": "resp", "usage": {"input_tokens": 200_000, "output_tokens": 0}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200  # the completion is delivered, but it is not settled to $0 or clamped
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 0  # held for reconciliation, never silently released
    assert rows[0]["actual"] is None


@pytest.mark.parametrize(
    "extra",
    [
        {"conversation": "conv-1"},
        {"previous_response_id": "r-1"},
        {"include": ["message.output_text"]},
        {"reasoning": {"effort": "high", "summary": "auto"}},
    ],
)
def test_unpriced_feature_is_refused_before_upstream(tmp_path: Path, extra: object) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    body = {"model": "gpt-test", "input": "hi", **extra}
    status, _ = handle_responses(cfg(db), body, forward=forward)
    assert status == 403
    assert not called
    assert ledgers(db) == []


def test_instructions_are_billed_against_the_input_bound(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    # A tiny input bound: 64 bytes. Simple text fits; a long instruction does not.
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    policy_file(tmp_path)
    small = tmp_path / "policy-small.json"
    body = {
        "client": "openchamber",
        "provider": "openai",
        "model": "gpt-test",
        "effort": "high",
        "input_usd_per_million": 30_000,
        "output_usd_per_million": 0,
        "max_output_tokens": 1,
        "max_input_tokens": 64,
        "approved_data": "synthetic-only",
        "admission": "responses-v1",
    }
    small.write_text(json.dumps(body, sort_keys=True))
    add_policy(db, small)
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "instructions": "x" * 200}, forward=forward
    )
    assert status == 403  # instructions push the billable context over the 64-byte bound
    assert not called
    assert ledgers(db) == []


def test_local_tools_are_forwarded_and_settled(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 10_000, "output_tokens": 0}}

    tools = [
        {
            "type": "function",
            "name": "edit_file",
            "description": "edit a file",
            "parameters": {"type": "object"},
        }
    ]
    body = {"model": "gpt-test", "input": "hi", "tools": tools}
    status, _ = handle_responses(cfg(db), body, forward=forward)
    assert status == 200
    assert seen["body"]["tools"] == tools  # local definitions are forwarded, not dropped
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 1  # settled from the completion's usage


def test_large_tool_definitions_count_toward_the_input_bound(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))  # max_input_tokens = 100_000
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    tools = [
        {
            "type": "function",
            "name": f"tool_{i}",
            "description": "d" * 50_000,
            "parameters": {"type": "object"},
        }
        for i in range(3)
    ]
    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "tools": tools}, forward=forward
    )
    assert status == 403  # tool definitions blow the 100k-byte input bound
    assert not called
    assert ledgers(db) == []


def test_streaming_is_settled_from_the_completed_event(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    sse = (
        b'data: {"type":"response.created","response":{"id":"r1"}}\n\n'
        b'data: {"type":"response.completed","response":{"id":"r1",'
        b'"usage":{"input_tokens":50000,"output_tokens":0}}}\n\n'
        b"data: [DONE]\n\n"
    )

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, sse

    status, out = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "stream": True}, forward=forward
    )
    assert status == 200
    assert out == sse  # the worker receives its stream unchanged
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 1
    assert rows[0]["actual"] == 1500  # 50k input tokens at $0.003 each


def test_stream_without_a_completed_event_keeps_the_hold(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    sse = b'data: {"type":"response.created","response":{"id":"r1"}}\n\n'  # truncated, no completed

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, sse

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "stream": True}, forward=forward
    )
    assert status == 200
    rows = ledgers(db)
    assert len(rows) == 1
    assert rows[0]["accounted_for"] == 0  # no completed event -> unknown usage keeps its hold
    assert rows[0]["actual"] is None


def test_reasoning_history_item_is_forwarded_and_settled(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 4000, "output_tokens": 0}}

    reasoning = {
        "type": "reasoning",
        "summary": [{"type": "summary_text", "text": "consider the diff"}],
        "encrypted_content": "opaque-encrypted-payload",
    }
    user = {
        "type": "message",
        "role": "user",
        "content": [{"type": "input_text", "text": "apply the patch"}],
    }
    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": [reasoning, user]}, forward=forward
    )
    assert status == 200
    assert seen["body"]["input"] == [reasoning, user]  # opaque content preserved, not stripped
    assert ledgers(db)[0]["accounted_for"] == 1


def test_local_function_call_history_is_forwarded_and_settled(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 20_000, "output_tokens": 0}}

    history = [
        {
            "type": "function_call",
            "name": "patch",
            "arguments": '{"path":"synthetic.txt"}',
            "call_id": "c1",
        },
        {"type": "function_call_output", "call_id": "c1", "output": "after"},
    ]
    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": history}, forward=forward)
    assert status == 200
    assert seen["body"]["input"] == history  # tool output reaches the provider
    assert ledgers(db)[0]["accounted_for"] == 1


def test_unknown_input_type_is_still_refused(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": [{"type": "weird"}]}, forward=forward
    )
    assert status == 403
    assert not called


def test_reasoning_encrypted_content_is_allowed(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 1000, "output_tokens": 0}}

    status, _ = handle_responses(
        cfg(db),
        {"model": "gpt-test", "input": "hi", "include": ["reasoning.encrypted_content"]},
        forward=forward,
    )
    assert status == 200
    assert seen["body"]["include"] == ["reasoning.encrypted_content"]  # preserved, not stripped
    assert ledgers(db)[0]["accounted_for"] == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"tools": [{"type": "web_search"}]},
        {"tools": [{"type": "computer_use_preview"}]},
        {"tools": [{"type": "mcp", "server_label": "s"}]},
        {"input": [{"type": "input_image", "image_url": "https://x/y.png"}]},
        {
            "input": [
                {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_file", "file_id": "f-1"}],
                }
            ]
        },
    ],
)
def test_hosted_tools_and_remote_media_are_refused(tmp_path: Path, extra: object) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", **extra}, forward=forward)
    assert status == 403
    assert not called
    assert ledgers(db) == []


@pytest.mark.parametrize(
    ("tool", "message"),
    [
        ({"type": ["function"]}, "tool type ['function'] is not an approved local function"),
        ({"type": {"a": 1}}, "tool type {'a': 1} is not an approved local function"),
        ({"type": bytearray(b"f")}, "tool type bytearray(b'f') is not an approved local function"),
        ({"name": "f"}, "tool type None is not an approved local function"),
    ],
)
def test_a_non_string_tool_type_is_refused_not_a_crash(
    tool: dict[str, object], message: str
) -> None:
    assert _refusal({"tools": [tool], "input": "x"}) == message


def test_loopback_forward_requires_flag_and_loopback_host(monkeypatch: pytest.MonkeyPatch) -> None:
    from deploy_workflow.model.transport import TransportError
    from tools.dev_meter_gateway import _https_forward

    monkeypatch.delenv("CREDIT_OS2_METERED_LOOPBACK", raising=False)
    with pytest.raises(TransportError):
        _https_forward("http://example.com/v1/responses", {}, {"x": 1})  # http refused (https only)

    monkeypatch.setenv("CREDIT_OS2_METERED_LOOPBACK", "1")
    with pytest.raises(TransportError):
        # The opt-in loopback path is restricted to 127.0.0.1/localhost.
        _https_forward("http://example.com/v1/responses", {}, {"x": 1})


def test_invalid_worker_credential_is_refused_before_spend(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    gated = GatewayConfig(
        db=db,
        run="metered-run",
        attempt="a",
        upstream="https://up.invalid",
        api_key="k",
        worker_token="secret",
    )
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(
        gated, {"model": "gpt-test", "input": "hi"}, forward=forward, presented_token="wrong"
    )
    assert status == 401
    assert not called
    assert ledgers(db) == []  # nothing reserved

    status, _ = handle_responses(
        gated, {"model": "gpt-test", "input": "hi"}, forward=forward, presented_token="secret"
    )
    assert status == 200
    assert called


def test_conflicting_service_tier_is_refused_before_upstream(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(
        cfg(db), {"model": "gpt-test", "input": "hi", "service_tier": "flex"}, forward=forward
    )
    assert status == 403
    assert not called


def test_service_tier_is_forced_to_standard(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200
    assert seen["body"]["service_tier"] == "default"


@pytest.fixture
def sol_standard_db(tmp_path: Path) -> Path:
    db = tmp_path / "sol-standard.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "2").returncode == 0
    path = policy_file(tmp_path, model="gpt-6.2-sol", input_price=2000)
    policy = json.loads(path.read_text())
    policy.update(output_usd_per_million=10_000, max_input_tokens=64_000, max_output_tokens=4000)
    with sqlite3.connect(db) as conn:
        conn.execute(
            """INSERT INTO metered_policies
               (run,model,effort,client,provider,input_usd_per_million,output_usd_per_million,
                max_output_tokens,max_input_tokens,approved_data,admission)
               VALUES('metered-run',:model,:effort,:client,:provider,:input_usd_per_million,
                      :output_usd_per_million,:max_output_tokens,:max_input_tokens,
                      :approved_data,:admission)""",
            policy,
        )
    launched = call(db, "launch", "metered-run", "a", "1", "1000", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    launched = call(db, "launch", "metered-run", "short", "1", "199", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    return db


def sol_completion(cached: int) -> dict:
    return {
        "id": "resp-sol",
        "model": "gpt-6.2-sol",
        "service_tier": "default",
        "status": "completed",
        "usage": {
            "input_tokens": 12_000,
            "output_tokens": 1000,
            "input_tokens_details": {
                "cached_tokens": cached,
                "cache_write_tokens": 7000,
                "cache_write_tokens_details": {
                    "ttl_30m_tokens": 7000,
                    "ttl_12h_tokens": 0,
                },
            },
        },
    }


@pytest.mark.parametrize(("stream", "cached", "charge"), [(False, 0, 38), (True, 4000, 30)])
def test_sol_standard_reserves_and_settles_cache_writes(
    sol_standard_db: Path, stream: bool, cached: int, charge: int
) -> None:
    forwarded = []
    response = sol_completion(cached)

    def forward(_url: str, _headers: dict, body: dict) -> tuple:
        forwarded.append(body)
        event = {"type": "response.completed", "response": response}
        return 200, f"data: {json.dumps(event)}\n\n".encode() if stream else response

    request = {"model": "gpt-6.2-sol", "input": "synthetic", "stream": stream}
    status, _ = handle_responses(cfg(sol_standard_db), request, forward=forward)
    short_status, _ = handle_responses(cfg(sol_standard_db, "short"), request, forward=forward)
    assert (status, short_status, len(forwarded)) == (200, 403, 1)
    assert forwarded[0]["prompt_cache_options"] == {"mode": "implicit", "ttl": "30m"}
    (row,) = ledgers(sol_standard_db)
    # Frozen probe: the worst bill is $0.200; the fixtures bill $0.0375 and $0.0299.
    assert (row["max_cost"], row["actual"], row["accounted_for"]) == (200, charge, 1)


@pytest.mark.parametrize(
    "overrides",
    [
        {"prompt_cache_options": {"mode": "implicit", "ttl": "12h"}},
        {
            "input": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": "synthetic",
                            "prompt_cache_breakpoint": {"mode": "explicit", "ttl": "12h"},
                        }
                    ],
                }
            ]
        },
        {"context_management": [{"type": "compaction", "compact_threshold": 1000}]},
    ],
)
def test_sol_standard_rejects_unpriced_cache_and_context(
    sol_standard_db: Path, overrides: dict
) -> None:
    def forbidden(*_args: object) -> tuple:
        pytest.fail("unpriced request reached the provider")

    status, _ = handle_responses(
        cfg(sol_standard_db),
        {"model": "gpt-6.2-sol", "input": "synthetic", **overrides},
        forward=forbidden,
    )
    assert status == 403
    assert ledgers(sol_standard_db) == []


@pytest.mark.parametrize(
    ("path", "replacement"),
    [
        (("usage", "input_tokens_details", "cache_write_tokens"), True),
        (("usage", "input_tokens_details", "cached_tokens"), 5001),
        (("usage", "input_tokens_details", "cache_write_tokens_details", "ttl_12h_tokens"), 1),
        (("usage", "input_tokens_details", "cache_write_tokens_details"), None),
        (("usage", "input_tokens_details"), None),
        (("usage", "output_tokens"), 4001),
        (("service_tier",), "ultrafast"),
        (("model",), "gpt-6.2-sol-fast"),
    ],
)
def test_sol_standard_holds_non_attributable_usage(
    sol_standard_db: Path, path: tuple[str, ...], replacement: object
) -> None:
    response = sol_completion(4000)
    target = response
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = replacement
    handle_responses(
        cfg(sol_standard_db),
        {"model": "gpt-6.2-sol", "input": "synthetic"},
        forward=lambda *_args: (200, response),
    )
    (row,) = ledgers(sol_standard_db)
    assert (row["max_cost"], row["actual"], row["accounted_for"]) == (200, None, 0)


@pytest.mark.parametrize(("copies", "actual"), [(1, 34), (2, None)])
def test_sol_standard_keeps_explicit_cache_mode_and_requires_one_completion(
    sol_standard_db: Path, copies: int, actual: int | None
) -> None:
    completion = sol_completion(0)
    completion["model"] = "gpt-6.2-sol-2026-11-17"
    completion["usage"]["input_tokens_details"] = {"cached_tokens": 0, "cache_write_tokens": 0}
    event = (
        f"data: {json.dumps({'type': 'response.completed', 'response': completion})}\n\n".encode()
    )

    def forward(_url: str, _headers: dict, body: dict) -> tuple:
        assert body["prompt_cache_options"] == {"mode": "explicit", "ttl": "30m"}
        return 200, event * copies

    status, data = handle_responses(
        cfg(sol_standard_db),
        {
            "model": "gpt-6.2-sol",
            "input": "synthetic",
            "stream": True,
            "prompt_cache_options": {"mode": "explicit"},
        },
        forward=forward,
    )
    assert (status, data) == (200, event * copies)
    (row,) = ledgers(sol_standard_db)
    assert (row["max_cost"], row["actual"], row["accounted_for"]) == (
        200,
        actual,
        int(actual is not None),
    )


def test_set_deadline_is_recorded(tmp_path: Path) -> None:
    import time

    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "0", "1").returncode == 0
    expires = str(int(time.time()) + 15 * 60)
    assert call(db, "set-deadline", "metered-run", expires).returncode == 0
    assert call(db, "set-deadline", "metered-run", "1").returncode == 2  # past deadline refused
