"""mapped_module carries no complexity suppression (P09-R11); behaviour pinned."""

from __future__ import annotations

import ast
from pathlib import Path

HANDOFF = Path(__file__).resolve().parents[1] / "src" / "deploy_workflow" / "handoff_delivery.py"


def test_mapped_module_def_line_has_no_noqa() -> None:
    text = HANDOFF.read_text(encoding="utf-8")
    node = next(
        n
        for n in ast.parse(text).body
        if isinstance(n, ast.FunctionDef) and n.name == "mapped_module"
    )
    assert "noqa" not in text.splitlines()[node.lineno - 1]
