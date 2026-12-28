"""cp1d takes the Basis unit clause from cp1c, not a copy (sweep P02 R-17)."""

import ast
from pathlib import Path

from deploy_workflow.owners import cp1c, cp1d


def test_unit_clause_is_cp1cs_and_literal() -> None:
    assert cp1c.BASIS_UNIT_CLAUSE == "amounts in millions"
    assert cp1d._BASIS_UNIT_CLAUSE is cp1c.BASIS_UNIT_CLAUSE


def test_cp1d_has_no_module_level_copy() -> None:
    tree = ast.parse(Path(cp1d.__file__).read_text())
    copies = [
        n
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "_BASIS_UNIT_CLAUSE" for t in n.targets)
    ]
    assert copies == []
