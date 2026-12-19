"""Sweep backend lows: a blocked CP-4 placeholder row is not a covenant test."""

from __future__ import annotations

from decimal import Decimal

from proof.launcher import BLOCKED_CP4
from react_frontend.coverage_engine.risk_extractors import extract_covenants

COV = """### Chart data: covenant headroom
| Test | Threshold | Current | Headroom | Direction | Unit | Test date | Waiver | Applies |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
"""


def test_blocked_cp4_placeholder_row_yields_no_covenant_tests() -> None:
    assert extract_covenants(markdown=BLOCKED_CP4).tests == ()


def test_normal_covenant_row_is_still_extracted() -> None:
    md = COV + "| Net leverage | 5 | 4.2 | 0.8x | max | x | 2025-03-31 | None | Yes |\n"
    (row,) = extract_covenants(markdown=md).tests
    assert (row.name, row.headroom) == ("Net leverage", Decimal("0.8"))
