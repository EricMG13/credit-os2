"""T1-Q42: the gateway refuses server-side context it cannot count against the input bound."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.test_dev_meter_gateway import add_policy, call, cfg, ledgers, policy_file
from tools.dev_meter_gateway import handle_responses

# Each body names context the provider resolves server side, so its size is not in the
# forwarded bytes and cannot be bounded by this gateway.
UNBOUNDED = {
    "prompt id": {"input": "hi", "prompt": {"id": "pmpt_1"}},
    "prompt variables": {
        "input": "hi",
        "prompt": {"id": "pmpt_1", "variables": {"d": {"type": "input_file", "file_id": "f"}}},
    },
    "id-only item": {"input": [{"id": "msg_stored_1"}]},
    "id-only item beside text": {
        "input": [{"role": "user", "content": "hi"}, {"id": "msg_stored_1"}]
    },
    "typeless item without role": {"input": [{"content": "hi", "id": "msg_stored_1"}]},
    "reasoning item by id only": {
        "input": [
            {"role": "user", "content": "hi"},
            {"type": "reasoning", "id": "rs_1", "summary": []},
        ]
    },
}


@pytest.mark.parametrize("name", sorted(UNBOUNDED))
def test_server_side_context_is_refused_before_any_upstream_byte(tmp_path: Path, name: str) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0
    called: list[object] = []

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        called.append(1)
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 0}}

    got, _ = handle_responses(cfg(db), {"model": "gpt-test", **UNBOUNDED[name]}, forward=forward)
    assert got == 403
    assert not called
    assert ledgers(db) == []


def test_a_plain_message_list_is_still_admitted(tmp_path: Path) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 0}}

    body = {"model": "gpt-test", "input": [{"role": "user", "content": "hi"}]}
    got, _ = handle_responses(cfg(db), body, forward=forward)
    assert got == 200


@pytest.mark.parametrize(
    "item",
    [
        {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "gAAAA"},
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "x"}]},
    ],
)
def test_reasoning_item_the_gateway_can_size_is_admitted(
    tmp_path: Path, item: dict[str, object]
) -> None:
    db = tmp_path / "metered.sqlite"
    assert call(db, "start", "metered-run", "s", "p", "5000", "1").returncode == 0
    add_policy(db, policy_file(tmp_path))
    launched = call(db, "launch", "metered-run", "a", "1", "5000", "s", "p", "--role", "builder")
    assert launched.returncode == 0

    def forward(url: str, headers: dict[str, str], body: dict[str, object]) -> tuple[int, object]:
        return 200, {"id": "resp", "usage": {"input_tokens": 1, "output_tokens": 0}}

    body = {"model": "gpt-test", "input": [{"role": "user", "content": "hi"}, item]}
    got, _ = handle_responses(cfg(db), body, forward=forward)
    assert got == 200
