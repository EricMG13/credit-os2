"""O-02: a repeated table cell value in a parsed handoff is one string object, not one per cell."""

import re
from pathlib import Path

from deploy_workflow.credit_os import source

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "live_2026_11_15").glob("*.md"))
SEPARATOR = re.compile(r"\s{0,3}\|[\s:|\-]+\|\s*")


def _parsed_cells() -> list[str]:
    cells: list[str] = []
    for path in FIXTURES:
        sections, _ = source.structured(path.read_bytes(), False)
        cells += [
            c
            for s in sections
            for b in s["blocks"]
            if b["type"] == "table"
            for r in b["rows"]
            for c in r["cells"]
        ]
    return cells


def _plain_body_cells() -> list[str]:
    """Body-row cells by a plain text split (header and separator rows excluded)."""
    cells: list[str] = []
    for path in FIXTURES:
        lines = path.read_text(encoding="utf-8").splitlines()
        i = 0
        while i < len(lines):
            if i > 0 and SEPARATOR.fullmatch(lines[i]) and lines[i - 1].lstrip().startswith("|"):
                i += 1
                while i < len(lines) and re.match(r" {0,3}\|", lines[i]):
                    inner = lines[i].strip().removeprefix("|").removesuffix("|")
                    cells += [c.strip() for c in re.split(r"(?<!\\)\|", inner)]
                    i += 1
            else:
                i += 1
    return cells


def test_repeated_cell_values_share_one_string_object() -> None:
    cells = _parsed_cells()  # kept alive for the whole count so ids cannot be reused
    assert len(FIXTURES) == 4
    assert len({id(c) for c in cells}) == len(set(cells))


def test_cell_text_is_unchanged_and_totals_match_independent_count() -> None:
    cells = _parsed_cells()
    plain = _plain_body_cells()
    assert cells == plain
    assert len(cells) == 8634
    assert len(set(cells)) == 2357
