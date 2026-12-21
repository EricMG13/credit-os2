"""S2.2b tests for CP-NEWS isolation, RunWebBudget, SecPacer, search_counts, and #430 preflight."""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any

import pytest
from test_cpdr_two_pass import CopilotFakeAdapter, _cturn, _handoff_doc, _plan_payload
from test_cpdr_websearch import FakePostNet, TAVILY_KEY, _runtime
from test_handoff_loop import Adapter, task
from test_run_start_news_pack import AS_OF, ENT, P_IN, VE, _seed
from test_weblookup import CUTOFF, NOW, UA_ENV, UA_VALUE, FakeNet, ok

from deploy_workflow.handoff_contract import (
    AdmittedSignalItem,
    AdmittedSignalSet,
    SignalAuthorityRevoked,
)
from deploy_workflow.intel import news_pack
from deploy_workflow.model.adapter import AdapterReply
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
    _protect_raw_news_pack_text,
    host_web_search_offered,
    settled_web_lookup,
    web_lookup_modules,
    web_lookup_offered,
    web_search_offered,
)
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.platform_io import fsync_directory
from deploy_workflow.research.contracts import ResearchError
from deploy_workflow.research.weblookup import (
    MAX_PAGES,
    SEC_INTERVAL_S,
    RunScope,
    Runtime,
    RunWebBudget,
    WebLookup,
    init_search_counts,
    read_search_counts,
    retained_rows,
)
from deploy_workflow.research.websearch import (
    SEARCH_API_KEY_ENV,
    SearchHit,
    SearchOutcome,
    WebSearchClient,
)
from deploy_workflow.run_events import EVENTS, read_events
from deploy_workflow.signal import store

NEWS_HOST = "news.example.org"
NEWS_URL = f"https://{NEWS_HOST}/northbridge-disposal"
SEC_HOST = "www.sec.gov"
PORTAL_URL = "https://www.spglobal.com/ratings/en/research/articles/261118"
NORTHBRIDGE_MD = _handoff_doc(
    source_rows="| news_pack_view.json | local | News pack | 2026-12-01 | Other |",
    findings="Northbridge Holdings Ltd credit news reviewed.\nBasis: news_pack_view.json.",
    gaps="None.",
)


class _LockedClock:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.t = 1000.0
        self.sleeps: list[float] = []
        self.sec_starts: list[float] = []

    def clock(self) -> float:
        with self._lock:
            return self.t

    def sleep(self, seconds: float) -> None:
        with self._lock:
            self.sleeps.append(seconds)
            self.t += seconds

    def record_sec(self) -> None:
        with self._lock:
            self.sec_starts.append(self.t)


def _article_html(quote: str, day: str = "2025-05-10") -> tuple[int, dict[str, str], bytes]:
    body = (
        f'<html><head><meta name="date" content="{day}"></head><body><p>{quote}</p></body></html>'
    )
    return ok(body.encode("utf-8"))


def _tavily_hits(
    *items: tuple[str, str], published: str = "2025-05-10"
) -> tuple[int, dict[str, str], bytes]:
    results = [
        {"title": title, "url": url, "content": title, "published_date": published}
        for title, url in items
    ]
    return ok(json.dumps({"results": results}).encode("utf-8"), "application/json")


def _news_pack_bytes() -> bytes:
    payload = {
        "schema": "news_pack_model_view/1",
        "issuer": "Northbridge Holdings Ltd",
        "as_of": CUTOFF.isoformat(),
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
            "as_of": CUTOFF,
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


def test_cpnews_web_result_withholds_portal_and_protected_prose(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    revoked = "Negotiators privately expect covenant headroom to disappear by the next quarter."
    portal = "https://www%2Espglobal%2Ecom/ratings/en/research/articles/261118"
    ids, _ = _seed(
        tmp_path,
        [
            (
                f"v1|{VE}|vendor-email://spglobal.com|approved|1|1|{P_IN}"
                f"|NBH covenant update|{revoked}|{PORTAL_URL}"
            )
        ],
    )
    preview = news_pack.preview_news_pack(tmp_path, ENT, AS_OF)
    assert len(preview.items) == 1
    sealed = news_pack.build_sealed_news_pack(preview)
    with closing(store.open_db(tmp_path)) as db:
        store.set_source_policy(db, ids["v1"], shared_excerpt_permitted=False)
    view = news_pack.build_news_pack_model_view(sealed, signal_root=tmp_path)
    assert view.view["items"][0]["summary"] == ""
    assert PORTAL_URL.encode() not in view.view_bytes
    hits = (
        SearchHit(
            "Public disposal", NEWS_URL, "Public disposal announced.", None, NEWS_HOST, "lead"
        ),
        SearchHit("Portal", portal, "Vendor login", None, "spglobal.com", "lead"),
        SearchHit("Copied prose", f"https://{NEWS_HOST}/article", revoked, None, NEWS_HOST, "lead"),
    )
    client = WebSearchClient(Runtime(), CUTOFF)
    monkeypatch.setattr(
        client, "search", lambda query, **_kwargs: SearchOutcome("tavily", query, hits)
    )
    cpnews = replace(
        _cpnews_task(sources={"news_pack_view.json": view.view_bytes}),
        protected_prose=view.protected_prose,
        withheld_vendor_prose=view.withheld_vendor_prose,
    )
    tools = ModuleTools(cpnews, tmp_path, lambda *_: (), search_client=client)
    result = tools.call("web_search", {"query": "Northbridge Holdings Ltd ratings"})
    assert "Public disposal announced." in result
    assert portal not in result
    assert revoked not in result
    assert "count=1" in result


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

    net = FakePostNet(
        handler=lambda host, _path: (
            _tavily_hits(("Clean News", NEWS_URL))
            if host == "api.tavily.com"
            else _article_html("Public disposal.")
        )
    )
    rt = _runtime(
        net,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY},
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
    net = FakePostNet(
        handler=lambda host, _path: (
            ok(json.dumps(efts_doc).encode("utf-8"), "application/json")
            if host == "efts.sec.gov"
            else _article_html("Clean news article.")
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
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


# 3. Part B1 & B2: search_counts, Resume, Module-Scoped _register_retained & Cache ---------------


def test_search_counts_init_caps_resume_and_fail_closed(tmp_path: Path) -> None:
    net = FakePostNet(
        handler=lambda host, _path: (
            _tavily_hits(("Hit", NEWS_URL))
            if host == "api.tavily.com"
            else _article_html("Hit.")
        )
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})

    # Non-lookup planned run creates no search_counts.json.
    no_lookup_dir = tmp_path / "no_lookup"
    HandoffExecutor(
        no_lookup_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_runtime=rt,
        planned_modules=("CP-0", "CP-1"),
    )
    assert not (no_lookup_dir / "web" / "search_counts.json").exists()

    # Lookup planned run initializes search_counts.json for both CP-DR and CP-NEWS.
    live_dir = tmp_path / "live"
    executor = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=tmp_path / "ev",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-0", "CP-DR", "CP-NEWS"),
    )
    assert read_search_counts(live_dir / "web") == {"CP-DR": 0, "CP-NEWS": 0}

    # CP-NEWS cap is 12: 12 searches succeed, 13th is refused before network.
    mod_dir = live_dir / "mod_news"
    mod_dir.mkdir()
    news_tools = executor._init_module_tools(_cpnews_task(), mod_dir)
    for _ in range(12):
        res = news_tools.call("web_search", {"query": "Northbridge Holdings Ltd ratings"})
        assert res.startswith("<<<SEARCH "), res
    assert read_search_counts(live_dir / "web") == {"CP-DR": 0, "CP-NEWS": 12}
    assert len(net.post_requests) == 12
    thirteenth = news_tools.call("web_search", {"query": "Northbridge Holdings Ltd downgrade"})
    assert thirteenth.startswith("ERROR:") and "12" in thirteenth
    assert len(net.post_requests) == 12

    # Resume preserves counts (15/16 for CP-DR, 11/12 for CP-NEWS), allowing strictly 1 more each.
    resume_dir = tmp_path / "resume"
    budget = RunWebBudget(resume_dir / "web")
    init_search_counts(resume_dir, ("CP-DR", "CP-NEWS"), budget=budget)
    (resume_dir / "web" / "search_counts.json").write_text(
        json.dumps({"CP-DR": 15, "CP-NEWS": 11}) + "\n", encoding="utf-8"
    )
    resumed = HandoffExecutor(
        resume_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR", "CP-NEWS"),
    )
    assert read_search_counts(resume_dir / "web") == {"CP-DR": 15, "CP-NEWS": 11}
    r_news_dir = resume_dir / "r_news"
    r_news_dir.mkdir()
    r_news = resumed._init_module_tools(_cpnews_task(), r_news_dir)
    assert r_news.call("web_search", {"query": "Northbridge Holdings Ltd liquidity"}).startswith(
        "<<<SEARCH "
    )
    assert r_news.call("web_search", {"query": "Northbridge Holdings Ltd bond"}).startswith(
        "ERROR:"
    )
    assert read_search_counts(resume_dir / "web") == {"CP-DR": 15, "CP-NEWS": 12}

    # Deleting search_counts.json or the whole web/ directory on resume fails closed.
    (resume_dir / "web" / "search_counts.json").unlink()
    r_dr_dir = resume_dir / "r_dr"
    r_dr_dir.mkdir()
    with pytest.raises(ResearchError):
        resumed._init_module_tools(_cpdr_task(), r_dr_dir)
    before = len(net.post_requests)
    (resume_dir / "web" / "search_counts.json").write_text('{"CP-DR": 0}\n', encoding="utf-8")
    r_dr = resumed._init_module_tools(_cpdr_task(), r_dr_dir)
    (resume_dir / "web" / "search_counts.json").unlink()
    deleted_err = r_dr.call("web_search", {"query": "Northbridge Holdings Ltd"})
    assert deleted_err.startswith("ERROR:")
    assert len(net.post_requests) == before
    shutil.rmtree(resume_dir / "web")
    with pytest.raises(ResearchError):
        HandoffExecutor(
            resume_dir,
            adapter=CopilotFakeAdapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_lookup="on",
            host_web_search=True,
            lookup_cutoff=CUTOFF,
            lookup_runtime=rt,
            planned_modules=("CP-DR", "CP-NEWS"),
        )


def test_module_scoped_register_retained_and_web_issues_isolation(tmp_path: Path) -> None:
    sig_url = "https://ft.com/signal-only-story"
    sig_quote = "Northbridge credit facility update from signal story."
    sig_body = _article_html(sig_quote)[2]
    web_id = f"web-{hashlib.sha256(sig_body).hexdigest()[:12]}"

    net = FakePostNet(
        handler=lambda host, _path: (
            _tavily_hits(("FT Story", sig_url)) if host == "api.tavily.com" else ok(sig_body)
        )
    )
    rt = _runtime(
        net,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY},
        signal_search=lambda _q, _c, _l: [
            {
                "title": "Signal only",
                "source": "FT",
                "published_at": "2025-05-01",
                "summary": "Public news.",
                "link": sig_url,
                "source_kind": "news",
            }
        ],
    )
    live_dir = tmp_path / "live"
    ex = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR", "CP-NEWS"),
    )
    dr_dir, news_dir = live_dir / "m_dr", live_dir / "m_news"
    dr_dir.mkdir(parents=True)
    news_dir.mkdir(parents=True)

    dr_tools = ex._init_module_tools(_cpdr_task(), dr_dir)
    assert dr_tools.call("signal_search", {"query": "Northbridge"}).startswith("<<<SIGNAL_SEARCH ")
    assert dr_tools.call("fetch_page", {"url": sig_url}).startswith(f"<<<WEB id={web_id}")
    assert len(net.requests) == 1

    # CP-NEWS must not see CP-DR's retained page via _register_retained, cache, or web_issues.
    news_tools = ex._init_module_tools(_cpnews_task(), news_dir)
    assert web_id not in news_tools.sources
    assert web_id not in news_tools.web
    assert "not discovered in this run" in news_tools.call("fetch_page", {"url": sig_url})
    assert len(net.requests) == 1

    citing_dr_page = _handoff_doc(
        source_rows=f"| {web_id} | {sig_url} | FT | 2025-05-10 | Financial press |",
        findings=f'"{sig_quote}"\nBasis: {web_id}, page 1.',
    )
    rejected = news_tools.call("write_handoff", {"markdown": citing_dr_page})
    assert rejected.startswith("REJECTED") and web_id in rejected
    assert ex.web_issues(_cpnews_task(), citing_dr_page.encode("utf-8"))

    # After CP-NEWS independently discovers the URL, it reuses disk body & adds its own row.
    assert news_tools.call("web_search", {"query": "Northbridge Holdings Ltd credit"}).startswith(
        "<<<SEARCH "
    )
    assert news_tools.call("fetch_page", {"url": sig_url}).startswith(f"<<<WEB id={web_id}")
    rows = retained_rows(live_dir)
    assert [r.module for r in rows] == ["CP-DR", "CP-NEWS"]
    assert news_tools.call("write_handoff", {"markdown": citing_dr_page}) == "ACCEPTED"
    assert ex.web_issues(_cpnews_task(), citing_dr_page.encode("utf-8")) == ()


# 4. Part B3: Host-Constructed CP-NEWS Search & #430 5-Tool Preflight ----------------------------


def test_cpnews_host_constructed_search_and_430_five_tool_preflight(tmp_path: Path) -> None:
    tickers = json.dumps(
        {"0": {"cik_str": 320193, "ticker": "NBH", "title": "Northbridge"}}
    ).encode()
    subs = json.dumps(
        {
            "filings": {
                "recent": {
                    "form": ["10-K"],
                    "filingDate": ["2025-05-01"],
                    "accessionNumber": ["0000320193-25-000001"],
                }
            }
        }
    ).encode()
    facts = json.dumps(
        {
            "units": {
                "USD": [{"val": 100, "filed": "2025-05-01", "end": "2025-03-31", "form": "10-K"}]
            }
        }
    ).encode()
    efts = json.dumps({"hits": {"hits": []}}).encode()

    def handler(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if host == "api.tavily.com":
            return _tavily_hits(("NBH Rating", NEWS_URL))
        if host == "efts.sec.gov":
            return ok(efts, "application/json")
        if "company_tickers.json" in path:
            return ok(tickers, "application/json")
        if "/submissions/" in path:
            return ok(subs, "application/json")
        if "/api/xbrl/" in path:
            return ok(facts, "application/json")
        return _article_html("Public release.")

    net = FakePostNet(handler=handler)
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    live_dir = tmp_path / "live"
    ex = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=tmp_path / "ev",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-NEWS",),
    )
    mod_dir = live_dir / "mod"
    mod_dir.mkdir(parents=True)
    # Include a source with a private figure 7654321 and stem falcon_secret.
    tools = ex._init_module_tools(
        _cpnews_task(
            sources={
                "news_pack_view.json": _news_pack_bytes(),
                "falcon_secret.txt": b"Debt 7654321.",
            }
        ),
        mod_dir,
    )

    # Structural non-entry: private/unapproved query terms blocked before Tavily HTTP call.
    for bad_ws in (
        "Project Falcon lender-only memo",
        "Northbridge Holdings Ltd unapproved secret topic",
        "ratings downgrade",
    ):
        assert tools.call("web_search", {"query": bad_ws}).startswith("ERROR: QUERY_BLOCKED_LEAK:")
    assert net.post_requests == []

    # Approved issuer + pillar query succeeds with host-constructed query string.
    ok_ws = tools.call("web_search", {"query": "NBH ratings downgrade 2025"})
    assert ok_ws.startswith("<<<SEARCH ")
    ((host, method, path, body, _headers),) = net.post_requests
    assert (host, method, path) == ("api.tavily.com", "POST", "/search")
    assert body is not None
    request = json.loads(body)
    assert request["query"] == "Northbridge Holdings Ltd NBH ratings downgrade 2025"
    assert request["topic"] == "news"

    # #430 preflight blocks private stems/figures & display_only_url on ALL 5 tools.
    reqs_before = len(net.requests)
    for tool_name, args in (
        ("sec_company_search", {"query": "falcon_secret"}),
        ("sec_efts_search", {"query": "7654321"}),
        ("sec_filing_list", {"cik": "0007654321"}),
        ("sec_concept_facts", {"cik": "0007654321", "tag": "Revenues"}),
        ("sec_concept_facts", {"cik": "0000320193", "tag": "falcon_secret"}),
        ("fetch_page", {"url": PORTAL_URL}),
        ("fetch_page", {"url": f"https://{NEWS_HOST}/?fig=7654321"}),
    ):
        res = tools.call(tool_name, args)
        assert res.startswith("ERROR: QUERY_BLOCKED_LEAK:"), (tool_name, args, res)
    assert len(net.requests) == reqs_before

    # Positive controls across all 5 registered tools.
    assert tools.call("sec_company_search", {"query": "Northbridge"}).startswith("<<<WEB ")
    assert tools.call("sec_efts_search", {"query": "Northbridge Holdings Ltd"}).startswith(
        "<<<WEB "
    )
    assert tools.call("sec_filing_list", {"cik": "0000320193"}).startswith("<<<WEB ")
    assert tools.call("sec_concept_facts", {"cik": "0000320193", "tag": "Revenues"}).startswith(
        "<<<WEB "
    )
    assert tools.call("fetch_page", {"url": NEWS_URL}).startswith("<<<WEB id=")


# 5. Part B4: Parallel CP-DR + CP-NEWS (RunWebBudget, SecPacer, & Concurrency) -----------------


def test_parallel_cpdr_cpnews_shared_budget_and_sec_pacer(tmp_path: Path) -> None:
    clock_src = _LockedClock()
    tickers = json.dumps(
        {"0": {"cik_str": 320193, "ticker": "NBH", "title": "Northbridge"}}
    ).encode()
    subs = json.dumps(
        {
            "filings": {
                "recent": {
                    "form": ["10-K"],
                    "filingDate": ["2025-05-01"],
                    "accessionNumber": ["0000320193-25-000001"],
                }
            }
        }
    ).encode()

    def handler(host: str, path: str) -> tuple[int, dict[str, str], bytes]:
        if host.endswith("sec.gov"):
            clock_src.record_sec()
            if "company_tickers.json" in path:
                return ok(tickers, "application/json")
            return ok(subs, "application/json")
        if host == "api.tavily.com":
            return _tavily_hits(("News", NEWS_URL))
        return _article_html("Concurrent news body.")

    net = FakePostNet(handler=handler)
    rt = Runtime(
        resolver=net.resolver,
        connect=net.connect,
        clock=clock_src.clock,
        sleep=clock_src.sleep,
        now=lambda: NOW,
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY},
        signal_search=lambda _q, _c, _l: [],
        post_connect=net.post_connect,
    )
    dr_web_id = f"web-{hashlib.sha256(tickers).hexdigest()[:12]}"
    dr_row = (
        f"| {dr_web_id} | https://www.sec.gov/files/company_tickers.json "
        "| SEC | Undated | Issuer filing |"
    )
    dr_gaps = (
        f"Q1, Q2, Q3, Q4: searched external sources; {dr_web_id} states no date.\n"
        f"Basis: {dr_web_id}."
    )
    dr_md = _handoff_doc(
        source_rows=dr_row,
        findings="[Q1] [Q2] [Q3] [Q4] Searched SEC and news.",
        gaps=dr_gaps,
    )
    dr_adapter = CopilotFakeAdapter(
        _cturn(ToolCall("p1", "write_research_plan", _plan_payload(peer_targets=["PeerCo"]))),
        _cturn(ToolCall("s1", "web_search", {"query": "Northbridge Holdings Ltd covenant breach"})),
        _cturn(ToolCall("c1", "sec_company_search", {"query": "Northbridge"})),
        _cturn(ToolCall("r1", "read_pages", {"source_id": dr_web_id, "first": 1, "last": 1})),
        _cturn(ToolCall("w1", "write_handoff", {"markdown": dr_md})),
    )
    news_adapter = CopilotFakeAdapter(
        _cturn(ToolCall("s2", "web_search", {"query": "Northbridge Holdings Ltd ratings"})),
        _cturn(ToolCall("f2", "sec_filing_list", {"cik": "0000320193"})),
        _cturn(ToolCall("w2", "write_handoff", {"markdown": NORTHBRIDGE_MD})),
    )
    live_dir = tmp_path / "live"

    # Run both modules concurrently through a single HandoffExecutor sharing budget & SecPacer.
    dr_ex = HandoffExecutor(
        live_dir,
        adapter=dr_adapter,
        cap_usd=Decimal(20),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR", "CP-NEWS"),
    )

    # Use a shared executor with a routing adapter for true concurrent execution.
    class _RoutingAdapter(CopilotFakeAdapter):
        def complete(self, request: Any, **kw: Any) -> Any:
            ctx = json.loads(request.messages[1].text)
            target = dr_adapter if ctx["module_id"] == "CP-DR" else news_adapter
            return target.complete(request, **kw)

    dr_ex.adapter = _RoutingAdapter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_dr = pool.submit(dr_ex, _cpdr_task())
        f_news = pool.submit(dr_ex, _cpnews_task())
        out_dr = f_dr.result(timeout=10)
        out_news = f_news.result(timeout=10)

    assert b"Searched SEC and news" in out_dr
    assert b"Northbridge Holdings Ltd credit news reviewed" in out_news
    assert read_search_counts(live_dir / "web") == {"CP-DR": 1, "CP-NEWS": 1}
    assert len(clock_src.sec_starts) == 2
    assert clock_src.sec_starts[1] - clock_src.sec_starts[0] >= SEC_INTERVAL_S
    assert len(retained_rows(live_dir)) == 2
    assert {r.module for r in retained_rows(live_dir)} == {"CP-DR", "CP-NEWS"}


def test_parallel_cpdr_cpnews_run_web_budget_one_slot_race(tmp_path: Path) -> None:
    net = FakeNet(handler=lambda _h, _p: _article_html("Concurrent news body."))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    # Shared RunWebBudget enforces MAX_PAGES across concurrent CP-DR and CP-NEWS fetches.
    cap_dir = tmp_path / "cap_live"
    cap_ex = HandoffExecutor(
        cap_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR", "CP-NEWS"),
    )
    cap_ex._run_budget = RunWebBudget(cap_dir / "web", max_pages=1)
    dr_mod, news_mod = cap_dir / "m_dr", cap_dir / "m_news"
    dr_mod.mkdir(parents=True)
    news_mod.mkdir(parents=True)
    dr_t = cap_ex._init_module_tools(_cpdr_task(), dr_mod)
    news_t = cap_ex._init_module_tools(_cpnews_task(), news_mod)
    assert dr_t.lookup is not None and news_t.lookup is not None
    dr_t.lookup.record_discovered(["https://a.example/p1"])
    news_t.lookup.record_discovered(["https://b.example/p2"])
    barrier = threading.Barrier(2)

    def fetch_race(tools_obj: ModuleTools, url: str) -> str:
        barrier.wait(timeout=5)
        return tools_obj.call("fetch_page", {"url": url})

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1 = pool.submit(fetch_race, dr_t, "https://a.example/p1")
        r2 = pool.submit(fetch_race, news_t, "https://b.example/p2")
        replies = [r1.result(timeout=5), r2.result(timeout=5)]
    assert sum(r.startswith("<<<WEB id=") for r in replies) == 1
    assert sum(r.startswith("ERROR:") for r in replies) == 1
    assert len(retained_rows(cap_dir)) <= MAX_PAGES
    assert len(retained_rows(cap_dir)) == 1


# 6. Round 1 Hardening: S2.1a Schema, Forwarding, Counter Resume, ZWSP & Authority ------------


def test_real_s21a_news_pack_view_and_executor_forwarding(tmp_path: Path) -> None:
    s21a_view = {
        "schema": "news_pack_model_view/1",
        "window_label": "Trailing 1Y",
        "omitted_counts": {},
        "redacted_excerpt_counts": {},
        "items": [
            {
                "id": "news_pack:np-aaa111222333",
                "published_at": "2025-05-01T10:00:00Z",
                "source": "S&P Global Ratings Alert",
                "title": "Vendor desk note for Northbridge Holdings Ltd",
                "summary": "Vendor excerpt flags covenant headroom squeeze without numbers.",
            },
            {
                "id": "news_pack:rl-bbb444555666",
                "published_at": "2025-05-02T10:00:00Z",
                "source": "Run-local email (project_falcon_lender_memo.eml)",
                "title": "Project Falcon bilateral amendment draft",
                "summary": "Confidential lender fee letter bilateral amendment.",
            },
            {
                "id": "news_pack:np-ccc777888999",
                "published_at": "2025-05-03T10:00:00Z",
                "source": "Financial Times",
                "title": "CMA cleared Northbridge logistics disposal",
                "summary": "Public merger clearance announcement.",
            },
        ],
    }
    s21a_bytes = (json.dumps(s21a_view, sort_keys=True) + "\n").encode("utf-8")
    net = FakeNet(
        handler=lambda _h, _p: ok(json.dumps({"hits": {"hits": []}}).encode(), "application/json")
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    run_dir = tmp_path / "s21a_run"
    ex = HandoffExecutor(
        run_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-NEWS",),
        extra_protected_prose={"CP-NEWS": ("Extra sealed covenant bridge letter note",)},
        extra_protected_files={"CP-NEWS": ("sealed_side_letter.eml",)},
        issuer_aliases=("Northbridge Holdco",),
    )
    m_dir = run_dir / "m_s21a"
    m_dir.mkdir(parents=True)
    mt = ex._init_module_tools(_cpnews_task(sources={"news_pack_view.json": s21a_bytes}), m_dir)
    for tool_name, args in (
        ("sec_efts_search", {"query": "Project Falcon bilateral amendment draft"}),
        ("sec_efts_search", {"query": "project_falcon_lender_memo"}),
        ("sec_efts_search", {"query": "Vendor excerpt flags covenant headroom squeeze"}),
        ("sec_efts_search", {"query": "Extra sealed covenant bridge letter note"}),
        ("sec_efts_search", {"query": "sealed_side_letter"}),
    ):
        before = len(net.requests)
        reply = mt.call(tool_name, args)
        assert reply.startswith("ERROR: QUERY_BLOCKED_LEAK:"), (tool_name, args, reply)
        assert len(net.requests) == before
    public_ok = mt.call("sec_efts_search", {"query": "Northbridge Holdco 10-K"})
    assert not public_ok.startswith("ERROR: QUERY_BLOCKED_LEAK:"), public_ok


def test_planned_modules_none_deleted_search_counts_and_web_lookup_off_gate(tmp_path: Path) -> None:
    net = FakePostNet(handler=lambda _h, _p: _tavily_hits(("Hit", NEWS_URL)))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})

    # host_web_search=True with web_lookup="off" does not create search_counts.json.
    off_dir = tmp_path / "off_dir"
    HandoffExecutor(
        off_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="off",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR", "CP-NEWS"),
    )
    assert not (off_dir / "web" / "search_counts.json").exists()

    # planned_modules=None counter-only run fails closed if search_counts.json or web/ is deleted.
    no_plan_dir = tmp_path / "no_plan"
    ex1 = HandoffExecutor(
        no_plan_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    m1 = no_plan_dir / "m1"
    m1.mkdir(parents=True)
    mt1 = ex1._init_module_tools(_cpnews_task(sources={"news_pack_view.json": b"{}"}), m1)
    assert mt1.call("web_search", {"query": "Northbridge Holdings Ltd ratings"}).startswith(
        "<<<SEARCH "
    )
    assert not (no_plan_dir / "web" / "index.jsonl").exists()
    (no_plan_dir / "web" / "search_counts.json").unlink()
    ex2 = HandoffExecutor(
        no_plan_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    m2 = no_plan_dir / "m2"
    m2.mkdir(parents=True)
    with pytest.raises(ResearchError):
        ex2._init_module_tools(_cpnews_task(sources={"news_pack_view.json": b"{}"}), m2)
    shutil.rmtree(no_plan_dir / "web")
    ex3 = HandoffExecutor(
        no_plan_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    with pytest.raises(ResearchError):
        ex3._init_module_tools(_cpnews_task(sources={"news_pack_view.json": b"{}"}), m2)


def test_malformed_news_pack_view_and_zwsp_bypass_fail_closed(tmp_path: Path) -> None:
    net = FakeNet(
        handler=lambda _h, _p: ok(json.dumps({"hits": {"hits": []}}).encode(), "application/json")
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    run_dir = tmp_path / "malformed"
    ex = HandoffExecutor(
        run_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-NEWS",),
    )
    m_dir = run_dir / "m_bad"
    m_dir.mkdir(parents=True)
    bad_raw = (
        b'{"items":[{"source_kind":"run_local_email",'
        b'"title":"Project Falcon bilateral amendment draft"}'
    )
    mt_bad = ex._init_module_tools(_cpnews_task(sources={"news_pack_view.json": bad_raw}), m_dir)
    before = len(net.requests)
    assert mt_bad.call(
        "sec_efts_search", {"query": "Project Falcon bilateral amendment draft"}
    ).startswith("ERROR: QUERY_BLOCKED_LEAK:")
    assert len(net.requests) == before

    list_raw = b'[{"title":"Secret bridge facility details"}]'
    mt_list = ex._init_module_tools(_cpnews_task(sources={"news_pack_view.json": list_raw}), m_dir)
    assert mt_list.call("sec_efts_search", {"query": "Secret bridge facility details"}).startswith(
        "ERROR: QUERY_BLOCKED_LEAK:"
    )

    mt_zw = ModuleTools(
        _cpnews_task(sources={"news_pack_view.json": b"{}"}),
        m_dir,
        lambda _t, _r: (),
        lookup=WebLookup(RunScope(run_dir, CUTOFF, "CP-NEWS", frozenset({NEWS_HOST})), rt),
        lookup_dir=run_dir,
        extra_protected_prose=(
            "Project Falcon bilateral amendment draft",
            "secret bridge facility details",
        ),
        extra_protected_files=("project_falcon_lender_memo.eml",),
    )
    for tool_name, args in (
        (
            "sec_efts_search",
            {"query": "Project\u200bFalcon\u200bbilateral\u200bamendment\u200bdraft"},
        ),
        ("sec_efts_search", {"query": "project\u200bfalcon\u200blender\u200bmemo"}),
        (
            "fetch_page",
            {
                "url": f"https://{NEWS_HOST}/?q=secret%E2%80%8Bbridge%E2%80%8Bfacility%E2%80%8Bdetails"
            },
        ),
    ):
        before = len(net.requests)
        assert mt_zw.call(tool_name, args).startswith("ERROR: QUERY_BLOCKED_LEAK:")
        assert len(net.requests) == before


def test_cpnews_query_cutoff_pillar_tokens_and_allow_signal_search_default(tmp_path: Path) -> None:
    net = FakePostNet(handler=lambda _h, _p: _tavily_hits(("Hit", NEWS_URL)))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    run_dir = tmp_path / "defaults"
    run_dir.mkdir()
    mt_news = ModuleTools(
        _cpnews_task(sources={}),
        run_dir,
        lambda _t, _r: (),
        lookup=WebLookup(RunScope(run_dir, CUTOFF, "CP-NEWS"), rt),
        lookup_dir=run_dir,
        search_client=WebSearchClient(rt, CUTOFF, max_searches=12),
    )
    mt_dr = ModuleTools(
        _cpdr_task(sources={}),
        run_dir,
        lambda _t, _r: (),
        lookup=WebLookup(RunScope(run_dir, CUTOFF, "CP-DR"), rt),
        lookup_dir=run_dir,
    )
    assert mt_news.allow_signal_search is False
    assert mt_dr.allow_signal_search is True
    assert "not offered" in mt_news.call("signal_search", {"query": "Northbridge"})

    before = len(net.post_requests)
    assert mt_news.call("web_search", {"query": "Northbridge m a"}).startswith("ERROR:")
    assert mt_news.call("web_search", {"query": "Northbridge 2029-12-31"}).startswith("ERROR:")
    assert len(net.post_requests) == before
    assert mt_news.call("web_search", {"query": "Northbridge m&a 2025-05-01"}).startswith(
        "<<<SEARCH "
    )


@pytest.mark.parametrize("site", ["t_turn", "t_reply", "t_draft"])
def test_cpnews_signal_authority_t_turn_t_reply_t_draft(
    tmp_path: Path, site: str, monkeypatch: Any
) -> None:
    revoked = [False]

    def verifier(admitted: AdmittedSignalSet) -> None:
        if admitted.items and revoked[0]:
            raise SignalAuthorityRevoked("signal_ai_revoked")

    net = FakePostNet(handler=lambda _h, _p: _tavily_hits(("Public item", NEWS_URL)))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    turn_calls: list[int] = []

    def next_turn(_req: Any, idx: int) -> Any:
        turn_calls.append(idx)
        if site == "t_turn":
            raise AssertionError("adapter must not be invoked after T_turn revocation")
        if site == "t_reply" and idx == 0:
            revoked[0] = True
            return _cturn(ToolCall("w1", "write_handoff", {"markdown": NORTHBRIDGE_MD}))
        return _cturn(ToolCall("w1", "write_handoff", {"markdown": NORTHBRIDGE_MD}))

    class _DynamicAdapter(CopilotFakeAdapter):
        def complete(self, request: Any, **kw: Any) -> Any:
            reply = next_turn(request, kw["call_index"])
            if site == "t_reply":
                return AdapterReply(
                    "ok",
                    reply.turn,
                    b"SECRET_RAW_LEAK",
                    200,
                    None,
                    1.0,
                    1.0,
                    2.0,
                    usage=reply.usage,
                    billed_usd=reply.billed_usd,
                    message="SECRET_MSG_LEAK",
                )
            return reply

    adm = AdmittedSignalSet(
        "store-1",
        (AdmittedSignalItem(1, "news", "https://ft.com/rss", True, 1, 1),),
    )
    run_dir = tmp_path / f"auth_{site}"
    ex = HandoffExecutor(
        run_dir,
        adapter=_DynamicAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        events=run_dir / "events",
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-NEWS",),
        signal_authority_verifier=verifier,
        admitted_signal={"CP-NEWS": adm},
    )
    if site == "t_turn":
        orig_dispatch = ex._dispatch_look

        def revoking_dispatch(t: Any, call_id: str, turn_num: int) -> None:
            revoked[0] = True
            orig_dispatch(t, call_id, turn_num)

        monkeypatch.setattr(ex, "_dispatch_look", revoking_dispatch)
    elif site == "t_draft":
        orig_wh = ModuleTools.write_handoff

        def revoking_write(mt: ModuleTools, markdown: str) -> str:
            revoked[0] = True
            return orig_wh(mt, markdown)

        monkeypatch.setattr(ModuleTools, "write_handoff", revoking_write)

    with pytest.raises(SignalAuthorityRevoked, match="signal_ai_revoked"):
        ex(_cpnews_task(sources={"news_pack_view.json": b"{}"}))
    assert ex.budget.spent >= 0
    if site == "t_turn":
        events = read_events(run_dir / "events" / EVENTS)
        assert any(ev["event"] == "turn_not_sent" for ev in events)
        assert turn_calls == []
        return
    mod_dir = next((run_dir / "modules").iterdir())
    assert not (mod_dir / "1.draft.md").exists()
    if site == "t_reply":
        resp = json.loads((mod_dir / "0.response.json").read_text(encoding="utf-8"))
        calls_text = (run_dir / "calls.jsonl").read_text(encoding="utf-8")
        assert resp["kind"] == "revoked_after_dispatch"
        assert resp["error_class"] == "signal_authority_revoked"
        assert "turn" not in resp
        assert "revoked_after_dispatch" in calls_text
        assert "SECRET_RAW_LEAK" not in calls_text
        assert "SECRET_MSG_LEAK" not in calls_text
        assert not list((run_dir / "raw").glob("*"))


# 7. Round 2 Hardening: Lazy Accounting Stamp, Active Gate, Vendor Families & Truncated Files


def test_cp0_interrupted_planned_modules_none_resumes_and_post_search_delete_fails(
    tmp_path: Path,
) -> None:
    net = FakePostNet(handler=lambda _h, _p: _tavily_hits(("Public item", NEWS_URL)))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    live_dir = tmp_path / "cp0_resume"

    # Run 1 stops on CP-0 before CP-DR or CP-NEWS ever initialize search_counts.json.
    ex1 = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    cp0_task = replace(_cpdr_task(), module_id="CP-0")
    cp0_dir = live_dir / "m_cp0"
    cp0_dir.mkdir(parents=True)
    ex1._init_module_tools(cp0_task, cp0_dir)
    assert not (live_dir / "web").exists()

    # Run 2 resumes with planned_modules=None and initializes CP-DR cleanly.
    ex2 = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    cpdr_dir = live_dir / "m_cpdr"
    cpdr_dir.mkdir(parents=True)
    mt_dr = ex2._init_module_tools(_cpdr_task(), cpdr_dir)
    assert mt_dr.call("web_search", {"query": "Northbridge Holdings Ltd ratings"}).startswith(
        "<<<SEARCH "
    )
    assert (live_dir / "web" / "search_counts.json").exists()

    # Once search_counts.json was created, deleting web/ fails closed on Run 3.
    shutil.rmtree(live_dir / "web")
    ex3 = HandoffExecutor(
        live_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
    )
    with pytest.raises(ResearchError):
        ex3._init_module_tools(_cpnews_task(sources={"news_pack_view.json": b"{}"}), cpdr_dir)


def test_init_run_search_counts_active_gate_strictly_requires_lookup_and_host_web_search(
    tmp_path: Path,
) -> None:
    net = FakePostNet(handler=lambda _h, _p: _tavily_hits(("Hit", NEWS_URL)))
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})

    # (i) OpenAI web_search=True with web_lookup="off" does not create search_counts.json.
    openai_dir = tmp_path / "openai_off"
    HandoffExecutor(
        openai_dir,
        adapter=Adapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_search=True,
        host_web_search=False,
        web_lookup="off",
        planned_modules=("CP-DR",),
    )
    assert not (openai_dir / "web" / "search_counts.json").exists()
    HandoffExecutor(
        openai_dir,
        adapter=Adapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_search=True,
        host_web_search=False,
        web_lookup="off",
        planned_modules=("CP-DR",),
    )

    # (ii) web_lookup="on" + lookup_runtime without host search creates no search_counts.json.
    fetch_only_dir = tmp_path / "fetch_only"
    HandoffExecutor(
        fetch_only_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=False,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR",),
    )
    assert not (fetch_only_dir / "web" / "search_counts.json").exists()
    HandoffExecutor(
        fetch_only_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=False,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-DR",),
    )


def test_round2_news_pack_vendor_families_truncated_filename_and_attachment_override(
    tmp_path: Path,
) -> None:
    net = FakeNet(
        handler=lambda _h, _p: ok(json.dumps({"hits": {"hits": []}}).encode(), "application/json")
    )
    rt = _runtime(net, env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY})
    run_dir = tmp_path / "r2_pack"
    ex = HandoffExecutor(
        run_dir,
        adapter=CopilotFakeAdapter(),
        cap_usd=Decimal(10),
        check=lambda _t, _r: (),
        web_lookup="on",
        host_web_search=True,
        lookup_cutoff=CUTOFF,
        lookup_runtime=rt,
        planned_modules=("CP-NEWS",),
    )
    m_dir = run_dir / "m_r2"
    m_dir.mkdir(parents=True)

    # Truncated JSON still extracts Run-local email (<filename>) into _protected_files.
    trunc_raw = (
        b'{"items":[{"id":"news_pack:rl-123","source":"Run-local email (falcon.eml)",'
        b'"title":"Secret'
    )
    mt_trunc = ex._init_module_tools(
        _cpnews_task(sources={"news_pack_view.json": trunc_raw}), m_dir
    )
    assert "falcon.eml" in mt_trunc._protected_files
    assert mt_trunc.call("sec_efts_search", {"query": "falcon"}).startswith(
        "ERROR: QUERY_BLOCKED_LEAK:"
    )

    # Canonical vendor families from email_parsers.py are protected in news_pack_model_view/1.
    for pub in ("sp_global", "morgan_stanley", "bnp_paribas"):
        view = {
            "schema": "news_pack_model_view/1",
            "window_label": "Trailing 1Y",
            "omitted_counts": {},
            "redacted_excerpt_counts": {},
            "items": [
                {
                    "id": "news_pack:np-111",
                    "published_at": "2025-05-01T00:00:00Z",
                    "source": pub,
                    "title": f"Secret {pub} vendor covenant note",
                    "summary": "",
                }
            ],
        }
        mt_v = ex._init_module_tools(
            _cpnews_task(sources={"news_pack_view.json": json.dumps(view).encode()}), m_dir
        )
        assert mt_v.call(
            "sec_efts_search", {"query": f"Secret {pub} vendor covenant note"}
        ).startswith("ERROR: QUERY_BLOCKED_LEAK:")

    # run_local_attachments dicts cannot spoof source_kind to evade protection.
    attach_pack = {
        "schema": "news_pack_model_view/1",
        "items": [],
        "run_local_attachments": [
            {
                "source_kind": "news",
                "filename": "secret_side_memo.eml",
                "title": "Secret attachment bridge note",
            }
        ],
    }
    mt_att = ex._init_module_tools(
        _cpnews_task(sources={"news_pack_view.json": json.dumps(attach_pack).encode()}), m_dir
    )
    assert mt_att.call("sec_efts_search", {"query": "secret_side_memo"}).startswith(
        "ERROR: QUERY_BLOCKED_LEAK:"
    )
    assert mt_att.call("sec_efts_search", {"query": "Secret attachment bridge note"}).startswith(
        "ERROR: QUERY_BLOCKED_LEAK:"
    )


def test_round3_f1_loop_json_resume_with_auth_and_effort_by_module(tmp_path: Path) -> None:
    class _AuthedCopilotAdapter(CopilotFakeAdapter):
        auth = "token"

    rt = _runtime(
        FakePostNet(handler=lambda _h, _p: _tavily_hits(("Public item", NEWS_URL))),
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY},
    )

    def executor(live: Path, planned: tuple[str, ...] | None) -> HandoffExecutor:
        return HandoffExecutor(
            live,
            adapter=_AuthedCopilotAdapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_lookup="on",
            host_web_search=True,
            lookup_cutoff=CUTOFF,
            lookup_runtime=rt,
            planned_modules=planned,
            effort_by_module={"CP-1A": "high"},
        )

    marker = ("web_search_accounting", "search_counts/1")
    for planned in (("CP-DR", "CP-NEWS"), None):
        live = tmp_path / ("planned" if planned else "lazy")
        mod = live / "module"
        mod.mkdir(parents=True)
        ex = executor(live, planned)
        if planned:
            mt = ex._init_module_tools(_cpnews_task(), mod)
            reply = mt.call("web_search", {"query": "Northbridge Holdings Ltd ratings"})
            assert reply.startswith("<<<SEARCH ")
        else:
            ex._init_module_tools(_cpdr_task(), mod)
        loop = live / "loop.json"
        original = loop.read_bytes()
        assert list(json.loads(original).items())[-1] == marker
        resumed = executor(live, planned)
        assert loop.read_bytes() == original
        if planned:
            assert read_search_counts(live / "web") == {"CP-DR": 0, "CP-NEWS": 1}
            (live / "web" / "search_counts.json").unlink()
            with pytest.raises(ResearchError):
                executor(live, planned)
        else:
            shutil.rmtree(live / "web")
            with pytest.raises(ResearchError):
                resumed._init_module_tools(_cpdr_task(), mod)


def test_round3_f2_fetch_only_and_legacy_index_resume_without_identity_mismatch(
    tmp_path: Path,
) -> None:
    class _AuthedCopilotAdapter(CopilotFakeAdapter):
        auth = "token"

    rt = _runtime(
        FakeNet(handler=lambda _h, _p: _article_html("Public disposal.")),
        env={UA_ENV: UA_VALUE, SEARCH_API_KEY_ENV: TAVILY_KEY},
    )

    def executor(live: Path, host_search: bool, planned: tuple[str, ...] | None) -> HandoffExecutor:
        return HandoffExecutor(
            live,
            adapter=_AuthedCopilotAdapter(),
            cap_usd=Decimal(10),
            check=lambda _t, _r: (),
            web_lookup="on",
            host_web_search=host_search,
            web_hosts=(NEWS_HOST,),
            lookup_cutoff=CUTOFF,
            lookup_runtime=rt,
            planned_modules=planned,
        )

    fetch = tmp_path / "fetch"
    fetch_mod = fetch / "module"
    fetch_mod.mkdir(parents=True)
    mt = executor(fetch, False, ("CP-DR",))._init_module_tools(_cpdr_task(), fetch_mod)
    assert mt.call("fetch_page", {"url": NEWS_URL}).startswith("<<<WEB id=")
    index = fetch / "web" / "index.jsonl"
    assert index.is_file()
    executor(fetch, False, ("CP-DR",))
    assert "web_search_accounting" not in json.loads((fetch / "loop.json").read_bytes())
    assert not (fetch / "web" / "search_counts.json").exists()

    for planned in (("CP-DR",), None):
        live = tmp_path / ("legacy_planned" if planned else "legacy_lazy")
        executor(live, True, None)
        shutil.copytree(index.parent, live / "web")
        loop = live / "loop.json"
        counts = live / "web" / "search_counts.json"
        assert "web_search_accounting" not in json.loads(loop.read_bytes())
        mod = live / "module"
        mod.mkdir()
        executor(live, True, planned)._init_module_tools(_cpdr_task(), mod)
        assert read_search_counts(live / "web") == {"CP-DR": 0}
        assert json.loads(loop.read_bytes())["web_search_accounting"] == "search_counts/1"
        counts.unlink()
        with pytest.raises(ResearchError):
            executor(live, True, planned)._init_module_tools(_cpdr_task(), mod)


def test_round3_f3_mark_web_search_accounting_durability_and_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ex = HandoffExecutor(
        tmp_path, adapter=CopilotFakeAdapter(), cap_usd=Decimal(10), check=lambda _t, _r: ()
    )
    loop = tmp_path / "loop.json"
    backup = loop.rename(tmp_path / "loop.bak")
    loop.symlink_to(backup)
    with pytest.raises(ResearchError, match="symlink"):
        ex._mark_web_search_accounting()
    assert ex._search_counts_initialized is False
    loop.unlink()
    backup.rename(loop)
    original = loop.read_bytes()

    def fail_sync(_path: Path) -> None:
        raise OSError("fsync failed")

    with monkeypatch.context() as patch:
        patch.setattr("deploy_workflow.model.handoff.fsync_directory", fail_sync)
        with pytest.raises(OSError, match="fsync failed"):
            ex._mark_web_search_accounting()
    assert not list(tmp_path.glob(".loop-acct-*"))
    assert ex._search_counts_initialized is False

    loop.write_bytes(original)
    synced: list[Path] = []
    marker = ("web_search_accounting", "search_counts/1")

    def sync(path: Path) -> None:
        assert ex._search_counts_initialized is False
        assert list(json.loads(loop.read_bytes()).items())[-1] == marker
        fsync_directory(path)
        synced.append(path)

    monkeypatch.setattr("deploy_workflow.model.handoff.fsync_directory", sync)
    ex._mark_web_search_accounting()
    assert synced == [tmp_path]
    assert ex._search_counts_initialized is True


def test_round3_f4_protect_raw_news_pack_text_linear_and_correct() -> None:
    prose: list[str] = []
    files: list[str] = []
    line = r'"Secret \"Falcon\" memo" "Vendor path\\" "abcde" "source_kind"'
    _protect_raw_news_pack_text(line, prose, files)
    assert prose == [line, r"Secret \"Falcon\" memo", r"Vendor path\\"]
    for unclosed in ('"', '"Run-local email ('):
        prose, files = [], []
        text = unclosed + '\n"Public note" "Run-local email (falcon.eml)"'
        _protect_raw_news_pack_text(text, prose, files)
        assert "Public note" in prose
        assert files == ["falcon.eml"]

    for raw in ('"' + r"\"" * 20_000, "Run-local email (" * 20_000):
        start = perf_counter()
        _protect_raw_news_pack_text(raw, [], [])
        assert perf_counter() - start < 0.5


@pytest.mark.parametrize(
    ("preset", "start_date"),
    [
        ("3M", "2026-09-01"),
        ("1Y", "2025-12-01"),
    ],
)
def test_cpnews_web_search_sends_approved_news_pack_window(
    tmp_path: Path, preset: str, start_date: str
) -> None:
    from datetime import date

    from test_run_start_news_pack import AS_OF, ENT

    from deploy_workflow.intel import news_pack as np

    preview = np.preview_news_pack(None, ENT, AS_OF, preset)
    view = np.build_news_pack_model_view(np.build_sealed_news_pack(preview), signal_root=None)
    news = _cpnews_task(sources={"news_pack_view.json": view.view_bytes})
    news = replace(news, run=news.run.model_copy(update={"as_of": AS_OF}))
    net = FakePostNet(handler=lambda _host, _path: _tavily_hits())
    runtime = _runtime(net, env={SEARCH_API_KEY_ENV: TAVILY_KEY})
    cutoff = date(2026, 12, 1)
    client = WebSearchClient(runtime, cutoff)
    lookup = WebLookup(RunScope(tmp_path, cutoff, "CP-NEWS"), runtime)
    init_search_counts(tmp_path, ("CP-NEWS",))
    tools = ModuleTools(
        news,
        tmp_path,
        lambda _t, _r: (),
        None,
        search_client=client,
        lookup=lookup,
        lookup_dir=tmp_path,
    )
    assert tools.web_search("NBH ratings downgrade").startswith("<<<SEARCH ")
    (request,) = net.post_requests
    assert request[3] is not None
    body = json.loads(request[3])
    assert (body["start_date"], body["end_date"]) == (start_date, "2026-12-01")
    assert read_search_counts(tmp_path / "web") == {"CP-NEWS": 1}
