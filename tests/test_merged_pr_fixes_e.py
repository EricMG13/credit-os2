"""Merged-PR review fixes, group E (findings 19, 20, 22, 23)."""

import pytest

from deploy_vii.contracts import Span
from deploy_vii.live.tools import ToolError
from deploy_workflow.intel import email_parsers as ep
from deploy_workflow.intel.news_pack import _scrub_urls
from deploy_workflow.statement_lines import line_table


def _spans(rows: list[str]) -> dict[int, Span]:
    return {i + 1: Span(locator=f"line:{i + 1}", text=t) for i, t in enumerate(rows)}


# Country-code (2-letter lowercase), URL-shortener, listed gTLD, and special-use hosts are dropped.
@pytest.mark.parametrize(
    "host",
    [
        "bit.ly/3abc",
        "t.me/x",
        "example.us/x",
        "example.finance/x",
        "EXAMPLE.FINANCE/x",
        "Example.Markets/x",
        "example.bank/x",
        "example.bank:8080",
        "example.mil:443/a",
        "example.capital/x",
        "example.credit/x",
        "example.fund/x",
        "example.funds/x",
        "example.local/x",
        "example.internal/x",
        "example.onion/x",
    ],
)
def test_country_and_listed_tld_hosts_are_dropped(host: str) -> None:
    assert _scrub_urls(f"x {host} y") == "x y"


@pytest.mark.parametrize(
    "text",
    [
        "Leverage fell: net.debt/EBITDA 4.1x",
        "SAP.DE/ADS.DE rallied",
        "Terms e.g./foo apply",
        "U.S./UK trade talks",
        "Acme.Inc/Sub",
        "Acme.Corp/Sub",
        "Acme.Ltd/Sub",
        "Acme.LLC/Sub",
        "HY.CREDIT/IG",
        "PE.FUND/LP",
        "Q3.Report/2025",
        "FY24.Tax/EBITDA",
        "FY24.Data/2025",
        "Senior.Loan/EBITDA",
        "Secured.Bond/EV",
        "FY24.EQUITY/DEBT",
        "FY24.ASSET/LIAB",
        "Co.LTD:1234",
        "Acme.PRO/CON",
        "FY24.INTERNAL/EXT",
    ],
)
def test_dotted_prose_with_slash_is_not_a_host(text: str) -> None:
    assert _scrub_urls(text) == text


def test_lowercase_portal_style_host_is_still_dropped() -> None:
    assert _scrub_urls("see portal.example.com/x later") == "see later"


@pytest.mark.parametrize(
    ("subject", "issuer"),
    [
        ("Fitch Upgrades Acme's Senior Secured Notes to 'BB'", "Acme"),
        ("Fitch Upgrades Acme\u2019s Senior Secured Notes to 'BB'", "Acme"),
        ("Fitch Affirms Foo's Long-Term IDR at 'B'", "Foo"),
        ("Fitch Affirms McDonald's Corp. at 'BBB'", "McDonald's Corp."),
    ],
)
def test_fitch_issuer_ends_at_possessive_before_debt_term(subject: str, issuer: str) -> None:
    match = ep._FITCH_RE.match(subject)
    assert match is not None
    assert match[1] == issuer


def test_header_without_two_trailing_years_clears_the_column_count() -> None:
    rows = [
        "Notes 2023 2022",
        "Revenue 5,6 1,234 1,100",
        "2023 2022 Change",
        "Revenue 12,5 1,234 1,100",
    ]
    with pytest.raises(ToolError, match=r"line:4 of s1"):
        line_table(_spans(rows), "line:1-4", "s1")


def test_data_row_with_two_years_does_not_reset_a_three_column_header() -> None:
    rows = ["2023 2022 2021", "Maturity in June 2024 2025", "Revenue 12,5 1,234 1,100"]
    with pytest.raises(ToolError, match=r"line:3 of s1"):
        line_table(_spans(rows), "line:1-3", "s1")


def test_two_data_rows_with_two_years_stay_cleared() -> None:
    rows = [
        "2023 2022 2021",
        "Maturity in June 2024 2025",
        "Due in May 2026 2027",
        "Revenue 12,5 1,234 1,100",
    ]
    with pytest.raises(ToolError, match=r"line:4 of s1"):
        line_table(_spans(rows), "line:1-4", "s1")


def test_range_starting_with_a_data_row_sets_no_columns() -> None:
    rows = ["Maturity in June 2024 2025", "Revenue 12,5 1,234 1,100"]
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans(rows), "line:1-2", "s1")


@pytest.mark.parametrize(
    "header", ["Year ended 31 December Notes 2023 2022", "Note Year ended December 31, 2025 2024"]
)
def test_period_label_header_sets_two_columns_so_note_ref_is_exempt(header: str) -> None:
    table = line_table(_spans([header, "Revenue 5,6 1,234 1,100"]), "line:1-2", "s1")
    assert table.omitted == ()
    assert len(table.lines) == 1
    assert table.lines[0].raw_values == ("1,234", "1,100")


@pytest.mark.parametrize(
    "header",
    [
        "Year ended 31 December 2023 2022",
        "Year ended December 31, 2025 2024",
        "In millions, except note per share 2023 2022",
        "12,5 Notes 2023 2022",
        "(note 5) 2023 2022",
        "(note 5) Notes 2023 2022",
        "(note 5) Notes Year ended 31 December 2023 2022",
        "(note 5) Year ended 31 December 2023 2022",
        "Note 5 Year ended 31 December 2023 2022",
        "(5) Note December 31, 2023 2022",
        "Note 12 December 31, 2023 2022",
        "(foo bar) Notes 2023 2022",
        "(foo) (bar) 2023 2022",
    ],
)
def test_non_notes_or_invalid_period_headers_do_not_exempt_note_ref(header: str) -> None:
    with pytest.raises(
        ToolError, match=r"^line:2 of s1 holds value cells Python cannot read \('5,6':"
    ):
        line_table(_spans([header, "Revenue 5,6 1,234 1,100"]), "line:1-2", "s1")


def test_malformed_value_in_period_header_is_refused_on_its_own_line() -> None:
    rows = ["12,5 2023 2022", "Revenue 1,234 1,100"]
    with pytest.raises(
        ToolError, match=r"^line:1 of s1 holds value cells Python cannot read \('12,5':"
    ):
        line_table(_spans(rows), "line:1-2", "s1")


@pytest.mark.parametrize(
    "row",
    [
        "Operating loss  ( 50)  1,100",
        "Operating loss | ( 50) | 1,100",
        "Operating loss  \u221245  1,100",
        "Operating loss | \u221245 | 1,100",
        "Operating loss  (\u00a31,234)  1,100",
    ],
)
def test_unreadable_cells_with_double_spaces_or_pipes_are_refused(row: str) -> None:
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans(["Year ended 31 December 2023 2022", row]), "line:1-2", "s1")


def test_is_period_label_is_public_on_statement_extract() -> None:
    from deploy_vii.statement_extract import _is_period_label, is_period_label

    assert is_period_label is _is_period_label
    assert is_period_label("") and is_period_label("Year ended December 31,")
    assert not is_period_label("Senior Notes")


@pytest.mark.parametrize("header", ["Senior Notes 2030 2032", "£m 2023 2022"])
def test_non_period_label_line_sets_no_columns(header: str) -> None:
    with pytest.raises(ToolError, match=r"line:2 of s1"):
        line_table(_spans([header, "Revenue 5,6 1,234 1,100"]), "line:1-2", "s1")


def test_period_label_header_then_data_row_with_years_clears_columns() -> None:
    rows = [
        "Year ended 31 December 2023 2022 2021",
        "Due in May 2026 2027",
        "Revenue 12,5 1,234 1,100",
    ]
    with pytest.raises(ToolError, match=r"line:3 of s1"):
        line_table(_spans(rows), "line:1-3", "s1")
