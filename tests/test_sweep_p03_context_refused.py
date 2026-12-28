"""P03-R-005: one `Context refused: ` literal in the owned files."""

import pathlib

from deploy_workflow.owners import cp2a

OWNERS = pathlib.Path(cp2a.__file__).parent


def test_literal_typed_once():
    names = ["cp0_attachments", "cp2a", "cp2d", "cp2e", "cpl10"]
    n = sum((OWNERS / f"{s}.py").read_text().count('"Context refused: "') for s in names)
    assert n == 1


def test_constant_text_unchanged():
    assert cp2a.CONTEXT_REFUSED == "Context refused: "
