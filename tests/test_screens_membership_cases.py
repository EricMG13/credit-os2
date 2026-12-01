"""R17-24: the shared membership answer key (`tests/fixtures/coverage/membership.cases.json`) run
over `screens.members`. The expected member keys are written by hand in the file; the page's
`filterRows` runs the same file in a vitest once R16 merges this branch. R17-20: the Python
direction table equals the page's (`coverage/direction.ts`), field for field."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from react_frontend import screens

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((Path(__file__).parent / "fixtures/coverage/membership.cases.json").read_text())
_BASE = {
    "rating": None, "sector": [], "tenor": [], "ranges": {}, "trend": None,
    "pathway": [], "state": [], "news7d": False,
}  # fmt: skip


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_membership_case(case: dict[str, Any]) -> None:
    screen = {"periodGroup": case.get("periodGroup"), "filters": {**_BASE, **case["filters"]}}
    assert sorted(screens.members(screen, case["reply"], None)) == sorted(case["members"])


def _object(source: str, name: str) -> str:
    start = source.index(f"export const {name}")
    start = source.index("= {", start) + 2
    depth = 0
    for at in range(start, len(source)):
        depth += {"{": 1, "}": -1}.get(source[at], 0)
        if depth == 0:
            return source[start : at + 1]
    raise AssertionError(name)


def test_direction_tables_equal_the_pages() -> None:
    source = (ROOT / "web/src/pages/connected/coverage/direction.ts").read_text()
    flat = dict(re.findall(r'"([^"]+)":\s*"(lower|higher)"', _object(source, "DIRECTION")))
    assert dict(screens.DIRECTION) == flat
    typed = _object(source, "TYPED_DIRECTION")
    found: dict[str, dict[str, str]] = {}
    for module, body in re.findall(r'"(cp-[a-z0-9]+)":\s*\{([^}]*)\}', typed):
        found[module] = {
            name.strip('"'): word
            for name, word in re.findall(r'("[^"]+"|\w+):\s*"(lower|higher)"', body)
        }
    assert {m: dict(t) for m, t in screens.TYPED_DIRECTION.items()} == found
