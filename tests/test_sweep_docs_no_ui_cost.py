"""Living guides and checklists draw no price, cap or spend in the UI (DOCS-Q-002).

Oracle: docs/rulings/2026-12-16-coverage-and-start-run-design-grill.md, F-5, and
web/src/pages/run/activity/Summary.tsx (modules finished and elapsed only). Expected strings
are literals; each assertion reads one file.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _row(text: str, prefix: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line
    raise AssertionError(f"row {prefix!r} not found")


def test_react_workflow_run_activity_has_no_spend() -> None:
    text = _read("docs", "react-workflow.md")
    assert "checks recorded spend" not in text
    assert "(no price, cap or spend is drawn there)" in text
    assert "exported report and a total charge of USD 0." not in text
    assert "in the scheduler's own record (not drawn in the UI)" in text
    assert "Spending cap (USD) |" not in text
    assert "Spending cap (USD), service-enforced |" in text
    assert "The caps below are the service's, not a screen." in text
    assert "operator record (not a screen)" in text


def test_run_activity_layout_has_no_spend_block() -> None:
    text = _read("docs", "design", "layout", "run-activity.md")
    assert "SpendBlock" not in text
    assert "show the actual spend against its cap" not in text
    assert "cumulative spend" not in text
    assert "cost/state summary" not in text
    assert "draws no price, cap or spend" in text
    assert "modules finished, the elapsed time and the run state" in text


def test_run_activity_wireframe_card_is_progress() -> None:
    text = _read("docs", "design", "layout", "wireframes", "run-activity.html")
    assert "Cost and state" not in text
    assert "Spend against cap" not in text
    assert "Progress and state" in text
    assert "Modules finished and elapsed" in text


def test_evidence_layout_record_has_no_cost() -> None:
    text = _read("docs", "design", "layout", "evidence.md")
    assert "cost/timing/model metadata" not in text
    assert "timing/model-call metadata" in text


def test_run_start_layout_shows_no_cap_or_estimate() -> None:
    text = _read("docs", "design", "layout", "run-start.md")
    for stale in (
        "server-provided `Summary.cap`",
        "CustomEstimate",
        "stated cost",
        "description and cap",
    ):
        assert stale not in text
    assert "separates included work, excluded scope and cost" not in text
    assert "no price or cap figure (F-5)" in text
    assert "typical duration" in text


def test_layout_readme_has_no_custom_estimate_contract() -> None:
    layout = ROOT / "docs" / "design" / "layout"
    (readme,) = [path for path in layout.iterdir() if path.name.lower() == "readme.md"]
    assert "CustomEstimate" not in readme.read_text(encoding="utf-8")


def test_caps_are_enforced_not_shown() -> None:
    assert "caps shown to bind" not in _read("docs", "TODO.md")
    assert "caps enforced by the service" in _read("docs", "TODO.md")
    platform = _row(_read("docs", "work-pc", "checklists", "PLATFORM.md"), "| P8 |")
    assert "caps shown to bind" not in platform
    assert "caps enforced by the service" in platform


def test_copilot_guide_does_not_claim_a_displayed_cap() -> None:
    text = _read("docs", "COPILOT.md")
    assert "displayed pathway" not in text
    assert "(no cap is displayed)" in text


def test_report_checklist_money_rows() -> None:
    text = _read("docs", "work-pc", "checklists", "REPORT.md")
    assert "so the cost is visible to them" not in text
    assert "no role sees a price or cap, F-5" in text
    r24 = _row(text, "| R24 |")
    assert "A Reader or Analyst sees no cost" not in r24
    assert "Arrives with #587 and #588" not in r24
    assert "No role sees a cost while the server cap still binds" in r24
    assert "`X-Shown-Cap` header" in r24
    r25 = _row(text, "| R25 |")
    assert "depth bar shows" not in r25
    assert "Custom and deactivated pathways show none" not in r25
    assert '"Not yet timed"' in r25
    assert '"Time varies"' in r25


def test_signal_checklist_s3_cap_is_cli_only() -> None:
    row = _row(_read("docs", "work-pc", "checklists", "SIGNAL.md"), "| S3 |")
    assert "Admin manages sources and the AI cap" not in row
    assert "set only from the command line" in row


def test_module_coverage_rows_draw_no_spend() -> None:
    text = _read("docs", "design", "react-module-coverage.md")
    assert "labelled cap and spend (F4)" not in text
    assert "no price, cap or spend figure is drawn (F-5)" in text
    cp_os = _row(text, "| CP-OS")
    assert "spend" not in cp_os
    assert "elapsed time" in cp_os


def test_design_maps_draw_no_spend_or_cap() -> None:
    screen_map = _read("docs", "design", "screen-map.md")
    for stale in (
        "Spend against the cap",
        '"USD x of USD cap"',
        "Submit with the cap in the button label",
        "and what it will cost",
        "Run record: calls, cap, spend, models, timings",
    ):
        assert stale not in screen_map
    assert "Modules finished and elapsed" in screen_map
    inventory = _read("docs", "design", "screen-inventory.md")
    assert "Confirms what will run and its cap" not in inventory
    assert "AI spend against the cap" not in inventory
    component_map = _read("docs", "design", "component-map.md")
    assert "AI spend against the cap" not in component_map
    assert "Activity lines; spend against the cap" not in component_map
    assert "stating the cap |" not in component_map
    assert "no spend against a cap (F-5)" in component_map


def test_design_system_retires_spend_labels() -> None:
    text = _read("docs", "design", "design-system.md")
    assert "Spend, elapsed time and every other figure" not in text
    assert "Spend not known uses the existing row" not in text
    assert "retired by F-5" in text
    assert "no spending-cap bar is drawn in the UI (F-5)" in text


def test_superseded_money_banners_on_mocks_and_states() -> None:
    banner = "Superseded for money, 2026-12-16 (F-5)"
    for parts in (
        ("design", "mocks", "run.md"),
        ("design", "mocks", "signal.md"),
        ("design", "states-2.md"),
        ("design", "mockups", "signal.html"),
    ):
        assert banner in _read("docs", *parts)
