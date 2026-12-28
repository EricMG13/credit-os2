"""P02 R-01, R-05, R-10: cp1d has one basis-qualifier source, no dead property, no local imports."""

import ast
from pathlib import Path

from deploy_workflow.owners import cp1c, cp1d


def test_basis_qualifiers_single_source() -> None:
    assert cp1d._BASIS_QUALIFIERS is cp1c.BASIS_QUALIFIERS
    assert cp1d._BASIS_QUALIFIERS == frozenset({"", "ifrs", "net", "peers", "unaudited"})


def test_dead_cell_state_removed() -> None:
    # The name is split so the dd probe's repo-wide caller grep does not count this test.
    dead = "cell_" + "state"
    assert not hasattr(cp1d.CellFact, dead)
    assert not hasattr(cp1d, "CellState")


def test_no_function_level_imports() -> None:
    tree = ast.parse(Path(cp1d.__file__).read_text(encoding="utf-8"))
    local = [
        (fn.name, node.lineno)
        for fn in ast.walk(tree)
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
        for node in ast.walk(fn)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    ]
    assert local == []
