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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0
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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    sse = (
        b'data: {"type":"response.created","response":{"id":"r1"}}\n\n'
        b'data: {"type":"response.completed","response":{"id":"r1","usage":{"input_tokens":50000,"output_tokens":0}}}\n\n'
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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0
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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", **extra}, forward=forward)
    assert status == 403
    assert not called
    assert ledgers(db) == []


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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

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
    assert call(db, "launch", "metered-run", "a", "1", "5000", "s", "p").returncode == 0

    seen: dict[str, object] = {}

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        seen["body"] = body
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 1}}

    status, _ = handle_responses(cfg(db), {"model": "gpt-test", "input": "hi"}, forward=forward)
    assert status == 200
    assert seen["body"]["service_tier"] == "default"


def test_pilot_reservation_is_168_thousandths() -> None:
    from tools.dev_meter import Price, cost_snapshot

    # gpt-6.2-sol Standard: $2.00/M in, $10.00/M out; 64k in / 4k out => $0.168.
    _minimum, maximum = cost_snapshot(
        Price(2_000, 10_000), 0, 0, max_input_tokens=64_000, max_output_tokens=4_000
    )
    assert maximum == 168


def test_set_deadline_is_recorded(tmp_path: Path) -> None:
    import time

    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "0", "1").returncode == 0
    expires = str(int(time.time()) + 15 * 60)
    assert call(db, "set-deadline", "metered-run", expires).returncode == 0
    assert call(db, "set-deadline", "metered-run", "1").returncode == 2  # past deadline refused
