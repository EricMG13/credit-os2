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
    assert '"EUR (486) million" ' + MISMATCH in issue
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
    assert "only in a note beside a different table value" in issue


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
            '"(CHF 486 million)" does not match',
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


# Root cause after fix round 1: one list of currencies, every shape tried in every setting.

LISTED = [
    "USD",
    "EUR",
    "GBP",
    "CHF",
    "SEK",
    "NOK",
    "DKK",
    "ISK",
    "PLN",
    "CZK",
    "HUF",
    "RON",
    "CAD",
    "AUD",
    "NZD",
    "SGD",
    "HKD",
    "JPY",
    "CNY",
    "INR",
    "KRW",
    "TWD",
    "THB",
    "ZAR",
    "BRL",
    "MXN",
    "CLP",
    "ARS",
]
DOLLAR_SIGN = [
    "USD",
    "AUD",
    "CAD",
    "NZD",
    "SGD",
    "HKD",
    "TWD",
    "MXN",
    "CLP",
    "ARS",
]


# Certain forms: `{c}` is the code, `{s}` its sign, `neg` a negative amount.
CERTAIN = [
    ("{c} 486 million", False),
    ("{s}486 million", False),
    ("{c} (486) million", True),
    ("-{c} 486 million", True),
    ("486 {c} million", False),
    ("GBP 450 million / {c} 486 million", False),
    ("{c} 486 million (GBP 450 million)", False),
    ("GBP 450 million or {c} 486 million", False),
]
SIGNS = {"USD": "$", "EUR": "€"}
OTHER = {"USD": "EUR", "EUR": "USD"}


def refusals(passage: str, table: str) -> list[str]:
    """The refusals over currency only; other checks (brackets) are not this map's."""
    return [i for i in issues(passage, table) if "it holds that amount in" in i]


def written(template: str, code: str) -> str:
    return template.format(c=code, s=SIGNS[code])


def neutral_table(code: str, neg: bool) -> str:
    cell = f"{'-' if neg else ''}{code} 486 million"
    return f"| ID | Value |\n| --- | --- |\n| R0 | {cell} |\n| R1 | GBP 450 million |"


def neutral_sentence(code: str, neg: bool) -> str:
    return f"{'Net loss was -' if neg else 'Revenue was '}{code} 486 million."


@pytest.mark.parametrize(("template", "neg"), CERTAIN)
@pytest.mark.parametrize("code", ["USD", "EUR"])
def test_map_a_certain_form_in_a_sentence_is_refused_only_against_the_other_currency(
    template: str, neg: bool, code: str
) -> None:
    sentence = f"{'Net loss was ' if neg else 'Revenue was '}{written(template, code)}."
    assert refusals(sentence, neutral_table(code, neg)) == []
    (issue,) = refusals(sentence, neutral_table(OTHER[code], neg))
    assert f"it holds that amount in {OTHER[code]}." in issue


@pytest.mark.parametrize(("template", "neg"), CERTAIN)
@pytest.mark.parametrize("code", ["USD", "EUR"])
@pytest.mark.parametrize("emphasis", ["", "**"])
def test_map_a_certain_form_in_a_cell_is_refused_only_against_the_other_currency(
    template: str, neg: bool, code: str, emphasis: str
) -> None:
    cell = f"{emphasis}{written(template, code)}{emphasis}"
    table = f"| ID | Value |\n| --- | --- |\n| R0 | {cell} |"
    named = "$" if "{s}" in template and code == "USD" else code
    assert refusals(neutral_sentence(code, neg), table) == []
    (issue,) = refusals(neutral_sentence(OTHER[code], neg), table)
    assert f"it holds that amount in {named}." in issue


UNKNOWN_BEFORE = [
    "EUR/USD",
    "EUR / USD",
    "EUR or USD",
    "EUR & USD",
    "USD + EUR",
    "USD+EUR",
    "GBP, USD, and EUR",
    "USD and/or EUR",
    "USD vs. EUR",
    "TRY / EUR",
    "RMB and USD",
    "\u00a5 / $",
    "non-EUR",
    "non\u2013EUR",
    "USD-EUR",
]
UNKNOWN = [f"{x} 486 million" for x in UNKNOWN_BEFORE] + [
    f"486 million {x}" for x in ("EUR", "EUR / USD", "EUR-hedged", "CAD$-hedged")
]
UNKNOWN.append("denominated in EUR (486 million is in USD)")


@pytest.mark.parametrize("form", UNKNOWN)
@pytest.mark.parametrize("code", ["USD", "EUR"])
def test_map_an_unknown_form_is_never_refused_over_currency(form: str, code: str) -> None:
    tables = [neutral_table(code, False), column(f"{code} millions", "486")]
    for table in tables:
        assert issues(f"Revenue was {form}.", table) == ()
    sentence = neutral_sentence(code, False)
    assert issues(sentence, column("Value", form)) == ()
    assert issues(sentence, column("Value", f"**{form}**")) == ()


CERTAIN_HEADINGS = ["{c} millions", "{c}m", "Debt ({c} m)", "Revenue, {c} millions", "**{c} m**"]
USD_HEADINGS = ["US$ (millions)", "$m", "USD ($m)", "Revenue, USD ($m)"]
UNKNOWN_HEADINGS = [
    "Loans in USD",
    "FX hedge (EUR)",
    "Converted from EUR (millions)",
    "USD notes, millions",
    "CAD-hedged debt ($m)",
    "Hedged to EUR (millions)",
    "Debt (hedged to EUR millions)",
    "Non-USD debt ($m)",
    "Non-USD ($m)",
    "AUD notes ($m)",
    "Debt not in USD",
    "Change in USD",
    "TRY / EUR millions",
    "RMB and USD millions",
    "Non\u2013USD (millions)",
    "USD\u2013hedged (millions)",
]
AS_HEADING = [column, lambda unit, cell="486": with_unit(unit, cell)]


@pytest.mark.parametrize("make", AS_HEADING)
@pytest.mark.parametrize("code", ["USD", "EUR"])
@pytest.mark.parametrize("template", CERTAIN_HEADINGS)
def test_map_a_heading_that_is_just_a_currency_and_a_scale_is_certain(
    make,
    template: str,
    code: str,  # type: ignore[no-untyped-def]
) -> None:
    table = make(template.format(c=code), "486")
    assert issues(f"Revenue was {code} 486 million.", table) == ()
    (issue,) = issues(f"Revenue was {OTHER[code]} 486 million.", table)
    assert f"it holds that amount in {code}." in issue


@pytest.mark.parametrize("make", AS_HEADING)
@pytest.mark.parametrize("heading", USD_HEADINGS)
def test_map_a_usd_heading_is_certain(make, heading: str) -> None:  # type: ignore[no-untyped-def]
    table = make(heading, "486")
    assert refusals("Revenue was $486 million.", table) == []
    assert refusals("Revenue was USD 486 million.", table) == []
    (issue,) = refusals("Revenue was EUR 486 million.", table)
    assert f"it holds that amount in {'$' if heading == '$m' else 'USD'}." in issue
    if heading != "$m":  # a bare `$` agrees with every dollar, so it refuses no other
        (issue,) = refusals("Revenue was CAD 486 million.", table)
        assert "it holds that amount in USD." in issue


@pytest.mark.parametrize("make", AS_HEADING)
@pytest.mark.parametrize("code", ["USD", "EUR"])
@pytest.mark.parametrize("heading", UNKNOWN_HEADINGS)
def test_map_any_other_heading_is_unknown(make, heading: str, code: str) -> None:  # type: ignore[no-untyped-def]
    assert issues(f"Revenue was {code} 486 million.", make(heading, "486")) == ()


def test_map_a_bare_currency_is_a_unit_cell_but_not_a_heading() -> None:
    (issue,) = issues(REVENUE, with_unit("USD"))
    assert "it holds that amount in USD." in issue
    assert issues(REVENUE, column("USD", "486")) == ()


def test_map_several_unit_cells_are_used_only_when_one_names_a_currency() -> None:
    head = "| ID | Value | Unit | Scale |\n| --- | --- | --- | --- |\n"
    (issue,) = issues(REVENUE, head + "| R0 | 486 | USD | millions |")
    assert "it holds that amount in USD." in issue
    assert issues(REVENUE, head + "| R0 | 486 | USD | EUR millions |") == ()


@pytest.mark.parametrize(("template", "neg"), [c for c in CERTAIN if "GBP" not in c[0]])
def test_map_a_key_figure_and_a_lead_hold_a_certain_form(template: str, neg: bool) -> None:
    wrong, right = written(template, "EUR"), written(template, "USD")
    held = f"| Revenue | {right} |"
    assert len(key_figures(wrong, held)) == 1
    assert key_figures(right, held) == ()
    (issue,) = lead_issues("CP-5", lead_doc(f"Revenue reached {wrong}.", f"Revenue was {right}."))
    assert "each figure in the lead must match" in issue
    assert lead_issues("CP-5", lead_doc(f"Revenue reached {right}.", f"Revenue was {right}.")) == ()


@pytest.mark.parametrize("code", LISTED)
def test_every_listed_currency_is_compared(code: str) -> None:
    other = "USD" if code == "EUR" else "EUR"
    sentence = f"Revenue was {code} 486 million."
    assert issues(sentence, column(f"{code} millions", "486")) == ()
    (issue,) = issues(sentence, column(f"{other} millions", "486"))
    assert f"it holds that amount in {other}." in issue


@pytest.mark.parametrize("code", DOLLAR_SIGN)
def test_a_bare_dollar_agrees_with_every_dollar_code_both_ways(code: str) -> None:
    assert issues("Revenue was $486 million.", column(f"{code} millions", "486")) == ()
    assert issues(f"Revenue was {code} 486 million.", column("$m", "486")) == ()


def test_a_bare_key_figure_row_has_no_currency() -> None:
    assert key_figures("EUR 486 million", "| Revenue | 486 | FY24 | Filing |") == ()


@pytest.mark.parametrize("text", ["TrancheA$486 million matured.", "Revenue was Aus$486 million."])
def test_a_prefixed_dollar_is_not_read_from_the_end_of_a_word(text: str) -> None:
    assert issues(text, column("USD millions", "486")) == ()


def test_a_prefixed_dollar_header_is_not_read_from_the_end_of_a_word() -> None:
    assert issues("Revenue was AUD 486 million.", column("Aus$ millions", "486")) == ()


PREFIXED = ["Can$", "Aus$", "Mex$", "Sing$", "Arg$", "Nt$", "Cdn$", "C$", "CA$", "A$", "AU$"]
PREFIXED += ["NZ$", "HK$", "S$", "NT$", "R$"]


@pytest.mark.parametrize("prefix", PREFIXED)
@pytest.mark.parametrize("code", ["CAD", "AUD"])
def test_a_prefixed_dollar_is_never_read_as_the_usd_column(prefix: str, code: str) -> None:
    sentence = f"Revenue was {code} 486 million."
    head = "| ID | USD millions |\n| --- | --- |\n"
    for table in (head + f"| {prefix} notes | 486 |", head + f"| R | {prefix} 486 |"):
        assert not any("in USD" in i or "in $" in i for i in refusals(sentence, table))
    assert not any("in USD" in i for i in refusals(sentence, column(f"{prefix} millions", "486")))


def test_a_word_or_odd_currency_mention_in_a_row_makes_the_column_currency_unknown() -> None:
    for label in ("TRY notes", "ALL notes", "RMB notes", "\u00a5 notes"):
        table = f"| ID | USD millions |\n| --- | --- |\n| {label} | 486 |"
        assert issues("Revenue was EUR 486 million.", table) == ()


def test_a_currency_does_not_cross_a_line_break() -> None:
    held = column("Value", "USD 486 million")
    assert issues("Revenue was EUR\n486 million.", held) == ()  # not before the amount
    for text in ("Revenue was\nEUR 486 million.", "Revenue was USD\nEUR 486 million."):
        (issue,) = refusals(text, held)  # the earlier line's mention casts no doubt
        assert "it holds that amount in USD." in issue


QUOTED_FORMS = [
    "EUR {} million",
    "EUR {}m",
    "{} EURm",
    "{} EUR million",
    "{} \u20acm",
    "\u20ac{}m",
    "\u20ac {} million",
    "{} EURbn",
    "EUR ({}) million",
    "({}) EURm",
    "(EUR {} million)",
    "({} EURm)",
    "-EUR {} million",
    "-{} EURm",
    "\u2212\u20ac{}m",
    "EUR -{} million",
    "EUR {}",
    "{} EURk",
    "-\u20ac{} billion",
    "CHF {} million",
    "(CHF {} million)",
]


def key_of(figure) -> tuple:  # type: ignore[no-untyped-def]
    return (figure.number, figure.negative, figure.unit, figure.ccy)


def quoted_amount(issue: str) -> str:
    return issue.split('"')[1]


@pytest.mark.parametrize("number", ["486", "486.2", "1,486"])
@pytest.mark.parametrize("form", QUOTED_FORMS)
def test_the_amount_a_message_quotes_reads_back_as_the_sentences_figure(
    form: str, number: str
) -> None:
    from deploy_workflow.prose_checks import _figures

    sentence = f"It was {form.format(number)}."
    (own,) = (f for f in _figures(sentence, passage=True) if f.ccy)
    held = (
        form.format(number)
        .replace("EUR", "USD")
        .replace("\u20ac ", "USD ")
        .replace("\u20ac", "USD ")
        .replace("CHF", "USD")
    )
    found = refusals(sentence, column("Value", held))
    assert len(found) == 1
    (back,) = _figures(f"It was {quoted_amount(found[0])}.", passage=True)
    assert key_of(back) == key_of(own)


@pytest.mark.parametrize("number", ["486", "486.2", "1,486"])
@pytest.mark.parametrize("form", QUOTED_FORMS)
def test_the_quoting_function_alone_reads_back_as_the_sentences_figure(
    form: str, number: str
) -> None:
    from deploy_workflow.prose_checks import _figures, _written_amount

    sentence = f"It was {form.format(number)}."
    (own,) = (f for f in _figures(sentence, passage=True) if f.ccy)
    (back,) = _figures(f"It was {_written_amount(own)}.", passage=True)
    assert key_of(back) == key_of(own)


@pytest.mark.parametrize(
    ("form", "want_neg", "want_bracketed", "want_ccy"),
    [
        ("-JP¥500 million", True, False, "JPY"),
        ("(JP¥500 million)", True, True, "JPY"),
        ("-CN¥500 million", True, False, "CNY"),
        ("-￥500 million", True, False, "¥"),
        ("-RMB¥500 million", True, False, "CNY"),
    ],
)
def test_negative_and_bracketed_yen_forms_preserve_sign_brackets_and_quote(
    form: str, want_neg: bool, want_bracketed: bool, want_ccy: str
) -> None:
    from deploy_workflow.prose_checks import _figures, _written_amount

    (fig,) = _figures(f"Outflow was {form}.", passage=True)
    assert fig.negative is want_neg
    assert fig.bracketed is want_bracketed
    assert fig.ccy == want_ccy
    assert _written_amount(fig) == form
    (issue,) = refusals(f"Outflow was {form}.", column("Value", "-USD 500 million"))
    assert f'"{form}" does not match' in issue
    if want_bracketed:
        (bracket_issue,) = issues(f"Outflow was {form}.", column("Value", "JP¥500 million"))
        assert "alone in brackets" in bracket_issue
    else:
        assert len(issues(f"Outflow was {form}.", column("Value", "JP¥500 million"))) == 1


def test_non_usd_row_does_not_tag_table_row_as_usd() -> None:
    tbl = "| Category | USD millions |\n| --- | --- |\n| Non-USD debt | 486 |"
    assert issues("Debt was EUR 486 million.", tbl) == ()


@pytest.mark.parametrize("acronym", ["SCR", "Group SAR", "IDR", "ILS"])
def test_non_listed_iso_acronym_in_row_does_not_wipe_column_currency(acronym: str) -> None:
    tbl = f"| Metric | EUR millions |\n| --- | --- |\n| {acronym} | 486 |"
    assert issues("Metric was EUR 486 million.", tbl) == ()
    (issue,) = issues("Metric was USD 486 million.", tbl)
    assert "it holds that amount in EUR." in issue
