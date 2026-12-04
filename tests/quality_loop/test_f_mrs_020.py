"""D-MRS-003 / T-MRS-020-B04: the issuer's CIK is not blocked when a source states it.
Owner decision D169: the exception covers only the cik field of sec_filing_list and
sec_concept_facts, and only a number SEC's company search returned in this run."""

import json
from pathlib import Path

from deploy_workflow.model.handoff import ModuleTools, check_outgoing_query
from tests.test_cpdr_websearch import _leak_tools
from tests.test_weblookup import Answer, FakeNet, ok

CIK = "0000123456"
BLOCKED = "ERROR: QUERY_BLOCKED_LEAK:"
SOURCE = f"Central Index Key: {CIK}. Cash 37,481,926."


def _answer(tickers: bytes) -> object:
    def handler(host: str, path: str) -> Answer:
        if (host, path) == ("www.sec.gov", "/files/company_tickers.json"):
            return ok(tickers, "application/json")
        return ok(b"{}", "application/json")

    return handler


def _cik_tools(tmp_path: Path, tickers: bytes | None = None) -> tuple[ModuleTools, FakeNet]:
    # SYNTHETIC: SEC's company_tickers.json shape; the registrant and its number are invented.
    listed = {"0": {"cik_str": 123456, "ticker": "NBH", "title": "Northbridge Holdings"}}
    tools, net = _leak_tools(tmp_path)
    tools.sources["lender-pack.txt"]["pages"] = [SOURCE]
    net.handler = _answer(json.dumps(listed).encode() if tickers is None else tickers)
    return tools, net


def _paths(net: FakeNet) -> list[str]:
    return [path for _host, path, _headers in net.requests]


def test_registry_cik_allowed(tmp_path: Path) -> None:
    files = {"cover.txt": f"Central Index Key: {CIK}"}
    # The universal blocker is unchanged: the exception is the two tools' cik field only.
    assert check_outgoing_query(CIK, files) == ("source_figure", "matched source figure 123456")
    tools, net = _cik_tools(tmp_path)
    assert tools.sec_filing_list(CIK).startswith(BLOCKED)  # not yet returned by a search
    assert net.requests == []
    assert CIK in tools.sec_company_search("Northbridge")
    for cik in (CIK, "123456"):
        assert not tools.sec_filing_list(cik).startswith(BLOCKED)
    assert not tools.sec_concept_facts(CIK, "Revenues").startswith(BLOCKED)
    assert f"/submissions/CIK{CIK}.json" in _paths(net)
    assert f"/api/xbrl/companyconcept/CIK{CIK}/us-gaap/Revenues.json" in _paths(net)
    # A cash figure sent as a CIK stays blocked (tests/test_cpdr_websearch.py:647).
    cash = {"lender-pack.txt": "Cash 37,481,926."}
    assert check_outgoing_query("37481926", cash) == (
        "source_figure",
        "matched source figure 37481926",
    )


def test_everything_else_stays_blocked_after_a_search(tmp_path: Path) -> None:
    tools, net = _cik_tools(tmp_path)
    assert CIK in tools.sec_company_search("Northbridge")
    sent = list(net.requests)
    replies = (
        tools.sec_filing_list("37481926"),  # not a number the search returned
        tools.sec_concept_facts("37481926", "Revenues"),
        tools.sec_filing_list(f" {CIK}"),  # not the cik as returned
        tools.sec_concept_facts("0000320193", CIK),  # another field
        tools.sec_concept_facts("0000320193", "Revenues", taxonomy=CIK),
        tools.sec_concept_facts(CIK, "lender-pack"),  # the allowed cik clears no other field
        tools.sec_company_search(CIK),  # another tool
        tools.sec_efts_search(CIK),
        tools.sec_efts_search("Northbridge Holdings", forms=(CIK,)),
        tools.web_search(CIK),
        tools.fetch_page(f"https://www.sec.gov/cgi-bin/browse-edgar?CIK={CIK}"),
    )
    for reply in replies:
        assert reply.startswith(BLOCKED), reply
    assert net.requests == sent


def test_a_search_that_returns_nothing_clears_nothing(tmp_path: Path) -> None:
    tools, net = _cik_tools(tmp_path, tickers=b"{}")
    assert "expected fields were not found" in tools.sec_company_search("Northbridge")
    sent = list(net.requests)
    assert tools.sec_filing_list(CIK).startswith(BLOCKED)
    assert net.requests == sent


def test_a_source_file_named_for_the_number_is_still_blocked(tmp_path: Path) -> None:
    tools, net = _cik_tools(tmp_path)
    assert CIK in tools.sec_company_search("Northbridge")
    tools.task.sources["123456.txt"] = b""  # type: ignore[index]
    tools.sources["123456.txt"] = {"pages": [""]}
    sent = list(net.requests)
    reply = tools.sec_filing_list("123456")
    assert reply.startswith(BLOCKED)
    assert "category: source_filename" in reply
    assert net.requests == sent
