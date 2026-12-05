"""P03-R-006: the currency default is period_basis.DEFAULT_CURRENCY, not a typed literal."""

import ast
import dataclasses
import inspect
from pathlib import Path

import pytest

from deploy_workflow.owners import cp2a, cp2e, cpl10
from deploy_workflow.owners.period_basis import DEFAULT_CURRENCY

MODULES = (cp2a, cp2e, cpl10)
SIGNATURES = [
    cp2a._inputs,
    cp2a._Composer.__init__,
    cp2e._Check.__init__,
    cpl10._Cells.__init__,
]


def test_effective_default_is_still_usd() -> None:
    assert DEFAULT_CURRENCY.currency == "USD"
    for function in SIGNATURES:
        assert inspect.signature(function).parameters["currency"].default == "USD"
    field = {f.name: f for f in dataclasses.fields(cp2a.Inputs)}["currency"]
    assert field.default == "USD"


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_no_usd_literal_default(module: object) -> None:
    tree = ast.parse(Path(module.__file__).read_text())  # type: ignore[attr-defined]
    typed: list[int] = []
    for node in ast.walk(tree):
        defaults: list[ast.expr | None] = []
        if isinstance(node, ast.arguments):
            defaults = [*node.defaults, *node.kw_defaults]
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "currency"
        ):
            defaults = [node.value]
        typed += [d.lineno for d in defaults if isinstance(d, ast.Constant) and d.value == "USD"]
    assert typed == []
