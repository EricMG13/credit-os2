"""D920 answer key: check the instrument's own latest row, in the units CP-1 wrote."""

import hashlib
import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.owners import cpos_forecast
from deploy_workflow.owners.cpos_launch import _forecast_issues
from tests.test_qa_s6_facilities import BEFORE_FORECAST, MATURITY, _block, _cp1, _facility, _task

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
        (_answer(45, 5), (("balance", "45", "20"), ("undrawn", "5", "30"))),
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
            assert field in message and written in message and expected in message
        if len(terms) == 2:
            assert "commitment less drawn" in message and "before letters of credit" in message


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
    assert "spread_pct 0.50" in str(refused.value) and "3.25" in str(refused.value)
    assert "floor_pct 3.25" in str(refused.value) and "0.50" in str(refused.value)


def test_bps_wins_over_conflicting_coupon_text():
    cp1 = _cp1(extra=(30,)) + _register(
        f"| {NAME} | USD | 90 | 20 | 50 | SOFR + 4.25%, 1.50% floor | 325 | 50 |"
    )
    assert _row_limits(_exact(_floating(), cp1)) == []
    with pytest.raises(ValueError, match=r"spread_pct 4.25.*3.25.*floor_pct 1.50.*0.50"):
        _files(_floating("4.25", "1.50"), cp1)


@pytest.mark.parametrize(
    ("coupon", "written", "gap"),
    [
        ("SOFR + 2.25%; unused fee 0.5%", {"fixed_rate_pct": None, "spread_pct": "2.25"}, "spread"),
        ("5.875% cash / 6.625% PIK", {"fixed_rate_pct": "5.875"}, "fixed rate"),
        # A floating row never settles a fixed rate, nor a plain coupon a spread.
        ("SOFR + 3.25%", {"fixed_rate_pct": "3.25"}, "fixed rate"),
        ("4.00%", {"fixed_rate_pct": None, "spread_pct": "4.00"}, "spread"),
    ],
)
def test_ambiguous_or_other_kind_coupon_is_a_gap_not_a_refusal(coupon, written, gap):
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
        ("Euribor margin 3.50%", "3.50"),
        ("Term SOFR plus 2.50%", "2.50"),
        ("Floating 3.25%", "3.25"),
        ("Prime 3.25%", "3.25"),
    ],
)
def test_floating_wording_settles_the_spread_and_never_a_fixed_rate(coupon, figure):
    cp1 = _coupon_cp1(coupon)
    floating = _answer(fixed_rate_pct=None, spread_pct=figure, reference_rate=["0.04"] * 3)
    assert _row_limits(_exact(floating, cp1)) == []
    wrong = _answer(fixed_rate_pct=None, spread_pct="9.99", reference_rate=["0.04"] * 3)
    with pytest.raises(ValueError, match=rf"spread_pct 9.99.*write spread_pct as {figure}"):
        _files(wrong, cp1 + "\n9.99%\n")
    (line,) = _row_limits(_exact(_answer(rate=figure), cp1))
    assert "gives no figure for its fixed rate" in line


@pytest.mark.parametrize(("coupon", "figure"), [("6.000% fixed", "6.000"), ("5.875%", "5.875")])
def test_plain_coupon_settles_the_fixed_rate_and_never_a_spread(coupon, figure):
    cp1 = _coupon_cp1(coupon)
    assert _row_limits(_exact(_answer(rate=figure), cp1)) == []
    with pytest.raises(ValueError, match=rf"fixed_rate_pct 9.99.*write fixed_rate_pct as {figure}"):
        _files(_answer(rate="9.99"), cp1 + "\n9.99%\n")
    floating = _answer(fixed_rate_pct=None, spread_pct=figure, reference_rate=["0.04"] * 3)
    (line,) = _row_limits(_exact(floating, cp1))
    assert "gives no figure for its spread" in line


@pytest.mark.parametrize("coupon", ["Floating; 8.1% all-in", "Fixed 8.1% effective"])
def test_all_in_or_effective_percent_is_a_gap_for_both_kinds(coupon):
    cp1 = _coupon_cp1(coupon)
    (fixed,) = _row_limits(_exact(_answer(rate="8.1"), cp1))
    assert "gives no figure for its fixed rate" in fixed
    floating = _answer(fixed_rate_pct=None, spread_pct="8.1", reference_rate=["0.04"] * 3)
    (spread,) = _row_limits(_exact(floating, cp1))
    assert "gives no figure for its spread" in spread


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
            "stated facility undrawn amounts total 60",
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
            "its debt is not repaid here, and any undrawn amount stays in accessible liquidity."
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
                "and any undrawn amount stays in accessible liquidity."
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
