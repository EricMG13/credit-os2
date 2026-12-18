"""Living guides no longer promise the retired XLSX Credit Snapshot (DOCS-Q-001).

Oracle: AGENTS.md and docs/rulings/2026-12-14-interactive-html-credit-snapshot.md (ICS-1, ICS-6).
Expected strings are literals; each assertion reads one file and one section or row.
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


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = text.find("\n## ", start + len(heading))
    return text[start : nxt if nxt != -1 else len(text)]


def test_report_r19_tests_html_credit_snapshot() -> None:
    row = _row(_read("docs", "work-pc", "checklists", "REPORT.md"), "| R19 |")
    assert "native Excel" not in row
    assert "one generated workbook" not in row
    assert "Save HTML" in row
    assert "interactive HTML Credit Snapshot" in row


def test_report_r21_marked_retired_row_kept() -> None:
    row = _row(_read("docs", "work-pc", "checklists", "REPORT.md"), "| R21 |")
    assert "Parked by the owner" not in row
    assert "Retired" in row
    assert "2026-12-14" in row


def test_methodology_marked_built() -> None:
    text = _read("docs", "methodology", "portfolio-recommendation.md")
    assert "Not built yet" not in text
    assert "src/deploy_workflow/recommendation.py" in text
    limits = _section(text, "## 10. Limitations")
    assert "Not built and not tested" not in limits


def test_methodology_confirms_in_html_edit_mode() -> None:
    text = _read("docs", "methodology", "portfolio-recommendation.md")
    for stale in ("confirm cell", "Matrix sheet", "in the Credit Snapshot\n  workbook", "in Excel"):
        assert stale not in text
    section = _section(text, "## 9. Proposed and confirmed")
    assert "Edit mode" in section
    assert "Save HTML" in section
