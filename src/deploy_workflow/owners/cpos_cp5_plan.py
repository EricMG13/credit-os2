"""Planning of the CP-5 hybrid (D653): whether a run plans it, the audits' instructions and their
price against the pathway's cap. The order and the audit check are `deploy_vii.registry` and
`cpos_cp5_audit`; nothing here changes a cap value."""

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
    UPSTREAM_SCOPE_NOTE,
)

__all__ = ["audited_estimate", "planned", "with_audits"]
CENT = Decimal("0.01")
SCOPE_NOTE = UPSTREAM_SCOPE_NOTE.partition("\n")[0]


def planned(pathway: str, held: HandoffPlan | None, ordered: Sequence[str]) -> bool:
    """Whether the run plans the hybrid: a run folder keeps what its manifest records (resume
    follows the manifest, never the live table), a new run reads the table once. Nothing to audit
    without CP-5."""
    on = held.cp5_hybrid if held is not None else pathway in registry.CP5_HYBRID_PATHWAYS
    return on and bool(registry.audited(ordered))


def with_audits(run: Run, texts: dict[str, bytes], ordered: Sequence[str]) -> dict[str, bytes]:
    """``texts`` with each audit's instructions added, and CP-5's own given the hybrid block.

    An audit is CP-5's per-module audit text, CP-5's register scope note when it has one, and CP-5's
    method; it does not carry the hybrid block, which tells CP-5 to read the audits."""
    head, mark, method = texts["CP-5"].decode().partition(METHOD_MARK)
    if not mark:
        raise ValueError("cp5_hybrid: CP-5's instructions have no method to audit with")
    scope = head.partition(SCOPE_NOTE)[1:]
    note = "".join(scope)
    audits = {
        registry.audit_id(m): (
            f"# {registry.audit_id(m)}: audit of {m} for {run.issuer_name} ({run.issuer_id}), "
            f"as of {run.as_of}\n\n{CP5_AUDIT_TEXT}{LIVE_READING}{TRANSPORT_RULES}{note}"
            f"{mark}{method}"
        ).encode()
        for m in registry.audited(ordered)
    }
    cp5 = f"{head}{CP5_HYBRID_BLOCK}{mark}{method}".encode()
    return {**texts, "CP-5": cp5, **audits}


def audited_estimate(
    estimate: cpos_custom.Estimate | None,
    ordered: Sequence[str],
    run: Run,
    sent: tuple[Collection[str], Decimal],
    refuse: Callable[[str], Exception],
) -> cpos_custom.Estimate | None:
    """The cap of a plan with one CP-5 estimate per audit added to its modules, or a refusal.

    ``estimate`` is a custom run's (its cap is recomputed with the audits, never above the custom
    ceiling and returned); a preset has none and is priced as a custom selection is, then only
    checked (None). ``sent`` is the modules sent at high effort and one call's hold. The plan is
    refused, naming the sum and the pathway's cap, when they do not fit; a module with no estimate
    row is refused, not defaulted. ``refuse`` makes the launcher's refusal."""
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
    rows = tuple(
        cpos_custom.EstimateRow(
            registry.audit_id(m),
            f"CP-5 audit of {m}",
            _figure(m in high),
            True,
            m in high,
            f"CP-5 audit of {m}.",
            False,
        )
        for m in registry.audited(ordered)
    )
    total = base.total + sum((row.figure for row in rows), Decimal(0))
    cap = Decimal(PATHWAY_CAP_USD[run.pathway])
    if total + base.hold > cap:
        raise refuse(
            f"CP-5 hybrid: the modules and {len(rows)} audits are estimated at USD {total} and "
            f"one call holds USD {base.hold}, USD {total + base.hold} in all, over the "
            f"USD {cap} cap of {run.pathway}"
        )
    if estimate is None:
        return None
    whole = int((total + base.hold).to_integral_value(ROUND_CEILING))
    cap_whole = min(int(PATHWAY_CAP_USD["custom"]), whole)
    return replace(estimate, rows=(*estimate.rows, *rows), total=total, cap=cap_whole)


def _figure(high: bool) -> Decimal:
    row = MODULE_ESTIMATE_USD["CP-5"]
    return (row.high if high else row.medium).quantize(CENT, rounding=ROUND_HALF_UP)
