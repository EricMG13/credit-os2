"""Pins found by hand-mutation in the engine sweep (ENGINE-Q-006, ENGINE-Q-007).

Expected values are worked by hand from the module docstrings, not computed by the code under test.
Scope: `portfolio_export.quantity`, `trailing_period.states_trailing_period`, `quotes.quoted` and
`quoted_whole`, `cash_bridge.cash_bridge_issues`. Synthetic inputs only.
"""

from decimal import Decimal

import pytest

from deploy_vii.cash_bridge import cash_bridge_issues
from deploy_vii.inputs.portfolio_export import quantity, within
from deploy_vii.quotes import quoted, quoted_whole
from deploy_vii.trailing_period import states_trailing_period
from tests.test_sweep_v5_cash_bridge import ADJ, fx, with_adjustment

# --- ENGINE-Q-006: multipliers -------------------------------------------------------------------
# half_unit = 5 x 10^-(places+1) x scale: "1.5bn" has one place, so 0.05 x 10^9 = 50,000,000.


@pytest.mark.parametrize(
    ("text", "value", "scale", "half_unit"),
    [
        ("2.5k", Decimal(2500), Decimal(1000), Decimal(50)),
        ("1.5bn", Decimal(1_500_000_000), Decimal(10**9), Decimal(50_000_000)),
        ("$4mm", Decimal(4_000_000), Decimal(10**6), Decimal(500_000)),
        ("3m", Decimal(3_000_000), Decimal(10**6), Decimal(500_000)),
    ],
)
def test_a_multiplier_suffix_scales_the_value_and_its_rounding(text, value, scale, half_unit):
    found = quantity(text)
    assert found is not None
    assert (found.value, found.scale, found.half_unit) == (value, scale, half_unit)


# --- ENGINE-Q-007 S3: trailing label -------------------------------------------------------------


def test_a_trailing_statement_must_name_the_quarter_column_asked_for():
    assert not states_trailing_period("LTM Q1 2025: null to 2025-03-31", "2025-03-31", "Q3 2025")
    assert states_trailing_period("LTM Q3 2025: null to 2025-03-31", "2025-03-31", "Q3 2025")


# --- ENGINE-Q-007 S4: whole-token quote boundaries -----------------------------------------------


@pytest.mark.parametrize(
    ("quote", "text", "expected"),
    [
        ("2.50:1.00", "ratio of 12.50:1.00", False),
        ("cat", "concatenate", False),
        ("2.50x", "12.50x then 2.50x", True),  # a later whole occurrence counts
        ("1.2 billion", "$11.2 billion", False),
    ],
)
def test_a_quote_cut_out_of_a_larger_token_is_not_whole(quote, text, expected):
    assert quoted_whole(quote, text) is expected


# --- ENGINE-Q-007 S5: normalisation --------------------------------------------------------------


@pytest.mark.parametrize(
    ("quote", "text"),
    [
        ("-5.0", "change of \u22125.0"),  # minus sign reads as a hyphen
        ("covenant", "coven\u00adant"),  # a soft hyphen is removed, not made a hyphen
        ("first-\n priority", "first-priority lien"),  # the quote's own wrap is joined
    ],
)
def test_quote_and_span_differing_only_in_layout_characters_match(quote, text):
    assert quoted(quote, text)


# --- ENGINE-Q-007 S6: cash bridge statement ------------------------------------------------------


def test_a_balance_sheet_line_is_refused_as_a_cash_adjustment():
    assert cash_bridge_issues(with_adjustment(fx(statement="BS"))) == (
        f"Cash adjustment requires a source FX/perimeter detail: b1 {ADJ}",
    )


# --- ENGINE-Q-007 S7: a figure exactly half a unit off ------------------------------------------
# Module docstring: a stated figure "may differ from the exact figure by half a unit in its last
# place". "2.5%" has one place, so half a unit is 0.05: 2.55 and 2.45 are allowed, 2.5501 is not.


@pytest.mark.parametrize(
    ("exact", "expected"),
    [
        (Decimal("2.55"), True),
        (Decimal("2.45"), True),
        (Decimal("2.5501"), False),
        (Decimal("2.4499"), False),
    ],
)
def test_a_figure_exactly_half_a_unit_off_is_allowed_and_beyond_it_is_not(exact, expected):
    stated = quantity("2.5%")
    assert stated is not None
    assert within(stated, exact) is expected
