"""TESTS-Q-022: custom_cap_ok bounds."""

from __future__ import annotations

import pytest

from deploy_workflow.run_start import submissions


# TESTS-Q-022: docs/rulings/2026-11-26-custom-routing.md:23 and AGENTS.md (at most USD 50).
@pytest.mark.parametrize("cap", ["1", "2", "25", "49", "50"])
def test_custom_cap_accepts_whole_dollars_one_to_fifty(cap: str) -> None:
    assert submissions.custom_cap_ok(cap) is True


@pytest.mark.parametrize(
    "cap", ["0", "51", "99", "100", "00", "01", "-1", "+5", "1.0", "", " 5", 5, None]
)
def test_custom_cap_refuses_outside_or_malformed(cap: object) -> None:
    assert submissions.custom_cap_ok(cap) is False
