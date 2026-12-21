"""Verifier-owned tests for S2.3a: CP-NEWS registration and Golden Handoff real-checker proof."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from test_cpdr_two_pass import CopilotFakeAdapter
from test_cpdr_websearch import FakePostNet, TAVILY_KEY, _runtime
from test_handoff_cpnews_web_budget import _tavily_hits
from test_handoff_loop import turn

from deploy_vii import registry
from deploy_vii.contracts import (
    MODULE_ESTIMATE_USD,
    PATHWAY_MODULES,
    ModuleEstimate,
    PathwayId,
    Run,
)
from deploy_vii.report_view import MODULE_FAMILY, family_color
from deploy_workflow import credit_os_chips, method_specs
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.handoff_delivery import MarkdownLayout, MarkdownRoute
from deploy_workflow.model.handoff import HandoffExecutor, web_source_issues
from deploy_workflow.model.turn import ToolCall
from deploy_workflow.owners import (
    cpos_custom,
    cpos_launch_host,
    cpos_launch_methods,
)
from deploy_workflow.owners.cpos_launch import checker, custom_owned_modules
from deploy_workflow.owners.cpos_launch_prompts import READER_METADATA_PIN
from deploy_workflow.owners.cpos_launch_tables import EVENT_LANES, OWNER_TABLES, chart_issues
from deploy_workflow.prose_checks import (
    figure_issues,
    gap_severity_issues,
    lead_issues,
    prose_issues,
)
from deploy_workflow.research import weblookup

ROOT = Path(__file__).resolve().parents[1]

NEWS_PACK_VIEW_BYTES = (
    b'{"as_of":"2026-12-01","issuer":"Northbridge Holdings Ltd","items":[{"id":"np-001",'
    b'"published_at":"2026-11-18T14:00:00Z","source":"S&P Global Ratings Alert",'
    b'"summary":"S&P downgraded Northbridge Holdings Ltd to B+ from BB- with a Negative outlook '
    b"citing weaker free cash flow conversion and rising refinancing costs ahead of the upcoming "
    b'maturity wall.","title":"Northbridge Holdings Ltd downgraded to B+ from BB-, outlook '
    b'Negative"},{"id":"np-002","published_at":"2026-11-24T09:30:00Z","source":"LevFinInsights",'
    b'"summary":"Northbridge Holdings Ltd launched an amend-and-extend of its EUR 450 million '
    b'term loan B at a wider margin; lender commitment deadline is 2026-12-18.",'
    b'"title":"Northbridge launches EUR 450 million TLB amend-and-extend; commitments due '
    b'18 Dec"}],"omitted_counts":{"vendor_ai_disabled":1},"schema":"news_pack_model_view/1",'
    b'"window_label":"Trailing 1Y"}\n'
)
NEWS_PACK_VIEW_SHA256 = "cbc64841037b058eb13a27a3be04baa69b63a464360b6da432b481384cfdf6d2"

WEB_PAGE_BODY = (
    "Competition and Markets Authority Phase 1 clearance of Northbridge UK logistics disposal "
    "on 2026-10-09."
)
WEB_PAGE_SHA256 = "4b753bc16daf8ab0457d5dec4bd5a7bdc051fc61a301273b595c1b6ce51bcccb"
WEB_PAGE_URL = "https://www.gov.uk/cma-cases/northbridge-logistics-disposal"

GOLDEN_CP_NEWS_HANDOFF = (
    "## Request\n"
    "Issuer: Northbridge Holdings Ltd · As-of: 2026-12-01 · "
    "Approved window: Trailing 1Y (2025-12-01 to 2026-12-01)\n"
    "\n"
    "## Sources\n"
    "| Source ID | Source type | Date | Description | SHA-256 / Location |\n"
    "|---|---|---|---|---|\n"
    "| `news_pack_view.json` | Approved News Pack | 2026-12-01 | "
    "Approved News Pack model view for Northbridge Holdings Ltd "
    "(`news_pack:np-001`, `news_pack:np-002`; 1 additional matched vendor item "
    "omitted with AI permission disabled) | "
    "`cbc64841037b058eb13a27a3be04baa69b63a464360b6da432b481384cfdf6d2` |\n"
    "| `web-4b753bc16daf` | Regulator or official | 2026-10-09 | "
    "Competition and Markets Authority Phase 1 clearance of Northbridge "
    "UK logistics disposal | "
    "https://www.gov.uk/cma-cases/northbridge-logistics-disposal |\n"
    "\n"
    "## Findings\n"
    "\n"
    "### Bottom line\n"
    "Lead: Credit trajectory weakened as S&P cut ratings to B+ amid rising "
    "refinancing costs.\n"
    "Credit trajectory has weakened over the trailing year as S&P lowered "
    "Northbridge to B+ with a negative outlook citing weaker free cash flow "
    "conversion and rising refinancing costs ahead of its upcoming maturity "
    "wall.\n"
    "Basis: news_pack:np-001; news_pack:np-002.\n"
    "\n"
    "### Key findings\n"
    "- Lead: S&P lowered Northbridge to B+ with a negative outlook in November.\n"
    "  Rating pressure accelerated in November when S&P lowered Northbridge to "
    "B+ with a negative outlook on weaker free cash flow conversion.\n"
    "  Basis: news_pack:np-001.\n"
    "- Lead: Management launched an amend-and-extend on the EUR 450 million "
    "term loan B.\n"
    "  Management launched an amend-and-extend of the EUR 450 million term "
    "loan B at a wider margin with lender commitments due in December, which "
    "would address near-term refinancing pressure if completed.\n"
    "  Basis: news_pack:np-002.\n"
    "- Lead: UK competition regulators cleared Northbridge's UK logistics "
    "disposal in Phase 1.\n"
    "  The Competition and Markets Authority granted Phase 1 clearance of "
    "Northbridge's UK logistics disposal in October, clearing UK merger control "
    "without a Phase 2 review.\n"
    "  Basis: web-4b753bc16daf.\n"
    "\n"
    "### Contrary evidence and what would change the view\n"
    "Lead: Closing the EUR 450 million extension and cleared UK disposal could "
    "ease near-term pressure.\n"
    "Completing the EUR 450 million amend-and-extend alongside execution of "
    "the CMA-cleared UK logistics disposal could reduce near-term refinancing "
    "pressure and support rating stability.\n"
    "Basis: news_pack:np-002; web-4b753bc16daf.\n"
    "\n"
    "### Limitations\n"
    "- Lead: Disabled vendor AI permission omitted one matched story of "
    "undisclosed subject.\n"
    "  One matched vendor story in the approved news pack was omitted because "
    "firm AI permission was disabled, leaving its content and credit relevance "
    "unobserved.\n"
    "\n"
    "### Credit event timeline\n"
    "| Date | Pillar | Event | Direction | Corroboration | Source |\n"
    "|---|---|---|---|---|---|\n"
    "| 2026-11-24 | Capital structure & LME | Launched EUR 450 million term "
    "loan B amend-and-extend | Mixed | Single vendor | news_pack:np-002 |\n"
    "| 2026-11-18 | Ratings | S&P downgraded Northbridge Holdings Ltd to B+ "
    "from BB-, outlook Negative | Negative | Rating agency | "
    "news_pack:np-001 |\n"
    "| 2026-10-09 | Regulatory & litigation | CMA granted Phase 1 clearance "
    "on Northbridge UK logistics disposal | Positive | Primary regulator | "
    "web-4b753bc16daf |\n"
    "\n"
    "### Events: Issuer news catalysts\n"
    "| Event date | Date precision | Published | Event | Status | Source | "
    "Credit relevance |\n"
    "|---|---|---|---|---|---|---|\n"
    "| 2026-12-18 | day | 2026-11-24 | EUR 450 million term loan B "
    "amend-and-extend commitment deadline | Scheduled — Lender commitment "
    "deadline for extension | news_pack:np-002 | Wall |\n"
    "\n"
    "### Source coverage and gaps\n"
    "| Lane | Status | Admitted items | Notes |\n"
    "|---|---|---|---|\n"
    "| Approved news pack | Searched | 2 | Trailing 1Y through 2026-12-01 "
    "(3 matched: 2 admitted [`news_pack:np-001`, `news_pack:np-002`], "
    "1 matched vendor item withheld with AI permission disabled) |\n"
    "| Public web search | Searched | 1 | 1 of 12 searches used; "
    "1 retained page (`web-4b753bc16daf`) |\n"
    "\n"
    "## Calculations\n"
    "None — narrative and event synthesis only.\n"
    "\n"
    "## Gaps\n"
    "| Severity | Gap | Impact |\n"
    "|---|---|---|\n"
    "| Minor | No Moody's or Fitch rating action appeared in the admitted news "
    "sources for the approved window (one vendor item withheld by AI policy) | "
    "Rating view rests on the admitted S&P action alone |\n"
    "\n"
    "## Next module\n"
    "Optional input to CP-2, CP-2H, CP-3C, CP-5, CP-6, and CP-8.\n"
)


def test_golden_cp_news_handoff_passes_all_real_checkers(tmp_path: Path) -> None:
    assert hashlib.sha256(NEWS_PACK_VIEW_BYTES).hexdigest() == NEWS_PACK_VIEW_SHA256
    assert hashlib.sha256(WEB_PAGE_BODY.encode("utf-8")).hexdigest() == WEB_PAGE_SHA256

    run = Run(
        run_id="northbridge-2026-12-01-credit_snapshot",
        issuer_id="northbridge-holdings-ltd",
        issuer_name="Northbridge Holdings Ltd",
        as_of=date(2026, 12, 1),
        case_kind="public",
        pathway="credit_snapshot",
        requested_modules=PATHWAY_MODULES["credit_snapshot"],
    )
    layout = MarkdownLayout(
        title="Northbridge Holdings Ltd — Full credit assessment",
        scope="Full credit assessment for Northbridge Holdings Ltd as of 2026-12-01.",
        blocks=("key-findings",),
        routes=(
            MarkdownRoute(
                module_id="CP-2",
                heading="Key findings",
                kind="prose",
                block_id="key-findings",
            ),
        ),
        front=(),
        issuer_aliases=(),
    )
    instructions = (
        f"Issuer news task.\n\n{READER_METADATA_PIN}.\n\n"
        f"{method_specs.METHOD_MARK}{method_specs.method_text('CP-NEWS')}\n"
    ).encode()
    task = HandoffTask(
        run=run,
        module_id="CP-NEWS",
        instructions=instructions,
        sources=MappingProxyType({"news_pack_view.json": NEWS_PACK_VIEW_BYTES}),
        handoffs=MappingProxyType({}),
        attempt=1,
        feedback=(),
    )

    assert checker(layout)(task, GOLDEN_CP_NEWS_HANDOFF.encode()) == ()
    for original, replacement, expected in (
        ("### Credit event timeline", "", "Credit event timeline"),
        ("### Source coverage and gaps", "### Other coverage", "Source coverage and gaps"),
        ("news_pack:np-002", "news_pack:np-777", "news_pack:np-777"),
    ):
        assert original in GOLDEN_CP_NEWS_HANDOFF
        changed = GOLDEN_CP_NEWS_HANDOFF.replace(original, replacement)
        assert any(expected in issue for issue in checker(layout)(task, changed.encode()))
    unassessable = GOLDEN_CP_NEWS_HANDOFF.replace(
        "\nCredit trajectory has weakened", "\nNot assessable: Credit trajectory has weakened", 1
    ).replace("### Source coverage and gaps", "### Coverage")
    assert checker(layout)(task, unassessable.encode()) == ()
    blocked_invented = unassessable.replace(
        "Basis: news_pack:np-001; news_pack:np-002.", "Basis: news_pack:np-777.", 1
    )
    issuer_only = replace(
        task, sources=MappingProxyType({"clearance.html": WEB_PAGE_BODY.encode()})
    )
    without_pack = re.sub(r"news_pack:np-00[12]", "clearance.html", GOLDEN_CP_NEWS_HANDOFF)
    without_pack = without_pack.replace(NEWS_PACK_VIEW_SHA256, WEB_PAGE_SHA256).replace(
        "news_pack_view.json", "clearance.html"
    )
    assert checker(layout)(issuer_only, without_pack.encode()) == ()
    invented = without_pack.replace(
        "Basis: clearance.html; clearance.html.", "Basis: news_pack:np-777.", 1
    )
    assert "news_pack:np-777" in blocked_invented and "news_pack:np-777" in invented
    issues = (
        checker(layout)(task, blocked_invented.encode()),
        checker(layout)(issuer_only, invented.encode()),
    )
    assert all(any("news_pack:np-777" in issue for issue in result) for result in issues), issues
    assert prose_issues(GOLDEN_CP_NEWS_HANDOFF) == ()
    assert lead_issues("CP-NEWS", GOLDEN_CP_NEWS_HANDOFF) == ()
    assert figure_issues(GOLDEN_CP_NEWS_HANDOFF) == ()
    assert gap_severity_issues("CP-NEWS", GOLDEN_CP_NEWS_HANDOFF) == ()
    assert web_source_issues(GOLDEN_CP_NEWS_HANDOFF) == []

    retained = weblookup.Retained(
        source_id="web-4b753bc16daf",
        url=WEB_PAGE_URL,
        final_url=WEB_PAGE_URL,
        fetched_at="2026-12-01T10:00:00Z",
        sha256=WEB_PAGE_SHA256,
        bytes=len(WEB_PAGE_BODY.encode("utf-8")),
        content_type="text/html",
        page_date="2026-10-09",
        page_date_source="meta",
        cutoff="2026-12-01",
        status="usable",
        tool="fetch_page",
        module="CP-NEWS",
    )
    assert (
        weblookup.web_handoff_issues(
            GOLDEN_CP_NEWS_HANDOFF,
            {"web-4b753bc16daf": (retained, WEB_PAGE_BODY)},
        )
        == []
    )

    # The frozen capture has a separately recorded date, outside its hashed body.
    budget = weblookup.RunWebBudget(tmp_path / "web")
    reservation = budget.reserve("CP-NEWS", WEB_PAGE_URL)
    assert not isinstance(reservation, weblookup.Refused)
    budget.commit_retained(
        reservation, body_name=f"{WEB_PAGE_SHA256}.html", body=WEB_PAGE_BODY.encode(), item=retained
    )
    network = FakePostNet(handler=lambda _host, _: _tavily_hits(("Clearance", WEB_PAGE_URL)))
    calls = (
        ToolCall("search", "web_search", {"query": "Northbridge"}),
        ToolCall("page", "read_pages", {"source_id": retained.source_id, "first": 1, "last": 1}),
        ToolCall("write", "write_handoff", {"markdown": GOLDEN_CP_NEWS_HANDOFF}),
    )
    executor = HandoffExecutor(
        tmp_path,
        adapter=CopilotFakeAdapter(*(replace(turn(c), billed_usd=Decimal(0)) for c in calls)),
        cap_usd=Decimal(20),
        check=checker(layout),
        web_lookup="on",
        host_web_search=True,
        lookup_runtime=_runtime(network, env={"CREDIT_OS_SEARCH_API_KEY": TAVILY_KEY}),
        planned_modules=("CP-NEWS",),
    )
    assert executor(task) == GOLDEN_CP_NEWS_HANDOFF.encode()
    assert executor.budget.spent == 0 and len(network.post_requests) == 1 and not network.requests
    assert weblookup.read_search_counts(tmp_path / "web") == {"CP-NEWS": 1}
    [tool_log] = tmp_path.glob("modules/*/2.tools.json")
    assert json.loads(tool_log.read_bytes())[0]["text"] == "ACCEPTED"
    assert WEB_PAGE_BODY in json.loads(tool_log.with_name("1.tools.json").read_text())[0]["text"]
    assert not list(tmp_path.rglob("depth_pushback.*"))


ZERO_EVENTS = (
    "### Events: Issuer news catalysts\n\n"
    "| Event date | Date precision | Published | Event | Status | Source | Credit relevance |\n"
    "|---|---|---|---|---|---|---|\n"
    "| Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
    "Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
    "Not supplied: no dated catalysts | Not supplied: no dated catalysts | "
    "Not supplied: no dated catalysts |\n"
)


def test_cp_news_zero_catalyst_stated_gap_events_table_passes() -> None:
    events_spec = next(
        t for t in OWNER_TABLES["CP-NEWS"] if t.heading == "Events: Issuer news catalysts"
    )
    assert chart_issues(ZERO_EVENTS, events_spec) == ()


def test_cp_news_pathway_membership_and_dependencies() -> None:
    presets_with_cpdr: tuple[PathwayId, ...] = (
        "lite_credit_assessment",
        "credit_snapshot",
        "deep_credit_assessment",
        "earnings_update",
        "relative_value",
        "covenant_refinancing",
        "distressed_restructuring",
        "portfolio_decision",
        "credit_screening",
    )
    for pathway in presets_with_cpdr:
        modules = PATHWAY_MODULES[pathway]
        assert "CP-NEWS" in modules, pathway
        assert modules.index("CP-NEWS") == modules.index("CP-DR") + 1, pathway
    assert PATHWAY_MODULES["custom"] == ("CP-0", "CP-1")
    assert "CP-NEWS" not in PATHWAY_MODULES["short_snapshot"]

    entry = next(m for m in registry.modules() if m.module_id == "CP-NEWS")
    assert entry.title == "Issuer news"
    assert entry.required == ("CP-0", "CP-1")
    assert entry.optional == ()
    assert entry.table_ids == ()
    for consumer in ("CP-2", "CP-2H", "CP-3C", "CP-5", "CP-6", "CP-8"):
        consumer_entry = next(m for m in registry.modules() if m.module_id == consumer)
        assert "CP-NEWS" in consumer_entry.optional, consumer
    assert MODULE_FAMILY["CP-NEWS"] == "market"
    assert family_color("CP-NEWS") == "#7A3DB8"


def test_cp_news_ruled_custom_pricing_and_estimates() -> None:
    assert MODULE_ESTIMATE_USD["CP-NEWS"] == ModuleEstimate(
        Decimal("0.51"), Decimal("0.67"), measured=False
    )
    hold = Decimal("7.17")
    news_only = cpos_custom.complete(["CP-NEWS"], owned=custom_owned_modules())
    assert news_only.modules == ("CP-0", "CP-1", "CP-NEWS")
    news_est = cpos_custom.estimate(news_only, compared=False, high=frozenset(), hold=hold)
    assert news_est.total == Decimal("1.22")
    assert news_est.cap == 9

    both = cpos_custom.complete(["CP-DR", "CP-NEWS"], owned=custom_owned_modules())
    assert both.modules == ("CP-0", "CP-1", "CP-DR", "CP-NEWS")
    both_est = cpos_custom.estimate(both, compared=False, high=frozenset({"CP-NEWS"}), hold=hold)
    assert both_est.total == Decimal("1.66")
    assert both_est.cap == 9


def test_cp_news_methods_lanes_chips_manifest_and_host_mode() -> None:
    sections = cpos_launch_methods.methods_for("CP-NEWS")
    assert "docs/reuse/selected-methods/skills/cp-news-issuer-news/SKILL.md" in sections
    for reader_section in cpos_launch_methods.READER_LAYER:
        assert reader_section in sections
    assert "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md § CP-NEWS" in sections
    assert [name for name, _ in method_specs.method_sections("CP-NEWS")] == list(sections)
    assert "CP-NEWS Issuer News" in method_specs.method_text("CP-NEWS")

    assert EVENT_LANES["CP-NEWS"][0] == "Issuer news catalysts"
    assert credit_os_chips.MODULE_NAMES["CP-NEWS"] == "Issuer news"

    api_text = (ROOT / "web/src/pages/connected/api.ts").read_text(encoding="utf-8")
    names_block = re.search(r"const MODULE_NAMES\b.*?\n\};\n", api_text, re.DOTALL)
    assert names_block is not None
    assert '"CP-NEWS": "Issuer news"' in names_block.group(0)

    manifest = json.loads(
        (ROOT / "docs/reuse/selected-methods/manifest.json").read_text(encoding="utf-8")
    )
    by_path = {entry["archive_path"]: entry for entry in manifest["files"]}
    for rel in (
        "docs/reuse/selected-methods/skills/cp-news-issuer-news/SKILL.md",
        "docs/reuse/selected-methods/CPOS_REGISTER_SCOPE.md",
    ):
        assert by_path[rel]["sha256"] == hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()

    assert cpos_launch_host.expand_modules(["CP-0", "CP-1", "CP-NEWS"]) == (
        "CP-0",
        "CP-1",
        "CP-NEWS",
    )
