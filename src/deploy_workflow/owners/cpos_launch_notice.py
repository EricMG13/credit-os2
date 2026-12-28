"""Explain the effect of a Blocked required handoff in a consumer's request."""

from __future__ import annotations

from collections.abc import Sequence

from deploy_vii.registry import modules
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_scripts import blocked
from deploy_workflow.owners.cpos_launch_prompts import H2_RULE
from deploy_workflow.owners.cpos_launch_replacements import STOP_NEW


def blocked_notice(consumer_instructions: str, blocked_producers: Sequence[tuple[str, str]]) -> str:
    """Quote the consumer's transport gate when its instructions contain it."""
    gate = (
        f'for this case: "{STOP_NEW}"'
        if STOP_NEW in consumer_instructions
        else "hold no gate sentence for this case."
    )
    return "\n".join(
        f"Upstream notice: {title} ({code}) is Blocked. Your instructions {gate}"
        for code, title in blocked_producers
    )


def request_notices(task: HandoffTask) -> tuple[str, ...]:
    """Use only the consumer's accepted required inputs, in registry order."""
    instructions = task.instructions.decode("utf-8")
    if H2_RULE not in instructions:
        # Retain the exact request for a run prepared before S5.
        return ()
    registry = modules()
    consumer = next((entry for entry in registry if entry.module_id == task.module_id), None)
    if consumer is None:
        return ()
    producers = [
        (entry.module_id, entry.title)
        for entry in registry
        if entry.module_id in consumer.required
        and (raw := task.handoffs.get(entry.module_id)) is not None
        and blocked(raw.decode("utf-8"))
    ]
    return tuple(blocked_notice(instructions, producers).splitlines())
