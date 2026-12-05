"""`book_issues` characterisation: exact messages in order, synthetic book, hand-written."""

from datetime import date

from deploy_vii.financial_contracts import (
    AccountObservation,
    ProFormaObservation,
    SegmentObservation,
)
from deploy_vii.financial_validation import book_issues
from tests.test_financial_reconciliation_pf import CITE, END, book, facility, known, period

GAP = known("g", 0).model_copy(update={"status": "missing", "amount": None, "reason": "n/a"})


def acct(metric: str, period_id: str, value: object) -> AccountObservation:
    return AccountObservation(metric_id=metric, period_id=period_id, value=value)


def adj(adj_id: str, period_id: str, metric: str, value: object) -> ProFormaObservation:
    return ProFormaObservation(
        adjustment_id=adj_id, event_id="ev", label=adj_id, period_id=period_id,
        effective_date=END, announced_on=date(2025, 1, 1), event_status="announced",
        classification="ACQUISITION", metric_id=metric, value=value, event_citations=(CITE,),
    )  # fmt: skip


def test_a_clean_book_has_no_issues():
    assert book_issues(book()) == ()


def test_each_rule_block_reports_its_exact_messages_in_order():
    ltm = period("fy-2025").model_copy(update={"period_id": "ltm-2025", "period_type": "LTM"})
    eur = period("fy-2024").model_copy(update={"currency": "EUR"})
    seg = SegmentObservation(
        segment_id="s1", segment_name="s1", segment_type="CORPORATE_ELIMINATION",
        display_priority=1, period_id="fy-2025", revenue=known("s", 1),
        classification_citations=(CITE,),
    )  # fmt: skip
    b = book(
        periods=(eur, period("fy-2025"), period("pf-2025"), ltm),
        accounts=(
            acct("rcf_drawn", "fy-2025", known("a1", -5)),
            acct("rcf_commitment", "fy-2025", known("a2", 0)),
            acct("rcf_drawn", "pf-2025", GAP),
        ),
        facilities=(
            facility("F", "fy-2024", 10, date(2025, 6, 1)),
            facility("F", "fy-2025", 0, date(2025, 7, 1)),
            facility("F", "pf-2025", 4),
        ),
        segments=(seg,),
        pro_forma=(adj("p1", "fy-2025", "bogus", GAP),
                   adj("p2", "ltm-2025", "total_debt", known("p", 0)),
                   adj("p3", "ltm-2025", "facility:F", known("q", 0))),
    )  # fmt: skip
    assert book_issues(b) == (
        "Mixed units, currency, accounting basis or perimeter: fy-2024",
        "Negative revolver balance: rcf_drawn fy-2025",
        "Conflicting facility issuance dates: F",
        "Facility balance precedes issuance: F fy-2024",
        "Unresolved same-date facility balances: F 2025-12-31 carrying_value",
        "Allocate every segment exactly once, retaining its own presentation row",
        "segment disclosure contradicts populated schedule",
        "Pro forma requires an LTM period: p1",
        "Unsupported pro forma target: p1",
        "Unsettled pro forma adjustment: p1",
        "Pro forma event is inside reported period: p2",
        "Pro forma event is inside reported period: p3",
        "Double-counted pro forma event: ev ltm-2025",
    )
