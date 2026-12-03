"""P05 R04: `_observation_level` (cp3d) split into source and text gates, structure only.

PIN: characterisation of the pre-refactor output (first issue in ruled order: kind, BY_PYTHON,
third_party, on_page, decimal, occurrence (ruling 6b C2), leading zero (ruling 6g), label (6b C1),
four decimals, bound). Expected texts are hand-written literals. STRUCTURE: no PLR09xx or C901
finding on `_observation_level` or its gates (`tools/ruff-gate.toml`).
"""

import ast
import re
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from deploy_workflow.owners import cp3d

SRC = Path(cp3d.__file__)
ROOT = Path(__file__).resolve().parent.parent

PAGES = {
    "s1": {
        "p1": (
            "Term loan B bid 98.50 for the tranche. Also offer 98.75 today. bid ninety noted. "
            "bid 098.5 seen. bid 98.12345 seen. bid 250 seen. bid 300.12345 seen. "
            "offer 98.12345 seen. bid 98.50 again."
        ),
    },
    "s2": {"p1": "bid 98.50 on another source"},
    "context": {"p1": "bid 98.50 context"},
}


def _context() -> cp3d.MarketContext:
    return cp3d.MarketContext(
        pages=PAGES,
        names={"s1": "S1", "s2": "S2", "context": "C"},
        third_party=frozenset({"s1"}),
        published={},
        run_as_of=date(2026, 1, 1),
        context_quote_rows={},
    )


def _obs(
    quote: str,
    level: str,
    kind: str = "bid",
    source: str = "s1",
    row: str | None = None,
) -> cp3d.Observation:
    return cp3d.Observation(
        kind=kind, source_id=source, locator="p1", quote=quote, level_text=level, context_row=row
    )


def _run(o: cp3d.Observation) -> tuple[Decimal | None, list[str]]:
    out = cp3d._Issues(_context())
    level = cp3d._observation_level(o, "observations[0]", out)
    return level, out.items


P = "observations[0]"
CASES = [
    ("valid", _obs("bid 98.50", "98.50"), Decimal("98.50"), []),
    (
        "kind",
        _obs("bid 98.50", "98.50", kind="ask"),
        None,
        [f"{P}: kind ask is not one of bid, offer, indicative_talk"],
    ),
    (
        "by_python",
        _obs("bid 98.50", "98.50", source="context"),
        None,
        [f"{P}: context market evidence is built by Python; cite it by row id"],
    ),
    (
        "third_party",
        _obs("bid 98.50", "98.50", source="s2"),
        None,
        [f"{P}: source s2 is not a third_party source (CP-0 T3)"],
    ),
    ("not_on_page", _obs("bid 11.11", "11.11"), None, [f"{P}: quote not found on s1 p1"]),
    (
        "bad_decimal",
        _obs("bid ninety", "ninety"),
        None,
        [f"{P}: level_text ninety is not a decimal number"],
    ),
    (
        "not_occurring",
        _obs("bid 98.50", "98.5"),
        None,
        [f"{P}: level_text 98.5 does not occur in the quote"],
    ),
    (
        "leading_zero",
        _obs("bid 098.5", "098.5"),
        None,
        [f"{P}: level_text 098.5 must have no leading zero"],
    ),
    (
        "unlisted_label",
        _obs("offer 98.75", "98.75"),
        None,
        [f"{P}: bid level_text 98.75 is not labelled bid in the quote"],
    ),
    (
        "decimals",
        _obs("bid 98.12345", "98.12345"),
        None,
        [f"{P}: level_text 98.12345 must have at most four decimal places"],
    ),
    ("range", _obs("bid 250", "250"), None, [f"{P}: level must be above 0 and at most 200"]),
    # multi-fault: only the first issue in ruled order
    (
        "kind_and_by_python",
        _obs("bid 98.50", "98.50", kind="ask", source="context"),
        None,
        [f"{P}: kind ask is not one of bid, offer, indicative_talk"],
    ),
    (
        "by_python_and_bad_decimal",
        _obs("bid ninety", "ninety", source="context"),
        None,
        [f"{P}: context market evidence is built by Python; cite it by row id"],
    ),
    (
        "third_party_and_off_page",
        _obs("bid 11.11", "11.11", source="s2"),
        None,
        [f"{P}: source s2 is not a third_party source (CP-0 T3)"],
    ),
    ("off_page_and_bad_decimal", _obs("bid x", "ninety"), None, [f"{P}: quote not found on s1 p1"]),
    (
        "bad_decimal_and_label",
        _obs("offer ninety", "ninety"),
        None,
        [f"{P}: quote not found on s1 p1"],
    ),
    (
        "occurrence_and_label",
        _obs("offer 98.75", "98.7"),
        None,
        [f"{P}: level_text 98.7 does not occur in the quote"],
    ),
    (
        "leading_zero_and_label",
        _obs("offer 098.5", "098.5", kind="bid"),
        None,
        [f"{P}: quote not found on s1 p1"],
    ),
    (
        "label_and_decimals",
        _obs("offer 98.12345", "98.12345"),
        None,
        [f"{P}: bid level_text 98.12345 is not labelled bid in the quote"],
    ),
    (
        "decimals_and_range",
        _obs("bid 300.12345", "300.12345"),
        None,
        [f"{P}: level_text 300.12345 must have at most four decimal places"],
    ),
    # a listed context row skips the source and label gates (its level is Python's)
    ("listed_row_skips_label", _obs("offer 98.75", "98.75", row="o01"), Decimal("98.75"), []),
    (
        "listed_row_context_source",
        _obs("bid 98.50", "98.50", source="context", row="o01"),
        Decimal("98.50"),
        [],
    ),
]


@pytest.mark.parametrize(("name", "o", "level", "issues"), CASES, ids=[c[0] for c in CASES])
def test_pin_observation_level(
    name: str, o: cp3d.Observation, level: Decimal | None, issues: list[str]
) -> None:
    got_level, got_issues = _run(o)
    assert got_level == level
    assert (got_level is None) == (level is None)
    assert got_issues == issues


def test_structure_no_complexity_finding() -> None:
    tree = ast.parse(SRC.read_text())
    names = {"_observation_level", "_source_gate", "_text_gate"}
    lines = {
        n.lineno: n.name
        for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name in names
    }
    assert "_observation_level" in lines.values()
    assert names <= set(lines.values()), "gates not extracted"
    out = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--config",
            "tools/ruff-gate.toml",
            "--output-format",
            "concise",
            str(SRC),
        ],
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    ).stdout
    found = [
        line
        for line in out.splitlines()
        if (m := re.match(r".+?:(\d+):\d+: (PLR09\d\d|C901) ", line)) and int(m.group(1)) in lines
    ]
    assert found == []
