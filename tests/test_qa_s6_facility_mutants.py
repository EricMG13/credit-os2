"""D920 mutation regressions for facility terms and omitted maturities."""

import pytest

from deploy_workflow.owners import cpos_forecast
from tests.test_qa_s6_facilities import MATURITY, _block, _cp1, _facility
from tests.test_qa_s6_facility_rows import (
    DEBT_HEADER,
    LATEST,
    NAME,
    TERM_LOAN,
    _answer,
    _exact,
    _files,
    _floating,
    _maturity_register,
    _register,
    _row_limits,
    _typed_register,
)


@pytest.mark.parametrize(
    "rate_cells",
    ["- | 325 bps | 150 bps", "SOFR + 3.25%;1.50% floor | - | -"],
    ids=["basis-points", "coupon"],
)
def test_floating_rate_type_settles_the_floor(rate_cells):
    row = f"| North Revolver | USD | 90 | 20 | 50 | {rate_cells} |"
    cp1 = _cp1() + _typed_register(row, "floating")
    exact = _exact(_floating("3.25", "1.50"), cp1)
    assert _row_limits(exact) == []
    with pytest.raises(ValueError) as refused:
        _files(_floating("3.25", "0.50"), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver floor_pct 0.50% disagrees with its CP-1 debt row: "
        "write floor_pct as 1.50%"
    )


@pytest.mark.parametrize(
    ("drawn", "advised"),
    [
        ("20,000.0", "20000.0"),
        ("20,000.50", "20000.5"),
        ("20,000", "20000"),
        ("20,000.00", "20000"),
        ("0.0000000", "0"),
    ],
)
def test_thousands_balance_correction_keeps_usable_precision(drawn, advised):
    cp1 = _cp1(1000) + _register(
        f"| North Revolver | USD | 90,000 | {drawn} | 50,000 | 4.00% | - | - |"
    )
    with pytest.raises(ValueError) as refused:
        _files(_answer(balance=19, undrawn=None, scale=1000), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver balance 19000 disagrees with its CP-1 debt row: "
        f"write balance as {advised}"
    )


@pytest.mark.parametrize(
    ("scale", "amounts", "coupon", "advised"),
    [
        (1, "90 | 20 | 50", "5.1234%", "5.1234%"),
        (1, "90 | 20 | 50", "5.12340%", "5.1234%"),
        (1000, "90,000 | 20,000 | 50,000", "5.1000%", "5.1000%"),
    ],
)
def test_rate_correction_advises_four_decimal_places(scale, amounts, coupon, advised):
    cp1 = _cp1(scale) + _typed_register(
        f"| North Revolver | USD | {amounts} | {coupon} | - | - |", "Fixed"
    )
    with pytest.raises(ValueError) as refused:
        _files(_answer(scale=scale), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver fixed_rate_pct 4.00% disagrees with its CP-1 debt row: "
        f"write fixed_rate_pct as {advised}"
    )


def test_rate_with_five_significant_decimal_places_cannot_settle_the_rate():
    cp1 = _cp1() + _typed_register(
        "| North Revolver | USD | 90 | 20 | 50 | 5.12345% | - | - |", "Fixed"
    )
    with pytest.raises(ValueError) as refused:
        _files(_answer(), cp1)
    assert (
        str(refused.value)
        == "CP-2G: facility North Revolver fixed_rate_pct 4.00% is not printed in CP-1"
    )


def test_balance_correction_gives_no_undrawn_figure_to_copy():
    """D1010: the row's 30 (commitment 50 less drawn 20) is never offered as the undrawn to
    write. Undrawn 5 is below it and CP-1 does not print 5 here, so the answer is asked for the
    amount CP-1 gives (null allowed), after the balance's own correction."""
    cp1 = _cp1() + _register(LATEST)
    assert not cpos_forecast._printed(cp1, "5")
    with pytest.raises(ValueError) as refused:
        _files(_answer(balance=45, undrawn=5), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver balance 45 disagrees with its CP-1 debt row: "
        "write balance as 20; "
        "facility North Revolver undrawn 5 is not printed in CP-1. Write the amount CP-1 gives "
        "as available for this facility, after letters of credit and other limits, or null if "
        "it gives none or base undrawn does not count the facility."
    )


def test_undrawn_expiring_revolver_below_its_row_must_be_printed():
    """D1010: row 40 (commitment 40, nothing drawn); the stated 30 is lower and CP-1 prints no 30,
    so it is refused as not printed, with no 'write undrawn as 40' correction."""
    cp1 = _cp1() + _register("| North Revolver | USD | 0 | 0 | 40 | 4.00% | - | - |")
    assert not cpos_forecast._printed(cp1, "30")
    with pytest.raises(ValueError) as refused:
        _files(_answer(balance=0, undrawn=30, treatment="expires"), cp1)
    assert str(refused.value) == (
        "CP-2G: facility North Revolver undrawn 30 is not printed in CP-1. Write the amount CP-1 "
        "gives as available for this facility, after letters of credit and other limits, or "
        "null if it gives none or base undrawn does not count the facility."
    )


def test_two_missing_terms_share_one_plural_gap():
    cp1 = _cp1() + _typed_register(
        "| North Revolver | USD | 90 | 20 | 50 | - | - | - |", "floating"
    )
    cp1 += "\nThe stated spread is 3.25% and the stated floor is 0.50%.\n"
    assert _row_limits(_exact(_floating(), cp1)) == [
        (
            "North Revolver: Financial foundation's debt table gives no figure for its spread "
            "and floor, so they were not checked."
        ),
    ]


def test_omitted_maturities_use_forecast_boundaries_and_keep_reading():
    omitted = (
        ("A", "Not supplied"),
        ("Opening day loan", "2029-04-01"),
        ("Opening day loan", "2026-04-01"),
        ("B", "2027"),
        ("Prior day loan", "2026-03-31"),
        ("C", "Unknown"),
        ("First year-end loan", "Not applicable"),
        ("First year-end loan", "2027-03-31"),
    )
    cp1 = _cp1() + _maturity_register(
        (LATEST, MATURITY),
        *((TERM_LOAN.replace("South Term Loan", name), due) for name, due in omitted),
    )
    exact = _exact(_answer(), cp1)
    assert [line for line in exact["scope_limits"] if "is not a stated facility" in line] == [
        (
            "Opening day loan matures on 2026-04-01, inside the forecast, and is not a stated "
            "facility: its debt is not repaid here, and no undrawn amount of it is removed "
            "from accessible liquidity."
        ),
        (
            "Prior day loan matures on 2026-03-31, before the forecast, and is not a stated "
            "facility: its debt is not repaid here, and no undrawn amount of it is removed "
            "from accessible liquidity."
        ),
        (
            "First year-end loan matures on 2027-03-31, inside the forecast, and is not a stated "
            "facility: its debt is not repaid here, and no undrawn amount of it is removed "
            "from accessible liquidity."
        ),
    ]
    assert _row_limits(exact) == [
        (
            "Financial foundation's debt table gives no readable maturity date for A, B and C, "
            "so it was not checked whether they mature inside the forecast."
        ),
    ]


@pytest.mark.parametrize(
    "header",
    [
        DEBT_HEADER.replace("Principal", "Drawn"),
        DEBT_HEADER.replace("Instrument", "Facility"),
    ],
    ids=["repeated-column", "no-instrument-column"],
)
def test_table_without_unique_instrument_header_settles_no_terms(header):
    row = f"| {NAME} | USD | 90 | 25 | 60 | 7.00% | - | - |"
    cp1 = _cp1(extra=(20, 30)) + _register(row).replace(DEBT_HEADER, header)
    cp1 += "\nThe stated rate elsewhere is 4.00%.\n"
    assert _row_limits(_exact(_answer(), cp1)) == [
        (
            "North Revolver: Financial foundation's debt table has no row of that name, "
            "so its balance, undrawn amount and fixed rate were not checked."
        ),
    ]


def test_treated_facility_does_not_change_the_check_for_an_untreated_facility():
    latest_south = "| South Term Loan | USD | 40 | 40 | 40 | 7.00% | - | - |"
    cp1 = _cp1(extra=(30,)) + _maturity_register((LATEST, MATURITY), (latest_south, MATURITY))
    answer = _block(
        [
            _facility(NAME, 20, "4.00", MATURITY, treatment="repaid", undrawn=30),
            _facility("South Term Loan", 30, "7.00", MATURITY),
        ]
    )
    exact = _exact(answer, cp1)
    assert _row_limits(exact) == []
    assert [facility["balance"] for facility in exact["facilities"]] == ["20", "30"]
