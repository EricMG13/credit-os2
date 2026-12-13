"""The upstream carry check (D-A6) and the Blocked acceptance (D661) for one consumer's answer.

Each handoff a consumer was sent, other than Source readiness, is cited in at least one Basis line
as `<plain module name> (<code>)`; a consumer told that an upstream is Blocked declares
`module_status: Blocked` or names that module and its Blocked status in `### Limitations`. Both
checks run only on instructions that carry `CARRY_PIN` (D-A11). This module does not import
`cpos_launch` (that module imports it)."""

from __future__ import annotations

import re

from deploy_vii.registry import modules
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_scripts import blocked
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch_notice import request_notices

CARRY_PIN = "Upstream carry contract D-A6 v1"
CARRY_RULE = (
    f"{CARRY_PIN}. Cite each required upstream handoff, except Source readiness, "
    "in at least one Basis line; if told an upstream is Blocked, declare `module_status: "
    "Blocked` or name it and its Blocked status in `### Limitations`.\n\n"
)
_BASIS_LINE = re.compile(r"^\W*Basis\b.*$", re.IGNORECASE | re.MULTILINE)
_LIMITATIONS = re.compile(r"^###\s+Limitations\s*$(.*?)(?=^#{1,6}\s|\Z)", re.MULTILINE | re.DOTALL)


def _code(code: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(code)}(?![\w-])")


def _limitation_items(text: str) -> list[str]:
    section = "\n".join(m[1] for m in _LIMITATIONS.finditer(text))
    return [line.strip() for line in section.splitlines() if line.strip()]


def carry_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """The citation and Blocked-status faults of ``text``, or none when the instructions do not
    carry the contract, the consumer declares Blocked itself, or it is not in the registry."""
    head = task.instructions.decode("utf-8").partition(METHOD_MARK)[0]
    if f"\n\n{CARRY_PIN}." not in f"\n\n{head}" or blocked(text):
        return ()
    consumer = next((m for m in modules() if m.module_id == task.module_id), None)
    if consumer is None:
        return ()
    names = module_names(task.run.pathway)
    owed = [c for c in consumer.required if c != "CP-0" and c in task.handoffs]
    told = bool(request_notices(task))
    stopped = {c for c in owed if blocked(task.handoffs[c].decode("utf-8"))} if told else set()
    items = _limitation_items(text)
    basis = " ".join(m[0] for m in _BASIS_LINE.finditer(text))
    issues: list[str] = []
    for code in owed:
        label = f"{names.get(code, code)} ({code})"
        said = any(
            (names.get(code, code).casefold() in i.casefold() or _code(code).search(i))
            and "blocked" in i.casefold()
            for i in items
        )
        if code in stopped and not said:
            issues.append(
                f"{label} is Blocked: declare `module_status: Blocked`, or name it with the word "
                "Blocked in an item of `### Limitations`."
            )
        elif not said and f"({code})" not in basis.replace("( ", "(").replace(" )", ")"):
            issues.append(f"Cite {label} in at least one Basis line as `{label}`.")
    return tuple(issues)


def carry_rule(module_id: str) -> str:
    """``CARRY_RULE`` for a module with a registry-required producer other than CP-0, else none."""
    entry = next((m for m in modules() if m.module_id == module_id), None)
    return CARRY_RULE if entry and any(c != "CP-0" for c in entry.required) else ""
