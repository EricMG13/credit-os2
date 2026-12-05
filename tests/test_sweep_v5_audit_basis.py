"""Characterisation of the audited-FY/unaudited-quarter WARN rewrite (V5-R03), both reconcilers."""

import pytest
from test_period_reconciliation_pf import _review

from deploy_vii import canonical_audit, financial_reconciliation, period_reconciliation
from deploy_vii.contracts import Citation
from deploy_vii.financial_contracts import AuditBasisExplanation

PREFIX = "Audited FY / unaudited quarter basis difference: "
NOTE = Citation(source_id="S9", source_sha256="b" * 64, locator="p.9", quote="Audit note")
EXPL = AuditBasisExplanation(
    explanation_id="e1",
    annual_period_id="fy-2025",
    metric_id="adjusted_ebitda",
    quarter_period_ids=("q1-2025", "q2-2025", "q3-2025", "q4-2025"),
    annual_observation_sha256="c" * 64,
    quarter_observation_sha256=("d" * 64,) * 4,
    explanation="Audit adjustments after the quarters.",
    citations=(NOTE, NOTE),
)


@pytest.mark.parametrize("mod", [financial_reconciliation, period_reconciliation])
def test_an_explained_annual_difference_is_a_warn_with_the_basis_text(mod, monkeypatch):
    pack, review = _review(pro_forma_facility=False)
    run = getattr(mod, "reconcile_financials", None) or mod.reconcile_periods

    def fy():
        return [
            c for c in run(pack, review, "consolidated").checks if c.check_type == "FY_QUARTERS"
        ]

    base = fy()
    monkeypatch.setattr(mod, "annual_warning", lambda *a: EXPL)
    assert base and len(fy()) == len(base)
    for was, now in zip(base, fy(), strict=True):
        assert (now.status, now.audit_basis_explanation) == ("WARN", EXPL)
        assert now.explanation == PREFIX + "Audit adjustments after the quarters."
        assert now.context_citations == (*dict.fromkeys((*was.context_citations, NOTE)),)


def test_the_child_blocker_is_the_basis_prefix():
    assert canonical_audit.CHILD_BASIS_DIFFERENCE_BLOCKER == PREFIX
