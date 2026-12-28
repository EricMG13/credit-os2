"""Characterisation of canonical_gaps._calculation_gaps: ids, order, severity and text are fixed.

Fixtures are the sparse-model workflows; the digests were captured before the refactoring and
cover every gap's JSON (origin, reference, periods, text, severity, citations) in order.
A value of None is a gap; a zero is a value (the 'clean' book keeps its zero-flow lines).
"""

import hashlib
from collections import Counter

import pytest
from test_sparse_model_inputs import _wf

from deploy_vii.canonical_gaps import _Absent, _calculation_gaps
from deploy_vii.canonical_kpis import canonical_kpis
from deploy_vii.period_reconciliation import reconcile_periods

_NONE = frozenset[str]()
_D = {
    "absent": "2b035ef0127f412bc3eaba760a5c8af7d0fa138bdb231c4e34586911d48b2327",
    "missing": "f38f892e96e6eb76268a9ca5b5c082aeed3d6108c3372350993fea7cc2ee22b5",
    "partial": "43d4bf06241631ea03155d65a6dddfd046fa889e0cabd3a6fbf3a0877f43998d",
    "clean": "75e37e43c21f4096f9855f47e53e391c122c3d2facbdbabad9d83a4d29e7b2e7",
    "nocols": "dff4d74dc0230b94f5520be09895579a3a9d2a5e86af7a2e9b42fa90a4a9911f",
    "public": "0bc6f4124c0909779368288e6be2aee4e4edd0e893c0ffee26494fad17a6dba9",
}
# name: (workflow args, public case, gap count, BLOCK count)
_CASES = {
    "absent": (("absent",), False, 566, 2),
    "missing": (("missing_q2", "missing"), False, 578, 2),
    "partial": (("partial_known",), True, 571, 0),
    "clean": (("not_applicable",), False, 578, 2),
    "public": (("absent",), True, 566, 0),
}


def _gaps(args: tuple[str, ...], public: bool, *, no_columns: bool = False):
    pack, review = _wf(*args)
    kpis = canonical_kpis(pack, review, "consolidated")
    checks = reconcile_periods(pack, review, "consolidated", historical=kpis.historical)
    if no_columns:
        kpis = kpis.model_copy(
            update={"historical": kpis.historical.model_copy(update={"columns": ()})}
        )
    return _calculation_gaps(kpis, checks, _Absent(public, _NONE, _NONE, _NONE))


def _digest(gaps) -> str:
    # artifact_sha256 is excluded: it follows report content that other rows may change
    rows = (g.model_dump_json(exclude={"artifact_sha256"}) for g in gaps)
    return hashlib.sha256("\n".join(rows).encode()).hexdigest()


@pytest.mark.parametrize("name", list(_CASES))
def test_calculation_gaps_are_unchanged(name: str) -> None:
    args, public, count, blocks = _CASES[name]
    digest = _D[name]
    gaps = _gaps(args, public)
    assert len(gaps) == count, name
    assert _digest(gaps) == digest, name
    assert sum(g.severity == "BLOCK" for g in gaps) == blocks, name
    # one artifact identity each for historical, KPI and reconciliation findings
    assert len({g.artifact_sha256 for g in gaps}) == 3, name
    # report limitations come last, in historical, canonical_kpis, period_reconciliation order
    tail = [g.reference for g in gaps if g.origin == "report_limitation"]
    assert tail[-1] == "period_reconciliation"
    assert gaps[-len(tail) :][0].origin == "report_limitation"


def test_unavailable_input_and_value_rules() -> None:
    gaps = _gaps(("absent",), False)
    first = gaps[0]
    assert (first.origin, first.reference, first.description) == (
        "historical_input", "input:1", "Adapter input unavailable"
    )  # fmt: skip
    assert Counter(g.origin for g in gaps)["historical_input"] == 31
    texts = {g.description for g in gaps}
    assert "acct:effective_tax_rate: Not Calculable; NOT_STATED; Value unavailable" in texts


def test_no_display_columns_leads_with_one_block() -> None:
    gaps = _gaps(("absent",), False, no_columns=True)
    assert (len(gaps), _digest(gaps)) == (567, _D["nocols"])
    head = gaps[0]
    assert (head.origin, head.reference, head.metric, head.periods, head.severity) == (
        "construction", "display-periods", None, (), "BLOCK"
    )  # fmt: skip
    assert head.description == "No historical display periods could be constructed"
