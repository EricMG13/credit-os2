"""CP-3's recovery waterfall check and CP-4C's T4E.5/T4E.6 check: what they read as a claim, a
fulcrum name, a title, a pooled step and a note (SYNTHETIC handoffs, USD m, figures worked by hand;
the expected statuses and figures are literals, not production output)."""

import pytest

from deploy_workflow import method_scripts as ms
from tests.test_method_scripts import WATERFALL, by_case, cp3, edited
from tests.test_method_scripts_rest import BASE_ROWS, cp4c, cp4c_run, swap, t4e5

# --- CP-3: a row with an Amount that is not marked `Claim:` ------------------------------------


def test_cp3_a_claim_row_without_its_prefix_makes_the_whole_check_not_checked():
    # Term Loan B 300 is a claim written without `Claim:` and with fractions, not percentages.
    rows = [
        ("Term Loan B", "300", "0.433", "1.0", "1.0", "USD", "m")
        if r[0] == "Claim: Term Loan B"
        else r
        for r in WATERFALL
    ]
    outcomes = ms.run("CP-3", cp3(rows))
    assert [o.status for o in outcomes] == ["not checked"]
    assert "`Term Loan B`" in outcomes[0].reason
    assert ms.issues("CP-3", cp3(rows)) == ()


def test_cp3_a_total_row_with_an_amount_is_still_named_and_the_rest_checked():
    rows = [*WATERFALL[:5], ("Subtotal debt", "550", "—", "—", "—", "USD", "m"), *WATERFALL[5:]]
    outcomes = ms.run("CP-3", cp3(rows))
    assert outcomes[0].figure == "Row: Subtotal debt" and outcomes[0].status == "not checked"
    assert {o.status for o in outcomes[1:]} == {"agreed"}


# --- CP-3: the fulcrum names a claim by its full name ------------------------------------------

TWO_NOTES = [
    ("Enterprise value", "—", "—", "420", "—", "USD", "m"),
    ("EV multiple", "—", "—", "4.2x", "—", "—", "—"),
    ("EV metric", "—", "—", "100", "—", "USD", "m"),
    ("EV basis", "—", "—", "FY2024 EBITDA; multiple from evidence S4", "—", "—", "—"),
    ("Claim: Senior Notes (2027)", "300", "—", "100%", "—", "USD", "m"),
    ("Claim: Senior Notes (2029)", "300", "—", "40%", "—", "USD", "m"),
    ("Fulcrum", "—", "—", "{fulcrum}", "—", "—", "—"),
    ("Residual to equity", "—", "—", "0", "—", "USD", "m"),
]


def two_notes(fulcrum):
    return [tuple(c.replace("{fulcrum}", fulcrum) for c in r) for r in TWO_NOTES]


@pytest.mark.parametrize(
    ("stated", "status"),
    [
        ("Senior Notes (2027)", "disagreed"),  # 2029 is the first partial recovery
        ("Senior Notes (2029)", "agreed"),
        ("Claim: Senior Notes (2029) - 40% recovery", "agreed"),
        ("Senior Notes", "not checked"),  # names neither of two claims
    ],
)
def test_cp3_a_fulcrum_names_one_of_two_claims_sharing_a_stem(stated, status):
    found = by_case(ms.run("CP-3", cp3(two_notes(stated))), "Base")
    assert found["Fulcrum"].status == status, stated


def test_cp3_a_note_after_the_only_claim_of_that_name_is_still_stripped():
    for stated in ("Senior Notes (fulcrum)", "Senior Notes - 25% recovery", "Claim: Senior Notes"):
        rows = edited("Fulcrum", base=stated)
        assert by_case(ms.run("CP-3", cp3(rows)), "Base")["Fulcrum"].status == "agreed", stated


# --- CP-3: the heading that is the waterfall's title -------------------------------------------


@pytest.mark.parametrize(
    "limits",
    [
        "#### Recovery waterfall limitations",
        "**Recovery waterfall: limitations**",
        "### Recovery waterfall - limitations and caveats",
    ],
)
def test_cp3_a_limitations_heading_naming_the_waterfall_is_not_a_second_table(limits):
    text = cp3(edited("Residual to equity", high="999")).replace(
        "## Gaps", f"{limits}\nThe recoveries are indicative.\n## Gaps"
    )
    found = ms.run("CP-3", text)
    assert [o.status for o in found if o.status == "disagreed"] == ["disagreed"]
    assert not any("headings" in o.reason for o in found)


def test_cp3_two_genuine_waterfall_tables_are_still_ambiguous():
    table = cp3().split("### Recovery waterfall")[1].split("## Gaps")[0]
    text = cp3().replace("## Gaps", f"### Recovery waterfall (restated)\n{table}\n## Gaps")
    (outcome,) = ms.run("CP-3", text)
    assert outcome.status == "not checked" and "2 recovery waterfall headings" in outcome.reason


# --- CP-4C: a pooled group with a row set by the governing evidence ----------------------------

POOL = [
    ("Base", "HoldCo", "1,000", "Admin and DIP: 100", "100", "900"),
    ("Base", "HoldCo", "1,000", "Senior secured TLB: 600", "550 (settlement)", "350"),
    ("Base", "HoldCo", "1,000", "Senior notes: 500", "350", "0"),
]


def test_cp4c_rows_after_a_settled_row_of_a_pool_are_not_recomputed():
    found = {o.figure: o for o in cp4c_run(cp4c(t4e5(POOL)))}
    for name in ("Allocation", "Residual"):
        assert found[f"{name}: Senior secured TLB (Base, HoldCo)"].status == "not checked"
        assert found[f"{name}: Senior notes (Base, HoldCo)"].status == "not checked"
    # the row above the settlement is still checked
    assert found["Allocation: Admin and DIP (Base, HoldCo)"].status == "agreed"
    assert "disagreed" not in {o.status for o in found.values()}
    assert ms.issues("CP-4C", cp4c(t4e5(POOL))) == ()


def test_cp4c_an_unsettled_pool_is_still_allocated_row_by_row():
    pool = [
        ("Base", "HoldCo", "1,000", "Admin and DIP: 100", "100", "900"),
        ("Base", "HoldCo", "1,000", "Senior secured TLB: 600", "600", "300"),
        ("Base", "HoldCo", "1,000", "Senior notes: 500", "300", "0"),
    ]
    found = {o.figure: o.status for o in cp4c_run(cp4c(t4e5(pool)))}
    assert found["Allocation: Senior notes (Base, HoldCo)"] == "agreed"
    wrong = swap(pool, 2, 4, "500")
    found = {o.figure: o.status for o in cp4c_run(cp4c(t4e5(wrong)))}
    assert found["Allocation: Senior notes (Base, HoldCo)"] == "disagreed"


# --- CP-4C: what after an allocation figure is a note ------------------------------------------


@pytest.mark.parametrize("cell", ["(650m)", "(USD 650m)", "(650)", "-650"])
def test_cp4c_a_bracketed_figure_with_a_unit_is_a_figure_not_a_note(cell):
    rows = swap(BASE_ROWS, 1, 4, cell)  # the TLB takes 600; 650 is wrong
    found = {o.figure: o.status for o in cp4c_run(cp4c(t4e5(rows)))}
    assert found["Allocation: Senior secured TLB (Base, HoldCo)"] == "disagreed", cell
    assert found["Fulcrum (Base)"] == "agreed"


@pytest.mark.parametrize("cell", ["600 (USD m)", "600 (full)", "600 (USD millions)"])
def test_cp4c_a_clarifier_after_the_figure_is_not_a_note(cell):
    rows = swap(BASE_ROWS, 1, 4, cell)
    found = {o.figure: o.status for o in cp4c_run(cp4c(t4e5(rows)))}
    assert found["Allocation: Senior secured TLB (Base, HoldCo)"] == "agreed", cell
    assert found["Fulcrum (Base)"] == "agreed"


def test_cp4c_a_reason_after_the_figure_is_still_a_note():
    rows = swap(BASE_ROWS, 1, 4, "550 (settlement)")
    found = {o.figure: o for o in cp4c_run(cp4c(t4e5(rows)))}
    out = found["Allocation: Senior secured TLB (Base, HoldCo)"]
    assert out.status == "not checked" and "settlement" in out.reason
    assert found["Fulcrum (Base)"].status == "not checked"


# --- round 2: a fulcrum name beside a claim that begins with it; wider total rows -------------


def stems(claims, ev, fulcrum):
    """A CP-3 table: the claims in order (name, amount) against one Base EV; the fulcrum cell."""
    rows = [
        ("Enterprise value", "—", "—", ev, "—", "USD", "m"),
        ("EV multiple", "—", "—", "4.2x", "—", "—", "—"),
        ("EV metric", "—", "—", "100", "—", "USD", "m"),
        ("EV basis", "—", "—", "FY2024 EBITDA; multiple from evidence S4", "—", "—", "—"),
        *[(f"Claim: {n}", a, "—", "50%", "—", "USD", "m") for n, a in claims],
        ("Fulcrum", "—", "—", fulcrum, "—", "—", "—"),
        ("Residual to equity", "—", "—", "0", "—", "USD", "m"),
    ]
    return cp3(rows)


def cp4c_stems(first, second, available, fulcrum):
    """A CP-4C chain: `first` is paid `available` of its 300, `second` (400) gets nothing."""
    rows = [
        ("Base", "HoldCo", available, f"{first}: 300", available, "0"),
        ("Base", "HoldCo", "0", f"{second}: 400", "0", "0"),
    ]
    return cp4c(t4e5(rows), base=fulcrum)


DEBT = (("Debt", "300"), ("Debt Facility", "400"))
NOTES = (("Senior Notes", "300"), ("Senior Notes (2027)", "400"))


@pytest.mark.parametrize("cell", ["Debt (84%)", "Debt - 84% recovery", "Claim: Debt (84%)"])
def test_cp3_a_noted_fulcrum_names_the_claim_that_another_claim_only_shares_a_word_with(cell):
    found = by_case(ms.run("CP-3", stems(DEBT, "250", cell)), "Base")
    assert found["Fulcrum"].status == "agreed", cell


def test_cp3_a_noted_fulcrum_for_debt_is_disagreed_when_debt_facility_is_the_fulcrum():
    found = by_case(ms.run("CP-3", stems(DEBT, "350", "Debt (66.7%)")), "Base")
    assert found["Fulcrum"].status == "disagreed"


@pytest.mark.parametrize("cell", ["Senior Notes (84%)", "Senior Notes - 84% recovery"])
def test_cp3_a_noted_fulcrum_names_the_plain_claim_when_a_dated_claim_also_exists(cell):
    found = by_case(ms.run("CP-3", stems(NOTES, "250", cell)), "Base")
    assert found["Fulcrum"].status == "agreed", cell


@pytest.mark.parametrize("cell", ["Debt (84%)", "Debt - 84% recovery"])
def test_cp4c_a_noted_fulcrum_names_the_claim_that_another_claim_only_shares_a_word_with(cell):
    found = {o.figure: o.status for o in cp4c_run(cp4c_stems("Debt", "Debt Facility", "250", cell))}
    assert found["Fulcrum (Base)"] == "agreed", cell


def test_cp4c_a_noted_fulcrum_for_debt_is_disagreed_when_debt_facility_is_the_fulcrum():
    text = cp4c_stems("Debt", "Debt Facility", "350", "Debt (66.7%)")
    assert {o.figure: o.status for o in cp4c_run(text)}["Fulcrum (Base)"] == "disagreed"


@pytest.mark.parametrize("cell", ["Senior Notes (84%)", "Senior Notes - 84% recovery"])
def test_cp4c_a_noted_fulcrum_names_the_plain_claim_when_a_dated_claim_also_exists(cell):
    text = cp4c_stems("Senior Notes", "Senior Notes (2027)", "250", cell)
    assert {o.figure: o.status for o in cp4c_run(text)}["Fulcrum (Base)"] == "agreed", cell


@pytest.mark.parametrize(
    "label",
    ["Totals", "Grand total", "Sum of claims", "Sum", "Aggregate claims", "Total debt"],
)
def test_cp3_a_total_row_by_any_common_name_is_named_and_the_rest_checked(label):
    rows = [*WATERFALL[:5], (label, "550", "—", "—", "—", "USD", "m"), *WATERFALL[5:]]
    outcomes = ms.run("CP-3", cp3(rows))
    assert outcomes[0].figure == f"Row: {label}" and outcomes[0].status == "not checked"
    assert {o.status for o in outcomes[1:]} == {"agreed"}


@pytest.mark.parametrize("label", ["Gross claims", "Memo: senior debt"])
def test_cp3_a_row_that_may_be_a_claim_still_aborts_the_check(label):
    rows = [*WATERFALL[:5], (label, "550", "—", "—", "—", "USD", "m"), *WATERFALL[5:]]
    outcomes = ms.run("CP-3", cp3(rows))
    assert [o.status for o in outcomes] == ["not checked"]


@pytest.mark.parametrize("cell", ["(550 settlement)", "(settlement 550)"])
def test_cp4c_a_whole_cell_bracket_of_a_figure_and_a_word_is_a_note(cell):
    rows = [("Base", "HoldCo", "900", "Senior secured TLB: 600", cell, "350")]
    found = {o.figure: o for o in cp4c_run(cp4c(t4e5(rows)))}
    out = found["Allocation: Senior secured TLB (Base, HoldCo)"]
    assert out.status == "not checked" and "settlement" in out.reason, cell
    assert found["Residual: Senior secured TLB (Base, HoldCo)"].status == "not checked"


def test_cp3_an_ascii_hyphen_dated_claim_does_not_block_the_shorter_claim_name():
    # BASE 030805f: EV 350 pays Senior Notes (300) in full and 50 of the 2029 notes (400): the
    # fulcrum is `Senior Notes - 2029`, and `Senior Notes (2029)` names it; agreed
    rows = [
        ("Enterprise value", "—", "—", "350", "—", "USD", "m"),
        ("EV multiple", "—", "—", "3.5x", "—", "—", "—"),
        ("EV metric", "—", "—", "100", "—", "USD", "m"),
        ("EV basis", "—", "—", "FY2024 EBITDA; multiple from evidence S4", "—", "—", "—"),
        ("Claim: Senior Notes", "300", "—", "100%", "—", "USD", "m"),
        ("Claim: Senior Notes - 2029", "400", "—", "12.5%", "—", "USD", "m"),
        ("Fulcrum", "—", "—", "Senior Notes (2029)", "—", "—", "—"),
        ("Residual to equity", "—", "—", "0", "—", "USD", "m"),
    ]
    found = by_case(ms.run("CP-3", cp3(rows)), "Base")
    assert found["Fulcrum"].status == "agreed"


# --- Task 3.2: CP-3 Dual-EV sensitivity rule --------------------------------------------------

# Hand-worked independent answer key (USD m):
# T4.8 Public Trading: Low 200 (2.0x), Median 420 (4.2x), High 700 (7.0x) on EBITDA 100.
# T4.9 Precedent M&A:  Low 300 (3.0x), Median 600 (6.0x), High 800 (8.0x) on EBITDA 100.
# Claims: Cost 20, TLB 300, Senior Notes 200 (total stack 520).
# - T4.8 Base EV 420: 420-20 = 400 -> TLB 100%, Senior Notes 50% -> fulcrum = Senior Notes, Res 0.
# - T4.9 Base EV 600: 600-20 = 580 -> TLB 100%, Senior Notes 100%, Res 80 -> fulcrum = None.
# - T4.8 Low EV 200: 200-20 = 180 -> TLB 60% -> fulcrum = TLB, Senior Notes 0%, Res 0.
# - T4.8 High EV 700: 700-20 = 680 -> TLB 100%, Senior Notes 100%, Res 180 -> fulcrum = None.


def _dual_cp1c(
    *,
    t48: tuple[str, str, str] | None = ("200", "420", "700"),
    t49: tuple[str, str, str] | None = ("300", "600", "800"),
    unit: str = "USD m",
    metric: str = "EBITDA 100",
) -> str:
    rows: list[str] = []
    if t48 is not None:
        rows.append(
            f"| Public Trading EV/EBITDA (T4.8) | T4.6 | {metric} "
            f"| {t48[0]} | {t48[1]} | {t48[2]} |"
        )
    if t49 is not None:
        rows.append(
            f"| Precedent M&A TV/EBITDA (T4.9) | T4.6 | {metric} | {t49[0]} | {t49[1]} | {t49[2]} |"
        )
    return "\n".join(
        [
            "## Findings",
            "### T4.10 — Implied EV",
            (
                f"| Method | Multiple Source/Value | Borrower Metric | Low ({unit}) "
                f"| Median ({unit}) | High ({unit}) |"
            ),
            "|---|---|---|---|---|---|",
            *rows,
        ]
    )


def _dual_waterfall_rows(
    *,
    evs: tuple[str, str, str] = ("200", "420", "700"),
    mults: tuple[str, str, str] = ("2.0x", "4.2x", "7.0x"),
    basis: str = "CP-1C T4.10 EV/EBITDA",
    metric: str = "100",
    alloc: tuple[
        tuple[str, str, str],
        tuple[str, str, str],
        tuple[str, str, str],
        tuple[str, str, str],
    ] = (
        ("60.0%", "100%", "100%"),
        ("0%", "50.0%", "100%"),
        ("TLB", "Senior Notes", "None"),
        ("0", "0", "180"),
    ),
) -> list[tuple[str, str, str, str, str, str, str]]:
    tlb_rec, notes_rec, fulcra, residuals = alloc
    return [
        ("Enterprise value", "—", *evs, "USD", "m"),
        ("EV multiple", "—", *mults, "—", "—"),
        ("EV metric", "—", metric, metric, metric, "USD", "m"),
        ("EV basis", "—", basis, basis, basis, "—", "—"),
        ("Cost: Administrative claims", "20", "—", "—", "—", "USD", "m"),
        ("Claim: TLB", "300", *tlb_rec, "USD", "m"),
        ("Claim: Senior Notes", "200", *notes_rec, "USD", "m"),
        ("Fulcrum", "—", *fulcra, "—", "—"),
        ("Residual to equity", "—", *residuals, "USD", "m"),
    ]


def test_cp3_dual_ev_missing_alternative_sensitivity_is_sent_back():
    text = cp3(_dual_waterfall_rows())
    upstream = {"CP-1C": _dual_cp1c()}
    outcomes = {o.figure: o for o in ms.run("CP-3", text, upstream)}
    assert outcomes["EV multiple (Base) from CP-1C T4.10"].status == "agreed"
    alt = outcomes["Alternative EV sensitivity"]
    assert alt.status == "missing"
    issues = ms.issues("CP-3", text, upstream)
    assert any("Alternative EV sensitivity" in issue for issue in issues)


def test_cp3_dual_ev_inaccurate_unchanged_claim_is_disagreed():
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A (T4.9) EV 600: fulcrum unchanged (Senior Notes)",
        "—",
        "—",
        "—",
    )
    text = cp3([*_dual_waterfall_rows(), alt_row])
    upstream = {"CP-1C": _dual_cp1c()}
    outcomes = {o.figure: o for o in ms.run("CP-3", text, upstream)}
    alt = outcomes["Alternative EV sensitivity"]
    assert alt.status == "disagreed"
    assert alt.recomputed_label == "no fulcrum"
    issues = ms.issues("CP-3", text, upstream)
    assert any("no fulcrum" in issue and "recovery_waterfall.py" in issue for issue in issues)


def test_cp3_dual_ev_accurate_shift_to_none_row_and_prose_accepted():
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A (T4.9) EV 600 shifts fulcrum from Senior Notes to None (all debt covered)",
        "—",
        "—",
        "—",
    )
    upstream = {"CP-1C": _dual_cp1c()}
    text_row = cp3([*_dual_waterfall_rows(), alt_row])
    outcomes_row = {o.figure: o for o in ms.run("CP-3", text_row, upstream)}
    assert outcomes_row["Alternative EV sensitivity"].status == "agreed"
    assert ms.issues("CP-3", text_row, upstream) == ()

    text_prose = cp3(_dual_waterfall_rows()).replace(
        "## Gaps",
        "### Alternative EV sensitivity\n"
        "Precedent M&A (T4.9) EV 600 shifts fulcrum from Senior Notes to None "
        "(all debt covered).\n## Gaps",
    )
    outcomes_prose = {o.figure: o for o in ms.run("CP-3", text_prose, upstream)}
    assert outcomes_prose["Alternative EV sensitivity"].status == "agreed"
    assert ms.issues("CP-3", text_prose, upstream) == ()


def test_cp3_dual_ev_vague_filler_is_missing():
    alt_row = ("Alternative EV sensitivity", "—", "—", "alternative EV noted", "—", "—", "—")
    text = cp3([*_dual_waterfall_rows(), alt_row])
    upstream = {"CP-1C": _dual_cp1c()}
    outcomes = {o.figure: o for o in ms.run("CP-3", text, upstream)}
    assert outcomes["Alternative EV sensitivity"].status == "missing"
    assert ms.issues("CP-3", text, upstream)


def test_cp3_dual_ev_when_alternative_keeps_same_fulcrum():
    # T4.9 EV 450: 450 - 20 = 430 -> TLB 100%, Senior Notes 65% -> Senior Notes still fulcrum.
    upstream = {"CP-1C": _dual_cp1c(t49=("300", "450", "800"))}
    good_row = ("Alternative EV sensitivity", "—", "—", "unchanged (Senior Notes)", "—", "—", "—")
    good_text = cp3([*_dual_waterfall_rows(), good_row])
    outcomes = {o.figure: o for o in ms.run("CP-3", good_text, upstream)}
    assert outcomes["Alternative EV sensitivity"].status == "agreed"
    assert ms.issues("CP-3", good_text, upstream) == ()

    bad_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A EV 450 shifts fulcrum to TLB",
        "—",
        "—",
        "—",
    )
    bad_text = cp3([*_dual_waterfall_rows(), bad_row])
    bad_outcomes = {o.figure: o for o in ms.run("CP-3", bad_text, upstream)}
    assert bad_outcomes["Alternative EV sensitivity"].status == "disagreed"
    assert bad_outcomes["Alternative EV sensitivity"].recomputed_label == "Senior Notes"


@pytest.mark.parametrize(
    ("t48", "basis"),
    [
        (None, "CP-1C T4.10 T4.9 TV/EBITDA"),
        (None, "CP-1C T4.10 EV/EBITDA"),
        (("Not Calculable", "Not Calculable", "Not Calculable"), "CP-1C T4.10 EV/EBITDA"),
    ],
)
def test_cp3_private_issuer_t49_only_needs_no_alternative_ev_sensitivity(t48, basis):
    # At T4.9 300 / 600 / 800 on Cost 20, TLB 300, Senior Notes 200:
    # Low 300 -> 280 -> TLB 93.33%, Notes 0%, fulcrum TLB, residual 0.
    # Base 600 -> 580 -> TLB 100%, Notes 100%, fulcrum None, residual 80.
    # High 800 -> 780 -> TLB 100%, Notes 100%, fulcrum None, residual 280.
    rows = _dual_waterfall_rows(
        evs=("300", "600", "800"),
        mults=("3.0x", "6.0x", "8.0x"),
        basis=basis,
        alloc=(
            ("93.3%", "100%", "100%"),
            ("0%", "100%", "100%"),
            ("TLB", "None", "None"),
            ("0", "80", "280"),
        ),
    )
    upstream = {"CP-1C": _dual_cp1c(t48=t48)}
    outcomes = ms.run("CP-3", cp3(rows), upstream)
    assert all(o.figure != "Alternative EV sensitivity" for o in outcomes)
    assert {o.status for o in outcomes} == {"agreed"}
    assert ms.issues("CP-3", cp3(rows), upstream) == ()


def test_cp3_explicit_t49_anchor_checks_t48_as_alternative_ev():
    # Anchored to T4.9 (300/600/800) when BOTH T4.8 (200/420/700) and T4.9 exist.
    # Base T4.9 EV 600 -> no fulcrum; alternative T4.8 EV 420 -> Senior Notes (50%).
    upstream = {"CP-1C": _dual_cp1c()}
    t49_alloc = (
        ("93.3%", "100%", "100%"),
        ("0%", "100%", "100%"),
        ("TLB", "None", "None"),
        ("0", "80", "280"),
    )
    good_alt = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Public Trading (T4.8) EV 420 shifts fulcrum from None to Senior Notes (50%)",
        "—",
        "—",
        "—",
    )
    good_rows = [
        *_dual_waterfall_rows(
            evs=("300", "600", "800"),
            mults=("3.0x", "6.0x", "8.0x"),
            basis="CP-1C T4.10 T4.9 TV/EBITDA",
            alloc=t49_alloc,
        ),
        good_alt,
    ]
    assert ms.issues("CP-3", cp3(good_rows), upstream) == ()

    bad_alt = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "unchanged (no fulcrum)",
        "—",
        "—",
        "—",
    )
    bad_rows = [
        *_dual_waterfall_rows(
            evs=("300", "600", "800"),
            mults=("3.0x", "6.0x", "8.0x"),
            basis="CP-1C T4.10 T4.9 TV/EBITDA",
            alloc=t49_alloc,
        ),
        bad_alt,
    ]
    outcomes = {o.figure: o for o in ms.run("CP-3", cp3(bad_rows), upstream)}
    assert outcomes["Alternative EV sensitivity"].status == "disagreed"
    assert outcomes["Alternative EV sensitivity"].recomputed_label == "Senior Notes"


def test_cp3_dual_ev_rebased_to_cp3_own_metric_and_rounding_boundary():
    # T4.8 = 2.0x / 4.2x / 7.0x on EBITDA 100; T4.9 = 3.0x / 6.0x / 8.0x on EBITDA 100.
    # CP-3 applies multiples to own EBITDA 120:
    # Base T4.8 = 4.2 * 120 = 504 (504-20 = 484 -> Senior Notes 92%, fulcrum = Senior Notes).
    # Alt T4.9 = 6.0 * 120 = 720 (720-20 = 700 -> Senior Notes 100%, Res 180 -> no fulcrum).
    upstream = {"CP-1C": _dual_cp1c()}
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A (T4.9) EV 720 shifts fulcrum to None",
        "—",
        "—",
        "—",
    )
    rows = [
        *_dual_waterfall_rows(
            evs=("240", "504", "840"),
            mults=("2.0x", "4.2x", "7.0x"),
            metric="120",
            alloc=(
                ("73.3%", "100%", "100%"),
                ("0%", "92.0%", "100%"),
                ("TLB", "Senior Notes", "None"),
                ("0", "0", "320"),
            ),
        ),
        alt_row,
    ]
    outcomes = {o.figure: o for o in ms.run("CP-3", cp3(rows), upstream)}
    assert outcomes["Alternative EV sensitivity"].status == "agreed"
    assert "720" in outcomes["Alternative EV sensitivity"].reason
    assert ms.issues("CP-3", cp3(rows), upstream) == ()

    # Boundary: T4.9 Base EV 520 (+-0.5 -> 519.5..520.5).
    # Cost 20 + TLB 300 + Senior Notes 200 = 520: at 519.5 Senior Notes; at 520.5 no fulcrum.
    # Both statements sit inside the rounding interval and are accepted.
    boundary_upstream = {"CP-1C": _dual_cp1c(t49=("300", "520", "800"))}
    for stmt in ("unchanged (Senior Notes)", "shifts fulcrum to None"):
        b_row = ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")
        b_out = {
            o.figure: o
            for o in ms.run("CP-3", cp3([*_dual_waterfall_rows(), b_row]), boundary_upstream)
        }
        assert b_out["Alternative EV sensitivity"].status == "agreed", stmt


def test_cp3_dual_ev_currency_mismatch_is_not_checked_on_math_not_crash():
    # CP-1C T4.10 in EUR m while CP-3 waterfall is in USD m -> Alt EV math is `not checked`.
    upstream = {"CP-1C": _dual_cp1c(unit="EUR m", metric="EBITDA EUR 100m")}
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A (T4.9) EV shifts fulcrum to None",
        "—",
        "—",
        "—",
    )
    rows = [*_dual_waterfall_rows(), alt_row]
    outcomes = {o.figure: o for o in ms.run("CP-3", cp3(rows), upstream)}
    alt = outcomes["Alternative EV sensitivity"]
    assert alt.status == "not checked"
    assert "EUR" in alt.reason and "USD" in alt.reason
    assert ms.issues("CP-3", cp3(rows), upstream) == ()


# --- Task 3.2 Fix Round 1: H1, H2, H3, M1, M2, L1, L2 causal regressions -----------------------


def test_cp3_dual_ev_negated_shift_and_negated_unchanged_cues():
    # H1a: negated shift cues ("does not shift...", "no shift in fulcrum") mean unchanged.
    # At T4.9 EV 450, Senior Notes remains fulcrum -> agreed; at EV 600 -> disagreed.
    for stmt in (
        "Precedent EV 450 does not shift the fulcrum",
        "Precedent EV 450 does not shift fulcrum; remains Senior Notes",
        "Precedent EV 450 does not change the fulcrum (Senior Notes)",
        "Precedent EV 450: no shift in fulcrum",
        "Precedent EV 450: fulcrum does not shift",
    ):
        alt_row = ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")
        rows = [*_dual_waterfall_rows(), alt_row]
        out_450 = {
            o.figure: o
            for o in ms.run("CP-3", cp3(rows), {"CP-1C": _dual_cp1c(t49=("300", "450", "800"))})
        }
        assert out_450["Alternative EV sensitivity"].status == "agreed", stmt

        out_600 = {
            o.figure: o
            for o in ms.run("CP-3", cp3(rows), {"CP-1C": _dual_cp1c(t49=("300", "600", "800"))})
        }
        assert out_600["Alternative EV sensitivity"].status == "disagreed", stmt

    # H1b: negated unchanged ("does not remain the fulcrum") + "becomes the fulcrum" -> shift=True.
    # At T4.9 EV 250 (250-20=230 -> TLB 76.7% -> fulcrum=TLB): agreed.
    stmt_becomes = (
        "Precedent EV 250: TLB becomes the fulcrum (Senior Notes does not remain the fulcrum)"
    )
    alt_becomes = ("Alternative EV sensitivity", "—", "—", stmt_becomes, "—", "—", "—")
    upstream_250 = {"CP-1C": _dual_cp1c(t49=("150", "250", "400"))}
    rows_250 = [*_dual_waterfall_rows(), alt_becomes]
    out_250 = {o.figure: o for o in ms.run("CP-3", cp3(rows_250), upstream_250)}
    assert out_250["Alternative EV sensitivity"].status == "agreed"
    assert ms.issues("CP-3", cp3(rows_250), upstream_250) == ()


def test_cp3_dual_ev_borrower_metric_header_unit_prevents_slack_explosion():
    # H2: Borrower Metric (USD bn) with `EBITDA 0.1` == 100 USD m (same as CP-3's EV metric 100).
    # Must NOT produce bogus alt_slack=303.5 that lets false claim "shifts fulcrum to TLB" pass!
    hdr_cp1c = (
        "## Findings\n"
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric (USD bn) "
        "| Low (USD m) | Median (USD m) | High (USD m) |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA 0.1 | 200 | 420 | 700 |\n"
        "| Precedent M&A TV/EBITDA (T4.9) | T4.6 | EBITDA 0.1 | 300 | 600 | 800 |"
    )
    bad_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A EV 600 shifts fulcrum to TLB",
        "—",
        "—",
        "—",
    )
    outcomes = {
        o.figure: o
        for o in ms.run("CP-3", cp3([*_dual_waterfall_rows(), bad_row]), {"CP-1C": hdr_cp1c})
    }
    assert outcomes["Alternative EV sensitivity"].status == "disagreed"
    assert outcomes["Alternative EV sensitivity"].recomputed_label == "no fulcrum"


def test_cp3_dual_ev_does_not_cross_multiply_incompatible_metric_families():
    # H3: T4.8 is EV/EBITDA on EBITDA 100; T4.9 is TV/Revenue on Revenue 500 (Base 600).
    # Must use T4.9's own Base EV 600 (no fulcrum -> agreed), not 1.2x * 100 = 120!
    asym_cp1c = (
        "## Findings\n"
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric "
        "| Low (USD m) | Median (USD m) | High (USD m) |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA 100 | 200 | 420 | 700 |\n"
        "| Precedent M&A TV/Revenue (T4.9) | T4.6 | Revenue 500 | 300 | 600 | 800 |"
    )
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A (T4.9) EV 600 shifts fulcrum to None",
        "—",
        "—",
        "—",
    )
    outcomes = {
        o.figure: o
        for o in ms.run("CP-3", cp3([*_dual_waterfall_rows(), alt_row]), {"CP-1C": asym_cp1c})
    }
    assert outcomes["Alternative EV sensitivity"].status == "agreed"
    assert "600 USD m" in outcomes["Alternative EV sensitivity"].reason


def test_cp3_dual_ev_target_extraction_and_claim_name_edge_cases():
    # M1: claim containing 'unchanged', nested parens in unchanged(...), 'to' in claim name,
    # and trailing comma/'from ...' clauses after target.
    def _custom_run(claims, fulcra, t49, stmt, evs=("200", "420", "700")):
        basis = "CP-1C T4.10 EV/EBITDA"
        rows = [
            ("Enterprise value", "—", *evs, "USD", "m"),
            ("EV multiple", "—", "2.0x", "4.2x", "7.0x", "—", "—"),
            ("EV metric", "—", "100", "100", "100", "USD", "m"),
            ("EV basis", "—", basis, basis, basis, "—", "—"),
            ("Cost: Admin", "20", "—", "—", "—", "USD", "m"),
            *[(f"Claim: {n}", a, r[0], r[1], r[2], "USD", "m") for n, a, r in claims],
            ("Fulcrum", "—", *fulcra, "—", "—"),
            ("Residual to equity", "—", "0", "0", "180", "USD", "m"),
            ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—"),
        ]
        return {o.figure: o for o in ms.run("CP-3", cp3(rows), {"CP-1C": _dual_cp1c(t49=t49)})}[
            "Alternative EV sensitivity"
        ]

    # 1. Claim name containing "Unchanged": must NOT trigger _UNCHANGED_CUES.
    o_unch = _custom_run(
        [
            ("TLB", "300", ("60%", "100%", "100%")),
            ("Notes (Unchanged Terms)", "200", ("0%", "50%", "100%")),
        ],
        ("TLB", "TLB", "None"),
        ("300", "420", "800"),
        "Precedent EV 420 -> Notes (Unchanged Terms)",
        evs=("200", "250", "700"),
    )
    assert o_unch.status == "agreed"

    # 2. Nested parens in unchanged(...): catches wrong year (2027) vs (2029).
    o_wrong_stem = _custom_run(
        [
            ("Senior Notes", "300", ("60%", "100%", "100%")),
            ("Senior Notes (2029)", "200", ("0%", "50%", "100%")),
        ],
        ("Senior Notes", "Senior Notes (2029)", "None"),
        ("300", "450", "800"),
        "unchanged (Senior Notes (2027))",
    )
    assert o_wrong_stem.status == "disagreed"

    # 3. Claim containing "to" in "from X to Y":
    o_to = _custom_run(
        [
            ("TLB", "300", ("60%", "100%", "100%")),
            ("Notes Due to HoldCo", "200", ("0%", "50%", "100%")),
        ],
        ("TLB", "Notes Due to HoldCo", "None"),
        ("150", "250", "400"),
        "Precedent EV 250 shifts fulcrum from Notes Due to HoldCo to TLB",
    )
    assert o_to.status == "agreed"

    # 4. Trailing comma / "from ..." / "fulcrum is ..." clauses:
    for stmt, t49 in (
        ("Precedent EV 600 shifts fulcrum to None, residual 80", ("300", "600", "800")),
        ("Precedent EV 600: fulcrum is None, residual 80", ("300", "600", "800")),
        ("Precedent EV 600: fulcrum None", ("300", "600", "800")),
        ("Precedent EV 450: fulcrum is Senior Notes (65%), residual 0", ("300", "450", "800")),
        ("Precedent EV 250 shifts fulcrum to TLB from Senior Notes", ("150", "250", "400")),
        (
            "Precedent EV 250 shifts fulcrum to TLB, leaving Senior Notes at 0%",
            ("150", "250", "400"),
        ),
    ):
        alt_row = ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")
        out = {
            o.figure: o
            for o in ms.run(
                "CP-3",
                cp3([*_dual_waterfall_rows(), alt_row]),
                {"CP-1C": _dual_cp1c(t49=t49)},
            )
        }["Alternative EV sensitivity"]
        assert out.status == "agreed", stmt


def test_cp3_dual_ev_failure_isolation_on_negative_alt_ev_and_incomplete_primary():
    # M2a: incomplete primary waterfall -> Alternative EV sensitivity is `not checked`.
    basis = "CP-1C T4.10 EV/EBITDA"
    rows_missing_claim = [
        ("Enterprise value", "—", "200", "420", "700", "USD", "m"),
        ("EV multiple", "—", "2.0x", "4.2x", "7.0x", "—", "—"),
        ("EV metric", "—", "100", "100", "100", "USD", "m"),
        ("EV basis", "—", basis, basis, basis, "—", "—"),
        ("Cost: Administrative claims", "20", "—", "—", "—", "USD", "m"),
        ("Claim: TLB", "Not supplied: indenture missing", "—", "—", "—", "USD", "m"),
        ("Claim: Senior Notes", "200", "—", "—", "—", "USD", "m"),
        ("Fulcrum", "—", "—", "—", "—", "—", "—"),
        ("Residual to equity", "—", "—", "—", "—", "USD", "m"),
        (
            "Alternative EV sensitivity",
            "—",
            "—",
            "Not calculable: TLB claim amount missing",
            "—",
            "—",
            "—",
        ),
    ]
    out_inc = {
        o.figure: o for o in ms.run("CP-3", cp3(rows_missing_claim), {"CP-1C": _dual_cp1c()})
    }
    assert out_inc["Alternative EV sensitivity"].status == "not checked"

    # M2b: negative alt_ev (-50) only marks Alternative EV sensitivity `not checked`;
    # primary waterfall outcomes remain agreed!
    neg_cp1c = _dual_cp1c(t49=("-100", "-50", "100"))
    alt_row = (
        "Alternative EV sensitivity",
        "—",
        "—",
        "Precedent M&A EV -50 shifts fulcrum to TLB",
        "—",
        "—",
        "—",
    )
    outcomes = ms.run("CP-3", cp3([*_dual_waterfall_rows(), alt_row]), {"CP-1C": neg_cp1c})
    by_fig = {o.figure: o for o in outcomes}
    assert len(outcomes) > 1
    assert by_fig["Alternative EV sensitivity"].status == "not checked"
    assert by_fig["Fulcrum (Base)"].status == "agreed"
    assert ms.issues("CP-3", cp3([*_dual_waterfall_rows(), alt_row]), {"CP-1C": neg_cp1c}) == ()


def test_cp3_dual_ev_prose_scoping_and_decorated_headings():
    # L1: ## Gaps must NOT satisfy Alternative EV sensitivity; decorated headings & bold work.
    base_text = cp3(_dual_waterfall_rows())
    upstream = {"CP-1C": _dual_cp1c()}

    gaps_text = base_text.replace(
        "None.",
        "- **Alternative EV sensitivity:** Precedent EV 600 leaves fulcrum unchanged (Notes).",
    )
    gaps_out = {o.figure: o for o in ms.run("CP-3", gaps_text, upstream)}
    assert gaps_out["Alternative EV sensitivity"].status == "missing"

    for snippet in (
        "### Alternative EV sensitivity — Precedent M&A\nPrecedent EV 600 shifts fulcrum to None.",
        "#### 1. Alternative EV sensitivity\nPrecedent EV 600 shifts fulcrum to None.",
        "### Alternative EV sensitivity (T4.9)\nPrecedent EV 600 shifts fulcrum to None.",
        "**Alternative EV sensitivity:** Precedent EV 600 shifts fulcrum to None.",
        "**Alternative EV sensitivity:**\nPrecedent EV 600 shifts fulcrum to None.",
    ):
        txt = base_text.replace("## Gaps", f"{snippet}\n## Gaps")
        out = {o.figure: o for o in ms.run("CP-3", txt, upstream)}["Alternative EV sensitivity"]
        assert out.status == "agreed", snippet
        assert not out.stated.startswith("**"), (snippet, out.stated)


def test_cp3_dual_ev_unreadable_alt_metric_when_cp3_distinct_is_not_checked():
    # L2: CP-3 uses EBITDA 120 (distinct from T4.8 EBITDA 100), while T4.9 metric is unreadable.
    # Must return `not checked` instead of silently falling back to un-rebased raw T4.9 EV 600!
    unreadable_cp1c = (
        "## Findings\n"
        "### T4.10 — Implied EV\n"
        "| Method | Multiple Source/Value | Borrower Metric "
        "| Low (USD m) | Median (USD m) | High (USD m) |\n"
        "|---|---|---|---|---|---|\n"
        "| Public Trading EV/EBITDA (T4.8) | T4.6 | EBITDA 100 | 200 | 420 | 700 |\n"
        "| Precedent M&A TV/EBITDA (T4.9) | T4.6 | EBITDA N/A | 300 | 600 | 800 |"
    )
    rows = [
        *_dual_waterfall_rows(
            evs=("240", "504", "840"),
            mults=("2.0x", "4.2x", "7.0x"),
            metric="120",
            alloc=(
                ("73.3%", "100%", "100%"),
                ("0%", "92.0%", "100%"),
                ("TLB", "Senior Notes", "None"),
                ("0", "0", "320"),
            ),
        ),
        (
            "Alternative EV sensitivity",
            "—",
            "—",
            "Precedent M&A EV 600 shifts fulcrum to None",
            "—",
            "—",
            "—",
        ),
    ]
    out = {o.figure: o for o in ms.run("CP-3", cp3(rows), {"CP-1C": unreadable_cp1c})}
    assert out["Alternative EV sensitivity"].status == "not checked"


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        ("60", "disagreed"),
        ("600", "agreed"),
        ("USD 0.600bn", "agreed"),
        ("EUR 600m", "not checked"),
    ],
)
def test_cp3_checks_explicit_alternative_ev_separately_from_its_fulcrum(amount, expected):
    stmt = f"Precedent EV {amount} shifts fulcrum to None"
    rows = [*_dual_waterfall_rows(), ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")]
    outs = {o.figure: o for o in ms.run("CP-3", cp3(rows), {"CP-1C": _dual_cp1c()})}
    assert outs["Alternative EV sensitivity"].status == "agreed"
    assert outs["Alternative EV amount"].status == expected


def test_cp3_shift_to_unchanged_fulcrum_is_disagreed():
    stmt = "Precedent EV 450 shifts fulcrum to Senior Notes"
    rows = [*_dual_waterfall_rows(), ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")]
    upstream = {"CP-1C": _dual_cp1c(t49=("300", "450", "800"))}
    outcomes = {o.figure: o for o in ms.run("CP-3", cp3(rows), upstream)}
    assert outcomes["Alternative EV sensitivity"].status == "disagreed"
    assert outcomes["Alternative EV amount"].status == "agreed"


@pytest.mark.parametrize(
    ("conclusion", "expected"),
    [
        ("fulcrum does not shift to TLB", "missing"),
        ("does not shift the fulcrum from Senior Notes to TLB; unchanged (Senior Notes)", "agreed"),
    ],
)
def test_cp3_negated_destination_needs_an_affirmative_conclusion(conclusion, expected):
    rows = [
        *_dual_waterfall_rows(),
        ("Alternative EV sensitivity", "—", "—", conclusion, "—", "—", "—"),
    ]
    upstream = {"CP-1C": _dual_cp1c(t49=("300", "450", "800"))}
    outcomes = {o.figure: o for o in ms.run("CP-3", cp3(rows), upstream)}
    assert outcomes["Alternative EV sensitivity"].status == expected


@pytest.mark.parametrize(
    ("quote", "expected"),
    [
        ("600m EUR", "not checked"),
        ("600m USD", "agreed"),
        ("0.600 billion USD", "agreed"),
        ("0.600 USD bn", "agreed"),
        ("USD 600m EUR", "not checked"),
        ("600m USD/EUR", "not checked"),
        ("600 million (eur)", "not checked"),
        ("0.600 (USD billion)", "agreed"),
        ("600m USD bn", "not checked"),
        ("US$600m", "agreed"),
        ("$600m", "not checked"),
        ("60m USD", "disagreed"),
    ],
)
def test_cp3_retains_the_full_alternative_ev_quote_in_the_evidence_record(quote, expected):
    from deploy_workflow.credit_os.evidence import check_outcome

    stmt = f"Precedent EV {quote} shifts fulcrum to None"
    rows = [*_dual_waterfall_rows(), ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")]
    record = ms.record("CP-3", cp3(rows).encode(), {"CP-1C": _dual_cp1c().encode()})
    evidence = {entry["figure"]: check_outcome(entry) for entry in record["checks"]}
    amount = evidence["Alternative EV amount"]
    assert amount["stated"] == quote
    assert amount["status"] == expected
    assert amount["recomputed"] == (None if expected == "not checked" else 600)
    assert amount["unit"] == (None if expected == "not checked" else "USD m")
    assert evidence["Alternative EV sensitivity"]["status"] == "agreed"
    assert evidence["Alternative EV sensitivity"]["stated"] == stmt


def test_cp3_terminal_letter_of_currency_is_not_a_second_scale():
    stmt = "Precedent EV 600m SEK shifts fulcrum to None"
    rows = [*_dual_waterfall_rows(), ("Alternative EV sensitivity", "—", "—", stmt, "—", "—", "—")]
    handoff = cp3(rows).replace("USD", "SEK")
    upstream = {"CP-1C": _dual_cp1c(unit="SEK m")}
    amounts = {o.figure: o for o in ms.run("CP-3", handoff, upstream)}
    assert amounts["Alternative EV amount"].status == "agreed"
    assert amounts["Alternative EV amount"].stated == "600m SEK"
