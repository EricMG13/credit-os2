"""S10 (D954): CP-3C's T3D.2 says what each row is (`Row kind`); both readers use it.

Synthetic fixtures, invented issuers. Every expected figure is worked by hand in its test."""

import logging
from datetime import date
from decimal import Decimal

import pytest
from test_cpos_launch import all_instructions
from test_method_scripts import WALL, cp3c, statuses

from deploy_workflow import method_scripts as ms
from deploy_workflow import recommendation_review as rr
from deploy_workflow.owners.cpos_launch import METHOD_MARK
from deploy_workflow.owners.cpos_launch_methods import judging_scope

PINNED = f"head\n\n{ms.ROW_KIND_PIN}. Say it.\n\n{METHOD_MARK}m".encode()
OLDER = f"head\n\nPython checks.\n\n{METHOD_MARK}m".encode()
SIX = ", ".join(f"`{k}`" for k in ms.ROW_KINDS)
AS_OF = date(2026, 3, 31)
IN, LATER, UNDATED = "2027-09-30", "2031-03-31", "Not supplied: not stated"


# --- the instruction -----------------------------------------------------------------------------


def test_the_instruction_reaches_cp3c_once_and_no_other_module(tmp_path):
    _, texts = all_instructions(tmp_path, "covenant_refinancing")
    assert "CP-3C" in texts
    for module, text in texts.items():
        head = text.partition(METHOD_MARK)[0]
        assert head.count(ms.ROW_KIND_PIN) == (1 if module == "CP-3C" else 0), module
    assert [m for m, note in ms.NOTES.items() if ms.ROW_KIND_PIN in note] == ["CP-3C"]
    assert ms.ROW_KINDS == ("drawn", "undrawn", "memo", "adjustment", "subtotal", "total")
    assert SIX in ms.NOTES["CP-3C"]


# --- the column check: only when the instructions carried the pin -------------------------------

KINDS = {"Term Loan A": "drawn", "Senior Notes 2027": "drawn", "Term Loan B": "drawn"}


def with_kinds(text: str, kinds: dict[str, str] | None) -> str:
    """The T3D.2 of `cp3c()` with a `Row kind` column added to each row by instrument name."""
    out = []
    for line in text.split("\n"):
        if line.startswith("| Instrument |"):
            line += " Row kind |"
        elif line.startswith("|---|---|---|---|---|---|---|---|---|---|---|---|---|"):
            line += "---|"
        elif line.endswith("| S1 |") and line.split("|")[1].strip() in (kinds or {}):
            line += f" {kinds[line.split('|')[1].strip()]} |"
        out.append(line)
    return "\n".join(out)


def test_a_missing_column_under_the_pin_is_sent_back_naming_the_six():
    with judging_scope(PINNED):
        (issue,) = ms.issues("CP-3C", cp3c())
    assert "no `Row kind` column" in issue and SIX in issue


def test_a_word_outside_the_six_under_the_pin_is_sent_back_naming_row_value_and_six():
    text = with_kinds(cp3c(), {**KINDS, "Senior Notes 2027": "Bond"})
    with judging_scope(PINNED):
        (issue,) = ms.issues("CP-3C", text)
    assert "`Senior Notes 2027`" in issue and "`Bond`" in issue and SIX in issue


def test_an_empty_kind_under_the_pin_is_sent_back():
    text = with_kinds(cp3c(), {**KINDS, "Term Loan B": ""})
    with judging_scope(PINNED):
        (issue,) = ms.issues("CP-3C", text)
    assert "`Term Loan B`" in issue and SIX in issue


@pytest.mark.parametrize("scope", (None, OLDER), ids=("standalone", "older instructions"))
def test_a_run_on_older_instructions_keeps_todays_reading(scope):
    # No column and no pin: 300 + 450 = 750 due, as before (tests/test_method_scripts.py).
    if scope is None:
        outcomes, issues = ms.run("CP-3C", cp3c()), ms.issues("CP-3C", cp3c())
    else:
        with judging_scope(scope):
            outcomes, issues = ms.run("CP-3C", cp3c()), ms.issues("CP-3C", cp3c())
    assert issues == ()
    assert [o.recomputed for o in outcomes] == [750.0, 470.0, 200.0]
    due = next(o for o in outcomes if o.figure == "Maturities due")
    assert due.reason == ms.FUNDING_RESULTS["Maturities due"][2]  # the old formula text


def test_older_instructions_with_an_unknown_kind_are_not_checked_not_sent_back():
    text = with_kinds(cp3c(), {**KINDS, "Senior Notes 2027": "Bond"})
    with judging_scope(OLDER):
        assert ms.issues("CP-3C", text) == ()
        assert statuses(ms.run("CP-3C", text))["Maturities due"] == "not checked"


# --- `method_scripts._cp3c`: only drawn rows are due ---------------------------------------------

# EUR m, horizon 2 years. Within it: Term Loan A 300 (drawn) + Senior Notes 450 (drawn) = 750.
# Not drawn, all inside the horizon: RCF 400 (undrawn), "Term Loan A current portion" 100 (memo,
# already inside Term Loan A), Arrangement fees -10 (adjustment), "Debt subtotal" 750 (subtotal)
# and "Total debt" 1,650 (total). Term Loan B 900 is drawn but beyond the horizon.
EXTRA = (
    ("RCF", "400", "EUR", "m", "1.0"),
    ("Term Loan A current portion", "100", "EUR", "m", "1.5"),
    ("Arrangement fees", "-10", "EUR", "m", "1.5"),
    ("Debt subtotal", "750", "EUR", "m", "2.0"),
    ("Total debt", "1,650", "EUR", "m", "2.0"),
)
EXTRA_KINDS = {
    "RCF": "undrawn",
    "Term Loan A current portion": "memo",
    "Arrangement fees": "adjustment",
    "Debt subtotal": "subtotal",
    "Total debt": "total",
}
LINES = tuple(ms.FUNDING_RESULTS)


def test_only_drawn_rows_are_due_under_the_pin():
    text = with_kinds(cp3c(wall=[*WALL, *EXTRA]), {**KINDS, **EXTRA_KINDS})
    with judging_scope(PINNED):
        outcomes, issues = ms.run("CP-3C", text), ms.issues("CP-3C", text)
    assert issues == ()
    assert statuses(outcomes) == dict.fromkeys(LINES, "agreed")
    assert [o.recomputed for o in outcomes] == [750.0, 470.0, 200.0]


def test_the_pinned_formula_in_words_says_drawn_rows_only():
    wrong = with_kinds(cp3c(wall=[*WALL, *EXTRA]), {**KINDS, **EXTRA_KINDS}).replace(
        "| Maturities due | 750 |", "| Maturities due | 700 |"
    )
    with judging_scope(PINNED):
        due = next(o for o in ms.run("CP-3C", wrong) if o.figure == "Maturities due")
    assert due.status == "disagreed" and due.reason == ms.DRAWN_DUE_FORMULA
    assert "drawn" in ms.DRAWN_DUE_FORMULA and "drawn" not in ms.FUNDING_RESULTS[due.figure][2]


@pytest.mark.parametrize("kind", [k for k in ms.ROW_KINDS if k != "drawn"])
def test_a_row_of_each_other_kind_adds_nothing_to_maturities_due(kind):
    # A 5,000 row inside the horizon, whatever its kind, is not due unless it is drawn.
    row = ("Extra line", "5,000", "EUR", "m", "1.0")
    other = with_kinds(cp3c(wall=[*WALL, row]), {**KINDS, "Extra line": kind})
    drawn = with_kinds(cp3c(wall=[*WALL, row]), {**KINDS, "Extra line": "drawn"})
    with judging_scope(PINNED):
        assert ms.run("CP-3C", other)[0].recomputed == 750.0
        assert ms.run("CP-3C", drawn)[0].recomputed == 5750.0  # 750 + 5,000


def test_the_old_reading_of_the_same_table_counts_every_row_inside_the_horizon():
    # Without the column and the pin: 300 + 450 + 400 + 100 - 10 + 750 + 1,650 = 3,640.
    assert ms.run("CP-3C", cp3c(wall=[*WALL, *EXTRA]))[0].recomputed == 3640.0


def funding(due: str, available: str, gap: str):
    return [
        ("Horizon", "—", "—", "2", "—"),
        ("Cash", "220", "—", "—", "—"),
        ("Maturities due", due, "—", "—", "—"),
        ("Available liquidity", available, "—", "—", "—"),
        ("Funding gap", gap, "—", "—", "—"),
    ]


def test_a_memo_current_portion_is_not_counted_twice():
    # Term Loan A 300 and its memo current portion 100: only the 300 is due; 300 - 220 = 80.
    wall = [WALL[0], ("Term Loan A current portion", "100", "EUR", "m", "1.5")]
    kinds = {"Term Loan A": "drawn", "Term Loan A current portion": "memo"}
    text = with_kinds(cp3c(wall=wall, funding=funding("300", "220", "80")), kinds)
    with judging_scope(PINNED):
        assert [o.recomputed for o in ms.run("CP-3C", text)] == [300.0, 220.0, 80.0]


def test_a_facility_split_into_a_drawn_and_an_undrawn_row_counts_the_drawn_part():
    wall = [("RCF drawn", "150", "EUR", "m", "1.5"), ("RCF undrawn", "250", "EUR", "m", "1.5")]
    kinds = {"RCF drawn": "drawn", "RCF undrawn": "undrawn"}
    text = with_kinds(cp3c(wall=wall, funding=funding("150", "220", "0")), kinds)
    with judging_scope(PINNED):
        assert [o.recomputed for o in ms.run("CP-3C", text)] == [150.0, 220.0, 0.0]


# --- `recommendation_review._maturities`: hand-worked, GBP m, liquidity in millions -------------


def table(rows, *, kinds=True) -> str:
    head = "|Instrument|Amount|Currency|Scale|Maturity Date|" + ("Row kind|" if kinds else "")
    rule = "|---|---|---|---|---|" + ("---|" if kinds else "")
    body = [f"| {n} | {a} | GBP | m | {w} |" + (f" {k} |" if kinds else "") for n, a, w, k in rows]
    return "\n".join(["## T3D.2", head, rule, *body])


def maturities(rows, liquidity, *, kinds=True):
    logging.disable(logging.CRITICAL)
    try:
        return rr._maturities(
            table(rows, kinds=kinds), AS_OF, "GBP", "m", Decimal(liquidity) * 10**6
        )
    except rr._Unread as error:
        return f"not decided: {error}"
    finally:
        logging.disable(logging.NOTSET)


def test_drawn_loans_due_are_summed_and_an_undrawn_line_is_not():
    rows = [("Term loan", "3,000", IN, "drawn"), ("RCF", "1,000", IN, "undrawn")]
    assert maturities(rows, "2500") == "3,000 GBP m"  # 3,000 > 2,500
    assert maturities([rows[1]], "100") is None  # nothing drawn, nothing due


@pytest.mark.parametrize(
    "wording", ["RCF undrawn", "RCF - not drawn", "RCF un-drawn", "RCF headroom", "RCF available"]
)
def test_no_undrawn_wording_is_due_when_the_kind_is_stated(wording):
    rows = [("Term loan", "3,000", IN, "drawn"), (wording, "1,000", IN, "undrawn")]
    assert maturities(rows, "3550.1") is None  # 3,000 <= 3,550.1


def test_a_memo_line_is_not_due_and_does_not_hide_the_loan_it_equals():
    rows = [("Term loan", "3,000", IN, "drawn"), ("Term loan, current part", "3,000", IN, "memo")]
    assert maturities(rows, "2500") == "3,000 GBP m"  # not 6,000, and decided


def test_subtotal_and_total_rows_are_not_due():
    rows = [
        ("Loan A", "1,000", IN, "drawn"),
        ("Loan B", "2,000", IN, "drawn"),
        ("Debt so far", "3,000", IN, "subtotal"),
        ("All debt", "9,000", IN, "total"),
    ]
    assert maturities(rows, "2500") == "3,000 GBP m"  # 1,000 + 2,000


def test_a_real_breach_is_decided_although_one_loan_equals_the_sum_of_two_others():
    rows = [(n, a, IN, "drawn") for n, a in (("A", "1,000"), ("B", "2,000"), ("C", "3,000"))]
    assert maturities(rows, "5000") == "6,000 GBP m"  # 6,000 > 5,000
    # Without the column the reading cannot tell C from A + B.
    assert maturities([(n, a, w, "") for n, a, w, _ in rows], "5000", kinds=False) != "6,000 GBP m"


def test_a_negative_adjustment_lowers_the_comparison_and_a_positive_one_is_not_debt():
    drawn, fee = ("Term loan", "3,000", IN, "drawn"), ("Fees", "-200", IN, "adjustment")
    assert maturities([drawn, fee], "2700") == "3,000 GBP m"  # 3,000 - 200 = 2,800 > 2,700
    assert maturities([drawn, fee], "2900").startswith("not decided")  # 2,800 <= 2,900
    assert maturities([drawn, ("Costs", "100", IN, "adjustment")], "3050") is None  # 3,000


def test_a_drawn_loan_beyond_the_window_is_not_due():
    rows = [("Loan A", "1,000", IN, "drawn"), ("Loan B", "5,000", LATER, "drawn")]
    assert maturities(rows, "800") == "1,000 GBP m"


def test_an_undated_drawn_loan_makes_the_figure_a_floor():
    rows = [("Loan A", "1,000", IN, "drawn"), ("Loan B", "500", UNDATED, "drawn")]
    assert maturities(rows, "900") == "at least 1,000 GBP m"
    assert maturities(rows, "1200").startswith("not decided")  # 1,000 <= 1,200


def test_a_drawn_loan_without_an_amount_gives_a_floor_of_the_known_drawn_loans():
    rows = [
        ("Loan A", "1,000", IN, "drawn"),
        ("Loan B", "2,000", IN, "drawn"),
        ("Loan C", "Not supplied: not stated", IN, "drawn"),
    ]
    assert maturities(rows, "2500") == "at least 3,000 GBP m"


def test_an_adjustment_without_an_amount_is_not_decided():
    rows = [
        ("Loan A", "3,000", IN, "drawn"),
        ("Fees", "Not supplied: not stated", IN, "adjustment"),
    ]
    assert maturities(rows, "2500").startswith("not decided")


@pytest.mark.parametrize("word", ["Bond", "", "Drawn loan"])
def test_an_unknown_kind_in_a_saved_table_is_not_decided(word):
    rows = [("Term loan", "3,000", IN, "drawn"), ("Notes", "1,000", IN, word)]
    assert maturities(rows, "100").startswith("not decided: T3D.2 `Notes` has Row kind")


def test_a_saved_table_without_the_column_is_read_as_before():
    # Values the S7 base gives: the name rule drops "undrawn", not "headroom".
    undrawn = [("Term loan", "3,000", IN, ""), ("RCF undrawn", "1,000", IN, "")]
    headroom = [("Term loan", "3,000", IN, ""), ("RCF headroom", "1,000", IN, "")]
    assert maturities(undrawn, "3550.1", kinds=False).startswith("not decided")
    assert maturities(headroom, "3550.1", kinds=False) == "4,000 GBP m"
