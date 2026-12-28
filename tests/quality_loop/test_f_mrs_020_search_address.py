"""Owner decision D209: fetch_page may fetch an address exactly as this run's own web search
returned it, though it holds a source figure. Every other check, and every address the model
writes, keeps the strict rule. All data is synthetic."""

import json
from pathlib import Path

import pytest

from deploy_workflow.model.handoff import ModuleTools
from deploy_workflow.research.weblookup import RunScope, WebLookup
from tests.quality_loop.test_f_mrs_020 import BLOCKED
from tests.test_cpdr_websearch import HOST, TAVILY_HOST, _leak_tools
from tests.test_weblookup import CUTOFF, Answer, FakeNet, ok

RETURNED = "https://news.example.com/story/37481926"
PAGE_LINK = "https://news.example.com/linked/37481926"
NAMED = "https://news.example.com/lender-pack/37481926"
DENIED = "https://consent.yahoo.com/story/37481926"
OTHER_PORT = "https://news.example.com:8443/story/37481926"


def _tools(tmp_path: Path, *urls: str) -> tuple[ModuleTools, FakeNet]:
    tools, net = _leak_tools(tmp_path)
    found = [{"url": url, "title": "t", "content": "d"} for url in urls]

    def handler(host: str, _path: str) -> Answer:
        if host == TAVILY_HOST:
            return ok(json.dumps({"results": found}).encode(), "application/json")
        return ok(f'<p>Public <a href="{PAGE_LINK}">{PAGE_LINK}</a></p>'.encode())

    net.handler = handler
    return tools, net


def _searched(tmp_path: Path, *urls: str) -> tuple[ModuleTools, FakeNet]:
    tools, net = _tools(tmp_path, *urls)
    assert tools.web_search("Northbridge news").startswith("<<<SEARCH")
    return tools, net


def _refused(tools: ModuleTools, net: FakeNet, url: str) -> str:
    sent = list(net.requests)
    reply = tools.call("fetch_page", {"url": url})
    assert reply.startswith("ERROR:"), (url, reply)
    assert net.requests == sent, url
    return reply


def test_an_address_the_search_returned_is_fetched(tmp_path: Path) -> None:
    tools, net = _searched(tmp_path, RETURNED)
    reply = tools.call("fetch_page", {"url": RETURNED})
    assert not reply.startswith("ERROR:"), reply
    assert net.requests[-1][:2] == ("news.example.com", "/story/37481926")


def test_before_a_search_the_address_is_blocked(tmp_path: Path) -> None:
    tools, net = _tools(tmp_path, RETURNED)
    assert _refused(tools, net, RETURNED).startswith(BLOCKED)


@pytest.mark.parametrize(
    "url",
    [
        RETURNED + "/",
        RETURNED + "#a",
        RETURNED + "?q=1",
        RETURNED.replace("story", "stori"),
        " " + RETURNED,
        RETURNED.replace("news.", "NEWS."),
        RETURNED.replace(".com/", ".com:443/"),
        RETURNED.replace("story", "%73tory"),
        "https://news.example.com/37481926",
        f"https://{HOST}/story/37481926",
    ],
)
def test_an_address_written_any_other_way_is_blocked(tmp_path: Path, url: str) -> None:
    tools, net = _searched(tmp_path, RETURNED)
    assert _refused(tools, net, url).startswith(BLOCKED)


def test_a_link_in_a_fetched_page_is_blocked(tmp_path: Path) -> None:
    tools, net = _searched(tmp_path, RETURNED)
    reply = tools.call("fetch_page", {"url": RETURNED})
    source_id = reply.split("id=", 1)[1].split()[0]
    assert PAGE_LINK in tools.read_pages(source_id, 1, 1)
    assert _refused(tools, net, PAGE_LINK).startswith(BLOCKED)


def test_another_run_or_a_new_process_clears_nothing(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    first.mkdir()
    second.mkdir()
    tools, _net = _searched(first, RETURNED)
    other, other_net = _tools(second, RETURNED)
    assert _refused(other, other_net, RETURNED).startswith(BLOCKED)
    old = tools.lookup
    assert old is not None
    fresh = WebLookup(RunScope(first / "run", CUTOFF, "CP-DR"), old.runtime)
    assert not fresh.returned_by_web_search(RETURNED)


def test_only_the_fetch_tool_is_cleared(tmp_path: Path) -> None:
    tools, net = _searched(tmp_path, RETURNED)
    connections = list(net.connections)
    for name in ("web_search", "sec_efts_search", "sec_company_search"):
        reply = tools.call(name, {"query": RETURNED})
        assert reply.startswith(BLOCKED), (name, reply)
    assert tools.call("sec_filing_list", {"cik": RETURNED}).startswith(BLOCKED)
    assert net.connections == connections


def test_a_returned_address_holding_a_file_name_is_blocked(tmp_path: Path) -> None:
    tools, net = _searched(tmp_path, NAMED)
    assert "category: source_filename" in _refused(tools, net, NAMED)


@pytest.mark.parametrize(
    ("url", "reason"),
    [(DENIED, "denylist"), (OTHER_PORT, "port")],
)
def test_a_returned_address_still_passes_the_address_checks(
    tmp_path: Path, url: str, reason: str
) -> None:
    tools, net = _tools(tmp_path, url)
    search = tools.web_search("Northbridge news")
    assert search.startswith("<<<SEARCH") and "count=0>>>" in search and url not in search
    lookup = tools.lookup
    assert lookup is not None and not lookup.returned_by_web_search(url)
    lookup.record_web_search([url])
    reply = _refused(tools, net, url)
    assert not reply.startswith(BLOCKED) and reason in reply, reply
