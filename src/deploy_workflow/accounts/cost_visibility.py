"""Cost-visibility gate for UI endpoints (`AK-DG9`).

Every UI response strips monetary cost figures for all accounts (signed in or sign-in off),
while backend cap binding and on-disk audit records remain intact."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from deploy_workflow.accounts import store

# The top-level reply keys that carry a cost figure (spec 6.2, rows 1-5 and 7).
COST_KEYS = frozenset(
    {
        "cap",
        "estimate",
        "submission_caps_usd",
        "spent",
        "settled_spent",
        "held",
        "cap_usd",
        # The resume preview (row 3): the limit, its ceiling, the hold and the spend so far.
        "cap_ceiling",
        "previous_cap",
        "hold",
        "estimated_remaining",
        "previous_spent",
        "previous_unsettled",
    }
)


def may_see_costs(accounts: Path | None, account: store.Account | None) -> bool:
    """Cost figures are never shown in the UI (`AK-DG9`)."""
    del accounts, account
    return False


def without_costs(reply: Mapping[str, Any]) -> dict[str, Any]:
    """The reply with its cost keys removed; the argument is not changed."""
    return {key: value for key, value in reply.items() if key not in COST_KEYS}
