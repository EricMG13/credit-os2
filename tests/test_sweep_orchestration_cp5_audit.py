"""Sweep orchestration: layer-audit quote checks (ORCHESTRATION-Q-005). Offline, synthetic."""

from __future__ import annotations

import pytest

from deploy_workflow.owners.cpos_cp5_audit import layer_audit_issues

HANDOFFS = {
    "CP-3": "### Key findings\n\n- Net debt (12.3) at close.\n- Revenue was USD 1,200 millions.\n"
}


def _audit(quote: str) -> str:
    return (
        "### Audit findings\n| # | Module | Severity | Finding | Quoted text |\n"
        f"| --- | --- | --- | --- | --- |\n| 1 | CP-3 | Major | f | {quote} |\n"
    )


@pytest.mark.parametrize("quote", ["Net debt (12.3", "Net debt (12.3 at", "Net [12.3"])
def test_quote_that_opens_a_bracket_and_stops_is_refused(quote):
    assert layer_audit_issues(HANDOFFS, _audit(quote))


@pytest.mark.parametrize("quote", ["Net debt (12.3) at close", "Revenue was USD 1,200"])
def test_balanced_or_inside_quote_is_accepted(quote):
    assert not layer_audit_issues(HANDOFFS, _audit(quote))
