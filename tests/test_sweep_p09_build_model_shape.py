"""build_model carries no size noqa: its two loops live in helpers (P09-R12)."""

import ast
from pathlib import Path

SOURCE = Path(__file__).parents[1] / "src/deploy_workflow/model_handoff_delivery.py"


def test_build_model_has_no_noqa() -> None:
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    (node,) = [
        n
        for n in ast.parse("\n".join(lines)).body
        if isinstance(n, ast.FunctionDef) and n.name == "build_model"
    ]
    header = "\n".join(lines[node.lineno - 1 : node.body[0].lineno - 1])
    assert "noqa" not in header
