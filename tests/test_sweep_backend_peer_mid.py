"""BACKEND-Q-016: the D409 computed Mid is exact, never rounded (2026-12-07-last-items.md:161)."""

from __future__ import annotations

from typing import Any

import pytest

from deploy_workflow import credit_snapshot_payload as pay


class _Traces:
    def add(self, *_args: Any, **_kwargs: Any) -> str:
        return "t1"


class _Ctx:
    traces = _Traces()


@pytest.mark.parametrize(
    ("bid", "ask", "mid"),
    [
        (
            "99.1234567890123456789012345678",
            "99.1234567890123456789012345679",
            "99.12345678901234567890123456785",
        ),
        (
            "1234567890123456789012345678.1",
            "1234567890123456789012345678.2",
            "1234567890123456789012345678.15",
        ),
        ("99.5", "100.5", "100.0"),
    ],
)
def test_computed_mid_is_exact(bid: str, ask: str, mid: str) -> None:
    peer = pay._extract_peer(_Ctx(), 1, {"Company": "A", "Bid": bid, "Ask": ask})  # type: ignore[arg-type]
    assert peer["mid"] == mid
