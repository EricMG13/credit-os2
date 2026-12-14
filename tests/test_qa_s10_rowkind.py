"""S10 (D954): CP-3C's T3D.2 says what each row is (`Row kind`); both readers use it.

Synthetic fixtures, invented issuers. Every expected figure is worked by hand in its test."""

import logging
from datetime import date
from decimal import Decimal

import pytest
from test_cpos_launch import all_instructions
from test_method_scripts import FUNDING, WALL, cp3c, statuses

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


def test_older_instructions_with_an_unknown_kind_read_the_table_as_on_main():
    # Main knows no `Row kind` column: an unknown word is an ignored cell, not a refusal.
    text = with_kinds(cp3c(), {**KINDS, "Senior Notes 2027": "Bond"})
    with judging_scope(OLDER):
        assert ms.issues("CP-3C", text) == ()
        outcomes = ms.run("CP-3C", text)
    assert outcomes == ms.run("CP-3C", cp3c())
    assert [o.recomputed for o in outcomes] == [750.0, 470.0, 200.0]


def test_older_instructions_with_known_kinds_count_every_row_with_the_old_formula_text():
    # The column is there and its words are known, but the run was never told: every row inside
    # the horizon is due (3,640, as in the test below), and the formula text is the old one.
    text = with_kinds(cp3c(wall=[*WALL, *EXTRA]), {**KINDS, **EXTRA_KINDS})
    with judging_scope(OLDER):
        due = ms.run("CP-3C", text)[0]
    assert due.recomputed == 3640.0
    assert due.reason == ms.FUNDING_RESULTS["Maturities due"][2]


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


# --- fix round 1 --------------------------------------------------------------------------------


def cash_only(cash: str, due: str, available: str, gap: str):
    return [
        ("Horizon", "—", "—", "2", "—"),
        ("Cash", cash, "—", "—", "—"),
        ("Maturities due", due, "—", "—", "—"),
        ("Available liquidity", available, "—", "—", "—"),
        ("Funding gap", gap, "—", "—", "—"),
    ]


SPLIT = [
    ("Term loan, due this year", "30", "EUR", "m", "1.0"),
    ("Term loan, due later", "270", "EUR", "m", "3.0"),
]
SPLIT_KINDS = {"Term loan, due this year": "drawn", "Term loan, due later": "drawn"}
FULL = ("Term loan, whole", "300", "EUR", "m", "3.0")


@pytest.mark.parametrize("with_full_memo", (False, True), ids=("two parts", "two parts and memo"))
def test_a_loan_split_by_maturity_has_its_current_part_due_in_both_readers(with_full_memo):
    # 30 due this year + 270 later (+ the whole 300 as memo): 30 due, liquidity 20, gap 10.
    wall = [*SPLIT, FULL] if with_full_memo else SPLIT
    kinds = {**SPLIT_KINDS, FULL[0]: "memo"}
    text = with_kinds(cp3c(wall=wall, funding=cash_only("20", "30", "20", "10")), kinds)
    with judging_scope(PINNED):
        assert [o.recomputed for o in ms.run("CP-3C", text)] == [30.0, 20.0, 10.0]
        assert ms.issues("CP-3C", text) == ()
    rows = [("Due this year", "30", IN, "drawn"), ("Due later", "270", LATER, "drawn")]
    if with_full_memo:
        rows.append(("Whole loan", "300", LATER, "memo"))
    assert maturities(rows, "20") == "30 GBP m"  # 30 > 20


def test_the_note_says_how_to_write_a_split_loan_and_a_part_drawn_facility():
    note = ms.NOTES["CP-3C"]
    assert "30 this year and 270 later, not 300" in note
    assert "one `drawn` row for the drawn amount and one `undrawn` row for what is left" in note


def swap_in_a_leading_column(text: str) -> str:
    """The T3D.2 table of `text` with a `Note` column in front of `Instrument`."""
    out, inside = [], False
    for line in text.split("\n"):
        if line.startswith("| Instrument |"):
            inside, line = True, "| Note " + line
        elif inside and line.startswith("|---"):
            line = "|---" + line
        elif inside and line.startswith("|"):
            line = "| n " + line
        else:
            inside = False
        out.append(line)
    return "\n".join(out)


def test_a_bad_kind_is_told_before_a_missing_funding_register_and_names_the_instrument():
    gone = cp3c(heading="### Not the register")
    with judging_scope(PINNED):
        (issue,) = ms.issues("CP-3C", gone)
        assert "no `Row kind` column" in issue
        bad = swap_in_a_leading_column(with_kinds(gone, {**KINDS, "Senior Notes 2027": "Bond"}))
        (issue,) = ms.issues("CP-3C", bad)
    assert "`Senior Notes 2027`" in issue and "`Bond`" in issue and "`n`" not in issue


@pytest.mark.parametrize(
    "name",
    (
        "Total",
        "Subtotal",
        "Sub-total",
        "Total debt",
        "Total drawn debt",
        "Total net debt",
        "Total gross debt",
        "Total indebtedness",
        "Total.",
        "Total :",
        "RCF undrawn",
        "Unused line",
        "Unutilised RCF",
        "Unutilized RCF",
    ),
)
def test_a_drawn_row_named_as_a_total_or_as_undrawn_is_sent_back_under_the_pin(name):
    text = with_kinds(cp3c(wall=[*WALL, (name, "5", "EUR", "m", "1.0")]), {**KINDS, name: "drawn"})
    with judging_scope(PINNED):
        (issue,) = ms.issues("CP-3C", text)
        assert f"`{name}`" in issue and "give the right kind" in issue
        assert "name the row without that word" in issue
    with judging_scope(OLDER):  # not sent the rule: not held to it (the 5 only moves the sums)
        assert not [i for i in ms.issues("CP-3C", text) if "give the right kind" in i]


def test_a_borrower_whose_name_starts_with_total_is_not_a_total():
    name = "Total Example SA 2030 notes"
    wall = [*WALL, (name, "5", "EUR", "m", "1.0")]
    funding_rows = list(FUNDING)
    funding_rows[6] = ("Maturities due", "755", "—", "—", "—")
    funding_rows[8] = ("Funding gap", "205", "—", "—", "—")
    text = with_kinds(cp3c(wall=wall, funding=funding_rows), {**KINDS, name: "drawn"})
    with judging_scope(PINNED):
        assert ms.issues("CP-3C", text) == ()


@pytest.mark.parametrize("order", ((0, 1), (1, 0)), ids=("fine row first", "coarse row first"))
def test_two_drawn_rows_with_one_name_each_use_their_own_rounding(order):
    # 30.5 (rounding 0.05) + 12 (rounding 0.5) = 42.5; the inputs' rounding adds up to 0.55.
    rows = [("Term loan", "30.5", "EUR", "m", "1.0"), ("Term loan", "12", "EUR", "m", "1.0")]
    wall = [rows[i] for i in order]
    kinds = {"Term loan": "drawn"}

    def answer(stated: str) -> str:
        text = with_kinds(cp3c(wall=wall, funding=cash_only("20", stated, "20", "22.5")), kinds)
        with judging_scope(PINNED):
            return statuses(ms.run("CP-3C", text))["Maturities due"]

    assert answer("43.0") == "agreed"  # 0.5 away: inside 0.55
    assert answer("43.3") == "disagreed"  # 0.8 away: outside 0.55 + 0.05


def test_maturities_due_is_zero_with_only_later_drawn_rows_and_with_no_drawn_row():
    later = [("Loan", "900", "EUR", "m", "5.0")]
    none_drawn = [("RCF", "400", "EUR", "m", "1.0")]
    for wall, kinds in ((later, {"Loan": "drawn"}), (none_drawn, {"RCF": "undrawn"})):
        text = with_kinds(cp3c(wall=wall, funding=cash_only("220", "0", "220", "0")), kinds)
        with judging_scope(PINNED):
            outcomes = ms.run("CP-3C", text)
            assert ms.issues("CP-3C", text) == ()
        assert [o.recomputed for o in outcomes] == [0.0, 220.0, 0.0]
        assert statuses(outcomes) == dict.fromkeys(LINES, "agreed")


def test_a_trailing_full_stop_on_a_kind_is_accepted_in_both_readers():
    text = with_kinds(cp3c(), {name: "drawn." for name in KINDS})
    with judging_scope(PINNED):
        assert ms.issues("CP-3C", text) == ()
        assert [o.recomputed for o in ms.run("CP-3C", text)] == [750.0, 470.0, 200.0]
    rows = [("Term loan", "3,000", IN, "drawn."), ("RCF", "1,000", IN, "undrawn.")]
    assert maturities(rows, "2500") == "3,000 GBP m"


def test_the_review_names_the_instrument_cell_not_the_first_cell():
    handoff = "\n".join(
        [
            "## T3D.2",
            "|Note|Instrument|Amount|Currency|Scale|Maturity Date|Row kind|",
            "|---|---|---|---|---|---|---|",
            f"| n | Notes | 1,000 | GBP | m | {IN} | Bond |",
        ]
    )
    with pytest.raises(rr._Unread, match="T3D.2 `Notes` has Row kind `bond`"):
        rr._maturities(handoff, AS_OF, "GBP", "m", Decimal(100) * 10**6)


def test_a_placeholder_t3d2_without_an_instrument_column_is_not_asked_for_kinds():
    # A stub table (`Item | Value`) holds no instruments: the columns check reports it as before.
    stub = "### T3D.2 - Register\n\n| Item | Value |\n| --- | --- |\n| Observed | Not supplied |\n"
    with judging_scope(PINNED):
        assert not [i for i in ms.issues("CP-3C", stub) if "Row kind" in i]


@pytest.mark.parametrize("written", ("drawn:", "drawn.", "drawn:.", "drawn.:", "Drawn :"))
def test_a_kind_with_a_trailing_colon_or_full_stop_is_read_in_both_readers(written):
    text = with_kinds(cp3c(), {name: written for name in KINDS})
    with judging_scope(PINNED):
        assert ms.issues("CP-3C", text) == ()
    assert maturities([("Term loan", "3,000", IN, written)], "2500") == "3,000 GBP m"


@pytest.mark.parametrize("name", ("Subtotal of term debt", "Sub-total, senior", "Subtotal: drawn"))
def test_a_drawn_row_whose_name_starts_with_subtotal_is_sent_back(name):
    text = with_kinds(cp3c(wall=[*WALL, (name, "5", "EUR", "m", "1.0")]), {**KINDS, name: "drawn"})
    with judging_scope(PINNED):
        (issue,) = [i for i in ms.issues("CP-3C", text) if "give the right kind" in i]
    assert f"`{name}`" in issue


def test_equal_rows_of_one_name_and_amount_use_the_wider_rounding_not_the_sum_or_the_last():
    # 30 (rounding 0.5) and 30.0 (rounding 0.05), same name and amount: due 60.0, each row
    # allowed the wider 0.5: 1.0 in all, about 0.1 more for the stated cell. A stated 60.4 is
    # inside it; 61.2 (1.2 away) is not (the sum of the two roundings would allow it).
    wall = [("Term loan", "30", "EUR", "m", "1.0"), ("Term loan", "30.0", "EUR", "m", "1.0")]

    def answer(stated: str) -> str:
        funding = cash_only("20", stated, "20", "40")
        text = with_kinds(cp3c(wall=wall, funding=funding), {"Term loan": "drawn"})
        with judging_scope(PINNED):
            return statuses(ms.run("CP-3C", text))["Maturities due"]

    assert answer("60.4") == "agreed"
    assert answer("61.2") == "disagreed"


def test_the_rounding_of_a_row_that_is_not_drawn_does_not_widen_a_drawn_one():
    # Drawn 30.0 (rounding 0.05) beside a memo 30 of the same name (0.5): due 30.0, slack 0.05.
    wall = [("Term loan", "30.0", "EUR", "m", "1.0"), ("Term loan", "30", "EUR", "m", "1.0")]
    kinds_of = {"Term loan": "drawn"}
    text = with_kinds(cp3c(wall=wall, funding=cash_only("20", "30.4", "20", "10")), kinds_of)
    lines = text.split("\n")
    at = max(i for i, line in enumerate(lines) if line.startswith("| Term loan |"))
    lines[at] = lines[at].replace("| drawn |", "| memo |")
    with judging_scope(PINNED):
        assert statuses(ms.run("CP-3C", "\n".join(lines)))["Maturities due"] == "disagreed"


def test_a_standalone_check_reads_the_kind_column_when_it_is_there():
    # No judged instructions at all: the column is read, so only the drawn rows are due (750).
    text = with_kinds(cp3c(wall=[*WALL, *EXTRA]), {**KINDS, **EXTRA_KINDS})
    assert ms.run("CP-3C", text)[0].recomputed == 750.0


def test_a_memo_row_without_an_amount_does_not_make_the_figure_a_floor():
    rows = [("Term loan", "3,000", IN, "drawn"), ("Note", "Not supplied: not stated", IN, "memo")]
    assert maturities(rows, "2500") == "3,000 GBP m"


def test_a_positive_adjustment_does_not_make_the_figure_a_floor():
    rows = [("Term loan", "3,000", IN, "drawn"), ("Costs", "100", IN, "adjustment")]
    assert maturities(rows, "2500") == "3,000 GBP m"
