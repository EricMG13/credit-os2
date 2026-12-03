"""Boundary tests for the route trial gates (T1-Q30).

Oracle: docs/superpowers/specs/2026-11-27-dev-coordinator.md, "Measuring and changing model
routes": three or more affected tasks of ten trigger investigation; six withheld replay tasks;
advance with at least two fewer affected tasks of six, no challenger-only High, under identical
per-task time ceilings. The blank-reason refusal is code-only: owner_route guard message
(tools/dev_route.py) and the required --reason CLI flag; no spec sentence names a reason for
the override.
"""

import json

import pytest

from tests.test_dev_route import CHALLENGER, COHORT, INCUMBENT, batch, decision, pilot
from tools.dev_route import owner_route


def slow_baseline(record):
    record["baseline"][0]["accepted_seconds"] = 101


def exact_deadline(record):
    record["baseline"][0]["accepted_seconds"] = 100


def five_replays(record):
    record["incumbent_replay"].pop()
    record["challenger_replay"].pop()


def gain(count):
    def apply(record):
        record["challenger_replay"] = batch("replay", 6, CHALLENGER, 4 - count)

    return apply


def serious_baseline(count):
    def apply(record):
        record["baseline"] = batch("baseline", 10, INCUMBENT, count)

    return apply


def new_high(record):
    record["challenger_replay"][5].update(severity="H", cause="implementation")


def shared_high(record):
    new_high(record)
    record["incumbent_replay"][5].update(severity="H", cause="implementation")


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (exact_deadline, "eligible-to-promote"),  # ceiling is inclusive
        (slow_baseline, "hold-incomplete-baseline"),  # one second over the ceiling
        (five_replays, "hold-replay"),  # all six withheld tasks are required
        (gain(2), "eligible-to-promote"),  # at least two fewer affected tasks
        (gain(1), "hold-replay"),
        (serious_baseline(3), "eligible-to-promote"),  # three of ten trigger investigation
        (serious_baseline(2), "retain-incumbent"),
        (new_high, "hold-replay"),  # challenger-only High blocks
        (shared_high, "eligible-to-promote"),  # a High both routes share is not challenger-only
    ],
)
def test_trial_gate_boundaries(mutate, expected):
    record = pilot()
    mutate(record)
    assert decision(record) == expected


@pytest.mark.parametrize("reason", ["", "   ", "\n\t"])
def test_owner_override_requires_a_reason(tmp_path, reason):
    cohort, route = tmp_path / "c.json", tmp_path / "r.json"
    cohort.write_text(json.dumps(COHORT))
    route.write_text(json.dumps(CHALLENGER))
    with pytest.raises(ValueError, match="owner override requires a reason"):
        owner_route(tmp_path / "reg.sqlite", cohort, route, "dec-1", reason)
    assert not (tmp_path / "reg.sqlite").exists()
