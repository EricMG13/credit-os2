"""Legacy cost visibility (`AK-DG9`) and working-route spend filtering (`R-F5`)."""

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

WORKING_ROUTE_SPEND_KEYS = frozenset(
    {
        "submission_caps_usd",
        "settled_spent",
        "estimated_remaining",
        "previous_spent",
        "previous_unsettled",
        "nano_aiu",
        "cap_ceiling",
        "cap_usd",
        "provider_cost_usd",
        "hold_usd",
        "step_holds",
    }
)


def may_see_costs(accounts: Path | None, account: store.Account | None) -> bool:
    """Cost figures are never shown in the UI (`AK-DG9`)."""
    del accounts, account
    return False


def without_costs(reply: Mapping[str, Any]) -> dict[str, Any]:
    """The reply with its cost keys removed; the argument is not changed."""
    return {key: value for key, value in reply.items() if key not in COST_KEYS}


def strip_working_route_spend(value: Any) -> Any:
    """Copy a JSON value without provider-spend fields at any depth."""
    if isinstance(value, dict):
        return {
            key: strip_working_route_spend(item)
            for key, item in value.items()
            if key not in WORKING_ROUTE_SPEND_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [strip_working_route_spend(item) for item in value]
    return value


_SPEND_KEY_BYTES = tuple(key.encode() for key in sorted(WORKING_ROUTE_SPEND_KEYS))


def may_hold_working_route_spend(body: bytes) -> bool:
    r"""Whether UTF-8 JSON could hold a spend key: by name, or spelled with a `\u00xx` escape."""
    return b"\\u00" in body or any(key in body for key in _SPEND_KEY_BYTES)
