"""V5-R01/R02: an unknown book id raises the guarded ValueError at every entry point."""

import pytest
from test_period_reconciliation_pf import _review

from deploy_vii.canonical_kpis import canonical_kpis
from deploy_vii.financial_adapter import kernel_registers, source_citations
from deploy_vii.financial_periods import historical_report
from deploy_vii.model.frame import SourceRef
from deploy_vii.period_reconciliation import reconcile_periods
from deploy_vii.statement_output import statement_report

MESSAGE = "Unknown financial book: no-such-book"


def test_unknown_book_raises_value_error_everywhere() -> None:
    pack, review = _review(pro_forma_facility=False)
    bid = review.books[0].book_id
    regs = kernel_registers(pack, review, bid)
    hist = historical_report(pack, review, bid, regs=regs)
    calls = {
        "guarded": lambda: statement_report(pack, review, "no-such-book"),
        "historical": lambda: historical_report(pack, review, "no-such-book", regs=regs),
        "kpis": lambda: canonical_kpis(pack, review, "no-such-book", regs=regs),
        "periods": lambda: reconcile_periods(pack, review, "no-such-book", historical=hist),
    }
    for call in calls.values():
        with pytest.raises(ValueError, match=MESSAGE):
            call()


def test_source_citations_unknown_book_raises_value_error() -> None:
    _, review = _review(pro_forma_facility=False)
    ref = SourceRef("x", "facility-issuance:no-such-book", "")
    with pytest.raises(ValueError, match=MESSAGE):
        source_citations(review, (ref,))
