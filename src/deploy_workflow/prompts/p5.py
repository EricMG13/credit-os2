"""Phase 5 Task 1: the CP-0 prompt states the provisional and context authority rule.

``readiness.context_authority_issues`` requires the matching legal document mode for ``draft``
and ``summary_terms``. The ``context`` source cannot have legal authority. The statement
follows the G8 line in every composed ``source_readiness`` message.
"""

__all__ = ["P5_RULE_ID", "P5_STATEMENT"]

P5_RULE_ID = "source_readiness.p5"
P5_STATEMENT = (
    "Assess a source as draft only when the run's context declares `legal_documents: draft`. "
    "Assess a source as summary_terms only when it declares `legal_documents: summary_terms`. "
    "The `context` source is never assessed as executed, filed, draft or summary_terms."
)
