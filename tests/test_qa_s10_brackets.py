"""S10 brackets: a positive figure alone in brackets is refused with a message that helps."""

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
    assert "for example (of USD 486 million)" in issue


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


def test_a_second_currency_in_brackets_is_a_note() -> None:
    passage = "It held cash of USD 10 million (EUR 9 million)."
    assert check(passage, "USD 10 million", "EUR 9 million") == ()
    assert check(passage, "USD 10 million", "EUR 8 million") != ()
    assert check("It held cash of A$10 million (AUD 9 million).", "AUD 10 million") != ()
    assert (
        check("It held cash of A$10 million (USD 9 million).", "AUD 10 million", "USD 9 million")
        == ()
    )


def test_a_second_currency_after_a_negative_is_not_a_note() -> None:
    passage = "It reported a loss of -USD 10 million (EUR 9 million)."
    assert check(passage, "-USD 10 million", "EUR 9 million") != ()


def test_a_refused_text_is_never_offered_back() -> None:
    issue = one("The coupon (7.36%) resets.", "USD 50 million (7.36%)")
    assert "include (7.36%)" not in issue
    assert MINUS_NOTE in issue
    (issue,) = check("EBIT of USD 50 million (7.36%).", "(7.36%)", "USD 50 million")
    assert '"7.36%"' in issue and "include (7.36%) (negative)" not in issue
    assert '"(7.36%)" does not match' not in issue


def test_a_rounded_held_figure_gets_the_new_message() -> None:
    passage = "Revenue from the top programme (USD 486 million) grew."
    assert MINUS_NOTE in one(passage, "USD 486.2 million")


def test_a_table_cell_in_brackets_is_still_a_minus() -> None:
    assert check("Free cash flow was -40 USD million.", "(40) USD million") == ()


@pytest.mark.parametrize("text", ["(USD 486 million)", "(58.8%)"])
def test_the_message_names_the_bare_figure(text: str) -> None:
    bare = text.strip("()")
    issue = one(f"The share was {text}.", bare)
    assert f"(of {bare})" in issue
