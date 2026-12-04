"""Statement identity messages, exact text and order (V5-R08 characterisation).

Hand-checked against each rule in `statement_validation._identity_issues`; synthetic books.
"""

from deploy_vii.financial_contracts import StatementContribution, StatementIdentity
from deploy_vii.statement_validation import statement_issues
from tests.test_cash_bridge import CASH_LINE, book, line

P = "fy-2024"


def issues(*rows: tuple[str, str, tuple[str, ...]]) -> list[str]:
    """Identities `(id, target, signed components)` over CFS lines a, b, T, S, X, Y and BS.c."""
    base = book(P, P)
    lines = [
        line(P, "BS" if n == "c" else "CFS", n, n).model_copy(
            update={"line_kind": "subtotal" if n in "TSXY" else "detail"}
        )
        for n in ("a", "b", "c", "T", "S", "X", "Y")
    ]
    ids = tuple(
        StatementIdentity(
            identity_id=i,
            period_id=P,
            target_line_id=t,
            components=tuple(StatementContribution(line_id=c, coefficient=1) for c in comps),
            explanation="Synthetic.",
            citations=(CASH_LINE,),
        )
        for i, t, comps in rows
    )
    full = base.model_copy(update={"statement_lines": tuple(lines), "statement_identities": ids})
    return [m for m in statement_issues(full) if "identity" in m]


def test_a_clean_identity_has_no_identity_message():
    assert issues(("i1", "CFS.T", ("CFS.a", "CFS.b"))) == []


def test_row_checks_report_in_row_order():
    assert issues(
        ("i1", "CFS.T", ("CFS.a", "CFS.zz")),
        ("i2", "CFS.a", ("CFS.b",)),
        ("i3", "CFS.S", ("BS.c",)),
    ) == [
        "Unknown statement identity line: i1",
        "Statement identity target must be a subtotal or total: i2",
        "Statement identity mixes statements: i3",
    ]


def test_a_component_counted_twice_through_nesting_overlaps():
    assert issues(("i1", "CFS.T", ("CFS.a", "CFS.b")), ("i2", "CFS.S", ("CFS.T", "CFS.a"))) == [
        "Overlapping statement identity components: fy-2024 CFS.S"
    ]


def test_circular_identities_are_cyclic():
    assert issues(("i1", "CFS.X", ("CFS.Y",)), ("i2", "CFS.Y", ("CFS.X",))) == [
        "Cyclic statement identity: fy-2024 CFS.X"
    ]
