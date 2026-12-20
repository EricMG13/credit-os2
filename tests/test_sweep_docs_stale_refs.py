"""Living guides no longer cite missing files, retired tokens or wrong surfaces (DOCS-Q-003).

Oracles: the code and files named in each assertion's comment. Expected strings are literals;
each assertion reads one file. Contrast ratios are recomputed here from hard-coded hexes.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read(*parts: str) -> str:
    return ROOT.joinpath(*parts).read_text(encoding="utf-8")


def _luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_quality_gate_weekly_markers_are_not_the_fast_markers() -> None:
    # .github/workflows/weekly-tests.yml uses `not live and not browser` over `tests` and
    # `proof/test_launcher.py`.
    text = _read("docs", "QUALITY-GATE.md")
    assert "with the same markers and deselections" not in text
    assert (
        "the markers `not live and not browser` (so the slow tests run) over `tests` and "
        "`proof/test_launcher.py`"
    ) in text


def test_templates_readme_names_no_missing_generator_or_form() -> None:
    templates = ROOT / "docs" / "templates"
    (readme,) = [p for p in templates.iterdir() if p.name.lower() == "readme.md"]
    text = readme.read_text(encoding="utf-8")
    for stale in (
        "`scripts/build_templates.py` generates",
        "tests/product/test_inputs_portfolio.py` fails",
        "Edit the script, never the binary",
        "(`context-form.html`, `context.json`",
        "the form's `build()` is the",
        "`tests/test_context_form.py` fails when one drifts",
    ):
        assert stale not in text
    assert "there is no generator script" in text
    assert "tests/test_audit_s6_portfolio_template.py" in text
    assert "The run start page writes `context.json`" in text


def test_dead_decision_and_plan_links_are_plain_text() -> None:
    for name in ("component-map.md", "design-system.md", "states-2.md"):
        text = _read("docs", "design", name)
        assert "](../decisions/" not in text
        assert "(../superpowers/plans/2026-11-13-design-track.md)" not in text
        assert "(no longer in the repository)" in text


def test_react_workflow_proof_wording_and_navigation_labels() -> None:
    text = _read("docs", "react-workflow.md")
    assert "Success is two passing tests" not in text
    assert "Success is every test passing for both Chrome and Microsoft Edge" in text
    assert "The rail's Run item" not in text
    assert "The rail's Runs item opens Run activity" in text
    assert "Start run is the top bar's action." in text
    assert "RBOT's Credit Snapshot\npathway" not in text
    assert "(pathway id `credit_snapshot`)" in text


def test_module_coverage_library_and_news_rows() -> None:
    text = _read("docs", "design", "react-module-coverage.md")
    assert "issuer cards (R10), Cards or List (N6)" not in text
    assert "one dense issuer table with a right-side preview (G-19 LibraryTable)" in text
    assert "| News |" in text
    assert "| Evidence |" in text
    assert "Schibsted Grotesk headings" not in text
    assert "Use the violet canvas" not in text


def test_layout_readme_tab_order_and_card_depth() -> None:
    layout = ROOT / "docs" / "design" / "layout"
    (readme,) = [p for p in layout.iterdir() if p.name.lower() == "readme.md"]
    text = readme.read_text(encoding="utf-8")
    assert "Cards have no shadow." not in text
    assert "a soft shadow in Light, none in Dark and Dim" in text
    assert "Overview, Changes, News, Modules, Forecast, Evidence, Deliverables, Calendar" in text


def test_deliverables_layout_describes_current_tiles() -> None:
    text = _read("docs", "design", "layout", "deliverables.md")
    assert "Read `Snapshot.reportFolder` and `PublishedRun.evidence.downloads`" not in text
    assert (
        "`ArtifactDownloads` (`web/src/pages/connected/report/ArtifactDownloads.tsx`)," not in text
    )
    assert "one Credit Snapshot HTML tile" in text
    assert "File downloads (handoffs, zip, hashes) are in Evidence" in text


def test_design_system_tokens_match_theme_css() -> None:
    text = _read("docs", "design", "design-system.md")
    for stale in (
        "#F6F5FF",
        "#000533",
        "#474A4F",
        "#E5E8FF",
        "#827BCC",
        "#514D80",
        "#8E413E",
    ):
        assert stale not in text
    assert "Schibsted Grotesk | Headings" not in text
    assert "**No dark mode.**" not in text
    assert "Light, Dark and Dim" in text
    gap_row = next(line for line in text.splitlines() if line.startswith("| Gap | "))
    assert "neutral text `#52525B`" in gap_row
    assert "`#FAFAFA` hatch" in gap_row


def test_design_system_contrast_rows_recompute() -> None:
    text = _read("docs", "design", "design-system.md")
    start = text.index("## Contrast")
    end = text.index("## Type")
    checked = 0
    for line in text[start:end].splitlines():
        cells = [c.strip(" `") for c in line.split("|")]
        if len(cells) == 8 and re.fullmatch(r"#[0-9A-F]{6}", cells[2]):
            assert f"{_ratio(cells[2], cells[3]):.2f}" == cells[4], line
            checked += 1
    assert checked >= 40
    assert "| Primary text on canvas | `#0A0A0A` | `#FAFAFA` | 18.97 | 4.5 | AAA |" in text
    assert "| Gap text on canvas | `#52525B` | `#FAFAFA` | 7.41 | 4.5 | AAA |" in text


def test_border_gap_row_names_no_violet_step() -> None:
    text = _read("docs", "design", "design-system.md")
    row = next(line for line in text.splitlines() if line.startswith("| `border-gap` | `#8E8E96`"))
    assert "Violet D2" not in row
    assert "Reef D8" not in row
    assert "| Neutral gray |" in row
