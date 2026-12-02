"""Answer key for the cash bridge check and CP-1's `working capital` coverage field (S7-T0, G-29).

The API this file specifies (it exists after S7-T1; until then this file fails at import):

- `CASH_BRIDGE_PIN == "Cash conversion contract G29 v1"`.
- `cash_bridge_flags(text: str) -> tuple[BridgeFlag, ...]` reads the `### T4.5 Cash flow statement`
  table of a CP-1 handoff and, per period, checks two sums on the written figures:
  Net Cash from Operating Activities = Adjusted EBITDA - interest - taxes + working capital + other,
  and Free Cash Flow = Net Cash from Operating Activities + capex. A written total more than 0.5
  away from the sum is a flag. The check does not run for a period where an input is missing or not
  a number, or where Adjusted EBITDA is not stated (never run on Reported EBITDA). It never raises.
- `BridgeFlag` is a frozen dataclass: `period: str`, `total: str` (exactly
  `"Net Cash from Operating Activities"` or `"Free Cash Flow"`), `computed: Decimal`,
  `written: Decimal` and a `text` property, a sentence holding the period, the total's name and both
  numbers as plain numbers.
- `coverage_issues(module, text, *, money, cash_bridge=False)`: with `cash_bridge=True`
  (a new launch) CP-1 owes a `working capital` coverage row per period; with the default, the old
  contract, it does not.
  A flag is never a rejection: the coverage check does not see the bridge.

Every expected value below is hand-worked in the S7-T0 brief and copied here; none is computed by
production code. The property tests do their own arithmetic (the brief's hand rule).
"""

from dataclasses import FrozenInstanceError
from decimal import Decimal
from pathlib import Path

import pytest
from cash_bridge_helper import (
    FCF,
    NO_WC,
    OCF,
    A,
    B,
    C,
    D,
    E,
    F,
    G,
    handoff,
    one,
    plain,
)
from hypothesis import given, settings
from hypothesis import strategies as st

from deploy_workflow.owners.cpos_launch_tables import (
    CASH_BRIDGE_PIN,
    COVERAGE_FIELDS,
    MONEY,
    BridgeFlag,
    cash_bridge_flags,
    coverage_instructions,
    coverage_issues,
)

ROOT = Path(__file__).resolve().parents[1]
RETAINED = ROOT / "tests/fixtures/live_2026_11_15/earnings_update-CP-1-draft3-accepted.md"
# ------------------------------------------------------------------ contract


def test_working_capital_is_a_money_field_of_cp1():
    assert COVERAGE_FIELDS["CP-1"]["working capital"] == MONEY


def test_the_pin_opens_its_own_paragraph_in_cp1_only():
    assert CASH_BRIDGE_PIN == "Cash conversion contract G29 v1"
    text = coverage_instructions("CP-1")
    assert "\n\nCash conversion contract G29 v1." in text
    assert "working capital (" in text
    assert CASH_BRIDGE_PIN not in coverage_instructions("CP-1B")
    assert CASH_BRIDGE_PIN not in coverage_instructions("CP-2G")


PROOF_PERIODS = {"FY2023": F, "FY2024": E}


def test_a_new_launch_owes_a_working_capital_row():
    issues = coverage_issues("CP-1", handoff(PROOF_PERIODS), money="US$m", cash_bridge=True)
    assert any("working capital" in issue for issue in issues)


def test_a_new_launch_with_the_row_written_has_no_issue():
    text = handoff(PROOF_PERIODS, working_capital=NO_WC)
    issues = coverage_issues("CP-1", text, money="US$m", cash_bridge=True)
    assert not any("working capital" in issue for issue in issues)
    assert issues == ()


def test_the_old_contract_does_not_ask_for_the_row():
    text = handoff(PROOF_PERIODS)
    assert coverage_issues("CP-1", text, money="US$m") == ()
    assert coverage_issues("CP-1", text, money="US$m", cash_bridge=False) == ()


def test_a_retained_handoff_is_not_held_to_the_new_row():
    text = RETAINED.read_text(encoding="utf-8")
    issues = coverage_issues("CP-1", text, money="US$m")
    assert not any("working capital" in issue for issue in issues)


# ------------------------------------------------------------------ the reconciliation cases


@pytest.mark.parametrize(
    "case", [pytest.param(A, id="A"), pytest.param(B, id="B"), pytest.param(F, id="F")]
)
def test_a_bridge_that_reconciles_has_no_flag(case):
    assert cash_bridge_flags(one(case)) == ()


def test_case_c_flags_the_operating_cash_flow_total_alone():
    (flag,) = cash_bridge_flags(one(C))
    assert (flag.period, flag.total) == ("FY2024", OCF)
    assert (flag.computed, flag.written) == (Decimal(275), Decimal(300))
    assert "275" in flag.text and "300" in flag.text
    assert "FY2024" in flag.text and OCF in flag.text


def test_case_c_follows_free_cash_flow_from_the_written_operating_cash_flow():
    # C's FCF 210 = 300 - 90 is consistent with the written OCF, so only the OCF total is flagged.
    assert [f.total for f in cash_bridge_flags(one(C))] == [OCF]


def test_case_d_missing_working_capital_means_the_check_does_not_run():
    assert cash_bridge_flags(one(D)) == ()


def test_case_e_without_adjusted_ebitda_is_never_run_on_reported():
    # On Reported (500) the sum would be 255 and flag the written 275.
    assert cash_bridge_flags(one(E)) == ()


def test_case_g_flags_when_reported_exceeds_adjusted():
    (flag,) = cash_bridge_flags(one(G))
    assert flag.total == OCF
    assert (flag.computed, flag.written) == (Decimal(240), Decimal(250))
    assert "240" in flag.text and "250" in flag.text


def test_the_northbridge_proof_figures_have_no_flag():
    assert cash_bridge_flags(handoff({"FY2024": E, "FY2023": F})) == ()


def test_plain_signed_numbers_are_read_like_parentheses():
    signed = {**A, "wc": "-40", "other": "-20", "capex": "-90"}
    assert cash_bridge_flags(one(signed)) == ()


def test_free_cash_flow_off_by_one_is_flagged():
    (flag,) = cash_bridge_flags(one({**A, "fcf": "186"}))
    assert flag.total == FCF
    assert (flag.computed, flag.written) == (Decimal(185), Decimal(186))


def test_free_cash_flow_within_half_is_not_flagged_and_beyond_it_is():
    assert cash_bridge_flags(one({**A, "fcf": "185.5"})) == ()
    (flag,) = cash_bridge_flags(one({**A, "fcf": "185.6"}))
    assert flag.total == FCF


def test_a_flag_is_a_frozen_record():
    (flag,) = cash_bridge_flags(one(C))
    assert isinstance(flag, BridgeFlag)
    with pytest.raises(FrozenInstanceError):
        flag.period = "FY2023"  # type: ignore[misc]


# ------------------------------------------------------------------ malformed input never raises

HEAD_ROWS = (
    "| Cash Interest Paid | 125 |\n| Cash Taxes Paid | 60 |\n"
    "| Change in Working Capital | (40) |\n| Other Operating Items | (20) |\n"
    f"| {OCF} | 300 |\n| Capital Expenditures | (90) |\n| {FCF} | 210 |\n"
)


def test_a_header_without_period_columns_gives_no_flag():
    text = (
        "## Findings\n\n### T4.5 Cash flow statement\n\n| Line item | Unit | Basis | Source |\n"
        "| --- | --- | --- | --- |\n"
        + "".join(f"{row} USD millions | S. | a.txt |\n" for row in HEAD_ROWS.splitlines())
    )
    assert cash_bridge_flags(text) == ()


def test_a_row_with_fewer_cells_gives_no_flag_for_the_period():
    short = one(C).replace(
        "| Cash Taxes Paid | 60 | USD millions | Synthetic. | annual.txt |", "| Cash Taxes Paid |"
    )
    assert short != one(C)
    assert cash_bridge_flags(short) == ()


def test_a_repeated_free_cash_flow_row_gives_no_flag_for_that_total():
    base = one(A)
    row = "| Free Cash Flow | 185 | USD millions | Synthetic. | annual.txt |"
    again = base.replace(
        row, row + "\n| Free Cash Flow | 999 | USD millions | Synthetic. | annual.txt |"
    )
    assert again != base
    assert [f for f in cash_bridge_flags(again) if f.total == FCF] == []


def test_a_cell_that_is_not_a_number_gives_no_flag_for_the_period():
    # With the interest cell unreadable, C's wrong 300 cannot be shown wrong.
    assert cash_bridge_flags(one({**C, "interest": "12abc"})) == ()


@settings(max_examples=300)
@given(st.text(max_size=2000))
def test_the_check_is_total_on_any_text(text):
    assert isinstance(cash_bridge_flags(text), tuple)


# ------------------------------------------------------------------ properties

AMOUNT = st.integers(-10_000, 10_000)
PAID = st.integers(0, 5_000)
CELLS = ("adjusted", "interest", "taxes", "wc", "other", "ocf", "capex", "fcf")


@st.composite
def bridges(draw):
    adjusted, wc, other, capex = (draw(AMOUNT) for _ in range(4))
    interest, taxes = draw(PAID), draw(PAID)
    ocf = adjusted - interest - taxes + wc + other  # the brief's hand rule, not production code
    fcf = ocf + capex
    return {
        "reported": "500", "adjusted": adjusted, "interest": interest, "taxes": taxes,
        "wc": wc, "other": other, "ocf": ocf, "capex": capex, "fcf": fcf,
    }  # fmt: skip


def written(values: dict) -> dict[str, str]:
    return {k: v if isinstance(v, str) else plain(v) for k, v in values.items()}


DELTAS = st.one_of(
    st.sampled_from([Decimal("0.6"), Decimal(1), Decimal("-0.6"), Decimal(-7)]),
    st.integers(-1000, 1000).filter(lambda d: d != 0).map(Decimal),
)


@settings(max_examples=200, deadline=None)
@given(bridges())
def test_p1_a_reconciling_bridge_has_no_flag(values):
    assert cash_bridge_flags(one(written(values))) == ()


@settings(max_examples=200, deadline=None)
@given(bridges(), st.sampled_from(CELLS), DELTAS)
def test_p2_a_moved_cell_is_flagged_and_acceptance_is_untouched(values, cell, delta):
    moved = {**values, cell: Decimal(values[cell]) + delta}
    assert cash_bridge_flags(one(written(moved))) != ()
    same = coverage_issues("CP-1", one(written(values), wc=NO_WC), money="US$m", cash_bridge=True)
    after = coverage_issues("CP-1", one(written(moved), wc=NO_WC), money="US$m", cash_bridge=True)
    assert after == same
