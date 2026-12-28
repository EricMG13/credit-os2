"""CP-4's status check: which `Not tested: <reason>` rows may skip the recomputed status."""

from contextlib import nullcontext

import pytest
from test_method_scripts import cp4

from deploy_workflow import method_scripts
from deploy_workflow.method_scripts_cp4 import CP4_STATUS_RULE
from deploy_workflow.owners.cpos_launch_methods import judging_scope

BREACHED = ("max-ratio", "5.00x", "5.60x", "-0.60x")


def _issues(test, status, *, pinned=True, test_type="max-ratio"):
    cells = (test_type, *BREACHED[1:], status)
    with judging_scope(CP4_STATUS_RULE.encode()) if pinned else nullcontext():
        return method_scripts.issues("CP-4", cp4({test: cells}))


@pytest.mark.parametrize(
    "reason",
    (
        "covenant was not waived",
        "springing covenant was triggered",
        "waived until 2026-02-31",
        "waived until 2026-13-01",
        "suspended by the agent until 2026-04-31",
    ),
)
def test_tested_maintenance_row_with_a_reason_outside_the_closed_list_is_judged(reason):
    (issue,) = _issues("Maintenance leverage", f"Not tested: {reason}")
    assert "Status: Maintenance leverage" in issue
    assert "Compliant" in issue


@pytest.mark.parametrize("reason", ("waived until 2026-03-15", "waived until 2028-02-29"))
def test_a_real_calendar_date_still_exempts(reason):
    assert _issues("Maintenance leverage", f"Not tested: {reason}") == ()


@pytest.mark.parametrize(
    "test",
    ("Maintenance leverage (non-incurrence)", "Maintenance leverage (not an incurrence covenant)"),
)
def test_standalone_disclosure_is_not_given_to_a_row_named_maintenance(test):
    (issue,) = _issues(test, "Not tested: no maintenance level stated", pinned=False)
    assert f"Status: {test}" in issue


def test_standalone_disclosure_still_allowed_for_an_incurrence_row():
    assert (
        _issues("Incurrence leverage", "Not tested: no maintenance level stated", pinned=False)
        == ()
    )


def test_guidance_does_not_tell_an_untested_covenant_to_state_a_status():
    from deploy_workflow.method_scripts_cp4 import _NOT_TESTED_GUIDANCE as guidance

    assert "For any other reason" not in guidance
    assert "tested maintenance covenant states Compliant, At threshold or Breached" in guidance
    assert "genuinely not tested" in guidance
    assert "reword" in guidance


@pytest.mark.parametrize(
    "test",
    (
        "Incurrence leverage (no maintenance level stated)",
        "Incurrence leverage (non-maintenance)",
        "Incurrence leverage (not a maintenance test)",
        "Incurrence leverage (no maintenance, level stated)",
        "Incurrence leverage: not maintenance.",
    ),
)
def test_standalone_disclosure_allowed_when_maintenance_is_only_negated(test):
    status = "Not tested: no maintenance level stated"
    assert _issues(test, status, pinned=False, test_type="max-ratio (incurrence)") == ()


@pytest.mark.parametrize(
    "test",
    (
        "Maintenance leverage (no incurrence)",
        "Incurrence and maintenance leverage",
        "Incurrence leverage (maintenance), no maintenance level stated",
        "Leverage (maintenance,incurrence)",
        "Leverage (non-incurrence)",
        "Leverage (not an incurrence test)",
    ),
)
def test_standalone_disclosure_refused_for_a_maintenance_or_negated_incurrence_row(test):
    (issue,) = _issues(test, "Not tested: no maintenance level stated", pinned=False)
    assert f"Status: {test}" in issue
