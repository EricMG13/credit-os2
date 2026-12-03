"""T1-Q37: a failed canary attempt, once all five canary slots hold outcomes, stops the canary."""

import pytest

from tools.dev_route import Trial, assess

INC = {"model": "gpt-6-luna", "effort": "medium"}
CHA = {"model": "gpt-6-luna", "effort": "high"}
COH = {
    "client": "codex", "environment": "local", "role": "builder", "task_family": "p",
    "risk": "low", "policy_epoch": "1", "scoring_protocol": "o",
}  # fmt: skip
FAILED = {"route": None, "severity": None, "cause": "unknown", "accepted_seconds": None}


def batch(prefix: str, n: int, route: dict[str, str], defects: int = 0) -> list[dict[str, object]]:
    return [
        {
            "task": f"{prefix}-{i}", "run": "r", "attempt": f"a-{prefix}-{i}",
            "fixture": f"{prefix}-{i}-v1", "cohort": COH,
            "evidence": f"e/{prefix}-{i}/{route['effort']}", "route": route,
            "severity": "M" if i < defects else "clear",
            "cause": "implementation" if i < defects else "clean",
            "accepted_seconds": 60, "gates": True, "cost_units": 100,
        }
        for i in range(n)
    ]  # fmt: skip


def verdict(canary: list[dict[str, object]]) -> str:
    rec = {
        "cohort": COH, "incumbent": INC, "challenger": CHA, "max_trial_cost_units": 2000,
        "attempt_deadline_seconds": 100, "baseline": batch("b", 10, INC, 4),
        "incumbent_replay": batch("r", 6, INC, 4), "challenger_replay": batch("r", 6, CHA, 1),
        "canary": canary,
    }  # fmt: skip
    return assess(Trial.model_validate(rec))


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        # Spec line 96: five outcomes and a failed criterion stops the canary; line 50: revert
        # on a failed criterion. Fewer than five outcomes: evidence outstanding, hold.
        (5, "restore-incumbent"),
        (4, "hold-incomplete-canary"),
    ],
)
def test_failed_canary_attempt(count: int, expected: str) -> None:
    canary = batch("c", count, CHA)
    canary[2].update(FAILED, gates=False)
    assert verdict(canary) == expected


def test_healthy_canary_still_promotes() -> None:
    """Spec line 96: five completed clean reviews within the time limit stay eligible."""
    assert verdict(batch("c", 5, CHA)) == "eligible-to-promote"


@pytest.mark.parametrize(
    ("count", "seconds", "gates", "expected"),
    [
        # Spec line 96 (failed/timed-out attempts are outcomes; stop on a failed criterion) and
        # line 50 (identical per-attempt ceilings): deadline is 100; 101 timed out, 100 did not.
        (5, 101, True, "restore-incumbent"),
        (5, 100, True, "eligible-to-promote"),
        (4, 150, True, "hold-incomplete-canary"),
        (5, 60, False, "restore-incumbent"),
    ],
)
def test_late_or_gate_failed_canary_attempt(
    count: int, seconds: int, gates: bool, expected: str
) -> None:
    canary = batch("c", count, CHA)
    canary[2].update(accepted_seconds=seconds, gates=gates)
    assert verdict(canary) == expected
