"""P13 RC: one identifier limit, one atomic writer, no private cross-module imports."""

import ast
from pathlib import Path
from typing import get_args

from deploy_vii.contracts import Identifier

RESEARCH = Path("src/deploy_workflow/research")


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text())


def test_identifier_max_single_definition() -> None:
    from deploy_workflow.research import peers, review

    upstream = next(
        x.max_length
        for m in get_args(Identifier)[1:]
        for x in m.metadata
        if hasattr(x, "max_length")
    )
    assert peers.IDENTIFIER_MAX == upstream == 160
    assert review.IDENTIFIER_MAX == 160
    hard = [
        f.name
        for f in RESEARCH.glob("*.py")
        for n in _tree(f).body
        if isinstance(n, ast.AnnAssign)
        and getattr(n.target, "id", "") in {"IDENTIFIER_MAX", "PEER_ID_MAX"}
        and any(isinstance(c, ast.Constant) and c.value == 160 for c in ast.walk(n.value or n))
    ]
    assert hard == ["peers.py"]
