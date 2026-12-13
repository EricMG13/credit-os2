"""Check required upstream citations (D-A6) and Blocked producer acknowledgements (D661)."""

from __future__ import annotations

import re

from deploy_vii.registry import modules
from deploy_workflow.credit_os_chips import module_names
from deploy_workflow.handoff_contract import HandoffTask
from deploy_workflow.method_scripts import blocked
from deploy_workflow.method_specs import METHOD_MARK
from deploy_workflow.owners.cpos_launch_notice import request_notices
from deploy_workflow.prose_checks import limitation_texts

CARRY_PIN = "Upstream carry contract D-A6 v1"
CARRY_RULE = (
    f"{CARRY_PIN}. Cite each required upstream handoff, except Source readiness, "
    "in at least one Basis line; if told an upstream is Blocked, declare `module_status: "
    "Blocked` or name it and its Blocked status in `### Limitations`.\n\n"
)
_BASIS_LINE = re.compile(r"(?im)^[^\w\n]*(?:\d+\.[^\w\n]+)?Basis\*{0,2}:.*$")


def carry_issues(task: HandoffTask, text: str) -> tuple[str, ...]:
    """Require carry on marked instructions unless the consumer itself is Blocked."""
    head = task.instructions.decode("utf-8").partition(METHOD_MARK)[0]
    if f"\n\n{CARRY_PIN}." not in f"\n\n{head}" or blocked(text):
        return ()
    required = next((m.required for m in modules() if m.module_id == task.module_id), ())
    names = module_names(task.run.pathway)
    told = bool(request_notices(task))
    items = [item.casefold() for item in limitation_texts(text) if "blocked" in item.casefold()]
    basis = " ".join(m[0] for m in _BASIS_LINE.finditer(text)).replace("( ", "(").replace(" )", ")")
    issues: list[str] = []
    for code in required:
        if code == "CP-0" or code not in task.handoffs:
            continue
        name = names.get(code, code)
        label = f"{name} ({code})"
        if told and blocked(task.handoffs[code].decode("utf-8")):
            code_pattern = rf"(?<![\w-]){re.escape(code.casefold())}(?![\w-])"
            if any(name.casefold() in item or re.search(code_pattern, item) for item in items):
                continue
            issues.append(
                f"{label} is Blocked: declare `module_status: Blocked`, or write "
                f'"{name} is Blocked" without its code in `### Limitations`.'
            )
        elif f"({code})" not in basis:
            issues.append(f"Cite {label} in at least one Basis line as `{label}`.")
    return tuple(issues)


def carry_rule(module_id: str) -> str:
    """``CARRY_RULE`` for a module with a registry-required producer other than CP-0, else none."""
    entry = next((m for m in modules() if m.module_id == module_id), None)
    return CARRY_RULE if entry and any(c != "CP-0" for c in entry.required) else ""
