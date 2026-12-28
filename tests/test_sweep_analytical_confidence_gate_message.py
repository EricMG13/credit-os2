"""A Source gate cell that is not a gate word is unreadable, not out of range (ANALYTICAL-Q-044)."""

import pytest

from deploy_workflow import confidence as C

ROWS = {
    "Directly Sourced": "10",
    "Calculated": "0",
    "Assumption-Based": "0",
    "Analyst Inference": "0",
    "Weak Lineage": "0",
    "Untraced": "0",
    "Conflicting": "0",
    "Insufficient Information": "0",
    "Fields present": "5",
    "Fields total": "5",
    "Source gate": "Pass",
    "CRITICAL": "0",
    "MATERIAL": "0",
    "MINOR": "0",
}


def _table(gate: str) -> str:
    rows = {**ROWS, "Source gate": gate}
    body = "\n".join(f"| {k} | {v} |" for k, v in rows.items())
    return f"Bottom line\n\n### Confidence inputs\n\n| Input | Value |\n|---|---|\n{body}\n"


@pytest.mark.parametrize("gate", ["**Pass**", "Pass.", "Passed", ""])
def test_unreadable_gate_cell_is_refused_as_unreadable(gate: str) -> None:
    result = C.from_handoff(_table(gate))
    assert isinstance(result, C.Refused)
    assert result.shown == "the inputs table could not be read"


def test_plain_gate_still_scores() -> None:
    assert isinstance(C.from_handoff(_table("Pass")), C.Score)
