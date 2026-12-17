"""S10 currency, second part: a bare number beside a stated other currency (rule 2; the Currency
column rule was dropped, owner D1140, so a table's Currency column is scenery here).

A refusal costs a paid retry, so most cases here are sentences that must pass."""

import pytest

from deploy_workflow.prose_checks import (
    _declared_ccy,
    _declared_scale,
    _figures,
    _row_unit_override,
    figure_issues,
    key_figures_issues,
    lead_issues,
    prose_issues,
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

CASES = [  # the trial's cases: sentence, tables, whether it is refused
    ("EUR 500.0 million", DEBT, False),
    ("GBP 428.5 million", DEBT, False),
    ("GBP 412.0 million", DEBT, False),
    ("GBP 0.86", DEBT, False),
    # No amount takes a currency from a Currency column (the column rule was dropped, D1140).
    ("USD 500 million", DEBT, False),
    ("EUR 600 million", DEBT, False),
    ("EUR 3,100 million", PEERS, False),
    ("USD 9,400 million", PEERS, False),
    ("EUR 500 million", REPORTING, False),
    ("GBP 430 million", REPORTING, False),
    ("USD 500 million", REPORTING, False),
    ("EUR 486 million", AMOUNT_USD, False),
    ("USD 486 million", AMOUNT_USD, False),
    (
        "EUR 486 million",
        table(["L", "Amount", "Currency and Scale"], ["A", "486", "USD millions"]),
        False,
    ),
    ("EUR 486 million", table(["L", "Amount", "Currency and Scale"], ["A", "486", "US$m"]), False),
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


def test_issuer_names_ending_in_nz_still_name_us_dollars() -> None:
    eur_486 = table(["ID", "EUR millions"], ["A", "486"]) + "\n\n" + table(["L", "P"], ["N", "486"])
    assert issues("USD 486 million", eur_486 + "\n\nKraft Heinz dollar bonds.") == ()
    assert issues("USD 486 million", eur_486 + "\n\nAllianz dollar notes.") == ()
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in NZ dollar bonds.")
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Canadian-dollar notes.")
    assert refused("USD 486 million", CANADIAN + "\n\nPaid in Hong\nKong dollars.")


@pytest.mark.parametrize("name", ["kEUR", "MEUR", "TEUR", "Mio. EUR", "Mio EUR", "Mio.EUR"])
def test_a_prefix_scale_form_names_the_currency_in_rule_two(name: str) -> None:
    assert not issues(*with_name("EUR", name))


@pytest.mark.parametrize(
    ("heading", "label", "cell"),
    [
        ("Amount (kEUR)", "Loan kUSD", "1,500"),
        ("Amount (MEUR)", "Loan MUSD", "1.5"),
        ("Amount (TEUR)", "Loan TUSD", "1,500"),
    ],
)
def test_a_row_noting_another_prefix_scale_currency_is_not_given_the_headings(
    heading: str, label: str, cell: str
) -> None:
    held = table(["Facility", heading], [label, cell])
    assert issues("USD 1.5 million", held) == ()


def test_a_row_noting_the_headings_own_currency_keeps_it() -> None:
    held = table(["Facility", "Amount (kEUR)"], ["Loan kEUR", "1,500"])
    assert refused("USD 1.5 million", held)


def test_mio_glued_to_the_code_is_not_a_prefix_scale_form() -> None:
    assert refused(*with_name("EUR", "MioEUR"))


def test_currency_names_rejects_other_prefixed_signs_and_dollar_countries() -> None:
    bare_m = table(["L", "Amount (m)"], ["Notes", "500"])
    # Other prefixed signs must not switch off the bare-number rule
    for other_hdr in ("C$ millions", "A$ millions", "HK$ millions", "NZ$ millions", "S$ millions"):
        assert refused("USD 500 million", table(["ID", other_hdr], ["R", "500"]) + "\n\n" + bare_m)
    for cny_hdr in ("CN¥ millions", "CN￥ millions", "RMB¥ millions"):
        assert refused("JPY 500 million", table(["ID", cny_hdr], ["R", "500"]) + "\n\n" + bare_m)
    us_note = table(["ID", "US$ millions"], ["R", "500"]) + "\n\nIn US dollars.\n\n" + bare_m
    assert refused("CAD 500 million", us_note)
    assert refused("AUD 500 million", us_note)
    assert refused("CAD 500 million", USD_500 + "In Australian dollars.\n\n" + bare_m)
    assert refused("AUD 500 million", USD_500 + "In Canadian dollars.\n\n" + bare_m)
    # Matching prefixes, bare signs, and unqualified "dollars" must still pass (no needless refusal)
    for sent, note in (
        ("USD 500 million", "Fee was US$10m."),
        ("USD 500 million", "Fee was $10m."),
        ("CAD 500 million", "Fee was C$10m."),
        ("CAD 500 million", "Amounts in dollars."),
        ("AUD 500 million", "Fee was A$10m."),
        ("AUD 500 million", "Amounts in dollars."),
        ("JPY 500 million", "Fee was JP¥10m."),
    ):
        assert not refused(sent, EUR_500 + note + "\n\n" + bare_m)


def test_declared_ccy_pairs_yen_code_with_yen_sign_scale() -> None:
    jpy_bn = table(["Metric", "JPY (¥bn)"], ["Debt", "500"])
    jpy_fw = table(["Metric", "JPY (￥m)"], ["Debt", "500"])
    cny_bn = table(["Metric", "CNY (¥bn)"], ["Debt", "500"])
    assert refused("EUR 500 billion", jpy_bn)
    assert refused("CNY 500 million", jpy_fw)
    assert refused("JPY 500 billion", cny_bn)
    assert not issues("JPY 500 billion", jpy_bn)
    assert not issues("¥500 billion", jpy_bn)
    assert not issues("CNY 500 billion", cny_bn)
    assert not issues("¥500 billion", cny_bn)
    # A code beside the wrong sign stays unknown (fail-open)
    assert not refused("EUR 500 billion", table(["Metric", "USD (¥bn)"], ["Debt", "500"]))
    assert not refused("EUR 500 million", table(["Metric", "JPY ($m)"], ["Debt", "500"]))


def test_yen_prefix_and_prefix_scale_case_insensitive() -> None:
    jp_tbl = table(["Metric", "jp¥ millions"], ["Debt", "500"])
    cn_tbl = table(["Metric", "cn¥ millions"], ["Debt", "500"])
    assert refused("EUR 500 million", jp_tbl)
    assert not issues("JPY 500 million", jp_tbl)
    assert refused("JPY 500 million", cn_tbl)
    assert not issues("CNY 500 million", cn_tbl)
    meur_tbl = table(["Metric", "mEUR"], ["Debt", "500"])
    keur_tbl = table(["Metric", "KEUR"], ["Debt", "500"])
    assert not issues("EUR 500 million", meur_tbl)
    assert refused("USD 500 million", meur_tbl)
    assert not issues("EUR 500 thousand", keur_tbl)
    assert refused("USD 500 thousand", keur_tbl)


def test_mio_dot_heading_is_a_prefix_scale_and_mio_glued_heading_is_not() -> None:
    dotted = table(["L", "Amount (Mio.EUR)"], ["A", "500"])
    assert not issues("EUR 500 million", dotted)
    assert refused("USD 500 million", dotted)
    glued = table(["L", "Amount (MioEUR)"], ["A", "500"])
    assert not refused("USD 500", glued)


def test_fullwidth_yen_synchronizes_scale_prose_check_and_symbol_ccy() -> None:
    assert _declared_scale("JPY (￥m)") == "m"
    assert _declared_scale("Amount (￥m)") == "m"
    held = table(["Facility", "Amount (￥m)"], ["A", "500"])
    assert refused("USD 500 million", held)
    assert issues("JPY 500 billion", held)
    assert issues("￥500 million", held) == ()
    assert issues("¥500 million", held) == ()
    doc = (
        "# Handoff\n\n## Findings\n\n### Bottom line\n\n"
        "The facility was ￥500 million at year-end.\n"
    )
    assert prose_issues(doc) == ()
    (fig,) = _figures("¥1,534mm", passage=True)
    assert fig.currency == "¥" and fig.ccy == "¥" and fig.unit == "m"
    (fw_fig,) = _figures("￥1,534mm", passage=True)
    assert fw_fig.currency == "¥" and fw_fig.ccy == "¥" and fw_fig.unit == "m"


@pytest.mark.parametrize(
    ("unit", "cell", "want", "other"),
    [
        ("kEUR", "1,500", "EUR", "USD"),
        ("MEUR", "1.5", "EUR", "USD"),
        ("TEUR", "1,500", "EUR", "USD"),
        ("kUSD", "1,500", "USD", "EUR"),
        ("MGBP", "1.5", "GBP", "USD"),
        ("TCHF", "1,500", "CHF", "USD"),
    ],
)
def test_prefix_scales_in_unit_column_keep_row_ccy(
    unit: str, cell: str, want: str, other: str
) -> None:
    assert _row_unit_override(f"| A | {cell} | {unit} |", [2])[3] == want
    held = table(["ID", "Value", "Unit"], ["A", cell, unit])
    assert issues(f"{want} 1.5 million", held) == ()
    assert refused(f"{other} 1.5 million", held)


def test_hex_hashes_and_fenced_blocks_do_not_mask_bare_number_currency_check() -> None:
    hashed = USD_500 + "Ref a1b2c3d4cad5e6f7.\n\n" + BARE_500
    assert refused("CAD 500 million", hashed)
    fenced = USD_500 + '```json\n{"currency": "CAD"}\n```\n\n' + BARE_500
    assert refused("CAD 500 million", fenced)


@pytest.mark.parametrize(
    ("heading", "want_scale", "want_ccy"),
    [
        ("meur", "m", "EUR"),
        ("keur", "k", "EUR"),
        ("Mio. eur", "m", "EUR"),
        ("eur m", "m", "EUR"),
        ("chf m", "m", "CHF"),
        ("mchf", "m", "CHF"),
    ],
)
def test_prefix_scale_and_currency_scale_pat_are_case_insensitive(
    heading: str, want_scale: str, want_ccy: str
) -> None:
    assert _declared_scale(heading) == want_scale
    assert _declared_ccy(heading) == want_ccy
    held = table(["Metric", f"Amount ({heading})"], ["Debt", "500"])
    expected_unit = "thousand" if want_scale == "k" else "million"
    assert issues(f"{want_ccy} 500 {expected_unit}", held) == ()
    assert refused(f"{'USD' if want_ccy != 'USD' else 'EUR'} 500 {expected_unit}", held)


@pytest.mark.parametrize("phrase", ["all m", "top m", "try m", "bob m"])
def test_ordinary_english_words_are_not_matched_as_currency_scales(phrase: str) -> None:
    assert _declared_scale(phrase) is None
    assert _declared_ccy(phrase) is None
