"""S10 currency, second part: the currency column and a bare number beside a stated other currency.

A refusal costs a paid retry, so most cases here are sentences that must pass."""

import pytest

from deploy_workflow.prose_checks import (
    _held_figures,
    figure_issues,
    key_figures_issues,
    lead_issues,
)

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
    # Changed from refused (D1124): the Currency column of DEBT gives each row's denomination and
    # not every row's currency is the same, so no amount takes a currency from it.
    ("USD 500 million", DEBT, False),
    ("EUR 600 million", DEBT, False),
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
    held = table(["L", "Amount", "Currency", "Unit"], ["A", "486", "USD", unit])
    assert issues("EUR 486", held) == ()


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
    body = "Revenue was 486 million in the year. Debt was USD 486 million."
    lead = f"## Findings\n\n### Key findings\n\nLead: Revenue reached EUR 486 million.\n{body}\n"
    assert lead_issues("CP-5", lead) == ()
    cp1 = "| Revenue | 486 million |\n| Debt | USD 486 million |"
    key = table(
        ["Measure", "Value", "Period", "Source"], ["Revenue", "EUR 486 million", "2024", "CP-1"]
    )
    assert key_figures_issues(f"## Findings\n\n### Key figures\n\n{key}\n", cp1) == ()


# Fix round 1 (Neon review, D1124): a Currency column of mixed rows is a denomination, not a unit.
def by_currency(*rows: list[str]) -> str:
    return "Debt by currency (EUR millions)\n\n" + table(["Item", "Currency", "Amount (m)"], *rows)


MIXED_EUR = by_currency(
    ["Notes", "EUR", "1,200"],
    ["Notes", "USD", "720"],
    ["Notes", "GBP", "480"],
    ["Total", "", "2,400"],
)
FACILITIES = table(
    ["Facility", "Currency", "Commitment (m)"],
    ["Revolver", "USD", "540.0"],
    ["Term A", "EUR", "125.0"],
    ["Term B", "GBP", "255.0"],
)


@pytest.mark.parametrize(
    ("sentence", "tables"),
    [
        ("EUR 720 million", MIXED_EUR),
        ("EUR 480 million", MIXED_EUR),
        ("USD 540.0 million", FACILITIES),
        ("USD 125.0 million", FACILITIES),
        ("USD 255.0 million", FACILITIES),
    ],
)
def test_a_mixed_currency_table_is_not_read_for_its_rows(sentence: str, tables: str) -> None:
    assert issues(sentence, tables) == ()


def test_the_same_tables_with_one_currency_in_every_row_are_read() -> None:
    one = by_currency(["Notes", "EUR", "1,200"], ["Notes", "EUR", "720"], ["Total", "EUR", "1,920"])
    assert refused("USD 720 million", one)
    assert not refused("EUR 720 million", one)
    same = table(
        ["Facility", "Currency", "Commitment (m)"], ["A", "USD", "540.0"], ["B", "USD", "125.0"]
    )
    assert refused("EUR 125.0 million", same)


def test_a_mixed_register_without_a_total_row_is_not_read_a_miss_we_accept() -> None:
    mixed = by_currency(["Notes", "EUR", "500"], ["Notes", "USD", "600"])
    assert issues("USD 500 million", mixed) == ()


SUFFIXES = ["mm", "mn", "mln", "mio", "bln", "bn", "tn", "trn", "k", "m", "b", "t"]
BASES = [
    ("EUR", "EUR"),
    ("GBP", "GBP"),
    ("GBP", "STG"),
    ("GBP", "GBX"),
    ("CHF", "SFr"),
    ("USD", "USD"),
]


@pytest.mark.parametrize("suffix", SUFFIXES)
@pytest.mark.parametrize(("code", "base"), BASES)
def test_a_glued_scale_suffix_still_names_the_currency(code: str, base: str, suffix: str) -> None:
    assert not issues(*with_name(code, f"{base}{suffix}"))
    assert refused(*with_name(code, None))
    assert refused(*with_name(code, f"{base}{suffix}x"))  # a letter after the suffix is a word


def column_figures(cell: str, currency: str = "USD") -> list[tuple[str, str | None]]:
    rows = table(["L", "Amount", "Currency"], ["A", cell, currency]).splitlines()
    return [(f.shown, f.ccy) for f in _held_figures(rows) if f.number != ""]


@pytest.mark.parametrize(
    "cell", ["486%", "4.2x", "250 bps", "5 years", "approx 486 million", "486 / 500"]
)
def test_a_cell_that_is_not_just_an_amount_gets_no_currency(cell: str) -> None:
    figures = column_figures(cell)
    assert figures  # the cell yields figures, so the check below is not vacuous
    assert all(ccy is None for _, ccy in figures)


def test_a_bracketed_amount_takes_the_rows_currency() -> None:
    assert [ccy for _, ccy in column_figures("(486)")] == ["USD"]


def test_an_amount_that_states_its_currency_keeps_it() -> None:
    assert [ccy for _, ccy in column_figures("USD 486 million", "$")] == ["USD"]


@pytest.mark.parametrize("heading", ["Currencyand scale", "Currency andscale", "Currency or scale"])
def test_the_word_and_needs_spaces_in_a_currency_heading(heading: str) -> None:
    held = table(["L", "Amount", heading], ["A", "486 million", "USD"])
    assert not issues("EUR 486 million", held)


# Fix round 2 (code review of PR 773)
BONDS = table(
    ["Bond", "Currency", "Amount (m)"], ["2029 notes", "USD", "486"], ["2031 notes", "USD", "300"]
)


def test_a_heading_naming_another_currency_stops_the_column_being_read() -> None:
    held = "### Bonds (EUR millions)\n\n" + BONDS
    assert issues("EUR 486 million", held) == ()
    assert refused("GBP 486 million", "### Bonds (USD millions)\n\n" + BONDS)
    assert refused("GBP 486 million", "### Bonds\n\n" + BONDS)
    assert refused("GBP 486 million", "### Bonds (US$ millions)\n\n" + BONDS)
    assert issues("EUR 486 million", "### Bonds (MEUR)\n\n" + BONDS) == ()


def test_the_nearest_line_above_a_second_table_is_its_caption() -> None:
    held = "### Bonds (EUR millions)\n\n" + table(["B", "P"], ["x", "1"]) + "\n\n" + BONDS
    assert refused("GBP 486 million", held)


def test_a_total_row_does_not_stop_the_column_being_read() -> None:
    drawn = table(
        ["Facility", "Currency", "Drawn (m)"], ["TLB", "EUR", "500"], ["**Total**", "", "500"]
    )
    assert refused("USD 500 million", drawn)
    mixed = table(
        ["Facility", "Currency", "Drawn (m)"],
        ["TLB", "EUR", "500"],
        ["RCF", "USD", "200"],
        ["Total", "", "700"],
    )
    assert issues("GBP 500 million", mixed) == ()
    assert issues("USD 500 million", mixed) == ()


@pytest.mark.parametrize(
    "heading",
    [
        "Amount Outstanding",
        "Outstanding",
        "Nominal",
        "Amount*",
        "Principal†",
        "Drawn ‡",
        "Notional²",
    ]
    + ["Amount [1]", "Nominal (m) [12]", "Amount outstanding (m)"],
)
def test_more_own_amount_headings_and_footnote_marks(heading: str) -> None:
    cell = "486" if "(m)" in heading else "486 million"
    assert refused("EUR 486 million", table(["L", heading, "Currency"], ["A", cell, "USD"]))


def test_a_row_with_an_escaped_pipe_keeps_its_cells_in_step() -> None:
    row = table(["L", "Amount", "Currency"], ["A \\| B", "486 million", "USD"])
    assert refused("EUR 486 million", row)


CANADIAN = table(["ID", "CAD millions"], ["A", "486"]) + "\n\n" + table(["L", "P"], ["N", "486"])


def test_canadian_dollars_do_not_name_us_dollars() -> None:
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Canadian dollars.")
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Hong Kong\ndollars.")
    assert not issues("USD 486 million", CANADIAN + "\n\nPaid in US dollars.")
    assert not issues("USD 486 million", CANADIAN + "\n\nPaid in dollars.")


@pytest.mark.parametrize(
    ("heading", "cell", "code", "other"),
    [
        ("Amount (kEUR)", "1,500", "EUR", "USD"),
        ("Amount (MEUR)", "1.5", "EUR", "USD"),
        ("Amount (TEUR)", "1,500", "EUR", "USD"),
        ("Amount (Mio. EUR)", "1.5", "EUR", "USD"),
        ("Amount (Mio EUR)", "1.5", "EUR", "USD"),
        ("Amount (kUSD)", "1,500", "USD", "EUR"),
        ("Amount (MGBP)", "1.5", "GBP", "USD"),
        ("Amount (TCHF)", "1,500", "CHF", "USD"),
    ],
)
def test_prefix_scale_headings_name_their_currency_and_scale(
    heading: str, cell: str, code: str, other: str
) -> None:
    held = table(["Facility", heading], ["A", cell])
    assert issues(f"{code} 1.5 million", held) == ()
    assert refused(f"{other} 1.5 million", held)


@pytest.mark.parametrize("sign", ["¥", "￥"])
def test_a_yen_sign_heading_gives_yen(sign: str) -> None:
    held = table(["Facility", f"Amount ({sign}bn)"], ["A", "2"])
    assert refused("USD 2 billion", held)
    assert "¥" in issues("USD 2 billion", held)[0]
    assert issues("JPY 2 billion", held) == ()
    assert issues("CNY 2 billion", held) == ()


@pytest.mark.parametrize("sign", ["¥", "￥"])
def test_prefixed_yen_and_yuan_headings_disambiguate(sign: str) -> None:
    yuan = table(["Facility", f"Amount (CN{sign}bn)"], ["A", "2"])
    assert issues("CNY 2 billion", yuan) == ()
    assert refused("JPY 2 billion", yuan)
    assert "CNY" in issues("JPY 2 billion", yuan)[0]
    yen = table(["Facility", f"Amount (JP{sign}bn)"], ["A", "2"])
    assert issues("JPY 2 billion", yen) == ()
    assert refused("CNY 2 billion", yen)
    assert "JPY" in issues("CNY 2 billion", yen)[0]


@pytest.mark.parametrize(("label", "placeholder"), [("_Total_", "—"), ("**Total**†", "N/A")])
def test_a_formatted_total_row_with_placeholder_ccy_is_skipped(
    label: str, placeholder: str
) -> None:
    drawn = table(
        ["Facility", "Currency", "Drawn (m)"],
        ["TLB", "EUR", "300"],
        ["RCF", "EUR", "200"],
        [label, placeholder, "500"],
    )
    assert refused("USD 300 million", drawn)


def test_a_total_row_with_a_conflicting_currency_stops_the_column_being_read() -> None:
    reporting = table(
        ["Facility", "Currency", "Drawn (m)"],
        ["TLB", "USD", "500"],
        ["RCF", "USD", "200"],
        ["**Total**", "EUR", "700"],
    )
    assert issues("EUR 500 million", reporting) == ()


def test_a_row_mentioning_prefix_scale_other_currency_gives_no_currency() -> None:
    row = table(
        ["Bond", "Currency", "Amount (m)"],
        ["2029 notes, 500 MEUR eq.", "USD", "486"],
    )
    assert issues("EUR 486 million", row) == ()


def test_a_source_note_below_a_heading_does_not_erase_its_currency() -> None:
    held = "### Bonds (EUR millions)\n*Source: FY25 Annual Report, Note 14.*\n\n" + BONDS
    assert issues("EUR 486 million", held) == ()
    reset = "### Other (EUR millions)\n\n### Bonds (USD millions)\n*Source: Note 14.*\n\n" + BONDS
    assert refused("GBP 486 million", reset)


def test_issuer_names_ending_in_nz_still_name_us_dollars() -> None:
    eur_486 = table(["ID", "EUR millions"], ["A", "486"]) + "\n\n" + table(["L", "P"], ["N", "486"])
    assert issues("USD 486 million", eur_486 + "\n\nKraft Heinz dollar bonds.") == ()
    assert issues("USD 486 million", eur_486 + "\n\nAllianz dollar notes.") == ()
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in NZ dollar bonds.")
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Canadian-dollar notes.")
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Hong\nKong dollars.")


@pytest.mark.parametrize("name", ["kEUR", "MEUR", "TEUR", "Mio. EUR", "Mio EUR"])
def test_a_prefix_scale_form_names_the_currency_in_rule_two(name: str) -> None:
    assert not issues(*with_name("EUR", name))
