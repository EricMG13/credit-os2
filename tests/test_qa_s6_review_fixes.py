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
    _facility,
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
EXPIRY_GAP = (
    "Revolving Credit Facility: Financial foundation's debt table has no row of that name, "
    "so its balance, undrawn amount and fixed rate were not checked."
)
MISSING_BASE_UNDRAWN = {"amount": None, "reason": "CP-1 states no base undrawn commitment."}


@pytest.mark.parametrize("maturity", ["2026-03-31", "2025-06-30", "2025-12-31"])
def test_expiry_before_forecast_is_refused(maturity: str) -> None:
    with pytest.raises(ValueError, match=rf"{REVOLVER}.*before the first forecast year") as error:
        _exact(_with(2, maturity=maturity))
    assert str(error.value) == (
        f"CP-2G: facility Revolving Credit Facility states `expires` at maturity {maturity}, "
        "before the first forecast year. Leave it out of `facilities`; if `base.undrawn` "
        "still counts it, state that operand as missing, with that reason."
    )


def test_omitted_prior_expiry_leaves_undrawn_and_liquidity_missing_with_reason() -> None:
    exact = _exact(_facilities()[:2], undrawn={"amount": None, "reason": "Expired Dec 31."})
    for key in ("undrawn", "liquidity"):
        assert _reference(exact, key) == [None, None, None]
        assert [year[key]["reason"] for year in exact["outputs"]["REFERENCE"]["years"]] == [
            "Expired Dec 31."
        ] * 3


@pytest.mark.parametrize(
    ("balance", "undrawn", "affected"),
    [
        ("300", None, "`base.debt`"),
        ("300", "20", "`base.debt` or `base.undrawn`"),
        ("0", "20", "`base.undrawn`"),
        ("0", "0", "`base.debt`"),
    ],
)
def test_repayment_before_forecast_names_the_affected_operands(
    balance: str, undrawn: str | None, affected: str
) -> None:
    with pytest.raises(ValueError, match=rf"{TERM_LOAN}.*before the first forecast year") as error:
        _exact(
            _with(0, maturity="2026-03-31", balance=balance, undrawn=undrawn), cp1=_cp1(extra=(20,))
        )
    assert str(error.value) == (
        "CP-2G: facility Term Loan A states `repaid` at maturity 2026-03-31, before the first "
        f"forecast year. Leave it out of `facilities`; if {affected} still counts it, "
        "state that operand as missing, with that reason."
    )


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


def test_expiry_accepts_zero_undrawn_and_removes_none() -> None:
    """D1010: `expires` no longer needs an amount above 0. A stated 0 removes nothing: the
    revolver's undrawn 50 stays at base undrawn 50 in every year (hand: 50 - 0 = 50)."""
    exact = _exact(_with(2, undrawn="0"))
    assert _reference(exact, "undrawn") == [50, 50, 50]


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
        (
            "0",
            (
                " The forward credit model states nothing undrawn for it, "
                "so none is removed from accessible liquidity."
            ),
            False,
            [50, 50, 50],
            [277, 104, 246],
        ),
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
    facilities[2]["undrawn"] = "30"
    base = {"undrawn": MISSING_BASE_UNDRAWN} if use_missing_base else {}
    exact = _exact(facilities, cp1=_cp1(extra=(20, 30)), **base)
    terms = (
        "balance and fixed rate" if undrawn is None else "balance, undrawn amount and fixed rate"
    )
    gap = (
        "Term Loan A: Financial foundation's debt table has no row of that name, "
        f"so its {terms} were not checked."
    )
    assert _limits_naming(exact, TERM_LOAN) == [REPAID_LIMIT + limit_suffix, gap]
    assert _reference(exact, "undrawn") == expected_undrawn
    assert _reference(exact, "liquidity") == expected_liquidity


@pytest.mark.parametrize("scale", [1, 1000])
def test_undrawn_total_counts_only_the_facilities_that_leave(scale: int) -> None:
    """D1010: Revolver B stays (`refinanced`, 30) and is not totalled. The revolver that expires
    states 55: 55 > 50 + 2 x 0.5 = 51, refused in the block's unit (55 and 50, times the scale,
    no dividing words). Stated 50 it is accepted: 50 - 50 = 0 from the second year, and the
    liquidity is the reference key's (cash 54 + 0, 196 + 0)."""
    facilities = _facilities(scale)
    facilities.append(
        _facility("Revolver B", 0, "4.000", "2029-09-30", scale, treatment="refinanced", undrawn=30)
    )
    facilities[2]["undrawn"] = str(55 * scale)
    with pytest.raises(ValueError) as error:
        _exact(facilities, k=scale, cp1=_cp1(scale, extra=(55, 30)))
    assert str(error.value) == (
        f"CP-2G: the facilities that leave have undrawn amounts totalling {55 * scale}, more "
        f"than base undrawn {50 * scale}. Write the amount CP-1 gives as available for each, "
        "after letters of credit and other limits, or null where it gives none or base undrawn "
        "does not count the facility."
    )

    facilities[2]["undrawn"] = str(50 * scale)
    exact = _exact(facilities, k=scale, cp1=_cp1(scale, extra=(55, 30)))
    assert _reference(exact, "undrawn") == [50, 0, 0]
    assert _reference(exact, "liquidity") == [277, 54, 196]


@pytest.mark.parametrize(
    ("treatment", "maturity"), [("refinanced", "2027-09-30"), ("expires", "2029-09-30")]
)
def test_undrawn_cap_does_not_apply_when_nothing_leaves_within_forecast(
    treatment: str, maturity: str
) -> None:
    facilities = _old_facilities()
    facilities[2].update(treatment=treatment, maturity=maturity, undrawn="60")
    exact = _exact(facilities, cp1=_cp1(extra=(60,)))
    assert _reference(exact, "undrawn") == [50, 50, 50]


def test_expiry_limit_uses_undrawn_in_published_millions() -> None:
    exact = _exact(_facilities(1000), k=1000)
    assert _limits_naming(exact, REVOLVER) == [
        (
            "Revolving Credit Facility expires on 2027-09-30; its undrawn 50 leaves accessible "
            "liquidity from the end of FY2027."
        ),
        EXPIRY_GAP,
    ]


def test_expiry_limit_when_base_undrawn_is_missing() -> None:
    exact = _exact(_facilities(), undrawn=MISSING_BASE_UNDRAWN)
    assert _limits_naming(exact, REVOLVER) == [
        (
            "Revolving Credit Facility expires on 2027-09-30. Its undrawn 50 is not deducted, "
            "because the base undrawn is not stated."
        ),
        EXPIRY_GAP,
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
        "\n\nCP-2G facility treatment contract v1. Every `facilities` row states `treatment` "
        "at `maturity`: `repaid` (that year, full year's interest), `refinanced` "
        "(carried) or `expires` (`balance` 0). `undrawn` is the amount CP-1 gives as available "
        "for that facility, after letters of credit and other limits, in the block's unit; "
        "null if CP-1 gives none or `base.undrawn` does not count it. A `repaid` or `expires` "
        "row's leaves liquidity at that year-end; those rows' sum to at most `base.undrawn`. "
        "Omit such a row maturing before the forecast; if `base.debt` or `base.undrawn` still "
        "counts it, state that operand missing."
    )
    assert len(FACILITY_TREATMENT_RULE) == 614  # D1010: counted on the text above
    assert '"annual_amortisation", "maturity", "treatment", "undrawn"}' in FORECAST_BLOCK
    assert "`maturity` is YYYY-MM-DD. A row's `balance` is its drawn principal." in FORECAST_BLOCK
    assert "Leave out a facility with no CP-1 maturity" in FORECAST_BLOCK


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
