"""Plan CP-5 hybrid audits, build their instructions and price them inside the pathway cap."""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import TypedDict, Unpack

from deploy_vii import registry
from deploy_vii.contracts import MODULE_ESTIMATE_USD, PATHWAY_CAP_USD, PathwayId, Run
from deploy_vii.registry import HybridMode
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners import cpos_custom
from deploy_workflow.owners.cpos import HandoffPlan, effective_hybrid_mode
from deploy_workflow.owners.cpos_launch_host import LIVE_READING
from deploy_workflow.owners.cpos_launch_prompts import (
    CP5_AUDIT_TEXT,
    CP5_HYBRID_BLOCK,
    CP5_LAYER_AUDIT_TEXT,
    CP5_LAYER_HYBRID_BLOCK,
    TRANSPORT_RULES,
)
from deploy_workflow.storage_core.caps import RULED_CAPS_USD, admitted_run_ceiling

__all__ = ["audited_estimate", "planned", "with_audits"]


def planned(pathway: str, held: HandoffPlan | None, ordered: Sequence[str]) -> bool:
    """Use the pinned flag on resume and the pathway flag for new runs."""
    on = held.cp5_hybrid if held is not None else pathway in registry.CP5_HYBRID_PATHWAYS
    return on and bool(registry.audited(ordered))


def planned_mode(
    pathway: str, held: HandoffPlan | None, ordered: Sequence[str]
) -> HybridMode | None:
    """Resume the pinned contract or select layer audits for a new hybrid run."""
    if held is not None:
        return effective_hybrid_mode(held.cp5_hybrid, held.cp5_hybrid_mode)
    return "layer" if planned(pathway, None, ordered) else None


def audit_targets(
    ordered: Sequence[str], mode: HybridMode
) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The task IDs and exact handoff inputs of the selected contract."""
    if mode == "layer":
        return registry.layer_audits(ordered)
    return tuple((registry.audit_id(m), (m,)) for m in registry.audited(ordered))


def high_audits(ordered: Sequence[str], high: Collection[str], mode: HybridMode) -> tuple[str, ...]:
    """Layer audits share CP-5's high effort or that of any producer."""
    cp5_high = mode == "layer" and "CP-5" in high
    targets = audit_targets(ordered, mode)
    return tuple(aid for aid, members in targets if cp5_high or any(m in high for m in members))


def with_audits(
    run: Run,
    texts: dict[str, bytes],
    ordered: Sequence[str],
    scope_note: str,
    *,
    mode: HybridMode = "layer",
) -> dict[str, bytes]:
    """Give each audit CP-5's method and scope note, and add the hybrid block to CP-5."""
    head, mark, method = texts["CP-5"].decode().partition(METHOD_MARK)
    if not mark:
        raise ValueError("cp5_hybrid: CP-5's instructions have no method to audit with")
    audit_text = CP5_LAYER_AUDIT_TEXT if mode == "layer" else CP5_AUDIT_TEXT
    block = CP5_LAYER_HYBRID_BLOCK if mode == "layer" else CP5_HYBRID_BLOCK
    audits = {}
    for aid, members in audit_targets(ordered, mode):
        target = ", ".join(members)
        if mode == "layer":
            target = f"layer {aid.removeprefix('CP-5Q')} ({target})"
        audits[aid] = (
            f"# {aid}: audit of {target} for {run.issuer_name} ({run.issuer_id}), "
            f"as of {run.as_of}\n\n{audit_text}{LIVE_READING}{TRANSPORT_RULES}{scope_note}"
            f"{mark}{method}"
        ).encode()
    return {**texts, "CP-5": f"{head}{block}{mark}{method}".encode(), **audits}


class _EstimateOptions(TypedDict, total=False):
    mode: HybridMode


def _audit_cap(pathway: PathwayId) -> Decimal:
    cap = PATHWAY_CAP_USD[pathway]
    return admitted_run_ceiling(cap, pathway) if pathway in RULED_CAPS_USD else cap


def audited_estimate(
    estimate: cpos_custom.Estimate | None,
    ordered: Sequence[str],
    run: Run,
    sent: tuple[Collection[str], Decimal],
    refuse: Callable[[str], Exception],
    **options: Unpack[_EstimateOptions],
) -> cpos_custom.Estimate | None:
    """Check the cap with one CP-5 estimate per audit and return updated custom pricing."""
    mode: HybridMode = options.get("mode", "layer")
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
    audits = audit_targets(ordered, mode)
    elevated = high_audits(ordered, high, mode)
    rates = MODULE_ESTIMATE_USD["CP-5"]
    figures = (rates.high if aid in elevated else rates.medium for aid, _ in audits)
    extra = sum((cost.quantize(cpos_custom.CENT, ROUND_HALF_UP) for cost in figures), Decimal(0))
    total = base.total + extra
    cap = _audit_cap(run.pathway)
    if total + base.hold > cap:
        raise refuse(
            f"CP-5 hybrid: the modules and {len(audits)} audits are estimated at USD {total} and "
            f"one call holds USD {base.hold}, USD {total + base.hold} in all, over the "
            f"USD {cap} cap of {run.pathway}"
        )
    if estimate is None:
        return None
    whole = int((total + base.hold).to_integral_value(ROUND_CEILING))
    cap_whole = int(admitted_run_ceiling(whole, "custom"))
    kind = "layer" if mode == "layer" else "module"
    targets = f"the one {kind}" if len(audits) == 1 else f"each of the {len(audits)} {kind}s"
    note = f"Includes an estimated cost for auditing {targets} it reviews."
    rows = tuple(
        replace(row, figure=row.figure + extra, added=" ".join(filter(None, (row.added, note))))
        if row.module == "CP-5"
        else row
        for row in estimate.rows
    )
    return replace(estimate, rows=rows, total=total, cap=cap_whole)
