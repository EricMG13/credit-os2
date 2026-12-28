"""CP-2G stale check: an input added or dropped upstream is a stale input; equal sets are not."""

from deploy_vii.contracts import Input
from deploy_workflow.owners import cp2g

A, B = "a" * 64, "b" * 64


def _in(input_id: str, sha: str) -> Input:
    return Input(input_id=input_id, sha256=sha, status="accepted")


def test_equal_inputs_are_not_stale() -> None:
    assert cp2g.stale_issues(bound=[_in("cp1", A)], current=[_in("cp1", A)]) == ()


def test_input_present_only_in_current_is_stale() -> None:
    assert cp2g.stale_issues(bound=[_in("cp1", A)], current=[_in("cp1", A), _in("cp2d", B)]) == (
        "Stale input cp2d: bound absent, current accepted bbbbbbbbbbbb",
    )


def test_input_present_only_in_bound_is_stale() -> None:
    assert cp2g.stale_issues(bound=[_in("cp1", A), _in("cp2d", B)], current=[_in("cp1", A)]) == (
        "Stale input cp2d: bound accepted bbbbbbbbbbbb, current absent",
    )
