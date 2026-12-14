"""S10 currency: a reader figure is not held by a figure of a different, known currency."""

import pytest

from deploy_workflow.prose_checks import figure_issues, key_figures_issues, lead_issues

REVENUE = "Revenue was EUR 486 million."
MISMATCH = "does not match the handoff: it holds that amount in USD."


def handoff(passage: str, table: str) -> str:
    return (
        "# Handoff\n\n## Findings\n\n### Bottom line\n\nCredit is mixed.\n\n"
        f"### Key findings\n\n{passage}\n\n## Calculations\n\n{table}\n"
    )


def column(header: str, *cells: str) -> str:
    rows = "\n".join(f"| R{i} | {cell} |" for i, cell in enumerate(cells))
    return f"| ID | {header} |\n| --- | --- |\n{rows}"


def with_unit(unit: str, cell: str = "486") -> str:
    return f"| ID | Value | Unit |\n| --- | --- | --- |\n| R0 | {cell} | {unit} |"


def issues(passage: str, table: str) -> tuple[str, ...]:
    return figure_issues(handoff(passage, table))


@pytest.mark.parametrize(
    "table",
    [
        column("Value", "USD 486 million"),
        column("USD millions", "486"),
        column("$m", "486"),
        with_unit("USD millions"),
        column("Value", "486 million USD"),
        column("Value", "486 USD million"),
        column("Value", "US$486 million"),
    ],
)
def test_a_figure_in_another_currency_is_refused(table: str) -> None:
    (issue,) = issues(REVENUE, table)
    held = "$" if "$m" in table else "USD"
    assert f'"EUR 486 million" does not match the handoff: it holds that amount in {held}.' in issue
    assert "Write the currency the table states, or add the EUR amount as a sourced" in issue
    assert "relabel" not in issue


def test_a_rounded_figure_in_another_currency_is_refused() -> None:
    (issue,) = issues("Revenue was EUR 29.5bn.", column("USD millions", "29,544"))
    assert '"EUR 29.5bn" ' + MISMATCH in issue
    assert issues("Revenue was USD 29.5bn.", column("USD millions", "29,544")) == ()


def test_a_dollar_figure_is_refused_against_a_canadian_dollar_header() -> None:
    (issue,) = issues("Revenue was USD 486 million.", column("C$ millions", "486"))
    assert "it holds that amount in CAD." in issue


def test_every_currency_that_holds_the_amount_is_named() -> None:
    table = "| ID | Value |\n| --- | --- |\n| R0 | USD 486 million |\n| R1 | GBP 486 million |"
    (issue,) = issues(REVENUE, table)
    assert "it holds that amount in USD, GBP." in issue


def test_a_bracketed_figure_gets_the_currency_message_not_the_brackets_one() -> None:
    (issue,) = issues("Revenue was EUR (486) million.", column("Value", "USD 486 million"))
    assert '"EUR 486 million" ' + MISMATCH in issue
    assert "brackets" not in issue
    (same,) = issues(
        "Revenue was (USD 486 million) in the year.", column("Value", "USD 486 million")
    )
    assert "alone in brackets" in same


@pytest.mark.parametrize(
    ("passage", "table"),
    [
        (
            REVENUE,
            "| ID | Value |\n| --- | --- |\n| R0 | USD 486 million |\n| R1 | EUR 486 million |",
        ),
        ("Revenue was $486 million.", column("C$ millions", "486")),
        ("Revenue was $486 million.", column("US$m", "486")),
        ("Revenue was $486 million.", column("USD millions", "486")),
        ("Revenue was USD 486 million.", column("$m", "486")),
        ("Revenue was $486 million.", column("CLP millions", "486")),
        ("Revenue was A$486 million.", column("Value", "AUD 486 million")),
        ("Revenue was 486 million.", column("USD millions", "486")),
        (REVENUE, column("Value", "486")),
        (REVENUE, column("USD/EUR millions", "486")),
        (REVENUE, "| ID | USD millions |\n| --- | --- |\n| EUR notes | 486 |"),
        (REVENUE, with_unit("USD / EUR millions")),
        (REVENUE, column("Value", "486 million")),
        ("Margin was 12.5%.", column("USD millions", "12.5%")),
        ("Leverage was 4.2x.", column("USD millions", "4.2x")),
    ],
)
def test_an_unknown_or_agreeing_currency_is_accepted(passage: str, table: str) -> None:
    assert issues(passage, table) == ()


def test_a_unit_cell_overrides_the_header_without_fallback() -> None:
    table = "| ID | USD millions | Unit |\n| --- | --- | --- |\n| R0 | 486 | millions |"
    assert issues(REVENUE, table) == ()
    table = "| ID | EUR millions | Unit |\n| --- | --- | --- |\n| R0 | 486 | USD millions |"
    (issue,) = issues(REVENUE, table)
    assert MISMATCH in issue


def test_a_note_only_figure_keeps_its_message() -> None:
    table = "| ID | Value |\n| --- | --- |\n| R0 | USD 5 million (EUR 486 million estimate) |"
    (issue,) = issues(REVENUE, table)
    assert "appears only in a note" in issue


def lead_doc(lead: str, paragraph: str) -> str:
    return f"## Findings\n\n### Key findings\n\nLead: {lead}\n{paragraph}\n"


def test_a_lead_figure_in_another_currency_is_refused() -> None:
    body = "Revenue was USD 486 million in the year."
    (issue,) = lead_issues("CP-5", lead_doc("Revenue reached EUR 486 million.", body))
    assert "each figure in the lead must match" in issue
    assert lead_issues("CP-5", lead_doc("Revenue reached USD 486 million.", body)) == ()
    assert lead_issues("CP-5", lead_doc("Revenue reached $486 million.", body)) == ()
    assert lead_issues("CP-5", lead_doc("Revenue reached 486 million.", body)) == ()


def key_figures(value: str, cp1: str) -> tuple[str, ...]:
    table = (
        "| Measure | Value | Period | Source |\n| --- | --- | --- | --- |\n"
        f"| Revenue | {value} | 2024 | CP-1 |"
    )
    return key_figures_issues(f"## Findings\n\n### Key figures\n\n{table}\n", cp1)


def test_a_key_figure_in_another_currency_is_refused() -> None:
    cp1 = "| Revenue | USD 486 million |"
    assert len(key_figures("EUR 486 million", cp1)) == 1
    assert key_figures("USD 486 million", cp1) == ()
    assert key_figures("$486 million", cp1) == ()
    assert key_figures("486 million", cp1) == ()


def test_a_dollar_figure_is_refused_against_a_peso_header() -> None:
    (issue,) = issues("Revenue was USD 486 million.", column("CLP millions", "486"))
    assert "it holds that amount in CLP." in issue


# Fix round 1 (Neon review of d6afd2cb1)


@pytest.mark.parametrize(
    "passage",
    [
        "Revenue was (486) million EUR.",
        "Net loss was (486)m EUR.",
    ],
)
def test_a_currency_after_a_bracketed_scaled_figure_is_read(passage: str) -> None:
    (issue,) = issues(passage, column("Value", "USD 486 million"))
    assert "it holds that amount in USD." in issue
    assert "(of" not in issue


def test_a_held_cell_with_the_currency_after_a_bracketed_figure_is_read() -> None:
    table = column("Value", "(486) million USD")
    (issue,) = issues("Net loss was -EUR 486 million.", table)
    assert "it holds that amount in USD." in issue


@pytest.mark.parametrize(
    "passage",
    [
        "Its US debt (of 486 million) EUR-hedged via swaps matures in 2028.",
        "Its US debt of 486 million EUR-hedged matured.",
        "Its US debt of 486 million EUR cash balances matured.",
        "Its US debt (of 486 million) EUR cash balances stood at EUR 900 million.",
    ],
)
def test_a_currency_that_follows_but_is_not_the_amounts_is_unknown(passage: str) -> None:
    table = "| Metric | USD millions |\n| --- | --- |\n| US debt | 486 |\n| Cash | 900 |"
    assert all("486" not in i for i in issues(passage, table))


@pytest.mark.parametrize("header", ["USDm", "USDmm", "USD m"])
def test_a_glued_scale_header_names_its_currency(header: str) -> None:
    (issue,) = issues(REVENUE, column(header, "486"))
    assert "it holds that amount in USD." in issue


def test_a_glued_scale_in_a_unit_cell_names_its_currency() -> None:
    (issue,) = issues(REVENUE, with_unit("USDm"))
    assert "it holds that amount in USD." in issue


@pytest.mark.parametrize("name", ["EURm tranche", "EURbn tranche"])
def test_a_glued_scale_in_a_row_label_makes_the_inferred_currency_unknown(name: str) -> None:
    table = f"| ID | USD millions |\n| --- | --- |\n| {name} | 486 |"
    assert issues("The tranche was EUR 486 million.", table) == ()


@pytest.mark.parametrize(
    "header", ["SCR (millions)", "ILS (millions)", "SAR (millions)", "IDR (millions)"]
)
def test_an_acronym_header_is_not_a_currency(header: str) -> None:
    assert issues("Group SCR was EUR 486 million.", column(header, "486")) == ()


def test_an_acronym_in_a_sentence_is_not_a_currency() -> None:
    assert issues("Group SCR 486 million was reported.", column("USD millions", "486")) == ()


@pytest.mark.parametrize(
    ("passage", "held", "message"),
    [
        (
            "Revenue from the top programme (CHF 486 million) grew.",
            "USD 486 million",
            '"CHF 486 million" does not match',
        ),
        ("Operating loss was -CHF 486 million.", "-USD 486 million", '"-CHF 486 million" does'),
        ("Operating loss was -EUR 486 million.", "-USD 486 million", '"-EUR 486 million" does'),
        ("Operating loss was -$486 million.", "-EUR 486 million", '"-$486 million" does'),
    ],
)
def test_the_message_writes_the_currency_once_and_in_place(
    passage: str, held: str, message: str
) -> None:
    (issue,) = issues(passage, column("Value", held))
    assert message in issue


def test_a_ratio_or_duration_carries_no_currency_on_either_side() -> None:
    from deploy_workflow.prose_checks import _figures, _held_figures

    rows = ["12.5%", "4.2x", "50 bp", "10 pp", "5 years", "5.5 years"]
    block = ["| ID | USD millions |", "| --- | --- |"] + [f"| Row | {c} |" for c in rows]
    held = [h for h in _held_figures(block) if h.number != "0"]
    assert len(held) >= len(rows)
    assert all(h.ccy is None for h in held if h.unit != "m")
    for text in ("The EUR 5.25% notes", "EUR 4.2x cover", "EUR 50 bp", "EUR 5 years"):
        assert all(f.ccy is None for f in _figures(text, passage=True)), text
    table = "| Note | Principal |\n| --- | --- |\n| USD 5.25% Notes | USD 500 million |"
    assert issues("The EUR 5.25% notes carry USD 500 million.", table) == ()


@pytest.mark.parametrize("header", ["USD$ millions", "USD ($m)"])
def test_a_bare_dollar_beside_a_listed_dollar_code_is_that_code(header: str) -> None:
    (issue,) = issues(REVENUE, column(header, "486"))
    assert "it holds that amount in USD." in issue


def test_a_code_is_not_read_from_the_end_of_a_word() -> None:
    text = "Liqueur 486 million led segment growth."
    assert issues(text, column("USD millions", "486")) == ()


@pytest.mark.parametrize(
    ("passage", "table"),
    [
        (REVENUE, "| ID | Currency | Amount (USD m) |\n| --- | --- | --- |\n| R0 | EUR | 486 |"),
        (
            "Revenue was EUR 400 million and USD 432 million.",
            "| ID | Note | USD m |\n| --- | --- | --- |\n| R0 | EUR 400 million | 432 |",
        ),
        (
            "Revenue was GBP 120 million and USD 150 million.",
            column("Value", "GBP 120 million / USD 150 million"),
        ),
        ("Revenue was £486 million.", column("GBP millions", "486")),
        ("Revenue was £486 million.", column("£m", "486")),
    ],
)
def test_more_accepted_currency_shapes(passage: str, table: str) -> None:
    assert issues(passage, table) == ()
