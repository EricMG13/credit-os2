"""D920 answer key: check the instrument's own latest row, in the units CP-1 wrote."""

import hashlib
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.credit_os import store
from deploy_workflow.owners import cp2g, cpos_facilities, cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.test_cpos_launch import _built_instruction
from tests.test_qa_s6_facilities import (
    BEFORE_FORECAST,
    MATURITY,
    _block,
    _cp1,
    _facility,
    _reference,
    _task,
)

NAME = "North Revolver"
DEBT_HEADER = (
    "| Instrument | Currency | Principal | Drawn | Commitment | Coupon or Margin | "
    "Spread (bps) | Floor (bps) |"
)
DEBT_SEPARATOR = "| --- | --- | --- | --- | --- | --- | --- | --- |"
LATEST = "| North Revolver | USD | 90 | 20 | 50 | 4.00% | Not applicable | Not applicable |"
OLDER = (
    "\n### FY2024 debt disclosures\n\n"
    "| Instrument | Currency | Principal | Drawn | Commitment | Coupon or Margin | "
    "Spread (bps) | Floor (bps) |\n"
    f"{DEBT_SEPARATOR}\n"
    "| North Revolver | USD | 45 | 45 | 50 | 5.00% | Not applicable | Not applicable |\n"
    "| FY2024 undrawn | USD | 5 | 5 | 5 | Not supplied | Not supplied | Not supplied |\n"
)
OTHER = "| South Revolver | USD | 30 | 30 | 30 | 7.00% | Not applicable | Not applicable |"


PRINTED_RATE = "\nThe revolver's stated rate is 4.00%.\n"


def _register(*rows: str) -> str:
    return "\n".join(("\n### T4.18 Debt instruments\n", DEBT_HEADER, DEBT_SEPARATOR, *rows, ""))


def _maturity_register(*rows: tuple[str, str]) -> str:
    return "\n".join(
        (
            "\n### T4.18 Debt instruments\n",
            f"{DEBT_HEADER} Maturity |",
            f"{DEBT_SEPARATOR} --- |",
            *(f"{row} {maturity} |" for row, maturity in rows),
            "",
        )
    )


def _answer(balance=20, undrawn=30, *, rate="4.00", treatment="repaid", scale=1, **terms):
    facility = _facility(NAME, balance, rate, MATURITY, scale, undrawn=undrawn)
    if treatment is not None:
        facility["treatment"] = treatment
    return _block([facility | terms], k=scale)


def _files(text, source):
    return cpos_forecast.model_files(source.encode(), text.encode())


def _exact(text, source):
    return json.loads(_files(text, source)["forecast_exact.json"])


def _row_limits(exact):
    return [
        limit for limit in exact["scope_limits"] if "Financial foundation's debt table" in limit
    ]


@pytest.mark.parametrize(
    ("text", "terms"),
    [
        # D1010: undrawn 5 is below the row's 30 but CP-1 prints 5 (the FY2024 row), so only the
        # balance is refused.
        (_answer(45, 5), (("balance", "45", "20"),)),
        (_answer(45, 30), (("balance", "45", "20"),)),
        (_answer(rate="7.00"), (("fixed_rate_pct", "7.00", "4.00"),)),
    ],
)
def test_prior_year_and_other_instrument_terms_are_refused(tmp_path: Path, text, terms):
    # Add 30 to the historical text here so the old parser accepts every combination.
    cp1 = _cp1(extra=(30,)) + _register(LATEST, OTHER) + OLDER
    with pytest.raises(ValueError) as refused:
        _files(text, cp1)
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    (issue,) = _forecast_issues(task, text)
    assert "write `facilities` as null and keep the drivers" in issue
    for message in (str(refused.value), issue):
        assert NAME in message
        for field, written, expected in terms:
            suffix = "%" if field.endswith("_pct") else ""
            assert (
                f"{field} {written}{suffix} disagrees with its CP-1 debt row: "
                f"write {field} as {expected}{suffix}"
            ) in message
        assert "undrawn" not in message


@pytest.mark.parametrize(
    ("treatment", "closing", "undrawn"),
    [("repaid", "0", "20"), ("refinanced", "20", "50")],
)
def test_undrawn_is_derived_even_when_not_printed(treatment, closing, undrawn):
    cp1 = _cp1() + _register(LATEST)
    assert "30" not in cp1.split("### T4.18", 1)[1]
    exact = _exact(_answer(treatment=treatment), cp1)
    assert Decimal(exact["facility_schedule"][0]["years"][1]["closing"]) == Decimal(closing)
    assert Decimal(exact["outputs"]["REFERENCE"]["years"][1]["undrawn"]["amount"]) == Decimal(
        undrawn
    )
    assert _row_limits(exact) == []


@pytest.mark.parametrize(
    ("scale", "amounts", "correction"),
    [
        (
            1,
            "20 | 20 | 50",
            (
                "balance 0 disagrees with its CP-1 debt row: write balance as 20 and state "
                "`repaid` or `refinanced`: `expires` is only for a facility with nothing drawn"
            ),
        ),
        (
            1,
            "0 | 0 | 0",
            (
                # D1010: the stated 30 is above a row with nothing undrawn: the above-the-row
                # refusal covers it; "shows nothing undrawn: leave the facility out" is gone.
                "undrawn 30 is more than its commitment less drawn, 0, in CP-1's debt table. "
                "Write the amount CP-1 gives as available for this facility, after letters of "
                "credit and other limits, or null if it gives none or base undrawn does not "
                "count the facility."
            ),
        ),
        (
            1,
            "20 | 20 | 20",
            (  # D1010: the balance is asked for; the undrawn part of the correction is gone
                "balance 0 disagrees with its CP-1 debt row: write balance as 20 and state "
                "`repaid` or `refinanced`: `expires` is only for a facility with nothing drawn"
            ),
        ),
        (
            1000,
            "20,000 | 20,000 | 50,000",
            (
                "balance 0 disagrees with its CP-1 debt row: write balance as 20000 and state "
                "`repaid` or `refinanced`: `expires` is only for a facility with nothing drawn"
            ),
        ),
    ],
    ids=["drawn", "no-commitment", "fully-drawn", "drawn-in-thousands"],
)
def test_expiry_fixture_cannot_override_the_debt_row(tmp_path, scale, amounts, correction):
    cp1 = _cp1(scale, extra=(30,)) + _register(f"| {NAME} | USD | {amounts} | 4.00% | - | - |")
    answer = _answer(balance=0, treatment="expires", scale=scale)
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    with pytest.raises(ValueError) as refused:
        _files(answer, cp1)
    (issue,) = _forecast_issues(task, answer)
    assert f"facility North Revolver {correction}" in str(refused.value)
    assert f"facility North Revolver {correction}" in issue
    if amounts == "20 | 20 | 20":
        assert str(refused.value).count("facility North Revolver") == 1
        assert "leave the facility out" not in str(refused.value)


def test_cp2g_is_told_when_to_keep_debt_repayment(tmp_path):
    instructions = _built_instruction(tmp_path, "CP-2G", ("CP-1", "CP-2G"))
    condition = "When `facilities` is stated, Python ignores `debt_repayment`, so do not vary it."
    assert condition in instructions


def test_cp2g_is_told_to_convert_basis_points_and_accepts_the_result(tmp_path):
    instructions = _built_instruction(tmp_path, "CP-2G", ("CP-1", "CP-2G"))
    assert 'Write spreads or floors stated in bps as percents (325 bps is "3.25").' in instructions
    cp1 = _cp1() + _register(f"| {NAME} | USD | 90 | 20 | 50 | - | 325 | 50 |")
    assert _row_limits(_exact(_floating(), cp1)) == []


def test_null_facilities_uses_the_debt_repayment_driver():
    block = _block([])
    document = json.loads(block.split("```json\n", 1)[1].split("\n```", 1)[0])
    document["facilities"] = None
    document["base_drivers"]["debt_repayment"]["values"] = ["50", "100", "150"]
    answer = f"### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(document)}\n```\n"
    exact = _exact(answer, _cp1())
    # Opening debt is 600, then each year's stated repayment comes off the prior close.
    assert _reference(exact, "closing_debt") == [550, 450, 300]


@pytest.mark.parametrize(
    "register",
    [
        _maturity_register((OTHER, "Not applicable")),
        "",
        _register(LATEST, LATEST.replace("North Revolver", "**NORTH REVOLVER**")),
    ],
    ids=["different-instrument", "only-a-different-table", "ambiguous-name"],
)
def test_no_unique_row_publishes_one_gap(register):
    exact = _exact(_answer(), _cp1(extra=(20, 30)) + PRINTED_RATE + register + OLDER)
    (gap,) = _row_limits(exact)
    for phrase in (NAME, "balance", "fixed rate", "undrawn amount"):
        assert phrase in gap
    assert "T4.18" not in gap


def test_gap_wording_tells_the_three_causes_apart():
    base = _cp1(extra=(20, 30)) + PRINTED_RATE
    absent = _row_limits(_exact(_answer(), base + _register(OTHER)))
    twice = _row_limits(_exact(_answer(), base + _register(LATEST, LATEST)))
    blank = _row_limits(_exact(_answer(), base + _register(LATEST.replace("| 50 |", "| - |"))))
    table = "Financial foundation's debt table"
    assert absent == [
        (
            f"North Revolver: {table} has no row of that name, "
            "so its balance, undrawn amount and fixed rate were not checked."
        ),
        (
            f"{table} gives no readable maturity date for South Revolver, "
            "so it was not checked whether it matures inside the forecast."
        ),
    ]
    assert twice == [
        (
            f"North Revolver: {table} has more than one row of that name, "
            "so its balance, undrawn amount and fixed rate were not checked."
        )
    ]
    assert blank == [
        f"North Revolver: {table} gives no figure for its undrawn amount, so it was not checked."
    ]


def test_missing_commitment_is_the_only_gap():
    cp1 = _cp1(extra=(30,)) + _register(LATEST.replace("| 50 |", "| Not supplied |"))
    (gap,) = _row_limits(_exact(_answer(), cp1))
    assert NAME in gap and "undrawn amount" in gap
    assert "balance" not in gap and "fixed rate" not in gap


def test_a_gap_keeps_the_existing_printed_check():
    cp1 = _cp1() + _register(LATEST.replace("| 50 |", "| Not supplied |"))
    with pytest.raises(ValueError, match="undrawn 30 is not printed in CP-1"):
        _files(_answer(), cp1)


def test_missing_drawn_uses_principal_for_balance_but_not_undrawn():
    cp1 = _cp1(extra=(30,)) + _register(LATEST.replace("| 90 | 20 |", "| 20 | Not supplied |"))
    (gap,) = _row_limits(_exact(_answer(), cp1))
    assert "undrawn amount" in gap and "balance" not in gap
    with pytest.raises(ValueError, match="balance.*45.*20"):
        _exact(_answer(balance=45), cp1 + OLDER)


def _floating(spread="3.25", floor="0.50"):
    return _answer(
        fixed_rate_pct=None, spread_pct=spread, floor_pct=floor, reference_rate=["0.04"] * 3
    )


@pytest.mark.parametrize(
    ("coupon", "cells"),
    [
        ("Not supplied", "325 | 50"),
        ("SOFR + 3.25%, 0.50% floor", "325 | 50"),
        ("SOFR + 3.25%, 0.50% floor", "Not supplied | Not supplied"),
    ],
)
def test_spread_and_floor_are_independent(coupon, cells):
    cp1 = _cp1(extra=(30,)) + _register(f"| {NAME} | USD | 90 | 20 | 50 | {coupon} | {cells} |")
    exact = _exact(_floating(), cp1)
    assert _row_limits(exact) == []
    assert Decimal(exact["facility_schedule"][0]["years"][0]["rate"]) == Decimal("0.0725")
    with pytest.raises(ValueError) as refused:
        _exact(_floating("0.50", "3.25"), cp1)
    assert "spread_pct 0.50% disagrees with its CP-1 debt row: write spread_pct as 3.25%" in str(
        refused.value
    )
    assert "floor_pct 3.25% disagrees with its CP-1 debt row: write floor_pct as 0.50%" in str(
        refused.value
    )


@pytest.mark.parametrize("coupon", ["SOFR + 4.25%, 1.50% floor", "SOFR + 425 bps, 1.50% floor"])
def test_bps_wins_over_conflicting_coupon_text(coupon):
    cp1 = _cp1(extra=(30,)) + _register(f"| {NAME} | USD | 90 | 20 | 50 | {coupon} | 325 | 50 |")
    assert _row_limits(_exact(_floating(), cp1)) == []
    with pytest.raises(ValueError) as refused:
        _files(_floating("4.25", "1.50"), cp1)
    assert "spread_pct 4.25% disagrees with its CP-1 debt row: write spread_pct as 3.25%" in str(
        refused.value
    )
    assert "floor_pct 1.50% disagrees with its CP-1 debt row: write floor_pct as 0.50%" in str(
        refused.value
    )


@pytest.mark.parametrize(
    ("coupon", "written", "gap"),
    [
        ("SOFR + 2.25%; unused fee 0.5%", {"fixed_rate_pct": None, "spread_pct": "2.25"}, "spread"),
        (
            "SOFR + 250 bps; 0.50% unused fee",
            {"fixed_rate_pct": None, "spread_pct": "0.50"},
            "spread",
        ),
        ("Prime - 0.25%", {"fixed_rate_pct": None, "spread_pct": "0.25"}, "spread"),
        ("Euribor margin 3.50%", {"fixed_rate_pct": None, "spread_pct": "3.50"}, "spread"),
        ("Floating 3.25%", {"fixed_rate_pct": None, "spread_pct": "3.25"}, "spread"),
        ("Prime 3.25%", {"fixed_rate_pct": None, "spread_pct": "3.25"}, "spread"),
        (
            "SOFR + 3.00%; 0.50% unused fee",
            {"fixed_rate_pct": None, "spread_pct": "3.00"},
            "spread",
        ),
        (
            "SOFR + 3.25%; 0.50% unused fee and no floor",
            {"fixed_rate_pct": None, "spread_pct": "3.25"},
            "spread",
        ),
        (
            "SOFR + 3.25%; 0.50% fee no floor",
            {"fixed_rate_pct": None, "spread_pct": "3.25"},
            "spread",
        ),
        (
            "SOFR plus 250 bps + 0.10%",
            {"fixed_rate_pct": None, "spread_pct": "0.10"},
            "spread",
        ),
        (
            "Term SOFR + 2% or base + 1%, with step-downs",
            {"fixed_rate_pct": None, "spread_pct": "2"},
            "spread",
        ),
        (
            "4% contractual, 5% effective stated, swap pays 3%",
            {"fixed_rate_pct": "4"},
            "fixed rate",
        ),
        ("5% weighted-average discount rate", {"fixed_rate_pct": "5"}, "fixed rate"),
        ("Not supplied: indicative 5%", {"fixed_rate_pct": "5"}, "fixed rate"),
        ("SOFR + 3.25% (0.50% floor]", {"fixed_rate_pct": None, "spread_pct": "3.25"}, "spread"),
        ("5.875% cash / 6.625% PIK", {"fixed_rate_pct": "5.875"}, "fixed rate"),
    ],
)
def test_ambiguous_coupon_is_a_gap(coupon, written, gap):
    cp1 = _cp1(extra=(30,)) + _register(
        f"| {NAME} | USD | 90 | 20 | 50 | {coupon} | Not supplied | Not supplied |"
    )
    reference = ["0.04"] * 3 if "spread_pct" in written else None
    text = _answer(reference_rate=reference, **written)
    (line,) = _row_limits(_exact(text, cp1 + f"\n{coupon}\n"))
    assert f"gives no figure for its {gap}" in line


def _coupon_cp1(coupon):
    row = f"| {NAME} | USD | 90 | 20 | 50 | {coupon} | Not supplied | Not supplied |"
    return _cp1(extra=(30,)) + _register(row) + f"\n{coupon}\n"


@pytest.mark.parametrize(
    ("coupon", "figure"),
    [
        ("SONIA plus 3.25%", "3.25"),
        ("SOFR + 3.25%", "3.25"),
        ("Term SOFR + 3.25%", "3.25"),
        ("Term SOFR plus 2.50%", "2.50"),
        ("+ 3.25%", "3.25"),
        ("plus 3.25%", "3.25"),
    ],
)
def test_floating_wording_settles_the_spread_and_refuses_a_fixed_rate(coupon, figure):
    cp1 = _coupon_cp1(coupon)
    floating = _answer(fixed_rate_pct=None, spread_pct=figure, reference_rate=["0.04"] * 3)
    assert _row_limits(_exact(floating, cp1)) == []
    wrong = _answer(fixed_rate_pct=None, spread_pct="9.99", reference_rate=["0.04"] * 3)
    with pytest.raises(ValueError) as refused:
        _files(wrong, cp1 + "\n9.99%\n")
    assert (
        f"spread_pct 9.99% disagrees with its CP-1 debt row: write spread_pct as {figure}%"
        in str(refused.value)
    )
    with pytest.raises(ValueError) as wrong_kind:
        _files(_answer(rate=figure), cp1)
    assert (
        f"its CP-1 debt row is floating: write spread_pct as {figure}% with reference_rate, "
        "and fixed_rate_pct as null"
    ) in str(wrong_kind.value)


@pytest.mark.parametrize(
    ("coupon", "figure"), [("6.000% fixed", "6.000"), ("5.875%", "5.875"), ("4.00%", "4.00")]
)
def test_plain_coupon_settles_the_fixed_rate_and_refuses_a_spread(coupon, figure):
    cp1 = _coupon_cp1(coupon)
    assert _row_limits(_exact(_answer(rate=figure), cp1)) == []
    with pytest.raises(ValueError) as refused:
        _files(_answer(rate="9.99"), cp1 + "\n9.99%\n")
    assert (
        f"fixed_rate_pct 9.99% disagrees with its CP-1 debt row: write fixed_rate_pct as {figure}%"
        in str(refused.value)
    )
    floating = _answer(fixed_rate_pct=None, spread_pct=figure, reference_rate=["0.04"] * 3)
    with pytest.raises(ValueError) as wrong_kind:
        _files(floating, cp1)
    assert (
        f"its CP-1 debt row is fixed: write fixed_rate_pct as {figure}% "
        "and the other rate fields as null"
    ) in str(wrong_kind.value)


@pytest.mark.parametrize("coupon", ["Floating; 8.1% all-in", "Fixed 8.1% effective"])
def test_all_in_or_effective_percent_is_a_gap_for_both_kinds(coupon):
    cp1 = _coupon_cp1(coupon)
    (fixed,) = _row_limits(_exact(_answer(rate="8.1"), cp1))
    assert "gives no figure for its fixed rate" in fixed
    floating = _answer(fixed_rate_pct=None, spread_pct="8.1", reference_rate=["0.04"] * 3)
    (spread,) = _row_limits(_exact(floating, cp1))
    assert "gives no figure for its spread" in spread


@pytest.mark.parametrize(
    "coupon",
    [
        "Term SOFR + 3.25%; 0.50% SOFR floor",
        "Term SOFR + 3.25%; 0.50% Term SOFR floor",
        "Term SOFR + 3.25% (floor of 0.50%)",
        "Term SOFR + 3.25% [0.50% floor]",
    ],
)
def test_whole_spread_coupon_allows_one_floor_phrase(coupon):
    assert _row_limits(_exact(_floating(), _coupon_cp1(coupon))) == []


def _typed_register(row, rate_type):
    return _register(row).replace(
        f"{DEBT_HEADER}\n{DEBT_SEPARATOR}\n{row}",
        f"{DEBT_HEADER} Rate Type |\n{DEBT_SEPARATOR} --- |\n{row} {rate_type} |",
    )


@pytest.mark.parametrize("rate_type", ["Floating", ""])
def test_bps_settles_floating_rate_over_plain_coupon(rate_type):
    row = f"| {NAME} | USD | 20 | 20 | 50 | 5.50% | 150 | Not applicable |"
    cp1 = _cp1() + _typed_register(row, rate_type)
    with pytest.raises(ValueError) as wrong_kind:
        _files(_answer(rate="5.50"), cp1)
    assert (
        "its CP-1 debt row is floating: write spread_pct as 1.50% with reference_rate, "
        "and fixed_rate_pct as null"
    ) in str(wrong_kind.value)
    floating = _floating("1.50", None)
    assert _row_limits(_exact(floating, cp1)) == []
    with pytest.raises(ValueError, match=r"write spread_pct as 1\.50%"):
        _files(_floating("5.50", None), cp1)


def test_fixed_rate_type_takes_precedence_over_bps():
    row = f"| {NAME} | USD | 20 | 20 | 50 | 4% fixed | 150 | 50 |"
    cp1 = _cp1() + _typed_register(row, "Fixed") + "\n3.25% and 1.50%\n"
    assert _row_limits(_exact(_answer(), cp1)) == []
    with pytest.raises(ValueError) as wrong_kind:
        _files(_floating("3.25", "1.50"), cp1)
    assert (
        "its CP-1 debt row is fixed: write fixed_rate_pct as 4% and the other rate fields as null"
    ) in str(wrong_kind.value)


@pytest.mark.parametrize("rate_type", ["", "not stated", "Not applicable"])
def test_unspecified_rate_type_uses_whole_coupon(rate_type):
    row = f"| {NAME} | USD | 20 | 20 | 50 | SOFR plus 3.25% | - | - |"
    cp1 = _cp1() + _typed_register(row, rate_type)
    assert _row_limits(_exact(_floating("3.25", None), cp1)) == []


@pytest.mark.parametrize("rate_type", ["Variable", "Mixed", "Floating (hedged)"])
def test_bps_settles_floating_terms_with_other_rate_types(rate_type):
    row = f"| {NAME} | USD | 20 | 20 | 50 | 4.00% | 325 | 50 |"
    cp1 = _cp1() + _typed_register(row, rate_type) + "\nSouth Term Loan pays 7.00%.\n"
    assert _row_limits(_exact(_floating(), cp1)) == []
    with pytest.raises(ValueError) as wrong_kind:
        _files(_answer(rate="7.00"), cp1)
    assert (
        "its CP-1 debt row is floating: write spread_pct as 3.25% with reference_rate, "
        "and fixed_rate_pct as null"
    ) in str(wrong_kind.value)
    assert "write floor_pct as 0.50%" in str(wrong_kind.value)


@pytest.mark.parametrize(
    ("rate_type", "answer", "term"),
    [
        ("Fixed", _answer(rate="7.00"), "fixed rate"),
        ("Variable", _answer(rate="7.00"), "fixed rate"),
        ("Floating", _floating("3.25", None), "spread"),
    ],
)
def test_rate_type_without_a_row_rate_leaves_a_gap(rate_type, answer, term):
    row = f"| {NAME} | USD | 20 | 20 | 50 | - | - | - |"
    cp1 = _cp1() + _typed_register(row, rate_type) + "\nSouth Term Loan pays 7.00% or 3.25%.\n"
    (gap,) = _row_limits(_exact(answer, cp1))
    assert f"gives no figure for its {term}" in gap


@pytest.mark.parametrize(
    ("terms", "text", "gap"),
    [
        ("-20 | 50 | 4% | - | -", _answer(), "balance and undrawn amount"),
        ("20 | 50 | -5.00% | - | -", _answer(), "fixed rate"),
        ("20 | 50 | Prime - 0.25% | -25 | 50", _floating(), "spread"),
        ("20 | 50 | SOFR + 3.25% | -25 | 50", _floating(), "spread"),
        ("20 | 50 | SOFR + 3.25%, 0.50% floor | 325 | -25", _floating(), "floor"),
        ("20 | 50 | 5.12345% | - | -", _answer(), "fixed rate"),
    ],
    ids=[
        "negative-drawn",
        "negative-fixed",
        "negative-spread",
        "negative-bps-beats-coupon",
        "negative-floor",
        "overprecise-fixed",
    ],
)
def test_unusable_debt_row_figures_are_gaps(terms, text, gap):
    cp1 = (
        _cp1(extra=(20, 30))
        + _register(f"| {NAME} | USD | 90 | {terms} |")
        + "\n4.00%, 3.25%, 0.50%\n"
    )
    (line,) = _row_limits(_exact(text, cp1))
    assert f"its {gap} could not be checked against" in line


def test_overdrawn_row_has_a_floor_of_zero_not_a_gap():
    """D1010: drawn 20 on commitment 10 gives commitment less drawn -10, floored at 0.
    Undrawn 30 is above it (refused); 0 and null are accepted with no undrawn gap."""
    cp1 = _cp1(extra=(20, 30)) + _register(f"| {NAME} | USD | 90 | 20 | 10 | 4% | - | - |")
    with pytest.raises(ValueError) as refused:
        _files(_answer(), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver undrawn 30 is more than its commitment less drawn, 0, "
        "in CP-1's debt table. Write the amount CP-1 gives as available for this facility, "
        "after letters of credit and other limits, or null if it gives none or base undrawn "
        "does not count the facility."
    )
    for undrawn in (0, None):
        assert _row_limits(_exact(_answer(undrawn=undrawn), cp1)) == []


@pytest.mark.parametrize(
    ("terms", "answer", "correction"),
    [
        ("31% | - | -", _answer(), "fixed_rate_pct 31% exceeds 30%"),
        ("- | 2100 | 50", _floating(), "spread_pct 21.00% exceeds 20%"),
        ("- | 325 | 1100", _floating(), "floor_pct 11.00% exceeds 10%"),
        ("- | 325 | 1100", _floating(floor=None), "floor_pct 11.00% exceeds 10%"),
        ("5.123400% | - | -", _answer(), "write fixed_rate_pct as 5.1234%"),
    ],
    ids=[
        "fixed-above-ceiling",
        "spread-above-ceiling",
        "floor-above-ceiling",
        "null-floor-above-ceiling",
        "trailing-zeros",
    ],
)
def test_debt_row_figures_give_only_usable_corrections(terms, answer, correction):
    cp1 = _cp1(extra=(30,)) + _register(f"| {NAME} | USD | 90 | 20 | 50 | {terms} |")
    with pytest.raises(ValueError) as refused:
        _files(answer, cp1 + "\n4.00%, 3.25%, 0.50%\n")
    assert correction in str(refused.value)
    if "exceeds" in correction:
        assert "leave the facility out" in str(refused.value)
        assert "write " not in str(refused.value)


def test_unrepresentable_drawn_amount_does_not_get_a_correction():
    cp1 = _cp1(1000) + _register(
        f"| {NAME} | USD | 20,000.25 | 20,000.25 | 50,000.25 | 4.00% | - | - |"
    )
    with pytest.raises(ValueError) as refused:
        _files(_answer(balance=0, treatment="expires", scale=1000), cp1)
    message = str(refused.value)
    assert "balance" in message and "20000.25" in message
    assert "leave the facility out" in message and "write balance as" not in message


@pytest.mark.parametrize(
    ("coupon", "spread_cell", "floor_cell"),
    [
        ("SOFR + 3.25%, 1.50% floor", "325", "150"),
        ("SOFR + 3.25%, 1.50% floor", "325", "Not stated"),
        ("SOFR + 325 bps, 1.50% floor", "Not stated", "Not stated"),
    ],
)
def test_null_floor_requires_the_stated_positive_floor(tmp_path, coupon, spread_cell, floor_cell):
    cp1 = _cp1() + _register(
        f"| {NAME} | USD | 20 | 20 | 50 | {coupon} | {spread_cell} | {floor_cell} |"
    )
    terms = {"fixed_rate_pct": None, "spread_pct": "3.25", "reference_rate": ["0.005"] * 3}
    accepted = _answer(floor_pct="1.50", **terms)
    assert _reference(_exact(accepted, cp1), "interest")[0] == Decimal("35.75")
    missing = _answer(floor_pct=None, **terms)
    correction = (
        "facility North Revolver states no floor_pct; its CP-1 debt row states one: "
        "write floor_pct as 1.50%"
    )
    with pytest.raises(ValueError) as refused:
        _files(missing, cp1)
    assert correction in str(refused.value)
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    (issue,) = _forecast_issues(task, missing)
    assert correction in issue
    assert "write `facilities` as null and keep the drivers" in issue


@pytest.mark.parametrize("floor_bps", ["0", "Not stated"])
def test_zero_or_unstated_floor_may_be_null(floor_bps):
    cp1 = _cp1() + _register(f"| {NAME} | USD | 20 | 20 | 50 | SOFR + 3.25% | 325 | {floor_bps} |")
    assert _row_limits(_exact(_floating("3.25", None), cp1)) == []


@pytest.mark.parametrize("treatment", ["repaid", "refinanced"])
def test_null_undrawn_keeps_liquidity_and_discloses_only_repayment(treatment):
    exact = _exact(_answer(undrawn=None, treatment=treatment), _cp1() + _register(LATEST))
    assert _reference(exact, "undrawn") == [50, 50, 50]
    limits = [line for line in exact["scope_limits"] if NAME in line and "undrawn" in line]
    expected = (
        "North Revolver is repaid at maturity 2027-09-30 (FY2027), as the forward credit model "
        "states; that year bears a full year's interest. No undrawn commitment is stated for it, "
        "so none is removed from accessible liquidity."
    )
    assert limits == ([expected] if treatment == "repaid" else [])


def test_amounts_compared_before_scaling():
    cp1 = _cp1(1000) + _register("| North Revolver | USD | 90,000 | 20,000 | 50,000 | 4% | - | - |")
    exact = _exact(_answer(scale=1000), cp1)
    (facility,) = exact["facilities"]
    assert Decimal(facility["balance"]) == 20
    assert Decimal(facility["undrawn"]) == 30
    assert _row_limits(exact) == []


@pytest.mark.parametrize(
    ("text", "cp1", "reason"),
    [
        (
            _answer(maturity=BEFORE_FORECAST),
            _cp1(extra=(30,)) + PRINTED_RATE,
            "before the first forecast year",
        ),
        (
            _answer(undrawn=60),
            _cp1(extra=(60,)) + PRINTED_RATE,
            # D1010: the total message's new opening still gets the facility advice
            (
                "the facilities that leave have undrawn amounts totalling 60, more than base "
                "undrawn 50"
            ),
        ),
    ],
)
def test_schedule_refusals_keep_forecast_drivers(tmp_path, text, cp1, reason):
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1.encode()})
    (issue,) = _forecast_issues(task, text)
    assert issue.startswith("Forecast inputs: CP-2G: ") and reason in issue
    assert "write `facilities` as null and keep the drivers" in issue


def _legacy_files():
    return _files(_answer(45, 5, rate="5.00", treatment=None), _cp1() + _register(LATEST) + OLDER)


def test_untreated_facility_publishes_the_base_bytes():
    files = _legacy_files()
    exact = json.loads(files["forecast_exact.json"])
    assert exact["facilities"][0]["balance"] == "45"
    assert exact["facilities"][0]["undrawn"] == "5"
    assert _row_limits(exact) == []
    digest = hashlib.sha256(b"".join(files[name] for name in sorted(files))).hexdigest()
    # Recorded from 34ec9fb6f before changing production code.
    assert digest == "16848b382545505b50bde1d363d6ef85754811035a05c070db9804d5a9dc096a"


@given(st.integers(0, 600), st.integers(0, 30), st.booleans())
def test_changing_another_row_cannot_change_the_verdict(other_drawn, other_rate, valid):
    other = f"| South Revolver | USD | {other_drawn} | {other_drawn} | 70 | {other_rate}% | - | - |"
    cp1 = _cp1() + _maturity_register((other, "Not applicable"), (LATEST, MATURITY))
    if valid:
        assert _row_limits(_exact(_answer(), cp1)) == []
    else:
        with pytest.raises(ValueError, match="balance.*45.*20"):
            _exact(_answer(45, 30), cp1)


def test_omitted_revolver_is_disclosed_without_removing_undrawn_liquidity():
    revolver = "| Revolver B | USD | 0 | 0 | 40 | SOFR + 2.00% | 200 | Not applicable |"
    cp1 = _cp1() + _maturity_register((LATEST, "2031-01-01"), (revolver, "2027-09-30"))
    exact = _exact(_answer(treatment="refinanced", maturity="2031-01-01"), cp1)
    years = exact["outputs"]["REFERENCE"]["years"]
    assert [Decimal(year["undrawn"]["amount"]) for year in years] == [50, 50, 50]
    assert [Decimal(year["liquidity"]["amount"]) for year in years] == [
        Decimal("274.4"),
        Decimal("398.8"),
        Decimal("523.2"),
    ]
    assert [line for line in exact["scope_limits"] if "Revolver B" in line] == [
        (
            "Revolver B matures on 2027-09-30, inside the forecast, and is not a stated facility: "
            "its debt is not repaid here, and no undrawn amount of it is removed from "
            "accessible liquidity."
        )
    ]


TERM_LOAN = "| South Term Loan | USD | 30 | 30 | 30 | 7.00% | Not applicable | Not applicable |"


@pytest.mark.parametrize(
    ("maturity", "lead"),
    [
        ("2028-05-24", "South Term Loan matures on 2028-05-24, inside the forecast"),
        ("2029-03-31", "South Term Loan matures on 2029-03-31, inside the forecast"),
        ("2026-03-31", "South Term Loan matures on 2026-03-31, before the forecast"),
        ("2029-04-01", None),
    ],
)
def test_omitted_term_loan_uses_actual_forecast_dates(maturity, lead):
    cp1 = _cp1() + _maturity_register((LATEST, MATURITY), (TERM_LOAN, maturity))
    exact = _exact(_answer(treatment="refinanced"), cp1)
    assert [line for line in exact["scope_limits"] if "South Term Loan" in line] == (
        []
        if lead is None
        else [
            (
                f"{lead}, and is not a stated facility: its debt is not repaid here, "
                "and no undrawn amount of it is removed from accessible liquidity."
            )
        ]
    )
    years = exact["outputs"]["REFERENCE"]["years"]
    assert [Decimal(year["closing_debt"]["amount"]) for year in years] == [600, 600, 600]


@pytest.mark.parametrize(
    ("maturity", "expected"),
    [
        ("2028", True),
        ("2028 (day not read)", True),
        ("2029", True),
        ("2028-02-30", True),
        ("Not supplied: multiple leases", True),
        ("September 30, 2027", True),
        ("Repayment depends on revenue", True),
        ("2035", False),
        ("2035, day not stated", False),
        ("**Not applicable**", False),
    ],
)
def test_omitted_facility_without_a_day(maturity, expected):
    cp1 = _cp1() + _maturity_register((LATEST, MATURITY), (TERM_LOAN, maturity))
    limits = [line for line in _exact(_answer(), cp1)["scope_limits"] if "South Term Loan" in line]
    unreadable = (
        "Financial foundation's debt table gives no readable maturity date for South Term Loan, "
        "so it was not checked whether it matures inside the forecast."
    )
    assert limits == ([unreadable] if expected else [])


def test_undated_facilities_share_one_limit_and_financing_adjustment_is_skipped():
    adjustment = "| Financing cost adjustment | Not applicable | -5 | - | - | - | - | - |"
    cp1 = _cp1() + _maturity_register(
        (LATEST, MATURITY),
        (TERM_LOAN, "2028"),
        (OTHER, "Not supplied: multiple leases"),
        (adjustment, "2028-01-01"),
    )
    exact = _exact(_answer(), cp1)
    assert _row_limits(exact) == [
        (
            "Financial foundation's debt table gives no readable maturity date for South Term Loan "
            "and South Revolver, so it was not checked whether they mature inside the forecast."
        )
    ]
    assert all("Financing cost adjustment" not in line for line in exact["scope_limits"])


def test_no_omission_for_stated_name_with_emphasis_and_case_difference():
    row = LATEST.replace(NAME, "**NORTH REVOLVER**")
    cp1 = _cp1() + _maturity_register((row, MATURITY))
    limits = _exact(_answer(), cp1)["scope_limits"]
    assert all("NORTH REVOLVER" not in line for line in limits)
    assert not any("is not a stated facility:" in line for line in limits)


def test_untreated_answer_with_omitted_maturity_preserves_each_file():
    cp1 = _cp1() + _maturity_register((LATEST, MATURITY), (OTHER, "2028-05-24")) + OLDER
    files = _files(_answer(45, 5, rate="5.00", treatment=None), cp1)
    # Hashes recorded from 14031033b before changing production code.
    assert {name: hashlib.sha256(data).hexdigest() for name, data in files.items()} == {
        "annual.md": "a3bd343a137ac89719eb97afa69412f45d688c04113ef944b5fca8e38d961faf",
        "forecast.md": "b1e55670a22cdb11f291fa0a93da73d01831980e949d9de14e0ffd72b33aef24",
        "forecast_exact.json": "8d8b883c6cbf39fe7030dbbb0ef1f22f4df212f5a0508bde75355cbe67814bc3",
        "calculation.json": "ec7fc9a688a02a1db68265d6081f4c8b4f8ce3248169978dc6a74165b50184ca",
        "quarter.md": "2ebd4cd19a8d654820261be9ed74bfecc81da5ebf89b39fbc2d963434a49e74f",
    }


NO_FACILITY_LIMIT = (
    "The forecast carries no facility detail: no facility's maturity, repayment or undrawn "
    "expiry is reflected in its debt, interest or liquidity."
)
UNCHECKED_INTEREST_LIMIT = "The downside's interest was not checked against the stress case."
OMITTED_REVOLVER = (
    "South Revolver matures on 2027-09-30, inside the forecast, and is not a stated facility: "
    "its debt is not repaid here, and no undrawn amount of it is removed from accessible liquidity."
)


def _s6e_answer(
    schema=2, *, stated=False, declined=False, scope_limits=(UNCHECKED_INTEREST_LIMIT,)
):
    facilities = [_facility(NAME, 20, "6.00", MATURITY, treatment="refinanced", undrawn=30)]
    document = json.loads(_block(facilities).split("```json\n", 1)[1].split("\n```", 1)[0])
    document.update(
        schema_version=f"cpos-forecast-inputs/{schema}",
        facilities=facilities if stated else None,
        currency="USD",
        scale=1,
        downside_shock={
            "ebitda_decline": "0.10",
            "rate_increase": "0",
            "rate_increase_base": "36",
        },
        scope_limits=list(scope_limits),
    )
    if declined:
        for driver in document["base_drivers"].values():
            driver["values"] = [None] * 3
        document["downside_shock"] = None
    # At 6% on 600, interest is 36 in every year. Base EBITDA of 300 less interest,
    # 100 tax and working capital, and 40 capex yields 124 each year; downside yields 94.
    tables = """## Findings

### T2H.4 Forecast cash flow

| Period | Case | FCF (USD m) |
| --- | --- | --- |
| FY2026 | Base | 124 |
| FY2027 | Base | 124 |
| FY2028 | Base | 124 |
| FY2026 | Downside | 94 |
| FY2027 | Downside | 94 |
| FY2028 | Downside | 94 |

### T2H.5 Forecast debt and cash

| Period | Case | Interest (USD m) | Closing debt / cash (USD m) |
| --- | --- | --- | --- |
| FY2026 | Base | 36 | 600 / 224 |
| FY2027 | Base | 36 | 600 / 348 |
| FY2028 | Base | 36 | 600 / 472 |
| FY2026 | Downside | 36 | 600 / 194 |
| FY2027 | Downside | 36 | 600 / 288 |
| FY2028 | Downside | 36 | 600 / 382 |

### T2H.6 Forecast credit metrics

| Period | Case | Gross / net leverage (x) | Coverage (x) |
| --- | --- | --- | --- |
| FY2026 | Base | 2.00x / 1.25x | 8.33x |
| FY2027 | Base | 2.00x / 0.84x | 8.33x |
| FY2028 | Base | 2.00x / 0.43x | 8.33x |
| FY2026 | Downside | 2.22x / 1.50x | 7.50x |
| FY2027 | Downside | 2.22x / 1.16x | 7.50x |
| FY2028 | Downside | 2.22x / 0.81x | 7.50x |

"""
    return (
        f"{tables}### Forecast inputs (machine-readable)\n\n```json\n{json.dumps(document)}\n```\n"
    )


@pytest.mark.parametrize(
    "debt_table",
    ["", _maturity_register((OTHER, MATURITY), (LATEST, MATURITY))],
    ids=["without-debt-table", "with-maturing-debt"],
)
def test_s6e_published_v2_without_facilities_discloses_scope_once(debt_table):
    answer = _s6e_answer()
    files = _files(answer, _cp1() + debt_table)
    assert files["forecast.md"] == answer.encode()
    limits = json.loads(files["forecast_exact.json"])["scope_limits"]
    assert limits.count(NO_FACILITY_LIMIT) == 1
    assert limits.index(UNCHECKED_INTEREST_LIMIT) < limits.index(NO_FACILITY_LIMIT)
    assert OMITTED_REVOLVER not in limits
    grid, problem = store.read_cashflow(files, None)
    assert problem is None
    assert grid["limits"].count(NO_FACILITY_LIMIT) == 1


def test_s6e_published_v2_keeps_written_no_facility_limit_once():
    answer = _s6e_answer(scope_limits=(UNCHECKED_INTEREST_LIMIT, NO_FACILITY_LIMIT))
    files = _files(answer, _cp1())
    published_limits = json.loads(files["forecast_exact.json"])["scope_limits"]
    grid, problem = store.read_cashflow(files, None)
    assert problem is None
    for limits in (published_limits, grid["limits"]):
        assert limits.count(NO_FACILITY_LIMIT) == 1
        assert limits.index(UNCHECKED_INTEREST_LIMIT) < limits.index(NO_FACILITY_LIMIT)


def test_s6e_v1_without_facilities_preserves_each_file():
    cp1 = _cp1() + _maturity_register((OTHER, MATURITY), (LATEST, MATURITY))
    files = _files(_s6e_answer(1), cp1)
    # Recorded on 4a7f5deac before changing production code.
    assert {name: hashlib.sha256(data).hexdigest() for name, data in files.items()} == {
        "annual.md": "bf2c5e0137d114eb491b7ab378cc0e3cf9dc59cd730b8cb2011fdd631cce89ff",
        "forecast.md": "02f44beef23bd66bc08e8e9f3cfec24b8a75bc4cdddac692ab31dd913f0a5971",
        "forecast_exact.json": "23ab10ea0d0a12d1543c10325020f8fcbf59449e114dc2a863e8138e446fabcb",
        "calculation.json": "32b1663561bfa24251be809b3eb0e405f6990a0ffaa8ef545b0d6fddacbc97ae",
        "quarter.md": "2ebd4cd19a8d654820261be9ed74bfecc81da5ebf89b39fbc2d963434a49e74f",
    }


def test_s6e_v2_with_a_treated_facility_keeps_the_specific_omission():
    row = LATEST.replace("4.00%", "6.00%")
    cp1 = _cp1() + _maturity_register((row, MATURITY), (OTHER, MATURITY))
    limits = _exact(_s6e_answer(stated=True), cp1)["scope_limits"]
    assert NO_FACILITY_LIMIT not in limits
    assert [line for line in limits if "South Revolver" in line] == [OMITTED_REVOLVER]


def test_s6e_declined_v2_does_not_publish_a_forecast():
    cp1 = _cp1() + _maturity_register((OTHER, MATURITY))
    with pytest.raises(ValueError, match="no forecast drivers, so no forecast was computed"):
        _files(_s6e_answer(declined=True), cp1)


def test_inexact_commitment_or_drawn_cell_does_not_crash(tmp_path):
    huge = "1" + "0" * 38 + "1"
    assert cpos_forecast._signed_or_none(huge) is None
    assert cpos_forecast._signed_or_none(f"-{huge}") is None

    cp1_comm = _cp1(extra=(30,)) + _register(f"| {NAME} | USD | 90 | 20 | {huge} | 4.00% | - | - |")
    text = _answer(undrawn=30)
    assert cpos_forecast.parse(text, cp1_comm).facilities is not None
    task = replace(_task(tmp_path, ""), handoffs={"CP-1": cp1_comm.encode()})
    assert _forecast_issues(task, text) == ()
    (gap,) = _row_limits(_exact(text, cp1_comm))
    assert "gives no figure for its undrawn amount" in gap

    cp1_pos_drawn = _cp1(extra=(30,)) + _register(
        f"| {NAME} | USD | 20 | {huge} | 50 | 4.00% | - | - |"
    )
    assert cpos_forecast.parse(text, cp1_pos_drawn).facilities is not None
    assert "gives no figure for its undrawn amount" in _row_limits(_exact(text, cp1_pos_drawn))[0]

    cp1_neg = _cp1(extra=(30,)) + _register(
        f"| {NAME} | USD | 20 | -{huge} | 50 | 4.00% | -{huge} | -{huge} |"
    )
    assert cpos_forecast.parse(text, cp1_neg).facilities is not None
    assert "gives no figure for its undrawn amount" in _row_limits(_exact(text, cp1_neg))[0]


def test_zero_bps_on_fixed_coupon_classifies_as_fixed_and_checks_rate():
    row = f"| {NAME} | USD | 90 | 20 | 50 | 4.00% | 0 | 0 |"
    cp1 = _cp1(extra=(30,)) + _register(row) + "\nOther loan pays 9.99%.\n"
    assert _row_limits(_exact(_answer(rate="4.00"), cp1)) == []
    with pytest.raises(ValueError, match="write fixed_rate_pct as 4.00%"):
        _files(_answer(rate="9.99"), cp1)
    with pytest.raises(
        ValueError, match="its CP-1 debt row is fixed: write fixed_rate_pct as 4.00%"
    ):
        _files(_floating("3.25", None), cp1)

    cp1_var = _cp1(extra=(30,)) + _typed_register(row, "Variable")
    (gap,) = _row_limits(_exact(_answer(rate="4.00"), cp1_var))
    assert "gives no figure for its fixed rate" in gap
    cp1_flt = _cp1(extra=(30,)) + _typed_register(row, "Floating")
    assert _row_limits(_exact(_floating("0", None), cp1_flt)) == []


def test_zero_floor_bps_alongside_nonzero_spread_bps_keeps_zero_floor():
    cp1 = _cp1(extra=(30,)) + _register(f"| {NAME} | USD | 90 | 20 | 50 | 4.00% | 400 | 0 |")
    assert _row_limits(_exact(_floating("4.00", "0"), cp1)) == []
    with pytest.raises(ValueError) as refused:
        _files(_floating("4.00", "0.50"), cp1)
    expected = "floor_pct 0.50% disagrees with its CP-1 debt row: write floor_pct as 0.00%"
    assert expected in str(refused.value)


def test_rate_kind_refuses_mismatch_even_when_row_rate_is_absent(tmp_path):
    fixed_dir = tmp_path / "fixed"
    fixed_dir.mkdir()
    fixed_row = f"| {NAME} | USD | 90 | 20 | 50 | Not supplied | - | - |"
    cp1_fixed = _cp1(extra=(30,)) + _typed_register(fixed_row, "Fixed")
    expected_fixed = (
        "CP-1 debt row is fixed: write fixed_rate_pct with the other rate fields as null, "
        "or leave the facility out"
    )
    with pytest.raises(ValueError, match=expected_fixed):
        _files(_floating("3.25", None), cp1_fixed)
    task_fixed = replace(_task(fixed_dir, ""), handoffs={"CP-1": cp1_fixed.encode()})
    fixed_issues = _forecast_issues(task_fixed, _floating("3.25", None))
    assert any(expected_fixed in issue for issue in fixed_issues)

    flt_dir = tmp_path / "floating"
    flt_dir.mkdir()
    flt_row = f"| {NAME} | USD | 90 | 20 | 50 | Not supplied | - | - |"
    cp1_flt = _cp1(extra=(30,)) + _typed_register(flt_row, "Floating")
    expected_flt = (
        "CP-1 debt row is floating: write spread_pct with reference_rate and fixed_rate_pct as "
        "null, or leave the facility out"
    )
    with pytest.raises(ValueError, match=expected_flt):
        _files(_answer(rate="7.00"), cp1_flt)
    task_flt = replace(_task(flt_dir, ""), handoffs={"CP-1": cp1_flt.encode()})
    flt_issues = _forecast_issues(task_flt, _answer(rate="7.00"))
    assert any(expected_flt in issue for issue in flt_issues)


def test_calculated_cases_enforces_undrawn_and_sequence_bounds():
    over_undrawn = _answer(balance=0, undrawn=60, treatment="expires")
    with pytest.raises(ValueError, match="more than base undrawn 50"):
        cpos_forecast.calculated_cases(over_undrawn)

    operands = cp2g.Operands(**{k: cp2g.Val(Decimal(100)) for k in cp2g.OPERAND_METRIC})
    triple = (Decimal("0.1"), Decimal("0.1"), Decimal("0.1"))
    drivers = cp2g.Drivers(
        revenue_growth=(Decimal(0),) * 3,
        ebitda_margin=triple,
        capex_pct_revenue=triple,
        tax_wc_pct_revenue=triple,
        interest_rate=triple,
        dividends=(Decimal(0),) * 3,
        debt_repayment=(Decimal(0),) * 3,
    )
    with pytest.raises(ValueError, match="undrawn_removed states exactly three amounts"):
        cp2g.forecast(
            operands=operands,
            drivers=drivers,
            shock=None,
            undrawn_removed=(Decimal(0), Decimal(0)),  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="three forecast year spans"):
        cpos_facilities.schedule([], [])
