"""P05-Q19: cp3d reads CP-0 third_party sources by row_id, so dotted source ids survive."""

from datetime import date

from deploy_vii.contracts import Fact, Module
from deploy_workflow.owners import cp3d


def _fact(sid: str, text: str) -> Fact:
    return Fact(
        fact_id=f"T3.{sid}.authority",
        label="authority",
        table_id="T3",
        row_id=sid,
        field="authority",
        text=text,
    )


def test_third_party_keeps_dotted_source_id() -> None:
    facts = (
        _fact("dealer.sheet", "third_party"),
        _fact("mkt", "third_party"),
        _fact("issuer_doc", "issuer"),
    )
    cp0 = Module(run_id="r", issuer_id="i", as_of=date(2026, 1, 10), module_id="CP-0", facts=facts)
    assert cp3d._third_party(cp0) == frozenset({"dealer.sheet", "mkt"})
