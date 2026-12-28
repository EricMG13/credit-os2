"""P09-R14/R15: imports sit at module level in their home modules; literal_tables is public."""

from __future__ import annotations

import ast
import inspect

import pytest

from deploy_workflow import credit_os_catalogue, markdown_delivery, model_handoff_delivery
from deploy_workflow.owners import cpos_cp1_check, cpos_cp1_statements


def _lazy(module: object) -> list[str]:
    found: list[str] = []
    for fn in ast.walk(ast.parse(inspect.getsource(module))):  # type: ignore[arg-type]
        if isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
            found += [
                n.names[0].name
                for n in ast.walk(fn)
                if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("deploy_workflow")
            ]
    return found


def test_markdown_delivery_has_no_function_level_imports() -> None:
    assert _lazy(markdown_delivery) == []


def test_catalogue_keeps_only_the_cyclic_adjusted_twin_lazy() -> None:
    assert _lazy(credit_os_catalogue) == ["ADJUSTED_TWIN"]


def test_money_unit_has_one_home() -> None:
    assert credit_os_catalogue.money_unit is cpos_cp1_statements.money_unit
    assert cpos_cp1_check.money_unit is cpos_cp1_statements.money_unit


def test_literal_tables_is_public() -> None:
    assert hasattr(model_handoff_delivery, "literal_tables")
    assert not hasattr(model_handoff_delivery, "_literal_tables")


@pytest.mark.parametrize("name", ["markdown_delivery", "model_handoff_delivery"])
def test_modules_import_alone(name: str) -> None:
    import subprocess
    import sys

    code = f"import deploy_workflow.{name}"
    assert subprocess.run([sys.executable, "-I", "-c", code], check=False).returncode == 0
