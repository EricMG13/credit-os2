"""Independent longitudinal CP-8 answers and causal substitutions."""

from copy import deepcopy

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_changes import PACK, REGISTERS

from deploy_workflow.changes_check import cp8_issues

DATES = ("2022-12-31", "2023-12-31", "2024-12-31", "2025-03-31")
PATHS = (
    "lite_credit_assessment",
    "earnings_update",
    "full_credit_assessment",
    "full_credit_assessment",
)
ROWS = [
    {"run": f"run-{i}", "as_of": day, "pathway": path, "bottom_line": "The credit view holds."}
    for i, (day, path) in enumerate(zip(DATES, PATHS, strict=True))
]
POINTS = [
    {
        "label": "Net debt",
        "period": "FY2022",
        "unit": "USD millions",
        "value": "127.50",
        "definition": "Net debt.",
    },
    {"label": "Net debt", "period": None, "unit": None, "value": None, "definition": None},
    {
        "label": "Net debt",
        "period": "FY2024",
        "unit": "USD millions",
        "value": "0",
        "definition": "Net debt.",
    },
    {
        "label": "Net debt",
        "period": "Q1 2025",
        "unit": "USD millions",
        "value": "60.00",
        "definition": "Net debt.",
    },
]
HISTORY_PACK = {
    **PACK,
    "schema": "cpos-changes/4",
    "run_history": ROWS,
    "measure_series": [{"key": "net_debt", "label": "Net debt", "points": POINTS}],
}
TRAJECTORY = """### Cross-run trajectory & summary

The earliest assessment found elevated debt. Net debt: 127.50 USD millions (FY2022).
Basis: Cross-run trajectory (2022-12-31, lite_credit_assessment)

The earnings update provided no debt observation. Net debt: Not stated.
Basis: Cross-run trajectory (2023-12-31, earnings_update)

The full assessment recorded a balance. Net debt: 0 USD millions (FY2024).
Basis: Cross-run trajectory (2024-12-31, full_credit_assessment)

The assessment recorded the balance. Net debt rose. Net debt: 60.00 USD millions (Q1 2025).
Basis: Cross-run trajectory (2025-03-31, full_credit_assessment)

"""
HANDOFF = REGISTERS.replace(
    "### What changed: the issuer", TRAJECTORY + "### What changed: the issuer"
)


def test_a_dated_trajectory_with_missing_and_real_zero_passes():
    assert cp8_issues(HANDOFF, HISTORY_PACK) == ()


@pytest.mark.parametrize(
    ("original", "substitution"),
    [
        ("Net debt: Not stated.", "Net debt: 0 USD millions (FY2023)."),
        ("Net debt: Not stated.", "Confidence: High."),
        ("Net debt: 127.50 USD millions", "Net debt: 127.50 CHF millions"),
        ("Net debt: 127.50 USD millions", "Net debt: 60.00 USD millions"),
        ("(FY2022).", "(FY2021)."),
        ("Net debt rose.", "Net debt fell."),
        ("Net debt rose.", "Net debt rose by 60.00 USD millions."),
        (
            "Basis: Cross-run trajectory (2023-12-31, earnings_update)",
            "Basis: Cross-run trajectory (2023-12-31, full_credit_assessment)",
        ),
        (
            (
                "The earnings update provided no debt observation. Net debt: Not stated.\n"
                "Basis: Cross-run trajectory (2023-12-31, earnings_update)"
            ),
            "",
        ),
    ],
)
def test_a_different_period_unit_run_or_value_is_refused(original, substitution):
    assert original in HANDOFF
    assert cp8_issues(HANDOFF.replace(original, substitution, 1), HISTORY_PACK)


def test_duplicate_scope_requires_both_individual_run_references_in_order():
    pack = deepcopy(HISTORY_PACK)
    pack["run_history"][-1]["as_of"] = DATES[2]
    text = HANDOFF.replace(DATES[3], DATES[2])
    assert cp8_issues(text, pack)
    item = "Basis: Cross-run trajectory (2024-12-31, full_credit_assessment)"
    segments = text.split(item)
    valid = f"{segments[0]}{item}, entry 1 of 2{segments[1]}{item}, entry 2 of 2{segments[2]}"
    assert cp8_issues(valid, pack) == ()
    assert cp8_issues(valid.replace(", entry 2 of 2", ", entry 1 of 2"), pack)


@pytest.mark.parametrize("schema", ["cpos-changes/2", "cpos-changes/3"])
def test_legacy_handoffs_still_pass_without_a_trajectory(schema):
    assert cp8_issues(REGISTERS, {**PACK, "schema": schema}) == ()


@given(st.decimals(min_value=-100_000, max_value=100_000, places=2))
def test_signed_decimal_observation_requires_the_exact_recorded_cell(value):
    pack = deepcopy(HISTORY_PACK)
    pack["measure_series"][0]["points"][0]["value"] = str(value)
    exact = HANDOFF.replace("127.50 USD millions", f"{value} USD millions", 1)
    assert cp8_issues(exact, pack) == ()
    assert cp8_issues(exact.replace(f"{value} USD millions", f"{value + 1} USD millions", 1), pack)


@pytest.mark.parametrize(("value", "trend"), [("-1.00", "fell"), ("0.00", "was unchanged")])
def test_adjacent_comparable_periods_support_only_the_observed_direction(value, trend):
    pack = deepcopy(HISTORY_PACK)
    pack["measure_series"][0]["points"][-1]["value"] = value
    text = HANDOFF.replace("60.00 USD millions", f"{value} USD millions").replace(
        "Net debt rose.", f"Net debt {trend}."
    )
    assert cp8_issues(text, pack) == ()
    assert cp8_issues(text.replace(f"Net debt {trend}.", "Net debt rose."), pack)


@pytest.mark.parametrize(
    ("side", "field", "changed"),
    [
        (-2, "period", None),
        (-1, "period", None),
        (-1, "period", "FY2024"),
        (-1, "period", "FY2020"),
        (-1, "period", "FY2025E"),
        (-1, "period", "Q1"),
        (-2, "value", None),
        (-1, "value", None),
        (-1, "unit", "CHF millions"),
        (-1, "definition", "Cash excluded."),
        (-1, "label", "Adjusted net debt"),
    ],
)
def test_incomparable_points_withhold_a_historical_direction(side, field, changed):
    pack = deepcopy(HISTORY_PACK)
    pack["measure_series"][0]["points"][side][field] = changed
    text = HANDOFF.replace("Net debt: 0 USD millions (FY2024).", "").replace(
        "Net debt: 60.00 USD millions (Q1 2025).", ""
    )
    assert cp8_issues(text, pack)
    assert cp8_issues(text.replace("Net debt rose.", ""), pack) == ()


def test_dated_basis_can_have_a_final_stop_and_diagnoses_an_extra_or_uncited_run():
    stopped = HANDOFF.replace("earnings_update)\n", "earnings_update).\n")
    assert cp8_issues(stopped, HISTORY_PACK) == ()
    after = "Basis: Cross-run trajectory (2025-03-31, full_credit_assessment)\n"
    extra = stopped.replace(after, after + "Duplicate text.\n" + after)
    assert "The trajectory contains more runs than the comparison pack." in cp8_issues(
        extra, HISTORY_PACK
    )
    uncited = stopped.replace(after, after + "An extra paragraph.\n")
    assert (
        "The trajectory must cover every run in chronological order with a dated Basis."
        in cp8_issues(uncited, HISTORY_PACK)
    )
    wrong = stopped.replace("2023-12-31, earnings_update).", "2024-12-31, full_credit_assessment)")
    assert (
        "Trajectory paragraph 2 needs Basis: Cross-run trajectory (2023-12-31, earnings_update)."
        in cp8_issues(wrong, HISTORY_PACK)
    )


def test_historical_section_requires_substance_immediately_after_its_heading():
    text = HANDOFF.replace("summary\n\n", "summary\n")
    assert cp8_issues(text, HISTORY_PACK) == ()
    empty = text.replace(
        "The earliest assessment found elevated debt. Net debt: 127.50 USD millions (FY2022).\n", ""
    )
    assert cp8_issues(empty, HISTORY_PACK)


def test_cross_run_basis_in_another_passage_supports_only_its_cited_observation():
    anchor = "## Findings\n"
    claim = "Net debt: 127.50 USD millions (FY2022).\n"
    cite = "Basis: Cross-run trajectory (2022-12-31, lite_credit_assessment)"
    added = f"{anchor}\n### Bottom line\n\n{claim}{cite}\n"
    assert cp8_issues(HANDOFF.replace(anchor, added), HISTORY_PACK) == ()
    wrong = added.replace(cite, "Basis: Cross-run trajectory (2023-12-31, earnings_update)")
    assert cp8_issues(HANDOFF.replace(anchor, wrong), HISTORY_PACK)


def test_trajectory_hidden_in_nonfinding_sections_is_refused():
    hidden = HANDOFF.replace(TRAJECTORY, "") + "\n## Sources\n" + TRAJECTORY
    assert "The cross-run trajectory belongs in Findings." in cp8_issues(hidden, HISTORY_PACK)


def _last_two(first: dict, second: dict, label: str = "Net debt") -> tuple[str, dict]:
    """The handoff and pack with the last two observations replaced (rows 3 and 4)."""
    pack = deepcopy(HISTORY_PACK)
    series = pack["measure_series"][0]
    series["label"] = label
    for point in series["points"]:
        point["label"] = label
    series["points"][2].update(first)
    series["points"][3].update(second)
    old, new = series["points"][2], series["points"][3]
    text = (
        HANDOFF.replace("Net debt", label)
        .replace("0 USD millions (FY2024)", f"{old['value']} USD millions ({old['period']})")
        .replace("60.00 USD millions (Q1 2025)", f"{new['value']} USD millions ({new['period']})")
    )
    return text, pack


def test_a_restatement_of_one_period_supports_no_direction():
    text, pack = _last_two(
        {"value": "100", "period": "FY2024 / 2024-09-30"}, {"value": "60.00", "period": "FY2024"}
    )
    text = text.replace("Net debt rose.", "Net debt fell.")
    assert cp8_issues(text, pack)
    assert cp8_issues(text.replace("Net debt fell.", ""), pack) == ()


@pytest.mark.parametrize(
    "label",
    [
        "Free cash flow",
        "FCF",
        "EBITDA / cash interest",
        "Total debt / EBITDA",
        "Net debt / EBITDA",
        "Total debt / Adjusted EBITDA",
    ],
)
def test_a_flow_derived_series_supports_no_direction_across_period_spans(label):
    text, pack = _last_two(
        {"value": "400", "period": "FY2024"}, {"value": "100", "period": "Q1 2025"}, label
    )
    text = text.replace(f"{label} rose.", f"{label} fell.")
    assert cp8_issues(text, pack)
    assert cp8_issues(text.replace(f"{label} fell.", ""), pack) == ()


def test_a_flow_series_supports_a_direction_across_periods_of_one_span():
    text, pack = _last_two(
        {"value": "400", "period": "Q1 2024"},
        {"value": "100", "period": "Q1 2025"},
        "Free cash flow",
    )
    assert cp8_issues(text.replace("Free cash flow rose.", "Free cash flow fell."), pack) == ()


@pytest.mark.parametrize("label", ["Cash", "Undrawn committed facilities", "Gross debt"])
def test_a_stock_series_supports_a_direction_across_period_spans(label):
    text, pack = _last_two(
        {"value": "0", "period": "FY2024"}, {"value": "60.00", "period": "Q1 2025"}, label
    )
    assert cp8_issues(text, pack) == ()


def test_definitions_differing_only_by_page_locator_keep_the_direction():
    pack = deepcopy(HISTORY_PACK)
    points = pack["measure_series"][0]["points"]
    points[2]["definition"] = "Carrying debt less cash; annual report p120."
    points[3]["definition"] = "Carrying debt less cash; annual report p118."
    assert cp8_issues(HANDOFF, pack) == ()
    points[3]["definition"] = "Principal debt less cash; annual report p118."
    assert cp8_issues(HANDOFF, pack)
    assert cp8_issues(HANDOFF.replace("Net debt rose.", ""), pack) == ()


def test_an_exact_copy_of_a_bold_bottom_line_first_sentence_passes():
    pack = deepcopy(HISTORY_PACK)
    first = "**We view leverage of 4.20x as elevated for the rating.**"
    pack["run_history"][0]["bottom_line"] = f"{first} Refinancing risk is manageable."
    text = HANDOFF.replace("The earliest assessment found elevated debt.", first)
    assert cp8_issues(text, pack) == ()
    assert cp8_issues(text.replace("4.20x", "4.30x"), pack)


def test_the_trajectory_heading_is_counted_with_trailing_space():
    heading = "### Cross-run trajectory & summary\n"
    spaced = HANDOFF.replace(heading, heading.replace("\n", " \n"))
    assert cp8_issues(spaced, HISTORY_PACK) == ()
    hidden = HANDOFF + "\n## Sources\n### Cross-run trajectory & summary \n"
    assert "The cross-run trajectory belongs in Findings." in cp8_issues(hidden, HISTORY_PACK)


@pytest.mark.parametrize("label", ["Free cash flow", "Net debt / EBITDA", "EBITDA / cash interest"])
@pytest.mark.parametrize(
    ("earlier", "later"),
    [
        ("FY2024 / 2024-09-30", "2025-03-31"),  # fiscal year, then an interim date
        ("FY2024", "2025-03-31"),
        ("2024-03-31", "2025-03-31"),  # neither bare date states a length
        ("2024-09-30", "FY2025 / 2025-09-30"),
        ("9M 2024", "3M 2025"),  # one span name, two lengths
        ("Q3 YTD 2024", "Q1 YTD 2025"),
        ("YTD 2024", "YTD 2025"),
    ],
)
def test_a_flow_series_supports_no_direction_where_lengths_are_not_known_to_match(
    label, earlier, later
):
    text, pack = _last_two(
        {"value": "400", "period": earlier}, {"value": "100", "period": later}, label
    )
    text = text.replace(f"{label} rose.", f"{label} fell.")
    assert cp8_issues(text, pack)
    assert cp8_issues(text.replace(f"{label} fell.", ""), pack) == ()


@pytest.mark.parametrize(
    ("earlier", "later"),
    [
        ("FY2024 / 2024-09-30", "FY2025 / 2025-09-30"),
        ("FY2024", "FY2025 / 2025-09-30"),
        ("FY2024 / 2024-09-30", "FY2025"),
        ("H1 2024", "H1 2025"),
    ],
)
def test_a_flow_series_supports_a_direction_between_periods_of_known_equal_length(earlier, later):
    text, pack = _last_two(
        {"value": "400", "period": earlier}, {"value": "100", "period": later}, "Free cash flow"
    )
    assert cp8_issues(text.replace("Free cash flow rose.", "Free cash flow fell."), pack) == ()


def test_a_stock_series_supports_a_direction_from_a_fiscal_year_to_an_interim_date():
    text, pack = _last_two(
        {"value": "0", "period": "FY2024 / 2024-09-30"}, {"value": "60.00", "period": "2025-03-31"}
    )
    assert cp8_issues(text, pack) == ()


@pytest.mark.parametrize(
    ("earlier", "later", "label", "allowed"),
    [
        ("LTM 2024-06-30", "LTM 2024-09-30", "Free cash flow", True),
        ("LTM 2024-06-30", "LTM 2024-09-30", "Net debt / EBITDA", True),
        ("LTM Jun-24", "LTM Sep-24", "Free cash flow", True),
        ("LTM Q2 2024", "LTM 2024-09-30", "Free cash flow", True),
        ("TTM 2024-06-30", "LTM 2024-09-30", "Free cash flow", True),
        ("9M 2024", "9M 2025", "Free cash flow", True),
        ("H1 YTD 2024", "H1 YTD 2025", "Free cash flow", True),
        ("YTD 2024-06-30", "YTD 2025-06-30", "Free cash flow", True),
        ("FY2023 / 2023-12-31", "FY2024 / 2024-09-30", "Free cash flow", False),  # transition
        ("FY2023 / 2023-12-31", "FY2024 / 2024-09-30", "Net debt", True),
        ("2024-09-30", "Q3 2024", "Net debt", False),  # one quarter-end written twice
    ],
)
def test_a_direction_follows_the_length_of_each_period_class(earlier, later, label, allowed):
    text, pack = _last_two(
        {"value": "400", "period": earlier}, {"value": "100", "period": later}, label
    )
    text = text.replace(f"{label} rose.", f"{label} fell.")
    if allowed:
        assert cp8_issues(text, pack) == ()
    else:
        assert cp8_issues(text, pack)
        assert cp8_issues(text.replace(f"{label} fell.", ""), pack) == ()


def _bottom_line(claim, basis="Run comparison"):
    return HANDOFF.replace(
        "## Findings\n", f"## Findings\n\n### Bottom line\n\n{claim}\nBasis: {basis}\n"
    )


@pytest.mark.parametrize(
    "claim",
    [
        "Current net debt is CHF 127.50 billion.",
        "Current net debt is -60.00 USD millions (Q1 2025).",
        "Current net debt is 60.00 CHF millions (Q1 2025).",
        "Current net debt is 60.00 USD billions (Q1 2025).",
        "Current net debt is 60.00 USD millions (FY2024).",
        "Earlier net debt is 60.00 USD millions (Q1 2025).",
        "Current cash is 60.00 USD millions (Q1 2025).",
        "Borrowings stood at 127.50 USD millions (FY2022).",
    ],
)
def test_ordinary_basis_cannot_borrow_historical_or_untyped_measures(claim):
    assert cp8_issues(_bottom_line(claim), HISTORY_PACK)


@pytest.mark.parametrize(
    "claim",
    [
        "Current net debt is 60.00 USD millions (Q1 2025).",
        "Earlier net debt was 0 USD millions (FY2024).",
        "Current cash is 250 US$m (FY2024).",
        "Earlier cash was 300 US$m (FY2023).",
    ],
)
def test_ordinary_basis_authenticates_the_typed_current_and_immediate_cell(claim):
    assert cp8_issues(_bottom_line(claim), HISTORY_PACK) == ()


def test_only_the_dated_paragraph_may_use_its_historical_observation():
    claim = "Net debt: 127.50 USD millions (FY2022)."
    old = _bottom_line(claim, "Cross-run trajectory (2022-12-31, lite_credit_assessment)")
    assert cp8_issues(old, HISTORY_PACK) == ()
    contaminated = old.replace(
        "### Cross-run trajectory", f"{claim}\nBasis: Run comparison\n\n### Cross-run trajectory", 1
    )
    assert cp8_issues(contaminated, HISTORY_PACK)


@pytest.mark.parametrize(
    "replacement",
    [
        "Net debt was zero.",
        "Net debt doubled.",
        "Net debt was nil.",
        "The balance was twice as large.",
        (
            "Net debt: 127.50 USD millions (FY2022). "
            "This figure was a loss in CHF billions for FY2020."
        ),
        "Net debt: 127.50 USD millions (FY2022). It was a negative balance.",
    ],
)
def test_dated_claims_require_supported_direction_sign_currency_and_period(replacement):
    assert cp8_issues(
        HANDOFF.replace("Net debt: 127.50 USD millions (FY2022).", replacement), HISTORY_PACK
    )


def test_generic_credit_implication_and_typed_immediate_difference_are_preserved():
    assert cp8_issues(_bottom_line("Cash fell by 50 US$m."), HISTORY_PACK) == ()
    assert cp8_issues(_bottom_line("Cash rose by 50 US$m."), HISTORY_PACK)
    assert cp8_issues(_bottom_line("Cash fell by 50 CHFm."), HISTORY_PACK)
    implication = HANDOFF.replace(
        "The earliest assessment found elevated debt.", "Creditors depended on refinancing access."
    )
    assert cp8_issues(implication, HISTORY_PACK) == ()


@pytest.mark.parametrize("schema", ["cpos-changes/2", "cpos-changes/3"])
def test_legacy_citations_preserve_the_original_pair_passage(schema):
    legacy = REGISTERS.replace(
        "## Findings",
        "## Findings\n\n### Bottom line\n\nCash fell by 50 US$m.\nBasis: Run comparison",
    )
    assert cp8_issues(legacy, {**PACK, "schema": schema}) == ()


def test_immediate_claims_belong_to_the_run_named_by_their_module_basis():
    earlier_claim = "Earlier cash was 300 US$m (FY2023)."
    cite = "Credit view (CP-2)"
    assert cp8_issues(_bottom_line(earlier_claim, cite), HISTORY_PACK)
    assert cp8_issues(_bottom_line(earlier_claim, cite + ", earlier run"), HISTORY_PACK) == ()
    assert cp8_issues(
        _bottom_line("Current cash is 250 US$m (FY2024).", cite + ", earlier run"), HISTORY_PACK
    )


def test_an_arbitrary_quantity_cannot_borrow_a_pack_amount_and_attach_another_unit():
    assert cp8_issues(_bottom_line("The new asset purchase reached CHF 250 billion."), HISTORY_PACK)
    line = "Current cash is 250 US$m (FY2024). This figure was a loss in CHF billions for FY2020."
    assert cp8_issues(_bottom_line(line), HISTORY_PACK)


def test_a_nonregister_financial_fact_copies_the_cited_immediate_handoff_sentence():
    earlier = "Disposals raised 811.40 GBP millions during the fiscal year."
    current = "Disposals raised 412.70 GBP millions during the fiscal year."
    sources = {
        ("prior", "CP-2"): f"## Findings\n\n{earlier}",
        ("current", "CP-2"): f"## Findings\n\n{current}",
    }
    cite = "Credit view (CP-2)"

    def issues(claim, basis):
        return cp8_issues(
            _bottom_line(claim, basis),
            HISTORY_PACK,
            tuple(sources.values()),
            source_handoffs=sources,
        )

    assert not issues(earlier, cite + ", earlier run")
    assert not issues(current, cite)
    assert issues(earlier, cite)
    assert issues(current, cite + ", earlier run")
    assert issues(current.replace("GBP", "CHF"), cite)
    assert issues(current.replace("412.70", "-412.70"), cite)
    assert issues(current.replace("Disposals", "Share issuance"), cite)
    assert issues(current, "Run comparison")


def test_a_blank_before_basis_keeps_that_paragraph_but_not_a_previous_uncited_one():
    a = "Net debt: 127.50 USD millions (FY2022)."
    b = "Cross-run trajectory (2022-12-31, lite_credit_assessment)"
    assert cp8_issues(_bottom_line(a + "\n", b), HISTORY_PACK) == ()
    assert cp8_issues(_bottom_line(a + "\n\nA different conclusion.", b), HISTORY_PACK)


def test_verbatim_source_copy_cannot_change_an_explicit_temporal_scope():
    claim = "Current cash stood at 300 US$m (FY2023)."
    held = {("prior", "CP-2"): f"## Findings\n\n{claim}"}
    assert cp8_issues(
        _bottom_line(claim, "Credit view (CP-2), earlier run"),
        HISTORY_PACK,
        tuple(held.values()),
        source_handoffs=held,
    )


def test_register_effect_cannot_substitute_a_direction_unit_or_borrow_an_older_value():
    forged = HANDOFF.replace("cash fell by 50 US$m", "cash fell by 50 CHF millions")
    assert cp8_issues(forged, HISTORY_PACK)
    wrong_scope = HANDOFF.replace("cash fell by 50 US$m", "Current net debt is CHF 127.50 billion")
    assert cp8_issues(wrong_scope, HISTORY_PACK)


def test_two_dated_runs_cannot_jointly_authorize_an_ambiguous_historical_figure():
    cite = (
        "Cross-run trajectory (2022-12-31, lite_credit_assessment); "
        "Cross-run trajectory (2024-12-31, full_credit_assessment)"
    )
    assert cp8_issues(_bottom_line("Net debt: 127.50 USD millions (FY2022).", cite), HISTORY_PACK)


QUALITATIVE = [
    "**We view the credit as unchanged since the last review.**",
    "The outlook remains negative.",
    "Free cash flow stayed positive.",
    "The issuer returned to profit.",
    "Covenant headroom remained steady.",
    "We view refinancing risk as lower.",
    "Current trading is weaker and covenant headroom is lower.",
    "On balance the outlook remains negative.",
]


@pytest.mark.parametrize("claim", QUALITATIVE)
def test_a_figure_free_qualitative_sentence_is_no_numeric_claim(claim):
    assert cp8_issues(_bottom_line(claim), HISTORY_PACK) == ()


@pytest.mark.parametrize("claim", [*QUALITATIVE, "The credit view was unchanged."])
def test_a_dated_paragraph_may_hold_a_figure_free_qualitative_sentence(claim):
    text = HANDOFF.replace("The earliest assessment found elevated debt.", claim)
    assert cp8_issues(text, HISTORY_PACK) == ()


@pytest.mark.parametrize(
    "claim",
    [
        "Cash was unchanged.",
        "Cash remained positive.",
        "The current run was unchanged.",
        "The earlier run's cash was higher.",
        "It was a negative balance.",
        "The balance was twice as large.",
        "Borrowings were flat at 12 USD millions.",
    ],
)
def test_a_qualitative_word_with_a_measure_run_or_figure_is_still_a_claim(claim):
    assert cp8_issues(_bottom_line(claim), HISTORY_PACK)


def _key_findings(prose, basis="Run comparison"):
    block = f"### Key findings\n\n{prose}\nBasis: {basis}\n\n"
    return HANDOFF.replace("### Cross-run trajectory", block + "### Cross-run trajectory")


@pytest.mark.parametrize(
    "prose",
    [
        "- **Leverage fell by 0.60x as EBITDA grew.** We view the credit as stronger.",
        "- Current Total debt / EBITDA: 3.60x (FY2024).",
        "**Leverage eased on higher EBITDA.** Current Total debt / EBITDA: 3.60x (FY2024).",
        "**Current Total debt / EBITDA: 3.60x (FY2024).**",
        "Leverage fell by 0.60x as EBITDA grew.",
        "- Cash fell by 50 US$m.\n- Leverage fell by 0.60x, as EBITDA grew.",
    ],
)
def test_ordinary_key_findings_forms_pass(prose):
    assert cp8_issues(_key_findings(prose), HISTORY_PACK) == ()


def test_a_register_effect_may_give_a_reason_after_a_pack_difference():
    text = HANDOFF.replace(
        "| New period | Leverage fell by 0.60x. |",
        "| New period | Leverage fell by 0.60x as EBITDA grew. |",
    )
    assert text != HANDOFF
    assert cp8_issues(text, HISTORY_PACK) == ()


@pytest.mark.parametrize(
    "sentence",
    [
        "Leverage fell by 0.70x as EBITDA grew.",
        "Leverage rose by 0.60x as EBITDA grew.",
        "Net debt rose by 60.00 USD millions as borrowing grew.",
        "Leverage fell by 0.60x to 3.10x.",
        "Leverage fell by 0.60x as EBITDA grew by 25%.",
        "Leverage fell by 0.60x as EBITDA doubled.",
        "Leverage fell by 0.60x as cash rose.",
        "Leverage fell by 0.60x as it had in the earlier run when it rose.",
        "Current Total debt / EBITDA: 3.10x (FY2024).",
    ],
)
@pytest.mark.parametrize("form", ["{}", "- {}", "- **{}**"])
def test_a_continuation_or_marker_does_not_carry_an_unrecorded_claim(sentence, form):
    assert cp8_issues(_key_findings(form.format(sentence)), HISTORY_PACK)


@pytest.mark.parametrize(
    "effect",
    [
        "Leverage fell by 0.70x as EBITDA grew.",
        "Leverage fell by 0.60x as EBITDA reached 812.",
        "Leverage fell by 0.60x as cash rose.",
    ],
)
def test_a_register_effect_checks_every_figure_after_the_difference(effect):
    text = HANDOFF.replace("| Leverage fell by 0.60x. |", f"| {effect} |")
    assert text != HANDOFF
    assert cp8_issues(text, HISTORY_PACK)


def test_a_difference_with_a_reason_is_not_an_earlier_run_observation():
    claim = "Leverage fell by 0.60x as EBITDA grew."
    assert cp8_issues(_bottom_line(claim, "Credit view (CP-2), earlier run"), HISTORY_PACK)


def test_a_paragraph_citing_both_runs_must_scope_a_copied_figure():
    earlier = "Net debt / EBITDA is 5.17x."
    current = "Net debt / EBITDA is 4.88x."
    scoped = "Earlier issuance raised 811.40 GBP millions."
    sources = {
        ("prior", "CP-2"): f"## Findings\n\n{earlier}\n\n{scoped}\n",
        ("current", "CP-2"): f"## Findings\n\n{current}\n",
    }
    both = "Credit view (CP-2); Credit view (CP-2), earlier run"

    def issues(claim, basis):
        return cp8_issues(
            _bottom_line(claim, basis),
            HISTORY_PACK,
            tuple(sources.values()),
            source_handoffs=sources,
        )

    assert issues(f"{earlier} {current}", both)
    assert issues(earlier, both)
    assert not issues(scoped, both)
    assert not issues(earlier, "Credit view (CP-2), earlier run")
    assert not issues(current, "Credit view (CP-2)")


def _held_issues(claim, basis, sources, base=HANDOFF):
    block = f"### Key findings\n\n{claim}\nBasis: {basis}\n\n"
    text = base.replace("### Cross-run trajectory", block + "### Cross-run trajectory", 1)
    return cp8_issues(text, HISTORY_PACK, tuple(sources.values()), source_handoffs=sources)


@pytest.mark.parametrize(
    ("claim", "withheld"),
    [
        ("Cash fell by 50 US$m over the year.", True),
        ("Leverage fell by 0.90x over the year.", False),
    ],
)
def test_a_copied_sentence_stays_under_the_passage_checks(claim, withheld):
    base = HANDOFF
    if withheld:
        base = HANDOFF.replace(
            "| Same definition: cash fell by 50 US$m. |",
            "| Not comparable: the definition changed. |",
        )
        assert base != HANDOFF
    sources = {("current", "CP-2"): f"## Findings\n\n{claim}\n"}
    assert _held_issues(claim, "Credit view (CP-2)", sources, base)


@pytest.mark.parametrize(
    "claim",
    [
        "Current leverage rose.",
        "Earlier leverage was lower.",
        "Earlier leverage fell.",
        "Leverage was unchanged.",
        "Current Total debt/EBITDA rose.",
        "Leverage has materially risen.",
        "We view leverage as lower.",
        "Leverage eased on lower cash.",
        "Coverage rose.",
        "- **Cash rose.**",
    ],
)
def test_a_figure_free_direction_beside_a_pack_measure_must_match(claim):
    assert cp8_issues(_key_findings(claim), HISTORY_PACK)


@pytest.mark.parametrize(
    "claim",
    [
        "Total debt / EBITDA fell.",
        "Total debt/EBITDA fell.",
        "Current leverage fell.",
        "Cash fell.",
        "- **Cash fell.**",
        "Leverage eased on higher EBITDA.",
    ],
)
def test_a_figure_free_direction_matching_a_printable_difference_passes(claim):
    assert cp8_issues(_key_findings(claim), HISTORY_PACK) == ()


def test_a_withheld_difference_supports_no_figure_free_direction():
    text = _key_findings("Cash fell.").replace(
        "| Same definition: cash fell by 50 US$m. |", "| Not comparable: the definition changed. |"
    )
    assert cp8_issues(text, HISTORY_PACK)


def test_a_dated_paragraph_refuses_an_unobserved_measure_direction():
    old = "The earliest assessment found elevated debt."
    assert cp8_issues(HANDOFF.replace(old, old + " Leverage rose."), HISTORY_PACK)


@pytest.mark.parametrize(
    "claim", ["Net debt remained the main concern.", "Leverage drove the view."]
)
def test_a_dated_paragraph_may_name_a_series_without_claiming_about_it(claim):
    text = HANDOFF.replace("The earliest assessment found elevated debt.", claim)
    assert cp8_issues(text, HISTORY_PACK) == ()


@pytest.mark.parametrize(
    "claim", ["Net debt: elevated.", "Net debt stayed flat.", "Confidence was High."]
)
def test_a_dated_series_label_form_or_movement_is_still_a_claim(claim):
    text = HANDOFF.replace("The earliest assessment found elevated debt.", claim)
    assert cp8_issues(text, HISTORY_PACK)


PAIR = {
    ("prior", "CP-2"): "## Findings\n\nDisposals raised 811.40 GBP millions.\n",
    ("current", "CP-2"): "## Findings\n\nDisposals raised 412.70 GBP millions.\n",
}
BOTH_RUNS = "Credit view (CP-2); Credit view (CP-2), earlier run"


@pytest.mark.parametrize(
    ("claim", "basis"),
    [
        ("Disposals raised 412.70 GBP millions.", "Credit view (CP-2); Run comparison"),
        ("Current disposals raised 412.70 GBP millions.", BOTH_RUNS),
        ("Earlier disposals raised 811.40 GBP millions.", BOTH_RUNS),
    ],
)
def test_a_copy_bound_to_its_run_passes(claim, basis):
    assert _held_issues(claim, basis, PAIR) == ()


@pytest.mark.parametrize(
    ("claim", "basis", "side"),
    [
        ("Current disposals raised 811.40 GBP millions.", BOTH_RUNS, "current"),
        ("Earlier disposals raised 412.70 GBP millions.", BOTH_RUNS, "earlier"),
        ("Disposals raised 412.70 GBP millions.", BOTH_RUNS, "current"),
        ("Disposals raised 811.40 GBP millions.", BOTH_RUNS, "earlier"),
        ("Current disposals raised 412.70 GBP millions.", "Run comparison", "current"),
    ],
)
def test_a_copy_not_bound_to_its_run_is_refused_naming_the_side(claim, basis, side):
    assert any(f"{side} run" in issue for issue in _held_issues(claim, basis, PAIR))


@pytest.mark.parametrize(
    ("source", "claim"),
    [
        ("**Net debt / EBITDA is 4.88x.**", "Net debt / EBITDA is 4.88x."),
        ("Net debt / EBITDA is 4.88x.", "**Net debt / EBITDA is 4.88x.**"),
    ],
)
def test_bold_marks_do_not_break_a_copy(source, claim):
    sources = {("current", "CP-2"): f"## Findings\n\n{source}\n"}
    assert _held_issues(claim, "Credit view (CP-2)", sources) == ()
