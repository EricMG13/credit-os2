"""S10 currency, second part: the currency column and a bare number beside a stated other currency.

A refusal costs a paid retry, so most cases here are sentences that must pass."""

import pytest

from deploy_workflow.prose_checks import figure_issues, key_figures_issues, lead_issues

HOLDS = "holds that amount in"


def table(header: list[str], *rows: list[str]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + " --- |" * len(header)]
    return "\n".join(lines + ["| " + " | ".join(row) + " |" for row in rows])


def issues(sentence: str, tables: str) -> tuple[str, ...]:
    doc = (
        "# Handoff\n\n## Findings\n\n### Bottom line\n\nCredit is mixed.\n\n"
        f"### Key findings\n\nThe amount was {sentence} here.\n\n## Calculations\n\n{tables}\n"
    )
    return figure_issues(doc)


def refused(sentence: str, tables: str) -> bool:
    found = issues(sentence, tables)
    assert all(HOLDS in issue for issue in found), found
    return bool(found)


USD_500 = table(["ID", "USD millions"], ["Revolver", "500"]) + "\n\n"
EUR_500 = table(["ID", "EUR millions"], ["Revolver", "500"]) + "\n\n"
BARE_500 = table(["L", "P"], ["Notes", "500"])
DEBT = table(
    ["Instrument", "Currency", "Principal (m)", "Carrying Value (m)", "Fair Value (m)"]
    + ["Spot Rate", "Tenor (years)", "Maturity", "Page"],
    ["2028 Notes", "EUR", "500.0", "428.5", "412.0", "0.86", "5", "2029", "42"],
    ["2029 Notes", "USD", "600.0", "471.2", "455.0", "0.78", "6", "2030", "43"],
)
PEERS = table(
    ["Peer", "Currency", "Revenue (m)", "EBITDA (m)", "Market Cap (m)"],
    ["Alpha", "USD", "4,200", "840", "12,500"],
    ["Beta", "EUR", "3,100", "620", "9,400"],
)
REPORTING = table(
    ["Instrument", "Principal", "Currency", "Reporting Currency Amount", "FX Rate"],
    ["2032 notes", "500.0", "EUR", "430.0", "0.8600"],
)
AMOUNT_USD = table(["L", "Amount", "Currency"], ["A", "486 million", "USD"])

CASES = [  # the trial's 31 cases: sentence, tables, whether it is refused
    ("EUR 500.0 million", DEBT, False),
    ("GBP 428.5 million", DEBT, False),
    ("GBP 412.0 million", DEBT, False),
    ("GBP 0.86", DEBT, False),
    ("USD 500 million", DEBT, True),
    ("EUR 600 million", DEBT, True),
    ("EUR 3,100 million", PEERS, False),
    ("USD 9,400 million", PEERS, False),
    ("EUR 500 million", REPORTING, False),
    ("GBP 430 million", REPORTING, False),
    ("USD 500 million", REPORTING, True),
    ("EUR 486 million", AMOUNT_USD, True),
    ("USD 486 million", AMOUNT_USD, False),
    (
        "EUR 486 million",
        table(["L", "Amount", "Currency and Scale"], ["A", "486", "USD millions"]),
        True,
    ),
    ("EUR 486 million", table(["L", "Amount", "Currency and Scale"], ["A", "486", "US$m"]), True),
    (
        "EUR 486 million",
        table(["L", "Amount", "Currency"], ["A", "486", "USD reporting basis only"]),
        False,
    ),
    ("GBP 500 million", table(["L", "EUR m", "Currency"], ["A", "500", "USD"]), False),
    (
        "MXN 500 million",
        "Amounts in Mexican pesos\n\n"
        + table(["L", "FY"], ["FCF", "500 million"])
        + "\n\n"
        + USD_500,
        False,
    ),
    (
        "EUR 500 million",
        "Debt schedule (EURmn)\n\n"
        + table(["L", "Principal"], ["Notes", "500 million"])
        + "\n\n"
        + USD_500,
        False,
    ),
    ("GBP 500 million", USD_500 + table(["L", "Principal"], ["STG 2029 notes", "500"]), False),
    ("CHF 500 million", USD_500 + table(["L", "Principal"], ["SFr notes", "500"]), False),
    ("EUR 500 million", USD_500 + table(["L", "Principal"], ["EURIBOR + 4% loan", "500"]), False),
    ("EUR 500 million", USD_500 + table(["L", "Principal"], ["European notes", "500"]), True),
    ("CHF 500 million", USD_500 + table(["L", "Principal"], ["France franchise", "500"]), True),
    (
        "$500 million",
        table(
            ["L", "C", "P"], ["TL", "SOFR + 350 bps", "500 million"], ["N", "5%", "EUR 500 million"]
        ),
        False,
    ),
    ("JPY 500 billion", table(["L", "P"], ["A", "¥ notes 500"], ["B", "USD 500 billion"]), False),
    ("EUR 500 million", USD_500 + table(["L", "P"], ["Notes", "500"]), True),
    ("EUR 500 million", table(["L", "P"], ["Notes", "500"]), False),
    ("CAD 500 million", "Uses $ here\n\n" + USD_500 + table(["L", "P"], ["Notes", "500"]), False),
    ("SEK 500 million", USD_500 + table(["L", "P"], ["Notes", "500"]), False),
    ("USD 500 million", USD_500 + table(["L", "P"], ["Notes", "500"]), False),
]


@pytest.mark.parametrize(("sentence", "tables", "want"), CASES, ids=range(len(CASES)))
def test_the_trial_cases(sentence: str, tables: str, want: bool) -> None:
    assert refused(sentence, tables) is want


OWN_HEADINGS = [
    "Amount",
    "Principal",
    "Drawn",
    "Undrawn",
    "Commitment",
    "Committed",
    "Notional",
    "Face Value",
    "Principal Amount",
    "Drawn Amount",
    "Undrawn Amount",
    "Committed Amount",
    "Outstanding Amount",
    "Facility Amount",
    "Notional Amount",
    "Principal Outstanding",
    "**amount**",
]


@pytest.mark.parametrize("heading", OWN_HEADINGS)
@pytest.mark.parametrize("scaled", [False, True])
def test_an_own_amount_heading_takes_the_currency_column(heading: str, scaled: bool) -> None:
    head, cell = (f"{heading} (m)", "486") if scaled else (heading, "486 million")
    assert refused("EUR 486 million", table(["L", head, "Currency"], ["A", cell, "USD"]))
    assert not refused("USD 486 million", table(["L", head, "Currency"], ["A", cell, "USD"]))


@pytest.mark.parametrize(
    "heading",
    [
        "Carrying Value", "Book Value", "Fair Value", "Market Value", "Value", "Revenue", "EBITDA",
        "Market Cap", "Spot Rate", "Coupon", "Tenor (years)", "Page", "Reporting Currency Amount",
    ],
)  # fmt: skip
def test_any_other_heading_is_not_given_the_currency(heading: str) -> None:
    assert not issues(
        "EUR 486 million", table(["L", heading, "Currency"], ["A", "486 million", "USD"])
    )


@pytest.mark.parametrize(
    "heading", ["Currency", "Ccy", "CURRENCY and scale", "*Currency* & scale", "Ccy / scale"]
)
def test_the_currency_headings_are_read(heading: str) -> None:
    assert refused("EUR 486 million", table(["L", "Amount", heading], ["A", "486 million", "USD"]))


@pytest.mark.parametrize(
    "heading", ["Reporting Currency", "Revenue Currency / Region", "Period, currency and quantity"]
)
def test_other_currency_headings_are_not_read(heading: str) -> None:
    assert not issues(
        "EUR 486 million", table(["L", "Amount", heading], ["A", "486 million", "USD"])
    )


def test_two_currency_columns_give_no_currency() -> None:
    both = table(["L", "Amount", "Currency", "Ccy"], ["A", "486 million", "USD", "USD"])
    assert not issues("EUR 486 million", both)


def test_a_row_that_names_another_currency_gives_no_currency() -> None:
    row = table(["L", "Amount", "Currency"], ["A (EUR notes)", "486 million", "USD"])
    assert not issues("EUR 486 million", row)


@pytest.mark.parametrize("unit", ["%", "x"])
def test_a_percentage_or_multiple_is_given_no_currency(unit: str) -> None:
    found = issues(
        "EUR 486 million", table(["L", "Amount", "Currency", "Unit"], ["A", "486", "USD", unit])
    )
    assert not any(HOLDS in issue for issue in found)


def test_a_bare_dollar_in_the_column_is_a_dollar() -> None:
    assert refused("EUR 486 million", table(["L", "Amount", "Currency"], ["A", "486 million", "$"]))


# Rule 2: the names a sentence's currency can be written as.
NAMES = {
    "EUR": ["€", "EUR", "EURm", "EURmm", "EURbn", "euro", "euros", "Euribor", "ESTR", "500EURm"],
    "GBP": [
        "£", "GBP", "GBPm", "GBPbn", "STG", "GBX", "sterling", "pound", "pounds", "pence", "SONIA",
    ],
    "CHF": ["CHF", "CHFm", "CHFbn", "SFr", "Swiss", "franc", "francs", "SARON"],
    "JPY": ["¥", "￥", "JPY", "JPYbn", "yen", "Japanese", "TONA", "TONAR", "TIBOR"],
    "USD": ["$", "dollar", "dollars", "USD", "USDm", "USDbn", "SOFR"],
    "CAD": ["$", "dollar", "dollars", "CAD", "CADm", "Canadian", "CORRA"],
    "AUD": ["$", "dollar", "dollars", "AUD", "AUDm", "Australian", "BBSW", "BBSY"],
    "$": [
        "$", "dollar", "USD", "SOFR", "CAD", "Canadian", "CORRA", "AUD", "BBSY", "NZD", "SGDm",
        "HKD", "TWD", "NTD", "MXNmm", "CLP", "ARS", "peso", "pesos",
    ],
}  # fmt: skip
NAMED = [(code, name) for code, names in NAMES.items() for name in names]


def with_name(code: str, name: str | None) -> tuple[str, str]:
    other = EUR_500 if code != "EUR" else USD_500
    note = f"Notes in {name} here.\n\n" if name else ""
    sentence = "$500 million" if code == "$" else f"{code} 500 million"
    return sentence, other + note + BARE_500


@pytest.mark.parametrize(("code", "name"), NAMED)
def test_a_named_currency_passes_and_an_unnamed_one_is_refused(code: str, name: str) -> None:
    assert not issues(*with_name(code, name))
    assert refused(*with_name(code, None))


@pytest.mark.parametrize(
    ("code", "word"),
    [
        ("EUR", "European"),
        ("EUR", "Europe"),
        ("EUR", "Euroclear"),
        ("EUR", "Eurobond"),
        ("EUR", "Eurodollar"),
        ("USD", "Eurodollar"),
        ("CHF", "France"),
        ("CHF", "franchise"),
        ("EUR", "estranged"),
    ],
)
def test_a_word_that_only_contains_a_name_does_not_name_the_currency(code: str, word: str) -> None:
    assert refused(*with_name(code, word))


def test_a_currency_named_only_in_a_bracketed_note_is_named() -> None:
    assert not issues("EUR 500 million", USD_500 + table(["L", "P"], ["Notes", "500 (EUR basis)"]))
    assert refused("EUR 500 million", USD_500 + table(["L", "P"], ["Notes", "500 (basis)"]))


def test_a_rounded_amount_gets_the_currency_message_not_the_note_message() -> None:
    held = (
        table(["ID", "USD millions"], ["A", "486.4"])
        + "\n\n"
        + table(["L", "P"], ["N", "486.4 (about 486)"])
    )
    (issue,) = issues("EUR 486 million", held)
    assert HOLDS in issue
    assert "only in a note" not in issue


def test_a_lead_and_a_key_figure_are_not_refused_by_the_bare_number_rule() -> None:
    body = "Revenue was 486 million in the year."
    lead = f"## Findings\n\n### Key findings\n\nLead: Revenue reached EUR 486 million.\n{body}\n"
    assert lead_issues("CP-5", lead) == ()
    cp1 = "| Revenue | 486 million |\n| Debt | USD 486 million |"
    key = table(
        ["Measure", "Value", "Period", "Source"], ["Revenue", "EUR 486 million", "2024", "CP-1"]
    )
    assert key_figures_issues(f"## Findings\n\n### Key figures\n\n{key}\n", cp1) == ()
