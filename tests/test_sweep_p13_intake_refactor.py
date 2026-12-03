"""P13-R17: intake's cell check uses the fence's opener rule. P13-R11: intake's private
assessors stay inside the gate's argument and return limits."""

import pytest

from deploy_workflow.research.intake import IntakeError, parse_rows


@pytest.mark.parametrize("text", ["＜＜＜ x", "<<\u200b< x", "⋘ x", "<<< x"])
@pytest.mark.parametrize("key", ["locator", "family"])
def test_lookalike_opener_refused_at_row_parsing(text: str, key: str) -> None:
    row = {"tag": "research", "path": "a.txt", "family": "news", "locator": "ok", key: text}
    with pytest.raises(IntakeError, match=f"manifest row {key} "):
        parse_rows([row])


def test_plain_less_than_still_accepted() -> None:
    row = {"tag": "research", "path": "a.txt", "family": "news", "locator": "a < b"}
    assert [r.locator for r in parse_rows([row])] == ["a < b"]


@pytest.mark.parametrize("name", ["_assess", "_assess_web", "_assess_row"])
def test_assessors_within_gate_limits(name: str) -> None:
    import ast
    from pathlib import Path

    tree = ast.parse(Path("src/deploy_workflow/research/intake.py").read_text())
    (fn,) = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name]
    args = fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs
    returns = [n for n in ast.walk(fn) if isinstance(n, ast.Return)]
    assert len(args) <= 5
    assert len(returns) <= 6
