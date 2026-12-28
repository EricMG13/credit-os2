"""Unit tests for the cost-visibility gate (spec section 6.4, C8; moved from the answer key)."""

from __future__ import annotations

from pathlib import Path

import pytest

from deploy_workflow.accounts.cost_visibility import COST_KEYS, may_see_costs, without_costs


class _Account:
    def __init__(self, profile_type: str, disabled: bool = False) -> None:
        self.profile_type, self.disabled = profile_type, disabled


@pytest.mark.parametrize(
    ("accounts", "account", "expected"),
    [
        (None, None, False),  # sign-in off: never show cost figures in the UI (AK-DG9)
        (Path("a"), None, False),  # an account that cannot be resolved is a non-admin (C8)
        (Path("a"), _Account("admin"), False),
        (Path("a"), _Account("analyst"), False),
        (Path("a"), _Account("reader"), False),
        (Path("a"), _Account("admin", disabled=True), False),
    ],
)
def test_the_gate_decides_from_the_account(accounts, account, expected) -> None:
    assert may_see_costs(accounts, account) is expected  # type: ignore[arg-type]


def test_without_costs_removes_exactly_the_cost_keys_and_keeps_the_argument() -> None:
    reply = {key: "1" for key in COST_KEYS} | {"modules": ["CP-0"], "held_reason": "x", "id": 1}
    stripped = without_costs(reply)
    assert stripped == {"modules": ["CP-0"], "held_reason": "x", "id": 1}
    assert set(COST_KEYS) <= set(reply)
    assert COST_KEYS == {
        "cap",
        "estimate",
        "submission_caps_usd",
        "spent",
        "settled_spent",
        "held",
        "cap_usd",
        "cap_ceiling",
        "previous_cap",
        "hold",
        "estimated_remaining",
        "previous_spent",
        "previous_unsettled",
    }
