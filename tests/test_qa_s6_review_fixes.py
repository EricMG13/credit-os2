"""S6a review regressions, with expected values from the fix brief."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_facilities import Facility, schedule
from deploy_workflow.owners.cpos_launch import _forecast_issues
from deploy_workflow.owners.cpos_launch_prompts import FACILITY_TREATMENT_RULE, FORECAST_BLOCK
from tests.test_qa_s6_facilities import (
    AK29_FIXTURE,
    MARKER,
    _ak29_cp1,
    _block,
    _cp1,
    _exact,
    _facilities,
    _limits_naming,
    _old_facilities,
    _reference,
    _task,
    _with,
)

REVOLVER = "Revolving Credit Facility"
TERM_LOAN = "Term Loan A"
REPAID_LIMIT = (
    "Term Loan A is repaid at maturity 2027-09-30 (FY2027), as the forward credit model "
    "states; that year bears a full year's interest."
)
MISSING_BASE_UNDRAWN = {"amount": None, "reason": "CP-1 states no base undrawn commitment."}


@pytest.mark.parametrize("maturity", ["2026-03-31", "2025-06-30"])
def test_expiry_before_forecast_is_refused(maturity: str) -> None:
    with pytest.raises(ValueError, match=rf"{REVOLVER}.*before the first forecast year") as error:
        _exact(_with(2, maturity=maturity))
    assert "Leave it out of `facilities`." in str(error.value)


def test_repayment_before_forecast_says_to_omit_the_facility() -> None:
    with pytest.raises(ValueError, match=rf"{TERM_LOAN}.*before the first forecast year") as error:
        _exact(_with(0, maturity="2026-03-31"))
    assert "Leave it out of `facilities`." in str(error.value)


def test_expiry_on_the_first_day_removes_undrawn_from_all_year_ends() -> None:
    exact = _exact(_with(2, maturity="2026-04-01"))
    assert _reference(exact, "undrawn") == [0, 0, 0]


def test_legacy_negative_base_undrawn_is_carried() -> None:
    cp1 = _cp1().replace("| undrawn | 50 |", "| undrawn | -10 |")
    exact = _exact(
        _old_facilities(),
        cp1=cp1,
        undrawn={"amount": "-10", "reason": None, "row": "undrawn", "period": "FY2025"},
    )
    assert _reference(exact, "undrawn") == [-10, -10, -10]


def test_expiry_requires_positive_undrawn() -> None:
    with pytest.raises(ValueError, match=rf"{REVOLVER}.*undrawn"):
        _exact(_with(2, undrawn="0"))


@pytest.mark.parametrize(
    ("undrawn", "limit_suffix", "use_missing_base", "expected_undrawn", "expected_liquidity"),
    [
        (
            None,
            (
                " No undrawn commitment is stated for it, "
                "so none is removed from accessible liquidity."
            ),
            False,
            [50, 50, 50],
            [277, 104, 246],
        ),
        ("0", "", False, [50, 50, 50], [277, 104, 246]),
        (
            "20",
            " Its undrawn 20 leaves accessible liquidity from the end of FY2027.",
            False,
            [50, 30, 30],
            [277, 84, 226],
        ),
        (
            "20",
            " Its undrawn 20 is not deducted, because the base undrawn is not stated.",
            True,
            [None, None, None],
            [None, None, None],
        ),
    ],
)
def test_repaid_facility_limits_and_liquidity(
    undrawn: str | None,
    limit_suffix: str,
    use_missing_base: bool,
    expected_undrawn: list[int | None],
    expected_liquidity: list[int | None],
) -> None:
    facilities = _with(0, undrawn=undrawn)
    facilities[2]["treatment"] = "refinanced"
    base = {"undrawn": MISSING_BASE_UNDRAWN} if use_missing_base else {}
    exact = _exact(facilities, cp1=_cp1(extra=(20,)), **base)
    assert _limits_naming(exact, TERM_LOAN) == [REPAID_LIMIT + limit_suffix]
    assert _reference(exact, "undrawn") == expected_undrawn
    assert _reference(exact, "liquidity") == expected_liquidity


def test_expiry_limit_uses_undrawn_in_published_millions() -> None:
    exact = _exact(_facilities(1000), k=1000)
    assert _limits_naming(exact, REVOLVER) == [
        (
            "Revolving Credit Facility expires on 2027-09-30; its undrawn 50 leaves accessible "
            "liquidity from the end of FY2027."
        )
    ]


def test_expiry_limit_when_base_undrawn_is_missing() -> None:
    exact = _exact(_facilities(), undrawn=MISSING_BASE_UNDRAWN)
    assert _limits_naming(exact, REVOLVER) == [
        (
            "Revolving Credit Facility expires on 2027-09-30. Its undrawn 50 is not deducted, "
            "because the base undrawn is not stated."
        )
    ]


def test_treatment_without_maturity_says_to_omit_the_facility() -> None:
    with pytest.raises(ValueError, match="Senior Notes.*no maturity") as error:
        _exact(_with(1, maturity=None))
    assert "Leave it out of `facilities` so its debt stays in base debt." in str(error.value)


def test_missing_per_facility_treatment_explains_how_to_handle_missing_maturity(
    tmp_path: Path,
) -> None:
    task = _task(tmp_path, f"intro\n\n{MARKER}.\n\n{METHOD_MARK}m")
    (issue,) = _forecast_issues(task, _block(_with(1, maturity=None, treatment=None)))
    assert "Senior Notes" in issue
    assert "Leave out a facility whose maturity date CP-1 does not print" in issue
    assert "its debt stays in base debt" in issue
    assert "assumed" not in issue and "default" not in issue


def test_shortened_facility_instructions() -> None:
    assert FACILITY_TREATMENT_RULE == (
        "\n\nCP-2G facility treatment contract v1. Every row of `facilities` states `treatment`, "
        "what happens at its `maturity` date: `repaid` (the balance is repaid in the year the "
        "date falls in, with that year's interest charged in full), `refinanced` (the balance "
        "is carried) or `expires` (an undrawn facility ends: `balance` is 0 and `undrawn` is "
        "above 0). `undrawn` is the facility's undrawn commitment as CP-1 prints it, in the "
        "block's unit, else null; a `repaid` or `expires` facility's leaves liquidity from "
        "that year's end. Neither may fall before the first forecast year. Leave out a "
        "facility whose maturity date CP-1 does not print: its debt stays in base debt."
    )
    assert '"annual_amortisation", "maturity", "treatment", "undrawn"}' in FORECAST_BLOCK
    assert "`maturity` is YYYY-MM-DD or null. A row's `balance` is its drawn principal." in (
        FORECAST_BLOCK
    )


def test_missing_treatments_are_reported_without_downside_comparison(tmp_path: Path) -> None:
    answer = AK29_FIXTURE.read_text(encoding="utf-8")
    inputs = json.loads(answer.split("```json\n", 1)[1].split("\n```", 1)[0])
    facilities = inputs["facilities"]
    task = _task(tmp_path, f"intro\n\n{MARKER}.\n\n{METHOD_MARK}m")
    task = replace(task, handoffs={"CP-1": _ak29_cp1(facilities).encode()})
    (issue,) = _forecast_issues(task, answer)
    assert "facilities without a `treatment`" in issue
    assert "Receivables facility" in issue
    assert "Revolving facility" in issue


@pytest.mark.parametrize(("index", "name"), [(0, TERM_LOAN), (2, REVOLVER)])
def test_schedule_requires_spans_for_repaid_and_expiring_facilities(index: int, name: str) -> None:
    facility = Facility.model_validate(_facilities()[index])
    with pytest.raises(ValueError, match=rf"{name}.*schedule needs the years"):
        schedule([facility])
