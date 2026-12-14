"""S10 brackets: a positive figure alone in brackets is refused with a message that helps."""

import re

import pytest

from deploy_workflow.prose_checks import figure_issues

MINUS_NOTE = "alone in brackets, it is read as a minus."


def check(passage: str, *cells: str) -> tuple[str, ...]:
    rows = "\n".join(f"| R{i} | {cell} |" for i, cell in enumerate(cells))
    detail = f"| ID | Value |\n| --- | --- |\n{rows}" if cells else "Nothing is held."
    text = (
        "# Handoff\n\n## Findings\n\n### Bottom line\n\nCredit is mixed.\n\n"
        f"### Key findings\n\n{passage}\n\n## Calculations\n\n{detail}\n"
    )
    return figure_issues(text)


def one(passage: str, *cells: str) -> str:
    (issue,) = check(passage, *cells)
    return issue


def test_a_positive_amount_alone_in_brackets_is_told_why() -> None:
    issue = one("Revenue from the top programme (USD 486 million) grew.", "USD 486 million")
    assert '"(USD 486 million)" does not match the handoff: ' + MINUS_NOTE in issue
    assert "for example `$486mm`" in issue


def test_words_inside_the_brackets_are_accepted() -> None:
    passage = "Revenue from the top programme (of USD 486 million) grew."
    assert check(passage, "USD 486 million") == ()


def test_a_ratio_alone_in_brackets_is_told_why() -> None:
    passage = "It takes most of the cash flow (58.8%)."
    assert MINUS_NOTE in one(passage, "58.8%")
    assert "does not appear" in one(passage, "58.9%")
    assert "does not appear" in one(passage)


def test_a_margin_of_a_bracketed_ratio() -> None:
    passage = "The group reported a margin of (12.4%)."
    assert MINUS_NOTE in one(passage, "12.4%")
    assert check(passage, "(12.4%)") == ()


def test_a_bracketed_amount_is_a_minus_when_a_minus_is_held() -> None:
    passage = "It reported free cash flow (USD 40 million) after capex."
    assert check(passage, "-USD 40 million") == ()
    assert MINUS_NOTE in one(passage, "USD 40 million")


def test_a_ratio_after_a_ratio_is_still_a_note() -> None:
    assert check("Leverage rose to 5.2x (5.0x).", "5.2x", "5.0x") == ()


def test_a_second_currency_in_brackets_is_as_on_main() -> None:
    # No second-currency rule: a bracketed amount after another is read as it was before.
    loss = "It reported a loss of USD 10 million (EUR 9 million)."
    assert check(loss, "-USD 10 million", "(EUR 9 million)") == ()
    assert check(loss, "-USD 10 million", "EUR 9 million") != ()
    cash = "It reported a cash flow of USD 10 million (GBP 4 million)."
    assert check(cash, "USD 10 million", "(GBP 4 million)") == ()
    assert check(cash, "USD 10 million", "GBP 4 million") != ()
    both = "It reported (USD 10 million) (EUR 9 million)."
    assert check(both, "-USD 10 million", "EUR 9 million") != ()


def test_a_held_table_cell_with_a_bracketed_second_currency_is_as_on_main() -> None:
    assert check("It reported EUR -9m.", "USD 10m (EUR 9m)") == ()
    assert check("It reported -EUR 9m.", "USD 10m (EUR 9m)") == ()
    assert check("It reported EUR 9m.", "USD 10m (EUR 9m)") != ()


def test_a_bracketed_amount_in_another_currency_gets_the_general_message() -> None:
    issue = one("Revenue from the top programme (EUR 486 million) grew.", "USD 486 million")
    assert MINUS_NOTE not in issue
    assert "Other figures using those digits include 486 million." in issue
    issue = one("Revenue from the top programme (EUR 486 million) grew.", "USD 486.2 million")
    assert MINUS_NOTE not in issue


def test_a_refused_text_is_never_offered_back() -> None:
    issue = one("The coupon (7.36%) resets.", "USD 50 million (7.36%)")
    assert "include (7.36%)" not in issue
    assert MINUS_NOTE in issue
    (issue,) = check("EBIT of USD 50 million (7.36%).", "(7.36%)", "USD 50 million")
    assert '"7.36%" does not match the handoff: the handoff holds it only in brackets' in issue
    assert '"(7.36%)" does not match' not in issue


def test_a_rounded_held_figure_gets_the_new_message() -> None:
    passage = "Revenue from the top programme (USD 486 million) grew."
    assert MINUS_NOTE in one(passage, "USD 486.2 million")


def test_a_table_cell_in_brackets_is_still_a_minus() -> None:
    assert check("Free cash flow was -40 USD million.", "(40) USD million") == ()


EXAMPLES = {"USD 486 million": "$486mm", "58.8%": "58.8%"}


@pytest.mark.parametrize("text", ["(USD 486 million)", "(58.8%)"])
def test_the_message_names_the_bare_figure(text: str) -> None:
    bare = text.strip("()")
    issue = one(f"The share was {text}.", bare)
    assert f"for example `{EXAMPLES[bare]}`" in issue


def test_a_minus_inside_the_brackets_does_not_get_the_new_message() -> None:
    # `(-50 million)` already says it is negative, so "alone in brackets" would be wrong.
    for text in ("(-50 million)", "(EUR -50 million)", "(-EUR 50 million)"):
        issue = one(f"It reported {text} here.", "50 million")
        assert MINUS_NOTE not in issue
        assert "of -50 million" not in issue


def test_no_stated_currency_on_one_side_gets_the_new_message_both_ways() -> None:
    assert MINUS_NOTE in one("Revenue (EUR 486 million) grew.", "486 million")
    assert MINUS_NOTE in one("Revenue (486 million) grew.", "EUR 486 million")


def _problem(passage_figure: str, *held: str, rounding: bool) -> str:
    from deploy_workflow.prose_checks import (
        _fidelity_problem,
        _figures,
        _held_figures,
        _stated,
    )

    (figure,) = _figures(passage_figure, passage=True)
    held_figures = _held_figures([_stated(f"| R | {cell} |") for cell in held])
    problem = _fidelity_problem(figure, held_figures, allow_rounding=rounding)
    assert problem is not None
    return problem


def test_two_currencies_held_with_rounding_allowed_and_not() -> None:
    held = ("USD 486 million", "EUR 486.2 million")
    # Held in USD exactly: the new message either way. Held in EUR only to 486.2: the new message
    # only when rounding is allowed; otherwise main's, which names the held digits.
    assert MINUS_NOTE in _problem("Revenue (USD 486 million) grew.", *held, rounding=False)
    assert MINUS_NOTE in _problem("Revenue (USD 486 million) grew.", *held, rounding=True)
    assert MINUS_NOTE in _problem("Revenue (EUR 486 million) grew.", *held, rounding=True)
    assert MINUS_NOTE not in _problem("Revenue (EUR 486 million) grew.", *held, rounding=False)


def test_a_percentage_or_multiple_after_an_amount_is_accepted() -> None:
    assert check("It had EUR 50 million (3.2x).", "EUR 50 million", "3.2x") == ()
    assert check("It had EUR 50 million (12.5%).", "EUR 50 million", "12.5%") == ()


def test_a_period_in_brackets_is_accepted_and_a_bare_year_is_not() -> None:
    # The voice rule lets a period stand in brackets: the check reads each of these as a period.
    for period in ("FY2024", "Q3 2024", "LTM FY2024"):
        assert check(f"It reported strong cash flow ({period}) before.", period) == ()
    assert MINUS_NOTE in one("It reported strong cash flow (2024) before.", "2024")


def test_the_voice_rule_names_a_period_as_allowed_in_brackets() -> None:
    from deploy_workflow.owners.cpos_launch_prompts import VOICE_RULES

    flat = " ".join(VOICE_RULES.split())
    assert (
        "Do not put a figure alone in brackets unless it is a period such as FY2024 or Q3 2024, "
        "or a percentage or multiple directly after an amount, as in EUR 50 million (12.5%);"
        in flat
    )


def _handoff(passage: str, cell: str) -> str:
    return (
        "# Handoff\n\n## Findings\n\n### Bottom line\n\nCredit is mixed.\n\n### Key findings\n\n"
        f"{passage}\n\n## Calculations\n\n| ID | Value |\n| --- | --- |\n| R0 | {cell} |\n"
    )


@pytest.mark.parametrize(
    ("passage", "shown"),
    [
        ("Revenue of USD (486) million grew.", "(486) million"),
        ("Revenue of $(486)m grew.", "(486)m"),
        ("Revenue of (486) USD million grew.", "(486) USD million"),
    ],
)
def test_the_example_keeps_the_currency_and_passes_every_prose_check(
    passage: str, shown: str
) -> None:
    from deploy_workflow.prose_checks import prose_issues

    issue = one(passage, "USD 486 million")
    assert MINUS_NOTE in issue
    example = re.search(r"for example `([^`]*)`", issue)
    assert example is not None
    fixed = passage.replace(shown, example[1])
    text = _handoff(fixed, "USD 486 million")
    issues = [*figure_issues(text), *[i for i in prose_issues(text) if "line 11" in i]]
    assert issues == [], (fixed, issues)


def test_the_example_keeps_the_currency_when_the_held_figure_is_only_rounded() -> None:
    issue = one("Revenue of $(486)m grew.", "USD 486.2 million")
    assert "for example `$486mm`" in issue
