"""P03-R-012: three over-long code lines are rewrapped; their values do not change."""

from pathlib import Path

from deploy_workflow.owners import cp2a

OWNERS = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "owners"
MARKERS = {
    "cp2a.py": ("WATCH_LEVELS = ", "stressed EBITDA is {out.ref"),
    "cp2e.py": ('_derived(s.foreign_debt_share, "PERCENT"',),
}


def test_the_three_code_lines_are_not_over_length() -> None:
    for name, markers in MARKERS.items():
        lines = (OWNERS / name).read_text().splitlines()
        for number, line in enumerate(lines, 1):
            if any(m in line for m in markers):
                assert len(line) <= 100, f"{name}:{number} is {len(line)} characters"


def test_watch_levels_text_is_unchanged() -> None:
    assert cp2a.WATCH_LEVELS == (
        "Break-point watch levels are analyst assumptions, not covenants; "
        "no covenant owner is an input."
    )
