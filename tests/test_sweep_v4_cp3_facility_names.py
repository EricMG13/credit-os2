"""V4-Q-15: CP-3 names facilities distinctly when two facility ids share a facility_name."""

from datetime import date

from deploy_vii import cp3_relative_value as rv
from deploy_vii.contracts import Fact, Module


def _fact(row: str, field: str, text: str) -> Fact:
    return Fact(
        fact_id=f"T4.18.{row}.{field}", label=field, table_id="T4.18", row_id=row,
        field=field, text=text, period="FY2025",
    )  # fmt: skip


def _offered(*pairs: tuple[str, str]) -> dict[str, rv.Facility]:
    facts = tuple(
        f
        for n, (fid, name) in enumerate(pairs)
        for f in (_fact(f"r{n}", "facility_id", fid), _fact(f"r{n}", "facility_name", name))
    )
    return rv.facilities(
        Module(run_id="r", issuer_id="a", as_of=date(2026, 6, 30), module_id="CP-1", facts=facts)
    )


def _ordering(offered: dict[str, rv.Facility], order: tuple[str, ...]) -> str:
    basis = rv.Basis(cp2_refs=(), quotes=())
    pref = rv.Preference(
        ordering=order, rationale="r", basis=basis, confidence="Low", limitation=None
    )
    sub = rv.RelativeValueSubmission(
        instruments=(), market_evidence=(), preference=pref, risks=(), gaps=()
    )
    out = rv._Composer({}, {}, rv._Evidence({}, {}, ()))
    cell = rv._preference(sub, offered, out)
    cell_text = next(f.text for f in out.facts if f.fact_id == "T3.4.preference.ordering")
    assert cell.text.startswith(cell_text) or cell_text in cell.text
    return cell_text


def test_same_name_facilities_are_numbered_in_facility_id_order() -> None:
    offered = _offered(("TLB-USD", "Term Loan B"), ("TLB-EUR", "Term Loan B"))
    assert _ordering(offered, ("TLB-EUR", "TLB-USD")) == "Term Loan B (1) > Term Loan B (2)"
    assert _ordering(offered, ("TLB-USD", "TLB-EUR")) == "Term Loan B (2) > Term Loan B (1)"


def test_unique_names_are_drawn_unchanged() -> None:
    offered = _offered(("TLB-USD", "Term Loan B"), ("RCF", "Revolver"))
    assert _ordering(offered, ("RCF", "TLB-USD")) == "Revolver > Term Loan B"
