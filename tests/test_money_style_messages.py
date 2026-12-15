"""LR-2 B: the refusal messages speak the money style, and a figure held only in brackets or a
note is told why it does not count and how to write a figure that does (owner, D1112)."""

from decimal import Decimal

import pytest

from deploy_workflow.owners import cpos_launch_prompts
from deploy_workflow.prose_checks import (
    FIGURE_ADVICE,
    _ccy_agree,
    _exact_match,
    _example_amount,
    _fidelity_problem,
    _figures,
    _held_figures,
    _rounding_match,
    _stated,
    figure_issues,
    prose_issues,
)

PREFIX = "# Handoff\n\n## Findings\n\n### Bottom line\n\nCredit is mixed.\n\n### Key findings\n\n"


def handoff(passage: str, *cells: str) -> str:
    rows = "\n".join(f"| R{i} | {cell} |" for i, cell in enumerate(cells))
    return f"{PREFIX}{passage}\n\n## Calculations\n\n| ID | Value |\n| --- | --- |\n{rows}\n"


# The GoodRx CP-1D case: the passage says 27.08%, the Calculations cell says `ratio (27.08%)`
# and another table cell says `58.994 US$m (27.08% of Adjusted EBITDA)`.
PASSAGE = "Interest takes 27.08% of the cash flow."
BRACKET_CELL = "ratio (27.08%)"
NOTE_CELL = "58.994 US$m (27.08% of Adjusted EBITDA)"
BRACKET_WHY = "only in brackets, as (27.08%), and alone in brackets a figure reads as a minus"
BOTH_WHY = "only in brackets, as (27.08%), and in a note beside a different table value"
NOTE_WHY = "only in a note beside a different table value, and a note states no value"
PASSING_FORM = "table cell of its own, without brackets, for example `27.08%`"


@pytest.mark.parametrize(
    ("cells", "reasons", "absent"),
    [
        ((BRACKET_CELL,), (BRACKET_WHY,), (NOTE_WHY,)),
        ((NOTE_CELL,), (NOTE_WHY,), ("brackets, as",)),
        ((BRACKET_CELL, NOTE_CELL), (BOTH_WHY,), ("only in a note",)),
    ],
    ids=["bracket-only", "note-only", "both"],
)
def test_a_figure_held_only_in_brackets_or_a_note_is_told_why_and_how(
    cells: tuple[str, ...], reasons: tuple[str, ...], absent: tuple[str, ...]
) -> None:
    (issue,) = figure_issues(handoff(PASSAGE, *cells))
    assert "Other figures using those digits include" not in issue
    for reason in reasons:
        assert reason in issue
    for reason in absent:
        assert reason not in issue
    assert PASSING_FORM in issue
    # Apply the form the message gives: a table cell of its own, without brackets.
    assert figure_issues(handoff(PASSAGE, *cells, "27.08%")) == ()


def test_digits_held_with_another_unit_keep_the_general_message() -> None:
    (issue,) = figure_issues(handoff(PASSAGE, "27.08x", BRACKET_CELL))
    assert "Other figures using those digits include" in issue
    assert "only in brackets" not in issue


def test_a_negative_passage_figure_is_not_given_the_positive_form() -> None:
    (issue,) = figure_issues(handoff("Free cash flow was -27.08%.", NOTE_CELL))
    assert "for example `27.08%`" not in issue


MONEY_EXAMPLES = [
    # (passage figure, held cell, expected suggestion)
    ("USD (486) million", "USD 486 million", "$486mm"),
    ("EUR (486) million", "EUR 486 million", "€486mm"),
    ("GBP (486) million", "GBP 486 million", "£486mm"),
    ("CHF (486) million", "CHF 486 million", "CHF 486mm"),
    ("USD (1,534) million", "USD 1,534 million", "$1.53bn"),
    ("EUR (1,534) million", "EUR 1,534 million", "€1.53bn"),
    ("USD (3.2) billion", "USD 3.2 billion", "$3.2bn"),
    ("USD (486.2) million", "USD 486.2 million", "$486.2mm"),
    ("USD (1,534.6) million", "USD 1,534.6 million", "$1.53bn"),
    ("USD (486)", "USD 486", "$486"),
    ("(58.8%)", "58.8%", "58.8%"),
    ("(3.1x)", "3.1x", "3.1x"),
]


@pytest.mark.parametrize(("written", "cell", "suggested"), MONEY_EXAMPLES)
def test_the_suggestion_is_in_the_money_style_and_passes_the_checks(
    written: str, cell: str, suggested: str
) -> None:
    passage = f"Revenue of {written} grew."
    (issue,) = figure_issues(handoff(passage, cell))
    assert f"for example `{suggested}`" in issue
    fixed = handoff(f"Revenue of {suggested} grew.", cell)
    assert figure_issues(fixed) == ()
    assert [i for i in prose_issues(fixed) if "line 11" in i] == []


def test_a_suggestion_in_billions_is_made_only_when_it_is_held() -> None:
    # 1,534.6 million: 1.53bn is a rounding of it, so it is offered. With no currency known
    # nothing in the money style can be written, so the figure is shown as written.
    (figure,) = _figures("(USD 1,534.6 million)", passage=True)
    held = _held_figures([_stated("| R | USD 1,534.6 million |")])
    assert _example_amount(figure, held) == "$1.53bn"
    (figure,) = _figures("(1,534 million)", passage=True)
    held = _held_figures([_stated("| R | 1,534 million |")])
    assert _example_amount(figure, held) == "1,534 million"  # no currency known: as written


def test_a_non_zero_amount_is_never_suggested_as_zero() -> None:
    (figure,) = _figures("(USD 0.4 million)", passage=True)
    held = _held_figures([_stated("| R | USD 0.4 million |")])
    assert Decimal(_example_amount(figure, held).strip("$mbn")) != 0


def test_the_advice_texts_use_the_money_style() -> None:
    for advice in FIGURE_ADVICE.values():
        assert "USD 1,250 million" not in advice and "GBP 1,250 million" not in advice
    assert "`€250mm`" in FIGURE_ADVICE["scale"]
    assert "`€1.25bn`" in FIGURE_ADVICE["unit"]


@pytest.mark.parametrize(
    ("example", "cell"),
    [
        ("$3.2bn", "3,200 USD millions"),
        ("$3.2bn", "3,200 US$m"),
        ("€250mm", "250 EUR millions"),
        ("€250mm", "250 EURm"),
        ("£250mm", "250 GBPm"),
        ("CHF 250mm", "250 CHF millions"),
        ("-$12.3mm", "-12.3 USD millions"),
        ("-$12.3mm", "-12.3 US$m"),
    ],
)
def test_the_voice_rule_money_examples_pass_the_checks_in_every_table_unit(
    example: str, cell: str
) -> None:
    text = handoff(f"Item stands at {example}, which matters.", cell)
    assert figure_issues(text) == ()
    assert not any("Prose check 8" in i for i in prose_issues(text))


def test_only_cp8_carries_the_money_style_exception(tmp_path) -> None:
    from tests.test_cpos_launch import METHODS, all_instructions

    sentence = "This module never rounds and never uses `bn`"
    assert sentence in " ".join(cpos_launch_prompts.CP8_BLOCK.split())
    carrying = [
        name
        for name, value in vars(cpos_launch_prompts).items()
        if name.isupper() and isinstance(value, str) and sentence in value
    ]
    assert carrying == ["CP8_BLOCK"]
    _, texts = all_instructions(tmp_path, modules=tuple(m for m in METHODS if m != "CP-8"))
    assert [m for m, text in texts.items() if sentence in text] == []


# `_fidelity_problem` also serves leads and the Limitations check: whether it returns None must
# not change. Exhaustive small grid against the frozen rule, None iff `_exact_match` or (with
# rounding allowed) `_rounding_match`.
GRID_PASSAGE = [
    "USD 486 million", "(USD 486 million)", "-USD 486 million", "EUR 486mm", "(486)", "486mm",
    "USD 1,534 million", "$1.53bn", "(58.8%)", "58.8%", "58.9%", "3.1x", "(3.1x)", "18 months",
    "USD 3.2 billion", "$3.2bn", "-12.3", "USD 0.4 million", "\u20ac250mm", "3.8 years", "50 bp",
    "-27.08%", "(USD 100,000,000,000,000,000,000,000,000,000 million)",
]  # fmt: skip
GRID_HELD = [
    "USD 486 million", "-USD 486 million", "(USD 486 million)", "EUR 486.2 million", "486 million",
    "USD 1,534 million", "USD 1,534.6 million", "USD 3,200 million", "58.8%", "(58.8%)", "3.1x",
    "18 months", "-12.3 USD millions", "USD 0.4 million", "486 thousand", "", "(\u20ac250mm)",
    "3.8 years", "50 bp", "USD 50", "(27.08%)", "-27.08%",
    "USD 100,000,000,000,000,000,000,000,000,000 million",
]  # fmt: skip


@pytest.mark.parametrize("rounding", [False, True])
def test_whether_a_figure_is_held_does_not_change_with_the_new_wording(rounding: bool) -> None:
    checked = 0
    for passage in GRID_PASSAGE:
        for figure in dict.fromkeys(_figures(passage, passage=True)):
            for held_text in GRID_HELD:
                held = _held_figures([_stated(f"| R | {cell} |") for cell in (held_text,) if cell])
                # Main's rule (owner 2026-12-14), applied to the frozen oracle only: a held
                # figure of another known currency holds nothing; a figure with no currency
                # agrees with every held figure. The implementation gets the unfiltered list.
                usable = [h for h in held if _ccy_agree(figure.ccy, h.ccy)]
                same = [h for h in usable if h.number == figure.number]
                frozen = _exact_match(figure, same) or (
                    rounding and _rounding_match(figure, usable)
                )
                problem = _fidelity_problem(figure, held, allow_rounding=rounding)
                assert (problem is None) == frozen, (passage, held_text, rounding, problem)
                checked += 1
    assert checked > 200


def test_a_true_negative_in_brackets_is_told_the_minus_form_and_it_passes() -> None:
    (issue,) = figure_issues(handoff("Free cash flow was USD 40 million.", "(40) USD million"))
    assert "if it is negative, write the passage figure with a minus sign, `-$40mm`" in issue
    assert "If it is positive, hold it in a table cell of its own, without brackets" in issue
    # The minus form, with no table edit, passes.
    assert figure_issues(handoff("Free cash flow was -$40mm.", "(40) USD million")) == ()


def test_the_money_example_in_the_message_passes_as_a_table_cell() -> None:
    (issue,) = figure_issues(handoff("Revenue was USD 486 million.", "(486) USD million"))
    assert "for example `$486mm`" in issue
    assert (
        figure_issues(handoff("Revenue was USD 486 million.", "(486) USD million", "$486mm")) == ()
    )


def test_a_note_only_figure_keeps_the_single_form() -> None:
    (issue,) = figure_issues(
        handoff("Revenue was USD 486 million.", "12.5 US$m (USD 486 million of it)")
    )
    assert "if it is negative" not in issue and "for example `$486mm`" in issue


@pytest.mark.parametrize(
    ("passage", "cell", "offered"),
    [
        ("Revenue was \u20ac250mm.", "ratio (\u20ac250mm)", "\u20ac250mm"),
        ("Revenue was $3.2bn.", "58.9 US$m ($3.2bn of it)", "$3.2bn"),
        ("Revenue was CHF 250mm.", "ratio (CHF 250mm)", "CHF 250mm"),
        ("Tenor was 3.8 years.", "12.5 US$m (3.8 years of tenor)", "3.8 years"),
        ("Free cash flow was -$40mm.", "12.5 US$m (-$40mm of it)", "-$40mm"),
    ],
)
def test_the_offered_form_keeps_the_currency_and_the_duration_word(
    passage: str, cell: str, offered: str
) -> None:
    (issue,) = figure_issues(handoff(passage, cell))
    assert f"for example `{offered}`" in issue


def test_a_minus_signed_figure_held_only_in_a_note_is_told_so() -> None:
    (issue,) = figure_issues(handoff("Cover was -27.08%.", "58.994 US$m (-27.08% of EBITDA)"))
    assert "only in a note beside a different table value" in issue
    assert "does not appear" not in issue


def test_an_example_is_never_one_the_same_call_refuses() -> None:
    (figure,) = _figures("(USD 1,534 million)", passage=True)
    held = _held_figures([_stated("| R | USD 1,534 million |")])
    assert _example_amount(figure, held, allow_rounding=False) == "$1,534mm"
    assert _example_amount(figure, held) == "$1.53bn"
    problem = _fidelity_problem(figure, held)
    assert problem is not None and "for example `$1,534mm`" in problem


def test_the_billions_reading_falls_back_to_millions_when_it_is_not_held() -> None:
    (figure,) = _figures("(USD 1,535 million)", passage=True)
    held = _held_figures([_stated("| R | USD 1,534.6 million |")])
    assert _example_amount(figure, held) == "$1,535mm"
    assert figure_issues(handoff("Revenue was $1,535mm.", "USD 1,534.6 million")) == ()


def test_a_unit_that_is_not_a_scale_is_never_written_as_millions() -> None:
    (figure,) = _figures("(USD 50 bp)", passage=True)
    held = _held_figures([_stated("| R | 50 bp |"), _stated("| R | USD 50 |")])
    assert "mm" not in _example_amount(figure, held)
    (figure,) = _figures("(50 bp)", passage=True)
    assert "mm" not in _example_amount(figure, held)


def test_a_thirty_digit_figure_is_refused_not_raised() -> None:
    big = "100,000,000,000,000,000,000,000,000,000"
    issues = figure_issues(handoff(f"Revenue was (USD {big} million).", f"USD {big} million"))
    assert len(issues) == 1 and "alone in brackets" in issues[0]
    assert "bn" in issues[0] or "mm" in issues[0]


CP8_PACK = {
    "measures": [
        {
            "key": "net_debt",
            "label": "Net debt",
            "comparable": "yes",
            "same_period": False,
            "prior": {"value": "5951", "unit": "US$m", "period": "FY2024", "definition": "x"},
            "current": {"value": "6261", "unit": "US$m", "period": "FY2024", "definition": "x"},
            "difference": "310",
            "module": "CP-1",
        }
    ],
    "measure_series": [],
}


def test_cp8_is_offered_digits_it_can_use_and_every_other_module_the_billions() -> None:
    from deploy_workflow.changes_check import _passage_issues

    text = handoff("Net debt (USD 6,261 million) rose.", "6261 US$m")
    (other,) = figure_issues(text)
    assert "for example `$6.26bn`" in other
    (issue,) = figure_issues(text, exact=True)
    assert "for example `$6,261mm`" in issue
    offered = "Net debt $6,261mm rose."
    # The offered text passes the fidelity check, prose check 8 and CP-8's own passage check.
    fixed = handoff(offered, "6261 US$m")
    assert figure_issues(fixed, exact=True) == ()
    assert not any("check 8" in i.lower() for i in prose_issues(fixed))
    assert _passage_issues([offered], CP8_PACK) == []
    assert _passage_issues(["Net debt $6.26bn rose."], CP8_PACK) != []
    # A rounded passage figure is offered with the held figure's own digits, not its own.
    (rounded,) = figure_issues(
        handoff("Net debt (USD 6,261 million) rose.", "6261.4 US$m"), exact=True
    )
    assert "for example `$6,261.4mm`" in rounded


def test_exact_changes_what_is_offered_and_never_what_is_refused() -> None:
    for passage, cells in (
        ("Net debt (USD 6,261 million) rose.", ("6261 US$m",)),
        ("Cover was 27.08%.", (BRACKET_CELL, NOTE_CELL)),
        ("Revenue was USD 486 million.", ("(486) USD million",)),
        ("Revenue was USD 9 million.", ("12 US$m",)),
    ):
        text = handoff(passage, *cells)
        loose, exact = figure_issues(text), figure_issues(text, exact=True)
        assert len(loose) == len(exact)
        assert [i.split(":")[0] for i in loose] == [i.split(":")[0] for i in exact]


def test_a_figure_held_in_another_currency_is_not_claimed_as_held() -> None:
    (issue,) = figure_issues(handoff("Revenue was $486mm.", "(EUR 486 million)"))
    assert "holds it" not in issue
    assert "Other figures using those digits include" in issue


@pytest.mark.parametrize(
    ("passage", "cell"),
    [
        ("Leverage was (6.56x).", "6.56x"),
        ("Revenue was (USD 486 million).", "USD 486 million"),
        ("Cover was 6.56x.", "(6.56x)"),
        ("Cover was -6.56x.", "12.5 US$m (-6.56x of it)"),
        ("Tenor was 3.8 years.", "(3.8 years)"),
    ],
)
@pytest.mark.parametrize("exact", [False, True])
def test_no_offered_example_carries_a_stray_bracket(passage: str, cell: str, exact: bool) -> None:
    import re

    for issue in figure_issues(handoff(passage, cell), exact=exact):
        for example in re.findall(r"for example `([^`]*)`", issue):
            assert "(" not in example and ")" not in example, issue


def test_the_cp8_sentence_form_passes_every_check_against_a_pack_row() -> None:
    from deploy_workflow.changes_check import _passage_issues

    # The form CP8_BLOCK and cp8.md teach, against a pack row `6261 US$m`.
    sentence = "Cash stands at $6,261mm."
    fixed = handoff(sentence, "6261 US$m")
    assert figure_issues(fixed, exact=True) == ()
    assert not any("Prose check 8" in i for i in prose_issues(fixed))
    assert _passage_issues([sentence], CP8_PACK) == []


def test_the_cp4c_fulcrum_example_sentence_passes_the_figure_check() -> None:
    from pathlib import Path

    skill = Path(
        "docs/reuse/selected-methods/skills/cp-4c-restructuring-fulcrum/SKILL.md"
    ).read_text(encoding="utf-8")
    example = (
        "at the low case, \u20ac200mm, the term loan is the fulcrum at 50%; at base, "
        "\u20ac400mm, the senior unsecured notes at 25%; at high, \u20ac700mm, every class"
    )
    assert example in skill
    cells = ("200 EUR millions", "400 EUR millions", "700 EUR millions", "50%", "25%")
    text = handoff(f"The fulcrum moves: {example} is whole.", *cells)
    assert figure_issues(text) == ()


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize(
    ("passage", "held"),
    [
        ("Revenue was USD 1,534 million.", "(1,534) USD million"),
        ("Revenue was USD 486 million.", "(486) USD million"),
        ("Revenue was USD 3,200 million.", "(3,200) USD million"),
        ("Revenue was USD 1,534 million.", "12.5 US$m (USD 1,534 million of it)"),
        ("Revenue was EUR 250 million.", "(EUR 250 million)"),
        ("Revenue was USD 10,000 million.", "(10,000) USD million"),
    ],
)
def test_the_cell_a_held_only_message_offers_clears_the_issue(
    passage: str, held: str, exact: bool
) -> None:
    import re

    (issue,) = figure_issues(handoff(passage, held), exact=exact)
    (cell,) = re.findall(r"table cell of its own, without brackets, for example `([^`]*)`", issue)
    assert figure_issues(handoff(passage, held, cell), exact=exact) == ()


@pytest.mark.parametrize("passage", ["Revenue was $1,534mm.", "Free cash flow was -$1,534mm."])
@pytest.mark.parametrize(
    "cell",
    [
        "100 USDm (EUR 1,534 million)",
        "100 USDm (EUR -1,534 million)",
        "100 USDm, EUR 1,534 million",
    ],
)
def test_cross_currency_note_does_not_back_usd_passage(passage: str, cell: str) -> None:
    (issue,) = figure_issues(handoff(passage, cell))
    assert "only in a note" not in issue
    assert "it holds that amount in EUR" in issue or "does not match" in issue


def test_bn_rounded_prose_matches_held_only_in_brackets_or_note_when_not_exact() -> None:
    (bracket_issue,) = figure_issues(handoff("Revenue was $1.53bn.", "(1,534) USD million"))
    assert "only in brackets, as (1,534) USD million" in bracket_issue
    (note_issue,) = figure_issues(
        handoff("Revenue was $1.53bn.", "100 USDm (USD 1,534 million of it)")
    )
    assert "only in a note beside a different table value" in note_issue
    exact_issue = figure_issues(handoff("Revenue was $1.53bn.", "(1,534) USD million"), exact=True)
    assert len(exact_issue) == 1


def test_cp8_exact_examples_prefers_millions_over_bn_match() -> None:
    text = handoff("Net debt (USD 6,261 million) rose.", "$6.261bn", "6,261 US$m")
    (issue,) = figure_issues(text, exact=True)
    assert "for example `$6,261mm`" in issue
    assert "bn`" not in issue


@pytest.mark.parametrize(
    ("passage", "cells", "expected"),
    [
        ("Net debt (USD 6,260 million) rose.", ("$6.26bn", "6,260 US$m"), "$6,260mm"),
        ("Net debt (USD 6,261 million) rose.", ("$6.26bn", "6,261 US$m"), "$6,261mm"),
        ("Net debt (USD 1,000 million) rose.", ("$1bn", "1,000 US$m"), "$1,000mm"),
        ("Net debt USD 6,260 million rose.", ("($6.26bn)", "(6,260) US$m"), "$6,260mm"),
        (
            "Net debt USD 6,260 million rose.",
            ("100 US$m ($6.26bn of it)", "200 US$m (6,260 US$m of it)"),
            "$6,260mm",
        ),
    ],
)
def test_cp8_exact_examples_never_offer_bn_even_when_bn_is_held(
    passage: str, cells: tuple[str, ...], expected: str
) -> None:
    (issue,) = figure_issues(handoff(passage, *cells), exact=True)
    assert f"for example `{expected}`" in issue
    assert "bn`" not in issue


@pytest.mark.parametrize(
    ("cell", "want_ccys"),
    [
        ("100 USDm (EUR 1,534 million)", ["USD", "EUR"]),
        ("100 USDm (EUR -1,534 million)", ["USD", "EUR"]),
        ("100 USDm, EUR 1,534 million", ["USD", "EUR"]),
        ("100 USDm (USD 1,534 million)", ["USD", "USD"]),
        ("100 USDm (Can$1,534 million)", ["USD", None]),
        ("100 USDm (EUR / USD 1,534 million)", ["USD", None]),
        ("100 USDm (non-EUR 1,534 million)", ["USD", None]),
    ],
)
def test_second_figure_after_unit_suffix_keeps_own_ccy_and_preserves_ambiguous_forms(
    cell: str, want_ccys: list[str | None]
) -> None:
    assert [f.ccy for f in _figures(cell)] == want_ccys


@pytest.mark.parametrize(("text", "want"), [("100 jpy million", "JPY"), ("100 cny million", "CNY")])
def test_lowercase_jpy_and_cny_with_scale_match_ccy_consistently(text: str, want: str) -> None:
    (fig,) = _figures(text)
    assert fig.currency == want
    assert fig.ccy == want


def test_yen_symbol_bracket_suggestion_uses_no_space_after_sign() -> None:
    (issue,) = figure_issues(handoff("Debt was (¥1,534mm).", "¥1,534mm"))
    assert "for example `¥1.53bn`" in issue
    (cp8_issue,) = figure_issues(handoff("Debt was (¥1,534mm).", "JPY 1,534 million"), exact=True)
    assert "for example `¥1,534mm`" in cp8_issue
