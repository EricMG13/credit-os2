"""Sweep analytical Low findings Q-036..Q-041 (method_scripts): a check is agreed, disagreed or
not checked; a register the script cannot read whole is "not checked", never "disagreed"."""

from __future__ import annotations

from deploy_workflow import method_scripts as ms


def test_not_supplied_register_does_not_read_the_next_registers_table() -> None:
    txt = (
        "## Findings\n\n<!-- table-id: T2E.5 -->\nNot supplied: no bridge in the sources.\n\n"
        "<!-- table-id: T2E.6 -->\n| Calculation | Result |\n|---|---|\n| Months to Empty | 5 |\n"
    )
    assert isinstance(ms.register_table(txt, "T2E.5"), str)
    assert not isinstance(ms.register_table(txt, "T2E.6"), str)


def test_heading_then_own_tag_still_reads_table() -> None:
    txt = "## T2E.5 Bridge\n\n<!-- table-id: T2E.5 -->\n| A | B |\n|---|---|\n| x | 1 |\n"
    assert ms.register_table(txt, "T2E.5") == (["A", "B"], [["x", "1"]])
