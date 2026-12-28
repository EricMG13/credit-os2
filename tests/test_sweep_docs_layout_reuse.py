"""Layout briefs name the components and modules the pages actually use (DOCS-Q-004).

Oracles: web/src/pages/connected/report/Evidence.tsx (four tabs), the components each page imports,
src/deploy_workflow/module_display_names.py, web/src/pages/connected/report/stages.ts and F-5
(the coverage and start-run design-grill ruling). Expected strings are literals.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "docs" / "design"
LAYOUT = DESIGN / "layout"


def _layout(name: str) -> str:
    return (LAYOUT / name).read_text(encoding="utf-8")


def _row(text: str, prefix: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(prefix))


def test_evidence_brief_names_the_four_tabs() -> None:
    text = _layout("evidence.md")
    assert "Provide separate views for gaps, checks and record" not in text
    assert "Provide four views: Trust, Find a figure, What's missing and Audit." in text
    coverage = (DESIGN / "react-module-coverage.md").read_text(encoding="utf-8")
    row = _row(coverage, "| Evidence |")
    assert "Five tabs" not in row
    assert "all five" not in row
    assert "Four tabs: Trust, Find a figure, What's missing and Audit" in row
    for phrase in (
        "Module-written tables and registers remain unchanged and exact",
        "in the inspector, Trace or Record",
        "Run internals (calls, timings and instructions) live under Record",
        "Handoff downloads remain available there",
    ):
        assert phrase in row


def test_reuse_lists_name_real_components() -> None:
    changes = _layout("changes.md")
    assert "`DumbbellChart` (`web/src/components/chart/DumbbellChart.tsx`)" not in changes
    for name in ("MeasureList", "ModuleMatrix", "MaturityPair", "RunTrajectory", "PassageTile"):
        assert f"`{name}`" in changes
    calendar = _layout("calendar.md")
    assert "`Timeline`" not in calendar
    assert "`ChartWithTable`" not in calendar
    for name in ("EventAxis", "SlideoutMenu", "calendarRows", "Well"):
        assert f"`{name}`" in calendar
    forecast = _layout("forecast.md")
    assert "`PathChart`" not in forecast
    assert "`ChartWithTable`" not in forecast
    for name in ("LeveragePath", "ForecastStatement", "WhatBreaks", "AssumptionsByCase"):
        assert f"`{name}`" in forecast
    overview = _layout("overview.md")
    assert "`Timeline`" not in overview
    for name in ("RunTabs", "CallRow", "NewsStrip", "StressRow", "ScopedSignalStrip"):
        assert f"`{name}`" in overview


def test_timeline_and_pathchart_not_named_as_reused() -> None:
    for name in (
        "module-credit-a.md",
        "module-credit-b.md",
        "module-financials.md",
        "module-structure.md",
    ):
        text = _layout(name)
        assert "`Timeline`" not in text
        assert "`PathChart`" not in text
    (readme,) = [p for p in LAYOUT.iterdir() if p.name.lower() == "readme.md"]
    text = readme.read_text(encoding="utf-8")
    assert "`Timeline` (`web/src/components/timeline/Timeline.tsx`), and" not in text
    assert "`PathChart`" not in text
    assert "is used by the library Overview, not by the connected report pages" in text


def test_module_routing_tables_use_display_names_and_all_modules() -> None:
    credit_a = _layout("module-credit-a.md")
    assert "| `CP-NEWS` | Issuer news |" in credit_a
    assert "Open News tab" in credit_a
    financials = _layout("module-financials.md")
    assert "| `CP-MODEL` | Cash flow model |" in financials
    assert "| `CP-L10` | Short credit snapshot" in financials
    expected = {
        "module-sources-validation.md": [
            ("CP-0", "Source readiness"),
            ("CP-5", "Evidence validation"),
            ("CP-6", "Committee decision"),
        ],
        "module-credit-a.md": [("CP-1A", "Business & governance"), ("CP-2A", "Downside")],
        "module-credit-b.md": [
            ("CP-2E", "Rates, FX & hedging"),
            ("CP-2G", "Forward credit model"),
            ("CP-2H", "Ratings & triggers"),
        ],
        "module-structure.md": [
            ("CP-3", "Security selection"),
            ("CP-3C", "Refinancing & LME"),
            ("CP-3D", "Market-implied risk"),
            ("CP-4", "Legal & covenants"),
            ("CP-4C", "Recovery & fulcrum"),
        ],
    }
    for name, pairs in expected.items():
        text = _layout(name)
        for code, pane in pairs:
            assert f"| `{code}` | {pane} |" in text


def test_component_sources_has_no_dead_decision_or_false_claim() -> None:
    text = (DESIGN / "component-sources.md").read_text(encoding="utf-8")
    assert "(decision 0001)" not in text
    assert "No component from any source has yet been built" not in text
    assert "Untitled UI components are built in `web/src/components/application/`" in text
    assert "react-aria-components 1.22.1" in text


def test_states_2_stop_rows_draw_no_amounts() -> None:
    text = (DESIGN / "states-2.md").read_text(encoding="utf-8")
    assert "Superseded for money, 2026-12-16 (F-5)" in text
    for stale in (
        "USD 20.00",
        "| Spending cap |",
        "| Spend not known |",
        "| Cost control |",
        "Model service, then Spend not known",
        "the Spend figure reads",
        "the cap bar (S4, F4)",
        "the amount is the run's cap",
    ):
        assert stale not in text
    row = _row(text, '| "the cap" (capped), `stopped`')
    assert "past its limit" in row
    assert "Capped" in _row(text, "| Run states set |")


def test_module_briefs_do_not_list_chartwithtable() -> None:
    for name in (
        "module-credit-a.md",
        "module-credit-b.md",
        "module-financials.md",
        "module-structure.md",
    ):
        assert "`ChartWithTable`" not in _layout(name)
    assert "`DumbbellChart`, `WaterfallChart` and `RangeStripChart`" in _layout(
        "module-financials.md"
    )
    assert "`web/src/pages/connected/visuals/charts.tsx`" in _layout("module-financials.md")
    assert "`web/src/pages/connected/visuals/charts.tsx`" in _layout("module-structure.md")
    (readme,) = [p for p in LAYOUT.iterdir() if p.name.lower() == "readme.md"]
    text = readme.read_text(encoding="utf-8")
    assert "module pages do not import `ChartWithTable` directly" in text
    assert "`visuals/LimitsVisual.tsx`" in text
