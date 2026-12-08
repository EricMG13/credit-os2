"""Who may see a run's cost figures, and the one place a reply loses them.

Spec 2026-12-07-last-items section 6.3, rules C1, C2 and C8: only an Admin sees a cap, an
estimate or a spend. With sign-in off there are no roles and the figures show as before (S-C1).
Where sign-in is on, an account that cannot be resolved is not an Admin (fail closed).
"""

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
    """True with sign-in off (``accounts`` is None); otherwise only for an enabled Admin."""
    if accounts is None:
        return True
    return account is not None and not account.disabled and account.profile_type == "admin"


def without_costs(reply: Mapping[str, Any]) -> dict[str, Any]:
    """The reply with its cost keys removed; the argument is not changed."""
    return {key: value for key, value in reply.items() if key not in COST_KEYS}
