"""A source figure written against letters is still a source figure to the outgoing leak blocker
(docs/rulings/2026-11-29-cpdr-host-web-search-and-pdf.md, decision 3). All data is synthetic."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from deploy_workflow.model.handoff import check_outgoing_query
from tests.quality_loop.test_f_mrs_020 import BLOCKED, CIK, _cik_tools
from tests.test_cpdr_websearch import HOST

CIK_ELSEWHERE = "0000320193"
FILES = {"lender-pack.txt": "Cash 37,481,926. EBITDA 425. Leverage 4.75x. Ratio 0.85."}


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Cash37481926"}),
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Cash37481926Usd2"}),
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Cash_37481926"}),
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Cash-37481926m"}),
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Cash%33%37%34%38%31%39%32%36"}),
        ("sec_concept_facts", {"cik": CIK_ELSEWHERE, "tag": "Revenues", "taxonomy": "gaap425"}),
        ("sec_filing_list", {"cik": "CIK37481926"}),
        ("sec_company_search", {"query": "Northbridge usd37481926"}),
        ("sec_efts_search", {"query": "Northbridge usd425m"}),
        ("sec_efts_search", {"query": "Northbridge", "forms": ["K425"]}),
        ("web_search", {"query": "Northbridge ebitda425"}),
        ("fetch_page", {"url": f"https://{HOST}/cash37481926"}),
        ("fetch_page", {"url": f"https://x37481926.{HOST}/"}),
        ("fetch_page", {"url": f"https://{HOST}/q?v=usd%34%32%35"}),
    ],
)
def test_a_joined_figure_is_not_sent(tmp_path: Path, tool: str, args: dict[str, object]) -> None:
    tools, net = _cik_tools(tmp_path)
    tools.sources["lender-pack.txt"]["pages"] = [FILES["lender-pack.txt"]]
    reply = tools.call(tool, args)
    assert reply.startswith(BLOCKED), reply
    assert net.requests == []


@pytest.mark.parametrize(
    "query",
    [
        "x425",
        "0x425",
        "425x2",
        "usd425m2",
        "cash.425",
        "usd.85",
        "no.4.75",
        "425x.5",
        "%43ash425",
        "Cash37,481,926",
    ],
)
def test_letters_do_not_shield_a_figure(query: str) -> None:
    blocked = check_outgoing_query(query, FILES)
    assert blocked is not None and blocked[0] == "source_figure", (query, blocked)


@pytest.mark.parametrize(
    ("source", "query"),
    [("Debt USD37481926.", "37481926"), ("Debt EUR425m.", "425"), ("x4.75 cover", "4.75")],
)
def test_a_figure_a_source_writes_against_letters_is_private(source: str, query: str) -> None:
    assert check_outgoing_query(query, {"a-pack.txt": source}) is not None


@given(
    figure=st.integers(min_value=2101, max_value=10**15),
    before=st.from_regex(r"[A-Za-z]{1,8}", fullmatch=True),
    after=st.from_regex(r"[A-Za-z]{0,8}", fullmatch=True),
)
def test_any_joined_figure_is_blocked(figure: int, before: str, after: str) -> None:
    files = {"zz-pack.txt": f"Balance {figure}."}
    blocked = check_outgoing_query(f"{before}{figure}{after}", files)
    assert blocked is not None and blocked[0] in ("source_figure", "source_filename")


@pytest.mark.parametrize(
    "text",
    [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "EntityCommonStockSharesOutstanding",
        "FairValueInputsLevel3Member",
        "us-gaap",
        "ifrs-full",
        "NBH 10-K 8-K 20-F FY2025 Q3",
        f"https://data.sec.gov/submissions/CIK{CIK_ELSEWHERE}.json",
        f"https://data.sec.gov/api/xbrl/companyconcept/CIK{CIK_ELSEWHERE}/us-gaap/Revenues.json",
        "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/nbh-20250927.htm",
        "https://www.sec.gov/Archives/edgar/data/320193/000032019325000079/d123456d10k.htm",
    ],
)
def test_ordinary_identifiers_still_pass(text: str) -> None:
    assert check_outgoing_query(text, FILES, allowed_terms=("Northbridge", "NBH")) is None


def test_a_declared_name_holding_digits_passes_but_clears_no_bare_figure() -> None:
    files = {"cover.txt": "Studio425 Holdings. EBITDA 425."}
    allowed = ("Studio425 Holdings",)
    assert check_outgoing_query("Studio425 Holdings news", files, allowed_terms=allowed) is None
    for query in ("Studio425 425", "425", "other425"):
        assert check_outgoing_query(query, files, allowed_terms=allowed) is not None, query


def test_the_searched_cik_exception_is_unchanged(tmp_path: Path) -> None:
    tools, net = _cik_tools(tmp_path)
    assert CIK in tools.sec_company_search("Northbridge")
    assert not tools.sec_concept_facts(CIK, "Revenues").startswith(BLOCKED)
    sent = list(net.requests)
    assert tools.sec_concept_facts(CIK, f"Cik{CIK}").startswith(BLOCKED)
    assert tools.sec_filing_list(f"CIK{CIK}").startswith(BLOCKED)
    assert net.requests == sent


@pytest.mark.parametrize(
    ("query", "source"),
    [
        ("1,234,567x9", "EBITDA 1234."),
        ("12,345,678a1", "Debt 12345."),
        ("usd9,416,345,424,x", "Line 416345424."),
        ("11,308,123e1", "Line 11308."),
        ("8,304,123xx.5", "Line 8304."),
        ("157,955,123m29", "Line 157955."),
    ],
)
def test_a_comma_grouped_number_beside_letters_stays_blocked(query: str, source: str) -> None:
    blocked = check_outgoing_query(query, {"lender-pack.txt": source})
    assert blocked is not None and blocked[0] == "source_figure", blocked


@pytest.mark.parametrize(
    ("declared", "source", "query"),
    [
        ("ir.163.com", "Revenue 163.", "163"),
        ("ir.163.com", "Revenue 163.", "revenue 163 outlook"),
        ("investor.7-eleven.com", "Ratio 0.7.", "ratio 0.7"),
        ("ir.1800flowers.com", "Stores 1800.", "1800flowers results"),
        ("ir.1800flowers.com", "Stores 1800.", "stores 1800"),
    ],
)
def test_a_declared_host_clears_no_figure_written_outside_it(
    declared: str, source: str, query: str
) -> None:
    allowed = ("Northbridge", declared)
    assert check_outgoing_query(query, {"lender-pack.txt": source}, allowed_terms=allowed)


@pytest.mark.parametrize(
    ("declared", "source"),
    [("ir.163.com", "Revenue 163."), ("investor.7-eleven.com", "Ratio 0.7.")],
)
def test_the_declared_host_itself_still_passes(declared: str, source: str) -> None:
    allowed = ("Northbridge", declared)
    files = {"lender-pack.txt": source}
    assert check_outgoing_query(f"https://{declared}/news", files, allowed_terms=allowed) is None


@pytest.mark.parametrize(
    ("declared", "query"),
    [
        ("ir.163.com", "ir.163.com.37481926"),
        ("Studio425 Holdings", "studio425 holdings.37481926"),
        ("Studio425 Holdings", "studio425.37481926"),
        ("nbh-2024", "nbh-2024.37481926"),
        ("Studio425 Holdings", "studio425.37,481,926"),
    ],
)
def test_a_dot_after_a_declared_name_hides_no_figure(declared: str, query: str) -> None:
    allowed = ("Northbridge", declared)
    assert check_outgoing_query(query, FILES, allowed_terms=allowed) is not None


def test_a_decimal_after_a_declared_name_is_still_read() -> None:
    files = {"a-pack.txt": "Ratio 0.85."}
    assert check_outgoing_query("studio425.85", files, allowed_terms=("Studio425",)) is not None


@pytest.mark.parametrize("joined", ["", "a"])
def test_a_very_long_digit_run_is_read_and_does_not_fail_other_calls(joined: str) -> None:
    run = "1" * 5000
    files = {"a-pack.txt": f"Ref {joined}{run} end"}
    assert check_outgoing_query("outlook 4251", files) is None
    blocked = check_outgoing_query(f"{joined}{run}", files)
    assert blocked is not None and blocked[0] == "source_figure"


@pytest.mark.parametrize(
    "query",
    [
        "cash..37481926",
        "cash...37481926",
        f"https://{HOST}/cash..37481926",
        "1..37481926",
        "..37481926",
        "cash..1.37481926",
        "cash..37481926.1",
        "1.2.37481926",
        "1.37481926.2",
        "37481926.1.2",
        "1.2.37,481,926",
        "1.234.567,890.37481926",
        "37481926.1.cash",
        "37481926.1..cash",
    ],
)
def test_adjacent_dots_and_numeric_dotted_chains_hide_no_figure(query: str) -> None:
    blocked = check_outgoing_query(query, FILES)
    assert blocked == ("source_figure", "matched source figure 37481926"), (query, blocked)


@pytest.mark.parametrize(
    ("declared", "query"),
    [
        ("Studio425", "studio425..37481926"),
        ("Studio425", f"https://{HOST}/studio425..37481926"),
        ("Studio425", "studio425.1.37481926"),
        ("Studio425", "studio425.37481926.1"),
        ("Studio425", "studio425..1.37481926"),
        ("Studio425", "studio425..37481926.1"),
        ("Studio425", "37481926.1.studio425"),
        ("Studio425", "37481926.1..studio425"),
        ("nbh-2024", "nbh-2024..37481926"),
        ("ir.163.com", "ir.163.com..37481926"),
        ("ir.163.com", "ir.163.com.1.37481926"),
        ("ir.163.com", "ir.163.com.37481926.1"),
    ],
)
def test_coded_name_adjacent_dots_and_dotted_chains_hide_no_figure(
    declared: str, query: str
) -> None:
    allowed = ("Northbridge", declared)
    blocked = check_outgoing_query(query, FILES, allowed_terms=allowed)
    assert blocked == ("source_figure", "matched source figure 37481926"), (query, blocked)


def test_dotted_chain_handling_preserves_decimals_groupings_and_declared_terms() -> None:
    assert (
        check_outgoing_query(
            "Peer Co 1.375% notes", {"lender-pack.txt": "Revenue 375."}, allowed_terms=("Peer Co",)
        )
        is None
    )
    assert (
        check_outgoing_query(
            "EBITDA margin 4.125. Next",
            {"lender-pack.txt": "Debt 4125. EBITDA 125."},
            allowed_terms=("Northbridge",),
        )
        is None
    )
    assert (
        check_outgoing_query(
            "section 567",
            {"lender-pack.txt": "Cash EUR 1.234.567,89."},
            allowed_terms=("Northbridge",),
        )
        is None
    )
    assert check_outgoing_query("1234567.89", {"lender-pack.txt": "Cash EUR 1.234.567,89."}) == (
        "source_figure",
        "matched source figure 1234567.89",
    )
    assert (
        check_outgoing_query(
            "section 926",
            {"lender-pack.txt": "Cash EUR 37.481.926."},
            allowed_terms=("Northbridge",),
        )
        is None
    )
    assert (
        check_outgoing_query(
            "https://ir.163.com/v1.2.3/news",
            FILES,
            allowed_terms=("ir.163.com", "Studio425"),
        )
        is None
    )
    assert check_outgoing_query("studio425.4.75", FILES, allowed_terms=("Studio425",)) == (
        "source_figure",
        "matched source figure 4.75",
    )
    assert check_outgoing_query("studio425..0.85", FILES, allowed_terms=("Studio425",)) == (
        "source_figure",
        "matched source figure 0.85",
    )
