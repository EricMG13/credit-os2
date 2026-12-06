"""S2.2b tests for CP-NEWS isolation, RunWebBudget, SecPacer, search_counts, and #430 preflight."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from test_cpdr_two_pass import CopilotFakeAdapter, _cturn, _handoff_doc, _plan_payload
from test_cpdr_websearch import BRAVE_KEY, _runtime
from test_handoff_loop import task
from test_weblookup import CUTOFF, UA_ENV, UA_VALUE, FakeNet, ok

from deploy_workflow.model.handoff import (
    CPNEWS_HOST_WEB_SEARCH_RULES,
    HOST_WEB_SEARCH_RULES,
    LOOKUP_NAMES,
    MODULE_MAX_SEARCHES,
    WEB_LOOKUP_MODULES,
    WEB_SEARCH_MODULE,
    HandoffExecutor,
    ModuleTools,
    _module_system,
    host_web_search_offered,
    settled_web_lookup,
    web_lookup_modules,
    web_lookup_offered,
    web_search_offered,
)
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.research.weblookup import RunScope, WebLookup
from deploy_workflow.research.websearch import SEARCH_API_KEY_ENV, WebSearchClient
from deploy_workflow.run_events import EVENTS, read_events

NEWS_HOST = "news.example.org"
NEWS_URL = f"https://{NEWS_HOST}/northbridge-disposal"
NORTHBRIDGE_MD = _handoff_doc(
    source_rows="| news_pack_view.json | local | News pack | 2026-12-01 | Other |",
    findings="Northbridge Holdings Ltd credit news reviewed.\nBasis: news_pack_view.json.",
    gaps="None.",
)


def _article_html(quote: str, day: str = "2025-05-10") -> tuple[int, dict[str, str], bytes]:
    body = (
        f'<html><head><meta name="date" content="{day}"></head><body><p>{quote}</p></body></html>'
    )
    return ok(body.encode("utf-8"))


def _brave_hits(*items: tuple[str, str]) -> tuple[int, dict[str, str], bytes]:
    results = [
        {"title": title, "url": url, "description": title, "page_age": "2025-05-10"}
        for title, url in items
    ]
    return ok(json.dumps({"web": {"results": results}}).encode("utf-8"), "application/json")


def _news_pack_bytes() -> bytes:
    payload = {
        "schema": "news_pack_model_view/1",
        "issuer": "Northbridge Holdings Ltd",
        "as_of": "2026-12-01",
        "aliases": ["NBH"],
        "items": [
            {
                "id": "np-001",
                "source_kind": "vendor_email",
                "published_at": "2025-05-01T10:00:00Z",
                "source": "S&P",
                "title": "Vendor desk note for Northbridge Holdings Ltd",
                "summary": "Vendor excerpt flags covenant headroom at 4.85x and BL9876543.",
            },
            {
                "id": "np-002",
                "source_kind": "run_local_email",
                "published_at": "2025-05-02T10:00:00Z",
                "source": "Analyst email",
                "filename": "project_falcon_lender_memo.eml",
                "title": "Project Falcon bilateral amendment draft",
                "summary": "Confidential lender fee letter for 425 million.",
            },
            {
                "id": "np-003",
                "source_kind": "news",
                "published_at": "2025-05-03T10:00:00Z",
                "source": "Financial Times",
                "title": "Northbridge Holdings Ltd announces logistics disposal",
                "summary": "Public disposal announcement.",
            },
        ],
    }
    return (json.dumps(payload, sort_keys=True) + "\n").encode("utf-8")


def _cpnews_task(
    *,
    case_kind: str = "public",
    sources: dict[str, bytes] | None = None,
    instructions: bytes = b"Analyze issuer news.\n<!-- METHOD_MARK -->\nTDR.6",
) -> Any:
    base = task()
    run = base.run.model_copy(
        update={
            "issuer_id": "NBH",
            "issuer_name": "Northbridge Holdings Ltd",
            "case_kind": case_kind,
        }
    )
    return replace(
        base,
        run=run,
        module_id="CP-NEWS",
        instructions=instructions,
        sources={"news_pack_view.json": _news_pack_bytes()} if sources is None else sources,
    )


def _cpdr_task(
    *,
    case_kind: str = "public",
    sources: dict[str, bytes] | None = None,
) -> Any:
    base = _cpnews_task(case_kind=case_kind, sources=sources or {"annual.txt": b"EBITDA 425."})
    return replace(base, module_id="CP-DR")


# 1. Unified WEB_LOOKUP_MODULES & eligibility helpers -------------------------------------------


def test_web_lookup_modules_and_host_search_eligibility() -> None:
    assert WEB_SEARCH_MODULE == "CP-DR"
    assert WEB_LOOKUP_MODULES == ("CP-DR", "CP-NEWS")
    assert MODULE_MAX_SEARCHES == {"CP-DR": 16, "CP-NEWS": 12}

    assert web_search_offered(True, "CP-DR", "public") is True
    assert web_search_offered(True, "CP-NEWS", "public") is False

    for mod in ("CP-DR", "CP-NEWS"):
        assert host_web_search_offered(True, mod, "public") is True
        assert host_web_search_offered(True, mod, "private") is True
        assert host_web_search_offered(True, mod, "synthetic") is False
        assert host_web_search_offered(False, mod, "public") is False
        assert web_lookup_offered("default", mod, "public") is True
        assert web_lookup_offered("default", mod, "private") is True
        assert web_lookup_offered("default", mod, "synthetic") is False
        assert web_lookup_offered("on", mod, "synthetic") is True
        assert web_lookup_offered("off", mod, "public") is False

    assert web_lookup_modules(["CP-0", "CP-DR", "CP-NEWS", "CP-2"], "default", "public") == (
        "CP-DR",
        "CP-NEWS",
    )
    assert web_lookup_modules(["CP-0", "CP-DR", "CP-NEWS"], "default", "synthetic") == ()
    assert settled_web_lookup("default", ["CP-0", "CP-NEWS"], "public", None) == "on"
    assert settled_web_lookup("default", ["CP-0", "CP-NEWS"], "synthetic", None) == "off"
    assert settled_web_lookup("on", ["CP-0", "CP-NEWS"], "synthetic", None) == "on"
    assert settled_web_lookup("off", ["CP-0", "CP-NEWS"], "public", None) == "off"


# 2. Part A: CP-NEWS Prompt, Tool, DepthTracker & Protected-Prose Isolation -----------------------


def test_cpnews_prompt_tools_depth_tracker_and_signal_search_isolation(tmp_path: Path) -> None:
    cpnews_sys = _module_system(
        b"Instructions",
        searching=False,
        looking=True,
        compact=False,
        host_searching=True,
        module_id="CP-NEWS",
    )
    assert CPNEWS_HOST_WEB_SEARCH_RULES in cpnews_sys
    assert HOST_WEB_SEARCH_RULES not in cpnews_sys
    assert "signal_search" not in cpnews_sys
    assert "write_research_plan" not in cpnews_sys

    cpdr_sys = _module_system(
        b"Instructions",
        searching=False,
        looking=True,
        compact=False,
        host_searching=True,
        module_id="CP-DR",
    )
    assert HOST_WEB_SEARCH_RULES in cpdr_sys

    signal_calls: list[str] = []

    def fake_sig(query: str, _cutoff: Any, _limit: int) -> list[dict[str, Any]]:
        signal_calls.append(query)
        return [
            {
                "title": "Public note",
                "source": "Wire",
                "published_at": "2025-05-01",
                "summary": "Public summary.",
                "link": NEWS_URL,
            }
        ]

    net = FakeNet(
        handler=lambda host, _path: (
            _brave_hits(("Clean News", NEWS_URL))
            if host == "api.search.brave.com"
            else _article_html("Public disposal.")
        )
    )
    rt = _runtime(
        net,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY},
        signal_search=fake_sig,
    )

    # CP-NEWS executor: zero DepthTracker pushback, tools omit signal_search & write_research_plan.
    news_adapter = CopilotFakeAdapter(
        _cturn(ToolCall("w1", "write_handoff", {"markdown": NORTHBRIDGE_MD}))
    )
    executor = HandoffExecutor(
        tmp_path / "live",
        adapter=news_adapter,
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=tmp_path / "events",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-0", "CP-DR", "CP-NEWS"),
    )
    out = executor(_cpnews_task()).decode("utf-8")
    assert "Northbridge Holdings Ltd" in out
    adv_names = {t.name for t in news_adapter.requests[0].tools}
    assert "signal_search" not in adv_names
    assert "write_research_plan" not in adv_names
    assert {"web_search", "sec_efts_search"} | LOOKUP_NAMES <= adv_names
    assert signal_calls == []

    # Direct ModuleTools verification: signal_search & write_research_plan return "is not offered".
    mod_dir = tmp_path / "live" / "direct_news"
    mod_dir.mkdir(parents=True)
    news_tools = executor._init_module_tools(_cpnews_task(), mod_dir)
    assert news_tools.depth_tracker is None
    assert news_tools.lookup is not None and news_tools.lookup.runtime.signal_search is None
    assert news_tools.call("signal_search", {"query": "Northbridge"}) == (
        "ERROR: signal_search is not offered to this module"
    )
    assert news_tools.signal_search("Northbridge") == (
        "ERROR: signal_search is not offered to this module"
    )
    assert news_tools.call("write_research_plan", _plan_payload()) == (
        "ERROR: write_research_plan is not offered to this module"
    )
    assert signal_calls == []

    # Positive control: CP-DR keeps DepthTracker, signal_search, and write_research_plan.
    dr_dir = tmp_path / "live" / "direct_dr"
    dr_dir.mkdir(parents=True)
    dr_tools = executor._init_module_tools(_cpdr_task(), dr_dir)
    assert dr_tools.depth_tracker is not None
    assert dr_tools.lookup is not None and dr_tools.lookup.runtime.signal_search is not None
    sig_res = dr_tools.call("signal_search", {"query": "Northbridge"})
    assert sig_res.startswith("<<<SIGNAL_SEARCH ")
    assert signal_calls == ["Northbridge"]


def test_cpnews_news_pack_view_protects_prose_and_filenames_across_tools(tmp_path: Path) -> None:
    efts_doc = {"hits": {"hits": []}}
    net = FakeNet(
        handler=lambda host, _path: (
            ok(json.dumps(efts_doc).encode("utf-8"), "application/json")
            if host == "efts.sec.gov"
            else _article_html("Clean news article.")
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: BRAVE_KEY})
    lookup = WebLookup(RunScope(tmp_path / "run", CUTOFF, "CP-NEWS", frozenset({NEWS_HOST})), rt)
    folder = tmp_path / "mod"
    folder.mkdir()
    events = tmp_path / "events"
    tools = ModuleTools(
        _cpnews_task(),
        folder,
        lambda _t, _r: (),
        events,
        lookup=lookup,
        lookup_dir=tmp_path / "run",
        search_client=WebSearchClient(rt, CUTOFF, max_searches=12),
        allow_signal_search=False,
    )

    for tool_name, args in (
        ("sec_efts_search", {"query": "Project Falcon bilateral amendment draft"}),
        ("sec_company_search", {"query": "Project Falcon bilateral"}),
        ("fetch_page", {"url": f"https://{NEWS_HOST}/search?q=Project+Falcon+bilateral"}),
        ("sec_efts_search", {"query": "project_falcon_lender_memo"}),
        ("sec_efts_search", {"query": "4.85"}),
        ("sec_efts_search", {"query": "BL9876543"}),
    ):
        reply = tools.call(tool_name, args)
        assert reply.startswith("ERROR: QUERY_BLOCKED_LEAK:"), (tool_name, args, reply)

    assert net.requests == []
    blocked_evs = [e for e in read_events(events / EVENTS) if e["event"] == "web_query_blocked"]
    assert len(blocked_evs) == 6

    # Clean public SEC query and public news URL (including word "news") pass cleanly.
    clean_efts = tools.call("sec_efts_search", {"query": "Northbridge Holdings Ltd 10-K"})
    assert clean_efts.startswith("<<<WEB ")
    clean_fetch = tools.call("fetch_page", {"url": NEWS_URL})
    assert clean_fetch.startswith("<<<WEB id=")
    assert len(net.requests) == 2

    # Extra protected prose & files passed directly from NewsPackModelViewResult also block.
    extra_tools = ModuleTools(
        _cpnews_task(sources={}),
        folder,
        lambda _t, _r: (),
        events,
        lookup=lookup,
        lookup_dir=tmp_path / "run",
        allow_signal_search=False,
        extra_protected_prose=("Project Condor secret bridge facility",),
        extra_protected_files=("condor_bridge.eml",),
    )
    assert extra_tools.call(
        "sec_efts_search", {"query": "Project Condor secret bridge"}
    ).startswith("ERROR: QUERY_BLOCKED_LEAK:")
    assert extra_tools.call("sec_efts_search", {"query": "condor_bridge"}).startswith(
        "ERROR: QUERY_BLOCKED_LEAK:"
    )
