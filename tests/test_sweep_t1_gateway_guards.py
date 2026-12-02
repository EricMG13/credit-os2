"""Gateway guards: worker credential, negative usage, store, framing bound, cost round-up.

Expected values are hand-written from the gateway's documented contracts and the
dev-coordinator spec (#metered-api-routes); none is computed by production code.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.dev_meter import Price
from tools.dev_meter_gateway import (
    GatewayConfig,
    RequestRefused,
    _attributable_usage,
    _bearer,
    _prepare_request,
    _refusal,
    _usage_cost,
    handle_responses,
)

POLICY = {
    "input_usd_per_million": 1,
    "output_usd_per_million": 1,
    "max_input_tokens": 1000,
    "max_output_tokens": 10,
}


def test_missing_worker_token_is_refused_before_any_spend(tmp_path: Path) -> None:
    """Module contract: validate the worker credential before any spend is reserved."""
    cfg = GatewayConfig(tmp_path / "l.sqlite", "r", "a", "http://127.0.0.1:1", "k", "secret")
    status, body = handle_responses(cfg, {"model": "m", "input": "x"}, presented_token="")
    assert (status, body) == (401, {"error": "invalid worker credential"})
    assert not (tmp_path / "l.sqlite").exists()  # no ledger was opened, so nothing reserved


@pytest.mark.parametrize(
    ("header", "token"),
    [
        ("Bearer secret", "secret"),
        ("bearer secret", "secret"),
        ("Basic secret", ""),
        ("secret", ""),
    ],
)
def test_only_the_bearer_scheme_carries_a_worker_token(header: str, token: str) -> None:
    """Gateway contract: a non-Bearer scheme presents no credential."""
    assert _bearer(header) == token


@pytest.mark.parametrize("usage", [(-5, 1), (1, -5)])
def test_negative_usage_keeps_the_full_hold(usage: tuple[int, int]) -> None:
    """Usage docstring: unattributable usage keeps its full hold, never settles lower."""
    assert _attributable_usage({"input_tokens": usage[0], "output_tokens": usage[1]}) is None
    assert _attributable_usage({"input_tokens": 0, "output_tokens": 0}) == (0, 0)


def test_store_true_is_refused_and_false_is_not() -> None:
    """Spec #metered-api-routes: stored responses are not priced by the approved policy."""
    assert _refusal({"store": True, "input": "x"}) == (
        "store is not priced by the approved metered policy"
    )
    assert _refusal({"store": False, "input": "x"}) is None


def _admitted(size: int) -> bool:
    try:
        _prepare_request({"model": "m", "input": "x" * size}, POLICY)
    except RequestRefused as exc:
        assert exc.status == 403
        return False
    return True


def test_framing_overhead_counts_against_the_input_bound() -> None:
    """Framing comment: 512 tokens are added to the visible bytes; the bound is inclusive.

    The count is the whole forwarded request (spec #metered-api-routes, per-attempt bound):
    {"model": "m", "input": "<n x's>", "service_tier": "default", "max_output_tokens": 10}
    with ", " and ": " separators. Bytes: `{"model": "m", ` 15 + `"input": "` 10 + n + `", ` 3
    + `"service_tier": "default", ` 27 + `"max_output_tokens": 10}` 24 = 79 + n.
    79 + n + 512 <= 1000 admits n <= 409; n = 410 is refused.
    """
    assert _admitted(409)
    assert not _admitted(410)
    assert not _admitted(560)


def test_cost_is_rounded_up_per_side() -> None:
    """dev_meter cost docstring: rounded up (conservative); 1 token at $1/M is 1 unit."""
    assert _usage_cost(Price(1, 1), 1, 1) == 2
    assert _usage_cost(Price(1, 1), 1_000_001, 0) == 2
    assert _usage_cost(Price(1, 1), 0, 0) == 0
