"""Plan CP-5 hybrid audits, build their instructions and price them inside the pathway cap."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from deploy_vii import registry
from deploy_vii.contracts import MODULE_ESTIMATE_USD, PATHWAY_CAP_USD, Run
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_custom
from deploy_workflow.owners.cpos import HandoffPlan
from deploy_workflow.owners.cpos_launch_host import LIVE_READING
from deploy_workflow.owners.cpos_launch_prompts import (
    CP5_AUDIT_TEXT,
    CP5_HYBRID_BLOCK,
    TRANSPORT_RULES,
)

__all__ = ["audited_estimate", "planned", "with_audits"]


def planned(pathway: str, held: HandoffPlan | None, ordered: Sequence[str]) -> bool:
    """Use the pinned flag on resume and the pathway flag for new runs."""
    on = held.cp5_hybrid if held is not None else pathway in registry.CP5_HYBRID_PATHWAYS
    return on and bool(registry.audited(ordered))


def with_audits(
    run: Run, texts: dict[str, bytes], ordered: Sequence[str], scope_note: str
) -> dict[str, bytes]:
    """Give each audit CP-5's method and scope note, and add the hybrid block to CP-5."""
    head, mark, method = texts["CP-5"].decode().partition(METHOD_MARK)
    if not mark:
        raise ValueError("cp5_hybrid: CP-5's instructions have no method to audit with")
    audits = {
        registry.audit_id(m): (
            f"# {registry.audit_id(m)}: audit of {m} for {run.issuer_name} ({run.issuer_id}), "
            f"as of {run.as_of}\n\n{CP5_AUDIT_TEXT}{LIVE_READING}{TRANSPORT_RULES}{scope_note}"
            f"{mark}{method}"
        ).encode()
        for m in registry.audited(ordered)
    }
    return {**texts, "CP-5": f"{head}{CP5_HYBRID_BLOCK}{mark}{method}".encode(), **audits}


def audited_estimate(
    estimate: cpos_custom.Estimate | None,
    ordered: Sequence[str],
    run: Run,
    sent: tuple[Collection[str], Decimal],
    refuse: Callable[[str], Exception],
) -> cpos_custom.Estimate | None:
    """Check the cap with one CP-5 estimate per audit and return updated custom pricing."""
    high, hold = sent
    base = estimate
    if base is None:
        done = cpos_custom.Completion(
            tuple(m for m in ordered if m != "CP-8"), {}, frozenset(), {}, {}
        )
        try:
            base = cpos_custom.estimate(done, compared="CP-8" in ordered, high=high, hold=hold)
        except KeyError as error:
            raise refuse(f"CP-5 hybrid: {error.args[0]} has no cost estimate") from error
    audits = registry.audited(ordered)
    rates = MODULE_ESTIMATE_USD["CP-5"]
    figures = (rates.high if module in high else rates.medium for module in audits)
    extra = sum((cost.quantize(cpos_custom.CENT, ROUND_HALF_UP) for cost in figures), Decimal(0))
    total = base.total + extra
    cap = Decimal(PATHWAY_CAP_USD[run.pathway])
    if total + base.hold > cap:
        raise refuse(
            f"CP-5 hybrid: the modules and {len(audits)} audits are estimated at USD {total} and "
            f"one call holds USD {base.hold}, USD {total + base.hold} in all, over the "
            f"USD {cap} cap of {run.pathway}"
        )
    if estimate is None:
        return None
    whole = int((total + base.hold).to_integral_value(ROUND_CEILING))
    cap_whole = min(int(PATHWAY_CAP_USD["custom"]), whole)
    targets = "the one module" if len(audits) == 1 else f"each of the {len(audits)} modules"
    note = f"Includes an estimated cost for auditing {targets} it reviews."
    rows = tuple(
        replace(row, figure=row.figure + extra, added=" ".join(filter(None, (row.added, note))))
        if row.module == "CP-5"
        else row
        for row in estimate.rows
    )
    return replace(estimate, rows=rows, total=total, cap=cap_whole)
